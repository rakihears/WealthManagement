/* AZQ Shared Collapsible Left Roster & Header Shell */
(function () {
  if (document.getElementById("azqRosterRail")) return;
  const host = location.hostname || "127.0.0.1";
  const proto = location.protocol === "https:" ? "https:" : "http:";
  const onVercel = /\.vercel\.app$/i.test(host);
  const links = onVercel
    ? [
        { icon: "📊", label: "AZQ Screener", url: "https://azq-screener.vercel.app/" },
        { icon: "📈", label: "AZQ Insights", url: "https://azq-insights.vercel.app/" },
      ]
    : [
        { icon: "⚡", label: "Realtime Pro (Go+Rust)", url: `${proto}//${host}:8080/` },
        { icon: "◢", label: "OpenTick Terminal", url: `${proto}//${host}:8080/opentick` },
        { icon: "📊", label: "AZQ Screener", url: `${proto}//${host}:8010/` },
        { icon: "📈", label: "AZQ Insights", url: `${proto}//${host}:8011/` },
        { icon: "📄", label: "Walk-Forward HTML", url: `${proto}//${host}:8080/api/v1/realtime/walkforward/report.html`, blank: true },
        { icon: "📕", label: "Walk-Forward PDF", url: `${proto}//${host}:8080/api/v1/realtime/walkforward/report.pdf`, blank: true },
      ];

  const style = document.createElement("style");
  style.textContent = `
    body.azq-shell-on { padding-left: 46px !important; transition: padding-left 0.18s ease; }
    body.azq-shell-open { padding-left: 222px !important; }
    #azqRosterRail {
      position: fixed; left: 0; top: 0; bottom: 0; width: 46px; z-index: 9500;
      background: #080d18; border-right: 1px solid #1e293b;
      display: flex; flex-direction: column; padding: 8px 6px; gap: 6px;
      transition: width 0.18s ease; overflow: hidden; font-family: Inter, system-ui, sans-serif;
    }
    #azqRosterRail.open { width: 222px; }
    .azq-r-btn {
      display: flex; align-items: center; gap: 10px; padding: 7px 8px;
      border-radius: 8px; border: 1px solid transparent; background: transparent;
      color: #cbd5e1; font-size: 12px; font-weight: 600; text-decoration: none;
      white-space: nowrap; cursor: pointer;
    }
    .azq-r-btn:hover { background: #111c33; border-color: #334155; color: #38bdf8; }
    .azq-r-btn .ic { min-width: 20px; text-align: center; font-size: 14px; }
    .azq-r-lbl { opacity: 0; transition: opacity 0.12s; }
    #azqRosterRail.open .azq-r-lbl { opacity: 1; }
    header.azq-hdr-collapsed { max-height: 38px !important; overflow: hidden !important; padding-top: 4px !important; padding-bottom: 4px !important; opacity: 0.92; }
  `;
  document.head.appendChild(style);

  const rail = document.createElement("aside");
  rail.id = "azqRosterRail";
  rail.innerHTML = `
    <button type="button" class="azq-r-btn" id="azqRosterToggle" title="Toggle Navigation Roster" style="border-color:#1e293b;background:#0f172a;color:#38bdf8;">
      <span class="ic">☰</span><span class="azq-r-lbl">AZQ Roster</span>
    </button>
    <button type="button" class="azq-r-btn" id="azqHdrToggle" title="Collapse / Expand Header Bar" style="border-color:#1e293b;color:#fbbf24;">
      <span class="ic">⇅</span><span class="azq-r-lbl">Toggle Header</span>
    </button>
    <div style="height:1px;background:#1e293b;margin:2px 0;"></div>
    ${links.map(l => `<a class="azq-r-btn" href="${l.url}" ${l.blank ? 'target="_blank" rel="noopener"' : ''} title="${l.label}"><span class="ic">${l.icon}</span><span class="azq-r-lbl">${l.label}</span></a>`).join("")}
  `;
  document.body.appendChild(rail);
  document.body.classList.add("azq-shell-on");

  (async function syncAdminVisibility() {
    try {
      const r = await fetch("/api/v1/azq/admin/status");
      if (!r.ok) return;
      const st = await r.json();
      if (st.restricted_mode && !st.admin_unlocked) {
        ["observability", "universe", "monitor"].forEach(t => {
          document.querySelectorAll(`[data-tab="${t}"],[data-view="${t}"],#tab-${t},#view-${t}`).forEach(el => {
            el.remove();
          });
        });
      }
    } catch (_) {}
  })();

  document.getElementById("azqRosterToggle").onclick = () => {
    const isOpen = rail.classList.toggle("open");
    document.body.classList.toggle("azq-shell-open", isOpen);
  };
  document.getElementById("azqHdrToggle").onclick = () => {
    const hdr = document.querySelector("header");
    if (hdr) hdr.classList.toggle("azq-hdr-collapsed");
  };
})();
