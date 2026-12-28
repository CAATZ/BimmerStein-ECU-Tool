"""Focused populated Patches layout checks, without ECU or patch-engine execution."""
import os
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PyQt5.QtCore import QEvent, Qt, QTimer
from PyQt5.QtGui import QFont, QTextCursor
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication, QDialog, QPushButton, QTextEdit, QVBoxLayout

import gui
import patch_service
from tests.test_ms42_ms43_desktop import window  # noqa: F401


def settle():
    for _ in range(16):
        QApplication.processEvents()


def render(widget, tmp_path, name):
    folder = Path(os.environ.get("BIMMERSTEIN_PATCH_RENDER_DIR", str(tmp_path)))
    folder.mkdir(parents=True, exist_ok=True)
    assert widget.grab().save(str(folder / (name + ".png")))
    return folder


def populate_native(window, monkeypatch):
    patches = [dict(id=f"review_{index}", title=f"Patch {index:02d} — readable configuration title",
                    description="Synthetic UI review entry.", version="V30", installed=False,
                    tested=True, maturity="Stable", validation="Tested", required_by=[],
                    status="", ok=True, badge="") for index in range(17)]
    monkeypatch.setattr(patch_service, "available_patches", lambda _: patches)
    monkeypatch.setattr(patch_service, "editable_parameters", lambda _: [])
    window._patch_base = b"synthetic presentation"
    window._refresh_patch_list()
    window.tabs.setCurrentIndex(window._patch_tab_index)


def populate_imported(window):
    panel = window._external_patches
    panel.catalog = SimpleNamespace(notices=[])
    panel.rows = [dict(id=f"external_{index}", title=f"[PATCH] Configuration {index:02d} with a descriptive title",
                       state="ready", description="Synthetic UI review entry.", reason="", compatibility_note="",
                       rollback_kind="xdf_baseline", installable=True, removable=True,
                       has_settings=True, read_only=False) for index in range(17)]
    panel._render_rows()
    panel.sources.blockSignals(True)
    panel.sources.addItem("Synthetic community patch list")
    panel.sources.blockSignals(False)
    window._set_patch_panel(panel)
    return panel


def test_patch_list_receives_growth_and_saved_splitter_keeps_user_choice(window, monkeypatch, tmp_path):
    monkeypatch.setattr(window, "_run_task", lambda *a, **k: pytest.fail("Unexpected worker"))
    populate_native(window, monkeypatch)
    window.resize(980, 740)
    window.show()
    settle()
    scroll, log = window._native_patch_scroll, window.patches_log
    initial = (scroll.viewport().height(), log.viewport().height(), scroll.verticalScrollBar().maximum())
    assert initial[0] >= 300
    assert log.viewport().height() >= 3 * log.fontMetrics().lineSpacing()
    render(window, tmp_path, "native-normal-9")
    window.resize(980, 940)
    settle()
    enlarged = (scroll.viewport().height(), log.viewport().height(), scroll.verticalScrollBar().maximum())
    assert enlarged[0] >= initial[0] + 195
    assert abs(enlarged[1] - initial[1]) <= 2
    assert enlarged[2] <= initial[2] - 195
    render(window, tmp_path, "native-taller-9")
    window.resize(980, 740)
    settle()
    assert abs(scroll.viewport().height() - initial[0]) <= 1
    window.patches_splitter.moveSplitter(220, 1)
    settle()
    chosen = window.patches_splitter.sizes()
    saved = window.patches_splitter._settings().value("layout/patches")
    assert saved
    window.resize(980, 940)
    settle()
    window.resize(980, 740)
    settle()
    assert all(abs(a - b) <= 1 for a, b in zip(window.patches_splitter.sizes(), chosen))
    window.patches_splitter.setSizes([320, 96])
    assert window.patches_splitter.restoreState(saved)
    settle()
    assert all(abs(a - b) <= 1 for a, b in zip(window.patches_splitter.sizes(), chosen))


@pytest.mark.parametrize("kind", ["native", "imported"])
def test_narrow_french_patch_actions_and_names_fit_without_horizontal_scroll(window, monkeypatch, tmp_path, kind):
    old_language, old_font = gui.ui_language.language(), QApplication.font()
    try:
        QApplication.setFont(QFont("Segoe UI", 14))
        window.setFont(QFont("Segoe UI", 14))
        window._request_language("fr-FR")
        populate_native(window, monkeypatch)
        panel = populate_imported(window) if kind == "imported" else None
        page = window.tabs.widget(window._patch_tab_index)
        host = QDialog(window)
        layout = QVBoxLayout(host)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(page)
        host.resize(600, 470)
        host.show()
        page.show()
        settle()
        scroll = panel.scroll if panel else window._native_patch_scroll
        boxes = panel.checkboxes if panel else window._patch_checkboxes
        rows = panel.row_widgets if panel else window._patch_rows
        assert page.horizontalScrollBar().maximum() == 0
        assert scroll.horizontalScrollBar().maximum() == 0
        for row in rows.values():
            for button in row.findChildren(QPushButton, options=Qt.FindDirectChildrenOnly):
                assert button.width() >= button.sizeHint().width()
                assert row.rect().contains(button.geometry()), (kind, button.text(), row.size(), button.geometry())
        for box in boxes.values():
            assert box.height() >= box.heightForWidth(box.width()), (kind, box.size())
        first = next(iter(rows.values()))
        before = (first.height(), scroll.horizontalScrollBar().maximum())
        render(host, tmp_path, f"{kind}-french-14-narrow")
        host.resize(1000, 620)
        settle()
        host.resize(600, 470)
        settle()
        assert (first.height(), scroll.horizontalScrollBar().maximum()) == before
        last = list(rows.values())[-1]
        scroll.ensureWidgetVisible(last)
        settle()
        for button in last.findChildren(QPushButton, options=Qt.FindDirectChildrenOnly):
            assert button.visibleRegion().boundingRect() == button.rect()
        render(host, tmp_path, f"{kind}-french-14-last")
        host.hide()
    finally:
        gui.ui_language.apply_language(old_language)
        QApplication.setFont(old_font)


@pytest.mark.parametrize("points,language,size,action", [
    (9, "en", (540, 620), "default"),
    (14, "fr-FR", (352, 380), "default"),
    (14, "fr-FR", (352, 380), "escape"),
    (14, "fr-FR", (352, 380), "yes"),
])
def test_maximum_parameter_review_preserves_text_footer_and_safe_keyboard(window, tmp_path, points, language, size, action):
    from gui_controls import scrollable_confirmation
    old_language = gui.ui_language.language()
    gui.ui_language.apply_language(language)
    window.setFont(QFont("Segoe UI", points))
    assert window.font().pointSize() == points
    fields = patch_service._EDITABLE_PARAMETER_FAMILIES["launch_control_v30"]
    review = "\n".join(f"  • {gui.ui_language.tr(field['label'])}: 0 → 1" for field in fields)
    warning = "\n\n" + gui.ui_language.tr("WARNING: This patch is marked untested on a vehicle. Parameter validation does not prove the physical behavior is safe.")
    text = gui.ui_language.tr("{0} {1}\n\n{2}\n\nResult SHA-256: {3}{4}\n\nKeep these settings for the next build?",
                              gui.ui_language.tr("Launch Control / 2-step"), "V30", review, "0" * 64, warning)
    errors = []
    destroyed = []

    def inspect():
        dialog = QApplication.activeModalWidget()
        if dialog is None:
            errors.append(AssertionError("Confirmation did not open"))
            return
        dialog.destroyed.connect(lambda: destroyed.append(True))
        try:
            dialog.resize(*size)
            settle()
            body = dialog.findChild(QTextEdit, "confirmation_text")
            no = dialog.findChild(QPushButton, "confirmation_no")
            yes = dialog.findChild(QPushButton, "confirmation_yes")
            assert body.font().pointSize() == points
            assert body.document().defaultFont().pointSize() == points
            assert no.font().pointSize() == yes.font().pointSize() == points
            assert body.toPlainText() == text and len(fields) == 24
            assert body.horizontalScrollBar().maximum() == 0
            assert no.isDefault() and QApplication.focusWidget() is no
            assert no.visibleRegion().boundingRect() == no.rect()
            assert yes.visibleRegion().boundingRect() == yes.rect()
            render(dialog, tmp_path, f"max-review-{language}-{points}-{action}-top")
            cursor = body.textCursor()
            cursor.movePosition(QTextCursor.End)
            body.setTextCursor(cursor)
            body.ensureCursorVisible()
            settle()
            assert body.viewport().rect().contains(body.cursorRect())
            render(dialog, tmp_path, f"max-review-{language}-{points}-{action}-bottom")
            if action == "yes":
                QTest.keyClick(no, Qt.Key_Tab)
                assert QApplication.focusWidget() is yes
                QTest.keyClick(yes, Qt.Key_Return)
            else:
                QTest.keyClick(no, Qt.Key_Escape if action == "escape" else Qt.Key_Return)
        except BaseException as error:
            errors.append(error)
            dialog.reject()

    try:
        QTimer.singleShot(0, inspect)
        result = scrollable_confirmation(window, gui.ui_language.tr("Apply Parameter Changes?"), text, warning=True)
        assert not errors, errors
        assert result is (action == "yes")
        QApplication.sendPostedEvents(None, QEvent.DeferredDelete)
        assert destroyed == [True], "Closed reviews must release their Qt objects"
        assert not window.findChildren(QDialog, "scrollable_confirmation")
    finally:
        gui.ui_language.apply_language(old_language)
