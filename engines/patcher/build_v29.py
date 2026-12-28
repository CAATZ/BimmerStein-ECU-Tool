"""Build V29 / Launch V26 from each target's last released charge and capture code.

Assemble render(family, part) for charge and progressive with AssembleC166.
The rank permutation lives in program flash after the timing helper.
"""

from hashlib import sha256
from pathlib import Path

from . import build_v20, build_v25, patch_ms41


RANKS = bytes([0, 6, 14, 1, 7, 12, 2, 8, 15, 3, 9, 13, 4, 10, 11, 5, 16])


def predecessors(family):
    suffix = "" if family == "MS41.3" else "_ms41" + family[-1]
    return ("ignition_cut_v28" if not suffix else "ignition_cut_v27" + suffix,
            "launch_control_v25" + suffix)


def layout(family):
    cut = patch_ms41.load_patches()[predecessors(family)[0]]
    main = cut["cave"]["charge_event"]
    slot, = (e for e in cut["edits"] if e["off"] == main ^ 0x4000)
    code = bytes.fromhex(slot["data"])
    coil = code[-3] << 16 | int.from_bytes(code[-2:], "little")
    if len(code) != 248 or code[-30:-26] != build_v25._jump(coil - 4):
        raise ValueError(f"{family} unexpected charge continuation")
    base = cut["cave"]["fuel_correction"]["entry"]
    return main, base + 558, main - 0x60, coil


def render(family, part):
    main, extension, ranks, coil = layout(family)
    if part == "progressive":
        return Path(__file__).with_name("ignition_cut_v29_progressive.asm").read_text(
            encoding="ascii").format(
                extension=hex(extension), ranks=hex(ranks & 0x3FFF), page=hex(ranks >> 14),
                flags="0xfd4e" if family == "MS41.0" else "0xfd5e",
                permit=hex(coil - 4), omit=hex(coil), dirty=35 if family == "MS41.0" else 63)
    if part != "charge":
        raise ValueError(part)
    # Keep the native trigger, switch inputs and both independent hard latches.
    body = Path(__file__).with_name(
        f"ignition_cut_v20_ms41{family[-1]}_charge.asm").read_text(encoding="ascii")
    body = body[:body.index("ordinary:")].replace(
        "jmpr cc_NE,restore_stock", "jmpr cc_NE,restore_stock\n        movb RH1,#17")
    compare = "        cmpb RH4," + ("0xfae6" if family == "MS41.0" else "0xfc3c")
    if body.count(compare) != 4 or f"base {hex(main)}" not in body:
        raise ValueError(f"{family} unexpected charge source")
    # RH1 holds the nearer positive distance, capped by the inactive index.
    # Select Launch only when strictly closer, then add its table offset.
    for owner in ("solo", "launch"):
        selection = f"""        movb RL4,RH4
        subb RL4,{compare.split(',')[1]}
        cmpb RL4,RH1
        jmpr cc_NC,{owner}_selected
        movb RH1,RL4
"""
        if owner == "launch":
            selection += "        addb RH1,#17\n"
        body = body.replace(compare + f"\n        jmpr cc_ULE,{owner}_above",
                            selection + f"{owner}_selected:\n" + compare +
                            f"\n        jmpr cc_ULE,{owner}_above")
    return body + f"""ordinary:
        jmps {hex(extension)}
cut:    jmps {hex(extension + 2)}
restore_stock:
        pop DPP0
        pop r4
        andb 0xFF04,RL1
        jmps {hex(coil - 4)}
"""


def _initialize(desc, prefix, curve, settings):
    # Both foreground and speed paths can publish the first D801 marker.
    # Pack D80C=A0 and D80D=0 into a single word store. Spend the saved
    # instruction on MOV D82E,ZEROS, before publishing the valid marker.
    before = "f7fa0dd8e7faa000f7fa0cd8f7fa01d8"
    after = "f68e2ed8e6f5a000f6f50cd8f7fa01d8"
    init, = (e for e in desc["edits"] if before in e["data"])
    init["data"] = init["data"].replace(before, after)
    desc["cave"]["progressive_curve"] = curve
    for i, (key, default) in enumerate((("RANGE", 0), ("MAX", 6))):
        name = f"{prefix}_PROGRESSIVE_{key}"
        desc["cave"]["cals"][name] = settings + i
        desc["cal_defaults"][name] = default


def descriptors(family, stock):
    if sha256(stock).hexdigest() != build_v20.REFERENCES[family]:
        raise ValueError(f"{family} expected the pinned reference")
    prev, prior = predecessors(family)
    cut = build_v25._next(prev, 29, "Progressive or hard spark cut with independent timing. "
                          "Fuel correction is uncapped during hard cut. Check injector duty cycle.")
    launch = build_v25._next(prior, 26, "Launch with progressive or hard ignition cut, "
                             "or native staged fuel cut. Switch release or hold through rollout.")
    launch["requires"] = [cut["id"]]
    slot, = (e for e in launch["edits"] if e["off"] == launch["cave"]["base"])
    if not slot["data"].endswith("2519"):
        raise ValueError("Unexpected Launch marker")
    slot["data"] = slot["data"][:-4] + "261a"
    _initialize(cut, "CUT", 0x11A50, 0x11A71)
    _initialize(launch, "LC", 0x11A61, 0x11A73)
    main, extension, ranks, _ = layout(family)
    for part, pc, size in (("charge", main, 256), ("progressive", extension, 146),
                           ("ranks", ranks, 17)):
        name = f"ignition_cut_v29_ms41{family[-1]}_{part}"
        body = RANKS if part == "ranks" else bytes.fromhex(
            Path(__file__).with_name(name + ".hex").read_text(encoding="ascii"))
        if not 0 < len(body) <= size:
            raise ValueError(f"{name} exceeds slot")
        if part == "charge":
            edit, = (e for e in cut["edits"] if e["off"] == main ^ 0x4000)
        else:
            edit = {"off": pc ^ 0x4000}
            cut["edits"].append(edit)
        edit.update(name=name, expect="ff" * len(body), data=body.hex())
    library = patch_ms41.load_patches()
    start, end = 0x11A50, 0x11A75
    if stock[start:end] != b"\xff" * (end - start):
        raise ValueError(f"{family} unexpected calibration contents")
    for patch in library.values():
        if (patch.get("deprecated") or patch["id"] in (cut["id"], launch["id"])
                or {cut["id"], launch["id"]}.intersection(patch.get("supersedes", ()))
                or not patch_ms41.supports_target(patch, family)):
            continue
        if (any(lo < end and hi > start for lo, hi in patch_ms41._ranges(patch))
                or any(start - 1 <= a < end for a in (patch.get("cave") or {}).get("cals", {}).values())):
            raise ValueError(f"Progressive calibration overlaps {patch['id']}")
    build_v20.validate(family, stock, (cut, launch), library)
    suffix = cut["id"][len(cut["family_id"]):]
    cut.update(deprecated=True, superseded_by="ignition_cut_v30" + suffix)
    launch.update(deprecated=True, superseded_by="launch_control_v27" + suffix)
    return cut, launch


if __name__ == "__main__":
    build_v20.generate(descriptors, __doc__)
