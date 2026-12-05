"""Verify the selected stock ROM and record exact revision differences.

Run from any directory with Python 3. This does not patch or generate firmware.
The old source archive remains a reference until a revision-02 rebuild is verified.
"""

import hashlib
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def main():
    manifest = json.loads((ROOT / "firmware-baseline.json").read_text())
    selected = (ROOT / manifest["rom"]).read_bytes()
    digest = hashlib.sha256(selected).hexdigest()
    if len(selected) != manifest["size_bytes"] or digest != manifest["sha256"]:
        raise SystemExit("Baseline verification failed: revision-02 ROM differs from the pinned image")

    previous = (ROOT / "upstream/1581-rom.318045-01.bin").read_bytes()
    if len(previous) != len(selected):
        raise SystemExit("Reference ROM sizes differ")
    ranges = []
    offset = 0
    while offset < len(selected):
        if previous[offset] == selected[offset]:
            offset += 1
            continue
        start = offset
        while offset < len(selected) and previous[offset] != selected[offset]:
            offset += 1
        ranges.append({
            "cpu_start": f"${manifest['load_address'] + start:04X}",
            "cpu_end_inclusive": f"${manifest['load_address'] + offset - 1:04X}",
            "file_offset": start,
            "rev01": previous[start:offset].hex(" "),
            "rev02": selected[start:offset].hex(" "),
        })
    report = {
        "baseline_revision": manifest["revision"],
        "baseline_verified": True,
        "baseline_sha256": digest,
        "reference_sha256": hashlib.sha256(previous).hexdigest(),
        "changed_bytes": sum(x != y for x, y in zip(previous, selected)),
        "ranges": ranges,
        "observations": [
            {
                "address": "$AF8B",
                "rev01_instruction": "BNE $AFC7",
                "rev02_instruction": "BNE $AF8D",
                "effect": "The checksum-test branch now lands on the following instruction; the ROM-checksum error path is bypassed here.",
            },
            {
                "address": "$C160",
                "rev01_instruction": "JMP ($0048)",
                "rev02_instruction": "JMP $C5AF",
                "effect": "The new target executes SEI followed by JMP ($0048), disabling maskable interrupts before indirect dispatch.",
            },
        ],
        "status": "Binary audit only; no HD implementation or hardware validation",
    }
    destination = ROOT / "analysis/revision-02-audit.json"
    destination.parent.mkdir(exist_ok=True)
    destination.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"Verified {manifest['revision']}: {len(selected)} bytes, SHA-256 {digest}")
    print(f"Revision 01 comparison: {report['changed_bytes']} changed bytes in {len(ranges)} ranges")
    print(f"Report: {destination}")


if __name__ == "__main__":
    main()
