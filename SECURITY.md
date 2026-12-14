# Security

Please report security problems privately through
[GitHub private vulnerability reporting](https://github.com/ergoscan/skills/security/advisories/new),
not in a public issue.

These skills only read public chain data from https://api.ergoscan.me. They never sign or hold keys.
The one write path is broadcasting a transaction the user already signed. The skills tell agents to
do that only on the user's request.
