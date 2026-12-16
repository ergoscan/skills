<p align="center"><img src="https://raw.githubusercontent.com/ergoscan/ergoscan/main/brand/banner.png" alt="ErgoScan" width="100%"></p>

# ErgoScan skills

[Agent Skills](https://agentskills.io) that let an AI agent read the Ergo blockchain through
[ErgoScan](https://ergoscan.me) and its free public API. The skills tell the agent to take every
address, amount and transaction id from a live API call and to give a link the reader can check.

| Skill | What it does |
| --- | --- |
| [ergoscan](skills/ergoscan/SKILL.md) | The map: API paths, limits, site links, Ergo basics, and a small CLI (`resolve`, `token-check`, `get`). Routes to the skills below. |
| [ergoscan-transaction](skills/ergoscan-transaction/SKILL.md) | Explains one transaction: what it did, net ERG and token change per address, fee, minted and burned tokens, dollar value at the time. |
| [ergoscan-address](skills/ergoscan-address/SKILL.md) | Describes one address: balance, tokens, name tag, first and last activity, recent actions, storage rent. |
| [ergoscan-trace](skills/ergoscan-trace/SKILL.md) | Follows ERG or one token box by box, forward or backward. It stops at exchanges and contracts, sets change aside, marks amounts mixed with other money, and links every hop. |

## Install

With the [skills CLI](https://github.com/vercel-labs/skills):

```bash
npx skills add ergoscan/skills                             # all four
npx skills add ergoscan/skills --skill ergoscan-transaction
```

By hand: a skill is a folder with a `SKILL.md`. Copy the folders you want into your agent's skills
directory, for example `~/.claude/skills/` for Claude Code:

```bash
git clone https://github.com/ergoscan/skills.git ergoscan-skills
cp -r ergoscan-skills/skills/* ~/.claude/skills/
```

Each folder works on its own; copy it whole so `SKILL.md` stays at its root.

## Requirements

- Python 3.10 or newer, standard library only. Nothing to `pip install`.
- Network access to `https://api.ergoscan.me`. No API key.
- The scripts make 1 call a second and slow down when the API's remaining budget runs low. The API
  allows 120 reads a minute per IP.

## Try the scripts

```bash
cd skills/ergoscan-transaction
python3 scripts/explain_tx.py 9785fc4c15b3479d275c0cf951ed599cc218b245182c71cd9a98d01ef1ec9d59 --format md

cd ../ergoscan-address
python3 scripts/address_report.py 9how9k2dp67jXDnCM6TeRPKtQrToCs5MYL2JoSgyGHLXm1eHxWs --format md

cd ../ergoscan-trace
python3 scripts/trace_funds.py --tx dc9203880961b5bc32ef9956319e42a61f3eb77b18253a4988125537370d53d0 --format md
```

## How the numbers stay right

- Amounts are integers in base units end to end. ERG and token amounts are never put through floats;
  decimals are applied as exact string formatting.
- Balance changes are computed from the transaction's own boxes: inputs and outputs summed per
  address, the fee box set apart. The tests check that every saved transaction balances to zero.
- A minted token is recognised by the chain rule (its id equals the first input box id), not by name.
- Partial results say they are partial. A trace that stops on depth or on its call budget lists that
  in `limits`.
- Token names are not trusted: `token-check` compares every token that shares a name.

## Develop

```bash
set -e
python3 scripts/validate_skills.py                 # frontmatter, names, links, helper copies
python3 -m unittest discover -s tests              # validator and HTTP helper tests
for d in skills/*/tests; do (cd "$(dirname "$d")" && python3 -m unittest discover -s tests); done
```

All tests run offline. `shared/ergoscan_api.py` is the one HTTP helper. Edit it there and run
`python3 scripts/sync_shared.py` to copy it into each skill.

## Links

- Explorer: https://ergoscan.me
- For apps that take an MCP server (Grok, Claude, ChatGPT, Cursor): https://mcp.ergoscan.me, no install. Code: [ergoscan/mcp](https://github.com/ergoscan/mcp)
- API docs: https://api.ergoscan.me/docs
- Problems with the data or the API: https://github.com/ergoscan/ergoscan/issues
- Problems with these skills: [issues here](https://github.com/ergoscan/skills/issues)

## License

MIT. See [LICENSE](LICENSE).
