#!/usr/bin/env python3
"""Offline evidence checks for CANable Rev C U5 = STM32G431CBT6 (no device access).

Use one or both of --ob-log and --optr to check a post-power-cycle read.
--image plus --sha256 checks a single no-offset build before programming.
--preflight also checks the blank-board evidence before any write.
Use --bundle for preflight plus the whole CB flash and option readback.
See BOOT.md. Exit codes: 0 checks passed, 1 policy mismatch, 2 bad input.
"""
import argparse
import hashlib
from pathlib import Path
import re
import struct
import sys


FLASH = 0x08000000
CAPACITY = 128 * 1024
BOOT_MASK = 0x0C000000
BOOT_VALUE = 0x08000000
FIELDS = {"nswboot0": (26, 1), "nboot0": (27, 1), "nboot1": (23, 1),
          "rdp": (0, 255), "nrst_mode": (28, 3)}


class Mismatch(Exception):
    """A recognised value differs from the board's first-article policy."""


def require(ok, message):
    if not ok:
        raise Mismatch(message)


def word(raw):
    if not re.fullmatch(r"0[xX][0-9A-Fa-f]{8}", raw):
        raise argparse.ArgumentTypeError("expected one 32-bit word, 0x plus eight hex digits")
    return int(raw, 16)


def decode(optr):
    return {k: (optr >> shift) & mask for k, (shift, mask) in FIELDS.items()}


def parse_ob(data):
    """Strict English CubeProgrammer -ob displ, one connection, no command echoes."""
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        s = data.decode("utf-16")
    else:
        s = data.decode("utf-8-sig")
    s = re.sub(r"\x1b\[[0-9;]*m", "", s)  # ANSI colour, not cursor controls
    if re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", s):
        raise ValueError("invalid control characters in log")
    bad = (r"\b(?:error[s]?|warn(?:ing)?|fail(?:ed|ure)?|abort(?:ed)?|timeout|"
           r"cannot|unable|disconnected|invalid)\b|could not|timed out|"
           r"(?:^|\s)(?:-ob|--optionbytes)\s+\S+\s*=|错误|失败|警告")
    if re.search(bad, s, re.I):
        raise ValueError("diagnostic or write command found in read-only log")
    labels = ("Device ID", "Flash size", "OPTION BYTES BANK", "BOOT_LOCK", *FIELDS)
    names = "|".join(re.escape(k) for k in labels)
    start = re.compile(rf"^({names})\b", re.I)
    kv = re.compile(rf"^({names})\s*:\s*(.*?)\s*$", re.I)
    seen = {}
    for raw in s.splitlines():
        line = " ".join(raw.split())
        if not start.match(line):
            continue
        match = kv.fullmatch(line)
        if not match:
            raise ValueError(f"unrecognised readback: {line!r}")
        name, value = match.groups()
        key = name.lower()
        if key in seen:
            raise ValueError(f"duplicate field: {name}")
        if key == "flash size":
            result = re.fullmatch(r"([0-9]+)\s*(?:KBytes?|KiB|KB)", value, re.I)
        elif key == "option bytes bank":
            result = re.fullmatch(r"([01])", value)
        else:
            result = re.fullmatch(r"(0[xX][\da-fA-F]+|[0-9]+)(?:\s+\(.*\))?", value)
        if not result:
            raise ValueError(f"invalid {name} readback: {value!r}")
        number = result.group(1)
        seen[key] = int(number, 16 if number.lower().startswith("0x") else 10)
    required = {"device id", "flash size", "option bytes bank", *FIELDS}
    missing = required - seen.keys()
    if missing:
        raise ValueError("missing fields: " + ", ".join(sorted(missing)))
    require(seen["device id"] == 0x468, "expected STM32G4 category 2 (0x468)")
    require(seen["flash size"] == CAPACITY // 1024,
            "expected CB 128 KiB; do not substitute a C8 device")
    if "boot_lock" in seen:
        require(seen["boot_lock"] == 0, "BOOT_LOCK is not zero; quarantine, do not unlock")
    return {key: seen[key] for key in FIELDS}


def check_profile(fields, before=False):
    for key, (_, mask) in FIELDS.items():
        require(0 <= fields[key] <= mask, f"out-of-range {key}")
    require(fields["rdp"] == 0xAA, "RDP is not Level 0; stop, do not unprotect")
    require(fields["nrst_mode"] == 3, "expected NRST_MODE=3 on this fixture")
    if not before:
        require(fields["nswboot0"] == 0 and fields["nboot0"] == 1,
                "requires nSWBOOT0=0 and nBOOT0=1; PB8 is CAN_RX")


def check_image(data, sha256, readback=None):
    if not re.fullmatch(r"[a-fA-F0-9]{64}", sha256):
        raise ValueError("expected the approved 64-digit SHA-256")
    require(64 < len(data) <= CAPACITY, "image size outside direct-boot CB profile")
    digest = hashlib.sha256(data).hexdigest()
    require(digest == sha256.lower(), "approved SHA-256 does not match the image")
    msp, reset = struct.unpack_from("<II", data)
    in_ram = 0x20000000 < msp <= 0x20008000 or 0x10000000 < msp <= 0x10002800
    require(in_ram and msp % 8 == 0, "invalid initial MSP")
    offset = (reset & ~1) - FLASH
    require(reset & 1 and 64 <= offset <= len(data)-2,
            "Reset_Handler must be Thumb code inside this direct-boot image")
    require(data[offset:offset+2] != b"\xff\xff", "erased reset code")
    if readback is not None:
        require(len(readback) == CAPACITY, f"need the entire {CAPACITY}-byte flash readback")
        require(readback[:len(data)] == data, "flash readback differs from the image")
        require(readback[len(data):] == b"\xff" * (CAPACITY-len(data)),
                "unexpected data outside the image (blank-board profile only)")
    return f"image SHA256={digest} size={len(data)} MSP=0x{msp:08X} reset=0x{reset:08X}"


def main():
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    p.add_argument("--ob-log", type=Path, help="unmodified English -ob displ output")
    p.add_argument("--optr", type=word, help="post-cycle FLASH_OPTR read at 0x40022020")
    p.add_argument("--before-optr", type=word, help="before programming (compare other bits)")
    p.add_argument("--sec1r", type=word, help="post-cycle FLASH_SEC1R read at 0x40022070")
    p.add_argument("--image", type=Path, help="approved raw binary based at 0x08000000")
    p.add_argument("--sha256", help="digest from the signed release manifest")
    p.add_argument("--readback", type=Path, help="128 KiB raw flash from this unit")
    p.add_argument("--before-ob-log", type=Path, help="English -ob displ before programming")
    p.add_argument("--before-sec1r", type=word, help="pre-programming FLASH_SEC1R")
    p.add_argument("--blank", type=Path, help="entire 128 KiB flash before programming")
    modes = p.add_mutually_exclusive_group()
    modes.add_argument("--preflight", action="store_true", help="check the blank-board evidence")
    modes.add_argument("--bundle", action="store_true", help="require all pre/post evidence")
    a = p.parse_args()
    before = (a.before_ob_log, a.before_optr, a.before_sec1r, a.blank, a.image, a.sha256)
    after_args = (a.ob_log, a.optr, a.sec1r, a.readback)
    if (a.bundle or a.preflight) and None in before:
        p.error("need --before-ob-log --before-optr --before-sec1r --blank --image --sha256")
    if a.preflight and any(v is not None for v in after_args):
        p.error("--preflight cannot include post-programming data")
    if a.bundle and None in after_args:
        p.error("--bundle additionally needs --ob-log --optr --sec1r --readback")
    if not (a.preflight or a.bundle) and any(
            v is not None for v in (a.before_ob_log, a.before_sec1r, a.blank)):
        p.error("use --preflight or --bundle to check blank-board evidence")
    if a.optr is None and a.ob_log is None and a.image is None:
        p.error("supply --optr, --ob-log or --image with --sha256")
    if not a.preflight and a.optr is None and (a.before_optr is not None or a.sec1r is not None):
        p.error("--before-optr and --sec1r require --optr")
    if (a.image is None) != (a.sha256 is None) or (a.readback and not a.image):
        p.error("--image and --sha256 are required together, also with --readback")
    checked = []
    if a.preflight or a.bundle:
        initial = parse_ob(a.before_ob_log.read_bytes())
        check_profile(initial, before=True)
        require(initial == decode(a.before_optr), "pre-programming OPTR and OB log disagree")
        require(not a.before_sec1r & 0x10000, "SEC1R.BOOT_LOCK was set before programming")
        require(a.blank.read_bytes() == b"\xff" * CAPACITY,
                f"need exactly {CAPACITY} bytes of erased CB flash before programming")
        if a.bundle:
            if a.before_ob_log.samefile(a.ob_log):
                raise ValueError("pre/post option logs must be separate files")
            require(a.before_sec1r == a.sec1r, "SEC1R changed")
        checked.append("blank CB flash; pre-programming OB/OPTR and BOOT_LOCK checked")
    if a.ob_log:
        fields = parse_ob(a.ob_log.read_bytes())
        check_profile(fields)
        checked.append("CB OB log")
    if a.optr is not None:
        after = decode(a.optr)
        check_profile(after)
        require((a.optr & BOOT_MASK) == BOOT_VALUE, "wrong boot source")
        if a.ob_log:
            require(after == fields, "OPTR and OB log disagree")
        if a.before_optr is not None:
            check_profile(decode(a.before_optr), before=True)
            require(((a.before_optr ^ a.optr) & ~BOOT_MASK) == 0,
                    "non-boot OPTR bit changed")
            checked.append("unchanged other OPTR bits")
        if a.sec1r is not None:
            require(not a.sec1r & 0x10000, "SEC1R.BOOT_LOCK is set; stop")
            checked.append("BOOT_LOCK=0")
        checked.append(f"OPTR=0x{a.optr:08X}")
    if a.image:
        if a.readback and a.image.samefile(a.readback):
            raise ValueError("image and readback must be different files")
        checked.append(check_image(a.image.read_bytes(), a.sha256,
                                   a.readback.read_bytes() if a.readback else None))
        if a.readback:
            checked.append("full CB flash readback")
    if a.ob_log or a.optr is not None:
        checked.append("nSWBOOT0=0 nBOOT0=1 RDP=0xAA NRST_MODE=3")
    label = "BUNDLE" if a.bundle else "PREFLIGHT" if a.preflight else "PARTIAL"
    print("OFFLINE " + label + " OK: " + "; ".join(checked))
    print("No hardware accessed. Cold-start and functional tests still required.")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Mismatch as e:
        print("FAIL:", e, file=sys.stderr)
        sys.exit(1)
    except (OSError, ValueError) as e:
        print("INPUT ERROR:", e, file=sys.stderr)
        sys.exit(2)
