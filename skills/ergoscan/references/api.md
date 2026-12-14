# ErgoScan API reference

Base URL: `https://api.ergoscan.me`. No key. CORS open. All reads are `GET`.

Human docs are at https://api.ergoscan.me/docs. `https://api.ergoscan.me/openapi.json` describes
83 `/v1` paths. It does not list every served path (address history is missing) and has no
parameter schemas. This page lists the paths an agent needs most; each one was called live while
writing it.

## Limits and errors

| Kind | Limit per IP |
| --- | --- |
| Reads | 120 a minute |
| Address history pages | 1200 a minute, 2 at once |
| Submitting a transaction | 10 a minute, 2 at once |
| Streams | 2 at once |

| Status | Body | Do |
| --- | --- | --- |
| 400 | `{"error":"bad_address"}` and similar codes | Fix the input; do not retry. |
| 404 | `{"error":"not_found"}` | Not on chain, not in the mempool. Say so. |
| 429 | `{"error":"rate_limited","retryAfterSec":N}`, or `"busy"` when too many run at once | Wait N seconds, retry once. |
| 503 | `{"error":"stale","stale":true}` | The index is a moment behind. Wait 2 s, retry once. |

Response headers `x-ratelimit-limit` and `x-ratelimit-remaining` show the budget.

## Amounts and paging

- Most `/v1` amounts are decimal strings. These are JSON numbers:
  - `value` and `fee` in list rows (`/v1/transactions/recent`, a block's `txs[]`);
  - `fee` in address history items;
  - `emissionAmount` on a token card;
  - `amount` in token holders.

  Parse them without losing digits. Python's `json` does; JavaScript's `JSON.parse` does not above 2^53.
- Fields ending in `Ui` (such as `amountUi`) are floats for display only. Use `amountRaw` or `amount`.
- Times are Unix milliseconds, UTC: `timestamp`, `prevTimestamp`, `time`, `ts`, `firstTs`, `lastTs`,
  `firstSeen`, `updatedAtMs`. `scripts/ergoscan.py get` adds a readable twin next to each one
  (`timestampUtc: "2026-12-14T15:59:07Z"`). Quote the twin, or convert with code; never in your head.
- Page lists with `cursor=` from the previous answer's `nextCursor`. On `/v1/blocks` and
  `/v1/transactions/recent`, `offset` is ignored: it always returns the newest page.

## Find anything

| Path | Returns |
| --- | --- |
| `/v1/resolve?q=` | `hits[]` of `{type, id, path}`, where `type` is tx, box, block, token or address. `q` can be a height (`#1 885 000` and `1,885,000` work too), a 64-hex id, an address or a token name. Hex ids resolve in the order tx → token → block → box. |
| `/v1/tokens/search?q=&limit=` | Tokens by name or id. Merged sources can return more than `limit`. |

**Token names are not unique.** Anyone can mint a token with the name of a known one. `resolve?q=SigUSD`
returns several tokens. Identify a token by its id. When a name matches more than one token, compare the
candidates' cards (`holders`, `platform`, `issuerAddress`); `scripts/ergoscan.py token-check <name>`
does it. Say which one you used.

## Transactions

| Path | Notes |
| --- | --- |
| `/v1/transactions/{id}` | One transaction, confirmed or pending (pending: `inclusionHeight`, `timestamp` and `priceThen` are null). `inputs[]`, `outputs[]` and `dataInputs[]` are boxes with `address`, `value` (string), `assets[]` (`tokenId`, `amount`, `name`, `decimals`) and `additionalRegisters`. Inputs carry `outputTransactionId`, the tx that created them. Outputs carry `spentTransactionId` or null. Also `inclusionHeight` (null while pending), `numConfirmations`, `timestamp` (ms), `priceThen` `{ergUsd, period}` and `meaning` (below). |
| `/v1/transactions/recent?limit=&cursor=` | Latest confirmed transactions, each with `meaning`. Here `inputs` and `outputs` are counts, and the top-level `action` is often null: read `meaning.action`. |
| `/v1/mempool` | Pending transactions as a snapshot: `count`, `totalSize`, `totalFees`, and a list. |
| `/v1/mempool/transactions/byAddress/{address}` | Pending transactions that touch an address. |
| `/v1/fees/eta` | Average block interval and the next block estimate. |
| `/v1/fees/histogram` | Pending fees by fee rate, with time estimates. |
| `POST /v1/mempool/transactions/submit` | Broadcast a signed transaction (JSON body, the node's format). Returns the id. Only on the user's request. |

`meaning` is ErgoScan's plain-words summary of a transaction: `action`, `protocol`, `actor`,
`actorName`, `counterparty`, `counterpartyName`, `gave[]`, `got[]`, and `conf` (absent means exact).
The `ergoscan-transaction` skill explains how to read it. The key is absent when no summary is known.

## Addresses

| Path | Notes |
| --- | --- |
| `/v1/addresses/{address}/balance/total` | `confirmed`, `unconfirmed` and `total`, each `{nanoErgs, tokens[]}` with `tokenId`, `amount`, `decimals`, `name`. `truncated: true` means the token list was cut. |
| `/v1/addresses/{address}?activity=0` | Showcase: `name` (tag with `fileUrl` source), `firstTs`, `lastTs`, `tokenCount`, `pagination.txs.total`, `recentTxs[]` (with `meaning`), `mempoolTxs[]`. `activity=0` skips the heavier per-tx direction data. |
| `/v1/addresses/{address}/transactions?limit=&offset=&cursor=&fromHeight=&toHeight=` | History, newest first, `limit` ≤ 100 (default 50). Each item is a full transaction with `meaning` and `priceThen`. Page with `nextCursor`. **`truncated: true` is always present: it marks a page, not an error.** Use `hasMore`. |
| `/v1/boxes/unspent/byAddress/{address}?limit=&offset=` | Unspent boxes, keyset `nextCursor`. |
| `/v1/addresses/{address}/rent-due` | `blocksUntilRent`: 0 means the oldest box is due now; a number means due within 90 days; null means nothing due in 90 days. |
| `/v1/richlist?limit=` | Top ERG holders with `label`, `isContract`, `sharePct`. |

## Tokens and NFTs

| Path | Notes |
| --- | --- |
| `/v1/tokens/{id}?market=0` | Token card: `name`, `description`, `decimals`, `emissionAmount`, `type`, `issuerAddress`, `mintTxId`, registers decoded. Leave out `market=0` to also get `price` and `pools` (slower). |
| `/v1/tokens/{id}/holders?limit=&cursor=` | Holders by amount: `address`, `amount`, `amountUi`, `sharePct`. Keyset `cursor`. |
| `/v1/tokens/{id}/txs?limit=&flow=all\|swap\|mintburn&cursor=` | Transactions that moved the token. |
| `/v1/tokens/{id}/price` | Price in ERG and USD from DEX pools. |
| `/v1/tokens?limit=&offset=&sort=` | Token catalog. |
| `/v1/nfts/recent`, `/v1/nfts/search?q=`, `/v1/addresses/{address}/nfts` | NFTs (tokens with emission 1). |

## Blocks and boxes

| Path | Notes |
| --- | --- |
| `/v1/blocks?limit=&cursor=` | Latest blocks: `height`, `id`, `timestamp`, `txCount`, `size`, `feeNano`, `minerAddress`, `minerName` (a shortened address when no name is known), `valueNano` (all outputs, including the emission box the reward transaction re-creates) and `userValueNano` (the same without the reward transaction: what ordinary transactions moved). `lithos: true` marks a block mined through Lithos, the decentralized mining protocol. |
| `/v1/blocks/{id or height}?limit=0` | One block: `height`, `id`, `timestamp`, `txCount`, `minerAddress`, `feeNano`, and `txs[]` (25 by default; `limit`/`offset` page them). **The answer also carries `block`, the full raw block with every transaction, often hundreds of KB.** Read only the fields you need (`ergoscan.py get … --fields`). |
| `/v1/boxes/{boxId}` | One box: `address`, `value`, `assets[]`, `additionalRegisters` (`R4`…`R9`, each `{serializedValue, sigmaType, renderedValue}`), `ergoTree`, `spentTransactionId` (null while unspent). |
| `/v1/rent/box/{boxId}` | Storage rent for that box, under `rent`: `rent.ageBlocks`, `rent.blocksUntilRent`, `rent.rentDue`, `rent.minValueNano`, `rent.belowMinValue`, `rent.takenWhole`. |
| `/v1/boxes/byErgoTreeTemplateHash/{hash}`, `/v1/boxes/unspent/byErgoTreeTemplateHash/{hash}` | All boxes of one contract template (≤ 100 a page). |
| `/v1/boxes/byTokenId/{tokenId}` | Every box that ever held a token (≤ 100 a page). |

## Network

| Path | Notes |
| --- | --- |
| `/v1/health` | `ok`, `height`. Cheap. |
| `/v1/info` | Node info: heights, peers, version. |
| `/info` | Supply, average tx count, hash rate (classic shape). |
| `/v1/prices/erg` | ERG/USD with 24 h change. |
| `/v1/oracles/{slug}` | Oracle pool feeds. `ergusd` is ERG/USD, `xau-erg` is gold. Holds `quote`, `epoch`, `height` and the operators. |
| `/v1/stats` | Catalog of 32 network charts. Ids include `transactions`, `fees`, `hashrate`, `emission`, `active-addresses`, `dex-volume`, `rent`, `utxo`. |
| `/v1/stats/{id}?res=day\|week\|month&from=&to=&format=csv` | One series: `cols`, `rows`. `cols[0]` is the bucket start in ms UTC. |

## Rosen Bridge

| Path | Notes |
| --- | --- |
| `/v1/rosen/events?limit=&cursor=&status=` | Bridge transfers, newest first, at most 50 a page; page with `nextCursor` while `hasMore`. Each has `time` (ms), `fromChainLabel` → `toChainLabel`, `fromAddress`, `toAddress`, `tokenName`, `amountDisplay` (in token units; `amount` is raw, with `tokenDecimals`), `bridgeFeeDisplay`, `networkFeeDisplay`, `usd` (an estimate at that day's price; null when there is none), `status` (`processing`, `completed` or `fraud`), `triggerTxId` (the Ergo transaction), `sourceTxId` (on the source chain) and `paymentTxId` (on the target chain). `status=` filters. |
| `/v1/rosen/health` | Totals: `eventsTotal`, `events24h`, counts by status, and `volume[]` for 7 and 30 days: `transfers`, `priced`, `usd`, and `unpriced[]` by token. |

For "the biggest transfer in N days", page `/v1/rosen/events` until `time` is older than the window,
then rank by `usd`. Transfers with `usd: null` cannot be ranked: name them, with their token amounts.
The site page is https://ergoscan.me/rosen.

## Classic Explorer shape

`/api/v1/...` and `/api/v0/...` serve the Explorer API paths and field names, with amounts as JSON
numbers. Examples: `/api/v1/transactions/{id}`, `/api/v1/addresses/{address}/balance/total`,
`/api/v1/boxes/unspent/byAddress/{address}`, `/api/v1/blocks`. Point existing Explorer API code at
`https://api.ergoscan.me` and it works.

Careful: in JavaScript, numbers above 2^53 lose precision when parsed as JSON numbers. On these
paths every amount is a number, so parse with a big-number-aware JSON parser.
