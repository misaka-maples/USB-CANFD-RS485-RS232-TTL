#!/usr/bin/env python3
"""Disable STM32G431 hardware BOOT0 pin (nSWBOOT0=0, nBOOT0=1) via Elmue Candlelight protocol."""

import ctypes
import sys
import time
from pathlib import Path

_BASE_DIR = Path(__file__).resolve().parent.parent
SOURCE_DIR = (
    _BASE_DIR / "python_lib"
    if (_BASE_DIR / "python_lib").is_dir()
    else _BASE_DIR / "src/SampleApplication Python/Source"
)


def _create_candlelight():
    """Import and instantiate Candlelight, with a libusb<1.0.30 compat shim if needed."""
    if not SOURCE_DIR.is_dir():
        raise FileNotFoundError(f"Candlelight source directory not found: {SOURCE_DIR}")

    source_str = str(SOURCE_DIR)
    if source_str not in sys.path:
        sys.path.insert(0, source_str)

    try:
        from Candlelight import Candlelight  # type: ignore
        return Candlelight()
    except (AttributeError, RuntimeError) as exc:
        msg = str(exc)
        if "libusb_get_device_string" not in msg and "1.0.30" not in msg:
            raise

    # Ubuntu 22.04 ships libusb 1.0.25, whereas upstream OsLibrary_Linux.py expects >= 1.0.30
    # solely for libusb_get_device_string() and a startup version check.
    for mod_name in ("Candlelight", "OsLibrary_Linux"):
        sys.modules.pop(mod_name, None)

    real_cdll = ctypes.CDLL
    real_libusb = real_cdll("libusb-1.0.so.0")

    class _CompatVersion(ctypes.Structure):
        _fields_ = [
            ("major", ctypes.c_uint16),
            ("minor", ctypes.c_uint16),
            ("micro", ctypes.c_uint16),
            ("nano", ctypes.c_uint16),
            ("rc", ctypes.c_char_p),
            ("describe", ctypes.c_char_p),
        ]

    _compat_ver = _CompatVersion(1, 0, 30, 0, b"", b"compat-1.0.25")
    _compat_ver_ptr = ctypes.pointer(_compat_ver)

    class _StubFunc:
        def __init__(self, fn):
            self._fn = fn
            self.argtypes = []
            self.restype = ctypes.c_int

        def __call__(self, *args):
            return self._fn(*args)

    def _stub_get_device_string(_dev, _idx, buf, buf_len):
        if buf and buf_len > 0:
            ctypes.memset(buf, 0, buf_len)
        return 0

    def _stub_get_version():
        return _compat_ver_ptr

    class _LibUsbProxy:
        def __getattr__(self, name):
            if name == "libusb_get_device_string":
                return _StubFunc(_stub_get_device_string)
            if name == "libusb_get_version":
                fn = _StubFunc(_stub_get_version)
                fn.restype = ctypes.POINTER(_CompatVersion)
                return fn
            return getattr(real_libusb, name)

    def _patched_cdll(name, *args, **kwargs):
        if name == "libusb-1.0.so.0":
            return _LibUsbProxy()
        return real_cdll(name, *args, **kwargs)

    ctypes.CDLL = _patched_cdll
    try:
        from Candlelight import Candlelight  # type: ignore
        return Candlelight()
    finally:
        ctypes.CDLL = real_cdll


def _is_access_error(exc: BaseException) -> bool:
    msg = str(exc).lower()
    return (
        "libusb error -3" in msg
        or "access denied" in msg
        or "insufficient permissions" in msg
        or "permission" in msg
    )


def main() -> int:
    try:
        candle = _create_candlelight()
    except Exception as exc:
        print(f"[ERROR] Failed to initialize Candlelight library: {exc}", file=sys.stderr)
        return 1

    timeout_sec = 15.0
    deadline = time.monotonic() + timeout_sec
    devices = []

    print(f"Polling up to {int(timeout_sec)}s for Candlelight USB device (1d50:606f)...")
    while time.monotonic() < deadline:
        try:
            devices = candle.EnumDevices(True)
        except Exception as exc:
            if _is_access_error(exc):
                print(
                    f"[ERROR] USB access denied while enumerating device: {exc}\n"
                    f"Please run with sudo (e.g. 'sudo python3 -B {sys.argv[0]}') or check udev rules.",
                    file=sys.stderr,
                )
                return 1
            print(f"[ERROR] EnumDevices failed: {exc}", file=sys.stderr)
            return 1

        if devices:
            break
        time.sleep(0.5)

    if not devices:
        print(
            "[ERROR] Timed out after 15s waiting for Candlelight USB device (1d50:606f).",
            file=sys.stderr,
        )
        return 1

    # Refuse to guess when multiple Candlelight boards are attached.
    ch0_devices = [d for d in devices if d.ms32_Interface == 0]
    if len(ch0_devices) > 1:
        print(
            f"[ERROR] Detected {len(ch0_devices)} Candlelight boards (interface 0). "
            "Disconnect extra boards so only one target is connected before modifying BOOT0.",
            file=sys.stderr,
        )
        return 1
    target_dev = ch0_devices[0] if ch0_devices else devices[0]

    try:
        candle.Open(target_dev)

        wanted = {"Target Board", "Processor", "Quartz in use", "Pin BOOT0"}
        print("Device details:")
        for detail in candle.GetDetails():
            if detail.ms_Name in wanted:
                print(" ", detail.Format(20))

        dev_info = candle.GetDeviceInfo()
        mcu_id = dev_info.mk_BoardInfo.McuDeviceID
        if mcu_id != 0x468:
            print(
                f"[ERROR] Unexpected MCU DeviceID 0x{mcu_id:X} (expected 0x468 for STM32G431/G441). "
                "Aborting to avoid corrupting Option Bytes!",
                file=sys.stderr,
            )
            return 1
        print(f"Verified McuDeviceID == 0x{mcu_id:X} (STM32G431/G441).")

        if candle.IsBootPinEnabled():
            print("BOOT0 is currently Enabled. Disabling hardware BOOT0 pin (nSWBOOT0=0, nBOOT0=1)...")
            candle.DisableBootPin()
            still_enabled = candle.IsBootPinEnabled()
            if still_enabled:
                print("[ERROR] DisableBootPin() completed, but IsBootPinEnabled() is still True.", file=sys.stderr)
                return 1
            print("[OK] Pin BOOT0 verified Disabled (IsBootPinEnabled() == False; nSWBOOT0=0, nBOOT0=1).")
        else:
            print("[OK] Pin BOOT0 is already Disabled (IsBootPinEnabled() == False; nSWBOOT0=0, nBOOT0=1).")

        return 0

    except Exception as exc:
        if _is_access_error(exc):
            print(
                f"[ERROR] USB permission error while accessing Candlelight device: {exc}\n"
                f"Please run with sudo: sudo python3 -B {sys.argv[0]}",
                file=sys.stderr,
            )
        else:
            print(f"[ERROR] Failed to configure BOOT0 Option Bytes: {exc}", file=sys.stderr)
        return 1

    finally:
        try:
            candle.Close()
        except Exception:
            pass


if __name__ == "__main__":
    sys.exit(main())
