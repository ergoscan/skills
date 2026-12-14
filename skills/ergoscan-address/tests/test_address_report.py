"""Offline tests: api.get is replaced by canned answers shaped like the live API (no network)."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import address_report  # noqa: E402
import ergoscan_api as api  # noqa: E402

ADDR = "9hY16vzHmmfyVBwKeFGHvb2bMFsG94A1u7To1QWtUokACyFVENQ"
SIGUSD = "03faf2cb329f2e90d6d23b58d91bbb6c046aa143261cc21f52fbe2824bfcbf04"
UNNAMED = "ab" * 32

ANSWERS = {
    f"/v1/addresses/{ADDR}/balance/total": {
        "confirmed": {
            "nanoErgs": "1234500000",
            "tokens": [
                {"tokenId": UNNAMED, "amount": "7", "decimals": None, "name": None},
                {"tokenId": SIGUSD, "amount": "1050", "decimals": 2, "name": "SigUSD"},
            ],
        },
        "unconfirmed": {"nanoErgs": "0", "tokens": []},
        "truncated": False,
    },
    f"/v1/addresses/{ADDR}": {
        "name": None,
        "firstTs": 1642130814000,
        "lastTs": 1692896144000,
        "mempoolTxs": [],
        "pagination": {"txs": {"total": 419}},
    },
    f"/v1/addresses/{ADDR}/transactions": {
        "items": [
            {"id": "11" * 32, "inclusionHeight": 1, "timestamp": 1692896144000, "meaning": {"action": "send", "conf": "flow"}},
            {"id": "22" * 32, "inclusionHeight": 1, "timestamp": 1692894435000, "meaning": {"action": "swap", "protocol": "ergodex"}},
            {"id": "33" * 32, "inclusionHeight": 1, "timestamp": 1692894435000},
        ],
        "truncated": True,
    },
    f"/v1/addresses/{ADDR}/rent-due": {"blocksUntilRent": 1440},
    f"/v1/tokens/{UNNAMED}": {"name": "Mystery", "decimals": 1},
}


def fake_get(path, params=None, **_):
    api.calls_made += 1
    if path in ANSWERS:
        return ANSWERS[path]
    raise api.ApiError(404, "not_found", path)


class ReportTests(unittest.TestCase):
    def setUp(self):
        self._get = api.get
        api.get = fake_get
        api.calls_made = 0

    def tearDown(self):
        api.get = self._get

    def test_balance_is_exact(self):
        r = address_report.report(ADDR, txs=3)
        self.assertEqual(r["balance"]["confirmedErg"], "1.2345")
        self.assertEqual(r["balance"]["tokenCount"], 2)

    def test_tokens_named_and_formatted(self):
        r = address_report.report(ADDR, txs=3)
        by_id = {t["tokenId"]: t for t in r["tokens"]}
        self.assertEqual(by_id[SIGUSD]["display"], "10.5")
        self.assertEqual(by_id[UNNAMED]["name"], "Mystery")
        self.assertEqual(by_id[UNNAMED]["display"], "0.7")
        self.assertEqual(r["tokenLookups"], 1)

    def test_no_lookups_keeps_raw_units(self):
        r = address_report.report(ADDR, txs=3, token_lookups=0)
        unnamed = next(t for t in r["tokens"] if t["tokenId"] == UNNAMED)
        self.assertIsNone(unnamed["name"])
        self.assertEqual(unnamed["display"], "7")
        self.assertTrue(any("not looked up" in n for n in r["notes"]))

    def test_history_truncated_flag_is_not_a_warning(self):
        r = address_report.report(ADDR, txs=3)
        self.assertEqual(r["notes"], [])

    def test_actions_and_rent(self):
        r = address_report.report(ADDR, txs=3)
        self.assertEqual(r["activity"]["recentActions"], {"send": 1, "swap": 1})
        self.assertEqual(r["activity"]["txCount"], 419)
        self.assertEqual(r["storageRent"]["daysUntilRent"], 2.0)
        self.assertEqual(r["recent"][0]["confidence"], "flow")
        self.assertIsNone(r["recent"][2]["action"])

    def test_wallet_kind_and_markdown(self):
        r = address_report.report(ADDR, txs=3)
        self.assertEqual(r["kind"], "wallet")
        text = address_report.markdown(r)
        self.assertIn("1.2345 ERG", text)
        self.assertIn("https://ergoscan.me/address/" + ADDR, text)


class TagAndEmptyTests(unittest.TestCase):
    def setUp(self):
        self._get = api.get
        api.calls_made = 0

    def tearDown(self):
        api.get = self._get

    def use(self, answers):
        def fake(path, params=None, **_):
            api.calls_made += 1
            if path in answers:
                return answers[path]
            raise api.ApiError(404, "not_found", path)

        api.get = fake

    def test_exchange_category_and_history(self):
        answers = dict(ANSWERS)
        answers[f"/v1/addresses/{ADDR}"] = {
            **ANSWERS[f"/v1/addresses/{ADDR}"],
            "name": {"name": "Old Ex hot", "kind": "wallet", "project": {"name": "Old Ex", "category": "exchange"},
                     "current": False, "until": "2024-01-01", "fileUrl": "https://example.org/labels.json"},
        }
        self.use(answers)
        r = address_report.report(ADDR, txs=3)
        self.assertEqual(r["tag"]["category"], "exchange")
        self.assertFalse(r["tag"]["current"])
        self.assertTrue(any("was tagged as" in n for n in r["notes"]))
        self.assertIn("exchange, Old Ex, wallet, until 2024-01-01", address_report.markdown(r))

    def test_never_used_address(self):
        empty = "9g2GcDempty"
        self.use({
            f"/v1/addresses/{empty}/balance/total": {"confirmed": {"nanoErgs": "0", "tokens": []}, "unconfirmed": {"nanoErgs": "0", "tokens": []}},
            f"/v1/addresses/{empty}": {"name": None, "firstTs": None, "lastTs": None, "pagination": {"txs": {"total": 0}}},
            f"/v1/addresses/{empty}/transactions": {"items": []},
            f"/v1/addresses/{empty}/rent-due": {"blocksUntilRent": None},
        })
        r = address_report.report(empty, txs=3)
        self.assertTrue(any("never appeared" in n for n in r["notes"]))
        self.assertIn("never seen on chain", address_report.markdown(r))


if __name__ == "__main__":
    unittest.main()
