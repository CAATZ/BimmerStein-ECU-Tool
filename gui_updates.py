"""Settings-owned Windows updates. Workers only handle files and network I/O."""
from datetime import datetime
import base64
import threading
import time

from PyQt5.QtCore import QObject, Qt, QTimer, QUrl, pyqtSignal
from PyQt5.QtGui import QDesktopServices
from PyQt5.QtWidgets import (QDialog, QGroupBox, QLabel, QMessageBox, QPlainTextEdit,
                             QProgressBar, QPushButton, QScrollArea, QVBoxLayout, QWidget)

import app_updates as updates
from app_paths import user_data_path
from gui_controls import AdaptiveDialogActions, ResponsiveRow, SECTION_STYLE, WrapCheckBox, fit_window_to_screen
import gui_language as language
from gui_language import tr


def blocked(view):
    if (not view._transfer_rate_editable() or view._transmission_recovery_quarantined()
            or view._actuator_stop_event is not None
            or view._closing or not view._port_owner.is_free() or view._ds2 is not None
            or view._connection_port or view._log_file):
        return tr("Finish operations and recovery, then disconnect from the ECU.")
    if (view._eeprom_modified or view._ms42_ms43_storage_dirty or view._has_patch_changes()
            or (view._config_data is not None and
                view._config_selection() != getattr(view, "_saved_config_selection", None))):
        return tr("Save or discard pending edits before installing.")
    return ""


class Updates(QObject):
    changed = pyqtSignal()
    finished = pyqtSignal(object, str)
    progress = pyqtSignal(int)

    def __init__(self, view, build):
        super().__init__(view)
        self.view, self.build = view, build
        self.settings = view._live_settings()
        self.prefix = "updates/" + build.target + "/" + build.kind + "/"
        self.cache = user_data_path("updates")
        pending = self.settings.value(self.prefix+"pending", "")
        self.installed = pending == build.current
        if self.installed:
            self.settings.remove(self.prefix+"pending")
            try:
                (self.cache / f"BimmerStein-ECU-Tool-{pending}-{build.target}-Setup.exe").unlink()
            except OSError:
                pass
        self.package = self.path = self.handoff = None
        self.current = False
        cached = self.settings.value(self.prefix+"feed", "")
        if cached:
            try:
                self.package = updates.select(base64.b64decode(cached, validate=True), build)
            except (ValueError, TypeError, LookupError, OSError):
                self.settings.remove(self.prefix+"feed")
        self.busy = self.error = ""
        self.count = 0
        self.cancel = threading.Event()
        self.finished.connect(self.complete)
        self.progress.connect(self.advance)
        self.changed.connect(self.notify)
        self.notify()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.schedule)
        self.timer.start(60000)
        if self.package and (self.cache / self.package.filename).is_file():
            self.start("restore")
        QTimer.singleShot(3000, self.schedule)

    def enabled(self, key):
        return self.settings.value("updates/" + key, False, type=bool)

    def schedule(self):
        if (not self.busy and self.enabled("automatic") and not blocked(self.view)
                and time.time() - self.settings.value(self.prefix+"attempt", 0, type=int) >= 86400):
            self.start("check")

    def notify(self):
        language.bind(self.view.btn_transfer_settings, "text",
                      "Settings… · Update available" if self.package else "Settings…")

    def start(self, action):
        if self.busy:
            return
        self.busy, self.error, self.count = action, "", -1 if action == "restore" else 0
        self.cancel.clear()
        if action == "check":
            self.settings.setValue(self.prefix+"attempt", int(time.time()))
        self.changed.emit()
        package = self.package

        def work():
            try:
                if action == "check":
                    raw = updates.check()
                    result = (updates.select(raw, self.build), base64.b64encode(raw).decode("ascii"))
                elif action == "restore":
                    path = self.cache / package.filename
                    result = path if updates.verified(path, package) else None
                else:
                    result = updates.download(package, self.cache, self.cancel, self.progress.emit)
                self.finished.emit(result, "")
            except (OSError, TimeoutError):
                self.finished.emit(None, "Check your connection and available disk space, then retry.")
            except Exception:
                self.finished.emit(None, "No verified compatible update was found. Try again later.")

        threading.Thread(target=work, daemon=True, name="Application update").start()

    def advance(self, count):
        self.count = count
        self.changed.emit()

    def complete(self, result, error):
        action, self.busy = self.busy, ""
        self.error = error
        if action == "check":
            self.current = False
            if not error:
                self.path = None
                self.package, signed = result
                self.current = self.package is None
                self.settings.setValue(self.prefix+"feed", signed)
                self.settings.setValue(self.prefix+"checked", int(time.time()))
                if self.package and (self.enabled("download") and self.enabled("automatic")
                                     or (self.cache / self.package.filename).is_file()):
                    self.start("download")
                    return
        else:
            self.path = result
        self.changed.emit()


class UpdateDialog(QDialog):
    def __init__(self, parent, service, draft):
        super().__init__(parent)
        self.service, self.draft = service, draft
        self.setWindowTitle(tr("Software updates"))
        outer = QVBoxLayout(self)
        outer.setSpacing(12)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.NoFrame)
        body = QWidget()
        scroll.setWidget(body)
        outer.addWidget(scroll)
        layout = QVBoxLayout(body)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)
        status_group = QGroupBox(tr("Update status"))
        status_group.setStyleSheet(SECTION_STYLE)
        status_layout = QVBoxLayout(status_group)
        status_layout.setContentsMargins(12, 12, 12, 12)
        status_layout.setSpacing(8)
        layout.addWidget(status_group)

        def label():
            widget = QLabel()
            widget.setTextFormat(Qt.PlainText)
            widget.setWordWrap(True)
            status_layout.addWidget(widget)
            return widget

        label().setText(tr("Update installed · {0}" if service.installed else "Installed version · {0}",
                           service.build.current))
        self.status = label()
        self.bar = QProgressBar()
        status_layout.addWidget(self.bar)
        self.last = label()
        preferences = QGroupBox(tr("Automatic updates"))
        preferences.setStyleSheet(SECTION_STYLE)
        preferences_layout = QVBoxLayout(preferences)
        preferences_layout.setContentsMargins(12, 12, 12, 12)
        preferences_layout.setSpacing(8)
        layout.addWidget(preferences)
        self.auto = WrapCheckBox(tr("Check daily while the app is open"))
        self.download = WrapCheckBox(tr("Download updates automatically"))
        for box, key in ((self.auto, "automatic"), (self.download, "download")):
            preferences_layout.addWidget(box)
            box.setChecked(service.enabled(key))
            box.toggled.connect(lambda value, k=key: service.settings.setValue("updates/"+k, value))
        self.auto.toggled.connect(self.refresh)
        self.auto.toggled.connect(lambda on: service.schedule() if on else None)
        self.check = QPushButton(tr("Check for updates"))
        self.check.clicked.connect(lambda: service.start("check"))
        secondary = ResponsiveRow()
        secondary.addWidget(self.check)
        self.notes = QPushButton(tr("What's new"))
        self.notes.clicked.connect(self.show_notes)
        secondary.addWidget(self.notes)
        layout.addLayout(secondary)
        self.reason = QLabel()
        self.reason.setWordWrap(True)
        self.reason.setStyleSheet("color:#e8c46a;")
        layout.addWidget(self.reason)
        self.action = QPushButton()
        self.action.clicked.connect(self.act)
        layout.addStretch()
        close = QPushButton(tr("Close"))
        close.clicked.connect(self.reject)
        close.setDefault(True)
        self.action.setAutoDefault(False)
        self.actions = AdaptiveDialogActions([close, self.action])
        outer.addWidget(self.actions)
        service.changed.connect(self.refresh)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh)
        self.timer.start(750)
        self.refresh()
        fit_window_to_screen(self, max(440, body.minimumSizeHint().width()+64),
                             max(390, body.sizeHint().height()+160))

    def reason_text(self):
        if self.draft():
            return tr("Save or cancel your Settings changes before installing.")
        return blocked(self.service.view)

    def refresh(self):
        s = self.service
        self.download.setEnabled(self.auto.isChecked())
        checked = s.settings.value(s.prefix+"checked", 0, type=int)
        self.last.setText(tr("Last checked · {0}", datetime.fromtimestamp(checked).strftime("%Y-%m-%d %H:%M"))
                          if checked else tr("No successful check yet."))
        self.check.setEnabled(not s.busy)
        self.notes.setVisible(bool(s.package and s.package.notes))
        self.bar.setVisible(s.busy == "download" and s.count >= 0)
        self.action.setVisible(bool(s.package) and s.busy != "check")
        reason = ""
        action = tr("Download update")
        if s.busy == "check":
            status = tr("Checking for updates…")
        elif s.busy in ("download", "restore"):
            status = tr("Verifying download…") if s.count < 0 else tr(
                "Downloading · {0} of {1} MB", f"{s.count/1e6:.1f}", f"{s.package.size/1e6:.1f}")
            self.bar.setValue(max(0, int(100*s.count/s.package.size)))
            action = tr("Cancel download")
        elif s.package:
            status = tr("Available version · {0}", s.package.release)
            if s.path and s.build.installed:
                action = tr("Install update…")
                reason = self.reason_text()
            elif s.path:
                action = tr("Open download folder")
                status += "\n" + tr("Extract into a new folder. Keep your existing files and backups.")
        else:
            status = tr("Up to date.") if s.current else tr("Check GitHub for Windows updates.")
        if s.error and not s.busy:
            status = tr(s.error) + ("\n" + status if s.package else "")
        self.status.setText(status)
        self.reason.setText(reason)
        self.reason.setVisible(bool(reason))
        self.action.setText(action)
        self.action.setEnabled(not reason and s.busy != "restore" and not (s.busy and s.cancel.is_set()))
        self.actions.refresh()

    def show_notes(self):
        dialog = QDialog(self)
        dialog.setWindowTitle(tr("What's new"))
        layout = QVBoxLayout(dialog)
        notes = QPlainTextEdit()
        notes.setReadOnly(True)
        notes.setPlainText(self.service.package.notes)
        layout.addWidget(notes)
        close = QPushButton(tr("Close"))
        close.clicked.connect(dialog.accept)
        layout.addWidget(AdaptiveDialogActions([close]))
        fit_window_to_screen(dialog, 540, 420)
        dialog.exec_()

    def act(self):
        s = self.service
        candidate = (s.path, s.package)
        if s.busy:
            s.cancel.set()
        elif not s.path:
            s.start("download")
        elif not s.build.installed:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(s.path.parent)))
        elif not self.reason_text() and QMessageBox.question(
                self, self.windowTitle(), tr("Close the application and start the installer?"),
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) == QMessageBox.Yes:
            if self.reason_text() or s.busy or not s.path or candidate != (s.path, s.package):
                return
            try:
                valid = updates.verified(s.path, s.package)
            except OSError:
                valid = False
            if not valid:
                s.path = None
                s.error = "No verified compatible update was found. Try again later."
                self.refresh()
                return
            s.handoff = candidate
            self.accept()
            self.parentWidget().reject()
