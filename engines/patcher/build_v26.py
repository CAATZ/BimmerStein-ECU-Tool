"""Build Ignition Cut V26 and Launch V23 from the pinned V25/V22 layout.

Assemble render(family) with AssembleC166.java. The timing payload and
all native splice sites remain byte-identical to the preceding pair.
"""

import hashlib
from pathlib import Path

from . import build_v20, build_v25, patch_ms41
from .build_v25 import LAYOUTS, operands


def render(family):
    source = Path(__file__).with_name("ignition_cut_v26_fuel.asm").read_text(encoding="ascii")
    args = {k: hex(v) for k, v in operands(family).items() if isinstance(v, int)}
    if family == "MS41.1":
        # Native phase map 1437806. (P >> 1) + (P >> 3) - (P >> 6).
        return source.format(**args, period_shift=1, finish_window="shr r4,#3\n        sub r5,r4")
    # P - 1 - (P >> 2) - (P >> 4).
    return source.format(**args, period_shift=2, finish_window="cpl r5\n        add r5,r3")


def descriptors(family, stock):
    if hashlib.sha256(stock).hexdigest() != build_v20.REFERENCES[family]:
        raise ValueError(f"{family} full reference image does not match its pinned SHA-256")
    suffix = "" if family == "MS41.3" else "_ms41" + family[-1]
    prev, prior = "ignition_cut_v25" + suffix, "launch_control_v22" + suffix
    duty = "81.25%" if family == "MS41.1" else "91.67%"
    cut = build_v25._next(
        prev, 26,
        "Independent spark limiter with RPM hysteresis and relative or absolute timing. "
        f"Extra fuel is limited to about {duty} of the cycle and 21.33 ms total pulse width.",
    )
    launch = build_v25._next(
        prior, 23,
        "Launch with independent fuel thresholds and hysteresis or shared spark cut. "
        "Active Launch fuel cut keeps native fueling. Launch spark cut has its own correction.",
    )
    launch["requires"] = [cut["id"]]
    marker, = (e for e in launch["edits"] if len(e["data"]) in (612, 620)
               and e["data"].endswith("2216"))
    marker["data"] = marker["data"][:-4] + "2317"
    layout = operands(family)
    body = bytes.fromhex(Path(__file__).with_name(
        f"ignition_cut_v26_ms41{family[-1]}_fuel.hex").read_text(encoding="ascii"))
    fuel, = (e for e in cut["edits"] if e["off"] == layout["base"] ^ 0x4000)
    assert len(fuel["data"]) == 672 * 2 and layout["base"] + len(body) <= layout["timing"]
    fuel.update(expect="ff" * len(body), data=body.hex())
    library = patch_ms41.load_patches()
    for key in (prev, prior):
        library[key]["deprecated"] = True
    for desc, successor in ((cut, "ignition_cut_v27"), (launch, "launch_control_v24")):
        desc.update(deprecated=True, superseded_by=successor + suffix)
    build_v20.validate(family, stock, (cut, launch), library)
    return cut, launch


if __name__ == "__main__":
    build_v20.generate(descriptors, __doc__)
