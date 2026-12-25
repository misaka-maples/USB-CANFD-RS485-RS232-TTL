"""Persistent JSON configuration storage for aliases, TX slots, and presets."""

from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import Any

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
CONFIG_PATH = DATA_DIR / "config.json"

DEFAULT_CONFIG: dict[str, Any] = {
    "aliases": {},
    "can_tx_slots": [
        {
            "id": "slot-1",
            "name": "CAN 2.0 心跳示例",
            "iface": "can0",
            "can_id": "123",
            "is_ext": False,
            "is_rtr": False,
            "is_fd": False,
            "brs": False,
            "esi": False,
            "data": "10 11 12 13 14 15 16 17",
            "period_ms": 500,
            "count": 0,
        },
        {
            "id": "slot-2",
            "name": "CAN-FD BRS 16B 示例",
            "iface": "can0",
            "can_id": "321",
            "is_ext": False,
            "is_rtr": False,
            "is_fd": True,
            "brs": True,
            "esi": False,
            "data": "00 11 22 33 44 55 66 77 88 99 AA BB CC DD EE FF",
            "period_ms": 1000,
            "count": 0,
        },
    ],
    "serial_presets": [
        {
            "id": "sp-1",
            "name": "Modbus 读保持寄存器",
            "mode": "hex",
            "data": "01 03 00 00 00 02",
            "ending": "none",
            "checksum": "modbus_crc16",
        },
        {
            "id": "sp-2",
            "name": "AT 测试指令",
            "mode": "text",
            "data": "AT",
            "ending": "crlf",
            "checksum": "none",
        },
        {
            "id": "sp-3",
            "name": "ASCII 回环样本",
            "mode": "text",
            "data": "CANFD-UART-Loopback-Test",
            "ending": "crlf",
            "checksum": "none",
        },
    ],
    "serial_prefs": {},
    "ui": {
        "theme": "dark",
    },
}


class ConfigStore:
    """Thread-safe JSON config store."""

    def __init__(self, path: Path = CONFIG_PATH) -> None:
        self._path = path
        self._lock = threading.RLock()
        self._data: dict[str, Any] = self._load()

    def _deep_copy(self, obj: Any) -> Any:
        return json.loads(json.dumps(obj))

    def _load(self) -> dict[str, Any]:
        merged = self._deep_copy(DEFAULT_CONFIG)
        if not self._path.is_file():
            return merged
        try:
            loaded = json.loads(self._path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                for key, val in loaded.items():
                    if key in ("aliases", "serial_prefs", "ui") and isinstance(val, dict):
                        merged[key].update(val)
                    else:
                        merged[key] = val
        except (OSError, json.JSONDecodeError):
            pass
        return merged

    def _save_locked(self) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self._path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self._data, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(self._path)

    def get_all(self) -> dict[str, Any]:
        with self._lock:
            return self._deep_copy(self._data)

    def set_alias(self, board_key: str, alias: str) -> dict[str, Any]:
        with self._lock:
            aliases = self._data.setdefault("aliases", {})
            clean = alias.strip()
            if clean:
                aliases[board_key] = clean[:40]
            else:
                aliases.pop(board_key, None)
            self._save_locked()
            return self._deep_copy(aliases)

    def set_can_tx_slots(self, slots: list[dict[str, Any]]) -> list[dict[str, Any]]:
        with self._lock:
            self._data["can_tx_slots"] = slots[:100]
            self._save_locked()
            return self._deep_copy(self._data["can_tx_slots"])

    def set_serial_presets(self, presets: list[dict[str, Any]]) -> list[dict[str, Any]]:
        with self._lock:
            self._data["serial_presets"] = presets[:100]
            self._save_locked()
            return self._deep_copy(self._data["serial_presets"])

    def update_ui(self, patch: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            ui = self._data.setdefault("ui", {})
            ui.update(patch)
            self._save_locked()
            return self._deep_copy(ui)

    def update_serial_pref(self, port: str, pref: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            prefs = self._data.setdefault("serial_prefs", {})
            prefs[port] = pref
            self._save_locked()
            return self._deep_copy(prefs[port])
