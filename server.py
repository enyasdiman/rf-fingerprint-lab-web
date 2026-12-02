"""
Sıfır-Bağımlılıklı Web Sunucusu (Python Standart Kütüphanesi ThreadingHTTPServer)
=================================================================================
Çalıştırma:
    python server.py --port 8765
Ardından tarayıcıda http://localhost:8765 adresini açın.
"""

from __future__ import annotations
import argparse
import json
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from rf_engine import LiveSEIEngine, PRESET_EMITTERS

STATIC_DIR = Path(__file__).resolve().parent / "static"
ENGINE = LiveSEIEngine()


class RFLabRequestHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, directory=str(STATIC_DIR), **kwargs)

    def _send_json(self, payload: Any, status: int = 200) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: Any) -> None:
        return  # Temiz konsol çıktısı

    def do_GET(self) -> None:
        if self.path == "/api/health":
            self._send_json({"status": "ok", "emitters": len(PRESET_EMITTERS)})
        elif self.path == "/api/presets":
            self._send_json({"presets": PRESET_EMITTERS})
        else:
            super().do_GET()

    def do_POST(self) -> None:
        length = int(self.headers.get("Content-Length", "0"))
        raw_body = self.rfile.read(length).decode("utf-8") if length > 0 else "{}"
        try:
            data = json.loads(raw_body)
        except json.JSONDecodeError:
            self._send_json({"error": "Geçersiz JSON gövdesi"}, status=400)
            return

        if self.path == "/api/simulate":
            result = ENGINE.simulate_and_identify(data)
            self._send_json(result)
        elif self.path == "/api/export_sigmf":
            bundle = ENGINE.export_sigmf_bundle(data)
            self._send_json(bundle)
        else:
            self._send_json({"error": "Bilinmeyen uç nokta"}, status=404)


def main() -> None:
    parser = argparse.ArgumentParser(description="Etkileşimli RF İzi ve SEI Analiz Laboratuvarı")
    parser.add_argument("--host", default="127.0.0.1", help="Dinlenecek arayüz (varsayılan: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8765, help="HTTP port numarası (varsayılan: 8765)")
    args = parser.parse_args()

    server = ThreadingHTTPServer((args.host, args.port), RFLabRequestHandler)
    print(f"==================================================================")
    print(f" Etkileşimli RF İzi & SEI Analiz Laboratuvarı Hazır!")
    print(f" Tarayıcı Adresi : http://{args.host}:{args.port}")
    print(f" Durdurmak için  : Ctrl+C")
    print(f"==================================================================")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nSunucu kapatıldı.")
        server.server_close()


if __name__ == "__main__":
    main()
