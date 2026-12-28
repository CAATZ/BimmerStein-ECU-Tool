"""Build Ignition Cut V25 / Launch V22 against the pinned full images.

For each part (fuel, timing), assemble render(family, part) with the project's
AssembleC166.java. Keep the resulting hex alongside the shared templates.
"""

import hashlib
import json
from pathlib import Path

from . import build_v20, patch_ms41
from .verify_fixed_ipw import LAYOUTS


def operands(family):
    p = LAYOUTS[family]
    idx = int(family[-1])
    extra = p["launch"] + (23 if idx == 1 else 7)
    gate = (0x32EC0, 0x3F7C0, 0x3E700, 0x3E700)[idx]
    return dict(
        p,
        compare=gate + 24,
        release=gate + (42 if idx == 0 else 44),
        a=p["banks"][0],
        b=p["banks"][1],
        ta=p["timers"][0],
        tb=p["timers"][1],
        supp1=p["timers"][1] + 2,
        supp2=p["timers"][1] + 4,
        launch_hi=p["launch"] + 1,
        cut_hi=p["cut"] + 1,
        scale=(0x2BF22, 0x36252, 0x346DC, 0x346DC)[idx],
        minimum=(0xDE, 0x16C, 0x156, 0x156)[idx],
        resume=p["hook"] + 12,
        extra=extra,
        timing=p["base"] + 0x2C0,
        cut_rel=extra + 1,
        cut_transition=extra + 2,
        cut_abs=p["cut"] + 3,
        cut_limit=p["cut"] - 2,
        cut_range=p["cut"] + 2,
        lc_rel=extra + 4,
        lc_transition=extra + 5,
        lc_abs=p["launch"] + 6,
        lc_limit=p["launch"] - 6,
        lc_range=p["launch"] + 5,
        fuel_rel=extra + 7,
        fuel_abs=p["launch"] + 4,
        **{"d" + str(n): p["delta"] + 2 * n for n in range(6)},
    )


def render(family, part):
    template = Path(__file__).with_name("ignition_cut_v25_" + part + ".asm").read_text()
    return template.format(**{k: hex(v) for k, v in operands(family).items() if isinstance(v, int)})


def _next(pid, current, description):
    path = Path(patch_ms41.PATCH_DIR) / (pid + ".json")
    desc = json.loads(path.read_text(encoding="utf-8"))
    for key in ("deprecated", "superseded_by", "compatible_requires"):
        desc.pop(key, None)
    family = pid.split("_v")[0] + "_v" + str(current)
    desc.update(
        id=family + pid[pid.index("_ms") :] if "_ms" in pid else family,
        family_id=family,
        version=f"V{current}",
        revert_superseded=True,
        user_description=description,
        description=description,
        verification="Focused offline checks only. Bench and vehicle validation are pending.",
    )
    for key in ("supersedes", "conflicts", "allow_direct_upgrade"):
        if key in desc:
            desc[key].append(pid)
    return desc


def _jump(address):
    return bytes((0xFA, address >> 16, address & 255, (address >> 8) & 255))


def descriptors(family, stock):
    if hashlib.sha256(stock).hexdigest() != build_v20.REFERENCES[family]:
        raise ValueError(f"{family} full reference image does not match its pinned SHA-256")
    suffix = "" if family == "MS41.3" else "_ms41" + family[-1]
    prev = "ignition_cut_v24" + suffix
    prior = "launch_control_v21_ms411" if family == "MS41.1" else "launch_control_v20" + suffix
    cut = _next(
        prev,
        25,
        "Independent spark limiter with RPM hysteresis, native fuel correction "
        "and optional immediate or progressive relative retard or absolute timing cap.",
    )
    launch = _next(
        prior,
        22,
        "Launch with independent fuel thresholds and hysteresis or shared spark cut. "
        "Spark mode has its own fuel correction and timing transition.",
    )
    launch["allow_direct_upgrade"] = [prior]
    launch["requires"] = [cut["id"]]
    # An immutable version marker in unused padding after the Launch code.
    marker = next(e for e in launch["edits"] if len(e["data"]) in (612, 620))
    assert marker["data"].endswith("ffffffff")
    marker["data"] = marker["data"][:-4] + "2216"

    p = operands(family)
    extra = (0x10000 + p["extra"]) ^ 0x4000
    assert stock[extra : extra + 8] == bytes([255]) * 8
    for desc, prefix, fields in (
        (cut, "CUT", ["CUT_MODE", "CUT_REL", "CUT_TRANSITION"]),
        (launch, "LC", ["LC_MODE", "LC_REL", "LC_TRANSITION", "LC_FUEL_MODE", "LC_FUEL_REL"]),
    ):
        cals = desc["cave"]["cals"]
        cals[prefix + "_FUEL_PCT"] = cals.pop(prefix + "_IPW")
        for name in fields:
            cals[name] = extra
            extra += 1
            desc["cal_defaults"][name] = (
                255 if name.endswith("_MODE") else (20 if name.endswith("_REL") else 1)
            )
        desc["cal_defaults"][prefix + "_FUEL_PCT"] = 4096

    cave = cut["cave"]
    old = cave.pop("fixed_ipw")
    edits = {e["off"]: e for e in cut["edits"]}
    start = old["scheduler_entry"] ^ 0x4000
    assert len(edits[start]["data"]) == 2 * 1218
    removed = {s["off"] for s in cave["splices"] if start <= s["base"] < start + 1218}
    assert len(removed) == 19
    cave["splices"] = [s for s in cave["splices"] if s["off"] not in removed]
    cut["edits"] = [e for e in cut["edits"] if e["off"] not in removed | {start, p["base"] ^ 0x4000}]
    hook = edits[p["hook"] ^ 0x4000]
    assert bytes.fromhex(hook["expect"]) == stock[hook["off"] : hook["off"] + 12]
    hook["data"] = hook["data"][:8] + _jump(p["base"]).hex() + "cc00cc00"
    cave["fuel_correction"] = dict(
        entry=p["base"],
        hook=p["hook"],
        continuation=p["resume"],
        state_ram=0xD80C,
        foreground_save_r0_bytes=16,
        delta_r0_bytes=12,
    )
    for part, address in (("fuel", p["base"]), ("timing", p["timing"])):
        body = bytes.fromhex(
            Path(__file__).with_name(f"ignition_cut_v25_ms41{family[-1]}_{part}.hex").read_text()
        )
        off = address ^ 0x4000
        assert address + len(body) <= p["base"] + 976
        cut["edits"].append(dict(off=off, expect="ff" * len(body), data=body.hex()))

    # Reuse the entire V24 switch/limit, qualification and CHECK paths.
    # Return mode (00 cap, 01 relative, FF off) in place of legacy angle.
    state = edits[cave["retard_entries"]["state_body"]]
    for angle, mode in ((p["cut_abs"], 0), (p["lc_abs"], 3), (p["fuel_abs"], 6)):
        old_load = "f3f6" + angle.to_bytes(2, "little").hex() + "47f63f00"
        assert state["data"].count(old_load) == 1
        state["data"] = state["data"].replace(
            old_load, "f3f6" + (p["extra"] + mode).to_bytes(2, "little").hex() + "47f60100"
        )
    gate = edits[cave["retard_entries"]["timing"]]
    assert gate["data"][32:36] == "8af4" and gate["data"][48:52] == "4024"
    gate["data"] = gate["data"][:32] + _jump(p["timing"]).hex() + "cc00cc00" + gate["data"][48:]
    library = patch_ms41.load_patches()
    for key in (prev, prior):
        library[key]["deprecated"] = True
    for desc, successor in ((cut, "ignition_cut_v26"), (launch, "launch_control_v23")):
        desc.update(deprecated=True, superseded_by=successor + suffix)
    build_v20.validate(family, stock, (cut, launch), library)
    return cut, launch


if __name__ == "__main__":
    build_v20.generate(descriptors, __doc__)
