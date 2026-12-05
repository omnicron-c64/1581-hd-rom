# Programming an EPROM

Download the assets from the project's [prereleases](https://github.com/omnicron-c64/1581-hd-rom/releases).
The ROM is a software-tested prototype and has not been validated on physical
1581/FZ-357A hardware. Keep the original ROM available for recovery.

| Image | Size | Intended use |
|---|---:|---|
| `1581-HD-REV02-27C256-32K.bin` | 32,768 bytes | Suitable 27256/27C256 replacement |
| `1581-HD-REV02-MIRRORED-64K.bin` | 65,536 bytes | Electrically compatible larger-chip setup |
| `STOCK-318045-02-32K.bin` | 32,768 bytes | Unmodified revision-02 recovery image |

The 64 KiB image repeats the same firmware in both halves. It addresses bank
selection only; it does not establish pin or voltage compatibility for a chip.

## Programmer settings

Select the exact part number printed on the chip. Use that device profile's
programming algorithm and voltage. Erase or blank-check as required by that
specific device, program, and run the programmer's Verify operation.

Both files are **raw binaries without a PRG load-address header**. Load at
programmer **buffer offset `$0000`**. Program `$0000-$7FFF` for the 32 KiB image
or `$0000-$FFFF` for the mirrored 64 KiB image. The drive's CPU address `$8000`
is not a programmer buffer offset.

Check `SHA256SUMS.txt` before programming. For example, on PowerShell:

```powershell
Get-FileHash .\1581-HD-REV02-27C256-32K.bin -Algorithm SHA256
```

Then read the complete programmed chip back to a file and compare it with the
image selected for that chip:

```text
python tools/verify_eprom.py readback.bin --image eprom/1581-HD-REV02-27C256-32K.bin
```

The tool requires identical sizes and reports the first differing chip address.
Comparing the supplied image with itself is not a programmed-chip verification.

## First use

Reset defaults to DD. Close files, select `U0>H` for HD or `U0>D` for DD on
command channel 15, then initialize the matching disk. The mode is manual.
See the README's BASIC examples and [hardware test plan](TESTING.md).

HD formatting checks for the approximately 400 ms index period expected from
the FZ-357A in HD operation. This check and all electrical/mechanical details
still require validation on the actual board.
