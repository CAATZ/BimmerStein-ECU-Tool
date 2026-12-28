"""Native file-tree browsing for completed logs and durable recovery artifacts."""

import gui_language as ui_language
from pathlib import Path

from PyQt5.QtCore import QIODevice, QSaveFile, Qt, QUrl
from PyQt5.QtGui import QDesktopServices
from PyQt5.QtWidgets import (QDialog, QVBoxLayout, QLabel, QComboBox,
                             QLineEdit, QPushButton, QFileSystemModel, QTreeView,
                             QFileDialog, QMessageBox, QScrollArea, QWidget)
from gui_controls import (AdaptiveDialogActions, AdaptivePageScrollArea, ConfigComboBox,
                          DataPageLayout, ResponsiveRow, fit_window_to_screen)


class LibraryBrowser(QDialog):
    def __init__(self, parent, area, roots):
        super().__init__(parent)
        self.setAttribute(Qt.WA_DeleteOnClose)
        ui_language.bind(self, "windowTitle", area)
        self.roots = [root.resolve() for root in roots if root.is_dir()]
        outer = QVBoxLayout(self)
        outer.setSpacing(12)
        scroll = AdaptivePageScrollArea()
        scroll.setObjectName("library_scroll")
        scroll.setFrameShape(QScrollArea.NoFrame)
        content = QWidget()
        layout = DataPageLayout(content)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        scroll.setWidget(content)
        outer.addWidget(scroll, 1)
        self.location = ConfigComboBox()
        self.location.setMinimumContentsLength(20)
        self.location.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        for root in self.roots:
            self.location.addItem(str(root), root)
        filters = ResponsiveRow()
        filters.addWidget(self.location, 1)
        self.search = QLineEdit()
        ui_language.bind(self.search, "placeholderText", "Filter filenames (wildcards supported)")
        ui_language.bind(self.search, "toolTip", "Filter filenames (wildcards supported)")
        ui_language.bind(self.search, "accessibleName", "Filter filenames (wildcards supported)")
        self.search.setClearButtonEnabled(True)
        filters.addWidget(self.search, 1)
        layout.addLayout(filters)
        self.model = QFileSystemModel(self)
        self.model.setReadOnly(True)
        self.model.setNameFilterDisables(False)
        self.tree = QTreeView()
        self.tree.setModel(self.model)
        self.tree.setVisible(bool(self.roots))
        self.tree.setColumnWidth(0, 360)
        self.tree.setSortingEnabled(True)
        files = DataPageLayout()
        files.setSpacing(4)
        files.addWidget(self.tree, 1)
        self.notice = ui_language.caption(QLabel("No files are available yet." if not self.roots else
                                                "Select a completed file to view or export a copy."))
        self.notice.setWordWrap(True)
        files.addWidget(self.notice)
        layout.addLayout(files, 1)
        self.view = ui_language.caption(QPushButton("View CSV", self))
        self.view.setVisible(area == "Logs")
        self.view.clicked.connect(self.view_log)
        self.export = ui_language.caption(QPushButton("Export copy…"))
        self.export.clicked.connect(self.export_copy)
        folder = ui_language.caption(QPushButton("Open folder"))
        folder.clicked.connect(self.open_folder)
        folder.setEnabled(bool(self.roots))
        close = ui_language.caption(QPushButton("Close"))
        close.clicked.connect(self.close)
        buttons = [self.export, folder, close]
        if area == "Logs":
            buttons.insert(0, self.view)
        outer.addWidget(AdaptiveDialogActions(buttons))
        self.search.textChanged.connect(
            lambda text: self.model.setNameFilters([f"*{text}*" if text else "*"]))
        self.location.currentIndexChanged.connect(self.change_root)
        self.tree.selectionModel().selectionChanged.connect(self.update_actions)
        self.tree.doubleClicked.connect(lambda: self.view_log() if area == "Logs" else None)
        self.change_root()
        fit_window_to_screen(self, 850, 550)

    def change_root(self, _index=None):
        root = self.location.currentData()
        self.location.setToolTip(self.location.currentText())
        if root:
            self.tree.setRootIndex(self.model.setRootPath(str(root)))
        self.update_actions()

    def selected_path(self):
        index = self.tree.currentIndex()
        if not index.isValid():
            return None
        path = Path(self.model.filePath(index)).resolve()
        root = self.location.currentData()
        return path if root and root in path.parents and path.is_file() else None

    def update_actions(self, *_args):
        path = self.selected_path()
        idle = not getattr(self.parent(), "_task_busy", False)
        self.export.setEnabled(path is not None and idle)
        self.view.setEnabled(path is not None and path.suffix.lower() == ".csv" and idle)

    def view_log(self):
        path = self.selected_path()
        if path and path.suffix.lower() == ".csv" and not getattr(self.parent(), "_task_busy", False):
            from live_data_view import show_log
            show_log(self, path)

    def export_copy(self):
        path = self.selected_path()
        if path is None or getattr(self.parent(), "_task_busy", False):
            return
        name, _filter = QFileDialog.getSaveFileName(self, ui_language.tr("Export Copy"), path.name, ui_language.file_filters("All Files (*)"))
        if name:
            output = QSaveFile(name)
            try:
                if not output.open(QIODevice.WriteOnly):
                    raise OSError(output.errorString())
                with path.open("rb") as source:
                    while chunk := source.read(1024 * 1024):
                        if output.write(chunk) != len(chunk):
                            raise OSError(output.errorString())
                if not output.commit():
                    raise OSError(output.errorString())
            except OSError as error:
                output.cancelWriting()
                QMessageBox.warning(self, ui_language.tr("Export Failed"), ui_language.tr(str(error)))

    def open_folder(self):
        root = self.location.currentData()
        if root and not QDesktopServices.openUrl(QUrl.fromLocalFile(str(root))):
            QMessageBox.warning(self, ui_language.tr("Folder Unavailable"), ui_language.tr(str(root)))
