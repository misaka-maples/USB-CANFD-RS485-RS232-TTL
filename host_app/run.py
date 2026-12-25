#!/usr/bin/env python3
"""Launcher for CANFD与多路串口双节点协同测试及数据分析软件 V1.0."""

from __future__ import annotations

import argparse
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _pick_port(host: str, preferred: int) -> int:
    for port in range(preferred, preferred + 40):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                s.bind((host, port))
                return port
            except OSError:
                continue
    return 0


def _open_window(url: str, app_mode: bool) -> None:
    time.sleep(0.9)
    if app_mode and os.environ.get("DISPLAY"):
        for browser in ("google-chrome", "chromium", "chromium-browser"):
            path = shutil.which(browser)
            if path:
                try:
                    subprocess.Popen(
                        [path, f"--app={url}", "--window-size=1480,920"],
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                    )
                    return
                except OSError:
                    pass
    try:
        webbrowser.open(url)
    except Exception:  # noqa: BLE001
        pass


def main() -> int:
    parser = argparse.ArgumentParser(description="CANFD与多路串口双节点协同测试及数据分析软件 V1.0")
    parser.add_argument("--host", default="127.0.0.1", help="监听地址（默认 127.0.0.1，局域网可用 0.0.0.0）")
    parser.add_argument("--port", type=int, default=18800, help="首选端口（默认 18800，被占用自动顺延）")
    parser.add_argument("--no-browser", action="store_true", help="启动后不自动打开浏览器/桌面窗口")
    parser.add_argument("--app", action="store_true", help="优先以 Chrome/Chromium 独立桌面应用窗口打开")
    args = parser.parse_args()

    try:
        import uvicorn
    except ImportError:
        print("缺少 uvicorn 依赖，请先执行: pip install -r requirements.txt", file=sys.stderr)
        return 1

    port = _pick_port(args.host, args.port) or args.port
    display_host = "127.0.0.1" if args.host == "0.0.0.0" else args.host
    url = f"http://{display_host}:{port}"

    print("=" * 64)
    print("  CANFD与多路串口双节点协同测试及数据分析软件 V1.0")
    print(f"  访问地址: {url}")
    print("  按 Ctrl+C 停止服务")
    print("=" * 64)

    if not args.no_browser:
        threading.Thread(target=_open_window, args=(url, args.app), daemon=True).start()

    uvicorn.run(
        "backend.app:app",
        host=args.host,
        port=port,
        log_level="warning",
        ws_ping_interval=20,
        ws_ping_timeout=20,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
