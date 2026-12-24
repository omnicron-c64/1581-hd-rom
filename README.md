# 1581 HD ROM

Experimental high-density floppy firmware for the Commodore 1581, based on
**318045-02** and targeting the Amiga Chinon **FZ-357A** mechanism.

**Status: software-tested prototype; no physical hardware validation yet.**

[Download prereleases](https://github.com/omnicron-c64/1581-hd-rom/releases)
| [Programming a ROM](docs/PROGRAMMING.md)
| [Build instructions](docs/BUILDING.md)
| [Disk format](docs/FORMAT.md)
| [Disk images](docs/IMAGE-FORMAT.md)
| [Testing and hardware results](docs/TESTING.md)

Version `v0.1.0-alpha.3` fixes the HD directory listing and the very slow HD
format of the earlier versions, and reads ahead, which makes loading faster.
See [the changelog](CHANGELOG.md). `v0.1.0-alpha.2` corrected an inherited
write-precompensation selection bug, which `v0.1.0-alpha.1` still has. See [the precompensation analysis](docs/PRECOMPENSATION.md) for the difference
and the remaining hardware-validation limits.

Use the `v0.1.0-alpha.3` prerelease's 32 KiB raw image for a suitable
27256/27C256 replacement, or the mirrored 64 KiB image only with a compatible
larger-chip setup. See the programming guide before choosing an image.

This project adds an experimental single-volume HD format to Commodore ROM
**318045-02**, targeting a Chinon **FZ-357A** mechanism in a stock 1581 controller
board with **8 KiB RAM**. No additional RAM or faster FDC clock is required by
this implementation. Physical compatibility, the mechanism's configuration,
and operation with the installed WD1770/WD1772 still need bench validation.

The output is `build/1581-318045-02-hd-experimental.bin`, a 32,768-byte ROM image.
It has passed the software tests described below. It has **not been tested on a
physical 1581 or FZ-357A** and is not a production firmware release.

## Format and behavior

| Property | DD mode | HD mode |
|---|---:|---:|
| Cylinders / sides | 80 / 2 | 80 / 2 |
| Physical sectors per side | 10 | 20 |
| Physical sector size | 512 bytes | 512 bytes |
| DOS blocks per cylinder | 40 | 80 |
| Total sector capacity | 819,200 bytes | 1,638,400 bytes |
| Fresh volume free blocks | 3,160 | 6,320 |
| Header / directory start | 40/0, 40/3 | 40/0, 40/5 |
| BAM sectors | 40/1–2 | 40/1–4 |
| Format identifier | `D` / `3D` | `H` / `3H` |

This is a new Commodore DOS disk format. It is not an Amiga filesystem or a PC
FAT format. Standard D81 images and software that assumes 40 blocks per cylinder
cannot represent it unchanged. The capacity is sector capacity; files use two
link bytes in each 256-byte DOS block, and the directory cylinder is reserved
from normal file allocation.

HD uses synchronous 512-byte sector I/O, with read/modify/write for a 256-byte
DOS block. Each write preserves the other half of the sector and performs
read-back verification when the DOS verify flag is enabled. Four BAM pages
occupy `$0A00–$0DFF`; the read-ahead window occupies `$0E00–$1DFF`, and
verification uses `$1E00–$1FFF`. The new variables occupy unused bytes
`$02F4–$02FF` after the stock variables. DD mode retains the original track-cache paths.

A read takes up to eight consecutive sectors in one revolution, so the next
fifteen blocks of a file usually need no disk access. Writes go to the disk at
once; nothing is held back.

## Select a mode

Mode selection is **manual**. Reset defaults to DD. Select the correct mode
before mounting a disk of a different density. Close files before switching.
The command does not automatically initialize an inserted disk.

```basic
OPEN 15,8,15
PRINT#15,"U0>H"
PRINT#15,"I0"
CLOSE 15
```

Use `U0>D` to return to DD mode. Replace device 8 if necessary.

To format a **blank HD disk** after installing the experimental ROM:

```basic
OPEN 15,8,15
PRINT#15,"U0>H"
PRINT#15,"N0:HDTEST,42"
INPUT#15,E,E$,T,S
PRINT E;E$;T;S
CLOSE 15
LOAD"$",8
LIST
```

`N0:` formats the inserted disk and replaces its contents. A fresh HD directory
should report **6320 BLOCKS FREE**. Read the command channel status after each
operation when doing bench tests.

Before an HD format, the ROM checks the WD177x index signal for an approximately
400 ms revolution period. Approximately 300–510 ms is accepted; a DD-speed
period of approximately 200 ms and a missing index are rejected. The guard
uses the stock delay routine and CPU timing. Its behavior with real index
pulses must be checked on the actual board; it is not a substitute for testing
the drive's electrical interface.

## Disk images

HD disks can be stored as `.d8h` files: 1,638,400 bytes, all blocks in order,
as a `.d81` does for DD disks. [The image format](docs/IMAGE-FORMAT.md)
describes it. `tools/d8h.py` needs only Python 3.10+:

```text
python tools/d8h.py new disk.d8h --name "MY DISK" --id 42
python tools/d8h.py add disk.d8h game.prg
python tools/d8h.py dir disk.d8h
python tools/d8h.py extract disk.d8h GAME copy.prg
python tools/d8h.py from-d81 old.d81 new.d8h
python tools/d8h.py check disk.d8h
```

## JiffyDOS

If you own the JiffyDOS 1581 ROM, `tools/patch_jiffydos.py` adds the HD support
to it, or use the IPS patch from the release. See [HD support for JiffyDOS](docs/JIFFYDOS.md).

## Compatibility limits

- Standard DOS operations and IEC transfers are the initial target. The normal
  fast-serial byte transport is retained.
- In HD mode, other `U0` burst commands are rejected. This prevents routines
  that expose the original track cache from treating an HD track as a DD track.
  HD burst transfers and the stock burst fast loader are not implemented.
- Programs that upload their own drive code, directly use the stock cache, or
  assume the original BAM layout require adaptation.
- There is no automatic density selection or conversion of existing disks.
- Physical installation, jumper settings, power requirements, and bezel/eject
  alignment have not been validated by this project.

## Build and test

Python 3.10+ and `py65==1.2.0` are required. The tools do not require downloading
or running a native assembler.

```powershell
python -m pip install -r requirements.txt
python tools/check_firmware.py
```

The build first assembles the untouched archived Commodore source and demands
an exact match to the published revision-01 binary. It then applies the known
revision-02 changes to the source and demands an exact match to the pinned
revision-02 SHA-256 in `firmware-baseline.json`. Only then is the HD derivative
built. The ROM signature is recalculated for the derivative; revision 02's
checksum-test bypass and interrupt-masked controller dispatch are preserved.

The authoritative HD additions are in `firmware/hd-support.src`, with the shared
write-precompensation policy in `firmware/precomp.src` and integration
changes in `tools/build_firmware.py`. Generated complete source trees and symbol
maps are placed under `build/`. Keep the files under `upstream/` unchanged.

The test suite executes the generated 6502 machine code. It covers every HD
and DD logical address, BAM layout and allocation beyond DD capacity, four-page
BAM transfers through the actual ROM job scheduler, transient CRC recovery,
sector-half preservation, write protection, write verification, a 20-sector
format stream, the index-period guard, BASIC-style mode commands, and HD/DD
DOS NEW paths. The NEW-path tests substitute already blank media for the
physical format operation, which is tested separately.

The WD177x sector model and seek stubs do not validate analog recording,
real rotation variation, motor spin-up, physical stepping, electrical signals,
or compatibility with existing applications. A passing suite is software
evidence, not hardware certification. Test reports record this distinction.

## Hardware validation still required

With expendable media, confirm DD read/write behavior first, then HD formatting,
power-cycle/remount, and read-back of files larger than 800 KiB. Check both
heads, the innermost cylinders, disk changes, write protection, validate/scratch,
and data checksums. The actual controller marking and FZ-357A revision should
be recorded with those results. No ROM has been loaded onto connected hardware
by these tools.

## References

- [Original Commodore ROMs and source archive](https://www.zimmers.net/anonftp/pub/cbm/firmware/drives/new/1581/)
- [WD1770/WD1772 programming reference](https://www.zimmers.net/anonftp/pub/cbm/documents/chipdata/wd177x/1772.txt)
- [Half-speed HD operation with a stock WD1772 on Acorn hardware](https://github.com/rhalkyard/acorn-hdfloppy)

The archived Commodore sources retain their original copyright notices.
