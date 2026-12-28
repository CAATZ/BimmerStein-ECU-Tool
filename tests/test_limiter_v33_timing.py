"""Matched V32/V33 foreground and CC15 overlap controls on exact images."""

import os
from pathlib import Path

import pytest

from engines.patcher import verify_fixed_ipw, verify_v33_timing


FAMILIES = ("MS41.0", "MS41.1", "MS41.2", "MS41.3")


@pytest.fixture(scope="module")
def gate():
    if not all(os.environ.get(key) and Path(os.environ[key]).is_dir()
               for key in ("MS41EMU_ROOT", "MS41_TEST_DATA_ROOT")):
        pytest.skip("Exact private images and canonical emulator required")
    from engines.patcher import verify_ms412_emulator

    yield verify_ms412_emulator
    verify_ms412_emulator._ADMISSION_EMULATORS.clear()


def _installed(gate, family, paired):
    suffix = "" if family == "MS41.3" else "_ms41" + family[-1]
    cut = gate.PATCHES["ignition_cut_v33" + suffix]
    launch = gate.PATCHES["launch_control_v30" + suffix] if paired else None
    stock = gate._cut_reference(family)
    ids = [d["id"] for d in (cut, launch) if d]
    image = gate.patch_ms41.build(stock, ids, allow_deprecated=True)[0]
    return gate._bind_image(image, gate._bound_variant(stock)), cut, launch


@pytest.mark.parametrize("family", FAMILIES)
@pytest.mark.parametrize("paired", (False, True), ids=("standalone", "launch"))
def test_v33_foreground_cc15_and_asc1(gate, family, paired):
    image, cut, launch = _installed(gate, family, paired)
    verify_v33_timing.verify(gate, family, image, cut, launch)
    gate.require_trusted(gate._EXECUTED_OPCODES)


def _cold(gate, family, image, init, speed, race_at=None):
    e = gate._emu(image, dpp0=4)
    e.reg.r[0], e.reg.sp = 0xFA16, 0xFC00
    e.reg.psw.unpack(0x0800)
    e.interrupts.enable()
    e.write_byte(0xD801, 0xFF)
    e.write(0xD802, 0x7733)
    e.write_byte(0xD804, 0x7E)
    e.write(0xD80C, 0xE181)
    e.write(0xD81E, 0xAA55)
    e.write(0xD82E, 0x4221)
    watching = False
    masked = previous = None
    result = []

    def trace(pc, opcode):
        nonlocal watching, masked, previous
        if pc == init:
            watching = True
        if not watching:
            return
        if pc == race_at:
            # Simulate a different owner finishing at the last interruptible
            # boundary before the recheck. The foreground must not reset it.
            assert e.reg.psw.IEN
            e.write(0xD81E, 0x0101)
            e.write(0xD82E, 0x0405)
            e.write(0xD802, 0xC340)
            e.write_byte(0xD804, 3)
            e.write(0xD80C, 0x00A1)
            e.write_byte(0xD801, 0xA1)
        if not e.reg.psw.IEN and masked is None:
            masked = previous
        elif e.reg.psw.IEN and masked is not None:
            start, count, address = masked
            writes = [a for _, a, _ in e.mem.writes[count:] if 0xD801 <= a <= 0xD82F]
            values = (e.read(0xD81E), e.read(0xD82E), e.read(0xD802), e.read_byte(0xD804),
                      e.read(0xD80C), e.read_byte(0xD801))
            result.append((address, e.cpu.state_times - start, writes, values))
            watching = False
        previous = e.cpu.state_times, len(e.mem.writes), pc

    e.cpu.set_trace(trace)
    if speed:
        _, _, task, delta, *_ = gate._NATIVE_FUEL_LAYOUTS[gate._bound_variant(image)]
        e.write(delta, 0)
        e.write(0xFD06, 0x20)
        e.write_byte(0xE8D0, 192)
        gate._call_native(e, task)
    else:
        hook = verify_fixed_ipw.LAYOUTS[family]["hook"]
        verify_fixed_ipw._run(e, hook, hook + 4)
    e.cpu.set_trace(None)
    assert e.reg.psw.IEN
    gate._collect_executed_opcodes()
    only, = result
    return only


@pytest.mark.parametrize("family", FAMILIES)
def test_cold_marker_recheck(gate, family):
    for paired in (False, True):
        image, cut, launch = _installed(gate, family, paired)
        init = cut["cave"]["coolant_guard"]["init"]
        for enabled in (False, True):
            tuned = verify_v33_timing._tune(gate, image, cut, launch, enabled)
            for speed in ((False, True) if paired else (False,)):
                pc, states, writes, values = _cold(gate, family, tuned, init, speed)
                status = (0x8686 if paired else 0x86) if enabled else 0
                assert states <= 32 and writes[-1] == 0xD801
                assert set(writes[:-1]) == {0xD802, 0xD804, 0xD80C, 0xD81E, 0xD82E}
                assert values == (status, 0, 0xC000, 0, 0xA0, 0xA0)
                _, recheck, writes, values = _cold(gate, family, tuned, init, speed, race_at=pc)
                assert recheck <= states and not writes
                assert values == (0x0101, 0x0405, 0xC340, 3, 0xA1, 0xA1)
    gate.require_trusted(gate._EXECUTED_OPCODES)
