"""Focused V33/V30 execution at the ECT, speed, charge, timing and fuel hooks."""

from . import (
    patch_ms41,
    verify_fixed_ipw as injection,
    verify_launch_retard,
    verify_launch_v20,
    verify_launch_v25,
    verify_patch_ram,
)


def _publication(e, guard, latch, state, ect, fault, pending):
    # Run the installed CALLS or the original displaced MOVB. DPP0 and
    # DPP1 deliberately differ from the ordinary calibration mapping.
    e.reg.r[:] = [0x3100 + i * 17 for i in range(16)]
    e.reg.r[0] = 0xFA16
    e.reg.sp = 0xFBFA
    e.reg.dpp[:] = [6, 7, 0, 3]
    e.reg.mdl, e.reg.mdh, e.reg.mdc = 0x1234, 0xABCD, 0
    e.reg.psw.unpack(0x080A)
    address = guard["ect"]
    e.write(address - 2, 260)
    for a, v in ((0xFD30, fault), (0xFD50, 0), (0xFD07, 0), (guard["pending"], pending),
                 (address, ect), (0xD81E, 1), (0xD81F, 1), (0xD801, state),
                 (0xD802, 0xE5), (latch, 0x47)):
        e.write_byte(a, v)
    injection._run(e, guard["hook"], guard["hook"] + 4, 500)
    return (tuple(e.reg.r), tuple(e.reg.dpp), e.reg.psw.pack(), e.reg.cp, e.reg.sp,
            e.reg.mdl, e.reg.mdh, e.reg.mdc)


def _native(gate, family, image, stock, cut, launch, ignition, enabled):
    guard = cut["cave"]["coolant_guard"]
    latch = gate._launch_latch(image)
    variant = gate._bound_variant(image)
    for speed in ((False, True) if launch else (False,)):
        e, _ = gate._native_fuel_fixture(lambda _: image, {})
        e.write(0xD81E, 0x5511)
        e.write(0xD82E, 0x1337)
        e.write_byte(0xD801, 0xFF)
        if speed:
            verify_launch_v25._speed(gate, e, variant, 0, 192)
        else:
            verify_patch_ram._control(gate, e, family)
        assert e.read(0xD82E) == 0 and e.read_byte(0xD801) == 0xA0
        initial = 0x8686 if ignition else 0x86
        assert e.read(0xD81E) == (initial if enabled else 0)

    # ECT 193 trips only standalone. At 216 both ignition owners trip.
    # All cases must preserve the architectural effect of the original MOVB.
    for ect, fault, pending in ((193, 0, 0), (216, 0, 0), (170, 0x40, 0), (170, 0, 1), (170, 0, 0)):
        e, native = gate._emu(image), gate._emu(stock)
        state = 0xA3 if ignition else 0xA1
        args = guard, latch, state, ect, fault, pending
        assert _publication(e, *args) == _publication(native, *args), (family, args)
        solo = (0x83 if fault or pending else 0x82 if ect >= 192 else 1) if enabled else 0
        lc = (0x83 if fault or pending else 0x82 if ect >= 204 else 1) if enabled and ignition else 0
        assert e.read(0xD81E) == solo | (lc << 8), (family, args)
        expected = state - (1 if solo >= 128 else 0) - (2 if lc >= 128 else 0)
        assert e.read_byte(0xD801) == expected
        assert e.read_byte(0xD802) == (0xA5 if lc >= 128 else 0xE5)
        assert e.read_byte(latch) == (7 if lc >= 128 else 0x47)

        # Feed the published state to the foreground injection hook,
        # starting from a previously published fuel correction.
        layout = dict(injection.LAYOUTS[family], running_sync=0x1004)
        fuel = injection._seed(gate, image, layout, state=e.read_byte(0xD801), status=0xA1)
        fuel.write(0xD81E, e.read(0xD81E))
        injection._run(fuel, layout["hook"], layout["end"])
        banks, timers, deltas = injection._values(fuel, layout)
        demand = [625, 750] if expected & 2 else [750, 900] if expected & 1 else [500, 600]
        assert banks == demand and timers == [v + 100 for v in demand] and deltas == [0] * 6
        assert fuel.read_byte(0xD80C) == (0xA1 if expected & 3 else 0xA0)


def _consumers(gate, family, image, launch, ignition):
    variant = gate._bound_variant(image)
    latch = gate._launch_latch(image)
    for solo, lc in ((0, 0), (1, 1), (0x82, 1), (1, 0x83), (0x84, 0x82), (0x83, 0x84)):
        e, _ = gate._native_fuel_fixture(lambda _: image, {})
        e.write(0xD81E, solo | (lc << 8))
        if launch:
            e.write_byte(0xD801, 0xA2)
            e.write_byte(0xD802, 0x40)
            e.write_byte(latch, 64)
            verify_launch_v25._speed(gate, e, variant, 0, 192)
            assert bool(e.read_byte(latch) & 64) == (not ignition or lc < 128)
            assert bool(e.read_byte(0xD802) & 64) == (ignition and lc < 128)
        owners = (1 if solo < 128 else 0) | (2 if ignition and lc < 128 else 0)
        e.interrupts.enabled = True
        for rpm in (125, 126, 124, 122):
            if ignition:
                # Stale arm and hold-through-rollout bits cannot override
                # a denial at the charge transaction.
                e.write_byte(0xD802, 0x40)
                e.write_byte(latch, 64)
            omitted = verify_launch_v20._charge(gate, family, e, image, rpm)
            assert omitted == (bool(owners) and rpm >= 124), (family, solo, lc, rpm)
            assert e.read_byte(0xD801) & 3 == (owners if rpm >= 124 else 0)
        e.write_byte(0xD82E, 16)
        assert verify_launch_v20._charge(gate, family, e, image, 124, 3) == bool(owners)
        assert e.read_byte(0xD801) & 3 == 0
        fuel = launch and not ignition
        owner = 1 if fuel else 2 if owners & 2 else 3 if owners & 1 else 0
        angles, _, _, e = verify_launch_retard.run_timing(
            image, variant, gate._load_emulator, ordinary=112, rpm_value=125 if fuel else 124,
            extra_bytes=[(0xD81E, solo), (0xD81F, lc)], return_emu=True)
        assert e.read_byte(0xD804) == owner
        assert [v for _, v in angles] == [(112, 132, 132, 128)[owner]] * 2


def verify(gate, family, image, cut, launch):
    stock = gate._cut_reference(family)
    variant = gate._bound_variant(image)
    values = dict(gate.A_THRESHOLDS, CUTSW=0, CUTRPM=125, CUT_HYST=1,
                  CUT_MODE=0, CUT_IGN_ANGLE=127, CUT_RETARD_RANGE=6, CUT_TRANSITION=0,
                  CUT_PROGRESSIVE_RANGE=6, CUT_PROGRESSIVE_MAX=6, CUT_FUEL_PCT=6144,
                  LC_SW=0, LC_MAXRPM=125, LC_HARDRPM=128, LC_HYST=1, LC_MODE=0,
                  LC_CUT_IGN_ANGLE=123, LC_RETARD_RANGE=6, LC_TRANSITION=0,
                  LC_FUEL_HYST_A=2, LC_FUEL_HYST_B=1, LC_FUEL_MODE=0, LC_IGN_ANGLE=123,
                  LC_PROGRESSIVE_RANGE=6, LC_PROGRESSIVE_MAX=6, LC_FUEL_PCT=5120)
    for ignition in ((False, True) if launch else (False,)):
        for enabled in (False, True):
            values.update(LC_CUTTYPE=int(ignition), CUT_MAX_ECT=192 if enabled else 255,
                          LC_MAX_ECT=204 if enabled else 255)
            data = bytearray(image)
            for patch in ((cut, launch) if launch else (cut,)):
                for key, addr in patch["cave"]["cals"].items():
                    if key in values:
                        width = 2 if key.endswith("_FUEL_PCT") else 1
                        data[addr:addr + width] = values[key].to_bytes(width, "little")
                start, curve = patch_ms41.progressive_payload(data, patch)
                data[start:start + len(curve)] = curve
            tuned = gate._bind_image(gate.checksum.correct_checksums(data)[0], variant)
            _native(gate, family, tuned, stock, cut, launch, ignition, enabled)
            if enabled:
                _consumers(gate, family, tuned, launch, ignition)
