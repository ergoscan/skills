#!/usr/bin/env python3
"""Follow ERG or a token box by box through Ergo transactions, using ErgoScan's public API.

Usage (run from the skill folder):
  python3 scripts/trace_funds.py --tx <txId> [--direction forward|backward] [options]
  python3 scripts/trace_funds.py --box <boxId> [--direction forward|backward] [options]

Forward: where did the outputs go? Each output box is followed to the transaction that spent it.
Backward: where did the inputs come from? Each input box is followed to the transaction that made it.

Options:
  --depth N            transactions to walk away from the start (default 3, max 8)
  --per-tx N           follow at most N boxes out of each transaction, largest first (default 3)
  --min-erg X          do not follow boxes worth less than X ERG (default 0; ERG traces only)
  --token ID           follow only boxes holding this token; amounts are then that token's
  --follow-change      forward only: also follow outputs that go back to an input address (change)
  --through-contracts  also follow boxes held by contracts (pools, protocols)
  --no-tags            do not look up address tags (saves calls; exchanges are then not detected)
  --max-calls N        hard budget of API calls (default 60, max 100)
  --format json|md

Every edge is a real box with its id, owner and amount; nothing is inferred. What the walk did not
cover is listed in `limits`, so a partial picture is never shown as complete.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import deque
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ergoscan_api as api  # noqa: E402

HEX64 = set("0123456789abcdef")
STOP_CATEGORIES = {"exchange"}  # funds inside an exchange cannot be followed on chain


class StartError(Exception):
    """The starting transaction or box could not be read: nothing to trace."""

    def __init__(self, error: api.ApiError):
        super().__init__(str(error))
        self.error = error


class Walk:
    def __init__(self, args: argparse.Namespace):
        self.args = args
        self.min_nano = int(Decimal(str(args.min_erg)) * 10**9)
        self.txs: dict[str, dict[str, Any]] = {}
        self.edges: list[dict[str, Any]] = []
        self.ends: list[dict[str, Any]] = []
        self.limits: list[str] = []
        self.tags: dict[str, dict[str, Any] | None] = {}
        self.cache: dict[str, dict[str, Any]] = {}
        self.box_start = False
        self.token_name: str | None = None
        self.token_decimals: int | None = None

    # ---- data -------------------------------------------------------------------------------

    def budget_left(self) -> bool:
        return api.calls_made < self.args.max_calls

    def fetch_tx(self, tx_id: str) -> dict[str, Any] | None:
        """The transaction, or None when the budget is spent or the call failed (noted in limits)."""
        if tx_id in self.cache:
            return self.cache[tx_id]
        if not self.budget_left():
            self.limits.append(f"call budget {self.args.max_calls} reached before tx {api.short(tx_id)}")
            return None
        try:
            tx = api.get(f"/v1/transactions/{tx_id}")
        except api.ApiError as error:
            if not self.txs and not self.edges:
                raise StartError(error) from None
            self.limits.append(f"tx {api.short(tx_id)} could not be read: {error.code or error.status}")
            return None
        self.cache[tx_id] = tx
        meaning = tx.get("meaning") or {}
        ts = tx.get("timestamp")
        input_addresses = {b.get("address") for b in tx.get("inputs") or []}
        self.txs[tx_id] = {
            "id": tx_id,
            "height": tx.get("inclusionHeight"),
            "time": datetime.fromtimestamp(ts / 1000, tz=timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
            if ts
            else None,
            "inputs": len(tx.get("inputs") or []),
            "inputOwners": len(input_addresses),
            "action": meaning.get("action"),
            "protocol": meaning.get("protocol"),
            "actorName": meaning.get("actorName"),
            "counterpartyName": meaning.get("counterpartyName"),
            "link": api.link("tx", tx_id),
        }
        return tx

    def tag(self, address: str | None) -> dict[str, Any] | None:
        """The address's name tag ({name, category, current}) or None. One call per address, cached."""
        if not address or self.args.no_tags:
            return None
        if address in self.tags:
            return self.tags[address]
        if not self.budget_left():
            return None
        try:
            card = api.get(f"/v1/addresses/{address}", {"activity": 0})
        except api.ApiError:
            self.tags[address] = None
            return None
        raw = card.get("name") or None
        tag = None
        if raw and raw.get("name"):
            tag = {
                "name": raw["name"],
                "category": (raw.get("project") or {}).get("category"),
                "project": (raw.get("project") or {}).get("name"),
                "current": raw.get("current", True),
            }
        self.tags[address] = tag
        return tag

    def amount(self, box: dict[str, Any]) -> int:
        if self.args.token:
            return sum(int(a["amount"]) for a in box.get("assets") or [] if a["tokenId"] == self.args.token)
        return int(box["value"])

    def show_amount(self, amount: int) -> str:
        if self.args.token:
            shown = api.units(amount, self.token_decimals) if self.token_decimals is not None else str(amount)
            unit = self.token_name or f"units of {api.short(self.args.token)}"
            return f"{shown} {unit}"
        return f"{api.erg(amount)} ERG"

    def learn_token(self, box: dict[str, Any]) -> None:
        if not self.args.token or (self.token_name and self.token_decimals is not None):
            return
        for a in box.get("assets") or []:
            if a["tokenId"] == self.args.token:
                self.token_name = self.token_name or a.get("name")
                if self.token_decimals is None and isinstance(a.get("decimals"), int):
                    self.token_decimals = a["decimals"]

    # ---- the walk ---------------------------------------------------------------------------

    def pick(self, tx: dict[str, Any], boxes: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[str]]:
        """Boxes worth following, largest first, and notes on what was left out."""
        a = self.args
        inputs = {b.get("address") for b in tx.get("inputs") or []}
        notes: list[str] = []
        keep: list[dict[str, Any]] = []
        small = change = 0
        for box in boxes:
            self.learn_token(box)
            if box.get("ergoTree") == api.FEE_TREE:
                continue
            if a.token and self.amount(box) == 0:
                continue
            if not a.token and int(box["value"]) < self.min_nano:
                small += 1
                continue
            if a.direction == "forward" and not a.follow_change and box.get("address") in inputs:
                change += 1
                self.ends.append(self.end(box, "change back to the sender (not followed)"))
                continue
            keep.append(box)
        keep.sort(key=self.amount, reverse=True)
        if small:
            notes.append(f"tx {api.short(tx['id'])}: {small} box(es) under --min-erg not followed")
        if len(keep) > a.per_tx:
            notes.append(f"tx {api.short(tx['id'])}: {len(keep) - a.per_tx} smaller box(es) not followed (--per-tx {a.per_tx})")
            keep = keep[: a.per_tx]
        if change:
            notes.append(f"tx {api.short(tx['id'])}: {change} change box(es) back to the sender not followed")
        return keep, notes

    def end(self, box: dict[str, Any], reason: str) -> dict[str, Any]:
        tokens = [a.get("name") or api.short(a["tokenId"]) for a in (box.get("assets") or [])[:3]]
        return {
            "boxId": box["boxId"],
            "address": box.get("address"),
            "reason": reason,
            "valueNano": str(box["value"]),
            "amount": self.show_amount(self.amount(box)),
            "boxTokens": tokens,
            "link": api.link("box", box["boxId"]),
        }

    def run(self) -> None:
        a = self.args
        start_tx, only_box = a.tx, None
        if a.box:
            try:
                box = api.get(f"/v1/boxes/{a.box}")
            except api.ApiError as error:
                raise StartError(error) from None
            self.learn_token(box)
            if a.direction == "forward":
                if not box.get("spentTransactionId"):
                    self.ends.append(self.end(box, "unspent"))
                    return
                tag = self.tag(box.get("address")) if api.is_p2pk(box.get("ergoTree")) else None
                if tag and tag.get("category") in STOP_CATEGORIES:
                    self.ends.append(self.end(box, f"{tag['category']}: {tag['name']} (funds inside it cannot be followed on chain)"))
                    return
                # Forward from a box: the walk starts in the transaction that spent it, whose outputs
                # carry that box's money together with the other inputs'.
                start_tx, only_box, self.box_start = box["spentTransactionId"], None, True
            else:
                start_tx, only_box = box.get("transactionId"), None
        queue: deque[tuple[str, int, bool]] = deque([(start_tx, 0, False)])
        seen: set[str] = set()
        while queue:
            tx_id, depth, mixed_in = queue.popleft()
            if tx_id in seen:
                continue
            seen.add(tx_id)
            tx = self.fetch_tx(tx_id)
            if tx is None:
                continue
            info = self.txs[tx_id]
            # A transaction with inputs from more than one box mixes money: what leaves it is not
            # only the traced funds any more.
            mixed = mixed_in or (a.direction == "forward" and (depth > 0 or self.box_start) and info["inputs"] > 1)
            boxes = tx.get("outputs" if a.direction == "forward" else "inputs") or []
            if only_box:
                boxes = [b for b in boxes if b["boxId"] == only_box]
            chosen, notes = self.pick(tx, boxes)
            self.limits.extend(notes)
            for box in chosen:
                nxt = box.get("spentTransactionId") if a.direction == "forward" else (box.get("outputTransactionId") or box.get("transactionId"))
                edge = {
                    "from": tx_id if a.direction == "forward" else nxt,
                    "to": nxt if a.direction == "forward" else tx_id,
                    "boxId": box["boxId"],
                    "address": box.get("address"),
                    "isWallet": api.is_p2pk(box.get("ergoTree")),
                    "valueNano": str(box["value"]),
                    "amount": self.show_amount(self.amount(box)),
                    "mixed": mixed,
                    "depth": depth + 1,
                    "link": api.link("box", box["boxId"]),
                }
                if a.token:
                    edge["tokenAmount"] = str(self.amount(box))
                tag = self.tag(box.get("address")) if edge["isWallet"] else None
                if tag:
                    edge["tag"] = tag
                self.edges.append(edge)
                if a.direction == "forward" and not nxt:
                    self.ends.append(self.end(box, "unspent"))
                    continue
                if tag and tag.get("category") in STOP_CATEGORIES:
                    self.ends.append(self.end(box, f"{tag['category']}: {tag['name']} (funds inside it cannot be followed on chain)"))
                    continue
                if not a.through_contracts and not edge["isWallet"]:
                    self.ends.append(self.end(box, "contract (not followed)"))
                    continue
                if depth + 1 >= a.depth:
                    self.ends.append(self.end(box, "depth limit"))
                    continue
                if nxt not in seen:
                    queue.append((nxt, depth + 1, mixed))
        if any(e["reason"] == "depth limit" for e in self.ends):
            self.limits.append(f"depth limit {a.depth} reached: the money goes further")
        if any(e["mixed"] for e in self.edges):
            self.limits.append("edges marked mixed passed through a transaction that merged other boxes: their amounts are not only the traced funds")
        if a.direction == "backward":
            self.limits.append("backward: each input box may hold money from several earlier sources")

    def label_ends(self) -> None:
        """Tags for end addresses that are contracts or were not looked up during the walk."""
        for end in self.ends:
            addr = end.get("address")
            tag = self.tags.get(addr) if addr in self.tags else self.tag(addr)
            if tag:
                end["tag"] = tag


def markdown(r: dict[str, Any]) -> str:
    p = r["params"]
    forward = p["direction"] == "forward"
    lines = [f"### Trace {p['direction']} from {api.short(r['start'], 10)}", ""]
    by_tx: dict[str | None, list[dict[str, Any]]] = {}
    for e in r["edges"]:
        by_tx.setdefault(e["from"] if forward else e["to"], []).append(e)
    for tx_id, info in r["txs"].items():
        what = f" {info['action']}" if info["action"] else ""
        who = info["actorName"] or info["counterpartyName"]
        lines.append(f"- [{api.short(tx_id)}]({info['link']}) block {info['height']}{what}{f' ({who})' if who else ''}")
        for e in by_tx.get(tx_id, []):
            arrow = "→" if forward else "←"
            nxt = e["to"] if forward else e["from"]
            tag = f" [{e['tag']['name']}]" if e.get("tag") else ""
            mixed = " (mixed)" if e["mixed"] else ""
            lines.append(
                f"  - {arrow} {e['amount']}{mixed} in box [{api.short(e['boxId'])}]({e['link']}) "
                f"of {api.short(e['address'])}{tag} {arrow} {api.short(nxt) if nxt else 'unspent'}"
            )
    if r["ends"]:
        lines += ["", "Ends:"]
        for end in r["ends"]:
            tag = f" [{end['tag']['name']}]" if end.get("tag") else ""
            holds = f", box also holds {', '.join(end['boxTokens'])}" if end.get("boxTokens") and not p["token"] else ""
            lines.append(f"- {api.short(end['address'])}{tag}: {end['amount']} in box {api.short(end['boxId'])}{holds}: {end['reason']}")
    if r["limits"]:
        lines += ["", "Limits (the picture is partial):"] + [f"- {x}" for x in r["limits"]]
    lines += ["", f"{r['apiCalls']} API calls."]
    return "\n".join(lines)


def hex64(value: str, parser: argparse.ArgumentParser) -> str:
    v = (value or "").strip().lower()
    if len(v) != 64 or not set(v) <= HEX64:
        parser.error(f"not a 64-hex id: {value!r}")
    return v


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    src = p.add_mutually_exclusive_group(required=True)
    src.add_argument("--tx")
    src.add_argument("--box")
    p.add_argument("--direction", choices=("forward", "backward"), default="forward")
    p.add_argument("--depth", type=int, default=3)
    p.add_argument("--per-tx", type=int, default=3)
    p.add_argument("--min-erg", default="0")
    p.add_argument("--token")
    p.add_argument("--follow-change", action="store_true")
    p.add_argument("--through-contracts", action="store_true")
    p.add_argument("--no-tags", action="store_true")
    p.add_argument("--max-calls", type=int, default=60)
    p.add_argument("--format", choices=("json", "md"), default="json")
    a = p.parse_args()
    a.tx = hex64(a.tx, p) if a.tx else None
    a.box = hex64(a.box, p) if a.box else None
    a.token = hex64(a.token, p) if a.token else None
    try:
        if Decimal(str(a.min_erg)) < 0:
            raise InvalidOperation
    except InvalidOperation:
        p.error("--min-erg takes a non-negative number of ERG, such as 0.5")
    a.depth = max(1, min(8, a.depth))
    a.per_tx = max(1, min(20, a.per_tx))
    a.max_calls = max(1, min(100, a.max_calls))
    walk = Walk(a)
    try:
        walk.run()
        walk.label_ends()
    except StartError as start:
        print(json.dumps(start.error.as_json()))
        return 2
    result = {
        "start": a.tx or a.box,
        "params": {
            "direction": a.direction,
            "depth": a.depth,
            "perTx": a.per_tx,
            "minErg": a.min_erg,
            "token": a.token,
            "tokenName": walk.token_name,
            "tokenDecimals": walk.token_decimals,
            "followChange": a.follow_change,
            "throughContracts": a.through_contracts,
            "tags": not a.no_tags,
            "maxCalls": a.max_calls,
        },
        "txs": walk.txs,
        "edges": walk.edges,
        "ends": walk.ends,
        "limits": list(dict.fromkeys(walk.limits)),
        "apiCalls": api.calls_made,
    }
    print(markdown(result) if a.format == "md" else json.dumps(result, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
