"""Run the progressive curves introduced in V29 from the native speed and CC6 transactions."""

from . import patch_ms41, verify_launch_v20, verify_launch_v25, verify_patch_ram


def verify(gate, family, image, cut, launch):
    paired = launch is not None
    owner, key, limit = (launch, "LC", 125) if paired else (cut, "CUT", 213)
    assert (cut["version"], launch["version"] if paired else None) in (
        ("V30", "V27" if paired else None), ("V31", "V28" if paired else None),
        ("V32", "V29" if paired else None), ("V33", "V30" if paired else None))
    assert all(patch_ms41.is_applied(image, p) for p in (cut, launch) if p)
    # Reproduce a checksum-valid imported tune whose padding used to act
    # as a 6/17 curve even with both switches off. Also check fresh primaries
    # retire stale phase bits without advancing the rotation.
    variant = gate._bound_variant(image)
    inactive = bytearray(image)
    inactive[0x11A60] = 6
    inactive = gate._bind_image(gate.checksum.correct_checksums(inactive)[0], variant)
    e, _ = gate._native_fuel_fixture(lambda _: inactive, {})
    e.write_byte(gate._launch_latch(inactive), 0)
    e.write_byte(0xD801, 0xFF)
    verify_patch_ram._control(gate, e, family)
    e.write_byte(0xD82F, 0x3F)
    e.interrupts.enabled = True
    for i in range(17):
        assert not verify_launch_v20._charge(gate, family, e, inactive, 100, i % 6)
    assert e.read(0xD82E) == 0
    settings = {"CUTSW": 255 if paired else 0, "CUTRPM": 213, "CUT_HYST": 1,
                "LC_SW": 0, "LC_CUTTYPE": 1, "LC_MAXRPM": 125, "LC_HYST": 1,
                "LC_ARMSPEED": 5, "LC_MAXSPEED": 30, "LC_MINTPS": 128,
                key + "_PROGRESSIVE_RANGE": 6, key + "_PROGRESSIVE_MAX": 6}
    data = bytearray(image)
    for patch in (cut, launch) if paired else (cut,):
        for name, addr in patch["cave"]["cals"].items():
            if name in settings:
                data[addr] = settings[name]
    start, curve = patch_ms41.progressive_payload(data, owner)
    data[start:start + len(curve)] = curve
    tuned = gate._bind_image(gate.checksum.correct_checksums(data)[0], variant)
    e, _ = gate._native_fuel_fixture(lambda _: tuned, {})
    e.write_byte(gate._launch_latch(tuned), 0)
    for retained in (0, 0x5A09, 0xFFFF):
        e.write(0xD82E, retained)
        e.write_byte(0xD801, 0xFF)
        if paired:
            verify_launch_v25._speed(gate, e, variant, 0, 192)
        else:
            verify_patch_ram._control(gate, e, family)
        assert e.read(0xD82E) == 0 and e.read_byte(0xD801) == 0xA0
    e.interrupts.enabled = True
    counts = [0] * 6
    for i in range(102):
        phase = i % 6
        omitted = verify_launch_v20._charge(gate, family, e, tuned, limit - 1, phase)
        assert omitted == (i % 17 in (2, 5, 8, 11, 14, 16))
        assert e.read_byte(0xD82E) == (i + 1) % 17
        assert bool(e.read_byte(0xD82F) & (1 << phase)) == omitted
        assert e.read_byte(0xD801) == 0xA0 and bool(e.read_byte(0xD802) & 32) == omitted
        counts[phase] += omitted
    assert counts == [6] * 6
    for delta, hard in ((0, True), (-1, True), (-7, False)):
        assert verify_launch_v20._charge(gate, family, e, tuned, limit + delta) == hard
        assert e.read_byte(0xD801) & 3 == ((2 if paired else 1) if hard else 0)
        assert e.read_byte(0xD82E) == 0

    # Drop below the band between a primary and the native retry. Only the
    # partial omission follows its phase. A hard-only release can recharge.
    repeat = cut["cave"]["splices"][1]["off"] ^ 0x4000
    rpm = gate._NATIVE_FUEL_LAYOUTS[variant][5]
    for partial in (True, False):
        e.write_byte(0xD82E, 16)
        assert verify_launch_v20._charge(gate, family, e, tuned, limit - int(partial), 3)
        assert bool(e.read_byte(0xD82F) & 8) == partial
        e.write_byte(rpm, limit - 7)
        e.write(0xFA60, e.read(0xFE52))
        e.write(0xFD02, e.read(0xFD02) | 0x1000)
        gate._verify_cc6_interrupt_entry(e, variant, repeat_site=repeat)
        e.cpu.set_trace(None)
        assert e.read_byte(0xFF04) == (0xFF if partial else 0xB7)
        assert e.read_byte(0xD82E) == (0 if partial else 16)
        assert e.read_byte(0xD801) == 0xA0
        e.write(0xFD02, e.read(0xFD02) & ~0x1000)
