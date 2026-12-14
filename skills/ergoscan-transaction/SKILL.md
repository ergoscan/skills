---
name: ergoscan-transaction
description: >-
  Explain one Ergo transaction in plain words from live ErgoScan data: what it did (transfer, swap,
  mint, payout, bridge and 30 more actions), who paid whom, net ERG and token change per address,
  the fee, minted and burned tokens, confirmations, and the dollar value at the time. Use when the
  user gives an Ergo transaction id or an ergoscan.me/tx link, or asks what a transaction did, whether
  it went through, where the money went in it, or why a balance changed.
license: MIT
metadata:
  homepage: https://ergoscan.me
  api: https://api.ergoscan.me/docs
---

# Explain an Ergo transaction

## Workflow

1. Get the 64-hex transaction id. From a link `https://ergoscan.me/tx/{id}`, take the last part. If
   the user gave something else (a box id, an address), run `/v1/resolve?q=` first. A box points to
   its transaction through `transactionId`.
2. From this skill's folder, run the script. It makes one API call plus up to 10 token lookups:

   ```bash
   python3 scripts/explain_tx.py <txId> --format json
   ```

   Use `--format md` when the user wants a ready report (`--top N` rows, default 10; the JSON keeps
   all). `--file saved.json` works offline on a saved `/v1/transactions/{id}` response.
3. Read the JSON and write the answer as in [Output](#output). The numbers are already exact, so do
   not recompute or round them in your head.
4. If the user asks about one address in the transaction, use its row in `flows`. That row is the net
   change for that address: what it received in this transaction minus what it spent.

## How to read the result

- `status`: `confirmed` (with `height`, `time`, `confirmations`) or `pending`. A pending transaction
  can still drop out of the mempool; say so.
- `meaning`: ErgoScan's own summary. See [meaning reference](references/meaning.md).
  - `line` is a ready sentence.
  - `confidence` says how the label was decided: `exact` when a known contract decided it, `flow`
    from who paid whom, `guess` or `unknown` otherwise.
  - Say "ErgoScan reads this as …" when confidence is not `exact`.
- `flows[]`: one row per address with a non-zero change, most negative first.
  - `ergNano` and `erg` are signed changes. `tokens[]` holds signed token changes with `display`
    already scaled by decimals.
  - `isWallet: false` means a contract (a pool, a protocol, a script). Rows are sorted by ERG change,
    so the first row is the biggest ERG loss: in a swap that is the pool, not the trader.
- `inputWallets`: wallet addresses whose boxes the transaction spent. Only their keys could sign it,
  so they are the senders, and usually the fee payers. Use them to say who acted.
- `fee`: the miner fee box. It is not in `flows`. 0 is a real fee when no output pays the fee
  contract: Ergo has no minimum fee, and `notes[]` then says so. Do not call it a doubtful figure.
- `minted[]`: the one token this transaction created, if any. Its id equals the first input box id.
- `burned[]`: tokens that entered and did not come out.
- `priceThen.ergUsd`: the hourly average ERG/USD at the time. `usdThen` fields use it. Present them
  as estimates ("≈ $…").
- `notes[]`: caveats you must pass on, such as tokens shown in raw units or no summary available.

## When `meaning` is missing

Describe the transaction from `flows` and `inputWallets` only, without naming an action:

- One wallet in `inputWallets`, and the other rows are plain wallets that gained: "X sent …" (its own
  row also shows the change that came back).
- A wallet in `inputWallets` and a contract on the other side, with tokens one way and ERG the other:
  "X traded with a contract". Name the contract only if an address tag says what it is
  (`ergoscan-address` gives tags).
- No wallet in `inputWallets`: a contract or bot ran it ("contract interaction").
- A token in `minted`: "minted N of a new token".

Never guess a protocol from the shape of the boxes.

## Output

1. One sentence that answers "what happened". Use `meaning.line` when present; otherwise write it from
   the flows.
2. The facts: status and time, fee, and each relevant address with its ERG and token change. Use
   shortened addresses (`9hY16v…VENQ`) linked to the address page.
3. Anything the notes say.
4. Links: the transaction page (`links.tx`) and, for developers, the API URL (`links.api`).

Example of a good first line, from a real swap:

> Swap on ErgoDEX: 9ginYt…bgiv gave 0.52 SigUSD and got 3.244312508 ERG (≈ $0.54 then). Fee
> 0.0011 ERG, confirmed in block 1937462.

## Rules

- Every amount, address and id comes from the script output for this transaction.
- Keep the user's question in front. "Did my payment arrive?" needs the receiver's row and the
  confirmation count, not a full report.
- A big transaction (dozens of boxes) gets a summary: totals by address, the top 5 rows and a link.
  Do not paste every box.
