# Contributing

Issues and pull requests are welcome.

- Keep each skill self-contained: a folder with `SKILL.md`, and optional `scripts/`, `references/`,
  `tests/`.
- Scripts use the Python standard library only and run on Python 3.10+.
- Every API path or field a skill relies on must be checked against the live API
  (`https://api.ergoscan.me`) when you add it.
- Tests run offline: save real responses as fixtures or replace `ergoscan_api.get`.
- Before a pull request:

  ```bash
  set -e
  python3 scripts/sync_shared.py
  python3 scripts/validate_skills.py
  python3 -m unittest discover -s tests
  for d in skills/*/tests; do (cd "$(dirname "$d")" && python3 -m unittest discover -s tests); done
  ```
