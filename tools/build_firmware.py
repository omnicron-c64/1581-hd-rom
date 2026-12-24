"""Build verified stock revision 02 and the experimental HD derivative."""
import binascii
import hashlib
import json
from pathlib import Path

from legacy_assembler import LegacyAssembler, read_source

ROOT = Path(__file__).resolve().parents[1]


def replace_once(text, old, new):
    if text.count(old) != 1:
        raise ValueError(f"Expected one source anchor, got {text.count(old)}: {old!r}")
    return text.replace(old, new, 1)


def sources(hd=False, name=None):
    files = {p.name: p.read_text() for p in (ROOT / "upstream/source").glob("*.SRC")}
    files["DSKINT.SRC"] = replace_once(files["DSKINT.SRC"],
        "\tbne  perr2", "\t.byte $d0,$00 ; revision 02 checksum-test bypass")
    files["MCNTL.SRC"] = replace_once(files["MCNTL.SRC"],
        "\tjmp  (ip+2)", "\tjmp  dispatch02")
    files["MROUT.SRC"] = replace_once(files["MROUT.SRC"],
        "\tjmp  okdone\t; done by (mfmctl)",
        "\tjmp  okdone\t; done by (mfmctl)\ndispatch02\n\tsei\n\tjmp (ip+2)")
    if hd:
        # Keep every stock entry point available through an HD/DD wrapper.
        wrappers = {
            "DSKINT.SRC": ["psetdef"],
            "MSUB.SRC": ["trk_in_mem", "precmp"],
            "MROUT.SRC": ["read_ctl", "wrtsd_ctl", "fmtver_ctl", "fmtrk"],
            "FRETS.SRC": ["bamtrk"],
            "BAMUTL.SRC": ["rdbam", "bamout"],
            "MAPIT.SRC": ["newmap", "mapout"],
            "NEWDSK.SRC": ["clrbam"],
            "BLK.SRC": ["user"],
        }
        import re
        for name, labels in wrappers.items():
            for label in labels:
                files[name], count = re.subn(r"(?m)^" + label + r"(?=\s|$)",
                                             label + "_dd", files[name])
                if count != 1:
                    raise ValueError(f"Missing unique label: {name}:{label}")
        files["DSKINT.SRC"] = replace_once(files["DSKINT.SRC"],
            "restore lda  pa", "restore lda #0\n\tsta hd_mode\n\tsta hd_bam_busy\n\tlda pa")
        files["NEWDSK.SRC"] = replace_once(files["NEWDSK.SRC"],
            "\tlda  #sysdirsec", "\tjsr hd_directory_start")
        files["TSTFND.SRC"] = replace_once(files["TSTFND.SRC"],
            "        ldy  bamsiz", "        jsr hd_bam_width")
        files["FRETS.SRC"] = replace_once(files["FRETS.SRC"],
            "bamtrk_dd  jsr", "bamtrk jmp hd_bam_dispatch\nbamtrk_dd  jsr")
        files["ERPROC.SRC"] = replace_once(files["ERPROC.SRC"],
            "cmder3  jsr  clrcb", "cmder3  jsr hd_bam_abort\n\tjsr clrcb")
        # All U0 commands exposing the stock track cache are rejected in HD
        # mode. Standard IEC and fast-serial DOS operations use regular jobs.
        files["SERLIB.SRC"] = replace_once(files["SERLIB.SRC"],
            "\t.INCLUDE vects", "\t.INCLUDE precomp\n\t.INCLUDE hdsupport\n\t.INCLUDE vects")
        files["PRECOMP.SRC"] = (ROOT / "firmware/precomp.src").read_text()
        files["HDSUPPOR.SRC"] = (ROOT / "firmware/hd-support.src").read_text()
    destination = ROOT / "build" / (name or ("source-hd" if hd else "source-rev02"))
    destination.mkdir(parents=True, exist_ok=True)
    for name, text in files.items():
        (destination / name).write_text(text, encoding="ascii")
    return destination


def build():
    output = ROOT / "build"
    output.mkdir(exist_ok=True)
    # First validate the dialect adapter against the untouched archive.
    original = LegacyAssembler(read_source(ROOT / "upstream/source"))
    if original.assemble() != (ROOT / "upstream/1581-rom.318045-01.bin").read_bytes():
        raise ValueError("Archived-source rebuild does not match revision 01")
    stock = LegacyAssembler(read_source(sources()))
    stock_rom = stock.assemble()
    manifest = json.loads((ROOT / "firmware-baseline.json").read_text())
    if hashlib.sha256(stock_rom).hexdigest() != manifest["sha256"]:
        raise ValueError("Revision 02 rebuild does not match the pinned baseline")
    (output / "1581-rev02-rebuilt.bin").write_bytes(stock_rom)
    print("Stock revision 01 and revision 02 both reproduce byte-for-byte")
    hd = LegacyAssembler(read_source(sources(hd=True)))
    image = bytearray(hd.assemble())
    if hd.symbols["hd_code_end"] >= 0xff00:
        raise ValueError("HD implementation overlaps the fixed ROM vectors")
    # Keep the exported signature routine usable for the modified ROM.
    signature = binascii.crc_hqx(image[2:], 0xffff)
    image[:2] = signature.to_bytes(2, "little")
    destination = output / "1581-318045-02-hd-experimental.bin"
    destination.write_bytes(image)
    (output / "symbols-hd.json").write_text(json.dumps(hd.symbols, indent=2) + "\n")
    (output / "symbols-rev02.json").write_text(json.dumps(stock.symbols, indent=2) + "\n")
    report = {"base": "318045-02", "status": "experimental; hardware validation required",
              "rom_bytes": len(image), "sha256": hashlib.sha256(image).hexdigest(),
              "hd_code_end": f"${hd.symbols['hd_code_end']:04X}",
              "free_before_vectors": 0xff00-hd.symbols["hd_code_end"]}
    (output / "build-report.json").write_text(json.dumps(report, indent=2) + "\n")
    print(f"Experimental HD ROM: {destination} ({len(image)} bytes)")


if __name__ == "__main__":
    build()
