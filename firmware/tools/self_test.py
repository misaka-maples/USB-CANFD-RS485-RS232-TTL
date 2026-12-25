#!/usr/bin/env python3
"""Hardware self-test tool for CANable Rev C (v3.0.0) & Rev D (v4.0.0).

Zero external dependencies beyond Python standard library + pyserial.
Checks USB enumeration (SL2.1A, CH340C/CH340X, Candlelight/gs_usb, DFU absence),
SocketCAN CAN-FD + BRS controller loopback, and UART loopback (TTL / RS232).

Safety modes:
  --usb               : Read-only USB enumeration check (zero bus activity, no root).
  --can / --all       : Checks interface driver is gs_usb before touching it. Default
                        uses silent internal loopback (loopback on + listen-only on).
                        Note: Linux 6.8 gs_usb skips starting the TX queue in listen-only
                        mode, so TX timeout under silent mode does NOT indicate a
                        hardware defect; run dual-node tests or --external-loopback
                        (with live bus disconnected) for active TX/RX acceptance.
  --external-loopback : Opt-in EXTERNAL loopback (actively drives 0x123/0x321 onto
                        CANH/CANL!). Disconnect live CAN buses first; on Rev D, SW4.5
                        ONLY locks out RS-485 TX, NOT CAN TX.
  --uart PORT         : ACTIVE UART loopback (disconnect live buses first). Defaults
                        to 115200 bps (safe for RS-232); add --high-baud for 921600 TTL.
"""

import argparse
import glob
import os
import shutil
import socket
import struct
import subprocess
import sys
import time
from pathlib import Path

# USB IDs expected on CANable Rev C (v3.0.0) & Rev D (v4.0.0)
USB_DFU_STM32 = "0483:df11"
USB_HUB_SL21A = "1a40:0101"
USB_UART_CH340C = "1a86:7523"
USB_CAN_CANDLELIGHT = "1d50:606f"
USB_CAN_SLCAN = "16d0:117e"

# Linux SocketCAN frame formats & constants (<linux/can.h>, <linux/can/raw.h>)
CAN_FRAME_FMT = "=IB3x8s"       # struct can_frame (16 bytes)
CANFD_FRAME_FMT = "=IBB2x64s"   # struct canfd_frame (72 bytes)
CAN_MTU = struct.calcsize(CAN_FRAME_FMT)
CANFD_MTU = struct.calcsize(CANFD_FRAME_FMT)
CAN_RAW_FD_FRAMES = getattr(socket, "CAN_RAW_FD_FRAMES", 5)
CAN_ERR_FLAG = 0x20000000
CAN_EFF_FLAG = 0x80000000
CAN_RTR_FLAG = 0x40000000
CANFD_BRS = 0x01

DEFAULT_CAN_BITRATE = 500000
DEFAULT_CAN_DBITRATE = 2000000
DEFAULT_UART_BAUDRATES = (115200,)
HIGH_UART_BAUDRATES = (115200, 921600)
MSG_DONTROUTE = getattr(socket, "MSG_DONTROUTE", 0x04)


def _run_cmd(cmd: list[str], check: bool = False) -> subprocess.CompletedProcess[str]:
    """Run a subprocess command capturing text output."""
    return subprocess.run(cmd, capture_output=True, text=True, check=check)


def _brltty_detected() -> bool:
    """Return True if brltty appears installed or active (known CH340 conflict)."""
    if shutil.which("brltty"):
        return True
    if glob.glob("/lib/udev/rules.d/*brltty*") or glob.glob("/usr/lib/udev/rules.d/*brltty*"):
        return True
    if shutil.which("dpkg"):
        res = _run_cmd(["dpkg", "-s", "brltty"])
        if res.returncode == 0 and "install ok installed" in res.stdout:
            return True
    return False


def _iface_driver(iface: str) -> str:
    """Return kernel driver name for a SocketCAN netdev (e.g. 'gs_usb'), or '' if unknown."""
    drv = Path(f"/sys/class/net/{iface}/device/driver")
    try:
        return drv.resolve().name if drv.exists() else ""
    except OSError:
        return ""


def _usb_ancestor_chain(sysfs_node: Path) -> list[tuple[str, str]]:
    """Return [(resolved_usb_dir, 'vid:pid'), ...] from nearest USB device up through hubs."""
    try:
        cur = sysfs_node.resolve()
    except OSError:
        return []
    chain: list[tuple[str, str]] = []
    for parent in (cur, *cur.parents):
        vid = parent / "idVendor"
        pid = parent / "idProduct"
        if vid.is_file() and pid.is_file():
            try:
                vp = f"{vid.read_text(encoding='utf-8').strip()}:{pid.read_text(encoding='utf-8').strip()}".lower()
                chain.append((str(parent), vp))
            except OSError:
                continue
    return chain


def _usb_parent_vid_pid(sysfs_node: Path) -> str:
    """Walk sysfs parents of a netdev or tty device to find its nearest USB 'vid:pid'."""
    chain = _usb_ancestor_chain(sysfs_node)
    return chain[0][1] if chain else ""


def _usb_parent_sl21a_hubs(sysfs_node: Path) -> set[str]:
    """Return sysfs directory path(s) of any ancestor SL2.1A Hub (1a40:0101)."""
    return {path for path, vp in _usb_ancestor_chain(sysfs_node)[1:] if vp == USB_HUB_SL21A}


def _iface_operstate(iface: str) -> str:
    """Return kernel operstate string for a network interface, or 'unknown'."""
    p = Path(f"/sys/class/net/{iface}/operstate")
    try:
        return p.read_text(encoding="utf-8").strip().lower() if p.exists() else "unknown"
    except OSError:
        return "unknown"


def _iface_is_up(iface: str) -> bool:
    """Return True if IFF_UP (flags & 0x1) is set on iface."""
    p = Path(f"/sys/class/net/{iface}/flags")
    try:
        return bool(int(p.read_text(encoding="utf-8").strip(), 0) & 0x1) if p.exists() else False
    except (OSError, ValueError):
        return False


def check_usb(iface: str = "can0") -> bool:
    """Verify USB enumeration, /dev/ttyUSB*, Slcan /dev/ttyACM* (VID:PID), and CAN iface."""
    print("=== [1] USB / Device Node Check ===")
    if not shutil.which("lsusb"):
        print("[FAIL] 'lsusb' command not found (install usbutils).")
        return False

    res = _run_cmd(["lsusb"])
    if res.returncode != 0:
        print(f"[FAIL] lsusb failed (exit {res.returncode}): {res.stderr.strip()}")
        return False

    lsusb_lines = [line.strip() for line in res.stdout.splitlines() if line.strip()]
    lsusb_text = "\n".join(lsusb_lines)
    tty_usb_nodes = sorted(glob.glob("/dev/ttyUSB*"))
    tty_acm_nodes = [
        p for p in sorted(glob.glob("/dev/ttyACM*"))
        if _usb_parent_vid_pid(Path(f"/sys/class/tty/{Path(p).name}/device")) == USB_CAN_SLCAN
    ]
    can_dirs = sorted(glob.glob("/sys/class/net/can*"))
    can_ifaces = [Path(p).name for p in can_dirs]

    ok = True

    # 1. Must NOT be stuck in STM32 ROM DFU mode
    if USB_DFU_STM32 in lsusb_text:
        print(f"[FAIL] Detected {USB_DFU_STM32} (STM32 ROM DFU) — MCU stuck in DFU! "
              "Check PB8-BOOT0 option bytes (nSWBOOT0=0, nBOOT0=1).")
        ok = False
    else:
        print(f"[PASS] {USB_DFU_STM32} absent (not stuck in DFU mode)")

    # 2. SL2.1A Hub
    hub_count = sum(1 for ln in lsusb_lines if USB_HUB_SL21A in ln)
    if hub_count:
        print(f"[PASS] {USB_HUB_SL21A} (SL2.1A USB 2.0 Hub) online (count={hub_count})")
        if hub_count > 1:
            print("       [INFO] Multiple boards/hubs detected — verify target USB path via 'lsusb -t'.")
    else:
        print(f"[FAIL] {USB_HUB_SL21A} (SL2.1A USB 2.0 Hub) NOT found in lsusb")
        ok = False

    # 3. CH340C/CH340X + /dev/ttyUSB*
    ch340_present = USB_UART_CH340C in lsusb_text
    if ch340_present:
        print(f"[PASS] {USB_UART_CH340C} (CH340C/CH340X USB-UART) online")
    else:
        print(f"[FAIL] {USB_UART_CH340C} (CH340C/CH340X USB-UART) NOT found in lsusb")
        ok = False

    matched_tty_usb = [
        p for p in tty_usb_nodes
        if _usb_parent_vid_pid(Path(f"/sys/class/tty/{Path(p).name}/device")) == USB_UART_CH340C
    ]
    if matched_tty_usb:
        print(f"[PASS] CH340 serial node(s): {', '.join(matched_tty_usb)}")
    elif tty_usb_nodes:
        print(f"[FAIL] /dev/ttyUSB* present ({', '.join(tty_usb_nodes)}) but none match {USB_UART_CH340C}")
        ok = False
    else:
        print("[FAIL] No /dev/ttyUSB* device node found")
        if _brltty_detected():
            print("       [HINT] 'brltty' is installed on this system and commonly hijacks "
                  "CH340 (1a86:7523). Disable/remove brltty udev rules or uninstall brltty, "
                  "then replug USB.")
        ok = False

    # 4. Candlelight (gs_usb + 1d50:606f) or Slcan CDC (16d0:117e) + shared SL2.1A Hub check
    candle_count = sum(1 for ln in lsusb_lines if USB_CAN_CANDLELIGHT in ln)
    slcan_count = sum(1 for ln in lsusb_lines if USB_CAN_SLCAN in ln)
    can_sysfs_targets: list[Path] = []
    if candle_count and iface in can_ifaces:
        drv = _iface_driver(iface) or "unknown"
        iface_dev = Path(f"/sys/class/net/{iface}/device")
        vidpid = _usb_parent_vid_pid(iface_dev) or "unknown"
        operstate = _iface_operstate(iface)
        if drv == "gs_usb" and vidpid == USB_CAN_CANDLELIGHT:
            print(f"[PASS] {USB_CAN_CANDLELIGHT} (Candlelight / gs_usb) online (count={candle_count}); "
                  f"'{iface}' matched (driver={drv}, usb={vidpid}, operstate={operstate})")
            can_sysfs_targets.append(iface_dev)
        else:
            print(f"[FAIL] '{iface}' does not match Candlelight {USB_CAN_CANDLELIGHT}/gs_usb "
                  f"(driver={drv}, usb={vidpid}, operstate={operstate})")
            ok = False
    elif slcan_count and tty_acm_nodes:
        print(f"[PASS] {USB_CAN_SLCAN} (Slcan CDC) online (count={slcan_count}); "
              f"node(s): {', '.join(tty_acm_nodes)}")
        can_sysfs_targets.extend(Path(f"/sys/class/tty/{Path(p).name}/device") for p in tty_acm_nodes)
    elif candle_count:
        print(f"[FAIL] {USB_CAN_CANDLELIGHT} seen in lsusb, but '{iface}' not found (found: {can_ifaces or 'none'})")
        ok = False
    elif slcan_count:
        print(f"[FAIL] {USB_CAN_SLCAN} (Slcan) seen in lsusb, but no matching /dev/ttyACM* device node found")
        ok = False
    else:
        print(f"[FAIL] Neither {USB_CAN_CANDLELIGHT} (Candlelight) nor {USB_CAN_SLCAN} (Slcan) found in lsusb")
        ok = False

    # 5. Verify CH340 and CAN target sit behind the same onboard SL2.1A Hub (1a40:0101)
    if matched_tty_usb and can_sysfs_targets:
        uart_hubs = set().union(*(
            _usb_parent_sl21a_hubs(Path(f"/sys/class/tty/{Path(p).name}/device"))
            for p in matched_tty_usb
        ))
        can_hubs = set().union(*(_usb_parent_sl21a_hubs(t) for t in can_sysfs_targets))
        shared_hubs = sorted(uart_hubs & can_hubs)
        if shared_hubs:
            hub_names = ", ".join(Path(h).name for h in shared_hubs)
            print(f"[PASS] USB topology verified: CH340 and CAN share parent SL2.1A Hub ({hub_names})")
        else:
            print(f"[FAIL] USB topology mismatch: CH340 ({USB_UART_CH340C}) and CAN target do NOT share "
                  f"a parent SL2.1A Hub ({USB_HUB_SL21A}) — check 'lsusb -t'")
            ok = False

    return ok


def _ip_link_configure(
    iface: str,
    loopback: bool,
    listen_only: bool = False,
    bring_up: bool = True,
) -> None:
    """Configure SocketCAN CAN-FD bitrate/dbitrate, loopback, and listen-only via iproute2."""
    lb_str = "on" if loopback else "off"
    lo_str = "on" if listen_only else "off"
    _run_cmd(["ip", "link", "set", iface, "down"], check=True)
    _run_cmd(
        [
            "ip", "link", "set", iface, "type", "can",
            "bitrate", str(DEFAULT_CAN_BITRATE),
            "dbitrate", str(DEFAULT_CAN_DBITRATE),
            "fd", "on",
            "loopback", lb_str,
            "listen-only", lo_str,
        ],
        check=True,
    )
    if bring_up:
        _run_cmd(["ip", "link", "set", iface, "up"], check=True)


def _open_can_raw_fd_socket(iface: str, timeout: float = 1.5) -> socket.socket:
    """Open and bind an AF_CAN/CAN_RAW socket with CAN_RAW_FD_FRAMES enabled."""
    sock = socket.socket(socket.AF_CAN, socket.SOCK_RAW, socket.CAN_RAW)
    sock.setsockopt(socket.SOL_CAN_RAW, CAN_RAW_FD_FRAMES, 1)
    sock.settimeout(timeout)
    sock.bind((iface,))
    return sock


def _recv_matching_frame(
    sock: socket.socket,
    expected_id: int,
    expected_data: bytes,
    expect_fd: bool,
    expected_flags: int = 0,
    timeout: float = 2.0,
    exclude_local_echo: bool = True,
) -> tuple[bool, int]:
    """Receive frames until the matching CAN 2.0 or CAN-FD frame is observed.

    Returns (matched, skipped_local_echoes). When exclude_local_echo is True,
    frames flagged MSG_DONTROUTE (local host / firmware compatibility echo) are
    NOT accepted as independent hardware RX proof.
    """
    deadline = time.monotonic() + timeout
    skipped_echoes = 0
    while time.monotonic() < deadline:
        remaining = max(0.05, deadline - time.monotonic())
        sock.settimeout(remaining)
        try:
            if hasattr(sock, "recvmsg"):
                raw, _anc, msg_flags, _addr = sock.recvmsg(CANFD_MTU)
            else:
                raw, msg_flags = sock.recv(CANFD_MTU), 0
        except TimeoutError:
            break

        matched = False
        if len(raw) == CAN_MTU and not expect_fd:
            can_id, length, data = struct.unpack(CAN_FRAME_FMT, raw)
            if not (can_id & CAN_ERR_FLAG):
                matched = (
                    can_id == expected_id
                    and length == len(expected_data)
                    and data[:length] == expected_data
                )
        elif len(raw) == CANFD_MTU and expect_fd:
            can_id, length, flags, data = struct.unpack(CANFD_FRAME_FMT, raw)
            if not (can_id & CAN_ERR_FLAG):
                matched = (
                    can_id == expected_id
                    and length == len(expected_data)
                    and (flags & expected_flags) == expected_flags
                    and data[:length] == expected_data
                )

        if matched:
            if exclude_local_echo and (msg_flags & MSG_DONTROUTE):
                skipped_echoes += 1
                continue
            return True, skipped_echoes
    return False, skipped_echoes


def check_can(
    iface: str = "can0",
    allow_non_root_skip: bool = False,
    external_loopback: bool = False,
) -> str:
    """Run CAN 2.0 (8B) and CAN-FD + BRS (64B) controller check.

    Returns 'PASS', 'FAIL', or 'SKIP'. Refuses to touch interfaces not bound to
    gs_usb so unrelated CAN controllers are never brought down or reconfigured.
    """
    mode_label = "EXTERNAL (active bus TX!)" if external_loopback else "INTERNAL (silent, no bus TX)"
    print(f"=== [2] SocketCAN Loopback Check ({iface}, mode={mode_label}) ===")
    if not external_loopback:
        print(
            f"[SKIP] Silent mode performs 0 'ip' calls and leaves '{iface}' untouched. "
            "On Linux 6.8+, gs_usb skips starting the TX queue in listen-only mode "
            "(and drops queued TX frames), so a TX test cannot prove hardware health. "
            "Use '--usb' for read-only checks, or disconnect the live bus and run "
            "'--can --external-loopback' plus dual-node acceptance."
        )
        return "SKIP"

    if os.geteuid() != 0:
        msg = (
            f"Root privileges required to configure '{iface}' "
            f"(run: sudo python3 {Path(__file__).name} --can --external-loopback --iface {iface})."
        )
        print(f"[FAIL] {msg}")
        return "FAIL"

    if not Path(f"/sys/class/net/{iface}").exists():
        print(f"[FAIL] CAN interface '{iface}' does not exist.")
        return "FAIL"

    drv = _iface_driver(iface)
    vidpid = _usb_parent_vid_pid(Path(f"/sys/class/net/{iface}/device"))
    if drv != "gs_usb" or (vidpid and vidpid != USB_CAN_CANDLELIGHT):
        print(
            f"[FAIL] Interface '{iface}' (driver='{drv or 'unknown'}', usb='{vidpid or 'unknown'}') "
            f"is not Candlelight {USB_CAN_CANDLELIGHT}/gs_usb. Refusing to stop/reconfigure."
        )
        return "FAIL"

    all_gs = [
        Path(p).name for p in sorted(glob.glob("/sys/class/net/can*"))
        if _iface_driver(Path(p).name) == "gs_usb"
    ]
    if len(all_gs) > 1:
        print(
            f"[FAIL] Multiple gs_usb interfaces detected ({', '.join(all_gs)}). "
            "Disconnect extra boards so only one target is connected before active loopback."
        )
        return "FAIL"

    if _iface_is_up(iface):
        print(
            f"[FAIL] Interface '{iface}' is currently UP (in use). "
            "Bring it down explicitly only after disconnecting from any live CAN bus."
        )
        return "FAIL"

    if not shutil.which("ip"):
        print("[FAIL] 'ip' command (iproute2) not found.")
        return "FAIL"

    tx_sock: socket.socket | None = None
    rx_sock: socket.socket | None = None
    result = "FAIL"
    try:

        print(
            f"[WARN] Configuring {iface}: 500k/2M CAN-FD, loopback=on, listen-only=off "
            "(ACTIVELY drives 0x123/0x321 onto CANH/CANL; SW4.5 does NOT block CAN TX!)."
        )
        _ip_link_configure(iface, loopback=True, listen_only=False, bring_up=True)
        time.sleep(0.1)

        tx_sock = _open_can_raw_fd_socket(iface)
        rx_sock = _open_can_raw_fd_socket(iface)

        # 1) Standard CAN 2.0 frame: ID 0x123, 8 bytes
        std_id = 0x123
        std_payload = bytes(range(0x10, 0x18))
        std_pkt = struct.pack(CAN_FRAME_FMT, std_id, len(std_payload), std_payload)
        tx_sock.send(std_pkt)
        std_ok, std_echo = _recv_matching_frame(
            rx_sock, std_id, std_payload, expect_fd=False, exclude_local_echo=True
        )
        if std_ok:
            print(f"[PASS] CAN 2.0 non-local RX verified (ID=0x{std_id:03X}, len={len(std_payload)})")
        else:
            extra = f" (ignored {std_echo} local MSG_DONTROUTE echo(es))" if std_echo else ""
            print(f"[FAIL] CAN 2.0 non-local RX NOT received{extra} (ID=0x{std_id:03X}); verify with dual-node test.")

        # 2) CAN-FD + BRS frame: ID 0x321, flags=CANFD_BRS (0x01), 64 bytes
        fd_id = 0x321
        fd_payload = bytes((i * 3 + 7) & 0xFF for i in range(64))
        fd_pkt = struct.pack(CANFD_FRAME_FMT, fd_id, len(fd_payload), CANFD_BRS, fd_payload)
        tx_sock.send(fd_pkt)
        fd_ok, fd_echo = _recv_matching_frame(
            rx_sock, fd_id, fd_payload, expect_fd=True, expected_flags=CANFD_BRS, exclude_local_echo=True
        )
        if fd_ok:
            print(f"[PASS] CAN-FD + BRS non-local RX verified (ID=0x{fd_id:03X}, len={len(fd_payload)}, BRS=1)")
        else:
            extra = f" (ignored {fd_echo} local MSG_DONTROUTE echo(es))" if fd_echo else ""
            print(f"[FAIL] CAN-FD + BRS non-local RX NOT received{extra} (ID=0x{fd_id:03X}); verify with dual-node test.")

        result = "PASS" if (std_ok and fd_ok) else "FAIL"
    except subprocess.CalledProcessError as exc:
        print(f"[FAIL] iproute2 configuration failed: {(exc.stderr or exc.stdout or '').strip()}")
        result = "FAIL"
    except OSError as exc:
        print(f"[FAIL] SocketCAN error on {iface}: {exc}")
        result = "FAIL"
    finally:
        for sock in (tx_sock, rx_sock):
            if sock is not None:
                try:
                    sock.close()
                except OSError:
                    pass
        if external_loopback:
            try:
                _ip_link_configure(iface, loopback=False, listen_only=False, bring_up=False)
                print(f"[INFO] Reset {iface} flags (loopback=off, listen-only=off) and left {iface} DOWN.")
            except Exception as exc:  # noqa: BLE001
                print(f"[WARN] Failed to reset {iface} cleanly: {exc}")
                result = "FAIL"

    return result


def check_uart(port: str, baudrates: tuple[int, ...] = DEFAULT_UART_BAUDRATES) -> bool:
    """Run UART loopback verification (8N1). Default 115200 bps matches RS-232 spec."""
    print(f"=== [3] UART Loopback Check ({port}, bauds={list(baudrates)}) ===")
    try:
        import serial  # type: ignore[import-untyped]
    except ImportError:
        print("[FAIL] 'pyserial' is not installed (cannot open serial port).")
        return False

    if not Path(port).exists():
        print(f"[FAIL] Serial port '{port}' does not exist.")
        return False

    test_frames = [
        b"CANable-RevC-UART-Loopback-Test-0123456789\r\n",
        bytes(range(256)),
        b"\x55\xAA" * 64,
    ]

    all_ok = True
    for baud in baudrates:
        try:
            with serial.Serial(port, baudrate=baud, bytesize=8, parity="N", stopbits=1, timeout=1.0) as ser:
                ser.reset_input_buffer()
                ser.reset_output_buffer()
                time.sleep(0.05)

                baud_ok = True
                for idx, payload in enumerate(test_frames, start=1):
                    ser.write(payload)
                    ser.flush()
                    rx = ser.read(len(payload))
                    if rx != payload:
                        baud_ok = False
                        print(
                            f"[FAIL] {baud} bps frame #{idx}: sent {len(payload)} B, "
                            f"received {len(rx)} B"
                        )
                        if len(rx) == 0:
                            print(
                                "       [HINT] 0 bytes received. Short jumper CN7.8 <-> CN7.9 "
                                "(3.3V TTL) or CN7.5 <-> CN7.6 (isolated RS232); ensure only "
                                "one serial interface is connected at a time."
                            )
                        break
                if baud_ok:
                    print(f"[PASS] {baud} bps (8N1): {len(test_frames)} frames verified byte-for-byte")
                else:
                    all_ok = False
        except serial.SerialException as exc:
            print(f"[FAIL] Could not open/use {port} at {baud} bps: {exc}")
            all_ok = False

    return all_ok


def build_parser() -> argparse.ArgumentParser:
    """Create CLI argument parser (allow_abbrev=False prevents --e triggering active TX)."""
    parser = argparse.ArgumentParser(
        description="CANable Rev C (v3.0.0) / Rev D (v4.0.0) hardware self-test script (USB, CAN-FD, UART).",
        allow_abbrev=False,
    )
    parser.add_argument(
        "--usb",
        action="store_true",
        help="Read-only check of lsusb IDs, /dev/ttyUSB*, and can0 (no root, zero bus activity).",
    )
    parser.add_argument(
        "--can",
        action="store_true",
        help="Verify gs_usb driver & run CAN loopback (silent mode skips TX due to Linux 6.8 gs_usb listen-only behavior; pass --external-loopback only off-bus).",
    )
    parser.add_argument(
        "--external-loopback",
        action="store_true",
        help="Use EXTERNAL loopback with --can (ACTIVELY sends 0x123/0x321 on CANH/CANL; disconnect live bus first; SW4.5 does NOT block CAN TX).",
    )
    parser.add_argument("--iface", default="can0", help="SocketCAN interface name (default: can0).")
    parser.add_argument(
        "--uart",
        metavar="PORT",
        help="Run ACTIVE UART loopback test (default 115200 bps, safe for RS-232; disconnect live buses first!).",
    )
    parser.add_argument(
        "--high-baud",
        action="store_true",
        help="Include 921600 bps in --uart test (for 3.3V TTL / stress testing only; SP3232EN-L guarantees 120 kbps).",
    )
    parser.add_argument(
        "--baud",
        type=int,
        nargs="+",
        help="Explicit baudrate list for --uart (overrides default and --high-baud).",
    )
    parser.add_argument(
        "--all",
        action="store_true",
        help="Run --usb and CAN check (returns PARTIAL/exit 2 if CAN is skipped), plus print manual --uart wiring instructions.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    """Entry point for CLI execution."""
    parser = build_parser()
    args = parser.parse_args(argv)

    # Default to --all when no action flag is provided
    run_all = args.all or not (args.usb or args.can or args.uart)
    results: list[str] = []

    usb_ok: bool | None = None
    if run_all or args.usb:
        usb_ok = check_usb(iface=args.iface)
        results.append("PASS" if usb_ok else "FAIL")

    if run_all or args.can:
        if args.external_loopback and usb_ok is False:
            print("[FAIL] Aborting --external-loopback because USB verification failed.")
            results.append("FAIL")
        else:
            results.append(
                check_can(
                    iface=args.iface,
                    allow_non_root_skip=run_all and not args.can,
                    external_loopback=args.external_loopback,
                )
            )

    if args.uart:
        if args.baud:
            bauds = tuple(args.baud)
        elif args.high_baud:
            bauds = HIGH_UART_BAUDRATES
        else:
            bauds = DEFAULT_UART_BAUDRATES
        results.append("PASS" if check_uart(args.uart, bauds) else "FAIL")
    elif run_all:
        print("=== [3] Manual UART Loopback Reminder ===")
        print(
            "[INFO] --all does NOT test UART automatically; --uart actively TRANSMITS.\n"
            "       Disconnect any live field bus before running loopback:\n"
            "       - 3.3V TTL : short CN7.8 (TTL_RX) <-> CN7.9 (TTL_TX) (add --high-baud for 921600)\n"
            "       - RS232    : short CN7.5 (232_RX) <-> CN7.6 (232_TX) (115200 bps default)\n"
            "       Then run : python3 self_test.py --uart /dev/ttyUSB0"
        )

    if "FAIL" in results:
        print("\nOverall status: FAIL")
        return 1
    if "SKIP" in results:
        print("\nOverall status: PARTIAL (some checks skipped — not a full pass)")
        return 2
    print("\nOverall status: PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
