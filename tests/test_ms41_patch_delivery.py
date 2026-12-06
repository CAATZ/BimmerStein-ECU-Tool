"""Fast byte coverage checks complement the real boot-worker tests in ECU Emulator."""
from pathlib import Path
from types import SimpleNamespace

import pytest

import checksum
import ds2
import patch_service
from ds2_fast_plans import (PlanValidationError, build_fast_full_write_plan,
                            file_image_to_ds2_layout, legacy_full_write_mismatches)
from engines.patcher import patch_ms41
from tests.conftest import ref


def check_delivery(source, target):
    expected = file_image_to_ds2_layout(target)
    plan = build_fast_full_write_plan(target, source)
    fast = [(r.address, r.data) for r in plan.program + plan.tune]
    legacy = []
    client = ds2.DS2Interface("offline")
    client._erase_sector = lambda *args, **kwargs: None
    client.status = lambda: None
    client._write_block = lambda a, data, **kwargs: legacy.append((a, data))
    client._run_legacy_phases(SimpleNamespace(operation="full", phase="program", target=target))
    assert legacy == fast
    if not expected[0x6000:0x8000].strip(b"\xff"):
        # Exactly the original low-window packets when the extension is blank.
        previous = []
        client._write_block = lambda a, data, **kwargs: previous.append((a, data))
        client._write_program_sectors(expected, 0x2000, 0x6000)
        assert [(a, data) for a, data in fast if a < 0x8000] == previous
    result = bytearray(file_image_to_ds2_layout(source))
    result[0x2000:0x8000] = b"\xff" * 0x6000
    result[0x10000:] = b"\xff" * 0x30000
    for address, data in fast:
        result[address:address + len(data)] = data
    assert result == expected


@pytest.mark.parametrize("family", ["MS41.0", "MS41.1", "MS41.2", "MS41.3"])
def test_regular_patch_install_reflash_and_removal(family):
    stock = ref(family)
    rows = patch_service.available_patches(stock)
    ids = [r["id"] for r in rows if r["id"].startswith(
        ("ignition_cut_", "launch_control_", "vanos_minrpm_", "alphan_failsafe"))]
    assert len(ids) == (2 if family == "MS41.2" else 3)
    check_delivery(stock, stock)
    for selected in ([i for i in ids if i.startswith("ignition_cut_")], ids):
        target, _ = patch_service.build_image(stock, selected)
        assert target[0x4000:0x6000] == stock[0x4000:0x6000]
        check_delivery(stock, target)
        check_delivery(target, target)
        removed = target
        for name in sorted(selected, key=lambda n: n.startswith("ignition_cut_")):
            removed = patch_service.revert_patch(removed, name)
        check_delivery(target, removed)
        assert removed[0x2000:0x4000] == stock[0x2000:0x4000]


def test_ms411_marker_and_historical_delivery_failures():
    stock = ref("MS41.1")
    cut, old, new = "ignition_cut_v23_ms411", "launch_control_v20_ms411", "launch_control_v21_ms411"
    library = patch_ms41.load_patches()
    historical = patch_ms41.build(stock, [cut, old], allow_deprecated=True)[0]
    current = patch_service.build_image(stock, [cut, new])[0]
    sources = Path(patch_ms41.__file__).parent
    for offset, name in [(0x3bf80, "launch_control_v21_ms411_hyst_a"),
                         (0x3bfc0, "launch_control_v16_ms411_hyst_b")]:
        code = bytes.fromhex((sources / (name + ".hex")).read_text())
        assert current[offset:offset + 64] == code.ljust(64, b"\xff")
    assert current[0x3bfbe:0x3bfc0] == historical[0x3bffe:0x3c000] == b"\xf0\x44"
    assert current[0x3bffe:0x3c000] == b"\xff\xff"
    assert [i for i, (a, b) in enumerate(zip(current, historical)) if a != b] == [
        0x3bfbe, 0x3bfbf, 0x3bffe, 0x3bfff]
    rows = {r["id"]: r for r in patch_service.available_patches(historical)}
    assert rows[old]["deprecated"] and rows[old]["removable"]
    assert [item["id"] for item in rows[new]["legacy"]] == [old]
    assert not rows[new].get("can_upgrade")
    with pytest.raises(patch_ms41.PatchError):
        patch_service.build_image(historical, [new])
    with pytest.raises(patch_ms41.PatchError, match="deprecated"):
        patch_service.build_image(stock, [cut, old])
    removed = patch_service.revert_patch(historical, old)
    assert patch_service.build_image(removed, [new])[0] == current
    with pytest.raises(PlanValidationError, match="03FFFF"):
        build_fast_full_write_plan(historical, stock)
    with pytest.raises(PlanValidationError, match="03FFFF"):
        ds2.DS2Interface("offline").write_full(historical)
    for target, count in [(patch_ms41.build(stock, [cut])[0], 4066), (current, 4307)]:
        omitted = bytearray(target)
        omitted[0x2000:0x4000] = b"\xff" * 8192
        assert checksum.verify_checksum(omitted)[0]
        assert len(list(legacy_full_write_mismatches(target, omitted))) == count
        assert not patch_ms41.is_applied(omitted, library[cut])
