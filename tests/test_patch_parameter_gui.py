import os
from copy import deepcopy
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

pytest.importorskip("PyQt5")
from PyQt5.QtCore import QPoint, QPointF, QSettings, Qt, QTimer
from PyQt5.QtGui import QColor, QFont, QPalette, QWheelEvent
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
    monkeypatch.setattr(gui, "scrollable_confirmation", lambda *_a, **_k: True, raising=False)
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
    dialogs = []

    def edit(dialog):
        dialogs.append(dialog)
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
        return _accept_dialog(dialog) if accept else QDialog.Rejected

    monkeypatch.setattr(QDialog, "exec_", edit)
    return dialogs


def _accept_dialog(dialog):
    # Exercise the real review/validation callback even when the modal loop is
    # replaced by an inspection function. Returning Accepted alone skips it.
    dialog.accept()
    return dialog.result()


def _validation_error(dialog):
    return "\n".join(label.text() for label in dialog.findChildren(QLabel)
                     if label.objectName().endswith("_error") and not label.isHidden())


def _assert_visible_number_captions(dialog):
    """Public fixed-IPW modes must stay legible in the narrow form."""
    for editor in dialog.findChildren(gui._PatchNumberEditor):
        if not editor.isVisible():
            continue
        for _option, button in editor.modes:
            if button.isVisible():
                assert button.width() >= button.sizeHint().width(), (button.objectName(), button.size(), button.sizeHint())
                assert button.height() >= button.sizeHint().height(), (button.objectName(), button.size(), button.sizeHint())
                if "\n" in button.text():
                    assert " ".join(button.text().split()) == " ".join(button.accessibleName().split())
                assert editor.rect().contains(button.mapTo(editor, button.rect().bottomRight()))
        value = editor.mode_value
        if value.isVisible():
            assert value.isReadOnly() and value.text()
            explanation = value.accessibleDescription()
            assert explanation
            if editor.parameter["id"].endswith("_IPW"):
                assert value.toolTip() == explanation
            if value.text() != explanation:
                assert editor.context.isVisible()
                assert editor.context.text() == explanation
                assert editor.context.height() >= editor.context.heightForWidth(editor.context.width())
            assert value.fontMetrics().horizontalAdvance(value.text()) + 8 <= value.contentsRect().width(), (
                value.text(), value.size())



def _set_number(dialog, parameter_id, value):
    editor = dialog.findChild(gui._PatchNumberEditor, parameter_id + "_editor")
    assert editor is not None
    for option, button in editor.modes:
        button.setChecked(value == option["value"])
    if not value.startswith("@"):
        editor.spin.lineEdit().setText(value + editor.spin.suffix())
    return editor


@pytest.mark.usefixtures("v24_catalog")
def test_step_arrow_refreshes_dependents_before_focus_leaves_and_after_language_change(patch_window, monkeypatch):
    window, _, errors = patch_window
    window._set_patch_base(ref("MS41.3"), "stock.bin")
    window._patch_checkboxes["ignition_cut_v24"].click()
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
        window._on_patch_configure("ignition_cut_v24")
        assert not errors and not window._patch_parameter_changes
    finally:
        gui.ui_language.apply_language(old_language)


def test_unchanged_review_repairs_only_a_stale_curve(patch_window, monkeypatch):
    window, archived, errors = patch_window
    pid = "ignition_cut_v33"
    original = patch_service.build_image(ref("MS41.3"), [pid])[0]
    damaged = bytearray(original)
    damaged[0x11A55] = 7
    image = bytes(checksum.correct_verified_checksums(damaged)[0])
    window._set_patch_base(image, "curve-test.bin")
    _edit_dialog(monkeypatch, {})
    window._on_patch_configure(pid)
    assert window._patch_parameter_changes[pid]["changes"] == {"CUT_PROGRESSIVE_RANGE": "0"}
    assert window._patch_base == image
    window._on_patches_build()
    assert archived == [original] and not errors


def test_installed_parameter_patch_has_configure_button(patch_window, monkeypatch):
    window, archived, errors = patch_window
    image = patch_service.build_image(ref("MS41.3"), ["ignition_cut_v33"])[0]
    window._set_patch_base(image, "parameter-test.bin")

    group = window._patch_parameter_groups["ignition_cut_v33"]
    button = window._patch_rows["ignition_cut_v33"].findChild(
        QPushButton, "patch_configure_ignition_cut_v33")
    assert group["editable"] is True
    assert len(group["parameters"]) == 12
    assert button is not None and button.isEnabled()

    _edit_dialog(monkeypatch, {"CUTRPM": "4000"})
    button.click()
    assert window._patch_base == image
    assert window.btn_patches_build.isEnabled()
    window._on_patches_build()

    expected = patch_service.apply_parameter_changes(
        image, "ignition_cut_v33", {"CUTRPM": "4000"})[0]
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
    key = "ignition_cut_v33"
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
            assert window._patch_status_labels["launch_control_v30"].text() == tr("Not installed")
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
    source = patch_service.build_image(ref("MS41.3"), ["ignition_cut_v33"])[0]
    source = patch_service.apply_parameter_changes(
        source, "ignition_cut_v33", {"CUTRPM": "4000"})[0]
    window._set_patch_base(source, "current-values.bin")
    reviews = []
    monkeypatch.setattr(gui, "scrollable_confirmation",
                        lambda _parent, _title, text, **_k: reviews.append(text) or True)

    def edit(dialog):
        assert dialog.findChild(QSpinBox, "CUTRPM").value() == 4000
        assert dialog.findChild(QPushButton, "CUT_HYST_mode_legacy_zero").isChecked()
        assert dialog.findChild(QSpinBox, "CUT_FUEL_PCT").value() == 0
        assert dialog.findChild(QComboBox, "CUT_MODE").currentData() == "off"
        editor = _set_number(dialog, "CUTRPM", "4200")
        assert editor.context.text() == "Will use 4192 RPM"
        return _accept_dialog(dialog)

    monkeypatch.setattr(QDialog, "exec_", edit)
    window._on_patch_configure("ignition_cut_v33")
    assert "4000 RPM → 4192 RPM" in reviews[0]
    assert window._patch_parameter_changes["ignition_cut_v33"]["changes"] == {"CUTRPM": "4192"}
    _edit_dialog(monkeypatch, {"CUTRPM": "4200"}, expected={"CUTRPM": "4192"})
    window._on_patch_configure("ignition_cut_v33")
    assert len(reviews) == 1  # Rounding to the existing draft is a harmless no-op.
    assert not errors


def test_coolant_draft_quantizes_and_cancel_does_not_erase_either_limit(patch_window, monkeypatch):
    window, archived, errors = patch_window
    cut, launch = "ignition_cut_v33", "launch_control_v30"
    image = patch_service.build_image(ref("MS41.3"), [cut, launch])[0]
    window._set_patch_base(image, "coolant.bin")
    reviews = []
    monkeypatch.setattr(gui, "scrollable_confirmation",
                        lambda _parent, _title, text, **_k: reviews.append(text) or True)
    _edit_dialog(monkeypatch, {"CUT_MAX_ECT": "100"}, expected={"CUT_MAX_ECT": "@off"})
    window._on_patch_configure(cut)
    assert "Off → 99.75 °C" in reviews[-1]
    _edit_dialog(monkeypatch, {"LC_CUTTYPE": "ignition", "LC_MAX_ECT": "105"},
                 expected={"LC_MAX_ECT": "@off"})
    window._on_patch_configure(launch)
    assert "Off → 105.00 °C" in reviews[-1]
    _edit_dialog(monkeypatch, {"CUT_MAX_ECT": "@off"}, expected={"CUT_MAX_ECT": "99.75"}, accept=False)
    window._on_patch_configure(cut)
    assert window._patch_base == image and not errors
    window._on_patches_build()
    assert len(archived) == 1 and archived[0][0x11A75:0x11A77] == bytes([197, 204])
    assert checksum.verify_checksum(archived[0])[0]


@pytest.mark.parametrize("points", [9, 14])
def test_pending_launch_protects_configured_cut_and_reviews_ignition_risk(
        patch_window, monkeypatch, tmp_path, points, request):
    window, archived, errors = patch_window
    cut, launch = "ignition_cut_v33", "launch_control_v30"
    installed = patch_service.build_image(ref("MS41.3"), [cut])[0]
    source = patch_service.apply_parameter_changes(installed, cut, {"CUT_MAX_ECT": "100"})[0]
    previous = QApplication.font()
    request.addfinalizer(lambda: QApplication.setFont(previous))
    QApplication.setFont(QFont("Segoe UI", points))
    window._set_patch_base(source, "configured-cut.bin")
    window.tabs.setCurrentIndex(window._patch_tab_index)
    window.resize(1120, 800)
    window.show()
    remove = window._patch_rows[cut].findChild(QPushButton, "patch_remove_" + cut)
    assert remove.isEnabled()
    _edit_dialog(monkeypatch, {"CUTRPM": "4000"})
    window._on_patch_configure(cut)
    window._patch_checkboxes[launch].click()
    QApplication.processEvents()
    assert remove.font().pointSize() == points
    assert not remove.isEnabled() and "Launch Control" in remove.toolTip()
    assert window._patch_configure_buttons[cut].isEnabled()
    assert window.btn_patches_build.isEnabled()
    scroll = window._native_patch_scroll
    scroll.ensureWidgetVisible(window._patch_rows[launch])
    QApplication.processEvents()
    for button in (remove, window._patch_configure_buttons[launch]):
        assert scroll.viewport().rect().contains(button.mapTo(scroll.viewport(), button.rect().center()))
    assert scroll.grab().save(str(tmp_path / f"pending-{points}.png"))
    window._on_patch_remove(cut)
    assert window._patch_base == source and not window._patch_removed_ids
    assert window._patch_parameter_changes[cut]["changes"]["CUTRPM"] == "4000"
    window._patch_checkboxes[launch].click()
    assert remove.isEnabled()
    window._patch_checkboxes[launch].click()
    messages = []
    monkeypatch.setattr(QMessageBox, "warning", lambda _w, _t, message, *_: messages.append(message) or QMessageBox.Yes)
    window._on_patches_build()
    assert len(messages) == 1 and "HIGHLY EXPERIMENTAL" in messages[0]
    assert not errors and len(archived) == 1
    assert archived[0][0x11A75] == source[0x11A75] == 197
    assert {cut, launch} <= window._patch_installed_ids


@pytest.mark.parametrize("newer", ["file", "draft"])
def test_delayed_base_read_preserves_newer_native_work(patch_window, monkeypatch, newer):
    window, archived, errors = patch_window
    window.tabs.setCurrentIndex(window._patch_tab_index)
    cut = "ignition_cut_v33"
    source = patch_service.build_image(ref("MS41.3"), [cut])[0]
    payload = ref("MS41.2")
    window._set_patch_base(source, "base.bin")
    window._ds2 = object()
    window._connection_port = "COM1"
    try:
        pending = {}
        monkeypatch.setattr(window, "_run_task", lambda task, on_success: pending.update(task=task, done=on_success))
        monkeypatch.setattr(window, "_ds2_read", lambda *_: payload)
        window._on_patches_read_ecu()
        if newer == "file":
            window._set_patch_base(source, "another.bin")
        else:
            _edit_dialog(monkeypatch, {"CUTRPM": "4000"})
            window._on_patch_configure(cut)
        def fail():
            pytest.fail("worker queried a transport control")

        monkeypatch.setattr(window, "_auto_transfer_route", fail)
        monkeypatch.setattr(window, "_softbsl_entry_mode", fail)
        pending["done"](pending["task"](lambda *a: None, lambda *a: None))
        assert window._current_full_read_for_connection() == payload
        assert window._patch_base == source
        assert window._patch_base_source == ("another.bin" if newer == "file" else "base.bin")
        if newer == "draft":
            assert window._patch_parameter_changes[cut]["changes"]["CUTRPM"] == "4000"
        assert "edits were kept" in window.patches_log.toPlainText()
        assert not archived and not errors
    finally:
        window._ds2 = None
        window._connection_port = None


def test_launch_configuration_rejects_zero_arm_speed(patch_window, monkeypatch):
    window, archived, errors = patch_window
    source = patch_service.build_image(
        ref("MS41.3"), ["ignition_cut_v33", "launch_control_v30"])[0]
    window._set_patch_base(source, "launch-arm-speed.bin")
    group = window._patch_parameter_groups["launch_control_v30"]
    arm_speed = next(parameter for parameter in group["parameters"]
                     if parameter["id"] == "LC_ARMSPEED")
    assert arm_speed["minimum"] == "1"

    dialogs = _edit_dialog(monkeypatch, {"LC_ARMSPEED": "0"})
    window._on_patch_configure("launch_control_v30")

    assert "Arm speed must be between 1" in _validation_error(dialogs[-1])
    assert not errors
    assert window._patch_base == source
    assert not window._patch_parameter_changes
    assert not archived


@pytest.mark.parametrize("mode,strategy,error", (
    ("always", None, "LC_CUTTYPE"), ("pin80", "ignition", "LC_CLUTCHPOL"),
))
def test_launch_dialog_rejects_enabled_unknown_choices(patch_window, monkeypatch, mode, strategy, error):
    window, archived, errors = patch_window
    launch = "launch_control_v30_ms410"
    source = patch_service.build_image(ref("MS41.0"), ["ignition_cut_v33_ms410", launch])[0]
    window._set_patch_base(source, "unknown-launch-choice.bin")
    changes = {"LC_SW": mode, "LC_ARMSPEED": "1", "LC_MAXSPEED": "10"}
    if strategy:
        changes["LC_CUTTYPE"] = strategy
    dialogs = _edit_dialog(monkeypatch, changes)
    window._on_patch_configure(launch)
    label = next(parameter["label"] for parameter in window._patch_parameter_groups[launch]["parameters"]
                 if parameter["id"] == error)
    assert label in _validation_error(dialogs[-1])
    assert not errors
    assert window._patch_base == source and not window._patch_parameter_changes and not archived


def test_ms410_throttle_angle_and_launch_rearm_feedback_reach_desktop(patch_window, monkeypatch):
    window, archived, errors = patch_window
    launch = "launch_control_v30_ms410"
    source = patch_service.build_image(ref("MS41.0"), ["ignition_cut_v33_ms410", launch])[0]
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
        return _accept_dialog(dialog)

    monkeypatch.setattr(QDialog, "exec_", edit)
    window._on_patch_configure(launch)
    window._on_patches_build()
    offset = patch_service.definitions()[launch]["cave"]["cals"]["LC_MINTPS"]
    assert archived[-1][offset] == 107
    assert not errors


@pytest.mark.parametrize("mode", ["always", "off"])
def test_loaded_zero_arm_speed_requires_an_explicit_edit(patch_window, monkeypatch, mode):
    window, archived, errors = patch_window
    launch = "launch_control_v30"
    source = patch_service.build_image(ref("MS41.3"), ["ignition_cut_v33", launch])[0]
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

    dialogs = _edit_dialog(monkeypatch, {"LC_IGN_ANGLE": "-10.125"}, expected={"LC_ARMSPEED": "0"})
    window._on_patch_configure(launch)
    assert window._patch_base == source and not archived
    if mode == "always":
        assert "Arm speed must be at least 1" in _validation_error(dialogs[-1])
        assert not window._patch_parameter_changes
        assert not errors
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
    launch = "launch_control_v30"
    source = patch_service.build_image(ref("MS41.3"), ["ignition_cut_v33", launch])[0]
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


@pytest.mark.usefixtures("v24_catalog")
def test_launch_fixed_angle_number_control_accepts_negative_and_keeps_off_distinct(
        patch_window, monkeypatch):
    window, archived, errors = patch_window
    launch = "launch_control_v20"
    source = patch_service.build_image(ref("MS41.3"), ["ignition_cut_v24", launch])[0]
    window._set_patch_base(source, "launch-angle.bin")

    def edit(dialog):
        editor = dialog.findChild(gui._PatchNumberEditor, "LC_IGN_ANGLE_editor")
        assert editor.input_value() == "@off"
        assert editor.spin.minimum() == -23.625 and editor.spin.maximum() == 0
        assert editor.spin.singleStep() == 0.375
        _set_number(dialog, "LC_IGN_ANGLE", "-10")
        return _accept_dialog(dialog)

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
    ("ignition_cut_v33", "CUT_RETARD_RANGE", "CUT_IGN_ANGLE", "CUTRPM"),
    ("launch_control_v30", "LC_RETARD_RANGE", "LC_CUT_IGN_ANGLE", "LC_MAXRPM"),
])
def test_ignition_retard_dialog_shows_lower_threshold_and_saves_independent_angle(
        patch_window, monkeypatch, patch_id, range_id, angle_id, limit_id):
    window, archived, errors = patch_window
    source = patch_service.build_image(
        ref("MS41.3"), ["ignition_cut_v33", "launch_control_v30"])[0]
    source = patch_service.apply_parameter_changes(source, patch_id, {limit_id: "4000"})[0]
    window._set_patch_base(source, "ignition-retard.bin")

    def edit(dialog):
        hint = dialog.findChild(QLabel, range_id + "_help")
        assert "3808 RPM" in hint.text()
        angle = dialog.findChild(gui._PatchNumberEditor, angle_id + "_editor")
        mode = dialog.findChild(QComboBox, range_id.split("_")[0] + "_MODE")
        assert mode.currentData() == "off"
        mode.setCurrentIndex(mode.findData("absolute"))
        assert angle.input_value() == "0.000"
        assert angle.spin.minimum() == -23.625 and angle.spin.maximum() == 24
        _set_number(dialog, range_id, "256")
        assert "3744 RPM" in hint.text()
        _set_number(dialog, angle_id, "-10")
        return _accept_dialog(dialog)

    monkeypatch.setattr(QDialog, "exec_", edit)
    window._on_patch_configure(patch_id)
    window._on_patches_build()
    expected = patch_service.apply_parameter_changes(source, patch_id, {
        range_id: "256", angle_id: "-10.125", range_id.split("_")[0] + "_MODE": "absolute",
    })[0]
    assert archived == [expected] and not errors


@pytest.mark.parametrize("patch_id,prefix,limit_id,angle_id", [
    ("ignition_cut_v33", "CUT", "CUTRPM", "CUT_IGN_ANGLE"),
    ("launch_control_v30", "LC", "LC_MAXRPM", "LC_CUT_IGN_ANGLE"),
])
def test_timing_preview_tracks_hysteresis_and_modes_without_saving(
        patch_window, monkeypatch, patch_id, prefix, limit_id, angle_id):
    window, archived, errors = patch_window
    source = patch_service.build_image(ref("MS41.3"), ["ignition_cut_v33", "launch_control_v30"])[0]
    settings = {limit_id: "4000", prefix + "_RETARD_RANGE": "32",
                prefix + "_HYST": "0", prefix + "_MODE": "absolute", angle_id: "-10.125"}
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
        mode = dialog.findChild(QComboBox, prefix + "_MODE")
        mode.setCurrentIndex(mode.findData("off"))
        assert "Timing is off" in timing.text()
        assert "spark stays cut" not in timing.text()
        _set_number(dialog, prefix + "_HYST", "4000")
        assert "uses zero hysteresis" in release.text()
        assert "Spark resumes below 4000 RPM" in release.text()
        return QDialog.Rejected

    monkeypatch.setattr(QDialog, "exec_", edit)
    window._on_patch_configure(patch_id)
    assert window._patch_base == source and not window._patch_parameter_changes
    assert not archived and not errors


@pytest.mark.parametrize("prefix,word,points", (("CUT", 4076, 10), ("LC", 4116, 14)))
def test_fractional_fuel_is_preserved_until_explicit_reset(
        patch_window, monkeypatch, prefix, word, points):
    window, archived, errors = patch_window
    cut, launch = "ignition_cut_v33", "launch_control_v30"
    pid = cut if prefix == "CUT" else launch
    fuel = prefix + "_FUEL_PCT"
    rpm = "CUTRPM" if prefix == "CUT" else "LC_MAXRPM"
    source = bytearray(patch_service.build_image(ref("MS41.3"), [cut, launch])[0])
    cals = patch_service.definitions()[pid]["cave"]["cals"]
    if prefix == "LC":
        source[cals["LC_CUTTYPE"]] = 1
    addr = cals[fuel]
    source[addr:addr + 2] = word.to_bytes(2, "little")
    window._set_patch_base(bytes(checksum.correct_verified_checksums(source)[0]), "imported.bin")
    _edit_dialog(monkeypatch, {rpm: "4000"}, expected={fuel: f"@raw:{word:04X}"})
    window._on_patch_configure(pid)
    assert window._patch_parameter_changes[pid]["changes"] == {rpm: "4000"}
    assert window._build_patch_image([])[0][addr:addr + 2] == source[addr:addr + 2]

    def reset(dialog):
        dialog.show()
        dialog.resize(420, 480)
        QApplication.processEvents()
        assert dialog.findChild(gui.QScrollArea).horizontalScrollBar().maximum() == 0
        editor = dialog.findChild(gui._PatchNumberEditor, fuel + "_editor")
        assert editor.parameter["fuel_noncanonical"]
        assert editor.mode_value.text() == f"{100 * (word - 4096) / 4096:+.4f} % (0x{word:04X})"
        hint = dialog.findChild(QLabel, fuel + "_help")
        assert "Imported fractional correction" in hint.text()
        assert ("No pulse duration cap" in hint.text()) == (word > 4096)
        keep = editor.modes[0][1]
        assert keep.isChecked() and not editor.spin.isEnabled()
        keep.click()
        assert editor.spin.isEnabled() and editor.input_value() == "0"
        assert "Imported fractional correction" not in hint.text()
        return _accept_dialog(dialog)

    old_font = QApplication.font()
    font = QFont(old_font)
    font.setPointSize(points)
    try:
        QApplication.setFont(font)
        monkeypatch.setattr(QDialog, "exec_", reset)
        window._on_patch_configure(pid)
    finally:
        QApplication.setFont(old_font)
    assert window._patch_parameter_changes[pid]["changes"] == {rpm: "4000", fuel: "0"}
    window._on_patches_build()
    assert archived[-1][addr:addr + 2] == (4096).to_bytes(2, "little")
    assert checksum.verify_checksum(archived[-1])[0] and not errors


@pytest.mark.parametrize("raw", [0x40, 0xFE])
@pytest.mark.usefixtures("v24_catalog")
def test_unknown_launch_angle_stays_disabled_until_explicitly_changed(
        patch_window, monkeypatch, raw):
    window, archived, errors = patch_window
    launch = "launch_control_v20"
    source = bytearray(patch_service.build_image(
        ref("MS41.3"), ["ignition_cut_v24", launch])[0])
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
        return _accept_dialog(dialog)

    monkeypatch.setattr(QDialog, "exec_", set_angle)
    window._on_patch_configure(launch)
    window._on_patches_build()
    assert archived[-1][address] == 36
    assert not errors


def test_launch_fuel_hysteresis_dialog_keeps_stock_and_custom_choices(patch_window, monkeypatch):
    window, archived, errors = patch_window
    launch = "launch_control_v30"
    source = patch_service.build_image(ref("MS41.3"), ["ignition_cut_v33", launch])[0]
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
        return _accept_dialog(dialog)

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
    ignition = "ignition_cut_v33"
    launch = "launch_control_v30"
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
    patch_id = "ignition_cut_v33"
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
        dialogs = _edit_dialog(
            monkeypatch, {"CUTRPM": "invalid" if action == "invalid-value" else "4800"},
            expected={"CUTRPM": "4000"}, accept=action != "cancel-dialog",
        )
        if action == "cancel-review":
            monkeypatch.setattr(gui, "scrollable_confirmation", lambda *_a, **_k: False)
        window._on_patch_configure(patch_id)
        if action == "invalid-value":
            assert _validation_error(dialogs[-1])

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
    assert bool(errors) == (action == "stale-descriptor")


def test_selected_patch_rejects_incompatible_bytes_before_configure(patch_window, monkeypatch):
    window, archived, errors = patch_window
    patch_id = "ignition_cut_v33"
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
    patch_id = "ignition_cut_v33"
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
@pytest.mark.usefixtures("v24_catalog")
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
                 if group["patch_id"] == "launch_control_v30")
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
        rendered_mode = editor.mode_value.grab().toImage()
        assert rendered_mode.pixelColor(0, rendered_mode.height() // 2).name() == "#555555"
        dialog.resize(dialog.width(), 650)
        QApplication.processEvents()
        assert editor.height() < 100  # Extra space stays below the controls.
        assert editor.mode_value.height() < 40
        return QDialog.Rejected

    monkeypatch.setattr(QDialog, "exec_", inspect)
    window._on_patch_configure(patch_id)
    assert not errors


@pytest.mark.usefixtures("v24_catalog")
def test_configuration_aligns_fields_modes_and_help(patch_window, monkeypatch):
    window, _archived, errors = patch_window
    image = patch_service.build_image(ref("MS41.3"), ["ignition_cut_v24"])[0]
    window._set_patch_base(image, "aligned-fields.bin")

    def inspect(dialog):
        dialog.show()
        QApplication.processEvents()
        positions, control_heights = [], []
        for parameter_id in ("CUTSW", "CUTRPM", "CUT_HYST", "CUT_IPW"):
            editor = dialog.findChild(gui._PatchNumberEditor, parameter_id + "_editor")
            field = ((editor.mode_value if editor.mode_value.isVisible() else editor.spin)
                     if editor else dialog.findChild(QComboBox, parameter_id))
            point = field.mapTo(dialog, QPoint())
            container = dialog.findChild(gui.QWidget, parameter_id + "_field")
            outer = container.mapTo(dialog, QPoint())
            positions.append((outer.x(), container.width()))
            control_heights.append(field.height())
            label = dialog.findChild(QLabel, parameter_id + "_label")
            label_y = label.mapTo(dialog, QPoint()).y()
            assert label_y == point.y() or label_y + label.height() <= point.y()
            help_text = dialog.findChild(QLabel, parameter_id + "_help")
            if help_text:
                assert help_text.mapTo(dialog, QPoint()).x() == point.x()
            if editor:
                assert editor.context.isHidden()  # No duplicate preview for unchanged values.
                for _option, button in editor.modes:
                    assert button.mapTo(dialog, QPoint()).y() == point.y()
                    assert button.height() == field.height()
                rightmost = editor.modes[-1][1] if editor.modes else field
                assert rightmost.mapTo(dialog, QPoint()).x() + rightmost.width() == outer.x() + container.width()
            else:
                assert point.x() + field.width() == outer.x() + container.width()
        assert len(set(positions)) == 1
        assert len(set(control_heights)) == 1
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
        # Dynamic values are styled fields, not an unaligned free-floating label.
        assert dialog.findChild(gui._PatchNumberEditor, "CUT_IPW_editor").mode_value.isReadOnly()
        return QDialog.Rejected

    monkeypatch.setattr(QDialog, "exec_", inspect)
    window._on_patch_configure("ignition_cut_v24")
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
        monkeypatch, request, qtbot, tmp_path, point_size, viewport_width):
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
        for _ in range(12):
            QApplication.processEvents()
        if abs(positions()[0].y() - positions()[1].y()) > 1:
            scroll.grab().save(str(tmp_path / "wide-patch-row.png"))
        assert abs(positions()[0].y() - positions()[1].y()) <= 1, (
            positions(), state.geometry(), details.geometry(),
            [(c._compact, c._actions_below, c.geometry(), c.metadata.geometry(), c.actions.geometry())
             for c in window._patch_columns[:2]])
        scroll.resize(viewport_width, scroll.height())
        qtbot.waitUntil(lambda: positions() == geometry)
        assert scroll.horizontalScrollBar().maximum() == 0
    finally:
        scroll.hide()
        window.patches_splitter.insertWidget(0, scroll)


@pytest.mark.parametrize("old_cut,old_launch", [("v22", "v20"), ("v25", "v22"), ("v26", "v23")])
def test_ms411_selecting_engine_shows_retained_launch_and_respects_removal(
        patch_window, monkeypatch, old_cut, old_launch):
    window, _, errors = patch_window
    old_ids = [f"ignition_cut_{old_cut}_ms411", f"launch_control_{old_launch}_ms411"]
    engine = patch_service.patch_ms41
    source = bytearray(engine.build(ref("MS41.1"), old_ids, allow_deprecated=True)[0])
    cals = patch_service.definitions()[old_ids[1]]["cave"]["cals"]
    addr = cals["LC_IPW" if old_launch == "v20" else "LC_FUEL_PCT"]
    source[addr:addr + 2] = (2247 if old_launch == "v20" else 4915).to_bytes(2, "little")
    if old_cut == "v26":
        addr = patch_service.definitions()[old_ids[0]]["cave"]["cals"]["CUT_FUEL_PCT"]
        source[addr:addr + 2] = (4915).to_bytes(2, "little")
    window._set_patch_base(bytes(checksum.correct_verified_checksums(source)[0]), "retained.bin")
    cut, launch = "ignition_cut_v33_ms411", "launch_control_v30_ms411"
    window._patch_checkboxes[cut].click()
    assert window._patch_checkboxes[launch].isChecked()
    assert window._patch_configure_buttons[launch].isEnabled()
    messages = []
    monkeypatch.setattr(QMessageBox, "warning", lambda _w, _t, message, *_: messages.append(message) or QMessageBox.No)
    window._on_patches_build()
    assert ("12 ms \u2192 0% (native)" in messages[-1]) == (old_launch == "v20")
    assert messages[-1].count("longer injector pulses") == int(old_launch != "v20")
    assert ("longer injector pulses" in window._patch_checkboxes[launch].toolTip()) == (old_launch != "v20")
    if old_cut == "v26":
        assert "Ignition Cut V33" in messages[-1] and "Launch Control / 2-step V30" in messages[-1]
    window._patch_checkboxes[launch].click()
    assert not window._patch_checkboxes[cut].isChecked()
    window._patch_checkboxes[cut].click()
    window._on_patch_remove(old_ids[1])
    assert window._patch_checkboxes[cut].isChecked()
    assert not window._patch_checkboxes[launch].isChecked()
    assert not errors


@pytest.mark.parametrize("family,suffix", [("MS41.2", "_ms412"), ("MS41.3", "")])
def test_launch_v25_upgrade_and_ignition_draft_lifetime(v28_catalog, patch_window, monkeypatch, family, suffix):
    window, _, errors = patch_window
    installed = "ignition_cut_v27" + suffix
    cut = installed if suffix else "ignition_cut_v28"
    launch = "launch_control_v25" + suffix
    source = patch_service.patch_ms41.build(
        ref(family), [installed, "launch_control_v24" + suffix], allow_deprecated=True)[0]
    window._set_patch_base(source, "launch-v24.bin")
    engine_box, launch_box = (window._patch_checkboxes[key] for key in (cut, launch))
    assert engine_box.isChecked() == (cut == installed)
    if cut != installed:
        engine_box.click()
    assert launch_box.isChecked() == (cut != installed)
    assert engine_box.isChecked() and launch_box.isEnabled()
    _edit_dialog(monkeypatch, {"CUTRPM": "6400"})
    window._on_patch_configure(cut)
    changes = deepcopy(window._patch_parameter_changes[cut])
    if not launch_box.isChecked():
        launch_box.click()
    assert window._patch_configure_buttons[launch].isEnabled()
    _edit_dialog(monkeypatch, {"LC_SW": "pin80", "LC_RELEASE": "switch"}, accept=False)
    window._on_patch_configure(launch)
    assert launch not in window._patch_parameter_changes
    _edit_dialog(monkeypatch, {}, expected={"LC_RELEASE": "hold"}, accept=False)
    window._on_patch_configure(launch)
    assert window._patch_parameter_changes[cut] == changes
    launch_box.click()
    # On SS1v2 both upgrades are linked. V27 remains installed on MS41.2.
    assert engine_box.isChecked() == (cut == installed) and not launch_box.isChecked()
    launch_box.click()
    assert engine_box.isChecked() and launch_box.isChecked()
    # Deselecting an uninstalled upgrade discards its draft, as for other patches.
    if cut == installed:
        assert window._patch_parameter_changes[cut] == changes
    else:
        assert cut not in window._patch_parameter_changes
    assert not errors


@pytest.mark.parametrize("points", [10, 14])
def test_current_pair_preview_and_active_fields(patch_window, monkeypatch, tmp_path, points):
    window, archived, errors = patch_window
    engine = patch_service.patch_ms41
    old = engine.build(ref("MS41.3"), ["ignition_cut_v24", "launch_control_v20"],
                       allow_deprecated=True)[0]
    old = bytearray(old)
    old[0x16A68:0x16A6A] = (2247).to_bytes(2, "little")
    old[0x107E9:0x107EB] = bytes(2)
    old = bytes(checksum.correct_checksums(old)[0])
    window._set_patch_base(old, "previous.bin")
    cut, launch = "ignition_cut_v33", "launch_control_v30"
    window._patch_checkboxes[cut].click()
    assert window._patch_checkboxes[launch].isChecked()
    assert window._patch_configure_buttons[launch].isEnabled()
    messages = []
    monkeypatch.setattr(QMessageBox, "warning", lambda _w, _t, message, *_: messages.append(message) or QMessageBox.Yes)

    def inspect(dialog):
        dialog.show()
        mode = dialog.findChild(QComboBox, "LC_MODE")
        assert mode.currentData() == "off"
        strategy = dialog.findChild(QComboBox, "LC_CUTTYPE")
        switch = dialog.findChild(QComboBox, "LC_SW")
        polarity = dialog.findChild(QComboBox, "LC_CLUTCHPOL")
        release = dialog.findChild(QComboBox, "LC_RELEASE")
        assert release.currentData() == "hold"
        switch.setCurrentIndex(switch.findData("pin80"))
        assert release.isEnabled()
        release.setCurrentIndex(release.findData("switch"))
        polarity.setCurrentIndex(polarity.findData("active_high"))
        strategy.setCurrentIndex(strategy.findData("fuel"))
        for field, value in (("LC_ARMSPEED", 5), ("LC_MAXSPEED", 30), ("LC_MINTPS", 50)):
            dialog.findChild(gui._PatchNumberEditor, field + "_editor").spin.setValue(value)
        QApplication.processEvents()
        assert "next input check" in dialog.findChild(QLabel, "LC_RELEASE_help").text()
        dialog.grab().save(str(tmp_path / f"release-{points}.png"))
        language = gui.ui_language.language()
        try:
            for tag, phrase in (("es-MX", "siguiente lectura"), ("fr-FR", "prochaine lecture")):
                gui.ui_language.apply_language(tag)
                QApplication.processEvents()
                dialog.grab().save(str(tmp_path / f"release-{tag}-{points}.png"))
                hint = dialog.findChild(QLabel, "LC_RELEASE_help")
                assert phrase in hint.text()
                assert hint.height() >= hint.heightForWidth(hint.width())
        finally:
            gui.ui_language.apply_language(language)
            QApplication.processEvents()
        switch.setCurrentIndex(switch.findData("always"))
        assert not polarity.isEnabled() and not release.isEnabled()
        switch.setCurrentIndex(switch.findData("off"))
        assert polarity.isEnabled() and not release.isEnabled() and release.currentData() == "switch"
        strategy.setCurrentIndex(strategy.findData("fuel"))
        assert not mode.isEnabled()
        peak = dialog.findChild(QComboBox, "LC_PROGRESSIVE_MAX")
        assert not peak.isVisible() and peak.currentData() == "6"
        strategy.setCurrentIndex(strategy.findData("ignition"))
        assert peak.isVisible() and peak.count() == 16
        _set_number(dialog, "LC_PROGRESSIVE_RANGE", "192")
        peak.setCurrentIndex(peak.findData("11"))
        strategy.setCurrentIndex(strategy.findData("fuel"))
        assert not peak.isVisible()
        strategy.setCurrentIndex(strategy.findData("ignition"))
        assert peak.currentData() == "11"
        scroll = dialog.findChild(gui.QScrollArea)
        QApplication.processEvents()
        scroll.ensureWidgetVisible(peak)
        QApplication.processEvents()
        assert scroll.viewport().rect().contains(peak.mapTo(scroll.viewport(), peak.rect().center()))
        dialog.grab().save(str(tmp_path / f"progressive-{points}.png"))
        for key in ("LC_HYST", "LC_PROGRESSIVE_RANGE"):
            hint = dialog.findChild(QLabel, key + "_help")
            assert hint.height() >= hint.heightForWidth(hint.width()), key
        assert mode.isEnabled() and not dialog.findChild(QComboBox, "LC_FUEL_MODE").isEnabled()
        rel = dialog.findChild(QLabel, "LC_REL_label")
        cap = dialog.findChild(QLabel, "LC_CUT_IGN_ANGLE_label")
        assert not rel.isVisible() and not cap.isVisible()
        mode.setCurrentIndex(mode.findData("relative"))
        assert rel.isVisible() and not cap.isVisible()
        mode.setCurrentIndex(mode.findData("absolute"))
        assert cap.isVisible() and not rel.isVisible()
        _set_number(dialog, "LC_FUEL_PCT", "20")
        _set_number(dialog, "LC_CUT_IGN_ANGLE", "6")
        QApplication.processEvents()
        scroll.ensureWidgetVisible(cap)
        QApplication.processEvents()
        assert scroll.horizontalScrollBar().maximum() == 0
        assert scroll.viewport().rect().contains(cap.mapTo(scroll.viewport(), cap.rect().center()))
        dialog.grab().save(str(tmp_path / f"current-pair-{points}.png"))
        return _accept_dialog(dialog)

    before = QApplication.font()
    try:
        larger = QFont(before)
        larger.setPointSize(points)
        QApplication.setFont(larger)
        monkeypatch.setattr(QDialog, "exec_", inspect)
        window._on_patch_configure(launch)
        window._on_patches_build()
    finally:
        QApplication.setFont(before)
    assert not errors
    assert "12 ms \u2192 0% (native)" in messages[-1]
    assert "0 ms \u2192 +20%" in messages[-1]
    assert int.from_bytes(archived[-1][0x107E9:0x107EB], "little") == 4915
    assert archived[-1][0x107EF] == 79
    assert archived[-1][0x11A61:0x11A71] == bytes([11, 9, 7, 6, 4, 2]) + bytes(10)
    assert archived[-1][0x11A73:0x11A75] == bytes([6, 11])


_CURRENT_LIMITER_GROUPS = {
    "CUT": (
        ("limiter", "Limiter", ("CUTSW", "CUTRPM", "CUT_HYST", "CUT_MAX_ECT")),
        ("progressive", "Progressive cut", ("CUT_PROGRESSIVE_RANGE", "CUT_PROGRESSIVE_MAX")),
        ("timing_fuel", "Timing and fuel", ("CUT_MODE", "CUT_REL", "CUT_IGN_ANGLE",
                                             "CUT_TRANSITION", "CUT_RETARD_RANGE", "CUT_FUEL_PCT")),
    ),
    "LC": (
        ("activation", "Activation", ("LC_SW", "LC_CLUTCHPOL", "LC_RELEASE", "LC_ARMSPEED", "LC_MAXSPEED", "LC_MINTPS")),
        ("cut_strategy", "Cut strategy", ("LC_CUTTYPE", "LC_MAXRPM")),
        ("fuel_cut", "Fuel-cut settings", ("LC_HARDRPM", "LC_FUEL_HYST_B", "LC_FUEL_HYST_A",
                                           "LC_FUEL_MODE", "LC_FUEL_REL", "LC_IGN_ANGLE")),
        ("ignition_cut", "Ignition-cut settings", ("LC_HYST", "LC_MAX_ECT", "LC_PROGRESSIVE_RANGE", "LC_PROGRESSIVE_MAX",
                                                   "LC_MODE", "LC_REL", "LC_CUT_IGN_ANGLE", "LC_TRANSITION",
                                                   "LC_RETARD_RANGE", "LC_FUEL_PCT")),
    ),
}


@pytest.mark.parametrize("patch_id,prefix", (("ignition_cut_v33", "CUT"), ("launch_control_v30", "LC")))
@pytest.mark.parametrize("points", (9, 14))
def test_current_limiter_layout_collapses_rows_and_restores_geometry(
        patch_window, monkeypatch, tmp_path, patch_id, prefix, points):
    window, archived, errors = patch_window
    source = patch_service.build_image(ref("MS41.3"), ["ignition_cut_v33", "launch_control_v30"])[0]
    window._set_patch_base(source, "current-limiters.bin")
    groups = _CURRENT_LIMITER_GROUPS[prefix]
    expected_order = [key for _group, _title, keys in groups for key in keys]
    group_for = {key: group for group, _title, keys in groups for key in keys}
    assert set(expected_order) == {
        parameter["id"] for parameter in window._patch_parameter_groups[patch_id]["parameters"]}
    before_font = QApplication.font()
    language = gui.ui_language.language()

    def inspect(dialog):
        dialog.resize(720, 760 if prefix == "CUT" else 680)
        dialog.show()
        dialog.activateWindow()
        QApplication.processEvents()
        dialog.grab().save(str(tmp_path / f"{patch_id}-default-{points}.png"))
        scroll = dialog.findChild(gui.QScrollArea)
        body = scroll.widget()
        mode = dialog.findChild(QComboBox, prefix + "_MODE")
        strategy = dialog.findChild(QComboBox, "LC_CUTTYPE")
        if strategy is not None:
            strategy.setCurrentIndex(strategy.findData("ignition"))
        mode.setCurrentIndex(mode.findData("off"))
        QApplication.processEvents()

        def visible_rows():
            rows = []
            for label in dialog.findChildren(QLabel):
                if label.objectName().endswith("_label") and label.isVisible():
                    key = label.objectName()[:-6]
                    field = dialog.findChild(gui.QWidget, key + "_field")
                    if field is not None and field.isVisible():
                        rows.append((key, label, field))
            return sorted(rows, key=lambda row: min(row[1].mapTo(body, QPoint()).y(), row[2].mapTo(body, QPoint()).y()))

        def check_rows():
            # Qt can post another layout request while wrapped content reflows;
            # compare the settled geometry rather than that intermediate pass.
            QApplication.processEvents()
            QApplication.processEvents()
            geometry, previous_bottom, rights, previous_key = {}, None, [], None
            ordered_rows = visible_rows()
            visible_keys = [key for key, _label, _field in ordered_rows]
            assert visible_keys == [key for key in expected_order if key in visible_keys]
            for key, label, field in ordered_rows:
                lp, fp = label.mapTo(body, QPoint()), field.mapTo(body, QPoint())
                top = min(lp.y(), fp.y())
                bottom = max(lp.y() + label.height(), fp.y() + field.height())
                if previous_key is not None and group_for[key] == group_for[previous_key]:
                    assert 11 <= top - previous_bottom <= 13, (
                        key, top - previous_bottom, previous_key, geometry.get(previous_key),
                        (lp.x(), lp.y(), label.height(), fp.x(), fp.y(), field.height()))
                previous_bottom = bottom
                previous_key = key
                rights.append(fp.x() + field.width())
                geometry[key] = (lp.x(), lp.y(), label.width(), label.height(),
                                 fp.x(), fp.y(), field.width(), field.height())
                number = dialog.findChild(gui._PatchNumberEditor, key + "_editor")
                control = number or dialog.findChild(QComboBox, key)
                assert control is not None
                cp = control.mapTo(body, QPoint())
                assert cp.x() == fp.x()
                assert cp.x() + control.width() == fp.x() + field.width()
                hint = dialog.findChild(QLabel, key + "_help")
                if hint is not None and hint.isVisible():
                    hp = hint.mapTo(body, QPoint())
                    assert hp.x() == fp.x()
                    assert 0 <= hp.y() - cp.y() - control.height() <= 8, key
                    assert hint.height() >= hint.heightForWidth(hint.width()), key
            assert len(set(rights)) == 1
            group_geometry, previous_group_bottom = {}, None
            for group, title, keys in groups:
                section = dialog.findChild(gui.QWidget, "patch_section_" + group)
                assert section is not None and section.isVisible()
                assert isinstance(section, gui.QFrame)
                if points == 9:
                    section_render = section.grab().toImage()
                    assert section_render.pixelColor(0, section_render.height() // 2).name() == "#444444"
                heading = dialog.findChild(QLabel, "patch_group_" + group)
                assert heading is not None and heading.isVisible()
                assert heading.text() == title
                assert heading.font().pointSize() == body.font().pointSize()
                assert heading.font().weight() >= QFont.DemiBold
                assert heading.palette().color(QPalette.WindowText).name() == "#d4d4d4"
                assert heading.focusPolicy() == Qt.NoFocus
                assert heading.height() <= heading.fontMetrics().height() + 4
                hp = heading.mapTo(body, QPoint())
                sp = section.mapTo(body, QPoint())
                members = [(key, label, field) for key, label, field in ordered_rows if key in keys]
                _first_key, first_label, first_field = members[0]
                first_top = min(first_label.mapTo(body, QPoint()).y(), first_field.mapTo(body, QPoint()).y())
                assert hp.x() == first_label.mapTo(body, QPoint()).x()
                assert hp.x() + heading.width() == rights[0]
                assert 11 <= hp.x() - sp.x() <= 13, group
                assert 11 <= hp.y() - sp.y() <= 13, group
                assert 11 <= sp.x() + section.width() - hp.x() - heading.width() <= 13, group
                assert 7 <= first_top - hp.y() - heading.height() <= 9, group
                if previous_group_bottom is not None:
                    assert 11 <= sp.y() - previous_group_bottom <= 13, group
                _last_key, last_label, last_field = members[-1]
                last_bottom = max(last_label.mapTo(body, QPoint()).y() + last_label.height(),
                                  last_field.mapTo(body, QPoint()).y() + last_field.height())
                previous_group_bottom = sp.y() + section.height()
                assert 11 <= previous_group_bottom - last_bottom <= 13, group
                group_geometry[group] = (sp.x(), sp.y(), section.width(), section.height(),
                                         hp.x(), hp.y(), heading.width(), heading.height())
            assert scroll.horizontalScrollBar().maximum() == 0
            return geometry, group_geometry

        def check_restored(expected):
            actual = check_rows()
            assert actual == expected

        def check_tab_order():
            # The reading order is checked against the approved sequence above;
            # Tab must follow that sequence in each expanded mode as well.
            inputs = []
            for key, _label, _field in visible_rows():
                number = dialog.findChild(gui._PatchNumberEditor, key + "_editor")
                candidates = ([number.spin, *(button for _option, button in number.modes)]
                              if number is not None else [dialog.findChild(QComboBox, key)])
                inputs.extend(control for control in candidates if control.isEnabled() and control.isVisible())
            inputs += [dialog.findChild(QPushButton, "patch_cancel"), dialog.findChild(QPushButton, "patch_review")]
            inputs[0].setFocus()
            QApplication.processEvents()
            for expected in inputs[1:]:
                QTest.keyClick(QApplication.focusWidget(), Qt.Key_Tab)
                QApplication.processEvents()
                focus = QApplication.focusWidget()
                assert focus is expected or expected.isAncestorOf(focus), (expected.objectName(), focus.objectName())

        initial_size = dialog.size()
        original_geometry = check_rows()
        ect_key = prefix + "_MAX_ECT"
        ect = dialog.findChild(gui._PatchNumberEditor, ect_key + "_editor")
        assert ect.isVisible() and ect.input_value() == "@off"
        assert ect.mode_value.text() == "Coolant protection off"
        assert ect.spin.minimum() == 0 and ect.spin.maximum() == 135
        assert ect.spin.singleStep() == 0.75 and ect.spin.decimals() == 2
        _set_number(dialog, ect_key, "105")
        ect.spin.interpretText()
        if strategy is not None:
            strategy.setCurrentIndex(strategy.findData("fuel"))
            assert not ect.isVisible()
            strategy.setCurrentIndex(strategy.findData("ignition"))
            assert ect.isVisible() and float(ect.input_value()) == 105
        ect_help = dialog.findChild(QLabel, ect_key + "_help")
        assert "stock limiter" in ect_help.text() and "two valid samples" in ect_help.text()
        for tag, phrase in (("en", "stock limiter"), ("es-MX", "limitador original"), ("fr-FR", "limiteur d’origine")):
            gui.ui_language.apply_language(tag)
            QApplication.processEvents()
            QApplication.processEvents()
            scroll.ensureWidgetVisible(ect_help)
            assert float(ect.input_value()) == 105
            assert phrase in ect_help.text() and ect_help.height() >= ect_help.heightForWidth(ect_help.width())
            assert scroll.horizontalScrollBar().maximum() == 0
            dialog.grab().save(str(tmp_path / f"{patch_id}-coolant-{tag}-{points}.png"))
        gui.ui_language.apply_language("en")
        _set_number(dialog, ect_key, "@off")
        QApplication.processEvents()
        check_restored(original_geometry)
        if points == 9:
            rpm = dialog.findChild(QSpinBox, "CUTRPM" if prefix == "CUT" else "LC_MAXRPM")
            cancel = dialog.findChild(QPushButton, "patch_cancel")
            original_value, original_rect = rpm.value(), rpm.geometry()

            def contrast(left, right):
                def luminance(color):
                    channels = [channel / 12.92 if channel <= 0.04045 else ((channel + 0.055) / 1.055) ** 2.4
                                for channel in (color.redF(), color.greenF(), color.blueF())]
                    return sum(channel * weight for channel, weight in zip(channels, (0.2126, 0.7152, 0.0722)))
                a, b = luminance(left), luminance(right)
                return (max(a, b) + 0.05) / (min(a, b) + 0.05)

            def outline(state):
                QApplication.processEvents()
                capture = rpm.grab()
                capture.save(str(tmp_path / f"{patch_id}-number-{state}.png"))
                rendered = capture.toImage()
                return rendered.pixelColor(0, rendered.height() // 2)

            cancel.setFocus()
            normal_border = outline("normal")
            assert normal_border.name() == "#777777"
            for background in (QColor("#2b2b2b"), QColor("#1e1e1e")):
                assert contrast(normal_border, background) >= 3
            rpm.setFocus()
            focused_border = outline("focused")
            assert focused_border.name() == rpm.palette().color(QPalette.Highlight).lighter(150).name()
            for background in (QColor("#2b2b2b"), QColor("#1e1e1e")):
                assert contrast(focused_border, background) >= 3
            rpm.setEnabled(False)
            disabled_border = outline("disabled")
            assert disabled_border.name() == "#555555"
            assert contrast(disabled_border, QColor("#2b2b2b")) < contrast(normal_border, QColor("#2b2b2b"))
            rpm.setEnabled(True)
            cancel.setFocus()
            QApplication.processEvents()
            assert rpm.value() == original_value and rpm.geometry() == original_rect
        peak = dialog.findChild(QComboBox, prefix + "_PROGRESSIVE_MAX")
        hint = dialog.findChild(QLabel, prefix + "_PROGRESSIVE_MAX_help")
        assert peak.isEnabled() and hint.isVisible()
        assert "Inactive" in hint.text() and "0 RPM" in hint.text()
        range_hint = dialog.findChild(QLabel, prefix + "_PROGRESSIVE_RANGE_help")
        assert range_hint.text() == "Step: 32 RPM"
        if prefix == "CUT" and points == 9:
            assert scroll.verticalScrollBar().maximum() == 0
            fuel = dialog.findChild(gui.QWidget, "CUT_FUEL_PCT_field")
            assert scroll.viewport().rect().contains(fuel.mapTo(scroll.viewport(), fuel.rect().bottomRight()))
        _set_number(dialog, prefix + "_PROGRESSIVE_RANGE", "192")
        QApplication.processEvents()
        assert not hint.isVisible() or "Inactive" not in hint.text()
        _set_number(dialog, prefix + "_PROGRESSIVE_RANGE", "0")
        QApplication.processEvents()
        check_restored(original_geometry)

        cap_key = "CUT_IGN_ANGLE" if prefix == "CUT" else "LC_CUT_IGN_ANGLE"
        for value, shown, hidden in (("relative", prefix + "_REL", cap_key),
                                     ("absolute", cap_key, prefix + "_REL")):
            mode.setCurrentIndex(mode.findData(value))
            QApplication.processEvents()
            geometry, _headings = check_rows()
            assert shown in geometry and hidden not in geometry
            for key in (prefix + "_TRANSITION", prefix + "_RETARD_RANGE", shown):
                assert geometry[key][5] > geometry[prefix + "_MODE"][5]
            check_tab_order()
            scroll.ensureWidgetVisible(dialog.findChild(gui.QWidget, shown + "_field"))
            QApplication.processEvents()
            dialog.grab().save(str(tmp_path / f"{patch_id}-{value}-{points}.png"))
        mode.setCurrentIndex(mode.findData("off"))
        QApplication.processEvents()
        check_restored(original_geometry)
        if strategy is not None:
            strategy.setCurrentIndex(strategy.findData("fuel"))
            QApplication.processEvents()
            fuel_rows, _headings = check_rows()
            assert "LC_MAX_ECT" not in fuel_rows
            assert prefix + "_PROGRESSIVE_RANGE" not in fuel_rows
            assert prefix + "_PROGRESSIVE_MAX" not in fuel_rows
            check_tab_order()
            scroll.verticalScrollBar().setValue(0)
            dialog.grab().save(str(tmp_path / f"{patch_id}-fuel-strategy-{points}.png"))
            scroll.ensureWidgetVisible(dialog.findChild(gui.QWidget, "LC_FUEL_MODE_field"))
            QApplication.processEvents()
            dialog.grab().save(str(tmp_path / f"{patch_id}-fuel-settings-{points}.png"))
            strategy.setCurrentIndex(strategy.findData("ignition"))
            QApplication.processEvents()
            check_restored(original_geometry)
            scroll.verticalScrollBar().setValue(0)
            dialog.grab().save(str(tmp_path / f"{patch_id}-ignition-strategy-{points}.png"))
            heading = dialog.findChild(QLabel, "patch_group_ignition_cut")
            scroll.ensureWidgetVisible(heading)
            scroll.verticalScrollBar().setValue(max(0, heading.mapTo(body, QPoint()).y() - 12))
            QApplication.processEvents()
            dialog.grab().save(str(tmp_path / f"{patch_id}-ignition-settings-{points}.png"))

        cancel = dialog.findChild(QPushButton, "patch_cancel")
        review = dialog.findChild(QPushButton, "patch_review")
        assert cancel.size() == review.size()
        assert review.height() == mode.height()
        assert dialog.rect().contains(cancel.geometry()) and dialog.rect().contains(review.geometry())

        check_tab_order()

        dialog.resize(352, 380)
        QApplication.processEvents()
        QApplication.processEvents()
        dialog.grab().save(str(tmp_path / f"{patch_id}-compact-top-{points}.png"))
        check_rows()
        assert scroll.verticalScrollBar().maximum() > 0
        assert dialog.rect().contains(cancel.geometry()) and dialog.rect().contains(review.geometry())
        rpm = dialog.findChild(QSpinBox, "CUTRPM" if prefix == "CUT" else "LC_MAXRPM")
        for control, value in ((rpm, rpm.value()), (mode, mode.currentData())):
            scroll.verticalScrollBar().setValue(0)
            point = control.rect().center()
            event = QWheelEvent(QPointF(point), QPointF(control.mapToGlobal(point)), QPoint(), QPoint(0, -120),
                                Qt.NoButton, Qt.NoModifier, Qt.NoScrollPhase, False)
            QApplication.sendEvent(control, event)
            QApplication.processEvents()
            assert scroll.verticalScrollBar().value() > 0
            assert (control.value() if control is rpm else control.currentData()) == value
        scroll.verticalScrollBar().setValue(scroll.verticalScrollBar().maximum())
        QApplication.processEvents()
        last = visible_rows()[-1][2]
        assert scroll.viewport().rect().contains(last.mapTo(scroll.viewport(), last.rect().bottomRight()))
        dialog.grab().save(str(tmp_path / f"{patch_id}-compact-{points}.png"))

        dialog.resize(initial_size)
        QApplication.processEvents()
        check_restored(original_geometry)
        dialog.grab().save(str(tmp_path / f"{patch_id}-restored-{points}.png"))
        if points == 9:
            dialog.resize(initial_size)
            QApplication.processEvents()
            check_rows()
            scroll.verticalScrollBar().setValue(0)
            dialog.grab().save(str(tmp_path / f"{patch_id}-overview-{points}.png"))
        dialog.reject()
        return dialog.result()

    try:
        gui.ui_language.apply_language("en")
        font = QFont(before_font)
        font.setPointSize(points)
        QApplication.setFont(font)
        monkeypatch.setattr(QDialog, "exec_", inspect)
        window._on_patch_configure(patch_id)
    finally:
        QApplication.setFont(before_font)
        gui.ui_language.apply_language(language)
    assert not archived and not errors and not window._patch_parameter_changes


@pytest.mark.parametrize("patch_id,key", (("ignition_cut_v33", "CUTRPM"), ("launch_control_v30", "LC_MAXRPM")))
@pytest.mark.parametrize("finish", ("correct", "cancel"))
def test_current_limiter_validation_keeps_open_draft_until_corrected_or_cancelled(
        patch_window, qtbot, monkeypatch, patch_id, key, finish):
    window, archived, errors = patch_window
    source = patch_service.build_image(ref("MS41.3"), ["ignition_cut_v33", "launch_control_v30"])[0]
    window._set_patch_base(source, "current-limiters.bin")
    original_exec = QDialog.exec_
    _edit_dialog(monkeypatch, {key: "4000"})
    window._on_patch_configure(patch_id)
    pending = deepcopy(window._patch_parameter_changes)
    monkeypatch.setattr(QDialog, "exec_", lambda dialog: original_exec(dialog))
    callback_errors = []
    prefix = "CUT" if key == "CUTRPM" else "LC"

    def interact():
        dialog = QApplication.activeModalWidget()
        try:
            assert isinstance(dialog, gui._PatchSettingsDialog)
            dialog.resize(420, 380)
            QApplication.processEvents()
            dialog.findChild(QComboBox, "CUTSW" if prefix == "CUT" else "LC_SW").setCurrentIndex(1)
            if prefix == "LC":
                strategy = dialog.findChild(QComboBox, "LC_CUTTYPE")
                strategy.setCurrentIndex(strategy.findData("ignition"))
                _set_number(dialog, "LC_ARMSPEED", "1")
                _set_number(dialog, "LC_MAXSPEED", "10")
            _set_number(dialog, key, "32")
            _set_number(dialog, prefix + "_PROGRESSIVE_RANGE", "192")
            _set_number(dialog, prefix + "_FUEL_PCT", "-10")
            scroll = dialog.findChild(gui.QScrollArea)
            scroll.verticalScrollBar().setValue(scroll.verticalScrollBar().maximum())
            review = dialog.findChild(QPushButton, "patch_review")
            review.click()
            QApplication.processEvents()
            assert dialog.isVisible() and QApplication.activeModalWidget() is dialog
            assert "Progressive cut range" in _validation_error(dialog)
            assert dialog.findChild(gui._PatchNumberEditor, key + "_editor").input_value() == "32"
            assert dialog.findChild(gui._PatchNumberEditor, prefix + "_FUEL_PCT_editor").input_value() == "-10"
            assert window._patch_parameter_changes == pending
            focus = QApplication.focusWidget()
            field = dialog.findChild(gui._PatchNumberEditor, prefix + "_PROGRESSIVE_RANGE_editor")
            assert focus is field.spin or field.isAncestorOf(focus)
            assert scroll.viewport().rect().contains(field.spin.mapTo(scroll.viewport(), field.spin.rect().center()))
            inline_error = dialog.findChild(QLabel, prefix + "_PROGRESSIVE_RANGE_error")
            assert scroll.viewport().rect().contains(inline_error.mapTo(scroll.viewport(), inline_error.rect().bottomRight()))
            if finish == "cancel":
                dialog.findChild(QPushButton, "patch_cancel").click()
            else:
                _set_number(dialog, key, "4800")
                review.click()
                assert not dialog.isVisible() and dialog.result() == QDialog.Accepted
        except BaseException as error:
            callback_errors.append(error)
            if dialog is not None:
                dialog.reject()

    QTimer.singleShot(0, interact)
    window._on_patch_configure(patch_id)
    if callback_errors:
        raise callback_errors[0]
    if finish == "cancel":
        assert window._patch_parameter_changes == pending
    else:
        assert window._patch_parameter_changes[patch_id]["changes"][key] == "4800"
        assert window._patch_parameter_changes[patch_id]["changes"][prefix + "_FUEL_PCT"] == "-10"
        assert window._patch_parameter_changes[patch_id]["changes"][prefix + "_PROGRESSIVE_RANGE"] == "192"
    assert window._patch_base == source and not archived and not errors


def test_current_launch_french_enlarged_labels_and_footer_fit_narrow_dialog(
        patch_window, monkeypatch, tmp_path):
    window, archived, errors = patch_window
    source = patch_service.build_image(ref("MS41.3"), ["ignition_cut_v33", "launch_control_v30"])[0]
    window._set_patch_base(source, "current-limiters.bin")
    before_font, before_language = QApplication.font(), gui.ui_language.language()

    def inspect(dialog):
        dialog.resize(352, 380)
        dialog.show()
        QApplication.processEvents()
        QApplication.processEvents()
        scroll = dialog.findChild(gui.QScrollArea)
        dialog.grab().save(str(tmp_path / "current-launch-french14-narrow-top.png"))
        assert dialog.width() == 352
        assert scroll.horizontalScrollBar().maximum() == 0
        translated_headings = []
        for group, title, _keys in _CURRENT_LIMITER_GROUPS["LC"]:
            heading = dialog.findChild(QLabel, "patch_group_" + group)
            assert heading is not None and heading.isVisible()
            assert heading.text() == gui.ui_language.tr(title)
            translated_headings.append(heading.text() != title)
        assert any(translated_headings)
        for label in dialog.findChildren(QLabel):
            if not label.isVisible() or not label.text():
                continue
            if label.objectName().endswith("_label"):
                assert label.wordWrap() or label.width() >= label.fontMetrics().horizontalAdvance(label.text())
            if label.wordWrap():
                assert label.height() >= label.heightForWidth(label.width()), label.objectName()
        cancel = dialog.findChild(QPushButton, "patch_cancel")
        review = dialog.findChild(QPushButton, "patch_review")
        assert cancel.size() == review.size()
        assert dialog.rect().contains(cancel.geometry()) and dialog.rect().contains(review.geometry())
        margins = dialog.layout().contentsMargins()
        assert cancel.width() == dialog.width() - margins.left() - margins.right()
        assert cancel.x() == review.x() == margins.left()
        for button in (cancel, review):
            assert button.width() >= button.sizeHint().width()
        scroll.verticalScrollBar().setValue(scroll.verticalScrollBar().maximum())
        QApplication.processEvents()
        fields = [field for field in dialog.findChildren(gui.QWidget)
                  if field.objectName().endswith("_field") and field.isVisible()]
        last = max(fields, key=lambda field: field.mapTo(scroll.widget(), QPoint()).y())
        assert scroll.viewport().rect().contains(last.mapTo(scroll.viewport(), last.rect().bottomRight()))
        dialog.grab().save(str(tmp_path / "current-launch-french14-narrow-bottom.png"))
        review.setFocus()
        QTest.keyClick(review, Qt.Key_Backtab)
        assert QApplication.focusWidget() is cancel
        dialog.reject()
        return dialog.result()

    try:
        font = QFont(before_font)
        font.setPointSize(14)
        QApplication.setFont(font)
        gui.ui_language.apply_language("fr-FR")
        monkeypatch.setattr(QDialog, "exec_", inspect)
        window._on_patch_configure("launch_control_v30")
    finally:
        gui.ui_language.apply_language(before_language)
        QApplication.setFont(before_font)
    assert not archived and not errors and not window._patch_parameter_changes
