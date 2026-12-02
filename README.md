# Etkileşimli RF İzi ve SEI Taktik Analiz Laboratuvarı (`rf-fingerprint-lab-web`)

![Lisans: MIT](https://img.shields.io/badge/Lisans-MIT-blue.svg)
![Python 3.10+](https://img.shields.io/badge/Python-S%C4%B1f%C4%B1r%20Web%20Ba%C4%9F%C4%B1ml%C4%B1l%C4%B1%C4%9F%C4%B1-3776AB.svg)
![Çıktı: SigMF](https://img.shields.io/badge/D%C4%B1%C5%9Fa%20Aktar%C4%B1m-SigMF%20cf32__le-009E73.svg)

Donanım kusurlarını (**Saleh PA sıkıştırma ve AM/PM faz kayması, I/Q genlik/faz dengesizliği, LO DC sızıntısı, faz gürültüsü, darbe başı geçici rejim aşımı/çınlaması ve UMOP frekans çökmesi**) tarayıcı üzerinden gerçek zamanlı değiştirerek **takımyıldız diyagramı, güç spektrumu (ACPR), geçici rejim zarfı ve canlı SEI sınıflandırma olasılıklarını** izleyebileceğiniz açık kaynak web laboratuvarıdır.

> **Sıfır Harici Web Çatısı Bağımlılığı:** Ekstra hiçbir web paketi (`flask`, `fastapi` vb.) kurmanıza gerek kalmadan doğrudan Python standart kütüphanesindeki `ThreadingHTTPServer` ve çevrimdışı çalışan HTML5 Canvas arayüzü ile anında çalışır!

![Web Laboratuvarı 5 Emiter Vitrin Görünümü](figures/dashboard_signal_showcase.png)

---

## Temel Özellikler

1. **Canlı Fiziksel Katman RF Simülasyonu (`rf_engine.py`):**
   - `QPSK`, `16-QAM` ve `LFM Radar Chirp` modülasyonları
   - Gerçek zamanlı **EVM (%)**, **ACPR (dBc)**, **Turn-On Overshoot (%)** ve **I/Q Dairesel Olmama** metrikleri
2. **Ön-Eğitimli Canlı SEI Sınıflandırıcı & Anomali Dedektörü:**
   - 5 referans verici sınıfı (*Temiz SDR, Doyumlu TWTA, Kararsız LO, I/Q Dengesiz Telsiz, Aşınmış Modülatör*) üzerinde anlık olasılık dağılımı ve bilinmeyen emiter (anomali) mesafe skoru hesaplar.
3. **Tek Tıkla Açık Kaynak SigMF Kaydı İndirme (`/api/export_sigmf`):**
   - Ekranda oluşturduğunuz kusurlu sinyali standart `.sigmf-meta` (JSON) ve `.sigmf-data` (`cf32_le` binary I/Q) çifti olarak indirip GNU Radio, Inspectrum veya portföydeki diğer derin öğrenme projelerinde kullanabilirsiniz.

---

## Hızlı Başlangıç

```bash
pip install -r requirements.txt

# 1) Otomatik API doğrulaması ve vitrin grafiği üretimi:
python generate_preview.py

# 2) Canlı Web Arayüzünü başlatma:
python server.py --port 8765
```
Ardından tarayıcınızda **`http://127.0.0.1:8765`** adresini açın.

## REST API Uç Noktaları

| Yöntem | Uç Nokta | Açıklama |
| :--- | :--- | :--- |
| `GET` | `/api/health` | Sunucu sağlık ve model durumu kontrolü |
| `GET` | `/api/presets` | 5 referans emiter profilinin parametre listesi |
| `POST` | `/api/simulate` | Verilen donanım kusurlarıyla I/Q, PSD, UMOP ve SEI olasılıklarını döndürür |
| `POST` | `/api/export_sigmf` | Mevcut sinyali SigMF (`cf32_le` + JSON üstveri) olarak dışa aktarır |

## Lisans
Bu proje **MIT Lisansı** altında açık kaynaklıdır (`LICENSE`).
