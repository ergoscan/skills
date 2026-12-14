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

    def test_pool_payout_is_by_the_pool(self):
        # Live meaning of 46021b01…c77f (14 Dec 2026): 2miners pays its wallet from 195 matured block rewards
        # and the reward locks send 600 ERG to re-emission. The old line read "Miner payout to 2miners: gave …".
        meaning = {
            "v": 13, "action": "miner-payout", "protocol": "ergo", "sub": "pool",
            "actor": "88dhgzEuTXaRQTX5KNdnaWTTX7fEZVEQRn6qP4MJotPuRnS3QpoJxYpSaXoU1y7SHp8ZXMp92TH22DBY",
            "actorName": "2miners", "count": 1, "count2": 195,
            "gave": [{"amount": "305694739440"}],
            "feePayer": "9hcksqJGwwYP6hwxzs6fAqfu3Qdi7YdHoK9GrUxpYhNDeFCZrPh",
            "extra": [{"to": "6KxusedL87PBibr1t1f4ggzAyTAmWEPqSpqXbkdoybNwHVw5Nb7cUESBmQw5XK8TyvbQiueyqkR9XMNaUgpWx3jT54p",
                       "asset": {"amount": "600000000000"}, "role": "reemission"}],
        }
        line = explain_tx.meaning_view(meaning, explain_tx.TokenBook(False))["line"]
        self.assertEqual(
            line,
            "Miner payout by 2miners to 1 miner: gave 305.69473944 ERG, from 195 block rewards; "
            "also 600 ERG to re-emission. Fee paid by 9hcksq…ZrPh",
        )

    def test_miner_claim_says_to(self):
        meaning = {"action": "miner-payout", "sub": "claim", "actor": "9fClaimMinerAddressXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXX",
                   "count": 1, "count2": 2, "got": [{"amount": "6000000000"}]}
        line = explain_tx.meaning_view(meaning, explain_tx.TokenBook(False))["line"]
        self.assertTrue(line.startswith("Miner payout to 9fClai"), line)
        self.assertIn("got 6 ERG, from 2 block rewards", line)

    def test_an_actor_who_only_gave_is_never_to(self):
        meaning = {"action": "payout", "protocol": "lithos", "actor": "9fGiverAddressXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXX",
                   "gave": [{"amount": "1000000000"}]}
        line = explain_tx.meaning_view(meaning, explain_tx.TokenBook(False))["line"]
        self.assertIn("(lithos) by 9fGive", line)

    def test_block_reward_shows_reemission(self):
        r = explain_tx.analyze(load("tx-block-reward.json"))
        self.assertTrue(r["meaning"]["line"].startswith("Block reward to "), r["meaning"]["line"])
        self.assertIn("(+6 ERG to re-emission)", r["meaning"]["line"])

    def test_top_rows_in_markdown(self):
        r = explain_tx.analyze(load("tx-service-mint.json"))
        text = explain_tx.markdown(r, top=3)
        self.assertIn("more addresses", text)


class Fee(unittest.TestCase):
    def test_no_fee_box_is_a_real_zero(self):
        r = explain_tx.analyze(load("tx-block-reward.json"))
        self.assertEqual(r["fee"]["nanoErg"], "0")
        self.assertTrue(any(n.startswith("No fee: no output pays the miner fee contract") for n in r["notes"]), r["notes"])
        self.assertIn("- Fee: 0 ERG (no fee box: this transaction paid no fee)", explain_tx.markdown(r))

    def test_a_paid_fee_has_no_such_note(self):
        r = explain_tx.analyze(load("tx-swap.json"))
        self.assertEqual(r["fee"]["nanoErg"], "1100000")
        self.assertFalse(any(n.startswith("No fee") for n in r["notes"]))

    def test_pending_without_fee_may_never_be_mined(self):
        tx = load("tx-block-reward.json")
        tx.update(inclusionHeight=None, timestamp=None, priceThen=None)
        r = explain_tx.analyze(tx)
        self.assertTrue(any("may never pick it up" in n for n in r["notes"]), r["notes"])


if __name__ == "__main__":
    unittest.main()
