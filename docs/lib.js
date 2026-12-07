// Liquidity Mirage: browser version of the pool check (same rules as scanner/scan.py).
// Uses CoinGecko's keyless public endpoints and a public Solana RPC. Read-only.
const Mirage = (() => {
  const GT = "https://api.geckoterminal.com/api/v2"; // CoinGecko's public onchain API
  const CG = "https://api.coingecko.com/api/v3";
  // PublicNode answers browser requests for plain account reads (getAccountInfo, getMultipleAccounts).
  let RPC = "https://solana-rpc.publicnode.com";
  const B58 = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz";

  function b58decode(s) {
    let n = 0n;
    for (const c of s) {
      const i = B58.indexOf(c);
      if (i < 0) throw new Error("not a Solana address");
      n = n * 58n + BigInt(i);
    }
    const out = [];
    while (n > 0n) { out.unshift(Number(n & 255n)); n >>= 8n; }
    for (const c of s) { if (c === "1") out.unshift(0); else break; }
    return new Uint8Array(out);
  }
  function b58encode(bytes) {
    let n = 0n;
    for (const b of bytes) n = (n << 8n) + BigInt(b);
    let s = "";
    while (n > 0n) { s = B58[Number(n % 58n)] + s; n /= 58n; }
    for (const b of bytes) { if (b === 0) s = "1" + s; else break; }
    return s;
  }
  // Letters from other scripts that look like Latin capitals (same list as scanner/scan.py).
  const CONF = Object.fromEntries([
    ..."АAВBСCЕEНHІIЈJКKМMОOРPЅSТTХXУYҮYԀDԚQԜWаAсCеEоOрPѕSхXуYіIјJ",
  ].reduce((acc, c, i, arr) => (i % 2 ? acc : acc.concat([[c, arr[i + 1]]])), []).concat(
    [["Α","A"],["Β","B"],["Ε","E"],["Ζ","Z"],["Η","H"],["Ι","I"],["Κ","K"],["Μ","M"],["Ν","N"],["Ο","O"],["Ρ","P"],["Τ","T"],["Υ","Y"],["Χ","X"],["ο","O"],["ν","V"],
     ["Ս","U"],["Տ","S"],["Օ","O"],["Ո","N"],["Լ","L"],["Ց","G"],
     ["Ꭰ","D"],["Ꭱ","R"],["Ꭲ","T"],["Ꭺ","A"],["Ᏼ","B"],["Ꮯ","C"],["Ꭼ","E"],["Ꮐ","G"],["Ꮋ","H"],["Ꮖ","I"],["Ꭻ","J"],["Ꮶ","K"],["Ꮮ","L"],["Ꮇ","M"],["Ꮪ","S"],["Ꮩ","V"],["Ꮃ","W"],["Ꮓ","Z"],["Ꮲ","P"],
     ["Ⅰ","I"],["Ⅴ","V"],["Ⅹ","X"],["Ⅼ","L"],["Ⅽ","C"],["Ⅾ","D"],["Ⅿ","M"]]));
  const isAddress = (s) => /^[1-9A-HJ-NP-Za-km-z]{32,44}$/.test(s || "");

  async function getJSON(url) {
    const r = await fetch(url, { headers: { Accept: "application/json" } });
    if (r.status === 429) throw new Error("CoinGecko's free API is busy. Try again in a minute.");
    if (!r.ok) throw new Error("Request failed (" + r.status + ")");
    return r.json();
  }
  async function rpc(method, params) {
    const r = await fetch(RPC, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ jsonrpc: "2.0", id: 1, method, params }),
    });
    if (!r.ok) throw new Error("Solana RPC error (" + r.status + ")");
    const j = await r.json();
    if (j.error) throw new Error(j.error.message || "Solana RPC error");
    return j.result;
  }

  async function findVaults(pool, mints) {
    const found = {};
    const offer = (m, account, amount, how) => {
      if (!found[m] || amount > found[m].amount) found[m] = { account, amount, how };
    };
    // Indexed lookups are often refused to browsers; the vault addresses stored in the pool are enough.
    for (const m of mints) {
      try {
        const r = await rpc("getTokenAccountsByOwner", [pool, { mint: m }, { encoding: "jsonParsed" }]);
        for (const v of r.value || []) {
          offer(m, v.pubkey, parseFloat(v.account.data.parsed.info.tokenAmount.uiAmountString), "owned by pool");
        }
      } catch (e) { /* fall back to the stored addresses below */ }
    }
    const acc = await rpc("getAccountInfo", [pool, { encoding: "base64" }]);
    if (!acc || !acc.value) return found;
    const data = Uint8Array.from(atob(acc.value.data[0]), (c) => c.charCodeAt(0));
    const positions = [];
    for (const m of mints) {
      const raw = b58decode(m);
      outer: for (let i = 0; i <= data.length - 32; i++) {
        for (let j = 0; j < 32; j++) if (data[i + j] !== raw[j]) continue outer;
        positions.push(i);
      }
    }
    // Pubkeys sit 32 bytes apart in most pool layouts, so try those offsets first (fewer reads),
    // then every 8 bytes if a vault is still missing. PublicNode allows 10 accounts per call.
    const tried = new Set();
    const pass = async (step, span) => {
      const keys = [];
      for (const p of positions) {
        for (let d = -span; d <= span; d += step) {
          const o = p + d;
          if (o < 0 || o > data.length - 32) continue;
          const chunk = data.slice(o, o + 32);
          if (chunk.filter((x) => x === 0).length > 8) continue;
          const k = b58encode(chunk);
          if (!tried.has(k) && !mints.includes(k) && k !== pool) { tried.add(k); keys.push(k); }
        }
      }
      for (let i = 0; i < keys.length; i += 10) {
        const part = keys.slice(i, i + 10);
        const r = await rpc("getMultipleAccounts", [part, { encoding: "jsonParsed" }]);
        r.value.forEach((v, idx) => {
          const p = v && v.data && v.data.parsed;
          if (!p || p.type !== "account" || !mints.includes(p.info.mint)) return;
          offer(p.info.mint, part[idx], parseFloat(p.info.tokenAmount.uiAmountString), "address stored in pool");
        });
      }
    };
    await pass(32, 256);
    if (mints.some((m) => !found[m])) await pass(8, 384);
    return found;
  }

  async function checkPool(address, onStep = () => {}) {
    if (!isAddress(address)) throw new Error("Paste a Solana pool address (base58, 32 to 44 characters).");
    onStep("Reading the pool from CoinGecko");
    const pool = await getJSON(`${GT}/networks/solana/pools/${address}`);
    const a = pool.data.attributes;
    const rel = pool.data.relationships;
    const mints = [rel.base_token.data.id.split("_")[1], rel.quote_token.data.id.split("_")[1]];
    const toks = await getJSON(`${GT}/networks/solana/tokens/multi/${mints.join(",")}`);
    const tokens = {};
    for (const t of toks.data) tokens[t.attributes.address] = t.attributes;
    const ids = mints.map((m) => tokens[m] && tokens[m].coingecko_coin_id).filter(Boolean);
    let prices = {};
    if (ids.length) {
      onStep("Getting CoinGecko market prices");
      const pr = await getJSON(`${CG}/simple/price?ids=${ids.join(",")}&vs_currencies=usd`);
      for (const k in pr) prices[k] = pr[k].usd;
    }
    onStep("Reading the pool's vaults on Solana");
    const vaults = await findVaults(address, mints);
    const mintAcc = await rpc("getMultipleAccounts", [mints, { encoding: "jsonParsed" }]);
    const minfo = {};
    mintAcc.value.forEach((v, i) => {
      const p = v && v.data && v.data.parsed;
      if (p && p.type === "mint") minfo[mints[i]] = { mint_authority: p.info.mintAuthority, freeze_authority: p.info.freezeAuthority };
    });
    return analyse(pool.data, tokens, prices, vaults, minfo);
  }

  function analyse(p, tokens, prices, vaults, minfo) {
    const a = p.attributes;
    const rel = p.relationships;
    const reported = parseFloat(a.reserve_in_usd) || 0;
    const sides = [["base_token", "base_token_price_usd"], ["quote_token", "quote_token_price_usd"]].map(([k, pk]) => {
      const m = rel[k].data.id.split("_")[1];
      const t = tokens[m] || {};
      const cid = t.coingecko_coin_id || null;
      const v = vaults[m];
      const cgPrice = cid && prices[cid] != null ? prices[cid] : null;
      const poolPrice = parseFloat(a[pk]) || 0;
      return {
        mint: m, symbol: t.symbol || "?", name: t.name || "", coingecko_id: cid,
        coingecko_price: cgPrice, pool_price: poolPrice,
        vault_amount: v ? v.amount : null, vault_account: v ? v.account : null, vault_found: v ? v.how : null,
        value_at_coingecko_price: v && cgPrice != null ? v.amount * cgPrice : null,
        value_at_pool_price: v ? v.amount * poolPrice : null,
        mint_authority: (minfo[m] || {}).mint_authority || null,
        freeze_authority: (minfo[m] || {}).freeze_authority || null,
      };
    });
    const flags = [];
    for (const s of sides) {
      const sym = (s.symbol || "").normalize("NFKC");
      const hasConf = [...sym].some((c) => CONF[c]);
      const skel = [...sym].map((c) => CONF[c] || c).join("").toUpperCase();
      if (hasConf && /^[\x00-\x7F]*$/.test(skel)) flags.push({ code: "lookalike", text: `Ticker '${s.symbol}' uses look-alike letters from other alphabets; it reads as '${skel}'.` });
      if (s.coingecko_price && s.pool_price) {
        const dev = s.pool_price / s.coingecko_price - 1;
        if (Math.abs(dev) > 0.2) flags.push({ code: "price_gap", text: `This pool prices ${s.symbol} ${(dev * 100).toFixed(0)}% away from CoinGecko's market price.` });
      }
      if (!s.coingecko_id && s.mint_authority) flags.push({ code: "mint_authority", text: `${s.symbol}: the mint authority is still active, so more tokens can be created.` });
      if (!s.coingecko_id && s.freeze_authority) flags.push({ code: "freeze_authority", text: `${s.symbol}: a freeze authority is set, so holders' tokens can be frozen.` });
    }
    const tx = (a.transactions && a.transactions.h24) || {};
    const traders = tx.unique_traders != null ? tx.unique_traders : (tx.buyers || 0) + (tx.sellers || 0);
    const vol = parseFloat((a.volume_usd || {}).h24) || 0;
    if (vol > 50000 && traders < 20) flags.push({ code: "few_traders", text: `$${Math.round(vol).toLocaleString("en-US")} of 24h volume came from only ${traders} wallets.` });
    const buyers = tx.buyers || 0, sellers = tx.sellers || 0;
    if (buyers >= 200 && sellers <= buyers * 0.05) flags.push({ code: "few_sellers", text: `In 24h, ${buyers.toLocaleString("en-US")} wallets bought and only ${sellers.toLocaleString("en-US")} sold.` });
    const foundAll = sides.every((s) => s.vault_amount != null);
    const backed = sides.reduce((t, s) => t + (s.value_at_coingecko_price || 0), 0);
    const atPool = sides.reduce((t, s) => t + (s.value_at_pool_price || 0), 0);
    if (foundAll && reported > 50000 && atPool < reported * 0.01) flags.push({ code: "empty_vaults", text: `The vaults hold $${Math.round(atPool).toLocaleString("en-US")} even at this pool's own prices: the reported number is out of date or the liquidity was withdrawn.` });
    const share = reported > 0 ? backed / reported : null;
    let verdict = "unchecked";
    if (foundAll) verdict = share >= 0.35 ? "backed" : share >= 0.05 ? "thin" : "mirage";
    return {
      pool: a.address, name: a.name, dex: rel.dex && rel.dex.data && rel.dex.data.id, created: a.pool_created_at,
      reported_usd: reported, backed_usd: foundAll ? backed : null, backed_share: foundAll ? share : null,
      verdict, volume_24h_usd: vol, traders_24h: traders, fdv_usd: parseFloat(a.fdv_usd) || 0, sides, flags,
    };
  }

  return { checkPool, isAddress, setRpc: (u) => { RPC = u; } };
})();
