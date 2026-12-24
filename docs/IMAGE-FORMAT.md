# The .d8h disk image

A `.d8h` file holds one 3H disk, as [FORMAT.md](FORMAT.md) describes it. It is
to HD disks what a `.d81` is to DD disks.

- Exactly 1,638,400 bytes. No header, no error bytes, no compression.
- All 256-byte DOS blocks in order: track 1 sector 0 to 79, then track 2, up
  to track 80 sector 79.

```text
offset of block T/S = ((T - 1) * 80 + S) * 256      T = 1-80, S = 0-79
```

A physical 512-byte sector holds two consecutive blocks, so the file is also
the physical sectors in order:

```text
offset of a sector = ((cylinder * 2 + head) * 20 + sector - 1) * 512
                     cylinder = 0-79, head = 0-1, sector = 1-20
```

`head` is the side number in the sector's ID field.

## Recognizing one

The size alone tells it apart from a `.d81` (819,200 bytes, or 822,400 with
error bytes). For a formatted disk, check also the header at offset `0xC3000`
(track 40 sector 0): `28 05 48` hex, and `3H` at `0xC3019`. An unformatted
image may hold anything there; a drive should accept it, so that it can be
formatted.

## Useful offsets

| Offset | Block | Contents |
|---|---|---|
| `0xC3000` | 40/0 | Header: disk name at +4 (16 bytes, padded with `A0`), ID at +22, `3H` at +25 |
| `0xC3100` | 40/1 | BAM, tracks 1-20 |
| `0xC3200` | 40/2 | BAM, tracks 21-40 |
| `0xC3300` | 40/3 | BAM, tracks 41-60 |
| `0xC3400` | 40/4 | BAM, tracks 61-80 |
| `0xC3500` | 40/5 | First directory block |

Directory entries and file chains are as on a 1581: eight entries of 32 bytes
in a block, and two link bytes at the start of each file block. In the last
block of a chain the first link byte is 0 and the second is the index of the
last byte used.

## Notes for emulators

- A side is 20 sectors in 12,500 byte cells of 32 us, so the disk turns at
  150 RPM. The controller and its clock are those of a DD drive.
- Before it formats, the ROM measures the index period and wants about 400 ms.
- The ROM starts in DD mode after every reset, and must get `U0>H` before it
  can read the disk. An emulator may send that by itself.

An empty image from `tools/d8h.py new` is byte for byte what the ROM's `N0:`
command writes; a test compares the two.
