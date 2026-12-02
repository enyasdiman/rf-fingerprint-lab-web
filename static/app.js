const SLIDER_IDS = [
  "snr_db",
  "multipath_alpha",
  "pa_beta",
  "ampm_rad",
  "iq_gain_db",
  "iq_phase_deg",
  "dc_offset",
  "phase_noise_std",
  "transient_zeta",
  "droop_khz",
];

let currentSeed = 42;
let debounceTimer = null;

function formatVal(id, v) {
  const num = Number(v);
  switch (id) {
    case "snr_db": return `${num.toFixed(1)} dB`;
    case "iq_gain_db": return `${num.toFixed(2)} dB`;
    case "iq_phase_deg": return `${num.toFixed(1)}°`;
    case "ampm_rad": return `${num.toFixed(2)} rad`;
    case "phase_noise_std": return `${num.toFixed(3)} rad`;
    case "dc_offset": return num.toFixed(3);
    case "droop_khz": return `${num.toFixed(0)} kHz`;
    default: return num.toFixed(2);
  }
}

function collectParams() {
  const payload = {
    modulation: document.getElementById("modulation").value,
    seed: currentSeed,
  };
  for (const id of SLIDER_IDS) {
    payload[id] = parseFloat(document.getElementById(id).value);
  }
  return payload;
}

function applyParamsToUI(params) {
  if (params.modulation) {
    document.getElementById("modulation").value = params.modulation;
  }
  for (const id of SLIDER_IDS) {
    if (params[id] !== undefined) {
      const el = document.getElementById(id);
      el.value = params[id];
      document.getElementById(`val_${id}`).textContent = formatVal(id, params[id]);
    }
  }
}

async function initPresets() {
  const res = await fetch("/api/presets");
  const data = await res.json();
  const container = document.getElementById("presetList");
  container.innerHTML = "";
  data.presets.forEach((p, idx) => {
    const btn = document.createElement("button");
    btn.className = "preset-btn" + (idx === 1 ? " active" : "");
    btn.innerHTML = `<span>${p.name}</span><span class="preset-badge">${p.badge}</span>`;
    btn.addEventListener("click", () => {
      document.querySelectorAll(".preset-btn").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      applyParamsToUI(p.params);
      triggerSimulation();
    });
    container.appendChild(btn);
  });
  if (data.presets[1]) {
    applyParamsToUI(data.presets[1].params);
  }
}

function drawConstellation(cv, data) {
  const ctx = cv.getContext("2d");
  const W = cv.width, H = cv.height;
  ctx.clearRect(0, 0, W, H);

  const cx = W / 2, cy = H / 2;
  const scale = Math.min(W, H) * 0.31;

  ctx.strokeStyle = "#1e293b";
  ctx.lineWidth = 1;
  for (let g = -1.5; g <= 1.5; g += 0.5) {
    ctx.beginPath();
    ctx.moveTo(cx + g * scale, 15);
    ctx.lineTo(cx + g * scale, H - 15);
    ctx.stroke();
    ctx.beginPath();
    ctx.moveTo(15, cy - g * scale);
    ctx.lineTo(W - 15, cy - g * scale);
    ctx.stroke();
  }

  ctx.strokeStyle = "#475569";
  ctx.beginPath();
  ctx.moveTo(cx, 10); ctx.lineTo(cx, H - 10);
  ctx.moveTo(10, cy); ctx.lineTo(W - 10, cy);
  ctx.stroke();

  // İdeal referans noktaları
  ctx.strokeStyle = "#f59e0b";
  ctx.lineWidth = 1.6;
  for (let i = 0; i < data.ideal_i.length; i++) {
    const x = cx + data.ideal_i[i] * scale;
    const y = cy - data.ideal_q[i] * scale;
    ctx.beginPath();
    ctx.arc(x, y, 5, 0, Math.PI * 2);
    ctx.stroke();
  }

  // Alınan kusurlu semboller
  ctx.fillStyle = "rgba(34, 211, 238, 0.78)";
  for (let i = 0; i < data.i.length; i++) {
    const x = cx + data.i[i] * scale;
    const y = cy - data.q[i] * scale;
    ctx.beginPath();
    ctx.arc(x, y, 2.8, 0, Math.PI * 2);
    ctx.fill();
  }

  ctx.fillStyle = "#94a3b8";
  ctx.font = "11px Consolas, monospace";
  ctx.fillText("I (Eş-Faz)", W - 78, cy - 6);
  ctx.fillText("Q (Diklik)", cx + 8, 22);
  ctx.fillStyle = "#f59e0b";
  ctx.fillText("○ İdeal Sembol", 16, H - 14);
  ctx.fillStyle = "#22d3ee";
  ctx.fillText("● Alınan RF İzi", 125, H - 14);
}

function drawPsd(cv, psd) {
  const ctx = cv.getContext("2d");
  const W = cv.width, H = cv.height;
  ctx.clearRect(0, 0, W, H);
  const padL = 46, padR = 18, padT = 18, padB = 32;
  const pw = W - padL - padR, ph = H - padT - padB;

  const minDb = -55, maxDb = 3;
  ctx.strokeStyle = "#1e293b";
  ctx.fillStyle = "#94a3b8";
  ctx.font = "10.5px Consolas, monospace";

  for (let db = -50; db <= 0; db += 10) {
    const y = padT + ((maxDb - db) / (maxDb - minDb)) * ph;
    ctx.beginPath();
    ctx.moveTo(padL, y); ctx.lineTo(W - padR, y);
    ctx.stroke();
    ctx.fillText(`${db}dB`, 6, y + 3);
  }

  // Yan kanal (ACPR) bölgelerini hafif vurgula
  ctx.fillStyle = "rgba(244, 63, 94, 0.08)";
  ctx.fillRect(padL + pw * 0.14, padT, pw * 0.20, ph);
  ctx.fillRect(padL + pw * 0.66, padT, pw * 0.20, ph);

  ctx.beginPath();
  for (let i = 0; i < psd.f_norm.length; i++) {
    const x = padL + (psd.f_norm[i] + 0.5) * pw;
    const clamped = Math.max(minDb, Math.min(maxDb, psd.power_db[i]));
    const y = padT + ((maxDb - clamped) / (maxDb - minDb)) * ph;
    if (i === 0) ctx.moveTo(x, y);
    else ctx.lineTo(x, y);
  }
  ctx.strokeStyle = "#10b981";
  ctx.lineWidth = 1.8;
  ctx.stroke();

  ctx.fillStyle = "#94a3b8";
  ctx.fillText("-0.5 fs", padL, H - 10);
  ctx.fillText("0.0 (Taşıyıcı)", padL + pw * 0.42, H - 10);
  ctx.fillText("+0.5 fs", W - padR - 44, H - 10);
}

function drawTransient(cv, tr) {
  const ctx = cv.getContext("2d");
  const W = cv.width, H = cv.height;
  ctx.clearRect(0, 0, W, H);
  const padL = 44, padR = 46, padT = 18, padB = 30;
  const pw = W - padL - padR, ph = H - padT - padB;

  ctx.strokeStyle = "#1e293b";
  for (let k = 0; k <= 4; k++) {
    const y = padT + (k / 4) * ph;
    ctx.beginPath(); ctx.moveTo(padL, y); ctx.lineTo(W - padR, y); ctx.stroke();
  }

  // Turn-on zarfı |s(t)| (0 .. 1.85 ölçeği)
  const maxEnv = 1.85;
  ctx.beginPath();
  for (let i = 0; i < tr.env.length; i++) {
    const x = padL + (i / (tr.env.length - 1)) * pw;
    const y = padT + ((maxEnv - Math.min(maxEnv, tr.env[i])) / maxEnv) * ph;
    if (i === 0) ctx.moveTo(x, y);
    else ctx.lineTo(x, y);
  }
  ctx.strokeStyle = "#22d3ee";
  ctx.lineWidth = 2.0;
  ctx.stroke();

  // UMOP Anlık frekans kayması (-160 .. +160 kHz)
  ctx.beginPath();
  for (let i = 0; i < tr.inst_freq_khz.length; i++) {
    const x = padL + (i / Math.max(1, tr.inst_freq_khz.length - 1)) * pw;
    const f = Math.max(-160, Math.min(160, tr.inst_freq_khz[i]));
    const y = padT + ((160 - f) / 320) * ph;
    if (i === 0) ctx.moveTo(x, y);
    else ctx.lineTo(x, y);
  }
  ctx.strokeStyle = "#f59e0b";
  ctx.lineWidth = 1.7;
  ctx.setLineDash([5, 3]);
  ctx.stroke();
  ctx.setLineDash([]);

  ctx.font = "10.5px Consolas, monospace";
  ctx.fillStyle = "#22d3ee";
  ctx.fillText("─ Turn-On Zarfı |s(t)|", padL + 6, padT + 14);
  ctx.fillStyle = "#f59e0b";
  ctx.fillText("┄ UMOP Δf(t) [kHz]", padL + 175, padT + 14);
  ctx.fillStyle = "#94a3b8";
  ctx.fillText("Darbe Zaman Ekseni [µs]", padL + pw * 0.33, H - 9);
}

function drawRadarPolygon(cv, axesData) {
  const ctx = cv.getContext("2d");
  const W = cv.width, H = cv.height;
  ctx.clearRect(0, 0, W, H);
  const cx = W / 2, cy = H / 2 + 4;
  const R = Math.min(W, H) * 0.34;
  const M = axesData.length;

  ctx.strokeStyle = "#233554";
  for (const ring of [0.33, 0.66, 1.0]) {
    ctx.beginPath();
    for (let i = 0; i <= M; i++) {
      const ang = (i % M) * ((Math.PI * 2) / M) - Math.PI / 2;
      const x = cx + Math.cos(ang) * R * ring;
      const y = cy + Math.sin(ang) * R * ring;
      if (i === 0) ctx.moveTo(x, y);
      else ctx.lineTo(x, y);
    }
    ctx.stroke();
  }

  ctx.beginPath();
  axesData.forEach((item, i) => {
    const ang = i * ((Math.PI * 2) / M) - Math.PI / 2;
    const x = cx + Math.cos(ang) * R * item.value;
    const y = cy + Math.sin(ang) * R * item.value;
    if (i === 0) ctx.moveTo(x, y);
    else ctx.lineTo(x, y);
  });
  ctx.closePath();
  ctx.fillStyle = "rgba(34, 211, 238, 0.25)";
  ctx.fill();
  ctx.strokeStyle = "#22d3ee";
  ctx.lineWidth = 2;
  ctx.stroke();

  ctx.fillStyle = "#cbd5e1";
  ctx.font = "9.5px Segoe UI, sans-serif";
  axesData.forEach((item, i) => {
    const ang = i * ((Math.PI * 2) / M) - Math.PI / 2;
    const lx = cx + Math.cos(ang) * (R + 20);
    const ly = cy + Math.sin(ang) * (R + 15);
    ctx.textAlign = Math.cos(ang) > 0.2 ? "left" : Math.cos(ang) < -0.2 ? "right" : "center";
    ctx.fillText(item.label.split(" ")[0], lx, ly);
  });
}

function renderProbabilities(sei) {
  const wrap = document.getElementById("probBars");
  wrap.innerHTML = "";
  sei.probabilities.forEach((p) => {
    const row = document.createElement("div");
    row.className = "prob-item";
    row.innerHTML = `
      <div class="prob-top">
        <span>${p.name}</span>
        <strong>${p.prob_pct.toFixed(1)}%</strong>
      </div>
      <div class="prob-track">
        <div class="prob-fill" style="width: ${Math.min(100, p.prob_pct)}%"></div>
      </div>
    `;
    wrap.appendChild(row);
  });
}

async function triggerSimulation() {
  const payload = collectParams();
  const res = await fetch("/api/simulate", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  const out = await res.json();

  document.getElementById("kpiEmitter").textContent = out.sei_classification.predicted_emitter;
  document.getElementById("kpiConfidence").textContent =
    `Sınıflandırma Güveni: %${out.sei_classification.confidence_pct} | Anomali: %${out.sei_classification.anomaly_score_pct}`;
  document.getElementById("kpiEvm").textContent = `%${out.kpis.evm_pct}`;
  document.getElementById("kpiAcpr").textContent = `${out.kpis.acpr_db} dBc`;
  document.getElementById("kpiOvershoot").textContent = `%${out.kpis.overshoot_pct}`;
  document.getElementById("kpiNonCirc").textContent = `I/Q Dairesel Olmama: ${out.kpis.non_circularity}`;

  drawConstellation(document.getElementById("cvConstellation"), out.constellation);
  drawPsd(document.getElementById("cvPsd"), out.psd);
  drawTransient(document.getElementById("cvTransient"), out.transient);
  drawRadarPolygon(document.getElementById("cvRadar"), out.radar_polygon);
  renderProbabilities(out.sei_classification);
}

async function downloadSigmf() {
  const res = await fetch("/api/export_sigmf", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(collectParams()),
  });
  const bundle = await res.json();

  // 1) .sigmf-meta JSON indir
  const metaBlob = new Blob([bundle.sigmf_meta_json], { type: "application/json" });
  const aMeta = document.createElement("a");
  aMeta.href = URL.createObjectURL(metaBlob);
  aMeta.download = `${bundle.filename_stem}.sigmf-meta`;
  aMeta.click();

  // 2) .sigmf-data cf32_le ikili dosya indir
  const binStr = atob(bundle.sigmf_data_base64);
  const bytes = new Uint8Array(binStr.length);
  for (let i = 0; i < binStr.length; i++) bytes[i] = binStr.charCodeAt(i);
  const dataBlob = new Blob([bytes], { type: "application/octet-stream" });
  const aData = document.createElement("a");
  aData.href = URL.createObjectURL(dataBlob);
  aData.download = `${bundle.filename_stem}.sigmf-data`;
  aData.click();
}

window.addEventListener("DOMContentLoaded", async () => {
  await initPresets();

  for (const id of SLIDER_IDS) {
    const el = document.getElementById(id);
    el.addEventListener("input", () => {
      document.getElementById(`val_${id}`).textContent = formatVal(id, el.value);
      clearTimeout(debounceTimer);
      debounceTimer = setTimeout(triggerSimulation, 35);
    });
  }

  document.getElementById("modulation").addEventListener("change", triggerSimulation);
  document.getElementById("btnRandomSeed").addEventListener("click", () => {
    currentSeed = Math.floor(Math.random() * 100000);
    triggerSimulation();
  });
  document.getElementById("btnExportSigmf").addEventListener("click", downloadSigmf);

  await triggerSimulation();
});
