"""Tests for gateway parameter-compat degradation in LLMClient.chat().

The MaaS 'auto' router rejects payloads that carry parameters the routed model
does not support (HTTP 400 "does not support parameter(s): temperature; ...").
chat() must strip the named parameters from the payload and retry, then remember
the stripped set for later calls.
"""

import io
import json
import unittest
import urllib.error

from molt.config import Settings
from molt.llm import LLMClient, _unsupported_params

_BODY = json.dumps(
    {"error": {"message": "auto does not support parameter(s): temperature; please remove them from your request"}}
).encode("utf-8")


def _http_error(body: bytes) -> urllib.error.HTTPError:
    return urllib.error.HTTPError("https://gw/chat/completions", 400, "Bad Request", {}, io.BytesIO(body))


def _ok_payload(content: str = '{"ok": true}') -> dict:
    return {
        "choices": [{"message": {"content": content}, "finish_reason": "stop"}],
        "usage": {"total_tokens": 7},
    }


class UnsupportedParamsParseTest(unittest.TestCase):
    def test_parses_single_param(self):
        self.assertEqual(_unsupported_params(_http_error(_BODY)), ["temperature"])

    def test_no_marker_returns_empty(self):
        self.assertEqual(_unsupported_params(_http_error(b'{"error":{"message":"bad key"}}')), [])


class ChatCompatRetryTest(unittest.TestCase):
    def _client(self) -> LLMClient:
        return LLMClient(Settings(llm_api_key="test"), timeout=5, max_retries=2)

    def test_strips_unsupported_param_and_retries(self):
        client = self._client()
        seen: list[dict] = []

        def fake_post(payload):
            seen.append(dict(payload))
            if "temperature" in payload:
                raise _http_error(_BODY)
            return _ok_payload()

        client._post = fake_post
        out = client.chat([{"role": "user", "content": "answer in json"}], temperature=0.2)
        self.assertEqual(json.loads(out), {"ok": True})
        self.assertIn("temperature", seen[0])
        self.assertNotIn("temperature", seen[1])

    def test_stripped_set_persists_for_later_calls(self):
        client = self._client()
        seen: list[dict] = []

        def fake_post(payload):
            seen.append(dict(payload))
            if "temperature" in payload:
                raise _http_error(_BODY)
            return _ok_payload()

        client._post = fake_post
        client.chat([{"role": "user", "content": "hi"}], temperature=0.5)
        client.chat([{"role": "user", "content": "again"}], temperature=0.5)
        self.assertEqual(len(seen), 3)
        self.assertNotIn("temperature", seen[2])

    def test_plain_400_without_marker_still_raises(self):
        client = self._client()

        def fake_post(payload):
            raise _http_error(b'{"error":{"message":"bad request"}}')

        client._post = fake_post
        with self.assertRaises(RuntimeError):
            client.chat([{"role": "user", "content": "hi"}])


if __name__ == "__main__":
    unittest.main()
