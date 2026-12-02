"""
Gerçek Zamanlı Etkileşimli RF Parmak İzi & SEI Simülasyon Motoru
===============================================================
Web arayüzündeki kaydırıcı (slider) parametrelerini milisaniyeler içinde işleyerek:
- I/Q Takımyıldız Diyagramı & EVM (Error Vector Magnitude)
- Darbe Yükselme Kenarı (Turn-On Transient) Zarfı & Anlık Frekans (UMOP)
- Güç Spektral Yoğunluğu (PSD) & Bitişik Kanal Güç Oranı (ACPR)
- 8-Boyutlu Normalize RF İzi Örümcek/Radar Vektörü
- 5 Referans Emiter Profili Üzerinden Canlı SEI Sınıflandırma Olasılıkları + SigMF Çıktısı
üretir.
"""

from __future__ import annotations
import base64
import json
from dataclasses import dataclass, asdict
from typing import Dict, Any, List, Tuple
import numpy as np
from scipy import signal, stats
from sklearn.ensemble import RandomForestClassifier
from sklearn.preprocessing import StandardScaler
from sklearn.pipeline import make_pipeline


@dataclass
class SimParams:
    modulation: str = "QPSK"          # "QPSK", "16QAM", "LFM"
    pa_beta: float = 0.85             # Saleh sıkıştırma katsayısı [0.0 .. 2.2]
    ampm_rad: float = 0.45            # Saleh AM/PM faz bükülmesi [0.0 .. 1.6] rad
    iq_gain_db: float = 0.35          # I/Q kazanç dengesizliği [-2.0 .. +2.0] dB
    iq_phase_deg: float = 1.8         # I/Q faz diklik hatası [-10.0 .. +10.0] derece
    dc_offset: float = 0.02           # LO DC sızıntısı [0.0 .. 0.15]
    phase_noise_std: float = 0.005    # Faz gürültüsü [0.0 .. 0.03] rad/örnek
    transient_zeta: float = 0.32      # Turn-on sönüm oranı [0.12 .. 0.85] (küçükse yüksek aşım!)
    droop_khz: float = -35.0          # Darbe içi frekans çökmesi [-150 .. +150] kHz
    multipath_alpha: float = 0.0      # Yansıma katsayısı [0.0 .. 0.65]
    snr_db: float = 22.0              # SNR [-5 .. 40] dB
    seed: int = 42


PRESET_EMITTERS: List[Dict[str, Any]] = [
    {
        "id": "emiter_a",
        "name": "Emiter-A: Referans Temiz SDR",
        "badge": "Düşük Kusur",
        "params": asdict(SimParams("QPSK", 0.22, 0.12, 0.12, 0.6, 0.008, 0.0025, 0.68, -8.0, 0.0, 25.0)),
    },
    {
        "id": "emiter_b",
        "name": "Emiter-B: Doyumlu TWTA Radar/Verici",
        "badge": "Yüksek PA AM/PM",
        "params": asdict(SimParams("QPSK", 1.65, 1.25, 0.30, 1.5, 0.018, 0.0065, 0.26, -85.0, 0.0, 22.0)),
    },
    {
        "id": "emiter_c",
        "name": "Emiter-C: Kararsız LO / Faz Gürültülü",
        "badge": "Yüksek Faz Gürültüsü",
        "params": asdict(SimParams("QPSK", 0.55, 0.30, -0.25, -1.4, 0.015, 0.0210, 0.48, 28.0, 0.0, 22.0)),
    },
    {
        "id": "emiter_d",
        "name": "Emiter-D: I/Q Dengesiz Taktik Telsiz",
        "badge": "I/Q & LO Sızıntısı",
        "params": asdict(SimParams("QPSK", 0.65, 0.38, 1.45, 7.2, 0.085, 0.0050, 0.44, -22.0, 0.0, 22.0)),
    },
    {
        "id": "emiter_e",
        "name": "Emiter-E: Aşınmış Modülatör + Ringing",
        "badge": "Şiddetli Transient",
        "params": asdict(SimParams("QPSK", 1.35, 0.95, -0.95, -4.8, 0.045, 0.0110, 0.15, -125.0, 0.0, 22.0)),
    },
]


def _rrc_taps(sps: int = 4, beta: float = 0.35, span: int = 8) -> np.ndarray:
    n = np.arange(-span * sps // 2, span * sps // 2 + 1, dtype=np.float64)
    t = n / sps
    h = np.zeros_like(t)
    for idx, ti in enumerate(t):
        if abs(ti) < 1e-12:
            h[idx] = 1.0 - beta + 4.0 * beta / np.pi
        elif abs(abs(ti) - 1.0 / (4.0 * beta)) < 1e-12:
            h[idx] = (beta / np.sqrt(2.0)) * (
                (1.0 + 2.0 / np.pi) * np.sin(np.pi / (4.0 * beta))
                + (1.0 - 2.0 / np.pi) * np.cos(np.pi / (4.0 * beta))
            )
        else:
            h[idx] = (np.sin(np.pi * ti * (1.0 - beta)) + 4.0 * beta * ti * np.cos(np.pi * ti * (1.0 + beta))) / (
                np.pi * ti * (1.0 - (4.0 * beta * ti) ** 2)
            )
    return h / np.sqrt(np.sum(h ** 2))


RRC = _rrc_taps()


def synthesize_waveform(p: SimParams, rng: np.random.Generator | None = None) -> Dict[str, Any]:
    """Verilen parametrelerle tabanbant dalga şekli, spektrum, transient ve öznitelikleri üretir."""
    if rng is None:
        rng = np.random.default_rng(p.seed)

    sps = 4
    n_syms = 220
    N = n_syms * sps  # 880 örnek
    fs = 20e6

    if p.modulation == "16QAM":
        lv = np.array([-3.0, -1.0, 1.0, 3.0]) / np.sqrt(10.0)
        syms_ideal = rng.choice(lv, size=n_syms) + 1j * rng.choice(lv, size=n_syms)
    elif p.modulation == "LFM":
        t_c = np.linspace(-0.5, 0.5, N)
        syms_ideal = np.exp(1j * np.pi * 4.0 * (np.linspace(-0.5, 0.5, n_syms) ** 2))
    else:
        lv = np.array([-1.0, 1.0]) / np.sqrt(2.0)
        syms_ideal = rng.choice(lv, size=n_syms) + 1j * rng.choice(lv, size=n_syms)

    if p.modulation == "LFM":
        t_vec = np.arange(N) / fs
        bw = 4.5e6
        T_tot = N / fs
        bb_ideal = np.exp(1j * np.pi * (bw / T_tot) * ((t_vec - T_tot / 2.0) ** 2))
    else:
        up = np.zeros(N, dtype=np.complex128)
        up[::sps] = syms_ideal
        bb_ideal = signal.lfilter(RRC, [1.0], up)
        bb_ideal = bb_ideal / (np.sqrt(np.mean(np.abs(bb_ideal[64:]) ** 2)) + 1e-12)
        # İlk 120 örnek (6 µs) sabit CW darbe başı önsözü (Turn-On Transient zarfını net ölçmek için!)
        bb_ideal[:120] = 1.0 + 0.0j

    # 1) Turn-On Yükselme Geçici Rejimi Zarfı (İlk 120 örnek üzerinde görünür darbe zarfı)
    t_s = np.arange(N) / fs
    t_on = 0.4e-6
    zeta = float(np.clip(p.transient_zeta, 0.10, 0.92))
    wn = 2.0 * np.pi * 3.2e6
    wd = wn * np.sqrt(1.0 - zeta ** 2)
    tr_env = np.zeros(N)
    pos = t_s >= t_on
    tp = t_s[pos] - t_on
    tr_env[pos] = np.clip(
        1.0 - (np.exp(-zeta * wn * tp) / np.sqrt(1.0 - zeta ** 2)) * np.sin(wd * tp + np.arccos(zeta)),
        0.0,
        None,
    )

    # 2) Parazitik UMOP Frekans Çökmesi (Droop) + Faz Gürültüsü
    tau_norm = np.linspace(0.0, 1.0, N)
    f_droop = (p.droop_khz * 1e3) * tau_norm
    phi_droop = 2.0 * np.pi * np.cumsum(f_droop) / fs
    phi_pn = np.cumsum(rng.normal(0.0, p.phase_noise_std, size=N))

    x_mod = bb_ideal * tr_env * np.exp(1j * (phi_droop + phi_pn))

    # 3) I/Q Genlik & Faz Dengesizliği + DC Sızıntısı
    g_lin = 10.0 ** (p.iq_gain_db / 20.0)
    eps = (g_lin - 1.0) / (g_lin + 1.0)
    dphi = np.deg2rad(p.iq_phase_deg)
    xi, xq = np.real(x_mod), np.imag(x_mod)
    yi = (1.0 + eps) * xi * np.cos(dphi / 2.0) - xq * np.sin(dphi / 2.0) + p.dc_offset
    yq = (1.0 - eps) * xq * np.cos(dphi / 2.0) - xi * np.sin(dphi / 2.0) - 0.6 * p.dc_offset
    z_iq = yi + 1j * yq

    # 4) Saleh PA Doğrusal Olmama + Hafif Asimetrik Hafıza
    r = np.abs(z_iq)
    psi = np.angle(z_iq)
    alpha_a = 1.0 + 0.65 * p.pa_beta
    am_am = (alpha_a * r) / (1.0 + p.pa_beta * (r ** 2))
    am_pm = (p.ampm_rad * (r ** 2)) / (1.0 + 0.85 * p.pa_beta * (r ** 2))
    s_tx = am_am * np.exp(1j * (psi + am_pm))
    s_tx = s_tx + (0.09 * p.pa_beta) * np.concatenate([[0.0j], s_tx[:-1] * (np.abs(s_tx[:-1]) ** 2)])

    # Aktif bölge gücü normalizasyonu
    steady = slice(120, N - 20)
    s_tx = s_tx / (np.sqrt(np.mean(np.abs(s_tx[steady]) ** 2)) + 1e-12)

    # 5) Çok Yollu Kanal + AWGN
    if p.multipath_alpha > 1e-4:
        h_ch = np.array([1.0, 0.0, 0.0, p.multipath_alpha * np.exp(1j * 0.9), 0.0, 0.35 * p.multipath_alpha * np.exp(-1j * 1.2)])
        h_ch = h_ch / np.linalg.norm(h_ch)
        rx_clean = np.convolve(s_tx, h_ch, mode="full")[:N]
    else:
        rx_clean = s_tx.copy()

    snr_lin = 10.0 ** (p.snr_db / 10.0)
    n_std = np.sqrt(1.0 / (2.0 * snr_lin))
    rx = rx_clean + rng.normal(0.0, n_std, size=N) + 1j * rng.normal(0.0, n_std, size=N)

    # Sembol örnekleme, taşıyıcı/droop faz izleme (VSA Costas/PLL eşdeğeri) ve EVM hesabı
    delay = 16
    sym_indices = np.arange(36, n_syms - 12)
    sample_indices = sym_indices * sps + delay
    rx_s = rx[sample_indices]
    id_s = syms_ideal[sym_indices]

    # İdeal sembol fazını soyup 2. derece yavaş taşıyıcı/droop faz sürüklenmesini izle,
    # ancak PA AM/PM, I/Q diklik çarpılması, DC sızıntısı ve yüksek frekanslı faz gürültüsünü koru!
    ph_err = np.unwrap(np.angle(rx_s * np.conj(id_s)))
    k_grid = np.linspace(-0.5, 0.5, len(ph_err))
    carrier_track = np.polyval(np.polyfit(k_grid, ph_err, 2), k_grid)
    rx_derot = rx_s * np.exp(-1j * carrier_track)
    gain_align = float(np.real(np.vdot(rx_derot, id_s)) / (np.real(np.vdot(rx_derot, rx_derot)) + 1e-12))
    rx_aligned = rx_derot * gain_align
    evm_pct = float(np.sqrt(np.mean(np.abs(rx_aligned - id_s) ** 2) / (np.mean(np.abs(id_s) ** 2) + 1e-12)) * 100.0)

    # PSD ve ACPR Hesabı (512-FFT Welch benzeri)
    nfft = 256
    win = np.hanning(nfft)
    psd_acc = np.zeros(nfft)
    cnt = 0
    for st in range(120, N - nfft, nfft // 2):
        seg = rx[st : st + nfft] * win
        psd_acc += np.abs(np.fft.fftshift(np.fft.fft(seg))) ** 2
        cnt += 1
    psd_acc /= max(cnt, 1)
    psd_db = 10.0 * np.log10(psd_acc / (np.max(psd_acc) + 1e-12) + 1e-7)
    f_norm = np.linspace(-0.5, 0.5, nfft)

    inband_pwr = float(np.sum(psd_acc[92:164])) + 1e-12
    adj_lower = float(np.sum(psd_acc[36:86]))
    adj_upper = float(np.sum(psd_acc[170:220]))
    acpr_db = float(10.0 * np.log10((0.5 * (adj_lower + adj_upper) + 1e-12) / inband_pwr))

    # Turn-on Transient Zarfı (ilk 115 örnek CW darbe başı üzerinde net aşım & ringing!)
    z_ref_clean = bb_ideal + 1e-9
    de_mod = rx / np.exp(1j * np.angle(z_ref_clean))
    inst_phase = np.unwrap(np.angle(de_mod[140 : N - 20]))
    t_ph = np.linspace(0.0, 1.0, len(inst_phase))
    ph_poly = np.polyfit(t_ph, inst_phase, 2)
    ph_trend = np.polyval(ph_poly, t_ph)
    # Trend türevi -> pürüzsüz UMOP anlık frekans kayması [kHz]
    inst_freq_khz = np.diff(ph_trend) * fs / (2.0 * np.pi * 1e3)
    # Trend çıkarılmış faz kalıntısının farkı -> gerçek LO faz gürültüsü jitter'ı!
    pn_jitter = float(np.std(np.diff(inst_phase - ph_trend)))

    # 8-Boyutlu Fiziksel RF Parmak İzi Öznitelikleri (SEI Sınıflandırıcı için)
    n_on_idx = int(t_on * fs)
    cw_steady = float(np.mean(np.abs(rx[75:115]))) + 1e-9
    env_tr_norm = np.abs(rx[:120]) / cw_steady
    tr_seg = env_tr_norm[n_on_idx : 115]
    overshoot = float(np.max(tr_seg) - 1.0)
    ring_std = float(np.std(tr_seg[10:70] - 1.0))

    z_st = rx_aligned - np.mean(rx_aligned)
    non_circ = float(np.abs(np.mean(z_st ** 2)) / (np.mean(np.abs(z_st) ** 2) + 1e-9))
    dc_mag = float(np.abs(np.mean(rx_aligned)))
    env_kurt = float(stats.kurtosis(np.abs(rx[steady])))
    sb_asym = float(10.0 * np.log10((adj_upper + 1e-9) / (adj_lower + 1e-9)))
    droop_est = float(inst_freq_khz[-1] - inst_freq_khz[0])

    feat_vec = np.array([overshoot, ring_std, non_circ, dc_mag, env_kurt, acpr_db, sb_asym, droop_est / 100.0, pn_jitter * 50.0])

    # Radar grafiği için [0, 1] aralığına dengeli normalize 8 gösterge
    radar_axes = [
        ("PA Yan-Lob (ACPR)", float(np.clip((acpr_db + 34.0) / 20.0, 0.06, 0.98))),
        ("Geçici Aşım", float(np.clip(overshoot / 0.72, 0.06, 0.98))),
        ("Çınlama (Ringing)", float(np.clip(ring_std / 0.24, 0.06, 0.98))),
        ("I/Q Dengesizliği", float(np.clip(non_circ / 0.35, 0.06, 0.98))),
        ("LO DC Sızıntısı", float(np.clip(dc_mag / 0.12, 0.06, 0.98))),
        ("Faz Gürültüsü", float(np.clip(pn_jitter / 0.045, 0.06, 0.98))),
        ("UMOP Frek. Kayma", float(np.clip(abs(droop_est) / 145.0, 0.06, 0.98))),
        ("EVM Bozulması", float(np.clip(evm_pct / 28.0, 0.06, 0.98))),
    ]

    return {
        "raw_iq": rx.astype(np.complex64),
        "feature_vector": feat_vec,
        "constellation": {
            "i": np.round(np.real(rx_aligned[:160]), 4).tolist(),
            "q": np.round(np.imag(rx_aligned[:160]), 4).tolist(),
            "ideal_i": np.round(np.real(id_s[:64]), 4).tolist(),
            "ideal_q": np.round(np.imag(id_s[:64]), 4).tolist(),
        },
        "psd": {
            "f_norm": np.round(f_norm, 4).tolist(),
            "power_db": np.round(psd_db, 2).tolist(),
        },
        "transient": {
            "t_us": np.round(t_s[:118] * 1e6, 3).tolist(),
            "env": np.round(env_tr_norm[:118], 4).tolist(),
            "t_if_us": np.round(t_s[140 : N - 21 : 4] * 1e6, 3).tolist(),
            "inst_freq_khz": np.round(inst_freq_khz[::4], 2).tolist(),
        },
        "kpis": {
            "evm_pct": round(evm_pct, 2),
            "acpr_db": round(acpr_db, 2),
            "overshoot_pct": round(max(0.0, overshoot * 100.0), 1),
            "non_circularity": round(non_circ, 4),
        },
        "radar_polygon": [{"label": k, "value": round(v, 3)} for k, v in radar_axes],
    }


class LiveSEIEngine:
    """5 Referans Emiter Profili üzerinde ön-eğitimli canlı SEI sınıflandırıcı motoru."""

    def __init__(self) -> None:
        rng = np.random.default_rng(2026)
        X, y = [], []
        snrs = [5.0, 10.0, 15.0, 20.0, 25.0, 30.0]
        for idx, preset in enumerate(PRESET_EMITTERS):
            base = preset["params"]
            for m in range(140):
                p_dict = dict(base)
                p_dict["snr_db"] = snrs[m % len(snrs)]
                # Küçük donanım toleransı jitter'ı
                p_dict["pa_beta"] = max(0.05, base["pa_beta"] * (1.0 + rng.normal(0, 0.04)))
                p_dict["transient_zeta"] = np.clip(base["transient_zeta"] * (1.0 + rng.normal(0, 0.04)), 0.11, 0.88)
                p_dict["seed"] = int(rng.integers(1, 1_000_000))
                out = synthesize_waveform(SimParams(**p_dict), rng=rng)
                X.append(out["feature_vector"])
                y.append(idx)

        self.X_ref = np.stack(X)
        self.y_ref = np.array(y, dtype=np.int64)
        self.clf = make_pipeline(
            StandardScaler(),
            RandomForestClassifier(n_estimators=180, max_depth=14, random_state=42),
        )
        self.clf.fit(self.X_ref, self.y_ref)

    def simulate_and_identify(self, raw_params: Dict[str, Any]) -> Dict[str, Any]:
        valid_keys = {k for k in SimParams.__dataclass_fields__.keys()}
        clean_kwargs = {k: raw_params[k] for k in raw_params if k in valid_keys}
        params = SimParams(**clean_kwargs)
        sim = synthesize_waveform(params)
        feat = sim["feature_vector"].reshape(1, -1)
        probs = self.clf.predict_proba(feat)[0]
        top_idx = int(np.argmax(probs))

        # Bilinmeyen emiter / anomali skoru (en yakın sınıf merkezine normalize Öklid uzaklığı)
        scaler: StandardScaler = self.clf.named_steps["standardscaler"]
        z_f = scaler.transform(feat)[0]
        z_cls = scaler.transform(self.X_ref[self.y_ref == top_idx])
        dist = float(np.linalg.norm(z_f - np.mean(z_cls, axis=0)) / np.sqrt(len(z_f)))
        anomaly_score = round(float(np.clip(dist / 3.0, 0.0, 1.0) * 100.0), 1)

        predictions = [
            {
                "id": PRESET_EMITTERS[i]["id"],
                "name": PRESET_EMITTERS[i]["name"],
                "prob_pct": round(float(probs[i] * 100.0), 1),
            }
            for i in range(len(PRESET_EMITTERS))
        ]

        return {
            "params": asdict(params),
            "constellation": sim["constellation"],
            "psd": sim["psd"],
            "transient": sim["transient"],
            "kpis": sim["kpis"],
            "radar_polygon": sim["radar_polygon"],
            "sei_classification": {
                "predicted_emitter": PRESET_EMITTERS[top_idx]["name"],
                "confidence_pct": round(float(probs[top_idx] * 100.0), 1),
                "anomaly_score_pct": anomaly_score,
                "probabilities": predictions,
            },
        }

    def export_sigmf_bundle(self, raw_params: Dict[str, Any]) -> Dict[str, str]:
        valid_keys = {k for k in SimParams.__dataclass_fields__.keys()}
        params = SimParams(**{k: raw_params[k] for k in raw_params if k in valid_keys})
        sim = synthesize_waveform(params)
        iq_bytes = sim["raw_iq"].astype(np.complex64).tobytes()
        meta = {
            "global": {
                "core:datatype": "cf32_le",
                "core:sample_rate": 20000000.0,
                "core:version": "1.0.0",
                "core:description": "Exported from Interactive RF Fingerprint & SEI Web Lab",
                "core:license": "MIT",
            },
            "captures": [{"core:sample_start": 0, "core:frequency": 2450000000.0}],
            "annotations": [
                {
                    "core:sample_start": 0,
                    "core:sample_count": int(len(sim["raw_iq"])),
                    "core:label": params.modulation,
                    "sei:sim_params": asdict(params),
                }
            ],
        }
        return {
            "sigmf_meta_json": json.dumps(meta, indent=2, ensure_ascii=False),
            "sigmf_data_base64": base64.b64encode(iq_bytes).decode("ascii"),
            "filename_stem": f"rf_fingerprint_{params.modulation.lower()}_snr{int(params.snr_db)}dB",
        }
