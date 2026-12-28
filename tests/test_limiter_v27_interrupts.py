"""Directed SS1v2 interrupt alignments, not a physical stack guarantee."""

import os
from pathlib import Path

import pytest

from engines.patcher import verify_fixed_ipw as fuel, verify_launch_v20 as launch
from engines.patcher import verify_limiter_waveform as wave


@pytest.fixture(scope="module")
def gate():
    if not all(
        os.environ.get(k) and Path(os.environ[k]).is_dir() for k in ("MS41EMU_ROOT", "MS41_TEST_DATA_ROOT")
    ):
        pytest.skip("Exact private images and canonical emulator required")
    from engines.patcher import verify_ms412_emulator

    yield verify_ms412_emulator
    verify_ms412_emulator._ADMISSION_EMULATORS.clear()


@pytest.mark.parametrize("rpm,paired,partial", [(4000, True, False), (6816, False, False), (4000, True, True)])
def test_nested_stack(gate, rpm, paired, partial):
    image = bytearray(wave._image(gate, "MS41.3", 33, paired, rpm, 20))
    if partial:
        # Pin 82 and Launch both latch. The nested charge releases both,
        # selects the lower Launch curve, wraps the cursor and omits.
        image[0x16A65:0x16A68] = bytes((4, 126, 0))
        image[0x107E8] = 0
        for pid in ("ignition_cut_v33", "launch_control_v30"):
            patch = gate.PATCHES[pid]
            cals = patch["cave"]["cals"]
            image[cals["CUT_PROGRESSIVE_RANGE" if pid.startswith("ignition") else "LC_PROGRESSIVE_RANGE"]] = 6
            off, curve = gate.patch_ms41.progressive_payload(image, patch)
            image[off:off + len(curve)] = curve
    image[0x107F3 if paired else 0x107F0] = 1
    image[0x107EF if paired else 0x16A6B] = 63
    image = gate._bind_image(gate.checksum.correct_checksums(image, correct_program=True)[0], "SS1v2")
    # Locate the deepest interruptible instruction before supplying each IRQ.
    serial = _nested(gate, image, rpm, paired, partial=partial)[12][1]
    adc = _nested(gate, image, rpm, paired, serial, partial=partial)[14][1]
    _nested(gate, image, rpm, paired, serial, adc, partial=partial)


def _nested(g, image, rpm, paired, serial_at=None, adc_at=None, *, partial=False):
    phase = 59
    deepest = {}
    serial = adc = False
    e = wave._warm(g, image, "MS41.3", rpm, 500, 100, 128, paired)
    e.write_byte(0xFC38, 0)
    if partial:
        e.write(0xFD60, 0x80)
    assert launch._charge(g, "MS41.3", e, image, rpm // 32 + int(partial))
    if partial:
        assert e.read_byte(0xD801) & 3 == 3
    e.write(0xFD5E, 0x1004)
    e.write(0xEF80, 600)
    e.write_byte(0xDC2D, 144)
    fuel._run(e, 0x2755A, 0x275EA)
    assert e.read_byte(0xD80C) == 0xA1
    for addr, value in (
        (0xFD02, 0x2000),
        (0xFA74, 30_000_000 // rpm),
        (0xFE46, 0),
        (0xFF50, 0x4340),
        (0xFF46, 0x6041),
        (0xFF84, 0x71),
        (0xFF96, 0x6A),
        (0xFF64, 0x57),
        (0xFB06, 18),
        (0xEF7E, 500),
        (0xEF80, 600),
    ):
        e.write(addr, value)
    e.write_byte(0xFC3C, rpm // 32 - 1)
    if partial:
        e.write(0xD82E, 16)
    e.reg.sp, e.reg.r[0] = (0xFBEC, 0xFA24)
    e.reg.psw.unpack(0x0800)
    e.traps.enable_vectoring()

    def context():
        return e.reg.sp, e.reg.cp, e.reg.r[0], tuple(e.reg.dpp)

    foreground = context()
    canary = bytes(range(0x31, 0x3B))
    for i, b in enumerate(canary):
        e.write_byte(0xD814 + i, b)
    e.cpu.csp, e.cpu.ip = 2, 0x755A
    count = 0
    timing = primary = requested = served = False
    stamp = None
    low_sp, low_r0 = (0xFBEC, 0xFA24)
    for _ in range(8000):
        pc, level = e.cpu.pc, e.reg.psw.ILVL
        low_sp = min(low_sp, e.reg.sp)
        if not level and e.reg.cp == foreground[1]:
            low_r0 = min(low_r0, e.reg.r[0])
        if (
            not level
            and 0x3F400 <= pc < 0x3F6C0
            and image[pc ^ 0x4000 : (pc ^ 0x4000) + 2] == bytes.fromhex("1bcd")
        ):
            count += 1
            if count == 6:
                e.interrupts.request("T4")
        if level == 5 and pc == 0x5D58:
            timing = True
        if timing and stamp is None and level == 5 and pc == 0x3EA2A:
            e.write_byte(0xFB06, phase - 1)
            e.write(0xFD5E, 0x1004)
            e.write(0xFD04, 0x3F00)
            e.write(0xFAB8, 0xA00 | phase)
            e.write(0xFDD8, 0)
            # Phase native T3 underflow just ahead of CC15.
            e.write(0xFF62, 0x5F)
            e.write(0xFF42, 0x00C0)
            e.write(0xFE42, 0)
            for _ in range(20):
                e.cpu.step()
                if e.cpu.pc == 0x008C:
                    break
            assert e.cpu.pc == 0x008C and e.read(0xFE42) == 0xFFFF
            for _ in range(3):
                e.cpu.step()
            assert e.cpu.pc == 0x3CAD2 and e.reg.psw.ILVL == 7
            assert e.inject_edge("CC15", rising=False)
            stamp = e.read(0xFE9E)
        if level == 10 and pc == 0x422E:
            primary = True
        if primary and level == 10 and not requested and e.reg.psw.IEN and pc == 0x423C:
            e.interrupts.request("CC6")
            requested = True
        if level == 12 and pc == 0x58 and requested:
            assert (e.read(e.reg.sp + 2) << 16) | e.read(e.reg.sp) == 0x42DE
            served = True
        if level in (12, 14) and e.reg.psw.IEN:
            if level not in deepest or deepest[level][0] > e.reg.sp:
                deepest[level] = e.reg.sp, pc
            if level == 12 and pc == serial_at and not serial:
                e.write(0xFF6C, 0x7A)
                e.write(0xFEC4, 0)
                e.write(0xFDDE, 0x0200)
                for addr in (0xF732, 0xF734):
                    e.write_byte(addr, 0x55)
                e.interrupts.request("ASC0_TX")
                serial = True
            if level == 14 and pc == adc_at and not adc:
                e.write(0xFF98, 0x7F)
                e.write(0xFECE, 0)
                e.interrupts.request("ADC")
                adc = True
        if pc == 0x275EA:
            break
        e.cpu.step()
    assert timing and primary and requested and served
    assert e.cpu.pc == 0x275EA and not e.reset_count and context() == foreground
    assert e.reg.stkov == 0xFB64
    assert bytes(e.read_byte(0xD814 + i) for i in range(len(canary))) == canary
    assert phase == 59 and e.read(0xFA78) == (stamp + 1) & 65535 and e.read_byte(0xFB06) == phase
    assert not e.port2.output_latch & 0x20
    assert low_sp - e.reg.stkov >= 26 and low_r0 >= 0xFA08
    if partial:
        assert e.read_byte(0xD82E) == 0 and e.read_byte(0xD802) & 32
        assert not e.read_byte(0xD801) & 3
    if adc_at is not None:
        events = [row[1] for row in e.interrupts.entries]
        end = events.index("ADC") + 1
        assert events[end - 6 : end] == ["T4", "T3", "CC15", "CC6", "ASC0_TX", "ADC"]
    return deepest


def test_cam_only_then_crank_resync(gate):
    """Keep one running engine across active Launch, crank loss and recovery."""
    image = wave._image(gate, "MS41.3", 33, True, 4000, 20)
    p = fuel.LAYOUTS["MS41.3"]
    IDLE = 0xE000
    start_rpm, top_rpm = 3808, 4096
    e = wave._warm(gate, image, "MS41.3", start_rpm, 500, 100, 128, False)
    e.write_byte(0xFC38, 47)
    e.write(0xFF84, 0x4C)
    stop = dict(engine=0x3B2DC, monitor=0x22C9C, rpm=0x34E8C, book=0x34F60, fuel=p["end"], launch=IDLE)
    service = gate._WATCHDOG_LAYOUTS["SS1v2"][4]
    speed_task = gate._NATIVE_FUEL_LAYOUTS["SS1v2"][2]
    stop["watchdog"] = service + 4
    visits = dict(watchdog=250, engine=12, fuel=22, launch=40)
    intervals = dict(watchdog=250, engine=8, fuel=40, launch=20)
    states, fallback, closed = [], set(), set()
    published = False
    pending = {}
    tooth = e.cpu.state_times
    idx = 0
    release_slot = 430
    end_slot = 967
    owner = None
    ports = e.port2.output_latch & 63
    first_charge = False
    visits_fuel = 0

    def jump(addr):
        e.cpu.csp, e.cpu.ip = addr >> 16, addr & 65535

    while idx < end_slot:
        now = e.cpu.state_times
        pc = e.cpu.pc
        if now >= round(tooth):
            target = start_rpm + min(max(idx - 100, 0), 120) * (top_rpm - start_rpm) / 120
            if idx >= 104 and (idx - 104) % 60 == 0:
                rising = not bool(e.port2.input_levels & 0x2000)
                e.port2.drive(0x2000, 0x2000 if rising else 0)
                e.inject_edge("CC13", rising=rising)
            # The four-slot pattern starts on a wheel boundary after the cut
            # is established. Keep the cam edges during the longer crank loss.
            missed = 360 <= idx < 460 and idx % 4 == 0
            if 407 <= idx < 660:
                missed = True
            if idx % 60 not in (20, 21) and not missed:
                e.inject_edge("CC15", rising=False)
                e.inject_edge("CAPIN", rising=False)
            tooth += 12_000_000 / target
            state = e.read_byte(0xE9ED)
            if not states or states[-1] != state:
                states.append(state)
            idx += 1
        if owner and pc == stop[owner]:
            if owner == "engine":
                e.write_byte(0xEA0E, 0)
                owner = "monitor"
                jump(0x22C10)
            elif owner == "monitor" and e.read(0xFA74):
                owner = "rpm"
                jump(0x34E58)
            elif owner == "rpm":
                owner = "book"
                jump(0x34F4A)
            else:
                if owner == "fuel":
                    published |= e.read_byte(0xD80C) == 0xA1
                owner = None
                jump(IDLE)
            pc = e.cpu.pc
        if pc == IDLE and not owner:
            for task, scheduled in visits.items():
                if idx < scheduled:
                    continue
                owner = task
                visits[task] += intervals[task]
                if task == "launch":
                    e.write_byte(0xE8D0, 192 if idx < release_slot else 0)
                    e.write(0xF198, 0)
                    e.write(0xFD06, e.read(0xFD06) | 0x20)
                    e.reg.sp -= 4
                    e.mem.write_word_direct(e.reg.sp, IDLE)
                    e.mem.write_word_direct(e.reg.sp + 2, 0)
                    jump(speed_task)
                elif task == "fuel":
                    for addr, width in zip(p["banks"], (500, 600)):
                        e.write(addr, width)
                    e.write_byte(p["index"], visits_fuel % 6)
                    e.write(p["avg"], 550)
                    visits_fuel += 1
                    jump(p["hook"])
                else:
                    jump(service if task == "watchdog" else 0x3AA9E)
                break
            pc = e.cpu.pc
        if idx >= 2 and not first_charge and pc == IDLE:
            e.interrupts.request("CC6")
            first_charge = True
        e.cpu.step()
        assert not e.reset_count
        pins = e.port2.output_latch & 63
        if pins != ports:
            for ch in range(6):
                bit = 1 << ch
                if not (ports ^ pins) & bit:
                    continue
                if not pins & bit and 0x5070 <= pc < 0x5122:
                    assert e.read_byte(0xD80C) == 0xA0
                    fallback.add(ch)
                    pending[ch] = e.read(0xFE52)
                if pins & bit and ch in pending:
                    timer = e.read(0xFE52)
                    assert timer == e.read(0xFE80 + 2 * ch)
                    assert (timer - pending.pop(ch)) & 65535 in (599 + 100 * (ch % 2), 600 + 100 * (ch % 2))
                    closed.add(ch)
            ports = pins
    assert published and states == [2, 0, 1, 2]
    assert fallback == closed == set(range(6)) and not pending
    assert e.read(0xFD5E) & 0x200 and e.read_byte(0xFCA1) < 4
