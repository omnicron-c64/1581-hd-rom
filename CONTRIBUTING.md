# Contributing

This is an experimental firmware project. Changes should retain the exact
stock revision-02 rebuild check and document effects on DD compatibility.

Before submitting a change:

```text
python -m pip install -r requirements.txt
python tools/check_firmware.py
python tools/package_eprom.py
```

Add a meaningful CPU/model test for changes to geometry, allocation, controller
jobs, error recovery, or memory ownership. Preserve the archived upstream files.
Generated ROMs, package files, and symbol maps belong in build artifacts and
releases rather than source commits.

For a hardware report, include the ROM SHA-256, controller marking, board
revision, mechanism marking and jumper configuration, media, commands used,
expected/actual behavior, and data-checksum results. Do not report a simulator
result as physical hardware validation. See [Testing](docs/TESTING.md).

Changing `VERSION` on `main` triggers the prerelease workflow. A maintainer
should update the matching `release-notes/<version>.md` file in the same change.
The workflow only accepts explicit `vX.Y.Z-alpha.N` prerelease versions.
