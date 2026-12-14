"""shared/ergoscan_api.py: retries, errors and pacing, with urlopen replaced (no network)."""

from __future__ import annotations

import email.message
import io
import sys
import unittest
import urllib.error
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "shared"))

import ergoscan_api as api  # noqa: E402


class Answer:
    def __init__(self, body: bytes, remaining: str | None = None):
        self.body = body
        self.headers = email.message.Message()
        if remaining is not None:
            self.headers["x-ratelimit-remaining"] = remaining

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def read(self):
        return self.body


def http_error(status: int, body: bytes) -> urllib.error.HTTPError:
    return urllib.error.HTTPError("https://x", status, "err", email.message.Message(), io.BytesIO(body))


class HttpTests(unittest.TestCase):
    def setUp(self):
        self.urlopen = api.urllib.request.urlopen
        self.sleep = api.time.sleep
        self.slept: list[float] = []
        api.time.sleep = self.slept.append
        api._last_call = 0.0
        api._interval = api.MIN_INTERVAL_SEC

    def tearDown(self):
        api.urllib.request.urlopen = self.urlopen
        api.time.sleep = self.sleep

    def script(self, *steps):
        queue = list(steps)

        def fake(request, timeout=None):
            step = queue.pop(0)
            if isinstance(step, BaseException):
                raise step
            return step

        api.urllib.request.urlopen = fake

    def test_ok(self):
        self.script(Answer(b'{"ok": true}'))
        self.assertEqual(api.get("/v1/health"), {"ok": True})

    def test_429_waits_and_retries_once(self):
        self.script(http_error(429, b'{"error":"rate_limited","retryAfterSec":7}'), Answer(b"[]"))
        self.assertEqual(api.get("/v1/x"), [])
        self.assertIn(7.0, self.slept)

    def test_404_is_not_retried(self):
        self.script(http_error(404, b'{"error":"not_found"}'))
        with self.assertRaises(api.ApiError) as ctx:
            api.get("/v1/x")
        self.assertEqual((ctx.exception.status, ctx.exception.code), (404, "not_found"))

    def test_503_stale_retries(self):
        self.script(http_error(503, b'{"error":"stale","stale":true}'), Answer(b"1"))
        self.assertEqual(api.get("/v1/x"), 1)

    def test_network_error_becomes_api_error(self):
        self.script(urllib.error.URLError("down"), TimeoutError())
        with self.assertRaises(api.ApiError) as ctx:
            api.get("/v1/x")
        self.assertEqual((ctx.exception.status, ctx.exception.code), (0, "network"))

    def test_bad_json(self):
        self.script(Answer(b"<html>"))
        with self.assertRaises(api.ApiError) as ctx:
            api.get("/v1/x")
        self.assertEqual(ctx.exception.code, "bad_json")

    def test_slows_down_when_budget_is_low(self):
        self.script(Answer(b"1", remaining="5"))
        api.get("/v1/x")
        self.assertEqual(api._interval, api.SLOW_INTERVAL_SEC)
        self.script(Answer(b"1", remaining="100"))
        api.get("/v1/x")
        self.assertEqual(api._interval, api.MIN_INTERVAL_SEC)

    def test_as_json(self):
        e = api.ApiError(404, "not_found", "https://x")
        self.assertEqual(e.as_json(), {"error": "not_found", "status": 404, "url": "https://x"})


if __name__ == "__main__":
    unittest.main()
