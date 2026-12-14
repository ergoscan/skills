#!/usr/bin/env python3
"""Report on one Ergo address from ErgoScan's public API.

Usage (run from the skill folder):
  python3 scripts/address_report.py <address> [--txs N] [--format json|md] [--token-lookups N]

Calls (all GET on https://api.ergoscan.me, at most 2 a second):
  /v1/addresses/{address}/balance/total        confirmed, pending and total ERG and tokens
  /v1/addresses/{address}?activity=0           name tag, first and last activity, tx count
  /v1/addresses/{address}/transactions?limit=N latest transactions with their plain-words meaning
  /v1/addresses/{address}/rent-due             storage rent: blocks until the oldest box is due
  /v1/tokens/{id}?market=0                     names of unnamed tokens, at most --token-lookups

Amounts stay exact: integers in base units plus a decimal string from the token's decimals.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ergoscan_api as api  # noqa: E402

BLOCKS_PER_DAY = 720  # two-minute blocks
TXS_MAX = 100


def iso(ms: int | None) -> str | None:
    if not ms:
        return None
    return datetime.fromtimestamp(ms / 1000, tz=timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def token_rows(tokens: list[dict[str, Any]], names: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    rows = []
    for t in tokens or []:
        fact = names.get(t["tokenId"], {})
        name = t.get("name") or fact.get("name")
        decimals = t.get("decimals") if isinstance(t.get("decimals"), int) else fact.get("decimals")
        rows.append(
            {
                "tokenId": t["tokenId"],
                "name": name,
                "decimals": decimals,
                "amount": str(t["amount"]),
                "display": api.units(t["amount"], decimals) if decimals is not None else str(t["amount"]),
                "link": api.link("token", t["tokenId"]),
            }
        )
    # Named tokens first, then by id: there is no common unit to rank different tokens by size.
    rows.sort(key=lambda r: (r["name"] is None, (r["name"] or "").lower(), r["tokenId"]))
    return rows


def report(address: str, txs: int = 10, token_lookups: int = 10) -> dict[str, Any]:
    balance = api.get(f"/v1/addresses/{address}/balance/total")
    showcase = api.get(f"/v1/addresses/{address}", {"activity": 0})
    history = api.get(f"/v1/addresses/{address}/transactions", {"limit": txs}) if txs else {"items": []}
    rent = api.get(f"/v1/addresses/{address}/rent-due")

    confirmed = balance.get("confirmed") or {}
    pending = balance.get("unconfirmed") or {}
    names: dict[str, dict[str, Any]] = {}
    unnamed = [t["tokenId"] for t in confirmed.get("tokens") or [] if not t.get("name")]
    lookups = 0
    for token_id in unnamed[:token_lookups]:
        lookups += 1
        try:
            card = api.get(f"/v1/tokens/{token_id}", {"market": 0})
            names[token_id] = {"name": card.get("name"), "decimals": card.get("decimals")}
        except api.ApiError:
            pass

    recent = []
    actions: Counter[str] = Counter()
    for item in history.get("items") or []:
        meaning = item.get("meaning") or {}
        if meaning.get("action"):
            actions[meaning["action"]] += 1
        recent.append(
            {
                "id": item["id"],
                "height": item.get("inclusionHeight"),
                "time": iso(item.get("timestamp")),
                "action": meaning.get("action"),
                "protocol": meaning.get("protocol"),
                "confidence": meaning.get("conf", "exact") if meaning else None,
                "link": api.link("tx", item["id"]),
            }
        )

    tag = showcase.get("name") or None
    pages = (showcase.get("pagination") or {}).get("txs") or {}
    blocks = rent.get("blocksUntilRent")
    tokens = token_rows(confirmed.get("tokens") or [], names)
    notes = []
    if len(unnamed) > token_lookups:
        notes.append(f"{len(unnamed) - token_lookups} more token(s) without a name were not looked up.")
    # Address history always says truncated: true (it is one page); only the balance flag matters.
    if balance.get("truncated"):
        notes.append("The token list of this address was cut by the API: the token count may be higher.")
    raw_units = [t for t in tokens if t["decimals"] is None]
    if raw_units:
        notes.append(f"{len(raw_units)} token(s) with unknown decimals are shown in raw units.")
    tx_total = pages.get("total")
    if not tx_total and not showcase.get("firstTs") and confirmed.get("nanoErgs") in (None, "0", 0):
        notes.append("This address has never appeared on chain: no transactions, no balance.")
    if tag and tag.get("current") is False:
        notes.append(f"The tag {tag.get('name')!r} is historical (until {tag.get('until')}): say \"was tagged as\".")
    return {
        "address": address,
        "kind": "wallet" if address.startswith("9") and len(address) == 51 else "contract or script address",
        "tag": {
            "name": tag.get("name"),
            "kind": tag.get("kind"),
            "project": (tag.get("project") or {}).get("name"),
            "category": (tag.get("project") or {}).get("category"),
            "current": tag.get("current", True),
            "until": tag.get("until"),
            "source": tag.get("fileUrl"),
        }
        if tag
        else None,
        "balance": {
            "confirmedNanoErg": str(confirmed.get("nanoErgs", "0")),
            "confirmedErg": api.erg(confirmed.get("nanoErgs", 0)),
            "pendingNanoErg": str(pending.get("nanoErgs", "0")),
            "pendingErg": api.erg(pending.get("nanoErgs", 0)),
            "tokenCount": len(confirmed.get("tokens") or []),
        },
        "pendingTokens": token_rows(pending.get("tokens") or [], names),
        "tokens": tokens,
        "activity": {
            "firstSeen": iso(showcase.get("firstTs")),
            "lastSeen": iso(showcase.get("lastTs")),
            "txCount": tx_total,
            "pendingTxs": len(showcase.get("mempoolTxs") or []),
            "recentActions": dict(actions.most_common()),
        },
        "recent": recent,
        "storageRent": {
            "blocksUntilRent": blocks,
            "daysUntilRent": round(blocks / BLOCKS_PER_DAY, 1) if isinstance(blocks, int) else None,
            "meaning": (
                "the oldest box is already due"
                if blocks == 0
                else "due within 90 days"
                if isinstance(blocks, int)
                else "nothing due within 90 days"
            ),
        },
        "links": {"address": api.link("address", address), "api": f"{api.API}/v1/addresses/{address}"},
        "tokenLookups": lookups,
        "apiCalls": api.calls_made,
        "notes": notes,
    }


def markdown(r: dict[str, Any], token_rows_max: int = 15) -> str:
    b, a = r["balance"], r["activity"]
    title = r["tag"]["name"] if r["tag"] else api.short(r["address"], 8)
    lines = [f"### {title}", "", f"[{api.short(r['address'], 10)}]({r['links']['address']}) · {r['kind']}", ""]
    if r["tag"]:
        t = r["tag"]
        about = ", ".join(x for x in (t["category"], t["project"], t["kind"]) if x)
        when = "" if t["current"] is not False else f", until {t['until']}"
        lines.append(f"- Tag: {t['name']} ({about}{when})")
    pending = f", {b['pendingErg']} ERG pending" if b["pendingNanoErg"] not in ("0", "") else ""
    lines.append(f"- Balance: {b['confirmedErg']} ERG{pending}, {b['tokenCount']} token(s)")
    if a["txCount"]:
        lines.append(f"- Active: {a['firstSeen']} → {a['lastSeen']}, {a['txCount']} transactions")
    else:
        lines.append("- Active: never seen on chain")
    lines.append(f"- Storage rent: {r['storageRent']['meaning']}")
    if a["recentActions"]:
        lines.append("- Latest actions: " + ", ".join(f"{k} ×{v}" for k, v in a["recentActions"].items()))
    if r["tokens"]:
        lines += ["", "| Token | Amount |", "| --- | --- |"]
        for t in r["tokens"][:token_rows_max]:
            lines.append(f"| [{t['name'] or api.short(t['tokenId'])}]({t['link']}) | {t['display']} |")
        if len(r["tokens"]) > token_rows_max:
            lines.append(f"| … {len(r['tokens']) - token_rows_max} more | |")
    if r["recent"]:
        lines += ["", "| When | Action | Tx |", "| --- | --- | --- |"]
        for t in r["recent"]:
            lines.append(f"| {t['time']} | {t['action'] or '—'} | [{api.short(t['id'])}]({t['link']}) |")
    if r["notes"]:
        lines += [""] + [f"_Note: {n}_" for n in r["notes"]]
    lines += ["", f"Source: [ErgoScan]({r['links']['address']}) · [API]({r['links']['api']})"]
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("address")
    parser.add_argument("--txs", type=int, default=10, help=f"latest transactions to list (0–{TXS_MAX})")
    parser.add_argument("--token-lookups", type=int, default=10)
    parser.add_argument("--format", choices=("json", "md"), default="json")
    args = parser.parse_args()
    address = args.address.strip()
    if not address.isalnum():
        parser.error("an Ergo address is base58 text")
    try:
        r = report(address, max(0, min(TXS_MAX, args.txs)), max(0, args.token_lookups))
    except api.ApiError as error:
        print(json.dumps(error.as_json()))
        return 2
    print(markdown(r) if args.format == "md" else json.dumps(r, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
