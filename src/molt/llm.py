"""Minimal OpenAI-compatible chat client (stdlib only) with JSON output support."""

from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.request
from typing import Any, Callable

from .config import Settings


class LLMError(RuntimeError):
    """Raised when the model endpoint fails or returns unusable output."""


_UNSUPPORTED_RE = re.compile(r"does not support parameter\(s\):\s*([A-Za-z0-9_,; ]+?)\s*(?:;|$)")


def _unsupported_params(exc: urllib.error.HTTPError) -> list[str]:
    """Parse a 400 body: gateway says which payload params the routed model rejects."""
    try:
        body = exc.read().decode("utf-8", "replace")
    except Exception:
        return []
    match = _UNSUPPORTED_RE.search(body)
    if not match:
        return []
    names = [n.strip(" ,;") for n in match.group(1).split(",")]
    return [n for n in names if n and n != "model"]


def extract_json(text: str) -> Any:
    if text is None:
        raise LLMError("empty model output")
    cleaned = re.sub(r"^```(?:json)?\s*", "", text.strip())
    cleaned = re.sub(r"\s*```$", "", cleaned)
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        pass
    for opener, closer in (("{" , "}"), ("[", "]")):
        start, end = cleaned.find(opener), cleaned.rfind(closer)
        if start != -1 and end > start:
            try:
                return json.loads(cleaned[start : end + 1])
            except json.JSONDecodeError:
                continue
    raise LLMError(f"model output is not valid JSON: {cleaned[:200]!r}")


class LLMClient:
    """Small thread-safe wrapper around an OpenAI-compatible /chat/completions endpoint."""

    def __init__(
        self,
        settings: Settings,
        timeout: int = 120,
        max_retries: int = 3,
        *,
        role: str = "",
        trace: "Callable[[dict[str, Any]], None] | None" = None,
    ):
        if not settings.llm_api_key:
            raise LLMError("missing MOLT_LLM_API_KEY (set env var or project .env)")
        self.settings = settings
        self.timeout = timeout
        self.max_retries = max_retries
        self.calls = 0
        self.total_tokens = 0
        self._stripped_params: set[str] = set()
        self.role = role
        self.task_id: int | None = None
        self._trace = trace

    def bind(self, *, task_id: int | None = None) -> "LLMClient":
        """Attach the current task context so emitted traces can be grouped per task."""
        self.task_id = task_id
        return self

    def snapshot(self) -> dict[str, int]:
        return {"calls": self.calls, "total_tokens": self.total_tokens}

    def _emit_trace(self, *, purpose: str, messages: list[dict[str, str]], started: float,
                    tokens_before: int, ok: bool, content: str = "", error: str = "") -> None:
        if self._trace is None:
            return
        joined_in = " ".join(str(message.get("content", "")) for message in messages)
        try:
            self._trace(
                {
                    "role": self.role,
                    "task_id": self.task_id,
                    "purpose": purpose,
                    "model": self.settings.llm_model,
                    "tokens": max(self.total_tokens - tokens_before, 0),
                    "elapsed_s": round(time.monotonic() - started, 3),
                    "ok": ok,
                    "error": error[:400],
                    "in_chars": len(joined_in),
                    "out_chars": len(content),
                    "preview_in": joined_in[:400],
                    "preview_out": content[:400],
                }
            )
        except Exception:  # noqa: BLE001 - tracing must never break the caller
            pass

    def _post(self, payload: dict[str, Any]) -> dict[str, Any]:
        request = urllib.request.Request(
            f"{self.settings.llm_base_url}/chat/completions",
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {self.settings.llm_api_key}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        with urllib.request.urlopen(request, timeout=self.timeout) as response:
            return json.loads(response.read().decode("utf-8"))

    def chat(
        self,
        messages: list[dict[str, str]],
        *,
        temperature: float = 0.0,
        max_tokens: int = 1500,
        json_mode: bool = True,
        reasoning_effort: str | None = None,
        purpose: str = "",
    ) -> str:
        started = time.monotonic()
        tokens_before = self.total_tokens
        payload: dict[str, Any] = {
            "model": self.settings.llm_model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        for name in self._stripped_params:
            payload.pop(name, None)
        if json_mode:
            joined = " ".join(message.get("content", "") for message in messages).lower()
            if "json" in joined:
                payload["response_format"] = {"type": "json_object"}
        if reasoning_effort:
            payload["reasoning_effort"] = reasoning_effort
        last_error: Exception | None = None
        for attempt in range(self.max_retries + 1):
            try:
                data = self._post(payload)
                self.calls += 1
                self.total_tokens += int((data.get("usage") or {}).get("total_tokens") or 0)
                choices = data.get("choices") or []
                if not choices:
                    raise LLMError(f"no choices in response: {str(data)[:200]}")
                choice = choices[0]
                content = choice.get("message", {}).get("content") or ""
                finish = choice.get("finish_reason") or ""
                if content.strip() and finish != "length":
                    self._emit_trace(purpose=purpose, messages=messages, started=started,
                                     tokens_before=tokens_before, ok=True, content=content)
                    return content
                if finish == "length":
                    # Empty or cut-off output: the whole budget went to reasoning or the JSON was truncated.
                    last_error = LLMError(
                        f"output truncated (finish_reason=length, max_tokens={payload['max_tokens']}, content_chars={len(content)})"
                    )
                    payload["max_tokens"] = min(int(payload["max_tokens"]) * 2, 12000)
                else:
                    last_error = LLMError(f"empty content (finish_reason={finish}, max_tokens={payload['max_tokens']})")
                if attempt < self.max_retries:
                    time.sleep(1.0)
                    continue
            except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, LLMError) as exc:
                last_error = exc
                if isinstance(exc, urllib.error.HTTPError) and exc.code == 400:
                    dropped = _unsupported_params(exc)
                    for name in dropped:
                        payload.pop(name, None)
                        self._stripped_params.add(name)
                    if dropped:
                        last_error = LLMError(f"HTTP 400: dropped unsupported params {dropped}")
                        continue
                if attempt < self.max_retries:
                    time.sleep(1.5 * (attempt + 1))
        self._emit_trace(purpose=purpose, messages=messages, started=started,
                         tokens_before=tokens_before, ok=False,
                         error=str(last_error) or "unknown error")
        raise LLMError(f"chat request failed after {self.max_retries + 1} attempts: {last_error}")

    def complete_json(
        self,
        system: str,
        user: str,
        *,
        temperature: float = 0.0,
        max_tokens: int = 1500,
        reasoning_effort: str | None = None,
        purpose: str = "",
    ) -> Any:
        messages = [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ]
        raw = self.chat(messages, temperature=temperature, max_tokens=max_tokens, json_mode=True, reasoning_effort=reasoning_effort, purpose=purpose)
        try:
            return extract_json(raw)
        except LLMError:
            repair = [
                {
                    "role": "system",
                    "content": "You repair malformed JSON. Reply with one valid, complete JSON object only.",
                },
                {
                    "role": "user",
                    "content": "This output was not valid JSON or was truncated:\n"
                    + (raw or "")[-2000:]
                    + "\n\nReturn only one valid, shorter JSON object (reduce items / text length).",
                },
            ]
            raw = self.chat(
                repair,
                temperature=temperature,
                max_tokens=min(int(max_tokens) * 2, 12000),
                json_mode=True,
                purpose=("repair:" + purpose)[:48] if purpose else "repair",
                reasoning_effort=reasoning_effort,
            )
            return extract_json(raw)


def ledger_trace_sink(ledger_path: str) -> "Callable[[dict[str, Any]], None]":
    """Trace sink writing every LLM call into the ledger ``llm_trace`` table.

    Uses a short-lived connection per record so it stays safe across the role's own
    long-lived Ledger and worker threads; failures are swallowed (tracing is best-effort).
    """

    def sink(record: dict[str, Any]) -> None:
        from .ledger import Ledger

        try:
            led = Ledger(ledger_path)
            try:
                led.add_llm_trace(record)
            finally:
                led.close()
        except Exception:  # noqa: BLE001 - tracing must never break a role cycle
            pass

    return sink
