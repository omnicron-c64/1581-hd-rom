"""Compare a complete programmer readback with the selected raw ROM image."""
import argparse
import hashlib
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("readback", type=Path)
    parser.add_argument("--image", type=Path, required=True)
    args = parser.parse_args()
    expected = args.image.read_bytes()
    actual = args.readback.read_bytes()
    if len(actual) != len(expected):
        raise SystemExit(f"FAIL: readback has {len(actual)} bytes; expected {len(expected)}")
    for address, (want, got) in enumerate(zip(expected, actual)):
        if want != got:
            raise SystemExit(f"FAIL at chip address ${address:04X}: expected ${want:02X}, read ${got:02X}")
    print(f"PASS: all {len(expected)} programmed bytes match; SHA-256 {hashlib.sha256(actual).hexdigest()}")


if __name__ == "__main__":
    main()
