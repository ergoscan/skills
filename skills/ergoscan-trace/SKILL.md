---
name: ergoscan-trace
description: >-
  Follow ERG or a token box by box through the Ergo chain with live ErgoScan data: where the outputs
  of a transaction went next (forward), or where its inputs came from (backward), several hops deep,
  with every hop backed by a real box id, amount and link. Use when the user asks where funds went,
  where they came from, to follow a payment or a token, to check whether coins reached an exchange,
  or to investigate a theft or scam on Ergo.
license: MIT
metadata:
  homepage: https://ergoscan.me
  api: https://api.ergoscan.me/docs
---

# Trace funds on Ergo

Ergo moves value in boxes. Every output box records the transaction that later spent it, and every
input box records the transaction that created it. So a trace on Ergo is exact box by box: no
heuristics are needed to link one hop to the next. The judgement is in which boxes to follow.

## Workflow

1. Find the starting point: a transaction id, or a box id when the user means one payment inside a
   transaction. For an address, run `ergoscan-address` first, then pick the transaction the user
   means from its history.
2. Choose the direction:
   - `forward`: "where did it go", "did it reach the exchange";
   - `backward`: "where did this come from".
3. From this skill's folder, run with a small budget first:

   ```bash
   python3 scripts/trace_funds.py --tx <txId> --direction forward --depth 3 --per-tx 3 --format json
   python3 scripts/trace_funds.py --box <boxId> --direction forward --depth 4
   python3 scripts/trace_funds.py --tx <txId> --token <tokenId> --depth 4   # follow one token
   ```

   - `--min-erg 1` drops dust (ERG traces only).
   - `--per-tx` follows the N largest boxes of each transaction.
   - `--max-calls` (default 60, max 100) caps API calls. The script makes 1 call a second and slows
     down when the shared limit runs low.
4. Read `ends` and `limits`, then decide whether a deeper or narrower run would answer the question.
   Narrower means a single `--box`, `--token`, or a higher `--min-erg`. Each run is independent;
   there is no cache between runs.
5. Write the answer as in [Output](#output).

## How the walk works

- The miner fee box is never followed.
- **Change.** Going forward, an output that goes back to an address that funded the transaction is
  change. It ends with `change back to the sender (not followed)`. Add `--follow-change` to follow it
  too.
- **Exchanges.** Before entering a wallet, the walk looks up its name tag. A wallet tagged as an
  exchange ends the walk (`exchange: <name>`): funds inside an exchange cannot be followed on chain.
  `--no-tags` turns this off and saves calls, but then exchanges are not recognised.
- **Contracts.** The walk stops at contracts (`isWallet: false`): DEX pools, lending and bridge
  contracts mix everyone's funds. The end says `contract (not followed)`, and `boxTokens` and the tag
  help name it ("went into an ErgoDEX pool that holds SigUSD"). Use `--through-contracts` only when
  the user asks, and say that the path past a pool is about liquidity, not the user's coins.
- **Mixed amounts.** After a transaction that merged other boxes, an edge has `mixed: true`: its amount
  is the whole box, not only the traced money. Say "a box of X ERG that includes the traced funds",
  never "X ERG of the traced funds".
- `unspent` means the funds are still in that box: the trace ends there.
- `depth limit`, `call budget` and the `--per-tx` notes in `limits` mean the picture is partial. Say so
  and offer a deeper run.
- A start that cannot be read prints `{"error": ...}` and exits 2. That means a wrong id, not a
  partial trace.

## Output

1. The answer first. For example: "The 0.96 ERG went into a wallet tagged KuCoin main wallet
   (exchange). Past that point the funds are inside the exchange and cannot be followed on chain."
   Or: "After 3 hops the money is in 5 boxes. 2 are still unspent; 3 went into ErgoDEX pools."
2. The path as a short list of hops: amount, box (linked), owner (short address and tag),
   transaction (linked), what the transaction was, and "(mixed)" where it applies.
3. What is not covered: everything in `limits`, in plain words.
4. Never state who owns an address beyond its tag.

## Rules

- Every hop in your answer is an edge in the script output. Do not connect boxes the script did not
  connect.
- An exchange deposit ends the on-chain trail. Funds inside an exchange cannot be followed on chain;
  say so instead of guessing. An exchange that is not tagged is not recognised. If a hop goes into a
  wallet with thousands of transactions, say that it may be a service.
- A theft or scam report deserves care: state facts (boxes, amounts, times, tags), not accusations.
  Point the user to the exchange's support with the transaction links when funds reached an exchange.
