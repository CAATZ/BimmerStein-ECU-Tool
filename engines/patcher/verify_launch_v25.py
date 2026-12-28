"""Exercise the installed requester through native speed, limiter and CC6 calls."""

from . import verify_fixed_ipw as fuel, verify_launch_retard as timing, verify_launch_v20 as launch


def _candidate(installed, **overrides):
    gate, family, raw, image, cut, lc = installed
    cals = {**cut["cave"]["cals"], **lc["cave"]["cals"]}
    tune = bytearray(image)
    values = dict(CUTSW=0, CUTRPM=130, CUT_HYST=0, LC_SW=1, LC_CLUTCHPOL=0,
                  LC_CUTTYPE=1, LC_MAXRPM=125, LC_HARDRPM=128, LC_ARMSPEED=5,
                  LC_MAXSPEED=30, LC_MINTPS=128, LC_HYST=0, LC_FUEL_HYST_A=2,
                  LC_FUEL_HYST_B=1, LC_MODE=1, LC_TRANSITION=0, LC_RETARD_RANGE=6)
    for name, value in (values | overrides).items():
        tune[cals[name]] = value
    return gate._bind_image(gate.checksum.correct_checksums(tune)[0], gate._bound_variant(raw))


def _speed(gate, e, variant, kmh, throttle=128):
    _, _, speed, delta, measured, *_ = gate._NATIVE_FUEL_LAYOUTS[variant]
    divisor = e.read({"1429861": 0xE2, "1437806": 0x17C}.get(variant, 0x166))
    e.write(delta, (kmh * divisor + 3599) // 3600)
    e.write_byte(0xE8D0, throttle)
    gate._call_native(e, speed)
    assert e.read_byte(measured) == kmh


def verify(installed):
    gate, family, raw, image, cut, lc = installed
    variant = gate._bound_variant(image)
    latch = gate._launch_latch(image)
    port = 0xFD50 if family == "MS41.0" else 0xFD60
    assert image[lc["cave"]["cals"]["LC_RELEASE"]] == 255

    def armed(e):
        return bool(e.read_byte(latch) & 64)

    for setting in (255, 0):
        hold = setting == 255
        for switch, bit in ((1, 9), (2, 8), (4, 7)):
            for polarity in (0, 1):
                tune = _candidate(installed, LC_RELEASE=setting, LC_SW=switch, LC_CLUTCHPOL=polarity)
                e, _ = gate._native_fuel_fixture(lambda _: tune, {})
                e.write_byte(latch, 0)  # The historical fuel fixture seeds an armed latch.
                e.write(port, polarity << bit)
                _speed(gate, e, variant, 0)
                assert not armed(e)
                e.write(port, (1 - polarity) << bit)
                for speed, expected in ((5, False), (4, True), (5, True), (10, True)):
                    _speed(gate, e, variant, speed)
                    assert armed(e) == expected
                e.write(port, polarity << bit)
                _speed(gate, e, variant, 10)
                assert armed(e) == hold
                e.write(port, (1 - polarity) << bit)
                for speed, expected in ((10, hold), (5, hold), (4, True), (30, False)):
                    _speed(gate, e, variant, speed)
                    assert armed(e) == expected
                _speed(gate, e, variant, 0, 127)
                assert not armed(e)
                _speed(gate, e, variant, 0)
                assert armed(e)

        for switch in (0, 255):
            tune = _candidate(installed, LC_RELEASE=setting, LC_SW=switch)
            e, _ = gate._native_fuel_fixture(lambda _: tune, {})
            e.write_byte(latch, 0)
            _speed(gate, e, variant, 0)
            assert armed(e) == (switch == 0)

        # Launch timing has always checked the live input, even with a held latch.
        tune = _candidate(installed, LC_RELEASE=setting)
        for level, expected in ((2, 182), (0, 162)):
            angles, _, _ = timing.run_timing(
                tune, variant, gate._load_emulator, ordinary=162, rpm_value=124, input=level)
            assert [angle for _, angle in angles] == [expected] * 2, (family, angles)

        # The same physical switch can independently arm both requesters.
        shared = _candidate(installed, LC_RELEASE=setting, CUTSW=1)
        e, ctx = gate._native_fuel_fixture(lambda _: shared, {})
        e.interrupts.enabled = True
        e.write_byte(latch, 0)
        e.write(port, 0x200)
        _speed(gate, e, variant, 0)
        gate._native_fuel_step(e, ctx, 135)
        assert launch._charge(gate, family, e, shared, 135)
        assert e.read_byte(0xD801) & 3 == 3
        e.write(port, 0)
        _speed(gate, e, variant, 10)
        assert launch._charge(gate, family, e, shared, 135) == hold
        assert e.read_byte(0xD801) & 3 == (2 if hold else 0)

        for spark in (0, 1):
            tune = _candidate(installed, LC_RELEASE=setting, LC_CUTTYPE=spark)
            e, ctx = gate._native_fuel_fixture(lambda _: tune, {})
            e.interrupts.enabled = True
            e.write_byte(latch, 0)
            e.write(port, 0x200)
            _speed(gate, e, variant, 0)
            _speed(gate, e, variant, 10)
            assert armed(e)
            gate._native_fuel_step(e, ctx, 135)
            assert launch._charge(gate, family, e, tune, 135)
            assert e.read_byte(0xD801) & 7 == (3 if spark else 5)
            if not spark:
                cp = e.reg.cp
                outputs = fuel._consumer(e, fuel.LAYOUTS[family], family, stage=1)
                e.reg.cp = cp
                assert outputs.count(0xDEAD) == 1
            e.write(port, 0)
            gate._native_fuel_step(e, ctx, 135)
            assert armed(e) == (hold or family in ("MS41.2", "MS41.3"))
            before = tuple(e.read_byte(a) for a in (0xD80C, 0xD80D, 0xD802, 0xD801))
            _speed(gate, e, variant, 10)
            assert armed(e) == hold
            assert (e.read_byte(0xD80C), e.read_byte(0xD80D)) == before[:2]
            assert e.read_byte(0xD802) & 0xBF == before[2] & 0xBF
            assert e.read_byte(0xD801) & 0xFD == before[3] & 0xFD
            assert launch._charge(gate, family, e, tune, 135)  # standalone still requested
            assert e.read_byte(0xD801) & 3 == (3 if spark and hold else 1)
            assert launch._charge(gate, family, e, tune, 126) == (spark and hold)
            gate._native_fuel_step(e, ctx, 120)
            assert not e.read_byte(0xD801) & 4
            _speed(gate, e, variant, 10, 127)
            assert not armed(e)
            e.write(port, 0x200)
            _speed(gate, e, variant, 4)
            assert armed(e)
