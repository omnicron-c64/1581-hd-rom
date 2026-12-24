# Changelog

## v0.1.0-alpha.3

- Fix `LOAD"$",8` in HD mode: `rdbam` restored a stale job number when the BAM
  was already in memory, so the disk name came from the wrong buffer and the
  listing broke off after its first line.
- Verify a formatted track in two passes, odd sectors and then even ones. In
  sector order each compare missed the next sector and cost a revolution, so
  a full HD format needed more than 25 minutes in emulation.
- Read ahead in HD mode: up to eight consecutive sectors in one revolution.
  Before, every 256-byte block cost a revolution. "Read sector, no transfer"
  (`$AA`), which the JiffyDOS loader uses, now works in HD mode.
- Define the `.d8h` disk image, see [the image format](docs/IMAGE-FORMAT.md),
  and add `tools/d8h.py` to create, list, fill and check such images.
- Add `tools/patch_jiffydos.py`, which adds the HD support to a user's own
  JiffyDOS 1581 ROM, see [HD support for JiffyDOS](docs/JIFFYDOS.md). Releases
  have the same changes as an IPS patch.
- Add regression tests for the ROM changes and tests for the two new tools.

The alpha.1 and alpha.2 binaries have the two bugs above; use alpha.3.

## v0.1.0-alpha.2

- Correct the inherited WD177x active-low write-precompensation selection in
  both DD and HD operation: disable it on physical cylinders 0-43, enable it
  on cylinders 44-79, and keep all other command bits unchanged.
- Remove the sector-ID subtraction from that policy, eliminating cylinder-0
  underflow and dependence on the first physical sector number.
- Add six regression tests, including stock-bug reproduction and actual
  commands emitted by DD cached writes, HD writes, and the streaming formatter.
- Credit Jim Drew's report, supplied by the project owner, for prompting the
  investigation. See [analysis and sources](docs/PRECOMPENSATION.md).

The correction is included in alpha.2. The historical `v0.1.0-alpha.1` binary
still contains the inherited selection bug. Hardware validation is pending.

## v0.1.0-alpha.1

First experimental release, based on an exact rebuild of Commodore 318045-02.

- One HD volume with 80 cylinders, two sides, and twenty 512-byte sectors per side.
- 6,320 free DOS blocks on a fresh HD volume.
- Four-sector BAM and sector-based read/modify/write within stock 8 KiB RAM.
- Manual `U0>H` and `U0>D` density modes; reset defaults to DD.
- Optional write verification and an index-period check before HD formatting.
- Raw 32 KiB and mirrored 64 KiB EPROM images, checksums, and stock recovery ROM.
- Reproducible stock revision-01 and revision-02 builds and 16 CPU/model tests.

No physical hardware validation has been performed. HD mode does not implement
the stock U0 burst commands or automatic density selection. This release is
for bench testing with expendable media.
