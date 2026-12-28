import os
import errno
import sys
import hashlib
import json
from datetime import datetime
from pathlib import Path
from dataclasses import asdict
from unittest.mock import Mock
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import backup_manager
from tests.conftest import ref


def _mgr(tmp_path, monkeypatch):
    backups = tmp_path / "backups"
    monkeypatch.setattr(backup_manager, "BACKUP_DIR", str(backups))
    monkeypatch.setattr(backup_manager, "INDEX_FILE", str(backups / "index.json"))
    return backup_manager.BackupManager()


def test_backup_dir_is_absolute_and_anchored_to_configured_data_root():
    assert os.path.isabs(backup_manager.BACKUP_DIR)
    install_dir = os.path.dirname(os.path.abspath(backup_manager.__file__))
    expected_root = os.environ.get("BIMMERSTEIN_DATA_DIR") or install_dir
    assert os.path.dirname(backup_manager.BACKUP_DIR) == expected_root


def test_catalog_display_converts_offset_dates_and_preserves_legacy_local_time():
    entry = backup_manager.BackupEntry("tune.bin", "Tune", "MS43", True, 65536,
                                      "2026-11-26T01:17:00Z")
    expected = datetime.fromisoformat("2026-11-26T01:17:00+00:00").astimezone()
    assert entry.display_date == expected.strftime("%Y-%m-%d  %H:%M")
    entry.date = "2026-11-25T17:17:00-08:00"
    assert entry.display_date == expected.strftime("%Y-%m-%d  %H:%M")
    entry.date = "2026-11-25T17:17:00"
    assert entry.display_date == "2026-11-25  17:17"
    entry.date = "2026-11-25"
    assert entry.display_date == "2026-11-25"


def test_add_data_full_rom_records_program_and_cal_variant(tmp_path, monkeypatch):
    mgr = _mgr(tmp_path, monkeypatch)
    data = ref("MS41.3")
    entry = mgr.add_data(data, "ms41_3_test.bin", source="ECU read")
    assert entry.program_variant == "MS41.3"
    assert entry.cal_variant == "MS41.3"
    assert entry.hybrid == ""
    assert entry.sha256 == hashlib.sha256(data).hexdigest()
    assert backup_manager.BackupManager().entries[0].sha256 == entry.sha256


def test_add_data_full_rom_ms41_1_records_program_and_cal_variant(tmp_path, monkeypatch):
    mgr = _mgr(tmp_path, monkeypatch)
    data = ref("MS41.1")
    entry = mgr.add_data(data, "ms41_1_test.bin", source="ECU read")
    assert entry.program_variant == "MS41.1"
    assert entry.cal_variant == "MS41.1"
    assert entry.hybrid == ""


def test_add_data_tune_leaves_program_fields_blank(tmp_path, monkeypatch):
    mgr = _mgr(tmp_path, monkeypatch)
    tune = ref("MS41.3")[0x14000:0x1A000]        # a 24KB cal partial, CPU/DS2 order
    entry = mgr.add_data(tune, "tune_test.bin", source="ECU read")
    assert entry.file_type == "Tune"
    assert entry.program_variant == ""
    assert entry.hybrid == ""


def test_add_data_eeprom_is_catalogued_separately(tmp_path, monkeypatch):
    mgr = _mgr(tmp_path, monkeypatch)
    entry = mgr.add_data(
        bytes(512),
        "ecu-eeprom.bin",
        source="ECU EEPROM Agent",
        variant="MS41.2",
    )

    assert entry.file_type == "EEPROM"
    assert entry.variant == "MS41.2"
    assert entry.source == "ECU EEPROM Agent"
    assert entry.program_variant == entry.cal_variant == entry.cal_id == ""


@pytest.mark.parametrize("variant", ("", "MS43"))
def test_2k_eeprom_uses_explicit_family_and_unknown_record_status(tmp_path, monkeypatch, variant):
    from engines.softbsl import eeprom_ram

    monkeypatch.setattr(eeprom_ram, "field_report", lambda *_:
                        pytest.fail("MS41 record decoder must not receive 2 KiB EEPROM"))
    manager = _mgr(tmp_path, monkeypatch)
    data = bytes(range(256)) * 8
    entry = manager.add_data(data, "eeprom.bin", source="ECU EEPROM read", variant=variant)
    assert entry.file_type == "EEPROM" and entry.variant == (variant or "Unknown")
    assert entry.cs_ok is None and entry.checksum_label == "UNKNOWN"
    assert entry.program_variant == entry.cal_variant == entry.cal_id == ""
    assert manager.read_data(entry.filename, entry.sha256) == data
    reloaded = backup_manager.BackupManager().exact_entry(entry.filename)
    assert asdict(reloaded) == asdict(entry)


def test_ms43_eeprom_provenance_tracks_content_after_move_and_replacement(tmp_path, monkeypatch):
    manager = _mgr(tmp_path, monkeypatch)
    entry = manager.add_data(bytes(2048), "eeprom.bin", variant="MS43", source="ECU EEPROM read")
    Path(entry.path).rename(tmp_path / "backups" / "moved.bin")
    manager.refresh()
    moved = manager.exact_entry("moved.bin")
    assert moved.variant == "MS43" and moved.source == "ECU EEPROM read"
    Path(moved.path).write_bytes(bytes([1]) + bytes(2047))
    manager.refresh()
    replaced = manager.exact_entry("moved.bin")
    assert replaced.file_type == "EEPROM" and replaced.variant == "Unknown"
    assert replaced.cs_ok is None and replaced.source == "imported"
    with pytest.raises(ValueError, match="identity changed"):
        manager.read_data(replaced.filename, entry.sha256)


def test_2k_eeprom_file_import_does_not_infer_ms43_family(tmp_path, monkeypatch):
    manager = _mgr(tmp_path, monkeypatch)
    source = tmp_path / "ms43-eeprom.bin"
    source.write_bytes(bytes(2048))
    entry = manager.add(str(source))
    assert entry.file_type == "EEPROM" and entry.variant == "Unknown"
    assert entry.cs_ok is None and entry.checksum_label == "UNKNOWN"


@pytest.mark.parametrize("family", ("MS42", "MS43"))
def test_retained_data_catalog_requires_family_provenance(tmp_path, monkeypatch, family):
    manager = _mgr(tmp_path, monkeypatch)
    data = bytes(range(256)) * 64
    entry = manager.add_data(data, "retained.bin", variant=family,
                             source="ECU retained data read")
    assert entry.file_type == "Retained Data" and entry.variant == family
    assert entry.cs_ok is None and entry.checksum_label == "UNKNOWN"
    assert entry.cal_id == entry.program_variant == entry.cal_variant == ""
    reloaded = backup_manager.BackupManager().exact_entry(entry.filename)
    assert asdict(reloaded) == asdict(entry)
    assert manager.read_data(entry.filename, entry.sha256) == data
    unlabelled = manager.add_data(data, "imported.bin")
    assert unlabelled.file_type == unlabelled.variant == "Unknown"
    Path(entry.path).write_bytes(bytes(16384))
    manager.refresh()
    assert manager.exact_entry(entry.filename).file_type == "Unknown"


@pytest.mark.parametrize("context_kind,expected", [
    ("valid", True), ("mismatch", False), ("missing", None), ("short", None),
])
def test_ms43_partial_checksum_context_persists_with_exact_image(
        tmp_path, monkeypatch, context_kind, expected):
    import ms42_ms43_image as images
    from tests.test_ms42_ms43_image import synthetic_image

    full, _ = images.correct_checksums(synthetic_image("MS43"), "MS43")
    partial = images.extract_calibration(full)
    context = bytearray(full[0x6FDB8:0x6FDE0])
    if context_kind == "mismatch":
        context[0] ^= 1
    elif context_kind == "missing":
        context = None
    elif context_kind == "short":
        context = context[:-1]
    manager = _mgr(tmp_path, monkeypatch)
    entry = manager.add_data(partial, "partial.bin", source="ECU RAM loader read",
                             checksum_context=context)

    assert entry.cs_ok is expected
    assert manager.read_data(entry.filename, entry.sha256) == partial
    manager.refresh()
    reloaded = backup_manager.BackupManager()
    assert reloaded.entries[0].cs_ok is expected
    assert reloaded.add_data(partial, "imported.bin").cs_ok is None
    changed = bytearray(partial)
    changed[-1] ^= 1  # Outside the synthetic checksum spans; context is now absent.
    Path(entry.path).write_bytes(changed)
    reloaded.refresh()
    assert reloaded.exact_entry(entry.filename).cs_ok is None


def test_old_index_entries_without_new_fields_load_cleanly(tmp_path, monkeypatch):
    """An index.json written before this schema change lacks program_variant/cal_variant/
    hybrid — loading it must not crash, and the new fields should default to ''."""
    backups = tmp_path / "backups"
    backups.mkdir()
    monkeypatch.setattr(backup_manager, "BACKUP_DIR", str(backups))
    index_path = backups / "index.json"
    monkeypatch.setattr(backup_manager, "INDEX_FILE", str(index_path))
    old_entry = {
        "filename": "old.bin", "file_type": "Full ROM", "variant": "MS41.3",
        "cs_ok": True, "size": 262144, "date": "2026-01-01T00:00:00", "notes": "",
        "ecu_id": "1406464", "vin": "", "cal_id": "12011110", "source": "imported",
    }
    (backups / "old.bin").write_bytes(b"\xFF" * 262144)
    import json
    with open(index_path, "w", encoding="utf-8") as f:
        json.dump([old_entry], f)

    mgr = backup_manager.BackupManager()
    assert len(mgr.entries) == 1
    assert mgr.entries[0].program_variant == ""
    assert mgr.entries[0].cal_variant == ""
    digest = hashlib.sha256(b"\xFF" * 262144).hexdigest()
    assert mgr.entries[0].sha256 == digest
    assert mgr.entries[0].folder == ""
    assert mgr.read_data("old.bin", digest) == b"\xFF" * 262144


@pytest.mark.parametrize("broken", [b'{"incomplete"', b'["not an object"]'])
def test_unreadable_index_is_not_replaced_or_treated_as_empty(
        tmp_path, monkeypatch, broken):
    backups = tmp_path / "backups"
    backups.mkdir()
    image = backups / "important.bin"
    image.write_bytes(b"important")
    index_path = backups / "index.json"
    index_path.write_bytes(broken)
    monkeypatch.setattr(backup_manager, "BACKUP_DIR", str(backups))
    monkeypatch.setattr(backup_manager, "INDEX_FILE", str(index_path))

    with pytest.raises(backup_manager.BackupIndexError, match="left unchanged"):
        backup_manager.BackupManager()

    assert index_path.read_bytes() == broken
    assert image.read_bytes() == b"important"


def test_catalog_exact_crud_is_content_checked_and_collision_safe(tmp_path, monkeypatch):
    mgr = _mgr(tmp_path, monkeypatch)
    first = mgr.add_data(bytes(512), "ecu.bin", notes="before", variant="MS41.2")
    second = mgr.add_data(bytes([1]) * 512, "ecu.bin", variant="MS41.2")
    third = mgr.add_data(bytes([2]) * 512, "ecu.bin", variant="MS41.2")

    assert len({first.filename, second.filename, third.filename}) == 3
    assert mgr.read_data(first.filename, first.sha256) == bytes(512)
    assert mgr.update_notes_exact(first.filename, first.sha256, "after").notes == "after"
    old_name = first.filename
    assert mgr.rename_exact(first.filename, first.sha256, "Daily baseline.bin").filename == \
        "Daily baseline.bin"
    assert not (tmp_path / "backups" / old_name).exists()
    assert mgr.read_data(first.filename, first.sha256) == bytes(512)
    assert not list((tmp_path / "backups").glob(".*.tmp"))

    with pytest.raises(ValueError, match="identity changed"):
        mgr.read_data(first.filename, "f" * 64)
    with pytest.raises(ValueError, match="filename"):
        mgr.exact_entry("../ecu.bin", first.sha256)
    with pytest.raises(ValueError, match="portable"):
        mgr.rename_exact(first.filename, first.sha256, "bad?.bin")
    with pytest.raises(ValueError, match="already exists"):
        mgr.rename_exact(first.filename, first.sha256, second.filename)

    mgr.remove_exact(first.filename, first.sha256)
    assert not (tmp_path / "backups" / first.filename).exists()
    assert [entry.filename for entry in backup_manager.BackupManager().entries] == [
        second.filename,
        third.filename,
    ]


@pytest.mark.parametrize("replacement", [b"replaced", b"replacement is longer"])
def test_delete_preserves_externally_replaced_image(tmp_path, monkeypatch, replacement):
    manager = _mgr(tmp_path, monkeypatch)
    entry = manager.add_data(b"original", "image.bin")
    image = Path(entry.path)
    index_before = Path(backup_manager.INDEX_FILE).read_bytes()
    image.write_bytes(replacement)

    with pytest.raises(ValueError, match="content check"):
        manager.remove_exact(entry.filename, entry.sha256)

    assert image.read_bytes() == replacement
    assert Path(backup_manager.INDEX_FILE).read_bytes() == index_before
    assert manager.entries == [entry]


@pytest.mark.parametrize("reference", ["matching", "different", "invalid", "missing"])
def test_refresh_recovers_old_ms43_partial_status_only_from_exact_valid_full(
        tmp_path, monkeypatch, reference):
    import ms42_ms43_image as images
    from tests.test_ms42_ms43_image import synthetic_image

    mgr = _mgr(tmp_path, monkeypatch)
    full, _ = images.correct_checksums(synthetic_image("MS43"), "MS43")
    partial = images.extract_calibration(full)
    entry = mgr.add_data(partial, "old-partial.bin", source="ECU RAM loader read")
    assert entry.cs_ok is None
    original = Path(entry.path).read_bytes()
    if reference != "missing":
        candidate = bytearray(full)
        if reference == "different":
            candidate[-1] ^= 1  # Same HW/SW and valid checksums, different calibration bytes.
        elif reference == "invalid":
            candidate[0x10080] ^= 1
        ref_entry = mgr.add_data(candidate, "reference.bin")
        if reference == "invalid":
            assert ref_entry.cs_ok is False
        else:
            assert ref_entry.cs_ok is True
    mgr.refresh()
    assert entry.cs_ok is (True if reference == "matching" else None)
    reloaded = backup_manager.BackupManager()
    assert reloaded.exact_entry(entry.filename).cs_ok is entry.cs_ok
    assert Path(entry.path).read_bytes() == original


def test_catalog_folders_move_images_on_disk(tmp_path, monkeypatch):
    mgr = _mgr(tmp_path, monkeypatch)
    first = mgr.add_data(bytes(512), "first.bin", variant="MS41.2")
    second = mgr.add_data(bytes([1]) * 512, "second.bin", variant="MS41.2")
    direct = mgr.add_data(
        bytes([2]) * 512, "direct.bin", variant="MS41.2", folder=" Direct imports ",
    )
    original_paths = {first.filename: first.path, second.filename: second.path}

    assert direct.folder == "Direct imports"
    assert "Direct imports" in mgr.folders
    mgr.remove_exact(direct.filename, direct.sha256)
    assert "Direct imports" in backup_manager.BackupManager().folders
    assert mgr.update_folder_exact(first.filename, first.sha256, " Track  cars ").folder == \
        "Track cars"
    mgr.update_folder_exact(second.filename, second.sha256, "Stock")
    assert mgr.rename_folder("Track cars", "Race day") == 1
    assert mgr.clear_folder("Race day") == 1
    assert mgr.exact_entry(first.filename, first.sha256).folder == ""
    assert mgr.exact_entry(second.filename, second.sha256).folder == "Stock"
    assert first.path == original_paths["first.bin"]
    assert Path(second.path) == tmp_path / "backups" / "Stock" / "second.bin"
    assert not Path(original_paths["second.bin"]).exists()
    assert Path(first.path).exists() and Path(second.path).exists()

    with pytest.raises(ValueError, match="reserved"):
        mgr.update_folder_exact(first.filename, first.sha256, "Unfiled")
    mgr.update_folder_exact(first.filename, first.sha256, "Other")
    with pytest.raises(ValueError, match="already exists"):
        mgr.rename_folder("Other", "stock")


def test_empty_catalog_folders_persist_until_removed(tmp_path, monkeypatch):
    mgr = _mgr(tmp_path, monkeypatch)
    entry = mgr.add_data(bytes(512), "library-folders.json", variant="MS41.2")

    assert mgr.create_folder(" Track  cars ") == "Track cars"
    assert backup_manager.BackupManager().folders == ["Track cars"]
    assert mgr.read_data(entry.filename, entry.sha256) == bytes(512)

    mgr.update_folder_exact(entry.filename, entry.sha256, "Track cars")
    mgr.remove_exact(entry.filename, entry.sha256)
    assert backup_manager.BackupManager().folders == ["Track cars"]

    assert mgr.rename_folder("Track cars", "Race day") == 1
    assert backup_manager.BackupManager().folders == ["Race day"]
    assert mgr.clear_folder("Race day") == 1
    assert backup_manager.BackupManager().folders == []


def test_first_import_cannot_replace_catalog_index(tmp_path, monkeypatch):
    mgr = _mgr(tmp_path, monkeypatch)
    data = bytes(512)

    entry = mgr.add_data(data, "index.json", variant="MS41.2")

    assert entry.filename != "index.json"
    assert mgr.read_data(entry.filename, entry.sha256) == data
    reloaded = backup_manager.BackupManager()
    assert reloaded.read_data(entry.filename, entry.sha256) == data


def test_two_catalogues_preserve_each_others_changes(tmp_path, monkeypatch):
    first = _mgr(tmp_path, monkeypatch)
    second = backup_manager.BackupManager()
    capture = first.add_data(b"first", "capture.bin", notes="keep", source="ECU read")
    other = second.add_data(b"second", "capture.bin", notes="also keep")
    assert (capture.notes, capture.source) == ("keep", "ECU read")
    second.update_notes_exact(capture.filename, capture.sha256, "updated")
    assert first.rename_exact(capture.filename, capture.sha256, "renamed.bin") is capture
    assert capture.notes == "updated" and capture.source == "ECU read"
    second.refresh()
    assert [entry.filename for entry in second.entries] == ["renamed.bin", other.filename]
    assert second.read_data(capture.filename, capture.sha256) == b"first"
    assert second.exact_entry(other.filename).notes == "also keep"


def test_existing_read_only_catalogue_without_lock_file_can_be_browsed(tmp_path, monkeypatch):
    manager = _mgr(tmp_path, monkeypatch)
    capture = manager.add_data(b"original", "capture.bin", notes="keep")
    index = Path(backup_manager.INDEX_FILE)
    (index.parent / ".catalog.lock").unlink()
    before = index.read_bytes()

    def readonly(path, mode, *args, **kwargs):
        if Path(path).name == ".catalog.lock":
            raise PermissionError(errno.EACCES, "read-only catalogue")
        return open(path, mode, *args, **kwargs)

    monkeypatch.setattr(backup_manager, "open", readonly, raising=False)
    reader = backup_manager.BackupManager()
    assert reader.exact_entry(capture.filename).notes == "keep"
    assert reader.read_data(capture.filename, capture.sha256) == b"original"
    with pytest.raises(PermissionError):
        reader.update_notes_exact(capture.filename, capture.sha256, "change")
    assert index.read_bytes() == before


def test_older_catalogued_bins_in_ms42_ms43_remain_accessible(tmp_path, monkeypatch):
    manager = _mgr(tmp_path, monkeypatch)
    capture = manager.add_data(b"original", "capture.bin", notes="keep")
    index = Path(backup_manager.INDEX_FILE)
    folder = index.parent / "ms42_ms43" / "User folder"
    folder.mkdir(parents=True)
    Path(capture.path).rename(folder / "capture.bin")
    (folder / "uncatalogued.bin").write_bytes(b"private")
    old_path = "ms42_ms43/User folder/capture.bin"
    row = {**asdict(capture), "filename": old_path, "folder": "ms42_ms43/User folder"}
    index.write_text(json.dumps({"version": 2, "entries": [row]}))
    manager.refresh()
    assert manager.folders == []
    assert [asdict(entry) for entry in manager.entries] == [row]
    assert manager.read_data(old_path, capture.sha256) == b"original"
    with pytest.raises(ValueError, match="reserved"):
        manager.add_data(b"new", "new.bin", folder="ms42_ms43/User folder")
    moved = manager.update_folder_exact(old_path, capture.sha256, "")
    assert moved.filename == "capture.bin" and moved.notes == "keep"


def test_failed_index_commit_recovers_exact_image_and_metadata(tmp_path, monkeypatch):
    mgr = _mgr(tmp_path, monkeypatch)
    original = mgr.add_data(b"existing", "existing.bin")
    index = tmp_path / "backups" / "index.json"
    original_index = index.read_bytes()
    replace = os.replace

    def fail_index(source, destination):
        if os.fspath(destination) == str(index):
            raise PermissionError("index locked")
        return replace(source, destination)

    monkeypatch.setattr(os, "replace", fail_index)
    image = tmp_path / "backups" / "Recovery" / "capture.bin"
    with pytest.raises(backup_manager.BackupIndexError) as failure:
        mgr.add_data(
            bytes(512), image.name, notes="durable original", source="ECU EEPROM Agent",
            variant="MS41.2", ecu_id="test ECU", vin="test VIN", folder="Recovery",
        )
    expected = asdict(mgr.entries[-1])
    assert str(image) in str(failure.value)
    assert isinstance(failure.value.__cause__, PermissionError)
    assert image.read_bytes() == bytes(512)
    pending, = (index.parent / ".pending").glob("*.json")
    assert json.loads(pending.read_text()) == expected
    assert index.read_bytes() == original_index

    with pytest.raises(backup_manager.BackupIndexError, match="restart to retry"):
        backup_manager.BackupManager()
    assert pending.exists() and image.read_bytes() == bytes(512)
    assert index.read_bytes() == original_index

    monkeypatch.setattr(os, "replace", replace)
    reloaded = backup_manager.BackupManager()
    assert [asdict(entry) for entry in reloaded.entries] == [asdict(original), expected]
    assert reloaded.folders == ["Recovery"]
    assert reloaded.read_data(expected["filename"], expected["sha256"]) == bytes(512)
    assert not pending.exists()
    assert len(backup_manager.BackupManager().entries) == 2


@pytest.mark.parametrize("damage", ["malformed", "image_changed", "path_escape", "index_corrupt"])
def test_pending_recovery_does_not_guess_or_replace_corrupt_data(tmp_path, monkeypatch, damage):
    mgr = _mgr(tmp_path, monkeypatch)
    entry = mgr.add_data(b"original", "capture.bin", notes="original notes")
    index = tmp_path / "backups" / "index.json"
    pending = index.parent / ".pending" / "interrupted.json"
    metadata = asdict(entry)
    index.write_text("[]")
    if damage == "path_escape":
        metadata["filename"] = "../capture.bin"
    pending.write_text("{" if damage == "malformed" else json.dumps(metadata))
    if damage == "image_changed":
        (index.parent / entry.filename).write_bytes(b"modified")
    if damage == "index_corrupt":
        index.write_text("{")
    before = index.read_bytes(), pending.read_bytes()

    with pytest.raises(backup_manager.BackupIndexError):
        backup_manager.BackupManager()

    assert (index.read_bytes(), pending.read_bytes()) == before


@pytest.mark.parametrize("deleted", [False, True])
def test_stale_pending_record_preserves_newer_index_or_deleted_image(tmp_path, monkeypatch, deleted):
    mgr = _mgr(tmp_path, monkeypatch)
    entry = mgr.add_data(b"original", "capture.bin", notes="old notes")
    pending = tmp_path / "backups" / ".pending" / "stale.json"
    pending.write_text(json.dumps(asdict(entry)))
    if deleted:
        mgr.remove_exact(entry.filename, entry.sha256)
    else:
        mgr.update_notes(entry, "new notes")

    reloaded = backup_manager.BackupManager()

    assert not pending.exists()
    assert [entry.notes for entry in reloaded.entries] == ([] if deleted else ["new notes"])


def test_pending_metadata_must_be_saved_before_publishing_image(tmp_path, monkeypatch):
    mgr = _mgr(tmp_path, monkeypatch)

    def fail_metadata(*args):
        raise PermissionError("storage unavailable")

    monkeypatch.setattr(mgr, "_write_json", fail_metadata)
    with pytest.raises(PermissionError):
        mgr.add_data(b"original", "capture.bin")
    assert not (tmp_path / "backups" / "capture.bin").exists()
    assert mgr.entries == []


def test_pending_directory_name_is_reserved_for_import_and_rename(tmp_path, monkeypatch):
    mgr = _mgr(tmp_path, monkeypatch)
    entry = mgr.add_data(b"original", ".pending")
    assert entry.filename != ".pending"
    assert mgr.read_data(entry.filename, entry.sha256) == b"original"
    with pytest.raises(ValueError, match="portable"):
        mgr.rename_exact(entry.filename, entry.sha256, ".pending")


def test_retry_after_failed_image_publication_keeps_pending_identities_separate(tmp_path, monkeypatch):
    mgr = _mgr(tmp_path, monkeypatch)
    replace = os.replace
    first_image = tmp_path / "backups" / "capture.bin"
    index = first_image.parent / "index.json"

    def fail_publication_or_index(source, destination):
        if os.fspath(destination) in (str(first_image), str(index)):
            raise PermissionError("storage unavailable")
        return replace(source, destination)

    monkeypatch.setattr(backup_manager, "_move_file", fail_publication_or_index)
    monkeypatch.setattr(os, "replace", fail_publication_or_index)
    with pytest.raises(PermissionError):
        mgr.add_data(b"first capture", first_image.name)
    with pytest.raises(backup_manager.BackupIndexError):
        mgr.add_data(b"second capture", first_image.name)

    monkeypatch.setattr(os, "replace", replace)
    reloaded = backup_manager.BackupManager()
    entry, = reloaded.entries
    assert reloaded.read_data(entry.filename, entry.sha256) == b"second capture"
    assert not first_image.exists()
    assert not list((first_image.parent / ".pending").glob("*.json"))


def test_rename_cannot_reuse_an_unresolved_pending_filename(tmp_path, monkeypatch):
    mgr = _mgr(tmp_path, monkeypatch)
    entry = mgr.add_data(b"stable", "stable.bin")
    replace = os.replace
    failed_image = tmp_path / "backups" / "capture.bin"

    def fail_image_publication(source, destination):
        if os.fspath(destination) == str(failed_image):
            raise PermissionError("image unavailable")
        return replace(source, destination)

    monkeypatch.setattr(backup_manager, "_move_file", fail_image_publication)
    with pytest.raises(PermissionError):
        mgr.add_data(b"different capture", failed_image.name)
    assert mgr.rename_exact(entry.filename, entry.sha256, entry.filename) is entry
    with pytest.raises(ValueError, match="already exists"):
        mgr.rename_exact(entry.filename, entry.sha256, failed_image.name)
    reloaded = backup_manager.BackupManager()
    assert reloaded.read_data(entry.filename, entry.sha256) == b"stable"


@pytest.mark.parametrize("interruption", ["none", "move", "index"])
def test_legacy_folder_migration_retries_and_preserves_metadata(tmp_path, monkeypatch, interruption):
    mgr = _mgr(tmp_path, monkeypatch)
    first = mgr.add_data(bytes(512), "first.bin", notes="original", source="ECU read", variant="MS41.2")
    second = mgr.add_data(bytes([1]) * 512, "second.bin", notes="second")
    rows = [asdict(first), asdict(second)]
    for row in rows:
        row["folder"] = "Road / Baselines"
    index = tmp_path / "backups" / "index.json"
    index.write_text(json.dumps(rows))
    (tmp_path / "library-folders.json").write_text(json.dumps(["Road / Baselines", "Empty?", "CON"]))
    rename, replace = os.rename, os.replace

    def fail_move(source, destination):
        if str(source).endswith("second.bin"):
            raise PermissionError("interrupted move")
        return rename(source, destination)

    def fail_index(source, destination):
        if str(destination) == str(index):
            raise PermissionError("interrupted index")
        return replace(source, destination)

    if interruption != "none":
        monkeypatch.setattr(os, "rename" if interruption == "move" else "replace",
                            fail_move if interruption == "move" else fail_index)
        with pytest.raises(backup_manager.BackupIndexError, match="migration"):
            backup_manager.BackupManager()
        assert (index.parent / ".folder-migration.json").exists()
        monkeypatch.setattr(os, "rename", rename)
        monkeypatch.setattr(os, "replace", replace)
    migrated = backup_manager.BackupManager()
    assert (index.parent / "Empty_").is_dir()
    assert (index.parent / "_CON").is_dir()
    for old, entry in zip(rows, migrated.entries):
        assert entry.filename == "Road/Baselines/" + old["filename"]
        assert entry.notes == old["notes"] and entry.source == old["source"]
        assert entry.sha256 == old["sha256"] and entry.variant == old["variant"]
        assert not (index.parent / old["filename"]).exists()
        assert len(migrated.read_data(entry.filename, entry.sha256)) == 512
    assert json.loads(index.read_text())["version"] == 2
    assert not (index.parent / ".folder-migration.json").exists()
    assert [asdict(entry) for entry in backup_manager.BackupManager().entries] == [
        asdict(entry) for entry in migrated.entries]


def test_external_move_discovery_edits_and_empty_folders(tmp_path, monkeypatch):
    mgr = _mgr(tmp_path, monkeypatch)
    entry = mgr.add_data(bytes(512), "original.bin", notes="keep", source="ECU read", variant="MS41.2")
    directory = tmp_path / "backups" / "External  folder" / "Nested"
    directory.mkdir(parents=True)
    Path(entry.path).rename(directory / "renamed.BIN")
    (directory / "new.bin").write_bytes(bytes([2]) * 512)
    (directory / "Empty").mkdir()
    (directory / "readme.txt").write_text("not a bin")
    mgr = backup_manager.BackupManager()
    moved = next(e for e in mgr.entries if e.notes == "keep")
    assert moved.filename == "External  folder/Nested/renamed.BIN"
    assert moved.folder == "External  folder/Nested" and moved.source == "ECU read"
    assert moved.variant == "MS41.2"
    assert "External  folder/Nested/Empty" in mgr.folders
    assert len(mgr.entries) == 2
    old_hash = moved.sha256
    Path(moved.path).write_bytes(bytes([3]) * 512)
    mgr.refresh()
    edited = mgr.exact_entry(moved.filename)
    assert edited.sha256 != old_hash and edited.source == "imported"
    assert edited.variant == "Unknown"
    with pytest.raises(ValueError, match="identity changed"):
        mgr.read_data(moved.filename, old_hash)
    assert backup_manager.BackupManager().exact_entry(edited.filename).sha256 == edited.sha256
    Path(edited.path).unlink()
    mgr.refresh()
    assert len(mgr.entries) == 1
    Path(edited.path).write_bytes(bytes(512))
    restored = backup_manager.BackupManager().exact_entry(edited.filename)
    assert restored.notes == "keep" and restored.source == "ECU read"


def test_duplicates_are_addressed_by_relative_path_and_do_not_steal_notes(tmp_path, monkeypatch):
    mgr = _mgr(tmp_path, monkeypatch)
    first = mgr.add_data(bytes(512), "same.bin", folder="A", notes="first")
    second = mgr.add_data(bytes(512), "same.bin", folder="B", notes="second")
    assert first.filename == "A/same.bin" and second.filename == "B/same.bin"
    original_second = Path(second.path)
    mgr.update_folder_exact(first.filename, first.sha256, "B")
    assert first.filename != second.filename and original_second.read_bytes() == bytes(512)
    Path(first.path).rename(tmp_path / "backups" / "external1.bin")
    Path(second.path).rename(tmp_path / "backups" / "external2.bin")
    mgr.refresh()
    assert len(mgr.entries) == 2 and all(not entry.notes for entry in mgr.entries)
    rows = json.loads(Path(backup_manager.INDEX_FILE).read_text())["entries"]
    assert {row["notes"] for row in rows} >= {"first", "second"}
    mgr.remove_exact("external1.bin", first.sha256)
    assert (tmp_path / "backups" / "external2.bin").exists()


def test_migration_collision_does_not_overwrite_existing_file(tmp_path, monkeypatch):
    mgr = _mgr(tmp_path, monkeypatch)
    entry = mgr.add_data(bytes(512), "same.bin", notes="legacy")
    row = asdict(entry)
    row["folder"] = "Stock"
    Path(backup_manager.INDEX_FILE).write_text(json.dumps([row]))
    folder = tmp_path / "backups" / "Stock"
    folder.mkdir()
    (folder / "same.bin").write_bytes(bytes([1]) * 512)
    migrated = backup_manager.BackupManager()
    assert len(migrated.entries) == 2
    legacy = next(e for e in migrated.entries if e.notes == "legacy")
    assert legacy.filename != "Stock/same.bin"
    assert migrated.read_data(legacy.filename, legacy.sha256) == bytes(512)
    assert (folder / "same.bin").read_bytes() == bytes([1]) * 512


@pytest.mark.parametrize("operation", ["move", "rename_folder"])
def test_folder_operations_roll_back_when_index_write_fails(tmp_path, monkeypatch, operation):
    mgr = _mgr(tmp_path, monkeypatch)
    entry = mgr.add_data(bytes(512), "original.bin", folder="A/Child", notes="keep")
    mgr.refresh()
    before = asdict(entry)
    original_save = mgr._save

    def fail():
        raise PermissionError("index locked")

    monkeypatch.setattr(mgr, "_save", fail)
    with pytest.raises(PermissionError):
        if operation == "move":
            mgr.update_folder_exact(entry.filename, entry.sha256, "B")
        else:
            mgr.rename_folder("A", "B")
    assert asdict(entry) == before and Path(entry.path).read_bytes() == bytes(512)
    monkeypatch.setattr(mgr, "_save", original_save)
    assert mgr.rename_folder("A", "C") == 1
    assert entry.filename == "C/Child/original.bin"
    assert mgr.read_data(entry.filename, entry.sha256) == bytes(512)


def test_failed_notes_save_does_not_leak_into_later_catalogue_changes(tmp_path, monkeypatch):
    mgr = _mgr(tmp_path, monkeypatch)
    entry = mgr.add_data(bytes(512), "original.bin", notes="keep")
    before = Path(backup_manager.INDEX_FILE).read_bytes()

    with monkeypatch.context() as patch:
        def fail(*args):
            raise PermissionError("index locked")

        patch.setattr(mgr, "_write_json", fail)
        with pytest.raises(PermissionError, match="index locked"):
            mgr.update_notes_exact(entry.filename, entry.sha256, "rejected edit")

    assert entry.notes == "keep"
    assert Path(backup_manager.INDEX_FILE).read_bytes() == before
    mgr.add_data(bytes([1]) * 512, "another.bin")
    restored = backup_manager.BackupManager()
    assert restored.exact_entry(entry.filename, entry.sha256).notes == "keep"
    mgr.update_notes_exact(entry.filename, entry.sha256, "retry accepted")
    restored.refresh()
    assert restored.exact_entry(entry.filename, entry.sha256).notes == "retry accepted"


@pytest.mark.parametrize("folder", ["../escape", "/absolute", "bad?", "CON", ".pending", "bsl",
                                    "ms42_ms43/journals", ".catalog.lock", "a/../b"])
def test_real_folder_names_cannot_escape_or_use_reserved_storage(tmp_path, monkeypatch, folder):
    mgr = _mgr(tmp_path, monkeypatch)
    with pytest.raises(ValueError):
        mgr.create_folder(folder)


def test_scan_ignores_recovery_storage_and_does_not_prune_on_scan_error(tmp_path, monkeypatch):
    mgr = _mgr(tmp_path, monkeypatch)
    entry = mgr.add_data(bytes(512), "original.bin")
    root = tmp_path / "backups"
    for name in (".pending", "bsl", "native_fast", "transmission", "ms42_ms43"):
        (root / name).mkdir(exist_ok=True)
        (root / name / "private.bin").write_bytes(bytes(512))
    mgr.refresh()
    assert mgr.entries == [entry] and mgr.folders == []
    with pytest.raises(ValueError, match="reserved"):
        mgr.rename_folder("ms42_ms43", "moved")
    before = Path(backup_manager.INDEX_FILE).read_bytes()

    def fail_walk(*args, **kwargs):
        kwargs["onerror"](PermissionError("scan unavailable"))
        yield

    monkeypatch.setattr(os, "walk", fail_walk)
    with pytest.raises(PermissionError):
        mgr.refresh()
    assert Path(backup_manager.INDEX_FILE).read_bytes() == before and mgr.entries == [entry]


def test_refresh_retries_failed_metadata_commit(tmp_path, monkeypatch):
    mgr = _mgr(tmp_path, monkeypatch)
    entry = mgr.add_data(bytes(512), "original.bin", notes="keep")
    Path(entry.path).rename(tmp_path / "backups" / "moved.bin")
    write = mgr._write_json
    monkeypatch.setattr(mgr, "_write_json", lambda *args: (_ for _ in ()).throw(PermissionError("locked")))
    with pytest.raises(PermissionError):
        mgr.refresh()
    monkeypatch.setattr(mgr, "_write_json", write)
    mgr.refresh()
    rows = json.loads(Path(backup_manager.INDEX_FILE).read_text())["entries"]
    assert rows[0]["filename"] == "moved.bin" and rows[0]["notes"] == "keep"


def test_concurrent_file_creation_is_never_overwritten(tmp_path, monkeypatch):
    mgr = _mgr(tmp_path, monkeypatch)
    move = backup_manager._move_file

    def another_writer(source, destination):
        Path(destination).write_bytes(b"external")
        move(source, destination)

    monkeypatch.setattr(backup_manager, "_move_file", another_writer)
    with pytest.raises(FileExistsError):
        mgr.add_data(b"capture", "race.bin")
    assert (tmp_path / "backups" / "race.bin").read_bytes() == b"external"
    assert not list((tmp_path / "backups" / ".pending").glob("*.json"))
    entry, = backup_manager.BackupManager().entries
    assert entry.source == "imported"
    assert entry.sha256 == hashlib.sha256(b"external").hexdigest()


@pytest.mark.parametrize("failure", [None, "collision", "copy", "fsync"])
def test_move_when_filesystem_denies_hardlinks(tmp_path, monkeypatch, failure):
    source, destination = tmp_path / "source.bin", tmp_path / "destination.bin"
    source.write_bytes(b"original capture")
    restricted_os = Mock(wraps=os)
    restricted_os.name = "posix"
    restricted_os.link.side_effect = PermissionError(errno.EACCES, "Permission denied")
    monkeypatch.setattr(backup_manager, "os", restricted_os)

    def fail_copy(reader, writer):
        writer.write(reader.read(3))
        raise OSError("copy interrupted")

    if failure == "collision":
        destination.write_bytes(b"another capture")
    elif failure == "copy":
        monkeypatch.setattr(backup_manager.shutil, "copyfileobj", fail_copy)
    elif failure == "fsync":
        restricted_os.fsync.side_effect = OSError("flush interrupted")
    if failure:
        with pytest.raises(FileExistsError if failure == "collision" else OSError):
            backup_manager._move_file(str(source), str(destination))
        assert source.read_bytes() == b"original capture"
        if failure == "collision":
            assert destination.read_bytes() == b"another capture"
        else:
            assert not destination.exists()
    else:
        backup_manager._move_file(str(source), str(destination))
        assert destination.read_bytes() == b"original capture"
        assert not source.exists()
    restricted_os.link.assert_called_once()


def test_library_retries_denied_folder_migration_and_can_save_patch(tmp_path, monkeypatch):
    mgr = _mgr(tmp_path, monkeypatch)
    entry = mgr.add_data(bytes(512), "recovered.bin", notes="keep", source="ECU read")
    legacy = asdict(entry)
    legacy["folder"] = "test"
    index = Path(backup_manager.INDEX_FILE)
    index.write_text(json.dumps([legacy]))
    move = backup_manager._move_file
    denied = PermissionError(errno.EACCES, "Permission denied")
    monkeypatch.setattr(backup_manager, "_move_file", Mock(side_effect=denied))
    with pytest.raises(backup_manager.BackupIndexError, match="Folder migration"):
        backup_manager.BackupManager()
    journal = index.parent / ".folder-migration.json"
    assert journal.exists() and Path(entry.path).read_bytes() == bytes(512)

    monkeypatch.setattr(backup_manager, "_move_file", move)
    restricted_os = Mock(wraps=os)
    restricted_os.name = "posix"
    restricted_os.link.side_effect = denied
    monkeypatch.setattr(backup_manager, "os", restricted_os)
    migrated = backup_manager.BackupManager()
    recovered, = migrated.entries
    assert asdict(recovered) == {**legacy, "filename": "test/recovered.bin"}
    assert migrated.read_data(recovered.filename, recovered.sha256) == bytes(512)
    assert not Path(entry.path).exists() and not journal.exists()
    patched = migrated.add_data(bytes([1]) * 512, "patched.bin", source="patched")
    migrated.update_folder_exact(patched.filename, patched.sha256, "test")
    migrated.rename_exact(patched.filename, patched.sha256, "renamed.bin")
    reloaded = backup_manager.BackupManager()
    assert reloaded.read_data(patched.filename, patched.sha256) == bytes([1]) * 512
    assert reloaded.exact_entry(patched.filename).source == "patched"
