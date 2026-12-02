"""Regenerate Ignition Cut V21 from the same four reference images as build_v20."""
from pathlib import Path

from . import build_v20, patch_ms41, v21_cam_group, v21_cc6, v21_coil, v21_injector_hooks


def descriptors(family, stock):
    cut, launch = build_v20.descriptors(family, stock)
    previous = cut["id"]
    cut["id"] = cut.pop("superseded_by")
    del cut["deprecated"]
    cut["version"] = "V21"
    cut["family_id"] = "ignition_cut_v21"
    predecessors = [previous, *(cut["id"].replace("_v21", f"_v21_r{revision}")
                                for revision in range(1, 10))]
    cut["supersedes"].extend(predecessors)
    cut["conflicts"].extend(predecessors)
    cut["allow_direct_upgrade"] = predecessors
    cut["description"] = (f"{family} Ignition Cut V21 isolates both timing hooks from the crank "
                          "register bank. Each injector checks the active spark-cut source before "
                          "opening. Coil diagnostics track the burn-time sample for each cylinder.")
    cut["status"] = "EXPERIMENTAL - KNOCK TIMING AND T6 INJECTOR FALLBACK REMAIN OPEN. HARDWARE UNVERIFIED"
    cut["verification"] = ("Focused emulator checks cover sequential and grouped crank capture, crank synchronization, "
                           "fixed pulse duration, short and zero-duration starts, release, "
                           "supplemental shutoff and coil fault qualification. "
                           "Cam and crank acquisition select the native compare disarm sequence for ordinary "
                           "positive retriggers and preserve fixed-pulse deadlines on those paths. "
                           "Crank reacquisition retains the recovered tooth on both cam phases. "
                           "Confirmed-off, clean below-threshold, inactive Pin 82 and disarmed Launch Spark "
                           "charge tests match stock knock-window edges. An actual spark omission and "
                           "combined crank, fuel and coil activity can still delay those edges. The separate "
                           "T6 fallback can replace a fixed-owned deadline or use a stale width after release. "
                           "Bench and on-car validation remain open.")
    cave = cut["cave"]
    cave["fixed_ipw"].update(
        window_basis="same_injector",
        pending_channel_mask_ram=0xFDD8,
        t4_reserved_channel_mask_ram=0xFDD9,
        native_bank_backup_ram=[0xD820, 0xD822],
        native_bank_backup_bytes_per_bank=2,
    )
    cave["timing_register_bank"] = {"base": 0xFDB8, "bytes": 32, "angle_word": 0xFDBC}
    timing = cave["retard_entries"]["timing"]
    assert sum(s["base"] == timing and s["op"] == "calls" for s in cave["splices"]) == 2
    module_dir = Path(__file__).parent
    for name, offset in (("timing", timing), ("fuel", cave["fixed_ipw"]["entry"] ^ 0x4000)):
        edit = next(e for e in cut["edits"] if e["off"] == offset)
        suffix = f"ms41{family[-1]}_{name}.hex"
        data = bytes.fromhex((module_dir / f"ignition_cut_v21_{suffix}").read_text())
        if name == "fuel":
            old = bytes.fromhex((module_dir / f"ignition_cut_v18_{suffix}").read_text())
            assert old == bytes.fromhex(edit["data"])
        assert stock[offset:offset + len(data)] == b"\xff" * len(data)
        edit.update(expect=(b"\xff" * len(data)).hex(), data=data.hex())
    v21_injector_hooks.apply(cut, family, stock)
    v21_cam_group.apply(cut, family, stock)
    v21_coil.apply(cut, family, stock)
    v21_cc6.apply(cut, launch, family, stock)
    cut["deprecated"] = True
    cut["superseded_by"] = cut["id"].replace("_v21", "_v23")
    build_v20.validate(family, stock, (cut, launch), patch_ms41.load_patches())
    return (cut,)


if __name__ == "__main__":
    build_v20.generate(descriptors, __doc__)
