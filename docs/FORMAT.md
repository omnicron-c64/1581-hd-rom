# Experimental 3H disk format

This is a Commodore DOS format for half-speed HD operation. It is not an Amiga
filesystem or a PC FAT disk. Existing D81 tools need changes before handling it.

## Geometry

- Physical cylinders: 0-79; heads: 0-1.
- Physical sector IDs: 1-20 on each head; each sector contains 512 bytes.
- DOS tracks: 1-80; DOS sectors: 0-79; each DOS block contains 256 bytes.
- Total: 6,400 DOS blocks, or 1,638,400 sector bytes.

For DOS track `T` and sector `S`:

```text
physical cylinder = T - 1
head              = S // 40
physical sector   = ((S % 40) // 2) + 1
half of sector    = S % 2
```

The two halves are consecutive 256-byte blocks in a 512-byte physical sector.
Writing either half reads the existing sector, changes the requested half,
and writes the complete physical sector. Verification reads it back when the
DOS verify flag is enabled.

## Header and directory

The root header is at DOS track 40, sector 0. Its first three bytes are
`40,5,$48`: directory link 40/5 and format identifier ASCII `H`. The displayed
DOS type is `3H`. The disk-name and disk-ID fields retain their stock offsets.

BAM sectors occupy 40/1 through 40/4. The initial directory block is 40/5.
Six blocks are initially allocated in the system track; the remaining system
track blocks can hold directory entries. The whole system track is excluded
from ordinary file allocation and the free-block total, leaving **6320** blocks.
Files reserve two link bytes per DOS block; sector capacity is not payload size.

## Block availability map

Each BAM block describes twenty DOS tracks. Its 16-byte header retains the
stock link, format/complement, disk-ID, I/O byte, and flag positions.

| BAM sector | DOS tracks described | Next BAM link |
|---|---|---|
| 40/1 | 1-20 | 40/2 |
| 40/2 | 21-40 | 40/3 |
| 40/3 | 41-60 | 40/4 |
| 40/4 | 61-80 | 0/255 |

Each track entry is eleven bytes: one free-block count followed by ten bitmap
bytes. Bit 0 describes the lowest sector in each group of eight. A set bit
means free, and a clear bit means allocated.

```text
BAM sector   = 1 + ((T - 1) // 20)
entry offset = 16 + 11 * ((T - 1) % 20)
bitmap byte  = 1 + (S // 8)      # relative to entry
bitmap mask  = 1 << (S % 8)
```

Twenty entries consume 220 bytes. The remaining twenty bytes after offset 235
are unused. DD mode retains the standard two-sector BAM and `3D` format.

## Memory ownership

| Region | HD use |
|---|---|
| `$02F4-$02FF` | Additional state after the stock variables |
| `$0A00-$0DFF` | Four resident BAM pages |
| `$0E00-$1DFF` | Read-ahead window: up to eight consecutive sectors of one side |
| `$1E00-$1FFF` | Read-back verification buffer |

HD mode bypasses the stock whole-track cache. DD mode uses the original cache
paths. The window uses the stock `cachetrk` and `cacheside`, so a disk change,
a reset or a controller error ends it as they end the stock cache. Raw cache-oriented U0 burst operations are rejected in HD mode.
