"""Focused shared presentation and keyboard checks, with no ECU operations."""
import pytest
from PyQt5.QtCore import QEvent, QPoint, QTimer, Qt
from PyQt5.QtGui import QFont, QFontInfo
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication, QDialog, QLabel, QPushButton, QScrollArea, QTableWidget, QVBoxLayout, QWidget

import gui
import gui_controls as controls
import gui_language as language
import gui_updates
from tests.test_ms42_ms43_desktop import window  # noqa: F401
from tests.test_windows_updates import BUILD, PACKAGE


def settle():
    for _ in range(8):
        QApplication.processEvents()


def test_responsive_nested_rows_keep_spacing_and_restore(qapp):
    host = QWidget()
    outer = QVBoxLayout(host)
    row = controls.ResponsiveRow()
    nested = controls.ResponsiveRow()
    buttons = [QPushButton(text) for text in ("Choose acquisition source", "Start capture", "Stop capture")]
    row.addWidget(buttons[0])
    nested.addWidget(buttons[1])
    nested.addSpacing(16)
    nested.addWidget(buttons[2])
    row.addLayout(nested)
    outer.addLayout(row)
    outer.addStretch()
    host.resize(850, 400)
    host.show()
    settle()
    before = [button.geometry() for button in buttons]
    host.resize(180, 400)
    settle()
    positions = [button.mapTo(host, QPoint()) for button in buttons]
    assert positions[1].y() >= positions[0].y() + buttons[0].height() + 8
    assert positions[2].y() >= positions[1].y() + buttons[1].height() + 16
    assert outer.itemAt(0).geometry().height() >= row.heightForWidth(row.geometry().width())
    host.resize(850, 400)
    settle()
    assert [button.geometry() for button in buttons] == before
    class LayoutCounter(QWidget):
        count = 0
        def eventFilter(self, watched, event):
            if event.type() == QEvent.LayoutRequest:
                self.count += 1
            return False
    counter = LayoutCounter()
    host.installEventFilter(counter)
    QTest.qWait(60)
    assert counter.count == 0


def test_responsive_row_uses_allocated_text_width_and_partial_lines(qapp):
    host = QWidget()
    outer = QVBoxLayout(host)
    row = controls.ResponsiveRow()
    key, value = QLabel("Current AIF Record:"), QLabel("Synthetic review value that fits the available column")
    key.setFixedWidth(140)
    value.setWordWrap(True)
    row.addWidget(key)
    row.addWidget(value, 1)
    outer.addLayout(row)
    actions = controls.ResponsiveRow()
    buttons = [QPushButton(text) for text in ("Choose source", "Time +", "Time -", "Fit time")]
    for button in buttons:
        actions.addWidget(button)
    outer.addLayout(actions)
    outer.addStretch()
    host.resize(700, 200)
    host.show()
    settle()
    assert value.heightForWidth(value.width()) <= value.fontMetrics().height() + 2
    assert row.geometry().height() <= value.fontMetrics().height() + 2
    available = sum(button.sizeHint().width() for button in buttons[:3]) + 16
    host.resize(available + outer.contentsMargins().left() + outer.contentsMargins().right(), 300)
    settle()
    positions = [button.mapTo(host, QPoint()) for button in buttons]
    assert positions[0].y() == positions[1].y() == positions[2].y()
    assert positions[3].y() > positions[2].y()
    assert actions.geometry().height() == 2 * buttons[0].height() + 8


@pytest.mark.parametrize("points", (9, 14))
def test_adaptive_page_shrinks_data_before_scrolling_and_restores(qapp, tmp_path, points):
    host = QWidget()
    host.setFont(QFont("Segoe UI", points))
    root = QVBoxLayout(host)
    scroll = controls.AdaptivePageScrollArea()
    root.addWidget(scroll)
    body = QWidget()
    layout = QVBoxLayout(body)
    layout.setSpacing(8)
    note = QLabel("This explanation remains readable while the table uses the available space. " * 3)
    note.setWordWrap(True)
    layout.addWidget(note)
    nested = QWidget()
    nested_layout = controls.DataPageLayout(nested)
    nested_layout.setContentsMargins(0, 0, 0, 0)
    inner_note = QLabel("The data region keeps its own scrollbar when rows are added.")
    inner_note.setWordWrap(True)
    nested_layout.addWidget(inner_note)
    table = QTableWidget(120, 3)
    nested_layout.addWidget(table, 1)
    layout.addWidget(nested, 1)
    button = QPushButton("Review changes")
    layout.addWidget(button)
    scroll.setWidget(body)
    host.resize(620, 350)
    host.show()
    settle()
    assert scroll.verticalScrollBar().maximum() == 0
    assert scroll.horizontalScrollBar().maximum() == 0
    assert table.verticalScrollBar().maximum() > 0
    before = table.viewport().size()
    assert button.visibleRegion().boundingRect() == button.rect()
    assert host.grab().save(str(tmp_path / "data-normal.png"))
    host.resize(620, 150)
    settle()
    assert scroll.verticalScrollBar().maximum() > 0
    scroll.ensureWidgetVisible(button)
    settle()
    assert button.visibleRegion().boundingRect() == button.rect()
    assert host.grab().save(str(tmp_path / "data-short.png"))
    host.resize(620, 350)
    settle()
    assert scroll.verticalScrollBar().maximum() == 0
    assert table.viewport().size() == before
    assert not scroll._fit_timer.isActive()


def test_wrapped_choices_keep_text_click_and_keyboard_semantics(qapp):
    host = QWidget()
    layout = QVBoxLayout(host)
    choice = controls.WrapCheckBox("Download updates automatically while the application is open")
    layout.addWidget(choice)
    host.setFont(QFont("Segoe UI", 14))
    host.resize(250, 180)
    host.show()
    settle()
    assert choice.height() >= choice.heightForWidth(choice.width())
    assert choice.text().endswith("application is open")
    QTest.mouseClick(choice, Qt.LeftButton, pos=QPoint(choice.width() - 8, choice.height() // 2))
    assert choice.isChecked()
    choice.setFocus()
    QTest.keyClick(choice, Qt.Key_Space)
    assert not choice.isChecked()
    font = controls.monospace_font(choice)
    assert QFontInfo(font).family() == "Consolas"
    assert font.pointSize() == 14


def test_action_footer_ignores_hidden_actions_and_restores(qapp):
    host = QWidget()
    outer = QVBoxLayout(host)
    buttons = [QPushButton(text) for text in ("Close", "Download and install the available update")]
    actions = controls.AdaptiveDialogActions(buttons)
    outer.addWidget(actions)
    host.resize(260, 200)
    host.show()
    settle()
    assert actions.stacked
    buttons[1].hide()
    settle()
    assert not actions.stacked
    assert actions.height() == buttons[0].height()
    buttons[1].show()
    settle()
    assert actions.stacked
    assert actions.height() == sum(button.height() for button in buttons) + 8


def test_four_action_footer_uses_equal_intermediate_rows(qapp):
    host = QWidget()
    outer = QVBoxLayout(host)
    buttons = [QPushButton(text) for text in ("Previous location", "Select this location", "Open selected image", "Close")]
    actions = controls.AdaptiveDialogActions(buttons)
    outer.addWidget(actions)
    width = max(button.sizeHint().width() for button in buttons)
    host.resize(width * 2 + 8 + 22, 200)
    host.show()
    settle()
    positions = [button.mapTo(host, QPoint()) for button in buttons]
    assert positions[0].y() == positions[1].y()
    assert positions[2].y() == positions[3].y() > positions[1].y()
    assert max(button.width() for button in buttons) - min(button.width() for button in buttons) <= 1
    assert actions.height() == 2 * buttons[0].height() + 8
    host.resize(width * 4 + 24 + 22, 200)
    settle()
    assert not actions.stacked
    assert len({button.mapTo(host, QPoint()).y() for button in buttons}) == 1


@pytest.mark.parametrize("entered,key,accepted", [("WRITE", Qt.Key_Return, True),
                                                  ("WRONG", Qt.Key_Return, False),
                                                  ("WRITE", Qt.Key_Escape, False)])
def test_typed_review_keeps_keyboard_confirmation_contract(qapp, monkeypatch, tmp_path, entered, key, accepted):
    old_language = language.language()
    language.apply_language("fr-FR")
    owner = QWidget()
    owner.setFont(QFont("Segoe UI", 14))
    monkeypatch.setattr(controls, "fit_window_to_screen", lambda dialog, *_: dialog.resize(480, 360))
    errors = []
    def interact():
        dialog = qapp.activeModalWidget()
        try:
            entry = dialog.findChild(controls.ConfigLineEdit)
            buttons = dialog.findChildren(QPushButton)
            assert next(button for button in buttons if button.isDefault()).text() == language.tr("Cancel")
            assert dialog.findChild(QScrollArea).verticalScrollBar().maximum() > 0
            entry.setText(entered)
            settle()
            actions = dialog.findChild(controls.AdaptiveDialogActions)
            assert actions.visibleRegion().boundingRect() == actions.rect()
            assert dialog.grab().save(str(tmp_path / "typed-confirmation.png"))
            QTest.keyClick(entry, key)
        except BaseException as error:
            errors.append(error)
        finally:
            if dialog.isVisible():
                dialog.reject()
    QTimer.singleShot(0, interact)
    try:
        result = controls.typed_confirmation(owner, "Review write", "Long review warning. " * 140, "WRITE")
        assert not errors, errors
        assert result is accepted
    finally:
        language.apply_language(old_language)


@pytest.mark.parametrize("points,tag,size", [(9, "en", (980, 740)), (14, "fr-FR", (980, 740))])
def test_main_shell_tabs_and_settings_updates_render(window, monkeypatch, tmp_path, points, tag, size):
    old_language = language.language()
    old_font = QApplication.font()
    QApplication.setFont(QFont("Segoe UI", points))
    window.hide()
    window = gui.MS41FlashGUI()
    window._request_language(tag)
    window.resize(*size)
    window.show()
    try:
        for index in range(window.tabs.count()):
            window.tabs.setCurrentIndex(index)
            settle()
            assert window.btn_transfer_settings.visibleRegion().boundingRect() == window.btn_transfer_settings.rect()
            assert window.tabs.currentWidget().height() >= 120
            assert window.grab().save(str(tmp_path / f"main-{index:02}.png"))
        window._updates = gui_updates.Updates(window, BUILD)
        monkeypatch.setattr(window._updates, "schedule", lambda: None)
        errors = []
        def inspect():
            dialog = QApplication.activeModalWidget()
            try:
                dialog.resize(540, 430)
                settle()
                footer = dialog.findChild(controls.AdaptiveDialogActions)
                assert footer.visibleRegion().boundingRect() == footer.rect()
                scroll = dialog.findChild(QScrollArea)
                assert scroll.horizontalScrollBar().maximum() == 0
                assert dialog.grab().save(str(tmp_path / "settings.png"))
            except BaseException as error:
                errors.append(error)
            finally:
                dialog.reject()
        QTimer.singleShot(0, inspect)
        window._show_transfer_settings()
        assert not errors, errors
        window._updates.package = PACKAGE
        dialog = gui_updates.UpdateDialog(window, window._updates, lambda: True)
        dialog.resize(540, 430)
        dialog.show()
        settle()
        assert dialog.actions.visibleRegion().boundingRect() == dialog.actions.rect()
        assert dialog.findChild(QScrollArea).horizontalScrollBar().maximum() == 0
        assert dialog.grab().save(str(tmp_path / "updates.png"))
        dialog.reject()
    finally:
        window.close()
        window.deleteLater()
        language.apply_language(old_language)
        QApplication.setFont(old_font)


@pytest.mark.parametrize("points,tag,width", [(9, "en", 980), (14, "en", 980),
                                             (14, "fr-FR", 980), (14, "fr-FR", 720)])
def test_connection_header_keeps_status_beside_wrapped_notice(window, tmp_path, points, tag, width):
    old_font, old_language = QApplication.font(), language.language()
    QApplication.setFont(QFont("Segoe UI", points))
    window.hide()
    window = gui.MS41FlashGUI()
    window._request_language(tag)
    window.resize(width, 740)
    window.show()
    try:
        settle()
        group = window.lbl_status.parentWidget()
        notice = window.lbl_intended_use
        controls = [window.cb_port, window.btn_connect, window.chk_direct_tap, notice, window.lbl_status]
        def rectangles():
            return [widget.geometry() for widget in controls]
        before = rectangles()
        assert notice.height() >= notice.heightForWidth(notice.width())
        for index, first in enumerate(controls):
            assert first.visibleRegion().boundingRect() == first.rect()
            for second in controls[index + 1:]:
                assert not first.geometry().intersects(second.geometry())
        if points == 9:
            assert window.lbl_status.y() < window.btn_connect.geometry().bottom() + 1
        elif width == 980 and tag == "fr-FR":
            assert window.lbl_status.y() >= window.btn_connect.geometry().bottom() + 8
            assert window.lbl_status.geometry().right() < notice.x()
            assert window.lbl_status.geometry().bottom() <= notice.geometry().bottom()
        assert window.grab().save(str(tmp_path / "connection-header.png"))
        window.resize(width + 360, 840)
        settle()
        window.resize(width, 740)
        settle()
        assert rectangles() == before
        window.lbl_status.setText("Connected (CalGuard Recovery)")
        window.lbl_variant.setText("MS41.3 recovery")
        settle()
        assert not window.lbl_status.geometry().intersects(notice.geometry())
        assert notice.height() >= notice.heightForWidth(notice.width())
        assert window.grab().save(str(tmp_path / "connection-header-long-status.png"))
        class Counter(QWidget):
            count = 0
            def eventFilter(self, watched, event):
                if event.type() == QEvent.LayoutRequest:
                    self.count += 1
                return False
        counter = Counter()
        group.installEventFilter(counter)
        QTest.qWait(60)
        assert counter.count == 0
    finally:
        window.close()
        window.deleteLater()
        language.apply_language(old_language)
        QApplication.setFont(old_font)
