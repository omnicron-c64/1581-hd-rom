"""Package the tested build as raw programmer images, with no PRG header."""
import hashlib
import json
import zipfile
from pathlib import Path

import patch_jiffydos

ROOT = Path(__file__).resolve().parents[1]


def main():
    image = (ROOT / "build/1581-318045-02-hd-experimental.bin").read_bytes()
    digest = hashlib.sha256(image).hexdigest()
    test = json.loads((ROOT / "build/test-report.json").read_text())
    if len(image) != 32768:
        raise SystemExit("Expected exactly 32,768 ROM bytes")
    if not test["passed"] or test["rom_sha256"] != digest:
        raise SystemExit("This image has no matching passing test report; run tools/check_firmware.py")
    destination = ROOT / "eprom"
    destination.mkdir(exist_ok=True)
    images = {
        "1581-HD-REV02-27C256-32K.bin": image,
        "1581-HD-REV02-MIRRORED-64K.bin": image + image,
    }
    for name, data in images.items():
        (destination / name).write_bytes(data)
    checksums = "".join(f"{hashlib.sha256(data).hexdigest()}  {name}\n" for name, data in images.items())
    (destination / "SHA256SUMS.txt").write_text(checksums, encoding="ascii")
    instructions = """COMMODORE 1581 HD - REVISION 02 BASE - EXPERIMENTAL EPROM IMAGES

These are raw binary programmer images. There is no two-byte PRG header.
The firmware has passed CPU/model tests, but has NOT been tested on physical
1581/FZ-357A hardware. This is a bench-test build.

32 KiB image: 1581-HD-REV02-27C256-32K.bin
  Size: 32768 bytes (256 Kbit).
  For a 27256/27C256 replacement in the 1581 ROM position.
  Load file at programmer BUFFER OFFSET 0000, and program chip addresses
  0000 through 7FFF. The drive maps these bytes to CPU addresses 8000-FFFF;
  do not use buffer offset 8000 when loading the 32 KiB file.

64 KiB image: 1581-HD-REV02-MIRRORED-64K.bin
  Size: 65536 bytes (512 Kbit).
  Contains two identical copies of the 32 KiB firmware.
  Use only if your replacement chip and board wiring support a 64 KiB part.
  Select the exact chip part number in the programmer, load at buffer offset
  0000, and program chip addresses 0000 through FFFF. Both A15 banks contain
  the same firmware. This file does not establish electrical pin compatibility.

Select the EXACT part number printed on the chip in your programmer software.
Let that device profile determine programming voltage and algorithm. Erase or
blank-check as required for that specific device, program, then run VERIFY.
Read the complete programmed chip back to a file for an independent comparison:

  python tools/verify_eprom.py <readback.bin> --image eprom/<chosen-image.bin>

The readback size must match the chosen image (32 KiB or 64 KiB).

The original stock revision-02 image is included as STOCK-318045-02-32K.bin
for recovery. Keep the original physical ROM available as well.

HD mode: send U0>H on command channel 15. DD mode: U0>D. Reset defaults to DD.
Select the correct mode before initializing a disk. Close files before switching.
HD format: N0:HDTEST,42 on expendable HD media; expected 6320 BLOCKS FREE.
Other U0 burst commands are not supported in HD mode.
See the project README.md for complete usage and validation limits.
"""
    (destination / "PROGRAMMING.txt").write_text(instructions, encoding="ascii")
    stock = (ROOT / "upstream/1581-rom.318045-02.bin").read_bytes()
    manifest = json.loads((ROOT / "firmware-baseline.json").read_text())
    if hashlib.sha256(stock).hexdigest() != manifest["sha256"]:
        raise SystemExit("Stock recovery image failed baseline verification")
    stock_name = "STOCK-318045-02-32K.bin"
    (destination / stock_name).write_bytes(stock)
    with (destination / "SHA256SUMS.txt").open("a", encoding="ascii") as output:
        output.write(f"{manifest['sha256']}  {stock_name}\n")
    # Only this project's code; for a user's own JiffyDOS ROM.
    hunks, _ = patch_jiffydos.changes()
    (destination / "JIFFYDOS-1581-6.01-HD.ips").write_bytes(patch_jiffydos.ips(hunks))
    archive = ROOT / "1581-HD-EPROM-experimental.zip"
    with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as package:
        for name in [*images, stock_name, "SHA256SUMS.txt", "PROGRAMMING.txt"]:
            package.write(destination / name, arcname=name)
    # Verify the saved package, including every member's ZIP CRC.
    with zipfile.ZipFile(archive) as package:
        if package.testzip() is not None:
            raise SystemExit("Package integrity check failed")
        for name, data in images.items():
            if package.read(name) != data:
                raise SystemExit(f"Packaged image mismatch: {name}")
    print(f"Programmer package: {archive}")
    print(checksums, end="")


if __name__ == "__main__":
    main()
