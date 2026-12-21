#!/usr/bin/env python3
"""Zero-dependency persistent server for the interactive PCB soldering map."""
import argparse
import datetime
import json
import os
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
HTML_PATH = os.path.join(BASE_DIR, "index.html")
MAX_BODY_BYTES = 2 * 1024 * 1024

LOCK = threading.Lock()


def default_state():
    return {
        "version": 1,
        "activeBoard": "board-1",
        "boards": {
            "board-1": {
                "name": "第 1 块板",
                "soldered": [],
                "updatedAt": "",
            }
        },
        "history": [],
    }


def atomic_write_json(data_path, obj):
    os.makedirs(os.path.dirname(data_path), exist_ok=True)
    tmp_path = data_path + ".tmp"
    raw = json.dumps(obj, ensure_ascii=False, indent=2).encode("utf-8")
    with open(tmp_path, "wb") as f:
        f.write(raw)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp_path, data_path)


def ensure_data_file(data_path):
    os.makedirs(os.path.dirname(data_path), exist_ok=True)
    if not os.path.exists(data_path):
        atomic_write_json(data_path, default_state())


def read_state(data_path):
    with LOCK:
        ensure_data_file(data_path)
        with open(data_path, "rb") as f:
            return json.loads(f.read().decode("utf-8"))


def make_handler(data_path):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt, *args):
            pass

        def _send_bytes(self, status, content_type, data, cache_control="no-store"):
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", cache_control)
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            path = self.path.split("?", 1)[0]
            if path in ("/", "/index.html", "/pcb_soldering_map_web.html"):
                try:
                    with open(HTML_PATH, "rb") as f:
                        data = f.read()
                    self._send_bytes(200, "text/html; charset=utf-8", data, cache_control="no-cache")
                except FileNotFoundError:
                    self._send_bytes(404, "text/plain; charset=utf-8", b"HTML not found")
                return

            if path == "/api/progress":
                try:
                    st = read_state(data_path)
                    body = json.dumps(st, ensure_ascii=False).encode("utf-8")
                    self._send_bytes(200, "application/json; charset=utf-8", body, cache_control="no-store")
                except Exception as exc:
                    err = json.dumps({"ok": False, "error": str(exc)}).encode("utf-8")
                    self._send_bytes(500, "application/json; charset=utf-8", err)
                return

            self._send_bytes(404, "text/plain; charset=utf-8", b"Not Found")

        def do_POST(self):
            path = self.path.split("?", 1)[0]
            if path != "/api/progress":
                self._send_bytes(404, "text/plain; charset=utf-8", b"Not Found")
                return

            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                self._send_bytes(400, "application/json; charset=utf-8", b'{"ok":false,"error":"invalid content-length"}')
                return

            if length <= 0 or length > MAX_BODY_BYTES:
                self._send_bytes(413, "application/json; charset=utf-8", b'{"ok":false,"error":"payload size invalid"}')
                return

            raw = self.rfile.read(length)
            try:
                obj = json.loads(raw.decode("utf-8"))
            except Exception:
                self._send_bytes(400, "application/json; charset=utf-8", b'{"ok":false,"error":"invalid json"}')
                return

            if not isinstance(obj, dict) or not isinstance(obj.get("boards"), dict) or not isinstance(obj.get("activeBoard"), str):
                self._send_bytes(400, "application/json; charset=utf-8", b'{"ok":false,"error":"invalid schema"}')
                return

            with LOCK:
                atomic_write_json(data_path, obj)

            saved_at = datetime.datetime.now().isoformat(timespec="seconds")
            resp = json.dumps({"ok": True, "savedAt": saved_at}, ensure_ascii=False).encode("utf-8")
            self._send_bytes(200, "application/json; charset=utf-8", resp, cache_control="no-store")

    return Handler


def main():
    parser = argparse.ArgumentParser(description="USB-CANFD-RS485-RS232-TTL interactive PCB soldering map server")
    parser.add_argument("--host", default="0.0.0.0", help="Bind address (default: 0.0.0.0)")
    parser.add_argument("--port", type=int, default=18765, help="Listen port (default: 18765)")
    parser.add_argument(
        "--data-dir",
        default=os.path.join(BASE_DIR, "data"),
        help="Directory for persistent progress.json (default: <script_dir>/data)",
    )
    args = parser.parse_args()

    data_path = os.path.join(os.path.abspath(args.data_dir), "progress.json")
    ensure_data_file(data_path)

    srv = ThreadingHTTPServer((args.host, args.port), make_handler(data_path))
    print(f"Serving soldering map on http://{args.host}:{args.port}/ (data: {data_path})")
    srv.serve_forever()


if __name__ == "__main__":
    main()
