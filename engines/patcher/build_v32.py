"""Build Ignition Cut V32 and Launch V29 with timing and arming checks.

Assemble render(family, "state") and render(family, "cave_a") with
AssembleC166.java. All native entry points and calibration bytes stay put.
"""

from hashlib import sha256
from pathlib import Path

from . import build_launch_v25, build_v20, build_v25, patch_ms41


def _replace(source, before, after):
    if source.count(before) != 1:
        raise ValueError(f"Unexpected limiter source around {before!r}")
    return source.replace(before, after)


def _state(family):
    # V25 replaced the V16 angle reads with mode reads in this same body.
    # Validate each selected target before the owner can claim the episode.
    # Both UPDATE and CHECK pass here. RL4 is reloaded on every outgoing path.
    source = Path(__file__).with_name(
        f"ignition_cut_v16_ms41{family[-1]}_state.asm").read_text(encoding="ascii")
    source = f"; V32 {family} timing qualification.\n" + source[source.index("; D803"):]
    source = _replace(source, "absolute angle byte 0..63", "validated mode byte 0..1")
    # Use short local branches in the second half to stay within the 662-byte
    # body. In particular, SS1v2 AlphaN begins two bytes beyond that slot.
    head, tail = source.split("\nfuel:\n")
    source = head + "\nfuel:\n" + tail.replace("jmpa ", "jmpr ")
    p = build_v25.operands(family)
    for key, mode, reject in (("lc", 3, "standalone"), ("fuel", 6, "standalone"), ("cut", 0, "done")):
        angle = p[key + "_abs"]
        jump = "jmpa" if key == "lc" else "jmpr"
        old = f"""        movb RL3,0x{angle:04X}
        cmpb RL3,#63
        {jump} cc_UGT,{reject}"""
        source = _replace(source, old, f"""        movb RL3,0x{p['extra'] + mode:04X}
        cmpb RL3,#1
        jmpr cc_UGT,{reject}        ; off or unsupported mode
        jmpr cc_EQ,{key}_relative
        movb RL4,0x{angle:04X}
        jmpr cc_N,{reject}          ; cap must fit in seven bits
        jmpr cc_UC,{key}_valid
{key}_relative:
        movb RL4,0x{p[key + '_rel']:04X}
        jmpr cc_EQ,{reject}
        cmpb RL4,#64
        jmpr cc_UGT,{reject}
{key}_valid:""")
    return source


def _requester(family):
    source = build_launch_v25.render(family).replace("Launch V25", "Launch V29")
    # Preserve the V26 progressive initialization emitted by build_v29._initialize.
    source = _replace(source, """        movb 0xD80D,RL5            ; no inherited RPM stage at initialization
        movb RL5,#0xA0
        movb 0xD80C,RL5""", """        mov 0xD82E,0xFF1C
        mov r5,#0x00A0
        mov 0xD80C,r5""")
    # Reject invalid cut types even if a previous speed visit held the latch.
    return _replace(source, "        jmpr cc_NE,speed_gate", """        cmpb RL4,#1
        jmpr cc_UGT,disarm
        jmpr cc_EQ,speed_gate""")


def render(family, part):
    if part == "state":
        return _state(family)
    if part == "cave_a":
        return _requester(family)
    raise ValueError(part)


def _install(desc, offset, name, old_marker="", marker=""):
    slot, = (e for e in desc["edits"] if e["off"] == offset)
    body = bytes.fromhex(Path(__file__).with_name(name + ".hex").read_text(encoding="ascii"))
    size = (len(slot["data"]) - len(old_marker)) // 2
    if not 0 < len(body) <= size or not slot["data"].endswith(old_marker):
        raise ValueError(f"Unexpected {name} layout")
    slot.update(name=name, data=body.ljust(size, b"\xff").hex() + marker)


def descriptors(family, stock):
    if sha256(stock).hexdigest() != build_v20.REFERENCES[family]:
        raise ValueError(f"{family} expected the pinned reference")
    suffix = "" if family == "MS41.3" else "_ms41" + family[-1]
    library = patch_ms41.load_patches()
    prev, prior = "ignition_cut_v31" + suffix, "launch_control_v28" + suffix
    cut = build_v25._next(prev, 32, library[prev]["description"])
    launch = build_v25._next(prior, 29, library[prior]["description"])
    launch["requires"] = [cut["id"]]
    _install(cut, cut["cave"]["retard_entries"]["state_body"],
             f"ignition_cut_v32_ms41{family[-1]}_state")
    _install(launch, launch["cave"]["base"], f"launch_control_v29_ms41{family[-1]}_cave_a",
             "281c", "291d")
    if family == "MS41.1":
        # 1437806 native knock qualification reads F68A at CPU 2A8F4.
        cut["cave"]["knock_layout"]["coolant"] = 0xF68A
    if suffix:
        # build_v22 inherited these three coil bodies from the r3 archive,
        # whose bytes differ from the later unqualified V21 HEX files.
        archived = "ignition_cut_v21_r3" + suffix
        coil, = (e for e in cut["edits"] if e.get("name", "").endswith("_coil"))
        if coil not in library[archived]["edits"]:
            raise ValueError(f"{family} unexpected archived coil implementation")
        coil["name"] = archived + "_coil"
    for pid in (prev, prior):
        library[pid]["deprecated"] = True
    build_v20.validate(family, stock, (cut, launch), library)
    cut.update(deprecated=True, superseded_by="ignition_cut_v33" + suffix)
    launch.update(deprecated=True, superseded_by="launch_control_v30" + suffix)
    return cut, launch


if __name__ == "__main__":
    build_v20.generate(descriptors, __doc__)
