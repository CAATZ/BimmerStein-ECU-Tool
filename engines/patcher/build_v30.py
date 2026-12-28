"""Build V30 / Launch V27. Inactive charge events bypass the calibration lookup."""

from hashlib import sha256
from pathlib import Path

from . import build_v20, build_v25, build_v29, patch_ms41


def render(family, part="progressive"):
    if part != "progressive":
        raise ValueError(part)
    _, extension, ranks, coil = build_v29.layout(family)
    return Path(__file__).with_name("ignition_cut_v30_progressive.asm").read_text(
        encoding="ascii").format(
            extension=hex(extension), ranks=hex(ranks & 0x3FFF), page=hex(ranks >> 14),
            flags="0xfd4e" if family == "MS41.0" else "0xfd5e",
            permit=hex(coil - 4), omit=hex(coil), dirty=35 if family == "MS41.0" else 63)


def descriptors(family, stock):
    if sha256(stock).hexdigest() != build_v20.REFERENCES[family]:
        raise ValueError(f"{family} expected the pinned reference")
    suffix = "" if family == "MS41.3" else "_ms41" + family[-1]
    library = patch_ms41.load_patches()
    old_cut, old_launch = "ignition_cut_v29" + suffix, "launch_control_v26" + suffix
    cut = build_v25._next(old_cut, 30, library[old_cut]["description"])
    launch = build_v25._next(old_launch, 27, library[old_launch]["description"])
    launch["requires"] = [cut["id"]]
    marker, = (e for e in launch["edits"] if e["off"] == launch["cave"]["base"])
    if not marker["data"].endswith("261a"):
        raise ValueError("Unexpected Launch marker")
    marker["data"] = marker["data"][:-4] + "271b"
    slot, = (e for e in cut["edits"] if e.get("name", "").endswith("_progressive"))
    name = f"ignition_cut_v30_ms41{family[-1]}_progressive"
    body = bytes.fromhex(Path(__file__).with_name(name + ".hex").read_text(encoding="ascii"))
    if not 0 < len(body) <= 146:
        raise ValueError(f"{name} exceeds slot")
    slot.update(name=name, expect="ff" * len(body), data=body.hex())
    for pid in (old_cut, old_launch):
        library[pid]["deprecated"] = True
    build_v20.validate(family, stock, (cut, launch), library)
    cut.update(deprecated=True, superseded_by="ignition_cut_v31" + suffix)
    launch.update(deprecated=True, superseded_by="launch_control_v28" + suffix)
    return cut, launch


if __name__ == "__main__":
    build_v20.generate(descriptors, __doc__)
