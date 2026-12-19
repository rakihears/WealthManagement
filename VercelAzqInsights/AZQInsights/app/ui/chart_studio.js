/* TradingView Lightweight Charts Studio powered by CommonChartKit */
(function () {
  const BASE = window.location.protocol === "file:" ? "http://127.0.0.1:8011" : "";
  let mainChart = null;
  let subChart = null;
  let mainSeries = null;
  let volSeries = null;
  let overlaySeriesList = [];
  let subSeriesList = [];
  let activeOverlays = new Set(["ema20", "ema50"]);
  let activeDrawTool = "cursor";
  let drawCtrl = null;
  let lastCandles = [];
  let priceLines = [];
  let subHidden = false;
  let lastSourceLabel = "primary_feed";

  function ensureDrawCtrl() {
    if (!drawCtrl && window.AZQChartWidget) {
      drawCtrl = window.AZQChartWidget.createDrawingController({
        baseUrl: BASE,
        getSymbol: getSym,
        getMainChart: () => mainChart,
        getMainSeries: () => mainSeries,
        getCandles: () => lastCandles,
        getHudEl: () => document.getElementById("csHud"),
      });
    }
    return drawCtrl;
  }

  function ensureCharts() {
    const mainEl = document.getElementById("csMainChart");
    const subEl = document.getElementById("csSubChart");
    if (!mainEl || typeof LightweightCharts === "undefined") return false;
    const tf = document.getElementById("csTf")?.value || "5m";
    const isSec = ["1s", "5s", "15s", "30s"].includes(tf);
    const isDaily = ["1d", "1w", "1M", "3M", "6M", "1Y", "5Y"].includes(tf);
    const tzOpts = window.AZQ_TZ ? window.AZQ_TZ.buildChartLocaleOpts(getSym(), isSec, isDaily) : { timeScale: { timeVisible: true, secondsVisible: false, borderColor: "#243047" } };
    if (window.AZQ_TZ) window.AZQ_TZ.syncBadges(getSym());
    if (!mainChart) {
      const opts = {
        layout: { background: { color: "#0b0f17" }, textColor: "#cbd5e1" },
        grid: { vertLines: { color: "#1e293b" }, horzLines: { color: "#1e293b" } },
        crosshair: { mode: LightweightCharts.CrosshairMode.Normal },
        ...tzOpts,
        rightPriceScale: { borderColor: "#243047" },
      };
      mainChart = LightweightCharts.createChart(mainEl, { ...opts, height: 430 });
      subChart = LightweightCharts.createChart(subEl, { ...opts, height: 150 });
      let syncingRange = false;
      mainChart.timeScale().subscribeVisibleLogicalRangeChange((range) => {
        if (syncingRange || !range || !subChart) return;
        syncingRange = true;
        try { subChart.timeScale().setVisibleLogicalRange(range); } catch (_) {}
        syncingRange = false;
      });
      subChart.timeScale().subscribeVisibleLogicalRangeChange((range) => {
        if (syncingRange || !range || !mainChart) return;
        syncingRange = true;
        try { mainChart.timeScale().setVisibleLogicalRange(range); } catch (_) {}
        syncingRange = false;
      });
      let syncingCross = false;
      mainChart.subscribeCrosshairMove((param) => {
        if (syncingCross) return;
        syncingCross = true;
        const hud = document.getElementById("csHud");
        if (param && param.time !== undefined && mainSeries) {
          const bar = param.seriesData.get(mainSeries);
          if (bar) {
            if (bar.open !== undefined) {
              const chg = bar.close - bar.open;
              const pct = bar.open ? (chg / bar.open) * 100 : 0;
              const cls = chg >= 0 ? "#34d399" : "#f87171";
              hud.innerHTML = `<strong>${getSym()}</strong> [${lastSourceLabel}] | Candles: <strong>${lastCandles.length}</strong> | O: ${bar.open} H: ${bar.high} L: ${bar.low} C: <span style="color:${cls}">${bar.close} (${chg >= 0 ? "+" : ""}${chg.toFixed(2)} / ${pct.toFixed(2)}%)</span>`;
            } else if (bar.value !== undefined) {
              hud.innerHTML = `<strong>${getSym()}</strong> [${lastSourceLabel}] | Candles: <strong>${lastCandles.length}</strong> | Price: ${bar.value}`;
            }
          }
          if (subSeriesList[0] && typeof subChart.setCrosshairPosition === "function") {
            const subPt = subSeriesList[0].dataByIndex ? null : undefined;
            try { subChart.setCrosshairPosition(0, param.time, subSeriesList[0]); } catch (_) {}
          }
        } else if (typeof subChart.clearCrosshairPosition === "function") {
          try { subChart.clearCrosshairPosition(); } catch (_) {}
        }
        syncingCross = false;
      });
      subChart.subscribeCrosshairMove((param) => {
        if (syncingCross) return;
        syncingCross = true;
        if (param && param.time !== undefined && mainSeries && typeof mainChart.setCrosshairPosition === "function") {
          const bar = lastCandles.find((c) => c.time === param.time);
          if (bar) {
            try { mainChart.setCrosshairPosition(bar.close, param.time, mainSeries); } catch (_) {}
          }
        } else if (typeof mainChart.clearCrosshairPosition === "function") {
          try { mainChart.clearCrosshairPosition(); } catch (_) {}
        }
        syncingCross = false;
      });
      mainChart.subscribeClick(onChartClick);
      window.addEventListener("resize", () => {
        if (mainChart && mainEl.clientWidth > 0) mainChart.applyOptions({ width: mainEl.clientWidth });
        if (subChart && subEl.clientWidth > 0) subChart.applyOptions({ width: subEl.clientWidth });
      });
    }
    return true;
  }

  function syncMainHeight() {
    const mainEl = document.getElementById("csMainChart");
    const subEl = document.getElementById("csSubChart");
    const btn = document.getElementById("csToggleSubBtn");
    const h = subHidden ? 600 : 430;
    if (mainEl) mainEl.style.height = `${h}px`;
    if (mainChart && mainEl) {
      mainChart.applyOptions({ height: h });
      if (mainEl.clientWidth > 0) mainChart.resize(mainEl.clientWidth, h);
    }
    if (subEl) subEl.style.display = subHidden ? "none" : "block";
    if (btn) btn.textContent = subHidden ? "⤡ Show Subpane" : "⤢ Hide RSI / Expand";
  }

  function applyTimeScaleForTf(tf) {
    if (!mainChart) return;
    const isSec = ["1s", "5s", "15s", "30s"].includes(tf);
    const isDaily = ["1d", "1w", "1M", "3M", "6M", "1Y", "5Y"].includes(tf);
    const tzOpts = window.AZQ_TZ ? window.AZQ_TZ.buildChartLocaleOpts(getSym(), isSec, isDaily) : { timeScale: { timeVisible: !isDaily, secondsVisible: isSec } };
    if (window.AZQ_TZ) window.AZQ_TZ.syncBadges(getSym());
    mainChart.applyOptions(tzOpts);
    if (subChart) subChart.applyOptions(tzOpts);
  }
  window.AZQ_CHART_STUDIO = { refreshTz: () => applyTimeScaleForTf(document.getElementById("csTf")?.value || "5m") };

  function getSym() {
    const el = document.getElementById("symbolSelect");
    return el ? el.value : "BANKNIFTY";
  }

  function clearMainSeries() {
    if (mainSeries) { mainChart.removeSeries(mainSeries); mainSeries = null; }
    if (volSeries) { mainChart.removeSeries(volSeries); volSeries = null; }
    overlaySeriesList.forEach((s) => mainChart.removeSeries(s));
    overlaySeriesList = [];
    priceLines = [];
  }

  function clearSubSeries() {
    subSeriesList.forEach((s) => subChart.removeSeries(s));
    subSeriesList = [];
  }

  async function onChartClick(param) {
    const dc = ensureDrawCtrl();
    if (dc) return dc.handleClick(param);
  }

  async function loadDrawings() {
    const dc = ensureDrawCtrl();
    if (dc) return dc.renderDrawings();
  }

  async function runScriptOnChart(code, times) {
    const sym = getSym();
    const tf = document.getElementById("csTf").value;
    const res = await fetch(`${BASE}/api/v1/azq/chart/indicators/run`, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ symbol: sym, timeframe: tf, code }),
    });
    const out = await res.json();
    if (!res.ok) throw new Error(out.detail || "Script error");
    for (const p of out.plots || []) {
      const target = p.overlay ? mainChart : subChart;
      const line = target.addLineSeries({ color: p.color || "#38bdf8", lineWidth: 1.8, priceLineVisible: false, title: p.title });
      const data = p.data.map((v, idx) => (v !== null && v !== undefined && times[idx] ? { time: times[idx], value: Number(v) } : null)).filter(Boolean);
      line.setData(data);
      if (p.overlay) overlaySeriesList.push(line);
      else subSeriesList.push(line);
    }
    for (const h of out.hlines || []) {
      if (subSeriesList[0]) subSeriesList[0].createPriceLine({ price: h.yAxis, color: h.color || "#64748b", lineStyle: 2, title: h.name });
    }
  }

  async function loadChart() {
    if (!ensureCharts()) return;
    const sym = getSym();
    const tf = document.getElementById("csTf").value;
    const style = document.getElementById("csStyle").value;
    const scale = document.getElementById("csScale").value;
    const subId = document.getElementById("csSubpane").value;
    const srcEl = document.getElementById("csSource");
    const srcParam = srcEl ? srcEl.value : "primary_feed";

    applyTimeScaleForTf(tf);

    const scaleMode = scale === "log" ? LightweightCharts.PriceScaleMode.Logarithmic
      : scale === "pct" ? LightweightCharts.PriceScaleMode.Percentage
      : LightweightCharts.PriceScaleMode.Normal;
    mainChart.priceScale("right").applyOptions({ mode: scaleMode });

    const reqBars = ["1d", "1w", "1M", "1m"].includes(tf) ? 750 : 300;
    const data = await fetch(`${BASE}/api/v1/azq/chart/candles?symbol=${sym}&timeframe=${tf}&bars=${reqBars}&style=${style}&source=${encodeURIComponent(srcParam)}`).then((r) => r.json());
    lastCandles = data.candles || [];
    lastSourceLabel = data.source || srcParam;
    const hud = document.getElementById("csHud");
    if (hud && lastCandles.length) {
      const last = lastCandles[lastCandles.length - 1];
      hud.innerHTML = `<strong>${sym}</strong> [${lastSourceLabel}] | ${tf} | ${lastCandles.length} bars | Last: ${last.close}`;
    }
    const times = lastCandles.map((c) => c.time);

    clearMainSeries();
    clearSubSeries();

    if (style === "line") {
      mainSeries = mainChart.addLineSeries({ color: "#38bdf8", lineWidth: 2 });
      mainSeries.setData(lastCandles.map((c) => ({ time: c.time, value: c.close })));
    } else if (style === "area") {
      mainSeries = mainChart.addAreaSeries({ lineColor: "#38bdf8", topColor: "rgba(56,189,248,0.35)", bottomColor: "rgba(56,189,248,0.02)" });
      mainSeries.setData(lastCandles.map((c) => ({ time: c.time, value: c.close })));
    } else if (style === "bar") {
      mainSeries = mainChart.addBarSeries({ upColor: "#10b981", downColor: "#ef4444" });
      mainSeries.setData(lastCandles);
    } else if (style === "hollow") {
      mainSeries = mainChart.addCandlestickSeries({ upColor: "transparent", downColor: "#ef4444", borderUpColor: "#10b981", borderDownColor: "#ef4444", wickUpColor: "#10b981", wickDownColor: "#ef4444" });
      mainSeries.setData(lastCandles);
    } else {
      mainSeries = mainChart.addCandlestickSeries({ upColor: "#10b981", downColor: "#ef4444", borderVisible: false, wickUpColor: "#10b981", wickDownColor: "#ef4444" });
      mainSeries.setData(lastCandles);
    }

    volSeries = mainChart.addHistogramSeries({ priceFormat: { type: "volume" }, priceScaleId: "" });
    volSeries.priceScale().applyOptions({ scaleMargins: { top: 0.82, bottom: 0 } });
    volSeries.setData(lastCandles.map((c) => ({ time: c.time, value: c.volume, color: c.close >= c.open ? "rgba(16,185,129,0.28)" : "rgba(239,68,68,0.28)" })));

    // Built-in default overlays
    const ovMap = {
      intraday_5_8_13_21: "plot(ta.ema(close,5),title='EMA 5',color='#22c55e',overlay=True)\nplot(ta.ema(close,8),title='EMA 8',color='#f59e0b',overlay=True)\nplot(ta.ema(close,13),title='EMA 13',color='#eab308',overlay=True)\nplot(ta.ema(close,21),title='EMA 21',color='#ef4444',overlay=True)\nplot(ta.vwap(),title='VWAP',color='#38bdf8',overlay=True)",
      swing_21_34_55_89_200: "plot(ta.ema(close,21),title='21 EMA',color='#22c55e',overlay=True)\nplot(ta.ema(close,34),title='34 EMA',color='#f97316',overlay=True)\nplot(ta.ema(close,55),title='55 EMA',color='#eab308',overlay=True)\nplot(ta.ema(close,89),title='89 EMA',color='#ef4444',overlay=True)\nplot(ta.ema(close,200),title='200 EMA',color='#3b82f6',overlay=True)",
      smc_order_blocks: "b_ob, s_ob = ta.smc_ob(10)\nr, s = ta.sr_levels(20)\nplot(b_ob,title='Bullish OB',color='#10b981',overlay=True)\nplot(s_ob,title='Bearish OB',color='#ef4444',overlay=True)\nplot(r,title='Res 20P',color='#f59e0b',overlay=True)\nplot(s,title='Sup 20P',color='#38bdf8',overlay=True)",
      ema20: "plot(ta.ema(close, 20), title='EMA 20', color='#38bdf8', overlay=True)",
      ema50: "plot(ta.ema(close, 50), title='EMA 50', color='#a855f7', overlay=True)",
      ema200: "plot(ta.ema(close, 200), title='EMA 200', color='#f59e0b', overlay=True)",
      vwap_line: "plot(ta.vwap(), title='VWAP', color='#fbbf24', overlay=True)",
      supertrend_10_3: "st, d = ta.supertrend(10, 3.0)\nplot(st, title='SuperTrend', color='#10b981', overlay=True)",
      atr_channel: "b=ta.ema(close,20);a=ta.atr(14)\nplot([round(x+2*y,2) if x and y else None for x,y in zip(b,a)], title='ATR+', color='#ef4444', overlay=True)\nplot([round(x-2*y,2) if x and y else None for x,y in zip(b,a)], title='ATR-', color='#10b981', overlay=True)",
    };
    for (const key of activeOverlays) {
      if (key === "pivots" && data.pivots) {
        Object.entries(data.pivots).forEach(([k, v]) => {
          priceLines.push(mainSeries.createPriceLine({ price: v, color: k === "PP" ? "#eab308" : "#64748b", lineStyle: 2, title: k }));
        });
      } else if (ovMap[key]) {
        await runScriptOnChart(ovMap[key], times);
      }
    }

    // Subpane oscillator
    if (subId === "none") {
      subHidden = true;
    }
    syncMainHeight();
    if (!subHidden && subId !== "none") {
      const inds = await fetch(`${BASE}/api/v1/azq/chart/indicators`).then((r) => r.json());
      const found = inds.find((x) => x.id === subId);
      if (found) await runScriptOnChart(found.code, times);
    }

    await loadDrawings();
    if (lastCandles.length) {
      const b = lastCandles[lastCandles.length - 1];
      const hud = document.getElementById("csHud");
      if (hud) {
        const chg = b.close - b.open;
        const pct = b.open ? (chg / b.open) * 100 : 0;
        const cls = chg >= 0 ? "#34d399" : "#f87171";
        hud.innerHTML = `<strong>${getSym()}</strong> [${lastSourceLabel}] | Candles: <strong>${lastCandles.length}</strong> | O: ${b.open} H: ${b.high} L: ${b.low} C: <span style="color:${cls}">${b.close} (${chg >= 0 ? "+" : ""}${chg.toFixed(2)} / ${pct.toFixed(2)}%)</span>`;
      }
    }
    mainChart.timeScale().fitContent();
    loadDerivativesStrip();
  }

  async function loadDerivativesStrip() {
    const bar = document.getElementById("csDerivativesBar");
    if (!bar) return;
    try {
      const ov = await fetch(`${BASE}/api/v1/azq/suite/overview?symbol=${getSym()}&strikes=11`).then((r) => r.json());
      const atmRow = (ov.rows || []).find((r) => r.strike === ov.atm_strike) || (ov.rows || [])[0] || {};
      const ceIntr = Math.max(0, (ov.spot_price || 0) - (ov.atm_strike || 0)).toFixed(2);
      const peIntr = Math.max(0, (ov.atm_strike || 0) - (ov.spot_price || 0)).toFixed(2);
      const spreadDiff = (atmRow.ce_ltp || 0) - (atmRow.pe_ltp || 0);
      bar.innerHTML = `
        <span><strong>Spot:</strong> ${ov.spot_price}</span>
        <span><strong>Syn Fut:</strong> ${ov.synthetic_future}</span>
        <span><strong>ATM / Max Pain:</strong> ${ov.atm_strike} / ${ov.max_pain_strike}</span>
        <span><strong>PCR:</strong> ${ov.summary?.pcr}</span>
        <span><strong>ATM Straddle:</strong> ${ov.atm_straddle}</span>
        <span><strong>Intrinsic (CE/PE):</strong> ${ceIntr} / ${peIntr}</span>
        <span><strong>ATM CE-PE Spread:</strong> ${spreadDiff.toFixed(2)}</span>
      `;
    } catch {
      bar.textContent = "Derivatives strip unavailable.";
    }
  }

  async function renderMultiLayout(layout) {
    const grid = document.getElementById("csMultiGrid");
    const single = document.getElementById("csSingleWrap");
    if (!grid || !single) return;
    if (layout === "1x1") {
      grid.style.display = "none";
      single.style.display = "flex";
      loadChart();
      return;
    }
    single.style.display = "none";
    grid.style.display = "grid";
    grid.style.gridTemplateColumns = "1fr 1fr";
    const panes = layout === "2x1"
      ? [{ sym: getSym(), tf: "15m" }, { sym: getSym(), tf: "1d" }]
      : [{ sym: "BANKNIFTY", tf: "15m" }, { sym: "BANKNIFTY", tf: "1d" }, { sym: "NIFTY", tf: "15m" }, { sym: "FINNIFTY", tf: "15m" }];
    grid.innerHTML = panes.map((p, i) => `
      <div class="card" style="padding:8px;">
        <div style="font-size:12px;font-weight:700;margin-bottom:4px;color:#93c5fd;">${p.sym} · ${p.tf}</div>
        <div id="csPane_${i}" style="height:260px;background:#0b0f17;"></div>
      </div>`).join("");
    for (let i = 0; i < panes.length; i++) {
      const p = panes[i];
      const el = document.getElementById(`csPane_${i}`);
      const pTzOpts = window.AZQ_TZ ? window.AZQ_TZ.buildChartLocaleOpts(p.sym, false, p.tf === "1d") : { timeScale: { timeVisible: p.tf !== "1d", borderColor: "#243047" } };
      const ch = LightweightCharts.createChart(el, {
        layout: { background: { color: "#0b0f17" }, textColor: "#cbd5e1" },
        grid: { vertLines: { color: "#1e293b" }, horzLines: { color: "#1e293b" } },
        ...pTzOpts,
        height: 260,
      });
      const res = await fetch(`${BASE}/api/v1/azq/chart/candles?symbol=${p.sym}&timeframe=${p.tf}&bars=180`).then((r) => r.json());
      const s = ch.addCandlestickSeries({ upColor: "#10b981", downColor: "#ef4444", borderVisible: false, wickUpColor: "#10b981", wickDownColor: "#ef4444" });
      s.setData(res.candles || []);
      ch.timeScale().fitContent();
    }
  }

  if (window.AZQChartWidget) {
    window.AZQChartWidget.initGroupedMenu("csIndMenuBtn", "csIndMenu");
  }
  const updateIndMenuBadge = () => {
    const btn = document.getElementById("csIndMenuBtn");
    if (btn) btn.textContent = `📊 Indicators (${activeOverlays.size}) ▾`;
  };
  document.querySelectorAll(".cs-ov-chk").forEach((chk) => {
    chk.checked = activeOverlays.has(chk.dataset.ov);
    chk.addEventListener("change", () => {
      if (chk.checked) activeOverlays.add(chk.dataset.ov);
      else activeOverlays.delete(chk.dataset.ov);
      updateIndMenuBadge();
      loadChart();
    });
  });
  updateIndMenuBadge();

  document.querySelectorAll(".cs-draw-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      activeDrawTool = btn.dataset.draw;
      const dc = ensureDrawCtrl();
      if (dc) dc.setTool(activeDrawTool);
      document.querySelectorAll(".cs-draw-btn").forEach((b) => (b.className = "btn btn-secondary cs-draw-btn"));
      btn.className = "btn btn-primary cs-draw-btn";
    });
  });

  document.getElementById("csClearDrawBtn").addEventListener("click", async () => {
    const dc = ensureDrawCtrl();
    if (dc) await dc.clearAll();
    else await fetch(`${BASE}/api/v1/azq/chart/drawings/${getSym()}`, { method: "DELETE" });
    loadChart();
  });

  ["csTf", "csStyle", "csScale"].forEach((id) => document.getElementById(id).addEventListener("change", loadChart));
  document.getElementById("csSubpane").addEventListener("change", () => {
    subHidden = document.getElementById("csSubpane").value === "none";
    loadChart();
  });
  const srcSelect = document.getElementById("csSource");
  if (srcSelect) {
    fetch(`${BASE}/api/v1/azq/config/chart-source`).then((r) => r.json()).then((cfg) => {
      if (cfg && cfg.active) srcSelect.value = cfg.active;
    }).catch(() => {});
    srcSelect.addEventListener("change", async () => {
      await fetch(`${BASE}/api/v1/azq/config/chart-source`, {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ active: srcSelect.value }),
      }).catch(() => {});
      loadChart();
    });
  }
  const toggleSubBtn = document.getElementById("csToggleSubBtn");
  function toggleSubPane() {
    subHidden = !subHidden;
    if (!subHidden && document.getElementById("csSubpane").value === "none") {
      document.getElementById("csSubpane").value = "rsi_ma";
      loadChart();
      return;
    }
    syncMainHeight();
  }
  if (toggleSubBtn) toggleSubBtn.addEventListener("click", toggleSubPane);
  const mainChartEl = document.getElementById("csMainChart");
  if (mainChartEl) mainChartEl.addEventListener("dblclick", toggleSubPane, true);
  const fsBtn = document.getElementById("csFullscreenBtn");
  if (fsBtn) {
    fsBtn.addEventListener("click", () => {
      const sec = document.getElementById("view-chart-studio");
      if (!document.fullscreenElement && sec?.requestFullscreen) sec.requestFullscreen();
      else if (document.fullscreenElement && document.exitFullscreen) document.exitFullscreen();
    });
  }
  const layoutSel = document.getElementById("csLayout");
  if (layoutSel) layoutSel.addEventListener("change", () => renderMultiLayout(layoutSel.value));
  document.getElementById("csFitBtn").addEventListener("click", () => mainChart && mainChart.timeScale().fitContent());

  const codeEl = document.getElementById("csIndCode");
  const lineNumsEl = document.getElementById("csLineNums");
  function updateLineNumbers() {
    if (!codeEl || !lineNumsEl) return;
    const count = (codeEl.value || "").split("\n").length;
    lineNumsEl.textContent = Array.from({ length: count }, (_, i) => i + 1).join("\n");
  }
  if (codeEl) {
    codeEl.addEventListener("input", updateLineNumbers);
    codeEl.addEventListener("scroll", () => { if (lineNumsEl) lineNumsEl.scrollTop = codeEl.scrollTop; });
    codeEl.addEventListener("keydown", (e) => {
      if (e.key === "Tab") {
        e.preventDefault();
        const s = codeEl.selectionStart, end = codeEl.selectionEnd;
        codeEl.value = codeEl.value.substring(0, s) + "  " + codeEl.value.substring(end);
        codeEl.selectionStart = codeEl.selectionEnd = s + 2;
        updateLineNumbers();
      } else if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) {
        e.preventDefault();
        document.getElementById("csRunIndBtn").click();
      }
    });
    updateLineNumbers();
  }
  document.querySelectorAll(".cs-snip-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      if (!codeEl) return;
      const snip = btn.dataset.snip || "";
      codeEl.value = codeEl.value.trimEnd() + (codeEl.value.trim() ? "\n" : "") + snip;
      updateLineNumbers();
      codeEl.focus();
    });
  });

  const indModal = document.getElementById("csIndModal");
  document.getElementById("csOpenStudioBtn").addEventListener("click", async () => {
    indModal.classList.remove("hidden");
    const inds = await fetch(`${BASE}/api/v1/azq/chart/indicators`).then((r) => r.json());
    const chips = document.getElementById("csPresetChips");
    chips.innerHTML = inds.map((it) => `<button class="btn btn-secondary" data-pid="${it.id}">${it.name}</button>`).join("");
    chips.querySelectorAll("button").forEach((b) => {
      b.addEventListener("click", () => {
        const item = inds.find((x) => x.id === b.dataset.pid);
        if (!item) return;
        document.getElementById("csIndId").value = item.id;
        document.getElementById("csIndName").value = item.name;
        document.getElementById("csIndCode").value = item.code;
        updateLineNumbers();
      });
    });
  });
  document.getElementById("csCloseIndBtn").addEventListener("click", () => indModal.classList.add("hidden"));
  document.getElementById("csRunIndBtn").addEventListener("click", async () => {
    try {
      await runScriptOnChart(document.getElementById("csIndCode").value, lastCandles.map((c) => c.time));
      document.getElementById("csIndMsg").textContent = "Applied to chart!";
    } catch (e) { document.getElementById("csIndMsg").textContent = e.message; }
  });
  document.getElementById("csSaveIndBtn").addEventListener("click", async () => {
    await fetch(`${BASE}/api/v1/azq/chart/indicators`, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        id: document.getElementById("csIndId").value.trim(),
        name: document.getElementById("csIndName").value.trim(),
        code: document.getElementById("csIndCode").value,
        enabled: true,
      }),
    });
    indModal.classList.add("hidden");
    loadChart();
  });

  let tickTimer = null;

  async function pollChartTick() {
    const viewEl = document.getElementById("view-chart-studio");
    if (!viewEl || !viewEl.classList.contains("active") || !mainSeries || !lastCandles.length) return;
    if (typeof runState !== "undefined" && runState === "stopped") return;
    const sym = getSym();
    const tf = document.getElementById("csTf").value;
    const style = document.getElementById("csStyle").value;
    const srcEl = document.getElementById("csSource");
    const srcParam = srcEl ? srcEl.value : "primary_feed";
    try {
      const res = await fetch(`${BASE}/api/v1/azq/chart/tick?symbol=${sym}&timeframe=${tf}&style=${style}&source=${encodeURIComponent(srcParam)}`).then((r) => r.json());
      const bar = res.bar;
      if (!bar || !bar.time) return;
      const lastPrev = lastCandles[lastCandles.length - 1];
      if (bar.time < lastPrev.time) return;
      if (bar.time === lastPrev.time) lastCandles[lastCandles.length - 1] = bar;
      else lastCandles.push(bar);

      if (style === "line" || style === "area") {
        mainSeries.update({ time: bar.time, value: bar.close });
      } else {
        mainSeries.update(bar);
      }
      if (volSeries) {
        volSeries.update({
          time: bar.time,
          value: bar.volume || 0,
          color: bar.close >= bar.open ? "rgba(16,185,129,0.28)" : "rgba(239,68,68,0.28)",
        });
      }
      lastSourceLabel = res.source || lastSourceLabel;
      const hud = document.getElementById("csHud");
      if (hud) {
        const chg = bar.close - bar.open;
        const pct = bar.open ? (chg / bar.open) * 100 : 0;
        const cls = chg >= 0 ? "#34d399" : "#f87171";
        hud.innerHTML = `<strong>${sym}</strong> [${lastSourceLabel}] | O: ${bar.open} H: ${bar.high} L: ${bar.low} C: <span style="color:${cls}">${bar.close} (${chg >= 0 ? "+" : ""}${chg.toFixed(2)} / ${pct.toFixed(2)}%)</span>`;
      }
    } catch {
      // ignore transient tick errors
    }
  }

  function resetTickTimer() {
    if (tickTimer) { clearInterval(tickTimer); tickTimer = null; }
    const rateEl = document.getElementById("csTickRate");
    const badge = document.getElementById("csTickBadge");
    const ms = rateEl ? parseInt(rateEl.value || "2000", 10) : 2000;
    if (badge) {
      badge.textContent = ms > 0 ? `● TICK ${ms / 1000}s` : "❚❚ TICK OFF";
      badge.style.color = ms > 0 ? "#34d399" : "#fbbf24";
      badge.style.borderColor = ms > 0 ? "#10b981" : "#f59e0b";
    }
    if (ms > 0) {
      tickTimer = setInterval(() => {
        const panel = document.getElementById("view-chart-studio");
        if (panel && panel.classList.contains("active")) pollChartTick();
      }, ms);
    }
  }

  const tickRateEl = document.getElementById("csTickRate");
  if (tickRateEl) tickRateEl.addEventListener("change", resetTickTimer);
  resetTickTimer();

  window.initChartStudio = () => {
    loadChart();
    resetTickTimer();
  };
})();
