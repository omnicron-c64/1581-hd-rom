"""Build first, run the CPU tests, and save a machine-readable result."""
import hashlib
import json
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    subprocess.run([sys.executable, str(ROOT / "tools/build_firmware.py")], cwd=ROOT, check=True)
    suite = unittest.defaultTestLoader.discover(str(ROOT / "tests"))
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    rom = ROOT / "build/1581-318045-02-hd-experimental.bin"
    report = {
        "rom_sha256": hashlib.sha256(rom.read_bytes()).hexdigest(),
        "tests_run": result.testsRun,
        "passed": result.wasSuccessful(),
        "failures": [{"test": test.id(), "traceback": trace} for test, trace in result.failures],
        "errors": [{"test": test.id(), "traceback": trace} for test, trace in result.errors],
        "environment": "py65 6502 CPU with synthetic WD177x sectors and stubbed seeks",
        "hardware_validated": False,
    }
    (ROOT / "build/test-report.json").write_text(json.dumps(report, indent=2)+"\n")
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    sys.exit(main())
