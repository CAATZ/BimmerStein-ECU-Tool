"""Install injector entry hooks after checking each displaced stock channel sequence."""
from hashlib import sha256
from pathlib import Path

from . import v20_launch

# The helper starts with one four-byte jump-table entry per native hook.
INJECTOR_HOOKS = (
    ("matched_primary", 0x4238),
    ("catchup_primary", 0x5A1C),
    ("grouped", 0x4170),
    ("supplemental_t4", 0x5AFC),
    ("supplemental_crank", 0x4306),
    ("catchup_exit", 0x5AEC),
    ("supplemental_exit", 0x5CF8),
)
HOOK_ORIGINALS = {
    "MS41.0": ("d4871aaa", "61176112", "f2f8cafa", "f3f080fa", "d48726aa", "f2f2cefa", "8a271da0"),
    "MS41.1": ("d4872cae", "61176112", "f2f820fc", "f3f080fa", "d48738ae", "f2f224fc", "8a2f1da0"),
    "MS41.2": ("d48706ae", "61176112", "f2f820fc", "f3f080fa", "d48712ae", "f2f224fc", "8a2f1da0"),
    "MS41.3": ("d48706ae", "61176112", "f2f820fc", "f3f080fa", "d48712ae", "f2f224fc", "8a2f1da0"),
}
GROUP_CHANNEL_TESTS = (0x4184, 0x41A0, 0x41BC, 0x41D8, 0x41F4, 0x4210)
SUPPLEMENTAL_CHANNEL_TESTS = (0x5B10, 0x5B5E, 0x5BAC, 0x5BFA, 0x5C5C, 0x5CAA)

# The normal tooth entry runs before the coil and injector compares. The
# two native six-channel tables are the only indirect jumps inside this
# interval. Special gap/recovery entries may jump directly to the old
# FA78 store after it, so that separate store and RETI remain native.
CRANK_DISPATCH_HASHES = {
    "MS41.0": "d6c0df5951b8dcb390965228582290fa115b995cf5dce16f43e2e586c67e138a",
    "MS41.1": "eba29a17c46f399361b5a5340f8046333fc68a87f86cb3185feab8aebabc028d",
    "MS41.2": "1574609fe39c9db6d92bf08882b69adfbc0277948d6d7951e630b40550a340dc",
    "MS41.3": "1574609fe39c9db6d92bf08882b69adfbc0277948d6d7951e630b40550a340dc",
}

# Hashes cover all 129 tooth selectors and their native paths to the common
# dispatch or acquisition tail. Only selectors 59, 60, 119 and 120 generate
# a synthetic capture and enter the common dispatch with that phase.
CRANK_SELECTOR_HASHES = {
    "MS41.0": "a5c91f925b97a851f95f70e818c1005cbd8f1e6e400090debb30130c52873ae7",
    "MS41.1": "1452436319bff0526557fbffed27affa317f23beadd3732f0de9bb112603726c",
    "MS41.2": "41e9b3b04d8f008d2d0195704ea34df1d4352e409d4d7aa51bb57f1385727533",
    "MS41.3": "41e9b3b04d8f008d2d0195704ea34df1d4352e409d4d7aa51bb57f1385727533",
}

def _matched_primary(family, stock):
    """Bind the common sequential transaction to the exact native ABI."""
    data = bytes.fromhex(Path(__file__).with_name("ignition_cut_v21_primary.hex").read_text())
    # Exit instructions retain the original bank, native dispatch table and
    # published timer words. Other families differ only at these operands.
    shift = 0x82 if family == "MS41.0" else 0
    timers = 0xFACA if shift else 0xFC20
    table = bytes.fromhex(HOOK_ORIGINALS[family][0])
    off = (0x4238-shift) ^ 0x4000
    assert stock[off:off+4] == table
    for before, after, count in (
        ("fa00fc42", v20_launch._jump(0x42FC-shift), 2),
        ("fa003c42", v20_launch._jump(0x423C-shift), 1),
        ("d48706ae", table, 1),
        ("d46728fc", b"\xd4\x67" + (timers+8).to_bytes(2, "little"), 1),
        ("02f620fc", b"\x02\xf6" + timers.to_bytes(2, "little"), 1),
        ("02f622fc", b"\x02\xf6" + (timers+2).to_bytes(2, "little"), 1),
    ):
        source = bytes.fromhex(before)
        assert data.count(source) == count
        data = data.replace(source, after)
    return data


def apply(cut, family, stock):
    base = 0x07200 if family == "MS41.1" else 0x3FA00
    name = f"ignition_cut_v21_ms41{family[-1]}_injectors"
    data = bytes.fromhex(Path(__file__).with_name(name + ".hex").read_text())
    offset = base ^ 0x4000
    original = b"\xff" * len(data)
    assert stock[offset:offset + len(data)] == original
    cut["edits"].append(dict(name=name, off=offset, expect=original.hex(), data=data.hex()))
    primary = _matched_primary(family, stock)
    primary_base = 0x7A00
    primary_off = primary_base ^ 0x4000
    empty = b"\xff" * len(primary)
    assert len(primary) <= 0x200 and stock[primary_off:primary_off+len(primary)] == empty
    cut["edits"].append(dict(name="ignition_cut_v21_primary", off=primary_off,
                             expect=empty.hex(), data=primary.hex()))
    # The two fixed-primary mask loads use the same DPP2 page as the
    # native dispatcher. Bind the six ROM words on the input image.
    masks = bytes.fromhex("0100 0200 0400 0800 1000 2000")
    mask_off = 0x2316 ^ 0x4000
    assert primary.count(bytes.fromhex("d46716a3")) == 2
    assert stock[mask_off:mask_off+len(masks)] == masks
    cut["edits"].append(dict(off=mask_off, expect=masks.hex(), data=masks.hex()))
    shift = 0x82 if family == "MS41.0" else 0
    hook_sites = {}
    for index, (role, cpu) in enumerate(INJECTOR_HOOKS):
        entry = 4 * index
        jump = data[entry:entry + 4]
        destination = (base & 0xF0000) | int.from_bytes(jump[2:], "little")
        assert jump[:2] == b"\xea\x00" and base + 4 * len(INJECTOR_HOOKS) <= destination < base + len(data)
        site = cpu - shift
        target = primary_base if role == "matched_primary" else base + entry
        if role == "matched_primary":
            assert data[destination-base:destination-base+4] == v20_launch._jump(primary_base)
        v20_launch._hook(cut, stock, site, target, bytes.fromhex(HOOK_ORIGINALS[family][index]))
        hook_sites[role] = site
    # The per-channel wrappers test the original live inhibit and the private
    # busy flag at the native decision, even if an interrupt interleaved.
    for sites, table_index, native_word, first_bit, displacements in (
        (GROUP_CHANNEL_TESTS, 8, 0x02, 0, (12, 12, 12, 12, 12, 0x74)),
        (SUPPLEMENTAL_CHANNEL_TESTS, 14, 0xF3, 8, (0x25, 0x25, 0x25, 0x2F, 0x25, 0x25)),
    ):
        for channel, cpu in enumerate(sites):
            site = cpu - shift
            bit = (first_bit + channel) << 4
            branch = bytes((0x8A, native_word, displacements[channel], bit))
            entry = 4 * (table_index + channel)
            assert data[entry:entry + 2] == bytes.fromhex("ea00")
            stub = ((base & 0xF0000) | int.from_bytes(data[entry+2:entry+4], "little")) - base
            assert 80 <= stub < len(data) - 15
            assert data[stub:stub + 8] == bytes((0x8A, native_word, 4, bit, 0x8A, 0x6D, 2, bit))
            assert data[stub + 8:stub + 12] == v20_launch._jump(site + 4)
            assert data[stub + 12:stub + 16] == v20_launch._jump(site + 4 + 2 * displacements[channel])
            v20_launch._hook(cut, stock, site, base + stub, branch)

    start, tail = 0x40EE - shift, 0x434C - shift
    native = stock[start ^ 0x4000:(0x438E - shift) ^ 0x4000]
    assert sha256(native).hexdigest() == CRANK_DISPATCH_HASHES[family]
    for ptr, first, stride in ((0x423A, 0x423E, 0x20), (0x4308, 0x430C, 8)):
        addr = (ptr - shift) ^ 0x4000
        table = (int.from_bytes(stock[addr:addr+2], "little") & 0x3FFF) ^ 0x4000
        targets = [first - shift + stride * ch for ch in range(6)]
        assert stock[table:table + 12] == b"".join(n.to_bytes(2, "little") for n in targets)

    # The application trampoline still enters SCXT CP with the original bank.
    # Put a two-state MOV of the hardware latch in its two-state pipeline slot.
    # The extra instruction word fits in the retired interval body. The boot
    # vector and original bank/selector sequence remain intact.
    prologue = 0x40DC - shift
    bank = {"MS41.0": 0xFC42, "MS41.1": 0xFCC2}.get(family, 0xFB06)
    off = prologue ^ 0x4000
    stock_entry = stock[off:off+18]
    assert stock_entry[:8] == bytes.fromhex("c608") + bank.to_bytes(2, "little") + bytes.fromhex("cc000901")
    assert stock_entry[8:14] == bytes.fromhex("c0060066d486") and stock_entry[16:] == bytes.fromhex("9c08")
    assert stock[0x407C:0x4080] == v20_launch._jump(0x217C)
    redirected = tail + 8
    v20_launch._hook(cut, stock, 0x217C, redirected, v20_launch._jump(prologue))
    moved = stock_entry[:4] + bytes.fromhex("f64f3ed8") + stock_entry[6:]
    off = redirected ^ 0x4000
    cut["edits"].append(dict(off=off, expect=stock[off:off+len(moved)].hex(), data=moved.hex()))
    hook_sites["crank_capture"] = redirected + 4
    # The previous common-entry jump would destroy CP's saved stack frame.
    # Keep the native compare and branch as an exact migration anchor.
    original = native[:4].hex()
    cut["edits"].append(dict(off=start ^ 0x4000, expect=original, data=original))

    # Four native missing-position selectors increment CC15 itself. PCALL
    # saves the generated value and enters the original dispatch on exactly
    # the same state as its old JMPA. Its near return word is retired solely
    # on these four selectors. All other paths retain the entry snapshot.
    ptr = (start-4) ^ 0x4000
    table = (int.from_bytes(stock[ptr:ptr+2], "little") & 0x3FFF) ^ 0x4000
    selectors = stock[table:table + 2*129]
    decoder = stock[(0x438E - shift) ^ 0x4000:(0x4EFA - shift) ^ 0x4000]
    assert sha256(selectors + decoder).hexdigest() == CRANK_SELECTOR_HASHES[family]
    for selector, phase_entry, source in ((59, 0x4750, 0x475A), (60, 0x475E, 0x4762),
                                           (119, 0x4B9C, 0x4BA6), (120, 0x4BAA, 0x4BAE)):
        site = source - shift
        src = site ^ 0x4000
        assert stock[table+2*selector:table+2*selector+2] == (phase_entry-shift).to_bytes(2, "little")
        block = stock[(phase_entry-shift)^0x4000:src]
        assert block == bytes.fromhex("6ecb 224f1eff df01 7fb2" if selector in (59,119) else "224f1eff")
        target = start.to_bytes(2, "little")
        assert stock[src:src+4] == bytes.fromhex("ea00") + target
        cut["edits"].append(dict(off=src, expect=(b"\xea\x00" + target).hex(),
                                 data=(b"\xe2\x4f" + target).hex()))

    # A special acquisition/fault exit consumes the live CC15 and clears
    # the request on native instructions at their original times. Defer
    # the CP pop until after that clear. The old interval body is
    # unreachable after its entry became the normal crank_interval jump.
    bypass = 0x4380 - shift
    off = bypass ^ 0x4000
    assert stock[off:off+14] == bytes.fromhex("f64f78fa fc08 1a88f0f0 7ecb fb88")
    cut["edits"].append(dict(off=off+4, expect="fc08", data="cc00"))
    # Redirect RETI to the jump installed at tail+4 (4350 on MS41.3).
    disp = ((tail + 4) - (bypass + 14)) // 2
    cut["edits"].append(dict(off=off+12, expect="fb88", data=bytes((0x0D,disp & 0xFF)).hex()))
    for entry, role, site in ((80, "crank_bypass", tail+4), (84, "crank_interval", tail)):
        assert data[entry:entry + 2] == bytes.fromhex("ea00")
        stub = ((base & 0xF0000) | int.from_bytes(data[entry+2:entry+4], "little")) - base
        original = stock[site ^ 0x4000:(site ^ 0x4000) + 4]
        if role == "crank_bypass":
            assert data[stub:stub+8] == bytes.fromhex("f68e3ed8 fc08 fb88")
        else:
            # Preserve the native 16-bit period comparison, disable sequence,
            # loss bit and final timestamp store.
            shutdown = native[0x435E-0x40EE:0x4380-0x40EE]
            expected = bytes((0x9A, original[1], 0x17, 0xF0)) + bytes.fromhex("f086")
            expected += native[0x4354-0x40EE:0x435E-0x40EE] + shutdown + bytes.fromhex("f6f678fa cb00")
            assert data.count(expected) == 1
            assert data.count(bytes.fromhex("9acb0870 42f69efe 3d05 7ecb 42f69efe 2d01 7fcb")) == 1
        v20_launch._hook(cut, stock, site, base + entry, original)
        hook_sites[role] = site
    # The A1 branch takes over the native pin transaction. Check both original
    # paths, including mode words, timer/delta bank, output, and eligibility.
    timers = 0xFACA if family == "MS41.0" else 0xFC20
    pins = data[data.index(bytes.fromhex("c68800f0ecf0ecf1")):]
    for channel in range(6):
        modes = 0xA9 + channel // 4
        enable = (13 << (4 * (channel % 2)))
        mask = (15 << (4 * (channel % 2)))
        field = 0x1A if channel % 4 >= 2 else 0x0A
        disabled = bytes((field, modes, 0, mask) if field == 0x1A else (field, modes, mask, 0))
        enabled = bytes((field, modes, enable, mask) if field == 0x1A else (field, modes, mask, enable))
        # Each pin disables its old compare before arming. If the new
        # deadline is already current it retires the toggle before forcing
        # the output high, including when the hardware already closed it.
        assert pins.count(disabled) == 2 and pins.count(enabled) == 1
        arm = pins.index(enabled) + len(enabled)
        close = bytes((0x0F + 16 * channel, 0xE0))
        assert pins[arm:arm+4] == bytes.fromhex("42f252fe")  # CMP R2, T1
        assert pins[arm+4:arm+6] == bytes((0x3D, (len(disabled) + len(close))//2))
        assert pins[arm+6:arm+12] == disabled + close
        for first, stride, reg, eligible in ((0x423E, 0x20, 0xF6, 0xF0), (0x5A24, 0x22, 0xF2, 0xF3)):
            addr = first + channel * stride - shift
            bank = timers + 2 * (channel % 2)
            delta = timers + 8 + 2 * channel
            expected = disabled + bytes((0xF2, reg)) + bank.to_bytes(2, "little")
            expected += bytes((0x02, reg)) + delta.to_bytes(2, "little")
            expected += bytes((0x02, reg, 0x52, 0xFE, 0xF6, reg, 0x80+2*channel, 0xFE))
            expected += bytes((0x0E+16*channel, 0xE0, 0x8E+16*channel, eligible, 0x8E+16*channel, 0x02)) + enabled
            offset = addr ^ 0x4000
            assert stock[offset:offset + len(expected)] == expected, (family, hex(addr))
    cut["cave"]["fixed_ipw"].update(scheduler_entry=base, scheduler_hooks=hook_sites,
                                    matched_primary_entry=primary_base,
                                    grouped_mask_ram=0xFDDA, supplemental_mask_ram=0xFDDB,
                                    native_duration_prepare_r0_bytes=12, native_duration_ram=0xD824,
                                    native_duration_words=6,
                                    published_source_ram=0xD830, crank_vector_capture_ram=0xD83E)
