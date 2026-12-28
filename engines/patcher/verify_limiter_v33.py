"""Focused V33/V30 tests. Use native ECT tasks, then directed gate boundaries."""

from . import verify_coolant_consumers, verify_launch_v20, verify_launch_v25, verify_patch_ram
from . import verify_v20_knock, verify_v33_timing

# Native ECT task, startup call region, processed ECT, pending counter, RPM.
_NATIVE = {
    "MS41.0": (0x2D052, 0x2608E, 0x260B4, 0xF0F0, 0xEA57, 0xFAE6),
    "MS41.1": (0x373B4, 0x285E6, 0x2860C, 0xF68A, 0xEA63, 0xFC3C),
    "MS41.2": (0x3593C, 0x28332, 0x28356, 0xF694, 0xEA63, 0xFC3C),
    "MS41.3": (0x3593C, 0x28332, 0x28356, 0xF694, 0xEA63, 0xFC3C),
}


def verify(gate, family, image, cut, launch):
    variant = gate._bound_variant(image)
    task, start, stop, ect, pending, rpm = _NATIVE[family]
    guard = cut["cave"]["coolant_guard"]
    assert (guard["ect"], guard["pending"]) == (ect, pending)
    assert image[0x11A75:0x11A77] == b"\xff\xff"
    latch = gate._launch_latch(image)
    settings = dict(CUTSW=0, CUTRPM=150, CUT_HYST=3, CUT_MODE=0, CUT_RETARD_RANGE=7,
                    CUT_IGN_ANGLE=63, CUT_PROGRESSIVE_RANGE=6, CUT_MAX_ECT=210,
                    LC_SW=0, LC_CUTTYPE=1, LC_MAXRPM=125, LC_HYST=2, LC_RELEASE=255,
                    LC_MODE=1, LC_RETARD_RANGE=4, LC_PROGRESSIVE_RANGE=8, LC_MAX_ECT=200,
                    **gate.A_THRESHOLDS)

    def tune(**changes):
        candidate = bytearray(image)
        values = settings | changes
        for desc in (cut, launch) if launch else (cut,):
            for key, address in desc["cave"]["cals"].items():
                if key in values:
                    candidate[address] = values[key]
        if not launch:
            candidate[0x11A76] = 210  # deliberately stale
        return gate._bind_image(gate.checksum.correct_checksums(candidate)[0], variant)

    def expect(e, solo, lc=None):
        expected = ((solo if lc is None else lc) << 8 if launch else 0) | solo
        assert e.read(0xD81E) == expected, (family, hex(e.read(0xD81E)), hex(expected))

    def fresh(data):
        e = gate._emu(data, dpp0=4)
        e.interrupts.enabled = False
        e.write_byte(0xD801, 255)
        verify_patch_ram._control(gate, e, family)
        return e

    def visit(e, adc, boot=False):
        e.watchdog.service()
        e.write(0xFAA6, adc)
        if boot:
            e.reg.r[0] = 0xFA16
            result = e.run_from(start, stop_at=stop, max_steps=10000)
            assert result.exit_reason == "stop_at" and result.final_pc == stop
        else:
            gate._call_native(e, task)
        assert e.read(ect - 2) == adc and e.read_byte(ect) == e.read_byte(0xDA5A)

    data = tune()
    for bad in (0, 64, 1013, 1023):
        e = fresh(data)
        expect(e, 0x86)
        e.write_byte(0xF710, 128)
        visit(e, bad, True)
        expect(e, 0x83)
        visit(e, bad)
        expect(e, 0x83)
        assert e.read(0xFD30) & 64
        for _ in range(7):
            visit(e, 512)
            expect(e, 0x83)
        visit(e, 512)
        assert not e.read(0xFD30) & 64 and not e.read_byte(pending)
        expect(e, 0x85)
        visit(e, 512)
        expect(e, 1)

    e = fresh(data)
    visit(e, 512, True)
    expect(e, 0x87)
    visit(e, 512)
    expect(e, 1)
    visit(e, 360)
    assert e.read(0xFD06) & 0x1000
    expect(e, 0x83)
    visit(e, 360)
    expect(e, 0x85)
    visit(e, 360)
    expect(e, 1)
    e.write_byte(ect - 4, 20)
    e.write(0xFD06, 0)
    for _ in range(3):
        visit(e, 1023)
        expect(e, 0x83)
    assert not e.read(0xFD30) & 64 and not e.read_byte(pending)
    if family != "MS41.0":
        e = fresh(data)
        visit(e, 400, True)
        e.write(0xFD50, 0x80)
        e.write_byte(0xEA14, 0)
        visit(e, 400)
        expect(e, 0x83)
        e.write(0xFD50, 0)
        visit(e, 400)
        expect(e, 0x85)
        visit(e, 400)
        expect(e, 1)

    def sample(e, raw, speed=0, adc=512):
        e.watchdog.service()
        e.write_byte(rpm, speed)
        e.write_byte(ect, raw)
        e.write(ect - 2, adc)
        e.cpu.csp = 0  # MS41.1 guard in segment zero
        gate._call_native(e, guard["sample"])

    for setting in (0, 63, 245, 254, 255):
        e = fresh(tune(CUT_MAX_ECT=setting, LC_MAX_ECT=setting))
        sample(e, 131, adc=0)
        expect(e, 0 if setting == 255 else 0x83)

    e = fresh(tune(CUT_HYST=255, LC_HYST=255, CUT_PROGRESSIVE_RANGE=255, LC_PROGRESSIVE_RANGE=255,
                   CUT_RETARD_RANGE=255, LC_RETARD_RANGE=255))
    sample(e, 215)
    expect(e, 0x82)
    sample(e, 172, 124)
    expect(e, 1)
    e = fresh(data)
    for raw, speed, solo, lc in (
        (199, 0, 0x87, 0x87), (199, 0, 1, 1), (200, 0, 1, 0x82),
        (209, 0, 1, 0x82), (210, 0, 0x82, 0x82), (207, 0, 0x84, 0x82),
        (206, 143, 0x84, 0x82), (206, 142, 1, 0x82), (197, 0, 1, 0x84),
        (196, 117, 1, 0x84), (196, 116, 1, 1),
    ):
        sample(e, raw, speed)
        expect(e, solo, lc)
    for flag, mask in ((0xFD06, 0x1000), (0xFD30, 64), (pending - 1, 0x400)):
        e.write(flag, mask)
        sample(e, 135)
        expect(e, 0x83)
        e.write(flag, 0)
        sample(e, 135)
        expect(e, 0x85)
        sample(e, 135, 150)
        expect(e, 0x84)
        sample(e, 135)
        expect(e, 1)

    if launch:
        # Hold through rollout may survive switch release, never a veto.
        port = 0xFD50 if family == "MS41.0" else 0xFD60
        for adc in (0, 512):
            candidate = tune(LC_SW=1, LC_CLUTCHPOL=0)
            e, _ = gate._native_fuel_fixture(lambda _: candidate, {})
            e.write_byte(0xD801, 255)
            verify_patch_ram._control(gate, e, family)
            e.write_byte(latch, 0)
            e.write(port, 0x200)
            sample(e, 150)
            sample(e, 150)
            expect(e, 1)
            verify_launch_v25._speed(gate, e, variant, 0)
            e.write(port, 0)
            verify_launch_v25._speed(gate, e, variant, 10)
            assert e.read_byte(latch) & 64 and e.read_byte(0xD802) & 64
            e.interrupts.enabled = True
            assert verify_launch_v20._charge(gate, family, e, candidate, 130)
            sample(e, 200, 130, adc)
            assert not e.read_byte(latch) & 64 and not e.read_byte(0xD802) & 64
            assert not e.read_byte(0xD801) & 2
            assert not verify_launch_v20._charge(gate, family, e, candidate, 130)
            e.write(port, 0x200)
            verify_launch_v25._speed(gate, e, variant, 0)
            assert not e.read_byte(latch) & 64
            sample(e, 150)
            sample(e, 150)
            verify_launch_v25._speed(gate, e, variant, 10)
            assert not e.read_byte(latch) & 64
            verify_launch_v25._speed(gate, e, variant, 0)
            assert e.read_byte(latch) & 64
    verify_coolant_consumers.verify(gate, family, image, cut, launch)
    verify_v33_timing.verify(gate, family, image, cut, launch)
    _charge_replies(gate, family, image, cut, launch)
    mode = "paired" if launch else "standalone"
    print(f"[PASS] {family} {mode} native ECT, recovery, CC6/CC15 and ASC1 knock timing", flush=True)


def _charge_replies(gate, family, image, cut, launch):
    """Match V32/V29 at the measured three-way charge, crank and PEC races."""
    stock = gate._cut_reference(family)
    ids = [d["supersedes"][-1] for d in (cut, launch) if d]
    previous = gate.patch_ms41.build(stock, ids, allow_deprecated=True)[0]
    previous = gate._bind_image(previous, gate._bound_variant(stock))
    paired = bool(launch)
    layout = cut["cave"]["knock_layout"]
    for path, arrivals in (("off", (272, 274, 276, 330)),
                           ("near", (320, 322, 326, 328, 378)),
                           ("hard", (302, 304, 308, 310, 360))):
        active, hard = path != "off", path == "hard"
        settings = dict(CUTSW=0 if active and not paired else 255,
                        LC_SW=0 if active and paired else 255, LC_CUTTYPE=1,
                        CUTRPM=213, LC_MAXRPM=213, CUT_HYST=0, LC_HYST=0)
        pair = [verify_launch_v20._calibrate(gate, family, data, settings)
                for data in (previous, image)]
        for arrival in arrivals:
            histories = []

            def record(emu, mapping):
                histories.append(verify_v33_timing.knock_history(emu, mapping))

            before, after = [
                verify_v20_knock._capture(
                    gate, data, layout, 1, 0x0402, edges=(1761, 3521),
                    cc6_at=7, timed_reply=arrival, observe=record,
                    prior_request=hard, omitted=hard, launch_armed=paired and active,
                    charge=(family, paired, 212 if path == "near" else 213, 0xA7, False))
                for data in pair]
            case = "CC6 + ASC1", paired, path, arrival
            verify_v20_knock._match_window(family, case, after, before)
            assert histories[0] == histories[1], (family, case, [h[:5] for h in histories])
            gate._collect_executed_opcodes()
