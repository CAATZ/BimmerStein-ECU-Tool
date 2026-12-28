"""Execute V32/V29 selector boundaries and the native fuel-recovery matrix."""

from . import verify_launch_retard, verify_launch_v20, verify_launch_v25


def verify(gate, family, image, cut, launch):
    assert cut["version"] in ("V32", "V33")
    assert not launch or launch["version"] == f"V{int(cut['version'][1:]) - 3}"
    if family == "MS41.1":
        # The 1437806 knock routine reads processed ECT at CPU 0x2A8F4.
        assert cut["cave"]["knock_layout"]["coolant"] == 0xF68A
    variant = gate._bound_variant(image)
    cals = dict(cut["cave"]["cals"])
    if launch:
        cals.update(launch["cave"]["cals"])

    def configured(values):
        candidate = bytearray(image)
        for key, value in values.items():
            candidate[cals[key]] = value
        data = gate.checksum.correct_checksums(candidate)[0]
        return gate._bind_image(data, variant)

    base = dict(CUTSW=0, CUTRPM=125, CUT_MODE=0, CUT_IGN_ANGLE=127,
                CUT_RETARD_RANGE=6, CUT_TRANSITION=0)
    sources = [("CUT", "CUT_IGN_ANGLE", 3)]
    if launch:
        base.update(gate.A_THRESHOLDS, LC_SW=0, LC_CUTTYPE=1, LC_MAXRPM=125, LC_HARDRPM=128,
                    LC_MODE=255, LC_RETARD_RANGE=6, LC_TRANSITION=0,
                    LC_FUEL_HYST_A=2, LC_FUEL_HYST_B=1)
        sources.extend([("LC", "LC_CUT_IGN_ANGLE", 2), ("LC_FUEL", "LC_IGN_ANGLE", 1)])

    def check_timing(settings, rpm, angle, owner):
        angles, _, _, emu = verify_launch_retard.run_timing(
            configured(settings), variant, gate._load_emulator, ordinary=112,
            rpm_value=rpm, return_emu=True)
        assert [value for _, value in angles] == [angle, angle], (family, settings, angles)
        assert emu.read_byte(0xD804) == owner, (family, settings, owner)

    for prefix, cap, owner in sources:
        # Deliberately poison the unused target. Only the selected one matters.
        for mode, absolute, relative, result in (
            (0, 0, 255, 255), (0, 127, 0, 128), (0, 128, 1, None), (0, 255, 1, None),
            (1, 255, 1, 113), (1, 255, 64, 176), (1, 0, 0, None), (1, 0, 65, None),
            (1, 0, 255, None), (2, 0, 1, None), (255, 0, 1, None),
        ):
            values = base | {prefix + "_MODE": mode, cap: absolute, prefix + "_REL": relative}
            if owner != 3:
                values.update(CUTSW=255, LC_CUTTYPE=int(owner == 2))
            check_timing(values, 125 if owner == 1 else 124, result or 112, owner if result else 0)
            if owner != 3 and result is None:
                # Invalid Launch timing must yield to a valid standalone cap.
                check_timing(values | dict(CUTSW=0, LC_HARDRPM=124), 124, 128, 3)
    print(f"[PASS] {family} {cut['version']} active target bounds and timing selection", flush=True)
    if not launch:
        return

    def charge(emu, rpm, phase=0):
        emu.interrupts.enabled = True
        return verify_launch_v20._charge(gate, family, emu, image, rpm, phase)

    latch = gate._launch_latch(image)
    for kind in (0, 1, 2, 128, 255):
        values = base | dict(CUTSW=255, LC_CUTTYPE=kind)
        for armed in (0, 64):
            emu, ctx = gate._native_fuel_fixture(configured, values)
            emu.write_byte(latch, armed)
            emu.write_byte(0xD802, armed)
            emu.write_byte(0xD801, 0xA2 if armed else 0xA0)
            verify_launch_v25._speed(gate, emu, variant, 0, 192)
            assert bool(emu.read_byte(latch) & 64) == (kind <= 1)
            for rpm in (120, 125, 130, 135):
                gate._native_fuel_step(emu, ctx, rpm)
                omitted = charge(emu, rpm)
            assert omitted == (kind == 1)
            assert bool(emu.read(0xFD12) & 0x8000) == (kind == 0)
            assert emu.read_byte(0xD801) & 7 == {0: 4, 1: 2}.get(kind, 0)
    layout = gate.OLDER_FEATURE_LAYOUTS.get(family)
    gate.verify_launch_native_fuel_recovery(configured, layout, charge=charge)
    gate.verify_launch_hysteresis_priority(configured, layout)
    gate.verify_launch_hysteresis_abi(configured, layout, charge=charge)
    print(f"[PASS] {family} Launch {launch['version']} latch, fuel recovery, stock priority and ABI", flush=True)
