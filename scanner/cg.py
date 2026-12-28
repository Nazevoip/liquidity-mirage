"""Small CoinGecko API client.

Key modes (picked from environment variables, never hard-coded):
  COINGECKO_PRO_API_KEY  -> pro-api.coingecko.com (Analyst plan and above; enables Megafilter)
  COINGECKO_DEMO_API_KEY -> api.coingecko.com with a free Demo key
  (none)                 -> keyless public endpoints (low rate limit; for local testing only)
"""
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

_env = os.path.join(os.path.dirname(__file__), "..", ".env")
if os.path.exists(_env):
    with open(_env, encoding="utf-8") as _fh:
        for _line in _fh:
            _line = _line.strip()
            if _line and not _line.startswith("#") and "=" in _line:
                _k, _v = _line.split("=", 1)
                os.environ.setdefault(_k.strip(), _v.strip())

PRO_KEY = os.environ.get("COINGECKO_PRO_API_KEY", "").strip()
DEMO_KEY = os.environ.get("COINGECKO_DEMO_API_KEY", "").strip()

if os.environ.get("CG_MODE", "").strip() == "public":  # test the keyless path on purpose
    PRO_KEY = DEMO_KEY = ""

if PRO_KEY:
    MODE, BASE, HEADER, KEY, GAP = "pro", "https://pro-api.coingecko.com/api/v3", "x-cg-pro-api-key", PRO_KEY, 0.2
elif DEMO_KEY:
    MODE, BASE, HEADER, KEY, GAP = "demo", "https://api.coingecko.com/api/v3", "x-cg-demo-api-key", DEMO_KEY, 2.1
else:
    MODE, BASE, HEADER, KEY, GAP = "public", "https://api.coingecko.com/api/v3", None, None, 6.5

# Keyless onchain data comes from GeckoTerminal's public API, which is CoinGecko's own
# onchain API with the same response format as /onchain on the paid API.
ONCHAIN = BASE + "/onchain" if KEY else "https://api.geckoterminal.com/api/v2"

_last = [0.0]
calls = {"count": 0}


def _get(url):
    wait = GAP - (time.time() - _last[0])
    if wait > 0:
        time.sleep(wait)
    headers = {"Accept": "application/json", "User-Agent": "solana-liquidity-mirage/1.0"}
    if KEY:
        headers[HEADER] = KEY
    for attempt in range(6):
        try:
            _last[0] = time.time()
            calls["count"] += 1
            with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=40) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 502, 503, 504):
                time.sleep(8 * (attempt + 1))
                continue
            raise
        except (urllib.error.URLError, TimeoutError):
            time.sleep(5 * (attempt + 1))
    raise RuntimeError("CoinGecko request kept failing: " + url.split("?")[0])


def onchain(path, **params):
    q = ("?" + urllib.parse.urlencode(params)) if params else ""
    return _get(ONCHAIN + path + q)


def api(path, **params):
    q = ("?" + urllib.parse.urlencode(params)) if params else ""
    return _get(BASE + path + q)


def fall_back_if_refused():
    """If the paid key is refused (expired or downgraded), carry on with the Demo key or no key."""
    global MODE, BASE, HEADER, KEY, GAP, ONCHAIN
    if MODE != "pro":
        return
    try:
        onchain("/pools/megafilter", networks="solana", page=1)
        return
    except urllib.error.HTTPError as e:
        if e.code not in (400, 401, 402, 403):
            raise
        log("paid key refused with HTTP", e.code, "- using", "the Demo key" if DEMO_KEY else "keyless endpoints")
    BASE = "https://api.coingecko.com/api/v3"
    if DEMO_KEY:
        MODE, HEADER, KEY, GAP, ONCHAIN = "demo", "x-cg-demo-api-key", DEMO_KEY, 2.1, BASE + "/onchain"
    else:
        MODE, HEADER, KEY, GAP, ONCHAIN = "public", None, None, 6.5, "https://api.geckoterminal.com/api/v2"


def simple_price(ids):
    """CoinGecko aggregated USD price for coin ids (cross-market, not one pool)."""
    out = {}
    ids = sorted(set(i for i in ids if i))
    for i in range(0, len(ids), 100):
        d = api("/simple/price", ids=",".join(ids[i:i + 100]), vs_currencies="usd")
        for k, v in d.items():
            if isinstance(v, dict) and v.get("usd") is not None:
                out[k] = float(v["usd"])
    return out


def log(*a):
    print(*a, file=sys.stderr, flush=True)
