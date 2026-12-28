"""Build Launch V25 for V27 and the compatible SS1v2 V28 engine.

Assemble render(family) with AssembleC166.java. V24 still uses the original
V20 requester. Only inactive physical inputs take the new branch.
"""

from pathlib import Path

from . import build_v20, build_v25, build_v27, patch_ms41


def _release_offset(family):
    return build_v25.operands(family)["extra"] + 8


def render(family):
    source = Path(__file__).with_name(
        f"launch_control_v20_ms41{family[-1]}_cave_a.asm").read_text(encoding="ascii")
    for condition in ("NE", "EQ"):
        branch = f"jmpr cc_{condition},request_gate"
        if source.count(branch) != 1:
            raise ValueError(f"{family} unexpected inactive input branch")
        source = source.replace(branch, f"jmpr cc_{condition},inactive_pin")
    return source.replace("Launch V20", "Launch V25").replace("disarm: bclr", f"""inactive_pin:
        movb RL5,0x{_release_offset(family):04X}
        jmpr cc_NE,request_gate     ; only 00 releases on an inactive switch
disarm: bclr""")


def descriptors(family, stock):
    cut, previous = build_v27.descriptors(family, stock)
    launch = build_v25._next(
        previous["id"], 25,
        "Launch with switch release or hold through rollout. Fuel cut retains native "
        "staging and recovery. Launch spark correction has no duration ceiling.",
    )
    if family == "MS41.3":
        launch["requires"] = ["ignition_cut_v28"]
        launch["compatible_requires"] = {"ignition_cut_v28": [cut["id"]]}
    cals = launch["cave"]["cals"]
    address = (0x10000 + _release_offset(family)) ^ 0x4000
    if address != cals["LC_FUEL_REL"] + 1 or stock[address] != 0xFF:
        raise ValueError(f"{family} unexpected release calibration location")
    cals["LC_RELEASE"] = address
    launch["cal_defaults"]["LC_RELEASE"] = 0xFF
    body = bytes.fromhex(Path(__file__).with_name(
        f"launch_control_v25_ms41{family[-1]}_cave_a.hex").read_text(encoding="ascii"))
    slot, = (e for e in launch["edits"] if e["off"] == launch["cave"]["base"])
    size = len(slot["data"]) // 2 - 2
    if not slot["data"].endswith("2418") or not 0 < len(body) <= size:
        raise ValueError(f"{family} unexpected Launch requester layout")
    slot["data"] = body.ljust(size, b"\xff").hex() + "2519"
    library = patch_ms41.load_patches()
    library[previous["id"]] = previous
    build_v20.validate(family, stock, (cut, launch), library)
    launch.update(deprecated=True, superseded_by=launch["id"].replace("_v25", "_v26"))
    return previous, launch


if __name__ == "__main__":
    build_v20.generate(descriptors, __doc__)
