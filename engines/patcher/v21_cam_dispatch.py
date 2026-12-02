"""Execute CC13's positive group on the native timer and bank-selection states."""
from hashlib import sha256
from pathlib import Path

from . import v20_launch
from .v21_cam_selectors import _fit, _word


GUARD_BASE = 0x62A0
NATIVE_HASH = {
    "MS41.0": "003a9a5ac964b3908dbde18f4e30ba2852669abb0a85c0ae58413a866a759658",
    "MS41.1": "7a608a69337cb81c45bea0e65646c77de03e17a869ae91bf2b93497709548f35",
    "MS41.2": "31c7c65c9b40b9d62911599abd96ba1813667c73cf9205003830b6a764e7780a",
    "MS41.3": "31c7c65c9b40b9d62911599abd96ba1813667c73cf9205003830b6a764e7780a",
}


def apply(cut, family, stock):
    from .v21_cam_group import CAM, FAMILY, _site, stock_transaction
    duration, first, shift = FAMILY[family]
    bank = {"MS41.0": 0xFC34, "MS41.1": 0xFCB4}.get(family, 0xFAF8)
    flag = 0x27 if shift else 0x2F
    start = first - 0x44
    end = first + 0xD2
    tail = first + 0x1EA
    first_block = {"MS41.0": 0x338A0, "MS41.1": 0x3F8FA}.get(family, 0x3F2A0)
    cleanup = 0x6384

    def positive(mask):
        data = bytearray(stock_transaction(2, duration, mask))
        data[30:32] = bytes((mask, 0xC0))
        return bytes(data)

    def edit(cpu, old, new, name=None):
        off = cpu ^ 0x4000
        assert len(old) == len(new) and stock[off:off+len(old)] == old, (family, hex(cpu))
        item = dict(off=off, expect=old.hex(), data=new.hex())
        if name:
            item["name"] = name
        cut["edits"].append(item)

    code = bytes.fromhex(Path(__file__).with_name("ignition_cut_v21_cam_dispatch.hex").read_text())
    code = _fit(code, b"\xf2\xf2", 0xF68C, duration, 3)
    code = _fit(code, b"\xea\x00", 0xCF84, tail & 0xFFFF, 2)
    code = _fit(code, b"\xea\xe0", 0xF584, first_block & 0xFFFF)
    for op in (b"\x9a", b"\x1f"):
        code = code.replace(op + b"\x2f", op + bytes([flag]))
    original = stock[start ^ 0x4000:(start ^ 0x4000) + end-start]
    assert sha256(original[:246]).hexdigest() == NATIVE_HASH[family]
    assert original[246:250] == bytes.fromhex("ff00 0d0e")
    inhibit = original[250:]
    assert inhibit == bytes.fromhex("8ae005d0 e7f43100 65f4befa 0d03 e1e4 65f4befa 438ebefa 3d01 ef00")
    # The second 31-bank originally fell through. Place its raw transaction so
    # the native inhibited-bank continuation still starts on the same state.
    final_31 = positive(0x31) + bytes.fromhex("ff00 e6f43100 cc00")
    assert len(code) <= len(original)-len(final_31)
    code = code.ljust(len(original)-len(final_31), b"\xff") + final_31
    edit(start, original, code, "cc13_acquisition_dispatch")

    # Move the final diagnostic SUBB/return verbatim. Its original branch is
    # still taken on the same condition and has the same instruction timing.
    diag = bytes.fromhex("258f8efa fc08 1a88f0f0 fb88")
    old = first - 0xFA
    assert stock[old ^ 0x4000:(old ^ 0x4000)+12] == diag
    site = first - 0x104
    displacement = (start+code.index(diag)-site-2)//2
    assert 0 < displacement < 128
    edit(site, b"\x8d\x04", bytes((0x8D, displacement)))
    edit(first-0x142, bytes.fromhex("9a0028b0"), bytes.fromhex("9a0024b0"))
    # Only count one reaches this branch after computing a valid new period.
    # Other successful period branches leave through the count-zero entry.
    one = code.index(diag)+len(diag)
    branch = first-0x6E
    offset = (start+one-branch-2)//2
    assert 0 < offset < 128
    edit(branch, bytes.fromhex("9d14"), bytes((0x9D, offset)))

    # A saturating decrement and the saved/loaded divide words buy six states.
    # Subtracting the nonzero-width borrow from the owner/reservation word
    # borrows only when that whole word is zero and the width is positive.
    # Both reads of CC13 remain at the native times, on either overflow branch.
    counter = _word(0xFB48 if shift else 0xFC9E)
    prelude = b"\x43\x8e" + counter + b"\x35\x8e" + counter + bytes.fromhex("c6870000 d6f4d8fd")
    prelude += b"\x42\x8e" + _word(duration) + bytes.fromhex("3840")
    original = diag[-8:] + b"\x43\x8e" + counter + b"\x2d\x02\x05\x8f" + counter
    original += bytes.fromhex("c6870000 ec06 ec07")
    # MOV of the capture preserves carry. SUBC R4,R4 expands the borrow
    # to a full-word mask. Both period subtractions read the CC13-owned FA7E.
    calc = bytes.fromhex("f2f09afe f2f17efa 8af00ef0 9acf0c70 258f82fa 2001 "
                         "358e82fa c2f182fa f64d7efa f78f82fa 0d09 2001 358e82fa "
                         "c2f182fa f64d7efa f78e82fa")
    new_calc = calc.replace(bytes.fromhex("f2f17efa"), b"\x32\xf4" + _word(bank+8))
    new_calc = new_calc.replace(bytes.fromhex("2001"), bytes.fromhex("22f07efa"))
    for before, after in (("8af00ef0", "8af00ff0"), ("9acf0c70", "9acf0d70"), ("0d09", "0d0a")):
        new_calc = new_calc.replace(bytes.fromhex(before), bytes.fromhex(after))
    edit(first-0xF6, original + calc, prelude + new_calc)
    edit(first-0x9A, bytes.fromhex("f6f00efe f6f10cfe"),
         b"\xd6\x06" + _word(bank+2) + b"\xd6\x07" + _word(bank))

    # Raw writers are genuine fallback entry points for zero and protected
    # commands. Their full 40-byte body still samples T1 at the native offset.
    extra = bytearray()
    guards = {}
    fast = {}
    for index, (delta, mask) in enumerate(CAM):
        site = first+delta
        location = GUARD_BASE+len(extra)
        guards[str(site)] = location
        assert stock[site ^ 0x4000:(site ^ 0x4000)+40] == stock_transaction(2, duration, mask)
        pre, call, post, _ = _site(2, duration, mask)
        extra.extend(pre + call + post + v20_launch._jump(tail if index < 2 else 0x63E4))
        if index >= 2:
            fast[str(site)] = start+code.index(positive(mask))
    assert GUARD_BASE+len(extra) == 0x6350
    # The protected bank stays on its real guarded entry. Zero has no output
    # writes: enter one of two fixed-time tails to preserve the asymmetric
    # bank return jump and the original CC13 interrupt-clear boundary.
    extra.extend(bytes.fromhex("8ae0e8d0 0dd1 0d00 0d00 0d00 ff00") + v20_launch._jump(end))
    extra.extend(b"\xff"*2)
    assert GUARD_BASE+len(extra) == 0x6364
    extra.extend(inhibit + v20_launch._jump(end))

    # Keep the native PSW mask and CC13 request-clear strobes before restoring
    # the saved register/optional divide frame. RH3 keeps the post-decrement
    # count through the ISR and identifies whether DIVLU actually ran.
    assert GUARD_BASE+len(extra) == cleanup
    body = bytes.fromhex(Path(__file__).with_name("ignition_cut_v21_cam_cleanup.hex").read_text())
    extra.extend(_fit(body, b"\x42\xf4", 0xF68C, duration, 2))
    assert GUARD_BASE+len(extra) == 0x63E4
    extra.extend(bytes.fromhex("ff00") + v20_launch._jump(end))
    assert GUARD_BASE+len(extra) == 0x63EA
    # First sync always divided. Use the skipped compare writes to restore
    # its frame, then enter the native last two pops/IRQ clear/RETI on time.
    extra.extend(bytes.fromhex("758fbefa fc07 fc06 fcf4 cc00 cc00") +
                 bytes((0xBE, flag)) + v20_launch._jump(tail+6))
    edit(tail+2, bytes.fromhex("fc07 fc06"), v20_launch._jump(cleanup))
    edit(GUARD_BASE, b"\xff"*len(extra), bytes(extra), "cc13_acquisition_helpers")

    # Accepted first sync took a native four-state branch here. Save its bank
    # and publish FABE in the old exit-jump slots, before native CC13IR clear.
    a = bytearray(bytes.fromhex("9af400f0 8ae000d0"))
    for i, (_, mask) in enumerate(CAM[:2]):
        if i:
            a[6] = (len(a)-8)//2
        fast[str(first+CAM[i][0])] = first_block+len(a)
        a.extend(positive(mask))
        a.extend(bytes.fromhex("e0e4") if mask == 0x0E else bytes.fromhex("e6f43100"))
        a.extend(bytes.fromhex("758fbefa") + bytes((0xBE, flag)) + v20_launch._jump(cleanup))
    a[2] = (len(a)-4)//2
    a.extend(b"\xf2\xf2" + _word(duration) + bytes.fromhex("3d06 8ae000d0 f2f252fe") +
             v20_launch._jump(0x63EA))
    a.extend(bytes.fromhex("758fbefa 8ae002d0") + v20_launch._jump(0x62A0) + v20_launch._jump(0x62CC))
    if family == "MS41.1":
        # This image's V20 control cave already reserves 150 bytes of erased
        # padding after its active body; using it preserves all independent patches.
        owner = v20_launch._edit(cut, 0x3F8C0)
        blob = bytearray.fromhex(owner["data"])
        begin = first_block-0x3F8C0
        assert blob[begin:begin+len(a)] == b"\xff"*len(a)
        blob[begin:begin+len(a)] = a
        owner["data"] = blob.hex()
    else:
        edit(first_block, b"\xff"*len(a), bytes(a), "cc13_first_synchronized_bank")
    fixed = cut["cave"]["fixed_ipw"]
    fixed["cam_group_guarded_sites"] = guards
    fixed["cam_group_fast_sites"].update(fast)
