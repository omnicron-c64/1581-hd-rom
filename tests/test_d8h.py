"""Tests of tools/d8h.py, also against a disk the ROM's own code wrote."""
import random
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "tests")]
import d8h  # noqa: E402


def noise(length, seed=1):
    return random.Random(seed).randbytes(length)


class ImageTests(unittest.TestCase):
    def test_blank(self):
        image = d8h.D8H.blank("HDTEST", "42")
        self.assertEqual(len(image.data), 1638400)
        self.assertEqual(image.free_blocks(), 6320)
        self.assertEqual(image.check(), [])
        self.assertEqual(d8h.directory(image), '0    "HDTEST          " 42 3H\n6320 BLOCKS FREE.')

    def test_blank_matches_the_roms_new_command(self):
        from test_firmware import SYMBOLS, Machine
        m = Machine()
        m.initialize_dos()

        def format_media():
            m.memory.disk = {(t, h, n): bytes(512) for t in range(80)
                             for h in range(2) for n in range(1, 21)}
            m.rts()
        m.command("U0>H\r")
        m.command("N0:HDTEST,42\r", {SYMBOLS["format"]: format_media})
        written = b"".join(m.memory.disk[t, h, n] for t in range(80)
                           for h in range(2) for n in range(1, 21))
        self.assertEqual(written, bytes(d8h.D8H.blank("HDTEST", "42").data))

    def test_files_of_all_sizes(self):
        image = d8h.D8H.blank()
        files = {f"FILE {n}": noise(n, n) for n in (1, 253, 254, 255, 508, 509, 5000)}
        for name, content in files.items():
            image.add(d8h.petscii(name, 16), content)
        self.assertEqual({e["name"]: image.extract(e) for e in image.entries()}, files)
        self.assertEqual(image.check(), [])

    def test_more_than_a_dd_disk_and_disk_full(self):
        image = d8h.D8H.blank()
        for n in range(3):
            image.add(d8h.petscii(f"BIG {n}", 16), noise(400000, n))
        before = bytes(image.data)
        with self.assertRaises(d8h.ImageError):
            image.add(d8h.petscii("TOO BIG", 16), bytes(500000))
        self.assertEqual(bytes(image.data), before)
        self.assertEqual(image.check(), [])
        self.assertEqual(image.extract(image.find("BIG 2")), noise(400000, 2))

    def test_directory_grows_over_several_blocks(self):
        image = d8h.D8H.blank()
        for n in range(100):
            image.add(d8h.petscii(f"F{n}", 16), bytes([n]))
        self.assertEqual([e["name"] for e in image.entries()], [f"F{n}" for n in range(100)])
        self.assertEqual(image.check(), [])
        with self.assertRaises(d8h.ImageError):
            image.add(d8h.petscii("F5", 16), b"x")

    def test_check_finds_damage(self):
        image = d8h.D8H.blank()
        image.add(d8h.petscii("A", 16), noise(1000))
        entry = image._entry(image.find("A")["start"][0])
        image.data[entry + 1] |= 1
        self.assertTrue(image.check())

    def test_wrong_files_are_refused(self):
        for content in (b"", bytes(819200), bytes(1638400)):
            with self.assertRaises(d8h.ImageError):
                d8h.D8H(content)

    def test_command_line(self):
        with tempfile.TemporaryDirectory() as folder:
            p = Path(folder)
            (p / "in.prg").write_bytes(noise(3000))
            image = str(p / "a.d8h")
            self.assertEqual(d8h.main(["new", image, "--name", "x"]), 0)
            self.assertEqual(d8h.main(["add", image, str(p / "in.prg"), "--as", "prog"]), 0)
            self.assertEqual(d8h.main(["extract", image, "PROG", str(p / "out.prg")]), 0)
            self.assertEqual((p / "out.prg").read_bytes(), noise(3000))


if __name__ == "__main__":
    unittest.main()
