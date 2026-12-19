const API_BASE = window.KITE_API_BASE || '/api/kite-watchlist';

let watchlists = [];
let activeWatchlist = 'ALL';
let evaluatedRows = [];
let filteredRows = [];
let sortKey = 'margin_of_safety_pct';
let sortDesc = true;
let activeView = 'table';
let activeChartType = 'candlestick';
let chartEngine = 'lightweight'; // 'lightweight' | 'echarts' | 'tradingview_widget' | 'plotly'
let upColor = '#10b981';
let downColor = '#ef4444';
let activeTimeframe = '1y';
let activeInterval = '1d';
let scaleMode = 'auto';
let selectedSymbol = null;
let cachedHistory = {};
let customIndicators = [];
let defaultOverlays = { ema20: true, ema50: true, ema200: true, patterns: true, volume: true };
let activeDrawTool = 'none';
let pendingDrawPoint = null;
let previewDrawPoint = null;
let symbolDrawings = {};
let zoomState = {}; // { key: { xStart, xEnd, yStart, yEnd } }
let indCatalogCat = 'Favorites';
let indCatalogKind = 'ALL';
let paneColumns = JSON.parse(localStorage.getItem('kite_pane_cols') || 'null') || [
    { key: 'price', label: 'Last', on: true },
    { key: 'change_percent', label: 'Chg%', on: true },
    { key: 'ema_200_diff_pct', label: '200E%', on: false },
    { key: 'margin_of_safety_pct', label: 'MoS%', on: false },
    { key: 'intrinsic_value', label: 'Intr', on: false },
    { key: 'signal', label: 'Sig', on: false },
];
let dragSourceIdx = null;
let showSubPanes = true;
let numChartPanes = 1;
let activePaneIdx = 0;
let paneConfigs = []; // [{ symbol, tf, iv }]
let subCharts = {}; // { idx: echartsInstance }
let draggingDrawing = null; // { id, anchor: 'price'|'date'|'p1'|'p2' }
let mainChart = null;
let lwcChart = null;
let lwcOscChart = null;
let mapChart = null;

function fmtNum(v, prefix = '') {
    if (v === null || v === undefined || Number.isNaN(Number(v))) return '—';
    return `${prefix}${Number(v).toLocaleString('en-IN', { maximumFractionDigits: 2 })}`;
}

function fmtPct(v) {
    if (v === null || v === undefined || Number.isNaN(Number(v))) return '—';
    const n = Number(v);
    return `${n > 0 ? '+' : ''}${n.toFixed(2)}%`;
}

function pctClass(v) {
    if (v === null || v === undefined) return '';
    return Number(v) >= 0 ? 'text-green' : 'text-red';
}

function ensureMainECharts() {
    const el = document.getElementById('main-chart');
    if (lwcChart) { try { lwcChart.remove(); } catch (_) {} lwcChart = null; }
    if (lwcOscChart) { try { lwcOscChart.remove(); } catch (_) {} lwcOscChart = null; }
    if (window.Plotly && el.dataset.engine === 'plotly') { try { Plotly.purge(el); } catch (_) {} }
    if (el.dataset.engine && el.dataset.engine !== 'echarts') {
        el.innerHTML = '';
        if (mainChart) { try { mainChart.dispose(); } catch (_) {} mainChart = null; }
    }
    if (!mainChart) {
        mainChart = echarts.init(el);
        el.dataset.engine = 'echarts';
        mainChart.getZr().on('click', handleChartCanvasClick);
        mainChart.getZr().on('mousedown', handleChartMouseDown);
        mainChart.getZr().on('mousemove', handleChartMouseMove);
        mainChart.getZr().on('mouseup', handleChartMouseUp);
        mainChart.getZr().on('dblclick', () => {
            showSubPanes = !showSubPanes;
            renderMainChart();
        });
        mainChart.on('datazoom', () => {
            if (!selectedSymbol) return;
            const opt = mainChart.getOption();
            const dz = opt?.dataZoom || [];
            const key = `${selectedSymbol}_${activeTimeframe}_${activeInterval}`;
            const prev = zoomState[key] || { xStart: 40, xEnd: 100, yStart: 0, yEnd: 100 };
            dz.forEach(z => {
                if (z.xAxisIndex !== undefined) {
                    if (z.start !== undefined) prev.xStart = z.start;
                    if (z.end !== undefined) prev.xEnd = z.end;
                }
                if (z.yAxisIndex !== undefined) {
                    if (z.start !== undefined) prev.yStart = z.start;
                    if (z.end !== undefined) prev.yEnd = z.end;
                }
            });
            zoomState[key] = prev;
        });
    }
    return mainChart;
}

async function init() {
    ensureMainECharts();
    mapChart = echarts.init(document.getElementById('map-chart'));
    window.addEventListener('resize', () => {
        mainChart?.resize();
        lwcChart?.applyOptions({ width: document.getElementById('main-chart')?.clientWidth || 800 });
        mapChart?.resize();
    });
    document.addEventListener('keydown', (e) => {
        if (e.key === 'Escape' && activeDrawTool !== 'none') {
            setDrawTool('none');
            renderMainChart();
        }
    });
    document.addEventListener('click', (e) => {
        const pop = document.getElementById('indicators-popover');
        const btn = document.getElementById('btn-indicators-menu');
        if (pop && !pop.contains(e.target) && e.target !== btn) pop.classList.add('hidden');
        const colPop = document.getElementById('wl-cols-popover');
        const colBtn = document.getElementById('btn-wl-cols');
        if (colPop && !colPop.contains(e.target) && e.target !== colBtn) colPop.classList.add('hidden');
        const layPop = document.getElementById('layouts-popover');
        const layBtn = document.getElementById('btn-load-layout');
        if (layPop && !layPop.contains(e.target) && e.target !== layBtn) layPop.classList.add('hidden');
    });
    await loadChartDefaults();
    await loadCustomIndicators();
    renderInlineIndicatorsBar();
    await loadAndEvaluate(false);
}

async function loadAndEvaluate(forceRefresh = false) {
    const btn = document.getElementById('btn-refresh');
    btn.disabled = true;
    btn.textContent = 'Loading...';
    try {
        const res = await fetch(`${API_BASE}/watchlists?username=ALL`);
        watchlists = await res.json();
        renderWatchlistTabs();

        const targetWls = activeWatchlist === 'ALL'
            ? watchlists
            : watchlists.filter(w => w.name === activeWatchlist);

        const symToWl = {};
        const notesBySymbol = {};
        const allSymbols = [];

        targetWls.forEach(w => {
            (w.symbols || []).forEach(s => {
                const sym = s.toUpperCase();
                if (!symToWl[sym]) symToWl[sym] = w.name;
                if (w.notes && w.notes[sym]) notesBySymbol[sym] = w.notes[sym];
                allSymbols.push(sym);
            });
        });

        const uniqueSyms = [...new Set(allSymbols)];
        if (uniqueSyms.length === 0) {
            evaluatedRows = [];
            applyFiltersAndRender();
            return;
        }

        const evalRes = await fetch(`${API_BASE}/evaluate`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                symbols: uniqueSyms,
                notes_by_symbol: notesBySymbol,
                force_refresh: forceRefresh,
            }),
        });
        const rawEval = await evalRes.json();
        evaluatedRows = rawEval.map(item => ({
            ...item,
            watchlist: symToWl[item.symbol] || 'Default',
        }));

        if (!selectedSymbol && evaluatedRows.length > 0) {
            selectedSymbol = evaluatedRows[0].symbol;
        }
        applyFiltersAndRender();
    } catch (err) {
        console.error('Failed loading watchlists:', err);
    } finally {
        btn.disabled = false;
        btn.textContent = '⟳ Refresh Live Data';
    }
}

function renderWatchlistTabs() {
    const sel = document.getElementById('wl-pane-select');
    if (sel) {
        const totalCount = new Set(watchlists.flatMap(w => w.symbols || [])).size;
        let html = `<option value="ALL">All Watchlists (${totalCount})</option>`;
        watchlists.forEach(w => {
            const cnt = (w.symbols || []).length;
            html += `<option value="${w.name}" ${activeWatchlist === w.name ? 'selected' : ''}>${w.name} (${cnt})</option>`;
        });
        sel.innerHTML = html;
        sel.value = activeWatchlist;
    }
    const delBtn = document.getElementById('btn-delete-wl');
    if (delBtn) delBtn.style.display = activeWatchlist === 'ALL' ? 'none' : 'inline-block';
}

function toggleWatchlistPane() {
    const pane = document.getElementById('wl-right-pane');
    const isCol = pane.classList.toggle('is-collapsed');
    document.getElementById('btn-wl-collapse').textContent = isCol ? '◀' : '▶';
    setTimeout(() => mainChart?.resize(), 180);
}

function togglePaneColsMenu(e) {
    if (e) e.stopPropagation();
    const pop = document.getElementById('wl-cols-popover');
    if (!pop) return;
    pop.classList.toggle('hidden');
    if (!pop.classList.contains('hidden')) renderPaneColsMenu();
}

function renderPaneColsMenu() {
    const pop = document.getElementById('wl-cols-popover');
    if (!pop) return;
    pop.innerHTML = `<div style="font-size:11px;font-weight:700;color:var(--blue);margin-bottom:6px;">CHOOSE &amp; REORDER COLUMNS</div>` +
        paneColumns.map((c, idx) => `
            <div class="ind-item" style="justify-content:space-between;">
                <label style="display:flex;align-items:center;gap:6px;cursor:pointer;flex:1;">
                    <input type="checkbox" ${c.on ? 'checked' : ''} onchange="togglePaneCol('${c.key}')">
                    <span>${c.label}</span>
                </label>
                <div style="display:flex;gap:2px;">
                    <button class="btn btn-secondary btn-sm" style="padding:1px 5px;" onclick="movePaneCol(${idx}, -1)">↑</button>
                    <button class="btn btn-secondary btn-sm" style="padding:1px 5px;" onclick="movePaneCol(${idx}, 1)">↓</button>
                </div>
            </div>
        `).join('');
}

function togglePaneCol(key) {
    const c = paneColumns.find(x => x.key === key);
    if (c) c.on = !c.on;
    localStorage.setItem('kite_pane_cols', JSON.stringify(paneColumns));
    renderPaneColsMenu();
    renderWatchlistPane();
}

function movePaneCol(idx, dir) {
    const target = idx + dir;
    if (target < 0 || target >= paneColumns.length) return;
    const tmp = paneColumns[idx];
    paneColumns[idx] = paneColumns[target];
    paneColumns[target] = tmp;
    localStorage.setItem('kite_pane_cols', JSON.stringify(paneColumns));
    renderPaneColsMenu();
    renderWatchlistPane();
}

async function promptAddSection(afterIndex = null) {
    const targetWl = activeWatchlist === 'ALL' ? (watchlists[0]?.name || 'Default') : activeWatchlist;
    const title = prompt(`Insert section in "${targetWl}":`, 'Breakout Watch');
    if (!title || !title.trim()) return;
    const wlObj = watchlists.find(w => w.name === targetWl);
    const user = wlObj?.username || 'person1';
    await fetch(`${API_BASE}/watchlists/${encodeURIComponent(targetWl)}/sections`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ title: title.trim(), after_index: afterIndex, username: user }),
    });
    await loadAndEvaluate(false);
}

async function deletePaneSection(wlName, secId, event) {
    if (event) event.stopPropagation();
    const wlObj = watchlists.find(w => w.name === wlName);
    const user = wlObj?.username || 'person1';
    await fetch(`${API_BASE}/watchlists/${encodeURIComponent(wlName)}/sections/${encodeURIComponent(secId)}?username=${encodeURIComponent(user)}`, {
        method: 'DELETE',
    });
    await loadAndEvaluate(false);
}

function onPaneDragStart(idx) {
    dragSourceIdx = idx;
}

function onPaneDragOver(e) {
    e.preventDefault();
    e.currentTarget.classList.add('drag-over');
}

function onPaneDragLeave(e) {
    e.currentTarget.classList.remove('drag-over');
}

async function onPaneDrop(targetIdx, e) {
    e.preventDefault();
    e.currentTarget.classList.remove('drag-over');
    if (dragSourceIdx === null || dragSourceIdx === targetIdx || activeWatchlist === 'ALL') return;
    const wlObj = watchlists.find(w => w.name === activeWatchlist);
    if (!wlObj || !wlObj.items) return;

    const items = [...wlObj.items];
    const [moved] = items.splice(dragSourceIdx, 1);
    items.splice(targetIdx, 0, moved);
    wlObj.items = items;
    dragSourceIdx = null;
    renderWatchlistPane();

    await fetch(`${API_BASE}/watchlists/${encodeURIComponent(activeWatchlist)}/reorder`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ items, username: wlObj.username || 'person1' }),
    });
}

function sortPaneBy(key) {
    const sel = document.getElementById('wl-pane-sort');
    if (sel) sel.value = key;
    renderWatchlistPane();
}

function renderWatchlistPane() {
    const listEl = document.getElementById('wl-pane-list');
    if (!listEl) return;

    const activeCols = paneColumns.filter(c => c.on);
    const groupMode = document.getElementById('wl-pane-group')?.value || 'SECTIONS';
    const sortMode = document.getElementById('wl-pane-sort')?.value || 'CUSTOM';
    const evalMap = Object.fromEntries(evaluatedRows.map(r => [r.symbol, r]));

    let html = `<div class="wl-pane-cols-head">
        <span class="wl-pane-col-sort" style="flex:1.4;" onclick="sortPaneBy('symbol')" title="Click to sort by Symbol">Symbol ⇅</span>
        ${activeCols.map(c => `<span class="wl-col-cell wl-pane-col-sort" onclick="sortPaneBy('${c.key}')" title="Click to sort by ${c.label}">${c.label} ⇅</span>`).join('')}
        <span style="width:26px;"></span>
    </div>`;

    const renderSymRow = (r, wlName, dragIdx = null) => {
        const ev = r.evaluation || {};
        const n = r.note || {};
        const symEsc = r.symbol.replace(/'/g, "\\'");
        const wlEsc = wlName.replace(/'/g, "\\'");
        const isSel = selectedSymbol === r.symbol;
        const canDrag = dragIdx !== null && activeWatchlist !== 'ALL' && groupMode === 'SECTIONS' && sortMode === 'CUSTOM';

        const cellVal = (key) => {
            if (key === 'price') return fmtNum(r.price, '₹');
            if (key === 'change_percent') return `<span class="${pctClass(r.change_percent)}">${fmtPct(r.change_percent)}</span>`;
            if (key === 'ema_200_diff_pct') return `<span class="${pctClass(ev.ema_200_diff_pct)}">${fmtPct(ev.ema_200_diff_pct)}</span>`;
            if (key === 'margin_of_safety_pct') return `<span class="${pctClass(ev.margin_of_safety_pct)}">${fmtPct(ev.margin_of_safety_pct)}</span>`;
            if (key === 'intrinsic_value') return fmtNum(ev.intrinsic_value, '₹');
            if (key === 'signal') return n.signal || '—';
            return '—';
        };

        return `<div class="wl-sym-row ${isSel ? 'is-selected' : ''}"
            ${canDrag ? `draggable="true" ondragstart="onPaneDragStart(${dragIdx})" ondragover="onPaneDragOver(event)" ondragleave="onPaneDragLeave(event)" ondrop="onPaneDrop(${dragIdx}, event)"` : ''}
            onclick="selectSymbolForChart('${symEsc}')">
            ${canDrag ? '<span class="wl-drag-handle" title="Drag to reorder">⋮⋮</span>' : ''}
            <div style="flex:1.4;min-width:0;">
                <div style="font-weight:700;color:#fff;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">${r.symbol}</div>
                <div style="font-size:10px;color:var(--text-muted);overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">${r.sector || r.watchlist}</div>
            </div>
            ${activeCols.map(c => `<span class="wl-col-cell">${cellVal(c.key)}</span>`).join('')}
            <button class="btn btn-secondary btn-sm" style="padding:1px 5px;font-size:10px;" onclick="event.stopPropagation(); openNoteModal('${wlEsc}','${symEsc}')" title="Edit Plan">📝</button>
        </div>`;
    };

    if (groupMode === 'SECTIONS' && sortMode === 'CUSTOM' && activeWatchlist !== 'ALL') {
        const wlObj = watchlists.find(w => w.name === activeWatchlist);
        const items = wlObj?.items || [];
        items.forEach((it, idx) => {
            if (it.type === 'section') {
                html += `<div class="wl-sec-row" draggable="true" ondragstart="onPaneDragStart(${idx})" ondragover="onPaneDragOver(event)" ondragleave="onPaneDragLeave(event)" ondrop="onPaneDrop(${idx}, event)">
                    <span><span class="wl-drag-handle">⋮⋮</span>▾ ${it.title}</span>
                    <span>
                        <a href="#" onclick="event.preventDefault(); promptAddSection(${idx})" style="color:var(--text-muted);text-decoration:none;margin-right:6px;" title="Insert section below">+Sec</a>
                        <a href="#" onclick="deletePaneSection('${activeWatchlist.replace(/'/g, "\\'")}', '${it.id}', event)" style="color:#f87171;text-decoration:none;">×</a>
                    </span>
                </div>`;
            } else if (it.type === 'symbol') {
                const r = evalMap[it.symbol] || { symbol: it.symbol, watchlist: activeWatchlist, evaluation: {}, note: {} };
                html += renderSymRow(r, activeWatchlist, idx);
            }
        });
    } else {
        let rows = [...filteredRows];
        if (sortMode !== 'CUSTOM') {
            rows.sort((a, b) => {
                const gv = (x) => sortMode === 'symbol' ? x.symbol : (['price', 'change_percent'].includes(sortMode) ? x[sortMode] : x.evaluation?.[sortMode]);
                const va = gv(a), vb = gv(b);
                if (va == null) return 1;
                if (vb == null) return -1;
                return typeof va === 'string' ? va.localeCompare(vb) : vb - va;
            });
        }
        if (groupMode !== 'SECTIONS') {
            const grp = new Map();
            rows.forEach(r => {
                const k = getGroupKey(r, groupMode);
                if (!grp.has(k)) grp.set(k, []);
                grp.get(k).push(r);
            });
            grp.forEach((gRows, gName) => {
                html += `<div class="wl-sec-row"><span>▾ ${gName} (${gRows.length})</span></div>`;
                gRows.forEach(r => { html += renderSymRow(r, r.watchlist || 'Default', null); });
            });
        } else {
            rows.forEach(r => { html += renderSymRow(r, r.watchlist || 'Default', null); });
        }
    }

    listEl.innerHTML = html;
}

function selectWatchlist(name) {
    activeWatchlist = name;
    loadAndEvaluate(false);
}

async function createNewWatchlist() {
    const name = prompt('Enter new Watchlist name:');
    if (!name || !name.trim()) return;
    await fetch(`${API_BASE}/watchlists`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ name: name.trim(), username: 'person1' }),
    });
    activeWatchlist = name.trim();
    await loadAndEvaluate(false);
}

async function deleteCurrentWatchlist() {
    if (activeWatchlist === 'ALL') return;
    if (!confirm(`Delete watchlist "${activeWatchlist}"?`)) return;
    const wlObj = watchlists.find(w => w.name === activeWatchlist);
    const user = wlObj?.username || 'person1';
    await fetch(`${API_BASE}/watchlists/${encodeURIComponent(activeWatchlist)}?username=${encodeURIComponent(user)}`, {
        method: 'DELETE',
    });
    activeWatchlist = 'ALL';
    await loadAndEvaluate(false);
}

async function addSymbolToCurrent() {
    const inp = document.getElementById('new-symbol-input');
    const sym = inp.value.trim().toUpperCase();
    if (!sym) return;
    const targetWl = activeWatchlist === 'ALL' ? (watchlists[0]?.name || 'Default') : activeWatchlist;
    const wlObj = watchlists.find(w => w.name === targetWl);
    const user = wlObj?.username || 'person1';

    await fetch(`${API_BASE}/watchlists/${encodeURIComponent(targetWl)}/symbols`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ symbol: sym, username: user }),
    });
    inp.value = '';
    await loadAndEvaluate(false);
}

async function removeSymbol(wlName, symbol, event) {
    event.stopPropagation();
    if (!confirm(`Remove ${symbol} from ${wlName}?`)) return;
    const wlObj = watchlists.find(w => w.name === wlName);
    const user = wlObj?.username || 'person1';
    await fetch(`${API_BASE}/watchlists/${encodeURIComponent(wlName)}/symbols/${encodeURIComponent(symbol)}?username=${encodeURIComponent(user)}`, {
        method: 'DELETE',
    });
    await loadAndEvaluate(false);
}

function toggleSortDir() {
    sortDesc = !sortDesc;
    document.getElementById('sort-dir-btn').textContent = sortDesc ? '↓ Desc' : '↑ Asc';
    applyFiltersAndRender();
}

function switchView(view) {
    activeView = view;
    document.querySelectorAll('.view-btn').forEach(b => b.classList.toggle('active', b.dataset.view === view));
    document.querySelectorAll('.view-panel').forEach(p => p.classList.toggle('active', p.id === `view-${view}`));
    if (view === 'map') {
        mapChart.resize();
        renderMapChart();
    }
}

function switchChart(type) {
    activeChartType = type;
    document.querySelectorAll('.chart-tab').forEach(b => b.classList.toggle('active', b.dataset.chart === type));
    renderMainChart();
}

function applyFiltersAndRender() {
    const q = document.getElementById('filter-search').value.trim().toLowerCase();
    const valFilter = document.getElementById('filter-valuation').value;
    const emaFilter = document.getElementById('filter-ema').value;
    const sigFilter = document.getElementById('filter-signal').value;
    const cycFilter = document.getElementById('filter-cycle').value;
    sortKey = document.getElementById('sort-by').value;

    filteredRows = evaluatedRows.filter(r => {
        const ev = r.evaluation || {};
        const note = r.note || {};
        if (q) {
            const hay = `${r.symbol} ${r.name || ''} ${r.sector || ''} ${r.watchlist} ${note.tech_notes || ''} ${note.fund_notes || ''}`.toLowerCase();
            if (!hay.includes(q)) return false;
        }
        if (valFilter !== 'ALL' && ev.valuation?.tier !== valFilter) return false;
        if (emaFilter === 'ABOVE' && !(ev.ema_200_diff_pct > 0)) return false;
        if (emaFilter === 'BELOW' && !(ev.ema_200_diff_pct < 0)) return false;
        if (sigFilter !== 'ALL' && note.signal !== sigFilter) return false;
        if (cycFilter !== 'ALL' && ev.cycle?.cyclicality !== cycFilter) return false;
        return true;
    });

    filteredRows.sort((a, b) => {
        const getVal = (row) => {
            if (sortKey === 'symbol') return row.symbol;
            if (sortKey === 'watchlist') return row.watchlist || '';
            if (sortKey === 'sector') return row.sector || '';
            if (sortKey === 'valuation_status') return row.evaluation?.valuation?.status || '';
            if (sortKey === 'signal') return row.note?.signal || '';
            if (['price', 'change_percent', 'drop_from_52w_high_pct'].includes(sortKey)) return row[sortKey];
            return row.evaluation?.[sortKey];
        };
        const va = getVal(a);
        const vb = getVal(b);
        if (va === null || va === undefined || va === '') return 1;
        if (vb === null || vb === undefined || vb === '') return -1;
        if (typeof va === 'string') return sortDesc ? vb.localeCompare(va) : va.localeCompare(vb);
        return sortDesc ? vb - va : va - vb;
    });

    updateKpis();
    renderWatchlistPane();
    renderTable();
    renderCards();
    renderMainChart();
    if (activeView === 'map') renderMapChart();
}

function updateKpis() {
    document.getElementById('kpi-total').textContent = filteredRows.length;
    const safeCnt = filteredRows.filter(r => ['safe', 'undervalued'].includes(r.evaluation?.valuation?.tier)).length;
    document.getElementById('kpi-safe').textContent = safeCnt;
    const above200 = filteredRows.filter(r => (r.evaluation?.ema_200_diff_pct ?? -999) > 0).length;
    document.getElementById('kpi-ema200').textContent = above200;

    const mosVals = filteredRows.map(r => r.evaluation?.margin_of_safety_pct).filter(v => v !== null && v !== undefined);
    const avgMos = mosVals.length ? (mosVals.reduce((a, b) => a + b, 0) / mosVals.length) : null;
    document.getElementById('kpi-mos').textContent = avgMos !== null ? fmtPct(avgMos) : '—';

    const planned = filteredRows.filter(r => ['Buy', 'Accumulate', 'Hold'].includes(r.note?.signal)).length;
    document.getElementById('kpi-planned').textContent = planned;
}

function getGroupKey(row, mode) {
    const ev = row.evaluation || {};
    if (mode === 'WATCHLIST') return row.watchlist || 'Default';
    if (mode === 'SECTOR') return row.sector || 'Unknown';
    if (mode === 'VALUATION') return ev.valuation?.status || 'Unrated';
    if (mode === 'CYCLE_PHASE') return ev.cycle?.cycle_phase || 'Unknown';
    if (mode === 'SIGNAL') return row.note?.signal || 'No Signal';
    if (mode === 'EMA200') return (ev.ema_200_diff_pct ?? 0) >= 0 ? 'Above 200-EMA (Bullish)' : 'Below 200-EMA (Pullback)';
    return 'All';
}

function sortByColumn(key) {
    if (sortKey === key) {
        sortDesc = !sortDesc;
    } else {
        sortKey = key;
        sortDesc = key !== 'symbol' && key !== 'watchlist' && key !== 'sector';
    }
    const sel = document.getElementById('sort-by');
    if (sel && [...sel.options].some(o => o.value === key)) sel.value = key;
    document.getElementById('sort-dir-btn').textContent = sortDesc ? '↓ Desc' : '↑ Asc';
    applyFiltersAndRender();
}

function resetAllFilters() {
    document.getElementById('filter-search').value = '';
    document.getElementById('filter-valuation').value = 'ALL';
    document.getElementById('filter-ema').value = 'ALL';
    document.getElementById('filter-signal').value = 'ALL';
    document.getElementById('filter-cycle').value = 'ALL';
    applyFiltersAndRender();
}

function renderTable() {
    const container = document.getElementById('table-container');
    if (filteredRows.length === 0) {
        container.innerHTML = `<div style="padding:28px;text-align:center;color:var(--text-muted);">
            No symbols match your filters.
            <button class="btn btn-primary btn-sm" style="margin-left:10px;" onclick="resetAllFilters()">✕ Reset Filters</button>
        </div>`;
        return;
    }

    const groupMode = document.getElementById('group-by').value;
    const groups = new Map();
    filteredRows.forEach(r => {
        const k = groupMode === 'NONE' ? '__ALL__' : getGroupKey(r, groupMode);
        if (!groups.has(k)) groups.set(k, []);
        groups.get(k).push(r);
    });

    const thSort = (key, label) => {
        const active = sortKey === key;
        const arrow = active ? (sortDesc ? ' ▼' : ' ▲') : ' ⇅';
        return `<th class="sortable ${active ? 'active-sort' : ''}" onclick="sortByColumn('${key}')">${label}<span style="opacity:${active ? 1 : 0.35};font-size:10px;">${arrow}</span></th>`;
    };

    let html = `<table><thead><tr>
        ${thSort('symbol', 'Symbol / Name')}
        ${thSort('watchlist', 'Watchlist')}
        ${thSort('price', 'Price')}
        ${thSort('change_percent', 'Chg %')}
        ${thSort('ema_200_diff_pct', '200-EMA (Diff%)')}
        ${thSort('margin_of_safety_pct', 'Intrinsic (MoS%)')}
        ${thSort('valuation_status', 'Valuation')}
        ${thSort('sector', 'Sector & Cycle')}
        ${thSort('signal', 'Plan / TP1 / Hold')}
        <th>Actions</th>
    </tr></thead><tbody>`;

    groups.forEach((rows, gName) => {
        if (groupMode !== 'NONE') {
            html += `<tr class="group-row"><td colspan="10">${gName} (${rows.length})</td></tr>`;
        }
        rows.forEach(r => {
            const ev = r.evaluation || {};
            const val = ev.valuation || {};
            const cyc = ev.cycle || {};
            const n = r.note || {};
            const symEsc = r.symbol.replace(/'/g, "\\'");
            const wlEsc = r.watchlist.replace(/'/g, "\\'");

            const cycleWindow = (cyc.cycle_start_est || cyc.cycle_end_est)
                ? `${cyc.cycle_start_est || '?'} → ${cyc.cycle_end_est || '?'}`
                : cyc.cycle_type || '';

            const planStr = [
                n.signal ? `<strong>${n.signal}</strong>` : '',
                n.tp1_price_range ? `TP1: ${n.tp1_price_range}` : '',
                n.holding_time ? `${n.holding_time}` : '',
            ].filter(Boolean).join(' · ') || '<span style="color:var(--text-muted)">Add plan…</span>';

            html += `<tr class="data-row" onclick="selectSymbolForChart('${symEsc}')">
                <td>
                    <div style="font-weight:700;color:#fff;">${r.symbol}</div>
                    <div style="font-size:11px;color:var(--text-muted);max-width:190px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">${r.name || ''}</div>
                </td>
                <td><span class="badge badge-neutral">${r.watchlist}</span></td>
                <td class="mono">${fmtNum(r.price, '₹')}</td>
                <td class="mono ${pctClass(r.change_percent)}">${fmtPct(r.change_percent)}</td>
                <td class="mono">
                    <div>${fmtNum(ev.ema_200, '₹')}</div>
                    <div class="${pctClass(ev.ema_200_diff_pct)}" style="font-size:11px;">${fmtPct(ev.ema_200_diff_pct)}</div>
                </td>
                <td class="mono">
                    <div>${fmtNum(ev.intrinsic_value, '₹')}</div>
                    <div class="${pctClass(ev.margin_of_safety_pct)}" style="font-size:11px;">MoS: ${fmtPct(ev.margin_of_safety_pct)}</div>
                </td>
                <td><span class="badge badge-${val.tier || 'neutral'}" title="${val.reason || ''}">${val.status || 'Unrated'}</span></td>
                <td>
                    <div style="font-size:11.5px;font-weight:600;">${cyc.sector || 'Unknown'} (${cyc.cyclicality || '-'})</div>
                    <div style="font-size:11px;color:var(--text-muted);">${cyc.cycle_phase || ''} ${cycleWindow ? '· ' + cycleWindow : ''}</div>
                </td>
                <td style="font-size:11.5px;">${planStr}</td>
                <td style="white-space:nowrap;">
                    <button class="btn btn-secondary btn-sm" onclick="event.stopPropagation(); openNoteModal('${wlEsc}','${symEsc}')">📝 Plan</button>
                    <button class="btn btn-danger btn-sm" onclick="removeSymbol('${wlEsc}','${symEsc}', event)">×</button>
                </td>
            </tr>`;
        });
    });

    html += '</tbody></table>';
    container.innerHTML = html;
}

function renderCards() {
    const container = document.getElementById('cards-container');
    container.innerHTML = filteredRows.map(r => {
        const ev = r.evaluation || {};
        const val = ev.valuation || {};
        const cyc = ev.cycle || {};
        const n = r.note || {};
        const symEsc = r.symbol.replace(/'/g, "\\'");
        const wlEsc = r.watchlist.replace(/'/g, "\\'");
        return `<div class="stock-card" onclick="selectSymbolForChart('${symEsc}')">
            <div class="card-top">
                <div>
                    <div style="font-weight:700;font-size:14px;">${r.symbol} <span class="badge badge-neutral">${r.watchlist}</span></div>
                    <div style="font-size:11px;color:var(--text-muted);">${r.name || ''}</div>
                </div>
                <span class="badge badge-${val.tier || 'neutral'}">${val.status || 'Unrated'}</span>
            </div>
            <div class="card-metrics mono">
                <div><div style="color:var(--text-muted);font-size:10px;">PRICE</div>${fmtNum(r.price, '₹')}</div>
                <div><div style="color:var(--text-muted);font-size:10px;">200-EMA</div><span class="${pctClass(ev.ema_200_diff_pct)}">${fmtPct(ev.ema_200_diff_pct)}</span></div>
                <div><div style="color:var(--text-muted);font-size:10px;">INTRINSIC</div><span class="${pctClass(ev.margin_of_safety_pct)}">${fmtNum(ev.intrinsic_value, '₹')}</span></div>
            </div>
            <div style="font-size:11.5px;color:var(--text-muted);">
                Cycle: <strong>${cyc.cyclicality || '-'}</strong> · ${cyc.cycle_phase || ''} ${n.signal ? `· Signal: <strong style="color:#fff">${n.signal}</strong>` : ''}
            </div>
            <div style="display:flex;justify-content:flex-end;gap:6px;">
                <button class="btn btn-secondary btn-sm" onclick="event.stopPropagation(); openNoteModal('${wlEsc}','${symEsc}')">📝 Plan &amp; Notes</button>
            </div>
        </div>`;
    }).join('');
}

async function selectSymbolForChart(symbol) {
    if (activePaneIdx > 0 && numChartPanes > 1) {
        ensurePaneConfig(activePaneIdx);
        paneConfigs[activePaneIdx].symbol = symbol;
        const sel = document.getElementById(`pane-sym-${activePaneIdx}`);
        if (sel) sel.value = symbol;
        await renderSubPaneChart(activePaneIdx);
        return;
    }
    selectedSymbol = symbol;
    if (paneConfigs[0]) paneConfigs[0].symbol = symbol;
    const sel0 = document.getElementById('pane-sym-0');
    if (sel0) sel0.value = symbol;
    if (!['candlestick', 'heikin_ashi', 'bollinger', 'rsi'].includes(activeChartType)) {
        switchChart('candlestick');
    } else {
        await renderMainChart();
    }
}

function setTimeframe(tf, iv = '1d') {
    activeTimeframe = tf;
    activeInterval = iv;
    document.querySelectorAll('#tf-switcher .tf-btn').forEach(b => {
        b.classList.toggle('active', b.dataset.tf === tf && b.dataset.iv === iv);
    });
    renderMainChart();
}

function setScaleMode(mode) {
    scaleMode = mode;
    document.getElementById('btn-scale-auto')?.classList.toggle('active', mode === 'auto');
    document.getElementById('btn-scale-log')?.classList.toggle('active', mode === 'log');
    renderMainChart();
}

function setChartLayout(mode) {
    const sec = document.getElementById('chart-section');
    sec.classList.remove('is-collapsed', 'is-expanded', 'is-fullscreen');
    if (mode === 'collapsed') sec.classList.add('is-collapsed');
    else if (mode === 'expanded') sec.classList.add('is-expanded');

    document.getElementById('btn-chart-collapse')?.classList.toggle('active', mode === 'collapsed');
    document.getElementById('btn-chart-normal')?.classList.toggle('active', mode === 'normal');
    document.getElementById('btn-chart-expand')?.classList.toggle('active', mode === 'expanded');
    document.getElementById('btn-fullscreen')?.classList.remove('active');
    setTimeout(() => mainChart?.resize(), 60);
}

function toggleChartFullscreen() {
    const sec = document.getElementById('chart-section');
    sec.classList.remove('is-collapsed', 'is-expanded');
    const isFs = sec.classList.toggle('is-fullscreen');
    document.getElementById('btn-fullscreen')?.classList.toggle('active', isFs);
    document.getElementById('btn-chart-collapse')?.classList.remove('active');
    document.getElementById('btn-chart-normal')?.classList.toggle('active', !isFs);
    document.getElementById('btn-chart-expand')?.classList.remove('active');
    if (isFs && sec.requestFullscreen) {
        sec.requestFullscreen().catch(() => {});
    } else if (!isFs && document.fullscreenElement) {
        document.exitFullscreen().catch(() => {});
    }
    setTimeout(() => mainChart?.resize(), 60);
}

async function loadChartDefaults() {
    try {
        const res = await fetch(`${API_BASE}/chart-defaults`);
        if (!res.ok) return;
        const d = await res.json();
        if (d.chart_engine) chartEngine = d.chart_engine;
        if (d.chart_style) activeChartType = d.chart_style;
        if (d.period) activeTimeframe = d.period;
        if (d.interval) activeInterval = d.interval;
        if (d.scale_mode) scaleMode = d.scale_mode;
        if (d.up_color) upColor = d.up_color;
        if (d.down_color) downColor = d.down_color;
        if (d.show_subpanes !== undefined) showSubPanes = !!d.show_subpanes;
        if (d.default_overlays) defaultOverlays = { ...defaultOverlays, ...d.default_overlays };
        const engSel = document.getElementById('chart-engine-select');
        if (engSel) engSel.value = chartEngine;
        document.getElementById('btn-scale-auto')?.classList.toggle('active', scaleMode === 'auto');
        document.getElementById('btn-scale-log')?.classList.toggle('active', scaleMode === 'log');
        document.querySelectorAll('#tf-switcher .tf-btn').forEach(b => {
            b.classList.toggle('active', b.dataset.tf === activeTimeframe && b.dataset.iv === activeInterval);
        });
    } catch (e) { console.error(e); }
}

function setChartEngine(engine) {
    chartEngine = engine;
    const engSel = document.getElementById('chart-engine-select');
    if (engSel) engSel.value = engine;
    renderMainChart();
}

const ENGINE_DESCS = {
    lightweight: 'TradingView Lightweight Charts (Apache 2.0): Native smooth pan, scroll zoom, drag right price axis to scale, Auto/Log scale, candlesticks, volume, EMAs & custom indicators.',
    echarts: 'Apache ECharts: Full interactive drawing tools (Trendline, Fib, Channel, Zone, R:R), Object Tree with Lock/Opacity/Layering, RSI pane, plus Treemap & Sunburst.',
    tradingview_widget: 'TradingView Hosted Widget (tv.js): Official TradingView UI with built-in Pine/Drawings (uses TradingView public feed, not local AZQScreener drawings/indicators).',
    plotly: 'Plotly.js (MIT Open-Source): Scientific/Quant OHLC candlesticks with interactive RangeSlider, EMAs, and box-zoom.',
};

function updateCfgEngineDesc() {
    const val = document.getElementById('cfg-engine')?.value || 'echarts';
    const desc = document.getElementById('cfg-engine-desc');
    if (desc) desc.textContent = ENGINE_DESCS[val] || '';
}

function openConfigModal() {
    document.getElementById('cfg-engine').value = chartEngine;
    document.getElementById('cfg-up-color').value = upColor;
    document.getElementById('cfg-down-color').value = downColor;
    document.getElementById('cfg-panes').value = String(numChartPanes);
    document.getElementById('cfg-scale').value = scaleMode;
    document.getElementById('cfg-tf').value = `${activeTimeframe}|${activeInterval}`;
    document.getElementById('cfg-subpanes').checked = showSubPanes;
    updateCfgEngineDesc();
    document.getElementById('config-modal').classList.remove('hidden');
}

function closeConfigModal() {
    document.getElementById('config-modal').classList.add('hidden');
}

async function saveConfigModal() {
    chartEngine = document.getElementById('cfg-engine').value;
    upColor = document.getElementById('cfg-up-color').value;
    downColor = document.getElementById('cfg-down-color').value;
    const panes = Number(document.getElementById('cfg-panes').value || 1);
    scaleMode = document.getElementById('cfg-scale').value;
    const [tf, iv] = document.getElementById('cfg-tf').value.split('|');
    activeTimeframe = tf;
    activeInterval = iv;
    showSubPanes = document.getElementById('cfg-subpanes').checked;

    const engSel = document.getElementById('chart-engine-select');
    if (engSel) engSel.value = chartEngine;
    document.getElementById('btn-scale-auto')?.classList.toggle('active', scaleMode === 'auto');
    document.getElementById('btn-scale-log')?.classList.toggle('active', scaleMode === 'log');

    await fetch(`${API_BASE}/chart-defaults`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
            chart_engine: chartEngine,
            up_color: upColor,
            down_color: downColor,
            default_panes: panes,
            scale_mode: scaleMode,
            period: activeTimeframe,
            interval: activeInterval,
            show_subpanes: showSubPanes,
        }),
    });
    closeConfigModal();
    if (panes !== numChartPanes) setChartPanes(panes);
    else renderMainChart();
}

async function saveChartDefaults() {
    await fetch(`${API_BASE}/chart-defaults`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
            chart_style: activeChartType,
            period: activeTimeframe,
            interval: activeInterval,
            scale_mode: scaleMode,
            default_overlays: defaultOverlays,
        }),
    });
    alert('Saved current chart style, timeframe, scale & overlays as defaults!');
}

async function getSymbolHistory(symbol, tf, iv = '1d') {
    const key = `${symbol}_${tf}_${iv}`;
    if (!cachedHistory[key]) {
        const res = await fetch(`${API_BASE}/history/${encodeURIComponent(symbol)}?period=${tf}&interval=${iv}`);
        cachedHistory[key] = await res.json();
    }
    return cachedHistory[key];
}

async function getSymbolDrawings(symbol) {
    if (!symbolDrawings[symbol]) {
        const res = await fetch(`${API_BASE}/drawings/${encodeURIComponent(symbol)}`);
        symbolDrawings[symbol] = res.ok ? await res.json() : [];
    }
    return symbolDrawings[symbol];
}

function openIndicatorsCatalog() {
    renderIndicatorsCatalog();
    document.getElementById('indicators-catalog-modal').classList.remove('hidden');
}

function closeIndicatorsCatalog() {
    document.getElementById('indicators-catalog-modal').classList.add('hidden');
}

function setIndCatalogCat(cat) {
    indCatalogCat = cat;
    document.querySelectorAll('.cat-nav-btn').forEach(b => b.classList.toggle('active', b.dataset.cat === cat));
    renderIndicatorsCatalog();
}

function setIndCatalogKind(kind) {
    indCatalogKind = kind;
    document.querySelectorAll('#ind-kind-pills .wl-tab').forEach(b => b.classList.toggle('active', b.dataset.kind === kind));
    renderIndicatorsCatalog();
}

function renderInlineIndicatorsBar() {
    const builtins = [
        { key: 'ema20', label: 'EMA 20' },
        { key: 'ema50', label: 'EMA 50' },
        { key: 'ema200', label: 'EMA 200' },
        { key: 'patterns', label: 'Patterns' },
    ];
    const activeCount = builtins.filter(b => defaultOverlays[b.key]).length + customIndicators.filter(i => i.enabled).length;
    const menuBtn = document.getElementById('btn-indicators-menu');
    if (menuBtn) menuBtn.textContent = `ƒx Indicators (${activeCount})`;
}

function renderIndicatorsCatalog() {
    const box = document.getElementById('ind-catalog-rows');
    if (!box) return;
    const q = (document.getElementById('ind-catalog-search')?.value || '').trim().toLowerCase();

    const builtins = [
        { id: '__ema20', name: 'EMA 20 (Exponential Moving Average)', category: 'Technicals', kind: 'Indicator', favorite: true, builtinKey: 'ema20', enabled: !!defaultOverlays.ema20 },
        { id: '__ema50', name: 'EMA 50 (Medium Trend)', category: 'Technicals', kind: 'Indicator', favorite: true, builtinKey: 'ema50', enabled: !!defaultOverlays.ema50 },
        { id: '__ema200', name: 'EMA 200 (Long-Term Trend)', category: 'Technicals', kind: 'Indicator', favorite: true, builtinKey: 'ema200', enabled: !!defaultOverlays.ema200 },
        { id: '__patterns', name: 'Candlestick Patterns (Engulfing, Hammer, Doji)', category: 'Technicals', kind: 'Indicator', favorite: true, builtinKey: 'patterns', enabled: !!defaultOverlays.patterns },
    ];

    const allItems = [
        ...builtins,
        ...customIndicators.map(i => ({ ...i, category: i.category || 'Technicals', kind: i.kind || 'Indicator' })),
    ];

    const filtered = allItems.filter(it => {
        if (q && !it.name.toLowerCase().includes(q)) return false;
        if (indCatalogKind !== 'ALL' && it.kind !== indCatalogKind) return false;
        if (indCatalogCat === 'Favorites' && !it.favorite) return false;
        if (indCatalogCat !== 'ALL' && indCatalogCat !== 'Favorites' && it.category !== indCatalogCat) return false;
        return true;
    });

    if (!filtered.length) {
        box.innerHTML = '<div style="padding:20px;text-align:center;color:var(--text-muted);">No matching indicators found.</div>';
        return;
    }

    box.innerHTML = filtered.map(it => {
        const star = it.favorite ? '★' : '☆';
        const starCol = it.favorite ? '#fbbf24' : 'var(--text-muted)';
        const toggleCall = it.builtinKey
            ? `toggleBuiltinOverlay('${it.builtinKey}')`
            : `toggleIndicatorEnabled('${it.id}', ${!it.enabled})`;
        return `<div class="ind-cat-row ${it.enabled ? 'is-active' : ''}" onclick="${toggleCall}">
            <span style="color:${starCol};font-size:15px;cursor:pointer;" onclick="event.stopPropagation(); ${it.builtinKey ? '' : `toggleIndicatorFavorite('${it.id}')`}">${star}</span>
            <span style="flex:1;font-size:13px;font-weight:500;">${it.name}</span>
            <span style="font-size:11px;color:var(--text-muted);">${it.category}</span>
            <span class="badge ${it.enabled ? 'badge-safe' : 'badge-neutral'}">${it.enabled ? 'Applied ✓' : '+ Apply'}</span>
            ${it.builtinKey ? '' : `<button class="btn btn-secondary btn-sm" onclick="event.stopPropagation(); closeIndicatorsCatalog(); openIndicatorStudio(); selectIndicatorForEdit('${it.id}');">Edit</button>`}
        </div>`;
    }).join('');
}

async function toggleIndicatorFavorite(id) {
    const ind = customIndicators.find(i => i.id === id);
    if (!ind) return;
    ind.favorite = !ind.favorite;
    await fetch(`${API_BASE}/indicators`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(ind),
    });
    renderIndicatorsCatalog();
}

function toggleBuiltinOverlay(key) {
    defaultOverlays[key] = !defaultOverlays[key];
    renderInlineIndicatorsBar();
    renderIndicatorsCatalog();
    renderMainChart();
}

function setDrawTool(tool) {
    activeDrawTool = tool;
    pendingDrawPoint = null;
    previewDrawPoint = null;
    document.querySelectorAll('#drawing-toolbar .rail-btn[data-tool]').forEach(b => {
        b.classList.toggle('active', b.dataset.tool === tool);
    });
    const banner = document.getElementById('draw-status-banner');
    const canvasEl = document.getElementById('main-chart');
    if (tool === 'none') {
        if (banner) banner.style.display = 'none';
        if (canvasEl) canvasEl.style.cursor = 'default';
    } else {
        const oneClick = ['hline', 'vline', 'callout'].includes(tool);
        if (banner) {
            banner.style.display = 'block';
            banner.textContent = oneClick
                ? `Draw [${tool.toUpperCase()}]: Click anywhere on the chart to place (Esc to cancel)`
                : `Draw [${tool.toUpperCase()}]: Click Point 1 on the chart (Esc to cancel)`;
        }
        if (canvasEl) canvasEl.style.cursor = 'crosshair';
    }
    // Toggle inside pan/zoom off while drawing so clicks don't accidentally drag the chart
    if (mainChart && ['candlestick', 'heikin_ashi', 'bollinger', 'rsi'].includes(activeChartType)) {
        mainChart.setOption({
            dataZoom: [
                { type: 'inside', xAxisIndex: [0, 1], disabled: tool !== 'none' },
                {},
                { type: 'inside', yAxisIndex: 0, disabled: tool !== 'none' },
                {},
            ],
        });
    }
}

async function pixelToChartCoord(offsetX, offsetY) {
    const pt = [offsetX, offsetY];
    if (!mainChart || !mainChart.containPixel({ seriesIndex: 0 }, pt)) return null;
    const coord = mainChart.convertFromPixel({ seriesIndex: 0 }, pt);
    if (!coord) return null;
    const hist = await getSymbolHistory(selectedSymbol, activeTimeframe, activeInterval);
    const dates = hist.dates || [];
    if (!dates.length) return null;
    const idx = Math.max(0, Math.min(dates.length - 1, Math.round(coord[0])));
    return { date: dates[idx], price: Number(coord[1].toFixed(2)), idx, dates };
}

function findHitDrawing(pt) {
    if (!selectedSymbol || !mainChart) return null;
    const list = symbolDrawings[selectedSymbol] || [];
    const hitTolPx = 12;
    const clickPx = mainChart.convertToPixel({ seriesIndex: 0 }, [pt.idx, pt.price]);
    if (!clickPx) return null;

    for (let i = list.length - 1; i >= 0; i--) {
        const d = list[i];
        if (d.type === 'hline' && d.price != null) {
            const pPx = mainChart.convertToPixel({ seriesIndex: 0 }, [pt.idx, Number(d.price)]);
            if (pPx && Math.abs(pPx[1] - clickPx[1]) <= hitTolPx) return { drawing: d, anchor: 'price' };
        } else if (d.type === 'vline' && d.date) {
            const dIdx = pt.dates.indexOf(d.date);
            if (dIdx >= 0) {
                const dPx = mainChart.convertToPixel({ seriesIndex: 0 }, [dIdx, pt.price]);
                if (dPx && Math.abs(dPx[0] - clickPx[0]) <= hitTolPx) return { drawing: d, anchor: 'date' };
            }
        } else if (d.p1) {
            const i1 = pt.dates.indexOf(d.p1.date);
            if (i1 >= 0) {
                const p1Px = mainChart.convertToPixel({ seriesIndex: 0 }, [i1, Number(d.p1.price)]);
                if (p1Px && Math.hypot(p1Px[0] - clickPx[0], p1Px[1] - clickPx[1]) <= hitTolPx + 4) {
                    return { drawing: d, anchor: 'p1' };
                }
            }
            if (d.p2) {
                const i2 = pt.dates.indexOf(d.p2.date);
                if (i2 >= 0) {
                    const p2Px = mainChart.convertToPixel({ seriesIndex: 0 }, [i2, Number(d.p2.price)]);
                    if (p2Px && Math.hypot(p2Px[0] - clickPx[0], p2Px[1] - clickPx[1]) <= hitTolPx + 4) {
                        return { drawing: d, anchor: 'p2' };
                    }
                    // Also check distance to segment for trendline/ray/channel
                    if (p1Px && p2Px) {
                        const dx = p2Px[0] - p1Px[0], dy = p2Px[1] - p1Px[1];
                        const len2 = dx * dx + dy * dy;
                        if (len2 > 0) {
                            const t = Math.max(0, Math.min(1, ((clickPx[0] - p1Px[0]) * dx + (clickPx[1] - p1Px[1]) * dy) / len2));
                            const projX = p1Px[0] + t * dx, projY = p1Px[1] + t * dy;
                            if (Math.hypot(clickPx[0] - projX, clickPx[1] - projY) <= hitTolPx) {
                                return { drawing: d, anchor: 'p2' };
                            }
                        }
                    }
                }
            }
        }
    }
    return null;
}

async function handleChartMouseDown(params) {
    if (activeDrawTool !== 'none' || !selectedSymbol) return;
    const pt = await pixelToChartCoord(params.offsetX, params.offsetY);
    if (!pt) return;
    const hit = findHitDrawing(pt);
    if (hit && !hit.drawing.locked) {
        draggingDrawing = { id: hit.drawing.id, anchor: hit.anchor, moved: false };
        mainChart.setOption({ dataZoom: [{ type: 'inside', xAxisIndex: [0, 1], disabled: true }, {}, { type: 'inside', yAxisIndex: 0, disabled: true }, {}] });
    }
}

async function handleChartMouseMove(params) {
    if (draggingDrawing && selectedSymbol) {
        const pt = await pixelToChartCoord(params.offsetX, params.offsetY);
        if (!pt) return;
        const d = (symbolDrawings[selectedSymbol] || []).find(x => x.id === draggingDrawing.id);
        if (!d) return;
        draggingDrawing.moved = true;
        if (draggingDrawing.anchor === 'price') {
            d.price = pt.price;
            d.label = `S/R ₹${pt.price}`;
        } else if (draggingDrawing.anchor === 'date') {
            d.date = pt.date;
            d.label = pt.date;
        } else if (draggingDrawing.anchor === 'p1') {
            d.p1 = { date: pt.date, price: pt.price };
        } else if (draggingDrawing.anchor === 'p2') {
            d.p2 = { date: pt.date, price: pt.price };
        }
        const { markLines, markAreas } = buildDrawingOverlays(symbolDrawings[selectedSymbol], pt.dates, selectedSymbol);
        mainChart.setOption({ series: [{ markLine: { symbol: ['none', 'none'], animation: false, data: markLines }, markArea: { animation: false, data: markAreas } }] });
        return;
    }

    if (activeDrawTool === 'none' || !pendingDrawPoint || !selectedSymbol) return;
    const pt = await pixelToChartCoord(params.offsetX, params.offsetY);
    if (!pt) return;
    previewDrawPoint = pt;

    const banner = document.getElementById('draw-status-banner');
    if (banner) {
        banner.textContent = `Draw [${activeDrawTool.toUpperCase()}]: P1 (${pendingDrawPoint.date}, ₹${pendingDrawPoint.price}) → Click P2 (${pt.date}, ₹${pt.price}) · Esc to cancel`;
    }

    const color = document.getElementById('draw-color')?.value || '#38bdf8';
    const style = document.getElementById('draw-style')?.value || 'solid';
    const previewObj = { type: activeDrawTool, p1: pendingDrawPoint, p2: previewDrawPoint, color, style };
    const existing = symbolDrawings[selectedSymbol] || [];
    const { markLines, markAreas } = buildDrawingOverlays([...existing, previewObj], pt.dates, selectedSymbol);
    mainChart.setOption({
        series: [{
            markLine: { symbol: ['none', 'none'], animation: false, data: markLines },
            markArea: { animation: false, data: markAreas },
        }],
    });
}

async function handleChartMouseUp() {
    if (!draggingDrawing || !selectedSymbol) return;
    const { id, moved } = draggingDrawing;
    draggingDrawing = null;
    mainChart.setOption({ dataZoom: [{ type: 'inside', xAxisIndex: [0, 1], disabled: false }, {}, { type: 'inside', yAxisIndex: 0, disabled: false }, {}] });
    if (moved) {
        const d = (symbolDrawings[selectedSymbol] || []).find(x => x.id === id);
        if (d) {
            await fetch(`${API_BASE}/drawings/${encodeURIComponent(selectedSymbol)}/${encodeURIComponent(id)}`, {
                method: 'PUT',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(d),
            });
            renderObjectTree();
        }
    }
}

async function handleChartCanvasClick(params) {
    if (activeDrawTool === 'none') {
        if (!selectedSymbol) return;
        const pt = await pixelToChartCoord(params.offsetX, params.offsetY);
        if (!pt) return;
        const hit = findHitDrawing(pt);
        if (hit) openEditDrawingModal(hit.drawing.id);
        return;
    }
    if (!selectedSymbol) return;
    const pt = await pixelToChartCoord(params.offsetX, params.offsetY);
    if (!pt) return;
    const { date: dateStr, price: priceVal, idx } = pt;
    const color = document.getElementById('draw-color')?.value || '#38bdf8';
    const style = document.getElementById('draw-style')?.value || 'solid';

    const saveAndRender = async (payload) => {
        const created = await fetch(`${API_BASE}/drawings/${encodeURIComponent(selectedSymbol)}`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload),
        }).then(r => r.json());
        (symbolDrawings[selectedSymbol] ||= []).push(created);
        pendingDrawPoint = null;
        previewDrawPoint = null;
        setDrawTool('none');
        renderMainChart();
    };

    if (activeDrawTool === 'hline') {
        await saveAndRender({ type: 'hline', price: priceVal, label: `S/R ₹${priceVal}`, color, style });
    } else if (activeDrawTool === 'vline') {
        await saveAndRender({ type: 'vline', date: dateStr, label: dateStr, color, style });
    } else if (activeDrawTool === 'callout') {
        const txt = prompt('Enter chart note / callout text:', 'Key Pivot');
        if (!txt) { setDrawTool('none'); return; }
        await saveAndRender({ type: 'callout', p1: { date: dateStr, price: priceVal }, text: txt, color });
    } else {
        if (!pendingDrawPoint) {
            pendingDrawPoint = { date: dateStr, price: priceVal, idx };
            const banner = document.getElementById('draw-status-banner');
            if (banner) banner.textContent = `Draw [${activeDrawTool.toUpperCase()}]: P1 set (${dateStr}, ₹${priceVal}) — Move mouse & click Point 2`;
            return;
        }
        await saveAndRender({
            type: activeDrawTool,
            p1: pendingDrawPoint,
            p2: { date: dateStr, price: priceVal, idx },
            color,
            style,
        });
    }
}

function openEditDrawingModal(id) {
    if (!selectedSymbol) return;
    const d = (symbolDrawings[selectedSymbol] || []).find(x => x.id === id);
    if (!d) return;
    document.getElementById('ed-id').value = d.id;
    document.getElementById('ed-type').value = d.type;
    document.getElementById('ed-title').textContent = `Edit ${d.type.toUpperCase()}`;
    document.getElementById('ed-subtitle').textContent = `${selectedSymbol} · ID: ${d.id}`;
    document.getElementById('ed-label').value = d.label || d.text || '';
    document.getElementById('ed-color').value = (d.color && d.color.startsWith('#')) ? d.color : '#38bdf8';
    document.getElementById('ed-style').value = d.style || 'solid';

    const hasPrice = d.type === 'hline';
    const hasDate = d.type === 'vline';
    const hasP1 = !!d.p1;
    const hasP2 = !!d.p2;
    document.getElementById('ed-price-wrap').style.display = hasPrice ? 'flex' : 'none';
    document.getElementById('ed-date-wrap').style.display = hasDate ? 'flex' : 'none';
    document.getElementById('ed-p1-wrap').style.display = hasP1 ? 'grid' : 'none';
    document.getElementById('ed-p2-wrap').style.display = hasP2 ? 'grid' : 'none';

    const op = d.opacity ?? 0.9;
    document.getElementById('ed-opacity').value = op;
    document.getElementById('ed-opacity-val').textContent = `${Math.round(op * 100)}%`;
    document.getElementById('ed-z').value = d.z_index ?? 10;
    document.getElementById('ed-locked').checked = !!d.locked;

    if (hasPrice) document.getElementById('ed-price').value = d.price ?? '';
    if (hasDate) document.getElementById('ed-date').value = d.date ?? '';
    if (hasP1) {
        document.getElementById('ed-p1-date').value = d.p1.date || '';
        document.getElementById('ed-p1-price').value = d.p1.price ?? '';
    }
    if (hasP2) {
        document.getElementById('ed-p2-date').value = d.p2.date || '';
        document.getElementById('ed-p2-price').value = d.p2.price ?? '';
    }
    document.getElementById('edit-drawing-modal').classList.remove('hidden');
}

function closeEditDrawingModal() {
    document.getElementById('edit-drawing-modal').classList.add('hidden');
}

async function saveEditedDrawing() {
    const id = document.getElementById('ed-id').value;
    const type = document.getElementById('ed-type').value;
    const label = document.getElementById('ed-label').value.trim();
    const color = document.getElementById('ed-color').value;
    const style = document.getElementById('ed-style').value;

    const payload = {
        type,
        color,
        style,
        opacity: Number(document.getElementById('ed-opacity').value || 0.9),
        z_index: Number(document.getElementById('ed-z').value || 10),
        locked: document.getElementById('ed-locked').checked,
    };
    if (type === 'callout') payload.text = label;
    else payload.label = label;

    if (type === 'hline') payload.price = Number(document.getElementById('ed-price').value);
    if (type === 'vline') payload.date = document.getElementById('ed-date').value;
    if (document.getElementById('ed-p1-wrap').style.display !== 'none') {
        payload.p1 = { date: document.getElementById('ed-p1-date').value, price: Number(document.getElementById('ed-p1-price').value) };
    }
    if (document.getElementById('ed-p2-wrap').style.display !== 'none') {
        payload.p2 = { date: document.getElementById('ed-p2-date').value, price: Number(document.getElementById('ed-p2-price').value) };
    }

    const updated = await fetch(`${API_BASE}/drawings/${encodeURIComponent(selectedSymbol)}/${encodeURIComponent(id)}`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
    }).then(r => r.json());

    const list = symbolDrawings[selectedSymbol] || [];
    const idx = list.findIndex(x => x.id === id);
    if (idx >= 0) list[idx] = updated;
    closeEditDrawingModal();
    renderMainChart();
}

async function deleteEditingDrawing() {
    const id = document.getElementById('ed-id').value;
    closeEditDrawingModal();
    await deleteDrawingById(id);
}

async function deleteDrawingById(id) {
    if (!selectedSymbol) return;
    await fetch(`${API_BASE}/drawings/${encodeURIComponent(selectedSymbol)}/${encodeURIComponent(id)}`, { method: 'DELETE' });
    symbolDrawings[selectedSymbol] = (symbolDrawings[selectedSymbol] || []).filter(d => d.id !== id);
    renderMainChart();
}

function toggleObjectTree() {
    const drawer = document.getElementById('object-tree-drawer');
    if (!drawer) return;
    drawer.classList.toggle('hidden');
    document.getElementById('btn-obj-tree')?.classList.toggle('active', !drawer.classList.contains('hidden'));
    renderObjectTree();
    setTimeout(() => mainChart?.resize(), 50);
}

async function toggleDrawingLock(id) {
    if (!selectedSymbol) return;
    const d = (symbolDrawings[selectedSymbol] || []).find(x => x.id === id);
    if (!d) return;
    d.locked = !d.locked;
    await fetch(`${API_BASE}/drawings/${encodeURIComponent(selectedSymbol)}/${encodeURIComponent(id)}`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(d),
    });
    renderObjectTree();
}

async function moveDrawingLayer(id, zVal) {
    if (!selectedSymbol) return;
    const d = (symbolDrawings[selectedSymbol] || []).find(x => x.id === id);
    if (!d) return;
    d.z_index = zVal;
    await fetch(`${API_BASE}/drawings/${encodeURIComponent(selectedSymbol)}/${encodeURIComponent(id)}`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(d),
    });
    renderObjectTree();
    renderMainChart();
}

function renderObjectTree() {
    const listEl = document.getElementById('object-tree-list');
    if (!listEl) return;
    const drawings = [...(symbolDrawings[selectedSymbol] || [])].sort((a, b) => (b.z_index ?? 10) - (a.z_index ?? 10));
    const btn = document.getElementById('btn-obj-tree');
    if (btn) btn.title = `Object Tree (${drawings.length})`;
    if (!drawings.length) {
        listEl.innerHTML = '<div style="font-size:11px;color:var(--text-muted);padding:10px;text-align:center;">No objects drawn on this symbol yet.</div>';
        return;
    }
    listEl.innerHTML = drawings.map(d => {
        const lbl = d.label || d.text || `${d.type.toUpperCase()} (${d.p1?.price ?? d.price ?? d.date ?? ''})`;
        return `<div class="obj-row">
            <span style="width:8px;height:8px;border-radius:50%;background:${d.color || '#38bdf8'};flex-shrink:0;"></span>
            <div style="flex:1;min-width:0;cursor:pointer;" onclick="openEditDrawingModal('${d.id}')" title="ID: ${d.id} · Z:${d.z_index ?? 10}">
                <div style="font-weight:600;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">${lbl}</div>
                <div style="font-size:9.5px;color:var(--text-muted);">${d.id} · ${Math.round((d.opacity ?? 0.9) * 100)}% · Z:${d.z_index ?? 10}</div>
            </div>
            <button class="btn btn-secondary btn-sm" style="padding:1px 4px;font-size:10px;" onclick="toggleDrawingLock('${d.id}')" title="${d.locked ? 'Unlock' : 'Lock'}">${d.locked ? '🔒' : '🔓'}</button>
            <button class="btn btn-secondary btn-sm" style="padding:1px 4px;font-size:10px;" onclick="moveDrawingLayer('${d.id}', ${(d.z_index ?? 10) + 5})" title="Bring Forward">▲</button>
            <button class="btn btn-danger btn-sm" style="padding:1px 4px;font-size:10px;" onclick="deleteDrawingById('${d.id}')" title="Delete">×</button>
        </div>`;
    }).join('');
}

function renderActiveDrawingsStrip(drawings) {
    renderObjectTree();
}

async function saveNamedSymbolLayout() {
    if (!selectedSymbol) return;
    const name = prompt(`Save layout name for ${selectedSymbol}:`, 'My Setup 1');
    if (!name || !name.trim()) return;
    const drawings = await getSymbolDrawings(selectedSymbol);
    const activeInds = customIndicators.filter(i => i.enabled).map(i => i.id);
    await fetch(`${API_BASE}/layouts/${encodeURIComponent(selectedSymbol)}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ name: name.trim(), drawings, indicators: activeInds }),
    });
    alert(`Saved layout "${name.trim()}" for ${selectedSymbol}!`);
}

async function toggleLayoutsMenu(e) {
    if (e) e.stopPropagation();
    const pop = document.getElementById('layouts-popover');
    if (!pop || !selectedSymbol) return;
    pop.classList.toggle('hidden');
    if (pop.classList.contains('hidden')) return;
    const layouts = await fetch(`${API_BASE}/layouts/${encodeURIComponent(selectedSymbol)}`).then(r => r.json());
    if (!layouts.length) {
        pop.innerHTML = `<div style="font-size:11.5px;color:var(--text-muted);padding:6px;">No saved layouts for ${selectedSymbol}. Click 💾 Save first.</div>`;
        return;
    }
    pop.innerHTML = `<div style="font-size:11px;font-weight:700;color:var(--blue);margin-bottom:6px;">SAVED LAYOUTS (${selectedSymbol})</div>` +
        layouts.map(l => `<div class="ind-item" style="justify-content:space-between;">
            <span style="flex:1;" onclick="loadNamedSymbolLayout('${l.name.replace(/'/g, "\\'")}')">📂 ${l.name} (${(l.drawings || []).length} obj)</span>
            <a href="#" onclick="event.preventDefault(); deleteNamedSymbolLayout('${l.name.replace(/'/g, "\\'")}')" style="color:#f87171;text-decoration:none;">×</a>
        </div>`).join('');
}

async function loadNamedSymbolLayout(name) {
    if (!selectedSymbol) return;
    const layouts = await fetch(`${API_BASE}/layouts/${encodeURIComponent(selectedSymbol)}`).then(r => r.json());
    const found = layouts.find(l => l.name === name);
    if (!found) return;
    await fetch(`${API_BASE}/drawings/${encodeURIComponent(selectedSymbol)}`, { method: 'DELETE' });
    symbolDrawings[selectedSymbol] = [];
    for (const d of (found.drawings || [])) {
        const created = await fetch(`${API_BASE}/drawings/${encodeURIComponent(selectedSymbol)}`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(d),
        }).then(r => r.json());
        symbolDrawings[selectedSymbol].push(created);
    }
    document.getElementById('layouts-popover')?.classList.add('hidden');
    renderMainChart();
}

async function deleteNamedSymbolLayout(name) {
    if (!selectedSymbol) return;
    await fetch(`${API_BASE}/layouts/${encodeURIComponent(selectedSymbol)}/${encodeURIComponent(name)}`, { method: 'DELETE' });
    toggleLayoutsMenu();
}

const PANE_TF_OPTIONS = [
    { label: '1m', tf: '1m', iv: '1m' },
    { label: '5m', tf: '5m', iv: '5m' },
    { label: '15m', tf: '15m', iv: '15m' },
    { label: '1H', tf: '1h', iv: '60m' },
    { label: '3M', tf: '3m', iv: '1d' },
    { label: '6M', tf: '6m', iv: '1d' },
    { label: '1Y', tf: '1y', iv: '1d' },
    { label: '2Y', tf: '2y', iv: '1d' },
    { label: '5Y', tf: '5y', iv: '1d' },
    { label: 'MAX', tf: 'max', iv: '1d' },
];

function ensurePaneConfig(idx) {
    const syms = evaluatedRows.map(r => r.symbol);
    const fallback = syms[idx % Math.max(1, syms.length)] || selectedSymbol || 'INFY.NS';
    if (!paneConfigs[idx]) {
        paneConfigs[idx] = { symbol: idx === 0 ? (selectedSymbol || fallback) : fallback, tf: activeTimeframe, iv: activeInterval };
    }
    return paneConfigs[idx];
}

function buildPaneTopbarHtml(idx) {
    const cfg = ensurePaneConfig(idx);
    const allSyms = [...new Set([cfg.symbol, ...evaluatedRows.map(r => r.symbol)].filter(Boolean))];
    const curTfVal = `${cfg.tf}|${cfg.iv}`;
    return `
        <span style="font-weight:700;color:var(--blue);">#${idx + 1}</span>
        <select id="pane-sym-${idx}" class="pane-select" onclick="event.stopPropagation()" onchange="updatePaneSymbol(${idx}, this.value)">
            ${allSyms.map(s => `<option value="${s}" ${s === cfg.symbol ? 'selected' : ''}>${s}</option>`).join('')}
        </select>
        <select id="pane-tf-${idx}" class="pane-select" onclick="event.stopPropagation()" onchange="updatePaneTimeframe(${idx}, this.value)">
            ${PANE_TF_OPTIONS.map(o => `<option value="${o.tf}|${o.iv}" ${`${o.tf}|${o.iv}` === curTfVal ? 'selected' : ''}>${o.label}</option>`).join('')}
        </select>
        ${idx > 0 ? `<button class="btn btn-secondary btn-sm" style="margin-left:auto;padding:1px 6px;font-size:10px;" onclick="event.stopPropagation(); removeChartPane(${idx})" title="Close Pane">×</button>` : ''}
    `;
}

async function updatePaneSymbol(idx, sym) {
    ensurePaneConfig(idx).symbol = sym;
    if (idx === 0) {
        selectedSymbol = sym;
        await renderMainChart();
    } else {
        await renderSubPaneChart(idx);
    }
}

async function updatePaneTimeframe(idx, val) {
    const [tf, iv] = val.split('|');
    const cfg = ensurePaneConfig(idx);
    cfg.tf = tf;
    cfg.iv = iv;
    if (idx === 0) {
        setTimeframe(tf, iv);
    } else {
        await renderSubPaneChart(idx);
    }
}

function removeChartPane(idx) {
    if (numChartPanes <= 1) return;
    paneConfigs.splice(idx, 1);
    setChartPanes(numChartPanes - 1);
}

function setChartPanes(n) {
    numChartPanes = Math.max(1, Math.min(12, n));
    const grid = document.getElementById('charts-grid');
    grid.className = `charts-grid ${[1, 2, 4, 6].includes(numChartPanes) ? `panes-${numChartPanes}` : 'panes-many'}`;
    [1, 2, 4, 6].forEach(k => document.getElementById(`btn-panes-${k}`)?.classList.toggle('active', k === numChartPanes));

    // Dispose old sub-charts and rebuild sub-pane DOM cleanly
    Object.values(subCharts).forEach(ch => ch?.dispose());
    subCharts = {};
    grid.querySelectorAll('.chart-pane[data-pane]:not([data-pane="0"])').forEach(el => el.remove());

    const bar0 = document.getElementById('pane-topbar-0');
    if (bar0) {
        if (numChartPanes > 1) {
            bar0.style.display = 'flex';
            bar0.innerHTML = buildPaneTopbarHtml(0);
        } else {
            bar0.style.display = 'none';
        }
    }

    for (let idx = 1; idx < numChartPanes; idx++) {
        ensurePaneConfig(idx);
        const paneEl = document.createElement('div');
        paneEl.className = `chart-pane ${activePaneIdx === idx ? 'active-pane' : ''}`;
        paneEl.dataset.pane = String(idx);
        paneEl.onclick = () => focusChartPane(idx);
        paneEl.innerHTML = `
            <div class="pane-topbar" id="pane-topbar-${idx}">${buildPaneTopbarHtml(idx)}</div>
            <div id="sub-chart-${idx}" class="chart-canvas"></div>
        `;
        grid.appendChild(paneEl);
        subCharts[idx] = echarts.init(document.getElementById(`sub-chart-${idx}`));
        renderSubPaneChart(idx);
    }
    setTimeout(() => {
        mainChart?.resize();
        Object.values(subCharts).forEach(ch => ch?.resize());
    }, 60);
}

function focusChartPane(idx) {
    activePaneIdx = idx;
    document.querySelectorAll('#charts-grid .chart-pane').forEach((el) => {
        el.classList.toggle('active-pane', Number(el.dataset.pane) === idx);
    });
}

async function renderSubPaneChart(idx) {
    const chart = subCharts[idx];
    const cfg = ensurePaneConfig(idx);
    if (!chart) return;
    const data = await getSymbolHistory(cfg.symbol, cfg.tf, cfg.iv);
    chart.setOption({
        backgroundColor: 'transparent',
        tooltip: { trigger: 'axis', axisPointer: { type: 'cross' } },
        grid: { left: '3%', right: '76px', top: '16px', bottom: '32px' },
        xAxis: { type: 'category', data: data.dates || [], axisLabel: { color: '#94a3b8', fontSize: 10 } },
        yAxis: {
            position: 'right',
            scale: true,
            min: (v) => Number((v.min * 0.99).toFixed(2)),
            max: (v) => Number((v.max * 1.01).toFixed(2)),
            axisLabel: { color: '#94a3b8', fontSize: 10 },
            splitLine: { lineStyle: { color: 'rgba(148,163,184,0.1)' } },
        },
        dataZoom: [
            { type: 'inside', xAxisIndex: [0], start: (cfg.tf === 'max' || cfg.tf === '10y') ? 0 : 25, end: 100 },
            { type: 'inside', yAxisIndex: 0 },
        ],
        series: [
            { name: cfg.symbol, type: 'candlestick', data: data.ohlc || [], itemStyle: { color: '#10b981', color0: '#ef4444', borderColor: '#10b981', borderColor0: '#ef4444' } },
            { name: 'EMA 50', type: 'line', data: data.ema50 || [], showSymbol: false, lineStyle: { width: 1.2, color: '#f59e0b' } },
            { name: 'EMA 200', type: 'line', data: data.ema200 || [], showSymbol: false, lineStyle: { width: 1.5, color: '#ef4444' } },
        ],
    }, true);
    chart.resize();
}

async function undoLastDrawing() {
    if (!selectedSymbol) return;
    const list = await getSymbolDrawings(selectedSymbol);
    if (!list.length) return;
    const last = list[list.length - 1];
    await fetch(`${API_BASE}/drawings/${encodeURIComponent(selectedSymbol)}/${encodeURIComponent(last.id)}`, { method: 'DELETE' });
    list.pop();
    renderMainChart();
}

async function clearAllDrawings() {
    if (!selectedSymbol) return;
    await fetch(`${API_BASE}/drawings/${encodeURIComponent(selectedSymbol)}`, { method: 'DELETE' });
    symbolDrawings[selectedSymbol] = [];
    renderMainChart();
}

async function renderMainChart() {
    const patStrip = document.getElementById('pattern-strip');
    const tfBox = document.getElementById('tf-switcher');
    const drawRail = document.getElementById('drawing-toolbar');
    const indMenu = document.getElementById('btn-indicators-menu');
    const isSymbolChart = ['candlestick', 'heikin_ashi', 'bollinger', 'rsi'].includes(activeChartType);
    if (tfBox) tfBox.style.display = isSymbolChart ? 'flex' : 'none';
    if (drawRail) drawRail.style.display = (isSymbolChart && (chartEngine === 'echarts' || chartEngine === 'lightweight')) ? 'flex' : 'none';
    if (indMenu) indMenu.style.display = (isSymbolChart && chartEngine !== 'tradingview_widget') ? 'inline-block' : 'none';

    if (isSymbolChart && selectedSymbol) {
        await renderSymbolTradingViewChart(selectedSymbol, activeChartType);
        return;
    }
    ensureMainECharts();
    if (patStrip) patStrip.innerHTML = '<span style="font-size:11.5px;color:var(--text-muted);">Click any symbol row/card to inspect TradingView Candlestick Patterns, EMAs, Bollinger &amp; RSI</span>';

    const top = filteredRows.slice(0, 25);
    if (activeChartType === 'intrinsic') {
        mainChart.setOption({
            backgroundColor: 'transparent',
            tooltip: { trigger: 'axis' },
            legend: { data: ['Price (₹)', 'Intrinsic Value (₹)'], textStyle: { color: '#94a3b8' } },
            xAxis: { type: 'category', data: top.map(r => r.symbol), axisLabel: { color: '#94a3b8', rotate: 30 } },
            yAxis: { type: 'value', axisLabel: { color: '#94a3b8' }, splitLine: { lineStyle: { color: 'rgba(148,163,184,0.1)' } } },
            series: [
                { name: 'Price (₹)', type: 'bar', data: top.map(r => r.price || 0), itemStyle: { color: '#6366f1' } },
                { name: 'Intrinsic Value (₹)', type: 'bar', data: top.map(r => r.evaluation?.intrinsic_value || 0), itemStyle: { color: '#10b981' } },
            ],
        }, true);
    } else if (activeChartType === 'ema200') {
        mainChart.setOption({
            backgroundColor: 'transparent',
            tooltip: { trigger: 'axis' },
            legend: { data: ['vs 200-EMA %', 'vs 50-EMA %'], textStyle: { color: '#94a3b8' } },
            xAxis: { type: 'category', data: top.map(r => r.symbol), axisLabel: { color: '#94a3b8', rotate: 30 } },
            yAxis: { type: 'value', axisLabel: { color: '#94a3b8', formatter: '{value}%' }, splitLine: { lineStyle: { color: 'rgba(148,163,184,0.1)' } } },
            series: [
                { name: 'vs 200-EMA %', type: 'bar', data: top.map(r => r.evaluation?.ema_200_diff_pct ?? 0), itemStyle: { color: p => p.value >= 0 ? '#10b981' : '#ef4444' } },
                { name: 'vs 50-EMA %', type: 'line', data: top.map(r => r.evaluation?.ema_50_diff_pct ?? 0), itemStyle: { color: '#38bdf8' } },
            ],
        }, true);
    } else if (activeChartType === 'treemap') {
        mainChart.setOption(buildTreemapOption(), true);
    } else if (activeChartType === 'sunburst') {
        mainChart.setOption(buildSunburstOption(), true);
    } else if (activeChartType === 'risk') {
        const pts = filteredRows
            .filter(r => r.drop_from_52w_high_pct !== null && r.evaluation?.margin_of_safety_pct !== null)
            .map(r => [r.drop_from_52w_high_pct, r.evaluation.margin_of_safety_pct, r.symbol]);
        mainChart.setOption({
            backgroundColor: 'transparent',
            tooltip: { formatter: p => `${p.data[2]}<br/>52W Drop: ${p.data[0]}%<br/>Margin of Safety: ${p.data[1]}%` },
            xAxis: { name: '52W High Drop %', nameTextStyle: { color: '#94a3b8' }, axisLabel: { color: '#94a3b8' } },
            yAxis: { name: 'Margin of Safety %', nameTextStyle: { color: '#94a3b8' }, axisLabel: { color: '#94a3b8' } },
            series: [{ type: 'scatter', symbolSize: 12, data: pts, itemStyle: { color: '#38bdf8' } }],
        }, true);
    }
}

function buildSunburstOption() {
    const sectorMap = {};
    filteredRows.forEach(r => {
        const sec = r.sector || 'Unknown';
        const valTier = r.evaluation?.valuation?.status || 'Unrated';
        if (!sectorMap[sec]) sectorMap[sec] = {};
        if (!sectorMap[sec][valTier]) sectorMap[sec][valTier] = [];
        sectorMap[sec][valTier].push({ name: r.symbol, value: 1 });
    });
    const data = Object.entries(sectorMap).map(([sec, tiers]) => ({
        name: sec,
        children: Object.entries(tiers).map(([tier, items]) => ({ name: tier, children: items })),
    }));
    return {
        backgroundColor: 'transparent',
        tooltip: { trigger: 'item' },
        series: [{
            type: 'sunburst',
            data,
            radius: ['15%', '92%'],
            label: { rotate: 'radial', color: '#fff', fontSize: 10 },
        }],
    };
}

function buildTreemapOption() {
    const bySector = {};
    filteredRows.forEach(r => {
        const sec = r.sector || 'Unknown';
        if (!bySector[sec]) bySector[sec] = [];
        const mos = r.evaluation?.margin_of_safety_pct ?? 0;
        bySector[sec].push({
            name: `${r.symbol}\n${fmtPct(r.evaluation?.ema_200_diff_pct)} 200EMA`,
            value: Math.max(10, Math.abs(r.price || 100)),
            itemStyle: { color: mos >= 15 ? '#059669' : (mos >= 0 ? '#0284c7' : (mos >= -15 ? '#d97706' : '#dc2626')) },
        });
    });
    const treeData = Object.entries(bySector).map(([sec, children]) => ({ name: sec, children }));
    return {
        backgroundColor: 'transparent',
        tooltip: { formatter: info => info.name.replace('\n', '<br/>') },
        series: [{ type: 'treemap', roam: false, data: treeData, label: { show: true, color: '#fff', fontSize: 11 } }],
    };
}

function renderMapChart() {
    if (!mapChart) return;
    mapChart.setOption(buildTreemapOption(), true);
}

function buildDrawingOverlays(drawings, dates, symbol) {
    const row = evaluatedRows.find(r => r.symbol === symbol);
    const note = row?.note || {};
    const markLines = [];
    const markAreas = [];
    const extraPoints = [];

    if (note.entry_price) markLines.push({ yAxis: Number(note.entry_price), name: 'Entry', lineStyle: { color: '#38bdf8', type: 'dashed' } });
    if (note.stop_loss) markLines.push({ yAxis: Number(note.stop_loss), name: 'SL', lineStyle: { color: '#ef4444', type: 'dashed' } });

    const sortedDrawings = [...drawings].sort((a, b) => (a.z_index ?? 10) - (b.z_index ?? 10));
    sortedDrawings.forEach(d => {
        const op = d.opacity ?? 0.9;
        const lStyle = { color: d.color || '#f59e0b', width: 1.8, type: d.style || 'solid', opacity: op };
        if (d.type === 'hline' && d.price != null) {
            markLines.push({ yAxis: Number(d.price), name: d.label || `S/R ₹${d.price}`, lineStyle: lStyle });
        } else if (d.type === 'vline' && d.date) {
            markLines.push({ xAxis: d.date, name: d.label || d.date, lineStyle: lStyle });
        } else if (d.type === 'trendline' && d.p1 && d.p2) {
            markLines.push([{ coord: [d.p1.date, d.p1.price], lineStyle: lStyle }, { coord: [d.p2.date, d.p2.price] }]);
        } else if (d.type === 'ray' && d.p1 && d.p2 && dates.length > 0) {
            const i1 = dates.indexOf(d.p1.date);
            const i2 = dates.indexOf(d.p2.date);
            if (i1 >= 0 && i2 >= 0 && i2 !== i1) {
                const slope = (d.p2.price - d.p1.price) / (i2 - i1);
                const endIdx = dates.length - 1;
                const endPrice = Number((d.p1.price + slope * (endIdx - i1)).toFixed(2));
                markLines.push([{ coord: [d.p1.date, d.p1.price], lineStyle: lStyle }, { coord: [dates[endIdx], endPrice] }]);
            } else {
                markLines.push([{ coord: [d.p1.date, d.p1.price], lineStyle: lStyle }, { coord: [d.p2.date, d.p2.price] }]);
            }
        } else if (d.type === 'channel' && d.p1 && d.p2) {
            const offset = Math.abs(d.p2.price - d.p1.price) * 0.6 || (d.p1.price * 0.02);
            markLines.push([{ coord: [d.p1.date, d.p1.price], lineStyle: lStyle }, { coord: [d.p2.date, d.p2.price] }]);
            markLines.push([{ coord: [d.p1.date, d.p1.price + offset], lineStyle: { ...lStyle, type: 'dashed' } }, { coord: [d.p2.date, d.p2.price + offset] }]);
        } else if (d.type === 'fib' && d.p1 && d.p2) {
            const hi = Math.max(d.p1.price, d.p2.price);
            const lo = Math.min(d.p1.price, d.p2.price);
            const diff = hi - lo;
            [0, 0.236, 0.382, 0.5, 0.618, 0.786, 1].forEach(lvl => {
                const pLvl = Number((hi - diff * lvl).toFixed(2));
                markLines.push({ yAxis: pLvl, name: `Fib ${(lvl * 100).toFixed(1)}% (₹${pLvl})`, lineStyle: { color: '#a855f7', width: 1.1, type: 'dashed' } });
            });
        } else if (d.type === 'box' && d.p1 && d.p2) {
            markAreas.push([{ coord: [d.p1.date, d.p1.price], itemStyle: { color: 'rgba(99, 102, 241, 0.18)', borderColor: d.color || '#6366f1', borderWidth: 1 } }, { coord: [d.p2.date, d.p2.price] }]);
        } else if (d.type === 'rr_long' && d.p1 && d.p2) {
            const entry = d.p1.price;
            const target = d.p2.price;
            const risk = Math.abs(target - entry) * 0.5;
            const sl = Number((entry > target ? entry + risk : entry - risk).toFixed(2));
            markAreas.push([{ name: `Target (2:1 R:R)`, coord: [d.p1.date, entry], itemStyle: { color: 'rgba(16, 185, 129, 0.18)' } }, { coord: [d.p2.date, target] }]);
            markAreas.push([{ name: `SL ₹${sl}`, coord: [d.p1.date, entry], itemStyle: { color: 'rgba(239, 68, 68, 0.18)' } }, { coord: [d.p2.date, sl] }]);
        } else if (d.type === 'callout' && d.p1) {
            extraPoints.push({ name: d.text || 'Note', coord: [d.p1.date, d.p1.price], value: d.text || 'Note', itemStyle: { color: d.color || '#38bdf8' } });
        }
    });

    return { markLines, markAreas, extraPoints };
}

async function renderSymbolTradingViewChart(symbol, chartStyle) {
    document.getElementById('tab-candle-chart').textContent = `${symbol} Candles`;
    const data = await getSymbolHistory(symbol, activeTimeframe, activeInterval);
    const drawings = await getSymbolDrawings(symbol);
    const patterns = defaultOverlays.patterns ? (data.patterns || []) : [];

    const patStrip = document.getElementById('pattern-strip');
    if (patStrip) {
        const recent = patterns.slice(-6).reverse();
        const tfLabel = activeInterval === '1d' ? activeTimeframe.toUpperCase() : `${activeInterval} (Max)`;
        const dList = data.dates || [];
        const rangeTxt = dList.length ? `${dList[0]} → ${dList[dList.length - 1]} (${dList.length} bars)` : '0 bars';
        patStrip.innerHTML = `<strong style="font-size:12px;color:#fff;margin-right:6px;">${symbol} (${tfLabel} · ${scaleMode.toUpperCase()})</strong>` +
            `<span style="font-size:11px;color:var(--blue);margin-right:8px;">${rangeTxt}</span>` +
            (recent.length
                ? recent.map(p => `<span class="pat-pill pat-${p.bias}">${p.name} · ${p.date}</span>`).join('')
                : '<span style="font-size:11px;color:var(--text-muted);">No recent candlestick patterns detected</span>');
    }

    const dates = data.dates || [];
    renderActiveDrawingsStrip(drawings);

    if (chartEngine === 'lightweight') {
        await renderLightweightChart(symbol, chartStyle, data, drawings);
        return;
    }
    if (chartEngine === 'tradingview_widget') {
        renderTradingViewWidget(symbol);
        return;
    }
    if (chartEngine === 'plotly') {
        await renderPlotlyChart(symbol, chartStyle, data);
        return;
    }

    ensureMainECharts();
    const { markLines, markAreas, extraPoints } = buildDrawingOverlays(drawings, dates, symbol);

    const markPoints = [
        ...patterns.map(p => ({
            name: p.name,
            coord: [p.date, p.price],
            value: p.name,
            itemStyle: { color: p.bias === 'bullish' ? '#10b981' : (p.bias === 'bearish' ? '#ef4444' : '#f59e0b') },
        })),
        ...extraPoints,
    ];

    const candleData = chartStyle === 'heikin_ashi' ? (data.heikin_ashi || []) : (data.ohlc || []);

    const grids = !showSubPanes
        ? [{ left: '2%', right: '82px', top: '28px', bottom: '36px' }]
        : (chartStyle === 'rsi'
            ? [{ left: '2%', right: '82px', top: '28px', height: '54%' }, { left: '2%', right: '82px', top: '69%', height: '16%' }]
            : [{ left: '2%', right: '82px', top: '28px', height: '58%' }, { left: '2%', right: '82px', top: '73%', height: '13%' }]);

    const xAxes = !showSubPanes
        ? [{ type: 'category', data: dates, boundaryGap: true, axisLabel: { color: '#94a3b8' }, gridIndex: 0 }]
        : [
            { type: 'category', data: dates, boundaryGap: true, axisLabel: { color: '#94a3b8' }, gridIndex: 0 },
            { type: 'category', data: dates, boundaryGap: true, axisLabel: { show: false }, gridIndex: 1 },
        ];
    const yAxes = !showSubPanes
        ? [{
            position: 'right',
            type: scaleMode === 'log' ? 'log' : 'value',
            logBase: 10,
            scale: true,
            axisLabel: { color: '#94a3b8' },
            splitLine: { lineStyle: { color: 'rgba(148,163,184,0.1)' } },
            gridIndex: 0,
        }]
        : [
            {
                position: 'right',
                type: scaleMode === 'log' ? 'log' : 'value',
                logBase: 10,
                scale: true,
                axisLabel: { color: '#94a3b8' },
                splitLine: { lineStyle: { color: 'rgba(148,163,184,0.1)' } },
                gridIndex: 0,
            },
            { position: 'right', scale: true, axisLabel: { color: '#94a3b8', fontSize: 10 }, splitLine: { show: false }, gridIndex: 1 },
        ];

    const series = [
        {
            name: chartStyle === 'heikin_ashi' ? 'Heikin-Ashi' : 'Candles',
            type: 'candlestick',
            data: candleData,
            itemStyle: { color: '#10b981', color0: '#ef4444', borderColor: '#10b981', borderColor0: '#ef4444' },
            markLine: { symbol: ['none', 'none'], data: markLines },
            markArea: { data: markAreas },
            markPoint: { data: markPoints, symbolSize: 28, label: { fontSize: 9, color: '#fff' } },
            xAxisIndex: 0,
            yAxisIndex: 0,
        },
    ];

    if (chartStyle === 'bollinger') {
        series.push(
            { name: 'BB Upper', type: 'line', data: data.bb_upper || [], showSymbol: false, lineStyle: { width: 1, color: '#38bdf8' } },
            { name: 'BB Mid', type: 'line', data: data.bb_mid || [], showSymbol: false, lineStyle: { width: 1, type: 'dashed', color: '#f59e0b' } },
            { name: 'BB Lower', type: 'line', data: data.bb_lower || [], showSymbol: false, lineStyle: { width: 1, color: '#38bdf8' } }
        );
    } else {
        if (defaultOverlays.ema20) series.push({ name: 'EMA 20', type: 'line', data: data.ema20 || [], showSymbol: false, lineStyle: { width: 1.2, color: '#38bdf8' } });
        if (defaultOverlays.ema50) series.push({ name: 'EMA 50', type: 'line', data: data.ema50 || [], showSymbol: false, lineStyle: { width: 1.4, color: '#f59e0b' } });
        if (defaultOverlays.ema200) series.push({ name: 'EMA 200', type: 'line', data: data.ema200 || [], showSymbol: false, lineStyle: { width: 1.8, color: '#ef4444' } });
    }

    if (showSubPanes) {
        if (chartStyle === 'rsi') {
            series.push({
                name: 'RSI(14)',
                type: 'line',
                xAxisIndex: 1,
                yAxisIndex: 1,
                data: data.rsi14 || [],
                showSymbol: false,
                lineStyle: { width: 1.5, color: '#a855f7' },
                markLine: { data: [{ yAxis: 70, lineStyle: { color: '#ef4444', type: 'dotted' } }, { yAxis: 30, lineStyle: { color: '#10b981', type: 'dotted' } }] },
            });
        } else {
            series.push({
                name: 'Volume',
                type: 'bar',
                xAxisIndex: 1,
                yAxisIndex: 1,
                data: data.volumes || [],
                itemStyle: { color: 'rgba(99, 102, 241, 0.45)' },
            });
        }
    }

    // Plot enabled Custom Indicators from Indicator Studio
    const enabledInds = customIndicators.filter(i => i.enabled);
    for (const ind of enabledInds) {
        try {
            const runRes = await fetch(`${API_BASE}/indicators/run`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ symbol, period: activeTimeframe, interval: activeInterval, code: ind.code }),
            });
            if (runRes.ok) {
                const out = await runRes.json();
                (out.plots || []).forEach(p => {
                    series.push({
                        name: p.title,
                        type: 'line',
                        xAxisIndex: p.overlay ? 0 : 1,
                        yAxisIndex: p.overlay ? 0 : 1,
                        data: p.data,
                        showSymbol: false,
                        lineStyle: { width: 1.6, color: p.color || '#22d3ee' },
                    });
                });
                (out.hlines || []).forEach(h => {
                    series[series.length - 1].markLine = {
                        symbol: ['none', 'none'],
                        data: [{ yAxis: h.yAxis, name: h.name, lineStyle: { color: h.color || '#64748b', type: 'dotted' } }],
                    };
                });
            }
        } catch (e) { console.error('Custom indicator error:', e); }
    }

    const zKey = `${symbol}_${activeTimeframe}_${activeInterval}`;
    const savedZ = zoomState[zKey] || {
        xStart: (activeTimeframe === 'max' || activeTimeframe === '10y') ? 0 : 40,
        xEnd: 100,
        yStart: 0,
        yEnd: 100,
    };

    mainChart.setOption({
        backgroundColor: 'transparent',
        tooltip: {
            trigger: 'axis',
            axisPointer: { type: 'cross' },
            backgroundColor: 'rgba(19, 23, 34, 0.92)',
            borderColor: '#2a2e39',
            textStyle: { color: '#d1d4dc', fontSize: 11 },
        },
        axisPointer: { link: [{ xAxisIndex: 'all' }] },
        legend: { type: 'scroll', textStyle: { color: '#94a3b8', fontSize: 11 }, top: 0, pageTextStyle: { color: '#94a3b8' } },
        grid: grids,
        xAxis: xAxes,
        yAxis: yAxes,
        dataZoom: [
            { type: 'inside', xAxisIndex: showSubPanes ? [0, 1] : [0], start: savedZ.xStart, end: savedZ.xEnd, disabled: activeDrawTool !== 'none' },
            { show: true, xAxisIndex: showSubPanes ? [0, 1] : [0], type: 'slider', bottom: 2, height: 16, start: savedZ.xStart, end: savedZ.xEnd },
            { type: 'inside', yAxisIndex: 0, start: savedZ.yStart, end: savedZ.yEnd, disabled: activeDrawTool !== 'none' },
            { show: true, yAxisIndex: 0, type: 'slider', right: 6, width: 14, start: savedZ.yStart, end: savedZ.yEnd },
        ],
        series,
    }, true);
}

function toLwcTime(dateStr) {
    if (!dateStr) return 0;
    if (dateStr.includes(' ')) {
        return Math.floor(new Date(dateStr.replace(' ', 'T') + 'Z').getTime() / 1000);
    }
    return dateStr;
}

async function renderLightweightChart(symbol, chartStyle, data, drawings) {
    const el = document.getElementById('main-chart');
    if (mainChart) { try { mainChart.dispose(); } catch (_) {} mainChart = null; }
    if (lwcChart) { try { lwcChart.remove(); } catch (_) {} lwcChart = null; }
    if (lwcOscChart) { try { lwcOscChart.remove(); } catch (_) {} lwcOscChart = null; }
    if (window.Plotly && el.dataset.engine === 'plotly') { try { Plotly.purge(el); } catch (_) {} }
    el.innerHTML = '';
    el.dataset.engine = 'lightweight';

    // Run custom indicators first so oscillators (overlay=false) open the synced lower pane
    const overlayPlots = [];
    const oscPlots = [];
    for (const ind of customIndicators.filter(i => i.enabled)) {
        try {
            const runRes = await fetch(`${API_BASE}/indicators/run`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ symbol, period: activeTimeframe, interval: activeInterval, code: ind.code }),
            });
            if (runRes.ok) {
                const out = await runRes.json();
                (out.plots || []).forEach(p => {
                    if (p.overlay) overlayPlots.push(p);
                    else oscPlots.push(p);
                });
            }
        } catch (e) { console.error(e); }
    }

    const hasRsiPane = showSubPanes && (chartStyle === 'rsi' || oscPlots.length > 0);
    const totalH = el.clientHeight || 450;
    const mainH = hasRsiPane ? Math.round(totalH * 0.72) : totalH;
    const oscH = totalH - mainH;

    const mainWrap = document.createElement('div');
    mainWrap.style.cssText = `width:100%;height:${mainH}px;position:relative;`;
    mainWrap.ondblclick = () => { showSubPanes = !showSubPanes; renderMainChart(); };
    el.appendChild(mainWrap);

    const hud = document.createElement('div');
    hud.className = 'lwc-hud';
    mainWrap.appendChild(hud);

    let oscWrap = null;
    if (hasRsiPane) {
        oscWrap = document.createElement('div');
        oscWrap.style.cssText = `width:100%;height:${oscH}px;border-top:1px solid #2a2e39;`;
        el.appendChild(oscWrap);
    }

    const tvUp = upColor === '#10b981' ? '#26a69a' : upColor;
    const tvDown = downColor === '#ef4444' ? '#ef5350' : downColor;
    const tfLabel = activeInterval === '1d' ? activeTimeframe.toUpperCase() : activeInterval;

    lwcChart = LightweightCharts.createChart(mainWrap, {
        width: el.clientWidth || 800,
        height: mainH,
        layout: {
            background: { type: 'solid', color: '#131722' },
            textColor: '#b2b5be',
            fontFamily: "-apple-system, BlinkMacSystemFont, 'Trebuchet MS', Roboto, Ubuntu, sans-serif",
            attributionLogo: true,
        },
        watermark: {
            visible: true,
            fontSize: 38,
            horzAlign: 'center',
            vertAlign: 'center',
            color: 'rgba(178, 181, 190, 0.07)',
            text: `${symbol} · ${tfLabel}`,
        },
        grid: {
            vertLines: { color: '#1e222d' },
            horzLines: { color: '#1e222d' },
        },
        rightPriceScale: {
            mode: scaleMode === 'log' ? 1 : 0,
            borderColor: '#2a2e39',
            scaleMargins: { top: 0.12, bottom: showSubPanes && !hasRsiPane ? 0.22 : 0.08 },
        },
        timeScale: {
            timeVisible: activeInterval !== '1d',
            borderColor: '#2a2e39',
            rightOffset: 6,
            barSpacing: 7,
        },
        crosshair: {
            mode: 0,
            vertLine: { color: '#758696', width: 1, style: 2, labelBackgroundColor: '#2962ff' },
            horzLine: { color: '#758696', width: 1, style: 2, labelBackgroundColor: '#2962ff' },
        },
    });

    const candleSrc = chartStyle === 'heikin_ashi' ? (data.heikin_ashi || []) : (data.ohlc || []);
    const dates = data.dates || [];
    const cSeries = lwcChart.addCandlestickSeries({
        upColor: tvUp,
        downColor: tvDown,
        borderUpColor: tvUp,
        borderDownColor: tvDown,
        wickUpColor: tvUp,
        wickDownColor: tvDown,
    });
    const bars = dates.map((d, i) => ({
        time: toLwcTime(d),
        open: candleSrc[i][0],
        close: candleSrc[i][1],
        low: candleSrc[i][2],
        high: candleSrc[i][3],
    }));
    cSeries.setData(bars);

    if (defaultOverlays.patterns && data.patterns?.length) {
        cSeries.setMarkers(data.patterns.map(p => ({
            time: toLwcTime(p.date),
            position: p.bias === 'bullish' ? 'belowBar' : 'aboveBar',
            color: p.bias === 'bullish' ? tvUp : (p.bias === 'bearish' ? tvDown : '#f59e0b'),
            shape: p.bias === 'bullish' ? 'arrowUp' : 'arrowDown',
            text: p.name,
        })));
    }

    // Trade plan & drawings (H-Line, Trendline, Ray, Channel, Fib)
    const row = evaluatedRows.find(r => r.symbol === symbol);
    const note = row?.note || {};
    if (note.entry_price) cSeries.createPriceLine({ price: Number(note.entry_price), color: '#2962ff', lineStyle: 2, title: 'Entry' });
    if (note.stop_loss) cSeries.createPriceLine({ price: Number(note.stop_loss), color: tvDown, lineStyle: 2, title: 'SL' });

    (drawings || []).forEach(d => {
        if (d.type === 'hline' && d.price != null) {
            cSeries.createPriceLine({ price: Number(d.price), color: d.color || '#f59e0b', lineWidth: 1, title: d.label || 'S/R' });
        } else if (d.type === 'fib' && d.p1 && d.p2) {
            const hi = Math.max(d.p1.price, d.p2.price), lo = Math.min(d.p1.price, d.p2.price), diff = hi - lo;
            [0, 0.236, 0.382, 0.5, 0.618, 0.786, 1].forEach(lvl => {
                cSeries.createPriceLine({ price: Number((hi - diff * lvl).toFixed(2)), color: '#a855f7', lineStyle: 2, lineWidth: 1, title: `Fib ${(lvl * 100).toFixed(1)}%` });
            });
        } else if (['trendline', 'ray', 'channel'].includes(d.type) && d.p1 && d.p2) {
            const ls = lwcChart.addLineSeries({ color: d.color || '#2962ff', lineWidth: 2, lastValueVisible: false, priceLineVisible: false });
            const p1t = toLwcTime(d.p1.date), p2t = toLwcTime(d.p2.date);
            if (p1t !== p2t) {
                const seg = [{ time: p1t, value: Number(d.p1.price) }, { time: p2t, value: Number(d.p2.price) }]
                    .sort((a, b) => (a.time > b.time ? 1 : -1));
                ls.setData(seg);
            }
        }
    });

    const overlayLines = [];
    const addLine = (arr, color, title) => {
        if (!arr?.length) return;
        const ls = lwcChart.addLineSeries({ color, lineWidth: 1.5, priceLineVisible: false, lastValueVisible: true, title });
        const pts = dates.map((d, i) => arr[i] != null ? { time: toLwcTime(d), value: arr[i] } : null).filter(Boolean);
        ls.setData(pts);
        overlayLines.push({ title, color, series: ls, arr });
    };

    if (chartStyle === 'bollinger') {
        addLine(data.bb_upper, '#2962ff', 'BB Upper');
        addLine(data.bb_mid, '#ff9800', 'BB Mid');
        addLine(data.bb_lower, '#2962ff', 'BB Lower');
    } else {
        if (defaultOverlays.ema20) addLine(data.ema20, '#2962ff', 'EMA 20');
        if (defaultOverlays.ema50) addLine(data.ema50, '#ff9800', 'EMA 50');
        if (defaultOverlays.ema200) addLine(data.ema200, '#ef5350', 'EMA 200');
    }

    if (showSubPanes && !hasRsiPane && data.volumes?.length) {
        const vSeries = lwcChart.addHistogramSeries({
            priceFormat: { type: 'volume' },
            priceScaleId: '',
        });
        vSeries.priceScale().applyOptions({ scaleMargins: { top: 0.82, bottom: 0 } });
        vSeries.setData(dates.map((d, i) => ({
            time: toLwcTime(d),
            value: data.volumes[i],
            color: (candleSrc[i][1] >= candleSrc[i][0]) ? 'rgba(38, 166, 154, 0.45)' : 'rgba(239, 83, 80, 0.45)',
        })));
    }

    for (const p of overlayPlots) {
        addLine(p.data, p.color || '#22d3ee', p.title);
    }

    // Mousewheel over right price scale elongates/compresses Y-axis (TradingView style)
    let yMarginTop = 0.12;
    let yMarginBot = (showSubPanes && !hasRsiPane) ? 0.22 : 0.08;
    mainWrap.addEventListener('wheel', (e) => {
        const rect = mainWrap.getBoundingClientRect();
        if (e.clientX - rect.left > rect.width - 78) {
            e.preventDefault();
            e.stopPropagation();
            const delta = e.deltaY > 0 ? 0.03 : -0.03;
            yMarginTop = Math.max(0.02, Math.min(0.44, yMarginTop + delta));
            yMarginBot = Math.max(0.02, Math.min(0.44, yMarginBot + delta));
            lwcChart.priceScale('right').applyOptions({
                autoScale: true,
                scaleMargins: { top: yMarginTop, bottom: yMarginBot },
            });
        }
    }, { passive: false });

    // Interactive Drawing Tools inside TradingView Lightweight Charts
    const lwcTimeToDate = new Map(dates.map(d => [String(toLwcTime(d)), d]));
    lwcChart.subscribeClick(async (param) => {
        if (activeDrawTool === 'none' || !param?.point) return;
        const priceVal = cSeries.coordinateToPrice(param.point.y);
        if (priceVal == null) return;
        const priceNum = Number(priceVal.toFixed(2));
        const dateStr = param.time ? (lwcTimeToDate.get(String(param.time)) || String(param.time)) : dates[dates.length - 1];
        const color = document.getElementById('draw-color')?.value || '#38bdf8';
        const style = document.getElementById('draw-style')?.value || 'solid';

        const saveLwcDrawing = async (payload) => {
            const created = await fetch(`${API_BASE}/drawings/${encodeURIComponent(symbol)}`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(payload),
            }).then(r => r.json());
            (symbolDrawings[symbol] ||= []).push(created);
            pendingDrawPoint = null;
            setDrawTool('none');
            renderMainChart();
        };

        if (activeDrawTool === 'hline') {
            await saveLwcDrawing({ type: 'hline', price: priceNum, label: `S/R ₹${priceNum}`, color, style });
        } else if (activeDrawTool === 'vline') {
            await saveLwcDrawing({ type: 'vline', date: dateStr, label: dateStr, color, style });
        } else if (activeDrawTool === 'callout') {
            const txt = prompt('Enter chart note / callout text:', 'Key Pivot');
            if (!txt) { setDrawTool('none'); return; }
            await saveLwcDrawing({ type: 'callout', p1: { date: dateStr, price: priceNum }, text: txt, color });
        } else {
            if (!pendingDrawPoint) {
                pendingDrawPoint = { date: dateStr, price: priceNum };
                const banner = document.getElementById('draw-status-banner');
                if (banner) banner.textContent = `Draw [${activeDrawTool.toUpperCase()}]: P1 (${dateStr}, ₹${priceNum}) — Click Point 2`;
                return;
            }
            await saveLwcDrawing({
                type: activeDrawTool,
                p1: pendingDrawPoint,
                p2: { date: dateStr, price: priceNum },
                color,
                style,
            });
        }
    });

    // Live TradingView OHLCV + Indicator Legend HUD
    const updateHud = (barIdx) => {
        const i = Math.max(0, Math.min(bars.length - 1, barIdx));
        const b = bars[i];
        if (!b) return;
        const prevC = i > 0 ? bars[i - 1].close : b.open;
        const chg = b.close - prevC;
        const chgPct = prevC ? (chg / prevC) * 100 : 0;
        const col = chg >= 0 ? tvUp : tvDown;
        const sign = chg >= 0 ? '+' : '';
        const indHtml = overlayLines.map(o => `<span style="color:${o.color};">${o.title}: <b>${o.arr[i] ?? '—'}</b></span>`).join('');
        hud.innerHTML = `
            <div class="lwc-hud-title">
                <span>${row?.name || symbol} · ${tfLabel}</span>
                <span style="width:7px;height:7px;border-radius:50%;background:${tvUp};display:inline-block;"></span>
            </div>
            <div class="lwc-hud-ohlc">
                <span>O <b style="color:${col}">${b.open}</b></span>
                <span>H <b style="color:${col}">${b.high}</b></span>
                <span>L <b style="color:${col}">${b.low}</b></span>
                <span>C <b style="color:${col}">${b.close}</b></span>
                <span style="color:${col};font-weight:600;">${sign}${chg.toFixed(2)} (${sign}${chgPct.toFixed(2)}%)</span>
            </div>
            <div class="lwc-hud-inds">${indHtml}</div>
        `;
    };
    updateHud(bars.length - 1);

    const timeToIdx = new Map(bars.map((b, idx) => [String(b.time), idx]));
    lwcChart.subscribeCrosshairMove((param) => {
        if (!param?.time) { updateHud(bars.length - 1); return; }
        const idx = timeToIdx.get(String(param.time));
        if (idx !== undefined) updateHud(idx);
    });

    // Readable TradingView-like default zoom (~120 bars)
    lwcChart.timeScale().setVisibleLogicalRange({
        from: Math.max(0, bars.length - 120),
        to: bars.length + 5,
    });

    // Synchronized RSI(14) lower pane when RSI style is active
    if (hasRsiPane && oscWrap) {
        lwcOscChart = LightweightCharts.createChart(oscWrap, {
            width: el.clientWidth || 800,
            height: oscH,
            layout: { background: { type: 'solid', color: '#131722' }, textColor: '#b2b5be', attributionLogo: false },
            grid: { vertLines: { color: '#1e222d' }, horzLines: { color: '#1e222d' } },
            rightPriceScale: { borderColor: '#2a2e39' },
            timeScale: { visible: true, borderColor: '#2a2e39', rightOffset: 6 },
        });
        if (chartStyle === 'rsi') {
            const rsiSeries = lwcOscChart.addLineSeries({ color: '#ab47bc', lineWidth: 1.8, title: 'RSI 14' });
            rsiSeries.setData(dates.map((d, i) => data.rsi14?.[i] != null ? { time: toLwcTime(d), value: data.rsi14[i] } : null).filter(Boolean));
            rsiSeries.createPriceLine({ price: 70, color: tvDown, lineStyle: 2, title: '70' });
            rsiSeries.createPriceLine({ price: 30, color: tvUp, lineStyle: 2, title: '30' });
        }
        oscPlots.forEach(p => {
            const os = lwcOscChart.addLineSeries({ color: p.color || '#22d3ee', lineWidth: 1.6, title: p.title });
            os.setData(dates.map((d, i) => p.data?.[i] != null ? { time: toLwcTime(d), value: p.data[i] } : null).filter(Boolean));
        });

        lwcChart.timeScale().subscribeVisibleLogicalRangeChange((range) => {
            if (range && lwcOscChart) lwcOscChart.timeScale().setVisibleLogicalRange(range);
        });
        lwcOscChart.timeScale().setVisibleLogicalRange({
            from: Math.max(0, bars.length - 120),
            to: bars.length + 5,
        });
    }
}

function toTradingViewSymbol(symbol) {
    const s = symbol.toUpperCase();
    if (s.endsWith('.NS')) return `NSE:${s.replace('.NS', '')}`;
    if (s.endsWith('.BO')) return `BSE:${s.replace('.BO', '')}`;
    if (s === '^NSEI') return 'NSE:NIFTY';
    if (s === '^NSEBANK') return 'NSE:BANKNIFTY';
    return s;
}

function renderTradingViewWidget(symbol) {
    const el = document.getElementById('main-chart');
    if (mainChart) { try { mainChart.dispose(); } catch (_) {} mainChart = null; }
    if (lwcChart) { try { lwcChart.remove(); } catch (_) {} lwcChart = null; }
    if (window.Plotly && el.dataset.engine === 'plotly') { try { Plotly.purge(el); } catch (_) {} }
    el.innerHTML = '<div id="tv-widget-container" style="width:100%;height:100%;"></div>';
    el.dataset.engine = 'tradingview_widget';

    if (typeof TradingView === 'undefined') {
        el.innerHTML = '<div style="padding:30px;text-align:center;color:var(--text-muted);">TradingView tv.js script could not be loaded (offline or blocked). Switch to Lightweight Charts or ECharts.</div>';
        return;
    }
    new TradingView.widget({
        autosize: true,
        symbol: toTradingViewSymbol(symbol),
        interval: activeInterval === '1d' ? 'D' : activeInterval.replace('m', '').replace('60', '60'),
        timezone: 'Asia/Kolkata',
        theme: 'dark',
        style: '1',
        locale: 'en',
        enable_publishing: false,
        allow_symbol_change: true,
        container_id: 'tv-widget-container',
    });
}

async function renderPlotlyChart(symbol, chartStyle, data) {
    const el = document.getElementById('main-chart');
    if (mainChart) { try { mainChart.dispose(); } catch (_) {} mainChart = null; }
    if (lwcChart) { try { lwcChart.remove(); } catch (_) {} lwcChart = null; }
    el.innerHTML = '';
    el.dataset.engine = 'plotly';

    const dates = data.dates || [];
    const src = chartStyle === 'heikin_ashi' ? (data.heikin_ashi || []) : (data.ohlc || []);
    const traces = [{
        x: dates,
        open: src.map(b => b[0]),
        close: src.map(b => b[1]),
        low: src.map(b => b[2]),
        high: src.map(b => b[3]),
        type: 'candlestick',
        name: symbol,
        increasing: { line: { color: upColor } },
        decreasing: { line: { color: downColor } },
    }];
    if (defaultOverlays.ema20) traces.push({ x: dates, y: data.ema20, type: 'scatter', mode: 'lines', name: 'EMA 20', line: { color: '#38bdf8', width: 1.2 } });
    if (defaultOverlays.ema50) traces.push({ x: dates, y: data.ema50, type: 'scatter', mode: 'lines', name: 'EMA 50', line: { color: '#f59e0b', width: 1.4 } });
    if (defaultOverlays.ema200) traces.push({ x: dates, y: data.ema200, type: 'scatter', mode: 'lines', name: 'EMA 200', line: { color: '#ef4444', width: 1.8 } });

    Plotly.newPlot(el, traces, {
        paper_bgcolor: '#121826',
        plot_bgcolor: '#121826',
        font: { color: '#94a3b8' },
        margin: { l: 20, r: 65, t: 25, b: 30 },
        xaxis: { rangeslider: { visible: true }, gridcolor: 'rgba(148,163,184,0.1)' },
        yaxis: { side: 'right', type: scaleMode === 'log' ? 'log' : 'linear', gridcolor: 'rgba(148,163,184,0.1)' },
    }, { responsive: true });
}

function openNoteModal(wlName, symbol) {
    const row = evaluatedRows.find(r => r.symbol === symbol);
    const n = row?.note || {};
    document.getElementById('note-wl-name').value = wlName;
    document.getElementById('note-symbol').value = symbol;
    document.getElementById('modal-title').textContent = `${symbol} — Trade & Holding Plan`;
    document.getElementById('modal-subtitle').textContent = `${row?.name || ''} · Watchlist: ${wlName} · 200-EMA: ${fmtNum(row?.evaluation?.ema_200, '₹')} · Intrinsic: ${fmtNum(row?.evaluation?.intrinsic_value, '₹')}`;

    document.getElementById('f-signal').value = n.signal || '';
    document.getElementById('f-entry-price').value = n.entry_price ?? '';
    document.getElementById('f-avg-price').value = n.avg_price ?? '';
    document.getElementById('f-stop-loss').value = n.stop_loss ?? '';
    document.getElementById('f-averaging-plan').value = n.averaging_plan || '';
    document.getElementById('f-averaging-time').value = n.averaging_time || '';
    document.getElementById('f-holding-time').value = n.holding_time || '';
    document.getElementById('f-tp1-price').value = n.tp1_price_range || '';
    document.getElementById('f-tp1-date').value = n.tp1_date_range || '';
    document.getElementById('f-tp2-price').value = n.tp2_price_range || '';
    document.getElementById('f-tp2-date').value = n.tp2_date_range || '';
    document.getElementById('f-tp3-price').value = n.tp3_price_range || '';
    document.getElementById('f-tp3-date').value = n.tp3_date_range || '';
    document.getElementById('f-cycle-sector').value = n.cycle_sector || '';
    document.getElementById('f-cycle-phase').value = n.cycle_phase || '';
    document.getElementById('f-cycle-start').value = n.cycle_start_est || '';
    document.getElementById('f-cycle-end').value = n.cycle_end_est || '';
    document.getElementById('f-tech-notes').value = n.tech_notes || '';
    document.getElementById('f-fund-notes').value = n.fund_notes || '';
    document.getElementById('f-exit-plan').value = n.exit_plan || '';

    document.getElementById('note-modal').classList.remove('hidden');
}

function closeNoteModal() {
    document.getElementById('note-modal').classList.add('hidden');
}

async function saveNotePlan() {
    const wlName = document.getElementById('note-wl-name').value;
    const symbol = document.getElementById('note-symbol').value;
    const wlObj = watchlists.find(w => w.name === wlName);
    const user = wlObj?.username || 'person1';

    const numOrNull = (id) => {
        const v = document.getElementById(id).value;
        return v === '' ? null : Number(v);
    };

    const payload = {
        signal: document.getElementById('f-signal').value || null,
        entry_price: numOrNull('f-entry-price'),
        avg_price: numOrNull('f-avg-price'),
        stop_loss: numOrNull('f-stop-loss'),
        averaging_plan: document.getElementById('f-averaging-plan').value || null,
        averaging_time: document.getElementById('f-averaging-time').value || null,
        holding_time: document.getElementById('f-holding-time').value || null,
        tp1_price_range: document.getElementById('f-tp1-price').value || null,
        tp1_date_range: document.getElementById('f-tp1-date').value || null,
        tp2_price_range: document.getElementById('f-tp2-price').value || null,
        tp2_date_range: document.getElementById('f-tp2-date').value || null,
        tp3_price_range: document.getElementById('f-tp3-price').value || null,
        tp3_date_range: document.getElementById('f-tp3-date').value || null,
        cycle_sector: document.getElementById('f-cycle-sector').value || null,
        cycle_phase: document.getElementById('f-cycle-phase').value || null,
        cycle_start_est: document.getElementById('f-cycle-start').value || null,
        cycle_end_est: document.getElementById('f-cycle-end').value || null,
        tech_notes: document.getElementById('f-tech-notes').value || null,
        fund_notes: document.getElementById('f-fund-notes').value || null,
        exit_plan: document.getElementById('f-exit-plan').value || null,
    };

    await fetch(`${API_BASE}/watchlists/${encodeURIComponent(wlName)}/symbols/${encodeURIComponent(symbol)}/notes?username=${encodeURIComponent(user)}`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
    });
    closeNoteModal();
    await loadAndEvaluate(false);
}

// --- Indicator Studio (Pine-like Script Editor) ---
async function loadCustomIndicators() {
    try {
        const res = await fetch(`${API_BASE}/indicators`);
        if (res.ok) customIndicators = await res.json();
    } catch (e) { console.error(e); }
}

function openIndicatorStudio() {
    renderIndicatorList();
    if (customIndicators.length > 0) selectIndicatorForEdit(customIndicators[0].id);
    else newIndicatorDraft();
    document.getElementById('indicator-modal').classList.remove('hidden');
}

function closeIndicatorStudio() {
    document.getElementById('indicator-modal').classList.add('hidden');
}

function renderIndicatorList() {
    const list = document.getElementById('indicator-list');
    list.innerHTML = customIndicators.map(ind => `
        <div style="display:flex;align-items:center;gap:6px;padding:6px 8px;background:var(--bg-elevated);border:1px solid var(--border);border-radius:6px;cursor:pointer;" onclick="selectIndicatorForEdit('${ind.id}')">
            <input type="checkbox" ${ind.enabled ? 'checked' : ''} onclick="event.stopPropagation(); toggleIndicatorEnabled('${ind.id}', this.checked)">
            <span style="font-size:12px;flex:1;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">${ind.name}</span>
        </div>
    `).join('');
}

function selectIndicatorForEdit(id) {
    const ind = customIndicators.find(i => i.id === id);
    if (!ind) return;
    document.getElementById('ind-id').value = ind.id;
    document.getElementById('ind-name').value = ind.name;
    document.getElementById('ind-code').value = ind.code;
    document.getElementById('ind-error').style.display = 'none';
}

function newIndicatorDraft() {
    document.getElementById('ind-id').value = `custom_${Date.now().toString().slice(-4)}`;
    document.getElementById('ind-name').value = 'My Custom Indicator';
    document.getElementById('ind-code').value = "plot(ta.ema(close, 13), title='EMA 13', color='#22d3ee', overlay=True)\n";
    document.getElementById('ind-error').style.display = 'none';
}

async function toggleIndicatorEnabled(id, enabled) {
    const ind = customIndicators.find(i => i.id === id);
    if (!ind) return;
    ind.enabled = enabled;
    await fetch(`${API_BASE}/indicators`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(ind),
    });
    renderInlineIndicatorsBar();
    renderIndicatorsCatalog();
    await renderMainChart();
}

async function saveAndApplyIndicator(persist) {
    const id = document.getElementById('ind-id').value.trim();
    const name = document.getElementById('ind-name').value.trim();
    const code = document.getElementById('ind-code').value;
    const errEl = document.getElementById('ind-error');
    errEl.style.display = 'none';

    const sym = selectedSymbol || evaluatedRows[0]?.symbol || 'INFY.NS';
    const testRes = await fetch(`${API_BASE}/indicators/run`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ symbol: sym, period: activeTimeframe, interval: activeInterval, code }),
    });
    if (!testRes.ok) {
        const err = await testRes.json();
        errEl.textContent = err.detail || 'Script error';
        errEl.style.display = 'block';
        return;
    }

    if (persist) {
        await fetch(`${API_BASE}/indicators`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ id, name, code, enabled: true }),
        });
        await loadCustomIndicators();
        renderIndicatorList();
        renderInlineIndicatorsBar();
        closeIndicatorStudio();
        await renderMainChart();
    } else {
        const out = await testRes.json();
        alert(`Script ran cleanly! Generated ${(out.plots || []).length} plot series.`);
    }
}

async function deleteCurrentIndicator() {
    const id = document.getElementById('ind-id').value.trim();
    if (!id) return;
    await fetch(`${API_BASE}/indicators/${encodeURIComponent(id)}`, { method: 'DELETE' });
    await loadCustomIndicators();
    renderIndicatorList();
    renderInlineIndicatorsBar();
    renderIndicatorsCatalog();
    await renderMainChart();
}

document.addEventListener('DOMContentLoaded', init);
