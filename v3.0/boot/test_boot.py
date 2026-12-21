"""Rev C / STM32G431CBT6 synthetic acceptance and failure tests for check_boot.py."""
import hashlib
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest


HERE = Path(__file__).resolve().parent
OB = """SYNTHETIC, NOT A DEVICE READBACK
Device ID   : 0x468
Flash size  : 128 KBytes
OPTION BYTES BANK: 0
 RDP        : 0xAA (Level 0)
 nBOOT1     : 0x1
 nSWBOOT0   : 0x0 (use option bit nBOOT0)
 nBOOT0     : 0x1 (nBOOT0=1)
 NRST_MODE  : 0x3
 BOOT_LOCK  : 0x0
"""
OPTR = "0xFBEFF8AA"   # synthetic data only; never use as a write value
BEFORE = "0xFFEFF8AA"
DATA = struct.pack("<II", 0x20008000, 0x08000081) + bytes(range(256))
READBACK = DATA.ljust(131072, b"\xff")


class BootTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir=HERE)
        self.addCleanup(self.tmp.cleanup)
        p = Path(self.tmp.name)
        self.log = p / "synthetic.txt"
        self.log.write_text(OB, encoding="utf8")
        self.img = p / "synthetic.bin"
        self.img.write_bytes(DATA)
        self.read = p / "synthetic-flash.bin"
        self.read.write_bytes(READBACK)
        self.pre_log = p / "synthetic-before.txt"
        self.pre_log.write_text(OB.replace("0x0 (use", "0x1 (use"), encoding="utf8")
        self.blank = p / "synthetic-blank.bin"
        self.blank.write_bytes(b"\xff" * 131072)
        self.pre = ["--before-ob-log", self.pre_log, "--before-optr", BEFORE,
                    "--before-sec1r", "0xFFFEFF00", "--blank", self.blank,
                    "--image", self.img, "--sha256", hashlib.sha256(DATA).hexdigest()]
        self.post = ["--ob-log", self.log, "--optr", OPTR, "--sec1r", "0xFFFEFF00",
                     "--readback", self.read]
        self.base = ["--bundle", *self.pre, *self.post]

    def cli(self, code, *args):
        r = subprocess.run([sys.executable, "-B", str(HERE/"check_boot.py"), *args],
                           text=True, capture_output=True)
        self.assertEqual(code, r.returncode, (args, r.stdout, r.stderr))
        self.assertEqual(code == 0, " OK:" in r.stdout, r.stderr)
        return r.stdout

    def test_bundle(self):
        self.assertIn("BUNDLE", self.cli(0, *self.base))

    def test_preflight(self):
        self.assertIn("PREFLIGHT", self.cli(0, "--preflight", *self.pre))
        self.cli(2, "--preflight", *self.pre[2:])
        self.cli(2, "--preflight", *self.pre, *self.post)
        self.cli(2, "--bundle", *self.pre)
        self.cli(2, "--bundle", *self.post)
        self.cli(2, *self.pre)
        self.cli(1, "--preflight", *self.pre[:3], OPTR, *self.pre[4:])
        self.cli(1, "--preflight", *self.pre[:5], "0xFFFFFF00", *self.pre[6:])
        self.cli(1, "--bundle", *self.pre, *self.post[:5], "0xFFFEFF01", *self.post[6:])
        self.pre_log.write_text(OB, encoding="utf8")
        already_set = [*self.pre[:3], OPTR, *self.pre[4:]]
        self.cli(0, "--bundle", *already_set, *self.post)
        self.cli(2, "--bundle", *already_set, "--ob-log", self.pre_log, *self.post[2:])

    def test_reject_c8_evidence(self):
        # A small valid image fits both densities. Check *both* logs and uploads.
        self.pre_log.write_text(OB.replace("0x0 (use", "0x1 (use").replace(
            "128 KBytes", "64 KBytes"), encoding="utf8")
        self.cli(1, "--preflight", *self.pre)
        self.cli(1, *self.base)
        self.pre_log.write_text(OB.replace("0x0 (use", "0x1 (use"), encoding="utf8")
        self.log.write_text(OB.replace("128 KBytes", "64 KBytes"), encoding="utf8")
        self.cli(1, *self.base)
        self.log.write_text(OB, encoding="utf8")
        self.blank.write_bytes(b"\xff" * 65536)
        self.cli(1, "--preflight", *self.pre)
        self.cli(1, *self.base)
        self.blank.write_bytes(b"\xff" * 131072)
        self.read.write_bytes(READBACK[:65536])
        self.cli(1, *self.base)

    def test_cb_flash_boundary(self):
        # Last possible Thumb halfword, first out-of-flash halfword and 1-byte excess.
        for size, reset, code in ((131072, 0x0801FFFF, 0), (131072, 0x08020001, 1),
                                  (131073, 0x08010081, 1)):
            with self.subTest(size=size, reset=hex(reset)):
                data = struct.pack("<II", 0x20008000, reset).ljust(size, b"\x00")
                self.img.write_bytes(data)
                self.read.write_bytes(data)
                pre = [*self.pre[:-1], hashlib.sha256(data).hexdigest()]
                self.cli(code, "--preflight", *pre)
                self.cli(code, "--bundle", *pre, *self.post)

    def test_reject_nonblank_board(self):
        for data in (b"", b"\xff"*131071, b"\xff"*131073, READBACK, b"\xff"*131071+b"\xfe"):
            with self.subTest(size=len(data)):
                self.blank.write_bytes(data)
                self.cli(1, "--preflight", *self.pre)
                self.cli(1, *self.base)

    def test_partial(self):
        self.assertIn("PARTIAL", self.cli(0, "--optr", OPTR))
        self.assertIn("PARTIAL", self.cli(0, "--ob-log", self.log))
        self.cli(0, "--image", self.img, "--sha256", hashlib.sha256(DATA).hexdigest())

    def test_utf16_and_ansi(self):
        self.log.write_bytes(("\x1b[32m" + OB + "\x1b[0m").encode("utf-16"))
        self.cli(0, "--ob-log", self.log)

    def test_all_boot_pairs(self):
        for sw in (0,1):
            for b in (0,1):
                with self.subTest(sw=sw,b=b):
                    value = (int(OPTR, 16) & ~0x0C000000) | (sw << 26) | (b << 27)
                    self.cli(0 if (sw,b)==(0,1) else 1, "--optr", hex(value))

    def test_reject_invalid_log(self):
        for s in ("", "nSWBOOT0=0 nBOOT0=1", OB+OB, OB+"Warning: no target",
                  OB+"Error: timeout", OB+"nBOOT0 : 0x1", OB.replace("0x1 (nBOOT","0x1Z (nBOOT"),
                  OB.replace("nSWBOOT0","other"), OB.replace("0x0 (use","0x0 junk (use"),
                  OB+"-ob nBOOT0=1", OB.replace("NRST_MODE","xxx")):
            with self.subTest(log=s[-35:]):
                self.log.write_text(s, encoding="utf8")
                self.cli(2, "--ob-log", self.log)

    def test_reject_bad_profile(self):
        for src, dst in (("128 KBytes","64 KBytes"), ("0x468","0x469"), ("0xAA","0xCC"),
                         ("MODE  : 0x3","MODE  : 0x2"), ("LOCK  : 0x0","LOCK  : 0x1"),
                         ("0x0 (use","0x1 (use"), ("0x1 (nBOOT","0x0 (nBOOT")):
            with self.subTest(change=src):
                self.log.write_text(OB.replace(src,dst), encoding="utf8")
                self.cli(1, "--ob-log", self.log)

    def test_reject_incomplete_and_bad_words(self):
        self.cli(2)
        self.cli(2, "--bundle", "--optr", OPTR)
        self.cli(2, "--image", self.img)
        self.cli(2, "--optr", OPTR, "--readback", self.read)
        self.cli(2, "--ob-log", str(self.log)+".missing")
        for value in ("0x8000000", "0xFFF000000", "0xFBEFF8AZ", "-1", "0x0", "FBEFF8AA"):
            with self.subTest(optr=value):
                self.cli(2, "--optr", value)
        for value in ("0x00000000", "0xFFFFFFFF", "0xFBEFF8CC", "0xEBEFF8AA"):
            self.cli(1, "--optr", value)

    def test_reject_option_mismatch(self):
        self.cli(1, "--optr", OPTR, "--sec1r", "0xFFFFFF00")
        self.cli(1, "--optr", OPTR, "--before-optr", "0xFFEEF8AA")
        self.cli(1, "--optr", "0xFB6FF8AA", "--ob-log", self.log)

    def test_reject_bad_image(self):
        for data in (b"", DATA+b"\x00"*131072, b"\x00"*128, DATA[:4]+struct.pack("<I",0x08000080)+DATA[8:],
                     DATA[:4]+struct.pack("<I",0x08080081)+DATA[8:], DATA[:128]+b"\xff\xff"):
            with self.subTest(size=len(data)):
                self.img.write_bytes(data)
                self.cli(1, "--image", self.img, "--sha256", hashlib.sha256(data).hexdigest())

    def test_reject_readback_or_digest_mismatch(self):
        self.cli(1, "--image", self.img, "--sha256", "0"*64)
        self.cli(2, *self.base[:-1], self.img)
        for data in (DATA, READBACK[:-1]+b"X", b"X"+READBACK[1:]):
            with self.subTest(size=len(data)):
                self.read.write_bytes(data)
                self.cli(1, *self.base)


if __name__ == "__main__":
    unittest.main(verbosity=2)
