from pathlib import Path

import pytest

from tests.test_gui_transfer_settings import window as window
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
                 "_eeprom_modified", "_ms42_ms43_storage_dirty"):
        original = getattr(view, name)
        setattr(view, name, True)
        assert ui.blocked(view), name
        setattr(view, name, original)
    view._port_owner.acquire("test")
    assert ui.blocked(view)
    view._port_owner.release("test")
    view._post_write_cycle_pending = True
    assert not ui.blocked(view)
    assert view._post_write_cycle_pending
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


@pytest.mark.parametrize("downloaded", [False, True])
def test_failed_recheck_retains_accepted_update_and_install_veto(window, tmp_path, downloaded):
    _, view, settings = window
    service = ui.Updates(view, BUILD)
    path = tmp_path / PACKAGE.filename if downloaded else None
    service.package, service.path = PACKAGE, path
    settings.setValue(service.prefix + "feed", "previous accepted feed")
    dialog = ui.UpdateDialog(view, service, lambda: False)
    service.busy = "check"
    error = "Check your connection and available disk space, then retry."
    service.complete(None, error)

    assert service.package == PACKAGE and service.path == path
    assert settings.value(service.prefix + "feed") == "previous accepted feed"
    assert ui.tr(error) in dialog.status.text()
    assert PACKAGE.release in dialog.status.text()
    assert dialog.action.text() == ui.tr("Install update…" if downloaded else "Download update")
    assert dialog.action.isEnabled()
    if downloaded:
        view._task_busy = True
        dialog.refresh()
        assert not dialog.action.isEnabled()
        view._task_busy = False

    service.busy = "check"
    service.complete((None, "new accepted feed"), "")
    assert service.package is None and service.path is None and service.current
    assert settings.value(service.prefix + "feed") == "new accepted feed"
    assert dialog.action.isHidden()


@pytest.mark.parametrize("destination", ["native", "imported"])
def test_confirmed_family_switch_discards_inactive_update_veto(window, monkeypatch, tmp_path, destination):
    import ms42_ms43_image as images
    from tests.test_gui_smoke import _synthetic_id12_full
    from tests.test_ms42_ms43_image import synthetic_image

    _, view, _ = window
    native = _synthetic_id12_full()
    imported = images.correct_checksums(synthetic_image("MS42"), "MS42")[0]
    view._set_patch_base(imported if destination == "native" else native, "original.bin")
    if destination == "native":
        view._external_patches.drafts = {("pending-field", "z", 0, 0): "42"}
    else:
        view._patch_parameter_changes["pending-patch"] = {"changes": {"RPM": "8000"}}
    assert view._has_patch_changes() and ui.blocked(view)
    monkeypatch.setattr(QMessageBox, "question", lambda *_: QMessageBox.Yes)
    assert view._load_patch_base_path(str(tmp_path / "replacement.bin"),
                                      native if destination == "native" else imported)
    assert not view._has_patch_changes()
    assert not ui.blocked(view)
