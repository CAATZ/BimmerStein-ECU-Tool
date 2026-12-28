"""Check current cut and launch migration, removal and firmware integrity."""
import pytest

import checksum
import patch_service
from engines.patcher import patch_ms41
from tests.conftest import ref

# Replay the archived fixed-IPW upgrade contract.
pytestmark = pytest.mark.usefixtures("v24_catalog")

PREDECESSORS = (
    *((family, suffix, revision, "v20")
      for family, suffix in (("MS41.0", "_ms410"), ("MS41.1", "_ms411"),
                             ("MS41.2", "_ms412"), ("MS41.3", ""))
      for revision in ("v21", "v22", "v23")),
    ("MS41.1", "_ms411", "v23", "v21"),
    ("MS41.0", "_ms410", "v21_r9", "v20"),
    ("MS41.1", "_ms411", "v21_r9", "v20"),
    ("MS41.2", "_ms412", "v21_r9", "v20"),
    ("MS41.3", "", "v21_r9", "v20"),
    ("MS41.0", "_ms410", "v21_r8", "v20"),
    ("MS41.1", "_ms411", "v21_r8", "v20"),
    ("MS41.2", "_ms412", "v21_r8", "v20"),
    ("MS41.3", "", "v21_r8", "v20"),
    ("MS41.0", "_ms410", "v21_r7", "v20"),
    ("MS41.1", "_ms411", "v21_r7", "v20"),
    ("MS41.2", "_ms412", "v21_r7", "v20"),
    ("MS41.3", "", "v21_r7", "v20"),
    ("MS41.0", "_ms410", "v21_r6", "v20"),
    ("MS41.1", "_ms411", "v21_r6", "v20"),
    ("MS41.2", "_ms412", "v21_r6", "v20"),
    ("MS41.3", "", "v21_r6", "v20"),
    ("MS41.0", "_ms410", "v21_r5", "v20"),
    ("MS41.1", "_ms411", "v21_r5", "v20"),
    ("MS41.2", "_ms412", "v21_r5", "v20"),
    ("MS41.3", "", "v21_r5", "v20"),
    ("MS41.0", "_ms410", "v21_r4", "v20"),
    ("MS41.1", "_ms411", "v21_r4", "v20"),
    ("MS41.2", "_ms412", "v21_r4", "v20"),
    ("MS41.3", "", "v21_r4", "v20"),
    ("MS41.0", "_ms410", "v21_r3", "v20"),
    ("MS41.1", "_ms411", "v21_r3", "v20"),
    ("MS41.2", "_ms412", "v21_r3", "v20"),
    ("MS41.3", "", "v21_r3", "v20"),
    ("MS41.0", "_ms410", "v21_r2", "v20"),
    ("MS41.1", "_ms411", "v21_r2", "v20"),
    ("MS41.2", "_ms412", "v21_r2", "v20"),
    ("MS41.3", "", "v21_r2", "v20"),
    ("MS41.0", "_ms410", "v21_r1", "v20"),
    ("MS41.1", "_ms411", "v21_r1", "v20"),
    ("MS41.2", "_ms412", "v21_r1", "v20"),
    ("MS41.3", "", "v21_r1", "v20"),
    ("MS41.0", "_ms410", "v20", "v20"),
    ("MS41.1", "_ms411", "v20", "v20"),
    ("MS41.2", "_ms412", "v20", "v20"),
    ("MS41.3", "", "v20", "v20"),
    ("MS41.0", "_ms410", "v19", "v19"),
    ("MS41.0", "_ms410", "v18", "v18"),
    ("MS41.1", "_ms411", "v19", "v19"),
    ("MS41.1", "_ms411", "v18", "v18"),
    ("MS41.2", "_ms412", "v19", "v19"),
    ("MS41.2", "_ms412", "v18", "v18"),
    ("MS41.3", "", "v19", "v19"),
    ("MS41.3", "", "v18", "v18"),
    ("MS41.0", "_ms410", "v17", "v17"),
    ("MS41.1", "_ms411", "v17", "v17"),
    ("MS41.2", "_ms412", "v17", "v17"),
    ("MS41.3", "", "v17", "v17"),
    ("MS41.0", "_ms410", "v16", "v16"),
    ("MS41.1", "_ms411", "v16", "v16"),
    ("MS41.2", "_ms412", "v16", "v16"),
    ("MS41.3", "", "v16", "v16"),
    ("MS41.0", "_ms410", "v14", "v14"),
    ("MS41.0", "_ms410", "v15", "v15"),
    ("MS41.1", "_ms411", "v14", "v14"),
    ("MS41.2", "_ms412", "v14", "v14"),
    ("MS41.3", "", "v14", "v14"),
    ("MS41.0", "_ms410", "v11", "v12"),
    ("MS41.1", "_ms411", "v11", "v12"),
    ("MS41.2", "_ms412", "v11", "v12"),
    ("MS41.3", "", "v12", "v12"),
)
VALUES = {
    "CUTSW": 1, "CUTRPM": 125, "CUT_HYST": 3, "CUT_IPW": 500,
    "CUT_RETARD_RANGE": 4, "CUT_IGN_ANGLE": 27,
    "LC_SW": 2, "LC_CUTTYPE": 1, "LC_CLUTCHPOL": 0, "LC_MAXRPM": 100,
    "LC_HARDRPM": 105, "LC_HYST": 3, "LC_IPW": 400, "LC_ARMSPEED": 3,
    "LC_MAXSPEED": 10, "LC_MINTPS": 80, "LC_FUEL_HYST_B": 0,
    "LC_FUEL_HYST_A": 3, "LC_IGN_ANGLE": 20,
    "LC_RETARD_RANGE": 5, "LC_CUT_IGN_ANGLE": 20,
}


@pytest.mark.parametrize("family,suffix,old_cut_revision,old_launch_revision", PREDECESSORS)
@pytest.mark.parametrize("with_launch", (False, True))
def test_current_upgrade_retains_configured_predecessor_and_removes_cleanly(
        family, suffix, old_cut_revision, old_launch_revision, with_launch):
    patches = patch_ms41.load_patches()
    old_cut = f"ignition_cut_{old_cut_revision}{suffix}"
    old_launch = f"launch_control_{old_launch_revision}{suffix}"
    cut = "ignition_cut_v24" + suffix
    launch = "launch_control_v21_ms411" if suffix == "_ms411" else "launch_control_v20" + suffix
    old_ids = [old_cut] + ([old_launch] if with_launch else [])
    new_ids = [cut] + ([launch] if with_launch else [])
    previous, _ = patch_ms41.build(ref(family), old_ids, allow_deprecated=True)
    configured, tuned_stock = bytearray(previous), bytearray(ref(family))
    for old_id, new_id in zip(old_ids, new_ids):
        assert old_id == new_id or old_id in patches[new_id]["supersedes"]
        for name, address in patches[old_id]["cave"]["cals"].items():
            assert patches[new_id]["cave"]["cals"][name] == address
            payload = VALUES[name].to_bytes(2 if name.endswith("IPW") else 1, "little")
            configured[address:address + len(payload)] = payload
            tuned_stock[address:address + len(payload)] = payload
    configured = bytes(checksum.correct_checksums(configured)[0])
    rows = {row["id"]: row for row in patch_service.available_patches(configured)}
    assert rows[old_cut]["deprecated"] and rows[old_cut]["installed"]
    if old_cut_revision in ("v20", "v21", "v22", "v23") or old_cut_revision.startswith("v21_r"):
        assert rows[cut]["can_upgrade"]
    if with_launch:
        assert rows[old_launch]["deprecated"] == (old_launch != launch)
        assert rows[old_launch]["installed"] and rows[old_launch]["ok"] == (old_launch == launch)

    # An engine-only selection carries an exact installed Launch forward.
    upgraded, _ = patch_service.build_image(configured, [cut])
    direct, _ = patch_service.build_image(tuned_stock, new_ids)
    assert upgraded == direct
    assert all(checksum.checksum_status(upgraded)[key] for key in ("boot", "program", "cal"))
    rows = {row["id"]: row for row in patch_service.available_patches(upgraded)}
    assert rows[cut]["installed"] and rows[cut]["legacy"] == []
    assert old_cut not in rows
    assert patches[cut]["family_id"] == "ignition_cut_v24"
    if with_launch:
        assert rows[launch]["installed"] and rows[launch]["legacy"] == []
        assert old_launch == launch or old_launch not in rows
        assert patches[launch]["requires"] == [cut]
        with pytest.raises(patch_service.PatchError, match="dependent patch"):
            patch_service.revert_patch(upgraded, cut)
    for patch_id in reversed(new_ids):
        upgraded = patch_service.revert_patch(upgraded, patch_id)
        assert patch_ms41.is_absent(upgraded, patches[patch_id])
    # Removal preserves introduced defaults and tuning, then reinstalls exactly.
    rebuilt, _ = patch_service.build_image(upgraded, new_ids)
    assert rebuilt == direct


@pytest.mark.parametrize("family,suffix,revision", (
    ("MS41.0", "_ms410", "v20"), ("MS41.1", "_ms411", "v20"),
    ("MS41.2", "_ms412", "v20"), ("MS41.3", "", "v20"),
    ("MS41.0", "_ms410", "v19"),
    ("MS41.0", "_ms410", "v18"),
    ("MS41.1", "_ms411", "v19"),
    ("MS41.1", "_ms411", "v18"),
    ("MS41.2", "_ms412", "v19"),
    ("MS41.2", "_ms412", "v18"),
    ("MS41.3", "", "v19"),
    ("MS41.3", "", "v18"),
    ("MS41.0", "_ms410", "v17"),
    ("MS41.1", "_ms411", "v17"),
    ("MS41.2", "_ms412", "v17"),
    ("MS41.3", "", "v17"),
    ("MS41.0", "_ms410", "v16"),
    ("MS41.1", "_ms411", "v16"),
    ("MS41.2", "_ms412", "v16"),
    ("MS41.3", "", "v16"),
    ("MS41.0", "_ms410", "v15"), ("MS41.1", "_ms411", "v14"),
    ("MS41.2", "_ms412", "v14"), ("MS41.3", "", "v14"),
))
def test_current_rejects_partial_current_predecessor_without_modifying_input(family, suffix, revision):
    patches = patch_ms41.load_patches()
    old_cut, old_launch = "ignition_cut_" + revision + suffix, "launch_control_" + revision + suffix
    previous, _ = patch_ms41.build(ref(family), [old_cut, old_launch], allow_deprecated=True)
    damaged = bytearray(previous)
    damaged[patches[old_launch]["cave"]["base"] + 20] ^= 1
    before = bytes(damaged)
    with pytest.raises(patch_service.PatchError, match="expect|PARTIAL"):
        patch_service.build_image(damaged, ["ignition_cut_v24" + suffix])
    assert bytes(damaged) == before


@pytest.mark.parametrize("family,suffix", (
    ("MS41.0", "_ms410"), ("MS41.1", "_ms411"), ("MS41.2", "_ms412"), ("MS41.3", ""),
))
@pytest.mark.parametrize("revision", ("v18", "v19", "v20"))
def test_incomplete_launch_blocks_ignition_removal(family, suffix, revision):
    patches = patch_ms41.load_patches()
    cut, launch = f"ignition_cut_{revision}{suffix}", f"launch_control_{revision}{suffix}"
    source = ref(family)
    image, _ = patch_ms41.build(source, [cut, launch], allow_deprecated=True)
    old = patches["launch_control_v16" + suffix]
    previous = {edit["off"]: edit["data"] for edit in old["edits"]}
    tag, = [edit for edit in patches["launch_control_v18" + suffix]["edits"]
            if edit["data"] != previous[edit["off"]]]
    damaged = bytearray(image)
    damaged[tag["off"] + len(bytes.fromhex(tag["data"])) - 1] ^= 1
    damaged, _ = checksum.correct_verified_checksums(damaged)
    row = next(row for row in patch_service.available_patches(damaged) if row["id"] == cut)
    assert not row["removable"]
    with pytest.raises(patch_service.PatchError, match="Launch Control still has an installed hook"):
        patch_service.revert_patch(damaged, cut)
    standalone, _ = patch_ms41.build(source, [cut], allow_deprecated=True)
    assert patch_ms41.is_absent(patch_service.revert_patch(standalone, cut), patches[cut])


def test_build_and_remove_reject_unverifiable_rom():
    source = ref("MS41.2")
    cut = "ignition_cut_v24_ms412"
    installed, _ = patch_service.build_image(source, [cut])
    for base, action in ((source, lambda data: patch_service.build_image(data, [cut])),
                         (installed, lambda data: patch_service.revert_patch(data, cut))):
        damaged = bytearray(base)
        damaged[0x6356:0x635A] = (len(base) + 1).to_bytes(4, "little")
        before = bytes(damaged)
        with pytest.raises(patch_service.PatchError, match="invalid program checksum bounds"):
            action(damaged)
        assert damaged == before


@pytest.mark.parametrize("revision", ("v20", "v21"))
def test_mixed_timing_and_fuel_bodies_cannot_be_admitted_as_v21(revision):
    patches = patch_ms41.load_patches()
    image, _ = patch_ms41.build(ref("MS41.3"), ["ignition_cut_" + revision], allow_deprecated=True)
    current = patches["ignition_cut_v21"]
    other = patches["ignition_cut_v20" if revision == "v21" else "ignition_cut_v21"]
    for offset in (current["cave"]["retard_entries"]["timing"],
                   current["cave"]["fixed_ipw"]["entry"] ^ 0x4000):
        payload = bytes.fromhex(next(edit["data"] for edit in other["edits"] if edit["off"] == offset))
        mixed = bytearray(image)
        mixed[offset:offset + len(payload)] = payload
        assert not patch_ms41.is_applied(mixed, current)
        row = next(r for r in patch_service.available_patches(mixed) if r["id"] == "ignition_cut_v24")
        assert not row["installed"] and not row["ok"]
        with pytest.raises(patch_service.PatchError, match="Partial or unknown"):
            patch_service.build_image(mixed, ["ignition_cut_v24"])


def test_revised_v21_rejects_damaged_original_fuel_payload():
    old = patch_ms41.load_patches()["ignition_cut_v21_r1"]
    original, _ = patch_ms41.build(ref("MS41.3"), [old["id"]], allow_deprecated=True)
    damaged = bytearray(original)
    damaged[old["cave"]["fixed_ipw"]["entry"] ^ 0x4000] ^= 1
    damaged = bytes(checksum.correct_checksums(damaged)[0])
    row = next(r for r in patch_service.available_patches(damaged) if r["id"] == "ignition_cut_v24")
    assert not row["installed"] and not row["ok"]
    with pytest.raises(patch_service.PatchError, match="Partial or unknown"):
        patch_service.build_image(damaged, [row["id"]])


@pytest.mark.parametrize("family,suffix", (
    ("MS41.0", "_ms410"), ("MS41.1", "_ms411"), ("MS41.2", "_ms412"), ("MS41.3", ""),
))
@pytest.mark.parametrize("revision,role", (("r6", "acquisition"), ("r7", "cc6_vector"),
                                          ("r7", "cc6_enable"), ("r8", "rpm_publication"),
                                          ("r8", "crank_selector"), ("r9", "recovered_gap")))
def test_mixed_hook_blocks_identification_upgrade_and_removal(family, suffix, revision, role):
    patches = patch_ms41.load_patches()
    archive = patches["ignition_cut_v21_" + revision + suffix]
    current = patches["ignition_cut_v21" + suffix]
    stock = ref(family)
    old_image, _ = patch_ms41.build(stock, [archive["id"]], allow_deprecated=True)
    clean = patch_service.revert_patch(old_image, archive["id"])
    assert patch_ms41.is_absent(clean, archive)
    candidate, _ = patch_ms41.build(stock, [current["id"]], allow_deprecated=True)
    starts = {"acquisition": current["cave"]["fixed_ipw"]["cam_group_sites"][-1],
              "cc6_vector": 0x2158, "cc6_enable": current["cave"]["cc6_dispatch"]["initialize_hook"]}
    starts["rpm_publication"] = current["cave"]["cc6_dispatch"]["rpm_publication_hook"]
    if role == "crank_selector":
        shift = 0x82 if family == "MS41.0" else 0
        ptr = (0x40EA - shift) ^ 0x4000
        table = (int.from_bytes(stock[ptr:ptr + 2], "little") & 0x3FFF) ^ 0x4000
        site, size = table + 2 * 54, 2
    elif role == "recovered_gap":
        gap = next(edit for edit in current["edits"] if edit.get("name") == "cc15_recovered_gap")
        site, size = gap["off"], len(bytes.fromhex(gap["data"]))
    else:
        site = starts[role] ^ 0x4000
        size = 40 if role == "acquisition" else 4
    mixed = bytearray(old_image)
    assert old_image[site:site + size] != candidate[site:site + size]
    mixed[site:site + size] = candidate[site:site + size]
    mixed = bytes(checksum.correct_verified_checksums(mixed)[0])
    assert not patch_ms41.is_applied(mixed, archive)
    rows = {row["id"]: row for row in patch_service.available_patches(mixed)}
    assert archive["id"] not in rows and current["id"] not in rows
    assert not rows["ignition_cut_v24" + suffix]["ok"]
    with pytest.raises(patch_service.PatchError):
        patch_service.build_image(mixed, ["ignition_cut_v24" + suffix])
    with pytest.raises(patch_service.PatchError):
        patch_service.revert_patch(mixed, archive["id"])


@pytest.mark.parametrize("family,suffix", (
    ("MS41.0", "_ms410"), ("MS41.1", "_ms411"), ("MS41.2", "_ms412"), ("MS41.3", ""),
))
def test_current_rejects_a_single_retired_crank_or_launch_hook(family, suffix):
    patches = patch_ms41.load_patches()
    cut = "ignition_cut_v24" + suffix
    launch = "launch_control_v21_ms411" if suffix == "_ms411" else "launch_control_v20" + suffix
    original = ref(family)
    for patch_id, selection in ((cut, [cut]), (launch, [cut, launch])):
        current = patches[patch_id]
        prior = {edit["off"]: edit for edit in patches[patch_id.split("_v")[0] + "_v19" + suffix]["edits"]}
        restored = [e for e in current["edits"] if e["data"] == e["expect"] and
                    e["off"] in prior and prior[e["off"]]["data"] != e["data"]]
        expected = 15 if patch_id == cut else int(family in ("MS41.2", "MS41.3"))
        assert len(restored) == expected
        installed, _ = patch_service.build_image(original, selection)
        for anchor in restored:
            off = anchor["off"]
            branch = bytes.fromhex(prior[off]["data"])
            for base in (original, installed):
                mixed = bytearray(base)
                mixed[off:off + len(branch)] = branch
                assert not patch_ms41.is_applied(mixed, current)
                with pytest.raises(patch_service.PatchError):
                    patch_service.build_image(mixed, selection)
