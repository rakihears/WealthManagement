const API_BASE = window.location.protocol === "file:" ? "http://127.0.0.1:8011" : "";

window.AZQ_TZ = (() => {
  const LABELS = {
    "Asia/Kolkata": "IST",
    "UTC": "UTC",
    "America/New_York": "EST",
    "Europe/London": "GMT",
    "Asia/Singapore": "SGT",
    "Asia/Tokyo": "JST",
  };
  let cfg = { defaultTz: "Asia/Kolkata", symbolOverrides: {} };
  try {
    const saved = JSON.parse(localStorage.getItem("azq_tz_cfg_v1") || "null");
    if (saved && saved.defaultTz) cfg = { defaultTz: saved.defaultTz, symbolOverrides: saved.symbolOverrides || {} };
  } catch (_) {}
  const save = () => { try { localStorage.setItem("azq_tz_cfg_v1", JSON.stringify(cfg)); } catch (_) {} };
  const getActiveTz = (sym) => {
    const s = String(sym || "").toUpperCase().trim();
    return (s && cfg.symbolOverrides[s]) ? cfg.symbolOverrides[s] : (cfg.defaultTz || "Asia/Kolkata");
  };
  const getShort = (tz) => LABELS[tz] || tz;
  const formatTs = (unixSec, tz, includeSec = false, isDaily = false) => {
    const d = new Date(Number(unixSec) * 1000);
    if (Number.isNaN(d.getTime())) return String(unixSec);
    if (isDaily) {
      return new Intl.DateTimeFormat("en-GB", { timeZone: tz, day: "2-digit", month: "short" }).format(d);
    }
    return new Intl.DateTimeFormat("en-GB", {
      timeZone: tz, hour: "2-digit", minute: "2-digit", ...(includeSec ? { second: "2-digit" } : {}), hour12: false,
    }).format(d);
  };
  const buildChartLocaleOpts = (sym, includeSec = false, isDaily = false) => {
    const tz = getActiveTz(sym);
    return {
      localization: {
        timeFormatter: (t) => {
          if (typeof t === "object" && t && t.year) return `${t.year}-${String(t.month).padStart(2, "0")}-${String(t.day).padStart(2, "0")}`;
          const d = new Date(Number(t) * 1000);
          return new Intl.DateTimeFormat("en-GB", {
            timeZone: tz, day: "2-digit", month: "short",
            ...(isDaily ? {} : { hour: "2-digit", minute: "2-digit", ...(includeSec ? { second: "2-digit" } : {}), hour12: false }),
          }).format(d) + ` ${getShort(tz)}`;
        },
      },
      timeScale: {
        timeVisible: !isDaily,
        secondsVisible: !!includeSec,
        borderColor: "#243047",
        tickMarkFormatter: (t) => {
          if (typeof t === "object" && t && t.year) return `${String(t.day).padStart(2, "0")} ${["", "Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"][t.month] || t.month}`;
          return formatTs(t, tz, includeSec, isDaily);
        },
      },
    };
  };
  const syncBadges = (sym) => {
    const tz = getActiveTz(sym);
    const short = getShort(tz);
    const label = `Timeline: ${short} (${tz})`;
    const btn = document.getElementById("siteTzBtn");
    if (btn) btn.textContent = `🌐 TZ: ${short}`;
    const b1 = document.getElementById("peCeTzBadge");
    if (b1) b1.textContent = label;
    const b2 = document.getElementById("csTzBadge");
    if (b2) b2.textContent = label;
  };
  return {
    get cfg() { return cfg; },
    getActiveTz, getShort, formatTs, buildChartLocaleOpts, syncBadges,
    setDefaultTz(tz) { cfg.defaultTz = tz || "Asia/Kolkata"; save(); },
    setSymbolTz(sym, tz) { const s = String(sym || "").toUpperCase().trim(); if (s && tz) { cfg.symbolOverrides[s] = tz; save(); } },
    removeSymbolTz(sym) { const s = String(sym || "").toUpperCase().trim(); delete cfg.symbolOverrides[s]; save(); },
  };
})();

let currentSymbol = "BANKNIFTY";
let currentExpiry = "";
let currentStrikes = parseInt(document.getElementById("strikesSelect")?.value || "31", 10);
let currentView = "pe-ce";
let latestChain = null;
let simDte = 6.0;
let activePreset = "short_straddle";
let oiMode = "total"; // "total" | "day" | "all"
let peCeViewMode = "table"; // "table" | "chart" | "both"
let strikeMode = "range"; // "range" | "custom"
let atmMode = "auto"; // "auto" | "fixed"
let fixedAtmStrike = 0;
let customStrikesList = [];
let peCeChart = null;
let runState = "running"; // "running" | "paused" | "stopped"
let pollMs = 30000;
let remainingSec = 30;

const fmt = (n) => {
  if (n === null || n === undefined) return "—";
  const val = Number(n);
  const fullEl = document.getElementById("colFullNums");
  if (fullEl && fullEl.checked) return val.toLocaleString("en-IN");
  const abs = Math.abs(val);
  if (abs >= 1e7) return `${(val / 1e7).toFixed(3)} Cr`;
  if (abs >= 1e5) return `${(val / 1e5).toFixed(3)} L`;
  if (abs >= 1e3) return `${(val / 1e3).toFixed(3)} K`;
  return val.toLocaleString("en-IN");
};
const fmtPct = (n) => {
  const v = Number(n || 0);
  if (v > 0) return `<span class="delta-pos">+${v.toFixed(2)}%</span>`;
  if (v < 0) return `<span class="delta-neg">${v.toFixed(2)}%</span>`;
  return `<span class="delta-zero">0.00%</span>`;
};
const fmtDelta = (n) => {
  const v = Number(n || 0);
  if (v > 0) return `<span class="delta-pos">+${fmt(v)}</span>`;
  if (v < 0) return `<span class="delta-neg">${fmt(v)}</span>`;
  return `<span class="delta-zero">0</span>`;
};

function switchView(viewName) {
  currentView = viewName;
  document.querySelectorAll(".view-panel").forEach((p) => p.classList.remove("active"));
  document.querySelectorAll(".nav-btn[data-view]").forEach((b) => b.classList.remove("active"));
  const panel = document.getElementById(`view-${viewName}`);
  if (panel) panel.classList.add("active");
  const btn = document.querySelector(`.nav-btn[data-view="${viewName}"]`);
  if (btn) btn.classList.add("active");
}

document.querySelectorAll(".nav-btn[data-view]").forEach((btn) => {
  btn.addEventListener("click", () => {
    switchView(btn.dataset.view);
    if (btn.dataset.view === "monitor") loadMonitorLogs();
    if (btn.dataset.view === "chart-studio" && window.initChartStudio) window.initChartStudio();
  });
});

let activeLoads = 0;
function setLoading(on, label = "Loading live data...") {
  const el = document.getElementById("globalLoader");
  const txt = document.getElementById("globalLoaderText");
  activeLoads = Math.max(0, activeLoads + (on ? 1 : -1));
  if (!el) return;
  if (activeLoads > 0) {
    if (txt) txt.textContent = label;
    el.style.display = "block";
  } else {
    el.style.display = "none";
  }
}

async function loadExpiries(symbol) {
  setLoading(true, `Loading ${symbol} expiries...`);
  try {
    const res = await fetch(`${API_BASE}/api/v1/azq/suite/expiries?symbol=${symbol}`);
    const data = await res.json();
    const sel = document.getElementById("expirySelect");
    const exps = data.expiries || [];
    sel.innerHTML = exps.map((e) => `<option value="${e.expiry}">${e.label}</option>`).join("");
    currentExpiry = exps[0] ? String(exps[0].expiry) : "";
  } catch (_) {}
  finally { setLoading(false); }
}

async function refreshSuite() {
  setLoading(true, `Refreshing ${currentSymbol}...`);
  try {
    const expParam = currentExpiry ? `&expiry=${currentExpiry}` : "";
    let csParam = "";
    if (strikeMode === "custom" && customStrikesList.length) {
      csParam = `&custom_strikes=${customStrikesList.join(",")}`;
    } else if (strikeMode === "range" && atmMode === "fixed" && fixedAtmStrike > 0 && currentStrikes > 0) {
      const rows = latestChain?.rows || [];
      const step = rows.length >= 2 ? Math.abs(rows[1].strike - rows[0].strike) || 100 : (currentSymbol === "BANKNIFTY" ? 100 : 50);
      const half = Math.floor((currentStrikes - 1) / 2);
      const band = [];
      for (let i = -half; i <= half; i++) band.push(fixedAtmStrike + i * step);
      csParam = `&custom_strikes=${band.join(",")}`;
    }
    const res = await fetch(`${API_BASE}/api/v1/azq/suite/overview?symbol=${currentSymbol}&strikes=${currentStrikes}${expParam}${csParam}`);
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    latestChain = await res.json();
    if (latestChain.market_open === false && runState === "running") {
      runState = "paused";
      updateStateUi(true);
    }
    renderOverview(latestChain);
    if (currentView === "strategy") await renderStrategy();
    if (currentView === "simulator") await renderSimulator();
  } catch (err) {
    document.getElementById("lastUpdated").textContent = `Error: ${err.message}`;
  } finally {
    setLoading(false);
  }
}

const CORE_FROZEN_KEYS = new Set(["time", "put_oi", "call_oi", "sentiment", "pe_ce_oi_chg"]);
const GROUP_STYLES = {
  "Time": "background:linear-gradient(180deg,#0f172a,#0b1120);color:#e2e8f0;border-top:2px solid #64748b;",
  "Put OI": "background:linear-gradient(180deg,#0d2329,#0a1821);color:#5eead4;border-top:2px solid #14b8a6;",
  "Call OI": "background:linear-gradient(180deg,#2a1420,#190d16);color:#fda4af;border-top:2px solid #f43f5e;",
  "PE - CE OI": "background:linear-gradient(180deg,#171b36,#0e1326);color:#a5b4fc;border-top:2px solid #6366f1;",
  "Volume": "background:linear-gradient(180deg,#0d2136,#091526);color:#7dd3fc;border-top:2px solid #0ea5e9;",
  "PE - CE OI Bar": "background:linear-gradient(180deg,#0f262e,#091820);color:#67e8f9;border-top:2px solid #06b6d4;",
  "PCR": "background:linear-gradient(180deg,#271f0f,#18130a);color:#fcd34d;border-top:2px solid #f59e0b;",
  "Future": "background:linear-gradient(180deg,#1b1733,#110f22);color:#c4b5fd;border-top:2px solid #8b5cf6;",
};
const DEFAULT_PE_CE_COLS = [
  { key: "time", grp: "Time", label: "Time", vis: true, w: 96 },
  { key: "put_oi", grp: "Put OI", label: "Total", vis: true, w: 84 },
  { key: "put_oi_day", grp: "Put OI", label: "Change (Day)", vis: true, w: 92 },
  { key: "put_oi_chg", grp: "Put OI", label: "Change", vis: true, w: 84 },
  { key: "put_oi_chg_pct", grp: "Put OI", label: "Change %", vis: true, w: 78 },
  { key: "call_oi", grp: "Call OI", label: "Total", vis: true, w: 84 },
  { key: "call_oi_day", grp: "Call OI", label: "Change (Day)", vis: true, w: 92 },
  { key: "call_oi_chg", grp: "Call OI", label: "Change", vis: true, w: 84 },
  { key: "call_oi_chg_pct", grp: "Call OI", label: "Change %", vis: true, w: 78 },
  { key: "sentiment", grp: "PE - CE OI", label: "Sentiment", vis: true, w: 84 },
  { key: "pe_ce_oi_diff", grp: "PE - CE OI", label: "Total", vis: true, w: 88 },
  { key: "pe_ce_day_diff", grp: "PE - CE OI", label: "Change (Day)", vis: true, w: 92 },
  { key: "pe_ce_oi_chg", grp: "PE - CE OI", label: "Change", vis: true, w: 88 },
  { key: "pe_ce_chg_pct", grp: "PE - CE OI", label: "Change %", vis: true, w: 78 },
  { key: "chg_dir", grp: "PE - CE OI", label: "Chg. Dir.", vis: true, w: 66 },
  { key: "put_vol", grp: "Volume", label: "Put", vis: true, w: 80 },
  { key: "call_vol", grp: "Volume", label: "Call", vis: true, w: 80 },
  { key: "pe_ce_vol_diff", grp: "Volume", label: "PE - CE", vis: true, w: 84 },
  { key: "cum_put_vol", grp: "Volume", label: "Cum. Put", vis: false, w: 86 },
  { key: "cum_call_vol", grp: "Volume", label: "Cum. Call", vis: false, w: 86 },
  { key: "cum_pe_ce_vol", grp: "Volume", label: "Cum. PE - CE", vis: false, w: 94 },
  { key: "bar_total", grp: "PE - CE OI Bar", label: "Total", vis: true, w: 105 },
  { key: "bar_day", grp: "PE - CE OI Bar", label: "Change (Day)", vis: false, w: 105 },
  { key: "bar_chg", grp: "PE - CE OI Bar", label: "Change", vis: true, w: 95 },
  { key: "pcr", grp: "PCR", label: "Total", vis: true, w: 62 },
  { key: "pcr_day", grp: "PCR", label: "Change (Day)", vis: false, w: 88 },
  { key: "pcr_chg", grp: "PCR", label: "Change", vis: false, w: 68 },
  { key: "fut_ltp", grp: "Future", label: "LTP", vis: true, w: 82 },
  { key: "fut_total_oi", grp: "Future", label: "Total OI", vis: false, w: 84 },
  { key: "fut_oi_day", grp: "Future", label: "OI Change (Day)", vis: false, w: 98 },
  { key: "fut_oi_chg", grp: "Future", label: "OI Change", vis: true, w: 84 },
  { key: "fut_sentiment", grp: "Future", label: "Sentiment", vis: true, w: 76 },
];
let peCeCols = (() => {
  try {
    const saved = JSON.parse(localStorage.getItem("azq_pece_cols_v3") || "null");
    if (Array.isArray(saved) && saved.length) {
      const map = Object.fromEntries(DEFAULT_PE_CE_COLS.map((c) => [c.key, c]));
      const merged = saved.filter((s) => map[s.key]).map((s) => ({ ...map[s.key], vis: s.vis !== false }));
      DEFAULT_PE_CE_COLS.forEach((c) => { if (!merged.some((m) => m.key === c.key)) merged.push({ ...c }); });
      return merged;
    }
  } catch (_) {}
  return DEFAULT_PE_CE_COLS.map((c) => ({ ...c }));
})();
let freezeCoreCols = true;
let peCeClusterMins = 0;
let dragColKey = null;

function savePeCeCols() {
  try { localStorage.setItem("azq_pece_cols_v3", JSON.stringify(peCeCols.map((c) => ({ key: c.key, vis: c.vis })))); } catch (_) {}
}

function fmtFutSent(code) {
  const c = String(code || "").trim().toUpperCase();
  if (c === "L") return `<span class="pill-bull" title="Long Buildup (Price ↑, OI ↑)">↗ L</span>`;
  if (c === "SC") return `<span class="pill-bull" title="Short Covering (Price ↑, OI ↓)">↑ SC</span>`;
  if (c === "S") return `<span class="pill-bear" title="Short Buildup (Price ↓, OI ↑)">↘ S</span>`;
  if (c === "LU") return `<span style="color:#fbbf24;font-weight:700;" title="Long Unwinding (Price ↓, OI ↓)">↓ LU</span>`;
  return `↔ ${c || "N/A"}`;
}

function fmtBuildup(txt) {
  const s = String(txt || "").trim().toLowerCase();
  if (s.includes("long buildup")) return `<span class="pill-bull" title="Long Buildup">↗ L</span>`;
  if (s.includes("short covering")) return `<span class="pill-bull" title="Short Covering">↑ SC</span>`;
  if (s.includes("short buildup")) return `<span class="pill-bear" title="Short Buildup">↘ S</span>`;
  if (s.includes("long unwinding")) return `<span style="color:#fbbf24;font-weight:700;" title="Long Unwinding">↓ LU</span>`;
  return `<span style="color:var(--muted);">↔ N/A</span>`;
}

function clusterPeCeSeries(series, mins) {
  if (!mins || mins <= 0 || !Array.isArray(series) || !series.length) return series || [];
  // Anchor buckets to 09:15 IST (555 mins) with whole-minute labels (no seconds)
  const asc = [...series].reverse();
  const buckets = new Map();
  const ANCHOR = 9 * 60 + 15;
  const fmtHM = (m) => `${String(Math.floor(m / 60)).padStart(2, "0")}:${String(m % 60).padStart(2, "0")}`;
  for (const r of asc) {
    const parts = String(r.time || "09:15:00").split(":");
    const hh = parseInt(parts[0] || "9", 10);
    const mm = parseInt(parts[1] || "15", 10);
    const totalM = hh * 60 + mm;
    const offset = Math.max(0, totalM - ANCHOR);
    const bM = ANCHOR + Math.floor(offset / mins) * mins;
    const endM = bM + mins;
    const bKey = mins > 1 ? `${fmtHM(bM)}–${fmtHM(endM)}` : fmtHM(bM);
    if (!buckets.has(bKey)) {
      buckets.set(bKey, { ...r, time: bKey });
    } else {
      const b = buckets.get(bKey);
      b.put_oi = r.put_oi;
      b.call_oi = r.call_oi;
      b.put_oi_day = r.put_oi_day;
      b.call_oi_day = r.call_oi_day;
      b.pe_ce_oi_diff = r.pe_ce_oi_diff;
      b.pcr = r.pcr;
      b.fut_ltp = r.fut_ltp;
      b.fut_total_oi = r.fut_total_oi;
      b.fut_oi_day = r.fut_oi_day;
      b.fut_sentiment = r.fut_sentiment;
      b.cum_put_vol = r.cum_put_vol;
      b.cum_call_vol = r.cum_call_vol;
      b.cum_pe_ce_vol = r.cum_pe_ce_vol;
      b.pe_ce_day_diff = r.pe_ce_day_diff;
      b.pcr_day = r.pcr_day;
      b.pcr_chg = r.pcr_chg;
      b.put_oi_chg = (b.put_oi_chg || 0) + (r.put_oi_chg || 0);
      b.call_oi_chg = (b.call_oi_chg || 0) + (r.call_oi_chg || 0);
      b.put_vol = (b.put_vol || 0) + (r.put_vol || 0);
      b.call_vol = (b.call_vol || 0) + (r.call_vol || 0);
      b.put_vol_chg = (b.put_vol_chg || 0) + (r.put_vol_chg || 0);
      b.call_vol_chg = (b.call_vol_chg || 0) + (r.call_vol_chg || 0);
      b.pe_ce_oi_chg = (b.pe_ce_oi_chg || 0) + (r.pe_ce_oi_chg || 0);
      b.pe_ce_vol_diff = (b.pe_ce_vol_diff || 0) + (r.pe_ce_vol_diff || 0);
      b.fut_oi_chg = (b.fut_oi_chg || 0) + (r.fut_oi_chg || 0);
    }
  }
  const out = Array.from(buckets.values()).map((b) => {
    b.put_oi_chg_pct = b.put_oi ? Number(((b.put_oi_chg / b.put_oi) * 100).toFixed(2)) : 0;
    b.call_oi_chg_pct = b.call_oi ? Number(((b.call_oi_chg / b.call_oi) * 100).toFixed(2)) : 0;
    b.pe_ce_chg_pct = b.pe_ce_oi_diff ? Number(((b.pe_ce_oi_chg / Math.max(1, Math.abs(b.pe_ce_oi_diff))) * 100).toFixed(2)) : 0;
    b.sentiment = (b.pe_ce_oi_chg || 0) >= 0 ? "Bullish" : "Bearish";
    return b;
  });
  return out.reverse();
}

function renderPeCeHeaderAndChecklist() {
  const checklist = document.getElementById("colsChecklist");
  if (checklist) {
    checklist.innerHTML = peCeCols.map((c) => `
      <label style="display:inline-flex;align-items:center;gap:4px;cursor:pointer;">
        <input type="checkbox" class="pece-col-cb" data-ckey="${c.key}" ${c.vis ? "checked" : ""} /> ${c.grp === "Time" ? c.label : `${c.grp}: ${c.label}`}
      </label>`).join("");
    checklist.querySelectorAll(".pece-col-cb").forEach((cb) => {
      cb.addEventListener("change", () => {
        const col = peCeCols.find((x) => x.key === cb.dataset.ckey);
        if (col) col.vis = cb.checked;
        savePeCeCols();
        if (latestChain) renderOverview(latestChain);
      });
    });
  }
  const visCols = peCeCols.filter((c) => c.vis);
  const groupRow = document.getElementById("peCeGroupRow");
  if (groupRow) {
    const groups = [];
    for (const c of visCols) {
      if (groups.length && groups[groups.length - 1].grp === c.grp) groups[groups.length - 1].span += 1;
      else groups.push({ grp: c.grp, span: 1 });
    }
    groupRow.innerHTML = groups.map((g) => `<th colspan="${g.span}" style="${GROUP_STYLES[g.grp] || ""}text-align:center;border-right:1px solid #1e293b;font-size:11px;letter-spacing:0.4px;text-transform:uppercase;padding:6px 4px;">${g.grp}</th>`).join("");
  }
  const headRow = document.getElementById("peCeHeadRow");
  if (!headRow) return;
  const r1H = groupRow && groupRow.offsetHeight ? groupRow.offsetHeight : 28;
  let leftPx = 0;
  headRow.innerHTML = visCols.map((c) => {
    const isFrozen = freezeCoreCols && CORE_FROZEN_KEYS.has(c.key);
    const stickyStyle = isFrozen
      ? `position:sticky;top:${r1H}px;left:${leftPx}px;z-index:11;background:#0c1322;min-width:${c.w}px;`
      : `position:sticky;top:${r1H}px;z-index:8;min-width:${c.w}px;background:#0f172a;`;
    if (isFrozen) leftPx += c.w;
    return `<th draggable="true" data-colkey="${c.key}" style="${stickyStyle}cursor:grab;border-bottom:1px solid #243047;" title="Drag to reorder column">${c.label}</th>`;
  }).join("");
  headRow.querySelectorAll("th[data-colkey]").forEach((th) => {
    th.addEventListener("dragstart", () => { dragColKey = th.dataset.colkey; });
    th.addEventListener("dragover", (e) => { e.preventDefault(); });
    th.addEventListener("drop", (e) => {
      e.preventDefault();
      const targetKey = th.dataset.colkey;
      if (!dragColKey || dragColKey === targetKey) return;
      const fromIdx = peCeCols.findIndex((x) => x.key === dragColKey);
      const toIdx = peCeCols.findIndex((x) => x.key === targetKey);
      if (fromIdx < 0 || toIdx < 0) return;
      const [moved] = peCeCols.splice(fromIdx, 1);
      peCeCols.splice(toIdx, 0, moved);
      dragColKey = null;
      savePeCeCols();
      if (latestChain) renderOverview(latestChain);
    });
  });
}

function renderPeCeChart(seriesRows) {
  const wrap = document.getElementById("peCeChartWrap");
  const el = document.getElementById("peCeChartEl");
  if (!wrap || !el || typeof LightweightCharts === "undefined") return;
  if (peCeViewMode === "table") {
    wrap.style.display = "none";
    return;
  }
  wrap.style.display = "block";
  el.innerHTML = "";
  if (window.AZQ_TZ) window.AZQ_TZ.syncBadges(currentSymbol);
  const localeOpts = window.AZQ_TZ ? window.AZQ_TZ.buildChartLocaleOpts(currentSymbol, false, false) : { timeScale: { timeVisible: true, borderColor: "#243047" } };
  const ch = LightweightCharts.createChart(el, {
    layout: { background: { color: "#0b0f17" }, textColor: "#cbd5e1" },
    grid: { vertLines: { color: "#1e293b" }, horzLines: { color: "#1e293b" } },
    ...localeOpts,
    leftPriceScale: { visible: true, borderColor: "#243047" },
    rightPriceScale: { visible: true, borderColor: "#243047" },
    height: 320,
  });
  const asc = [...seriesRows].reverse();
  const nowIst = new Date(Date.now() + 19800000);
  const y = nowIst.getUTCFullYear();
  const mo = nowIst.getUTCMonth();
  const d = nowIst.getUTCDate();
  const toTs = (tStr) => {
    const clean = String(tStr || "09:15").split("–")[0];
    const [h, m, s] = clean.split(":").map((x) => parseInt(x || "0", 10));
    return Math.floor((Date.UTC(y, mo, d, h, m, s || 0) - 19800000) / 1000);
  };
  const pts = asc.map((r) => ({ t: toTs(r.time), pe: r.put_oi, ce: r.call_oi, diff: r.pe_ce_oi_diff, fut: r.fut_ltp }))
    .filter((p, idx, arr) => idx === 0 || p.t > arr[idx - 1].t);
  const sPut = ch.addLineSeries({ color: "#ef4444", lineWidth: 2, priceScaleId: "right", title: "Put Total" });
  const sCall = ch.addLineSeries({ color: "#10b981", lineWidth: 2, priceScaleId: "right", title: "Call Total" });
  const sDiff = ch.addLineSeries({ color: "#a855f7", lineWidth: 2, priceScaleId: "right", title: "PE-CE" });
  const sFut = ch.addLineSeries({ color: "#cbd5e1", lineWidth: 1.5, lineStyle: 2, priceScaleId: "left", title: "Future LTP" });
  sPut.setData(pts.map((p) => ({ time: p.t, value: p.pe })));
  sCall.setData(pts.map((p) => ({ time: p.t, value: p.ce })));
  sDiff.setData(pts.map((p) => ({ time: p.t, value: p.diff })));
  sFut.setData(pts.map((p) => ({ time: p.t, value: p.fut })));
  ch.timeScale().fitContent();
  peCeChart = ch;
}

function renderOverview(data) {
  const badge = document.getElementById("sourceBadge");
  if (data.source === "kotak_neo_live") {
    badge.textContent = "LIVE: Market Feed";
    badge.className = "badge badge-live";
  } else {
    badge.textContent = "DEMO: Simulated";
    badge.className = "badge badge-demo";
  }
  document.getElementById("kpiSpot").textContent = `${Number(data.spot_price).toFixed(2)} / ${Number(data.synthetic_future).toFixed(2)}`;
  document.getElementById("kpiAtm").textContent = `${data.atm_strike} / ${data.max_pain_strike}`;
  document.getElementById("kpiCeOi").textContent = fmt(data.summary.total_ce_oi);
  document.getElementById("kpiPeOi").textContent = fmt(data.summary.total_pe_oi);
  document.getElementById("kpiPcr").textContent = `${Number(data.summary.pcr).toFixed(3)} / ${Number(data.atm_straddle_premium).toFixed(1)}`;
  document.getElementById("lastUpdated").textContent = `Updated: ${new Date(data.timestamp * 1000).toLocaleTimeString()}`;

  // 1. PE-CE Difference table & controls sync
  const bandEl = document.getElementById("strikeBandText");
  if (bandEl && data.rows && data.rows.length) {
    const ks = data.rows.map((x) => x.strike);
    bandEl.textContent = `(${Math.min(...ks)} - ${Math.max(...ks)})`;
  }
  const csSel = document.getElementById("customStrikeAdd");
  if (csSel && data.rows && data.rows.length) {
    csSel.innerHTML = `<option value="">+ Add Strike...</option>` + data.rows.map((x) => `<option value="${x.strike}">${x.strike}</option>`).join("");
  }
  const fixedSel = document.getElementById("fixedAtmSelect");
  if (fixedSel && data.rows && data.rows.length) {
    const targetAtm = fixedAtmStrike || data.atm_strike;
    fixedSel.innerHTML = data.rows.map((x) => `<option value="${x.strike}" ${x.strike === targetAtm ? "selected" : ""}>${x.strike}${x.strike === data.atm_strike ? " (Live ATM)" : ""}</option>`).join("");
  }
  const tblWrap = document.getElementById("peCeTableWrap");
  if (tblWrap) tblWrap.style.display = peCeViewMode === "chart" ? "none" : "block";

  renderPeCeHeaderAndChecklist();
  const seriesRows = clusterPeCeSeries(data.pe_ce_series || [], peCeClusterMins);
  renderPeCeChart(seriesRows);
  const cBadge = document.getElementById("peCeClusterBadge");
  if (cBadge) {
    if (peCeClusterMins > 0) {
      cBadge.style.display = "inline-block";
      cBadge.textContent = `${peCeClusterMins >= 60 ? "1h" : peCeClusterMins + "m"} Clustered · ${seriesRows.length} rows`;
    } else {
      cBadge.style.display = "none";
    }
  }
  if (peCeClusterMins > 0) {
    document.getElementById("lastUpdated").textContent = `Updated: ${new Date(data.timestamp * 1000).toLocaleTimeString()} · ${peCeClusterMins}m Cluster (${seriesRows.length} rows)`;
  }
  const maxBar = Math.max(1, ...seriesRows.map((x) => Math.abs(x.pe_ce_oi_diff || 0)));
  const maxDayBar = Math.max(1, ...seriesRows.map((x) => Math.abs(x.pe_ce_day_diff || (x.put_oi_day - x.call_oi_day) || 0)));
  const maxChgBar = Math.max(1, ...seriesRows.map((x) => Math.abs(x.pe_ce_oi_chg || 0)));
  const visCols = peCeCols.filter((c) => c.vis);
  document.getElementById("peCeBody").innerHTML = seriesRows.map((r) => {
    const dayDiff = r.pe_ce_day_diff ?? ((r.put_oi_day || 0) - (r.call_oi_day || 0));
    const pctTot = Math.min(100, Math.round((Math.abs(r.pe_ce_oi_diff || 0) / maxBar) * 90));
    const pctDay = Math.min(100, Math.round((Math.abs(dayDiff) / maxDayBar) * 90));
    const pctChg = Math.min(100, Math.round((Math.abs(r.pe_ce_oi_chg || 0) / maxChgBar) * 90));
    const sentCls = r.sentiment === "Bullish" ? "pill-bull" : "pill-bear";
    const dirArrow = (r.pe_ce_oi_chg || 0) >= 0 ? `<span class="pill-bull">↑</span>` : `<span class="pill-bear">↓</span>`;
    let leftPx = 0;
    const cells = visCols.map((c) => {
      const isFrozen = freezeCoreCols && CORE_FROZEN_KEYS.has(c.key);
      const st = isFrozen ? `position:sticky;left:${leftPx}px;z-index:4;background:#0f172a;` : "";
      if (isFrozen) leftPx += c.w;
      switch (c.key) {
        case "time": return `<td style="${st}">${r.time}</td>`;
        case "sentiment": return `<td style="${st}"><span class="${sentCls}" style="white-space:nowrap;display:inline-flex;align-items:center;gap:4px;">${r.sentiment === "Bullish" ? "▲ Bullish" : "▼ Bearish"}</span></td>`;
        case "pe_ce_oi_chg": return `<td style="${st}">${fmtDelta(r.pe_ce_oi_chg)}</td>`;
        case "put_oi": return `<td class="pe-text" style="${st}">${fmt(r.put_oi)}</td>`;
        case "call_oi": return `<td class="ce-text" style="${st}">${fmt(r.call_oi)}</td>`;
        case "put_oi_day": return `<td style="${st}">${fmt(r.put_oi_day)}</td>`;
        case "put_oi_chg": return `<td style="${st}">${fmtDelta(r.put_oi_chg)}</td>`;
        case "put_oi_chg_pct": return `<td style="${st}">${fmtPct(r.put_oi_chg_pct)}</td>`;
        case "call_oi_day": return `<td style="${st}">${fmt(r.call_oi_day)}</td>`;
        case "call_oi_chg": return `<td style="${st}">${fmtDelta(r.call_oi_chg)}</td>`;
        case "call_oi_chg_pct": return `<td style="${st}">${fmtPct(r.call_oi_chg_pct)}</td>`;
        case "put_vol": return `<td style="${st}">${fmt(r.put_vol)}</td>`;
        case "call_vol": return `<td style="${st}">${fmt(r.call_vol)}</td>`;
        case "pe_ce_vol_diff": return `<td style="${st}">${fmtDelta(r.pe_ce_vol_diff ?? ((r.put_vol || 0) - (r.call_vol || 0)))}</td>`;
        case "cum_put_vol": return `<td style="${st}">${fmt(r.cum_put_vol ?? r.put_vol)}</td>`;
        case "cum_call_vol": return `<td style="${st}">${fmt(r.cum_call_vol ?? r.call_vol)}</td>`;
        case "cum_pe_ce_vol": return `<td style="${st}">${fmtDelta(r.cum_pe_ce_vol ?? ((r.cum_put_vol || 0) - (r.cum_call_vol || 0)))}</td>`;
        case "pe_ce_oi_diff": return `<td style="${st}">${fmtDelta(r.pe_ce_oi_diff)}</td>`;
        case "pe_ce_day_diff": return `<td style="${st}">${fmtDelta(dayDiff)}</td>`;
        case "pe_ce_chg_pct": return `<td style="${st}">${fmtPct(r.pe_ce_chg_pct)}</td>`;
        case "chg_dir": return `<td style="${st}">${dirArrow}</td>`;
        case "bar_total": return `<td style="${st}"><div class="bar-wrap"><div class="${(r.pe_ce_oi_diff || 0) >= 0 ? "bar-pos" : "bar-neg"}" style="width:${pctTot}%"></div></div></td>`;
        case "bar_day": return `<td style="${st}"><div class="bar-wrap"><div class="${dayDiff >= 0 ? "bar-pos" : "bar-neg"}" style="width:${pctDay}%"></div></div></td>`;
        case "bar_chg": return `<td style="${st}"><div class="bar-wrap"><div class="${(r.pe_ce_oi_chg || 0) >= 0 ? "bar-pos" : "bar-neg"}" style="width:${pctChg}%"></div></div></td>`;
        case "pcr": return `<td style="${st}">${Number(r.pcr || 0).toFixed(2)}</td>`;
        case "pcr_day": return `<td style="${st}">${Number(r.pcr_day || 0).toFixed(2)}</td>`;
        case "pcr_chg": return `<td style="${st}">${Number(r.pcr_chg || 0).toFixed(2)}</td>`;
        case "fut_ltp": return `<td style="${st}">${Number(r.fut_ltp || 0).toFixed(2)}</td>`;
        case "fut_total_oi": return `<td style="${st}">${fmt(r.fut_total_oi || 1630000)}</td>`;
        case "fut_oi_day": return `<td style="${st}">${fmtDelta(r.fut_oi_day || 0)}</td>`;
        case "fut_oi_chg": return `<td style="${st}">${fmtDelta(r.fut_oi_chg || 0)}</td>`;
        case "fut_sentiment": return `<td style="${st}">${fmtFutSent(r.fut_sentiment)}</td>`;
        default: return `<td style="${st}">—</td>`;
      }
    }).join("");
    return `<tr>${cells}</tr>`;
  }).join("");

  // 2. Option Chain table
  document.getElementById("ocBody").innerHTML = data.rows.map((r) => {
    const isAtm = r.strike === data.atm_strike ? "atm-row" : "";
    const mp = r.strike === data.max_pain_strike ? " MP" : "";
    return `
      <tr class="${isAtm}">
        <td>${fmtBuildup(r.ce_buildup)}</td><td>${fmt(r.ce_volume)}</td><td>${fmtPct(r.ce_oi_chg_pct ?? 0)}</td><td>${fmtDelta(r.ce_oi_chg_30s)}</td>
        <td class="ce-text">${fmt(r.ce_oi)}</td><td>${r.ce_delta}</td><td>${fmtPct(r.ce_chg_pct)}</td><td>${Number(r.ce_ltp).toFixed(2)}</td>
        <td class="strike-cell">${r.strike}${isAtm ? " (ATM)" : ""}${mp}</td><td>${r.iv}%</td>
        <td>${Number(r.pe_ltp).toFixed(2)}</td><td>${fmtPct(r.pe_chg_pct)}</td><td>${r.pe_delta}</td><td class="pe-text">${fmt(r.pe_oi)}</td>
        <td>${fmtDelta(r.pe_oi_chg_30s)}</td><td>${fmtPct(r.pe_oi_chg_pct ?? 0)}</td><td>${fmt(r.pe_volume)}</td><td>${fmtBuildup(r.pe_buildup)}</td>
      </tr>`;
  }).join("");
  applyColumnToggles();
}

function applyColumnToggles() {
  // Handled dynamically by renderPeCeHeaderAndChecklist()
}
document.getElementById("colsBtn").addEventListener("click", () => {
  const d = document.getElementById("colsDrawer");
  d.style.display = d.style.display === "none" ? "block" : "none";
});
document.querySelectorAll(".pece-tf-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll(".pece-tf-btn").forEach((b) => (b.className = "btn btn-secondary pece-tf-btn"));
    btn.className = "btn btn-primary pece-tf-btn";
    peCeClusterMins = parseInt(btn.dataset.tf, 10) || 0;
    setLoading(true, peCeClusterMins > 0 ? `Clustering ${btn.textContent} intervals...` : "Switching to Live (Raw)...");
    setTimeout(() => {
      try { if (latestChain) renderOverview(latestChain); } finally { setLoading(false); }
    }, 100);
  });
});
document.querySelectorAll(".pece-view-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll(".pece-view-btn").forEach((b) => (b.className = "btn btn-secondary pece-view-btn"));
    btn.className = "btn btn-primary pece-view-btn";
    peCeViewMode = btn.dataset.mode;
    if (latestChain) renderOverview(latestChain);
  });
});
document.getElementById("strikeModeRangeBtn").addEventListener("click", () => {
  strikeMode = "range";
  document.getElementById("strikeModeRangeBtn").className = "btn btn-primary";
  document.getElementById("strikeModeCustomBtn").className = "btn btn-secondary";
  document.getElementById("rangeModeInfo").style.display = "inline-flex";
  document.getElementById("customStrikesBox").style.display = "none";
  refreshSuite();
});
document.getElementById("atmModeAutoBtn").addEventListener("click", () => {
  atmMode = "auto";
  document.getElementById("atmModeAutoBtn").className = "btn btn-primary";
  document.getElementById("atmModeFixedBtn").className = "btn btn-secondary";
  document.getElementById("fixedAtmSelect").style.display = "none";
  refreshSuite();
});
document.getElementById("atmModeFixedBtn").addEventListener("click", () => {
  atmMode = "fixed";
  if (!fixedAtmStrike && latestChain?.atm_strike) fixedAtmStrike = latestChain.atm_strike;
  document.getElementById("atmModeFixedBtn").className = "btn btn-primary";
  document.getElementById("atmModeAutoBtn").className = "btn btn-secondary";
  document.getElementById("fixedAtmSelect").style.display = "inline-block";
  refreshSuite();
});
document.getElementById("fixedAtmSelect").addEventListener("change", (e) => {
  fixedAtmStrike = parseInt(e.target.value, 10) || 0;
  refreshSuite();
});
document.getElementById("strikeModeCustomBtn").addEventListener("click", () => {
  strikeMode = "custom";
  document.getElementById("strikeModeCustomBtn").className = "btn btn-primary";
  document.getElementById("strikeModeRangeBtn").className = "btn btn-secondary";
  document.getElementById("rangeModeInfo").style.display = "none";
  document.getElementById("customStrikesBox").style.display = "inline-flex";
  if (!customStrikesList.length && latestChain?.atm_strike) {
    customStrikesList = [latestChain.atm_strike];
  }
  renderCustomStrikeChips();
  refreshSuite();
});
function renderCustomStrikeChips() {
  const box = document.getElementById("customStrikeChips");
  if (!box) return;
  box.innerHTML = customStrikesList.map((k) => `<span class="badge badge-demo" style="cursor:pointer;" onclick="window.removeCustomStrike(${k})">${k} ×</span>`).join("");
}
window.removeCustomStrike = (k) => {
  customStrikesList = customStrikesList.filter((x) => x !== k);
  renderCustomStrikeChips();
  refreshSuite();
};
document.getElementById("customStrikeAdd").addEventListener("change", (e) => {
  const val = parseInt(e.target.value, 10);
  if (val && !customStrikesList.includes(val)) {
    customStrikesList.push(val);
    renderCustomStrikeChips();
    refreshSuite();
  }
  e.target.value = "";
});
document.getElementById("freezeColsBtn").addEventListener("click", () => {
  freezeCoreCols = !freezeCoreCols;
  const btn = document.getElementById("freezeColsBtn");
  btn.textContent = freezeCoreCols ? "❄ Freeze Core: ON" : "❄ Freeze Core: OFF";
  btn.className = freezeCoreCols ? "btn btn-primary" : "btn btn-secondary";
  if (latestChain) renderOverview(latestChain);
});
document.getElementById("colsShowAllBtn").addEventListener("click", () => {
  peCeCols.forEach((c) => (c.vis = true));
  savePeCeCols();
  if (latestChain) renderOverview(latestChain);
});
document.getElementById("colsCoreOnlyBtn").addEventListener("click", () => {
  peCeCols.forEach((c) => (c.vis = CORE_FROZEN_KEYS.has(c.key) || c.key === "pe_ce_oi_diff" || c.key === "pcr"));
  savePeCeCols();
  if (latestChain) renderOverview(latestChain);
});
document.getElementById("colsResetBtn").addEventListener("click", () => {
  peCeCols = DEFAULT_PE_CE_COLS.map((c) => ({ ...c }));
  savePeCeCols();
  if (latestChain) renderOverview(latestChain);
});
function syncNumFmtUi() {
  const full = document.getElementById("colFullNums").checked;
  const btn = document.getElementById("numFmtBtn");
  btn.textContent = full ? "Format: Original" : "Format: Cr / L / K";
  btn.className = full ? "btn btn-primary" : "btn btn-secondary";
  if (latestChain) renderOverview(latestChain);
}
document.getElementById("colFullNums").addEventListener("change", syncNumFmtUi);
document.getElementById("numFmtBtn").addEventListener("click", () => {
  const cb = document.getElementById("colFullNums");
  cb.checked = !cb.checked;
  syncNumFmtUi();
});

function buildPresetLegs(preset) {
  if (!latestChain || !latestChain.rows.length) return [];
  const rows = latestChain.rows;
  const atm = latestChain.atm_strike;
  const step = currentSymbol === "BANKNIFTY" ? 100 : 50;
  const findRow = (k) => rows.find((r) => r.strike === k) || rows[Math.floor(rows.length / 2)];
  const rAtm = findRow(atm);
  const rUp1 = findRow(atm + step);
  const rUp2 = findRow(atm + 2 * step);
  const rDn1 = findRow(atm - step);
  const rDn2 = findRow(atm - 2 * step);

  if (preset === "short_straddle") return [
    { action: "SELL", strike: rAtm.strike, type: "CE", lots: 1, ltp: rAtm.ce_ltp, iv: rAtm.ce_iv },
    { action: "SELL", strike: rAtm.strike, type: "PE", lots: 1, ltp: rAtm.pe_ltp, iv: rAtm.pe_iv },
  ];
  if (preset === "short_strangle") return [
    { action: "SELL", strike: rUp1.strike, type: "CE", lots: 1, ltp: rUp1.ce_ltp, iv: rUp1.ce_iv },
    { action: "SELL", strike: rDn1.strike, type: "PE", lots: 1, ltp: rDn1.pe_ltp, iv: rDn1.pe_iv },
  ];
  if (preset === "iron_condor") return [
    { action: "SELL", strike: rUp1.strike, type: "CE", lots: 1, ltp: rUp1.ce_ltp, iv: rUp1.ce_iv },
    { action: "BUY", strike: rUp2.strike, type: "CE", lots: 1, ltp: rUp2.ce_ltp, iv: rUp2.ce_iv },
    { action: "SELL", strike: rDn1.strike, type: "PE", lots: 1, ltp: rDn1.pe_ltp, iv: rDn1.pe_iv },
    { action: "BUY", strike: rDn2.strike, type: "PE", lots: 1, ltp: rDn2.pe_ltp, iv: rDn2.pe_iv },
  ];
  if (preset === "iron_butterfly") return [
    { action: "SELL", strike: rAtm.strike, type: "CE", lots: 1, ltp: rAtm.ce_ltp, iv: rAtm.ce_iv },
    { action: "SELL", strike: rAtm.strike, type: "PE", lots: 1, ltp: rAtm.pe_ltp, iv: rAtm.pe_iv },
    { action: "BUY", strike: rUp2.strike, type: "CE", lots: 1, ltp: rUp2.ce_ltp, iv: rUp2.ce_iv },
    { action: "BUY", strike: rDn2.strike, type: "PE", lots: 1, ltp: rDn2.pe_ltp, iv: rDn2.pe_iv },
  ];
  if (preset === "bull_call") return [
    { action: "BUY", strike: rAtm.strike, type: "CE", lots: 1, ltp: rAtm.ce_ltp, iv: rAtm.ce_iv },
    { action: "SELL", strike: rUp2.strike, type: "CE", lots: 1, ltp: rUp2.ce_ltp, iv: rUp2.ce_iv },
  ];
  if (preset === "bear_put") return [
    { action: "BUY", strike: rAtm.strike, type: "PE", lots: 1, ltp: rAtm.pe_ltp, iv: rAtm.pe_iv },
    { action: "SELL", strike: rDn2.strike, type: "PE", lots: 1, ltp: rDn2.pe_ltp, iv: rDn2.pe_iv },
  ];
  return [
    { action: "SELL", strike: rUp1.strike, type: "CE", lots: 1, ltp: rUp1.ce_ltp, iv: rUp1.ce_iv },
    { action: "BUY", strike: rUp2.strike, type: "CE", lots: 1, ltp: rUp2.ce_ltp, iv: rUp2.ce_iv },
    { action: "SELL", strike: rDn1.strike, type: "PE", lots: 1, ltp: rDn1.pe_ltp, iv: rDn1.pe_iv },
  ];
}

function drawPayoffSvg(svgId, curve) {
  const svg = document.getElementById(svgId);
  if (!curve.length) return;
  const w = 500, h = 220, pad = 20;
  const vals = curve.flatMap((c) => [c.expiry_pnl, c.sim_pnl]);
  const minY = Math.min(...vals, -1000), maxY = Math.max(...vals, 1000);
  const spanY = Math.max(1, maxY - minY);
  const toX = (i) => pad + (i / (curve.length - 1)) * (w - 2 * pad);
  const toY = (v) => h - pad - ((v - minY) / spanY) * (h - 2 * pad);
  const zeroY = toY(0);
  const expPts = curve.map((c, i) => `${toX(i).toFixed(1)},${toY(c.expiry_pnl).toFixed(1)}`).join(" ");
  const simPts = curve.map((c, i) => `${toX(i).toFixed(1)},${toY(c.sim_pnl).toFixed(1)}`).join(" ");
  svg.innerHTML = `
    <line x1="${pad}" y1="${zeroY}" x2="${w - pad}" y2="${zeroY}" stroke="#475569" stroke-dasharray="4 3" />
    <polyline fill="none" stroke="#34d399" stroke-width="2.2" points="${expPts}" />
    <polyline fill="none" stroke="#60a5fa" stroke-width="1.8" stroke-dasharray="5 3" points="${simPts}" />`;
}

async function renderStrategy(simOverrideDte = null) {
  if (!latestChain) return;
  const legs = buildPresetLegs(activePreset);
  const res = await fetch(`${API_BASE}/api/v1/azq/suite/strategy/payoff`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      spot: latestChain.spot_price,
      legs,
      lot_size: latestChain.lot_size,
      dte_days: latestChain.dte_days,
      sim_dte_days: simOverrideDte,
    }),
  });
  const payoff = await res.json();
  document.getElementById("stratLegsBody").innerHTML = legs.map((l) => `
    <tr><td>${l.action}</td><td>${l.strike}</td><td>${l.type}</td><td>${l.lots}</td><td>${l.ltp}</td></tr>`).join("");
  document.getElementById("stratMetrics").innerHTML = `
    Max Profit: <strong class="delta-pos">₹${fmt(payoff.max_profit)}</strong> |
    Max Loss: <strong class="delta-neg">₹${fmt(payoff.max_loss)}</strong> |
    Breakevens: <strong>${payoff.breakevens.join(", ") || "—"}</strong><br/>
    Net Greeks → Δ: <strong>${payoff.net_greeks.delta}</strong> | Θ: <strong>${payoff.net_greeks.theta}</strong> |
    Γ: <strong>${payoff.net_greeks.gamma}</strong> | ν: <strong>${payoff.net_greeks.vega}</strong>`;
  drawPayoffSvg("payoffSvg", payoff.curve);
  return payoff;
}

async function renderSimulator() {
  const payoff = await renderStrategy(simDte);
  if (!payoff) return;
  document.getElementById("simDteLabel").textContent = `Sim DTE: ${simDte.toFixed(2)}d`;
  document.getElementById("simMetrics").textContent = `Preset: ${activePreset} | Expiry Max Profit: ₹${fmt(payoff.max_profit)} | Max Loss: ₹${fmt(payoff.max_loss)}`;
  drawPayoffSvg("simSvg", payoff.curve);
}

document.querySelectorAll(".strat-card").forEach((c) => {
  c.addEventListener("click", () => {
    document.querySelectorAll(".strat-card").forEach((x) => x.classList.remove("active"));
    c.classList.add("active");
    activePreset = c.dataset.preset;
    renderStrategy();
  });
});

document.querySelectorAll(".sim-btn").forEach((b) => {
  b.addEventListener("click", () => {
    simDte = Math.max(0.05, simDte - parseFloat(b.dataset.dte));
    renderSimulator();
  });
});

function drawLineSvg(labels, seriesList, height = 220) {
  const w = 720, pad = 28;
  const allVals = seriesList.flatMap((s) => s.values);
  if (!allVals.length) return "";
  const minY = Math.min(...allVals), maxY = Math.max(...allVals);
  const spanY = Math.max(1e-6, maxY - minY);
  const toX = (i, len) => pad + (i / Math.max(1, len - 1)) * (w - 2 * pad);
  const toY = (v) => height - pad - ((v - minY) / spanY) * (height - 2 * pad);
  const lines = seriesList.map((s) => {
    const pts = s.values.map((v, i) => `${toX(i, s.values.length).toFixed(1)},${toY(v).toFixed(1)}`).join(" ");
    return `<polyline fill="none" stroke="${s.color}" stroke-width="2.2" points="${pts}" />`;
  }).join("");
  const legend = seriesList.map((s) => `<span style="margin-right:14px;font-size:12px;color:${s.color};">● ${s.label}</span>`).join("");
  return `
    <div style="margin-bottom:6px;">${legend}
      <span style="float:right;font-size:11px;color:var(--muted);">Range: ${minY.toFixed(2)} – ${maxY.toFixed(2)}</span>
    </div>
    <svg viewBox="0 0 ${w} ${height}" style="width:100%;height:${height}px;background:#0b0f17;border-radius:6px;border:1px solid var(--border);">${lines}</svg>`;
}

function renderBarRow(val, maxVal, color) {
  const pct = Math.min(100, Math.round((Math.abs(val) / Math.max(1, maxVal)) * 100));
  return `<div style="background:#0b0f17;border-radius:4px;height:12px;width:100%;overflow:hidden;">
    <div style="height:12px;width:${pct}%;background:${color};"></div></div>`;
}

function renderLabVisual(data) {
  const header = `<div class="kpi-strip" style="padding:0 0 12px 0;">
    <div class="kpi"><span class="kpi-label">Symbol</span><span class="kpi-val">${data.symbol}</span></div>
    <div class="kpi"><span class="kpi-label">Spot</span><span class="kpi-val">${Number(data.spot_price).toFixed(2)}</span></div>
    <div class="kpi"><span class="kpi-label">ATM Strike</span><span class="kpi-val">${data.atm_strike}</span></div>
    <div class="kpi"><span class="kpi-label">PCR</span><span class="kpi-val">${Number(data.pcr).toFixed(3)}</span></div>
    <div class="kpi"><span class="kpi-label">Max Pain</span><span class="kpi-val">${data.max_pain_strike}</span></div>
  </div>`;

  if (data.tool === "pcr" && data.series && data.strikes) {
    const rev = [...data.series].reverse();
    const chart = drawLineSvg(rev.map((x) => x.time), [{ label: "Intraday PCR", color: "#60a5fa", values: rev.map((x) => Number(x.pcr)) }]);
    const rows = data.strikes.map((r) => `<tr>
      <td class="strike-cell">${r.strike}</td><td class="ce-text">${fmt(r.ce_oi)}</td>
      <td class="pe-text">${fmt(r.pe_oi)}</td><td><strong>${Number(r.strike_pcr).toFixed(2)}</strong></td>
    </tr>`).join("");
    return `${header}<div class="card" style="margin-bottom:12px;">${chart}</div>
      <table class="oi-table"><thead><tr><th>Strike</th><th>CE OI</th><th>PE OI</th><th>Strike PCR</th></tr></thead><tbody>${rows}</tbody></table>`;
  }

  if (data.strikes && data.strikes[0] && "ce_oi" in data.strikes[0] && !("straddle_ltp" in data.strikes[0])) {
    const maxOi = Math.max(1, ...data.strikes.flatMap((r) => [r.ce_oi, r.pe_oi]));
    const rows = data.strikes.map((r) => `<tr class="${r.strike === data.atm_strike ? "atm-row" : ""}">
      <td style="width:18%;">${renderBarRow(r.ce_oi, maxOi, "#ef4444")}</td>
      <td class="ce-text">${fmt(r.ce_oi)}</td><td>${fmtDelta(r.ce_oi_chg)}</td><td>${fmt(r.ce_volume)}</td>
      <td class="strike-cell">${r.strike}</td>
      <td>${fmt(r.pe_volume)}</td><td>${fmtDelta(r.pe_oi_chg)}</td><td class="pe-text">${fmt(r.pe_oi)}</td>
      <td style="width:18%;">${renderBarRow(r.pe_oi, maxOi, "#10b981")}</td>
    </tr>`).join("");
    return `${header}<table class="oi-table"><thead><tr>
      <th>CE Bar</th><th>CE OI</th><th>CE Δ30s</th><th>CE Vol</th><th>Strike</th><th>PE Vol</th><th>PE Δ30s</th><th>PE OI</th><th>PE Bar</th>
    </tr></thead><tbody>${rows}</tbody></table>`;
  }

  if (data.curve) {
    const chart = drawLineSvg(data.curve.map((c) => c.strike), [{ label: "Total Buyer Pain (₹ Cr)", color: "#f59e0b", values: data.curve.map((c) => Number(c.pain_cr)) }]);
    const maxPainVal = Math.max(1, ...data.curve.map((c) => c.pain_cr));
    const rows = data.curve.map((c) => `<tr class="${c.strike === data.max_pain_strike ? "atm-row" : ""}">
      <td class="strike-cell">${c.strike}${c.strike === data.max_pain_strike ? " (MAX PAIN)" : ""}</td>
      <td>₹${Number(c.pain_cr).toFixed(2)} Cr</td>
      <td style="width:45%;">${renderBarRow(c.pain_cr, maxPainVal, c.strike === data.max_pain_strike ? "#34d399" : "#f59e0b")}</td>
    </tr>`).join("");
    return `${header}<div class="card" style="margin-bottom:12px;">${chart}</div>
      <table class="oi-table"><thead><tr><th>Expiry Strike</th><th>Total Pain (₹ Cr)</th><th>Pain Curve</th></tr></thead><tbody>${rows}</tbody></table>`;
  }

  if (data.greeks) {
    const maxGex = Math.max(1, ...data.greeks.map((g) => Math.abs(g.net_gex_cr)));
    const rows = data.greeks.map((g) => `<tr class="${g.strike === data.atm_strike ? "atm-row" : ""}">
      <td class="strike-cell">${g.strike}</td>
      <td class="pe-text">${g.ce_gex_cr}</td><td class="ce-text">${g.pe_gex_cr}</td>
      <td>${fmtDelta(g.net_gex_cr)}</td>
      <td style="width:20%;">${renderBarRow(g.net_gex_cr, maxGex, g.net_gex_cr >= 0 ? "#10b981" : "#ef4444")}</td>
      <td>${g.ce_vega} / ${g.pe_vega}</td><td>${g.ce_theta} / ${g.pe_theta}</td>
    </tr>`).join("");
    return `${header}<table class="oi-table"><thead><tr>
      <th>Strike</th><th>CE GEX (Cr)</th><th>PE GEX (Cr)</th><th>Net GEX</th><th>GEX Bar</th><th>Vega (CE/PE)</th><th>Theta (CE/PE)</th>
    </tr></thead><tbody>${rows}</tbody></table>`;
  }

  if (data.iv_data) {
    const chart = drawLineSvg(data.iv_data.map((d) => d.strike), [
      { label: "CE IV %", color: "#f87171", values: data.iv_data.map((d) => Number(d.ce_iv)) },
      { label: "PE IV %", color: "#34d399", values: data.iv_data.map((d) => Number(d.pe_iv)) },
      { label: "HV %", color: "#94a3b8", values: data.iv_data.map((d) => Number(d.hv)) },
    ]);
    const rows = data.iv_data.map((d) => `<tr class="${d.strike === data.atm_strike ? "atm-row" : ""}">
      <td class="strike-cell">${d.strike}</td><td class="ce-text">${d.ce_iv}%</td><td class="pe-text">${d.pe_iv}%</td>
      <td><strong>${d.iv_mid}%</strong></td><td>${d.hv}%</td><td>${fmtDelta(d.iv_minus_hv)}</td>
    </tr>`).join("");
    return `${header}<div class="card" style="margin-bottom:12px;">${chart}</div>
      <table class="oi-table"><thead><tr><th>Strike</th><th>CE IV%</th><th>PE IV%</th><th>Mid IV%</th><th>HV%</th><th>IV − HV</th></tr></thead><tbody>${rows}</tbody></table>`;
  }

  if (data.straddle_series && data.strikes) {
    const chart = drawLineSvg(data.straddle_series.map((s) => s.time), [
      { label: "ATM Straddle Premium", color: "#60a5fa", values: data.straddle_series.map((s) => Number(s.straddle)) },
    ]);
    const rows = data.strikes.map((s) => `<tr class="${s.strike === data.atm_strike ? "atm-row" : ""}">
      <td class="strike-cell">${s.strike}</td><td><strong>${Number(s.straddle_ltp).toFixed(2)}</strong></td>
      <td>${s.ce_theta}</td><td>${s.pe_theta}</td><td class="ce-text">${fmt(s.ce_oi)}</td><td class="pe-text">${fmt(s.pe_oi)}</td>
    </tr>`).join("");
    return `${header}<div class="card" style="margin-bottom:12px;">${chart}</div>
      <table class="oi-table"><thead><tr><th>Strike</th><th>Straddle LTP</th><th>CE Theta</th><th>PE Theta</th><th>CE OI</th><th>PE OI</th></tr></thead><tbody>${rows}</tbody></table>`;
  }

  if (data.screener) {
    const rows = data.screener.map((s) => `<tr class="${s.strike === data.atm_strike ? "atm-row" : ""}">
      <td class="strike-cell">${s.strike}</td>
      <td><span class="${s.signal.includes("Crossover") ? "pill-bull" : "pill-bear"}">${s.signal}</span></td>
      <td>${s.ce_buildup}</td><td>${s.pe_buildup}</td><td><strong>${Number(s.strike_pcr).toFixed(2)}</strong></td>
    </tr>`).join("");
    return `${header}<table class="oi-table"><thead><tr><th>Strike</th><th>Signal</th><th>CE Buildup</th><th>PE Buildup</th><th>Strike PCR</th></tr></thead><tbody>${rows}</tbody></table>`;
  }

  return `${header}<div class="card">No data rows available.</div>`;
}

function renderFutureVisual(data) {
  const hdr = `<div class="kpi-strip" style="padding:0 0 12px 0;">
    <div class="kpi"><span class="kpi-label">Symbol</span><span class="kpi-val">${data.symbol}</span></div>
    <div class="kpi"><span class="kpi-label">Spot</span><span class="kpi-val">${Number(data.spot_price).toFixed(2)}</span></div>
    <div class="kpi"><span class="kpi-label">Future LTP</span><span class="kpi-val">${Number(data.future_ltp).toFixed(2)}</span></div>
    <div class="kpi"><span class="kpi-label">Basis (Fut − Spot)</span><span class="kpi-val">${fmtDelta(data.basis)}</span></div>
  </div>`;
  const cards = `<div class="strat-grid" style="margin-bottom:12px;">${data.items.map((it) => `
    <div class="strat-card" style="border-color:${it.chg_pct >= 0 ? "rgba(16,185,129,0.5)" : "rgba(239,68,68,0.5)"};">
      <div>${it.symbol} <span style="font-size:10px;color:var(--muted);">(${it.sector})</span></div>
      <div style="font-size:15px;margin:4px 0;">₹${Number(it.ltp).toFixed(2)}</div>
      <div>${fmtDelta(it.chg_pct)}% | OI ${fmtDelta(it.oi_chg_pct)}%</div>
    </div>`).join("")}</div>`;
  const rows = data.items.map((it) => `<tr>
    <td style="text-align:left;font-weight:700;">${it.symbol}</td><td style="text-align:left;">${it.sector}</td>
    <td>₹${Number(it.ltp).toFixed(2)}</td><td>${fmtDelta(it.chg_pct)}%</td><td>${fmtDelta(it.oi_chg_pct)}%</td>
    <td><span class="${it.chg_pct >= 0 ? "pill-bull" : "pill-bear"}">${it.buildup}</span></td>
  </tr>`).join("");
  return `${hdr}${cards}<table class="oi-table"><thead><tr><th>Symbol</th><th>Sector</th><th>LTP</th><th>Price Chg%</th><th>OI Chg%</th><th>Buildup</th></tr></thead><tbody>${rows}</tbody></table>`;
}

function renderAnalyseVisual(data) {
  const fd = data.fii_dii || {};
  const br = data.breadth || {};
  const hdr = `<div class="kpi-strip" style="padding:0 0 12px 0;">
    <div class="kpi"><span class="kpi-label">FII Net Cash</span><span class="kpi-val">${fmtDelta(fd.fii_net_cr)} Cr</span></div>
    <div class="kpi"><span class="kpi-label">DII Net Cash</span><span class="kpi-val">${fmtDelta(fd.dii_net_cr)} Cr</span></div>
    <div class="kpi"><span class="kpi-label">FII Index Fut</span><span class="kpi-val">${fmtDelta(fd.fii_index_fut_net_cr)} Cr</span></div>
    <div class="kpi"><span class="kpi-label">FII Index Opt</span><span class="kpi-val">${fmtDelta(fd.fii_index_opt_net_cr)} Cr</span></div>
    <div class="kpi"><span class="kpi-label">Advance / Decline</span><span class="kpi-val"><span class="pe-text">${br.advances}</span> / <span class="ce-text">${br.declines}</span></span></div>
  </div>`;
  const maxPts = Math.max(1, ...(data.contributors || []).map((c) => Math.abs(c.index_pts)));
  const rows = (data.contributors || []).map((c) => `<tr>
    <td style="text-align:left;font-weight:700;">${c.symbol}</td><td style="text-align:left;">${c.sector}</td>
    <td>${c.weight}%</td><td>${fmtDelta(c.chg_pct)}%</td><td>${fmtDelta(c.index_pts)} pts</td>
    <td style="width:24%;">${renderBarRow(c.index_pts, maxPts, c.index_pts >= 0 ? "#10b981" : "#ef4444")}</td>
  </tr>`).join("");
  return `${hdr}<table class="oi-table"><thead><tr><th>Stock</th><th>Sector</th><th>Weight</th><th>Chg%</th><th>Index Impact</th><th>Contribution Bar</th></tr></thead><tbody>${rows}</tbody></table>`;
}

document.querySelectorAll("[data-lab]").forEach((btn) => {
  btn.addEventListener("click", async () => {
    switchView("lab");
    document.getElementById("labTitle").textContent = `Options Lab — ${btn.textContent}`;
    const res = await fetch(`${API_BASE}/api/v1/azq/suite/options-lab/${btn.dataset.lab}?symbol=${currentSymbol}`);
    const data = await res.json();
    document.getElementById("labContent").innerHTML = renderLabVisual(data);
  });
});

document.querySelectorAll("[data-fut]").forEach((btn) => {
  btn.addEventListener("click", async () => {
    switchView("lab");
    document.getElementById("labTitle").textContent = `Future Lab — ${btn.textContent}`;
    const res = await fetch(`${API_BASE}/api/v1/azq/suite/future-lab/${btn.dataset.fut}?symbol=${currentSymbol}`);
    const data = await res.json();
    document.getElementById("labContent").innerHTML = renderFutureVisual(data);
  });
});

document.querySelectorAll("[data-ana]").forEach((btn) => {
  btn.addEventListener("click", async () => {
    switchView("lab");
    document.getElementById("labTitle").textContent = `Analyse — ${btn.textContent}`;
    const res = await fetch(`${API_BASE}/api/v1/azq/suite/analyse/${btn.dataset.ana}`);
    const data = await res.json();
    document.getElementById("labContent").innerHTML = renderAnalyseVisual(data);
  });
});

document.getElementById("loadPortfolioBtn").addEventListener("click", async () => {
  const out = document.getElementById("portfolioOut");
  out.textContent = "Fetching view-only Holdings, Positions, and Open Orders...";
  const [h, p, o] = await Promise.all([
    fetch(`${API_BASE}/api/v1/azq/portfolio/holdings`).then((r) => r.json()),
    fetch(`${API_BASE}/api/v1/azq/portfolio/positions`).then((r) => r.json()),
    fetch(`${API_BASE}/api/v1/azq/orders`).then((r) => r.json()),
  ]);
  const renderSection = (title, payload) => {
    if (payload.detail) return `<div class="card" style="margin-bottom:10px;"><h3>${title}</h3><span class="ce-text">${payload.detail}</span></div>`;
    const list = payload.data || [];
    if (!Array.isArray(list) || !list.length) return `<div class="card" style="margin-bottom:10px;"><h3>${title}</h3><span style="color:var(--muted);">No records found.</span></div>`;
    const cols = Object.keys(list[0]).slice(0, 7);
    return `<div class="card" style="margin-bottom:12px;"><h3>${title} (${list.length})</h3>
      <table class="oi-table"><thead><tr>${cols.map((c) => `<th>${c}</th>`).join("")}</tr></thead>
      <tbody>${list.map((row) => `<tr>${cols.map((c) => `<td>${row[c] ?? "—"}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`;
  };
  out.innerHTML = renderSection("Holdings (View-Only)", h) + renderSection("Positions (View-Only)", p) + renderSection("Open Orders (View-Only)", o);
});

document.getElementById("discoverOllamaBtn").addEventListener("click", async () => {
  const url = document.getElementById("aiLocalUrl").value.trim() || "http://127.0.0.1:11434";
  const res = await fetch(`${API_BASE}/api/v1/azq/suite/ai/models?ollama_url=${encodeURIComponent(url)}`);
  const d = await res.json();
  document.getElementById("ollamaStatus").textContent = d.ollama_running
    ? `Ollama online! Models: ${d.models.join(", ") || "none installed"}`
    : `Ollama offline (${d.error}). Start Ollama or choose a Cloud API-Key provider.`;
});

document.getElementById("runAiBtn").addEventListener("click", async () => {
  const out = document.getElementById("aiOutput");
  out.textContent = "Running AI analysis on live market snapshot...";
  const res = await fetch(`${API_BASE}/api/v1/azq/suite/ai/analyze`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      provider: document.getElementById("aiProvider").value,
      symbol: currentSymbol,
      model: document.getElementById("aiModel").value.trim(),
      api_key: document.getElementById("aiApiKey").value.trim(),
      local_url: document.getElementById("aiLocalUrl").value.trim(),
      user_question: document.getElementById("aiQuestion").value.trim(),
    }),
  });
  const d = await res.json();
  out.textContent = res.ok ? `[${d.provider} / ${d.model} | ${d.source}]\n\n${d.analysis}` : `Error: ${d.detail || JSON.stringify(d)}`;
});

function updateStateUi(marketClosed = false) {
  const btn = document.getElementById("stateBtn");
  const stopBtn = document.getElementById("stopBtn");
  if (stopBtn) {
    stopBtn.className = runState === "stopped" ? "state-btn state-stopped" : "btn btn-secondary";
  }
  if (runState === "stopped") {
    btn.className = "state-btn state-stopped";
    btn.textContent = "■ STOPPED";
  } else if (marketClosed) {
    btn.className = "state-btn state-paused";
    btn.textContent = "❚❚ MARKET CLOSED";
  } else if (runState === "running") {
    btn.className = "state-btn state-running";
    btn.textContent = "● RUNNING";
  } else if (runState === "paused") {
    btn.className = "state-btn state-paused";
    btn.textContent = "❚❚ PAUSED";
  }
}

document.getElementById("stateBtn").addEventListener("click", () => {
  runState = runState === "running" ? "paused" : "running";
  updateStateUi();
  if (runState === "running") refreshSuite();
});

document.getElementById("stopBtn").addEventListener("click", () => {
  runState = "stopped";
  updateStateUi();
});

function applyOiModePreset(mode) {
  oiMode = mode;
  document.getElementById("oiModeTotalBtn").className = mode === "total" ? "btn btn-primary" : "btn btn-secondary";
  document.getElementById("oiModeDayBtn").className = mode === "day" ? "btn btn-primary" : "btn btn-secondary";
  document.getElementById("oiModeAllBtn").className = mode === "all" ? "btn btn-primary" : "btn btn-secondary";
  const dayOnlyHide = new Set(["put_oi", "call_oi", "pe_ce_oi_diff", "bar_total", "fut_total_oi", "cum_put_vol", "cum_call_vol", "cum_pe_ce_vol"]);
  const totalOnlyHide = new Set(["put_oi_day", "call_oi_day", "pe_ce_day_diff", "bar_day", "pcr_day", "fut_oi_day"]);
  peCeCols.forEach((c) => {
    if (mode === "all") c.vis = true;
    else if (mode === "day") c.vis = !dayOnlyHide.has(c.key);
    else c.vis = !totalOnlyHide.has(c.key);
  });
  savePeCeCols();
  if (latestChain) renderOverview(latestChain);
}
document.getElementById("oiModeTotalBtn").addEventListener("click", () => applyOiModePreset("total"));
document.getElementById("oiModeDayBtn").addEventListener("click", () => applyOiModePreset("day"));
document.getElementById("oiModeAllBtn").addEventListener("click", () => applyOiModePreset("all"));

document.getElementById("symbolSelect").addEventListener("change", async (e) => {
  currentSymbol = e.target.value;
  await loadExpiries(currentSymbol);
  refreshSuite();
});

document.getElementById("expirySelect").addEventListener("change", (e) => {
  currentExpiry = e.target.value;
  refreshSuite();
});

document.getElementById("strikesSelect").addEventListener("change", (e) => {
  const parsed = parseInt(e.target.value, 10);
  currentStrikes = Number.isNaN(parsed) ? 21 : parsed;
  refreshSuite();
});

document.getElementById("intervalSelect").addEventListener("change", (e) => {
  pollMs = parseInt(e.target.value, 10) || 10000;
  remainingSec = Math.round(pollMs / 1000);
});

document.getElementById("refreshNowBtn").addEventListener("click", () => {
  remainingSec = Math.round(pollMs / 1000);
  refreshSuite();
});

async function loadMonitorLogs() {
  setLoading(true, "Loading API Monitor...");
  try {
    const [sumRes, logRes] = await Promise.all([
      fetch(`${API_BASE}/api/v1/azq/monitor/summary`),
      fetch(`${API_BASE}/api/v1/azq/monitor/logs?limit=40`),
    ]);
    const sumTxt = await sumRes.text();
    const logTxt = await logRes.text();
    if (!sumRes.ok) throw new Error(`Summary HTTP ${sumRes.status}: ${sumTxt.slice(0, 120)}`);
    if (!logRes.ok) throw new Error(`Logs HTTP ${logRes.status}: ${logTxt.slice(0, 120)}`);
    let sum, logData;
    try { sum = JSON.parse(sumTxt); } catch { throw new Error(`Invalid JSON from /monitor/summary (starts with: ${sumTxt.slice(0, 40)})`); }
    try { logData = JSON.parse(logTxt); } catch { throw new Error(`Invalid JSON from /monitor/logs (starts with: ${logTxt.slice(0, 40)})`); }
    const { logs } = logData;
    document.getElementById("monTotal").textContent = sum.total_logged;
    document.getElementById("monOkErr").innerHTML = `<span class="pe-text">${sum.success_count}</span> / <span class="ce-text">${sum.error_count}</span>`;
    document.getElementById("monLatency").textContent = `${sum.avg_latency_ms} ms`;
    document.getElementById("monSource").textContent = `${sum.data_source?.active || "kotak_neo"} (v${sum.version || "1.3.0"})`;
    document.getElementById("sourceToggleSelect").value = sum.data_source?.active || "kotak_neo";

    document.getElementById("monitorBody").innerHTML = (logs || []).map((l) => `
      <tr>
        <td style="text-align:left;">${new Date(l.ts).toLocaleTimeString()}</td>
        <td>${l.source}</td><td><strong>${l.method}</strong></td>
        <td style="text-align:left;max-width:340px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;" title="${l.url}">${l.url}</td>
        <td><span class="${l.ok ? "pill-bull" : "pill-bear"}">${l.status_code ?? "ERR"}</span></td>
        <td>${l.latency_ms} ms</td><td>${l.caller}</td>
        <td style="text-align:left;color:#f87171;">${l.error || "—"}</td>
      </tr>`).join("") || '<tr><td colspan="8" class="loading">No API calls logged yet.</td></tr>';

    try {
      const ipData = await fetch(`${API_BASE}/api/v1/azq/observability/ips`).then((r) => r.json());
      const rl = ipData.rate_limit || {};
      const enEl = document.getElementById("insObsEnabled");
      const maxEl = document.getElementById("insObsMax");
      const winEl = document.getElementById("insObsWin");
      if (enEl && document.activeElement !== enEl) enEl.checked = !!rl.enabled;
      if (maxEl && document.activeElement !== maxEl) maxEl.value = rl.max_requests ?? 120;
      if (winEl && document.activeElement !== winEl) winEl.value = rl.window_seconds ?? 60;
      const obsBody = document.getElementById("insObsBody");
      if (obsBody) {
        const rows = ipData.ips || [];
        obsBody.innerHTML = rows.length
          ? rows.map((r) => `<tr><td><code>${r.ip}</code></td><td><strong>${r.total_requests}</strong></td><td>${r.req_10s}/10s</td><td>${r.req_window}</td><td><strong>${r.freq_per_min}/min</strong></td><td class="${r.utilization_pct >= 80 ? "ce-text" : "pe-text"}">${r.utilization_pct}%</td><td class="${r.rate_limited_count > 0 ? "ce-text" : ""}">${r.rate_limited_count}</td><td>${r.avg_latency_ms} ms</td><td><code>${r.last_method} ${r.last_path}</code></td><td>${r.last_status}</td><td>${r.last_seen_ist}</td></tr>`).join("")
          : '<tr><td colspan="11" class="loading">No incoming IP traffic recorded yet.</td></tr>';
      }
    } catch (_) {}
  } catch (e) {
    document.getElementById("monitorBody").innerHTML = `<tr><td colspan="8" class="ce-text">${e.message}</td></tr>`;
  } finally {
    setLoading(false);
  }
}

document.getElementById("refreshMonitorBtn").addEventListener("click", loadMonitorLogs);
document.getElementById("saveSourceBtn").addEventListener("click", async () => {
  const active = document.getElementById("sourceToggleSelect").value;
  await fetch(`${API_BASE}/api/v1/azq/config/source`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ active }),
  });
  loadMonitorLogs();
});
document.getElementById("insApplyRlBtn")?.addEventListener("click", async () => {
  await fetch(`${API_BASE}/api/v1/azq/observability/rate-limit`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      enabled: document.getElementById("insObsEnabled")?.checked,
      max_requests: Number(document.getElementById("insObsMax")?.value || 120),
      window_seconds: Number(document.getElementById("insObsWin")?.value || 60),
    }),
  });
  loadMonitorLogs();
});
document.getElementById("insResetObsBtn")?.addEventListener("click", async () => {
  await fetch(`${API_BASE}/api/v1/azq/observability/reset`, { method: "POST" });
  loadMonitorLogs();
});

// Auth modal handlers
const authModal = document.getElementById("authModal");
const tabTokenBtn = document.getElementById("tabTokenBtn");
const tabTotpBtn = document.getElementById("tabTotpBtn");
const panelToken = document.getElementById("panelToken");
const panelTotp = document.getElementById("panelTotp");
let authMode = "token";

tabTokenBtn.addEventListener("click", () => {
  authMode = "token"; tabTokenBtn.className = "btn btn-primary"; tabTotpBtn.className = "btn btn-secondary";
  panelToken.style.display = "flex"; panelTotp.style.display = "none";
});
tabTotpBtn.addEventListener("click", () => {
  authMode = "totp"; tabTotpBtn.className = "btn btn-primary"; tabTokenBtn.className = "btn btn-secondary";
  panelTotp.style.display = "flex"; panelToken.style.display = "none";
});
document.getElementById("connectBtn").addEventListener("click", () => authModal.classList.remove("hidden"));
document.getElementById("closeModalBtn").addEventListener("click", () => authModal.classList.add("hidden"));
document.getElementById("authSubmitBtn").addEventListener("click", async () => {
  const msg = document.getElementById("authStatusMsg");
  try {
    if (authMode === "token") {
      const r = await fetch(`${API_BASE}/api/v1/azq/session/token-connect`, {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          auth_token: document.getElementById("inpAuthToken").value.trim(),
          sid: document.getElementById("inpSid").value.trim(),
          base_url: document.getElementById("inpBaseUrl").value.trim(),
        }),
      });
      if (!r.ok) throw new Error(await r.text());
    } else {
      const r1 = await fetch(`${API_BASE}/api/v1/azq/session/totp-login`, {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          consumer_key: document.getElementById("inpConsumerKey").value.trim(),
          mobile_number: document.getElementById("inpMobile").value.trim(),
          ucc: document.getElementById("inpUcc").value.trim(),
          totp: document.getElementById("inpTotp").value.trim(),
        }),
      });
      if (!r1.ok) throw new Error(await r1.text());
      const r2 = await fetch(`${API_BASE}/api/v1/azq/session/mpin-validate`, {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ mpin: document.getElementById("inpMpin").value.trim() }),
      });
      if (!r2.ok) throw new Error(await r2.text());
    }
    authModal.classList.add("hidden");
    refreshSuite();
  } catch (e) { msg.textContent = e.message; }
});

setInterval(() => {
  if (runState !== "running") {
    document.getElementById("countdown").textContent = runState.toUpperCase();
    return;
  }
  remainingSec -= 1;
  if (remainingSec <= 0) {
    remainingSec = Math.round(pollMs / 1000);
    refreshSuite();
  }
  document.getElementById("countdown").textContent = `Next: ${remainingSec}s`;
}, 1000);

const AZQ_LOGOS = [
  "/static/azq_logo_10.jpg",
  "/static/azq_logo_10_smooth.jpg",
  "/static/azq_logo_12.jpg",
  "/static/azq_logo_vector_1797523791069.jpg",
  "/static/azq_logo.jpg",
];
const brandBtn = document.getElementById("azqEmblemBtn");
if (brandBtn) {
  brandBtn.addEventListener("click", () => {
    const splash = document.getElementById("azqSplash");
    const img = document.getElementById("azqSplashImg");
    if (!splash || !img) return;
    splash.style.display = "flex";
    let idx = 0;
    img.src = AZQ_LOGOS[0];
    const cycle = setInterval(() => {
      idx += 1;
      if (idx < AZQ_LOGOS.length) {
        img.style.transform = "scale(1.06)";
        img.src = AZQ_LOGOS[idx];
        setTimeout(() => { img.style.transform = "scale(1)"; }, 120);
      } else {
        clearInterval(cycle);
        splash.style.display = "none";
        // Switch to default PE-CE Difference page & refresh
        currentView = "pe-ce";
        document.querySelectorAll(".nav-btn").forEach((b) => b.classList.toggle("active", b.dataset.view === "pe-ce"));
        document.querySelectorAll(".view-panel").forEach((p) => p.classList.toggle("active", p.id === "view-pe-ce"));
        refreshSuite();
      }
    }, 1050);
  });
}

function renderSymTzList() {
  const box = document.getElementById("symTzList");
  if (!box || !window.AZQ_TZ) return;
  const entries = Object.entries(window.AZQ_TZ.cfg.symbolOverrides || {});
  box.innerHTML = entries.length
    ? entries.map(([s, tz]) => `<span class="badge badge-demo" style="cursor:pointer;" onclick="window.removeSymTz('${s}')">${s}: ${window.AZQ_TZ.getShort(tz)} ×</span>`).join("")
    : `<span style="color:var(--muted);">No stock-specific overrides set (all symbols use Website Default).</span>`;
}
window.removeSymTz = (sym) => {
  window.AZQ_TZ.removeSymbolTz(sym);
  renderSymTzList();
  window.AZQ_TZ.syncBadges(currentSymbol);
  if (latestChain) renderOverview(latestChain);
  window.AZQ_CHART_STUDIO?.refreshTz?.();
};
document.getElementById("siteTzBtn")?.addEventListener("click", () => {
  const m = document.getElementById("siteSettingsModal");
  const defSel = document.getElementById("siteDefaultTzSelect");
  const symInp = document.getElementById("symTzSymbol");
  if (defSel) defSel.value = window.AZQ_TZ.cfg.defaultTz || "Asia/Kolkata";
  if (symInp) symInp.value = currentSymbol || "BANKNIFTY";
  renderSymTzList();
  m?.classList.remove("hidden");
});
document.getElementById("closeSiteSettingsBtn")?.addEventListener("click", () => {
  document.getElementById("siteSettingsModal")?.classList.add("hidden");
});
document.getElementById("siteDefaultTzSelect")?.addEventListener("change", (e) => {
  window.AZQ_TZ.setDefaultTz(e.target.value);
  window.AZQ_TZ.syncBadges(currentSymbol);
  if (latestChain) renderOverview(latestChain);
  window.AZQ_CHART_STUDIO?.refreshTz?.();
});
document.getElementById("symTzSaveBtn")?.addEventListener("click", () => {
  const sym = document.getElementById("symTzSymbol")?.value;
  const tz = document.getElementById("symTzSelect")?.value;
  if (sym && tz) {
    window.AZQ_TZ.setSymbolTz(sym, tz);
    renderSymTzList();
    window.AZQ_TZ.syncBadges(currentSymbol);
    if (latestChain) renderOverview(latestChain);
    window.AZQ_CHART_STUDIO?.refreshTz?.();
  }
});
document.getElementById("azqLogoBtn")?.addEventListener("click", () => {
  document.getElementById("azqLogoModal")?.classList.remove("hidden");
});
document.getElementById("closeAzqLogoBtn")?.addEventListener("click", () => {
  document.getElementById("azqLogoModal")?.classList.add("hidden");
});
document.getElementById("azqLogoModal")?.addEventListener("click", (e) => {
  if (e.target.id === "azqLogoModal") e.target.classList.add("hidden");
});
window.AZQ_TZ?.syncBadges(currentSymbol);

loadExpiries(currentSymbol).then(refreshSuite);
