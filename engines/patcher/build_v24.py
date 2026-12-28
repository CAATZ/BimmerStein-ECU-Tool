"""Build Ignition Cut V24 from V23 with the foreground fuel saves on R0."""
import hashlib
import json
from pathlib import Path

from . import build_v20, patch_ms41


def descriptors(family, stock):
    if hashlib.sha256(stock).hexdigest() != build_v20.REFERENCES[family]:
        raise ValueError(f"{family} full reference image does not match its pinned SHA-256")
    suffix = "" if family == "MS41.3" else "_ms41" + family[-1]
    previous = "ignition_cut_v23" + suffix
    cut = json.loads((Path(patch_ms41.PATCH_DIR) / f"{previous}.json").read_text(encoding="utf-8"))
    del cut["deprecated"], cut["superseded_by"]
    cut.update(id="ignition_cut_v24" + suffix, version="V24", family_id="ignition_cut_v24",
               description=f"{family} Ignition Cut V24 frees 16 bytes on the interrupt stack during fuel calculation.",
               verification="Focused emulator checks cover foreground register restoration and fixed injection. "
                            "The nested interrupt replay used MS41.3. Vehicle validation is pending.")
    if family == "MS41.1":
        cut["user_description"] = (
            "Independent ignition-cut limiter with RPM hysteresis, optional fixed injector pulse width "
            "and optional fixed ignition timing below the cut limit. If Launch Control V20 is installed, "
            "this upgrade reinstalls it as V21 and keeps its settings.")
    for field in ("supersedes", "conflicts", "allow_direct_upgrade"):
        cut[field].append(previous)

    # Same eight registers and instruction lengths as the later V21 fuel routine.
    # The six temporary duration words stack below these saves on both commit paths.
    fuel = cut["cave"]["fixed_ipw"]
    edit = next(e for e in cut["edits"] if e["off"] == (fuel["entry"] ^ 0x4000))
    body = bytes.fromhex(edit["data"])
    for old, new in (
        ("ecf6 ecf7 ecf8 ecf9 ecfa ecfb ecfe ecff", "8860 8870 8880 8890 88a0 88b0 88e0 88f0"),
        ("fcff fcfe fcfb fcfa fcf9 fcf8 fcf7 fcf6", "98f0 98e0 98b0 98a0 9890 9880 9870 9860"),
    ):
        if body.count(bytes.fromhex(old)) != 1:
            raise ValueError(f"{family} unexpected V23 fuel register saves")
        body = body.replace(bytes.fromhex(old), bytes.fromhex(new))
    edit["data"] = body.hex()
    fuel["foreground_save_r0_bytes"] = 16

    cut.update(deprecated=True, superseded_by="ignition_cut_v25" + suffix)
    library = patch_ms41.load_patches()
    launch = library["launch_control_v21_ms411" if family == "MS41.1" else "launch_control_v20" + suffix]
    build_v20.validate(family, stock, (cut, launch), library)
    return (cut,)


if __name__ == "__main__":
    build_v20.generate(descriptors, __doc__)
