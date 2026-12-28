"""V33 coolant and Launch overlaps with the native crank and knock paths.

Use the earlier V32 image as a time-matched control. The ASC1 bytes are
directed PEC inputs, not a model of the coprocessor or a combustion trace.
"""

from typing import NamedTuple

from . import verify_knock_guard as knock
from .verify_v20_knock import _rom


class _Result(NamedTuple):
    masks: tuple
    window: tuple
    timestamps: tuple
    publication: tuple
    status: int


def _prepare(gate, family, image, layout, previous, speed, high):
    from .verify_limiter_v33 import _NATIVE

    task, begin, end, ect, _, rpm = _NATIVE[family]
    e = knock._seed(gate, image, layout, sample=previous)
    e.write(0xFAA6, 168)
    e.reg.r[0] = 0xFA16
    knock._run(e, begin, end)
    gate._call_native(e, task)
    assert e.read_byte(ect) == 196 and not e.read(0xFD06) & 0x1000
    e.write_byte(rpm, 213)

    # Resolve the native CC15 register bank through both installed jumps.
    pc = 0x7C
    for _ in range(2):
        jump = _rom(image, pc, 4)
        assert jump[0] == 0xFA
        pc = jump[1] << 16 | int.from_bytes(jump[2:], "little")
    context = _rom(image, pc, 4)
    assert context[:2] == bytes.fromhex("c608")
    bank = int.from_bytes(context[2:], "little")
    e.reg.sp, e.reg.stkov, e.reg.stkun = 0xFC00, 0xFB64, 0xFC00
    e.traps.enable_vectoring()
    for offset, value in ((0, 1), (2, 0xE700), (4, 0xE704), (6, 0xE708)):
        e.write(bank + offset, value)
    for addr, value in ((0xFF58, 0xA000), (0xFF96, 0x6A), (0xFF50, 0),
                        (0xFD00, 0), (layout["sync"], 0), (layout["raw"], 0x0253),
                        (0xFA90, 0x0200 if high else 0x0402)):
        e.write(addr, value)
    e.write(0xFFC4, (e.read(0xFFC4) & ~16) | (16 if high else 0))
    if speed:
        _, _, task, delta, *_ = gate._NATIVE_FUEL_LAYOUTS[gate._bound_variant(image)]
        e.write(delta, 0)
        e.write(0xFD06, 0x20)
        e.write_byte(0xE8D0, 192)
    # Return into an idle RAM loop. Late teeth then see exactly the same
    # background instructions on both images after their task has returned.
    for addr in range(0xE000, 0xE600, 2):
        e.write(addr, 0x00CC)
    e.write(0xE600, 0x00FA)
    e.write(0xE602, 0xE000)
    return e, task, bank


def _issue(e, layout, amplitude, completion):
    prior = layout["snapshots"][-1]
    knock._run(e, prior, prior + 14)
    knock._run(e, layout["request"], layout["request"] + 0x1C)
    assert e.read(0xFDE2) == layout["raw"] and e.read(0xFEC0) == 0x302
    e.cpu._advance_state_times(1700)
    first = e.cpu.state_times
    e.asc1.rx_inject([amplitude])
    e.interrupts.request("ASC1_RX")
    assert e.interrupts.pec.service_request(0xFF74)
    # Keep the two reply bytes 768 states apart across all task alignments.
    wait = first + 768 - completion - e.cpu.state_times
    assert wait > 0
    e.cpu._advance_state_times(wait)
    return first


def knock_history(e, layout):
    """Run native ingress and detector with supplied channel-3 phase inputs."""
    raw = layout["raw"]
    reply, snapshot = e.read(raw), e.read(raw + 2)
    e.write_byte(layout["phase"], 4)
    knock._run(e, layout["ingress"], layout["ingress"] + 20)
    sample = e.read_byte(layout["sample"] + 3)
    e.write_byte(layout["phase"], 0)
    knock._native(e, layout)
    event, channels = e.read(0xFD1C) & 32, e.read(0xFD2C)
    return (snapshot, sample, event, channels, reply, knock._bytes(e, knock.HISTORY))


def _observe(gate, family, image, layout, at, *, speed=False, reply=None,
             previous=64, amplitude=86, high=False, spacing=None, fault=False):
    e, task, bank = _prepare(gate, family, image, layout, previous, speed, high)
    events = [(at, "CC15")]
    if reply is not None:
        first = _issue(e, layout, amplitude, at + reply)
        events.append((at + reply, "ASC1_RX"))
    if spacing:
        events.append((at + spacing, "CC15"))
    if fault:
        e.write(0xFAA6, 1023)
        e.write_byte(0xD801, 0xA3 if e.read_byte(0xD81F) else 0xA1)
    events.sort()
    e.reg.sp = 0xFBF8
    e.write(e.reg.sp, 0xE000)
    e.write(e.reg.sp + 2, 0)
    e.cpu.csp, e.cpu.ip = task >> 16, task & 0xFFFF
    e.interrupts.enable()
    assert e.read(0xFE52) == 0
    e.write(0xFF50, 0x4340)
    captures, commits, window, masks = [], [], [], []
    start = e.cpu.state_times
    advance = e.cpu._advance_state_times
    index = 0

    def deliver(states):
        # Split time, not CPU instructions. A pin can change in the middle
        # of a foreground instruction, a PEC transfer or an ISR.
        nonlocal index
        stop = e.cpu.state_times + states
        while index < len(events) and start + events[index][0] <= stop:
            instant, source = events[index]
            index += 1
            wait = start + instant - e.cpu.state_times
            if wait:
                advance(wait)
            if source == "CC15":
                captures.append(e.read(0xFE52))
                assert e.inject_edge("CC15", rising=False)
            else:
                assert e.cpu.state_times - first == 768
                e.asc1.rx_inject([3])
                e.interrupts.request("ASC1_RX")
        if e.cpu.state_times < stop:
            advance(stop - e.cpu.state_times)

    e.cpu._advance_state_times = deliver
    masked = None
    port = high
    while e.cpu.state_times - start < events[-1][0] + 1100:
        clock = e.cpu.state_times - start
        level, enabled = e.reg.psw.ILVL, e.reg.psw.IEN
        before = len(e.mem.writes)
        e.cpu.step()
        if level == 0 and enabled and not e.reg.psw.IEN:
            masked = clock
        if masked is not None and e.reg.psw.IEN:
            masks.append(clock + e.cpu.last_state_times - masked)
            masked = None
        if level >= 10:
            commits.extend(v for kind, addr, v in e.mem.writes[before:] if kind == "w" and addr == 0xFA78)
        current = bool(e.read(0xFFC4) & 16)
        if current != port:
            window.append((clock + e.cpu.last_state_times - at, current))
            port = current
    e.cpu._advance_state_times = advance
    e.interrupts.enabled = False
    assert 0xE000 <= e.cpu.pc < 0xE604 and e.reg.sp == 0xFBFC
    assert index == len(events) and masked is None and window
    assert len(set(captures)) == len(captures) and commits == captures, (family, captures, commits)
    assert e.read_byte(bank) == 1 + len(captures)
    assert sum(ev[1] == "CC15" for ev in e.interrupts.entries) == len(captures)
    assert not any(ev[1] == "CC6" for ev in e.interrupts.entries)
    if speed:
        assert e.read_byte(gate._launch_latch(image)) & 64 and e.read_byte(0xD802) & 64
    if fault:
        assert not e.read_byte(0xD801) & 3
    status = e.read(0xD81E)
    publication = knock_history(e, layout) if reply is not None else ()
    if publication:
        # The early reply replaces the previous sample. Reversing the
        # amplitudes distinguishes a retained event from a default zero.
        snapshot, sample, event, channels, raw, _ = publication
        assert 3 in (raw >> 8, snapshot >> 8)
        expected = amplitude if reply == 32 else previous
        assert sample == expected and previous != amplitude, (reply, previous, amplitude, sample)
        assert (event, channels) == ((32, 8) if expected == 86 else (0, 0))
    gate._collect_executed_opcodes()
    return _Result(tuple(masks), tuple(window), tuple(commits), publication, status)


def _tune(gate, image, cut, launch, enabled):
    values = dict(gate.A_THRESHOLDS, CUTSW=255, LC_SW=0, LC_CUTTYPE=1, CUTRPM=213,
                  LC_MAXRPM=213, CUT_HYST=0, LC_HYST=0, CUT_MAX_ECT=210 if enabled else 255,
                  LC_MAX_ECT=210 if enabled else 255)
    data = bytearray(image)
    for patch in ((cut, launch) if launch else (cut,)):
        for name, offset in patch["cave"]["cals"].items():
            if name in values:
                data[offset] = values[name]
    return gate._bind_image(gate.checksum.correct_checksums(data)[0], gate._bound_variant(image))


def verify(gate, family, image, cut, launch):
    stock = gate._cut_reference(family)
    ids = [d["supersedes"][-1] for d in (cut, launch) if d]
    old = gate.patch_ms41.build(stock, ids, allow_deprecated=True)[0]
    old = gate._bind_image(old, gate._bound_variant(stock))
    layout = cut["cave"]["knock_layout"]
    # Pin the former V33 interrupt-mask alignments as input stimuli, not
    # instruction addresses or required execution times for the new code.
    ect_at = (512 if family == "MS41.0" else 596) - (0 if launch else 22)
    speed_at = {"MS41.0": 236, "MS41.1": 238}.get(family, 356)
    ref = _tune(gate, old, cut, launch, False)
    off = _tune(gate, image, cut, launch, False)
    on = _tune(gate, image, cut, launch, True)

    def compare(candidate, *, speed=False, **options):
        def observe(source):
            return _observe(gate, family, source, layout, speed_at if speed else ect_at,
                            speed=speed, **options)

        before, after = observe(ref), observe(candidate)
        case = family, bool(launch), speed, options
        expected = (0x0101 if launch else 1) if candidate is on else 0
        assert after.status == expected, (case, after.status)
        assert before.publication == after.publication, (case, before.publication[:4], after.publication[:4])
        assert before.timestamps == after.timestamps, case
        assert before.window == after.window, (case, before.window, after.window)
        assert len(after.masks) <= len(before.masks) and sum(after.masks) <= sum(before.masks), (
            case, before.masks, after.masks)

    for delay in (32, 80, 128):
        compare(off, reply=delay)
    compare(off, reply=80, previous=86, amplitude=64)
    compare(on, reply=80)
    # A deliberately compressed doublet exercises the single-deep capture
    # latch separately from a normal closing-edge comparison.
    compare(off, spacing=150)
    compare(off, high=True, spacing=1761)
    if launch:
        compare(off, speed=True, spacing=150)
        compare(on, speed=True, high=True, spacing=1761)
        compare(off, speed=True, reply=80)
    fault = _observe(gate, family, on, layout, ect_at, fault=True)
    assert fault.status == (0x8383 if launch else 0x83)
    # V32 reads the first capture at +129. Keep at least four states of
    # margin before the deliberately compressed +150 stress edge.
    assert sum(fault.masks) <= 16, (family, "ECT revoke", fault.masks)
