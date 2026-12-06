from pathlib import Path

from tests.test_gui_transfer_settings import window
from tests.test_windows_updates import BUILD, PACKAGE
import gui_updates as ui
from PyQt5.QtWidgets import QMessageBox
from PyQt5.QtCore import QTimer
from PyQt5.QtWidgets import QDialog, QPushButton


def test_install_veto_and_settings_draft(window, monkeypatch):
    app, view, settings = window
    service = ui.Updates(view, BUILD)
    service.package, service.path = PACKAGE, Path("sample.exe")
    draft = [True]
    dialog = ui.UpdateDialog(view, service, lambda: draft[0])
    assert not dialog.action.isEnabled()
    draft[0] = False
    assert not ui.blocked(view)
    for name in ("_task_busy", "_poller", "_ds2", "_native_write_recovery",
                 "_post_write_cycle_pending", "_eeprom_modified", "_ms42_ms43_storage_dirty"):
        original = getattr(view, name)
        setattr(view, name, True)
        assert ui.blocked(view), name
        setattr(view, name, original)
    view._port_owner.acquire("test")
    assert ui.blocked(view)
    view._port_owner.release("test")
    dialog.refresh()
    assert dialog.action.isEnabled()

    def race(*args):
        view._task_busy = True
        return QMessageBox.Yes

    monkeypatch.setattr(QMessageBox, "question", race)
    dialog.act()
    assert service.handoff is None
    view._task_busy = False
    dialog.close()


def test_opt_in_and_daily_limit(window, monkeypatch):
    _, view, settings = window
    service = ui.Updates(view, BUILD)
    calls = []
    monkeypatch.setattr(service, "start", calls.append)
    service.schedule()
    assert not calls
    settings.setValue("updates/automatic", True)
    service.schedule()
    assert calls == ["check"]
    settings.setValue(service.prefix+"attempt", int(ui.time.time()))
    service.schedule()
    assert calls == ["check"]


def test_settings_opens_updates_and_returns_to_draft(window):
    app, view, settings = window
    view._updates = ui.Updates(view, BUILD)
    observed = []

    def inspect():
        dialog = app.activeModalWidget()
        observed.append(isinstance(dialog, ui.UpdateDialog))
        dialog.download.setChecked(False)
        dialog.auto.setChecked(False)
        dialog.reject()

    def open_updates():
        parent = app.activeModalWidget()
        button = next(b for b in parent.findChildren(QPushButton) if b.text() == ui.tr("Software updates"))
        QTimer.singleShot(0, inspect)
        button.click()
        observed.append(app.activeModalWidget() is parent)
        parent.reject()

    QTimer.singleShot(0, open_updates)
    view._show_transfer_settings()
    assert observed == [True, True]


def test_only_explicit_install_with_verified_file(window, monkeypatch, tmp_path):
    from tests.test_windows_updates import DATA
    _, view, _ = window
    service = ui.Updates(view, BUILD)
    parent = QDialog(view)
    dialog = ui.UpdateDialog(parent, service, lambda: False)
    monkeypatch.setattr(QMessageBox, "question", lambda *args: QMessageBox.Yes)
    path = tmp_path / PACKAGE.filename
    service.package, service.path = PACKAGE, path
    path.write_bytes(b"bad")
    dialog.act()
    assert service.handoff is None and service.path is None
    service.path = path
    path.write_bytes(DATA)
    dialog.act()
    assert service.handoff == (path, PACKAGE)
