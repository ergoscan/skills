# Ergo basics for explaining chain data

Use these facts to explain what the API returns. Keep explanations short and tie them to the data in
front of you.

## Boxes (eUTXO)

- Ergo has no account balances on chain. Value lives in **boxes**. A box holds ERG, tokens, a
  spending condition (the **ErgoTree**) and up to six extra registers `R4`…`R9`.
- A transaction **spends** whole boxes (inputs) and **creates** new boxes (outputs). Change comes back
  as a new box, usually to the sender's own address. That is why a simple payment often shows two
  outputs to two addresses plus a fee box.
- Ergo cannot spend part of a box. "Sent 5 ERG" is shown by the net change per address, which the
  `ergoscan-transaction` script computes.
- **Data inputs** are boxes a transaction reads without spending. Oracle prices are used this way.
- An **address** is an encoding of an ErgoTree:
  - a wallet (P2PK) address starts with `9` and is 51 characters;
  - a contract (P2S) address is longer, often hundreds of characters;
  - a pay-to-script-hash (P2SH) address starts with `8` and is about 40 characters (a contract
    address can also start with `8`, but it is longer).
- A box id, transaction id, token id and block id are all 64 hex characters. Use `/v1/resolve` to
  tell them apart.

## Fees

- The miner fee is an output box paid to the fixed fee contract (address starting `2iHkR7CWvD1R4j1y`).
  The fee is that box's value, usually 0.001–0.0011 ERG for a simple transaction.
- Some protocol transactions are paid by bots or contracts, so the user does not pay the fee.
  `meaning.feePayer` says so when ErgoScan knows.

## Tokens

- A transaction can mint at most one new token. Its id equals the id of the transaction's first input
  box. Name, description and decimals are written in the minting box registers (EIP-4).
- Decimals only change how an integer amount is shown. 1050 units of a 2-decimal token is 10.50.
- An NFT is a token with an emission of 1 and no decimals.
- A burn is a token that went into the transaction and did not come out.
- Token names are free text and not unique.

## Storage rent

- A box that stays unspent for 4 years (1 051 200 blocks) can be charged storage rent by a miner. The
  fee depends on the box size. A box with less ERG than the fee can be taken whole.
  `/v1/rent/box/{boxId}` says which case applies (`belowMinValue`, `takenWhole`).
- `/v1/addresses/{address}/rent-due` and `/v1/rent/box/{boxId}` tell how close a box is. Spending the
  box (for example sending it to yourself) resets the clock.

## Blocks and confirmations

- A block comes about every 2 minutes, about 720 a day.
- `numConfirmations` counts blocks from the transaction's block to the tip, both included: a
  transaction in the newest block has 1. A pending transaction has `inclusionHeight: null`.
- The reward for a block goes first to a contract that locks it for 720 blocks before the miner can
  spend it.

## Registers

- `R4`…`R9` hold typed values (`sigmaType`) such as numbers, byte strings or group elements.
  `renderedValue` is a readable form.
- Their meaning depends on the contract. Do not guess what a register means. Say it is contract data
  unless a protocol label (`meaning.protocol`, an address tag) explains it.
