"""Recompute every number used in the December 2026 articles from the daily scans in this repo.

Each daily scan overwrites docs/data/latest.json and commits it, so the git history is the
database. This script replays it. No network, no third-party packages.

Usage:  python analysis/article_numbers.py [--until 2026-12-18]
"""
import argparse
import datetime as dt
import json
import os
import subprocess
import sys

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
DATA = "docs/data/latest.json"


def git(*args):
    return subprocess.run(["git", "-C", ROOT, *args], capture_output=True, encoding="utf-8", check=True).stdout


def load_scans(until):
    """One scan per UTC date (the last one), only scans that have both pool lists."""
    scans = {}
    for commit in git("log", "--reverse", "--format=%H", "--", DATA).split():
        d = json.loads(git("show", f"{commit}:{DATA}"))
        day = d["generated_at"][:10]
        if d.get("leaderboard") and day <= until:
            scans[day] = d
    return scans


def traded(scan):
    return [r for r in scan["pools"] if "traded" in r["lists"]]


def has(r, code):
    return any(f["code"] == code for f in r["flags"])


def listed_sides(r):
    return sum(1 for s in r["sides"] if s["coingecko_id"])


def age_hours(scan, r):
    t = dt.datetime.fromisoformat(scan["generated_at"])
    c = dt.datetime.fromisoformat(r["created"].replace("Z", "+00:00"))
    return (t - c).total_seconds() / 3600


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--until", default="2026-12-18")
    scans = load_scans(ap.parse_args().until)
    days = list(scans)
    rows = [r for s in scans.values() for r in traded(s)]
    mir = [r for r in rows if r["verdict"] == "mirage"]
    good = [r for r in rows if r["verdict"] == "backed"]
    thin = [r for r in rows if r["verdict"] == "thin"]
    print(f"scans: {len(scans)} ({days[0]} to {days[-1]})")
    print(f"most-traded list: {len(rows):,} pool checks, {len({r['pool'] for r in rows})} distinct pools")
    print(f"verdicts: {len(good):,} backed, {len(thin)} thin, {len(mir)} mirage")

    print("\nMirages that pass a minimum-liquidity filter")
    for lim in (25e3, 100e3, 1e6, 5e6, 10e6, 25e6, 50e6):
        p = [r for r in rows if r["reported_usd"] >= lim]
        m = [r for r in p if r["verdict"] == "mirage"]
        print(f"  >= ${lim:>12,.0f}: {len(m):>3} of {len(p):>5,} ({len(m) / len(p):5.1%})   distinct pools: {len({r['pool'] for r in m})} of {len({r['pool'] for r in p})}")

    print("\nBacked share")
    print(f"  mirages under 0.1% backed: {sum(r['backed_share'] < .001 for r in mir)} of {len(mir)}")
    print(f"  checks between 1% and 35%: {sum(.01 <= r['backed_share'] < .35 for r in rows)} of {len(rows):,}")
    print(f"  lowest backed share among 'backed': {min(r['backed_share'] for r in good):.0%}")

    print("\nSides listed on CoinGecko, by verdict")
    for n in (2, 1, 0):
        p = [r for r in rows if listed_sides(r) == n]
        print(f"  {n} listed: {sum(r['verdict'] == 'backed' for r in p)} backed, {sum(r['verdict'] == 'thin' for r in p)} thin, {sum(r['verdict'] == 'mirage' for r in p)} mirage")

    empty = [r for r in mir if has(r, "empty_vaults")]
    full = [r for r in mir if not has(r, "empty_vaults")]
    print("\nTwo kinds of mirage")
    print(f"  self-priced: {len(full)} checks, ${sum(r['reported_usd'] for r in full) / 1e9:,.1f}B reported")
    print(f"  empty vaults: {len(empty)} checks, ${sum(r['reported_usd'] for r in empty) / 1e6:,.0f}M reported, {sum(r['dex'] == 'pumpswap' for r in empty)} on PumpSwap")

    print("\nSignals: share of mirages / of backed pools that show them")
    for code in ("few_traders", "few_sellers", "impersonator", "copycat", "lookalike"):
        print(f"  {code}: {sum(has(r, code) for r in mir)} of {len(mir)} / {sum(has(r, code) for r in good)} of {len(good):,}")

    seen = {}
    for day, s in scans.items():
        for r in traded(s):
            if r["verdict"] == "mirage":
                seen.setdefault(r["pool"], []).append(day)
    first, last = ({p for p, d in seen.items() if day in d} for day in (days[0], days[-1]))
    ages = sorted(age_hours(s, r) for s in scans.values() for r in traded(s) if r["verdict"] == "mirage")
    print("\nTurnover of mirages")
    print(f"  distinct mirage pools: {len(seen)}; seen in one scan only: {sum(len(d) == 1 for d in seen.values())}")
    print(f"  on {days[0]}: {len(first)}; of those, still mirages in the list on {days[-1]}: {len(first & last)}")
    print(f"  median age when checked: {ages[len(ages) // 2]:.0f} hours")

    pools, mints = set(), set()
    for s in scans.values():
        for r in s["pools"]:
            for side in r["sides"]:
                if not side["coingecko_id"] and "MONERO" in (side["symbol"].upper(), side["name"].upper()):
                    pools.add(r["pool"])
                    mints.add(side["mint"])
    print(f"  unlisted 'MONERO' tokens: {len(pools)} pools, {len(mints)} different mints")

    s = scans[days[-1]]
    print(f"\nLast scan ({s['generated_at']})\n  {s['recap']}")
    top = max((r for r in traded(s) if r["verdict"] == "mirage"), key=lambda r: r["reported_usd"])
    print(f"  {top['name']} {top['pool']}: reports ${top['reported_usd']:,.0f}")
    for side in top["sides"]:
        print(f"    {side['symbol']}: {side['vault_amount']:,.2f} in the vault, pool price ${side['pool_price']:,.2f}, CoinGecko price {side['coingecko_price']}")
    print(f"    backed: ${top['backed_usd']:,.0f}; volume 24h ${top['volume_24h_usd']:,.0f}; traders {top['traders_24h']:,}")
    print(f"  API calls: {s['calls']}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
