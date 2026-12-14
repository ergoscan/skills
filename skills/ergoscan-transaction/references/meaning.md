# Reading `meaning`

`meaning` is the plain-words summary ErgoScan attaches to a transaction. It comes from
`/v1/transactions/{id}` and from every transaction in list endpoints (address history, recent
transactions). The site shows the same words.

## Fields

| Field | Meaning |
| --- | --- |
| `action` | The main thing the transaction did (table below). |
| `protocol` | The protocol whose contract decided it, such as `ergodex`, `sigmausd`, `lithos`, `rosen`, `oracle`. `ergo` marks chain-level actions (block reward, block fees, miner payout, storage rent). A plain transfer has no `protocol`. |
| `actor` / `actorName` | The address that acted (signed or triggered it), and its tag when known. |
| `counterparty` / `counterpartyName` | The other side, when there is one: the receiver of a transfer, a pool. |
| `gave[]` / `got[]` | What the actor gave and got. Each item is `{token, amount, name, decimals}`; no `token` means ERG in nanoERG. Amounts are what moved in the protocol step and may differ from the actor's net change by the fee. |
| `conf` | Absent = `exact` (a known contract or rule decided it). `flow` = decided from who paid whom. `guess` = from the shape only. `unknown`. |
| `count`, `count2` | Counts whose sense depends on the action: for `multisend`, `count` = receivers (and `count2` = NFTs when it sends NFTs); for `consolidate`, `count` boxes were merged into `count2`; for `fee-collect` and `rent`, `count` = boxes spent (`rent`: `count2` = addresses that shared the rent). |
| `each` | The amount every receiver got, when all got the same. |
| `sub` | A finer kind inside the action, for example `pool` (a mining pool payout) or `nft` on a multi-send, `collect` or `renew` on storage rent. |
| Miner payout (`miner-payout`) | Two kinds. `sub: "pool"`: the pool named in `actorName` (or its reward lock) **pays**: `gave` is what its `count` receivers got, `count2` is how many matured block-reward boxes it opened. `sub: "claim"`: a miner takes its own reward: `got`, from `count2` reward boxes. Both may carry `extra[]` with `role: "reemission"`: ERG the reward locks send to re-emission (EIP-27), which is not part of `gave`. |
| `reemission` | On a block reward: ERG of the reward owed to re-emission (EIP-27); the `got` amount is what the miner keeps. |
| `feePayer` | Present only when someone other than the actor paid the fee; `null` means an executor bot paid. |
| `secondary[]` | Further actions in the same transaction (for example a service transaction that also minted an NFT). |
| `label` | A protocol-specific name for the step, such as "Lithos collateral". |
| `venues[]` | Venues used by a swap. |
| `byContract` | The actor is a contract, not a wallet that signed. |
| `chain` | For bridge actions: the other chain. |
| `pair` | The oracle pair of a price post (for example `ERG/USD`), or the pair of a new pool. |
| `extra[]` | Further payments the actor made besides the counterparty: `{to, asset, role, name}`. |
| `viaOrder` | The swap or liquidity step was an order filled by an executor bot, not done directly. |
| `service` | `true` on routine protocol work (oracle posts, upkeep). |
| `v` | Version of the summary format. |
| `truncated` | The transaction was too large to read whole; the summary covers part of it. |

## Actions

| `action` | Shown as | Family |
| --- | --- | --- |
| `send` | Transfer | move |
| `multisend` | Multi-send | move |
| `self` | Sent to self | move |
| `consolidate` | Consolidation | move |
| `block-reward` | Block reward | mining |
| `fee-collect` | Block fees | mining |
| `miner-payout` | Miner payout | mining |
| `rent` | Storage rent | mining |
| `token-issue` | Token issued | token |
| `nft-mint` | NFT minted | token |
| `burn` | Burn | token |
| `name-register` | Name registered | token |
| `swap` | Swap | defi |
| `order-place` | Swap order | defi |
| `order-cancel` | Order cancelled | defi |
| `lp-add` | Add liquidity | defi |
| `lp-remove` | Remove liquidity | defi |
| `pool-create` | Pool created | defi |
| `stable-mint` | Stablecoin mint | defi |
| `stable-redeem` | Stablecoin redeem | defi |
| `loan` | Loan | defi |
| `loan-repay` | Loan repaid | defi |
| `stake` | Deposit | defi |
| `unstake` | Withdrawal | defi |
| `payout` | Protocol payout | defi |
| `auction` | Auction | defi |
| `bridge-out` | Bridge out | bridge |
| `bridge-in` | Bridge in | bridge |
| `mix` | Mixing | mixer |
| `oracle-post` | Oracle price post | service |
| `oracle-update` | Oracle update | service |
| `service` | Protocol upkeep | service |
| `contract-call` | Contract call | unknown |
| `to-contract` | Sent to contract | unknown |

The `service` family is routine protocol work (oracle posts, upkeep). In an address's activity, count
them briefly. But a service transaction can still move a wallet's money: a bridge watcher registration
is `service` and locks hundreds of ERG and tokens. Always check the wallet rows in `flows` before
calling one routine.
