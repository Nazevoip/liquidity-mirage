"""Compare two ways to get a pool's balances, for the most-traded pools of the last scan:
the API (include_composition=true) and the token vaults on Solana. Read-only, no key needed.

Usage:  python analysis/compare_api_vs_chain.py out.json [number of pools]
"""
import json
import os
import sys
import time

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, os.path.join(ROOT, "scanner"))
import cg  # noqa: E402
import solana  # noqa: E402


def num(x):
    return float(x or 0)


def verdict(backed, reported):
    if reported < 1:
        return "reports nothing"
    s = backed / reported
    return "backed" if s >= 0.35 else "thin" if s >= 0.05 else "mirage"


def main(out_path, limit):
    with open(os.path.join(ROOT, "docs", "data", "latest.json"), encoding="utf-8") as fh:
        scan = json.load(fh)
    pools = [r for r in scan["pools"] if "traded" in r["lists"]][:limit]
    ids = {s["mint"]: s["coingecko_id"] for r in pools for s in r["sides"]}
    prices = cg.simple_price(ids.values())
    rows = []
    for i in range(0, len(pools), 10):
        batch = {r["pool"]: r for r in pools[i:i + 10]}
        d = cg.onchain("/networks/solana/pools/multi/" + ",".join(batch), include_composition="true")
        for p in d["data"]:
            a, rel = p["attributes"], p["relationships"]
            mints = [rel[k]["data"]["id"].split("_", 1)[1] for k in ("base_token", "quote_token")]
            vaults = solana.find_vaults(a["address"], mints)
            api = [num(a["base_token_balance"]), num(a["quote_token_balance"])]
            chain = [vaults[m]["amount"] if m in vaults else 0.0 for m in mints]
            price = [prices.get(ids.get(m)) or 0.0 for m in mints]
            reported = num(a["reserve_in_usd"])
            h1 = a["transactions"]["h1"]
            rows.append({
                "pool": a["address"], "name": a["name"], "reported_usd": reported,
                "trades_1h": h1["buys"] + h1["sells"],
                "api_balances": api, "vault_balances": chain,
                "verdict_api": verdict(sum(x * y for x, y in zip(api, price)), reported),
                "verdict_chain": verdict(sum(x * y for x, y in zip(chain, price)), reported),
            })
        print(f"{len(rows)}/{len(pools)}", file=sys.stderr, flush=True)
    with open(out_path, "w", encoding="utf-8") as fh:
        json.dump({"checked_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "scan": scan["generated_at"], "pools": rows}, fh, ensure_ascii=False, indent=1)
    live = [r for r in rows if r["reported_usd"] >= 1]
    print(f"{len(rows)} pools, {len(live)} still report $1 or more")
    print("same verdict:", sum(r["verdict_api"] == r["verdict_chain"] for r in live))
    for r in live:
        if r["verdict_api"] != r["verdict_chain"]:
            print(f"  {r['name']} {r['pool']}: API {r['verdict_api']}, Solana {r['verdict_chain']}, trades in the last hour {r['trades_1h']}")
    quiet = [r for r in live if not r["trades_1h"]]
    print("no trades in the last hour:", len(quiet), "| of those, mirages on Solana:", sum(r["verdict_chain"] == "mirage" for r in quiet))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main(sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 1000)
