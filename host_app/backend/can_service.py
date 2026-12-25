"""Native Linux SocketCAN (CAN 2.0 & CAN-FD/BRS) service.

Uses AF_CAN / CAN_RAW directly with CAN_RAW_FD_FRAMES and recvmsg MSG_DONTROUTE
detection so TX echoes are cleanly separated from real bus RX frames.
"""

from __future__ import annotations

import collections
import errno
import os
import select
import shutil
import socket
import struct
import subprocess
import threading
import time
from typing import Any, Callable

# Linux SocketCAN constants (<linux/can.h>, <linux/can/raw.h>, <linux/can/error.h>)
CAN_FRAME_FMT = "=IB3x8s"
CANFD_FRAME_FMT = "=IBB2x64s"
CAN_MTU = struct.calcsize(CAN_FRAME_FMT)       # 16
CANFD_MTU = struct.calcsize(CANFD_FRAME_FMT)   # 72

CAN_RAW_FD_FRAMES = getattr(socket, "CAN_RAW_FD_FRAMES", 5)
CAN_RAW_ERR_FILTER = getattr(socket, "CAN_RAW_ERR_FILTER", 2)
CAN_RAW_RECV_OWN_MSGS = getattr(socket, "CAN_RAW_RECV_OWN_MSGS", 4)
MSG_DONTROUTE = getattr(socket, "MSG_DONTROUTE", 0x04)

CAN_EFF_FLAG = 0x80000000
CAN_RTR_FLAG = 0x40000000
CAN_ERR_FLAG = 0x20000000
CAN_SFF_MASK = 0x000007FF
CAN_EFF_MASK = 0x1FFFFFFF
CAN_ERR_MASK = 0x1FFFFFFF

CANFD_BRS = 0x01
CANFD_ESI = 0x02

# Error frame classes
CAN_ERR_TX_TIMEOUT = 0x00000001
CAN_ERR_LOSTARB = 0x00000002
CAN_ERR_CRTL = 0x00000004
CAN_ERR_PROT = 0x00000008
CAN_ERR_TRX = 0x00000010
CAN_ERR_ACK = 0x00000020
CAN_ERR_BUSOFF = 0x00000040
CAN_ERR_BUSERROR = 0x00000080
CAN_ERR_RESTARTED = 0x00000100

VALID_FD_LENS = (0, 1, 2, 3, 4, 5, 6, 7, 8, 12, 16, 20, 24, 32, 48, 64)
LEN_TO_DLC = {
    0: 0, 1: 1, 2: 2, 3: 3, 4: 4, 5: 5, 6: 6, 7: 7, 8: 8,
    12: 9, 16: 10, 20: 11, 24: 12, 32: 13, 48: 14, 64: 15,
}


def pad_fd_length(length: int) -> int:
    """Pad payload length upward to the next legal CAN-FD frame length."""
    for valid in VALID_FD_LENS:
        if length <= valid:
            return valid
    raise ValueError(f"CAN-FD 数据长度超限: {length} > 64 字节")


def parse_hex_bytes(hex_str: str) -> bytes:
    """Parse flexible hex input (spaces, commas, 0x prefixes, underscores allowed)."""
    cleaned = (
        hex_str.replace(",", " ")
        .replace(";", " ")
        .replace("_", "")
        .replace("0x", "")
        .replace("0X", "")
    )
    tokens = cleaned.split()
    if not tokens:
        return b""
    # If user typed a continuous hex string like "AABBCC", handle it cleanly
    if len(tokens) == 1 and len(tokens[0]) > 2:
        raw = tokens[0]
        if len(raw) % 2 != 0:
            raise ValueError(f"十六进制字符串长度必须为偶数: '{raw}'")
        return bytes.fromhex(raw)
    out = bytearray()
    for tok in tokens:
        if len(tok) > 2:
            if len(tok) % 2 != 0:
                raise ValueError(f"十六进制字节长度错误: '{tok}'")
            out.extend(bytes.fromhex(tok))
        else:
            val = int(tok, 16)
            if not 0 <= val <= 0xFF:
                raise ValueError(f"字节超出 00-FF: '{tok}'")
            out.append(val)
    return bytes(out)


def parse_can_id(id_str: str | int, is_ext: bool = False) -> tuple[int, bool]:
    """Parse CAN ID from hex string (with or without 0x) or int."""
    if isinstance(id_str, int):
        val = id_str
    else:
        s = str(id_str).strip()
        if not s:
            raise ValueError("CAN ID 不能为空")
        val = int(s, 16)
    if val < 0:
        raise ValueError("CAN ID 不能为负数")
    if val > CAN_SFF_MASK:
        is_ext = True
    if is_ext:
        if val > CAN_EFF_MASK:
            raise ValueError(f"扩展帧 ID 超限 (0x00000000..0x1FFFFFFF): 0x{val:X}")
    else:
        if val > CAN_SFF_MASK:
            raise ValueError(f"标准帧 ID 超限 (0x000..0x7FF): 0x{val:X}")
    return val, is_ext


def decode_error_frame(err_mask: int, data: bytes) -> str:
    """Decode SocketCAN error frame bitmask into concise Chinese description."""
    parts: list[str] = []
    if err_mask & CAN_ERR_TX_TIMEOUT:
        parts.append("TX超时")
    if err_mask & CAN_ERR_LOSTARB:
        bit = data[0] if data else 0
        parts.append(f"仲裁丢失(bit {bit})")
    if err_mask & CAN_ERR_CRTL and len(data) >= 2:
        c = data[1]
        if c & 0x01:
            parts.append("RX溢出")
        if c & 0x02:
            parts.append("TX溢出")
        if c & 0x04:
            parts.append("RX警告")
        if c & 0x08:
            parts.append("TX警告")
        if c & 0x10:
            parts.append("RX被动错误")
        if c & 0x20:
            parts.append("TX被动错误")
        if c & 0x40:
            parts.append("错误恢复")
    if err_mask & CAN_ERR_PROT and len(data) >= 4:
        p = data[2]
        pm = {
            0x01: "位错误",
            0x02: "格式错误",
            0x04: "填充错误",
            0x08: "显性位错误",
            0x10: "隐性位错误",
            0x20: "过载",
            0x40: "主动错误",
            0x80: "TX时出错",
        }
        for bit, label in pm.items():
            if p & bit:
                parts.append(label)
    if err_mask & CAN_ERR_ACK:
        parts.append("无ACK应答")
    if err_mask & CAN_ERR_BUSOFF:
        parts.append("BUS-OFF")
    if err_mask & CAN_ERR_BUSERROR:
        parts.append("总线错误")
    if err_mask & CAN_ERR_RESTARTED:
        parts.append("控制器已重启")
    if len(data) >= 8 and (err_mask & (CAN_ERR_CRTL | CAN_ERR_BUSOFF | CAN_ERR_BUSERROR)):
        tec, rec = data[6], data[7]
        if tec or rec:
            parts.append(f"TEC={tec} REC={rec}")
    return " / ".join(parts) if parts else f"ERR 0x{err_mask:08X}"


def pack_can_frame(
    can_id: int,
    data: bytes,
    is_ext: bool = False,
    is_rtr: bool = False,
    is_fd: bool = False,
    brs: bool = False,
    esi: bool = False,
    pad_fd: bool = True,
) -> tuple[bytes, bytes]:
    """Pack a CAN 2.0 or CAN-FD frame into SocketCAN struct bytes.

    Returns (raw_socketcan_bytes, actual_payload_bytes).
    """
    raw_id = can_id & (CAN_EFF_MASK if is_ext else CAN_SFF_MASK)
    if is_ext:
        raw_id |= CAN_EFF_FLAG

    if is_fd:
        if is_rtr:
            raise ValueError("CAN-FD 帧不支持 RTR 远程帧标志")
        if len(data) > 64:
            raise ValueError(f"CAN-FD 数据长度超过 64 字节: {len(data)}")
        if len(data) not in VALID_FD_LENS:
            if not pad_fd:
                raise ValueError(f"非法 CAN-FD 数据长度: {len(data)}，合法值: {VALID_FD_LENS}")
            data = data.ljust(pad_fd_length(len(data)), b"\x00")
        flags = (CANFD_BRS if brs else 0) | (CANFD_ESI if esi else 0)
        pkt = struct.pack(CANFD_FRAME_FMT, raw_id, len(data), flags, data.ljust(64, b"\x00"))
        return pkt, data

    if len(data) > 8:
        raise ValueError(f"经典 CAN 2.0 帧数据长度不能超过 8 字节: {len(data)}")
    if is_rtr:
        raw_id |= CAN_RTR_FLAG
    pkt = struct.pack(CAN_FRAME_FMT, raw_id, len(data), data.ljust(8, b"\x00"))
    return pkt, data


def unpack_can_frame(raw: bytes) -> dict[str, Any] | None:
    """Decode raw SocketCAN bytes (16B or 72B) into a structured dict."""
    if len(raw) == CANFD_MTU:
        raw_id, length, flags, data = struct.unpack(CANFD_FRAME_FMT, raw)
        is_fd = True
        brs = bool(flags & CANFD_BRS)
        esi = bool(flags & CANFD_ESI)
        is_rtr = False
    elif len(raw) == CAN_MTU:
        raw_id, length, data = struct.unpack(CAN_FRAME_FMT, raw)
        is_fd = False
        brs = False
        esi = False
        is_rtr = bool(raw_id & CAN_RTR_FLAG)
    else:
        return None

    is_err = bool(raw_id & CAN_ERR_FLAG)
    is_ext = bool(raw_id & CAN_EFF_FLAG)
    if is_err:
        can_id = raw_id & CAN_ERR_MASK
        payload = data[: min(length, len(data))]
        return {
            "can_id": can_id,
            "id_hex": f"0x{can_id:08X}",
            "is_err": True,
            "is_ext": False,
            "is_rtr": False,
            "is_fd": False,
            "brs": False,
            "esi": False,
            "len": len(payload),
            "dlc": len(payload),
            "data_hex": payload.hex(" ").upper(),
            "data_bytes": payload,
            "error_text": decode_error_frame(can_id, payload),
        }

    can_id = raw_id & (CAN_EFF_MASK if is_ext else CAN_SFF_MASK)
    safe_len = min(length, 64 if is_fd else 8)
    payload = b"" if is_rtr else data[:safe_len]
    return {
        "can_id": can_id,
        "id_hex": f"{can_id:08X}" if is_ext else f"{can_id:03X}",
        "is_err": False,
        "is_ext": is_ext,
        "is_rtr": is_rtr,
        "is_fd": is_fd,
        "brs": brs,
        "esi": esi,
        "len": safe_len,
        "dlc": LEN_TO_DLC.get(safe_len, safe_len),
        "data_hex": payload.hex(" ").upper(),
        "data_bytes": payload,
        "error_text": "",
    }


def _open_raw_socket(iface: str, recv_own_msgs: bool = True) -> socket.socket:
    sock = socket.socket(socket.AF_CAN, socket.SOCK_RAW, socket.CAN_RAW)
    sock.setsockopt(socket.SOL_CAN_RAW, CAN_RAW_FD_FRAMES, 1)
    sock.setsockopt(socket.SOL_CAN_RAW, CAN_RAW_ERR_FILTER, CAN_ERR_MASK)
    sock.setsockopt(socket.SOL_CAN_RAW, CAN_RAW_RECV_OWN_MSGS, 1 if recv_own_msgs else 0)
    sock.bind((iface,))
    return sock


def frame_to_public(frame: dict[str, Any]) -> dict[str, Any]:
    """Strip raw bytes object so frame dict is JSON-serializable."""
    data_bytes = frame.get("data_bytes", b"")
    ascii_str = "".join(chr(b) if 32 <= b < 127 else "." for b in data_bytes)
    return {
        "seq": frame["seq"],
        "ts": frame["ts"],
        "iface": frame["iface"],
        "dir": frame["dir"],
        "can_id": frame["can_id"],
        "id_hex": frame["id_hex"],
        "is_err": frame["is_err"],
        "is_ext": frame["is_ext"],
        "is_rtr": frame["is_rtr"],
        "is_fd": frame["is_fd"],
        "brs": frame["brs"],
        "esi": frame["esi"],
        "len": frame["len"],
        "dlc": frame["dlc"],
        "data_hex": frame["data_hex"],
        "ascii": ascii_str,
        "error_text": frame["error_text"],
    }


class _CanChannel:
    """Active SocketCAN reader/writer thread for a single interface."""

    def __init__(
        self,
        iface: str,
        on_frame: Callable[[dict[str, Any]], None],
        on_status: Callable[[str, str], None],
        max_buffer: int = 20000,
    ) -> None:
        self.iface = iface
        self._on_frame = on_frame
        self._on_status = on_status
        self._sock: socket.socket | None = None
        self._wake_r, self._wake_w = os.pipe()
        self._stop = threading.Event()
        self._tx_lock = threading.Lock()
        self._seq = 0
        self.rx_count = 0
        self.tx_count = 0
        self.err_count = 0
        self.bytes_count = 0
        self.window_frames = 0
        self.window_bytes = 0
        self.window_ts = time.monotonic()
        self.last_fps = 0.0
        self.last_bps = 0.0
        self.last_error = ""
        self.history: collections.deque[dict[str, Any]] = collections.deque(maxlen=max_buffer)
        self._hist_lock = threading.Lock()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        self._sock = _open_raw_socket(self.iface, recv_own_msgs=True)
        self._thread = threading.Thread(target=self._loop, name=f"can-rx-{self.iface}", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        try:
            os.write(self._wake_w, b"\x01")
        except OSError:
            pass
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=1.5)
        if self._sock:
            try:
                self._sock.close()
            except OSError:
                pass
            self._sock = None
        for fd in (self._wake_r, self._wake_w):
            try:
                os.close(fd)
            except OSError:
                pass

    def _loop(self) -> None:
        sock = self._sock
        if sock is None:
            return
        while not self._stop.is_set():
            try:
                readable, _, _ = select.select([sock, self._wake_r], [], [], 0.25)
            except (OSError, ValueError):
                break
            if self._wake_r in readable:
                try:
                    os.read(self._wake_r, 64)
                except OSError:
                    pass
                if self._stop.is_set():
                    break
            if sock not in readable:
                continue
            try:
                raw, _anc, msg_flags, _addr = sock.recvmsg(CANFD_MTU)
            except OSError as exc:
                if self._stop.is_set():
                    break
                if exc.errno in (errno.ENETDOWN, errno.ENODEV):
                    self.last_error = f"接口 {self.iface} 已断开或 DOWN"
                    self._on_status(self.iface, self.last_error)
                    time.sleep(0.2)
                    continue
                continue

            decoded = unpack_can_frame(raw)
            if decoded is None:
                continue

            now = time.time()
            if decoded["is_err"]:
                direction = "ERR"
                self.err_count += 1
            elif msg_flags & MSG_DONTROUTE:
                # recv_own_msgs echoes frames we sent on this socket with MSG_DONTROUTE
                direction = "TX"
                self.tx_count += 1
            else:
                direction = "RX"
                self.rx_count += 1

            self._seq += 1
            self.bytes_count += decoded["len"]
            self.window_frames += 1
            # Approximate wire bits: header (~47 std / ~67 ext / ~62 FD) + payload*8
            wire_bits = (62 if decoded["is_fd"] else 47) + decoded["len"] * 8 + (20 if decoded["is_ext"] else 0)
            self.window_bytes += wire_bits // 8

            decoded["seq"] = self._seq
            decoded["ts"] = now
            decoded["iface"] = self.iface
            decoded["dir"] = direction

            pub = frame_to_public(decoded)
            with self._hist_lock:
                self.history.append(pub)
            self._on_frame(pub)

    def send(
        self,
        can_id: int,
        data: bytes,
        is_ext: bool = False,
        is_rtr: bool = False,
        is_fd: bool = False,
        brs: bool = False,
        esi: bool = False,
        pad_fd: bool = True,
    ) -> dict[str, Any]:
        sock = self._sock
        if sock is None:
            raise RuntimeError(f"CAN 接口 {self.iface} 未打开")
        pkt, actual_data = pack_can_frame(
            can_id=can_id,
            data=data,
            is_ext=is_ext,
            is_rtr=is_rtr,
            is_fd=is_fd,
            brs=brs,
            esi=esi,
            pad_fd=pad_fd,
        )
        with self._tx_lock:
            sock.send(pkt)
        return {
            "iface": self.iface,
            "can_id": can_id,
            "id_hex": f"{can_id:08X}" if is_ext else f"{can_id:03X}",
            "len": len(actual_data),
            "data_hex": actual_data.hex(" ").upper(),
            "is_fd": is_fd,
            "brs": brs,
        }

    def snapshot_stats(self) -> dict[str, Any]:
        now = time.monotonic()
        dt = now - self.window_ts
        if dt >= 0.3:
            self.last_fps = round(self.window_frames / dt, 1)
            self.last_bps = round(self.window_bytes / dt, 1)
            self.window_frames = 0
            self.window_bytes = 0
            self.window_ts = now
        return {
            "iface": self.iface,
            "rx_count": self.rx_count,
            "tx_count": self.tx_count,
            "err_count": self.err_count,
            "bytes_count": self.bytes_count,
            "fps": self.last_fps,
            "bytes_per_sec": self.last_bps,
            "buffer_len": len(self.history),
            "last_error": self.last_error,
        }

    def clear(self) -> None:
        with self._hist_lock:
            self.history.clear()
        self.rx_count = 0
        self.tx_count = 0
        self.err_count = 0
        self.bytes_count = 0

    def get_history(self, limit: int = 5000) -> list[dict[str, Any]]:
        with self._hist_lock:
            items = list(self.history)
        return items[-limit:] if limit and len(items) > limit else items


class CanService:
    """Manages multiple open SocketCAN channels and periodic transmit tasks."""

    def __init__(self, emit_cb: Callable[[dict[str, Any]], None]) -> None:
        self._emit_cb = emit_cb
        self._lock = threading.RLock()
        self._channels: dict[str, _CanChannel] = {}
        self._periodic: dict[str, tuple[threading.Event, threading.Thread, dict[str, Any]]] = {}

    def _on_frame(self, pub: dict[str, Any]) -> None:
        self._emit_cb({"type": "can_frame", "frame": pub})

    def _on_status(self, iface: str, msg: str) -> None:
        self._emit_cb({"type": "can_status", "iface": iface, "message": msg})

    def open_channel(self, iface: str) -> dict[str, Any]:
        with self._lock:
            if iface in self._channels:
                return {"iface": iface, "open": True, "already_open": True}
            ch = _CanChannel(iface, self._on_frame, self._on_status)
            ch.start()
            self._channels[iface] = ch
            self._emit_cb({"type": "can_state", "iface": iface, "open": True})
            return {"iface": iface, "open": True}

    def close_channel(self, iface: str) -> dict[str, Any]:
        self.stop_periodic_for_iface(iface)
        with self._lock:
            ch = self._channels.pop(iface, None)
        if ch:
            ch.stop()
            self._emit_cb({"type": "can_state", "iface": iface, "open": False})
        return {"iface": iface, "open": False}

    def close_all(self) -> None:
        self.stop_all_periodic()
        with self._lock:
            chans = list(self._channels.values())
            self._channels.clear()
        for ch in chans:
            ch.stop()

    def list_open(self) -> list[str]:
        with self._lock:
            return sorted(self._channels.keys())

    def get_stats(self) -> dict[str, dict[str, Any]]:
        with self._lock:
            items = list(self._channels.items())
        return {iface: ch.snapshot_stats() for iface, ch in items}

    def clear_channel(self, iface: str | None = None) -> None:
        with self._lock:
            targets = [self._channels[iface]] if iface and iface in self._channels else list(self._channels.values())
        for ch in targets:
            ch.clear()

    def get_history(self, iface: str | None = None, limit: int = 5000) -> list[dict[str, Any]]:
        with self._lock:
            if iface:
                ch = self._channels.get(iface)
                return ch.get_history(limit) if ch else []
            merged: list[dict[str, Any]] = []
            for ch in self._channels.values():
                merged.extend(ch.get_history(limit))
        merged.sort(key=lambda x: x["ts"])
        return merged[-limit:] if limit and len(merged) > limit else merged

    def send_frame(
        self,
        iface: str,
        can_id_raw: str | int,
        data_hex: str,
        is_ext: bool = False,
        is_rtr: bool = False,
        is_fd: bool = False,
        brs: bool = False,
        esi: bool = False,
        pad_fd: bool = True,
    ) -> dict[str, Any]:
        with self._lock:
            ch = self._channels.get(iface)
        if ch is None:
            raise RuntimeError(f"请先打开 CAN 通道 {iface}")
        can_id, is_ext = parse_can_id(can_id_raw, is_ext=is_ext)
        payload = b"" if is_rtr else parse_hex_bytes(data_hex)
        return ch.send(can_id, payload, is_ext=is_ext, is_rtr=is_rtr, is_fd=is_fd, brs=brs, esi=esi, pad_fd=pad_fd)

    def start_periodic(
        self,
        task_id: str,
        iface: str,
        can_id_raw: str | int,
        data_hex: str,
        period_ms: int,
        count: int = 0,
        is_ext: bool = False,
        is_rtr: bool = False,
        is_fd: bool = False,
        brs: bool = False,
        esi: bool = False,
    ) -> dict[str, Any]:
        if period_ms < 5:
            raise ValueError("周期最小为 5 ms")
        with self._lock:
            ch = self._channels.get(iface)
        if ch is None:
            raise RuntimeError(f"请先打开 CAN 通道 {iface}")
        can_id, is_ext = parse_can_id(can_id_raw, is_ext=is_ext)
        payload = b"" if is_rtr else parse_hex_bytes(data_hex)
        # Validate pack upfront before starting thread
        pack_can_frame(can_id, payload, is_ext=is_ext, is_rtr=is_rtr, is_fd=is_fd, brs=brs, esi=esi, pad_fd=True)

        self.stop_periodic(task_id)
        stop_ev = threading.Event()
        meta = {
            "task_id": task_id,
            "iface": iface,
            "period_ms": period_ms,
            "count": count,
            "sent": 0,
            "running": True,
            "error": "",
        }

        def _worker() -> None:
            interval = period_ms / 1000.0
            next_t = time.monotonic()
            while not stop_ev.is_set():
                try:
                    ch.send(can_id, payload, is_ext=is_ext, is_rtr=is_rtr, is_fd=is_fd, brs=brs, esi=esi, pad_fd=True)
                    meta["sent"] += 1
                except OSError as exc:
                    meta["error"] = f"{exc.strerror or exc}"
                    self._emit_cb({"type": "can_periodic", **meta})
                    break
                except Exception as exc:  # noqa: BLE001
                    meta["error"] = str(exc)
                    self._emit_cb({"type": "can_periodic", **meta})
                    break
                if count > 0 and meta["sent"] >= count:
                    break
                next_t += interval
                delay = next_t - time.monotonic()
                if delay < 0:
                    next_t = time.monotonic()
                    delay = 0.0
                stop_ev.wait(delay)
            meta["running"] = False
            with self._lock:
                self._periodic.pop(task_id, None)
            self._emit_cb({"type": "can_periodic", **meta})

        th = threading.Thread(target=_worker, name=f"can-tx-{task_id}", daemon=True)
        with self._lock:
            self._periodic[task_id] = (stop_ev, th, meta)
        th.start()
        self._emit_cb({"type": "can_periodic", **meta})
        return dict(meta)

    def stop_periodic(self, task_id: str) -> None:
        with self._lock:
            entry = self._periodic.pop(task_id, None)
        if entry:
            ev, th, _meta = entry
            ev.set()
            if th.is_alive():
                th.join(timeout=1.0)

    def stop_periodic_for_iface(self, iface: str) -> None:
        with self._lock:
            ids = [tid for tid, (_ev, _th, meta) in self._periodic.items() if meta["iface"] == iface]
        for tid in ids:
            self.stop_periodic(tid)

    def stop_all_periodic(self) -> None:
        with self._lock:
            ids = list(self._periodic.keys())
        for tid in ids:
            self.stop_periodic(tid)

    def list_periodic(self) -> list[dict[str, Any]]:
        with self._lock:
            return [dict(meta) for (_ev, _th, meta) in self._periodic.values()]


def build_ip_link_commands(
    iface: str,
    action: str,
    bitrate: int = 500000,
    sample_point: float | None = 0.800,
    fd: bool = True,
    dbitrate: int = 2000000,
    dsample_point: float | None = 0.750,
    loopback: bool = False,
    listen_only: bool = False,
    one_shot: bool = False,
    restart_ms: int = 100,
) -> list[list[str]]:
    """Construct exact iproute2 command sequence for SocketCAN configuration."""
    if not iface or not all(c.isalnum() or c in "-_" for c in iface):
        raise ValueError(f"非法网卡名: {iface}")

    if action == "down":
        return [["ip", "link", "set", iface, "down"]]
    if action == "up":
        return [["ip", "link", "set", iface, "up"]]
    if action == "restart":
        return [
            ["ip", "link", "set", iface, "down"],
            ["ip", "link", "set", iface, "up"],
        ]
    if action != "configure":
        raise ValueError(f"未知操作: {action}")

    cmd = ["ip", "link", "set", iface, "type", "can", "bitrate", str(int(bitrate))]
    if sample_point is not None and 0.5 <= sample_point <= 0.95:
        cmd.extend(["sample-point", f"{sample_point:.3f}"])
    if fd:
        cmd.extend(["dbitrate", str(int(dbitrate))])
        if dsample_point is not None and 0.5 <= dsample_point <= 0.95:
            cmd.extend(["dsample-point", f"{dsample_point:.3f}"])
        cmd.extend(["fd", "on"])
    else:
        cmd.extend(["fd", "off"])
    cmd.extend(["loopback", "on" if loopback else "off"])
    cmd.extend(["listen-only", "on" if listen_only else "off"])
    cmd.extend(["one-shot", "on" if one_shot else "off"])
    cmd.extend(["restart-ms", str(max(0, int(restart_ms)))])

    return [
        ["ip", "link", "set", iface, "down"],
        cmd,
        ["ip", "link", "set", iface, "up"],
    ]


def apply_ip_link(commands: list[list[str]]) -> dict[str, Any]:
    """Run iproute2 commands as root, via sudo -n, or via pkexec on desktop."""
    shell_preview = " && ".join(
        "sudo " + " ".join(c) for c in commands
    )
    if os.geteuid() == 0:
        runner: list[str] = []
        mode = "root"
    elif shutil.which("sudo") and subprocess.run(
        ["sudo", "-n", "true"], capture_output=True, check=False
    ).returncode == 0:
        runner = ["sudo", "-n"]
        mode = "sudo-n"
    elif shutil.which("pkexec") and os.environ.get("DISPLAY"):
        # Run all commands in a single pkexec prompt so user only enters password once
        joined = " && ".join(" ".join(c) for c in commands)
        res = subprocess.run(
            ["pkexec", "sh", "-c", joined],
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
        return {
            "ok": res.returncode == 0,
            "mode": "pkexec",
            "command_preview": shell_preview,
            "stdout": res.stdout.strip(),
            "stderr": res.stderr.strip(),
            "returncode": res.returncode,
        }
    else:
        return {
            "ok": False,
            "mode": "manual",
            "command_preview": shell_preview,
            "stdout": "",
            "stderr": "当前非 root 且无免密 sudo / 桌面 pkexec，请在终端手动执行下方命令。",
            "returncode": -1,
        }

    for cmd in commands:
        res = subprocess.run(
            [*runner, *cmd],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        if res.returncode != 0:
            return {
                "ok": False,
                "mode": mode,
                "command_preview": shell_preview,
                "stdout": res.stdout.strip(),
                "stderr": res.stderr.strip() or f"命令失败: {' '.join(cmd)}",
                "returncode": res.returncode,
            }
    return {
        "ok": True,
        "mode": mode,
        "command_preview": shell_preview,
        "stdout": "",
        "stderr": "",
        "returncode": 0,
    }


def calculate_can_timing(
    clock_hz: int = 160_000_000,
    bitrate: int = 500_000,
    target_sp: float = 0.80,
    is_data: bool = False,
) -> list[dict[str, Any]]:
    """Compute valid gs_usb (CANable v3.0 STM32G431 160 MHz) bit timing candidates."""
    if is_data:
        brp_max, tseg1_max, tseg2_max, sjw_max = 32, 32, 16, 16
    else:
        brp_max, tseg1_max, tseg2_max, sjw_max = 512, 256, 128, 128

    candidates: list[dict[str, Any]] = []
    for brp in range(1, brp_max + 1):
        tq_freq = clock_hz / brp
        total_tq_f = tq_freq / bitrate
        total_tq = round(total_tq_f)
        if total_tq < 4 or total_tq > (1 + tseg1_max + tseg2_max):
            continue
        actual_br = clock_hz / (brp * total_tq)
        err_pct = (actual_br - bitrate) / bitrate * 100.0
        if abs(err_pct) > 1.5:
            continue
        tseg1 = round(total_tq * target_sp) - 1
        tseg1 = max(1, min(tseg1_max, tseg1))
        tseg2 = total_tq - 1 - tseg1
        if tseg2 < 1 or tseg2 > tseg2_max:
            continue
        actual_sp = (1 + tseg1) / total_tq
        sjw = min(sjw_max, max(1, tseg2 // 2))
        score = abs(err_pct) * 100.0 + abs(actual_sp - target_sp) * 50.0 + brp * 0.01
        candidates.append(
            {
                "brp": brp,
                "tq_ns": round(1e9 * brp / clock_hz, 3),
                "total_tq": total_tq,
                "tseg1": tseg1,
                "tseg2": tseg2,
                "sjw": sjw,
                "actual_bitrate": round(actual_br, 1),
                "error_pct": round(err_pct, 4),
                "sample_point": round(actual_sp, 4),
                "_score": score,
            }
        )
    candidates.sort(key=lambda c: c["_score"])
    # Deduplicate by (sample_point, total_tq, brp) and keep top 8
    out: list[dict[str, Any]] = []
    for c in candidates[:8]:
        c.pop("_score", None)
        out.append(c)
    return out
