"""Move CC15 acquisition eligibility ahead of the native compare disarms."""
from pathlib import Path


HERE = Path(__file__).parent
SELECTOR_BASE = 0x6520
SELECTOR_SIZE = 216


def _word(value):
    return value.to_bytes(2, "little")


def _fit(code, opcode, before, after, count=1):
    old = opcode + _word(before)
    assert code.count(old) == count, old.hex()
    return code.replace(old, opcode + _word(after))


def _recurring(cut, stock, duration, shift, selector, base):
    second = selector == 114
    entry, slow, inhibit = (0x49FC, 0x4A1E, 0x4A86) if second else (0x45AE, 0x45D2, 0x463A)
    entry, slow, inhibit = (n-shift for n in (entry, slow, inhibit))
    ptr = (0x40EA-shift) ^ 0x4000
    table = (int.from_bytes(stock[ptr:ptr+2], "little") & 0x3FFF) ^ 0x4000
    slot = table + 2*selector
    assert stock[slot:slot+2] == _word(entry)
    original = stock[entry ^ 0x4000:(entry ^ 0x4000)+0x3A]
    history = int.from_bytes(original[2:4], "little")
    assert original[:2] == bytes.fromhex("c2f6") and original[4:10] == bytes.fromhex("5c164ae0f6d0")
    assert original[10:14] == bytes.fromhex("f7fc") + _word(history)
    assert original[14:16] == bytes.fromhex("8a00") and original[17] == 0x40
    code = bytes.fromhex((HERE / "ignition_cut_v21_cam_selector.hex").read_text())
    assert len(code) <= SELECTOR_SIZE
    for opcode, before, after, count in (
        ("c2f6", 0xFCA4, history, 3), ("f7fc", 0xFCA4, history, 1),
        ("f2f8", 0xF68C, duration, 1), ("e6f8", 0x45AE, entry, 2),
        ("ea00", 0x45BC, entry+14, 1), ("ea00", 0x463A, inhibit, 1),
    ):
        code = _fit(code, bytes.fromhex(opcode), before, after, count)
    sync = stock[slow ^ 0x4000:(slow ^ 0x4000)+2]
    assert sync in (bytes.fromhex("8f2f"), bytes.fromhex("8f27"))
    assert code.count(bytes.fromhex("8f2f")) == 1
    code = code.replace(bytes.fromhex("8f2f"), sync)
    if second:
        branch = code.index(bytes.fromhex("d6f6befa")) + 4
        assert code[branch:branch+2] == bytes.fromhex("8af6") and code[branch+3] == 0
        code = code[:branch] + b"\x9a" + code[branch+1:]
    off = base ^ 0x4000
    assert stock[off:off+len(code)] == b"\xff" * len(code)
    cut["edits"].append(dict(name=f"cc15_selector_{selector}", off=off,
                             expect=stock[off:off+len(code)].hex(), data=code.hex()))
    cut["edits"].append(dict(off=slot, expect=_word(entry).hex(), data=_word(base).hex()))
    return {mask: base + code.index(pattern) for mask, pattern in (
        (0x31, bytes.fromhex("0aa90f000aaaff00")), (0x0E, bytes.fromhex("1aa900ff0aa9f000")))}


def _first_sync(cut, stock, duration, shift):
    base = SELECTOR_BASE + 2*SELECTOR_SIZE
    code = bytes.fromhex((HERE / "ignition_cut_v21_sync_selector.hex").read_text())
    start = 0x4D42-shift
    off = start ^ 0x4000
    native = stock[off:off+48]
    flag = native[1:2]
    assert flag in (b"\x27", b"\x2f")
    signature = bytes.fromhex("bf2ff056e7f07c004ae000d68a2f3d101f2f6fa38a0003e0"
                              "46f68001ed09e7fc310065fcbefae1ec65fcbefaef000d2d")
    assert native == signature.replace(b"\x2f", flag)
    code = _fit(code, b"\xea\x00", 0x4DCC, 0x4DCC-shift, 2)
    code = _fit(code, b"\xea\xe0", 0x4D72, 0x4D72-shift)
    for op in (b"\xbf", b"\x8a", b"\x1f"):
        code = code.replace(op + b"\x2f", op + flag)
    # The three entries restore the sync indication, period and tooth.
    restoration = native[:8]
    assert code.count(restoration) == 3
    slow = base + code.index(restoration)
    reset = base + code.index(restoration, slow-base+1)
    skip = base + code.rindex(restoration)
    # Release six states by deferring the three private crank writes. The
    # cam pin sample, native enable, bank decision and both disarms retain
    # their original times on the positive path.
    prelude = bytes.fromhex("428ed8fd f2f5") + _word(duration) + b"\xea\xf0" + _word(slow)
    prelude += native[8:12] + bytes((0x8A, flag[0], 10, 0x10)) + native[16:20]
    prelude += bytes.fromhex("8a0004e0") + native[24:28] + b"\xea\xe0" + _word(base)
    prelude += b"\xea\x00" + _word(reset) + b"\xea\x00" + _word(skip)
    assert len(prelude) == 44
    # Gap recognition has already set RL0 to the recovered tooth. Its native
    # branch enters at the bit-1 test, bypassing the acquisition initialization.
    # Reuse the displaced reset exit for a jump to that same test in the cave.
    gap = start - 0x66
    gap_off = gap ^ 0x4000
    assert stock[gap_off:gap_off + 2] == bytes.fromhex("0d38")
    assert gap + 2 + 2 * 0x38 == start + 12
    test = slow + 12
    assert code[test - base:test - base + 2] == native[12:14]
    cut["edits"].append(dict(name="cc15_recovered_gap", off=gap_off, expect="0d38",
                             data=bytes((0x0D, (start + len(prelude) - gap - 2) // 2)).hex()))
    prelude += b"\xea\x00" + _word(test)
    cut["edits"].append(dict(off=off, expect=native.hex(), data=prelude.hex()))
    place = base ^ 0x4000
    assert stock[place:place+len(code)] == b"\xff"*len(code)
    cut["edits"].append(dict(name="cc15_sync_acquisition", off=place,
                             expect=stock[place:place+len(code)].hex(), data=code.hex()))
    return {0x4D7A-shift: base + code.index(bytes.fromhex("1aa900ff0aa9f000")),
            0x4DA4-shift: base + code.index(bytes.fromhex("0aa90f000aaaff00"))}


def apply(cut, family, stock):
    from .v21_cam_group import FAMILY
    duration, _, shift = FAMILY[family]
    aliases = {}
    for index, (selector, bank31, bank0e) in enumerate(((54, 0x45E8, 0x4612), (114, 0x4A34, 0x4A5E))):
        starts = _recurring(cut, stock, duration, shift, selector, SELECTOR_BASE + index*SELECTOR_SIZE)
        aliases[bank31-shift] = starts[0x31]
        aliases[bank0e-shift] = starts[0x0E]
    aliases.update(_first_sync(cut, stock, duration, shift))
    cut["cave"]["fixed_ipw"]["cam_group_fast_sites"] = {str(k): v for k, v in aliases.items()}
