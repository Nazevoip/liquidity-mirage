"""Solana Liquidity Mirage: daily scan.

For the Solana pools that report the most liquidity on CoinGecko, read the pool's token
vaults on Solana and value only the assets that have an independent CoinGecko price.
A pool whose reported liquidity is mostly priced by itself is a "mirage".

Usage:  python scanner/scan.py [--out docs/data]
"""
import argparse
import datetime as dt
import json
import os
import sys
import unicodedata

sys.path.insert(0, os.path.dirname(__file__))
import cg  # noqa: E402
import solana  # noqa: E402

MIN_RESERVE = float(os.environ.get("MIN_RESERVE_USD", "25000"))
MAX_ONCHAIN = int(os.environ.get("MAX_ONCHAIN_POOLS", "300"))  # cap for the most-traded list
LEADER_PAGES = int(os.environ.get("LEADER_PAGES", "5"))     # 5 x 20 = top 100 by reported liquidity
ACTIVE_PAGES = int(os.environ.get("ACTIVE_PAGES", "10"))    # 10 x 20 = top 200 by 24h volume
COUNT_PAGES = int(os.environ.get("COUNT_PAGES", "250"))     # up to 5,000 pools when counting

# Letters from other scripts that look like Latin capitals (subset of Unicode confusables).
CONFUSABLE = {
    "А": "A", "В": "B", "С": "C", "Е": "E", "Н": "H", "І": "I", "Ј": "J", "К": "K", "М": "M", "О": "O",
    "Р": "P", "Ѕ": "S", "Т": "T", "Х": "X", "У": "Y", "Ү": "Y", "Ԁ": "D", "Ԛ": "Q", "Ԝ": "W",
    "а": "A", "с": "C", "е": "E", "о": "O", "р": "P", "ѕ": "S", "х": "X", "у": "Y", "і": "I", "ј": "J",
    "Α": "A", "Β": "B", "Ε": "E", "Ζ": "Z", "Η": "H", "Ι": "I", "Κ": "K", "Μ": "M", "Ν": "N", "Ο": "O",
    "Ρ": "P", "Τ": "T", "Υ": "Y", "Χ": "X", "ο": "O", "ν": "V",
    "Ս": "U", "Տ": "S", "Օ": "O", "Ո": "N", "Լ": "L", "Ց": "G",
    "Ꭰ": "D", "Ꭱ": "R", "Ꭲ": "T", "Ꭺ": "A", "Ᏼ": "B", "Ꮯ": "C", "Ꭼ": "E", "Ꮐ": "G", "Ꮋ": "H",
    "Ꮖ": "I", "Ꭻ": "J", "Ꮶ": "K", "Ꮮ": "L", "Ꮇ": "M", "Ꮪ": "S", "Ꮩ": "V", "Ꮃ": "W", "Ꮓ": "Z", "Ꮲ": "P",
    "Ⅰ": "I", "Ⅴ": "V", "Ⅹ": "X", "Ⅼ": "L", "Ⅽ": "C", "Ⅾ": "D", "Ⅿ": "M",
}


def skeleton(sym):
    s = unicodedata.normalize("NFKC", sym or "")
    return "".join(CONFUSABLE.get(c, c) for c in s).upper()


def is_lookalike(sym):
    s = unicodedata.normalize("NFKC", sym or "")
    return any(c in CONFUSABLE for c in s) and skeleton(s).isascii()


def f(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return 0.0


def mint_of(rel):
    return rel["data"]["id"].split("_", 1)[1]


def collect_pools(saved=None):
    """Two lists of pools.

    leaderboard: the Solana pools with the most reported liquidity (Megafilter, Analyst plan).
        Without that plan, the same pools as in the last full ranking (`saved`), read again today.
    active: the pools people actually see and trade: most volume, most transactions, trending.
    """
    pools, leader, active = {}, [], []

    def add(d, bucket):
        for p in d.get("data", []):
            a = p["attributes"]["address"]
            pools[a] = p
            if a not in bucket:
                bucket.append(a)

    if cg.MODE == "pro":
        for page in range(1, LEADER_PAGES + 1):
            add(cg.onchain("/pools/megafilter", networks="solana", sort="reserve_in_usd_desc", page=page), leader)
        for page in range(1, ACTIVE_PAGES + 1):
            add(cg.onchain("/pools/megafilter", networks="solana", sort="h24_volume_usd_desc", page=page), active)
    elif saved:
        for i in range(0, len(saved), 30):
            add(cg.onchain("/networks/solana/pools/multi/" + ",".join(saved[i:i + 30])), leader)
        leader.sort(key=lambda a: f(pools[a]["attributes"].get("reserve_in_usd")), reverse=True)
    for page in range(1, 4):
        add(cg.onchain("/networks/solana/trending_pools", page=page), active)
    for page in range(1, 11 if cg.MODE != "pro" else 4):
        add(cg.onchain("/networks/solana/pools", page=page, sort="h24_volume_usd_desc"), active)
    for page in range(1, 3):
        add(cg.onchain("/networks/solana/pools", page=page, sort="h24_tx_count_desc"), active)
    return pools, leader, active


def count_above(reserve_usd, max_pages):
    """How many Solana pools report at least this much liquidity, and their reported total."""
    n, total, page, complete = 0, 0.0, 1, False
    while page <= max_pages:
        d = cg.onchain("/pools/megafilter", networks="solana", sort="reserve_in_usd_desc",
                       reserve_in_usd_min=int(reserve_usd), page=page)
        rows = d.get("data", [])
        n += len(rows)
        total += sum(f(p["attributes"].get("reserve_in_usd")) for p in rows)
        if len(rows) < 20:
            complete = True
            break
        page += 1
    return {"threshold_usd": reserve_usd, "pools": n, "reported_usd": total, "complete": complete}


def collect_tokens(mints):
    tokens = {}
    mints = list(mints)
    for i in range(0, len(mints), 30):
        d = cg.onchain("/networks/solana/tokens/multi/" + ",".join(mints[i:i + 30]))
        for t in d.get("data", []):
            tokens[t["attributes"]["address"]] = t["attributes"]
    return tokens


def listed_symbols():
    """Symbol -> list of (coin id, name, solana mint) for coins listed on CoinGecko."""
    out = {}
    try:
        for c in cg.api("/coins/list", include_platform="true"):
            mint = (c.get("platforms") or {}).get("solana")
            if mint:
                out.setdefault((c.get("symbol") or "").upper(), []).append((c["id"], c.get("name"), mint))
    except Exception as e:  # the scan still works without copycat checks
        cg.log("coins/list failed:", e)
    return out


def top_coins():
    """The 250 largest coins on CoinGecko: symbol/name -> (id, name, symbol, price)."""
    out = {}
    try:
        for c in cg.api("/coins/markets", vs_currency="usd", order="market_cap_desc", per_page=250, page=1):
            item = (c["id"], c.get("name"), (c.get("symbol") or "").upper(), c.get("current_price"))
            for key in {(c.get("symbol") or "").upper(), (c.get("name") or "").upper()}:
                if key:
                    out.setdefault(key, item)
    except Exception as e:
        cg.log("coins/markets failed:", e)
    return out


def analyse(p, tokens, prices, vaults, mints, symbols, tops=None):
    a = p["attributes"]
    rel = p["relationships"]
    reported = f(a.get("reserve_in_usd"))
    sides = []
    for key, price_key in (("base_token", "base_token_price_usd"), ("quote_token", "quote_token_price_usd")):
        m = mint_of(rel[key])
        t = tokens.get(m, {})
        cid = t.get("coingecko_coin_id")
        v = vaults.get(m)
        cg_price = prices.get(cid) if cid else None
        pool_price = f(a.get(price_key))
        side = {
            "mint": m,
            "symbol": t.get("symbol") or "?",
            "name": t.get("name") or "",
            "coingecko_id": cid,
            "coingecko_price": cg_price,
            "pool_price": pool_price,
            "vault_amount": v["amount"] if v else None,
            "vault_account": v["account"] if v else None,
            "vault_found": v["how"] if v else None,
            "value_at_coingecko_price": (v["amount"] * cg_price) if (v and cg_price is not None) else None,
            "value_at_pool_price": (v["amount"] * pool_price) if v else None,
            "mint_authority": (mints.get(m) or {}).get("mint_authority"),
            "freeze_authority": (mints.get(m) or {}).get("freeze_authority"),
        }
        sides.append(side)

    flags = []
    for s in sides:
        sym = s["symbol"]
        if is_lookalike(sym):
            flags.append({"code": "lookalike", "text": f"Ticker '{sym}' uses look-alike letters from other alphabets; it reads as '{skeleton(sym)}'."})
        elif not s["coingecko_id"] and tops and (tops.get((sym or "").upper()) or tops.get((s["name"] or "").upper())):
            top = tops.get((sym or "").upper()) or tops.get((s["name"] or "").upper())
            near = top[3] and s["pool_price"] and abs(s["pool_price"] / top[3] - 1) < 0.25
            flags.append({"code": "impersonator", "text": f"'{sym}' ({s['name']}) uses the name or ticker of {top[1]} ({top[2]}), a top-250 coin, but this mint is not listed on CoinGecko" + (f", and this pool prices it like the real coin (${s['pool_price']:,.2f} vs ${top[3]:,.2f})." if near else ".")})
        elif not s["coingecko_id"]:
            twins = [x for x in symbols.get((sym or "").upper(), []) if x[2] != s["mint"]]
            if twins:
                flags.append({"code": "copycat", "text": f"Ticker '{sym}' is also used by {twins[0][1]}, which CoinGecko lists under a different mint."})
        if s["coingecko_price"] and s["pool_price"]:
            dev = s["pool_price"] / s["coingecko_price"] - 1
            if abs(dev) > 0.2:
                flags.append({"code": "price_gap", "text": f"This pool prices {sym} {dev:+.0%} away from CoinGecko's market price."})
        if not s["coingecko_id"] and s["mint_authority"]:
            flags.append({"code": "mint_authority", "text": f"{sym}: the mint authority is still active, so more tokens can be created."})
        if not s["coingecko_id"] and s["freeze_authority"]:
            flags.append({"code": "freeze_authority", "text": f"{sym}: a freeze authority is set, so holders' tokens can be frozen."})

    tx = (a.get("transactions") or {}).get("h24") or {}
    traders = tx.get("unique_traders")
    if traders is None:
        traders = (tx.get("buyers") or 0) + (tx.get("sellers") or 0)
    vol = f((a.get("volume_usd") or {}).get("h24"))
    if vol > 50000 and traders < 20:
        flags.append({"code": "few_traders", "text": f"${vol:,.0f} of 24h volume came from only {traders} wallets."})
    buyers, sellers = tx.get("buyers") or 0, tx.get("sellers") or 0
    if buyers >= 200 and sellers <= buyers * 0.05:
        flags.append({"code": "few_sellers", "text": f"In 24h, {buyers:,} wallets bought and only {sellers:,} sold."})

    found_all = all(s["vault_amount"] is not None for s in sides)
    verified = sum(s["value_at_coingecko_price"] or 0 for s in sides)
    at_pool_price = sum(s["value_at_pool_price"] or 0 for s in sides)
    if found_all and reported > 50000 and at_pool_price < reported * 0.01:
        flags.append({"code": "empty_vaults", "text": f"The vaults hold ${at_pool_price:,.0f} even at this pool's own prices: the reported number is out of date or the liquidity was withdrawn."})
    share = verified / reported if reported > 0 else None
    if not found_all:
        verdict = "unchecked"
    elif share is not None and share >= 0.35:
        verdict = "backed"
    elif share is not None and share >= 0.05:
        verdict = "thin"
    else:
        verdict = "mirage"
    return {
        "pool": a["address"],
        "name": a.get("name"),
        "dex": rel.get("dex", {}).get("data", {}).get("id"),
        "created": a.get("pool_created_at"),
        "reported_usd": reported,
        "backed_usd": verified if found_all else None,
        "backed_share": share if found_all else None,
        "verdict": verdict,
        "volume_24h_usd": vol,
        "traders_24h": traders,
        "fdv_usd": f(a.get("fdv_usd")),
        "sides": sides,
        "flags": flags,
    }


def summarize(rows):
    checked = [r for r in rows if r["verdict"] != "unchecked"]
    rep = sum(r["reported_usd"] for r in checked)
    t = {
        "pools_checked": len(checked),
        "pools_unchecked": len(rows) - len(checked),
        "reported_usd": rep,
        "backed_usd": sum(r["backed_usd"] or 0 for r in checked),
        "mirage_usd": sum(r["reported_usd"] for r in checked if r["verdict"] == "mirage"),
        "thin_usd": sum(r["reported_usd"] for r in checked if r["verdict"] == "thin"),
        "pools_mirage": sum(1 for r in checked if r["verdict"] == "mirage"),
        "pools_thin": sum(1 for r in checked if r["verdict"] == "thin"),
    }
    t["mirage_share"] = t["mirage_usd"] / rep if rep else 0
    return t


def money(v):
    for unit, div in (("trillion", 1e12), ("billion", 1e9), ("million", 1e6)):
        if abs(v) >= div:
            return f"${v / div:,.1f} {unit}"
    return f"${v:,.0f}"


def recap(day, active_rows, totals, leader, above, biggest, as_of=None):
    lines = [day + ":"]
    if leader and leader["pools_checked"]:
        which = f" on {as_of}" if as_of and as_of != day else ""
        lines.append(
            f"the {leader['pools_checked']} Solana pools with the most reported liquidity{which} claim {money(leader['reported_usd'])}; "
            f"their vaults hold {money(leader['backed_usd'])} in assets with an independent CoinGecko price, and {leader['pools_mirage']} of them are mirages (under 5% backed)."
        )
    if above and biggest:
        more = "" if above["complete"] else "at least "
        lines.append(
            f"{more}{above['pools']:,} pools report more liquidity than the largest backed pool we found ({biggest['name']} on {biggest['dex']}, {money(biggest['reported_usd'])})."
        )
    lines.append(
        f"Among the {totals['pools_checked']} most-traded pools, {money(totals['mirage_usd'])} of {money(totals['reported_usd'])} reported ({totals['mirage_share']:.0%}) sits in {totals['pools_mirage']} mirage pools."
    )
    mir = [r for r in active_rows if r["verdict"] == "mirage"]
    if mir:
        top = max(mir, key=lambda r: r["reported_usd"])
        lines.append(f"Largest of those: {top['name']} on {top['dex']} reports {money(top['reported_usd'])}; its vaults hold {money(top['backed_usd'] or 0)} of independently priced assets.")
    return " ".join(lines)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=os.path.join(os.path.dirname(__file__), "..", "docs", "data"))
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)
    now = dt.datetime.now(dt.timezone.utc)

    day = now.strftime("%Y-%m-%d")

    cg.fall_back_if_refused()
    cg.log("mode:", cg.MODE)
    list_path = os.path.join(args.out, "leaderboard.json")
    saved = {}
    if cg.MODE != "pro" and os.path.exists(list_path):
        with open(list_path, encoding="utf-8") as fh:
            saved = json.load(fh)
    pools, leader_ids, active_ids = collect_pools(saved.get("pools"))
    as_of = (day if cg.MODE == "pro" else saved.get("as_of")) if leader_ids else None
    if cg.MODE == "pro" and leader_ids:
        with open(list_path, "w", encoding="utf-8") as fh:
            json.dump({"as_of": day, "pools": leader_ids}, fh, indent=1)
    cg.log("pools:", len(pools), "leaderboard:", len(leader_ids), "active:", len(active_ids))
    mints = set()
    for p in pools.values():
        mints.add(mint_of(p["relationships"]["base_token"]))
        mints.add(mint_of(p["relationships"]["quote_token"]))
    tokens = collect_tokens(mints)
    prices = cg.simple_price(t.get("coingecko_coin_id") for t in tokens.values())
    symbols = listed_symbols()
    tops = top_coins()
    cg.log("tokens:", len(tokens), "priced:", len(prices))

    active_ids = [a for a in active_ids if f(pools[a]["attributes"].get("reserve_in_usd")) >= MIN_RESERVE]
    active_ids = sorted(active_ids, key=lambda a: f(pools[a]["attributes"].get("reserve_in_usd")), reverse=True)[:MAX_ONCHAIN]
    to_check = list(dict.fromkeys(leader_ids + active_ids))
    pool_mints = set()
    for a in to_check:
        pool_mints.add(mint_of(pools[a]["relationships"]["base_token"]))
        pool_mints.add(mint_of(pools[a]["relationships"]["quote_token"]))
    minfo = solana.mint_info(pool_mints)

    rows = []
    for i, a in enumerate(to_check):
        p = pools[a]
        pm = [mint_of(p["relationships"]["base_token"]), mint_of(p["relationships"]["quote_token"])]
        try:
            vaults = solana.find_vaults(a, pm)
        except Exception as e:
            cg.log("vault read failed", a, e)
            vaults = {}
        r = analyse(p, tokens, prices, vaults, minfo, symbols, tops)
        r["lists"] = [name for name, ids in (("biggest", leader_ids), ("traded", active_ids)) if a in ids]
        if a in leader_ids:
            r["reported_rank"] = leader_ids.index(a) + 1
        rows.append(r)
        if i % 25 == 0:
            cg.log(f"checked {i + 1}/{len(to_check)}")
    rows.sort(key=lambda r: r["reported_usd"], reverse=True)

    active_rows = [r for r in rows if "traded" in r["lists"]]
    leader_rows = [r for r in rows if "biggest" in r["lists"]]
    totals = summarize(active_rows)
    leader = summarize(leader_rows) if leader_rows else None
    backed = [r for r in rows if r["verdict"] == "backed"]
    biggest = max(backed, key=lambda r: r["reported_usd"]) if backed else None
    above = None
    if cg.MODE == "pro" and biggest:
        above = count_above(biggest["reported_usd"], COUNT_PAGES)
        above["pool"] = biggest["pool"]
        above["name"] = biggest["name"]
        above["dex"] = biggest["dex"]
    out = {
        "generated_at": now.isoformat(timespec="seconds"),
        "data_mode": cg.MODE,
        "min_reserve_usd": MIN_RESERVE,
        "totals": totals,
        "leaderboard": leader,
        "leaderboard_as_of": as_of,
        "above_biggest_backed": above,
        "recap": recap(day, active_rows, totals, leader, above, biggest, as_of),
        "pools": rows,
        "calls": {"coingecko": cg.calls["count"], "solana_rpc": solana.calls["count"]},
    }
    with open(os.path.join(args.out, "latest.json"), "w", encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False, separators=(",", ":"))

    hist_path = os.path.join(args.out, "history.json")
    hist = []
    if os.path.exists(hist_path):
        with open(hist_path, encoding="utf-8") as fh:
            hist = json.load(fh)
    hist = [h for h in hist if h["date"] != day]
    entry = {"date": day, **{k: totals[k] for k in ("pools_checked", "reported_usd", "backed_usd", "mirage_usd", "thin_usd", "pools_mirage", "pools_thin", "mirage_share")}}
    if leader:
        entry["leaderboard"] = {k: leader[k] for k in ("pools_checked", "reported_usd", "backed_usd", "pools_mirage")}
        entry["leaderboard"]["as_of"] = as_of
    if above:
        entry["pools_above_biggest_backed"] = above["pools"]
    hist.append(entry)
    hist.sort(key=lambda h: h["date"])
    with open(hist_path, "w", encoding="utf-8") as fh:
        json.dump(hist, fh, ensure_ascii=False, indent=1)
    cg.log(out["recap"])
    cg.log("calls:", out["calls"])


if __name__ == "__main__":
    main()
