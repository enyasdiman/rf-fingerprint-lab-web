"""
Otomatik API Entegrasyon Testi ve GitHub Vitrin Grafiği Üreticisi
================================================================
1. ThreadingHTTPServer'ı geçici bir portta başlatır ve tüm uç noktaları
   (/api/health, /api/presets, /api/simulate, /api/export_sigmf, /) test eder.
2. 5 Referans Emiter Profilinin karşılaştırmalı takımyıldız, PSD, geçici rejim
   ve SEI sınıflandırma özet grafiğini (figures/dashboard_signal_showcase.png) üretir.
"""

from __future__ import annotations
import base64
import json
import threading
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
import numpy as np
import matplotlib.pyplot as plt

from server import RFLabRequestHandler, ENGINE
from rf_engine import PRESET_EMITTERS

ROOT = Path(__file__).resolve().parent


def verify_http_server() -> None:
    srv = ThreadingHTTPServer(("127.0.0.1", 0), RFLabRequestHandler)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        base = f"http://127.0.0.1:{port}"
        with urllib.request.urlopen(f"{base}/api/health") as r:
            health = json.loads(r.read().decode("utf-8"))
            assert health["status"] == "ok"

        with urllib.request.urlopen(f"{base}/") as r:
            html = r.read().decode("utf-8")
            assert "RF İZİ &amp; SEI ANALİZ LABORATUVARI" in html

        with urllib.request.urlopen(f"{base}/api/presets") as r:
            presets = json.loads(r.read().decode("utf-8"))["presets"]
            assert len(presets) == 5

        for p in presets:
            req = urllib.request.Request(
                f"{base}/api/simulate",
                data=json.dumps(p["params"]).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req) as r:
                out = json.loads(r.read().decode("utf-8"))
                assert out["sei_classification"]["predicted_emitter"] == p["name"], (
                    f"Beklenen {p['name']}, bulunan {out['sei_classification']['predicted_emitter']}"
                )

        req_exp = urllib.request.Request(
            f"{base}/api/export_sigmf",
            data=json.dumps(presets[0]["params"]).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req_exp) as r:
            bundle = json.loads(r.read().decode("utf-8"))
            iq_raw = np.frombuffer(base64.b64decode(bundle["sigmf_data_base64"]), dtype=np.complex64)
            assert len(iq_raw) == 880

        print(f"[OK] Web sunucusu ve 5/5 referans emiter canlı SEI testi başarıyla doğrulandı (Port={port}).")
    finally:
        srv.shutdown()
        srv.server_close()


def create_showcase_figure() -> None:
    fig_dir = ROOT / "figures"
    fig_dir.mkdir(parents=True, exist_ok=True)

    plt.style.use("dark_background")
    fig, axes = plt.subplots(2, 2, figsize=(14.4, 8.6), dpi=170)
    fig.patch.set_facecolor("#080e1a")
    for ax in axes.ravel():
        ax.set_facecolor("#0f172a")

    colors = ["#22d3ee", "#f43f5e", "#f59e0b", "#a855f7", "#10b981"]
    results = [ENGINE.simulate_and_identify(p["params"]) for p in PRESET_EMITTERS]

    # 1) Takımyıldız Karşılaştırması (Emiter-A Temiz vs Emiter-D I/Q Dengesiz)
    for idx in [0, 3]:
        c = results[idx]["constellation"]
        axes[0, 0].scatter(c["i"], c["q"], s=16, alpha=0.78, color=colors[idx], label=PRESET_EMITTERS[idx]["name"])
    axes[0, 0].axhline(0, color="#334155", lw=0.8)
    axes[0, 0].axvline(0, color="#334155", lw=0.8)
    axes[0, 0].set_title("1. I/Q Takımyıldız Çarpılması & LO DC Sızıntısı", color="#f8fafc")
    axes[0, 0].set_xlabel("I (Eş-Faz)")
    axes[0, 0].set_ylabel("Q (Diklik)")
    axes[0, 0].legend(fontsize=8.2, loc="upper right")
    axes[0, 0].grid(True, alpha=0.2)

    # 2) PSD ve ACPR Yan Lob Karşılaştırması
    for idx in [0, 1, 4]:
        psd = results[idx]["psd"]
        axes[0, 1].plot(psd["f_norm"], psd["power_db"], lw=1.6, color=colors[idx], label=PRESET_EMITTERS[idx]["name"])
    axes[0, 1].set_title("2. Güç Spektral Yoğunluğu (PSD) & PA Yan-Lob Büyümesi", color="#f8fafc")
    axes[0, 1].set_xlabel("Normalize Frekans [f / fs]")
    axes[0, 1].set_ylabel("Güç [dB]")
    axes[0, 1].set_ylim(-50, 3)
    axes[0, 1].legend(fontsize=8.0, loc="lower center")
    axes[0, 1].grid(True, alpha=0.2)

    # 3) Turn-On Geçici Rejim Zarfı
    for idx in range(5):
        tr = results[idx]["transient"]
        axes[1, 0].plot(tr["t_us"][:110], tr["env"][:110], lw=1.7, color=colors[idx], label=PRESET_EMITTERS[idx]["name"].split(":")[0])
    axes[1, 0].set_title("3. Darbe Yükselme Geçici Rejimi (Turn-On Overshoot & Ringing)", color="#f8fafc")
    axes[1, 0].set_xlabel("Zaman [µs]")
    axes[1, 0].set_ylabel("Normalize Zarf |s(t)|")
    axes[1, 0].legend(fontsize=8.0, ncol=2, loc="lower right")
    axes[1, 0].grid(True, alpha=0.2)

    # 4) 5 Emiterin Öznitelik Karşılaştırma Çubukları
    labels_cat = ["PA ACPR", "Geçici Aşım", "I/Q Kusuru", "Faz Gürültüsü", "EVM"]
    sel_axes = [0, 1, 3, 5, 7]
    x = np.arange(len(labels_cat))
    width = 0.15
    for idx in range(5):
        poly = results[idx]["radar_polygon"]
        vals = [poly[k]["value"] * 100.0 for k in sel_axes]
        axes[1, 1].bar(x + (idx - 2) * width, vals, width=width, color=colors[idx], label=f"Emiter-{chr(65+idx)}")
    axes[1, 1].set_xticks(x, labels_cat)
    axes[1, 1].set_ylabel("Normalize Kusur Şiddeti [0 - 100]")
    axes[1, 1].set_title("4. Çıkarılan Fiziksel RF Parmak İzi Vektörleri", color="#f8fafc")
    axes[1, 1].legend(fontsize=8.0, ncol=3)
    axes[1, 1].grid(True, axis="y", alpha=0.2)

    fig.suptitle("RF İzi & SEI Taktik Web Laboratuvarı — 5 Referans Emiter Vitrin Özeti", fontsize=13, fontweight="bold", color="#22d3ee", y=1.01)
    fig.tight_layout()
    fig.savefig(fig_dir / "dashboard_signal_showcase.png", dpi=170, bbox_inches="tight", facecolor=fig.get_facecolor())
    plt.close(fig)
    print("[OK] Vitrin grafiği oluşturuldu: figures/dashboard_signal_showcase.png")


if __name__ == "__main__":
    verify_http_server()
    create_showcase_figure()
