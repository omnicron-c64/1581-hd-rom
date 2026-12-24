"""Tests of tools/patch_jiffydos.py. They use the stock ROM, which JiffyDOS
leaves unchanged at every place the patch touches; no JiffyDOS code is here."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import build_firmware  # noqa: E402
import patch_jiffydos as pj  # noqa: E402
from legacy_assembler import LegacyAssembler, read_source  # noqa: E402


def rom_sum(rom):
    """The ROM's own power-on sum: add with end-around carry."""
    total = 0
    for value in rom[2:]:
        total += value
        total = (total & 255) + (total >> 8)
    return total


class PatchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.hunks, cls.symbols = pj.changes()
        stock = LegacyAssembler(read_source(build_firmware.sources()))
        cls.stock = bytes(stock.assemble())
        cls.stock_symbols = stock.symbols

    def test_no_stock_routine_moves(self):
        wrapped = {k[:-3] for k in self.symbols if k.endswith("_dd")} & set(self.stock_symbols)
        for name, value in self.stock_symbols.items():
            if not name.startswith("@") and name not in wrapped:
                self.assertEqual(self.symbols[name], value, name)
        self.assertEqual(len(wrapped), 14)
        for name in wrapped - {"bamtrk"}:       # that one starts with a hook
            self.assertEqual(self.symbols[name + "_dd"], self.stock_symbols[name], name)

    def test_stays_out_of_the_jiffydos_code(self):
        for start, old, new in self.hunks:
            self.assertEqual(len(old), len(new))
            address = 0x8000 + start
            self.assertTrue(address + len(new) <= 0xe000 or address >= pj.FREE, hex(address))

    def test_checksum_is_kept(self):
        self.assertEqual(rom_sum(pj.patch(self.stock, self.hunks)), rom_sum(self.stock))

    def test_other_roms_are_refused(self):
        start = self.hunks[0][0]
        wrong = bytearray(self.stock)
        wrong[start] ^= 1
        for rom in (wrong, self.stock[:-1], self.stock * 2):
            with self.assertRaises(pj.PatchError):
                pj.patch(rom, self.hunks)

    def test_ips_gives_the_same_rom(self):
        data, rom, at = pj.ips(self.hunks), bytearray(self.stock), 5
        self.assertEqual(data[:5], b"PATCH")
        while data[at:at + 3] != b"EOF":
            start, length = int.from_bytes(data[at:at + 3], "big"), int.from_bytes(data[at + 3:at + 5], "big")
            rom[start:start + length] = data[at + 5:at + 5 + length]
            at += 5 + length
        self.assertEqual(bytes(rom), pj.patch(self.stock, self.hunks))


if __name__ == "__main__":
    unittest.main()
