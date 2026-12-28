"""Focused offline regressions from the Windows application audit."""

from types import SimpleNamespace

import pytest
from PyQt5.QtGui import QCloseEvent, QFont
from PyQt5.QtWidgets import QApplication, QCheckBox, QInputDialog, QMessageBox

import gui
import gui_language
from tests.test_ms42_ms43_desktop import window  # noqa: F401
from tests.test_gui_smoke import _synthetic_id12_full


def _pending_patch(window, kind):
    if kind == "selected":
        checkbox = QCheckBox(window)
        checkbox.setChecked(True)
        window._patch_checkboxes["audit-patch"] = checkbox
    elif kind == "parameters":
        window._patch_parameter_changes["audit-patch"] = {"changes": {"RPM": "8000"}}
    elif kind == "removed":
        window._patch_removed_ids.add("audit-patch")
    else:
        window._set_patch_panel(window._external_patches)
        window._external_patches.drafts = {("audit-field", 0, 0): "1"}


@pytest.mark.parametrize("kind", ["selected", "parameters", "removed", "imported"])
def test_replacing_patch_base_preserves_pending_edits_until_confirmed(window, monkeypatch, tmp_path, kind):
    source = _synthetic_id12_full()
    window._set_patch_base(source, "Original.bin")
    _pending_patch(window, kind)
    panel = window.patches_splitter.widget(0)
    questions = []
    monkeypatch.setattr(QMessageBox, "question", lambda *args: questions.append(args) or QMessageBox.No)
    assert not window._load_patch_base_path(str(tmp_path / "Replacement.bin"), source)
    assert window._patch_base_source == "Original.bin"
    assert window.patches_splitter.widget(0) is panel
    assert questions[-1][-1] == QMessageBox.No
    assert window._has_patch_changes()
    monkeypatch.setattr(QMessageBox, "question", lambda *args: QMessageBox.Yes)
    assert window._load_patch_base_path(str(tmp_path / "Replacement.bin"), source)
    assert window._patch_base_source.endswith("Replacement.bin")
    assert not window._has_patch_changes()


def test_declining_patch_replacement_starts_no_ecu_read(window, monkeypatch):
    window._set_patch_base(_synthetic_id12_full(), "Original.bin")
    _pending_patch(window, "parameters")
    window._ds2 = object()
    monkeypatch.setattr(window, "_is_ms42_ms43", lambda: window._ds2 is not None)
    monkeypatch.setattr(window, "_ms42_ms43_read", lambda *a, **k: pytest.fail("read started"))
    monkeypatch.setattr(QMessageBox, "question", lambda *args: QMessageBox.No)
    window._on_patches_read_ecu()
    assert window._patch_base_source == "Original.bin"
    assert window._patch_parameter_changes


@pytest.mark.parametrize("kind", ["patches", "config", "eeprom", "storage"])
def test_close_keeps_unsaved_work_until_confirmed(window, monkeypatch, kind):
    if kind == "patches":
        window._set_patch_base(_synthetic_id12_full(), "Original.bin")
        _pending_patch(window, "parameters")
    elif kind == "config":
        assert window._load_config_from_path("Original.bin", bytes(24 * 1024))
        field = window._config_combos["Transmission"]
        field.setCurrentIndex((field.currentIndex() + 1) % field.count())
    elif kind == "eeprom":
        window._eeprom_modified = True
    else:
        window._ms42_ms43_storage_dirty = True
    questions = []
    monkeypatch.setattr(QMessageBox, "question", lambda *args: questions.append(args) or QMessageBox.No)
    stopped = []
    monkeypatch.setattr(window, "_disconnect", lambda: stopped.append(True) or True)
    event = QCloseEvent()
    window.closeEvent(event)
    assert not event.isAccepted() and not stopped
    assert len(questions) == 1 and questions[0][-1] == QMessageBox.No
    monkeypatch.setattr(QMessageBox, "question", lambda *args: QMessageBox.Yes)
    window.closeEvent(event)
    assert event.isAccepted() and stopped == [True]


def test_notes_save_failure_reports_error_without_refresh(window, monkeypatch):
    entry = SimpleNamespace(notes="original")
    monkeypatch.setattr(window, "_selected_backup", lambda: entry)
    monkeypatch.setattr(QInputDialog, "getText", lambda *a, **k: ("new notes", True))
    def fail(*args):
        raise OSError("index is read-only")
    monkeypatch.setattr(window._backup_mgr, "update_notes", fail)
    monkeypatch.setattr(window, "_refresh_backup_table", lambda: pytest.fail("failed edit refreshed"))
    warnings = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *args: warnings.append(args))
    window._on_backup_notes()
    assert len(warnings) == 1 and "index is read-only" in warnings[0][2]


def test_failed_live_start_keeps_the_previous_capture(window, monkeypatch):
    import ms42_ms43_live

    window._ds2 = object()
    monkeypatch.setattr(window, "_is_ms42_ms43", lambda: window._ds2 is not None)
    monkeypatch.setattr(window, "_ms42_ms43_link_unavailable", lambda: False)
    monkeypatch.setattr(window, "_refresh_live_channels", lambda: None)
    window._live_selected_ids = ["RPM"]
    window._set_live_catalog([("RPM", "Engine RPM", "rpm")], clear=True)
    window.live_view.append_samples([("Engine RPM", "rpm")], [(1, 0.5, [900.0])])
    window._live_sample_sequence = 1
    window.chk_live_log.setChecked(False)

    class FailedPoller:
        def __init__(self, **kwargs):
            pass

        def start(self, **kwargs):
            raise RuntimeError("can't start new thread")

    monkeypatch.setattr(ms42_ms43_live, "MS42MS43LiveDataPoller", FailedPoller)
    warnings = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *args: warnings.append(args))
    window._on_live_start()
    assert window.live_view.times == [0.5]
    assert window.live_view.series["Engine RPM"]["values"] == [900.0]
    assert window.live_view.selected_channels() == ["Engine RPM"]
    assert window._live_sample_sequence == 1
    assert window._poller is None and len(warnings) == 1


@pytest.mark.parametrize("operation", ["read", "save"])
def test_archived_patch_image_remains_saved_when_catalog_refresh_fails(window, monkeypatch, tmp_path, operation):
    source = _synthetic_id12_full()
    window._set_patch_base(source, "Original.bin")
    _pending_patch(window, "parameters")
    entry = SimpleNamespace(path=str(tmp_path / "Saved.bin"), filename="Saved.bin")
    saved = []
    def archive(*args, **kwargs):
        saved.append(source)
        return entry
    def read(_mode, *, on_archived):
        saved.append(source)
        on_archived(source, entry)
        saved.append("copy offer continues")
    def fail(*args):
        raise ValueError("catalog unavailable")
    monkeypatch.setattr(window, "_set_patch_base", fail)
    monkeypatch.setattr(window, "_save_edited_bin", archive)
    monkeypatch.setattr(window, "_ms42_ms43_read", read)
    monkeypatch.setattr(window, "_is_ms42_ms43", lambda: window._ds2 is not None)
    monkeypatch.setattr(window._patch_saved_actions, "show_saved", lambda *a: pytest.fail("old draft actions replaced"))
    monkeypatch.setattr(QMessageBox, "question", lambda *a: QMessageBox.Yes)
    warnings = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *args: warnings.append(args))
    if operation == "read":
        window._ds2 = object()
        window._on_patches_read_ecu()
        assert saved[-1] == "copy offer continues"
    else:
        window._patch_output(source, "MS41", "Test", "test", source="test", notes="test")
    assert saved[0] == source
    assert window._patch_base_source == "Original.bin" and window._has_patch_changes()
    assert len(warnings) == 1 and "saved in Bins as Saved.bin" in warnings[0][2]


@pytest.mark.parametrize("points,language,width,height", [(9, "en", 980, 740), (14, "fr-FR", 768, 576)])
def test_analyzer_summary_captions_fit_actual_wrapped_text(window, tmp_path, points, language, width, height):
    old_font, old_language = QApplication.font(), gui_language.language()
    try:
        QApplication.setFont(QFont("Segoe UI", points))
        gui_language.apply_language(language)
        window.resize(width, height)
        window._show_analysis(_synthetic_id12_full(), "Summary review.bin")
        page = next(window.tabs.widget(index) for index in range(window.tabs.count())
                    if window.tabs.widget(index).isAncestorOf(window.scalar_table))
        window.tabs.setCurrentWidget(page)
        window.show()
        for _ in range(8):
            QApplication.processEvents()
        page.ensureWidgetVisible(window._analyzer_field_names["file_type"], 0, 0)
        for label in window._analyzer_field_names.values():
            assert label.wordWrap()
            assert label.height() >= label.heightForWidth(label.width()), (label.text(), label.size())
        assert page.grab().save(str(tmp_path / "analyzer-summary.png"))
        if points == 9:
            assert page.verticalScrollBar().maximum() == 0
    finally:
        gui_language.apply_language(old_language)
        QApplication.setFont(old_font)
