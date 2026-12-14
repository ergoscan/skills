"""Offline tests for scripts/ergoscan.py (no network: the API call is replaced)."""

from __future__ import annotations

import contextlib
import io
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "scripts"))

import ergoscan  # noqa: E402

# Shapes taken from live answers on 14 Dec 2026, trimmed.
BLOCK = {"height": 1938102, "timestamp": 1797263947262, "prevTimestamp": 1797263797468, "feeNano": 15500000}
ROSEN = {
    "items": [{"time": 1797254419851, "amount": "2379044888716", "usd": 104.97}],
    "nextCursor": "1797239224509:f4be49b4",
    "hasMore": True,
}
ADDRESS = {"firstTs": 1711554027240, "lastTs": 1797247838014, "recentTxs": [{"timestamp": 1797247838014, "fee": 1000000}]}
HEALTH = {"updatedAtMs": 1797270181112, "eventsTotal": 6200}


def run(argv: list[str], answer: object) -> dict:
    out = io.StringIO()
    with mock.patch.object(ergoscan.api, "get", return_value=answer), contextlib.redirect_stdout(out):
        code = ergoscan.main(argv)
    assert code == 0, code
    return json.loads(out.getvalue())


class ReadableTimes(unittest.TestCase):
    def test_block_times_get_a_utc_twin(self):
        out = ergoscan.with_utc(BLOCK)
        self.assertEqual(out["timestampUtc"], "2026-12-14T15:59:07Z")
        self.assertEqual(out["prevTimestampUtc"], "2026-12-14T15:56:37Z")
        self.assertEqual(out["timestamp"], 1797263947262)  # the raw value stays

    def test_nested_and_named_times(self):
        rosen = ergoscan.with_utc(ROSEN)
        self.assertEqual(rosen["items"][0]["timeUtc"], "2026-12-14T13:20:19Z")
        address = ergoscan.with_utc(ADDRESS)
        self.assertEqual(address["firstTsUtc"], "2024-03-27T15:40:27Z")
        self.assertEqual(address["recentTxs"][0]["timestampUtc"], "2026-12-14T11:30:38Z")
        self.assertIn("updatedAtMsUtc", ergoscan.with_utc(HEALTH))

    def test_amounts_in_the_same_range_are_left_alone(self):
        rosen = ergoscan.with_utc(ROSEN)["items"][0]
        self.assertNotIn("amountUtc", rosen)
        self.assertNotIn("usdUtc", rosen)
        self.assertNotIn("feeNanoUtc", ergoscan.with_utc(BLOCK))
        self.assertNotIn("nextCursorUtc", ergoscan.with_utc(ROSEN))

    def test_null_and_seconds_are_not_converted(self):
        self.assertEqual(ergoscan.with_utc({"timestamp": None}), {"timestamp": None})
        self.assertNotIn("timestampUtc", ergoscan.with_utc({"timestamp": 1797263947}))
        self.assertNotIn("timestampUtc", ergoscan.with_utc({"timestamp": True}))

    def test_get_prints_the_twin_and_fields_keep_it(self):
        out = run(["get", "/v1/blocks/1938102", "--fields", "height,timestamp"], BLOCK)
        self.assertEqual(out, {"height": 1938102, "timestamp": 1797263947262, "timestampUtc": "2026-12-14T15:59:07Z"})

    def test_get_on_a_list(self):
        out = run(["get", "/v1/blocks", "limit=1"], [BLOCK])
        self.assertEqual(out[0]["timestampUtc"], "2026-12-14T15:59:07Z")


if __name__ == "__main__":
    unittest.main()
