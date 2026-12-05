# Historical inputs

Source: https://www.zimmers.net/anonftp/pub/cbm/firmware/drives/new/1581/

- `1581.zip`: original source archive, identifying itself as 318045-01.
- `source/`: archive contents extracted with legacy ZIP support (implode/shrink).
- `1581-rom.318045-01.bin`: stock 32 KiB revision-01 reference.
- `1581-rom.318045-02.bin`: stock 32 KiB revision-02 baseline.

These inputs are preserved unchanged. Build-time transformations live in
`tools/build_firmware.py`; generated complete source trees go under `build/`.
The historical source uses eight-character DOS filenames, including
`SIGNATUR.SRC`. No separate native ASM executable is included or required.

See the root `NOTICE.md` for provenance and licensing status.
