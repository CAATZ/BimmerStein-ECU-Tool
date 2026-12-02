import os
from copy import deepcopy
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

pytest.importorskip("PyQt5")
from PyQt5.QtCore import QPoint, QSettings, Qt
from PyQt5.QtGui import QFont
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication, QComboBox, QDialog, QGroupBox, QMessageBox, QPushButton, QSpinBox, QDoubleSpinBox, QLabel

import checksum
import gui
import patch_service
from tests.conftest import ref


@pytest.fixture
def patch_window(monkeypatch, tmp_path):
    app = QApplication.instance() or QApplication([])
    gui.configure_application(app)
    window = gui.MS41FlashGUI()
    archived = []
    errors = []
    window._ds2 = None
    monkeypatch.setattr(QMessageBox, "warning", lambda *_a, **_k: QMessageBox.Yes)
    monkeypatch.setattr(QMessageBox, "question", lambda *_a, **_k: QMessageBox.Yes)
    monkeypatch.setattr(QMessageBox, "information", lambda *_a, **_k: QMessageBox.Ok)
    monkeypatch.setattr(
        QMessageBox, "critical",
        lambda _parent, title, message, *_a, **_k: errors.append((title, message)),
    )

    def archive(data, name, **metadata):
        archived.append(bytes(data))
        return SimpleNamespace(filename=name, path=str(tmp_path / name))

    monkeypatch.setattr(window._backup_mgr, "add_data", archive)
    monkeypatch.setattr(window, "_refresh_backup_table", lambda: None)
    monkeypatch.setattr(gui.QInputDialog, "getText", lambda *args, text: (text, True))
    try:
        yield window, archived, errors
    finally:
        window.close()
        app.processEvents()


def _edit_dialog(monkeypatch, changes, *, expected=None, accept=True):
    def edit(dialog):
        for parameter_id, value in (expected or {}).items():
            editor = dialog.findChild(QComboBox, parameter_id)
            if editor is not None:
                assert str(editor.currentData()) == value
            else:
                assert dialog.findChild(gui._PatchNumberEditor, parameter_id + "_editor").input_value() == value
        for parameter_id, value in changes.items():
            editor = dialog.findChild(QComboBox, parameter_id)
            if editor is not None:
                editor.setCurrentIndex(editor.findData(value))
            else:
                _set_number(dialog, parameter_id, value)
        return QDialog.Accepted if accept else QDialog.Rejected

    monkeypatch.setattr(QDialog, "exec_", edit)


def _set_number(dialog, parameter_id, value):
    editor = dialog.findChild(gui._PatchNumberEditor, parameter_id + "_editor")
    assert editor is not None
    for option, button in editor.modes:
        button.setChecked(value == option["value"])
    if not value.startswith("@"):
        editor.spin.lineEdit().setText(value + editor.spin.suffix())
    return editor


def test_step_arrow_refreshes_dependents_before_focus_leaves_and_after_language_change(patch_window, monkeypatch):
    window, _, errors = patch_window
    window._set_patch_base(ref("MS41.3"), "stock.bin")
    window._patch_checkboxes["ignition_cut_v23"].click()
    old_language = gui.ui_language.language()
    def edit(dialog):
        dialog.show()
        limit = dialog.findChild(QSpinBox, "CUTRPM")
        hints = [dialog.findChild(QLabel, key + "_help") for key in ("CUT_HYST", "CUT_RETARD_RANGE")]
        limit.setFocus()
        QTest.keyClick(limit, Qt.Key_Down)
        assert limit.value() == 8128
        assert all("8128" in hint.text() and "8160" not in hint.text() for hint in hints)
        gui.ui_language.apply_language("fr-FR")
        QApplication.processEvents()
        assert all("8128" in hint.text() and "8160" not in hint.text() for hint in hints)
        assert "l’allumage" in hints[1].text() or "le calage" in hints[1].text()
        fuel = dialog.findChild(gui._PatchNumberEditor, "CUT_IPW_editor")
        fuel.modes[0][1].setChecked(True)
        assert fuel.input_value() == "@stock"
        assert fuel.mode_value.text() == gui.ui_language.tr("Calculated by ECU")
        gui.ui_language.apply_language("es-MX")
        assert fuel.input_value() == "@stock" and fuel.mode_value.text() == gui.ui_language.tr("Calculated by ECU")
        QTest.keyClick(limit, Qt.Key_Tab)
        assert all("8128" in hint.text() for hint in hints)
        return QDialog.Rejected
    try:
        monkeypatch.setattr(QDialog, "exec_", edit)
        window._on_patch_configure("ignition_cut_v23")
        assert not errors and not window._patch_parameter_changes
    finally:
        gui.ui_language.apply_language(old_language)


def test_installed_parameter_patch_has_configure_button(patch_window, monkeypatch):
    window, archived, errors = patch_window
    image = patch_service.build_image(ref("MS41.3"), ["ignition_cut_v23"])[0]
    window._set_patch_base(image, "parameter-test.bin")

    group = window._patch_parameter_groups["ignition_cut_v23"]
    button = window._patch_rows["ignition_cut_v23"].findChild(
        QPushButton, "patch_configure_ignition_cut_v23")
    assert group["editable"] is True
    assert len(group["parameters"]) == 6
    assert button is not None and button.isEnabled()

    _edit_dialog(monkeypatch, {"CUTRPM": "4000"})
    button.click()
    assert window._patch_base == image
    assert window.btn_patches_build.isEnabled()
    window._on_patches_build()

    expected = patch_service.apply_parameter_changes(
        image, "ignition_cut_v23", {"CUTRPM": "4000"})[0]
    assert archived == [expected]
    assert window._patch_base == expected
    assert not window._patch_parameter_changes
    assert not window.btn_patches_build.isEnabled()
    assert not errors


def test_populated_native_rows_retranslate_and_preserve_drafts(patch_window, tmp_path, monkeypatch):
    window, _, errors = patch_window
    settings = QSettings(str(tmp_path / "language.ini"), QSettings.IniFormat)
    monkeypatch.setattr(window, "_live_settings", lambda: settings)
    original_language = gui.ui_language.language()
    image = ref("MS41.3")
    key = "ignition_cut_v23"
    try:
        window._request_language("en")
        window._set_patch_base(image, "customer.bin")
        window._patch_checkboxes[key].click()
        _edit_dialog(monkeypatch, {"CUTRPM": "4000"})
        window._patch_configure_buttons[key].click()
        assert window._patch_parameter_changes[key]["changes"] == {"CUTRPM": "4000"}
        entries = deepcopy(window._patch_entries)
        for tag in ("fr-FR", "es-MX", "en"):
            window._request_language(tag)
            tr = gui.ui_language.tr
            row = window._patch_rows[key]
            assert window._patch_status_labels[key].text() == tr("Install pending")
            assert window._patch_status_labels["launch_control_v20"].text() == tr("Not installed")
            assert window._patch_configure_buttons[key].text() == tr("Configure *")
            assert row.findChild(QPushButton, "patch_details_toggle_" + key).text() == tr("Details")
            assert row.findChild(QPushButton, "patch_remove_" + key).text() == tr("✕ Remove")
            for column in ("validation", "maturity"):
                cell = row.findChild(QLabel, "patch_" + column + "_" + key)
                assert cell.text() == tr(entries[key][column])
                assert cell.width() >= cell.fontMetrics().horizontalAdvance(cell.text())
            popup = row.findChild(QDialog, "patch_details_" + key)
            assert tr(entries[key]["user_description"]) in [label.text() for label in popup.findChildren(QLabel)]
            assert window._patch_entries == entries and window._patch_base == image
            assert window._patch_checkboxes[key].isChecked() and window._patch_parameter_changes[key]["changes"] == {"CUTRPM": "4000"}
        assert not errors
    finally:
        window._request_language(original_language)


def test_configuration_shows_current_modes_and_reviews_rounded_values(patch_window, monkeypatch):
    window, _archived, errors = patch_window
    source = patch_service.build_image(ref("MS41.3"), ["ignition_cut_v23"])[0]
    source = patch_service.apply_parameter_changes(
        source, "ignition_cut_v23", {"CUTRPM": "4000"})[0]
    window._set_patch_base(source, "current-values.bin")
    reviews = []
    monkeypatch.setattr(QMessageBox, "warning",
                        lambda _parent, _title, text, *_a: reviews.append(text) or QMessageBox.Yes)

    def edit(dialog):
        assert dialog.findChild(QSpinBox, "CUTRPM").value() == 4000
        assert dialog.findChild(QPushButton, "CUT_HYST_mode_legacy_zero").isChecked()
        assert dialog.findChild(QPushButton, "CUT_IPW_mode_stock").isChecked()
        assert not dialog.findChild(QDoubleSpinBox, "CUT_IPW").isVisible()
        editor = _set_number(dialog, "CUTRPM", "4200")
        assert editor.context.text() == "Will use 4192 RPM"
        return QDialog.Accepted

    monkeypatch.setattr(QDialog, "exec_", edit)
    window._on_patch_configure("ignition_cut_v23")
    assert "4000 RPM → 4192 RPM" in reviews[0]
    assert window._patch_parameter_changes["ignition_cut_v23"]["changes"] == {"CUTRPM": "4192"}
    _edit_dialog(monkeypatch, {"CUTRPM": "4200"}, expected={"CUTRPM": "4192"})
    window._on_patch_configure("ignition_cut_v23")
    assert len(reviews) == 1  # Rounding to the existing draft is a harmless no-op.
    assert not errors


def test_launch_configuration_rejects_zero_arm_speed(patch_window, monkeypatch):
    window, archived, errors = patch_window
    source = patch_service.build_image(
        ref("MS41.3"), ["ignition_cut_v23", "launch_control_v20"])[0]
    window._set_patch_base(source, "launch-arm-speed.bin")
    group = window._patch_parameter_groups["launch_control_v20"]
    arm_speed = next(parameter for parameter in group["parameters"]
                     if parameter["id"] == "LC_ARMSPEED")
    assert arm_speed["minimum"] == "1"

    _edit_dialog(monkeypatch, {"LC_ARMSPEED": "0"})
    window._on_patch_configure("launch_control_v20")

    assert "LC_ARMSPEED must be between 1" in errors[-1][1]
    assert window._patch_base == source
    assert not window._patch_parameter_changes
    assert not archived


@pytest.mark.parametrize("mode,strategy,error", (
    ("always", None, "LC_CUTTYPE"), ("pin80", "ignition", "LC_CLUTCHPOL"),
))
def test_launch_dialog_rejects_enabled_unknown_choices(patch_window, monkeypatch, mode, strategy, error):
    window, archived, errors = patch_window
    launch = "launch_control_v20_ms410"
    source = patch_service.build_image(ref("MS41.0"), ["ignition_cut_v23_ms410", launch])[0]
    window._set_patch_base(source, "unknown-launch-choice.bin")
    changes = {"LC_SW": mode, "LC_ARMSPEED": "1", "LC_MAXSPEED": "10"}
    if strategy:
        changes["LC_CUTTYPE"] = strategy
    _edit_dialog(monkeypatch, changes)
    window._on_patch_configure(launch)
    assert error in errors[-1][1]
    assert window._patch_base == source and not window._patch_parameter_changes and not archived


def test_ms410_throttle_angle_and_launch_rearm_feedback_reach_desktop(patch_window, monkeypatch):
    window, archived, errors = patch_window
    launch = "launch_control_v20_ms410"
    source = patch_service.build_image(ref("MS41.0"), ["ignition_cut_v23_ms410", launch])[0]
    window._set_patch_base(source, "throttle-angle.bin")

    def edit(dialog):
        editor = dialog.findChild(gui._PatchNumberEditor, "LC_MINTPS_editor")
        assert editor.input_value() == "119.50"
        assert editor.spin.maximum() == 119.5
        assert "° throttle" in editor.spin.suffix()
        for parameter_id, token in (("LC_SW", "always"), ("LC_CUTTYPE", "ignition")):
            control = dialog.findChild(QComboBox, parameter_id)
            control.setCurrentIndex(control.findData(token))
        for parameter_id, value in (("LC_ARMSPEED", "1"), ("LC_MAXSPEED", "10"), ("LC_MINTPS", "50")):
            _set_number(dialog, parameter_id, value)
        feedback = dialog.findChild(QLabel, "LC_ARMSPEED_help").text()
        assert "throttle at least 50.14 ° throttle" in feedback
        assert "rearming requires speed below 1 km/h" in feedback
        return QDialog.Accepted

    monkeypatch.setattr(QDialog, "exec_", edit)
    window._on_patch_configure(launch)
    window._on_patches_build()
    offset = patch_service.definitions()[launch]["cave"]["cals"]["LC_MINTPS"]
    assert archived[-1][offset] == 107
    assert not errors


@pytest.mark.parametrize("mode", ["always", "off"])
def test_loaded_zero_arm_speed_requires_an_explicit_edit(patch_window, monkeypatch, mode):
    window, archived, errors = patch_window
    launch = "launch_control_v20"
    source = patch_service.build_image(ref("MS41.3"), ["ignition_cut_v23", launch])[0]
    source = bytearray(patch_service.apply_parameter_changes(source, launch, {
        "LC_SW": mode, "LC_CUTTYPE": "fuel", "LC_ARMSPEED": "1", "LC_MAXSPEED": "10",
    })[0])
    arm_address = patch_service.definitions()[launch]["cave"]["cals"]["LC_ARMSPEED"]
    source[arm_address] = 0  # Preserve a value loaded from an older editor.
    source = bytes(checksum.correct_checksums(source)[0])
    window._set_patch_base(source, "legacy-zero-arm.bin")

    _edit_dialog(monkeypatch, {}, expected={"LC_ARMSPEED": "0"})
    window._on_patch_configure(launch)
    assert not window._patch_parameter_changes and not errors

    _edit_dialog(monkeypatch, {"LC_IGN_ANGLE": "-10.125"}, expected={"LC_ARMSPEED": "0"})
    window._on_patch_configure(launch)
    assert window._patch_base == source and not archived
    if mode == "always":
        assert "LC_ARMSPEED must be at least 1" in errors[-1][1]
        assert not window._patch_parameter_changes
        errors.clear()
    else:
        assert not errors
        assert window._patch_parameter_changes[launch]["changes"] == {"LC_IGN_ANGLE": "-10.125"}
        window._on_patches_build()
        assert archived[-1][arm_address] == 0

    _edit_dialog(monkeypatch, {"LC_ARMSPEED": "1", "LC_IGN_ANGLE": "-10.125"},
                 expected={"LC_ARMSPEED": "0"})
    window._on_patch_configure(launch)
    window._on_patches_build()
    assert archived[-1][arm_address] == 1
    assert not errors


def test_launch_configuration_accepts_hard_below_soft(patch_window, monkeypatch):
    window, archived, errors = patch_window
    launch = "launch_control_v20"
    source = patch_service.build_image(ref("MS41.3"), ["ignition_cut_v23", launch])[0]
    window._set_patch_base(source, "launch-hard-below-soft.bin")
    changes = {
        "LC_SW": "always", "LC_CUTTYPE": "fuel", "LC_ARMSPEED": "1",
        "LC_MAXSPEED": "10", "LC_MAXRPM": "4000", "LC_HARDRPM": "3968",
    }
    _edit_dialog(monkeypatch, changes)
    window._on_patch_configure(launch)
    assert window._patch_base == source
    assert not errors

    window._on_patches_build()
    expected = patch_service.apply_parameter_changes(source, launch, changes)[0]
    assert archived == [expected]
    assert window._patch_base == expected
    assert not errors


def test_launch_fixed_angle_number_control_accepts_negative_and_keeps_off_distinct(
        patch_window, monkeypatch):
    window, archived, errors = patch_window
    launch = "launch_control_v20"
    source = patch_service.build_image(ref("MS41.3"), ["ignition_cut_v23", launch])[0]
    window._set_patch_base(source, "launch-angle.bin")

    def edit(dialog):
        editor = dialog.findChild(gui._PatchNumberEditor, "LC_IGN_ANGLE_editor")
        assert editor.input_value() == "@off"
        assert editor.spin.minimum() == -23.625 and editor.spin.maximum() == 0
        assert editor.spin.singleStep() == 0.375
        _set_number(dialog, "LC_IGN_ANGLE", "-10")
        return QDialog.Accepted

    monkeypatch.setattr(QDialog, "exec_", edit)
    window._on_patch_configure(launch)
    window._on_patches_build()
    expected = patch_service.apply_parameter_changes(source, launch, {"LC_IGN_ANGLE": "-10.125"})[0]
    assert archived == [expected]
    _edit_dialog(monkeypatch, {"LC_IGN_ANGLE": "@off"}, expected={"LC_IGN_ANGLE": "-10.125"})
    window._on_patch_configure(launch)
    window._on_patches_build()
    assert archived[-1] == source
    assert not errors


@pytest.mark.parametrize("patch_id,range_id,angle_id,limit_id", [
    ("ignition_cut_v23", "CUT_RETARD_RANGE", "CUT_IGN_ANGLE", "CUTRPM"),
    ("launch_control_v20", "LC_RETARD_RANGE", "LC_CUT_IGN_ANGLE", "LC_MAXRPM"),
])
def test_ignition_retard_dialog_shows_lower_threshold_and_saves_independent_angle(
        patch_window, monkeypatch, patch_id, range_id, angle_id, limit_id):
    window, archived, errors = patch_window
    source = patch_service.build_image(
        ref("MS41.3"), ["ignition_cut_v23", "launch_control_v20"])[0]
    source = patch_service.apply_parameter_changes(source, patch_id, {limit_id: "4000"})[0]
    window._set_patch_base(source, "ignition-retard.bin")

    def edit(dialog):
        hint = dialog.findChild(QLabel, range_id + "_help")
        assert "3808 RPM" in hint.text()
        angle = dialog.findChild(gui._PatchNumberEditor, angle_id + "_editor")
        assert angle.input_value() == "@off"
        assert angle.spin.minimum() == -23.625 and angle.spin.maximum() == 0
        _set_number(dialog, range_id, "256")
        assert "3744 RPM" in hint.text()
        _set_number(dialog, angle_id, "-10")
        return QDialog.Accepted

    monkeypatch.setattr(QDialog, "exec_", edit)
    window._on_patch_configure(patch_id)
    window._on_patches_build()
    expected = patch_service.apply_parameter_changes(source, patch_id, {
        range_id: "256", angle_id: "-10.125",
    })[0]
    assert archived == [expected] and not errors


@pytest.mark.parametrize("patch_id,prefix,limit_id,angle_id", [
    ("ignition_cut_v23", "CUT", "CUTRPM", "CUT_IGN_ANGLE"),
    ("launch_control_v20", "LC", "LC_MAXRPM", "LC_CUT_IGN_ANGLE"),
])
def test_timing_preview_tracks_hysteresis_and_modes_without_saving(
        patch_window, monkeypatch, patch_id, prefix, limit_id, angle_id):
    window, archived, errors = patch_window
    source = patch_service.build_image(ref("MS41.3"), ["ignition_cut_v23", "launch_control_v20"])[0]
    settings = {limit_id: "4000", prefix + "_RETARD_RANGE": "32",
                prefix + "_HYST": "0", angle_id: "-10.125"}
    if prefix == "LC":
        settings["LC_CUTTYPE"] = "ignition"
    source = patch_service.apply_parameter_changes(source, patch_id, settings)[0]
    window._set_patch_base(source, "preview-only.bin")

    def edit(dialog):
        timing = dialog.findChild(QLabel, prefix + "_RETARD_RANGE_help")
        release = dialog.findChild(QLabel, prefix + "_HYST_help")
        assert "3968 RPM to below 4000 RPM" in timing.text()
        assert "Spark resumes below 4000 RPM" in release.text()
        _set_number(dialog, prefix + "_HYST", "32")
        assert "Spark resumes below 3968 RPM" in release.text()
        assert "spark stays cut through this range" in timing.text()
        _set_number(dialog, angle_id, "@off")
        assert "Fixed angle is off" in timing.text()
        assert "spark stays cut" not in timing.text()
        _set_number(dialog, prefix + "_HYST", "4000")
        assert "uses zero hysteresis" in release.text()
        assert "Spark resumes below 4000 RPM" in release.text()
        return QDialog.Rejected

    monkeypatch.setattr(QDialog, "exec_", edit)
    window._on_patch_configure(patch_id)
    assert window._patch_base == source and not window._patch_parameter_changes
    assert not archived and not errors


@pytest.mark.parametrize("raw", [0x40, 0xFE])
def test_unknown_launch_angle_stays_disabled_until_explicitly_changed(
        patch_window, monkeypatch, raw):
    window, archived, errors = patch_window
    launch = "launch_control_v20"
    source = bytearray(patch_service.build_image(
        ref("MS41.3"), ["ignition_cut_v23", launch])[0])
    address = patch_service.definitions()[launch]["cave"]["cals"]["LC_IGN_ANGLE"]
    source[address] = raw
    source = bytes(checksum.correct_checksums(source)[0])
    window._set_patch_base(source, "unknown-launch-angle.bin")
    unknown = f"@raw:{raw:02X}"

    _edit_dialog(monkeypatch, {}, expected={"LC_IGN_ANGLE": unknown})
    window._on_patch_configure(launch)
    assert not window._patch_parameter_changes
    _edit_dialog(monkeypatch, {"LC_MAXRPM": "4000"},
                 expected={"LC_IGN_ANGLE": unknown})
    window._on_patch_configure(launch)
    assert window._patch_parameter_changes[launch]["changes"] == {"LC_MAXRPM": "4000"}
    window._on_patches_build()
    assert archived[-1][address] == raw

    def set_angle(dialog):
        dialog.show()
        dialog.resize(352, dialog.height())
        QApplication.processEvents()
        assert dialog.findChild(gui.QScrollArea).horizontalScrollBar().maximum() == 0
        editor = dialog.findChild(gui._PatchNumberEditor, "LC_IGN_ANGLE_editor")
        assert editor.mode_value.text() == f"Unknown (0x{raw:02X}; timing override disabled)"
        assert editor.mode_buttons.width() >= editor.mode_buttons.minimumSizeHint().width()
        keep = next(button for option, button in editor.modes if option["value"] == unknown)
        assert keep.isChecked() and not editor.spin.isEnabled()
        keep.click()
        assert editor.spin.isEnabled() and editor.input_value() == "0.000"
        editor.spin.setValue(-10.125)
        return QDialog.Accepted

    monkeypatch.setattr(QDialog, "exec_", set_angle)
    window._on_patch_configure(launch)
    window._on_patches_build()
    assert archived[-1][address] == 36
    assert not errors


def test_launch_fuel_hysteresis_dialog_keeps_stock_and_custom_choices(patch_window, monkeypatch):
    window, archived, errors = patch_window
    launch = "launch_control_v20"
    source = patch_service.build_image(ref("MS41.3"), ["ignition_cut_v23", launch])[0]
    source = patch_service.apply_parameter_changes(
        source, launch, {"LC_FUEL_HYST_B": "64"})[0]
    window._set_patch_base(source, "launch-fuel-hysteresis.bin")

    def edit(dialog):
        b = dialog.findChild(gui._PatchNumberEditor, "LC_FUEL_HYST_B_editor")
        a = dialog.findChild(gui._PatchNumberEditor, "LC_FUEL_HYST_A_editor")
        assert b.input_value() == "64"
        assert a.input_value() == "@stock"
        assert a.context.text().startswith("Stock: ")
        _set_number(dialog, "LC_FUEL_HYST_B", "@stock")
        _set_number(dialog, "LC_FUEL_HYST_A", "16")
        return QDialog.Accepted

    monkeypatch.setattr(QDialog, "exec_", edit)
    window._on_patch_configure(launch)
    window._on_patches_build()
    expected = patch_service.apply_parameter_changes(
        source, launch, {"LC_FUEL_HYST_B": "@stock", "LC_FUEL_HYST_A": "32"})[0]
    assert archived == [expected]
    assert not errors


@pytest.mark.parametrize("alter_checksum_store", (False, True))
def test_selected_patches_configure_before_first_build(
        patch_window, monkeypatch, alter_checksum_store):
    window, archived, errors = patch_window
    image = bytearray(ref("MS41.3"))
    if alter_checksum_store:
        image[0x5C80] ^= 1
    image = bytes(image)
    ignition = "ignition_cut_v23"
    launch = "launch_control_v20"
    window._set_patch_base(image, "unpatched-base.bin")
    ignition_button = window._patch_rows[ignition].findChild(
        QPushButton, "patch_configure_" + ignition)
    launch_button = window._patch_rows[launch].findChild(
        QPushButton, "patch_configure_" + launch)
    assert ignition_button is not None and not ignition_button.isEnabled()
    assert launch_button is not None and not launch_button.isEnabled()

    window._patch_checkboxes[launch].setChecked(True)
    assert window._patch_checkboxes[ignition].isChecked()
    assert ignition_button.isEnabled() and launch_button.isEnabled()

    _edit_dialog(monkeypatch, {"CUTSW": "pin80", "CUTRPM": "4000"})
    ignition_button.click()
    launch_changes = {"LC_MAXRPM": "4000", "LC_FUEL_HYST_B": "0", "LC_FUEL_HYST_A": "160"}
    _edit_dialog(monkeypatch, launch_changes,
                 expected={"LC_FUEL_HYST_B": "@stock", "LC_FUEL_HYST_A": "@stock"})
    launch_button.click()
    _edit_dialog(
        monkeypatch, {"CUT_HYST": "64"},
        expected={"CUTSW": "pin80", "CUTRPM": "4000"},
    )
    ignition_button.click()
    assert window._patch_base == image
    assert archived == []
    assert window._patch_checkboxes[ignition].isChecked()
    assert window._patch_checkboxes[launch].isChecked()
    assert set(window._patch_parameter_changes) == {ignition, launch}

    window._on_patches_build()

    expected = patch_service.build_image(image, [ignition, launch])[0]
    expected = patch_service.apply_parameter_changes(
        expected, ignition, {"CUTSW": "pin80", "CUTRPM": "4000", "CUT_HYST": "64"})[0]
    expected = patch_service.apply_parameter_changes(
        expected, launch, launch_changes)[0]
    assert archived == [expected]
    assert checksum.verify_checksum(bytearray(archived[0]))[0]
    assert window._patch_base == expected
    assert {ignition, launch} <= window._patch_installed_ids
    assert not window._patch_parameter_changes
    assert not window.btn_patches_build.isEnabled()
    assert not errors


@pytest.mark.parametrize("action", (
    "cancel-dialog", "cancel-review", "invalid-value", "deselect", "reload",
    "restore-original", "stale-descriptor", "archive-failure",
))
def test_parameter_draft_lifecycle(patch_window, monkeypatch, action):
    window, archived, errors = patch_window
    image = ref("MS41.3")
    patch_id = "ignition_cut_v23"
    window._set_patch_base(image, "unpatched-base.bin")
    window._patch_checkboxes[patch_id].setChecked(True)
    _edit_dialog(monkeypatch, {"CUTRPM": "4000"})
    window._on_patch_configure(patch_id)
    assert window._patch_parameter_changes[patch_id]["changes"]["CUTRPM"] == "4000"

    if action == "stale-descriptor":
        window._patch_parameter_changes[patch_id]["descriptor_token"] = "0" * 64
    pending = deepcopy(window._patch_parameter_changes)
    if action == "deselect":
        window._patch_checkboxes[patch_id].setChecked(False)
    elif action == "reload":
        window._set_patch_base(image, "another-base.bin")
    elif action == "restore-original":
        original = patch_service.build_image(image, [patch_id])[0]
        original_rpm = next(
            parameter["current"]
            for group in patch_service.editable_parameters(original)
            if group["patch_id"] == patch_id
            for parameter in group["parameters"] if parameter["id"] == "CUTRPM"
        )
        _edit_dialog(monkeypatch, {"CUTRPM": original_rpm})
        window._on_patch_configure(patch_id)
    elif action == "archive-failure":
        def fail_archive(*_a, **_k):
            raise OSError("test archive failure")

        warnings = []
        def warn(_parent, title, message, *_args):
            if title == "Save to Bins":
                warnings.append((title, message))
            return QMessageBox.Yes

        monkeypatch.setattr(QMessageBox, "warning", warn)
        monkeypatch.setattr(window._backup_mgr, "add_data", fail_archive)
        window._on_patches_build()
    elif action == "stale-descriptor":
        window._on_patches_build()
    else:
        _edit_dialog(
            monkeypatch, {"CUTRPM": "invalid" if action == "invalid-value" else "4800"},
            expected={"CUTRPM": "4000"}, accept=action != "cancel-dialog",
        )
        if action == "cancel-review":
            monkeypatch.setattr(QMessageBox, "warning", lambda *_a, **_k: QMessageBox.No)
        window._on_patch_configure(patch_id)

    assert window._patch_base == image
    assert archived == []
    if action in {"deselect", "reload", "restore-original"}:
        assert not window._patch_parameter_changes
        assert window.btn_patches_build.isEnabled() == (action == "restore-original")
        button = window._patch_rows[patch_id].findChild(
            QPushButton, "patch_configure_" + patch_id)
        assert button is not None
        assert button.isEnabled() == (action == "restore-original")
    else:
        assert window._patch_parameter_changes == pending
        assert window.btn_patches_build.isEnabled()
    if action == "archive-failure":
        assert warnings == [("Save to Bins", "test archive failure")]
    assert bool(errors) == (action in {"invalid-value", "stale-descriptor"})


def test_selected_patch_rejects_incompatible_bytes_before_configure(patch_window, monkeypatch):
    window, archived, errors = patch_window
    patch_id = "ignition_cut_v23"
    image = bytearray(ref("MS41.3"))
    image[patch_service.definitions()[patch_id]["edits"][0]["off"]] ^= 1
    window._set_patch_base(image, "incompatible-base.bin")
    checkbox = window._patch_checkboxes[patch_id]
    button = window._patch_rows[patch_id].findChild(QPushButton, "patch_configure_" + patch_id)
    assert not checkbox.isEnabled() and not button.isEnabled()
    assert "Partial or unknown Ignition Cut installation" in checkbox.toolTip()
    checkbox.click()
    button.click()
    assert not checkbox.isChecked()
    assert window._patch_base == bytes(image)
    assert not window._patch_parameter_changes
    assert not archived and not errors


def test_removing_unrelated_patch_keeps_selected_parameter_draft(patch_window, monkeypatch):
    window, archived, errors = patch_window
    image = patch_service.build_image(ref("MS41.3"), ["softbsl_loader", "cal_guard"])[0]
    window._set_patch_base(image, "installed-calguard.bin")
    patch_id = "ignition_cut_v23"
    window._patch_checkboxes[patch_id].setChecked(True)
    _edit_dialog(monkeypatch, {"CUTRPM": "4000"})
    window._on_patch_configure(patch_id)
    pending = deepcopy(window._patch_parameter_changes)

    window._on_patch_remove("cal_guard")

    assert window._patch_checkboxes[patch_id].isChecked()
    assert window._patch_parameter_changes == pending
    assert window._patch_removed_ids == {"cal_guard"}
    assert window._patch_status_labels["cal_guard"].text() == "Removal pending"
    assert window._patch_status_labels[patch_id].text() == "Install pending"
    assert not archived and not errors
    window._on_patches_build()
    expected = patch_service.revert_patch(image, "cal_guard")
    expected = patch_service.build_image(expected, [patch_id])[0]
    expected = patch_service.apply_parameter_changes(expected, patch_id, {"CUTRPM": "4000"})[0]
    assert archived == [expected]
    assert not errors


@pytest.mark.parametrize("current,expected", [("@off", "0.000"), ("-10.125", "-10.125")])
def test_angle_off_mode_starts_at_tdc_and_preserves_configured_values(patch_window, current, expected):
    group = next(group for group in patch_service.editable_parameters(ref("MS41.3"))
                 if group["patch_id"] == "launch_control_v20")
    parameter = deepcopy(next(item for item in group["parameters"]
                              if item["id"] == "LC_IGN_ANGLE"))
    parameter["current"] = current
    editor = gui._PatchNumberEditor(parameter)
    try:
        button = editor.modes[0][1]
        if current != "@off":
            button.click()
        assert editor.input_value() == "@off"
        button.click()
        assert editor.spin.isEnabled()
        assert editor.input_value() == expected
    finally:
        editor.close()


def test_numeric_modes_preserve_custom_value_and_show_native_range(patch_window):
    window, _archived, _errors = patch_window
    group = next(group for group in patch_service.editable_parameters(ref("MS41.3"))
                 if group["patch_id"] == "launch_control_v20")
    parameter = deepcopy(next(item for item in group["parameters"]
                              if item["id"] == "LC_FUEL_HYST_A"))
    parameter["current"] = "160"
    parameter["specials"][0].update(display_value="8160", display_text="Stock: 8160 RPM")
    editor = gui._PatchNumberEditor(parameter)
    try:
        button = editor.modes[0][1]
        button.click()
        assert editor.input_value() == "@stock"
        assert not editor.spin.isEnabled()
        assert editor.spin.value() == 8160  # Native FF is valid; custom FF is reserved.
        assert editor.context.text() == "Stock: 8160 RPM"
        button.click()
        assert editor.input_value() == "160"
        assert editor.spin.value() == 160
        assert editor.spin.maximum() == 8128
        assert editor.spin.isEnabled()
        assert editor.spin.singleStep() == 32
        editor.spin.stepUp()
        assert editor.input_value() == "192"
    finally:
        editor.close()


def test_short_configuration_stays_compact_when_resized(patch_window, monkeypatch):
    window, _archived, errors = patch_window
    patch_id = "vanos_minrpm_v3_ms410"
    window._set_patch_base(ref("MS41.0"), "compact-form.bin")
    window._patch_checkboxes[patch_id].setChecked(True)

    def inspect(dialog):
        dialog.show()
        QApplication.processEvents()
        assert dialog.height() < 350
        editor = dialog.findChild(gui._PatchNumberEditor, "VANOSRPM_editor")
        context = dialog.findChild(QLabel, "VANOSRPM_context")
        assert editor.input_value() == "@stock"
        assert context.text() == "Original VANOS logic"
        assert not editor.spin.isVisible()
        assert context.isHidden()  # Dynamic modes show their text beside the mode button.
        assert editor.mode_value.isVisible()
        dialog.resize(dialog.width(), 650)
        QApplication.processEvents()
        assert editor.height() < 100  # Extra space stays below the controls.
        assert editor.mode_value.height() < 40
        return QDialog.Rejected

    monkeypatch.setattr(QDialog, "exec_", inspect)
    window._on_patch_configure(patch_id)
    assert not errors


def test_configuration_aligns_fields_modes_and_help(patch_window, monkeypatch):
    window, _archived, errors = patch_window
    image = patch_service.build_image(ref("MS41.3"), ["ignition_cut_v23"])[0]
    window._set_patch_base(image, "aligned-fields.bin")

    def inspect(dialog):
        dialog.show()
        QApplication.processEvents()
        positions, numeric_widths, mode_positions = [], [], []
        for parameter_id in ("CUTSW", "CUTRPM", "CUT_HYST", "CUT_IPW"):
            editor = dialog.findChild(gui._PatchNumberEditor, parameter_id + "_editor")
            field = ((editor.mode_value if editor.mode_value.isVisible() else editor.spin)
                     if editor else dialog.findChild(QComboBox, parameter_id))
            point = field.mapTo(dialog, QPoint())
            positions.append((point.x(), field.width(), field.height()))
            label = dialog.findChild(QLabel, parameter_id + "_label")
            label_y = label.mapTo(dialog, QPoint()).y()
            assert label_y == point.y() or label_y + label.height() <= point.y()
            help_text = dialog.findChild(QLabel, parameter_id + "_help")
            if help_text:
                assert help_text.mapTo(dialog, QPoint()).x() == point.x()
            if editor:
                numeric_widths.append(field.width())
                assert editor.context.isHidden()  # No duplicate preview for unchanged values.
                for _option, button in editor.modes:
                    mode_positions.append((button.mapTo(dialog, QPoint()).x(), button.width()))
                    assert button.mapTo(dialog, QPoint()).y() == point.y()
                    assert button.height() == field.height()
        assert len(set(positions)) == 1
        assert len(set(numeric_widths)) == 1
        dialog.resize(352, dialog.height())
        QApplication.processEvents()
        scroll = dialog.findChild(gui.QScrollArea)
        assert scroll.horizontalScrollBar().maximum() == 0
        assert dialog.findChild(QLabel, "CUT_IPW_label").mapTo(dialog, QPoint()).y() < (
            dialog.findChild(gui._PatchNumberEditor, "CUT_IPW_editor").mode_value.mapTo(dialog, QPoint()).y())
        for parameter_id in ("CUTRPM", "CUT_HYST", "CUT_IPW"):
            editor = dialog.findChild(gui._PatchNumberEditor, parameter_id + "_editor")
            field = editor.mode_value if editor.mode_value.isVisible() else editor.spin
            assert dialog.findChild(QLabel, parameter_id + "_help").mapTo(dialog, QPoint()).x() == (
                field.mapTo(dialog, QPoint()).x())
        assert len(set(mode_positions)) == 1
        # Dynamic values are styled fields, not an unaligned free-floating label.
        assert dialog.findChild(gui._PatchNumberEditor, "CUT_IPW_editor").mode_value.isReadOnly()
        return QDialog.Rejected

    monkeypatch.setattr(QDialog, "exec_", inspect)
    window._on_patch_configure("ignition_cut_v23")
    assert not errors


def test_patch_base_footer_yields_to_progress_and_follows_tab(patch_window, monkeypatch):
    window, _archived, _errors = patch_window
    window.show()
    assert window.lbl_patch_base.isHidden()
    window.tabs.setCurrentIndex(window._patch_tab_index)
    assert window.lbl_patch_base.isVisible()
    assert window.lbl_patch_base.text() == "No base loaded."
    assert not isinstance(window._patch_group, QGroupBox)

    window._set_patch_base(ref("MS41.0"), "ECU read (Soft-BSL fast)")
    assert window.lbl_patch_base.text() == "Base: ECU read · Program MS41.0 · Cal MS41.0"
    assert "Soft-BSL fast" in window.lbl_patch_base.toolTip()
    assert window.progress_label.isHidden()

    # Cleanup messages still take priority after the task's busy flag is cleared.
    window.progress_label.setText("Waiting for driver cleanup")
    assert window.lbl_patch_base.isHidden()
    assert window.progress_label.isVisible()
    window.tabs.setCurrentIndex(0)
    window.tabs.setCurrentIndex(window._patch_tab_index)
    assert window.lbl_patch_base.isHidden()
    assert window.progress_label.text() == "Waiting for driver cleanup"
    window.progress_label.setText("")
    assert window.lbl_patch_base.isVisible()

    # Even before its first progress message, a worker owns the footer.
    monkeypatch.setattr(gui.WorkerThread, "start", lambda self: None)
    assert window._run_task(lambda **_kwargs: None)
    assert window.lbl_patch_base.isHidden()
    assert window.progress_label.isVisible()
    window._worker.done_signal.emit(True, None)
    assert window.lbl_patch_base.isVisible()
    window.tabs.setCurrentIndex(0)
    assert window.lbl_patch_base.isHidden()


def test_patch_base_footer_preserves_long_source_and_visible_hybrid_warning(
        patch_window, tmp_path, monkeypatch):
    window, _archived, _errors = patch_window
    source = tmp_path / "base.bin"
    source.write_bytes(ref("MS41.0"))
    assert window._load_patch_base_path(str(source))
    # Exercise the long footer text without requiring a path beyond Windows MAX_PATH.
    source = tmp_path / ("long-base-" * 20 + ".bin")
    window._set_patch_base(ref("MS41.0"), str(source))
    window.tabs.setCurrentIndex(window._patch_tab_index)
    window.resize(980, 740)
    window.show()
    QApplication.processEvents()
    label = window.lbl_patch_base
    assert str(source) in label.toolTip()
    assert str(tmp_path) not in label.text()
    assert label.fontMetrics().horizontalAdvance(label.text()) > label.width()
    assert window.centralWidget().horizontalScrollBar().maximum() == 0
    assert label.geometry().right() < window.btn_about.x()
    assert label.height() == label.fontMetrics().height()
    label.grab()  # Exercise elided painting while retaining the full label text.
    assert source.name in label.text()

    monkeypatch.setattr(gui.MS41ECU, "resolve_version", lambda _data: {
        "program": "MS41.3", "cal": "MS41.0", "hybrid": "Program/calibration mismatch"})
    monkeypatch.setattr(window, "_refresh_patch_list", lambda *_args: None)
    window._set_patch_base(ref("MS41.0"), str(source))
    assert label.text().startswith("⚠ Hybrid · ")
    assert "Program MS41.3 · Cal MS41.0" in label.text()
    assert "Program/calibration mismatch" in label.toolTip()
    assert "#e8c46a" in label.styleSheet()


def test_patch_details_popup_preserves_rows_and_visible_warnings(patch_window):
    window, _archived, _errors = patch_window
    window._set_patch_base(ref("MS41.3"), "patch-rows.bin")
    window.tabs.setCurrentIndex(window._patch_tab_index)
    window.show()
    QApplication.processEvents()
    row = window._patch_rows["cal_guard"]
    toggle = row.findChild(QPushButton, "patch_details_toggle_cal_guard")
    warning = row.findChild(QLabel, "patch_validation_cal_guard")
    assert warning.text() == "Tested"
    assert warning.parent() is row
    assert warning.isVisible()
    assert window._patch_checkboxes["cal_guard"].text() == "CalGuard compatibility + recovery guard"

    def row_geometry():
        return {patch_id: (patch_row.pos(), patch_row.size())
                for patch_id, patch_row in window._patch_rows.items()}

    original_geometry = row_geometry()
    toggle.click()
    QApplication.processEvents()
    details = window.findChild(QDialog, "patch_details_cal_guard")
    assert details is not None and details.isVisible()
    assert details.windowType() == Qt.Popup
    assert row_geometry() == original_geometry
    assert warning.isVisible()
    QTest.keyClick(details, Qt.Key_Escape)
    QApplication.processEvents()
    assert details.isHidden()
    assert row_geometry() == original_geometry
    assert warning.isVisible()


@pytest.mark.parametrize("point_size", (9, 13))
@pytest.mark.parametrize("viewport_width", (640, 1120))
def test_patch_header_columns_align_with_optional_fields_and_pending_changes(
        monkeypatch, request, qtbot, point_size, viewport_width):
    app = QApplication.instance() or QApplication([])
    original_font = app.font()
    app.setFont(QFont("Segoe UI", point_size))
    request.addfinalizer(lambda: app.setFont(original_font))
    window = gui.MS41FlashGUI()
    request.addfinalizer(window.close)
    cases = (
        ("minimal", "", False, True, False),
        ("configure_only", "V2", False, False, True),
        ("installed", "Historical V1234", True, False, False),
        ("configured_installed", "V11", True, False, True),
        ("unknown", "V1", False, None, False),
    )
    metadata = {
        "minimal": ("Stable", "Tested"),
        "configure_only": ("Experimental", "Untested"),
        "installed": ("Beta", "Bench tested"),
        "configured_installed": ("Stable", "Vehicle tested"),
        "unknown": ("—", "—"),
    }
    patches = [
        {"id": patch_id, "title": "Patch " + patch_id, "description": "Details",
         "version": version, "installed": installed, "tested": tested,
         "maturity": metadata[patch_id][0], "validation": metadata[patch_id][1],
         "required_by": ["configured_installed"] if patch_id == "installed" else [],
         "status": "", "ok": True, "badge": ""}
        for patch_id, version, installed, tested, _configure in cases
    ]
    groups = [
        {"patch_id": patch_id, "editable": True, "blocked_reason": "", "parameters": []}
        for patch_id, _version, _installed, _tested, configure in cases if configure
    ]
    monkeypatch.setattr(patch_service, "available_patches", lambda _base: patches)
    monkeypatch.setattr(patch_service, "editable_parameters", lambda _base: groups)
    window._patch_base = b"layout-test"
    window._refresh_patch_list()
    window._patch_parameter_changes["configured_installed"] = {"changes": {"TEST": "1"}}
    window._on_patch_selection_changed()

    scroll = window.patches_splitter.widget(0)
    scroll.setFont(window.font())
    scroll.setParent(None)
    try:
        scroll.resize(viewport_width, 420)
        scroll.show()
        QApplication.processEvents()
        columns = {name: [] for name in ("version", "maturity", "state", "validation", "configure", "remove", "details")}
        for patch_id, version, installed, tested, configure in cases:
            row = window._patch_rows[patch_id]
            for name, expected in (
                    ("version", version or "—"), ("maturity", metadata[patch_id][0]),
                    ("state", "Installed" if installed else "Not installed"),
                    ("validation", metadata[patch_id][1])):
                label = row.findChild(QLabel, f"patch_{name}_{patch_id}")
                assert label is not None
                assert label.font().pointSize() == point_size
                assert label.text() == expected
                columns[name].append((label.mapTo(window._patch_group, QPoint()).x(), label.width()))
                assert label.width() >= label.sizeHint().width()
                assert label.alignment() == Qt.AlignCenter
            buttons = {
                "details": row.findChild(QPushButton, "patch_details_toggle_" + patch_id),
                "configure": row.findChild(QPushButton, "patch_configure_" + patch_id),
                "remove": row.findChild(QPushButton, "patch_remove_" + patch_id),
            }
            assert buttons["configure"].isEnabled() == (configure and installed)
            assert buttons["remove"].isEnabled() == (installed and patch_id != "installed")
            if not configure:
                assert "no configurable settings" in buttons["configure"].toolTip()
            if not installed:
                assert "not installed" in buttons["remove"].toolTip()
            if patch_id == "installed":
                assert "configured_installed" in buttons["remove"].toolTip()
            for name, button in buttons.items():
                assert button is not None
                columns[name].append((button.mapTo(window._patch_group, QPoint()).x(), button.width()))
                assert button.width() >= button.sizeHint().width()
        assert all(len(set(positions)) == 1 for positions in columns.values()), columns
        for name, expected in (("patch", "Patch"), ("version", "Version"),
                               ("maturity", "Maturity"), ("state", "State"), ("validation", "Validation"),
                               ("actions", "Actions")):
            header = window._patch_group.findChild(QLabel, "patch_header_" + name)
            assert header is not None and header.text() == expected
            if name == "patch":
                checkbox = window._patch_checkboxes["minimal"]
                expected_position = (checkbox.mapTo(window._patch_group, QPoint()).x(), checkbox.width())
            elif name == "actions":
                x = columns["configure"][0][0]
                right = sum(columns["details"][0])
                expected_position = (x, right - x)
            else:
                expected_position = columns[name][0]
            assert (header.mapTo(window._patch_group, QPoint()).x(), header.width()) == expected_position
            assert header.width() >= header.sizeHint().width()
        assert scroll.horizontalScrollBar().maximum() == 0
        checkbox = window._patch_checkboxes["minimal"]
        state = window._patch_status_labels["minimal"]
        checkbox.click()
        assert state.text() == "Install pending"
        checkbox.click()
        assert state.text() == "Not installed"
        details = window._patch_rows["minimal"].findChild(QPushButton, "patch_details_toggle_minimal")
        def positions():
            return (state.mapTo(scroll.widget(), state.rect().center()),
                    details.mapTo(scroll.widget(), details.rect().center()))
        geometry = positions()
        if viewport_width == 640:
            assert geometry[0].y() > geometry[1].y()
        scroll.resize(viewport_width + 1200, scroll.height())
        qtbot.waitUntil(lambda: abs(positions()[0].y() - positions()[1].y()) <= 1)
        scroll.resize(viewport_width, scroll.height())
        qtbot.waitUntil(lambda: positions() == geometry)
        assert scroll.horizontalScrollBar().maximum() == 0
    finally:
        scroll.hide()
        window.patches_splitter.insertWidget(0, scroll)
