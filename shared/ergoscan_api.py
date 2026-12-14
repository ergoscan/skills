"""Small HTTP helper for ErgoScan's public API (https://api.ergoscan.me). Standard library only.

Each skill folder carries an identical copy of this file so that a skill still works when it is
copied on its own. `scripts/sync_shared.py` writes the copies; CI fails if they drift.
"""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from decimal import Decimal
from typing import Any

API = os.environ.get("ERGOSCAN_API", "https://api.ergoscan.me").rstrip("/")
SITE = "https://ergoscan.me"
USER_AGENT = "ergoscan-skills/0.1 (+https://github.com/ergoscan/skills)"

# Reads are limited to 120 a minute per IP, and the IP may be shared. One call a second keeps a script
# at half the limit; when the server says fewer than SLOW_BELOW calls are left, wait longer.
MIN_INTERVAL_SEC = 1.0
SLOW_BELOW = 20
SLOW_INTERVAL_SEC = 3.0

# The miner fee contract. Every Ergo transaction pays its fee into a box with this ErgoTree.
FEE_TREE = (
    "1005040004000e36100204a00b08cd0279be667ef9dcbbac55a06295ce870b07029bfcdb2dce28d959f2815b16f81798"
    "ea02d192a39a8cc7a701730073011001020402d19683030193a38cc7b2a57300000193c2b2a57301007473027303830108"
    "cdeeac93b1a57304"
)

_last_call = 0.0
_interval = MIN_INTERVAL_SEC
calls_made = 0


class ApiError(Exception):
    """A failed call. `code` is the API's `error` string, or `network` / `bad_json`; status 0 = no answer."""

    def __init__(
        self,
        status: int,
        code: str | None,
        url: str,
        retry_after: float | None = None,
        retry_in: float | None = None,
    ):
        super().__init__(f"HTTP {status} {code or ''} {url}".strip())
        self.status = status
        self.code = code
        self.url = url
        self.retry_after = retry_after
        # Seconds to wait before one more try, or None when retrying cannot help.
        self.retry_in = retry_in

    def as_json(self) -> dict[str, Any]:
        return {"error": self.code or "http_error", "status": self.status, "url": self.url}


def get(path: str, params: dict[str, Any] | None = None, retries: int = 1, timeout: float = 20) -> Any:
    """GET a JSON document. Retries once on 429 (waits retryAfterSec), on 503 stale and on a network error.

    Every failure, including a network error and a body that is not JSON, raises ApiError.
    """
    query = {k: v for k, v in (params or {}).items() if v is not None}
    url = API + path + ("?" + urllib.parse.urlencode(query) if query else "")
    for attempt in range(retries + 1):
        try:
            return _get_once(url, timeout)
        except ApiError as error:
            if attempt >= retries or error.retry_in is None:
                raise
            time.sleep(error.retry_in)
    raise ApiError(0, "retries_exhausted", url)


def _get_once(url: str, timeout: float) -> Any:
    global _last_call, _interval, calls_made
    wait = _last_call + _interval - time.monotonic()
    if wait > 0:
        time.sleep(wait)
    _last_call = time.monotonic()
    calls_made += 1
    request = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            remaining = response.headers.get("x-ratelimit-remaining")
            if remaining is not None and remaining.isdigit():
                _interval = SLOW_INTERVAL_SEC if int(remaining) < SLOW_BELOW else MIN_INTERVAL_SEC
            raw = response.read()
    except urllib.error.HTTPError as error:
        body: Any = {}
        try:
            body = json.loads(error.read().decode("utf-8"))
        except (ValueError, OSError):
            pass
        code = body.get("error") if isinstance(body, dict) else None
        retry_after = body.get("retryAfterSec") if isinstance(body, dict) else None
        retry_in = None
        if error.code == 429:
            retry_in = min(float(retry_after or 2), 60)
        elif error.code == 503 and isinstance(body, dict) and body.get("stale"):
            retry_in = 2.0
        raise ApiError(error.code, code, url, retry_after, retry_in) from None
    except (urllib.error.URLError, TimeoutError, ConnectionError, OSError):
        raise ApiError(0, "network", url, retry_in=2.0) from None
    try:
        return json.loads(raw.decode("utf-8"))
    except ValueError:
        raise ApiError(200, "bad_json", url) from None


def units(amount: int | str, decimals: int | None) -> str:
    """Exact decimal string of an integer amount in base units. Never goes through float."""
    n = int(amount)
    if not decimals or decimals <= 0:
        return str(n)
    sign = "-" if n < 0 else ""
    whole, frac = divmod(abs(n), 10**decimals)
    tail = str(frac).rjust(decimals, "0").rstrip("0")
    return f"{sign}{whole}" + (f".{tail}" if tail else "")


def erg(nano: int | str) -> str:
    """nanoERG to ERG, exact."""
    return units(nano, 9)


def signed(text: str) -> str:
    """Prefix a plus sign to a non-negative decimal string (for balance changes)."""
    return text if text.startswith("-") else "+" + text


def usd(nano: int | str, erg_usd: float | None) -> str | None:
    """Dollar estimate of a nanoERG amount at a given ERG price, two decimals. None without a price."""
    if erg_usd is None:
        return None
    value = Decimal(int(nano)) / Decimal(10**9) * Decimal(str(erg_usd))
    return f"{value.quantize(Decimal('0.01'))}"


def short(value: str | None, keep: int = 6) -> str:
    """9hY16v…VENQ style shortening for ids and addresses in human text."""
    if not value:
        return ""
    return value if len(value) <= keep * 2 + 1 else f"{value[:keep]}…{value[-4:]}"


def is_p2pk(ergo_tree: str | None) -> bool:
    """A wallet address (pay-to-public-key): 0008cd + a 33-byte key."""
    return bool(ergo_tree) and ergo_tree.startswith("0008cd") and len(ergo_tree) == 72


def link(kind: str, ident: str | int) -> str:
    """Evidence link on the website: kind is tx, address, token, box or block."""
    return f"{SITE}/{kind}/{ident}"
