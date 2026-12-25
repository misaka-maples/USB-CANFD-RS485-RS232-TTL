#!/usr/bin/env python3
"""Switch a running CANable Rev C (Elmue Candlelight) into STM32 ROM DFU mode (0483:df11)."""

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

    timeout_sec = 10.0
    deadline = time.monotonic() + timeout_sec
    dfu_devices = []

    print(f"Looking for Candlelight DFU interface (1d50:606f, interface 1)...")
    while time.monotonic() < deadline:
        try:
            # EnterDfuMode() requires enumerating interface 1 via EnumDevices(False).
            dfu_devices = candle.EnumDevices(False)
        except Exception as exc:
            if _is_access_error(exc):
                print(
                    f"[ERROR] USB access denied while enumerating device: {exc}\n"
                    f"Please run with sudo (e.g. 'sudo python3 -B {sys.argv[0]}') or check udev rules.",
                    file=sys.stderr,
                )
                return 1
            print(f"[ERROR] EnumDevices(False) failed: {exc}", file=sys.stderr)
            return 1

        if dfu_devices:
            break
        time.sleep(0.5)

    if not dfu_devices:
        print(
            "[ERROR] No Candlelight device with Firmware Update interface found (1d50:606f).\n"
            "If the board is already in STM32 DFU mode, verify with: dfu-util -l",
            file=sys.stderr,
        )
        return 1

    if len(dfu_devices) > 1:
        print(
            f"[ERROR] Detected {len(dfu_devices)} Candlelight DFU interfaces. "
            "Disconnect extra boards so only one target is connected before entering DFU.",
            file=sys.stderr,
        )
        return 1
    target_dev = dfu_devices[0]
    try:
        candle.Open(target_dev)
        print("Opened Firmware Update interface (interface 1). Sending EnterDfuMode()...")
        candle.EnterDfuMode()
        print(
            "[OK] EnterDfuMode() succeeded (nSWBOOT0=1 enabled; device entering DFU mode).\n"
            "Wait 1-2s and verify '0483:df11' with: dfu-util -l\n"
            "If '0483:df11' does not appear, unplug the Type-C cable, wait 2 seconds, and plug it back in."
        )
        return 0
    except Exception as exc:
        msg = str(exc)
        # When BOOT0 was disabled (nSWBOOT0=0), firmware re-enables nSWBOOT0=1,
        # returns DFU AppDetach, and Candlelight raises ResetRequired.
        if "reconnect the usb cable" in msg.lower() or "reset button" in msg.lower():
            print(
                "[OK] Restored nSWBOOT0=1 in Option Bytes (firmware reported ResetRequired).\n"
                "NEXT STEP: Unplug the Type-C cable, wait 2 seconds, and plug it back in.\n"
                "The board will then enumerate in STM32 ROM DFU mode (0483:df11); verify with: dfu-util -l"
            )
            return 0
        if _is_access_error(exc):
            print(
                f"[ERROR] USB permission error while opening DFU interface: {exc}\n"
                f"Please run with sudo: sudo python3 -B {sys.argv[0]}",
                file=sys.stderr,
            )
        else:
            print(f"[ERROR] EnterDfuMode() failed: {exc}", file=sys.stderr)
        return 1
    finally:
        try:
            candle.Close()
        except Exception:
            pass


if __name__ == "__main__":
    sys.exit(main())
