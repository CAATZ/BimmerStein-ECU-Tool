"""Guard native three-injector acquisition pulses from both CC13 and CC15."""
from pathlib import Path


ENTRY = 0x7800
# Native duration word, first CC13 transaction and CC15 address shift.
FAMILY = {
    "MS41.0": (0xF0E8, 0x320F0, 0x82),
    "MS41.1": (0xF682, 0x3E8FC, 0),
    "MS41.2": (0xF68C, 0x3CD9A, 0),
    "MS41.3": (0xF68C, 0x3CD9A, 0),
}
CRANK = ((0x45E8, 0x31), (0x4612, 0x0E), (0x4A34, 0x31),
         (0x4A5E, 0x0E), (0x4D7A, 0x0E), (0x4DA4, 0x31))
CAM = ((0, 0x0E), (0x2C, 0x31), (0x60, 0x0E), (0x8A, 0x31))


def stock_transaction(reg, duration, mask):
    if mask == 0x0E:
        off = "1aa9 00ff 0aa9 f000"
        on = "0ae0 0ef1 1aa9 ddff 0aa9 f0d0"
        channels = (1, 2, 3)
    else:
        off = "0aa9 0f00 0aaa ff00"
        on = "0ae0 31ce 0aa9 0f0d 0aaa ffdd"
        channels = (0, 4, 5)
    operand = 0xF0 + reg
    load = bytes((0xF2, operand)) + duration.to_bytes(2, "little")
    add_timer = bytes((0x02, operand, 0x52, 0xFE))
    deadlines = b"".join(bytes((0xF6, operand, 0x80+2*ch, 0xFE)) for ch in channels)
    return bytes.fromhex(off) + load + add_timer + deadlines + bytes.fromhex(on)


def _site(reg, duration, mask):
    """Same native deadline register on return, including zero-duration requests."""
    operand = 0xF0 + reg
    # Native loads duration at +4 CPU states and captures T1 at +6. Sample
    # those sources at the same instruction times, including near T1 rollover.
    # CMP sets C for any owner or reservation; MOV sets Z for zero width
    # while preserving C. SCXT snapshots T1 without changing either flag.
    # ULE (C or Z) takes the guarded path before touching any mode or pin.
    prefix = bytes.fromhex("c68800f0 428ed8fd")
    prefix += bytes((0xF2, operand)) + duration.to_bytes(2, "little")
    prefix += bytes.fromhex("d6f152fe fd06")        # SCXT R1,T1 / JMPR ULE,call
    prefix += stock_transaction(reg, duration, mask)[:8]
    prefix += bytes((0x0A, 0xE0, mask, 0xC0))     # BFLDL P2: assert only this group
    entry = ENTRY + (8 if reg == 6 else 0) + (4 if mask == 0x31 else 0)
    call = bytes((0xDA, 0, entry & 255, entry >> 8))
    suffix = bytes.fromhex("fcf1 fc88 cc00")        # POP R1 / POP PSW / NOP
    assert len(prefix)+len(call)+len(suffix) == 40
    return prefix, call, suffix, entry


def _check_continuation(stock, site):
    # The replacement restores the incoming PSW. The native continuation
    # sets its own arithmetic flags or enters the timestamp/RETI tail.
    pc = site + 40
    for _ in range(2):
        off = pc ^ 0x4000
        op = stock[off:off+4]
        if op[:2] == b"\xea\x00":
            pc = (pc & 0xF0000) | int.from_bytes(op[2:], "little")
        elif op[0] == 0x0D:
            pc += 2 + 2*int.from_bytes(op[1:2], "little", signed=True)
        else:
            break
    off = pc ^ 0x4000
    assert stock[off:off+2] in (b"\xff\x00", b"\xbe\x27", b"\xbe\x2f") or (
        stock[off:off+6] == bytes.fromhex("f64f78fa fc08")), hex(site)


def apply(cut, family, stock):
    duration, cam, shift = FAMILY[family]
    sites = [(site-shift, 6, mask) for site, mask in CRANK]
    sites.extend((cam+delta, 2, mask) for delta, mask in CAM)
    name = "ignition_cut_v21_cam_group"
    body = bytes.fromhex(Path(__file__).with_name(name+".hex").read_text())
    # The two clean crank exits use R6 for the remaining interval. All
    # three native closing compares and both mode strobes already ran.
    from .v21_cam_selectors import _fit
    for offset in (0x1CA, 0x1E4):
        assert body[offset:offset+4] == bytes.fromhex("22f652fe")
    body = _fit(body, bytes.fromhex("42f6"), 0xF68C, duration, 2)
    off = ENTRY ^ 0x4000
    assert len(body) <= 0x200 and stock[off:off+len(body)] == b"\xff" * len(body)
    cut["edits"].append(dict(name=name, off=off, expect=(b"\xff"*len(body)).hex(), data=body.hex()))
    for site, reg, mask in sites:
        original = stock_transaction(reg, duration, mask)
        off = site ^ 0x4000
        assert stock[off:off+40] == original, (family, hex(site))
        _check_continuation(stock, site)
        if reg == 2:
            continue
        prefix, call, suffix, entry = _site(reg, duration, mask)
        # Keep the CALLS itself a distinct edit for the existing splice checker.
        pos = 0
        for part in (prefix, call, suffix):
            cut["edits"].append(dict(off=off+pos, expect=original[pos:pos+len(part)].hex(), data=part.hex()))
            pos += len(part)
        cut["cave"]["splices"].append(dict(off=off+len(prefix), base=entry ^ 0x4000, op="calls"))
    cut["cave"]["fixed_ipw"].update(cam_group_entry=ENTRY, cam_group_duration_ram=duration,
                                    cam_group_sites=[s for s, _, _ in sites])
    from . import v21_cam_dispatch, v21_cam_selectors
    v21_cam_selectors.apply(cut, family, stock)
    v21_cam_dispatch.apply(cut, family, stock)
