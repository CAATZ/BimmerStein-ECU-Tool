"""Build Ignition Cut V23 from V22, preserving the battery sample count on ADC recovery."""
import hashlib
import json
from pathlib import Path

from . import build_v20, patch_ms41


# Full-file offsets of MOVB FAB6,RL0 in the ADC and ADC-error handlers,
# respectively, traced from vectors 0xA0 and 0xA4 on each reference.
BATTERY_COUNT_STORES = {
    "MS41.0": (0x2BB0A, 0x2BAC4),
    "MS41.1": (0x3A5F8, 0x3A5B2),
    "MS41.2": (0x38A96, 0x38A50),
    "MS41.3": (0x38A96, 0x38A50),
}


def descriptors(family, stock):
    if hashlib.sha256(stock).hexdigest() != build_v20.REFERENCES[family]:
        raise ValueError(f"{family} full reference image does not match its pinned SHA-256")
    suffix = "" if family == "MS41.3" else "_ms41" + family[-1]
    previous = "ignition_cut_v22" + suffix
    catalog = Path(patch_ms41.PATCH_DIR)
    cut = json.loads((catalog / f"{previous}.json").read_text(encoding="utf-8"))
    del cut["deprecated"], cut["superseded_by"]
    cut.update(id="ignition_cut_v23" + suffix, version="V23", family_id="ignition_cut_v23",
               description=f"{family} Ignition Cut V23 preserves the remaining battery-voltage "
                           "sample count when the ADC restarts.",
               verification="Focused emulator checks exercise the eight-sample battery average "
                            "during normal sampling and ADC recovery.")
    for field in ("supersedes", "conflicts", "allow_direct_upgrade"):
        cut[field].append(previous)

    # Both handlers leave the partial sum intact. Two NOPs remove only the
    # corresponding count store and keep the native scan-restart fall-through.
    for offset in BATTERY_COUNT_STORES[family]:
        cut["edits"].append({"off": offset, "expect": "f7f0b6fa", "data": "cc00cc00"})

    cut["deprecated"] = True
    cut["superseded_by"] = "ignition_cut_v24" + suffix
    library = patch_ms41.load_patches()
    launch = library["launch_control_v21_ms411" if family == "MS41.1" else "launch_control_v20" + suffix]
    build_v20.validate(family, stock, (cut, launch),
                       {pid: p for pid, p in library.items() if pid not in cut["supersedes"]})
    return (cut,)


if __name__ == "__main__":
    build_v20.generate(descriptors, __doc__)
