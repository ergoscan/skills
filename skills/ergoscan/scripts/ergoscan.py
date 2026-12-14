#!/usr/bin/env python3
"""ErgoScan API from the command line. Standard library only. Run from the skill folder.

  python3 scripts/ergoscan.py resolve <text>
      What is this (tx, box, block, token, address)? Kind, label and site link for each match.

  python3 scripts/ergoscan.py token-check <name>
      Every token answering to this name, with holders, supply and issuer: copies of well-known
      tokens share their names, so compare before you pick one.

  python3 scripts/ergoscan.py get <path> [key=value ...] [--fields a,b] [--max-bytes N]
      GET any API path and print JSON. --fields keeps only these top-level keys. Answers larger than
      --max-bytes (default 20000) are replaced by a summary of their keys, so a huge block or list
      does not flood the context; raise the limit or narrow the query to see more.
      Every time in milliseconds gets a readable twin: `timestamp` 1797263947262 comes with
      `timestampUtc` "2026-12-14T15:59:07Z". Quote the twin; do not convert milliseconds by hand.

Examples:
  python3 scripts/ergoscan.py resolve 1937000
  python3 scripts/ergoscan.py token-check SigUSD
  python3 scripts/ergoscan.py get /v1/blocks/1937000 limit=0 --fields height,id,timestamp,txCount,minerAddress
"""

from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ergoscan_api as api  # noqa: E402

MAX_CANDIDATES = 8

# Keys that carry Unix time in milliseconds in ErgoScan answers (blocks, transactions, addresses,
# mempool, Rosen events, health). Matched by name, because a bare number in this range can also be
# an amount.
TIME_KEYS = {"timestamp", "time", "ts", "firstSeen", "lastSeen"}
TIME_SUFFIXES = ("Timestamp", "Ts", "AtMs")
MS_FROM, MS_TO = 1_000_000_000_000, 4_102_444_800_000  # 2001-09-09 .. 2100-01-01


def utc(ms: int) -> str:
    return datetime.fromtimestamp(ms / 1000, tz=timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def with_utc(value: Any) -> Any:
    """Add `<key>Utc` next to every millisecond time, so a reader never converts one by hand."""
    if isinstance(value, list):
        return [with_utc(item) for item in value]
    if not isinstance(value, dict):
        return value
    out: dict[str, Any] = {}
    for key, item in value.items():
        out[key] = with_utc(item)
        is_ms = isinstance(item, int) and not isinstance(item, bool) and MS_FROM <= item < MS_TO
        if is_ms and (key in TIME_KEYS or key.endswith(TIME_SUFFIXES)) and f"{key}Utc" not in value:
            out[f"{key}Utc"] = utc(item)
    return out


def resolve(text: str) -> dict[str, Any]:
    found = api.get("/v1/resolve", {"q": text})
    hits = []
    for hit in found.get("hits") or []:
        path = hit.get("path") or ""
        hits.append(
            {
                "type": hit.get("type"),
                "id": hit.get("id"),
                "label": hit.get("label"),
                "site": f"{api.SITE}{path}" if path else None,
            }
        )
    note = None
    if sum(1 for h in hits if h["type"] == "token") > 1:
        note = "Several tokens answer to this name. Run token-check to compare them before picking one."
    return {"query": text, "hits": hits, "found": bool(hits), "note": note}


def token_check(name: str) -> dict[str, Any]:
    ids = [h["id"] for h in resolve(name)["hits"] if h["type"] == "token"]
    rows = []
    for token_id in ids[:MAX_CANDIDATES]:
        try:
            card = api.get(f"/v1/tokens/{token_id}", {"market": 0})
        except api.ApiError as error:
            rows.append({"tokenId": token_id, "error": error.code or error.status})
            continue
        rows.append(
            {
                "tokenId": token_id,
                "name": card.get("name"),
                "decimals": card.get("decimals"),
                "holders": card.get("holders"),
                "emissionAmount": str(card["emissionAmount"]) if card.get("emissionAmount") is not None else None,
                "issuerAddress": card.get("issuerAddress"),
                "mintTxId": card.get("mintTxId"),
                "platform": card.get("platform"),
                "site": api.link("token", token_id),
            }
        )
    rows.sort(key=lambda r: -(r.get("holders") or 0))
    return {
        "name": name,
        "candidates": rows,
        "skipped": max(0, len(ids) - MAX_CANDIDATES),
        "how": "The genuine token usually has by far the most holders and a known platform; confirm with the project's published token id.",
    }


def main(argv: list[str]) -> int:
    if len(argv) < 2 or argv[0] not in ("resolve", "get", "token-check"):
        print(__doc__.strip(), file=sys.stderr)
        return 64
    fields: list[str] = []
    max_bytes = 20000
    rest = []
    i = 1
    while i < len(argv):
        if argv[i] == "--fields" and i + 1 < len(argv):
            fields = [f for f in argv[i + 1].split(",") if f]
            i += 2
        elif argv[i] == "--max-bytes" and i + 1 < len(argv):
            max_bytes = int(argv[i + 1])
            i += 2
        else:
            rest.append(argv[i])
            i += 1
    try:
        if argv[0] == "resolve":
            out: Any = resolve(" ".join(rest))
        elif argv[0] == "token-check":
            out = token_check(" ".join(rest))
        else:
            path = rest[0] if rest[0].startswith("/") else "/" + rest[0]
            params = dict(p.split("=", 1) for p in rest[1:] if "=" in p)
            out = with_utc(api.get(path, params))
            if fields and isinstance(out, dict):
                keep = set(fields) | {f"{k}Utc" for k in fields}
                out = {k: v for k, v in out.items() if k in keep}
    except api.ApiError as error:
        print(json.dumps(error.as_json()))
        return 2
    text = json.dumps(out, indent=2, ensure_ascii=False)
    if len(text.encode("utf-8")) > max_bytes:
        summary = {
            "truncated": True,
            "bytes": len(text.encode("utf-8")),
            "topLevelKeys": list(out.keys()) if isinstance(out, dict) else None,
            "items": len(out) if isinstance(out, list) else None,
            "hint": "Use --fields with the keys you need, a smaller limit=, or --max-bytes to raise the cap.",
        }
        text = json.dumps(summary, indent=2)
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
