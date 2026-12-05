# Building and checking the ROM

Use Python 3.10 or later. The only external Python dependency is py65 1.2.0.

```text
git clone https://github.com/omnicron-c64/1581-hd-rom.git
cd 1581-hd-rom
python -m pip install -r requirements.txt
python tools/check_firmware.py
python tools/package_eprom.py
```

The build performs these checks before emitting the derivative:

1. Assemble the untouched historical source and compare all 32,768 bytes with
   the published revision-01 ROM.
2. Apply revision 02's changes at source level and demand an exact match to
   the pinned SHA-256 in `firmware-baseline.json`.
3. Integrate `firmware/hd-support.src`, check that it fits before the fixed
   `$FF00` vector table, and recalculate the exported ROM signature.
4. Execute the generated 6502 code in the CPU/model tests.

`tools/legacy_assembler.py` adapts the limited historical ASM dialect using
py65's opcode table. Exact reproduction of both stock images is its acceptance
check. A separate native assembler is not required.

## Outputs

| Path | Purpose |
|---|---|
| `build/1581-rev02-rebuilt.bin` | Exact stock revision-02 rebuild |
| `build/1581-318045-02-hd-experimental.bin` | Raw 32 KiB HD derivative |
| `build/source-rev02/`, `build/source-hd/` | Generated complete source trees |
| `build/symbols-*.json` | Assembled symbol addresses |
| `build/build-report.json` | Image size, SHA-256, and ROM-space use |
| `build/test-report.json` | Test outcome and hardware-validation disclaimer |
| `eprom/` | Programmer images, checksums, instructions, recovery ROM |
| `1581-HD-EPROM-experimental.zip` | EPROM package |

Packaging requires a passing test report whose SHA-256 matches the image.
Generated files are ignored by Git. Original source inputs are retained in
`upstream/` so a checkout can build without depending on the continued
availability of the historical download site.

## Release workflow

The `Build and publish experimental ROM` workflow runs on a change to `VERSION`
on `main`, or through its manual Run workflow button. It rebuilds, tests, checks
the binaries, and publishes the matching alpha prerelease and assets. It uses
GitHub's repository-scoped workflow token; no personal token is required.

A release must use a new `vX.Y.Z-alpha.N` version and a matching file under
`release-notes/`. Existing releases are not overwritten. Tag creation records
the exact source commit used for the build.
