# Audio Stutter / "Grrrr" Stuck Sound — Root Cause Analysis

**Machine:** Lenovo `83DF` (Intel Core i9-14900HX, 32 GB RAM, RTX 4070 Laptop GPU + Intel UHD)  
**OS:** Windows 11 Home (Build `26300`, `KB5132061` installed `2026-11-24`)  
**Diagnostics Collected:** `2026-12-06 16:22–16:24 +05:30`  
**Raw Reports:** `Audio-Diagnostic.txt`, `Deep-Audio-Check.txt`

---

## Executive Summary

The **"grrrr" / stuck repeating sound** occurring across video playback, online meetings, and calls is **not** a single-app bug or a dead speaker. It is a **system-level real-time audio buffer underrun / DSP stall** caused by a combination of:

1. **Primary Culprit — Severe `audiodg.exe` Handle Leak & Stacked Audio Processing Objects (APOs):**
   - `audiodg.exe` (Windows Audio Device Graph Isolation, PID `30548`) has accumulated **8,427 seconds (~2.34 hours) of CPU time**, **284.8 MB private memory**, and **5,297 open handles** (and grew from 5,104 to 5,297 handles in ~2 minutes) since it last restarted on `2026-12-03`.
   - Your active `Speakers (Realtek(R) Audio)` endpoint has **multiple third-party APOs chained together**:
     - **Nahimic APO 4** (`AVOLUTE_NH4APO`, `4.11.7.0`) + `NahimicService` + 3 Nahimic virtual devices (`Nahimic VAD`, `Nahimic mirroring device`, `Nahimic Easy Surround device`).
     - **Elevoc Audio Effects Component** (`ELEVOCAPO`, `5.0.5.246`).
     - **Windows Voice Clarity** (`1.0.4.7057`, updated `2026-06-16`).
   - Underneath them is an older **Realtek High Definition Audio(SST)** driver (`6.0.9597.1`, dated `2023-10-31`) running on a recently updated **High Definition Audio Controller** (`hdaudbus.inf` `10.0.26100.9818`, updated `2026-10-25`) and Windows 11 Build `26300` (`KB5132061`, `2026-11-24`).
   - When `audiodg.exe` stalls or starves due to APO DSP contention / handle exhaustion, the DMA audio ring buffer stops receiving fresh frames and repeats the last ~10–20 ms sample — which sounds like a harsh **"grrrr" / buzzing freeze**.

2. **Secondary Culprit — Persistent CPU Firmware Power Throttling & Aggressive PCIe/USB Power Saving:**
   - `Microsoft-Windows-Kernel-Processor-Power` logged **48 Event ID 37** warnings and **96 Event ID 55** events in the last 14 days:
     > *"The speed of processor X in group 0 is being limited by system firmware. The processor has been in this reduced performance state for 505651 seconds (~5.85 days) since the last report."*
   - Your Intel Core i9-14900HX is reporting `CurrentClockSpeed: 2200 MHz` / `MaxClockSpeed: 2200 MHz` (locked at base clock).
   - The active **Balanced** power plan has:
     - **PCI Express Link State Power Management (ASPM):** `Maximum power savings` (`0x02`) on AC — this puts the HD Audio / Intel SST / PCIe buses into deep sleep states between packets, causing wakeup latency spikes.
     - **USB Selective Suspend:** `Enabled` (`0x01`) on AC.
     - **Minimum Processor State:** `5%`.

3. **Contributing Factor — 12+ Days Uptime with Fast Startup + High Memory Compression:**
   - `LastBootUpTime` is `2026-11-24 14:34:19` (12+ days ago), and **Fast Startup** is enabled (meaning normal Shutdown does not reset kernel/audio drivers).
   - `Memory Compression` is holding **2,826.5 MB (~2.8 GB)** alongside heavy processes (`pyrefly` at 3.47 GB private, 12+ `firefox` processes, `dwm.exe` at 1.51 GB private).

---

## Prioritized Fix Plan (Safe & Reversible)

### Step 1: Immediate Relief — Disable Audio Enhancements (Bypass Nahimic / Elevoc APOs) & Restart Audio Services
1. Press `Win + R`, type `mmsys.cpl`, press **Enter**.
2. Select **Speakers (Realtek(R) Audio)** → **Properties** → **Advanced** tab:
   - Uncheck **"Enable audio enhancements"** (or set Signal Enhancements to **Off**).
   - Click **Apply** → **OK**.
3. Do the same on **Recording** tab → **Microphone Array (Realtek(R) Audio)** → **Properties** → **Advanced** → uncheck **"Enable audio enhancements"**.
4. Run `fix_audio_safe.ps1` as **Administrator** (or restart `Audiosrv` and `AudioEndpointBuilder` in Services) to clear the leaked `audiodg.exe` process.

### Step 2: Fix Power & Firmware Throttling
1. **Run `fix_audio_safe.ps1` as Administrator** to set on AC power:
   - **PCIe Link State Power Management (ASPM)** → `Off`
   - **USB Selective Suspend** → `Disabled`
2. **Check Lenovo Vantage / Power Mode (`Fn + Q`):**
   - Switch out of **Quiet / Battery Saver** mode into **Balanced** or **Performance** mode in Lenovo Vantage, and ensure the AC charger is firmly connected (Lenovo laptops lock the CPU to low/base clocks if the charger wattage isn't negotiated or Quiet mode is stuck).
3. **Perform a Full Restart** (Start → **Restart**, NOT Shut Down, because Fast Startup skips kernel/driver re-initialization).

### Step 3: If the Issue Recurs After Steps 1–2
1. **Temporarily stop `NahimicService`:**
   - Open `services.msc` → find **Nahimic service** → Stop & set Startup Type to **Manual** (or **Disabled**) to confirm whether Nahimic APO 4 is the sole cause of the `audiodg.exe` handle leak.
2. **Update Realtek Audio + Intel SST Drivers from Lenovo Support:**
   - Your Realtek SST driver (`6.0.9597.1`) is from **Oct 2023**, while `hdaudbus.inf` was updated **Oct 2026**. Check **Lenovo Vantage → System Update** or Lenovo Support for `83DF` for a newer Realtek Audio / Intel Smart Sound Technology (SST) driver package.
3. **Optional LatencyMon Verification:**
   - If any crackle remains after disabling APOs and fixing ASPM/throttling, run **LatencyMon** for 10 minutes during a call/video to see if `nvlddmkm.sys` (NVIDIA), `Netwtw*.sys` (Intel Wi-Fi), or `hdaudbus.sys` is spiking DPCs.
