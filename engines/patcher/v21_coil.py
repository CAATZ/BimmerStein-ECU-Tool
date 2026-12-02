"""Bind V21 coil omission evidence to the sampled native CC7 record."""
from pathlib import Path

from . import v20_launch


# Coil helper, old monitor gate, CC7 after T2 reset, all-six gate, individual
# gate, burn/status record base, voltage input, two burn word loads.
LAYOUT = {
    "MS41.0": (0x33080, 0x2CC98, 0x3280A, 0x2CCC8, 0x2CD58,
               0xFB2C, 0xF0F0, 0x2CD8C, 0x2CDBE),
    "MS41.1": (0x06400, 0x36FB6, 0x3F578, 0x36FE6, 0x37088,
               0xFC82, 0xF68A, 0x370BC, 0x370F6),
    "MS41.2": (0x3E840, 0x3553E, 0x3DA3C, 0x3556E, 0x35610,
               0xFC82, 0xF694, 0x35644, 0x3567E),
    "MS41.3": (0x3E840, 0x3553E, 0x3DA3C, 0x3556E, 0x35610,
               0xFC82, 0xF694, 0x35644, 0x3567E),
}


def apply(cut, family, stock):
    base, old, cc7, aggregate, individual, record, voltage, first, second = LAYOUT[family]
    directory = Path(__file__).parent
    stem = f"ignition_cut_v21_ms41{family[-1]}_"
    charge = cut["cave"]["charge_event"]
    # Retains V20's actual spark decision and native permitted coil edge.
    assert v20_launch._edit(cut, charge)["name"].endswith("_charge")
    # Both CC6 callers overwrite R1 after using RL1 as the port mask.
    # The second one writes a literal to RL1 before replacing the word.
    primary, alternate = sorted(s["off"] for s in cut["cave"]["splices"]
                                if s["op"] == "calls" and s["base"] == (charge ^ 0x4000))
    assert stock[primary:primary+10] == bytes.fromhex("65f204ff 5c10 d41068fa")
    assert stock[alternate:alternate+14] == bytes.fromhex("65f204ff e7f23c00 e42062fa f2f1")
    # CC7's native pointer rotates through the six records. Bind the faster
    # per-phase attribution table to the exact native lookup operands and data.
    assert stock[primary-12:primary-10] == bytes.fromhex("f420")
    mask_operand = int.from_bytes(stock[primary-10:primary-8], "little")
    record_lookup = (cc7 - 28) ^ 0x4000
    assert stock[record_lookup:record_lookup+2] == bytes.fromhex("d420")
    record_operand = int.from_bytes(stock[record_lookup+2:record_lookup+4], "little")
    def native_table(operand, size):
        assert operand >> 14 == 2
        offset = (operand & 0x3FFF) ^ 0x4000
        original = stock[offset:offset+size]
        cut["edits"].append(dict(off=offset, expect=original.hex(), data=original.hex()))
        return original
    masks = native_table(mask_operand, 6)
    records = native_table(record_operand, 12)
    attribution = bytearray()
    for phase, active_low in enumerate(masks):
        address = int.from_bytes(records[2*phase:2*phase+2], "little")
        index = (phase-1) % 6
        assert address == record + 4*index
        attribution.extend((1 << index, ~active_low & 0x7D))
        attribution.extend((record + 2 + 4*phase).to_bytes(2, "little"))
    offset = 0x2380 ^ 0x4000
    empty = bytes([0xFF])*len(attribution)
    assert stock[offset:offset+len(empty)] == empty
    cut["edits"].append(dict(name=stem+"coil_phase_table", off=offset,
                             expect=empty.hex(), data=attribution.hex()))
    for role, cpu in (("charge", charge), ("coil", base)):
        data = bytes.fromhex((directory / (stem + role + ".hex")).read_text())
        offset = cpu ^ 0x4000
        preimage = b"\xff" * len(data)
        assert stock[offset:offset + len(data)] == preimage
        edit = dict(name=stem + role, off=offset, expect=preimage.hex(), data=data.hex())
        if role == "charge":
            v20_launch._edit(cut, charge).update(edit)
        else:
            cut["edits"].append(edit)

    # Retire the shared latest-charge guard. Stock fuel-stage, sensor and
    # electrical qualification and their own native debounce run first.
    old_edit = v20_launch._edit(cut, old)
    original = bytes.fromhex("f3f8defa" if family == "MS41.0" else "f3fa34fc")
    assert bytes.fromhex(old_edit["expect"]) == original
    old_edit["data"] = old_edit["expect"]
    splice = next(s for s in cut["cave"]["splices"] if s["off"] == old_edit["off"])
    cut["cave"]["splices"].remove(splice)
    # The direct CC7 entry follows the three legacy entry slots. Its local
    # exit must reproduce the native CP, interrupt-level and RETI sequence.
    native_exit = bytes.fromhex("fc08 1a88f0f0 fb88")
    cc7_off = cc7 ^ 0x4000
    coil = bytes.fromhex((directory / (stem + "coil.hex")).read_text())
    assert coil[:4] == bytes.fromhex("ea00") + ((base + 12) & 0xFFFF).to_bytes(2, "little")
    assert stock[cc7_off + 4:cc7_off + 12] == native_exit and coil.count(native_exit) == 1
    for site, entry, expected in (
        (cc7, 12, bytes.fromhex("ce011f01")),
        (aggregate, 4, bytes.fromhex("f3f649fb" if family == "MS41.0" else "f3f49ffc")),
        (individual, 8, bytes.fromhex("f3f8") + voltage.to_bytes(2, "little")),
    ):
        v20_launch._hook(cut, stock, site, base + entry, expected)

    # Both threshold comparisons and the status test read the same atomic
    # sample, even if CC7 replaces the live record during interpolation.
    for site, before, after in (
        (individual + 0x1A, b"\xf4\x64" + (record + 3).to_bytes(2, "little"), "f3f63cd8"),
        (first, b"\xd4\x54" + record.to_bytes(2, "little"), "f2f53ad8"),
        (second, b"\xd4\x25" + record.to_bytes(2, "little"), "f2f23ad8"),
    ):
        offset = site ^ 0x4000
        assert stock[offset:offset + 4] == before
        cut["edits"].append(dict(off=offset, expect=before.hex(), data=after))
    cut["cave"]["coil_observation"] = dict(
        entry=base, capture_hook=cc7, attribution_table=0x2380,
        aggregate_hook=aggregate, individual_hook=individual,
        omitted_charge_mask=0xD834, previous_fire_omission=0xD835,
        expected_record=0xD836, omitted_capture_mask=0xD838,
        sampled_duration=0xD83A, sampled_status=0xD83C,
    )
