---
name: ergoscan-address
description: >-
  Describe an Ergo address from live ErgoScan data: ERG and token balance (confirmed and pending),
  name tag (exchange, pool, protocol), first and last activity, transaction count, what it has been
  doing lately, and whether storage rent is coming due. Use when the user gives an Ergo address or
  an ergoscan.me/address link, or asks what a wallet holds, whose address it is, whether it is still
  active, or what it did recently.
license: MIT
metadata:
  homepage: https://ergoscan.me
  api: https://api.ergoscan.me/docs
---

# Describe an Ergo address

## Workflow

1. Get the address. From a link `https://ergoscan.me/address/{address}`, take the last part.
   - Wallet addresses start with `9` and are 51 characters.
   - Contract addresses are longer.
   - If unsure what the text is, run `/v1/resolve?q=` first.
2. From this skill's folder, run the script. It makes 4 API calls plus up to `--token-lookups` token
   cards:

   ```bash
   python3 scripts/address_report.py <address> --txs 10 --format json
   ```

   `--format md` gives a ready report. `--txs 0` skips the history. `--token-lookups 0` skips name
   lookups for unnamed tokens.
3. Answer the user's actual question from the JSON (see [Reading the result](#reading-the-result)).
4. For "what happened in transaction X of this address", hand over to `ergoscan-transaction`. For
   "where did the money go", hand over to `ergoscan-trace`.

## Reading the result

- `balance.confirmedErg` is the settled balance. `pendingErg` and `pendingTokens` are the change from
  mempool transactions not yet in a block; they can be negative.
- `tokens[]`: `display` is scaled by decimals. A token with `name: null` has no name on chain. Show it
  by its short id and say it is unnamed.
- `tag`: a name tag from a public label file (`tag.source`), with `category` (such as `exchange`),
  `project`, and `current`.
  - Quote it with its category from the output: "tagged as KuCoin main wallet (exchange)".
  - `current: false` means the tag is historical (`until`): say "was tagged as …".
  - A tag is a label, not proof of ownership.
  - No tag means unknown, not "a private person".
- `activity.firstSeen` / `lastSeen` / `txCount`: the address's whole history from the index.
- `activity.recentActions`: counts of `meaning.action` over the last `--txs` transactions (see the
  `ergoscan-transaction` skill for the words).
- `storageRent`: `blocksUntilRent` 0 means the oldest box can be charged rent now. A number means
  within 90 days (720 blocks a day). The owner can avoid rent by sending the funds to themselves.
- `notes[]`: caveats to pass on.

## Output

1. One line: what this address is and holds. Example: "Tagged as KuCoin main wallet: 2 638 013.77 ERG
   and 80 tokens, active since Aug 2023, 462 464 transactions."
2. The details the user asked for: tokens (named first; for long lists the top 15 and a count),
   recent activity, rent.
3. A link to `links.address`.

## Rules

- Every number comes from the script output for this address, fetched now. Balances change every
  block, so say "now" or give the time of the call when it matters.
- Do not rank tokens by value unless you have prices for each. Different tokens have no common unit.
- Do not label an address as a person, a scam or an exchange unless its tag says so.
- An address can be one of many in one wallet. Ergo wallets use several addresses, so "the wallet's
  balance" may be more than this address holds. Say so when the user speaks of a wallet.
