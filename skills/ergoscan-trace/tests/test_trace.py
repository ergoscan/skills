"""Offline tests of the walk on a small made-up graph (api.get is replaced; no network)."""

from __future__ import annotations

import argparse
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import ergoscan_api as api  # noqa: E402
import trace_funds as trace  # noqa: E402

WALLET = "0008cd02" + "11" * 32
WALLET2 = "0008cd03" + "22" * 32
EXCHANGE = "0008cd02" + "ee" * 32
POOL = "1999030f0400"  # any tree that is not a wallet
TOKEN = "70" * 32


def addr(tree: str) -> str:
    return f"addr-{tree[6:14]}"


def box(box_id: str, value: int, tree: str, spent: str | None = None, made_in: str | None = None, assets=None):
    return {
        "boxId": box_id.ljust(64, "0"),
        "value": str(value),
        "ergoTree": tree,
        "address": addr(tree),
        "spentTransactionId": spent.ljust(64, "0") if spent else None,
        "outputTransactionId": made_in.ljust(64, "0") if made_in else None,
        "assets": assets or [],
    }


def tx(tx_id: str, inputs, outputs, height=100):
    return {"id": tx_id.ljust(64, "0"), "inclusionHeight": height, "timestamp": 1_700_000_000_000, "inputs": inputs, "outputs": outputs}


SIG = [{"tokenId": TOKEN, "amount": "1050", "name": "SigUSD", "decimals": 2}]

# a: wallet pays 5 ERG (+10.50 SigUSD) to wallet2 (spent in b), 1 ERG change back to itself, fee
# b: wallet2 (two inputs: merges) pays 4 ERG into a pool (spent in c), 0.9 ERG to the exchange (spent in d)
# c: the pool box is spent again
# d: the exchange moves it on
GRAPH = {
    "a": tx("a", [box("i0", 6_002_000_000, WALLET, assets=SIG)], [
        box("a0", 5_000_000_000, WALLET2, spent="b", assets=SIG),
        box("a1", 1_000_000_000, WALLET),
        box("af", 2_000_000, api.FEE_TREE, spent="z"),
    ]),
    "b": tx("b", [box("a0", 5_000_000_000, WALLET2, made_in="a", assets=SIG), box("x0", 1, WALLET2, made_in="q")], [
        box("b0", 4_000_000_000, POOL, spent="c", assets=SIG),
        box("b1", 900_000_000, EXCHANGE, spent="d"),
    ]),
    "c": tx("c", [box("b0", 4_000_000_000, POOL, made_in="b")], [box("c0", 4_000_000_000, POOL)]),
    "d": tx("d", [box("b1", 900_000_000, EXCHANGE, made_in="b")], [box("d0", 900_000_000, WALLET)]),
}
TAGS = {addr(EXCHANGE): {"name": "Big Exchange hot", "project": {"name": "Big Exchange", "category": "exchange"}, "current": True}}


def fake_get(path, params=None, **_):
    api.calls_made += 1
    key = path.rsplit("/", 1)[-1]
    if path.startswith("/v1/transactions/") and key.rstrip("0") in GRAPH:
        return GRAPH[key.rstrip("0")]
    if path.startswith("/v1/addresses/"):
        return {"name": TAGS.get(key)}
    if path.startswith("/v1/boxes/"):
        for t in GRAPH.values():
            for b in t["outputs"]:
                if b["boxId"] == key:
                    return {**b, "transactionId": t["id"]}
    raise api.ApiError(404, "not_found", path)


def args(**kw):
    base = dict(tx="a".ljust(64, "0"), box=None, direction="forward", depth=3, per_tx=3, min_erg="0",
                token=None, follow_change=False, through_contracts=False, no_tags=False, max_calls=60, format="json")
    base.update(kw)
    return argparse.Namespace(**base)


def reasons(walk):
    return {e["boxId"][:2]: e["reason"] for e in walk.ends}


class WalkTests(unittest.TestCase):
    def setUp(self):
        self._get = api.get
        api.get = fake_get
        api.calls_made = 0

    def tearDown(self):
        api.get = self._get

    def walk(self, **kw):
        w = trace.Walk(args(**kw))
        w.run()
        return w

    def test_fee_box_is_never_followed(self):
        self.assertNotIn("af", [e["boxId"][:2] for e in self.walk().edges])

    def test_change_is_not_followed_by_default(self):
        w = self.walk()
        self.assertEqual(reasons(w)["a1"], "change back to the sender (not followed)")
        self.assertNotIn("a1", [e["boxId"][:2] for e in w.edges])
        w = self.walk(follow_change=True)
        self.assertEqual(reasons(w)["a1"], "unspent")

    def test_exchange_tag_stops_the_walk(self):
        w = self.walk()
        self.assertTrue(reasons(w)["b1"].startswith("exchange: Big Exchange hot"))
        self.assertNotIn("d".ljust(64, "0"), w.txs)
        with_tags_off = self.walk(no_tags=True)
        self.assertIn("d".ljust(64, "0"), with_tags_off.txs)

    def test_contract_stops_unless_asked(self):
        self.assertEqual(reasons(self.walk())["b0"], "contract (not followed)")
        self.assertIn("c".ljust(64, "0"), self.walk(through_contracts=True).txs)

    def test_merge_marks_mixed(self):
        w = self.walk()
        by_box = {e["boxId"][:2]: e for e in w.edges}
        self.assertFalse(by_box["a0"]["mixed"])
        self.assertTrue(by_box["b0"]["mixed"])
        self.assertTrue(any("mixed" in x for x in w.limits))

    def test_depth_limit_is_reported(self):
        w = self.walk(depth=1)
        self.assertTrue(any("depth limit" in x for x in w.limits))
        self.assertEqual(list(w.txs), ["a".ljust(64, "0")])

    def test_budget_is_reported_only_when_spent(self):
        w = self.walk(max_calls=1)
        self.assertTrue(any("call budget" in x for x in w.limits))
        w = self.walk()
        self.assertFalse(any("call budget" in x for x in w.limits))

    def test_start_that_cannot_be_read_is_an_error(self):
        with self.assertRaises(trace.StartError) as ctx:
            self.walk(tx="f".ljust(64, "0"))
        self.assertEqual(ctx.exception.error.status, 404)

    def test_per_tx_keeps_largest(self):
        w = self.walk(per_tx=1, depth=1, follow_change=True)
        self.assertEqual([e["boxId"][:2] for e in w.edges], ["a0"])
        self.assertTrue(any("not followed (--per-tx 1)" in x for x in w.limits))

    def test_backward_links_creating_tx(self):
        w = self.walk(tx="b".ljust(64, "0"), direction="backward", depth=2)
        first = next(e for e in w.edges if e["boxId"].startswith("a0"))
        self.assertEqual((first["from"], first["to"]), ("a".ljust(64, "0"), "b".ljust(64, "0")))

    def test_min_erg_skips_small_boxes(self):
        w = self.walk(min_erg="2", depth=1, follow_change=True)
        self.assertEqual([e["boxId"][:2] for e in w.edges], ["a0"])

    def test_token_trace_uses_token_units(self):
        w = self.walk(token=TOKEN, through_contracts=True)
        a0 = next(e for e in w.edges if e["boxId"].startswith("a0"))
        self.assertEqual(a0["amount"], "10.5 SigUSD")
        self.assertEqual(a0["tokenAmount"], "1050")
        self.assertNotIn("b1", [e["boxId"][:2] for e in w.edges])  # holds no SigUSD

    def test_forward_from_box_starts_at_its_spender(self):
        w = self.walk(tx=None, box="a0".ljust(64, "0"), depth=1)
        self.assertEqual(list(w.txs), ["b".ljust(64, "0")])
        self.assertTrue(all(e["mixed"] for e in w.edges))

    def test_box_already_on_an_exchange_ends_at_once(self):
        w = self.walk(tx=None, box="b1".ljust(64, "0"))
        self.assertEqual(w.txs, {})
        self.assertTrue(reasons(w)["b1"].startswith("exchange:"))


if __name__ == "__main__":
    unittest.main()
