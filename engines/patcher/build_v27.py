"""Build Ignition Cut V27 and Launch V24 from the pinned V26/V23 pair.

Assemble render(family) with AssembleC166.java. Only the shared fuel
routine and the Launch revision word change in the executable.
"""

import hashlib
from pathlib import Path

from . import build_v20, build_v25, patch_ms41
from .build_v25 import LAYOUTS as LAYOUTS, operands


def render(family):
    source = Path(__file__).with_name("ignition_cut_v27_fuel.asm").read_text(encoding="ascii")
    return source.format(**{k: hex(v) for k, v in operands(family).items() if isinstance(v, int)})


def descriptors(family, stock):
    if hashlib.sha256(stock).hexdigest() != build_v20.REFERENCES[family]:
        raise ValueError(f"{family} full reference image does not match its pinned SHA-256")
    suffix = "" if family == "MS41.3" else "_ms41" + family[-1]
    prev, prior = "ignition_cut_v26" + suffix, "launch_control_v23" + suffix
    cut = build_v25._next(
        prev, 27,
        "Independent spark limiter with RPM hysteresis and relative or absolute timing. "
        "Spark-cut fuel correction has no cycle or pulse-width ceiling. Check injector duty cycle.",
    )
    launch = build_v25._next(
        prior, 24,
        "Launch with independent fuel thresholds and hysteresis or shared spark cut. "
        "Active Launch fuel cut keeps native fueling. Launch spark correction has no duration ceiling.",
    )
    launch["requires"] = [cut["id"]]
    marker, = (e for e in launch["edits"] if len(e["data"]) in (612, 620)
               and e["data"].endswith("2317"))
    marker["data"] = marker["data"][:-4] + "2418"
    launch.update(deprecated=True, superseded_by="launch_control_v25" + suffix)
    layout = operands(family)
    body = bytes.fromhex(Path(__file__).with_name(
        f"ignition_cut_v27_ms41{family[-1]}_fuel.hex").read_text(encoding="ascii"))
    fuel, = (e for e in cut["edits"] if e["off"] == layout["base"] ^ 0x4000)
    if len(fuel["data"]) != 690 * 2 or not 0 < len(body) <= layout["timing"] - layout["base"]:
        raise ValueError(f"{family} unexpected fuel routine size")
    fuel.update(expect="ff" * len(body), data=body.hex())
    if family == "MS41.3":
        cut.update(deprecated=True, superseded_by="ignition_cut_v28")
    else:
        cut.update(deprecated=True, superseded_by="ignition_cut_v29" + suffix)
    build_v20.validate(family, stock, (cut, launch), patch_ms41.load_patches())
    return cut, launch


if __name__ == "__main__":
    build_v20.generate(descriptors, __doc__)
