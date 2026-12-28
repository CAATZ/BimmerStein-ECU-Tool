"""Execute V20 0102 handoffs, CC15 captures and knock-fault fallback on the native CPU."""
from typing import NamedTuple

from . import verify_knock_guard as k


class _Capture(NamedTuple):
    vectors: int
    window: list
    software_clears: list
    raw: int
    snapshot: int


def _rom(image, pc, length):
    return bytes(image[(pc + n) ^ 0x4000] for n in range(length))


def enable_cc6(emu, family):
    """Run the stock interrupt-enable owner once during fixture initialization."""
    from .v21_cc6 import ENABLE
    enable = ENABLE[family]
    k._run(emu, enable, enable + 4)
    assert emu.read(0xFF84) & 0x7F == 0x71


def _capture(gate, image, layout, phase, window, *, high=False, second=None, edges=(),
             reply=None, charge=None, cc6_at=None, omitted=True, timer_phase=0,
             read_times=None, overwritten=False, launch_armed=None, prior_request=None,
             timed_reply=None, observe=None):
    """Compare the actual CC15 vector, port transitions and optional ASC1 PEC preemption."""
    emu = k._seed(gate, image, layout)
    raw = layout["raw"]
    pc = 0x7C
    for _ in range(2):
        jump = _rom(image, pc, 4)
        assert jump[0] == 0xFA
        pc = jump[1] << 16 | int.from_bytes(jump[2:], "little")
    context = _rom(image, pc, 4)
    assert context[:2] == bytes.fromhex("c608")
    bank = int.from_bytes(context[2:], "little")
    emu.reg.sp = 0xFC00
    emu.reg.stkov, emu.reg.stkun = 0xFB64, 0xFC00
    emu.traps.enable_vectoring()
    for off, value in ((0, phase), (2, 0xE700), (4, 0xE704), (6, 0xE708)):
        emu.write(bank + off, value)
    for addr, value in ((0xFF58, 0xA000), (0xFF96, 0x6A), (0xFF50, 0 if prior_request is not None else 0x4340),
                        (0xFD00, 0), (layout["sync"], 0), (0xFA90, window), (raw, 0x0253)):
        emu.write(addr, value)
    emu.write(0xFFC4, (emu.read(0xFFC4) & ~16) | (16 if high else 0))
    for ptr in range(0xE000, 0xE600, 2):
        emu.write(ptr, 0x00CC)
    emu.write(0xE600, 0x00FA)
    emu.write(0xE602, 0xE000)
    if reply is not None or timed_reply is not None:
        prior = layout["snapshots"][-1]
        k._run(emu, prior, prior + 14)
        k._run(emu, layout["request"], layout["request"] + 0x1C)
        if timed_reply is not None:
            assert reply is None and prior_request is not None and not timer_phase
            assert emu.read(0xFDE2) == raw and emu.read(0xFEC0) == 0x302
            emu.cpu._advance_state_times(1700)
            first_byte = emu.cpu.state_times
        emu.asc1.rx_inject([0x56])
        emu.interrupts.request("ASC1_RX")
        assert emu.interrupts.pec.service_request(0xFF74)
    if charge:
        family, paired, rpm, marker, pin82 = charge
        # Run the genuine native CC6 enable owner before its first delivered
        # IRQ. This also executes the installed calibration latch on V21.
        enable_cc6(emu, family)
        emu.write_byte(0xFF04, 0xFF)
        emu.write_byte(0xFA5F, 0)
        demand = (0xA3 if pin82 else 0xA2) if paired else 0xA1
        requested = omitted if prior_request is None else prior_request
        emu.write_byte(0xD801, demand if requested else 0xA0)
        if pin82:
            emu.write(0xFD50 if family == "MS41.0" else 0xFD60, 0x80)
        eligible = paired and (requested if launch_armed is None else launch_armed)
        emu.write_byte(0xD802, 0x40 if eligible else 0)
        emu.write_byte(0xFD80 if family == "MS41.0" else 0xFDB6,
                       0x40 if launch_armed is not False else 0)
        emu.write_byte(0xD805, marker)
        emu.write_byte(0xD803, 0xC3 if marker == 0xE7 else 0xC0)
        # V21 can publish its charge selector with native scaled RPM. Run its
        # writer and the matched stock control with the same raw input.
        from .v21_cc6 import RPM_PUBLISH
        rpm_site = RPM_PUBLISH[family]
        if prior_request is not None or _rom(image, rpm_site, 1) == b"\xfa":
            saved_r5, saved_psw = emu.reg.r[5], emu.reg.psw.pack()
            emu.reg.r[5] = rpm
            k._run(emu, rpm_site, rpm_site + 4)
            emu.reg.r[5] = saved_r5
            emu.reg.psw.unpack(saved_psw)
            assert emu.read_byte(layout["rpm"]) == rpm
        else:
            emu.write_byte(layout["rpm"], rpm)
    cc6_requested = False
    emu.interrupts.enable()
    emu.cpu.csp, emu.cpu.ip = 0, 0xE000
    before = (tuple(emu.reg.r), emu.reg.sp, emu.reg.cp, tuple(emu.reg.dpp), emu.reg.psw.pack())
    captures = []
    commits = []

    def tooth():
        assert emu.inject_edge("CC15", rising=False)
        captures.append(emu.read(0xFE9E))

    if prior_request is not None:
        # Start the matched capture clock after each image has run its own
        # initialization, so the first tooth has the same timer and prescaler.
        assert emu.read(0xFE52) == 0
        if timed_reply is not None:
            # Match both PEC arrivals to the input tooth. The first byte
            # precedes it, with 64 us between words at the modeled clock.
            wait = first_byte + 768 - timed_reply - emu.cpu.state_times
            assert wait > 0
            emu.cpu._advance_state_times(wait)
        emu.write(0xFF50, 0x4340)
    if timer_phase:
        emu.cpu._advance_state_times(timer_phase)
    tooth()
    start = emu.cpu.state_times
    if read_times is not None:
        # A single-edge control has no debugger reads of FE9E after tooth().
        assert second is None and not edges
        read = emu.mem._window_read

        def record_read(address):
            if address == 0xFE9E and emu.reg.psw.ILVL >= 10:
                read_times.append(emu.cpu.state_times - start)
            return read(address)

        emu.mem._window_read = record_read
    edge_times = (second,) if second is not None else edges
    events = [(instant, "CC15") for instant in edge_times]
    if timed_reply is not None:
        events.append((timed_reply, "ASC1_RX"))
        events.sort()
    if cc6_at is not None:
        assert charge
        events.append((cc6_at, "CC6"))
        events.sort()
    next_event = 0
    advance = emu.cpu._advance_state_times

    def advance_with_events(states):
        nonlocal next_event, cc6_requested
        stop = emu.cpu.state_times + states
        while next_event < len(events) and start + events[next_event][0] <= stop:
            instant, source = events[next_event]
            remaining = start + instant - emu.cpu.state_times
            if remaining:
                advance(remaining)
            if source == "CC15":
                tooth()
            elif source == "ASC1_RX":
                assert emu.cpu.state_times - first_byte == 768
                emu.asc1.rx_inject([3])
                emu.interrupts.request("ASC1_RX")
            else:
                emu.interrupts.request("CC6")
                cc6_requested = True
            next_event += 1
        if stop > emu.cpu.state_times:
            advance(stop - emu.cpu.state_times)

    if events:
        # Deliver the same pin events even if they fall inside different
        # instructions on the two images under comparison.
        emu.cpu._advance_state_times = advance_with_events
    port = high
    changes, software_clears, vector_acks = [], [], []
    end = 650 + (edge_times[-1] if edge_times else 0)
    while emu.cpu.state_times - start < end:
        clock = emu.cpu.state_times - start
        if charge and cc6_at is None and not cc6_requested and emu.cpu.pc == layout["snapshots"][0]:
            emu.interrupts.schedule_irq("CC6", after=1)
            cc6_requested = True
        if reply is not None and clock >= reply:
            emu.asc1.rx_inject([3])
            emu.interrupts.request("ASC1_RX")
            reply = None
        previous_writes = len(emu.mem.writes)
        previous_vectors = len(emu.interrupts.entries)
        level = emu.reg.psw.ILVL
        emu.cpu.step()
        writes = emu.mem.writes[previous_writes:]
        if len(emu.interrupts.entries) > previous_vectors and emu.interrupts.entries[-1][1] == "CC15":
            assert ("b", 0xFF96, 0x006A) in writes  # Hardware clears IR on vector entry.
            vector_acks.append(emu.cpu.state_times - start)
        if level >= 10:
            for kind, addr, value in writes:
                if kind == "w" and addr == 0xFF96 and value == 0x006A:
                    software_clears.append(clock)
                if kind == "w" and addr == 0xFA78:
                    commits.append(value)
        current = bool(emu.read(0xFFC4) & 16)
        if current != port:
            # Exclude arbitration after the instruction that drove P3.4.
            changes.append((clock + emu.cpu.last_state_times, current))
            port = current
    vectors = sum(entry[1] == "CC15" for entry in emu.interrupts.entries)
    assert len(vector_acks) == vectors and emu.read(0xFF96) == 0x006A, (
        "CC15 request acknowledgement", captures, vector_acks, software_clears)
    assert len(set(captures)) == len(captures), ("fixture needs distinct hardware timestamps", captures)
    expected_stamps = captures[1:] if overwritten else captures
    assert commits == expected_stamps and len(expected_stamps) == vectors, (
        "CC15 timestamp/order", captures, commits, vectors)
    if phase == 1:  # All phase-1 fixtures end before the next gap.
        assert emu.read_byte(bank) == phase + vectors, ("CC15 phase", captures, commits, emu.read_byte(bank))
    assert (tuple(emu.reg.r), emu.reg.sp, emu.reg.cp, tuple(emu.reg.dpp), emu.reg.psw.pack()) == before
    if charge:
        assert cc6_requested and sum(event[1] == "CC6" for event in emu.interrupts.entries) == 1
        assert bool(emu.read_byte(0xD802) & 0x20) == omitted
        assert (emu.read_byte(0xFF04) == 0xFF) == omitted, "coil charge output"
        if omitted:
            assert emu.read(0xD806) == 0x0300 and emu.read(0xD80A) == 0
    result = _Capture(vectors, changes, software_clears, emu.read(raw), emu.read(raw + 2))
    if observe is not None:
        emu.cpu._advance_state_times = advance
        emu.interrupts.enabled = False
        observe(emu, layout)
    return result


def _match_window(family, case, observed, expected):
    assert observed.window == expected.window, (family, case, "P3.4 window", observed.window, expected.window)
    assert (observed.vectors, observed.raw, observed.snapshot) == (expected.vectors, expected.raw, expected.snapshot), (
        family, case, "CC15 vectors and knock publication", observed, expected)


def _request_races(gate, image, stock, layout):
    # Deliver a second distinct hardware timestamp just before, on and just
    # after the vulnerable stock clear and any explicit clear in the new path.
    # The early Timer 1 tick distinguishes both edges even for an early ACK.
    clear_times = set(_capture(gate, stock, layout, 1, 0x0902, timer_phase=63).software_clears)
    sample_times = []
    probe = _capture(gate, image, layout, 1, 0x0902, timer_phase=63, read_times=sample_times)
    clear_times.update(probe.software_clears)
    assert clear_times and sample_times
    first = sample_times[0]
    # At/before the operand read, the one-deep latch contains the newer
    # timestamp already. It must be retired once without advancing twice.
    # An edge one state into the read instruction still needs its own vector.
    for instant in (first-1, first, first+1):
        _capture(gate, image, layout, 1, 0x0902, second=instant, timer_phase=63, overwritten=instant<=first)
    times = {instant + shift for instant in clear_times for shift in (-1, 0, 1)}
    for instant in sorted(times):
        _capture(gate, image, layout, 1, 0x0902, second=instant, timer_phase=63)
    return 3 + len(times)


def _cc6_windows(gate, family, image, stock, layout, suffix, paired):
    from .verify_launch_v20 import _calibrate

    for rpm in (4000, 6816):
        slot = 12_000_000 / rpm
        # A continuous opening/closing window and a separate CC6 collision
        # on the closing edge. Every edge is timed from the same input tooth.
        windows = ((0x0402, False, (round(slot), round(2 * slot))), (0x0200, True, ()))
        for omitted in (False, True):
            switch = 0 if omitted else 255
            values = dict(CUTSW=255 if paired else switch, LC_SW=switch if paired else 255,
                          LC_CUTTYPE=1, LC_MAXRPM=rpm // 32, CUTRPM=rpm // 32, LC_HYST=0, CUT_HYST=0)
            candidate = _calibrate(gate, family, image, values)
            for marker in ((0, 0xA7, 0xE7) if omitted else (0,)):
                for window, high, edges in windows:
                    # State 65 is the end of the native crank snapshot instruction
                    # in this supplied phase-1 trace. Keep the input time fixed
                    # if another image moves the snapshot or its next boundary.
                    options = dict(high=high, edges=edges, cc6_at=65, charge=(family, paired, rpm // 32, marker, False),
                                   prior_request=omitted)
                    # The stock coil fires even when V21 omits its charge. Both
                    # images must still deliver the stock physical knock window.
                    expected = _capture(gate, stock, layout, 1, window, omitted=False, **options)
                    assert [value for _, value in expected.window] == ([False] if high else [True, False])
                    observed = _capture(gate, candidate, layout, 1, window, omitted=omitted, **options)
                    yield ("CC6", rpm, paired, omitted, marker, hex(window)), observed, expected
        # At the entry RPM a clean inactive pin/disarmed latch must still
        # deliver at the stock clocks. This V21-only matrix also checks the
        # native publication just below that boundary while the source is on.
        settings = dict(CUTSW=255 if paired else 4, LC_SW=0 if paired else 255,
                        LC_CUTTYPE=1, LC_MAXRPM=rpm // 32, CUTRPM=rpm // 32,
                        LC_HYST=0, CUT_HYST=0)
        candidate = _calibrate(gate, family, image, settings)
        for active in (False, True):
            raw = rpm // 32 - int(active)
            for word, high, edges in windows:
                options = dict(high=high, edges=edges, cc6_at=65, omitted=False, prior_request=False,
                               launch_armed=paired and active, charge=(family, paired, raw, 0, not paired and active))
                observed = _capture(gate, candidate, layout, 1, word, **options)
                expected = _capture(gate, stock, layout, 1, word, **options)
                yield ("CC6 permitted", rpm, paired, False, active, hex(word)), observed, expected


def _recovery(gate, image, layout, entries):
    e = k._seed(gate, image, layout)
    raw, snap = layout["raw"], layout["snapshots"][0]

    def issue():
        k._run(e, layout["request"], layout["request"] + 0x1C)
        assert e.read(0xFDE2) == raw and e.read(0xFEC0) == 0x302

    def pec(*values):
        for value in values:
            e.asc1.rx_inject([value])
            e.interrupts.request("ASC1_RX")
            assert e.interrupts.pec.service_request(0xFF74)

    def snapshot():
        k._run(e, snap, snap + 14)
        assert e.read_byte(raw + 1) == 12

    def ingress(phase):
        e.write_byte(layout["phase"], phase)
        k._run(e, layout["ingress"], layout["ingress"] + 20)

    # Cold state uses the stock detector until the first verified intervention.
    for addr in range(0xD805, 0xD80C):
        e.write_byte(addr, 0)
    k._native(e, layout)
    assert e.read_byte(0xD80B) == 63
    # A first omitted charge followed by a permitted one before Task04 still
    # invalidates every retained channel on first use.
    e.write_byte(0xD805, 0)
    e.write(0xD806, 0x0300)
    e.write(0xD80A, 0)
    k._native(e, layout)
    assert e.read_byte(0xD805) == 0xA7 and e.read_byte(0xD80B) == 0
    k._call(e, entries["dirty"])
    assert k._bytes(e, k.STATE) == bytes.fromhex("a7 00 00 00 00 00 00")

    e.write(raw, 0x0255)
    issue()
    assert e.read(raw) == 0x0255
    snapshot()
    ingress(3)
    assert e.read_byte(0xD806) == 0   # Old unread reply.
    pec(0x55, 2)
    snapshot()
    issue()
    ingress(3)
    assert e.read_byte(0xD806) == 0   # Repeated snapshot from before issue.
    pec(0x56)
    snapshot()
    ingress(3)
    assert e.read_byte(0xD806) == 0   # First byte only.
    pec(2)
    k._call(e, entries["dirty"])
    snapshot()
    ingress(3)
    assert e.read_byte(0xD806) == 0   # Old completion after intervention.

    # A full post-cut cohort drains in-flight measurements. A second cohort
    # of phase-matched completed pairs repopulates the six retained channels.
    for cycle in (0, 1):
        for channel in range(6):
            issue()
            pec(0x60 + channel, channel)
            snapshot()
            ingress((channel + 1) % 6)
            expected = (2 << channel) - 1
            assert e.read_byte(0xD806) == (63 if cycle else expected)
            assert e.read_byte(0xD80B) == (expected if cycle else 0)
            ingress((channel + 1) % 6)
            assert e.read_byte(0xD80B) == (expected if cycle else 0)
            if cycle and channel == 1:
                # A different captured value cannot reuse the last credited ticket.
                e.write(raw + 2, 0x017F)
                ingress(2)
                assert e.read_byte(0xD80B) == 1
                issue()
                pec(0x61, 1)
                snapshot()
                ingress(2)
                assert e.read_byte(0xD80B) == 3
    for response, phase in (((0x66, 12), 0), ((0x67, 2), 1)):
        k._call(e, entries["dirty"])
        issue()
        pec(*response)
        snapshot()
        ingress(phase)
        assert e.read_byte(0xD806) == 0


def _publication_abi(gate, family, image, stock, layout):
    def registers(e):
        return tuple(e.reg.r), e.reg.psw.pack(), e.reg.sp, e.reg.cp, tuple(e.reg.dpp)

    for mask in (0, 63):
        for ien in (0, 0x800):
            for channel in (0, 5, 12, 255):
                emus = [k._seed(gate, src, layout) for src in (stock, image)]
                for e in emus:
                    e.reg.psw.unpack(ien | 0x1F)
                    e.write_byte(0xD80B, mask)
                    e.write(layout["raw"] + 2, channel << 8 | 0xAB)
                    k._run(e, layout["ingress"], layout["ingress"] + 20)
                assert registers(emus[0]) == registers(emus[1]), (family, mask, ien, channel, "ingress", registers(emus[0]), registers(emus[1]))
                assert emus[1].read_byte(layout["telemetry"]) == channel
                for e in emus:
                    e.reg.psw.unpack(ien | 0x1F)
                    k._run(e, layout["request"], layout["request"] + 4)
                assert registers(emus[0]) == registers(emus[1]), (family, mask, ien, channel, "request")


def verify(gate, family, image):
    suffix = "" if family == "MS41.3" else "_ms41" + family[-1]
    cave = gate.PATCHES["ignition_cut_v20" + suffix]["cave"]
    layout, entries = cave["knock_layout"], cave["knock_entries"]
    stock = gate._cut_reference(family)
    _recovery(gate, image, layout, entries)
    _publication_abi(gate, family, image, stock, layout)
    # Calibrated windows previously delayed by the CC15 splices on the exact references.
    phase_word = {"MS41.0": 0x2A26, "MS41.1": 0x0275, "MS41.2": 0x0476, "MS41.3": 0x0476}[family]
    checks = [((phase_word >> 8) - 1, phase_word, {"high": True}),
              (1, 0x0902, {"second": 249}), (1, 0x0902, {"second": 1501})]
    if family != "MS41.1":
        checks.append(((phase_word & 255) - 1, phase_word, {}))
    for clock in (11, 91, 231):
        checks.append((1, 0x0902, {"reply": clock}))
    for phase, word, options in checks:
        expected = _capture(gate, stock, layout, phase, word, **options)
        observed = _capture(gate, image, layout, phase, word, **options)
        _match_window(family, options, observed, expected)
        if "second" in options:
            assert observed.vectors == 2
        if options.get("reply") == 91:
            assert observed.raw >> 8 == 3
    from .verify_launch_v20 import _calibrate
    pair = gate.patch_ms41.is_applied(image, gate.PATCHES["launch_control_v20" + suffix])
    collisions = 0
    races = 0
    if gate.patch_ms41.is_applied(image, gate.PATCHES["ignition_cut_v21" + suffix]):
        races = _request_races(gate, image, stock, layout)
        for case, observed, expected in _cc6_windows(gate, family, image, stock, layout, suffix, pair):
            _match_window(family, case, observed, expected)
            collisions += 1
    calibrated = _calibrate(gate, family, image, dict(CUTSW=255 if pair else 0,
                            CUTRPM=125, CUT_HYST=0, LC_SW=0, LC_CUTTYPE=1, LC_MAXRPM=125, LC_HYST=0))
    for marker in (0, 0xA7, 0xE7):
        for separation, rpm in ((335 if pair else 333, 125), (1471, 255), (1500, 250)):
            observed = _capture(gate, calibrated, layout, 1, 0x1402,
                                second=separation, charge=(family, pair, rpm, marker, False))
            assert observed[0] == 2, (family, pair, marker, separation, observed)
    # Full switch decode and both hysteresis release comparisons on the pair.
    # Raw 254 is immediately below the maximum configurable raw 255 on-threshold.
    stress = _calibrate(gate, family, image, dict(CUTSW=4, CUTRPM=255, CUT_HYST=3,
                        LC_SW=0, LC_CUTTYPE=1, LC_MAXRPM=255, LC_HYST=3))
    for marker in (0, 0xA7, 0xE7):
        observed = _capture(gate, stress, layout, 1, 0x1402,
                            second=1477, charge=(family, pair, 254, marker, True))
        assert observed[0] == 2, (family, pair, marker, observed)
    for addr, mask in ((0xFD32, 0x4000), (0xFD32, 0x8000), (layout["sync"], 0x100),
                       (layout["sync"], 0x400), (0xEA0C, 0x1000)):
        expected, guarded = (k._seed(gate, src, layout, sample=255) for src in (stock, image))
        guarded.write_byte(0xD802, 0x20)
        for emu in (expected, guarded):
            emu.write(addr, emu.read(addr) | mask)
            k._native(emu, layout)
        assert k._bytes(guarded, range(0xE9C0,0xE9D2)) == k._bytes(expected, range(0xE9C0,0xE9D2))
        assert guarded.read(addr) & mask and guarded.read_byte(0xD80B) == 0
    return {"capture_histories": len(checks), "cc6_window_histories": collisions, "cc15_request_races": races,
            "native_fault_controls": 5, "recovery_channels": 6}
