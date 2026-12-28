"""Reproduce the shared 1406464 / SHINDE1 Door Magic V3 edits.

The two native clear routines and their replies stay stock. Only their
dispatcher return jumps record intent. The application EEPROM-load prologue
initializes the byte before diagnostics can run, even after a warm restart.
Addresses passed to CALLS/JMPS are CPU addresses, descriptor edits use file
offsets. No state is shared with the loader or its transient RAM agent.
"""
from .cal_guard_exact import CC_EQ, CC_NE, CC_UC, _Assembler


BODY = 0x3AE00
STUB = 0x39C50  # reclaim the old V2 door when upgrading
PENDING = 0xD831  # byte only, between historical D830 byte and D832 word
FUEL, FAULTS = 1, 2
RETURN = 0x023506  # restores the dispatcher's saved R9/R8 and returns


def _remember(a, mask):
    # R8 is about to be restored by the native epilogue. Keep R4 intact.
    a.emit(0xF0, 0x84)  # MOV R8,R4
    if mask == FUEL:
        a.movb_mem(8, 0xE423)
        a.emit(0x69, 0x84)  # ANDB RL4,#4 (lambda, including reset-all)
        a.jmpr(CC_EQ, "done")
    a.movb_reg_imm(8, mask)
    a.emit(0x75, 0xF8, PENDING, PENDING >> 8)  # ORB pending,RL4
    a.label("done")
    a.emit(0xF0, 0x48)  # MOV R4,R8
    a.jmps(RETURN)


def _check_eeprom(a):
    a.mov_mem(4, 0xEA0C)
    a.emit(0x66, 0xF4, 0xC0, 0)  # native bus timeout / compare failure
    a.jmpr(CC_NE, "failed")


def _save(a, mask, writers, next_label):
    a.movb_mem(8, PENDING)
    a.emit(0x69, 0x80 | mask)  # ANDB RL4,#mask
    a.jmpr(CC_EQ, next_label)
    if mask == FUEL:
        # Match shutdown eligibility. Without FD5C.15 the stock writer
        # would checksum the old mirror without taking a live snapshot.
        a.movb_mem(8, 0xE654)
        a.emit(0x67, 0xF8, 0x20, 0)
        a.jmpr(CC_EQ, "failed")
        a.mov_mem(4, 0xFD5C)
        a.emit(0x66, 0xF4, 0, 0x80)
        a.jmpr(CC_EQ, "failed")
    for writer in writers:
        a.emit(0x8E, 0x03)  # BCLR FD06.8, don't inherit a previous compare
        a.calls(writer)
        a.mov_mem(4, 0xFD06)
        a.emit(0x66, 0xF4, 0, 1)  # FD06.8 set after successful readback
        a.jmpr(CC_EQ, "failed")
        _check_eeprom(a)
    a.label(next_label)


def assemble():
    """Reproduce the original V3, which saved only the main fault list."""
    return _assemble(fault_writers=(0x0266B8,))


def _assemble(*, fault_writers):
    stub = _Assembler(STUB ^ 0x4000, 30)
    stub.emit(0xF7, 0x8E, PENDING, PENDING >> 8)  # MOVB pending,ZEROS
    stub.mov_reg_imm(12, 0xF2A8)  # displaced load destination
    stub.rets()
    faults = stub.pc
    _remember(stub, FAULTS)

    a = _Assembler(BODY ^ 0x4000, 246)
    a.movb_mem(8, 0xE653)
    a.cmpb(8, 0x2A)
    a.jmpr(CC_NE, "nak")
    a.movb_mem(8, PENDING)
    a.jmpr(CC_EQ, "enter")  # ordinary reads and writes retain V2 behavior
    a.cmpb(8, FUEL | FAULTS)
    a.jmpr(0xE, "nak")  # CC_UGT, corrupt latch

    # Use the dispatcher ABI. The native writers preserve R6..R9, use
    # caller-scratch R1..5/R12..15 and service the watchdog between pages.
    # Don't add a register frame on the application's small R0 stack.
    _check_eeprom(a)
    _save(a, FUEL, (0x0265F2,), "check_faults")
    # Serialize current state. Never repeat the clear at entry because a
    # newly confirmed fault must survive the transfer.
    _save(a, FAULTS, fault_writers, "saved")
    a.jmpr(CC_UC, "enter")
    a.label("failed")
    a.label("nak")
    a.calls(0x02385E)
    a.jmps(RETURN)
    a.label("enter")
    a.movb_reg_imm(8, 1)
    a.emit(0xF7, 0xF8, 0x40, 0xE7)
    a.calls(0x001A62)
    a.label("spin")
    a.jmpr(CC_UC, "spin")
    fuel = a.pc
    _remember(a, FUEL)

    edits, splices = [], []
    for offset, expected, address, op in (
        (0x27386, "da025e38", a.base, "jmps"),
        (0x22CBE, "e6fca8f2", stub.base, "calls"),
        (0x27320, "ea000635", faults, "jmps"),
        (0x27358, "ea000635", fuel, "jmps"),
    ):
        transfer = _Assembler(offset ^ 0x4000, 4)
        getattr(transfer, op)(address)
        edits.append(dict(off=offset, expect=expected, data=transfer.finish().hex()))
        splices.append(dict(off=offset, base=address ^ 0x4000, op=op))
    for block in (stub, a):
        code = block.finish()
        if block is stub:
            code = code.ljust(30, b"\xff")  # check the entire retired V2 region
        edits.append(dict(off=block.base ^ 0x4000, expect="ff" * len(code), data=code.hex()))
    return edits, splices
