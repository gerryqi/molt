"""Anchor: fixed supervisor (never evolved). Spawns Scout/Steward/Artisan from version snapshots
stored under state/versions/<tag>/src, watches heartbeats, switches versions when Steward
requests a deployment, and rolls back if the new version fails to become healthy.
"""

from __future__ import annotations

import json
import os
import platform
import signal
import subprocess
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from . import internal_tasks, revision_proposer, sandbox
from . import workspace as _workspace
from .config import Settings
from .ledger import Ledger
from .logging_utils import rotate_log_files

ROLES = ("scout", "steward", "artisan")
HEARTBEAT_MAX_AGE = {"scout": 420.0, "steward": 120.0, "artisan": 120.0}
SPAWN_GRACE_SECONDS = 25.0

# Idle halt (requested by Scout via Ledger meta `molt_halted`): Anchor stops every role and only
# runs one probe cycle per interval until the world or the Ledger shows new work again.
HALT_KEY = "molt_halted"
HALT_REASON_KEY = "molt_halt_reason"
HALT_SINCE_KEY = "molt_halt_since"
LAST_FRESH_KEY = "scout_last_fresh_ts"
HALT_PROBE_INTERVAL = float(os.environ.get("MOLT_HALT_PROBE_INTERVAL", "1800"))
LOCK_FILENAME = "anchor.lock"


def _pid_alive(pid: int) -> bool:
    """True when a process with ``pid`` is alive. Never sends a signal on Windows (os.kill would terminate)."""
    if pid <= 0:
        return False
    if os.name == "nt":
        import ctypes

        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        STILL_ACTIVE = 259
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid))
        if not handle:
            return False
        try:
            code = ctypes.c_ulong()
            if not kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
                return False
            return int(code.value) == STILL_ACTIVE
        finally:
            kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
    except PermissionError:
        return True
    except OSError:
        return False
    return True


def read_anchor_lock(lock_path: Path) -> dict[str, Any] | None:
    try:
        data = json.loads(Path(lock_path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def acquire_anchor_lock(lock_path: Path, *, pid: int | None = None) -> tuple[bool, dict[str, Any] | None]:
    """Single-instance lock. Returns ``(acquired, previous_holder)``; stale locks are taken over."""
    pid = os.getpid() if pid is None else int(pid)
    lock_path = Path(lock_path)
    holder = read_anchor_lock(lock_path) if lock_path.is_file() else None
    if holder is not None:
        holder_pid = int(holder.get("pid", 0) or 0)
        if holder_pid != pid and _pid_alive(holder_pid):
            return False, holder
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "pid": pid,
        "started_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "host": platform.node(),
    }
    tmp = lock_path.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload), encoding="utf-8")
    os.replace(tmp, lock_path)
    return True, holder


def release_anchor_lock(lock_path: Path, *, pid: int | None = None) -> bool:
    """Remove the lock file when it belongs to ``pid`` (default: this process)."""
    pid = os.getpid() if pid is None else int(pid)
    lock_path = Path(lock_path)
    holder = read_anchor_lock(lock_path)
    if holder is not None and int(holder.get("pid", 0) or 0) != pid:
        return False
    try:
        lock_path.unlink()
    except FileNotFoundError:
        return True
    except OSError:
        return False
    return True


class Anchor:
    def __init__(self, settings: Settings, log: Callable[[str], None] | None = None):
        self.settings = settings
        self.repo = settings.repo_root
        self.led = Ledger(settings.ledger_path)
        self.logs_dir = settings.state_dir / "logs"
        self.logs_dir.mkdir(parents=True, exist_ok=True)
        self.children: dict[str, subprocess.Popen | None] = {role: None for role in ROLES}
        self.spawned_at: dict[str, float] = {}
        self._last_probe = 0.0
        self.log = log or (lambda message: print(message, flush=True))
        self.lock_path = Path(settings.state_dir) / LOCK_FILENAME
        self._lock_acquired = False
        self.stop_requested = False
        self._stop_reason = "exit"
        self._shutdown_done = False

    # --- process control -------------------------------------------------

    def _spawn(self, role: str, src_dir: Path) -> subprocess.Popen:
        env = dict(os.environ)
        env["PYTHONPATH"] = str(src_dir)
        handle = open(self.logs_dir / f"{role}.log", "a", encoding="utf-8")
        proc = subprocess.Popen(
            [sys.executable, "-m", "molt", role],
            cwd=str(self.repo),
            env=env,
            stdout=handle,
            stderr=subprocess.STDOUT,
        )
        self.children[role] = proc
        self.spawned_at[role] = time.time()
        self.log(f"[anchor] started {role} pid={proc.pid} src={src_dir}")
        return proc

    def _stop(self, role: str) -> None:
        proc = self.children.get(role)
        if proc is not None and proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except Exception:
                proc.kill()
            self.log(f"[anchor] stopped {role} pid={proc.pid}")
        self.children[role] = None

    def _stop_all(self) -> None:
        for role in ROLES:
            self._stop(role)

    def _start_all(self, src_dir: Path) -> None:
        for role in ROLES:
            self._spawn(role, src_dir)

    def _healthy(self, role: str, started: float) -> bool:
        proc = self.children.get(role)
        if proc is None or proc.poll() is not None:
            return False
        beat = sandbox.read_heartbeat(self.led, role)
        if not beat:
            return False
        _pid, ts = beat
        # On Windows the spawned python may re-exec into a child process, so compare timestamps, not pids.
        return ts >= started - 1.0

    def _wait_healthy(self, started: float, timeout: float = 45.0) -> bool:
        deadline = time.time() + timeout
        while time.time() < deadline:
            if all(self._healthy(role, started) for role in ROLES):
                return True
            time.sleep(1.0)
        return False

    # --- version management ----------------------------------------------

    def ensure_initial_version(self) -> str:
        active = self.led.get_meta("active_version", "")
        if active and (sandbox.version_src(self.repo, active) / "molt").is_dir():
            return active
        tag = active or "v0"
        sandbox.snapshot_src(self.repo, tag)
        self.led.set_meta("active_version", tag)
        if not self.led.get_meta("previous_version", ""):
            self.led.set_meta("previous_version", "")
        self.led.audit("anchor", "initial_version", f"version:{tag}", {"snapshot": str(sandbox.version_src(self.repo, tag))})
        self.log(f"[anchor] initial version snapshot {tag}")
        return tag

    # --- regression baseline cache + post-deploy gate (W-07) --------------

    def _baseline_path(self, version: str) -> Path:
        safe = version.replace("/", "-").replace("\\", "-").replace(":", "-")
        return self.settings.state_dir / "baselines" / f"{safe}.json"

    def _load_baseline(self, version: str) -> dict[str, bool] | None:
        path = self._baseline_path(version)
        if not path.is_file():
            return None
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except ValueError:
            return None
        if not isinstance(raw, dict):
            return None
        return {str(key): bool(value) for key, value in raw.items()}

    def _save_baseline(self, version: str, results: dict[str, bool]) -> None:
        path = self._baseline_path(version)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8")

    def _ensure_baseline(self, version: str, src: Path) -> dict[str, bool] | None:
        """Run the full suite once for a version snapshot and cache the per-test results."""
        if not version:
            return None
        cached = self._load_baseline(version)
        if cached is not None:
            return cached
        if not (src / "molt").is_dir() or not (self.repo / "tests").is_dir():
            return None
        try:
            from . import regression

            results = regression.run_suite(self.repo, src_dir=src)
        except Exception as exc:
            self.log(f"[anchor] baseline suite unavailable for {version}: {type(exc).__name__}: {exc}")
            return None
        if results is None:
            return None
        self._save_baseline(version, results)
        return results

    def ensure_running(self) -> None:
        if self.is_halted():
            return  # paused by operator or mutex: stay quiet until explicitly started
        active = self.led.get_meta("active_version", "v0")
        src = sandbox.version_src(self.repo, active)
        if not (src / "molt").is_dir():
            self.log(f"[anchor] missing snapshot for {active}; re-snapshotting current src")
            src = sandbox.snapshot_src(self.repo, active)
        running = []
        for role in ROLES:
            proc = self.children.get(role)
            running.append(proc is not None and proc.poll() is None)
        if not any(running):
            self._start_all(src)

    def _close_proposal(self, req_id: str, *, reason: str) -> None:
        """Close an in-flight proposal for a requirement whose deployment failed."""
        if not req_id:
            return
        try:
            revision_proposer.ProposalStateMachine(self.led).reject_for_requirement(req_id, reason=reason)
        except Exception as exc:
            self.log(f"[anchor] proposal close skipped: {type(exc).__name__}: {exc}")

    def handle_pending(self, active: str) -> str:
        pending = self.led.get_meta("pending_version", "")
        if not pending or pending == active:
            return active
        prev = self.led.get_meta("pending_previous", "") or active
        pending_req = self.led.get_meta("pending_req", "")
        src = sandbox.version_src(self.repo, pending)
        if not (src / "molt").is_dir():
            self.log(f"[anchor] pending version {pending} has no snapshot; refusing")
            self.led.set_meta("pending_version", "")
            self.led.set_meta("pending_previous", "")
            self.led.set_meta("pending_req", "")
            self.led.set_meta("deploy_failed", pending)
            self.led.set_meta("deploy_failed_req", pending_req)
            self.led.audit(
                "anchor",
                "deploy_failed",
                f"version:{pending}",
                {"reason": "missing snapshot", "failure_class": "deploy_failed"},
            )
            self._close_proposal(pending_req, reason="missing_snapshot")
            return active
        self.log(f"[anchor] deploying {pending} (previous {prev})")
        self.led.audit("anchor", "deploy_started", f"version:{pending}", {"previous": prev, "req_id": pending_req})
        self._stop_all()
        started = time.time()
        self._start_all(src)
        healthy = self._wait_healthy(started, timeout=45.0)
        regression_info: dict[str, Any] | None = None
        if healthy:
            candidate_baseline = self._ensure_baseline(pending, src)
            previous_baseline = self._load_baseline(prev)
            if candidate_baseline is not None and previous_baseline is not None:
                try:
                    from . import regression

                    regression_info = regression.regression_guard(previous_baseline, candidate_baseline)
                except Exception as exc:
                    self.log(f"[anchor] regression gate skipped: {type(exc).__name__}: {exc}")
            if (regression_info or {}).get("regressed"):
                failed = [str(name) for name in (regression_info or {}).get("failed", [])]
                self.log(f"[anchor] regression guard failed for {pending}: {failed[:5]}")
                self.led.audit(
                    "anchor",
                    "deploy_regression_failed",
                    f"version:{pending}",
                    {
                        "previous": prev,
                        "req_id": pending_req,
                        "failed": failed[:20],
                        "failure_class": "deploy_failed",
                    },
                )
                healthy = False
        if healthy:
            self.led.set_meta("active_version", pending)
            self.led.set_meta("previous_version", prev)
            self.led.set_meta("pending_version", "")
            self.led.set_meta("pending_previous", "")
            self.led.set_meta("pending_req", "")
            self.led.audit("anchor", "deploy_ok", f"version:{pending}", {"previous": prev, "req_id": pending_req})
            if internal_tasks.is_internal_ref(pending_req):
                self.log(f"[anchor] knowledge write skipped for internal eval prefix: {pending_req[:80]}")
            else:
                try:
                    self.led.add_knowledge(
                        f"Anchor 部署成功: {pending}（上一个版本 {prev}）",
                        kind="deployment",
                        refs=pending_req,
                        source="anchor",
                    )
                except ValueError as exc:
                    self.log(f"[anchor] knowledge write rejected: {type(exc).__name__}: {exc}")
            if pending_req:
                try:
                    promoted = revision_proposer.ProposalStateMachine(self.led).promote_for_requirement(pending_req)
                    if promoted.get("ok"):
                        self.log(f"[anchor] promoted proposal #{promoted.get('proposal_id')} for {pending_req}")
                except Exception as exc:
                    self.log(f"[anchor] proposal promote skipped: {type(exc).__name__}: {exc}")
            self.log(f"[anchor] deploy ok: {pending} (previous {prev})")
            return pending
        if (regression_info or {}).get("regressed"):
            self.log(f"[anchor] deploy regression failure for {pending}; rolling back to {prev}")
        else:
            self.log(f"[anchor] deploy failed for {pending}; rolling back to {prev}")
        self._stop_all()
        self.led.set_meta("deploy_failed", pending)
        self.led.set_meta("deploy_failed_req", pending_req)
        self.led.set_meta("pending_version", "")
        self.led.set_meta("pending_previous", "")
        self.led.set_meta("pending_req", "")
        self.led.audit(
            "anchor",
            "deploy_failed",
            f"version:{pending}",
            {"previous": prev, "req_id": pending_req, "failure_class": "deploy_failed"},
        )
        self._close_proposal(pending_req, reason="deploy_failed")
        prev_src = sandbox.version_src(self.repo, prev)
        if not (prev_src / "molt").is_dir():
            prev_src = sandbox.snapshot_src(self.repo, prev or "v0")
        started = time.time()
        self._start_all(prev_src)
        self._wait_healthy(started, timeout=30.0)
        return active

    def check_health(self) -> None:
        active = self.led.get_meta("active_version", "v0")
        src = sandbox.version_src(self.repo, active)
        for role in ROLES:
            proc = self.children.get(role)
            alive = proc is not None and proc.poll() is None
            fresh = sandbox.heartbeat_fresh(self.led, role, HEARTBEAT_MAX_AGE[role])
            beat = sandbox.read_heartbeat(self.led, role)
            no_beat_yet = beat is None or (time.time() - beat[1]) > HEARTBEAT_MAX_AGE[role]
            grace = (time.time() - self.spawned_at.get(role, 0.0)) < SPAWN_GRACE_SECONDS
            if alive and fresh:
                continue
            if alive and grace and no_beat_yet:
                continue  # freshly spawned, first heartbeat not written yet
            self.log(f"[anchor] restarting {role} (alive={alive} fresh={fresh})")
            self._stop(role)
            self._spawn(role, src)
            restarts = int(self.led.get_meta(f"{role}_restarts", "0") or 0) + 1
            self.led.set_meta(f"{role}_restarts", str(restarts))
            self.led.audit("anchor", "role_restart", f"role:{role}", {"restarts": restarts, "active": active})

    # --- idle halt (empty-cycle stop condition) ---------------------------------

    def is_halted(self) -> bool:
        return self.led.get_meta(HALT_KEY, "") == "1"

    def manual_halt_reason(self) -> str:
        """Halt reasons that must never auto-resume: operator pause and host/incubation mutex."""
        reason = str(self.led.get_meta(HALT_REASON_KEY, "") or "")
        if reason == "operator_stop" or reason.startswith("mutex:"):
            return reason
        return ""

    def pending_work(self) -> int:
        """Open work in the Ledger for THIS workspace (proposed/building reqs + queued/leased/done tasks)."""
        wid = _workspace.current_id()
        rows = self.led.rows(
            "SELECT (SELECT COUNT(*) FROM requirements WHERE status IN ('proposed', 'building') AND workspace_id=?)"
            " + (SELECT COUNT(*) FROM tasks WHERE status IN ('queued', 'leased', 'done') AND workspace_id=?) AS n",
            (wid, wid),
        )
        try:
            return int(rows[0]["n"] or 0)
        except Exception:
            return 0

    def _probe_world(self, src_dir: Path) -> dict[str, Any] | None:
        """Run one Scout cycle (`scout --once --json`) from the active version snapshot."""
        env = dict(os.environ)
        env["PYTHONPATH"] = str(src_dir)
        try:
            proc = subprocess.run(
                [sys.executable, "-m", "molt", "scout", "--once", "--json"],
                cwd=str(self.repo),
                env=env,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=300,
            )
        except Exception as exc:
            self.log(f"[anchor] idle probe failed: {type(exc).__name__}: {exc}")
            return None
        out = (proc.stdout or "").strip()
        start = out.find("{")
        if proc.returncode != 0 or start < 0:
            self.log(f"[anchor] idle probe error: rc={proc.returncode} {(proc.stderr or '')[:200]}")
            return None
        try:
            return json.loads(out[start:])
        except Exception as exc:
            self.log(f"[anchor] idle probe unparsable: {type(exc).__name__}: {exc}")
            return None

    def resume_from_halt(self, reason: str) -> None:
        self.led.set_meta(HALT_KEY, "")
        self.led.set_meta(HALT_REASON_KEY, "")
        self.led.set_meta(HALT_SINCE_KEY, "")
        self.led.set_meta(LAST_FRESH_KEY, "")
        self.led.audit("anchor", "idle_resume", "molt:loop", {"reason": reason[:300]})
        self.log(f"[anchor] idle halt resumed: {reason}")
        active = self.led.get_meta("active_version", "v0")
        src = sandbox.version_src(self.repo, active)
        if not (src / "molt").is_dir():
            src = sandbox.snapshot_src(self.repo, active)
        self._last_probe = 0.0
        started = time.time()
        self._start_all(src)
        self._wait_healthy(started, timeout=45.0)

    def handle_halted(self) -> None:
        """While halted: keep roles stopped, wake on pending Ledger work or a probe hit.

        Operator pauses and host/incubation mutex halts are sticky: they only end when the
        console clears ``molt_halted`` (workshop start), never via auto-resume.
        """
        for role in ROLES:
            proc = self.children.get(role)
            if proc is not None and proc.poll() is None:
                self._stop(role)
        if self.manual_halt_reason():
            return
        if self.pending_work() > 0 or self.led.get_meta("pending_version", ""):
            self.resume_from_halt("账本出现待办需求/任务或待部署版本")
            return
        now = time.time()
        if now - self._last_probe < HALT_PROBE_INTERVAL:
            return
        self._last_probe = now
        active = self.led.get_meta("active_version", "v0")
        summary = self._probe_world(sandbox.version_src(self.repo, active))
        if summary is None:
            return
        fresh = int(summary.get("fresh", 0) or 0)
        written = len(summary.get("written") or [])
        if fresh > 0 or written > 0:
            self.resume_from_halt(f"世界探测到新条目 fresh={fresh} written={written}")
        else:
            self.log(f"[anchor] idle probe: still nothing new (fetched={summary.get('fetched', 0)})")

    # --- lifecycle: signal handling and single-instance shutdown ------------------

    def request_stop(self, reason: str = "signal") -> None:
        self.stop_requested = True
        self._stop_reason = reason

    def _handle_signal(self, signum: int, _frame: Any) -> None:
        self.log(f"[anchor] signal {signum} received; shutting down after the current step")
        self.request_stop("signal")

    def _install_signal_handlers(self) -> dict[int, Any]:
        installed: dict[int, Any] = {}
        if threading.current_thread() is not threading.main_thread():
            return installed
        for sig in (signal.SIGINT, signal.SIGTERM):
            try:
                installed[sig] = signal.signal(sig, self._handle_signal)
            except (ValueError, OSError):
                continue
        return installed

    @staticmethod
    def _restore_signal_handlers(installed: dict[int, Any]) -> None:
        for sig, handler in installed.items():
            try:
                signal.signal(sig, handler)
            except (ValueError, OSError):
                continue

    def shutdown(self, reason: str | None = None) -> None:
        """Stop every child, record the shutdown in the audit log and release the instance lock."""
        if self._shutdown_done:
            return
        self._shutdown_done = True
        reason = reason or self._stop_reason
        self._stop_all()
        active = self.led.get_meta("active_version", "")
        self.led.audit("anchor", "shutdown", "molt:loop", {"reason": reason, "pid": os.getpid(), "active": active})
        self.log(f"[anchor] shutdown complete ({reason}) pid={os.getpid()}")
        if self._lock_acquired:
            release_anchor_lock(self.lock_path)
            self._lock_acquired = False

    def run_forever(self, interval: float = 2.0, *, max_loops: int | None = None) -> None:
        acquired, holder = acquire_anchor_lock(self.lock_path)
        if not acquired:
            holder_pid = (holder or {}).get("pid", "?")
            self.log(f"[anchor] another anchor is already running pid={holder_pid}; exiting")
            self.led.close()
            return
        self._lock_acquired = True
        installed = self._install_signal_handlers()
        self.log(f"[anchor] started pid={os.getpid()} repo={self.repo}")
        rotated = rotate_log_files(self.logs_dir)
        if rotated:
            self.log(f"[anchor] rotated logs: {rotated}")
        loops = 0
        try:
            self.ensure_initial_version()
            self.ensure_running()
            active0 = self.led.get_meta("active_version", "v0")
            self._ensure_baseline(active0, sandbox.version_src(self.repo, active0))
            while not self.stop_requested:
                if max_loops is not None and loops >= max_loops:
                    break
                loops += 1
                if self.is_halted():
                    if self._last_probe == 0.0:
                        self._last_probe = time.time()
                    self.handle_halted()
                    time.sleep(interval)
                    continue
                active = self.led.get_meta("active_version", "v0")
                if self.led.get_meta("pending_version", ""):
                    active = self.handle_pending(active)
                self.check_health()
                time.sleep(interval)
        finally:
            self.shutdown()
            self._restore_signal_handlers(installed)
            self.led.close()


def anchor_forever(settings: Settings, interval: float = 2.0, *, log: Callable[[str], None] | None = None) -> None:
    Anchor(settings, log=log).run_forever(interval=interval)
