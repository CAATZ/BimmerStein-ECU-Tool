"""Run the installed spark and fuel paths on a single hash-bound V25 pair."""

from . import build_v25 as builder


def _injection_runner(installed):
    """Run one installed fuel transaction, including its native continuation."""
    from . import verify_fixed_ipw as fuel

    gate, family, _, image, _, _ = installed
    p = dict(builder.LAYOUTS[family], running_sync=0x1004)
    timing = builder.operands(family)["timing"]

    def run(
        banks,
        q=7373,
        trims=128,
        period=4401,
        latency=104,
        state=0xA1,
        lc=4096,
        status=0xA0,
        residual=0,
        writes=(),
        source=image,
        change_to=None,
        interrupt_publish=False,
    ):
        tune = fuel._tuned(gate, source, p, q, lc)
        e = fuel._seed(gate, tune, p, trim=trims, state=state, period=period, latency=latency, status=status)
        e.reg.r[0], e.reg.sp = 0xFA34, 0xFBF0
        for n in range(6):
            e.write(p["delta"] + 2 * n, residual)
        for address, value in (*zip(p["banks"], banks), *writes):
            e.write(address, value)
        before = tuple(e.reg.r)
        stack = []
        requested = served = changed = False
        if interrupt_publish:
            # Start with a native 2247+100 timer and a stale -562 trim.
            for address in p["timers"]:
                e.write(address, 2347)
            e.write(0xFF64, 0x57)  # T4 enabled at level 5
            e.traps.enable_vectoring()

        def trace(pc, op):
            nonlocal requested, served, changed
            if interrupt_publish:
                _, timers, offsets = fuel._values(e, p)
                commands = tuple((timers[j % 2] + offsets[j]) & 65535 for j in range(6))
                if not requested and commands[0] != commands[1]:
                    # Interrupt between the first timer write and the six delta writes.
                    assert not e.reg.psw.IEN
                    e.interrupts.request("T4")
                    requested = True
                if e.reg.psw.IEN:
                    assert commands in ((1785,) * 6, (436,) * 6)
                if pc == 0x90 and e.reg.psw.ILVL == 5:
                    assert requested and commands == (436,) * 6
                    served = True
                if e.reg.psw.ILVL == 5 or e.reg.cp != 0xFC00:
                    return
            stack.append((e.reg.sp, e.reg.r[0]))
            # Change the source at SCXT PSW immediately before publication.
            if change_to is not None and not changed and p["base"] <= pc < timing and op == 0xC6:
                e.write_byte(0xD801, change_to)
                changed = True

        e.cpu.set_trace(trace)
        fuel._run(e, p["hook"], p["end"])
        e.cpu.set_trace(None)
        assert not interrupt_publish or served
        assert change_to is None or changed
        assert all(e.reg.r[i] == before[i] for i in (*range(4), *range(6, 12), 14, 15))
        assert e.reg.sp == 0xFBF0 and e.reg.dpp[0] == 4 and not e.reset_count
        assert min(a for a, b in stack) >= 0xFBE0 and min(b for a, b in stack) >= 0xFA18
        assert e.read(p["prev"]) == 400
        return e

    return run


def verify_native_injection(installed, *, window=3300, limited=3299, trimmed=3298, top=2756):
    """Shared V25/V26 controls, with explicit expected widths for each revision."""
    from . import verify_fixed_ipw as fuel

    _, family, raw, _, _, _ = installed
    p = dict(builder.LAYOUTS[family], running_sync=0x1004)
    run = _injection_runner(installed)
    for base, period, trims, expected in (
        (1838, 7500, 128, 3412),
        (1541, 4401, 128, min(2877, window - 1)),
        (1838, 4401, 128, limited),
        (1838, 4401, [128] * 5 + [144], trimmed),
        (1541, 3676, 128, top),
    ):
        e = run([base] * 2, period=period, trims=trims)
        assert max(fuel._consumer(e, p, family)) - 1000 == expected
    for state in (0xA0, 0xA1, 0xA2, 0xA3, 0xA4):
        q = 4096 if state == 0xA1 else 7373
        assert fuel._values(run([450, 500], q=q, state=state), p) == fuel._values(
            run([450, 500], source=raw), p
        )
    e = run([1531, 1838], trims=[160, 128, 64, 128, 144, 112], residual=0xFFFF)
    banks, times, deltas = fuel._values(e, p)
    budget = ((window - 104) * 256 - 1) // 288
    factor = ((budget + 1) * 4096 - 1) // 1838
    assert banks == [n * factor // 4096 for n in (1531, 1838)]
    assert times == [n + 104 for n in banks]
    assert deltas == [
        (fuel._corrected(banks[j % 2], t) - banks[j % 2]) & 65535
        for j, t in enumerate([160, 128, 64, 128, 144, 112])
    ]
    assert fuel._values(run([500, 600], residual=0xF000), p)[2] == [0] * 6
    for writes in (
        ((p["flags"], 0x1104),),
        ((0xFD02, 4),),
        ((0xFA74, 0),),
        ((0xFD00, 4096),),
        ((p["timers"][1] + 2, 1),),
        ((p["timers"][1] + 4, 1),),
    ):
        assert fuel._values(run([500, 600], writes=writes), p)[0] == [500, 600]
    assert fuel._values(run([500, 600], change_to=0xA2), p)[0] == [500, 600]
    assert fuel._values(run([4500, 6000]), p)[0] == [4500, 6000]
    assert fuel._values(run([0, 5], 819), p)[0] == [0, 5]
    minimum = int.from_bytes(raw[0x14000 + builder.operands(family)["minimum"] :][:2], "little")
    assert fuel._values(run([100, 100], 819), p)[0] == [minimum] * 2
    # A spark request entirely between two foreground visits cannot change
    # previously prepared timer commands. The same lag applies on release.
    brief = run([2247] * 2, 819, 64, state=0xA0, latency=100, residual=(-562) & 65535)
    brief.write_byte(0xD801, 0xA1)
    assert fuel._consumer(brief, p, family) == [2785] * 6
    brief.write_byte(0xD801, 0xA0)
    e = run([2247] * 2, 819, 64, latency=100, residual=(-562) & 65535,
            interrupt_publish=family == "MS41.3")
    e.write_byte(0xD801, 0xA0)
    assert fuel._consumer(e, p, family) == [1436] * 6
    released = run([2247] * 2, 819, 64, latency=100, state=0xA0, status=0xA1, residual=(-113) & 65535)
    assert fuel._consumer(released, p, family) == [2785] * 6
    inhibited = run([500, 600])
    assert fuel._consumer(inhibited, p, family, inhibit=True) == [0xDEAD] * 6


def verify_both_timing_events(installed):
    from . import verify_launch_retard as vr, verify_v21_timing

    gate, family, raw, image, cut, launch = installed
    variant = gate._bound_variant(raw)
    cals = {**cut["cave"]["cals"], **launch["cave"]["cals"]}
    for prefix in ("CUT", "LC"):
        for mode in (0, 1, 255):
            for progressive in (0, 1):
                tune = bytearray(image)
                for key, value in dict(
                    CUTSW=0,
                    CUTRPM=125,
                    CUT_HYST=1,
                    LC_SW=0 if prefix == "LC" else 255,
                    LC_CUTTYPE=1,
                    LC_MAXRPM=125,
                    LC_HYST=1,
                    LC_ARMSPEED=5,
                    LC_MAXSPEED=30,
                    LC_MINTPS=128,
                    CUT_IGN_ANGLE=79,
                    LC_CUT_IGN_ANGLE=79,
                    CUT_MODE=0,
                    **{prefix + "_TRANSITION": progressive},
                ).items():
                    tune[cals[key]] = value
                tune[cals[prefix + "_MODE"]] = mode
                if mode == 255:
                    tune[cals["CUT_MODE"]] = 255
                for band in (6, 1):
                    tune[cals["CUT_RETARD_RANGE"]] = tune[cals[prefix + "_RETARD_RANGE"]] = band
                    candidate = gate._bind_image(tune, variant)
                    for rpm in (118, 119, 122, 124, 125, 118):
                        native = 162 if rpm != 122 else 168
                        target = 176 if mode == 0 else native + 20
                        expected = native
                        if mode != 255 and 125 - band <= rpm < 125:
                            expected = (
                                native + (target - native) * (rpm - 119) // 5
                                if progressive and band > 1
                                else target
                            )
                        angles, _, _ = vr.run_timing(
                            candidate, variant, gate._load_emulator, ordinary=native, rpm_value=rpm
                        )
                        assert [a for pc, a in angles] == [expected] * 2, (
                            prefix,
                            mode,
                            progressive,
                            band,
                            rpm,
                        )
                if mode == 0:
                    angles = vr.run_timing(
                        candidate, variant, gate._load_emulator, ordinary=210, rpm_value=124
                    )[0]
                    assert [a for pc, a in angles] == [210] * 2
                if mode == 1 and progressive:
                    for hook in vr.LAYOUTS[variant][3]:
                        assert verify_v21_timing._event(
                            gate, candidate, hook, inject=True, nested_bank=0xFDB8
                        )[1] == (18, 19)
    for mode, expected in ((1, 182), (0, 176), (255, 162)):
        tune = bytearray(image)
        for key, value in dict(
            LC_SW=0,
            LC_CUTTYPE=0,
            LC_MAXRPM=125,
            LC_HARDRPM=128,
            LC_ARMSPEED=5,
            LC_MAXSPEED=30,
            LC_MINTPS=128,
            LC_FUEL_MODE=mode,
            LC_IGN_ANGLE=79,
        ).items():
            tune[cals[key]] = value
        angles = vr.run_timing(gate._bind_image(tune, variant), variant, gate._load_emulator, ordinary=162)[0]
        assert [a for pc, a in angles] == [expected] * 2
