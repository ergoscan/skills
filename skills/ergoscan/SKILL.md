---
name: ergoscan
description: >-
  Look up the Ergo blockchain through ErgoScan (ergoscan.me) and its free public API
  (api.ergoscan.me): blocks, transactions, addresses, tokens and NFTs, boxes, the mempool, fees,
  storage rent, oracle prices, Rosen Bridge transfers, network statistics. Use when a task names
  Ergo, ERG, an Ergo address, transaction id, token id or box id, or asks for an explorer link or
  Explorer API call for Ergo. Routes to ergoscan-transaction, ergoscan-address or ergoscan-trace
  when the task is one of theirs.
license: MIT
metadata:
  homepage: https://ergoscan.me
  api: https://api.ergoscan.me/docs
---

# ErgoScan

ErgoScan is an explorer for the Ergo blockchain. It runs its own node and index. The website is
https://ergoscan.me. The API at https://api.ergoscan.me needs no key and allows cross-origin calls.

Use this skill as a rulebook and map. It holds no chain data: every fact you report comes from a call
you make now.

## Rules

1. **Never invent chain data.** Every address, id, amount, height, time and name you report comes
   from an API response in this session. If a call fails, say so and stop. Do not fill the gap from memory.
2. **Amounts are integers in base units.**
   - ERG has 9 decimals: 1 ERG = 1 000 000 000 nanoERG.
   - A token's amount divides by 10^decimals of that token.
   - Do the math with integers (Python `int`, JS `BigInt`), never floats.
   - Most `/v1` amounts are decimal strings, but some fields are JSON numbers: `value` and `fee` in
     list rows, a token card's `emissionAmount`, and holders' `amount`. Token supplies can exceed 2^53.
     Python's `json` keeps them exact; in JavaScript use a big-number-aware parser. Never compute
     with `amountUi` or other float fields.
   - When a token's decimals are unknown, show the raw integer and say it is raw.
3. **Link the evidence.** Give an ergoscan.me link for every transaction, address, token, box or
   block you talk about (patterns in [site map](references/site.md)).
4. **Stay inside the limits.**
   - Reads: 120 a minute per IP, and the IP may be shared. The scripts make 1 call a second and slow
     down when `x-ratelimit-remaining` runs low.
   - On HTTP 429, wait `retryAfterSec` from the body, then retry once.
   - On 503 with `"stale": true`, the index is a moment behind: wait 2 s and retry once.
5. **Say what is partial.** Pages, depth limits, missing names and `hasMore: true` mean the answer is
   not the whole picture. Tell the user.
6. **Read before write.** The only write is broadcasting a signed transaction. Do it only when the
   user asks, with a transaction they gave you. You can never sign one.
7. **Tokens are known by id, not by name.** Anyone can mint a token named like a famous one. When a
   name matches several tokens, never take the first hit. Run
   `python3 scripts/ergoscan.py token-check <name>`. It compares the candidates by holders, platform
   and issuer. Say which id you used and why.
8. **Name tags are labels, not proof.** `name` on an address (for example an exchange wallet) comes
   from a public label file whose link is in `name.fileUrl`. Quote it as "tagged as …".

## Workflow

1. Classify what the user gave you. From this skill's folder, run
   `python3 scripts/ergoscan.py resolve <text>` (or GET `/v1/resolve?q=`). It maps any id, address,
   height or token name to its kind and site link.
2. Pick the skill:

   | Task | Skill |
   | --- | --- |
   | Explain one transaction: who paid whom, fee, tokens, what it did | `ergoscan-transaction` |
   | Describe an address or wallet: balance, tokens, activity, tag | `ergoscan-address` |
   | Follow money or a token across several transactions | `ergoscan-trace` |
   | Anything else (a block, a token card, prices, fees, stats, Rosen Bridge transfers, raw API use) | this skill, [API reference](references/api.md) |

3. If a specialized skill is installed and matches, follow it completely. Otherwise use the API
   reference and `scripts/ergoscan.py get <path>`.
4. Explain Ergo terms when they matter to the answer. Boxes, eUTXO, registers, storage rent and
   ErgoTree are in [Ergo basics](references/ergo-basics.md).

## Which API path family

| Prefix | Use it for |
| --- | --- |
| `/v1/...` | ErgoScan's own shape. Amounts as strings. It adds plain-words `meaning`, `priceThen` (ERG/USD at the time), name tags and storage rent. Prefer this. |
| `/api/v1/...` | The classic Explorer API shape: amounts as JSON numbers. Use it when code already expects that shape (wallets, Fleet-style clients). |
| `/api/v0/...` | Older Explorer paths, for old code only. |

Full list with parameters: [API reference](references/api.md). The machine-readable list is
`https://api.ergoscan.me/openapi.json`. Human docs: https://api.ergoscan.me/docs.

## Helper script

`scripts/ergoscan.py` uses only the Python 3.10+ standard library:

```bash
python3 scripts/ergoscan.py resolve 1937000           # height, id, address or token name → kind + links
python3 scripts/ergoscan.py token-check SigUSD        # every token with that name, most holders first
python3 scripts/ergoscan.py get /v1/tokens/03faf2cb329f2e90d6d23b58d91bbb6c046aa143261cc21f52fbe2824bfcbf04 market=0
python3 scripts/ergoscan.py get /v1/blocks/1937000 limit=0 --fields height,id,timestamp,txCount,minerAddress
```

It paces calls, retries once on 429, on 503 stale and on a network error, and prints JSON. Every
time in milliseconds comes with a readable twin (`timestamp` → `timestampUtc`): quote that one.
Errors print as `{"error": ..., "status": ..., "url": ...}` with exit code 2. An answer over 20 000
bytes is replaced by a summary of its keys. Narrow it with `--fields`, a smaller `limit=`, or raise
`--max-bytes`.

## Output

- Lead with the answer in one or two plain sentences, then the numbers, then the links.
- Show ERG to the precision the data has. Do not round away dust when the user asks about exact amounts.
- When `priceThen` gives a dollar value, call it an estimate at the hourly average price.
