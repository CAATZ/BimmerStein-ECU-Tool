"""Exercise import, configure, build, reopen and rollback through Windows Patches."""

from dataclasses import replace
from pathlib import Path

import pytest
from PyQt5.QtCore import QPoint, Qt, QTimer
from PyQt5.QtGui import QFont, QPalette
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import (
    QApplication, QDialog, QFileDialog, QFrame, QInputDialog, QLabel, QMessageBox,
    QPushButton, QScrollArea,
)

import ms42_ms43_image as images
import gui_language
from external_patch_library import ExternalPatchLibrary
from gui_xdf_patches import FieldDialog
from tests.test_ms42_ms43_desktop import connect, window as window, worker_runner as worker_runner
from tests.test_ms42_ms43_image import synthetic_image


@pytest.mark.parametrize("language,decimal", [("es-MX", "."), ("fr-FR", ",")])
def test_xdf_scalar_and_table_keep_canonical_numeric_drafts(window, language, decimal):
    previous = gui_language.language()
    try:
        gui_language.apply_language(language)
        fields = [dict(id="scalar", title="Threshold", kind="scalar", rows=1, columns=1, values=[[65.25]]),
                  dict(id="table", title="Curve", kind="table", rows=1, columns=2, values=[[2.5, 3.0]],
                       axes={"y": dict(values=["version 1.2"], read_only=True)})]
        dialog = FieldDialog(fields, {}, window)
        scalar = dialog.editors["scalar"]
        assert scalar.text() == "65" + decimal + "25"
        grid = dialog.grids["table"]
        assert grid.item(0, 0).text() == "version 1.2"
        assert grid.item(0, 1).text() == "2" + decimal + "5"
        scalar.setText("66" + decimal + "50")
        grid.item(0, 1).setText("1" + decimal + "25")
        assert dialog.edits == {("scalar", "z", 0, 0): "66.50", ("table", "z", 0, 0): "1.25"}
        scalar.setText("65" + decimal + "250")
        assert ("scalar", "z", 0, 0) not in dialog.edits
    finally:
        gui_language.apply_language(previous)


def test_xdf_declared_precision_does_not_rewrite_untouched_cells_or_drafts(window):
    field = dict(id="map", title="Injection time", kind="table", rows=1, columns=2,
                 values=[[7.408800198449999, 125.0081099999999]], decimals=3,
                 axes={"x": dict(values=[2.452, 4.852], decimals=1, read_only=False)})
    dialog = FieldDialog([field], {}, window)
    grid = dialog.grids["map"]
    assert [grid.item(1, i).text() for i in (0, 1)] == ["7.409", "125.008"]
    assert [grid.item(0, i).text() for i in (0, 1)] == ["2.5", "4.9"]
    assert not dialog.edits
    grid.item(1, 0).setText("8.1234567")
    draft = FieldDialog([field], dialog.edits, window)
    assert draft.grids["map"].item(1, 0).text() == "8.1234567"
    grid.item(1, 0).setText("7.4090")
    assert not dialog.edits


def test_enlarged_french_patch_titles_remain_visible_when_resized(window, tmp_path):
    from tests.test_ms42_ms43_xdf_patches import fixture

    previous = gui_language.language()
    try:
        gui_language.apply_language("fr-FR")
        window.setFont(QFont("Segoe UI", 12))
        panel = window._external_patches
        panel.setFont(window.font())
        source = images.correct_checksums(synthetic_image("MS42"), "MS42")[0]
        title = "[PATCH] Fuel injection time compensation"
        path = fixture(tmp_path, [(title, [(0x48111, source[0x48111:0x48112], b"\x08")])])
        panel.library = ExternalPatchLibrary(tmp_path / "library")
        panel.library.import_file(path)
        base = tmp_path / "source.bin"
        base.write_bytes(source)
        assert window._load_patch_base_path(str(base))
        assert "Base chargée : source.bin" in window.patches_log.toPlainText()
        window.tabs.setCurrentIndex(window._patch_tab_index)
        window.show()
        for width, stacked in ((980, True), (1800, False), (980, True)):
            window.resize(width, 740)
            QApplication.processEvents()
            box = panel.checkboxes["0x1"]
            button = panel.configure_buttons["0x1"]
            assert box.text() == title and box.width() >= box.sizeHint().width()
            assert (box.geometry().bottom() < button.geometry().top()) == stacked
    finally:
        gui_language.apply_language(previous)


def test_table_editor_preserves_read_only_rows(window):
    field = dict(id="table", title="Table", kind="table", rows=2, columns=2,
                 values=[[1, 2], [3, 4]], read_only_rows=[1],
                 ownership_note="This setting is saved independently.")
    dialog = FieldDialog([field], {}, window)
    assert any(field["ownership_note"] in label.text() for label in dialog.findChildren(QLabel))
    grid = dialog.grids["table"]
    for row in range(2):
        for col in range(2):
            assert bool(grid.item(row, col).flags() & Qt.ItemIsEditable) == (row == 0)

    field["axes"] = {
        "x": dict(values=[10, 20], read_only=False),
        "y": dict(values=[30, 40], read_only=True),
    }
    dialog = FieldDialog([field], {}, window)
    grid = dialog.grids["table"]
    assert not grid.item(1, 0).flags() & Qt.ItemIsEditable
    assert not grid.item(2, 1).flags() & Qt.ItemIsEditable
    grid.item(0, 2).setText("25")
    grid.item(1, 1).setText("7")
    assert dialog.edits == {("table", "x", 0, 1): "25", ("table", "z", 0, 0): "7"}


def test_compatibility_notes_keep_patch_actions_available(window, tmp_path, monkeypatch):
    import ms42_ms43_xdf_patches as patches
    from tests.test_ms42_ms43_xdf_patches import fixture

    panel = window._external_patches
    panel.library = ExternalPatchLibrary(tmp_path / "catalog")
    source = images.correct_checksums(synthetic_image("MS42"), "MS42")[0]
    address = 0x48111
    path = fixture(tmp_path, [("Updated patch", [(address, source[address:address+1], b"\x42")])])
    digest = panel.library.import_file(path)
    catalog = replace(panel.library.catalog(digest), notices=("Some patch relationships need review.",))
    monkeypatch.setattr(panel.library, "catalog", lambda _: catalog)
    original_inspect = patches.inspect

    def with_note(*args, **kwargs):
        rows = original_inspect(*args, **kwargs)
        rows[0]["compatibility_note"] = "Dependencies for this entry are unknown."
        return rows

    monkeypatch.setattr(patches, "inspect", with_note)
    window._set_patch_base(source, "source.bin")
    details = "\n".join(label.text() for label in panel.details["0x1"].findChildren(QLabel))
    assert catalog.notices[0] in details
    assert panel.rows[0]["compatibility_note"] in details
    assert panel.rows[0]["compatibility_note"] in panel.checkboxes["0x1"].toolTip()
    action = panel.checkboxes["0x1"]
    assert action.isEnabled()
    action.click()
    assert panel.actions["0x1"] == "install"
    assert window.btn_patches_build.isEnabled()


def test_desktop_external_patch_roundtrip_from_bins(window, tmp_path, monkeypatch):
    panel = window._external_patches
    panel.library = ExternalPatchLibrary(tmp_path / "catalog")
    source = images.correct_checksums(synthetic_image("MS43"), "MS43")[0]
    base = tmp_path / "original.bin"
    base.write_bytes(source)
    setting = 0x70123
    xdf = tmp_path / "cluster.xdf"
    xdf.write_text(f"""<XDFFORMAT version="1.70"><XDFHEADER>
      <deftitle>MS43 430069 cluster lighting</deftitle>
      <REGION type="0xffffffff" startaddress="0" size="0x80000"/>
      </XDFHEADER><XDFPATCH uniqueid="1"><title>Immobilizer Bypass</title>
      <XDFPATCHENTRY address="{setting}" datasize="1" basedata="{source[setting]:02x}" patchdata="42"/>
      </XDFPATCH><XDFPATCH uniqueid="2"><title>Immobilizer</title><description>Publisher notes.</description></XDFPATCH>
      <XDFPATCH uniqueid="3"><title>Unknown layout</title><NEWFORMAT/></XDFPATCH>
      <XDFCONSTANT><title>LED threshold</title>
      <EMBEDDEDDATA mmedaddress="{setting}" mmedelementsizebits="8"/>
      </XDFCONSTANT></XDFFORMAT>""", encoding="utf-8")
    messages = []
    monkeypatch.setattr(QMessageBox, "warning", lambda _, title, msg, *args: messages.append((title, msg)))
    monkeypatch.setattr(QInputDialog, "getText", lambda *args, text: (text, True))
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *_: (str(xdf), ""))
    window.btn_import_patch_list.click()
    assert window._load_patch_base_path(base)
    assert window.patches_splitter.widget(0) is panel
    assert panel.checkboxes["0x1"].text() == "Immobilizer Bypass"
    assert not any(panel.actions.values())
    for row, state in ((1, "Unsupported"), (2, "Unsupported")):
        key = panel.rows[row]["id"]
        assert panel.statuses[key].text() == state
        assert not panel.checkboxes[key].isEnabled()
        assert not panel.remove_buttons[key].isEnabled()
        reason = panel.rows[row]["reason"]
        assert reason and reason in panel.statuses[key].toolTip()
        assert any(reason in label.text() for label in panel.details[key].findChildren(QLabel))
    assert not window.btn_patches_build.isEnabled()
    panel.checkboxes["0x1"].click()
    assert window.btn_patches_build.isEnabled()

    def configure(dialog):
        editor = next(iter(dialog.editors.values()))
        assert editor.text() in ("66", "66.0")
        editor.setText("56")
        dialog.accept()
        return dialog.result()

    monkeypatch.setattr(FieldDialog, "exec_", configure)
    panel.settings.click()
    assert len(panel.drafts) == 1, messages
    window.btn_patches_build.click()
    assert not messages
    assert base.read_bytes() == source
    built_path = Path(window._patch_base_source)
    built = built_path.read_bytes()
    assert built[setting] == 56 and panel.rows[0]["state"] == "configured"
    draft_actions = window.btn_patches_build.parentWidget()
    saved_actions = window._patch_saved_actions
    assert draft_actions.isHidden() and not saved_actions.isHidden()
    panel.remove_buttons["0x1"].click()
    assert not draft_actions.isHidden() and saved_actions.isHidden()
    panel.remove_buttons["0x1"].click()  # Cancelling the edit restores the saved result.
    assert draft_actions.isHidden() and not saved_actions.isHidden()
    assert saved_actions.reveal.text() == built_path.name
    assert all(images.checksum_status(built)[k] for k in ("boot", "program", "cal"))
    assert panel.undo_build.isEnabled()
    panel.undo_build.trigger()
    assert Path(window._patch_base_source).read_bytes() == source
    assert window._load_patch_base_path(built_path)
    record = tmp_path / "rollback.json"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_: (str(record), ""))
    panel.export_record.trigger()
    assert record.is_file()

    # Reopen via the Library with only the XDF and the portable rollback record.
    panel.library = ExternalPatchLibrary(tmp_path / "second-library")
    panel.library.import_file(xdf)
    foreign = bytearray(source)
    foreign[setting] = 0x42
    window._set_patch_base(images.correct_checksums(foreign, "MS43")[0], "other-tool.bin")
    assert "XDF baseline" in (panel.remove_buttons["0x1"].text() + panel.remove_buttons["0x1"].toolTip())
    entry = next(e for e in window._backup_mgr.entries if Path(e.path) == built_path)
    monkeypatch.setattr(window, "_selected_backup", lambda: entry)
    window._on_backup_open_patches()
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *_: (str(record), ""))
    panel.import_record.trigger()
    assert panel.rows[0]["removable"], messages
    assert "Remove" in panel.remove_buttons["0x1"].text()
    panel.remove_buttons["0x1"].click()
    window.btn_patches_build.click()
    assert not messages and Path(window._patch_base_source).read_bytes() == source

    def with_other_tune(data):
        changed = bytearray(data)
        changed[0x70234] ^= 1
        return images.correct_checksums(changed, "MS43")[0]

    edited = tmp_path / "edited.bin"
    edited.write_bytes(with_other_tune(built))
    assert window._load_patch_base_path(edited)
    questions = []
    monkeypatch.setattr(QMessageBox, "question",
                        lambda _, title, *args: questions.append(title) or QMessageBox.Yes)
    panel.import_record.trigger()
    assert questions == ["Attach rollback record"] and not panel.undo_build.isEnabled()
    panel.remove_buttons["0x1"].click()
    window.btn_patches_build.click()
    assert not messages and Path(window._patch_base_source).read_bytes() == with_other_tune(source)
    assert window._load_patch_base_path(base)
    assert panel.undo_build.isEnabled() and not panel.history
    other = tmp_path / "other.xdf"
    other.write_text(xdf.read_text().replace('patchdata="42"', 'patchdata="43"'), encoding="utf-8")
    panel.import_catalog(other)
    assert window._load_patch_base_path(base) and panel.sources.currentText() == other.name
    panel.checkboxes["0x1"].click()
    monkeypatch.setattr(FieldDialog, "exec_", lambda _: QDialog.Rejected)
    panel.settings.click()
    window.btn_patches_build.click()
    assert not messages and window._patch_base[setting] == 0x43
    window._set_patch_base(bytes(256 * 1024), "ms41.bin")
    assert window.patches_splitter.widget(0) is window._native_patch_scroll


def test_temporary_xdf_export_and_flash_share_rollback_and_leave_draft_intact(window, tmp_path, monkeypatch):
    from tests.test_ms42_ms43_xdf_patches import fixture

    panel = window._external_patches
    lib = panel.library = ExternalPatchLibrary(tmp_path / "catalog")
    base = images.correct_checksums(synthetic_image("MS42"), "MS42")[0]
    offset = 0x48111
    lib.import_file(fixture(tmp_path, [("Cluster LEDs", [(offset, base[offset:offset+1], b"\x42")])]))
    connect(window, "MS42")
    window._set_patch_base(base, "source.bin")
    panel.checkboxes["0x1"].click()

    monkeypatch.setattr(QInputDialog, "getText", lambda *args, **kwargs: ("", False))
    window.btn_patches_build.click()
    monkeypatch.setattr(QDialog, "exec_", lambda dialog: QDialog.Rejected)
    window.btn_patches_flash.click()
    assert not (lib.directory / "rollback").exists()
    assert panel.actions["0x1"] == "install" and window._patch_base == base

    target = tmp_path / "LEDs.bin"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *args: (str(target), ""))
    flashed = []
    monkeypatch.setattr(window, "_ms42_ms43_write",
                        lambda data, name, mode: flashed.append((bytes(data), name, mode)))

    def review(dialog):
        buttons = {b.text(): b for b in dialog.findChildren(QPushButton)}
        buttons["Export BIN…"].click()
        assert lib.previous(target.read_bytes()) == base
        buttons["Continue to flash"].click()
        return dialog.result()

    monkeypatch.setattr(QDialog, "exec_", review)
    window.btn_patches_flash.click()
    output = target.read_bytes()
    assert output[offset] == 0x42
    assert flashed == [(output, "MS42 Cluster LEDs.bin", "full")]
    assert not window._backup_mgr.entries and window._patch_saved_actions.isHidden()
    assert panel.actions["0x1"] == "install" and window._patch_base == base


def test_read_patch_base_uses_connected_family_and_archived_bytes(window, worker_runner, tmp_path, monkeypatch):
    ecu = connect(window, "MS42")
    source = images.correct_checksums(synthetic_image("MS42"), "MS42")[0]
    window._external_patches.library = ExternalPatchLibrary(tmp_path / "catalog")
    ecu.read_full = lambda **kwargs: source
    monkeypatch.setattr(window, "_offer_additional_read_copy", lambda *_: None)
    window._on_patches_read_ecu()
    assert window.patches_splitter.widget(0) is window._external_patches
    assert window._patch_base == Path(window._patch_base_source).read_bytes() == source


def test_delayed_family_read_keeps_new_xdf_selection_and_archives_read(window, tmp_path, monkeypatch):
    from tests.test_ms42_ms43_xdf_patches import fixture

    ecu = connect(window, "MS42")
    source = images.correct_checksums(synthetic_image("MS42"), "MS42")[0]
    panel = window._external_patches
    panel.library = ExternalPatchLibrary(tmp_path / "library")
    panel.library.import_file(fixture(tmp_path, [
        ("Cluster defaults", [(0x48111, source[0x48111:0x48112], b"\x08")])]))
    window._set_patch_base(source, "source.bin")
    ecu.read_full = lambda **kwargs: source
    window.tabs.setCurrentIndex(window._patch_tab_index)
    pending = {}
    monkeypatch.setattr(window, "_offer_additional_read_copy", lambda *_: None)
    monkeypatch.setattr(window, "_run_task", lambda task, on_success: pending.update(task=task, done=on_success))
    window._on_patches_read_ecu()
    panel.checkboxes["0x1"].click()
    pending["done"](pending["task"](lambda *a: None, lambda *a: None))
    assert panel.actions["0x1"] == "install" and window._patch_base_source == "source.bin"
    assert Path(window._backup_mgr.entries[0].path).read_bytes() == source
    assert "edits were kept" in window.patches_log.toPlainText()


def test_patch_configuration_keeps_other_and_independent_drafts(window, tmp_path, monkeypatch):
    from xml.etree import ElementTree as ET
    from ms42_ms43_xdf_patches import configuration
    from tests.test_ms42_ms43_xdf_patches import fixture

    source = images.correct_checksums(synthetic_image("MS42"), "MS42")[0]
    address = 0x48111
    path = fixture(tmp_path, [("Cluster defaults", [(address, source[address:address+1], b"\x08")])], fields=True)
    tree = ET.parse(path)
    independent = ET.SubElement(tree.getroot(), "XDFCONSTANT")
    ET.SubElement(independent, "title").text = "Independent threshold"
    ET.SubElement(independent, "EMBEDDEDDATA", mmedaddress="0x48150", mmedelementsizebits="8")
    tree.write(path)
    panel = window._external_patches
    panel.library = ExternalPatchLibrary(tmp_path / "library")
    panel.library.import_file(path)
    window._set_patch_base(source, "source.bin")
    ids = {field["title"]: field["id"] for field in configuration(panel.catalog, source)}
    independent_id = ids["Independent threshold"]
    flag_id = ids["Flag 0"]
    independent_key = (independent_id, "z", 0, 0)
    panel.drafts[independent_key] = "42"
    seen = []

    def edit(dialog):
        seen.append(set(dialog.editors))
        if len(seen) == 1:
            assert seen[-1] == {ids["Flag 0"], ids["Flag 1"]}
            dialog.editors[flag_id].click()
            dialog.accept()
            return dialog.result()
        assert seen[-1] == set(ids.values())
        assert dialog.editors[independent_id].text() == "42"
        dialog.editors[independent_id].setText("99")
        return QDialog.Rejected

    monkeypatch.setattr(FieldDialog, "exec_", edit)
    panel.configure_buttons["0x1"].click()
    assert panel.drafts[independent_key] == "42"
    assert (flag_id, "z", 0, 0) in panel.drafts
    before = dict(panel.drafts)
    panel.settings.click()
    assert panel.drafts == before
    assert not any(panel.actions.values())


def test_simple_fields_keep_precision_flags_and_read_only_values(window):
    value = "123.456789012345"
    fields = [
        dict(id="number", title="Threshold", kind="scalar", rows=1, columns=1,
             values=[[1.0]], units="RPM", minimum=0, maximum=1000, description="Threshold help"),
        dict(id="flag", title="Enable feature", kind="flag", rows=1, columns=1, values=[[False]]),
        dict(id="locked", title="Source information", kind="scalar", rows=1, columns=1,
             values=[[42]], read_only=True, reason="Information only"),
    ]
    other = ("elsewhere", "z", 0, 0)
    dialog = FieldDialog(fields, {other: "17"}, window)
    dialog.editors["number"].setText(value)
    assert dialog.edits[("number", "z", 0, 0)] == value
    dialog.editors["flag"].click()
    assert dialog.edits[("flag", "z", 0, 0)] is True
    assert dialog.editors["locked"].isReadOnly() or not dialog.editors["locked"].isEnabled()
    assert dialog.edits[other] == "17"


@pytest.mark.parametrize("kind", ["scalar", "flag"])
def test_array_constants_and_flags_keep_every_cell_accessible(window, kind):
    field = dict(id="array", title="Array setting", kind=kind, rows=1, columns=2,
                 values=[[False, True]] if kind == "flag" else [[1, 2]],
                 axes={"x": dict(values=[10, 20], read_only=False)})
    dialog = FieldDialog([field], {}, window)
    assert "array" not in dialog.editors
    grid = dialog.grids["array"]
    assert grid.rowCount() == 2 and grid.columnCount() == 2
    grid.item(0, 1).setText("25")
    if kind == "flag":
        assert grid.item(1, 1).flags() & Qt.ItemIsUserCheckable
        grid.item(1, 1).setCheckState(Qt.Unchecked)
        expected = False
    else:
        grid.item(1, 1).setText("8")
        expected = "8"
    assert dialog.edits == {("array", "x", 0, 1): "25", ("array", "z", 0, 1): expected}


@pytest.mark.parametrize("point_size", [9, 12])
def test_catalog_actions_align_and_details_preserve_layout(window, tmp_path, point_size):
    from tests.test_ms42_ms43_xdf_patches import fixture

    QApplication.instance().setFont(QFont("Segoe UI", point_size))
    window.setFont(QFont("Segoe UI", point_size))
    source = images.correct_checksums(synthetic_image("MS42"), "MS42")[0]
    path = fixture(tmp_path, [
        ("Cluster defaults", [(0x48111, source[0x48111:0x48112], b"\x08")]),
        ("Second patch", [(0x48121, source[0x48121:0x48122], b"\x08")]),
        ("Unsupported entry", [(0x80000, b"\x00", b"\x08")]),
    ], fields=True)
    panel = window._external_patches
    panel.setFont(QFont("Segoe UI", point_size))
    panel.library = ExternalPatchLibrary(tmp_path / "library")
    panel.library.import_file(path)
    window._set_patch_base(source, "source.bin")
    window.tabs.setCurrentIndex(window._patch_tab_index)
    window.resize(980, 740)
    window.show()
    QApplication.processEvents()
    assert panel.header.isVisible()
    assert all(row.isVisible() for row in panel.row_widgets.values())

    assert panel.checkboxes["0x1"].font().pointSize() == point_size
    for buttons in (panel.configure_buttons, panel.remove_buttons, panel.detail_buttons):
        geometry = [(button.mapTo(panel, QPoint()).x(), button.width(), button.height())
                    for button in buttons.values()]
        assert len(set(geometry)) == 1
    assert len({buttons["0x1"].width() for buttons in
                (panel.configure_buttons, panel.remove_buttons, panel.detail_buttons)}) == 1
    assert panel.configure_buttons["0x1"].isEnabled()
    assert not panel.configure_buttons["0x2"].isEnabled()
    assert panel.checkboxes["0x1"].isEnabled()
    assert not panel.checkboxes["0x3"].isEnabled()
    panel.checkboxes["0x1"].click()
    assert panel.actions["0x1"] == "install" and window.btn_patches_build.isEnabled()
    assert any(word in panel.statuses["0x1"].text().lower() for word in ("selected", "pending"))
    panel.checkboxes["0x1"].click()
    assert not window.btn_patches_build.isEnabled()
    before = {key: (row.pos(), row.size()) for key, row in panel.row_widgets.items()}
    panel.detail_buttons["0x1"].click()
    QApplication.processEvents()
    popup = panel.details["0x1"]
    assert popup.isVisible() and popup.windowType() == Qt.Popup
    assert before == {key: (row.pos(), row.size()) for key, row in panel.row_widgets.items()}
    QTest.keyClick(popup, Qt.Key_Escape)
    assert not popup.isVisible()
    window._set_patch_base(source, "reopened.bin")
    QApplication.processEvents()
    assert panel.header.isVisible()
    assert all(row.isVisible() for row in panel.row_widgets.values())


def _mixed_xdf_fields():
    """Cover imported shapes without depending on a private catalog or image."""
    return [
        dict(id="threshold", title="Activation threshold", category="Activation and limits",
             kind="scalar", rows=1, columns=1, values=[[65.25]], decimals=2,
             units="RPM", minimum=0, maximum=1000,
             description="Settings apply when the configured activation threshold is reached."),
        dict(id="array", title="Two-point correction", category="Curves and maps",
             kind="scalar", rows=1, columns=2, values=[[1.25, 2.5]], decimals=2),
        dict(id="enabled", title="Enable feature", category="Activation and limits",
             kind="flag", rows=1, columns=1, values=[[False]]),
        dict(id="locked", title="Source information", category="Source information and unsupported definitions",
             kind="scalar", rows=1, columns=1, values=[[42]], read_only=True,
             reason="Information only"),
        dict(id="map", title="Correction by engine speed and load", category="Curves and maps",
             kind="table", rows=2, columns=3, values=[[1.125, 2.25, 3.5], [4, 5, 6]],
             decimals=3, units="ms", read_only_rows=[1],
             axes={"x": dict(title="Engine speed", units="RPM", values=[1000, 2000, 3000],
                             decimals=0, read_only=False),
                   "y": dict(title="Load", units="%", values=[25, 75], read_only=True)}),
        dict(id="unsupported", title="Unrecognized storage definition",
             category="Source information and unsupported definitions", kind="table",
             rows=0, columns=0, values=[], axes={}, read_only=True,
             reason="Unsupported XDF storage layout", description="Publisher-provided description."),
        dict(id="switches", title="Individual channel switches", category="Curves and maps",
             kind="flag", rows=1, columns=3, values=[[False, True, False]]),
        dict(id="large", title="Extended correction map", category="Extended maps",
             kind="table", rows=12, columns=8, values=[[row + col / 10 for col in range(8)]
                                                       for row in range(12)], decimals=1),
    ]


@pytest.mark.parametrize("points,language,width,height", [(9, "en", 720, 680),
                                                          (14, "en", 760, 720),
                                                          (14, "fr-FR", 352, 500)])
def test_imported_settings_grouped_layout_all_shapes(window, tmp_path, points, language, width, height):
    previous = gui_language.language()
    try:
        gui_language.apply_language(language)
        font = QFont("Segoe UI", points)
        QApplication.setFont(font)
        window.setFont(font)
        fields = _mixed_xdf_fields()
        if language == "fr-FR":
            for field in fields:
                field["category"] = "Paramètres de " + field["category"] + " et de configuration avancée"
            fields[0]["title"] = "Seuil d’activation du fonctionnement de la correction"
        dialog = FieldDialog(fields, {}, window)
        dialog.resize(width, height)
        dialog.show()
        QApplication.processEvents()
        QApplication.processEvents()
        assert dialog.grab().save(str(tmp_path / f"imported-{language}-{points}-initial.png"))
        scroll = dialog.findChild(QScrollArea)
        body = scroll.widget()
        apply = dialog.findChild(QPushButton, "xdf_apply")
        cancel = dialog.findChild(QPushButton, "xdf_cancel")
        sections = sorted((frame for frame in dialog.findChildren(QFrame)
                           if frame.objectName().startswith("xdf_section_")),
                          key=lambda frame: frame.mapTo(body, QPoint()).y())
        headings = [section.findChild(QLabel, f"xdf_group_{index}")
                    for index, section in enumerate(sections)]
        assert [label.text() for label in headings] == list(dict.fromkeys(field["category"] for field in fields))
        assert not scroll.horizontalScrollBar().isVisible()
        assert dialog.width() <= width
        assert apply.size() == cancel.size()
        assert apply.height() >= apply.sizeHint().height()
        assert dialog.rect().contains(apply.mapTo(dialog, apply.rect().bottomRight()))
        if width < 400:
            assert apply.mapTo(dialog, QPoint()).y() != cancel.mapTo(dialog, QPoint()).y()
            assert apply.width() == dialog.contentsRect().width() - dialog.layout().contentsMargins().left() - dialog.layout().contentsMargins().right()
        for before, after in zip(sections, sections[1:]):
            assert after.mapTo(body, QPoint()).y() - before.mapTo(body, QPoint(0, before.height())).y() == 12
        for section, heading in zip(sections, headings):
            assert heading.wordWrap() and heading.font().weight() >= QFont.DemiBold
            assert heading.height() >= heading.heightForWidth(heading.width())
            assert section.grab().toImage().pixelColor(0, section.grab().height() // 2).name() == "#444444"
        if width < 400:
            assert any(heading.height() > heading.fontMetrics().lineSpacing() for heading in headings)
        assert "unsupported" not in dialog.editors and "unsupported" not in dialog.grids
        assert gui_language.operator_message("Unsupported XDF storage layout") in dialog.help_labels["unsupported"].text()
        for key, grid in dialog.grids.items():
            section = grid.parentWidget()
            while not section.objectName().startswith("xdf_section_"):
                section = section.parentWidget()
            margins = section.layout().contentsMargins()
            assert grid.mapTo(section, QPoint()).x() == section.contentsRect().left() + margins.left()
            assert grid.mapTo(section, QPoint(grid.width(), 0)).x() == section.contentsRect().right() + 1 - margins.right()
            assert grid.font().pointSize() == points
            if key in ("array", "switches"):
                content_height = (grid.horizontalHeader().height() + sum(grid.rowHeight(row) for row in range(grid.rowCount()))
                                  + 2 * grid.frameWidth() + grid.horizontalScrollBar().sizeHint().height())
                assert grid.height() <= content_height + 4
        number = dialog.editors["threshold"]
        hint = dialog.help_labels["threshold"]
        assert hint.mapTo(body, QPoint()).y() - number.mapTo(body, QPoint(0, number.height())).y() == 4
        number.setFocus()
        QTest.keyClick(number, Qt.Key_Tab)
        assert QApplication.focusWidget() is dialog.editors["enabled"]
        QTest.keyClick(dialog.editors["enabled"], Qt.Key_Tab)
        assert QApplication.focusWidget() is dialog.grids["array"]
        scroll.verticalScrollBar().setValue(0)
        QApplication.processEvents()
        assert dialog.grab().save(str(tmp_path / f"imported-{language}-{points}-top.png"))
        for key in ("map", "unsupported", "large"):
            scroll.ensureWidgetVisible(dialog.grids.get(key) or dialog.help_labels[key])
            QApplication.processEvents()
            assert dialog.grab().save(str(tmp_path / f"imported-{language}-{points}-{key}.png"))
        if width < 400:
            widgets = sections + headings + list(dialog.labels.values()) + list(dialog.editors.values()) + list(dialog.grids.values())

            def geometry():
                return [(widget.mapTo(body, QPoint()).x(), widget.mapTo(body, QPoint()).y(),
                         widget.width(), widget.height()) for widget in widgets]

            original = geometry()
            narrow_height = body.height()
            dialog.resize(760, height)
            QApplication.processEvents()
            QApplication.processEvents()
            assert body.height() < narrow_height
            assert apply.mapTo(dialog, QPoint()).y() == cancel.mapTo(dialog, QPoint()).y()
            dialog.resize(width, height)
            QApplication.processEvents()
            QApplication.processEvents()
            assert geometry() == original
            assert apply.size() == cancel.size()
            assert apply.mapTo(dialog, QPoint()).y() != cancel.mapTo(dialog, QPoint()).y()
            assert not dialog.edits and not scroll.horizontalScrollBar().isVisible()
            scroll.verticalScrollBar().setValue(0)
            assert dialog.grab().save(str(tmp_path / "imported-french-narrow-restored.png"))
        if points == 9:
            scroll.ensureWidgetVisible(number)
            cancel.setFocus()
            QApplication.processEvents()
            normal = number.grab().toImage().pixelColor(0, number.height() // 2)
            assert normal.name() == "#777777"
            number.setFocus()
            QApplication.processEvents()
            assert number.grab().toImage().pixelColor(0, number.height() // 2).name() == number.palette().color(QPalette.Highlight).lighter(150).name()
            locked = dialog.editors["locked"]
            assert locked.grab().toImage().pixelColor(0, locked.height() // 2).name() == "#555555"
            assert number.text() == "65.25" and not dialog.edits
    finally:
        gui_language.apply_language(previous)


def test_imported_grid_axis_units_and_read_only_cells_are_distinguishable(window):
    dialog = FieldDialog(_mixed_xdf_fields(), {}, window)
    grid = dialog.grids["map"]
    x_header = grid.verticalHeaderItem(0)
    y_header = grid.horizontalHeaderItem(0)
    assert all(text in x_header.text() + x_header.toolTip() for text in ("Engine speed", "RPM"))
    assert all(text in y_header.text() + y_header.toolTip() for text in ("Load", "%"))
    editable = grid.item(1, 1)
    for row, col in ((1, 0), (2, 1)):
        locked = grid.item(row, col)
        assert not locked.flags() & Qt.ItemIsEditable
        assert locked.toolTip()
        assert locked.foreground() != editable.foreground() or locked.background() != editable.background()
    assert grid.item(0, 2).flags() & Qt.ItemIsEditable
    grid.item(0, 2).setText("2123.456789")
    grid.item(1, 1).setText("2.123456789")
    assert dialog.edits == {("map", "x", 0, 1): "2123.456789", ("map", "z", 0, 0): "2.123456789"}


@pytest.mark.parametrize("target", ["threshold", "map"])
@pytest.mark.parametrize("finish", ["correct", "cancel"])
def test_imported_settings_validation_keeps_open_draft_and_targets_cell(window, tmp_path, target, finish):
    from gui_xdf_patches import FieldValidationError

    key = (target, "x", 0, 1) if target == "map" else (target, "z", 0, 0)
    untouched = ("elsewhere", "z", 0, 0)
    saved = {untouched: "17"}
    calls, callback_errors = [], []

    def validate(edits):
        calls.append(dict(edits))
        if edits.get(key) == "invalid":
            raise FieldValidationError("XDF value must be a finite number", key)

    dialog = FieldDialog(_mixed_xdf_fields(), saved, window, validate=validate)
    dialog.resize(420, 380)

    def interact():
        try:
            editor = dialog.editors.get(target) or dialog.grids[target]
            if target == "map":
                editor.item(0, 2).setText("invalid")
            else:
                editor.setText("invalid")
            dialog.editors["enabled"].click()
            scroll = dialog.findChild(QScrollArea)
            scroll.verticalScrollBar().setValue(scroll.verticalScrollBar().maximum())
            dialog.findChild(QPushButton, "xdf_apply").click()
            QApplication.processEvents()
            QApplication.processEvents()
            assert dialog.isVisible() and QApplication.activeModalWidget() is dialog
            assert dialog.edits[key] == "invalid" and dialog.edits[untouched] == "17"
            assert dialog.edits[("enabled", "z", 0, 0)] is True
            assert saved == {untouched: "17"}
            assert dialog.error_labels[target].isVisible()
            assert "finite number" in dialog.error_labels[target].text()
            focused = QApplication.focusWidget()
            assert focused is editor or editor.isAncestorOf(focused)
            if target == "map":
                assert (editor.currentRow(), editor.currentColumn()) == (0, 2)
                center = editor.visualItemRect(editor.currentItem()).center()
                assert editor.viewport().rect().contains(center)
                assert scroll.viewport().rect().contains(editor.viewport().mapTo(scroll.viewport(), center))
            else:
                assert scroll.viewport().rect().contains(editor.mapTo(scroll.viewport(), editor.rect().center()))
            assert dialog.grab().save(str(tmp_path / f"imported-error-{target}-{finish}.png"))
            if finish == "cancel":
                dialog.findChild(QPushButton, "xdf_cancel").click()
            else:
                if target == "map":
                    editor.item(0, 2).setText("2123.456789")
                else:
                    editor.setText("66.123456789")
                dialog.findChild(QPushButton, "xdf_apply").click()
                assert dialog.result() == QDialog.Accepted and not dialog.isVisible()
        except BaseException as error:
            callback_errors.append(error)
            dialog.reject()

    QTimer.singleShot(0, interact)
    result = dialog.exec_()
    if callback_errors:
        raise callback_errors[0]
    assert result == (QDialog.Accepted if finish == "correct" else QDialog.Rejected)
    assert len(calls) == (2 if finish == "correct" else 1)
    assert saved == {untouched: "17"}


@pytest.mark.parametrize("finish", ["correct", "cancel"])
def test_imported_panel_validation_preserves_pending_settings(window, tmp_path, finish):
    from xml.etree import ElementTree as ET
    from ms42_ms43_xdf_patches import configuration
    from tests.test_ms42_ms43_xdf_patches import fixture

    source = images.correct_checksums(synthetic_image("MS42"), "MS42")[0]
    address = 0x48111
    path = fixture(tmp_path, [("Cluster defaults", [(address, source[address:address+1], b"\x08")])], fields=True)
    tree = ET.parse(path)
    scalar = ET.SubElement(tree.getroot(), "XDFCONSTANT")
    ET.SubElement(scalar, "title").text = "Independent threshold"
    ET.SubElement(scalar, "EMBEDDEDDATA", mmedaddress="0x48150", mmedelementsizebits="8")
    tree.write(path)
    panel = window._external_patches
    panel.library = ExternalPatchLibrary(tmp_path / "library")
    panel.library.import_file(path)
    window._set_patch_base(source, "source.bin")
    ids = {field["title"]: field["id"] for field in configuration(panel.catalog, source)}
    key = (ids["Independent threshold"], "z", 0, 0)
    pending = {(ids["Flag 0"], "z", 0, 0): True}
    panel.drafts = dict(pending)
    callback_errors = []

    def interact():
        dialog = QApplication.activeModalWidget()
        try:
            assert isinstance(dialog, FieldDialog)
            editor = dialog.editors[key[0]]
            editor.setText("invalid")
            dialog.findChild(QPushButton, "xdf_apply").click()
            QApplication.processEvents()
            assert dialog.isVisible() and QApplication.activeModalWidget() is dialog
            assert "finite number" in dialog.error_labels[key[0]].text()
            assert QApplication.focusWidget() is editor
            assert panel.drafts == pending and dialog.edits[key] == "invalid"
            assert dialog.grab().save(str(tmp_path / f"imported-panel-error-{finish}.png"))
            if finish == "cancel":
                dialog.findChild(QPushButton, "xdf_cancel").click()
            else:
                editor.setText("23")
                dialog.findChild(QPushButton, "xdf_apply").click()
                assert dialog.result() == QDialog.Accepted
        except BaseException as error:
            callback_errors.append(error)
            if dialog is not None:
                dialog.reject()

    QTimer.singleShot(0, interact)
    panel.configure()
    if callback_errors:
        raise callback_errors[0]
    assert panel.drafts == (pending | {key: "23"} if finish == "correct" else pending)
    assert not any(panel.actions.values())


def test_imported_grid_read_only_hint_matches_data_cells(window):
    field = dict(id="editable", title="Editable map", kind="table", rows=2, columns=2,
                 values=[[1, 2], [3, 4]],
                 axes={"x": dict(values=[10, 20], read_only=False),
                       "y": dict(values=[30, 40], read_only=False)})
    mixed = dict(id="mixed", title="Reserved row", kind="table", rows=2, columns=2,
                 values=[[1, 2], [3, 4]], read_only_rows=[1])
    dialog = FieldDialog([field, mixed], {}, window)
    cue = gui_language.tr("Shaded cells are read-only.")
    assert cue not in dialog.help_labels["editable"].text()
    assert cue in dialog.help_labels["mixed"].text()
    grid = dialog.grids["editable"]
    assert grid.item(0, 0).data(Qt.UserRole) is None
    assert grid.item(0, 0).flags() == Qt.NoItemFlags
    for row in range(grid.rowCount()):
        for column in range(grid.columnCount()):
            item = grid.item(row, column)
            if item.data(Qt.UserRole) is not None:
                assert item.flags() & Qt.ItemIsEditable
                assert not item.flags() & Qt.ItemIsUserCheckable


@pytest.mark.parametrize("row,column", [(0, 0), (11, 7)])
def test_imported_large_grid_error_reveals_cell_in_outer_viewport(window, tmp_path, row, column):
    from gui_xdf_patches import FieldValidationError

    font = QFont("Segoe UI", 14)
    QApplication.setFont(font)
    window.setFont(font)
    key = ("large", "z", row, column)

    def validate(edits):
        if edits.get(key) == "invalid":
            raise FieldValidationError("XDF value must be a finite number", key)

    dialog = FieldDialog(_mixed_xdf_fields(), {}, window, validate=validate)
    dialog.resize(352, 320)
    dialog.show()
    QApplication.processEvents()
    grid = dialog.grids["large"]
    grid.item(row, column).setText("invalid")
    dialog.scroll.verticalScrollBar().setValue(0)
    dialog.findChild(QPushButton, "xdf_apply").click()
    QApplication.processEvents()
    QApplication.processEvents()
    assert dialog.grab().save(str(tmp_path / f"imported-large-error-{row}-{column}.png"))
    assert dialog.isVisible() and QApplication.focusWidget() is grid
    assert grid.currentItem() is grid.item(row, column)
    center = grid.visualItemRect(grid.currentItem()).center()
    assert grid.viewport().rect().contains(center)
    assert dialog.scroll.viewport().rect().contains(grid.viewport().mapTo(dialog.scroll.viewport(), center))
    assert dialog.edits[key] == "invalid"
    dialog.reject()
