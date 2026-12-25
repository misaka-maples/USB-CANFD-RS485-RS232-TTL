"""Automated dual-board / loopback verification runner for CAN-FD & UART."""

from __future__ import annotations

import os
import select
import socket
import struct
import threading
import time
import zlib
from typing import Any, Callable

import serial  # type: ignore[import-untyped]

from backend.can_service import (
    CANFD_BRS,
    CANFD_MTU,
    CAN_RAW_FD_FRAMES,
    CAN_RAW_RECV_OWN_MSGS,
    MSG_DONTROUTE,
    VALID_FD_LENS,
    pack_can_frame,
    unpack_can_frame,
)
from backend.discovery import _ip_can_details


def _latency_summary(samples_ms: list[float]) -> dict[str, float]:
    if not samples_ms:
        return {"min_ms": 0.0, "avg_ms": 0.0, "max_ms": 0.0, "p99_ms": 0.0}
    s = sorted(samples_ms)
    idx99 = min(len(s) - 1, int(len(s) * 0.99))
    return {
        "min_ms": round(s[0], 3),
        "avg_ms": round(sum(s) / len(s), 3),
        "max_ms": round(s[-1], 3),
        "p99_ms": round(s[idx99], 3),
    }


def _read_err_counters(iface: str) -> tuple[int, int, str]:
    info = _ip_can_details().get(iface, {})
    idata = info.get("linkinfo", {}).get("info_data", {})
    berr = idata.get("berr_counter") or {}
    return int(berr.get("tx", 0)), int(berr.get("rx", 0)), str(idata.get("state", "UNKNOWN"))


class DualTestRunner:
    """Runs one automated CAN-FD or UART dual-board verification job at a time."""

    def __init__(self, emit_cb: Callable[[dict[str, Any]], None]) -> None:
        self._emit_cb = emit_cb
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.status: dict[str, Any] = {
            "running": False,
            "kind": "",
            "progress": 0,
            "message": "就绪",
            "cases": [],
            "latencies_ms": [],
            "summary": None,
            "error": "",
        }

    def get_status(self) -> dict[str, Any]:
        with self._lock:
            return dict(self.status)

    def stop(self) -> None:
        self._stop.set()
        th = self._thread
        if th and th.is_alive():
            th.join(timeout=2.0)

    def _update(self, **kwargs: Any) -> None:
        with self._lock:
            self.status.update(kwargs)
            snap = dict(self.status)
        self._emit_cb({"type": "dual_test", "state": snap})

    def start_can_test(
        self,
        tx_iface: str,
        rx_iface: str,
        suites: list[str],
        rounds: int = 20,
        delay_ms: int = 2,
        bidirectional: bool = True,
    ) -> dict[str, Any]:
        with self._lock:
            if self.status["running"]:
                raise RuntimeError("已有对测任务正在运行，请先停止")
            self._stop.clear()
            self.status = {
                "running": True,
                "kind": "can",
                "tx_iface": tx_iface,
                "rx_iface": rx_iface,
                "progress": 0,
                "message": f"正在启动 CAN-FD 对测: {tx_iface} ↔ {rx_iface} ...",
                "cases": [],
                "latencies_ms": [],
                "summary": None,
                "error": "",
                "started_at": time.time(),
            }
        self._emit_cb({"type": "dual_test", "state": self.get_status()})

        th = threading.Thread(
            target=self._run_can_test,
            args=(tx_iface, rx_iface, suites, max(1, min(rounds, 2000)), max(0, min(delay_ms, 500)), bidirectional),
            daemon=True,
            name="dual-can-test",
        )
        self._thread = th
        th.start()
        return self.get_status()

    def _open_test_sock(self, iface: str) -> socket.socket:
        sock = socket.socket(socket.AF_CAN, socket.SOCK_RAW, socket.CAN_RAW)
        sock.setsockopt(socket.SOL_CAN_RAW, CAN_RAW_FD_FRAMES, 1)
        sock.setsockopt(socket.SOL_CAN_RAW, CAN_RAW_RECV_OWN_MSGS, 0)
        sock.bind((iface,))
        return sock

    def _run_can_test(
        self,
        iface_a: str,
        iface_b: str,
        suites: list[str],
        rounds: int,
        delay_ms: int,
        bidirectional: bool,
    ) -> None:
        sock_a: socket.socket | None = None
        sock_b: socket.socket | None = None
        cases: list[dict[str, Any]] = []
        all_latencies: list[float] = []
        total_sent = 0
        total_ok = 0
        total_bytes = 0
        total_mismatch = 0
        total_timeout = 0
        t_start = time.monotonic()

        try:
            a_tec0, a_rec0, a_state0 = _read_err_counters(iface_a)
            b_tec0, b_rec0, b_state0 = _read_err_counters(iface_b)
            sock_a = self._open_test_sock(iface_a)
            sock_b = self._open_test_sock(iface_b)

            # Drain stale frames
            for s in (sock_a, sock_b):
                while True:
                    r, _, _ = select.select([s], [], [], 0.01)
                    if not r:
                        break
                    s.recv(CANFD_MTU)

            # Build test plan
            plan: list[dict[str, Any]] = []
            dirs = [(iface_a, sock_a, iface_b, sock_b)]
            if bidirectional and iface_a != iface_b:
                dirs.append((iface_b, sock_b, iface_a, sock_a))

            if "std" in suites:
                plan.append({"name": "CAN 2.0 标准帧 (0–8B)", "ext": False, "fd": False, "brs": False, "lens": list(range(9))})
            if "ext" in suites:
                plan.append({"name": "CAN 2.0 扩展帧 (29-bit)", "ext": True, "fd": False, "brs": False, "lens": [0, 4, 8]})
            if "fd_brs" in suites:
                plan.append({"name": "CAN-FD + BRS (全 DLC 0–64B)", "ext": False, "fd": True, "brs": True, "lens": list(VALID_FD_LENS)})
            if "fd_64_stress" in suites:
                plan.append({"name": "CAN-FD + BRS 64B 压力帧", "ext": False, "fd": True, "brs": True, "lens": [64]})

            if not plan:
                raise ValueError("请至少选择一个测试套件")

            total_frames = sum(len(p["lens"]) * rounds * len(dirs) for p in plan)
            done_frames = 0

            for case_idx, p in enumerate(plan):
                if self._stop.is_set():
                    break
                c_sent = 0
                c_ok = 0
                c_mismatch = 0
                c_timeout = 0
                c_bytes = 0
                c_lats: list[float] = []

                for src_name, src_sock, dst_name, dst_sock in dirs:
                    if self._stop.is_set():
                        break
                    for r_idx in range(rounds):
                        if self._stop.is_set():
                            break
                        for l_idx, plen in enumerate(p["lens"]):
                            if self._stop.is_set():
                                break
                            if p["ext"]:
                                can_id = 0x18DAF100 + ((case_idx * 0x100 + r_idx + l_idx) & 0xFF)
                            else:
                                can_id = 0x100 + ((case_idx * 0x80 + r_idx + l_idx) & 0x2FF)

                            # Unique deterministic payload with sequence & pattern
                            if plen == 0:
                                payload = b""
                            else:
                                seed = (r_idx * 17 + l_idx * 31 + case_idx * 7) & 0xFF
                                payload = bytes(((seed + i * 13) ^ (i & 0xFF)) & 0xFF for i in range(plen))

                            raw_tx, actual = pack_can_frame(
                                can_id=can_id,
                                data=payload,
                                is_ext=p["ext"],
                                is_fd=p["fd"],
                                brs=p["brs"],
                                pad_fd=False,
                            )

                            t0 = time.monotonic()
                            src_sock.send(raw_tx)
                            c_sent += 1
                            total_sent += 1

                            matched = False
                            got_wrong = False
                            deadline = t0 + 0.5
                            while time.monotonic() < deadline and not self._stop.is_set():
                                rem = max(0.01, deadline - time.monotonic())
                                ready, _, _ = select.select([dst_sock], [], [], rem)
                                if not ready:
                                    break
                                raw_rx, _anc, mflags, _addr = dst_sock.recvmsg(CANFD_MTU)
                                if mflags & MSG_DONTROUTE:
                                    # Ignore local echo; require independent hardware wire reception
                                    continue
                                dec = unpack_can_frame(raw_rx)
                                if not dec or dec["is_err"]:
                                    continue
                                if dec["can_id"] == can_id and dec["is_ext"] == p["ext"]:
                                    if (
                                        dec["is_fd"] == p["fd"]
                                        and dec["brs"] == p["brs"]
                                        and dec["data_bytes"] == actual
                                    ):
                                        lat_ms = (time.monotonic() - t0) * 1000.0
                                        c_lats.append(lat_ms)
                                        if len(all_latencies) < 4000:
                                            all_latencies.append(lat_ms)
                                        matched = True
                                        break
                                    else:
                                        got_wrong = True
                                        break

                            if matched:
                                c_ok += 1
                                total_ok += 1
                                c_bytes += plen
                                total_bytes += plen
                            elif got_wrong:
                                c_mismatch += 1
                                total_mismatch += 1
                            else:
                                c_timeout += 1
                                total_timeout += 1

                            done_frames += 1
                            if done_frames % 5 == 0 or done_frames == total_frames:
                                pct = round(done_frames * 100 / max(1, total_frames), 1)
                                self._update(
                                    progress=pct,
                                    message=f"[{p['name']}] {src_name} → {dst_name} ({done_frames}/{total_frames})",
                                    cases=list(cases),
                                )
                            if delay_ms > 0:
                                self._stop.wait(delay_ms / 1000.0)

                cases.append(
                    {
                        "name": p["name"],
                        "sent": c_sent,
                        "ok": c_ok,
                        "mismatch": c_mismatch,
                        "timeout": c_timeout,
                        "bytes": c_bytes,
                        "latency": _latency_summary(c_lats),
                        "passed": c_sent > 0 and c_ok == c_sent and c_mismatch == 0 and c_timeout == 0,
                    }
                )
                self._update(cases=list(cases), latencies_ms=all_latencies[-300:])

            elapsed = max(0.001, time.monotonic() - t_start)
            a_tec1, a_rec1, a_state1 = _read_err_counters(iface_a)
            b_tec1, b_rec1, b_state1 = _read_err_counters(iface_b)
            aborted = self._stop.is_set()
            overall_pass = (not aborted) and total_sent > 0 and total_ok == total_sent and total_mismatch == 0

            self._update(
                running=False,
                progress=100.0 if not aborted else self.status["progress"],
                message="CAN-FD 双板对测已停止" if aborted else ("CAN-FD 双板对测全部通过" if overall_pass else "CAN-FD 双板对测存在失败项"),
                cases=cases,
                latencies_ms=all_latencies[-300:],
                summary={
                    "kind": "can",
                    "passed": overall_pass,
                    "aborted": aborted,
                    "tx_iface": iface_a,
                    "rx_iface": iface_b,
                    "total_sent": total_sent,
                    "total_ok": total_ok,
                    "total_mismatch": total_mismatch,
                    "total_timeout": total_timeout,
                    "total_bytes": total_bytes,
                    "elapsed_s": round(elapsed, 3),
                    "fps": round(total_ok / elapsed, 1),
                    "kbps": round(total_bytes * 8 / elapsed / 1000.0, 1),
                    "latency": _latency_summary(all_latencies),
                    "err_delta": {
                        iface_a: {"tec": a_tec1 - a_tec0, "rec": a_rec1 - a_rec0, "state": a_state1, "state_before": a_state0},
                        iface_b: {"tec": b_tec1 - b_tec0, "rec": b_rec1 - b_rec0, "state": b_state1, "state_before": b_state0},
                    },
                },
            )
        except Exception as exc:  # noqa: BLE001
            self._update(running=False, error=str(exc), message=f"CAN-FD 对测失败: {exc}")
        finally:
            for s in (sock_a, sock_b):
                if s is not None:
                    try:
                        s.close()
                    except OSError:
                        pass

    def start_uart_test(
        self,
        port_a: str,
        port_b: str,
        baudrates: list[int],
        payload_size: int = 128,
        rounds: int = 10,
        bidirectional: bool = True,
    ) -> dict[str, Any]:
        with self._lock:
            if self.status["running"]:
                raise RuntimeError("已有对测任务正在运行，请先停止")
            self._stop.clear()
            self.status = {
                "running": True,
                "kind": "uart",
                "port_a": port_a,
                "port_b": port_b,
                "progress": 0,
                "message": f"正在启动串口对测: {port_a} ↔ {port_b} ...",
                "cases": [],
                "latencies_ms": [],
                "summary": None,
                "error": "",
                "started_at": time.time(),
            }
        self._emit_cb({"type": "dual_test", "state": self.get_status()})

        th = threading.Thread(
            target=self._run_uart_test,
            args=(port_a, port_b, baudrates, max(8, min(payload_size, 2048)), max(1, min(rounds, 200)), bidirectional),
            daemon=True,
            name="dual-uart-test",
        )
        self._thread = th
        th.start()
        return self.get_status()

    def _run_uart_test(
        self,
        port_a: str,
        port_b: str,
        baudrates: list[int],
        payload_size: int,
        rounds: int,
        bidirectional: bool,
    ) -> None:
        cases: list[dict[str, Any]] = []
        all_lats: list[float] = []
        total_sent = 0
        total_ok = 0
        total_bytes = 0
        t_start = time.monotonic()
        is_loopback = port_a == port_b

        try:
            total_steps = len(baudrates) * rounds * (1 if (is_loopback or not bidirectional) else 2)
            done = 0

            for baud in baudrates:
                if self._stop.is_set():
                    break
                c_sent = 0
                c_ok = 0
                c_mismatch = 0
                c_timeout = 0
                c_bytes = 0
                c_lats: list[float] = []

                ser_a = serial.Serial(port_a, baudrate=int(baud), bytesize=8, parity="N", stopbits=1, timeout=0.6)
                ser_b = ser_a if is_loopback else serial.Serial(
                    port_b, baudrate=int(baud), bytesize=8, parity="N", stopbits=1, timeout=0.6
                )
                try:
                    ser_a.reset_input_buffer()
                    ser_a.reset_output_buffer()
                    if not is_loopback:
                        ser_b.reset_input_buffer()
                        ser_b.reset_output_buffer()
                    time.sleep(0.05)

                    dirs = [(port_a, ser_a, port_b, ser_b)]
                    if bidirectional and not is_loopback:
                        dirs.append((port_b, ser_b, port_a, ser_a))

                    for src_name, src, dst_name, dst in dirs:
                        for r_idx in range(rounds):
                            if self._stop.is_set():
                                break
                            body = bytes(((r_idx * 29 + i * 7) ^ (0x55 if i % 2 else 0xAA)) & 0xFF for i in range(payload_size))
                            crc = zlib.crc32(body) & 0xFFFFFFFF
                            pkt = b"\xA5\x5A" + struct.pack("<IH", r_idx, len(body)) + body + struct.pack("<I", crc)

                            t0 = time.monotonic()
                            src.write(pkt)
                            src.flush()
                            c_sent += 1
                            total_sent += 1

                            rx = dst.read(len(pkt))
                            if len(rx) == len(pkt) and rx == pkt:
                                lat_ms = (time.monotonic() - t0) * 1000.0
                                c_lats.append(lat_ms)
                                all_lats.append(lat_ms)
                                c_ok += 1
                                total_ok += 1
                                c_bytes += len(pkt)
                                total_bytes += len(pkt)
                            elif len(rx) == 0:
                                c_timeout += 1
                            else:
                                c_mismatch += 1

                            done += 1
                            self._update(
                                progress=round(done * 100 / max(1, total_steps), 1),
                                message=f"[{baud} bps] {src_name} → {dst_name} ({done}/{total_steps})",
                                cases=list(cases),
                            )
                finally:
                    ser_a.close()
                    if not is_loopback:
                        ser_b.close()

                cases.append(
                    {
                        "name": f"{baud} bps (8N1, {payload_size}B 载荷)",
                        "sent": c_sent,
                        "ok": c_ok,
                        "mismatch": c_mismatch,
                        "timeout": c_timeout,
                        "bytes": c_bytes,
                        "latency": _latency_summary(c_lats),
                        "passed": c_sent > 0 and c_ok == c_sent,
                    }
                )
                self._update(cases=list(cases), latencies_ms=all_lats[-300:])

            elapsed = max(0.001, time.monotonic() - t_start)
            aborted = self._stop.is_set()
            overall_pass = (not aborted) and total_sent > 0 and total_ok == total_sent
            self._update(
                running=False,
                progress=100.0 if not aborted else self.status["progress"],
                message="串口对测已停止" if aborted else ("串口对测全部通过" if overall_pass else "串口对测存在失败项"),
                cases=cases,
                latencies_ms=all_lats[-300:],
                summary={
                    "kind": "uart",
                    "passed": overall_pass,
                    "aborted": aborted,
                    "port_a": port_a,
                    "port_b": port_b,
                    "total_sent": total_sent,
                    "total_ok": total_ok,
                    "total_bytes": total_bytes,
                    "elapsed_s": round(elapsed, 3),
                    "bytes_per_sec": round(total_bytes / elapsed, 1),
                    "latency": _latency_summary(all_lats),
                },
            )
        except Exception as exc:  # noqa: BLE001
            self._update(running=False, error=str(exc), message=f"串口对测失败: {exc}")
