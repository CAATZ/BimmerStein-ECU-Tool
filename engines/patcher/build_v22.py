"""Build the lean Ignition Cut V22 from the archived fuel-release and coil implementation."""
import hashlib
import json
from pathlib import Path

from . import build_v20, patch_ms41


def descriptors(family, stock):
    if hashlib.sha256(stock).hexdigest() != build_v20.REFERENCES[family]:
        raise ValueError(f"{family} full reference image does not match its pinned SHA-256")
    catalog = Path(patch_ms41.PATCH_DIR)
    suffix = "" if family == "MS41.3" else "_ms41" + family[-1]
    previous = "ignition_cut_v21" + suffix
    cut = json.loads((catalog / f"ignition_cut_v21_r3{suffix}.json").read_text(encoding="utf-8"))
    latest = json.loads((catalog / f"{previous}.json").read_text(encoding="utf-8"))
    cut.update(id="ignition_cut_v22" + suffix, version="V22", family_id="ignition_cut_v22",
               status="EXPERIMENTAL - EMULATOR TESTED. VEHICLE VALIDATION PENDING",
               description=f"{family} Ignition Cut V22 uses an isolated timing register bank, "
                           "per-injector fixed pulse width and per-cylinder coil diagnostics.",
               verification="Focused emulator checks cover nested crank capture, 12 ms fuel delivery, "
                            "pulse closure and release, and omitted versus genuine coil observations.")
    if family == "MS41.3":
        cut["verification"] += (" At 4,000 and 6,816 RPM grouped injection processed normal crank edges. "
                                "Two edges forced 22 microseconds apart merged in that test.")
    cut["superseded_by"] = "ignition_cut_v23" + suffix
    for field in ("supersedes", "conflicts", "allow_direct_upgrade"):
        cut[field] = [*latest[field], previous]

    # The release helper returns carry to skip the start. A restored ordinary
    # width of zero must leave the pin and any existing deadline alone.
    scheduler = cut["cave"]["fixed_ipw"]["scheduler_entry"] ^ 0x4000
    edit = next(e for e in cut["edits"] if e["off"] == scheduler)
    body = bytes.fromhex(edit["data"])
    old = bytes.fromhex("d42124d8 1e88 db00")  # MOV R2,[R1+#D824]; BCLR C; RETS
    new = bytes.fromhex("d42124d8 4821 db00")  # CMP R2,#1 sets carry only for zero.
    if body.count(old) != 1:
        raise ValueError(f"{family} archived injector release does not match the expected instructions")
    edit["data"] = body.replace(old, new).hex()

    library = patch_ms41.load_patches()
    launch = library["launch_control_v20" + suffix]
    build_v20.validate(family, stock, (cut, launch),
                       {pid: p for pid, p in library.items() if pid != previous})
    return (cut,)


if __name__ == "__main__":
    build_v20.generate(descriptors, __doc__)
