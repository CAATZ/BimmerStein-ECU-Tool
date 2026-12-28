"""Focused actual-widget layout checks; no serial connection or worker is permitted."""

import json
import os
from pathlib import Path

import pytest
from PyQt5.QtCore import QEvent, QPoint, QSettings
from PyQt5.QtGui import QFont
from PyQt5.QtWidgets import QApplication, QDialog, QLabel, QScrollArea, QVBoxLayout

import gui
import gui_language
from eeprom_editor import EepromEditorDialog
from gui_controls import ConfigInputOutline, ConfigLineEdit, ResponsiveRow
from gui_ms42_ms43_storage import _StorageBackupDialog
from tests.test_eeprom_decoded import _image
from tests.test_ms42_ms43_storage_editor_ui import storage_snapshot


@pytest.fixture
def recovery_window(qapp, tmp_path, monkeypatch, request):
    points, language, width = request.param
    settings = QSettings(str(tmp_path / "ui.ini"), QSettings.IniFormat)
    monkeypatch.setattr(gui.MS41FlashGUI, "_live_settings", staticmethod(lambda: settings))
    monkeypatch.setattr(gui._PanelSplitter, "_settings", lambda _: settings)
    monkeypatch.setattr(gui.MS41FlashGUI, "_refresh_ports", lambda _: None)
    monkeypatch.setattr(gui.MS41FlashGUI, "_run_task", lambda *a, **k: pytest.fail("UI check started a worker"))
    monkeypatch.setattr(gui.DS2Interface, "open", lambda _: pytest.fail("UI check opened a transport"))
    monkeypatch.setattr(gui, "LOG_DIR", str(tmp_path / "logs"))
    old_font = qapp.font()
    gui.configure_application(qapp)
    qapp.setFont(QFont("Segoe UI", points))
    gui_language.apply_language(language)
    window = gui.MS41FlashGUI()
    window._request_language(language)
    yield window, points, language, width
    window._ds2 = None
    window._log_file = None
    window.close()
    window.deleteLater()
    QApplication.sendPostedEvents(None, QEvent.DeferredDelete)
    gui_language.apply_language("en")
    qapp.setFont(old_font)


def _settle():
    for _ in range(16):
        QApplication.processEvents()


def _render(widget, tmp_path, name):
    destination = Path(os.environ.get("BIMMERSTEIN_RECOVERY_RENDER_DIR", str(tmp_path)))
    destination.mkdir(parents=True, exist_ok=True)
    assert widget.grab().save(str(destination / (name + ".png")))
    return destination


@pytest.mark.parametrize("recovery_window", [(9, "en", 980), (14, "en", 800), (14, "fr-FR", 800)], indirect=True)
def test_recovery_pages_reflow_without_horizontal_panning(recovery_window, tmp_path):
    window, points, language, width = recovery_window
    window.lbl_eeprom_image_status.setText("Loaded: synthetic-EEPROM-review-with-a-long-filename.bin · MS41.3")
    window.lbl_identity_cache.setText("Synthetic cached identity from a long review filename.bin")
    for field, label in window._info_labels.items():
        label.setText("Synthetic review value" if field != "VIN" else "WBA00000000000000")
    pages = [(key, window.tabs.widget(index)) for key, index in
             (("flash", 0), ("info", 1), ("eeprom", 6), ("identity", 11), ("softbsl", 13), ("bsl", 14))]
    report = []
    for key, page in pages:
        host = QDialog(window)
        host.setWindowTitle(key)
        layout = QVBoxLayout(host)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(page)
        page.show()
        host.resize(width, 620)
        host.show()
        _settle()
        assert page.isVisible() and any(label.isVisible() for label in page.findChildren(QLabel)), key
        areas = ([page] if isinstance(page, QScrollArea) else []) + page.findChildren(QScrollArea)
        horizontal = [area.horizontalScrollBar().maximum() for area in areas if area.isVisible()]
        vertical = [area.verticalScrollBar().maximum() for area in areas if area.isVisible()]
        destination = _render(host, tmp_path, f"{key}-{language}-{points}")
        report.append({"page": key, "font_points": points, "language": language,
                       "size": [host.width(), host.height()], "horizontal_maxima": horizontal,
                       "vertical_maxima": vertical})
        assert not any(horizontal), (key, points, language, horizontal)
        for label in page.findChildren(QLabel):
            if label.isVisible() and label.wordWrap() and label.width() > 0:
                assert label.height() >= label.heightForWidth(label.width()), (key, label.text(), label.size())
        host.hide()
    (destination / f"geometry-{language}-{points}.json").write_text(json.dumps(report, indent=2), encoding="utf-8")


@pytest.mark.parametrize("recovery_window", [(9, "en", 840), (14, "en", 800), (14, "fr-FR", 800)], indirect=True)
def test_storage_editors_inherit_font_and_expose_draft_inputs(recovery_window, tmp_path):
    window, points, language, width = recovery_window
    window._eeprom_modified = False
    manager = EepromEditorDialog(window)
    manager.set_image(_image("MS41.3"), "synthetic-review.bin", "MS41.3")
    manager.resize(width, 620)
    manager.show()
    _settle()
    _render(manager, tmp_path, f"eeprom-editor-{language}-{points}")
    assert manager.font().pointSize() == points
    assert manager.value_editor.font().pointSize() == points
    assert isinstance(manager.value_editor, ConfigLineEdit)
    assert manager.body_scroll.horizontalScrollBar().maximum() == 0
    if points == 9:
        assert manager.body_scroll.verticalScrollBar().maximum() == 0
    assert manager.actions.visibleRegion().boundingRect() == manager.actions.rect()
    _render(manager, tmp_path, f"eeprom-editor-{language}-{points}")
    manager.reject()

    storage = _StorageBackupDialog(window, storage_snapshot(coil=99, heat=3, knock=True))
    storage.tabs.setCurrentIndex(1)
    storage.resize(width, 620)
    storage.show()
    _settle()
    assert storage.font().pointSize() == points
    assert storage.inspection.font().pointSize() == points
    assert storage.fields.horizontalScrollBar().maximum() == 0
    assert any(isinstance(editor, ConfigInputOutline) for _, editor in storage._editors.values())
    assert storage.fields.rowHeight(0) <= storage.fields.sizeHintForRow(0) + 2
    assert not storage._row_fit_pending
    assert storage.apply_button.visibleRegion().boundingRect() == storage.apply_button.rect()
    _render(storage, tmp_path, f"storage-editor-{language}-{points}")
    storage.reject()


@pytest.mark.parametrize("recovery_window", [(9, "en", 980)], indirect=True)
def test_normal_recovery_forms_fit_main_page_height(recovery_window, tmp_path):
    window, points, language, width = recovery_window
    for label in window._info_labels.values():
        label.setText("Synthetic review value")
    pages = [(key, window.tabs.widget(index)) for key, index in
             (("flash", 0), ("info", 1), ("eeprom", 6), ("identity", 11), ("softbsl", 13), ("bsl", 14))]
    report = []
    unnecessary_scroll = []
    for key, page in pages:
        host = QDialog(window)
        layout = QVBoxLayout(host)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(page)
        page.show()
        host.resize(width, 470)
        host.show()
        _settle()
        areas = ([page] if isinstance(page, QScrollArea) else []) + page.findChildren(QScrollArea)
        vertical = [area.verticalScrollBar().maximum() for area in areas if area.isVisible()]
        destination = _render(host, tmp_path, f"{key}-main-height-{language}-{points}")
        report.append({"page": key, "height": host.height(), "vertical_maxima": vertical})
        if key in ("flash", "info", "eeprom", "identity"):
            if any(vertical):
                unnecessary_scroll.append((key, vertical))
        host.hide()
    (destination / "main-height-scrollbars.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    assert not unnecessary_scroll, unnecessary_scroll


@pytest.mark.parametrize("recovery_window", [(9, "en", 980), (14, "fr-FR", 800)], indirect=True)
def test_identity_log_keeps_data_scroll_local_and_preserves_content(recovery_window, tmp_path):
    window, points, language, width = recovery_window
    page = window.tabs.widget(11)
    host = QDialog(window)
    layout = QVBoxLayout(host)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.addWidget(page)
    text = "\n".join(f"Synthetic alignment log entry {index:02d}" for index in range(30))
    window.id_ews_frames.setPlainText(text)
    host.resize(width, 470 if points == 9 else 620)
    host.show()
    page.show()
    _settle()
    log = window.id_ews_frames
    assert log.viewport().height() >= 2 * log.fontMetrics().lineSpacing()
    assert log.verticalScrollBar().maximum() > 0
    if points == 9:
        assert page.verticalScrollBar().maximum() == 0
    assert page.horizontalScrollBar().maximum() == 0
    _render(host, tmp_path, f"identity-log-{language}-{points}")
    host.resize(width, 350)
    _settle()
    assert log.toPlainText() == text
    assert page.verticalScrollBar().maximum() > 0
    page.ensureWidgetVisible(window.btn_id_read_ecu)
    _settle()
    assert window.btn_id_read_ecu.visibleRegion().boundingRect() == window.btn_id_read_ecu.rect()
    host.hide()


@pytest.mark.parametrize("recovery_window", [(9, "en", 840), (14, "en", 800), (14, "fr-FR", 800)], indirect=True)
def test_eeprom_table_owns_normal_scroll_and_short_fallback_preserves_edit(recovery_window, tmp_path):
    window, points, language, width = recovery_window
    manager = EepromEditorDialog(window)
    manager.set_image(_image("MS41.3"), "synthetic-review.bin", "MS41.3")
    row = next(i for i, field in enumerate(manager._visible) if field["id"] == "idle_trim_1_ms")
    manager.decoded_table.selectRow(row)
    manager.value_editor.setText("0.125")
    selected = manager._selected_id
    normal_height = 620 if points == 9 else 760
    manager.resize(width, normal_height)
    manager.show()
    _settle()
    assert manager.field_details.isVisible()
    viewport = manager.body_scroll.viewport()
    body = manager.body_scroll.widget()
    minimums = (viewport.size(), body.size(), body.minimumSizeHint(),
                body.layout().minimumHeightForWidth(viewport.width()),
                manager.tabs.size(), manager.tabs.heightForWidth(manager.tabs.width()),
                manager.tabs.currentWidget().size(), manager.tabs.currentWidget().minimumSizeHint(),
                manager.tabs.currentWidget().layout().minimumHeightForWidth(manager.tabs.currentWidget().width()),
                manager.tabs.tabBar().sizeHint())
    destination = _render(manager, tmp_path, f"eeprom-selected-normal-{language}-{points}")
    assert manager.body_scroll.verticalScrollBar().maximum() == 0, "\n".join(str(value) for value in minimums)
    assert manager.body_scroll.horizontalScrollBar().maximum() == 0
    assert manager.decoded_table.viewport().height() >= manager.decoded_table.rowHeight(0) * 2
    manager.decoded_table.verticalScrollBar().setValue(3)
    table_scroll = manager.decoded_table.verticalScrollBar().value()
    destination = _render(manager, tmp_path, f"eeprom-selected-normal-{language}-{points}")

    manager.resize(width, 360)
    _settle()
    assert manager.body_scroll.verticalScrollBar().maximum() > 0
    assert manager.actions.visibleRegion().boundingRect() == manager.actions.rect()
    manager.body_scroll.verticalScrollBar().setValue(manager.body_scroll.verticalScrollBar().maximum())
    _settle()
    control = manager.transmission
    control_bounds = control.rect().translated(control.mapTo(manager.body_scroll.viewport(), QPoint()))
    assert manager.body_scroll.viewport().rect().contains(control_bounds)
    _render(manager, tmp_path, f"eeprom-selected-short-{language}-{points}")

    manager.resize(width, normal_height)
    _settle()
    assert manager.body_scroll.verticalScrollBar().maximum() == 0
    assert manager._selected_id == selected
    assert manager.value_editor.text() == "0.125"
    assert manager.decoded_table.verticalScrollBar().value() == table_scroll
    assert manager.actions.visibleRegion().boundingRect() == manager.actions.rect()
    manager.reject()


@pytest.mark.parametrize("recovery_window", [(9, "en", 840), (14, "fr-FR", 800)], indirect=True)
def test_eeprom_active_tabs_keep_controls_visible_and_data_scroll_local(recovery_window, tmp_path):
    window, points, language, width = recovery_window
    manager = EepromEditorDialog(window)
    manager.set_image(_image("MS41.3"), "synthetic-review.bin", "MS41.3")
    manager.resize(width, 620 if points == 9 else 760)
    manager.show()
    for index, table in enumerate((manager.decoded_table, manager.knock_table,
                                   manager.hex_table, manager.fields)):
        manager.tabs.setCurrentIndex(index)
        if index == 3:
            table.selectRow(0)
        _settle()
        assert manager.body_scroll.verticalScrollBar().maximum() == 0, index
        assert manager.body_scroll.horizontalScrollBar().maximum() == 0, index
        assert table.viewport().height() >= 2 * table.fontMetrics().lineSpacing(), index
        assert manager.actions.visibleRegion().boundingRect() == manager.actions.rect()
        _render(manager, tmp_path, f"eeprom-tab-{index}-{language}-{points}")
    manager.reject()


def test_worker_confirmation_preserves_exact_phrase_and_result(monkeypatch):
    seen = []
    monkeypatch.setattr(gui, "typed_confirmation", lambda *args: seen.append(args) or False)
    confirmation = gui._GuiConfirm(None, title="Review write", typed_phrase="WRITE EEPROM")
    confirmation._show("Review bytes and the saved before-image.")
    assert seen[0][1:] == ("Review write", "Review bytes and the saved before-image.", "WRITE EEPROM")
    assert not confirmation._accepted and confirmation._evt.is_set()
