"""Focused Windows file-workflow layout and draft-continuity checks."""

import json
from types import SimpleNamespace

import pytest
from PyQt5.QtCore import QEvent, QPoint, QPointF, QRect, QTimer, Qt
from PyQt5.QtGui import QFont, QFontMetrics, QMouseEvent
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication, QDialog, QFileDialog, QHeaderView, QMessageBox, QStyle, QStyleOptionGroupBox, QTableWidgetItem

import gui
import gui_language
from library_browser import LibraryBrowser
from tests.test_ms42_ms43_desktop import window  # noqa: F401
from tests.test_ms42_ms43_config_patches import patch_image


def _title_clearance(group, child):
    option = QStyleOptionGroupBox()
    group.initStyleOption(option)
    title = group.style().subControlRect(QStyle.CC_GroupBox, option, QStyle.SC_GroupBoxLabel, group)
    child_top = child.mapTo(group, QPoint()).y()
    return {"title": title.getRect(), "title_bottom": title.bottom(), "child_top": child_top,
            "gap": child_top - title.bottom() - 1, "contents_top": group.contentsRect().top(),
            "layout_top": group.layout().geometry().top(), "margin_top": group.layout().contentsMargins().top()}


def _header_captions(table):
    header = table.horizontalHeader()
    font = QFont(header.font())
    font.setBold(True)
    metrics = QFontMetrics(font)
    return [{"caption": table.horizontalHeaderItem(column).text(), "width": table.columnWidth(column),
             "required": metrics.horizontalAdvance(table.horizontalHeaderItem(column).text()) + 10,
             "tooltip": table.horizontalHeaderItem(column).toolTip()}
            for column in range(table.columnCount())]


@pytest.mark.parametrize("family", ["MS41", "MS42", "MS43"])
@pytest.mark.parametrize("action", ["close", "replace"])
def test_config_discard_guard_preserves_draft_until_confirmed(window, monkeypatch, tmp_path, family, action):
    source = bytes(24 * 1024) if family == "MS41" else patch_image(family)
    original, replacement = tmp_path / "Original.bin", tmp_path / "Replacement.bin"
    assert window._load_config_from_path(str(original), source)
    boxes = window._config_combos if family == "MS41" else window._ms42_ms43_config_combos
    field = boxes["Transmission" if family == "MS41" else "Electrical cooling fan"]
    field.setCurrentIndex((field.currentIndex() + 1) % field.count())
    pending = window._config_selection()
    questions = []
    monkeypatch.setattr(QMessageBox, "question", lambda *args: questions.append(args) or QMessageBox.No)
    if action == "close":
        window._on_config_close()
    else:
        assert window._load_config_from_path(str(replacement), source) is False
    assert questions and window._config_path == str(original)
    assert window._config_selection() == pending and bytes(window._config_data) == source
    monkeypatch.setattr(QMessageBox, "question", lambda *args: QMessageBox.Yes)
    if action == "close":
        window._on_config_close()
        assert window._config_data is None
    else:
        assert window._load_config_from_path(str(replacement), source)
        assert window._config_path == str(replacement)
        assert window._config_selection() == window._saved_config_selection


def test_bins_refresh_restores_selection_filter_and_scroll(window, monkeypatch, tmp_path):
    from PyQt5.QtWidgets import QInputDialog

    for index in range(35):
        window._backup_mgr.add_data(bytes(24 * 1024), f"Test image {index:02d}.bin", notes="keep")
    window._refresh_backup_table()
    window.tabs.setCurrentIndex(window._backup_tab_index)
    window.resize(980, 740)
    window.show()
    QApplication.processEvents()
    window._backup_search.setText("keep")
    window.backup_table.selectRow(20)
    window.backup_table.scrollToItem(window.backup_table.item(20, 1))
    QApplication.processEvents()
    selected = window._selected_backup()
    identity = (selected.filename, selected.sha256)
    scroll = window.backup_table.verticalScrollBar().value()
    window._refresh_backup_table()
    assert (window._selected_backup().filename, window._selected_backup().sha256) == identity
    assert window.backup_table.verticalScrollBar().value() == scroll
    assert window._backup_search.text() == "keep"
    monkeypatch.setattr(QInputDialog, "getText", lambda *args, **kw: ("Renamed image.bin", True))
    window._on_backup_rename()
    assert window._selected_backup().filename.endswith("Renamed image.bin")
    assert window._selected_backup().sha256 == identity[1]
    window.tabs.setCurrentIndex(window._config_tab_index)
    window.tabs.setCurrentIndex(window._backup_tab_index)
    assert window._selected_backup().filename.endswith("Renamed image.bin")
    assert window._backup_search.text() == "keep"
    window._backup_mgr.create_folder("Original folder")
    selected = window._selected_backup()
    moved = window._backup_mgr.update_folder_exact(selected.filename, selected.sha256, "Original folder")
    window._refresh_backup_table(selected=[(moved.filename, moved.sha256)])
    window.cb_backup_folder.setCurrentIndex(window.cb_backup_folder.findData("Original folder"))
    monkeypatch.setattr(QInputDialog, "getText", lambda *args, **kw: ("Renamed folder", True))
    window._on_backup_rename_folder()
    assert window._selected_backup().filename == "Renamed folder/Renamed image.bin"
    assert window.cb_backup_folder.currentData() == "Renamed folder"
    assert window._backup_search.text() == "keep"


@pytest.mark.parametrize("method,title", [
    ("_on_extract_partial", "Extraction Failed"), ("_on_merge_partial", "Merge Failed"),
    ("_on_check_file", "Checksum Verification Unavailable"),
    ("_on_fix_file", "Checksum Correction Unavailable"),
])
def test_file_read_failure_has_task_context(window, monkeypatch, tmp_path, method, title):
    missing = tmp_path / "No longer present.bin"
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *args: (str(missing), ""))
    warnings = []
    monkeypatch.setattr(QMessageBox, "warning", lambda owner, heading, detail: warnings.append((heading, detail)))
    getattr(window, method)()
    assert warnings and warnings[0][0] == title
    assert missing.name in warnings[0][1]


@pytest.mark.parametrize("points", [9, 14])
def test_analyzer_detail_height_tracks_content_and_keeps_long_text(window, points):
    detail = gui._AnalyzerDetailText(4)
    detail.setFont(QFont("Consolas", points))
    detail.resize(700, 80)
    detail.setPlainText("Program checksum: valid")
    detail.show()
    for _ in range(3):
        QApplication.processEvents()
    short_height = detail.height()
    long_text = "\n".join(f"Checksum detail {index:02d}: all bytes retained" for index in range(20))
    detail.setPlainText(long_text)
    for _ in range(3):
        QApplication.processEvents()
    assert detail.height() > short_height
    assert detail.height() <= detail.fontMetrics().lineSpacing() * 4 + 20
    assert detail.verticalScrollBar().maximum() > 0
    assert detail.toPlainText() == long_text
    detail.setPlainText("Program checksum: valid")
    for _ in range(3):
        QApplication.processEvents()
    assert detail.height() == short_height
    detail.resize(100, detail.height())
    for _ in range(3):
        QApplication.processEvents()
    assert detail.height() > short_height
    detail.resize(700, detail.height())
    for _ in range(3):
        QApplication.processEvents()
    assert detail.height() == short_height
    detail.close()


@pytest.mark.parametrize("points,tag,width,height", [(9, "en", 980, 740), (14, "en", 980, 740),
                                                     (14, "fr-FR", 768, 576)])
def test_analyzer_bins_title_clearance_and_header_captions(window, tmp_path, points, tag, width, height):
    from tests.test_gui_smoke import _synthetic_id12_full

    old_font, old_language = QApplication.font(), gui_language.language()
    view = None
    try:
        QApplication.setFont(QFont("Segoe UI", points))
        view = gui.MS41FlashGUI()
        gui_language.apply_language(tag)
        view.resize(width, height)
        view.show()
        source = _synthetic_id12_full()
        view._show_analysis(source, "Populated header review.bin")
        view._analyzer_params = [("Engine limits", f"Parameter {index}", str(index * 125), "RPM") for index in range(12)]
        view._analyzer_counts = (12, 0)
        view._apply_analyzer_filter()
        page = next(view.tabs.widget(index) for index in range(view.tabs.count())
                    if view.tabs.widget(index).isAncestorOf(view.scalar_table))
        view.tabs.setCurrentWidget(page)
        for _ in range(8):
            QApplication.processEvents()
        page.ensureWidgetVisible(view.analyzer_warns_group, 0, 0)
        for _ in range(4):
            QApplication.processEvents()
        assert page.grab().save(str(tmp_path / "analyzer-status.png"))
        title = _title_clearance(view.analyzer_warns_group, view.analyzer_warns)
        analyzer_headers = _header_captions(view.scalar_table)
        analyzer_outer = page.verticalScrollBar().maximum()
        page.ensureWidgetVisible(view.scalar_table, 0, 0)
        assert page.grab().save(str(tmp_path / "analyzer-headers.png"))
        for index in range(3):
            view._backup_mgr.add_data(source, f"Header review revision-{index:03d}.bin", notes=f"Sample {index}")
        view.tabs.setCurrentIndex(view._backup_tab_index)
        for _ in range(8):
            QApplication.processEvents()
        bins_page = view.tabs.currentWidget()
        bins_page.ensureWidgetVisible(view.backup_table, 0, 0)
        assert bins_page.grab().save(str(tmp_path / "bins-headers.png"))
        bins_headers = _header_captions(view.backup_table)
        (tmp_path / "title-header-metrics.json").write_text(json.dumps(
            {"points": points, "language": tag, "warning": title, "analyzer": analyzer_headers,
             "bins": bins_headers, "analyzer_outer": analyzer_outer,
             "bins_outer": bins_page.verticalScrollBar().maximum()}, indent=2), encoding="utf-8")
        failures = []
        if title["gap"] < 4:
            failures.append(("warning title clearance", title))
        for name, headers in (("Analyzer", analyzer_headers), ("Bins", bins_headers)):
            failures.extend((name, item) for item in headers if item["width"] < item["required"])
        if points == 9:
            assert analyzer_outer == 0
            assert bins_page.verticalScrollBar().maximum() == 0
        assert not failures, failures
        if points == 9:
            view.tabs.setCurrentWidget(page)
            group = view.analyzer_warns_group
            original = QFont(group.font())
            enlarged = QFont(original)
            enlarged.setPointSize(14)
            group.setFont(enlarged)
            for _ in range(8):
                QApplication.processEvents()
            assert _title_clearance(group, view.analyzer_warns)["gap"] >= 4
            group.setFont(original)
            for _ in range(8):
                QApplication.processEvents()
            returned = _title_clearance(group, view.analyzer_warns)
            assert (returned["gap"], returned["margin_top"]) == (title["gap"], title["margin_top"])
            assert not group._title_timer.isActive()
    finally:
        if view is not None:
            view.close()
            view.deleteLater()
        gui_language.apply_language(old_language)
        QApplication.setFont(old_font)


def test_header_caption_updates_preserve_manual_column_widths(window, tmp_path):
    popup = gui.AnalyzerParametersWindow(window)
    tables = (window.scalar_table, window.backup_table, window.dtc_table, popup.table)
    previous = gui_language.language()
    try:
        gui_language.apply_language("en")
        for _ in range(8):
            QApplication.processEvents()
        initial = {table: [table.columnWidth(column) for column in range(table.columnCount())] for table in tables}
        for table in tables:
            table.setFont(QFont("Consolas", 14))
        gui_language.apply_language("fr-FR")
        for _ in range(8):
            QApplication.processEvents()
        for table in tables:
            for item in _header_captions(table):
                assert item["width"] >= item["required"], item
                assert item["tooltip"] == item["caption"]
        window.resize(980, 740)
        window.show()
        manual = []
        for table in tables:
            if table is popup.table:
                popup.show()
            else:
                page = next(window.tabs.widget(index) for index in range(window.tabs.count())
                            if window.tabs.widget(index).isAncestorOf(table))
                window.tabs.setCurrentWidget(page)
            for _ in range(8):
                QApplication.processEvents()
            header = table.horizontalHeader()
            before = table.columnWidth(0)
            start = QPoint(header.sectionViewportPosition(0) + before - 1, header.height() // 2)
            finish = start + QPoint(37, 0)
            QTest.mousePress(header.viewport(), Qt.LeftButton, pos=start)
            QApplication.sendEvent(header.viewport(), QMouseEvent(
                QEvent.MouseMove, QPointF(finish), QPointF(header.viewport().mapToGlobal(finish)),
                Qt.NoButton, Qt.LeftButton, Qt.NoModifier))
            QTest.mouseRelease(header.viewport(), Qt.LeftButton, pos=finish)
            for _ in range(8):
                QApplication.processEvents()
            assert table.columnWidth(0) > before
            manual.append((table, table.columnWidth(0)))
        gui_language.apply_language("en")
        for table in tables:
            table.setFont(QFont("Consolas", 9))
            table.setRowCount(40)
        for _ in range(8):
            QApplication.processEvents()
        assert [(table.columnWidth(0), width) for table, width in manual] == [(width, width) for _, width in manual]
        for table in tables:
            assert all(item["tooltip"] == item["caption"] for item in _header_captions(table))
            for column in range(1, table.columnCount()):
                if table.horizontalHeader().sectionResizeMode(column) == QHeaderView.Interactive:
                    assert table.columnWidth(column) == initial[table][column]
            assert not any(timer.isActive() for timer in table.findChildren(QTimer))
    finally:
        popup.close()
        gui_language.apply_language(previous)


@pytest.mark.parametrize("points,language,width,height", [(9, "en", 980, 740),
                                                          (14, "en", 980, 740),
                                                          (14, "fr-FR", 768, 576)])
def test_file_pages_fit_and_restore_at_text_sizes(window, tmp_path, points, language, width, height):
    from tests.test_gui_smoke import _synthetic_id12_full

    old_language = gui_language.language()
    try:
        gui_language.apply_language(language)
        QApplication.setFont(QFont("Segoe UI", points))
        view = gui.MS41FlashGUI()
        gui_language.apply_language(language)
        view.resize(width, height)
        view.show()
        source = _synthetic_id12_full()
        view._load_config_from_path("An unusually long configuration filename revision-002.bin", source)
        view.tabs.setCurrentIndex(view._config_tab_index)
        for _ in range(3):
            QApplication.processEvents()
        page = view.tabs.widget(view._config_tab_index)
        assert page.grab().save(str(tmp_path / f"config-ms41-{language}-{points}.png"))
        scroll = view._config_scroll
        body = scroll.widget()
        assert body.width() <= scroll.viewport().width()
        for group in view._config_section_groups.values():
            assert group.grid.verticalSpacing() == 8
            for row, label, combo in group.fields:
                assert combo.height() >= 28
                assert label.height() >= label.heightForWidth(label.width())
                assert combo.mapTo(body, combo.rect().topRight()).x() < body.width()
        scroll.ensureWidgetVisible(view._config_combos["VANOS"])
        QApplication.processEvents()
        assert page.grab().save(str(tmp_path / f"config-ms41-fields-{language}-{points}.png"))
        scroll.ensureWidgetVisible(list(view._config_combos.values())[-1])
        QApplication.processEvents()
        assert page.grab().save(str(tmp_path / f"config-ms41-program-{language}-{points}.png"))
        def geometry():
            return [(box.mapTo(body, QPoint()).x(), box.mapTo(body, QPoint()).y(), box.size())
                    for box in view._config_combos.values()]
        initial = geometry()
        view.resize(1200, height)
        for _ in range(3):
            QApplication.processEvents()
        view.resize(width, height)
        for _ in range(3):
            QApplication.processEvents()
        assert geometry() == initial
        assert view._load_config_from_path("MS43 configuration.bin", patch_image("MS43"))
        QApplication.processEvents()
        assert page.grab().save(str(tmp_path / f"config-ms43-{language}-{points}.png"))
        scroll.ensureWidgetVisible(view._ms42_ms43_config_table)
        QApplication.processEvents()
        assert page.grab().save(str(tmp_path / f"config-ms43-fields-{language}-{points}.png"))
        view._show_analysis(source, "Long calibration name revision-002.bin")
        view._analyzer_params = [("Engine limits", f"Synthetic calibration parameter {index:02d}",
                                  f"{index * 125}.25", "RPM") for index in range(1, 13)]
        view._analyzer_counts = (12, 0)
        view._apply_analyzer_filter()
        view.tabs.setCurrentIndex(next(i for i in range(view.tabs.count())
                                      if view.tabs.widget(i).isAncestorOf(view.scalar_table)))
        for _ in range(4):
            QApplication.processEvents()
        assert "revision-002.bin" in view.analyzer_source_label.text()
        assert view.analyzer_source_label.toolTip().endswith("revision-002.bin")
        assert view.scalar_table.font().pointSize() == points
        assert view.tabs.currentWidget().grab().save(str(tmp_path / f"analyzer-{language}-{points}.png"))
        analyzer_page = view.tabs.currentWidget()
        analyzer_page.ensureWidgetVisible(view.scalar_table)
        QApplication.processEvents()
        assert view.tabs.currentWidget().grab().save(str(tmp_path / f"analyzer-data-{language}-{points}.png"))
        for revision in range(3):
            view._backup_mgr.add_data(source, f"Long calibration comparison name revision-{revision:03d}.bin",
                                      folder="Configured", notes=f"Configuration {revision}")
        view.tabs.setCurrentIndex(view._backup_tab_index)
        for _ in range(4):
            QApplication.processEvents()
        assert view.backup_table.font().pointSize() == points
        assert view.tabs.currentWidget().grab().save(str(tmp_path / f"bins-{language}-{points}.png"))
        bins_page = view.tabs.currentWidget()
        bins_page.ensureWidgetVisible(view.backup_table)
        QApplication.processEvents()
        assert view.tabs.currentWidget().grab().save(str(tmp_path / f"bins-data-{language}-{points}.png"))
        metrics = []
        for name, data_page, table in (("Analyzer", analyzer_page, view.scalar_table),
                                       ("Bins", bins_page, view.backup_table)):
            view.tabs.setCurrentWidget(data_page)
            for _ in range(4):
                QApplication.processEvents()
            outer_before = data_page.verticalScrollBar().maximum()
            internal_before = table.verticalScrollBar().maximum()
            metrics.append(f"{name}: viewport={data_page.viewport().size()}, "
                           f"outer={outer_before}, table={table.viewport().size()}, "
                           f"internal={internal_before}")
            (tmp_path / "layout-metrics.txt").write_text("\n".join(metrics), encoding="utf-8")
            table.setRowCount(120)
            for row in range(12, 120):
                table.setItem(row, 1, QTableWidgetItem(f"Long populated entry {row:03d}"))
            for _ in range(4):
                QApplication.processEvents()
            assert data_page.verticalScrollBar().maximum() == outer_before
            assert table.verticalScrollBar().maximum() > internal_before
            data_page.ensureWidgetVisible(table)
            QApplication.processEvents()
            assert not table.visibleRegion().isEmpty()
            if name == "Analyzer" and points == 9:
                assert outer_before == 0
            if name == "Bins":
                assert table.viewport().height() >= 2 * table.verticalHeader().defaultSectionSize()
                if language == "en":
                    assert outer_before == 0
                    assert table.viewport().height() >= 3 * table.verticalHeader().defaultSectionSize()
        (tmp_path / "layout-metrics.txt").write_text("\n".join(metrics), encoding="utf-8")
        partial = next(view.tabs.widget(i) for i in range(view.tabs.count())
                       if view.tabs.widget(i).isAncestorOf(view.chk_merge_fix))
        view.tabs.setCurrentWidget(partial)
        QApplication.processEvents()
        assert partial.grab().save(str(tmp_path / f"partial-{language}-{points}.png"))
    finally:
        gui_language.apply_language(old_language)


def test_secondary_file_dialogs_fit_short_work_area(window, monkeypatch, tmp_path):
    previous = gui_language.language()
    try:
        gui_language.apply_language("fr-FR")
        QApplication.setFont(QFont("Segoe UI", 14))
        area = QRect(0, 0, 576, 432)
        monkeypatch.setattr(window, "screen", lambda: SimpleNamespace(availableGeometry=lambda: area))
        browser = LibraryBrowser(window, "Logs", [tmp_path])
        browser.show()
        QApplication.processEvents()
        QApplication.processEvents()
        assert browser.grab().save(str(tmp_path / "library-french14-short.png"))
        assert browser.frameGeometry().width() <= area.width()
        assert browser.frameGeometry().height() <= area.height()
        actions = browser.findChild(gui.AdaptiveDialogActions)
        (tmp_path / "library-metrics.txt").write_text(
            f"available={actions.width()}, longest={max(button.sizeHint().width() for button in actions.buttons)}, "
            f"footer_height={actions.height()}, tree_height={browser.tree.height()}", encoding="utf-8")
        assert all(button.visibleRegion().boundingRect() == button.rect() for button in actions.buttons), [
            (button.text(), button.geometry().getRect(), button.visibleRegion().boundingRect().getRect())
            for button in actions.buttons]
        assert len({(button.width(), button.height()) for button in actions.buttons}) == 1
        assert actions.height() == 2 * actions.buttons[0].height() + 8
        scroll = browser.findChild(gui.AdaptivePageScrollArea, "library_scroll")
        assert scroll.verticalScrollBar().maximum() == 0
        browser.close()
        for name in ("A.bin", "B.bin"):
            window._backup_mgr.add_data(bytes(24 * 1024), name)
        window._refresh_backup_table()
        selection = window.backup_table.selectionModel()
        for row in range(2):
            selection.select(window.backup_table.model().index(row, 0), selection.Select | selection.Rows)
        monkeypatch.setattr(gui.bin_compare, "compare_entries", lambda *args, **kw: "File A\nFile B\nSame data")
        def inspect(dialog):
            dialog.show()
            QApplication.processEvents()
            assert dialog.frameGeometry().width() <= area.width()
            assert dialog.frameGeometry().height() <= area.height()
            actions = dialog.findChild(gui.AdaptiveDialogActions)
            assert actions.buttons[0].size() == actions.buttons[1].size()
            assert all(button.visibleRegion().boundingRect() == button.rect() for button in actions.buttons)
            assert dialog.grab().save(str(tmp_path / "compare-french14-short.png"))
            return QDialog.Rejected
        monkeypatch.setattr(QDialog, "exec_", inspect)
        window._on_backup_compare()
    finally:
        gui_language.apply_language(previous)
