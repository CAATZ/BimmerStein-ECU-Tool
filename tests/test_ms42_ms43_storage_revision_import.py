"""Raw imports select a proven storage layout without contacting an ECU."""

import pytest
from PyQt5.QtWidgets import QInputDialog

from tests.test_ms42_ms43_desktop import connect, window as window
from tests.test_ms42_ms43_storage_edit_native import journal, slot
from tests.test_ms42_ms43_storage_inspection import put_record


@pytest.mark.parametrize("family", ("MS42", "MS43"))
def test_library_compare_uses_archive_revision_and_preserves_every_raw_difference(window, monkeypatch, family):
    from eeprom_editor import EepromComparisonDialog
    from ms42_ms43_storage_edit import compare_library_storage, edit_storage
    from tests.test_ms42_ms43_storage_editor_ui import storage_snapshot

    before = storage_snapshot(family)
    after = edit_storage(before, {0x114 if family == "MS42" else 0x280: 21})
    entries = [window._ms42_ms43_catalog_storage(item, "ECU storage read") for item in (before, after)]
    assert all(entry.cal_id == before["software_id"] for entry in entries)
    monkeypatch.setattr(window, "_selected_backups", lambda: entries)
    displayed = []

    def inspect_dialog(dialog):
        displayed.extend(dialog.table.item(row, 0).text() for row in range(dialog.table.rowCount()))
        assert dialog.windowTitle() == "Storage comparison"

    monkeypatch.setattr(EepromComparisonDialog, "exec_", inspect_dialog)
    window._on_backup_compare()
    assert "Record check" in displayed
    count = sum(a != b for a, b in zip(before["data"], after["data"]))
    assert displayed.count("Raw byte") == count < len(displayed)
    if family == "MS43":
        # Several revisions share this EEPROM binding. Size or filename is insufficient.
        result = compare_library_storage(before["data"], after["data"])
        assert result["layout"] is None
        assert all(row["group"] == "Raw byte" for row in result["changes"])


def eeprom(binding):
    data = bytearray(b"\xFF" * 2048)
    put_record(data, 0x32, binding)
    return bytes(data)


@pytest.mark.parametrize("revision", ["430069", "43X001"])
def test_library_compare_shared_binding_uses_recorded_revision_and_exact_raw_values(revision):
    from ms42_ms43_storage_edit import compare_library_storage, edit_storage
    from tests.test_ms42_ms43_storage_editor_ui import storage_snapshot

    original = dict(storage_snapshot(), software_id=revision)
    before = original["data"]
    edited = edit_storage(original, {0x280: 21})["data"]
    report = compare_library_storage(before, edited, "MS43", "MS43", revision, revision)
    assert report["layout"] == f"MS43 {revision} eeprom"
    check = next(row for row in report["changes"] if row["group"] == "Record check")
    assert check["before_valid"] and check["after_valid"]
    for row in report["changes"]:
        if row["group"] != "Raw byte":
            assert row["before_raw"] == before[row["before_offset"]:row["before_offset"] + row["length"]].hex(" ").upper()
            assert row["after_raw"] == edited[row["offset"]:row["offset"] + row["length"]].hex(" ").upper()
    other_revision = "430069" if revision == "43X001" else "43X001"
    mixed = compare_library_storage(before, edited, "MS43", "MS43", revision, other_revision)
    assert mixed["layout"] is None
    assert all(row["group"] == "Raw byte" for row in mixed["changes"])


@pytest.mark.parametrize("software,binding", [
    ("430037", b"43153010"), ("430055", b"43241010"),
    ("430064", b"43270010"), ("430065", b"43271T10"),
    ("430066", b"43281010"), ("430066", b"43283010"),
    ("0110C6", b"6577225107"), ("0110C7", b"6577225108"),
    ("0110CA", b"6577225109"),
])
def test_unambiguous_native_binding_identifies_offline_raw_backup(window, monkeypatch, software, binding):
    family, kind = ("MS42", "retained") if software.startswith("01") else ("MS43", "eeprom")
    data = journal(((0, slot(10, descriptor=binding)),)) if family == "MS42" else eeprom(binding)
    monkeypatch.setattr(QInputDialog, "getItem", lambda *a: pytest.fail("Binding is unambiguous"))
    monkeypatch.setattr(window, "_run_task", lambda *a, **k: pytest.fail("Import must stay offline"))
    window._ms42_ms43_load_storage_bytes(data, "Raw backup", family=family, kind=kind)
    loaded = window._ms42_ms43_storage_snapshot
    assert loaded["software_id"] == software and loaded["data"] == data
    assert window._ms42_ms43_storage_layout.currentText().endswith(software)
    assert not window._ms42_ms43_storage_write.isEnabled()


@pytest.mark.parametrize("chosen", ["430069", "43X001"])
def test_shared_binding_requires_a_revision_choice(window, monkeypatch, chosen):
    data = eeprom(b"43290010")
    def choose(_owner, _title, _prompt, choices, _index, editable):
        assert choices == ["430069", "43X001"] and not editable
        return chosen, True
    monkeypatch.setattr(QInputDialog, "getItem", choose)
    window._ms42_ms43_load_storage_bytes(data, "Raw backup", family="MS43", kind="eeprom")
    assert window._ms42_ms43_storage_snapshot["software_id"] == chosen
    assert window._ms42_ms43_storage_snapshot["data"] == data


def test_cancelled_revision_choice_preserves_loaded_backup(window, monkeypatch):
    window._ms42_ms43_load_storage_bytes(eeprom(b"43241010"), "Original", family="MS43", kind="eeprom")
    original = dict(window._ms42_ms43_storage_snapshot)
    monkeypatch.setattr(QInputDialog, "getItem", lambda *a: ("", False))
    window._ms42_ms43_load_storage_bytes(eeprom(b"43290010"), "Other", family="MS43", kind="eeprom")
    assert window._ms42_ms43_storage_snapshot == original


def test_invalid_binding_check_is_not_used_to_guess_firmware(window, monkeypatch):
    data = bytearray(eeprom(b"43241010"))
    data[0x3A] ^= 1
    def choose(_owner, _title, _prompt, choices, _index, _editable):
        assert len(choices) == 7
        return "430055", True
    monkeypatch.setattr(QInputDialog, "getItem", choose)
    window._ms42_ms43_load_storage_bytes(data, "Damaged backup", family="MS43", kind="eeprom")
    assert window._ms42_ms43_storage_snapshot["data"] == bytes(data)


def test_bins_reopens_shared_binding_with_archived_revision(window, monkeypatch):
    from ms42_ms43_storage import make_snapshot

    connect(window, "MS43")
    data = eeprom(b"43290010")
    snapshot = make_snapshot("MS43", "eeprom", data, software_id="430069")
    entry = window._ms42_ms43_catalog_storage(snapshot, "ECU storage read")
    window._ecu_cal_id = "43X001"
    monkeypatch.setattr(window, "_selected_backup", lambda: entry)
    monkeypatch.setattr(QInputDialog, "getItem", lambda *a: pytest.fail("Already recorded"))
    window._on_backup_open_eeprom()
    assert window._ms42_ms43_storage_snapshot["software_id"] == "430069"
    assert window._ms42_ms43_storage_snapshot["data"] == data


def test_connected_import_uses_existing_ecu_context_without_another_query(window, monkeypatch):
    ecu = connect(window, "MS43")
    window._ecu_cal_id = "43X001"
    ecu.read_memory = lambda *a, **k: pytest.fail("No extra ECU query")
    monkeypatch.setattr(QInputDialog, "getItem", lambda *a: pytest.fail("Connected context is available"))
    window._ms42_ms43_load_storage_bytes(eeprom(b"43290010"), "Raw backup", family="MS43", kind="eeprom")
    assert window._ms42_ms43_storage_snapshot["software_id"] == "43X001"


def test_connected_ecu_does_not_override_a_unique_foreign_backup_binding(window, monkeypatch):
    ecu = connect(window, "MS43")
    ecu.read_memory = lambda *a, **k: pytest.fail("No ECU query for a file import")
    monkeypatch.setattr(QInputDialog, "getItem", lambda *a: pytest.fail("Backup binding is unique"))
    data = eeprom(b"43241010")
    window._ms42_ms43_load_storage_bytes(data, "Older backup", family="MS43", kind="eeprom")
    assert window._ms42_ms43_storage_snapshot["software_id"] == "430055"
    assert window._ms42_ms43_storage_snapshot["data"] == data
