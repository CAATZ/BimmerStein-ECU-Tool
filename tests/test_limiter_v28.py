"""SS1v2 CC7 scratch ownership, migration and clocked MAP regressions."""

import pytest

import checksum
import patch_service
from engines.patcher import patch_ms41, verify_limiter_v28 as cc7
from tests.conftest import ref
from tests.test_limiter_v27_interrupts import gate as gate


@pytest.mark.parametrize("paired", [False, True])
def test_v28_exact_upgrade_and_removal(paired, v28_catalog):
    patches = patch_ms41.load_patches()
    previous, current = (patches["ignition_cut_v27"], patches["ignition_cut_v28"])
    launch = patches["launch_control_v25"]
    assert previous["superseded_by"] == current["id"]
    assert current["cave"] == previous["cave"]
    assert len(current["cave"]["splices"]) == 28
    assert len(launch["cave"]["splices"]) == 11
    ids = [launch["id"]] if paired else []
    stock = ref("MS41.3")
    old = bytearray(patch_ms41.build(stock, [previous["id"], *ids], allow_deprecated=True)[0])
    fuel = previous["cave"]["cals"]["CUT_FUEL_PCT"]
    old[fuel:fuel + 2] = (4915).to_bytes(2, "little")
    if paired:
        old[launch["cave"]["cals"]["LC_RELEASE"]] = 0
    old = bytes(checksum.correct_verified_checksums(old)[0])
    preview = next(p for p in patch_service.editable_parameters(old) if p["patch_id"] == current["id"])
    assert not preview.get("previous_ipw") and not preview.get("fuel_upgrade_notice")
    new = patch_service.build_image(old, [current["id"]])[0]
    assert patch_service.build_image(new, [current["id"]])[0] == new
    assert patch_ms41.is_applied(new, current) and not patch_ms41.is_applied(new, previous)
    assert patch_ms41.is_applied(new, launch) == paired
    assert new[0x10000:0x18000] == old[0x10000:0x18000]
    assert all(checksum.checksum_status(new)[k] for k in ("boot", "program", "cal"))
    changed = {i ^ 0x4000 for i, (a, b) in enumerate(zip(old, new))
               if a != b and i not in (0x6050, 0x6051)}
    assert len(changed) == 21
    assert all(0x3D9D4 <= pc < 0x3DA38 or 0x3E876 <= pc < 0x3E8DA for pc in changed)
    # Reverting one native operand alone must not identify either revision.
    mixed = bytearray(new)
    mixed[0x399D5] = old[0x399D5]
    assert not any(patch_ms41.is_applied(mixed, patch) for patch in (previous, current))
    with pytest.raises(patch_ms41.PatchError):
        patch_ms41.build(mixed, [current["id"]])
    if paired:
        new = patch_service.revert_patch(new, launch["id"])
    restored = patch_service.revert_patch(new, current["id"])
    assert patch_ms41.is_absent(restored, current)
    assert patch_service.build_image(restored, [current["id"]])[0] == new


@pytest.mark.parametrize("paired", [False, True])
def test_clocked_cc7_map_sweep(gate, paired):
    raw = gate._cut_reference("MS41.3")
    for revision in (27, 28, 29, 30, 31, 32, 33):
        ids = [f"ignition_cut_v{revision}"]
        if paired:
            ids.append({29: "launch_control_v26", 30: "launch_control_v27", 31: "launch_control_v28", 32: "launch_control_v29", 33: "launch_control_v30"}.get(revision, "launch_control_v25"))
        image = patch_ms41.build(raw, ids, allow_deprecated=revision < 33)[0]
        tuned = cc7.map_image(gate, image)
        for prior in (0, 0x100):
            failures = []
            for delay in range(1, 241):
                e = cc7.sample(gate, tuned, delay, prior=prior)
                if e.read(0xE806) != 10009:
                    failures.append(delay)
                assert e.read_byte(0xD838) == (32 if prior else 0)
                if delay % 30 == 0:
                    gate._collect_executed_opcodes()
            assert failures == ([*range(96, 100), *range(170, 180)] if revision == 27 else [])


def test_v28_with_alphan_failsafe(gate):
    # The failsafe wrapper delays both lookup windows by 16 CPU states.
    raw = gate._cut_reference("MS41.3")
    for revision in (27, 28, 29, 30, 31, 32, 33):
        ids = [f"ignition_cut_v{revision}", {29: "launch_control_v26", 30: "launch_control_v27", 31: "launch_control_v28", 32: "launch_control_v29", 33: "launch_control_v30"}.get(revision, "launch_control_v25"), "alphan_failsafe"]
        image = patch_ms41.build(raw, ids, allow_deprecated=revision < 33)[0]
        tuned = cc7.map_image(gate, image)
        for delay in range(1, 241) if revision in (30, 31, 32, 33) else (112, 192):
            e = cc7.sample(gate, tuned, delay)
            assert e.read(0xE806) == (10009 if revision >= 28 else 0)
