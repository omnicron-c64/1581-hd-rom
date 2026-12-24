# Validation status and hardware test plan

## Current status

The alpha.1 image passed **16 local software tests**. The alpha.2 build
passed **22 tests**, including six new write-precompensation
regressions. The alpha.3 build passes **44 tests**. It also ran in an emulated
1581 (6502, WD1772 and a turning HD disk) connected to a real C64: loads, saves
past 800 KB, a full format, directories and resets. These use py65 1.2.0, executing
the assembled 6502 code against a synthetic WD177x sector model. The test suite
uses seek stubs. **No physical 1581, WD1770/WD1772, FZ-357A, or FB-357A hardware
has been tested for this project.** There are no confirmed hardware results yet.

The release includes the exact image's build and test reports. The SHA-256 in
the test report identifies the tested image; a different image needs a new run.

## Software coverage

- Exact stock revision-01 and revision-02 rebuilds.
- Every HD and DD logical track/sector translation.
- Four-page BAM layout, counts, and high-sector allocation/free operations.
- Allocation of 3,300 distinct blocks, exceeding standard DD capacity.
- Four-page BAM I/O through the actual ROM job scheduler, including transient
  CRC recovery and restoration of temporary buffer mapping.
- Sector-half preservation and read-back verification failure handling.
- Write-protection and CRC error handling.
- A 20-sector format stream and subsequent sector verification.
- Approximate 150 RPM, 300 RPM, and missing-index formatting-guard cases.
- BASIC PRINT#-style mode commands, including the trailing carriage return.
- HD and DD DOS NEW command paths. These tests substitute blank synthetic
  media for the physical formatting operation, tested separately.
- Reproduction of the stock revision-02 precompensation selection bug, corrected
  flag polarity for every cylinder in both modes and multiple sector origins,
  preservation of unrelated command bits, and command-byte traces from DD
  cached writes, HD sector writes, and the streaming formatter.

- Regressions for the two fixes after alpha.2: the job number across `rdbam`,
  and a format verify that never waits for the adjacent sector.
- Read-ahead: sector order, sides and tracks, read errors, disk changes, failed
  writes, and 1,500 random reads and writes compared with a model.
- `tools/d8h.py`: its empty image equals what the ROM's NEW command writes,
  files of all sizes, more than 800 KB, a full disk, and damaged block maps.

Run the suite with `python tools/check_firmware.py`. The next sector's read command must
reach the WD177x within the sector gap; if a drive misses it, reading ahead
still works but costs a revolution per sector. Simulation does not test
analog recording, actual DRQ timing, real CRC generation, motor spin-up,
physical stepping, rotation variation, electrical signals, or application
compatibility. The tests are evidence about the implementation, not a claim
that it operates reliably on hardware.

## Bench sequence

Use expendable disks and record the ROM SHA-256 with every result.

1. Record the 1581 board revision, WD chip's complete marking, mechanism model
   and revision, jumper settings, programmer/chip, and supply arrangement.
2. Read the programmed ROM back and compare it with the selected image.
3. Confirm power-on and DD operation. Read existing DD files and test format,
   save/load, directory, scratch, and validate on an expendable DD disk.
4. Select HD mode and format an expendable HD disk. Record command-channel
   status, index period if measured, and the expected 6,320 free blocks.
5. Test both heads and inner/outer cylinders, including sector boundaries
   39/40 and 78/79. Confirm a write preserves its paired sector half.
6. Save/read files larger than 800 KiB, compare length and data checksums,
   then power-cycle, reselect HD, initialize, and compare again.
7. Test write protection, disk changes, DD/HD mode changes, scratch and validate.
8. Check that attempted HD formatting rejects DD-speed and missing-index cases.

Report failures with exact commands, status-channel output, expected and actual
results, and media details. Do not infer a general hardware result from a
single successful directory load. HD U0 burst commands are currently unsupported.
