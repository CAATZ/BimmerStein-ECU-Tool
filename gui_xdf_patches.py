"""Windows file workflow for an imported community patch list."""

import gui_language as ui_language
from html import escape
from pathlib import Path

from PyQt5.QtCore import QEvent, QSize, Qt, QTimer, pyqtSignal
from PyQt5.QtGui import QColor, QBrush
from PyQt5.QtWidgets import (
    QCheckBox, QDialog, QFileDialog, QFrame, QGridLayout, QLabel, QMenu, QMessageBox, QPushButton, QScrollArea, QTableWidget, QTableWidgetItem,
    QVBoxLayout, QWidget,
)

from gui_controls import (AdaptiveDialogActions, ConfigComboBox, ConfigLineEdit, ResponsiveRow,
                          WrapCheckBox, fit_window_to_screen)


class FieldValidationError(ValueError):
    """A configuration error attached to its original field/axis/cell key."""

    def __init__(self, message, key):
        super().__init__(message)
        self.key = key


class _FieldBody(QWidget):
    """Content-sized settings rows with full-width tables and adaptive labels."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.form = QVBoxLayout(self)
        self.form.setContentsMargins(0, 0, 0, 0)
        self.form.setSpacing(12)
        self.form.setAlignment(Qt.AlignTop)
        self.entries, self.headings = [], []
        self._reflowing = False

    def minimumSizeHint(self):
        return QSize(0, self.form.minimumSize().height())

    def reflow(self):
        if self._reflowing:
            return
        self._reflowing = True
        try:
            width = max(1, self.width() - 26)
            label_width = min(240, max((label.fontMetrics().horizontalAdvance(label.text())
                                       for _, label, _, grid in self.entries if grid is None), default=0))
            stacked = width < label_width + 12 + 180
            for heading in self.headings:
                heading.setFixedWidth(width)
                heading.setMinimumHeight(0)
                heading.setMaximumHeight(16777215)
                heading.setFixedHeight(max(heading.fontMetrics().height(), heading.heightForWidth(width)))
            for row, label, controls, grid in self.entries:
                row_layout = row.layout()
                row_layout.removeWidget(label)
                row_layout.removeWidget(controls)
                full = stacked or grid is not None
                field_width = width if full else max(1, width - label_width - 12)
                label.setFixedWidth(width if full else label_width)
                label.setMinimumHeight(0)
                label.setMaximumHeight(16777215)
                label.setFixedHeight(max(label.fontMetrics().height() if full else 28,
                                         label.heightForWidth(label.width())))
                controls.setFixedWidth(field_width)
                total, visible = 0, 0
                for index in range(controls.layout().count()):
                    widget = controls.layout().itemAt(index).widget()
                    if widget.isHidden():
                        continue
                    if isinstance(widget, QLabel):
                        widget.setFixedWidth(field_width)
                        widget.setMinimumHeight(0)
                        widget.setMaximumHeight(16777215)
                        widget.setFixedHeight(max(widget.fontMetrics().height(), widget.heightForWidth(field_width)))
                    elif isinstance(widget, QTableWidget):
                        widget.resizeRowsToContents()
                        header = widget.horizontalHeader().height()
                        rows = sum(widget.rowHeight(r) for r in range(widget.rowCount()))
                        horizontal = widget.horizontalHeader().length() + widget.verticalHeader().width() > field_width - 2
                        scroll_height = widget.horizontalScrollBar().sizeHint().height() if horizontal else 0
                        widget.setFixedHeight(min(300, header + rows + scroll_height + 2 * widget.frameWidth()))
                    else:
                        widget.setFixedHeight(max(28, widget.sizeHint().height()))
                    total += widget.height()
                    visible += 1
                total += max(0, visible - 1) * 4
                controls.setFixedHeight(total)
                row_layout.addWidget(label, 0, 0, Qt.AlignTop)
                row_layout.addWidget(controls, 1 if full else 0, 0 if full else 1, Qt.AlignTop)
                row.setFixedHeight(label.height() + 4 + total if full else max(label.height(), total))
            self.form.invalidate()
            self.updateGeometry()
        finally:
            self._reflowing = False

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.reflow()


class FieldDialog(QDialog):
    """Keep scalar settings in a form and multidimensional values in grids."""

    def __init__(self, fields, drafts, parent, validate=None):
        super().__init__(parent)
        ui_language.bind(self, "windowTitle", "Configure patch settings")
        self.fields, self.edits = fields, dict(drafts)
        self.validate = validate
        self.decimal_point = ui_language.numeric_locale().decimalPoint()
        self.editors, self.grids = {}, {}
        self.labels, self.help_labels, self.error_labels, self.sections = {}, {}, {}, []
        layout = QVBoxLayout(self)
        intro = ui_language.caption(QLabel("Settings apply to the next patched image. Apply Settings keeps these edits until you build."))
        intro.setWordWrap(True)
        layout.addWidget(intro)
        self.summary = QLabel()
        self.summary.setObjectName("xdf_error_summary")
        self.summary.setTextFormat(Qt.PlainText)
        self.summary.setWordWrap(True)
        self.summary.setStyleSheet("color:#ffb4ab;")
        self.summary.hide()
        layout.addWidget(self.summary)
        self.scroll = scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.NoFrame)
        self.body = body = _FieldBody()
        groups = {}
        for field in fields:
            groups.setdefault(field.get("category") or "Settings", []).append(field)
        ordered_fields = []
        for index, (category, members) in enumerate(groups.items()):
            section = QFrame()
            section.setObjectName(f"xdf_section_{index}")
            section.setStyleSheet(f"QFrame#xdf_section_{index}{{border:1px solid #444;border-radius:4px;}}")
            section_layout = QVBoxLayout(section)
            section_layout.setContentsMargins(12, 12, 12, 12)
            section_layout.setSpacing(8)
            heading = QLabel(category)
            if category == "Settings":
                ui_language.caption(heading)
            heading.setTextFormat(Qt.PlainText)
            heading.setWordWrap(True)
            heading.setObjectName(f"xdf_group_{index}")
            heading.setStyleSheet("color:#d4d4d4;font-weight:600;")
            section_layout.addWidget(heading)
            rows = QVBoxLayout()
            rows.setSpacing(12)
            section_layout.addLayout(rows)
            body.form.addWidget(section)
            body.headings.append(heading)
            self.sections.append(section)
            ordered_fields.extend((field, rows) for field in members)
        for field, rows in ordered_fields:
            label = QLabel(field["title"])
            label.setTextFormat(Qt.PlainText)
            label.setWordWrap(True)
            label.setObjectName(f"xdf_{field['id']}_label")
            label.setToolTip(field.get("category", ""))
            self.labels[field["id"]] = label
            row = QWidget()
            row_layout = QGridLayout(row)
            row_layout.setContentsMargins(0, 0, 0, 0)
            row_layout.setHorizontalSpacing(12)
            row_layout.setVerticalSpacing(4)
            container = QWidget()
            controls = QVBoxLayout(container)
            controls.setContentsMargins(0, 0, 0, 0)
            controls.setSpacing(4)
            grid = None
            values = field.get("values", [])
            if (field["kind"] in ("scalar", "flag") and values and
                    field["rows"] == field["columns"] == 1 and not field.get("axes")):
                key, original = (field["id"], "z", 0, 0), values[0][0]
                value = self.edits.get(key, original)
                read_only = field.get("read_only") or 0 in field.get("read_only_rows", ())
                if field["kind"] == "flag":
                    editor = QCheckBox()
                    editor.setChecked(value in (True, 1, "1", "True"))
                    editor.toggled.connect(lambda value, k=key, old=original: self._set_edit(k, value, old))
                    editor.setEnabled(not read_only)
                else:
                    initial = self._display(original, field.get("display_decimals", field.get("decimals")))
                    editor = ConfigLineEdit(str(value).replace(".", self.decimal_point) if key in self.edits else initial)
                    editor.setMinimumWidth(100)
                    editor.setReadOnly(bool(read_only))
                    editor.textChanged.connect(lambda value, k=key, old=original, shown=initial:
                                               self._set_edit(k, value.strip(), old, shown))
                editor.setAccessibleName(field["title"])
                editor.setObjectName(field["id"])
                label.setBuddy(editor)
                controls.addWidget(editor)
                self.editors[field["id"]] = editor
            elif values:
                axes = field.get("axes", {})
                for axis in ("x", "y"):
                    if axis in axes:
                        coordinate = axes[axis]
                        name = coordinate.get("title") or ""
                        units = coordinate.get("units")
                        if not units and name.casefold() in ("", axis):
                            continue  # Generic X/Y headers already identify these axes.
                        name = name or ui_language.tr("X axis" if axis == "x" else "Y axis")
                        legend = QLabel(f"{axis.upper()}: {name}" + (f" ({units})" if units else ""))
                        legend.setObjectName(f"xdf_{field['id']}_{axis}_axis")
                        legend.setTextFormat(Qt.PlainText)
                        legend.setWordWrap(True)
                        legend.setStyleSheet("color:#aaa;")
                        controls.addWidget(legend)
                grid = self._grid(field)
                controls.addWidget(grid)
                self.grids[field["id"]] = grid
                label.setBuddy(grid)
            error_label = QLabel()
            error_label.setObjectName(f"xdf_{field['id']}_error")
            error_label.setTextFormat(Qt.PlainText)
            error_label.setWordWrap(True)
            error_label.setStyleSheet("color:#ffb4ab;")
            error_label.hide()
            controls.addWidget(error_label)
            self.error_labels[field["id"]] = error_label
            info = [field.get("description"), *(ui_language.operator_message(entry) for entry in (
                field.get("reason"), field.get("ownership_note")) if entry)]
            bounds = []
            if field.get("minimum") is not None:
                bounds.append(ui_language.tr("Minimum: {0}", f"{field['minimum']:g}".replace(".", self.decimal_point)))
            if field.get("maximum") is not None:
                bounds.append(ui_language.tr("Maximum: {0}", f"{field['maximum']:g}".replace(".", self.decimal_point)))
            if field.get("units"):
                bounds.append(field["units"])
            info.insert(0, " · ".join(bounds))
            if field.get("read_only"):
                info.insert(0, ui_language.tr("Read-only"))
            elif grid is not None and any(
                    not grid.item(r, c).flags() & (Qt.ItemIsEditable | Qt.ItemIsUserCheckable)
                    for r in range(grid.rowCount()) for c in range(grid.columnCount())
                    if grid.item(r, c) and grid.item(r, c).data(Qt.UserRole)):
                info.insert(0, ui_language.tr("Shaded cells are read-only."))
            help_text = QLabel("\n".join(filter(None, info)))
            help_text.setTextFormat(Qt.PlainText)
            help_text.setWordWrap(True)
            help_text.setStyleSheet("color:#aaa;")
            help_text.setTextInteractionFlags(Qt.TextSelectableByMouse)
            help_text.setObjectName(f"xdf_{field['id']}_help")
            self.help_labels[field["id"]] = help_text
            controls.addWidget(help_text)
            if not help_text.text():
                help_text.hide()
            row_layout.addWidget(label, 0, 0, Qt.AlignTop)
            row_layout.addWidget(container, 0, 1, Qt.AlignTop)
            body.entries.append((row, label, container, grid))
            rows.addWidget(row)
        scroll.setWidget(body)
        layout.addWidget(scroll)
        self.cancel_button = ui_language.caption(QPushButton("Cancel"))
        self.apply_button = ui_language.caption(QPushButton("Apply Settings"))
        self.cancel_button.setObjectName("xdf_cancel")
        self.apply_button.setObjectName("xdf_apply")
        self.cancel_button.clicked.connect(self.reject)
        self.apply_button.clicked.connect(self.accept)
        self.apply_button.setDefault(True)
        self.actions = AdaptiveDialogActions([self.cancel_button, self.apply_button])
        layout.addWidget(self.actions)
        focus_widgets = [self.editors.get(field["id"], self.grids.get(field["id"])) for field, _ in ordered_fields]
        focus_widgets = [widget for widget in focus_widgets if widget is not None]
        for previous, following in zip(focus_widgets + [self.cancel_button], focus_widgets[1:] + [self.cancel_button, self.apply_button]):
            self.setTabOrder(previous, following)
        self._focus_timer = QTimer(self)
        self._focus_timer.setSingleShot(True)
        self._focus_timer.timeout.connect(self._reveal_error)
        self._error_target = None
        width = 700
        body.resize(width - 24, 1)
        body.ensurePolished()
        body.reflow()
        body_height = body.form.sizeHint().height()
        margins = layout.contentsMargins()
        content_height = (body_height + intro.heightForWidth(width - margins.left() - margins.right())
                          + self.actions.height() + margins.top() + margins.bottom() + layout.spacing() * 2)
        fit_window_to_screen(self, width, min(680, max(220, content_height)))

    def accept(self):
        self.summary.hide()
        for label in self.error_labels.values():
            label.hide()
        if self.validate is not None:
            try:
                self.validate(dict(self.edits))
            except ValueError as error:
                key = getattr(error, "key", None)
                message = ui_language.operator_message(error)
                self._error_target = None
                if key and key[0] in self.error_labels:
                    ui_language.bind(self.error_labels[key[0]], "text", message)
                    self.error_labels[key[0]].show()
                    editor = self.editors.get(key[0])
                    if editor is None:
                        editor = self.grids.get(key[0])
                        if editor is not None:
                            for row in range(editor.rowCount()):
                                for col in range(editor.columnCount()):
                                    item = editor.item(row, col)
                                    if item is not None and item.data(Qt.UserRole) and item.data(Qt.UserRole)[0] == key:
                                        editor.setCurrentItem(item)
                                        editor.scrollToItem(item)
                    self._error_target = editor
                else:
                    ui_language.bind(self.summary, "text", message)
                    self.summary.show()
                self.body.reflow()
                self._focus_timer.start(0)
                return
        super().accept()

    def _reveal_error(self):
        if self._error_target is not None:
            self._error_target.setFocus(Qt.OtherFocusReason)
            if isinstance(self._error_target, QTableWidget) and self._error_target.currentItem() is not None:
                grid = self._error_target
                grid.scrollToItem(grid.currentItem())
                center = grid.viewport().mapTo(self.body, grid.visualItemRect(grid.currentItem()).center())
                self.scroll.ensureVisible(center.x(), center.y(), 0, grid.rowHeight(grid.currentRow()))
            else:
                self.scroll.ensureWidgetVisible(self._error_target, 0, 16)

    def changeEvent(self, event):
        super().changeEvent(event)
        if hasattr(self, "body") and event.type() in (QEvent.FontChange, QEvent.LanguageChange):
            self.body.reflow()
            self.actions.refresh()

    def _display(self, value, decimals):
        if not isinstance(value, (int, float)) or isinstance(value, bool):
            return str(value)
        text = f"{value:.{decimals}f}" if decimals is not None else format(value, ".15g")
        return text.replace(".", self.decimal_point)

    def _set_edit(self, key, value, original, shown=None):
        if isinstance(value, str):
            value = value.replace(self.decimal_point, ".")
            try:
                if float(value) == original or (shown is not None and
                        float(value) == float(shown.replace(self.decimal_point, "."))):
                    value = original
            except ValueError:
                pass  # The editor keeps an incomplete draft until Apply validates it.
        if str(value) == str(original):
            self.edits.pop(key, None)
        else:
            self.edits[key] = value

    def _grid(self, field):
        axes = field.get("axes", {})
        x_axis, y_axis = axes.get("x"), axes.get("y")
        top, left = int(bool(x_axis)), int(bool(y_axis))
        grid = QTableWidget(field["rows"] + top, field["columns"] + left)
        grid.setObjectName(field["id"])
        grid.setAccessibleName(field["title"])
        grid.setAlternatingRowColors(True)
        grid.setStyleSheet("QTableWidget { border:1px solid #777; }")

        def add(row, col, axis, r, c, value, read_only):
            key = (field["id"], axis, r, c)
            display = self.edits.get(key, value)
            layout = field if axis == "z" else axes[axis]
            initial = self._display(value, layout.get("display_decimals", layout.get("decimals")))
            item = QTableWidgetItem(str(display).replace(".", self.decimal_point) if key in self.edits else initial)
            item.setData(Qt.UserRole + 1, initial)
            is_switch = field["kind"] == "flag" and axis == "z"
            item.setData(Qt.UserRole, (key, value, is_switch))
            if is_switch:
                item.setText("")
                item.setCheckState(Qt.Checked if display in (True, 1, "1", "True") else Qt.Unchecked)
                item.setFlags((item.flags() | Qt.ItemIsUserCheckable) & ~Qt.ItemIsEditable)
            else:
                item.setFlags(item.flags() & ~Qt.ItemIsUserCheckable)
            locked = bool(field.get("read_only") or read_only)
            if locked:
                item.setFlags(item.flags() & ~Qt.ItemIsEditable)
                if is_switch:
                    item.setFlags(item.flags() & ~Qt.ItemIsUserCheckable)
                item.setBackground(QBrush(QColor("#333333")))
                item.setForeground(QBrush(QColor("#aaaaaa")))
            title = layout.get("title") or field["title"]
            units = layout.get("units", "")
            detail = f"{title} [{r + 1}, {c + 1}]" + (f" · {units}" if units else "")
            if locked:
                detail += " · " + ui_language.tr("Read-only")
            item.setToolTip(detail)
            item.setData(Qt.AccessibleDescriptionRole, detail)
            grid.setItem(row, col, item)

        if x_axis:
            for col, value in enumerate(x_axis["values"]):
                add(0, col + left, "x", 0, col, value, x_axis.get("read_only", True))
        if y_axis:
            for row, value in enumerate(y_axis["values"]):
                add(row + top, 0, "y", row, 0, value, y_axis.get("read_only", True))
        for row, values in enumerate(field.get("values", ())):
            for col, value in enumerate(values):
                add(row + top, col + left, "z", row, col, value, row in field.get("read_only_rows", ()))
        grid.setHorizontalHeaderLabels(([ui_language.tr("Y axis")] if left else []) + [str(c + 1) for c in range(field["columns"])])
        grid.setVerticalHeaderLabels(([ui_language.tr("X axis")] if top else []) + [str(r + 1) for r in range(field["rows"])])
        if x_axis:
            grid.verticalHeaderItem(0).setToolTip(x_axis.get("title", "") + " " + x_axis.get("units", ""))
        if y_axis:
            grid.horizontalHeaderItem(0).setToolTip(y_axis.get("title", "") + " " + y_axis.get("units", ""))
        if top and left:
            corner = QTableWidgetItem()
            corner.setFlags(Qt.NoItemFlags)
            grid.setItem(0, 0, corner)
        grid.resizeColumnsToContents()
        grid.itemChanged.connect(self._grid_edit)
        return grid

    def _grid_edit(self, item):
        data = item.data(Qt.UserRole)
        if data is not None:
            value = item.checkState() == Qt.Checked if data[2] else item.text().strip()
            self._set_edit(data[0], value, data[1], item.data(Qt.UserRole + 1))


class ExternalPatchesPanel(QWidget):
    changed = pyqtSignal()

    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self.image = self.catalog = self.history = None
        self.rows = []
        self.actions = {}
        self.drafts = {}
        self.field_owners = {}
        self.reference = None
        self.library = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        bar = ResponsiveRow()
        self.sources = ConfigComboBox()
        ui_language.bind(self.sources, "accessibleName", "Community patch list")
        self.sources.setMinimumContentsLength(20)
        self.sources.setSizeAdjustPolicy(ConfigComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.sources.currentIndexChanged.connect(lambda _index: self._select(remember=True))
        bar.addWidget(self.sources, 1)
        self.settings = ui_language.caption(QPushButton("All XDF settings…"))
        self.settings.clicked.connect(lambda: self.configure())
        bar.addWidget(self.settings)
        actions = ui_language.caption(QPushButton("Rollback / files…"))
        menu = QMenu(actions)
        self.add_reference = ui_language.menu_action(menu, "Choose reference BIN…", self.choose_reference)
        self.undo_build = ui_language.menu_action(menu, "Undo last XDF build", self.undo)
        self.import_record = ui_language.menu_action(menu, "Import rollback record…", lambda: self.record(False))
        self.export_record = ui_language.menu_action(menu, "Export rollback record…", lambda: self.record(True))
        actions.setMenu(menu)
        bar.addWidget(actions)
        layout.addLayout(bar)
        self.notice = QLabel()
        self.notice.setTextFormat(Qt.PlainText)
        self.notice.setWordWrap(True)
        self.notice.setStyleSheet("color:#aaa;")
        layout.addWidget(self.notice)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QScrollArea.NoFrame)
        layout.addWidget(self.scroll, 1)
        self.checkboxes, self.configure_buttons, self.remove_buttons = {}, {}, {}
        self.detail_buttons, self.statuses, self.details, self.row_widgets = {}, {}, {}, {}
        self._single_row_width = None
        self._stacked_rows = False
        self.scroll.viewport().installEventFilter(self)

    def _library(self):
        if self.library is None:
            from external_patch_library import ExternalPatchLibrary
            self.library = ExternalPatchLibrary()
        return self.library

    def import_catalog(self, path):
        lib = self._library()
        digest = lib.import_file(path)
        from ms42_ms43_xdf_patches import catalog_matches
        catalog = lib.catalog(digest)
        if (self.window.patches_splitter.widget(0) is self and digest != self.sources.currentData()
                and catalog_matches(catalog, self.image)):
            if self.has_changes():
                if self.sources.findData(digest) < 0:
                    self.sources.addItem(Path(path).name, digest)
            else:
                self.open_image(self.image, preferred=digest)
                lib.select(self.image, digest)
        return catalog.title

    def open_image(self, data, preferred=None):
        from ms42_ms43_xdf_patches import inspect
        lib = self._library()
        history = lib.receipt(data)
        choices = lib.catalogs(data)
        ids = [entry["id"] for entry in choices]
        if preferred not in ids:
            preferred = lib.preferred(data, choices)
        index = ids.index(preferred) + 1 if preferred in ids else 1 if len(ids) == 1 else 0
        catalog = lib.catalog(ids[index - 1]) if index else None
        active_history = history if history and history["operations"] else None
        rows = inspect(catalog, data, active_history) if catalog else []
        self.export_record.setEnabled(bool(history))
        self.image, self.reference = data, None
        self.history = active_history
        self.sources.blockSignals(True)
        self.sources.clear()
        ui_language.choice(self.sources, "Select a patch list…" if ids else "Import a matching community patch list…", None)
        for entry in choices:
            self.sources.addItem(entry["label"], entry["id"])
        self.sources.setCurrentIndex(index)
        self.sources.blockSignals(False)
        self._display_catalog(catalog, rows)

    def _select(self, *, remember=False):
        from ms42_ms43_xdf_patches import inspect
        digest = self.sources.currentData()
        if remember and self.catalog and self.has_changes():
            if QMessageBox.question(self, ui_language.tr("Change patch list"), ui_language.tr("Discard the unsaved changes for this list?"),
                                    QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
                self.sources.blockSignals(True)
                self.sources.setCurrentIndex(self.sources.findData(self.catalog.digest))
                self.sources.blockSignals(False)
                return
        try:
            catalog, rows = None, []
            if digest:
                catalog = self._library().catalog(digest)
                rows = inspect(catalog, self.image, self.history)
                if remember:
                    self._library().select(self.image, digest)
        except (ValueError, OSError) as error:
            self.sources.blockSignals(True)
            self.sources.setCurrentIndex(self.sources.findData(self.catalog.digest if self.catalog else None))
            self.sources.blockSignals(False)
            QMessageBox.warning(self, ui_language.tr("Patch list unavailable"), ui_language.operator_message(error))
            return
        self._display_catalog(catalog, rows)

    def _display_catalog(self, catalog, rows):
        self.sources.setToolTip(self.sources.currentText())
        self.catalog, self.rows = catalog, rows
        self.actions, self.drafts, self.field_owners = {}, {}, {}
        ui_language.bind(self.settings, "text", "All XDF settings…")
        self.reference = None
        self._render_rows()
        self.settings.setEnabled(self.catalog is not None)
        self.add_reference.setEnabled(self.catalog is not None)
        self.import_record.setEnabled(self.catalog is not None)
        try:
            self.undo_build.setEnabled(self._library().previous(self.image) is not None)
        except (ValueError, OSError) as error:
            self.undo_build.setEnabled(False)
            self.window.patches_log.append(ui_language.tr("Undo unavailable:") + " " + escape(ui_language.operator_message(error)))
        self.changed.emit()

    def _render_rows(self):
        self._single_row_width = None
        self._stacked_rows = False
        self.checkboxes, self.configure_buttons, self.remove_buttons = {}, {}, {}
        self.detail_buttons, self.statuses, self.details, self.row_widgets = {}, {}, {}, {}
        body = QWidget()
        body.setFont(self.font())
        rows = QVBoxLayout(body)
        rows.setContentsMargins(0, 0, 0, 0)
        rows.setAlignment(Qt.AlignTop)
        self.notice.setText("\n".join(ui_language.operator_message(n) for n in self.catalog.notices) if self.catalog else "")
        self.notice.setVisible(bool(self.notice.text()))
        if not self.rows:
            rows.addWidget(ui_language.caption(QLabel("Select a matching patch list to see its patches.")))
            self.scroll.setWidget(body)
            return
        header = QWidget()
        header.setObjectName("xdf_patch_header")
        header.setAttribute(Qt.WA_StyledBackground, True)
        header.setStyleSheet("QWidget#xdf_patch_header{background:#303030;border-bottom:1px solid #444;}")
        font = body.font()
        font.setBold(True)
        header.setFont(font)
        header_layout = QGridLayout(header)
        header_layout.setContentsMargins(0, 5, 0, 5)
        header_layout.setHorizontalSpacing(8)
        header_layout.setColumnStretch(0, 1)
        for column, text in enumerate(("Patch", "State", "Actions")):
            label = ui_language.caption(QLabel(text))
            label.setStyleSheet("color:#aaa;")
            if column:
                label.setAlignment(Qt.AlignCenter)
            else:
                label.setIndent(18)
            header_layout.addWidget(label, 0, column, 1, 3 if column == 2 else 1)
        rows.addWidget(header)
        self.header = header
        for entry in self.rows:
            key = entry["id"]
            row = QWidget()
            grid = QGridLayout(row)
            grid.setContentsMargins(0, 4, 0, 4)
            grid.setHorizontalSpacing(8)
            grid.setColumnStretch(0, 1)
            checkbox = WrapCheckBox(entry["title"])
            checkbox.setStyleSheet("QCheckBox{font-weight:normal;color:#d4d4d4;}")
            checkbox.setToolTip("\n".join(filter(None, (entry["title"], ui_language.operator_message(entry["reason"]),
                ui_language.operator_message(entry.get("compatibility_note") or ""), entry["description"]))))
            checkbox.setChecked(entry["state"] in ("applied", "configured", "matching"))
            checkbox.setEnabled(entry["installable"] or entry["state"] == "requires")
            checkbox.toggled.connect(lambda selected, k=key: self._set_action(k, "install" if selected else ""))
            grid.addWidget(checkbox, 0, 0)
            status = QLabel()
            status.setAlignment(Qt.AlignCenter)
            grid.addWidget(status, 0, 1)
            configure = ui_language.caption(QPushButton("Configure"))
            configure.setEnabled(entry["has_settings"])
            ui_language.bind(configure, "toolTip", "Configure this patch's settings, including values saved before installation."
                                 if entry["has_settings"] else "This patch has no associated configuration settings.")
            configure.clicked.connect(lambda _=False, k=key: self.configure(k))
            grid.addWidget(configure, 0, 2)
            remove = QPushButton()
            remove.setEnabled(entry["removable"])
            remove.setStyleSheet("QPushButton:enabled{color:#f0a0a0;}")
            remove.clicked.connect(lambda _=False, k=key: self._set_action(k,
                                   "" if self.actions.get(k) == "remove" else "remove"))
            grid.addWidget(remove, 0, 3)
            details = QDialog(row, Qt.Popup)
            details.setWindowTitle(entry["title"])
            details.setStyleSheet("QDialog{border:1px solid #555;}")
            popup_layout = QVBoxLayout(details)
            popup_layout.setContentsMargins(1, 1, 1, 1)
            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setFrameShape(QScrollArea.NoFrame)
            content = QWidget()
            content_layout = QVBoxLayout(content)
            content_layout.setContentsMargins(12, 12, 12, 12)
            content_layout.setSpacing(8)
            content_layout.setAlignment(Qt.AlignTop)
            rollback = ("Restore XDF baseline uses the original bytes declared by this XDF; "
                        "no saved installation record is available." if entry["rollback_kind"] == "xdf_baseline"
                        else "Removal restores the original bytes saved in this image's rollback record."
                        if entry["rollback_kind"] == "recorded" else "")
            for index, text in enumerate((entry["title"], entry["description"], entry["reason"],
                                           entry.get("compatibility_note"), rollback, *self.catalog.notices)):
                if not text:
                    continue
                label = QLabel(text if index < 2 else ui_language.operator_message(text))
                label.setTextFormat(Qt.PlainText)
                label.setWordWrap(True)
                label.setTextInteractionFlags(Qt.TextSelectableByMouse)
                label.setStyleSheet("font-weight:bold;" if index == 0 else "color:#aaa;")
                content_layout.addWidget(label)
            scroll.setWidget(content)
            popup_layout.addWidget(scroll)
            detail = ui_language.caption(QPushButton("Details"))
            ui_language.bind(detail, "toolTip", "Show description and requirements. Close with Escape or click outside.")
            detail.clicked.connect(lambda _=False, popup=details, button=detail:
                                   self.window._show_patch_details(popup, button))
            grid.addWidget(detail, 0, 4)
            self.checkboxes[key], self.statuses[key] = checkbox, status
            self.configure_buttons[key], self.remove_buttons[key] = configure, remove
            self.detail_buttons[key], self.details[key], self.row_widgets[key] = detail, details, row
            if checkbox.isEnabled() or entry["removable"]:
                self.actions[key] = ""
            rows.addWidget(row)
            self._update_row(entry)
        self.scroll.setWidget(body)
        self.fit_row_controls()

    def fit_row_controls(self):
        if not self.rows:
            return
        metrics = self.header.fontMetrics()
        status_width = max(metrics.horizontalAdvance(ui_language.tr(text)) for text in (
            "Not installed", "Matching bytes", "Install pending", "Removal pending", "Read-only",
            "Configured", "Unsupported", "Requires patch", "Conflicting bytes")) + 8
        probe = QPushButton()
        probe.setFont(self.font())
        width = 0
        for text in ("Configure *", "✕ Remove", "Cancel removal", "Restore baseline", "Details"):
            probe.setText(ui_language.tr(text))
            width = max(width, probe.sizeHint().width())
        for controls in (self.configure_buttons, self.remove_buttons, self.detail_buttons):
            for button in controls.values():
                button.setFixedWidth(width)
        probe.deleteLater()
        for label in self.statuses.values():
            label.setFixedWidth(status_width)
        header = self.header.layout()
        header.itemAtPosition(0, 1).widget().setFixedWidth(status_width)
        header.itemAtPosition(0, 2).widget().setFixedWidth(3 * width + 16)
        title_width = min(max(box.sizeHint().width() for box in self.checkboxes.values()),
                          metrics.horizontalAdvance("M" * 32))
        self._single_row_width = title_width + status_width + 3 * width + 32
        self._fit_titles(self.scroll.viewport().width())

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Resize:
            self._fit_titles(event.size().width())
        return super().eventFilter(watched, event)

    def _fit_titles(self, width):
        if self._single_row_width is None:
            return
        stacked = width < self._single_row_width
        action_width = next(iter(self.configure_buttons.values())).width()
        status_width = next(iter(self.statuses.values())).width()
        columns = max(1, min(3, (width - 16) // (action_width + 8)))
        separate_status = stacked and width < status_width + 3 * action_width + 32
        layout_state = (stacked, separate_status, columns)
        if self._stacked_rows == layout_state:
            return
        self._stacked_rows = layout_state
        header = self.header.layout()
        for column in (1, 2):
            header.itemAtPosition(0, column).widget().setVisible(not stacked)
        for key, box in self.checkboxes.items():
            grid = self.row_widgets[key].layout()
            grid.addWidget(box, 0, 0, 1, 5 if stacked else 1)
            controls = (self.statuses[key], self.configure_buttons[key], self.remove_buttons[key], self.detail_buttons[key])
            for column, control in enumerate(controls, 1):
                grid.removeWidget(control)
            if separate_status:
                grid.addWidget(controls[0], 1, 0, 1, 5, Qt.AlignLeft)
                for index, control in enumerate(controls[1:]):
                    grid.addWidget(control, 2 + index // columns, index % columns, Qt.AlignLeft)
            else:
                for column, control in enumerate(controls, 1):
                    grid.addWidget(control, int(stacked), column)

    def _update_row(self, row):
        key = row["id"]
        action = self.actions.get(key, "")
        status = {"ready": "Not installed", "needs_original": "Not installed", "requires": "Requires patch",
                  "applied": "Installed", "configured": "Configured", "matching": "Matching bytes",
                  "unavailable": "Unsupported", "conflict": "Conflicting bytes"}.get(row["state"], row["state"].replace("_", " "))
        if row["read_only"]:
            status = "Read-only"
        if action:
            status = "Install pending" if action == "install" else "Removal pending"
        ui_language.bind(self.statuses[key], "text", status)
        self.statuses[key].setStyleSheet("color:#e8c46a;" if action else
                                         "color:#9ece6a;" if row["state"] in ("applied", "configured", "matching") else "color:#aaa;")
        ui_language.bind(self.statuses[key], "toolTip", row["reason"])
        removal = self.remove_buttons[key]
        ui_language.bind(removal, "text", "Cancel removal" if action == "remove" else
                        "Restore baseline" if row["rollback_kind"] == "xdf_baseline" else "✕ Remove")
        ui_language.bind(removal, "toolTip", "Cancel the pending removal." if action == "remove" else
                          "Restore XDF baseline: use the original bytes declared in the XDF, without an installation record."
                          if row["rollback_kind"] == "xdf_baseline" else
                          "Remove using the original bytes saved in this image's rollback record."
                          if row["removable"] else row["reason"] or "No recoverable installation was found in this image.")

    def _set_action(self, key, action):
        self.actions[key] = action
        self._update_row(next(row for row in self.rows if row["id"] == key))
        self.changed.emit()

    def has_changes(self):
        return bool(self.drafts or any(self.actions.values()))

    def choose_reference(self):
        path, _ = QFileDialog.getOpenFileName(self, ui_language.tr("Choose a matching reference BIN"), "", ui_language.file_filters("BIN (*.bin)"))
        if path:
            try:
                from ms42_ms43_xdf_patches import catalog_matches
                data = Path(path).read_bytes()
                if not catalog_matches(self.catalog, data):
                    raise ValueError("The reference must match this catalog's family, software and edition.")
                self.reference = data
                self.changed.emit()
                self.window.patches_log.append(ui_language.tr("Reference BIN:") + " " + escape(Path(path).name))
            except (OSError, ValueError) as error:
                QMessageBox.warning(self, ui_language.tr("Reference BIN unavailable"), ui_language.operator_message(error))

    def record(self, export):
        from external_patch_library import EditedPatchImage
        chooser = QFileDialog.getSaveFileName if export else QFileDialog.getOpenFileName
        path, _ = chooser(self, ui_language.tr("Export rollback record" if export else "Import rollback record"),
                          "patch-rollback.json" if export else "", ui_language.file_filters("Rollback record (*.json)"))
        if path:
            if not export and not self.window._confirm_discard_patches():
                return
            try:
                if export:
                    self._library().export_receipt(self.image, path)
                else:
                    try:
                        self._library().import_receipt(self.image, path)
                    except EditedPatchImage:
                        if QMessageBox.question(
                                self, ui_language.tr("Attach rollback record"),
                                ui_language.tr("Attach this record to the edited BIN after checking every owned range?"),
                                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
                            return
                        self._library().import_receipt(self.image, path, allow_edited=True)
                    self.open_image(self.image)
                self.window.patches_log.append(("Exported" if export else "Imported") + " rollback record.")
            except (ValueError, OSError) as error:
                QMessageBox.warning(self, ui_language.tr("Rollback record unavailable"), ui_language.operator_message(error))

    def _requested(self, action):
        return [key for key, selected in self.actions.items() if selected == action]

    def undo(self):
        from ms42_ms43_image import image_identity
        try:
            previous = self._library().previous(self.image)
            if previous is None:
                raise ValueError("The previous BIN for this build is unavailable.")
            if not self.window._confirm_discard_patches():
                return
            summary = "Undid last XDF build"
            self.window._patch_output(previous, image_identity(previous)["family"], "Rollback", summary,
                                      source="Patched: " + summary, notes=self.catalog.title if self.catalog else summary,
                                      original=self.image)
        except (ValueError, OSError, RuntimeError) as error:
            QMessageBox.warning(self, ui_language.tr("Undo unavailable"), ui_language.operator_message(error))

    def _compose(self, *, preview=False, drafts=None):
        from ms42_ms43_xdf_patches import build
        install, remove = self._requested("install"), self._requested("remove")
        needs = []
        for row in self.rows:
            if row["id"] in install and row["needs_original"]:
                missing = []
                for span in row["unguarded"]:
                    start, size = span["start"], span["size"]
                    if self.reference is None or self.reference[start:start+size] != self.image[start:start+size]:
                        missing.append(f"0x{start:05X} ({size} bytes)")
                if missing:
                    needs.append(f"{row['title']} — {', '.join(missing)}")
        if needs and not preview:
            answer = QMessageBox.question(
                self, ui_language.tr("Capture original bytes"),
                ui_language.tr("The XDF does not provide original bytes for these ranges. Apply the selected patches "
                "and save the current BIN bytes for rollback?\n\n" + "\n".join(needs)),
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
            if answer != QMessageBox.Yes:
                return None
        drafts = self.drafts if drafts is None else drafts
        changes = [dict(field_id=field, axis=axis, row=row, column=col, value=value)
                   for (field, axis, row, col), value in drafts.items()]
        return build(self.catalog, self.image, install=install, remove=remove, changes=changes,
                     history=self.history, reference=self.reference, allow_unbased=bool(needs))

    def configure(self, group_id=None):
        from ms42_ms43_xdf_patches import configuration
        from ms42_ms43_xdf_fields import write_field
        try:
            if self._requested("install") or self._requested("remove"):
                data, history = self._compose(preview=True, drafts={})
            else:
                data, history = self.image, self.history
            fields = configuration(self.catalog, data, history)
            self.field_owners = {field["id"]: field.get("owners", ()) for field in fields}
            if group_id is not None:
                fields = [field for field in fields if group_id in field.get("owners", ())]
            if not fields:
                QMessageBox.information(self, ui_language.tr("Patch settings"), ui_language.tr("This catalog has no configuration fields."))
                return
            def validate(drafts):
                # Preserve exact cell identity at the encoder boundary. Composition
                # remains authoritative for ownership, overlapping edits and output.
                working = bytearray(data)
                definitions = {field["id"]: field for field in self.catalog.fields}
                for key, value in drafts.items():
                    field_id, axis, row, column = key
                    if field_id not in definitions:
                        raise FieldValidationError("Unknown configuration field", key)
                    try:
                        write_field(definitions[field_id], working, value, axis=axis, row=row, column=column)
                    except ValueError as error:
                        raise FieldValidationError(str(error), key) from error
                if drafts:
                    self._compose(preview=True, drafts=drafts)

            dialog = FieldDialog(fields, self.drafts, self, validate=validate)
            dialog.setWindowTitle(ui_language.tr("Configure") + " " + next(row["title"] for row in self.rows if row["id"] == group_id)
                                  if group_id is not None else ui_language.tr("All XDF settings"))
            if dialog.exec_() == QDialog.Accepted:
                self.drafts = dialog.edits
                pending_fields = {key[0] for key in self.drafts}
                for key, button in self.configure_buttons.items():
                    pending = any(key in self.field_owners.get(field, ()) for field in pending_fields)
                    ui_language.bind(button, "text", "Configure *" if pending else "Configure")
                ui_language.bind(self.settings, "text", "All XDF settings *" if self.drafts else "All XDF settings…")
                self.changed.emit()
            dialog.deleteLater()
            opener = self.configure_buttons.get(group_id) if group_id is not None else self.settings
            if opener is not None and opener.isEnabled():
                opener.setFocus(Qt.OtherFocusReason)
        except (ValueError, OSError) as error:
            QMessageBox.warning(self, ui_language.tr("Patch settings unavailable"), ui_language.operator_message(error))

    def build_output(self, *, temporary=False):
        if not self.has_changes() or not self.catalog:
            return
        try:
            result = self._compose()
            if result is None:
                return
            output, history = result
            changed = [(row["title"], action) for row in self.rows if (action := self.actions.get(row["id"]))]
            edits = [f"{action.capitalize()} {title}" for title, action in changed]
            if self.drafts:
                edits.append(f"Configured {len(self.drafts)} cells")
            summary = "; ".join(edits)
            title = changed[0][0] if len(changed) == 1 else "Patched"
            if changed and not self.drafts and all(action == "remove" for _, action in changed):
                title = "Rollback"
            lib, parent = self._library(), self.image
            self.window._patch_output(
                output, self.catalog.family, title, summary, source="Patched: " + summary,
                notes=self.catalog.title, temporary=temporary, original=parent,
                before_output=lambda: lib.save_receipt(output, history, parent=parent))
        except (ValueError, OSError, RuntimeError) as error:
            QMessageBox.warning(self, ui_language.tr("Patch build failed"), ui_language.operator_message(error))
