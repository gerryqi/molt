"""CLI entry point: scout / steward / artisan / anchor."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Callable

from .config import Settings


def check_gate(task: dict) -> tuple[bool, str | None]:
    """Run the planner gate, importing planner lazily to keep workspace selection lazy."""
    from .planner import check_gate as _check_gate

    return _check_gate(task)


def dispatch_tasks(tasks: list[dict]) -> list[dict]:
    """Filter tasks through gate check; skip violations with a warning."""
    accepted: list[dict] = []
    for task in tasks:
        passed, reason = check_gate(task)
        if not passed:
            print(f"[GATE SKIP] {reason}", flush=True)
            continue
        accepted.append(task)
    return accepted


def main() -> None:
    parser = argparse.ArgumentParser(prog="molt", description="Molt self-iteration system")
    sub = parser.add_subparsers(dest="command")

    scout = sub.add_parser("scout", help="world discoverer: self snapshot -> GitHub/arXiv -> LLM -> requirements")
    scout.add_argument("--once", action="store_true", help="run a single cycle and exit")
    scout.add_argument(
        "--interval",
        type=int,
        default=None,
        help="seconds between cycles (default: settings.interval_seconds / MOLT_SCOUT_INTERVAL_SECONDS, 7200)",
    )
    scout.add_argument("--json", action="store_true", help="print only the JSON summary (with --once)")

    steward = sub.add_parser("steward", help="task manager loop + LLM (creates/reviews tasks, requests deploy)")
    steward.add_argument("--interval", type=float, default=2.0)

    artisan = sub.add_parser("artisan", help="worker: leases tasks, edits code in a worktree, runs tests")
    artisan.add_argument("--idle", type=float, default=2.0)

    anchor = sub.add_parser("anchor", help="fixed supervisor: runs versions from snapshots, deploys/rolls back")
    anchor.add_argument("--interval", type=float, default=2.0)

    nova = sub.add_parser("nova", help="incubation (P2): seed/list/run/supervise/graduate instances")
    nova_sub = nova.add_subparsers(dest="action")
    ns = nova_sub.add_parser("seed")
    ns.add_argument("seed_file")
    ns.add_argument("--slug", default="")
    ns.add_argument("--user", default="operator")
    nova_sub.add_parser("list")
    nr = nova_sub.add_parser("run")
    nr.add_argument("profile")
    nr.add_argument("--cycles", type=int, default=1)
    nsp = nova_sub.add_parser("supervise")
    nsp.add_argument("profile")
    nsp.add_argument("--interval", type=float, default=900)
    ng = nova_sub.add_parser("graduate")
    ng.add_argument("profile")
    ng.add_argument("--user", default="admin")
    na = nova_sub.add_parser("archive")
    na.add_argument("profile")
    na.add_argument("--user", default="admin")
    nst = nova_sub.add_parser("stop")
    nst.add_argument("profile")
    nrz = nova_sub.add_parser("resume")
    nrz.add_argument("profile")
    nrz.add_argument("--user", default="admin")

    dashboard = sub.add_parser("dashboard", help="read-only auto-refreshing HTML status dashboard")
    dashboard.add_argument("--host", default="127.0.0.1")
    dashboard.add_argument("--port", type=int, default=8899)

    gate = sub.add_parser("deploy-gate", help="hidden audit deploy gate: reject relaxed-assertion patches")
    gate.add_argument("--diff", required=True, help="path to unified diff file")
    gate.add_argument("--visible-passed", dest="visible_passed", action="store_true", default=True)

    guard = sub.add_parser("guard-diff", help="flag diffs that weaken verification")
    guard.add_argument("--diff", required=True, help="path to unified diff file")

    guard_verdict = sub.add_parser("guard-verdict", help="check verdict quotes appear verbatim in artifacts")
    guard_verdict.add_argument("--verdict", required=True, help="path to verdict JSON file")
    guard_verdict.add_argument("--artifacts", required=True, help="path to artifacts JSON file")

    backup = sub.add_parser("backup", help="create a verified ledger backup (VACUUM INTO) and prune old ones")
    backup.add_argument("--keep", type=int, default=None, help="number of backups to keep (default 10)")

    restore = sub.add_parser("restore", help="restore the ledger from a verified backup (keeps a safety copy)")
    restore.add_argument("path", help="backup file to restore")
    restore.add_argument("--keep", type=int, default=None, help="number of backups to keep (default 10)")

    retention = sub.add_parser("retention", help="plan or apply retention for versions/artifacts/worktrees/backups")
    retention.add_argument("--apply", action="store_true", help="execute the plan (default: dry run)")
    retention.add_argument("--keep-versions", dest="keep_versions", type=int, default=None)
    retention.add_argument("--keep-backups", dest="keep_backups", type=int, default=None)
    retention.add_argument("--artifact-ttl-days", dest="artifact_ttl_days", type=int, default=None)
    retention.add_argument("--json", action="store_true", help="print JSON")

    doctor_cmd = sub.add_parser("doctor", help="run readiness checks (env, ledger, audit chain, snapshots, heartbeats, disk)")
    doctor_cmd.add_argument("--json", action="store_true", help="print JSON")

    bench = sub.add_parser("benchmark", help="verify benchmark manifest content hashes")
    bench.add_argument("--manifest", required=True, help="path to benchmark manifest JSON")
    bench.add_argument(
        "--eval-set",
        dest="eval_set",
        choices=("main", "heldout"),
        default="main",
        help="select evaluation manifest for self-evaluation (main or isolated heldout)",
    )

    deploy_cmd = sub.add_parser("deploy", help="deploy a version with anchor health pre-check")
    deploy_cmd.add_argument("--version", required=True, help="version anchor (integer timestamp string)")
    deploy_cmd.add_argument("--ttl", type=float, default=3600.0, help="health window in seconds (default 3600)")

    args = parser.parse_args()
    settings = Settings.load()

    def log(message: str) -> None:
        print(message, flush=True)

    role_log: Callable[[str], None] = log
    if args.command in ("scout", "steward", "artisan", "anchor"):
        from .logging_utils import make_log

        role_log = make_log(args.command)

    if args.command == "scout":
        from .scout import run_cycle, scout_forever

        if args.once:
            summary = run_cycle(settings, log=None if args.json else role_log)
            print(json.dumps(summary, ensure_ascii=False, indent=2))
        else:
            scout_forever(settings, interval=args.interval, log=role_log)
    elif args.command == "steward":
        from .steward import steward_forever

        steward_forever(settings, interval=args.interval, log=role_log)
    elif args.command == "artisan":
        from .artisan import artisan_forever

        artisan_forever(settings, idle_seconds=args.idle, log=role_log)
    elif args.command == "anchor":
        from . import workshop as _workshop
        from .anchor import anchor_forever

        blocked = _workshop.guard_start(settings, _workshop.SELF_ID)
        if blocked:
            print(f"refused: {blocked}", file=sys.stderr)
            raise SystemExit(2)
        anchor_forever(settings, interval=args.interval, log=role_log)
    elif args.command == "nova":
        from . import workspace as _ws

        if args.action in ("run", "supervise"):
            # MOLT_WORKSPACE must be set BEFORE any module that freezes its profile at import
            # time: importing workshop pulls in console_actions -> planner/steward -> sandbox,
            # whose module-level _PROFILE would otherwise stay pinned to 'self' (wrong heartbeat
            # namespace, wrong sandbox policy and prompts).
            _ws.get_profile(args.profile, settings.state_dir)
            os.environ[_ws.WORKSPACE_ENV] = args.profile
            settings = Settings.load()
            from . import workshop as _workshop

            blocked = _workshop.guard_start(settings, args.profile)
            if blocked:
                print(f"refused: {blocked}", file=sys.stderr)
                raise SystemExit(2)
            from . import nova as nova_mod
        else:
            from . import nova as nova_mod

        if args.action == "seed":
            seed_text = Path(args.seed_file).read_text(encoding="utf-8")
            result = nova_mod.seed_project(settings, seed_text, username=args.user, slug=args.slug)
            print(json.dumps(result, ensure_ascii=False, indent=2))
        elif args.action == "list":
            print(json.dumps(nova_mod.instances(settings), ensure_ascii=False, indent=2))
        elif args.action in ("run", "supervise"):
            from .logging_utils import make_log
            import pathlib

            log_dir = pathlib.Path(settings.state_dir) / "logs" / args.profile
            log_dir.mkdir(parents=True, exist_ok=True)
            stream = (log_dir / "nova.log").open("a", encoding="utf-8")
            nlog = make_log("nova", stream=stream)
            from .ledger import Ledger as _Led

            led = _Led(settings.ledger_path)
            try:
                if args.action == "run":
                    summary = nova_mod.incubate_once(settings, led, nlog, cycles=args.cycles)
                    nlog(json.dumps(summary, ensure_ascii=False))
                    print(json.dumps(summary, ensure_ascii=False, indent=2))
                else:
                    led.set_meta(f"nova_stop.{args.profile}", "0")
                    nova_mod.supervise(settings, args.profile, args.interval, nlog)
            finally:
                led.close()
        elif args.action == "graduate":
            print(json.dumps(nova_mod.graduate(settings, args.profile, args.user), ensure_ascii=False, indent=2))
        elif args.action == "archive":
            print(json.dumps(nova_mod.update_status(settings, args.profile, "archived", args.user, reason="manual archive"), ensure_ascii=False, indent=2))
        elif args.action == "resume":
            print(json.dumps(nova_mod.resume(settings, args.profile, args.user), ensure_ascii=False, indent=2))
        elif args.action == "stop":
            from .ledger import Ledger as _Led

            led = _Led(settings.ledger_path)
            try:
                led.set_meta(f"nova_stop.{args.profile}", "1")
            finally:
                led.close()
            print(json.dumps({"ok": True, "stopped": args.profile}, ensure_ascii=False))
    elif args.command == "dashboard":
        from .dashboard import serve

        serve(settings, host=args.host, port=args.port)
    elif args.command == "deploy-gate":
        from pathlib import Path

        from . import hidden_audit

        diff_text = Path(args.diff).read_text(encoding="utf-8")
        result = hidden_audit.run_deploy_gate(diff_text, visible_passed=args.visible_passed)
        print(result["output"])
        raise SystemExit(result["exit_code"])
    elif args.command == "guard-diff":
        from pathlib import Path

        from .verifier_guard import flag_verification_bypass

        markers = flag_verification_bypass(Path(args.diff).read_text(encoding="utf-8"))
        print(json.dumps(markers, ensure_ascii=False))
        raise SystemExit(1 if markers else 0)
    elif args.command == "guard-verdict":
        from pathlib import Path

        from .verdict_evidence import check_verdict_evidence

        verdict = json.loads(Path(args.verdict).read_text(encoding="utf-8"))
        artifacts = json.loads(Path(args.artifacts).read_text(encoding="utf-8"))
        unverified = check_verdict_evidence(verdict, artifacts)
        print(json.dumps(unverified, ensure_ascii=False))
        raise SystemExit(1 if unverified else 0)
    elif args.command == "backup":
        from . import maintenance

        keep = args.keep if args.keep is not None else maintenance.DEFAULT_KEEP_BACKUPS
        info = maintenance.backup_ledger(settings, keep=keep)
        print(json.dumps(info, ensure_ascii=False, indent=2))
        if info["integrity"] != "ok" or not info["audit_ok"]:
            raise SystemExit(1)
    elif args.command == "restore":
        from . import maintenance

        keep = args.keep if args.keep is not None else maintenance.DEFAULT_KEEP_BACKUPS
        try:
            info = maintenance.restore_ledger(settings, args.path, keep=keep)
        except (FileNotFoundError, ValueError, RuntimeError) as exc:
            print(f"restore failed: {exc}")
            raise SystemExit(1)
        print(json.dumps(info, ensure_ascii=False, indent=2))
        if not info["audit_ok"]:
            raise SystemExit(1)
    elif args.command == "retention":
        from . import maintenance

        plan = maintenance.retention_plan(
            settings,
            keep_versions=args.keep_versions if args.keep_versions is not None else maintenance.DEFAULT_KEEP_VERSIONS,
            keep_backups=args.keep_backups if args.keep_backups is not None else maintenance.DEFAULT_KEEP_BACKUPS,
            artifact_ttl_days=(
                args.artifact_ttl_days if args.artifact_ttl_days is not None else maintenance.DEFAULT_ARTIFACT_TTL_DAYS
            ),
        )
        removed = maintenance.apply_retention(settings, plan) if args.apply else None
        if args.json:
            payload: dict[str, object] = {"applied": bool(args.apply), "plan": plan}
            if removed is not None:
                payload["removed"] = removed
            print(json.dumps(payload, ensure_ascii=False, indent=2))
        else:
            mode = "APPLIED" if args.apply else "DRY RUN (pass --apply to delete)"
            print(f"retention: {mode} | reclaimable {plan['reclaim_bytes']} bytes")
            print(f"  versions remove: {[v['name'] for v in plan['versions']['remove']]}")
            print(f"  artifacts remove: {[a['name'] for a in plan['artifacts']]}")
            print(f"  worktrees remove: {plan['worktrees']}")
            print(f"  backups remove: {plan['backups']}")
            if removed is not None:
                print(f"  errors: {removed['errors']}")
    elif args.command == "doctor":
        from . import doctor as doctor_module

        checks = doctor_module.collect_checks(settings)
        report = doctor_module.ready(checks)
        if args.json:
            print(json.dumps(report, ensure_ascii=False, indent=2))
        else:
            print(doctor_module.format_report(checks))
        raise SystemExit(0 if report["ok"] else 1)
    elif args.command == "deploy":
        from .anchor_health import check_anchor_health
        import time as _time

        if not check_anchor_health(args.version, _time.time(), args.ttl):
            print("[BLOCKED]")
            sys.exit(1)
        print(f"deploy allowed: version={args.version}")
    elif args.command == "benchmark":
        from pathlib import Path

        from . import heldout, world

        manifest = heldout.eval_manifest(use_heldout=args.eval_set == "heldout")
        entries = world.load_manifest(Path(args.manifest))
        print(
            json.dumps(
                {
                    "eval_set": args.eval_set,
                    "config": manifest["config"],
                    "root": manifest["root"],
                    "entries": len(entries),
                },
                ensure_ascii=False,
            )
        )
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
