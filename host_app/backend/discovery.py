"""USB topology discovery & diagnostics for CANable v3.0 (Rev C) boards.

Pairs each Candlelight/gs_usb SocketCAN interface (1d50:606f) with its sibling
CH340C/CH340X USB-UART node (1a86:7523) using their shared parent SL2.1A USB Hub
(1a40:0101) in sysfs. This avoids the /dev/serial/by-id collision caused by
CH340 chips sharing an empty serial string.
"""

from __future__ import annotations

import glob
import grp
import json
import os
import pwd
import shutil
import subprocess
from pathlib import Path
from typing import Any

USB_HUB_SL21A = "1a40:0101"
USB_CAN_CANDLELIGHT = "1d50:606f"
USB_CAN_SLCAN = "16d0:117e"
USB_UART_CH340 = "1a86:7523"
USB_DFU_STM32 = "0483:df11"


def _read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="ignore").strip()
    except OSError:
        return ""


def _read_int(path: Path, default: int = 0) -> int:
    raw = _read_text(path)
    if not raw:
        return default
    try:
        return int(raw, 0)
    except ValueError:
        return default


def _driver_name(sysfs_dev: Path) -> str:
    drv = sysfs_dev / "driver"
    try:
        return drv.resolve().name if drv.exists() else ""
    except OSError:
        return ""


def _usb_ancestor_chain(sysfs_node: Path) -> list[dict[str, Any]]:
    """Return list from nearest USB device upward through ancestor USB hubs."""
    try:
        cur = sysfs_node.resolve()
    except OSError:
        return []
    chain: list[dict[str, Any]] = []
    seen: set[str] = set()
    for node in (cur, *cur.parents):
        vid_file = node / "idVendor"
        pid_file = node / "idProduct"
        if vid_file.is_file() and pid_file.is_file():
            node_str = str(node)
            if node_str in seen:
                continue
            seen.add(node_str)
            vid = _read_text(vid_file).lower()
            pid = _read_text(pid_file).lower()
            chain.append(
                {
                    "sysfs": node_str,
                    "bus_path": node.name,
                    "vid_pid": f"{vid}:{pid}",
                    "manufacturer": _read_text(node / "manufacturer"),
                    "product": _read_text(node / "product"),
                    "serial": _read_text(node / "serial"),
                    "bcd_device": _read_text(node / "bcdDevice"),
                }
            )
    return chain


def _ip_can_details() -> dict[str, dict[str, Any]]:
    """Query kernel SocketCAN metadata via `ip -j -d link show type can`."""
    if not shutil.which("ip"):
        return {}
    try:
        res = subprocess.run(
            ["ip", "-j", "-d", "link", "show", "type", "can"],
            capture_output=True,
            text=True,
            timeout=3,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return {}
    if res.returncode != 0 or not res.stdout.strip():
        return {}
    try:
        items = json.loads(res.stdout)
    except json.JSONDecodeError:
        return {}
    out: dict[str, dict[str, Any]] = {}
    for item in items:
        ifname = item.get("ifname")
        if ifname:
            out[ifname] = item
    return out


def _read_can_stats(iface: str) -> dict[str, int]:
    stats_dir = Path(f"/sys/class/net/{iface}/statistics")
    fields = (
        "rx_packets",
        "tx_packets",
        "rx_bytes",
        "tx_bytes",
        "rx_errors",
        "tx_errors",
        "rx_dropped",
        "tx_dropped",
        "collisions",
    )
    return {f: _read_int(stats_dir / f) for f in fields}


def _find_can_interfaces() -> list[dict[str, Any]]:
    ip_map = _ip_can_details()
    results: list[dict[str, Any]] = []
    for path_str in sorted(glob.glob("/sys/class/net/*")):
        net_dir = Path(path_str)
        iface = net_dir.name
        dev_type = _read_int(net_dir / "type", -1)
        # ARPHRD_CAN == 280
        if dev_type != 280 and not iface.startswith(("can", "vcan", "slcan")):
            continue
        if dev_type != 280 and iface not in ip_map:
            continue

        dev_link = net_dir / "device"
        driver = _driver_name(dev_link) if dev_link.exists() else ""
        chain = _usb_ancestor_chain(dev_link) if dev_link.exists() else []
        usb_dev = chain[0] if chain else None
        hub_dev = next((c for c in chain[1:] if c["vid_pid"] == USB_HUB_SL21A), None)

        flags_raw = _read_int(net_dir / "flags")
        is_up = bool(flags_raw & 0x1)
        operstate = _read_text(net_dir / "operstate").lower() or "unknown"
        mtu = _read_int(net_dir / "mtu")

        ip_info = ip_map.get(iface, {})
        linkinfo = ip_info.get("linkinfo", {})
        info_data = linkinfo.get("info_data", {}) if isinstance(linkinfo, dict) else {}
        bittiming = info_data.get("bittiming") or {}
        data_bittiming = info_data.get("data_bittiming") or {}
        berr = info_data.get("berr_counter") or {}

        results.append(
            {
                "iface": iface,
                "is_up": is_up,
                "operstate": operstate,
                "mtu": mtu,
                "driver": driver or ("vcan" if iface.startswith("vcan") else ""),
                "is_virtual": iface.startswith("vcan"),
                "state": info_data.get("state", "UNKNOWN" if not iface.startswith("vcan") else "VIRTUAL"),
                "ctrlmode": info_data.get("ctrlmode", []),
                "fd_enabled": "FD" in info_data.get("ctrlmode", []) or mtu == 72,
                "loopback": "LOOPBACK" in info_data.get("ctrlmode", []),
                "listen_only": "LISTEN-ONLY" in info_data.get("ctrlmode", []),
                "one_shot": "ONE-SHOT" in info_data.get("ctrlmode", []),
                "restart_ms": info_data.get("restart_ms", 0),
                "clock_hz": info_data.get("clock", 0),
                "bitrate": bittiming.get("bitrate", 0),
                "sample_point": bittiming.get("sample_point", 0),
                "dbitrate": data_bittiming.get("bitrate", 0),
                "dsample_point": data_bittiming.get("sample_point", 0),
                "bittiming_const": info_data.get("bittiming_const", {}),
                "data_bittiming_const": info_data.get("data_bittiming_const", {}),
                "tx_err": berr.get("tx", 0),
                "rx_err": berr.get("rx", 0),
                "tx_qlen": ip_info.get("txqlen", _read_int(net_dir / "tx_queue_len")),
                "stats": _read_can_stats(iface),
                "usb": usb_dev,
                "hub": hub_dev,
            }
        )
    return results


def _find_serial_ports() -> list[dict[str, Any]]:
    ports: list[dict[str, Any]] = []
    candidates = sorted(glob.glob("/dev/ttyUSB*")) + sorted(glob.glob("/dev/ttyACM*"))
    by_id_map: dict[str, str] = {}
    if Path("/dev/serial/by-id").is_dir():
        for entry in sorted(Path("/dev/serial/by-id").iterdir()):
            try:
                target = str(entry.resolve())
                by_id_map[target] = entry.name
            except OSError:
                continue

    by_path_map: dict[str, str] = {}
    if Path("/dev/serial/by-path").is_dir():
        for entry in sorted(Path("/dev/serial/by-path").iterdir()):
            try:
                target = str(entry.resolve())
                by_path_map[target] = entry.name
            except OSError:
                continue

    for dev_path in candidates:
        name = Path(dev_path).name
        sysfs_dev = Path(f"/sys/class/tty/{name}/device")
        driver = _driver_name(sysfs_dev) if sysfs_dev.exists() else ""
        chain = _usb_ancestor_chain(sysfs_dev) if sysfs_dev.exists() else []
        usb_dev = chain[0] if chain else None
        hub_dev = next((c for c in chain[1:] if c["vid_pid"] == USB_HUB_SL21A), None)
        readable = os.access(dev_path, os.R_OK)
        writable = os.access(dev_path, os.W_OK)

        ports.append(
            {
                "port": dev_path,
                "name": name,
                "driver": driver,
                "readable": readable,
                "writable": writable,
                "by_id": by_id_map.get(dev_path, ""),
                "by_path": by_path_map.get(dev_path, ""),
                "usb": usb_dev,
                "hub": hub_dev,
                "is_ch340": bool(usb_dev and usb_dev["vid_pid"] == USB_UART_CH340),
                "is_slcan": bool(usb_dev and usb_dev["vid_pid"] == USB_CAN_SLCAN),
            }
        )
    return ports


def _find_usb_by_vidpid(target: str) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []
    for d in sorted(glob.glob("/sys/bus/usb/devices/*")):
        p = Path(d)
        vid = _read_text(p / "idVendor").lower()
        pid = _read_text(p / "idProduct").lower()
        if not vid or not pid:
            continue
        if f"{vid}:{pid}" == target:
            found.append(
                {
                    "bus_path": p.name,
                    "vid_pid": f"{vid}:{pid}",
                    "manufacturer": _read_text(p / "manufacturer"),
                    "product": _read_text(p / "product"),
                    "serial": _read_text(p / "serial"),
                    "bcd_device": _read_text(p / "bcdDevice"),
                }
            )
    return found


def _brltty_status() -> dict[str, Any]:
    installed = bool(shutil.which("brltty"))
    rules = sorted(
        glob.glob("/lib/udev/rules.d/*brltty*") + glob.glob("/usr/lib/udev/rules.d/*brltty*")
    )
    if not installed and shutil.which("dpkg"):
        try:
            res = subprocess.run(
                ["dpkg", "-s", "brltty"],
                capture_output=True,
                text=True,
                timeout=2,
                check=False,
            )
            installed = res.returncode == 0 and "install ok installed" in res.stdout
        except (OSError, subprocess.SubprocessError):
            pass
    return {"installed": installed, "rules": rules}


def _current_user_groups() -> list[str]:
    try:
        pw = pwd.getpwuid(os.getuid())
        gids = set(os.getgroups()) | {pw.pw_gid}
        names = []
        for g in grp.getgrall():
            if g.gr_gid in gids:
                names.append(g.gr_name)
        return sorted(names)
    except KeyError:
        return []


def discover_topology(aliases: dict[str, str] | None = None) -> dict[str, Any]:
    """Build complete dual-board topology and standalone device lists."""
    aliases = aliases or {}
    can_ifaces = _find_can_interfaces()
    serial_ports = _find_serial_ports()
    dfu_devices = _find_usb_by_vidpid(USB_DFU_STM32)
    hubs = _find_usb_by_vidpid(USB_HUB_SL21A)

    # Pair boards via shared SL2.1A Hub sysfs path
    boards_by_hub: dict[str, dict[str, Any]] = {}
    paired_can: set[str] = set()
    paired_serial: set[str] = set()

    for can in can_ifaces:
        hub = can.get("hub")
        if hub and can.get("usb") and can["usb"]["vid_pid"] == USB_CAN_CANDLELIGHT:
            hpath = hub["sysfs"]
            board = boards_by_hub.setdefault(
                hpath,
                {
                    "hub_path": hub["bus_path"],
                    "hub_sysfs": hpath,
                    "can": None,
                    "serial": None,
                    "slcan_serial": None,
                },
            )
            board["can"] = can
            paired_can.add(can["iface"])

    for ser in serial_ports:
        hub = ser.get("hub")
        if not hub:
            continue
        hpath = hub["sysfs"]
        if hpath in boards_by_hub:
            if ser["is_ch340"] and boards_by_hub[hpath]["serial"] is None:
                boards_by_hub[hpath]["serial"] = ser
                paired_serial.add(ser["port"])
            elif ser["is_slcan"] and boards_by_hub[hpath]["slcan_serial"] is None:
                boards_by_hub[hpath]["slcan_serial"] = ser
                paired_serial.add(ser["port"])

    # Sort deterministically by hub bus path (e.g. 1-1 before 1-4)
    boards: list[dict[str, Any]] = []
    default_labels = ["A", "B", "C", "D"]
    for idx, (_hpath, raw) in enumerate(
        sorted(boards_by_hub.items(), key=lambda kv: kv[1]["hub_path"])
    ):
        can = raw["can"]
        ser = raw["serial"]
        usb = can["usb"] if can else {}
        serial_id = (usb or {}).get("serial") or raw["hub_path"]
        slot_letter = default_labels[idx] if idx < len(default_labels) else str(idx + 1)
        default_name = f"板卡 {slot_letter}"
        product = (usb or {}).get("product") or "CANable v3.0 RevC"
        boards.append(
            {
                "board_key": serial_id,
                "slot": slot_letter,
                "index": idx,
                "default_name": default_name,
                "alias": aliases.get(serial_id, ""),
                "display_name": aliases.get(serial_id) or default_name,
                "hub_path": raw["hub_path"],
                "product": product,
                "manufacturer": (usb or {}).get("manufacturer", ""),
                "usb_serial": (usb or {}).get("serial", ""),
                "bcd_device": (usb or {}).get("bcd_device", ""),
                "is_v3_revc": "revc" in product.lower() or "v3.0" in product.lower(),
                "can": can,
                "serial": ser,
                "slcan_serial": raw["slcan_serial"],
                "complete_pair": bool(can and ser),
            }
        )

    other_can = [c for c in can_ifaces if c["iface"] not in paired_can]
    other_serial = [s for s in serial_ports if s["port"] not in paired_serial]

    # Detect /dev/serial/by-id collision when multiple CH340 devices lack unique serials
    ch340_ports = [s for s in serial_ports if s["is_ch340"]]
    ch340_by_id_missing = len(ch340_ports) > 1 and any(not s["by_id"] for s in ch340_ports)

    return {
        "boards": boards,
        "can_interfaces": can_ifaces,
        "serial_ports": serial_ports,
        "other_can": other_can,
        "other_serial": other_serial,
        "dfu_devices": dfu_devices,
        "hub_count": len(hubs),
        "ch340_by_id_collision": ch340_by_id_missing,
    }


def collect_diagnostics(aliases: dict[str, str] | None = None) -> dict[str, Any]:
    """Read-only environment & hardware audit for the Diagnostics tab."""
    topo = discover_topology(aliases)
    udev_rule_path = Path("/etc/udev/rules.d/99-canable-revc.rules")
    udev_rule_text = _read_text(udev_rule_path) if udev_rule_path.is_file() else ""
    groups = _current_user_groups()
    tools = {
        name: shutil.which(name) or ""
        for name in ("ip", "candump", "cansend", "cangen", "canbusload", "dfu-util", "pkexec", "sudo")
    }
    libusb_ver = ""
    if shutil.which("dpkg-query"):
        try:
            res = subprocess.run(
                ["dpkg-query", "-W", "-f=${Version}", "libusb-1.0-0"],
                capture_output=True,
                text=True,
                timeout=2,
                check=False,
            )
            if res.returncode == 0:
                libusb_ver = res.stdout.strip()
        except (OSError, subprocess.SubprocessError):
            pass

    return {
        "topology": topo,
        "udev_rule_present": udev_rule_path.is_file(),
        "udev_rule_path": str(udev_rule_path),
        "udev_rule_text": udev_rule_text,
        "brltty": _brltty_status(),
        "uid": os.getuid(),
        "is_root": os.geteuid() == 0,
        "groups": groups,
        "in_dialout": "dialout" in groups,
        "tools": tools,
        "libusb_version": libusb_ver,
        "reference": {
            "mcu": "STM32G431CBT6 (LQFP-48, 128 KiB Flash / 32 KiB RAM, DevID 0x468)",
            "clock": "无外部晶振 X3：HSI 16 MHz -> PLL 160 MHz (FDCAN/SYSCLK)；HSI48 + CRS (USB 48 MHz)",
            "pins": "FDCAN1_RX=PB8-BOOT0 (AF9), FDCAN1_TX=PB9 (AF9), USB=PA11/PA12, TX/RX LED=PA0/PA15 (低有效)",
            "isolator": "U8 / U35 = CA-IS3721HS (C428884, 禁装 3722)；U37 = IB0505S-2W (稳压隔离, R55-R59 预载 ≈ 45 mA)",
            "transceivers": "CAN: TJA1051T/3/1J (额定 5 Mbps)；RS485: SP485EEN-L/TR + Q7 自动方向；RS232: SP3232EN-L (保证 120 kbps)；TTL: TXS0102DCUR (固定 3.3V 非隔离)",
            "boot0_note": "PB8 兼任 BOOT0 且由 CA-IS3721HS 默认拉高；选项字节须保持 nSWBOOT0=0, nBOOT0=1",
            "sw4": "v3.0 Rev C 为 2 位拨码开关，顶视 USB 在左时向左（朝 USB）为 ON：1=CAN 120Ω (R45)，2=RS485 120Ω (R40)",
            "cn7": [
                {"pin": 1, "name": "CANL", "domain": "隔离 (A5V/AGND)", "dir": "差分双向", "peer": "接对端 CANL"},
                {"pin": 2, "name": "CANH", "domain": "隔离 (A5V/AGND)", "dir": "差分双向", "peer": "接对端 CANH"},
                {"pin": 3, "name": "485A", "domain": "隔离 (A5V/AGND)", "dir": "半双工 +", "peer": "接对端 485A / A / +"},
                {"pin": 4, "name": "485B", "domain": "隔离 (A5V/AGND)", "dir": "半双工 -", "peer": "接对端 485B / B / -"},
                {"pin": 5, "name": "232_RX", "domain": "隔离 (A5V/AGND)", "dir": "板端收 IN", "peer": "接对端 232_TX (DB9 公头3/母头2)"},
                {"pin": 6, "name": "232_TX", "domain": "隔离 (A5V/AGND)", "dir": "板端发 OUT", "peer": "接对端 232_RX"},
                {"pin": 7, "name": "AGND", "domain": "隔离参考地", "dir": "参考地", "peer": "接 CAN/485/232 参考地"},
                {"pin": 8, "name": "TTL_RX", "domain": "非隔离 3.3V/GND", "dir": "板端收 IN", "peer": "接对端 3.3V TX"},
                {"pin": 9, "name": "TTL_TX", "domain": "非隔离 3.3V/GND", "dir": "板端发 OUT", "peer": "接对端 3.3V RX"},
                {"pin": 10, "name": "GND", "domain": "USB 原边地", "dir": "参考地", "peer": "仅接 3.3V TTL 对端地（严禁连 AGND）"},
            ],
        },
    }
