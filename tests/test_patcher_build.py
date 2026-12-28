import os, sys
from types import SimpleNamespace
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import checksum
import patch_service
from engines.patcher import patch_ms41
from tests.conftest import ref
import pytest


def test_build_applies_cal_guard_and_recomputes_bootcrc():
    out, log = patch_ms41.build(
        ref("MS41.3"), ["softbsl_loader", "cal_guard"])
    assert len(out) == patch_ms41.FULL
    patches = patch_ms41.load_patches()
    for e in patches["cal_guard"]["edits"]:
        off, d = e["off"], bytes.fromhex(e["data"])
        assert out[off:off + len(d)] == d, f"edit @0x{off:05X} not applied"
    assert checksum.bootloader_checksum_ok(bytearray(out)) is True
    assert isinstance(log, list) and any("cal_guard" in line for line in log)


def test_build_rejects_wrong_base():
    with pytest.raises(patch_ms41.PatchError):
        patch_ms41.build(bytes(patch_ms41.FULL), ["cal_guard"])


def test_cli_and_catalogue_reject_same_hybrid_before_output(tmp_path):
    base = bytearray(ref("MS41.0"))
    base[0x1400C] ^= 1  # Part number remains intact, calibration compatibility ID disagrees.
    assert patch_service.base_version(base) is None
    with pytest.raises(patch_ms41.PatchError, match="Calibration Firmware Compatibility ID"):
        patch_service.build_image(base, ["vanos_minrpm_v3_ms410"])
    args = SimpleNamespace(base=tmp_path / "source.bin", out=tmp_path / "output.bin",
                           patch=["vanos_minrpm_v3_ms410"], dry_run=False)
    args.base.write_bytes(base)
    with pytest.raises(SystemExit, match="Calibration Firmware Compatibility ID"):
        patch_ms41.cmd_apply(patch_ms41.load_patches(), args)
    assert not args.out.exists()


@pytest.mark.parametrize("damage", ["compatibility", "patch"])
def test_build_checks_firmware_and_selected_patch_after_checksum_correction(monkeypatch, damage):
    pid = "vanos_minrpm_v3_ms410"
    patches = patch_ms41.load_patches()
    correct = patch_ms41._correct_patch_checksums

    def damaged(data, flags):
        corrected, details = correct(data, flags)
        result = bytearray(corrected)
        address = 0x1400C if damage == "compatibility" else patches[pid]["edits"][0]["off"]
        result[address] ^= 1
        return result, details

    monkeypatch.setattr(patch_ms41, "_correct_patch_checksums", damaged)
    with pytest.raises(patch_ms41.PatchError, match="firmware version" if damage == "compatibility" else pid):
        patch_ms41.build(ref("MS41.0"), [pid], patches)


def test_build_rejects_collision():
    # door_0x43 and alphan_failsafe share cave base 0x39B6A
    with pytest.raises(patch_ms41.PatchError):
        patch_ms41.build(ref("MS41.3"), ["door_0x43", "alphan_failsafe"])


def test_build_rejects_unknown_and_mixed_target():
    with pytest.raises(patch_ms41.PatchError):
        patch_ms41.build(ref("MS41.3"), ["not_a_patch"])
    with pytest.raises(patch_ms41.PatchError):
        patch_ms41.build(
            ref("MS41.3"),
            ["cal_guard", "vanos_minrpm_v3_ms410"],
        )  # .3 + .0 targets


def test_build_rejects_deprecated_patch_unless_explicitly_building_a_fixture():
    with pytest.raises(patch_ms41.PatchError, match="detection/removal-only"):
        patch_ms41.build(ref("MS41.3"), ["ignition_cut"])

    fixture, _ = patch_ms41.build(
        ref("MS41.3"), ["ignition_cut"], allow_deprecated=True)
    assert patch_ms41.is_applied(
        fixture, patch_ms41.load_patches()["ignition_cut"])


def test_build_does_not_write_files(tmp_path):
    # build() is pure — returns bytes, touches no disk
    before = set(os.listdir(tmp_path))
    patch_ms41.build(ref("MS41.3"), ["softbsl_loader", "cal_guard"])
    assert set(os.listdir(tmp_path)) == before
