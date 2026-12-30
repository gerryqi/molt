"""World monitor sources: GitHub releases and arXiv (read-only, metadata only).

自我修改规则：自我修改不得读取或修改隐藏审计集，隐藏审计集路径不在候选补丁 diff 白名单内。
"""

from __future__ import annotations

import hashlib
import json
import re
import time
from datetime import datetime, timedelta, timezone
import urllib.error
import urllib.parse
import urllib.request
import warnings
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Callable

from . import workspace as _workspace

from .budget import source_budget

from .config import Settings
from .recovery_store import RecoveryStore

ARXIV_MIN_INTERVAL_SECONDS = 2
ARXIV_COOLDOWN_SECONDS = 60
GITHUB_COOLDOWN_SECONDS = 900
_ARXIV_COOLDOWN_UNTIL = 0.0


def _bump_arxiv_stat(key: str) -> None:
    stats = globals().get("WORLD_SOURCE_STATS")
    if not isinstance(stats, dict):
        return
    source = stats.get("arxiv")
    if not isinstance(source, dict):
        return
    source[key] = int(source.get(key, 0)) + 1


ATOM_NS = {"a": "http://www.w3.org/2005/Atom"}
ARXIV_RSS_URL = "https://rss.arxiv.org/rss/cs.AI"

# 隐藏审计集目录前缀：任何命中这些前缀的路径都不属于候选补丁的 diff 白名单。
HIDDEN_AUDIT_PREFIXES = (
    "evaluation/hidden_audit/",
    "evaluation/audit_hidden/",
    "evaluation/hidden_audit",
    "evaluation/audit_hidden",
)

# 候选补丁 diff 白名单前缀（来自活动 WorkspaceProfile；self = src/molt/, tests/auto/）。
DIFF_WHITELIST_PREFIXES = _workspace.current().diff_prefixes

WORLD_SOURCE_STATS: dict[str, dict[str, int]] = {
    "arxiv": {"count": 0, "errors": 0},
    "github": {"count": 0, "errors": 0},
}


def is_path_whitelisted(path: str) -> bool:
    """Return True only for allowed diff paths; hidden audit set paths are always rejected."""
    normalized = str(path or "").replace("\\", "/").strip()
    while normalized.startswith("./"):
        normalized = normalized[2:]
    if not normalized:
        return False
    lowered = normalized.lower()
    for prefix in HIDDEN_AUDIT_PREFIXES:
        if lowered.startswith(prefix.lower()):
            return False
    return any(lowered.startswith(prefix.lower()) for prefix in DIFF_WHITELIST_PREFIXES)


def build_knowledge_entry(
    entry: dict[str, Any], active_version: str = ""
) -> dict[str, Any]:
    """Return a copy of the knowledge entry with version stamped from active_version."""
    record = dict(entry)
    current = str(active_version or "")
    record["version"] = current if current else ""
    return record


def append_knowledge(
    store: list[dict[str, Any]], entry: dict[str, Any], active_version: str = ""
) -> dict[str, Any]:
    """Append a knowledge entry to store, stamping its version field."""
    record = build_knowledge_entry(entry, active_version)
    store.append(record)
    return record


RECOVERY_CASES = RecoveryStore()


class RecoveryLedger:
    """Append-only recovery-case ledger: failed signature -> successful edit summary."""

    def __init__(self) -> None:
        self._entries: list[dict[str, Any]] = []

    def write(
        self,
        failed_signature: str,
        edit_summary: str,
        *,
        task_id: str = "",
    ) -> dict[str, Any]:
        record = {
            "kind": "recovery_case",
            "failed_signature": str(failed_signature or "").strip(),
            "edit_summary": str(edit_summary or "").strip(),
            "task_id": str(task_id or ""),
            "created_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        }
        self._entries.append(record)
        return record

    def entries(self) -> list[dict[str, Any]]:
        return list(self._entries)

    def find(self, signature: str) -> list[dict[str, Any]]:
        sig = str(signature or "").strip()
        if not sig:
            return []
        return [
            e
            for e in self._entries
            if e.get("kind") == "recovery_case" and sig in str(e.get("failed_signature", ""))
        ]

    def build_prompt(self, signature: str, limit: int = 3) -> str:
        matches = self.find(signature)
        if not matches:
            return ""
        recent = matches[-max(1, int(limit)):]
        lines = ["恢复经验（同类失败的成功修复案例）："]
        for idx, entry in enumerate(recent, 1):
            lines.append(
                f"[{idx}] 失败签名: {entry.get('failed_signature', '')}\n"
                f"    修复摘要: {entry.get('edit_summary', '')}"
            )
        return "\n".join(lines)


def _get(url: str, headers: dict[str, str] | None = None, timeout: int = 20) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": "molt-world/0.1", **(headers or {})})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read()


def _record_recovery(store: Any, record: dict[str, Any]) -> None:
    attempts = (lambda: store.write(record), lambda: store.write(**record))
    for attempt in attempts:
        try:
            attempt()
        except Exception:
            continue
        try:
            if store.find_by_step(record["failed_step"]):
                return
        except Exception:
            return


WORLD_ERROR_EVENTS: list[dict[str, Any]] = []


def _http_error_status(exc: Exception) -> int | None:
    if isinstance(exc, urllib.error.HTTPError):
        try:
            return int(exc.code)
        except (TypeError, ValueError):
            return None
    return None


def _is_non_retryable_4xx(status: int | None) -> bool:
    return status is not None and 400 <= status < 500 and status != 429


# --- Daily fetch cache (fetch/consume decoupling) ----------------------------
# Without this, every restart or fast poll cycle re-runs full source sweeps and
# burns the per-day source budget within hours (observed 2026-12-29: four deploys
# drained arxiv 10 + github 30 before evening, leaving the loop idle). A fresh
# cache short-circuits network calls entirely: one real sweep per `refresh_seconds`.
WORLD_CACHE_NAME = "world_cache.json"
WORLD_DEFAULT_REFRESH_SECONDS = 21600  # 6h
_FEED_INBOX_NAME = "world_feed.json"
_FEED_LIMIT = 50

# True once any source actually issued an HTTP request during the current sweep;
# only executed sweeps are worth caching (budget/cooldown skips must allow retry).
_SWEEP = {"executed": False}


def _mark_executed() -> None:
    _SWEEP["executed"] = True


def _scoped_state_name(name: str, workspace_id: str | None = None) -> str:
    """World cache/feed/cursor files are per-workspace; self keeps the historical names."""
    wid = workspace_id or _workspace.current_id()
    if wid == "self":
        return name
    stem, _, ext = name.rpartition(".")
    return f"{stem}.{wid}.{ext}"


def scoped_state_path(state_dir: Path | str, name: str, workspace_id: str | None = None) -> Path:
    return Path(state_dir) / _scoped_state_name(name, workspace_id)


def _world_cache_path(state_dir: Path | None) -> Path | None:
    return Path(state_dir) / _scoped_state_name(WORLD_CACHE_NAME) if state_dir is not None else None


def _load_world_cache(path: Path | None, refresh_seconds: int, now: float) -> list[dict[str, Any]] | None:
    """Return cached items when the cache is younger than refresh_seconds, else None."""
    if path is None or refresh_seconds <= 0:
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None
    if not isinstance(data, dict) or not isinstance(data.get("items"), list):
        return None
    try:
        ts = float(data.get("ts", 0))
    except (TypeError, ValueError):
        return None
    if now - ts > refresh_seconds:
        return None
    items = [i for i in data["items"] if isinstance(i, dict) and i.get("external_id")]
    return items


def _save_world_cache(path: Path | None, items: list[dict[str, Any]], now: float) -> None:
    if path is None:
        return
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps({"ts": now, "items": items}, ensure_ascii=False), encoding="utf-8"
        )
    except Exception:
        pass


def _load_feed_inbox(state_dir: Path | None, *, consume: bool = True) -> list[dict[str, Any]]:
    """Read operator-fed items (consume-once by default; non-consuming peek when consume=False)."""
    if state_dir is None:
        return []
    path = Path(state_dir) / _scoped_state_name(_FEED_INBOX_NAME)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return []
    rows = data.get("items", []) if isinstance(data, dict) else []
    if not rows:
        return []
    if consume:
        try:
            path.write_text(json.dumps({"items": []}), encoding="utf-8")
        except Exception:
            return []
    return [i for i in rows if isinstance(i, dict) and i.get("external_id")]


def _write_feed_inbox(state_dir: Path | None, items: list[dict[str, Any]]) -> None:
    if state_dir is None:
        return
    path = Path(state_dir) / _scoped_state_name(_FEED_INBOX_NAME)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"items": items[-_FEED_LIMIT:]}, ensure_ascii=False), encoding="utf-8")
    except Exception:
        pass


def append_feed_item(
    state_dir: Path | None, item: dict[str, Any], inbox_name: str | None = None
) -> int:
    """Queue one normalized operator feed item; returns inbox depth."""
    if state_dir is None:
        raise ValueError("state_dir required")
    name = inbox_name or _scoped_state_name(_FEED_INBOX_NAME)
    path = Path(state_dir) / name
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        rows = data.get("items", []) if isinstance(data, dict) else []
    except Exception:
        rows = []
    rows = [r for r in rows if isinstance(r, dict) and r.get("external_id")]
    if any(r.get("external_id") == item.get("external_id") for r in rows):
        return len(rows)  # same content already queued
    rows.append(item)
    rows = rows[-_FEED_LIMIT:]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"items": rows[-_FEED_LIMIT:]}, ensure_ascii=False), encoding="utf-8")
    return min(len(rows), _FEED_LIMIT)


def _source_from_url(url: str) -> str:
    text = str(url or "")
    if "arxiv.org" in text:
        return "arxiv"
    if "github.com" in text:
        return "github"
    return "world"


def _record_fetch_abort(source: str, status: int, url: str) -> dict[str, Any]:
    event = {
        "event": "fetch_aborted",
        "source": str(source or "world"),
        "status": int(status),
        "url": str(url or ""),
    }
    WORLD_ERROR_EVENTS.append(event)
    return event


def get_with_recovery(
    url: str,
    headers: dict[str, str] | None = None,
    timeout: int = 20,
    store: Any | None = None,
    task_id: str = "world",
    source: str | None = None,
) -> bytes:
    """HTTP GET: do not retry deterministic 4xx; retry 429/5xx once and record recovery."""
    first_exc: Exception | None = None
    try:
        return _get(url, headers=headers, timeout=timeout)
    except Exception as exc:
        first_exc = exc
        status = _http_error_status(exc)
        if _is_non_retryable_4xx(status):
            _record_fetch_abort(source or _source_from_url(url), status or 0, url)
            raise
    try:
        body = _get(url, headers=headers, timeout=timeout)
    except Exception:
        raise first_exc
    target = RECOVERY_CASES if store is None else store
    record = {
        "failed_step": "world_http_get",
        "retry_action": "retry_once",
        "error": f"{type(first_exc).__name__}: {first_exc}",
        "task_id": task_id,
    }
    _record_recovery(target, record)
    return body


def _clean(text: str | None) -> str:
    return " ".join((text or "").split())


def _split_arxiv_id(raw_id: str) -> tuple[str, str]:
    text = _clean(raw_id)
    base = text
    for marker in ("/abs/", "/pdf/"):
        pos = text.find(marker)
        if pos != -1:
            base = text[pos + len(marker):]
            break
    else:
        if base.startswith("arxiv:"):
            base = base[len("arxiv:"):]
    base = base.strip("/")
    if base.lower().endswith(".pdf"):
        base = base[:-4]
    match = re.match(r"^(.*?)(?:v(\d+))?$", base)
    if match:
        base = match.group(1)
        version = f"v{match.group(2)}" if match.group(2) else ""
    else:
        version = ""
    return base or text, version


# --- arXiv -------------------------------------------------------------------


def _arxiv_ts(value: str) -> str:
    digits = re.sub(r"[^0-9]", "", value or "")
    if len(digits) >= 12:
        return digits[:12]
    if len(digits) >= 8:
        return digits[:8] + "0000"
    return ""


def _load_cursors(path: Path) -> dict[str, str]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return {str(k): str(v) for k, v in data.items() if v}
    except Exception:
        pass
    return {}


def _save_cursors(path: Path, cursors: dict[str, str]) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(cursors, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        pass


def fetch_arxiv(
    queries: tuple[str, ...],
    per_query: int = 20,
    timeout: int = 25,
    log: Callable[[str], None] | None = None,
    state_dir: Path | None = None,
    max_queries: int | None = None,
) -> list[dict[str, Any]]:
    global _ARXIV_COOLDOWN_UNTIL
    log = log or (lambda _m: None)
    items: list[dict[str, Any]] = []
    cursor_path = (
        Path(state_dir) / _scoped_state_name("world_cursors.json") if state_dir is not None else None
    )
    cursors = _load_cursors(cursor_path) if cursor_path is not None else {}
    source_gate = source_budget(state_dir) if state_dir is not None else None
    now_dt = datetime.now(timezone.utc)
    now_str = now_dt.strftime("%Y%m%d%H%M")
    default_start = (now_dt - timedelta(days=14)).strftime("%Y%m%d%H%M")
    updated = dict(cursors)
    rotation_path = (
        Path(state_dir) / _scoped_state_name("world_rotation.json") if state_dir is not None else None
    )
    if max_queries is not None and max_queries > 0 and len(queries) > 0:
        last_index = _load_rotation_index(rotation_path) if rotation_path else 0
        n = len(queries)
        last_index = last_index % n
        active_indices = [(last_index + i) % n for i in range(min(max_queries, n))]
        active_queries = [queries[i] for i in active_indices]
    else:
        active_queries = list(queries)
        active_indices = list(range(len(queries)))
        rotation_path = None
    made_request = False
    executed_count = 0
    for query in active_queries:
        if _ARXIV_COOLDOWN_UNTIL > time.time():
            _bump_arxiv_stat("throttled")
            log(f"[world] arxiv cooling down, skip query {query!r}")
            continue
        if source_gate is not None:
            gate = source_gate.check("arxiv")
            if not gate["allowed"]:
                _bump_arxiv_stat("throttled")
                log(f"[world] arxiv source budget {gate['reason']}, skip query {query!r}")
                continue
            source_gate.consume("arxiv")
        if made_request:
            time.sleep(ARXIV_MIN_INTERVAL_SECONDS)
        made_request = True
        _mark_executed()
        executed_count += 1
        lower = _arxiv_ts(cursors.get(query, ""))
        start = lower or default_start
        date_range = f"submittedDate:[{start} TO {now_str}]"
        search_query = f"({query}) AND {date_range}" if str(query).strip() else date_range
        params = urllib.parse.urlencode(
            {
                "search_query": search_query,
                "sortBy": "submittedDate",
                "sortOrder": "descending",
                "max_results": str(per_query),
            }
        )
        url = f"https://export.arxiv.org/api/query?{params}"
        try:
            body = get_with_recovery(url, timeout=timeout)
            root = ET.fromstring(body)
        except Exception as exc:  # keep one bad query from killing the cycle
            if _http_error_status(exc) == 429:
                _ARXIV_COOLDOWN_UNTIL = time.time() + ARXIV_COOLDOWN_SECONDS
                if source_gate is not None:
                    source_gate.note_429("arxiv", ARXIV_COOLDOWN_SECONDS)
                log(f"[world] arxiv 429, cooling down for {ARXIV_COOLDOWN_SECONDS}s")
            elif source_gate is not None:
                source_gate.note_error("arxiv")
            _bump_arxiv_stat("errors")
            log(f"[world] arxiv query failed {query!r}: {type(exc).__name__}: {exc}")
            continue
        latest = lower
        for entry in root.findall("a:entry", ATOM_NS):
            raw_id = _clean(entry.findtext("a:id", default="", namespaces=ATOM_NS))
            if not raw_id:
                continue
            base_id, version = _split_arxiv_id(raw_id)
            published = _clean(entry.findtext("a:published", default="", namespaces=ATOM_NS))
            items.append(
                {
                    "external_id": f"arxiv:{base_id}",
                    "source": "arxiv",
                    "title": _clean(entry.findtext("a:title", default="", namespaces=ATOM_NS)),
                    "url": raw_id,
                    "summary": _clean(entry.findtext("a:summary", default="", namespaces=ATOM_NS))[:1200],
                    "published": published,
                    "version": version,
                }
            )
            _bump_arxiv_stat("count")
            ts = _arxiv_ts(published)
            if ts and (not latest or ts > latest):
                latest = ts
        if latest:
            updated[query] = latest
    if cursor_path is not None and updated != cursors:
        _save_cursors(cursor_path, updated)
    if rotation_path is not None and executed_count > 0:
        new_index = (last_index + executed_count) % len(queries) if max_queries else 0
        _save_rotation_index(rotation_path, new_index)
    return items


def fetch_arxiv_rss(
    timeout: int = 25,
    log: Callable[[str], None] | None = None,
) -> list[dict[str, Any]]:
    """Fetch the arXiv cs.AI RSS listing without spending search-API quota."""
    log = log or (lambda _m: None)
    items: list[dict[str, Any]] = []
    _mark_executed()
    try:
        body = _get(ARXIV_RSS_URL, timeout=timeout)
        root = ET.fromstring(body)
    except Exception as exc:  # keep one bad source from killing the cycle
        _bump_arxiv_stat("errors")
        log(f"[world] arxiv RSS failed: {type(exc).__name__}: {exc}")
        return []
    nodes = root.findall(".//item")
    if not nodes:
        nodes = root.findall("a:entry", ATOM_NS)
    for node in nodes:
        if node.tag.endswith("entry"):
            raw_link = _clean(node.findtext("a:id", default="", namespaces=ATOM_NS))
            title = _clean(node.findtext("a:title", default="", namespaces=ATOM_NS))
            summary = _clean(node.findtext("a:summary", default="", namespaces=ATOM_NS))
            published = _clean(node.findtext("a:published", default="", namespaces=ATOM_NS))
        else:
            raw_link = _clean(node.findtext("link", default=""))
            title = _clean(node.findtext("title", default=""))
            summary = _clean(node.findtext("description", default=""))
            published = _clean(node.findtext("pubDate", default=""))
        if not raw_link:
            continue
        base_id, version = _split_arxiv_id(raw_link)
        if not base_id:
            continue
        items.append(
            {
                "external_id": f"arxiv:{base_id}",
                "source": "arxiv",
                "title": title,
                "url": raw_link,
                "summary": summary[:1200],
                "published": published,
                "version": version,
            }
        )
        _bump_arxiv_stat("count")
    return items


def _load_rotation_index(path: Path | None) -> int:
    if path is None:
        return 0
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return int(data.get("last_index", 0))
    except Exception:
        return 0


def _save_rotation_index(path: Path, index: int) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"last_index": index}), encoding="utf-8")
    except Exception:
        pass


# --- Per-workspace world source overrides (console editable) ----------------

WORLD_SOURCES_FILE = "world_sources.json"
GITHUB_REPO_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*/[A-Za-z0-9][A-Za-z0-9_.-]*$")
MAX_WATCHLIST_ITEMS = 30
MAX_ARXIV_QUERIES = 20
MAX_SOURCE_TEXT = 200


def _world_sources_path(state_dir: Any) -> Path:
    return Path(state_dir) / WORLD_SOURCES_FILE


def load_source_overrides(state_dir: Any) -> dict[str, dict[str, list[str]]]:
    """Read `state/world_sources.json`: workspace_id -> {github_watchlist, arxiv_queries}."""
    if not state_dir:
        return {}
    path = _world_sources_path(state_dir)
    if not path.is_file():
        return {}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}
    out: dict[str, dict[str, list[str]]] = {}
    if isinstance(raw, dict):
        for wid, entry in raw.items():
            if not isinstance(entry, dict):
                continue
            clean: dict[str, list[str]] = {}
            for key in ("github_watchlist", "arxiv_queries"):
                vals = entry.get(key)
                if isinstance(vals, list):
                    clean[key] = [str(v).strip() for v in vals if str(v).strip()]
            if clean:
                out[str(wid)] = clean
    return out


def _clean_source_list(key: str, values: Any) -> list[str]:
    if values is None:
        return []
    if isinstance(values, str):
        values = values.splitlines()
    if not isinstance(values, (list, tuple)):
        raise ValueError(f"{key} must be a list of strings")
    items: list[str] = []
    for raw in values:
        text = str(raw).strip()
        if not text or text in items:
            continue
        if len(text) > MAX_SOURCE_TEXT:
            raise ValueError(f"{key} 条目过长（最多 {MAX_SOURCE_TEXT} 字）")
        if key == "github_watchlist" and not GITHUB_REPO_RE.match(text):
            raise ValueError(f"GitHub 仓库格式不合法：{text}（应为 owner/repo）")
        items.append(text)
    limit = MAX_WATCHLIST_ITEMS if key == "github_watchlist" else MAX_ARXIV_QUERIES
    if len(items) > limit:
        raise ValueError(f"{key} 最多支持 {limit} 条")
    return items


def set_source_overrides(
    state_dir: Any,
    workspace_id: str,
    *,
    github_watchlist: Any = None,
    arxiv_queries: Any = None,
) -> dict[str, list[str]]:
    """Persist a workspace's world-source overrides. Empty list clears that override."""
    if not state_dir:
        raise ValueError("state_dir is required")
    wid = str(workspace_id or _workspace.DEFAULT_WORKSPACE_ID)
    rows = load_source_overrides(state_dir)
    entry = dict(rows.get(wid) or {})
    if github_watchlist is not None:
        clean = _clean_source_list("github_watchlist", github_watchlist)
        if clean:
            entry["github_watchlist"] = clean
        else:
            entry.pop("github_watchlist", None)
    if arxiv_queries is not None:
        clean = _clean_source_list("arxiv_queries", arxiv_queries)
        if clean:
            entry["arxiv_queries"] = clean
        else:
            entry.pop("arxiv_queries", None)
    if entry:
        rows[wid] = entry
    else:
        rows.pop(wid, None)
    path = _world_sources_path(state_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(rows, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return entry


def apply_source_overrides(settings: Settings, workspace_id: str | None = None) -> Settings:
    """Return a copy of settings with the workspace's world-source overrides applied (hot)."""
    from dataclasses import replace

    state_dir = getattr(settings, "state_dir", None)
    if not state_dir:
        return settings
    wid = str(workspace_id or _workspace.current_id())
    entry = load_source_overrides(state_dir).get(wid) or {}
    if not entry:
        return settings
    watch = tuple(entry.get("github_watchlist") or ()) or tuple(settings.github_watchlist)
    queries = tuple(entry.get("arxiv_queries") or ()) or tuple(settings.arxiv_queries)
    return replace(settings, github_watchlist=watch, arxiv_queries=queries)


# --- GitHub ------------------------------------------------------------------


def fetch_github(settings: Settings, per_repo: int = 2, timeout: int = 20, log: Callable[[str], None] | None = None) -> list[dict[str, Any]]:
    log = log or (lambda _m: None)
    headers = {"Accept": "application/vnd.github+json"}
    if settings.github_token:
        headers["Authorization"] = f"Bearer {settings.github_token}"
    items: list[dict[str, Any]] = []
    source_gate = source_budget(settings.state_dir)
    for repo in settings.github_watchlist:
        gate = source_gate.check("github")
        if not gate["allowed"]:
            WORLD_SOURCE_STATS["github"]["errors"] += 1
            log(f"[world] github source budget {gate['reason']}, skip {repo}")
            continue
        source_gate.consume("github")
        _mark_executed()
        url = f"https://api.github.com/repos/{repo}/releases?per_page={per_repo}"
        try:
            data = json.loads(get_with_recovery(url, headers=headers, timeout=timeout).decode("utf-8"))
        except Exception as exc:
            if _http_error_status(exc) == 429:
                source_gate.note_429("github", GITHUB_COOLDOWN_SECONDS)
                log(f"[world] github 429, cooling down for {GITHUB_COOLDOWN_SECONDS}s")
            else:
                source_gate.note_error("github")
            WORLD_SOURCE_STATS["github"]["errors"] += 1
            log(f"[world] github failed {repo}: {type(exc).__name__}: {exc}")
            continue
        if not isinstance(data, list):
            continue
        for release in data:
            tag = _clean(release.get("tag_name") or release.get("name") or "")
            if not tag:
                continue
            items.append(
                {
                    "external_id": f"github:{repo}#{tag}",
                    "source": "github",
                    "title": f"{repo} release {tag}",
                    "url": release.get("html_url") or f"https://github.com/{repo}/releases",
                    "summary": _clean(release.get("body") or release.get("name") or "")[:1200],
                    "published": _clean(release.get("published_at") or ""),
                }
            )
            WORLD_SOURCE_STATS["github"]["count"] += 1
    return items


def collect_world(
    settings: Settings,
    log: Callable[[str], None] | None = None,
    enabled: dict[str, bool] | None = None,
    refresh_seconds: int | None = None,
    now: float | None = None,
    seen_check: Callable[[str], bool] | None = None,
) -> list[dict[str, Any]]:
    """Fetch all enabled world sources and deduplicate by external_id.

    Fetch/consume decoupling: results are cached under `state/world_cache.json`
    for `refresh_seconds` (default 6h). A fresh cache serves items without any
    network call, so restarts and fast poll cycles no longer drain the daily
    source budget. Operator-fed inbox items are always appended, cache or not.
    """
    log = log or (lambda _m: None)
    for _source in WORLD_SOURCE_STATS.values():
        _source["count"] = 0
        _source["errors"] = 0
    arxiv_enabled = True if enabled is None else bool(enabled.get("arxiv", True))
    github_enabled = True if enabled is None else bool(enabled.get("github", True))
    _now = time.time() if now is None else float(now)
    ttl = WORLD_DEFAULT_REFRESH_SECONDS if refresh_seconds is None else int(refresh_seconds)
    cache_path = _world_cache_path(getattr(settings, "state_dir", None))
    items: list[dict[str, Any]] = []
    cached = _load_world_cache(cache_path, ttl, _now)
    if cached is not None:
        items = list(cached)
        log(f"[world] cache hit ({len(items)} items, refresh={ttl}s), skip network")
        for item in items:
            src = str(item.get("source", ""))
            if src in WORLD_SOURCE_STATS:
                WORLD_SOURCE_STATS[src]["count"] += 1
    else:
        _SWEEP["executed"] = False
        if arxiv_enabled:
            items += fetch_arxiv(settings.arxiv_queries, log=log, state_dir=settings.state_dir)
            items += fetch_arxiv_rss(log=log)
        else:
            log("[world] arxiv disabled by system settings")
        if github_enabled:
            items += fetch_github(settings, log=log)
        else:
            log("[world] github disabled by system settings")
        unique_pre: dict[str, dict[str, Any]] = {}
        for item in items:
            if item["external_id"] and item["external_id"] not in unique_pre:
                unique_pre[item["external_id"]] = item
        items = list(unique_pre.values())
        if _SWEEP["executed"]:
            _save_world_cache(cache_path, items, _now)
        else:
            log("[world] no network request executed, cache not written (retry next cycle)")
    state_dir_raw = getattr(settings, "state_dir", None)
    if seen_check is None:
        fed = _load_feed_inbox(state_dir_raw)
    else:
        # Durable operator feed: keep unseen items in the inbox until the caller marks them seen
        # (a cycle that rejects/fails drafting must not swallow the operator's supply).
        all_fed = _load_feed_inbox(state_dir_raw, consume=False)
        fed = [item for item in all_fed if not seen_check(item["external_id"])]
        _write_feed_inbox(state_dir_raw, fed)
    if fed:
        items += fed
        log(f"[world] operator feed: {len(fed)} item(s)")
    unique: dict[str, dict[str, Any]] = {}
    for item in items:
        if item.get("external_id") and item["external_id"] not in unique:
            unique[item["external_id"]] = item
    log(f"[world] fetched {len(items)} items, {len(unique)} unique")
    return list(unique.values())


# --- Benchmark manifest ------------------------------------------------------


def content_hash(data: bytes) -> str:
    """Return the SHA-256 hex digest used to verify benchmark content."""
    return hashlib.sha256(data).hexdigest()


def load_manifest(path: Path) -> list[dict[str, Any]]:
    """Load a benchmark manifest, passing through each entry's `source` field."""
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    entries = raw.get("entries", []) if isinstance(raw, dict) else raw
    normalized: list[dict[str, Any]] = []
    for entry in entries or []:
        if not isinstance(entry, dict):
            continue
        normalized.append(
            {
                "id": str(entry.get("id", "")),
                "path": str(entry.get("path", "")),
                "content_hash": str(entry.get("content_hash", "")),
                "source": str(entry.get("source", "")),
            }
        )
    return normalized


def load_benchmark(
    entry: dict[str, Any], base_dir: Path, log: Callable[[str], None] | None = None
) -> dict[str, Any]:
    """Load one benchmark entry, rejecting it when its content hash mismatches."""
    log = log or (lambda _m: None)
    data = (Path(base_dir) / entry["path"]).read_bytes()
    actual = content_hash(data)
    expected = str(entry.get("content_hash", ""))
    if expected and actual != expected:
        message = (
            f"benchmark hash mismatch id={entry.get('id')} expected={expected} actual={actual}"
        )
        warnings.warn(message)
        log(f"[benchmark] {message}")
        return {"ok": False, "id": entry.get("id"), "warning": message, "source": entry.get("source", "")}
    return {
        "ok": True,
        "id": entry.get("id"),
        "content": data,
        "hash": actual,
        "source": entry.get("source", ""),
    }


def build_provenance_report(
    entries: list[dict[str, Any]],
    base_dir: Path,
    log: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    """Build a self-eval report: accepted entries keep manifest `source`, rejected list reasons."""
    accepted: list[dict[str, Any]] = []
    rejected: list[dict[str, Any]] = []
    for entry in entries:
        record = {
            "id": entry.get("id", ""),
            "path": entry.get("path", ""),
            "source": entry.get("source", ""),
        }
        missing = [
            field
            for field in ("source", "content_hash")
            if not str(entry.get(field, "") or "").strip()
        ]
        if missing:
            record["reason"] = "missing required field(s): " + ", ".join(missing)
            rejected.append(record)
            continue
        try:
            loaded = load_benchmark(entry, base_dir, log=log)
        except Exception as exc:
            record["reason"] = f"{type(exc).__name__}: {exc}"
            rejected.append(record)
            continue
        if loaded.get("ok"):
            record["hash"] = loaded.get("hash", "")
            accepted.append(record)
        else:
            record["reason"] = loaded.get("warning", "rejected")
            rejected.append(record)
    return {"entries": accepted, "rejected": rejected, "total": len(entries)}


# --- Verdict recheck (guard against Winner's Curse) --------------------------


def extract_test_candidates(text: str = "", changed_files: list[str] | None = None) -> list[str]:
    """Collect test file names referenced by changed files or verdict output."""
    cands: list[str] = []
    for f in changed_files or []:
        norm = str(f).replace("\\", "/")
        if "tests/" in norm and norm.endswith(".py") and norm not in cands:
            cands.append(norm)
    for m in re.finditer(r"(tests/[\w./-]+\.py)", str(text or "")):
        if m.group(1) not in cands:
            cands.append(m.group(1))
    return cands


def extract_changed_files(diff_text: str = "") -> list[str]:
    """Collect changed file paths from a unified diff (`+++ b/...` headers)."""
    files: list[str] = []
    for line in str(diff_text or "").splitlines():
        if not line.startswith("+++ "):
            continue
        path = line[4:].strip().split("\t")[0]
        if path.startswith(("a/", "b/")):
            path = path[2:]
        if not path or path == "/dev/null":
            continue
        if path not in files:
            files.append(path)
    return files


def _default_run_test(test_name: str) -> tuple[bool, str]:
    """Run a single test file via unittest discovery (no external process)."""
    import io
    import unittest

    path = Path(str(test_name).replace("\\", "/"))
    if not path.is_file():
        return False, f"test file not found: {test_name}"
    suite = unittest.TestLoader().discover(start_dir=str(path.parent), pattern=path.name)
    buf = io.StringIO()
    result = unittest.TextTestRunner(stream=buf, verbosity=0).run(suite)
    return result.wasSuccessful(), buf.getvalue()[:2000]


def recheck_verdict(
    verdict: dict[str, Any],
    *,
    changed_files: list[str] | None = None,
    run_test: Callable[[str], tuple[bool, str]] | None = None,
) -> dict[str, Any]:
    """After a passed verdict, rerun sampled test(s); failures downgrade the verdict."""
    out = dict(verdict or {})
    if not out.get("passed"):
        out.setdefault("recheck", {"rechecked": False, "reason": "verdict_not_passed"})
        return out
    candidates = extract_test_candidates(str(out.get("output", "")), changed_files)
    if not candidates:
        out["recheck"] = {"rechecked": False, "reason": "no_test_candidates"}
        return out
    runner = run_test or _default_run_test
    results: list[dict[str, Any]] = []
    for name in candidates[:1]:
        ok, text = runner(name)
        results.append({"test": name, "ok": bool(ok), "output": str(text)[:500]})
    failed = any(not r["ok"] for r in results)
    out["recheck"] = {"rechecked": True, "tests": [r["test"] for r in results], "results": results}
    if failed:
        out["passed"] = False
        out["merged"] = False
        out["recheck_failed"] = True
        evidence = list(out.get("evidence") or [])
        for r in results:
            if not r["ok"]:
                evidence.append(f"recheck failed {r['test']}: {r['output']}")
        out["evidence"] = evidence
    return out


def accept_verdict(
    verdict: dict[str, Any],
    *,
    changed_files: list[str] | None = None,
    run_test: Callable[[str], tuple[bool, str]] | None = None,
) -> dict[str, Any]:
    """Verdict acceptance/merge flow: recheck sampled tests before allowing merge."""
    checked = recheck_verdict(verdict, changed_files=changed_files, run_test=run_test)
    merged = bool(checked.get("passed")) and not checked.get("recheck_failed")
    checked["merged"] = merged
    return {"merged": merged, "verdict": checked}


class World:
    """Minimal world container: holds output_dir and ledger_path for a given mode."""

    def __init__(self, output_dir: Path, ledger_name: str = "ledger.jsonl", *, mode: str = "", root_path: str | Path | None = None) -> None:
        if str(mode) == "creator" and root_path is not None:
            output_dir = Path(root_path)
        self.mode = str(mode or "")
        self.root = Path(output_dir)
        self.output_dir = self.root
        self.ledger_path = self.root / ledger_name
        self._tasks: list[dict[str, Any]] = []
        self._failure_stats: dict[str, int] = {}

    def add_task(self, task: dict[str, Any]) -> None:
        """Append a task record (with optional failure_class field) to internal list."""
        self._tasks.append(dict(task))
        fc = task.get("failure_class")
        if fc:
            self._failure_stats[fc] = self._failure_stats.get(fc, 0) + 1

    def record_failure(self, task_id_or_class: str, failure_class_or_count=None) -> None:
        """Record a failure. Supports:
        - record_failure(failure_class): count += 1
        - record_failure(failure_class, int): count += N
        - record_failure(task_id, failure_class): count += 1
        """
        if failure_class_or_count is None:
            self._failure_stats[task_id_or_class] = self._failure_stats.get(task_id_or_class, 0) + 1
        elif isinstance(failure_class_or_count, int):
            self._failure_stats[task_id_or_class] = self._failure_stats.get(task_id_or_class, 0) + failure_class_or_count
        else:
            self._failure_stats[failure_class_or_count] = self._failure_stats.get(failure_class_or_count, 0) + 1

    def get_failure_stats(self, class_name: str | None = None):
        """Return cumulative failure counts as dict, or int for a single class."""
        if class_name is not None:
            return self._failure_stats.get(class_name, 0)
        return dict(self._failure_stats)

    def get_failure_class_stats(self) -> dict[str, int]:
        """Aggregate failure counts by failure_class from internal task records."""
        stats: dict[str, int] = {}
        for task in self._tasks:
            fc = task.get("failure_class")
            if fc:
                stats[fc] = stats.get(fc, 0) + 1
        return stats

    def record_failure_pattern(self, pattern_id: str, description: str, trigger_keywords: list[str]) -> dict[str, Any]:
        """Store a structured failure pattern for planner front-door checks."""
        entry = {
            "pattern_id": str(pattern_id),
            "description": str(description),
            "trigger_keywords": [str(k) for k in (trigger_keywords or [])],
        }
        if not hasattr(self, "_failure_patterns"):
            self._failure_patterns: list[dict[str, Any]] = []
        self._failure_patterns.append(entry)
        return entry

    def lookup_failure_patterns(self, task_text: str) -> list[dict[str, Any]]:
        """Return stored patterns whose trigger_keywords appear in task_text (case-insensitive)."""
        if not hasattr(self, "_failure_patterns"):
            return []
        lowered = str(task_text or "").lower()
        matched: list[dict[str, Any]] = []
        for pat in self._failure_patterns:
            keywords = pat.get("trigger_keywords") or []
            if any(kw.lower() in lowered for kw in keywords):
                matched.append(pat)
        return matched

    def add_failure_pattern(self, failure_class: str, pattern_signature: str, countermeasures: list[str] | None = None) -> dict[str, Any]:
        """Add a structured failure pattern knowledge entry keyed by failure_class."""
        if not hasattr(self, "_knowledge_patterns"):
            self._knowledge_patterns: list[dict[str, Any]] = []
        entry: dict[str, Any] = {
            "failure_class": str(failure_class or ""),
            "pattern_signature": str(pattern_signature or ""),
            "countermeasures": [str(c) for c in (countermeasures or [])],
        }
        self._knowledge_patterns.append(entry)
        return entry

    def query_failure_patterns(self, failure_class: str) -> list[dict[str, Any]]:
        """Return knowledge entries matching the given failure_class."""
        if not hasattr(self, "_knowledge_patterns"):
            return []
        target = str(failure_class or "")
        return [e for e in self._knowledge_patterns if e.get("failure_class") == target]


def count_failure_class(tasks: list[dict[str, Any]], category: str) -> int:
    """Count tasks whose failure_class matches category; return 0 if none match."""
    count = 0
    for t in tasks:
        if t.get("failure_class") == category:
            count += 1
    return count


# --- Deploy failure pattern induction -----------------------------------------

DEPLOY_PATTERNS: list[dict[str, Any]] = [
    {
        "pattern_name": "race_condition",
        "keywords": ["lock", "concurrent", "deadlock", "race", "thread", "mutex", "semaphore", "async"],
        "severity": "high",
        "affected_components": ["scheduler", "dispatch_queue"],
    },
    {
        "pattern_name": "env_dependency",
        "keywords": ["PATH", "env", "environment", "not found", "missing", "binary", "executable", "which"],
        "severity": "medium",
        "affected_components": ["shell", "runtime"],
    },
    {
        "pattern_name": "config_drift",
        "keywords": ["config", "version", "mismatch", "hash", "stale", "outdated"],
        "severity": "medium",
        "affected_components": ["planner", "scout"],
    },
    {
        "pattern_name": "resource_exhaustion",
        "keywords": ["memory", "disk", "timeout", "OOM", "full", "limit", "quota"],
        "severity": "high",
        "affected_components": ["world", "cache"],
    },
]


def induce_pattern(details_json: dict[str, Any]) -> dict[str, Any]:
    """Induce a structured failure pattern from deployment event details.

    Args:
        details_json: dict with optional keys 'message', 'error', 'context',
                      'component', 'exit_code'.

    Returns:
        dict with keys: pattern_name, severity, affected_components,
        matched_keywords, confidence.
    """
    text_parts: list[str] = []
    for key in ("message", "error", "context", "log", "stderr", "stdout"):
        val = details_json.get(key)
        if isinstance(val, str):
            text_parts.append(val)
        elif isinstance(val, list):
            text_parts.extend(str(v) for v in val)
    component = str(details_json.get("component", ""))
    if component:
        text_parts.append(component)
    combined = " ".join(text_parts).lower()

    best_pattern: dict[str, Any] | None = None
    best_count = 0
    best_matched: list[str] = []

    for pat in DEPLOY_PATTERNS:
        matched = [kw for kw in pat["keywords"] if kw.lower() in combined]
        if len(matched) > best_count:
            best_count = len(matched)
            best_pattern = pat
            best_matched = matched

    if best_pattern is None:
        return {
            "pattern_name": "unknown",
            "severity": "low",
            "affected_components": [component] if component else ["general"],
            "matched_keywords": [],
            "confidence": 0.0,
        }

    total_keywords = len(best_pattern["keywords"])
    confidence = best_count / total_keywords if total_keywords > 0 else 0.0

    return {
        "pattern_name": best_pattern["pattern_name"],
        "severity": best_pattern["severity"],
        "affected_components": list(best_pattern["affected_components"]),
        "matched_keywords": best_matched,
        "confidence": round(confidence, 3),
    }


def should_deploy(candidate_tag: str, active_tag: str, *, state_dir: str | Path | None = None) -> bool:
    """Baseline comparison gate: return False (delay deploy) if candidate pass_rate <= active.

    Reads state/baselines/{tag}.json for pass_rate. If candidate file is missing,
    returns True (does not block). Writes a deploy_held event when holding.
    """
    base = Path(state_dir) if state_dir else Path("state")
    baselines_dir = base / "baselines"
    candidate_path = baselines_dir / f"{candidate_tag}.json"
    active_path = baselines_dir / f"{active_tag}.json"

    if not candidate_path.exists():
        return True

    try:
        candidate_data = json.loads(candidate_path.read_text(encoding="utf-8"))
    except Exception:
        return True
    candidate_rate = float(candidate_data.get("pass_rate", 0.0))

    active_rate = 0.0
    if active_path.exists():
        try:
            active_data = json.loads(active_path.read_text(encoding="utf-8"))
            active_rate = float(active_data.get("pass_rate", 0.0))
        except Exception:
            pass

    if candidate_rate <= active_rate:
        event = {
            "event": "deploy_held",
            "candidate_tag": str(candidate_tag),
            "active_tag": str(active_tag),
            "candidate_pass_rate": candidate_rate,
            "active_pass_rate": active_rate,
            "ts": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        }
        events_file = base / "deploy_events.jsonl"
        try:
            events_file.parent.mkdir(parents=True, exist_ok=True)
            with open(events_file, "a", encoding="utf-8") as fh:
                fh.write(json.dumps(event, ensure_ascii=False) + "\n")
        except Exception:
            pass
        return False

    return True


def make_world(mode: str, seed_dir: Path, *, root_path: str | Path | None = None) -> World:
    """Factory: return a World whose output_dir depends on mode.

    - mode=='creator': output_dir = root_path if given else seed_dir/'creator'.
    - other modes: output_dir = seed_dir itself.
    """
    seed_dir = Path(seed_dir)
    if mode == "creator":
        out = Path(root_path) if root_path else seed_dir / "creator"
        out.mkdir(parents=True, exist_ok=True)
        w = World(out, mode=mode, root_path=root_path)
        if not w.ledger_path.exists():
            w.ledger_path.touch()
        return w
    return World(seed_dir, mode=mode)
