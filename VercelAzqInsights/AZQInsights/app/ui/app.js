const oiBody = document.getElementById("oiBody");
const sourceBadge = document.getElementById("sourceBadge");
const intervalSelect = document.getElementById("intervalSelect");
const countdownEl = document.getElementById("countdown");
const toggleBtn = document.getElementById("toggleBtn");
const refreshNowBtn = document.getElementById("refreshNowBtn");
const lastUpdatedEl = document.getElementById("lastUpdated");

const connectBtn = document.getElementById("connectBtn");
const authModal = document.getElementById("authModal");
const closeModalBtn = document.getElementById("closeModalBtn");
const authSubmitBtn = document.getElementById("authSubmitBtn");
const authStatusMsg = document.getElementById("authStatusMsg");

const API_BASE = window.location.protocol === "file:" ? "http://127.0.0.1:8011" : "";

let pollMs = parseInt(intervalSelect.value, 10) || 10000;
let paused = false;
let remainingSec = Math.round(pollMs / 1000);

function fmtNum(n) {
  if (n === null || n === undefined) return "—";
  return Number(n).toLocaleString("en-IN");
}

function fmtDelta(n) {
  const val = Number(n || 0);
  if (val > 0) return `<span class="delta-pos">+${fmtNum(val)}</span>`;
  if (val < 0) return `<span class="delta-neg">${fmtNum(val)}</span>`;
  return `<span class="delta-zero">0</span>`;
}

async function fetchSnapshot() {
  try {
    const res = await fetch(`${API_BASE}/api/kotak-neo/option-chain/snapshot?strikes=9`);
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const data = await res.json();
    renderSnapshot(data);
  } catch (err) {
    lastUpdatedEl.textContent = `Error: ${err.message}`;
  }
}

function renderSnapshot(data) {
  if (data.source === "kotak_neo_live") {
    sourceBadge.textContent = "LIVE: Kotak Neo Trade API v2";
    sourceBadge.className = "badge badge-live";
  } else {
    sourceBadge.textContent = "DEMO: Simulated Feed (Connect Kotak Neo)";
    sourceBadge.className = "badge badge-demo";
  }

  document.getElementById("kpiSpot").textContent = `${data.underlying} ${Number(data.spot_price).toFixed(2)}`;
  document.getElementById("kpiCeOi").textContent = fmtNum(data.summary.total_ce_oi);
  document.getElementById("kpiPeOi").textContent = fmtNum(data.summary.total_pe_oi);
  document.getElementById("kpiPcr").textContent = Number(data.summary.pcr).toFixed(3);
  document.getElementById("kpiRes").textContent = data.summary.resistance_strike ?? "—";
  document.getElementById("kpiSup").textContent = data.summary.support_strike ?? "—";
  lastUpdatedEl.textContent = `Last updated: ${new Date(data.timestamp * 1000).toLocaleTimeString()}`;

  oiBody.innerHTML = data.rows
    .map((r) => {
      const isAtm = r.strike === data.atm_strike ? "atm-row" : "";
      return `
        <tr class="${isAtm}">
          <td>${fmtDelta(r.ce_oi_chg_30s)}</td>
          <td>${fmtDelta(r.ce_oi_chg_15s)}</td>
          <td>${fmtDelta(r.ce_oi_chg_10s)}</td>
          <td class="ce-text">${fmtNum(r.ce_oi)}</td>
          <td>${Number(r.ce_ltp).toFixed(2)}</td>
          <td class="strike-cell">${r.strike}${isAtm ? " (ATM)" : ""}</td>
          <td>${Number(r.strike_pcr).toFixed(2)}</td>
          <td>${Number(r.pe_ltp).toFixed(2)}</td>
          <td class="pe-text">${fmtNum(r.pe_oi)}</td>
          <td>${fmtDelta(r.pe_oi_chg_10s)}</td>
          <td>${fmtDelta(r.pe_oi_chg_15s)}</td>
          <td>${fmtDelta(r.pe_oi_chg_30s)}</td>
        </tr>`;
    })
    .join("");
}

intervalSelect.addEventListener("change", () => {
  pollMs = parseInt(intervalSelect.value, 10) || 10000;
  remainingSec = Math.round(pollMs / 1000);
  countdownEl.textContent = `Next: ${remainingSec}s`;
});

toggleBtn.addEventListener("click", () => {
  paused = !paused;
  toggleBtn.textContent = paused ? "Resume" : "Pause";
});

refreshNowBtn.addEventListener("click", () => {
  remainingSec = Math.round(pollMs / 1000);
  fetchSnapshot();
});

const tabTokenBtn = document.getElementById("tabTokenBtn");
const tabTotpBtn = document.getElementById("tabTotpBtn");
const panelToken = document.getElementById("panelToken");
const panelTotp = document.getElementById("panelTotp");
let authMode = "token";

tabTokenBtn.addEventListener("click", () => {
  authMode = "token";
  tabTokenBtn.className = "btn btn-primary";
  tabTotpBtn.className = "btn btn-secondary";
  panelToken.style.display = "flex";
  panelTotp.style.display = "none";
});

tabTotpBtn.addEventListener("click", () => {
  authMode = "totp";
  tabTotpBtn.className = "btn btn-primary";
  tabTokenBtn.className = "btn btn-secondary";
  panelTotp.style.display = "flex";
  panelToken.style.display = "none";
});

connectBtn.addEventListener("click", () => authModal.classList.remove("hidden"));
closeModalBtn.addEventListener("click", () => authModal.classList.add("hidden"));

authSubmitBtn.addEventListener("click", async () => {
  try {
    if (authMode === "token") {
      authStatusMsg.textContent = "Connecting with token...";
      const res = await fetch(`${API_BASE}/api/kotak-neo/session/token-connect`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          auth_token: document.getElementById("inpAuthToken").value.trim(),
          sid: document.getElementById("inpSid").value.trim(),
          consumer_key: document.getElementById("inpTokConsumerKey").value.trim(),
          base_url: document.getElementById("inpBaseUrl").value.trim(),
        }),
      });
      if (!res.ok) throw new Error(await res.text());
    } else {
      authStatusMsg.textContent = "Authenticating TOTP...";
      const loginRes = await fetch(`${API_BASE}/api/kotak-neo/session/totp-login`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          consumer_key: document.getElementById("inpConsumerKey").value.trim(),
          mobile_number: document.getElementById("inpMobile").value.trim(),
          ucc: document.getElementById("inpUcc").value.trim(),
          totp: document.getElementById("inpTotp").value.trim(),
        }),
      });
      if (!loginRes.ok) throw new Error(await loginRes.text());

      authStatusMsg.textContent = "Validating MPIN...";
      const valRes = await fetch(`${API_BASE}/api/kotak-neo/session/mpin-validate`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ mpin: document.getElementById("inpMpin").value.trim() }),
      });
      if (!valRes.ok) throw new Error(await valRes.text());
    }

    authStatusMsg.textContent = "Connected to Kotak Neo Live!";
    authModal.classList.add("hidden");
    fetchSnapshot();
  } catch (err) {
    authStatusMsg.textContent = `Auth failed: ${err.message}`;
  }
});

// 1-second ticker drives countdown and periodic fetch
setInterval(() => {
  if (paused) return;
  remainingSec -= 1;
  if (remainingSec <= 0) {
    remainingSec = Math.round(pollMs / 1000);
    fetchSnapshot();
  }
  countdownEl.textContent = `Next: ${remainingSec}s`;
}, 1000);

// Initial load + 5s warm-up snapshot so 10s/15s/30s deltas populate quickly
fetchSnapshot();
