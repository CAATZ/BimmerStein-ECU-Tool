"""Focused current installed fixed-IPW admission; private reference opt-in."""
import os
from pathlib import Path

import pytest


@pytest.mark.parametrize('version',('MS41.0','MS41.1','MS41.2','MS41.3'))
def test_fixed_ipw_native_envelope_and_handoffs(version):
    if not all(Path(os.environ.get(name,'__missing__')).is_dir()
               for name in ('MS41EMU_ROOT','MS41_TEST_DATA_ROOT')):
        pytest.skip('canonical emulator and exact private reference images required')
    from engines.patcher import verify_ms412_emulator as gate
    from engines.patcher.verify_fixed_ipw import verify_fixed_ipw
    suffix='' if version=='MS41.3' else '_'+version.lower().replace('.','')
    reference=gate._cut_reference(version)
    image,_=gate.patch_ms41.build(reference,['ignition_cut_v21'+suffix,'launch_control_v20'+suffix], allow_deprecated=True)
    image=gate._bind_image(image,gate._bound_variant(reference))
    assert verify_fixed_ipw(gate,version,image)>700


@pytest.mark.parametrize("family", ("MS41.0", "MS41.1", "MS41.2", "MS41.3"))
def test_v24_fixed_ipw_saves_registers_on_r0(family):
    if not all(Path(os.environ.get(key, "__missing__")).is_dir()
               for key in ("MS41EMU_ROOT", "MS41_TEST_DATA_ROOT")):
        pytest.skip("canonical emulator and exact private reference images required")
    from engines.patcher import verify_fixed_ipw as fuel, verify_ms412_emulator as gate

    reference = gate._cut_reference(family)
    suffix = "" if family == "MS41.3" else "_ms41" + family[-1]
    layout = dict(fuel.LAYOUTS[family], running_sync=0x1004)
    results = []
    for version, sp_bytes, r0_bytes in (("v23", 32, 12), ("v24", 16, 28)):
        raw, _ = gate.patch_ms41.build(reference, ["ignition_cut_" + version + suffix],
                                       allow_deprecated=True)
        image = gate._bind_image(raw, gate._bound_variant(reference))
        emu = fuel._seed(gate, fuel._tuned(gate, image, layout, 2247), layout, period=7500)
        emu.reg.sp, emu.reg.r[0] = 0xFBF0, 0xFA34
        trace = []
        emu.cpu.set_trace(lambda pc, op: trace.append((emu.reg.sp, emu.reg.r[0])))
        fuel._run(emu, layout["hook"], layout["end"])
        emu.cpu.set_trace(None)
        assert tuple(map(min, zip(*trace))) == (0xFBF0 - sp_bytes, 0xFA34 - r0_bytes)
        assert (emu.reg.sp, emu.reg.r[0], emu.read_byte(0xD80C)) == (0xFBF0, 0xFA34, 0xA1)
        results.append((tuple(emu.reg.r[i] for i in range(16)), emu.reg.psw.pack(),
                        [emu.read(0xD824 + 2*i) for i in range(6)]))
    assert results[0] == results[1]


@pytest.mark.parametrize("family", ("MS41.0", "MS41.1", "MS41.2", "MS41.3"))
def test_cc15_keeps_second_edge_during_primary_injection(family):
    """Interrupt the real crank vector with a new capture at a matched injector start."""
    if not all(Path(os.environ.get(key, "__missing__")).is_dir()
               for key in ("MS41EMU_ROOT", "MS41_TEST_DATA_ROOT")):
        pytest.skip("canonical emulator and exact private reference images required")
    from engines.patcher import verify_ms412_emulator as gate

    suffix = "" if family == "MS41.3" else "_ms41" + family[-1]
    reference = gate._cut_reference(family)
    for revision in ("v21_r4", "v21"):
        patch_id = "ignition_cut_" + revision + suffix
        raw, _ = gate.patch_ms41.build(reference, [patch_id], allow_deprecated=True)
        image = gate._bind_image(raw, gate._bound_variant(reference))
        primary = gate.PATCHES[patch_id]["cave"]["fixed_ipw"]["scheduler_hooks"]["matched_primary"]
        result = _capture_pair(gate, family, image, primary)
        assert result == (([1], 19) if revision == "v21_r4" else ([0, 1], 20))


def _capture_pair(gate, family, image, primary=None):
    from engines.patcher.verify_fixed_ipw import IRQ_BANKS, LAYOUTS

    phase_word = IRQ_BANKS[family][1]
    e = gate._emu(image, dpp0=5)
    e.reg.dpp[:] = [5, 5, 0, 3]
    e.reg.cp, e.reg.sp = 0xFC00, 0xFBF0
    e.reg.psw.unpack(0x0800)
    for addr, value in ((phase_word, 18), (phase_word+2, 0xFAB8), (phase_word+4, 0xFA46),
                        (phase_word+6, 0xFA4E), (0xFAB8, 19), (0xFA46, 0xFF),
                        (0xFA4E, 0xFF), (LAYOUTS[family]["flags"], 0x1004),
                        (0xFD04, 0x0100), (0xFF96, 0x6A), (0xFF58, 0xA000),
                        (0xFF50, 0x4300), (0xFE52, 1000), (0xFA78, 972),
                        (0xFFC2, 63), (0xFFC0, 63), (0xE000, 0x00FA), (0xE002, 0xE000)):
        e.write(addr, value)
    e.cpu.csp, e.cpu.ip = 0, 0xE000
    e.interrupts.enabled = True
    assert e.inject_edge("CC15", rising=False)
    origin = e.cpu.state_times
    edges = [e.read(0xFE9E)]
    commits = []
    for step in range(1500):
        if e.cpu.pc == primary and len(edges) == 1:
            assert e.inject_edge("CC15", rising=False)
            edges.append(e.read(0xFE9E))
        old = e.read(0xFA78)
        e.cpu.step()
        if e.read(0xFA78) != old:
            commits.append(e.read(0xFA78))
        if step and e.cpu.pc == 0xE000:
            if primary is None and len(edges) == 1:
                # 27 T1 ticks between teeth, close to 6,816 RPM.
                e.cpu._advance_state_times(origin + 27 * 64 - e.cpu.state_times)
                assert e.inject_edge("CC15", rising=False)
                edges.append(e.read(0xFE9E))
            else:
                break
    assert e.cpu.pc == 0xE000 and e.reg.sp == 0xFBF0 and e.reg.cp == 0xFC00 and not e.reset_count
    assert len(edges) == 2 and edges[0] != edges[1]
    if primary is None:
        assert commits == edges
    return [edges.index(stamp) for stamp in commits], e.read_byte(phase_word)


@pytest.mark.parametrize("family", ("MS41.0", "MS41.1", "MS41.2", "MS41.3"))
def test_acquisition_group_keeps_existing_injector_deadlines(family):
    if not all(Path(os.environ.get(key, "__missing__")).is_dir()
               for key in ("MS41EMU_ROOT", "MS41_TEST_DATA_ROOT")):
        pytest.skip("canonical emulator and exact private reference images required")
    from engines.patcher import verify_ms412_emulator as gate
    from engines.patcher.v21_cam_group import FAMILY

    suffix = "" if family == "MS41.3" else "_ms41" + family[-1]
    reference = gate._cut_reference(family)
    raw, _ = gate.patch_ms41.build(reference, ["ignition_cut_v21" + suffix], allow_deprecated=True)
    image = gate._bind_image(raw, gate._bound_variant(reference))
    duration, first_cam, shift = FAMILY[family]
    guarded = gate.PATCHES["ignition_cut_v21" + suffix]["cave"]["fixed_ipw"].get("cam_group_guarded_sites", {})
    for site, group in ((first_cam, 0x0E), (0x45E8 - shift, 0x31)):
        site = guarded.get(str(site), site)
        for width in (0, 1, 1696):
            e = gate._emu(image, dpp0=4)
            e.reg.dpp[:] = [4, 5, 0, 3]
            e.reg.cp, e.reg.sp = 0xFB00, 0xFBF0
            e.reg.psw.unpack(0xA800)
            busy = group & -group
            e.write(0xFFC2, 0xFF)
            e.write(0xFFC0, 0x3F ^ busy)
            e.write(0xFF50, 0x4340)
            e.write(0xFE52, 0xFFFF)
            for ch in range(6):
                e.write(0xFE80 + 2 * ch, 3000 + ch)
            e.write_byte(0xFDD8, busy)
            e.write_byte(0xFDD9, 0)
            e.write(duration, width)
            e.cpu.csp, e.cpu.ip = site >> 16, site & 0xFFFF
            programmed = set()
            for _ in range(160):
                before = len(e.mem.writes)
                e.cpu.step()
                for kind, addr, _value in e.mem.writes[before:]:
                    if kind == "w" and 0xFE80 <= addr < 0xFE8C:
                        if width == 1 and not programmed:
                            # Let the newly set match expire before arming, across wrap.
                            e.cpu._advance_state_times(200)
                        programmed.add((addr - 0xFE80) // 2)
                if e.cpu.pc == site + 40:
                    break
            assert e.cpu.pc == site + 40 and e.reg.sp == 0xFBF0 and not e.reset_count
            eligible = group & ~busy if width else 0
            assert programmed == {ch for ch in range(6) if eligible & (1 << ch)}
            assert all(e.read(0xFE80 + 2 * ch) == 3000 + ch for ch in range(6) if ch not in programmed)
            low = ~e.port2.output_latch & 0x3F
            assert low == (group if width == 1696 else busy)
            assert e.read_byte(0xFDD8) == busy


def _cam_crank_trace(gate, image, family, width, phase=0):
    """Follow native CC13 and CC15 with both arrivals fixed in CPU states."""
    from engines.patcher.v21_cam_group import FAMILY
    from engines.patcher.verify_fixed_ipw import IRQ_BANKS

    duration = FAMILY[family][0]
    bank = IRQ_BANKS[family][1]
    e = gate._emu(image, dpp0=4)
    e.reg.dpp[:] = [4, 5, 0, 3]
    e.reg.cp, e.reg.sp = 0xFC00, 0xFBF0
    e.reg.stkov, e.reg.stkun = 0xFB64, 0xFC00
    e.reg.psw.unpack(0x0800)
    e.traps.enable_vectoring()
    e.cpu.csp, e.cpu.ip = 0, 0xE000
    # One preceding cam period, 600 T1 ticks per crank tooth. The next
    # tooth takes selector 54. Supply its initial history and input phase.
    for address, value in ((0xFF58, 0xA0A0), (0xFF92, 0x6B), (0xFF96, 0x6A),
                           (0xFF50, 0x4340), (0xFFC0, 63), (0xFFC2, 63),
                           (0xFE52, 40000), (0xFA7E, 4000), (0xFA7C, 600),
                           (0xFA78, 39920), (duration, width), (bank, 53),
                           (bank+2, 0xE700), (bank+4, 0xE704), (bank+6, 0xE708),
                           (0xE700, 255), (0xE704, 255), (0xE708, 255),
                           (0xE000, 0x00FA), (0xE002, 0xE000)):
        e.write(address, value)
    e.write_byte(0xFB48 if family == "MS41.0" else 0xFC9E, 2)
    e.interrupts.enabled = True

    def capture(source):
        origin = e.cpu.state_times
        assert e.inject_edge(source, rising=False)
        writes = len(e.mem.writes)
        transitions = []
        output_writes = []
        sync = 0xFD4E if family == "MS41.0" else 0xFD5E
        cursor = writes
        for _ in range(1200):
            before = e.port2.output_latch & 63
            sync_before = e.read(sync)
            e.cpu.step()
            pins = e.port2.output_latch & 63
            if pins != before:
                transitions.append((e.cpu.state_times - origin, pins))
            for kind, addr, value in e.mem.writes[cursor:]:
                if kind == "w" and (0xFE80 <= addr < 0xFE8C or addr in (0xFF52, 0xFF54)):
                    output_writes.append((e.cpu.state_times - origin, addr, value))
                elif addr == sync and (sync_before ^ value) & 0x100:
                    output_writes.append((e.cpu.state_times - origin, addr, value & 0x100))
            cursor = len(e.mem.writes)
            if e.cpu.pc == 0xE000:
                break
        # Either native or relocated code must program each physical deadline once.
        compares = [addr for kind, addr, _ in e.mem.writes[writes:]
                    if kind == "w" and 0xFE80 <= addr < 0xFE8C]
        assert compares == [0xFE82, 0xFE84, 0xFE86] and e.cpu.pc == 0xE000
        assert e.reg.cp == 0xFC00 and e.reg.sp == 0xFBF0 and not e.reset_count
        return tuple(e.read(addr) for addr in (0xFE82, 0xFE84, 0xFE86)), transitions, output_writes

    origin = e.cpu.state_times
    first, first_edges, first_writes = capture("CC13")
    assert e.read(0xFDD8) == 0
    e.cpu._advance_state_times(origin + 520 * 64 + phase - e.cpu.state_times)
    second, second_edges, second_writes = capture("CC15")
    # A short first deadline may already have passed during CC15.
    for deadline in (first[0], second[0]):
        states = origin + (deadline + 1 - 40000) * 64 - e.cpu.state_times
        if states > 0:
            e.cpu._advance_state_times(states)
        active = ~e.port2.output_latch & 63
        assert active == (0x0E if deadline < second[0] else 0)
    return first, second, first_edges, second_edges, first_writes, second_writes


@pytest.mark.parametrize("family", ("MS41.0", "MS41.1", "MS41.2", "MS41.3"))
def test_native_cam_then_crank_retriggers_the_unowned_group(family):
    if not all(Path(os.environ.get(key, "__missing__")).is_dir()
               for key in ("MS41EMU_ROOT", "MS41_TEST_DATA_ROOT")):
        pytest.skip("canonical emulator and exact private reference images required")
    from engines.patcher import verify_ms412_emulator as gate

    suffix = "" if family == "MS41.3" else "_ms41" + family[-1]
    stock = gate._cut_reference(family)
    active, _ = gate.patch_ms41.build(stock, ["ignition_cut_v21" + suffix], allow_deprecated=True)
    variant = gate._bound_variant(stock)
    for width in (1696, 520):
        reference = _cam_crank_trace(gate, gate._bind_image(stock, variant), family, width)
        candidate = _cam_crank_trace(gate, gate._bind_image(active, variant), family, width)
        assert reference[0] == (40002 + width,) * 3
        assert reference[1] == (40521 + width,) * 3
        assert len(reference[2]) == 1 and not reference[3]
        assert candidate == reference
    # Phase zero was checked above. Every other prescaler position can put
    # the previous compare on a different side of a native bank disarm.
    for phase in range(1, 64):
        assert (_cam_crank_trace(gate, gate._bind_image(active, variant), family, 520, phase)
                == _cam_crank_trace(gate, gate._bind_image(stock, variant), family, 520, phase))


@pytest.mark.parametrize("family", ("MS41.0", "MS41.1", "MS41.2", "MS41.3"))
def test_cc15_keeps_reacquired_phase_at_next_tooth(family):
    if not all(Path(os.environ.get(key, "__missing__")).is_dir()
               for key in ("MS41EMU_ROOT", "MS41_TEST_DATA_ROOT")):
        pytest.skip("canonical emulator and exact private reference images required")
    from engines.patcher import verify_ms412_emulator as gate

    suffix = "" if family == "MS41.3" else "_ms41" + family[-1]
    stock = gate._cut_reference(family)
    paired, _ = gate.patch_ms41.build(stock, ["ignition_cut_v21" + suffix, "launch_control_v20" + suffix], allow_deprecated=True)
    for raw in (stock, paired):
        _check_reacquisition(gate, family, gate._bind_image(raw, gate._bound_variant(stock)))


def _check_reacquisition(gate, family, image):
    from engines.patcher.verify_fixed_ipw import IRQ_BANKS, LAYOUTS

    bank = IRQ_BANKS[family][1]
    sync = LAYOUTS[family]["flags"]
    for cam_high, first_phase in ((True, 1), (False, 61)):
        e = gate._emu(image, dpp0=5)
        e.reg.dpp[:] = [5, 5, 0, 3]
        e.reg.cp, e.reg.sp = 0xFC00, 0xFBF0
        e.reg.psw.unpack(0x0800)
        # Slot 503 of the continuous recovery trace. A three-tooth interval
        # from the 60-2 wheel lets CC15 replace acquisition phase 124.
        for addr, value in ((bank, 124), (bank + 8, 46), (bank + 10, 46),
                            (sync, 0x1802), (0xFD00, 0x4000 | (cam_high << 6)),
                            (0xFF50, 0x4340), (0xFF58, 0xA000), (0xFF96, 0x6A),
                            (0xFE52, 1000), (0xFA78, 1000 - 3 * 46),
                            (0xFFC0, 63), (0xFFC2, 63), (0xE000, 0x00FA), (0xE002, 0xE000)):
            e.write(addr, value)
        e.port2.drive(0x2000, 0x2000 if cam_high else 0)
        e.cpu.csp, e.cpu.ip = 0, 0xE000
        e.interrupts.enabled = True
        origin = e.cpu.state_times
        for tooth in range(2):
            if tooth:
                e.cpu._advance_state_times(origin + 46 * 64 - e.cpu.state_times)
            assert e.inject_edge("CC15", rising=False)
            for _ in range(400):
                e.cpu.step()
                if e.cpu.pc == 0xE000:
                    break
            assert e.cpu.pc == 0xE000 and e.reg.cp == 0xFC00 and e.reg.sp == 0xFBF0
            assert e.read_byte(bank) == first_phase + tooth
            assert e.read(sync) & 4 and not e.reset_count
