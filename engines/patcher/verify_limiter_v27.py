"""Directed installed-code checks for V27 uncapped bank correction."""

from . import build_v27, verify_fixed_ipw as fuel, verify_limiter_v25 as prior


def verify_standalone(installed):
    _, family, _, _, _, _ = installed
    p = fuel.LAYOUTS[family]
    run = prior._injection_runner(installed)
    # Leave the absent Launch calibration erased.
    e = run([4500, 6000], q=7373, lc=0xFFFF, period=0)
    assert fuel._values(e, p) == ([8100, 10800], [8204, 10904], [0] * 6)
    assert e.read_byte(0xD80C) == 0xA1


def _verify_arithmetic(run, family, p):
    # +50% on one bank only reaches the specified numeric boundary.
    # Both banks must pass or both fall back, including an old correction.
    for bank in range(2):
        raw = [1500, 1500]
        raw[bank] = 43620
        for latency in (105, 106):
            e = run(raw, q=6144, latency=latency, trims=64, status=0xA1, residual=123)
            expected = [n * 3 // 2 for n in raw] if latency == 105 else raw
            assert e.read_byte(0xD80C) == (0xA1 if latency == 105 else 0xA0)
            assert fuel._values(e, p) == (
                expected, [n + latency for n in expected],
                [(n * 3 // 4 - n) & 65535 for n in expected] * 3,
            )

    # 32,000 * 1.5 * (128 + 220) / 256 = 65,250. Exercise every
    # partial-stack unwind and a T1 wrap at the last admissible tick.
    for channel in range(6):
        trims = [128] * 6
        trims[channel] = 220
        for latency in (285, 286):
            e = run([32000] * 2, q=6144, latency=latency, trims=trims,
                    status=0xA1, residual=0xFF80)
            accepted = latency == 285
            base = 48000 if accepted else 32000
            assert e.read_byte(0xD80C) == (0xA1 if accepted else 0xA0)
            assert fuel._values(e, p)[0] == [base] * 2
            expected = [1000 + base + latency] * 6
            expected[channel] = (1000 + base * 348 // 256 + latency) & 65535
            assert fuel._consumer(e, p, family) == expected

    # Native scale/trim products saturate at FFFF. Even one more tick
    # of latency would make the final modular compare unsafe.
    for raw, q, trim in ((40000, 7373, 128), (32000, 6144, 255)):
        for latency in (0, 1):
            e = run([raw] * 2, q=q, trims=trim, latency=latency)
            assert e.read_byte(0xD80C) == (0xA0 if latency else 0xA1)
            if latency:
                assert fuel._values(e, p)[0] == [raw] * 2
            else:
                assert fuel._consumer(e, p, family) == [999] * 6


def _verify_publication(installed):
    gate, family, _, image, _, _ = installed
    p = dict(build_v27.operands(family), running_sync=0x1004)
    tuned = fuel._tuned(gate, image, p, 7373, 4096)
    # Change a live input immediately before SCXT. A period change is
    # irrelevant. A latency change discards preparation and clears old trims.
    for address in (0xFA74, p["latency"]):
        e = fuel._seed(gate, tuned, p, status=0xA1, latency=104)
        changed = False

        def trace(pc, op):
            nonlocal changed
            if not changed and p["base"] <= pc < p["timing"] and op == 0xC6:
                e.write(address, 0 if address == 0xFA74 else 120)
                changed = True

        e.cpu.set_trace(trace)
        fuel._run(e, p["hook"], p["end"])
        e.cpu.set_trace(None)
        assert changed
        if address == 0xFA74:
            assert fuel._values(e, p) == ([900, 1080], [1004, 1184], [0] * 6)
            assert e.read_byte(0xD80C) == 0xA1
        else:
            assert fuel._values(e, p) == ([500, 600], [620, 720], [0] * 6)
            assert e.read_byte(0xD80C) == 0xA0

    # A clean release skips the six-channel loop but still publishes the
    # timer pair before re-enabling interrupts and resuming stock code.
    e = fuel._seed(gate, tuned, p, state=0xA0, status=0xA1)
    for j in range(6):
        e.write(p["delta"] + 2*j, 0)
    e.write(p["ta"], 1000)
    e.write(p["tb"], 1180)
    seen_split = False

    def observe(pc, op):
        nonlocal seen_split
        if p["base"] <= pc < p["timing"]:
            assert op != 0x1B  # MULU in the trim loop
            if e.read(p["ta"]) == 600 and e.read(p["tb"]) == 1180:
                assert not e.reg.psw.IEN
                seen_split = True

    e.cpu.set_trace(observe)
    fuel._run(e, p["hook"], p["resume"])
    e.cpu.set_trace(None)
    assert seen_split and e.reg.psw.IEN and e.read_byte(0xD80C) == 0xA0
    assert fuel._values(e, p) == ([500, 600], [600, 700], [0] * 6)


def verify_native_injection(installed):
    gate, family, raw, _, _, _ = installed
    p = build_v27.operands(family)
    run = prior._injection_runner(installed)
    for state, banks in ((0xA1, [1838, 1989]), (0xA2, [2247, 2157])):
        for pct in range(-80, 81):
            q = ((100 + pct) * 4096 + 50) // 100
            e = run(banks, state=state, period=3676, q=q if state == 0xA1 else 4096, lc=q)
            expected = [n * q // 4096 for n in banks]
            assert fuel._values(e, p) == (expected, [n + 104 for n in expected], [0] * 6), (
                family, state, pct, fuel._values(e, p)
            )
            avg = sum(n >> 1 for n in expected) if pct else 400
            assert e.read(p["avg"]) == avg + 104
            assert e.read_byte(0xD80C) == (0xA1 if pct else 0xA0)
            if pct % 32 == 0:
                gate._collect_executed_opcodes()
        for invalid in (0, 818, 7374, 65535):
            e = run(banks, state=state, q=invalid, lc=invalid)
            assert fuel._values(e, p)[0] == banks and e.read_byte(0xD80C) == 0xA0

    for period in (0, 3676, 4401, 7500, 65535):
        e = run([2247] * 2, period=period, latency=200, trims=[128] * 5 + [160], residual=123)
        assert fuel._consumer(e, p, family) == [5244] * 5 + [5749]

    trims = [160, 128, 64, 128, 144, 112]
    e = run([1531, 1838], trims=trims, residual=0xFFFF)
    banks, timers, deltas = fuel._values(e, p)
    assert banks == [2755, 3308] and timers == [2859, 3412]
    assert deltas == [(fuel._corrected(banks[j % 2], t) - banks[j % 2]) & 65535
                      for j, t in enumerate(trims)]
    assert fuel._values(run([500, 600], residual=0xF000), p)[2] == [0] * 6
    for address, value in ((p["flags"], 0x1104), (0xFD02, 4), (0xFD02, 8),
                           (0xFD00, 4096), (p["supp1"], 1), (p["supp2"], 1)):
        assert fuel._values(run([500, 600], writes=[(address, value)]), p)[0] == [500, 600]
        assert fuel._values(run([500, 600], q=2048, writes=[(address, value)]), p)[0] == [250, 300]
    assert fuel._values(run([500, 600], change_to=0xA2), p)[0] == [500, 600]
    assert fuel._values(run([0, 5], q=819), p)[0] == [0, 5]
    minimum = int.from_bytes(raw[0x14000 + p["minimum"]:][:2], "little")
    assert fuel._values(run([100, 100], q=819), p)[0] == [minimum] * 2
    assert fuel._consumer(run([500, 600]), p, family, inhibit=True) == [0xDEAD] * 6

    # Keep the V25 negative residual/T4 race. A request between fuel visits
    # cannot retroactively change the commands visible to an interrupt.
    for state, status, residual, command in (
        (0xA0, 0xA0, -562, 2785), (0xA1, 0xA0, -562, 1436), (0xA0, 0xA1, -113, 2785)
    ):
        e = run([2247] * 2, q=819, trims=64, latency=100, state=state, status=status,
                residual=residual & 65535, interrupt_publish=state == 0xA1 and family == "MS41.3")
        e.write_byte(0xD801, state ^ 1)
        assert fuel._consumer(e, p, family) == [command] * 6

    _verify_arithmetic(run, family, p)
    _verify_publication(installed)
    gate._collect_executed_opcodes()
