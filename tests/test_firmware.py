"""Execute the built 6502 code with py65 and a synthetic WD177x sector model.

This is not a drive emulator: seek is stubbed, and electrical signals, actual
rotation, CRC generation and analog media behavior require hardware testing.
"""
import binascii
import json
import random
import unittest
from pathlib import Path

from py65.devices.mpu6502 import MPU

ROOT = Path(__file__).resolve().parents[1]
SYMBOLS = json.loads((ROOT / "build/symbols-hd.json").read_text())
ROM = (ROOT / "build/1581-318045-02-hd-experimental.bin").read_bytes()


class DiskMemory(list):
    def __init__(self):
        super().__init__([0] * 65536)
        self[0x8000:] = ROM
        self.disk = {}
        self.stream = None
        self.position = 0
        self.operation = None
        self.final_status = 0
        self.forced_status = 0
        self.reads = 0
        self.corrupt_read = None
        self.read_error_on = None
        self.commands = []
        self.format_stream = bytearray()
        self.format_count = 0
        self.cpu = None
        self.last_byte_cycle = None
        self.byte_intervals = []
        self.type_one = False
        self.index_period_cycles = 800000  # 150 RPM at a 2 MHz CPU clock
        self.index_enabled = True
        self.write_protected = False

    def key(self):
        return (super().__getitem__(0x6001), super().__getitem__(0x4000) & 1,
                super().__getitem__(0x6002))

    def data_access(self):
        cycle = self.cpu.processorCycles
        if self.last_byte_cycle is not None:
            self.byte_intervals.append(cycle - self.last_byte_cycle)
        self.last_byte_cycle = cycle

    def __getitem__(self, address):
        if address == 0x4000:
            return (super().__getitem__(address) & ~0x9a) | 0x80
        if address == 0x4001:
            return (super().__getitem__(address) & ~0x40) | (0 if self.write_protected else 0x40)
        if address == 0x6000:
            if self.stream is not None:
                return 3
            if self.type_one:
                return 2 if self.index_enabled and self.cpu.processorCycles % self.index_period_cycles < 6000 else 0
            return self.final_status
        if address == 0x6003 and self.operation == "read" and self.stream is not None:
            self.data_access()
            value = self.stream[self.position]
            self.position += 1
            if self.position == len(self.stream):
                self.stream = None
            return value
        return super().__getitem__(address)

    def __setitem__(self, address, value):
        if address == 0x6000:
            self.type_one = False
            self.commands.append((value, self.key()))
            self.last_byte_cycle = None
            self.position = 0
            if value & 0xf0 == 0x80:
                self.reads += 1
                self.operation = "read"
                self.stream = bytearray(self.disk.get(self.key(), bytes(512)))
                if self.reads == self.corrupt_read:
                    self.stream[511] ^= 1
                self.final_status = 8 if self.reads == self.read_error_on else self.forced_status
            elif value & 0xf0 == 0xa0:
                self.operation = "write"
                self.stream = bytearray(512)
                self.final_status = self.forced_status
            elif value & 0xf0 == 0xf0:
                self.operation = "format"
                self.stream = bytearray()
                self.format_stream = bytearray()
                self.format_count = 0
                self.final_status = self.forced_status
            else:
                self.type_one = True
                self.operation = None
                self.stream = None
                self.final_status = 0
            return
        if address == 0x6003 and self.operation == "write" and self.stream is not None:
            self.data_access()
            self.stream[self.position] = value
            self.position += 1
            if self.position == 512:
                self.disk[self.key()] = bytes(self.stream)
                self.stream = None
            return
        if address == 0x6003 and self.operation == "format" and self.stream is not None:
            self.data_access()
            self.format_stream.append(value)
            self.format_count += 2 if value == 0xf7 else 1
            if self.format_count >= 12500:
                self.stream = None
                self.parse_format()
            return
        super().__setitem__(address, value)

    def parse_format(self):
        raw = bytes(self.format_stream)
        position = 0
        while True:
            position = raw.find(b"\xf5\xf5\xf5\xfe", position)
            if position < 0:
                return
            track, side, sector, size = raw[position+4:position+8]
            assert size == 2
            data_start = raw.index(b"\xf5\xf5\xf5\xfb", position+8) + 4
            self.disk[track, side, sector] = raw[data_start:data_start+512]
            position = data_start + 512


class Machine:
    def __init__(self, hd=True):
        self.memory = DiskMemory()
        self.cpu = MPU(memory=self.memory)
        self.memory.cpu = self.cpu
        self.controller_enabled = False
        self.set("hd_mode", int(hd))
        for i in range(9):
            self.memory[SYMBOLS["bufind"] + i] = 3+i
        for name, value in {"wdreadsector": 0x88, "wdwritesector": 0xaa,
                            "wdwritetrack": 0xfa, "wdforceirq": 0xd0,
                            "iobyte": 0xc0, "startrk": 1, "maxtrk": 81,
                            "dirtrk": 40, "dskver": ord("H") if hd else ord("D"),
                            "dirst": 5 if hd else 3}.items():
            self.set(name, value)
        self.call("psetdef")

    def set(self, name, value):
        self.memory[SYMBOLS[name]] = value

    def get(self, name):
        return self.memory[SYMBOLS[name]]

    def rts(self):
        self.cpu.pc = (self.cpu.stPopWord()+1) & 65535

    def seek(self):
        if self.controller_enabled:
            target = self.memory[SYMBOLS["hdrs2"]+self.get("hdrjob")]
            self.set("cmdtrk", target)
            self.set("drvtrk", target)
        address = SYMBOLS["header"]
        self.memory[address:address+6] = [self.get("cmdtrk"), self.get("tcacheside"), 1, 2, 0, 0]
        self.set("psectorsiz", 2)
        self.rts()

    def call(self, name, *, a=0, x=0, y=0, stops=(), traps=None, limit=1000000):
        cpu = self.cpu
        cpu.a, cpu.x, cpu.y = a, x, y
        cpu.sp = SYMBOLS["dtos"]
        cpu.stPushWord(0x7ffe)
        cpu.pc = SYMBOLS[name]
        traps = traps or {}
        terminal = {SYMBOLS[s] for s in stops}
        for _ in range(limit):
            if cpu.pc == 0x7fff or cpu.pc in terminal:
                return cpu.a
            if cpu.pc in traps:
                traps[cpu.pc]()
            elif cpu.pc == SYMBOLS["seek"]:
                self.seek()
            else:
                cpu.step()
        raise AssertionError(f"{name} did not finish: PC=${cpu.pc:04X}")

    def translate(self, track, sector, job=0):
        self.set("nextjob", job)
        self.set("hdrjob", 2*job)
        self.set("info", 0x80)
        self.set("info+1" if "info+1" in SYMBOLS else "hd_work", 0)
        self.memory[SYMBOLS["info"]+1] = 0
        self.memory[SYMBOLS["cacheoff"]+job] = 0
        self.memory[SYMBOLS["hdrs"]+2*job:SYMBOLS["hdrs"]+2*job+2] = [track, sector]
        self.call("trans_ts")
        return (self.memory[SYMBOLS["hdrs2"]+2*job], self.get("tcacheside"),
                self.memory[SYMBOLS["hdrs2"]+2*job+1], sector & 1)

    def logical_io(self, track, sector, *, write=None, job=0, transfer=True):
        physical = self.translate(track, sector, job)
        self.set("cmdtrk", physical[0])
        self.memory[0x4000] = physical[1]
        command = SYMBOLS["wrtsd_dv" if write is not None else "read_dv" if transfer else "tread_dv"]
        self.set("cindex", self.memory[SYMBOLS["cmdindex"]+command])
        buffer = self.memory[SYMBOLS["bufind"]+job] << 8
        if write is not None:
            self.memory[buffer:buffer+256] = write
        self.call("read_ctl", stops=("erret",))
        status = self.memory[SYMBOLS["jobs"]+job]
        return status, bytes(self.memory[buffer:buffer+256])

    def job(self, track, sector, *, write=None, job=0, transfer=True):
        """As logical_io, but as the scheduler: the window in memory first."""
        physical = self.translate(track, sector, job)
        command = SYMBOLS["wrtsd_dv" if write is not None else "read_dv" if transfer else "tread_dv"]
        self.set("cindex", self.memory[SYMBOLS["cmdindex"]+command])
        if write is None:
            buffer = self.memory[SYMBOLS["bufind"]+job] << 8
            self.memory[SYMBOLS["jobs"]+job] = command
            self.set("cmdtrk", physical[0])
            self.call("trk_in_mem", stops=("erret",))
            if self.cpu.pc == SYMBOLS["erret"]:
                return self.memory[SYMBOLS["jobs"]+job], bytes(self.memory[buffer:buffer+256])
        return self.logical_io(track, sector, write=write, job=job, transfer=transfer)

    def enable_controller(self):
        self.call("vectors")
        self.controller_enabled = True
        self.set("drvst", 0x20)
        self.memory[0x4000] = 0x80  # no disk change; active-low ready

    def initialize_dos(self):
        def stub_initial_controller():
            self.cpu.a = 0
            self.rts()
        self.call("restore", traps={SYMBOLS["strobe_controller"]: stub_initial_controller})
        self.enable_controller()

    def command(self, text, traps=None):
        raw = text.encode("ascii")
        start = SYMBOLS["cmdbuf"]
        self.memory[start:start+len(raw)] = raw
        self.memory[SYMBOLS["buftab"]+SYMBOLS["cbptr"]] = len(raw)
        self.set("orgsa", 15)
        self.call("parsxq", traps=traps, stops=("jidle",))
        return bytes(self.memory[SYMBOLS["errbuf"]:SYMBOLS["errbuf"]+36])


class FirmwareTests(unittest.TestCase):
    def test_stock_revision_02_reproduces_reported_precomp_bug(self):
        stock = (ROOT / "build/1581-rev02-rebuilt.bin").read_bytes()
        symbols = json.loads((ROOT / "build/symbols-rev02.json").read_text())
        self.assertEqual(symbols["precmp"], 0xcfe3)
        cpu = MPU()
        cpu.memory[0x8000:] = stock
        cpu.memory[symbols["pstartsec"]] = 1
        for cylinder in range(80):
            cpu.memory[symbols["wdwritesector"]] = 0xaa
            cpu.memory[symbols["wdwritetrack"]] = 0xfa
            cpu.a = cylinder
            cpu.sp = symbols["dtos"]
            cpu.stPushWord(0x7ffe)
            cpu.pc = symbols["precmp"]
            for _ in range(40):
                if cpu.pc == 0x7fff:
                    break
                cpu.step()
            self.assertEqual(cpu.pc, 0x7fff)
            bit = 0 if 1 <= cylinder <= 43 else 2
            self.assertEqual(cpu.memory[symbols["wdwritesector"]], 0xa8 | bit)
            self.assertEqual(cpu.memory[symbols["wdwritetrack"]], 0xf8 | bit)

    def test_precomp_policy_all_cylinders_both_modes_and_sector_origins(self):
        for hd in (False, True):
            m = Machine(hd=hd)
            for origin in (0, 1, 5, 20, 255):
                m.set("pstartsec", origin)
                for cylinder in range(80):
                    for previous_bit in (0, 2):
                        m.set("wdwritesector", 0xa8 | previous_bit)
                        m.set("wdwritetrack", 0xf8 | previous_bit)
                        m.call("precmp", a=cylinder)
                        bit = 2 if cylinder <= 43 else 0
                        self.assertEqual(m.get("wdwritesector"), 0xa8 | bit)
                        self.assertEqual(m.get("wdwritetrack"), 0xf8 | bit)
                        self.assertEqual(m.get("pstartsec"), origin)

    def test_precomp_changes_only_flag_bit(self):
        m = Machine()
        for cylinder in (0, 43, 44, 79):
            for initial in range(256):
                m.set("wdwritesector", initial)
                m.set("wdwritetrack", initial ^ 0x85)
                m.call("precmp", a=cylinder)
                bit = 2 if cylinder <= 43 else 0
                self.assertEqual(m.get("wdwritesector"), (initial & 0xfd) | bit)
                self.assertEqual(m.get("wdwritetrack"), ((initial ^ 0x85) & 0xfd) | bit)

    def test_hd_sector_writes_emit_correct_precomp_commands(self):
        m = Machine()
        for cylinder in (0, 1, 43, 44, 79):
            m.memory.commands.clear()
            status, _ = m.logical_io(cylinder+1, 79, write=bytes([cylinder])*256)
            self.assertEqual(status, 0)
            writes = [cmd for cmd, _ in m.memory.commands if cmd & 0xf0 == 0xa0]
            self.assertEqual(writes, [0xaa if cylinder <= 43 else 0xa8])

    def test_stream_formatter_emits_correct_precomp_commands(self):
        m = Machine()
        m.set("fillbyte", 0)
        for cylinder in (0, 1, 43, 44, 79):
            m.set("cmdtrk", cylinder)
            m.memory.commands.clear()
            # Execute the stock streaming kernel, including its real precmp
            # call. The rotation guard has its own integration tests.
            m.call("fmtrk_dd")
            formats = [cmd for cmd, _ in m.memory.commands if cmd & 0xf0 == 0xf0]
            self.assertEqual(formats, [0xfa if cylinder <= 43 else 0xf8])

    def test_dd_cached_writes_emit_correct_precomp_commands(self):
        m = Machine(hd=False)
        m.set("cache", 0)
        m.memory[SYMBOLS["cache"]+1] = 0x0c
        m.set("fillbyte", 0xf5)
        for cylinder in (0, 1, 43, 44, 79):
            m.set("cmdtrk", cylinder)
            m.set("cachetrk", cylinder)
            m.memory.commands.clear()
            m.call("wrtold_ctl", stops=("back", "errr"))
            self.assertEqual(m.cpu.pc, SYMBOLS["back"])
            writes = [cmd for cmd, _ in m.memory.commands if cmd & 0xf0 == 0xa0]
            self.assertEqual(writes, [0xaa if cylinder <= 43 else 0xa8]*10)

    def test_rom_signature_and_revision_02_dispatch(self):
        self.assertEqual(len(ROM), 32768)
        self.assertEqual(int.from_bytes(ROM[:2], "little"), binascii.crc_hqx(ROM[2:], 65535))
        address = SYMBOLS["dispatch02"] - 32768
        self.assertEqual(ROM[address:address+4], bytes([0x78, 0x6c, 0x48, 0]))
        self.assertLess(SYMBOLS["hd_code_end"], 0xff00)
        self.assertEqual(SYMBOLS["errbuf"]+36, SYMBOLS["hd_mode"])
        self.assertLessEqual(SYMBOLS["hd_bam_busy"], 0x2ff)

    def test_every_hd_logical_address(self):
        m = Machine()
        seen = set()
        for track in range(1, 81):
            for sector in range(80):
                result = m.translate(track, sector)
                self.assertEqual(result, (track-1, sector//40, (sector % 40)//2+1, sector & 1))
                seen.add(result)
        self.assertEqual(len(seen), 6400)

    def test_every_dd_logical_address(self):
        m = Machine(hd=False)
        for track in range(1, 81):
            for sector in range(40):
                self.assertEqual(m.translate(track, sector),
                                 (track-1, sector//20, (sector % 20)//2+1, sector & 1))
        self.assertEqual(m.get("vernum"), ord("D"))

    def test_bam_layout_all_tracks_and_free_count(self):
        m = Machine()
        m.call("newmap")
        self.assertEqual(m.get("ndbl") + 256*m.get("ndbh"), 6320)
        for track in range(1, 81):
            m.set("track", track)
            m.call("bamtrk", x=0x63)
            self.assertEqual(m.cpu.x, 0x63)
            pointer = m.get("bmpnt") + (m.memory[SYMBOLS["bmpnt"]+1] << 8)
            self.assertEqual(pointer, 0xa00 + ((track-1)//20)*256 + 16 + ((track-1) % 20)*11)
            count = m.memory[pointer]
            bits = m.memory[pointer+1:pointer+11]
            self.assertEqual(count, sum(int(x).bit_count() for x in bits))
            self.assertEqual(count, 74 if track == 40 else 80)
        for page in range(4):
            header = m.memory[0xa00+256*page:0xa10+256*page]
            self.assertEqual(header[:4], [40 if page < 3 else 0, page+2 if page < 3 else 255, ord("H"), ord("H") ^ 255])

    def test_high_sector_allocation_and_free(self):
        m = Machine()
        m.call("newmap")
        for track in (1, 20, 21, 39, 40, 41, 60, 61, 80):
            for sector in (39, 40, 63, 64, 79):
                m.set("track", track)
                m.set("sector", sector)
                m.call("wused")
                m.call("bambit")
                self.assertEqual(m.cpu.a, 0)
                m.call("frets")
                m.call("bambit")
                self.assertNotEqual(m.cpu.a, 0)

    def test_read_modify_write_preserves_other_half(self):
        m = Machine()
        for track, sector in ((1, 0), (1, 1), (40, 39), (40, 40), (80, 78), (80, 79)):
            key = (track-1, sector//40, (sector % 40)//2+1)
            original = bytes((i*13+7) & 255 for i in range(512))
            m.memory.disk[key] = original
            m.set("cachetrk", 0x80)  # as the DOS does when the disk changes
            pattern = bytes([sector+1])*256
            status, _ = m.logical_io(track, sector, write=pattern)
            self.assertEqual(status, 0)
            result = m.memory.disk[key]
            offset = (sector & 1)*256
            self.assertEqual(result[offset:offset+256], pattern)
            self.assertEqual(result[256-offset:512-offset], original[256-offset:512-offset])
            status, result = m.logical_io(track, sector)
            self.assertEqual((status, result), (0, pattern))
        # This idealized model measures execution spacing, not DRQ deadlines.
        self.assertLessEqual(max(m.memory.byte_intervals), 64)

    @staticmethod
    def pattern_disk():
        return {(t, h, n): bytes((t*7 + h*31 + n*13 + i + i//256) & 255 for i in range(512))
                for t in range(3) for h in range(2) for n in range(1, 21)}

    def test_read_ahead_serves_sixteen_blocks_from_one_pass(self):
        m = Machine()
        m.memory.disk = self.pattern_disk()
        bam = bytes(range(256))*4
        m.memory[0xa00:0xe00] = bam
        for sector in range(40):
            status, data = m.job(2, sector)
            key = (1, 0, sector//2 + 1)
            self.assertEqual((status, data), (0, m.memory.disk[key][sector%2*256:sector%2*256+256]))
        # 8 + 8 + 4 sectors, each read once and in order.
        order = [key[2] for command, key in m.memory.commands if command & 0xf0 == 0x80]
        self.assertEqual(order, list(range(1, 21)))
        self.assertEqual(bytes(m.memory[0xa00:0xe00]), bam)

    def test_read_ahead_window_is_for_its_own_side_and_track(self):
        m = Machine()
        m.memory.disk = self.pattern_disk()
        for track, sector in ((1, 10), (1, 50), (2, 10), (1, 10), (1, 8), (1, 27)):
            status, data = m.job(track, sector)
            key = (track-1, sector//40, sector % 40//2 + 1)
            self.assertEqual((status, data), (0, m.memory.disk[key][:256] if sector % 2 == 0
                                              else m.memory.disk[key][256:]), (track, sector))

    def test_read_ahead_error_only_matters_when_the_sector_is_wanted(self):
        m = Machine()
        m.memory.disk = self.pattern_disk()
        m.memory.read_error_on = 3
        for sector in range(4):
            self.assertEqual(m.job(1, sector)[0], 0)
        self.assertEqual(m.memory.reads, 3)
        m.memory.read_error_on = 4
        self.assertEqual(m.job(1, 4)[0], 5)
        self.assertEqual(m.get("cachetrk"), 0x80)
        self.assertEqual(m.job(1, 4), (0, m.memory.disk[0, 0, 3][:256]))

    def test_read_without_transfer_points_into_the_window(self):
        m = Machine()
        m.memory.disk = self.pattern_disk()
        buffer = m.memory[SYMBOLS["bufind"]] << 8
        m.memory[buffer:buffer+256] = bytes([0x5a])*256
        for sector in range(40):    # through the disk path and the window
            self.assertEqual(m.job(3, sector, transfer=False), (0, bytes([0x5a])*256))
            at = m.memory[SYMBOLS["ip"]+4] | m.memory[SYMBOLS["ip"]+5] << 8
            self.assertEqual(bytes(m.memory[at:at+256]),
                             m.memory.disk[2, 0, sector//2+1][sector%2*256:sector%2*256+256])
        self.assertEqual(m.memory.reads, 20)

    def test_disk_change_ends_the_read_ahead_window(self):
        m = Machine()
        m.memory.disk = self.pattern_disk()
        m.job(1, 0)
        m.memory.disk[0, 0, 1] = bytes([0x99])*512
        self.assertNotEqual(m.job(1, 0)[1], bytes([0x99])*256)
        m.set("cachetrk", 0x80)
        self.assertEqual(m.job(1, 0)[1], bytes([0x99])*256)

    def test_failed_writes_end_the_window(self):
        for wpstat, corrupt, status in ((8, None, 8), (0, 9, 7)):
            m = Machine()
            m.memory.disk = self.pattern_disk()
            m.set("wpstat", wpstat)
            m.memory.corrupt_read = corrupt     # the verify after 8 sectors
            self.assertEqual(m.job(1, 1, write=bytes(256))[0], status)
            self.assertEqual(m.get("cachetrk"), 0x80)
            m.memory.corrupt_read = None
            self.assertEqual(m.job(1, 1), (0, m.memory.disk[0, 0, 1][256:]))

    def test_random_reads_and_writes_match_a_model(self):
        rng = random.Random(1581)
        m = Machine()
        m.memory.disk = self.pattern_disk()
        model = {key: bytearray(value) for key, value in m.memory.disk.items()}
        track, sector = 1, 0
        for step in range(1500):
            if rng.random() < 0.2:
                track, sector = rng.randint(1, 3), rng.randrange(80)
            else:
                sector = (sector + 1) % 80
            key, at = (track-1, sector//40, sector % 40//2 + 1), sector % 2*256
            if rng.random() < 0.3:
                block = rng.randbytes(256)
                self.assertEqual(m.job(track, sector, write=block, job=rng.randrange(6))[0], 0)
                model[key][at:at+256] = block
            else:
                self.assertEqual(m.job(track, sector, job=rng.randrange(6)), (0, bytes(model[key][at:at+256])), step)
        self.assertEqual({k: bytes(v) for k, v in m.memory.disk.items()}, {k: bytes(v) for k, v in model.items()})

    def test_write_protect_crc_and_verify_errors(self):
        m = Machine()
        m.set("wpstat", 8)
        self.assertEqual(m.logical_io(1, 0, write=bytes(256))[0], 8)
        self.assertFalse(any(cmd & 0xf0 == 0xa0 for cmd, _ in m.memory.commands))
        m = Machine()
        m.memory.forced_status = 8
        self.assertEqual(m.logical_io(1, 0)[0], 5)
        m = Machine()
        m.memory.corrupt_read = 2  # sector 20 has none after it, so this is the verify
        self.assertEqual(m.logical_io(80, 79, write=bytes([0x35])*256)[0], 7)

    def test_format_stream_and_verify_twenty_sectors(self):
        m = Machine()
        m.set("cmdtrk", 79)
        m.set("tcacheside", 1)
        m.memory[0x4000] = 1
        m.set("fillbyte", 0)
        m.call("fmtrk", stops=("errr",))
        self.assertEqual(set(m.memory.disk), {(79, 1, sector) for sector in range(1, 21)})
        self.assertTrue(all(value == bytes(512) for value in m.memory.disk.values()))
        self.assertEqual(m.call("fmtver_ctl", stops=("errr",)), 0)
        self.assertEqual(m.memory.reads, 20)
        # Four BAM pages remain outside the fixed HD I/O buffer.
        self.assertEqual(m.memory[0xa00:0xe00], [0]*1024)

    def test_format_verify_never_waits_for_the_adjacent_sector(self):
        # Comparing 512 bytes takes longer than the gap, so reading sectors in
        # order would cost a full 400 ms revolution for each of them.
        m = Machine()
        m.set("cmdtrk", 10)
        m.set("fillbyte", 0)
        self.assertEqual(m.call("fmtver_ctl", stops=("errr",)), 0)
        order = [key[2] for command, key in m.memory.commands if command & 0xf0 == 0x80]
        self.assertEqual(sorted(order), list(range(1, 21)))
        self.assertFalse(any(b == a + 1 for a, b in zip(order, order[1:])), order)

    def test_rdbam_with_bam_in_memory_keeps_the_job_number(self):
        # rddir reads the header into the current buffer and then calls rdbam;
        # a stale job number made LOAD"$" take the disk name from elsewhere.
        for hd in (True, False):
            m = Machine(hd=hd)
            m.set("bam1", 40)
            m.set("jobnum", 3)
            m.set("tmpjbn", 6)
            m.call("rdbam")
            self.assertEqual(m.get("jobnum"), 3)

    def test_hd_format_rotation_guard(self):
        for period, enabled, expected_carry in ((800000, True, 0), (400000, True, 1),
                                               (800000, False, 1)):
            m = Machine()
            m.memory.index_period_cycles = period
            m.memory.index_enabled = enabled
            m.call("hd_check_rotation")
            self.assertEqual(m.cpu.p & 1, expected_carry)
        m = Machine()
        m.memory.index_period_cycles = 400000
        self.assertEqual(m.call("fmtrk", stops=("errr",)), 6)
        self.assertFalse(any(cmd & 0xf0 == 0xf0 for cmd, _ in m.memory.commands))

    def test_four_bam_pages_through_real_job_scheduler(self):
        m = Machine()
        m.call("newmap")
        expected = bytes(m.memory[0xa00:0xe00])
        m.enable_controller()
        m.call("bamout")
        self.assertEqual(m.memory[SYMBOLS["bufind"]+7], 0x0a)
        m.memory[0xa00:0xe00] = bytes(1024)
        m.set("revcnt", 2)
        m.memory.read_error_on = m.memory.reads + 3  # transient CRC error on BAM page C
        m.call("rdbam")
        self.assertEqual(bytes(m.memory[0xa00:0xe00]), expected)
        self.assertEqual(m.memory[SYMBOLS["bufind"]+7], 0x0a)
        self.assertEqual(m.get("hd_bam_busy"), 0)

    def test_aborted_bam_io_restores_mapping_and_invalidates_bam(self):
        m = Machine()
        m.memory[SYMBOLS["bufind"]+7] = 0x0c
        m.set("hd_bam_busy", 1)
        m.set("bam1", 40)
        m.call("hd_bam_abort")
        self.assertEqual(m.memory[SYMBOLS["bufind"]+7], 0x0a)
        self.assertEqual(m.get("bam1"), 0)
        self.assertEqual(m.get("hd_bam_busy"), 0)

    def test_mode_commands_through_dos_parser_with_print_cr(self):
        m = Machine()
        m.initialize_dos()
        self.assertEqual(m.get("hd_mode"), 0)
        for command, mode, sectors, version in (("U0>H\r", 1, 80, "H"),
                                                 ("U0>D\r", 0, 40, "D"),
                                                 ("U0>H", 1, 80, "H")):
            status = m.command(command)
            self.assertEqual(m.get("hd_mode"), mode, status)
            self.assertEqual(m.get("numsec"), sectors, status)
            self.assertEqual(m.get("vernum"), ord(version), status)

    def test_new_command_creates_hd_directory_and_bam(self):
        m = Machine()
        m.initialize_dos()
        m.command("U0>H\r")
        def format_media():
            # The streaming formatter and rotation guard have separate tests.
            # Here the DOS NEW path runs against already blank synthetic media.
            m.memory.disk = {(t, s, n): bytes(512) for t in range(80)
                             for s in range(2) for n in range(1, 21)}
            m.rts()
        status = m.command("N0:HDTEST,42\r", {SYMBOLS["format"]: format_media})
        self.assertTrue(status.startswith(b"00,"), status)
        self.assertEqual(m.get("dirst"), 5)
        self.assertEqual(m.get("dskver"), ord("H"))
        header = m.memory.disk[39, 0, 1][:256]
        self.assertEqual(header[:3], bytes([40, 5, ord("H")]))
        self.assertEqual(header[4:10], b"HDTEST")
        self.assertEqual(header[22:24], b"42")
        self.assertEqual(m.get("ndbl")+256*m.get("ndbh"), 6320)

    def test_dd_new_command_regression(self):
        m = Machine(hd=False)
        m.initialize_dos()
        def format_media():
            m.memory.disk = {(t, s, n): bytes(512) for t in range(80)
                             for s in range(2) for n in range(1, 11)}
            m.rts()
        status = m.command("N0:DDTEST,81\r", {SYMBOLS["format"]: format_media})
        self.assertTrue(status.startswith(b"00,"), status)
        self.assertEqual(m.get("dirst"), 3)
        self.assertEqual(m.get("dskver"), ord("D"))
        self.assertEqual(m.get("ndbl")+256*m.get("ndbh"), 3160)

    def test_allocator_exceeds_dd_capacity(self):
        m = Machine()
        m.call("newmap")
        allocated = set()
        for _ in range(3300):
            m.call("intts")
            block = (m.get("track"), m.get("sector"))
            self.assertNotIn(block, allocated)
            self.assertNotEqual(block[0], 40)
            allocated.add(block)
        self.assertEqual(m.get("ndbl")+256*m.get("ndbh"), 3020)
        self.assertTrue(any(sector >= 40 for _, sector in allocated))

    def test_dd_wrappers_reach_stock_paths(self):
        m = Machine(hd=False)
        for name, target in (("read_ctl", "read_ctl_dd"), ("newmap", "newmap_dd"),
                             ("bamout", "bamout_dd"), ("rdbam", "rdbam_dd"),
                             ("fmtver_ctl", "fmtver_ctl_dd"), ("clrbam", "clrbam_dd")):
            m.call(name, stops=(target,))
            self.assertEqual(m.cpu.pc, SYMBOLS[target])


if __name__ == "__main__":
    unittest.main(verbosity=2)
