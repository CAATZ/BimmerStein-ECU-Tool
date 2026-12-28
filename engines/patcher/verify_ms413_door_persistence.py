"""MS41.2/SHINDE1 DS2 clear -> 2A -> 24C04 reload regression.

Run with the private gate's MS41EMU_ROOT and MS41_TEST_DATA_ROOT via
python -m engines.patcher.verify_ms413_door_persistence. Supply the decoded
DS2 requests and learned/fault state. Run the native dispatcher, EEPROM
drivers, WDT reset and restore routines. The intervening flash session and
normal boot scheduling are outside this test.
"""
from hashlib import sha256

from dtc import parse_ds2_dtc_response, parse_ds2_shadow_response


TRIMS = (0xF028, 0xF030, 0xF0D4, 0xF0DC)
LEARNED = (0x8005, 0x9EB8, 0x7FFA, 0x8010)  # Bank 1 LTFT at the stock upper limit.
NEUTRAL = (0x8000,) * 4
CODES = (29, 31, 56, 227)
FUEL = range(0x068, 0x090)
FAULTS = range(0x090, 0x11A)
AUXILIARY = range(0x146, 0x1B4)
MARKER = range(0x1DD, 0x1E1)
OLD_HISTORY = bytes.fromhex("02 01 00 00 00 00")
NEW_HISTORY = bytes.fromhex("00 00 08 04 00 00")
NO_HISTORY = bytes(6)
LATCH = 0xD831
STACK = 0xFA46  # MOV R0,#FA46 at CPU 0006D8, before the application dispatch
LAMBDA, ALL, DTC = (0x43, 4, 0), (0x43, 0xFF, 0xFF), (5,)
ACK, NAK = bytes.fromhex("12 04 A0 B6"), bytes.fromhex("12 04 FF E9")


def _machine(gate, image, data=None):
    emu = gate._emu(image, dpp0=4)
    assert image[0x46D8:0x46DC] == bytes.fromhex("e6f046fa")
    emu.reg.r[0] = STACK
    device = gate.Eeprom24C04(data)
    device.attach(emu.peripherals)
    emu.write_byte(0xE654, 0x20)  # Configured, active fuel adaptation bank.
    emu.write(0xFD5C, 0x8000)
    emu.write_byte(LATCH - 1, 0x5A)
    emu.write_byte(LATCH + 1, 0xA5)
    assert emu.watchdog.enabled
    return emu, device


def _check_stack(emu, pc):
    # F800..F9FF is not backed by stock SRAM. Catch an underflow even if
    # the emulator's memory backing allowed a matching push and pop.
    assert 0xFA00 <= emu.reg.r[0] <= STACK, (hex(pc), hex(emu.reg.r[0]))
    assert 0xFB64 <= emu.reg.sp <= 0xFC00, (hex(pc), hex(emu.reg.sp))


def _neighbors(emu):
    assert (emu.read_byte(LATCH - 1), emu.read_byte(LATCH + 1)) == (0x5A, 0xA5)


def _ds2(gate, emu, cmd, low=0, high=0):
    emu.write_byte(0xE421, 6 if cmd == 0x43 else 5 if cmd in (4, 0x14) else 4)
    emu.write_byte(0xE424, high)
    emu.reg.r[8], emu.reg.r[9] = 0xA55A, 0xB669
    # This helper also checks SP, R0, CP, DPP and RETS on the native calls.
    frame = gate._native_ds2(emu, 0x23246, 0x23614, cmd, low, r0=STACK)
    assert (emu.reg.r[8], emu.reg.r[9]) == (0xA55A, 0xB669)
    _neighbors(emu)
    return frame


def _check_live(gate, emu, trims, codes):
    assert tuple(emu.read(a) for a in TRIMS) == trims
    for cmd, parse in ((4, parse_ds2_dtc_response), (0x14, parse_ds2_shadow_response)):
        frame = _ds2(gate, emu, cmd, 1)
        assert frame[:3] == bytes((0x12, len(frame), 0xA0)), frame
        assert tuple(r.code for r in parse(frame[3:-1])) == codes, frame


def _record_misfires(emu, mask):
    # Supply the cylinder mask. Stock code combines it into the six history
    # bytes used by Mode 03. This does not simulate crankshaft acceleration.
    emu.write_byte(0xF545, mask)
    result = emu.run_from(0x30B7A, stop_at=(0x30BA4,), max_steps=100)
    assert result.final_pc == 0x30BA4 and emu.read_byte(0xF545) == 0


def _check_history(gate, emu, expected):
    actual = bytes(emu.read_byte(0xF547 + i) for i in range(6))
    assert actual == expected, actual
    assert emu.read(0xFD58) & 0x70 == (0x10 if expected == OLD_HISTORY else 0)
    # Request the first generic OBD Mode 03 response and inspect the stock
    # reply buffer. V3 can report P0300 here with both BMW lists empty.
    emu.write_byte(0xF755, 3)
    emu.write_byte(0xF753, 0)
    for address in range(0xF748, 0xF751):
        emu.write_byte(address, 0)
    gate._call_native(emu, 0x31DF8, r0=STACK)
    reply = bytes(emu.read_byte(a) for a in range(0xF747, 0xF751))
    assert reply == bytes((0x43, 3 if any(expected) else 0)) + bytes(7) + b"\x0B", reply.hex()


def _seed(gate, stock):
    """Have stock firmware encode the supplied fault slots and learned words."""
    emu, device = _machine(gate, stock)
    for address, value in zip(TRIMS, LEARNED):
        emu.write(address, value)
    emu.write(0xEA18, 0x0404)
    for index, slot in enumerate((22, 23, 28, 87)):
        emu.write_byte(0xEE92 + index, slot)
        emu.write_byte(0xEEF1 + index, slot)
        emu.write_byte(0xEA1A + slot * 12, 0x62)
    emu.write(0xFD58, 0x10)
    emu.write_byte(0xF63C, 87)  # Freeze data for the supplied BMW 227 slot.
    emu.write_byte(0xF63D, 1)
    _record_misfires(emu, 0x03)
    emu.cpu.set_trace(lambda pc, _: _check_stack(emu, pc))
    gate._call_native(emu, 0x26C20, max_steps=500_000, r0=STACK)
    gate._call_native(emu, 0x1A62, max_steps=20_000, r0=STACK)
    emu.cpu.set_trace(None)
    assert not emu.read(0xEA0C) & 0xC0 and emu.reset_count == 0
    assert device.data[0x6C:0x6E] == b"\xb8\x9e" and device.data[0x90] == 4
    assert device.data[0x1AA] == 0x10 and device.data[0x1AC:0x1B2] == OLD_HISTORY
    return bytes(device.data)


def _reload(gate, image, data, version):
    # Carry only EEPROM forward so stale RAM cannot satisfy a restore assertion.
    emu, device = _machine(gate, image, data)
    if version >= 3:
        emu.write_byte(LATCH, 3)  # Prove the startup hook clears retained bits.
    for entry in (0x26CBA, 0x25EE8, 0x25D5E, 0x26152):
        gate._call_native(emu, entry, max_steps=200_000, r0=STACK)
    if version >= 3:
        assert emu.read_byte(LATCH) == 0
    _neighbors(emu)
    assert emu.run_from(0x2FA20, stop_at=(0x2FA24,), max_steps=2).final_pc == 0x2FA24
    assert emu.reset_count == 0 and bytes(device.data) == data
    return emu, device


def _door_request(emu):
    emu.write_byte(0xE421, 4)
    emu.write_byte(0xE422, 0x2A)
    emu.write_byte(0xE653, 0x2A)


def _enter(emu, image, pending):
    # Same foreground stack and decoded request as gate._native_ds2. Accepted
    # entry never returns to the dispatcher, so stop at marker commit instead.
    assert emu.reg.dpp == [4, 5, 0, 3] and emu.watchdog.enabled
    emu.reg.r[0], emu.reg.sp = STACK, 0xFBFC
    emu.mem.write_word_direct(0xFBFC, 0xE000)
    emu.mem.write_word_direct(0xFBFE, 0)
    _door_request(emu)
    # Feed the decoded telegram to the original foreground DS2 service. It
    # must publish the opcode itself before entering the patched dispatcher.
    emu.write_byte(0xE653, 0)
    emu.write(0xFDDE, 0x12)
    emu.write(0xFCAC, 30)
    emu.cpu.set_trace(lambda pc, _: _check_stack(emu, pc))
    result = emu.run_from(0x2350C, stop_at=(0x1A62, 0xE000, 0), max_steps=250_000)
    assert result.final_pc == 0x1A62 and emu.read_byte(0xE740) == 1, result
    assert emu.reg.r[0] == STACK - 4  # only the dispatcher's saved R8 and R9
    if pending:
        assert emu.read(0xFD06) & 0x100 and not emu.read(0xEA0C) & 0xC0
    _neighbors(emu)
    # Read the actual CALLS return address, allowing relocation of either cave.
    sp = emu.reg.sp
    loop = emu.mem.read_word_direct(sp) | (emu.mem.read_word_direct(sp + 2) << 16)
    offset = loop ^ 0x4000
    assert image[offset:offset + 2] == b"\x0d\xff"
    result = emu.run_from(0x1A62, stop_at=(loop, 0), max_steps=20_000)
    emu.cpu.set_trace(None)
    assert result.final_pc == loop and emu.reset_count == 0, result
    # The remaining code is a self-jump. Advance its wait without forcing WDT state.
    emu.advance_oscillator((0x10000 - emu.watchdog.value) * emu.watchdog.divisor)
    assert emu.reset_count == 1 and emu.last_reset_reason == "watchdog"


def _writes(device):
    return {address + i for action, address, data in device.transactions
            if action == "write" for i in range(len(data))}


def _fault_write_failure(gate, emu, device, seed, *, auxiliary):
    """Reject writes after the preceding serializer has verified its own record."""
    # Inject at the preceding RETS, before the next save resets FD06.8.
    previous_return = 0x26756 if auxiliary else 0x266B6
    completed = set(FUEL) | set(FAULTS) if auxiliary else set(FUEL)
    failed = AUXILIARY if auxiliary else FAULTS

    def fail_at_fault_save(pc, _opcode):
        _check_stack(emu, pc)
        if pc == previous_return:
            assert emu.read(0xFD06) & 0x100 and _writes(device) == completed
            device.error = "write"

    _door_request(emu)
    emu.cpu.set_trace(fail_at_fault_save)
    try:
        # Three verify attempts exceed the usual DS2 helper's step budget.
        gate._call_native(emu, 0x23246, max_steps=500_000, r0=STACK)
    finally:
        emu.cpu.set_trace(None)
    assert emu.read_byte(0xE521) == 4 and emu.read_byte(0xE522) == NAK[2]
    assert emu.read(0xEA0C) & 0x80 and not emu.read(0xFD06) & 0x100
    assert emu.read_byte(LATCH) == 3 and emu.read_byte(0xE740) == 0
    assert emu.reset_count == 0 and _writes(device) == completed | set(failed)
    assert bytes(device.data[failed.start:]) == seed[failed.start:]
    _neighbors(emu)


def _case(gate, image, seed, version, commands, requested, failure=None, *, new_fault=False):
    emu, device = _reload(gate, image, seed, version)
    _check_live(gate, emu, LEARNED, CODES)
    _check_history(gate, emu, OLD_HISTORY)
    for command in commands:
        assert _ds2(gate, emu, *command) == ACK
    trims = NEUTRAL if requested & 1 else LEARNED
    codes = () if requested & 2 else CODES
    history = NO_HISTORY if requested & 2 else OLD_HISTORY
    _check_live(gate, emu, trims, codes)
    _check_history(gate, emu, history)
    assert not _writes(device) and bytes(device.data) == seed
    if version >= 3:
        assert emu.read_byte(LATCH) == requested
    if new_fault:
        # A genuine event after clear must survive. Supply the self-test reason,
        # then run stock BMW 100 evaluation and both diagnostic lists.
        emu.write(0xEA0C, 1)
        emu.reg.r[12] = 1
        gate._call_native(emu, 0x27C36, r0=STACK)
        codes = (100,)
        _check_live(gate, emu, trims, codes)
        _record_misfires(emu, 0x0C)
        history = NEW_HISTORY
        _check_history(gate, emu, history)
    if failure in ("second", "auxiliary"):
        _fault_write_failure(gate, emu, device, seed, auxiliary=failure == "auxiliary")
        # Observe the partially committed records without disturbing the
        # original controller, whose sticky failure must still block entry.
        restored, _ = _reload(gate, image, bytes(device.data), version)
        _check_live(gate, restored, NEUTRAL, CODES if failure == "second" else ())
        _check_history(gate, restored, OLD_HISTORY)
        if failure == "second":
            return
        device.error = None
        count = len(device.transactions)
        assert _ds2(gate, emu, 0x2A) == NAK
        assert emu.reset_count == 0 and emu.read_byte(0xE740) == 0
        assert len(device.transactions) == count and emu.read_byte(LATCH) == 3
        # Only a repeat of the actual stock clear resets the native error.
        assert _ds2(gate, emu, *DTC) == ACK
        assert not emu.read(0xEA0C) & 0xC0 and emu.read_byte(LATCH) == 3
    elif failure:
        if failure == "write":
            device.error = "write"
        else:
            emu.write_byte(failure, 0)
        assert _ds2(gate, emu, 0x2A) == NAK
        assert emu.reset_count == 0 and emu.read_byte(0xE740) == 0
        assert emu.read_byte(LATCH) == requested and bytes(device.data) == seed
        if failure == "write":
            assert _writes(device) == set(FUEL)
            assert emu.read(0xEA0C) & 0x80 and not emu.read(0xFD06) & 0x100
        else:
            assert not _writes(device)
        return
    pending = requested if version >= 3 else 0
    _enter(emu, image, pending)
    expected = set(MARKER)
    for mask, record, minimum in ((1, FUEL, 3), (2, FAULTS, 3), (2, AUXILIARY, 4)):
        if version >= minimum and pending & mask:
            expected.update(record)
        # A corrupt record falling back to neutral must not pass as a save.
        payload = device.data[record.start:record.stop - 2]
        check = int.from_bytes(device.data[record.stop - 2:record.stop], "little")
        assert sum(payload) + 1 == check
    assert _writes(device) == expected
    assert device.data[0x1DD:0x1E0] == b"\x01\x02\x03"
    restored, _ = _reload(gate, image, bytes(device.data), version)
    _check_live(gate, restored, trims if version >= 3 else LEARNED, codes if version >= 3 else CODES)
    _check_history(gate, restored, history if version >= 4 else OLD_HISTORY)


def verify(gate):
    references = (
        (gate.STOCK_413_PATH, "SS1v2", "89f31cbb70466ad39b23571e3c1c533251275182e8e2502c214a208e83f64487"),
        (gate.STOCK_PATH, "1406464", "2d3ab7db6fe0f9a1f4680339f416aeeef43871730cd468cfd990f6dc80c03208"),
    )
    for path, variant, digest in references:
        stock = gate._bind_image(path.read_bytes(), variant)
        assert sha256(stock).hexdigest() == digest
        seed = _seed(gate, stock)
        for version, patch_id in ((2, "door_magic_v2"), (3, "door_magic_v3"), (4, "door_magic")):
            patch = gate.PATCHES[patch_id]
            assert patch["version"] == f"V{version}"
            image, _ = gate.patch_ms41.build(
                stock, ["amd_flash", "softbsl_loader", "cal_guard", patch_id],
                marker="B", allow_deprecated=version < 4)
            assert gate.patch_ms41.is_applied(image, patch)
            gate._bind_image(image, variant)
            print(variant, patch_id, sha256(image).hexdigest(), flush=True)
            _case(gate, image, seed, version, (ALL, DTC), 3)
            if version == 4:
                _case(gate, image, seed, version, (), 0)
                _case(gate, image, seed, version, ((0x43, 1, 0),), 0)
                _case(gate, image, seed, version, (LAMBDA,), 1)
                _case(gate, image, seed, version, (DTC,), 2)
                _case(gate, image, seed, version, (DTC,), 2, new_fault=True)
                _case(gate, image, seed, version, (DTC, LAMBDA), 3, "second")
                _case(gate, image, seed, version, (LAMBDA, DTC), 3, "auxiliary")
                for failure in (0xE654, 0xFD5D, "write"):
                    _case(gate, image, seed, version, (LAMBDA,), 1, failure)
            print(variant, patch_id, "PASS", flush=True)


if __name__ == "__main__":
    from engines.patcher import verify_ms412_emulator

    verify(verify_ms412_emulator)
