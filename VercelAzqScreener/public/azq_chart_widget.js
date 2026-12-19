/* Shared CommonChartKit Chart Widget for AZQInsights & AZQScreener
 * Provides: Always-on OHLCV + Candle Count HUD, Correlated Main<->Subpane Crosshair & Range Sync,
 * Fixed Drawing Tools (H-Line, Trendline, Fib, Clear), Grouped Indicators Menu, & Buy/Sell/Hold Markers.
 */
(function (global) {
  function resolveBarTime(param, mainChart, candles) {
    if (!candles || !candles.length) return null;
    if (param && param.time !== undefined && param.time !== null) {
      if (typeof param.time === "number") return param.time;
      if (typeof param.time === "object" && param.time.year) {
        const dt = Date.UTC(param.time.year, (param.time.month || 1) - 1, param.time.day || 1);
        return Math.floor(dt / 1000);
      }
      return param.time;
    }
    if (param && param.point && mainChart && mainChart.timeScale) {
      const logical = mainChart.timeScale().coordinateToLogical(param.point.x);
      if (logical !== null && logical !== undefined) {
        const idx = Math.max(0, Math.min(candles.length - 1, Math.round(logical)));
        return candles[idx].time;
      }
    }
    return candles[candles.length - 1].time;
  }

  function linkCharts(mainChart, subChart, getMainSeries, getSubSeries, barByTime, candles, onHoverBar) {
    if (!mainChart || !subChart) return;
    let syncingRange = false;
    mainChart.timeScale().subscribeVisibleLogicalRangeChange((range) => {
      if (syncingRange || !range) return;
      syncingRange = true;
      try { subChart.timeScale().setVisibleLogicalRange(range); } catch (_) {}
      syncingRange = false;
    });
    subChart.timeScale().subscribeVisibleLogicalRangeChange((range) => {
      if (syncingRange || !range) return;
      syncingRange = true;
      try { mainChart.timeScale().setVisibleLogicalRange(range); } catch (_) {}
      syncingRange = false;
    });

    let syncingCross = false;
    mainChart.subscribeCrosshairMove((param) => {
      if (syncingCross) return;
      syncingCross = true;
      const t = param && param.time !== undefined ? resolveBarTime(param, mainChart, candles) : null;
      const subS = typeof getSubSeries === "function" ? getSubSeries() : null;
      if (t !== null && barByTime.has(t)) {
        const b = barByTime.get(t);
        if (onHoverBar) onHoverBar(b);
        if (subS && b.subVal !== null && b.subVal !== undefined && typeof subChart.setCrosshairPosition === "function") {
          try { subChart.setCrosshairPosition(b.subVal, param.time, subS); } catch (_) {}
        }
      } else {
        if (candles.length && onHoverBar) onHoverBar(barByTime.get(candles[candles.length - 1].time));
        if (typeof subChart.clearCrosshairPosition === "function") {
          try { subChart.clearCrosshairPosition(); } catch (_) {}
        }
      }
      syncingCross = false;
    });

    subChart.subscribeCrosshairMove((param) => {
      if (syncingCross) return;
      syncingCross = true;
      const mainS = typeof getMainSeries === "function" ? getMainSeries() : null;
      const t = param && param.time !== undefined ? resolveBarTime(param, subChart, candles) : null;
      if (t !== null && barByTime.has(t) && mainS) {
        const b = barByTime.get(t);
        if (onHoverBar) onHoverBar(b);
        if (typeof mainChart.setCrosshairPosition === "function") {
          try { mainChart.setCrosshairPosition(b.close, param.time, mainS); } catch (_) {}
        }
      } else if (typeof mainChart.clearCrosshairPosition === "function") {
        try { mainChart.clearCrosshairPosition(); } catch (_) {}
      }
      syncingCross = false;
    });
  }

  function createDrawingController({ baseUrl, getSymbol, getMainChart, getMainSeries, getCandles, getHudEl }) {
    let activeTool = "cursor";
    let pendingPoint = null;
    let priceLines = [];
    let trendlineSeries = [];

    function clearRenderedDrawings() {
      const ms = getMainSeries();
      const mc = getMainChart();
      if (ms) {
        priceLines.forEach((pl) => { try { ms.removePriceLine(pl); } catch (_) {} });
      }
      priceLines = [];
      if (mc) {
        trendlineSeries.forEach((tl) => { try { mc.removeSeries(tl); } catch (_) {} });
      }
      trendlineSeries = [];
    }

    async function renderDrawings() {
      const ms = getMainSeries();
      const mc = getMainChart();
      if (!ms || !mc) return;
      clearRenderedDrawings();
      const sym = getSymbol();
      let drawings = [];
      try {
        const res = await fetch(`${baseUrl}/api/v1/azq/chart/drawings/${encodeURIComponent(sym)}`);
        const data = await res.json();
        drawings = Array.isArray(data) ? data : (data.drawings || []);
      } catch (_) {
        return;
      }
      for (const d of drawings) {
        if (d.type === "hline" && d.price !== undefined) {
          priceLines.push(ms.createPriceLine({
            price: Number(d.price),
            color: d.color || "#f59e0b",
            lineWidth: 1,
            lineStyle: 0,
            axisLabelVisible: true,
            title: d.label || `S/R ${Number(d.price).toFixed(1)}`,
          }));
        } else if (d.type === "fib" && d.price !== undefined && d.price2 !== undefined) {
          const hi = Math.max(Number(d.price), Number(d.price2));
          const lo = Math.min(Number(d.price), Number(d.price2));
          [0, 0.236, 0.382, 0.5, 0.618, 0.786, 1].forEach((lvl) => {
            const px = Number((hi - (hi - lo) * lvl).toFixed(2));
            priceLines.push(ms.createPriceLine({
              price: px,
              color: "#a855f7",
              lineStyle: 2,
              lineWidth: 1,
              axisLabelVisible: true,
              title: `Fib ${(lvl * 100).toFixed(1)}%`,
            }));
          });
        } else if (d.type === "trendline" && d.time1 && d.time2 && d.price !== undefined && d.price2 !== undefined) {
          const tl = mc.addLineSeries({
            color: d.color || "#38bdf8",
            lineWidth: 2,
            priceLineVisible: false,
            lastValueVisible: true,
            crosshairMarkerVisible: true,
          });
          const pts = [
            { time: d.time1, value: Number(d.price) },
            { time: d.time2, value: Number(d.price2) },
          ].sort((a, b) => (a.time > b.time ? 1 : -1));
          if (pts[0].time !== pts[1].time) {
            tl.setData(pts);
            trendlineSeries.push(tl);
          } else {
            mc.removeSeries(tl);
          }
        }
      }
    }

    async function handleClick(param) {
      const ms = getMainSeries();
      const mc = getMainChart();
      const candles = getCandles();
      if (activeTool === "cursor" || !param || !param.point || !ms || !mc) return;
      const price = ms.coordinateToPrice(param.point.y);
      if (price === null || price === undefined || Number.isNaN(price)) return;
      const sym = getSymbol();
      const clickTime = resolveBarTime(param, mc, candles);
      const hud = getHudEl ? getHudEl() : null;

      if (activeTool === "hline") {
        await fetch(`${baseUrl}/api/v1/azq/chart/drawings/${encodeURIComponent(sym)}`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            type: "hline",
            price: Number(price.toFixed(2)),
            label: `S/R ${price.toFixed(1)}`,
            color: "#f59e0b",
          }),
        });
        await renderDrawings();
        return;
      }

      if (activeTool === "trendline" || activeTool === "fib") {
        if (!pendingPoint) {
          pendingPoint = { time: clickTime, price: Number(price.toFixed(2)) };
          if (hud) hud.innerHTML = `<span style="color:#38bdf8;">Drawing ${activeTool}: Anchor 1 set (${pendingPoint.price}). Click 2nd point on chart...</span>`;
        } else {
          const p2 = { time: clickTime, price: Number(price.toFixed(2)) };
          if (p2.time === pendingPoint.time && candles.length > 1) {
            const idx = candles.findIndex((c) => c.time === p2.time);
            p2.time = candles[Math.min(candles.length - 1, Math.max(0, idx + 1))].time;
          }
          await fetch(`${baseUrl}/api/v1/azq/chart/drawings/${encodeURIComponent(sym)}`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              type: activeTool,
              price: pendingPoint.price,
              price2: p2.price,
              time1: pendingPoint.time,
              time2: p2.time,
              color: activeTool === "fib" ? "#a855f7" : "#38bdf8",
            }),
          });
          pendingPoint = null;
          await renderDrawings();
        }
      }
    }

    async function clearAll() {
      const sym = getSymbol();
      pendingPoint = null;
      await fetch(`${baseUrl}/api/v1/azq/chart/drawings/${encodeURIComponent(sym)}`, { method: "DELETE" });
      clearRenderedDrawings();
    }

    return {
      setTool(tool) { activeTool = tool || "cursor"; pendingPoint = null; },
      getTool() { return activeTool; },
      handleClick,
      renderDrawings,
      clearRenderedDrawings,
      clearAll,
    };
  }

  function initGroupedMenu(btnId, menuId) {
    const btn = document.getElementById(btnId);
    const menu = document.getElementById(menuId);
    if (!btn || !menu) return;
    btn.addEventListener("click", (e) => {
      e.stopPropagation();
      const open = menu.style.display === "block";
      menu.style.display = open ? "none" : "block";
    });
    menu.addEventListener("click", (e) => e.stopPropagation());
    document.addEventListener("click", () => { menu.style.display = "none"; });
  }

  global.AZQChartWidget = {
    resolveBarTime,
    linkCharts,
    createDrawingController,
    initGroupedMenu,
  };
})(window);
