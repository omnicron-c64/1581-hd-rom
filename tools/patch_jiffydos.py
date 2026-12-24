"""Add the HD support to your own copy of the JiffyDOS 1581 ROM.

  python tools/patch_jiffydos.py JiffyDOS_1581.bin JiffyDOS_1581-HD.bin
  python tools/patch_jiffydos.py --ips build/jiffydos-1581-hd.ips

No JiffyDOS code is part of this project. JiffyDOS leaves nearly all of the
stock ROM in place, so the HD code is assembled here for the stock layout: no
stock routine moves, calls are redirected to the HD wrappers, and the wrappers
go into space that JiffyDOS does not use. Only those bytes are changed.
"""
import argparse
import hashlib
import re
import sys
from pathlib import Path

import build_firmware
from build_firmware import ROOT, replace_once
from legacy_assembler import LegacyAssembler, read_source

# JiffyDOS 6.01 for the 1581, 32,768 bytes.
JIFFYDOS_SHA256 = "ed5fd5b75b204c7134b6294584b80cd2b68611393549f68d0b21c5b9d1818525"
FREE = 0xE446           # first byte after the JiffyDOS code
CHECKSUM = 0xFEFE       # keeps the ROM's power-on checksum unchanged


class PatchError(Exception):
    pass


def fixed_layout_source():
    """The HD sources, with every length-changing edit as a same-size hook."""
    folder = build_firmware.sources(hd=True, name="source-jiffydos")

    def edit(name, old, new):
        path = folder / name
        path.write_text(replace_once(path.read_text(encoding="ascii"), old, new), encoding="ascii")

    edit("DSKINT.SRC", "restore lda #0\n\tsta hd_mode\n\tsta hd_bam_busy\n\tlda pa", "restore jsr hd_fixed_restore")
    edit("NEWDSK.SRC", "\tjsr hd_directory_start\n    \tsta  dirst", "\tjsr hd_fixed_directory\n\tnop\n\tnop")
    edit("FRETS.SRC", "bamtrk jmp hd_bam_dispatch\nbamtrk_dd  jsr  setbp2", "bamtrk jmp hd_bam_dispatch\nhd_fixed_bamtrk")
    edit("ERPROC.SRC", "cmder3  jsr hd_bam_abort\n\tjsr clrcb", "cmder3  jsr hd_fixed_error")
    # The stock text after the patches (its copyright notice) stays in place.
    edit("SERLIB.SRC", "\t.INCLUDE precomp\n\t.INCLUDE hdsupport\n",
         f"hd_fixed_resume\n*=${FREE:04x}\n\t.INCLUDE precomp\n\t.INCLUDE hdsupport\n*=hd_fixed_resume\n")
    path = folder / "HDSUPPOR.SRC"
    path.write_text(replace_once(path.read_text(encoding="ascii"), "\nhd_code_end\n", """
; Hooks of the same size as the stock instructions they replace.
hd_fixed_restore
    lda #0
    sta hd_mode
    sta hd_bam_busy
    lda pa
    rts
hd_fixed_directory
    jsr hd_directory_start
    sta dirst
    rts
hd_fixed_error
    jsr hd_bam_abort
    jmp clrcb
bamtrk_dd
    jsr setbp2
    jmp hd_fixed_bamtrk

hd_code_end
"""), encoding="ascii")
    return folder


def changes():
    """(offset, stock bytes, new bytes) for all changed places, and the symbols."""
    stock = LegacyAssembler(read_source(build_firmware.sources())).assemble()
    assembler = LegacyAssembler(read_source(fixed_layout_source()))
    image = assembler.assemble()
    if assembler.symbols["hd_code_end"] > CHECKSUM:
        raise PatchError("the HD code does not fit")
    result = []
    for match in re.finditer(rb"\x01+", bytes(a != b for a, b in zip(stock, image))):
        start, end = match.span()
        result.append((start, bytes(stock[start:end]), bytes(image[start:end])))
    # JiffyDOS adds up its ROM at power-on, with end-around carry (modulo 255),
    # and stops if the sum is wrong. An erased byte (255) counts as zero there.
    change = sum(sum(new) - sum(old) for _, old, new in result)
    result.append((CHECKSUM - 0x8000, b"\xff", bytes([-change % 255])))
    return result, assembler.symbols


def patch(rom, hunks):
    """Apply the changes; refuse a ROM whose bytes there are not the expected ones."""
    rom = bytearray(rom)
    if len(rom) != 32768:
        raise PatchError(f"a 1581 ROM has 32,768 bytes, this file has {len(rom)}")
    for start, old, new in hunks:
        found = bytes(rom[start:start + len(old)])
        if found != old:
            raise PatchError(f"unexpected contents at ${0x8000 + start:04X}: not a supported JiffyDOS 1581 ROM")
        rom[start:start + len(new)] = new
    return bytes(rom)


def ips(hunks):
    """The changes as an IPS file, which holds none of the original bytes."""
    out = b"PATCH"
    for start, _, new in hunks:
        if start == 0x454F46:
            raise PatchError("offset cannot be stored in an IPS file")
        out += start.to_bytes(3, "big") + len(new).to_bytes(2, "big") + new
    return out + b"EOF"


def main(arguments=None):
    parser = argparse.ArgumentParser(description="Add 1581 HD support to your own JiffyDOS 1581 ROM.")
    parser.add_argument("rom", nargs="?", help="your JiffyDOS 6.01 1581 ROM (32 KB)")
    parser.add_argument("output", nargs="?", help="the new ROM")
    parser.add_argument("--ips", help="write the changes as an IPS patch file")
    a = parser.parse_args(arguments)
    if bool(a.rom) != bool(a.output) or not (a.rom or a.ips):
        parser.error("give a ROM and an output file, or --ips FILE")
    try:
        if a.output and Path(a.output).exists():
            raise PatchError(f"{a.output} exists already")
        hunks, _ = changes()
        if a.ips:
            Path(a.ips).write_bytes(ips(hunks))
            print(f"IPS patch: {a.ips}, for the ROM with SHA-256 {JIFFYDOS_SHA256}")
        if a.rom:
            rom = Path(a.rom).read_bytes()
            if hashlib.sha256(rom).hexdigest() != JIFFYDOS_SHA256:
                print("warning: this is not the JiffyDOS 6.01 ROM the patch was tested with", file=sys.stderr)
            Path(a.output).write_bytes(patch(rom, hunks))
            print(f"JiffyDOS HD ROM: {a.output}")
    except (PatchError, OSError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
