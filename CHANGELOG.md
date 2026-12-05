# Changelog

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
