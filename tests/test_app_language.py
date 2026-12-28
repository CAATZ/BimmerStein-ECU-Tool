"""Focused offline checks for the Windows language selector and shared technical text."""
from io import StringIO
from pathlib import Path
from types import SimpleNamespace

import pytest

pytest.importorskip("PyQt5")
from PyQt5.QtCore import QPoint, QSettings, QTimer
from PyQt5.QtGui import QFont
from PyQt5.QtWidgets import QApplication, QComboBox, QDialogButtonBox, QLineEdit, QPushButton
from PyQt5.QtWidgets import QLabel, QMenu, QMessageBox, QStyle, QStyleOptionComboBox

import gui
import gui_language
from dtc import format_dtc_table
from operator_text import OperatorText


@pytest.fixture
def localized_window(qapp, monkeypatch, tmp_path):
    settings = QSettings(str(tmp_path / "language.ini"), QSettings.IniFormat)
    monkeypatch.setattr(gui.MS41FlashGUI, "_live_settings", staticmethod(lambda: settings))
    monkeypatch.setattr(gui.MS41FlashGUI, "_refresh_ports", lambda self: None)
    window = gui.MS41FlashGUI()
    yield qapp, window, settings
    window._log_file = None
    window._ds2 = None
    monkeypatch.setattr(window, "_confirm_close_drafts", lambda: True)
    window.close()
    gui_language.apply_language("en")


def test_language_changes_preserve_chart_labels_recovery_family_and_action_sizes(localized_window):
    app, window, _ = localized_window
    window.resize(800, 600)
    window.show()
    window.tabs.setCurrentWidget(window._info_scroll.parentWidget())
    for tag in ("es-MX", "fr-FR", "en"):
        window._request_language(tag)
        app.processEvents()
        for button in window._info_action_buttons:
            assert button.width() >= button.sizeHint().width()
        assert window._info_action_buttons[-1].geometry().right() <= window._info_scroll.viewport().width()
        assert window.roughness_modes.tabText(0) == gui_language.tr("Box plots")
        assert gui_language.tr("Cylinder {0}", 2) in window.roughness_view.chart.accessibleDescription()
        assert window.spin_interval.specialValueText() == gui_language.tr("Maximum rate")
        assert window.live_view.tabs.tabText(1) == gui_language.tr("Graphs")
        assert window.live_view.position.text() == gui_language.tr("No samples")
        for family in ("MS43", "MS41"):
            window.cb_bsl_family.setCurrentText(family)
        assert window.btn_bsl_read_full.text() == gui_language.tr("Read Full Flash (256 KB)…")
        assert window.lbl_bsl_transport_mode.text() == gui_language.tr("Direct ASC0 | 8N1 | no echo | DTR reset")
        assert window.cb_bsl_baud.currentData() == 38400


def test_language_setting_cancel_queue_and_persistence(localized_window):
    app, window, settings = localized_window
    draft = QLineEdit(window)
    draft.setText("Settings")
    page = window.tabs.currentWidget()

    def choose(tag, accept):
        dialog = app.activeModalWidget()
        selector = dialog.findChild(QComboBox)
        selector.setCurrentIndex(selector.findData(tag))
        dialog.findChild(QPushButton, "settings_save" if accept else "settings_cancel").click()

    QTimer.singleShot(0, lambda: choose("fr-FR", False))
    window._show_transfer_settings()
    assert gui_language.language() == "en"
    window._task_busy = True
    QTimer.singleShot(0, lambda: choose("es-MX", True))
    window._show_transfer_settings()
    assert gui_language.language() == "en"
    assert settings.value(gui_language.PREFERENCE) == "es-MX"
    window._task_busy = False
    window._post_write_cycle_pending = True
    window._apply_requested_language()
    assert window._post_write_cycle_pending
    assert window.btn_transfer_settings.text() == "Configuración…"
    assert window.tabs.tabText(0).strip() == "Programación"
    assert window.tabs.currentWidget() is page and draft.text() == "Settings"
    gui_language.apply_language("en")
    gui_language.load_preference(settings)
    assert gui_language.language() == "es-MX"


@pytest.mark.parametrize("image", ["MS41 partial", "MS41 full", "MS42", "MS43"])
def test_config_file_language_follows_source_and_open_file(localized_window, tmp_path, image):
    from tests.test_gui_smoke import _synthetic_id12_full
    from tests.test_ms42_ms43_image import synthetic_image

    _, window, _ = localized_window
    if image == "MS41 partial":
        data, profile, kind = bytes(24 * 1024), None, "Partial"
    elif image == "MS41 full":
        data, profile, kind = _synthetic_id12_full(), "ID12", "Full ROM"
    else:
        data = synthetic_image(image)
        software = "0110C6" if image == "MS42" else "430069"
    external = tmp_path / "Partial {0}.bin"
    external.write_bytes(data)
    entry = window._backup_mgr.add_data(data, f"{image} Partial.bin")
    window._request_language("es-MX")
    for path, action in ((external, "Apply && Save…"), (Path(entry.path), "Save to Bins…"),
                         (external, "Apply && Save…")):
        assert window._load_config_from_path(str(path))
        for tag in ("es-MX", "fr-FR", "en"):
            window._request_language(tag)
            assert window.btn_config_save.text() == gui_language.tr(action)
            if image.startswith("MS41"):
                family = profile or gui_language.tr("Unknown CAL-ID family")
                file_kind = gui_language.tr(kind)
                expected = f"{path.name}  ({family}, {file_kind})"
                log = gui_language.tr("Config loaded: {0} ({1}, {2})", path.name, family, file_kind)
                assert log in window.log_view.toPlainText()
            else:
                expected = f"{path.name} ({image} {software})"
            assert window.lbl_config_file.text() == window.lbl_config_file.toolTip() == expected
    window.btn_config_close.click()
    assert window.lbl_config_file.text() == gui_language.tr("No file loaded")


def test_config_flags_popup_names_the_current_save_action(localized_window, tmp_path, monkeypatch):
    _, window, _ = localized_window
    data = bytes(24 * 1024)
    external = tmp_path / "external.bin"
    external.write_bytes(data)
    catalog_path = window._backup_mgr.add_data(data, "popup.bin").path
    dialogs = []
    monkeypatch.setattr(QMessageBox, "information", lambda parent, title, body: dialogs.append((title, body)))
    monkeypatch.setattr(window, "_apply_ecu_config_result", lambda *args, **kwargs: (["Transmission"], []))
    monkeypatch.setattr(window, "_run_task", lambda task, on_success: on_success(None))
    window._ds2 = SimpleNamespace()
    for tag in ("en", "es-MX", "fr-FR"):
        window._request_language(tag)
        for path in (external, catalog_path):
            assert window._load_config_from_path(str(path))
            window._on_config_copy_from_ecu()
            title, body = dialogs.pop()
            assert title == gui_language.tr("Flags Copied from ECU")
            assert window.btn_config_save.text().replace("&&", "&") in body
            if tag != "en":
                assert "dropdown selections" not in body
                assert "Open the selected Bin" not in window.act_backup_config.toolTip()


@pytest.mark.parametrize("scale", [1.0, 1.3])
def test_config_file_actions_fit_translated_captions(qapp, request, scale):
    initial = qapp.font()
    font = QFont(initial)
    font.setPointSizeF(initial.pointSizeF() * scale)
    qapp.setFont(font)
    request.addfinalizer(lambda: qapp.setFont(initial))
    app, window, _ = request.getfixturevalue("localized_window")
    window.resize(980, 740)
    window.show()
    window.tabs.setCurrentIndex(window._config_tab_index)
    image = bytearray(24 * 1024)
    image[14:22] = b"12011110"
    filename = "ms41_SHINDE1_partial_TEST12345678901234_20261202_065418.bin"
    assert window._load_config_from_path(filename, image)
    scroll = window._config_scroll
    viewport = scroll.viewport()
    caption = window.lbl_config_file
    buttons = (window.btn_config_load, window.btn_config_close, window.btn_config_copy_ecu)
    for tag in ("en", "es-MX", "fr-FR"):
        window._request_language(tag)
        app.processEvents()
        assert window.width() == 980 and scroll.widget().width() <= viewport.width()
        assert caption.text() == caption.toolTip() == f"{filename}  (ID12, {gui_language.tr('Partial')})"
        assert caption.width() >= caption.fontMetrics().horizontalAdvance(caption.text())
        for button in buttons:
            assert button.width() >= button.sizeHint().width()
        for note in window._ms42_ms43_config_notes:
            assert note.height() >= note.heightForWidth(note.width())
        for combo in window._config_combos.values():
            assert 0 <= combo.mapTo(viewport, QPoint(0, 0)).x()
            assert combo.mapTo(viewport, QPoint(combo.width() - 1, 0)).x() < viewport.width()
            option = QStyleOptionComboBox()
            combo.initStyleOption(option)
            rect = combo.style().subControlRect(QStyle.CC_ComboBox, option, QStyle.SC_ComboBoxEditField, combo)
            assert rect.width() >= combo.fontMetrics().horizontalAdvance(combo.currentText()), (
                combo.currentText(), combo.minimumSizeHint().width(), combo.sizeHint().width(), combo.width())
        if tag == "fr-FR":
            transmission = window._config_combos["Transmission"]
            assert transmission.itemText(transmission.findData("MT Only")) == "Transmission manuelle uniquement"
            assert transmission.itemText(transmission.findData("AT Only")) == "Transmission automatique uniquement"


@pytest.mark.parametrize("tag", ["en", "es-MX", "fr-FR"])
def test_settings_language_names_stay_plain(localized_window, tag):
    app, window, _ = localized_window
    window._request_language(tag)
    options = []
    selected = []

    def inspect():
        dialog = app.activeModalWidget()
        combo = dialog.findChild(QComboBox)
        options.extend((combo.itemText(i), combo.itemData(i)) for i in range(combo.count()))
        selected.append(combo.currentData())
        dialog.reject()

    QTimer.singleShot(0, inspect)
    window._show_transfer_settings()
    assert options == [("English", "en"), ("Spanish", "es-MX"), ("French", "fr-FR")]
    assert selected == [tag]


@pytest.mark.parametrize("tag", ["es-MX", "fr-FR"])
def test_about_backup_and_port_placeholder_follow_language(localized_window, monkeypatch, tag):
    _, window, _ = localized_window
    combo = QComboBox(window)
    window._populate_port_combo(combo, [])
    window._request_language(tag)
    assert combo.currentText() == gui_language.tr("(no ports found)")
    window._populate_port_combo(combo, ["COM17"])
    assert combo.currentText() == "COM17"

    dialogs = []
    def capture(box):
        dialogs.append((box.text(), box.informativeText(), [b.text() for b in box.buttons()]))
        return 0

    monkeypatch.setattr(QMessageBox, "exec_", capture)
    window._build_info_text = "BimmerStein ECU Tool\nBuild backend: nuitka"
    window._show_about()
    window._ask_identity_backup_choice()
    assert gui_language.tr("Build backend: {0}", "nuitka") in dialogs[0][0]
    assert gui_language.tr("Copy Build Info") in dialogs[0][2]
    assert gui_language.tr("Export Support Bundle…") in dialogs[0][2]
    assert window._build_info_text.endswith("Build backend: nuitka")
    assert "SA7" in dialogs[1][1] and "A full backup" not in dialogs[1][1]
    assert gui_language.tr("Continue Without Full Backup") in dialogs[1][2]


@pytest.mark.parametrize("tag,label", [("es-MX", "ROM completa"), ("fr-FR", "ROM complète")])
def test_read_scope_independent_of_language(localized_window, monkeypatch, tag, label):
    _, window, _ = localized_window
    window._request_language(tag)
    window._ds2 = SimpleNamespace(family="MS43", profile=SimpleNamespace(partial_size=65536))
    monkeypatch.setattr(window, "_is_ms42_ms43", lambda: window._ds2 is not None)
    reads = []
    monkeypatch.setattr(window, "_ms42_ms43_read", reads.append)
    for index in (0, 1):
        def select(_owner, _title, _prompt, choices, *_args):
            assert choices[1].startswith(label)
            return choices[index], True
        monkeypatch.setattr(gui.QInputDialog, "getItem", select)
        window._on_backup_from_ecu()
    assert reads == ["tune", "full"]


def test_technical_values_and_canonical_log_survive_switch(localized_window):
    _, window, _ = localized_window
    combo = gui.ConfigValueCombo(window)
    combo.addItems(["Manual", "Automatic"])
    combo.setCurrentIndex(1)
    window._request_language("fr-FR")
    assert combo.currentText() == "Automatique" and combo.currentData() == "Automatic"
    assert format_dtc_table([], gui_language.tr) == "Aucun code défaut mémorisé."
    output = StringIO()
    window._log_file = output
    event = OperatorText("Tune Region ({0} KB)", 24)
    window._log(event)
    assert "Tune Region (24 KB)" in output.getvalue()
    assert "Zone de calibration (24 Ko)" in window.log_view.toPlainText()
    assert gui_language.tr("Language") == "Langue"


def test_adaptation_labels_follow_locale_and_preserve_measurements(localized_window):
    _, window, _ = localized_window
    window._request_language("es-MX")
    assert window.adapt_knock_tabs.tabText(5) == gui_language.tr("Table {0}", 6)
    original = "Additive Fuel Adaptation (.IdleFT)"
    assert window.adapt_fuel_table.item(0, 0).text() == gui_language.tr(original)
    values = {"values": [(original, 1.25, "ms")], "rpm": [0]*16, "load": [0]*4,
              "knock": [[[0.0]*4 for _ in range(16)] for _ in range(6)],
              "knock_labels": ["Ignition slot 1", "ECU-X7"]}
    window._show_adaptations(values)
    window._request_language("fr-FR")
    assert window.adapt_knock_tabs.tabText(0) == "Position d’allumage 1"
    assert window.adapt_knock_tabs.tabText(1) == "ECU-X7"
    family = window._ms42_ms43_adapt_values
    assert family.item(0, 0).text() == gui_language.tr(original)
    assert family.item(0, 1).text() == "1.25" and family.item(0, 2).text() == "ms"


def test_config_custom_value_keeps_source_when_translated(localized_window):
    _, window, _ = localized_window
    combo = gui.ConfigValueCombo(window)
    window._request_language("fr-FR")
    combo.addItem("Custom (0xA7)")
    for tag in ("fr-FR", "es-MX", "en"):
        window._request_language(tag)
        assert combo.currentText() == gui_language.tr("Custom (0x{0})", "A7")
        assert combo.currentData() == "Custom (0xA7)"


def test_config_placeholder_is_never_an_edit(localized_window):
    _, window, _ = localized_window
    combo = gui.ConfigValueCombo(window)
    combo.addItems(["Manual", "Automatic"])
    window._config_combos["example"] = combo
    placeholder = window._config_live_program_placeholder
    for tag in ("es-MX", "fr-FR", "en"):
        window._request_language(tag)
        assert window._set_config_program_placeholder("example")
        assert combo.count() == 3
        assert combo.currentData() == placeholder


def test_live_analyzer_and_coding_text_preserve_loaded_payload(localized_window, monkeypatch):
    from dataclasses import replace
    from tests.conftest import ref

    _, window, _ = localized_window
    source = ref("MS41.3")
    window._show_analysis(source, "customer.bin")
    result = window._analyzer_result
    window.analyzer_filter.setText("Ignition")
    monkeypatch.setattr(gui, "analyze_rom", lambda *args, **kw: pytest.fail("Locale changes must reuse the loaded analysis"))
    for tag in ("fr-FR", "es-MX", "en"):
        window._request_language(tag)
        tr = gui_language.tr
        assert tr("Normal K-Line required") in window.lbl_transmission_swap_status.text()
        assert tr("Connect and scan") in window.lbl_transmission_swap_status.text()
        assert tr("Unavailable") in window.lbl_transmission_swap_status.text()
        assert window.cb_analyzer_definition.itemText(0) == tr("No definition selected")
        assert window._analyzer_labels["matched"].text() == tr("No match")
        assert tr("(stock MS41.3 policy)") in window._analyzer_labels["checksum"].text()
        assert tr("DISABLED") in window._analyzer_labels["checksum"].text()
        assert "0x0605C=0xFF" in window.analyzer_cs_detail.toPlainText()
        if tag != "en":
            assert "stored" not in window.analyzer_cs_detail.toPlainText()
            assert "No calibration definition is selected" not in window.analyzer_warns.toPlainText()
        assert window._analyzer_result is result and window._analyzer_loaded_data == source
        assert window.analyzer_filter.text() == "Ignition"
    # A customer definition may have the same spelling as an application status.
    window._analyzer_result = replace(result, matched_label="No match")
    window._request_language("fr-FR")
    assert window._analyzer_labels["matched"].text() == "No match"


def test_native_menu_filters_and_formatted_messages(localized_window):
    app, window, _ = localized_window
    menu = QMenu(window)
    action = gui_language.menu_action(menu, "Delete", lambda: None)
    window._request_language("fr-FR")
    assert action.text() == "Supprimer"
    dialog_labels = []
    def inspect_dialog():
        dialog = app.activeModalWidget()
        dialog_labels.extend(label.text() for label in dialog.findChildren(QLabel))
        dialog.reject()
    QTimer.singleShot(0, inspect_dialog)
    window._show_transfer_settings()
    assert any("9 600 bauds" in label for label in dialog_labels)
    assert gui_language.tr("Standard — {0} bps (default)", "187,500").count("187\u202f500") == 1
    assert gui_language.file_filters("Binary files (*.bin);;All files (*)") == (
        "Fichiers binaires (*.bin);;Tous les fichiers (*)"
    )
    assert gui_language.operator_message("Tune Region (24 KB)") == "Zone de calibration (24 Ko)"
    assert gui_language.operator_message("Tune Region (47 KB)") == "Zone de calibration (47 Ko)"
    notice = gui_language.operator_message(
        "Battery voltage: 10.25 V — LOW\nUse a stable battery support supply. This warning does not block programming.")
    assert "10.25 V — BASSE" in notice and "alimentation stabilisée" in notice
    assert gui_language.operator_message("client-{0}.bin") == "client-{0}.bin"
    assert gui_language.numeric_locale().toDouble("1,25") == (1.25, True)
    window._request_language("es-MX")
    assert action.text() == "Eliminar"
    assert gui_language.numeric_locale().toDouble("1.25") == (1.25, True)
    window.cb_bsl_half.select_source("lower")
    window.cb_bsl_region.select_source("tune")
    window._request_language("fr-FR")
    assert window.cb_bsl_half.currentData() == "lower"
    assert window.cb_bsl_region.currentData() == "tune"


@pytest.mark.parametrize("tag,opening,retry", [
    ("es-MX", "No se pudo guardar", "¿Desea elegir otra ubicación?"),
    ("fr-FR", "Impossible de sauvegarder", "Voulez-vous choisir un autre emplacement ?"),
])
def test_unarchived_read_save_and_retry_are_localized(
        localized_window, monkeypatch, tmp_path, tag, opening, retry):
    _, window, _ = localized_window
    window._request_language(tag)
    destination = str(tmp_path / "missing" / "capture-{0}.bin")
    prompts = []

    def respond(_owner, _title, body, *_):
        prompts.append(body)
        return gui.QMessageBox.Save if len(prompts) == 1 else gui.QMessageBox.Discard

    monkeypatch.setattr(gui.QMessageBox, "warning", respond)
    monkeypatch.setattr(gui.QFileDialog, "getSaveFileName", lambda *_: (destination, ""))
    assert window._save_unarchived_read(b"data", "read.bin", OSError("disk {0}")) is None
    assert len(prompts) == 2 and all(text.startswith(opening) for text in prompts)
    assert "disk {0}" in prompts[0]
    assert destination in prompts[1] and prompts[1].endswith(retry)


@pytest.mark.parametrize("tag,first_word,button", [
    ("es-MX", "Mueva", "Continuar"), ("fr-FR", "Placez", "Continuer"),
])
def test_bank_switch_dialog_localizes_prompt_and_busy_status(
        localized_window, monkeypatch, tag, first_word, button):
    _, window, _ = localized_window
    window._request_language(tag)
    source = ("Move the bank switch to UPPER\n\n"
              "Select the TOP backup bank now. Keep ignition ON.\n"
              "Continue when the switch is in position. The app will check the bank change before writing.")
    seen = {}

    def inspect(dialog):
        seen.update(title=dialog.windowTitle(), body=dialog.text(), buttons=[b.text() for b in dialog.buttons()])
        return gui.QMessageBox.Accepted

    if QApplication.platformName() == "offscreen":
        # Qt 5's native Windows message icon can crash when there is no window surface.
        monkeypatch.setattr(gui.QMessageBox, "Information", gui.QMessageBox.NoIcon)
    monkeypatch.setattr(gui.QMessageBox, "exec_", inspect)
    window._task_busy = True
    try:
        window._softbsl_prompt._show(source)
        assert seen["title"] == gui_language.tr("Bank Switch Required") != "Bank Switch Required"
        assert seen["body"].startswith(first_word) and "TOP" in seen["body"] and "UPPER" in seen["body"]
        assert seen["buttons"] == [button]
        assert window.progress_label.text() == gui_language.tr("Waiting:") + " " + seen["body"].splitlines()[0]
    finally:
        window._task_busy = False


@pytest.mark.parametrize("tag", ["es-MX", "fr-FR"])
def test_recovery_and_connection_actions_keep_the_selected_language(localized_window, monkeypatch, request, tag):
    _, window, _ = localized_window
    window._request_language(tag)
    def clear_pending_state():
        window._native_write_recovery = window._connect_pending = window._connect_attempt = None
    request.addfinalizer(clear_pending_state)
    recovery = SimpleNamespace(is_open=True, retry_supported=True, power_cycle_required=False)
    monkeypatch.setattr(window, "_native_write_recovery", recovery)
    for retry, cycle in ((True, False), (False, True), (False, False)):
        recovery.retry_supported = retry
        recovery.power_cycle_required = cycle
        window._set_all_buttons_enabled(True)
        source = "Retry Flash Recovery" if retry else "Confirm Ignition Cycle"
        tip = ("Continue the retained session. Keep ignition ON and the adapter connected." if retry else
               "Release the old session after confirming ignition OFF for 10 seconds, then ON.")
        assert window.btn_native_recovery.text() == gui_language.tr(source) != source
        assert window.btn_native_recovery.toolTip() == gui_language.tr(tip) != tip
        shown = []
        monkeypatch.setattr(QMessageBox, "warning", lambda _, title, body, *_args: shown.append((title, body)) or QMessageBox.Cancel)
        monkeypatch.setattr(QMessageBox, "critical", lambda _, title, body: shown.append((title, body)) or QMessageBox.Ok)
        assert window._offer_active_flash_recovery("driver {0}")
        heading, body = shown[0]
        title = "FLASH INCOMPLETE — KEEP IGNITION ON" if retry else "FLASH INCOMPLETE — RETRY DISABLED"
        assert heading == gui_language.tr(title) != title
        assert "driver {0}" in body
        if not retry:
            if cycle:
                assert gui_language.tr("Force DS2 (slow)") in body
            else:
                assert ("Mantenga la ECU alimentada" if tag == "es-MX" else "Laissez le calculateur sous tension") in body
    window._native_write_recovery = None
    monkeypatch.setattr(window, "_connect_pending", SimpleNamespace())
    for attempt, source in ((object(), "Cancel"), (None, "Closing connection")):
        monkeypatch.setattr(window, "_connect_attempt", attempt)
        window._set_all_buttons_enabled(True)
        assert window.btn_connect.text() == gui_language.tr(source) != source
    window._connect_pending = None
