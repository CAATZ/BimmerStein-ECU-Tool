import os, re, sys
from pathlib import Path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from engines.patcher import patch_ms41
from tests.conftest import ref
import checksum
import pytest

EXPECTED_IDS = {
    *(f"launch_control_v{revision}{suffix}" for revision in (*range(22, 31), "30_r1")
      for suffix in ("", "_ms410", "_ms411", "_ms412")),
    "launch_control_v21_ms411",
    "alphan_failsafe", "alphan_failsafe_v1", "alphan_failsafe_v2", "alphan_failsafe_v3", "amd_flash", "amd_flash_v3", "amd_flash_v4", "top_ds2_guard", "cal_guard", "cal_guard_v1",
    "cal_guard_v2", "cal_guard_v4", "cal_guard_v5", "softbsl_loader_v11", "door_0x43",
    "door_0x43_ms410", "door_0x43_ms411", "door_magic", "door_magic_v2", "door_magic_v3", "door_magic_ms410",
    "door_magic_ms411", "ignition_cut", "ignition_cut_v2", "ignition_cut_v3", "ignition_cut_v4",
    "ignition_cut_v5", "ignition_cut_v6", "ignition_cut_v7", "launch_control", "launch_control_v2",
    "ignition_cut_v7_ms410", "ignition_cut_v7_ms411",
    "ignition_cut_v8", "ignition_cut_v8_ms410", "ignition_cut_v8_ms411",
    "ignition_cut_v8_ms412",
    "ignition_cut_v9", "ignition_cut_v9_ms410", "ignition_cut_v9_ms411",
    "ignition_cut_v9_ms412",
    "ignition_cut_v10", "ignition_cut_v11", "ignition_cut_v10_ms410", "ignition_cut_v10_ms411",
    "ignition_cut_v10_ms412",
    "launch_control_v2_ms412", "launch_control_v3", "launch_control_v3_ms412",
    "launch_control_v4", "launch_control_v4_ms410", "launch_control_v4_ms411",
    "launch_control_v4_ms412", "launch_control_v5", "launch_control_v6",
    "launch_control_v6_ms410", "launch_control_v6_ms411",
    "launch_control_v6_ms412", "launch_control_v7",
    "launch_control_v7_ms410", "launch_control_v7_ms411",
    "launch_control_v7_ms412",
    "launch_control_v8", "launch_control_v8_ms410",
    "launch_control_v8_ms411", "launch_control_v8_ms412",
    "launch_control_v9", "launch_control_v9_ms410",
    "launch_control_v9_ms411", "launch_control_v9_ms412",
    "launch_control_v10", "launch_control_v10_ms410",
    "launch_control_v10_ms411", "launch_control_v10_ms412",
    "launch_control_v11", "launch_control_v11_ms410",
    "launch_control_v11_ms411", "launch_control_v11_ms412",
    "ignition_cut_v12", "ignition_cut_v13", "ignition_cut_v11_ms410", "ignition_cut_v11_ms411",
    "ignition_cut_v11_ms412", "launch_control_v12", "launch_control_v13", "launch_control_v12_ms410",
    "launch_control_v12_ms411", "launch_control_v12_ms412",
    "ignition_cut_v14", "ignition_cut_v14_ms410", "ignition_cut_v14_ms411", "ignition_cut_v14_ms412",
    "launch_control_v14", "launch_control_v14_ms410", "launch_control_v14_ms411", "launch_control_v14_ms412",
    "ignition_cut_v15_ms410", "launch_control_v15_ms410",
    *(f"{feature}_v{revision}{suffix}" for feature in ("ignition_cut", "launch_control")
      for revision in (16, 17, 18, 19, 20) for suffix in ("", "_ms410", "_ms411", "_ms412")),
    *(f"ignition_cut_{revision}{suffix}" for revision in ("v21", "v21_r1", "v21_r2", "v21_r3", "v21_r4", "v21_r5", "v21_r6", "v21_r7", "v21_r8", "v21_r9")
      for suffix in ("", "_ms410", "_ms411", "_ms412")),
    "ignition_cut_v28",
    *(f"ignition_cut_v{revision}{suffix}" for revision in (*range(22, 28), *range(29, 34), "33_r1")
      for suffix in ("", "_ms410", "_ms411", "_ms412")),
    "softbsl_loader", "softbsl_loader_legacy", "softbsl_loader_relocated_v1",
    "softbsl_loader_v2", "softbsl_loader_v3_bench_failed", "softbsl_loader_v9",
    "softbsl_loader_v10", "cal_guard_v3_compatibility", "cal_guard_v4_bench_failed",
    "vanos_minrpm_ms410", "vanos_minrpm_v2_ms410", "vanos_minrpm_v3_ms410", "vanos_minrpm_ms411", "vanos_minrpm_v2_ms411",
}

_CUT_STATE_ASM = {
    *(f"ignition_cut_v10_ms41{variant}_{part}.asm"
      for variant in range(4) for part in ("control", "guards")),
    *(f"ignition_cut_v{12 if variant == 3 else 11}_ms41{variant}_{part}.asm"
      for variant in range(4) for part in ("control", "guards")),
    *(f"launch_control_v12_ms41{variant}_state.asm" for variant in range(4)),
    "ignition_cut_v13_ms413_control.asm",
    "ignition_cut_v13_ms413_gate.asm",
    "ignition_cut_v9_ms410_control.asm",
    "ignition_cut_v9_ms410_gate.asm",
    "ignition_cut_v9_ms410_guards.asm",
    "ignition_cut_v9_ms411_control.asm",
    "ignition_cut_v9_ms411_gate.asm",
    "ignition_cut_v9_ms411_guards.asm",
    "ignition_cut_v9_ms4123_control.asm",
    "ignition_cut_v9_ms4123_gate.asm",
    "ignition_cut_v9_ms412_guards.asm",
    "ignition_cut_v9_ms413_control.asm",
    "ignition_cut_v9_ms413_guards.asm",
    "launch_control_v7_ms410_cave_a.asm",
    "launch_control_v7_ms411_cave_a.asm",
    "launch_control_v7_ms412_cave_a.asm",
    "launch_control_v7_ms413_cave_a.asm",
    *(f"launch_control_v8_ms41{variant}_cave_a.asm" for variant in range(4)),
}


def test_retired_cut_sources_preserve_their_original_ram_operands():
    # Historical payloads remain removable; E847 is not free in current stock.
    # Native collision regression lives in verify_patch_ram, with V16 at D801.
    patcher = Path(__file__).resolve().parents[1] / "engines" / "patcher"
    for name in _CUT_STATE_ASM:
        source = (patcher / name).read_text(encoding="utf-8")
        assert "0xE847" in source, name
        assert "0xE812" not in source, name
        for line in source.splitlines():
            code = line.split(";", 1)[0]
            if any(address in code for address in ("0xE847", "0xE848", "0xE849")):
                assert code.split()[0].lower() in {"movb", "andb", "orb"}, (
                    name, line)


def test_current_sources_use_relocated_state():
    patcher = Path(__file__).resolve().parents[1] / "engines" / "patcher"
    for path in (*patcher.glob("*v16*.asm"), *patcher.glob("*v1[89]*.asm")):
        code = "\n".join(line.split(";", 1)[0]
                         for line in path.read_text(encoding="utf-8").splitlines())
        assert not re.search(r"0xE84[7-A]\b", code, re.IGNORECASE), path.name
    for variant in range(4):
        source = (patcher / f"ignition_cut_v{16 if variant == 3 else 17}_ms41{variant}_control.asm").read_text(encoding="utf-8")
        assert "0xD801" in source


def test_patch_asm_has_no_odd_direct_word_operands():
    patcher = Path(__file__).resolve().parents[1] / "engines" / "patcher"
    word_op = re.compile(
        r"^\s*(?:mov|cmp|add|addc|sub|subc|and|or|xor)\s", re.IGNORECASE
    )
    direct_address = re.compile(r"(?<!#)0x([0-9a-f]{4})(?![0-9a-f])", re.IGNORECASE)
    offenders = []
    for path in patcher.glob("*.asm"):
        if path.name.startswith("ignition_cut_v8_"):
            continue  # deprecated exact source; V9 replaces its odd word accesses
        for line_number, line in enumerate(
                path.read_text(encoding="utf-8").splitlines(), 1):
            code = line.split(";", 1)[0]
            if not word_op.match(code):
                continue
            offenders.extend(
                (path.name, line_number, match.group(0))
                for match in direct_address.finditer(code)
                if int(match.group(1), 16) & 1
            )
    assert offenders == []


def test_current_launch_sources_have_no_fd5a_latch_reader():
    patcher = Path(__file__).resolve().parents[1] / "engines" / "patcher"
    for path in (*patcher.glob("launch_control_v[789]*.asm"),
                 *patcher.glob("launch_control_v10*.asm"),
                 *patcher.glob("launch_control_v11*.asm"),
                 *patcher.glob("launch_control_v12*.asm")):
        source = path.read_text(encoding="utf-8")
        assert "0xFD5A.6" not in source, path.name
        assert not re.search(r"\bmovb\s+RL[45],0xFD5A\b", source), path.name


@pytest.mark.parametrize("variant,revision", [
    *((variant, revision) for variant in range(4) for revision in (11, 12)),
    (3, 13),
])
def test_launch_descriptors_match_assembled_artifacts(variant, revision):
    patcher = Path(__file__).resolve().parents[1] / "engines" / "patcher"
    family = f"ms41{variant}"
    suffix = "" if variant == 3 else "_" + family
    patch = patch_ms41.load_patches()[f"launch_control_v{revision}" + suffix]
    parts = ("cave_b", "hard_compare", "hyst_a", "hyst_b")
    if revision >= 12:
        parts += ("state", "timing", "qualification")
    for part in parts:
        source_revision = 12 if part in ("state", "timing", "qualification") else 11
        source = patcher / f"launch_control_v{source_revision}_{family}_{part}.asm"
        cpu_address = int(re.search(
            r"^base 0x([0-9A-Fa-f]+)$", source.read_text(encoding="utf-8"),
            re.MULTILINE)[1], 16)
        artifact = bytes.fromhex(source.with_suffix(".hex").read_text())
        edit = next(e for e in patch["edits"] if e["off"] == cpu_address ^ 0x4000)
        payload = bytes.fromhex(edit["data"])
        assert payload.startswith(artifact), (family, part)
        assert set(payload[len(artifact):]) <= {0xFF}, (family, part)
        if part == "state":
            check_offset = patch["cave"]["retard_entries"]["check"] - edit["off"]
            assert payload[check_offset:check_offset + 4] == bytes.fromhex("ec88ecf7"), (
                family, "CHECK must enter before its PSW/R7 saves")
    assert patch_ms41.validate_splices(patch) == []
    assert not patch_ms41.needs_boot_write(patch)


def test_vendored_module_loads_all_patches():
    patches = patch_ms41.load_patches()
    assert set(patches) == EXPECTED_IDS
    assert patch_ms41.FULL == 262144


@pytest.mark.parametrize("family,suffix", [
    ("MS41.0", "_ms410"), ("MS41.1", "_ms411"), ("MS41.2", "_ms412"), ("MS41.3", ""),
])
def test_v22_migration_preserves_launch_and_exact_release_identity(family, suffix):
    patches = patch_ms41.load_patches()
    stock = ref(family)
    archived, previous, candidate = ("ignition_cut_" + rev + suffix for rev in ("v21_r3", "v21", "v22"))
    launch = "launch_control_v20" + suffix
    # Reconstruct the release when V22 was offered so its engine-only upgrade
    # still exercises automatic retention of an installed Launch V20.
    assert patches[candidate]["deprecated"]
    patches = {**patches, candidate: {**patches[candidate], "deprecated": False}}
    patches[launch] = dict(patches[launch], deprecated=False)
    expected, _ = patch_ms41.build(stock, [candidate, launch], patches)
    for predecessor in (archived, previous):
        installed, _ = patch_ms41.build(stock, [predecessor, launch], patches, allow_deprecated=True)
        updated, _ = patch_ms41.build(installed, [candidate], patches)
        assert updated == expected
        assert patch_ms41.is_applied(updated, patches[candidate])
        assert not patch_ms41.is_applied(updated, patches[predecessor])
    # One byte from either half of the release instruction does not make a known build.
    edits = zip(patches[archived]["edits"], patches[candidate]["edits"])
    differences = [new["off"] + i for old, new in edits
                   for i, (a, b) in enumerate(zip(bytes.fromhex(old["data"]), bytes.fromhex(new["data"])))
                   if a != b]
    assert len(differences) == 2 and differences[1] == differences[0] + 1
    partial = bytearray(expected)
    partial[differences[0]] = 0x1E
    assert not any(patch_ms41.is_applied(partial, patches[pid]) for pid in (archived, candidate))
    with pytest.raises(patch_ms41.PatchError, match="Partial or unknown"):
        patch_ms41.build(partial, [candidate], patches)



@pytest.mark.parametrize("family,suffix", [
    ("MS41.0", "_ms410"), ("MS41.1", "_ms411"), ("MS41.2", "_ms412"), ("MS41.3", ""),
])
def test_v23_requires_both_adc_recovery_edits_for_its_own_identity(family, suffix):
    patches = patch_ms41.load_patches()
    previous, current = (patches["ignition_cut_" + version + suffix] for version in ("v22", "v23"))
    original, _ = patch_ms41.build(ref(family), [previous["id"]], patches, allow_deprecated=True)
    upgraded, _ = patch_ms41.build(original, [current["id"]], patches, allow_deprecated=True)
    assert patch_ms41.is_applied(original, previous) and not patch_ms41.is_applied(original, current)
    assert patch_ms41.is_applied(upgraded, current) and not patch_ms41.is_applied(upgraded, previous)
    with pytest.raises(patch_ms41.PatchError, match="not currently applied"):
        patch_ms41.revert(upgraded, previous)

    previous_sites = {e["off"] for e in previous["edits"]}
    recovery_edits = [e for e in current["edits"] if e["off"] not in previous_sites]
    assert len(recovery_edits) == 2
    for edit in recovery_edits:
        partial = bytearray(upgraded)
        address = edit["off"]
        native = bytes.fromhex(edit["expect"])
        partial[address:address + len(native)] = native
        assert not any(patch_ms41.is_applied(partial, p) for p in (previous, current))


@pytest.mark.parametrize("version", ["MS41.0", "MS41.1", "MS41.2", "MS41.3"])
def test_top_ds2_guard_requires_final_top_marker_and_current_amd(version):
    patches = patch_ms41.load_patches()
    base = ref(version)
    ids = ["amd_flash", "top_ds2_guard"]
    for marker in (None, "B"):
        with pytest.raises(patch_ms41.PatchError, match="requires a TOP bank"):
            patch_ms41.build(base, ids, marker=marker)
    with pytest.raises(patch_ms41.PatchError, match="requires"):
        patch_ms41.build(base, ["top_ds2_guard"], marker="T")

    top, _ = patch_ms41.build(base, ids, marker="T")
    assert patch_ms41.is_applied(top, patches["top_ds2_guard"])
    assert patch_ms41.is_applied(top, patches["amd_flash"])
    assert all(checksum.checksum_status(top)[key] for key in ("boot", "program", "cal"))
    assert patch_ms41.build(top, ids)[0] == top
    with pytest.raises(patch_ms41.PatchError, match="requires a TOP bank"):
        patch_ms41.build(top, [], marker="B")

    # A subsequent loader must not silently replace the protected TOP marker.
    loader = patches["softbsl_loader"]
    marker_edit = next(e for e in loader["edits"] if e["off"] == 0x5FFC)
    markerless = bytearray(top)
    markerless[0x5FFC:0x6000] = bytes.fromhex(marker_edit["expect"])
    with pytest.raises(patch_ms41.PatchError, match="requires a TOP bank"):
        patch_ms41.build(markerless, ["softbsl_loader"])
    protected, _ = patch_ms41.build(markerless, ["softbsl_loader"], marker="T")
    assert patch_ms41.is_applied(protected, patches["top_ds2_guard"])

@pytest.mark.parametrize("version", ["MS41.0", "MS41.1", "MS41.2", "MS41.3"])
def test_amd_v5_upgrades_exact_v3_core_without_owning_startup_wait(version):
    import identity

    patches = patch_ms41.load_patches()
    prior = patches["amd_flash_v3"]
    current = patches["amd_flash"]
    base = ref(version)
    assert current["version"] == "V5"
    assert set(current["supersedes"]) == {"amd_flash_v3", "amd_flash_v4"}
    assert prior["deprecated"] is True
    assert patches["amd_flash_v4"]["edits"] == prior["edits"][:4]
    assert [(edit["off"], edit["expect"], edit["data"])
            for edit in prior["edits"][4:]] == [
        (0x4460, "cc00cc00", "cc00cc00"),
        (0x4484, "e0802801ea308604", "e0802801ea308604")]

    old, _ = patch_ms41.build(base, ["amd_flash_v3"], allow_deprecated=True)
    assert patch_ms41.is_applied(old, prior)
    assert not patch_ms41.is_applied(old, current)
    assert patch_ms41.is_absent(old, patch_ms41.startup_wait_definition(patches))
    with pytest.raises(patch_ms41.PatchError, match="deprecated"):
        patch_ms41.build(base, ["amd_flash_v3"])

    upgraded, _ = patch_ms41.build(old, ["amd_flash"])
    assert patch_ms41.is_applied(upgraded, current)
    assert not patch_ms41.is_applied(upgraded, prior)
    assert upgraded != old
    assert patch_ms41.build(upgraded, ["amd_flash"])[0] == upgraded
    assert upgraded[0x6000:] == old[0x6000:]
    for start, end in identity.IDENTITY_GRAFT_RANGES:
        assert upgraded[start:end] == old[start:end]
    assert all(checksum.checksum_status(upgraded)[key] for key in ("boot", "program", "cal"))
    removed = patch_ms41.revert(upgraded, current)
    assert patch_ms41.is_absent(removed, current)
    assert removed[0x4460:0x4464] == base[0x4460:0x4464]
    assert removed[0x4484:0x448C] == base[0x4484:0x448C]
    assert all(checksum.checksum_status(removed)[key] for key in ("boot", "program", "cal"))

    protected, _ = patch_ms41.build(old, ["top_ds2_guard"], marker="T")
    assert patch_ms41.is_applied(protected, prior)
    assert patch_ms41.is_applied(protected, patches["top_ds2_guard"])
    migrated_top, _ = patch_ms41.build(protected, ["amd_flash"])
    assert patch_ms41.is_applied(migrated_top, patches["top_ds2_guard"])
    assert patch_ms41.is_applied(migrated_top, current)


@pytest.mark.parametrize("version", ["MS41.0", "MS41.1", "MS41.2", "MS41.3"])
@pytest.mark.parametrize("marker", ["B", "T"])
@pytest.mark.parametrize("amd_driver", [False, True])
def test_calguard_wait_owner_upgrades_and_preserves_driver_conversion(
        version, marker, amd_driver):
    import identity

    patches = patch_ms41.load_patches()
    delay = patch_ms41.startup_wait_definition(patches)
    historical = {**patches, "cal_guard": {
        key: value for key, value in patches["cal_guard"].items()
        if key != "startup_wait"}}
    base = ref(version)
    driver_ids = ["amd_flash"] if amd_driver else []
    prior, _ = patch_ms41.build(
        base, [*driver_ids, "softbsl_loader", "cal_guard"],
        patches=historical, marker=marker)
    image, log = patch_ms41.build(prior, ["softbsl_loader", "cal_guard"])
    assert any("CalGuard startup wait component" in line for line in log)
    assert patch_ms41.is_applied(image, delay)
    assert image[0x5FFC:0x6000] == prior[0x5FFC:0x6000]
    allowed = {0x5C80, 0x5C81} | set(range(0x4460, 0x4464)) | set(range(0x4484, 0x448C))
    assert {off for off, (before, after) in enumerate(zip(prior, image))
            if before != after} <= allowed
    assert image[0x6000:] == prior[0x6000:]
    for start, end in identity.IDENTITY_GRAFT_RANGES:
        assert image[start:end] == prior[start:end]
    assert patch_ms41.build(image, ["softbsl_loader", "cal_guard"])[0] == image
    assert patch_ms41.revert(image, delay) == prior
    assert all(checksum.checksum_status(image)[key] for key in ("boot", "program", "cal"))

    converted, _ = patch_ms41.build(image, ["amd_flash"])
    expected, _ = patch_ms41.build(
        base, ["amd_flash", "softbsl_loader", "cal_guard"], marker=marker)
    assert converted == expected
    assert patch_ms41.is_applied(converted, delay)
    assert patch_ms41.is_applied(converted, patches["amd_flash"])
    assert delay["id"] not in patches  # internal component, not an installable patch


@pytest.mark.parametrize("version", ["MS41.0", "MS41.1", "MS41.2", "MS41.3"])
@pytest.mark.parametrize("amd_driver", [False, True])
def test_calguard_wait_is_added_for_guard_but_not_driver_loader_or_program(
        version, amd_driver):
    patches = patch_ms41.load_patches()
    driver_ids = ["amd_flash"] if amd_driver else []
    prior, _ = patch_ms41.build(ref(version), [*driver_ids, "softbsl_loader"])
    assert patch_ms41.is_absent(prior, patch_ms41.startup_wait_definition(patches))
    guard, _ = patch_ms41.build(prior, ["cal_guard"])
    assert patch_ms41.is_applied(guard, patch_ms41.startup_wait_definition(patches))
    door = {"MS41.0": "door_magic_ms410", "MS41.1": "door_magic_ms411"}.get(version, "door_magic")
    feature, _ = patch_ms41.build(prior, [door])
    assert feature[0x4000:0x6000] == prior[0x4000:0x6000]
    assert not patch_ms41.is_applied(feature, patch_ms41.startup_wait_definition(patches))


@pytest.mark.parametrize("offset", [0x4460, 0x4484])
@pytest.mark.parametrize("unknown", [False, True])
@pytest.mark.parametrize("with_guard", [False, True])
@pytest.mark.parametrize("amd_driver", [False, True])
def test_calguard_build_rejects_unknown_or_partial_startup(
        offset, unknown, with_guard, amd_driver):
    patches = patch_ms41.load_patches()
    driver_ids = ["amd_flash"] if amd_driver else []
    current, _ = patch_ms41.build(
        ref("MS41.0"), [*driver_ids, "softbsl_loader", "cal_guard"])
    if not with_guard:
        current = patch_ms41.revert(current, patches["cal_guard"])
    corrupt = bytearray(current)
    edit = next(edit for edit in patch_ms41.startup_wait_definition(patches)["edits"]
                if edit["off"] == offset)
    if unknown:
        corrupt[offset] ^= 1
    else:
        payload = bytes.fromhex(edit["expect"])
        corrupt[offset:offset + len(payload)] = payload
    with pytest.raises(patch_ms41.PatchError, match="PARTIAL/unknown CalGuard startup wait"):
        patch_ms41.build(corrupt, ["softbsl_loader"])


def test_every_edit_restores_the_full_written_range():
    # Removal must restore every byte a patch wrote. A shorter ``expect`` span
    # would leave an invisible cave tail behind after a deprecated revision is
    # removed from the Patches tab.
    for patch in patch_ms41.load_patches().values():
        for edit in patch["edits"]:
            assert len(bytes.fromhex(edit["expect"])) == len(
                bytes.fromhex(edit["data"])
            ), (patch["id"], hex(edit["off"]))
            if "upgrade_expect" in edit:
                upgrades = edit["upgrade_expect"]
                if isinstance(upgrades, str):
                    upgrades = [upgrades]
                assert all(
                    len(bytes.fromhex(value)) == len(bytes.fromhex(edit["data"]))
                    for value in upgrades
                ), (patch["id"], hex(edit["off"]), "upgrade_expect")


def test_exact_calguard_artifact_is_registered_and_prior_revision_is_upgradable():
    from engines.patcher.cal_guard_exact import (
        CAVE_FILE, _Assembler, assemble, assemble_stub)

    patches = patch_ms41.load_patches()
    guard = patches["cal_guard_v5"]
    cave = next(edit for edit in guard["edits"] if edit["off"] == CAVE_FILE)
    root = Path(__file__).resolve().parents[1]

    assert guard["supersedes"] == [
        "cal_guard_v1",
        "cal_guard_v2",
        "cal_guard_v3_compatibility",
        "cal_guard_v4_bench_failed",
        "cal_guard_v4",
    ]
    assert bytes.fromhex(cave["data"]) == assemble()
    assert cave["data"] == (
        root / "engines" / "patcher" / "cal_guard_exact.hex"
    ).read_text().strip()
    edits = {edit["off"]: bytes.fromhex(edit["data"]) for edit in guard["edits"]}
    assert all(edits[offset] == data for offset, data in assemble_stub().items())
    guard_bytes = bytes.fromhex(cave["data"])
    assert bytes.fromhex("f2f407a0f2f509a0") not in guard_bytes
    for address in range(0xA007, 0xA00B):
        assert bytes((0xF3, 0xFA, address & 0xFF, address >> 8)) in guard_bytes
    with pytest.raises(ValueError, match="even address"):
        _Assembler().mov_mem(4, 0xA007)

    prior_v3, _ = patch_ms41.build(
        ref("MS41.1"), ["softbsl_loader_v10", "cal_guard_v4"],
        allow_deprecated=True)
    upgraded, upgrade_log = patch_ms41.build(
        bytes(prior_v3), ["softbsl_loader", "cal_guard"])
    assert patch_ms41.is_applied(upgraded, patches["cal_guard"])
    assert upgraded[CAVE_FILE:CAVE_FILE + len(guard_bytes)] == b"\xff" * len(guard_bytes)
    assert patch_ms41.is_applied(upgraded, patches["softbsl_loader"])
    assert not patch_ms41.is_applied(upgraded, patches["cal_guard_v4"])
    assert {line for line in upgrade_log if line.startswith("removed exact ")} == {
        "removed exact predecessor softbsl_loader_v10",
        "removed exact dependent cal_guard_v4",
    }

    base = bytearray(ref("MS41.0"))
    base[0x0120:0x0124] = bytes.fromhex("aabbccdd")
    upgrade = {
        "id": "revision_upgrade",
        "target": "MS41.0",
        "edits": [{
            "off": 0x0120,
            "expect": "ffffffff",
            "upgrade_expect": "aabbccdd",
            "data": "01020304",
        }],
    }

    image, log = patch_ms41.build(bytes(base), ["revision_upgrade"],
                                  patches={"revision_upgrade": upgrade})
    assert image[0x0120:0x0124] == bytes.fromhex("01020304")
    assert any("exact prior revision" in line for line in log)


def test_alphan_v4_registers_and_upgrades_exact_predecessors():
    patches = patch_ms41.load_patches()
    current = patches["alphan_failsafe"]
    predecessors = [
        patches["alphan_failsafe_v1"],
        patches["alphan_failsafe_v2"],
        patches["alphan_failsafe_v3"],
    ]

    assert current["version"] == "V4"
    assert set(current["supersedes"]) == {p["id"] for p in predecessors}
    assert current.get("deprecated") is not True
    assert current["status"] == "OFFLINE EXACT-BYTE VERIFIED - ON-CAR TEST REQUIRED"
    assert current["tested"] is False
    assert all(patch["deprecated"] for patch in predecessors)
    assert all("BROKEN" in patch["status"] for patch in predecessors[:2])
    assert patch_ms41.validate_splices(current) == []
    assert patch_ms41.validate_splices(predecessors[0])
    assert patch_ms41.validate_splices(predecessors[1]) == []

    control, _ = patch_ms41.build(ref("MS41.3"), ["ignition_cut_v33", "launch_control_v30"])
    direct, _ = patch_ms41.build(control, [current["id"]])
    for predecessor in predecessors:
        legacy, _ = patch_ms41.build(control, [predecessor["id"]], allow_deprecated=True)
        upgraded, _ = patch_ms41.build(legacy, [current["id"]])
        assert upgraded == direct
        assert patch_ms41.is_applied(upgraded, current)
        assert all(
            not patch_ms41.is_applied(upgraded, prior)
            for prior in predecessors
        )
        assert patch_ms41.revert(upgraded, current) == control
        assert patch_ms41.build(upgraded, [current["id"]])[0] == upgraded


@pytest.mark.parametrize(
    "variant,ignition_id,ignition_offsets,launch_id,launch_offsets",
    [
        ("MS41.0", "ignition_cut_v10_ms410",
         (0x36820, 0x36A00, 0x36D20),
         "launch_control_v7_ms410", (0x36B00,)),
        ("MS41.1", "ignition_cut_v10_ms411",
         (0x3B680, 0x3B8C0, 0x3BBE0),
         "launch_control_v7_ms411", (0x3B9C0,)),
        ("MS41.2", "ignition_cut_v10_ms412",
         (0x39C70, 0x39EA0, 0x3A1A0),
         "launch_control_v7_ms412", (0x39F80,)),
        ("MS41.3", "ignition_cut_v11",
         (0x39C70, 0x39EA0, 0x3A1A0),
         "launch_control_v7", (0x39F80,)),
    ],
)
def test_previous_local_v8_v6_revision_upgrades_in_place(
        variant, ignition_id, ignition_offsets, launch_id, launch_offsets):
    patches = patch_ms41.load_patches()
    image = bytearray(ref(variant))
    for patch_id, changed_offsets in (
        (ignition_id, ignition_offsets), (launch_id, launch_offsets),
    ):
        for edit in patches[patch_id]["edits"]:
            payload = (
                edit["upgrade_expect"][-1]
                if edit["off"] in changed_offsets
                else edit["data"]
            )
            raw = bytes.fromhex(payload)
            image[edit["off"]:edit["off"] + len(raw)] = raw

    upgraded, log = patch_ms41.build(
        bytes(image), [ignition_id, launch_id], patches=patches, allow_deprecated=True)
    assert patch_ms41.is_applied(upgraded, patches[ignition_id])
    assert patch_ms41.is_applied(upgraded, patches[launch_id])
    assert sum("exact prior revision" in line for line in log) == 4


@pytest.mark.parametrize(
    "variant,ignition_id,launch_id,offsets",
    [
        ("MS41.0", "ignition_cut_v10_ms410", "launch_control_v7_ms410",
         (0x36B00, 0x36C80, 0x36CC0)),
        ("MS41.1", "ignition_cut_v10_ms411", "launch_control_v7_ms411",
         (0x3B9C0, 0x3BB40, 0x3BB80)),
        ("MS41.2", "ignition_cut_v10_ms412", "launch_control_v7_ms412",
         (0x39F80, 0x3A100, 0x3A140)),
        ("MS41.3", "ignition_cut_v11", "launch_control_v7",
         (0x39F80, 0x3A100, 0x3A140)),
    ],
)
def test_launch_latch_revision_upgrades_all_sites(
        variant, ignition_id, launch_id, offsets):
    patches = patch_ms41.load_patches()
    patch_ids = [ignition_id, launch_id]
    current, _ = patch_ms41.build(
        ref(variant), patch_ids, patches=patches, allow_deprecated=True)
    prior = bytearray(current)
    launch = patches[launch_id]
    for offset in offsets:
        edit = next(item for item in launch["edits"] if item["off"] == offset)
        payload = bytes.fromhex(edit["upgrade_expect"][-1])
        prior[offset:offset + len(payload)] = payload

    upgraded, log = patch_ms41.build(
        bytes(prior), patch_ids, patches=patches, allow_deprecated=True)

    assert upgraded == current
    assert sum("exact prior revision" in line for line in log) == 3


def test_check_base_accepts_ms41_3_and_rejects_blank():
    assert patch_ms41.check_base(ref("MS41.3"), "MS41.3") is None
    assert patch_ms41.check_base(bytes(patch_ms41.FULL), "MS41.3") is not None


def test_ms412_base_gate_is_distinct_from_ms413_and_unknown_targets_fail_closed():
    assert patch_ms41.check_base(ref("MS41.2"), "MS41.2") is None
    assert patch_ms41.check_base(ref("MS41.3"), "MS41.2") is not None
    assert patch_ms41.check_base(ref("MS41.2"), "MS41.3") is not None
    assert "unsupported" in patch_ms41.check_base(ref("MS41.2"), "MS41.9")


def test_older_softbsl_base_gates_are_exact_and_distinct():
    for variant in ("MS41.0", "MS41.1"):
        assert patch_ms41.check_base(ref(variant), variant) is None
    assert patch_ms41.check_base(ref("MS41.0"), "MS41.1") is not None
    assert patch_ms41.check_base(ref("MS41.1"), "MS41.0") is not None


def test_ms413_base_gate_uses_program_signature_and_either_cal_marker():
    base = ref("MS41.3")
    no_credit = bytearray(base); no_credit[0x11F60:0x11F68] = b"\xFF" * 8
    no_ss1 = bytearray(base); no_ss1[0x173BB:0x173C0] = b"\xFF" * 5
    no_cal_markers = bytearray(no_ss1); no_cal_markers[0x11F60:0x11F68] = b"\xFF" * 8
    no_program = bytearray(base); no_program[0x39A9A:0x39A9E] = b"\xFF" * 4

    assert patch_ms41.check_base(bytes(no_credit), "MS41.3") is None
    assert patch_ms41.check_base(bytes(no_ss1), "MS41.3") is None
    assert "calibration marker" in patch_ms41.check_base(bytes(no_cal_markers), "MS41.3")
    assert "program signature" in patch_ms41.check_base(bytes(no_program), "MS41.3")


def test_calguard_compose_requires_its_strict_runtime_marker():
    credit_only = bytearray(ref("MS41.3"))
    credit_only[0x173BB:0x173C0] = b"\xFF" * 5

    assert patch_ms41.check_base(bytes(credit_only), "MS41.3") is None
    with pytest.raises(patch_ms41.PatchError, match="strict SS1v2"):
        patch_ms41.build(bytes(credit_only), ["cal_guard"])
    image, _log = patch_ms41.build(bytes(credit_only), ["alphan_failsafe"])
    assert patch_ms41.is_applied(
        image, patch_ms41.load_patches()["alphan_failsafe"])


def test_marker_only_build_recomputes_a_golden_top_image():
    out, log = patch_ms41.build(ref("MS41.3"), [], marker="T")
    assert out[0x5FFC:0x6000] == bytes([0xA5, 0x5A, 0x54, 0xAB])
    assert any("set bank marker" in line for line in log)


def test_needs_boot_write_flags_only_the_sa1_patches():
    patches = patch_ms41.load_patches()
    boot = {pid for pid, p in patches.items() if patch_ms41.needs_boot_write(p)}
    # These edit file 0x4000-0x5FFF (SA1/boot); DS2 and un-armed soft-BSL can't write there.
    assert boot == {
        "cal_guard", "cal_guard_v1", "cal_guard_v2", "cal_guard_v4", "cal_guard_v5", "softbsl_loader_v11",
        "softbsl_loader",
        "softbsl_loader_legacy", "softbsl_loader_relocated_v1",
        "softbsl_loader_v2", "softbsl_loader_v3_bench_failed",
        "softbsl_loader_v9", "softbsl_loader_v10",
        "cal_guard_v3_compatibility", "cal_guard_v4_bench_failed", "amd_flash", "amd_flash_v3", "amd_flash_v4", "top_ds2_guard",
    }
    # Program/cal patches are DS2-writable.
    assert patch_ms41.needs_boot_write(patches["ignition_cut_v13"]) is False
    assert patch_ms41.needs_boot_write(patches["launch_control_v13"]) is False


def test_relocated_loader_preserves_optional_descriptor_and_composes_with_guard_and_amd():
    base = ref("MS41.2")
    original_aif = base[0x5D07:0x5F8B]
    out, _log = patch_ms41.build(
        base, ["amd_flash", "softbsl_loader", "cal_guard", "door_magic"])

    assert out[0x5D07:0x5F8B] == original_aif
    assert out[0x55A2:0x55A4] == bytes.fromhex("8c1f")
    assert out[0x4412:0x4416] == bytes.fromhex("4fd87eb7")
    assert out[0x5C32:0x5C36] == bytes.fromhex("f075e6f5")
    assert out[0x5CA0:0x5CA4] == bytes.fromhex("4ed8f7f8")
    assert out[0x5F8C:0x5F90] == bytes.fromhex("f3f853e6")
    status = checksum.checksum_status(out)
    assert status["boot"] and status["program"] and status["cal"]


@pytest.mark.parametrize("variant", ["MS41.0", "MS41.1", "MS41.2", "MS41.3"])
def test_softbsl_v11_exactly_relocates_v10_and_anchors_the_full_hook(variant):
    patches = patch_ms41.load_patches()
    current = patches["softbsl_loader"]
    predecessor = patches["softbsl_loader_v10"]
    predecessor_guard = patches["cal_guard_v4"]

    assert current["version"] == "V12"
    assert current["supersedes"][-1] == "softbsl_loader_v11"
    assert predecessor["version"] == "V10"
    assert predecessor["deprecated"] is True
    current_hook = next(edit for edit in current["edits"] if edit["off"] == 0x55A0)
    prior_hook = next(edit for edit in predecessor["edits"] if edit["off"] == 0x55A0)
    assert current_hook == {"off": 0x55A0, "expect": "da00440a", "data": "da008c1f"}
    assert prior_hook["data"] == "da00921d"

    v2_image, _ = patch_ms41.build(
        ref(variant), ["softbsl_loader_v10", "cal_guard_v4"],
        allow_deprecated=True)
    assert patch_ms41.is_applied(v2_image, predecessor)
    assert patch_ms41.is_applied(v2_image, predecessor_guard)

    upgraded, log = patch_ms41.build(v2_image, ["softbsl_loader"])
    assert patch_ms41.is_applied(upgraded, current)
    assert not patch_ms41.is_applied(upgraded, predecessor)
    assert not patch_ms41.is_applied(upgraded, predecessor_guard)
    assert "removed exact predecessor softbsl_loader_v10" in log
    assert "removed exact dependent cal_guard_v4" in log

    partial_guard = bytearray(v2_image)
    partial_guard[0x5E20] ^= 0x01
    with pytest.raises(patch_ms41.PatchError, match="PARTIAL predecessor dependency"):
        patch_ms41.build(partial_guard, ["softbsl_loader"])
    status = checksum.checksum_status(upgraded)
    assert status["boot"] and status["program"] and status["cal"]


def test_softbsl_v11_rejects_a_corrupted_boot_hook_prefix():
    base = bytearray(ref("MS41.3"))
    base[0x55A0:0x55A4] = bytes.fromhex("cc00440a")

    with pytest.raises(
            patch_ms41.PatchError, match=r"softbsl_loader @0x055A0"):
        patch_ms41.build(bytes(base), ["softbsl_loader"])


def test_relocated_loader_and_historical_feature_descriptors_use_built_hex_artifacts():
    root = Path(__file__).resolve().parents[1]
    patches = patch_ms41.load_patches()
    alphan = patches["alphan_failsafe_v3"]
    alphan_cave = next(
        edit["data"] for edit in alphan["edits"]
        if edit["off"] == alphan["cave"]["base"]
    )
    alphan_artifact = (
        root / "engines" / "patcher" / "alphan_failsafe_v3.hex"
    ).read_text().strip().lower()
    assert alphan_cave.startswith(alphan_artifact)
    assert set(bytes.fromhex(alphan_cave[len(alphan_artifact):])) <= {0xFF}

    loader_edits = {edit["off"]: edit["data"].lower()
                    for edit in patches["softbsl_loader"]["edits"]}

    for offset, filename in {
        0x4412: "loader_sa1_relocated_io.hex",
        0x5C32: "loader_sa1_v12_crc.hex",
        0x5CA0: "loader_sa1_relocated_tx.hex",
        0x5F8C: "loader_sa1_relocated_main.hex",
    }.items():
        artifact = (root / "engines" / "softbsl" / filename).read_text().strip().lower()
        assert loader_edits[offset] == artifact

    ignition = patches["ignition_cut_v11"]
    for patch_id, offset, artifact_name in (
        ("ignition_cut_v10_ms410", 0x36820, "ignition_cut_v9_ms410_gate.hex"),
        ("ignition_cut_v10_ms411", 0x3B680, "ignition_cut_v9_ms411_gate.hex"),
        ("ignition_cut_v10_ms412", 0x39C70, "ignition_cut_v9_ms4123_gate.hex"),
        ("ignition_cut_v11", 0x39C70, "ignition_cut_v9_ms4123_gate.hex"),
    ):
        gate = next(
            edit["data"] for edit in patches[patch_id]["edits"]
            if edit["off"] == offset
        )
        artifact = (
            root / "engines" / "patcher" / artifact_name
        ).read_text().strip().lower()
        assert gate.startswith(artifact)
        assert set(bytes.fromhex(gate[len(artifact):])) <= {0xFF}
    control = next(edit["data"] for edit in ignition["edits"] if edit["off"] == 0x3A600)
    assert control == (
        root / "engines" / "patcher" / "ignition_cut_v10_ms413_control.hex"
    ).read_text().strip().lower()
    for patch_id, offset, artifact_name in (
        ("ignition_cut_v10_ms410", 0x36A00, "ignition_cut_v10_ms410_control.hex"),
        ("ignition_cut_v10_ms411", 0x3B8C0, "ignition_cut_v10_ms411_control.hex"),
        ("ignition_cut_v10_ms412", 0x3A600, "ignition_cut_v10_ms412_control.hex"),
    ):
        payload = next(
            edit["data"] for edit in patches[patch_id]["edits"]
            if edit["off"] == offset
        )
        assert payload == (
            root / "engines" / "patcher" / artifact_name
        ).read_text().strip().lower()

    launch = patches["launch_control_v10_ms412"]
    cave_a = next(edit["data"] for edit in launch["edits"] if edit["off"] == 0x39F80)
    assert cave_a == (
        root / "engines" / "patcher" / "launch_control_v8_ms412_cave_a.hex"
    ).read_text().strip().lower()
    cave_b = next(edit["data"] for edit in launch["edits"] if edit["off"] == 0x3A100)
    assert cave_b == (
        root / "engines" / "patcher" / "launch_control_v10_ms412_cave_b.hex"
    ).read_text().strip().lower()
    comparator = next(edit["data"] for edit in launch["edits"] if edit["off"] == 0x3A140)
    assert comparator == (
        root / "engines" / "patcher"
        / "launch_control_v10_ms412_hard_compare.hex"
    ).read_text().strip().lower().ljust(86 * 2, "f")

    launch_413 = patches["launch_control_v10"]
    cave_a_413 = next(
        edit["data"] for edit in launch_413["edits"] if edit["off"] == 0x39F80)
    assert cave_a_413 == (
        root / "engines" / "patcher" / "launch_control_v8_ms413_cave_a.hex"
    ).read_text().strip().lower()
    for patch_id, offset, artifact_name in (
        ("launch_control_v10_ms410", 0x36B00, "launch_control_v8_ms410_cave_a.hex"),
        ("launch_control_v10_ms411", 0x3B9C0, "launch_control_v8_ms411_cave_a.hex"),
    ):
        payload = next(
            edit["data"] for edit in patches[patch_id]["edits"]
            if edit["off"] == offset
        )
        assert payload == (
            root / "engines" / "patcher" / artifact_name
        ).read_text().strip().lower()
    cave_b_413 = next(
        edit["data"] for edit in launch_413["edits"] if edit["off"] == 0x3A100)
    assert cave_b_413 == (
        root / "engines" / "patcher" / "launch_control_v10_ms413_cave_b.hex"
    ).read_text().strip().lower()
    comparator_413 = next(
        edit["data"] for edit in launch_413["edits"] if edit["off"] == 0x3A140)
    assert comparator_413 == (
        root / "engines" / "patcher"
        / "launch_control_v10_ms413_hard_compare.hex"
    ).read_text().strip().lower().ljust(86 * 2, "f")

    launch_411 = patches["launch_control_v10_ms411"]
    for offset, artifact_name in (
        (0x3BB40, "launch_control_v10_ms411_cave_b.hex"),
        (0x3BB80, "launch_control_v10_ms411_hard_compare.hex"),
    ):
        payload = next(
            edit["data"] for edit in launch_411["edits"]
            if edit["off"] == offset
        )
        artifact = (
            root / "engines" / "patcher" / artifact_name
        ).read_text().strip().lower()
        assert payload == artifact.ljust(len(payload), "f")

    launch_410 = patches["launch_control_v10_ms410"]
    for offset, artifact_name in (
        (0x36C80, "launch_control_v10_ms410_cave_b.hex"),
        (0x36CC0, "launch_control_v10_ms410_hard_compare.hex"),
    ):
        payload = next(edit["data"] for edit in launch_410["edits"] if edit["off"] == offset)
        artifact = (root / "engines" / "patcher" / artifact_name).read_text().strip().lower()
        assert payload == artifact.ljust(len(payload), "f")

    for patch_id, artifact_name, cave_offset in (
        ("ignition_cut_v10_ms410", "ignition_cut_v10_ms410_recovery.hex", 0x37000),
        ("ignition_cut_v10_ms411", "ignition_cut_v10_ms411_recovery.hex", 0x3B700),
        ("ignition_cut_v10_ms412", "ignition_cut_v10_ms412_recovery.hex", 0x3A500),
        ("ignition_cut_v11", "ignition_cut_v10_ms413_recovery.hex", 0x3A500),
        ("ignition_cut_v10_ms410", "ignition_cut_v10_ms410_guards.hex", 0x36D20),
        ("ignition_cut_v10_ms411", "ignition_cut_v10_ms411_guards.hex", 0x3BBE0),
        ("ignition_cut_v10_ms412", "ignition_cut_v10_ms412_guards.hex", 0x3A1A0),
        ("ignition_cut_v11", "ignition_cut_v10_ms413_guards.hex", 0x3A1A0),
        ("ignition_cut_v13", "ignition_cut_v13_ms413_control.hex", 0x3A600),
        ("ignition_cut_v13", "ignition_cut_v13_ms413_gate.hex", 0x39C70),
    ):
        cave = next(
            edit["data"].lower() for edit in patches[patch_id]["edits"]
            if edit["off"] == cave_offset
        )
        artifact = (
            root / "engines" / "patcher" / artifact_name
        ).read_text().strip().lower()
        assert cave.startswith(artifact)
        assert set(bytes.fromhex(cave[len(artifact):])) <= {0xFF}


def test_no_current_patch_owns_any_ms412_aif_byte():
    aif = (0x5D07, 0x5F8B)
    offenders = []
    for patch_id, patch in patch_ms41.load_patches().items():
        if patch.get("deprecated"):
            continue
        for start, end in patch_ms41._ranges(patch):
            if patch_ms41._overlap((start, end), aif):
                offenders.append((patch_id, start, end))
    assert offenders == []


@pytest.mark.parametrize(
    "variant,patch_id,heater_sites",
    [
        ("MS41.1", "ignition_cut_v11_ms411",
         (0x259E4, 0x26052, 0x267BE, 0x26AC0)),
        ("MS41.2", "ignition_cut_v11_ms412",
         (0x25AC2, 0x26130, 0x2689C, 0x26B9E)),
        ("MS41.3", "ignition_cut_v13",
         (0x25AC2, 0x26130, 0x2689C, 0x26B9E)),
    ],
)
def test_ignition_cut_guards_leave_o2_heater_diagnostics_untouched(
        variant, patch_id, heater_sites):
    stock = ref(variant)
    patched, _log = patch_ms41.build(stock, [patch_id], allow_deprecated=True)
    for site in heater_sites:
        assert patched[site:site + 4] == stock[site:site + 4]


def test_latest_switch_caves_follow_the_stock_sir_selector_order():
    patches = patch_ms41.load_patches()
    active_caves = {
        "ignition_cut_v24": bytes.fromhex(next(
            edit["data"]
            for edit in patches["ignition_cut_v24"]["edits"]
            if edit["off"] == 0x3A600
        )),
        "launch_control_v20": bytes.fromhex(next(
            edit["data"]
            for edit in patches["launch_control_v20"]["edits"]
            if edit["off"] == 0x39F80
        )),
        "launch_control_v20_ms412": bytes.fromhex(next(
            edit["data"]
            for edit in patches["launch_control_v20_ms412"]["edits"]
            if edit["off"] == 0x39F80
        )),
    }
    launch_reads = (
        bytes.fromhex("8a301090"),  # JB FD60.9 / pin 80
        bytes.fromhex("8a300b80"),  # JB FD60.8 / pin 81
        bytes.fromhex("8a300670"),  # JB FD60.7 / pin 82
    )

    for patch_id, cave in active_caves.items():
        sir_reads = (
            (
                bytes.fromhex("f3fa61fd69a2"),
                bytes.fromhex("f3fa61fd69a1"),
                bytes.fromhex("f3fa60fd67fa8000"),
            )
            if patch_id == "ignition_cut_v24"
            else launch_reads
        )
        offsets = [cave.find(read) for read in sir_reads]
        assert offsets == sorted(offsets), (patch_id, offsets)
        assert all(offset >= 0 for offset in offsets), (patch_id, offsets)
        assert all(cave.count(read) == 1 for read in sir_reads), patch_id

    ms413 = active_caves["launch_control_v20"]
    ms412 = active_caves["launch_control_v20_ms412"]
    assert len(ms413) == len(ms412)
    assert ms413 != ms412


def test_ms413_launch_uses_erased_tail_and_preserves_live_boost_table():
    patches = patch_ms41.load_patches()
    launch = patches["launch_control_v13"]
    expected_cals = {
        "LC_SW": 0x107E0,
        "LC_CUTTYPE": 0x107E1,
        "LC_CLUTCHPOL": 0x107E2,
        "LC_MAXRPM": 0x107E3,
        "LC_ARMSPEED": 0x107E4,
        "LC_MAXSPEED": 0x107E5,
        "LC_MINTPS": 0x107E6,
        "LC_HARDRPM": 0x107E7,
        "LC_HYST": 0x107E8,
        "LC_IPW": 0x107E9,
        "LC_FUEL_HYST_B": 0x107EB,
        "LC_FUEL_HYST_A": 0x107EC,
        "LC_IGN_ANGLE": 0x107ED,
    }
    assert launch["cave"]["cals"] == expected_cals

    stock = ref("MS41.3")
    assert stock[0x107E0:0x107EE] == b"\xFF" * 14
    boost_table = stock[0x1752C:0x1756C]
    patched, _log = patch_ms41.build(
        stock, ["ignition_cut_v13", "launch_control_v13"], allow_deprecated=True)
    assert patched[0x107E0:0x107EE] == b"\xFF" * 14
    assert patched[0x1752C:0x1756C] == boost_table


@pytest.mark.parametrize(
    "variant,patch_id,hyst_offset,ipw_offset",
    [
        ("MS41.0", "launch_control_v12_ms410", 0x17028, 0x17029),
        ("MS41.1", "launch_control_v12_ms411", 0x17718, 0x17719),
        ("MS41.2", "launch_control_v12_ms412", 0x17534, 0x17535),
        ("MS41.3", "launch_control_v13", 0x107E8, 0x107E9),
    ],
)
def test_launch_ignition_calibrations_use_erased_variant_specific_bytes(
        variant, patch_id, hyst_offset, ipw_offset):
    cals = patch_ms41.load_patches()[patch_id]["cave"]["cals"]
    assert cals["LC_HYST"] == hyst_offset
    assert cals["LC_IPW"] == ipw_offset
    assert ref(variant)[hyst_offset:ipw_offset + 2] == b"\xFF" * 3


def test_ms413_launch_relocation_changes_only_address_bearing_instructions():
    patches = patch_ms41.load_patches()
    current = bytes.fromhex(next(
        edit["data"]
        for edit in patches["launch_control_v5"]["edits"]
        if edit["off"] == 0x39D00
    ))
    legacy = bytes.fromhex(next(
        edit["data"]
        for edit in patches["launch_control_v4"]["edits"]
        if edit["off"] == 0x39D00
    ))
    expected = legacy
    for old, new in {
        "f3f82c35": "f3f8e047",
        "f3f82d35": "f3f8e147",
        "f3fa2e35": "f3fae247",
        "43f82f35": "43f8e347",
        "43f83035": "43f8e447",
        "43f83135": "43f8e547",
        "43f83235": "43f8e647",
    }.items():
        expected = expected.replace(bytes.fromhex(old), bytes.fromhex(new))

    assert current == expected
    assert bytes.fromhex("2d35") in current  # original JMPR opcode/displacement


def test_ignition_v7_is_anchored_only_at_the_six_channel_p1l_final_stage():
    patches = patch_ms41.load_patches()
    patch = patches["ignition_cut_v7"]
    cave = bytes.fromhex(next(
        edit["data"] for edit in patch["edits"] if edit["off"] == 0x39C70
    ))

    assert [edit["off"] for edit in patch["edits"]] == [
        0x3992A, 0x3998E, 0x39C70,
    ]
    assert patch["edits"][0]["expect"] == "65f204ff"   # andb P1L,RL1
    assert patch["edits"][1]["expect"] == "65f204ff"
    assert patch["edits"][0]["data"] == "da0370dc"     # calls 03:DC70
    assert patch["edits"][1]["data"] == "da0370dc"
    assert cave.count(bytes.fromhex("65f204ff")) == 1    # stock-only replay
    assert bytes.fromhex("efe2") not in cave             # no deprecated P3.14 write

    for variant in ("MS41.2", "MS41.3"):
        stock = ref(variant)
        assert stock[0x3992A:0x3992E] == bytes.fromhex("65f204ff")
        assert stock[0x3998E:0x39992] == bytes.fromhex("65f204ff")
        assert stock[0x6DB2:0x6DB8] == bytes.fromhex("7ebd7bb76f9f")
        assert stock[0x6DC4:0x6DCA] == bytes.fromhex("76ad5bb66d9b")

        # CC6 is configured as interrupt-only compare mode 0; the separate CC7
        # ISR releases the selected final stage by ORing its mask into P1L.
        assert stock[0x1016:0x101A] == bytes.fromhex("1aaa0c0f")
        assert stock[0x105C:0x1060] == bytes.fromhex("1aaac0f0")
        assert stock[0x399C2:0x399C6] == bytes.fromhex("73825efa")

        # Native startup leaves P1L high/off. The independent protection ISR
        # then watches exactly P1L.0..5 and forces each bit high when its own
        # FA62..FA67 down-counter expires: six physical ignition channels.
        assert stock[0x2C8A8:0x2C8AC] == bytes.fromhex("e682ff00")
        for bit in range(6):
            block = 0x38BCA + bit * 14
            assert stock[block:block + 4] == bytes(
                (0x8A, 0x82, 0x05, bit << 4)
            )
            assert stock[block + 4:block + 8] == bytes(
                (0x05, 0x8F, 0x62 + bit, 0xFA)
            )
            assert stock[block + 10:block + 12] == bytes(
                ((bit << 4) | 0x0F, 0x82)
            )


def test_latest_ms412_program_patches_recompute_enabled_program_checksum():
    out, _log = patch_ms41.build(
        ref("MS41.2"), ["ignition_cut_v33_ms412", "launch_control_v30_ms412"])
    status = checksum.checksum_status(out)
    assert status == {
        "boot": True, "program": True, "cal": True,
        "prog_disabled": False, "cal_disabled": False,
    }
    assert patch_ms41.validate_splices(
        patch_ms41.load_patches()["launch_control_v30_ms412"]) == []
    # V16 retains the native soft/fault selection; the former hook is stock.
    assert out[0x247D2:0x247D6] == ref("MS41.2")[0x247D2:0x247D6]


def test_latest_ms413_program_patches_recompute_all_checksums():
    out, _log = patch_ms41.build(
        ref("MS41.3clean"),
        ["alphan_failsafe", "ignition_cut_v33", "launch_control_v30"],
    )
    status = checksum.checksum_status(out)
    assert status["boot"] and status["program"] and status["cal"]
    assert status["prog_disabled"]


@pytest.mark.parametrize(
    "variant,patch_ids",
    [
        (
            "MS41.0",
            [
                "ignition_cut_v33_ms410",
                "launch_control_v30_ms410",
                "vanos_minrpm_v3_ms410",
            ],
        ),
        (
            "MS41.1",
            [
                "ignition_cut_v33_ms411",
                "launch_control_v30_ms411",
                "vanos_minrpm_v2_ms411",
            ],
        ),
    ],
)
def test_latest_older_firmware_feature_ports_compose_and_recompute_program(
        variant, patch_ids):
    out, _log = patch_ms41.build(ref(variant), patch_ids)
    status = checksum.checksum_status(out)
    baseline = checksum.checksum_status(ref(variant))
    assert status["boot"] and status["program"] and status["cal"]
    assert status["prog_disabled"] == baseline["prog_disabled"]
    for patch_id in patch_ids:
        assert patch_ms41.is_applied(out, patch_ms41.load_patches()[patch_id])


@pytest.mark.parametrize(
    "variant,old_ids,new_ids",
    [
        (
            "MS41.0",
            ["ignition_cut_v8_ms410", "launch_control_v6_ms410"],
            ["ignition_cut_v33_ms410", "launch_control_v30_ms410"],
        ),
        (
            "MS41.1",
            ["ignition_cut_v8_ms411", "launch_control_v6_ms411"],
            ["ignition_cut_v33_ms411", "launch_control_v30_ms411"],
        ),
        (
            "MS41.2",
            ["ignition_cut_v8_ms412", "launch_control_v6_ms412"],
            ["ignition_cut_v33_ms412", "launch_control_v30_ms412"],
        ),
        (
            "MS41.3",
            ["ignition_cut_v8", "launch_control_v6"],
            ["ignition_cut_v33", "launch_control_v30"],
        ),
    ],
)
def test_current_features_exact_upgrade_replaces_v8_v6(
        variant, old_ids, new_ids):
    patches = patch_ms41.load_patches()
    old_image, _ = patch_ms41.build(
        ref(variant), old_ids, allow_deprecated=True)
    upgraded, _ = patch_ms41.build(old_image, new_ids)

    assert all(patch_ms41.is_applied(upgraded, patches[patch_id])
               for patch_id in new_ids)
    assert all(not patch_ms41.is_applied(upgraded, patches[patch_id])
               for patch_id in old_ids)
    status = checksum.checksum_status(upgraded)
    assert status["boot"] and status["program"] and status["cal"]
