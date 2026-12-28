"""Directed warm-engine CC15/T4 waveform regression on the installed limiter.

Drive a 60-2 wheel, run native segment dispatch and injection phasing, and
sample both compare stores and active-low P2 edges. The foreground idle loop,
watchdog servicing and calculated base demand are fixture inputs. No synthetic
writes to rev limits, cut state or compare deadlines during the replay.
"""

from . import verify_fixed_ipw as fuel, verify_launch_retard as timing

# Native segment entry, return to foreground, first instruction after phase.
_SEGMENTS = {
    "MS41.0": (0x208EC, 0x20CEC, 0x259C6),
    "MS41.1": (0x209B2, 0x20E20, 0x27BE2),
    "MS41.2": (0x20A72, 0x20EE0, 0x276E2),
    "MS41.3": (0x20A72, 0x20EE0, 0x276E2),
}
_IDLE = 0xE000


def _image(g, family, revision, launch, rpm, pct):
    stock = g._cut_reference(family)
    variant = g._bound_variant(stock)
    suffix = "" if family == "MS41.3" else "_ms41" + family[-1]
    ids = [] if revision is None else [f"ignition_cut_v{revision}{suffix}"]
    if launch:
        companion = {25: 22, 26: 23, 27: 25, 28: 25, 29: 26, 30: 27, 31: 28, 32: 29, 33: 30}[revision]
        ids.append(f"launch_control_v{companion}{suffix}")
    data = bytearray(g.patch_ms41.build(stock, ids, allow_deprecated=revision < 33)[0]
                     if ids else stock)
    q = ((100 + pct) * 4096 + 50) // 100
    settings = dict(CUTSW=255 if launch else 0, CUTRPM=rpm // 32, CUT_HYST=1, CUT_FUEL_PCT=q)
    if launch:
        settings.update(LC_SW=0, LC_CUTTYPE=1, LC_MAXRPM=rpm // 32, LC_HYST=1,
                        LC_ARMSPEED=5, LC_MAXSPEED=30, LC_MINTPS=128, LC_FUEL_PCT=q)
    for pid in ids:
        for key, off in g.PATCHES[pid]["cave"]["cals"].items():
            if key in settings:
                size = 2 if key.endswith("_PCT") else 1
                data[off:off + size] = settings[key].to_bytes(size, "little")
    for addr in g._NATIVE_FUEL_LAYOUTS[variant][7:9]:
        if addr < 0xC000:
            data[(0x10000 + addr) ^ 0x4000] = 255
    data = g.checksum.correct_checksums(data, correct_program=bool(ids))[0]
    status = g.checksum.checksum_status(data)
    assert status["boot"] and status["cal"]
    if ids:
        assert status["program"]
    else:
        # Preserve the original program, including SS1v2's disabled checksum.
        assert data[:65536] == stock[:65536] and data[131072:] == stock[131072:]
    assert all(g.patch_ms41.is_applied(data, g.PATCHES[pid]) for pid in ids)
    return g._bind_image(data, variant)


def _warm(g, image, family, rpm, width, latency, trim, launch):
    p = fuel.LAYOUTS[family]
    variant = g._bound_variant(image)
    angle, dwell, offsets, tags, flags, phase, stage = timing.LAYOUTS[variant][5:]
    speed_task, delta, _, speed, soft, a, b = g._NATIVE_FUEL_LAYOUTS[variant][2:9]
    # Obtain the initial injection angle from this image's phase map.
    e = g._emu(image, dpp0=4)
    e.reg.dpp[:] = [4, 5, 0, 3]
    e.reg.cp, e.reg.sp, e.reg.r[0] = 0xFC00, 0xFBF0, 0xFA40
    e.write_byte(speed, rpm // 32)
    for addr in (*p["timers"], p["avg"]):
        e.write(addr, width + latency)
    fuel._run(e, p["end"], _SEGMENTS[family][2])
    initial_phase = e.read_byte(phase)

    e = g._emu(image, dpp0=4)
    e.reg.dpp[:] = [4, 5, 0, 3]
    e.reg.cp, e.reg.sp, e.reg.r[0] = 0xFC00, 0xFBF0, 0xFA34
    e.interrupts.enabled = False
    for addr in p["banks"]:
        e.write(addr, width)
    e.write(p["latency"], latency)
    for c in range(6):
        e.write_byte(p["index"], c)
        e.write_byte(0xDC28 + c, trim)
        fuel._run(e, p["hook"], p["end"])
    assert [e.read(a) for a in p["timers"]] == [width + latency] * 2
    e.write_byte(0xE8D0, 192)
    e.write(0xFD06, 0x20)
    if launch:
        e.write(delta, 0)
        g._call_native(e, speed_task)
        assert e.read_byte(g._launch_latch(image)) & 64 and e.read_byte(0xD802) & 64
    for addr in (soft, a, b):
        if addr >= 0xC000:
            e.write_byte(addr, 255)
    cc = fuel.IRQ_BANKS[family][1]
    slot = round(12_000_000 / rpm / 64)
    e.reg.sp, e.reg.r[0] = 0xFBF0, 0xFA34
    e.reg.stkov, e.reg.stkun = 0xFB64, 0xFC00
    # Running sequential sync, crank/cam pointers, T1, T4, CC6 and CC15.
    for addr, value in (
        (cc, 38), (cc + 2, 0xFAB8), (cc + 4, 0xFA46), (cc + 6, 0xFA4E), (cc + 10, slot),
        (flags, 0x1004), (0xFD02, 0), (dwell, 4000), (0xFA4A, 255), (0xFA56, 255),
        (0xFA78, -slot & 65535), (0xFA74, 30_000_000 // rpm), (0xFF52, 0), (0xFF54, 0),
        (0xFFC2, 63), (0xFFC0, 63), (0xFF64, 0x57), (0xFF96, 0x6A), (0xFF58, 0xA000),
        (0xFF50, 0x4340), (0xFF46, 0x6041), (0xFF48, 0x84), (0xFF68, 0x69),
        (0xFF84, 0x71), (0xFF86, 0x72), (_IDLE, 0x00FA), (_IDLE + 2, _IDLE),
    ):
        e.write(addr, value)
    for addr, value in (
        (angle, 192), (speed, rpm // 32 - 2), (0xFA80, 0), (0xFABC, 119), (0xFA5F, 0),
        (phase, initial_phase), (stage, 0), (stage + 1, 0), (0xFABE, 0), (0xFF04, 255),
        (p["index"] + 2, 20), (p["index"] + 3, 4), (p["index"] + 4, 3), (0xE9ED, 2),
    ):
        e.write_byte(addr, value)
    for c in range(6):
        e.write(offsets + 2*c, 0x8000)
        e.write_byte(tags + c, 0)
    e.cpu.csp, e.cpu.ip = 0, _IDLE
    e.reg.psw.unpack(0x0800)
    e.interrupts.enabled = True
    return e


def _wheel(e, rpm, fast, shift):
    # Original 6816 reproducer or a constant 5000 RPM/s acceleration.
    slots = round(48 * rpm / 5000) + 310 + shift if fast else 805
    edges = [0]
    total = 0.0
    for j in range(slots):
        if fast:
            n = min(rpm + 144, ((rpm - 48)**2 + 10000 * max(0, j - 36 - shift))**0.5)
        else:
            n = rpm - 48 + max(0, min(128, (j - 36)*0.375, (682 - j)*0.5))
        total += 12_000_000 / n
        edges.append(round(total))
    start = e.cpu.state_times
    tick = e.cpu._advance_state_times
    index = 0

    def advance(n):
        nonlocal index
        end = e.cpu.state_times - start + n
        while index < slots and edges[index] <= end:
            span = edges[index] - (e.cpu.state_times - start)
            if span:
                tick(span)
            if index and index % 96 == 0:
                e.watchdog.service()
            if index >= 104 and (index - 104) % 60 == 0:
                rise = not e.port2.input_levels & 0x2000
                e.port2.drive(0x2000, 0x2000 if rise else 0)
                e.inject_edge("CC13", rising=rise)
            if index % 60 not in (20, 21):
                assert e.inject_edge("CC15", rising=False)
                e.inject_edge("CAPIN", rising=False)
            index += 1
        remainder = end - (e.cpu.state_times - start)
        if remainder:
            tick(remainder)

    e.cpu._advance_state_times = advance
    advance(0)
    return start, edges


def replay(g, family="MS41.3", *, revision=27, launch=False, rpm=6816, width=2157,
           pct=50, latency=104, trim=128, fast=False, shift=0, delay_us=0,
           expect_native=False, native_demand=None):
    """Optionally replay a prior run's pre-latency widths through stock code."""
    if native_demand is not None:
        revision, launch, pct = None, False, 0
    image = _image(g, family, revision, launch, rpm, pct)
    e = _warm(g, image, family, rpm, width, latency, trim, launch)
    p = fuel.LAYOUTS[family]
    stage = timing.LAYOUTS[g._bound_variant(image)][-1]
    entry, ret, _ = _SEGMENTS[family]
    offset = 0x82 if family == "MS41.0" else 0
    stores = {pc + stride*c - offset: c for pc, stride in ((0x424E, 32), (0x5A34, 34))
              for c in range(6)}
    start, edges = _wheel(e, rpm, fast, shift)
    rd, rb = e.read, e.read_byte
    captures = rewrites = deliveries = 0
    demand = []
    corrected_pulses = []
    previous, opened, durations, gaps, sources = {}, {}, [], [], []
    last = e.port2.output_latch & 63
    initialized = working = False
    pending = None
    vector = e.interrupts.sources["CC15"][1]
    while e.cpu.state_times - start < edges[-1]:
        pc = e.cpu.pc
        elapsed = e.cpu.state_times - start
        if pc == _IDLE:
            if elapsed >= edges[1] and not initialized:
                e.interrupts.request("CC6")
                initialized = True
            if rd(p["flags"]) & 512:
                if elapsed < edges[17]:
                    e.write(p["flags"], rd(p["flags"]) & ~512)
                else:
                    if pending is None:
                        pending = elapsed + delay_us * 12
                    if elapsed >= pending:
                        assert not working
                        pending, working = None, True
                        e.cpu.csp, e.cpu.ip = entry >> 16, entry & 65535
                        pc = entry
        if pc == ret:
            assert working
            working = False
            e.cpu.csp, e.cpu.ip = 0, _IDLE
        if pc == p["end"]:
            assert rd(p["timers"][0]) == rd(p["timers"][1])
            demand.append(rd(p["timers"][0]) - latency)
        if pc == p["hook"]:
            assert rb(stage) == 0 and rb(0xDC28) == trim
            assert rd(p["timers"][1] + 2) == rd(p["timers"][1] + 4) == 0
            if native_demand is not None:
                width = native_demand[min(len(demand), len(native_demand) - 1)]
            for addr in p["banks"]:
                e.write(addr, width)
            e.write(p["avg"], width & ~1)
            e.write(p["latency"], latency)
        if pc == vector:
            captures += 1
        if pc == 0x4380 - offset:
            sample = rd(0xFE9E)
        if pc == 0x438A - offset:
            assert rd(0xFA78) == sample
        assert pc != 0x4170 - offset, "unexpected grouped injection"
        ch = stores.get(pc)
        if ch is not None:
            busy = not last & (1 << ch)
            old = rd(0xFE80 + 2*ch)
        e.cpu.step()
        current = e.port2.output_latch & 63
        if ch is not None:
            deliveries += 1
            due, now = rd(0xFE80 + 2*ch), rd(0xFE52)
            pulse = (rd(p["timers"][ch % 2]) + rd(p["delta"] + 2*ch)) & 65535
            assert ((now - due + pulse) & 65535) < 4
            if rb(0xD80C) == 0xA1:
                corrected_pulses.append(pulse)
            if ch in previous:
                earlier, ticks, corrected = previous[ch]
                gap = ((now - old + 32768) & 65535) - 32768
                assert abs((elapsed - earlier) / 64 - ticks - gap) < 3
                if corrected:
                    gaps.append(gap)
                if busy and not current & (1 << ch):
                    rewrites += 1
            previous[ch] = elapsed, pulse, rb(0xD80C) == 0xA1
        if pc != _IDLE:
            source = rb(0xD801) & 3
            if source != (sources[-1] if sources else 0):
                sources.append(source)
        if last != current:
            for c in range(6):
                if (current ^ last) & (1 << c):
                    if current & (1 << c):
                        durations.append((e.cpu.state_times - opened.pop(c)) / 12_000)
                    else:
                        opened[c] = e.cpu.state_times
            last = current
    assert captures == len(edges) - 1 and not e.reset_count and not rb(p["index"] + 1)
    assert len(previous) == 6 and durations and demand
    if native_demand is not None:
        assert demand == native_demand
    else:
        assert (2 if launch else 1) in sources, sources
        if not fast:
            assert sources[-1] == 0
    if not pct or expect_native:
        assert not corrected_pulses
    else:
        assert gaps, "no completed corrected cycle"
    return dict(stores=deliveries, rewrites=rewrites, gap=min(gaps, default=None),
                longest_ms=round(max(durations), 3), sources=sources,
                corrected=len(corrected_pulses), demand=demand)
