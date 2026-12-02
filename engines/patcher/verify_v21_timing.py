"""Preempt each installed T4 angle hook with a real CC15 capture on each native ROM."""
from .verify_launch_retard import LAYOUTS
from .verify_launch_retard_state import BODY_ENTRIES, LAYOUTS as STATE_LAYOUTS
from .verify_v20_knock import _rom


def _event(gate, image, hook, *, inject, delay=None, nested_bank=None):
    variant = gate._bound_variant(image)
    _, entry, t4, hooks, _, inverse, dwell, factors, offsets, sync, crank, _ = LAYOUTS[variant]
    _, _, soft, rpm, hard, *_ = STATE_LAYOUTS[variant]
    # CC15 enters via two jumps and selects its own bank before touching the phase.
    pc = 0x7C
    for _ in range(2):
        jump = _rom(image, pc, 4)
        assert jump[0] == 0xFA
        pc = jump[1] << 16 | int.from_bytes(jump[2:], "little")
    select = _rom(image, pc, 4)
    assert select[:2] == bytes.fromhex("c608")
    phase = int.from_bytes(select[2:], "little")
    assert t4 + 6 == phase
    assert _rom(image, entry, 4) == bytes.fromhex("c608") + t4.to_bytes(2, "little")
    emu = gate._emu(image, dpp0=5)
    emu.reg.dpp[:] = [5, 5, 0, 3]
    emu.reg.sp, emu.reg.r[0] = 0xFBF0, 0xFA34
    emu.reg.stkov, emu.reg.stkun = 0xFB64, 0xFC00
    emu.traps.enable_vectoring()
    for address, value in (
        (phase, 18), (phase+2, 0xFAB8), (phase+4, 0xFA46), (phase+6, 0xFA4E),
        (t4+16, 28), (sync, 0x1004), (0xFD02, 0x2000), (dwell, 4000),
        (0xFA4A, 255), (0xFA56, 255), (0xFF64, 0x57), (0xFF96, 0x6A),
        (0xFF58, 0xA000), (0xE000, 0x00FA), (0xE002, 0xE000),
    ):
        emu.write(address, value)
    for address, value in (
        (inverse, 192), (crank, 0), (rpm, 124), (soft, 216), (0xFABC, 119),
        (0xD801, 0xA0), (0xD803, 0xC0), (0xD805, 0xA7),
    ):
        emu.write_byte(address, value)
    if hard >= 0xC000:
        emu.write_byte(hard, 219)
    for cylinder in range(6):
        emu.write(factors + 2*cylinder, 0x8000)
        emu.write_byte(offsets + cylinder, 0)
    emu.cpu.csp, emu.cpu.ip = 0, 0xE000
    emu.reg.psw.unpack(0x0800)
    emu.interrupts.enabled = True
    before = emu.reg.cp, emu.reg.sp, tuple(emu.reg.dpp), emu.reg.psw.pack()
    emu.interrupts.request("T4")
    start = elapsed = received = None
    visited = []
    touched = BODY_ENTRIES[variant] + 0x2A  # immediately after MOV R3,#00FF in shared policy
    for _ in range(3500):
        pc = emu.cpu.pc
        if pc in hooks:
            visited.append(pc)
        if pc == hook and start is None:
            assert emu.reg.cp == t4 and emu.reg.psw.ILVL == 5 and emu.reg.psw.IEN
            start = emu.cpu.state_times
        if inject and start is not None and elapsed is None:
            age = emu.cpu.state_times - start
            at_scratch = delay is None and pc == touched
            at_same_time = delay is not None and age >= delay
            if at_scratch or at_same_time:
                elapsed = age
                assert emu.inject_edge("CC15", rising=False)
        if pc == 0x7C:
            assert received is None and emu.reg.psw.ILVL == 10
            if nested_bank is not None:
                # CC15 has vectored before switching CP. This catches masking
                # the entire angle calculation and servicing the tooth too late.
                assert emu.reg.cp == nested_bank, (variant, hex(hook), hex(emu.reg.cp))
            received = emu.read_byte(phase)
        emu.cpu.step()
        if emu.cpu.pc == 0xE000 and visited:
            break
    # Phase 19 may request another T4 pair before the first return to foreground.
    assert visited in (list(hooks), list(hooks) * 2) and emu.cpu.pc == 0xE000 and not emu.reset_count, (
        variant, hex(hook), visited, hex(emu.cpu.pc), start, elapsed, received, emu.reset_count)
    assert before == (emu.reg.cp, emu.reg.sp, tuple(emu.reg.dpp), emu.reg.psw.pack())
    if inject:
        assert elapsed is not None and received is not None
    phase_result = received, emu.read_byte(phase)
    queue = tuple(emu.read(word) for word in range(0xFA46, 0xFA5E, 2))
    return elapsed, phase_result, (emu.read_byte(0xD803), queue)


def verify(gate, family, candidate, previous, stock):
    from .verify_launch_v20 import _calibrate

    variant = gate._bound_variant(candidate)
    hooks = LAYOUTS[variant][3]
    settings = dict(CUTSW=0, CUTRPM=125, CUT_RETARD_RANGE=3, CUT_IGN_ANGLE=21)
    current, old = (_calibrate(gate, family, image, settings) for image in (candidate, previous))
    disabled = _calibrate(gate, family, candidate, {"CUTSW": 255, "CUT_IGN_ANGLE": 255, "LC_SW": 255})
    quiet = _event(gate, current, hooks[0], inject=False)[2]
    assert quiet == _event(gate, old, hooks[0], inject=False)[2]
    assert quiet[0] == 0xC3, (variant, "retard band did not schedule the fixed angle", quiet)
    for hook in hooks:
        delay, failure, _ = _event(gate, old, hook, inject=True)
        assert failure == (255, 18), (variant, hex(hook), failure)
        for image, at, bank in ((stock, delay, None), (current, delay, None),
                                (current, None, 0xFDB8), (disabled, None, 0xFDB8)):
            _, phase, _ = _event(gate, image, hook, inject=True, delay=at, nested_bank=bank)
            assert phase == (18, 19), (variant, hex(hook), at, phase)
