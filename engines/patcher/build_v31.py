"""Build V31 / Launch V28 with runtime progressive-calibration bounds."""

from hashlib import sha256
from pathlib import Path

from . import build_v20, build_v25, build_v29, build_v30, patch_ms41


def layout(family):
    main, extension, ranks, coil = build_v29.layout(family)
    return main - 0x4E, extension + 0x28, extension + 0x54


def render(family, part="progressive"):
    guard, rotate, permit = layout(family)
    if part == "progressive":
        source = build_v30.render(family)
        old = "        cmpb RH1,#16\n        jmpr cc_UGT,permit"
        if source.count(old) != 1:
            raise ValueError("Unexpected V30 progressive upper bound")
        return source.replace("; V30.", "; V31.", 1).replace(old, f"        jmps {hex(guard)}")
    if part == "progressive_guard":
        return Path(__file__).with_name("ignition_cut_v31_progressive_guard.asm").read_text(
            encoding="ascii").format(guard=hex(guard), rotate=hex(rotate), permit=hex(permit))
    raise ValueError(part)


def descriptors(family, stock):
    if sha256(stock).hexdigest() != build_v20.REFERENCES[family]:
        raise ValueError(f"{family} expected the pinned reference")
    suffix = "" if family == "MS41.3" else "_ms41" + family[-1]
    library = patch_ms41.load_patches()
    old_cut, old_launch = "ignition_cut_v30" + suffix, "launch_control_v27" + suffix
    cut = build_v25._next(old_cut, 31, library[old_cut]["description"])
    launch = build_v25._next(old_launch, 28, library[old_launch]["description"])
    launch["requires"] = [cut["id"]]
    marker, = (e for e in launch["edits"] if e["off"] == launch["cave"]["base"])
    if not marker["data"].endswith("271b"):
        raise ValueError("Unexpected Launch marker")
    marker["data"] = marker["data"][:-4] + "281c"
    slot, = (e for e in cut["edits"] if e.get("name", "").endswith("_progressive"))
    for part, maximum in (("progressive", 144), ("progressive_guard", 78)):
        name = f"ignition_cut_v31_ms41{family[-1]}_{part}"
        body = bytes.fromhex(Path(__file__).with_name(name + ".hex").read_text(encoding="ascii"))
        if not 0 < len(body) <= maximum:
            raise ValueError(f"{name} exceeds slot")
        if part == "progressive":
            if len(body) != 144 or body[0x28:0x2C] != bytes.fromhex("c2f42ed8"):
                raise ValueError("Unexpected progressive rotation entry")
            if body[0x54:0x5C] != bytes.fromhex("e7f8df0065f802d8"):
                raise ValueError("Unexpected progressive permit entry")
            edit = slot
        else:
            guard = layout(family)[0]
            cut["cave"]["progressive_guard"] = guard
            edit = {"off": guard ^ 0x4000}
            cut["edits"].append(edit)
        edit.update(name=name, expect="ff" * len(body), data=body.hex())
    for pid in (old_cut, old_launch):
        library[pid]["deprecated"] = True
    build_v20.validate(family, stock, (cut, launch), library)
    cut.update(deprecated=True, superseded_by="ignition_cut_v32" + suffix)
    launch.update(deprecated=True, superseded_by="launch_control_v29" + suffix)
    return cut, launch


if __name__ == "__main__":
    build_v20.generate(descriptors, __doc__)
