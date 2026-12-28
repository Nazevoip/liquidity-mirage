(() => {
  const $ = (s) => document.querySelector(s);
  const esc = (s) => String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const money = (v, digits = 1) => {
    if (v == null || isNaN(v)) return "–";
    const a = Math.abs(v);
    if (a >= 1e9) return "$" + (v / 1e9).toFixed(digits) + "B";
    if (a >= 1e6) return "$" + (v / 1e6).toFixed(digits) + "M";
    if (a >= 1e3) return "$" + (v / 1e3).toFixed(digits) + "K";
    return "$" + v.toFixed(v < 10 ? 2 : 0);
  };
  const full = (v) => (v == null ? "–" : "$" + Math.round(v).toLocaleString("en-US"));
  const pct = (v) => (v == null ? "–" : v < 0.001 && v > 0 ? "<0.1%" : (v * 100).toFixed(v < 0.1 ? 1 : 0) + "%");
  const amount = (v) => (v == null ? "not found" : v.toLocaleString("en-US", { maximumFractionDigits: v < 1 ? 6 : 2 }));
  const price = (v) => (v == null ? "–" : v === 0 ? "$0" : "$" + (v < 0.01 ? v.toPrecision(3) : v.toLocaleString("en-US", { maximumFractionDigits: v < 1 ? 4 : 2 })));
  const VERDICT = { mirage: "Mirage", thin: "Mostly self-priced", backed: "Backed", unchecked: "Unchecked" };
  const SIG = { lookalike: "Look-alike ticker", copycat: "Copycat ticker", price_gap: "Price gap", few_traders: "Few traders", mint_authority: "Mint authority", freeze_authority: "Freeze authority", few_sellers: "Few sellers", empty_vaults: "Empty vaults", impersonator: "Borrowed identity" };
  const COLOR = { mirage: "var(--crit)", thin: "var(--warn)", backed: "var(--good)", unchecked: "var(--gray)" };
  const tip = $("#tip");
  const showTip = (e, html) => { tip.innerHTML = html; tip.hidden = false; moveTip(e); };
  const moveTip = (e) => { const x = Math.min(e.clientX + 14, innerWidth - 280); tip.style.left = x + "px"; tip.style.top = e.clientY + 14 + "px"; };
  const hideTip = () => { tip.hidden = true; };

  let data = null;
  let filter = "all";
  let which = "traded";
  let limit = 40;
  const open = new Set();

  Promise.all([
    fetch("data/latest.json", { cache: "no-store" }).then((r) => r.json()),
    fetch("data/history.json", { cache: "no-store" }).then((r) => r.json()).catch(() => []),
  ]).then(([latest, history]) => {
    data = latest;
    renderHero(latest);
    renderKpis(latest.totals);
    renderHistory(history);
    renderRows();
  }).catch(() => {
    $("#big").textContent = "Could not load today's data.";
  });

  // Set only when the "biggest" list is an earlier ranking whose pools were read again today.
  function listDate(d) {
    const day = d && d.leaderboard_as_of;
    if (!day || day === d.generated_at.slice(0, 10)) return "";
    return new Date(day + "T00:00:00Z").toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric", timeZone: "UTC" });
  }

  function renderHero(d) {
    const t = d.totals;
    const when = new Date(d.generated_at);
    $("#updated").textContent = "updated " + when.toLocaleString("en-US", { month: "short", day: "numeric", year: "numeric", hour: "2-digit", minute: "2-digit", hour12: false, timeZone: "UTC" }) + " UTC";
    const L = d.leaderboard, A = d.above_biggest_backed, asOf = listDate(d);
    if (L && L.pools_checked) {
      $("#big").innerHTML = `The ${L.pools_checked} Solana pools with the most reported liquidity${asOf ? " on " + asOf : ""} claim <span class="n crit">${money(L.reported_usd)}</span>. Their vaults hold <span class="n">${money(L.backed_usd)}</span> in assets with a market price.` +
        (A ? `<span class="big2">${A.complete ? "" : "At least "}<span class="n">${A.pools.toLocaleString("en-US")}</span> pools report more liquidity than the largest backed pool we found (${esc(A.name)}, ${money(A.threshold_usd)}).</span>` : "");
    } else {
      $("#big").innerHTML = `Of <span class="n">${money(t.reported_usd)}</span> reported in the ${t.pools_checked} pools we checked, <span class="n crit">${money(t.mirage_usd)}</span> (${pct(t.mirage_share)}) sits in pools that are less than 5% backed.`;
    }
    $("#recap").textContent = d.recap;
    $("#copyRecap").onclick = async () => {
      const text = d.recap + "\n\nOnchain check with CoinGecko market prices: " + location.href.split("#")[0];
      try { await navigator.clipboard.writeText(text); $("#copyRecap").textContent = "Copied"; } catch { prompt("Copy this text:", text); }
      setTimeout(() => ($("#copyRecap").textContent = "Copy today's recap"), 1800);
    };
  }

  function renderKpis(t) {
    const L = data && data.leaderboard;
    const k = L && L.pools_checked ? [
      [`Top ${L.pools_checked} by reported liquidity${listDate(data) ? ", " + listDate(data) : ""}`, money(L.reported_usd), `${L.pools_mirage} of ${L.pools_checked} are mirages`],
      ["Backed in those vaults", money(L.backed_usd), pct(L.reported_usd ? L.backed_usd / L.reported_usd : 0) + " of what they report"],
      [`${t.pools_checked} most-traded pools`, money(t.reported_usd), "reported liquidity"],
      ["Mirage share, most-traded", pct(t.mirage_share), `${t.pools_mirage} pools · ${money(t.mirage_usd)}`],
    ] : [
      ["Pools checked", t.pools_checked, t.pools_unchecked ? `${t.pools_unchecked} more could not be read` : "vaults read on Solana"],
      ["Reported liquidity", money(t.reported_usd), "sum of reserve_in_usd"],
      ["Backed by priced assets", money(t.backed_usd), pct(t.reported_usd ? t.backed_usd / t.reported_usd : 0) + " of reported"],
      ["In mirage pools", money(t.mirage_usd), `${t.pools_mirage} pools · ${pct(t.mirage_share)} of reported`],
    ];
    $("#kpis").innerHTML = k.map(([l, v, s]) => `<div class="kpi"><div class="label">${l}</div><div class="value">${v}</div><div class="sub">${s}</div></div>`).join("");
  }

  function renderHistory(h) {
    const el = $("#history");
    if (!h.length) { el.innerHTML = '<p class="history-note">History starts with the first daily scan.</p>'; return; }
    el.innerHTML = h.map((d, i) => {
      const r = d.reported_usd || 1;
      const m = d.mirage_usd / r, th = d.thin_usd / r, b = Math.max(0, 1 - m - th);
      const date = new Date(d.date + "T00:00:00Z");
      const lab = date.toLocaleDateString("en-US", { month: "short", day: "numeric", timeZone: "UTC" });
      return `<div class="hbar" data-i="${i}" tabindex="0" aria-label="${lab}: ${pct(m)} mirage, ${pct(th)} mostly self-priced, ${pct(b)} backed">
        <div class="stack">${[["mirage", m], ["thin", th], ["backed", b]].filter(([, v]) => v > 0.0005).map(([c, v]) => `<div class="seg ${c}" style="flex:${v}"></div>`).join("")}</div>
        <div class="d">${lab}</div></div>`;
    }).join("");
    el.querySelectorAll(".hbar").forEach((bar) => {
      const d = h[+bar.dataset.i];
      const r = d.reported_usd || 1;
      const html = `<div>${esc(d.date)} · ${d.pools_checked} pools</div><div>Reported <b>${money(d.reported_usd)}</b></div>
        <div><span style="color:var(--crit-ink)">✕</span> Mirage <b>${money(d.mirage_usd)}</b> (${pct(d.mirage_usd / r)})</div>
        <div><span style="color:var(--warn)">!</span> Mostly self-priced <b>${money(d.thin_usd)}</b></div>
        <div><span style="color:var(--good-ink)">✓</span> Rest <b>${money(d.reported_usd - d.mirage_usd - d.thin_usd)}</b></div>`;
      bar.addEventListener("mouseenter", (e) => showTip(e, html));
      bar.addEventListener("mousemove", moveTip);
      bar.addEventListener("mouseleave", hideTip);
      bar.addEventListener("focus", () => { const b = bar.getBoundingClientRect(); showTip({ clientX: b.right, clientY: b.top }, html); });
      bar.addEventListener("blur", hideTip);
    });
    $("#histLegend").innerHTML = `<span style="--c:var(--crit)">Mirage (under 5% backed)</span><span style="--c:var(--warn)">Mostly self-priced (5–35%)</span><span style="--c:var(--good)">Backed (35% or more)</span>` +
      (h.length < 3 ? `<span class="history-note">A new bar is added after each daily scan.</span>` : "");
  }

  function rowHTML(r) {
    const share = r.backed_share;
    const w = share == null ? 0 : Math.min(1, share) * 100;
    const sigs = [...new Set(r.flags.map((f) => f.code))].map((c) => `<span class="sig">${SIG[c] || c}</span>`).join("");
    return `<tr class="row" data-pool="${esc(r.pool)}" tabindex="0" aria-expanded="${open.has(r.pool)}">
      <td><div class="pname">${esc(r.name)}</div><div class="pdex">${esc(r.dex || "")}${r.reported_rank && which === "biggest" ? ` · #${r.reported_rank} by reported liquidity` : ""}</div></td>
      <td class="num">${money(r.reported_usd)}</td>
      <td class="num">${r.backed_usd == null ? "–" : money(r.backed_usd)}</td>
      <td><div class="sharetxt">${pct(share)}</div><div class="sharebar"><i style="width:${w}%;background:${COLOR[r.verdict]}"></i></div></td>
      <td><span class="pill ${r.verdict}">${VERDICT[r.verdict]}</span></td>
      <td>${sigs}</td></tr>` + (open.has(r.pool) ? `<tr class="detail"><td colspan="6">${detailHTML(r)}</td></tr>` : "");
  }

  function detailHTML(r) {
    const side = (s) => `<div class="side"><h4>${esc(s.symbol)} <span class="muted">${esc(s.name)}</span></h4><dl>
      <dt>In the vault</dt><dd>${amount(s.vault_amount)} ${esc(s.symbol)}</dd>
      <dt>CoinGecko price</dt><dd>${s.coingecko_id ? price(s.coingecko_price) + ` <span class="muted">(${esc(s.coingecko_id)})</span>` : "not listed on CoinGecko"}</dd>
      <dt>This pool's price</dt><dd>${price(s.pool_price)}</dd>
      <dt>Value at pool price</dt><dd>${full(s.value_at_pool_price)}</dd>
      <dt>Value at CoinGecko price</dt><dd>${s.value_at_coingecko_price == null ? "counts as $0" : full(s.value_at_coingecko_price)}</dd>
      <dt>Mint</dt><dd><a href="https://solscan.io/token/${esc(s.mint)}" target="_blank" rel="noopener">${esc(s.mint)}</a></dd>
      ${s.vault_account ? `<dt>Vault</dt><dd><a href="https://solscan.io/account/${esc(s.vault_account)}" target="_blank" rel="noopener">${esc(s.vault_account)}</a> <span class="muted">(${esc(s.vault_found)})</span></dd>` : ""}
    </dl></div>`;
    const flags = r.flags.length ? `<ul class="flags">${r.flags.map((f) => `<li>${esc(f.text)}</li>`).join("")}</ul>` : "";
    return `<div class="sides">${r.sides.map(side).join("")}</div>${flags}
      <div class="links"><span class="muted">Reported ${full(r.reported_usd)} · 24h volume ${full(r.volume_24h_usd)} from ${r.traders_24h} wallets</span>
      <a href="https://www.geckoterminal.com/solana/pools/${esc(r.pool)}?utm_source=liquidity-mirage&utm_medium=referral" target="_blank" rel="noopener">Pool on GeckoTerminal</a>
      <a href="https://solscan.io/account/${esc(r.pool)}" target="_blank" rel="noopener">Pool account on Solscan</a></div>`;
  }

  function renderRows() {
    const hasLists = data.pools.some((r) => r.lists);
    document.querySelector(".lists").hidden = !hasLists;
    const list = data.pools.filter((r) => (!hasLists || (r.lists || []).includes(which)) && (filter === "all" || r.verdict === filter));
    $("#rows").innerHTML = list.slice(0, limit).map(rowHTML).join("") || `<tr><td colspan="6" class="muted">No pools in this group today.</td></tr>`;
    $("#more").hidden = list.length <= limit;
    $("#rows").querySelectorAll("tr.row").forEach((tr) => {
      const toggle = () => { const p = tr.dataset.pool; open.has(p) ? open.delete(p) : open.add(p); renderRows(); };
      tr.addEventListener("click", (e) => { if (!e.target.closest("a")) toggle(); });
      tr.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); toggle(); } });
    });
  }

  document.querySelectorAll(".verdicts button").forEach((b) => b.addEventListener("click", () => {
    filter = b.dataset.f; limit = 40;
    document.querySelectorAll(".verdicts button").forEach((x) => x.setAttribute("aria-selected", x === b));
    renderRows();
  }));
  document.querySelectorAll(".lists button").forEach((b) => b.addEventListener("click", () => {
    which = b.dataset.l; limit = 40;
    document.querySelectorAll(".lists button").forEach((x) => x.setAttribute("aria-selected", x === b));
    $("#poolsTitle").textContent = which === "biggest" ? "Pools with the most reported liquidity on Solana" + (listDate(data) ? " (list from " + listDate(data) + ")" : "") : "Most-traded pools, largest reported liquidity first";
    renderRows();
  }));
  $("#more").addEventListener("click", () => { limit += 40; renderRows(); });

  const params = new URLSearchParams(location.search);
  $("#checkForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const addr = $("#poolInput").value.trim();
    const out = $("#checkOut");
    out.innerHTML = '<p class="step">Starting…</p>';
    try {
      const r = await Mirage.checkPool(addr, (s) => (out.innerHTML = `<p class="step">${esc(s)}…</p>`));
      out.innerHTML = `<div class="result"><div class="head"><div><div class="pname">${esc(r.name)}</div><div class="pdex">${esc(r.dex || "")}</div></div>
        <span class="pill ${r.verdict}">${VERDICT[r.verdict]}</span></div>
        <div class="nums"><div><span>Reported</span><b>${money(r.reported_usd)}</b></div><div><span>Backed by priced assets</span><b>${r.backed_usd == null ? "–" : money(r.backed_usd)}</b></div><div><span>Backed share</span><b>${pct(r.backed_share)}</b></div></div>
        ${detailHTML(r)}</div><p class="attr">Powered by CoinGecko API (pool, token and price data) · vault balances read from Solana mainnet.</p>`;
      history.replaceState(null, "", "?pool=" + encodeURIComponent(addr) + "#check");
    } catch (err) {
      out.innerHTML = `<p class="err">${esc(err.message || err)}</p>`;
    }
  });
  if (params.get("pool")) { $("#poolInput").value = params.get("pool"); }
})();
