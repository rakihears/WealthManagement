(function () {
  const API = window.location.port === "8011" ? "/api/v1/azq" : "/api/v1/azq";
  let currentMarket = "IN"; // "IN" | "US"
  let stockRows = [];
  let indexRows = [];
  let universeData = { stocks: [], indices: [], us_stocks: [], us_indices: [] };
  let sortCol = "trade_signal";
  let sortAsc = true;
  let taMainChart = null;
  let taRsiChart = null;

  function pillClass(sig) {
    if (!sig) return "p-watch";
    const s = sig.toUpperCase();
    if (s.includes("STRONG BUY") || s.includes("CONFIRMED BREAKOUT") || s === "BULLISH STACK" || s.includes("FRESH GOLDEN")) return "p-sbuy";
    if (s === "BUY" || s.includes("EARLY BREAKOUT") || s.includes("BULLISH")) return "p-buy";
    if (s === "HOLD" || s.includes("NEUTRAL")) return "p-hold";
    if (s.includes("STRONG SELL")) return "p-ssell";
    if (s.includes("SELL") || s.includes("BEARISH") || s.includes("WEAK")) return "p-sell";
    return "p-watch";
  }

  function fmt(v) {
    return v === null || v === undefined || v === "" ? "—" : v;
  }

  function computeSummary(rows) {
    return {
      total: rows.length,
      bullish_stacks: rows.filter((r) => r.ema_stack === "BULLISH STACK").length,
      bearish_stacks: rows.filter((r) => r.ema_stack === "BEARISH STACK").length,
      breakout_signals: rows.filter((r) => (r.breakout_verdict || "").includes("BREAKOUT")).length,
      bullish_trend: rows.filter((r) => r.breakout_verdict === "BULLISH TREND (WATCH R)").length,
      price_above_ema21: rows.filter((r) => (r.price_above_ema21 || "").startsWith("YES")).length,
      rsi_bullish: rows.filter((r) => (r.rsi || 0) >= 55).length,
      high_volume: rows.filter((r) => (r.vol_ratio || 0) >= 1.2).length,
    };
  }

  function renderKpis(containerId, s) {
    const el = document.getElementById(containerId);
    if (!el || !s) return;
    el.innerHTML = [
      ["Total Screened", s.total],
      ["Bullish EMA Stacks", s.bullish_stacks],
      ["Bearish EMA Stacks", s.bearish_stacks],
      ["Breakout Signals", s.breakout_signals],
      ["Bullish Trend", s.bullish_trend],
      ["Price > EMA 21", s.price_above_ema21],
      ["RSI Bullish (>=55)", s.rsi_bullish],
      ["High Vol (>=1.2x)", s.high_volume],
    ].map(([k, v]) => `<div class="kpi"><span class="lbl">${k}</span><span class="val">${v ?? 0}</span></div>`).join("");
  }

  function getFilteredStocks() {
    const q = document.getElementById("fSearch").value.trim().toLowerCase();
    const sec = document.getElementById("fSector").value;
    const sig = document.getElementById("fSignal").value;
    const stk = document.getElementById("fStack").value;
    const vrd = document.getElementById("fVerdict").value;
    const rsiZ = document.getElementById("fRsiZone").value;
    const minVol = parseFloat(document.getElementById("fMinVol").value || "0");
    const above21 = document.getElementById("fAbove21").checked;

    return stockRows.filter((r) => {
      if (q && !(r.name || "").toLowerCase().includes(q) && !(r.ticker || "").toLowerCase().includes(q)) return false;
      if (sec && r.sector !== sec) return false;
      if (sig && r.trade_signal !== sig) return false;
      if (stk && r.ema_stack !== stk) return false;
      if (vrd && r.breakout_verdict !== vrd) return false;
      if (rsiZ && !(r.rsi_zone || "").includes(rsiZ)) return false;
      if (minVol > 0 && (r.vol_ratio || 0) < minVol) return false;
      if (above21 && !(r.price_above_ema21 || "").startsWith("YES")) return false;
      return true;
    }).sort((a, b) => {
      const av = a[sortCol], bv = b[sortCol];
      if (typeof av === "number" && typeof bv === "number") return sortAsc ? av - bv : bv - av;
      return sortAsc ? String(av || "").localeCompare(String(bv || "")) : String(bv || "").localeCompare(String(av || ""));
    });
  }

  function renderStocksTable() {
    const rows = getFilteredStocks();
    renderKpis("stocksKpis", computeSummary(rows));
    document.getElementById("stocksStatus").textContent = `Showing ${rows.length} / ${stockRows.length} stocks`;
    document.getElementById("stocksBody").innerHTML = rows.map((r) => `
      <tr style="cursor:pointer;" onclick="window.inspectAsset('Stocks','${r.ticker}')" title="Click to open Technical Analysis Deep-Dive for ${r.ticker}">
        <td><strong>${r.name}</strong></td>
        <td><code>${r.ticker}</code></td>
        <td>${fmt(r.sector)}</td>
        <td>₹${fmt(r.close)}</td>
        <td>${fmt(r.ema21)}</td><td>${fmt(r.ema34)}</td><td>${fmt(r.ema55)}</td><td>${fmt(r.ema89)}</td><td>${fmt(r.ema200)}</td><td>${fmt(r.vwap)}</td>
        <td><span class="pill ${pillClass(r.trade_signal)}">${fmt(r.trade_signal)}</span></td>
        <td><span class="pill ${pillClass(r.smc_signal)}">${fmt(r.smc_signal)}</span></td>
        <td>${fmt(r.buildup)}</td>
        <td style="color:${(r.price_above_ema21 || "").startsWith("YES") ? "#34d399" : "#f87171"}">${fmt(r.price_above_ema21)}</td>
        <td><span class="pill ${pillClass(r.ema_stack)}">${fmt(r.ema_stack)}</span></td>
        <td>${r.ema_spread_pct !== undefined ? r.ema_spread_pct + "%" : "—"}</td>
        <td>${fmt(r.high_52w)}</td><td>${fmt(r.low_52w)}</td>
        <td>${fmt(r.high_20p)}</td><td>${fmt(r.low_20p)}</td>
        <td><span class="pill ${pillClass(r.ema_cross)}">${fmt(r.ema_cross)}</span></td>
        <td><strong>${fmt(r.rsi)}</strong></td>
        <td><span class="pill ${pillClass(r.rsi_zone)}">${fmt(r.rsi_zone)}</span></td>
        <td>${r.vol_ratio !== null && r.vol_ratio !== undefined ? r.vol_ratio + "x" : "—"}</td>
        <td><span class="pill ${pillClass(r.breakout_verdict)}">${fmt(r.breakout_verdict)}</span></td>
        <td>
          <a class="ext" href="${r.tv_url}" target="_blank" onclick="event.stopPropagation()">TV↗</a> ·
          <a class="ext" href="${r.nse_url}" target="_blank" onclick="event.stopPropagation()">NSE↗</a>
        </td>
      </tr>`).join("");
  }

  function renderIndicesTable() {
    const q = document.getElementById("ixSearch").value.trim().toLowerCase();
    const sig = document.getElementById("ixSignal").value;
    const stk = document.getElementById("ixStack").value;
    const rows = indexRows.filter((r) => {
      if (q && !(r.name || "").toLowerCase().includes(q) && !(r.ticker || "").toLowerCase().includes(q)) return false;
      if (sig && r.trade_signal !== sig) return false;
      if (stk && r.ema_stack !== stk) return false;
      return true;
    });
    renderKpis("indicesKpis", computeSummary(rows));
    document.getElementById("indicesStatus").textContent = `Showing ${rows.length} / ${indexRows.length} indices`;
    document.getElementById("indicesBody").innerHTML = rows.map((r) => `
      <tr style="cursor:pointer;" onclick="window.inspectAsset('Indices','${r.ticker}')" title="Click to open Technical Analysis Deep-Dive for ${r.ticker}">
        <td><strong>${r.name}</strong></td>
        <td><code>${r.ticker}</code></td>
        <td>${fmt(r.close)}</td>
        <td>${fmt(r.ema21)}</td><td>${fmt(r.ema34)}</td><td>${fmt(r.ema55)}</td><td>${fmt(r.ema89)}</td><td>${fmt(r.ema200)}</td><td>${fmt(r.vwap)}</td>
        <td><span class="pill ${pillClass(r.trade_signal)}">${fmt(r.trade_signal)}</span></td>
        <td><span class="pill ${pillClass(r.smc_signal)}">${fmt(r.smc_signal)}</span></td>
        <td>${fmt(r.buildup)}</td>
        <td style="color:${(r.price_above_ema21 || "").startsWith("YES") ? "#34d399" : "#f87171"}">${fmt(r.price_above_ema21)}</td>
        <td><span class="pill ${pillClass(r.ema_stack)}">${fmt(r.ema_stack)}</span></td>
        <td>${r.ema_spread_pct !== undefined ? r.ema_spread_pct + "%" : "—"}</td>
        <td>${fmt(r.high_52w)}</td><td>${fmt(r.low_52w)}</td>
        <td>${fmt(r.high_20p)}</td><td>${fmt(r.low_20p)}</td>
        <td><span class="pill ${pillClass(r.ema_cross)}">${fmt(r.ema_cross)}</span></td>
        <td><strong>${fmt(r.rsi)}</strong></td>
        <td><span class="pill ${pillClass(r.rsi_zone)}">${fmt(r.rsi_zone)}</span></td>
        <td><span class="pill ${pillClass(r.breakout_verdict)}">${fmt(r.breakout_verdict)}</span></td>
        <td>
          <a class="ext" href="${r.tv_url}" target="_blank" onclick="event.stopPropagation()">TV↗</a> ·
          <a class="ext" href="${r.nse_url}" target="_blank" onclick="event.stopPropagation()">NSE↗</a>
        </td>
      </tr>`).join("");
  }

  async function scanAll(force = false) {
    const tf = document.getElementById("globalTf").value;
    const stockScope = currentMarket === "US" ? "us_stocks" : "stocks";
    const idxScope = currentMarket === "US" ? "us_indices" : "indices";
    const mktLabel = currentMarket === "US" ? "US / Global" : "India";
    document.getElementById("stocksStatus").textContent = `Scanning ${mktLabel} Stocks (${tf})...`;
    document.getElementById("indicesStatus").textContent = `Scanning ${mktLabel} Indices (${tf})...`;
    const [sRes, ixRes] = await Promise.all([
      fetch(`${API}/screener/scan?scope=${stockScope}&timeframe=${tf}&force_refresh=${force}`).then((r) => r.json()),
      fetch(`${API}/screener/scan?scope=${idxScope}&timeframe=${tf}&force_refresh=${force}`).then((r) => r.json()),
    ]);
    stockRows = sRes.rows || [];
    indexRows = ixRes.rows || [];
    renderKpis("stocksKpis", sRes.summary);
    renderKpis("indicesKpis", ixRes.summary);

    const sectors = [...new Set(stockRows.map((r) => r.sector).filter(Boolean))].sort();
    const fSec = document.getElementById("fSector");
    const prevSec = fSec.value;
    fSec.innerHTML = `<option value="">All Sectors (${sectors.length})</option>` + sectors.map((s) => `<option value="${s}">${s}</option>`).join("");
    fSec.value = prevSec;

    renderStocksTable();
    renderIndicesTable();
    loadHistory();
  }

  async function loadHistory() {
    const h = await fetch(`${API}/screener/history`).then((r) => r.json());
    const ev = h.events || [];
    const snaps = Object.entries(h.last_signals || {});
    const up = ev.filter((e) => (e.new_signal || "").includes("BUY")).length;
    const dn = ev.filter((e) => (e.new_signal || "").includes("SELL")).length;
    const liveBuy = snaps.filter(([, s]) => s.includes("BUY")).length;
    document.getElementById("histKpis").innerHTML = [
      ["Total Logged Changes", ev.length],
      ["Upgrades (Buy/Strong Buy)", up],
      ["Downgrades (Sell/Strong Sell)", dn],
      ["Live Buy Signals (All)", liveBuy],
    ].map(([k, v]) => `<div class="kpi"><span class="lbl">${k}</span><span class="val">${v}</span></div>`).join("");

    document.getElementById("histEventsBody").innerHTML = ev.length
      ? ev.map((e) => `<tr style="cursor:pointer;" onclick="window.inspectAsset('${e.asset_type || "Stocks"}','${e.ticker}')"><td>${e.timestamp}</td><td>${e.asset_type}</td><td><strong>${e.ticker}</strong></td><td><span class="pill ${pillClass(e.previous_signal)}">${e.previous_signal}</span></td><td><span class="pill ${pillClass(e.new_signal)}">${e.new_signal}</span></td><td><span class="pill ${(e.action_cue || "").includes("UPSIDE ENTRY") || (e.action_cue || "").includes("COVER") ? "p-sbuy" : ((e.action_cue || "").includes("DOWNSIDE") ? "p-ssell" : "p-watch")}">${e.action_cue || "SHIFT"}</span></td><td>₹${e.close}</td><td>${fmt(e.ema21)} / ${fmt(e.ema89)}</td><td>${e.rsi}</td><td>${e.breakout_verdict}</td></tr>`).join("")
      : `<tr><td colspan="10" style="color:var(--muted);">No state changes logged yet. Changes are recorded automatically across scans.</td></tr>`;

    document.getElementById("histSnapBody").innerHTML = snaps.map(([t, s]) => `<tr style="cursor:pointer;" onclick="window.inspectAsset('Stocks','${t}')"><td><code>${t}</code></td><td><span class="pill ${pillClass(s)}">${s}</span></td></tr>`).join("");
  }

  let taRsiHidden = false;

  function renderUniverseTables() {
    const allStocks = (currentMarket === "US" ? universeData.us_stocks : universeData.stocks) || [];
    const allIndices = (currentMarket === "US" ? universeData.us_indices : universeData.indices) || [];
    const sq = (document.getElementById("uStockSearch")?.value || document.getElementById("uStockName")?.value || document.getElementById("uStockTicker")?.value || document.getElementById("uStockSector")?.value || "").trim().toLowerCase();
    const iq = (document.getElementById("uIxSearch")?.value || document.getElementById("uIxName")?.value || document.getElementById("uIxTv")?.value || document.getElementById("uIxGf")?.value || "").trim().toLowerCase();

    const fStocks = sq
      ? allStocks.filter((s) => (s.name || "").toLowerCase().includes(sq) || (s.ticker || "").toLowerCase().includes(sq) || (s.sector || "").toLowerCase().includes(sq))
      : allStocks;
    const fIndices = iq
      ? allIndices.filter((ix) => (ix.name || "").toLowerCase().includes(iq) || (ix.tv_symbol || "").toLowerCase().includes(iq) || (ix.gf_symbol || "").toLowerCase().includes(iq))
      : allIndices;

    const sc = document.getElementById("uStocksCount");
    const ic = document.getElementById("uIndicesCount");
    if (sc) sc.textContent = sq ? `${fStocks.length} / ${allStocks.length} Stocks` : `${allStocks.length} Stocks`;
    if (ic) ic.textContent = iq ? `${fIndices.length} / ${allIndices.length} Indices` : `${allIndices.length} Indices`;

    document.getElementById("uStocksBody").innerHTML = fStocks.map((s) =>
      `<tr style="cursor:pointer;" onclick="window.inspectAsset('Stocks','${s.ticker}')"><td>${s.name}</td><td><code>${s.ticker}</code></td><td>${s.sector || "—"}</td><td><button class="btn" style="padding:2px 6px;color:#f87171;" onclick="event.stopPropagation();window.delStock('${s.ticker}','${(s.name || s.ticker).replace(/'/g, "")}')">Remove</button></td></tr>`
    ).join("");
    document.getElementById("uIndicesBody").innerHTML = fIndices.map((ix) =>
      `<tr style="cursor:pointer;" onclick="window.inspectAsset('Indices','${ix.tv_symbol}')"><td>${ix.name}</td><td><code>${ix.tv_symbol}</code></td><td>${ix.gf_symbol}</td><td><button class="btn" style="padding:2px 6px;color:#f87171;" onclick="event.stopPropagation();window.delIndex('${ix.tv_symbol}','${(ix.name || ix.tv_symbol).replace(/'/g, "")}')">Remove</button></td></tr>`
    ).join("");
  }

  async function loadUniverse() {
    universeData = await fetch(`${API}/screener/universe`).then((r) => r.json());
    renderUniverseTables();
    populateTaTickers();
  }

  ["uStockSearch", "uStockName", "uStockTicker", "uStockSector", "uIxSearch", "uIxName", "uIxTv", "uIxGf"].forEach((id) => {
    const el = document.getElementById(id);
    if (el) el.addEventListener("input", renderUniverseTables);
  });

  document.querySelectorAll(".clear-x").forEach((btn) => {
    btn.addEventListener("click", (e) => {
      e.preventDefault();
      const target = document.getElementById(btn.dataset.clear);
      if (!target) return;
      target.value = "";
      target.dispatchEvent(new Event("input", { bubbles: true }));
      target.focus();
    });
  });

  function renderTaDropdown(showMenu = false) {
    const at = document.getElementById("taAssetType").value;
    const input = document.getElementById("taTicker");
    const menu = document.getElementById("taDropdown");
    if (!input || !menu) return [];
    const q = (input.value || "").trim().toLowerCase();
    const list = at === "Indices"
      ? ((currentMarket === "US" ? universeData.us_indices : universeData.indices) || []).map((x) => [x.tv_symbol, x.name])
      : ((currentMarket === "US" ? universeData.us_stocks : universeData.stocks) || []).map((x) => [x.ticker, x.name]);
    const filtered = q ? list.filter(([v, n]) => v.toLowerCase().includes(q) || n.toLowerCase().includes(q)) : list;
    menu.innerHTML = filtered.slice(0, 60).map(([v, n]) =>
      `<div class="combo-item" data-val="${v}"><strong>${v}</strong> — <span style="color:var(--muted);">${n}</span></div>`
    ).join("") || `<div class="combo-item" style="color:var(--muted);">No matches</div>`;
    menu.querySelectorAll(".combo-item[data-val]").forEach((el) => {
      el.addEventListener("mousedown", (e) => {
        e.preventDefault();
        input.value = el.dataset.val;
        menu.style.display = "none";
        loadTechnicalDeepDive();
      });
    });
    if (showMenu) menu.style.display = "block";
    return filtered;
  }

  function populateTaTickers() {
    renderTaDropdown(false);
  }

  function syncTaChartHeights() {
    const mainEl = document.getElementById("taChartMain");
    const rsiEl = document.getElementById("taChartRsi");
    const btn = document.getElementById("taToggleRsiBtn");
    const chk = document.getElementById("taShowRsi");
    const h = taRsiHidden ? 520 : 380;
    if (mainEl) mainEl.style.height = `${h}px`;
    if (taMainChart && mainEl) taMainChart.resize(mainEl.clientWidth, h);
    if (rsiEl) rsiEl.style.display = taRsiHidden ? "none" : "block";
    if (btn) btn.textContent = taRsiHidden ? "⤡ Show RSI" : "⤢ Hide RSI / Expand";
    if (chk) chk.checked = !taRsiHidden;
  }

  function toggleTaRsi() {
    taRsiHidden = !taRsiHidden;
    syncTaChartHeights();
  }

  async function loadTechnicalDeepDive() {
    const atRaw = document.getElementById("taAssetType").value;
    const at = currentMarket === "US" ? (atRaw === "Indices" ? "US Indices" : "US Stocks") : atRaw;
    const defTkr = currentMarket === "US" ? (atRaw === "Indices" ? "^GSPC" : "AAPL") : (atRaw === "Indices" ? "NIFTY" : "RELIANCE");
    const tkr = document.getElementById("taTicker").value || defTkr;
    const tf = document.getElementById("globalTf").value;
    const pat = document.getElementById("taPattern").value;
    const d = await fetch(`${API}/screener/technical?ticker=${encodeURIComponent(tkr)}&asset_type=${at}&timeframe=${tf}`).then((r) => r.json());
    const m = d.metrics || {};

    const colorPct = (v) => {
      const n = Number(v);
      if (Number.isNaN(n)) return `<strong style="color:var(--muted);">—</strong>`;
      const sign = n > 0 ? "+" : "";
      if (n >= 2) return `<strong style="color:#34d399;background:rgba(16,185,129,0.14);padding:2px 7px;border-radius:5px;">${sign}${n.toFixed(2)}%</strong>`;
      if (n >= 0) return `<strong style="color:#86efac;">${sign}${n.toFixed(2)}%</strong>`;
      if (n > -5) return `<strong style="color:#fbbf24;background:rgba(245,158,11,0.12);padding:2px 7px;border-radius:5px;" title="Small correction">${n.toFixed(2)}%</strong>`;
      if (n > -15) return `<strong style="color:#fb923c;background:rgba(249,115,22,0.14);padding:2px 7px;border-radius:5px;" title="Moderate pullback">${n.toFixed(2)}%</strong>`;
      return `<strong style="color:#f87171;background:rgba(239,68,68,0.18);padding:2px 7px;border-radius:5px;" title="Deep fall / drawdown">${n.toFixed(2)}%</strong>`;
    };
    const colorYesNo = (v) => String(v || "").toUpperCase() === "YES"
      ? `<span class="pill p-buy">YES</span>`
      : `<span class="pill p-sell">NO</span>`;
    const colorRsi = (rsi, zone) => {
      const r = Number(rsi);
      const col = r >= 60 ? "#34d399" : (r >= 45 ? "#38bdf8" : "#f87171");
      return `<strong style="color:${col};">${rsi} (${zone || "—"})</strong>`;
    };

    const hdrEl = document.getElementById("taHeaderBanner");
    if (hdrEl) {
      hdrEl.style.display = "block";
      hdrEl.innerHTML = `
        <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:10px;">
          <div>
            <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
              <strong style="font-size:18px;color:#f8fafc;">${fmt(d.name || d.ticker)}</strong>
              <span class="pill p-hold" style="font-size:12px;">${fmt(d.ticker)}</span>
              <span class="pill" style="background:#1e293b;color:#cbd5e1;">${fmt(d.asset_type || at)}</span>
              ${d.sector ? `<span class="pill" style="background:#172554;color:#93c5fd;">${fmt(d.sector)}</span>` : ""}
            </div>
            <div style="font-size:11px;color:var(--muted);margin-top:4px;">Timeframe: <strong>${tf}</strong> · Latest Date: <strong>${fmt(m.latest_date)}</strong> · SMC/OB: <strong>${fmt(m.smc_signal)}</strong> · Buildup: <strong>${fmt(m.buildup)}</strong></div>
          </div>
          <div style="display:flex;align-items:center;gap:12px;flex-wrap:wrap;">
            <div style="text-align:right;">
              <div style="font-size:11px;color:var(--muted);">Close (LTP)</div>
              <div style="font-size:20px;font-weight:800;color:#38bdf8;">₹${fmt(m.close)}</div>
            </div>
            <span class="pill ${pillClass(m.trade_signal)}" style="font-size:12px;padding:5px 12px;">${fmt(m.trade_signal)}</span>
          </div>
        </div>`;
    }

    document.getElementById("taLinks").innerHTML = `<a class="ext" href="${d.tv_url}" target="_blank">Open TradingView ↗</a> · <a class="ext" href="${d.nse_url}" target="_blank">NSE ↗</a>`;
    document.getElementById("taCards").innerHTML = `
      <div class="card"><h3>EMA Ribbon Validation</h3>
        <div class="kv"><span>Latest Date</span><strong>${fmt(m.latest_date)}</strong></div>
        <div class="kv"><span>Close (LTP)</span><strong style="color:#38bdf8;">₹${fmt(m.close)}</strong></div>
        <div class="kv"><span>EMA 21 / 34 / 55 / 89</span><strong><span style="color:#38bdf8;">${m.ema21}</span> / <span style="color:#22c55e;">${m.ema34}</span> / <span style="color:#f59e0b;">${m.ema55}</span> / <span style="color:#ef4444;">${m.ema89}</span></strong></div>
        <div class="kv"><span>Price Above EMA 21?</span>${colorYesNo(m.price_above_ema21)}</div>
        <div class="kv"><span>EMA Stack</span><span class="pill ${pillClass(m.ema_stack)}">${fmt(m.ema_stack)}</span></div>
        <div class="kv"><span>EMA 21-89 Spread</span>${colorPct(m.ema_spread_pct)}</div>
      </div>
      <div class="card"><h3>Breakout &amp; Momentum Metrics</h3>
        <div class="kv"><span>Trade Signal</span><span class="pill ${pillClass(m.trade_signal)}">${fmt(m.trade_signal)}</span></div>
        <div class="kv"><span>52-Week High / Low</span><strong><span style="color:#34d399;">₹${m.high_52w}</span> / <span style="color:#f87171;">₹${m.low_52w}</span></strong></div>
        <div class="kv"><span>20P Res / Sup</span><strong><span style="color:#fbbf24;">₹${m.high_20p}</span> / <span style="color:#38bdf8;">₹${m.low_20p}</span></strong></div>
        <div class="kv"><span>RSI (14)</span>${colorRsi(m.rsi, m.rsi_zone)}</div>
        <div class="kv"><span>Breakout Verdict</span><span class="pill ${pillClass(m.breakout_verdict)}">${fmt(m.breakout_verdict)}</span></div>
      </div>
      <div class="card"><h3>Swing High &amp; ATH Structure</h3>
        <div class="kv"><span>Recent Swing High (20P)</span><span><strong>₹${m.high_20p}</strong> ${colorPct(m.pct_swing)}</span></div>
        <div class="kv"><span>% Diff from 52W High</span>${colorPct(m.pct_52w)}</div>
        <div class="kv"><span>Lookback ATH</span><span><strong>₹${m.ath_high}</strong> ${colorPct(m.pct_ath)}</span></div>
        <div class="kv"><span>Structure Insight</span><strong style="color:${String(m.structure_insight || '').toLowerCase().includes('bull') || String(m.structure_insight || '').toLowerCase().includes('near') ? '#34d399' : '#fbbf24'};">${fmt(m.structure_insight)}</strong></div>
      </div>`;

    const mainEl = document.getElementById("taChartMain");
    const rsiEl = document.getElementById("taChartRsi");
    mainEl.innerHTML = "";
    rsiEl.innerHTML = "";
    const chartOpts = { layout: { background: { color: "#0b0f17" }, textColor: "#cbd5e1" }, grid: { vertLines: { color: "#1e293b" }, horzLines: { color: "#1e293b" } }, timeScale: { timeVisible: tf === "INTRADAY_15M", borderColor: "#243047" }, crosshair: { mode: 0 } };
    const hMain = taRsiHidden ? 520 : 380;
    mainEl.style.height = `${hMain}px`;
    rsiEl.style.display = taRsiHidden ? "none" : "block";
    taMainChart = LightweightCharts.createChart(mainEl, { ...chartOpts, height: hMain });
    taRsiChart = LightweightCharts.createChart(rsiEl, { ...chartOpts, height: 130 });
    const candles = d.candles || [];
    const markers = (d.chart_markers || []).slice().sort((a, b) => a.time - b.time);
    const emaLabels = m.ema_labels || (tf === "INTRADAY_15M" ? [5, 8, 13, 21] : (tf === "MONTHLY" ? [10, 20, 50, 100] : [21, 34, 55, 89]));
    ["thEma1", "thEma2", "thEma3", "thEma4"].forEach((id, i) => {
      const el = document.getElementById(id);
      if (el) el.textContent = `EMA ${emaLabels[i]}`;
    });
    const cntEl = document.getElementById("taCandleCount");
    if (cntEl) cntEl.textContent = `Candles: ${candles.length}`;

    let cs = null;
    let markerTarget = null;
    const emaSeriesList = [];
    if (pat !== "line") {
      cs = taMainChart.addCandlestickSeries({ upColor: "#10b981", downColor: "#ef4444", borderVisible: false, wickUpColor: "#10b981", wickDownColor: "#ef4444" });
      cs.setData(candles);
      markerTarget = cs;
    }
    if (pat !== "candles") {
      [["ema21", "#38bdf8"], ["ema34", "#22c55e"], ["ema55", "#f59e0b"], ["ema89", "#ef4444"]].forEach(([k, col], idx) => {
        const s = taMainChart.addLineSeries({ color: col, lineWidth: 1.6, priceLineVisible: false });
        s.setData(candles.map((c, i) => ({ time: c.time, value: d.series[k][i] })).filter((x) => x.value !== null));
        emaSeriesList.push(s);
        if (!markerTarget && idx === 0) markerTarget = s;
      });
    }
    const rs = taRsiChart.addLineSeries({ color: "#a855f7", lineWidth: 1.8 });
    const rsiData = candles.map((c, i) => (d.series.rsi[i] !== null ? { time: c.time, value: d.series.rsi[i] } : null)).filter(Boolean);
    rs.setData(rsiData);

    const applyChartToggles = () => {
      const showEmas = document.getElementById("taShowEmas")?.checked !== false;
      const showSigs = document.getElementById("taShowSignals")?.checked !== false;
      emaSeriesList.forEach((s) => s.applyOptions({ visible: showEmas }));
      if (markerTarget && typeof markerTarget.setMarkers === "function") {
        markerTarget.setMarkers(showSigs ? markers : []);
      }
    };
    applyChartToggles();
    const emaChk = document.getElementById("taShowEmas");
    const sigChk = document.getElementById("taShowSignals");
    const rsiChk = document.getElementById("taShowRsi");
    if (emaChk) emaChk.onchange = applyChartToggles;
    if (sigChk) sigChk.onchange = applyChartToggles;
    if (rsiChk) {
      rsiChk.checked = !taRsiHidden;
      rsiChk.onchange = () => { taRsiHidden = !rsiChk.checked; syncTaChartHeights(); };
    }

    const barByTime = new Map();
    candles.forEach((c, i) => {
      barByTime.set(c.time, {
        ...c,
        prevClose: i > 0 ? candles[i - 1].close : c.open,
        e1: d.series.ema21?.[i],
        e2: d.series.ema34?.[i],
        e3: d.series.ema55?.[i],
        e4: d.series.ema89?.[i],
        subVal: d.series.rsi?.[i],
        rsi: d.series.rsi?.[i],
      });
    });
    const renderHud = (bar) => {
      const hud = document.getElementById("taOhlcHud");
      if (!hud || !bar) return;
      const basePx = bar.prevClose || bar.open;
      const chg = bar.close - basePx;
      const pct = basePx ? (chg / basePx) * 100 : 0;
      const col = chg >= 0 ? "#34d399" : "#f87171";
      const sign = chg >= 0 ? "+" : "";
      hud.innerHTML = `<span>O:<strong style="color:${col}">${bar.open}</strong></span><span>H:<strong style="color:${col}">${bar.high}</strong></span><span>L:<strong style="color:${col}">${bar.low}</strong></span><span>C:<strong style="color:${col}">${bar.close} (${sign}${chg.toFixed(2)} / ${sign}${pct.toFixed(2)}%)</strong></span><span>Vol:<strong>${bar.volume ?? 0}</strong></span><span style="color:#38bdf8;">EMA${emaLabels[0]}:${fmt(bar.e1)}</span><span style="color:#a855f7;">RSI:${fmt(bar.rsi)}</span>`;
    };
    if (candles.length) renderHud(barByTime.get(candles[candles.length - 1].time));

    document.querySelectorAll(".ta-tf-btn").forEach((b) => {
      b.classList.toggle("btn-primary", b.dataset.tf === tf);
    });
    const updateTaIndBadge = () => {
      const btn = document.getElementById("taIndMenuBtn");
      const n = ["taShowEmas", "taShowSignals", "taShowRsi"].filter((id) => document.getElementById(id)?.checked !== false).length;
      if (btn) btn.textContent = `📊 Indicators (${n}) ▾`;
    };
    updateTaIndBadge();
    if (emaChk) emaChk.onchange = () => { applyChartToggles(); updateTaIndBadge(); };
    if (sigChk) sigChk.onchange = () => { applyChartToggles(); updateTaIndBadge(); };
    if (rsiChk) {
      rsiChk.checked = !taRsiHidden;
      rsiChk.onchange = () => { taRsiHidden = !rsiChk.checked; syncTaChartHeights(); updateTaIndBadge(); };
    }

    if (window.AZQChartWidget) {
      window.AZQChartWidget.linkCharts(
        taMainChart,
        taRsiChart,
        () => cs || emaSeriesList[0],
        () => rs,
        barByTime,
        candles,
        renderHud
      );
      if (!window._taDrawState) window._taDrawState = { ticker: "RELIANCE", candles: [], mainChart: null, mainSeries: null };
      window._taDrawState.ticker = d.ticker || "RELIANCE";
      window._taDrawState.candles = candles;
      window._taDrawState.mainChart = taMainChart;
      window._taDrawState.mainSeries = cs || emaSeriesList[0];
      if (!window._taDrawCtrl) {
        window._taDrawCtrl = window.AZQChartWidget.createDrawingController({
          baseUrl: window.location.protocol === "file:" ? "http://127.0.0.1:8010" : "",
          getSymbol: () => window._taDrawState.ticker,
          getMainChart: () => window._taDrawState.mainChart,
          getMainSeries: () => window._taDrawState.mainSeries,
          getCandles: () => window._taDrawState.candles,
          getHudEl: () => document.getElementById("taOhlcHud"),
        });
      }
      taMainChart.subscribeClick((p) => window._taDrawCtrl.handleClick(p));
      window._taDrawCtrl.renderDrawings();
    }

    taMainChart.timeScale().fitContent();
    taRsiChart.timeScale().fitContent();

    document.getElementById("taHistBody").innerHTML = (d.history_table || []).map((r) => `
      <tr><td>${r.date}</td><td>${r.open}</td><td>${r.high}</td><td>${r.low}</td><td><strong>${r.close}</strong></td><td>${r.volume}</td><td>${fmt(r.ema21)}</td><td>${fmt(r.ema34)}</td><td>${fmt(r.ema55)}</td><td>${fmt(r.ema89)}</td><td style="color:${Number(r.gain) > 0 ? '#34d399' : 'var(--muted)'};">${r.gain}</td><td style="color:${Number(r.loss) > 0 ? '#f87171' : 'var(--muted)'};">${r.loss}</td><td style="color:${Number(r.rsi) >= 55 ? '#34d399' : (Number(r.rsi) < 45 ? '#f87171' : '#38bdf8')};font-weight:600;">${fmt(r.rsi)}</td></tr>`
    ).join("");
  }

  window.inspectAsset = (type, ticker) => {
    document.querySelectorAll(".tab-btn").forEach((b) => b.classList.toggle("active", b.dataset.tab === "technical"));
    document.querySelectorAll(".panel").forEach((p) => p.classList.toggle("active", p.id === "tab-technical"));
    document.getElementById("taAssetType").value = type;
    populateTaTickers();
    document.getElementById("taTicker").value = ticker;
    loadTechnicalDeepDive();
  };

  let pendingUniDelete = null;
  function openUniConfirm(kind, ticker, name) {
    pendingUniDelete = { kind, ticker };
    const m = document.getElementById("uniConfirmModal");
    const msg = document.getElementById("uniConfirmMsg");
    if (msg) {
      msg.innerHTML = `The Master Universe List is frozen. Are you sure you want to remove <strong>${name || ticker}</strong> (<code>${ticker}</code>) from <strong>${kind === "stocks" ? "Base Stocks List" : "Indices India"}</strong>?`;
    }
    m?.classList.remove("hidden");
  }
  function closeUniConfirm() {
    pendingUniDelete = null;
    document.getElementById("uniConfirmModal")?.classList.add("hidden");
  }
  document.getElementById("uniConfirmCloseBtn")?.addEventListener("click", closeUniConfirm);
  document.getElementById("uniConfirmCancelBtn")?.addEventListener("click", closeUniConfirm);
  document.getElementById("uniConfirmModal")?.addEventListener("click", (e) => {
    if (e.target.id === "uniConfirmModal") closeUniConfirm();
  });
  document.getElementById("uniConfirmOkBtn")?.addEventListener("click", async () => {
    if (!pendingUniDelete) return;
    const { kind, ticker } = pendingUniDelete;
    closeUniConfirm();
    await fetch(`${API}/screener/universe/${kind}/${encodeURIComponent(ticker)}`, { method: "DELETE" });
    const backWlBtn = document.getElementById("btnBackWatchlist");
  if (backWlBtn) {
    if (window.location.hostname.includes("azq-screener.vercel.app")) {
      backWlBtn.href = "https://azq-insights.vercel.app/";
    } else if (window.location.port === "8010") {
      backWlBtn.href = "http://127.0.0.1:8011/";
    }
  }
  loadUniverse();
  });
  window.delStock = (t, name) => openUniConfirm(currentMarket === "US" ? "us-stocks" : "stocks", t, name);
  window.delIndex = (t, name) => openUniConfirm(currentMarket === "US" ? "us-indices" : "indices", t, name);

  document.querySelectorAll(".tab-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll(".tab-btn").forEach((b) => b.classList.remove("active"));
      document.querySelectorAll(".panel").forEach((p) => p.classList.remove("active"));
      btn.classList.add("active");
      document.getElementById(`tab-${btn.dataset.tab}`).classList.add("active");
      if (btn.dataset.tab === "technical" && !taMainChart) loadTechnicalDeepDive();
      if (btn.dataset.tab === "sectors") loadBullishSectors(false);
      if (btn.dataset.tab === "observability") loadIpObservability();
    });
  });

  async function loadBullishSectors(force = false) {
    const tf = document.getElementById("globalTf")?.value || "DAILY";
    const d = await fetch(`${API}/screener/bullish-sectors?timeframe=${tf}&market=${currentMarket}&refresh=${force}`).then((r) => r.json());
    const k = d.kpis || {};
    const kpiEl = document.getElementById("sectorKpis");
    if (kpiEl) {
      kpiEl.innerHTML = [
        ["Total Bullish Indices", k.total_bullish_indices ?? 0],
        ["Bullish Stock Sectors", `${k.bullish_stock_sectors ?? 0} / ${k.total_sectors ?? 0}`],
        ["Top Sector by Breadth %", `${k.top_sector_name || "—"} (${k.top_sector_breadth_pct ?? 0}%)`],
        ["Avg Bullish RSI (Indices)", k.avg_bullish_rsi_indices ?? 0],
      ].map(([l, v]) => `<div class="kpi"><div class="lbl">${l}</div><div class="val" style="font-size:16px;">${v}</div></div>`).join("");
    }
    const idxBody = document.getElementById("sectorIdxBody");
    if (idxBody) {
      const ixRows = d.bullish_indices || [];
      idxBody.innerHTML = ixRows.length
        ? ixRows.map((r) => `<tr style="cursor:pointer;" onclick="window.inspectAsset('${currentMarket === "US" ? "US Indices" : "Indices"}','${r.ticker}')"><td><strong>${r.name}</strong><div style="font-size:11px;color:var(--muted);">${r.ticker}</div></td><td><strong>${fmt(r.close)}</strong></td><td>${fmt(r.ema21)}</td><td><span class="pill ${pillClass(r.trade_signal)}">${fmt(r.trade_signal)}</span></td><td><span class="pill ${pillClass(r.breakout_verdict)}">${fmt(r.breakout_verdict)}</span></td><td><span class="pill ${pillClass(r.ema_stack)}">${fmt(r.ema_stack)}</span></td><td style="color:#34d399;font-weight:700;">${fmt(r.rsi)}</td><td>${fmt(r.rsi_zone)}</td><td style="color:#34d399;">+${fmt(r.price_vs_ema21_pct)}%</td><td>${fmt(r.ema_spread_pct)}%</td></tr>`).join("")
        : `<tr><td colspan="10" style="text-align:center;color:var(--muted);">No indices currently qualify (BUY/STRONG BUY + Price &gt; EMA 21 + RSI &gt; 55)</td></tr>`;
    }
    const sumBody = document.getElementById("sectorSumBody");
    if (sumBody) {
      sumBody.innerHTML = (d.sector_summary || []).map((s) => {
        const barCol = s.breadth_pct >= 40 ? "#10b981" : (s.breadth_pct >= 20 ? "#38bdf8" : (s.breadth_pct > 0 ? "#f59e0b" : "#334155"));
        return `<tr style="cursor:pointer;" onclick="window.filterBySector('${s.sector.replace(/'/g, "\\'")}')"><td><strong>${s.sector}</strong></td><td><strong>${s.bullish_stocks}</strong></td><td>${s.total_stocks}</td><td><div style="display:flex;align-items:center;gap:8px;"><div style="width:72px;height:7px;background:#1e293b;border-radius:4px;overflow:hidden;"><div style="width:${Math.min(100, s.breadth_pct)}%;height:100%;background:${barCol};"></div></div><strong style="color:${barCol};">${s.breadth_pct}%</strong></div></td><td style="color:#34d399;">${s.strong_buy_count}</td><td style="color:#38bdf8;">${s.buy_count}</td><td>${s.confirmed_breakouts}</td><td>${s.avg_bullish_rsi}</td><td>${s.avg_bullish_vol}x</td><td>+${s.avg_price_vs_ema21_pct}%</td></tr>`;
      }).join("");
    }
  }

  window.filterBySector = (sec) => {
    document.querySelectorAll(".tab-btn").forEach((b) => b.classList.toggle("active", b.dataset.tab === "stocks"));
    document.querySelectorAll(".panel").forEach((p) => p.classList.toggle("active", p.id === "tab-stocks"));
    const el = document.getElementById("fSector");
    if (el) { el.value = sec; renderStocksTable(); }
  };

  async function loadIpObservability() {
    const d = await fetch(`${API}/observability/ips`).then((r) => r.json());
    const rl = d.rate_limit || {};
    const enEl = document.getElementById("obsEnabled");
    const maxEl = document.getElementById("obsMaxReq");
    const winEl = document.getElementById("obsWinSec");
    if (enEl && document.activeElement !== enEl) enEl.checked = !!rl.enabled;
    if (maxEl && document.activeElement !== maxEl) maxEl.value = rl.max_requests ?? 120;
    if (winEl && document.activeElement !== winEl) winEl.value = rl.window_seconds ?? 60;
    const kpiEl = document.getElementById("obsKpis");
    if (kpiEl) {
      kpiEl.innerHTML = [
        ["Unique Client IPs", d.unique_ips ?? 0],
        ["Total Requests", d.total_requests ?? 0],
        ["Rate Limited (429)", d.total_rate_limited ?? 0],
        ["Active Rate Limit", `${rl.max_requests ?? 120} / ${rl.window_seconds ?? 60}s`],
      ].map(([l, v]) => `<div class="kpi"><div class="lbl">${l}</div><div class="val">${v}</div></div>`).join("");
    }
    const body = document.getElementById("obsIpBody");
    if (body) {
      const rows = d.ips || [];
      body.innerHTML = rows.length
        ? rows.map((r) => `<tr><td><code>${r.ip}</code></td><td><strong>${r.total_requests}</strong></td><td>${r.req_10s} / 10s</td><td>${r.req_window}</td><td><strong>${r.freq_per_min}/min</strong></td><td style="color:${r.utilization_pct >= 80 ? "#ef4444" : "#34d399"};">${r.utilization_pct}%</td><td style="color:${r.rate_limited_count > 0 ? "#ef4444" : "var(--muted)"};font-weight:700;">${r.rate_limited_count}</td><td>${r.avg_latency_ms} ms</td><td><code>${r.last_method} ${r.last_path}</code></td><td><span class="pill ${r.last_status >= 400 ? "p-ssell" : "p-buy"}">${r.last_status}</span></td><td>${r.last_seen_ist}</td></tr>`).join("")
        : `<tr><td colspan="11" style="text-align:center;color:var(--muted);">No incoming IP traffic recorded yet.</td></tr>`;
    }
  }

  document.getElementById("btnRefreshSectors")?.addEventListener("click", () => loadBullishSectors(true));
  document.getElementById("btnRefreshObs")?.addEventListener("click", loadIpObservability);
  document.getElementById("btnApplyRateLimit")?.addEventListener("click", async () => {
    await fetch(`${API}/observability/rate-limit`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        enabled: document.getElementById("obsEnabled")?.checked,
        max_requests: Number(document.getElementById("obsMaxReq")?.value || 120),
        window_seconds: Number(document.getElementById("obsWinSec")?.value || 60),
      }),
    });
    loadIpObservability();
  });
  document.getElementById("btnResetObs")?.addEventListener("click", async () => {
    await fetch(`${API}/observability/reset`, { method: "POST" });
    loadIpObservability();
  });

  ["fSearch", "fSector", "fSignal", "fStack", "fVerdict", "fRsiZone", "fMinVol", "fAbove21"].forEach((id) => {
    document.getElementById(id).addEventListener("input", renderStocksTable);
    document.getElementById(id).addEventListener("change", renderStocksTable);
  });
  ["ixSearch", "ixSignal", "ixStack"].forEach((id) => {
    document.getElementById(id).addEventListener("input", renderIndicesTable);
    document.getElementById(id).addEventListener("change", renderIndicesTable);
  });
  document.querySelectorAll("th[data-sort]").forEach((th) => {
    th.addEventListener("click", () => {
      const col = th.dataset.sort;
      sortAsc = sortCol === col ? !sortAsc : true;
      sortCol = col;
      renderStocksTable();
    });
  });
  document.getElementById("btnClearFilters").addEventListener("click", () => {
    ["fSearch", "fSector", "fSignal", "fStack", "fVerdict", "fRsiZone", "fMinVol"].forEach((id) => (document.getElementById(id).value = ""));
    document.getElementById("fAbove21").checked = false;
    renderStocksTable();
  });
  document.getElementById("btnRefreshScan").addEventListener("click", () => scanAll(true));
  document.getElementById("globalTf").addEventListener("change", () => {
    scanAll(false);
    if (document.getElementById("tab-technical")?.classList.contains("active") || taMainChart) {
      loadTechnicalDeepDive();
    }
  });
  function switchMarket(mkt) {
    currentMarket = mkt;
    document.getElementById("mktIndiaBtn")?.classList.toggle("btn-primary", mkt === "IN");
    document.getElementById("mktUsBtn")?.classList.toggle("btn-primary", mkt === "US");
    document.getElementById("taTicker").value = "";
    renderUniverseTables();
    populateTaTickers();
    scanAll(false);
    if (document.getElementById("tab-technical")?.classList.contains("active") || taMainChart) {
      loadTechnicalDeepDive();
    }
  }
  document.getElementById("mktIndiaBtn")?.addEventListener("click", () => switchMarket("IN"));
  document.getElementById("mktUsBtn")?.addEventListener("click", () => switchMarket("US"));
  document.getElementById("taAssetType").addEventListener("change", () => {
    document.getElementById("taTicker").value = "";
    renderTaDropdown(false);
  });
  const taTickerEl = document.getElementById("taTicker");
  const taDropEl = document.getElementById("taDropdown");
  if (taTickerEl) {
    taTickerEl.addEventListener("focus", () => renderTaDropdown(true));
    taTickerEl.addEventListener("input", () => renderTaDropdown(true));
    taTickerEl.addEventListener("blur", () => setTimeout(() => { if (taDropEl) taDropEl.style.display = "none"; }, 150));
    taTickerEl.addEventListener("keydown", (e) => {
      if (e.key === "Enter") {
        e.preventDefault();
        const matches = renderTaDropdown(false);
        if (matches.length && !matches.some(([v]) => v.toLowerCase() === taTickerEl.value.trim().toLowerCase())) {
          taTickerEl.value = matches[0][0];
        }
        if (taDropEl) taDropEl.style.display = "none";
        loadTechnicalDeepDive();
      }
    });
  }
  if (window.AZQChartWidget) {
    window.AZQChartWidget.initGroupedMenu("taIndMenuBtn", "taIndMenu");
  }
  document.querySelectorAll(".ta-tf-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      const gf = document.getElementById("globalTf");
      if (gf) gf.value = btn.dataset.tf;
      scanAll(false);
      loadTechnicalDeepDive();
    });
  });
  document.querySelectorAll(".ta-draw-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      if (window._taDrawCtrl) window._taDrawCtrl.setTool(btn.dataset.draw);
      document.querySelectorAll(".ta-draw-btn").forEach((b) => b.classList.remove("btn-primary"));
      btn.classList.add("btn-primary");
    });
  });
  document.getElementById("taClearDrawBtn")?.addEventListener("click", async () => {
    if (window._taDrawCtrl) await window._taDrawCtrl.clearAll();
  });
  const taToggleBtn = document.getElementById("taToggleRsiBtn");
  if (taToggleBtn) taToggleBtn.addEventListener("click", toggleTaRsi);
  const taMainEl = document.getElementById("taChartMain");
  if (taMainEl) taMainEl.addEventListener("dblclick", toggleTaRsi, true);
  document.getElementById("taLoadBtn").addEventListener("click", loadTechnicalDeepDive);
  document.getElementById("btnExportCsv").addEventListener("click", () => {
    const rows = getFilteredStocks();
    const cols = ["name", "ticker", "sector", "close", "ema21", "ema34", "ema55", "ema89", "trade_signal", "ema_stack", "rsi", "vol_ratio", "breakout_verdict"];
    const csv = [cols.join(","), ...rows.map((r) => cols.map((c) => JSON.stringify(r[c] ?? "")).join(","))].join("\n");
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([csv], { type: "text/csv" }));
    a.download = `azq_screener_${document.getElementById("globalTf").value.toLowerCase()}.csv`;
    a.click();
  });
  document.getElementById("btnAddStock").addEventListener("click", async () => {
    const nameEl = document.getElementById("uStockName");
    const tkrEl = document.getElementById("uStockTicker");
    const secEl = document.getElementById("uStockSector");
    const ticker = (tkrEl?.value || "").trim().toUpperCase();
    if (!ticker) {
      alert("Please enter a Stock Ticker (e.g. RELIANCE).");
      tkrEl?.focus();
      return;
    }
    const endpoint = currentMarket === "US" ? "us-stocks" : "stocks";
    const res = await fetch(`${API}/screener/universe/${endpoint}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name: (nameEl?.value || "").trim() || ticker, ticker, sector: (secEl?.value || "").trim() }),
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      alert(err.detail || `Failed to add stock (${res.status})`);
      return;
    }
    if (nameEl) nameEl.value = "";
    if (tkrEl) tkrEl.value = "";
    if (secEl) secEl.value = "";
    await loadUniverse();
  });
  document.getElementById("btnAddIndex").addEventListener("click", async () => {
    const tvEl = document.getElementById("uIxTv");
    const gfEl = document.getElementById("uIxGf");
    const nameEl = document.getElementById("uIxName");
    const tv_symbol = (tvEl?.value || "").trim().toUpperCase();
    if (!tv_symbol) {
      alert("Please enter a TV Symbol (e.g. NIFTY).");
      tvEl?.focus();
      return;
    }
    const endpoint = currentMarket === "US" ? "us-indices" : "indices";
    const res = await fetch(`${API}/screener/universe/${endpoint}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ tv_symbol, gf_symbol: (gfEl?.value || "").trim(), name: (nameEl?.value || "").trim() || tv_symbol }),
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      alert(err.detail || `Failed to add index (${res.status})`);
      return;
    }
    if (tvEl) tvEl.value = "";
    if (gfEl) gfEl.value = "";
    if (nameEl) nameEl.value = "";
    await loadUniverse();
  });

  const backWlBtn = document.getElementById("btnBackWatchlist");
  if (backWlBtn) {
    if (window.location.hostname.includes("azq-screener.vercel.app")) {
      backWlBtn.href = "https://azq-insights.vercel.app/";
    } else if (window.location.port === "8010") {
      backWlBtn.href = "http://127.0.0.1:8011/";
    }
  }
  loadUniverse();
  scanAll(false);
})();
