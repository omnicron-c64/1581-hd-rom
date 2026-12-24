"""Create, inspect and fill .d8h images: the 1581 HD ROM's 3H disks as files.

The layout is described in docs/IMAGE-FORMAT.md. Needs Python 3.10+ only.

  python tools/d8h.py new disk.d8h --name "MY DISK" --id 42
  python tools/d8h.py dir disk.d8h
  python tools/d8h.py add disk.d8h game.prg [--as "GAME"] [--type SEQ]
  python tools/d8h.py extract disk.d8h "GAME" game.prg
  python tools/d8h.py from-d81 old.d81 new.d8h
  python tools/d8h.py check disk.d8h
"""
import argparse
import sys
from pathlib import Path

TYPES = ("DEL", "SEQ", "PRG", "USR", "REL", "CBM")
PAD = 0xA0
DATA = 254  # payload bytes in a 256-byte block


class ImageError(Exception):
    pass


def petscii(text, length=None):
    """ASCII to PETSCII as the C64 types it: letters become unshifted."""
    raw = bytes(ord(c) if 32 <= ord(c) <= 95 else ord("?") for c in text.upper())
    if length is None:
        return raw
    if len(raw) > length:
        raise ImageError(f"{text!r} is longer than {length} characters")
    return raw.ljust(length, bytes([PAD]))


def ascii_name(raw):
    out = ""
    for c in raw:
        if c == PAD:
            break
        out += chr(c) if 32 <= c <= 95 else chr(c - 96) if 0xC1 <= c <= 0xDA else "?"
    return out


class Image:
    """A 1581 volume. Subclasses give the geometry; data is a bytearray."""
    sectors = 80        # 256-byte blocks per track
    first_dir = 5       # first directory sector on track 40
    bam_tracks = 20     # tracks per BAM sector
    version = ord("H")
    tracks = 80
    dir_track = 40

    def __init__(self, data):
        size = self.tracks * self.sectors * 256
        if len(data) != size:
            raise ImageError(f"expected {size} bytes, got {len(data)}")
        self.data = bytearray(data)
        if self.block(40, 0)[2] != self.version:
            raise ImageError(f"not a 3{chr(self.version)} disk (unformatted, or another format)")

    # blocks
    def offset(self, track, sector):
        if not (1 <= track <= self.tracks and 0 <= sector < self.sectors):
            raise ImageError(f"illegal block {track}/{sector}")
        return ((track - 1) * self.sectors + sector) * 256

    def block(self, track, sector):
        at = self.offset(track, sector)
        return self.data[at:at + 256]

    def write(self, track, sector, content):
        at = self.offset(track, sector)
        self.data[at:at + 256] = bytes(content).ljust(256, b"\0")

    # block availability map
    def _entry(self, track):
        width = 1 + self.sectors // 8
        return (self.offset(self.dir_track, 1 + (track - 1) // self.bam_tracks)
                + 16 + width * ((track - 1) % self.bam_tracks))

    def is_free(self, track, sector):
        self.offset(track, sector)
        return bool(self.data[self._entry(track) + 1 + sector // 8] >> (sector % 8) & 1)

    def allocate(self, track, sector):
        if not self.is_free(track, sector):
            raise ImageError(f"block {track}/{sector} is already used")
        entry = self._entry(track)
        self.data[entry + 1 + sector // 8] &= ~(1 << (sector % 8)) & 0xFF
        self.data[entry] -= 1

    def free_blocks(self):
        """Free blocks as the DOS counts them: without the directory track."""
        return sum(self.data[self._entry(t)] for t in range(1, self.tracks + 1) if t != self.dir_track)

    def _next_free(self):
        # Near the directory first, as short seeks are fast.
        for track in sorted(range(1, self.tracks + 1), key=lambda t: (abs(t - self.dir_track), t)):
            if track != self.dir_track:
                for sector in range(self.sectors):
                    if self.is_free(track, sector):
                        yield track, sector

    # directory
    @property
    def name(self):
        return ascii_name(self.block(40, 0)[4:20])

    @property
    def disk_id(self):
        return ascii_name(self.block(40, 0)[22:24])

    def _dir_blocks(self):
        track, sector, seen = self.dir_track, self.first_dir, set()
        while track:
            if (track, sector) in seen:
                raise ImageError("the directory loops")
            seen.add((track, sector))
            yield track, sector
            track, sector = self.block(track, sector)[:2]

    def entries(self):
        for track, sector in self._dir_blocks():
            block = self.block(track, sector)
            for slot in range(0, 256, 32):
                e = block[slot + 2:slot + 32]
                if e[0]:
                    yield {"type": e[0] & 7, "closed": bool(e[0] & 0x80), "locked": bool(e[0] & 0x40),
                           "start": (e[1], e[2]), "raw_name": bytes(e[3:19]), "name": ascii_name(e[3:19]),
                           "side": (e[19], e[20]), "blocks": e[28] | e[29] << 8}

    def chain(self, start):
        """Yield (track, sector, payload) of a file."""
        track, sector = start
        seen = set()
        while track:
            if (track, sector) in seen:
                raise ImageError(f"the file loops at {track}/{sector}")
            seen.add((track, sector))
            block = self.block(track, sector)
            yield track, sector, bytes(block[2:]) if block[0] else bytes(block[2:block[1] + 1])
            track, sector = block[0], block[1]

    def find(self, name):
        wanted = petscii(name, 16)
        for entry in self.entries():
            if entry["raw_name"] == wanted:
                return entry
        raise ImageError(f"{name!r} is not on this disk")

    def extract(self, entry):
        if entry["type"] not in (1, 2, 3):
            raise ImageError(f"{TYPES[entry['type']] if entry['type'] < 6 else '?'} entries cannot be extracted")
        return b"".join(payload for _, _, payload in self.chain(entry["start"]))

    def add(self, raw_name, content, file_type=2):
        if file_type not in (1, 2, 3):
            raise ImageError("only SEQ, PRG and USR files can be added")
        if any(e["raw_name"] == raw_name for e in self.entries()):
            raise ImageError(f"{ascii_name(raw_name)!r} is already on this disk")
        parts = [content[i:i + DATA] for i in range(0, len(content), DATA)] or [b"\r"]
        free = self._next_free()
        blocks = [b for b, _ in zip(free, parts)]
        if len(blocks) < len(parts):
            raise ImageError(f"disk full: {len(parts)} blocks needed, {len(blocks)} free")
        slot = self._free_slot()
        for i, ((track, sector), part) in enumerate(zip(blocks, parts)):
            self.allocate(track, sector)
            link = blocks[i + 1] if i + 1 < len(blocks) else (0, len(part) + 1)
            self.write(track, sector, bytes(link) + part)
        entry = bytearray(30)
        entry[0] = 0x80 | file_type
        entry[1:3] = bytes(blocks[0])
        entry[3:19] = raw_name
        entry[28:30] = len(blocks).to_bytes(2, "little")
        self.data[slot:slot + 30] = entry

    def _free_slot(self):
        last = None
        for track, sector in self._dir_blocks():
            last = track, sector
            for slot in range(0, 256, 32):
                if not self.block(track, sector)[slot + 2]:
                    return self.offset(track, sector) + slot + 2
        for sector in range(self.first_dir, self.sectors):
            if self.is_free(self.dir_track, sector):
                self.allocate(self.dir_track, sector)
                self.write(self.dir_track, sector, b"\0\xff")
                at = self.offset(*last)
                self.data[at:at + 2] = bytes((self.dir_track, sector))
                return self.offset(self.dir_track, sector) + 2
        raise ImageError("the directory is full")

    def check(self):
        """Return a list of problems: broken chains, shared or lost blocks."""
        problems, used = [], {}

        def claim(track, sector, owner):
            if (track, sector) in used:
                problems.append(f"{track}/{sector} belongs to {used[track, sector]} and {owner}")
            used[track, sector] = owner

        for sector in range(self.first_dir):
            claim(self.dir_track, sector, "the system blocks")
        partitions = False
        try:
            for track, sector in self._dir_blocks():
                claim(track, sector, "the directory")
            for entry in self.entries():
                if entry["type"] == 5:
                    partitions = True
                    continue
                count = 0
                for start in (entry["start"], entry["side"] if entry["type"] == 4 else (0, 0)):
                    for track, sector, _ in self.chain(start):
                        claim(track, sector, repr(entry["name"]))
                        count += 1
                if entry["type"] != 4 and count != entry["blocks"]:
                    problems.append(f"{entry['name']!r}: {count} blocks, the directory says {entry['blocks']}")
        except ImageError as error:
            return problems + [str(error)]
        for track in range(1, self.tracks + 1):
            free = [self.is_free(track, s) for s in range(self.sectors)]
            if sum(free) != self.data[self._entry(track)]:
                problems.append(f"track {track}: the free count is wrong")
            for sector, is_free in enumerate(free):
                if is_free and (track, sector) in used:
                    problems.append(f"{track}/{sector} is used by {used[track, sector]} but marked free")
                elif not is_free and (track, sector) not in used and not partitions:
                    problems.append(f"{track}/{sector} is marked used but belongs to nothing")
        return problems


class D8H(Image):
    @classmethod
    def blank(cls, name="", disk_id="HD"):
        """An empty disk, byte for byte as the ROM's N0: command leaves it."""
        image = cls.__new__(cls)
        image.data = bytearray(cls.tracks * cls.sectors * 256)
        disk_id = petscii(disk_id, 2)
        header = bytearray(b"\x28\x05H\0" + petscii(name, 16) + b"\xa0\xa0" + disk_id + b"\xa03H\xa0\xa0")
        image.write(40, 0, header)
        for n in range(1, 5):
            link = (40, n + 1) if n < 4 else (0, 0xFF)
            bam = bytearray(bytes(link) + bytes([cls.version, cls.version ^ 0xFF]) + disk_id + b"\xc0").ljust(16, b"\0")
            bam += (bytes([cls.sectors]) + b"\xff" * (cls.sectors // 8)) * cls.bam_tracks
            image.write(40, n, bam)
        for sector in range(cls.first_dir + 1):
            image.allocate(40, sector)
        image.write(40, cls.first_dir, b"\0\xff")
        return image


class D81(Image):
    """A standard 819,200-byte .d81, for reading."""
    sectors, first_dir, bam_tracks, version = 40, 3, 40, ord("D")


def load(path, kind=D8H):
    return kind(Path(path).read_bytes())


def directory(image):
    lines = [f'0    "{image.name:<16}" {image.disk_id} 3{chr(image.version)}']
    for e in image.entries():
        kind = TYPES[e["type"]] if e["type"] < 6 else "???"
        quoted = '"' + e["name"] + '"'
        lines.append(f"{e['blocks']:<5}{quoted:<18}{' ' if e['closed'] else '*'}{kind}{'<' if e['locked'] else ''}")
    return "\n".join(lines + [f"{image.free_blocks()} BLOCKS FREE."])


def main(arguments=None):
    parser = argparse.ArgumentParser(description="Work with 1581 HD (.d8h) disk images.")
    commands = parser.add_subparsers(dest="command", required=True)
    p = commands.add_parser("new", help="make an empty image")
    p.add_argument("image"); p.add_argument("--name", default=""); p.add_argument("--id", default="HD")
    p = commands.add_parser("dir", help="show the directory")
    p.add_argument("image")
    p = commands.add_parser("add", help="put a file on the disk")
    p.add_argument("image"); p.add_argument("file"); p.add_argument("--as", dest="name")
    p.add_argument("--type", choices=TYPES[1:4], default="PRG")
    p = commands.add_parser("extract", help="copy a file from the disk")
    p.add_argument("image"); p.add_argument("name"); p.add_argument("file")
    p = commands.add_parser("from-d81", help="copy all files of a .d81 to a new .d8h")
    p.add_argument("d81"); p.add_argument("image")
    p = commands.add_parser("check", help="check files and block map")
    p.add_argument("image")
    a = parser.parse_args(arguments)
    try:
        if a.command in ("new", "from-d81") and Path(a.image).exists():
            raise ImageError(f"{a.image} exists already")
        if a.command == "extract" and Path(a.file).exists():
            raise ImageError(f"{a.file} exists already")
        if a.command == "new":
            Path(a.image).write_bytes(D8H.blank(a.name, a.id).data)
        elif a.command == "dir":
            print(directory(load(a.image)))
        elif a.command == "add":
            image = load(a.image)
            image.add(petscii(a.name or Path(a.file).stem[:16], 16), Path(a.file).read_bytes(), TYPES.index(a.type))
            Path(a.image).write_bytes(image.data)
        elif a.command == "extract":
            image = load(a.image)
            Path(a.file).write_bytes(image.extract(image.find(a.name)))
        elif a.command == "from-d81":
            old = load(a.d81, D81)
            new = D8H.blank(old.name, old.disk_id)
            for entry in old.entries():
                if entry["type"] in (1, 2, 3) and entry["closed"]:
                    new.add(entry["raw_name"], old.extract(entry), entry["type"])
                else:
                    print(f"skipped: {entry['name']!r} (only closed SEQ, PRG and USR files are copied)", file=sys.stderr)
            Path(a.image).write_bytes(new.data)
        elif a.command == "check":
            problems = load(a.image).check()
            print("\n".join(problems) or "no problems found")
            return bool(problems)
    except (ImageError, OSError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
