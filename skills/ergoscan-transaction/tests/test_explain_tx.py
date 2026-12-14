"""Offline tests: real /v1/transactions/{id} responses saved in tests/fixtures (no network)."""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "scripts"))

import ergoscan_api as api  # noqa: E402
import explain_tx  # noqa: E402

FIXTURES = sorted((HERE / "fixtures").glob("tx-*.json"))


def load(name: str) -> dict:
    return json.loads((HERE / "fixtures" / name).read_text(encoding="utf-8"))


class Conservation(unittest.TestCase):
    """What goes in comes out: ERG changes plus the fee sum to zero; token changes to minted minus burned."""

    def test_every_fixture_balances(self):
        self.assertGreaterEqual(len(FIXTURES), 5)
        for path in FIXTURES:
            with self.subTest(path.name):
                tx = json.loads(path.read_text(encoding="utf-8"))
                r = explain_tx.analyze(tx)
                total = sum(int(row["ergNano"]) for row in r["flows"]) + int(r["fee"]["nanoErg"])
                self.assertEqual(total, 0)
                per_token: dict[str, int] = {}
                for row in r["flows"]:
                    for t in row["tokens"]:
                        per_token[t["tokenId"]] = per_token.get(t["tokenId"], 0) + int(t["amount"])
                for m in r["minted"]:
                    per_token[m["tokenId"]] = per_token.get(m["tokenId"], 0) - int(m["amount"])
                for b in r["burned"]:
                    per_token[b["tokenId"]] = per_token.get(b["tokenId"], 0) + int(b["amount"])
                self.assertTrue(all(v == 0 for v in per_token.values()), per_token)

    def test_status_and_links(self):
        for path in FIXTURES:
            with self.subTest(path.name):
                tx = json.loads(path.read_text(encoding="utf-8"))
                r = explain_tx.analyze(tx)
                self.assertEqual(r["status"], "confirmed")
                self.assertEqual(r["links"]["tx"], f"https://ergoscan.me/tx/{tx['id']}")
                self.assertTrue(r["time"].endswith("Z"))


class Send(unittest.TestCase):
    def test_sender_pays_amount_and_fee(self):
        r = explain_tx.analyze(load("tx-send.json"))
        self.assertEqual(r["fee"]["nanoErg"], "1100000")
        sender, receiver = r["flows"][0], r["flows"][-1]
        self.assertEqual(int(sender["ergNano"]), -(int(receiver["ergNano"]) + 1100000))
        self.assertEqual(r["meaning"]["action"], "send")
        self.assertEqual(r["meaning"]["confidence"], "flow")


class Swap(unittest.TestCase):
    def test_meaning_line_uses_token_decimals(self):
        r = explain_tx.analyze(load("tx-swap.json"))
        line = r["meaning"]["line"]
        self.assertIn("gave 0.52 SigUSD", line)
        self.assertIn("got 3.244312508 ERG", line)
        self.assertIn("(ergodex)", line)

    def test_trader_side(self):
        r = explain_tx.analyze(load("tx-swap.json"))
        trader = next(row for row in r["flows"] if row["address"].startswith("9ginYt"))
        sig = next(t for t in trader["tokens"] if t["name"] == "SigUSD")
        self.assertEqual(sig["amount"], "-52")
        self.assertEqual(sig["display"], "-0.52")
        self.assertTrue(trader["isWallet"])


class Mint(unittest.TestCase):
    def test_minted_token_is_first_input_box(self):
        tx = load("tx-service-mint.json")
        r = explain_tx.analyze(tx)
        self.assertEqual([m["tokenId"] for m in r["minted"]], [tx["inputs"][0]["boxId"]])
        self.assertEqual(r["minted"][0]["amount"], "1")
        self.assertIn("Also: NFT minted", r["meaning"]["line"])

    def test_offline_unnamed_token_is_noted(self):
        r = explain_tx.analyze(load("tx-service-mint.json"), online=False)
        # The box gives decimals 0 but no name: the name stays unknown offline.
        self.assertIsNone(r["minted"][0]["name"])
        self.assertEqual(r["minted"][0]["display"], "1")
        self.assertEqual(r["tokenLookups"], 0)
        self.assertTrue(any("without a known name" in n for n in r["notes"]))


class Payout(unittest.TestCase):
    def test_receiver_gets_lit(self):
        r = explain_tx.analyze(load("tx-payout.json"))
        row = next(x for x in r["flows"] if x["address"].startswith("9gTjxR"))
        lit = next(t for t in row["tokens"] if t["name"] == "LIT")
        self.assertEqual(lit["display"], "+0.892239376")
        self.assertEqual(r["notes"], [])


class Amounts(unittest.TestCase):
    def test_units(self):
        self.assertEqual(api.units("-1500", 3), "-1.5")
        self.assertEqual(api.units(5, 0), "5")
        self.assertEqual(api.units(5, None), "5")
        self.assertEqual(api.erg(1), "0.000000001")
        self.assertEqual(api.erg("97739924000000000"), "97739924")
        self.assertEqual(api.units(2**70, 2), "11805916207174113034.24")

    def test_signed_and_usd(self):
        self.assertEqual(api.signed("0"), "+0")
        self.assertEqual(api.signed("-1"), "-1")
        self.assertEqual(api.usd(10**9, 0.161566), "0.16")
        self.assertIsNone(api.usd(10**9, None))

    def test_p2pk(self):
        self.assertTrue(api.is_p2pk("0008cd" + "02" + "ab" * 32))
        self.assertFalse(api.is_p2pk(api.FEE_TREE))
        self.assertFalse(api.is_p2pk(None))


class WithoutMeaning(unittest.TestCase):
    """Today's live shape for some transactions: no `meaning` at all."""

    def test_flows_still_explain_it(self):
        tx = load("tx-swap.json")
        tx.pop("meaning")
        r = explain_tx.analyze(tx)
        self.assertIsNone(r["meaning"])
        self.assertTrue(any("No plain-words summary" in n for n in r["notes"]))
        self.assertEqual([w[:6] for w in r["inputWallets"]], ["9ginYt"])
        self.assertIn("Signed by", explain_tx.markdown(r))


class Pending(unittest.TestCase):
    def test_pending_status_and_note(self):
        tx = load("tx-send.json")
        tx.update(inclusionHeight=None, blockId=None, timestamp=None, priceThen=None, numConfirmations=0)
        r = explain_tx.analyze(tx)
        self.assertEqual(r["status"], "pending")
        self.assertIsNone(r["time"])
        self.assertTrue(any("Pending" in n for n in r["notes"]))
        text = explain_tx.markdown(r)
        self.assertIn("Status: pending in the mempool", text)
        self.assertNotIn("pending (pending", text)

    def test_confirmations_pass_through(self):
        tx = load("tx-send.json")
        tx["numConfirmations"] = 6
        self.assertEqual(explain_tx.analyze(tx)["confirmations"], 6)


class Wording(unittest.TestCase):
    def test_receiver_actions_say_to(self):
        r = explain_tx.analyze(load("tx-payout.json"))
        self.assertIn("Protocol payout (lithos) to 9gTjxR", r["meaning"]["line"])

    def test_consolidation_counts(self):
        r = explain_tx.analyze(load("tx-consolidate.json"))
        self.assertIn("3 boxes into 2", r["meaning"]["line"])

    def test_truncated_meaning_is_noted(self):
        tx = load("tx-swap.json")
        tx["meaning"]["truncated"] = True
        self.assertTrue(any("too large" in n for n in explain_tx.analyze(tx)["notes"]))

    def test_top_rows_in_markdown(self):
        r = explain_tx.analyze(load("tx-service-mint.json"))
        text = explain_tx.markdown(r, top=3)
        self.assertIn("more addresses", text)


if __name__ == "__main__":
    unittest.main()
