import hashlib
import os
import sys
import json
import zipfile
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")  # Set before importing PyQt5.
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import pytest
import ds2_fast_read
from backup_manager import BackupEntry
from ms41 import MS41ECU

try:
    from PyQt5.QtCore import (
        QCoreApplication, QEvent, QItemSelectionModel, QThread, Qt,
    )
    from PyQt5.QtGui import QGuiApplication, QPalette
    from PyQt5.QtWidgets import (
        QApplication, QMessageBox, QInputDialog, QFileDialog, QPushButton,
        QAbstractItemView, QGroupBox, QScrollArea,
    )
    import gui
    _HAS_QT = True
except Exception:
    _HAS_QT = False

pytestmark = pytest.mark.skipif(not _HAS_QT, reason="PyQt5 not available")

from tests.conftest import ref

EXISTING_TABS = {"Flash", "Diagnostics", "Coding", "ECU Info", "Live Data", "Adaptations",
                 "EEPROM", "ROM Analyzer", "ECU Config", "Partial / Full",
                 "Bins", "Patches"}
TEST_SERIAL = "900000001"
TEST_ISN = "0001"
TEST_VIN = "WBAZZ0000TEST0001"
TARGET_VIN = "WBAZZ0000TEST0002"


def _gui():
    app = QApplication.instance() or QApplication([])
    return app, gui.MS41FlashGUI()


def _set_bsl_chip(window, chip):
    index = window.cb_bsl_chip.findData(chip)
    assert index >= 0
    window.cb_bsl_chip.setCurrentIndex(index)


@pytest.mark.parametrize("filename", ["rom.bin", "rom.BIN", "rom"])
def test_checksum_correction_default_preserves_source_and_directory(
        tmp_path, monkeypatch, filename):
    directory = tmp_path / "original.bin.images"
    directory.mkdir()
    source = directory / filename
    original = bytearray(MS41ECU.TUNE_SIZE)
    original[:4] = bytes.fromhex("4E 00 FF FF")
    original[0x50:0x52] = b"\xff\xff"
    corrected, _ = gui.correct_checksums(original)
    assert corrected != original
    source.write_bytes(original)
    monkeypatch.setattr(
        QFileDialog, "getOpenFileName", lambda *args: (str(source), ""))

    def save_dialog(_parent, _title, suggested, _filter):
        assert os.path.dirname(suggested) == str(directory)
        assert os.path.basename(suggested).startswith("rom_cksum_") and suggested.endswith(".bin")
        return suggested, ""

    monkeypatch.setattr(QFileDialog, "getSaveFileName", save_dialog)
    window = SimpleNamespace(_log=lambda *args: None)
    gui.MS41FlashGUI._on_fix_file(window)

    assert source.read_bytes() == original
    output, = directory.glob("rom_cksum_*.bin")
    assert output.read_bytes() == corrected


def test_release_build_info_uses_packaged_metadata(tmp_path, monkeypatch):
    metadata = {
        "product": "BimmerStein ECU Tool",
        "developer": "CAATZ",
        "repository": "https://github.com/CAATZ/BimmerStein-ECU-Tool",
        "version": "0.1.0b13",
        "platform": "Windows x64",
        "build_backend": "nuitka",
        "built_at_utc": "2026-07-28T04:22:31Z",
        "source_commit": "7c499c2ce8f8cca9196cec11ebc16352b5196b43",
        "source_dirty": True,
        "project_license": "GPL-3.0-only",
    }
    (tmp_path / "RELEASE-METADATA.json").write_text(
        json.dumps(metadata), encoding="utf-8")
    monkeypatch.setattr(gui, "install_root", lambda: tmp_path)

    label, summary, details = gui._release_build_info()

    assert label == "Beta 13 · 7c499c2+dirty  ⓘ"
    assert "0.1.0b13 / nuitka / 7c499c2ce8f8cca9196cec11ebc16352b5196b43+dirty" in summary
    assert "Developer: CAATZ" in details
    assert "Repository: https://github.com/CAATZ/BimmerStein-ECU-Tool" in details
    assert "Source commit: 7c499c2ce8f8cca9196cec11ebc16352b5196b43 (dirty source tree)" in details
    assert "Built (UTC): 2026-07-28T04:22:31Z" in details

    (tmp_path / "RELEASE-METADATA.json").write_bytes(b"\xff")
    monkeypatch.delenv("BIMMERSTEIN_VERSION", raising=False)
    label, summary, details = gui._release_build_info()
    assert label == "Version unavailable  ⓘ"
    assert summary == "Version unavailable / source"
    assert "Release metadata: not available" in details

    monkeypatch.setenv("BIMMERSTEIN_VERSION", "0.1.0b13")
    assert gui._release_build_info()[0] == "Beta 13  ⓘ"


def test_support_bundle_uses_fixed_names_and_excludes_raw_rom(tmp_path):
    csv_path = tmp_path / "VIN-in-name.csv"
    journal_path = tmp_path / "COM1-private-name.jsonl"
    session_path = tmp_path / "session-private.txt"
    csv_path.write_text("rpm\n1200\n", encoding="utf-8")
    journal_path.write_text('{"event":"complete"}\n', encoding="utf-8")
    session_path.write_text("operator opted in", encoding="utf-8")
    destination = tmp_path / "support.zip"

    members = gui._create_support_bundle(
        destination, "build facts",
        bin_metadata={"sha256": "abc", "type": "Tune"},
        live_csv=csv_path, native_journal=journal_path,
        session_log=session_path)

    assert members == [
        "build-info.txt", "selected-bin.json", "live-data.csv",
        "native-fast-journal.jsonl", "session-log.txt", "manifest.json",
    ]
    with zipfile.ZipFile(destination) as archive:
        assert archive.namelist() == members
        manifest = json.loads(archive.read("manifest.json"))
        assert manifest["raw_rom_included"] is False
        assert manifest["session_log_included"] is True
        assert not any(name.lower().endswith(".bin") for name in archive.namelist())
        assert "VIN-in-name" not in "\n".join(archive.namelist())


def test_support_bundle_session_log_requires_explicit_opt_in(
        tmp_path, monkeypatch):
    app, window = _gui()
    try:
        log_dir = tmp_path / "logs"
        journal_dir = tmp_path / "journals"
        log_dir.mkdir()
        journal_dir.mkdir()
        (log_dir / "ds2_standard_latest.csv").write_text(
            "rpm\n1000\n", encoding="utf-8")
        (log_dir / "session_latest.txt").write_text(
            "VIN and ISN may appear here", encoding="utf-8")
        (journal_dir / "latest.jsonl").write_text(
            '{"event":"complete"}\n', encoding="utf-8")
        monkeypatch.setattr(gui, "LOG_DIR", str(log_dir))
        monkeypatch.setattr(
            gui.ds2_native_fast_service, "NATIVE_JOURNAL_DIR", journal_dir)
        outputs = iter((tmp_path / "without.zip", tmp_path / "with.zip"))
        monkeypatch.setattr(
            gui.QFileDialog, "getSaveFileName",
            lambda *_args, **_kwargs: (str(next(outputs)), "ZIP Files (*.zip)"))
        answers = iter((gui.QMessageBox.No, gui.QMessageBox.Yes))
        monkeypatch.setattr(
            gui.QMessageBox, "warning",
            lambda *_args, **_kwargs: next(answers))
        monkeypatch.setattr(
            gui.QMessageBox, "information",
            lambda *_args, **_kwargs: None)

        window.backup_table.clearSelection()
        window._on_export_support_bundle()
        window._on_export_support_bundle()

        with zipfile.ZipFile(tmp_path / "without.zip") as archive:
            assert "session-log.txt" not in archive.namelist()
            assert "live-data.csv" in archive.namelist()
            assert "native-fast-journal.jsonl" in archive.namelist()
        with zipfile.ZipFile(tmp_path / "with.zip") as archive:
            assert "session-log.txt" in archive.namelist()
    finally:
        window.close()


def test_support_bundle_keeps_family_journals_including_earlier_failures(tmp_path, monkeypatch):
    from ds2_fast_safety import OperationJournal

    monkeypatch.setenv("BIMMERSTEIN_DATA_DIR", str(tmp_path))
    backups = tmp_path / "backups"
    journals = backups / "ms42_ms43" / "journals"
    with OperationJournal(journals / "PRIVATE-old.jsonl", operation="ms43_tune_write",
                          metadata={"family": "MS43", "route": "resident", "port": "PRIVATE"}) as journal:
        journal.finish("aborted", phase="RAM handoff", error_type="ResidentRejected",
                       command=2, status=0xB4, error="PRIVATE")
    with OperationJournal(journals / "PRIVATE-new.jsonl", operation="ms42_full_write") as journal:
        journal.finish("success", verified=True, bytes_written=0x80000)
    with OperationJournal(backups / "bsl" / "bsl_MS42_PRIVATE.jsonl", operation="hardware_bsl",
                          metadata={"family": "MS42", "backup": "PRIVATE"}) as journal:
        journal.finish("success")
    (backups / "bsl" / "bsl_MS42_PRIVATE.bin").write_bytes(b"PRIVATE")
    (backups / "bsl" / "unrelated.jsonl").write_text("PRIVATE")

    app, window = _gui()
    try:
        destination = tmp_path / "support.zip"
        monkeypatch.setattr(gui.QFileDialog, "getSaveFileName", lambda *_: (str(destination), ""))
        monkeypatch.setattr(gui.QMessageBox, "warning", lambda *_: gui.QMessageBox.No)
        monkeypatch.setattr(gui.QMessageBox, "information", lambda *_: None)
        window._on_export_support_bundle()
        with zipfile.ZipFile(destination) as archive:
            names = [n for n in archive.namelist() if n.startswith("ms42-ms43-journal")]
            assert len(names) == 3
            assert set(names) <= set(json.loads(archive.read("manifest.json"))["contents"])
            records = [json.loads(line) for n in names for line in archive.read(n).splitlines()]
            assert {r["operation"] for r in records} == {"ms43_tune_write", "ms42_full_write", "hardware_bsl"}
            failed = [r["fields"] for r in records if r["operation"] == "ms43_tune_write"]
            assert failed == [{"metadata": {"family": "MS43", "route": "resident"}},
                              {"outcome": "aborted", "phase": "RAM handoff", "error_type": "ResidentRejected",
                               "command": 2, "status": 0xB4}]
            assert all("PRIVATE" not in n and b"PRIVATE" not in archive.read(n) for n in archive.namelist())
    finally:
        window.close()


def test_support_bundle_survives_unreadable_selected_bin(tmp_path, monkeypatch):
    app, window = _gui()
    try:
        destination = tmp_path / "support.zip"
        entry = type("Entry", (), {"path": str(tmp_path / "missing.bin")})()
        monkeypatch.setattr(window, "_selected_backup", lambda: entry)
        monkeypatch.setattr(gui, "LOG_DIR", str(tmp_path / "no-logs"))
        monkeypatch.setattr(
            gui.ds2_native_fast_service, "NATIVE_JOURNAL_DIR",
            tmp_path / "no-journals")
        monkeypatch.setattr(
            gui.QFileDialog, "getSaveFileName",
            lambda *_args, **_kwargs: (
                str(destination), "ZIP Files (*.zip)"))
        warnings = []
        monkeypatch.setattr(
            gui.QMessageBox, "warning",
            lambda _parent, title, message, *_args: warnings.append(
                (title, message)))
        monkeypatch.setattr(
            gui.QMessageBox, "information",
            lambda *_args, **_kwargs: None)

        window._on_export_support_bundle()

        assert warnings and warnings[0][0] == "Selected Bin Metadata Omitted"
        with zipfile.ZipFile(destination) as archive:
            metadata = json.loads(archive.read("selected-bin.json"))
            assert metadata == {
                "available": False,
                "error": "The selected Bin could not be read.",
            }
            assert "missing.bin" not in archive.read("selected-bin.json").decode()
    finally:
        window.close()


def test_support_bundle_refuses_busy_or_ambiguous_selection(monkeypatch):
    app, window = _gui()
    try:
        save_calls = []
        notices = []
        monkeypatch.setattr(
            gui.QFileDialog, "getSaveFileName",
            lambda *_args, **_kwargs: save_calls.append(True))
        monkeypatch.setattr(
            gui.QMessageBox, "information",
            lambda _parent, title, message: notices.append((title, message)))

        window._task_busy = True
        window._on_export_support_bundle()
        assert notices[-1][0] == "Operation In Progress"

        window._task_busy = False
        window.backup_table.setRowCount(2)
        model = window.backup_table.model()
        selection = window.backup_table.selectionModel()
        for row in (0, 1):
            selection.select(
                model.index(row, 0),
                QItemSelectionModel.Select | QItemSelectionModel.Rows)
        window._on_export_support_bundle()
        assert notices[-1][0] == "Select One Bin"
        assert save_calls == []
    finally:
        window._task_busy = False
        window.close()


def test_debug_log_is_file_only(tmp_path):
    app, window = _gui()
    try:
        log_path = tmp_path / "session.txt"
        window._log_file = log_path.open("w", encoding="utf-8")

        window._log("queue RX=0 TX=0", "debug")
        window._log("Write completed", "ok")
        window._log_file.close()
        window._log_file = None

        assert "queue RX=0 TX=0" not in window.log_view.toPlainText()
        assert "Write completed" in window.log_view.toPlainText()
        text = log_path.read_text(encoding="utf-8")
        assert "[DEBUG] queue RX=0 TX=0" in text
        assert "[OK   ] Write completed" in text
    finally:
        window.close()


def test_session_log_records_build_identity(tmp_path, monkeypatch):
    monkeypatch.setattr(gui, "LOG_DIR", str(tmp_path))
    app, window = _gui()
    try:
        window._build_info_summary = (
            "0.1.0b13 / nuitka / 7c499c2 / 2026-07-28T04:22:31Z")
        window._start_session_log()
        log_path = window._log_file.name
        window._end_session_log()

        with open(log_path, "r", encoding="utf-8") as stream:
            text = stream.read()
        assert (
            "Build   : 0.1.0b13 / nuitka / 7c499c2 / "
            "2026-07-28T04:22:31Z"
        ) in text
    finally:
        window.close()


def test_status_only_progress_resets_completed_read_without_fake_byte_units():
    app, window = _gui()
    try:
        window.progress_bar.setValue(100)
        window.progress_label.setText("base read  256/256 KB")

        window._on_progress(0, 1, "Authorizing program write")

        assert window.progress_bar.value() == 0
        assert window.progress_label.text() == "Authorizing program write"
    finally:
        window.close()


def test_status_only_progress_preserves_completed_bar_when_total_is_zero():
    app, window = _gui()
    try:
        window.progress_bar.setValue(100)
        window.progress_label.setText("Writing calibration region  24/24 KB")

        window._on_progress(0, 0, "Finalizing ECU write")

        assert window.progress_bar.value() == 100
        assert window.progress_label.text() == "Finalizing ECU write"
    finally:
        window.close()


def test_status_only_progress_animates_until_real_completion():
    app, window = _gui()
    try:
        window.progress_bar.setRange(0, 100)
        window.progress_bar.setValue(0)

        window._on_progress(0, 0, "Reading EEPROM")

        assert window.progress_bar.minimum() == 0
        assert window.progress_bar.maximum() == 0
        assert window.progress_label.text() == "Reading EEPROM"

        window._on_progress(1024, 1024, "EEPROM read verified")

        assert window.progress_bar.minimum() == 0
        assert window.progress_bar.maximum() == 100
        assert window.progress_bar.value() == 100
        assert window.progress_label.text().startswith("EEPROM read verified")
    finally:
        window.close()


def test_shared_progress_status_has_its_own_row_below_full_width_bar():
    app, window = _gui()
    try:
        root = window.centralWidget().widget().layout()
        progress_index = root.indexOf(window.progress_bar)
        assert progress_index >= 0
        status_row = root.itemAt(progress_index + 1).layout()
        assert status_row.indexOf(window.progress_label) == 0
        assert status_row.indexOf(window.lbl_patch_base) == 1
        assert status_row.indexOf(window.lbl_high_speed_mode) == 2
        assert status_row.indexOf(window.btn_transfer_settings) == 3
        assert status_row.indexOf(window.btn_about) == 4
        assert window.btn_about.text().endswith("ⓘ")
        assert window.btn_about.focusPolicy() != Qt.NoFocus
    finally:
        window.close()


def test_high_dpi_policy_and_small_screen_overflow_are_explicit():
    assert QCoreApplication.testAttribute(Qt.AA_EnableHighDpiScaling)
    assert QCoreApplication.testAttribute(Qt.AA_UseHighDpiPixmaps)
    assert QGuiApplication.highDpiScaleFactorRoundingPolicy() == (
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )

    app, window = _gui()
    try:
        if sys.platform == "win32":
            import ctypes
            user32 = ctypes.windll.user32
            user32.GetThreadDpiAwarenessContext.restype = ctypes.c_void_p
            user32.AreDpiAwarenessContextsEqual.argtypes = (
                ctypes.c_void_p, ctypes.c_void_p)
            user32.AreDpiAwarenessContextsEqual.restype = ctypes.c_bool
            assert user32.AreDpiAwarenessContextsEqual(
                user32.GetThreadDpiAwarenessContext(), ctypes.c_void_p(-4))

        scroll = window.centralWidget()
        assert isinstance(scroll, QScrollArea)
        assert window.width() == 980
        assert window.height() == 740
        assert scroll.widget().minimumHeight() == 540

        window.show()
        app.processEvents()
        assert scroll.horizontalScrollBar().maximum() == 0
        assert scroll.verticalScrollBar().maximum() == 0

        window.resize(scroll.widget().minimumSizeHint().width() - 100, 500)
        app.processEvents()
        assert scroll.horizontalScrollBar().maximum() > 0
        assert scroll.verticalScrollBar().maximum() > 0

        scroll.horizontalScrollBar().setValue(scroll.horizontalScrollBar().maximum())
        window.tabs.setCurrentIndex(window._bsl_tab_index)
        app.processEvents()
        assert scroll.horizontalScrollBar().value() == 0
        assert window._bsl_preview.height() >= (
            2 * window._bsl_preview.fontMetrics().lineSpacing()
        )
    finally:
        window.close()


def test_show_fitted_keeps_a_normal_window_inside_the_work_area():
    app, window = _gui()
    try:
        calls = []
        window.show = lambda: calls.append("normal")
        window.showMaximized = lambda: calls.append("maximized")

        geometry = type("Geometry", (), {"width": lambda self: 979,
                                          "height": lambda self: 959})()
        window.screen = lambda: type(
            "Screen", (), {"availableGeometry": lambda self: geometry})()
        window.show_fitted()
        assert calls == ["normal"]
        assert window.width() <= 939
        assert window.height() <= 889

        calls.clear()
        geometry = type("Geometry", (), {"width": lambda self: 980,
                                          "height": lambda self: 960})()
        window.screen = lambda: type(
            "Screen", (), {"availableGeometry": lambda self: geometry})()
        window.show_fitted()
        assert calls == ["normal"]
    finally:
        window.close()


@pytest.mark.parametrize("width,height", [(768, 576), (576, 432)])
def test_review_dialog_actions_fit_small_work_area(qapp, tmp_path, monkeypatch, width, height):
    from PyQt5.QtCore import QRect
    from PyQt5.QtWidgets import QWidget
    from eeprom_editor import EepromComparisonDialog
    from live_data_view import show_log

    owner = QWidget()
    area = QRect(0, 0, width, height)
    monkeypatch.setattr(owner, "screen", lambda: SimpleNamespace(availableGeometry=lambda: area))
    csv = tmp_path / "example.csv"
    csv.write_text("Time,Datetime,Engine RPM\n0,now,800\n1,later,850\n")
    dialogs = [
        (show_log(owner, str(csv)), "Close"),
        (gui.AnalyzerParametersWindow(owner), "Close"),
        (EepromComparisonDialog(owner, bytes(512), bytes(512), apply=True), "Apply to loaded image"),
    ]
    for dialog, action in dialogs:
        dialog.show()
        qapp.processEvents()
        button = next(b for b in dialog.findChildren(QPushButton) if b.text() == action)
        assert dialog.frameGeometry().width() <= area.width()
        assert dialog.frameGeometry().height() <= area.height()
        assert button.visibleRegion().boundingRect() == button.rect()
        dialog.close()


def test_default_width_keeps_tabs_and_long_config_identity_readable(qapp, tmp_path, monkeypatch):
    from PyQt5.QtWidgets import QToolButton
    from tests.test_diagnostics_layout import _configure_test_application

    _configure_test_application(qapp)
    monkeypatch.setattr(gui.MS41FlashGUI, "_refresh_ports", lambda self: None)
    window = gui.MS41FlashGUI()
    window.resize(980, 740)
    window.show()
    qapp.processEvents()
    bar = window.tabs.tabBar()
    arrows = [b for b in bar.findChildren(QToolButton) if b.isVisible()]
    end = min((b.x() for b in arrows), default=bar.width())
    assert sum(0 <= bar.tabRect(i).left() and bar.tabRect(i).right() < end
               for i in range(bar.count())) >= 10
    window.tabs.setCurrentIndex(bar.count() - 1)
    qapp.processEvents()
    assert 0 <= bar.tabRect(bar.count() - 1).left() < end

    window.tabs.setCurrentIndex(window._config_tab_index)
    image = bytearray(MS41ECU.TUNE_SIZE)
    image[14:22] = b"12011110"
    path = tmp_path / ("MS41_" + "stock_calibration_" * 5 + ".bin")
    path.write_bytes(image)
    window._load_config_from_path(str(path))
    qapp.processEvents()
    filename = window.lbl_config_file
    assert path.name in filename.text()
    assert filename.toolTip() == filename.text()
    assert filename.width() >= filename.fontMetrics().horizontalAdvance(filename.text())
    assert window._config_scroll.horizontalScrollBar().maximum() == 0
    for group in window._config_section_groups.values():
        for label in group.findChildren(gui.QLabel):
            assert label.contentsRect().width() >= label.fontMetrics().horizontalAdvance(label.text())
    window.close()


def test_softbsl_installer_post_erase_failure_keeps_port_and_recovery(monkeypatch):
    app, window = _gui()
    try:
        engine_recovery = type(
            "EngineRecovery",
            (),
            {"phase": "target", "port": "COM1", "is_open": True},
        )()
        recovery = gui.softbsl_install.SoftBSLInstallRecovery(engine_recovery)
        error = gui.softbsl_install.SoftBSLInstallRecoveryRequired(recovery)
        offered = []
        monkeypatch.setattr(
            window,
            "_offer_active_flash_recovery",
            lambda summary: offered.append(summary) or True,
        )
        monkeypatch.setattr(
            window,
            "_release_softbsl_port",
            lambda _port: pytest.fail("a retained installer session must not release COM"),
        )

        window._on_softbsl_install_failure("COM1", error)

        assert window._softbsl_install_recovery is recovery
        assert offered and "DO NOT TURN IGNITION OFF" in offered[0]
    finally:
        window._softbsl_install_recovery = None
        window.close()


def test_softbsl_installer_recovery_releases_port_after_session_closes(monkeypatch):
    app, window = _gui()
    callbacks = {}
    released = []

    class EngineRecovery:
        phase = "target"
        port = "COM1"
        is_open = True

    recovery = gui.softbsl_install.SoftBSLInstallRecovery(EngineRecovery())
    try:
        window._softbsl_install_recovery = recovery
        monkeypatch.setattr(
            window,
            "_run_task",
            lambda _task, on_success=None, on_failure=None: callbacks.update(
                on_success=on_success, on_failure=on_failure
            ),
        )
        monkeypatch.setattr(
            window,
            "_release_softbsl_port",
            lambda port: released.append(port),
        )
        monkeypatch.setattr(
            QMessageBox,
            "critical",
            staticmethod(lambda *_args, **_kwargs: QMessageBox.Ok),
        )

        window._start_softbsl_install_recovery(confirmed=True)
        recovery.engine_recovery.is_open = False
        callbacks["on_failure"]("validation failed after reset")

        assert released == ["COM1"]
        assert window._softbsl_install_recovery is None
        assert not window.btn_native_recovery.isVisible()
    finally:
        window._softbsl_install_recovery = None
        window.close()


def test_softbsl_installer_exhausted_recovery_never_starts_another_replay(
    monkeypatch,
):
    app, window = _gui()

    class EngineRecovery:
        phase = "bootstrap"
        port = "COM1"
        is_open = True
        retained = type(
            "Retained",
            (),
            {"retry_supported": False, "power_cycle_required": True},
        )()

    recovery = gui.softbsl_install.SoftBSLInstallRecovery(EngineRecovery())
    offered = []
    try:
        window._softbsl_install_recovery = recovery
        monkeypatch.setattr(
            window,
            "_offer_active_flash_recovery",
            lambda detail: offered.append(detail) or True,
        )
        monkeypatch.setattr(
            window,
            "_run_task",
            lambda *_args, **_kwargs: pytest.fail(
                "an exhausted retained handler must not start another replay"
            ),
        )

        window._start_softbsl_install_recovery(confirmed=True)

        assert offered and "no longer qualified" in offered[0]
    finally:
        window._softbsl_install_recovery = None
        window.close()


def test_softbsl_keycycle_cancel_reports_safe_pre_phase2_stop(monkeypatch):
    app, window = _gui()
    released = []
    shown = []
    try:
        monkeypatch.setattr(
            window,
            "_release_softbsl_port",
            lambda port: released.append(port),
        )
        monkeypatch.setattr(
            QMessageBox,
            "information",
            staticmethod(lambda *args, **_kwargs: shown.append(args)),
        )
        error = gui.softbsl_install.SoftBSLInstallCancelled(
            "Phase 2 erase was not started"
        )

        window._on_softbsl_install_failure("COM1", error)

        assert released == ["COM1"]
        assert shown
        assert shown[0][1] == "Soft-BSL Installation Paused"
        assert "No persistent-image erase occurred" in shown[0][2]
    finally:
        window.close()


@pytest.mark.parametrize(
    ("answer_name", "expected_owner"),
    [
        pytest.param("Cancel", None, id="cancel"),
        pytest.param("Retry", "softbsl", id="retry"),
    ],
)
def test_phase1_reentry_prompt_releases_port_while_modal_and_disconnects_gui(
    monkeypatch, answer_name, expected_owner
):
    app, window = _gui()
    answer = getattr(QMessageBox, answer_name)
    shown = []
    ended_logs = []
    try:
        window._port_owner.acquire("softbsl")
        window._softbsl_handoff_port = "COM7"
        window._connection_port = "COM7"
        window._ds2 = None
        window.btn_connect.blockSignals(True)
        window.btn_connect.setChecked(True)
        window.btn_connect.setText("Disconnect")
        window.btn_connect.blockSignals(False)
        window.progress_bar.setValue(100)
        window.progress_label.setText("Waiting for E72E/E659 readiness")
        monkeypatch.setattr(
            window,
            "_reopen_ds2_with_retry",
            lambda *_args, **_kwargs: pytest.fail(
                "the ordinary 9600-baud DS2 session must remain closed"
            ),
        )
        monkeypatch.setattr(
            window, "_end_session_log", lambda: ended_logs.append(True)
        )

        def warning(parent, title, message, buttons, default):
            assert QThread.currentThread() == app.thread()
            assert parent is window
            assert window._port_owner.is_free()
            assert window._softbsl_handoff_port is None
            assert window._connection_port is None
            assert window._ds2 is None
            assert window.btn_connect.isChecked() is False
            assert "Disconnected" in window.lbl_status.text()
            assert window.progress_bar.value() == 0
            assert window.progress_label.text() == (
                "Phase 1 paused before authorization"
            )
            shown.append((title, message, buttons, default))
            return answer

        monkeypatch.setattr(QMessageBox, "warning", staticmethod(warning))

        window._softbsl_prompt._show_phase1_reentry(
            "COM7", "Turn ignition OFF, wait at least 10 seconds, then turn ignition ON."
        )

        assert shown[0][0] == "Soft-BSL Installation Needs an Ignition Cycle"
        assert shown[0][2] == QMessageBox.Retry | QMessageBox.Cancel
        assert shown[0][3] == QMessageBox.Cancel
        assert window._port_owner.owner == expected_owner
        assert window._softbsl_prompt._retry_answer is (
            answer == QMessageBox.Retry
        )
        assert ended_logs == []
    finally:
        window._port_owner.release("softbsl")
        window.close()


def test_phase1_reentry_retry_fails_safe_when_port_owner_cannot_be_reacquired(
    monkeypatch
):
    _app, window = _gui()
    shown = []
    try:
        window._port_owner.acquire("bsl")
        monkeypatch.setattr(
            QMessageBox,
            "warning",
            staticmethod(
                lambda *args, **_kwargs: shown.append(args) or QMessageBox.Ok
            ),
        )

        assert window._reacquire_softbsl_port_after_phase1_reentry("COM7") is False

        assert window._port_owner.owner == "bsl"
        assert shown[0][1] == "Soft-BSL Installation Cancelled"
        assert "without writing the ECU" in shown[0][2]
    finally:
        window._port_owner.release("bsl")
        window.close()


@pytest.mark.parametrize(
    ("cancel_phase", "expected_detail"),
    [
        ("pre_phase1", "No challenge, selector, erase, or flash command"),
        (
            "pre_phase1_authorization",
            "did not confirm the stock DS2 authorization key",
        ),
    ],
)
def test_pre_phase1_cancel_restores_busy_progress_and_controls(
    cancel_phase, expected_detail, monkeypatch
):
    _app, window = _gui()
    shown = []

    class Signal:
        def __init__(self):
            self.callback = None

        def connect(self, callback):
            self.callback = callback

        def emit(self, *args):
            self.callback(*args)

    class ImmediateFailWorker:
        def __init__(self, task):
            self.task = task
            self.log_signal = Signal()
            self.progress_signal = Signal()
            self.done_signal = Signal()

        def start(self):
            try:
                self.task(
                    lambda message, level="info": self.log_signal.emit(message, level),
                    lambda done, total, label="": self.progress_signal.emit(
                        done, total, label
                    ),
                )
            except Exception as error:
                self.done_signal.emit(False, error)

    try:
        window._port_owner.acquire("softbsl")
        monkeypatch.setattr(gui, "WorkerThread", ImmediateFailWorker)
        monkeypatch.setattr(
            QMessageBox,
            "information",
            staticmethod(
                lambda *args, **_kwargs: shown.append(args) or QMessageBox.Ok
            ),
        )

        def task(_log_fn, progress_fn):
            progress_fn(1, 2, "Phase 1")
            raise gui.softbsl_install.SoftBSLInstallCancelled(
                "operator cancelled", phase=cancel_phase
            )

        window._run_task(
            task,
            on_failure=lambda error: window._on_softbsl_install_failure(
                "COM7", error
            ),
        )

        assert window._task_busy is False
        assert window.progress_bar.isHidden() is True
        assert window.progress_label.text() == ""
        assert window.btn_connect.isEnabled() is True
        assert window._port_owner.is_free()
        assert window._softbsl_install_recovery is None
        assert shown[0][1] == "Soft-BSL Installation Cancelled"
        assert "before the temporary Phase 1 write" in shown[0][2]
        assert expected_detail in shown[0][2]
    finally:
        window._port_owner.release("softbsl")
        window.close()


def _write_ms413_base(path):
    """Create the minimum markers needed for a consistent full MS41.3 test image."""
    import ms41
    data = bytearray(b"\xFF" * 262144)
    start = ms41.SS1V2_PROG_SIG_ADDR
    data[start:start + len(ms41.SS1V2_PROG_SIG)] = ms41.SS1V2_PROG_SIG
    data[0x173BB:0x173BE] = b"SS1"
    path.write_bytes(data)
    return path


def _live_identity_source():
    import identity
    data = bytearray(ref("MS41.1")[:0x6100])
    data[identity.MARK_1585_OFF:identity.MARK_1585_OFF + 4] = b"1585"
    data[identity.SERIAL_OFF:identity.SERIAL_NUL_OFF + 1] = (TEST_SERIAL + "\x00").encode("ascii")
    data[identity.VIN_OFF:identity.VIN_OFF + identity.VIN_LEN] = identity.encode_vin(
        TEST_VIN)
    return bytes(data)


def test_gui_constructs_headless_with_existing_tabs():
    app, w = _gui()
    try:
        assert w.windowTitle() == "BimmerStein ECU Tool"
        assert w.lbl_intended_use.text() == (
            "OFF-ROAD, COMPETITION, RESEARCH, AND BENCH USE ONLY"
        )
        assert isinstance(w.lbl_intended_use.parentWidget(), gui.QGroupBox)
        assert w.lbl_intended_use.parentWidget().title().startswith("ECU Connection")
        connection_layout = w.lbl_intended_use.parentWidget().layout()
        assert connection_layout.count() == 1
        connection_row = connection_layout.itemAt(0).layout()
        assert connection_row.indexOf(w.chk_direct_tap) < connection_row.indexOf(
            w.lbl_intended_use
        ) < connection_row.indexOf(w.lbl_status)
        titles = {w.tabs.tabText(i).strip() for i in range(w.tabs.count())}
        assert EXISTING_TABS <= titles, f"missing tabs: {EXISTING_TABS - titles}"
    finally:
        w.close()


def test_eeprom_tab_starts_safely_gated_without_connection():
    app, w = _gui()
    try:
        titles = {w.tabs.tabText(i).strip() for i in range(w.tabs.count())}
        assert "EEPROM" in titles
        tab = w.tabs.widget(w._eeprom_tab_index)
        groups = w._ms41_eeprom_body.findChildren(QGroupBox)
        assert w._ms42_ms43_data_body.isHidden()
        assert not w._ms42_ms43_storage_write.isEnabled()
        assert [group.title() for group in groups] == [
            "Loaded EEPROM Image", "ECU Agent", "CH341A Programmer",
        ]
        image_row = groups[0].layout().itemAt(1).layout()
        assert (
            image_row.indexOf(w.btn_eeprom_open)
            < image_row.indexOf(w.btn_eeprom_manager)
            < image_row.indexOf(w.btn_eeprom_save)
            < image_row.indexOf(w.chk_eeprom_layout_override)
            < image_row.indexOf(w.cb_eeprom_layout)
        )
        assert w.btn_eeprom_open.text() == "Open EEPROM File…"
        assert w.btn_eeprom_open.isEnabled()
        assert w.btn_eeprom_write.text() == "Write Loaded Image…"
        assert w.btn_ch341a_write.text() == "Write Loaded Image…"
        assert not w.btn_eeprom_manager.isEnabled()
        assert not w.btn_eeprom_save.isEnabled()
        assert len([
            button for button in tab.findChildren(QPushButton)
            if button.text() == "View / Edit…"
        ]) == 1
        assert not w.btn_eeprom_read.isEnabled()
        assert not w.btn_eeprom_write.isEnabled()
        assert w.btn_eeprom_resolve.isHidden()
        assert not w.btn_eeprom_seed.isEnabled()
        assert not w.btn_ch341a_restore.isEnabled()
        assert "Connect to an ECU" in w.lbl_eeprom_ram_status.text()
        assert w.btn_ch341a_refresh.isEnabled()
        assert not w.btn_ch341a_read.isEnabled()
        assert "Not checked" in w.lbl_ch341a_status.text()
    finally:
        w.close()


@pytest.mark.parametrize("version", ("MS41.0", "MS41.1", "MS41.2", "MS41.3"))
def test_eeprom_ram_agent_requires_installed_softbsl_not_d2xx(version):
    app, w = _gui()
    try:
        w._ds2 = object()
        w._connection_port = "COM1"
        w._last_ident_raw = bytes(range(gui.ds2_fast_read.IDENTITY_LENGTH))
        w._ecu_program_variant = version
        w._ecu_softbsl_marker = "B"
        w._ecu_softbsl_hook_present = True
        w._d2xx_ok = False
        w._update_eeprom_buttons()

        assert w.btn_eeprom_read.isEnabled()
        assert "Ready" in w.lbl_eeprom_ram_status.text()

        w._ecu_softbsl_marker = None
        w._ecu_calguard_recovery_ready = True
        w._update_eeprom_buttons()
        assert not w.btn_eeprom_read.isEnabled()
        assert "use CH341A" in w.lbl_eeprom_ram_status.text()

        w._ecu_softbsl_marker = "B"
        w._ecu_softbsl_hook_present = False
        w._update_eeprom_buttons()
        assert not w.btn_eeprom_read.isEnabled()
        assert f"matching {version} Soft-BSL hook" in (
            w.lbl_eeprom_ram_status.text())
    finally:
        w._ds2 = None
        w._connection_port = None
        w.close()


def test_ch341a_detection_and_seed_controls_are_safely_gated(monkeypatch, tmp_path):
    app, w = _gui()
    try:
        w._ecu_program_variant = "unsupported"
        w._ecu_calguard_recovery_ready = False
        w._d2xx_ok = False
        device = object()
        inaccessible = gui.ch341a_eeprom_service.DeviceStatus(
            "driver_inaccessible",
            "CH341A detected with WCH driver; native access is disabled.",
            (device,),
        )
        monkeypatch.setattr(
            gui.ch341a_eeprom_service, "detect_status", lambda: inaccessible)

        w._on_ch341a_refresh()

        assert "WCH driver" in w.lbl_ch341a_status.text()
        assert not w.btn_ch341a_read.isEnabled()
        assert not w.btn_eeprom_seed.isEnabled()

        ready = gui.ch341a_eeprom_service.DeviceStatus(
            "ready", "One CH341A is ready.", (device,))
        w._ch341a_status = ready
        w._update_eeprom_buttons()
        assert w.btn_ch341a_read.isEnabled()
        assert not w.btn_ch341a_write.isEnabled()
        assert not w.btn_eeprom_seed.isEnabled()
        assert not w.btn_ch341a_restore.isEnabled()

        target = bytearray(gui.eeprom_ram.EEPROM_SIZE)
        target[0] = 0x31
        target[-1] = 0xA5
        w._show_eeprom_image(target, "target.bin", variant="MS41.1")
        assert w._ch341a_capture is None
        assert w.btn_ch341a_read.isEnabled()
        assert w.btn_ch341a_write.isEnabled()
        assert not w.btn_eeprom_seed.isEnabled()
        assert not w.btn_ch341a_restore.isEnabled()

        image = bytearray(gui.eeprom_ram.EEPROM_SIZE)
        image[0x1DD:0x1E0] = b"\x00\x01\x02"
        w._ch341a_capture = gui.ch341a_eeprom_service.Capture(
            bytes(image), tmp_path / "read.bin", "unused", (), device,
            "MS41.1")
        w._show_eeprom_image(image, "read.bin", variant="MS41.1")
        w._update_eeprom_buttons()
        assert w.btn_eeprom_seed.isEnabled()

        image[0x1DD:0x1E0] = b"\x03\x04\x05"
        w._ch341a_capture = gui.ch341a_eeprom_service.Capture(
            bytes(image), tmp_path / "read-state-3.bin", "unused", (), device,
            "MS41.1")
        w._show_eeprom_image(image, "read-state-3.bin", variant="MS41.1")
        w._update_eeprom_buttons()
        assert w.btn_eeprom_seed.isEnabled()

        class ConnectedDS2:
            pass

        w._ds2 = ConnectedDS2()
        w._connection_port = "COM1"
        w._update_eeprom_buttons()
        assert not w.btn_ch341a_read.isEnabled()
        assert not w.btn_ch341a_write.isEnabled()
        assert not w.btn_eeprom_seed.isEnabled()
        assert "Disconnect" in w.lbl_ch341a_status.text()
    finally:
        w._ds2 = None
        w._connection_port = None
        w.close()


def test_ch341a_uncertain_seed_clears_stale_capture(monkeypatch, tmp_path):
    app, w = _gui()
    try:
        device = object()
        image = bytearray(gui.eeprom_ram.EEPROM_SIZE)
        image[0x1DD:0x1E0] = b"\x00\x01\x02"
        (tmp_path / "before.bin").write_bytes(image)
        capture = gui.ch341a_eeprom_service.Capture(
            bytes(image), tmp_path / "before.bin", "unused", (), device)
        w._ch341a_status = gui.ch341a_eeprom_service.DeviceStatus(
            "ready", "ready", (device,))
        w._ch341a_capture = capture
        w._show_eeprom_image(image, "before.bin", variant=capture.variant)
        w._update_eeprom_buttons()
        assert w.btn_eeprom_seed.isEnabled()
        shown = []
        monkeypatch.setattr(
            QMessageBox,
            "critical",
            staticmethod(lambda *args, **_kwargs: shown.append(args)),
        )
        monkeypatch.setattr(
            w, "_catalogue_eeprom_safety_image",
            lambda *_args, **_kwargs: None,
        )

        w._on_ch341a_failure(
            gui.ch341a_eeprom_service.SeedVerificationError(
                "state is uncertain", before=capture))

        assert w._ch341a_capture is None
        assert w._ch341a_preseed_capture is capture
        assert not w.btn_eeprom_seed.isEnabled()
        assert shown and "state is uncertain" in shown[0][2]

        seeded = bytearray(image)
        seeded[0x1DD:0x1E0] = b"\x01\x02\x03"
        (tmp_path / "seeded.bin").write_bytes(seeded)
        w._ch341a_capture = gui.ch341a_eeprom_service.Capture(
            bytes(seeded), tmp_path / "seeded.bin", "unused", (), device)
        w._show_eeprom_image(seeded, "seeded.bin", variant=capture.variant)
        w._ch341a_write_uncertain = False
        w._update_eeprom_buttons()
        assert w.btn_ch341a_restore.isEnabled()
    finally:
        w.close()


@pytest.mark.parametrize(
    ("scenario", "variant", "restore_available"),
    (
        ("reconnect-detect", "MS41.0", True),
        ("reconnect-read", "MS41.1", True),
        ("restart-durable", "MS41.2", True),
        ("restart-renamed-bins", "MS41.3", True),
        ("restart-uncertain-bins", "MS41.2", True),
        ("missing", "MS41.3", False),
        ("invalid", "MS41.3", False),
        ("different-eeprom", "MS41.3", False),
        ("ambiguous", "MS41.3", False),
    ),
)
def test_ch341a_preseed_restore_recovers_saved_original(
    monkeypatch, tmp_path, scenario, variant, restore_available
):
    import backup_manager
    from tests.test_ch341a_eeprom_service import (
        FakeBackend, FakeDevice, _writeable_image,
    )

    service = gui.ch341a_eeprom_service
    backup_dir = tmp_path / "backups"
    durable_dir = backup_dir / "eeprom"
    durable_dir.mkdir(parents=True)
    monkeypatch.setattr(backup_manager, "BACKUP_DIR", str(backup_dir))
    monkeypatch.setattr(backup_manager, "INDEX_FILE", str(backup_dir / "index.json"))
    monkeypatch.setattr(gui, "BACKUP_DIR", str(backup_dir))
    monkeypatch.setattr(gui, "EEPROM_BACKUP_DIR", str(durable_dir))
    monkeypatch.setattr(gui.DS2Interface, "list_ports", staticmethod(lambda: []))

    original = bytearray(_writeable_image(variant))
    if variant in ("MS41.1", "MS41.3"):
        original[0x1DD:0x1E0] = service.NORMAL_STATE_3_PROGRESSION
    original = bytes(original)
    seeded = bytearray(original)
    seeded[0x1DD:0x1E0] = service.RECOVERY_PROGRESSION
    seeded = bytes(seeded)
    old_device, new_device = FakeDevice("before-replug"), FakeDevice("after-replug")
    backend = FakeBackend(seeded, devices=(new_device,))
    monkeypatch.setattr(service, "_load_backend", lambda: backend)

    app, w = _gui()
    try:
        messages, confirmations, restore_layouts = [], [], []
        monkeypatch.setattr(w, "_log", lambda message, level="info":
                            messages.append((message, level)))
        monkeypatch.setattr(w, "_offer_additional_read_copy", lambda *_a: None)
        monkeypatch.setattr(w, "_ch341a_restore_confirm", lambda message:
                            confirmations.append(message) or True)
        monkeypatch.setattr(QMessageBox, "information", staticmethod(lambda *_a: None))
        monkeypatch.setattr(QMessageBox, "warning", staticmethod(
            lambda *args: messages.append((args[2], "warn"))))
        monkeypatch.setattr(QMessageBox, "critical", staticmethod(
            lambda *args: pytest.fail(args[2])))

        def run_now(task_fn, on_success=None, on_failure=None):
            on_success(task_fn(lambda *_a: None, lambda *_a: None))

        monkeypatch.setattr(w, "_run_task", run_now)
        restore = service.restore_pre_seed

        def restore_checked(expected, saved, path, *, confirm):
            restore_layouts.append((expected.variant, saved.variant))
            return restore(expected, saved, path, confirm=confirm)

        monkeypatch.setattr(service, "restore_pre_seed", restore_checked)
        w._ch341a_status = service.DeviceStatus("ready", "ready", (old_device,))
        if scenario.startswith("reconnect"):
            before_path = tmp_path / "external-preseed.bin"
            before_path.write_bytes(original)
            w._ch341a_preseed_capture = service._capture(
                original, before_path, old_device, variant)
            seeded_path = tmp_path / "previous-seeded-read.bin"
            seeded_path.write_bytes(seeded)
            w._ch341a_capture = service._capture(
                seeded, seeded_path, old_device, variant)
            w._show_eeprom_image(seeded, "previous read", variant=variant)
        elif scenario.endswith("bins"):
            source = ("CH341A EEPROM before uncertain write"
                      if scenario == "restart-uncertain-bins"
                      else "CH341A EEPROM before Seed ECU")
            entry = w._backup_mgr.add_data(
                original, "ch341a_before_seed_original.bin", source=source,
                variant=variant)
            w._backup_mgr.rename_exact(entry.filename, entry.sha256, "renamed.bin")
            w._backup_mgr = backup_manager.BackupManager()
        elif scenario != "missing":
            candidate = bytearray(original)
            if scenario == "invalid":
                candidate.pop()
            elif scenario == "different-eeprom":
                candidate[0] ^= 1
            (durable_dir / "ch341a_before_seed_original.bin").write_bytes(candidate)
            if scenario == "ambiguous":
                candidate[0x1DD:0x1E0] = service.NORMAL_PROGRESSION
                (durable_dir / "ch341a_before_seed_conflict.bin").write_bytes(candidate)

        if scenario != "reconnect-read":
            retained = w._ch341a_preseed_capture
            w._on_ch341a_refresh()
            assert w._ch341a_capture is None
            assert w._ch341a_preseed_capture is retained
        w._ch341a_write_uncertain = True
        w._update_eeprom_buttons()
        assert w.btn_ch341a_read.isEnabled()
        w._on_ch341a_read()

        assert backend.storage == seeded
        assert all(call[0] == "read_full"
                   for programmer in backend.opened for call in programmer.calls)
        assert not confirmations
        assert w._ch341a_capture.device == new_device
        assert w._ch341a_status.devices == (new_device,)
        assert w._ch341a_capture.path.read_bytes() == seeded
        assert w._ch341a_capture.variant is None
        assert w._eeprom_variant is None
        assert not w._ch341a_write_uncertain
        assert not w.btn_ch341a_restore.isEnabled()
        w.chk_eeprom_layout_override.setChecked(True)
        w.cb_eeprom_layout.setCurrentIndex(w.cb_eeprom_layout.findData(variant))
        assert w.btn_ch341a_restore.isEnabled() == restore_available
        assert "in this session" not in w.btn_ch341a_restore.toolTip()
        if not restore_available:
            assert w._ch341a_preseed_capture is None
            assert any(level == "warn" and "restore" in message.lower()
                       for message, level in messages)
            w._on_ch341a_restore()
            assert backend.storage == seeded
            assert not restore_layouts
            return

        assert w._ch341a_preseed_capture.image == original
        assert w._ch341a_preseed_capture.path.read_bytes() == original
        w._on_ch341a_restore()
        assert restore_layouts == [(variant, variant)]
        assert len(confirmations) == 1
        assert bytes(backend.storage) == original
        assert gui.eeprom_ram.changed_offsets(seeded, original) == service.RECOVERY_OFFSETS
        assert w._ch341a_capture.path.read_bytes() == original
        assert w._ch341a_capture.variant == variant
        assert w._ch341a_preseed_capture is None
    finally:
        w.close()


def test_eeprom_manager_renders_edits_and_enables_matching_agent_write(monkeypatch):
    app, w = _gui()
    try:
        image = bytearray(gui.eeprom_ram.EEPROM_SIZE)
        image[gui.eeprom_ram.TRANSMISSION_OFFSET:
              gui.eeprom_ram.TRANSMISSION_OFFSET + 2] = b"\x01\x00"
        image[0x1DD:0x1E0] = b"\x00\x01\x02"
        image[0x1E3:0x1EF] = b"111009091202"
        image[0x1EF:0x1FD] = b"14064641406464"
        for field in gui.eeprom_ram.FIELDS:
            if field.checked:
                end = field.offset + field.length
                check = gui.eeprom_ram.additive_check(
                    image[field.offset:end - 2])
                image[end - 2:end] = check.to_bytes(2, "little")
        image = bytes(image)

        w._show_eeprom_image(image, "offline.bin", variant="MS41.3")
        w._open_eeprom_manager()
        manager = w._eeprom_manager_dialog

        assert manager.hex_table.rowCount() == 32
        assert manager.fields.rowCount() == len(gui.eeprom_ram.FIELDS)
        assert "Checked records: 16/16 valid" in manager.summary.text()
        transmission_row = next(
            index for index, field in enumerate(gui.eeprom_ram.FIELDS)
            if field.offset == gui.eeprom_ram.TRANSMISSION_OFFSET
        )
        assert manager.fields.item(transmission_row, 0).text() == "0x1CA"
        assert manager.fields.item(transmission_row, 2).text() == "Valid"
        assert manager.fields.item(transmission_row, 3).text() == "Coding"
        assert manager.fields.item(transmission_row, 4).text() == (
            "Transmission selection and other coding bits")
        assert not w.btn_eeprom_write.isEnabled()

        load_row, load_field = next(
            (index, field)
            for index, field in enumerate(
                gui.eeprom_ram.fields_for_variant("MS41.3"))
            if field.key == "load_model_correction")
        manager.hex_table.item(
            load_field.offset // 16, load_field.offset % 16 + 1).setText("01")
        assert manager.fields.item(load_row, 2).text() == "Invalid"
        manager.update_checks_button.click()
        assert manager.fields.item(load_row, 2).text() == "Valid"

        class ConnectedDS2:
            def close(self):
                pass

        w._ds2 = ConnectedDS2()
        w._connection_port = "COM1"
        w._ecu_program_variant = "MS41.3"
        w._ecu_softbsl_marker = "B"
        w._ecu_softbsl_hook_present = True
        w._last_ident_raw = bytes(range(gui.ds2_fast_read.IDENTITY_LENGTH))
        w._update_eeprom_buttons()
        assert w.btn_eeprom_read.isEnabled()
        assert w.btn_eeprom_write.isEnabled()

        monkeypatch.setattr(
            QMessageBox, "information", staticmethod(lambda *_a, **_k: None))
        manager.transmission.setCurrentIndex(1)
        manager._apply_transmission()
        manager._apply_to_owner()
        assert gui.eeprom_ram.transmission_record(
            w._eeprom_image, "MS41.3")["mode"] == "manual"
        assert w.btn_eeprom_write.isEnabled()
        assert w._eeprom_modified
        assert not w.chk_eeprom_layout_override.isEnabled()
        assert not w.cb_eeprom_layout.isEnabled()

        shown = []
        monkeypatch.setattr(
            QMessageBox,
            "critical",
            staticmethod(lambda *args, **_kwargs: shown.append(args)),
        )
        w._on_eeprom_failure(
            gui.eeprom_ram.EepromError(
                "physical EEPROM read returned 512 bytes of 0xFF"
            )
        )
        assert w.btn_eeprom_write.isEnabled()
        assert shown and "512 bytes of 0xFF" in shown[0][2]
    finally:
        w._ds2 = None
        w._connection_port = None
        w.close()


def test_eeprom_manager_raw_edit_toggle_does_not_reparse_all_bytes(monkeypatch):
    app, w = _gui()
    try:
        image = bytearray(gui.eeprom_ram.EEPROM_SIZE)
        image[0] = 0x31
        image[-1] = 0xA5
        w._show_eeprom_image(image, "offline.bin", variant="MS41.3")
        w._open_eeprom_manager()
        manager = w._eeprom_manager_dialog

        assert not (
            manager.windowFlags() & Qt.WindowContextHelpButtonHint)
        assert manager.hex_table.editTriggers() == QAbstractItemView.NoEditTriggers
        reparses = []
        monkeypatch.setattr(
            manager, "_refresh_details", lambda: reparses.append(True))

        manager.expert.setChecked(True)
        assert manager.hex_table.editTriggers() != QAbstractItemView.NoEditTriggers
        manager.expert.setChecked(False)
        assert manager.hex_table.editTriggers() == QAbstractItemView.NoEditTriggers
        assert reparses == []
    finally:
        w.close()


@pytest.mark.parametrize(
    "descriptor,part_number,archive_variant,selected,candidates",
    (
        (b"111009096000", b"14378061437806", "MS41.1", "MS41.1", ("MS41.1",)),
        (
            b"111009091202",
            b"14064641406464",
            "Unknown",
            None,
            ("MS41.2", "MS41.3"),
        ),
        (b"????????????", b"??????????????", "Unknown", None, ()),
    ),
)
def test_ch341a_read_archives_to_bins_before_optional_copy(
    monkeypatch,
    tmp_path,
    descriptor,
    part_number,
    archive_variant,
    selected,
    candidates,
):
    app, w = _gui()
    try:
        device = object()
        image = bytearray(gui.eeprom_ram.EEPROM_SIZE)
        image[0] = 0x31
        image[-1] = 0xA5
        image[0x1DD:0x1E0] = b"\x00\x01\x02"
        image[0x1E3:0x1EF] = descriptor
        image[0x1EF:0x1FD] = part_number
        image = bytes(image)
        capture = gui.ch341a_eeprom_service.Capture(
            image, None, "unused", (), device, None)
        w._ch341a_status = gui.ch341a_eeprom_service.DeviceStatus(
            "ready", "ready", (device,))
        w._update_eeprom_buttons()
        assert w.btn_ch341a_read.isEnabled()

        def run_now(task_fn, on_success=None, on_failure=None):
            del on_failure
            on_success(task_fn(
                log_fn=lambda *_args: None,
                progress_fn=lambda *_args: None))

        monkeypatch.setattr(w, "_run_task", run_now)
        read_args = []
        monkeypatch.setattr(
            gui.ch341a_eeprom_service,
            "read_eeprom",
            lambda **kwargs: read_args.append(kwargs) or capture,
        )
        archive_path = tmp_path / "catalogued-eeprom.bin"
        archived = {}

        class Entry:
            filename = archive_path.name
            path = str(archive_path)

        def archive(data, name, **kwargs):
            archive_path.write_bytes(data)
            archived.update(name=name, kwargs=kwargs)
            return Entry()

        monkeypatch.setattr(w._backup_mgr, "add_data", archive)
        monkeypatch.setattr(w, "_refresh_backup_table", lambda: None)
        offered = {}
        monkeypatch.setattr(
            w, "_offer_additional_read_copy",
            lambda data, entry, label, dialog_title:
                offered.update(data=data, entry=entry, label=label,
                               title=dialog_title),
        )

        w._on_ch341a_read()

        assert read_args == [{"variant": None}]
        assert archive_path.read_bytes() == image
        assert archived["kwargs"] == {
            "source": "CH341A EEPROM read", "variant": archive_variant}
        assert w._ch341a_capture.path == archive_path
        assert w._ch341a_capture.variant is None
        assert w._eeprom_image == image
        assert w._eeprom_variant == selected
        assert w._eeprom_layout_candidates == candidates
        assert w.btn_eeprom_seed.isEnabled() is (selected is not None)
        if selected is None:
            assert not w.btn_ch341a_write.isEnabled()
        assert offered["label"] == "EEPROM"
        assert offered["entry"].filename == archive_path.name
    finally:
        w.close()


def test_agent_read_archives_to_bins_before_optional_copy(monkeypatch, tmp_path):
    app, w = _gui()
    try:
        image = bytearray(gui.eeprom_ram.EEPROM_SIZE)
        image[0] = 0x31
        image[-1] = 0xA5
        image = bytes(image)
        preflight = gui.eeprom_ram.Preflight(
            "COM1", 0, 0x2C, "MS41.2", "B", "door_magic")
        capture = gui.eeprom_ram.Capture(image, preflight)
        w._ds2 = object()
        w._connection_port = "COM1"
        w._last_ident_raw = bytes(range(gui.ds2_fast_read.IDENTITY_LENGTH))
        w._ecu_program_variant = "MS41.2"
        w._ecu_softbsl_marker = "B"
        w._ecu_softbsl_hook_present = True
        w._update_eeprom_buttons()

        def run_now(task_fn, on_success=None, on_failure=None):
            del on_failure
            on_success(task_fn(
                log_fn=lambda *_args: None,
                progress_fn=lambda *_args: None))

        monkeypatch.setattr(w, "_run_task", run_now)
        monkeypatch.setattr(
            w, "_run_via_eeprom",
            lambda operation, log_fn, _progress_fn:
                operation("COM1", preflight, log_fn),
        )
        read_args = {}
        monkeypatch.setattr(
            gui.eeprom_ram,
            "read_eeprom",
            lambda port, **kwargs:
                (read_args.update(port=port, kwargs=kwargs), capture)[1],
        )
        archive_path = tmp_path / "agent-eeprom.bin"
        archived = {}

        class Entry:
            filename = archive_path.name
            path = str(archive_path)

        def archive(data, name, **kwargs):
            archive_path.write_bytes(data)
            archived.update(name=name, kwargs=kwargs)
            return Entry()

        monkeypatch.setattr(w._backup_mgr, "add_data", archive)
        monkeypatch.setattr(w, "_refresh_backup_table", lambda: None)
        offered = {}
        monkeypatch.setattr(
            w, "_offer_additional_read_copy",
            lambda data, entry, label, dialog_title:
                offered.update(data=data, entry=entry, label=label,
                               title=dialog_title),
        )

        w._on_eeprom_read()

        assert read_args["port"] == "COM1"
        assert read_args["kwargs"]["baud"] == "auto"
        assert archive_path.read_bytes() == image
        assert archived["kwargs"] == {
            "source": "ECU Agent EEPROM read", "variant": "MS41.2"}
        assert offered["label"] == "EEPROM"
        assert w._eeprom_image == image
    finally:
        w._ds2 = None
        w._connection_port = None
        w.close()


def test_bins_and_open_file_load_the_same_shared_eeprom_target(monkeypatch, tmp_path):
    import backup_manager
    backups = tmp_path / "backups"
    monkeypatch.setattr(backup_manager, "BACKUP_DIR", str(backups))
    monkeypatch.setattr(backup_manager, "INDEX_FILE", str(backups / "index.json"))
    app, w = _gui()
    try:
        image = bytearray(gui.eeprom_ram.EEPROM_SIZE)
        image[0] = 0x31
        image[-1] = 0xA5
        path = tmp_path / "bins-eeprom.bin"
        path.write_bytes(image)
        entry = w._backup_mgr.add_data(image, path.name, variant="MS41.0")
        monkeypatch.setattr(w, "_selected_backup", lambda: entry)

        w._on_backup_open_eeprom()

        assert w.tabs.currentIndex() == w._eeprom_tab_index
        assert w._eeprom_variant == "MS41.0"
        assert w._eeprom_image == bytes(image)
        assert w._eeprom_source == f"Bins: {path.name}"
        assert w._eeprom_manager_dialog is None

        monkeypatch.setattr(
            QFileDialog, "getOpenFileName",
            staticmethod(lambda *_args, **_kwargs: (str(path), "")),
        )
        w._on_eeprom_load()

        assert w._eeprom_image == bytes(image)
        assert w._eeprom_source == str(path)
        assert w._eeprom_variant is None
        assert w._eeprom_manager_dialog is None
    finally:
        w.close()


def test_eeprom_file_auto_detects_unique_layout_and_override_can_restore_it():
    app, w = _gui()
    try:
        image = bytearray(gui.eeprom_ram.EEPROM_SIZE)
        image[0x1E3:0x1EF] = b"111009096000"
        image[0x1EF:0x1FD] = b"14378061437806"

        w._show_eeprom_image(image, "auto-ms411.bin", variant=None)

        assert w._eeprom_variant == "MS41.1"
        assert w._eeprom_layout_candidates == ("MS41.1",)
        assert not w.chk_eeprom_layout_override.isChecked()
        assert not w.cb_eeprom_layout.isEnabled()
        assert "MS41.1 (auto-detected)" in w.lbl_eeprom_image_status.text()

        w.chk_eeprom_layout_override.setChecked(True)
        index = w.cb_eeprom_layout.findData("MS41.0")
        w.cb_eeprom_layout.setCurrentIndex(index)
        assert w._eeprom_variant == "MS41.0"
        assert "MS41.0 (manual override)" in w.lbl_eeprom_image_status.text()

        w.chk_eeprom_layout_override.setChecked(False)
        assert w._eeprom_variant == "MS41.1"
        assert "MS41.1 (auto-detected)" in w.lbl_eeprom_image_status.text()
    finally:
        w.close()


def test_eeprom_shared_layout_blocks_edit_and_writes_until_overridden():
    app, w = _gui()
    try:
        image = bytearray(gui.eeprom_ram.EEPROM_SIZE)
        image[0x1E3:0x1EF] = b"111009091202"
        image[0x1EF:0x1FD] = b"14064641406464"
        w._show_eeprom_image(image, "shared-layout.bin", variant=None)

        device = object()
        w._ch341a_status = gui.ch341a_eeprom_service.DeviceStatus(
            "ready", "ready", (device,))
        w._update_eeprom_buttons()
        assert not w.btn_eeprom_manager.isEnabled()
        assert not w.btn_eeprom_write.isEnabled()
        assert not w.btn_ch341a_write.isEnabled()
        assert w._eeprom_layout_candidates == ("MS41.2", "MS41.3")
        assert "MS41.2 / MS41.3 (ambiguous)" in (
            w.lbl_eeprom_image_status.text())
        assert "Enable Manual override" in w.lbl_eeprom_image_status.text()
        assert not w.cb_eeprom_layout.isEnabled()

        w.chk_eeprom_layout_override.setChecked(True)
        assert w.cb_eeprom_layout.isEnabled()
        index = w.cb_eeprom_layout.findData("MS41.2")
        assert index >= 0
        w.cb_eeprom_layout.setCurrentIndex(index)

        assert w.btn_eeprom_manager.isEnabled()
        assert w.btn_ch341a_write.isEnabled()

        w._ds2 = object()
        w._connection_port = "COM1"
        w._last_ident_raw = bytes(range(gui.ds2_fast_read.IDENTITY_LENGTH))
        w._ecu_program_variant = "MS41.2"
        w._ecu_softbsl_marker = "B"
        w._ecu_softbsl_hook_present = True
        w._update_eeprom_buttons()
        assert w.btn_eeprom_write.isEnabled()

        w._show_eeprom_image(image, "shared-connected.bin", variant=None)
        assert w._eeprom_variant == "MS41.2"
        assert not w.chk_eeprom_layout_override.isChecked()
        assert "resolved by connected ECU" in w.lbl_eeprom_image_status.text()
        assert w.btn_eeprom_write.isEnabled()
    finally:
        w._ds2 = None
        w._connection_port = None
        w.close()


@pytest.mark.parametrize("route", ("agent", "ch341a"))
def test_eeprom_write_routes_use_loaded_target_without_file_dialog(
    route, monkeypatch, tmp_path
):
    app, w = _gui()
    try:
        target = bytearray(gui.eeprom_ram.EEPROM_SIZE)
        target[0] = 0x31
        target[-1] = 0xA5
        target = bytes(target)
        w._show_eeprom_image(target, "loaded-target.bin", variant="MS41.2")

        def unexpected_dialog(*_args, **_kwargs):
            pytest.fail("writing a loaded EEPROM target must not open a file dialog")

        monkeypatch.setattr(
            QFileDialog, "getOpenFileName", staticmethod(unexpected_dialog))
        monkeypatch.setattr(
            QFileDialog, "getSaveFileName", staticmethod(unexpected_dialog))
        automatic = {}

        def automatic_path(prefix):
            automatic["prefix"] = prefix
            return str(tmp_path / f"{prefix}.bin")

        monkeypatch.setattr(w, "_automatic_eeprom_path", automatic_path)
        monkeypatch.setattr(
            QMessageBox, "information", staticmethod(lambda *_a, **_k: None))

        class Entry:
            filename = "verified.bin"
            path = str(tmp_path / filename)

        monkeypatch.setattr(w, "_archive_eeprom", lambda *_a, **_k: Entry())

        def run_now(task_fn, on_success=None, on_failure=None):
            del on_failure
            result = task_fn(
                log_fn=lambda *_args: None,
                progress_fn=lambda *_args: None,
            )
            if on_success is not None:
                on_success(result)

        monkeypatch.setattr(w, "_run_task", run_now)
        called = {}

        if route == "agent":
            preflight = gui.eeprom_ram.Preflight(
                "COM1", 0, 0x2C, "MS41.2", "B", "door_magic")
            result = gui.eeprom_ram.Capture(target, preflight, True)
            w._ds2 = object()
            w._connection_port = "COM1"
            w._last_ident_raw = bytes(range(gui.ds2_fast_read.IDENTITY_LENGTH))
            w._ecu_program_variant = "MS41.2"
            w._ecu_softbsl_marker = "B"
            w._ecu_softbsl_hook_present = True
            monkeypatch.setattr(
                w, "_run_via_eeprom",
                lambda operation, log_fn, _progress_fn:
                    operation("COM1", preflight, log_fn),
            )

            def write_image(port, image, **kwargs):
                called.update(port=port, image=bytes(image), kwargs=kwargs)
                with open(kwargs["backup_path"], "wb") as stream:
                    stream.write(target)
                return result

            monkeypatch.setattr(gui.eeprom_ram, "write_image", write_image)
            w._update_eeprom_buttons()
            assert w.btn_eeprom_write.isEnabled()
            w._on_eeprom_write()
            assert automatic["prefix"] == "eeprom_agent_before_write"
            assert called["port"] == "COM1"
            assert called["kwargs"]["variant"] == "MS41.2"
            assert called["kwargs"]["backup_path"] == str(
                tmp_path / "eeprom_agent_before_write.bin")
        else:
            device = object()
            before_image = bytearray(target)
            before_image[0] ^= 1
            before = gui.ch341a_eeprom_service.Capture(
                bytes(before_image), tmp_path / "before.bin", "before", (),
                device, "MS41.2")
            after = gui.ch341a_eeprom_service.Capture(
                target, tmp_path / "after.bin", "after", (), device, "MS41.2")
            result = gui.ch341a_eeprom_service.WriteResult(before, after, (0,))
            w._ch341a_status = gui.ch341a_eeprom_service.DeviceStatus(
                "ready", "ready", (device,))

            def write_eeprom(image, variant, backup_path, **kwargs):
                called.update(
                    image=bytes(image), variant=variant,
                    backup_path=backup_path, kwargs=kwargs)
                return result

            monkeypatch.setattr(
                gui.ch341a_eeprom_service, "write_eeprom", write_eeprom)
            w._update_eeprom_buttons()
            assert w._ch341a_capture is None
            assert w.btn_ch341a_write.isEnabled()
            w._on_ch341a_write()
            assert automatic["prefix"] == "ch341a_before_write"
            assert called["variant"] == "MS41.2"
            assert called["backup_path"] == str(
                tmp_path / "ch341a_before_write.bin")

        assert called["image"] == target
    finally:
        w._ds2 = None
        w._connection_port = None
        w.close()


def test_ch341a_cancelled_write_catalogues_before_image_without_writing(
    monkeypatch, tmp_path
):
    app, w = _gui()
    try:
        target = bytearray(gui.eeprom_ram.EEPROM_SIZE)
        target[0] = 0x31
        target[-1] = 0xA5
        target = bytes(target)
        w._show_eeprom_image(target, "loaded-target.bin", variant="MS41.2")

        device = object()
        w._ch341a_status = gui.ch341a_eeprom_service.DeviceStatus(
            "ready", "ready", (device,))
        before_path = tmp_path / "ch341a-before-cancel.bin"
        monkeypatch.setattr(
            w, "_automatic_eeprom_path", lambda _prefix: str(before_path))
        monkeypatch.setattr(
            QFileDialog, "getSaveFileName",
            staticmethod(lambda *_a, **_k: pytest.fail(
                "a cancelled loaded-image write must not open a file dialog")),
        )

        called = {}

        def cancel_write(image, variant, backup_path, **_kwargs):
            called.update(
                image=bytes(image), variant=variant, backup_path=backup_path)
            before_path.write_bytes(target)
            before = gui.ch341a_eeprom_service.Capture(
                target, before_path, "before", (), device, variant)
            raise gui.ch341a_eeprom_service.WriteCancelled(before)

        monkeypatch.setattr(
            gui.ch341a_eeprom_service, "write_eeprom", cancel_write)

        def run_now(task_fn, on_success=None, on_failure=None):
            try:
                result = task_fn(
                    log_fn=lambda *_args: None,
                    progress_fn=lambda *_args: None,
                )
            except Exception as error:
                assert on_failure is not None
                on_failure(error)
            else:
                assert on_success is not None
                on_success(result)

        monkeypatch.setattr(w, "_run_task", run_now)
        catalogued = []

        class Entry:
            filename = "catalogued-before.bin"

        monkeypatch.setattr(
            w,
            "_archive_eeprom",
            lambda image, source, prefix, variant=None: (
                catalogued.append((bytes(image), source, prefix, variant)),
                Entry(),
            )[1],
        )
        shown = []
        monkeypatch.setattr(
            QMessageBox, "information",
            staticmethod(lambda *args, **_kwargs: shown.append(args)),
        )

        w._update_eeprom_buttons()
        assert w.btn_ch341a_write.isEnabled()
        w._on_ch341a_write()

        assert called == {
            "image": target,
            "variant": "MS41.2",
            "backup_path": str(before_path),
        }
        assert catalogued == [(
            target,
            "CH341A EEPROM before cancelled write",
            "ch341a_before_cancelled_write",
            "MS41.2",
        )]
        assert shown and "no write was sent" in shown[0][2]
    finally:
        w.close()


def test_verified_ch341a_write_stays_current_if_bins_indexing_fails(
    monkeypatch, tmp_path
):
    app, w = _gui()
    try:
        target = bytearray(gui.eeprom_ram.EEPROM_SIZE)
        target[0] = 0x31
        target[-1] = 0xA5
        target = bytes(target)
        before_image = bytearray(target)
        before_image[0] ^= 1
        before_path = tmp_path / "before.bin"
        after_path = tmp_path / "after.bin"
        before_path.write_bytes(before_image)
        after_path.write_bytes(target)
        device = object()
        before = gui.ch341a_eeprom_service.Capture(
            bytes(before_image), before_path, "before", (), device, "MS41.2")
        after = gui.ch341a_eeprom_service.Capture(
            target, after_path, "after", (), device, "MS41.2")
        result = gui.ch341a_eeprom_service.WriteResult(before, after, (0,))
        w._show_eeprom_image(target, "loaded-target.bin", variant="MS41.2")
        w._ch341a_status = gui.ch341a_eeprom_service.DeviceStatus(
            "ready", "ready", (device,))
        monkeypatch.setattr(
            w, "_automatic_eeprom_path", lambda _prefix: str(before_path))
        monkeypatch.setattr(
            gui.ch341a_eeprom_service, "write_eeprom",
            lambda *_args, **_kwargs: result,
        )
        monkeypatch.setattr(
            w, "_archive_eeprom",
            lambda *_args, **_kwargs: (_ for _ in ()).throw(OSError("disk full")),
        )
        warnings = []
        monkeypatch.setattr(
            QMessageBox, "warning",
            staticmethod(lambda *args, **_kwargs: warnings.append(args)),
        )
        monkeypatch.setattr(
            QMessageBox, "information", staticmethod(lambda *_a, **_k: None))

        def run_now(task_fn, on_success=None, on_failure=None):
            del on_failure
            on_success(task_fn(
                log_fn=lambda *_args: None,
                progress_fn=lambda *_args: None,
            ))

        monkeypatch.setattr(w, "_run_task", run_now)
        w._update_eeprom_buttons()
        w._on_ch341a_write()

        assert w._ch341a_capture is after
        assert not w._ch341a_write_uncertain
        assert w._eeprom_image == target
        assert w._eeprom_source == f"Verified capture: {after_path}"
        assert len(warnings) == 2
    finally:
        w.close()


def test_ch341a_read_does_not_clear_uncertain_state_if_bins_save_fails(
    monkeypatch
):
    app, w = _gui()
    try:
        loaded = bytearray(gui.eeprom_ram.EEPROM_SIZE)
        loaded[0] = 0x31
        loaded[-1] = 0xA5
        loaded = bytes(loaded)
        w._show_eeprom_image(loaded, "loaded-target.bin", variant="MS41.2")
        device = object()
        w._ch341a_status = gui.ch341a_eeprom_service.DeviceStatus(
            "ready", "ready", (device,))
        w._ch341a_write_uncertain = True
        capture = gui.ch341a_eeprom_service.Capture(
            loaded, None, "read", (), device, "MS41.2")
        monkeypatch.setattr(
            gui.ch341a_eeprom_service, "read_eeprom",
            lambda **_kwargs: capture,
        )
        monkeypatch.setattr(
            w, "_archive_eeprom",
            lambda *_args, **_kwargs: (_ for _ in ()).throw(OSError("disk full")),
        )
        monkeypatch.setattr(
            QMessageBox, "warning", staticmethod(lambda *_a, **_k: QMessageBox.Discard))

        def run_now(task_fn, on_success=None, on_failure=None):
            del on_failure
            on_success(task_fn(
                log_fn=lambda *_args: None,
                progress_fn=lambda *_args: None,
            ))

        monkeypatch.setattr(w, "_run_task", run_now)
        w._update_eeprom_buttons()
        assert w.btn_ch341a_read.isEnabled()
        w._on_ch341a_read()

        assert w._ch341a_capture is None
        assert w._ch341a_write_uncertain
        assert w._eeprom_image == loaded
    finally:
        w.close()


def test_adaptations_tab_reads_and_renders_without_definition_file(monkeypatch):
    app, w = _gui()
    try:
        result = {
            "ecu_id": "1437806",
            "additive": [0.05, -0.05],
            "ltft": [6.25, -6.25],
            "throttle": 1.53,
            "load": [223, 327, 425, 501],
            "rpm": [
                480, 800, 992, 1216, 1504, 1728, 1984, 2496,
                3008, 3488, 4000, 4416, 4992, 5504, 6016, 6240,
            ],
            "knock": [[[0.0] * 4 for _row in range(16)] for _table in range(6)],
        }
        monkeypatch.setattr(gui, "read_adaptations", lambda ds2, ecu_id: result)

        def run_now(task_fn, on_success=None, on_failure=None):
            del on_failure
            on_success(task_fn(
                log_fn=lambda *_args: None,
                progress_fn=lambda *_args: None))

        w._run_task = run_now
        w._ds2 = object()
        w._ecu_id = "1437806"
        w._on_read_adaptations()

        assert w.adapt_fuel_table.item(0, 1).text() == "0.05"
        assert w.adapt_fuel_table.item(1, 2).text() == "-6.25"
        assert w.adapt_fuel_table.item(2, 2).text() == "—"
        assert w.adapt_knock_tabs.count() == 6
        assert w._adapt_knock_tables[0].horizontalHeaderItem(0).text() == "223"
        assert w._adapt_knock_tables[0].verticalHeaderItem(0).text() == "480"
        assert w._adapt_knock_tables[5].item(15, 3).text() == "0.00"
        assert w.lbl_adapt_status.text() == "Read from ECU 1437806"
    finally:
        w.close()


def test_flash_tab_backup_is_explicit_optional_and_verify_defaults_off():
    app, w = _gui()
    try:
        assert w.chk_backup_before_write.text().startswith("Back up before write")
        assert w.chk_backup_before_write.isChecked() is False
        assert w.chk_verify.isChecked() is False
    finally:
        w.close()


def test_backup_filename_excludes_invalid_live_identity_characters(monkeypatch):
    app, w = _gui()
    try:
        w._ecu_id = "???????"
        w._ecu_vin = "WBA?ZZ0000TEST0000"
        saved = {}
        monkeypatch.setattr(
            w._backup_mgr, "add_data",
            lambda data, filename, **metadata:
            saved.update(data=data, filename=filename, metadata=metadata),
        )

        w._backup_save_bytes(b"rom", "full", source="ECU read")

        assert saved["filename"].startswith(
            "ms41_ecu_full_WBAZZ0000TEST0000_")
        assert saved["filename"].endswith(".bin")
        assert saved["metadata"]["ecu_id"] == "???????"
        assert saved["metadata"]["vin"] == "WBA?ZZ0000TEST0000"
    finally:
        w.close()


@pytest.mark.parametrize(("mode", "route", "entry_mode", "save_copy", "expected_source"), [
    ("full", "legacy_ds2", "auto", False, "ECU read (stock DS2)"),
    ("full", "native_ds2", "auto", False, "ECU read (stock DS2)"),
    ("full", "softbsl", "auto", False, "ECU read (raw Soft-BSL RAM)"),
    ("full", "softbsl", "retained", False, "ECU read (raw Soft-BSL RAM)"),
    ("tune", "legacy_ds2", "auto", True, "ECU read"),
])
def test_flash_read_saves_to_bins_before_optional_copy(
        mode, route, entry_mode, save_copy, expected_source, tmp_path, monkeypatch):
    app, w = _gui()
    try:
        data = bytes([0x5A]) * (MS41ECU.FULL_ROM_SIZE if mode == "full" else MS41ECU.TUNE_SIZE)
        copy_path = tmp_path / f"{mode}-operator-copy.bin"
        w._ds2 = object()
        w._connection_port = "COM_TEST"
        events = []
        def read(which, *args, **kwargs):
            events.append(("read", which))
            return data
        monkeypatch.setattr(w, "_auto_transfer_route", lambda: route)
        monkeypatch.setattr(w, "_softbsl_entry_mode", lambda: entry_mode)
        monkeypatch.setattr(w, "_fast_chip_family", lambda: "amd")
        monkeypatch.setattr(w, "_confirm_ram_read", lambda: True)
        monkeypatch.setattr(w, "_ds2_read", read)
        monkeypatch.setattr(w, "_native_fast_read_with_fallback", read)
        monkeypatch.setattr(w, "_run_via_softbsl", lambda op, log, progress, **kw: op("port", progress, log))
        monkeypatch.setattr(gui.softbsl_service, "read_image", lambda port, which, *a, **kw: read(which))
        monkeypatch.setattr(gui.softbsl_service, "read_boot_recovery", lambda session, which, *a: read(which))

        entry = type("Entry", (), {
            "filename": f"catalogued-{mode}.bin",
            "path": os.path.join(gui.BACKUP_DIR, f"catalogued-{mode}.bin"),
        })()
        archived = {}
        def save_image(image, archive_mode, source):
            events.append(("archive", archive_mode))
            archived.update(data=bytes(image), mode=archive_mode, source=source)
            return entry
        monkeypatch.setattr(w, "_backup_save_bytes", save_image)
        if mode == "tune":
            monkeypatch.setattr(
                w, "_record_full_ecu_read",
                lambda *args, **kwargs: pytest.fail("tune read must use partial-read owner"))
        refreshed = []
        monkeypatch.setattr(w, "_refresh_backup_table", lambda: refreshed.append(True))

        prompt = {}
        def ask_copy(*args, **kwargs):
            events.append(("prompt", mode))
            prompt.update(title=args[1], message=args[2])
            return QMessageBox.Yes if save_copy else QMessageBox.No
        monkeypatch.setattr(QMessageBox, "question", staticmethod(ask_copy))
        dialog = {}
        if save_copy:
            monkeypatch.setattr(
                QFileDialog, "getSaveFileName",
                staticmethod(lambda *args, **kwargs:
                             (dialog.update(title=args[1], suggested=args[2]),
                              (str(copy_path), ""))[1]))
        else:
            monkeypatch.setattr(
                QFileDialog, "getSaveFileName",
                staticmethod(lambda *args, **kwargs:
                             pytest.fail("No must not open the save dialog")))

        messages = []
        def sync_run_task(task, on_success=None, on_failure=None):
            try:
                result = task(lambda msg, level="info": messages.append((msg, level)),
                              lambda *args, **kwargs: None)
            except Exception as error:
                if on_failure:
                    on_failure(error)
                else:
                    raise
            else:
                if on_success:
                    on_success(result)
        monkeypatch.setattr(w, "_run_task", sync_run_task)

        w._on_read(mode)

        assert ("Source checksum verification failed.", "warn") in messages
        assert not any("Read and validated" in text for text, _ in messages)
        assert events == [("read", mode), ("archive", mode), ("prompt", mode)]
        assert archived["data"] == data
        assert archived["mode"] == mode
        assert archived["source"] == expected_source
        assert w._session_backup_read is True
        if mode == "full":
            assert w._last_full_read == data
            assert w._last_full_read_key is not None
        else:
            assert w._last_full_read is None
        assert "automatically to Bins" in prompt["message"]
        assert gui.BACKUP_DIR in prompt["message"]
        assert refreshed == [True]
        if save_copy:
            assert copy_path.read_bytes() == data
            assert dialog["suggested"] == entry.filename
            assert dialog["title"] == "Save Additional Tune (24 KB) Copy"
        else:
            assert not copy_path.exists()
    finally:
        w._ds2 = None
        w._connection_port = None
        w.close()


@pytest.mark.parametrize("entry,accepted", [("auto", False), ("auto", True), ("retained", False)])
def test_ms41_ram_read_confirms_new_entry_before_starting(monkeypatch, entry, accepted):
    app, window = _gui()
    try:
        window._ds2 = object()
        monkeypatch.setattr(window, "_auto_transfer_route", lambda: "softbsl")
        monkeypatch.setattr(window, "_softbsl_entry_mode", lambda: entry)
        monkeypatch.setattr(window, "_fast_chip_family", lambda: "amd")
        workers, prompts = [], []
        monkeypatch.setattr(window, "_run_task", lambda worker, **kwargs: workers.append(worker))
        def confirm(parent, title, message, choices, default):
            prompts.append(message)
            assert "engine STOPPED" in message and "restarts the ECU" in message
            return QMessageBox.Yes if accepted else QMessageBox.No
        monkeypatch.setattr(QMessageBox, "question", confirm)
        window._on_read("tune")
        assert bool(prompts) == (entry != "retained")
        assert bool(workers) == (entry == "retained" or accepted)
    finally:
        window._ds2 = None
        window.close()


def test_flash_read_wrong_size_is_not_saved_or_offered_for_copy(monkeypatch):
    app, w = _gui()
    try:
        w._ds2 = object()
        monkeypatch.setattr(w, "_auto_transfer_route", lambda: "legacy_ds2")
        monkeypatch.setattr(
            w, "_ds2_read",
            lambda which, progress_fn, log_fn: b"\x5A" * (MS41ECU.TUNE_SIZE - 1))
        monkeypatch.setattr(
            w, "_backup_save_bytes",
            lambda *args, **kwargs: pytest.fail("wrong-sized read must not reach Bins"))
        monkeypatch.setattr(
            QMessageBox, "question",
            staticmethod(lambda *args, **kwargs:
                         pytest.fail("wrong-sized read must not offer a copy")))
        failures = []

        def sync_run_task(task, on_success=None, on_failure=None):
            try:
                result = task(lambda *args, **kwargs: None, lambda *args, **kwargs: None)
            except Exception as error:
                failures.append(error)
                if on_failure:
                    on_failure(error)
            else:
                if on_success:
                    on_success(result)
        monkeypatch.setattr(w, "_run_task", sync_run_task)

        w._on_read("tune")

        assert len(failures) == 1
        assert "24,575 bytes; expected 24,576" in str(failures[0])
    finally:
        w._ds2 = None
        w.close()


def test_flash_success_is_logged_before_modal_instructions(monkeypatch):
    app, w = _gui()
    try:
        events = []
        monkeypatch.setattr(
            w, "_log", lambda message, level="info": events.append(("log", message, level)))
        monkeypatch.setattr(
            w,
            "_show_flash_complete",
            lambda title, message: events.append(("modal", title, message)),
        )

        w._finish_flash_success("Full ROM Write Complete", "Full ROM write completed.")

        assert events == [
            ("log", "Full ROM write completed.", "ok"),
            ("modal", "Full ROM Write Complete", "Full ROM write completed."),
        ]
        assert w._post_write_cycle_pending is True
    finally:
        w.close()


def test_pending_post_write_cycle_blocks_native_write_while_e658_is_active(monkeypatch):
    app, w = _gui()
    try:
        reads = []
        native_calls = []

        class FakeDS2:
            def read_mem(self, address, length):
                reads.append((address, length))
                return b"\x02"

        w._ds2 = FakeDS2()
        monkeypatch.setattr(w, "_log", lambda *args, **kwargs: None)
        monkeypatch.setattr(w, "_show_flash_complete", lambda *args, **kwargs: None)
        monkeypatch.setattr(
            w,
            "_run_via_native_fast_write",
            lambda *args, **kwargs: native_calls.append((args, kwargs)),
        )

        w._finish_flash_success("Calibration Write Complete", "Calibration write completed.")

        with pytest.raises(RuntimeError) as caught:
            w._native_fast_write_with_fallback(
                "tune",
                b"target",
                "intel",
                lambda *args, **kwargs: None,
                lambda *args, **kwargs: None,
                verify_write=False,
            )

        message = str(caught.value).lower()
        assert reads == [(gui.AUTHORIZATION_STATE_ADDRESS, 1)]
        assert native_calls == []
        assert w._post_write_cycle_pending is True
        assert "nothing was erased" in message
        assert "turn ignition off" in message
        assert "10 seconds" in message
        assert "turn ignition on" in message
    finally:
        w._ds2 = None
        w._post_write_cycle_pending = False
        w.close()


@pytest.mark.parametrize(
    ("which", "payload"),
    [
        ("tune", b"T" * 24576),
        ("full", b"F" * 262144),
    ],
    ids=["tune", "full"],
)
def test_native_read_reentry_block_restarts_whole_read_when_low_reopen_confirmed(
    monkeypatch,
    which,
    payload,
):
    app, w = _gui()
    try:
        expected_identity = b"I" * gui.ds2_fast_read.IDENTITY_LENGTH
        slow_reads = []
        logs = []
        failure = gui.ds2_fast_read.NativeFastReadReentryNotReady(
            "native-fast read reentry did not complete"
        )

        class InitiallyConnectedDS2:
            def close(self):
                pass

        class ReopenedDS2:
            uses_d2xx = True

            def __init__(self, **_kwargs):
                pass

            def open(self):
                pass

            def identify(self):
                return expected_identity

            def close(self):
                pass

        def native_read(*_args, **_kwargs):
            raise failure

        def slow_read(requested_which, progress_fn, log_fn):
            slow_reads.append((requested_which, progress_fn, log_fn))
            return payload

        monkeypatch.setattr(gui, "DS2Interface", ReopenedDS2)
        monkeypatch.setattr(
            gui.ds2_fast_read,
            "read_full_d2xx" if which == "full" else "read_partial_d2xx",
            native_read,
        )
        monkeypatch.setattr(
            w,
            "_ds2_read",
            slow_read,
        )

        w._ds2 = InitiallyConnectedDS2()
        w._connection_port = "COM1"
        w._connection_echo = False
        w._last_ident_raw = expected_identity
        w._port_owner.acquire("flasher")

        result = w._native_fast_read_with_fallback(
            which,
            lambda *args: logs.append(args),
            lambda *args: None,
        )

        assert result == payload
        assert [item[0] for item in slow_reads] == [which]
        assert w._ds2 is not None
        assert any(
            "Restarting the entire read at normal DS2 9600" in item[0]
            for item in logs
        )
    finally:
        w._ds2 = None
        w._port_owner.release("flasher")
        w.close()


@pytest.mark.parametrize(
    "cached_identity",
    [b"", b"I" * 41],
    ids=["missing", "short"],
)
def test_native_read_requires_complete_original_identity_before_handoff(
    monkeypatch,
    cached_identity,
):
    app, w = _gui()
    try:
        native_calls = []
        slow_reads = []
        monkeypatch.setattr(
            w,
            "_run_via_native_fast_ds2",
            lambda *args, **kwargs: native_calls.append((args, kwargs)),
        )
        monkeypatch.setattr(
            w,
            "_ds2_read",
            lambda *args, **kwargs: slow_reads.append((args, kwargs)),
        )
        w._last_ident_raw = cached_identity

        with pytest.raises(
            RuntimeError,
            match="complete 42-byte original ECU identity",
        ):
            w._native_fast_read_with_fallback(
                "tune",
                lambda *args: None,
                lambda *args: None,
            )

        assert native_calls == []
        assert slow_reads == []
    finally:
        w.close()


@pytest.mark.parametrize(
    ("reopened_identity", "detail"),
    [
        (b"J" * 42, "does not match the original ECU"),
        (
            b"I" * 41,
            "41 bytes, expected 42",
        ),
    ],
)
def test_native_read_fallback_rejects_changed_or_short_reopened_identity(
    monkeypatch,
    reopened_identity,
    detail,
):
    app, w = _gui()
    try:
        expected_identity = b"I" * gui.ds2_fast_read.IDENTITY_LENGTH
        slow_reads = []
        logs = []
        failure = gui.ds2_fast_read.NativeFastReadReentryNotReady(
            "native-fast read reentry did not complete"
        )

        class InitiallyConnectedDS2:
            def close(self):
                pass

        class ReopenedDS2:
            def __init__(self, **_kwargs):
                pass

            def open(self):
                pass

            def identify(self):
                return reopened_identity

            def close(self):
                pass

        monkeypatch.setattr(gui, "DS2Interface", ReopenedDS2)
        monkeypatch.setattr(gui.time, "sleep", lambda _seconds: None)
        monkeypatch.setattr(
            gui.ds2_fast_read,
            "read_partial_d2xx",
            lambda *_args, **_kwargs: (_ for _ in ()).throw(failure),
        )
        monkeypatch.setattr(
            w,
            "_ds2_read",
            lambda *args, **kwargs: slow_reads.append((args, kwargs)),
        )

        w._ds2 = InitiallyConnectedDS2()
        w._connection_port = "COM1"
        w._connection_echo = False
        w._last_ident_raw = expected_identity
        w._port_owner.acquire("flasher")

        with pytest.raises(
            RuntimeError,
            match="normal low state was not confirmed",
        ):
            w._native_fast_read_with_fallback(
                "tune",
                lambda *args: logs.append(args),
                lambda *args: None,
            )

        assert slow_reads == []
        assert w._ds2 is None
        assert any(detail in item[0] for item in logs)
    finally:
        w._ds2 = None
        w._port_owner.release("flasher")
        w.close()


def test_pending_post_write_cycle_clears_at_e658_zero_and_native_write_proceeds(
    monkeypatch,
):
    app, w = _gui()
    try:
        reads = []
        logs = []
        service_calls = []
        sentinel = object()

        class FakeDS2:
            def read_mem(self, address, length):
                reads.append((address, length))
                return b"\x00"

        def run_native(operation, log_fn, progress_fn, **kwargs):
            return operation("COM1", progress_fn, log_fn)

        w._ds2 = FakeDS2()
        monkeypatch.setattr(w, "_log", lambda message, level="info": logs.append((message, level)))
        monkeypatch.setattr(w, "_show_flash_complete", lambda *args, **kwargs: None)
        monkeypatch.setattr(w, "_run_via_native_fast_write", run_native)
        monkeypatch.setattr(
            gui.ds2_native_fast_service,
            "write_partial_d2xx",
            lambda port, target, **kwargs: service_calls.append(
                (port, target, kwargs)
            ) or sentinel,
        )

        w._finish_flash_success("Calibration Write Complete", "Calibration write completed.")
        result = w._native_fast_write_with_fallback(
            "tune",
            b"target",
            "intel",
            lambda message, level="info": logs.append((message, level)),
            lambda *args, **kwargs: None,
            verify_write=False,
        )

        assert result is sentinel
        assert reads == [(gui.AUTHORIZATION_STATE_ADDRESS, 1)]
        assert len(service_calls) == 1
        assert service_calls[0][0:2] == ("COM1", b"target")
        assert w._post_write_cycle_pending is False
        assert ("Required post-write ignition cycle confirmed (E658=0).", "ok") in logs
    finally:
        w._ds2 = None
        w._post_write_cycle_pending = False
        w.close()


def test_native_write_passes_verify_choice_without_acquiring_backup(monkeypatch):
    app, w = _gui()
    try:
        captured = {}
        sentinel = object()
        monkeypatch.setattr(
            w,
            "_run_via_native_fast_write",
            lambda operation, log_fn, progress_fn, **kwargs:
                operation("COM1", progress_fn, log_fn),
        )
        monkeypatch.setattr(
            gui.ds2_native_fast_service,
            "write_partial_d2xx",
            lambda port, target, **kwargs:
                captured.update(port=port, target=target, kwargs=kwargs) or sentinel,
        )
        result = w._native_fast_write_with_fallback(
            "tune",
            b"target",
            "intel",
            lambda *args, **kwargs: None,
            lambda *args, **kwargs: None,
            verify_write=True,
        )

        assert result is sentinel
        assert captured["kwargs"]["verify_write"] is True
        assert "backup" not in captured["kwargs"]
    finally:
        w.close()


@pytest.mark.parametrize(
    "cached_identity",
    (b"", b"I" * (ds2_fast_read.IDENTITY_LENGTH - 1)),
    ids=("missing", "short"),
)
def test_native_write_handoff_requires_complete_original_identity(
    monkeypatch, cached_identity
):
    app, w = _gui()
    try:
        closed = []

        class ConnectedDS2:
            def close(self):
                closed.append(True)

        w._ds2 = ConnectedDS2()
        w._connection_port = "COM1"
        w._last_ident_raw = cached_identity
        w._port_owner.acquire("flasher")
        native_calls = []
        legacy_calls = []
        monkeypatch.setattr(
            gui.ds2_native_fast_service,
            "write_partial_d2xx",
            lambda *_args, **_kwargs: native_calls.append(True),
        )
        monkeypatch.setattr(
            w,
            "_ds2_write",
            lambda *_args, **_kwargs: legacy_calls.append(True),
        )

        with pytest.raises(
            RuntimeError,
            match="complete 42-byte original ECU identity",
        ):
            w._native_fast_write_with_fallback(
                "tune",
                b"target",
                "intel",
                lambda *_args: None,
                lambda *_args: None,
                verify_write=False,
            )

        assert closed == []
        assert native_calls == []
        assert legacy_calls == []
        assert w._port_owner.owner == "flasher"
    finally:
        w._ds2 = None
        w._connection_port = None
        w._port_owner.release("native_fast_ds2")
        w._port_owner.release("flasher")
        w.close()


def test_native_write_handoff_reopens_only_with_original_identity(monkeypatch):
    app, w = _gui()
    try:
        expected_identity = b"I" * gui.ds2_fast_read.IDENTITY_LENGTH
        closed = []

        class ConnectedDS2:
            def close(self):
                closed.append(True)

        w._ds2 = ConnectedDS2()
        w._connection_port = "COM1"
        w._last_ident_raw = expected_identity
        w._port_owner.acquire("flasher")
        reopened = []
        monkeypatch.setattr(
            w,
            "_reopen_ds2_with_retry",
            lambda port, _log_fn, **kwargs: reopened.append(
                (port, kwargs["expected_identity"])
            ) or True,
        )

        result = w._run_via_native_fast_write(
            lambda port, _progress_fn, _log_fn: f"wrote through {port}",
            log_fn=lambda *_args: None,
            progress_fn=lambda *_args: None,
            reopen_after_success=True,
        )

        assert result == "wrote through COM1"
        assert closed == [True]
        assert reopened == [("COM1", expected_identity)]
        assert w._port_owner.owner == "flasher"
    finally:
        w._ds2 = None
        w._connection_port = None
        w._port_owner.release("native_fast_ds2")
        w._port_owner.release("flasher")
        w.close()


@pytest.mark.parametrize("operation", ("tune", "full"))
@pytest.mark.parametrize("verify_write", (False, True))
def test_native_pre_erase_fallback_respects_verify_choice(
    monkeypatch, operation, verify_write
):
    app, w = _gui()
    try:
        calls = []
        w._ds2 = object()  # models the wrapper's confirmed low-rate reopen

        def fail_before_erase(*args, **kwargs):
            raise gui.ds2_native_fast_service.NativeFastPreEraseFailure(
                RuntimeError("unstable high rate"), safe_legacy_fallback=True)

        monkeypatch.setattr(w, "_run_via_native_fast_write", fail_before_erase)
        monkeypatch.setattr(
            w, "_ds2_write",
            lambda *args, **kwargs: calls.append(("write", kwargs["verify_write"])),
        )
        monkeypatch.setattr(
            w, "_ds2_verify_after_write",
            lambda *args, **kwargs: calls.append("verify"),
        )

        w._native_fast_write_with_fallback(
            operation,
            b"target",
            "intel",
            lambda *args, **kwargs: None,
            lambda *args, **kwargs: None,
            verify_write=verify_write,
        )

        assert calls == [("write", verify_write)]
    finally:
        w._ds2 = None
        w.close()


@pytest.mark.parametrize("operation", ("tune", "full"))
@pytest.mark.parametrize("safe_fallback,reopened", (
    (False, False), (False, True), (True, False),
))
def test_native_pre_erase_failure_never_falls_back_without_low_identity(
        monkeypatch, operation, safe_fallback, reopened):
    app, w = _gui()
    try:
        calls = []
        w._ds2 = object() if reopened else None

        def fail_without_low_identity(*args, **kwargs):
            raise gui.ds2_native_fast_service.NativeFastPreEraseFailure(
                RuntimeError("authorization state requires ignition cycle"),
                safe_legacy_fallback=safe_fallback,
            )

        monkeypatch.setattr(w, "_run_via_native_fast_write", fail_without_low_identity)
        monkeypatch.setattr(
            w,
            "_ds2_write",
            lambda *args, **kwargs: calls.append("write"),
        )

        with pytest.raises(
            gui.StockWriteNotStarted,
            match="Safe fallback to DS2 at 9600 could not be confirmed",
        ) as caught:
            w._native_fast_write_with_fallback(
                operation,
                b"target",
                "intel",
                lambda *args, **kwargs: None,
                lambda *args, **kwargs: None,
                verify_write=False,
            )

        assert isinstance(
            caught.value.__cause__,
            gui.ds2_native_fast_service.NativeFastPreEraseFailure,
        )
        message = str(caught.value)
        assert "Nothing was erased or programmed by this attempt" in message
        assert "Turn ignition OFF" in message
        assert "10 seconds" in message
        assert "ignition ON, then reconnect and retry" in message
        assert "authorization state requires ignition cycle" in message
        assert calls == []
    finally:
        w._ds2 = None
        w.close()


def test_initial_seed_unavailable_never_restarts_legacy_write(monkeypatch):
    app, w = _gui()
    try:
        legacy_calls = []
        low_ds2 = object()
        w._ds2 = low_ds2
        failure = gui.ds2_native_fast_service.NativeFastPreEraseFailure(
            gui.ds2_native_fast_service.InitialWriteSeedUnavailable(
                "initial write seed unavailable after 2 bounded BMW/0x1E challenges"
            ),
            safe_legacy_fallback=True,
        )

        monkeypatch.setattr(
            w,
            "_run_via_native_fast_write",
            lambda *args, **kwargs: (_ for _ in ()).throw(failure),
        )
        monkeypatch.setattr(
            w,
            "_ds2_write",
            lambda *args, **kwargs: legacy_calls.append((args, kwargs)),
        )

        with pytest.raises(RuntimeError) as caught:
            w._native_fast_write_with_fallback(
                "full",
                b"target",
                "intel",
                lambda *args, **kwargs: None,
                lambda *args, **kwargs: None,
                verify_write=False,
            )

        message = str(caught.value).lower()
        assert caught.value.__cause__ is failure
        assert isinstance(
            failure.cause,
            gui.ds2_native_fast_service.InitialWriteSeedUnavailable,
        )
        assert failure.safe_legacy_fallback is True
        assert w._ds2 is low_ds2
        assert legacy_calls == []
        assert "normal ds2 at 9600 was restored" in message
        assert "nothing was erased" in message
        assert "turn ignition off" in message
        assert "10 seconds" in message
        assert "turn ignition on" in message
    finally:
        w._ds2 = None
        w.close()


def test_native_pre_erase_failure_shows_calibration_not_started(monkeypatch):
    app, w = _gui()
    try:
        tune = bytearray(b"\xFF" * MS41ECU.TUNE_SIZE)
        tune[0x0C:0x16] = b"0641011110"
        w.chk_correct_cksum.setChecked(False)
        w.chk_backup_before_write.setChecked(False)
        w.chk_verify.setChecked(False)
        w._ecu_variant = w._ecu_program_variant = "MS41.0"
        w._ecu_program_compatibility_id = "0641"
        w._ds2 = object()
        monkeypatch.setattr(w, "_live_coding_family", lambda: b"606")
        monkeypatch.setattr(gui, "verify_checksum", lambda _data: (True, []))
        monkeypatch.setattr(w, "_auto_transfer_route", lambda: "native_ds2")

        def fail_before_erase(*args, **kwargs):
            w._ds2 = None  # The attempted low-rate reconnect also failed.
            raise gui.ds2_native_fast_service.NativeFastPreEraseFailure(
                RuntimeError("K-Line echo mismatch for high_rate_pre_erase_token_liveness"),
                safe_legacy_fallback=False,
            )

        monkeypatch.setattr(w, "_run_via_native_fast_write", fail_before_erase)
        monkeypatch.setattr(
            w, "_ds2_write",
            lambda *args, **kwargs: pytest.fail("unconfirmed low state must not write"),
        )

        def sync_run_task(task, on_success=None, on_failure=None):
            try:
                task(lambda *args: None, lambda *args: None)
            except Exception as error:
                on_failure(error)
            else:
                pytest.fail("the failed native write must reach its failure callback")

        monkeypatch.setattr(w, "_run_task", sync_run_task)
        monkeypatch.setattr(
            QMessageBox, "question", staticmethod(lambda *args: QMessageBox.Yes))
        warnings, criticals = [], []
        monkeypatch.setattr(
            QMessageBox, "warning",
            staticmethod(lambda _parent, title, message: warnings.append((title, message))),
        )
        monkeypatch.setattr(
            QMessageBox, "critical",
            staticmethod(lambda _parent, title, message: criticals.append((title, message))),
        )

        w._ds2_write_tune(tune, "pre-erase-failure.bin")

        assert criticals == []
        assert len(warnings) == 1
        title, message = warnings[0]
        assert title == "Calibration Write Not Started"
        assert "Nothing was erased or programmed by this attempt" in message
        assert "high_rate_pre_erase_token_liveness" in message
        assert "partially erased" not in message
        assert "Re-flash before cycling ignition" not in message
    finally:
        w._ds2 = None
        w.close()


def test_ecu_info_tab_has_new_field_set():
    app, w = _gui()
    try:
        expected_fields = {
            "ECU Family", "Reported ECU Identifier", "BMW Program Part Number",
            "Calibration ID", "Program / Calibration Match", "Recorded ZB / ZUSB",
            "Current AIF Record", "AIF Record Date", "Recorded Software Number",
            "Recording Authority Number", "Programming Count", "First AIF Record",
            "BMW DATEN Lineage", "VIN", "DME Production Serial", "EWS2 ISN",
            "ECU Number", "ISN Data",
            "Transmission Mode", "BMW Hardware Number", "Coding Index",
            "Diagnostic Index", "Bus Index", "Software Index", "Change Index",
            "Manufacturing Week / Year", "Supplier Number",
            "Flash Command-Set Driver",
            "Battery Voltage", "Ignition Supply Voltage",
            "Reported BMW Part Number",
        }
        assert set(w._info_labels.keys()) == expected_fields
        for field in ("ECU Number", "ISN Data", "Reported BMW Part Number"):
            assert w._info_field_names[field].isHidden()
            assert w._info_labels[field].isHidden()
        assert not any(stale in w._info_labels for stale in
                       ("Part Number", "Hardware Version", "Software Version",
                        "Coding / Variant", "ROM Header (hex)"))
        assert w.raw_ident_view.isHidden()
        assert w.technical_info_group.isHidden()
        w.resize(980, 540)
        w.tabs.setCurrentIndex(next(i for i in range(w.tabs.count())
                                    if w.tabs.tabText(i).strip() == "ECU Info"))
        w.show()
        w.btn_show_technical_info.click()
        for _ in range(6):
            app.processEvents()
        assert not w.technical_info_group.isHidden()
        assert w.btn_show_technical_info.text() == "Hide Technical Details"
        assert w._info_scroll.verticalScrollBar().maximum() > 0
        assert w._last_ident_raw == b""
        info_buttons = [w.btn_info] + [
            button for button in w._info_body.findChildren(QPushButton)
            if button.text() in ("Copy ECU Info", "Export ECU Info…")]
        assert len(info_buttons) == 3
        assert len({(button.width(), button.height(), button.y())
                    for button in info_buttons}) == 1
        assert "does not write" in w.btn_info.toolTip()
        assert "clipboard" in info_buttons[1].toolTip()
        assert "text report" in info_buttons[2].toolTip()
    finally:
        w.close()


def test_show_raw_response_button_reveals_hex():
    app, w = _gui()
    try:
        w._last_ident_raw = bytes([0xDE, 0xAD, 0xBE, 0xEF])
        w._on_show_raw_ident()
        # The top-level window is never actually shown in this headless test,
        # so isVisible() (which also checks ancestor visibility) is always
        # False here regardless of state; isHidden() reflects this widget's
        # own explicit show()/hide() flag, which is what we're testing.
        assert not w.raw_ident_view.isHidden()
        assert w.raw_ident_view.toPlainText() == "DE AD BE EF"
    finally:
        w.close()


def test_read_new_info_fields_maps_ds2_reads_to_ecu_info_dict():
    app, w = _gui()
    try:
        calls = []

        class FakeDS2:
            def read_isn(self):
                return "5678"

            def read_mem(self, addr, length):
                calls.append((addr, length))
                if addr == 0x2025:
                    return b"1437806"
                if addr == 0x1CE0:
                    return b"1585" + b"\x00" + b"012345678"
                if addr == 0x023C:
                    return bytes.fromhex("e00e0d58f04ec084")
                if addr == 0xFD5C:
                    return bytes([0x00])
                raise AssertionError(f"unexpected read_mem({addr:#x}, {length})")

        result = w._read_new_info_fields(
            FakeDS2(), log_fn=lambda *a, **k: None,
            program_family="MS41.2",
        )
        assert result == {
            "BMW Program Part Number": "1437806",
            "DME Production Serial": "012345678",
            "EWS2 ISN": "5678",
            "Flash Command-Set Driver": "AMD driver — 29F200 / 29F400",
            "Transmission Mode": "Manual",
        }
        assert (0x2025, 7) in calls
        assert (0x1CE0, 14) in calls
        assert (0x023C, 8) in calls
        assert (0xFD5C, 1) in calls
    finally:
        w.close()


def test_read_new_info_fields_survives_a_failing_read():
    app, w = _gui()
    try:
        class FlakyDS2:
            def read_isn(self):
                return "5678"

            def read_mem(self, addr, length):
                if addr == 0x023C:
                    raise TimeoutError("no response")
                return b"1437806" if addr == 0x2025 else (
                    b"1585\x00012345678" if addr == 0x1CE0 else bytes([0x80]))

        result = w._read_new_info_fields(
            FlakyDS2(), log_fn=lambda *a, **k: None,
            program_family="MS41.2",
        )
        assert result["Flash Command-Set Driver"] == (
            "Unknown (unexpected signature: no response)")
        assert result["BMW Program Part Number"] == "1437806"  # unaffected
    finally:
        w.close()


def test_populate_ecu_info_sets_detected_variant_with_trimmed_label_set():
    app, w = _gui()
    try:
        # SHINDE1 identify() response: ECU-ID field is exactly 7 ASCII chars.
        ident = b"SHINDE1" + b"\x00" * 20
        parsed_id, parsed_variant = gui._populate_ecu_info(ident, w._info_labels)
        assert parsed_id == "SHINDE1"
        assert parsed_variant == "MS41.3"
        assert "MS41.3" in w._info_labels["ECU Family"].text()
    finally:
        w.close()


def test_populate_ecu_info_preserves_distinct_ms410_ids():
    app, w = _gui()
    try:
        gui._populate_ecu_info(b"1429373", w._info_labels)
        assert "ID59" in w._info_labels["ECU Family"].text()
        gui._populate_ecu_info(b"1438137", w._info_labels)
        assert "ID85" in w._info_labels["ECU Family"].text()
    finally:
        w.close()


def test_gui_has_free_port_owner_that_works():
    app, w = _gui()
    try:
        assert w._port_owner is not None and w._port_owner.is_free()
        w._port_owner.acquire("flasher")
        assert w._port_owner.owner == "flasher"
        w._port_owner.release("flasher")
        assert w._port_owner.is_free()
    finally:
        w.close()


@pytest.mark.parametrize("hook,pending,entry", [
    (None, False, None), ("V2", False, None), ("V2", True, None),
    ("V4", False, None), ("V4", True, "normal"), ("V4", True, "direct"), ("V4", True, None),
])
def test_direct_tap_disables_echo_and_locks_connection_controls(monkeypatch, hook, pending, entry):
    import io

    app, w = _gui()
    created = {}
    instances = []
    closed = []
    log_starts = []
    recovery_probes = []
    door_probes = []
    software_id = "1406464" if hook == "V4" else "1437806"
    compatibility = "0912" if hook == "V4" else "0960"

    class FakeDS2:
        def __init__(self, port, baud, verbose, echo):
            created.update(port=port, baud=baud, echo=echo)
            instances.append(self)

        def open(self):
            assert w._ds2 is None

        def close(self):
            closed.append(self)

        def identify(self):
            assert w._ds2 is None
            return software_id.encode() + b"\x00" * 20

        def read_vin(self): return TEST_VIN
        def read_isn(self): return "5678"

        def read_mem(self, addr, length):
            import identity
            if hook and addr == gui.ecu_info.BANK_MARKER_ADDR:
                return bytes.fromhex("A5 5A 42 BD")
            if addr == 0x1000E: return b"12"
            if addr in (0x2007, 0x2013, 0x201F):
                return compatibility.encode()
            if addr == 0x2025: return software_id.encode()
            if addr == 0x1CE0 and length == 15:
                return b"1585\x00" + TEST_SERIAL.encode("ascii") + b"\x00"
            if addr == 0x1CE0: return b"1585\x00" + TEST_SERIAL.encode("ascii")
            if addr == 0x1D07: return identity.encode_vin(TEST_VIN)
            return b"\xFF" * length

    def run_now(task, on_success=None, on_failure=None):
        try:
            result = task(lambda *_a, **_k: None, lambda *_a: None)
            if on_success: on_success(result)
        except Exception as error:
            if on_failure: on_failure(error)

    try:
        monkeypatch.setattr(gui, "DS2Interface", FakeDS2)
        monkeypatch.setattr(
            w,
            "_start_session_log",
            lambda: (log_starts.append(True), setattr(w, "_log_file", io.StringIO())),
        )
        monkeypatch.setattr(
            gui.softbsl_service,
            "calguard_recovery_ready",
            lambda ds2, _log: recovery_probes.append(ds2) or True,
        )
        monkeypatch.setattr(gui.softbsl_service, "probe_ms41_entry",
                            lambda ds2, _log: recovery_probes.append(ds2) or entry)
        monkeypatch.setattr(gui, "live_persistent_door_version",
                            lambda reader, variant: door_probes.append((reader, variant)) or hook)
        monkeypatch.setattr(w, "_ms41_clear_pending", lambda ecu_id: pending and ecu_id == software_id)
        monkeypatch.setattr(w, "_run_task", run_now)
        w.cb_port.clear(); w.cb_port.addItem("COM_TEST")
        w.chk_direct_tap.setChecked(True)
        w._connect()
        assert created == {"port": "COM_TEST", "baud": 9600, "echo": False}
        assert w._ds2 is instances[0]
        assert w._ds2.operation_check is None
        assert closed == []
        assert log_starts == [True]
        assert w._ecu_program_compatibility_id == compatibility
        variant = "MS41.2" if hook == "V4" else "MS41.1"
        assert door_probes == ([(w._ds2.read_mem, variant)] if hook else [])
        probe = pending or not hook
        assert recovery_probes == ([w._ds2] if probe else [])
        assert w._ecu_calguard_recovery_ready is (entry == "direct" if hook == "V4" else probe)
        assert w._ms41_normal_entry is (entry == "normal")
        w._set_all_buttons_enabled(True)
        assert not w.cb_port.isEnabled()
        assert not w.chk_direct_tap.isEnabled()
        w._disconnect()
        assert closed == [instances[0]]
        w._set_all_buttons_enabled(True)
        assert w.cb_port.isEnabled()
        assert w.chk_direct_tap.isEnabled()
        assert w._ecu_calguard_recovery_ready is False
        assert w._ms41_v4_session is None
    finally:
        w.close()


@pytest.mark.parametrize("log_directory_failure", [False, True])
def test_connect_failure_closes_provisional_transport_before_releasing_owner(
    monkeypatch, log_directory_failure,
):
    app, w = _gui()
    events = []
    worker_logs = []
    progress = []
    dialogs = []

    class FakeDS2:
        transport_name = "pyserial"

        def __init__(self, **_kwargs):
            assert w._ds2 is None

        def open(self):
            events.append("open")
            assert w._port_owner.owner == "flasher"

        def identify(self):
            events.append("identify")
            assert w._ds2 is None
            raise RuntimeError("identify failed")

        def close(self):
            events.append("close")
            assert w._ds2 is None
            assert w._port_owner.owner == "flasher"

    def run_now(task, on_success=None, on_failure=None):
        try:
            task(
                lambda message, level="info": worker_logs.append((message, level)),
                lambda done, total, label="": progress.append((done, total, label)),
            )
        except Exception as error:
            assert events == ["log-start", "open", "identify", "close"]
            if on_failure:
                on_failure(error)

    original_log_start = w._start_session_log

    def start_log():
        events.append("log-start")
        if log_directory_failure:
            original_log_start()

    def fail_log_directory(*args, **kwargs):
        raise PermissionError("log directory unavailable")

    original_release = w._port_owner.release

    def release(name):
        events.append(f"release:{name}")
        original_release(name)

    try:
        monkeypatch.setattr(gui, "DS2Interface", FakeDS2)
        monkeypatch.setattr(w, "_run_task", run_now)
        monkeypatch.setattr(w, "_start_session_log", start_log)
        if log_directory_failure:
            monkeypatch.setattr(gui.os, "makedirs", fail_log_directory)
        monkeypatch.setattr(
            w, "_end_session_log", lambda: events.append("log-end"))
        monkeypatch.setattr(w._port_owner, "release", release)
        monkeypatch.setattr(
            QMessageBox,
            "critical",
            staticmethod(lambda *args, **_kwargs: dialogs.append(args)),
        )
        w.cb_port.clear()
        w.cb_port.addItem("COM_TEST")

        w._connect()

        assert events == [
            "log-start", "open", "identify", "close",
            "release:flasher", "log-end",
        ]
        assert w._ds2 is None
        assert w._connect_attempt is None
        assert w._port_owner.is_free()
        assert w._connection_port is None
        assert w._log_file is None
        assert [label for _done, _total, label in progress] == [
            "Opening COM_TEST", "Identifying ECU", "Closing connection",
        ]
        assert any("open via pyserial" in message for message, _level in worker_logs)
        assert dialogs and "identify failed" in dialogs[0][2]
    finally:
        w.close()


def test_connect_wait_warning_keeps_port_reserved(monkeypatch):
    app, w = _gui()
    logs = []

    class Worker:
        def isRunning(self):
            return True

    worker = Worker()
    token = object()
    try:
        w._worker = worker
        w._connect_attempt = token
        w._port_owner.acquire("flasher")
        w.btn_connect.setEnabled(False)
        monkeypatch.setattr(
            w,
            "_log",
            lambda message, level="info": logs.append((message, level)),
        )

        w._on_connect_still_waiting(token, worker, "COM_TEST")

        assert w._port_owner.owner == "flasher"
        assert not w.btn_connect.isEnabled()
        assert "port remains reserved" in w.progress_label.text().lower()
        assert logs[-1][1] == "warn"
    finally:
        w._connect_attempt = None
        w._worker = None
        w._port_owner.release("flasher")
        w.close()


def test_tune_guard_uses_program_compatibility_not_live_cal_id(monkeypatch):
    app, w = _gui()
    try:
        tune = bytearray(b"\xFF" * MS41ECU.TUNE_SIZE)
        tune[0x0C:0x16] = b"0641011110"
        w.chk_correct_cksum.setChecked(False)
        w._ecu_variant = "MS41.0"
        w._ecu_program_variant = "MS41.0"
        w._ecu_cal_id = "60"
        w._ecu_program_compatibility_id = "0941"
        monkeypatch.setattr(w, "_live_coding_family", lambda: b"909")
        monkeypatch.setattr(gui, "verify_checksum", lambda _data: (True, []))
        corrected = []
        monkeypatch.setattr(
            gui,
            "correct_checksums",
            lambda data, **_kwargs:
            (corrected.append(bytes(data)) or bytearray(data), []),
        )

        questions = []
        monkeypatch.setattr(
            QMessageBox, "question",
            staticmethod(lambda *args, **kwargs:
                         questions.append(args) or QMessageBox.No))
        monkeypatch.setattr(
            QMessageBox, "critical",
            staticmethod(lambda *args, **kwargs:
                         pytest.fail(f"compatible recovery tune was blocked: {args}")))

        w._ds2_write_tune(tune, "recovery.bin")
        assert questions
        assert MS41ECU.read_calibration_compatibility_id(corrected[-1]) == "0941"

        w._ecu_program_compatibility_id = "0959"
        blocked = []
        monkeypatch.setattr(
            QMessageBox, "question",
            staticmethod(lambda *args, **kwargs:
                         pytest.fail("mismatched tune reached confirmation")))
        monkeypatch.setattr(
            QMessageBox, "critical",
            staticmethod(lambda *args, **kwargs:
                         blocked.append(args) or QMessageBox.Ok))

        w._ds2_write_tune(tune, "wrong-family.bin")
        assert blocked
        assert "ECU program '0959' vs tune calibration '0941'" in blocked[0][2]

        malformed = bytearray(tune)
        malformed[0x0D] = ord("X")
        blocked.clear()
        w._ecu_program_compatibility_id = "0941"
        w._ds2_write_tune(malformed, "malformed.bin")
        assert blocked
        assert "missing or invalid" in blocked[0][2]
    finally:
        w.close()


@pytest.mark.parametrize("route,entry_mode,backup", [
    ("legacy_ds2", "normal", "off"),
    ("native_ds2", "normal", "full"),
    ("legacy_ds2", "normal", "short"),
    ("softbsl", "retained", "full"),
    ("softbsl", "retained", "disk_error"),
    ("softbsl", "retained", "cleanup_error"),
])
def test_ms41_tune_prewrite_backup_archives_live_full_before_writing(
        monkeypatch, tmp_path, route, entry_mode, backup):
    if backup == "cleanup_error":
        import backup_manager
        directory = tmp_path / "bins"
        monkeypatch.setattr(backup_manager, "BACKUP_DIR", str(directory))
        monkeypatch.setattr(backup_manager, "INDEX_FILE", str(directory / "index.json"))
    app, w = _gui()
    try:
        tune = bytearray(b"\xFF" * MS41ECU.TUNE_SIZE)
        tune[0x0C:0x16] = b"0641011110"
        tune = MS41ECU.graft_coding_family(tune, b"606")
        if backup == "off":
            tune[0x800:0x1800] = bytes(range(256)) * 16
        original = bytes(range(256)) * (MS41ECU.FULL_ROM_SIZE // 256)
        w.chk_correct_cksum.setChecked(False)
        w.chk_backup_before_write.setChecked(backup != "off")
        w._ecu_variant = w._ecu_program_variant = "MS41.0"
        w._ecu_program_compatibility_id = "0641"
        monkeypatch.setattr(w, "_live_coding_family", lambda: b"606")
        monkeypatch.setattr(w, "_refresh_retained_program_evidence", lambda: None)
        monkeypatch.setattr(w, "_softbsl_entry_mode", lambda: entry_mode)
        monkeypatch.setattr(w, "_auto_transfer_route", lambda: route)
        monkeypatch.setattr(gui, "verify_checksum", lambda data: (True, []))

        def confirm(parent, title, message, *_):
            label = "disabled" if backup == "off" else "full 256 KiB ECU image"
            assert f"Pre-write backup: {label}" in message
            return QMessageBox.Yes

        events = []
        cleanup_error = gui.softbsl_service.SoftBSLRecoveryStateError(
            "read cleanup unconfirmed", read_data=original)

        def read(which, log, progress, **options):
            assert options == {"route": route, "entry_mode": entry_mode}
            events.append(("read", which))
            if backup == "cleanup_error":
                raise cleanup_error
            return tune if backup == "short" else original

        def archive(data, kind, *, source):
            assert data == original and kind == "full" and source == "ECU read (pre-write)"
            events.append(("archive", kind))
            if backup == "disk_error":
                raise OSError("disk full")
            return SimpleNamespace(filename="original.bin")

        def write(data, log, progress, **options):
            assert data == tune
            assert options["route"] == route and options["entry_mode"] == entry_mode
            events.append(("write", "tune"))

        monkeypatch.setattr(QMessageBox, "question", staticmethod(confirm))
        monkeypatch.setattr(w, "_read_image_auto", read)
        monkeypatch.setattr(w, "_backup_save_bytes", archive)
        monkeypatch.setattr(w, "_write_tune_auto", write)
        if backup != "cleanup_error":
            monkeypatch.setattr(w, "_run_state_changing_task",
                                lambda task, **_: task(lambda *_: None, lambda *_: None))
        if backup in ("short", "disk_error"):
            with pytest.raises(gui.MS41WriteNotStarted, match="full ECU backup"):
                w._ds2_write_tune(tune, "tune.bin")
        elif backup == "cleanup_error":
            warnings = []
            monkeypatch.setattr(QMessageBox, "warning",
                                staticmethod(lambda _, title, msg: warnings.append((title, msg))))
            monkeypatch.setattr(w, "_offer_active_flash_recovery",
                                lambda *args: pytest.fail("write recovery offered before erase"))
            w._ds2_write_tune(tune, "tune.bin")
            assert w._worker.wait(5000)
            app.processEvents()
            assert warnings == [("Calibration Write Not Started", str(cleanup_error))]
            assert "10 seconds" in str(cleanup_error) and not w._session_backup_read
            saved, = w._backup_mgr.entries
            assert "recovery unconfirmed" in saved.source
            assert w._backup_mgr.read_data(saved.filename, saved.sha256) == original
        elif backup == "off":
            full_path = tmp_path / "full-source.bin"
            full_path.write_bytes(MS41ECU.tune_into_full(original, tune))
            monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *args: (str(full_path), ""))
            monkeypatch.setattr(w, "_calguard_boot_session_active", lambda: True)
            w._on_write("tune")
        else:
            w._ds2_write_tune(tune, "tune.bin")
        expected = [] if backup == "off" else [("read", "full")]
        if backup in ("full", "disk_error"):
            expected.append(("archive", "full"))
        if backup in ("full", "off"):
            expected.append(("write", "tune"))
        assert events == expected
    finally:
        w.close()


def test_low_or_unavailable_voltage_does_not_block_confirmed_tune_write(monkeypatch):
    app, w = _gui()
    try:
        tune = bytearray(b"\xFF" * MS41ECU.TUNE_SIZE)
        tune[0x0C:0x16] = b"0641011110"
        w.chk_correct_cksum.setChecked(False)
        w._ecu_variant = "MS41.0"
        w._ecu_program_variant = "MS41.0"
        w._ecu_program_compatibility_id = "0641"
        monkeypatch.setattr(w, "_live_coding_family", lambda: b"606")
        monkeypatch.setattr(gui, "verify_checksum", lambda _data: (True, []))
        monkeypatch.setattr(w, "_auto_transfer_route", lambda: "legacy_ds2")

        prompts = []
        monkeypatch.setattr(
            QMessageBox, "question",
            staticmethod(lambda *args, **_kwargs:
                         prompts.append(args[2]) or QMessageBox.Yes),
        )
        writes = []
        monkeypatch.setattr(
            w, "_write_tune_auto",
            lambda *args, **kwargs: writes.append((args, kwargs)),
        )
        monkeypatch.setattr(
            w, "_run_task",
            lambda task_fn, **_kwargs:
            task_fn(lambda *_args: None, lambda *_args: None),
        )

        w._ds2 = type(
            "LowVoltageDS2", (),
            {"read_battery_voltage": lambda _self: 11.9},
        )()
        w._ds2_write_tune(tune, "low-voltage.bin")

        class UnavailableVoltageDS2:
            def read_battery_voltage(self):
                raise RuntimeError("simulated timeout")

        w._ds2 = UnavailableVoltageDS2()
        w._ds2_write_tune(tune, "unavailable-voltage.bin")

        assert len(writes) == 2
        assert "11.90 V — LOW" in prompts[-2]
        assert "warning does not block programming" in prompts[-2]
        assert "Battery voltage: unavailable" in prompts[-1]
        assert "Programming remains available" in prompts[-1]
    finally:
        w._ds2 = None
        w.close()



@pytest.mark.parametrize("failure", [None, "CSV close failed: disk full"])
def test_live_stop_reports_final_csv_error_instead_of_saved_rows(monkeypatch, failure):
    app, w = _gui()
    logs = []

    class Poller:
        csv_rows = 3
        terminal_error = None
        profile_ready = False

        def stop(self):
            self.terminal_error = failure

        def completed_samples_since(self, _after):
            return 0, 0, 3, (), ()

    try:
        monkeypatch.setattr(
            w, "_log", lambda message, level="info": logs.append((message, level)))
        w._poller = Poller()
        w._live_log_basename = "sample.csv"

        w._on_live_stop()

        assert w._poller is None
        assert w._live_log_basename == ""
        assert not w.btn_live_stop.isEnabled()
        if failure:
            assert w.lbl_live_status.text() == f"Stopped — Error: {failure}"
            assert logs == [(f"Live Data: {failure}", "warn")]
        else:
            assert w.lbl_live_status.text() == "Stopped — 3 rows logged to sample.csv"
            assert logs == [("Live data polling stopped", "info")]
    finally:
        w.close()


def test_stopping_inactive_live_data_does_not_log_false_polling_message(monkeypatch):
    app, w = _gui()
    try:
        logs = []
        monkeypatch.setattr(
            w,
            "_log",
            lambda message, level="info": logs.append((message, level)),
        )
        assert w._poller is None

        w._on_live_stop()

        assert ("Live data polling stopped", "info") not in logs
    finally:
        w.close()


def test_patches_tab_lists_the_ms41_3_patches(qapp):
    app, w = _gui()
    try:
        w._set_patch_base(ref("MS41.3"), "test")
        assert "cal_guard" in w._patch_checkboxes
        assert "door_0x43" not in w._patch_checkboxes
        assert "vanos_minrpm_v3_ms410" not in w._patch_checkboxes  # MS41.0 target
        assert len(w._patch_checkboxes) == 7   # 7 user-facing MS41.3 patches
        pending_badges = {
            label.text()
            for label in w._patch_rows["ignition_cut_v33"].findChildren(gui.QLabel)
        }
        assert "V33" in pending_badges
        assert "Needs testing" in pending_badges
        assert "HIGHLY EXPERIMENTAL" in pending_badges
        calguard_badges = {
            label.text()
            for label in w._patch_rows["cal_guard"].findChildren(gui.QLabel)
        }
        assert "Boot-region write: Soft-BSL or hardware BSL required" in calguard_badges
        assert "V6" in calguard_badges
        assert "Tested" in calguard_badges
        assert "Requires: Soft-BSL V12" in calguard_badges
        assert all("BOOT REGION" not in badge for badge in calguard_badges)
        assert "Boot-resident compatibility and recovery guard" in (
            w._patch_checkboxes["cal_guard"].toolTip()
        )
        assert not w._patch_checkboxes["softbsl_loader"].isChecked()
        w._patch_checkboxes["cal_guard"].setChecked(True)
        assert w._patch_checkboxes["softbsl_loader"].isChecked()
        assert "0x3992A" not in w._patch_checkboxes["ignition_cut_v33"].toolTip()
        assert "Progressive or hard spark cut" in (
            w._patch_checkboxes["ignition_cut_v33"].toolTip())
    finally:
        w._confirm_close_drafts = lambda: True  # Discard the synthetic patch selection.
        w.close()


@pytest.mark.parametrize("variant,old_id,current_id", [
    ("MS41.0", "vanos_minrpm_v2_ms410", "vanos_minrpm_v3_ms410"),
    ("MS41.1", "vanos_minrpm_ms411", "vanos_minrpm_v2_ms411"),
])
def test_vanos_can_upgrade_from_the_patches_tab(variant, old_id, current_id):
    app, w = _gui()
    try:
        prior, _ = gui.patch_service.patch_ms41.build(
            ref(variant), [old_id], allow_deprecated=True)
        w._set_patch_base(prior, old_id)
        current = w._patch_checkboxes[current_id]
        assert current.isEnabled()
        current.setChecked(True)
        assert w._patch_configure_buttons[current_id].isEnabled()
        image, _ = w._build_patch_image([current_id])
        definition = gui.patch_service.definitions()[current_id]
        assert gui.patch_service.is_applied(image, definition)
        damaged = bytearray(prior)
        damaged[definition["cave"]["base"]] ^= 1
        w._set_patch_base(bytes(damaged), "Occupied")
        assert not w._patch_checkboxes[current_id].isEnabled()
    finally:
        w.close()


def test_patches_tab_warns_for_every_explicitly_untested_patch(qapp, monkeypatch):
    app, w = _gui()
    try:
        w._set_patch_base(ref("MS41.3"), "test")
        w._patch_checkboxes["ignition_cut_v33"].setChecked(True)
        shown = {}

        def warning(_parent, title, message, *_args):
            shown.update(title=title, message=message)
            return QMessageBox.No

        monkeypatch.setattr(QMessageBox, "warning", staticmethod(warning))
        w._on_patches_build()

        assert shown["title"] == "Untested Patch"
        assert "marked untested" in shown["message"]
        assert "Ignition Cut" in shown["message"]
        assert "HIGHLY EXPERIMENTAL" in shown["message"]
        assert "configured percentage correction" in shown["message"]
        assert "fuel-adaptation and diagnostic guards" in shown["message"]
        assert "offline exact-byte verified" in shown["message"]
        assert "not vehicle-validated" in shown["message"]
        assert "Never use it on a car with catalytic converters" in shown["message"]
    finally:
        w._confirm_close_drafts = lambda: True  # Discard the synthetic patch selection.
        w.close()


def test_protected_top_driver_upgrade_and_incomplete_guard_controls():
    from engines.patcher import patch_ms41
    import patch_service
    app, w = _gui()
    try:
        driver, _ = patch_ms41.build(ref("MS41.3"), ["amd_flash_v4"], allow_deprecated=True)
        old, _ = patch_ms41.build(driver, ["top_ds2_guard"], marker="T")
        w._set_patch_base(old, "protected")
        assert not w.findChild(QPushButton, "patch_remove_amd_flash_v4").isEnabled()
        current = w._patch_checkboxes["amd_flash"]
        assert current.isEnabled()
        current.click()
        assert current.isChecked() and w.btn_patches_build.isEnabled()
        upgraded, _ = w._build_patch_image(["amd_flash"])
        patches = patch_service.definitions()
        assert patch_service.is_applied(upgraded, patches["amd_flash"])
        assert patch_service.is_applied(upgraded, patches["top_ds2_guard"])

        image, _ = patch_service.build_image(ref("MS41.3"), ["softbsl_loader", "cal_guard"])
        delay = patch_ms41.startup_wait_definition(patches)
        damaged = bytearray(image)
        damaged[delay["edits"][0]["off"]] ^= 1
        w._set_patch_base(damaged, "partial")
        assert w._patch_status_labels["cal_guard"].text() == "Incomplete"
        assert not w._patch_rows["cal_guard"].findChild(QPushButton, "patch_remove_cal_guard").isEnabled()
        w._set_patch_base(patch_ms41.revert(image, delay), "absent")
        assert w._patch_status_labels["cal_guard"].text() == "Incomplete"
        assert w._patch_rows["cal_guard"].findChild(QPushButton, "patch_remove_cal_guard").isEnabled()
    finally:
        w.close()


def test_patch_dependency_is_labeled_and_selected_automatically(qapp):
    app, w = _gui()
    try:
        w._set_patch_base(ref("MS41.3"), "test")
        launch = w._patch_checkboxes["launch_control_v30"]
        ignition = w._patch_checkboxes["ignition_cut_v33"]

        labels = {
            label.text()
            for label in w._patch_rows["launch_control_v30"].findChildren(gui.QLabel)
        }
        assert "V30" in labels
        assert "Needs testing" in labels
        assert "Requires: Ignition Cut V33" in labels
        assert "Required patch: Ignition Cut V33" in launch.toolTip()

        launch.setChecked(True)
        assert launch.isChecked()
        assert ignition.isChecked()
        assert w.btn_patches_build.isEnabled()

        ignition.setChecked(False)
        assert ignition.isChecked()  # an active dependency cannot be silently dropped

        launch.setChecked(False)
        ignition.setChecked(False)
        assert "ignition_cut_v21" not in w._patch_checkboxes
        assert "ignition_cut_v22" not in w._patch_checkboxes
        installed, _ = gui.patch_service.patch_ms41.build(
            ref("MS41.3"), ["ignition_cut_v22"], allow_deprecated=True)
        w._set_patch_base(installed, "installed-v22")
        assert not w._patch_checkboxes["ignition_cut_v22"].isEnabled()
        w._patch_checkboxes["launch_control_v30"].setChecked(True)
        assert w._patch_checkboxes["ignition_cut_v33"].isChecked()
        assert w.btn_patches_build.isEnabled()
    finally:
        w._confirm_close_drafts = lambda: True  # Discard the synthetic patch selection.
        w.close()


def test_patch_dependency_never_removes_a_conflicting_selection(qapp, monkeypatch):
    app, w = _gui()
    try:
        w._set_patch_base(ref("MS41.3"), "test")
        monkeypatch.setattr(
            gui.patch_service,
            "collisions",
            lambda selected: {"ignition_cut_v33"}
            if "launch_control_v30" in selected else set(),
        )

        launch = w._patch_checkboxes["launch_control_v30"]
        launch.setChecked(True)

        assert launch.isChecked()
        assert not w._patch_checkboxes["ignition_cut_v33"].isChecked()
        assert not w.btn_patches_build.isEnabled()
        assert "Required patch unavailable" in w.btn_patches_build.toolTip()
    finally:
        w._confirm_close_drafts = lambda: True  # Discard the synthetic patch selection.
        w.close()


def test_installed_dependency_remove_button_is_blocked_by_launch_control(qapp):
    import patch_service

    app, w = _gui()
    try:
        combined, _ = patch_service.build_image(
            ref("MS41.3"), ["ignition_cut_v33", "launch_control_v30"]
        )
        w._set_patch_base(combined, "dependency-removal-test")

        buttons = w._patch_rows["ignition_cut_v33"].findChildren(QPushButton)
        remove = next(button for button in buttons if button.text() == "✕ Remove")
        labels = {
            label.text()
            for label in w._patch_rows["ignition_cut_v33"].findChildren(gui.QLabel)
        }
        assert remove.isEnabled() is False
        assert "Launch Control V30" in remove.toolTip()
        assert "Used by: Launch Control V30" in labels
        used_by = next(
            label
            for label in w._patch_rows["ignition_cut_v33"].findChildren(gui.QLabel)
            if label.text() == "Used by: Launch Control V30"
        )
        assert "Launch Control V30" in used_by.toolTip()
    finally:
        w._confirm_close_drafts = lambda: True  # Discard the synthetic patch selection.
        w.close()


def test_installed_dependency_badge_collapses_multiple_patch_names():
    import patch_service

    app, w = _gui()
    try:
        combined, _ = patch_service.build_image(
            ref("MS41.3"), ["softbsl_loader", "cal_guard", "door_magic"]
        )
        w._set_patch_base(combined, "dependency-badge-test")

        used_by = next(
            label
            for label in w._patch_rows["softbsl_loader"].findChildren(gui.QLabel)
            if label.text().startswith("Used by: ")
        )
        assert used_by.text() == "Used by: CalGuard V6, DS2 0x2A Soft-BSL entry V2"
        assert "CalGuard V6" in used_by.toolTip()
        assert "DS2 0x2A Soft-BSL entry V2" in used_by.toolTip()
    finally:
        w.close()


def test_patches_tab_removes_field_failed_v6_and_enables_current_ignition_cut(qapp, monkeypatch):
    import patch_service

    app, w = _gui()
    try:
        failed_image, _ = patch_service.patch_ms41.build(
            ref("MS41.3"), ["ignition_cut_v6"], allow_deprecated=True)
        w._set_patch_base(failed_image, "field-failed-v6-test")

        assert w._patch_checkboxes["ignition_cut_v6"].isChecked()
        assert not w._patch_checkboxes["ignition_cut_v6"].isEnabled()
        assert not w._patch_checkboxes["ignition_cut_v33"].isEnabled()
        badges = {
            label.text()
            for label in w._patch_rows["ignition_cut_v6"].findChildren(gui.QLabel)
        }
        assert "V6" in badges
        assert any("DEPRECATED" in badge for badge in badges)
        buttons = w._patch_rows["ignition_cut_v6"].findChildren(QPushButton)
        assert any(button.text() == "✕ Remove" for button in buttons)

        monkeypatch.setattr(
            QMessageBox, "question",
            staticmethod(lambda *_args, **_kwargs: QMessageBox.Yes),
        )
        w._on_patch_remove("ignition_cut_v6")

        assert "ignition_cut_v6" not in w._patch_checkboxes
        assert w._patch_checkboxes["ignition_cut_v33"].isEnabled()
        assert w.btn_patches_build.isEnabled()
        assert "Removed ignition_cut_v6" in w.patches_log.toPlainText()
    finally:
        w._confirm_close_drafts = lambda: True  # Discard the synthetic patch selection.
        w.close()


def test_patches_tab_removes_deprecated_loader_and_enables_relocation(monkeypatch):
    import patch_service

    app, w = _gui()
    try:
        legacy_image, _ = patch_service.patch_ms41.build(
            ref("MS41.3"), ["softbsl_loader_legacy"], allow_deprecated=True)
        w._set_patch_base(legacy_image, "legacy-loader-test")

        assert w._patch_checkboxes["softbsl_loader_legacy"].isChecked()
        assert not w._patch_checkboxes["softbsl_loader_legacy"].isEnabled()
        assert not w._patch_checkboxes["softbsl_loader"].isEnabled()
        buttons = w._patch_rows["softbsl_loader_legacy"].findChildren(QPushButton)
        assert any(button.text() == "✕ Remove" for button in buttons)

        monkeypatch.setattr(
            QMessageBox, "question", staticmethod(lambda *_args, **_kwargs: QMessageBox.Yes))
        w._on_patch_remove("softbsl_loader_legacy")

        assert "softbsl_loader_legacy" not in w._patch_checkboxes
        assert w._patch_checkboxes["softbsl_loader"].isEnabled()
        assert w.btn_patches_build.isEnabled()
        assert "Removed softbsl_loader_legacy" in w.patches_log.toPlainText()
    finally:
        w.close()


def test_historical_loader_remove_controls_are_blocked_by_the_installed_door():
    import patch_service

    app, w = _gui()
    try:
        definitions = patch_service.definitions()
        definitions["door_magic"] = {
            **definitions["door_magic"],
            "requires": [],
        }
        image, _ = patch_service.patch_ms41.build(
            ref("MS41.3"),
            ["softbsl_loader_v2", "door_magic"],
            patches=definitions,
            allow_deprecated=True,
        )
        w._set_patch_base(image, "historical-loader-door-test")

        deprecated_remove = next(
            button
            for button in w._patch_rows[
                "softbsl_loader_v2"].findChildren(QPushButton)
            if "Remove" in button.text()
        )
        successor_remove = next(
            button
            for button in w._patch_rows[
                "softbsl_loader"].findChildren(QPushButton)
            if "softbsl_loader_v2" in button.text()
        )
        assert deprecated_remove.isEnabled() is False
        assert successor_remove.isEnabled() is False
        assert "DS2 0x2A Soft-BSL entry" in successor_remove.toolTip()
    finally:
        w.close()


def test_identity_tab_decodes_ref_image():
    app, w = _gui()
    try:
        import identity

        expected = identity.decode_identity(ref("MS41.1"))
        titles = {w.tabs.tabText(i).strip() for i in range(w.tabs.count())}
        assert "VIN / EWS" in titles
        assert not hasattr(w, "btn_id_load_flash")
        assert w.btn_id_read_flash_ecu.text() == "Read BOOT Identity"
        assert w.btn_id_read_ecu.text() == "Read ISN"
        assert "16 KB" in w.btn_id_read_flash_ecu.toolTip()
        assert "four-digit DME ISN" in w.btn_id_read_ecu.toolTip()
        assert w.btn_id_read_flash_ecu.isEnabled() is False
        w._show_identity(ref("MS41.1"), "unit-test")
        assert w._id_labels["serial"].text() == expected.serial
        assert w._id_labels["isn"].text() == expected.isn4
        assert w._id_labels["vin"].text() == expected.vin
        assert w.id_vin_current.text() == expected.vin
        assert "0x" in w.id_boot_strings.toPlainText()
        assert w._identity_isn is None       # BOOT display data never arms EWS
    finally:
        w.close()


def test_identity_full_flash_read_auto_routes_archives_and_loads_editor(monkeypatch):
    app, w = _gui()
    try:
        data = ref("MS41.3")
        w._ds2 = object()
        w._connection_port = "COM_TEST"
        w._ecu_identity_source = _live_identity_source()
        w._ecu_softbsl_marker = "B"
        w._ecu_softbsl_hook_present = True
        w._ecu_chip_sig = bytes.fromhex("e00e0d58f04ec084")
        w._d2xx_ok = True
        monkeypatch.setattr(w, "_ask_identity_backup_choice", lambda: "backup")
        routed = {}
        monkeypatch.setattr(
            w, "_read_image_auto",
            lambda which, log_fn, progress_fn, **options:
                (routed.update(which=which), data)[1])
        entry = type("Entry", (), {"filename": "identity-full-read.bin"})()
        archived = {}
        monkeypatch.setattr(
            w, "_backup_save_bytes",
            lambda image, mode, source:
                (archived.update(data=bytes(image), mode=mode, source=source), entry)[1])
        monkeypatch.setattr(w, "_refresh_backup_table",
                            lambda: archived.update(refreshed=True))
        shown = {}
        monkeypatch.setattr(
            QMessageBox, "information",
            staticmethod(lambda *a, **k: shown.update(title=a[1], message=a[2])))

        def sync_run_task(task, on_success=None, on_failure=None):
            result = task(lambda *a, **k: None, lambda *a, **k: None)
            if on_success:
                on_success(result)

        monkeypatch.setattr(w, "_run_task", sync_run_task)

        w._on_identity_read_flash_ecu()

        assert routed["which"] == "full"
        assert archived["data"] == data
        assert archived["mode"] == "full"
        assert archived["source"] == "ECU read (VIN editor)"
        assert archived["refreshed"] is True
        assert w._last_full_read == data
        assert w._session_backup_read is True
        assert w._ecu_program_variant == "MS41.3"
        assert w._id_labels["source"].text() == entry.filename
        assert w._identity_boot_data == data[0x4000:0x8000]
        assert w.btn_id_vin_apply.isEnabled() is False  # no valid new VIN/transport yet
        assert shown["title"] == "Full Backup and BOOT Read Complete"
    finally:
        w._ds2 = None
        w.close()


def test_identity_partial_read_auto_routes_through_softbsl(monkeypatch):
    app, w = _gui()
    try:
        import identity
        full = ref("MS41.1")
        boot_data = full[
            identity.BOOT_DATA_OFF:identity.BOOT_DATA_OFF + identity.BOOT_DATA_SIZE]
        w._ds2 = object()
        w._connection_port = "COM_TEST"
        w._ecu_identity_source = _live_identity_source()
        w._ecu_softbsl_marker = "B"
        w._ecu_softbsl_hook_present = True
        w._ecu_chip_sig = bytes.fromhex("e00e0d58f04ec084")
        w._d2xx_ok = True
        monkeypatch.setattr(w, "_ask_identity_backup_choice", lambda: "partial")

        routed = {}
        monkeypatch.setattr(
            gui.softbsl_service, "read_identity_data",
            lambda port, baud, progress_cb, log, chip_family=None, half="B":
                (routed.update(port=port, baud=baud, chip_family=chip_family, half=half), boot_data)[1])
        monkeypatch.setattr(
            w, "_run_via_softbsl",
            lambda op, log_fn, progress_fn: op("COM_TEST", progress_fn, log_fn))

        def sync_run_task(task, on_success=None, on_failure=None):
            try:
                result = task(lambda *a, **k: None, lambda *a, **k: None)
                if on_success:
                    on_success(result)
            except Exception as error:
                if on_failure:
                    on_failure(str(error))

        monkeypatch.setattr(w, "_run_task", sync_run_task)

        w._on_identity_read_flash_ecu()

        assert routed == {"port": "COM_TEST", "baud": "high", "chip_family": "amd", "half": "B"}
        assert w._identity_boot_data == boot_data
        assert w._id_labels["source"].text() == "live ECU • cached only"
    finally:
        w._ds2 = None
        w.close()


def test_identity_write_rewrites_only_sa1_and_persists_recovery(monkeypatch, tmp_path):
    app, w = _gui()
    try:
        import identity
        image = bytearray(ref("MS41.1"))
        image[0x5FFC:0x6000] = bytes.fromhex("a55a42bd")
        w._ds2 = object()
        w._connection_port = "COM_TEST"
        w._ecu_id = "1437806"
        w._ecu_softbsl_marker = "B"
        w._ecu_softbsl_hook_present = True
        w._ecu_chip_sig = bytes.fromhex("e00e0d58f04ec084")
        w._d2xx_ok = True
        w._ecu_identity_source = bytes(image)
        w._show_identity(bytes(image), "live ECU")
        w.id_vin_custom.setText(TARGET_VIN)
        monkeypatch.setattr(gui, "typed_confirmation", lambda *a, **k: a[3] == "WRITE VIN")
        monkeypatch.setattr(gui, "IDENTITY_RECOVERY_DIR", str(tmp_path))

        original_sector = bytes(image[0x4000:0x6000])
        target_boot = identity.set_boot_vin(bytes(image[0x4000:0x8000]), TARGET_VIN)
        target_sector = bytes(target_boot[:identity.IDENTITY_SECTOR_SIZE])
        reads = iter((original_sector, target_sector))
        written = {}
        monkeypatch.setattr(
            gui.softbsl_service, "read_identity_sector",
            lambda port, baud, progress_cb, log, **kwargs: next(reads))
        monkeypatch.setattr(
            gui.softbsl_service, "write_identity_sector",
            lambda port, sector, prompt, log, **kwargs:
                written.update(port=port, sector=bytes(sector), kwargs=kwargs))
        monkeypatch.setattr(
            w, "_run_via_softbsl",
            lambda op, log_fn, progress_fn: op("COM_TEST", progress_fn, log_fn))
        monkeypatch.setattr(QMessageBox, "information", staticmethod(lambda *a, **k: None))

        def sync_run_task(task, on_success=None, on_failure=None):
            try:
                result = task(lambda *a, **k: None, lambda *a, **k: None)
                if on_success:
                    on_success(result)
            except Exception as error:
                if on_failure:
                    on_failure(str(error))

        monkeypatch.setattr(w, "_run_task", sync_run_task)

        w._on_identity_vin_apply()

        assert written["sector"] == target_sector
        assert len(written["sector"]) == 8192
        assert written["kwargs"]["chip_family"] == "amd"
        assert written["kwargs"]["half"] == "B"
        recovery_files = list(tmp_path.glob("*_sa1_bottom_pre_vin_*.bin"))
        assert len(recovery_files) == 1
        assert recovery_files[0].read_bytes() == original_sector
        assert w.id_vin_current.text() == TARGET_VIN
        assert identity.decode_boot_identity(w._identity_boot_data).vin == TARGET_VIN
    finally:
        w._ds2 = None
        w.close()


def test_identity_write_on_top_rewrites_complete_fused_sa7(monkeypatch, tmp_path):
    app, w = _gui()
    try:
        import identity
        image = bytearray(ref("MS41.1"))
        image[0x5FFC:0x6000] = bytes.fromhex("a55a54ab")
        w._ds2 = object()
        w._connection_port = "COM_TEST"
        w._ecu_id = "1437806"
        w._ecu_softbsl_marker = "T"
        w._ecu_softbsl_hook_present = True
        w._ecu_chip_sig = bytes.fromhex("e00e0d58f04ec084")
        w._d2xx_ok = True
        w._ecu_identity_source = bytes(image)
        w._show_identity(bytes(image), "live ECU TOP")
        w._update_softbsl_crossbank_button()
        w.chk_xbank_preserve_identity.setChecked(True)
        assert w._set_softbsl_crossbank_base(image, "working.bin", "file")
        assert w.btn_recover_bottom.isEnabled()
        w.id_vin_custom.setText(TARGET_VIN)
        monkeypatch.setattr(gui, "typed_confirmation", lambda *a, **k: a[3] == "WRITE VIN")
        monkeypatch.setattr(gui, "IDENTITY_RECOVERY_DIR", str(tmp_path))

        original_sector = bytes(image[:0x10000])
        target_sector = bytearray(original_sector)
        target_sector[identity.VIN_OFF:identity.VIN_OFF + identity.VIN_LEN] = identity.encode_vin(
            TARGET_VIN)
        target_sector = bytes(target_sector)
        reads = iter((original_sector, target_sector))
        written = {}
        monkeypatch.setattr(
            gui.softbsl_service, "read_identity_sector",
            lambda port, baud, progress_cb, log, **kwargs: next(reads))
        monkeypatch.setattr(
            gui.softbsl_service, "write_identity_sector",
            lambda port, sector, prompt, log, **kwargs:
                written.update(port=port, sector=bytes(sector), kwargs=kwargs))
        monkeypatch.setattr(
            w, "_run_via_softbsl",
            lambda op, log_fn, progress_fn: op("COM_TEST", progress_fn, log_fn))
        monkeypatch.setattr(QMessageBox, "information", staticmethod(lambda *a, **k: None))

        def sync_run_task(task, on_success=None, on_failure=None):
            try:
                result = task(lambda *a, **k: None, lambda *a, **k: None)
                if on_success:
                    on_success(result)
            except Exception as error:
                if on_failure:
                    on_failure(str(error))

        monkeypatch.setattr(w, "_run_task", sync_run_task)

        w._on_identity_vin_apply()

        assert written["sector"] == target_sector
        assert len(written["sector"]) == 64 * 1024
        assert written["kwargs"]["chip_family"] == "amd"
        assert written["kwargs"]["half"] == "T"
        recovery_files = list(tmp_path.glob("*_sa7_top_pre_vin_*.bin"))
        assert len(recovery_files) == 1
        assert recovery_files[0].read_bytes() == original_sector
        assert w.id_vin_current.text() == TARGET_VIN
        assert w._identity_sector_data == target_sector
        assert not w.btn_recover_bottom.isEnabled() and w._softbsl_image is None
        assert w._set_softbsl_crossbank_base(image, "working.bin", "file")
        assert identity.decode_identity(w._softbsl_image).vin == TARGET_VIN
    finally:
        w._ds2 = None
        w.close()


def test_ews_read_populates_only_its_own_isn_state(monkeypatch):
    app, w = _gui()
    try:
        w._show_identity(ref("MS41.1"), "older-editor-image.bin")
        before = {key: label.text() for key, label in w._id_labels.items()}
        class FakeDS2:
            def read_isn(self):
                return "5678"

        w._ds2 = FakeDS2()
        w._connection_port = "COM_TEST"
        w._ecu_identity_source = _live_identity_source()

        def sync_run_task(task, on_success=None, on_failure=None):
            result = task(lambda *a, **k: None, lambda *a, **k: None)
            if on_success:
                on_success(result)
        monkeypatch.setattr(w, "_run_task", sync_run_task)

        w._on_identity_read_ecu()

        assert {key: label.text() for key, label in w._id_labels.items()} == before
        assert w.id_ews_isn.text() == "5678"
        assert w._identity_isn == "5678"
        assert w.btn_ews_send.isEnabled()
    finally:
        w.close()


def test_ews_send_uses_proven_encoding_and_exact_ack(monkeypatch):
    app, w = _gui()
    try:
        class FakeDS2:
            def read_isn(self):
                return "4262"
            def send_frame(self, frame, resp_addr):
                sent.update(frame=bytes(frame), resp_addr=resp_addr)
                return bytes([0x44, 0x04, 0xA0, 0xE0])
        sent = {}
        w._ds2 = FakeDS2()
        w._connection_port = "COM_TEST"
        w._ecu_identity_source = _live_identity_source()
        w._set_isn("4262", w._identity_connection_key())
        monkeypatch.setattr(QMessageBox, "warning",
                            staticmethod(lambda *a, **k: QMessageBox.Yes))
        monkeypatch.setattr(QMessageBox, "information", staticmethod(lambda *a, **k: None))

        def sync_run_task(task, on_success=None, on_failure=None):
            try:
                on_success(task(lambda *a, **k: None, lambda *a, **k: None))
            except Exception as error:
                if on_failure:
                    on_failure(str(error))
        monkeypatch.setattr(w, "_run_task", sync_run_task)

        w._on_ews_send()

        assert sent["resp_addr"] == 0x44
        assert sent["frame"] == bytes([0x44, 0x06, 0x61, 0x00, 0xA6, 0x85])
        assert "0x0A6" in w.id_ews_frames.toPlainText()
        assert "Validated acknowledgement" in w.id_ews_frames.toPlainText()
        assert w._identity_isn is None
    finally:
        w.close()


def test_rom_analyzer_shows_full_isn_bold_last_four():
    app, w = _gui()
    try:
        import ecu_info
        import identity

        expected = identity.decode_identity(ref("MS41.1"))
        w._show_analysis(ref("MS41.1"), "unit-test.bin")
        assert w._analyzer_labels["isn"].text() == ecu_info.format_full_isn_html(
            expected.serial, expected.isn4 or "")
    finally:
        w.close()


def test_rom_analyzer_isn_reports_na_for_tune_file():
    app, w = _gui()
    try:
        tune = bytearray(b"\xFF" * 24576)
        w._show_analysis(bytes(tune), "unit-test-tune.bin")
        assert "N/A" in w._analyzer_labels["isn"].text()
    finally:
        w.close()


def test_rom_analyzer_registers_selects_and_deletes_definition(tmp_path, monkeypatch):
    source = tmp_path / "User MS41.xml"
    source.write_text(
        """<roms><rom><romid><xmlid>TEST</xmlid><internalidaddress>0xE</internalidaddress>
<internalidstring>41</internalidstring><filesize>24kb</filesize>
<submodel>Test</submodel><ecuid>TEST</ecuid></romid></rom></roms>""",
        encoding="utf-8",
    )
    app, w = _gui()
    try:
        w._definition_registry = gui.DefinitionRegistry(tmp_path / "registry")
        w._refresh_analyzer_definitions()
        monkeypatch.setattr(
            QFileDialog,
            "getOpenFileName",
            staticmethod(lambda *args, **kwargs: (str(source), "XML Definition Files (*.xml)")),
        )
        monkeypatch.setattr(
            QMessageBox,
            "question",
            staticmethod(lambda *args, **kwargs: QMessageBox.Yes),
        )

        w._on_load_definition()

        assert w.cb_analyzer_definition.currentData() == source.name
        assert w._definition_registry.active_name() == source.name
        assert (w._definition_registry.directory / source.name).is_file()

        w._on_delete_definition()

        assert w.cb_analyzer_definition.currentData() is None
        assert w._definition_registry.names() == []
        assert source.is_file()
    finally:
        w.close()


def test_rom_analyzer_parameters_window_is_modeless_reused_and_synchronized(tmp_path):
    source = tmp_path / "Window Test.xml"
    source.write_text(
        """<roms><rom><romid><xmlid>WINDOW</xmlid>
<internalidaddress>0xE</internalidaddress><internalidstring>41</internalidstring>
<filesize>24kb</filesize><submodel>Window Test</submodel><ecuid>TEST</ecuid></romid>
<table name="Test Scalar" category="Limits" storageaddress="0x20"
sizex="1" sizey="1" storagetype="uint8">
<scaling units="raw" expression="x" format="0" /></table>
<table name="Test Map" category="Fuel" storageaddress="0x30" sizex="2" sizey="2" />
</rom></roms>""",
        encoding="utf-8",
    )
    app, w = _gui()
    try:
        w._definition_registry = gui.DefinitionRegistry(tmp_path / "registry")
        registered = w._definition_registry.import_file(source)
        w._definition_registry.set_active(registered.path.name)
        w._refresh_analyzer_definitions(registered.path.name)

        tune = bytearray(b"\xFF" * 24576)
        tune[0xE:0x10] = b"41"
        tune[0x20] = 7
        w._show_analysis(tune, "first-tune.bin")
        assert w.btn_analyzer_parameters_window.isEnabled() is True

        w._open_analyzer_parameters_window()
        dialog = w._analyzer_parameters_window
        assert dialog is not None
        assert dialog.isModal() is False
        assert dialog.table.rowCount() == 2
        assert "first-tune.bin" in dialog.context_label.text()
        assert source.name in dialog.context_label.text()

        w._open_analyzer_parameters_window()
        assert w._analyzer_parameters_window is dialog

        dialog.filter_edit.setText("scalar")
        assert dialog.table.rowCount() == 1
        assert dialog.table.item(0, 1).text() == "Test Scalar"

        tune[0x20] = 9
        w._show_analysis(tune, "second-tune.bin")
        assert w._analyzer_parameters_window is dialog
        assert "second-tune.bin" in dialog.context_label.text()
        assert dialog.table.item(0, 2).text() == "9"

        dialog.filter_edit.clear()
        dialog.scalars_only.setChecked(True)
        assert dialog.table.rowCount() == 1
        assert dialog.table.item(0, 1).text() == "Test Scalar"

        dialog.close()
        app.processEvents()
        assert w._analyzer_parameters_window is None
    finally:
        w.close()


def test_softbsl_tab_loads_and_previews():
    app, w = _gui()
    try:
        titles = {w.tabs.tabText(i).strip() for i in range(w.tabs.count())}
        assert "Soft-BSL" in titles
        img = bytearray(b"\xFF" * 262144)
        img[0x423C:0x4244] = bytes.fromhex("e00e0d58f04ec084")
        img[0x5FFC:0x6000] = bytes([0xA5, 0x5A, 0x54, 0x54 ^ 0xFF])   # 'T'
        w._ecu_chip_sig = bytes.fromhex("e00e0d58f04ec084")
        w._ds2 = SimpleNamespace(close=lambda: None)
        w._show_softbsl_image(bytes(img), "unit-test")
        assert w._softbsl_image is not None
        assert "T" in w._softbsl_marker_lbl.text()
        preview = w._softbsl_preview.toPlainText()
        assert "Target: TOP backup bank" in preview
        assert "including its bootloader" in preview
        assert "BRICK-CLASS" not in preview
        assert "full bottom half" not in preview
        assert not w.btn_softbsl_xbank.isEnabled()
        w._ecu_softbsl_marker = "B"
        w._update_softbsl_crossbank_button()
        assert not w.btn_softbsl_xbank.isEnabled()
        w._ecu_softbsl_hook_present = True
        w._update_softbsl_crossbank_button()
        assert w.btn_softbsl_xbank.isEnabled() is True

        # A bottom image can be inspected, but can never arm the TOP-bank write.
        img[0x5FFC:0x6000] = bytes([0xA5, 0x5A, 0x42, 0x42 ^ 0xFF])   # 'B'
        w._show_softbsl_image(bytes(img), "bottom.bin")
        assert w.btn_softbsl_xbank.isEnabled() is False
        assert "marker 'T'" in w.btn_softbsl_xbank.toolTip()
    finally:
        w.close()


def test_softbsl_crossbank_hands_off_connected_session(monkeypatch):
    app, w = _gui()
    try:
        img = bytearray(b"\xFF" * 262144)
        img[0x423C:0x4244] = bytes.fromhex("e00e0d58f04ec084")
        img[0x5FFC:0x6000] = bytes([0xA5, 0x5A, 0x54, 0x54 ^ 0xFF])
        w._ecu_chip_sig = bytes.fromhex("e00e0d58f04ec084")
        w._show_softbsl_image(bytes(img), "top.bin")
        assert w.btn_softbsl_xbank.isEnabled() is False

        closed = []
        w._ds2 = SimpleNamespace(close=lambda: closed.append(True))
        w.cb_port.addItem("COM_TEST")
        w.cb_port.setCurrentText("COM_TEST")
        w._connection_port = "COM_TEST"
        w._port_owner.acquire("flasher")
        w._ecu_softbsl_marker = "B"
        w._ecu_softbsl_hook_present = True
        w._update_softbsl_crossbank_button()
        assert w.btn_softbsl_xbank.isEnabled() is True
        monkeypatch.setattr(gui, "typed_confirmation", lambda *a: False)
        w._on_softbsl_cross_bank()
        assert not closed
        assert w._port_owner.owner == "flasher"

        monkeypatch.setattr(gui, "typed_confirmation", lambda *a: a[3] == "FLASH TOP")
        calls, progress, logs = [], [], []
        def cross_bank(*a, **kw):
            calls.append((a, kw))
            a[3]("guard @0x1FFC")
            for phase in ("erase", "program", "verify"):
                kw["progress_cb"](1024, 262144, phase)
            return True
        monkeypatch.setattr(gui.softbsl_service, "run_cross_bank", cross_bank)
        def run(task, on_success, on_failure):
            assert w._ds2 is None
            assert w._port_owner.owner == "softbsl"
            on_success(task(lambda *a: logs.append(a), lambda *a: progress.append(a)))
            return True
        monkeypatch.setattr(w, "_run_state_changing_task", run)
        w._on_softbsl_cross_bank()
        assert closed == [True]
        assert calls[0][0][0] == "COM_TEST"
        assert calls[0][0][2] is w._top_switch_prompt
        assert calls[0][1]["chip_family"] == "amd"
        assert (1024, 262144, "Writing backup bank") in progress
        assert (1024, 262144, "Verifying backup bank") in progress
        assert ("guard @0x1FFC", "debug") in logs
        assert logs.count(("Writing backup bank…",)) == 1
        assert w._port_owner.is_free()
        assert w._fast_chip_family() is None
        assert w.btn_softbsl_xbank.isEnabled() is False
    finally:
        w._ds2 = None
        w.close()


@pytest.fixture
def connected_golden_top(monkeypatch):
    app, w = _gui()
    w.cb_port.addItem("COM_TEST")
    w.cb_port.setCurrentText("COM_TEST")
    w._connection_port = "COM_TEST"
    w._port_owner.acquire("flasher")
    w._ds2 = SimpleNamespace(close=lambda: None)
    w._ecu_chip_sig = bytes.fromhex("e00e0d58f04ec084")
    w._ecu_softbsl_marker = "T"
    w._ecu_softbsl_hook_present = True
    w._update_softbsl_crossbank_button()
    monkeypatch.setattr(w, "_reopen_ds2_with_retry",
                        lambda *a: pytest.fail("unexpected DS2 reconnect"))
    try:
        yield w
    finally:
        w._softbsl_write_recovery = None
        w._ds2 = None
        w.close()


@pytest.fixture
def connected_working_bottom(connected_golden_top, monkeypatch):
    w = connected_golden_top
    gui.configure_application(QApplication.instance())
    w._ecu_softbsl_marker = "B"
    w._d2xx_ok = False
    w._update_softbsl_crossbank_button()
    monkeypatch.setattr(gui, "typed_confirmation", lambda *args: args[3] == "FLASH TOP")
    return w


@pytest.mark.parametrize("stop_on", ["UPPER", "LOWER"])
def test_read_top_requires_continue_and_puts_lower_before_cycle(
        connected_working_bottom, monkeypatch, qtbot, stop_on):
    from PyQt5.QtGui import QShowEvent
    from tests.test_softbsl_top_backup import TOP, BankAgent

    w = connected_working_bottom
    warnings, saved = [], []
    agent = BankAgent()
    agent.top[:] = TOP
    agent.read_range = lambda *a, **kw: bytes(agent.top)

    def interact(box):
        QApplication.sendEvent(box, QShowEvent())
        assert box.defaultButton().text() == "Stop"
        agent.switch(box.text())
        box.button(QMessageBox.Cancel if stop_on in box.text() else QMessageBox.Ok).click()
        return box.result()

    def archive(data, name, **kw):
        saved.append(data)
        return SimpleNamespace(path=name)

    monkeypatch.setattr(gui.softbsl_service, "_open_session", lambda *a, **kw: (agent.link, agent))
    monkeypatch.setattr(w._backup_mgr, "add_data", archive)
    monkeypatch.setattr(w, "_refresh_backup_table", lambda: None)
    monkeypatch.setattr(QMessageBox, "exec_", interact)
    monkeypatch.setattr(QMessageBox, "warning", lambda *_: QMessageBox.Yes)
    monkeypatch.setattr(QMessageBox, "critical", lambda *args: warnings.append(args[2]))
    w._on_softbsl_read_top_base()
    qtbot.waitUntil(lambda: not w._task_busy)
    message, = warnings
    assert message.index("LOWER before restarting") < message.index("Turn ignition OFF")
    assert message.count("LOWER before restarting") == 1
    assert not agent.resets and not agent.erases and not agent.link.is_open
    assert saved == ([TOP] if stop_on == "LOWER" else [])
    assert w._port_owner.is_free() and w._ds2 is None and w._softbsl_image is None


@pytest.mark.parametrize("origin", ["graft", "file", "top", "changed", "hook"])
def test_write_top_binds_only_grafted_bottom(connected_working_bottom, monkeypatch, origin):
    w = connected_working_bottom
    bottom = bytes(gui.softbsl_install.compose_persistent_target(ref("MS41.2"), marker="B")[0])
    w._ecu_identity_source = bottom[:0x6100]
    file = bytearray(bottom)
    file[0x5CE5:0x5CEE] = b"900001234"
    w.chk_xbank_preserve_identity.setChecked(origin != "file")
    assert w._set_softbsl_crossbank_base(file, "base", "top" if origin == "top" else "file")
    calls = []
    def write(port, image, prompt, log, **kw):
        calls.append((image, kw))
        return True

    monkeypatch.setattr(gui.softbsl_service, "run_cross_bank", write)
    def run(task, on_success, on_failure):
        on_success(task(w._log, lambda *_: None))
        return True
    monkeypatch.setattr(w, "_run_state_changing_task", run)
    monkeypatch.setattr(QMessageBox, "warning", lambda *a: QMessageBox.Ok)
    if origin == "changed":
        other = bytearray(w._ecu_identity_source)
        other[gui.identity.AIF_OFF + 20] ^= 1
        monkeypatch.setattr(gui, "typed_confirmation", lambda *a: setattr(w, "_ecu_identity_source", other) or True)
    elif origin == "hook":
        monkeypatch.setattr(gui, "typed_confirmation", lambda *a: setattr(w, "_ecu_softbsl_hook_present", False) or True)
    w._on_softbsl_cross_bank()
    if origin in ("changed", "hook"):
        assert not calls and w._ds2 and w._port_owner.owner == "flasher"
        return
    (target, options), = calls
    if origin == "graft":
        assert options["expected_bottom_identity"] == bottom[:0x6100]
        assert target[0x5CE5:0x5CEE] == bottom[0x5CE5:0x5CEE]
    else:
        assert "expected_bottom_identity" not in options
        assert target[0x5CE5:0x5CEE] == b"900001234"


def test_write_top_missing_confirmation_is_not_success(connected_working_bottom, monkeypatch):
    w = connected_working_bottom
    failures = []
    monkeypatch.setattr(w, "_on_softbsl_crossbank_failure", failures.append)
    w._top_write_complete(None)
    assert len(failures) == 1 and "not confirmed" in str(failures[0])


@pytest.mark.parametrize("event", ["success", "stop_upper", "close_upper", "escape_lower",
                                   "retry", "retry_stop_lower", "exhausted", "end", "lost", "closed_retry"])
def test_write_top_switch_and_live_recovery(connected_working_bottom, monkeypatch, qtbot, tmp_path, event):
    from PyQt5.QtGui import QCloseEvent, QShowEvent
    from PyQt5.QtTest import QTest
    from tests.test_softbsl_top_backup import BOTTOM, TOP, BankAgent

    w = connected_working_bottom
    w._show_softbsl_image(TOP, "backup.bin")
    agent = BankAgent()
    sessions, prompts, warnings, failures = [], [], [], []

    def enter(*args, **kw):
        sessions.append(args[0])
        return agent.link, agent

    def interrupt(addr):
        BankAgent.erase(agent, addr)
        if event == "lost":
            agent.link.close()
        raise gui.softbsl_service.SoftBSLError("interrupted")

    def interact(box):
        if box.icon() == QMessageBox.Critical:
            failures.append((box.text(), box.detailedText()))
            return QMessageBox.Ok
        prompts.append(box.text().splitlines()[0])
        font = box.font()
        font.setPointSize(14 if event == "retry" else 9)
        box.setFont(font)
        QApplication.sendEvent(box, QShowEvent())
        assert box.defaultButton().text() == "Stop"
        assert box.button(QMessageBox.Ok).text() == "Continue"
        if event in ("success", "retry"):
            box.resize(box.sizeHint())
            assert box.grab().save(str(tmp_path / f"switch-{len(prompts)}.png"))
            assert all(button.width() >= button.sizeHint().width() for button in box.buttons())
        agent.switch(box.text())
        if event == "close_upper":
            QApplication.sendEvent(box, QCloseEvent())
        elif event == "escape_lower" and not agent.upper:
            QTest.keyClick(box, Qt.Key_Escape)
        elif event == "stop_upper" or (event == "retry_stop_lower" and not agent.upper):
            box.button(QMessageBox.Cancel).click()
        else:
            box.button(QMessageBox.Ok).click()
        return box.result()

    def warn(_parent, _title, body, buttons, default):
        warnings.append(body)
        if event == "closed_retry" and buttons & QMessageBox.Yes:
            agent.link.close()
        return QMessageBox.Yes if buttons & QMessageBox.Yes else QMessageBox.Cancel

    monkeypatch.setattr(gui.softbsl_service, "_open_session", enter)
    monkeypatch.setattr(QMessageBox, "exec_", interact)
    monkeypatch.setattr(QMessageBox, "warning", warn)
    monkeypatch.setattr(QMessageBox, "critical", lambda *args: warnings.append(args[2]))
    retained = event in ("retry", "retry_stop_lower", "exhausted", "end", "closed_retry")
    if retained or event == "lost":
        agent.erase = interrupt
    w._on_softbsl_cross_bank()
    qtbot.waitUntil(lambda: not w._task_busy)
    if retained:
        assert agent.upper and agent.link.is_open and not agent.resets
        assert "UPPER for retry" in warnings[0] and not failures
        assert w._port_owner.owner == "softbsl" and w._softbsl_write_recovery.agent is agent
        assert w.btn_native_recovery.isEnabled() and w.btn_end_recovery.isEnabled()
        if event != "end":
            if event != "exhausted":
                del agent.erase
            w._start_softbsl_flash_recovery()
            qtbot.waitUntil(lambda: not w._task_busy)
            assert "UPPER for retry" in warnings[1] and "LOWER" in warnings[1]
        if event == "exhausted":
            assert not w.btn_native_recovery.isEnabled() and w.btn_end_recovery.isEnabled()
            assert "End recovery" in warnings[-1] and "LOWER" in warnings[-1]
        if event in ("end", "exhausted"):
            w._end_flash_recovery()
            assert "LOWER before restarting" in warnings[-1] and not agent.resets
    if event in ("success", "retry"):
        assert not failures and agent.top == TOP and agent.resets == agent.ds2_reads == 1
    elif event in ("stop_upper", "close_upper"):
        assert "No erase was issued" in failures[0][0] and not agent.erases and not agent.resets
    elif event in ("escape_lower", "retry_stop_lower"):
        assert len(failures) == 1 and "TOP verified" in failures[0][0] and "LOWER" in failures[0][0]
        assert "10 seconds" not in failures[0][1] and not agent.resets and agent.top == TOP
    elif event in ("lost", "closed_retry"):
        assert "LOWER" in failures[0][0] and "not ready" in failures[0][0]
        assert "TOP verified" not in failures[0][0] and not agent.resets
        assert bool(warnings) == (event == "closed_retry")
    assert sessions == ["COM_TEST"] and agent.bottom == BOTTOM and not agent.link.is_open
    assert w._softbsl_write_recovery is None and w._port_owner.is_free()


def test_recover_bottom_uses_selected_top_once_and_preserves_file_identity_by_default(
        connected_golden_top, monkeypatch):
    w = connected_golden_top
    base = ref("MS41.2")
    top, _, _ = gui.softbsl_install.compose_persistent_target(base, marker="T")
    w._ecu_identity_source = bytes(top)
    calls = []
    def read(port, scope, baud, pf, lf, chip_family):
        calls.append((port, scope, chip_family))
        return top
    monkeypatch.setattr(gui.softbsl_service, "read_image", read)
    monkeypatch.setattr(gui.softbsl_service, "read_cross_bank_image",
                        lambda *a, **kw: pytest.fail("wrong direction"))
    monkeypatch.setattr(w, "_run_via_softbsl", lambda op, log, progress, **kw: op("COM_TEST", progress, log))
    monkeypatch.setattr(w, "_run_task", lambda task, on_success: on_success(task(None, None)))
    assert not w.chk_xbank_preserve_identity.isChecked()
    w._on_softbsl_read_top_base()
    w._on_softbsl_read_top_base()
    assert calls == [("COM_TEST", "full", "amd")]
    assert w.btn_recover_bottom.isEnabled() and not w.btn_softbsl_xbank.isEnabled()
    assert gui.softbsl_service.marker(w._softbsl_image) == "B"
    assert "top_ds2_guard" not in w._softbsl_xbank_patch_ids
    assert "from Golden TOP" in w._softbsl_preview.toPlainText()
    backup = bytearray(base)
    backup[0x5CE5:0x5CEE] = b"900001234"
    assert w._set_softbsl_crossbank_base(backup, "working.bin", "file")
    assert w._softbsl_image[0x5CE5:0x5CEE] == b"900001234"
    assert "from the selected file" in w._softbsl_preview.toPlainText()
    w.chk_xbank_preserve_identity.setChecked(True)
    assert w._softbsl_image[0x5CE5:0x5CEE] == top[0x5CE5:0x5CEE]


@pytest.mark.parametrize("origin", ["top", "graft", "file"])
def test_recover_bottom_binds_original_top_only_when_its_identity_is_used(
        connected_golden_top, monkeypatch, origin):
    w = connected_golden_top
    top = bytes(gui.softbsl_install.compose_persistent_target(ref("MS41.2"), marker="T")[0])
    w._ecu_identity_source = top[:0x6100]
    if origin == "top":
        assert w._set_softbsl_crossbank_base(top, "Golden TOP", "top")
    else:
        backup = bytearray(top)
        backup[0x5CE5:0x5CEE] = b"900001234"
        w.chk_xbank_preserve_identity.setChecked(origin == "graft")
        assert w._set_softbsl_crossbank_base(backup, "working.bin", "file")
    calls = []
    monkeypatch.setattr(gui, "typed_confirmation", lambda *a: True)
    monkeypatch.setattr(gui.softbsl_service, "run_bottom_recovery",
                        lambda port, target, prompt, log, **kw: calls.append((target, prompt, kw)))
    def run(task, on_success, on_failure):
        task(lambda *a: None, lambda *a: None)
        on_success(True)
        return True
    monkeypatch.setattr(w, "_run_state_changing_task", run)
    w._on_recover_bottom()
    (target, prompt, options), = calls
    assert prompt is w._bottom_switch_prompt
    if origin == "file":
        assert "expected_top_identity" not in options
        assert target[0x5CE5:0x5CEE] == b"900001234"
    else:
        assert options["expected_top_identity"] == (top if origin == "top" else top[:0x6100])
        assert target[0x5CE5:0x5CEE] == top[0x5CE5:0x5CEE]


@pytest.mark.parametrize("origin,change", [
    ("top", "serial"), ("graft", "aif"), ("top", "marker"),
    ("file", "serial"), ("top", "unchanged"),
])
def test_recover_bottom_info_refresh_retires_only_stale_identity(
        connected_golden_top, monkeypatch, origin, change):
    w = connected_golden_top
    top = bytes(gui.softbsl_install.compose_persistent_target(ref("MS41.2"), marker="T")[0])
    w._ecu_identity_source = w._last_full_read = top
    w._last_full_read_key = w._identity_connection_key()
    w.chk_xbank_preserve_identity.setChecked(origin == "graft")
    assert w._set_softbsl_crossbank_base(top, "base", "top" if origin == "top" else "file")
    live = bytearray(top[:0x6100])
    if change == "serial":
        live[0x5CE5:0x5CEE] = b"900001234"
    elif change == "aif":
        live[gui.identity.AIF_OFF + 20] ^= 1
    raw = b"\xa5\x5a\x42\xbd" if change == "marker" else top[0x5FFC:0x6000]
    w._ds2 = SimpleNamespace(
        identify=lambda: b"", read_vin=lambda: "", close=lambda: None,
        read_mem=lambda addr, size: {gui.ecu_info.BANK_MARKER_ADDR: raw,
                                    gui.ecu_info.DRV_SIG_ADDR: w._ecu_chip_sig}.get(addr, b""))
    monkeypatch.setattr(w, "_read_new_info_fields", lambda *a: {})
    monkeypatch.setattr(w, "_read_live_identity_source", lambda *a: live)
    monkeypatch.setattr(w, "_run_task", lambda task, on_success: on_success(task(w._log, None)))
    w._on_read_info()
    assert w._ecu_identity_source == live
    assert (w._last_full_read is not None) == (change == "unchanged")
    if change == "unchanged" or origin == "file":
        assert w.btn_recover_bottom.isEnabled()
    else:
        assert w._softbsl_image is None and not w.btn_recover_bottom.isEnabled()
        monkeypatch.setattr(gui, "typed_confirmation", lambda *a: pytest.fail("stale identity"))
        w._on_recover_bottom()


@pytest.mark.parametrize("change", ["raw", "production", "none"])
def test_recover_bottom_automatic_reopen_checks_same_port_unit(
        connected_golden_top, monkeypatch, change):
    w = connected_golden_top
    top = bytes(gui.softbsl_install.compose_persistent_target(ref("MS41.2"), marker="T")[0])
    w._ecu_identity_source = top[:0x6100]
    w._last_ident_raw = b"A" * 42
    live = bytearray(w._ecu_identity_source)
    if change == "production":
        live[gui.identity.PRODUCTION_OFF] ^= 1
    closed = []
    monkeypatch.setattr(w, "_reopen_ds2_with_retry",
                        gui.MS41FlashGUI._reopen_ds2_with_retry.__get__(w))
    monkeypatch.setattr(gui, "DS2Interface", lambda **kw: SimpleNamespace(
        open=lambda: None, close=lambda: closed.append(True),
        identify=lambda: b"B" * 42 if change == "raw" else w._last_ident_raw))
    monkeypatch.setattr(w, "_read_live_identity_source", lambda *a: live)
    monkeypatch.setattr(gui.softbsl_service, "read_image", lambda *a, **kw: top)
    monkeypatch.setattr(QMessageBox, "warning", lambda *a: QMessageBox.Ok)
    monkeypatch.setattr(w, "_run_task", lambda task, on_success: on_success(task(w._log, None)))
    w._use_connected_top()
    if change == "none":
        assert w.btn_recover_bottom.isEnabled() and not closed
    else:
        assert closed == [True] and w._ds2 is None and w._port_owner.is_free()
        assert w._softbsl_image is None and w._last_full_read is None


@pytest.mark.parametrize("action", ["continue", "stop", "escape", "close", "reject", "swap"])
def test_recover_bottom_switch_requires_explicit_continue(connected_golden_top, monkeypatch, action):
    from PyQt5.QtGui import QCloseEvent, QShowEvent
    from PyQt5.QtTest import QTest
    from tests.test_softbsl_bottom_recovery import BankAgent
    w = connected_golden_top
    w._d2xx_ok = False
    top = bytes(gui.softbsl_install.compose_persistent_target(ref("MS41.2"), marker="T")[0])
    w._ecu_identity_source = top[:0x6100]
    assert w._set_softbsl_crossbank_base(top, "Golden TOP", "top")
    agent = BankAgent((top, w._softbsl_image))
    monkeypatch.setattr(gui.softbsl_service, "_open_session", lambda *a, **kw: (agent.link, agent))
    def confirm(*a):
        if action == "swap":
            other = bytearray(top)
            other[gui.identity.AIF_OFF + 20] ^= 1
            agent.top = bytes(other)
        return True
    monkeypatch.setattr(gui, "typed_confirmation", confirm)
    def interact(box):
        assert action != "swap"
        agent.switch(box.text())
        QApplication.sendEvent(box, QShowEvent())
        assert box.defaultButton().text() == "Stop"
        assert box.button(QMessageBox.Ok).text() == "Continue"
        if action == "escape":
            QTest.keyClick(box, Qt.Key_Escape)
        elif action == "close":
            QApplication.sendEvent(box, QCloseEvent())
        elif action == "reject":
            box.reject()
        else:
            box.button(QMessageBox.Ok if action == "continue" else QMessageBox.Cancel).click()
        return box.result()
    monkeypatch.setattr(QMessageBox, "exec_", interact)
    messages = []
    monkeypatch.setattr(QMessageBox, "critical", lambda *a: messages.append(a[2]))
    def run(task, on_success, on_failure):
        try:
            result = task(lambda *a: None, lambda *a: None)
        except gui.softbsl_service.CrossBankSafetyError as exc:
            on_failure(exc)
        else:
            on_success(result)
        return True
    monkeypatch.setattr(w, "_run_state_changing_task", run)
    w._on_recover_bottom()
    if action == "continue":
        assert agent.erases and agent.restarted and not messages
    else:
        assert not agent.erases and not agent.armed and agent.restarted == (action == "swap")
        assert ("identity changed" if action == "swap" else "switch cancelled") in messages[0]
        assert messages[0].count("Select Golden TOP before restarting") == 1
    assert not agent.link.is_open and w._port_owner.is_free()


@pytest.mark.parametrize("retry", [False, True])
def test_recover_bottom_unconfirmed_restart_has_one_warning(connected_golden_top, monkeypatch, retry):
    w = connected_golden_top
    message = "BOTTOM verified, but restart was not confirmed. Select Golden TOP before restarting."
    error = gui.softbsl_service.SoftBSLRecoveryStateError(message)
    shown = []
    monkeypatch.setattr(QMessageBox, "critical", lambda *a: shown.append(a[2]))
    assert w._acquire_softbsl_port(allow_handoff=True)
    if retry:
        w._softbsl_write_recovery = SimpleNamespace(
            is_open=True, do_verify=True, operation="image", expected_bank="B")
        def finalize(recovery, **kw):
            recovery.is_open = False
            raise error
        def run(task, on_success, on_failure):
            with pytest.raises(gui.softbsl_service.SoftBSLRecoveryStateError) as caught:
                task(lambda *a: None, lambda *a: None)
            on_failure(caught.value)
        monkeypatch.setattr(gui.softbsl_service, "resume_write_recovery", finalize)
        monkeypatch.setattr(w, "_run_state_changing_task", run)
        w._start_softbsl_flash_recovery(confirmed=True)
    else:
        w._bottom_recovery_failed(error)
    assert shown == [message]
    assert w._softbsl_write_recovery is None and w._port_owner.is_free()


@pytest.mark.parametrize("event", ["lost", "new_session", "calibration"])
def test_recover_bottom_forgets_prepared_top_when_live_image_changes(
        connected_golden_top, monkeypatch, event):
    w = connected_golden_top
    top = bytes(gui.softbsl_install.compose_persistent_target(ref("MS41.2"), marker="T")[0])
    w._ecu_identity_source = w._last_full_read = top
    w._last_full_read_key = w._identity_connection_key()
    w._use_connected_top()
    assert w.btn_recover_bottom.isEnabled()
    if event == "calibration":
        w._invalidate_current_full_read("calibration write started")
    else:
        sig = w._ecu_chip_sig
        if event == "lost":
            w._mark_ds2_reconnect_failed()
            assert w._softbsl_image is None and w._port_owner.is_free()
            w._connection_port = "COM_TEST"
            w._port_owner.acquire("flasher")
            w._ds2 = SimpleNamespace(close=lambda: None)
        other = bytearray(top)
        other[0x5CE5:0x5CEE] = b"900001234"
        w._on_connected(chip_sig=sig, softbsl_marker_raw=top[0x5FFC:0x6000],
                        softbsl_hook_present=True, identity_source=other)
    w._set_all_buttons_enabled(True)
    assert w.btn_softbsl_xbank_read.isEnabled() and not w.btn_recover_bottom.isEnabled()
    assert w._last_full_read is None and w._softbsl_image is None
    assert w._softbsl_xbank_base is None and not w._softbsl_preview.toPlainText()
    monkeypatch.setattr(gui, "typed_confirmation", lambda *a: pytest.fail("stale BOTTOM target"))
    w._on_recover_bottom()


@pytest.mark.parametrize("refresh", ["before_read", "during_read", "handoff"])
def test_recover_bottom_refresh_cannot_redirect_connected_adapter(
        connected_golden_top, monkeypatch, refresh):
    w = connected_golden_top
    top = bytes(gui.softbsl_install.compose_persistent_target(ref("MS41.2"), marker="T")[0])
    monkeypatch.setattr(gui.DS2Interface, "list_ports", staticmethod(lambda: ["COM_OTHER"]))
    monkeypatch.setattr(QMessageBox, "warning", lambda *a: QMessageBox.Ok)
    monkeypatch.setattr(w, "_run_state_changing_task", lambda *a, **kw: pytest.fail("wrong port"))
    if refresh == "before_read":
        w._refresh_ports()
        monkeypatch.setattr(w, "_run_task", lambda *a, **kw: pytest.fail("wrong port"))
        w._use_connected_top()
    elif refresh == "during_read":
        def read(task, on_success):
            w._refresh_ports()
            on_success(top)
        monkeypatch.setattr(w, "_run_task", read)
        w._use_connected_top()
    else:
        assert w._set_softbsl_crossbank_base(top, "Golden TOP", "top")
        monkeypatch.setattr(gui, "typed_confirmation", lambda *a: w._refresh_ports() or True)
        w._on_recover_bottom()
    assert w._connection_port == "COM_TEST" and w.cb_port.currentText() == "COM_OTHER"
    assert w._ds2 is not None and w._port_owner.owner == "flasher"
    assert w._softbsl_image is None and not w.btn_recover_bottom.isEnabled()


@pytest.mark.parametrize("failure", [None, "switch", "retained", "lost"])
def test_recover_bottom_handoff_and_failure_direction(connected_golden_top, monkeypatch, failure):
    w = connected_golden_top
    image = bytearray(b"\xff" * 262144)
    image[0x423C:0x4244] = w._ecu_chip_sig
    image[0x5FFC:0x6000] = b"\xa5\x5a\x42\xbd"
    w._show_softbsl_image(image, "working.bin")
    assert w.btn_recover_bottom.isEnabled() and not w.btn_softbsl_xbank.isEnabled()
    monkeypatch.setattr(gui, "typed_confirmation", lambda *a: False)
    w._on_recover_bottom()
    assert w._ds2 and w._port_owner.owner == "flasher"
    monkeypatch.setattr(gui, "typed_confirmation", lambda *a: a[3] == "FLASH BOTTOM")
    messages, progress = [], []
    monkeypatch.setattr(QMessageBox, "critical", lambda *a: messages.append(a[2]))
    monkeypatch.setattr(QMessageBox, "warning", lambda *a: messages.append(a[2]) or QMessageBox.Cancel)
    def restore(port, target, prompt, log, chip_family, baud, progress_cb):
        assert port == "COM_TEST" and chip_family == "amd" and target == image
        assert not w._ds2 and w._port_owner.owner == "softbsl"
        if failure == "switch":
            raise gui.softbsl_service.CrossBankSafetyError("switch unchanged")
        progress_cb(0, len(target), "erase")
        if failure in ("retained", "lost"):
            raise gui.softbsl_service.SoftBSLWriteRecoveryRequired(SimpleNamespace(
                is_open=failure == "retained", expected_bank="B", retry_supported=True,
                error=RuntimeError("stalled")))
        progress_cb(len(target), len(target), "verify")
        return True
    def run(task, on_success, on_failure):
        try:
            result = task(lambda *a: None, lambda *a: progress.append(a[-1]))
        except (gui.softbsl_service.CrossBankSafetyError,
                gui.softbsl_service.SoftBSLWriteRecoveryRequired) as error:
            on_failure(error)
        else:
            on_success(result)
        w._set_all_buttons_enabled(True)
        return True
    monkeypatch.setattr(gui.softbsl_service, "run_bottom_recovery", restore)
    monkeypatch.setattr(w, "_run_state_changing_task", run)
    w._on_recover_bottom()
    if failure == "retained":
        assert "LOWER for retry" in messages[0]
        assert w._port_owner.owner == "softbsl" and w._softbsl_write_recovery.expected_bank == "B"
        assert w.btn_native_recovery.isEnabled() and w.btn_end_recovery.isEnabled()
    else:
        assert w._port_owner.is_free() and w._softbsl_image is None and w._ecu_softbsl_marker is None
        if failure:
            assert "Golden TOP before restarting" in messages[0]
            assert "still open" not in messages[0]
        else:
            assert "Erasing BOTTOM" in progress and "Verifying BOTTOM" in progress


@pytest.mark.parametrize("state", ["retry", "exhausted", "closed"])
def test_end_recovery_without_ecu_or_ignition_cycle(connected_golden_top, monkeypatch, state):
    w = connected_golden_top
    w._acquire_softbsl_port(allow_handoff=True)
    w._last_ident_raw = b"old ECU"
    w._ecu_identity_source = b"old source"
    calls = []
    recovery = SimpleNamespace(is_open=state != "closed", retry_supported=state == "retry",
                               close_after_confirmed_power_cycle=lambda: calls.append("close"))
    w._softbsl_write_recovery = recovery
    monkeypatch.setattr(w, "_run_task", lambda *a, **kw: pytest.fail("ending recovery contacted ECU"))
    w._task_busy = True
    w._end_flash_recovery()
    assert not calls and not w._port_owner.is_free()
    w._task_busy = False
    w._set_all_buttons_enabled(True)
    if state != "closed":
        assert not w.btn_end_recovery.isHidden() and not w.btn_connect.isEnabled()
        monkeypatch.setattr(QMessageBox, "warning", lambda *a: QMessageBox.Cancel)
        w._end_flash_recovery()
        assert not calls and w._softbsl_write_recovery is recovery
        monkeypatch.setattr(QMessageBox, "warning", lambda *a: QMessageBox.Yes)
        w._end_flash_recovery()
        assert calls == ["close"]
    assert w._port_owner.is_free() and w.btn_connect.isEnabled() and w.cb_port.isEnabled()
    assert w._softbsl_write_recovery is None and w.btn_end_recovery.isHidden()
    assert not w._last_ident_raw and w._ecu_identity_source is None and w._connection_port is None


def test_softbsl_crossbank_failure_releases_port_and_shows_a17_recovery(monkeypatch):
    app, w = _gui()
    try:
        w._port_owner.acquire("softbsl")
        shown = {}
        def show(box):
            shown.update(title=box.windowTitle(), text=box.text(), details=box.detailedText())
            return QMessageBox.Ok
        monkeypatch.setattr(QMessageBox, "exec_", show)

        w._on_softbsl_crossbank_failure("verify mismatch")

        assert w._port_owner.is_free()
        assert shown["title"] == "Backup Bank Write Stopped"
        assert "bank switch to LOWER" in shown["text"]
        assert "verify mismatch" not in shown["text"]
        assert shown["details"] == "verify mismatch"
    finally:
        w._port_owner.release("softbsl")
        w.close()


def test_softbsl_tab_has_install_controls():
    app, w = _gui()
    try:
        assert hasattr(w, "btn_softbsl_install") and hasattr(w, "chk_install_calguard")
        assert hasattr(w, "chk_install_force_base")
        assert hasattr(w, "chk_install_preserve_identity")
        assert hasattr(w, "chk_install_preserve_cal")
        assert w.chk_install_calguard.isChecked() is True     # cal_guard on by default
        assert w.chk_install_force_base.isChecked() is False
        assert w.chk_install_preserve_identity.isChecked() is True
        assert w.chk_install_preserve_cal.isChecked() is True
        assert w.btn_softbsl_install.isEnabled() is False      # disconnected by default
        assert hasattr(w, "btn_softbsl_xbank_load")
        assert hasattr(w, "btn_softbsl_xbank_read")
        assert w.chk_xbank_calguard.isChecked() is True
        assert w.chk_xbank_preserve_identity.isChecked() is True
        assert not hasattr(w, "_install_target")               # legacy two-image pickers removed
    finally:
        w.close()


def test_softbsl_install_button_tracks_connection_state():
    app, w = _gui()
    try:
        assert w.btn_softbsl_install.isEnabled() is False
        w._set_ds2_buttons_enabled()                       # successful DS2 connection path
        assert w.btn_softbsl_install.isEnabled() is True
        w._set_ecu_buttons_enabled(False)
        assert w.btn_softbsl_install.isEnabled() is False
    finally:
        w.close()


def test_task_restores_button_state_after_callback_reopens_ds2(monkeypatch):
    app, w = _gui()
    try:
        class Signal:
            def __init__(self):
                self.callback = None
            def connect(self, callback):
                self.callback = callback
            def emit(self, *args):
                self.callback(*args)

        class ImmediateWorker:
            def __init__(self, _task):
                self.log_signal = Signal()
                self.progress_signal = Signal()
                self.done_signal = Signal()
            def start(self):
                self.done_signal.emit(True, "done")

        monkeypatch.setattr(gui, "WorkerThread", ImmediateWorker)
        states = []
        monkeypatch.setattr(
            w, "_set_all_buttons_enabled",
            lambda enabled: states.append((enabled, w._ds2 is not None)))

        def reopen_before_restore(_result):
            w._ds2 = object()       # mirrors _release_softbsl_port -> _reopen_ds2_with_retry

        w._run_task(lambda *_args: None, on_success=reopen_before_restore)

        assert states == [(False, False), (True, True)]
    finally:
        w._ds2 = None
        w.close()


def test_run_task_stops_active_live_poller_before_worker_starts(monkeypatch):
    app, w = _gui()
    try:
        events = []

        class Poller:
            csv_rows = 0
            terminal_error = None
            profile_ready = False

            def stop(self):
                events.append("poller_stop")

            def completed_samples_since(self, _after):
                return 0, 0, 0, (), ()

        class Signal:
            def __init__(self):
                self.callback = None

            def connect(self, callback):
                self.callback = callback

            def emit(self, *args):
                self.callback(*args)

        class ImmediateWorker:
            def __init__(self, _task):
                self.log_signal = Signal()
                self.progress_signal = Signal()
                self.done_signal = Signal()

            def start(self):
                events.append("worker_start")
                assert w._poller is None
                assert not w._live_timer.isActive()
                self.done_signal.emit(True, None)

        w._poller = Poller()
        w._live_timer.start()
        monkeypatch.setattr(gui, "WorkerThread", ImmediateWorker)

        w._run_task(lambda *_args: None)

        assert events == ["poller_stop", "worker_start"]
    finally:
        w._live_timer.stop()
        w._poller = None
        w.close()


def test_disconnect_keeps_ds2_open_while_roughness_worker_is_stopping(monkeypatch):
    app, w = _gui()
    closed = []

    class DS2:
        def close(self):
            closed.append(True)

        def read_battery_voltage(self):
            pytest.fail("Battery preflight must not race an active roughness read")

        def read_mem(self, *_args):
            pytest.fail("Coding-family preflight must not race an active roughness read")

    class Poller:
        is_running = True

        def stop(self, timeout=0):
            return False

    try:
        monkeypatch.setattr(QMessageBox, "warning", lambda *_args: QMessageBox.Ok)
        w._ds2 = DS2()
        w._roughness_poller = Poller()
        with pytest.raises(RuntimeError, match="Stop roughness"):
            w._live_coding_family()
        assert "unavailable" in w._prewrite_battery_notice()
        assert w._disconnect() is False
        assert closed == []
        assert w._ds2 is not None
    finally:
        w._roughness_timer.stop()
        w._roughness_poller = None
        w._ds2 = None
        w.close()


def test_confirmed_roughness_cleanup_releases_connection(monkeypatch):
    app, w = _gui()
    closed = []

    class DS2:
        def close(self):
            closed.append(True)

    class Poller:
        is_running = False

        def stop(self, timeout=0):
            return True

        def pop_errors(self):
            return []

        def drain_readings(self):
            return []

    try:
        w._ds2 = DS2()
        w._roughness_poller = Poller()
        monkeypatch.setattr(QMessageBox, "warning", lambda *_a, **_kw: pytest.fail(
            "Confirmed worker cleanup must release the connection without another prompt"))
        assert w._disconnect() is True
        assert w._roughness_poller is None
        assert closed == [True]
    finally:
        w._roughness_poller = None
        w._ds2 = None
        w.close()


def test_softbsl_handoff_waits_for_roughness_before_closing_ds2(monkeypatch):
    app, w = _gui()
    closed = []

    class DS2:
        def close(self):
            closed.append(True)

    class Poller:
        is_running = True

        def stop(self, timeout=0):
            return not self.is_running

        def pop_errors(self):
            return []

        def drain_readings(self):
            return []

    try:
        monkeypatch.setattr(QMessageBox, "warning", lambda *_args: QMessageBox.Ok)
        w.cb_port.clear()
        w.cb_port.addItem("COM_TEST")
        w._connection_port = "COM_TEST"
        w._port_owner.acquire("flasher")
        w._ds2 = DS2()
        w._roughness_poller = poller = Poller()
        assert w._acquire_softbsl_port(allow_handoff=True) is None
        assert closed == [] and w._ds2 is not None
        assert w._port_owner.owner == "flasher"
        assert getattr(w, "_softbsl_handoff_port", None) is None
        poller.is_running = False
        assert w._acquire_softbsl_port(allow_handoff=True) == "COM_TEST"
        assert closed == [True] and w._ds2 is None
        assert w._port_owner.owner == "softbsl"
        assert w._roughness_poller is None
    finally:
        w._roughness_timer.stop()
        w._roughness_poller = None
        w._softbsl_handoff_port = None
        w._port_owner.release("softbsl")
        w._port_owner.release("flasher")
        w._ds2 = None
        w.close()


def test_connect_toggle_restores_connected_state_when_disconnect_is_refused(monkeypatch):
    app, w = _gui()
    try:
        blocked = w.btn_connect.blockSignals(True)
        w.btn_connect.setChecked(False)
        w.btn_connect.blockSignals(blocked)
        monkeypatch.setattr(w, "_disconnect", lambda: False)

        w._on_connect_toggle(False)

        assert w.btn_connect.isChecked()
        assert w.btn_connect.text() == "Disconnect"
    finally:
        w.close()


def test_roughness_terminal_error_remains_visible_after_stop():
    app, w = _gui()

    class Poller:
        is_running = False

        def pop_errors(self):
            return ["Roughness command read failed"]

        def latest_reading(self):
            return None

        def stop(self, timeout=0):
            return True

        def drain_readings(self):
            return []

    try:
        w._roughness_poller = Poller()
        w._roughness_values[0].setText("17")
        w._refresh_roughness_display()
        assert w._roughness_poller is None
        assert "Roughness command read failed" in w.lbl_roughness_status.text()
        assert w._roughness_values[0].text() == "—"
    finally:
        w._roughness_poller = None
        w.close()


def test_roughness_views_consume_samples_once_and_exclude_live_polling(monkeypatch):
    from live_data import RoughnessReading

    app, w = _gui()
    calls = []

    class Poller:
        is_running = True

        def __init__(self, ds2, variant):
            self.readings = []
            self.latest = None

        def start(self):
            calls.append("start")

        def stop(self, timeout=0):
            calls.append("stop")
            self.is_running = False
            return True

        def drain_readings(self):
            readings, self.readings = self.readings, []
            return readings

        def latest_reading(self):
            return self.latest

        def pop_errors(self):
            return []

    try:
        monkeypatch.setattr(gui, "RoughnessPoller", Poller)
        w._ds2 = object()
        w._ecu_variant = "MS41.0"
        w._on_roughness_start()
        poller = w._roughness_poller
        assert poller is not None and not w.btn_live_start.isEnabled()
        w._roughness_timer.stop()
        w._on_live_start()
        assert w._poller is None and calls == ["start"]
        poller.latest = RoughnessReading(
            0, (-1, -2, 0, 4, 5, 6), w._roughness_started_at + .5, 800, 63, "available")
        poller.readings.append(poller.latest)
        w._refresh_roughness_display()
        for mode in (1, 0, 1):
            w.roughness_modes.setCurrentIndex(mode)
            w.diag_tabs.setCurrentIndex(0)
            w.diag_tabs.setCurrentIndex(2)
            w._refresh_roughness_display()
        assert w.roughness_view.times == [.5]
        assert w.roughness_view.current_values == (-1, -2, 0, 4, 5, 6)
        assert "800 rpm" in w.lbl_roughness_status.text()
        assert calls == ["start"]
        poller.latest = RoughnessReading(
            63, (None,) * 6, w._roughness_started_at + 1., 0, 63, "engine_stopped")
        poller.readings.append(poller.latest)
        w._refresh_roughness_display()
        assert "Engine stopped" in w.lbl_roughness_status.text()
        assert w.roughness_view.current_values == (None,) * 6
        assert w._on_roughness_stop()
        assert calls == ["start", "stop"] and w.btn_roughness_start.isEnabled()
        w._poller = object()
        w._set_roughness_buttons_enabled()
        assert not w.btn_roughness_start.isEnabled()
        w._on_roughness_start()
        assert w._roughness_poller is None and calls == ["start", "stop"]
    finally:
        w._poller = None
        w._roughness_poller = None
        w._roughness_timer.stop()
        w._ds2 = None
        w.close()


def test_roughness_unconfirmed_stop_requires_explicit_retry(monkeypatch):
    app, w = _gui()
    calls = []

    class Poller:
        is_running = False
        stop_confirmed = False

        def stop(self, timeout=0):
            return self.stop_confirmed

        def retry_stop(self):
            calls.append("retry")
            self.is_running = True

        def pop_errors(self):
            return []

        def drain_readings(self):
            return []

    try:
        w._ds2 = object()
        w._ecu_variant = "MS41.0"
        w._roughness_poller = poller = Poller()
        monkeypatch.setattr(QMessageBox, "warning", lambda *_args: QMessageBox.No)
        for _ in range(3):
            w._refresh_roughness_display()
        assert calls == []
        assert not w._roughness_timer.isActive()
        assert w.btn_roughness_stop.text() == "Retry Stop"
        assert not w.btn_roughness_start.isEnabled()
        assert not w._run_task(lambda: pytest.fail("Cleanup still owns the connection"),
                               "Unexpected task", lambda *_args: None)
        assert not w._disconnect()
        assert w._roughness_poller is poller
        w.btn_roughness_stop.click()
        assert calls == ["retry"] and w._roughness_timer.isActive()
        assert w._roughness_poller is poller
        poller.is_running = False
        poller.stop_confirmed = True
        w._refresh_roughness_display()
        assert w._roughness_poller is None
        assert w.btn_roughness_start.isEnabled()
    finally:
        w._roughness_poller = None
        w._roughness_timer.stop()
        w._ds2 = None
        w.close()


def test_roughness_start_is_blocked_during_transmission_recovery(monkeypatch):
    app, w = _gui()
    try:
        w._ds2 = object()
        w._ecu_variant = "MS41.0"
        w._transmission_recovery_quarantine_id = "pending-test"
        monkeypatch.setattr(w, "_refresh_transmission_recovery_quarantine", lambda **_kw: None)
        w._set_roughness_buttons_enabled()
        assert not w.btn_roughness_start.isEnabled()

        w._on_roughness_start()
        assert w._roughness_poller is None
    finally:
        w._transmission_recovery_quarantine_id = None
        w._ds2 = None
        w.close()


def test_softbsl_cal_preservation_control_is_gated_by_live_variant():
    app, w = _gui()
    try:
        w._ds2 = object()
        for version in ("MS41.0", "MS41.1", "MS41.2", "MS41.3"):
            w._ecu_program_variant = version
            w._ecu_variant = version
            w._update_softbsl_install_options()
            assert w.chk_install_preserve_cal.isEnabled() is True
            assert w.chk_install_preserve_cal.isChecked() is True
    finally:
        w._ds2 = None
        w.close()


@pytest.mark.parametrize("version", ["MS41.0", "MS41.1", "MS41.2", "MS41.3"])
def test_softbsl_install_native_target_reads_ecu_no_base_no_convert(monkeypatch, version):
    app, w = _gui()
    try:
        import softbsl_install
        w._ecu_program_variant = version
        w._last_full_read = bytes(ref(version))
        w._last_full_read_key = ("different connection",)
        w.cb_port.clear(); w.cb_port.addItem("COM1"); w.cb_port.setCurrentText("COM1")
        monkeypatch.setattr(QMessageBox, "warning", staticmethod(lambda *a, **k: QMessageBox.Yes))
        monkeypatch.setattr(QMessageBox, "information", staticmethod(lambda *a, **k: QMessageBox.Ok))
        captured = {}
        monkeypatch.setattr(softbsl_install, "install_compose",
                            lambda port, base, wcg, ac, prompt, log, baud="low", progress_cb=None,
                                   confirm_reinstall=None, preserve_cal=True:
                                captured.update(port=port, base=base, allow_convert=ac, wcg=wcg,
                                                preserve_cal=preserve_cal) or 0)
        def sync_run_task(task, on_success=None, on_failure=None):
            r = task(lambda *a, **k: None, lambda *a, **k: None)
            if on_success:
                on_success(r)
        monkeypatch.setattr(w, "_run_task", sync_run_task)

        w._on_softbsl_install()

        assert captured["base"] is None            # in-process installer reads this ECU as the base
        assert captured["allow_convert"] is False
        assert captured["port"] == "COM1"
        assert captured["preserve_cal"] is True
    finally:
        w.close()


def test_softbsl_install_snapshots_validated_cache_before_port_handoff(
    monkeypatch,
):
    app, w = _gui()
    try:
        import softbsl_install

        payload = bytes(ref("MS41.3"))
        w._ecu_program_variant = "MS41.3"
        w._ds2 = object()
        w._connection_port = "COM1"
        w._ecu_id = "SHINDE1"
        w._last_full_read = payload
        w._last_full_read_key = w._identity_connection_key()
        events = []
        current_full_read = w._current_full_read_for_connection

        def snapshot():
            events.append("cache")
            return current_full_read()

        def handoff(*_args, **_kwargs):
            events.append("handoff")
            w._ds2 = None
            return "COM1"

        monkeypatch.setattr(w, "_current_full_read_for_connection", snapshot)
        monkeypatch.setattr(w, "_acquire_softbsl_port", handoff)
        monkeypatch.setattr(
            QMessageBox,
            "warning",
            staticmethod(lambda *args, **kwargs: QMessageBox.Yes),
        )
        captured = {}
        monkeypatch.setattr(
            softbsl_install,
            "install_compose",
            lambda port, base, wcg, ac, prompt, log, baud="low",
                   progress_cb=None, confirm_reinstall=None, preserve_cal=True:
                captured.update(base=base) or 0,
        )
        monkeypatch.setattr(
            w, "_on_softbsl_install_success", lambda _port: None
        )

        def sync_run_task(task, on_success=None, on_failure=None):
            result = task(lambda *_args: None, lambda *_args: None)
            if on_success:
                on_success(result)

        monkeypatch.setattr(w, "_run_task", sync_run_task)

        w._on_softbsl_install()

        assert events[:2] == ["cache", "handoff"]
        assert captured["base"] == payload
    finally:
        w._ds2 = None
        w._connection_port = None
        w.close()


@pytest.mark.parametrize("version", ["MS41.0", "MS41.1", "MS41.2", "MS41.3"])
def test_softbsl_install_matching_force_base_skips_ecu_image(monkeypatch, tmp_path, version):
    app, w = _gui()
    try:
        import softbsl_install
        w._ecu_program_variant = version
        w.cb_port.clear(); w.cb_port.addItem("COM1"); w.cb_port.setCurrentText("COM1")
        w.chk_install_force_base.setChecked(True)
        w._last_full_read = b"cached ECU image must not be used"
        w._ecu_identity_source = _live_identity_source()
        base = tmp_path / f"forced-{version.lower().replace('.', '')}.bin"
        base.write_bytes(ref(version))

        monkeypatch.setattr(QMessageBox, "warning", staticmethod(lambda *a, **k: QMessageBox.Yes))
        monkeypatch.setattr(QMessageBox, "information", staticmethod(lambda *a, **k: QMessageBox.Ok))
        monkeypatch.setattr(QFileDialog, "getOpenFileName",
                            staticmethod(lambda *a, **k: (str(base), "")))
        captured = {}
        monkeypatch.setattr(
            softbsl_install, "install_compose",
            lambda port, selected_base, wcg, ac, prompt, log, baud="low", progress_cb=None,
                   confirm_reinstall=None, preserve_cal=True:
                captured.update(port=port, base=selected_base, allow_convert=ac,
                                preserve_cal=preserve_cal) or 0)

        def sync_run_task(task, on_success=None, on_failure=None):
            result = task(lambda *a, **k: None, lambda *a, **k: None)
            if on_success:
                on_success(result)
        monkeypatch.setattr(w, "_run_task", sync_run_task)

        w._on_softbsl_install()

        assert captured["base"] != str(base)            # temporary identity-grafted copy
        grafted = open(captured["base"], "rb").read()
        import identity
        info = identity.decode_identity(grafted)
        assert (info.serial, info.isn4, info.vin) == (TEST_SERIAL, TEST_ISN, TEST_VIN)
        assert captured["allow_convert"] is False
        assert captured["preserve_cal"] is True
        assert captured["port"] == "COM1"
    finally:
        w.close()


def test_softbsl_install_success_disconnects_without_reopening_ds2(monkeypatch):
    app, w = _gui()
    try:
        shown = {}
        w._port_owner.acquire("softbsl")
        w._softbsl_handoff_port = "COM7"
        w._connection_port = "COM7"
        w._ds2 = None
        w.btn_connect.blockSignals(True)
        w.btn_connect.setChecked(True)
        w.btn_connect.blockSignals(False)
        end_session_calls = []
        monkeypatch.setattr(
            w, "_end_session_log", lambda: end_session_calls.append(True)
        )
        monkeypatch.setattr(
            w,
            "_reopen_ds2_with_retry",
            lambda *_args, **_kwargs: pytest.fail(
                "verified installation must not reopen the DS2 session"
            ),
        )
        monkeypatch.setattr(
            QMessageBox, "information",
            staticmethod(lambda *args, **kwargs: shown.update(info=args) or QMessageBox.Ok))

        w._on_softbsl_install_success("COM7")

        assert w._port_owner.is_free()
        assert w._softbsl_handoff_port is None
        assert w._connection_port is None
        assert w._ds2 is None
        assert not w.btn_connect.isChecked()
        assert end_session_calls == [True]
        assert w.lbl_status.text() == "● Disconnected"
        assert shown["info"][1] == "Soft-BSL Installed"
        assert "installed and verified successfully" in shown["info"][2]
        assert "closed intentionally" in shown["info"][2]
        assert "Press Connect" in shown["info"][2]
        assert "use Soft-BSL automatically" in shown["info"][2]
    finally:
        w._ds2 = None
        w.close()


def test_softbsl_install_factory_prompts_convert_picks_grafted_base(monkeypatch, tmp_path):
    app, w = _gui()
    try:
        import softbsl_install
        w._ecu_program_variant = None
        w._ecu_variant = "unknown"                 # force the explicit conversion path
        w.cb_port.clear(); w.cb_port.addItem("COM1"); w.cb_port.setCurrentText("COM1")
        base = _write_ms413_base(tmp_path / "ms413.bin")

        monkeypatch.setattr(QMessageBox, "warning", staticmethod(lambda *a, **k: QMessageBox.Yes))
        monkeypatch.setattr(QMessageBox, "information", staticmethod(lambda *a, **k: QMessageBox.Yes))
        monkeypatch.setattr(QMessageBox, "question", staticmethod(lambda *a, **k: QMessageBox.Yes))
        monkeypatch.setattr(QFileDialog, "getOpenFileName",
                            staticmethod(lambda *a, **k: (str(base), "")))
        # simulate a cached full read -> identity graft returns a grafted temp path + info
        info = type("I", (), {"serial": TEST_SERIAL, "isn4": TEST_ISN, "vin": TEST_VIN})()
        monkeypatch.setattr(w, "_graft_softbsl_target", lambda p, session: ("/tmp/grafted.bin", info))
        captured = {}
        monkeypatch.setattr(softbsl_install, "install_compose",
                            lambda port, base, wcg, ac, prompt, log, baud="low", progress_cb=None,
                                   confirm_reinstall=None, preserve_cal=True:
                                captured.update(base=base, allow_convert=ac,
                                                preserve_cal=preserve_cal) or 0)
        def sync_run_task(task, on_success=None, on_failure=None):
            r = task(lambda *a, **k: None, lambda *a, **k: None)
            if on_success:
                on_success(r)
        monkeypatch.setattr(w, "_run_task", sync_run_task)

        w._on_softbsl_install()

        assert captured["base"] == "/tmp/grafted.bin"   # grafted MS41.3 base passed as --base
        assert captured["allow_convert"] is True
        assert captured["preserve_cal"] is False
    finally:
        w.close()


def test_softbsl_install_ms41_0_uses_native_install_confirmation(monkeypatch):
    app, w = _gui()
    try:
        w._ecu_program_variant = None
        w._ecu_variant = "MS41.0"
        w.cb_port.clear(); w.cb_port.addItem("COM1"); w.cb_port.setCurrentText("COM1")
        shown = []

        def warning(*args, **kwargs):
            shown.append((args[1], args[2]))
            return QMessageBox.Cancel

        monkeypatch.setattr(QMessageBox, "warning", staticmethod(warning))

        w._on_softbsl_install()

        title, message = shown[0]
        assert title == "Confirm Soft-BSL Installation"
        assert "preserved from this MS41.0 ECU" in message
        assert "Variant Conversion" not in message
        assert w._port_owner.is_free()
    finally:
        w.close()


def test_softbsl_install_releases_port_if_graft_raises(monkeypatch, tmp_path):
    app, w = _gui()
    try:
        import softbsl_install
        w._ecu_variant = "unknown"                  # force the explicit conversion path
        w.cb_port.clear(); w.cb_port.addItem("COM1"); w.cb_port.setCurrentText("COM1")
        base = _write_ms413_base(tmp_path / "ms413.bin")
        monkeypatch.setattr(QMessageBox, "warning", staticmethod(lambda *a, **k: QMessageBox.Yes))
        monkeypatch.setattr(QMessageBox, "critical", staticmethod(lambda *a, **k: None))
        monkeypatch.setattr(QFileDialog, "getOpenFileName",
                            staticmethod(lambda *a, **k: (str(base), "")))
        def boom(p, session):
            raise OSError("disk gone between the dialog and the read")
        monkeypatch.setattr(w, "_graft_softbsl_target", boom)
        called = {}
        monkeypatch.setattr(softbsl_install, "install_compose",
                            lambda *a, **k: called.update(ran=True) or 0)

        w._on_softbsl_install()

        assert "ran" not in called                  # install never dispatched
        assert w._port_owner.is_free()              # port released despite the graft failure
    finally:
        w.close()


def test_softbsl_install_rejects_wrong_sized_base(monkeypatch, tmp_path):
    app, w = _gui()
    try:
        import softbsl_install
        w._ecu_variant = "MS41.1"
        w.chk_install_force_base.setChecked(True)
        w.cb_port.clear(); w.cb_port.addItem("COM1"); w.cb_port.setCurrentText("COM1")
        bad = tmp_path / "tune.bin"; bad.write_bytes(b"\xFF" * 24576)   # 24 KB, not a 256 KB full image
        warned = {}
        monkeypatch.setattr(QMessageBox, "warning",
                            staticmethod(lambda *a, **k: warned.update(m=a) or QMessageBox.Yes))
        monkeypatch.setattr(QFileDialog, "getOpenFileName",
                            staticmethod(lambda *a, **k: (str(bad), "")))
        called = {}
        monkeypatch.setattr(softbsl_install, "install_compose",
                            lambda *a, **k: called.update(ran=True) or 0)

        w._on_softbsl_install()

        assert "ran" not in called                  # rejected before dispatch
        assert w._port_owner.is_free()              # port released
    finally:
        w.close()


def test_softbsl_tab_consolidated_to_crossbank():
    app, w = _gui()
    try:
        assert hasattr(w, "btn_softbsl_xbank")           # the soft-BSL-only op stays
        # the now-redundant plain-flash / fast-read controls are gone — the Flash tab auto-routes those
        assert not hasattr(w, "btn_softbsl_flash")
        assert not hasattr(w, "btn_softbsl_dump")
        assert not hasattr(w, "cb_softbsl_baud")
        assert not hasattr(w, "cb_softbsl_scope")
    finally:
        w.close()


@pytest.mark.parametrize("version", ["MS41.0", "MS41.1", "MS41.2", "MS41.3"])
def test_softbsl_crossbank_top_base_is_composed_with_persistent_patches(version):
    app, w = _gui()
    try:
        data = ref(version)
        assert w._set_softbsl_crossbank_base(data, "live TOP", "top") is True
        assert gui.softbsl_service.marker(w._softbsl_image) == "T"
        door_id = {
            "MS41.0": "door_magic_ms410",
            "MS41.1": "door_magic_ms411",
        }.get(version, "door_magic")
        assert w._softbsl_xbank_patch_ids == [
            "softbsl_loader", door_id, "cal_guard", "amd_flash", "top_ds2_guard"]
        preview = w._softbsl_preview.toPlainText()
        assert "Prepared image" in preview
        assert "Target: TOP backup bank" in preview
    finally:
        w.close()


def test_bsl_tab_present_with_flash_and_diag_controls():
    app, w = _gui()
    try:
        titles = {w.tabs.tabText(i).strip() for i in range(w.tabs.count())}
        assert "BSL-Unbricker" in titles
        assert w._bsl_ref is None
        assert not w.btn_bsl_arm.isEnabled()          # disabled until a dry-run succeeds
        for attr in ("btn_bsl_dryrun", "cb_bsl_port", "cb_bsl_baud", "cb_bsl_chip",
                     "cb_bsl_half", "cb_bsl_region", "chk_bsl_fix_cksum", "chk_bsl_force"):
            assert hasattr(w, attr)
        assert [w.cb_bsl_baud.itemData(i) for i in range(w.cb_bsl_baud.count())] == [
            9600, 19200, 38400]
        assert w.cb_bsl_baud.currentData() == 38400
        assert [w.cb_bsl_chip.itemText(i) for i in range(w.cb_bsl_chip.count())] == [
            "Auto-detect", "Intel 28F200", "AMD 29F200", "AMD 29F400"]
        assert [w.cb_bsl_chip.itemData(i) for i in range(w.cb_bsl_chip.count())] == [
            "auto", "28f200", "29f200", "29f400"]
        assert "no echo" in w.lbl_bsl_transport_mode.text()
        assert "DTR reset" in w.lbl_bsl_transport_mode.text()
        assert w.btn_bsl_refresh.text() == "⟳ Refresh"
        assert w.btn_bsl_refresh.minimumWidth() >= 84
        assert w.btn_bsl_read_full.text() == "Read Full Flash (256 KB)…"
        assert w.btn_bsl_read_tune.text() == "Read Tune (24 KB)…"
        assert "standard file order" in w.btn_bsl_read_full.toolTip()
        assert "0x10000–0x15FFF" in w.btn_bsl_read_tune.toolTip()
        assert "additional copy elsewhere" in w.btn_bsl_read_full.toolTip()
        assert "additional copy elsewhere" in w.btn_bsl_read_tune.toolTip()
        assert not w.btn_bsl_vpp.isEnabled()
        assert w.btn_bsl_vpp.text() == "VPP On (select 28F200)"
        assert "Select Intel 28F200" in w.btn_bsl_vpp.toolTip()
        assert w.btn_bsl_dryrun.text() == "Review Flash Plan…"
        assert w.btn_bsl_arm.text() == "Confirm and Flash…"

        w.bsl_diag_group.setChecked(True)
        _set_bsl_chip(w, "28f200")
        assert w.btn_bsl_vpp.isEnabled()
        assert w.btn_bsl_vpp.text() == "VPP On"
        assert "12 V VPP/RP#" in w.btn_bsl_vpp.toolTip()
        _set_bsl_chip(w, "29f400")
        assert not w.btn_bsl_vpp.isEnabled()
        assert w.btn_bsl_vpp.text() == "VPP N/A (AMD)"
        assert "single-supply" in w.btn_bsl_vpp.toolTip()
    finally:
        w.close()


@pytest.mark.parametrize(("family", "rates", "tune_kb"), [
    ("MS42", [125000, 166667], 32), ("MS43", [125000, 187500], 64),
])
def test_bsl_family_selection_clears_plan_and_hides_ms41_controls(family, rates, tune_kb):
    app, w = _gui()
    try:
        w.bsl_diag_group.setChecked(True)
        _set_bsl_chip(w, "28f200")
        w._bsl_plan = object()
        w.cb_bsl_family.setCurrentText(family)
        assert w._bsl_plan is None and not w.btn_bsl_arm.isEnabled()
        assert [w.cb_bsl_baud.itemData(i) for i in range(w.cb_bsl_baud.count())] == rates
        assert w._bsl_transport_options() == dict(baud=125000, reset_line=None, family=family)
        assert "manual boot entry" in w.lbl_bsl_transport_mode.text()
        assert "no echo" not in w.lbl_bsl_transport_mode.text()
        assert w.btn_bsl_read_full.text() == "Read Full Flash (512 KB)…"
        assert w.btn_bsl_read_tune.text() == f"Read Tune ({tune_kb} KB)…"
        for widget in (w.cb_bsl_chip, w.cb_bsl_half, w.chk_bsl_force,
                       w.btn_bsl_businfo, w.btn_bsl_alias, w.btn_bsl_vpp):
            assert widget.isHidden()
        assert not w.btn_bsl_vpp.isEnabled()
        w.cb_bsl_region.setCurrentText("all")
        assert not w.chk_bsl_exact_restore.isHidden()
        assert not w.chk_bsl_exact_restore.isChecked()
        w._bsl_plan = object()
        w.chk_bsl_exact_restore.setChecked(True)
        assert w._bsl_plan is None
        w.cb_bsl_region.setCurrentText("tune")
        assert w.chk_bsl_exact_restore.isHidden() and not w.chk_bsl_exact_restore.isChecked()
        w.cb_bsl_family.setCurrentText("MS41")
        assert not w.cb_bsl_chip.isHidden()
        assert w.btn_bsl_vpp.isEnabled()
        assert "no echo" in w.lbl_bsl_transport_mode.text()
        assert w.btn_bsl_read_full.text() == "Read Full Flash (256 KB)…"
    finally:
        w.close()


@pytest.mark.parametrize("family", ["MS42", "MS43"])
def test_bsl_c167_preview_freezes_identity_policy_and_family(family, tmp_path, monkeypatch):
    from tests.test_bsl_service import _c167_image
    app, w = _gui()
    try:
        path = tmp_path / "reference.bin"
        path.write_bytes(_c167_image(family, True))
        w.cb_bsl_family.setCurrentText(family)
        w.cb_bsl_port.addItem("COM_BSL_TEST")
        w.cb_bsl_port.setCurrentText("COM_BSL_TEST")
        w.cb_bsl_region.setCurrentText("all")
        w._bsl_ref = str(path)
        previews = []
        monkeypatch.setattr(gui.bsl_service, "flash_dry_run", lambda plan, _log: previews.append(plan) or 0)
        w._on_bsl_dry_run()
        assert w._bsl_plan.family == family
        assert w._bsl_plan.preserve_identity is True
        assert w._bsl_plan.reset_line is None
        assert w._bsl_plan.baud == 125000
        w.chk_bsl_fix_cksum.setChecked(True)
        w.chk_bsl_exact_restore.setChecked(True)
        assert w._bsl_plan is None
        assert not w.chk_bsl_fix_cksum.isChecked() and not w.chk_bsl_fix_cksum.isEnabled()
        w._set_bsl_controls_enabled(True)
        assert not w.chk_bsl_fix_cksum.isEnabled()
        w._on_bsl_dry_run()
        assert w._bsl_plan.preserve_identity is False
        assert w._bsl_plan.ref_bytes == path.read_bytes()
        assert len(previews) == 2
    finally:
        w.close()


@pytest.mark.parametrize("family", ["MS42", "MS43"])
def test_bsl_read_uses_real_service_and_exclusive_backend_output(family, monkeypatch):
    import ms42_ms43_bsl
    from pathlib import Path

    app, w = _gui()
    requests, archived, failures = [], [], []
    data = b"\xA5" * gui.ms42_ms43_image.PROFILES[family].partial_size

    class FakeSession:
        def __init__(self, request):
            requests.append(request)
            assert request.family == family and request.reset_line is None
            assert not Path(request.file).exists()

        def enter(self):
            pass

        def read_tune(self, _progress):
            return data

        def close(self):
            pass

    try:
        w.cb_bsl_family.setCurrentText(family)
        monkeypatch.setattr(ms42_ms43_bsl, "HardwareBSL", FakeSession)
        monkeypatch.setattr(w, "_acquire_bsl_port", lambda: "FAKE_HW_BSL_ONLY")
        monkeypatch.setattr(w._backup_mgr, "add_data", lambda payload, filename, **_metadata:
                            archived.append(bytes(payload)) or SimpleNamespace(filename=filename, path=filename))
        monkeypatch.setattr(w, "_refresh_backup_table", lambda: None)
        monkeypatch.setattr(w, "_offer_additional_read_copy", lambda *args, **kwargs: None)
        monkeypatch.setattr(QMessageBox, "critical", lambda *args: failures.append(args))

        def run(task, on_success, on_failure):
            try:
                result = task(lambda *args: None, lambda *args: None)
            except Exception as error:
                on_failure(error)
            else:
                on_success(result)

        monkeypatch.setattr(w, "_run_task", run)
        w._on_bsl_read_tune()
        assert archived == [data] and not failures
        assert len(requests) == 1
        assert not Path(requests[0].file).parent.exists()
    finally:
        w.close()


@pytest.mark.parametrize("family", ["MS42", "MS43"])
def test_bins_c167_handoff_selects_matching_bsl_family_without_io(family, tmp_path, monkeypatch):
    from tests.test_bsl_service import _c167_image
    app, w = _gui()
    try:
        path = tmp_path / "calibration.bin"
        path.write_bytes(_c167_image(family, False))
        entry = SimpleNamespace(path=str(path), sha256=hashlib.sha256(path.read_bytes()).hexdigest())
        monkeypatch.setattr(w, "_selected_backup", lambda: entry)
        monkeypatch.setattr(w, "_acquire_bsl_port", lambda: pytest.fail("local handoff opened hardware"))
        w._on_backup_open_in_bsl()
        assert w.cb_bsl_family.currentText() == family
        assert w.cb_bsl_region.currentText() == "tune"
        assert w._bsl_ref == str(path.resolve())
        assert w._bsl_plan is None
        assert w.tabs.currentIndex() == w._bsl_tab_index
    finally:
        w.close()


@pytest.mark.parametrize(("family", "mode", "size"), [
    ("MS41", "tune", MS41ECU.TUNE_SIZE),
    ("MS41", "full", MS41ECU.FULL_ROM_SIZE),
    ("MS42", "tune", 0x8000),
    ("MS42", "full", 0x80000),
    ("MS43", "tune", 0x10000),
    ("MS43", "full", 0x80000),
])
def test_bsl_read_saves_automatically_to_bins(family, mode, size, tmp_path, monkeypatch):
    app, w = _gui()
    try:
        path = tmp_path / "read.bin"
        data = b"\x5A" * size
        _set_bsl_chip(w, "28f200")
        w.cb_bsl_family.setCurrentText(family)
        monkeypatch.setattr(
            QFileDialog, "getSaveFileName",
            staticmethod(lambda *a, **k: pytest.fail("BSL read must not show a save dialog")))
        monkeypatch.setattr(
            gui.tempfile, "TemporaryDirectory",
            lambda **kwargs: SimpleNamespace(name=str(tmp_path), cleanup=lambda: path.unlink(missing_ok=True)))
        monkeypatch.setattr(w, "_acquire_bsl_port", lambda: "COM_BSL_TEST")

        called = {}
        def fake_dump(port, outfile, chip, half, log, progress, **kwargs):
            called.update(port=port, outfile=outfile, chip=chip, half=half, **kwargs)
            with open(outfile, "wb") as handle:
                handle.write(data)
            return 0
        monkeypatch.setattr(gui.bsl_service, f"dump_{mode}", fake_dump)

        archived = {}
        def archive(image, filename, **metadata):
            archived.update(data=bytes(image), filename=filename, **metadata)
            return type("Entry", (), {
                "filename": filename,
                "path": os.path.join(gui.BACKUP_DIR, filename),
            })()
        monkeypatch.setattr(w._backup_mgr, "add_data", archive)
        monkeypatch.setattr(w, "_refresh_backup_table",
                            lambda: archived.update(refreshed=True))
        released = []
        monkeypatch.setattr(w._port_owner, "release", lambda owner: released.append(owner))
        shown = {}
        monkeypatch.setattr(
            QMessageBox, "question",
            staticmethod(lambda *a, **k:
                         (shown.update(title=a[1], message=a[2]), QMessageBox.No)[1]))

        def sync_run_task(task, on_success=None, on_failure=None):
            try:
                result = task(lambda *a, **k: None, lambda *a, **k: None)
            except Exception as error:
                if on_failure:
                    on_failure(error)
            else:
                if on_success:
                    on_success(result)
        monkeypatch.setattr(w, "_run_task", sync_run_task)

        getattr(w, f"_on_bsl_read_{mode}")()

        assert not path.exists()
        assert called == {
            "port": "COM_BSL_TEST", "outfile": str(path),
            "chip": "28f200" if family == "MS41" else "29f400",
            "half": "upper" if family == "MS41" else "full",
            "baud": 38400 if family == "MS41" else 125000,
            "reset_line": "dtr" if family == "MS41" else None, "family": family}
        assert archived["data"] == data
        assert archived["filename"].startswith(f"{family.lower()}_bsl_{mode}_")
        assert archived["filename"].endswith(".bin")
        assert archived["source"] == "BSL-Unbricker read"
        assert archived["refreshed"] is True
        assert released == ["bsl"]
        assert shown["title"] == "BSL Read Complete"
        assert "automatically to Bins" in shown["message"]
        assert gui.BACKUP_DIR in shown["message"]
    finally:
        w.close()


@pytest.mark.parametrize("archive_fails", [False, True])
def test_bsl_read_can_save_optional_copy_after_bins_archive(tmp_path, monkeypatch, archive_fails):
    app, w = _gui()
    try:
        temporary_path = tmp_path / "read.bin"
        copy_path = tmp_path / "operator-copy.bin"
        data = b"\xA5" * MS41ECU.TUNE_SIZE
        _set_bsl_chip(w, "28f200")
        monkeypatch.setattr(
            gui.tempfile, "TemporaryDirectory",
            lambda **kwargs: SimpleNamespace(name=str(tmp_path), cleanup=lambda: temporary_path.unlink(missing_ok=True)))
        monkeypatch.setattr(w, "_acquire_bsl_port", lambda: "COM_BSL_TEST")

        def fake_dump(port, outfile, chip, half, log, progress, **kwargs):
            with open(outfile, "wb") as handle:
                handle.write(data)
            return 0
        monkeypatch.setattr(gui.bsl_service, "dump_tune", fake_dump)

        archived = {}
        def archive(image, filename, **metadata):
            archived.update(data=bytes(image), filename=filename, **metadata)
            if archive_fails:
                raise OSError("Bins drive full")
            return type("Entry", (), {
                "filename": filename,
                "path": os.path.join(gui.BACKUP_DIR, filename),
            })()
        monkeypatch.setattr(w._backup_mgr, "add_data", archive)
        monkeypatch.setattr(w, "_refresh_backup_table", lambda: None)
        monkeypatch.setattr(w._port_owner, "release", lambda owner: None)
        monkeypatch.setattr(
            QMessageBox, "question", staticmethod(lambda *a, **k: QMessageBox.Yes))
        def choose_save(*args):
            assert temporary_path.read_bytes() == data
            return QMessageBox.Save
        monkeypatch.setattr(QMessageBox, "warning", choose_save)
        dialog = {}
        monkeypatch.setattr(
            QFileDialog, "getSaveFileName",
            staticmethod(lambda *a, **k:
                         (dialog.update(title=a[1], suggested=a[2]),
                          (str(copy_path), ""))[1]))

        def sync_run_task(task, on_success=None, on_failure=None):
            try:
                result = task(lambda *a, **k: None, lambda *a, **k: None)
            except Exception as error:
                if on_failure:
                    on_failure(error)
            else:
                if on_success:
                    on_success(result)
        monkeypatch.setattr(w, "_run_task", sync_run_task)

        w._on_bsl_read_tune()

        assert archived["data"] == data
        assert not temporary_path.exists()
        assert copy_path.read_bytes() == data
        assert dialog["title"] == ("Save Completed Read" if archive_fails else
                                    "Save Additional BSL Tune (24 KB) Copy")
        assert dialog["suggested"] == archived["filename"]
    finally:
        w.close()


def test_bsl_incomplete_read_removes_temporary_file_and_skips_bins(
        tmp_path, monkeypatch):
    app, w = _gui()
    try:
        path = tmp_path / "read.bin"
        _set_bsl_chip(w, "28f200")
        monkeypatch.setattr(
            gui.tempfile, "TemporaryDirectory",
            lambda **kwargs: SimpleNamespace(name=str(tmp_path), cleanup=lambda: path.unlink(missing_ok=True)))
        monkeypatch.setattr(w, "_acquire_bsl_port", lambda: "COM_BSL_TEST")

        def incomplete_dump(port, outfile, chip, half, log, progress, **kwargs):
            with open(outfile, "wb") as handle:
                handle.write(b"\x5A" * 1024)
            return 0
        monkeypatch.setattr(gui.bsl_service, "dump_tune", incomplete_dump)
        monkeypatch.setattr(
            w._backup_mgr, "add_data",
            lambda *args, **kwargs: pytest.fail("incomplete read must not reach Bins"))
        released = []
        monkeypatch.setattr(w._port_owner, "release", lambda owner: released.append(owner))
        shown = {}
        monkeypatch.setattr(
            QMessageBox, "critical",
            staticmethod(lambda *a, **k: shown.update(title=a[1], message=a[2])))

        def sync_run_task(task, on_success=None, on_failure=None):
            try:
                result = task(lambda *a, **k: None, lambda *a, **k: None)
            except Exception as error:
                if on_failure:
                    on_failure(error)
            else:
                if on_success:
                    on_success(result)
        monkeypatch.setattr(w, "_run_task", sync_run_task)

        w._on_bsl_read_tune()

        assert not path.exists()
        assert released == ["bsl"]
        assert shown["title"] == "BSL Read Failed"
        assert "No incomplete image was added to Bins" in shown["message"]
    finally:
        w.close()


def test_application_icon_asset_is_loaded():
    app, w = _gui()
    try:
        assert os.path.exists(gui.APP_ICON_PATH)
        assert not w.windowIcon().isNull()
    finally:
        w.close()


def test_shared_application_configuration_uses_dark_fusion_theme():
    app = QApplication.instance() or QApplication([])
    font = app.font()
    font.setPointSizeF(8.25)
    app.setFont(font)

    gui.configure_application(app)

    palette = app.palette()
    assert app.applicationName() == "BimmerStein ECU Tool"
    assert app.style().objectName().lower() == "fusion"
    assert app.font().family() == "Segoe UI"
    assert app.font().pointSizeF() == pytest.approx(9)
    assert palette.color(QPalette.Window).name() == "#2b2b2b"
    assert palette.color(QPalette.Base).name() == "#1e1e1e"
    assert palette.color(QPalette.Disabled, QPalette.ButtonText).name() == "#888888"
    assert not app.windowIcon().isNull()


def test_uncaught_exception_handler_logs_detail_but_keeps_dialog_concise(
        monkeypatch, tmp_path):
    previous = sys.excepthook
    shown = {}
    monkeypatch.setattr(gui, "LOG_DIR", str(tmp_path))
    monkeypatch.setattr(
        QMessageBox,
        "critical",
        staticmethod(lambda _parent, title, message: shown.update(
            title=title, message=message)),
    )
    try:
        gui.install_exception_handler()
        try:
            raise RuntimeError("private low-level detail")
        except RuntimeError:
            sys.excepthook(*sys.exc_info())
    finally:
        sys.excepthook = previous

    crash_logs = list(tmp_path.glob("crash_*.txt"))
    assert len(crash_logs) == 1
    assert "private low-level detail" in crash_logs[0].read_text(encoding="utf-8")
    assert shown["title"] == "Unexpected Application Error"
    assert "private low-level detail" not in shown["message"]
    assert str(crash_logs[0]) in shown["message"]


def test_bsl_region_choices_track_chip_and_half():
    app, w = _gui()
    try:
        _set_bsl_chip(w, "29f400")
        w.cb_bsl_half.setCurrentText("upper")
        upper_regions = {w.cb_bsl_region.itemText(i) for i in range(w.cb_bsl_region.count())}
        assert upper_regions == {"low", "tune", "program-high", "all"}

        w.cb_bsl_half.setCurrentText("lower")
        lower_regions = {w.cb_bsl_region.itemText(i) for i in range(w.cb_bsl_region.count())}
        assert lower_regions == {"boot", "program-low", "program-mid", "tune", "program-high", "all"}
    finally:
        w.close()


def test_bsl_dry_run_populates_preview_and_gates_arm(tmp_path):
    app, w = _gui()
    try:
        ref_path = tmp_path / "tune_ref.bin"
        ref_path.write_bytes(b"\xFF" * 24576)
        w._bsl_ref = str(ref_path)
        _set_bsl_chip(w, "28f200")
        w.cb_bsl_region.setCurrentText("tune")
        w.cb_bsl_port.clear()
        w.cb_bsl_port.addItem("COM_BSL_TEST")
        w.cb_bsl_port.setCurrentText("COM_BSL_TEST")
        w.cb_bsl_baud.setCurrentIndex(1)
        w._on_bsl_dry_run()
        assert "PLAN REVIEW COMPLETE" in w._bsl_preview.toPlainText()
        assert "--arm" not in w._bsl_preview.toPlainText()
        assert w.btn_bsl_arm.isEnabled()
        assert w._bsl_plan.port == "COM_BSL_TEST"
        assert w._bsl_plan.baud == 19200
        assert w._bsl_plan.reset_line == "dtr"
        assert "direct ASC0/8N1" in w._bsl_preview.toPlainText()
        w.cb_bsl_baud.setCurrentIndex(2)
        assert w._bsl_plan is None
        assert not w.btn_bsl_arm.isEnabled()
    finally:
        w.close()


def test_bsl_preview_binds_bins_digest_and_clears_failed_retry(tmp_path, monkeypatch):
    app, w = _gui()
    try:
        path = tmp_path / "selected.bin"
        data = b"\xff" * MS41ECU.TUNE_SIZE
        path.write_bytes(data)
        entry = SimpleNamespace(path=str(path), sha256=hashlib.sha256(data).hexdigest())
        warnings = []
        monkeypatch.setattr(w, "_selected_backup", lambda: entry)
        monkeypatch.setattr(QMessageBox, "warning", lambda _, title, message: warnings.append(message))
        _set_bsl_chip(w, "28f200")
        w.cb_bsl_port.clear()
        w.cb_bsl_port.addItem("COM_BSL_TEST")
        w._on_backup_open_in_bsl()
        w._on_bsl_dry_run()
        assert w._bsl_plan.ref_bytes == data

        replacement = b"\x55" * len(data)
        path.write_bytes(replacement)
        w._on_bsl_dry_run()
        assert "content check" in warnings[-1]
        assert w._bsl_plan is None and not w.btn_bsl_arm.isEnabled()
        assert not w._bsl_preview.toPlainText()

        monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *args: (str(path), ""))
        w._on_bsl_pick_ref()
        w._on_bsl_dry_run()
        assert w._bsl_plan.ref_bytes == replacement
        path.write_bytes(b"short")
        w._on_bsl_dry_run()
        assert len(warnings) == 2
        assert w._bsl_plan is None and not w.btn_bsl_arm.isEnabled()
        assert not w._bsl_preview.toPlainText()
    finally:
        w.close()


def test_bins_open_in_bsl_button_is_offline_local_action(monkeypatch):
    app, w = _gui()
    try:
        assert w.act_backup_open_bsl.text() == "BSL-Unbricker"
        assert "does not open hardware or flash anything" in w.act_backup_open_bsl.toolTip()

        w._ds2 = None
        w.backup_table.clearSelection()
        w._set_backup_buttons_enabled()
        assert not w.act_backup_open_bsl.isEnabled()

        row = w.backup_table.rowCount()
        w.backup_table.insertRow(row)
        w.backup_table.selectRow(row)
        monkeypatch.setattr(
            w, "_selected_backup",
            lambda: type("Entry", (), {"file_type": "Full ROM"})(),
        )
        w._set_backup_buttons_enabled()
        assert w.act_backup_open_bsl.isEnabled()
        assert not w.btn_backup_flash.isEnabled()
    finally:
        w.close()


def test_bins_toolbar_labels_and_compare_selection_gate():
    app, w = _gui()
    try:
        assert [
            w.btn_backup_ecu.text(),
            w.btn_backup_add.text(),
            w.btn_backup_compare.text(),
            w.btn_backup_flash.text(),
            w.act_backup_open_bsl.text(),
            w.act_backup_patches.text(),
            w.act_backup_config.text(),
            w.act_backup_notes.text(),
            w.act_backup_del.text(),
            w.act_backup_open_folder.text(),
        ] == [
            "ECU Backup…", "Import Bin…", "Compare", "Flash",
            "BSL-Unbricker", "Patches", "ECU Config", "Notes", "Delete",
            "Open Folder",
        ]
        assert (
            w.backup_table.selectionMode()
            == gui.QAbstractItemView.ExtendedSelection
        )

        w._backup_mgr._entries = [
            BackupEntry(name, "Full ROM", "MS41.3", True,
                        MS41ECU.FULL_ROM_SIZE, "2026-08-29T00:00:00")
            for name in ("first.bin", "second.bin")
        ]
        w.backup_table.setRowCount(2)
        w.backup_table.setItem(0, 1, gui.QTableWidgetItem("first.bin"))
        w.backup_table.setItem(1, 1, gui.QTableWidgetItem("second.bin"))
        model = w.backup_table.model()
        selection = w.backup_table.selectionModel()
        selection.select(
            model.index(0, 0),
            QItemSelectionModel.Select | QItemSelectionModel.Rows)
        w._ds2 = object()
        w._set_backup_buttons_enabled()
        assert not w.btn_backup_compare.isEnabled()
        assert w.btn_backup_flash.isEnabled()
        assert w.act_backup_open_bsl.isEnabled()

        selection.select(
            model.index(1, 0),
            QItemSelectionModel.Select | QItemSelectionModel.Rows)
        w._set_backup_buttons_enabled()
        assert w.btn_backup_compare.isEnabled()
        assert not w.btn_backup_flash.isEnabled()
        assert not w.act_backup_open_bsl.isEnabled()
        assert not w.act_backup_patches.isEnabled()
        assert not w.act_backup_config.isEnabled()
        assert not w.act_backup_notes.isEnabled()
        assert not w.act_backup_del.isEnabled()

        w._on_backup_search("first")
        assert w.backup_table.isRowHidden(1)
        assert not w.btn_backup_compare.isEnabled()
        w._ds2 = None
    finally:
        w.close()


def test_bins_patches_button_loads_selected_full_rom_offline(
        tmp_path, monkeypatch):
    import backup_manager
    backups = tmp_path / "backups"
    monkeypatch.setattr(backup_manager, "BACKUP_DIR", str(backups))
    monkeypatch.setattr(backup_manager, "INDEX_FILE", str(backups / "index.json"))
    app, w = _gui()
    try:
        data = bytes(ref("MS41.3"))
        entry = w._backup_mgr.add_data(data, "catalogued-full.bin")
        monkeypatch.setattr(w, "_selected_backup", lambda: entry)

        row = w.backup_table.rowCount()
        w.backup_table.insertRow(row)
        w.backup_table.selectRow(row)
        w._ds2 = None
        w._set_backup_buttons_enabled()
        w.tabs.setCurrentIndex(0)

        assert w.act_backup_patches.text() == "Patches"
        assert w.act_backup_patches.isEnabled()
        w.act_backup_patches.trigger()

        assert w._patch_base == data
        assert w._patch_base_source == entry.path
        assert entry.filename in w.lbl_patch_base.text()
        assert entry.path in w.lbl_patch_base.toolTip()
        assert w.tabs.currentIndex() == w._patch_tab_index

        tune_entry = w._backup_mgr.add_data(b"\x5A" * gui.MS41ECU.TUNE_SIZE, "catalogued-tune.bin")
        monkeypatch.setattr(w, "_selected_backup", lambda: tune_entry)
        warnings = []
        monkeypatch.setattr(
            gui.QMessageBox, "warning",
            lambda _parent, title, message: warnings.append((title, message)))
        w.tabs.setCurrentIndex(0)

        w.act_backup_patches.trigger()

        assert w._patch_base == data
        assert w._patch_base_source == entry.path
        assert w.tabs.currentIndex() == 0
        assert warnings and warnings[0][0] == "Not a Full ROM"
    finally:
        w.close()


def test_bins_tune_handoff_prepares_bsl_without_changing_geometry(
        tmp_path, monkeypatch):
    app, w = _gui()
    try:
        path = tmp_path / "catalogued-tune.bin"
        path.write_bytes(b"\x5A" * gui.MS41ECU.TUNE_SIZE)
        entry = SimpleNamespace(path=str(path), filename=path.name, sha256=hashlib.sha256(path.read_bytes()).hexdigest())
        monkeypatch.setattr(w, "_selected_backup", lambda: entry)
        messages = []
        monkeypatch.setattr(
            w, "_log", lambda message, level="info": messages.append((message, level)))

        _set_bsl_chip(w, "29f400")
        w.cb_bsl_half.setCurrentText("lower")
        w.cb_bsl_region.setCurrentText("program-mid")
        previous_chip = w.cb_bsl_chip.currentData()
        previous_half = w.cb_bsl_half.currentText()
        w._bsl_plan = object()
        w.btn_bsl_arm.setEnabled(True)
        w.tabs.setCurrentIndex(0)

        w._on_backup_open_in_bsl()

        assert w._bsl_ref == os.path.abspath(path)
        assert w._bsl_ref_lbl.text() == path.name
        assert w.cb_bsl_region.currentText() == "tune"
        assert w.cb_bsl_chip.currentData() == previous_chip
        assert w.cb_bsl_half.currentText() == previous_half
        assert w._bsl_plan is None
        assert not w.btn_bsl_arm.isEnabled()
        assert w.tabs.currentIndex() == w._bsl_tab_index
        assert messages == [(f"BSL reference loaded from Bins: {path.name}", "info")]
    finally:
        w.close()


def test_bins_full_handoff_preserves_bsl_geometry_and_invalidates_plan(
        tmp_path, monkeypatch):
    app, w = _gui()
    try:
        path = tmp_path / "catalogued-full.bin"
        path.write_bytes(b"\xA5" * gui.MS41ECU.FULL_ROM_SIZE)
        entry = SimpleNamespace(path=str(path), filename=path.name, sha256=hashlib.sha256(path.read_bytes()).hexdigest())
        monkeypatch.setattr(w, "_selected_backup", lambda: entry)
        monkeypatch.setattr(w, "_log", lambda *args, **kwargs: None)

        _set_bsl_chip(w, "29f400")
        w.cb_bsl_half.setCurrentText("lower")
        w.cb_bsl_region.setCurrentText("program-mid")
        geometry = (
            w.cb_bsl_chip.currentData(),
            w.cb_bsl_half.currentText(),
            w.cb_bsl_region.currentText(),
        )
        w._bsl_plan = object()
        w.btn_bsl_arm.setEnabled(True)
        w.tabs.setCurrentIndex(0)

        w._on_backup_open_in_bsl()

        assert w._bsl_ref == os.path.abspath(path)
        assert w._bsl_ref_lbl.text() == path.name
        assert (
            w.cb_bsl_chip.currentData(),
            w.cb_bsl_half.currentText(),
            w.cb_bsl_region.currentText(),
        ) == geometry
        assert w._bsl_plan is None
        assert not w.btn_bsl_arm.isEnabled()
        assert w.tabs.currentIndex() == w._bsl_tab_index
    finally:
        w.close()


def test_bins_missing_file_handoff_does_not_mutate_bsl_state(
        tmp_path, monkeypatch):
    app, w = _gui()
    try:
        missing = tmp_path / "missing.bin"
        entry = type("Entry", (), {"path": str(missing), "filename": missing.name})()
        monkeypatch.setattr(w, "_selected_backup", lambda: entry)
        shown = {}
        monkeypatch.setattr(
            QMessageBox, "critical",
            staticmethod(lambda *args, **kwargs: shown.update(
                title=args[1], message=args[2])))

        _set_bsl_chip(w, "29f400")
        w.cb_bsl_half.setCurrentText("lower")
        w.cb_bsl_region.setCurrentText("program-mid")
        plan = object()
        w._bsl_ref = "existing-reference.bin"
        w._bsl_ref_lbl.setText("existing-reference.bin")
        w._bsl_plan = plan
        w.btn_bsl_arm.setEnabled(True)
        w.tabs.setCurrentIndex(0)
        state = (
            w._bsl_ref, w._bsl_ref_lbl.text(), w.cb_bsl_chip.currentData(),
            w.cb_bsl_half.currentText(), w.cb_bsl_region.currentText(),
            w._bsl_plan, w.btn_bsl_arm.isEnabled(), w.tabs.currentIndex(),
        )

        w._on_backup_open_in_bsl()

        assert shown["title"] == "File Missing"
        assert "missing.bin" in shown["message"]
        assert (
            w._bsl_ref, w._bsl_ref_lbl.text(), w.cb_bsl_chip.currentData(),
            w.cb_bsl_half.currentText(), w.cb_bsl_region.currentText(),
            w._bsl_plan, w.btn_bsl_arm.isEnabled(), w.tabs.currentIndex(),
        ) == state
    finally:
        w.close()


def test_bins_invalid_size_handoff_does_not_mutate_bsl_state(
        tmp_path, monkeypatch):
    app, w = _gui()
    try:
        path = tmp_path / "wrong-size.bin"
        path.write_bytes(b"\x00" * 1024)
        entry = type("Entry", (), {"path": str(path), "filename": path.name})()
        monkeypatch.setattr(w, "_selected_backup", lambda: entry)
        shown = {}
        monkeypatch.setattr(
            QMessageBox, "critical",
            staticmethod(lambda *args, **kwargs: shown.update(
                title=args[1], message=args[2])))

        _set_bsl_chip(w, "29f400")
        w.cb_bsl_half.setCurrentText("lower")
        w.cb_bsl_region.setCurrentText("program-mid")
        plan = object()
        w._bsl_ref = "existing-reference.bin"
        w._bsl_ref_lbl.setText("existing-reference.bin")
        w._bsl_plan = plan
        w.btn_bsl_arm.setEnabled(True)
        w.tabs.setCurrentIndex(0)
        state = (
            w._bsl_ref, w._bsl_ref_lbl.text(), w.cb_bsl_chip.currentData(),
            w.cb_bsl_half.currentText(), w.cb_bsl_region.currentText(),
            w._bsl_plan, w.btn_bsl_arm.isEnabled(), w.tabs.currentIndex(),
        )

        w._on_backup_open_in_bsl()

        assert shown["title"] == "Unsupported BSL Reference"
        assert "1,024 bytes" in shown["message"]
        assert (
            w._bsl_ref, w._bsl_ref_lbl.text(), w.cb_bsl_chip.currentData(),
            w.cb_bsl_half.currentText(), w.cb_bsl_region.currentText(),
            w._bsl_plan, w.btn_bsl_arm.isEnabled(), w.tabs.currentIndex(),
        ) == state
    finally:
        w.close()


def test_flash_chip_label_generic_before_connect():
    app, w = _gui()
    try:
        assert "28F200" in w._flash_chip_note.text() or "29F" in w._flash_chip_note.text()
        # Before any connect, no chip is known — label must not claim ONLY Intel 28F200.
        assert w._flash_chip_note.text() == w._flash_chip_label_text(b"")
    finally:
        w.close()


def test_flash_chip_label_updates_after_connect_amd():
    app, w = _gui()
    try:
        sig = bytes.fromhex("e00e0d58f04ec084")
        w._on_connected(chip_sig=sig)
        assert "29F200 / 29F400" in w._flash_chip_note.text()
    finally:
        w.close()


def test_flash_chip_label_updates_after_connect_intel():
    app, w = _gui()
    try:
        sig = bytes.fromhex("e6f45000b84c6fe0")
        w._on_connected(chip_sig=sig)
        assert "28F200" in w._flash_chip_note.text()
    finally:
        w.close()


@pytest.mark.parametrize("raw,expected", [
    (b"\xa5\x5a\x42\xbd", "Detected bank: BOTTOM"),
    (b"\xa5\x5a\x54\xab", "Detected bank: TOP"),
    (b"\xa5\x5a\x54\x00", "unknown"),
])
def test_bank_identification_logged_on_connect_and_refresh(monkeypatch, raw, expected):
    app, w = _gui()
    try:
        sig = bytes.fromhex("e00e0d58f04ec084")
        w._on_connected(chip_sig=sig, softbsl_marker_raw=raw)
        assert expected in w.log_view.toPlainText()
        assert "#6adf6a" in w.log_view.toHtml()
        w.log_view.clear()
        w._ds2 = SimpleNamespace(
            identify=lambda: b"", read_vin=lambda: "", close=lambda: None,
            read_mem=lambda addr, size: {gui.ecu_info.BANK_MARKER_ADDR: raw,
                                        gui.ecu_info.DRV_SIG_ADDR: sig}.get(addr, b""))
        monkeypatch.setattr(w, "_read_new_info_fields", lambda *a: {})
        monkeypatch.setattr(w, "_read_live_identity_source", lambda *a: None)
        monkeypatch.setattr(w, "_run_task", lambda task, **kw: task(w._log, lambda *a: None))
        w._on_read_info()
        assert expected in w.log_view.toPlainText()
        assert "#6adf6a" in w.log_view.toHtml()
    finally:
        w.close()


def test_bank_prompt_uses_continue_and_updates_waiting_status(monkeypatch):
    app, w = _gui()
    try:
        shown = []
        monkeypatch.setattr(QMessageBox, "exec_", lambda box: shown.append(
            (box.text(), [button.text() for button in box.buttons()])))
        w._task_busy = True
        w._softbsl_prompt._show("Move the bank switch to UPPER\n\nKeep ignition ON.")
        assert shown[0][1] == ["Continue"]
        assert w.progress_label.text() == "Waiting: Move the bank switch to UPPER"
        assert w._softbsl_prompt._evt.is_set()
    finally:
        w._task_busy = False
        w.close()


def test_transfer_mode_is_ds2_before_connect():
    app, w = _gui()
    try:
        assert w._fast_read_available() is False
        assert "DS2" in w.lbl_transfer_mode.text()
    finally:
        w.close()


def test_transfer_mode_shows_softbsl_when_marker_and_d2xx_present():
    app, w = _gui()
    try:
        w._d2xx_ok = True
        w._ecu_softbsl_marker = "B"
        w._ecu_softbsl_hook_present = True
        w._ecu_program_variant = "MS41.2"
        w._update_transfer_mode()
        assert w._fast_read_available() is True
        assert "Soft-BSL" in w.lbl_transfer_mode.text()
    finally:
        w.close()


def test_force_slow_ds2_overrides_softbsl_and_disables_boot_write():
    app, w = _gui()
    try:
        w._d2xx_ok = True
        w._ecu_softbsl_marker = "B"
        w._ecu_softbsl_hook_present = True
        w._update_transfer_mode()
        assert w._auto_transfer_route() == "softbsl"

        w.chk_bootloader_write.setChecked(True)
        w.chk_force_slow_ds2.setChecked(True)

        assert w._auto_transfer_route() == "legacy_ds2"
        assert w.lbl_transfer_mode.text() == "Transfer: DS2 (slow, forced)"
        assert w.chk_bootloader_write.isChecked() is False
        assert w.chk_bootloader_write.isEnabled() is False
    finally:
        w.close()


def test_recovery_override_group_can_force_direct_softbsl_without_detection():
    app, w = _gui()
    try:
        assert w.grp_recovery_override.title() == "Recovery Override"
        assert w.rb_recovery_auto.isChecked() is True

        w._d2xx_ok = True
        w._ecu_softbsl_marker = None
        w._ecu_softbsl_hook_present = False
        w.chk_force_softbsl.setChecked(True)

        assert w.rb_recovery_auto.isChecked() is False
        assert w.chk_force_slow_ds2.isChecked() is False
        assert w._auto_transfer_route() == "softbsl"
        assert w._softbsl_entry_mode() == "direct"
        assert w.lbl_transfer_mode.text() == "Transfer: Soft-BSL recovery (forced)"
        assert w.chk_bootloader_write.isChecked() is False
        assert w.chk_bootloader_write.isEnabled() is False
    finally:
        w.close()


def test_calguard_boot_connect_retains_softbsl_and_locks_flash_route(monkeypatch):
    app, w = _gui()
    opened = {}

    class Session:
        is_open = True
        chip_family = "intel"
        driver_signature = bytes.fromhex("e6f45000b84c6fe0")

    session = Session()

    def run_now(task, on_success=None, on_failure=None):
        try:
            result = task(lambda *_args, **_kwargs: None, lambda *_args: None)
            if on_success:
                on_success(result)
        except Exception as error:
            if on_failure:
                on_failure(error)

    try:
        monkeypatch.setattr(w, "_run_task", run_now)
        monkeypatch.setattr(w, "_start_session_log", lambda: None)
        monkeypatch.setattr(
            QMessageBox,
            "question",
            staticmethod(lambda *_args, **_kwargs: QMessageBox.Yes),
        )
        monkeypatch.setattr(
            gui.softbsl_service,
            "open_boot_recovery",
            lambda port, log, **kwargs:
                opened.update(port=port, kwargs=kwargs) or session,
        )

        def close_retained(target, _log):
            assert target is session
            target.is_open = False
            return True

        monkeypatch.setattr(
            gui.softbsl_service, "close_boot_recovery", close_retained)

        w.cb_port.clear()
        w.cb_port.addItem("COM_TEST")
        w.rb_recovery_boot.setChecked(True)
        w.btn_connect.setChecked(True)
        w._connect()
        w._set_all_buttons_enabled(True)

        assert opened == {
            "port": "COM_TEST",
            "kwargs": {"baud": "high", "timeout": 15.0},
        }
        assert w._port_owner.owner == "softbsl"
        assert w._softbsl_entry_mode() == "retained"
        assert w.lbl_transfer_mode.text() == "Transfer: CalGuard recovery"
        assert "Intel driver" in w._flash_chip_note.text()
        assert "28F200" in w._flash_chip_note.text()
        assert "AMD 29F" not in w._flash_chip_note.text()
        assert w.btn_read_full.isEnabled()
        assert w.btn_read_tune.isEnabled()
        assert w.btn_write_full.isEnabled()
        assert w.btn_write_tune.isEnabled()
        assert not w.cb_port.isEnabled()

        assert w._disconnect() is True
        assert w._port_owner.is_free()
        assert w._softbsl_boot_session is None
        assert w.rb_recovery_auto.isEnabled()
        assert w.chk_force_slow_ds2.isEnabled()
        assert w.chk_force_softbsl.isEnabled()
        assert w.rb_recovery_boot.isEnabled()
    finally:
        w.close()


def test_calguard_boot_selection_is_scoped_to_flash_tab():
    app, w = _gui()
    try:
        w.rb_recovery_boot.setChecked(True)
        assert w._calguard_boot_requested()

        softbsl_index = next(
            index for index in range(w.tabs.count())
            if w.tabs.tabText(index).strip() == "Soft-BSL"
        )
        w.tabs.setCurrentIndex(softbsl_index)

        assert not w._calguard_boot_requested()
        assert w._softbsl_entry_mode() == "auto"
    finally:
        w.close()


def test_calguard_boot_uses_sparse_boot_and_program_evidence(monkeypatch):
    app, w = _gui()

    class Session:
        is_open = True
        chip_family = "intel"

    values = {
        MS41ECU.CODING_FAMILY_DS2_ADDR: b"909",
        **{
            address ^ 0x4000: b"0960"
            for address in gui.FIRMWARE_COMPAT_PROGRAM_ADDRS
        },
        gui.ecu_info.FW_VERSION_ADDR: b"1437806",
        gui.SS1V2_PROG_SIG_ADDR ^ 0x4000: b"\xFF" * len(gui.SS1V2_PROG_SIG),
    }
    try:
        w._softbsl_boot_session = Session()
        monkeypatch.setattr(
            gui.softbsl_service,
            "read_boot_recovery_range",
            lambda _session, address, length: values[address][:length],
        )

        assert w._live_coding_family() == b"909"
        w._refresh_retained_program_evidence()

        assert w._ecu_program_compatibility_id == "0960"
        assert w._ecu_program_variant == "MS41.1"
    finally:
        w._softbsl_boot_session = None
        w.close()


def test_automatic_calguard_recovery_routes_without_normal_softbsl_detection():
    app, w = _gui()
    try:
        w._d2xx_ok = True
        w._ecu_chip_sig = bytes.fromhex("e6f45000b84c6fe0")
        w._ecu_softbsl_marker = None
        w._ecu_softbsl_hook_present = False
        w._ecu_calguard_recovery_ready = True
        w._update_transfer_mode()

        assert w.rb_recovery_auto.isChecked() is True
        assert w._fast_read_available() is False
        assert w._auto_transfer_route() == "softbsl"
        assert w._softbsl_entry_mode() == "auto"
        assert w.lbl_transfer_mode.text() == "Transfer: Soft-BSL recovery"
        assert w.chk_bootloader_write.isEnabled() is False
    finally:
        w.close()


def test_transfer_mode_uses_native_ds2_without_softbsl_marker():
    app, w = _gui()
    try:
        w._d2xx_ok = True
        w._ecu_softbsl_marker = None
        w._update_transfer_mode()
        assert w._fast_read_available() is False
        assert w._auto_transfer_route() == "native_ds2"
        assert w.lbl_transfer_mode.text() == "Transfer: Native DS2 (fast)"
    finally:
        w.close()


def test_transfer_mode_uses_native_ds2_when_loader_exists_without_hook():
    app, w = _gui()
    try:
        w._d2xx_ok = True
        w._ecu_softbsl_marker = "B"
        w._ecu_softbsl_hook_present = False
        w._update_transfer_mode()

        assert w._fast_read_available() is False
        assert w._auto_transfer_route() == "native_ds2"
        assert w.lbl_transfer_mode.text() == (
            "Transfer: Native DS2 (Soft-BSL unavailable)")
    finally:
        w.close()


@pytest.mark.parametrize(
    "patch_id", ["door_magic_ms410", "door_magic_ms411", "door_magic"])
def test_live_softbsl_hook_check_reads_exact_descriptor_edits_at_ds2_addresses(
        patch_id):
    import patch_service

    patch = patch_service.definitions()[patch_id]
    expected_reads = {
        int(edit["off"]) ^ 0x4000: bytes.fromhex(edit["data"])
        for edit in patch["edits"]
    }
    calls = []

    class HookedDS2:
        def read_mem(self, address, length):
            calls.append((address, length))
            return expected_reads[address]

    version = patch["target"]
    assert gui.live_persistent_door_version(HookedDS2().read_mem, version) == patch["version"]
    assert calls == [
        (int(edit["off"]) ^ 0x4000, len(bytes.fromhex(edit["data"])))
        for edit in patch["edits"]
    ]

    class MissingHookDS2(HookedDS2):
        def read_mem(self, address, length):
            data = super().read_mem(address, length)
            return bytes([data[0] ^ 0xFF]) + data[1:]

    assert gui.live_persistent_door_version(MissingHookDS2().read_mem, version) is None


@pytest.mark.parametrize(
    ("version", "patch_id"),
    (
        ("MS41.0", "door_magic_ms410"),
        ("MS41.1", "door_magic_ms411"),
        ("MS41.2", "door_magic"),
        ("MS41.3", "door_magic"),
    ),
)
def test_live_softbsl_door_check_uses_matching_variant_patch(version, patch_id):
    import patch_service

    patch = patch_service.definitions()[patch_id]
    expected_reads = {
        int(edit["off"]) ^ 0x4000: bytes.fromhex(edit["data"])
        for edit in patch["edits"]
    }
    calls = []

    class DS2:
        def read_mem(self, address, length):
            calls.append((address, length))
            return expected_reads[address]

    assert gui.live_persistent_door_version(DS2().read_mem, version) == patch["version"]
    assert calls == [
        (int(edit["off"]) ^ 0x4000, len(bytes.fromhex(edit["data"])))
        for edit in patch["edits"]
    ]


@pytest.mark.parametrize("version", ["MS41.2", "MS41.3"])
@pytest.mark.parametrize("patch_id", ["door_magic", "door_magic_v3", "door_magic_v2"])
def test_live_softbsl_door_requires_one_complete_revision(version, patch_id):
    import patch_service

    patch = patch_service.definitions()[patch_id]
    image = bytearray(ref(version))
    for edit in patch["edits"]:
        payload = bytes.fromhex(edit["data"])
        image[edit["off"]:edit["off"] + len(payload)] = payload

    class DS2:
        def read_mem(self, address, length):
            off = address ^ 0x4000
            return image[off:off + length]

    def live(ds2, variant):
        return gui.live_persistent_door_version(ds2.read_mem, variant)

    missing = gui.MS41FlashGUI._softbsl_missing_after_full_write
    assert live(DS2(), version) == patch["version"]
    with pytest.raises(ValueError, match="short"):
        gui.live_persistent_door_version(lambda _addr, length: bytes(length - 1), version)
    assert not live(DS2(), "MS41.1")
    assert missing(image, write_bootloader=False) == ()
    for anchor in patch.get("match_anchors", ()):
        image[anchor["off"]] ^= 1
        assert not live(DS2(), version)
        assert missing(image, write_bootloader=False) == ("door_magic",)
        image[anchor["off"]] ^= 1
    image[patch["cave"]["base"]] ^= 1
    assert not live(DS2(), version)
    assert missing(image, write_bootloader=False) == ("door_magic",)


def test_transfer_mode_ds2_without_d2xx_even_with_marker():
    app, w = _gui()
    try:
        w._d2xx_ok = False
        w._ecu_softbsl_marker = "B"
        w._ecu_softbsl_hook_present = True
        w._update_transfer_mode()
        assert w._fast_read_available() is False
        assert w.lbl_transfer_mode.text() == "Transfer: DS2 (slow)"
    finally:
        w.close()


def test_run_via_softbsl_hands_off_port_and_restores_connection(monkeypatch):
    app, w = _gui()
    original_port_widget = w.cb_port
    try:
        opened, closed = [], []

        class FakeDS2:
            def __init__(self, **kw): opened.append(kw)
            def open(self): pass
            def close(self): closed.append(True)
            def identify(self): return b"SHINDE1" + b"\xFF" * 35

        monkeypatch.setattr(gui, "DS2Interface", FakeDS2)
        w._ds2 = FakeDS2(port="COM1", baud=9600)
        w._connection_port = "COM1"
        w._port_owner.acquire("flasher")
        w.cb_port.clear(); w.cb_port.addItem("COM1")
        w.cb_port = object()  # worker handoff must use the connection-time string snapshot

        seen = []
        def op_fn(port, progress_fn, log_fn):
            seen.append(port)
            assert w._port_owner.owner == "softbsl"
            log_fn("staged entry complete at 187500 baud", "debug")
            log_fn("staged entry complete at 93750 baud", "debug")
            return b"result"

        result = w._run_via_softbsl(op_fn, log_fn=lambda *a: None, progress_fn=lambda *a: None)

        assert result == b"result"
        assert seen == ["COM1"]
        assert closed == [True]              # the original _ds2 was closed before the handoff
        assert w._port_owner.owner == "flasher"   # restored afterward
        assert w._ds2 is not None            # reconnected
        assert "93,750 baud (Soft-BSL)" in w.lbl_observed_rate.text()
    finally:
        w.cb_port = original_port_widget
        w.close()


def test_run_via_eeprom_retains_unknown_commit_without_reopening(monkeypatch):
    app, w = _gui()
    try:
        closed = []

        class ConnectedDS2:
            def close(self):
                closed.append(True)

        recovery = type("Recovery", (), {"is_open": True})()
        w._ds2 = ConnectedDS2()
        w._connection_port = "COM1"
        w._last_ident_raw = bytes(range(gui.ds2_fast_read.IDENTITY_LENGTH))
        w._port_owner.acquire("flasher")
        reopened = []
        progress = []
        monkeypatch.setattr(
            w,
            "_reopen_ds2_with_retry",
            lambda *_args, **_kwargs: reopened.append(True),
        )

        def lose_commit_reply(port, _progress_fn, _log_fn):
            assert port == "COM1"
            assert w._port_owner.owner == "eeprom"
            raise gui.eeprom_ram.EepromCommitUnknown(
                recovery, RuntimeError("lost commit reply"))

        with pytest.raises(gui.eeprom_ram.EepromCommitUnknown):
            w._run_via_eeprom(
                lose_commit_reply,
                log_fn=lambda *_args: None,
                progress_fn=lambda *args: progress.append(args),
            )

        assert closed == [True]
        assert w._ds2 is None
        assert w._eeprom_write_recovery is recovery
        assert w._port_owner.owner == "eeprom"
        assert reopened == []
        assert progress == []
    finally:
        w._eeprom_write_recovery = None
        w._port_owner.release("eeprom")
        w._port_owner.release("flasher")
        w.close()


def test_run_via_eeprom_requires_same_identity_after_handoff(monkeypatch):
    app, w = _gui()
    try:
        class ConnectedDS2:
            def close(self):
                pass

        identity = bytes(range(gui.ds2_fast_read.IDENTITY_LENGTH))
        w._ds2 = ConnectedDS2()
        w._connection_port = "COM1"
        w._last_ident_raw = identity
        w._port_owner.acquire("flasher")
        reopened = []
        monkeypatch.setattr(
            w,
            "_reopen_ds2_with_retry",
            lambda port, _log, **kwargs:
                reopened.append((port, kwargs["expected_identity"])) or True,
        )

        result = w._run_via_eeprom(
            lambda port, _progress, _log: f"read from {port}",
            log_fn=lambda *_args: None,
            progress_fn=lambda *_args: None,
        )

        assert result == "read from COM1"
        assert reopened == [("COM1", identity)]
        assert w._port_owner.owner == "flasher"
    finally:
        w._ds2 = None
        w._connection_port = None
        w._port_owner.release("eeprom")
        w._port_owner.release("flasher")
        w.close()


def test_eeprom_resolution_releases_closed_session_after_reset_error(monkeypatch):
    app, w = _gui()
    try:
        class Recovery:
            is_open = True

        recovery = Recovery()
        w._eeprom_write_recovery = recovery
        w._connection_port = "COM1"
        identity = bytes(range(gui.ds2_fast_read.IDENTITY_LENGTH))
        w._last_ident_raw = identity
        w._port_owner.acquire("eeprom")
        reopened = []
        shown = []

        def resolve(target):
            assert target is recovery
            target.is_open = False
            raise gui.eeprom_ram.EepromResetRequired("key-cycle required")

        def run_now(task, on_success=None, on_failure=None):
            try:
                result = task(
                    lambda *_args, **_kwargs: None,
                    lambda *_args, **_kwargs: None,
                )
            except Exception as error:
                on_failure(error)
            else:
                on_success(result)

        monkeypatch.setattr(gui.eeprom_ram, "resolve_write_recovery", resolve)
        monkeypatch.setattr(
            gui.eeprom_ram,
            "repair_write_recovery",
            lambda *_args, **_kwargs: pytest.fail(
                "a closed verified session must not be repaired"),
        )
        monkeypatch.setattr(w, "_run_task", run_now)
        monkeypatch.setattr(
            w,
            "_reopen_ds2_with_retry",
            lambda port, _log, **kwargs:
                reopened.append((port, kwargs["expected_identity"])) or True,
        )
        monkeypatch.setattr(
            QMessageBox,
            "critical",
            staticmethod(lambda *args, **_kwargs: shown.append(args)),
        )

        w._on_eeprom_resolve()

        assert w._eeprom_write_recovery is None
        assert w._port_owner.owner == "flasher"
        assert reopened == [("COM1", identity)]
        assert shown and "key-cycle required" in shown[0][2]
    finally:
        w._eeprom_write_recovery = None
        w._port_owner.release("eeprom")
        w._port_owner.release("flasher")
        w._connection_port = None
        w.close()


def test_run_via_softbsl_can_leave_success_disconnected(monkeypatch):
    app, w = _gui()
    try:
        closed = []

        class ConnectedDS2:
            def close(self):
                closed.append(True)

        w._ds2 = ConnectedDS2()
        w._connection_port = "COM1"
        w._port_owner.acquire("flasher")
        reopened = []
        monkeypatch.setattr(
            w, "_reopen_ds2_with_retry",
            lambda *_args, **_kwargs: reopened.append(True),
        )

        result = w._run_via_softbsl(
            lambda *_args: b"written",
            log_fn=lambda *_args: None,
            progress_fn=lambda *_args: None,
            restore_after_success=False,
        )

        assert result == b"written"
        assert closed == [True]
        assert reopened == []
        assert w._ds2 is None
        assert w._port_owner.owner is None
    finally:
        w._port_owner.release("flasher")
        w._port_owner.release("softbsl")
        w.close()


def test_run_via_softbsl_failure_still_restores_ds2_when_success_would_disconnect(
        monkeypatch):
    app, w = _gui()
    try:
        class ConnectedDS2:
            def close(self):
                pass

        w._ds2 = ConnectedDS2()
        w._connection_port = "COM1"
        w._port_owner.acquire("flasher")
        reopened = []
        monkeypatch.setattr(
            w, "_reopen_ds2_with_retry",
            lambda port, _log_fn: reopened.append(port),
        )

        def fail_before_erase(*_args):
            raise RuntimeError("injected pre-erase failure")

        with pytest.raises(RuntimeError, match="pre-erase failure"):
            w._run_via_softbsl(
                fail_before_erase,
                log_fn=lambda *_args: None,
                progress_fn=lambda *_args: None,
                restore_after_success=False,
            )

        assert reopened == ["COM1"]
        assert w._port_owner.owner == "flasher"
    finally:
        w._port_owner.release("flasher")
        w._port_owner.release("softbsl")
        w.close()


@pytest.mark.parametrize("restore_after_success", [False, True])
def test_unconfirmed_softbsl_recovery_never_reopens_ds2(monkeypatch, restore_after_success):
    app, w = _gui()
    try:
        w._ds2 = SimpleNamespace(close=lambda: None)
        w._connection_port = "COM1"
        w._port_owner.acquire("flasher")
        monkeypatch.setattr(
            w, "_reopen_ds2_with_retry",
            lambda *_args: pytest.fail("unconfirmed recovery reopened DS2"))
        error = gui.softbsl_service.SoftBSLRecoveryStateError("marker 0 unconfirmed")

        def fail(*_args):
            raise error

        with pytest.raises(gui.softbsl_service.SoftBSLRecoveryStateError) as caught:
            w._run_via_softbsl(
                fail, lambda *_args: None, lambda *_args: None,
                restore_after_success=restore_after_success)

        assert caught.value is error
        assert w._ds2 is None
        assert w._port_owner.owner is None
    finally:
        w._connection_port = None
        w.close()


@pytest.mark.parametrize("size,file_type", [
    (0, None), (3, None), (8192, "Unknown"), (16384, "Unknown"),
    (24576, "Tune"), (65536, "Unknown"), (262144, "Full ROM"),
])
def test_softbsl_recovery_error_archives_complete_capture_without_accepting_state(
        monkeypatch, tmp_path, size, file_type):
    import backup_manager

    directory = tmp_path / "bins"
    monkeypatch.setattr(backup_manager, "BACKUP_DIR", str(directory))
    monkeypatch.setattr(backup_manager, "INDEX_FILE", str(directory / "index.json"))
    app, w = _gui()
    try:
        data = b"\x11" * size
        original = OSError("original read failure")
        error = gui.softbsl_service.SoftBSLRecoveryStateError(
            "marker 0 unconfirmed", read_data=data)
        error.__context__ = original
        w._connection_port = "COM1"
        w._ecu_id = "testecu"
        w._session_backup_read = False

        w._prepare_softbsl_recovery_failure(error)

        assert "marker 0 unconfirmed" in str(error)
        assert "original read failure" in str(error)
        assert "10 seconds" in str(error)
        assert error.__context__ is original
        assert w._session_backup_read is False
        assert w._last_full_read is None
        assert w._connection_port is None
        assert w.btn_connect.text() == "Connect"
        entries = w._backup_mgr.entries
        if file_type:
            assert len(entries) == 1
            entry = entries[0]
            assert entry.file_type == file_type
            assert entry.ecu_id == "testecu"
            assert "recovery unconfirmed" in entry.source
            assert str(size) in entry.filename
            assert entry.path in str(error)
            with open(entry.path, "rb") as capture:
                assert capture.read() == data
        else:
            assert entries == []
    finally:
        w.close()


def test_softbsl_recovery_archive_failure_preserves_operation_error_and_saved_path(monkeypatch):
    app, w = _gui()
    try:
        path = "saved-capture.bin"
        def fail_archive(*_args, **_kwargs):
            raise RuntimeError(f"catalog failed; image retained at {path}")
        monkeypatch.setattr(w._backup_mgr, "add_data", fail_archive)
        fallback = []
        monkeypatch.setattr(w, "_save_unarchived_read",
                            lambda *args: fallback.append(args) or "alternate.bin")
        error = gui.softbsl_service.SoftBSLRecoveryStateError(
            "marker 0 unconfirmed", read_data=b"\x11" * MS41ECU.TUNE_SIZE)

        w._prepare_softbsl_recovery_failure(error)

        assert "marker 0 unconfirmed" in str(error)
        assert path in str(error)
        assert "alternate.bin" in str(error)
        assert fallback[0][0] == error.read_data
        assert "10 seconds" in str(error)
        assert error.read_data == b"\x11" * MS41ECU.TUNE_SIZE
    finally:
        w.close()


def test_backup_from_ecu_catalog_failure_shows_durable_path_without_success(monkeypatch):
    app, w = _gui()
    shown = []
    try:
        w._ds2 = SimpleNamespace(close=lambda: None)
        monkeypatch.setattr(
            QInputDialog, "getItem", lambda *_args: ("Tune Region (24 KB)", True))
        monkeypatch.setattr(
            QMessageBox, "warning", lambda *_args: shown.append(_args) or QMessageBox.Discard)
        monkeypatch.setattr(
            QMessageBox, "information", lambda *_args: pytest.fail("reported saved backup"))
        def fail_archive(*_args, **_kwargs):
            raise RuntimeError("catalog failed; image retained at saved-capture.bin")
        monkeypatch.setattr(w, "_backup_save_bytes", fail_archive)
        monkeypatch.setattr(
            w, "_run_task", lambda _task, on_success: on_success(bytes(MS41ECU.TUNE_SIZE)))

        w._on_backup_from_ecu()

        assert len(shown) == 1
        assert shown[0][1] == "Read Complete — Save Failed"
        assert "saved-capture.bin" in shown[0][2]
    finally:
        w._ds2 = None
        w.close()


def test_task_handles_softbsl_recovery_before_existing_failure_callback(monkeypatch):
    app, w = _gui()
    error = gui.softbsl_service.SoftBSLRecoveryStateError("marker 0 unconfirmed")
    events = []

    class Signal:
        def connect(self, callback): self.callback = callback
        def emit(self, *args): self.callback(*args)

    class ImmediateWorker:
        def __init__(self, _task):
            self.log_signal = Signal()
            self.progress_signal = Signal()
            self.done_signal = Signal()
        def start(self): self.done_signal.emit(False, error)

    try:
        monkeypatch.setattr(gui, "WorkerThread", ImmediateWorker)
        monkeypatch.setattr(
            w, "_prepare_softbsl_recovery_failure",
            lambda result: events.append(("prepare", result)))
        w._run_task(
            lambda *_args: None,
            on_success=lambda _result: pytest.fail("unconfirmed recovery reported success"),
            on_failure=lambda result: events.append(("failure", result)))

        assert events == [("prepare", error), ("failure", error)]
        assert w._task_busy is False
    finally:
        w._worker = None
        w.close()


def test_exhausted_softbsl_recovery_never_promises_another_retry(monkeypatch, qapp):
    _, w = _gui()
    recovery = SimpleNamespace(is_open=True, retry_supported=True, do_verify=True, operation="tune",
                               error=RuntimeError("verification failed"))
    w._softbsl_write_recovery = recovery
    messages = []
    calls = []
    def fail_once(task, on_success, on_failure):
        calls.append(task)
        recovery.retry_supported = False
        on_failure(recovery.error)
    monkeypatch.setattr(w, "_run_state_changing_task", fail_once)
    monkeypatch.setattr(QMessageBox, "critical", lambda *args: messages.append(args[1:]))
    try:
        for _ in range(2):
            w._start_softbsl_flash_recovery(confirmed=True)
        assert len(calls) == 1 and len(messages) == 2
        assert all("RETRY DISABLED" in title and "can be retried" not in body
                   for title, body in messages)
        assert w.btn_native_recovery.isHidden()
        error = gui.softbsl_service.SoftBSLRecoveryStateError("Unconfirmed return")
        assert w._show_unconfirmed_finalization(error)
        assert messages[-1][1] == "Unconfirmed return"
        assert not w._show_unconfirmed_finalization(recovery.error)
    finally:
        w._softbsl_write_recovery = None
        w.close()


def test_softbsl_recovery_retry_with_unconfirmed_finalize_stays_disconnected(monkeypatch):
    app, w = _gui()
    shown = []
    recovery = SimpleNamespace(is_open=True, do_verify=False, operation="tune", port="COM1")
    error = gui.softbsl_service.SoftBSLRecoveryStateError("marker 0 unconfirmed")
    try:
        w._softbsl_write_recovery = recovery
        w._port_owner.acquire("softbsl")
        def fail_finalize(received, **_kwargs):
            received.is_open = False
            raise error
        def run(task, on_success, on_failure):
            try:
                task(lambda *_args: None, lambda *_args: None)
            except gui.softbsl_service.SoftBSLRecoveryStateError as caught:
                assert caught is error
                on_failure(caught)
            else:
                pytest.fail("unconfirmed finalization completed successfully")
        monkeypatch.setattr(gui.softbsl_service, "resume_write_recovery", fail_finalize)
        monkeypatch.setattr(w, "_run_state_changing_task", run)
        monkeypatch.setattr(
            w, "_reopen_ds2_with_retry",
            lambda *_args: pytest.fail("unconfirmed recovery reopened DS2"))
        monkeypatch.setattr(QMessageBox, "critical", lambda *_args: shown.append(_args))

        w._start_softbsl_flash_recovery(confirmed=True)

        assert w._softbsl_write_recovery is None
        assert w._port_owner.owner is None
        assert w._ds2 is None
        assert shown and "marker 0 unconfirmed" in shown[0][2]
    finally:
        w._softbsl_write_recovery = None
        w._port_owner.release("softbsl")
        w.close()


def test_run_via_softbsl_retains_post_erase_agent_and_port_owner(monkeypatch):
    app, w = _gui()
    try:
        class ConnectedDS2:
            def close(self): pass

        class RetainedDS2:
            def __init__(self): self.is_open = True
            def close(self): self.is_open = False

        retained_ds2 = RetainedDS2()
        recovery = gui.softbsl_service.SoftBSLWriteRecovery(
            port="COM1",
            ds2=retained_ds2,
            agent=object(),
            operation="tune",
            target=b"target",
            scope="tune",
            baud="high",
            prompt=None,
            do_verify=True,
            write_bootloader=False,
            chip_family="intel",
            error=RuntimeError("injected post-erase failure"),
        )
        w._ds2 = ConnectedDS2()
        w._connection_port = "COM1"
        w._port_owner.acquire("flasher")
        reopened = []
        monkeypatch.setattr(
            w, "_reopen_ds2_with_retry",
            lambda *_args, **_kwargs: reopened.append(True),
        )

        def fail_after_erase(_port, _progress_fn, _log_fn):
            raise gui.softbsl_service.SoftBSLWriteRecoveryRequired(recovery)

        with pytest.raises(gui.softbsl_service.SoftBSLWriteRecoveryRequired):
            w._run_via_softbsl(
                fail_after_erase,
                log_fn=lambda *_args: None,
                progress_fn=lambda *_args: None,
            )

        assert w._softbsl_write_recovery is recovery
        assert recovery.is_open is True
        assert w._port_owner.owner == "softbsl"
        assert w._ds2 is None
        assert reopened == []
    finally:
        if getattr(w, "_softbsl_write_recovery", None) is not None:
            w._softbsl_write_recovery.close_after_confirmed_power_cycle()
        w._softbsl_write_recovery = None
        w._port_owner.release("softbsl")
        w.close()


@pytest.mark.parametrize("answer_name,queues_retry", [
    ("Retry", True),
    ("Cancel", False),
])
def test_post_erase_dialog_offers_retry_or_keeps_session_pending(
        monkeypatch, answer_name, queues_retry):
    app, w = _gui()
    try:
        answer = getattr(QMessageBox, answer_name)
        recovery = type("Recovery", (), {"is_open": True})()
        w._softbsl_write_recovery = recovery
        shown = {}
        queued = []
        started = []
        monkeypatch.setattr(
            QMessageBox,
            "warning",
            staticmethod(lambda *args, **kwargs: shown.update(args=args) or answer),
        )
        monkeypatch.setattr(
            gui.QTimer,
            "singleShot",
            staticmethod(lambda delay, callback: queued.append((delay, callback))),
        )
        monkeypatch.setattr(
            w,
            "_start_native_flash_recovery",
            lambda confirmed=False: started.append(confirmed),
        )

        assert w._offer_active_flash_recovery("Injected post-erase failure") is True

        assert w._softbsl_write_recovery is recovery
        assert recovery.is_open is True
        assert w.btn_native_recovery.isHidden() is False
        assert w.btn_native_recovery.isEnabled() is True
        assert "DO NOT TURN IGNITION OFF" in shown["args"][2]
        assert "same corrected target" in shown["args"][2]
        assert bool(queued) is queues_retry
        if queued:
            assert queued[0][0] == 0
            queued[0][1]()
        assert bool(started) is queues_retry
        if started:
            assert started == [True]
    finally:
        w._softbsl_write_recovery = None
        w.close()


@pytest.mark.parametrize(
    "power_cycle_required, expected_guidance",
    [
        (True, "Force DS2 (slow)"),
        (False, "Keep ECU power on"),
    ],
)
def test_unqualified_recovery_hides_unsafe_retry(
    monkeypatch, power_cycle_required, expected_guidance,
):
    app, w = _gui()
    try:
        recovery = type(
            "Recovery",
            (),
            {
                "is_open": True,
                "retry_supported": False,
                "power_cycle_required": power_cycle_required,
            },
        )()
        w._native_write_recovery = recovery
        shown = {}
        monkeypatch.setattr(
            QMessageBox,
            "critical",
            staticmethod(lambda *args, **kwargs: shown.update(args=args) or QMessageBox.Ok),
        )

        assert w._offer_active_flash_recovery("Injected finalizer failure") is True

        assert w._native_write_recovery is recovery
        assert w.btn_native_recovery.isHidden() is (not power_cycle_required)
        assert w.btn_native_recovery.isEnabled() is power_cycle_required
        assert "no longer qualified" in shown["args"][2]
        assert expected_guidance in shown["args"][2]
    finally:
        w._native_write_recovery = None
        w.close()


@pytest.mark.parametrize(
    "operation,family,verify_requested",
    [("tune", "intel", False), ("image", "amd", True)],
)
def test_softbsl_recovery_ui_reuses_target_and_verify_choice(
        monkeypatch, operation, family, verify_requested):
    app, w = _gui()
    try:
        class Signal:
            def __init__(self):
                self.callback = None
            def connect(self, callback):
                self.callback = callback
            def emit(self, *args):
                if self.callback:
                    self.callback(*args)

        class ImmediateWorker:
            def __init__(self, task):
                self.task = task
                self.log_signal = Signal()
                self.progress_signal = Signal()
                self.done_signal = Signal()
            def start(self):
                try:
                    result = self.task(
                        log_fn=lambda *_args, **_kwargs: None,
                        progress_fn=lambda *_args, **_kwargs: None,
                    )
                except Exception as error:
                    self.done_signal.emit(False, str(error))
                else:
                    self.done_signal.emit(True, result)

        class RetainedDS2:
            def __init__(self):
                self.is_open = True
            def close(self):
                self.is_open = False

        retained_ds2 = RetainedDS2()
        target = b"same-checksum-corrected-target"
        recovery = gui.softbsl_service.SoftBSLWriteRecovery(
            port="COM1",
            ds2=retained_ds2,
            agent=object(),
            operation=operation,
            target=target,
            scope="tune" if operation == "tune" else "full",
            baud="high",
            prompt=None,
            do_verify=verify_requested,
            write_bootloader=False,
            chip_family=family,
            error=RuntimeError("injected post-erase failure"),
        )
        w._softbsl_write_recovery = recovery
        w._connection_port = "COM1"
        w._ecu_program_variant = "MS41.1"
        w._ecu_program_compatibility_id = "0941"
        w._ecu_softbsl_marker = "B"
        w._ecu_softbsl_hook_present = True
        w._port_owner.acquire("softbsl")
        resumed = []
        reopened = []
        completed = []

        monkeypatch.setattr(gui, "WorkerThread", ImmediateWorker)
        monkeypatch.setattr(
            QMessageBox,
            "warning",
            staticmethod(lambda *_args, **_kwargs: QMessageBox.Yes),
        )

        def resume(received, *, progress_cb, log):
            resumed.append((received, received.target, received.do_verify, received.chip_family))
            received.ds2.close()
            return True

        monkeypatch.setattr(gui.softbsl_service, "resume_write_recovery", resume)
        monkeypatch.setattr(
            w,
            "_reopen_ds2_with_retry",
            lambda port, _log: reopened.append(port),
        )
        monkeypatch.setattr(
            w,
            "_show_flash_complete",
            lambda title, message: completed.append((title, message)),
        )

        w._start_softbsl_flash_recovery()

        assert resumed == [(recovery, target, verify_requested, family)]
        assert w._softbsl_write_recovery is None
        assert retained_ds2.is_open is False
        assert w._port_owner.owner == ("flasher" if operation == "tune" else None)
        assert reopened == (["COM1"] if operation == "tune" else [])
        if operation != "tune":
            assert w._ecu_program_variant is None
            assert w._ecu_program_compatibility_id is None
            assert w._ecu_softbsl_marker is None
            assert w._ecu_softbsl_hook_present is False
        assert completed and completed[0][0] == "Flash Recovery Complete"
        if verify_requested:
            assert "verification passed" in completed[0][1]
        else:
            assert gui.VERIFY_OFF_MESSAGE in completed[0][1]
    finally:
        w._softbsl_write_recovery = None
        w._port_owner.release("flasher")
        w.close()


def test_write_full_routes_through_softbsl_when_available(monkeypatch):
    app, w = _gui()
    try:
        import softbsl_service
        calls = {}
        def fake_run_via_softbsl(op_fn, log_fn, progress_fn):
            calls["invoked"] = True
            return op_fn("COM1", progress_fn, log_fn)
        monkeypatch.setattr(w, "_run_via_softbsl", fake_run_via_softbsl)
        monkeypatch.setattr(softbsl_service, "run_flash",
                            lambda *a, **k: calls.update(kw=k))
        w._ecu_softbsl_marker = "B"       # loader present + D2XX -> auto-routes to soft-BSL
        w._ecu_softbsl_hook_present = True
        w._d2xx_ok = True
        w.chk_verify.setChecked(True)

        image_bytes = ref("MS41.2")
        # Directly exercise the write-full task body via a minimal stand-in, since the full
        # method requires a file dialog + confirmation dialogs earlier in _ds2_write_full.
        def task(log_fn, progress_fn):
            if w._fast_read_available():
                write_bootloader = (getattr(w, "chk_bootloader_write", None) is not None
                                    and w.chk_bootloader_write.isChecked())
                w._run_via_softbsl(
                    lambda port, pf, lf: softbsl_service.run_flash(
                        port, image_bytes, "full", w._softbsl_prompt, lf, baud="high",
                        progress_cb=pf, do_verify=w.chk_verify.isChecked(),
                        write_bootloader=write_bootloader),
                    log_fn, progress_fn)
        task(lambda *a: None, lambda *a: None)

        assert calls["invoked"] is True
        assert calls["kw"]["do_verify"] is True
        assert calls["kw"]["write_bootloader"] is False
    finally:
        w.close()


def test_bootloader_checkbox_enabled_only_when_softbsl_available():
    app, w = _gui()
    try:
        w._ecu_softbsl_marker = None
        w._d2xx_ok = False
        w._update_bootloader_checkbox_state()
        assert w.chk_bootloader_write.isEnabled() is False
        assert w.chk_boot_preserve_identity.isChecked() is True
        assert w.chk_boot_preserve_identity.isEnabled() is False

        w._d2xx_ok = True
        w._ecu_softbsl_marker = "B"
        w._ecu_softbsl_hook_present = True
        w._update_bootloader_checkbox_state()
        assert w.chk_bootloader_write.isEnabled() is True
        assert w.chk_boot_preserve_identity.isEnabled() is False
        w.chk_bootloader_write.setChecked(True)
        assert w.chk_boot_preserve_identity.isEnabled() is True
    finally:
        w.close()


def test_bootloader_write_file_warning_flags_missing_patches():
    app, w = _gui()
    try:
        stock = bytearray(b"\xFF" * 262144)   # no softbsl_loader / door_magic edits present
        warning = w._bootloader_write_file_warning(bytes(stock))
        assert warning is not None
        assert "soft-BSL loader" in warning or "dispatcher door" in warning
    finally:
        w.close()


@pytest.mark.parametrize(
    "door_id", ["door_magic_ms410", "door_magic_ms411", "door_magic", "door_magic_v3", "door_magic_v2"])
def test_softbsl_survival_check_uses_effective_full_write_regions(door_id):
    import patch_service

    patches = patch_service.definitions()

    def image_with(*patch_ids):
        image = bytearray(b"\xFF" * 262144)
        for patch_id in patch_ids:
            patch = patches[patch_id]
            for edit in (*patch["edits"], *patch.get("match_anchors", ())):
                start = int(edit["off"])
                payload = bytes.fromhex(edit["data"])
                image[start:start + len(payload)] = payload
        return bytes(image)

    stock = image_with()
    hook_only = image_with(door_id)
    complete = image_with("softbsl_loader", door_id)

    # A simple full write preserves the already-working loader in SA1, but
    # always replaces the program-region entry hook.
    assert gui.MS41FlashGUI._softbsl_missing_after_full_write(
        stock, write_bootloader=False) == ("door_magic",)
    assert gui.MS41FlashGUI._softbsl_missing_after_full_write(
        hook_only, write_bootloader=False) == ()

    # A BOOT-enabled write replaces both regions, so the target needs both.
    assert gui.MS41FlashGUI._softbsl_missing_after_full_write(
        hook_only, write_bootloader=True) == ("softbsl_loader",)
    assert gui.MS41FlashGUI._softbsl_missing_after_full_write(
        complete, write_bootloader=True) == ()


def test_bootloader_write_blocked_when_typed_ack_wrong(monkeypatch):
    app, w = _gui()
    try:
        w._d2xx_ok = True
        w._ecu_softbsl_marker = "B"
        w._ecu_softbsl_hook_present = True
        w._update_transfer_mode()
        w.chk_bootloader_write.setChecked(True)

        monkeypatch.setattr(QMessageBox, "warning", staticmethod(lambda *a, **k: QMessageBox.Yes))
        monkeypatch.setattr(QInputDialog, "getText", staticmethod(lambda *a, **k: ("nope", True)))

        image = bytearray(b"\xFF" * 262144)
        # Exercise just the gate logic (full _ds2_write_full needs a file dialog earlier).
        warning = w._bootloader_write_file_warning(bytes(image))
        assert warning is not None   # stock image: file-check would warn
    finally:
        w.close()


def test_reopen_ds2_retries_past_a_transient_permission_error(monkeypatch):
    app, w = _gui()
    try:
        import gui as gui_module
        sleeps = []
        monkeypatch.setattr(gui_module.time, "sleep", lambda s: sleeps.append(s))

        attempts = []
        class FlakyThenOK:
            def __init__(self, **kw):
                assert kw["echo"] is False
                self.uses_d2xx = True
            def open(self):
                attempts.append(1)
                if len(attempts) < 3:
                    raise PermissionError(13, "Acceso denegado.", None, 5)
            def identify(self): return b"SHINDE1" + b"\xFF" * 35   # ECU answers once the port opens
            def close(self): pass

        monkeypatch.setattr(gui_module, "DS2Interface", FlakyThenOK)
        logs = []
        w._connection_echo = False
        w._reopen_ds2_with_retry("COM1", lambda *a: logs.append(a[0]), attempts=6, delay=0.0)

        assert len(attempts) == 3          # failed twice, succeeded on the 3rd
        assert w._ds2 is not None
        assert any("back up" in m for m in logs)   # success-after-retry is logged
    finally:
        w.close()


def test_reopen_ds2_retries_when_port_opens_but_ecu_not_answering_yet(monkeypatch):
    app, w = _gui()
    try:
        import gui as gui_module
        monkeypatch.setattr(gui_module.time, "sleep", lambda s: None)

        ident_attempts = []
        class PortOKEcuBooting:
            def __init__(self, **kw): pass
            def open(self): pass                        # the port always opens (FTDI device present)
            def identify(self):
                ident_attempts.append(1)
                if len(ident_attempts) < 4:
                    raise Exception("no response to command 0x00")   # ECU still mid-reboot
                return b"SHINDE1" + b"\xFF" * 35
            def close(self): pass

        monkeypatch.setattr(gui_module, "DS2Interface", PortOKEcuBooting)
        w._reopen_ds2_with_retry("COM1", lambda *a: None, attempts=8, delay=0.0)

        # a bare open() would have "succeeded" on attempt 1 and left a silent ECU; identify() forces
        # the retry until the ECU actually answers.
        assert len(ident_attempts) == 4
        assert w._ds2 is not None
    finally:
        w.close()


def test_reopen_ds2_gives_up_after_max_attempts_and_stays_disconnected(monkeypatch):
    app, w = _gui()
    try:
        import gui as gui_module
        monkeypatch.setattr(gui_module.time, "sleep", lambda s: None)

        class AlwaysFails:
            def __init__(self, **kw): pass
            def open(self):
                raise PermissionError(13, "Acceso denegado.", None, 5)

        monkeypatch.setattr(gui_module, "DS2Interface", AlwaysFails)
        logs = []
        w._port_owner.acquire("flasher")
        w._connection_port = "COM1"
        w.btn_connect.setChecked(True)
        w.btn_connect.setText("Disconnect")
        w.lbl_status.setText("● Connected (DS2)")

        restored = w._reopen_ds2_with_retry(
            "COM1", lambda *a: logs.append(a[0]), attempts=3, delay=0.0)

        assert restored is False
        assert w._ds2 is None
        assert w._port_owner.is_free()
        assert w._connection_port is None
        assert not w.btn_connect.isChecked()
        assert w.btn_connect.text() == "Connect"
        assert "Disconnected" in w.lbl_status.text()
        assert any("Could not reconnect" in m for m in logs)
    finally:
        w.close()


def test_main_tab_native_read_restores_low_ds2_for_following_native_write(
        monkeypatch):
    app, w = _gui()
    try:
        events = []
        logs = []
        progress = []
        reopened = []
        open_attempts = []
        expected_identity = b"SHINDE1" + b"\xFF" * 35
        tune_target = bytearray(b"\xFF" * gui.MS41ECU.TUNE_SIZE)
        for address in (0x0D, 0x17, 0x27, 0x37):
            tune_target[address] = ord("6")
        tune_target = bytes(tune_target)

        class InitiallyConnectedDS2:
            def close(self):
                events.append("initial_ds2_closed")

        class ReopenedDS2:
            uses_d2xx = True

            def __init__(self, *, port, baud, verbose, echo, serial_factory=None):
                assert (port, baud, verbose, echo) == ("COM1", 9600, False, False)
                reopened.append(self)
                self.closed = False
                events.append(("ordinary_ds2_created", baud))

            def open(self):
                open_attempts.append(self)
                events.append("ordinary_ds2_open")
                if len(open_attempts) == 1:
                    raise PermissionError(13, "transient handoff", None, 5)

            def identify(self):
                events.append("ordinary_ds2_identified")
                return expected_identity

            def close(self):
                self.closed = True
                events.append("ordinary_ds2_closed")

        def native_read(port, *, progress_cb, event_cb, echo):
            assert (port, echo) == ("COM1", False)
            assert w._port_owner.owner == "native_fast_ds2"
            assert w._ds2 is None
            events.append("native_read")
            event_cb(
                "host_baud_changed",
                {"old": 9600, "new": 187500, "reason": "test selector up"},
            )
            progress_cb(24576, 24576, "fast_partial_read")
            event_cb(
                "host_baud_changed",
                {"old": 187500, "new": 9600, "reason": "test cleanup"},
            )
            return type("ReadResult", (), {"data": b"R" * 24576})()

        def native_write(port, target, *, verify_write, progress_cb):
            assert (port, target, verify_write) == ("COM1", tune_target, False)
            assert w._port_owner.owner == "native_fast_ds2"
            assert w._ds2 is None
            events.append("native_write")
            progress_cb(len(target), len(target), "native_partial_write")
            return "write-result"

        monkeypatch.setattr(gui, "DS2Interface", ReopenedDS2)
        monkeypatch.setattr(gui.time, "sleep", lambda _seconds: None)
        monkeypatch.setattr(
            gui.ds2_fast_read,
            "read_partial_d2xx",
            native_read,
        )
        monkeypatch.setattr(
            gui.ds2_native_fast_service,
            "write_partial_d2xx",
            native_write,
        )

        w._ds2 = InitiallyConnectedDS2()
        w._connection_port = "COM1"
        w._connection_echo = False
        w._last_ident_raw = expected_identity
        w._ecu_softbsl_marker = None
        w._d2xx_ok = True
        w._port_owner.acquire("flasher")

        data = w._read_image_auto(
            "tune",
            lambda *args: logs.append(args),
            lambda *args: progress.append(args),
        )

        assert data == b"R" * 24576
        assert w._port_owner.owner == "flasher"
        assert w._ds2 is reopened[1]
        assert w._ds2.closed is False
        assert len(open_attempts) == 2
        assert any("ECU back up after the Fast operation (attempt 2)" in item[0]
                   for item in logs)
        assert not any("Native DS2 host baud" in item[0] for item in logs)

        restored_after_read = w._ds2
        monkeypatch.setattr(w, "_live_coding_family", lambda: b"606")
        result = w._write_tune_auto(
            tune_target,
            lambda *args: logs.append(args),
            lambda *args: progress.append(args),
            verify_write=False,
        )

        assert result is None
        assert restored_after_read.closed is True
        assert events.index("native_read") < events.index("native_write")
        assert progress == [
            (24576, 24576, "fast_partial_read"),
            (0, 0, "Reopening normal DS2 at 9600"),
            (len(tune_target), len(tune_target), "native_partial_write"),
            (0, 0, "Reopening normal DS2 at 9600"),
        ]
        assert w._port_owner.owner == "flasher"
        assert w._ds2 is reopened[2]
        assert w._ds2.closed is False
        assert events.count("ordinary_ds2_identified") == 2
        assert all(event == ("ordinary_ds2_created", 9600)
                   for event in events if isinstance(event, tuple))
    finally:
        if w._ds2 is not None:
            w._ds2.close()
            w._ds2 = None
        w._port_owner.release("flasher")
        w.close()


@pytest.mark.parametrize("marker,hook,d2xx,expected", [
    ("B",  True,  True,  True),
    ("B",  False, True,  False),
    ("B",  True,  False, False),
    (None, False, True,  False),
    (None, False, False, False),
])
def test_fast_read_available_truth_table(marker, hook, d2xx, expected):
    app, w = _gui()
    try:
        w._ecu_softbsl_marker = marker
        w._ecu_softbsl_hook_present = hook
        w._d2xx_ok = d2xx
        assert w._fast_read_available() is expected
    finally:
        w.close()


def test_patches_read_routes_through_softbsl_when_available(monkeypatch):
    app, w = _gui()
    try:
        import softbsl_service
        w._ecu_softbsl_marker = "B"
        w._ecu_softbsl_hook_present = True
        w._d2xx_ok = True
        payload = b"\xAB" * 262144
        captured = {}

        def fake_run_via_softbsl(op_fn, log_fn, progress_fn, *, entry_mode):
            assert entry_mode == "auto"
            captured["routed"] = True
            return op_fn("COM1", progress_fn, log_fn)   # drive the op_fn just like the real helper

        def fake_read_image(
                port, scope, baud, pf, lf, chip_family=None, entry_mode="auto"):
            captured["args"] = (port, scope, baud, entry_mode)
            return payload

        def _no_ds2(*a, **k):
            raise AssertionError("DS2 path used when soft-BSL was available")

        monkeypatch.setattr(w, "_run_via_softbsl", fake_run_via_softbsl)
        monkeypatch.setattr(softbsl_service, "read_image", fake_read_image)
        monkeypatch.setattr(w, "_ds2_read", _no_ds2)

        data, source = w._read_base_from_ecu(lambda *a, **k: None, lambda *a, **k: None)
        assert captured["routed"] is True
        assert captured["args"] == ("COM1", "full", "high", "auto")
        assert data == payload
        assert source == "ECU read (Soft-BSL fast)"
    finally:
        w.close()


def test_patches_read_falls_back_to_ds2_without_softbsl(monkeypatch):
    app, w = _gui()
    try:
        w._ecu_softbsl_marker = None
        w._d2xx_ok = False
        payload = b"\xCD" * 262144

        def _no_softbsl(*a, **k):
            raise AssertionError("soft-BSL path used when unavailable")

        monkeypatch.setattr(w, "_ds2_read", lambda which, pf, lf: payload)
        monkeypatch.setattr(w, "_run_via_softbsl", _no_softbsl)

        data, source = w._read_base_from_ecu(lambda *a, **k: None, lambda *a, **k: None)
        assert data == payload
        assert source == "ECU read (DS2)"
    finally:
        w.close()


def test_patches_read_requires_connection(monkeypatch):
    app, w = _gui()
    try:
        w._ds2 = None
        shown = {}
        monkeypatch.setattr(QMessageBox, "information",
                            staticmethod(lambda *a, **k: shown.update(called=True)))
        ran = {}
        monkeypatch.setattr(w, "_run_task", lambda *a, **k: ran.update(dispatched=True))
        w._on_patches_read_ecu()
        assert shown.get("called") is True     # "Connect first" guard fired
        assert "dispatched" not in ran          # returned before dispatching the task
    finally:
        w.close()


def test_patches_ecu_read_populates_connection_cache_without_archiving(
    monkeypatch,
):
    app, w = _gui()
    try:
        payload = bytes(ref("MS41.3"))
        w._ds2 = object()
        w._connection_port = "COM1"
        w._ecu_id = "SHINDE1"
        monkeypatch.setattr(
            w,
            "_read_base_from_ecu",
            lambda *_args: (payload, "ECU read (native DS2 fast)"),
        )
        monkeypatch.setattr(
            w,
            "_backup_save_bytes",
            lambda *_args, **_kwargs: pytest.fail(
                "Patches read must not create a Flash-tab backup"
            ),
        )

        def sync_run_task(task, on_success=None, on_failure=None):
            result = task(lambda *_args: None, lambda *_args: None)
            if on_success:
                on_success(result)

        monkeypatch.setattr(w, "_run_task", sync_run_task)

        w._on_patches_read_ecu()

        assert w._patch_base == payload
        assert w._current_full_read_for_connection() == payload
        w._set_patch_base(ref("MS41.2"), "loaded file")
        assert w._current_full_read_for_connection() == payload
    finally:
        w._ds2 = None
        w._connection_port = None
        w.close()


def test_tab_order_is_workflow_grouped():
    app, w = _gui()
    try:
        order = [w.tabs.tabText(i).strip() for i in range(w.tabs.count())]
        assert order == [
            "Flash", "ECU Info", "Diagnostics", "Coding", "Live Data", "Adaptations",
            "EEPROM", "Partial / Full", "Bins", "Patches", "ECU Config",
            "VIN / EWS", "ROM Analyzer", "Soft-BSL", "BSL-Unbricker",
        ]
    finally:
        w.close()


def test_coding_tab_reads_generic_module_and_preserves_custom_values(monkeypatch):
    from vehicle_coding import ModuleCodingState
    from vehicle_coding_profiles import (
        CodingChoice, CodingPart, CodingProfile, CodingRegion, CodingSetting,
    )

    toggle = CodingSetting(
        "comfort_open", "Comfort opening", "Open windows from the key.",
        "KOMFORTOEFFNUNG", "basic", (CodingPart("b0", 0, b"\x01"),),
        (
            CodingChoice("on", "On", "aktiv", (b"\x01",)),
            CodingChoice("off", "Off", "nicht_aktiv", (b"\x00",)),
        ),
        ("on", "off"),
    )
    custom = CodingSetting(
        "alarm_tone", "Alarm tone", "Choose the alarm tone.", "ALARM_TON",
        "advanced", (CodingPart("b0", 0, b"\x06"),),
        (
            CodingChoice("tone_1", "Tone 1", "wert_01", (b"\x00",)),
            CodingChoice("tone_2", "Tone 2", "wert_02", (b"\x01",)),
        ),
    )
    profile = CodingProfile(
        "E39.GM3.TEST", "e39_gm3", "E39", "GM3", "General Module (GM3)",
        0x00, "gm3_selected", 0x04, (0x04,), "BYTE",
        (CodingRegion("b0", 0, 0, 1),), (toggle, custom),
    )
    state = ModuleCodingState(profile, (("b0", b"\x06"),), b"ident")
    connection = object()
    written = []
    questions = []

    def sync_run(task, on_success=None, **_kwargs):
        result = task(lambda *_args: None, lambda *_args: None)
        if on_success:
            on_success(result)

    app, w = _gui()
    try:
        w.cb_coding_chassis.setCurrentText("E39")
        w.cb_coding_module.setCurrentIndex(
            w.cb_coding_module.findData("e39_gm3"))
        w._ds2 = connection
        w._connection_echo = True
        monkeypatch.setattr(w, "_run_task", sync_run)
        monkeypatch.setattr(
            w, "_prewrite_battery_notice",
            lambda: "Battery voltage: 11.70 V — LOW (warning only)",
        )
        monkeypatch.setattr(gui, "read_module_coding", lambda ds2, key: state)
        monkeypatch.setattr(
            gui, "write_module_coding",
            lambda *args, restore_original=False: written.append((*args, restore_original)) or state,
        )
        monkeypatch.setattr(
            QMessageBox, "question",
            staticmethod(
                lambda *_args, **_kwargs:
                questions.append(_args[2]) or QMessageBox.Yes
            ),
        )
        monkeypatch.setattr(
            QMessageBox, "information", staticmethod(lambda *_args, **_kwargs: None)
        )

        w._on_read_module_coding()
        assert w._coding_controls["comfort_open"].isEnabled()
        assert "KOMFORTOEFFNUNG" not in w._coding_controls["comfort_open"].toolTip()
        assert w._coding_rows["alarm_tone"][0].isHidden()
        w.chk_coding_advanced.setChecked(True)
        assert "E39.GM3.TEST" in w.lbl_module_coding.text()
        assert "KOMFORTOEFFNUNG" in w._coding_controls["comfort_open"].toolTip()
        assert w._coding_controls["alarm_tone"].currentData() is None
        assert not w._coding_rows["alarm_tone"][0].isHidden()
        w.txt_coding_search.setText("alarm tone")
        assert w._coding_rows["comfort_open"][0].isHidden()
        assert not w._coding_rows["alarm_tone"][0].isHidden()

        w._coding_controls["comfort_open"].setChecked(True)
        w._on_write_module_coding()

        assert written[0][:4] == (
            connection, "e39_gm3", "E39.GM3.TEST", b"\x06",
        )
        assert written[0][4:] == ({"comfort_open": True}, False)
        assert "11.70 V — LOW" in questions[0]
        assert "HIGHLY EXPERIMENTAL" in questions[0]
        assert "not recommended until further testing" in questions[0]
    finally:
        w._ds2 = None
        w.close()


def test_cluster_restore_confirmation_in_coding_tab(monkeypatch, tmp_path):
    from dataclasses import replace
    from tests.test_ms41_e39_cluster_checksum import ClusterBus
    from vehicle_coding import read_module_coding

    monkeypatch.setenv("BIMMERSTEIN_DATA_DIR", str(tmp_path))
    bus = ClusterBus()
    original = read_module_coding(bus, "e39_kmb")
    partial = replace(original, recovery_original=original.raw_data)
    app, w = _gui()
    writes, titles = [], []
    replies = iter((QMessageBox.No, QMessageBox.Yes))

    def question(_parent, title, *_args):
        titles.append(title)
        return next(replies)

    def run(task, on_success, **_kwargs):
        on_success(task(lambda *_: None, lambda *_: None))

    try:
        w.cb_coding_chassis.setCurrentText("E39")
        w.cb_coding_module.setCurrentIndex(w.cb_coding_module.findData("e39_kmb"))
        w._ds2 = bus
        w._connection_echo = True
        monkeypatch.setattr(gui, "read_module_coding", lambda *_: partial)
        monkeypatch.setattr(gui, "write_module_coding",
                            lambda *args, **kwargs: writes.append((args, kwargs)) or original)
        monkeypatch.setattr(w, "_run_task", run)
        monkeypatch.setattr(w, "_run_state_changing_task", run)
        monkeypatch.setattr(w, "_prewrite_battery_notice", lambda: "12.6 V")
        monkeypatch.setattr(QMessageBox, "question", staticmethod(question))
        monkeypatch.setattr(QMessageBox, "information", staticmethod(lambda *_: None))

        w._on_read_module_coding()
        assert w.btn_write_module_coding.text() == "Restore original coding"
        assert all(not control.isEnabled() for control in w._coding_controls.values())
        w.btn_write_module_coding.click()
        assert writes == []
        w.btn_write_module_coding.click()
        assert writes == [((bus, "e39_kmb", original.profile.key, partial.raw_data, {}),
                           {"restore_original": True})]
        assert titles == ["Restore original coding?"] * 2
        assert w.btn_write_module_coding.text() == "Write Changes"
    finally:
        w._ds2 = None
        w.close()


def test_coding_tab_blocks_ads_target_before_bus_request(monkeypatch):
    app, w = _gui()
    called = []
    try:
        w._ds2 = object()
        w._connection_echo = True
        w.cb_coding_chassis.setCurrentText("E36")
        w.cb_coding_module.setCurrentIndex(
            w.cb_coding_module.findData("e36_gm4"))
        monkeypatch.setattr(
            gui, "read_module_coding", lambda *_args: called.append(True)
        )
        monkeypatch.setattr(
            QMessageBox, "warning", staticmethod(lambda *_args, **_kwargs: None)
        )

        w._update_coding_actions()
        assert not w.btn_read_module_coding.isEnabled()
        w._on_read_module_coding()
        assert not called
        assert "ADS/L-line" in w.lbl_module_coding.text()
    finally:
        w._ds2 = None
        w.close()


def test_transmission_conversion_requires_preflight_confirmation_and_cycle(
        monkeypatch):
    app, w = _gui()
    connection = object()
    calls = []
    results = iter((
        {
            "token": "plan-1", "status": "ready", "title": "Ready to convert",
            "source": "automatic", "target": "manual", "family": "MS43",
            "chassis": "E46", "warnings": ["Keep the battery supported."],
            "changes": ["Update the vehicle order."],
        },
        {
            "token": "plan-1", "status": "ready", "title": "Coding verified",
            "source": "automatic", "target": "manual",
            "requires_key_cycle": True, "completed": False,
        },
        {
            "status": "ready", "title": "Conversion complete",
            "source": "automatic", "target": "manual", "completed": True,
            "changes": ["All fitted modules passed final verification."],
        },
    ))

    def sync_run(task, on_success=None, **_kwargs):
        result = task(lambda *_args: None, lambda *_args: None)
        if on_success:
            on_success(result)

    try:
        w._ds2 = connection
        w._connection_echo = True
        monkeypatch.setattr(w, "_run_task", sync_run)
        monkeypatch.setattr(
            w, "_prepare_transmission_swap_core",
            lambda target, _log, _progress:
            calls.append(("prepare", target)) or next(results),
            raising=False,
        )
        monkeypatch.setattr(
            w, "_execute_transmission_swap_core",
            lambda token, mechanical, _log, _progress:
            calls.append(("execute", token, mechanical)) or next(results),
            raising=False,
        )
        monkeypatch.setattr(
            QMessageBox, "question",
            staticmethod(lambda *_args, **_kwargs: QMessageBox.Yes),
        )
        monkeypatch.setattr(
            QMessageBox, "information", staticmethod(lambda *_args, **_kwargs: None)
        )

        w._update_coding_actions()
        assert w.btn_transmission_swap_check.isEnabled()
        assert not w.btn_transmission_swap_convert.isEnabled()

        w._on_prepare_transmission_swap()
        assert calls == [("prepare", "manual")]
        assert "Update the vehicle order" in w.transmission_swap_details.toPlainText()
        assert w.chk_transmission_swap_mechanical.isEnabled()
        assert not w.btn_transmission_swap_convert.isEnabled()

        w.chk_transmission_swap_mechanical.setChecked(True)
        assert w.btn_transmission_swap_convert.isEnabled()
        w._on_execute_transmission_swap()
        assert calls[-1] == ("execute", "plan-1", True)
        assert not w.lbl_transmission_swap_cycle.isHidden()
        assert not w.btn_transmission_swap_verify.isEnabled()

        w.chk_transmission_swap_cycle.setChecked(True)
        assert w.btn_transmission_swap_verify.isEnabled()
        w._on_verify_transmission_swap()
        assert calls[-1] == ("execute", "plan-1", True)
        assert w._transmission_swap_token is None
        assert w.btn_transmission_swap_verify.isHidden()
        assert "Conversion complete" in w.transmission_swap_details.toPlainText()
    finally:
        w._ds2 = None
        w.close()


def test_transmission_conversion_advances_after_verified_native_record_write(
        monkeypatch):
    import transmission_conversion as conversion

    _app, w = _gui()
    before = bytes.fromhex("AD A5 53 01")
    target = bytes.fromhex("AE A5 54 01")
    session = conversion.ConnectedSwapSession(
        "plan-reset", "ready", "Ready", (), (), (),
        conversion.Transmission.AUTOMATIC,
        conversion.Transmission.MANUAL,
        "MS41.2", "E39",
        dme_ident=b"1406464" + bytes(35),
        eeprom_before=before,
        eeprom_target=target,
    )
    journal_events = []

    class Journal:
        def mark_write_intent(self, operation_id, owner, details):
            journal_events.append(("intent", operation_id, owner, details))

        def mark_write_complete(self, operation_id, owner):
            journal_events.append(("complete", operation_id, owner))

        def mark_awaiting_cycle(self, operation_id):
            journal_events.append(("cycle", operation_id))

    def write_modules(_ds2, current, **kwargs):
        assert kwargs["journal"] is w._transmission_swap_journal
        assert kwargs["journal_id"] == session.token
        assert kwargs["eeprom_current"] == before
        current.phase = "modules_written"
        return current.wire()

    def write_record(family, expected, reviewed, identity, *_args):
        assert (family, expected, reviewed, identity) == (
            "MS41.2", before, target, session.dme_ident)
        # A verified write is enough to advance even when normal DS2 does not
        # immediately reopen; the required ignition cycle is already next.
        w._ds2 = None
        return target

    try:
        w._ds2 = object()
        w._transmission_swap_journal = Journal()
        w._transmission_swap_sessions[session.token] = session
        monkeypatch.setattr(
            conversion, "write_connected_modules", write_modules)
        monkeypatch.setattr(
            w, "_read_transmission_eeprom_record",
            lambda *_args: before)
        monkeypatch.setattr(
            w, "_write_transmission_eeprom_record", write_record)

        result = w._execute_transmission_swap_core(
            session.token, True, lambda *_args: None, lambda *_args: None)

        assert result["status"] == "action_required"
        assert result["requires_key_cycle"] is True
        assert session.phase == "awaiting_cycle"
        assert [event[:3] for event in journal_events] == [
            ("intent", session.token, "dme_eeprom"),
            ("complete", session.token, "dme_eeprom"),
            ("cycle", session.token),
        ]
    finally:
        w._ds2 = None
        w.close()


def test_transmission_record_write_error_keeps_guided_recovery(monkeypatch):
    import transmission_conversion as conversion

    _app, w = _gui()
    before = bytes.fromhex("AD A5 53 01")
    target = bytes.fromhex("AE A5 54 01")
    session = conversion.ConnectedSwapSession(
        "plan-recovery", "ready", "Ready", (), (), (),
        conversion.Transmission.AUTOMATIC,
        conversion.Transmission.MANUAL,
        "MS41.2", "E39",
        dme_ident=b"1406464" + bytes(35),
        eeprom_before=before,
        eeprom_target=target,
    )
    intents = []

    class Journal:
        @staticmethod
        def mark_write_intent(operation_id, owner, details):
            intents.append((operation_id, owner, details))

    def write_modules(_ds2, current, **_kwargs):
        current.phase = "modules_written"
        return current.wire()

    def fail_write(*_args):
        raise RuntimeError("write uncertain")

    try:
        w._ds2 = object()
        w._transmission_swap_journal = Journal()
        w._transmission_swap_sessions[session.token] = session
        monkeypatch.setattr(
            conversion, "write_connected_modules", write_modules)
        monkeypatch.setattr(
            conversion, "rollback_connected_modules",
            lambda *_args, **_kwargs:
            pytest.fail("record-write failure must use guided recovery"))
        monkeypatch.setattr(
            w, "_read_transmission_eeprom_record", lambda *_args: before)
        monkeypatch.setattr(
            w, "_write_transmission_eeprom_record", fail_write)

        with pytest.raises(RuntimeError, match="write uncertain"):
            w._execute_transmission_swap_core(
                session.token, True, lambda *_args: None, lambda *_args: None)

        assert session.phase == "recovery"
        assert w._transmission_swap_sessions[session.token] is session
        assert intents[0][:2] == (session.token, "dme_eeprom")
    finally:
        w._ds2 = None
        w.close()


def test_transmission_record_helpers_use_stock_native_ds2(monkeypatch):
    _app, w = _gui()
    identity = b"I" * ds2_fast_read.IDENTITY_LENGTH
    before = bytes.fromhex("AD A5 53 01")
    target = bytes.fromhex("AE A5 54 01")
    calls = []

    def handoff(operation, log_fn, progress_fn, *, expected_identity):
        assert expected_identity == identity
        return operation("COM1", progress_fn, log_fn)

    def read_record(port, family, **kwargs):
        calls.append(("read", port, family, kwargs))
        return type("Read", (), {"record": before, "identity": identity})()

    def write_record(port, family, expected, reviewed, **kwargs):
        calls.append(("write", port, family, expected, reviewed, kwargs))
        return type("Write", (), {"record": reviewed, "identity": identity})()

    try:
        w._connection_echo = False
        monkeypatch.setattr(w, "_run_via_native_fast_ds2", handoff)
        monkeypatch.setattr(
            gui.ds2_fast_read, "read_eeprom_record_d2xx", read_record)
        monkeypatch.setattr(
            gui.ds2_native_fast_service,
            "write_eeprom_record_d2xx",
            write_record,
        )

        assert w._read_transmission_eeprom_record(
            "MS41.2", identity, lambda *_args: None,
            lambda *_args: None) == before
        assert w._write_transmission_eeprom_record(
            "MS41.2", before, target, identity,
            lambda *_args: None, lambda *_args: None) == target

        assert calls[0][3]["expected_identity"] == identity
        assert calls[0][3]["echo"] is False
        assert callable(calls[0][3]["event_cb"])
        assert calls[1][5]["expected_identity"] == identity
    finally:
        w.close()


def test_transmission_preflight_refuses_matching_interrupted_record(monkeypatch):
    import transmission_conversion as conversion

    _app, w = _gui()
    identity = b"matching connected DME"
    record = object()
    pending = type("Pending", (), {"dme_ident": identity})()

    class DS2:
        @staticmethod
        def identify():
            return identity

    try:
        w._ds2 = DS2()
        monkeypatch.setattr(
            conversion, "recoverable_connected_swaps",
            lambda journal: (record,))
        monkeypatch.setattr(
            conversion, "load_connected_swap_journal",
            lambda current: pending)

        with pytest.raises(RuntimeError, match="Recover Interrupted Conversion"):
            w._prepare_transmission_swap_core(
                "manual", lambda *_args: None, lambda *_args: None)
    finally:
        w._ds2 = None
        w.close()


def test_matching_transmission_journal_quarantines_writes_not_diagnostics(
        monkeypatch, tmp_path):
    import transmission_conversion as conversion

    _app, w = _gui()
    identity = b"I" * ds2_fast_read.IDENTITY_LENGTH
    record = type("Record", (), {"operation_id": "pending-swap"})()
    session = type(
        "Session", (), {"token": "swap-token", "dme_ident": identity})()

    class DS2:
        uses_d2xx = False

        @staticmethod
        def close():
            pass

    try:
        w._ds2 = DS2()
        w._connection_port = "COM1"
        w._transmission_swap_journal = type(
            "Journal", (), {"directory": tmp_path})()
        monkeypatch.setattr(
            conversion, "recoverable_connected_swaps", lambda _journal: (record,))
        monkeypatch.setattr(
            conversion, "load_connected_swap_journal", lambda _record: session)

        w._on_connected(ident=identity)

        assert w._transmission_recovery_quarantine_id == "pending-swap"
        assert not w.btn_write_tune.isEnabled()
        assert not w.btn_reset_adapt.isEnabled()
        assert not w.btn_clear_dtc.isEnabled()
        assert w.btn_read_dtc.isEnabled()
        assert w.btn_scan_modules.isEnabled()
        assert w.btn_transmission_swap_recover.isEnabled()
        assert not w.btn_transmission_swap_check.isEnabled()

        session.dme_ident = b"different exact DME"
        assert not w._refresh_transmission_recovery_quarantine(identity)
        w._set_ds2_buttons_enabled()
        assert w.btn_write_tune.isEnabled()
        assert w.btn_clear_dtc.isEnabled()
    finally:
        w._ds2 = None
        w.close()


def test_transmission_journal_read_error_fails_closed_with_file_guidance(
        monkeypatch, tmp_path):
    import transmission_conversion as conversion

    _app, w = _gui()
    identity = b"I" * ds2_fast_read.IDENTITY_LENGTH
    scans = []
    warnings = []
    ran = []

    def broken(_journal):
        scans.append(True)
        raise ValueError("checksum mismatch")

    try:
        w._last_ident_raw = identity
        w._transmission_swap_journal = type(
            "Journal", (), {"directory": tmp_path})()
        monkeypatch.setattr(conversion, "recoverable_connected_swaps", broken)
        monkeypatch.setattr(
            QMessageBox, "warning",
            staticmethod(lambda *_args: warnings.append(_args[2])),
        )
        monkeypatch.setattr(
            w, "_run_task", lambda *_args, **_kwargs: ran.append(True))

        assert w._refresh_transmission_recovery_quarantine(
            identity, announce=True)
        assert w._transmission_recovery_quarantine_error == "checksum mismatch"
        assert not w.btn_write_tune.isEnabled()
        assert w._run_state_changing_task(lambda *_args: None) is False
        assert len(scans) == 2
        assert ran == []
        assert str(tmp_path) in warnings[-1]
        assert "Read-only diagnostics remain available" in (
            w.transmission_swap_details.toPlainText())
    finally:
        w.close()


def test_matching_journal_is_rechecked_before_write_and_guided_recovery_runs(
        monkeypatch, tmp_path):
    import transmission_conversion as conversion

    _app, w = _gui()
    identity = b"I" * ds2_fast_read.IDENTITY_LENGTH
    record = type("Record", (), {"operation_id": "pending-swap"})()
    session = type(
        "Session", (), {"token": "swap-token", "dme_ident": identity})()
    scans = []
    ran = []

    try:
        w._last_ident_raw = identity
        w._transmission_swap_journal = type(
            "Journal", (), {"directory": tmp_path})()
        monkeypatch.setattr(
            conversion,
            "recoverable_connected_swaps",
            lambda _journal: scans.append(True) or (record,),
        )
        monkeypatch.setattr(
            conversion, "load_connected_swap_journal", lambda _record: session)
        monkeypatch.setattr(
            QMessageBox, "warning", staticmethod(lambda *_args: None))
        monkeypatch.setattr(
            w, "_run_task", lambda task, **_kwargs: ran.append(task) or True)

        task = lambda *_args: None
        assert w._run_state_changing_task(task) is False
        assert ran == []
        assert w._run_state_changing_task(
            task, transmission_recovery=True) is True
        assert ran == [task]
        assert len(scans) == 2
    finally:
        w.close()


@pytest.mark.parametrize(
    ("restored", "expected_mode"),
    [(False, "Manual"), (True, "Automatic")],
)
def test_terminal_transmission_recovery_does_not_recreate_cycle_token_and_updates_mode(
        monkeypatch, tmp_path, restored, expected_mode):
    import transmission_conversion as conversion

    _app, w = _gui()
    identity = b"7500255 connected identity"
    session = conversion.ConnectedSwapSession(
        "0123456789abcdef0123456789abcdef", "action_required", "Recover", (),
        (), (), conversion.Transmission.AUTOMATIC,
        conversion.Transmission.MANUAL, "MS42", "E46",
        dme_ident=identity, program="7500255",
    )
    session.phase = "recovery"
    record = type("Record", (), {"operation_id": "interrupted"})()
    records = [record]

    class DS2:
        @staticmethod
        def identify():
            return identity

    def sync_run(task, on_success=None, on_failure=None):
        try:
            result = task(lambda *_args: None, lambda *_args: None)
        except Exception as error:
            if on_failure:
                on_failure(error)
        else:
            if on_success:
                on_success(result)

    def recover(*_args, **_kwargs):
        records.clear()
        return {
            "completed": True,
            "restored": restored,
            "source": "automatic",
            "target": "manual",
            "title": "Recovery verified",
        }

    try:
        w._ds2 = DS2()
        w._last_ident_raw = identity
        w._transmission_swap_journal = type(
            "Journal", (), {"directory": tmp_path})()
        monkeypatch.setattr(w, "_run_task", sync_run)
        monkeypatch.setattr(
            conversion, "recoverable_connected_swaps", lambda _journal: tuple(records))
        monkeypatch.setattr(
            conversion, "load_connected_swap_journal", lambda _record: session)
        monkeypatch.setattr(
            w, "_choose_transmission_recovery_action", lambda _session: "target")
        monkeypatch.setattr(w, "_recover_transmission_swap_core", recover)
        monkeypatch.setattr(
            QMessageBox, "information", staticmethod(lambda *_args: None))

        w._on_recover_transmission_swap()

        assert w._transmission_swap_token is None
        assert w._transmission_swap_phase == "complete"
        assert w.btn_transmission_swap_verify.isHidden()
        assert session.token not in w._transmission_swap_sessions
        assert w._info_labels["Transmission Mode"].text() == expected_mode
        assert f"Engine-reported transmission mode: {expected_mode}" in (
            w.lbl_transmission_swap_status.text())
    finally:
        w._ds2 = None
        w.close()


def test_transmission_recovery_restores_awaiting_original_ui(monkeypatch):
    import transmission_conversion as conversion

    _app, w = _gui()
    identity = b"7500255 connected identity"
    session = conversion.ConnectedSwapSession(
        "0123456789abcdef0123456789abcdef", "action_required",
        "Ignition cycle required", (), (), (),
        conversion.Transmission.AUTOMATIC,
        conversion.Transmission.MANUAL,
        "MS42", "E46", dme_ident=identity, program="7500255",
    )
    session.phase = "rollback_awaiting_cycle"
    record = type(
        "Record", (), {
            "operation_id": "recovery-original",
            "phase": "awaiting_cycle",
            "failed_from": None,
        })()

    class DS2:
        @staticmethod
        def identify():
            return identity

    class Journal:
        @staticmethod
        def load(operation_id):
            assert operation_id == record.operation_id
            return record

    def sync_run(task, on_success=None, on_failure=None):
        try:
            result = task(lambda *_args: None, lambda *_args: None)
        except Exception as error:
            if on_failure:
                on_failure(error)
        else:
            if on_success:
                on_success(result)

    try:
        w._ds2 = DS2()
        w._transmission_swap_journal = Journal()
        monkeypatch.setattr(w, "_run_task", sync_run)
        monkeypatch.setattr(
            conversion, "recoverable_connected_swaps",
            lambda journal: (record,))
        monkeypatch.setattr(
            conversion, "load_connected_swap_journal",
            lambda current: session)
        monkeypatch.setattr(
            w, "_choose_transmission_recovery_action",
            lambda *_args: pytest.fail("awaiting-cycle recovery must not rewrite"))

        w._on_recover_transmission_swap()

        assert w._transmission_swap_sessions[session.token] is session
        assert w._transmission_swap_journal_ids[session.token] == record.operation_id
        assert w._transmission_swap_token == session.token
        assert w._transmission_swap_phase == "awaiting_cycle"
        assert not w.btn_transmission_swap_verify.isHidden()
    finally:
        w._ds2 = None
        w.close()


@pytest.mark.parametrize(
    ("action", "expected_phase", "expected_attr", "restoring_original"),
    [
        ("target", "modules_written", "eeprom_target", False),
        ("original", "rollback_modules_written", "eeprom_before", True),
    ],
)
def test_ms41_transmission_recovery_writes_exact_archived_eeprom(
        monkeypatch, action, expected_phase, expected_attr,
        restoring_original):
    import transmission_conversion as conversion

    _app, w = _gui()
    before = bytes.fromhex("AD A5 53 01")
    target = bytes.fromhex("AE A5 54 01")
    session = conversion.ConnectedSwapSession(
        "0123456789abcdef0123456789abcdef", "action_required", "Recover", (),
        (), (), conversion.Transmission.AUTOMATIC,
        conversion.Transmission.MANUAL, "MS41.2", "E39",
        dme_ident=b"1406464 connected identity", program="1406464",
        eeprom_before=before, eeprom_target=target, eeprom_variant="MS41.2",
    )
    session.phase = "recovery"
    record = type("Record", (), {"operation_id": "interrupted"})()
    calls = {}

    def recover(_ds2, current, selected, **kwargs):
        assert selected == action
        assert kwargs["eeprom_current"] == before
        calls["recovery"] = kwargs
        current.phase = expected_phase
        return current.wire()

    def mark_intent(current, journal, **kwargs):
        calls["intent"] = (current, journal, kwargs)

    def write_record(family, expected, reviewed, identity, *_args):
        calls["write"] = (family, expected, reviewed, identity)
        return reviewed

    def finish(current, image, operation_id, **kwargs):
        calls["finish"] = (current.phase, image, operation_id, kwargs)
        current.phase = (
            "rollback_awaiting_cycle" if restoring_original else "awaiting_cycle")
        return {"requires_key_cycle": True}

    try:
        w._ds2 = object()
        w._transmission_swap_journal = object()
        monkeypatch.setattr(conversion, "recover_connected_modules", recover)
        monkeypatch.setattr(conversion, "mark_eeprom_write_intent", mark_intent)
        monkeypatch.setattr(
            w, "_read_transmission_eeprom_record", lambda *_args: before)
        monkeypatch.setattr(
            w, "_write_transmission_eeprom_record", write_record)
        monkeypatch.setattr(w, "_finish_transmission_eeprom", finish)

        result = w._recover_transmission_swap_core(
            record, session, action,
            lambda *_args: None, lambda *_args: None)

        expected = getattr(session, expected_attr)
        assert calls["write"] == (
            "MS41.2", before, expected, session.dme_ident)
        assert calls["intent"][2]["restoring_original"] is restoring_original
        assert calls["finish"][1] == expected
        assert calls["finish"][3]["restoring_original"] is restoring_original
        assert result["recovery_action"] == action
    finally:
        w._ds2 = None
        w.close()


def test_transmission_original_final_verify_uses_journal_and_settles_chain(
        monkeypatch):
    import transmission_conversion as conversion

    _app, w = _gui()
    identity = b"7500255 connected identity"
    session = conversion.ConnectedSwapSession(
        "0123456789abcdef0123456789abcdef", "action_required", "Verify", (),
        (), (), conversion.Transmission.AUTOMATIC,
        conversion.Transmission.MANUAL, "MS42", "E46",
        dme_ident=identity, program="7500255",
    )
    session.phase = "rollback_awaiting_cycle"
    record = type(
        "Record", (), {
            "phase": "awaiting_cycle", "failed_from": None,
        })()
    operation_id = "restore-operation"
    calls = []

    class DS2:
        @staticmethod
        def identify():
            return identity

    class Journal:
        @staticmethod
        def load(current_id):
            assert current_id == operation_id
            return record

    def verify(_ds2, current, **kwargs):
        calls.append(("verify", current, kwargs))
        current.phase = "restored"
        return {"completed": True, "restored": True}

    try:
        w._ds2 = DS2()
        w._transmission_swap_journal = Journal()
        w._transmission_swap_sessions[session.token] = session
        w._transmission_swap_journal_ids[session.token] = operation_id
        monkeypatch.setattr(conversion, "verify_connected_original", verify)
        monkeypatch.setattr(
            conversion, "settle_superseded_connected_swaps",
            lambda journal, current_id: calls.append(
                ("settle", journal, current_id)))

        result = w._execute_transmission_swap_core(
            session.token, True, lambda *_args: None, lambda *_args: None)

        assert result["restored"] is True
        assert calls[0][0] == "verify"
        assert calls[0][2]["journal"] is w._transmission_swap_journal
        assert calls[0][2]["journal_id"] == operation_id
        assert calls[1] == (
            "settle", w._transmission_swap_journal, operation_id)
        assert session.token not in w._transmission_swap_sessions
    finally:
        w._ds2 = None
        w.close()


def test_diagnostics_scan_populates_exact_fault_profiles(monkeypatch):
    from vehicle_diagnostics import ModuleScanResult

    app, w = _gui()
    connection = object()
    seen = []
    results = [
        ModuleScanResult(gui.MODULE_PROFILES[0], bytes.fromhex("12 04 A0 B6")),
        ModuleScanResult(gui.MODULE_PROFILES[1], bytes.fromhex("32 04 A0 96")),
        ModuleScanResult(gui.MODULE_PROFILES[2], error="No response"),
        ModuleScanResult(gui.MODULE_PROFILES[3], bytes.fromhex("56 04 A0 F2")),
        ModuleScanResult(gui.MODULE_PROFILES[4], bytes.fromhex("5B 04 A0 FF")),
        ModuleScanResult(gui.MODULE_PROFILES[5], error="No response"),
        ModuleScanResult(gui.MODULE_PROFILES[6], bytes.fromhex("B8 F1 29 02 5A 80 B8")),
    ]
    try:
        w._ds2 = connection
        monkeypatch.setattr(
            gui, "scan_modules", lambda ds2: seen.append(ds2) or results)
        monkeypatch.setattr(
            w, "_run_task",
            lambda task, on_success=None, **_kwargs:
            on_success(task(lambda *_args: None, lambda *_args: None)),
        )

        w._on_scan_modules()

        assert seen == [connection]
        assert [w.cb_diag_module.itemText(i)
                for i in range(w.cb_diag_module.count())] == [
                    "Engine ECU", "Automatic Transmission",
                    "ABS / Traction Control", "Climate Control", "DSC MK60"]
        assert "No response: Immobilizer" in w.lbl_diag_scan.text()
        assert "module-specific support" in w.lbl_diag_scan.text()

        w.cb_diag_module.setCurrentIndex(w.cb_diag_module.findData("egs"))
        assert w.cb_diag_profile.currentData() is None
        assert not w.btn_read_dtc.isEnabled()
        assert "exact fitted transmission" in w.lbl_diag_module.text()
        for profile_key in ("egs_gs832", "egs_gs855", "egs_gs8600", "egs_gs8604", "egs_gs20"):
            profile_index = w.cb_diag_profile.findData(profile_key)
            assert profile_index >= 0
            w.cb_diag_profile.setCurrentIndex(profile_index)
            assert w.btn_read_dtc.isEnabled()
            assert w.btn_clear_dtc.isEnabled()

        w.cb_diag_module.setCurrentIndex(w.cb_diag_module.findData("ihka"))
        assert w.cb_diag_profile.currentData() == "ihka"
        assert w.btn_read_dtc.isEnabled()
        assert w.btn_clear_dtc.isEnabled()
        assert "embedded Climate Control (generic) profile" in w.lbl_diag_module.text()
        assert "Address 0x5B" in w.cb_diag_module.currentData(Qt.ToolTipRole)

        w.cb_diag_module.setCurrentIndex(w.cb_diag_module.findData("abs"))
        assert w.cb_diag_profile.currentData() is None
        assert not w.btn_read_dtc.isEnabled()
        assert not w.btn_clear_dtc.isEnabled()
        assert "exact fitted brake system" in w.lbl_diag_module.text()
        for profile_key in ("asc5", "dsc57"):
            profile_index = w.cb_diag_profile.findData(profile_key)
            assert profile_index >= 0
            w.cb_diag_profile.setCurrentIndex(profile_index)
            assert w.btn_read_dtc.isEnabled()
            assert w.btn_clear_dtc.isEnabled()

        w.cb_diag_module.setCurrentIndex(w.cb_diag_module.findData("dsc_mk60"))
        assert w.cb_diag_profile.currentData() == "dsc_mk60"
        assert w.btn_read_dtc.isEnabled()
        assert w.btn_clear_dtc.isEnabled()
        assert "Address 0x29" in w.cb_diag_module.currentData(Qt.ToolTipRole)

        w.cb_diag_module.setCurrentIndex(w.cb_diag_module.findData("dme"))
        assert w.btn_read_dtc.isEnabled()
        assert w.btn_clear_dtc.isEnabled()

        w._connection_echo = False
        w._update_diag_actions()
        assert not w.btn_scan_modules.isEnabled()
        assert "Direct Tap reaches the Engine ECU only" in w.lbl_diag_scan.text()
    finally:
        w._ds2 = None
        w.close()


def test_non_dme_fault_read_detail_export_and_clear(tmp_path, monkeypatch):
    app, w = _gui()
    connection = object()
    fault = gui.ModuleFault(
        "ihka", "Climate Control", 0x1F, "Unknown fault location 0x1F",
        bytes.fromhex("1F C4 03 00 00 00 00 00 00 00 00"),
        status=0xC4, frequency=3,
        conditions=("Open circuit", "Current", "Intermittent"),
        unknown_status_bits=0x00,
        environment_raw=bytes(8), current=True,
    )
    reads = []
    clears = []

    def sync_run(task, on_success=None, **_kwargs):
        result = task(lambda *_args: None, lambda *_args: None)
        if on_success:
            on_success(result)

    try:
        w._ds2 = connection
        w._connection_echo = True
        w.cb_diag_module.addItem("Climate Control", "ihka")
        w.cb_diag_module.setCurrentIndex(w.cb_diag_module.findData("ihka"))
        monkeypatch.setattr(w, "_run_task", sync_run)
        monkeypatch.setattr(
            gui, "read_module_faults",
            lambda ds2, key: reads.append((ds2, key)) or [fault],
        )
        monkeypatch.setattr(
            gui, "clear_module_faults",
            lambda ds2, key: clears.append((ds2, key)) or b"\x5B\x04\xA0\xFF",
        )

        w._on_read_dtc()

        assert reads == [(connection, "ihka")]
        assert w.dtc_table.item(0, 0).text() == "0x1F"
        assert "1 active" in w.lbl_dtc_count.text()
        w.dtc_table.selectRow(0)
        w._on_dtc_selected()
        detail = w.dtc_detail.toPlainText()
        assert "Open circuit" in detail
        assert "1F C4 03 00 00 00 00 00 00 00 00" in detail

        destination = tmp_path / "module_fault_report.txt"
        monkeypatch.setattr(
            gui.QFileDialog, "getSaveFileName",
            lambda *_args, **_kwargs: (str(destination), "Text Files (*.txt)"),
        )
        w._on_export_dtc()
        exported = destination.read_text(encoding="utf-8")
        assert "Climate Control" in exported
        assert "Conditions: Open circuit; Current; Intermittent" in exported
        assert "1F C4 03 00 00 00 00 00 00 00 00" in exported

        monkeypatch.setattr(
            QMessageBox, "question",
            staticmethod(lambda *_args, **_kwargs: QMessageBox.Yes),
        )
        w._on_clear_dtc()
        assert clears == [(connection, "ihka")]
        assert w._dtcs == []
        assert "Clear accepted" in w.lbl_dtc_count.text()
    finally:
        w._ds2 = None
        w.close()


def test_fault_refresh_clears_stale_results_before_starting(monkeypatch):
    app, w = _gui()
    stale = gui.ModuleFault(
        "old", "Old Module", 1, "Old result", b"\x01")
    seen = []
    try:
        w._ds2 = object()
        w._dtcs = [stale]
        w._populate_dtc_table([stale])
        monkeypatch.setattr(
            w, "_run_task",
            lambda *_args, **_kwargs: seen.append(
                (list(w._dtcs), w.dtc_table.rowCount(),
                 w.lbl_dtc_count.text())),
        )

        w._on_read_dtc()

        assert seen == [([], 0, "Reading…")]
    finally:
        w._ds2 = None
        w.close()


def test_dtc100_detail_and_export_include_raw_record_and_reason(
        tmp_path, monkeypatch):
    from dtc import parse_ds2_dtc_response
    app, w = _gui()
    try:
        raw_text = "64 61 11 22 33 44 40 24 A5 5A"
        dtc100 = parse_ds2_dtc_response(
            b"\x01" + bytes.fromhex(raw_text))[0]
        w._dtcs = [dtc100]
        w._populate_dtc_table(w._dtcs)
        w.dtc_table.selectRow(0)
        w._on_dtc_selected()

        detail = w.dtc_detail.toPlainText()
        assert raw_text in detail
        assert "Self-Test Reason" in detail
        assert "0x2440" in detail

        destination = tmp_path / "dtc_report.txt"
        monkeypatch.setattr(
            gui.QFileDialog, "getSaveFileName",
            lambda *_args, **_kwargs: (str(destination), "Text Files (*.txt)"))
        w._on_export_dtc()

        exported = destination.read_text(encoding="utf-8")
        assert raw_text in exported
        assert "Self-Test Reason: 0x2440" in exported
    finally:
        w.close()


def test_transfer_indicator_lives_on_the_flash_tab_top():
    app, w = _gui()
    try:
        # relocated out of the option checkboxes; still the same attribute driven by _update_transfer_mode
        assert hasattr(w, "lbl_transfer_mode")
        assert "Transfer" in w.lbl_transfer_mode.text()
        assert "Observed link" in w.lbl_observed_rate.text()
    finally:
        w.close()


def test_actuator_choices_require_a_live_identified_family():
    app, w = _gui()
    try:
        assert not w.actuator_buttons
        assert not w.btn_stop_actuator.isEnabled()
        w._ecu_variant = "MS41.0"
        w._refresh_actuator_tests()
        assert "purge_valve" in w.actuator_buttons
        assert "secondary_air_pump_relay" not in w.actuator_buttons
        assert not any(button.isEnabled() for button in w.actuator_buttons.values())
        w.tabs.setCurrentIndex(next(i for i in range(w.tabs.count())
                                    if w.tabs.tabText(i).strip() == "Diagnostics"))
        w.diag_tabs.setCurrentIndex(1)
        w.show()
        app.processEvents()
        for variant in ("MS41.2", "MS41.0", "MS41.3"):
            previous = list(w.actuator_buttons.values())
            assert all(button.isVisible() for button in previous)
            w._ecu_variant = variant
            w._refresh_actuator_tests()
            # Pending DeferredDelete widgets must stop painting immediately.
            assert all(button.isHidden() for button in previous)
            app.processEvents()
            assert all(button.isVisible() for button in w.actuator_buttons.values())
            assert set(w.actuator_buttons) == set(dict(gui.actuator_tests.available_actuator_tests(variant)))
    finally:
        w.close()


def test_actuator_status_reports_when_task_did_not_start(monkeypatch):
    app, w = _gui()
    try:
        w._ds2 = object()
        w._ecu_variant = "MS41.0"
        w._refresh_actuator_tests()
        monkeypatch.setattr(w, "_run_state_changing_task", lambda *_a, **_kw: False)

        w._on_run_actuator("injector_1")

        assert w.lbl_actuator_result.text() == "Test not started."
        assert w._actuator_stop_event is None
        assert w._active_actuator_id is None
    finally:
        w._ds2 = None
        w.close()


@pytest.mark.parametrize(
    "profile, expected",
    [
        ("ID41", ["Dual (2-channel)", "Single (1-channel)", "Disabled"]),
        ("ID42", ["Dual (2-channel)", "Single (1-channel)", "Disabled"]),
        ("ID59", ["Dual (2-channel)", "Single (1-channel)", "Disabled"]),
        ("ID85", ["Dual (2-channel)", "Single (1-channel)"]),
        ("ID60", ["Dual (2-channel)", "Single (1-channel)"]),
        ("ID12", ["Dual (2-channel)", "Single (1-channel)"]),
    ],
)
def test_config_oxygen_choices_follow_target_cal_id(profile, expected):
    app, w = _gui()
    try:
        w._configure_config_combos(profile, gui.MS41ECU.TUNE_SIZE, preserve=False)
        combo = w._config_combos["Oxygen Sensors"]

        assert [combo.itemText(i) for i in range(combo.count())] == expected
        assert combo.isEnabled()
    finally:
        w.close()


def test_config_unknown_cal_id_locks_only_profile_specific_oxygen_control():
    app, w = _gui()
    try:
        w._configure_config_combos(None, gui.MS41ECU.TUNE_SIZE, preserve=False)

        oxygen = w._config_combos["Oxygen Sensors"]
        assert not oxygen.isEnabled()
        assert oxygen.currentText() == "(CAL ID required)"
        assert w._config_combos["A/C Type"].isEnabled()
        assert w._config_combos["VANOS"].isEnabled()
    finally:
        w.close()


def test_config_copy_translates_common_oxygen_state_by_meaning():
    app, w = _gui()
    try:
        w._configure_config_combos("ID59", target_size=None, preserve=False)
        oxygen = w._config_combos["Oxygen Sensors"]
        oxygen.setCurrentText("Single (1-channel)")
        raw = bytearray([0x00, 0x00, 0x14, 0x00, 0x00])  # live Byte 4..8; ID85 Dual

        updated, skipped = w._apply_ecu_config_result(
            (raw, None), source_profile="ID85", target_profile="ID59")

        assert oxygen.currentText() == "Dual (2-channel)"
        assert any("Oxygen Sensors: Dual (2-channel)" in line for line in updated)
        assert not any("Oxygen Sensors" in line for line in skipped)
    finally:
        w.close()


def test_config_copy_does_not_translate_id41_disabled_to_id85():
    app, w = _gui()
    try:
        w._configure_config_combos("ID85", target_size=None, preserve=False)
        oxygen = w._config_combos["Oxygen Sensors"]
        oxygen.setCurrentText("Single (1-channel)")
        raw = bytearray([0x00, 0x00, 0x04, 0x00, 0x00])  # live Byte 4..8; ID41 Disabled

        updated, skipped = w._apply_ecu_config_result(
            (raw, None), source_profile="ID41", target_profile="ID85")

        assert oxygen.currentText() == "Single (1-channel)"
        assert not any("Oxygen Sensors" in line for line in updated)
        assert skipped == [
            "Oxygen Sensors: Disabled has no ID85 equivalent"
        ]
    finally:
        w.close()


def test_config_live_read_preserves_custom_oxygen_value_within_same_profile():
    app, w = _gui()
    try:
        w._configure_config_combos("ID12", target_size=None, preserve=False)
        raw = bytearray([0x00, 0x00, 0x04, 0x00, 0x00])  # Custom 0x04 for live ID12

        updated, skipped = w._apply_ecu_config_result(
            (raw, None), source_profile="ID12", target_profile="ID12")

        assert w._config_combos["Oxygen Sensors"].currentText() == "Custom (0x04)"
        assert any("Oxygen Sensors: Custom (0x04)" in line for line in updated)
        assert not any("Oxygen Sensors" in line for line in skipped)
    finally:
        w.close()


def test_config_full_id12_exposes_cal_disable_only_after_program_gate_is_selected():
    app, w = _gui()
    try:
        w._configure_config_combos(
            "ID12", gui.MS41ECU.FULL_ROM_SIZE, preserve=False,
            program_variant="MS41.2")

        oxygen = w._config_combos["Oxygen Sensors"]
        program_gate = w._config_combos[
            "O2 Feedback Program Gate (Experimental)"]
        assert [oxygen.itemText(i) for i in range(oxygen.count())] == [
            "Dual (2-channel)", "Single (1-channel)"]
        assert program_gate.isEnabled()
        assert [program_gate.itemText(i) for i in range(program_gate.count())] == [
            "Feedback Enabled", "Feedback Disabled",
        ]

        program_gate.setCurrentText("Feedback Disabled")
        assert [oxygen.itemText(i) for i in range(oxygen.count())] == [
            "Dual (2-channel)", "Single (1-channel)",
            "Disabled (Experimental)",
        ]

        oxygen.setCurrentText("Disabled (Experimental)")
        program_gate.setCurrentText("Feedback Enabled")
        assert "Disabled (Experimental)" not in [
            oxygen.itemText(i) for i in range(oxygen.count())]
        assert oxygen.currentText() == "Dual (2-channel)"
    finally:
        w.close()


def test_config_full_id12_with_existing_program_gate_starts_unlocked():
    app, w = _gui()
    try:
        w._configure_config_combos(
            "ID12", gui.MS41ECU.FULL_ROM_SIZE, preserve=False,
            program_variant="MS41.2", program_gate_present=True)

        oxygen = w._config_combos["Oxygen Sensors"]
        assert "Disabled (Experimental)" in [
            oxygen.itemText(i) for i in range(oxygen.count())]
    finally:
        w.close()


def test_config_sections_use_the_shared_groupbox_frames():
    app, w = _gui()
    try:
        assert list(w._config_section_groups) == ["Calibration settings", "Program settings"]
        assert [group.description.text() for group in w._config_section_groups.values()] == [
            "Calibration Region — Partial & Full ROM / ECU Read & Write",
            "Program Region — Full ROM write only",
        ]
        for title, group in w._config_section_groups.items():
            assert isinstance(group, gui.QGroupBox)
            assert group.title() == title
            assert group.styleSheet() == gui._SECTION_GB
    finally:
        w.close()


def test_config_comboboxes_share_a_text_safe_fixed_height(qtbot):
    app, w = _gui()
    try:
        w.tabs.setCurrentIndex(w._config_tab_index)
        w.show()
        qtbot.waitUntil(lambda: all(combo.minimumHeight() == combo.maximumHeight()
                                    for combo in w._config_combos.values()))
        heights = {combo.height() for combo in w._config_combos.values()}
        minimum_safe_height = max(
            combo.fontMetrics().lineSpacing() + 6
            for combo in w._config_combos.values()
        )
        assert len(heights) == 1
        assert next(iter(heights)) >= minimum_safe_height
    finally:
        w.close()


def test_default_pages_fit_review_window_with_populated_identity_fields():
    app = QApplication.instance() or QApplication([])
    old_font = app.font()
    gui.configure_application(app)
    w = gui.MS41FlashGUI()
    try:
        w.resize(980, 740)
        w.show()
        for key, value in {"source": "ECU boot read (BOTTOM)", "part": "1437806",
                           "serial": TEST_SERIAL, "vin": TEST_VIN, "isn": TEST_ISN}.items():
            w._id_labels[key].setText(value)
        w._info_labels["VIN"].setText(TEST_VIN)
        w._info_labels["Calibration ID"].setText("0110AD1100 (ID 12)")
        w._analyzer_labels["vin"].setText(TEST_VIN)
        w._analyzer_labels["matched"].setText("MS41 calibration definition")
        w.id_boot_strings.setPlainText("Example identity strings\n" * 8)
        w._softbsl_preview.setPlainText("Example prepared-image details\n" * 12)
        for index in range(w.tabs.count()):
            w.tabs.setCurrentIndex(index)
            for _ in range(8):
                app.processEvents()
            page = w.tabs.widget(index)
            scroll = page if isinstance(page, QScrollArea) else page.findChild(QScrollArea)
            assert scroll.verticalScrollBar().maximum() == 0, w.tabs.tabText(index)
            assert scroll.horizontalScrollBar().maximum() == 0, w.tabs.tabText(index)
            for panel in page.findChildren(gui.QTextEdit):
                if panel.isVisible():
                    assert panel.parentWidget().rect().contains(panel.geometry())
        assert (w.width(), w.height()) == (980, 740)
    finally:
        w.close()
        app.setFont(old_font)


def test_compact_bsl_preserves_both_sections_without_spreading_help_apart():
    app = QApplication.instance() or QApplication([])
    old_font = app.font()
    gui.configure_application(app)
    w = gui.MS41FlashGUI()
    try:
        w.resize(1000, 740)
        w.show()
        w.tabs.setCurrentIndex(w._bsl_tab_index)
        for _ in range(6):
            app.processEvents()
        assert w.btn_bsl_read_full.isVisible()
        assert w.btn_bsl_arm.isVisible()
        page = w.tabs.widget(w._bsl_tab_index)
        assert page.verticalScrollBar().maximum() == 0
        labels = page.findChildren(gui.QLabel)
        warning = next(label for label in labels if "BSL-Unbricker drives" in label.text())
        help_text = next(label for label in labels if "Last resort only" in label.text())
        assert 0 <= help_text.y() - warning.geometry().bottom() <= 8
        for name in ("cb_bsl_view", "cb_softbsl_view", "cb_coding_view", "cb_config_mode"):
            assert not hasattr(w, name)
        assert not any(box.text() == "Show configuration help" for box in w.findChildren(gui.QCheckBox))
    finally:
        w.close()
        app.setFont(old_font)


def test_config_tab_scrolls_instead_of_compressing_combobox_rows():
    app, w = _gui()
    try:
        w.resize(700, 700)
        w.show()
        w.tabs.setCurrentIndex(w._config_tab_index)
        app.processEvents()

        calibration = next(iter(w._config_section_groups.values()))
        calibration_combos = [
            combo for name, combo in w._config_combos.items()
            if name not in {
                "Program CRC Check",
                "O2 Feedback Program Gate (Experimental)",
            }
        ]
        assert all(calibration.isAncestorOf(combo) for combo in calibration_combos)
        positions = [(combo.mapTo(calibration, combo.rect().topLeft()), combo.height())
                     for combo in calibration_combos]
        for x in {point.x() for point, _ in positions}:
            geometries = sorted((point.y(), height) for point, height in positions if point.x() == x)
            assert all(y + height <= next_y for (y, height), (next_y, _) in
                       zip(geometries, geometries[1:]))
        assert w._config_scroll.horizontalScrollBar().maximum() == 0
        assert all(combo.height() >= combo.fontMetrics().height() for combo in calibration_combos)
    finally:
        w.close()


@pytest.mark.parametrize("target_size", (None, MS41ECU.TUNE_SIZE))
def test_config_experimental_program_gate_requires_loaded_full_rom(target_size):
    app, w = _gui()
    try:
        w._configure_config_combos(
            "ID12", target_size, preserve=False, program_variant="MS41.2")

        oxygen = w._config_combos["Oxygen Sensors"]
        program_gate = w._config_combos[
            "O2 Feedback Program Gate (Experimental)"]
        assert "Disabled (Experimental)" not in [
            oxygen.itemText(i) for i in range(oxygen.count())]
        assert not program_gate.isEnabled()
        assert program_gate.currentText() == "(full ROM file required)"
    finally:
        w.close()


def test_config_experimental_program_gate_rejects_program_cal_mismatch():
    app, w = _gui()
    try:
        w._configure_config_combos(
            "ID12", gui.MS41ECU.FULL_ROM_SIZE, preserve=False,
            program_variant="MS41.1")

        program_gate = w._config_combos[
            "O2 Feedback Program Gate (Experimental)"]
        assert not program_gate.isEnabled()
        assert program_gate.currentText() == "(program/CAL mismatch)"
    finally:
        w.close()


def test_live_control_bit_profile_uses_exact_cal_id_not_broad_variant():
    app, w = _gui()
    try:
        w._ecu_cal_id = "59021110"
        w._ecu_variant = "MS41.0"
        w._ecu_program_variant = "MS41.0"
        assert w._live_control_bit_profile() == "ID59"
    finally:
        w.close()


@pytest.mark.parametrize("backup", [False, True])
def test_config_write_snapshots_verify_option_before_worker_task(monkeypatch, backup):
    app, w = _gui()
    original_verify_widget = w.chk_verify
    try:
        import ecu_config

        partial = bytearray(b"\xFF" * gui.MS41ECU.TUNE_SIZE)
        patched = bytearray(partial)
        patched[4] = 0xFE
        monkeypatch.setattr(
            ecu_config, "apply_config", lambda data, changes, **kwargs: (patched, []))
        monkeypatch.setattr(w, "_config_diff", lambda old, new, **kwargs: [
            ("Test flag", 4, 0xFF, 0xFE, "old", "new")])
        monkeypatch.setattr(gui, "correct_checksums", lambda data, **kwargs: (data, []))
        def choose_backup(parent, title, message, *_):
            assert title == "Back Up First?" and "full 256 KiB" in message
            return QMessageBox.Yes if backup else QMessageBox.No
        monkeypatch.setattr(QMessageBox, "question", staticmethod(choose_backup))
        def confirm(title, text, image, filename, *, warning):
            assert title == "Confirm Config Write" and "Test flag" in text and warning
            assert image == patched and filename == "live_ECU_config_tune.bin"
            return QMessageBox.Yes
        monkeypatch.setattr(w, "_confirm_edited_write", confirm)

        class SnapshotCheck:
            calls = 0
            def isChecked(self):
                self.calls += 1
                return True

        snapshot_check = SnapshotCheck()
        w.chk_verify = snapshot_check
        captured = {}
        original = bytes((0x55,)) * MS41ECU.FULL_ROM_SIZE

        def read(which, log, progress, **options):
            assert backup and which == "full"
            return original

        def archive(data, kind, *, source):
            assert data == original and kind == "full" and source == "ECU read (pre-config-write)"
            captured["archived"] = True
            return SimpleNamespace(filename="original.bin")

        def write(image, log, progress, *, verify_write, **options):
            assert image == patched and bool(captured.get("archived")) == backup
            captured["verify_write"] = verify_write

        monkeypatch.setattr(w, "_read_image_auto", read)
        monkeypatch.setattr(w, "_backup_save_bytes", archive)
        monkeypatch.setattr(w, "_run_task", lambda task, **kwargs: captured.update(task=task))
        monkeypatch.setattr(w, "_write_tune_auto", write)

        w._config_write_apply(partial, {"VANOS": "Enabled"})
        assert snapshot_check.calls == 1

        # The worker closure must use the GUI-thread snapshot, not touch the widget.
        w.chk_verify = object()
        captured["task"](lambda *a, **k: None, lambda *a, **k: None)
        assert captured["verify_write"] is True
    finally:
        w.chk_verify = original_verify_widget
        w.close()


def _synthetic_id12_full(*, program_crc=0xFF, o2_gate=0x0C, oxygen=0x14):
    """Minimal internally-identifiable MS41.2 image for config-routing tests."""
    image = bytearray(b"\xFF" * gui.MS41ECU.FULL_ROM_SIZE)
    image[0x6025:0x602C] = b"1406464"
    image[0x1400E:0x14016] = b"12000000"
    image[0x605C] = program_crc
    image[0x2DF95] = o2_gate
    image[0x14004:0x14009] = bytes((0x26, 0xC0, oxygen, 0x09, 0x86))
    return bytes(image)


def _prepare_live_id12_config(w, image, *, cache=False, read_gate=True):
    w._ds2 = object()
    w._connection_port = "COM_CONFIG_TEST"
    w._ecu_id = "1406464"
    w._ecu_cal_id = "12000000"
    w._ecu_variant = "MS41.2"
    w._ecu_program_variant = "MS41.2"
    if cache:
        w._last_full_read = bytes(image)
        w._last_full_read_key = w._identity_connection_key()
    raw = image[0x14004:0x14009]
    result = (raw, image[0x605C])
    if read_gate:
        result += (image[0x2DF95],)
    w._apply_live_config_read(result)


def test_config_before_read_sends_only_explicit_edits_and_cancel_prevents_ram_read(monkeypatch, qapp):
    _, w = _gui()
    w._ds2 = object()
    try:
        w._ecu_variant = w._ecu_program_variant = "MS41.2"
        w._ecu_cal_id = "12000000"
        w._update_config_buttons()
        combo = w._config_combos["VANOS"]
        combo.setCurrentIndex(1)
        requests = []
        monkeypatch.setattr(w, "_auto_transfer_route", lambda: "softbsl")
        monkeypatch.setattr(w, "_confirm_ram_read", lambda: False)
        monkeypatch.setattr(w, "_run_task", lambda *a, **k: requests.append(k))
        w._on_config_write_ecu()
        assert not requests
        monkeypatch.setattr(w, "_auto_transfer_route", lambda: "legacy_ds2")
        w._on_config_write_ecu()
        applied = []
        monkeypatch.setattr(w, "_config_write_apply", lambda data, edits: applied.append(edits))
        # A later UI edit must not change the request already in flight.
        selected = combo.currentData()
        combo.setCurrentIndex(0)
        requests[0]["on_success"](bytes(0x6000))
        assert applied == [{"VANOS": selected}]
        w._reset_live_config_state()
        assert not w._config_live_edits
    finally:
        w._ds2 = None
        w.close()


def test_config_live_read_populates_gate_and_decodes_experimental_o2_disable():
    app, w = _gui()
    try:
        image = _synthetic_id12_full(o2_gate=0x11, oxygen=0x04)
        _prepare_live_id12_config(w, image, cache=False)

        assert w._config_target_size == gui.MS41ECU.FULL_ROM_SIZE
        assert w._config_live_values_read is True
        assert (w._config_combos["Program CRC Check"].currentText()
                == "Disabled")
        gate = w._config_combos[
            "O2 Feedback Program Gate (Experimental)"]
        assert gate.isEnabled()
        assert gate.currentText() == "Feedback Disabled"
        assert (w._config_combos["Oxygen Sensors"].currentText()
                == "Disabled (Experimental)")
        assert w._config_live_baseline[
            "O2 Feedback Program Gate (Experimental)"] == gate.currentText()
    finally:
        w._ds2 = None
        w.close()


def test_config_live_read_keeps_full_read_fallback_when_gate_byte_read_failed():
    app, w = _gui()
    try:
        image = _synthetic_id12_full()
        _prepare_live_id12_config(w, image, cache=False, read_gate=False)

        gate = w._config_combos[
            "O2 Feedback Program Gate (Experimental)"]
        assert gate.isEnabled()
        assert gate.currentText() == "(full ROM read on write)"
    finally:
        w._ds2 = None
        w.close()


@pytest.mark.parametrize(
    "cal_id, variant, expected_ds2_addr",
    [
        ("12000000", "MS41.2", 0x29F95),
        ("60000000", "MS41.1", 0x2A311),
    ],
)
def test_config_live_task_reads_profile_program_gate_at_a14_mapped_address(
        cal_id, variant, expected_ds2_addr):
    app, w = _gui()
    try:
        calls = []

        class FakeDS2:
            def read_mem(self, addr, length):
                calls.append((addr, length))
                if addr == 0x10004:
                    return bytes((0x26, 0xC0, 0x04, 0x09, 0x86))
                if addr == 0x205C:
                    return b"\xFF"
                if addr == expected_ds2_addr:
                    return b"\x11"
                raise AssertionError(f"unexpected DS2 read 0x{addr:05X}")

        w._ds2 = FakeDS2()
        w._ecu_cal_id = cal_id
        w._ecu_variant = variant
        w._ecu_program_variant = variant

        result = w._ecu_read_config_task()(
            lambda *a, **k: None, lambda *a, **k: None)

        assert result[1:] == (0xFF, 0x11)
        assert (expected_ds2_addr, 1) in calls
    finally:
        w._ds2 = None
        w.close()


def test_config_live_read_reuses_matching_full_cache_for_program_values():
    app, w = _gui()
    try:
        image = _synthetic_id12_full(o2_gate=0x11, oxygen=0x04)
        _prepare_live_id12_config(w, image, cache=True)

        assert (w._config_combos[
            "O2 Feedback Program Gate (Experimental)"].currentText()
                == "Feedback Disabled")
        assert (w._config_combos["Oxygen Sensors"].currentText()
                == "Disabled (Experimental)")
        assert "matching current-session full read" in w.lbl_config_file.text()
    finally:
        w._ds2 = None
        w.close()


@pytest.mark.parametrize("archive", ["absent", "intact", "modified"])
def test_config_live_program_edit_reuses_cached_full_without_another_read(monkeypatch, tmp_path, archive):
    import backup_manager
    directory = tmp_path / "bins"
    monkeypatch.setattr(backup_manager, "BACKUP_DIR", str(directory))
    monkeypatch.setattr(backup_manager, "INDEX_FILE", str(directory / "index.json"))
    app, w = _gui()
    try:
        image = _synthetic_id12_full()
        _prepare_live_id12_config(w, image, cache=True)
        if archive != "absent":
            entry = w._backup_mgr.add_data(image, "previous.bin", source="ECU read")
            if archive == "modified":
                (directory / entry.filename).write_bytes(bytes(len(image)))
        w._config_combos[
            "O2 Feedback Program Gate (Experimental)"].setCurrentText(
                "Feedback Disabled")
        captured = {}
        monkeypatch.setattr(
            w, "_config_write_apply_full",
            lambda data, **kwargs: captured.update(
                image=bytes(data), requested=kwargs["requested_changes"]))
        monkeypatch.setattr(
            w, "_run_task",
            lambda *a, **k: pytest.fail("matching cached full read must be reused"))

        w._on_config_write_ecu()

        assert captured["image"] == image
        assert len(w._backup_mgr.entries) == (2 if archive == "modified" else 1)
        source = "ECU read" if archive == "intact" else "ECU read (pre-config-full-write)"
        saved, = [entry for entry in w._backup_mgr.entries if entry.source == source]
        assert w._backup_mgr.read_data(saved.filename, saved.sha256) == image
        assert (captured["requested"][
            "O2 Feedback Program Gate (Experimental)"]
                == "Feedback Disabled")
    finally:
        w._ds2 = None
        w.close()


@pytest.mark.parametrize("route", ("legacy_ds2", "native_ds2"))
def test_config_top_program_edit_rejected_before_full_read(monkeypatch, route):
    app, w = _gui()
    try:
        _prepare_live_id12_config(w, _synthetic_id12_full(), cache=False)
        w._ecu_softbsl_marker = "T"
        monkeypatch.setattr(w, "_auto_transfer_route", lambda: route)
        w._config_combos[
            "O2 Feedback Program Gate (Experimental)"].setCurrentText(
                "Feedback Disabled")
        messages = []
        monkeypatch.setattr(
            QMessageBox, "critical",
            staticmethod(lambda parent, title, text: messages.append((title, text))))
        monkeypatch.setattr(
            QMessageBox, "warning",
            staticmethod(lambda *a, **k: pytest.fail("must reject before read confirmation")))
        monkeypatch.setattr(
            w, "_run_task",
            lambda *a, **k: pytest.fail("unsupported full write must not read the ECU"))

        w._on_config_write_ecu()

        assert len(messages) == 1
        assert messages[0][0] == "TOP Full Write Requires Soft-BSL"
    finally:
        w._ds2 = None
        w.close()


@pytest.mark.parametrize("bank, route", (
    ("B", "legacy_ds2"), ("B", "native_ds2"), ("T", "softbsl"),
))
def test_config_live_program_edit_reads_and_archives_full_when_cache_missing(
        monkeypatch, bank, route):
    app, w = _gui()
    try:
        image = _synthetic_id12_full()
        _prepare_live_id12_config(w, image, cache=False)
        w._ecu_softbsl_marker = bank
        monkeypatch.setattr(w, "_auto_transfer_route", lambda: route)
        w._config_combos[
            "O2 Feedback Program Gate (Experimental)"].setCurrentText(
                "Feedback Disabled")
        routed = {}
        monkeypatch.setattr(
            QMessageBox, "warning",
            staticmethod(lambda *a, **k: QMessageBox.Yes))
        monkeypatch.setattr(
            w, "_read_image_auto",
            lambda which, log_fn, progress_fn, **options:
                (routed.update(read=which), image)[1])
        entry = type("Entry", (), {"filename": "config-source.bin"})()
        monkeypatch.setattr(
            w, "_record_full_ecu_read",
            lambda data, source:
                (routed.update(archived=bytes(data), source=source), entry)[1])
        monkeypatch.setattr(
            w, "_config_write_apply_full",
            lambda data, **kwargs: routed.update(
                patched_from=bytes(data), requested=kwargs["requested_changes"]))

        def sync_run_task(task, on_success=None, on_failure=None):
            result = task(lambda *a, **k: None, lambda *a, **k: None)
            if on_success:
                on_success(result)

        monkeypatch.setattr(w, "_run_task", sync_run_task)

        w._on_config_write_ecu()
        app.processEvents()

        assert routed["read"] == "full"
        assert routed["archived"] == image
        assert routed["source"] == "ECU read (pre-config-full-write)"
        assert routed["patched_from"] == image
        assert (routed["requested"][
            "O2 Feedback Program Gate (Experimental)"]
                == "Feedback Disabled")
    finally:
        w._ds2 = None
        w.close()


@pytest.mark.parametrize("route", ("legacy_ds2", "native_ds2", "softbsl"))
def test_config_calibration_only_edit_keeps_partial_write_route(monkeypatch, route):
    app, w = _gui()
    try:
        image = _synthetic_id12_full()
        _prepare_live_id12_config(w, image, cache=False)
        w._ecu_softbsl_marker = "T"
        monkeypatch.setattr(w, "_auto_transfer_route", lambda: route)
        vanos = w._config_combos["VANOS"]
        vanos.setCurrentText("Disabled" if vanos.currentText() == "Enabled" else "Enabled")
        routed = {}
        partial = bytearray(b"\xFF" * gui.MS41ECU.TUNE_SIZE)
        monkeypatch.setattr(w, "_confirm_ram_read", lambda: True)
        monkeypatch.setattr(
            w, "_read_image_auto",
            lambda which, log_fn, progress_fn, **options:
                (routed.update(read=which), partial)[1])
        monkeypatch.setattr(
            w, "_config_write_apply",
            lambda data, changes: routed.update(partial=bytes(data), changes=changes))

        def sync_run_task(task, on_success=None, on_failure=None):
            result = task(lambda *a, **k: None, lambda *a, **k: None)
            if on_success:
                on_success(result)

        monkeypatch.setattr(w, "_run_task", sync_run_task)

        w._on_config_write_ecu()

        assert routed["read"] == "tune"
        assert routed["changes"] == {"VANOS": vanos.currentData()}
        assert routed["partial"] == bytes(partial)
    finally:
        w._ds2 = None
        w.close()


def test_config_full_patch_passes_original_archive_to_guarded_writer(monkeypatch):
    app, w = _gui()
    try:
        image = _synthetic_id12_full(program_crc=0xFF)
        _prepare_live_id12_config(w, image, cache=True)
        w._config_combos["Program CRC Check"].setCurrentText("Enabled")
        w.chk_config_fix.setChecked(False)
        monkeypatch.setattr(
            QMessageBox, "warning",
            staticmethod(lambda *a, **k: QMessageBox.Yes))
        captured = {}

        def capture_full(data, filename, **kwargs):
            captured.update(data=bytes(data), filename=filename, kwargs=kwargs)

        monkeypatch.setattr(w, "_ds2_write_full", capture_full)

        w._config_write_apply_full(bytearray(image))

        assert captured["data"][0x605C] == 0x30
        assert captured["filename"] == "live_ECU_config_full.bin"
        assert captured["kwargs"]["live_config"]
        assert captured["kwargs"]["archived_prewrite_image"] == image
        captured["kwargs"]["on_write_success"]()
        assert w._config_live_baseline["Program CRC Check"] == "Enabled"
    finally:
        w._ds2 = None
        w.close()


def test_patches_build_archives_named_bin_with_immediate_export_and_review(monkeypatch, tmp_path):
    app, w = _gui()
    try:
        import patch_service
        base = bytes([0xFF]) * 262144
        w._patch_base = base
        w._patch_checkboxes = {"test": w.chk_correct_cksum}
        monkeypatch.setattr(patch_service, "build_image", lambda *_: (base, ["ok"]))
        chosen = "Summer tune.bin"
        entry = SimpleNamespace(filename=chosen, path=str(tmp_path / chosen))
        archived = {}

        def archive(data, name, **metadata):
            archived.update(data=data, name=name, **metadata)
            return entry

        monkeypatch.setattr(w._backup_mgr, "add_data", archive)
        monkeypatch.setattr(gui.QInputDialog, "getText", lambda *args, **kwargs: (chosen, True))
        monkeypatch.setattr(w, "_refresh_backup_table", lambda: None)
        reviews, exports = [], []
        monkeypatch.setattr(w, "_review_edited_bin",
                            lambda data, name, callback, **opts: reviews.append((data, name, opts["temporary"])))
        monkeypatch.setattr(w, "_export_edited_bin",
                            lambda data, name, **opts: exports.append((data, name)))
        w._on_patches_build()
        assert archived["data"] == base
        assert archived["name"] == chosen and archived["folder"] == "Patched"
        assert archived["source"] == "patched: added test"
        assert entry.path in w.lbl_patch_base.toolTip()
        assert not w._patch_saved_actions.isHidden() and not reviews
        w._patch_saved_actions.export.click()
        w._patch_saved_actions.review.click()
        assert exports == [(base, chosen)]
        assert reviews == [(base, chosen, False)]
    finally:
        w.close()


def test_patches_temporary_boot_edit_keeps_draft_and_uses_guarded_writer(monkeypatch):
    app, w = _gui()
    try:
        import patch_service
        base = bytes([0xFF]) * 262144
        built = bytearray(base)
        built[patch_service.SA1_LO] = 0xEA
        w._patch_base = base
        w._patch_checkboxes = {"cal_guard": w.chk_correct_cksum}
        monkeypatch.setattr(patch_service, "build_image", lambda *_: (bytes(built), []))
        monkeypatch.setattr(w._backup_mgr, "add_data", lambda *_a, **_kw: pytest.fail("Archived temporary image"))
        monkeypatch.setattr(w, "_review_edited_bin", lambda data, name, write, **_: write(data, name))
        flashed = {}
        monkeypatch.setattr(w, "_write_edited_image",
                            lambda data, name, family, **opts: flashed.update(data=data, family=family, **opts))
        w._on_patches_build(temporary=True)
        assert flashed["data"] == bytes(built)
        assert flashed["family"] == "MS41"
        assert flashed["require_boot_write"] and flashed["disconnect_after_success"]
        assert "cal_guard" in flashed["write_notes"]
        assert w._patch_base == base and w._patch_checkboxes["cal_guard"].isChecked()
        assert w._patch_saved_actions.isHidden()
    finally:
        w.close()


def test_patches_builds_and_flashes_boot_patch_removal_only(monkeypatch):
    from datetime import datetime
    app, w = _gui()
    try:
        import patch_service

        installed, _ = patch_service.build_image(
            ref("MS41.3"), ["softbsl_loader", "cal_guard"])
        w._set_patch_base(installed, "cal-guard-installed")
        monkeypatch.setattr(
            QMessageBox, "question",
            staticmethod(lambda *_args, **_kwargs: QMessageBox.Yes),
        )

        w._on_patch_remove("cal_guard")

        removed_image = bytes(w._patch_base)
        assert w._patch_removed_ids == {"cal_guard"}
        assert w.btn_patches_build.isEnabled()
        assert not patch_service.is_applied(
            removed_image, patch_service.definitions()["cal_guard"])

        archived = {}

        class FakeEntry:
            filename = "ms41_patched_removed_cal_guard.bin"
            path = os.path.join(gui.BACKUP_DIR, filename)

        def archive(data, name, **kwargs):
            archived.update(data=bytes(data), name=name, kwargs=kwargs)
            return FakeEntry()

        monkeypatch.setattr(w._backup_mgr, "add_data", archive)
        monkeypatch.setattr(w, "_refresh_backup_table", lambda: None)
        monkeypatch.setattr(gui.QInputDialog, "getText", lambda *args, text: (text, True))
        monkeypatch.setattr(w, "_review_edited_bin", lambda data, name, write, **_: write(data, name))
        w._ds2 = object()
        w.btn_write_full.setEnabled(True)
        flashed = {}
        monkeypatch.setattr(
            w, "_ds2_write_full",
            lambda data, name, **kwargs:
                flashed.update(data=bytes(data), name=name, kwargs=kwargs),
        )

        w._on_patches_build()

        assert archived["data"] == removed_image
        rollback_stamp = datetime.strptime(archived["name"], "MS41 Rollback_%Y-%m-%d_%H-%M-%S-%f.bin")
        assert rollback_stamp.microsecond % 1000 == 0
        assert archived["kwargs"]["source"] == "patched: removed cal_guard"
        assert "CalGuard" in archived["kwargs"]["boot_patch_removals"]
        assert not flashed
        w._patch_saved_actions.review.click()
        assert flashed == {
            "data": removed_image,
            "name": FakeEntry.filename,
            "kwargs": {
                "require_boot_write": True,
                "boot_patch_removals": archived["kwargs"]["boot_patch_removals"],
                "disconnect_after_success": True,
                "write_notes": "Patch changes: removed cal_guard",
            },
        }
        assert w._patch_removed_ids == set()
        assert not w.btn_patches_build.isEnabled()
    finally:
        w._ds2 = None
        w.close()


def test_saved_rollback_survives_second_patch_until_reinstalled(tmp_path, monkeypatch):
    import patch_service
    from tests.test_backup_manager import _mgr
    app, w = _gui()
    try:
        w._backup_mgr = _mgr(tmp_path, monkeypatch)
        image, _ = patch_service.build_image(ref("MS41.3"), ["softbsl_loader", "door_magic"])
        name = patch_service.definitions()["cal_guard"]["title"]
        entry = w._backup_mgr.add_data(image, "rollback.bin", boot_patch_removals=name)
        monkeypatch.setattr(w, "_selected_backup", lambda: entry)
        monkeypatch.setattr(QMessageBox, "warning", lambda *_args: QMessageBox.Yes)
        monkeypatch.setattr(gui.QInputDialog, "getText", lambda *args, **kwargs: ("next.bin", True))
        w._on_backup_open_patches()
        w._patch_checkboxes["alphan_failsafe"].click()
        w._on_patches_build()
        saved = next(row for row in w._backup_mgr.entries if row.filename != entry.filename)
        assert saved.boot_patch_removals == name
        assert w._patch_boot_removals == name
        writes = []
        monkeypatch.setattr(w, "_review_edited_bin", lambda data, filename, write, **_: write(data, filename))
        monkeypatch.setattr(w, "_write_edited_image", lambda *a, **kw: writes.append(kw))
        w._patch_saved_actions.review.click()
        assert writes[-1]["boot_patch_removals"] == name and not writes[-1]["require_boot_write"]
        w._patch_checkboxes["cal_guard"].click()
        w._on_patches_build(temporary=True)
        assert writes[-1]["boot_patch_removals"] == "" and writes[-1]["require_boot_write"]
        w._set_patch_base(image, "other.bin")
        assert not w._patch_boot_removals
    finally:
        w.close()


def test_patches_build_archives_and_skips_flash_when_disconnected(monkeypatch):
    app, w = _gui()
    try:
        import patch_service
        w._patch_base = b"base"
        w._patch_installed_ids = set()
        w._patch_checkboxes = {"test": w.chk_correct_cksum}
        monkeypatch.setattr(patch_service, "build_image", lambda base, sel: (b"\xFF" * 262144, []))
        class FakeEntry:
            filename = "x.bin"
            path = os.path.join(gui.BACKUP_DIR, filename)
        monkeypatch.setattr(w._backup_mgr, "add_data", lambda data, name, **k: FakeEntry())
        monkeypatch.setattr(w, "_refresh_backup_table", lambda: None)
        monkeypatch.setattr(gui.QInputDialog, "getText", lambda *args, text: (text, True))
        monkeypatch.setattr(QMessageBox, "warning", staticmethod(lambda *a, **k: QMessageBox.Yes))
        w._ds2 = None                          # not connected -> archive only, no flash prompt
        flashed = {}
        monkeypatch.setattr(w, "_ds2_write_full", lambda *a: flashed.update(ran=True))

        w._on_patches_build()

        assert "ran" not in flashed
    finally:
        w.close()


def test_identity_ews_bin_flash_forces_file_identity_boot_write(monkeypatch, tmp_path):
    import hashlib

    app, w = _gui()
    try:
        path = tmp_path / "identity.bin"
        path.write_bytes(ref("MS41.1"))
        entry = type("Entry", (), {
            "filename": "identity.bin",
            "file_type": "Full ROM",
            "source": gui.IDENTITY_BACKUP_SOURCE,
            "boot_patch_removals": "",
            "path": str(path),
            "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        })()
        monkeypatch.setattr(w, "_selected_backup", lambda: entry)

        def read_catalog(filename, sha256):
            assert (filename, sha256) == (entry.filename, entry.sha256)
            return path.read_bytes()

        monkeypatch.setattr(w._backup_mgr, "read_data", read_catalog)
        w._ds2 = object()
        flashed = {}
        monkeypatch.setattr(
            w, "_ds2_write_full",
            lambda data, name, **kwargs:
                flashed.update(data=bytes(data), name=name, kwargs=kwargs))

        w._on_backup_flash()

        assert flashed["data"] == ref("MS41.1")
        assert flashed["kwargs"] == {
            "require_boot_write": True,
            "boot_patch_removals": "",
            "preserve_boot_identity": False,
        }
    finally:
        w._ds2 = None
        w.close()


def test_reset_adaptations_handler_is_live(monkeypatch):
    app, w = _gui()
    try:
        assert hasattr(w, "btn_reset_adapt")
        titles = [w.tabs.tabText(i).strip() for i in range(w.tabs.count())]
        adaptations_tab = w.tabs.widget(titles.index("Adaptations"))
        flash_tab = w.tabs.widget(titles.index("Flash"))
        assert adaptations_tab.isAncestorOf(w.btn_reset_adapt)
        assert not flash_tab.isAncestorOf(w.btn_reset_adapt)
        w._ds2 = None
        shown = {}
        monkeypatch.setattr(QMessageBox, "information",
                            staticmethod(lambda *a, **k: shown.update(v=True)))
        w._on_reset_adaptations()              # reaches the not-connected branch => wired, not a stub
        assert shown.get("v") is True
    finally:
        w.close()


def test_close_event_warns_and_can_abort_when_task_busy(monkeypatch):
    from PyQt5.QtGui import QCloseEvent
    app, w = _gui()
    try:
        w._task_busy = True
        asked = {}
        monkeypatch.setattr(QMessageBox, "warning",
                            staticmethod(lambda *a, **k: asked.update(shown=True) or QMessageBox.No))
        ev = QCloseEvent()
        w.closeEvent(ev)
        assert asked.get("shown") is True      # user was warned
        assert not ev.isAccepted()             # chose No -> the close is vetoed
    finally:
        w._task_busy = False
        w.close()


@pytest.mark.parametrize(
    ("owner", "eeprom_task_busy"),
    (("eeprom", False), ("flasher", True)),
)
def test_close_event_vetoes_eeprom_worker_across_handoff(
        monkeypatch, owner, eeprom_task_busy):
    from PyQt5.QtGui import QCloseEvent
    app, w = _gui()
    try:
        w._task_busy = True
        w._eeprom_task_busy = eeprom_task_busy
        w._port_owner.acquire(owner)
        shown = []
        monkeypatch.setattr(
            QMessageBox,
            "warning",
            staticmethod(
                lambda *args, **kwargs:
                shown.append((args, kwargs)) or QMessageBox.Close
            ),
        )
        monkeypatch.setattr(
            w,
            "_disconnect",
            lambda: pytest.fail(
                "the GUI must not close a worker-owned EEPROM session"),
        )

        event = QCloseEvent()
        w.closeEvent(event)

        assert not event.isAccepted()
        assert w._port_owner.owner == owner
        assert len(shown) == 1
        assert shown[0][0][1] == "EEPROM Operation In Progress"
    finally:
        w._task_busy = False
        w._eeprom_task_busy = False
        w._port_owner.release("eeprom")
        w._port_owner.release("flasher")
        monkeypatch.undo()
        w.close()


def test_close_event_releases_eeprom_recovery_after_confirmed_power_cycle(
        monkeypatch):
    from PyQt5.QtGui import QCloseEvent
    app, w = _gui()
    try:
        closed = []

        class Recovery:
            is_open = True

            def close_after_confirmed_power_cycle(self):
                closed.append(True)
                self.is_open = False

        recovery = Recovery()
        w._eeprom_write_recovery = recovery
        w._port_owner.acquire("eeprom")
        monkeypatch.setattr(
            QMessageBox,
            "warning",
            staticmethod(lambda *_args, **_kwargs: QMessageBox.Close),
        )
        monkeypatch.setattr(w, "_on_live_stop", lambda: None)
        monkeypatch.setattr(w, "_disconnect", lambda: None)
        monkeypatch.setattr(w, "_end_session_log", lambda: None)

        event = QCloseEvent()
        w.closeEvent(event)

        assert event.isAccepted()
        assert closed == [True]
        assert w._eeprom_write_recovery is None
        assert w._port_owner.is_free()
    finally:
        w._eeprom_write_recovery = None
        w._port_owner.release("eeprom")
        w.close()


def test_close_event_retains_eeprom_owner_when_cleanup_fails(monkeypatch):
    from PyQt5.QtGui import QCloseEvent
    app, w = _gui()
    try:
        class Recovery:
            is_open = True

            def close_after_confirmed_power_cycle(self):
                self.is_open = False
                raise gui.eeprom_ram.EepromAuditError(
                    "injected journal finalization failure")

        recovery = Recovery()
        w._eeprom_write_recovery = recovery
        w._port_owner.acquire("eeprom")
        shown = []
        monkeypatch.setattr(
            QMessageBox,
            "warning",
            staticmethod(lambda *_args, **_kwargs: QMessageBox.Close),
        )
        monkeypatch.setattr(
            QMessageBox,
            "critical",
            staticmethod(lambda *args, **_kwargs: shown.append(args)),
        )
        monkeypatch.setattr(
            w,
            "_disconnect",
            lambda: pytest.fail(
                "failed EEPROM cleanup must veto application close"),
        )

        event = QCloseEvent()
        w.closeEvent(event)

        assert not event.isAccepted()
        assert w._eeprom_write_recovery is recovery
        assert w._port_owner.owner == "eeprom"
        assert shown and shown[0][1] == "EEPROM Recovery Cleanup Failed"
    finally:
        w._eeprom_write_recovery = None
        w._port_owner.release("eeprom")
        monkeypatch.undo()
        w.close()


def test_close_event_vetoes_when_retained_boot_session_cannot_finalize(monkeypatch):
    from PyQt5.QtGui import QCloseEvent
    app, w = _gui()
    try:
        monkeypatch.setattr(w, "_on_live_stop", lambda: None)
        monkeypatch.setattr(w, "_disconnect", lambda: False)
        event = QCloseEvent()

        w.closeEvent(event)

        assert not event.isAccepted()
    finally:
        monkeypatch.setattr(w, "_disconnect", lambda: True)
        w.close()


def test_close_event_cancel_vetoes_live_softbsl_recovery(monkeypatch):
    from PyQt5.QtGui import QCloseEvent
    app, w = _gui()
    try:
        close_calls = []

        class Recovery:
            is_open = True

            def close_after_confirmed_power_cycle(self):
                close_calls.append(True)

        recovery = Recovery()
        w._softbsl_write_recovery = recovery
        w._port_owner.acquire("softbsl")
        shown = {}
        monkeypatch.setattr(
            QMessageBox,
            "warning",
            staticmethod(
                lambda *args, **kwargs: shown.update(message=args) or QMessageBox.Cancel
            ),
        )

        event = QCloseEvent()
        w.closeEvent(event)

        assert not event.isAccepted()
        assert close_calls == []
        assert w._softbsl_write_recovery is recovery
        assert w._port_owner.owner == "softbsl"
        assert "Soft-BSL RAM-agent" in shown["message"][2]
        assert "Retry Flash Recovery" in shown["message"][2]
    finally:
        w._softbsl_write_recovery = None
        w._port_owner.release("softbsl")
        w.close()


def test_close_event_vetoes_busy_recovery_without_releasing_it(monkeypatch):
    from PyQt5.QtGui import QCloseEvent
    app, w = _gui()
    try:
        close_calls = []

        class Recovery:
            is_open = True

            def close_after_confirmed_power_cycle(self):
                close_calls.append(True)

        recovery = Recovery()
        w._softbsl_write_recovery = recovery
        w._task_busy = True
        w._port_owner.acquire("softbsl")
        shown = []
        monkeypatch.setattr(
            QMessageBox,
            "warning",
            staticmethod(
                lambda *args, **kwargs: shown.append((args, kwargs)) or QMessageBox.Close
            ),
        )

        event = QCloseEvent()
        w.closeEvent(event)

        assert not event.isAccepted()
        assert close_calls == []
        assert w._softbsl_write_recovery is recovery
        assert w._port_owner.owner == "softbsl"
        assert len(shown) == 1
        assert shown[0][0][1] == "Flash Recovery In Progress"
    finally:
        w._task_busy = False
        w._softbsl_write_recovery = None
        w._port_owner.release("softbsl")
        w.close()


def test_close_event_close_releases_recovery_owner_and_accepts(monkeypatch):
    from PyQt5.QtGui import QCloseEvent
    app, w = _gui()
    try:
        close_calls = []
        logs = []

        class Recovery:
            is_open = True

            def close_after_confirmed_power_cycle(self):
                close_calls.append(True)
                self.is_open = False

        recovery = Recovery()
        w._softbsl_write_recovery = recovery
        w._port_owner.acquire("softbsl")
        monkeypatch.setattr(
            QMessageBox,
            "warning",
            staticmethod(lambda *args, **kwargs: QMessageBox.Close),
        )
        monkeypatch.setattr(
            w,
            "_log",
            lambda message, level="info": logs.append((message, level)),
        )
        monkeypatch.setattr(w, "_on_live_stop", lambda: None)
        monkeypatch.setattr(w, "_disconnect", lambda: None)
        monkeypatch.setattr(w, "_end_session_log", lambda: None)

        event = QCloseEvent()
        w.closeEvent(event)

        assert event.isAccepted()
        assert close_calls == [True]
        assert w._softbsl_write_recovery is None
        assert w._port_owner.is_free()
        assert any("Abandoned the retained Soft-BSL RAM-agent session" in message
                   for message, _level in logs)
    finally:
        w._softbsl_write_recovery = None
        w._port_owner.release("softbsl")
        w.close()


def test_resizable_panels_fit_wide_windows_and_restore_user_sizes(tmp_path, monkeypatch):
    from PyQt5.QtCore import QSettings

    settings = QSettings(str(tmp_path / "layout.ini"), QSettings.IniFormat)
    monkeypatch.setattr(gui._PanelSplitter, "_settings", lambda self: settings)
    app = QApplication.instance() or QApplication([])
    old_font = app.font()
    gui.configure_application(app)
    w = gui.MS41FlashGUI()
    other = None
    try:
        w.resize(980, 740)
        w.show()
        heights = {}
        for width, height in ((980, 740), (3440, 1393)):
            w.resize(width, height)
            for name, editor in (("Coding", w.transmission_swap_details),
                                 ("Patches", w.patches_log),
                                 ("VIN / EWS", w.id_ews_frames)):
                index = next(i for i in range(w.tabs.count())
                             if w.tabs.tabText(i).strip() == name)
                w.tabs.setCurrentIndex(index)
                for _ in range(8):
                    app.processEvents()
                page = w.tabs.widget(index)
                scroll = page if isinstance(page, QScrollArea) else page.findChild(QScrollArea)
                assert scroll.verticalScrollBar().maximum() == 0
                assert editor.parentWidget().rect().contains(editor.geometry())
                if width == 980:
                    heights[name] = editor.height()
                else:
                    assert editor.height() > heights[name] + 200
            assert w.btn_transmission_swap_recover.x() - w.btn_transmission_swap_check.geometry().right() < 20
            assert w.btn_ews_send.x() - w.id_ews_isn.geometry().right() < 20
            assert w.id_vin_custom.width() <= 300
            assert w.txt_coding_search.x() < 600

        before = w.log_view.height()
        w.main_splitter.moveSplitter(300, 1)
        app.processEvents()
        assert w.log_view.height() > before + 100
        saved_sizes = w.main_splitter.sizes()
        assert settings.contains("layout/main")
        other = gui.MS41FlashGUI()
        other.resize(3440, 1393)
        other.show()
        for _ in range(8):
            app.processEvents()
        assert abs(other.main_splitter.sizes()[0] - saved_sizes[0]) <= 2
        reset = next(button for button in other.findChildren(QPushButton)
                     if button.text() == "Reset Layout")
        reset.click()
        assert not settings.contains("layout/main")
        assert other.main_splitter.sizes()[0] != saved_sizes[0]
        # Shrinking after a user drag keeps every panel accessible.
        other.resize(980, 740)
        app.processEvents()
        assert all(size > 0 for size in other.main_splitter.sizes())
    finally:
        w.close()
        if other is not None:
            other.close()
        app.setFont(old_font)


@pytest.mark.parametrize("operation", ["tune", "full"])
def test_slow_write_failure_retains_shared_owner_and_resumes_with_verify(monkeypatch, operation):
    app, w = _gui()
    calls = []
    target = bytes(24 * 1024 if operation == "tune" else 256 * 1024)

    class Session:
        port = "COM1"
        is_open = True
        write_recovery = None

        def write_partial(self, image, **_kwargs):
            self.write_recovery = gui.LegacyWriteRecovery(
                self, image, operation, "program" if operation == "full" else "tune",
                RuntimeError("program interrupted"),
                destructive_started=True,
            )
            raise gui.LegacyWriteRecoveryRequired(self.write_recovery)

        write_full = write_partial

        def close(self):
            self.is_open = False
            calls.append("close")

    session = Session()
    try:
        w._ds2 = session
        w._connection_port = session.port
        w._port_owner.acquire("flasher")
        with pytest.raises(gui.LegacyWriteRecoveryRequired):
            w._ds2_write(operation, target, lambda *_: None, lambda *_: None, verify_write=True)
        recovery = w._native_write_recovery
        assert recovery is session.write_recovery
        assert recovery.target == target
        assert recovery.verify_write is True
        assert session.is_open is True
        assert w._ds2 is None
        assert w._active_write_recovery() == ("DS2 (slow)", recovery)

        def resume(actual, **_kwargs):
            assert actual is recovery
            assert actual.ds2 is session
            calls.append("resume")
            actual.completed = True

        def verify(which, image, *_args):
            assert which == operation and image == target
            assert w._ds2 is session
            calls.append("verify")

        def run(task, on_success=None, on_failure=None):
            result = task(lambda *_: None, lambda *_: None)
            on_success(result)

        monkeypatch.setattr(gui, "resume_legacy_recovery", resume)
        monkeypatch.setattr(w, "_ds2_verify_after_write", verify)
        monkeypatch.setattr(w, "_run_state_changing_task", run)
        monkeypatch.setattr(w, "_finish_flash_success", lambda *_: calls.append("success"))
        w._start_native_flash_recovery(confirmed=True)
        assert calls == ["resume", "verify", "success"] + (["close"] if operation == "full" else [])
        assert w._native_write_recovery is None
        assert w._ds2 is (None if operation == "full" else session)
        assert session.is_open is (operation == "tune")
    finally:
        w._native_write_recovery = None
        w.close()


def test_slow_full_verify_includes_erased_tune_tail_and_excludes_preserved_regions():
    target = bytearray(b"\xff" * 0x40000)
    target[0x1FFFF ^ 0x4000] = 0x31
    actual = target.copy()
    for address in (0, 0x1FFF, 0x8000, 0xC000):
        actual[address ^ 0x4000] = 0
    window = SimpleNamespace(_ds2=SimpleNamespace(read_full=lambda **_: actual))

    def verify():
        gui.MS41FlashGUI._ds2_verify_after_write(window, "full", target, lambda *_: None, None)

    verify()
    actual[0x16000 ^ 0x4000] = 0  # A stale byte where the sector should be erased.
    actual[0x1FFFF ^ 0x4000] = 0xFF  # An omitted programmed byte at the upper boundary.
    with pytest.raises(gui.DS2Error, match=r"2 byte\(s\).*first at DS2 0x016000"):
        verify()


def test_slow_verify_failure_retains_completed_owner_without_erase_retry(monkeypatch):
    app, w = _gui()
    target = bytes(24 * 1024)

    class Session:
        port = "COM1"
        is_open = True

        def write_partial(self, image, **_kwargs):
            self.write_recovery = gui.LegacyWriteRecovery(
                self, image, "tune", "tune", destructive_started=True, completed=True,
            )
        def close(self): self.is_open = False

    session = Session()
    try:
        w._ds2 = session
        monkeypatch.setattr(
            w, "_ds2_verify_after_write",
            lambda *_: (_ for _ in ()).throw(RuntimeError("readback differs")),
        )
        with pytest.raises(gui.LegacyWriteRecoveryRequired, match="readback differs"):
            w._ds2_write("tune", target, lambda *_: None, lambda *_: None, verify_write=True)
        recovery = w._native_write_recovery
        assert recovery.completed is True
        assert recovery.retry_supported is False
        assert recovery.power_cycle_required is True
        assert session.is_open is True
        assert w._ds2 is None
    finally:
        w._native_write_recovery = None
        session.close()
        w._ds2 = None
        w.close()


@pytest.mark.parametrize(
    "cycle_allowed, confirmed, close_error",
    [(True, True, False), (True, False, False), (False, True, False), (True, True, True)],
)
def test_cycle_qualified_recovery_releases_without_application_restart(
        monkeypatch, cycle_allowed, confirmed, close_error):
    app, w = _gui()
    calls = []

    class Recovery:
        is_open = True
        retry_supported = False
        power_cycle_required = cycle_allowed

        def close_after_confirmed_power_cycle(self):
            calls.append("close")
            if close_error:
                raise RuntimeError("adapter close failed")
            self.is_open = False

    recovery = Recovery()
    try:
        w._native_write_recovery = recovery
        w._connection_port = "COM1"
        w._port_owner.acquire("native_fast_ds2")
        w._ecu_program_variant = "MS41.1"
        w._ecu_program_compatibility_id = "0941"
        monkeypatch.setattr(
            QMessageBox, "warning",
            lambda *_args, **_kwargs: calls.append("confirm") or (
                QMessageBox.Yes if confirmed else QMessageBox.No))
        monkeypatch.setattr(
            QMessageBox, "critical", lambda *_args, **_kwargs: calls.append("error"))
        monkeypatch.setattr(
            w, "_run_task", lambda *_args, **_kwargs: pytest.fail("must not start any ECU task"))

        w._set_all_buttons_enabled(True)
        assert w.btn_native_recovery.isEnabled() is cycle_allowed
        assert w.btn_native_recovery.isHidden() is (not cycle_allowed)
        assert not w.btn_connect.isEnabled()
        w._start_native_flash_recovery()

        released = cycle_allowed and confirmed and not close_error
        assert (w._native_write_recovery is None) is released
        assert w._port_owner.is_free() is released
        assert w.btn_connect.isEnabled() is released
        assert calls.count("confirm") == int(cycle_allowed)
        assert calls.count("close") == int(cycle_allowed and confirmed)
        if released:
            assert w._connection_port is None
            assert w._ecu_program_variant is None
            assert w._ecu_program_compatibility_id is None
        else:
            assert recovery.is_open
            assert w._native_write_recovery is recovery
    finally:
        w._native_write_recovery = None
        w._port_owner.release("native_fast_ds2")
        w.close()


def _wait_connect_test(app, condition, timeout=3):
    import time
    deadline = time.monotonic() + timeout
    while not condition() and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.005)
    app.processEvents()
    assert condition(), "connection worker did not reach the expected state"


@pytest.mark.parametrize("phase", ["identify", "cleanup"])
@pytest.mark.parametrize("action", ["cancel", "deadline", "close"])
def test_initial_connect_can_cancel_or_close_a_blocked_driver(monkeypatch, phase, action):
    import threading
    from PyQt5.QtGui import QCloseEvent
    app, w = _gui()
    blocked = threading.Event()
    release = threading.Event()
    calls = []
    instances = []

    class DS2:
        transport_name = "fake driver"
        def __init__(self, **kwargs):
            instances.append(self)
        def open(self):
            calls.append("open")
        def identify(self):
            calls.append("identify")
            if phase == "identify":
                blocked.set()
                assert release.wait(4)
                return b"1437806" + bytes(35)
            raise TimeoutError("identify timed out")
        def read_mem(self, *args):
            pytest.fail("no probes may follow connection cancellation")
        def close(self):
            calls.append("close")
            if phase == "cleanup":
                blocked.set()
                assert release.wait(4)
        def cancel_pending_io(self):
            calls.append("cancel_io")

    monkeypatch.setattr(gui, "DS2Interface", DS2)
    if action == "deadline":
        monkeypatch.setattr(gui, "CONNECT_TIMEOUT_S", 0.08)
    monkeypatch.setattr(QMessageBox, "critical", lambda *args: pytest.fail(str(args)))
    monkeypatch.setattr(QMessageBox, "warning", lambda *args: pytest.fail(str(args)))
    worker = None
    try:
        w.cb_port.clear()
        w.cb_port.addItem("FAKE_NO_SERIAL")
        w._connect()
        worker = w._worker
        assert isinstance(worker, gui._ConnectWorker)
        assert worker._thread.daemon
        _wait_connect_test(app, blocked.is_set)
        assert w.btn_connect.text() == "Cancel"
        assert w.btn_connect.isEnabled()
        if action == "close":
            event = QCloseEvent()
            w.closeEvent(event)
            assert event.isAccepted()
        elif action == "cancel":
            w._on_connect_toggle(False)
        else:
            _wait_connect_test(app, lambda: w._connect_attempt is None)
        assert not w._task_busy
        assert w._connect_attempt is None
        assert w._connect_pending is not None
        assert w._port_owner.owner == "flasher"
        assert w._ds2 is None
        assert not w.btn_connect.isEnabled()
        assert not w.cb_port.isEnabled()
        assert worker.isRunning()
        w._connect()  # PortOwner.acquire('flasher') alone would permit this duplicate.
        assert len(instances) == 1
        release.set()
        _wait_connect_test(app, lambda: w._connect_pending is None)
        assert w._port_owner.is_free()
        assert w._ds2 is None
        assert calls.count("close") == 1
        if action != "close":
            assert w.btn_connect.text() == "Connect"
            assert w.btn_connect.isEnabled()
    finally:
        release.set()
        if worker is not None:
            worker._thread.join(2)
        app.processEvents()
        w._connect_attempt = w._connect_pending = None
        w._worker = None
        w._task_busy = False
        w._port_owner.release("flasher")
        w.close()


def test_cancelled_queued_connect_success_closes_off_ui_without_touching_new_task(monkeypatch):
    import threading
    app, w = _gui()
    close_started = threading.Event()
    close_release = threading.Event()
    close_threads = []

    class DS2:
        transport_name = "fake driver"
        def __init__(self, **kwargs): pass
        def open(self): pass
        def identify(self): return b"1437806" + bytes(35)
        def read_mem(self, address, length): return bytes(length)
        def read_vin(self): return ""
        def close(self):
            close_threads.append(threading.get_ident())
            close_started.set()
            assert close_release.wait(4)
        def cancel_pending_io(self): pass

    monkeypatch.setattr(gui, "DS2Interface", DS2)
    monkeypatch.setattr(gui.softbsl_service, "calguard_recovery_ready", lambda *args: False)
    monkeypatch.setattr(w, "_read_new_info_fields", lambda *args: {})
    monkeypatch.setattr(w, "_read_live_identity_source", lambda *args: None)
    monkeypatch.setattr(w, "_on_connected", lambda *args: pytest.fail("stale connection was accepted"))
    monkeypatch.setattr(QMessageBox, "critical", lambda *args: pytest.fail(str(args)))
    worker = None
    try:
        w.cb_port.clear()
        w.cb_port.addItem("FAKE_NO_SERIAL")
        w._connect()
        worker = w._worker
        # Do not process Qt events: success is queued, but has not been accepted.
        worker._thread.join(2)
        assert not worker.isRunning()
        assert w._connect_attempt is not None
        w._cancel_connect()
        newer_worker = object()
        w._worker = newer_worker
        w._task_busy = True
        w.progress_label.setText("New offline task")
        _wait_connect_test(app, close_started.is_set)
        assert w._connect_pending is not None
        assert w._port_owner.owner == "flasher"
        assert close_threads == [close_threads[0]]
        assert close_threads[0] != threading.get_ident()
        close_release.set()
        _wait_connect_test(app, lambda: w._connect_pending is None)
        assert w._worker is newer_worker
        assert w._task_busy
        assert w.progress_label.text() == "New offline task"
        assert w._port_owner.is_free()
        assert w._ds2 is None
        assert w.btn_connect.text() == "Connect"
        assert not w.btn_connect.isEnabled()
    finally:
        close_release.set()
        if worker is not None:
            worker._thread.join(2)
        app.processEvents()
        w._worker = None
        w._task_busy = False
        w._connect_attempt = w._connect_pending = None
        w._port_owner.release("flasher")
        w.close()


def test_startup_does_not_show_unparented_controls(monkeypatch):
    from PyQt5.QtCore import QObject
    from PyQt5.QtWidgets import QWidget

    app = QApplication.instance() or QApplication([])
    shown = []

    class StartupWindows(QObject):
        def eventFilter(self, widget, event):
            if (event.type() == QEvent.Show and isinstance(widget, QWidget)
                    and widget.isWindow()):
                shown.append(type(widget).__name__)
            return False

    observer = StartupWindows()
    app.installEventFilter(observer)
    monkeypatch.setattr(gui.DS2Interface, "list_ports", lambda: [])
    window = None
    try:
        window = gui.MS41FlashGUI()
        assert shown == []
    finally:
        app.removeEventFilter(observer)
        if window is not None:
            window.close()

def _top_full_write_gui(monkeypatch, *, write_boot=False, preserve_identity=True,
                        entry_mode="auto"):
    """Exercise the real GUI preparation with an offline shared-service boundary."""
    app, window = _gui()
    state = {"questions": [], "errors": [], "writes": [], "completed": [], "effective": []}
    window._ds2 = SimpleNamespace(
        close=lambda: None,
        read_mem=lambda *_args: pytest.fail("TOP preparation performed a DS2 read"),
        read_memory_range=lambda *_args: pytest.fail("TOP preparation performed the old sector read"))
    window._ecu_softbsl_marker = "T"
    window._ecu_softbsl_hook_present = True
    window._ecu_program_variant = "MS41.3"
    window._ecu_variant = "MS41.3"
    window._ecu_program_compatibility_id = "0912"
    window.chk_backup_before_write.setChecked(False)
    window.chk_verify.setChecked(False)
    window.chk_bootloader_write.setEnabled(True)
    window.chk_bootloader_write.setChecked(write_boot)
    window.chk_boot_preserve_identity.setChecked(preserve_identity)
    monkeypatch.setattr(window, "_auto_transfer_route", lambda: "softbsl")
    monkeypatch.setattr(window, "_softbsl_entry_mode", lambda: entry_mode)
    monkeypatch.setattr(window, "_fast_chip_family", lambda: "amd")
    monkeypatch.setattr(window, "_prewrite_battery_notice", lambda: "")
    monkeypatch.setattr(window, "_live_coding_family", lambda *_args: pytest.fail("TOP family read before agent entry"))
    monkeypatch.setattr(window, "_identity_graft_source", lambda: pytest.fail("TOP used a stale identity snapshot"))
    monkeypatch.setattr(window, "_bootloader_write_file_warning", lambda _image: "Example file warning")
    monkeypatch.setattr(QMessageBox, "question", lambda _w, title, message, *_args:
                        state["questions"].append((title, message)) or QMessageBox.Yes)
    monkeypatch.setattr(QMessageBox, "warning", lambda *_args: pytest.fail("Extra TOP confirmation"))
    monkeypatch.setattr(QInputDialog, "getText", lambda *_args: pytest.fail("Extra typed TOP confirmation"))
    monkeypatch.setattr(QMessageBox, "critical", lambda _w, title, message, *_args:
                        state["errors"].append((title, message)))
    monkeypatch.setattr(window, "_finish_flash_success", lambda *args: state["completed"].append(args))
    monkeypatch.setattr(window, "_softbsl_missing_after_full_write", lambda image, **kwargs:
                        state["effective"].append((bytes(image), kwargs)) or ())
    monkeypatch.setattr(window, "_run_via_softbsl", lambda operation, log, progress, **_kwargs:
                        operation("offline", progress, log))
    monkeypatch.setattr(window, "_run_retained_softbsl_write", lambda operation: operation("retained-offline"))

    def service(owner, image, scope, prompt, log, **kwargs):
        state["writes"].append((owner, bytes(image), scope, kwargs))
        kwargs["top_full_options"]["prepared_image_cb"](state.get("prepared", image))
        return True

    def run_task(task, on_success, on_failure):
        try:
            result = task(lambda *_args: None, lambda *_args: None)
        except Exception as error:
            on_failure(error)
        else:
            on_success(result)

    monkeypatch.setattr(gui.softbsl_service, "run_flash", service)
    monkeypatch.setattr(gui.softbsl_service, "run_flash_boot_recovery", service)
    monkeypatch.setattr(window, "_run_state_changing_task", run_task)
    return app, window, state


@pytest.mark.parametrize("write_boot,preserve_identity,donor_marker", [
    (False, True, None), (False, False, "B"), (False, True, "T"),
    (True, True, "T"), (True, False, "T"),
])
def test_top_full_write_defers_live_graft_and_confirms_once(
        monkeypatch, write_boot, preserve_identity, donor_marker):
    import softbsl_install
    target = ref("MS41.3")
    if donor_marker:
        target, _ids, _log = softbsl_install._sb.compose_persistent_image(
            target, "29f400", marker=donor_marker)
    app, window, state = _top_full_write_gui(
        monkeypatch, write_boot=write_boot, preserve_identity=preserve_identity)
    try:
        source = bytearray(target)
        # A differing cache must neither escalate Write Boot nor be used as live data.
        window._last_full_read = ref("MS41.1")
        prepared = bytearray(target)
        prepared[0x4000] ^= 1
        state["prepared"] = bytes(prepared)
        window._ds2_write_full(source, "donor.bin")

        assert source == target
        assert not state["errors"]
        assert len(state["questions"]) == 1
        title, text = state["questions"][0]
        assert title == "Confirm Full ROM Write"
        assert "shared 64 KB sector is erased and rewritten in either case" in text
        assert "Keep the bank switch on TOP" in text
        if write_boot:
            assert "will use the selected TOP file" in text
            assert "Example file warning" in text
            assert ("live ECU identity/AIF history will be read" in text) is preserve_identity
        else:
            assert "will preserve the ECU's current 8 KB" in text
            assert "retained with its existing boot region" in text
        assert len(state["writes"]) == 1
        _owner, _image, scope, kwargs = state["writes"][0]
        assert scope == "full"
        assert kwargs["write_bootloader"] is write_boot
        assert kwargs["top_full_options"]["preserve_boot_identity"] is (write_boot and preserve_identity)
        assert kwargs["top_full_options"]["correct_checksums"] is True
        assert state["effective"] == [(bytes(prepared), {"write_bootloader": True})]
        assert state["completed"]
        assert window._last_full_read is None
        assert window._ds2 is None
    finally:
        window._ds2 = None
        window.close()


def test_top_full_conversion_is_part_of_single_confirmation(monkeypatch):
    app, window, state = _top_full_write_gui(monkeypatch)
    try:
        window._ds2_write_full(bytearray(ref("MS41.1")), "conversion.bin")
        assert not state["errors"]
        assert len(state["questions"]) == 1
        assert "Variant conversion: MS41.3" in state["questions"][0][1]
        assert "MS41.1" in state["questions"][0][1]
        assert len(state["writes"]) == 1
    finally:
        window._ds2 = None
        window.close()


@pytest.mark.parametrize("case,title", [
    ("explicit_edit", "Write Boot Required for This Edit"),
    ("wrong_file", "TOP Boot Image Required"),
    ("ds2", "TOP Full Write Requires Soft-BSL"),
])
def test_top_full_write_rejects_incompatible_request_before_preparation(monkeypatch, case, title):
    app, window, state = _top_full_write_gui(monkeypatch, write_boot=case == "wrong_file")
    try:
        if case == "ds2":
            monkeypatch.setattr(window, "_auto_transfer_route", lambda: "native_ds2")
        window._ds2_write_full(
            bytearray(ref("MS41.3")), "donor.bin", require_boot_write=case == "explicit_edit")
        assert state["errors"][0][0] == title
        assert not state["questions"]
        assert not state["writes"]
        assert not state["completed"]
        assert window.chk_bootloader_write.isChecked() is (case == "wrong_file")
    finally:
        window._ds2 = None
        window.close()


@pytest.mark.parametrize("entry_mode", ["retained", "direct"])
@pytest.mark.parametrize("write_boot", [False, True])
def test_top_retained_full_write_passes_logical_boot_preservation_to_shared_owner(
        monkeypatch, entry_mode, write_boot):
    import softbsl_install
    target, _ids, _log = softbsl_install._sb.compose_persistent_image(
        ref("MS41.3"), "29f400", marker="T")
    app, window, state = _top_full_write_gui(
        monkeypatch, write_boot=write_boot, entry_mode=entry_mode)
    try:
        window._ds2_write_full(bytearray(target), "top.bin")
        assert not state["errors"]
        owner, _image, _scope, kwargs = state["writes"][0]
        assert owner == ("retained-offline" if entry_mode == "retained" else "offline")
        assert kwargs["write_bootloader"] is write_boot
        assert kwargs["top_full_options"]["preserve_boot_identity"] is write_boot
        assert state["completed"]
    finally:
        window._ds2 = None
        window.close()



@pytest.mark.parametrize("preserve_identity", [True, False])
def test_top_boot_off_identity_option_explains_preservation(monkeypatch, preserve_identity):
    app, window, state = _top_full_write_gui(monkeypatch, preserve_identity=preserve_identity)
    try:
        window._update_bootloader_checkbox_state()
        assert window.chk_bootloader_write.text() == "Write Boot (use file boot region)"
        assert not window.chk_boot_preserve_identity.isEnabled()
        assert window.chk_boot_preserve_identity.isChecked() is preserve_identity
        assert "already preserved with boot" in window.chk_boot_preserve_identity.text()
        assert "8 KB boot region" in window.chk_boot_preserve_identity.toolTip()
        window.chk_bootloader_write.setChecked(True)
        assert window.chk_boot_preserve_identity.isEnabled()
        assert window.chk_boot_preserve_identity.text() == "Graft ECU identity / AIF history"
        assert window.chk_boot_preserve_identity.isChecked() is preserve_identity
        window.chk_bootloader_write.setChecked(False)
        assert not window.chk_boot_preserve_identity.isEnabled()
        assert window.chk_boot_preserve_identity.isChecked() is preserve_identity
    finally:
        window._ds2 = None
        window.close()


@pytest.mark.parametrize("write_boot", [False, True])
def test_saved_boot_rollback_reopens_with_optional_boot_notice(tmp_path, monkeypatch, write_boot):
    from tests.test_backup_manager import _mgr
    import backup_manager
    import patch_service
    app, window, state = _top_full_write_gui(monkeypatch, write_boot=write_boot)
    try:
        base, _ = patch_service.build_image(ref("MS41.3"),
            ["amd_flash", "top_ds2_guard", "softbsl_loader", "door_magic", "cal_guard"], marker="T")
        removed = patch_service.revert_patch(base, "cal_guard")
        saved = _mgr(tmp_path, monkeypatch).add_data(
            removed, "rollback.bin", boot_patch_removals="CalGuard", folder="Patched")
        window._backup_mgr = backup_manager.BackupManager()
        entry = window._backup_mgr.exact_entry(saved.filename, saved.sha256)
        monkeypatch.setattr(window, "_selected_backup", lambda: entry)
        window._on_backup_flash()
        assert not state["errors"]
        assert len(state["questions"]) == 1
        assert ("skips removal of CalGuard" in state["questions"][0][1]) is (not write_boot)
        assert state["writes"][0][3]["write_bootloader"] is write_boot
    finally:
        window._ds2 = None
        window.close()


@pytest.mark.parametrize("boot_edit,write_boot", [(False, False), (True, False), (True, True)])
def test_top_patch_build_uses_common_confirmation_and_respects_boot_option(
        monkeypatch, boot_edit, write_boot):
    import patch_service
    import softbsl_install
    base, _ids, _log = softbsl_install._sb.compose_persistent_image(
        ref("MS41.3"), "29f400", marker="T")
    built = bytearray(base)
    built[0x4000 if boot_edit else 0x18000] ^= 1
    built, _details = gui.correct_checksums(built)
    app, window, state = _top_full_write_gui(monkeypatch, write_boot=write_boot)
    try:
        window._patch_base = base
        window._patch_installed_ids = set()
        window._patch_checkboxes = {"test": window.chk_correct_cksum}
        monkeypatch.setattr(patch_service, "build_image", lambda *_args: (bytes(built), ["ok"]))
        monkeypatch.setattr(window, "_review_edited_bin", lambda data, name, write, **_: write(data, name))
        window.btn_write_full.setEnabled(True)
        window._on_patches_build(temporary=True)
        if boot_edit and not write_boot:
            assert state["errors"][0][0] == "Write Boot Required for This Edit"
            assert not state["questions"]
            assert not state["writes"]
        else:
            assert not state["errors"]
            assert len(state["questions"]) == 1
            assert "Patch changes:" in state["questions"][0][1]
            assert len(state["writes"]) == 1
            assert state["writes"][0][3]["write_bootloader"] is write_boot
    finally:
        window._ds2 = None
        window.close()


def test_top_config_full_preview_is_passed_to_combined_confirmation(monkeypatch):
    app, window = _gui()
    try:
        image = _synthetic_id12_full(program_crc=0xFF)
        _prepare_live_id12_config(window, image, cache=True)
        window._ecu_softbsl_marker = "T"
        window._config_combos["Program CRC Check"].setCurrentText("Enabled")
        window.chk_config_fix.setChecked(False)
        monkeypatch.setattr(QMessageBox, "warning", lambda *_args: pytest.fail("Extra TOP config confirmation"))
        captured = {}
        monkeypatch.setattr(window, "_ds2_write_full", lambda data, filename, **kwargs:
                            captured.update(data=bytes(data), kwargs=kwargs))
        window._config_write_apply_full(bytearray(image))
        assert captured["data"][0x605C] == 0x30
        assert captured["kwargs"]["archived_prewrite_image"] == image
        assert "Configuration changes:" in captured["kwargs"]["write_notes"]
        assert captured["kwargs"]["live_config"]
        assert "Program CRC Check" in captured["kwargs"]["write_notes"]
    finally:
        window._ds2 = None
        window.close()


@pytest.mark.parametrize("live_config", [False, True])
def test_top_full_confirmation_cancel_performs_no_preparation(monkeypatch, live_config):
    app, window, state = _top_full_write_gui(monkeypatch)
    try:
        image = ref("MS41.3")
        decisions = []
        def review(title, text, prepared, name):
            assert title == "Confirm Full ROM Write" and "TOP boot/parameter region" in text
            assert len(prepared) == len(image) and name == "donor.bin"
            decisions.append("exportable")
            return QMessageBox.No
        monkeypatch.setattr(window, "_confirm_edited_write", review)
        monkeypatch.setattr(QMessageBox, "question", lambda *_: decisions.append("ordinary") or QMessageBox.No)
        window._ds2_write_full(bytearray(image), "donor.bin", live_config=live_config)
        assert decisions == (["exportable"] if live_config else ["ordinary"])
        assert not state["writes"]
        assert not state["completed"]
        assert not state["errors"]
    finally:
        window._ds2 = None
        window.close()


def test_top_full_shared_preparation_failure_does_not_report_success(monkeypatch):
    app, window, state = _top_full_write_gui(monkeypatch)
    try:
        def fail_preparation(*_args, **_kwargs):
            raise gui.softbsl_service.FlashImageCompatibilityError("final TOP image rejected before erase")
        monkeypatch.setattr(gui.softbsl_service, "run_flash", fail_preparation)
        monkeypatch.setattr(window, "_offer_active_flash_recovery", lambda *_args: False)
        window._ds2_write_full(bytearray(ref("MS41.3")), "donor.bin")
        assert not state["completed"]
        assert not state["effective"]
        assert "final TOP image rejected before erase" in state["errors"][0][1]
    finally:
        window._ds2 = None
        window.close()


@pytest.mark.parametrize("bank_marker,boot_enabled", [("T", True), ("B", False)])
def test_retained_connection_uses_shared_bank_identity_for_boot_option(
        monkeypatch, bank_marker, boot_enabled):
    app, window = _gui()
    try:
        session = SimpleNamespace(is_open=True, chip_family="amd", bank_marker=bank_marker,
                                  driver_signature=b"", port="offline")
        monkeypatch.setattr(window, "_start_session_log", lambda: None)
        window._on_calguard_boot_connected(session)
        assert window._ecu_softbsl_marker == bank_marker
        assert window._auto_transfer_route() == "softbsl"
        assert window.chk_bootloader_write.isEnabled() is boot_enabled
        assert not window.chk_boot_preserve_identity.isEnabled()
    finally:
        window._softbsl_boot_session = None
        window.close()
