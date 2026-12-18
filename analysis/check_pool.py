import json, sys
from urllib.request import Request, urlopen

ONCHAIN = "https://api.geckoterminal.com/api/v2"   # keyless; same format as /onchain
MARKET = "https://api.coingecko.com/api/v3"

def get(url):
    return json.load(urlopen(Request(url, headers={"User-Agent": "pool-check/1.0"})))

def check(pool):
    d = get(f"{ONCHAIN}/networks/solana/pools/{pool}"
            "?include_composition=true&include=base_token,quote_token")
    a, rel = d["data"]["attributes"], d["data"]["relationships"]
    tokens = {t["id"]: t["attributes"] for t in d["included"]}
    sides = []
    for side in ("base_token", "quote_token"):
        t = tokens[rel[side]["data"]["id"]]
        sides.append((t["coingecko_coin_id"], float(a[f"{side}_balance"] or 0)))
    ids = ",".join(c for c, _ in sides if c)
    prices = get(f"{MARKET}/simple/price?ids={ids}&vs_currencies=usd") if ids else {}
    # An unlisted token has no outside price, so it adds nothing.
    backed = sum(n * prices.get(c, {}).get("usd", 0) for c, n in sides)
    h1 = a["transactions"]["h1"]
    return a["name"], float(a["reserve_in_usd"] or 0), backed, h1["buys"] + h1["sells"]

name, reported, backed, trades = check(sys.argv[1])
share = backed / reported if reported else 0
print(f"{name}: reports ${reported:,.0f}, backed ${backed:,.0f} ({share:.2%})")
if not trades:
    print("No trades in the last hour. These numbers may be old: read the vaults.")
