#!/usr/bin/env python3
"""Hardware self-test tool for CANable Rev C (HW v3.0.0).

Zero external dependencies beyond Python standard library + pyserial.
Checks USB enumeration (SL2.1A, CH340C, Candlelight/gs_usb, DFU absence),
SocketCAN CAN-FD + BRS controller loopback, and UART loopback (TTL / RS232).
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

# USB IDs expected on CANable Rev C (v3.0.0)
USB_DFU_STM32 = "0483:df11"
USB_HUB_SL21A = "1a40:0101"
USB_UART_CH340C = "1a86:7523"
USB_CAN_CANDLELIGHT = "1d50:606f"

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
UART_BAUDRATES = (115200, 921600)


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


def check_usb() -> bool:
    """Verify USB enumeration, /dev/ttyUSB*, and /sys/class/net/can* interfaces."""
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
    tty_nodes = sorted(glob.glob("/dev/ttyUSB*"))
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
    if USB_HUB_SL21A in lsusb_text:
        print(f"[PASS] {USB_HUB_SL21A} (SL2.1A USB 2.0 Hub) online")
    else:
        print(f"[FAIL] {USB_HUB_SL21A} (SL2.1A USB 2.0 Hub) NOT found in lsusb")
        ok = False

    # 3. CH340C + /dev/ttyUSB*
    ch340_present = USB_UART_CH340C in lsusb_text
    if ch340_present:
        print(f"[PASS] {USB_UART_CH340C} (CH340C USB-UART) online")
    else:
        print(f"[FAIL] {USB_UART_CH340C} (CH340C USB-UART) NOT found in lsusb")
        ok = False

    if tty_nodes:
        print(f"[PASS] Serial device node(s): {', '.join(tty_nodes)}")
    else:
        print("[FAIL] No /dev/ttyUSB* device node found")
        if _brltty_detected():
            print("       [HINT] 'brltty' is installed on this system and commonly hijacks "
                  "CH340 (1a86:7523). Disable/remove brltty udev rules or uninstall brltty, "
                  "then replug USB.")
        ok = False

    # 4. Candlelight + can0
    if USB_CAN_CANDLELIGHT in lsusb_text:
        print(f"[PASS] {USB_CAN_CANDLELIGHT} (Candlelight / gs_usb CAN-FD) online")
    else:
        print(f"[FAIL] {USB_CAN_CANDLELIGHT} (Candlelight / gs_usb) NOT found in lsusb")
        ok = False

    if "can0" in can_ifaces:
        state_path = Path("/sys/class/net/can0/operstate")
        operstate = state_path.read_text(encoding="utf-8").strip() if state_path.exists() else "unknown"
        print(f"[PASS] Network interface 'can0' present (operstate={operstate}; all: {', '.join(can_ifaces)})")
    else:
        print(f"[FAIL] Network interface 'can0' NOT found (found: {can_ifaces or 'none'})")
        ok = False

    return ok


def _ip_link_configure(iface: str, loopback: bool) -> None:
    """Configure SocketCAN CAN-FD bitrate/dbitrate and loopback mode via iproute2."""
    lb_str = "on" if loopback else "off"
    _run_cmd(["ip", "link", "set", iface, "down"], check=True)
    _run_cmd(
        [
            "ip", "link", "set", iface, "type", "can",
            "bitrate", str(DEFAULT_CAN_BITRATE),
            "dbitrate", str(DEFAULT_CAN_DBITRATE),
            "fd", "on",
            "loopback", lb_str,
        ],
        check=True,
    )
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
) -> bool:
    """Receive frames until the matching CAN 2.0 or CAN-FD frame is observed."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        remaining = max(0.05, deadline - time.monotonic())
        sock.settimeout(remaining)
        try:
            raw = sock.recv(CANFD_MTU)
        except TimeoutError:
            break

        if len(raw) == CAN_MTU and not expect_fd:
            can_id, length, data = struct.unpack(CAN_FRAME_FMT, raw)
            if can_id & CAN_ERR_FLAG:
                continue
            if can_id == expected_id and length == len(expected_data) and data[:length] == expected_data:
                return True
        elif len(raw) == CANFD_MTU and expect_fd:
            can_id, length, flags, data = struct.unpack(CANFD_FRAME_FMT, raw)
            if can_id & CAN_ERR_FLAG:
                continue
            if (
                can_id == expected_id
                and length == len(expected_data)
                and (flags & expected_flags) == expected_flags
                and data[:length] == expected_data
            ):
                return True
    return False


def check_can(iface: str = "can0", allow_non_root_skip: bool = False) -> bool:
    """Run CAN 2.0 (8B) and CAN-FD + BRS (64B) controller loopback verification."""
    print(f"=== [2] SocketCAN Loopback Check ({iface}) ===")
    if os.geteuid() != 0:
        msg = (
            f"Root privileges required to configure '{iface}' loopback "
            f"(run: sudo python3 {Path(__file__).name} --can --iface {iface})."
        )
        if allow_non_root_skip:
            print(f"[SKIP] {msg}")
            return True
        print(f"[FAIL] {msg}")
        return False

    if not Path(f"/sys/class/net/{iface}").exists():
        print(f"[FAIL] CAN interface '{iface}' does not exist.")
        return False

    if not shutil.which("ip"):
        print("[FAIL] 'ip' command (iproute2) not found.")
        return False

    tx_sock: socket.socket | None = None
    rx_sock: socket.socket | None = None
    all_ok = False
    try:
        print(f"[INFO] Configuring {iface}: 500k/2M CAN-FD, loopback=on...")
        _ip_link_configure(iface, loopback=True)
        time.sleep(0.1)

        tx_sock = _open_can_raw_fd_socket(iface)
        rx_sock = _open_can_raw_fd_socket(iface)

        # 1) Standard CAN 2.0 frame: ID 0x123, 8 bytes
        std_id = 0x123
        std_payload = bytes(range(0x10, 0x18))
        std_pkt = struct.pack(CAN_FRAME_FMT, std_id, len(std_payload), std_payload)
        tx_sock.send(std_pkt)
        std_ok = _recv_matching_frame(rx_sock, std_id, std_payload, expect_fd=False)
        if std_ok:
            print(f"[PASS] CAN 2.0 loopback verified (ID=0x{std_id:03X}, len={len(std_payload)})")
        else:
            print(f"[FAIL] CAN 2.0 loopback frame NOT received/mismatched (ID=0x{std_id:03X})")

        # 2) CAN-FD + BRS frame: ID 0x321, flags=CANFD_BRS (0x01), 64 bytes
        fd_id = 0x321
        fd_payload = bytes((i * 3 + 7) & 0xFF for i in range(64))
        fd_pkt = struct.pack(CANFD_FRAME_FMT, fd_id, len(fd_payload), CANFD_BRS, fd_payload)
        tx_sock.send(fd_pkt)
        fd_ok = _recv_matching_frame(
            rx_sock, fd_id, fd_payload, expect_fd=True, expected_flags=CANFD_BRS
        )
        if fd_ok:
            print(f"[PASS] CAN-FD + BRS loopback verified (ID=0x{fd_id:03X}, len={len(fd_payload)}, BRS=1)")
        else:
            print(f"[FAIL] CAN-FD + BRS loopback frame NOT received/mismatched (ID=0x{fd_id:03X})")

        all_ok = std_ok and fd_ok
    except subprocess.CalledProcessError as exc:
        print(f"[FAIL] iproute2 configuration failed: {(exc.stderr or exc.stdout or '').strip()}")
        all_ok = False
    except OSError as exc:
        print(f"[FAIL] SocketCAN error on {iface}: {exc}")
        all_ok = False
    finally:
        for sock in (tx_sock, rx_sock):
            if sock is not None:
                try:
                    sock.close()
                except OSError:
                    pass
        try:
            _ip_link_configure(iface, loopback=False)
            print(f"[INFO] Restored {iface} to normal mode (500k/2M CAN-FD, loopback=off).")
        except Exception as exc:  # noqa: BLE001
            print(f"[WARN] Failed to restore {iface} to loopback=off: {exc}")
            all_ok = False

    return all_ok


def check_uart(port: str) -> bool:
    """Run UART loopback verification at 115200 and 921600 bps (8N1)."""
    print(f"=== [3] UART Loopback Check ({port}) ===")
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
    for baud in UART_BAUDRATES:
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
    """Create CLI argument parser."""
    parser = argparse.ArgumentParser(
        description="CANable Rev C (v3.0.0) hardware self-test script (USB, CAN-FD, UART)."
    )
    parser.add_argument("--usb", action="store_true", help="Check lsusb IDs, /dev/ttyUSB*, and can0.")
    parser.add_argument(
        "--can",
        action="store_true",
        help="Run CAN 2.0 + CAN-FD BRS controller loopback test (requires root/sudo).",
    )
    parser.add_argument("--iface", default="can0", help="SocketCAN interface name (default: can0).")
    parser.add_argument(
        "--uart",
        metavar="PORT",
        help="Run UART loopback test at 115200 & 921600 bps (e.g. --uart /dev/ttyUSB0).",
    )
    parser.add_argument(
        "--all",
        action="store_true",
        help="Run --usb and (if root) --can, plus print manual --uart wiring instructions.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    """Entry point for CLI execution."""
    parser = build_parser()
    args = parser.parse_args(argv)

    # Default to --all when no action flag is provided
    run_all = args.all or not (args.usb or args.can or args.uart)
    results: list[bool] = []

    if run_all or args.usb:
        results.append(check_usb())

    if run_all or args.can:
        results.append(check_can(iface=args.iface, allow_non_root_skip=run_all and not args.can))

    if args.uart:
        results.append(check_uart(args.uart))
    elif run_all:
        print("=== [3] Manual UART Loopback Reminder ===")
        print(
            "[INFO] Connect a single loopback jumper on CN7 before running UART test:\n"
            "       - 3.3V TTL : short CN7.8 (TTL_RX) <-> CN7.9 (TTL_TX)\n"
            "       - RS232    : short CN7.5 (232_RX) <-> CN7.6 (232_TX)\n"
            "       Then run : python3 self_test.py --uart /dev/ttyUSB0"
        )

    passed = all(results)
    print(f"\nOverall status: {'PASS' if passed else 'FAIL'}")
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
