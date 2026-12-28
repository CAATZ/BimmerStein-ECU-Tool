"""Run installed V26 fuel arithmetic and Launch V23 arbitration on each reference."""

from . import verify_fixed_ipw as fuel
from . import verify_launch_v20 as launch
from . import verify_limiter_v25 as prior


def verify_native_injection(installed):
    gate, family, _, _, _, _ = installed
    p = dict(fuel.LAYOUTS[family], running_sync=0x1004)
    # Fixed oracles include the earlier T4 catch-up on 1437806.
    if family == "MS41.1":
        window, top = 2682, 2240
        crossover = ((6563, 3999), (6564, 4000), (6566, 4000))
    else:
        window, top = 3025, 2527
        crossover = ((5817, 3999), (5818, 4000), (5819, 4000))
    prior.verify_native_injection(installed, window=window, limited=window-1, trimmed=window-1, top=top-1)
    run = prior._injection_runner(installed)

    # Exercise every selectable percentage with unequal banks. These base
    # widths keep even the -80% case above the four native minimums.
    for state, period, ceiling, banks in (
        (0xA1, 4401, window, [1838, 1989]),
        (0xA2, 7500, 4000, [2247, 2157]),
    ):
        maximum = ((ceiling - 104) * 4096 - 1) // max(banks)
        for pct in range(-80, 81):
            q = ((100 + pct) * 4096 + 50) // 100
            e = run(banks, state=state, period=period, q=q if state == 0xA1 else 4096, lc=q)
            expected = [base * min(q, maximum) // 4096 for base in banks]
            assert fuel._values(e, p) == (expected, [n + 104 for n in expected], [0] * 6), (
                family, state, pct, fuel._values(e, p)
            )
            assert e.read_byte(0xD80C) == (0xA1 if pct else 0xA0)
            if pct % 32 == 0:
                gate._collect_executed_opcodes()

    # Nominal timer ticks below/at/above the 4000-tick crossover. Reserve
    # the final tick. Native demand at or above that budget must pass through.
    for period, ceiling in ((3676, top), (4401, window), *crossover, (7500, 4000), (65535, 4000)):
        budget = ceiling - 104 - 1
        for base in (budget - 1, budget, budget + 1):
            e = run([base] * 2, period=period)
            assert e.read_byte(0xD80C) == (0xA1 if base < budget else 0xA0)
            assert fuel._values(e, p)[1] == [max(base, budget) + 104] * 2

    # Peak trim on only the last cylinder must constrain both banks.
    e = run([2247] * 2, period=6818, latency=200, trims=[128] * 5 + [160], residual=123)
    assert fuel._consumer(e, p, family) == [4577] * 5 + [4999]  # T1 starts at 1000.
    for q in (0, 818, 7374, 65535):
        assert fuel._values(run([1541] * 2, q=q), p)[0] == [1541] * 2
    for latency in (window, window+1):
        assert fuel._values(run([1541] * 2, latency=latency), p)[0] == [1541] * 2


def _overlap(gate, family, image):
    """Use the native stage publisher, actual charge IRQ and T4 consumer."""
    p = dict(fuel.LAYOUTS[family], running_sync=0x1004)
    variant = gate._bound_variant(image)
    image = launch._calibrate(gate, family, image, dict(
        CUTSW=0, CUTRPM=130, CUT_HYST=1, LC_SW=0, LC_CUTTYPE=0,
        LC_MAXRPM=125, LC_HARDRPM=140, LC_FUEL_HYST_A=1, LC_FUEL_HYST_B=0,
        LC_ARMSPEED=5, LC_MAXSPEED=30, LC_MINTPS=128,
    ))
    image = fuel._tuned(gate, image, p, 4915, 4096)
    e, ctx = gate._native_fuel_fixture(lambda _: image, {})
    e.interrupts.enabled = True
    e.write_byte(p["rpm"], 130)
    gate._call_native(e, gate._NATIVE_FUEL_LAYOUTS[variant][2])
    stage = gate._native_fuel_step(e, ctx, 130)[0][0]
    assert stage == 1 and e.read_byte(0xD801) == 0xA4
    assert launch._charge(gate, family, e, image, 130)
    assert e.read_byte(0xD801) == 0xA5
    e.reg.r[0], e.reg.sp = 0xFA34, 0xFBF0
    e.write(p["flags"], 0x1004)
    e.write_byte(p["index"], 0)
    e.write(p["avg"], 1540)
    e.write(p["latency"], 104)
    for addr in p["banks"]:
        e.write(addr, 1541)
    for j in range(6):
        e.write_byte(0xDC28 + j, 128)
        e.write(p["delta"] + 2*j, 0)
    fuel._run(e, p["hook"], p["end"])
    return fuel._consumer(e, p, family, stage=stage)


def verify_launch_priority(installed):
    gate, family, raw, image, cut, lc = installed
    p = dict(fuel.LAYOUTS[family], running_sync=0x1004)
    # Keep the last defective revision pinned as newer pairs inherit the fix.
    suffix = cut["id"].removeprefix(cut["family_id"])
    ids = ["ignition_cut_v25" + suffix, "launch_control_v22" + suffix]
    old = gate.patch_ms41.build(raw, ids, allow_deprecated=True)[0]
    previous = _overlap(gate, family, gate._bind_image(old, gate._bound_variant(raw)))
    current = _overlap(gate, family, image)
    assert previous.count(0xDEAD) == 1 and previous.count(2953) == 5
    assert current == [0xDEAD if value == 0xDEAD else 2645 for value in previous]
    if cut["version"] in ("V27", "V28"):
        baseline_ids = ["ignition_cut_v26" + suffix, "launch_control_v23" + suffix]
        baseline = gate.patch_ms41.build(raw, baseline_ids, allow_deprecated=True)[0]
        assert _overlap(gate, family, gate._bind_image(baseline, gate._bound_variant(raw))) == current

    run = prior._injection_runner(installed)
    for q, launch_q in ((4915, 3277), (3277, 4915), (4915, 4096)):
        for state in range(0xA0, 0xA8):
            chosen = {0xA1: q, 0xA2: launch_q, 0xA3: launch_q}.get(state, 4096)
            base = 1541 * chosen // 4096
            e = run([1541] * 2, q=q, lc=launch_q, state=state)
            assert fuel._consumer(e, p, family) == [1000 + 104 + base] * 6
            assert e.read_byte(0xD80C) == (0xA0 if chosen == 4096 else 0xA1)

        # A1 -> A5 changes only the active fuel-stage bit. Recheck it at
        # publication, including the first correction and a six-trim refresh.
        for status, residual in ((0xA0, 0), (0xA1, 123), (0xA1, 0xFF80)):
            e = run([1541] * 2, q=q, status=status, residual=residual, change_to=0xA5)
            assert e.read_byte(0xD80C) == 0xA0
            assert fuel._values(e, p) == ([1541] * 2, [1645] * 2, [0] * 6)

        # Previously active correction -> fuel intervention -> standalone
        # spark again. Keep the same ECU and verify all six residuals clear.
        e = run([1541] * 2, q=q, state=0xA5, status=0xA1, residual=123)
        assert fuel._values(e, p) == ([1541] * 2, [1645] * 2, [0] * 6)
        assert e.read_byte(0xD80C) == 0xA0
        e.write_byte(0xD801, 0xA1)
        fuel._run(e, p["hook"], p["end"])
        assert e.read_byte(0xD80C) == 0xA1
        assert fuel._consumer(e, p, family) == [1104 + 1541 * q // 4096] * 6
