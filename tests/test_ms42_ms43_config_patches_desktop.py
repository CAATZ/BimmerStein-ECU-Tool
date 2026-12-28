"""Config options use the existing full writer only when program bytes change."""

import pytest
from PyQt5.QtWidgets import QFileDialog, QMessageBox

import ms42_ms43_config_patches as config
from ms42_ms43_image import extract_calibration
from tests.test_ms42_ms43_config_patches import patch_image
from tests.test_ms42_ms43_desktop import connect, window as window, worker_runner as worker_runner


def test_language_change_refreshes_config_titles_without_replacing_drafts(window, tmp_path):
    from PyQt5.QtGui import QFont
    from PyQt5.QtWidgets import QApplication
    import gui
    import gui_language

    previous_language = gui_language.language()
    previous_font = QApplication.font()
    gui_language.apply_language("en")
    source = patch_image("MS43")
    name = "Electrical cooling fan"
    note = next(feature.note for feature in config.features_for("MS43", "430069")
                if feature.name == name)
    try:
        for points in (9, 14):
            QApplication.setFont(QFont("Segoe UI", points))
            view = gui.MS41FlashGUI()
            try:
                view._load_config_from_path(str(tmp_path / "configuration.bin"), source)
                table = view._ms42_ms43_config_table
                row = list(view._ms42_ms43_config_combos).index(name)
                editor = view._ms42_ms43_config_combos[name]
                editor.select_source("Fitted")
                draft = view._config_selection()
                assert view._ms42_ms43_config_changes()[name] == "Fitted"
                view.tabs.setCurrentIndex(view._config_tab_index)
                view.resize(980, 740)
                view.show()
                for language in ("fr-FR", "en"):
                    view._request_language(language)
                    QApplication.processEvents()
                    assert table.font().pointSize() == points
                    assert editor.font().pointSize() == points
                    assert table.item(row, 0).text() == gui_language.tr(name)
                    assert table.item(row, 0).toolTip() == gui_language.tr(note)
                    assert table.cellWidget(row, 1) is editor
                    assert view._config_selection() == draft
                    assert bytes(view._config_data) == source
                    table.scrollToItem(table.item(row, 0))
                    QApplication.processEvents()
                    assert table.grab().save(str(tmp_path / f"config-titles-{language}-{points}.png"))
            finally:
                view._confirm_close_drafts = lambda: True
                view.close()
                view.deleteLater()
    finally:
        gui_language.apply_language(previous_language)
        QApplication.setFont(previous_font)


@pytest.mark.parametrize("family", ("MS42", "MS43"))
@pytest.mark.parametrize("disabled", (False, True))
@pytest.mark.parametrize("name", ("Closed-loop lambda feedback", "Octane adaptation learning"))
def test_calibration_only_live_edit_stays_on_existing_tune_writer(
        window, worker_runner, monkeypatch, family, disabled, name):
    ecu = connect(window, family)
    normal = ("Above 75 °C" if name == "Octane adaptation learning" else
              "320 rpm threshold" if family == "MS42" else "480 rpm threshold")
    before, after = (normal, "Disabled") if disabled else ("Disabled", normal)
    source = config.apply_config(patch_image(family), {name: before})
    window._ms42_ms43_config_values(config.read_config(source))
    window._ms42_ms43_config_combos[name].setCurrentText(after)
    ecu.read_full = lambda **kw: pytest.fail("A calibration threshold change must not read the program")
    ecu.read_tune = lambda **kw: extract_calibration(source)
    writes = []
    window.chk_correct_cksum.setChecked(False)
    monkeypatch.setattr(window, "_ms42_ms43_write", lambda *args, **_: writes.append(args))
    window._on_config_write_ecu()
    assert len(writes) == 1 and writes[0][2] == "tune"
    assert config.read_config(writes[0][0])[name] == after


@pytest.mark.parametrize("family", ("MS42", "MS43"))
@pytest.mark.parametrize("changed", (False, True))
def test_live_patch_edit_chooses_full_writer_only_for_changed_program_option(
        window, worker_runner, monkeypatch, family, changed):
    ecu = connect(window, family)
    source = patch_image(family)
    window._ms42_ms43_config_values(config.read_config(source))
    name = "Immobilizer bypass" if changed else "Electrical cooling fan"
    window._ms42_ms43_config_combos[name].setCurrentText("Enabled" if changed else "Fitted")
    reads, writes = [], []
    ecu.read_full = lambda **kw: reads.append("full") or source
    ecu.read_tune = lambda **kw: reads.append("tune") or extract_calibration(source)
    window.chk_correct_cksum.setChecked(False)
    monkeypatch.setattr(window, "_ms42_ms43_write", lambda *args, **_: writes.append(args))
    window._on_config_write_ecu()
    expected = "full" if changed else "tune"
    assert reads == [expected] and len(writes) == 1 and writes[0][2] == expected
    assert config.read_config(writes[0][0])[name] == ("Enabled" if changed else "Fitted")


@pytest.mark.parametrize("family", ("MS42", "MS43"))
def test_imported_patch_selection_does_not_replace_live_baseline(
        window, worker_runner, monkeypatch, tmp_path, family):
    ecu = connect(window, family)
    source = patch_image(family)
    window._ms42_ms43_config_values(config.read_config(source))
    target = config.apply_config(source, {"Calibration checksum bypass": "Enabled"})
    path = tmp_path / "desired.bin"
    path.write_bytes(target)
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *args: (str(path), ""))
    monkeypatch.setattr(QMessageBox, "warning", lambda *args: QMessageBox.Ok)
    window._ms42_ms43_config_get_file()
    assert window._ms42_ms43_config_original_values["Calibration checksum bypass"] == "Disabled"
    ecu.read_full = lambda **kw: source
    ecu.read_tune = lambda **kw: pytest.fail("Program option must use full read")
    writes = []
    window.chk_correct_cksum.setChecked(False)
    monkeypatch.setattr(window, "_ms42_ms43_write", lambda *args, **_: writes.append(args))
    window._on_config_write_ecu()
    assert writes[0][2] == "full" and writes[0][0] == target


def test_donor_copy_skips_revision_specific_choices_without_modifying_target(window, monkeypatch):
    connect(window, "MS43")
    window._ecu_cal_id = "430055"
    window._update_config_buttons()
    name = "Automatic purge-flow diagnosis"
    combo = window._ms42_ms43_config_combos[name]
    original = combo.itemText(1)
    window._ms42_ms43_config_values({name: original})
    warnings = []
    monkeypatch.setattr(QMessageBox, "warning", lambda _, title, message: warnings.append(message))
    window._ms42_ms43_config_values({name: "Above 85.5 °C", "Source-only setting": "Enabled",
                                     "Electrical cooling fan": "Fitted"}, remember=False)
    assert combo.currentText() == original and combo.findText("Above 85.5 °C") == -1
    assert window._ms42_ms43_config_combos["Electrical cooling fan"].currentText() == "Fitted"
    assert name in warnings[0] and "Source-only setting" in warnings[0]


@pytest.mark.parametrize("family", ("MS42", "MS43"))
def test_full_file_patch_save_uses_existing_checksum_option_and_preserves_input(
        window, monkeypatch, tmp_path, family):
    from ms42_ms43_image import checksum_status

    source = patch_image(family)
    path, output = tmp_path / "original.bin", tmp_path / "edited.bin"
    path.write_bytes(source)
    window._load_config_from_path(str(path))
    window._ms42_ms43_config_combos["Immobilizer bypass"].setCurrentText("Enabled")
    window._ms42_ms43_config_combos["Calibration checksum bypass"].setCurrentText("Enabled")
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *args: (str(output), ""))
    window._on_config_save()
    data = output.read_bytes()
    values = config.read_config(data)
    assert values["Immobilizer bypass"] == values["Calibration checksum bypass"] == "Enabled"
    status = checksum_status(data, family)
    assert status["cal"] and status["program"] and status["boot"]
    assert path.read_bytes() == source


@pytest.mark.parametrize("family", ("MS42", "MS43"))
def test_partial_file_and_unrecognized_program_do_not_enable_patch_dropdown(window, tmp_path, family):
    source = bytearray(patch_image(family))
    offset = config.patches_for(family, "0110C6" if family == "MS42" else "430069")[0].entries[0][0]
    source[offset] ^= 0x55
    for name, data in (("custom.bin", source), ("tune.bin", extract_calibration(source))):
        path = tmp_path / name
        path.write_bytes(data)
        window._load_config_from_path(str(path))
        assert not window._ms42_ms43_config_combos["Immobilizer bypass"].isEnabled()
