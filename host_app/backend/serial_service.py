"""Multi-port USB serial (3.3V TTL / RS232 / RS485) service via pyserial."""

from __future__ import annotations

import collections
import threading
import time
from typing import Any, Callable

import serial  # type: ignore[import-untyped]

from backend.can_service import parse_hex_bytes

PARITY_MAP = {
    "N": serial.PARITY_NONE,
    "E": serial.PARITY_EVEN,
    "O": serial.PARITY_ODD,
    "M": serial.PARITY_MARK,
    "S": serial.PARITY_SPACE,
}

STOPBITS_MAP = {
    "1": serial.STOPBITS_ONE,
    "1.5": serial.STOPBITS_ONE_POINT_FIVE,
    "2": serial.STOPBITS_TWO,
}

BYTESIZE_MAP = {
    5: serial.FIVEBITS,
    6: serial.SIXBITS,
    7: serial.SEVENBITS,
    8: serial.EIGHTBITS,
}


def crc16_modbus(data: bytes) -> bytes:
    """Return 2-byte Modbus RTU CRC16 in little-endian (Lo, Hi) order."""
    crc = 0xFFFF
    for b in data:
        crc ^= b
        for _ in range(8):
            if crc & 1:
                crc = (crc >> 1) ^ 0xA001
            else:
                crc >>= 1
    return bytes((crc & 0xFF, (crc >> 8) & 0xFF))


def crc16_ccitt(data: bytes) -> bytes:
    """Return 2-byte CRC16-CCITT (poly 0x1021, init 0xFFFF) big-endian."""
    crc = 0xFFFF
    for b in data:
        crc ^= b << 8
        for _ in range(8):
            if crc & 0x8000:
                crc = ((crc << 1) ^ 0x1021) & 0xFFFF
            else:
                crc = (crc << 1) & 0xFFFF
    return bytes(((crc >> 8) & 0xFF, crc & 0xFF))


def append_checksum(payload: bytes, kind: str) -> bytes:
    """Append selected checksum bytes to payload."""
    kind = (kind or "none").lower()
    if kind in ("none", ""):
        return payload
    if kind == "modbus_crc16":
        return payload + crc16_modbus(payload)
    if kind == "crc16_ccitt":
        return payload + crc16_ccitt(payload)
    if kind == "sum8":
        return payload + bytes((sum(payload) & 0xFF,))
    if kind == "xor8":
        x = 0
        for b in payload:
            x ^= b
        return payload + bytes((x,))
    raise ValueError(f"未知校验类型: {kind}")


def encode_serial_payload(
    data: str,
    mode: str = "hex",
    ending: str = "none",
    checksum: str = "none",
) -> bytes:
    """Encode user text or hex string into wire bytes with optional ending & checksum."""
    mode = mode.lower()
    if mode == "hex":
        payload = parse_hex_bytes(data)
    elif mode == "text":
        payload = data.encode("utf-8", errors="replace")
    else:
        raise ValueError(f"未知发送模式: {mode}")

    ending_map = {
        "none": b"",
        "crlf": b"\r\n",
        "lf": b"\n",
        "cr": b"\r",
    }
    if ending not in ending_map:
        raise ValueError(f"未知行尾格式: {ending}")
    payload += ending_map[ending]
    return append_checksum(payload, checksum)


class _SerialChannel:
    """Managed single serial port with background reader thread."""

    def __init__(
        self,
        port: str,
        baudrate: int,
        bytesize: int,
        parity: str,
        stopbits: str,
        rtscts: bool,
        xonxoff: bool,
        iface_mode: str,
        on_chunk: Callable[[dict[str, Any]], None],
        on_error: Callable[[str, str], None],
        max_buffer: int = 5000,
    ) -> None:
        self.port = port
        self.config = {
            "baudrate": baudrate,
            "bytesize": bytesize,
            "parity": parity,
            "stopbits": stopbits,
            "rtscts": rtscts,
            "xonxoff": xonxoff,
            "iface_mode": iface_mode,
        }
        self._on_chunk = on_chunk
        self._on_error = on_error
        self._ser: serial.Serial | None = None
        self._stop = threading.Event()
        self._tx_lock = threading.Lock()
        self._hist_lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self.history: collections.deque[dict[str, Any]] = collections.deque(maxlen=max_buffer)
        self._seq = 0
        self.rx_bytes = 0
        self.tx_bytes = 0
        self.rx_chunks = 0
        self.tx_chunks = 0
        self.window_rx = 0
        self.window_tx = 0
        self.window_ts = time.monotonic()
        self.rx_bps = 0.0
        self.tx_bps = 0.0
        self.last_error = ""
        self.dtr = False
        self.rts = False

    def start(self) -> None:
        ser = serial.Serial(
            port=self.port,
            baudrate=int(self.config["baudrate"]),
            bytesize=BYTESIZE_MAP.get(int(self.config["bytesize"]), serial.EIGHTBITS),
            parity=PARITY_MAP.get(str(self.config["parity"]).upper(), serial.PARITY_NONE),
            stopbits=STOPBITS_MAP.get(str(self.config["stopbits"]), serial.STOPBITS_ONE),
            rtscts=bool(self.config["rtscts"]),
            xonxoff=bool(self.config["xonxoff"]),
            timeout=0.04,
            write_timeout=2.0,
        )
        # Keep DTR/RTS clean (not asserting stray levels on external boards)
        try:
            ser.dtr = False
            ser.rts = False
        except OSError:
            pass
        ser.reset_input_buffer()
        self._ser = ser
        self._thread = threading.Thread(target=self._loop, name=f"ser-rx-{self.port}", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=1.5)
        if self._ser:
            try:
                self._ser.close()
            except OSError:
                pass
            self._ser = None

    def _record(self, direction: str, raw: bytes) -> dict[str, Any]:
        self._seq += 1
        chunk = {
            "seq": self._seq,
            "ts": time.time(),
            "port": self.port,
            "dir": direction,
            "len": len(raw),
            "hex": raw.hex(" ").upper(),
            "text": raw.decode("utf-8", errors="replace"),
            "ascii": "".join(chr(b) if 32 <= b < 127 else "." for b in raw),
        }
        with self._hist_lock:
            self.history.append(chunk)
        self._on_chunk(chunk)
        return chunk

    def _loop(self) -> None:
        ser = self._ser
        if ser is None:
            return
        while not self._stop.is_set():
            try:
                waiting = ser.in_waiting
                data = ser.read(max(1, min(waiting, 4096)))
            except (serial.SerialException, OSError) as exc:
                if self._stop.is_set():
                    break
                self.last_error = str(exc)
                self._on_error(self.port, self.last_error)
                break
            if not data:
                continue
            self.rx_bytes += len(data)
            self.rx_chunks += 1
            self.window_rx += len(data)
            self._record("RX", data)

    def send_bytes(self, raw: bytes) -> dict[str, Any]:
        ser = self._ser
        if ser is None or not ser.is_open:
            raise RuntimeError(f"串口 {self.port} 未打开")
        if not raw:
            raise ValueError("发送内容不能为空")
        with self._tx_lock:
            ser.write(raw)
            ser.flush()
        self.tx_bytes += len(raw)
        self.tx_chunks += 1
        self.window_tx += len(raw)
        return self._record("TX", raw)

    def set_lines(self, dtr: bool | None = None, rts: bool | None = None) -> dict[str, bool]:
        ser = self._ser
        if ser is None or not ser.is_open:
            raise RuntimeError(f"串口 {self.port} 未打开")
        if dtr is not None:
            ser.dtr = bool(dtr)
            self.dtr = bool(dtr)
        if rts is not None:
            ser.rts = bool(rts)
            self.rts = bool(rts)
        return {"dtr": self.dtr, "rts": self.rts}

    def clear(self) -> None:
        with self._hist_lock:
            self.history.clear()
        self.rx_bytes = 0
        self.tx_bytes = 0
        self.rx_chunks = 0
        self.tx_chunks = 0

    def get_history(self, limit: int = 2000) -> list[dict[str, Any]]:
        with self._hist_lock:
            items = list(self.history)
        return items[-limit:] if limit and len(items) > limit else items

    def snapshot(self) -> dict[str, Any]:
        now = time.monotonic()
        dt = now - self.window_ts
        if dt >= 0.3:
            self.rx_bps = round(self.window_rx / dt, 1)
            self.tx_bps = round(self.window_tx / dt, 1)
            self.window_rx = 0
            self.window_tx = 0
            self.window_ts = now
        return {
            "port": self.port,
            "open": bool(self._ser and self._ser.is_open),
            "config": dict(self.config),
            "rx_bytes": self.rx_bytes,
            "tx_bytes": self.tx_bytes,
            "rx_chunks": self.rx_chunks,
            "tx_chunks": self.tx_chunks,
            "rx_bps": self.rx_bps,
            "tx_bps": self.tx_bps,
            "dtr": self.dtr,
            "rts": self.rts,
            "last_error": self.last_error,
        }


class SerialService:
    """Manages multiple open serial ports and periodic send loops."""

    def __init__(self, emit_cb: Callable[[dict[str, Any]], None]) -> None:
        self._emit_cb = emit_cb
        self._lock = threading.RLock()
        self._channels: dict[str, _SerialChannel] = {}
        self._periodic: dict[str, tuple[threading.Event, threading.Thread, dict[str, Any]]] = {}

    def _on_chunk(self, chunk: dict[str, Any]) -> None:
        self._emit_cb({"type": "serial_data", "chunk": chunk})

    def _on_error(self, port: str, message: str) -> None:
        self._emit_cb({"type": "serial_error", "port": port, "message": message})

    def open_port(
        self,
        port: str,
        baudrate: int = 115200,
        bytesize: int = 8,
        parity: str = "N",
        stopbits: str = "1",
        rtscts: bool = False,
        xonxoff: bool = False,
        iface_mode: str = "ttl",
    ) -> dict[str, Any]:
        self.close_port(port)
        ch = _SerialChannel(
            port=port,
            baudrate=baudrate,
            bytesize=bytesize,
            parity=parity,
            stopbits=stopbits,
            rtscts=rtscts,
            xonxoff=xonxoff,
            iface_mode=iface_mode,
            on_chunk=self._on_chunk,
            on_error=self._on_error,
        )
        ch.start()
        with self._lock:
            self._channels[port] = ch
        snap = ch.snapshot()
        self._emit_cb({"type": "serial_state", **snap})
        return snap

    def close_port(self, port: str) -> dict[str, Any]:
        self.stop_periodic(port)
        with self._lock:
            ch = self._channels.pop(port, None)
        if ch:
            ch.stop()
        self._emit_cb({"type": "serial_state", "port": port, "open": False})
        return {"port": port, "open": False}

    def close_all(self) -> None:
        with self._lock:
            ports = list(self._periodic.keys())
        for p in ports:
            self.stop_periodic(p)
        with self._lock:
            chans = list(self._channels.values())
            self._channels.clear()
        for ch in chans:
            ch.stop()

    def list_states(self) -> dict[str, dict[str, Any]]:
        with self._lock:
            items = list(self._channels.items())
        return {port: ch.snapshot() for port, ch in items}

    def is_open(self, port: str) -> bool:
        with self._lock:
            return port in self._channels

    def get_history(self, port: str, limit: int = 2000) -> list[dict[str, Any]]:
        with self._lock:
            ch = self._channels.get(port)
        return ch.get_history(limit) if ch else []

    def clear_port(self, port: str) -> None:
        with self._lock:
            ch = self._channels.get(port)
        if ch:
            ch.clear()

    def set_lines(self, port: str, dtr: bool | None = None, rts: bool | None = None) -> dict[str, bool]:
        with self._lock:
            ch = self._channels.get(port)
        if ch is None:
            raise RuntimeError(f"串口 {port} 未打开")
        return ch.set_lines(dtr=dtr, rts=rts)

    def send(
        self,
        port: str,
        data: str,
        mode: str = "hex",
        ending: str = "none",
        checksum: str = "none",
    ) -> dict[str, Any]:
        with self._lock:
            ch = self._channels.get(port)
        if ch is None:
            raise RuntimeError(f"请先打开串口 {port}")
        raw = encode_serial_payload(data, mode=mode, ending=ending, checksum=checksum)
        return ch.send_bytes(raw)

    def start_periodic(
        self,
        port: str,
        data: str,
        mode: str,
        ending: str,
        checksum: str,
        period_ms: int,
    ) -> dict[str, Any]:
        if period_ms < 20:
            raise ValueError("串口周期发送间隔最小 20 ms")
        with self._lock:
            ch = self._channels.get(port)
        if ch is None:
            raise RuntimeError(f"请先打开串口 {port}")
        raw = encode_serial_payload(data, mode=mode, ending=ending, checksum=checksum)
        if not raw:
            raise ValueError("发送内容不能为空")
        self.stop_periodic(port)
        stop_ev = threading.Event()
        meta = {"port": port, "period_ms": period_ms, "sent": 0, "running": True, "error": ""}

        def _worker() -> None:
            interval = period_ms / 1000.0
            while not stop_ev.is_set():
                try:
                    ch.send_bytes(raw)
                    meta["sent"] += 1
                except Exception as exc:  # noqa: BLE001
                    meta["error"] = str(exc)
                    break
                stop_ev.wait(interval)
            meta["running"] = False
            with self._lock:
                self._periodic.pop(port, None)
            self._emit_cb({"type": "serial_periodic", **meta})

        th = threading.Thread(target=_worker, name=f"ser-tx-{port}", daemon=True)
        with self._lock:
            self._periodic[port] = (stop_ev, th, meta)
        th.start()
        self._emit_cb({"type": "serial_periodic", **meta})
        return dict(meta)

    def stop_periodic(self, port: str) -> None:
        with self._lock:
            entry = self._periodic.pop(port, None)
        if entry:
            ev, th, _meta = entry
            ev.set()
            if th.is_alive():
                th.join(timeout=1.0)

    def list_periodic(self) -> list[dict[str, Any]]:
        with self._lock:
            return [dict(meta) for (_ev, _th, meta) in self._periodic.values()]
