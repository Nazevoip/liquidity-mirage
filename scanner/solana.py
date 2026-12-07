"""Read-only Solana RPC helpers: pool vault balances and mint authorities.

SOLANA_RPC_URL can point to any RPC provider; the default is the public mainnet endpoint.
"""
import base64
import json
import os
import time
import urllib.request

RPC = os.environ.get("SOLANA_RPC_URL", "").strip() or "https://api.mainnet-beta.solana.com"
GAP = float(os.environ.get("SOLANA_RPC_GAP", "0.15"))
TOKEN_PROGRAMS = {"TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA", "TokenzQdBNbLqP5VEhdkAS6EPFLC1PHnBqCXEpPxuEb"}
_last = [0.0]
calls = {"count": 0}

B58 = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"


def b58encode(b):
    n = int.from_bytes(b, "big")
    s = ""
    while n:
        n, r = divmod(n, 58)
        s = B58[r] + s
    return "1" * (len(b) - len(b.lstrip(b"\0"))) + s


def b58decode(s):
    n = 0
    for c in s:
        n = n * 58 + B58.index(c)
    b = n.to_bytes((n.bit_length() + 7) // 8, "big") if n else b""
    return b"\0" * (len(s) - len(s.lstrip("1"))) + b


def rpc(method, params):
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}).encode()
    for attempt in range(6):
        wait = GAP - (time.time() - _last[0])
        if wait > 0:
            time.sleep(wait)
        _last[0] = time.time()
        calls["count"] += 1
        try:
            req = urllib.request.Request(RPC, data=body, headers={"Content-Type": "application/json", "User-Agent": "solana-liquidity-mirage/1.0"})
            with urllib.request.urlopen(req, timeout=40) as r:
                out = json.load(r)
            if "error" in out:
                code = out["error"].get("code")
                if code in (-32005, 429, -32429):
                    time.sleep(4 * (attempt + 1))
                    continue
                raise RuntimeError(out["error"].get("message", "rpc error"))
            return out["result"]
        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 502, 503, 504):
                time.sleep(4 * (attempt + 1))
                continue
            raise
        except (urllib.error.URLError, TimeoutError):
            time.sleep(4 * (attempt + 1))
    raise RuntimeError("Solana RPC kept failing: " + method)


def _token_account(v):
    if not v or not isinstance(v.get("data"), dict):
        return None
    p = v["data"].get("parsed", {})
    if p.get("type") != "account":
        return None
    return p["info"]


def find_vaults(pool, mints):
    """Return {mint: {"account", "amount", "how"}} for the pool's token vaults.

    Two sources, and the largest balance per mint wins:
    1. Token accounts owned by the pool account itself (Raydium CLMM, Orca Whirlpool,
       Meteora DLMM, PumpSwap keep their vaults this way).
    2. Token accounts whose addresses are stored in the pool account (Raydium AMM v4,
       Meteora DAMM and others): read 32-byte keys near the stored mint addresses and keep
       the ones that are token accounts of those mints.
    Both are needed because anyone can send tokens to a pool address, which creates small
    stray accounts that are not the real vault.
    """
    found = {}

    def offer(m, account, amount, how):
        if m not in found or amount > found[m]["amount"]:
            found[m] = {"account": account, "amount": amount, "how": how}

    for m in mints:
        r = rpc("getTokenAccountsByOwner", [pool, {"mint": m}, {"encoding": "jsonParsed"}])
        for v in (r or {}).get("value", []):
            amt = v["account"]["data"]["parsed"]["info"]["tokenAmount"]
            offer(m, v["pubkey"], float(amt["uiAmountString"]), "owned by pool")

    acc = rpc("getAccountInfo", [pool, {"encoding": "base64"}])
    if not acc or not acc.get("value"):
        return found
    data = base64.b64decode(acc["value"]["data"][0])
    positions = []
    for m in mints:
        raw = b58decode(m)
        start = 0
        while True:
            p = data.find(raw, start)
            if p < 0:
                break
            positions.append(p)
            start = p + 1
    keys = []
    for p in positions:
        for d in range(-384, 385, 8):
            o = p + d
            if 0 <= o <= len(data) - 32:
                chunk = data[o:o + 32]
                if chunk.count(0) > 8:
                    continue
                k = b58encode(chunk)
                if k not in keys and k not in mints and k != pool:
                    keys.append(k)
    for i in range(0, len(keys), 100):
        r = rpc("getMultipleAccounts", [keys[i:i + 100], {"encoding": "jsonParsed"}])
        for k, v in zip(keys[i:i + 100], r["value"]):
            info = _token_account(v)
            if not info or info["mint"] not in mints:
                continue
            offer(info["mint"], k, float(info["tokenAmount"]["uiAmountString"]), "address stored in pool")
    return found


def mint_info(mints):
    """Mint authority, freeze authority and supply for each mint."""
    out = {}
    mints = list(dict.fromkeys(mints))
    for i in range(0, len(mints), 100):
        r = rpc("getMultipleAccounts", [mints[i:i + 100], {"encoding": "jsonParsed"}])
        for m, v in zip(mints[i:i + 100], r["value"]):
            if not v or not isinstance(v.get("data"), dict):
                continue
            p = v["data"].get("parsed", {})
            if p.get("type") != "mint":
                continue
            info = p["info"]
            out[m] = {
                "mint_authority": info.get("mintAuthority"),
                "freeze_authority": info.get("freezeAuthority"),
                "supply": float(info.get("supply", 0)) / (10 ** int(info.get("decimals", 0))),
                "program": v.get("owner"),
            }
    return out
