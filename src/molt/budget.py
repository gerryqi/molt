"""LLM call budget with persisted state plus per-source fetch budgets (B-07).

`LlmBudget` is a hard daily cap on LLM calls stored in the state directory so a restart resumes the
spent count. `consume()`/`reserve()` return False at the cap and expose `end_reason == "exhausted"`
so logs/console can distinguish `budget_exhausted` from ordinary failures.

`SourceBudget` merges per-source daily request limits with persisted 429 cooldowns for arXiv/GitHub
into one view consumed by world fetchers and exposed by the console.
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

DEFAULT_DAILY_BUDGET = 120
DEFAULT_DAILY_TOKEN_BUDGET = 1_500_000
DEFAULT_SOURCE_LIMITS: dict[str, int] = {"arxiv": 10, "github": 30}


def daily_budget_file(now: float | None = None) -> str:
    """Per-day budget file name so the counter resets every UTC day."""
    return f"llm_budget_{time.strftime('%Y%m%d', time.gmtime(now))}.json"


def daily_budget(
    state_dir: Path | str, max_calls: int = DEFAULT_DAILY_BUDGET, now: float | None = None
) -> "LlmBudget":
    return LlmBudget(max_calls=max_calls, state_dir=state_dir, name=daily_budget_file(now))


def day_cap(settings: Any, led: Any = None) -> int:
    """Effective daily LLM call cap: runtime `llm.daily_budget` > Settings.llm_budget_max."""
    raw = getattr(settings, "llm_budget_max", None)
    fallback = DEFAULT_DAILY_BUDGET if raw is None else max(0, int(raw))
    if led is None:
        return fallback
    try:
        from . import runtime_settings

        value, source = runtime_settings.effective(led, "llm.daily_budget")
        if source in ("console", "env"):
            return int(value)
    except Exception:
        pass
    return fallback


def role_cap(settings: Any, led: Any, role: str) -> int:
    """Cap for one role: scouts keep the full pool, everyone else stops at (cap - scout reserve)."""
    cap = day_cap(settings, led)
    if cap <= 0 or not role or str(role) == "scout":
        return cap
    reserve = 0
    if led is not None:
        try:
            from . import runtime_settings

            reserve = int(runtime_settings.get_int(led, "scout.llm_reserve", 0))
        except Exception:
            reserve = 0
    allowed = max(0, cap - max(0, reserve))
    return allowed if allowed > 0 else -1  # negative = no calls allowed (0 would mean unlimited)


def token_cap(settings: Any, led: Any) -> int:
    """Daily token cap from runtime `llm.daily_token_budget` (0 = unlimited)."""
    try:
        from . import runtime_settings

        return int(runtime_settings.get_int(led, "llm.daily_token_budget", DEFAULT_DAILY_TOKEN_BUDGET))
    except Exception:
        return DEFAULT_DAILY_TOKEN_BUDGET


def tokens_used_today(led: Any) -> int:
    """Tokens spent since 00:00 UTC, straight from the llm_trace ledger."""
    day = time.strftime("%Y-%m-%d", time.gmtime())
    rows = led.rows("SELECT COALESCE(SUM(tokens), 0) AS n FROM llm_trace WHERE ts >= ?", (day,))
    return int(rows[0]["n"] or 0)


def tokens_by_purpose(led: Any) -> dict[str, dict[str, int]]:
    """Today's LLM spend per purpose: {"candidate_diff": {"calls": 3, "tokens": 33000}, ...}."""
    day = time.strftime("%Y-%m-%d", time.gmtime())
    try:
        rows = led.rows(
            "SELECT purpose, COUNT(*) AS n, COALESCE(SUM(tokens), 0) AS tok FROM llm_trace "
            "WHERE ts >= ? GROUP BY purpose ORDER BY tok DESC",
            (day,),
        )
    except Exception:
        return {}
    return {str(r["purpose"]): {"calls": int(r["n"]), "tokens": int(r["tok"])} for r in rows}


def tokens_exhausted(settings: Any, led: Any) -> bool:
    cap = token_cap(settings, led)
    if cap <= 0:
        return False
    try:
        return tokens_used_today(led) >= cap
    except Exception:
        return False


def consume_daily(settings: Any, led: Any, n: int = 1, *, role: str = "") -> bool:
    """Consume ``n`` LLM calls from the shared daily budget (runtime-setting aware)."""
    return daily_budget(Path(settings.state_dir), role_cap(settings, led, role)).consume(n)


class LlmBudget:
    """Persistent call budget. `consume()` succeeds only while under `max_calls`."""

    def __init__(self, max_calls: int, state_dir: Path | str | None = None, name: str = "llm_budget.json") -> None:
        raw = int(max_calls)
        self.unlimited = raw == 0  # 0 = unlimited; negative = no calls allowed
        self.max_calls = raw if raw > 0 else 0
        self.state_dir = Path(state_dir) if state_dir is not None else Path(".")
        self.state_path = self.state_dir / name
        self._calls = self._load()

    def _load(self) -> int:
        try:
            data = json.loads(self.state_path.read_text(encoding="utf-8"))
            return max(0, int(data.get("calls", 0)))
        except Exception:
            return 0

    def _save(self) -> None:
        try:
            self.state_dir.mkdir(parents=True, exist_ok=True)
            self.state_path.write_text(
                json.dumps(
                    {
                        "calls": self._calls,
                        "max_calls": self.max_calls,
                        "end_reason": self.end_reason,
                    }
                ),
                encoding="utf-8",
            )
        except Exception:
            pass

    @property
    def calls(self) -> int:
        return self._calls

    @property
    def exhausted(self) -> bool:
        return (not self.unlimited) and self._calls >= self.max_calls

    @property
    def end_reason(self) -> str:
        return "exhausted" if self.exhausted else ""

    def remaining(self) -> int | None:
        if self.unlimited:
            return None
        return max(0, self.max_calls - self._calls)

    def consume(self, n: int = 1) -> bool:
        need = max(1, int(n))
        if self.unlimited:
            self._calls += need
            self._save()
            return True
        if self._calls + need > self.max_calls:
            return False
        self._calls += need
        self._save()
        return True

    def reserve(self, n: int = 1) -> bool:
        """Reserve ``n`` calls up-front (same hard cap semantics as consume)."""
        return self.consume(n)

    def snapshot(self) -> dict[str, Any]:
        return {
            "calls": self._calls,
            "max_calls": self.max_calls,
            "unlimited": self.unlimited,
            "remaining": self.remaining(),
            "exhausted": self.exhausted,
            "end_reason": self.end_reason,
            "state_file": self.state_path.name,
        }


def source_budget_file(now: float | None = None) -> str:
    return f"source_budget_{time.strftime('%Y%m%d', time.gmtime(now))}.json"


def source_budget(
    state_dir: Path | str,
    limits: dict[str, int] | None = None,
    now: float | None = None,
) -> "SourceBudget":
    return SourceBudget(state_dir, limits=limits, name=source_budget_file(now))


class SourceBudget:
    """Per-source daily request budget + persisted 429 cooldowns (single view for world fetchers)."""

    def __init__(
        self,
        state_dir: Path | str,
        limits: dict[str, int] | None = None,
        name: str = "source_budget.json",
    ) -> None:
        self.state_dir = Path(state_dir)
        self.state_path = self.state_dir / name
        merged = dict(DEFAULT_SOURCE_LIMITS)
        merged.update({str(k): max(0, int(v)) for k, v in (limits or {}).items()})
        self.limits = merged
        self._data = self._load()

    def _load(self) -> dict[str, Any]:
        try:
            data = json.loads(self.state_path.read_text(encoding="utf-8"))
            if isinstance(data, dict) and isinstance(data.get("sources"), dict):
                return {"sources": data["sources"]}
        except Exception:
            pass
        return {"sources": {}}

    def _save(self) -> None:
        try:
            self.state_dir.mkdir(parents=True, exist_ok=True)
            self.state_path.write_text(json.dumps(self._data, sort_keys=True), encoding="utf-8")
        except Exception:
            pass

    def _entry(self, source: str) -> dict[str, Any]:
        entry = self._data["sources"].setdefault(
            source, {"calls": 0, "errors": 0, "throttled": 0, "cooldown_until": 0.0}
        )
        return entry

    def limit_for(self, source: str) -> int:
        return int(self.limits.get(source, 0))

    def check(self, source: str, *, now: float | None = None) -> dict[str, Any]:
        current = time.time() if now is None else float(now)
        entry = self._entry(source)
        limit = self.limit_for(source)
        cooldown_until = float(entry.get("cooldown_until", 0.0) or 0.0)
        cooldown_remaining = int(max(0.0, cooldown_until - current))
        calls = int(entry.get("calls", 0) or 0)
        if cooldown_remaining > 0:
            reason = "cooldown"
        elif limit and calls >= limit:
            reason = "budget"
        else:
            reason = ""
        return {
            "allowed": not reason,
            "reason": reason,
            "cooldown_remaining": cooldown_remaining,
            "calls": calls,
            "limit": limit,
        }

    def consume(self, source: str, *, now: float | None = None) -> bool:
        if not self.check(source, now=now)["allowed"]:
            return False
        entry = self._entry(source)
        entry["calls"] = int(entry.get("calls", 0) or 0) + 1
        self._save()
        return True

    def note_error(self, source: str, *, now: float | None = None) -> None:
        entry = self._entry(source)
        entry["errors"] = int(entry.get("errors", 0) or 0) + 1
        self._save()

    def note_429(self, source: str, cooldown_seconds: int, *, now: float | None = None) -> None:
        current = time.time() if now is None else float(now)
        entry = self._entry(source)
        entry["throttled"] = int(entry.get("throttled", 0) or 0) + 1
        entry["cooldown_until"] = current + max(0, int(cooldown_seconds))
        self._save()

    def view(self, *, now: float | None = None) -> dict[str, Any]:
        current = time.time() if now is None else float(now)
        sources: dict[str, Any] = {}
        names = sorted(set(self.limits) | set(self._data["sources"]))
        for name in names:
            state = self.check(name, now=current)
            entry = self._entry(name)
            sources[name] = {
                "calls": state["calls"],
                "limit": state["limit"],
                "remaining": max(0, state["limit"] - state["calls"]) if state["limit"] else None,
                "errors": int(entry.get("errors", 0) or 0),
                "throttled": int(entry.get("throttled", 0) or 0),
                "cooldown_remaining": state["cooldown_remaining"],
                "exhausted": bool(state["limit"] and state["calls"] >= state["limit"]),
                "cooling_down": state["cooldown_remaining"] > 0,
            }
        return {
            "sources": sources,
            "any_cooldown": any(item["cooling_down"] for item in sources.values()),
            "any_exhausted": any(item["exhausted"] for item in sources.values()),
        }
