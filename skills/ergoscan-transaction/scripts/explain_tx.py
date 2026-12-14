#!/usr/bin/env python3
"""Explain one Ergo transaction from ErgoScan's public API.

Usage (run from the skill folder):
  explain_tx.py <txId> [--format json|md] [--no-lookups]
  explain_tx.py --file saved-tx.json [--format json|md]

Online mode reads GET /v1/transactions/{id} from https://api.ergoscan.me and, for tokens whose
name or decimals the transaction does not carry, up to 10 GET /v1/tokens/{id}?market=0 calls.
--file reads a saved /v1/transactions/{id} response and makes no calls at all.

Every number in the output is computed from the API response: balance changes are inputs and
outputs summed per address, the fee is the box paid to the miner fee contract, a minted token is
the one whose id equals the first input's box id, a burned amount is what entered and did not leave.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ergoscan_api as api  # noqa: E402

TOKEN_LOOKUPS_MAX = 10

# The words ErgoScan uses for a transaction's main action (meaning.action), as shown on the site.
ACTIONS: dict[str, tuple[str, str]] = {
    "send": ("Transfer", "move"),
    "multisend": ("Multi-send", "move"),
    "self": ("Sent to self", "move"),
    "consolidate": ("Consolidation", "move"),
    "block-reward": ("Block reward", "mining"),
    "fee-collect": ("Block fees", "mining"),
    "miner-payout": ("Miner payout", "mining"),
    "rent": ("Storage rent", "mining"),
    "token-issue": ("Token issued", "token"),
    "nft-mint": ("NFT minted", "token"),
    "burn": ("Burn", "token"),
    "name-register": ("Name registered", "token"),
    "swap": ("Swap", "defi"),
    "order-place": ("Swap order", "defi"),
    "order-cancel": ("Order cancelled", "defi"),
    "lp-add": ("Add liquidity", "defi"),
    "lp-remove": ("Remove liquidity", "defi"),
    "pool-create": ("Pool created", "defi"),
    "stable-mint": ("Stablecoin mint", "defi"),
    "stable-redeem": ("Stablecoin redeem", "defi"),
    "loan": ("Loan", "defi"),
    "loan-repay": ("Loan repaid", "defi"),
    "stake": ("Deposit", "defi"),
    "unstake": ("Withdrawal", "defi"),
    "payout": ("Protocol payout", "defi"),
    "auction": ("Auction", "defi"),
    "bridge-out": ("Bridge out", "bridge"),
    "bridge-in": ("Bridge in", "bridge"),
    "mix": ("Mixing", "mixer"),
    "oracle-post": ("Oracle price post", "service"),
    "oracle-update": ("Oracle update", "service"),
    "service": ("Protocol upkeep", "service"),
    "contract-call": ("Contract call", "unknown"),
    "to-contract": ("Sent to contract", "unknown"),
}

# Actions where the actor is the one who receives: say "to X", not "by X". A miner payout is one only
# when the miner claims its own reward (sub "claim"); a pool paying out (sub "pool") is the giver.
# Whatever the action, an actor who only gave is never "to".
RECEIVING = {"payout", "miner-payout", "block-reward", "fee-collect", "bridge-in", "unstake", "rent"}


def plural(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"

CONFIDENCE = {
    "exact": "exact: a known contract or rule decided it",
    "flow": "from the money flow: no known contract, the label follows who paid whom",
    "guess": "a guess from the shape of the transaction",
    "unknown": "unknown",
}


class TokenBook:
    """Names and decimals of tokens: first from the boxes, then (online) from the token card."""

    def __init__(self, online: bool):
        self.online = online
        self.facts: dict[str, dict[str, Any]] = {}
        self.lookups = 0
        self.missing: list[str] = []

    def see(self, asset: dict[str, Any]) -> None:
        fact = self.facts.setdefault(asset["tokenId"], {"name": None, "decimals": None})
        if fact["name"] is None and asset.get("name"):
            fact["name"] = asset["name"]
        if fact["decimals"] is None and isinstance(asset.get("decimals"), int):
            fact["decimals"] = asset["decimals"]

    def fill(self, token_ids: list[str]) -> None:
        for token_id in token_ids:
            fact = self.facts.setdefault(token_id, {"name": None, "decimals": None})
            if fact["name"] is not None and fact["decimals"] is not None:
                continue
            if not self.online or self.lookups >= TOKEN_LOOKUPS_MAX:
                self.missing.append(token_id)
                continue
            self.lookups += 1
            try:
                card = api.get(f"/v1/tokens/{token_id}", {"market": 0})
            except api.ApiError:
                self.missing.append(token_id)
                continue
            fact["name"] = fact["name"] or card.get("name")
            if fact["decimals"] is None and isinstance(card.get("decimals"), int):
                fact["decimals"] = card["decimals"]
            if fact["name"] is None or fact["decimals"] is None:
                self.missing.append(token_id)

    def show(self, token_id: str | None, amount: int) -> dict[str, Any]:
        if token_id is None:
            return {"tokenId": None, "name": "ERG", "decimals": 9, "amount": str(amount), "display": api.erg(amount)}
        fact = self.facts.get(token_id, {})
        decimals = fact.get("decimals")
        return {
            "tokenId": token_id,
            "name": fact.get("name"),
            "decimals": decimals,
            "amount": str(amount),
            # Without known decimals the raw integer is the only honest number.
            "display": api.units(amount, decimals) if decimals is not None else str(amount),
        }


def asset_text(item: dict[str, Any]) -> str:
    name = item.get("name") or (api.short(item["tokenId"]) if item.get("tokenId") else "ERG")
    unit = "" if item.get("decimals") is not None or item.get("tokenId") is None else " (raw units)"
    return f"{item['display'].lstrip('+')} {name}{unit}"


def meaning_view(meaning: dict[str, Any] | None, book: TokenBook) -> dict[str, Any] | None:
    if not meaning:
        return None
    action = meaning.get("action")
    label, family = ACTIONS.get(action, (action or "Unknown", "unknown"))
    conf = meaning.get("conf", "exact")

    def side(items: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
        out = []
        for item in items or []:
            token = item.get("token")
            if token:
                book.see({"tokenId": token, "name": item.get("name"), "decimals": item.get("decimals")})
            out.append(book.show(token, int(item["amount"])))
        return out

    gave, got = side(meaning.get("gave")), side(meaning.get("got"))
    sub = meaning.get("sub")
    receiving = action in RECEIVING and sub != "pool" and not (gave and not got)
    who = meaning.get("actorName") or api.short(meaning.get("actor"))
    line = label
    if meaning.get("protocol") and meaning["protocol"] != "ergo":
        line += f" ({meaning['protocol']})"
    if meaning.get("label"):
        line += f", {meaning['label']}"
    count, count2 = meaning.get("count"), meaning.get("count2")
    if action == "consolidate" and count:
        line += f", {count} boxes into {count2 or 0}"
    elif action == "multisend" and count:
        line += f" to {count} addresses"
    elif action in ("fee-collect", "rent") and count:
        line += f", {count} boxes"
    if who:
        line += f" {'to' if receiving else 'by'} {who}"
    if action == "miner-payout" and sub == "pool" and count:
        line += " to " + plural(count, "miner", "miners")
    if meaning.get("counterparty") or meaning.get("counterpartyName"):
        line += f" to {meaning.get('counterpartyName') or api.short(meaning.get('counterparty'))}"
    if meaning.get("chain"):
        line += f" ({'to' if action == 'bridge-out' else 'from'} {meaning['chain']})"
    parts = []
    if gave:
        parts.append("gave " + ", ".join(asset_text(x) for x in gave))
    if got:
        parts.append("got " + ", ".join(asset_text(x) for x in got))
    if parts:
        line += ": " + "; ".join(parts)
    if action == "miner-payout" and count2:
        line += f", from {plural(count2, 'block reward', 'block rewards')}"
    re_share = meaning.get("reemission")
    if re_share and re_share.get("amount"):
        # EIP-27: the part of a block reward that goes to the re-emission contract.
        line += f" (+{asset_text(book.show(re_share.get('token'), int(re_share['amount'])))} to re-emission)"
    extras = []
    for e in meaning.get("extra") or []:
        asset = e.get("asset") or {}
        if not asset.get("amount"):
            continue
        to = "re-emission" if e.get("role") == "reemission" else (e.get("name") or api.short(e.get("to")))
        extras.append(f"{asset_text(book.show(asset.get('token'), int(asset['amount'])))} to {to}")
    if extras:
        more = f" and {len(extras) - 2} more" if len(extras) > 2 else ""
        line += "; also " + ", ".join(extras[:2]) + more
    if meaning.get("each"):
        each = meaning["each"]
        line += f", {asset_text(book.show(each.get('token'), int(each['amount'])))} each"
    also = [ACTIONS.get(a, (a, ""))[0] for a in meaning.get("secondary") or []]
    if also:
        line += ". Also: " + ", ".join(also)
    if "feePayer" in meaning:
        payer = meaning["feePayer"]
        line += ". Fee paid by " + (api.short(payer) if payer else "an executor bot")
    return {
        "action": action,
        "label": label,
        "family": family,
        "protocol": meaning.get("protocol"),
        "confidence": conf,
        "confidenceText": CONFIDENCE.get(conf, conf),
        "actor": meaning.get("actor"),
        "actorName": meaning.get("actorName"),
        "counterparty": meaning.get("counterparty"),
        "counterpartyName": meaning.get("counterpartyName"),
        "gave": gave,
        "got": got,
        "secondary": meaning.get("secondary") or [],
        "stepLabel": meaning.get("label"),
        "venues": meaning.get("venues") or [],
        "count": count,
        "count2": count2,
        "feePayer": meaning.get("feePayer", "actor"),
        "chain": meaning.get("chain"),
        "sub": sub,
        "truncated": bool(meaning.get("truncated")),
        "line": line,
        "raw": meaning,
    }


def analyze(tx: dict[str, Any], online: bool = False) -> dict[str, Any]:
    book = TokenBook(online)
    inputs, outputs = tx.get("inputs") or [], tx.get("outputs") or []
    fee = 0
    flows: dict[str, dict[str, Any]] = {}
    token_in: dict[str, int] = {}
    token_out: dict[str, int] = {}

    def flow(box: dict[str, Any]) -> dict[str, Any]:
        address = box.get("address") or f"ergoTree:{(box.get('ergoTree') or '')[:16]}"
        return flows.setdefault(
            address,
            {"address": address, "isWallet": api.is_p2pk(box.get("ergoTree")), "nano": 0, "tokens": {}},
        )

    for box in inputs:
        f = flow(box)
        f["nano"] -= int(box["value"])
        for asset in box.get("assets") or []:
            book.see(asset)
            f["tokens"][asset["tokenId"]] = f["tokens"].get(asset["tokenId"], 0) - int(asset["amount"])
            token_in[asset["tokenId"]] = token_in.get(asset["tokenId"], 0) + int(asset["amount"])
    for box in outputs:
        if box.get("ergoTree") == api.FEE_TREE:
            fee += int(box["value"])
            continue
        f = flow(box)
        f["nano"] += int(box["value"])
        for asset in box.get("assets") or []:
            book.see(asset)
            f["tokens"][asset["tokenId"]] = f["tokens"].get(asset["tokenId"], 0) + int(asset["amount"])
            token_out[asset["tokenId"]] = token_out.get(asset["tokenId"], 0) + int(asset["amount"])

    # Wallets (P2PK) that own inputs: the likely signers, and usually who paid the fee.
    input_wallets = list(dict.fromkeys(b.get("address") for b in inputs if api.is_p2pk(b.get("ergoTree"))))
    first_input = inputs[0]["boxId"] if inputs else None
    minted_ids = [t for t in token_out if t == first_input and t not in token_in]
    burned = {t: token_in[t] - token_out.get(t, 0) for t in token_in if token_in[t] > token_out.get(t, 0)}
    shown = {t for f in flows.values() for t, d in f["tokens"].items() if d != 0}
    book.fill(sorted(shown | set(minted_ids) | set(burned)))

    price = tx.get("priceThen") or None
    erg_usd = price.get("ergUsd") if isinstance(price, dict) else None
    rows = []
    for f in flows.values():
        tokens = [
            {**book.show(t, d), "display": api.signed(book.show(t, d)["display"])}
            for t, d in sorted(f["tokens"].items())
            if d != 0
        ]
        if f["nano"] == 0 and not tokens:
            continue
        rows.append(
            {
                "address": f["address"],
                "isWallet": f["isWallet"],
                "ergNano": str(f["nano"]),
                "erg": api.signed(api.erg(f["nano"])),
                "usdThen": api.usd(f["nano"], erg_usd),
                "tokens": tokens,
                "link": api.link("address", f["address"]) if not f["address"].startswith("ergoTree:") else None,
            }
        )
    rows.sort(key=lambda r: int(r["ergNano"]))

    height = tx.get("inclusionHeight")
    ts = tx.get("timestamp")
    notes = []
    if book.missing:
        notes.append(
            f"{len(book.missing)} token(s) without a known name or decimals: shown by id, in raw units where decimals are unknown."
        )
    if not tx.get("meaning"):
        notes.append("No plain-words summary from ErgoScan for this transaction: describe it from the flows only.")
    elif tx["meaning"].get("truncated"):
        notes.append("The transaction was too large for ErgoScan to read whole: its summary covers part of it.")
    if height is None:
        notes.append("Pending: not in a block yet, and it can still drop out of the mempool.")
    if fee == 0:
        notes.append(
            "No fee: no output pays the miner fee contract. Ergo has no minimum fee, so a miner may never pick it up."
            if height is None
            else "No fee: no output pays the miner fee contract. Ergo has no minimum fee and a miner included it anyway; 0 is the real fee, not a reading error."
        )
    if erg_usd is None:
        notes.append("No ERG price for the time of this transaction: no dollar figures.")
    return {
        "id": tx.get("id"),
        "status": "confirmed" if height is not None else "pending",
        "height": height,
        "blockId": tx.get("blockId"),
        "time": datetime.fromtimestamp(ts / 1000, tz=timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z") if ts else None,
        "confirmations": tx.get("numConfirmations"),
        "counts": {
            "inputs": len(inputs),
            "outputs": len(outputs),
            "dataInputs": len(tx.get("dataInputs") or []),
        },
        "fee": {"nanoErg": str(fee), "erg": api.erg(fee), "usdThen": api.usd(fee, erg_usd)},
        "meaning": meaning_view(tx.get("meaning"), book),
        "inputWallets": input_wallets,
        "flows": rows,
        "minted": [book.show(t, token_out[t]) for t in minted_ids],
        "burned": [book.show(t, n) for t, n in sorted(burned.items())],
        "priceThen": price,
        "links": {
            "tx": api.link("tx", tx.get("id")),
            "block": api.link("block", height) if height is not None else None,
            "api": f"{api.API}/v1/transactions/{tx.get('id')}",
        },
        "tokenLookups": book.lookups,
        "notes": notes,
    }


def dollars(text: str | None) -> str:
    """' (≈ $1.23)' for human text; nothing when there is no price or it rounds to zero cents."""
    if not text or text.lstrip("-") == "0.00":
        return ""
    return f" (≈ -${text[1:]})" if text.startswith("-") else f" (≈ ${text})"


def markdown(r: dict[str, Any], top: int = 10) -> str:
    lines = [f"### Transaction {api.short(r['id'], 10)}", ""]
    if r["meaning"]:
        lines += [f"**{r['meaning']['line']}**", "", f"How sure: {r['meaning']['confidenceText']}.", ""]
    if r["status"] == "confirmed":
        lines.append(f"- Status: confirmed in block {r['height']}, {r['time']}")
    else:
        lines.append("- Status: pending in the mempool")
    if r["confirmations"] is not None:
        lines.append(f"- Confirmations: {r['confirmations']}")
    fee_text = " (no fee box: this transaction paid no fee)" if r["fee"]["nanoErg"] == "0" else dollars(r["fee"]["usdThen"])
    lines.append(f"- Fee: {r['fee']['erg']} ERG{fee_text}")
    c = r["counts"]
    lines.append(f"- Boxes: {c['inputs']} in, {c['outputs']} out, {c['dataInputs']} read-only")
    if r["inputWallets"]:
        lines.append("- Signed by (wallets spending inputs): " + ", ".join(api.short(w) for w in r["inputWallets"]))
    lines += ["", "| Address | ERG change | Token changes |", "| --- | --- | --- |"]
    # Largest moves first in the table; the JSON keeps every row.
    rows = sorted(r["flows"], key=lambda x: abs(int(x["ergNano"])), reverse=True)
    for row in rows[:top]:
        kind = "" if row["isWallet"] else " (contract)"
        tokens = "; ".join(f"{t['display']} {t['name'] or api.short(t['tokenId'])}" for t in row["tokens"]) or "—"
        who = f"[{api.short(row['address'])}]({row['link']})" if row["link"] else api.short(row["address"])
        lines.append(f"| {who}{kind} | {row['erg']}{dollars(row['usdThen'])} | {tokens} |")
    if len(rows) > top:
        rest = sum(int(x["ergNano"]) for x in rows[top:])
        lines.append(f"| … {len(rows) - top} more addresses | {api.signed(api.erg(rest))} in total | see the JSON |")
    for title, items in (("Minted", r["minted"]), ("Burned", r["burned"])):
        if items:
            lines += ["", f"{title}: " + ", ".join(asset_text(x) for x in items)]
    if r["notes"]:
        lines += [""] + [f"_Note: {n}_" for n in r["notes"]]
    if r["priceThen"]:
        lines += ["", f"_Dollar figures use 1 ERG = ${r['priceThen'].get('ergUsd')} (average of that {r['priceThen'].get('period')}), an estimate._"]
    lines += ["", f"Source: [ErgoScan]({r['links']['tx']}) · [API]({r['links']['api']})"]
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("tx_id", nargs="?", help="64-hex transaction id")
    parser.add_argument("--file", help="saved /v1/transactions/{id} JSON (no network)")
    parser.add_argument("--format", choices=("json", "md"), default="json")
    parser.add_argument("--no-lookups", action="store_true", help="do not fetch token cards")
    parser.add_argument("--top", type=int, default=10, help="rows in the markdown table (JSON keeps all)")
    args = parser.parse_args()
    if args.file:
        tx = json.loads(Path(args.file).read_text(encoding="utf-8"))
        online = False
    else:
        tx_id = (args.tx_id or "").strip().lower()
        if len(tx_id) != 64 or any(ch not in "0123456789abcdef" for ch in tx_id):
            parser.error("a transaction id is 64 hex characters")
        try:
            tx = api.get(f"/v1/transactions/{tx_id}")
        except api.ApiError as error:
            print(json.dumps(error.as_json()))
            return 2
        online = not args.no_lookups
    result = analyze(tx, online=online)
    result["apiCalls"] = api.calls_made
    print(markdown(result, max(1, args.top)) if args.format == "md" else json.dumps(result, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
