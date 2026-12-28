"""Offline presentation checks; no ECU transport or writer is opened."""

import json
import os
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PyQt5.QtCore import QPoint, QPointF, QSettings, Qt
from PyQt5.QtGui import QFont, QWheelEvent
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication, QInputDialog, QLabel, QMessageBox, QPushButton, QScrollArea, QStyle, QStyleOptionGroupBox, QTabWidget

import backup_manager
import gui
import gui_language as language
from gui_controls import ConfigComboBox
from live_data_view import LiveDataView, parse_log, plot_segments
from tests.test_file_workflow_ui import _header_captions, _title_clearance


@pytest.fixture
def presentation_window(qapp, monkeypatch, tmp_path, request):
    points, tag, width = request.param
    old_font, old_language = qapp.font(), language.language()
    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.IniFormat)
    monkeypatch.setattr(gui.MS41FlashGUI, "_live_settings", staticmethod(lambda: settings))
    monkeypatch.setattr(gui._PanelSplitter, "_settings", lambda _: settings)
    monkeypatch.setattr(gui.MS41FlashGUI, "_refresh_ports", lambda _: None)
    monkeypatch.setattr(gui.DS2Interface, "open", lambda *_: pytest.fail("No transport may open"))
    monkeypatch.setattr(backup_manager, "BACKUP_DIR", str(tmp_path / "backups"))
    monkeypatch.setattr(backup_manager, "INDEX_FILE", str(tmp_path / "backups/index.json"))
    gui.configure_application(qapp)
    qapp.setFont(QFont("Segoe UI", points))
    window = gui.MS41FlashGUI()
    window._request_language(tag)
    assert language.language() == tag
    yield window, width, points, tag
    window._ds2 = None
    window.close()
    window.deleteLater()
    language.apply_language(old_language)
    qapp.setFont(old_font)


PROFILES = [(9, "en", 980), (14, "fr-FR", 980), (14, "fr-FR", 700)]


def _render(page, width, path, *, height=650, inspect=None):
    owner = page.parentWidget()
    tabs = owner.parentWidget() if owner is not None else None
    index = tabs.indexOf(page) if isinstance(tabs, QTabWidget) else -1
    title = tabs.tabText(index) if index >= 0 else ""
    if index >= 0:
        tabs.removeTab(index)
    page.setParent(None)
    page.resize(width, height)
    page.show()
    for _ in range(4):
        QApplication.processEvents()
    assert page.width() == width
    assert page.grab().save(str(path))
    if inspect is not None:
        inspect(page)
    for area in page.findChildren(QScrollArea):
        assert area.horizontalScrollBar().maximum() == 0
    page.hide()
    if index >= 0:
        tabs.insertTab(index, page, title)
    else:
        page.setParent(owner)


def _page_for(window, control):
    return next(window.tabs.widget(i) for i in range(window.tabs.count())
                if window.tabs.widget(i).isAncestorOf(control))


@pytest.mark.parametrize("presentation_window", PROFILES, indirect=True)
def test_adaptations_titles_and_diagnostics_header_captions(presentation_window, tmp_path):
    window, width, points, tag = presentation_window
    fault = gui.ModuleFault("ihka", "Climate Control", 0x1F, "Unknown fault location 0x1F",
                            b"\x1f\xc4\x03", status=0xC4, frequency=3, current=True)
    window._dtcs = [fault]
    window._populate_dtc_table([fault])
    window.dtc_table.selectRow(0)
    _render(window.diag_tabs.widget(0), width, tmp_path / "diagnostics-headers.png", height=650)
    headers = _header_captions(window.dtc_table)
    window._show_adaptations({
        "additive": (0.05, None), "ltft": (-6.25, 2.5), "throttle": 1.25,
        "load": (10, 30, 60, 100), "rpm": tuple(range(400, 6800, 400)),
        "knock_labels": [f"Ignition slot {index + 1}" for index in range(6)],
        "knock": [[[float(row - col) / 4 for col in range(4)] for row in range(16)] for _ in range(6)],
    })
    page = _page_for(window, window.adapt_fuel_table)
    _render(page, width, tmp_path / "adaptations-titles.png", height=470 if points == 9 else 650)
    titles = {"fuel": _title_clearance(window.adapt_fuel_table.parentWidget(), window.adapt_fuel_table),
              "knock": _title_clearance(window.adapt_knock_tabs.parentWidget(), window.adapt_knock_tabs)}
    (tmp_path / "title-header-metrics.json").write_text(json.dumps(
        {"points": points, "language": tag, "titles": titles, "diagnostics": headers,
         "outer": page.verticalScrollBar().maximum()}, indent=2), encoding="utf-8")
    failures = [(name, title) for name, title in titles.items() if title["gap"] < 4]
    failures.extend(("diagnostics header", item) for item in headers if item["width"] < item["required"])
    if points == 9:
        assert page.verticalScrollBar().maximum() == 0
    assert not failures, failures


@pytest.mark.parametrize("presentation_window", PROFILES, indirect=True)
def test_populated_diagnostics_coding_adaptations_and_roughness_fit(presentation_window, tmp_path):
    window, width, points, tag = presentation_window
    fault = gui.ModuleFault(
        "ihka", "Climate Control", 0x1F, "Unknown fault location 0x1F", b"\x1f\xc4\x03",
        status=0xC4, frequency=3, conditions=("Open circuit", "Current", "Intermittent / sporadic"),
        current=True)
    window._dtcs = [fault]
    window._populate_dtc_table([fault])
    window.dtc_table.selectRow(0)
    assert window.dtc_table.font().pointSize() == points
    assert window.dtc_detail.font().pointSize() == points
    assert "raw=0xC4" in window.dtc_detail.toPlainText()
    assert window.dtc_table.item(0, 3).text() == (
        language.tr("Current") + " " + language.tr("· frequency {0}", 3))
    assert language.tr("Open circuit") in window.dtc_detail.toPlainText()
    assert language.tr("Unknown fault location 0x{0}", "1F") in window.dtc_detail.toPlainText()
    faults_page = window.diag_tabs.widget(0)
    _render(faults_page, width, tmp_path / "faults.png")
    if isinstance(faults_page, QScrollArea):
        assert faults_page.verticalScrollBar().maximum() == 0
    assert window.dtc_table.viewport().height() >= window.dtc_table.fontMetrics().lineSpacing() * 4
    detail_group = window.dtc_detail.parentWidget()
    option = QStyleOptionGroupBox()
    detail_group.initStyleOption(option)
    title_rect = detail_group.style().subControlRect(
        QStyle.CC_GroupBox, option, QStyle.SC_GroupBoxLabel, detail_group)
    assert title_rect.height() >= detail_group.fontMetrics().boundingRect(detail_group.title()).height()
    content_top = window.dtc_detail.viewport().mapTo(detail_group, QPoint(0, 0)).y()
    assert title_rect.bottom() < content_top

    window._ecu_program_variant = "MS41.3"
    window._refresh_actuator_tests()
    _render(window.diag_tabs.widget(1), width, tmp_path / "actuator-tests.png")
    for button in window.actuator_buttons.values():
        assert button.width() >= button.sizeHint().width()

    setting = SimpleNamespace(
        key="language", label="Language", description="Choose the language configuration used by this module.", reference="SPRACHE",
        level="basic", toggle=None, choices=(SimpleNamespace(label="English", value="en"),
                                          SimpleNamespace(label="French", value="fr")))
    profile = SimpleNamespace(name="General Module", target="e39_gm3", key="UI.fixture", settings=[setting])
    state = SimpleNamespace(profile=profile, decoded_values={"language": "en"}, recovery_original=None)
    window._show_module_coding_state(state)
    control = window._coding_controls["language"]
    assert isinstance(control, ConfigComboBox)
    assert "padding:0 0 4px 0px" in window._coding_notes["language"].styleSheet()
    coding_page = _page_for(window, control)
    _render(coding_page, width, tmp_path / "coding.png")
    coding_group = window.cb_coding_module.parentWidget()
    coding_layout = coding_group.layout()
    (tmp_path / "coding-metrics.json").write_text(json.dumps({
        "group": {"rect": coding_group.geometry().getRect(), "minimum": coding_group.minimumHeight(),
                  "contents": coding_group.contentsRect().getRect()},
        "layout": {"rect": coding_layout.geometry().getRect(),
                   "hfw": coding_layout.heightForWidth(coding_layout.geometry().width()),
                   "items": [{"rect": coding_layout.itemAt(i).geometry().getRect(),
                              "hfw": coding_layout.itemAt(i).heightForWidth(coding_layout.itemAt(i).geometry().width()),
                              "hint": coding_layout.itemAt(i).sizeHint().height()}
                             for i in range(coding_layout.count())]}
    }, indent=2), encoding="utf-8")
    for above, below in ((window.cb_coding_module, window.btn_read_module_coding),
                         (window.txt_coding_search, window.lbl_module_coding),
                         (window.lbl_module_coding, control)):
        assert (above.mapTo(coding_page, above.rect().bottomRight()).y()
                < below.mapTo(coding_page, below.rect().topLeft()).y())
    control.setEnabled(True)
    center = control.rect().center()
    event = QWheelEvent(QPointF(center), QPointF(control.mapToGlobal(center)),
                        QPoint(), QPoint(0, -120), Qt.NoButton, Qt.NoModifier,
                        Qt.NoScrollPhase, False)
    QApplication.sendEvent(control, event)
    assert control.currentData() == "en"
    QTest.keyClick(control, Qt.Key_Down)
    assert control.currentData() == "fr" and state.decoded_values["language"] == "en"

    window._show_adaptations({
        "additive": (0.05, None), "ltft": (-6.25, 2.5), "throttle": 1.25,
        "load": (10, 30, 60, 100), "rpm": tuple(range(400, 6800, 400)),
        "knock_labels": [f"Ignition slot {i + 1}" for i in range(6)],
        "knock": [[[float(row - col) / 4 for col in range(4)] for row in range(16)] for _ in range(6)],
    })
    assert window.adapt_fuel_table.font().pointSize() == points
    assert window.adapt_fuel_table.item(0, 2).text() == "—"
    assert window.adapt_fuel_table.item(1, 1).text() == "-6.25"
    assert window.adapt_knock_tabs.usesScrollButtons()
    adaptations_page = _page_for(window, window.adapt_fuel_table)
    _render(adaptations_page, width, tmp_path / "adaptations.png")
    if isinstance(adaptations_page, QScrollArea):
        assert adaptations_page.verticalScrollBar().maximum() == 0
    (tmp_path / "adaptation-metrics.json").write_text(json.dumps({
        name: {"height": widget.height(), "minimum": widget.minimumHeight(),
               "minimum_hint": widget.minimumSizeHint().height(), "hint": widget.sizeHint().height()}
        for name, widget in (("fuel", window.adapt_fuel_table), ("fuel_group", window.adapt_fuel_table.parentWidget()),
                             ("knock", window._adapt_knock_tables[0]), ("knock_group", window.adapt_knock_tabs.parentWidget()))
    }, indent=2), encoding="utf-8")
    assert window._adapt_knock_tables[0].viewport().height() >= window.adapt_fuel_table.fontMetrics().lineSpacing() * 4
    assert window.adapt_fuel_table.verticalScrollBar().maximum() == 0

    for index in range(8):
        window.roughness_view.add_sample(index, (0, -2, 4, None, -20, 12))
    window.roughness_view.set_unavailable()
    assert "history" in window.roughness_view.chart.accessibleDescription().lower() or tag != "en"
    _render(window.diag_tabs.widget(2), width, tmp_path / "roughness.png")


@pytest.mark.parametrize("presentation_window", PROFILES, indirect=True)
def test_live_graph_metrics_scrolling_and_original_samples_survive_reflow(presentation_window, tmp_path):
    window, width, points, tag = presentation_window
    view = window.live_view
    payload = parse_log(b"Time,Engine RPM,Coolant Temp,Custom [mV]\n"
                        b"0,999,-20,-123456\n1,1000,0,\n2,10000,80,123456\n")
    view.load(payload)
    view.set_selected_channels(["Engine RPM", "Coolant Temp", "Custom"])
    view.tabs.setCurrentIndex(1)
    _render(_page_for(window, view), width, tmp_path / "live-graphs.png")
    left, right = view.plot.plot_margins()
    start, end = view.time_range()
    assert view.plot._time_at(left) == pytest.approx(start)
    assert view.plot._time_at(view.plot.width() - right) == pytest.approx(end)
    assert view.plot.row_height() >= view.plot.fontMetrics().lineSpacing() * 5
    assert view.series["Custom"]["values"] == [-123456., None, 123456.]
    assert len(list(plot_segments(view.times, view.series["Custom"]["values"], 0, 3, 600))) == 2
    view.tabs.setCurrentIndex(2)
    _render(_page_for(window, view), width, tmp_path / "live-instruments.png")
    selector = view.gauges.presentation_controls["Engine RPM"]
    assert isinstance(selector, ConfigComboBox)
    before = selector.currentData()
    center = selector.rect().center()
    event = QWheelEvent(QPointF(center), QPointF(selector.mapToGlobal(center)),
                        QPoint(), QPoint(0, -120), Qt.NoButton, Qt.NoModifier,
                        Qt.NoScrollPhase, False)
    QApplication.sendEvent(selector, event)
    assert selector.currentData() == before


@pytest.mark.parametrize("presentation_window", [(14, "fr-FR", 700)], indirect=True)
def test_transmission_recovery_chooser_defaults_to_cancel(presentation_window, monkeypatch):
    window, *_ = presentation_window
    def inspect(box):
        assert box.defaultButton() is box.button(QMessageBox.Cancel)
        assert box.escapeButton() is box.button(QMessageBox.Cancel)
        return QMessageBox.Cancel
    monkeypatch.setattr(QMessageBox, "exec_", inspect)
    assert window._choose_transmission_recovery_action(None) is None


@pytest.mark.parametrize("presentation_window", [(14, "fr-FR", 700)], indirect=True)
def test_saved_log_translated_footer_pages_exact_samples_in_a_short_window(
        presentation_window, monkeypatch, tmp_path):
    import live_log
    from live_data_view import show_log

    window, *_ = presentation_window
    monkeypatch.setattr(live_log, "_PAGE_ROWS", 2)
    path = tmp_path / "offline.csv"
    path.write_text("Time,Engine RPM\n0,800\n1,\n2,950\n", encoding="utf-8")
    dialog = show_log(window, path)
    try:
        dialog.resize(600, 450)
        QApplication.processEvents()
        view = dialog.findChild(LiveDataView)
        actions = {button.text(): button for button in dialog.findChildren(QPushButton)}
        previous = actions[language.tr("Previous page")]
        following = actions[language.tr("Next page")]
        close = actions[language.tr("Close")]
        assert view.times == [0., 1.]
        following.click()
        assert view.times == [2.] and view.sample_text("Engine RPM") == "950"
        previous.click()
        assert view.series["Engine RPM"]["values"] == [800., None]
        for action in (previous, following, close):
            assert dialog.rect().contains(action.mapTo(dialog, action.rect().bottomRight()))
        assert dialog.width() == 600 and dialog.height() == 450
        assert dialog.grab().save(str(tmp_path / "saved-log-fr14-short.png"))
    finally:
        dialog.close()


@pytest.mark.parametrize("presentation_window", [(14, "fr-FR", 700)], indirect=True)
def test_translated_adaptation_picker_keeps_original_group_and_feedback(
        presentation_window, monkeypatch):
    window, *_ = presentation_window
    selected = []
    window._ds2 = SimpleNamespace(adaptation_groups={"Idle": 1, "Lambda": 2},
                                  clear_adaptations=lambda groups: selected.extend(groups))
    monkeypatch.setattr(window, "_show_adaptations", lambda values: None)
    monkeypatch.setattr("ms42_ms43_live.read_adaptations", lambda *a, **kw: {"values": []})

    def choose(parent, title, label, choices, *args):
        assert choices == [language.tr("All listed adaptations"), language.tr("Idle"), language.tr("Lambda")]
        return choices[1], True

    def confirm(parent, title, text, buttons, default):
        assert default == QMessageBox.No
        assert language.tr("Idle").lower() in text
        return QMessageBox.Yes

    def run(task, on_success, on_failure):
        on_success(task(lambda *a: None, lambda *a: None))

    monkeypatch.setattr(QInputDialog, "getItem", choose)
    monkeypatch.setattr(QMessageBox, "question", confirm)
    monkeypatch.setattr(window, "_run_state_changing_task", run)
    window._ms42_ms43_adaptations()
    assert selected == ["Idle"]
    assert window.lbl_adapt_status.text() == language.tr(
        "{0} reset accepted. Displayed values refreshed.", language.tr("Idle"))


@pytest.mark.parametrize("presentation_window,height", [
    ((9, "en", 980), 650), ((14, "fr-FR", 980), 650),
    ((14, "fr-FR", 700), 650), ((14, "fr-FR", 700), 320),
], indirect=["presentation_window"])
def test_live_scroll_owner_keeps_controls_and_data_reachable(presentation_window, height, tmp_path):
    window, width, points, tag = presentation_window
    view = window.live_view
    payload = parse_log(b"Time,Engine RPM,Coolant Temp,Custom [mV],A [V],B [V],C [V],D [V],E [V]\n"
                        b"0,999,-20,-123456,1,2,3,4,5\n1,1000,0,,2,3,4,5,6\n"
                        b"2,10000,80,123456,3,4,5,6,7\n")
    view.load(payload)
    names = list(view.series)
    view.set_selected_channels(names)
    view.slider.setValue(1)
    view.tabs.setCurrentIndex(1)
    page = _page_for(window, view)
    graph_area = view.tabs.widget(1)
    measurements = {"font_points": points, "language": tag, "width": width, "height": height}

    def inspect_graph(page):
        assert page.height() == height
        assert isinstance(page, QScrollArea)
        outer = page.verticalScrollBar()
        inner = graph_area.verticalScrollBar()
        measurements.update(graph_viewport_height=graph_area.viewport().height(),
                            outer_scroll_max=outer.maximum(), graph_scroll_max=inner.maximum(),
                            body_height=page.widget().height(), body_minimum=page.widget().minimumSizeHint().height(),
                            view_minimum=view.minimumSizeHint().height(),
                            view_minimum_hfw=view.layout().minimumHeightForWidth(view.width()),
                            view_hfw=view.layout().heightForWidth(view.width()),
                            body_minimum_hfw=page.widget().layout().minimumHeightForWidth(page.widget().width()))
        (tmp_path / "scroll-metrics.json").write_text(json.dumps(measurements, indent=2), encoding="utf-8")
        assert inner.maximum() > 0
        minimum_data_height = 300 if points == 9 else 200
        if height == 650:
            assert outer.maximum() == 0
            assert graph_area.viewport().height() >= minimum_data_height
        else:
            assert outer.maximum() > 0
        assert len({button.mapTo(view, QPoint()).y() for button in view.time_buttons}) == 1
        before = (graph_area.viewport().height(), outer.maximum(), inner.maximum())
        page.resize(width + 80, height + 80)
        for _ in range(4):
            QApplication.processEvents()
        page.resize(width, height)
        for _ in range(4):
            QApplication.processEvents()
        assert (graph_area.viewport().height(), outer.maximum(), inner.maximum()) == before
        inner.setValue(inner.maximum())
        page.ensureWidgetVisible(window.btn_live_stop, 0, 0)
        QApplication.processEvents()
        stop = window.btn_live_stop
        assert page.viewport().rect().contains(stop.mapTo(page.viewport(), stop.rect().topLeft()))
        assert page.viewport().rect().contains(stop.mapTo(page.viewport(), stop.rect().bottomRight()))
        assert stop.width() >= stop.sizeHint().width()
        assert window.btn_live_start.width() >= window.btn_live_start.sizeHint().width()
        assert view.selected_channels() == names and view.cursor == 1
        assert view.series["Custom"]["values"] == [-123456., None, 123456.]
        measurements.update(graph_viewport_height=before[0], outer_scroll_max=before[1],
                            graph_scroll_max=before[2], channels_height=view.channels.viewport().height())
        inner.setValue(0)
        outer.setValue(0)

    _render(page, width, tmp_path / "live-graphs-scroll.png", height=height, inspect=inspect_graph)
    view.tabs.setCurrentIndex(0)

    def inspect_values(page):
        if height == 650:
            assert page.verticalScrollBar().maximum() == 0
            assert (view.table.viewport().height() + view.table.horizontalHeader().height()
                    >= measurements["graph_viewport_height"])
        assert view.table.item(2, 1).text() == "—"
        measurements["table_viewport_height"] = view.table.viewport().height()
        clicked = []
        window.btn_live_stop.clicked.connect(lambda: clicked.append(True))
        window.btn_live_stop.setEnabled(True)
        page.ensureWidgetVisible(window.btn_live_stop, 0, 0)
        QTest.mouseClick(window.btn_live_stop, Qt.LeftButton)
        assert clicked == [True]
        assert view.selected_channels() == names

    _render(page, width, tmp_path / "live-values-scroll.png", height=height, inspect=inspect_values)
    (tmp_path / "scroll-metrics.json").write_text(json.dumps(measurements, indent=2), encoding="utf-8")


@pytest.mark.parametrize("presentation_window,window_height", [
    ((9, "en", 980), 740), ((14, "fr-FR", 980), 740),
], indirect=["presentation_window"])
def test_live_full_window_preserves_data_height_and_local_scrolling(
        presentation_window, window_height, tmp_path):
    window, width, points, tag = presentation_window
    view = window.live_view
    view.load(parse_log(b"Time,Engine RPM,Coolant Temp,Custom [mV]\n"
                        b"0,999,-20,-123456\n1,1000,0,\n2,10000,80,123456\n"))
    view.set_selected_channels(["Engine RPM", "Coolant Temp", "Custom"])
    view.tabs.setCurrentIndex(1)
    page = _page_for(window, view)
    window.tabs.setCurrentWidget(page)
    window.resize(width, window_height)
    window.show()
    for _ in range(6):
        QApplication.processEvents()
    graph = view.tabs.widget(1)
    measurements = {"font_points": points, "language": tag, "window_width": window.width(),
                    "window_height": window.height(), "page_height": page.height(),
                    "page_outer_scroll_max": page.verticalScrollBar().maximum(),
                    "graph_viewport_height": graph.viewport().height(),
                    "graph_scroll_max": graph.verticalScrollBar().maximum()}
    (tmp_path / "window-metrics.json").write_text(json.dumps(measurements, indent=2), encoding="utf-8")
    assert window.grab().save(str(tmp_path / "window-live-graphs.png"))
    assert window.width() == width and window.height() == window_height
    if points == 9:
        assert page.verticalScrollBar().maximum() == 0
        assert graph.viewport().height() >= 200
    assert page.horizontalScrollBar().maximum() == 0
    page.ensureWidgetVisible(window.btn_live_stop, 0, 0)
    assert page.viewport().rect().contains(
        window.btn_live_stop.mapTo(page.viewport(), window.btn_live_stop.rect().bottomRight()))
    assert window.btn_live_stop.width() >= window.btn_live_stop.sizeHint().width()
    assert window.btn_live_start.width() >= window.btn_live_start.sizeHint().width()
    assert view.series["Custom"]["values"] == [-123456., None, 123456.]
