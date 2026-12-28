"""The Windows editor result owns one immutable BIN across save, export and review."""

import re
from datetime import datetime
from pathlib import Path
from unittest.mock import Mock

import pytest
from PyQt5.QtCore import QEvent, QObject, QPoint, Qt
from PyQt5.QtGui import QFont
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import (
    QApplication, QDialog, QFileDialog, QInputDialog, QLabel, QMessageBox,
    QPushButton, QScrollArea, QStyleOptionViewItem,
)

import gui_language as ui_language
from gui_controls import AdaptiveDialogActions
from tests.test_ms42_ms43_desktop import window as window


def test_additional_copy_preserves_bins_and_existing_exports(window, tmp_path, monkeypatch):
    import gui_image_output

    entry = window._backup_mgr.add_data(bytes(0x6000), "saved.bin", source="ECU read")
    target = tmp_path / "export.bin"
    target.write_bytes(b"previous")
    destinations = iter([entry.path, str(target)])
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_: (next(destinations), ""))
    monkeypatch.setattr(QMessageBox, "question", lambda *_: QMessageBox.Yes)
    errors = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *args: errors.append(args[2]))
    window._offer_additional_read_copy(b"changed", entry, "Tune")
    assert "outside" in errors[-1] and Path(entry.path).read_bytes() == bytes(0x6000)
    writer = Mock()
    writer.return_value.open.return_value = True
    writer.return_value.write.return_value = 1
    writer.return_value.errorString.return_value = "short write"
    monkeypatch.setattr(gui_image_output, "QSaveFile", writer)
    window._offer_additional_read_copy(b"changed", entry, "Tune")
    assert "short write" in errors[-1] and target.read_bytes() == b"previous"
    writer.return_value.commit.assert_not_called()


def test_adaptive_actions_idle_layout_requests_settle(qapp, qtbot):
    class LayoutCounter(QObject):
        count = 0

        def eventFilter(self, watched, event):
            if event.type() == QEvent.LayoutRequest:
                self.count += 1
            return False

    cancel = QPushButton("Cancel")
    primary = QPushButton("Apply")
    footer = AdaptiveDialogActions([cancel, primary])
    qtbot.addWidget(footer)
    counter = LayoutCounter(footer)
    footer.installEventFilter(counter)
    footer.setFont(QFont("Segoe UI", 9))
    footer.resize(600, footer.height())
    footer.show()

    def settle():
        for _ in range(20):
            qapp.processEvents()
        settled = counter.count
        for _ in range(5):
            qapp.processEvents()
        assert counter.count == settled, "An idle action footer keeps scheduling layout work"

    settle()
    original = [button.geometry() for button in (cancel, primary)]
    assert cancel.y() == primary.y() and cancel.x() < primary.x()
    footer.setFont(QFont("Segoe UI", 14))
    settle()
    assert cancel.height() > original[0].height()
    primary.setText("Review all configured parameter changes")
    settle()
    assert cancel.y() < primary.y() and cancel.width() == primary.width() == footer.width(), (
        footer.width(), primary.sizeHint(), cancel.geometry(), primary.geometry(), counter.count)
    footer.resize(1400, footer.height())
    settle()
    assert cancel.y() == primary.y() and cancel.x() < primary.x()
    assert cancel.width() == primary.width() >= primary.sizeHint().width()
    footer.setFont(QFont("Segoe UI", 9))
    primary.setText("Apply")
    footer.resize(600, footer.height())
    settle()
    assert [button.geometry() for button in (cancel, primary)] == original


def test_bins_distinguishes_long_revision_names_and_searches_the_full_name(window):
    from tests.test_config_hover_wheel import tooltip

    prefix = "Siemens MS41 1429861 M52B28 VANOS minimum RPM track development calibration revision "
    names = [prefix + suffix for suffix in ("B.bin", "C.bin")]
    for name in names:
        window._backup_mgr.add_data(b"sample", name, folder="Patched")
    window.resize(980, 740)
    window.tabs.setCurrentIndex(window._backup_tab_index)
    window.show()
    QApplication.processEvents()
    table = window.backup_table
    assert table.columnWidth(1) > table.columnWidth(6)
    for row in range(table.rowCount()):
        item = table.item(row, 1)
        assert item.text() in names
        option = QStyleOptionViewItem()
        table.itemDelegateForColumn(1).initStyleOption(option, table.indexFromItem(item))
        assert option.textElideMode == Qt.ElideMiddle
        assert not option.features & QStyleOptionViewItem.WrapText
        assert tooltip(table.viewport(), table.visualItemRect(item).center()) == item.text()
    window._backup_search.setText("revision C.bin")
    visible = [r for r in range(table.rowCount()) if not table.isRowHidden(r)]
    assert [table.item(r, 1).text() for r in visible] == [names[1]]


def test_saved_result_exports_and_reveals_exact_collision_entry(window, tmp_path, monkeypatch):
    def choose_name(*args, text):
        assert re.fullmatch(r"LEDs_\d{4}-\d{2}-\d{2}_\d{2}-\d{2}-\d{2}-\d{3}\.bin", text)
        return "Cluster LEDs", True

    monkeypatch.setattr(QInputDialog, "getText", choose_name)
    window._save_edited_bin(b"previous revision", "LEDs.bin", "Patched", source="patched")
    target = bytearray(b"configured image")
    entry = window._save_edited_bin(target, "LEDs.bin", "Patched", source="patched")
    name = Path(entry.filename).name
    assert name != "Cluster LEDs.bin" and name.startswith("Cluster LEDs_")
    selected = []
    receipt = window._patch_saved_actions
    receipt.show_saved(entry, target, lambda *args: selected.append(args))
    target[:] = b"later changes"
    assert receipt.reveal.text() == name
    assert entry.filename in receipt.reveal.toolTip()
    assert name in receipt.reveal.accessibleName()
    assert window.btn_patches_build.parentWidget().isHidden()
    destination = tmp_path / "copied.bin"
    suggestions = []
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda _, __, path, ___:
                        (suggestions.append(Path(path)) or str(destination), ""))
    receipt.export.click()
    receipt.review.click()
    assert destination.read_bytes() == Path(entry.path).read_bytes() == b"configured image"
    assert selected == [(destination.read_bytes(), name)]
    assert suggestions[0].name == name
    assert window._live_settings().value("bins/export_directory") == str(tmp_path)
    window._backup_search.setText("hidden by search")
    window.cb_backup_folder.setCurrentIndex(window.cb_backup_folder.findData(""))
    QTest.keyClick(receipt.reveal, Qt.Key_Space)
    assert window.tabs.currentIndex() == window._backup_tab_index
    assert window._selected_backup().sha256 == entry.sha256
    assert window._selected_backup().filename == entry.filename


@pytest.mark.parametrize("proceed", [False, True])
def test_temporary_review_exports_without_closing_or_archiving(window, tmp_path, monkeypatch, proceed):
    image = bytearray(b"temporary target")
    exact = bytes(image)
    destination = tmp_path / "export.bin"
    clock = Mock(spec=datetime)
    clock.now.side_effect = [datetime(2026, 11, 26, 9, 30, 15, 5000),
                             datetime(2026, 11, 26, 9, 30, 17, 6000)]
    monkeypatch.setattr("gui_image_output.datetime", clock)
    selections = iter(["", str(destination)])
    suggestions = []

    def choose(parent, title, path, filters):
        suggestions.append(Path(path).name)
        return next(selections), ""

    monkeypatch.setattr(QFileDialog, "getSaveFileName", choose)
    receipts, writes = [], []

    def interact(dialog):
        dialog.show()
        export = dialog.findChild(QPushButton, "edited_image_review_export")
        flash = dialog.findChild(QPushButton, "edited_image_review_proceed")
        image[:] = b"later draft"
        export.click()  # Cancel the file chooser first.
        assert dialog.isVisible() and not receipts and not writes
        export.click()
        assert dialog.isVisible() and receipts == ["record"] and not writes
        assert destination.read_bytes() == exact
        assert flash.isEnabled() == proceed
        (flash if proceed else dialog.findChild(QPushButton, "edited_image_review_cancel")).click()
        return dialog.result()

    monkeypatch.setattr(QDialog, "exec_", interact)
    window._review_edited_bin(image, "target.bin", lambda *args: writes.append(args),
                              flash_reason=lambda: None if proceed else "Connect to the ECU.",
                              before_output=lambda: receipts.append("record"))
    assert suggestions == ["target_2026-11-26_09-30-15-005.bin", "target_2026-11-26_09-30-17-006.bin"]
    assert writes == ([(exact, "target.bin")] if proceed else [])
    assert window._backup_mgr.entries == []


def test_live_confirmation_can_export_then_decline_write(window, tmp_path, monkeypatch):
    destination = tmp_path / "reviewed.bin"
    suggestions = []

    def choose(parent, title, path, filters):
        suggestions.append(Path(path).name)
        return str(destination), ""

    monkeypatch.setattr(QFileDialog, "getSaveFileName", choose)

    def export_and_decline(box):
        box.show()
        export = box.findChild(QPushButton, "edited_write_export")
        decline = box.findChild(QPushButton, "edited_write_decline")
        assert export.isVisible() and decline.isDefault()
        export.click()
        assert box.isVisible() and box.result() == 0
        decline.click()
        return box.result()

    monkeypatch.setattr(QDialog, "exec_", export_and_decline)
    answer = window._confirm_edited_write("Confirm Config Write", "Apply the selected changes?",
                                          b"exact live target", "Live config.bin", warning=True)
    assert re.fullmatch(r"Live config_\d{4}-\d{2}-\d{2}_\d{2}-\d{2}-\d{2}-\d{3}\.bin", suggestions[0])
    assert answer == QMessageBox.No
    assert destination.read_bytes() == b"exact live target" and not window._backup_mgr.entries


@pytest.mark.parametrize("kind", ("review", "confirmation"))
@pytest.mark.parametrize("language,points,size", (
    ("en", 9, (540, 230)),
    ("fr-FR", 14, (820, 420)),
    ("fr-FR", 14, (352, 380)),
))
def test_output_dialog_actions_stay_reachable_and_preserve_safe_defaults(
        window, monkeypatch, tmp_path, kind, language, points, size):
    previous_language = ui_language.language()
    ui_language.apply_language(language)
    QApplication.instance().setFont(QFont("Segoe UI", points))
    narrow = size[0] < 400
    reason = "The Flash tab is unavailable for this write."
    if narrow:
        reason = "\n".join([reason] * 12)
    writes = []

    def inspect(dialog):
        dialog.show()
        QApplication.processEvents()
        assert dialog.font().pointSize() == points
        assert dialog.grab().save(str(tmp_path / f"{kind}-{language}-{points}-preferred.png"))
        dialog.resize(*size)
        QApplication.processEvents()
        prefix = "edited_image_review" if kind == "review" else "edited_write"
        names = ("cancel", "export", "proceed") if kind == "review" else ("decline", "export", "accept")
        actions = [dialog.findChild(QPushButton, prefix + "_" + name) for name in names]
        footer = dialog.findChild(AdaptiveDialogActions)
        area = dialog.findChild(QScrollArea)
        assert dialog.width() == size[0]
        assert all(action.height() >= max(28, action.fontMetrics().height()) for action in actions)
        assert len({action.width() for action in actions}) == 1
        positions = [action.mapTo(dialog, QPoint()) for action in actions]
        assert all(dialog.rect().contains(pos) and dialog.rect().contains(
            pos + action.rect().bottomRight()) for pos, action in zip(positions, actions))
        assert area.mapTo(dialog, area.rect().bottomLeft()).y() < footer.y()
        if narrow:
            assert len({pos.x() for pos in positions}) == 1
            assert positions[0].y() < positions[1].y() < positions[2].y()
            assert area.verticalScrollBar().maximum() > 0
            area.verticalScrollBar().setValue(area.verticalScrollBar().maximum())
            QApplication.processEvents()
            if kind == "review":
                hint = dialog.findChild(QLabel, "edited_image_review_hint")
                assert hint.height() >= hint.heightForWidth(hint.width())
                assert area.viewport().rect().contains(hint.mapTo(area.viewport(), hint.rect().bottomRight()))
        else:
            assert len({pos.y() for pos in positions}) == 1
            assert positions[0].x() < positions[1].x() < positions[2].x()
        assert not area.horizontalScrollBar().maximum()
        assert actions[0].isDefault() and not actions[2].isDefault()
        expected = ("Cancel", "Export BIN…", "Continue to flash") if kind == "review" else ("No", "Export BIN…", "Yes")
        assert [action.text() for action in actions] == [ui_language.tr(text) for text in expected]
        assert dialog.windowTitle() == ui_language.tr("Flash without saving" if kind == "review" else "Confirm Full ROM Write")
        actions[0].setFocus()
        QTest.keyClick(actions[0], Qt.Key_Tab)
        assert actions[1].hasFocus()
        QApplication.processEvents()
        assert dialog.grab().save(str(tmp_path / f"{kind}-{language}-{points}-{size[0]}.png"))
        # An unconstrained resize followed by the same width restores the footer arrangement.
        dialog.resize(1000, size[1])
        QApplication.processEvents()
        dialog.resize(*size)
        QApplication.processEvents()
        assert [action.mapTo(dialog, QPoint()) for action in actions] == positions
        actions[0].setFocus()
        QTest.keyClick(actions[0], Qt.Key_Return)
        assert dialog.result() == QDialog.Rejected
        return dialog.result()

    monkeypatch.setattr(QDialog, "exec_", inspect)
    try:
        if kind == "review":
            window._review_edited_bin(b"offline review", "Ignition Cut configured revision.bin",
                                     lambda *args: writes.append(args), flash_reason=lambda: reason)
        else:
            assert window._confirm_edited_write("Confirm Full ROM Write", reason,
                                               b"offline review", "configured.bin") == QMessageBox.No
        assert not writes and not window._backup_mgr.entries
    finally:
        ui_language.apply_language(previous_language)


@pytest.mark.parametrize("language", ("es-MX", "fr-FR"))
def test_review_translates_dynamic_feedback_without_changing_the_image(
        window, monkeypatch, tmp_path, language):
    previous_language = ui_language.language()
    ui_language.apply_language(language)
    image = bytearray(b"exact temporary image")
    original = bytes(image)
    state = {"reason": "Connect to the MS41 ECU to flash this image."}
    exports, writes = [], []

    def export(data, filename, **kwargs):
        exports.append((bytes(data), filename))
        return True

    monkeypatch.setattr(window, "_export_edited_bin", export)

    def inspect(dialog):
        dialog.show()
        hint = dialog.findChild(QLabel, "edited_image_review_hint")
        description = dialog.findChild(QLabel, "edited_image_review_description")
        export_button = dialog.findChild(QPushButton, "edited_image_review_export")
        proceed = dialog.findChild(QPushButton, "edited_image_review_proceed")
        assert hint.text() == ui_language.operator_message(state["reason"])
        assert hint.text() != state["reason"]
        assert ui_language.tr("· Temporary image") in description.text()
        assert not proceed.isEnabled()
        image[:] = b"later mutable source"
        export_button.click()
        assert hint.text() == ui_language.tr("BIN exported.") + " " + ui_language.operator_message(state["reason"])
        assert dialog.isVisible() and not writes
        state["reason"] = None
        export_button.click()
        assert hint.text() == ui_language.tr("BIN exported.") + " " + ui_language.tr("Continue when ready.")
        assert proceed.isEnabled() and dialog.isVisible()
        # Readiness is checked again at the actual confirmation, retaining the dialog if it changed.
        state["reason"] = "The Flash tab is unavailable for this write."
        proceed.click()
        assert hint.text() == ui_language.operator_message(state["reason"])
        assert dialog.isVisible() and not proceed.isEnabled() and not writes
        dialog.findChild(QPushButton, "edited_image_review_cancel").click()
        return dialog.result()

    monkeypatch.setattr(QDialog, "exec_", inspect)
    try:
        window._review_edited_bin(image, "unchanged filename.bin", lambda *args: writes.append(args),
                                 flash_reason=lambda: state["reason"])
        assert exports == [(original, "unchanged filename.bin")] * 2
        assert not writes and not window._backup_mgr.entries
    finally:
        ui_language.apply_language(previous_language)
