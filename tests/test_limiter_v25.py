"""Focused exact-image tests for V25 / Launch V22. No ECU or file output."""

from pathlib import Path
import json
import os

import pytest

from engines.patcher import build_v25 as builder, patch_ms41
import checksum
import patch_service as service


@pytest.fixture(scope="module", params=tuple(reversed(builder.LAYOUTS)))
def installed(request):
    if not all(
        Path(os.environ.get(k, "__missing__")).is_dir() for k in ("MS41EMU_ROOT", "MS41_TEST_DATA_ROOT")
    ):
        pytest.skip("Exact private images and canonical emulator required")
    from engines.patcher import verify_ms412_emulator as gate

    family = request.param
    raw = gate._cut_reference(family)
    cut, launch = builder.descriptors(family, raw)
    for patch in (cut, launch):
        name = Path(patch_ms41.PATCH_DIR) / (patch["id"] + ".json")
        assert json.loads(name.read_text()) == patch
    ids = [cut["id"], launch["id"]]
    image = patch_ms41.build(raw, ids, allow_deprecated=True)[0]
    assert all(checksum.checksum_status(image)[key] for key in ("boot", "program", "cal"))
    yield gate, family, raw, gate._bind_image(image, gate._bound_variant(raw)), cut, launch
    gate._ADMISSION_EMULATORS.clear()


def test_upgrade_and_restore(installed, v25_catalog):
    gate, family, raw, image, cut, launch = installed
    library = gate.PATCHES
    old, prior = [library[p["supersedes"][-1]] for p in (cut, launch)]
    assert old["deprecated"] and prior["deprecated"]
    retired = {s["off"] for s in old["cave"]["splices"]} - {s["off"] for s in cut["cave"]["splices"]}
    assert len(retired) == 19
    for edit in old["edits"]:
        off = edit["off"]
        if off in retired:
            original = bytes.fromhex(edit["expect"])
            assert image[off : off + len(original)] == original
            mixed = bytearray(image)
            mixed[off : off + len(original)] = bytes.fromhex(edit["data"])
            assert not service.is_applied(mixed, library[cut["id"]])
    current, paired = cut["id"], launch["id"]
    cals = {**cut["cave"]["cals"], **launch["cave"]["cals"]}
    standalone = patch_ms41.build(raw, [old["id"]], allow_deprecated=True)[0]
    preview = next(x for x in service.editable_parameters(standalone) if x["patch_id"] == current)
    assert preview["previous_ipw"] == "Native (0xFFFF)"
    assert not service.is_applied(service.build_image(standalone, [current])[0], launch)
    previous = bytearray(patch_ms41.build(raw, [old["id"], prior["id"]], allow_deprecated=True)[0])
    for key, val in (("CUT_FUEL_PCT", 2247), ("LC_FUEL_PCT", 0)):
        off = cals[key]
        previous[off : off + 2] = val.to_bytes(2, "little")
    for key, val in (
        ("CUT_IGN_ANGLE", 0),
        ("LC_IGN_ANGLE", 63),
        ("LC_FUEL_HYST_A", 0),
        ("LC_FUEL_HYST_B", 255),
        ("LC_RETARD_RANGE", 5),
        ("CUTRPM", 213),
    ):
        previous[cals[key]] = val
    saved = bytes(checksum.correct_checksums(previous)[0])
    drafts = {x["patch_id"]: x for x in service.editable_parameters(saved)}
    assert service.fuel_upgrade_preview(drafts[current], {}).endswith("12 ms \u2192 0% (native)")
    assert service.fuel_upgrade_preview(drafts[paired], {}).endswith("0 ms \u2192 0% (native)")
    upgraded = service.build_image(saved, [current])[0]
    assert upgraded == service.build_image(saved, [current, paired])[0]
    assert all(service.is_applied(upgraded, p) for p in (cut, launch))
    for key in ("CUT_FUEL_PCT", "LC_FUEL_PCT"):
        assert upgraded[cals[key] : cals[key] + 2] == b"\x00\x10"
    assert [
        upgraded[cals[k]]
        for k in (
            "CUT_MODE",
            "CUT_TRANSITION",
            "CUT_IGN_ANGLE",
            "LC_MODE",
            "LC_FUEL_MODE",
            "LC_IGN_ANGLE",
            "LC_FUEL_HYST_A",
            "LC_FUEL_HYST_B",
            "LC_RETARD_RANGE",
            "CUTRPM",
        )
    ] == [0, 0, 0, 255, 0, 63, 0, 255, 5, 213]
    result = service.apply_parameter_changes(upgraded, paired, {"LC_FUEL_PCT": "20"})[0]
    assert service.build_image(result, [current, paired])[0] == result
    values = {p["id"]: p["current"] for g in service.editable_parameters(result) for p in g["parameters"]}
    assert (values["CUT_FUEL_PCT"], values["LC_FUEL_PCT"]) == ("0", "20")
    for owner, key in ((current, "CUT_FUEL_PCT"), (paired, "LC_FUEL_PCT")):
        for pct, expected in ((-80, 819), (80, 7373), (0, 4096)):
            result = service.apply_parameter_changes(result, owner, {key: str(pct)})[0]
            assert int.from_bytes(result[cals[key] : cals[key] + 2], "little") == expected
    removed = service.revert_patch(result, paired)
    assert service.is_applied(removed, cut)
    removed = service.revert_patch(removed, current)
    assert all(patch_ms41.is_absent(removed, x) for x in (cut, launch, old, prior))
    assert checksum.verify_checksum(bytearray(removed))[0]
    assert saved == bytes(checksum.correct_checksums(previous)[0])
    assert all(service.is_applied(saved, x) for x in (old, prior))


def test_native_injection(installed):
    from engines.patcher.verify_limiter_v25 import verify_native_injection

    verify_native_injection(installed)


def test_both_timing_events(installed):
    from engines.patcher.verify_limiter_v25 import verify_both_timing_events

    verify_both_timing_events(installed)
