"""FastAPI application and WebSocket event broadcaster for the dual-board host."""

from __future__ import annotations

import asyncio
import contextlib
import csv
import io
import json
import queue
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query, WebSocket, WebSocketDisconnect
from fastapi.responses import PlainTextResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from backend.can_service import (
    CanService,
    apply_ip_link,
    build_ip_link_commands,
    calculate_can_timing,
)
from backend.discovery import collect_diagnostics, discover_topology
from backend.dual_test import DualTestRunner
from backend.serial_service import SerialService
from backend.storage import ConfigStore

BASE_DIR = Path(__file__).resolve().parent.parent
STATIC_DIR = BASE_DIR / "static"


class EventHub:
    """Thread-safe queue bridged to an asyncio task that batches WS broadcasts."""

    def __init__(self) -> None:
        self._q: queue.Queue[dict[str, Any]] = queue.Queue(maxsize=15000)
        self._clients: set[WebSocket] = set()
        self._dropped = 0
        self._task: asyncio.Task[None] | None = None
        self._stats_task: asyncio.Task[None] | None = None

    def emit(self, event: dict[str, Any]) -> None:
        try:
            self._q.put_nowait(event)
        except queue.Full:
            self._dropped += 1

    async def register(self, ws: WebSocket) -> None:
        await ws.accept()
        self._clients.add(ws)

    def unregister(self, ws: WebSocket) -> None:
        self._clients.discard(ws)

    async def broadcast(self, payload: dict[str, Any]) -> None:
        if not self._clients:
            return
        text = json.dumps(payload, ensure_ascii=False)
        stale: list[WebSocket] = []
        for ws in list(self._clients):
            try:
                await ws.send_text(text)
            except Exception:  # noqa: BLE001
                stale.append(ws)
        for ws in stale:
            self._clients.discard(ws)

    async def run_flush_loop(self) -> None:
        while True:
            await asyncio.sleep(0.03)
            if not self._clients:
                # Drain queued high-rate events so memory doesn't accumulate while no UI is open
                while not self._q.empty():
                    try:
                        self._q.get_nowait()
                    except queue.Empty:
                        break
                continue

            can_frames: list[dict[str, Any]] = []
            serial_chunks: list[dict[str, Any]] = []
            others: list[dict[str, Any]] = []
            for _ in range(800):
                try:
                    ev = self._q.get_nowait()
                except queue.Empty:
                    break
                etype = ev.get("type")
                if etype == "can_frame":
                    can_frames.append(ev["frame"])
                elif etype == "serial_data":
                    serial_chunks.append(ev["chunk"])
                else:
                    others.append(ev)

            if can_frames:
                await self.broadcast({"type": "can_frames", "frames": can_frames, "dropped": self._dropped})
            if serial_chunks:
                await self.broadcast({"type": "serial_chunks", "chunks": serial_chunks})
            for ev in others:
                await self.broadcast(ev)


hub = EventHub()
store = ConfigStore()
can_svc = CanService(hub.emit)
serial_svc = SerialService(hub.emit)
dual_runner = DualTestRunner(hub.emit)


async def _stats_loop() -> None:
    while True:
        await asyncio.sleep(1.0)
        if not hub._clients:
            continue
        aliases = store.get_all().get("aliases", {})
        topo = await asyncio.to_thread(discover_topology, aliases)
        await hub.broadcast(
            {
                "type": "telemetry",
                "ts": time.time(),
                "topology": topo,
                "can_open": can_svc.list_open(),
                "can_stats": can_svc.get_stats(),
                "can_periodic": can_svc.list_periodic(),
                "serial_states": serial_svc.list_states(),
                "serial_periodic": serial_svc.list_periodic(),
            }
        )


@contextlib.asynccontextmanager
async def lifespan(_app: FastAPI):
    hub._task = asyncio.create_task(hub.run_flush_loop())
    hub._stats_task = asyncio.create_task(_stats_loop())
    try:
        yield
    finally:
        dual_runner.stop()
        can_svc.close_all()
        serial_svc.close_all()
        for task in (hub._task, hub._stats_task):
            if task:
                task.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await task


app = FastAPI(
    title="CANFD与多路串口双节点协同测试及数据分析软件 V1.0",
    version="1.0.0",
    lifespan=lifespan,
)


# ---------------- Pydantic Request Models ----------------
class AliasReq(BaseModel):
    board_key: str
    alias: str = ""


class UiPrefReq(BaseModel):
    theme: str | None = None


class CanConfigReq(BaseModel):
    iface: str
    action: str = "configure"  # configure | up | down | restart
    bitrate: int = 500000
    sample_point: float | None = 0.800
    fd: bool = True
    dbitrate: int = 2000000
    dsample_point: float | None = 0.750
    loopback: bool = False
    listen_only: bool = False
    one_shot: bool = False
    restart_ms: int = 100
    dry_run: bool = False


class CanOpenReq(BaseModel):
    iface: str


class CanSendReq(BaseModel):
    iface: str
    can_id: str | int
    data: str = ""
    is_ext: bool = False
    is_rtr: bool = False
    is_fd: bool = False
    brs: bool = False
    esi: bool = False
    pad_fd: bool = True


class CanPeriodicReq(CanSendReq):
    task_id: str
    period_ms: int = Field(ge=5, le=3600000)
    count: int = 0


class SlotsReq(BaseModel):
    slots: list[dict[str, Any]]


class SerialOpenReq(BaseModel):
    port: str
    baudrate: int = 115200
    bytesize: int = 8
    parity: str = "N"
    stopbits: str = "1"
    rtscts: bool = False
    xonxoff: bool = False
    iface_mode: str = "ttl"


class SerialCloseReq(BaseModel):
    port: str


class SerialLinesReq(BaseModel):
    port: str
    dtr: bool | None = None
    rts: bool | None = None


class SerialSendReq(BaseModel):
    port: str
    data: str
    mode: str = "hex"
    ending: str = "none"
    checksum: str = "none"


class SerialPeriodicReq(SerialSendReq):
    period_ms: int = Field(ge=20, le=3600000)


class PresetsReq(BaseModel):
    presets: list[dict[str, Any]]


class DualCanTestReq(BaseModel):
    tx_iface: str
    rx_iface: str
    suites: list[str] = Field(default_factory=lambda: ["std", "ext", "fd_brs"])
    rounds: int = 10
    delay_ms: int = 2
    bidirectional: bool = True


class DualUartTestReq(BaseModel):
    port_a: str
    port_b: str
    baudrates: list[int] = Field(default_factory=lambda: [115200])
    payload_size: int = 128
    rounds: int = 10
    bidirectional: bool = True


# ---------------- REST API ----------------
@app.get("/api/health")
def api_health() -> dict[str, Any]:
    return {"ok": True, "ts": time.time()}


@app.get("/api/devices")
def api_devices() -> dict[str, Any]:
    aliases = store.get_all().get("aliases", {})
    topo = discover_topology(aliases)
    return {
        "topology": topo,
        "can_open": can_svc.list_open(),
        "can_stats": can_svc.get_stats(),
        "can_periodic": can_svc.list_periodic(),
        "serial_states": serial_svc.list_states(),
        "serial_periodic": serial_svc.list_periodic(),
        "dual_test": dual_runner.get_status(),
    }


@app.get("/api/diagnostics")
def api_diagnostics() -> dict[str, Any]:
    aliases = store.get_all().get("aliases", {})
    return collect_diagnostics(aliases)


@app.get("/api/config")
def api_get_config() -> dict[str, Any]:
    return store.get_all()


@app.post("/api/config/alias")
def api_set_alias(req: AliasReq) -> dict[str, Any]:
    return {"aliases": store.set_alias(req.board_key, req.alias)}


@app.post("/api/config/ui")
def api_update_ui(req: UiPrefReq) -> dict[str, Any]:
    patch = {k: v for k, v in req.model_dump().items() if v is not None}
    return {"ui": store.update_ui(patch)}


@app.put("/api/config/can-slots")
def api_save_slots(req: SlotsReq) -> dict[str, Any]:
    return {"slots": store.set_can_tx_slots(req.slots)}


@app.put("/api/config/serial-presets")
def api_save_presets(req: PresetsReq) -> dict[str, Any]:
    return {"presets": store.set_serial_presets(req.presets)}


# -------- CAN-FD --------
@app.post("/api/can/config")
def api_can_config(req: CanConfigReq) -> dict[str, Any]:
    try:
        cmds = build_ip_link_commands(
            iface=req.iface,
            action=req.action,
            bitrate=req.bitrate,
            sample_point=req.sample_point,
            fd=req.fd,
            dbitrate=req.dbitrate,
            dsample_point=req.dsample_point,
            loopback=req.loopback,
            listen_only=req.listen_only,
            one_shot=req.one_shot,
            restart_ms=req.restart_ms,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    preview = " && ".join("sudo " + " ".join(c) for c in cmds)
    if req.dry_run:
        return {"ok": True, "dry_run": True, "command_preview": preview}

    # Close active raw socket during link reconfiguration? SocketCAN tolerates down/up
    # cleanly, and we refresh telemetry right after.
    return apply_ip_link(cmds)


@app.post("/api/can/open")
def api_can_open(req: CanOpenReq) -> dict[str, Any]:
    try:
        return can_svc.open_channel(req.iface)
    except OSError as exc:
        raise HTTPException(status_code=400, detail=f"打开 {req.iface} 失败: {exc}") from exc


@app.post("/api/can/close")
def api_can_close(req: CanOpenReq) -> dict[str, Any]:
    return can_svc.close_channel(req.iface)


@app.post("/api/can/send")
def api_can_send(req: CanSendReq) -> dict[str, Any]:
    try:
        return can_svc.send_frame(
            iface=req.iface,
            can_id_raw=req.can_id,
            data_hex=req.data,
            is_ext=req.is_ext,
            is_rtr=req.is_rtr,
            is_fd=req.is_fd,
            brs=req.brs,
            esi=req.esi,
            pad_fd=req.pad_fd,
        )
    except (ValueError, RuntimeError, OSError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/can/periodic/start")
def api_can_periodic_start(req: CanPeriodicReq) -> dict[str, Any]:
    try:
        return can_svc.start_periodic(
            task_id=req.task_id,
            iface=req.iface,
            can_id_raw=req.can_id,
            data_hex=req.data,
            period_ms=req.period_ms,
            count=req.count,
            is_ext=req.is_ext,
            is_rtr=req.is_rtr,
            is_fd=req.is_fd,
            brs=req.brs,
            esi=req.esi,
        )
    except (ValueError, RuntimeError, OSError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/can/periodic/stop")
def api_can_periodic_stop(task_id: str | None = Query(default=None)) -> dict[str, Any]:
    if task_id:
        can_svc.stop_periodic(task_id)
    else:
        can_svc.stop_all_periodic()
    return {"ok": True, "periodic": can_svc.list_periodic()}


@app.get("/api/can/history")
def api_can_history(iface: str | None = None, limit: int = 3000) -> dict[str, Any]:
    return {"frames": can_svc.get_history(iface=iface, limit=max(1, min(limit, 20000)))}


@app.post("/api/can/clear")
def api_can_clear(iface: str | None = Query(default=None)) -> dict[str, Any]:
    can_svc.clear_channel(iface=iface)
    return {"ok": True}


@app.get("/api/can/export")
def api_can_export(fmt: str = "csv", iface: str | None = None) -> Response:
    frames = can_svc.get_history(iface=iface, limit=20000)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    if fmt == "json":
        body = json.dumps(frames, ensure_ascii=False, indent=2)
        return Response(
            content=body,
            media_type="application/json",
            headers={"Content-Disposition": f'attachment; filename="can_log_{stamp}.json"'},
        )
    if fmt == "log":
        # can-utils candump compatible format: (ts) can0 123#AABB or 123##1AABB
        lines = []
        for f in frames:
            if f["is_err"]:
                continue
            hex_compact = f["data_hex"].replace(" ", "")
            sep = f"##{('1' if f['brs'] else '0')}" if f["is_fd"] else "#"
            if f["is_rtr"]:
                lines.append(f"({f['ts']:.6f}) {f['iface']} {f['id_hex']}#R")
            else:
                lines.append(f"({f['ts']:.6f}) {f['iface']} {f['id_hex']}{sep}{hex_compact}")
        return PlainTextResponse(
            content="\n".join(lines) + ("\n" if lines else ""),
            headers={"Content-Disposition": f'attachment; filename="can_log_{stamp}.log"'},
        )
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["seq", "timestamp", "iface", "dir", "id_hex", "ext", "rtr", "fd", "brs", "esi", "len", "data_hex", "ascii", "error"])
    for f in frames:
        writer.writerow([
            f["seq"], f"{f['ts']:.6f}", f["iface"], f["dir"], f["id_hex"],
            int(f["is_ext"]), int(f["is_rtr"]), int(f["is_fd"]), int(f["brs"]), int(f["esi"]),
            f["len"], f["data_hex"], f["ascii"], f["error_text"],
        ])
    return Response(
        content="\ufeff" + buf.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="can_log_{stamp}.csv"'},
    )


@app.get("/api/can/timing")
def api_can_timing(
    clock_hz: int = Query(default=160_000_000, ge=1_000_000, le=500_000_000),
    bitrate: int = Query(default=500_000, ge=10_000, le=10_000_000),
    sample_point: float = Query(default=0.80, ge=0.50, le=0.95),
    is_data: bool = Query(default=False),
) -> dict[str, Any]:
    return {
        "clock_hz": clock_hz,
        "bitrate": bitrate,
        "target_sample_point": sample_point,
        "is_data": is_data,
        "candidates": calculate_can_timing(clock_hz, bitrate, sample_point, is_data),
    }


# -------- Serial --------
@app.post("/api/serial/open")
def api_serial_open(req: SerialOpenReq) -> dict[str, Any]:
    try:
        snap = serial_svc.open_port(
            port=req.port,
            baudrate=req.baudrate,
            bytesize=req.bytesize,
            parity=req.parity,
            stopbits=req.stopbits,
            rtscts=req.rtscts,
            xonxoff=req.xonxoff,
            iface_mode=req.iface_mode,
        )
        store.update_serial_pref(req.port, req.model_dump())
        return snap
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=400, detail=f"打开串口 {req.port} 失败: {exc}") from exc


@app.post("/api/serial/close")
def api_serial_close(req: SerialCloseReq) -> dict[str, Any]:
    return serial_svc.close_port(req.port)


@app.post("/api/serial/lines")
def api_serial_lines(req: SerialLinesReq) -> dict[str, Any]:
    try:
        return serial_svc.set_lines(req.port, dtr=req.dtr, rts=req.rts)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/serial/send")
def api_serial_send(req: SerialSendReq) -> dict[str, Any]:
    try:
        return serial_svc.send(
            port=req.port,
            data=req.data,
            mode=req.mode,
            ending=req.ending,
            checksum=req.checksum,
        )
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/serial/periodic/start")
def api_serial_periodic_start(req: SerialPeriodicReq) -> dict[str, Any]:
    try:
        return serial_svc.start_periodic(
            port=req.port,
            data=req.data,
            mode=req.mode,
            ending=req.ending,
            checksum=req.checksum,
            period_ms=req.period_ms,
        )
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/serial/periodic/stop")
def api_serial_periodic_stop(req: SerialCloseReq) -> dict[str, Any]:
    serial_svc.stop_periodic(req.port)
    return {"ok": True}


@app.get("/api/serial/history")
def api_serial_history(port: str, limit: int = 2000) -> dict[str, Any]:
    return {"chunks": serial_svc.get_history(port=port, limit=max(1, min(limit, 5000)))}


@app.post("/api/serial/clear")
def api_serial_clear(req: SerialCloseReq) -> dict[str, Any]:
    serial_svc.clear_port(req.port)
    return {"ok": True}


# -------- Dual-board Test Workbench --------
@app.get("/api/test/status")
def api_test_status() -> dict[str, Any]:
    return dual_runner.get_status()


@app.post("/api/test/can/start")
def api_test_can_start(req: DualCanTestReq) -> dict[str, Any]:
    try:
        return dual_runner.start_can_test(
            tx_iface=req.tx_iface,
            rx_iface=req.rx_iface,
            suites=req.suites,
            rounds=req.rounds,
            delay_ms=req.delay_ms,
            bidirectional=req.bidirectional,
        )
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/test/uart/start")
def api_test_uart_start(req: DualUartTestReq) -> dict[str, Any]:
    # Close managed ports if currently open so test runner has exclusive access
    for p in {req.port_a, req.port_b}:
        if serial_svc.is_open(p):
            serial_svc.close_port(p)
    try:
        return dual_runner.start_uart_test(
            port_a=req.port_a,
            port_b=req.port_b,
            baudrates=req.baudrates,
            payload_size=req.payload_size,
            rounds=req.rounds,
            bidirectional=req.bidirectional,
        )
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/test/stop")
def api_test_stop() -> dict[str, Any]:
    dual_runner.stop()
    return {"ok": True, "state": dual_runner.get_status()}


# -------- WebSocket --------
@app.websocket("/ws")
async def ws_endpoint(ws: WebSocket) -> None:
    await hub.register(ws)
    try:
        aliases = store.get_all().get("aliases", {})
        topo = await asyncio.to_thread(discover_topology, aliases)
        await ws.send_text(
            json.dumps(
                {
                    "type": "hello",
                    "topology": topo,
                    "can_open": can_svc.list_open(),
                    "can_stats": can_svc.get_stats(),
                    "can_periodic": can_svc.list_periodic(),
                    "serial_states": serial_svc.list_states(),
                    "serial_periodic": serial_svc.list_periodic(),
                    "dual_test": dual_runner.get_status(),
                },
                ensure_ascii=False,
            )
        )
        while True:
            msg = await ws.receive_text()
            if msg == "ping":
                await ws.send_text('{"type":"pong"}')
    except WebSocketDisconnect:
        pass
    except Exception:  # noqa: BLE001
        pass
    finally:
        hub.unregister(ws)


# Static frontend (mounted last so /api and /ws take precedence)
app.mount("/", StaticFiles(directory=str(STATIC_DIR), html=True), name="static")
