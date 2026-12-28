"""Configured limiter reinstall keeps each owner's retained calibration."""
import pytest

import checksum
import cut_runtime
import patch_service as service
from tests.conftest import ref


@pytest.mark.parametrize("family", ("MS41.0", "MS41.1", "MS41.2", "MS41.3"))
@pytest.mark.parametrize("remove", ("cut", "launch", "pair"))
@pytest.mark.parametrize("active", (True, False))
def test_configured_progressive_remove_reinstall_preserves_each_owner(family, remove, active):
    suffix = "" if family == "MS41.3" else "_ms41" + family[-1]
    cut, launch = "ignition_cut_v33" + suffix, "launch_control_v30" + suffix
    ids = [cut] if remove == "cut" else [cut, launch]
    source = service.build_image(ref(family), ids)[0]
    for pid, prefix, width, peak in ((cut, "CUT", "192", "11"),
                                    (launch, "LC", "384", "3")):
        if pid in ids:
            source = service.apply_parameter_changes(source, pid, {
                prefix + "_PROGRESSIVE_RANGE": width if active else "0",
                prefix + "_PROGRESSIVE_MAX": peak if active else "16",
            })[0]
    removed_ids = [launch, cut] if remove == "pair" else [cut if remove == "cut" else launch]
    removed = source
    for pid in removed_ids:
        removed = service.revert_patch(removed, pid)
    groups = {g["patch_id"]: g for g in service.editable_parameters(removed)}
    original_groups = {g["patch_id"]: g for g in service.editable_parameters(source)}
    for pid in removed_ids:
        assert groups[pid]["parameters"] == original_groups[pid]["parameters"]
    restored = service.build_image(removed, removed_ids[::-1])[0]
    assert restored == source
    assert all(checksum.checksum_status(restored)[k] for k in ("boot", "program", "cal"))


@pytest.mark.parametrize("owner,damage", [
    (owner, damage) for owner in ("cut", "launch")
    for damage in ("curve", "range", "maximum", "sentinel")
    if owner == "cut" or damage != "sentinel"
])
def test_detached_incomplete_progressive_settings_are_not_silently_repaired(owner, damage):
    cut, launch = "ignition_cut_v33", "launch_control_v30"
    pid, prefix = (cut, "CUT") if owner == "cut" else (launch, "LC")
    source = service.build_image(ref("MS41.3"), [cut, launch])[0]
    source = service.apply_parameter_changes(source, pid, {
        prefix + "_PROGRESSIVE_RANGE": "192", prefix + "_PROGRESSIVE_MAX": "11",
    })[0]
    source = service.revert_patch(source, launch)
    if owner == "cut":
        source = service.revert_patch(source, cut)
    damaged = bytearray(source)
    patch = service.definitions()[pid]
    offset = (0x11A60 if damage == "sentinel" else
              patch["cave"]["progressive_curve"] if damage == "curve" else
              patch["cave"]["cals"][prefix + "_PROGRESSIVE_" +
                                      ("RANGE" if damage == "range" else "MAX")])
    damaged[offset] = 255
    damaged = bytes(checksum.correct_verified_checksums(damaged)[0])
    with pytest.raises(service.PatchError, match="already in use"):
        service.build_image(damaged, [pid])


@pytest.mark.parametrize("family,ecu", (("MS41.0", "1429861"), ("MS41.1", "1437806"),
                                       ("MS41.2", "1406464"), ("MS41.3", "SHINDE1")))
def test_current_live_identity_binds_guard_timing_and_launch_requester(family, ecu):
    suffix = "" if family == "MS41.3" else "_ms41" + family[-1]
    cut, launch = "ignition_cut_v33" + suffix, "launch_control_v30" + suffix
    patches = service.definitions()
    image = bytearray(service.build_image(ref(family), [cut, launch])[0])

    class Image:
        def read_mem(self, address, length):
            return bytes(image[(address + index) ^ 0x4000] for index in range(length))

    link = Image()
    assert cut_runtime.detect_cut_runtime(link, ecu) == "V33"
    assert cut_runtime.detect_launch_runtime(link, ecu) == "V33"
    guard, = (edit for edit in patches[cut]["edits"]
              if edit.get("name", "").endswith("_progressive_guard"))
    for patch_id, address, detect in (
        (cut, (patches[cut]["cave"]["coolant_guard"]["init"] ^ 0x4000) + 320, cut_runtime.detect_cut_runtime),
        (cut, patches[cut]["cave"]["coolant_guard"]["hook"] ^ 0x4000, cut_runtime.detect_cut_runtime),
        (cut, guard["off"] + len(bytes.fromhex(guard["data"])) // 2, cut_runtime.detect_cut_runtime),
        (cut, patches[cut]["cave"]["retard_entries"]["state_body"] + 300, cut_runtime.detect_cut_runtime),
        (launch, patches[launch]["cave"]["base"] + 100, cut_runtime.detect_launch_runtime),
    ):
        image[address] ^= 1
        assert not service.is_applied(image, patches[patch_id])
        assert detect(link, ecu) is None
        image[address] ^= 1
