"""PyQt5 desktop interface for BimmerStein ECU Tool."""

from operator_text import OperatorText
import sys
import os
import json
import re
import hashlib
import tempfile
import threading
import datetime
import time
import traceback
import uuid
from decimal import Decimal
from dataclasses import replace
from html import escape
from pathlib import Path
from types import SimpleNamespace

from PyQt5.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QLabel, QPushButton, QComboBox, QTextEdit,
    QProgressBar, QFileDialog, QGroupBox, QGridLayout, QMessageBox, QTabWidget, QTabBar, QTableWidget,
    QTableWidgetItem, QHeaderView, QAbstractItemView, QStyledItemDelegate, QStyleOptionViewItem, QStyle, QStyleOptionGroupBox,
    QCheckBox, QRadioButton, QSpinBox, QDoubleSpinBox,
    QLineEdit, QInputDialog, QDialog, QScrollArea, QMenu, QSplitter, QStackedWidget, QSizePolicy, QFrame
)
from PyQt5.QtCore import Qt, QEvent, QEventLoop, QSignalBlocker, QThread, QObject, pyqtSignal, QTimer, QUrl, QCoreApplication, QSize, QSettings, QSaveFile, QIODevice
from PyQt5.QtGui import (
    QFont, QColor, QTextCursor, QTextLayout, QTextOption, QBrush, QDesktopServices, QIcon, QPalette,
    QGuiApplication,
)

from gui_controls import (
    ConfigComboBox, ConfigValueCombo, ConfigSpinBox, ConfigInputOutline as _PatchInputOutline,
    ElidedLabel as _ElidedLabel, fit_window_to_screen, scroll_editor_wheel,
    AdaptiveDialogActions, AdaptivePageScrollArea, ResponsiveRow, monospace_font, typed_confirmation, ConfigLineEdit,
    WrapCheckBox, WrapRadioButton, SECTION_STYLE,
    ConnectionHeaderLayout, DataPageLayout, install_header_caption_sizing, scrollable_confirmation,
)
import gui_language as ui_language
import app_updates
import gui_updates
from gui_image_output import EditedImageOutputMixin, SavedImageActions, timestamped_bin_name, write_bin

from ms41 import (
    FIRMWARE_COMPAT_CAL_ADDRS,
    FIRMWARE_COMPAT_PROGRAM_ADDRS,
    MS41ECU,
    SS1V2_PROG_SIG,
    SS1V2_PROG_SIG_ADDR,
)
from ds2 import (
    DS2Interface, DS2Error, LegacyWriteRecovery, LegacyWriteRecoveryRequired,
    open_identified, resume_legacy_recovery,
)
from checksum import verify_checksum, correct_checksums, correct_verified_checksums
import ms42_ms43
import ms42_ms43_image
from gui_ms42_ms43 import MS42MS43Desktop
from gui_xdf_patches import ExternalPatchesPanel
from ms42_ms43_resident import PROFILES as MS42_MS43_RAM_PROFILES, selected_profile
from dtc import (format_dtc_table, DS2DTCRecord,
                 read_ms41_fault_memory)
from vehicle_diagnostics import (
    FAULT_PROFILES,
    MODULE_PROFILES,
    PROFILE_BY_FAULT_KEY,
    ModuleFault,
    clear_module_faults,
    read_module_faults,
    scan_modules,
)
from vehicle_coding import (
    ModuleCodingState,
    read_module_coding,
    write_module_coding,
)
from vehicle_coding_profiles import TARGET_BY_KEY, targets_for_chassis
import ecu_info
from live_data import (
    LiveDataPoller, RoughnessPoller, LIMITER_CHANNEL_IDS, logger_ecu_id, selection_catalog, read_adaptations,
    roughness_supported,
)
from logger_definition import MS413_PROFILE_STATUS_IDS
from rom_analyzer import analyze as analyze_rom
from backup_manager import BackupIndexError, BackupManager, BACKUP_DIR
import bin_compare
from eeprom_editor import EepromEditorDialog as EepromManagerDialog
from support_bundle import (
    create_support_bundle as _create_support_bundle,
    latest_file as _latest_file,
    ms42_ms43_journals,
)
from port_owner import PortOwner, PortBusyError
import patch_service
import identity
import ds2_fast_read
import ds2_native_fast_service
import transfer_rates
from ds2_write_authorization import AUTHORIZATION_STATE_ADDRESS
import softbsl_service
import actuator_tests
import softbsl_install
import bsl_service
import ch341a_eeprom_service
import transmission_conversion
from transmission_swap_journal import SwapOperationJournal
from engines.softbsl import eeprom_ram
from engines.softbsl.softbsl_host import live_persistent_door_version, persistent_door_candidates
from app_paths import install_root, mutable_path
from definition_registry import (
    DefinitionConflictError,
    DefinitionRegistry,
    DefinitionRegistryError,
)

APP_ICON_PATH = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "assets", "bimmerstein_ecu_tool.png")
IDENTITY_BACKUP_SOURCE = "Identity / EWS"
IDENTITY_RECOVERY_DIR = os.path.join(BACKUP_DIR, "recovery")
EEPROM_BACKUP_DIR = os.path.join(BACKUP_DIR, "eeprom")
LOG_DIR = str(mutable_path("logs"))
VERIFY_OFF_MESSAGE = (
    "Read-back verification skipped (Verify off). ECU-side finalization completed."
)
CODING_EXPERIMENTAL_NOTICE = (
    "Vehicle coding and transmission conversions are HIGHLY EXPERIMENTAL. "
    "Use is not recommended until further testing is completed."
)
CONNECT_TIMEOUT_S = 30.0
LOW_BATTERY_WARNING_V = ecu_info.LOW_BATTERY_WARNING_V
MAIN_WINDOW_WIDTH = 980
MAIN_WINDOW_PREFERRED_HEIGHT = 740
MAIN_CANVAS_MIN_HEIGHT = 540
_SOFTBSL_PATCH_VERSIONS = ("MS41.0", "MS41.1", "MS41.2", "MS41.3")


def _release_build_info():
    """Return compact label, log summary, and About text from packaged metadata."""
    metadata = {}
    try:
        with open(
                os.path.join(install_root(), "RELEASE-METADATA.json"),
                "r", encoding="utf-8-sig") as stream:
            loaded = json.load(stream)
        if isinstance(loaded, dict):
            metadata = loaded
    except (OSError, ValueError):
        pass

    product = str(metadata.get("product") or "BimmerStein ECU Tool").strip()
    developer = str(metadata.get("developer") or "CAATZ").strip()
    repository = str(
        metadata.get("repository")
        or "https://github.com/CAATZ/BimmerStein-ECU-Tool"
    ).strip()
    version = str(
        metadata.get("version")
        or os.environ.get("BIMMERSTEIN_VERSION")
        or "Version unavailable"
    ).strip()
    backend = str(metadata.get("build_backend") or "source").strip()
    commit = str(metadata.get("source_commit") or "").strip()
    dirty = metadata.get("source_dirty")
    built_at = str(metadata.get("built_at_utc") or "").strip()

    version_parts = version.rsplit("b", 1)
    display_version = (
        f"Beta {version_parts[1]}"
        if len(version_parts) == 2 and version_parts[1].isdigit()
        else version
    )
    source_label = commit[:7]
    if source_label and dirty is True:
        source_label += "+dirty"
    label = " · ".join(filter(None, (display_version, source_label))) + "  ⓘ"

    summary_parts = [version, backend]
    if commit:
        summary_parts.append(commit + ("+dirty" if dirty is True else ""))
    if built_at:
        summary_parts.append(built_at)

    details = [
        product,
        f"Developer: {developer}",
        f"Repository: {repository}",
        f"Version: {version}",
        f"Build backend: {backend}",
    ]
    if commit:
        source = commit
        if dirty is True:
            source += " (dirty source tree)"
        elif dirty is False:
            source += " (clean source tree)"
        details.append(f"Source commit: {source}")
    if built_at:
        details.append(f"Built (UTC): {built_at}")
    if metadata.get("platform"):
        details.append(f"Platform: {metadata['platform']}")
    if metadata.get("project_license"):
        details.append(f"License: {metadata['project_license']}")
    if not metadata:
        details.append("Release metadata: not available")
    return label, " / ".join(summary_parts), "\n".join(details)


def configure_high_dpi():
    """Set one DPI policy before QApplication is constructed."""
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
        except (AttributeError, OSError):
            pass
    QCoreApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)
    QCoreApplication.setAttribute(Qt.AA_UseHighDpiPixmaps, True)
    QGuiApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)


configure_high_dpi()


class _MainScrollArea(QScrollArea):
    def resizeEvent(self, event):
        super().resizeEvent(event)
        canvas = self.widget()
        if canvas is not None:
            viewport = self.viewport().size()
            canvas.resize(max(canvas.minimumSizeHint().width(), viewport.width()),
                          max(MAIN_CANVAS_MIN_HEIGHT, viewport.height()))


class _PatchListScroll(QScrollArea):
    widthChanged = pyqtSignal()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.widthChanged.emit()


class _PatchControlRow(ResponsiveRow):
    """Align metadata and native actions on the same center within a grid row."""

    def setGeometry(self, rect):
        extra = max(0, rect.height() - self.heightForWidth(rect.width()))
        super().setGeometry(rect.adjusted(0, extra // 2, 0, -(extra - extra // 2)))


class _PatchColumns(QGridLayout):
    """Keep the metadata aligned across rows and wrap it below the title on narrow lists."""

    def __init__(self):
        super().__init__()
        self.setContentsMargins(0, 0, 0, 0)
        self.setHorizontalSpacing(8)
        self.setVerticalSpacing(2)
        self.setColumnStretch(0, 1)
        self.metadata = _PatchControlRow()
        self.actions = _PatchControlRow()
        self.metadata.setSpacing(8)
        self.actions.setSpacing(8)
        self._compact = None
        self._actions_below = False
        self.set_compact(False)

    def set_compact(self, compact, actions_below=False):
        if self._compact == compact and self._actions_below == actions_below:
            return
        if self._compact is not None:
            self.removeItem(self.metadata)
            self.removeItem(self.actions)
        self._compact = compact
        self._actions_below = actions_below
        title = self.itemAtPosition(0, 0)
        if title is not None and title.widget() is not None:
            self.addWidget(title.widget(), 0, 0, 1, 3 if actions_below else 1)
        self.addLayout(self.actions, 2 if actions_below else 0, 0 if actions_below else 2,
                       1, 3 if actions_below else 1, Qt.AlignVCenter)
        if compact:
            self.addLayout(self.metadata, 1, 0, 1, 3)
        else:
            self.addLayout(self.metadata, 0, 1, Qt.AlignVCenter)


class _PanelSplitter(QSplitter):
    """Native resizing with independent, persistent panel sizes."""

    def __init__(self, name, orientation, sizes):
        super().__init__(orientation)
        self.setObjectName(name)
        self._defaults = sizes
        self._restored = False
        self.setChildrenCollapsible(False)
        self.setHandleWidth(6)
        self.setStyleSheet("QSplitter::handle { background:#353535; }"
                           "QSplitter::handle:hover { background:#52789a; }")
        self.splitterMoved.connect(self._save_sizes)

    def createHandle(self):
        handle = super().createHandle()
        ui_language.bind(handle, "toolTip", "Drag the divider to resize panels. Use Reset Layout to restore defaults.")
        return handle

    def _settings(self):
        return QSettings("BimmerStein", "ECU Tool")

    def _save_sizes(self, *_):
        self._settings().setValue("layout/" + self.objectName(), self.saveState())

    def showEvent(self, event):
        super().showEvent(event)
        if not self._restored:
            self._restored = True
            state = self._settings().value("layout/" + self.objectName())
            if state is None or not self.restoreState(state):
                self.setSizes(self._defaults)

    def reset_sizes(self):
        self._settings().remove("layout/" + self.objectName())
        self.setSizes(self._defaults)


class _CompactTextEdit(QTextEdit):
    def sizeHint(self):
        size = super().sizeHint()
        size.setHeight(max(80, self.minimumHeight()))
        return size


class _CompactTableWidget(QTableWidget):
    def sizeHint(self):
        size = super().sizeHint()
        size.setHeight(max(120, self.minimumHeight()))
        return size


class _BinFilenameDelegate(QStyledItemDelegate):
    def initStyleOption(self, option, index):
        super().initStyleOption(option, index)
        option.features &= ~QStyleOptionViewItem.WrapText
        option.textElideMode = Qt.ElideMiddle


class _CompactTabs(QTabWidget):
    def addTab(self, page, title):
        # Each screen owns its section and control spacing. Keep scrolling as a
        # fallback without silently compressing its nested layouts.
        if not (page.findChildren(QScrollArea, options=Qt.FindDirectChildrenOnly)
                or page.findChildren(QTabWidget, options=Qt.FindDirectChildrenOnly)):
            scroll = AdaptivePageScrollArea()
            scroll.setFrameShape(QScrollArea.NoFrame)
            scroll.setWidget(page)
            page = scroll
        return super().addTab(page, title)

    def minimumSizeHint(self):
        return QSize(200, 160)


class MS41WriteNotStarted(RuntimeError):
    """The write stopped before the ECU received any erase or program command."""


class StockWriteNotStarted(MS41WriteNotStarted):
    """A stock DS2 write was stopped before any erase/program command."""


class _PatchSettingsDialog(QDialog):
    def accept(self):
        if self.validate_changes():
            super().accept()

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == event.LanguageChange and hasattr(self, "refresh_feedback"):
            self.refresh_metrics()
            self.refresh_feedback()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "refresh_actions"):
            self.refresh_actions()


class _PatchFeedbackLabel(QLabel):
    """Let layouts measure wrapped hints at their current available width."""

    def setText(self, text):
        super().setText(text)
        self.updateGeometry()


_PATCH_PARAMETER_SECTIONS = {
    "CUTSW": (
        ("limiter", "Limiter", ("CUTSW", "CUTRPM", "CUT_HYST", "CUT_MAX_ECT")),
        ("progressive", "Progressive cut", ("CUT_PROGRESSIVE_RANGE", "CUT_PROGRESSIVE_MAX")),
        ("timing_fuel", "Timing and fuel", ("CUT_MODE", "CUT_REL", "CUT_IGN_ANGLE", "CUT_TRANSITION",
                                            "CUT_RETARD_RANGE", "CUT_FUEL_PCT", "CUT_IPW")),
    ),
    "LC_SW": (
        ("activation", "Activation", ("LC_SW", "LC_CLUTCHPOL", "LC_RELEASE", "LC_ARMSPEED", "LC_MAXSPEED", "LC_MINTPS")),
        ("cut_strategy", "Cut strategy", ("LC_CUTTYPE", "LC_MAXRPM")),
        ("fuel_cut", "Fuel-cut settings", ("LC_HARDRPM", "LC_FUEL_HYST_B", "LC_FUEL_HYST_A",
                                          "LC_FUEL_MODE", "LC_FUEL_REL", "LC_IGN_ANGLE")),
        ("ignition_cut", "Ignition-cut settings", ("LC_HYST", "LC_MAX_ECT", "LC_PROGRESSIVE_RANGE", "LC_PROGRESSIVE_MAX",
                                                  "LC_MODE", "LC_REL", "LC_CUT_IGN_ANGLE", "LC_TRANSITION",
                                                  "LC_RETARD_RANGE", "LC_FUEL_PCT", "LC_IPW")),
    ),
}


class _PatchSettingsBody(QWidget):
    """Size each complete form row from current text and viewport dimensions.

    Qt 5's nested form height-for-width calculation can retain obsolete hint
    heights. Keep the native controls/layouts, but measure their wrapped text
    at the actual field width before assigning the row's height.
    """

    def __init__(self):
        super().__init__()
        self.form = QVBoxLayout(self)
        self.form.setAlignment(Qt.AlignTop)
        self.form.setSpacing(16)
        self.entries = []
        self.sections = []
        self.row_layout = self.form
        self.control_height = 28

    def add_section(self, key, title):
        self.row_layout = self.form
        if key is None:
            return
        self.form.setSpacing(12)
        section = QFrame(self)
        section.setObjectName("patch_section_" + key)
        # Match the app's section chrome while allowing long titles to wrap.
        section.setStyleSheet(
            "QFrame#patch_section_" + key + " { border:1px solid #444; border-radius:4px; }")
        layout = QVBoxLayout(section)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(8)
        heading = ui_language.caption(QLabel(title))
        heading.setObjectName("patch_group_" + key)
        heading.setWordWrap(True)
        heading.setStyleSheet("color:#d4d4d4; font-weight:600;")
        layout.addWidget(heading)
        rows = QVBoxLayout()
        rows.setContentsMargins(0, 0, 0, 0)
        rows.setSpacing(12)
        layout.addLayout(rows)
        self.form.addWidget(section)
        self.sections.append((section, heading))
        self.row_layout = rows

    def add_row(self, label, field, editor):
        row = QWidget(self)
        grid = QGridLayout(row)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(4)
        grid.addWidget(label, 0, 0)
        grid.addWidget(field, 0, 1)
        self.entries.append((row, label, field, editor))
        self.row_layout.addWidget(row)
        return row

    def minimumSizeHint(self):
        return QSize(0, self.form.minimumSize().height())

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.reflow()

    def reflow(self, width=None):
        if not self.entries:
            return
        margins = self.form.contentsMargins()
        available = max(1, (self.width() if width is None else width) - margins.left() - margins.right())
        # Frame contents and layout margins both consume section width.
        # Use one inner width for every row to retain the shared columns.
        insets = [section.contentsMargins().left() + section.contentsMargins().right()
                  + section.layout().contentsMargins().left() + section.layout().contentsMargins().right()
                  for section, _heading in self.sections]
        inner_width = max(1, available - max(insets, default=0))
        label_width = max(label.fontMetrics().horizontalAdvance(label.text()) for _row, label, _field, _editor in self.entries)
        field_minimum = max(editor.minimum_input_width() if isinstance(editor, _PatchNumberEditor)
                            else editor.minimumSizeHint().width()
                            for _row, _label, _field, editor in self.entries)
        stacked = inner_width < label_width + 12 + max(180, field_minimum)
        field_width = inner_width if stacked else inner_width - label_width - 12

        for section, heading in self.sections:
            heading.setFixedWidth(inner_width)
            heading.setMinimumHeight(0)
            heading.setMaximumHeight(16777215)
            heading.setFixedHeight(heading.heightForWidth(inner_width))
            section.layout().invalidate()

        def text_height(label):
            label.setMinimumHeight(0)
            label.setMaximumHeight(16777215)
            return max(0, label.heightForWidth(field_width))

        for row, label, field, editor in self.entries:
            grid = row.layout()
            grid.removeWidget(label)
            grid.removeWidget(field)
            grid.setColumnStretch(1, 0 if stacked else 1)
            label.setWordWrap(stacked)
            label.setFixedWidth(inner_width if stacked else label_width)
            label.setMinimumHeight(0)
            label.setMaximumHeight(16777215)
            label_height = max(self.control_height, label.heightForWidth(label.width())) if stacked else self.control_height
            label.setFixedHeight(label_height)
            field.setFixedWidth(field_width)
            height = (editor.reflow_controls(field_width, self.control_height)
                      if isinstance(editor, _PatchNumberEditor) else self.control_height)
            if isinstance(editor, _PatchNumberEditor) and not editor.context.isHidden():
                editor.context.setFixedHeight(text_height(editor.context))
                height += 4 + editor.context.height()
            editor.setFixedHeight(height)
            for index in range(1, field.layout().count()):
                hint = field.layout().itemAt(index).widget()
                if not hint.isHidden():
                    hint.setFixedHeight(text_height(hint))
                    height += 4 + hint.height()
            field.setFixedHeight(height)
            grid.addWidget(label, 0, 0, 1, 2 if stacked else 1, Qt.AlignTop)
            grid.addWidget(field, 1 if stacked else 0, 0 if stacked else 1, 1, 2 if stacked else 1, Qt.AlignTop)
            row.setFixedHeight(label_height + 4 + height if stacked else max(label_height, height))
        self.form.invalidate()
        self.updateGeometry()


class _PatchSpinBox(_PatchInputOutline, QSpinBox):
    pass


class _PatchDoubleSpinBox(_PatchInputOutline, QDoubleSpinBox):
    pass


class _PatchModeValue(_PatchInputOutline, QLineEdit):
    def setText(self, text):
        self.full_text = text
        super().setText(text)
        self.setAccessibleDescription(text)

    def fit_value(self, width, compact):
        full = getattr(self, "full_text", self.text())
        overflow = self.fontMetrics().horizontalAdvance(full) + 16 > width
        super().setText(compact if overflow else full)
        self.setCursorPosition(0)
        return overflow


class _PatchModeButton(QPushButton):
    """Wrap a native mode action without changing its logical caption."""

    def __init__(self, text):
        super().__init__(text)
        self._caption = text
        self.setAccessibleName(text)

    def setText(self, text):
        self._caption = text
        self.setAccessibleName(text)
        super().setText(text)

    def natural_width(self):
        super().setText(self._caption)
        return self.sizeHint().width()

    def fit_caption(self, width, minimum_height):
        natural = self.natural_width()
        if natural > width:
            padding = max(16, natural - self.fontMetrics().horizontalAdvance(self._caption))
            text = QTextLayout(self._caption, self.font())
            option = QTextOption()
            option.setWrapMode(QTextOption.WrapAtWordBoundaryOrAnywhere)
            text.setTextOption(option)
            lines = []
            text.beginLayout()
            while True:
                line = text.createLine()
                if not line.isValid():
                    break
                line.setLineWidth(max(1, width - padding))
                lines.append(self._caption[line.textStart():line.textStart() + line.textLength()].strip())
            text.endLayout()
            super().setText("\n".join(lines))
        self.setFixedWidth(width)
        self.setFixedHeight(max(minimum_height, self.sizeHint().height()))


class _PatchNumberEditor(QWidget):
    """A native numeric input with an explicit, lossless special mode."""

    def __init__(self, parameter):
        super().__init__()
        self.parameter = parameter
        self.setObjectName(parameter["id"] + "_editor")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        layout.setAlignment(Qt.AlignTop)
        controls = self.controls = QHBoxLayout()
        controls.setSpacing(12)
        decimals = int(parameter["decimals"])
        self.spin = _PatchDoubleSpinBox() if decimals else _PatchSpinBox()
        self.spin.installEventFilter(self)
        self.spin.setObjectName(parameter["id"])
        self.spin.setProperty("_localized_number", True)
        self.spin.setLocale(ui_language.numeric_locale())
        self.spin.setKeyboardTracking(False)
        if decimals:
            self.spin.setDecimals(decimals)
        number = float if decimals else int
        self.spin.setSingleStep(number(parameter["step"]))
        self.spin.setSuffix(" " + parameter["units"] if parameter["units"] else "")
        ui_language.bind(self.spin, "toolTip", parameter["description"])
        current = parameter["current"]
        default_custom = "0" if number(parameter["minimum"]) < 0 <= number(parameter["maximum"]) else parameter["minimum"]
        self.custom = current if not current.startswith("@") else default_custom
        self._restore_custom_value()
        self.input_stack = QStackedWidget()
        self.input_stack.addWidget(self.spin)
        controls.addWidget(self.input_stack, 1)
        self.mode_value = _PatchModeValue()
        self.mode_value.setReadOnly(True)
        self.mode_value.setFocusPolicy(Qt.NoFocus)
        self.mode_value.setStyleSheet("color:#aaa;")
        self.input_stack.addWidget(self.mode_value)
        self.mode_buttons = QWidget()
        mode_layout = QHBoxLayout(self.mode_buttons)
        mode_layout.setContentsMargins(0, 0, 0, 0)
        mode_layout.setSpacing(6)
        controls.addWidget(self.mode_buttons)
        self.modes = []
        options = list(parameter["specials"])
        if current.startswith("@raw:"):
            options.append({"value": current, "label": "Keep value",
                            "display_text": parameter["current_display"]})
        for option in options:
            button = ui_language.caption(_PatchModeButton("Legacy zero" if option["value"] == "@legacy_zero" else option["label"]))
            button.setObjectName(parameter["id"] + "_mode_" + option["value"].lstrip("@"))
            button.setCheckable(True)
            button.setAutoDefault(False)
            button.setStyleSheet(
                ("QPushButton{padding:0 8px;min-width:0;}" if len(options) > 1 else "")
                + "QPushButton:checked{background:#274563;}")
            ui_language.bind(button, "toolTip", option.get("display_text", option["label"]))
            self.modes.append((option, button))
            mode_layout.addWidget(button)
            button.toggled.connect(lambda checked, item=option: self._set_mode(item, checked))
        self.mode_buttons.setVisible(bool(options))
        layout.addLayout(controls)
        self.context = QLabel()
        self.context.setObjectName(parameter["id"] + "_context")
        self.context.setWordWrap(True)
        self.context.setStyleSheet("color:#aaa;")
        layout.addWidget(self.context)
        self.spin.lineEdit().textChanged.connect(self._refresh_context)
        self.spin.valueChanged.connect(self._refresh_context)
        for option, button in self.modes:
            if current == option["value"]:
                button.setChecked(True)
        self._refresh_context()

    def minimum_input_width(self):
        return max(self.spin.minimumSizeHint().width(),
                   self.mode_value.fontMetrics().horizontalAdvance(
                       getattr(self.mode_value, "full_text", self.mode_value.text())) + 16)

    def reflow_controls(self, width, control_height):
        mode_layout = self.mode_buttons.layout()
        widths = [button.natural_width() for _option, button in self.modes]
        modes_width = sum(widths) + max(0, len(widths) - 1) * mode_layout.spacing()
        stacked = bool(widths) and width < self.minimum_input_width() + 12 + modes_width
        self.controls.setDirection(QHBoxLayout.TopToBottom if stacked else QHBoxLayout.LeftToRight)
        self.controls.setSpacing(8 if stacked else 12)
        mode_width = width if stacked else modes_width
        modes_stacked = modes_width > mode_width and len(widths) > 1
        mode_layout.setDirection(QHBoxLayout.TopToBottom if modes_stacked else QHBoxLayout.LeftToRight)
        input_width = width if stacked or not widths else width - 12 - modes_width
        self.input_stack.setFixedWidth(input_width)
        if self.input_stack.currentWidget() is self.mode_value:
            selected = next((option for option, button in self.modes if button.isChecked()), None)
            if selected is not None:
                overflow = self.mode_value.fit_value(input_width, ui_language.tr(selected["label"]))
                self.context.setText(self.mode_value.full_text)
                self.context.setVisible(overflow)
        self.mode_buttons.setFixedWidth(mode_width)
        heights = []
        for (_option, button), natural in zip(self.modes, widths):
            button.fit_caption(mode_width if modes_stacked or len(widths) == 1 else natural, control_height)
            heights.append(button.height())
        modes_height = (sum(heights) + max(0, len(heights) - 1) * mode_layout.spacing()
                        if modes_stacked else max(heights, default=0))
        self.mode_buttons.setFixedHeight(modes_height)
        return control_height + 8 + modes_height if stacked else max(control_height, modes_height)

    def eventFilter(self, widget, event):
        if widget is self.spin and event.type() == event.Wheel:
            scroll_editor_wheel(widget, event)
            return True
        return super().eventFilter(widget, event)

    def _restore_custom_value(self):
        number = float if isinstance(self.spin, QDoubleSpinBox) else int
        value = number(self.custom)
        # Show legacy values exactly; shared validation requires explicit correction.
        self.spin.setRange(min(number(self.parameter["minimum"]), value),
                           max(number(self.parameter["maximum"]), value))
        self.spin.setValue(value)

    def _set_mode(self, option, checked):
        if checked:
            if self.spin.isEnabled():
                self.custom = self._canonical_input()
            for other, button in self.modes:
                if other != option:
                    button.blockSignals(True)
                    button.setChecked(False)
                    button.blockSignals(False)
            resolved = option.get("display_value")
            self.input_stack.setCurrentWidget(self.spin if resolved is not None else self.mode_value)
            mode_text = option.get("display_text", option["label"])
            ui_language.bind(self.mode_value, "text", "Soft cut + 96 RPM" if option["value"] == "@auto" else mode_text)
            self.mode_value.setCursorPosition(0)
            ui_language.bind(self.mode_value, "toolTip", mode_text)
            if resolved is not None:
                number = float if isinstance(self.spin, QDoubleSpinBox) else int
                # Native scalar FF can exceed the custom sentinel-reserved range.
                self.spin.setRange(min(number(self.parameter["minimum"]), number(resolved)),
                                   max(number(self.parameter["maximum"]), number(resolved)))
                self.spin.setValue(number(resolved))
            self.spin.setEnabled(False)
        else:
            self.input_stack.setCurrentWidget(self.spin)
            self.spin.setEnabled(True)
            self._restore_custom_value()
        self._refresh_context()

    def input_value(self):
        for option, button in self.modes:
            if button.isChecked():
                return option["value"]
        return self._canonical_input()

    def _canonical_input(self):
        return self.spin.cleanText().strip().replace(self.spin.locale().decimalPoint(), ".")

    def _refresh_context(self, *_):
        for option, button in self.modes:
            if button.isChecked():
                self.context.setText(option.get("display_text", option["label"]))
                self.context.setVisible(False)
                return
        try:
            value = self.input_value()
            rounded = patch_service.normalize_parameter_value(self.parameter, value)
            self.context.setText(ui_language.tr("Will use {0} {1}", rounded, self.parameter["units"]).strip())
            self.context.setVisible(Decimal(value) != Decimal(rounded))
        except patch_service.PatchError as error:
            self.context.setText(ui_language.operator_message(error))
            self.context.setVisible(True)


def configure_application(app):
    """Apply the shared application identity and dark Fusion theme."""
    app.setApplicationName("BimmerStein ECU Tool")
    if os.path.exists(APP_ICON_PATH):
        app.setWindowIcon(QIcon(APP_ICON_PATH))

    app.setStyle("Fusion")
    font = app.font()
    font.setFamily("Segoe UI")
    font.setPointSize(9)
    app.setFont(font)
    dark = QPalette()
    dark.setColor(QPalette.Window,          QColor("#2b2b2b"))
    dark.setColor(QPalette.WindowText,      QColor("#d4d4d4"))
    dark.setColor(QPalette.Base,            QColor("#1e1e1e"))
    dark.setColor(QPalette.AlternateBase,   QColor("#2a2a2a"))
    dark.setColor(QPalette.Text,            QColor("#d4d4d4"))
    dark.setColor(QPalette.Button,          QColor("#3a3a3a"))
    dark.setColor(QPalette.ButtonText,      QColor("#d4d4d4"))
    dark.setColor(QPalette.Highlight,       QColor("#2a6099"))
    dark.setColor(QPalette.HighlightedText, QColor("#ffffff"))
    dark.setColor(QPalette.ToolTipBase,     QColor("#1e1e1e"))
    dark.setColor(QPalette.ToolTipText,     QColor("#d4d4d4"))
    dark.setColor(QPalette.Link,            QColor("#7ec8e3"))

    # Fusion derives disabled colors from the active palette. Set them
    # explicitly so disabled controls remain legible on the dark background.
    dark.setColor(QPalette.Disabled, QPalette.Window,     QColor("#2b2b2b"))
    dark.setColor(QPalette.Disabled, QPalette.Base,       QColor("#252525"))
    dark.setColor(QPalette.Disabled, QPalette.Button,     QColor("#333333"))
    dark.setColor(QPalette.Disabled, QPalette.Text,       QColor("#888888"))
    dark.setColor(QPalette.Disabled, QPalette.ButtonText, QColor("#888888"))
    dark.setColor(QPalette.Disabled, QPalette.WindowText, QColor("#888888"))
    app.setPalette(dark)


def install_exception_handler():
    """Log uncaught GUI-thread exceptions and show a concise release dialog."""
    def _handle(exception_type, exception, exception_traceback):
        if issubclass(exception_type, KeyboardInterrupt):
            sys.__excepthook__(exception_type, exception, exception_traceback)
            return

        timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        path = os.path.join(LOG_DIR, f"crash_{timestamp}.txt")
        saved = False
        try:
            os.makedirs(LOG_DIR, exist_ok=True)
            with open(path, "w", encoding="utf-8") as crash_log:
                crash_log.write("BimmerStein ECU Tool — Unexpected error\n")
                crash_log.write(
                    f"Time: {datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n\n"
                )
                traceback.print_exception(
                    exception_type,
                    exception,
                    exception_traceback,
                    file=crash_log,
                )
            saved = True
        except Exception:
            sys.__excepthook__(exception_type, exception, exception_traceback)

        detail = f"\n\nTechnical details were saved to:\n{path}" if saved else ""
        QMessageBox.critical(
            None,
            ui_language.tr("Unexpected Application Error"),
            ui_language.tr("BimmerStein ECU Tool encountered an unexpected error. "
            "The active operation was stopped." + detail),
        )

    sys.excepthook = _handle

# Shared QGroupBox chrome used by every tab's section boxes, so titles/borders/fonts
# stay identical across tabs instead of drifting per hand-copied literal.
_SECTION_GB = SECTION_STYLE

_ANALYZER_TABLE_STYLE = """
    QTableWidget { background:#1e1e1e; color:#d4d4d4;
                   gridline-color:#333; border:1px solid #444; }
    QTableWidget::item:alternate { background:#252525; }
    QTableWidget::item:selected { background:#2a6099; color:#fff; }
    QHeaderView::section { background:#2a2a2a; color:#aaa;
                           border:1px solid #444; padding:4px; font-weight:bold; }
    QTableWidget QTableCornerButton::section { background:#2a2a2a; border:1px solid #444; }
"""


def _create_analyzer_table() -> QTableWidget:
    table = _CompactTableWidget(0, 4)
    ui_language.headers(table, ["Category", "Parameter", "Value", "Unit / Info"])
    table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
    table.horizontalHeader().setDefaultSectionSize(110)
    table.setEditTriggers(QAbstractItemView.NoEditTriggers)
    table.setSelectionBehavior(QAbstractItemView.SelectRows)
    table.setAlternatingRowColors(True)
    table.setStyleSheet(_ANALYZER_TABLE_STYLE)
    table.setFont(monospace_font(table))
    table.verticalHeader().setVisible(False)
    return table


def _filter_analyzer_params(params, filter_text: str, scalars_only: bool):
    filter_text = filter_text.strip().lower()
    rows = []
    for category, name, value, unit in params:
        is_map = unit.startswith("0x") or "map" in unit.lower()
        if scalars_only and is_map:
            continue
        if filter_text and filter_text not in name.lower() and filter_text not in category.lower():
            continue
        rows.append((category, name, value, unit))
    return rows


def _analyzer_checksum_detail(line):
    """Translate the analyzer's own status lines, keeping reported bytes and addresses verbatim."""
    if ui_language.language() == "en":
        return line
    section, _, detail = line.partition(":")
    section, detail = section.strip(), detail.strip()
    if section in ("Boot-sector", "Program"):
        match = re.fullmatch(r"stored (0x[0-9A-F]+) / calc (0x[0-9A-F]+)  (.+)", detail)
        if match:
            template = ("Boot sector: stored {0} / calculated {1}  {2}" if section == "Boot-sector"
                        else "Program checksum: stored {0} / calculated {1}  {2}")
            return ui_language.tr(template, match[1], match[2], ui_language.tr(match[3]))
    if section == "Calibration":
        count = detail.partition(" checksums OK")
        if count[1]:
            return ui_language.tr("Calibration: {0} checksums OK", count[0])
    if section == "Verify switch" and " [" in detail:
        state, address = detail.split(" ", 1)
        return ui_language.tr("Verification switch: {0} {1}", ui_language.tr(state), address)
    if section in ("Boot CRC16", "Program CRC16", "Program monitor", "Calibration CRC16", "Calibration monitor"):
        if detail.startswith("unavailable (") and detail.endswith(")"):
            detail = ui_language.tr("Unavailable: {0}", ui_language.operator_message(detail[13:-1]))
        else:
            detail = ui_language.tr(detail)
        return ui_language.tr("{0}: {1}", ui_language.tr(section), detail)
    return ui_language.operator_message(line)


def _populate_analyzer_table(table: QTableWidget, rows) -> None:
    sorting_enabled = table.isSortingEnabled()
    table.setSortingEnabled(False)
    table.setRowCount(0)
    for category, name, value, unit in rows:
        row = table.rowCount()
        table.insertRow(row)
        category_item = QTableWidgetItem(category)
        category_item.setForeground(QBrush(QColor("#aaa")))
        name_item = QTableWidgetItem(name)
        name_item.setForeground(QBrush(QColor("#d4d4d4")))
        value_item = QTableWidgetItem(value)
        value_item.setForeground(QBrush(QColor("#7ec8e3")))
        value_item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
        unit_item = QTableWidgetItem(unit)
        unit_item.setForeground(QBrush(QColor("#aaa")))
        table.setItem(row, 0, category_item)
        table.setItem(row, 1, name_item)
        table.setItem(row, 2, value_item)
        table.setItem(row, 3, unit_item)
    table.setSortingEnabled(sorting_enabled)


class _TitleClearanceGroup(QGroupBox):
    """Keep native section titles above their content at the active font size."""

    def __init__(self, title):
        super().__init__(title)
        self._title_base_margins = None
        self._title_timer = QTimer(self)
        self._title_timer.setSingleShot(True)
        self._title_timer.timeout.connect(self._fit_title_clearance)

    def _fit_title_clearance(self):
        layout = self.layout()
        if layout is None:
            return
        if self._title_base_margins is None:
            self._title_base_margins = layout.contentsMargins()
        base = self._title_base_margins
        option = QStyleOptionGroupBox()
        self.initStyleOption(option)
        title = self.style().subControlRect(QStyle.CC_GroupBox, option, QStyle.SC_GroupBoxLabel, self)
        top = max(base.top(), title.bottom() + 5 - self.contentsRect().top())
        if layout.contentsMargins().top() != top:
            layout.setContentsMargins(base.left(), top, base.right(), base.bottom())
            self.updateGeometry()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._title_timer.start(0)

    def showEvent(self, event):
        super().showEvent(event)
        self._title_timer.start(0)

    def changeEvent(self, event):
        super().changeEvent(event)
        if hasattr(self, "_title_timer") and event.type() in (QEvent.FontChange, QEvent.StyleChange, QEvent.LanguageChange):
            self._title_timer.start(0)


class _AnalyzerDetailText(QTextEdit):
    """Fit short read-only detail, retaining internal scrolling for long reports."""

    def __init__(self, maximum_lines):
        super().__init__()
        self.maximum_lines = maximum_lines
        self.setReadOnly(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self._height_timer = QTimer(self)
        self._height_timer.setSingleShot(True)
        self._height_timer.timeout.connect(self._fit_text)
        self.document().contentsChanged.connect(lambda: self._height_timer.start(0))

    def _fit_text(self):
        chrome = max(2 * self.frameWidth(), self.height() - self.viewport().height())
        margin = int(self.document().documentMargin() * 2)
        line = self.fontMetrics().lineSpacing()
        needed = int(self.document().documentLayout().documentSize().height() + .999) + chrome
        height = max(line + margin + chrome, min(needed, line * self.maximum_lines + margin + chrome))
        if height != self.height():
            self.setFixedHeight(height)
            self.updateGeometry()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._height_timer.start(0)

    def changeEvent(self, event):
        super().changeEvent(event)
        if hasattr(self, "_height_timer"):
            self._height_timer.start(0)


class AnalyzerParametersWindow(QDialog):
    """Modeless, synchronized view of the current ROM Analyzer parameters."""

    closed = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        ui_language.bind(self, "windowTitle", "ROM Analyzer Parameters")
        self.setModal(False)
        self.setAttribute(Qt.WA_DeleteOnClose, True)
        fit_window_to_screen(self, 1100, 680)
        self._params = []
        self._counts = (0, 0)

        layout = QVBoxLayout(self)
        layout.setSpacing(12)
        self.context_label = ui_language.caption(QLabel("No ROM is loaded."))
        self.context_label.setWordWrap(True)
        self.context_label.setStyleSheet("color:#aaa; padding:2px;")
        layout.addWidget(self.context_label)

        filter_row = ResponsiveRow()
        search_group = QHBoxLayout()
        search_group.setSpacing(8)
        search_group.addWidget(ui_language.caption(QLabel("Filter:")))
        self.filter_edit = QLineEdit()
        ui_language.bind(self.filter_edit, "placeholderText", "type to filter by name or category...")
        self.filter_edit.textChanged.connect(self._apply_filter)
        search_group.addWidget(self.filter_edit, 1)
        filter_row.addLayout(search_group, 1)
        count_group = ResponsiveRow()
        self.scalars_only = ui_language.caption(QCheckBox("Scalars only"))
        self.scalars_only.stateChanged.connect(self._apply_filter)
        count_group.addWidget(self.scalars_only)
        self.count_label = QLabel("")
        self.count_label.setStyleSheet("color:#aaa;")
        count_group.addWidget(self.count_label)
        filter_row.addLayout(count_group)
        layout.addLayout(filter_row)

        self.table = _create_analyzer_table()
        self.table.setColumnWidth(0, 180)
        self.table.setColumnWidth(2, 120)
        self.table.setColumnWidth(3, 140)
        self.table.setSortingEnabled(True)
        install_header_caption_sizing(self.table)
        layout.addWidget(self.table, 1)

        close_button = ui_language.caption(QPushButton("Close"))
        close_button.clicked.connect(self.close)
        layout.addWidget(AdaptiveDialogActions([close_button]))

    def set_analysis(self, params, counts, source_name: str, definition_name: str) -> None:
        self._params = list(params)
        self._counts = counts
        ui_language.bind(self.context_label, "text", 'File: {0}    |    Definition: {1}', source_name or 'Loaded data', definition_name or 'None selected')
        self._apply_filter()

    def _apply_filter(self):
        rows = _filter_analyzer_params(
            self._params,
            self.filter_edit.text(),
            self.scalars_only.isChecked(),
        )
        _populate_analyzer_table(self.table, rows)
        scalar_count, map_count = self._counts
        ui_language.bind(self.count_label, "text", 'showing {0} of {1}  ({2} scalars, {3} maps)', len(rows), len(self._params), scalar_count, map_count)

    def closeEvent(self, event):
        self.closed.emit()
        super().closeEvent(event)


# ---------------------------------------------------------------------------
# Worker thread
# ---------------------------------------------------------------------------

class WorkerThread(QThread):
    log_signal      = pyqtSignal(object, str)    # canonical text with optional translation fields, level
    progress_signal = pyqtSignal(int, int, str)
    rate_signal     = pyqtSignal(int, str)
    done_signal     = pyqtSignal(bool, object) # (success, result_or_exception)

    def __init__(self, task_fn, parent=None):
        super().__init__(parent)
        self.task_fn = task_fn

    def run(self):
        try:
            result = self.task_fn(
                log_fn      = lambda msg, lvl="info": self.log_signal.emit(msg, lvl),
                progress_fn = lambda d, t, label="": self.progress_signal.emit(d, t, label),
            )
            self.done_signal.emit(True, result)
        except Exception as e:
            # Preserve typed recovery exceptions across the worker boundary.
            # Ordinary failures are still rendered with str() by the GUI.
            self.done_signal.emit(False, e)


class _ConnectWorker(QObject):
    """Only ordinary read-only Connect may outlive the window in a stuck driver."""
    log_signal = pyqtSignal(object, str)
    progress_signal = pyqtSignal(int, int, str)
    done_signal = pyqtSignal(bool, object)
    cleanup_signal = pyqtSignal(object)

    def __init__(self, task_fn):
        super().__init__()
        self.task_fn = task_fn
        self._thread = threading.Thread(target=self.run, daemon=True)

    run = WorkerThread.run

    def start(self):
        self._thread.start()

    def isRunning(self):
        return self._thread.is_alive()

    def discard_result(self, result):
        def close():
            try:
                result[0].close()
            except Exception as error:
                self.cleanup_signal.emit(error)
            else:
                self.cleanup_signal.emit(None)
        threading.Thread(target=close, daemon=True).start()


class _GuiPrompt(QObject):
    """A blocking prompt usable from a worker thread. The soft-BSL class calls
    prompt(msg) at each physical step (key-cycle / A17 flip); this shows a modal
    on the MAIN thread (via a queued signal) and blocks the worker until the
    operator dismisses it. Bank writes require an explicit Continue."""
    _ask = pyqtSignal(str)
    _retry = pyqtSignal(str)
    _phase1_reentry = pyqtSignal(str, str)

    def __init__(self, parent, *, require_continue=False):
        super().__init__(parent)
        self._widget = parent
        self._evt = threading.Event()
        self._require_continue = require_continue
        self._accepted = False
        self._retry_answer = False
        self._ask.connect(self._show)          # queued → runs on the main thread
        self._retry.connect(self._show_retry)  # queued → runs on the main thread
        self._phase1_reentry.connect(self._show_phase1_reentry)

    def _show(self, msg):
        try:
            self._show_message(msg)
        finally:
            self._evt.set()

    def _show_message(self, msg):
        text = str(msg).strip()
        lowered = text.lower()
        if self._require_continue or "a17" in lowered or "bank switch" in lowered:
            title = "Bank Switch Required"
        elif "key-cycle" in lowered or "ignition" in lowered:
            title = "Ignition Cycle Required"
        else:
            title = "Soft-BSL Action Required"
        if title == "Bank Switch Required":
            body = ui_language.operator_message(text)
            if getattr(self._widget, "_task_busy", False):
                self._widget.progress_label.setText(ui_language.tr("Waiting:") + " " + body.splitlines()[0])
                self._widget._log(text.splitlines()[0])
            box = QMessageBox(QMessageBox.Information, ui_language.tr(title), body, parent=self._widget)
            box.setTextFormat(Qt.PlainText)
            if self._require_continue:
                proceed = box.addButton(QMessageBox.Ok)
                proceed.setText(ui_language.tr("Continue"))
                stop = box.addButton(QMessageBox.Cancel)
                stop.setText(ui_language.tr("Stop"))
                box.setDefaultButton(stop)
                box.setEscapeButton(stop)
                self._accepted = box.exec_() == QMessageBox.Ok and box.clickedButton() is proceed
            else:
                box.addButton(ui_language.tr("Continue"), QMessageBox.AcceptRole)
                box.exec_()
        else:
            QMessageBox.information(self._widget, ui_language.tr(title), ui_language.tr(text))

    def _show_retry(self, msg):
        answer = QMessageBox.warning(
            self._widget,
            ui_language.tr("ECU Not Ready After Ignition Cycle"),
            ui_language.tr(str(msg).strip()),
            QMessageBox.Retry | QMessageBox.Cancel,
            QMessageBox.Retry,
        )
        self._retry_answer = answer == QMessageBox.Retry
        self._evt.set()

    def _show_phase1_reentry(self, port, msg):
        """Release COM for an ignition cycle, then offer one explicit retry."""
        self._retry_answer = False
        try:
            self._widget._prepare_softbsl_phase1_reentry_prompt(str(port))
            answer = QMessageBox.warning(
                self._widget,
                ui_language.tr("Soft-BSL Installation Needs an Ignition Cycle"),
                ui_language.tr(str(msg).strip()),
                QMessageBox.Retry | QMessageBox.Cancel,
                QMessageBox.Cancel,
            )
            if answer == QMessageBox.Retry:
                self._retry_answer = bool(
                    self._widget._reacquire_softbsl_port_after_phase1_reentry(
                        str(port)
                    )
                )
        finally:
            self._evt.set()

    def __call__(self, msg=""):
        self._accepted = False
        self._evt.clear()
        self._ask.emit(str(msg))
        self._evt.wait()                        # worker blocks until the modal is dismissed
        if self._require_continue and not self._accepted:
            raise PermissionError("Bank switch cancelled.")
        return ""

    def retry_cancel(self, msg=""):
        """Ask whether a failed physical-step verification should be retried."""
        self._retry_answer = False
        self._evt.clear()
        self._retry.emit(str(msg))
        self._evt.wait()
        return self._retry_answer

    def phase1_reentry_retry_cancel(self, port, msg=""):
        """Run the install-only marker recovery prompt on the Qt main thread."""
        self._retry_answer = False
        self._evt.clear()
        self._phase1_reentry.emit(str(port), str(msg))
        self._evt.wait()
        return self._retry_answer


class _GuiConfirm(QObject):
    """Blocking confirmation callable from a worker thread."""
    _ask = pyqtSignal(str)

    def __init__(self, parent, title="Reinstall Soft-BSL?", typed_phrase=None):
        super().__init__(parent)
        self._widget = parent
        self._title = str(title)
        self._typed_phrase = str(typed_phrase) if typed_phrase else None
        self._evt = threading.Event()
        self._accepted = False
        self._ask.connect(self._show)

    def _show(self, msg):
        if self._typed_phrase:
            self._accepted = typed_confirmation(
                self._widget, self._title, str(msg).strip(), self._typed_phrase)
        else:
            self._accepted = (
                QMessageBox.question(
                    self._widget, ui_language.tr(self._title), ui_language.tr(str(msg)),
                    QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
                == QMessageBox.Yes
            )
        self._evt.set()

    def __call__(self, msg=""):
        self._accepted = False
        self._evt.clear()
        self._ask.emit(str(msg))
        self._evt.wait()
        return self._accepted


# ---------------------------------------------------------------------------
# Colour helpers
# ---------------------------------------------------------------------------

STATUS_COLOURS = {
    "Active":             QColor("#f47171"),
    "Confirmed":          QColor("#e8c46a"),
    "Pending":            QColor("#6ab4e8"),
    "Failed since clear": QColor("#cc88ff"),
    "Not completed":      QColor("#888888"),
}

SYSTEM_COLOURS = {
    "Ignition":         "#ff9966",
    "Lambda / Fueling": "#66ccff",
    "Knock Control":    "#ffcc44",
    "VANOS":            "#99ff99",
    "Emissions":        "#cc99ff",
    "ECU Internal":     "#ff6666",
    "Immobiliser":      "#ff4444",
    "Power Supply":     "#ffaa44",
}

_ECU_VARIANT_MAP = {
    "1437806": ("MS41.1", "60"),
    "1438068": ("MS41.1", "60"),
    "1429861": ("MS41.0", "41"),
    "1432401": ("MS41.0", "41"),
    "1429373": ("MS41.0", "59"),
    "1438137": ("MS41.0", "85"),
    "1406464": ("MS41.2", "12"),
    "SHINDE1": ("MS41.3", "SS"),
}


# ---------------------------------------------------------------------------
# ECU identify response parser
# ---------------------------------------------------------------------------

def _populate_ecu_info(ident: bytes, labels: dict, *, family_hint=True) -> tuple:
    """Decode BMW's normal 42-byte IDENT result into the ECU Info labels.

    Returns (ecu_id, variant) — e.g. ('1437806', 'MS41.1').
    Both values are None if the relevant field couldn't be parsed.
    """
    ecu_id  = None
    variant = None
    try:
        decoded = ecu_info.decode_identification(ident)
        ecu_id = decoded["reported_identifier"]
        if ecu_id:
            labels["Reported ECU Identifier"].setText(ecu_id)

        detail_labels = {
            "BMW Hardware Number": "bmw_hardware_number",
            "Coding Index": "coding_index",
            "Diagnostic Index": "diagnostic_index",
            "Bus Index": "bus_index",
            "Software Index": "software_index",
            "Change Index": "change_index",
            "Supplier Number": "supplier_number",
            "DME Production Serial": "dme_production_serial",
        }
        for label, key in detail_labels.items():
            if decoded[key]:
                labels[label].setText(decoded[key])
        week, year = decoded["manufacturing_week"], decoded["manufacturing_year"]
        if week and year:
            labels["Manufacturing Week / Year"].setText(f"{week} / {year}")

        # Initial family hint; connect-time independent program/calibration evidence
        # replaces it below when available.
        if ecu_id and ecu_id in _ECU_VARIANT_MAP:
            variant, id_prefix = _ECU_VARIANT_MAP[ecu_id]
            if family_hint:
                ui_language.bind(labels["ECU Family"], "text", '{0}  (ID{1})', variant, id_prefix)

    except Exception:
        pass
    return ecu_id, variant


def _populate_aif_info(raw: bytes, family: str, program_part: str, labels: dict) -> None:
    history = ecu_info.decode_aif_history(raw or b"", family)
    first = ecu_info.decode_aif_history(raw or b"", family, record="first")
    first_summary = (
        f"ZB {first.get('recorded_zb_zusb') or '—'} · "
        f"SW {first.get('recorded_software_number') or '—'} · "
        f"Authority {first.get('recorded_authority_number') or '—'} · "
        f"Date {first.get('programming_date') or '—'}"
        if first else "Unavailable"
    )
    values = {
        "Current AIF Record": (
            str(history["aif_record_number"]) if history else "Unavailable"
        ),
        "Recorded ZB / ZUSB": history.get("recorded_zb_zusb") or "Unavailable",
        "AIF Record Date": history.get("programming_date") or "Unavailable",
        "Recorded Software Number": (
            history.get("recorded_software_number") or "Unavailable"
        ),
        "Recording Authority Number": (
            history.get("recorded_authority_number") or "Unavailable"
        ),
        "First AIF Record": first_summary,
        "Programming Count": str(history["programming_count"]) if history else "Unavailable",
        "BMW DATEN Lineage": ecu_info.format_daten_lineage(
            history.get("recorded_zb_zusb"), program_part
        ),
    }
    for key, value in values.items():
        labels[key].setText(value)


def _is_firmware_conversion(
    file_variant, ecu_variant, file_program_id, ecu_program_id
):
    """True when either the broad or exact program version changes."""
    return bool(
        file_variant and ecu_variant and file_variant != ecu_variant
    ) or bool(
        file_program_id and ecu_program_id and file_program_id != ecu_program_id
    )


class _BootGateBlock:
    """Sentinel a write task returns when the boot/SA1 gate trips during the worker's
    pre-erase SA1 read. It is returned so on_success renders the gate as a clean
    cancellation rather than an operation failure (no erase happened)."""
    def __init__(self, ids, reason=None):
        self.ids = list(ids)
        self.reason = reason


# ---------------------------------------------------------------------------
# Main Window
# ---------------------------------------------------------------------------

class MS41FlashGUI(EditedImageOutputMixin, MS42MS43Desktop, QMainWindow):
    _ds2_reconnect_failed = pyqtSignal()
    _transfer_rate_observed = pyqtSignal(int, str)

    _TRANSMISSION_QUARANTINED_BUTTONS = (
        "btn_write_full", "btn_write_tune", "btn_reset_adapt",
        "btn_config_write_ecu", "btn_backup_flash",
        "btn_eeprom_write", "btn_ch341a_write", "btn_eeprom_seed",
        "btn_ch341a_restore", "btn_id_vin_apply", "btn_ews_send", "btn_virginize",
        "btn_softbsl_install", "btn_softbsl_xbank", "btn_recover_bottom", "btn_native_recovery",
        "btn_bsl_arm", "btn_bsl_vpp", "btn_write_module_coding",
        "btn_clear_dtc",
        "btn_roughness_start",
        "btn_transmission_swap_convert",
    )

    def __init__(self):
        super().__init__()
        ui_language.load_preference(self._live_settings())
        self._requested_language = None
        self._operator_history = []
        self._language_timer = QTimer(self)
        self._language_timer.setInterval(250)
        self._language_timer.timeout.connect(self._apply_requested_language)
        self._ds2_reconnect_failed.connect(self._show_ds2_reconnect_failed)
        self._transfer_rate_observed.connect(self._show_transfer_rate)
        ui_language.bind(self, "windowTitle", "BimmerStein ECU Tool")
        (self._build_label_text,
         self._build_info_summary,
         self._build_info_text) = _release_build_info()
        if os.path.exists(APP_ICON_PATH):
            self.setWindowIcon(QIcon(APP_ICON_PATH))
        self.resize(MAIN_WINDOW_WIDTH, MAIN_WINDOW_PREFERRED_HEIGHT)
        self._ds2                 = None
        self._worker              = None
        self._dtcs                = []
        self._module_coding_state = None
        self._ecu_variant         = None
        self._ecu_program_variant = None   # confirmed from full ROM read; resolves MS41.2/MS41.3 ambiguity
        self._softbsl_last_version = None      # consistent MS41 target retained across port handoff
        self._ecu_id              = None
        self._ecu_cal_id          = None
        self._ecu_program_compatibility_id = None
        self._ecu_vin             = None
        self._session_backup_read = False
        self._last_full_read      = None   # bytes of the last full ROM read THIS connection;
                                            # reused for boot gates and identity grafting
        self._ecu_identity_source = None   # live DS2 production identity + AIF snapshot
        self._task_busy           = False
        self._actuator_stop_event = None
        self._active_actuator_id = None
        self._actuator_cleanup_pending = False
        self._actuator_retrying_stop = False
        self._actuator_close_pending = False
        self._connect_attempt     = None   # active, cancellable ordinary Connect
        self._connect_pending     = None   # owns the port until native cleanup returns
        self._closing             = False
        self._connection_echo     = True
        self._connection_port     = None   # plain-string snapshot; safe for worker-thread handoffs
        self._d2xx_checked        = False
        self._log_file            = None
        self._poller:  LiveDataPoller | None = None
        self._roughness_poller: RoughnessPoller | None = None
        self._roughness_started_at = 0.0
        self._roughness_stopping = False
        self._live_log_basename    = ""
        self._live_timer           = QTimer()
        self._live_timer.setInterval(200)
        self._live_timer.timeout.connect(self._refresh_live_display)
        self._roughness_timer = QTimer()
        self._roughness_timer.setInterval(250)
        self._roughness_timer.timeout.connect(self._refresh_roughness_display)
        self._backup_mgr           = BackupManager()
        self._port_owner           = PortOwner()   # single-owner mutex for the one serial port
        self._native_write_recovery = None  # retained stock DS2 owner, slow or native-fast
        self._softbsl_write_recovery = None # retained Soft-BSL RAM agent after a post-erase failure
        self._eeprom_write_recovery = None # retained EEPROM agent after an uncertain byte write
        self._transmission_swap_sessions = {}
        self._transmission_swap_journal = SwapOperationJournal(
            os.path.join(BACKUP_DIR, "transmission"))
        self._transmission_swap_journal_ids = {}
        self._transmission_recovery_quarantine_id = None
        self._transmission_recovery_quarantine_token = None
        self._transmission_recovery_quarantine_error = None
        self._eeprom_task_busy = False    # closes are vetoed across the handoff race window
        self._softbsl_install_recovery = None # retained Phase-1/2 installer transport
        self._softbsl_boot_session = None   # CalGuard key-on entry retained until read/write
        # A completed stock write leaves volatile authorization active until a
        # real OFF -> 10 s -> ON cycle.  Gate a subsequent write on RAM state so
        # it cannot reuse that stale authorization and enter flash programming.
        self._post_write_cycle_pending = False
        self._live_settings().remove("flash/ms42_ms43_pending_cycles")  # Obsolete completed-flash reminders.
        self._identity_boot_data = None  # current 16 KB file-order BOOT identity/descriptor cache
        self._identity_sector_data = None # complete live erase sector: BOTTOM SA1 8 KB or TOP SA7 64 KB
        self._identity_sector_off = None  # file offset owning _identity_sector_data
        self._identity_cache_key = None  # connection fingerprint that owns the BOOT cache
        self._identity_cache_time = None
        self._identity_isn   = None   # fresh live 4-digit DME ISN (EWS workflow only)
        self._identity_isn_key = None # connection fingerprint that owns the live ISN
        self._last_full_read_key = None
        self._ecu_softbsl_marker = None
        self._ecu_softbsl_hook_present = False
        self._ms41_v4_session = None
        self._ms41_normal_entry = False
        self._ecu_calguard_recovery_ready = False
        self._softbsl_image = None
        self._expected_top_identity = None
        self._expected_bottom_identity = None
        self._recovering_bottom = False
        self._softbsl_xbank_base = None
        self._softbsl_xbank_base_source = ""
        self._softbsl_xbank_base_origin = None
        self._softbsl_xbank_patch_ids = []
        self._last_ident_raw = b""   # raw identify() bytes, for the "Show Raw Response" button
        self._definition_registry = DefinitionRegistry()
        self._analyzer_loaded_data = None
        self._analyzer_loaded_path = ""
        self._analyzer_parameters_window = None
        self._eeprom_image = None
        self._eeprom_source = ""
        self._eeprom_variant = None
        self._eeprom_auto_variant = None
        self._eeprom_layout_candidates = ()
        self._eeprom_layout_from_source = False
        self._eeprom_modified = False
        self._eeprom_manager_dialog = None
        self._ch341a_status = None
        self._ch341a_capture = None
        self._ch341a_preseed_capture = None
        self._ch341a_write_uncertain = False
        transfer_rates.set_compatibility_baud(
            self._live_settings().value("connection/compatibility_baud", False, type=bool))
        self._build_ui()
        self._refresh_ports()

    def show_fitted(self):
        """Fit the normal window to the available work area without changing DPI."""
        fit_window_to_screen(self, self.width(), self.height())
        self.show()

    def _show_about(self):
        box = QMessageBox(self)
        ui_language.bind(box, "windowTitle", "About BimmerStein ECU Tool")
        box.setIcon(QMessageBox.Information)
        box.setTextFormat(Qt.PlainText)
        box.setText(ui_language.operator_message(self._build_info_text))
        copy_button = box.addButton(ui_language.tr("Copy Build Info"), QMessageBox.ActionRole)
        copy_button.clicked.connect(
            lambda: QGuiApplication.clipboard().setText(self._build_info_text))
        export_button = box.addButton(
            ui_language.tr("Export Support Bundle…"), QMessageBox.ActionRole)
        export_button.clicked.connect(self._on_export_support_bundle)
        box.addButton(QMessageBox.Close)
        box.exec_()

    def _on_export_support_bundle(self):
        if getattr(self, "_task_busy", False):
            QMessageBox.information(
                self, ui_language.tr("Operation In Progress"),
                ui_language.tr("Wait for the current ECU operation to finish before exporting "
                "a support bundle."))
            return
        if len(self._selected_backup_rows()) > 1:
            QMessageBox.information(
                self, ui_language.tr("Select One Bin"),
                ui_language.tr("Select exactly one Bin to include its metadata, or clear the "
                "selection to export without Bin metadata."))
            return

        stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
        destination, _ = QFileDialog.getSaveFileName(
            self, ui_language.tr("Export Support/Test Bundle"),
            f"BimmerStein-support-{stamp}.zip", ui_language.file_filters("ZIP Files (*.zip)"))
        if not destination:
            return
        if not destination.lower().endswith(".zip"):
            destination += ".zip"

        entry = self._selected_backup()
        try:
            bin_metadata = bin_compare.support_metadata(entry) if entry else None
        except Exception as error:
            bin_metadata = {
                "available": False,
                "error": "The selected Bin could not be read.",
            }
            QMessageBox.warning(
                self, ui_language.tr("Selected Bin Metadata Omitted"),
                ui_language.tr('The support bundle will still be created, but the selected Bin could not be inspected:\n{0}', error))

        live_csv = _latest_file(LOG_DIR, ("ds2_*.csv", "live_*.csv", "telegram_*.csv"))
        native_journal = _latest_file(
            ds2_native_fast_service.NATIVE_JOURNAL_DIR, ("*.jsonl",))
        if self._log_file:
            try:
                self._log_file.flush()
                session_log = self._log_file.name
            except Exception:
                session_log = ""
        else:
            session_log = _latest_file(LOG_DIR, ("session_*.txt",))

        if session_log:
            answer = QMessageBox.warning(
                self, ui_language.tr("Include Session Log?"),
                ui_language.tr("Session logs may contain VIN, ISN, ECU identifiers, local file "
                "paths, and detailed errors.\n\nInclude the latest session log?"),
                QMessageBox.Yes | QMessageBox.No | QMessageBox.Cancel,
                QMessageBox.No)
            if answer == QMessageBox.Cancel:
                return
            if answer != QMessageBox.Yes:
                session_log = ""

        try:
            members = _create_support_bundle(
                destination, self._build_info_text,
                bin_metadata=bin_metadata, live_csv=live_csv,
                native_journal=native_journal, session_log=session_log,
                family_journals=ms42_ms43_journals(mutable_path("backups")))
        except Exception as error:
            QMessageBox.critical(self, ui_language.tr("Support Bundle Failed"), ui_language.operator_message(error))
            return
        summary = [name for name in members if not name.startswith("ms42-ms43-journal")]
        if len(summary) < len(members):
            summary.append(f"MS42/MS43 journals ({len(members) - len(summary)})")
        QMessageBox.information(
            self, ui_language.tr("Support Bundle Saved"),
            ui_language.tr('Saved:\n{0}\n\nIncluded: {1}', destination, ', '.join(summary)))

    # -------------------------------------------------------------------
    # UI Construction
    # -------------------------------------------------------------------

    def _build_ui(self):
        central = QWidget()
        central.setMinimumHeight(MAIN_CANVAS_MIN_HEIGHT)
        root = QVBoxLayout(central)
        root.setSpacing(12)
        root.setContentsMargins(12, 12, 12, 12)

        self._main_scroll = _MainScrollArea()
        self._main_scroll.setFrameShape(QScrollArea.NoFrame)
        self._main_scroll.setWidget(central)
        self.setCentralWidget(self._main_scroll)

        # ── Connection bar ──────────────────────────────────────────────
        conn_group = ui_language.caption(QGroupBox("ECU Connection"), "title")
        conn_group.setStyleSheet(_SECTION_GB)
        conn_lay = QVBoxLayout(conn_group)
        conn_lay.setContentsMargins(12, 12, 12, 12)
        conn_controls = ConnectionHeaderLayout()
        connection_actions = ResponsiveRow()
        connection_status = ResponsiveRow()
        port_controls = QHBoxLayout()
        connection_status.setSpacing(8)
        port_controls.setSpacing(8)

        port_label = ui_language.caption(QLabel("Port:"))
        port_controls.addWidget(port_label)
        self.cb_port = ConfigComboBox()
        self.cb_port.setMinimumWidth(140)
        self.cb_port.currentTextChanged.connect(self._on_port_selection_changed)
        port_label.setBuddy(self.cb_port)
        port_controls.addWidget(self.cb_port)

        btn_refresh = QPushButton("⟳")
        btn_refresh.setFixedWidth(30)
        ui_language.bind(btn_refresh, "toolTip", "Refresh port list")
        btn_refresh.clicked.connect(self._refresh_ports)
        port_controls.addWidget(btn_refresh)
        connection_actions.addLayout(port_controls)

        self.btn_connect = ui_language.caption(QPushButton("Connect"))
        self.btn_connect.setCheckable(True)
        self.btn_connect.clicked.connect(self._on_connect_toggle)
        connection_actions.addWidget(self.btn_connect)

        self.chk_direct_tap = ui_language.caption(QCheckBox("Direct tap"))
        ui_language.bind(self.chk_direct_tap, "toolTip", "Full-duplex direct tap on the CPU's ASC0 pins (TxD0=P3.10, RxD0=P3.11) instead of the\n"
            "single-wire K-Line.  The K-Line echoes our TX back; a direct tap does not — so check\n"
            "this when wired straight onto the ECU (same tap as the BSL unbricker).  Leave unchecked\n"
            "for a normal K-Line / OBD-II adapter.  Set it before connecting.")
        connection_actions.addWidget(self.chk_direct_tap)
        conn_controls.addLayout(connection_actions)

        self.lbl_intended_use = ui_language.caption(QLabel(
            "OFF-ROAD, COMPETITION, RESEARCH, AND BENCH USE ONLY"
        ))
        self.lbl_intended_use.setAlignment(Qt.AlignCenter)
        self.lbl_intended_use.setWordWrap(True)
        self.lbl_intended_use.setStyleSheet(
            "color:#e8c46a; font-weight:bold; padding:2px 4px;"
        )
        ui_language.bind(self.lbl_intended_use, "toolTip", "Do not use this software to modify a vehicle operated on public roads. "
            "The user is responsible for compliance with applicable emissions, safety, "
            "registration, and other laws.")
        conn_controls.addWidget(self.lbl_intended_use, 1)

        self.lbl_status = ui_language.caption(QLabel("● Disconnected"))
        self.lbl_status.setStyleSheet("color:#999; font-weight:bold;")
        connection_status.addWidget(self.lbl_status)
        self.lbl_variant = QLabel("")
        self.lbl_variant.setStyleSheet("color:#7ec8e3; font-weight:bold; padding-left:10px;")
        connection_status.addWidget(self.lbl_variant)
        conn_controls.addLayout(connection_status)
        conn_lay.addLayout(conn_controls)
        root.addWidget(conn_group)

        # ── Log pane (shared) ───────────────────────────────────────────
        self.log_view = _CompactTextEdit()
        self.log_view.setReadOnly(True)
        self.log_view.setFont(monospace_font(self.log_view))
        self.log_view.setStyleSheet(
            "background:#1a1a1a; color:#d4d4d4; border:1px solid #444;"
        )
        self.log_view.setMinimumHeight(40)
        btn_clear_log = ui_language.caption(QPushButton("Clear Log"))
        btn_clear_log.setMinimumHeight(max(28, btn_clear_log.sizeHint().height()))
        btn_clear_log.clicked.connect(self._clear_operator_log)
        log_frame = ui_language.caption(QGroupBox("Log"), "title")
        log_frame.setStyleSheet(_SECTION_GB)
        log_vlay = QHBoxLayout(log_frame)
        log_vlay.addWidget(self.log_view, 1)
        log_buttons = QVBoxLayout()
        log_buttons.addWidget(btn_clear_log)
        reset_layout = ui_language.caption(QPushButton("Reset Layout"))
        reset_layout.setMinimumHeight(max(28, reset_layout.sizeHint().height()))
        reset_layout.clicked.connect(
            lambda: [panel.reset_sizes() for panel in self.findChildren(_PanelSplitter)])
        log_buttons.addWidget(reset_layout)
        log_buttons.addStretch()
        log_vlay.addLayout(log_buttons)
        self.main_splitter = _PanelSplitter("main", Qt.Vertical, [90, 600])
        self.main_splitter.addWidget(log_frame)
        root.addWidget(self.main_splitter, 1)

        # ── Tab widget ──────────────────────────────────────────────────
        self.tabs = _CompactTabs()
        self.tabs.tabBar().setObjectName("mainTabBar")
        self.tabs.setUsesScrollButtons(True)
        self.tabs.tabBar().setUsesScrollButtons(True)
        self.tabs.tabBar().setExpanding(False)
        self.tabs.tabBar().setElideMode(Qt.ElideNone)
        self.tabs.setStyleSheet("""
            QTabWidget::pane {
                border: 1px solid #444;
                background: #2b2b2b;
            }
            QTabBar {
                font-weight: bold;
            }
            QTabBar::tab {
                padding: 6px 18px;
                min-width: 100px;
                min-height: 24px;
                color: #bbb;
                background: #2a2a2a;
                border: 1px solid #444;
                border-bottom: none;
                margin-right: 2px;
            }
            QTabBar#mainTabBar::tab {
                min-width: 36px;
                padding: 6px;
            }
            QTabBar::tab:selected {
                background: #2a6099;
                color: white;
                border-color: #2a6099;
            }
            QTabBar::tab:hover:!selected {
                background: #3a3a3a;
                color: #ddd;
            }
        """)
        self.main_splitter.addWidget(self.tabs)
        self.main_splitter.setStretchFactor(0, 0)
        self.main_splitter.setStretchFactor(1, 1)

        self._d2xx_ok = False   # resolved against the selected COM port after the UI is built
        # Build tabs in display order.
        self._build_flash_tab()        # Flash
        self._build_info_tab()         # ECU Info
        self._build_dtc_tab()          # Diagnostics
        self._build_coding_tab()       # Coding
        self._build_live_data_tab()    # Live Data
        self._build_adaptations_tab()  # Adaptations
        self._build_eeprom_tab()       # EEPROM
        self._build_partial_tab()      # Partial / Full
        self._build_backups_tab()      # Bins
        self._build_patches_tab()      # Patches
        self._build_config_tab()       # ECU Config
        self._build_identity_tab()     # Identity / EWS
        self._build_analyzer_tab()     # ROM Analyzer
        self._build_softbsl_tab()      # Soft-BSL
        self._build_bsl_tab()          # BSL-Unbricker

        # ── Progress bar (shared) ───────────────────────────────────────
        self.progress_bar   = QProgressBar()
        self.progress_label = _ElidedLabel()
        self.progress_bar.setVisible(False)
        self.progress_label.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.btn_about = ui_language.caption(QPushButton(self._build_label_text))
        self.btn_about.setFlat(True)
        ui_language.bind(self.btn_about, "toolTip", "About this build, copy build information, or export a support bundle")
        self.btn_about.setStyleSheet(
            "QPushButton { border:none; color:#999; padding:0 4px; text-align:right; }"
            "QPushButton:hover { color:#ddd; text-decoration:underline; }"
            "QPushButton:focus { border:1px dotted #bbb; }"
        )
        self.btn_about.clicked.connect(self._show_about)
        self.lbl_high_speed_mode = QLabel()
        ui_language.bind(self.lbl_high_speed_mode, "toolTip", "Configured high-speed rate when idle; confirmed link rate during MS42/MS43 operations. "
            "Normal DS2 diagnostics still use 9,600 baud.")
        self.btn_transfer_settings = ui_language.caption(QPushButton("Settings…"))
        self.btn_transfer_settings.setFlat(True)
        self.btn_transfer_settings.setStyleSheet(self.btn_about.styleSheet())
        self.btn_transfer_settings.clicked.connect(self._show_transfer_settings)
        build = app_updates.load_build(install_root()) if getattr(sys, "frozen", False) else None
        self._updates = gui_updates.Updates(self, build) if build else None
        self._update_high_speed_mode()
        status_row = ResponsiveRow()
        status_row.setContentsMargins(0, 0, 0, 0)
        status_row.addWidget(self.progress_label, 1)
        status_row.addWidget(self.lbl_patch_base, 1)
        status_row.addWidget(self.lbl_high_speed_mode)
        status_row.addWidget(self.btn_transfer_settings)
        status_row.addWidget(self.btn_about)
        root.addWidget(self.progress_bar)
        root.addLayout(status_row)
        self.progress_label.textChanged.connect(self._update_footer_status)
        self.tabs.currentChanged.connect(self._update_footer_status)
        self.tabs.currentChanged.connect(lambda: self._main_scroll.horizontalScrollBar().setValue(0))
        self._update_footer_status()

        self._set_ecu_buttons_enabled(False)
        self._update_transfer_mode()   # sets the initial disabled-tooltip before any connect

    def _update_footer_status(self):
        show_base = (self.tabs.currentIndex() == self._patch_tab_index
                     and not self._task_busy and not self.progress_label.text())
        self.lbl_patch_base.setVisible(show_base)
        self.progress_label.setVisible(not show_base)

    def _update_high_speed_mode(self):
        baud = transfer_rates.get_high_baud()
        if self._is_ms42_ms43():
            fast = getattr(self._diagnostic_link(), "native_fast_capable", False)
            baud = selected_profile(self._ds2.family, baud=None if fast else 9600)["baud"]
        compatibility = baud == transfer_rates.COMPATIBILITY_HIGH_BAUD
        label = ("RAM transfer: Serial · {0} bps" if baud == 9600 else
                 "High-speed: Compatibility · {0} bps" if compatibility else "High-speed: Standard · {0} bps")
        ui_language.bind(self.lbl_high_speed_mode, "text", label, f"{baud:,}")
        color = "#e8c46a" if compatibility else "#aaa"
        self.lbl_high_speed_mode.setStyleSheet(f"color:{color}; padding:0 4px;")

    def _transfer_rate_editable(self):
        if self._is_ms42_ms43() and self._ms42_ms43_interrupted():
            return False
        return not any(getattr(self, name, None) for name in (
            "_task_busy", "_connect_pending", "_eeprom_task_busy",
            "_poller", "_roughness_poller", "_actuator_cleanup_pending",
            "_native_write_recovery", "_softbsl_write_recovery",
            "_softbsl_install_recovery", "_eeprom_write_recovery",
            "_softbsl_boot_session",
        ))

    def _save_transfer_rate(self, compatibility):
        if not self._transfer_rate_editable():
            return False
        self._live_settings().setValue("connection/compatibility_baud", compatibility)
        transfer_rates.set_compatibility_baud(compatibility)
        if self._is_ms42_ms43():
            self._update_transfer_mode()
        else:
            self._update_high_speed_mode()
        return True

    def _show_transfer_settings(self):
        dialog = QDialog(self)
        ui_language.bind(dialog, "windowTitle", "Settings")
        outer = QVBoxLayout(dialog)
        outer.setSpacing(12)
        body = QWidget()
        layout = QVBoxLayout(body)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)
        language_group = ui_language.caption(QGroupBox("Language"), "title")
        language_group.setStyleSheet(_SECTION_GB)
        language_layout = QVBoxLayout(language_group)
        language_layout.setContentsMargins(12, 12, 12, 12)
        language = ConfigComboBox()
        language.setMinimumHeight(max(28, language.sizeHint().height()))
        language.setAccessibleName(ui_language.tr("Language"))
        for tag, name in ui_language.LANGUAGES.items():
            language.addItem(name, tag)
        language.setCurrentIndex(language.findData(self._requested_language or ui_language.language()))
        language_layout.addWidget(language)
        layout.addWidget(language_group)
        if self._updates:
            update_button = ui_language.caption(QPushButton("Software updates"))
            layout.addWidget(update_button)

            def show_updates():
                def draft():
                    return (language.currentData() != initial_language
                            or compatibility.isChecked() != initial_rate)
                updates = gui_updates.UpdateDialog(dialog, self._updates, draft)
                updates.exec_()
                updates.deleteLater()
                update_button.setFocus()

            update_button.clicked.connect(show_updates)
        group = ui_language.caption(QGroupBox("High-speed transfer rate"), "title")
        group.setStyleSheet(_SECTION_GB)
        choices = QVBoxLayout(group)
        choices.setContentsMargins(12, 12, 12, 12)
        choices.setSpacing(8)
        standard_baud = (MS42_MS43_RAM_PROFILES[self._ds2.family]["baud"]
                         if self._is_ms42_ms43() else transfer_rates.STANDARD_HIGH_BAUD)
        standard = ui_language.bind(WrapRadioButton(""), "text", 'Standard — {0} bps (default)', f'{standard_baud:,}')
        compatibility = ui_language.caption(WrapRadioButton("Compatibility — 125,000 bps"))
        choices.addWidget(standard)
        choices.addWidget(compatibility)
        compatibility.setChecked(
            transfer_rates.get_high_baud() == transfer_rates.COMPATIBILITY_HIGH_BAUD)
        standard.setChecked(not compatibility.isChecked())
        layout.addWidget(group)
        description = QLabel(ui_language.tr(
            "Compatibility mode may improve reliability with some adapters. "
            "Transfers will take longer. This setting applies across all tabs; "
            "normal DS2 diagnostics still use 9,600 baud.")
            + (ui_language.tr(" MS42/MS43 RAM reads and writes use this choice with high-speed adapters; "
               "standard serial adapters use 9,600 baud. Stock DS2 fallback "
               "keeps its existing rate; Force DS2 (slow) uses 9,600 baud.")
               if self._is_ms42_ms43() else ""))
        description.setWordWrap(True)
        description.setStyleSheet("color:#aaa;")
        choices.addWidget(description)
        editable = self._transfer_rate_editable()
        group.setEnabled(editable)
        if not editable:
            locked = ui_language.caption(QLabel("The transfer rate is locked. A language change will take effect when the operation or recovery session finishes."))
            locked.setWordWrap(True)
            locked.setStyleSheet("color:#e8c46a;")
            layout.addWidget(locked)
        initial_language = language.currentData()
        initial_rate = compatibility.isChecked()
        save = ui_language.caption(QPushButton("Save"))
        cancel = ui_language.caption(QPushButton("Cancel"))
        save.setObjectName("settings_save")
        cancel.setObjectName("settings_cancel")
        buttons = AdaptiveDialogActions([cancel, save])
        cancel.setDefault(True)
        save.setAutoDefault(False)
        save.setEnabled(editable)
        language.currentIndexChanged.connect(
            lambda _: save.setEnabled(editable or language.currentData() != initial_language))
        save.clicked.connect(dialog.accept)
        cancel.clicked.connect(dialog.reject)
        layout.addStretch()
        scroll = QScrollArea()
        scroll.setFrameShape(QScrollArea.NoFrame)
        scroll.setWidgetResizable(True)
        scroll.setWidget(body)
        outer.addWidget(scroll, 1)
        outer.addWidget(buttons)
        fit_window_to_screen(dialog, 540, max(layout.sizeHint().height(),
                                            layout.totalHeightForWidth(490)) + buttons.height() + 44)
        if dialog.exec_() == QDialog.Accepted:
            if editable:
                self._save_transfer_rate(compatibility.isChecked())
            self._request_language(language.currentData())
        elif self._updates and self._updates.handoff:
            if gui_updates.blocked(self) or not self.close():
                self._updates.handoff = None
            else:
                QCoreApplication.quit()
        dialog.deleteLater()
        self.btn_transfer_settings.setFocus(Qt.OtherFocusReason)

    def _request_language(self, tag):
        if tag not in ui_language.LANGUAGES:
            return
        self._requested_language = tag
        self._live_settings().setValue(ui_language.PREFERENCE, tag)
        self._apply_requested_language()

    def _apply_requested_language(self):
        tag = self._requested_language
        if tag != ui_language.language() and not self._transfer_rate_editable():
            self._language_timer.start()
            return
        self._language_timer.stop()
        self._requested_language = None
        if tag and tag != ui_language.language():
            ui_language.apply_language(tag)
            self._fit_info_action_buttons()
            self._fit_crossbank_buttons()
            self._fit_actuator_buttons()
            self._fit_adaptation_fuel_table()
            for index, title in enumerate(("Box plots", "Trend")):
                self.roughness_modes.setTabText(index, ui_language.tr(title))
            self.roughness_view.refresh_language()
            self.live_view._refresh()
            self._external_patches.fit_row_controls()
            if self._patch_base and self.patches_splitter.widget(0) is self._native_patch_scroll:
                selected = {pid for pid, box in self._patch_checkboxes.items() if box.isChecked()}
                self._refresh_patch_list(selected)
            scroll = self.log_view.verticalScrollBar()
            position, at_end = scroll.value(), scroll.value() == scroll.maximum()
            self.log_view.setHtml("<br>".join(
                self._operator_log_html(message, level) for message, level in self._operator_history))
            scroll.setValue(scroll.maximum() if at_end else position)
            row = self.dtc_table.currentRow()
            if self._dtcs:
                self._populate_dtc_table(self._dtcs)
                if row >= 0:
                    self.dtc_table.selectRow(row)
            self._apply_coding_filter()
            self._update_transmission_swap_status()
            if self._analyzer_loaded_data is not None:
                self._render_analyzer_summary(self._analyzer_result)
                self._sync_analyzer_parameters_window()
            for row in range(self.backup_table.rowCount()):
                for column in (2, 4, 5):
                    item = self.backup_table.item(row, column)
                    if item is not None and (source := item.data(Qt.UserRole + 32)):
                        item.setText(ui_language.tr(source))
            self._on_backup_search(self._backup_search.text())
            for table in (self.adapt_fuel_table, self._ms42_ms43_adapt_values):
                for row in range(table.rowCount()):
                    item = table.item(row, 0)
                    if item is not None and (source := item.data(Qt.UserRole + 32)):
                        item.setText(ui_language.tr(source))

    # ── Flash tab ───────────────────────────────────────────────────────

    def _flash_chip_label_text(self, chip_sig: bytes) -> str:
        """Flash-chip note text for the Flash tab. Generic (mentions all supported chips)
        until a live chip signature is known; specific once one is read at connect."""
        chip = "Intel 28F200 / AMD 29F200 / AMD 29F400"
        if chip_sig:
            label = ecu_info.decode_flash_chip(chip_sig)
            if not label.startswith("Unknown"):
                chip = label
        return OperatorText("Flash chip: <b>{0}</b> — electrically erasable in-circuit. "
                            "The ECU boot ROM handles sector erase before each write. "
                            "A backup is recommended and remains optional.", chip)

    def _build_flash_tab(self):
        tab = QWidget()
        lay = QVBoxLayout(tab)
        lay.setContentsMargins(12, 12, 12, 12)
        lay.setSpacing(12)
        status = QVBoxLayout()
        status.setSpacing(4)

        note = ui_language.bind(QLabel(), "text", self._flash_chip_label_text(b""))
        note.setWordWrap(True)
        note.setStyleSheet("color:#aaa;")
        status.addWidget(note)
        self._flash_chip_note = note

        # Read-only status for the automatically selected transfer path.
        self.lbl_transfer_mode = ui_language.caption(QLabel("Transfer: —"))
        self.lbl_transfer_mode.setWordWrap(True)
        self.lbl_transfer_mode.setStyleSheet("color:#aaa;")
        status.addWidget(self.lbl_transfer_mode)
        self.lbl_observed_rate = ui_language.caption(QLabel("Observed link: —"))
        self.lbl_observed_rate.setStyleSheet("color:#aaa;")
        self.lbl_observed_rate.setWordWrap(True)
        ui_language.bind(self.lbl_observed_rate, "toolTip", "Actual host baud from the connected DS2 port or the last completed "
            "read/write. The Transfer label above describes the selected route.")
        status.addWidget(self.lbl_observed_rate)
        lay.addLayout(status)

        self.btn_read_full = self._op_btn(
            "📥  Read Full ROM  (256 KB)", "#1e5080",
            lambda: self._on_read("full")
        )
        self.btn_read_tune = self._op_btn(
            "📥  Read Tune Region  (24 KB)", "#1e5080",
            lambda: self._on_read("tune")
        )
        self.btn_write_full = self._op_btn(
            "📤  Write Full ROM  (256 KB)", "#7a1f1f",
            lambda: self._on_write("full")
        )
        self.btn_write_tune = self._op_btn(
            "📤  Write Tune Region  (24 KB)", "#7a1f1f",
            lambda: self._on_write("tune")
        )
        self.btn_check_file = self._op_btn(
            "🔍  Verify Checksums  (offline)", "#3d3d3d",
            self._on_check_file
        )
        self.btn_fix_file = self._op_btn(
            "🔧  Correct Checksums  (offline)", "#3d3d3d",
            self._on_fix_file
        )
        ui_language.bind(self.btn_fix_file, "toolTip", "Correct the checksums for MS41, MS42, or MS43. Only checksum bytes change. "
            "An MS43 partial also requires a matching full image for program context.")
        flash_actions = QVBoxLayout()
        flash_actions.setSpacing(8)
        for buttons in ((self.btn_read_full, self.btn_read_tune, self.btn_check_file),
                        (self.btn_write_full, self.btn_write_tune, self.btn_fix_file)):
            row = ResponsiveRow()
            for button in buttons:
                row.addWidget(button, 1)
            flash_actions.addLayout(row)
        lay.addLayout(flash_actions)

        # ── Checksum + verify row ─────────────────────────────────────────
        opt_row = QHBoxLayout()
        self.chk_correct_cksum = ui_language.caption(QCheckBox("Correct checksums"))
        self.chk_correct_cksum.setChecked(True)
        self.chk_correct_cksum.setStyleSheet("color:#aaa; padding:4px;")
        ui_language.bind(self.chk_correct_cksum, "toolTip", "Recompute image checksums before flashing (recommended).")
        opt_row.addWidget(self.chk_correct_cksum)

        opt_row.addStretch()
        lay.addLayout(opt_row)

        self.grp_recovery_override = ui_language.caption(QGroupBox("Recovery Override"), "title")
        recovery_row = ResponsiveRow(self.grp_recovery_override)
        recovery_row.setContentsMargins(12, 12, 12, 12)
        self.rb_recovery_auto = ui_language.caption(QRadioButton("Automatic"))
        self.rb_recovery_auto.setChecked(True)
        self.chk_force_slow_ds2 = ui_language.caption(QRadioButton("Force DS2 (slow)"))
        self.chk_force_softbsl = ui_language.caption(WrapRadioButton("Force Soft-BSL recovery"))
        self.rb_recovery_boot = ui_language.caption(WrapRadioButton("CalGuard boot recovery"))
        self.rb_recovery_auto.setStyleSheet("color:#aaa; padding:4px;")
        for button in (
                self.chk_force_slow_ds2, self.chk_force_softbsl,
                self.rb_recovery_boot):
            button.setStyleSheet("color:#e8c46a; padding:4px;")
        for button in (
                self.rb_recovery_auto, self.chk_force_slow_ds2,
                self.chk_force_softbsl, self.rb_recovery_boot):
            button.toggled.connect(self._update_transfer_mode)
            recovery_row.addWidget(button)
        recovery_row.addStretch()
        ui_language.bind(self.chk_force_slow_ds2, "toolTip", "Bypass Soft-BSL and native-fast DS2 for automatic tune/full reads and "
            "boot-preserving writes. Uses conventional DS2 at 9600 baud. Plain DS2 "
            "cannot write the boot/parameter region, identity sector, or TOP bank.")
        ui_language.bind(self.chk_force_softbsl, "toolTip", "Bypass automatic CalGuard/door detection and attempt the installed Soft-BSL "
            "loader directly with staged command 0x5A. Never sends 0x2A or falls back to DS2. "
            "Requires a known flash-driver family; a rejected trigger stops before erase.")
        ui_language.bind(self.rb_recovery_boot, "toolTip", "Connect with ignition OFF, repeatedly send CalGuard's key-on token, then "
            "retain the acknowledged Soft-BSL RAM-agent session for a full/tune read or "
            "boot-preserving write. The preserved boot driver identifies the flash family "
            "before the RAM agent is selected. Requires D2XX.")
        lay.addWidget(self.grp_recovery_override)

        # ── Boot-region write row (requires Soft-BSL) ──────────────────────
        boot_row = ResponsiveRow()
        self.chk_bootloader_write = ui_language.caption(WrapCheckBox(
            "Allow high-risk boot/parameter writes (Full ROM)"))
        self.chk_bootloader_write.setStyleSheet("color:#e8c46a; padding:4px;")
        self.chk_bootloader_write.setEnabled(False)
        self.chk_bootloader_write.toggled.connect(self._update_boot_identity_checkbox_state)
        boot_row.addWidget(self.chk_bootloader_write)

        self.chk_boot_preserve_identity = ui_language.caption(WrapCheckBox(
            "Preserve ECU identity during boot writes"))
        self.chk_boot_preserve_identity.setChecked(True)
        self.chk_boot_preserve_identity.setEnabled(False)
        self.chk_boot_preserve_identity.setStyleSheet("color:#aaa; padding:4px;")
        ui_language.bind(self.chk_boot_preserve_identity, "toolTip", "When Write Boot is enabled, preserve the connected ECU's serial, EWS ISN, "
            "VIN and AIF history in the file's replacement boot region. With Write Boot "
            "off, the existing boot region already preserves these bytes.")
        boot_row.addWidget(self.chk_boot_preserve_identity)
        boot_row.addStretch()
        lay.addLayout(boot_row)

        # ── Verify + Calibration row ──────────────────────────────────────
        extra_row = ResponsiveRow()
        self.chk_backup_before_write = ui_language.caption(QCheckBox("Back up before write"))
        self.chk_backup_before_write.setStyleSheet("color:#aaa; padding:4px;")
        ui_language.bind(self.chk_backup_before_write, "toolTip", "Save the full ECU image in Bins before writing. MS41 saves 256 KiB. "
            "MS42/MS43 save the full 512 KiB image, raw over RAM or diagnostic over DS2.")
        extra_row.addWidget(self.chk_backup_before_write, alignment=Qt.AlignTop)
        self.chk_verify = ui_language.caption(QCheckBox("Verify after write"))
        self.chk_verify.setStyleSheet("color:#aaa; padding:4px;")
        ui_language.bind(self.chk_verify, "toolTip", "Read back and compare the written bytes.")
        extra_row.addWidget(self.chk_verify, alignment=Qt.AlignTop)
        extra_row.addStretch()
        self.btn_native_recovery = self._op_btn(
            "Retry Flash Recovery", "#9b1c1c", self._start_native_flash_recovery
        )
        ui_language.bind(self.btn_native_recovery, "toolTip", "Continue the retained native-fast or Soft-BSL session after a mid-flash failure. "
            "Keep ignition ON and do not disconnect the adapter.")
        self.btn_native_recovery.setVisible(False)
        self.btn_native_recovery.setEnabled(False)
        self.btn_end_recovery = self._op_btn("End recovery…", "#3d3d3d", self._end_flash_recovery)
        self.btn_end_recovery.hide()
        recovery_actions = ResponsiveRow()
        recovery_actions.addWidget(self.btn_native_recovery)
        recovery_actions.addWidget(self.btn_end_recovery)
        extra_row.addLayout(recovery_actions)
        lay.addLayout(extra_row)
        lay.addStretch()

        self._flash_tab_index = ui_language.tab(self.tabs, tab, "  Flash  ")

    # ── Diagnostics tab ─────────────────────────────────────────────────

    def _build_dtc_tab(self):
        tab = QWidget()
        tab_lay = QVBoxLayout(tab)
        tab_lay.setSpacing(12)
        self.diag_tabs = _CompactTabs()
        self.diag_tabs.setStyleSheet(
            "QTabBar::tab { min-width:100px; padding:4px 12px; min-height:20px; }")
        tab_lay.addWidget(self.diag_tabs)
        faults_page = QWidget()
        lay = QVBoxLayout(faults_page)
        lay.setSpacing(12)
        ui_language.tab(self.diag_tabs, faults_page, "Faults")

        scan_row = ResponsiveRow()
        self.btn_scan_modules = self._op_btn(
            "🔎  Scan Vehicle", "#1e5080", self._on_scan_modules
        )
        ui_language.bind(self.btn_scan_modules, "toolTip", "Read-only identification scan of supported vehicle modules. "
            "Requires the normal K-Line connection, not Direct Tap.")
        self.cb_diag_module = ConfigComboBox()
        self.cb_diag_module.setMinimumWidth(180)
        self.cb_diag_module.currentIndexChanged.connect(
            self._on_diag_module_changed)
        self.cb_diag_profile = ConfigComboBox()
        self.cb_diag_profile.setMinimumWidth(180)
        self.cb_diag_profile.currentIndexChanged.connect(
            self._on_diag_profile_changed)
        scan_row.addWidget(self.btn_scan_modules)
        module_row = QHBoxLayout()
        module_row.addWidget(ui_language.caption(QLabel("Module:")))
        module_row.addWidget(self.cb_diag_module, 1)
        scan_row.addLayout(module_row, 1)
        profile_row = QHBoxLayout()
        self.lbl_diag_profile = ui_language.caption(QLabel("System:"))
        profile_row.addWidget(self.lbl_diag_profile)
        profile_row.addWidget(self.cb_diag_profile, 1)
        scan_row.addLayout(profile_row, 1)
        lay.addLayout(scan_row)
        scan_guidance = QVBoxLayout()
        scan_guidance.setSpacing(4)
        self.lbl_diag_scan = ui_language.caption(QLabel("Connect, then scan the vehicle."))
        self.lbl_diag_scan.setWordWrap(True)
        self.lbl_diag_scan.setStyleSheet("color:#aaa; padding:2px 4px;")
        ui_language.bind(self.lbl_diag_scan, "toolTip", "Read-only scan of supported vehicle modules. Some modules require "
            "the BMW 20-pin diagnostic connector.")
        scan_guidance.addWidget(self.lbl_diag_scan)
        self.lbl_diag_module = ui_language.caption(QLabel(
            "Decoded fault memory is currently available for the Engine ECU."))
        self.lbl_diag_module.setWordWrap(True)
        self.lbl_diag_module.setStyleSheet("color:#aaa; padding:2px 4px;")
        scan_guidance.addWidget(self.lbl_diag_module)
        lay.addLayout(scan_guidance)
        self._reset_diag_scan(False)

        # Button bar
        btn_bar = ResponsiveRow()
        self.btn_read_dtc = self._op_btn(
            "🔎  Read Faults", "#1e5080", self._on_read_dtc
        )
        self.btn_clear_dtc = self._op_btn(
            "🗑  Clear Faults", "#7a1f1f", self._on_clear_dtc
        )
        self.btn_export_dtc = self._op_btn(
            "💾  Export to Text", "#3d3d3d", self._on_export_dtc
        )
        self.lbl_dtc_count = ui_language.caption(QLabel("No data"))
        self.lbl_dtc_count.setStyleSheet("color:#aaa; padding:4px;")

        fault_actions = ResponsiveRow()
        for button in (self.btn_read_dtc, self.btn_clear_dtc, self.btn_export_dtc):
            fault_actions.addWidget(button, 1)
        btn_bar.addLayout(fault_actions)
        memory_row = QHBoxLayout()
        memory_row.addWidget(ui_language.caption(QLabel("Memory:")))
        self.cb_dtc_memory = ConfigComboBox()
        ui_language.choice(self.cb_dtc_memory, "Stored", "stored")
        ui_language.choice(self.cb_dtc_memory, "Shadow", "shadow")
        ui_language.bind(self.cb_dtc_memory, "toolTip", "Stored faults have met the ECU's logging threshold. Shadow memory also "
            "includes faults before that threshold. The same fault can appear in both.")
        self.cb_dtc_memory.currentIndexChanged.connect(self._show_dtc_memory)
        self.cb_dtc_memory.setEnabled(False)
        self._fault_memories = {}
        memory_row.addWidget(self.cb_dtc_memory)
        self.lbl_dtc_count.setWordWrap(True)
        memory_row.addWidget(self.lbl_dtc_count, 1)
        btn_bar.addLayout(memory_row, 1)
        lay.addLayout(btn_bar)

        # DTC table
        self.dtc_table = _CompactTableWidget(0, 5)
        ui_language.headers(self.dtc_table, ["Fault Code", "Reference", "System", "Status", "Description"])
        self.dtc_table.horizontalHeader().setSectionResizeMode(4, QHeaderView.Stretch)
        self.dtc_table.horizontalHeader().setDefaultSectionSize(110)
        self.dtc_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.dtc_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.dtc_table.setAlternatingRowColors(True)
        self.dtc_table.setStyleSheet("""
            QTableWidget {
                background: #1e1e1e;
                color: #d4d4d4;
                gridline-color: #333;
                border: 1px solid #444;
            }
            QTableWidget::item:alternate { background: #252525; }
            QHeaderView::section {
                background: #2a2a2a;
                color: #aaa;
                border: 1px solid #444;
                padding: 4px;
                font-weight: bold;
            }
            QTableWidget::item:selected { background: #2a6099; color: #fff; }
            QTableWidget QTableCornerButton::section { background: #2a2a2a; border: 1px solid #444; }
        """)
        self.dtc_table.setFont(monospace_font(self))
        install_header_caption_sizing(self.dtc_table)
        vh = self.dtc_table.verticalHeader()
        vh.setVisible(True)
        p = vh.palette()
        p.setColor(p.Button,     __import__('PyQt5.QtGui', fromlist=['QColor']).QColor("#2a2a2a"))
        p.setColor(p.ButtonText, __import__('PyQt5.QtGui', fromlist=['QColor']).QColor("#aaa"))
        p.setColor(p.Window,     __import__('PyQt5.QtGui', fromlist=['QColor']).QColor("#2a2a2a"))
        p.setColor(p.WindowText, __import__('PyQt5.QtGui', fromlist=['QColor']).QColor("#aaa"))
        vh.setPalette(p)
        self.dtc_splitter = _PanelSplitter("diagnostic_faults", Qt.Vertical, [220, 140])
        self.dtc_splitter.addWidget(self.dtc_table)
        lay.addWidget(self.dtc_splitter, 1)

        # Detail panel
        detail_group = ui_language.caption(QGroupBox("Selected Fault — Freeze Frame and Details"), "title")
        detail_group.setStyleSheet(SECTION_STYLE)
        detail_lay = QVBoxLayout(detail_group)
        detail_lay.setContentsMargins(12, 12, 12, 12)
        self.dtc_detail = _CompactTextEdit()
        self.dtc_detail.setFont(monospace_font(self))
        self.dtc_detail.setReadOnly(True)
        ui_language.bind(self.dtc_detail, "placeholderText", "Select a fault to view its recorded conditions and details.")
        self.dtc_detail.setMinimumHeight(50)
        self.dtc_detail.setStyleSheet(
            "background:#1a1a1a; color:#d4d4d4; border:none; padding:4px;"
        )
        detail_lay.addWidget(self.dtc_detail)
        self.dtc_splitter.addWidget(detail_group)
        self.dtc_splitter.setStretchFactor(0, 1)
        self.dtc_splitter.setStretchFactor(1, 0)

        actuator_page = QWidget()
        actuator_lay = QVBoxLayout(actuator_page)
        actuator_lay.setSpacing(12)
        ui_language.tab(self.diag_tabs, actuator_page, "Actuator Tests")
        actuator_guidance = QVBoxLayout()
        actuator_guidance.setSpacing(4)
        self.lbl_actuator_context = ui_language.caption(QLabel("Engine ECU · Not connected"))
        self.lbl_actuator_context.setStyleSheet("font-weight:bold; color:#d4d4d4;")
        actuator_guidance.addWidget(self.lbl_actuator_context)
        self.lbl_actuator_hint = ui_language.caption(QLabel(
            "Ignition on · Engine stopped except where marked · Tests stop after 5 seconds."))
        self.lbl_actuator_hint.setWordWrap(True)
        self.lbl_actuator_hint.setStyleSheet("color:#aaa;")
        actuator_guidance.addWidget(self.lbl_actuator_hint)
        actuator_lay.addLayout(actuator_guidance)
        self._actuator_scroll = _PatchListScroll()
        self._actuator_scroll.setWidgetResizable(True)
        self._actuator_scroll.setFrameShape(QScrollArea.NoFrame)
        self._actuator_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        actuator_body = QWidget()
        buttons_lay = QVBoxLayout(actuator_body)
        buttons_lay.setContentsMargins(0, 0, 0, 0)
        buttons_lay.setSpacing(4)
        self._actuator_scroll.setWidget(actuator_body)
        actuator_lay.addWidget(self._actuator_scroll, 1)
        self._actuator_grids = []
        for title in ("Injectors", "Valves, relays & indicators"):
            heading = ui_language.caption(QLabel(title))
            heading.setStyleSheet("color:#aaa; font-weight:bold; padding:2px 0;")
            buttons_lay.addWidget(heading)
            grid = QGridLayout()
            grid.setHorizontalSpacing(8)
            grid.setVerticalSpacing(4)
            for column in range(3):
                grid.setColumnStretch(column, 1)
            buttons_lay.addLayout(grid)
            self._actuator_grids.append(grid)
        buttons_lay.addStretch()
        result_row = QHBoxLayout()
        self.lbl_actuator_result = ui_language.caption(QLabel(
            "Connect to a supported MS41 ECU to see available tests."))
        self.lbl_actuator_result.setWordWrap(True)
        self.lbl_actuator_result.setStyleSheet("color:#aaa; padding:4px 0;")
        result_row.addWidget(self.lbl_actuator_result, 1)
        self.btn_stop_actuator = self._op_btn("Stop Test", "#7a1f1f", self._on_stop_actuator)
        result_row.addWidget(self.btn_stop_actuator)
        actuator_lay.addLayout(result_row)
        self.actuator_buttons = {}
        self._actuator_scroll.widthChanged.connect(self._fit_actuator_buttons)
        self._refresh_actuator_tests()

        self.dtc_table.itemSelectionChanged.connect(self._on_dtc_selected)
        self._build_roughness_page()
        ui_language.tab(self.tabs, tab, "  Diagnostics  ")

    def _build_roughness_page(self):
        from roughness_view import RoughnessView

        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setSpacing(12)
        controls = ResponsiveRow()
        self.btn_roughness_start = self._op_btn(
            "Start Monitoring", "#1e5080", self._on_roughness_start)
        self.btn_roughness_stop = self._op_btn(
            "Stop", "#7a1f1f", self._on_roughness_stop_clicked)
        monitoring_actions = QHBoxLayout()
        monitoring_actions.setSpacing(8)
        monitoring_actions.addWidget(self.btn_roughness_start)
        monitoring_actions.addWidget(self.btn_roughness_stop)
        controls.addLayout(monitoring_actions)
        controls.addStretch()
        self.roughness_modes = QTabBar()
        for title in ("Box plots", "Trend"):
            self.roughness_modes.addTab(ui_language.tr(title))
        ui_language.bind(self.roughness_modes, "accessibleName", "Roughness display")
        controls.addWidget(self.roughness_modes)
        layout.addLayout(controls)
        self.lbl_roughness_status = ui_language.caption(QLabel(
            "Stopped · Run the engine to monitor cylinder roughness."))
        self.lbl_roughness_status.setWordWrap(True)
        self.lbl_roughness_status.setStyleSheet("color:#aaa;")
        layout.addWidget(self.lbl_roughness_status)
        self.roughness_view = RoughnessView(page)
        self._roughness_values = self.roughness_view.value_labels
        self.roughness_modes.currentChanged.connect(
            lambda index: self.roughness_view.set_mode(("box", "trend")[index]))
        layout.addWidget(self.roughness_view, 1)
        ui_language.tab(self.diag_tabs, page, "Roughness")
        self._set_roughness_buttons_enabled()

    def _refresh_actuator_tests(self):
        variant = self._ecu_program_variant or self._ecu_variant
        for grid in self._actuator_grids:
            while grid.count():
                widget = grid.takeAt(0).widget()
                if widget is not None:
                    widget.hide()
                    widget.deleteLater()
        self.actuator_buttons.clear()
        for test_id, label in actuator_tests.available_actuator_tests(variant):
            requirement = actuator_tests.actuator_test_requirement(variant, test_id)
            title = f"{label} · Engine running" if requirement == "Engine running" else label
            button = self._op_btn(
                title, "#1e5080", lambda _checked=False, key=test_id: self._on_run_actuator(key))
            if requirement == "Engine running":
                ui_language.bind(button, "text", OperatorText("{0} · {1}", OperatorText(label), OperatorText(requirement)))
            button.setStyleSheet(button.styleSheet() +
                'QPushButton[actuatorActive="true"]:disabled { background:#2a6099; color:white; }')
            ui_language.bind(button, "toolTip", 'Test {0}. Ignition on · {1}. Stops after 5 seconds.', label, requirement)
            self.actuator_buttons[test_id] = button
        self._fit_actuator_buttons()
        ui_language.bind(self.lbl_actuator_context, "text", 'Engine ECU · {0}', variant or 'Not identified')
        if self._actuator_stop_event is None and not self._actuator_cleanup_pending:
            ui_language.bind(self.lbl_actuator_result, "text",
                "Ready — select an output to test."
                if self._ds2 is not None and self.actuator_buttons else
                "Connect to a supported ECU to see available tests.")
        self._set_actuator_buttons_enabled()

    def _fit_actuator_buttons(self):
        if not getattr(self, "actuator_buttons", None):
            return
        width = self._actuator_scroll.viewport().width()
        for group, grid in enumerate(self._actuator_grids):
            buttons = [button for key, button in self.actuator_buttons.items()
                       if (0 if key.startswith("injector_") else 1) == group]
            if not buttons:
                continue
            needed = max(button.sizeHint().width() for button in buttons)
            columns = max(1, min(3, (width + grid.horizontalSpacing())
                                // (needed + grid.horizontalSpacing())))
            if grid.property("column_count") == columns and grid.count() == len(buttons):
                continue
            while grid.count():
                grid.takeAt(0)
            for column in range(3):
                grid.setColumnStretch(column, 1 if column < columns else 0)
                grid.setColumnMinimumWidth(column, 0)
            for index, button in enumerate(buttons):
                grid.addWidget(button, index // columns, index % columns)
            grid.setProperty("column_count", columns)

    def _set_actuator_buttons_enabled(self):
        enabled = (
            self._ds2 is not None and not self._actuator_cleanup_pending
            and not self._task_busy and self._poller is None
            and self._roughness_poller is None
            and not self._ms42_ms43_link_unavailable()
            and not self._transmission_recovery_quarantined())
        for test_id, button in self.actuator_buttons.items():
            active = test_id == self._active_actuator_id
            if button.property("actuatorActive") != active:
                button.setProperty("actuatorActive", active)
                button.style().unpolish(button)
                button.style().polish(button)
            button.setEnabled(enabled)
        ui_language.bind(self.btn_stop_actuator, "text",
                         "Retry Stop" if self._actuator_cleanup_pending else "Stop Test")
        self.btn_stop_actuator.setEnabled(
            self._ds2 is not None and (
                (self._actuator_cleanup_pending and not self._task_busy)
                or (self._actuator_stop_event is not None and self._task_busy
                    and not self._actuator_stop_event.is_set())))

    def _on_run_actuator(self, test_id):
        variant = self._ecu_program_variant or self._ecu_variant
        if (self._ds2 is None or test_id not in self.actuator_buttons
                or self._task_busy or self._actuator_cleanup_pending
                or self._ms42_ms43_link_unavailable()):
            return
        stop_event = self._actuator_stop_event = threading.Event()
        self._active_actuator_id = test_id
        ds2 = self._ds2
        ui_language.bind(self.lbl_actuator_result, "text", "Checking engine RPM and requesting output test…")

        def task(log_fn, progress_fn):
            return actuator_tests.run_actuator_test(
                ds2, variant, test_id, stop_event=stop_event,
                status_fn=lambda message: progress_fn(0, 0, message))

        def done(result):
            self._actuator_stop_event = None
            self._active_actuator_id = None
            message = f"{result.label} test session ended."
            if result.warning:
                message += f" {result.warning}"
            self.lbl_actuator_result.setText(message)
            self._log(message, "warn" if result.warning else "ok")
            if self._actuator_close_pending:
                QTimer.singleShot(0, self.close)

        def failed(error):
            self._actuator_stop_event = None
            self._active_actuator_id = None
            self._actuator_cleanup_pending = isinstance(
                error, actuator_tests.ActuatorTestCleanupError)
            ui_language.bind(self.lbl_actuator_result, "text", 'Test failed: {0}', error)
            if self._actuator_close_pending and not self._actuator_cleanup_pending:
                QTimer.singleShot(0, self.close)
            else:
                self._actuator_close_pending = False

        if not self._run_state_changing_task(task, on_success=done, on_failure=failed):
            self._actuator_stop_event = None
            self._active_actuator_id = None
            ui_language.bind(self.lbl_actuator_result, "text", "Test not started.")
        self._set_actuator_buttons_enabled()

    def _on_stop_actuator(self):
        if self._actuator_stop_event is not None and self._task_busy:
            self._actuator_stop_event.set()
            ui_language.bind(self.lbl_actuator_result, "text", "Stopping test…")
            self._set_actuator_buttons_enabled()
        elif self._actuator_cleanup_pending and not self._task_busy and self._ds2 is not None:
            ds2 = self._ds2

            def task(log_fn, progress_fn):
                progress_fn(0, 0, "Stopping actuator test…")
                actuator_tests.stop_actuator_test(ds2)

            def done(_result):
                self._actuator_cleanup_pending = False
                ui_language.bind(self.lbl_actuator_result, "text", "Test session ended.")
                if self._actuator_close_pending:
                    QTimer.singleShot(0, self.close)

            def failed(error):
                self._actuator_close_pending = False
                ui_language.bind(self.lbl_actuator_result, "text", 'Stop not confirmed: {0}', error)

            self._actuator_retrying_stop = True
            try:
                self._run_task(task, on_success=done, on_failure=failed)
            finally:
                self._actuator_retrying_stop = False

    # ── Coding tab ──────────────────────────────────────────────────────

    def _build_coding_tab(self):
        from PyQt5.QtCore import QEvent

        class CodingSection(QGroupBox):
            """Keep a splitter pane tall enough for its wrapped form controls."""
            def event(self, event):
                result = super().event(event)
                if event.type() in (QEvent.Resize, QEvent.LayoutRequest, QEvent.FontChange, QEvent.Show):
                    layout = self.layout()
                    if layout is not None and not getattr(self, "_fitting_minimum", False):
                        self._fitting_minimum = True
                        try:
                            margins = self.contentsMargins()
                            width = max(1, self.width() - margins.left() - margins.right())
                            height = (layout.heightForWidth(width) if layout.hasHeightForWidth()
                                      else layout.sizeHint().height()) + margins.top() + margins.bottom()
                            if self.minimumHeight() != height:
                                self.setMinimumHeight(height)
                        finally:
                            self._fitting_minimum = False
                return result

        tab = QWidget()
        tab_lay = QVBoxLayout(tab)
        tab_lay.setSpacing(12)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        body = QWidget()
        lay = QVBoxLayout(body)
        lay.setSpacing(12)
        scroll.setWidget(body)
        tab_lay.addWidget(scroll)

        intro = ui_language.caption(QLabel(CODING_EXPERIMENTAL_NOTICE))
        intro.setWordWrap(True)
        intro.setStyleSheet("color:#d6a34a; padding:4px;")
        lay.addWidget(intro)

        module_group = ui_language.caption(CodingSection("Vehicle Module Coding"), "title")
        module_lay = QVBoxLayout(module_group)
        module_lay.setSpacing(8)
        selection = ResponsiveRow()
        chassis_row = QHBoxLayout()
        chassis_row.addWidget(ui_language.caption(QLabel("Vehicle:")))
        self.cb_coding_chassis = ConfigComboBox()
        chassis_row.addWidget(self.cb_coding_chassis, 1)
        selection.addLayout(chassis_row)
        module_row = QHBoxLayout()
        module_row.addWidget(ui_language.caption(QLabel("Module:")))
        self.cb_coding_module = ConfigComboBox()
        module_row.addWidget(self.cb_coding_module, 1)
        selection.addLayout(module_row, 1)
        module_lay.addLayout(selection)

        action_row = ResponsiveRow()
        self.btn_read_module_coding = self._op_btn(
            "🔎  Read Settings", "#1e5080", self._on_read_module_coding
        )
        self.btn_write_module_coding = self._op_btn(
            "Write Changes", "#7a4f16", self._on_write_module_coding
        )
        coding_actions = QHBoxLayout()
        coding_actions.addWidget(self.btn_read_module_coding)
        coding_actions.addWidget(self.btn_write_module_coding)
        action_row.addLayout(coding_actions)
        module_lay.addLayout(action_row)

        self.lbl_module_coding = ui_language.caption(QLabel(
            "Connect in normal K-Line mode, choose the vehicle and module, then read it."
        ))
        self.lbl_module_coding.setWordWrap(True)
        self.lbl_module_coding.setStyleSheet("color:#aaa; padding:4px;")
        module_lay.addWidget(self.lbl_module_coding)

        self.chk_coding_advanced = ui_language.caption(QCheckBox("Show advanced options"))
        self.chk_coding_advanced.setChecked(False)
        ui_language.bind(self.chk_coding_advanced, "toolTip", "Shows reviewed equipment-specific settings and technical references. "
            "It does not enable raw-byte editing or unknown module versions.")
        self.txt_coding_search = QLineEdit()
        ui_language.bind(self.txt_coding_search, "placeholderText", "Search settings…")
        self.txt_coding_search.setClearButtonEnabled(True)
        self.txt_coding_search.setMinimumWidth(180)
        action_row.addWidget(self.chk_coding_advanced)
        action_row.addWidget(self.txt_coding_search)
        action_row.addStretch()

        self._coding_controls = {}
        self._coding_rows = {}
        self._coding_notes = {}
        self.coding_settings = QWidget()
        self._coding_settings_layout = QVBoxLayout(self.coding_settings)
        self._coding_settings_layout.setContentsMargins(0, 4, 0, 0)
        self._coding_settings_layout.setSpacing(12)
        module_lay.addWidget(self.coding_settings)
        module_lay.addStretch()
        self.coding_splitter = _PanelSplitter("coding", Qt.Vertical, [170, 330])
        self.coding_splitter.addWidget(module_group)
        lay.addWidget(self.coding_splitter, 1)

        self.chk_coding_advanced.toggled.connect(self._apply_coding_filter)
        self.txt_coding_search.textChanged.connect(self._apply_coding_filter)
        self.cb_coding_chassis.currentTextChanged.connect(
            self._on_coding_chassis_changed)
        self.cb_coding_module.currentIndexChanged.connect(
            self._on_coding_target_changed)
        self.cb_coding_chassis.addItems(("E36", "E38", "E39", "E46"))

        swap_group = ui_language.caption(CodingSection("Transmission Conversion"), "title")
        swap_lay = QVBoxLayout(swap_group)
        swap_lay.setSpacing(8)
        self.lbl_transmission_swap_status = QLabel()
        self.lbl_transmission_swap_status.setWordWrap(True)
        self.lbl_transmission_swap_status.setStyleSheet("color:#bbb; padding:4px;")
        swap_lay.addWidget(self.lbl_transmission_swap_status)
        target_row = ResponsiveRow()
        target_row.addWidget(ui_language.caption(QLabel("Convert the vehicle to:")))
        self.cb_transmission_swap_target = ConfigComboBox()
        ui_language.choice(self.cb_transmission_swap_target, "Manual transmission", "manual")
        ui_language.choice(self.cb_transmission_swap_target, "Automatic transmission", "automatic")
        self.cb_transmission_swap_target.currentIndexChanged.connect(
            self._on_transmission_swap_target_changed)
        target_row.addWidget(self.cb_transmission_swap_target)
        self.btn_transmission_swap_check = self._op_btn(
            "Check Compatibility", "#1e5080", self._on_prepare_transmission_swap
        )
        target_row.addWidget(self.btn_transmission_swap_check)
        swap_lay.addLayout(target_row)

        swap_note = ui_language.caption(QLabel(
            "Compatibility checking is read-only. It identifies the fitted modules and "
            "shows every planned change before anything is written."
        ))
        swap_note.setWordWrap(True)
        swap_note.setStyleSheet("color:#aaa; padding:2px 4px;")
        swap_lay.addWidget(swap_note)

        self.btn_transmission_swap_recover = self._op_btn(
            "Recover Interrupted Conversion…", "#5c4b2c",
            self._on_recover_transmission_swap,
        )
        ui_language.bind(self.btn_transmission_swap_recover, "toolTip", "Loads the newest verified local recovery record for this vehicle, then "
            "lets you finish the reviewed conversion or restore the original coding.")
        target_row.addWidget(self.btn_transmission_swap_recover)
        target_row.addStretch()

        self.transmission_swap_details = _CompactTextEdit()
        self.transmission_swap_details.setReadOnly(True)
        self.transmission_swap_details.setMinimumHeight(64)
        self.transmission_swap_details.setStyleSheet(
            "background:#1a1a1a; color:#d4d4d4; border:1px solid #444; padding:4px;"
        )
        swap_lay.addWidget(self.transmission_swap_details, 1)

        self.chk_transmission_swap_mechanical = ui_language.caption(WrapCheckBox(
            "I confirm the physical transmission swap is complete and the vehicle is "
            "safely parked."))
        self.chk_transmission_swap_mechanical.toggled.connect(
            self._update_transmission_swap_actions)
        confirm_row = ResponsiveRow()
        confirm_row.addWidget(self.chk_transmission_swap_mechanical, 1)
        self.btn_transmission_swap_convert = self._op_btn(
            "Convert to Manual", "#7a4f16", self._on_execute_transmission_swap
        )
        confirm_row.addWidget(self.btn_transmission_swap_convert)
        confirm_row.addStretch()
        swap_lay.addLayout(confirm_row)

        self.lbl_transmission_swap_cycle = ui_language.caption(QLabel(
            "Coding was written and read back. To finish:\n"
            "1. Turn the ignition OFF.\n"
            "2. Wait at least 10 seconds.\n"
            "3. Turn the ignition ON with the engine stopped.\n"
            "4. Confirm the cycle below, then verify the vehicle."
        ))
        self.lbl_transmission_swap_cycle.setWordWrap(True)
        self.lbl_transmission_swap_cycle.setStyleSheet(
            "color:#d6a34a; font-weight:bold; padding:6px;"
        )
        self.chk_transmission_swap_cycle = ui_language.caption(WrapCheckBox(
            "I completed the ignition OFF → 10 seconds → ON cycle."
        ))
        self.chk_transmission_swap_cycle.toggled.connect(
            self._update_transmission_swap_actions)
        self.btn_transmission_swap_verify = self._op_btn(
            "Verify Conversion", "#27632a", self._on_verify_transmission_swap
        )
        for widget in (
                self.lbl_transmission_swap_cycle,
                self.chk_transmission_swap_cycle,
                self.btn_transmission_swap_verify):
            widget.setVisible(False)
            swap_lay.addWidget(widget)
        self.coding_splitter.addWidget(swap_group)
        self.coding_splitter.setStretchFactor(1, 1)
        ui_language.tab(self.tabs, tab, "  Coding  ")
        self._on_coding_chassis_changed()
        self._reset_module_coding()
        self._reset_transmission_swap_plan()
        self._update_transmission_swap_status()

    # ── ECU Info tab ────────────────────────────────────────────────────

    def _fit_info_action_buttons(self):
        buttons = self._info_action_buttons
        size = QSize(max(button.sizeHint().width() for button in buttons),
                     max(max(button.sizeHint().height(), button.minimumHeight()) for button in buttons))
        for button in buttons:
            button.setMinimumSize(size)
            button.setMaximumSize(16777215, 16777215)
        for keys in getattr(self, "_info_field_groups", ()):
            width = max(key.fontMetrics().horizontalAdvance(key.text()) + 6 for key in keys)
            for key in keys:
                key.setFixedWidth(width)

    def _build_info_tab(self):
        tab = QWidget()
        tab_lay = QVBoxLayout(tab)
        tab_lay.setContentsMargins(0, 0, 0, 0)
        self._info_scroll = AdaptivePageScrollArea()
        self._info_scroll.setFrameShape(QScrollArea.NoFrame)
        self._info_body = QWidget()
        lay = QVBoxLayout(self._info_body)
        lay.setContentsMargins(12, 12, 12, 12)
        lay.setSpacing(12)
        self._info_scroll.setWidget(self._info_body)
        tab_lay.addWidget(self._info_scroll)

        self.btn_info = self._op_btn(
            "📋  Read ECU Firmware Info", "#1e5080", self._on_read_info
        )
        ui_language.bind(self.btn_info, "toolTip", "Read identification, firmware and calibration information, programming "
            "records, and DME identity from the connected ECU. This does not write to the ECU.")
        info_actions = ResponsiveRow()
        info_actions.addWidget(self.btn_info)
        info_buttons = [self.btn_info]
        for title, callback, tooltip in (
                ("Copy ECU Info", self._on_copy_ecu_info,
                 "Copy the displayed ECU information and raw identification response "
                 "to the clipboard. Read ECU information first."),
                ("Export ECU Info…", self._on_export_ecu_info,
                 "Save the displayed ECU information and raw identification response "
                 "as a text report. Read ECU information first.")):
            button = self._op_btn(title, "#3d3d3d", callback)
            ui_language.bind(button, "toolTip", tooltip)
            info_actions.addWidget(button)
            info_buttons.append(button)
        self._info_action_buttons = info_buttons
        self._fit_info_action_buttons()
        info_actions.addStretch()
        lay.addLayout(info_actions)

        self._info_labels = {}
        self._info_field_names = {}
        self._info_field_groups = []
        def add_group(title, fields):
            group = ui_language.caption(QGroupBox(title), "title")
            body = QVBoxLayout(group)
            body.setContentsMargins(12, 8, 12, 8)
            body.setSpacing(4)
            keys = []
            pair = None
            for index, field in enumerate(fields):
                key = ui_language.caption(QLabel(f"{field}:"))
                key_font = QFont(key.font())
                key_font.setBold(True)
                key.setFont(key_font)
                key.setStyleSheet("color:#aaa;")
                key.setWordWrap(True)
                value = QLabel("—")
                value.setWordWrap(True)
                value.setTextFormat(Qt.RichText)
                value.setStyleSheet("color:#e0e0e0;")
                form = ResponsiveRow()
                form.setContentsMargins(0, 0, 0, 0)
                form.setSpacing(12)
                form.addWidget(key, alignment=Qt.AlignTop)
                form.addWidget(value, 1, Qt.AlignTop)
                if field in ("First AIF Record", "BMW DATEN Lineage"):
                    body.addLayout(form)
                else:
                    if index % 2 == 0:
                        pair = ResponsiveRow()
                        body.addLayout(pair)
                    pair.addLayout(form, 1)
                self._info_labels[field] = value
                self._info_field_names[field] = key
                keys.append(key)
            self._info_field_groups.append(keys)
            lay.addWidget(group)
            return group

        add_group("Software", [
            "ECU Family", "Reported ECU Identifier", "BMW Program Part Number",
            "Calibration ID", "Program / Calibration Match", "Reported BMW Part Number",
        ])
        add_group("BMW Programming Record", [
            "Current AIF Record", "Recorded ZB / ZUSB", "AIF Record Date",
            "Recorded Software Number", "Recording Authority Number",
            "Programming Count", "First AIF Record", "BMW DATEN Lineage",
        ])
        add_group("DME Identity", [
            "VIN", "DME Production Serial", "EWS2 ISN", "Transmission Mode",
            "ECU Number", "ISN Data",
        ])
        for field in ("ECU Number", "ISN Data", "Reported BMW Part Number"):
            self._info_field_names[field].hide()
            self._info_labels[field].hide()

        self._info_supply_group = add_group("Supply Voltages", ["Battery Voltage", "Ignition Supply Voltage"])
        self._info_supply_group.hide()
        for field in ("Battery Voltage", "Ignition Supply Voltage"):
            self._info_field_names[field].hide()
            self._info_labels[field].hide()

        self.btn_show_technical_info = ui_language.caption(QPushButton("Show Technical Details"))
        self.btn_show_technical_info.setCheckable(True)
        lay.addWidget(self.btn_show_technical_info)
        self.technical_info_group = add_group("Technical Details", [
            "BMW Hardware Number", "Coding Index", "Diagnostic Index", "Bus Index",
            "Software Index", "Change Index", "Manufacturing Week / Year",
            "Supplier Number", "Flash Command-Set Driver",
        ])
        self.technical_info_group.hide()
        def toggle_technical_info(shown):
            self.technical_info_group.setVisible(shown)
            ui_language.bind(self.btn_show_technical_info, "text",
                "Hide Technical Details" if shown else "Show Technical Details")
        self.btn_show_technical_info.toggled.connect(toggle_technical_info)

        self.btn_show_raw_ident = ui_language.caption(QPushButton("Show Raw Identification Response"))
        self.btn_show_raw_ident.clicked.connect(self._on_show_raw_ident)
        self.technical_info_group.layout().addWidget(self.btn_show_raw_ident)

        self.raw_ident_view = _CompactTextEdit()
        self.raw_ident_view.setReadOnly(True)
        self.raw_ident_view.setFont(monospace_font(self))
        self.raw_ident_view.setMaximumHeight(4 * self.raw_ident_view.fontMetrics().lineSpacing() + 12)
        ui_language.bind(self.raw_ident_view, "placeholderText", "Exact bytes as received from the DS2 identification command (0x00) — "
            "shown as-is, with no assumed field meaning.")
        self.raw_ident_view.hide()
        self.technical_info_group.layout().addWidget(self.raw_ident_view)

        lay.addStretch()
        self._fit_info_action_buttons()
        ui_language.tab(self.tabs, tab, "  ECU Info  ")

    def _on_show_raw_ident(self):
        self.raw_ident_view.setPlainText(self._last_ident_raw.hex(" ").upper())
        self.raw_ident_view.show()

    def _ecu_info_report(self):
        from PyQt5.QtGui import QTextDocument
        if not self._last_ident_raw and not self._is_ms42_ms43():
            QMessageBox.information(self, ui_language.tr("ECU Info"), ui_language.tr("Read ECU information first."))
            return None
        lines = ["BimmerStein ECU Info", datetime.datetime.now(
            datetime.timezone.utc).isoformat(timespec="seconds"), ""]
        for name, label in self._info_labels.items():
            if self._info_field_names[name].isHidden():
                continue
            document = QTextDocument()
            document.setHtml(label.text())
            lines.append(f"{self._info_field_names[name].text()} {document.toPlainText()}")
        if self._is_ms42_ms43():
            from ms42_ms43_diagnostics import format_aif_record
            records = getattr(self, "_ms42_ms43_identity_info", {}).get("aif_records", ())
            if records:
                lines.extend(("", "Programming history:"))
                lines.extend(format_aif_record(record) for record in records)
        lines.extend(("", f"Raw IDENT: {self._last_ident_raw.hex(' ').upper()}"))
        return "\n".join(lines)

    def _on_copy_ecu_info(self):
        report = self._ecu_info_report()
        if report is not None:
            QGuiApplication.clipboard().setText(report)
            self._log("ECU Info copied.", "ok")

    def _on_export_ecu_info(self):
        report = self._ecu_info_report()
        if report is None:
            return
        path, _ = QFileDialog.getSaveFileName(
            self, ui_language.tr("Export ECU Info"), "ecu-info.txt", ui_language.file_filters("Text Files (*.txt)"))
        if path:
            try:
                Path(path).write_text(report, encoding="utf-8")
            except OSError as error:
                QMessageBox.warning(self, ui_language.tr("Report Not Saved"), ui_language.operator_message(error))

    # -------------------------------------------------------------------
    # Connection
    # -------------------------------------------------------------------

    @staticmethod
    def _populate_port_combo(combo, ports):
        """Refresh one independent COM selector while preserving its selection."""
        previous = combo.currentText()
        combo.blockSignals(True)
        combo.clear()
        for port in ports:
            combo.addItem(port)
        if not ports:
            ui_language.choice(combo, "(no ports found)", None)
        elif previous in ports:
            combo.setCurrentText(previous)
        combo.blockSignals(False)
        return previous, combo.currentText()

    def _refresh_ports(self):
        ports = DS2Interface.list_ports()
        previous, current = self._populate_port_combo(self.cb_port, ports)
        if current != previous:
            self._on_port_selection_changed(self.cb_port.currentText())
        if hasattr(self, "cb_bsl_port"):
            previous_bsl, current_bsl = self._populate_port_combo(self.cb_bsl_port, ports)
            if current_bsl != previous_bsl:
                self._invalidate_bsl_plan()

    def _on_port_selection_changed(self, port):
        if self._ds2 is None:
            self._d2xx_checked = False
            self._d2xx_ok = False
            self._update_d2xx_warning()
            if hasattr(self, "lbl_transfer_mode"):
                self._update_transfer_mode()

    def _update_d2xx_warning(self):
        if hasattr(self, "_d2xx_warn"):
            if not self._d2xx_checked:
                ui_language.bind(self._d2xx_warn, "text", "D2XX fast-transfer availability will be confirmed when this adapter connects.")
                self._d2xx_warn.setStyleSheet("color:#888;")
                self._d2xx_warn.setVisible(True)
            elif not self._d2xx_ok:
                ui_language.bind(self._d2xx_warn, "text", "⚠ D2XX could not open this FTDI adapter. Native fast DS2 is unavailable; "
                    "stock-ECU transfers will use the reliable 9600-baud path.")
                self._d2xx_warn.setStyleSheet("color:#e8c46a;")
                self._d2xx_warn.setVisible(True)
            else:
                self._d2xx_warn.setVisible(False)

    def _on_connect_toggle(self, checked):
        if self._connect_attempt is not None:
            self._cancel_connect()
            return
        if checked:
            self._connect()
        else:
            if self._disconnect() is False:
                signals_were_blocked = self.btn_connect.blockSignals(True)
                try:
                    self.btn_connect.setChecked(True)
                    ui_language.bind(self.btn_connect, "text", "Disconnect")
                finally:
                    self.btn_connect.blockSignals(signals_were_blocked)

    def _calguard_boot_requested(self):
        return bool(
            getattr(self, "rb_recovery_boot", None)
            and self.rb_recovery_boot.isChecked()
            and self.tabs.currentIndex() == self._flash_tab_index
        )

    def _calguard_boot_session_active(self):
        session = getattr(self, "_softbsl_boot_session", None)
        return bool(session is not None and session.is_open)

    def _connect(self):
        if self._connect_pending is not None:
            self._log("The previous connection is still closing; its port remains reserved.", "warn")
            return
        port = self.cb_port.currentText()
        if not port or port.startswith("("):
            QMessageBox.warning(self, ui_language.tr("No Serial Port"), ui_language.tr("Select a valid serial port."))
            self.btn_connect.setChecked(False)
            return
        if self._calguard_boot_requested():
            self._connect_calguard_boot(port)
            return
        try:
            self._port_owner.acquire("flasher")
        except PortBusyError as e:
            QMessageBox.warning(self, ui_language.tr("Port Busy"),
                                ui_language.tr("The serial port is held by '{0}'. Finish that operation before connecting.", e.holder))
            self.btn_connect.setChecked(False)
            return
        self._start_session_log()
        self._log(OperatorText('Opening {0} for BMW DS2 (9600 8E2, no init)…', port))
        connect_attempt = SimpleNamespace(
            cancelled=threading.Event(), deadline=time.monotonic() + CONNECT_TIMEOUT_S,
            ds2=None, worker=None, cleanup_error=None)
        self._connect_attempt = self._connect_pending = connect_attempt
        direct_tap = self.chk_direct_tap.isChecked()
        self._connection_echo = not direct_tap
        self._connection_port = port
        if direct_tap:
            self._log("Direct-tap mode: full-duplex, no K-Line echo expected.")

        def check_operation():
            if connect_attempt.cancelled.is_set():
                raise DS2Error("Connection cancelled.")
            if time.monotonic() >= connect_attempt.deadline:
                raise DS2Error("Connection timed out after 30 seconds.")

        def task(log_fn, progress_fn):
            ds2 = None
            try:
                check_operation()
                ds2 = DS2Interface(
                    port=port, baud=9600, verbose=False, echo=not direct_tap)
                connect_attempt.ds2 = ds2
                ds2.operation_check = check_operation
                check_operation()
                progress_fn(0, 1, f"Opening {port}")
                ds2.open()
                transport = getattr(ds2, "transport_name", None) or "serial"
                log_fn(OperatorText('Port {0} open via {1} (DS2 9600 8E2)', port, transport))
                log_fn("Identifying ECU (DS2 0x00)…")
                progress_fn(0, 1, "Identifying ECU")
                try:
                    ident = ds2.identify()
                except DS2Error:
                    check_operation()
                    ident = b""
                if not ecu_info.resolve_live_variants(bytes(ident[:7]).decode("ascii", errors="ignore"))[1]:
                    ds2 = ms42_ms43.detect_connected(ds2, ident=ident)
                    connect_attempt.ds2 = ds2
                    if getattr(ds2, "family", None) in ms42_ms43_image.PROFILES:
                        info = ds2.identify(require_history=False)
                        return ds2, info
                check_operation()
                progress_fn(0, 1, "Reading ECU connection details")
                cal_id = ""
                try:
                    raw = bytes(ds2.read_mem(ecu_info.CAL_ID_ADDR, ecu_info.CAL_ID_LEN))
                    cal_id = raw.decode("ascii") if raw.isdigit() else ""
                except Exception:
                    check_operation()
                program_compatibility_id = ""
                try:
                    program_ids = [
                        bytes(ds2.read_mem(address ^ 0x4000, 4))
                        for address in FIRMWARE_COMPAT_PROGRAM_ADDRS
                    ]
                    if (all(len(value) == 4 and value.isdigit() for value in program_ids)
                            and len(set(program_ids)) == 1):
                        program_compatibility_id = program_ids[0].decode("ascii")
                except Exception:
                    check_operation()
                calibration_compatibility_id = ""
                try:
                    calibration_ids = [
                        bytes(ds2.read_mem(address ^ 0x4000, 4))
                        for address in FIRMWARE_COMPAT_CAL_ADDRS
                    ]
                    if (all(len(value) == 4 and value.isdigit() for value in calibration_ids)
                            and len(set(calibration_ids)) == 1):
                        calibration_compatibility_id = calibration_ids[0].decode("ascii")
                except Exception:
                    check_operation()
                vin = ""
                try:
                    vin = ds2.read_vin()
                except Exception:
                    check_operation()
                # Detect MS41.3 from the PROGRAM-region SS1v2 signature (survives a tune/cal
                # reflash), NOT the cal-resident ABHISHEK marker a custom tune wipes.
                ecu_id = bytes(ident[:7]).decode("ascii", errors="ignore")
                try:
                    program_signature = bytes(ds2.read_mem(
                        SS1V2_PROG_SIG_ADDR ^ 0x4000, len(SS1V2_PROG_SIG)))
                except Exception:
                    check_operation()
                    program_signature = b""
                live_variants = ecu_info.resolve_live_variants(
                    ecu_id,
                    cal_id=cal_id,
                    program_part=ecu_id,
                    program_compat=program_compatibility_id,
                    calibration_compat=calibration_compatibility_id,
                    program_signature=program_signature,
                )
                prog_is_ms41_3 = live_variants[1] == "MS41.3"
                program_variant = live_variants[1]
                if getattr(ds2, "ms41_identity_unconfirmed", False) and not program_variant:
                    raise DS2Error("ECU family could not be confirmed from its program. Nothing was written.")
                # Soft-BSL bank marker + flash chip signature — read-only, no agent, safe on a
                # normally-running ECU. Used to decide whether the Fast checkbox can be offered
                # and to render an accurate chip label.
                softbsl_marker_raw = b""
                try:
                    softbsl_marker_raw = ds2.read_mem(
                        ecu_info.BANK_MARKER_ADDR, ecu_info.BANK_MARKER_LEN)
                except Exception:
                    check_operation()
                door_version = None
                softbsl_hook_check_failed = False
                if ecu_info.decode_bank_marker(softbsl_marker_raw):
                    try:
                        door_version = live_persistent_door_version(ds2.read_mem, program_variant)
                    except Exception as error:
                        check_operation()
                        softbsl_hook_check_failed = True
                        log_fn(
                            OperatorText('Soft-BSL loader marker is present, but the normal-mode 0x2A hook could not be confirmed ({0}). Automatic transfers will use DS2.', error), "warn")
                    if not door_version and not softbsl_hook_check_failed:
                        log_fn(
                            "Soft-BSL loader marker is present without the complete 0x2A "
                            "program hook. Automatic transfers will use DS2.", "warn")
                calguard_recovery_ready = False
                normal_entry = False
                pending = self._ms41_clear_pending(ecu_id)
                if pending and door_version == "V4":
                    entry = softbsl_service.probe_ms41_entry(ds2, log_fn)
                    calguard_recovery_ready = entry == "direct"
                    normal_entry = entry == "normal"
                elif pending or not door_version:
                    calguard_recovery_ready = softbsl_service.calguard_recovery_ready(
                        ds2, log_fn)
                chip_sig_for_fast = b""
                try:
                    chip_sig_for_fast = ds2.read_mem(
                        ecu_info.DRV_SIG_ADDR, ecu_info.DRV_SIG_LEN)
                except Exception:
                    check_operation()
                new_fields = self._read_new_info_fields(
                    ds2, log_fn, ident, program_variant)
                identity_source = self._read_live_identity_source(ds2, log_fn)
                check_operation()
                return (ds2, ident, cal_id, vin, prog_is_ms41_3, new_fields,
                        softbsl_marker_raw, chip_sig_for_fast, identity_source,
                        bool(door_version), program_compatibility_id,
                        calibration_compatibility_id, calguard_recovery_ready,
                        door_version, normal_entry, live_variants)
            except Exception:
                # The provisional transport belongs to this worker until every
                # connect-time probe succeeds. Keep PortOwner held while close()
                # runs so no other GUI route can race the same physical handle.
                if ds2 is not None:
                    progress_fn(0, 1, "Closing connection")
                    try:
                        ds2.close()
                    except Exception as close_error:
                        connect_attempt.cleanup_error = close_error
                        log_fn(
                            OperatorText('Failed connection cleanup reported: {0}', close_error),
                            "warn",
                        )
                raise

        def on_success(result):
            if (self._closing or self._connect_attempt is not connect_attempt
                    or connect_attempt.cancelled.is_set()
                    or time.monotonic() >= connect_attempt.deadline):
                if self._connect_attempt is connect_attempt:
                    self._cancel_connect("Connection timed out after 30 seconds.")
                # Success may have been queued just before Cancel. The handle is still
                # worker-owned; even a blocking close must stay off the GUI thread.
                connect_attempt.worker.discard_result(result)
                return
            self._connect_attempt = self._connect_pending = None
            self._ds2, *details = result
            self._ds2.operation_check = None
            self._on_connected(*details)

        def on_failure(error):
            if self._connect_pending is not connect_attempt:
                return
            if self._closing or self._connect_attempt is not connect_attempt:
                self._finish_connect_cleanup(connect_attempt, connect_attempt.cleanup_error)
                return
            self._connect_attempt = None
            if connect_attempt.cleanup_error is not None:
                self._log(OperatorText('Connection cleanup failed: {0}. The port remains reserved; the application can be closed.', connect_attempt.cleanup_error), "error")
                return
            self._connect_pending = None
            self._on_connect_failed(error)

        try:
            self._run_task(
                task,
                on_success=on_success,
                on_failure=on_failure,
            )
        except Exception:
            if self._connect_attempt is connect_attempt:
                self._connect_attempt = self._connect_pending = None
                self._port_owner.release("flasher")
            raise
        worker = self._worker
        if self._connect_attempt is connect_attempt and worker is not None:
            QTimer.singleShot(
                10000,
                lambda: self._on_connect_still_waiting(
                    connect_attempt, worker, port),
            )
            QTimer.singleShot(
                max(0, int((connect_attempt.deadline - time.monotonic()) * 1000)),
                lambda: self._on_connect_timeout(connect_attempt, worker),
            )

    def _on_connect_still_waiting(self, connect_attempt, worker, port):
        """Report a slow driver/ECU without releasing its reserved port."""
        if (self._connect_attempt is not connect_attempt
                or self._worker is not worker or not worker.isRunning()):
            return
        stage = self.progress_label.text().strip()
        stage_note = f" Current stage: {stage}." if stage else ""
        message = (
            f"Still waiting for {port} / ECU response.{stage_note} "
            "The port remains reserved; choose Cancel to stop this connection."
        )
        self.progress_label.setText(message)
        self._log(message, "warn")

    def _on_connect_timeout(self, attempt, worker):
        if self._connect_attempt is attempt and self._worker is worker:
            self._cancel_connect("Connection timed out after 30 seconds.")

    def _cancel_connect(self, message="Connection cancelled."):
        attempt = self._connect_attempt
        if attempt is None:
            return
        attempt.cancelled.set()
        self._connect_attempt = None
        if self._worker is attempt.worker:
            self._worker = None
            self._task_busy = False
        self.progress_bar.setVisible(False)
        self.progress_label.setText(message + " Waiting for driver cleanup; you can close the app.")
        self._log(message, "warn")
        self.btn_connect.setChecked(False)
        self._set_all_buttons_enabled(not self._task_busy)
        cancel_io = getattr(attempt.ds2, "cancel_pending_io", None)
        if cancel_io is not None:
            def cancel():
                try:
                    cancel_io()
                except Exception:
                    pass
            threading.Thread(target=cancel, daemon=True).start()

    def _finish_connect_cleanup(self, attempt, error=None):
        if self._connect_pending is not attempt:
            return
        if error is not None:
            attempt.cleanup_error = error
            if not self._closing:
                self._log(OperatorText('Connection cleanup failed: {0}. The port remains reserved; the application can be closed.', error), "error")
            return
        self._connect_pending = None
        self._port_owner.release("flasher")
        self._connection_port = None
        if self._worker is attempt.worker:
            self._worker = None
        if not self._closing:
            ui_language.bind(self.btn_connect, "text", "Connect")
            self.btn_connect.setChecked(False)
            if not self._task_busy:
                self.progress_label.setText("")
            self._log("Connection cleanup completed. Connect is available again.", "info")
            self._set_all_buttons_enabled(not self._task_busy)

    def _connect_calguard_boot(self, port):
        if self.chk_direct_tap.isChecked():
            QMessageBox.warning(
                self,
                ui_language.tr("K-Line Required"),
                ui_language.tr("CalGuard boot recovery currently uses the "
                "echoing K-Line Soft-BSL transport. Uncheck Direct tap and retry."),
            )
            self.btn_connect.setChecked(False)
            return
        if QMessageBox.question(
                self,
                ui_language.tr("Arm CalGuard Boot Recovery"),
                ui_language.tr("Confirm the ECU ignition is OFF.\n\n"
                "After choosing Yes, watch the log for the armed message and turn "
                "ignition ON. The tool will send the CalGuard token for up to 15 seconds "
                "and retain the Soft-BSL RAM agent after acknowledgement. The preserved "
                "boot flash driver will select the correct Intel or AMD RAM agent."),
                QMessageBox.Yes | QMessageBox.Cancel,
                QMessageBox.Cancel,
        ) != QMessageBox.Yes:
            self.btn_connect.setChecked(False)
            return
        try:
            self._port_owner.acquire("softbsl")
        except PortBusyError as error:
            QMessageBox.warning(
                self,
                ui_language.tr("Port Busy"),
                ui_language.tr("The serial port is held by '{0}'. Finish that operation before arming CalGuard recovery.", error.holder),
            )
            self.btn_connect.setChecked(False)
            return

        self._connection_echo = True
        self._connection_port = port
        self._log(
            OperatorText('Arming CalGuard boot recovery on {0}; keep ignition OFF until prompted in the log.', port),
            "warn",
        )

        def task(log_fn, progress_fn):
            progress_fn(0, 1, "Waiting for CalGuard key-on acknowledgement")
            return softbsl_service.open_boot_recovery(
                port,
                log_fn,
                baud="high",
                timeout=15.0,
            )

        self._run_task(
            task,
            on_success=self._on_calguard_boot_connected,
            on_failure=self._on_calguard_boot_connect_failed,
        )

    def _on_calguard_boot_connected(self, session):
        self._softbsl_boot_session = session
        self._ecu_softbsl_marker = getattr(session, "bank_marker", None)
        self._ecu_chip_sig = bytes(
            getattr(session, "driver_signature", b"") or b"")
        ui_language.bind(self._flash_chip_note, "text",
            self._flash_chip_label_text(self._ecu_chip_sig))
        self._d2xx_checked = True
        self._d2xx_ok = True
        self._update_d2xx_warning()
        self._start_session_log()
        ui_language.bind(self.lbl_status, "text", "● Connected (CalGuard Recovery)")
        self.lbl_status.setStyleSheet("color:#5f5; font-weight:bold;")
        ui_language.bind(self.lbl_variant, "text", "Soft-BSL recovery")
        ui_language.bind(self.btn_connect, "text", "Disconnect")
        self._update_transfer_mode()
        self._set_calguard_boot_buttons_enabled()
        self._log(
            "CalGuard acknowledged the key-on token and the Soft-BSL RAM agent is "
            "retained. Full-ROM recovery is available immediately; tune writes remain "
            "gated by the live program compatibility evidence.",
            "ok",
        )

    def _on_calguard_boot_connect_failed(self, error):
        self._softbsl_boot_session = None
        self._port_owner.release("softbsl")
        self._connection_port = None
        self._d2xx_checked = False
        self._d2xx_ok = False
        self._update_d2xx_warning()
        self.btn_connect.setChecked(False)
        ui_language.bind(self.btn_connect, "text", "Connect")
        self._log(OperatorText('CalGuard boot recovery connection failed: {0}', error), "error")
        QMessageBox.critical(
            self,
            ui_language.tr("CalGuard Boot Recovery Failed"),
            ui_language.tr('{0}\n\nNothing was erased or written.', error),
        )

    def _disconnect(self, *, keep_session_log=False):
        if self._is_ms42_ms43() and not self._ms42_ms43_confirm_disconnect():
            return False
        if self._actuator_stop_event is not None:
            self._on_stop_actuator()
            return False
        if self._actuator_cleanup_pending:
            if self._task_busy:
                return False
            answer = QMessageBox.warning(
                self, ui_language.tr("Actuator Stop Unconfirmed"),
                ui_language.tr("The ECU did not confirm that the output test stopped. "
                "Switch ECU ignition OFF before disconnecting.\n\n"
                "Disconnect after switching ignition OFF?"),
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
            if answer != QMessageBox.Yes:
                return False
            self._actuator_cleanup_pending = False
            self._log("Abandoning the actuator session after operator confirmation "
                      "of ignition OFF; ECU output stop remains unconfirmed.", "warn")
        if self._pending_eeprom_recovery() is not None:
            QMessageBox.critical(
                self,
                ui_language.tr("EEPROM Recovery Session Still Active"),
                ui_language.tr("The EEPROM commit state is unresolved. Keep ignition ON and use "
                "Resolve Pending Write before disconnecting."),
            )
            return False
        if not self._on_roughness_stop():
            if self._roughness_poller.is_running:
                QMessageBox.warning(
                    self, ui_language.tr("Roughness Still Stopping"),
                    ui_language.tr("Wait for the roughness session to finish, then disconnect."))
                return False
            answer = QMessageBox.warning(
                self, ui_language.tr("Roughness Stop Unconfirmed"),
                ui_language.tr("The ECU did not confirm that the roughness session stopped. "
                "Use Retry Stop, or switch ECU ignition OFF before disconnecting.\n\n"
                "Disconnect after switching ignition OFF?"),
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
            if answer != QMessageBox.Yes:
                return False
            self._roughness_poller = None
            self._roughness_stopping = False
            self._log("Abandoning the roughness session after operator confirmation "
                      "of ignition OFF; ECU stop remains unconfirmed.", "warn")
        self._on_live_stop()
        boot_session = getattr(self, "_softbsl_boot_session", None)
        if boot_session is not None:
            if boot_session.is_open:
                try:
                    safe = softbsl_service.close_boot_recovery(
                        boot_session, self._log)
                except Exception as error:
                    safe = False
                    self._log(
                        OperatorText('CalGuard recovery disconnect failed: {0}', error), "error")
                if not safe:
                    signals_were_blocked = self.btn_connect.blockSignals(True)
                    try:
                        self.btn_connect.setChecked(True)
                        ui_language.bind(self.btn_connect, "text", "Disconnect")
                    finally:
                        self.btn_connect.blockSignals(signals_were_blocked)
                    QMessageBox.critical(
                        self,
                        ui_language.tr("Recovery Session Still Active"),
                        ui_language.tr("The ECU could not be confirmed back at E740=0, so the retained "
                        "Soft-BSL session was not closed. Keep ignition ON and retry the "
                        "recovery operation or disconnect."),
                    )
                    return False
            self._softbsl_boot_session = None
            self._port_owner.release("softbsl")
        if getattr(self, "_ds2", None):
            try:
                self._ds2.close()
            except Exception:
                pass
            self._ds2 = None
        if (self._port_owner.owner == "softbsl"
                and self._softbsl_write_recovery is None):
            self._port_owner.release("softbsl")
        self._port_owner.release("flasher")
        self._connection_port = None
        # Preserve the detected firmware version while Soft-BSL releases the DS2 port.
        self._softbsl_last_version = self._ecu_patch_version()
        self._reset_disconnected_ecu()
        if not keep_session_log:
            self._end_session_log()
        self._set_all_buttons_enabled(True)
        self._log("Disconnected", "warn")
        return True

    def _reset_disconnected_ecu(self):
        """Retire live data on the GUI thread, including after a failed port handoff."""
        self._ecu_variant         = None
        self._ecu_program_variant = None
        self._ecu_id              = None
        self._refresh_live_channels()
        self._refresh_actuator_tests()
        self._ecu_cal_id          = None
        self._ecu_program_compatibility_id = None
        self._ecu_vin             = None
        self._ecu_softbsl_marker  = None
        self._ecu_softbsl_hook_present = False
        self._ms41_v4_session = None
        self._ms41_normal_entry = False
        self._ecu_calguard_recovery_ready = False
        self._last_ident_raw = b""
        self._clear_info_labels()
        self.raw_ident_view.hide()
        self._reset_crossbank_source()
        self._ecu_chip_sig        = b""
        ui_language.bind(self._flash_chip_note, "text", self._flash_chip_label_text(b""))
        self._update_transfer_mode()
        self._session_backup_read = False
        self._last_full_read      = None   # clear cached boot evidence / identity source
        self._last_full_read_key  = None
        if hasattr(self, "_config_live_values_read"):
            self._reset_live_config_state()
        self._ecu_identity_source = None
        self._identity_boot_data = None
        self._identity_sector_data = None
        self._identity_sector_off = None
        self._identity_cache_key = None
        self._identity_cache_time = None
        self._identity_isn = None
        self._identity_isn_key = None
        if hasattr(self, "id_vin_current"):
            self._clear_identity_tab_state()
        self._reset_ecu_diagnostics(False)
        ui_language.bind(self.lbl_status, "text", "● Disconnected")
        self.lbl_status.setStyleSheet("color:#999; font-weight:bold;")
        ui_language.bind(self.lbl_observed_rate, "text", "Observed link: —")
        self.lbl_variant.setText("")
        ui_language.bind(self.btn_connect, "text", "Connect")
        self.btn_connect.setChecked(False)
        self._update_softbsl_install_options()
        self._restore_ms41_labels()

    def _reset_ecu_diagnostics(self, connected):
        self._clear_adaptation_measurements()
        self._reset_diag_scan(connected)
        self._reset_module_coding()
        self._reset_transmission_swap_plan()
        ui_language.bind(self.lbl_module_coding, "text", "Connect in normal K-Line mode, choose the vehicle and module, then read it.")

    def _clear_info_labels(self, *, keep_family=False):
        for field, label in self._info_labels.items():
            if keep_family and field == "ECU Family":
                continue
            label.setText("—")
            label.setToolTip("")
        self.raw_ident_view.clear()

    @staticmethod
    def _same_bank_identity(first, second):
        """Compare the production and AIF bytes in either full or sparse reads."""
        if first is None or second is None:
            return first is second
        return all(first[lo:hi] == second[lo:hi] for lo, hi in identity.IDENTITY_GRAFT_RANGES)

    @staticmethod
    def _read_live_identity_source(ds2, log_fn):
        """Read the live production identity and AIF bytes needed for a graft.

        These stock-DS2 reads replace the need for a complete 256 KB ROM read.
        """
        try:
            production = ds2.read_mem(
                identity.PRODUCTION_OFF ^ 0x4000,
                identity.PRODUCTION_END - identity.PRODUCTION_OFF,
            )
            aif = ds2.read_memory_range(
                identity.AIF_OFF ^ 0x4000,
                identity.AIF_END - identity.AIF_OFF,
            )
            if (len(production) != identity.PRODUCTION_END - identity.PRODUCTION_OFF
                    or len(aif) != identity.AIF_END - identity.AIF_OFF):
                raise ValueError("short identity read")
            source = bytearray(b"\xFF" * 0x6100)
            source[identity.PRODUCTION_OFF:identity.PRODUCTION_END] = production
            source[identity.AIF_OFF:identity.AIF_END] = aif
            info = identity.decode_identity(bytes(source))
            if not info.serial or not info.isn4:
                raise ValueError("live serial/ISN is invalid")
            return bytes(source)
        except Exception as error:
            log_fn(OperatorText('Live identity/AIF preservation snapshot failed: {0}', error), "warn")
            return None

    def _on_connected(self, ident=b"", cal_id="", vin="", prog_is_ms41_3=False, new_fields=None,
                     softbsl_marker_raw=b"", chip_sig=b"", identity_source=None,
                     softbsl_hook_present=False, program_compatibility_id="",
                     calibration_compatibility_id="", calguard_recovery_ready=False,
                     door_version=None, normal_entry=False, live_variants=None):
        self._invalidate_current_full_read()
        if self._softbsl_xbank_base_origin == "top" or self.chk_xbank_preserve_identity.isChecked():
            self._reset_crossbank_source()
        if self._is_ms42_ms43():
            return self._ms42_ms43_connected(ident)
        self._restore_ms41_labels()
        self._reset_live_config_state()
        self._clear_info_labels()
        self._clear_adaptation_measurements()
        self._d2xx_checked = True
        self._d2xx_ok = bool(self._ds2 and getattr(self._ds2, "uses_d2xx", False))
        self._update_d2xx_warning()
        self._ecu_identity_source = bytes(identity_source) if identity_source else None
        self._ecu_softbsl_marker = ecu_info.decode_bank_marker(softbsl_marker_raw)
        self._ecu_softbsl_hook_present = bool(softbsl_hook_present)
        self._ecu_calguard_recovery_ready = bool(calguard_recovery_ready)
        self._ecu_chip_sig = chip_sig
        ui_language.bind(self._flash_chip_note, "text", self._flash_chip_label_text(chip_sig))
        self._update_transfer_mode()
        if not self._log_file:
            self._start_session_log()
        ui_language.bind(self.lbl_status, "text", "● Connected (DS2)")
        self.lbl_status.setStyleSheet("color:#5f5; font-weight:bold;")
        if self._ds2 is not None and getattr(self._ds2, "baud", None):
            self._show_transfer_rate(int(self._ds2.baud), "DS2 connection")
        ui_language.bind(self.btn_connect, "text", "Disconnect")
        self._set_ds2_buttons_enabled()
        self._log("Connected via DS2 — identify OK.", "ok")
        self._log(ecu_info.bank_identification(self._ecu_softbsl_marker, chip_sig), "ok")
        if self._ecu_calguard_recovery_ready:
            self._log(
                "CalGuard recovery listener detected; Automatic will use direct "
                "Soft-BSL 0x5A entry.", "ok")
        try:
            parsed_id, parsed_variant = _populate_ecu_info(ident, self._info_labels)
            if parsed_id:
                self._ecu_id = parsed_id
                self._log(OperatorText('ECU ID: {0}', parsed_id), "ok")
            if cal_id:
                self._ecu_cal_id = cal_id
                self._info_labels["Calibration ID"].setText(
                    ecu_info.format_calibration_id(cal_id))
            self._ecu_program_compatibility_id = program_compatibility_id or None
            cal_variant, program_variant, consistent = live_variants or (None, None, False)
            if cal_variant or program_variant:
                self._info_labels["ECU Family"].setText(
                    ecu_info.format_family(cal_variant, program_variant, consistent))
            self._info_labels["Program / Calibration Match"].setText(
                ecu_info.format_program_calibration_match(
                    program_compatibility_id, calibration_compatibility_id))
            if program_variant:
                self._ecu_program_variant = program_variant
            if cal_variant and program_variant and not consistent:
                parsed_variant = None
            elif cal_variant or program_variant:
                parsed_variant = program_variant or cal_variant
            # MS41.3 program marker — resolves the MS41.2 / MS41.3 ambiguity that
            # ECU ID alone can't handle (some MS41.3 ECUs still report "1406464").
            if prog_is_ms41_3 and live_variants is None:
                self._ecu_program_variant = "MS41.3"
                parsed_variant = "MS41.3"
                self._info_labels["ECU Family"].setText(ecu_info.format_family(None, parsed_variant))
                self._log("MS41.3 program firmware detected (SS1v2 program signature).", "ok")
            if parsed_variant:
                self._ecu_variant = parsed_variant
                self._log(OperatorText('Variant: {0}  |  CAL ID: {1}', parsed_variant, cal_id or '?'), "ok")
        except Exception:
            pass
        if vin:
            self._ecu_vin = vin
            self._info_labels["VIN"].setText(vin)
            self._log(OperatorText('VIN: {0}', vin), "ok")
        else:
            ui_language.bind(self._info_labels["VIN"], "text", "Not programmed in ECU")
        self._last_ident_raw = ident
        self.raw_ident_view.setPlainText(ident.hex(" ").upper())
        self._ms41_v4_session = (
            (self._ds2, self._identity_connection_key(), ident) if door_version == "V4" else None)
        self._ms41_normal_entry = normal_entry
        self._reset_diag_scan(True)
        for key, val in (new_fields or {}).items():
            self._info_labels[key].setText(val)
        family = self._ecu_variant or (live_variants or (None, None, False))[1]
        _populate_aif_info(
            self._ecu_identity_source,
            family,
            (new_fields or {}).get("BMW Program Part Number", ""),
            self._info_labels,
        )
        self._refresh_actuator_tests()
        self._set_roughness_buttons_enabled()
        self._update_softbsl_install_options()
        self._update_config_buttons()
        self._update_eeprom_buttons()
        self._refresh_transmission_recovery_quarantine(
            ident, announce=True)
        self._refresh_live_channels()
        self._set_live_buttons_enabled(self._ds2 is not None)

    def _set_ds2_buttons_enabled(self):
        """Enable the normal DS2 controls after a successful connection."""
        if self._is_ms42_ms43():
            return self._ms42_ms43_controls()
        for b in (self.btn_scan_modules, self.btn_read_dtc, self.btn_clear_dtc,
                  self.btn_export_dtc,
                  self.btn_info, self.btn_read_tune, self.btn_read_full,
                  self.btn_id_read_ecu, self.btn_softbsl_install):
            b.setEnabled(True)
        self.cb_diag_module.setEnabled(True)
        self.cb_diag_profile.setEnabled(True)
        self.btn_id_read_flash_ecu.setEnabled(self._fast_read_available())
        ui_language.bind(self.btn_id_read_flash_ecu, "toolTip", "Requires the installed Soft-BSL loader and its normal-mode 0x2A hook. "
            "Reads the 16 KB BOOT identity window "
            "on BOTTOM, or the complete 64 KB fused SA7 sector on 29F400 TOP, with automatic "
            "high-to-low baud fallback. DS2 is not used for BOOT access.")
        # Config-tab buttons follow the file/ECU mode rules, not a blanket enable.
        self._update_config_buttons()
        ui_language.bind(self.btn_read_tune, "toolTip", "Read the 24 KB calibration/tune partition. Uses Soft-BSL when installed; "
            "otherwise native DS2 enters the selected high-speed rate through D2XX and falls back "
            "to normal DS2 only after confirmed low recovery. Saves automatically to Bins, "
            "then offers an additional copy elsewhere.")
        ui_language.bind(self.btn_read_full, "toolTip", "Read the complete mapped ROM once into a 256 KB image. Uses "
            "Soft-BSL when installed; otherwise native DS2 enters the selected high-speed rate "
            "through D2XX with confirmed-low fallback. Saves automatically to Bins, "
            "then offers an additional copy elsewhere.")
        self.btn_write_tune.setEnabled(True)
        ui_language.bind(self.btn_write_tune, "toolTip", "Write only the 24 KiB calibration, from a tune file or a 256 KiB full ROM.\n"
            "The app automatically selects Soft-BSL, native-fast DS2, or normal DS2 and "
            "verifies when enabled.\nA backup is recommended and optional. Keep ignition ON "
            "and engine OFF throughout.")
        self.btn_write_full.setEnabled(True)
        ui_language.bind(self.btn_write_full, "toolTip", "Write the full 256 KB ROM using the active transfer path.\n"
            "The boot/parameter region is preserved unless its brick-class option is armed.\n"
            "A backup is recommended and optional. Keep ignition ON and engine OFF throughout.")
        self.btn_reset_adapt.setEnabled(True)
        ui_language.bind(self.btn_reset_adapt, "toolTip", "Clear ECU learned adaptations over DS2 (command 0x43).\n"
            "Choose which adaptation to clear in the next dialog.\n"
            "The ECU will re-learn on the next drive cycle.")
        # Connected and idle when this runs → backup ops are available.
        self._set_backup_buttons_enabled(True)
        # Enable live data via DS2 RAM reads or the registered-address batch command.
        self._set_live_buttons_enabled(True)
        self._set_roughness_buttons_enabled()
        self.btn_read_adaptations.setEnabled(True)
        self._update_telegram_checkbox_state()
        self._update_identity_write_state()
        if hasattr(self, "btn_ews_send"):
            self.btn_ews_send.setEnabled(bool(
                self._identity_isn
                and self._identity_isn_key == self._identity_connection_key()
                and not self._task_busy))
        self._update_eeprom_buttons()
        self._update_diag_actions()
        self._update_coding_actions()
        self._apply_transmission_recovery_quarantine()

    def _set_calguard_boot_buttons_enabled(self):
        """Retained-agent mode exposes only the Flash read/write surface."""
        self._set_ecu_buttons_enabled(False)
        self.btn_read_full.setEnabled(True)
        self.btn_read_tune.setEnabled(True)
        self.btn_write_full.setEnabled(True)
        self.btn_write_tune.setEnabled(True)
        ui_language.bind(self.btn_read_full, "toolTip", "Read the complete ROM through the retained CalGuard/Soft-BSL session. "
            "The session stays open afterward.")
        ui_language.bind(self.btn_read_tune, "toolTip", "Read the 24 KB calibration through the retained CalGuard/Soft-BSL "
            "session. The session stays open afterward.")
        ui_language.bind(self.btn_write_full, "toolTip", "Write a validated full ROM through the retained CalGuard/Soft-BSL "
            "session. TOP follows the Write Boot option; BOTTOM preserves boot/identity.")
        ui_language.bind(self.btn_write_tune, "toolTip", "Write a tune only when its Firmware Compatibility ID matches the "
            "identifiable live program. A missing or corrupt program ID blocks it.")
        self._apply_transmission_recovery_quarantine()

    def _fast_read_available(self):
        """Whether the complete normal-mode Soft-BSL entry path is usable.

        The boot marker alone is insufficient: command 0x2A can reach the loader
        only when the exact ``door_magic`` program hook is also present. High baud
        additionally requires the adapter to have opened through D2XX.
        """
        return bool(
            getattr(self, "_ecu_softbsl_marker", None)
            and getattr(self, "_ecu_softbsl_hook_present", False)
            and getattr(self, "_d2xx_ok", False)
        )

    def _native_fast_ds2_available(self):
        """The stock-ECU native fast path requires the selected adapter to be D2XX."""
        return bool(getattr(self, "_d2xx_ok", False)) and not self._is_ms42_ms43()

    def _calguard_recovery_available(self):
        """Whether Automatic can safely try the read-only-confirmed direct recovery path."""
        return bool(
            getattr(self, "_ecu_calguard_recovery_ready", False)
            and getattr(self, "_d2xx_ok", False)
            and self._fast_chip_family() in ("amd", "intel")
        )

    def _auto_transfer_route(self):
        """Return the preferred route without conflating Soft-BSL and native DS2."""
        if self._is_ms42_ms43():
            return "ms42_ms43"
        if self._calguard_boot_session_active():
            return "softbsl"
        if (getattr(self, "chk_force_slow_ds2", None) is not None
                and self.chk_force_slow_ds2.isChecked()):
            return "legacy_ds2"
        if self._force_softbsl_recovery():
            return "softbsl"
        if self._calguard_recovery_available():
            return "softbsl"
        if self._fast_read_available():
            return "softbsl"
        if self._native_fast_ds2_available():
            return "native_ds2"
        return "legacy_ds2"

    def _force_softbsl_recovery(self):
        return bool(
            getattr(self, "chk_force_softbsl", None)
            and self.chk_force_softbsl.isChecked()
        )

    def _softbsl_entry_mode(self):
        if self._calguard_boot_session_active():
            return "retained"
        return "direct" if self._force_softbsl_recovery() else "auto"

    def _update_transfer_mode(self):
        """Describe the automatic Soft-BSL/native-fast/legacy transfer route."""
        if self._is_ms42_ms43():
            capable = getattr(getattr(self._ds2, "transport", None), "native_fast_capable", False)
            baud = 9600 if self.chk_force_slow_ds2.isChecked() or not capable else 125000
            read_mode = "Auto read / write" if baud == 125000 else "DS2 read / write"
            ui_language.bind(self.lbl_transfer_mode, "text", 'Transfer: {0} · {1}', self._ds2.family, read_mode)
            self.lbl_transfer_mode.setStyleSheet("color:#aaa; padding:4px;")
            ui_language.bind(self.lbl_transfer_mode, "toolTip", 'Reads and writes use the temporary RAM handoff when supported; the selected RAM rate is {0} baud. Stock DS2 fallback uses 125,000 baud with a supported adapter, otherwise 9,600. Force DS2 (slow) uses 9,600 baud. Full writes preserve boot unless Include boot code is selected.', f"{selected_profile(self._ds2.family)['baud']:,}")
            self._update_high_speed_mode()
            if baud == 9600:
                ui_language.bind(self.lbl_high_speed_mode, "text", '{0} · {1} bps', self._ds2.family, f'{baud:,}')
            self.btn_transfer_settings.setEnabled(True)
            ui_language.bind(self.btn_transfer_settings, "toolTip", "Select the rate for new RAM reads and writes.")
            self._ms42_ms43_boot_controls()
            self._ms42_ms43_update_vin()
            return
        self._update_high_speed_mode()
        self.btn_transfer_settings.setEnabled(True)
        self.btn_transfer_settings.setToolTip("")
        marker = getattr(self, "_ecu_softbsl_marker", None)
        hook_present = getattr(self, "_ecu_softbsl_hook_present", False)
        force_slow = bool(
            getattr(self, "chk_force_slow_ds2", None)
            and self.chk_force_slow_ds2.isChecked()
        )
        if self._calguard_boot_session_active():
            ui_language.bind(self.lbl_transfer_mode, "text", "Transfer: CalGuard recovery")
            self.lbl_transfer_mode.setStyleSheet("color:#9ece6a; padding:4px;")
            ui_language.bind(self.lbl_transfer_mode, "toolTip", "The acknowledged key-on recovery session owns the port. Flash reads "
                "and writes reuse this RAM agent without DS2 fallback or reopening COM.")
        elif self._calguard_boot_requested():
            ui_language.bind(self.lbl_transfer_mode, "text", "Transfer: CalGuard recovery (ignition OFF)")
            self.lbl_transfer_mode.setStyleSheet("color:#e8c46a; padding:4px;")
            ui_language.bind(self.lbl_transfer_mode, "toolTip", "Connect will arm the raw CalGuard token, prompt for ignition ON, "
                "and retain the Soft-BSL RAM agent after acknowledgement.")
        elif force_slow:
            ui_language.bind(self.lbl_transfer_mode, "text", "Transfer: DS2 (slow, forced)")
            self.lbl_transfer_mode.setStyleSheet("color:#e8c46a; padding:4px;")
            ui_language.bind(self.lbl_transfer_mode, "toolTip", "Slow DS2 is forced. Automatic tune/full reads and "
                "boot-preserving writes bypass Soft-BSL and native-fast DS2.")
        elif self._force_softbsl_recovery():
            ui_language.bind(self.lbl_transfer_mode, "text", "Transfer: Soft-BSL recovery (forced)")
            self.lbl_transfer_mode.setStyleSheet("color:#e8c46a; padding:4px;")
            ui_language.bind(self.lbl_transfer_mode, "toolTip", "Forced recovery bypasses CalGuard/door detection and sends staged 0x5A "
                "directly. It never sends 0x2A or falls back to DS2.")
        elif self._calguard_recovery_available():
            ui_language.bind(self.lbl_transfer_mode, "text", "Transfer: Soft-BSL recovery")
            self.lbl_transfer_mode.setStyleSheet("color:#9ece6a; padding:4px;")
            ui_language.bind(self.lbl_transfer_mode, "toolTip", "A read-only probe confirmed the CalGuard mismatch listener. Automatic "
                "will revalidate it, then enter the installed Soft-BSL loader directly "
                "without sending 0x2A.")
        elif self._fast_read_available():
            ui_language.bind(self.lbl_transfer_mode, "text", "Transfer: Soft-BSL (fast)")
            self.lbl_transfer_mode.setStyleSheet("color:#9ece6a; padding:4px;")
            ui_language.bind(self.lbl_transfer_mode, "toolTip", "This ECU has the Soft-BSL loader and complete normal-mode 0x2A hook, "
                "and this adapter opened through D2XX, so reads/writes use the RAM "
                "agent at high baud. Falls back to a lower baud automatically if the "
                "link is noisy.")
        elif marker and not hook_present and self._native_fast_ds2_available():
            ui_language.bind(self.lbl_transfer_mode, "text", "Transfer: Native DS2 (Soft-BSL unavailable)")
            self.lbl_transfer_mode.setStyleSheet("color:#e8c46a; padding:4px;")
            ui_language.bind(self.lbl_transfer_mode, "toolTip", "The Soft-BSL loader marker exists, but the complete normal-mode 0x2A "
                "program hook was not confirmed. Soft-BSL entry is unavailable, so "
                "reads and writes use native-fast DS2 with normal 9600 fallback.")
        elif self._native_fast_ds2_available():
            ui_language.bind(self.lbl_transfer_mode, "text", "Transfer: Native DS2 (fast)")
            self.lbl_transfer_mode.setStyleSheet("color:#9ece6a; padding:4px;")
            ui_language.bind(self.lbl_transfer_mode, "toolTip", "The stock ECU is entered directly from normal DS2 at the selected "
                "high-speed rate. The host validates "
                "communication before transfer. No 19,200 tier is used.")
        elif marker and not hook_present:
            ui_language.bind(self.lbl_transfer_mode, "text", "Transfer: DS2 (Soft-BSL unavailable)")
            self.lbl_transfer_mode.setStyleSheet("color:#e8c46a; padding:4px;")
            ui_language.bind(self.lbl_transfer_mode, "toolTip", "The Soft-BSL loader marker exists, but the complete normal-mode 0x2A "
                "program hook was not confirmed. Soft-BSL entry is unavailable, and "
                "D2XX native-fast DS2 is unavailable, so transfers use DS2 at 9600 baud.")
        elif marker:
            ui_language.bind(self.lbl_transfer_mode, "text", "Transfer: DS2 (slow)")
            self.lbl_transfer_mode.setStyleSheet("color:#e8c46a; padding:4px;")
            ui_language.bind(self.lbl_transfer_mode, "toolTip", "The Soft-BSL loader is present, but D2XX could not open the selected adapter. "
                "High baud requires D2XX, so this connection uses DS2 at 9600 baud.")
        else:
            ui_language.bind(self.lbl_transfer_mode, "text", "Transfer: DS2 (slow)")
            self.lbl_transfer_mode.setStyleSheet("color:#aaa; padding:4px;")
            ui_language.bind(self.lbl_transfer_mode, "toolTip", "The selected adapter did not open through D2XX, so native fast DS2 is unavailable.")
        if hasattr(self, "btn_id_read_flash_ecu"):
            self.btn_id_read_flash_ecu.setEnabled(
                self._ds2 is not None and self._fast_read_available() and not self._task_busy)
        self._update_bootloader_checkbox_state()

    def _show_transfer_rate(self, baud: int, source: str):
        label = "Connected link" if source == "DS2 connection" else "Last completed transfer"
        ui_language.bind(self.lbl_observed_rate, "text", '{0}: {1} baud ({2})', label, f'{baud:,}', source)

    def _update_bootloader_checkbox_state(self):
        """The boot/parameter region is protected against the resident DS2 driver
        (ds2.py:979) — there is no plain-DS2 fallback, so this checkbox only makes sense
        when the complete Soft-BSL path is available (loader + 0x2A hook + D2XX)."""
        force_slow = bool(
            getattr(self, "chk_force_slow_ds2", None)
            and self.chk_force_slow_ds2.isChecked()
        )
        force_direct = self._force_softbsl_recovery()
        is_top = getattr(self, "_ecu_softbsl_marker", None) == "T"
        ui_language.bind(self.chk_bootloader_write, "text",
            "Write Boot (use file boot region)" if is_top else
            "Allow high-risk boot/parameter writes (Full ROM)")
        top_full = is_top and self._auto_transfer_route() == "softbsl"
        if top_full or (self._fast_read_available() and not force_slow and not force_direct):
            self.chk_bootloader_write.setEnabled(True)
            if getattr(self, "_ecu_softbsl_marker", None) == "T":
                tip = ("Checked: use the selected TOP file's boot/parameter region. "
                       "Unchecked: preserve the ECU's current 8 KB boot/parameter region. "
                       "Both use the Soft-BSL RAM agent to rewrite TOP's shared sector.")
            else:
                tip = ("Writes BOTTOM file 0x4000-0x5FFF through the Soft-BSL agent. If interrupted, "
                       "recover over Soft-BSL when possible; hardware BSL remains the backstop.")
            self.chk_bootloader_write.setToolTip(tip)
        else:
            self.chk_bootloader_write.setEnabled(False)
            self.chk_bootloader_write.setChecked(False)
            ui_language.bind(self.chk_bootloader_write, "toolTip", "Requires Soft-BSL (loader + normal-mode 0x2A hook + D2XX); "
                "recovery overrides cannot write this region.")
        self._update_boot_identity_checkbox_state()

    def _update_boot_identity_checkbox_state(self):
        """Enable identity grafting for boot replacement, retaining the user's preference."""
        if self._is_ms42_ms43():
            self._ms42_ms43_boot_controls()
            return
        checkbox = getattr(self, "chk_boot_preserve_identity", None)
        boot = getattr(self, "chk_bootloader_write", None)
        if checkbox is not None:
            enabled = bool(boot and boot.isEnabled() and boot.isChecked())
            checkbox.setEnabled(enabled)
            is_top = getattr(self, "_ecu_softbsl_marker", None) == "T"
            checkbox.setText(
                "Graft ECU identity / AIF history" if is_top and enabled else
                "Graft identity (already preserved with boot)" if is_top else
                "Preserve ECU identity during boot writes")
            checkbox.setToolTip(
                "Preserve the connected ECU's identity and AIF history when replacing boot."
                if enabled else
                "Write Boot is off: TOP keeps its current 8 KB boot region, which already "
                "includes ECU identity and AIF history. No separate identity graft is needed."
                if is_top else
                "Write Boot is off: the existing boot region already preserves ECU identity "
                "and AIF history, so no separate identity graft is needed.")

    def _identity_graft_source(self, session_image=None):
        """Return the best current ECU identity snapshot and its decoded fields.

        A cached full read is preferred, but connection setup already captures the exact
        graft ranges, so a slow 256 KB read is not required for a conversion.
        """
        source = session_image or self._current_full_read_for_connection() or self._ecu_identity_source
        if not source:
            return None, None
        source = bytes(source)
        info = identity.decode_identity(source)
        if not info.serial or not info.isn4:
            return None, info
        return source, info

    def _live_coding_family(self, archived_full=None):
        """Return the live three-byte family retained by a boot-preserving write."""
        cached = archived_full or self._current_full_read_for_connection()
        if cached is not None and len(cached) == MS41ECU.FULL_ROM_SIZE:
            start = MS41ECU.CODING_FAMILY_FILE_ADDR
            family = bytes(cached[start:start + 3])
        elif self._calguard_boot_session_active():
            family = bytes(softbsl_service.read_boot_recovery_range(
                self._softbsl_boot_session,
                MS41ECU.CODING_FAMILY_DS2_ADDR,
                3,
            ))
        else:
            if self._ds2 is None:
                raise RuntimeError("normal DS2 is not connected")
            if self._roughness_poller is not None:
                raise RuntimeError("Stop roughness monitoring before reading the coding family")
            family = bytes(
                self._ds2.read_mem(MS41ECU.CODING_FAMILY_DS2_ADDR, 3)
            )
        if len(family) != 3 or not family.isdigit():
            shown = family.hex(" ") if family else "no data"
            raise RuntimeError(f"invalid live coding-family value ({shown})")
        return family

    def _refresh_retained_program_evidence(self):
        """Read only the program identifiers needed to gate a recovery tune."""
        if not self._calguard_boot_session_active():
            return
        session = self._softbsl_boot_session
        self._ecu_program_compatibility_id = None
        self._ecu_program_variant = None
        try:
            ids = [
                bytes(softbsl_service.read_boot_recovery_range(
                    session, address ^ 0x4000, 4))
                for address in FIRMWARE_COMPAT_PROGRAM_ADDRS
            ]
            if all(value.isdigit() for value in ids) and len(set(ids)) == 1:
                self._ecu_program_compatibility_id = ids[0].decode("ascii")
        except Exception as error:
            self._log(OperatorText('Recovery program-ID read failed: {0}', error), "warn")
            return
        try:
            ecu_id_raw = bytes(softbsl_service.read_boot_recovery_range(
                session, ecu_info.FW_VERSION_ADDR, ecu_info.FW_VERSION_LEN))
            signature = bytes(softbsl_service.read_boot_recovery_range(
                session, SS1V2_PROG_SIG_ADDR ^ 0x4000, len(SS1V2_PROG_SIG)))
            ecu_id = ecu_id_raw.decode("ascii") if ecu_id_raw.isdigit() else None
            variant = (
                "MS41.3"
                if signature == SS1V2_PROG_SIG else
                _ECU_VARIANT_MAP.get(ecu_id, (None, None))[0]
            )
            self._ecu_id = ecu_id
            self._ecu_program_variant = variant
            self._ecu_variant = variant
        except Exception as error:
            self._log(OperatorText('Recovery program-variant read failed: {0}', error), "warn")
        if self._ecu_program_compatibility_id:
            self._log(
                "Recovery tune gate: live program compatibility "
                f"{self._ecu_program_compatibility_id}"
                + (
                    f", {self._ecu_program_variant}."
                    if self._ecu_program_variant else "."
                ),
                "ok",
            )

    @staticmethod
    def _conversion_warning_policy():
        """Return the common confirmation text for a full-ROM conversion."""
        return (
            "Confirm Variant Conversion",
            "MS41.0/MS41.1/MS41.2/MS41.3 full-ROM conversion is supported on the selected "
            "transfer path.",
        )

    def _bootloader_write_file_warning(self, data: bytes):
        """None if the file being flashed carries both persistent Soft-BSL entry components;
        otherwise a warning string (informational — the caller still allows proceeding)."""
        missing_ids = self._softbsl_missing_after_full_write(
            data, write_bootloader=True)
        labels = {
            "softbsl_loader": "the Soft-BSL loader",
            "door_magic": "the 0x2A dispatcher door",
        }
        missing = [labels[patch_id] for patch_id in missing_ids]
        if not missing:
            return None
        return (f"This file does not contain {' and '.join(missing)}. After a successful write, "
                "Soft-BSL entry may no longer be available; an interrupted boot-region write "
                "may require hardware BSL recovery.")

    @staticmethod
    def _softbsl_missing_after_full_write(data: bytes, *, write_bootloader: bool):
        """Persistent Soft-BSL components absent from the effective post-write image.

        Every full write replaces program-high, so the normal-mode ``door_magic``
        entry must exist in the selected image. A simple full write preserves SA1
        and therefore preserves the connected ECU's already-working loader. When
        BOOT/SA1 is explicitly written, the selected image must carry the current
        supported loader as well.
        """
        patches = patch_service.definitions()
        missing = []
        if write_bootloader:
            loader = patches.get("softbsl_loader")
            if loader is None or not patch_service.is_applied(data, loader):
                missing.append("softbsl_loader")
        variant = patch_service.base_version(data)
        door_ids = (persistent_door_candidates(variant) if variant else
                    {pid for version in _SOFTBSL_PATCH_VERSIONS
                     for pid in persistent_door_candidates(version)})
        if not any(
                patch_id in patches
                and patch_service.is_applied(data, patches[patch_id])
                for patch_id in door_ids):
            missing.append("door_magic")
        return tuple(missing)

    def _boot_region_flash_block(self, image, ecu_evidence):
        """None if flashing `image` over a path that won't write the boot/SA1 region is safe;
        otherwise an explanatory string. `ecu_evidence` is the ECU's SA1 window (file
        0x4000-0x5FFF), a full ROM read (auto-sliced), or None. DS2 (and un-armed soft-BSL)
        leave file 0x4000-0x5FFF intact, so an SA1 patch the ECU doesn't already have would be
        silently dropped — a partially-applied patch."""
        missing = patch_service.missing_boot_patches(bytes(image), ecu_evidence)
        if not missing:
            return None
        return self._boot_block_message(missing, no_evidence=ecu_evidence is None)

    @staticmethod
    def _boot_block_message(missing, no_evidence, reason=None):
        names = ", ".join(missing)
        msg = (f"This image includes a patch that writes the ECU's boot/parameter region "
               f"(file 0x4000–0x5FFF):\n\n  {names}\n\n"
               "That region is not written by DS2, nor by Soft-BSL unless boot-region "
               "writes are armed — so flashing here would leave those bytes off the ECU and the "
               "patch only partially applied.\n\n"
               "To apply it, enable boot/parameter-region writes on the Flash tab, or use the "
               "hardware BSL recovery tab.")
        if reason:
            msg += f"\n\n(The ECU's boot region {reason}, so its contents could not be confirmed.)"
        elif no_evidence:
            msg += ("\n\n(The ECU's boot region could not be read to confirm it already has these "
                    "bytes.)")
        return msg


    def _on_connect_failed(self, msg):
        # The Connect worker owns and closes its provisional transport before
        # this GUI-thread callback releases logical port ownership.
        self._ds2 = None
        self._port_owner.release("flasher")
        self._connection_port = None
        self.btn_connect.setChecked(False)
        ui_language.bind(self.btn_connect, "text", "Connect")
        self._log(OperatorText('Connection failed: {0}', msg), "error")
        self._end_session_log()
        QMessageBox.critical(self, ui_language.tr("Connection Failed"), ui_language.tr(str(msg)))

    # -------------------------------------------------------------------
    # ECU Info
    # -------------------------------------------------------------------

    def _read_new_info_fields(self, ds2, log_fn, ident=b"", program_family=None) -> dict:
        """Read the shared ECU Info fields over DS2 (read-only, safe on
        a normally-running ECU) and decode them via ecu_info.py. Each read is
        independently wrapped so one failure (e.g. an older MS41 variant
        missing a field) never blocks the others."""
        isn4_live = ""
        try:
            isn4_live = ds2.read_isn()
        except Exception as e:
            log_fn(OperatorText('Live 4-digit ISN read failed: {0}', e), "warn")

        fw_raw = b""
        try:
            fw_raw = ds2.read_mem(ecu_info.FW_VERSION_ADDR, ecu_info.FW_VERSION_LEN)
        except Exception as e:
            log_fn(OperatorText('Firmware version read failed: {0}', e), "warn")

        isn_block = b""
        try:
            isn_block = ds2.read_mem(ecu_info.ISN_BLOCK_ADDR, ecu_info.ISN_BLOCK_LEN)
        except Exception as e:
            log_fn(OperatorText('ISN block read failed: {0}', e), "warn")

        chip_sig = b""
        try:
            chip_sig = ds2.read_mem(ecu_info.DRV_SIG_ADDR, ecu_info.DRV_SIG_LEN)
        except Exception as e:
            log_fn(OperatorText('Flash chip signature read failed: {0}', e), "warn")

        trans_raw = b""
        trans_addr = ecu_info.transmission_flag_address(program_family)
        if trans_addr is None:
            log_fn("Transmission flag read skipped: exact program family unavailable", "warn")
        else:
            try:
                trans_raw = ds2.read_mem(trans_addr, 1)
            except Exception as e:
                log_fn(OperatorText('Transmission flag read failed: {0}', e), "warn")

        return ecu_info.format_new_fields(
            fw_raw, isn_block, isn4_live, chip_sig, trans_raw, ident)

    def _on_read_info(self):
        if self._is_ms42_ms43():
            return self._ms42_ms43_info()
        if not self._ds2:
            return

        def task(log_fn, progress_fn):
            log_fn("Reading ECU identification (DS2)…")
            ident = self._ds2.identify()
            cal_id = ""
            try:
                raw = bytes(self._ds2.read_mem(
                    ecu_info.CAL_ID_ADDR, ecu_info.CAL_ID_LEN))
                cal_id = raw.decode("ascii") if raw.isdigit() else ""
                log_fn(OperatorText('CAL ID: {0}', cal_id))
            except Exception as e:
                log_fn(OperatorText('CAL ID read failed: {0}', e), "warn")
            program_compatibility_id = b""
            calibration_compatibility_id = b""
            try:
                program_compatibility_id = self._ds2.read_mem(
                    ecu_info.PROGRAM_COMPAT_ADDR, 4)
                calibration_compatibility_id = self._ds2.read_mem(
                    ecu_info.CALIBRATION_COMPAT_ADDR, 4)
            except Exception as e:
                log_fn(OperatorText('Compatibility ID read failed: {0}', e), "warn")
            vin = ""
            try:
                vin = self._ds2.read_vin()
            except Exception as e:
                log_fn(OperatorText('VIN read failed: {0}', e), "warn")
            new_fields = self._read_new_info_fields(
                self._ds2, log_fn, ident,
                (self._ecu_program_variant or self._ecu_variant) if ident == self._last_ident_raw else None,
            )
            identity_source = self._read_live_identity_source(self._ds2, log_fn)
            bank_marker, chip_sig = None, b""
            try:
                bank_marker = ecu_info.decode_bank_marker(self._ds2.read_mem(
                    ecu_info.BANK_MARKER_ADDR, ecu_info.BANK_MARKER_LEN))
                chip_sig = self._ds2.read_mem(ecu_info.DRV_SIG_ADDR, ecu_info.DRV_SIG_LEN)
            except Exception as error:
                log_fn(OperatorText('Bank identification read failed: {0}', error), "debug")
            log_fn(ecu_info.bank_identification(bank_marker, chip_sig), "ok")
            return (ident, cal_id, vin, new_fields, identity_source,
                    program_compatibility_id, calibration_compatibility_id, bank_marker, chip_sig)

        def on_done(result):
            (ident, cal_id, vin, new_fields, identity_source,
             program_compatibility_id, calibration_compatibility_id, bank_marker, chip_sig) = result
            ident_changed = bool(self._last_ident_raw and ident != self._last_ident_raw)
            if ident_changed:
                self._ecu_program_variant = self._ecu_program_compatibility_id = None
                self._ecu_softbsl_hook_present = self._ecu_calguard_recovery_ready = False
                self._ms41_v4_session = None
                self._ms41_normal_entry = False
                self._reset_ecu_diagnostics(True)
            if (ident_changed or bank_marker != self._ecu_softbsl_marker
                    or chip_sig != self._ecu_chip_sig
                    or not self._same_bank_identity(self._ecu_identity_source, identity_source)):
                self._invalidate_current_full_read()
                self._clear_identity_tab_state()
                self._session_backup_read = False
            self._ecu_identity_source = bytes(identity_source) if identity_source else None
            if ident_changed or self._recovering_bottom or self._ecu_softbsl_marker == "B":
                if bank_marker != self._ecu_softbsl_marker or chip_sig != self._ecu_chip_sig:
                    self._ecu_softbsl_marker = bank_marker
                    self._ecu_chip_sig = chip_sig
                    self._ecu_softbsl_hook_present = False
                    ui_language.bind(self._flash_chip_note, "text", self._flash_chip_label_text(chip_sig))
                    self._update_transfer_mode()
                self._update_softbsl_crossbank_button()
            # IDENT alone cannot distinguish MS41.2 from SS1v2 or detect a hybrid.
            # Reuse the stronger connection evidence only for the same IDENT.
            keep_family = bool(ident and ident == self._last_ident_raw
                               and (self._ecu_program_variant or self._ecu_variant))
            self._clear_info_labels(keep_family=keep_family)
            self._ecu_vin = vin or None
            self._ecu_cal_id = cal_id or None
            if vin:
                self._info_labels["VIN"].setText(vin)
            else:
                ui_language.bind(self._info_labels["VIN"], "text", "Not programmed in ECU")
            if cal_id:
                self._info_labels["Calibration ID"].setText(
                    ecu_info.format_calibration_id(cal_id))
            parsed_id, parsed_variant = _populate_ecu_info(ident, self._info_labels, family_hint=not keep_family)
            self._ecu_id = parsed_id
            if not keep_family:
                self._ecu_variant = parsed_variant
            self._last_ident_raw = ident
            self.raw_ident_view.setPlainText(ident.hex(" ").upper())
            if ident_changed:
                self._reset_live_config_state()
                self._refresh_transmission_recovery_quarantine(ident, announce=True)
            for key, val in new_fields.items():
                self._info_labels[key].setText(val)
            self._info_labels["Program / Calibration Match"].setText(
                ecu_info.format_program_calibration_match(
                    program_compatibility_id, calibration_compatibility_id))
            _populate_aif_info(
                self._ecu_identity_source,
                self._ecu_variant or self._ecu_program_variant,
                new_fields.get("BMW Program Part Number", ""),
                self._info_labels,
            )
            self._refresh_actuator_tests()
            self._set_roughness_buttons_enabled()
            self._update_transmission_swap_status()
            self._refresh_live_channels()
            self._set_live_buttons_enabled(self._ds2 is not None)
            self._log("ECU identify (DS2) read OK", "ok")

        self._run_task(task, on_success=on_done)

    # -------------------------------------------------------------------
    # Flash read / write
    # -------------------------------------------------------------------

    def _save_unarchived_read(self, data, filename, error):
        self._log(OperatorText('Completed read could not be archived: {0}', error), "error")
        message = ui_language.tr("Could not save to Bins:\n{0}\n\nSave the completed read elsewhere?", error)
        while QMessageBox.warning(self, ui_language.tr("Read Complete — Save Failed"), message,
                                  QMessageBox.Save | QMessageBox.Discard,
                                  QMessageBox.Save) != QMessageBox.Discard:
            path, _ = QFileDialog.getSaveFileName(self, ui_language.tr("Save Completed Read"), filename,
                                                   ui_language.file_filters("Binary Files (*.bin);;All Files (*)"))
            if not path:
                continue
            output = QSaveFile(path)
            if (output.open(QIODevice.WriteOnly) and output.write(data) == len(data)
                    and output.commit()):
                self._log(OperatorText('Completed read saved: {0}', path), "ok")
                return path
            message = ui_language.tr("Could not save {0}:\n{1}\n\nChoose another location?", path, output.errorString())

    def _offer_additional_read_copy(self, data, entry, label, dialog_title="Read Complete",
                                    read_summary=""):
        """Offer an optional external copy after Bins owns the authoritative read."""
        checks = f"{read_summary}\n\n" if read_summary else ""
        save_copy = QMessageBox.question(
            self, ui_language.tr(dialog_title),
            ui_language.tr('Saved {0} automatically to Bins:\n{1}\n\nBackup folder:\n{2}\n\n{3}Would you like to save an additional copy elsewhere?', label, entry.filename, BACKUP_DIR, checks),
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if save_copy != QMessageBox.Yes:
            return
        copy_path, _ = QFileDialog.getSaveFileName(
            self, ui_language.tr('Save Additional {0} Copy', label), entry.filename,
            ui_language.file_filters("Binary Files (*.bin);;All Files (*)"))
        if not copy_path:
            return
        try:
            self._write_external_copy(copy_path, data)
        except (OSError, ValueError, BackupIndexError) as error:
            QMessageBox.warning(
                self, ui_language.tr("Copy Failed"),
                ui_language.tr('The Bins copy is safe, but the additional copy could not be saved:\n{0}', error))
            return
        self._log(OperatorText('Additional {0} copy saved: {1}', label, copy_path), "ok")

    _MS41_SHUTDOWN_GUIDANCE = (
        "To verify, switch off the ignition and wait for full ECU shutdown. "
        "Switch it on and read again before starting the engine or flashing.")

    def _ms41_shutdown_guidance(self):
        return ui_language.tr(self._MS41_SHUTDOWN_GUIDANCE)

    @staticmethod
    def _ms41_clear_key(ecu_id):
        # Several cars can share the same reported software ID.
        return "diagnostics/ms41_pending_clear/" + ecu_id.rstrip("\x00 ").encode().hex()

    def _ms41_clear_pending(self, ecu_id):
        return bool(ecu_id and self._live_settings().value(
            self._ms41_clear_key(ecu_id), False, type=bool))

    def _remember_ms41_clear(self, *, v4_covered=False):
        # Called in the worker after acceptance, even if the subsequent read fails.
        if self._ecu_id and not self._is_ms42_ms43():
            settings = self._live_settings()
            key = self._ms41_clear_key(self._ecu_id)
            # Missing scope on an existing reminder means unknown. A subsequent
            # DTC or lambda clear cannot narrow an earlier, wider reset.
            covered = v4_covered and (not settings.value(key, False, type=bool)
                                      or settings.value(key + "/v4", False, type=bool))
            settings.setValue(key + "/v4", covered)
            settings.setValue(key, True)
            # An accepted 05 or 43 is itself evidence of a normal running ECU.
            self._ms41_normal_entry = True

    def _ms41_v4_pending_key(self, entry_mode):
        """A candidate for the exemption. This also runs in handoff workers, without I/O."""
        session = self._ms41_v4_session
        if (entry_mode != "auto" or not session or not self._ms41_normal_entry
                or self._ecu_calguard_recovery_ready or not self._ecu_softbsl_hook_present
                or not self._ecu_softbsl_marker or not self._ecu_id or self._ds2 is None
                or self._ds2 is not session[0] or not session[1]
                or self._identity_connection_key() != session[1] or self._last_ident_raw != session[2]):
            return None
        key = self._ms41_clear_key(self._ecu_id)
        settings = self._live_settings()
        return key if (settings.value(key, False, type=bool)
                       and settings.value(key + "/v4", False, type=bool)) else None

    def _ms41_live_v4_matches(self):
        """A switch can change the visible flash without replacing the USB handle."""
        ds2, bank = self._ds2, self._ecu_softbsl_marker
        variant = self._ecu_program_variant
        if variant not in ("MS41.2", "MS41.3"):
            return False
        signature = SS1V2_PROG_SIG if variant == "MS41.3" else b"\xff" * len(SS1V2_PROG_SIG)

        def check(log_fn, progress_fn):
            read = ds2.read_mem
            return (
                ecu_info.decode_bank_marker(read(ecu_info.BANK_MARKER_ADDR, ecu_info.BANK_MARKER_LEN)) == bank
                and read(SS1V2_PROG_SIG_ADDR ^ 0x4000, len(signature)) == signature
                and read(0xE740, 1) in (b"\x00", b"\x03")
                and live_persistent_door_version(read, variant) == "V4"
            )

        # Use the normal worker so polling stops before the first read. Keep the
        # confirmation synchronous for callers, with no second transfer or dialog.
        loop = QEventLoop()
        verified = None

        def finished(result):
            nonlocal verified
            verified = result is True
            loop.quit()

        if not self._run_task(check, on_success=finished, on_failure=finished):
            return False
        if verified is None:
            loop.exec_(QEventLoop.ExcludeUserInputEvents)
        return (verified and ds2 is self._ds2 and bank == self._ecu_softbsl_marker
                and variant == self._ecu_program_variant and self._ms41_v4_pending_key("auto") is not None)

    def _ms41_restart_reminder_key(self, entry_mode="stock"):
        """Only the actual entry route matters. Some tools always use normal entry."""
        ecu_id = self._ecu_id
        if (self._ds2 is None or self._is_ms42_ms43() or not self._ms41_clear_pending(ecu_id)
                or self._ecu_calguard_recovery_ready or entry_mode in ("direct", "retained")
                or self._active_write_recovery()[1] or self._pending_eeprom_recovery()
                or (self._ms41_v4_pending_key(entry_mode) and self._ms41_live_v4_matches())):
            return None
        return self._ms41_clear_key(ecu_id)

    def _confirm_ms41_restart(self, entry_mode="stock"):
        key = self._ms41_restart_reminder_key(entry_mode)
        if not key:
            return True
        if not self._ask_ms41_restart():
            return False
        self._live_settings().remove(key)
        return True

    def _ask_ms41_restart(self):
        ecu_id = self._ecu_id
        ds2 = self._ds2
        connection = self._identity_connection_key()
        selected_port = self.cb_port.currentText()
        box = QMessageBox(
            QMessageBox.Warning, ui_language.tr("Recent MS41 reset"),
            ui_language.tr(
                "This operation can restart the ECU. Old faults or adaptations can return "
                "if the ECU has not fully shut down since clearing. Cancel to shut down, "
                "reconnect and check first."), parent=self)
        proceed = box.addButton(QMessageBox.Ok)
        proceed.setText(ui_language.tr("Continue"))
        cancel = box.addButton(QMessageBox.Cancel)
        cancel.setText(ui_language.tr("Cancel"))
        box.setDefaultButton(cancel)
        box.setEscapeButton(cancel)
        if box.exec_() != QMessageBox.Ok or box.clickedButton() is not proceed:
            return False
        if (ds2 is not self._ds2 or self._ecu_id != ecu_id or self._task_busy
                or connection != self._identity_connection_key()
                or selected_port != self.cb_port.currentText()):
            return False
        return True

    def _confirm_ram_read(self):
        return QMessageBox.question(
            self, ui_language.tr("Temporary RAM Read"), ui_language.tr("Keep ignition ON and the engine STOPPED.\n\n"
            "This read temporarily suspends normal ECU operation and restarts the ECU "
            "when the read finishes.\n\nStart the read?"),
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No) == QMessageBox.Yes

    def _confirm_ms41_read_route(self, route):
        if route != "softbsl":
            return True
        entry_mode = self._softbsl_entry_mode()
        return entry_mode == "retained" or (
            self._confirm_ram_read() and self._confirm_ms41_restart(entry_mode))

    def _on_read(self, mode: str):
        if self._is_ms42_ms43():
            return self._ms42_ms43_read(mode)
        if not self._ds2 and not self._calguard_boot_session_active():
            QMessageBox.warning(self, ui_language.tr("Not Connected"), ui_language.tr("Connect to the ECU first."))
            return
        is_full = (mode == "full")
        label = "Full ROM (256 KB)" if is_full else "Tune (24 KB)"
        expected_size = MS41ECU.FULL_ROM_SIZE if is_full else MS41ECU.TUNE_SIZE

        transfer_route = self._auto_transfer_route()
        if not self._confirm_ms41_read_route(transfer_route):
            return
        chip_family = self._fast_chip_family() if transfer_route == "softbsl" else None
        entry_mode = self._softbsl_entry_mode()

        def task(log_fn, progress_fn):
            if entry_mode == "retained":
                log_fn(
                    "Reading through the retained CalGuard/Soft-BSL recovery session.",
                    "ok",
                )
                data = softbsl_service.read_boot_recovery(
                    self._softbsl_boot_session,
                    mode,
                    progress_fn,
                    log_fn,
                )
            elif is_full:
                if transfer_route == "softbsl":
                    log_fn("Using the Soft-BSL RAM agent with automatic baud fallback.", "ok")
                    data = self._run_via_softbsl(
                        lambda port, pf, lf: softbsl_service.read_image(port, "full", "high", pf, lf,
                                                                        chip_family=chip_family,
                                                                        entry_mode=entry_mode),
                        log_fn, progress_fn, entry_mode=entry_mode)
                elif transfer_route == "native_ds2":
                    log_fn(
                        OperatorText('Using stock native DS2: direct 9600 → {0} with whole-read 9600 fallback.', transfer_rates.get_high_baud()), "ok")
                    data = self._native_fast_read_with_fallback(
                        "full", log_fn, progress_fn)
                else:
                    log_fn("Reading full 256 KB ROM over DS2 (block-swapped layout)…")
                    data = self._ds2_read("full", progress_fn, log_fn)
            else:
                if transfer_route == "softbsl":
                    log_fn("Using the Soft-BSL RAM agent with automatic baud fallback.", "ok")
                    data = self._run_via_softbsl(
                        lambda port, pf, lf: softbsl_service.read_image(port, "tune", "high", pf, lf,
                                                                        chip_family=chip_family,
                                                                        entry_mode=entry_mode),
                        log_fn, progress_fn, entry_mode=entry_mode)
                elif transfer_route == "native_ds2":
                    log_fn(
                        OperatorText('Using stock native DS2: direct 9600 → {0} with whole-read 9600 fallback.', transfer_rates.get_high_baud()), "ok")
                    data = self._native_fast_read_with_fallback(
                        "tune", log_fn, progress_fn)
                else:
                    log_fn("Reading 24 KB calibration partition (DS2 @0x10000)…")
                    data = self._ds2_read("tune", progress_fn, log_fn)
            data = bytes(data)
            if len(data) != expected_size:
                raise RuntimeError(
                    f"{label} read returned {len(data):,} bytes; expected {expected_size:,}")
            ok, details = verify_checksum(bytearray(data))
            for d in details:
                level = (
                    "debug"
                    if d.startswith("Boot/program checksums are outside the partial")
                    else "info"
                )
                log_fn(d, level)
            if ok:
                log_fn(OperatorText('Read and validated {0} bytes; saving automatically to Bins.', f'{len(data):,}'))
            else:
                log_fn("Source checksum verification failed.", "warn")
            return data

        def on_read_success(data):
            try:
                if is_full:
                    via_ram = transfer_route == "softbsl" or entry_mode == "retained"
                    source = "ECU read (raw Soft-BSL RAM)" if via_ram else "ECU read (stock DS2)"
                    entry = self._record_full_ecu_read(data, source=source)
                    if self._calguard_boot_session_active():
                        self._set_calguard_boot_buttons_enabled()
                else:
                    entry = self._backup_save_bytes(
                        bytearray(data), "tune", source="ECU read")
                    self._refresh_backup_table()
                    self._session_backup_read = True
            except Exception as error:
                self._save_unarchived_read(data, f"ms41_{mode}.bin", error)
                return
            self._log(OperatorText('{0} read complete: {1}', label, entry.path), "ok")
            self._offer_additional_read_copy(data, entry, label)

        self._run_task(task, on_success=on_read_success)

    def _on_reset_adaptations(self):
        if self._is_ms42_ms43():
            return self._ms42_ms43_adaptations()
        # DS2 path
        if self._ds2:
            if self._ecu_variant is None:
                QMessageBox.information(
                    self, ui_language.tr("ECU Profile Required"),
                    ui_language.tr("The exact MS41 family must be resolved before clearing adaptations "
                    "because MS41.0 uses a different factory telegram."),
                )
                return
            from PyQt5.QtWidgets import QInputDialog
            choices = ["All adaptations"] if self._ecu_variant == "MS41.0" else [
                "All adaptations", "Idle adaptation", "Knock adaptation",
                "Lambda / fuel trim adaptation", "Throttle adaptation",
            ]
            displayed_choices = [ui_language.tr(choice) for choice in choices]
            choice, ok = QInputDialog.getItem(
                self, ui_language.tr("Clear Adaptations"),
                ui_language.tr("Select which adaptation to clear:"), displayed_choices, 0, False
            )
            if not ok:
                return
            choice = choices[displayed_choices.index(choice)]

            sub_map = {
                "All adaptations":                (
                    self._ds2.ADAPT_ALL_MS410
                    if self._ecu_variant == "MS41.0" else self._ds2.ADAPT_ALL
                ),
                "Idle adaptation":                self._ds2.ADAPT_IDLE,
                "Knock adaptation":               self._ds2.ADAPT_KNOCK,
                "Lambda / fuel trim adaptation":  self._ds2.ADAPT_LAMBDA,
                "Throttle adaptation":            self._ds2.ADAPT_THROTTLE,
            }
            sub1, sub2 = sub_map[choice]

            ans = QMessageBox.question(
                self, ui_language.tr("Confirm Clear Adaptations"),
                ui_language.tr("Clear '{0}' from ECU memory?", ui_language.tr(choice))
                + "\n\n" + self._ms41_shutdown_guidance(),
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No,
            )
            if ans != QMessageBox.Yes:
                return

            def task(log_fn, progress_fn):
                suffix = f" {sub2:02X}" if sub2 is not None else ""
                log_fn(OperatorText("Clearing '{0}' (DS2 0x43 sub={1}{2})…", choice, f'{sub1:02X}', suffix))
                self._ds2.clear_adaptations(sub1, sub2)
                self._remember_ms41_clear(v4_covered=(sub1, sub2) == DS2Interface.ADAPT_LAMBDA)
                try:
                    return read_adaptations(self._ds2, self._ecu_id), None
                except Exception as error:
                    return None, str(error)

            def done(result):
                values, error = result
                warning = values is None
                if values is not None:
                    self._show_adaptations(values)
                    warning = choice in ("All adaptations", "Lambda / fuel trim adaptation") and any(
                        value is not None and value != 0
                        for key in ("additive", "ltft") for value in values.get(key, ())
                    )
                    message = ("Reset accepted. The immediate read still shows a nonzero fuel trim."
                               if warning else "Reset accepted. Displayed values refreshed from the immediate read.")
                else:
                    self._clear_adaptation_measurements()
                    message = "Reset accepted. Immediate refresh unavailable."
                ui_language.bind(self.lbl_adapt_status, "text", OperatorText(
                    "{0}\n{1}", OperatorText(message), OperatorText(self._MS41_SHUTDOWN_GUIDANCE)))
                self._log(message, "warn" if warning else "ok")
                if error:
                    self._log(error, "warn")

            self._run_state_changing_task(task, on_success=done, on_failure=self._adaptation_reset_failed)
            return

        QMessageBox.information(self, ui_language.tr("Not Connected"),
            ui_language.tr("Connect to the ECU over DS2 first."))

    def _on_write(self, mode: str):
        if self._is_ms42_ms43():
            return self._ms42_ms43_choose_write(mode)
        label   = "Full ROM (256 KB)" if mode == "full" else "Tune (24 KB) or full ROM (256 KB)"
        path, _ = QFileDialog.getOpenFileName(
            self, ui_language.tr('Open {0} for writing', label), "", ui_language.file_filters("Binary Files (*.bin);;All Files (*)")
        )
        if not path:
            return

        allowed = (MS41ECU.FULL_ROM_SIZE,) if mode == "full" else (MS41ECU.TUNE_SIZE, MS41ECU.FULL_ROM_SIZE)
        size     = os.path.getsize(path)
        if size not in allowed:
            QMessageBox.critical(self, ui_language.tr("Size Mismatch"),
                ui_language.tr('Expected {0}, got {1} bytes.', label, f'{size:,}'))
            return

        with open(path, "rb") as f:
            data = bytearray(f.read())

        if not self._check_ms41_flash_image(data):
            return

        if self._ds2 is not None or self._calguard_boot_session_active():
            if mode == "full":
                self._ds2_write_full(data, os.path.basename(path))
            else:
                self._ds2_write_tune(data, os.path.basename(path))
        else:
            QMessageBox.information(self, ui_language.tr("Not Connected"),
                ui_language.tr("Connect to the ECU over DS2 first."))

    def _check_ms41_flash_image(self, data):
        for value, description in ((0xFF, "0xFF"), (0, "zero")):
            ratio = data.count(value) / len(data)
            if ratio > 0.95:
                QMessageBox.critical(self, ui_language.tr("Invalid File"),
                    ui_language.tr('This file is {0} {1} bytes and is not a valid ROM.\n\nFlash aborted.', f'{ratio:.0%}', description))
                return False
        return True

    def _edited_image_flash_reason(self, image, family, *, original=None):
        if self._ds2 is None:
            return f"Connect to the {family} ECU to flash this image."
        connected_family = self._ds2.family if self._is_ms42_ms43() else "MS41"
        if family != connected_family:
            return f"This {family} image cannot be flashed to a {connected_family} ECU."
        if family == "MS41":
            if len(image) not in (MS41ECU.FULL_ROM_SIZE, MS41ECU.TUNE_SIZE):
                return "MS41 requires a 256 KB full ROM or a 24 KB tune."
            full = len(image) == MS41ECU.FULL_ROM_SIZE
        else:
            full = len(image) == ms42_ms43_image.FULL_SIZE
            if not full and len(image) != ms42_ms43_image.PROFILES[family].partial_size:
                return f"The edited image is the wrong size for {family}."
        action = self.btn_write_full if full else self.btn_write_tune
        if self._task_busy or not action.isEnabled():
            return "The Flash tab is unavailable for this write."
        if family != "MS41" and original is not None:
            return self._ms42_ms43_edited_write_limit(original, image, family)
        return None

    def _write_edited_image(self, image, filename, family, *, original=None, require_boot_write=False,
                            disconnect_after_success=False, write_notes=None, boot_patch_removals=""):
        """Hand this editor result to the connected family's normal Flash writer."""
        reason = self._edited_image_flash_reason(image, family, original=original)
        if reason:
            QMessageBox.information(self, ui_language.tr("Flash Unavailable"), ui_language.tr(reason))
            return
        if family != "MS41":
            mode = "full" if len(image) == ms42_ms43_image.FULL_SIZE else "tune"
            return self._ms42_ms43_write(image, filename, mode)
        if not self._check_ms41_flash_image(image):
            return
        if len(image) == MS41ECU.FULL_ROM_SIZE:
            self._ds2_write_full(bytearray(image), filename, require_boot_write=require_boot_write,
                                 boot_patch_removals=boot_patch_removals,
                                 disconnect_after_success=disconnect_after_success, write_notes=write_notes)
        else:
            self._ds2_write_tune(bytearray(image), filename)

    def _ds2_verify_after_write(self, kind: str, image, log_fn, progress_fn):
        """Read the just-written image back over DS2 and compare byte-for-byte.

        Raises DS2Error on any mismatch (→ surfaces via the task's on_failure).

        A tune compares the 24 KB input. A full write compares both program
        windows and the entire 64 KB tune sector, including erased FF bytes.
        """
        log_fn("Verifying — reading back and comparing byte-for-byte…")
        if kind == "full":
            rb = self._ds2.read_full(progress_cb=progress_fn, log_fn=log_fn)
            if len(rb) != len(image):
                raise DS2Error(
                    f"Verify FAILED: read back {len(rb)} bytes, expected {len(image)}")
            from ds2_fast_plans import legacy_full_write_mismatches
            mismatches = legacy_full_write_mismatches(image, rb)
            first = next(mismatches, None)
            if first is not None:
                address, expected, actual = first
                count = 1 + sum(1 for _ in mismatches)
                raise DS2Error(
                    f"Verify FAILED: {count} byte(s) differ in the written regions — "
                    f"first at DS2 0x{address:06X} (wrote 0x{expected:02X}, read 0x{actual:02X}).")
            log_fn("Verify OK — program + tune regions read back byte-for-byte.", "ok")
            return

        rb = self._ds2.read_partial(progress_cb=progress_fn, log_fn=log_fn)
        if len(rb) != len(image):
            raise DS2Error(
                f"Verify FAILED: read back {len(rb)} bytes, expected {len(image)}")
        diffs = [i for i in range(len(image)) if image[i] != rb[i]]
        if diffs:
            f = diffs[0]
            raise DS2Error(
                f"Verify FAILED: {len(diffs)} byte(s) differ after write — first at "
                f"0x{f:05X} (wrote 0x{image[f]:02X}, read 0x{rb[f]:02X}).")
        log_fn(OperatorText('Verify OK — {0} KB read back byte-for-byte.', len(image) // 1024), "ok")

    def _show_flash_complete(self, title: str, message: str):
        """Shared post-success instruction for every Flash-tab write route."""
        QMessageBox.information(
            self,
            ui_language.tr(title),
            ui_language.tr('{0}\n\nTurn ignition OFF.\nWait at least 10 seconds.\nTurn ignition ON.', message),
        )

    def _prewrite_battery_notice(self):
        """Return an advisory voltage line; a failed reading never blocks a write."""
        label = ("Battery voltage (after main relay)" if getattr(self._ds2, "family", None) == "MS43"
                 else "Battery voltage")
        if self._poller is not None:
            self._on_live_stop()
        try:
            if not self._on_roughness_stop():
                raise DS2Error("roughness session cleanup is not confirmed")
            if self._ds2 is None:
                raise DS2Error("application diagnostics are not active")
            voltage = self._ds2.read_battery_voltage()
        except Exception as error:
            self._log(OperatorText('Pre-write {0} unavailable: {1}', label.lower(), error), "warn")
            voltage = None
        else:
            if voltage < LOW_BATTERY_WARNING_V:
                self._log(
                    OperatorText('Pre-write {0} LOW: {1} V (< {2} V).', label.lower(), f'{voltage:.2f}', f'{LOW_BATTERY_WARNING_V:.1f}'),
                    "warn",
                )
            else:
                self._log(OperatorText('Pre-write {0}: {1} V.', label.lower(), f'{voltage:.2f}'), "info")
        return ecu_info.prewrite_voltage_notice(getattr(self._ds2, "family", None), voltage)

    def _finish_flash_success(self, title: str, message: str):
        """Persist the terminal success result before opening the modal instructions."""
        self._post_write_cycle_pending = True
        self._log(message, "ok")
        self._show_flash_complete(title, message)

    def _ds2_write_tune(self, data: bytearray, filename: str):
        if self._is_ms42_ms43():
            return self._ms42_ms43_write(data, filename, "tune")
        if self._task_busy:
            return
        if len(data) == MS41ECU.FULL_ROM_SIZE:
            data = MS41ECU.tune_from_full(data)
            if not self._check_ms41_flash_image(data):
                return
            self._log("Using only the 24 KiB calibration from the selected full ROM.")
        image = bytearray(data)

        retained_recovery = self._softbsl_entry_mode() == "retained"
        if retained_recovery:
            self._refresh_retained_program_evidence()

        # ── Program / calibration compatibility guard ────────────────────────
        # A partial calibration that does not match the live program can brick the ECU.
        file_variant = MS41ECU.detect_variant(image)      # cal-region identity of the tune file
        raw_file_compatibility_id = MS41ECU.read_calibration_compatibility_id(image)
        # Prefer the program-confirmed variant (set after a full ROM read); fall back
        # to the connect-time identify response, which can't distinguish MS41.2 from
        # MS41.3 on ECUs that report ECU ID "1406464" instead of "SHINDE1".
        ecu_variant  = (getattr(self, "_ecu_program_variant", None)
                        or getattr(self, "_ecu_variant", None))
        ecu_program_compatibility_id = getattr(
            self, "_ecu_program_compatibility_id", None)

        confirmed_mismatch = None
        uncertain_warn     = None
        coding_family      = None

        if file_variant and ecu_variant:
            if file_variant != ecu_variant:
                # Special case: ECU shows MS41.2 but could actually be MS41.3 firmware
                # if the ECU has not been full-read yet (ECU ID "1406464" is shared).
                if (file_variant == "MS41.3" and ecu_variant == "MS41.2"
                        and not getattr(self, "_ecu_program_variant", None)):
                    uncertain_warn = (
                        f"The tune is MS41.3 but the connected ECU identifies as {ecu_variant}.\n\n"
                        "If this ECU was already converted to MS41.3 firmware, the "
                        "identification may be ambiguous (ECU IDs 1406464 / SHINDE1 "
                        "both map to this range).\n\n"
                        "Perform a full ROM read first to confirm the ECU's program "
                        "variant, then retry.  Proceeding without confirmation risks "
                        "a brick if the ECU is truly MS41.2.")
                else:
                    confirmed_mismatch = (
                        f"Connected ECU: {ecu_variant}  —  Tune file: {file_variant}.\n\n"
                        f"Writing a {file_variant} calibration to a {ecu_variant} ECU "
                        f"will brick it.")
        if not confirmed_mismatch:
            if not raw_file_compatibility_id:
                confirmed_mismatch = (
                    "The tune Firmware Compatibility ID is missing or invalid.")
            elif not ecu_program_compatibility_id:
                confirmed_mismatch = (
                    "The connected ECU program Firmware Compatibility ID could not "
                    "be read consistently.")

        if not confirmed_mismatch:
            # Prepare before comparing: the writer preserves the live boot coding
            # family, so the guard must inspect those exact normalized bytes too.
            if self._poller is not None:
                self._on_live_stop()
            try:
                coding_family = self._live_coding_family()
                prepared = MS41ECU.graft_coding_family(image, coding_family)
            except Exception as error:
                self._log(OperatorText('Tune compatibility preparation failed: {0}', error), "error")
                confirmed_mismatch = (
                    "The connected ECU coding family could not be read safely, so "
                    "tune compatibility cannot be confirmed.")
            else:
                family_changed = prepared != image
                image = prepared
                if family_changed:
                    self._log(
                        OperatorText('Calibration coding family normalized to live boot family {0}.', coding_family.decode('ascii')),
                        "warn",
                    )
                if self.chk_correct_cksum.isChecked() or family_changed:
                    image, cdet = correct_checksums(image, correct_program=False)
                    for d in cdet:
                        self._log(d)

                # Verify and compare the exact prepared image passed to the writer.
                ok, cs_details = verify_checksum(image)
                for d in cs_details:
                    self._log(d)
                if not ok:
                    ans = QMessageBox.warning(self, ui_language.tr("Checksum Not Valid"),
                        ui_language.tr("The tune file checksum is not valid after correction.\n\n"
                        "Flashing a tune with a bad checksum may prevent the ECU from booting.\n\n"
                        "Proceed anyway?"),
                        QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
                    if ans != QMessageBox.Yes:
                        self._log("DS2 write cancelled — checksum not valid.", "warn")
                        return

                file_compatibility_id = (
                    MS41ECU.read_calibration_compatibility_id(image))
                if not file_compatibility_id:
                    confirmed_mismatch = (
                        "The prepared tune Firmware Compatibility ID is invalid.")
                elif file_compatibility_id != ecu_program_compatibility_id:
                    confirmed_mismatch = (
                        "Firmware compatibility mismatch — ECU program "
                        f"'{ecu_program_compatibility_id}' vs tune calibration "
                        f"'{file_compatibility_id}'.")
        if (not confirmed_mismatch and not ecu_variant
                and not ecu_program_compatibility_id):
            uncertain_warn = ("Connected ECU variant could not be determined — "
                              "cannot confirm this tune belongs to the connected ECU.")

        if confirmed_mismatch:
            QMessageBox.critical(self, ui_language.tr("Tune / ECU Mismatch — Flash Blocked"),
                ui_language.tr('{0}\n\nA calibration from the wrong MS41 variant can leave the ECU unbootable and require recovery.\n\nFlash blocked. Load a tune file that matches the connected ECU program.', confirmed_mismatch))
            self._log(OperatorText('Tune write BLOCKED — {0}', confirmed_mismatch.splitlines()[0]), "error")
            return

        if uncertain_warn:
            ans = QMessageBox.warning(self, ui_language.tr("ECU Variant Uncertain"),
                ui_language.tr('{0}\n\nProceed anyway?', uncertain_warn),
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
            if ans != QMessageBox.Yes:
                self._log("Tune write cancelled — ECU variant uncertain.", "warn")
                return

        transfer_route = self._auto_transfer_route()
        fast_route = transfer_route == "softbsl"
        native_route = transfer_route == "native_ds2"
        entry_mode = self._softbsl_entry_mode()
        automatic_recovery = self._calguard_recovery_available()
        verify_write = self.chk_verify.isChecked()
        backup_before_write = self.chk_backup_before_write.isChecked()
        if fast_route:
            transport = (
                "Retained CalGuard / Soft-BSL recovery session"
                if retained_recovery else
                "Direct Soft-BSL 0x5A (forced recovery; no 0x2A/DS2 fallback)"
                if entry_mode == "direct" else
                "Direct Soft-BSL 0x5A (automatic CalGuard recovery)"
                if automatic_recovery else
                "Soft-BSL RAM agent (fast baud with automatic fallback)"
            )
        elif native_route:
            transport = f"Native DS2 at {transfer_rates.get_high_baud():,} baud (direct; pre-erase 9600 fallback)"
        else:
            transport = "DS2 at 9600 baud"
        battery_notice = self._prewrite_battery_notice()
        ans = QMessageBox.question(
            self, ui_language.tr("Confirm Calibration Write"),
            ui_language.tr('Writing the 24 KB calibration/tune partition.\n\nFile : {0}\n\nTransport: {1}\nPre-write backup: {2}\nRead-back verification: {3}\n{4}\n\n• This will ERASE the existing tune sector, then write the new data.\n• Keep ignition ON throughout. Engine must be OFF.\n• Do NOT disconnect the adapter or cut power during write.\n• If interrupted, the ECU may require re-flashing to recover.\n\nProceed?', filename, ui_language.operator_message(transport),
                           ui_language.tr('full 256 KiB ECU image' if backup_before_write else 'disabled'),
                           ui_language.tr('enabled' if verify_write else 'disabled'), ui_language.operator_message(battery_notice)),
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No,
        )
        if ans != QMessageBox.Yes:
            return

        if not self._confirm_ms41_restart(entry_mode if fast_route else "stock"):
            return
        image_bytes = bytes(image)
        backup_entry_box = [None]
        self._invalidate_current_full_read("calibration write started")

        def task(log_fn, progress_fn):
            if backup_before_write:
                backup_entry_box[0] = self._backup_ms41_before_write(
                    log_fn, progress_fn, route=transfer_route, entry_mode=entry_mode)
            log_fn("Starting partial (24 KB) write sequence…")
            self._write_tune_auto(
                image_bytes,
                log_fn,
                progress_fn,
                verify_write=verify_write,
                route=transfer_route,
                entry_mode=entry_mode,
                coding_family=coding_family,
            )
            if verify_write:
                return "Calibration write completed and read-back verification passed."
            return f"Calibration write completed. {VERIFY_OFF_MESSAGE}"

        def on_success(msg):
            if backup_entry_box[0] is not None:
                self._session_backup_read = True
                self._refresh_backup_table()
            if automatic_recovery:
                self._ecu_calguard_recovery_ready = False
                self._update_transfer_mode()
            self._finish_flash_success("Calibration Write Complete", msg)
            if retained_recovery:
                self._disconnect()

        def on_failure(error_msg):
            if backup_entry_box[0] is not None:
                self._session_backup_read = True
                self._refresh_backup_table()
            if (isinstance(error_msg, MS41WriteNotStarted)
                    or backup_before_write and backup_entry_box[0] is None):
                self._log(OperatorText('Calibration write not started: {0}', error_msg), "warn")
                QMessageBox.warning(self, ui_language.tr("Calibration Write Not Started"), ui_language.tr(str(error_msg)))
                return
            self._log(OperatorText('Calibration write failed: {0}', error_msg), "error")
            if self._show_unconfirmed_finalization(error_msg):
                return
            if self._offer_active_flash_recovery(
                    f"The calibration write failed after erase began:\n{error_msg}"):
                return
            if retained_recovery and not self._calguard_boot_session_active():
                self._disconnect()
            QMessageBox.critical(self, ui_language.tr("Calibration Write Failed"),
                ui_language.tr('The calibration write failed:\n{0}\n\nIf the write was interrupted mid-way, the ECU may have a partially erased tune sector. Re-flash before cycling ignition.', error_msg))

        self._run_state_changing_task(
            task, on_success=on_success, on_failure=on_failure)

    def _check_full_write_transport(self, image, transfer_route):
        """Reject unsupported TOP writes before any preparation read."""
        if (
            softbsl_service.full_write_requires_softbsl(
                getattr(self, "_ecu_softbsl_marker", None), image
            )
            and transfer_route != "softbsl"
        ):
            QMessageBox.critical(
                self,
                ui_language.tr("TOP Full Write Requires Soft-BSL"),
                ui_language.tr("A TOP-bank full write cannot use the resident DS2 flash driver because "
                "TOP file 0x0000-0xFFFF is one fused 64 KB SA7 erase sector containing "
                "that running driver. Use Automatic with the installed Soft-BSL RAM agent. "
                "Tune-only writes remain available over DS2."),
            )
            self._log(
                "Full write blocked before erase — TOP geometry requires Soft-BSL.",
                "error",
            )
            return False
        return True

    def _ds2_write_full(self, data: bytearray, filename: str, *,
                        require_boot_write=False, preserve_boot_identity=None,
                        boot_patch_removals="",
                        archived_prewrite_image=None, on_write_success=None,
                        disconnect_after_success=False, write_notes=None, live_config=False):
        """Validate and route a full 256 KB ROM write.

        ``require_boot_write`` is used by workflows whose intended edit lives inside file
        0x4000-0x5FFF (such as Identity/EWS or a boot-region patch). It never weakens the
        normal boot-write gates: Soft-BSL/D2XX is required. TOP requires the Write Boot
        checkbox and one combined confirmation; BOTTOM retains its typed acknowledgement.
        ``preserve_boot_identity=False`` deliberately writes the ROM
        file's identity instead of grafting the currently connected ECU identity over the edit.
        ``archived_prewrite_image`` is an already-catalogued live full read; when supplied,
        the optional pre-write backup read is not repeated. ``on_write_success`` is called on
        the GUI thread only after the full writer reports success. Every completed full write
        releases the connection after the ignition-cycle prompt so the next connection refreshes
        ECU identity and transfer routing; ``disconnect_after_success`` remains accepted for callers.
        """
        if self._is_ms42_ms43():
            return self._ms42_ms43_write(data, filename, "full")
        if self._task_busy:
            return
        from ms41 import MS41ECU

        if archived_prewrite_image is not None:
            archived_prewrite_image = bytes(archived_prewrite_image)
            if len(archived_prewrite_image) != MS41ECU.FULL_ROM_SIZE:
                raise ValueError(
                    "archived_prewrite_image must be an archived 256 KB full ROM")

        image = bytearray(data)
        boot_identity_preference = preserve_boot_identity

        def retry_with_boot():
            self._ds2_write_full(
                data, filename, require_boot_write=True,
                preserve_boot_identity=boot_identity_preference,
                archived_prewrite_image=archived_prewrite_image,
                on_write_success=on_write_success,
                disconnect_after_success=disconnect_after_success, write_notes=write_notes,
                live_config=live_config)

        # ── Hybrid ROM check — HARD BLOCK, no override ──────────────────────────
        # Detect ROMs assembled from program and calibration of different variants
        # (e.g. MS41.1 program + MS41.3 cal).  These will brick the ECU.
        hybrid_err = MS41ECU.check_hybrid(image)
        if hybrid_err:
            QMessageBox.critical(self, ui_language.tr("Hybrid ROM — Flash Blocked"),
                ui_language.tr('This ROM image contains mismatched program and calibration data:\n\n  {0}\n\nFlashing a hybrid ROM will brick the ECU.  The flash has been blocked.\n\nUse a ROM where program and calibration were prepared from the same MS41 variant, or a factory stock image.', hybrid_err))
            self._log(OperatorText('Full write BLOCKED — hybrid ROM detected: {0}', hybrid_err), "error")
            return

        # Resolve the transfer/boot policy before the conversion warning. DS2 and ordinary
        # Soft-BSL writes preserve file 0x4000-0x5FFF (including identity/AIF); only the
        # explicitly armed Soft-BSL path overwrites it.
        transfer_route = self._auto_transfer_route()
        fast_route = transfer_route == "softbsl"
        native_route = transfer_route == "native_ds2"
        entry_mode = self._softbsl_entry_mode()
        force_direct = entry_mode == "direct"
        retained_recovery = entry_mode == "retained"
        automatic_recovery = self._calguard_recovery_available()
        recovery_direct = force_direct or retained_recovery or automatic_recovery
        verify_write = self.chk_verify.isChecked()
        backup_before_write = self.chk_backup_before_write.isChecked()
        if archived_prewrite_image is not None:
            backup_description = "reused full read (already archived in Bins)"
        elif backup_before_write:
            backup_description = "full 256 KiB ECU image"
        else:
            backup_description = "disabled"
        boot_checkbox_requested = bool(
            getattr(self, "chk_bootloader_write", None) is not None
            and self.chk_bootloader_write.isChecked())
        live_half = getattr(self, "_ecu_softbsl_marker", None)
        top_full = live_half == "T"
        file_half = softbsl_service.marker(image)
        if top_full and require_boot_write and not boot_checkbox_requested:
            QMessageBox.critical(
                self, ui_language.tr("Write Boot Required for This Edit"),
                ui_language.tr("This operation explicitly changes boot-region bytes. Enable Write Boot "
                "to apply those changes. With Write Boot off, TOP keeps its current boot "
                "region and those edits would not be applied."))
            return
        cached_full = self._current_full_read_for_connection()
        if (not top_full and cached_full is not None
                and patch_service.missing_boot_patches(image, cached_full)):
            require_boot_write = True
        if require_boot_write and (not fast_route or (recovery_direct and not top_full)):
            QMessageBox.critical(
                self, ui_language.tr("Soft-BSL Boot Write Required"),
                ui_language.tr("This operation changes bytes inside the ECU's boot/parameter region "
                "(file 0x4000-0x5FFF). DS2 cannot write that region.\n\n"
                "Use Automatic mode with a detected Soft-BSL installation and an FTDI "
                "D2XX-capable adapter, then retry. "
                "Hardware BSL remains the recovery alternative."))
            self._log("Full write blocked — the requested operation requires an armed "
                      "Soft-BSL boot-region write.", "error")
            return
        will_write_boot = (
            fast_route and (top_full or not recovery_direct)
            and (require_boot_write or boot_checkbox_requested)
        )
        target_half = "T" if top_full else (file_half or "B")
        if top_full and will_write_boot and file_half != "T":
            QMessageBox.critical(
                self, ui_language.tr("TOP Boot Image Required"),
                ui_language.tr("Write Boot is enabled on TOP. Select a prepared TOP image, or turn "
                "Write Boot off to preserve the ECU's current boot region."))
            return
        if not self._check_full_write_transport(image, transfer_route):
            return
        connected_chip_family = self._fast_chip_family()
        try:
            if not top_full or will_write_boot:
                softbsl_service.validate_flash_image_family(
                    image, connected_chip_family, write_bootloader=will_write_boot)
        except softbsl_service.FlashFamilyMismatchError as error:
            QMessageBox.critical(self, ui_language.tr("Flash-Chip Family Mismatch"), ui_language.operator_message(error))
            self._log(OperatorText('Full write blocked — {0}', error), "error")
            return

        preserve_requested = (
            self.chk_boot_preserve_identity.isChecked()
            if preserve_boot_identity is None else bool(preserve_boot_identity))
        preserve_boot_identity = bool(
            will_write_boot
            and preserve_requested)
        identity_source = None
        identity_info = None
        if preserve_boot_identity and not top_full:
            identity_source, identity_info = self._identity_graft_source()
            if identity_source is None:
                QMessageBox.critical(
                    self, ui_language.tr("ECU Identity Preservation Unavailable"),
                    ui_language.tr("Preserve ECU identity / AIF history is checked, but no valid live snapshot "
                    "is available. Reconnect and retry so the production identity and programming history can be "
                    "read, or explicitly uncheck identity preservation if you intend to write "
                    "the identity contained in the selected ROM file."))
                self._log("Full write blocked — boot-region identity preservation was requested "
                          "but no valid ECU identity snapshot is available.", "error")
                return

        # A consistent full ROM may intentionally target a different ECU variant. This is a
        # conversion, not a hybrid image; keep it opt-in, but do not block it.
        file_variant = MS41ECU.detect_variant(image)
        ecu_variant = (getattr(self, "_ecu_program_variant", None)
                       or getattr(self, "_ecu_variant", None))
        file_program_id = MS41ECU.read_program_compatibility_id(image)
        ecu_program_id = getattr(
            self, "_ecu_program_compatibility_id", None)
        if not ecu_program_id and archived_prewrite_image is not None:
            ecu_program_id = MS41ECU.read_program_compatibility_id(
                archived_prewrite_image)
        if not ecu_program_id and cached_full is not None:
            ecu_program_id = MS41ECU.read_program_compatibility_id(cached_full)
        is_variant_conversion = _is_firmware_conversion(
            file_variant, ecu_variant, file_program_id, ecu_program_id
        )
        top_warnings = [write_notes] if write_notes else []
        if top_full:
            if file_variant is None:
                top_warnings.append(
                    "The file is not recognised as a valid MS41 ROM; an invalid image "
                    "can leave TOP unbootable.")
            elif is_variant_conversion:
                _title, risk_note = self._conversion_warning_policy()
                top_warnings.append(
                    f"Variant conversion: {ecu_variant} → {file_variant}. {risk_note}")
        elif file_variant is None:
            ans = QMessageBox.warning(self, ui_language.tr("Unrecognised ROM"),
                ui_language.tr("This file is not recognised as a valid MS41 ROM.\n\n"
                "Flashing an invalid ROM can leave the ECU unbootable and require "
                "hardware-BSL recovery.\n\nProceed?"),
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
            if ans != QMessageBox.Yes:
                return
        elif is_variant_conversion:
            if will_write_boot:
                if preserve_boot_identity:
                    identity_note = (
                        "The connected ECU's production identity and AIF programming history "
                        "were grafted onto the target image and will be preserved.")
                else:
                    identity_note = (
                        "Identity preservation is DISABLED. The identity/AIF data contained in the "
                        "selected ROM file will be written.")
                boot_note = "The target boot/parameter region will also be overwritten."
            else:
                identity_note = (
                    "The ECU's existing production identity and AIF history are in the preserved boot/parameter "
                    "region and will remain untouched; no full read is required.")
                boot_note = "The ECU's existing boot/parameter region will be preserved."

            title, risk_note = self._conversion_warning_policy()
            ans = QMessageBox.warning(self, ui_language.tr(title),
                ui_language.tr('Connected ECU : {0}{1}\nROM file      : {2}{3}\n\nThis will convert the ECU from {4} to {5}. A full ROM flash rewrites both the program code and the calibration, so the ECU will boot as a different variant after the write.\n\n{6}\n{7}\n\n{8}\n\nProceed with the conversion?', ecu_variant, f' (program {ecu_program_id})' if ecu_program_id else '', file_variant, f' (program {file_program_id})' if file_program_id else '', ecu_variant, file_variant, boot_note, identity_note, risk_note),
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
            if ans != QMessageBox.Yes:
                self._log(OperatorText('Full write cancelled — conversion {0} → {1} not confirmed.', ecu_variant, file_variant), "warn")
                return
            self._log(
                OperatorText('Variant conversion confirmed: {0} → {1}.', ecu_variant, file_variant),
                "ok",
            )

        # TOP's shared writer normalizes family after its live boot/identity graft.
        family_changed = False
        if not top_full and will_write_boot:
            start = MS41ECU.CODING_FAMILY_FILE_ADDR
            coding_family = bytes(image[start:start + 3])
            try:
                prepared = MS41ECU.graft_coding_family(image, coding_family)
            except Exception as error:
                QMessageBox.critical(
                    self,
                    ui_language.tr("Invalid Boot Coding Family"),
                    ui_language.tr("The selected image's boot/parameter region does not contain a valid three-digit coding-family value at file 0x5CF4. The boot-region write was blocked before erase.\n\n{0}", error),
                )
                self._log(
                    OperatorText('Full write blocked — target boot coding family is invalid: {0}', error),
                    "error",
                )
                return
            family_changed = prepared != image
            image = prepared
            self._log(
                "Target boot coding family "
                f"{coding_family.decode('ascii')} "
                + (
                    "was grafted into mismatched program/calibration records."
                    if family_changed
                    else "already matches the program/calibration records."
                ),
                "warn" if family_changed else "ok",
            )
        elif not top_full:
            try:
                coding_family = self._live_coding_family(
                    archived_prewrite_image
                )
                prepared = MS41ECU.graft_coding_family(image, coding_family)
            except Exception as error:
                QMessageBox.critical(
                    self,
                    ui_language.tr("Coding Family Unavailable"),
                    ui_language.tr("The connected ECU's three-byte coding-family value could not be read. It is required because this write preserves the existing boot/parameter region. Nothing was erased.\n\n{0}", error),
                )
                self._log(
                    OperatorText('Full write blocked — coding-family graft failed: {0}', error),
                    "error",
                )
                return
            family_changed = prepared != image
            image = prepared
            self._log(
                OperatorText('Boot-preserving coding family grafted from live DS2 0x1CF4: {0}.', coding_family.decode('ascii')),
                "ok",
            )

        if preserve_boot_identity and not top_full:
            image = identity.graft_identity(image, identity_source)
            self._log(OperatorText('Identity and AIF history grafted from the connected ECU (serial {0}).', identity_info.serial or '?'), "ok")

        if self.chk_correct_cksum.isChecked() or family_changed:
            image, cdet = correct_checksums(image)
            for detail in cdet:
                self._log(detail)

        ok, cs_details = verify_checksum(image)
        for detail in cs_details:
            self._log(detail)
        if not ok and top_full:
            top_warnings.append("The selected ROM has an invalid checksum.")
        elif not ok:
            ans = QMessageBox.warning(
                self,
                ui_language.tr("Checksum Not Valid"),
                ui_language.tr("The ROM image checksum is not valid after correction.\n\n"
                "Flashing a ROM with a bad checksum may prevent the ECU from booting.\n\n"
                "Proceed anyway?"),
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No,
            )
            if ans != QMessageBox.Yes:
                self._log("DS2 full write cancelled — checksum not valid.", "warn")
                return

        hybrid_err = MS41ECU.check_hybrid(image)
        if hybrid_err:
            QMessageBox.critical(
                self,
                ui_language.tr("Hybrid ROM — Flash Blocked"),
                ui_language.tr('The prepared conversion image became internally inconsistent:\n\n  {0}\n\nNothing was erased.', hybrid_err),
            )
            self._log(
                OperatorText('Full write blocked — prepared conversion is hybrid: {0}', hybrid_err),
                "error",
            )
            return

        # ── Boot / SA1 patch gate ────────────────────────────────────────────
        # DS2 (and un-armed soft-BSL) leave file 0x4000-0x5FFF (SA1/boot) intact. If this image
        # carries an SA1 patch the ECU doesn't already have, those bytes would be silently
        # dropped — a partially-applied patch. Confirm against the ECU's live SA1 region, NOT a
        # 256 KB full read: use a cached full read for free when we have one, else read only the
        # exact SA1 patch-edit ranges in the write worker before any erase. Building is never gated.
        boot_ids = patch_service.boot_write_patches_in(image)    # pure, ~0 cost, usually []
        gate_needs_live_read = False
        if not top_full and boot_ids and not will_write_boot:
            if cached_full is not None:                          # authoritative, free (a slice)
                blk = self._boot_region_flash_block(image, cached_full)
                if blk:
                    QMessageBox.critical(self, ui_language.tr("Boot-Region Patch — Flash Blocked"), ui_language.tr(blk))
                    self._log("Full write blocked — image changes boot-region bytes the ECU lacks "
                              "(from the cached full read).", "error")
                    return
                # else: the cache confirms the ECU already has them → allow
            else:
                gate_needs_live_read = True   # defer sparse SA1 patch reads to the worker (pre-erase)

        if top_full and will_write_boot:
            warning = self._bootloader_write_file_warning(image)
            if warning:
                top_warnings.append(warning)
        elif will_write_boot:
            warning = self._bootloader_write_file_warning(image)
            if warning and QMessageBox.warning(
                    self, ui_language.tr("Boot-Region Write — File Check"),
                    ui_language.tr('{0}\n\nProceed anyway?', warning),
                    QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
                self._log("Full ROM write cancelled — boot-region file check declined.", "warn")
                return
            recovery_text = (
                "If interrupted, select the intact BOTTOM bank and recover over Soft-BSL."
                if target_half == "T" else
                "If interrupted, recover over Soft-BSL when the loader remains reachable; "
                "hardware BSL is the backstop.")
            boot_scope = (
                "the TOP bank's entire 64 KB sector (file 0x0000–0xFFFF), including boot code. "
                "Changes to other bytes in this sector also require rewriting boot"
                if target_half == "T" else "the ECU's boot/parameter region")
            text, ok = QInputDialog.getText(
                self, ui_language.tr("BRICK-CLASS — Boot-Region Write"),
                ui_language.tr('This will overwrite {0} via the RAM-resident Soft-BSL agent. {1}\n\nType  WRITE BOOT  to proceed:', ui_language.tr(boot_scope), ui_language.tr(recovery_text)))
            if not ok or text.strip() != "WRITE BOOT":
                self._log("Full ROM write cancelled — boot-region confirmation declined.", "warn")
                return

        chip_family = connected_chip_family if fast_route else None
        if fast_route:
            transport = (
                "Retained CalGuard / Soft-BSL recovery session"
                if retained_recovery else
                "Direct Soft-BSL 0x5A (forced recovery; no 0x2A/DS2 fallback)"
                if force_direct else
                "Direct Soft-BSL 0x5A (automatic CalGuard recovery)"
                if automatic_recovery else
                "Soft-BSL RAM agent (fast baud with automatic fallback)"
            )
        elif native_route:
            transport = f"Native DS2 at {transfer_rates.get_high_baud():,} baud (direct; pre-erase 9600 fallback)"
        else:
            transport = "DS2 at 9600 baud"
        boot_action = ("will be overwritten (brick-class)" if will_write_boot else
                       "will be preserved")
        boot_region = ("TOP fused SA7 (file 0x0000-0xFFFF)"
                       if target_half == "T" else
                       "BOTTOM SA1 (file 0x4000-0x5FFF)")
        identity_action = (
            "connected ECU identity/AIF history grafted"
            if preserve_boot_identity else
            "ROM-file identity/AIF history will be written"
            if will_write_boot else
            "connected ECU identity/AIF history preserved in place")
        top_note = ""
        if top_full:
            boot_region = "TOP boot/parameter region (file 0x4000-0x5FFF)"
            boot_action = ("will use the selected TOP file" if will_write_boot else
                           "will preserve the ECU's current 8 KB")
            identity_action = (
                "live ECU identity/AIF history will be read and grafted before erase"
                if preserve_boot_identity else
                "ROM-file identity/AIF history will be written"
                if will_write_boot else
                "ECU identity/AIF history retained with its existing boot region")
            top_note = (
                "TOP's shared 64 KB sector is erased and rewritten in either case. "
                "Keep the bank switch on TOP. If interrupted, use the intact BOTTOM "
                "bank for Soft-BSL recovery.\n\n")
            if top_warnings:
                top_note += "\n\n".join(top_warnings) + "\n\n"
        if boot_patch_removals and not will_write_boot:
            top_note += ui_language.tr(
                "Boot is preserved. This write skips removal of {0}.", boot_patch_removals) + "\n\n"
        battery_notice = self._prewrite_battery_notice()
        confirmation = ui_language.tr(
            "Writing a full 256 KB ROM image.\n\n"
            "File    : {0}\nVariant : {1}\n\nTransport: {2}\n"
            "Pre-write backup: {3}\nRead-back verification: {4}\n"
            "Boot/parameter region - {5}: {6}.\n{7}\n\nIdentity: {8}.\n\n{9}"
            "• Program and calibration sectors will be erased and rewritten.\n"
            "• Keep ignition ON throughout. Engine must be OFF.\n"
            "• Do NOT disconnect the adapter or cut power during write.\n\nProceed?",
            filename, file_variant or ui_language.tr("Unknown"), ui_language.operator_message(transport),
            ui_language.tr(backup_description), ui_language.tr("enabled" if verify_write else "disabled"),
            ui_language.tr(boot_region), ui_language.tr(boot_action), ui_language.operator_message(battery_notice),
            ui_language.tr(identity_action), ui_language.operator_message(top_note),
        )
        if live_config:
            ans = self._confirm_edited_write("Confirm Full ROM Write", confirmation, image, filename)
        else:
            ans = QMessageBox.question(self, ui_language.tr("Confirm Full ROM Write"), confirmation,
                                       QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if ans != QMessageBox.Yes:
            return

        if not self._confirm_ms41_restart(entry_mode if fast_route else "stock"):
            return
        image_bytes = bytes(image)
        effective_image = [image_bytes]

        def prepared_image_ready(prepared):
            effective_image[0] = bytes(prepared)

        top_full_options = ({
            "preserve_boot_identity": preserve_boot_identity,
            "correct_checksums": self.chk_correct_cksum.isChecked(),
            "prepared_image_cb": prepared_image_ready,
        } if top_full else None)
        backup_entry_box = [None]
        self._invalidate_current_full_read("full ROM write started")

        def task(log_fn, progress_fn):
            if gate_needs_live_read:
                ranges = patch_service.boot_patch_read_ranges(image_bytes)
                total = sum(hi - lo for lo, hi in ranges)
                log_fn(OperatorText('Boot-region gate: reading {0} required patch bytes across {1} sparse range(s) before erase…', total, len(ranges)))
                try:
                    # BOTTOM reads only the required patch edits. Each range stays
                    # within one 16 KB XOR-mapped block; read_memory_range caps frames.
                    if retained_recovery:
                        sparse = [
                            (lo, softbsl_service.read_boot_recovery_range(
                                self._softbsl_boot_session,
                                lo ^ 0x4000,
                                hi - lo,
                            ))
                            for lo, hi in ranges
                        ]
                    else:
                        sparse = [
                            (lo, self._ds2.read_memory_range(
                                lo ^ 0x4000, hi - lo))
                            for lo, hi in ranges
                        ]
                    if any(len(actual) != hi - lo
                           for (lo, hi), (_off, actual) in zip(ranges, sparse)):
                        raise ValueError("incomplete boot-region read")
                except Exception as e:
                    return _BootGateBlock(
                        boot_ids, reason=f"could not be read ({e})")  # fail-safe: no erase
                missing = patch_service.missing_boot_patches_sparse(image_bytes, sparse)
                if missing:
                    return _BootGateBlock(missing)     # abort BEFORE any erase
            if archived_prewrite_image is not None:
                log_fn(
                    "Using the unmodified full ECU read already archived in Bins as the "
                    "pre-write recovery image; no duplicate backup read is needed.", "ok")
            elif backup_before_write:
                backup_entry_box[0] = self._backup_ms41_before_write(
                    log_fn, progress_fn, route=transfer_route, entry_mode=entry_mode)
            log_fn("Starting full ROM write sequence…")
            if fast_route:
                if retained_recovery:
                    log_fn(
                        "Using the retained CalGuard/Soft-BSL RAM agent with no "
                        "transport fallback.",
                        "ok",
                    )
                    self._run_retained_softbsl_write(
                        lambda session: softbsl_service.run_flash_boot_recovery(
                            session,
                            image_bytes,
                            "full",
                            self._softbsl_prompt,
                            log_fn,
                            progress_cb=progress_fn,
                            do_verify=verify_write,
                            write_bootloader=will_write_boot if top_full else False,
                            **({"top_full_options": top_full_options} if top_full else {}),
                        )
                    )
                else:
                    log_fn("Using the Soft-BSL RAM agent with automatic baud fallback.", "ok")
                    self._run_via_softbsl(
                        lambda port, pf, lf: softbsl_service.run_flash(
                            port, image_bytes, "full", self._softbsl_prompt, lf, baud="high",
                            progress_cb=pf, do_verify=verify_write,
                            write_bootloader=will_write_boot, chip_family=chip_family,
                            entry_mode=entry_mode,
                            **({"top_full_options": top_full_options} if top_full else {})),
                        log_fn, progress_fn,
                        restore_after_success=False, entry_mode=entry_mode)
            elif native_route:
                log_fn(
                    OperatorText('Using stock native DS2 with direct {0} entry and a short high-rate stability check.', transfer_rates.get_high_baud()), "ok")
                self._native_fast_write_with_fallback(
                    "full",
                    image_bytes,
                    connected_chip_family,
                    log_fn,
                    progress_fn,
                    verify_write=verify_write,
                    variant_conversion=is_variant_conversion,
                )
            else:
                self._ds2_write(
                    "full", image_bytes, progress_fn, log_fn, verify_write=verify_write)
            if verify_write:
                return "Full ROM write completed and read-back verification passed."
            return f"Full ROM write completed. {VERIFY_OFF_MESSAGE}"

        def on_success(msg):
            if backup_entry_box[0] is not None:
                self._session_backup_read = True
                self._refresh_backup_table()
            if isinstance(msg, _BootGateBlock):
                if msg.reason is None and fast_route and not recovery_direct:
                    self._log("Boot-region changes need explicit approval. Nothing has been written.", "warn")
                    # Start after this worker's completion restores the UI. The shared writer
                    # will run its file checks, WRITE BOOT acknowledgement and final approval.
                    QTimer.singleShot(0, retry_with_boot)
                    return
                # reason set = the SA1 read failed (fail-safe block); reason None = the read
                # succeeded and the bytes are genuinely absent, so no "couldn't read" caveat.
                QMessageBox.critical(self, ui_language.tr("Boot-Region Patch — Flash Blocked"),
                                     ui_language.tr(self._boot_block_message(msg.ids, no_evidence=False, reason=msg.reason)))
                self._log("Full write blocked — required boot-region bytes are absent (confirmed by "
                          "a live sparse read); nothing was erased or written.", "error")
                return
            if automatic_recovery:
                self._ecu_calguard_recovery_ready = False
                self._update_transfer_mode()
            self._finish_flash_success("Full ROM Write Complete", msg)
            if on_write_success is not None:
                on_write_success()
            softbsl_missing_after_write = (
                self._softbsl_missing_after_full_write(
                    effective_image[0], write_bootloader=will_write_boot or top_full)
                if fast_route else ())
            if softbsl_missing_after_write:
                missing_text = ", ".join(softbsl_missing_after_write)
                self._log(
                    OperatorText("The written image no longer contains a complete Soft-BSL entry path ({0}). Disconnected so the next connection detects the ECU's actual transfer route.", missing_text), "warn")
            # Every full write can change program identity and the next entry path.
            # A fresh Connect must detect the firmware that is now installed.
            self._disconnect()

        def on_failure(error_msg):
            if backup_entry_box[0] is not None:
                self._session_backup_read = True
                self._refresh_backup_table()
            if (isinstance(error_msg, MS41WriteNotStarted)
                    or backup_before_write and archived_prewrite_image is None
                    and backup_entry_box[0] is None):
                self._log(OperatorText('Full ROM write not started: {0}', error_msg), "warn")
                QMessageBox.warning(self, ui_language.tr("Full ROM Write Not Started"), ui_language.tr(str(error_msg)))
                return
            self._log(OperatorText('Full ROM write failed: {0}', error_msg), "error")
            if self._show_unconfirmed_finalization(error_msg):
                return
            if self._offer_active_flash_recovery(
                    f"The full write failed after erase began:\n{error_msg}"):
                return
            if retained_recovery and not self._calguard_boot_session_active():
                self._disconnect()
            QMessageBox.critical(self, ui_language.tr("Full ROM Write Failed"),
                ui_language.tr('The full ROM write failed:\n{0}\n\nIf write was interrupted mid-way the ECU may be in a partially erased state. Review the log and recover or re-flash before cycling ignition.', error_msg))

        self._run_state_changing_task(
            task, on_success=on_success, on_failure=on_failure)

    # ── Live Data tab ────────────────────────────────────────────────────

    def _build_live_data_tab(self):
        from live_data_view import LiveDataView
        from logger_definition_registry import LoggerDefinitionRegistry

        tab = QWidget()
        lay = QVBoxLayout(tab)
        lay.setSpacing(12)
        self._logger_registry = LoggerDefinitionRegistry()
        self._live_definition_path = None
        self._live_definition_key = None
        self._live_channel_context = None
        self._live_catalog = ()
        self._live_selected_ids = []
        self._live_presentation_ids = {}
        self._live_sample_sequence = 0

        ctrl = ResponsiveRow()
        source_actions = QHBoxLayout()
        source_actions.setSpacing(8)
        self.btn_logger_definition = ui_language.caption(QPushButton("Logger: Bundled"))
        logger_menu = QMenu(self.btn_logger_definition)
        logger_menu.setToolTipsVisible(True)
        self.act_logger_definition = logger_menu.addAction("")
        self.act_logger_definition.setEnabled(False)
        logger_menu.addSeparator()
        self.btn_logger_import = ui_language.menu_action(logger_menu, "Import XML…", self._on_import_logger_definition)
        self.btn_logger_reset = ui_language.menu_action(logger_menu, "Use Bundled", self._on_reset_logger_definition)
        self.btn_logger_definition.setMenu(logger_menu)
        source_actions.addWidget(self.btn_logger_definition)
        self.btn_live_open_log = ui_language.caption(QPushButton("Open CSV…"))
        self.btn_live_open_log.clicked.connect(self._on_open_live_log)
        source_actions.addWidget(self.btn_live_open_log)
        source_actions.addStretch()
        ctrl.addLayout(source_actions)
        acquisition = ResponsiveRow()
        interval_row = QHBoxLayout()
        interval_row.addWidget(ui_language.caption(QLabel("Interval:")))
        self.spin_interval = ConfigSpinBox()
        self.spin_interval.setRange(0, 5000)
        self.spin_interval.setSingleStep(100)
        self.spin_interval.setValue(self._live_settings().value("live/interval_ms", 0, type=int))
        ui_language.bind(self.spin_interval, "specialValueText", "Maximum rate")
        self.spin_interval.setSuffix(" ms")
        self.spin_interval.setMinimumWidth(140)
        ui_language.bind(self.spin_interval, "toolTip", "Minimum start-to-start poll period, including acquisition time. "
            "Maximum rate adds no artificial delay; USB/ECU response time sets the rate.")
        self.spin_interval.valueChanged.connect(
            lambda value: self._live_settings().setValue("live/interval_ms", value))
        interval_row.addWidget(self.spin_interval, 1)
        acquisition.addLayout(interval_row, 1)
        mode_row = QHBoxLayout()
        mode_row.addWidget(ui_language.caption(QLabel("Mode:")))
        self.cb_live_mode = ConfigComboBox()
        ui_language.choice(self.cb_live_mode, "Auto", "auto")
        ui_language.choice(self.cb_live_mode, "Telegram", "telegram")
        ui_language.choice(self.cb_live_mode, "Standard DS2", "ds2")
        ui_language.bind(self.cb_live_mode, "toolTip", "Auto chooses the smaller read plan for your channels and falls back to standard DS2. "
            "Telegram requires the batch to work. Standard uses grouped RAM reads. "
            "All modes use the selected logger definition.")
        mode_row.addWidget(self.cb_live_mode, 1)
        acquisition.addLayout(mode_row, 1)
        ctrl.addLayout(acquisition, 1)
        capture_actions = ResponsiveRow()
        self.chk_live_log = ui_language.caption(QCheckBox("Log to CSV"))
        self.chk_live_log.setChecked(True)
        ui_language.bind(self.chk_live_log, "toolTip", "Record every completed sample to logs/. Graphs also work with logging off.")
        capture_actions.addWidget(self.chk_live_log)
        self.btn_live_start = self._op_btn("Start Polling", "#1e5080", self._on_live_start)
        self.btn_live_stop = self._op_btn("Stop", "#7a1f1f", self._on_live_stop)
        capture_actions.addWidget(AdaptiveDialogActions([self.btn_live_start, self.btn_live_stop]), 1)
        ctrl.addLayout(capture_actions)
        lay.addLayout(ctrl)
        self.live_view = LiveDataView(
            tab, splitter=_PanelSplitter("live_data", Qt.Horizontal, [200, 700]))
        self.lbl_live_status = self.live_view.note
        self.live_view.selection_changed.connect(self._on_live_selection_changed)
        self.live_view.presentation_changed.connect(self._on_live_presentation_changed)
        instruments = self.live_view.gauges
        saved_size = self._live_settings().value("live/instrument_size", instruments.size_level, type=int)
        instruments.set_size(max(instruments.MIN_SIZE, min(instruments.MAX_SIZE, saved_size)))
        self.live_view.gauges.size_changed.connect(
            lambda value: self._live_settings().setValue("live/instrument_size", value))
        self.live_view.selection_buttons[1].clicked.connect(
            lambda: self._on_live_selection_changed(clear_all=True))
        ui_language.bind(self.live_view.channels, "toolTip", "Select channels to read, log and display. Your selection is remembered for this "
            "ECU and logger definition. Stop polling to change channels.")
        lay.addWidget(self.live_view, 1)

        ui_language.tab(self.tabs, tab, "  Live Data  ")
        self._refresh_logger_definition()
        self._set_live_buttons_enabled(False)
        self._set_roughness_buttons_enabled()

    def _refresh_logger_definition(self):
        try:
            status = self._logger_registry.status()
            self._live_definition_path = status.path
            self._live_definition_key = ("bundled" if status.bundled else
                                         hashlib.sha256(status.path.read_bytes()).hexdigest())
            ui_language.bind(self.btn_logger_definition, "text", "Logger: Bundled" if status.bundled else "Logger: Imported")
            definition_info = status.name + (" (bundled)" if status.bundled else " (imported)")
            definition_details = f"{definition_info}\n{status.path}"
            if status.bundled and self._is_ms42_ms43():
                definition_info = f"{self._ds2.family} BMW measurement definitions"
                definition_details = definition_info + " (built-in)"
            self.live_view.definition_path = status.path
            self._refresh_live_channels(force=True)
        except (OSError, ValueError, RuntimeError) as error:
            self._live_definition_path = None
            self._live_definition_key = None
            ui_language.bind(self.btn_logger_definition, "text", "Logger: Unavailable")
            definition_info = definition_details = f"Unavailable: {error}"
            self._refresh_live_channels(force=True)
        self.act_logger_definition.setText(self.btn_logger_definition.fontMetrics().elidedText(
            definition_info, Qt.ElideRight, self.btn_logger_definition.fontMetrics().averageCharWidth() * 60))
        self.act_logger_definition.setToolTip(definition_details)
        self.btn_logger_definition.setToolTip(definition_details)
        self._set_live_buttons_enabled(self._ds2 is not None)
        self._update_telegram_checkbox_state()

    @staticmethod
    def _live_settings():
        return QSettings("BimmerStein", "ECU Tool")

    def _live_logger_id(self):
        return logger_ecu_id(self._ecu_id, self._ecu_program_variant)

    def _has_live_measurement(self, channel_ids):
        status_ids = MS413_PROFILE_STATUS_IDS if self._live_logger_id() == "SHINDE1" else ()
        return any(key not in status_ids for key in channel_ids)

    def _refresh_live_channels(self, force=False):
        """Restore favorites by parameter ID; RAM addresses stay definition-owned."""
        if self._poller is not None:
            return
        variant = self._ecu_program_variant or self._ecu_variant or "unknown"
        if self._is_ms42_ms43():
            variant = f"{variant}/{self._ecu_cal_id or 'unknown'}"
        context = (f"live/channels/{self._ecu_id}/{variant}/{self._live_definition_key}"
                   if self._ecu_id and self._live_definition_key else None)
        if context == self._live_channel_context and not force:
            return
        if context is None and not force:
            self._live_channel_context = None
            self._update_telegram_checkbox_state()
            return  # Keep the completed capture available after disconnect.
        if context and self._is_ms42_ms43():
            from ms42_ms43_live import selection_catalog as family_catalog
            path = self._live_definition_path if self._live_definition_key != "bundled" else None
            self.live_view.definition_path = path
            self.live_view.family = self._ds2.family
            if path is None:
                ui_language.bind(self.btn_logger_definition, "text", 'Logger: {0} BMW', self._ds2.family)
                ui_language.bind(self.btn_logger_definition, "toolTip", "Built-in BMW measurement definitions")
                ui_language.bind(self.act_logger_definition, "text", '{0} BMW measurement definitions', self._ds2.family)
            try:
                catalog = family_catalog(self._ds2.family, path, self._ecu_cal_id)
            except (OSError, ValueError, RuntimeError) as error:
                catalog = ()
                self.lbl_live_status.setText(str(error))
                self._log(OperatorText('Live Data definition unavailable: {0}', error), "warn")
        else:
            self.live_view.family = None
            self.live_view.definition_path = self._live_definition_path
            if self._live_definition_key == "bundled":
                ui_language.bind(self.btn_logger_definition, "text", "Logger: Bundled")
                self.btn_logger_definition.setToolTip(str(self._live_definition_path))
                self.act_logger_definition.setText(Path(self._live_definition_path).name)
            catalog = (selection_catalog(self._live_logger_id(), self._live_definition_path)
                       if context else ())
        self._live_channel_context = context
        settings = self._live_settings()
        self._live_selected_ids = (settings.value(context, type=list)
                                  if context and settings.contains(context)
                                  else [key for key, _name, _unit in catalog[:3]])
        presentations = (settings.value(context.replace("live/channels/", "live/presentations/", 1), {})
                         if context else {})
        self._live_presentation_ids = (
            {key: mode for key, mode in presentations.items()
             if mode in ("gauge", "digital", "box")}
            if isinstance(presentations, dict) else {})
        self._set_live_catalog(catalog, clear=True)
        self._update_telegram_checkbox_state()

    def _set_live_catalog(self, catalog, clear=False):
        self._live_catalog = tuple(catalog)
        self.live_view.channel_ids = {name: key for key, name, _unit in self._live_catalog}
        self.live_view.limiter_channels = [
            name for key, name, _unit in self._live_catalog if key in LIMITER_CHANNEL_IDS]
        self.live_view.limiter_button.setVisible(
            self._live_definition_key == "bundled" and not self._is_ms42_ms43()
            and any(key == "BS_CUT_IGNITION_REQUEST" for key, _, _ in self._live_catalog))
        previous = self.live_view.blockSignals(True)
        try:
            rows = [(name, unit) for _key, name, unit in self._live_catalog]
            if clear:
                self.live_view.clear(rows)
            else:
                self.live_view.set_channels(rows)
            self.live_view.set_selected_channels(
                [name for key, name, _unit in self._live_catalog
                 if key in self._live_selected_ids])
            self.live_view.set_presentations(
                {name: self._live_presentation_ids[key]
                 for key, name, _unit in self._live_catalog
                 if key in self._live_presentation_ids})
        finally:
            self.live_view.blockSignals(previous)

    def _on_live_presentation_changed(self, name, mode):
        if not self._live_channel_context or mode not in ("gauge", "digital", "box"):
            return
        key = next((key for key, channel, _unit in self._live_catalog if channel == name), None)
        if key is None:
            return
        self._live_presentation_ids[key] = mode
        self._live_settings().setValue(
            self._live_channel_context.replace("live/channels/", "live/presentations/", 1),
            self._live_presentation_ids)

    def _on_live_selection_changed(self, clear_all=False):
        if self._poller is not None or not self._live_channel_context:
            return
        names = set(self.live_view.selected_channels())
        available = {key for key, _name, _unit in self._live_catalog}
        # Keep favorites temporarily hidden by runtime patch/profile admission.
        self._live_selected_ids = (
            [key for key in self._live_selected_ids if key not in available and not clear_all]
            + [key for key, name, _unit in self._live_catalog if name in names])
        self._live_settings().setValue(self._live_channel_context, self._live_selected_ids)
        self._set_live_buttons_enabled(self._ds2 is not None)

    def _on_import_logger_definition(self):
        if self._poller or getattr(self, "_task_busy", False):
            return
        path, _ = QFileDialog.getOpenFileName(
            self, ui_language.tr("Import Logger Definition"), "", ui_language.file_filters("XML Files (*.xml)"))
        if not path:
            return
        try:
            self._logger_registry.import_file(path)
        except (OSError, ValueError, RuntimeError) as error:
            QMessageBox.warning(self, ui_language.tr("Logger Definition Rejected"), ui_language.operator_message(error))
            return
        self._refresh_logger_definition()

    def _on_reset_logger_definition(self):
        if self._poller or getattr(self, "_task_busy", False):
            return
        try:
            self._logger_registry.reset_to_bundled()
        except (OSError, ValueError, RuntimeError) as error:
            QMessageBox.warning(self, ui_language.tr("Logger Definition Unavailable"), ui_language.operator_message(error))
            return
        self._refresh_logger_definition()

    def _on_open_live_log(self):
        from live_data_view import show_log
        path, _ = QFileDialog.getOpenFileName(
            self, ui_language.tr("Open Live Data Log"), LOG_DIR, ui_language.file_filters("CSV Logs (*.csv)"))
        if path:
            show_log(self, path)

    def _on_live_start(self):
        from live_data import live_data_supported
        if (not self._ds2 or self._poller or self._roughness_poller
                or getattr(self, "_task_busy", False)
                or self._actuator_cleanup_pending or self._ms42_ms43_link_unavailable()):
            return
        mode = self.cb_live_mode.currentData()
        interval_ms = self.spin_interval.value()
        log_path = None
        try:
            self._refresh_live_channels()
            if (not self._is_ms42_ms43() and (self._live_definition_path is None or not live_data_supported(
                    self._live_logger_id(), self._live_definition_path))):
                raise ValueError("The selected logger definition has no channels for this ECU ID.")
            # Re-admit retained favorites each capture: a temporary profile failure
            # must not leave a checked channel absent from the next read/CSV plan.
            if self._is_ms42_ms43():
                valid_ids = {key for key, _name, _unit in self._live_catalog}
            else:
                valid_ids = {key for key, _name, _unit in selection_catalog(
                    self._live_logger_id(), self._live_definition_path)}
            valid_ids.update(key for key, _name, _unit in self._live_catalog)
            selected_ids = tuple(key for key in self._live_selected_ids if key in valid_ids)
            if not self._has_live_measurement(selected_ids):
                raise ValueError("Select at least one measurement channel.")
            if self.chk_live_log.isChecked():
                os.makedirs(LOG_DIR, exist_ok=True)
                stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S_%f")
                log_path = os.path.join(LOG_DIR, f"ds2_{mode}_{stamp}.csv")
            if self._is_ms42_ms43():
                from ms42_ms43_live import MS42MS43LiveDataPoller
                poller = MS42MS43LiveDataPoller(
                    ecu=self._ds2, interval=interval_ms / 1000.0, use_telegram=mode != "ds2",
                    telegram_fallback=mode == "auto", selected_ids=selected_ids,
                    ecu_id=self._ecu_cal_id, definition_path=(
                        self._live_definition_path if self._live_definition_key != "bundled" else None))
            else:
                poller = LiveDataPoller(
                    interval=interval_ms / 1000.0, use_telegram=mode != "ds2",
                    telegram_fallback=mode == "auto", definition_path=self._live_definition_path,
                    ecu_id=self._ecu_id,
                    ecu_variant=self._ecu_program_variant, ds2=self._ds2,
                    selected_ids=selected_ids)
            poller.start(log_path=log_path)
        except (OSError, ValueError, RuntimeError) as error:
            QMessageBox.warning(self, ui_language.tr("Cannot Start Live Data"), ui_language.operator_message(error))
            return
        self._poller = poller
        self._set_live_catalog(self._live_catalog, clear=True)
        self._live_sample_sequence = 0
        self._live_log_basename = os.path.basename(log_path) if log_path else ""
        self._live_timer.start()
        self._set_roughness_buttons_enabled()
        self._update_telegram_checkbox_state()
        self.btn_live_start.setEnabled(False)
        self.btn_live_stop.setEnabled(True)
        rate_label = f"{interval_ms} ms" if interval_ms else "maximum rate"
        self.lbl_live_status.setText(f"{self.cb_live_mode.currentText()} · {rate_label}")
        self._log(OperatorText('Live Data started ({0}, {1})', self.cb_live_mode.currentText(), rate_label), "ok")

    def _append_live_samples(self):
        if self._poller.profile_ready:
            catalog = self._poller.available_channels()
            available = {key for key, _name, _unit in catalog}
            unavailable = tuple(row for row in self._live_catalog
                                if row[0] in self._live_selected_ids and row[0] not in available)
            catalog += unavailable
            if catalog != self._live_catalog:
                self._set_live_catalog(catalog)
            reasons = self._poller.unavailable_reasons
            self.live_view.set_unavailable_channels({
                name: reasons.get(key, "Not supported by the current ECU profile")
                for key, name, _unit in unavailable})
        sequence, dropped, _rows, channels, samples = self._poller.completed_samples_since(
            self._live_sample_sequence)
        self._live_sample_sequence = sequence
        self.live_view.append_samples(channels, samples, dropped)
        if dropped:
            self._log(OperatorText('Live Data display missed {0} samples; the CSV is unaffected.', dropped), "warn")

    def _on_live_stop(self):
        was_polling = self._poller is not None
        self._live_timer.stop()
        rows = self._poller.csv_rows if self._poller else 0
        error = None
        if self._poller:
            self._poller.stop()
            error = self._poller.terminal_error
            self._append_live_samples()
            rows = self._poller.csv_rows
            self._poller = None
        self._set_live_buttons_enabled(self._ds2 is not None)
        self._set_roughness_buttons_enabled()
        self._update_telegram_checkbox_state()
        stop_msg = (f"Stopped — {rows:,} rows logged to {self._live_log_basename}"
                    if self._live_log_basename and rows else "Stopped")
        self._live_log_basename = ""
        self.lbl_live_status.setText(f"Stopped — Error: {error}" if error else stop_msg)
        if error:
            self._log(OperatorText('Live Data: {0}', error), "warn")
        elif was_polling:
            self._log("Live data polling stopped", "info")

    def _refresh_live_display(self):
        if not self._poller:
            return
        self._append_live_samples()
        for error in self._poller.pop_errors():
            self._log(OperatorText('Live Data: {0}', error), "warn")
        mode = {"telegram": "Telegram", "standard": "Standard DS2"}.get(
            self._poller.acquisition_mode, "Preparing channels")
        file_info = (f" · {self._live_log_basename} [{self._poller.csv_rows:,} rows]"
                     if self._live_log_basename else " · CSV off")
        self.lbl_live_status.setText(
            f"{mode} · {self._poller.sample_rate:.1f} samples/s" + file_info)
        if self._poller.terminal_error:
            self._on_live_stop()

    def _update_telegram_checkbox_state(self):
        """Refresh live acquisition controls after connect, stop, or mode changes."""
        idle = self._poller is None and not getattr(self, "_task_busy", False)
        for widget in (self.cb_live_mode, self.spin_interval, self.chk_live_log,
                       self.btn_logger_import, self.btn_logger_reset):
            widget.setEnabled(idle)
        self.live_view.set_selection_enabled(idle and self._live_channel_context is not None)

    def _set_live_buttons_enabled(self, enabled: bool):
        self.btn_live_start.setEnabled(
            enabled and self._poller is None and self._roughness_poller is None
            and (self._is_ms42_ms43() or self._live_definition_path is not None)
            and not self._actuator_cleanup_pending and not self._ms42_ms43_link_unavailable()
            and self._has_live_measurement(
                key for key, _, _ in self._live_catalog if key in self._live_selected_ids))
        self.btn_live_stop.setEnabled(self._poller is not None)
        self._set_actuator_buttons_enabled()

    def _set_roughness_buttons_enabled(self):
        variant = self._ecu_program_variant or self._ecu_variant
        self.btn_roughness_start.setEnabled(
            self._ds2 is not None and roughness_supported(variant)
            and self._roughness_poller is None and self._poller is None
            and not self._task_busy
            and not self._actuator_cleanup_pending
            and not self._ms42_ms43_link_unavailable()
            and not self._transmission_recovery_quarantined())
        self.btn_roughness_stop.setEnabled(self._roughness_poller is not None)
        poller = self._roughness_poller
        ui_language.bind(self.btn_roughness_stop, "text",
                         "Retry Stop" if poller is not None and not poller.is_running
                         and not poller.stop_confirmed else "Stop")

    def _on_roughness_start(self):
        variant = self._ecu_program_variant or self._ecu_variant
        self._refresh_transmission_recovery_quarantine(announce=True)
        if (self._ds2 is None or self._roughness_poller is not None
                or self._poller is not None or self._task_busy
                or self._actuator_cleanup_pending
                or self._ms42_ms43_link_unavailable()
                or self._transmission_recovery_quarantined()):
            return
        try:
            poller = RoughnessPoller(self._ds2, variant)
            self._roughness_started_at = time.monotonic()
            poller.start()
        except (ValueError, RuntimeError) as error:
            QMessageBox.warning(self, ui_language.tr("Cylinder Roughness"), ui_language.operator_message(error))
            return
        self._roughness_poller = poller
        self._roughness_stopping = False
        self.roughness_view.reset()
        ui_language.bind(self.lbl_roughness_status, "text", "Starting BMW roughness check…")
        self._roughness_timer.start()
        self._set_live_buttons_enabled(True)
        self._set_roughness_buttons_enabled()

    def _on_roughness_stop_clicked(self):
        poller = self._roughness_poller
        if poller is not None and not poller.is_running and not poller.stop_confirmed:
            poller.retry_stop()
        self._on_roughness_stop()

    def _on_roughness_stop(self):
        poller = self._roughness_poller
        if poller is None:
            return True
        self._roughness_stopping = True
        self._roughness_timer.stop()
        if not poller.stop(timeout=0):
            if poller.is_running:
                ui_language.bind(self.lbl_roughness_status, "text", "Stopping · Ending the BMW roughness session…")
                self._roughness_timer.start()
            else:
                self._consume_roughness_readings(poller)
                for error in poller.pop_errors():
                    self._log(error, "warn")
                self.roughness_view.set_unavailable()
                ui_language.bind(self.lbl_roughness_status, "text", "ECU Stop unconfirmed · Select Retry Stop before another ECU operation.")
            self._set_roughness_buttons_enabled()
            return False
        self._consume_roughness_readings(poller)
        errors = poller.pop_errors()
        for error in errors:
            self._log(error, "warn")
        self._roughness_poller = None
        self._roughness_stopping = False
        self.roughness_view.set_unavailable()
        self.lbl_roughness_status.setText(
            f"Stopped — {errors[-1]}" if errors else "Stopped · Capture retained.")
        self._set_live_buttons_enabled(self._ds2 is not None)
        self._set_roughness_buttons_enabled()
        return True

    def _consume_roughness_readings(self, poller):
        for reading in poller.drain_readings():
            if reading is None:
                self.roughness_view.set_unavailable()
            else:
                self.roughness_view.add_sample(
                    max(0., reading.timestamp - self._roughness_started_at), reading.cylinders)

    def _refresh_roughness_display(self):
        poller = self._roughness_poller
        if poller is None:
            return
        self._consume_roughness_readings(poller)
        last_error = None
        for error in poller.pop_errors():
            self._log(error, "warn")
            self.lbl_roughness_status.setText(error)
            last_error = error
        if not poller.is_running or self._roughness_stopping:
            if self._on_roughness_stop() and last_error:
                ui_language.bind(self.lbl_roughness_status, "text", 'Stopped — {0}', last_error)
            return
        reading = poller.latest_reading()
        if reading is not None:
            state = {
                "available": "Monitoring",
                "partial": "Monitoring · Some cylinders unavailable",
                "engine_stopped": "Engine stopped · Waiting for the engine to run",
                "unavailable": "Waiting for valid cylinder measurements",
            }[reading.state]
            rpm = f" · {reading.rpm:.0f} rpm" if reading.rpm is not None else ""
            elapsed = max(0., reading.timestamp - self._roughness_started_at)
            ui_language.bind(self.lbl_roughness_status, "text", '{0}{1} · Last read {2} s', state, rpm, f'{elapsed:.1f}')
        elif last_error:
            self.roughness_view.set_unavailable()

    # ── Adaptations tab ──────────────────────────────────────────────────

    def _build_adaptations_tab(self):
        tab = QWidget()
        lay = QVBoxLayout(tab)
        lay.setSpacing(12)

        controls = ResponsiveRow()
        adaptation_actions = QHBoxLayout()
        adaptation_actions.setSpacing(8)
        self.btn_read_adaptations = self._op_btn(
            "Read Adaptations", "#1e5080", self._on_read_adaptations)
        self.btn_read_adaptations.setEnabled(False)
        adaptation_actions.addWidget(self.btn_read_adaptations)
        self.btn_reset_adapt = self._op_btn(
            "Reset Adaptations", "#4a3a00", self._on_reset_adaptations
        )
        ui_language.bind(self.btn_reset_adapt, "toolTip", "Clear ECU learned adaptations over DS2 (command 0x43).\n"
            "Choose which adaptation to clear in the next dialog.\n"
            "The ECU will re-learn on the next drive cycle.")
        self.btn_reset_adapt.setEnabled(False)
        adaptation_actions.addWidget(self.btn_reset_adapt)
        controls.addLayout(adaptation_actions)
        self.lbl_adapt_status = ui_language.caption(QLabel("Not read"))
        self.lbl_adapt_status.setStyleSheet("color:#aaa; font-style:italic;")
        self.lbl_adapt_status.setWordWrap(True)
        self.lbl_adapt_status.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        controls.addWidget(self.lbl_adapt_status, 1)
        adaptation_guidance = QVBoxLayout()
        adaptation_guidance.setSpacing(4)
        adaptation_guidance.addLayout(controls)

        note = ui_language.caption(QLabel(
            "Reads stored fuel, throttle, and knock adaptations directly from the connected "
            "ECU. No external definition file is required."))
        note.setWordWrap(True)
        note.setStyleSheet("color:#999; padding:2px 4px;")
        adaptation_guidance.addWidget(note)
        lay.addLayout(adaptation_guidance)

        fuel_group = ui_language.caption(_TitleClearanceGroup("Fuel and Throttle Adaptations"), "title")
        fuel_group.setStyleSheet(_SECTION_GB)
        fuel_layout = QVBoxLayout(fuel_group)
        fuel_layout.setSpacing(8)
        self.adapt_fuel_table = _CompactTableWidget(3, 4)
        self.adapt_fuel_table.setFont(monospace_font(self))
        ui_language.headers(self.adapt_fuel_table, ["Adaptation", "Bank 1", "Bank 2", "Unit"])
        self.adapt_fuel_table.verticalHeader().setVisible(False)
        row_height = max(26, self.adapt_fuel_table.fontMetrics().lineSpacing() + 8)
        self.adapt_fuel_table.verticalHeader().setDefaultSectionSize(row_height)
        self.adapt_fuel_table.setFixedHeight(
            3 * row_height + self.adapt_fuel_table.horizontalHeader().sizeHint().height()
            + 2 * self.adapt_fuel_table.frameWidth())
        self.adapt_fuel_table.horizontalHeader().setSectionResizeMode(
            0, QHeaderView.Stretch)
        for column in (1, 2, 3):
            self.adapt_fuel_table.horizontalHeader().setSectionResizeMode(
                column, QHeaderView.ResizeToContents)
        self.adapt_fuel_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.adapt_fuel_table.setSelectionMode(QAbstractItemView.NoSelection)
        self.adapt_fuel_table.setAlternatingRowColors(True)
        self.adapt_fuel_table.setStyleSheet(_ANALYZER_TABLE_STYLE)
        for row, (name, unit) in enumerate((
                ("Additive Fuel Adaptation (.IdleFT)", "ms"),
                ("Multiplicative Fuel Adaptation (LTFT)", "%"),
                ("Throttle Position Adaptation", "%"))):
            label = QTableWidgetItem(ui_language.tr(name))
            label.setData(Qt.UserRole + 32, name)
            self.adapt_fuel_table.setItem(row, 0, label)
            self.adapt_fuel_table.setItem(row, 1, QTableWidgetItem("—"))
            self.adapt_fuel_table.setItem(row, 2, QTableWidgetItem("—"))
            self.adapt_fuel_table.setItem(row, 3, QTableWidgetItem(unit))
        fuel_layout.addWidget(self.adapt_fuel_table)
        self.adapt_fuel_table.horizontalHeader().sectionResized.connect(self._fit_adaptation_fuel_table)
        self._fit_adaptation_fuel_table()
        lay.addWidget(fuel_group)

        knock_group = ui_language.caption(_TitleClearanceGroup("Knock Adaptation (° correction)"), "title")
        knock_group.setStyleSheet(_SECTION_GB)
        knock_layout = QVBoxLayout(knock_group)
        knock_layout.setSpacing(8)
        self.adapt_knock_tabs = QTabWidget()
        self.adapt_knock_tabs.setUsesScrollButtons(True)
        self.adapt_knock_tabs.tabBar().setExpanding(True)
        self.adapt_knock_tabs.setStyleSheet(
            "QTabBar::tab { min-width:70px; padding:6px 12px; }")
        self._adapt_knock_tables = []
        for index in range(6):
            table = _CompactTableWidget(16, 4)
            table.setHorizontalHeaderLabels(["—"] * 4)
            table.setVerticalHeaderLabels(["—"] * 16)
            table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
            table.setEditTriggers(QAbstractItemView.NoEditTriggers)
            table.setSelectionMode(QAbstractItemView.NoSelection)
            table.setAlternatingRowColors(True)
            table.setStyleSheet(_ANALYZER_TABLE_STYLE)
            table.setFont(monospace_font(self))
            table.verticalHeader().setDefaultSectionSize(max(26, table.fontMetrics().lineSpacing() + 8))
            for row in range(16):
                for column in range(4):
                    item = QTableWidgetItem("—")
                    item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                    table.setItem(row, column, item)
            self._adapt_knock_tables.append(table)
            ui_language.tab(self.adapt_knock_tabs, table, "Table {0}", index + 1)
        knock_layout.addWidget(self.adapt_knock_tabs)
        lay.addWidget(knock_group, 1)
        self._ms41_adaptation_groups = (fuel_group, knock_group)
        self._ms42_ms43_adapt_values = QTableWidget(0, 3)
        self._ms42_ms43_adapt_values.setFont(monospace_font(self))
        ui_language.headers(self._ms42_ms43_adapt_values, ["Adaptation", "Value", "Unit"])
        self._ms42_ms43_adapt_values.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self._ms42_ms43_adapt_values.verticalHeader().hide()
        self._ms42_ms43_adapt_values.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self._ms42_ms43_adapt_values.setAlternatingRowColors(True)
        self._ms42_ms43_adapt_values.hide()
        lay.addWidget(self._ms42_ms43_adapt_values, 1)

        ui_language.tab(self.tabs, tab, "  Adaptations  ")

    def _fit_adaptation_fuel_table(self, *_args):
        table = getattr(self, "adapt_fuel_table", None)
        if table is None or getattr(self, "_fitting_adapt_fuel", False):
            return
        self._fitting_adapt_fuel = True
        try:
            table.ensurePolished()
            table.resizeRowsToContents()
            height = (sum(table.rowHeight(row) for row in range(table.rowCount()))
                      + table.horizontalHeader().sizeHint().height() + table.frameWidth() * 2)
            if table.height() != height:
                table.setFixedHeight(height)
        finally:
            self._fitting_adapt_fuel = False

    def _clear_adaptation_measurements(self, status="Not read"):
        """Retire previous readings and ECU-specific axes, keeping the fuel labels and units."""
        ui_language.bind(self.lbl_adapt_status, "text", status)
        family_table = self._is_ms42_ms43()
        self._ms42_ms43_adapt_values.setRowCount(0)
        self._ms42_ms43_adapt_values.setVisible(family_table)
        for group in self._ms41_adaptation_groups:
            group.setVisible(not family_table)
        for row in range(self.adapt_fuel_table.rowCount()):
            for column in (1, 2):
                self.adapt_fuel_table.item(row, column).setText("—")
        for index, table in enumerate(self._adapt_knock_tables):
            ui_language.tab_title(self.adapt_knock_tabs, index, "Table {0}", index + 1)
            table.setHorizontalHeaderLabels(["—"] * table.columnCount())
            table.setVerticalHeaderLabels(["—"] * table.rowCount())
            for row in range(table.rowCount()):
                for column in range(table.columnCount()):
                    table.item(row, column).setText("—")

    def _adaptation_reset_failed(self, error):
        self._clear_adaptation_measurements("Adaptation reset not confirmed")
        QMessageBox.critical(self, ui_language.tr("Adaptation reset not confirmed"),
                             ui_language.operator_message(error))

    def _on_read_adaptations(self):
        if not self._ds2:
            return
        ecu_id = self._ecu_id
        if not ecu_id:
            QMessageBox.warning(
                self, ui_language.tr("ECU ID Required"),
                ui_language.tr("Reconnect to identify the ECU before reading adaptations."))
            return

        ui_language.bind(self.lbl_adapt_status, "text", "Reading…")

        def task(log_fn, progress_fn):
            log_fn(OperatorText('Reading adaptations for ECU ID {0}…', ecu_id), "info")
            progress_fn(0, 1, "Reading adaptations")
            if self._is_ms42_ms43():
                from ms42_ms43_live import read_adaptations as family_adaptations
                result = family_adaptations(self._ds2, ecu_id=self._ecu_cal_id)
            else:
                result = read_adaptations(self._ds2, ecu_id)
            progress_fn(1, 1, "Adaptations read")
            return result

        def done(result):
            self._show_adaptations(result)
            errors = result.get("errors", ())
            self.lbl_adapt_status.setText(ui_language.operator_message(
                f"Read from ECU {result['ecu_id']}" + (" — some values unavailable" if errors else "")))
            for error in errors:
                self._log(str(error), "warn")
            self._log("Adaptations read." if errors else "Adaptations read successfully.",
                      "warn" if errors else "ok")

        def failed(error):
            self._clear_adaptation_measurements("Read failed")
            QMessageBox.critical(self, ui_language.tr("Adaptation Read Failed"), ui_language.operator_message(error))

        self._run_task(task, on_success=done, on_failure=failed)

    def _show_adaptations(self, result):
        family_values = result.get("values")
        for group in self._ms41_adaptation_groups:
            group.setVisible(family_values is None)
        self._ms42_ms43_adapt_values.setVisible(family_values is not None)
        if family_values is not None:
            self._ms42_ms43_adapt_values.setRowCount(len(family_values))
            for row, values in enumerate(family_values):
                for column, value in enumerate(values):
                    text = "—" if value is None else f"{value:.2f}" if isinstance(value, float) else str(value)
                    item = QTableWidgetItem(text)
                    if column == 0:
                        item.setData(Qt.UserRole + 32, text)
                        item.setText(ui_language.tr(text))
                    if column == 1:
                        item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                    self._ms42_ms43_adapt_values.setItem(row, column, item)
            self._ms42_ms43_adapt_values.resizeRowsToContents()
            if "knock" not in result:
                return
            self._ms41_adaptation_groups[1].show()
        else:
            fuel_values = (result["additive"], result["ltft"], (result["throttle"], None))
            for row, values in enumerate(fuel_values):
                for column, value in enumerate(values, 1):
                    text = "—" if value is None else f"{value:.2f}"
                    if row == 1 and value is not None and 0 < abs(value) < 0.005:
                        # One LTFT count is about 0.0015%. Keep a nonzero reading visible.
                        text = f"{value:.3f}"
                    item = self.adapt_fuel_table.item(row, column)
                    item.setText(text)
                    item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)

        labels = result.get("knock_labels", ())
        for index in range(self.adapt_knock_tabs.count()):
            if index >= len(labels):
                ui_language.tab_title(self.adapt_knock_tabs, index, "Table {0}", index + 1)
            elif labels[index] == f"Ignition slot {index + 1}":
                ui_language.tab_title(self.adapt_knock_tabs, index, "Ignition slot {0}", index + 1)
            else:
                self.adapt_knock_tabs.widget(index).setProperty("_i18n_tab", None)
                self.adapt_knock_tabs.setTabText(index, labels[index])

        load_headers = [f"{value:.0f}" for value in result["load"]]
        rpm_headers = [f"{value:.0f}" for value in result["rpm"]]
        for table, values in zip(self._adapt_knock_tables, result["knock"]):
            table.setHorizontalHeaderLabels(load_headers)
            table.setVerticalHeaderLabels(rpm_headers)
            for row in range(16):
                for column in range(4):
                    table.item(row, column).setText(f"{values[row][column]:.2f}")
        self._fit_adaptation_fuel_table()

    # ── ROM Analyzer tab ─────────────────────────────────────────────────

    def _build_analyzer_tab(self):
        tab = QWidget()
        lay = QVBoxLayout(tab)
        lay.setSpacing(12)

        btn_bar = ResponsiveRow()
        btn_load = self._op_btn("Load ROM / Tune File…", "#3d3d3d", self._on_analyze_file)
        btn_bar.addWidget(btn_load)
        definition_row = QHBoxLayout()
        definition_row.addWidget(ui_language.caption(QLabel("Definition:")))
        self.cb_analyzer_definition = ConfigComboBox()
        self.cb_analyzer_definition.setMinimumContentsLength(20)
        self.cb_analyzer_definition.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        ui_language.bind(self.cb_analyzer_definition, "toolTip", "Registered definitions are copied to your BimmerStein user-data folder.")
        self.cb_analyzer_definition.currentIndexChanged.connect(
            self._on_analyzer_definition_changed
        )
        definition_row.addWidget(self.cb_analyzer_definition, 1)
        btn_bar.addLayout(definition_row, 1)
        self.btn_analyzer_load_definition = ui_language.caption(QPushButton("Load Definition..."))
        self.btn_analyzer_load_definition.clicked.connect(self._on_load_definition)
        btn_bar.addWidget(self.btn_analyzer_load_definition)
        self.btn_analyzer_delete_definition = ui_language.caption(QPushButton("Delete"))
        self.btn_analyzer_delete_definition.clicked.connect(self._on_delete_definition)
        btn_bar.addWidget(self.btn_analyzer_delete_definition)
        file_section = QVBoxLayout()
        file_section.setSpacing(4)
        file_section.addLayout(btn_bar)
        self.analyzer_source_label = ui_language.caption(_ElidedLabel("No ROM is loaded."))
        self.analyzer_source_label.setObjectName("analyzer_source")
        self.analyzer_source_label.setStyleSheet("color:#aaa;")
        file_section.addWidget(self.analyzer_source_label)
        lay.addLayout(file_section)

        _gb_style = """
            QGroupBox { color:#aaa; font-weight:bold; border:1px solid #444;
                        border-radius:4px; margin-top:6px; padding-top:4px; }
            QGroupBox::title { subcontrol-origin:margin; left:10px; padding:0 4px; }
        """
        # Summary group
        summary_group = ui_language.caption(QGroupBox("File Summary"), "title")
        summary_group.setStyleSheet(_gb_style)
        summary_grid  = QGridLayout(summary_group)
        summary_grid.setContentsMargins(8, 12, 8, 8)
        summary_grid.setHorizontalSpacing(8)
        summary_grid.setVerticalSpacing(4)
        summary_grid.setColumnStretch(1, 1)
        self._analyzer_labels = {}
        self._analyzer_field_names = {}
        fields = [
            ("File Type",     "file_type"),
            ("Variant",       "variant"),
            ("ECU ID",        "ecu_id"),
            ("CAL ID",        "cal_id"),
            ("VIN",           "vin"),
            ("ISN",           "isn"),
            ("Matched Definition", "matched"),
            ("Checksum Check","checksum"),
        ]
        summary_grid.setColumnStretch(3, 1)
        for index, (label, key) in enumerate(fields):
            row, column = divmod(index, 2)
            lk = ui_language.caption(QLabel(f"{label}:"))
            lk.setStyleSheet("font-weight:bold; color:#aaa;")
            lk.setWordWrap(True)
            lv = QLabel("—")
            lv.setStyleSheet("color:#e0e0e0;")
            lv.setWordWrap(True)
            lv.setTextFormat(Qt.RichText if key == "isn" else Qt.PlainText)
            summary_grid.addWidget(lk, row, column * 2, Qt.AlignTop)
            summary_grid.addWidget(lv, row, column * 2 + 1, Qt.AlignTop)
            self._analyzer_labels[key] = lv
            self._analyzer_field_names[key] = lk
        lay.addWidget(summary_group)

        # Checksum detail
        cs_detail_label = ui_language.caption(QLabel("Checksum detail:"))
        cs_detail_label.setStyleSheet("color:#aaa;")
        status_row = ResponsiveRow()
        checksum_panel = QWidget()
        checksum_section = QVBoxLayout(checksum_panel)
        checksum_section.setContentsMargins(0, 0, 0, 0)
        checksum_section.setSpacing(4)
        checksum_section.addWidget(cs_detail_label)
        self.analyzer_cs_detail = _AnalyzerDetailText(4)
        self.analyzer_cs_detail.setFont(monospace_font(self.analyzer_cs_detail))
        self.analyzer_cs_detail.setStyleSheet(
            "background:#1a1a1a; color:#aaa; border:1px solid #444; padding:2px;"
        )
        checksum_section.addWidget(self.analyzer_cs_detail)
        status_row.addWidget(checksum_panel, 1)
        lay.addLayout(status_row)

        # Parameters supplied by the selected calibration definition.
        scalar_group = ui_language.caption(QGroupBox("Parameters"), "title")
        scalar_group.setStyleSheet(_gb_style)
        scalar_lay   = DataPageLayout(scalar_group)
        scalar_lay.setContentsMargins(8, 8, 8, 8)
        scalar_lay.setSpacing(8)

        filt_row = ResponsiveRow()
        search_group = QHBoxLayout()
        search_group.setSpacing(8)
        filt_lbl = ui_language.caption(QLabel("Filter:"))
        filt_lbl.setStyleSheet("color:#aaa;")
        search_group.addWidget(filt_lbl)
        self.analyzer_filter = QLineEdit()
        ui_language.bind(self.analyzer_filter, "placeholderText", "type to filter by name or category…")
        self.analyzer_filter.textChanged.connect(self._apply_analyzer_filter)
        search_group.addWidget(self.analyzer_filter, 1)
        filt_row.addLayout(search_group, 1)
        count_group = ResponsiveRow()
        self.chk_scalars_only = ui_language.caption(QCheckBox("Scalars only"))
        self.chk_scalars_only.setStyleSheet("color:#aaa;")
        self.chk_scalars_only.stateChanged.connect(self._apply_analyzer_filter)
        count_group.addWidget(self.chk_scalars_only)
        self.lbl_param_count = QLabel("")
        self.lbl_param_count.setStyleSheet("color:#aaa;")
        count_group.addWidget(self.lbl_param_count)
        filt_row.addLayout(count_group)
        self.btn_analyzer_parameters_window = ui_language.caption(QPushButton("Open in Window..."))
        self.btn_analyzer_parameters_window.setEnabled(False)
        self.btn_analyzer_parameters_window.clicked.connect(
            self._open_analyzer_parameters_window
        )
        filt_row.addWidget(self.btn_analyzer_parameters_window)
        scalar_lay.addLayout(filt_row)

        self.scalar_table = _create_analyzer_table()
        self.scalar_table.setMinimumHeight(
            self.scalar_table.horizontalHeader().sizeHint().height()
            + 2 * max(self.scalar_table.verticalHeader().defaultSectionSize(),
                      self.scalar_table.fontMetrics().lineSpacing() + 8)
            + 2 * self.scalar_table.frameWidth())
        install_header_caption_sizing(self.scalar_table)
        self._analyzer_params = []   # full unfiltered list
        scalar_lay.addWidget(self.scalar_table, 1)

        # Warnings box
        self.analyzer_warns_group = ui_language.caption(_TitleClearanceGroup("⚠  Warnings"), "title")
        self.analyzer_warns_group.setStyleSheet(
            _gb_style.replace("color:#aaa", "color:#e8c46a")
              .replace("border:1px solid #444", "border:1px solid #806000")
        )
        warns_lay = QVBoxLayout(self.analyzer_warns_group)
        warns_lay.setContentsMargins(4, 4, 4, 4)
        self.analyzer_warns = _AnalyzerDetailText(3)
        self.analyzer_warns.setFont(monospace_font(self.analyzer_warns))
        self.analyzer_warns.setStyleSheet(
            "background:#1a1a1a; color:#e8c46a; border:none;"
        )
        warns_lay.addWidget(self.analyzer_warns)
        self.analyzer_warns_group.setVisible(False)
        status_row.addWidget(self.analyzer_warns_group, 1)
        lay.addWidget(scalar_group, 1)

        ui_language.tab(self.tabs, tab, "  ROM Analyzer  ")
        self._refresh_analyzer_definitions()

    def _refresh_analyzer_definitions(self, selected_name=None):
        names = self._definition_registry.names()
        active = selected_name if selected_name in names else self._definition_registry.active_name()
        self.cb_analyzer_definition.blockSignals(True)
        try:
            self.cb_analyzer_definition.clear()
            ui_language.choice(self.cb_analyzer_definition, "No definition selected", None)
            for name in names:
                self.cb_analyzer_definition.addItem(name, name)
            index = self.cb_analyzer_definition.findData(active)
            self.cb_analyzer_definition.setCurrentIndex(index if index >= 0 else 0)
        finally:
            self.cb_analyzer_definition.blockSignals(False)
        self.btn_analyzer_delete_definition.setEnabled(active is not None)

    def _on_analyzer_definition_changed(self):
        name = self.cb_analyzer_definition.currentData()
        try:
            self._definition_registry.set_active(name)
        except DefinitionRegistryError as exc:
            QMessageBox.critical(self, ui_language.tr("Definition Selection Failed"), ui_language.operator_message(exc))
            self._refresh_analyzer_definitions()
            return
        self.btn_analyzer_delete_definition.setEnabled(name is not None)
        self._log(
            OperatorText('ROM Analyzer definition: {0}', name or 'none selected'),
            "ok" if name else "warn",
        )
        self._reanalyze_loaded_file()

    def _on_load_definition(self):
        path, _ = QFileDialog.getOpenFileName(
            self,
            ui_language.tr("Select Calibration Definition"),
            "",
            ui_language.file_filters("Calibration Definitions (*.xml *.xdf);;All Files (*)"),
        )
        if not path:
            return
        try:
            try:
                result = self._definition_registry.import_file(path)
            except DefinitionConflictError as conflict:
                answer = QMessageBox.question(
                    self,
                    ui_language.tr("Replace Registered Definition?"),
                    ui_language.tr("A different definition named '{0}' is already registered. Replace the registered copy?\n\nThe original source file will not be changed.", conflict.destination.name),
                    QMessageBox.Yes | QMessageBox.Cancel,
                    QMessageBox.Cancel,
                )
                if answer != QMessageBox.Yes:
                    return
                result = self._definition_registry.import_file(path, replace=True)
            self._definition_registry.set_active(result.path.name)
        except DefinitionRegistryError as exc:
            QMessageBox.critical(self, ui_language.tr("Definition Could Not Be Loaded"), ui_language.operator_message(exc))
            return

        self._refresh_analyzer_definitions(result.path.name)
        detail = (
            "The identical registered copy was selected."
            if result.identical
            else "The definition was copied into the application registry."
        )
        self._log(OperatorText('Definition ready: {0}. {1}', result.path.name, detail), "ok")
        self._reanalyze_loaded_file()

    def _on_delete_definition(self):
        name = self.cb_analyzer_definition.currentData()
        if not name:
            return
        answer = QMessageBox.question(
            self,
            ui_language.tr("Delete Registered Definition?"),
            ui_language.tr("Delete '{0}' from BimmerStein ECU Tool?\n\nOnly the registered copy will be deleted. The original source file is untouched.", name),
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            return
        try:
            self._definition_registry.delete(name)
        except DefinitionRegistryError as exc:
            QMessageBox.critical(self, ui_language.tr("Definition Could Not Be Deleted"), ui_language.operator_message(exc))
            return
        self._refresh_analyzer_definitions()
        self._log(OperatorText('Deleted registered definition: {0}', name), "ok")
        self._reanalyze_loaded_file()

    def _reanalyze_loaded_file(self):
        if self._analyzer_loaded_data is not None:
            self._show_analysis(self._analyzer_loaded_data, self._analyzer_loaded_path)

    def _open_analyzer_parameters_window(self):
        if self._analyzer_parameters_window is None:
            window = AnalyzerParametersWindow(self)
            window.closed.connect(self._on_analyzer_parameters_window_destroyed)
            self._analyzer_parameters_window = window
        self._sync_analyzer_parameters_window()
        self._analyzer_parameters_window.show()
        self._analyzer_parameters_window.raise_()
        self._analyzer_parameters_window.activateWindow()

    def _on_analyzer_parameters_window_destroyed(self, *_args):
        self._analyzer_parameters_window = None

    def _sync_analyzer_parameters_window(self):
        window = self._analyzer_parameters_window
        if window is None:
            return
        source_name = os.path.basename(self._analyzer_loaded_path) or ui_language.tr("Loaded data")
        definition_name = self.cb_analyzer_definition.currentData() or ui_language.tr("None selected")
        window.set_analysis(
            getattr(self, "_analyzer_params", []),
            getattr(self, "_analyzer_counts", (0, 0)),
            source_name,
            definition_name,
        )

    def _on_analyze_file(self):
        path, _ = QFileDialog.getOpenFileName(
            self, ui_language.tr("Select ROM or Tune File"), "", ui_language.file_filters("Binary Files (*.bin);;All Files (*)")
        )
        if not path:
            return
        try:
            with open(path, "rb") as f:
                data = f.read()
        except OSError as exc:
            QMessageBox.critical(self, ui_language.tr("File Could Not Be Loaded"), ui_language.operator_message(exc))
            return
        self._show_analysis(data, path)

    def _show_analysis(self, data: bytes, path: str = ""):
        profile = ms42_ms43_image.image_profile(data)
        try:
            options = ({"checksum_context": self._backup_mgr.checksum_context(data)}
                       if profile else {})
            result = analyze_rom(data, self._definition_registry.active_path(), **options)
        except ValueError as error:
            QMessageBox.warning(self, ui_language.tr("Image Analysis Unavailable"), ui_language.operator_message(error))
            return
        self._analyzer_loaded_data = bytes(data)
        self._analyzer_loaded_path = path
        ui_language.bind(self.analyzer_source_label, "text", "File: {0}",
                         os.path.basename(path) or ui_language.tr("Loaded data"))
        self.analyzer_source_label.setToolTip(str(path) or ui_language.tr("Loaded data"))
        self._analyzer_result = result
        self._render_analyzer_summary(result)

        self._analyzer_params = result.params
        self._analyzer_counts = (result.n_scalars, result.n_maps)
        self.btn_analyzer_parameters_window.setEnabled(True)
        self._apply_analyzer_filter()
        self._sync_analyzer_parameters_window()
        self._log(
            OperatorText('Analyzed: {0} — {1}, {2}, {3} scalars + {4} maps', os.path.basename(path), result.file_type, result.matched_label or 'no def', result.n_scalars, result.n_maps),
            "ok" if result.matched_label else "warn"
        )

    def _render_analyzer_summary(self, result):
        data = self._analyzer_loaded_data
        profile = ms42_ms43_image.image_profile(data)
        self._analyzer_labels["file_type"].setText(ui_language.operator_message(result.file_type))
        self._analyzer_labels["variant"].setText(
            result.variant or ui_language.tr("Unknown / Not MS41")
        )
        ui_language.bind(self._analyzer_field_names["ecu_id"], "text", "Hardware ID:" if profile else "ECU ID:")
        ui_language.bind(self._analyzer_field_names["cal_id"], "text", "Software ID:" if profile else "CAL ID:")
        self._analyzer_labels["ecu_id"].setText(result.ecu_id or ui_language.tr("Not found"))
        cal_display = (result.cal_id if profile else f"{result.cal_id[:2]}  ({result.cal_id})") if result.cal_id else ui_language.tr("Not found")
        self._analyzer_labels["cal_id"].setText(cal_display)
        if profile:
            file_identity = result.identity or {}
            if len(data) != ms42_ms43_image.FULL_SIZE:
                ui_language.bind(self._analyzer_labels["vin"], "text", "N/A (tune file)")
                isn_text = ui_language.tr("N/A (tune file)")
            else:
                self._analyzer_labels["vin"].setText(file_identity.get("vin") or ui_language.tr("Not programmed / not found"))
                isn_text = (file_identity.get("isn") or
                            ui_language.tr(file_identity.get("isn_status", "Unavailable").replace("_", " ").capitalize()))
        else:
            # MS41 per-unit identity uses its own full-ROM offsets.
            vin = MS41ECU.vin_from_image(data)
            self._analyzer_labels["vin"].setText(
                vin if vin else ui_language.tr("N/A (tune file)" if "24 KB" in result.file_type else "Not programmed / not found"))
            id_info = identity.decode_identity(bytes(data))
            if "24 KB" in result.file_type:
                isn_text = ui_language.tr("N/A (tune file)")
            elif id_info.serial:
                isn_text = ecu_info.format_full_isn_html(id_info.serial, id_info.isn4 or "")
            else:
                isn_text = ui_language.tr("Not programmed / not found")
        self._analyzer_labels["isn"].setText(isn_text)
        self._analyzer_labels["matched"].setText(result.matched_label or ui_language.tr("No match"))
        # Checksum verification state (enabled = stock, disabled = tune workaround)
        state_map = {
            "enabled":  ("ENABLED (stock)",  "#5f5"),
            "disabled": ("DISABLED",          "#e8c46a"),
            "unknown":  ("UNKNOWN",           "#f47171"),
            "n/a":      ("N/A (tune file)",   "#aaa"),
        }
        if profile:
            cs_text, cs_color = {
                "enabled": ("VALID", "#5f5"),
                "mismatch": ("MISMATCH", "#f47171"),
                "unknown": ("UNKNOWN", "#e8c46a"),
            }.get(result.checksum, ("UNKNOWN", "#e8c46a"))
        elif "24 KB" in result.file_type:
            # Partial: report the calibration checksum-table status (verified algorithm
            # for all variants incl. MS41.3 — confirmed against a corrected MS41.3 read).
            from checksum import verify_checksum as _vc
            cal_ok, _ = _vc(bytearray(data))
            cs_text  = "CAL OK" if cal_ok else "CAL MISMATCH — correct before write"
            cs_color = "#5f5" if cal_ok else "#f47171"
        elif result.variant == "MS41.3":
            # MS41.3 enforces boot and calibration checksums; its stock program
            # checksum gate is disabled.
            cs_text = ui_language.tr("boot/calibration checks enforced · program check {0}",
                                     ui_language.tr(result.checksum.upper()))
            if result.checksum == "disabled":
                cs_text += " " + ui_language.tr("(stock MS41.3 policy)")
                cs_color = "#e8c46a"
            else:
                cs_color = "#f47171"
        else:
            cs_text, cs_color = state_map.get(result.checksum, (result.checksum, "#aaa"))
        self._analyzer_labels["checksum"].setText(ui_language.tr(cs_text))
        self._analyzer_labels["checksum"].setStyleSheet(
            f"color:{cs_color}; font-weight:bold;"
        )
        self.analyzer_cs_detail.setPlainText("\n".join(_analyzer_checksum_detail(line) for line in result.cs_details))

        if result.warnings:
            self.analyzer_warns.setPlainText("\n".join(ui_language.operator_message(line) for line in result.warnings))
            self.analyzer_warns_group.setVisible(True)
        else:
            self.analyzer_warns_group.setVisible(False)

    def _apply_analyzer_filter(self):
        params = getattr(self, "_analyzer_params", [])
        rows = _filter_analyzer_params(
            params,
            self.analyzer_filter.text(),
            self.chk_scalars_only.isChecked(),
        )
        _populate_analyzer_table(self.scalar_table, rows)
        ns, nm = getattr(self, "_analyzer_counts", (0, 0))
        ui_language.bind(self.lbl_param_count, "text", 'showing {0} of {1}  ({2} scalars, {3} maps)', len(rows), len(params), ns, nm)

    # ── ECU Config tab ───────────────────────────────────────────────────

    def _build_config_tab(self):
        import ecu_config

        class FeatureGroup(QGroupBox):
            def __init__(group, title, description, paired):
                super().__init__(title)
                group.setStyleSheet(_SECTION_GB)
                group.grid = QGridLayout(group)
                group.grid.setContentsMargins(12, 14, 12, 12)
                group.grid.setHorizontalSpacing(12)
                group.grid.setVerticalSpacing(8)
                group.description = ui_language.caption(QLabel(description))
                group.description.setWordWrap(True)
                group.description.setStyleSheet("color:#aaa;")
                group.fields, group.paired = [], paired
                group._reflowing = False
                group._timer = QTimer(group)
                group._timer.setSingleShot(True)
                group._timer.timeout.connect(group.reflow)
                group.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

            def minimumSizeHint(group):
                return QSize(0, super().minimumSizeHint().height())

            def reflow(group):
                if group._reflowing or not group.fields:
                    return
                group._reflowing = True
                try:
                    margins = group.grid.contentsMargins()
                    width = max(1, group.contentsRect().width() - margins.left() - margins.right())
                    label_hint = max(label.fontMetrics().horizontalAdvance(label.text())
                                     for _, label, _ in group.fields)
                    label_width = min(220, label_hint)
                    choice_width = min(340, max(180, *(combo.fontMetrics().horizontalAdvance(combo.itemText(i)) + 40
                                                       for _, _, combo in group.fields for i in range(combo.count()))))
                    columns = 2 if group.paired and width >= 2 * (label_width + 8 + choice_width) + 12 else 1
                    row_width = (width - (columns - 1) * 12) // columns
                    label_width = min(label_hint, max(label_width, row_width - choice_width - 8))
                    stacked = row_width < label_width + 8 + 180
                    group.grid.removeWidget(group.description)
                    group.grid.addWidget(group.description, 0, 0, 1, columns)
                    group.description.setFixedWidth(width)
                    group.description.setFixedHeight(max(group.description.fontMetrics().height(),
                                                         group.description.heightForWidth(width)))
                    for index, (row, label, combo) in enumerate(group.fields):
                        group.grid.removeWidget(row)
                        layout = row.layout()
                        layout.removeWidget(label)
                        layout.removeWidget(combo)
                        label.setFixedWidth(row_width if stacked else label_width)
                        label.setFixedHeight(max(label.fontMetrics().height(), label.heightForWidth(label.width())))
                        combo.setFixedWidth(row_width if stacked else max(1, row_width - label_width - 8))
                        combo.setFixedHeight(max(28, combo.sizeHint().height()))
                        layout.addWidget(label, 0, 0, Qt.AlignTop)
                        layout.addWidget(combo, 1 if stacked else 0, 0 if stacked else 1, Qt.AlignTop)
                        row.setFixedHeight(label.height() + 4 + combo.height() if stacked else max(label.height(), combo.height()))
                        group.grid.addWidget(row, 1 + index // columns, index % columns)
                    group.grid.setColumnStretch(0, 1)
                    group.grid.setColumnStretch(1, int(columns == 2))
                    group.grid.invalidate()
                    group.updateGeometry()
                finally:
                    group._reflowing = False

            def resizeEvent(group, event):
                super().resizeEvent(event)
                group._timer.start(0)

            def changeEvent(group, event):
                super().changeEvent(event)
                if hasattr(group, "_timer"):
                    group._timer.start(0)

        self._ecu_config_mod = ecu_config
        tab = QWidget()
        tab_lay = QVBoxLayout(tab)
        tab_lay.setContentsMargins(0, 0, 0, 0)
        self._config_scroll = QScrollArea()
        self._config_scroll.setWidgetResizable(True)
        self._config_scroll.setFrameShape(QScrollArea.NoFrame)
        self._config_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        config_body = QWidget()
        lay = QVBoxLayout(config_body)
        lay.setContentsMargins(12, 12, 12, 12)
        lay.setSpacing(12)
        self._config_scroll.setWidget(config_body)
        tab_lay.addWidget(self._config_scroll)

        note = ui_language.caption(QLabel(
            "Load a full ROM or 24 KB partial to edit its feature flags, or read "
            "the settings from the connected ECU. "
            "Options follow the matching CAL-ID. Program-region switches require a full ROM."
        ))
        note.setWordWrap(True)
        note.setStyleSheet("color:#aaa; padding:2px;")
        lay.addWidget(note)

        # ── FILE operations row (active only when a file is loaded) ───────────
        file_row = ResponsiveRow()
        file_tag = ui_language.caption(QLabel("FILE"))
        file_tag.setStyleSheet("color:#7ec8e3; font-weight:bold; min-width:38px;")
        ui_language.bind(file_tag, "toolTip", "Edit a full ROM or partial image from disk.")
        self.btn_config_load = self._op_btn("Load ROM / Partial…", "#1e5080", self._on_config_load)
        self.btn_config_close = self._op_btn("Close File", "#3d3d3d", self._on_config_close)
        self.btn_config_close.setEnabled(False)
        ui_language.bind(self.btn_config_close, "toolTip", "Close the loaded file and switch back to ECU operations.")
        self.btn_config_copy_ecu = self._op_btn("Copy flags from ECU", "#3d3d3d", self._on_config_copy_from_ecu)
        self.btn_config_copy_ecu.setEnabled(False)
        ui_language.bind(self.btn_config_copy_ecu, "toolTip", "Read the connected ECU's current feature flags into the dropdowns,\n"
            "keeping the loaded file as the save target. Copies flags only — not maps.")
        file_row.addWidget(file_tag)
        file_row.addWidget(self.btn_config_load)
        file_row.addWidget(self.btn_config_close)
        file_row.addWidget(self.btn_config_copy_ecu)
        file_row.addStretch()
        file_section = QVBoxLayout()
        file_section.setSpacing(4)
        file_section.addLayout(file_row)
        self.lbl_config_file = ui_language.caption(_ElidedLabel("No file loaded"))
        self.lbl_config_file.setStyleSheet("color:#aaa; font-style:italic;")
        file_section.addWidget(self.lbl_config_file)
        lay.addLayout(file_section)

        self._config_file_actions = QWidget()
        output_row = ResponsiveRow(self._config_file_actions)
        output_row.setContentsMargins(0, 0, 0, 0)
        self.btn_config_save = self._op_btn("Apply && Save…", "#3d6b35", self._on_config_save)
        self.btn_config_flash = self._op_btn(
            "Flash without saving…", "#7a1f1f", self._on_config_flash)
        ui_language.bind(self.btn_config_flash, "toolTip", "Review or export the configured image before flashing.")
        output_row.addWidget(self.btn_config_save)
        output_row.addWidget(self.btn_config_flash)
        output_row.addStretch()
        lay.addWidget(self._config_file_actions)

        # ── ECU operations row (active only when NO file is loaded) ───────────
        self._config_live_actions = QWidget()
        live_layout = QVBoxLayout(self._config_live_actions)
        live_layout.setContentsMargins(0, 0, 0, 0)
        live_layout.setSpacing(8)
        ecu_row = ResponsiveRow()
        ecu_row.setAlignment(Qt.AlignLeft)
        live_layout.addLayout(ecu_row)
        ecu_tag = ui_language.caption(QLabel("ECU"))
        ecu_tag.setStyleSheet("color:#c8a85f; font-weight:bold; min-width:38px;")
        ui_language.bind(ecu_tag, "toolTip", "Read or write the connected ECU's feature flags directly.")
        self.btn_config_read_ecu = self._op_btn("Read from ECU", "#1e5080", self._on_config_read_ecu)
        self.btn_config_read_ecu.setEnabled(False)
        ui_language.bind(self.btn_config_read_ecu, "toolTip", "Read control bytes 4–8 and supported program switches directly from the ECU.\n"
            "A matching current-session full read remains a fallback if a small program-byte\n"
            "read fails; a full ROM read is otherwise deferred until a program change is written.")
        self.btn_config_get_file = self._op_btn("Get flags from file…", "#3d3d3d", self._on_config_get_from_file)
        self.btn_config_get_file.setEnabled(False)
        ui_language.bind(self.btn_config_get_file, "toolTip", "Load the feature flags from a ROM/partial file into the dropdowns,\n"
            "then Write to ECU. Copies flags only — not maps or the full tune.")
        self.btn_config_write_ecu = self._op_btn("Write to ECU", "#7a1f1f", self._on_config_write_ecu)
        self.btn_config_write_ecu.setEnabled(False)
        ui_language.bind(self.btn_config_write_ecu, "toolTip", "Apply the selected configuration to the connected ECU. Calibration-only\n"
            "changes use a 24 KB partial write. If a program-region setting changed,\n"
            "the app reuses a current-session full backup or reads and archives the\n"
            "full 256 KB ROM, patches it, then routes it through the guarded full writer.")
        ecu_row.addWidget(ecu_tag)
        ecu_row.addWidget(self.btn_config_read_ecu)
        ecu_row.addWidget(self.btn_config_get_file)
        ecu_row.addWidget(self.btn_config_write_ecu)
        copies = ResponsiveRow()
        live_layout.addLayout(copies)
        self.chk_config_backup = ui_language.caption(WrapCheckBox("Back up original ECU image"))
        ui_language.bind(self.chk_config_backup, "toolTip", "Save the full image from the ECU in Bins before writing. "
            "This is the Back up before write option on the Flash tab.")
        self.chk_config_backup.setChecked(self.chk_backup_before_write.isChecked())
        self.chk_config_backup.toggled.connect(self.chk_backup_before_write.setChecked)
        self.chk_backup_before_write.toggled.connect(self.chk_config_backup.setChecked)
        self.chk_config_backup.hide()
        copies.addWidget(self.chk_config_backup)
        self.chk_config_keep = ui_language.caption(WrapCheckBox("Save edited copy in Bins"))
        ui_language.bind(self.chk_config_keep, "toolTip", "Save the configured image in Bins / Configured before writing.")
        copies.addWidget(self.chk_config_keep)
        copies.addStretch()
        lay.addWidget(self._config_live_actions)

        self._config_saved_actions = SavedImageActions(self)
        lay.addWidget(self._config_saved_actions)

        self._config_combos = {}
        self._config_live_edits = set()
        self._config_section_groups = {}
        def _add_feature_group(title, description, features):
            group = ui_language.caption(FeatureGroup(title, description,
                                         not any(feat.is_program_feature for feat in features)), "title")
            for index, feat in enumerate(features):
                row = QWidget()
                row_layout = QGridLayout(row)
                row_layout.setContentsMargins(0, 0, 0, 0)
                row_layout.setHorizontalSpacing(8)
                row_layout.setVerticalSpacing(4)
                lk = ui_language.bind(QLabel(), "text", feat.name + ":")
                lk.setWordWrap(True)
                lk.setStyleSheet("font-weight:bold; color:#cfcfcf;")
                ui_language.bind(lk, "toolTip", feat.note)
                cb = ConfigValueCombo()
                options = feat.options_for(None, None)
                if options:
                    cb.addItems([label for label, _ in options])
                elif feat.is_profile_specific:
                    cb.addItem("(firmware profile required)")
                cb.setEnabled(False)
                cb.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
                cb.setMinimumContentsLength(1)
                cb.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
                ui_language.bind(cb, "toolTip", feat.note)
                lk.setBuddy(cb)
                cb.setAccessibleName(ui_language.tr(feat.name))
                row_layout.addWidget(lk, 0, 0)
                row_layout.addWidget(cb, 0, 1)
                group.fields.append((row, lk, cb))
                group.grid.addWidget(row, index + 1, 0)
                cb.currentIndexChanged.connect(lambda _index, owner=group: owner._timer.start(0))
                # Activation also covers deliberately choosing the displayed default.
                for signal in (cb.currentIndexChanged, cb.activated):
                    signal.connect(lambda _index, name=feat.name: self._config_live_edits.add(name))
                self._config_combos[feat.name] = cb
            self._config_section_groups[title] = group
            lay.addWidget(group)

        _add_feature_group(
            "Calibration settings",
            "Calibration Region — Partial & Full ROM / ECU Read & Write",
            [f for f in ecu_config.FEATURES if not f.is_program_feature],
        )
        _add_feature_group(
            "Program settings",
            "Program Region — Full ROM write only",
            [f for f in ecu_config.FEATURES if f.is_program_feature],
        )

        self.chk_config_fix = ui_language.caption(WrapCheckBox("Recompute image checksums (recommended)"))
        self.chk_config_fix.setChecked(True)
        self.chk_config_fix.setStyleSheet("color:#aaa; padding:4px;")
        lay.addWidget(self.chk_config_fix)

        tnote = ui_language.caption(QLabel(
            "Transmission changes preserve knock detection. For ID12/ID60 experimental "
            "O2 disable, select O2 Feedback Program Gate = Feedback Disabled, then "
            "Oxygen Sensors = Disabled (Experimental). Both settings are required."
        ))
        tnote.setWordWrap(True)
        tnote.setStyleSheet("color:#aaa; padding:2px;")
        lay.addWidget(tnote)
        self._ms42_ms43_build_config(lay, note, tnote)
        lay.addStretch()

        self._config_data = None
        self._config_path = None
        self._config_file_in_bins = False
        self._config_profile = None
        self._config_program_variant = None
        self._config_target_size = None
        self._config_o2_gate_present = False
        self._config_o2_pre_experimental_choice = None
        self._config_live_values_read = False
        self._config_live_baseline = {}
        self._config_live_program_placeholder = "(full ROM read on write)"
        gate = self._config_combos["O2 Feedback Program Gate (Experimental)"]
        gate.currentIndexChanged.connect(lambda _: self._on_config_o2_program_gate_changed(gate.currentData()))
        self._config_tab_index = ui_language.tab(self.tabs, tab, "  ECU Config  ")
        self._update_config_buttons()

    def _on_config_load(self):
        path, _ = QFileDialog.getOpenFileName(
            self, ui_language.tr("Load full ROM or partial"), "", ui_language.file_filters("Binary Files (*.bin);;All Files (*)")
        )
        if not path:
            return
        self._load_config_from_path(path)

    def _live_control_bit_profile(self):
        """Exact CAL-ID family for the connected ECU's control-bit definitions."""
        return self._ecu_config_mod.control_bit_profile_from_calid(
            getattr(self, "_ecu_cal_id", None))

    def _live_config_program_variant(self):
        """Best live program-family verdict available without reading the full ROM."""
        return (getattr(self, "_ecu_program_variant", None)
                or getattr(self, "_ecu_variant", None))

    def _current_full_read_for_connection(self):
        """Return the exact current-session full read owned by this connection."""
        cached = getattr(self, "_last_full_read", None)
        current_key = self._identity_connection_key()
        if (current_key is None
                or cached is None or len(cached) != MS41ECU.FULL_ROM_SIZE
                or getattr(self, "_last_full_read_key", None)
                != current_key):
            return None
        return bytes(cached)

    def _invalidate_current_full_read(self, reason=None):
        """Stop treating the archived full read as an exact image of the live ECU."""
        if getattr(self, "_last_full_read", None) is not None and reason:
            self._log(OperatorText('Current-session full-read cache invalidated: {0}', reason), "debug")
        self._last_full_read = None
        self._last_full_read_key = None
        if (self._expected_bottom_identity is not None or self._expected_top_identity is not None
                or (self._recovering_bottom and self._softbsl_xbank_base_origin == "top")):
            self._reset_crossbank_source()

    def _reset_live_config_state(self):
        """Forget live dropdown baselines that belong to a previous ECU/read."""
        self._config_live_edits.clear()
        self.chk_config_keep.setChecked(False)
        if self._config_data is None:
            if self._ds2 is not None:
                self._config_saved_actions.clear()
            self._ms42_ms43_config_key = None
            self._configure_config_combos(
                self._live_control_bit_profile(), target_size=None, preserve=False,
                program_variant=self._live_config_program_variant())
            ui_language.bind(self.lbl_config_file, "text", "No file loaded")
            self.lbl_config_file.setStyleSheet("color:#aaa; font-style:italic;")
        self._config_live_values_read = False
        self._config_live_baseline = {}

    def _config_program_baseline(self):
        """Snapshot only program-region selections used to choose the write route."""
        return {
            feat.name: self._config_combos[feat.name].currentData()
            for feat in self._ecu_config_mod.FEATURES
            if feat.is_program_feature and feat.name in self._config_combos
        }

    def _config_live_program_changes(self):
        """Return program controls whose selected value differs from the live baseline."""
        if not getattr(self, "_config_live_values_read", False):
            return {}
        baseline = getattr(self, "_config_live_baseline", {})
        placeholder = getattr(
            self, "_config_live_program_placeholder", "(full ROM read on write)")
        changed = {}
        for name, original in baseline.items():
            current = self._config_combos[name].currentData()
            if current != original and current != placeholder:
                changed[name] = (original, current)
        return changed

    def _set_config_program_placeholder(self, name):
        """Expose a writable program control whose current value needs a later full read."""
        cb = self._config_combos[name]
        if not cb.isEnabled():
            return False
        placeholder = self._config_live_program_placeholder
        cb.blockSignals(True)
        try:
            if cb.findData(placeholder) < 0:
                cb.insertItem(0, ui_language.tr(placeholder), placeholder)
            cb.select_source(placeholder)
            cb.setEnabled(True)
        finally:
            cb.blockSignals(False)
        return True

    def _configure_config_combos(self, profile, target_size=None, preserve=True,
                                 program_variant=None,
                                 program_gate_present=False):
        """Rebuild CAL-ID-specific choices for the current file/live target."""
        import ecu_config as _ec

        gate_feature = next(
            feat for feat in _ec.FEATURES
            if feat.name == "O2 Feedback Program Gate (Experimental)"
        )
        gate_supported = gate_feature.addr(
            0, target_size, profile, program_variant) is not None
        program_gate_present = bool(program_gate_present and gate_supported)

        for feat in _ec.FEATURES:
            cb = self._config_combos.get(feat.name)
            if cb is None:
                continue
            previous = cb.currentData() if preserve else ""
            cb.blockSignals(True)
            cb.clear()

            options = feat.options_for(
                profile, target_size, program_gate_present)
            full_file_required = (feat.full_file_only
                                  and target_size != MS41ECU.FULL_ROM_SIZE)
            not_in_partial = (feat.abs_addr is not None
                              and target_size == MS41ECU.TUNE_SIZE)
            program_mismatch = (
                feat.profile_abs_addrs is not None
                and target_size == MS41ECU.FULL_ROM_SIZE
                and bool(options)
                and feat.addr(0, target_size, profile, program_variant) is None
            )
            if full_file_required:
                cb.addItem("(full ROM file required)")
                cb.setEnabled(False)
            elif not_in_partial:
                cb.addItem("(not in partial)")
                cb.setEnabled(False)
            elif feat.is_profile_specific and not options:
                if profile is None:
                    cb.addItem("(CAL ID required)")
                else:
                    cb.addItem(f"(not available for {profile})")
                cb.setEnabled(False)
            elif program_mismatch:
                cb.addItem("(program/CAL mismatch)")
                cb.setEnabled(False)
            else:
                cb.addItems([label for label, _ in options])
                if previous and cb.findData(previous) >= 0:
                    cb.select_source(previous)
                cb.setEnabled(True)
            cb.blockSignals(False)

        self._config_profile = profile
        self._config_program_variant = program_variant
        self._config_target_size = target_size
        self._config_o2_gate_present = program_gate_present
        self._config_o2_pre_experimental_choice = (
            self._config_combos["Oxygen Sensors"].currentData()
            if program_gate_present else None
        )

    def _on_config_o2_program_gate_changed(self, text):
        """Expose the experimental CAL choice only while its program gate is selected."""
        import ecu_config as _ec

        profile = getattr(self, "_config_profile", None)
        target_size = getattr(self, "_config_target_size", None)
        program_variant = getattr(self, "_config_program_variant", None)
        gate_feature = next(
            feat for feat in _ec.FEATURES
            if feat.name == "O2 Feedback Program Gate (Experimental)"
        )
        gate_supported = gate_feature.addr(
            0, target_size, profile, program_variant) is not None
        present = bool(gate_supported and text == "Feedback Disabled")

        oxygen = self._config_combos.get("Oxygen Sensors")
        if oxygen is None:
            return
        experimental = "Disabled (Experimental)"
        custom_disabled = "Custom (0x04)"
        existing = oxygen.findData(experimental)
        was_present = getattr(self, "_config_o2_gate_present", False)

        oxygen.blockSignals(True)
        try:
            if present:
                if not was_present:
                    self._config_o2_pre_experimental_choice = oxygen.currentData()
                if existing < 0:
                    oxygen.addItem(experimental)
                if oxygen.currentData() == custom_disabled:
                    oxygen.select_source(experimental)
                    custom_index = oxygen.findData(custom_disabled)
                    if custom_index >= 0:
                        oxygen.removeItem(custom_index)
            elif existing >= 0:
                if oxygen.currentData() == experimental:
                    fallback = self._config_o2_pre_experimental_choice
                    if not fallback:
                        fallback = custom_disabled
                    if oxygen.findData(fallback) < 0:
                        oxygen.addItem(fallback)
                    oxygen.select_source(fallback)
                oxygen.removeItem(oxygen.findData(experimental))
        finally:
            oxygen.blockSignals(False)

        self._config_o2_gate_present = present

    @staticmethod
    def _config_transfer_details(skipped):
        if not skipped:
            return ""
        return "\n\nNot copied:\n" + "\n".join(f"  - {line}" for line in skipped)

    def _load_config_from_path(self, path, data=None):
        """Load a ROM/partial file into the editor and enter FILE mode.

        Shared by the Load button and the Backups tab's "Edit Config" button.
        """
        try:
            data = bytearray(Path(path).read_bytes() if data is None else data)
        except OSError as error:
            QMessageBox.warning(self, ui_language.tr("Configuration Unavailable"), ui_language.operator_message(error))
            return False
        if ms42_ms43_image.image_profile(data) is not None:
            try:
                return self._ms42_ms43_config_load(path, data)
            except ValueError as error:
                QMessageBox.warning(self, ui_language.tr("Configuration Unavailable"), ui_language.operator_message(error))
                return False
        profile = self._ecu_config_mod.detect_control_bit_profile(data)
        cfg = self._ecu_config_mod.read_config(data, profile=profile)
        if cfg is None:
            QMessageBox.critical(self, ui_language.tr("Unsupported File"),
                ui_language.tr("Control Bits are in the calibration region — load a 256 KB full ROM "
                "or a 24 KB partial."))
            return False
        if not self._confirm_discard_config():
            return False
        self._ms42_ms43_config_file_identity = None
        self._config_source_loaded(path)
        self._config_data = data
        self._config_path = path
        # FILE mode replaces the live editor state. Require another Read from ECU
        # after the file is closed before program-region live edits are offered.
        self._reset_live_config_state()
        program_variant = (MS41ECU.detect_program_variant(data)
                           if len(data) == MS41ECU.FULL_ROM_SIZE else None)
        program_gate_present = (
            self._ecu_config_mod.experimental_o2_program_gate_present(
                data, profile, program_variant)
        )
        self._configure_config_combos(
            profile, len(data), preserve=False,
            program_variant=program_variant,
            program_gate_present=program_gate_present)
        for name, cb in self._config_combos.items():
            if name not in cfg:
                # Not present in this image, or profile-specific and unsafe to decode.
                continue
            cur = cfg.get(name, "")
            idx = cb.findData(cur)
            if idx >= 0:
                cb.setCurrentIndex(idx)
            else:
                # current value isn't one of the known options — add it so nothing is lost
                cb.addItem(cur)
                cb.select_source(cur)
        if program_gate_present:
            oxygen_text = self._config_combos["Oxygen Sensors"].currentData()
            self._config_o2_pre_experimental_choice = (
                "Custom (0x04)"
                if oxygen_text == "Disabled (Experimental)" else oxygen_text
            )
        kind = OperatorText("Full ROM" if len(data) == MS41ECU.FULL_ROM_SIZE else "Partial")
        profile_label = profile or OperatorText("Unknown CAL-ID family")
        ui_language.bind(self.lbl_config_file, "text",
                         OperatorText("{0}  ({1}, {2})", os.path.basename(path), profile_label, kind))
        self.lbl_config_file.setStyleSheet("color:#7ec8e3; font-style:normal;")
        self._update_config_buttons()
        self._saved_config_selection = self._config_selection()
        self._log(
            OperatorText('Config loaded: {0} ({1}, {2})', os.path.basename(path), profile_label, kind), "ok")
        return True

    def _config_selection(self):
        combos = (self._ms42_ms43_config_combos if self._ms42_ms43_config_file_identity
                  else self._config_combos)
        return {name: box.currentData() for name, box in combos.items()}

    def _confirm_discard_config(self):
        if (self._config_data is None or self._config_selection() ==
                getattr(self, "_saved_config_selection", self._config_selection())):
            return True
        return QMessageBox.question(
            self, ui_language.tr("Discard configuration changes?"),
            ui_language.tr("Discard the unsaved settings for {0}?", os.path.basename(self._config_path or "")),
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No) == QMessageBox.Yes

    def _config_source_loaded(self, path):
        self._config_saved_actions.clear()
        library = Path(self._backup_mgr.folder_path(""))
        self._config_file_in_bins = Path(path).resolve().is_relative_to(library.resolve())
        ui_language.bind(self.btn_config_save, "text",
                         "Save to Bins…" if self._config_file_in_bins else "Apply && Save…")

    def _on_config_close(self):
        """Close the loaded file and return to ECU mode."""
        if self._config_data is None:
            return
        if not self._confirm_discard_config():
            return
        name = os.path.basename(self._config_path) if self._config_path else "file"
        self._config_saved_actions.clear()
        self._config_data = None
        self._config_path = None
        self._ms42_ms43_config_file_identity = None
        self._reset_live_config_state()
        self._update_config_buttons()
        self._log(OperatorText('Closed config file: {0} — ECU operations re-enabled.', name), "ok")

    def _update_config_buttons(self):
        file_loaded = self._config_data is not None
        self._config_file_actions.setVisible(file_loaded)
        self._config_live_actions.setVisible(not file_loaded)
        if self._ms42_ms43_update_config():
            return
        busy        = getattr(self, "_task_busy", False)
        connected   = (getattr(self, "_ds2", None) is not None
                       and not self._actuator_cleanup_pending and not self._is_ms42_ms43())
        ok = not busy
        if not file_loaded and hasattr(self, "_config_combos"):
            live_profile = self._live_control_bit_profile()
            live_program_variant = self._live_config_program_variant()
            live_target_size = (
                MS41ECU.FULL_ROM_SIZE
                if getattr(self, "_config_live_values_read", False) else None)
            if (live_profile != getattr(self, "_config_profile", None)
                    or live_program_variant != getattr(
                        self, "_config_program_variant", None)
                    or getattr(self, "_config_target_size", None) != live_target_size):
                self._configure_config_combos(
                    live_profile, target_size=live_target_size, preserve=True,
                    program_variant=live_program_variant)
        # Load is always available (when idle); it's the entry into FILE mode.
        self.btn_config_load.setEnabled(ok)
        # FILE operations — editing/saving a file works offline (no ECU needed).
        self.btn_config_close.setEnabled(ok and file_loaded)
        self.btn_config_save.setEnabled(ok and file_loaded)
        self.btn_config_flash.setEnabled(ok and file_loaded)
        self.btn_config_copy_ecu.setEnabled(ok and file_loaded and connected)
        # ECU operations — only when no file is loaded and we're connected.
        self.btn_config_read_ecu.setEnabled(ok and (not file_loaded) and connected)
        self.btn_config_get_file.setEnabled(ok and (not file_loaded) and connected)
        self.btn_config_write_ecu.setEnabled(ok and (not file_loaded) and connected)
        self.chk_config_keep.setEnabled(self.btn_config_write_ecu.isEnabled())
        self._apply_transmission_recovery_quarantine()

    def _set_config_combo(self, name, label, profile=None, allow_profile_custom=False):
        """Set one config dropdown to `label`, adding it if it's a custom value.
        Returns True if the combo exists."""
        import ecu_config as _ec

        cb = self._config_combos.get(name)
        if cb is None:
            return False
        feat = next((item for item in _ec.FEATURES if item.name == name), None)
        if feat is None:
            return False
        if profile is None:
            profile = getattr(self, "_config_profile", None)
        target_size = getattr(self, "_config_target_size", None)
        program_variant = getattr(self, "_config_program_variant", None)
        valid_labels = [item_label for item_label, _
                        in feat.options_for(
                            profile, target_size,
                            getattr(self, "_config_o2_gate_present", False))]
        if (feat.is_profile_specific and label not in valid_labels
                and not (allow_profile_custom and label.startswith("Custom (0x"))):
            return False
        if feat.full_file_only and target_size != MS41ECU.FULL_ROM_SIZE:
            return False
        if feat.abs_addr is not None and target_size == MS41ECU.TUNE_SIZE:
            return False
        if (feat.profile_abs_addrs is not None
                and feat.addr(0, target_size, profile, program_variant) is None):
            return False
        if cb.findData(label) < 0:
            cb.addItem(label)
        cb.select_source(label)
        cb.setEnabled(True)
        idx = cb.findData("(not in partial)")
        if idx >= 0:
            cb.removeItem(idx)
        idx = cb.findData("(firmware profile required)")
        if idx >= 0:
            cb.removeItem(idx)
        for placeholder in ("(CAL ID required)", "(full ROM file required)",
                            "(program/CAL mismatch)"):
            idx = cb.findData(placeholder)
            if idx >= 0:
                cb.removeItem(idx)
        return True

    def _ecu_read_config_task(self):
        """Return a task that reads calibration and supported program config bytes.

        Result is (raw_cal_bytes, prog_crc_byte_or_None, o2_gate_byte_or_None).
        Shared by Read from ECU and Copy flags from ECU.
        """
        CAL_DS2_BASE = 0x10000   # 24 KB calibration region start (= PARTIAL_DS2_ADDR)
        profile = self._live_control_bit_profile()
        program_variant = self._live_config_program_variant()
        gate_feature = next(
            feat for feat in self._ecu_config_mod.FEATURES
            if feat.name == "O2 Feedback Program Gate (Experimental)"
        )
        gate_file_addr = gate_feature.addr(
            0, MS41ECU.FULL_ROM_SIZE, profile, program_variant)

        def task(log_fn, progress_fn):
            log_fn("Reading ECU control bytes 4–8 (DS2 0x10004–0x10008)…")
            raw = self._ds2.read_mem(CAL_DS2_BASE + 4, 5)   # bytes 4,5,6,7,8
            log_fn(OperatorText('Control bytes: {0}', raw.hex(' ').upper()))
            # Program CRC switch: file 0x605C = DS2 0x205C (file block 1 → DS2 block 0)
            prog_crc_byte = None
            try:
                pb = self._ds2.read_mem(0x205C, 1)
                prog_crc_byte = pb[0]
                log_fn(OperatorText('Program CRC byte (DS2 0x205C): 0x{0}', f'{prog_crc_byte:02X}'))
            except Exception:
                pass
            o2_gate_byte = None
            if gate_file_addr is not None:
                gate_ds2_addr = gate_file_addr ^ 0x4000
                try:
                    pb = self._ds2.read_mem(gate_ds2_addr, 1)
                    o2_gate_byte = pb[0]
                    log_fn(
                        OperatorText('O2 feedback program gate (file 0x{0}, DS2 0x{1}): 0x{2}', f'{gate_file_addr:05X}', f'{gate_ds2_addr:05X}', f'{o2_gate_byte:02X}'))
                except Exception as error:
                    log_fn(
                        OperatorText('O2 feedback program gate could not be read directly: {0}', error),
                        "warn")
            return raw, prog_crc_byte, o2_gate_byte

        return task

    def _apply_ecu_config_result(self, result, source_profile=None, target_profile=None,
                                 source_target_size=None,
                                 source_program_gate_present=False):
        """Populate the dropdowns from an _ecu_read_config_task result.
        Returns (updated_lines, skipped_lines). Profile-specific values are copied
        by semantic label, never by raw control bits."""
        import ecu_config
        if source_profile is None:
            source_profile = self._live_control_bit_profile()
        if target_profile is None:
            target_profile = getattr(self, "_config_profile", None)
        raw = result[0]
        prog_crc_byte = result[1] if len(result) > 1 else None
        o2_gate_byte = result[2] if len(result) > 2 else None
        if o2_gate_byte is not None:
            source_target_size = MS41ECU.FULL_ROM_SIZE
            source_program_gate_present = o2_gate_byte == 0x11
        byte_vals = {4 + i: raw[i] for i in range(len(raw))}   # byte4..byte8
        updated = []
        skipped = []

        # Apply the live program gate before decoding Byte 6. Its value changes
        # whether ID12/ID60 0x04 is a true disabled state or merely an unknown mode.
        gate_feature = next(
            feat for feat in ecu_config.FEATURES
            if feat.name == "O2 Feedback Program Gate (Experimental)"
        )
        if o2_gate_byte is not None:
            gate_label = gate_feature.current(
                o2_gate_byte, source_profile, source_target_size,
                source_program_gate_present)
            if self._set_config_combo(
                    gate_feature.name,
                    gate_label,
                    target_profile,
                    allow_profile_custom=(source_profile == target_profile)):
                gate_addr = gate_feature.addr(
                    0, MS41ECU.FULL_ROM_SIZE, source_profile,
                    self._live_config_program_variant())
                where = (f"0x{gate_addr:05X}" if gate_addr is not None
                         else "program gate")
                updated.append(
                    f"  {gate_feature.name}: {gate_label}  "
                    f"({where} = 0x{o2_gate_byte:02X})")

        for feat in ecu_config.FEATURES:
            if feat.is_program_feature:
                if feat.name == gate_feature.name:
                    continue
                # Program CRC lives in the program region — read separately above.
                if feat.name == "Program CRC Check" and prog_crc_byte is not None:
                    label = feat.current(
                        prog_crc_byte, source_profile, source_target_size,
                        source_program_gate_present)
                    if self._set_config_combo(feat.name, label, target_profile):
                        updated.append(
                            f"  {feat.name}: {label}  (0x605C = 0x{prog_crc_byte:02X})")
                continue
            bval = byte_vals.get(feat.byte)
            if bval is None:
                continue
            if feat.is_profile_specific:
                source_options = feat.options_for(
                    source_profile, source_target_size,
                    source_program_gate_present)
                target_options = feat.options_for(
                    target_profile, getattr(self, "_config_target_size", None),
                    getattr(self, "_config_o2_gate_present", False))
                if not source_options:
                    skipped.append(
                        f"{feat.name}: source firmware profile is unknown")
                    continue
                label = feat.current(
                    bval, source_profile, source_target_size,
                    source_program_gate_present)
                if not target_options:
                    skipped.append(
                        f"{feat.name}: target firmware profile is unknown")
                    continue
                if (label not in [option_label for option_label, _ in target_options]
                        and not (source_profile == target_profile
                                 and label.startswith("Custom (0x"))):
                    skipped.append(
                        f"{feat.name}: {label} has no {target_profile} equivalent")
                    continue
            else:
                label = feat.current(
                    bval, source_profile, source_target_size,
                    source_program_gate_present)
            if self._set_config_combo(
                    feat.name,
                    label,
                    target_profile,
                    allow_profile_custom=(source_profile == target_profile)):
                updated.append(f"  {feat.name}: {label}  (Byte {feat.byte} = 0x{bval:02X})")
        return updated, skipped

    def _apply_live_config_read(self, result):
        """Enter live-edit mode after the small control-byte read completes."""
        profile = self._live_control_bit_profile()
        cached_full = self._current_full_read_for_connection()
        live_gate_byte = result[2] if len(result) > 2 else None
        source_gate_present = False

        if cached_full is not None:
            program_variant = (MS41ECU.detect_program_variant(cached_full)
                               or self._live_config_program_variant())
            source_gate_present = (
                self._ecu_config_mod.experimental_o2_program_gate_present(
                    cached_full, profile, program_variant))
            self._configure_config_combos(
                profile, target_size=MS41ECU.FULL_ROM_SIZE, preserve=False,
                program_variant=program_variant,
                program_gate_present=source_gate_present)
            cached_cfg = self._ecu_config_mod.read_config(
                cached_full, profile=profile) or {}
            for name, label in cached_cfg.items():
                self._set_config_combo(
                    name, label, profile,
                    allow_profile_custom=True)
            source_note = "matching current-session full read"
        else:
            program_variant = self._live_config_program_variant()
            if live_gate_byte is not None:
                source_gate_present = live_gate_byte == 0x11
            self._configure_config_combos(
                profile, target_size=MS41ECU.FULL_ROM_SIZE, preserve=False,
                program_variant=program_variant,
                program_gate_present=source_gate_present)
            source_note = "live control/program bytes; full ROM deferred until required"

        # The direct byte is newer evidence than a cached image if both exist.
        if live_gate_byte is not None:
            source_gate_present = live_gate_byte == 0x11

        updated, skipped = self._apply_ecu_config_result(
            result,
            source_profile=profile,
            target_profile=profile,
            source_target_size=MS41ECU.FULL_ROM_SIZE,
            source_program_gate_present=source_gate_present,
        )

        # Preserve the guarded full-read fallback if this optional small read is
        # unavailable and no current-connection full image can supply the value.
        if cached_full is None and live_gate_byte is None:
            self._set_config_program_placeholder(
                "O2 Feedback Program Gate (Experimental)")
        if cached_full is None:
            if result[1] is None:
                self._set_config_program_placeholder("Program CRC Check")

        self._config_live_values_read = True
        self._config_live_baseline = self._config_program_baseline()
        self._config_live_edits.clear()
        ui_language.bind(self.lbl_config_file, "text", 'Live ECU values ({0})', source_note)
        self.lbl_config_file.setStyleSheet("color:#c8a85f; font-style:normal;")
        self._log("Control bytes read from ECU:", "ok")
        for line in updated:
            self._log(line)
        for line in skipped:
            self._log(OperatorText('  Not decoded: {0}', line), "warn")
        if live_gate_byte is not None:
            self._log(
                "O2 feedback program gate populated from its live DS2 program byte.",
                "ok")
        elif cached_full is not None:
            self._log(
                "Program-region values populated from this connection's archived full read.",
                "ok")
        else:
            self._log(
                "Program-region editing is available. A changed program setting will "
                "trigger and archive a full ECU read before flashing.", "warn")

    def _on_config_read_ecu(self):
        """ECU mode: read the live control bytes into the dropdowns (ECU is the target)."""
        if not self._ds2:
            return
        if self._is_ms42_ms43():
            return self._ms42_ms43_config_read()
        self._run_task(
            self._ecu_read_config_task(), on_success=self._apply_live_config_read)

    def _on_config_copy_from_ecu(self):
        if self._ms42_ms43_config_context() is not None and self._is_ms42_ms43():
            return self._ms42_ms43_config_read(copy=True)
        if not self._ds2 or self._config_data is None:
            return

        def on_success(result):
            source_profile = self._live_control_bit_profile()
            target_profile = self._config_profile
            updated, skipped = self._apply_ecu_config_result(
                result,
                source_profile=source_profile,
                target_profile=target_profile,
            )
            self._log("Copied feature flags from ECU into the loaded file's editor:", "ok")
            for line in updated:
                self._log(line)
            for line in skipped:
                self._log(OperatorText('  Not copied: {0}', line), "warn")
            message = ui_language.tr(
                "Imported {0} feature flag(s) from the connected ECU.\n\n"
                "Only the dropdown selections have changed. Select {1} to save the edited file.",
                len(updated), self.btn_config_save.text().replace("&&", "&"))
            message += ui_language.operator_message(self._config_transfer_details(skipped))
            show = QMessageBox.warning if skipped else QMessageBox.information
            show(self, ui_language.tr("Flags Copied from ECU"), message)

        self._run_task(self._ecu_read_config_task(), on_success=on_success)

    def _on_config_get_from_file(self):
        if self._is_ms42_ms43():
            return self._ms42_ms43_config_get_file()
        path, _ = QFileDialog.getOpenFileName(
            self, ui_language.tr("Get feature flags from ROM / partial file"), "",
            ui_language.file_filters("Binary Files (*.bin);;All Files (*)"))
        if not path:
            return
        with open(path, "rb") as f:
            data = bytearray(f.read())
        source_profile = self._ecu_config_mod.detect_control_bit_profile(data)
        target_profile = self._live_control_bit_profile()
        cfg = self._ecu_config_mod.read_config(data, profile=source_profile)
        if cfg is None:
            QMessageBox.critical(self, ui_language.tr("Unsupported File"),
                ui_language.tr("Control Bits are in the calibration region — pick a 256 KB full ROM "
                "or a 24 KB partial."))
            return
        live_full_mode = getattr(self, "_config_live_values_read", False)
        target_size = MS41ECU.FULL_ROM_SIZE if live_full_mode else None
        imported_gate_disabled = (
            cfg.get("O2 Feedback Program Gate (Experimental)")
            == "Feedback Disabled")
        self._configure_config_combos(
            target_profile, target_size=target_size, preserve=True,
            program_variant=self._live_config_program_variant(),
            program_gate_present=(live_full_mode and imported_gate_disabled))
        import ecu_config as _ec
        updated = []
        skipped = []
        for feat in _ec.FEATURES:
            # Program flags become writable only after Read from ECU established
            # the live baseline and enabled the guarded full-ROM route.
            if feat.is_program_feature and not live_full_mode:
                continue
            label = cfg.get(feat.name)
            if label is None:
                if feat.is_profile_specific:
                    skipped.append(
                        f"{feat.name}: source firmware profile is unknown")
                continue
            if feat.is_profile_specific:
                target_labels = [item_label for item_label, _
                                 in feat.options_for(
                                     target_profile, target_size,
                                     imported_gate_disabled)]
                if not target_labels:
                    skipped.append(
                        f"{feat.name}: target firmware profile is unknown")
                    continue
                if label not in target_labels:
                    skipped.append(
                        f"{feat.name}: {label} has no {target_profile} equivalent")
                    continue
            if self._set_config_combo(feat.name, label, target_profile):
                self._config_live_edits.add(feat.name)
                updated.append(f"  {feat.name}: {label}")
        ui_language.bind(self.lbl_config_file, "text", 'Flags from {0}  →  Write to ECU', os.path.basename(path))
        self.lbl_config_file.setStyleSheet("color:#c8a85f; font-style:normal;")
        self._log(OperatorText('Imported feature flags from file: {0}', os.path.basename(path)), "ok")
        for line in updated:
            self._log(line)
        for line in skipped:
            self._log(OperatorText('  Not copied: {0}', line), "warn")
        message = (
            f"Imported {len(updated)} feature flag(s) from:\n{os.path.basename(path)}\n\n"
            "This copies the on/off flags ONLY — not maps or file contents. Use "
            "Write to ECU to apply them to the connected ECU. Program-region changes "
            "use the guarded full-ROM path after Read from ECU."
            + self._config_transfer_details(skipped))
        show = QMessageBox.warning if skipped else QMessageBox.information
        show(self, "Flags Loaded from File", message)

    def _on_config_save(self):
        self._config_file_output(save=True)

    def _on_config_flash(self):
        self._config_file_output(save=False)

    def _saved_boot_removals(self, path, original):
        if len(original) != MS41ECU.FULL_ROM_SIZE:
            return ""
        for entry in self._backup_mgr.entries:
            if (entry.boot_patch_removals and Path(entry.path) == Path(path)
                    and entry.sha256 == hashlib.sha256(original).hexdigest()):
                return entry.boot_patch_removals
        return ""

    def _config_file_output(self, *, save):
        if self._config_data is None:
            return
        identity = self._ms42_ms43_config_file_identity
        family = identity["family"] if identity else "MS41"
        original = bytes(self._config_data)
        base = Path(self._config_path)
        name = f"{base.stem}_config.bin"
        try:
            image, context = (self._ms42_ms43_config_file_image() if identity
                              else (self._ms41_config_file_image(), None))
            if image is None:  # Matching checksum reference chooser was cancelled.
                return
            removals = self._saved_boot_removals(base, original) if self._config_file_in_bins else ""
            if not save:
                self._review_config_image(image, name, family, original, temporary=True, boot_patch_removals=removals)
                return
            if self._config_file_in_bins:
                self._save_config_to_bins(image, family, original, checksum_context=context, boot_patch_removals=removals)
                return
            path, _ = QFileDialog.getSaveFileName(
                self, ui_language.tr("Save configured image"), str(base.with_name(timestamped_bin_name(Path(name).stem))),
                ui_language.file_filters("Binary Files (*.bin);;All Files (*)"))
            if not path:
                return
            library = Path(self._backup_mgr.folder_path("")).resolve()
            destination = Path(path).resolve()
            if destination.is_relative_to(library):
                self._save_config_to_bins(image, family, original, checksum_context=context,
                                          destination=destination.relative_to(library))
                return
            write_bin(path, image)
            self._saved_config_selection = self._config_selection()
            self._config_saved_actions.show_file(
                path, image, lambda data, filename: self._review_config_image(
                    data, filename, family, original, temporary=False))
            self._log(OperatorText('Configured image saved: {0}', path), "ok")
        except (OSError, ValueError, BackupIndexError) as error:
            QMessageBox.warning(self, ui_language.tr("Configured Image Unavailable"), ui_language.operator_message(error))

    def _ms41_config_file_image(self):
        changes = {name: cb.currentData() for name, cb in self._config_combos.items()}
        patched, log = self._ecu_config_mod.apply_config(
            self._config_data, changes, profile=self._config_profile)
        for message in log:
            self._log(message)
        if self.chk_config_fix.isChecked():
            patched, cdet = correct_checksums(patched)
            for d in cdet:
                self._log(d)
        return bytes(patched)

    def _review_config_image(self, data, filename, family, original, *, temporary, boot_patch_removals=""):
        self._review_edited_bin(
            data, filename,
            lambda image, name: self._write_edited_image(image, name, family, original=original,
                                                        boot_patch_removals=boot_patch_removals),
            temporary=temporary,
            flash_reason=lambda: self._edited_image_flash_reason(data, family, original=original))

    def _save_config_to_bins(self, data, family, original, *, destination=None, diagnostic=False, **metadata):
        source = self._edited_image_source("ECU Config", original, diagnostic=diagnostic)
        if destination is None:
            mode = "full" if len(data) in (MS41ECU.FULL_ROM_SIZE, ms42_ms43_image.FULL_SIZE) else "tune"
            entry = self._save_edited_bin(
                data, f"{family}_config_{mode}.bin", "Configured", source=source, **metadata)
            if entry is None:
                return False
        else:
            name = destination.name
            if not name.lower().endswith(".bin"):
                name += ".bin"
            folder = "/".join(destination.parts[:-1])
            entry = self._backup_mgr.add_data(data, name, folder=folder, source=source, **metadata)
            self._on_backup_refresh()
        if self._config_data is not None:
            self._saved_config_selection = self._config_selection()
        self._config_saved_actions.show_saved(
            entry, data, lambda image, filename: self._review_config_image(
                image, filename, family, original, temporary=False, boot_patch_removals=entry.boot_patch_removals))
        return True

    def _keep_config_image(self, data, family, original, *, checksum_context=None, diagnostic=False):
        """Keep the requested edited copy independently of a pre-write ECU backup."""
        ecu = self._ds2
        connection_key = self._identity_connection_key()
        if not self._save_config_to_bins(
                data, family, original, checksum_context=checksum_context, diagnostic=diagnostic,
                ecu_id=self._ecu_id or "", vin=self._ecu_vin or ""):
            return False
        if self._ds2 is not ecu or self._identity_connection_key() != connection_key:
            self._log("Configuration saved. The ECU connection changed before writing.", "warn")
            return False
        return True

    def _on_config_write_ecu(self):
        """Apply live config by partial write, or by full read/patch/write if needed."""
        if self._is_ms42_ms43():
            return self._ms42_ms43_config_write()
        if self._ds2 is None:
            QMessageBox.information(self, ui_language.tr("Not Connected"),
                ui_language.tr("Connect to the ECU over DS2 first."))
            return

        requested_changes = {name: cb.currentData() for name, cb in self._config_combos.items()
                             if name in self._config_live_edits and cb.isEnabled()}
        if not requested_changes:
            QMessageBox.information(self, ui_language.tr("No Changes"), ui_language.tr("No changes."))
            return
        route = self._auto_transfer_route()
        entry_mode = self._softbsl_entry_mode()
        program_changes = self._config_live_program_changes()
        needs_full = bool(program_changes)
        if requested_changes.get("Oxygen Sensors") == "Disabled (Experimental)":
            # This calibration choice is only valid together with a full-ROM
            # program gate, even when that gate was already disabled at read time.
            needs_full = True

        if needs_full:
            if not self._check_full_write_transport(b"", route):
                return
            cached_full = self._current_full_read_for_connection()

            def archive_source(data):
                try:
                    entry = self._verified_ms41_read_backup(data) if cached_full is not None else None
                    if entry is None:
                        entry = self._record_full_ecu_read(
                            data, source="ECU read (pre-config-full-write)")
                except Exception as error:
                    self._log(OperatorText('Could not archive the original ECU image: {0}', error), "error")
                    QMessageBox.critical(
                        self, ui_language.tr("Full ROM Archive Failed"),
                        ui_language.tr('The original full ECU image could not be saved in Bins.\n\n{0}', error))
                    return False
                self._log(OperatorText('Full ECU image available in Bins: {0}', entry.filename), "ok")
                return True

            if cached_full is not None:
                if not archive_source(cached_full):
                    return
                self._config_write_apply_full(
                    bytearray(cached_full),
                    requested_changes=requested_changes)
                return

            change_names = list(program_changes)
            if not change_names:
                change_names = ["Oxygen Sensors = Disabled (Experimental)"]
            details = "\n".join(f"  • {name}" for name in change_names)
            if route == "softbsl" and entry_mode != "retained":
                details += "\n\n" + ui_language.tr(
                    "Keep ignition ON and the engine STOPPED. This read temporarily suspends normal ECU operation and restarts the ECU when the read finishes.")
            if QMessageBox.warning(
                    self, ui_language.tr("Full ROM Read Required"),
                    ui_language.tr("This configuration changes the program region and cannot be written as a 24 KB calibration-only update.\n\nFull-write trigger:\n{0}\n\nBimmerStein ECU Tool will:\n  1. Read the ECU's current full 256 KB ROM.\n  2. Archive that unmodified image in Bins.\n  3. Patch only the selected configuration fields.\n  4. Pass the result to the normal guarded full-ROM writer.\n\nContinue with the full read?", details),
                    QMessageBox.Yes | QMessageBox.No,
                    QMessageBox.No) != QMessageBox.Yes:
                self._log("Config full-ROM read cancelled.", "warn")
                return

            if route == "softbsl" and not self._confirm_ms41_restart(entry_mode):
                return

            def full_read_task(log_fn, progress_fn):
                log_fn("Reading current full 256 KB ROM for program config edit…")
                return bytes(self._read_image_auto("full", log_fn, progress_fn,
                                                   route=route, entry_mode=entry_mode))

            def full_read_success(data):
                if not archive_source(data):
                    return
                # Let the read worker restore the GUI's idle state before the full
                # writer starts its own guarded worker/port handoff.
                source_image = bytes(data)
                QTimer.singleShot(
                    0, lambda: self._config_write_apply_full(
                        bytearray(source_image),
                        requested_changes=requested_changes))

            self._run_task(full_read_task, on_success=full_read_success)
            return

        if not self._confirm_ms41_read_route(route):
            return

        def task(log_fn, progress_fn):
            log_fn("Reading current 24 KB tune from ECU (for config edit)…")
            return self._read_image_auto("tune", log_fn, progress_fn, route=route, entry_mode=entry_mode)

        self._run_task(task, on_success=lambda d: self._config_write_apply(bytearray(d), requested_changes))

    def _config_write_apply_full(self, full_rom, requested_changes=None):
        """Patch an archived live full read and hand it to the guarded full writer."""
        import ecu_config

        if len(full_rom) != MS41ECU.FULL_ROM_SIZE:
            QMessageBox.critical(
                self, ui_language.tr("ECU Config Read Failed"),
                ui_language.tr('Expected a 256 KB full ROM, got {0} bytes.', f'{len(full_rom):,}'))
            return

        profile = self._live_control_bit_profile()
        source_profile = ecu_config.detect_control_bit_profile(full_rom)
        program_variant = MS41ECU.detect_program_variant(full_rom)
        live_program_variant = self._live_config_program_variant()
        mismatches = []
        if profile and source_profile and profile != source_profile:
            mismatches.append(
                f"CAL-ID control profile: ECU {profile}, full read {source_profile}")
        if (live_program_variant and program_variant
                and live_program_variant != program_variant):
            mismatches.append(
                f"program variant: ECU {live_program_variant}, full read {program_variant}")
        if mismatches:
            detail = "\n".join(f"  • {line}" for line in mismatches)
            QMessageBox.critical(
                self, ui_language.tr("Live Full ROM Mismatch — Write Blocked"),
                ui_language.tr('The full image selected as the live configuration base does not match the connected ECU:\n\n{0}\n\nNothing was written.', detail))
            self._log(
                "Config full write blocked — the full-read identity does not match the "
                "connected ECU.", "error")
            return

        changes = (dict(requested_changes) if requested_changes is not None else {
            name: cb.currentData() for name, cb in self._config_combos.items()
        })
        patched, change_log = ecu_config.apply_config(
            full_rom, changes, profile=profile)
        if patched == full_rom:
            QMessageBox.information(
                self, ui_language.tr("No Changes"),
                ui_language.tr("The selected configuration already matches the full ECU image — "
                "nothing to write."))
            return

        actual_changes = [line for line in change_log if line != "No changes."]
        preview = "\n".join(f"  • {line}" for line in actual_changes)
        top_full = getattr(self, "_ecu_softbsl_marker", None) == "T"
        if not top_full and QMessageBox.warning(
                self, ui_language.tr("Confirm Full-ROM Config Patch"),
                ui_language.tr("These configuration changes will be applied to the ECU's archived full read:\n\n{0}\n\nThis requires a full ROM flash. The normal checksum, flash-family, boot-region, backup, transport, and verification safeguards will run next. Continue?", preview),
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No) != QMessageBox.Yes:
            self._log("Config full write cancelled after preview.", "warn")
            return

        if self.chk_config_fix.isChecked():
            patched, checksum_log = correct_checksums(patched)
            for line in checksum_log:
                self._log(line)

        archived_source = bytes(full_rom)
        if self.chk_config_keep.isChecked() and not self._keep_config_image(patched, "MS41", archived_source):
            return

        def update_program_baseline():
            self._config_live_values_read = True
            self._config_live_baseline.update({
                feat.name: changes[feat.name]
                for feat in self._ecu_config_mod.FEATURES
                if feat.is_program_feature and feat.name in changes
            })
            self._log(
                "Live program-configuration baseline updated after successful full write.",
                "ok")

        self._ds2_write_full(
            bytearray(patched), "live_ECU_config_full.bin",
            archived_prewrite_image=archived_source,
            on_write_success=update_program_baseline,
            live_config=True,
            **({"write_notes": f"Configuration changes:\n{preview}"} if top_full else {}))

    def _config_write_apply(self, partial, changes):
        """Build the patched tune, preview the diff, then partial-write it back."""
        import ecu_config
        if len(partial) != MS41ECU.TUNE_SIZE:
            QMessageBox.critical(self, ui_language.tr("ECU Config Read Failed"),
                ui_language.tr('Expected a 24 KB tune from the ECU, got {0} bytes.', f'{len(partial):,}'))
            return

        profile = self._live_control_bit_profile()
        patched, _log = ecu_config.apply_config(partial, changes, profile=profile)
        diff = self._config_diff(partial, patched, profile=profile)
        if not diff:
            QMessageBox.information(self, ui_language.tr("No Changes"),
                ui_language.tr("The selected control bits already match the ECU — nothing to write."))
            return

        # Config bytes are covered by the calibration checksum — recompute it.
        patched, cdet = correct_checksums(patched, correct_program=False)
        for d in cdet:
            self._log(d)

        ans = QMessageBox.question(self, ui_language.tr("Back Up First?"),
            ui_language.tr("Save the ECU's full 256 KiB image in Bins before writing this change?"),
            QMessageBox.Yes | QMessageBox.No | QMessageBox.Cancel, QMessageBox.Yes)
        if ans == QMessageBox.Cancel:
            self._log("Config write cancelled.", "warn")
            return
        backup_before_write = ans == QMessageBox.Yes

        lines = "".join(
            f"  • {f}: {ol} → {nl}   (Byte {byte}: 0x{old:02X} → 0x{new:02X})\n"
            for (f, byte, old, new, ol, nl) in diff)
        battery_notice = self._prewrite_battery_notice()
        image = bytes(patched)
        if self._confirm_edited_write("Confirm Config Write",
            "These control-bit changes will be flashed to the ECU:\n\n" + lines +
            "\nThis ERASES and rewrites the 24 KB tune sector.\n"
            "Ignition ON, engine OFF. Do not cut power during the write.\n\n" +
            battery_notice + "\n\nProceed?",
            image, "live_ECU_config_tune.bin", warning=True) != QMessageBox.Yes:
            self._log("Config write cancelled.", "warn")
            return

        route = self._auto_transfer_route()
        entry_mode = self._softbsl_entry_mode()
        if not self._confirm_ms41_restart(entry_mode if route == "softbsl" else "stock"):
            return
        if self.chk_config_keep.isChecked() and not self._keep_config_image(image, "MS41", bytes(partial)):
            return

        # The archived full image remains a restore point, but this calibration
        # write means it is no longer an exact source for a later full-ROM edit.
        self._invalidate_current_full_read("calibration configuration write started")

        verify_write = self.chk_verify.isChecked()
        backup_entry = None

        def task(log_fn, progress_fn):
            nonlocal backup_entry
            if backup_before_write:
                backup_entry = self._backup_ms41_before_write(
                    log_fn, progress_fn, source="ECU read (pre-config-write)",
                    route=route, entry_mode=entry_mode)
            log_fn("Writing config-modified tune to ECU…")
            self._write_tune_auto(
                image,
                log_fn,
                progress_fn,
                verify_write=verify_write,
                route=route, entry_mode=entry_mode,
            )
            return "Config written to ECU — cycle ignition to apply."

        def on_success(msg):
            if backup_entry is not None:
                self._session_backup_read = True
                self._refresh_backup_table()
            for name, value in changes.items():
                if self._config_combos[name].currentData() == value:
                    self._config_live_edits.discard(name)
            self._finish_flash_success("Config Written", msg)

        def on_failure(err):
            if backup_entry is not None:
                self._session_backup_read = True
                self._refresh_backup_table()
            if isinstance(err, MS41WriteNotStarted) or backup_before_write and backup_entry is None:
                self._log(OperatorText('Config write not started: {0}', err), "warn")
                QMessageBox.warning(self, ui_language.tr("ECU Config Write Not Started"), ui_language.tr(str(err)))
                return
            self._log(OperatorText('Config write FAILED: {0}', err), "error")
            if self._show_unconfirmed_finalization(err):
                return
            if self._offer_active_flash_recovery(
                    f"The config/tune write failed after erase began:\n{err}"):
                return
            QMessageBox.critical(self, ui_language.tr("ECU Config Write Failed"),
                ui_language.tr('Config write failed:\n{0}\n\nIf interrupted mid-write, re-flash the tune before cycling ignition.', err))

        self._run_state_changing_task(
            task, on_success=on_success, on_failure=on_failure)

    def _config_diff(self, orig, patched, profile=None):
        """(feature, byte, old, new, old_label, new_label) for each changed control bit.

        24 KB partial → cal base is 0, so the control byte index == feature.byte.
        """
        import ecu_config
        out = []
        for feat in ecu_config.FEATURES:
            if feat.is_program_feature:
                continue
            a = feat.byte
            if a >= len(orig) or a >= len(patched):
                continue
            old, new = orig[a], patched[a]
            ol = feat.current(old, profile, len(orig))
            nl = feat.current(new, profile, len(patched))
            if ol != nl:
                out.append((feat.name, feat.byte, old, new, ol, nl))
        return out

    # ── EEPROM tab ───────────────────────────────────────────────────────

    def _build_eeprom_tab(self):
        tab = QWidget()
        outer = QVBoxLayout(tab)
        outer.setContentsMargins(0, 0, 0, 0)
        self._ms41_eeprom_body = QWidget()
        lay = QVBoxLayout(self._ms41_eeprom_body)
        lay.setContentsMargins(12, 12, 12, 12)
        lay.setSpacing(12)
        outer.addWidget(self._ms41_eeprom_body)
        self._ms42_ms43_build_data(outer, _PanelSplitter("ecu_data", Qt.Vertical, [360, 160]))

        note = ui_language.caption(QLabel(
            "Load one exact <b>512-byte physical 24C04</b> image, inspect or edit "
            "it, then write that loaded image through the ECU Agent or CH341A. "
            "Every write saves an immutable before-image and verifies the complete "
            "physical readback."
        ))
        note.setWordWrap(True)
        note.setStyleSheet("color:#aaa;")
        lay.addWidget(note)

        image_group = ui_language.caption(QGroupBox("Loaded EEPROM Image"), "title")
        image_lay = QVBoxLayout(image_group)
        image_lay.setContentsMargins(12, 8, 12, 8)
        image_lay.setSpacing(8)
        self.lbl_eeprom_image_status = ui_language.caption(QLabel("No EEPROM image loaded."))
        self.lbl_eeprom_image_status.setWordWrap(True)
        image_lay.addWidget(self.lbl_eeprom_image_status)
        image_row = ResponsiveRow()
        self.cb_eeprom_layout = ConfigComboBox()
        self.cb_eeprom_layout.addItem("Select layout…", None)
        for variant in _SOFTBSL_PATCH_VERSIONS:
            self.cb_eeprom_layout.addItem(variant, variant)
        self.cb_eeprom_layout.currentIndexChanged.connect(
            self._on_eeprom_layout_changed)
        self.chk_eeprom_layout_override = ui_language.caption(QCheckBox("Manual override"))
        self.chk_eeprom_layout_override.toggled.connect(
            self._on_eeprom_layout_override_changed)
        self.btn_eeprom_open = self._op_btn(
            "Open EEPROM File…", "#1e5080", self._on_eeprom_load)
        self.btn_eeprom_manager = self._op_btn(
            "View / Edit…", "#3d6b35", self._open_eeprom_manager)
        self.btn_eeprom_save = self._op_btn(
            "Save Copy…", "#3d3d3d", self._on_eeprom_save)
        for button in (
            self.btn_eeprom_open,
            self.btn_eeprom_manager,
            self.btn_eeprom_save,
        ):
            image_row.addWidget(button)
        image_row.addStretch()
        layout_row = ResponsiveRow()
        layout_row.addWidget(self.chk_eeprom_layout_override)
        layout_row.addWidget(ui_language.caption(QLabel("MS41 layout:")))
        layout_row.addWidget(self.cb_eeprom_layout)
        layout_row.addStretch()
        image_controls = ResponsiveRow()
        image_controls.addLayout(image_row)
        image_controls.addStretch()
        image_controls.addLayout(layout_row)
        image_lay.addLayout(image_controls)
        lay.addWidget(image_group)

        agent_group = ui_language.caption(QGroupBox("ECU Agent"), "title")
        agent_lay = QVBoxLayout(agent_group)
        agent_lay.setContentsMargins(12, 8, 12, 8)
        agent_lay.setSpacing(8)
        self.lbl_eeprom_ram_status = QLabel()
        self.lbl_eeprom_ram_status.setWordWrap(True)
        agent_lay.addWidget(self.lbl_eeprom_ram_status)
        agent_row = ResponsiveRow()
        self.btn_eeprom_read = self._op_btn(
            "Read EEPROM…", "#1e5080", self._on_eeprom_read)
        self.btn_eeprom_write = self._op_btn(
            "Write Loaded Image…", "#4a3a00", self._on_eeprom_write)
        self.btn_eeprom_resolve = self._op_btn(
            "Resolve Pending Write…", "#7a2f2f", self._on_eeprom_resolve)
        self.btn_eeprom_resolve.setVisible(False)
        for button in (
            self.btn_eeprom_read,
            self.btn_eeprom_write,
            self.btn_eeprom_resolve,
        ):
            agent_row.addWidget(button)
        agent_row.addStretch()
        agent_actions_help = QVBoxLayout()
        agent_actions_help.setSpacing(4)
        agent_actions_help.addLayout(agent_row)
        agent_note = ui_language.caption(QLabel(
            "The installed Soft-BSL entry uploads the normal speed-loader stage, "
            "then the EEPROM agent. It tries the selected fast D2XX path first and "
            "falls back to a complete 9600-baud entry before any EEPROM byte write."
        ))
        agent_note.setWordWrap(True)
        agent_note.setStyleSheet("color:#aaa;")
        agent_actions_help.addWidget(agent_note)
        agent_lay.addLayout(agent_actions_help)
        lay.addWidget(agent_group)

        ch341a_group = ui_language.caption(QGroupBox("CH341A Programmer"), "title")
        ch341a_lay = QVBoxLayout(ch341a_group)
        ch341a_lay.setContentsMargins(12, 8, 12, 8)
        ch341a_lay.setSpacing(8)
        self.lbl_ch341a_status = ui_language.caption(QLabel(
            "Not checked. Detect enumerates USB devices without reading the EEPROM."))
        self.lbl_ch341a_status.setWordWrap(True)
        self.lbl_ch341a_status.setStyleSheet("color:#e8c46a;")
        ch341a_lay.addWidget(self.lbl_ch341a_status)
        ch341a_row = ResponsiveRow()
        self.btn_ch341a_refresh = self._op_btn(
            "Detect CH341A", "#1e5080", self._on_ch341a_refresh)
        self.btn_ch341a_read = self._op_btn(
            "Read EEPROM…", "#1e5080", self._on_ch341a_read)
        self.btn_ch341a_write = self._op_btn(
            "Write Loaded Image…", "#4a3a00", self._on_ch341a_write)
        self.btn_eeprom_seed = self._op_btn(
            "Seed ECU Recovery…", "#4a3a00", self._on_ch341a_seed)
        self.btn_ch341a_restore = self._op_btn(
            "Restore Pre-Seed State…", "#4a3a00", self._on_ch341a_restore)
        for button in (
            self.btn_ch341a_refresh,
            self.btn_ch341a_read,
            self.btn_ch341a_write,
            self.btn_eeprom_seed,
            self.btn_ch341a_restore,
        ):
            ch341a_row.addWidget(button)
        ch341a_row.addStretch()
        ch341a_actions_help = QVBoxLayout()
        ch341a_actions_help.setSpacing(4)
        ch341a_actions_help.addLayout(ch341a_row)
        ch341a_note = ui_language.caption(QLabel(
            "Keep the ECU unpowered and isolated. Every write requires a saved "
            "before-image and an exact full-device readback. Restore Pre-Seed State "
            "uses the captured original bytes; it never guesses between 00 01 02 "
            "and 03 04 05."
        ))
        ch341a_note.setWordWrap(True)
        ch341a_note.setStyleSheet("color:#aaa;")
        ch341a_actions_help.addWidget(ch341a_note)
        ch341a_lay.addLayout(ch341a_actions_help)
        lay.addWidget(ch341a_group)
        lay.addStretch()

        self._eeprom_write_confirm = _GuiConfirm(
            self, "Write EEPROM Image?", "WRITE EEPROM")
        self._eeprom_repair_confirm = _GuiConfirm(
            self, "Resume EEPROM Image Write?", "RESUME EEPROM")
        self._ch341a_write_confirm = _GuiConfirm(
            self, "Write EEPROM Image with CH341A?", "WRITE EEPROM")
        self._ch341a_seed_confirm = _GuiConfirm(
            self, "Seed EEPROM for Stock DS2 Recovery?", "SEED ECU")
        self._ch341a_restore_confirm = _GuiConfirm(
            self, "Restore Pre-Seed EEPROM State?", "RESTORE PRE-SEED")
        self._eeprom_tab_index = self.tabs.count()
        ui_language.tab(self.tabs, tab, "  EEPROM  ")
        self._update_eeprom_buttons()

    def _choose_eeprom_path(self, title, prefix):
        os.makedirs(EEPROM_BACKUP_DIR, exist_ok=True)
        stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        path, _ = QFileDialog.getSaveFileName(
            self,
            title,
            os.path.join(EEPROM_BACKUP_DIR, f"{prefix}_{stamp}.bin"),
            ui_language.file_filters("EEPROM Images (*.bin);;All Files (*)"),
        )
        if not path:
            return None
        if not path.lower().endswith(".bin"):
            path += ".bin"
        if os.path.exists(path):
            QMessageBox.warning(
                self,
                ui_language.tr("File Already Exists"),
                ui_language.tr("EEPROM captures are never overwritten. Choose a new filename."),
            )
            return None
        return path

    @staticmethod
    def _automatic_eeprom_path(prefix):
        """Return a private collision-resistant path; writers still create it exclusively."""
        os.makedirs(EEPROM_BACKUP_DIR, exist_ok=True)
        stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        return os.path.join(
            EEPROM_BACKUP_DIR, f"{prefix}_{stamp}_{uuid.uuid4().hex}.bin")

    def _on_eeprom_layout_changed(self, _index=None):
        if not self.chk_eeprom_layout_override.isChecked():
            return
        self._eeprom_variant = self.cb_eeprom_layout.currentData()
        self._update_eeprom_buttons()

    def _on_eeprom_layout_override_changed(self, enabled):
        if enabled:
            self._eeprom_variant = self.cb_eeprom_layout.currentData()
        else:
            self._eeprom_variant = self._eeprom_auto_variant
            index = self.cb_eeprom_layout.findData(self._eeprom_variant)
            self.cb_eeprom_layout.blockSignals(True)
            try:
                self.cb_eeprom_layout.setCurrentIndex(max(index, 0))
            finally:
                self.cb_eeprom_layout.blockSignals(False)
        self._update_eeprom_buttons()

    def _show_eeprom_image(
        self, image, source, capture=None, variant=None, *, modified=False
    ):
        image = eeprom_ram.validate_image(image)
        preserve_layout = bool(
            modified
            and self._eeprom_image is not None
            and variant == self._eeprom_variant
        )
        if variant is None and capture is not None:
            variant = (
                getattr(getattr(capture, "preflight", None), "program_variant", None)
                or getattr(capture, "variant", None)
            )
        if variant not in _SOFTBSL_PATCH_VERSIONS:
            variant = None
        if not preserve_layout:
            self._eeprom_layout_from_source = variant is not None
            candidates = (
                (variant,) if variant is not None
                else eeprom_ram.detect_layouts(image)
            )
            program_variant = (
                getattr(self, "_ecu_program_variant", None)
                or getattr(self, "_ecu_variant", None)
            )
            auto_variant = (
                candidates[0] if len(candidates) == 1
                else program_variant if program_variant in candidates
                else None
            )
            self._eeprom_layout_candidates = candidates
            self._eeprom_auto_variant = auto_variant
            self._eeprom_variant = auto_variant
            self.chk_eeprom_layout_override.blockSignals(True)
            try:
                self.chk_eeprom_layout_override.setChecked(False)
            finally:
                self.chk_eeprom_layout_override.blockSignals(False)
        self._eeprom_image = image
        self._eeprom_source = str(source)
        self._eeprom_modified = bool(modified)
        index = self.cb_eeprom_layout.findData(self._eeprom_variant)
        self.cb_eeprom_layout.blockSignals(True)
        try:
            self.cb_eeprom_layout.setCurrentIndex(max(index, 0))
        finally:
            self.cb_eeprom_layout.blockSignals(False)
        dialog = self._eeprom_manager_dialog
        if dialog is not None and self._eeprom_variant is not None:
            dialog.set_image(image, source, self._eeprom_variant)
        self._update_eeprom_buttons()

    def _open_eeprom_manager(self):
        if self._eeprom_image is None or self._eeprom_variant is None:
            return
        if self._eeprom_manager_dialog is None:
            self._eeprom_manager_dialog = EepromManagerDialog(self)
        self._eeprom_manager_dialog.set_image(
            self._eeprom_image, self._eeprom_source, self._eeprom_variant)
        self._eeprom_manager_dialog.show()
        self._eeprom_manager_dialog.raise_()
        self._eeprom_manager_dialog.activateWindow()

    def _confirm_eeprom_target_replace(self, action):
        if not self._eeprom_modified:
            return True
        return QMessageBox.question(
            self,
            ui_language.tr("Replace Modified EEPROM Image?"),
            ui_language.tr('The loaded EEPROM image contains unsaved edits. {0} will replace it.\n\nContinue?', action),
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        ) == QMessageBox.Yes

    def _archive_eeprom(self, image, source, prefix, variant=None):
        variant = variant or self._eeprom_variant
        stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        entry = self._backup_mgr.add_data(
            bytes(image),
            f"{prefix}_{variant.lower().replace('.', '')}_{stamp}.bin",
            source=source,
            variant=variant,
        )
        self._refresh_backup_table()
        return entry

    def _catalogue_eeprom_safety_image(
        self, image, path, source, prefix, variant
    ):
        """Add an EEPROM image to Bins without replacing a durable original."""
        try:
            return self._archive_eeprom(image, source, prefix, variant)
        except Exception as error:
            if not path:
                self._save_unarchived_read(image, f"{prefix}.bin", error)
                return None
            fallback = f"The original durable capture remains at:\n{path}"
            self._log(
                OperatorText('EEPROM Bins indexing failed: {0}. {1}', error, fallback),
                "error",
            )
            QMessageBox.warning(
                self,
                ui_language.tr("EEPROM Bins Save Failed"),
                ui_language.tr('Could not add the EEPROM image to Bins:\n{0}\n\n{1}', error, fallback),
            )
            return None

    def _catalogue_eeprom_safety_file(
        self, path, source, prefix, variant
    ):
        if not path or not os.path.isfile(path):
            return None
        try:
            image = Path(path).read_bytes()
        except OSError as error:
            self._log(OperatorText('Could not reopen EEPROM safety image {0}: {1}', path, error), "error")
            QMessageBox.warning(
                self,
                ui_language.tr("EEPROM Safety Image Unavailable"),
                ui_language.tr('Could not reopen the durable EEPROM capture:\n{0}\n\n{1}', path, error),
            )
            return None
        return self._catalogue_eeprom_safety_image(
            image, path, source, prefix, variant)

    def _pending_eeprom_recovery(self):
        return getattr(self, "_eeprom_write_recovery", None)

    def _active_eeprom_recovery(self):
        recovery = self._pending_eeprom_recovery()
        return recovery if recovery is not None and recovery.is_open else None

    def _update_eeprom_buttons(self):
        if not hasattr(self, "btn_eeprom_read"):
            return
        self._ms42_ms43_update_data()
        busy = bool(getattr(self, "_task_busy", False))
        pending_recovery = self._pending_eeprom_recovery()
        recovery = self._active_eeprom_recovery()
        _flash_kind, flash_recovery = self._active_write_recovery()
        transmission_pending = getattr(
            self, "_transmission_swap_phase", "idle") in {
                "awaiting_cycle", "recovery"
            }
        idle = (
            not busy and not transmission_pending
            and not self._actuator_cleanup_pending
            and pending_recovery is None and flash_recovery is None
        )
        connected = bool(self._ds2 is not None and self._connection_port)
        identity_ready = (
            len(bytes(getattr(self, "_last_ident_raw", b"") or b""))
            == ds2_fast_read.IDENTITY_LENGTH)
        program_variant = (
            getattr(self, "_ecu_program_variant", None)
            or getattr(self, "_ecu_variant", None))
        supported = (
            connected
            and identity_ready
            and program_variant in _SOFTBSL_PATCH_VERSIONS
            and getattr(self, "_ecu_softbsl_marker", None) in ("B", "T")
            and bool(getattr(self, "_ecu_softbsl_hook_present", False)))
        has_image = self._eeprom_image is not None
        write_target_valid = False
        write_error = ""
        if has_image and self._eeprom_variant is not None:
            try:
                eeprom_ram.validate_write_image(
                    self._eeprom_image, self._eeprom_variant)
                write_target_valid = True
            except (ValueError, eeprom_ram.EepromError) as error:
                write_error = str(error)
        agent_target_ready = bool(
            write_target_valid and self._eeprom_variant == program_variant)

        self.btn_eeprom_open.setEnabled(idle)
        layout_editable = idle and not self._eeprom_modified
        self.chk_eeprom_layout_override.setEnabled(layout_editable)
        self.cb_eeprom_layout.setEnabled(
            layout_editable and self.chk_eeprom_layout_override.isChecked())
        self.btn_eeprom_manager.setEnabled(
            idle and has_image and self._eeprom_variant is not None)
        self.btn_eeprom_save.setEnabled(idle and has_image)

        if not has_image:
            image_status = "No EEPROM image loaded."
        else:
            if self.chk_eeprom_layout_override.isChecked():
                layout = (
                    f"{self._eeprom_variant} (manual override)"
                    if self._eeprom_variant else "not selected"
                )
            elif self._eeprom_variant is not None:
                if self._eeprom_layout_from_source:
                    basis = "source metadata"
                elif len(self._eeprom_layout_candidates) > 1:
                    basis = "resolved by connected ECU"
                else:
                    basis = "auto-detected"
                layout = f"{self._eeprom_variant} ({basis})"
            elif self._eeprom_layout_candidates:
                layout = " / ".join(self._eeprom_layout_candidates) + " (ambiguous)"
            else:
                layout = "not detected"
            state = "Modified • " if self._eeprom_modified else ""
            if self._eeprom_variant is None:
                validation = (
                    "Enable Manual override and select the exact program version "
                    "before editing or writing."
                    if self._eeprom_layout_candidates else
                    "The layout could not be detected. Enable Manual override "
                    "and select it before editing or writing."
                )
            elif write_target_valid:
                failed = sum(
                    row["checked"] and not row.get("check_ok", False)
                    for row in eeprom_ram.field_report(
                        self._eeprom_image, self._eeprom_variant))
                validation = (
                    "Write-ready; all checked records valid."
                    if not failed else
                    f"Write-ready; {failed} existing checked record(s) are invalid "
                    "and will remain untouched unless edited."
                )
            else:
                validation = f"Inspection only: {write_error}"
            image_status = (
                f"{state}Source: {self._eeprom_source} • 512 bytes • "
                f"Layout: {layout}. {validation}")
        self.lbl_eeprom_image_status.setText(image_status)

        self.btn_eeprom_read.setEnabled(idle and supported)
        self.btn_eeprom_write.setEnabled(
            idle and supported and agent_target_ready)
        self.btn_eeprom_resolve.setVisible(recovery is not None)
        self.btn_eeprom_resolve.setEnabled(recovery is not None and not busy)

        ch341a_status = self._ch341a_status
        ch341a_ready = bool(
            ch341a_status is not None and ch341a_status.ready)
        capture = self._ch341a_capture
        same_programmer = bool(
            ch341a_ready and capture is not None
            and ch341a_status.devices[0] == capture.device)
        capture_is_displayed = bool(
            same_programmer and has_image
            and capture.image == self._eeprom_image)
        ch341a_idle = idle and not connected and ch341a_ready
        self.btn_ch341a_refresh.setEnabled(idle)
        self.btn_ch341a_read.setEnabled(ch341a_idle)
        self.btn_ch341a_write.setEnabled(
            ch341a_idle and write_target_valid
            and not self._ch341a_write_uncertain)
        self.btn_eeprom_seed.setEnabled(
            ch341a_idle and not self._ch341a_write_uncertain
            and self._eeprom_variant is not None
            and capture_is_displayed and capture.seedable)
        preseed = self._ch341a_preseed_capture
        restore_ready = bool(
            ch341a_idle
            and not self._ch341a_write_uncertain
            and self._eeprom_variant is not None
            and capture_is_displayed
            and preseed is not None
            and capture.marker == ch341a_eeprom_service.RECOVERY_PROGRESSION
            and eeprom_ram.changed_offsets(capture.image, preseed.image)
            == ch341a_eeprom_service.RECOVERY_OFFSETS)
        self.btn_ch341a_restore.setEnabled(restore_ready)
        self._apply_transmission_recovery_quarantine()

        if ch341a_status is None:
            ch341a_text = (
                "Not checked. Detect enumerates USB devices without reading EEPROM.")
        else:
            ch341a_text = ch341a_status.message
        if connected and ch341a_ready:
            ch341a_text += (
                " Disconnect the normal ECU session before using the programmer.")
        if same_programmer:
            name = capture.path.name if capture.path is not None else "unsaved capture"
            ch341a_text += (
                f" Last verified device read: {name}; marker "
                f"{capture.marker.hex(' ')}.")
        if self._ch341a_write_uncertain:
            ch341a_text += (
                " EEPROM state is uncertain after a write attempt. Perform and save "
                "a new full Read EEPROM before any further mutation.")
        ui_language.bind(self.lbl_ch341a_status, "text", ch341a_text)
        self.lbl_ch341a_status.setStyleSheet(
            "color:#f47171;" if self._ch341a_write_uncertain else
            "color:#72d572;" if ch341a_ready else "color:#e8c46a;")

        if recovery is not None:
            status = (
                "<b style='color:#f47171'>EEPROM write needs resolution. "
                "KEEP IGNITION ON and use Resolve Pending Write.</b>")
        elif pending_recovery is not None:
            status = (
                "<b style='color:#f47171'>EEPROM recovery cleanup is incomplete. "
                "Reconnect through installed Soft-BSL before normal ECU use.</b>")
        elif flash_recovery is not None:
            status = "Unavailable while flash recovery owns the adapter."
        elif not connected:
            status = (
                "Connect to an ECU with installed Soft-BSL to read or write. "
                "Image loading and editing remain available offline.")
        elif not identity_ready:
            status = "Reconnect to capture the identity required for agent handoff."
        elif program_variant not in _SOFTBSL_PATCH_VERSIONS:
            status = "A recognized MS41.0-MS41.3 program identity is required."
        elif getattr(self, "_ecu_softbsl_marker", None) not in ("B", "T"):
            status = (
                "Installed Soft-BSL was not detected; use CH341A for this EEPROM.")
        elif not getattr(self, "_ecu_softbsl_hook_present", False):
            status = f"The matching {program_variant} Soft-BSL hook was not detected."
        else:
            status = f"Ready for {program_variant} EEPROM access."
        ui_language.bind(self.lbl_eeprom_ram_status, "text", status)

        self.btn_eeprom_write.setToolTip(
            "Open or load a 512-byte image with the matching ECU layout first."
            if not agent_target_ready else
            "Writes only changed bytes, writes checked-record checks last, and "
            "verifies a complete physical readback.")
        self.btn_ch341a_write.setToolTip(
            "Loads a stable full-chip before-image, saves it, writes only changed "
            "bytes, and verifies the exact loaded target."
            if not self._ch341a_write_uncertain else
            "A previous mutation has an uncertain result. Read and save the complete "
            "EEPROM before writing again.")
        ui_language.bind(self.btn_ch341a_restore, "toolTip", "After reconnecting or restarting, Read EEPROM to recover the exact "
            "saved pre-seed image. No progression is inferred.")
    def _on_eeprom_load(self):
        path, _ = QFileDialog.getOpenFileName(
            self,
            ui_language.tr("Open EEPROM or ECU Data File"),
            EEPROM_BACKUP_DIR,
            ui_language.file_filters("ECU Data (*.bin *.json);;EEPROM Images (*.bin);;Identity Snapshots (*.json);;All Files (*)"),
        )
        if not path:
            return
        try:
            with open(path, "rb") as stream:
                image = stream.read()
            if Path(path).suffix.lower() == ".json":
                from ms42_ms43_diagnostics import decode_snapshot
                self._ms42_ms43_show_data(decode_snapshot(image.decode("utf-8")))
                return
            image = eeprom_ram.validate_image(image)
            if not self._confirm_eeprom_target_replace("Opening this file"):
                return
            self._show_eeprom_image(image, path, variant=None)
        except Exception as error:
            QMessageBox.critical(
                self,
                ui_language.tr("Invalid EEPROM Image"),
                ui_language.tr('The selected file cannot be used:\n{0}', error),
            )

    def _on_eeprom_save(self):
        if self._eeprom_image is None:
            return
        path = self._choose_eeprom_path("Save EEPROM Copy", "eeprom_copy")
        if not path:
            return
        try:
            saved = eeprom_ram.save_capture(path, self._eeprom_image)
        except Exception as error:
            QMessageBox.critical(
                self, ui_language.tr("EEPROM Save Failed"), ui_language.tr('Could not save the image:\n{0}', error))
            return
        self._log(OperatorText('EEPROM image saved to {0}', saved), "ok")
        self._show_eeprom_image(
            self._eeprom_image,
            str(saved),
            variant=self._eeprom_variant,
        )
        QMessageBox.information(
            self, ui_language.tr("EEPROM Image Saved"), ui_language.tr('Saved an exact 512-byte copy to:\n{0}', saved))

    def _run_eeprom_task(
            self, task, on_success, on_failure=None, *,
            state_changing=False):
        if self._task_busy:
            return
        self._eeprom_task_busy = True

        def success(result):
            self._eeprom_task_busy = False
            on_success(result)

        def failure(error):
            self._eeprom_task_busy = False
            (on_failure or self._on_eeprom_failure)(error)

        try:
            if state_changing:
                started = self._run_state_changing_task(
                    task,
                    on_success=success,
                    on_failure=failure,
                )
            else:
                started = self._run_task(
                    task, on_success=success, on_failure=failure)
            if not started:
                self._eeprom_task_busy = False
        except Exception:
            self._eeprom_task_busy = False
            raise

    def _on_ch341a_refresh(self):
        if getattr(self, "_task_busy", False):
            return
        self._ch341a_capture = None
        self._ch341a_status = ch341a_eeprom_service.detect_status()
        self._log(self._ch341a_status.message,
                  "ok" if self._ch341a_status.ready else "warn")
        self._update_eeprom_buttons()

    def _on_ch341a_read(self):
        if not self.btn_ch341a_read.isEnabled():
            return
        if not self._confirm_eeprom_target_replace("Reading the connected EEPROM"):
            return
        self._ch341a_capture = None
        self._update_eeprom_buttons()

        def task(log_fn, progress_fn):
            progress_fn(0, 0, "Reading and comparing the complete 24C04")
            return ch341a_eeprom_service.read_eeprom(variant=None)

        def on_success(capture):
            layouts = eeprom_ram.detect_layouts(capture.image)
            archive_variant = (
                capture.variant
                or (layouts[0] if len(layouts) == 1 else "Unknown")
            )
            entry = self._catalogue_eeprom_safety_image(
                capture.image,
                capture.path,
                "CH341A EEPROM read",
                "ch341a_eeprom_read",
                archive_variant,
            )
            if entry is None:
                return
            capture = replace(capture, path=Path(entry.path))
            preseed = self._ch341a_preseed_capture
            self._ch341a_preseed_capture = None
            if capture.marker == ch341a_eeprom_service.RECOVERY_PROGRESSION:
                try:
                    candidates = []
                    if preseed is not None and preseed.path is not None:
                        candidates.append(preseed.path)
                    candidates.extend(sorted(
                        Path(EEPROM_BACKUP_DIR).glob("ch341a_before_seed_*.bin")))
                    candidates.extend(
                        entry.path for entry in self._backup_mgr.entries
                        if entry.file_type == "EEPROM" and entry.source in (
                            "CH341A EEPROM before Seed ECU",
                            "CH341A EEPROM before uncertain write",
                        ))
                    self._ch341a_preseed_capture = (
                        ch341a_eeprom_service.recover_pre_seed_capture(
                            capture, candidates))
                except (OSError, ch341a_eeprom_service.SeedRefused) as error:
                    self._log(
                        OperatorText('Seeded EEPROM detected; Restore unavailable: {0}', error),
                        "warn")
                else:
                    if self._ch341a_preseed_capture is None:
                        self._log(
                            "Seeded EEPROM detected, but no exact pre-seed backup "
                            "was found; Restore remains unavailable.", "warn")
                    else:
                        self._log(
                            OperatorText('Exact pre-seed backup recovered: {0}', self._ch341a_preseed_capture.path), "ok")
            self._ch341a_status = replace(
                self._ch341a_status, devices=(capture.device,))
            self._ch341a_capture = capture
            self._ch341a_write_uncertain = False
            self._show_eeprom_image(
                capture.image, f"Bins: {entry.filename}",
                variant=capture.variant)
            for warning in capture.warnings:
                self._log(warning, "warn")
            self._log(OperatorText('Stable CH341A EEPROM read archived as {0}', entry.filename), "ok")
            self._offer_additional_read_copy(
                capture.image, entry, "EEPROM", "CH341A EEPROM Read Complete")
            self._update_eeprom_buttons()

        self._run_eeprom_task(
            task, on_success, on_failure=self._on_ch341a_failure)

    def _on_ch341a_seed(self):
        if not self.btn_eeprom_seed.isEnabled():
            return
        expected = replace(
            self._ch341a_capture, variant=self._eeprom_variant)
        path = self._automatic_eeprom_path("ch341a_before_seed")

        def task(log_fn, progress_fn):
            progress_fn(0, 0, "Re-reading EEPROM before the guarded marker write")
            return ch341a_eeprom_service.seed_ecu(
                expected,
                path,
                confirm=self._ch341a_seed_confirm,
            )

        def on_success(result):
            self._ch341a_preseed_capture = result.before
            self._ch341a_capture = result.after
            self._ch341a_write_uncertain = False
            self._catalogue_eeprom_safety_image(
                result.before.image,
                result.before.path,
                "CH341A EEPROM before Seed ECU",
                "ch341a_before_seed",
                result.before.variant,
            )
            entry = self._catalogue_eeprom_safety_image(
                result.after.image,
                result.after.path,
                "CH341A Seed ECU readback",
                "ch341a_seeded",
                result.after.variant,
            )
            self._show_eeprom_image(
                result.after.image,
                (f"Bins: {entry.filename}" if entry is not None else
                 f"Verified capture: {result.after.path}"),
                variant=result.after.variant)
            changed = ", ".join(
                f"0x{offset:03X}" for offset in result.changed_offsets)
            self._log(OperatorText('CH341A Seed ECU verified; changed only {0}.', changed), "ok")
            QMessageBox.information(
                self,
                ui_language.tr("Seed ECU Verified"),
                ui_language.tr('Changed and verified only {0}.\n\nBefore-image:\n{1}\n\nVerified after-image:\n{2}', changed, result.before.path, result.after.path),
            )

        self._run_eeprom_task(
            task, on_success, on_failure=self._on_ch341a_failure,
            state_changing=True)

    def _on_ch341a_write(self):
        if not self.btn_ch341a_write.isEnabled():
            return
        target = bytes(self._eeprom_image)
        variant = self._eeprom_variant
        source = self._eeprom_source
        path = self._automatic_eeprom_path("ch341a_before_write")

        def confirm(message):
            return self._ch341a_write_confirm(
                f"Loaded source: {source}\nSelected layout: {variant}\n\n{message}")

        def task(log_fn, progress_fn):
            progress_fn(0, 0, "Re-reading and writing changed EEPROM bytes")
            return ch341a_eeprom_service.write_eeprom(
                target, variant, path, confirm=confirm)

        def on_success(result):
            self._ch341a_capture = result.after
            self._ch341a_write_uncertain = False
            changed = len(result.changed_offsets)
            no_change = changed == 0
            before_entry = self._catalogue_eeprom_safety_image(
                result.before.image,
                result.before.path,
                "CH341A EEPROM before image write",
                "ch341a_before_write",
                result.before.variant,
            )
            entry = before_entry if no_change else self._catalogue_eeprom_safety_image(
                    result.after.image,
                    result.after.path,
                    "CH341A EEPROM write readback",
                    "ch341a_after_write",
                    result.after.variant,
                )
            self._show_eeprom_image(
                result.after.image,
                (f"Bins: {entry.filename}" if entry is not None else
                 f"Verified capture: {result.after.path}"),
                variant=result.after.variant)
            self._log(
                "CH341A EEPROM already matched the loaded image; no bytes were written."
                if no_change else
                f"CH341A EEPROM image written and verified; {changed} byte(s) changed.",
                "ok")
            QMessageBox.information(
                self,
                ui_language.tr("EEPROM Already Matches" if no_change
                else "CH341A EEPROM Write Verified"),
                ui_language.tr(("The connected EEPROM already matches the loaded 512-byte image; "
                 "no write was sent.\n\n"
                 if no_change else
                 "Verified the exact 512-byte target.\n\n")
                + f"Before-image:\n{result.before.path}\n\n"
                + f"Verified image:\n{result.after.path}"))

        self._run_eeprom_task(
            task, on_success, on_failure=self._on_ch341a_failure,
            state_changing=True)

    def _on_ch341a_restore(self):
        if not self.btn_ch341a_restore.isEnabled():
            return
        expected = replace(
            self._ch341a_capture, variant=self._eeprom_variant)
        original = replace(
            self._ch341a_preseed_capture, variant=self._eeprom_variant)
        path = self._automatic_eeprom_path("ch341a_before_preseed_restore")

        def task(log_fn, progress_fn):
            progress_fn(0, 0, "Restoring the exact saved pre-seed progression")
            return ch341a_eeprom_service.restore_pre_seed(
                expected, original, path,
                confirm=self._ch341a_restore_confirm)

        def on_success(result):
            self._ch341a_capture = result.after
            self._ch341a_preseed_capture = None
            self._ch341a_write_uncertain = False
            self._catalogue_eeprom_safety_image(
                result.before.image,
                result.before.path,
                "CH341A EEPROM before pre-seed restore",
                "ch341a_before_preseed_restore",
                result.before.variant,
            )
            entry = self._catalogue_eeprom_safety_image(
                result.after.image,
                result.after.path,
                "CH341A pre-seed restore readback",
                "ch341a_preseed_restored",
                result.after.variant,
            )
            self._show_eeprom_image(
                result.after.image,
                (f"Bins: {entry.filename}" if entry is not None else
                 f"Verified capture: {result.after.path}"),
                variant=result.after.variant)
            self._log("CH341A pre-seed state restored and verified.", "ok")
            QMessageBox.information(
                self, ui_language.tr("Pre-Seed State Restored"),
                ui_language.tr('Restored {0} from the exact saved pre-seed image.\n\nVerified after-image:\n{1}', result.after.marker.hex(' '), result.after.path))

        self._run_eeprom_task(
            task, on_success, on_failure=self._on_ch341a_failure,
            state_changing=True)

    def _on_ch341a_failure(self, error):
        if isinstance(error, (
            ch341a_eeprom_service.SeedCancelled,
            ch341a_eeprom_service.WriteCancelled,
        )):
            self._catalogue_eeprom_safety_image(
                error.before.image,
                error.before.path,
                "CH341A EEPROM before cancelled write",
                "ch341a_before_cancelled_write",
                error.before.variant,
            )
            self._log(str(error), "warn")
            QMessageBox.information(
                self,
                ui_language.tr("CH341A EEPROM Write Cancelled"),
                ui_language.tr('{0}\n\nSaved before-image:\n{1}', error, error.before.path),
            )
            return
        if isinstance(error, (
            ch341a_eeprom_service.SeedVerificationError,
            ch341a_eeprom_service.WriteVerificationError,
        )):
            if isinstance(error, ch341a_eeprom_service.SeedVerificationError):
                self._ch341a_preseed_capture = error.before
            self._catalogue_eeprom_safety_image(
                error.before.image,
                error.before.path,
                "CH341A EEPROM before uncertain write",
                "ch341a_before_uncertain_write",
                error.before.variant,
            )
            if error.after is not None:
                self._catalogue_eeprom_safety_image(
                    error.after.image,
                    error.after.path,
                    "CH341A EEPROM uncertain readback",
                    "ch341a_uncertain_readback",
                    error.after.variant,
                )
            self._ch341a_write_uncertain = True
            self._ch341a_capture = error.after
            self._update_eeprom_buttons()
            evidence = [f"Before-image: {error.before.path}"]
            if error.after is not None:
                evidence.append(f"After-image: {error.after.path}")
            self._log(OperatorText('CH341A EEPROM verification failed: {0}', error), "error")
            QMessageBox.critical(
                self,
                ui_language.tr("CH341A EEPROM VERIFICATION FAILED"),
                ui_language.tr(f"{error}\n\n" + "\n".join(evidence)
                + "\n\nDo not assume the EEPROM state. Inspect both captures before "
                "attempting recovery."),
            )
            return
        self._ch341a_capture = None
        self._update_eeprom_buttons()
        self._log(OperatorText('CH341A EEPROM operation failed: {0}', error), "error")
        QMessageBox.critical(
            self,
            ui_language.tr("CH341A EEPROM Operation Failed"),
            ui_language.tr('{0}\n\nNo write was sent unless a saved before-image exists.', error),
        )

    def _on_eeprom_read(self):
        if not self.btn_eeprom_read.isEnabled():
            return
        if not self._confirm_eeprom_target_replace("Reading the connected EEPROM"):
            return
        if not self._confirm_ms41_restart("auto"):
            return
        self._update_eeprom_buttons()

        def task(log_fn, progress_fn):
            progress_fn(0, 0, "Entering the staged EEPROM RAM agent")
            return self._run_via_eeprom(
                lambda port, _pf, lf: eeprom_ram.read_eeprom(
                    port, baud="auto", log=lf),
                log_fn,
                progress_fn,
            )

        def on_success(capture):
            entry = self._catalogue_eeprom_safety_image(
                capture.image,
                None,
                "ECU Agent EEPROM read",
                "eeprom_agent_read",
                capture.preflight.program_variant,
            )
            if entry is None:
                return
            self._show_eeprom_image(
                capture.image, f"Bins: {entry.filename}", capture,
                capture.preflight.program_variant)
            self._log(OperatorText('Physical EEPROM read archived as {0}', entry.filename), "ok")
            self._offer_additional_read_copy(
                capture.image, entry, "EEPROM", "EEPROM Read Complete")

        self._run_eeprom_task(task, on_success)

    def _on_eeprom_write(self):
        if not self.btn_eeprom_write.isEnabled():
            return
        target = bytes(self._eeprom_image)
        variant = self._eeprom_variant
        source = self._eeprom_source
        if not self._confirm_ms41_restart("auto"):
            return
        path = self._automatic_eeprom_path("eeprom_agent_before_write")

        def confirm(message):
            return self._eeprom_write_confirm(
                f"Loaded source: {source}\nSelected layout: {variant}\n\n{message}")

        def task(log_fn, progress_fn):
            progress_fn(0, 0, "Entering the staged guarded EEPROM writer")
            return self._run_via_eeprom(
                lambda port, _pf, lf: eeprom_ram.write_image(
                    port,
                    target,
                    variant=variant,
                    backup_path=path,
                    confirm=confirm,
                    baud="auto",
                    log=lf,
                ),
                log_fn,
                progress_fn,
            )

        def on_success(capture):
            after_path = eeprom_ram._after_capture_path(path)
            no_change = not capture.write_performed
            before_entry = self._catalogue_eeprom_safety_file(
                path,
                "ECU Agent EEPROM before image write",
                "eeprom_agent_before_write",
                capture.preflight.program_variant,
            )
            entry = before_entry if no_change else self._catalogue_eeprom_safety_image(
                    capture.image,
                    after_path,
                    "ECU Agent EEPROM write readback",
                    "eeprom_agent_after_write",
                    capture.preflight.program_variant,
                )
            display_path = path if no_change else after_path
            self._show_eeprom_image(
                capture.image,
                (f"Bins: {entry.filename}" if entry is not None else
                 f"Verified capture: {display_path}"),
                capture,
                capture.preflight.program_variant)
            self._log(
                "ECU EEPROM already matched the loaded image; no bytes were written."
                if no_change else "EEPROM image written and verified.", "ok")
            QMessageBox.information(
                self,
                ui_language.tr("EEPROM Already Matches" if no_change else "EEPROM Write Verified"),
                ui_language.tr(("The connected EEPROM already matches the loaded 512-byte image; "
                 "no write was sent.\n\n"
                 if no_change else
                 "All changed bytes were written with compare-before-write ordering "
                 "and the exact 512-byte target was read back.\n\n")
                + f"Before backup:\n{path}"
                + ("" if no_change else
                   f"\n\nVerified after-image:\n{after_path}")),
            )

        def on_failure(error):
            self._catalogue_eeprom_safety_file(
                path,
                "ECU Agent EEPROM before failed or cancelled write",
                "eeprom_agent_before_incomplete_write",
                variant,
            )
            self._on_eeprom_failure(error)

        self._run_eeprom_task(
            task, on_success, on_failure=on_failure, state_changing=True)

    def _on_eeprom_resolve(self):
        recovery = self._active_eeprom_recovery()
        if recovery is None:
            return
        port = self._connection_port
        if not port:
            QMessageBox.critical(
                self,
                ui_language.tr("EEPROM Recovery Port Missing"),
                ui_language.tr("The retained EEPROM session has no associated serial port."),
            )
            return
        expected_identity = bytes(self._last_ident_raw)

        def task(log_fn, progress_fn):
            progress_fn(0, 0, "Querying retained EEPROM transaction state")
            try:
                try:
                    image = eeprom_ram.resolve_write_recovery(recovery)
                except eeprom_ram.EepromWriteRecoveryRequired:
                    image = eeprom_ram.repair_write_recovery(
                        recovery, confirm=self._eeprom_repair_confirm)
            finally:
                if not recovery.is_open:
                    self._eeprom_write_recovery = None
                    self._port_owner.release("eeprom")
                    if len(expected_identity) == ds2_fast_read.IDENTITY_LENGTH:
                        self._port_owner.acquire("flasher")
                        progress_fn(0, 0, "Reopening normal DS2 at 9600")
                        self._reopen_ds2_with_retry(
                            port,
                            log_fn,
                            expected_identity=expected_identity,
                        )
                    else:
                        log_fn(
                            "EEPROM recovery closed, but the original ECU identity "
                            "snapshot is unavailable. Reconnect manually.",
                            "error",
                        )
                        self._mark_ds2_reconnect_failed()
            return image

        def on_success(image):
            self._eeprom_write_recovery = None
            entry = self._catalogue_eeprom_safety_image(
                image,
                recovery.after_path,
                "ECU Agent EEPROM recovery readback",
                "eeprom_agent_recovered",
                recovery.variant,
            )
            self._show_eeprom_image(
                image,
                (f"Bins: {entry.filename}" if entry is not None else
                 f"Verified capture: {recovery.after_path}"),
                variant=recovery.variant)
            self._log("EEPROM retained-session recovery completed.", "ok")
            QMessageBox.information(
                self,
                ui_language.tr("EEPROM Recovery Complete"),
                ui_language.tr("The pending image write was resolved and physically verified. "
                "Read the EEPROM again before making another change."),
            )

        def on_failure(error):
            self._on_eeprom_failure(error)

        self._run_eeprom_task(
            task,
            on_success,
            on_failure=on_failure,
            state_changing=True,
        )

    def _on_eeprom_failure(self, error):
        self._update_eeprom_buttons()
        recovery = self._active_eeprom_recovery()
        if recovery is not None:
            self._log(OperatorText('EEPROM write needs retained-session recovery: {0}', error), "error")
            QMessageBox.critical(
                self,
                ui_language.tr("EEPROM WRITE UNCERTAIN — KEEP IGNITION ON"),
                ui_language.tr('{0}\n\nDo not disconnect the adapter or cycle ignition. Use Resolve Pending Write; it first performs a read-only state query and never blindly repeats a byte write.', error),
            )
            return
        if isinstance(error, eeprom_ram.EepromCancelled):
            self._log(str(error), "warn")
            QMessageBox.information(self, ui_language.tr("EEPROM Write Cancelled"), ui_language.operator_message(error))
            return
        self._log(OperatorText('EEPROM operation failed: {0}', error), "error")
        QMessageBox.critical(
            self,
            ui_language.tr("EEPROM Operation Failed"),
            ui_language.operator_message(error),
        )

    # ── Partial / Full tab ───────────────────────────────────────────────

    def _build_partial_tab(self):
        tab = QWidget()
        lay = QVBoxLayout(tab)
        lay.setSpacing(12)

        note = ui_language.caption(QLabel(
            "Convert between a full ROM and its calibration partial: "
            "<b>MS41: 256 / 24 KB</b>, <b>MS42: 512 / 32 KB</b>, "
            "<b>MS43: 512 / 64 KB</b>.<br>"
            "• <b>Extract</b> pulls the calibration partial out of a full read — "
            "useful for editing with a compatible calibration editor.<br>"
            "• <b>Merge</b> puts an edited partial back into a compatible full ROM. "
            "Checksum correction follows the option below."
        ))
        note.setWordWrap(True)
        note.setStyleSheet("color:#aaa; padding:4px;")
        lay.addWidget(note)

        row = ResponsiveRow()
        btn_extract = self._op_btn("📤  Extract Partial from Full…", "#1e5080",
                                   self._on_extract_partial)
        btn_merge = self._op_btn("📥  Merge Partial into Full…", "#3d6b35",
                                 self._on_merge_partial)
        row.addWidget(btn_extract)
        row.addWidget(btn_merge)
        row.addStretch()
        conversion_actions = QVBoxLayout()
        conversion_actions.setSpacing(8)
        conversion_actions.addLayout(row)

        self.chk_merge_fix = ui_language.caption(WrapCheckBox("Correct checksums when merging"))
        self.chk_merge_fix.setChecked(True)
        self.chk_merge_fix.setStyleSheet("color:#aaa; padding:4px;")
        conversion_actions.addWidget(self.chk_merge_fix)
        lay.addLayout(conversion_actions)

        info = ui_language.caption(QLabel(
            "For MS41, the partial is the CPU/DS2-order tune partition (DS2 0x10000–0x15FFF), "
            "descrambled from the full ROM — byte-identical to a live tune read, so it edits "
            "with a compatible calibration editor and writes back to the ECU. (file = CPU XOR 0x4000 per 16 KB, so it "
            "is NOT a plain file slice — the two 16 KB halves are swapped.)\n"
            "Merging scatters an edited partial back into the donor full ROM, leaves the rest "
            "unchanged, then fixes the calibration / program / boot checksums.\n"
            "MS42/MS43 use their own calibration file ranges; program and calibration "
            "software IDs must match. Diagnostic reads retain their protected-byte limitations.\n"
            "These are offline file operations — no ECU connection required."
        ))
        info.setWordWrap(True)
        info.setStyleSheet("color:#aaa; padding:4px;")
        lay.addWidget(info)
        lay.addStretch()

        ui_language.tab(self.tabs, tab, "  Partial / Full  ")

    def _on_extract_partial(self):
        path, _ = QFileDialog.getOpenFileName(
            self, ui_language.tr("Select Full ROM (256 or 512 KB)"), "", ui_language.file_filters("Binary Files (*.bin);;All Files (*)")
        )
        if not path:
            return
        data = self._read_workflow_file(path, "Extraction Failed")
        if data is None:
            return
        if ms42_ms43_image.image_profile(data):
            return self._ms42_ms43_extract(data, path)
        if len(data) != MS41ECU.FULL_ROM_SIZE:
            QMessageBox.critical(self, ui_language.tr("Wrong Size"),
                ui_language.tr('Expected a 256 KB full ROM, got {0} bytes.', f'{len(data):,}'))
            return
        # CPU/DS2-order descramble matches ds2.read_partial.
        # A plain data[0x14000:0x1A000] drops the extended AlphaN + SS1v2 high-cal.
        partial = MS41ECU.tune_from_full(data)
        variant = MS41ECU.detect_variant(data) or "Unknown"
        calid   = MS41ECU.read_calid(data) or "????"
        stem    = os.path.splitext(os.path.basename(path))[0]
        out, _  = QFileDialog.getSaveFileName(
            self, ui_language.tr("Save 24 KB Partial"), timestamped_bin_name(f"{stem}_partial"),
            ui_language.file_filters("Binary Files (*.bin);;All Files (*)")
        )
        if not out:
            return
        try:
            write_bin(out, partial)
        except OSError as error:
            QMessageBox.warning(self, ui_language.tr("File Not Saved"), ui_language.operator_message(error))
            return
        self._log(OperatorText('Extracted 24 KB partial ({0}, CAL {1}) → {2}', variant, calid, os.path.basename(out)), "ok")
        QMessageBox.information(self, ui_language.tr("Partial Extracted"),
            ui_language.tr('Saved 24 KB partial ({0}, CAL ID {1}).\n\nCPU/DS2-order tune partition (DS2 0x10000–0x15FFF), descrambled from the full ROM — identical to a live ECU tune read.', variant, calid))

    def _on_merge_partial(self):
        full_path, _ = QFileDialog.getOpenFileName(
            self, ui_language.tr("Select Donor Full ROM (256 or 512 KB)"), "", ui_language.file_filters("Binary Files (*.bin);;All Files (*)")
        )
        if not full_path:
            return
        full = self._read_workflow_file(full_path, "Merge Failed")
        if full is None:
            return
        full = bytearray(full)
        if ms42_ms43_image.image_profile(full):
            return self._ms42_ms43_merge(full, full_path)
        if len(full) != MS41ECU.FULL_ROM_SIZE:
            QMessageBox.critical(self, ui_language.tr("Wrong Size"),
                ui_language.tr('Donor must be a 256 KB full ROM, got {0} bytes.', f'{len(full):,}'))
            return
        part_path, _ = QFileDialog.getOpenFileName(
            self, ui_language.tr("Select 24 KB PARTIAL to merge in"), "", ui_language.file_filters("Binary Files (*.bin);;All Files (*)")
        )
        if not part_path:
            return
        partial = self._read_workflow_file(part_path, "Merge Failed")
        if partial is None:
            return
        if len(partial) != MS41ECU.TUNE_SIZE:
            QMessageBox.critical(self, ui_language.tr("Wrong Size"),
                ui_language.tr('Partial must be 24 KB ({0} bytes), got {1}.', f'{MS41ECU.TUNE_SIZE:,}', f'{len(partial):,}'))
            return

        donor_error = MS41ECU.check_hybrid(full)
        if donor_error:
            QMessageBox.critical(
                self, ui_language.tr("Hybrid Donor — Merge Blocked"),
                ui_language.tr('The donor full ROM is internally inconsistent:\n\n{0}', donor_error))
            return

        full_compat = MS41ECU.read_calibration_compatibility_id(full)
        part_compat = MS41ECU.read_calibration_compatibility_id(partial)
        if not part_compat:
            QMessageBox.critical(
                self, ui_language.tr("Invalid Partial — Merge Blocked"),
                ui_language.tr("The partial Firmware Compatibility ID is missing or invalid."))
            self._log("Merge blocked — invalid partial compatibility ID.", "error")
            return
        if (full_compat and part_compat
                and full_compat[-2:] != part_compat[-2:]):
            QMessageBox.critical(
                self, ui_language.tr("Firmware Compatibility Mismatch — Merge Blocked"),
                ui_language.tr('Donor compatibility family : ID{0}\nPartial compatibility family: ID{1}\n\nThese program/calibration families cannot be merged safely.', full_compat[-2:], part_compat[-2:]))
            self._log("Merge blocked — Firmware Compatibility ID mismatch.", "error")
            return

        # Inverse descramble, then keep the donor boot/program/cal family coherent.
        merged = MS41ECU.tune_into_full(full, partial)
        start = MS41ECU.CODING_FAMILY_FILE_ADDR
        try:
            merged = MS41ECU.graft_coding_family(
                merged, bytes(full[start:start + 3])
            )
        except ValueError as error:
            QMessageBox.critical(self, ui_language.tr("Invalid Donor Coding Family"), ui_language.operator_message(error))
            return

        hybrid_error = MS41ECU.check_hybrid(merged)
        if hybrid_error:
            QMessageBox.critical(
                self, ui_language.tr("Hybrid Result — Merge Blocked"),
                ui_language.tr('The prepared full ROM is internally inconsistent:\n\n{0}', hybrid_error))
            self._log(OperatorText('Merge blocked — {0}', hybrid_error), "error")
            return

        if self.chk_merge_fix.isChecked():
            try:
                merged, details = correct_verified_checksums(merged)
            except ValueError as error:
                QMessageBox.critical(self, ui_language.tr("Merged checksums could not be verified"), ui_language.operator_message(error))
                return
            for detail in details:
                self._log(detail)
            checksum_note = "Checksums corrected and verified."
        else:
            checksum_note = "Merge checksum correction is off."

        stem   = os.path.splitext(os.path.basename(full_path))[0]
        out, _ = QFileDialog.getSaveFileName(
            self, ui_language.tr("Save merged FULL ROM"), timestamped_bin_name(f"{stem}_merged"),
            ui_language.file_filters("Binary Files (*.bin);;All Files (*)")
        )
        if not out:
            return
        try:
            write_bin(out, merged)
        except OSError as error:
            QMessageBox.warning(self, ui_language.tr("File Not Saved"), ui_language.operator_message(error))
            return
        self._log(OperatorText('Merged partial into full → {0}. {1}', os.path.basename(out), checksum_note), "ok")
        QMessageBox.information(self, ui_language.tr("Merge Complete"),
            ui_language.tr('Saved merged full ROM:\n{0}\n\n{1}', os.path.basename(out), checksum_note))

    # ── Identity / EWS tab ───────────────────────────────────────────────
    def _build_identity_tab(self):
        tab = QWidget()
        lay = QVBoxLayout(tab)
        lay.setContentsMargins(12, 12, 12, 12)
        lay.setSpacing(12)

        # VIN editing is deliberately independent from EWS alignment. Nothing
        # read by this group can arm the EWS write button.
        vin_group = ui_language.caption(QGroupBox("VIN Editing"), "title")
        vin_group.setStyleSheet(_SECTION_GB)
        vin_lay = QVBoxLayout(vin_group)
        vin_lay.setContentsMargins(12, 8, 12, 8)
        vin_lay.setSpacing(8)
        read_row = ResponsiveRow()
        self.btn_id_read_flash_ecu = self._op_btn(
            "Read BOOT Identity", "#1e5080", self._on_identity_read_flash_ecu)
        self.btn_id_read_flash_ecu.setEnabled(False)
        ui_language.bind(self.btn_id_read_flash_ecu, "toolTip", "Requires Soft-BSL. Reads 16 KB on BOTTOM or the complete fused 64 KB SA7 sector "
            "on 29F400 TOP, with automatic baud fallback. A full 256 KB backup can be created "
            "first and reused without a second ECU read.")
        read_row.addWidget(self.btn_id_read_flash_ecu)
        self.lbl_identity_cache = ui_language.caption(QLabel("No BOOT identity data cached"))
        self.lbl_identity_cache.setWordWrap(True)
        self.lbl_identity_cache.setStyleSheet("color:#aaa;")
        read_row.addWidget(self.lbl_identity_cache, 1)
        read_row.addStretch()
        vin_lay.addLayout(read_row)

        self.identity_data_group = id_group = ui_language.caption(QGroupBox("BOOT Identity Data"), "title")
        id_group.setStyleSheet(_SECTION_GB)
        identity_layout = QVBoxLayout(id_group)
        identity_layout.setContentsMargins(12, 8, 12, 8)
        self.identity_splitter = _PanelSplitter("identity", Qt.Horizontal, [380, 480])
        identity_layout.addWidget(self.identity_splitter)
        identity_fields = QWidget()
        grid = QGridLayout(identity_fields)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(4)
        grid.setAlignment(Qt.AlignTop)
        self.identity_splitter.addWidget(identity_fields)
        grid.setColumnStretch(1, 1)
        self._id_labels = {}
        self._id_field_names = {}
        for row, (label, key) in enumerate([
                ("Source", "source"), ("Part #", "part"),
                ("DME Serial", "serial"), ("ISN (display only)", "isn"),
                ("VIN", "vin")]):
            lk = ui_language.caption(QLabel(f"{label}:"))
            lk.setStyleSheet("font-weight:bold; color:#aaa;")
            lv = QLabel("—")
            lv.setStyleSheet("color:#e0e0e0;")
            lv.setFont(monospace_font(self))
            lv.setWordWrap(True)
            lv.setMinimumHeight(lv.fontMetrics().height())
            grid.addWidget(lk, row, 0)
            grid.addWidget(lv, row, 1)
            self._id_labels[key] = lv
            self._id_field_names[key] = lk
        self.identity_strings_label = strings_label = ui_language.caption(QLabel("Boot strings:"))
        strings_label.setStyleSheet("font-weight:bold; color:#aaa;")
        self.id_boot_strings = _CompactTextEdit()
        self.id_boot_strings.setReadOnly(True)
        self.id_boot_strings.setFont(monospace_font(self))
        self.id_boot_strings.setStyleSheet(
            "background:#1a1a1a; color:#aaa; border:1px solid #444; padding:2px;")
        strings_panel = QWidget()
        strings_layout = QVBoxLayout(strings_panel)
        strings_layout.setContentsMargins(8, 0, 0, 0)
        strings_layout.setSpacing(4)
        strings_layout.addWidget(strings_label)
        strings_layout.addWidget(self.id_boot_strings, 1)
        self.identity_splitter.addWidget(strings_panel)
        self.identity_splitter.setStretchFactor(0, 0)
        self.identity_splitter.setStretchFactor(1, 1)
        vin_lay.addWidget(id_group, 1)

        edit_row = ResponsiveRow()
        self.id_vin_current = ConfigLineEdit()
        self.id_vin_current.setReadOnly(True)
        ui_language.bind(self.id_vin_current, "placeholderText", "Read BOOT Identity first")
        self.id_vin_current.setFont(monospace_font(self))
        self.id_vin_custom = ConfigLineEdit()
        ui_language.bind(self.id_vin_custom, "placeholderText", "17-character VIN")
        self.id_vin_custom.setMaxLength(17)
        self.id_vin_custom.setFont(monospace_font(self))
        self.id_vin_custom.textChanged.connect(self._update_identity_write_state)
        for title, editor in (("Current VIN:", self.id_vin_current), ("New VIN:", self.id_vin_custom)):
            field = QWidget()
            field_layout = QVBoxLayout(field)
            field_layout.setContentsMargins(0, 0, 0, 0)
            field_layout.setSpacing(4)
            label = ui_language.caption(QLabel(title))
            label.setBuddy(editor)
            field_layout.addWidget(label)
            field_layout.addWidget(editor)
            editor.setMinimumWidth(editor.fontMetrics().horizontalAdvance("W" * 17) + 16)
            edit_row.addWidget(field, 1)
        self.btn_id_vin_apply = self._op_btn(
            "Write VIN to ECU", "#7a2d2d", self._on_identity_vin_apply)
        self.btn_id_vin_apply.setEnabled(False)
        edit_row.addWidget(self.btn_id_vin_apply, alignment=Qt.AlignBottom)
        edit_row.addStretch()
        vin_edit_status = QVBoxLayout()
        vin_edit_status.setSpacing(4)
        vin_edit_status.addLayout(edit_row)
        self.lbl_vin_validation = ui_language.caption(QLabel("Read BOOT Identity to begin."))
        self.lbl_vin_validation.setWordWrap(True)
        self.lbl_vin_validation.setStyleSheet("color:#aaa;")
        vin_edit_status.addWidget(self.lbl_vin_validation)
        vin_lay.addLayout(vin_edit_status)
        self.vin_ews_splitter = _PanelSplitter("vin-ews", Qt.Vertical, [250, 170])
        self.vin_ews_splitter.addWidget(vin_group)
        lay.addWidget(self.vin_ews_splitter, 1)

        # EWS alignment owns its own fresh live ISN state.
        self.ews_group = ews_group = ui_language.caption(QGroupBox("EWS2 Alignment"), "title")
        ews_group.setStyleSheet(_SECTION_GB)
        ews_lay = QVBoxLayout(ews_group)
        ews_lay.setContentsMargins(12, 8, 12, 8)
        ews_lay.setSpacing(8)
        ews_note = ui_language.caption(QLabel("Write the DME's 4-digit ISN to the immobilizer, module 0x44."))
        ews_note.setWordWrap(True)
        ews_note.setStyleSheet("color:#aaa;")
        ews_read_help = QVBoxLayout()
        ews_read_help.setSpacing(4)
        ews_read_help.addWidget(ews_note)
        ews_read_row = ResponsiveRow()
        self.btn_id_read_ecu = self._op_btn(
            "Read ISN", "#2a5d3a", self._on_identity_read_ecu)
        self.btn_id_read_ecu.setEnabled(False)
        ui_language.bind(self.btn_id_read_ecu, "toolTip", "Read only the authoritative four-digit DME ISN. This fresh live value is the "
            "only source allowed to arm Send to EWS.")
        ews_read_row.addWidget(self.btn_id_read_ecu)
        self.ews_isn_label = ui_language.caption(QLabel("DME ISN:"))
        ews_read_row.addWidget(self.ews_isn_label)
        self.id_ews_isn = QLineEdit()
        self.id_ews_isn.setReadOnly(True)
        ui_language.bind(self.id_ews_isn, "placeholderText", "Not read")
        self.id_ews_isn.setAlignment(Qt.AlignCenter)
        isn_font = monospace_font(self)
        isn_font.setBold(True)
        self.id_ews_isn.setFont(isn_font)
        self.id_ews_isn.setMinimumWidth(self.id_ews_isn.fontMetrics().horizontalAdvance("Not read") + 24)
        self.id_ews_isn.setStyleSheet(
            "background:#1a1a1a; color:#7ec8e3; border:1px solid #444; padding:3px;")
        ews_read_row.addWidget(self.id_ews_isn)
        ews_read_help.addLayout(ews_read_row)
        ews_lay.addLayout(ews_read_help)
        ews_log = QVBoxLayout()
        ews_log.setSpacing(4)
        ews_log.addWidget(ui_language.caption(QLabel("EWS Alignment log:")))
        self.id_ews_frames = _CompactTextEdit()
        self.id_ews_frames.setReadOnly(True)
        self.id_ews_frames.setFont(monospace_font(self))
        self.id_ews_frames.setStyleSheet("background:#1a1a1a; color:#aaa; border:1px solid #444; padding:2px;")
        self.id_ews_frames.setMinimumHeight(2 * self.id_ews_frames.fontMetrics().lineSpacing() + 8)
        self.id_ews_frames.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Ignored)
        self.id_ews_frames.setPlainText("Read ISN from the connected DME to begin.")
        ews_log.addWidget(self.id_ews_frames, 1)
        ews_lay.addLayout(ews_log, 1)
        self.btn_ews_send = self._op_btn("Send to EWS (0x44)…", "#7a2d2d", self._on_ews_send)
        self.btn_ews_send.setEnabled(False)
        ews_read_row.addWidget(self.btn_ews_send)
        self.btn_virginize = self._op_btn(
            "Virginize ECU…", "#7a2d2d", self._ms42_ms43_virginize)
        self.btn_virginize.setEnabled(False)
        self.btn_virginize.setVisible(False)
        ui_language.bind(self.btn_virginize, "toolTip", "Reset MS42/MS43 ISN and pairing data, with optional VIN and programming history erasure. "
            "EWS alignment is not performed.")
        ews_read_row.addWidget(self.btn_virginize)
        ews_read_row.addStretch()
        self.vin_ews_splitter.addWidget(ews_group)
        self.vin_ews_splitter.setStretchFactor(1, 1)
        ui_language.tab(self.tabs, tab, "  VIN / EWS  ")

    def _show_identity(self, data, source):
        """Show identity and retain the complete erase sector needed for this bank.

        This never populates the independent EWS alignment state.
        """
        data = bytes(data)
        half = getattr(self, "_ecu_softbsl_marker", None)
        if len(data) == identity.FULL_ROM_SIZE:
            boot_data = data[
                identity.BOOT_DATA_OFF:identity.BOOT_DATA_OFF + identity.BOOT_DATA_SIZE]
            if half == "T":
                sector_off = identity.TOP_IDENTITY_SECTOR_OFF
                sector_data = data[sector_off:sector_off + identity.TOP_IDENTITY_SECTOR_SIZE]
            else:
                sector_off = identity.IDENTITY_SECTOR_OFF
                sector_data = data[sector_off:sector_off + identity.IDENTITY_SECTOR_SIZE]
        elif len(data) == identity.TOP_IDENTITY_SECTOR_SIZE and half == "T":
            sector_off = identity.TOP_IDENTITY_SECTOR_OFF
            sector_data = data
            boot_data = data[
                identity.BOOT_DATA_OFF:identity.BOOT_DATA_OFF + identity.BOOT_DATA_SIZE]
        elif len(data) == identity.BOOT_DATA_SIZE:
            boot_data = data
            sector_off = identity.IDENTITY_SECTOR_OFF
            sector_data = data[:identity.IDENTITY_SECTOR_SIZE]
        else:
            raise ValueError(
                f"identity data must be {identity.BOOT_DATA_SIZE}, "
                f"{identity.TOP_IDENTITY_SECTOR_SIZE}, or {identity.FULL_ROM_SIZE} bytes, "
                f"got {len(data)}")
        self._cache_boot_identity(boot_data, source, sector_data, sector_off)

    def _identity_connection_key(self, serial=None):
        """Fingerprint the live ECU/bank that is allowed to own cached critical data."""
        if ((self._ds2 is None and not self._calguard_boot_session_active())
                or not self._connection_port):
            return None
        if not serial:
            try:
                source = getattr(self, "_ecu_identity_source", None)
                serial = identity.decode_identity(source).serial if source else None
            except Exception:
                serial = None
        return (
            self._connection_port,
            self._ecu_id or "",
            serial or "",
            getattr(self, "_ecu_softbsl_marker", None) or "",
            bytes(getattr(self, "_ecu_chip_sig", b"") or b""),
        )

    def _cache_boot_identity(self, boot_data, source, sector_data, sector_off):
        boot_data = bytes(boot_data)
        sector_data = bytes(sector_data)
        info = identity.decode_boot_identity(boot_data)
        if info.serial and not getattr(self, "_ecu_identity_source", None):
            # Connection setup normally captured this already. If that sparse
            # read failed, the freshly-read BOOT window is an equally authoritative
            # source and keeps the ownership fingerprint stable.
            self._ecu_identity_source = bytes(identity.boot_data_image(boot_data))
        self._identity_boot_data = boot_data
        self._identity_sector_data = sector_data
        self._identity_sector_off = int(sector_off)
        self._identity_cache_key = self._identity_connection_key(info.serial)
        self._identity_cache_time = datetime.datetime.now()
        self._id_labels["source"].setText(source)
        self._id_labels["part"].setText(info.part or "—")
        self._id_labels["serial"].setText(info.serial or "—")
        self._id_labels["isn"].setText(info.isn4 or "—")
        self._id_labels["vin"].setText(info.vin or "—")
        self.id_vin_current.setText(info.vin or "")
        self.id_vin_custom.clear()
        strings = identity.boot_strings(boot_data)
        self.id_boot_strings.setPlainText(
            "\n".join(f"0x{offset:05X}: {text}" for offset, text in strings)
            if strings else "No conservative printable strings found.")
        stamp = self._identity_cache_time.strftime("%H:%M:%S")
        ui_language.bind(self.lbl_identity_cache, "text", 'Cached from current ECU • {0} KB erase sector • {1}', len(sector_data) // 1024, stamp)
        self.lbl_identity_cache.setStyleSheet("color:#9ece6a; padding-left:8px;")
        if info.notes:
            self._log("BOOT identity layout notes: " + "; ".join(info.notes), "warn")
        self._update_identity_write_state()

    def _clear_identity_tab_state(self):
        self._ms42_ms43_vin_info = None
        self._identity_boot_data = None
        self._identity_sector_data = None
        self._identity_sector_off = None
        for label in getattr(self, "_id_labels", {}).values():
            label.setText("—")
        self.id_boot_strings.clear()
        self.id_vin_current.clear()
        self.id_vin_custom.clear()
        ui_language.bind(self.lbl_identity_cache, "text", "No BOOT identity data cached")
        self.lbl_identity_cache.setStyleSheet("color:#aaa; padding-left:8px;")
        ui_language.bind(self.lbl_vin_validation, "text", "Read BOOT Identity to begin.")
        self.lbl_vin_validation.setStyleSheet("color:#aaa;")
        self.btn_id_vin_apply.setEnabled(False)
        self.id_ews_isn.clear()
        self.id_ews_frames.setPlainText("Read ISN from the connected DME to begin.")
        self.btn_ews_send.setEnabled(False)

    def _update_identity_write_state(self, *_args):
        if self._is_ms42_ms43():
            return self._ms42_ms43_update_vin()
        if not hasattr(self, "btn_id_vin_apply"):
            return
        enabled = False
        message = "Read BOOT Identity to begin."
        colour = "#aaa"
        current_key = self._identity_connection_key()
        if not self._identity_boot_data:
            pass
        elif not self._identity_sector_data or self._identity_sector_off is None:
            message = "The complete identity erase sector is not cached. Read BOOT Identity again."
            colour = "#f47171"
        elif not self._identity_cache_key or self._identity_cache_key != current_key:
            message = "Cached BOOT data does not belong to the current ECU connection. Read it again."
            colour = "#f47171"
        else:
            candidate = self.id_vin_custom.text().strip().upper()
            current = self.id_vin_current.text().strip().upper()
            try:
                identity.encode_vin(candidate)
                valid = True
            except ValueError:
                valid = False
            if not candidate:
                message = "Enter the new 17-character VIN."
            elif not valid:
                message = "VIN must contain 17 valid VIN characters (I, O and Q are not allowed)."
                colour = "#e8c46a"
            elif candidate == current:
                message = "The new VIN matches the current VIN; nothing will be written."
            elif (getattr(self, "_ecu_softbsl_marker", None) == "T"
                  and self._fast_chip_family() != "amd"):
                message = "TOP VIN writes require the AMD/29F400 64 KB SA7 geometry."
                colour = "#f47171"
            elif self._fast_chip_family() not in ("amd", "intel"):
                message = "Flash-chip family is unknown; a sector write cannot be armed safely."
                colour = "#f47171"
            elif not self._fast_read_available():
                message = "Writing VIN requires the Soft-BSL loader and an active FTDI D2XX connection."
                colour = "#e8c46a"
            elif self._task_busy:
                message = "Another ECU operation is in progress."
            else:
                enabled = True
                if getattr(self, "_ecu_softbsl_marker", None) == "T":
                    message = "Ready: the cached 64 KB fused TOP SA7 sector will be rewritten and verified."
                else:
                    message = "Ready: only the cached 8 KB BOTTOM SA1 sector will be rewritten and verified."
                colour = "#9ece6a"
        self.btn_id_vin_apply.setEnabled(enabled)
        self.lbl_vin_validation.setText(message)
        self.lbl_vin_validation.setStyleSheet(f"color:{colour};")
        self._apply_transmission_recovery_quarantine()

    def _set_isn(self, isn4, connection_key=None):
        """Set only the fresh live EWS ISN state; BOOT data never calls this."""
        if isn4 and isn4.isdigit() and len(isn4) == 4:
            self._identity_isn = isn4
            self._identity_isn_key = connection_key or self._identity_connection_key()
            self.id_ews_isn.setText(isn4)
            self.id_ews_frames.setPlainText(
                "ISN read from DME. Ready to send the validated EWS2 encoding to EWS.")
            self.btn_ews_send.setEnabled(
                self._ds2 is not None
                and self._identity_isn_key == self._identity_connection_key())
        else:
            self._identity_isn = None
            self._identity_isn_key = None
            self.id_ews_isn.clear()
            self.id_ews_frames.setPlainText("Read ISN from the connected DME to begin.")
            self.btn_ews_send.setEnabled(False)
        self._apply_transmission_recovery_quarantine()

    def _ask_identity_backup_choice(self):
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Question)
        ui_language.bind(box, "windowTitle", "Create a Full FLASH Backup?")
        ui_language.bind(box, "text", "Before reading the BOOT identity data, would you like to create a complete "
            "256 KB FLASH backup?")
        box.setInformativeText(ui_language.tr(
            "A full backup is recommended and will be saved in Bins. If you continue without "
            "one, Soft-BSL reads only the identity data needed for this bank: 16 KB on BOTTOM "
            "or the complete 64 KB fused SA7 erase sector on 29F400 TOP.\n\n"
            "Keep ignition ON and the engine stopped. The RAM read suspends normal ECU "
            "operation and restarts the ECU when it finishes."))
        backup_btn = box.addButton(ui_language.tr("Create Full Backup"), QMessageBox.AcceptRole)
        continue_btn = box.addButton(ui_language.tr("Continue Without Full Backup"), QMessageBox.ActionRole)
        cancel_btn = box.addButton(QMessageBox.Cancel)
        box.setDefaultButton(backup_btn)
        box.exec_()
        clicked = box.clickedButton()
        if clicked is backup_btn:
            return "backup"
        if clicked is continue_btn:
            return "partial"
        if clicked is cancel_btn:
            return None
        return None

    def _on_identity_read_flash_ecu(self):
        """Read/cache BOOT identity data, optionally creating one full backup first."""
        if self._is_ms42_ms43():
            return self._ms42_ms43_read_vin()
        if not self._ds2:
            QMessageBox.warning(self, ui_language.tr("Not Connected"), ui_language.tr("Connect to the ECU first."))
            return
        if not self._fast_read_available():
            QMessageBox.critical(
                self, ui_language.tr("Soft-BSL Required"),
                ui_language.tr("BOOT identity access requires an installed Soft-BSL loader and an active FTDI "
                "D2XX connection. DS2 is not used for this VIN workflow."))
            return

        cached_full = self._current_full_read_for_connection()
        if cached_full is not None:
            self._show_identity(cached_full, "current-session full ECU read")
            self._log(
                "BOOT identity reused from the current connection's full ECU read; "
                "no additional ECU read was needed.", "ok")
            return

        choice = self._ask_identity_backup_choice()
        if choice is None:
            return
        route = self._auto_transfer_route()
        entry_mode = self._softbsl_entry_mode()

        if (choice != "backup" or route == "softbsl") and not self._confirm_ms41_restart(
                entry_mode if choice == "backup" else "auto"):
            return

        def task(log_fn, progress_fn):
            half = getattr(self, "_ecu_softbsl_marker", None)
            chip_family = self._fast_chip_family()
            if choice == "backup":
                log_fn("Reading the complete 256 KB FLASH backup before VIN editing…")
                data = bytes(self._read_image_auto("full", log_fn, progress_fn,
                                                   route=route, entry_mode=entry_mode))
                if len(data) != identity.FULL_ROM_SIZE:
                    raise ValueError(
                        f"full FLASH read returned {len(data):,} bytes; expected "
                        f"{identity.FULL_ROM_SIZE:,}")
                ok, details = verify_checksum(bytearray(data))
                for detail in details:
                    log_fn(detail)
                if not ok:
                    log_fn("Full backup read completed, but one or more ROM checksums are invalid.", "warn")
                return "backup", data

            expected = (identity.TOP_IDENTITY_SECTOR_SIZE
                        if half == "T" else identity.BOOT_DATA_SIZE)
            label = ("complete 64 KB fused TOP SA7 sector"
                     if half == "T" else "16 KB BOOT identity window")
            log_fn(
                OperatorText('Fast (Soft-BSL) read - {0}, high baud with automatic fallback.', label), "ok")
            data = self._run_via_softbsl(
                lambda port, pf, lf: softbsl_service.read_identity_data(
                    port, "high", pf, lf, chip_family=chip_family, half=half),
                log_fn, progress_fn)
            if len(data) != expected:
                raise ValueError(
                    f"BOOT identity read returned {len(data):,} bytes; expected {expected:,}")
            return "partial", bytes(data)

        def on_done(result):
            mode, data = result
            if mode == "backup":
                try:
                    entry = self._record_full_ecu_read(
                        data, source="ECU read (VIN editor)")
                except Exception as error:
                    self._log(OperatorText('VIN-editor full backup archive failed: {0}', error), "error")
                    QMessageBox.critical(
                        self, ui_language.tr("Full Backup Could Not Be Saved"),
                        ui_language.tr('The complete FLASH was read, but it could not be persisted in Bins:\n{0}\n\nBOOT identity loading was cancelled so the operation is not presented as backed up. Retry and choose whether to continue without one.', error))
                    return
                self._show_identity(data, entry.filename)
                self._log(
                    OperatorText('Full FLASH backup archived as {0}; BOOT identity borrowed from it.', entry.filename),
                    "ok")
                QMessageBox.information(
                    self, ui_language.tr("Full Backup and BOOT Read Complete"),
                    ui_language.tr('The complete 256 KB FLASH was archived in Bins as:\n{0}\n\nBOOT identity data was loaded from that backup without a second ECU read.', entry.filename))
            else:
                self._show_identity(data, "live ECU • cached only")
                self._log(
                    "BOOT identity/descriptor window cached for VIN editing; no catalogue backup was created.",
                    "ok")

        self._run_task(task, on_success=on_done)

    def _on_identity_read_ecu(self):
        if self._is_ms42_ms43():
            return self._ms42_ms43_ews()
        if not self._ds2:
            QMessageBox.warning(self, ui_language.tr("Not Connected"), ui_language.tr("Connect to the ECU first."))
            return
        connection_key = self._identity_connection_key()

        def task(log_fn, progress_fn):
            log_fn("Reading the authoritative four-digit DME ISN for EWS alignment…")
            return self._ds2.read_isn()

        def on_done(isn):
            self._set_isn(isn, connection_key)
            self._log(OperatorText('EWS workflow: fresh DME ISN {0} read for the current connection.', isn), "ok")

        self._run_task(task, on_success=on_done)

    def _on_identity_vin_apply(self):
        if self._is_ms42_ms43():
            return self._ms42_ms43_write_vin()
        if not self._identity_boot_data or not self._ds2:
            return
        cache_key = self._identity_cache_key
        if not cache_key or cache_key != self._identity_connection_key():
            QMessageBox.critical(
                self, ui_language.tr("BOOT Cache Does Not Match"),
                ui_language.tr("The cached BOOT data does not belong to the current ECU connection. "
                "Read BOOT Identity again before writing."))
            self._update_identity_write_state()
            return
        half = getattr(self, "_ecu_softbsl_marker", None)
        chip_family = self._fast_chip_family()
        if chip_family not in ("amd", "intel") or not self._fast_read_available():
            QMessageBox.critical(
                self, ui_language.tr("Safe Sector Writer Unavailable"),
                ui_language.tr("Writing VIN requires a detected AMD/Intel flash family, the installed Soft-BSL "
                "loader, and an active FTDI D2XX connection. Plain DS2 cannot erase this sector."))
            return
        if half == "T" and chip_family != "amd":
            QMessageBox.critical(
                self, ui_language.tr("TOP Geometry Mismatch"),
                ui_language.tr("The TOP-bank VIN workflow requires AMD/29F400 coarse 64 KB SA7 geometry."))
            return

        new_vin = self.id_vin_custom.text().strip().upper()
        current_vin = self.id_vin_current.text().strip().upper()
        try:
            target_boot = bytes(identity.set_boot_vin(self._identity_boot_data, new_vin))
        except ValueError as error:
            QMessageBox.warning(self, ui_language.tr("Invalid VIN"), ui_language.operator_message(error))
            return
        if new_vin == current_vin:
            return

        original_sector = bytes(self._identity_sector_data or b"")
        sector_off = self._identity_sector_off
        expected_sector_size = (identity.TOP_IDENTITY_SECTOR_SIZE
                                if half == "T" else identity.IDENTITY_SECTOR_SIZE)
        expected_sector_off = (identity.TOP_IDENTITY_SECTOR_OFF
                               if half == "T" else identity.IDENTITY_SECTOR_OFF)
        if len(original_sector) != expected_sector_size or sector_off != expected_sector_off:
            QMessageBox.critical(
                self, ui_language.tr("Incomplete BOOT Cache"),
                ui_language.tr("The cached erase sector does not match the active bank geometry. "
                "Read BOOT Identity again before writing."))
            return
        target_sector = bytearray(original_sector)
        boot_rel = identity.VIN_OFF - identity.BOOT_DATA_OFF
        vin_lo = identity.VIN_OFF - sector_off
        vin_hi = vin_lo + identity.VIN_LEN
        target_sector[vin_lo:vin_hi] = target_boot[boot_rel:boot_rel + identity.VIN_LEN]
        target_sector = bytes(target_sector)
        changed = [index for index, (old, new) in enumerate(zip(original_sector, target_sector))
                   if old != new]
        if not changed or any(index < vin_lo or index >= vin_hi for index in changed):
            QMessageBox.critical(
                self, ui_language.tr("VIN Write Construction Blocked"),
                ui_language.tr("The proposed sector image contains an unexpected change outside the packed VIN field. "
                "Nothing was written."))
            return

        hardware_note = (
            "\n\nIntel 28F200: this erase/program operation requires the correct Intel agent "
            "and the ECU's 12 V programming conditions."
            if chip_family == "intel" else "")
        sector_label = "64 KB fused TOP SA7" if half == "T" else "8 KB BOTTOM SA1"
        recovery_route = (
            "Switch to the intact BOTTOM bank and recover over Soft-BSL."
            if half == "T" else
            "Recover over Soft-BSL if the loader remains reachable; hardware BSL is the backstop.")
        battery_notice = self._prewrite_battery_notice()
        accepted = typed_confirmation(
            self, ui_language.tr("BRICK-CLASS — Write VIN"),
            ui_language.tr('Current VIN: {0}\nNew VIN:     {1}\n\nFlash cannot update only 13 bytes. This operation will erase and rewrite the complete {2} erase sector, preserving every cached byte except the VIN.\n\nImmediately before erase, the tool will reread the live sector, require an exact cache match, save a {3} KB recovery snapshot, and verify the complete sector afterward.\n\nLoss of ECU power or communication can leave this bank unbootable. {4}{5}\n\n{6}\n\nType  WRITE VIN  to proceed:', current_vin or '<not programmed>', new_vin, sector_label, expected_sector_size // 1024, recovery_route, hardware_note, battery_notice),
            "WRITE VIN")
        if not accepted:
            self._log("VIN write cancelled at the brick-class confirmation.", "warn")
            return

        if not self._confirm_ms41_restart("auto"):
            return
        self._last_identity_recovery_path = None
        self._invalidate_current_full_read("VIN write started")
        if self.chk_xbank_preserve_identity.isChecked():
            self._reset_crossbank_source()

        def task(log_fn, progress_fn):
            log_fn(
                OperatorText('Preflight: rereading the live {0} KB identity erase sector through Soft-BSL before any erase…', expected_sector_size // 1024))
            live_sector = self._run_via_softbsl(
                lambda port, pf, lf: softbsl_service.read_identity_sector(
                    port, "high", pf, lf, chip_family=chip_family, half=half),
                log_fn, progress_fn)
            if bytes(live_sector) != original_sector:
                mismatches = [i for i, (cached, live) in enumerate(zip(original_sector, live_sector))
                              if cached != live]
                first = mismatches[0] if mismatches else 0
                raise RuntimeError(
                    f"live identity sector no longer matches the cache "
                    f"(first difference at file 0x{sector_off + first:05X}); "
                    "nothing was erased. Read BOOT Identity again.")

            os.makedirs(IDENTITY_RECOVERY_DIR, exist_ok=True)
            timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S_%f")
            ecu_name = "".join(ch for ch in (self._ecu_id or "ecu") if ch.isalnum()) or "ecu"
            sector_tag = "sa7_top" if half == "T" else "sa1_bottom"
            recovery_path = os.path.join(
                IDENTITY_RECOVERY_DIR, f"ms41_{ecu_name}_{sector_tag}_pre_vin_{timestamp}.bin")
            with open(recovery_path, "wb") as recovery_file:
                recovery_file.write(live_sector)
                recovery_file.flush()
                os.fsync(recovery_file.fileno())
            self._last_identity_recovery_path = recovery_path
            log_fn(
                OperatorText('Pre-erase {0} KB recovery snapshot persisted: {1}', expected_sector_size // 1024, recovery_path), "ok")

            log_fn(
                OperatorText('Starting {0} VIN write ({1} packed-VIN byte(s) differ; {2} KB erase sector preserved/rebuilt).', sector_label, len(changed), expected_sector_size // 1024), "warn")
            self._run_via_softbsl(
                lambda port, pf, lf: softbsl_service.write_identity_sector(
                    port, target_sector, self._softbsl_prompt, lf,
                    baud="high", progress_cb=pf, chip_family=chip_family, half=half),
                log_fn, progress_fn)
            log_fn(
                OperatorText('Independent verify: rereading every byte of the {0} KB identity sector through Soft-BSL…', expected_sector_size // 1024))
            readback = self._run_via_softbsl(
                lambda port, pf, lf: softbsl_service.read_identity_sector(
                    port, "high", pf, lf, chip_family=chip_family, half=half),
                log_fn, progress_fn)
            if bytes(readback) != target_sector:
                mismatches = [i for i, (wanted, got) in enumerate(zip(target_sector, readback))
                              if wanted != got]
                first = mismatches[0] if mismatches else 0
                raise RuntimeError(
                    f"full-sector verification mismatch at file "
                    f"0x{sector_off + first:05X}; do not rely on the ECU until "
                    f"the sector is recovered, and retain recovery snapshot {recovery_path}")
            decoded = identity.decode_boot_identity(target_boot)
            if decoded.vin != new_vin:
                raise RuntimeError(
                    f"sector bytes verified, but VIN decoded as {decoded.vin!r} instead of {new_vin!r}")
            log_fn(
                OperatorText('Complete {0} KB read-back verification passed; the new VIN decodes correctly.', expected_sector_size // 1024), "ok")
            return target_boot, target_sector, recovery_path

        def on_done(result):
            written_boot, written_sector, recovery_path = result
            self._ecu_vin = new_vin
            if "VIN" in self._info_labels:
                self._info_labels["VIN"].setText(new_vin)
            try:
                source = getattr(self, "_ecu_identity_source", None)
                if source and len(source) >= identity.VIN_OFF + identity.VIN_LEN:
                    self._ecu_identity_source = bytes(identity.set_vin(source, new_vin))
                else:
                    self._ecu_identity_source = bytes(identity.boot_data_image(written_boot))
            except Exception:
                pass
            self._show_identity(
                written_sector if half == "T" else written_boot,
                "live ECU • verified after VIN write")
            self._log(OperatorText('VIN write completed and verified: {0} → {1}', current_vin or 'blank', new_vin), "ok")
            QMessageBox.information(
                self, ui_language.tr("VIN Write Complete"),
                ui_language.tr('VIN written and independently verified:\n\n{0}\n\nThe complete {1} KB sector matched byte-for-byte.\nRecovery snapshot retained at:\n{2}', new_vin, expected_sector_size // 1024, recovery_path))

        def on_failure(error_msg):
            snapshot = getattr(self, "_last_identity_recovery_path", None)
            extra = f"\n\nRecovery snapshot:\n{snapshot}" if snapshot else ""
            self._log(OperatorText('VIN sector write failed: {0}', error_msg), "error")
            if self._offer_active_flash_recovery(
                    f"The identity-sector write failed after erase began:\n{error_msg}{extra}"):
                return
            QMessageBox.critical(
                self, ui_language.tr("VIN Write Failed"),
                ui_language.tr('{0}{1}\n\nReview the operation log. If erase began, do not rely on the ECU until the identity sector has been recovered and verified.', error_msg, extra))

        self._run_state_changing_task(
            task, on_success=on_done, on_failure=on_failure)

    def _on_ews_send(self):
        if self._is_ms42_ms43():
            return self._ms42_ms43_ews(reset=True)
        isn = self._identity_isn
        connection_key = self._identity_connection_key()
        if not (self._ds2 and isn and isn.isdigit() and len(isn) == 4
                and self._identity_isn_key == connection_key):
            QMessageBox.warning(
                self, ui_language.tr("EWS Align"),
                ui_language.tr("Connect and use Read ISN for this ECU connection before sending to EWS."))
            self._set_isn(None)
            return
        f = identity.ews_frames(isn)
        ok = QMessageBox.warning(
            self, ui_language.tr("Write ISN to EWS?"),
            ui_language.tr('This writes the ISN to the EWS2 immobilizer (module 0x44) — a LIVE immobilizer change.\n\nDME ISN: {0}\nValidated EWS2 encoded value: 0x{1}\n\nThe DME ISN will be reread immediately before the write and must still match. Success is reported only after a checksum-valid EWS acknowledgement.\n\nAfter it succeeds, turn the ignition OFF for 15 seconds.\n\nProceed?', isn, f"{f['hex_value']:03X}"),
            QMessageBox.Yes | QMessageBox.Cancel, QMessageBox.Cancel)
        if ok != QMessageBox.Yes:
            return
        write_frame = f["write"]

        def task(log_fn, progress_fn):
            fresh_isn = self._ds2.read_isn()
            if fresh_isn != isn:
                raise RuntimeError(
                    f"DME ISN changed from {isn} to {fresh_isn}; EWS write blocked before transmission")
            log_fn(OperatorText('DME ISN recheck passed: {0}', fresh_isn), "ok")
            log_fn(OperatorText('EWS write: {0}', write_frame.hex(' ').upper()))
            response = bytes(self._ds2.send_frame(write_frame, resp_addr=0x44))
            # the legacy utility's response parser removes the checksum and accepts
            # exactly three remaining bytes, i.e. a four-byte complete DS2 frame.
            if len(response) != 4:
                raise DS2Error(
                    f"unexpected EWS acknowledgement length {len(response)} "
                    f"(expected 4): {response.hex(' ').upper()}")
            return response

        def on_done(resp):
            encoded = f["hex_value"]
            self.id_ews_frames.setPlainText(
                f"DME ISN: {isn}\n"
                f"EWS encoded value: 0x{encoded:03X}\n"
                f"Validated acknowledgement: {bytes(resp).hex(' ').upper()}")
            self._log(OperatorText('EWS exact acknowledgement: {0}', bytes(resp).hex(' ').upper()), "ok")
            QMessageBox.information(
                self, ui_language.tr("EWS Aligned"),
                ui_language.tr("EWS returned the expected checksum-valid acknowledgement. "
                "Turn the ignition OFF for 15 seconds."))
            self._identity_isn = None
            self._identity_isn_key = None
            self.id_ews_isn.clear()
            self.btn_ews_send.setEnabled(False)

        def on_failure(error_msg):
            self._set_isn(None)
            self._log(OperatorText('EWS alignment failed: {0}', error_msg), "error")
            QMessageBox.critical(self, ui_language.tr("EWS Alignment Failed"), ui_language.tr(str(error_msg)))

        self._run_state_changing_task(
            task, on_success=on_done, on_failure=on_failure)

    # ── Soft-BSL tab ─────────────────────────────────────────────────────
    def _build_softbsl_tab(self):
        tab = QWidget()
        lay = QVBoxLayout(tab)
        lay.setContentsMargins(12, 12, 12, 12)
        lay.setSpacing(12)
        self._softbsl_prompt = _GuiPrompt(self)   # main-thread-owned blocking prompt
        self._bottom_switch_prompt = _GuiPrompt(self, require_continue=True)
        self._top_switch_prompt = _GuiPrompt(self, require_continue=True)
        self._softbsl_confirm = _GuiConfirm(self)
        guidance = QVBoxLayout()
        guidance.setSpacing(4)

        warn = ui_language.caption(QLabel("Keep ignition ON during Soft-BSL operations. Move the bank switch only when prompted."))
        warn.setWordWrap(True)
        warn.setStyleSheet("color:#e8c46a;")
        guidance.addWidget(warn)

        order = ui_language.caption(QLabel("Install once for normal Flash-tab reads and writes."))
        order.setWordWrap(True)
        order.setStyleSheet("color:#aaa; font-style:italic;")
        guidance.addWidget(order)

        self._d2xx_warn = QLabel()
        self._d2xx_warn.setWordWrap(True)
        guidance.addWidget(self._d2xx_warn)
        lay.addLayout(guidance)
        self._update_d2xx_warning()

        # ── ① install soft-BSL loader (one-click, in-process service) ──
        inst = ui_language.caption(QGroupBox("①  Install Soft-BSL"), "title")
        inst.setStyleSheet(_SECTION_GB)
        ig = QVBoxLayout(inst)
        ig.setContentsMargins(12, 12, 12, 12)
        ig.setSpacing(8)
        install_help = QVBoxLayout()
        install_help.setSpacing(4)
        sequence = ui_language.caption(QLabel("Prepare image → one ignition cycle → write → verify"))
        sequence.setWordWrap(True)
        sequence.setStyleSheet("color:#aaa;")
        install_help.addWidget(sequence)
        inst_help = ui_language.caption(QLabel(
            "Uses an ECU read or base .bin (skips the full read); cycle ignition once when prompted. Identity/AIF can be preserved.\n"
            "Calibration is preserved only for matching, consistent MS41 versions. Conversion replaces it and requires explicit full-write approval."))
        inst_help.setWordWrap(True)
        inst_help.setStyleSheet("color:#aaa;")
        install_help.addWidget(inst_help)
        ig.addLayout(install_help)
        r3 = ResponsiveRow()
        self.chk_install_calguard = ui_language.caption(WrapCheckBox("Add cal_guard no-brick version gate (recommended)"))
        self.chk_install_calguard.setChecked(True)
        r3.addWidget(self.chk_install_calguard)
        self.chk_install_force_base = ui_language.caption(WrapCheckBox("Use base .bin (skip ECU read)"))
        ui_language.bind(self.chk_install_force_base, "toolTip", "Choose a full, consistent MS41.0-MS41.3 ROM and use it directly as the patch base instead of "
            "reading 256 KB from the connected ECU. Intended for fresh/rebuild workflows.")
        r3.addWidget(self.chk_install_force_base)
        r3.addStretch()
        ig.addLayout(r3)
        r4 = ResponsiveRow()
        self.chk_install_preserve_identity = ui_language.caption(WrapCheckBox("Preserve ECU identity / AIF history"))
        self.chk_install_preserve_identity.setChecked(True)
        ui_language.bind(self.chk_install_preserve_identity, "toolTip", "When a base .bin is used, read the connected ECU's production identity and AIF "
            "programming history and graft them into the base before composing the install images.")
        r4.addWidget(self.chk_install_preserve_identity)
        self.chk_install_preserve_cal = ui_language.caption(WrapCheckBox("Preserve calibration (matching MS41 version)"))
        self.chk_install_preserve_cal.setChecked(True)
        self.chk_install_preserve_cal.setEnabled(False)
        ui_language.bind(self.chk_install_preserve_cal, "toolTip", "Available for an already-consistent MS41.0-MS41.3 ECU. Unchecking performs a full "
            "brick-class write and replaces the calibration from the selected/composed base.")
        r4.addWidget(self.chk_install_preserve_cal)
        self.btn_softbsl_install = self._op_btn("Install Soft-BSL…", "#7a2d2d", self._on_softbsl_install)
        self.btn_softbsl_install.setEnabled(False)
        r4.addWidget(self.btn_softbsl_install)
        r4.addStretch()
        ig.addLayout(r4)
        lay.addWidget(inst)

        # The connected bank determines the direction. Ordinary Flash writes stay on that bank.
        flash_gb = ui_language.caption(QGroupBox("②  Dual-bank 29F400"), "title")
        flash_gb.setStyleSheet(_SECTION_GB)
        fg_lay = QVBoxLayout(flash_gb)
        fg_lay.setContentsMargins(12, 12, 12, 12)
        fg_lay.setSpacing(8)
        note2 = ui_language.caption(QLabel("Connect to BOTTOM to write the TOP backup, or to Golden TOP to recover BOTTOM. "
                       "Choose a full MS41 file or read TOP. The destination includes its bootloader."))
        note2.setWordWrap(True)
        note2.setStyleSheet("color:#aaa;")
        fg_lay.addWidget(note2)

        opts = ResponsiveRow()
        self.chk_xbank_calguard = ui_language.caption(WrapCheckBox("Include CalGuard recovery protection (recommended)"))
        self.chk_xbank_calguard.setChecked(True)
        self.chk_xbank_calguard.stateChanged.connect(self._on_softbsl_xbank_options_changed)
        opts.addWidget(self.chk_xbank_calguard)
        self.chk_xbank_preserve_identity = ui_language.caption(WrapCheckBox("Preserve this ECU's identity"))
        self.chk_xbank_preserve_identity.setChecked(True)
        ui_language.bind(self.chk_xbank_preserve_identity, "toolTip", "Keep the connected ECU's identity and programming history when preparing a file. "
            "An image read from TOP already retains that bank's identity.")
        self.chk_xbank_preserve_identity.stateChanged.connect(self._on_softbsl_xbank_options_changed)
        opts.addWidget(self.chk_xbank_preserve_identity)
        opts.addStretch()
        fg_lay.addLayout(opts)

        top = ResponsiveRow()
        self.btn_softbsl_xbank_load = self._op_btn(
            "Load MS41 Base…", "#3d3d3d", self._on_softbsl_load)
        top.addWidget(self.btn_softbsl_xbank_load)
        self.btn_softbsl_xbank_read = self._op_btn(
            "Read TOP bank…", "#3d3d3d", self._on_softbsl_read_top_base)
        self.btn_softbsl_xbank_read.setEnabled(False)
        top.addWidget(self.btn_softbsl_xbank_read)
        top.addWidget(ui_language.caption(QLabel("Image bank:")))
        self._softbsl_marker_lbl = QLabel("—")
        self._softbsl_marker_lbl.setFont(monospace_font(self))
        top.addWidget(self._softbsl_marker_lbl)
        top.addStretch()
        fg_lay.addLayout(top)

        self._softbsl_preview = _CompactTextEdit()
        self._softbsl_preview.setReadOnly(True)
        self._softbsl_preview.setFont(monospace_font(self))
        self._softbsl_preview.setStyleSheet("background:#1a1a1a; color:#aaa; border:1px solid #444; padding:2px;")
        fg_lay.addWidget(self._softbsl_preview)

        btns = ResponsiveRow()
        self.btn_softbsl_xbank = self._op_btn("Write TOP backup bank…", "#7a2d2d", self._on_softbsl_cross_bank)
        self.btn_softbsl_xbank.setEnabled(False)
        btns.addWidget(self.btn_softbsl_xbank)
        self.btn_recover_bottom = self._op_btn("Recover BOTTOM bank…", "#7a2d2d", self._on_recover_bottom)
        self.btn_recover_bottom.setEnabled(False)
        btns.addWidget(self.btn_recover_bottom)
        self._fit_crossbank_buttons()
        btns.addStretch()
        fg_lay.addLayout(btns)
        lay.addWidget(flash_gb, 1)

        ui_language.tab(self.tabs, tab, "  Soft-BSL  ")

    def _fit_crossbank_buttons(self):
        for buttons in ((self.btn_softbsl_xbank, self.btn_recover_bottom),
                        (self.btn_softbsl_xbank_load, self.btn_softbsl_xbank_read)):
            width = max(button.sizeHint().width() for button in buttons)
            for button in buttons:
                button.setMinimumWidth(width)

    def _show_softbsl_image(self, data, source, compose_log=None, *,
                            expected_top_identity=None, expected_bottom_identity=None):
        """Show the destination before handing off the active session."""
        self._softbsl_image = bytes(data)
        self._expected_top_identity = expected_top_identity
        self._expected_bottom_identity = expected_bottom_identity
        m = softbsl_service.marker(self._softbsl_image)
        bank_name = {"T": "TOP — backup bank", "B": "BOTTOM — working bank"}.get(m, "Unknown")
        ui_language.bind(self._softbsl_marker_lbl, "text", bank_name)
        if compose_log:
            for line in compose_log:
                self._log(str(line), "debug")
        if m == "B":
            text = OperatorText(
                "Prepared image: {0}\nTarget: BOTTOM working bank\n{1}\n\n"
                "Keep the switch on TOP until prompted. Select LOWER to write and verify BOTTOM. "
                "Leave it on LOWER for restart. Golden TOP is preserved.",
                source, OperatorText(self._bottom_identity_notice()))
        else:
            text = OperatorText(
                "Prepared image: {0}\nTarget: TOP backup bank\nSize: {1} KB\n\n"
                "Start on BOTTOM. Select UPPER when prompted to write and verify TOP, "
                "including its bootloader. Return to LOWER when prompted.", source, len(data) // 1024)
        ui_language.bind(self._softbsl_preview, "plainText", text)
        self._update_softbsl_crossbank_button()

    def _bottom_identity_notice(self):
        if self._softbsl_xbank_base_origin == "top" or self.chk_xbank_preserve_identity.isChecked():
            return "Identity and programming history from Golden TOP."
        return "Identity and programming history from the selected file."

    def _reset_crossbank_source(self):
        """Forget image and identity evidence belonging to the previous bank or ECU."""
        self._softbsl_xbank_base = None
        self._softbsl_xbank_base_source = ""
        self._softbsl_xbank_base_origin = None
        self._softbsl_image = None
        self._expected_top_identity = None
        self._expected_bottom_identity = None
        self._softbsl_xbank_patch_ids = []
        self._softbsl_marker_lbl.setText("—")
        self._softbsl_preview.clear()
        self.btn_recover_bottom.setEnabled(False)
        self.btn_softbsl_xbank.setEnabled(False)

    def _update_softbsl_crossbank_button(self):
        """Only offer a write to the opposite bank."""
        from_top = self._ecu_softbsl_marker == "T"
        if from_top != self._recovering_bottom:
            self._recovering_bottom = from_top
            self._reset_crossbank_source()
            self.chk_xbank_preserve_identity.setChecked(not from_top)
            ui_language.bind(self.chk_xbank_preserve_identity, "text",
                             "Use Golden TOP identity for file" if from_top else "Preserve this ECU's identity")
        image = getattr(self, "_softbsl_image", None)
        marker = softbsl_service.marker(image) if image else None
        image_family = ecu_info.image_chip_family(image) if image else None
        valid_size = image is not None and len(image) == identity.FULL_ROM_SIZE
        connected = getattr(self, "_ds2", None) is not None
        idle = not getattr(self, "_task_busy", False)
        amd_driver = self._fast_chip_family() == "amd"
        bottom_loader = self._ecu_softbsl_marker == "B" and self._ecu_softbsl_hook_present
        enabled = (bottom_loader and valid_size and marker == "T" and image_family == "amd"
                   and amd_driver and connected and idle)
        self.btn_softbsl_xbank.setEnabled(enabled)
        can_recover = (from_top and self._ecu_softbsl_hook_present and connected and amd_driver and idle)
        self.btn_recover_bottom.setEnabled(can_recover and valid_size and marker == "B" and image_family == "amd")
        ui_language.bind(self.btn_recover_bottom, "toolTip",
                         "Use Golden TOP or a full BIN to restore BOTTOM." if can_recover else
                         "Connect to Golden TOP with Soft-BSL installed on a dual-bank 29F400.")

        if from_top:
            reason = "Connect to the working BOTTOM bank first."
        elif not valid_size:
            reason = "Load a complete 256 KB golden-TOP image first."
        elif marker != "T":
            reason = "Cross-bank requires a golden-TOP image with bank marker 'T'."
        elif image_family != "amd":
            reason = "The golden-TOP image must carry the AMD/JEDEC 29F flash driver."
        elif not amd_driver:
            reason = "Connect to the working bank with the AMD/JEDEC 29F driver family."
        elif not connected:
            reason = "Connect to the working BOTTOM bank; DS2 is released automatically."
        elif not bottom_loader:
            reason = "Connect to the working BOTTOM bank with Soft-BSL installed."
        elif not idle:
            reason = "Wait for the current operation to finish."
        else:
            reason = ("Writes the 29F400 TOP half from the intact BOTTOM bank; "
                      "requires the A17 switch and typed confirmation.")
        ui_language.bind(self.btn_softbsl_xbank, "toolTip", reason)

        can_read_top = connected and self._ecu_softbsl_marker == "B" and amd_driver and idle
        self.btn_softbsl_xbank_read.setEnabled(can_read_top or can_recover)
        ui_language.bind(self.btn_softbsl_xbank_read, "text", "Use Golden TOP" if from_top else "Read TOP bank…")
        self._fit_crossbank_buttons()
        self.btn_softbsl_xbank_load.setEnabled(idle)
        self.chk_xbank_calguard.setEnabled(idle)
        self.chk_xbank_preserve_identity.setEnabled(idle and self._softbsl_xbank_base_origin != "top")
        if from_top:
            read_reason = "Read the connected TOP bank to prepare the BOTTOM image."
        elif not connected:
            read_reason = "Connect to the working BOTTOM bank first."
        elif self._ecu_softbsl_marker != "B":
            read_reason = "The connected working bank must report the Soft-BSL B marker."
        elif not amd_driver:
            read_reason = "Cross-bank TOP access is only valid for the AMD-driver 29F400 layout."
        elif not idle:
            read_reason = "Wait for the current operation to finish."
        else:
            read_reason = "Enter the RAM agent from BOTTOM, flip A17, and CRC-read the full TOP base."
        ui_language.bind(self.btn_softbsl_xbank_read, "toolTip", read_reason)
        self._apply_transmission_recovery_quarantine()

    def _clear_softbsl_crossbank_target(self, message=""):
        self._softbsl_image = None
        self._expected_top_identity = None
        self._expected_bottom_identity = None
        self._softbsl_xbank_patch_ids = []
        self._softbsl_marker_lbl.setText("—")
        self._softbsl_preview.setPlainText(message)
        self._update_softbsl_crossbank_button()

    def _compose_softbsl_crossbank_base(self):
        """Compose the opposite bank using the reviewed file or full TOP read."""
        if self._softbsl_xbank_base is None:
            return False
        raw_base = bytes(self._softbsl_xbank_base)
        resolved = MS41ECU.resolve_version(raw_base)
        supported = _SOFTBSL_PATCH_VERSIONS
        if (len(raw_base) != identity.FULL_ROM_SIZE or resolved["hybrid"] or resolved["program"] not in supported
                or resolved["cal"] != resolved["program"]):
            self._clear_softbsl_crossbank_target(
                "Base rejected: a consistent MS41.0-MS41.3 image is required.")
            QMessageBox.warning(
                self, ui_language.tr("Invalid BOTTOM image" if self._recovering_bottom else "Golden TOP Base Rejected"),
                ui_language.tr('The base must be a complete, internally-consistent MS41.0-MS41.3 image.\n\nProgram: {0}\nCalibration: {1}\nHybrid: {2}', resolved['program'] or 'unknown', resolved['cal'] or 'unknown', resolved['hybrid'] or 'no'))
            return False

        base = raw_base
        expected_top_identity = raw_base if self._recovering_bottom else None
        expected_bottom_identity = None
        identity_note = "identity preserved from the TOP read"
        if self._softbsl_xbank_base_origin == "file":
            expected_top_identity = None
            if self.chk_xbank_preserve_identity.isChecked():
                source = self._ecu_identity_source
                if not source:
                    self._clear_softbsl_crossbank_target(
                        "Identity preservation requested, but no live ECU identity snapshot is available.")
                    QMessageBox.critical(
                        self, ui_language.tr("ECU Identity Unavailable"),
                        ui_language.tr("Read the identity from Golden TOP or clear the identity option to use the file."
                        if self._recovering_bottom else "Connect to the working BOTTOM bank and reload/recompose the file base so its "
                        "production identity and AIF history can be grafted, or explicitly uncheck identity preservation."))
                    return False
                base = identity.graft_identity(base, source)
                if self._recovering_bottom:
                    expected_top_identity = bytes(source)
                else:
                    expected_bottom_identity = bytes(source)
                info = identity.decode_identity(source)
                identity_note = (
                    f"grafted identity/AIF history (serial {info.serial or '—'} / VIN {info.vin or '—'})"
                )
            else:
                identity_note = "WARNING: file identity/AIF history retained"
        try:
            image, patch_ids, build_log = softbsl_install.compose_persistent_target(
                base, self.chk_xbank_calguard.isChecked(),
                marker="B" if self._recovering_bottom else "T", chip="29f400")
        except softbsl_install.SoftBSLInstallError as error:
            self._clear_softbsl_crossbank_target(f"Patch compose failed: {error}")
            QMessageBox.critical(self, ui_language.tr("Invalid BOTTOM image" if self._recovering_bottom else
                                                      "Golden TOP Compose Failed"), ui_language.operator_message(error))
            return False
        self._softbsl_xbank_patch_ids = list(patch_ids)
        log = [f"base: {self._softbsl_xbank_base_source}",
               f"target patches: {', '.join(patch_ids)}",
               identity_note,
               *build_log]
        self._show_softbsl_image(image, self._softbsl_xbank_base_source, log,
                                 expected_top_identity=expected_top_identity,
                                 expected_bottom_identity=expected_bottom_identity)
        return True

    def _set_softbsl_crossbank_base(self, data, source, origin):
        self._update_softbsl_crossbank_button()
        self._softbsl_xbank_base = bytes(data)
        self._softbsl_xbank_base_source = str(source)
        self._softbsl_xbank_base_origin = origin
        return self._compose_softbsl_crossbank_base()

    def _on_softbsl_xbank_options_changed(self, _state=None):
        if self._softbsl_xbank_base is not None:
            self._compose_softbsl_crossbank_base()

    def _on_softbsl_load(self):
        path, _ = QFileDialog.getOpenFileName(
            self, ui_language.tr("Choose a full MS41 image for BOTTOM" if self._recovering_bottom else
                                 "Load full MS41.0-MS41.3 base for golden TOP"), "", ui_language.file_filters("Binary (*.bin);;All Files (*)"))
        if not path:
            return
        try:
            with open(path, "rb") as fh:
                data = fh.read()
        except OSError as error:
            QMessageBox.critical(self, ui_language.tr("Invalid BOTTOM image" if self._recovering_bottom else
                                                      "Golden TOP Base Read Failed"), ui_language.operator_message(error))
            return
        if len(data) != 262144:
            QMessageBox.warning(
                self,
                ui_language.tr("Bad Base"),
                ui_language.tr('Expected a 256 KB (262,144-byte) full image; received {0} bytes.', f'{len(data):,}'),
            )
            return
        self._set_softbsl_crossbank_base(data, os.path.basename(path), "file")

    def _on_softbsl_read_top_base(self):
        if self._ecu_softbsl_marker == "T":
            return self._use_connected_top()
        if (self._ds2 is None or getattr(self, "_ecu_softbsl_marker", None) != "B"
                or self._fast_chip_family() != "amd"):
            QMessageBox.warning(
                self, ui_language.tr("TOP Read Unavailable"),
                ui_language.tr("Connect to the Soft-BSL working BOTTOM bank of the AMD-driver 29F400 first."))
            return
        if QMessageBox.warning(
                self, ui_language.tr("Read TOP Backup Bank"),
                ui_language.tr("Read the TOP backup bank and prepare it for use as the new backup image. "
                "The app will prompt you to move the switch to UPPER, then back to LOWER. "
                "Keep ignition ON. This step does not write to the ECU.\n\nContinue?"),
                QMessageBox.Yes | QMessageBox.Cancel, QMessageBox.Cancel) != QMessageBox.Yes:
            return
        if not self._confirm_ms41_restart("auto"):
            return
        baud = "high" if self._d2xx_ok else "low"
        prompt = self._top_switch_prompt

        def task(log_fn, progress_fn):
            progress = self._crossbank_progress(log_fn, progress_fn)

            def detail_log(message):
                log_fn(message, "debug")

            return self._run_via_softbsl(
                lambda port, pf, lf: softbsl_service.read_cross_bank_image(
                    port, prompt, detail_log, baud=baud, progress_cb=progress),
                log_fn, progress_fn)

        def on_done(data):
            if len(data) != identity.FULL_ROM_SIZE:
                self._clear_softbsl_crossbank_target("TOP read returned an invalid image length.")
                QMessageBox.critical(
                    self, ui_language.tr("TOP Read Failed"),
                    ui_language.tr('TOP read returned {0} bytes; expected a 256 KB ({1}-byte) image.', f'{len(data):,}', f'{identity.FULL_ROM_SIZE:,}'))
                return
            if self._set_softbsl_crossbank_base(data, "ECU TOP read (Soft-BSL)", "top"):
                self._log("TOP backup bank read. The new backup image is ready to write.", "ok")
            else:
                self._log("TOP read completed, but the image was rejected by the MS41 patch gates.", "error")

        def failed(error):
            detail = ui_language.operator_message(error)
            if (isinstance(error, softbsl_service.SoftBSLRecoveryStateError)
                    and "Select LOWER before restarting." not in str(error)):
                # The task runner archives any completed read and appends cycle instructions.
                detail = ui_language.tr("Return the bank switch to LOWER before restarting.") + "\n\n" + detail
            QMessageBox.critical(self, ui_language.tr("TOP Read Failed"), detail)

        self._run_task(task, on_success=on_done, on_failure=failed)

    def _use_connected_top(self):
        """Read TOP directly. Only the opposite workflow enters through BOTTOM."""
        if not self.btn_softbsl_xbank_read.isEnabled() or self._task_busy:
            return
        if not self._softbsl_port_matches_connection():
            return
        key = self._identity_connection_key()

        def accept(data):
            if (not key or self._identity_connection_key() != key
                    or self.cb_port.currentText() != self._connection_port
                    or len(data) != identity.FULL_ROM_SIZE
                    or softbsl_service.marker(data) != "T"
                    or (self._ecu_identity_source is not None
                        and not self._same_bank_identity(data, self._ecu_identity_source))):
                self._invalidate_current_full_read()
                self._reset_crossbank_source()
                self._update_softbsl_crossbank_button()
                QMessageBox.warning(self, ui_language.tr("TOP Read Failed"),
                                    ui_language.tr("Reconnect to Golden TOP and read the full image again."))
                return
            self._last_full_read, self._last_full_read_key = bytes(data), key
            self._set_softbsl_crossbank_base(data, "Golden TOP", "top")

        cached = self._current_full_read_for_connection()
        if cached and softbsl_service.marker(cached) == "T":
            return accept(cached)
        if not self._confirm_ms41_restart("auto"):
            return
        baud = "high" if self._d2xx_ok else "low"

        def task(log_fn, progress_fn):
            return self._run_via_softbsl(
                lambda port, pf, lf: softbsl_service.read_image(
                    port, "full", baud, pf, lf, chip_family="amd"), log_fn, progress_fn,
                verify_top=True)

        self._run_task(task, on_success=accept)

    def _softbsl_port_matches_connection(self):
        # A port refresh can change the disabled selector after USB removal.
        if self._connection_port and self.cb_port.currentText() == self._connection_port:
            return True
        self._reset_crossbank_source()
        QMessageBox.warning(self, ui_language.tr("Port Changed"),
                            ui_language.tr("The connected port is no longer selected. Reconnect to identify the ECU."))
        return False

    def _acquire_softbsl_port(self, allow_handoff=False):
        """Take the port for a Soft-BSL operation.

        Install may hand an active app DS2 session to the in-process agent
        without clearing connection metadata or the cached full ROM.
        """
        if allow_handoff and self._port_owner.owner == "flasher":
            if not self._softbsl_port_matches_connection():
                return None
            port = self._connection_port
        else:
            port = self.cb_port.currentText()
        if not port or port.startswith("("):
            QMessageBox.warning(self, ui_language.tr("No Serial Port"), ui_language.tr("Select a serial port in the connection bar."))
            return None
        if allow_handoff and self._port_owner.owner == "flasher":
            if not self._on_roughness_stop():
                QMessageBox.warning(
                    self, ui_language.tr("Roughness Session Still Active"),
                    ui_language.tr("Wait for roughness cleanup to finish. If Stop is unconfirmed, "
                    "select Retry Stop in Diagnostics → Roughness."))
                return None
            if self._poller is not None:
                self._on_live_stop()
        self._softbsl_handoff_port = None
        if allow_handoff and self._port_owner.owner == "flasher":
            if self._ds2 is not None:
                try:
                    self._ds2.close()
                except Exception:
                    pass
                self._ds2 = None
            self._port_owner.release("flasher")
            self._softbsl_handoff_port = port
        try:
            self._port_owner.acquire("softbsl")
        except PortBusyError as e:
            QMessageBox.warning(self, ui_language.tr("Port Busy"),
                                ui_language.tr("The port is held by '{0}'. Disconnect the DS2 session first.", e.holder))
            return None
        return port

    def _release_softbsl_port(self, port, *, restore_ds2=True):
        """Release Soft-BSL and optionally restore a handed-off DS2 session."""
        self._port_owner.release("softbsl")
        if getattr(self, "_softbsl_handoff_port", None) == port:
            self._softbsl_handoff_port = None
            if restore_ds2:
                self._port_owner.acquire("flasher")
                self._reopen_ds2_with_retry(port, self._log)

    def _prepare_softbsl_phase1_reentry_prompt(self, port):
        """Disconnect and release COM before the install-only ignition prompt."""
        self.progress_bar.setValue(0)
        ui_language.bind(self.progress_label, "text", "Phase 1 paused before authorization")
        self._softbsl_handoff_port = None
        try:
            if (
                self._ds2 is not None
                or self._connection_port is not None
                or self.btn_connect.isChecked()
            ):
                signals_were_blocked = self.btn_connect.blockSignals(True)
                try:
                    self._disconnect(keep_session_log=True)
                finally:
                    self.btn_connect.blockSignals(signals_were_blocked)
        finally:
            # The worker reaches this callback only after cmd_deploy_splice has
            # unwound, closing its probe and the native service's D2XX handle.
            self._port_owner.release("softbsl")

    def _reacquire_softbsl_port_after_phase1_reentry(self, port):
        """Retake logical ownership without reopening ordinary 9600-baud DS2."""
        try:
            self._port_owner.acquire("softbsl")
        except PortBusyError as error:
            QMessageBox.warning(
                self,
                ui_language.tr("Soft-BSL Installation Cancelled"),
                ui_language.tr("The serial port could not be reacquired because it is held by '{0}'. The installation will stop without writing the ECU.", error.holder),
            )
            return False
        return True

    def _fast_chip_family(self):
        """The detected flash driver family ('amd'/'intel'/None) for picking the soft-BSL agent —
        an Intel 28F200 needs agent_28f.hex, not the AMD agent. From the connect-time chip probe."""
        session = getattr(self, "_softbsl_boot_session", None)
        if session is not None:
            return session.chip_family
        return ecu_info.chip_family(getattr(self, "_ecu_chip_sig", b"") or b"")

    def _active_write_recovery(self):
        """Return (kind, recovery) for the one retained post-erase session, if any."""
        install = getattr(self, "_softbsl_install_recovery", None)
        if install is not None and install.is_open:
            return "Soft-BSL installer", install
        soft = getattr(self, "_softbsl_write_recovery", None)
        if soft is not None and soft.is_open:
            return "Soft-BSL RAM-agent", soft
        native = getattr(self, "_native_write_recovery", None)
        if native is not None and native.is_open:
            return ("DS2 (slow)" if isinstance(native, LegacyWriteRecovery) else "native-fast"), native
        return None, None

    def _show_unconfirmed_finalization(self, error):
        if not isinstance(error, softbsl_service.SoftBSLRecoveryStateError):
            return False
        # The task runner already added the applicable reconnection instructions.
        QMessageBox.critical(self, ui_language.tr("Soft-BSL Finalization Unconfirmed"),
                             ui_language.operator_message(error))
        return True

    def _offer_active_flash_recovery(self, failure_summary: str) -> bool:
        """Offer an immediate retained retry, or leave the live session pending.

        The timer defers an immediate retry until the failed worker's completion callback has
        returned. Starting a second worker inside that callback would let the first worker's
        final button-state restore race with the recovery worker.
        """
        recovery_kind, recovery = self._active_write_recovery()
        if recovery is None:
            return False
        if not getattr(recovery, "retry_supported", True):
            cycle_allowed = bool(getattr(recovery, "power_cycle_required", False))
            self.btn_native_recovery.setVisible(cycle_allowed)
            self.btn_native_recovery.setEnabled(cycle_allowed)
            ui_language.bind(self.btn_native_recovery, "text", "Confirm Ignition Cycle")
            next_step = (
                "Keep the application and adapter open. Turn ignition OFF for at least "
                "10 seconds, turn it ON, then choose Confirm Ignition Cycle to release "
                "this session and reconnect with Force DS2 (slow). If DS2 is unavailable, "
                "use hardware BSL recovery."
                if getattr(recovery, "power_cycle_required", False)
                else
                "The flash result is still unknown. Keep ECU power on, export a Support "
                "Bundle, and contact support before any ignition cycle."
            )
            if getattr(recovery, "expected_bank", None) == "B":
                next_step = "Use End recovery on the Flash tab. Select Golden TOP before restarting."
            elif getattr(recovery, "operation", None) == "cross_bank":
                next_step = "Use End recovery on the Flash tab. Return the bank switch to LOWER before restarting."
            elif not cycle_allowed:
                next_step = ui_language.tr(next_step) + " " + ui_language.tr(
                    "Use End recovery on the Flash tab to release the adapter.")
            QMessageBox.critical(
                self,
                ui_language.tr("FLASH INCOMPLETE — RETRY DISABLED"),
                ui_language.tr('{0}\n\nThe retained ECU handler is no longer qualified for another erase/write replay, so no further destructive command will be sent through this session.\n\nThe adapter remains open for safety. {1}', ui_language.operator_message(failure_summary), ui_language.tr(next_step)),
            )
            return True
        self.btn_native_recovery.setVisible(True)
        self.btn_native_recovery.setEnabled(True)
        answer = QMessageBox.warning(
            self,
            ui_language.tr("FLASH INCOMPLETE — KEEP IGNITION ON"),
            ui_language.tr('{0}\n\nDO NOT TURN IGNITION OFF or disconnect the adapter.\nThe ECU and {1} session are still live.\n\nChoose Retry to recover the same corrected target now. Choose Cancel only to leave recovery pending; the session stays open and Retry Flash Recovery remains available.', ui_language.operator_message(failure_summary), ui_language.tr(recovery_kind)),
            QMessageBox.Retry | QMessageBox.Cancel,
            QMessageBox.Retry,
        )
        if answer == QMessageBox.Retry:
            QTimer.singleShot(0, lambda: self._start_native_flash_recovery(confirmed=True))
        return True

    def _run_via_softbsl(
            self, op_fn, log_fn, progress_fn, *, restore_after_success=True,
            verify_top=False, entry_mode="auto"):
        """Switch the shared app transport from framed DS2 to RAM-agent mode,
        then normally reopen framed DS2 after ordinary completion. A caller that
        knows its completed target removes the persistent Soft-BSL entry path may
        leave the app disconnected so the next connection performs fresh route
        detection. Confirmed pre-erase recovery restores DS2; an unconfirmed return
        leaves it disconnected. Post-erase failures retain the RAM-agent handle
        and port ownership for in-place recovery."""
        # This method runs inside WorkerThread. Never read a QWidget here: the
        # selected port is snapshotted on the GUI thread when the DS2 session opens.
        if (self._softbsl_write_recovery is not None
                and self._softbsl_write_recovery.is_open):
            raise RuntimeError(
                "A Soft-BSL flash recovery session is already active. Retry that recovery "
                "before starting another operation."
            )
        port = self._connection_port
        if not port:
            raise RuntimeError("No connected serial port is available for the Soft-BSL handoff.")
        covered_key = self._ms41_v4_pending_key(entry_mode)
        if self._ds2 is not None:
            try:
                self._ds2.close()
            except Exception:
                pass
            self._ds2 = None
        self._port_owner.release("flasher")
        self._port_owner.acquire("softbsl")
        hold_for_recovery = False
        recovery_unconfirmed = False
        completed = False
        observed_baud = None

        def rate_log(message, level="info"):
            nonlocal observed_baud
            words = str(message).split()
            try:
                if words[:4] == ["staged", "entry", "complete", "at"] and words[5] == "baud":
                    rate = int(words[4])
                elif words[:2] == ["baud", "->"]:
                    rate = int(words[2])
                else:
                    rate = None
            except (IndexError, ValueError):
                rate = None
            if rate in (9600, 93750, 125000, 187500):
                observed_baud = rate
            log_fn(message, level)

        try:
            result = op_fn(port, progress_fn, rate_log)
            completed = True
            if covered_key:
                self._live_settings().remove(covered_key)
            if observed_baud is not None:
                self._transfer_rate_observed.emit(observed_baud, "Soft-BSL")
            return result
        except softbsl_service.SoftBSLWriteRecoveryRequired as error:
            # Do not close/reopen/downshift here: the agent is already RAM-resident at the
            # active baud and the erased target must be re-flashed before ignition is cycled.
            hold_for_recovery = True
            self._softbsl_write_recovery = error.recovery
            raise
        except softbsl_service.SoftBSLRecoveryStateError:
            recovery_unconfirmed = True
            raise
        finally:
            if not hold_for_recovery:
                self._port_owner.release("softbsl")
                if not recovery_unconfirmed and (restore_after_success or not completed):
                    self._port_owner.acquire("flasher")
                    if verify_top and completed:
                        self._reopen_ds2_with_retry(port, log_fn, expected_top_identity=result)
                    else:
                        self._reopen_ds2_with_retry(port, log_fn)

    def _run_via_eeprom(self, op_fn, log_fn, progress_fn):
        """Hand normal DS2 to the EEPROM agent without losing uncertain commits."""
        if self._pending_eeprom_recovery() is not None:
            raise RuntimeError(
                "An EEPROM write recovery session is already active.")
        port = self._connection_port
        if not port:
            raise RuntimeError(
                "No connected serial port is available for the EEPROM handoff.")
        expected_identity = bytes(self._last_ident_raw)
        covered_key = self._ms41_v4_pending_key("auto")
        if len(expected_identity) != ds2_fast_read.IDENTITY_LENGTH:
            raise RuntimeError(
                "EEPROM RAM-agent entry requires the complete "
                f"{ds2_fast_read.IDENTITY_LENGTH}-byte original ECU identity; "
                "disconnect and reconnect before retrying."
            )
        if self._ds2 is not None:
            try:
                self._ds2.close()
            except Exception:
                pass
            self._ds2 = None
        self._port_owner.release("flasher")
        self._port_owner.acquire("eeprom")
        hold_for_recovery = False
        try:
            result = op_fn(port, progress_fn, log_fn)
            if covered_key:
                self._live_settings().remove(covered_key)
            return result
        except (
            eeprom_ram.EepromCommitUnknown,
            eeprom_ram.EepromWriteRecoveryRequired,
        ) as error:
            if error.recovery.is_open:
                hold_for_recovery = True
                self._eeprom_write_recovery = error.recovery
            raise
        finally:
            if not hold_for_recovery:
                self._port_owner.release("eeprom")
                self._port_owner.acquire("flasher")
                progress_fn(0, 0, "Reopening normal DS2 at 9600")
                self._reopen_ds2_with_retry(
                    port,
                    log_fn,
                    expected_identity=expected_identity,
                )

    def _run_via_native_fast_ds2(
        self,
        op_fn,
        log_fn,
        progress_fn,
        *,
        expected_identity=None,
    ):
        """Hand the connected K-Line adapter to the stock native-fast session."""
        port = self._connection_port
        if not port:
            raise RuntimeError("No connected serial port is available for native fast DS2.")
        if self._ds2 is not None:
            try:
                self._ds2.close()
            except Exception:
                pass
            self._ds2 = None
        self._port_owner.release("flasher")
        self._port_owner.acquire("native_fast_ds2")
        try:
            return op_fn(port, progress_fn, log_fn)
        finally:
            self._port_owner.release("native_fast_ds2")
            self._port_owner.acquire("flasher")
            progress_fn(0, 0, "Reopening normal DS2 at 9600")
            self._reopen_ds2_with_retry(
                port,
                log_fn,
                expected_identity=expected_identity,
            )

    def _native_fast_read_with_fallback(self, which, log_fn, progress_fn):
        """Try the selected native DS2 rate, then restart wholly at normal DS2 if safe."""
        expected_identity = bytes(self._last_ident_raw)
        if len(expected_identity) != ds2_fast_read.IDENTITY_LENGTH:
            raise RuntimeError(
                "Native fast DS2 requires the complete "
                f"{ds2_fast_read.IDENTITY_LENGTH}-byte original ECU identity; "
                "disconnect and reconnect before retrying."
            )

        def event_cb(event, fields):
            # All transport events remain in the durable native-fast journal.
            # Mirror only state changes that help the operator decide what to do.
            if event == "automatic_read_recovery":
                level = "warn" if fields.get("recovered") else "error"
                log_fn(
                    "Native DS2 read recovery "
                    + ("confirmed normal low state." if fields.get("recovered")
                       else "could not confirm normal low state."),
                    level)
            elif event == "native_fast_read_reentry_wait_started":
                log_fn(
                    OperatorText('Waiting for the ECU native-fast completion latch (E72E={0}, E659=0x{1}).', fields.get('e72e'), f"{fields.get('e659', 0):02X}")
                )
            elif event == "native_fast_read_reentry_ready":
                log_fn(
                    OperatorText('Native-fast selector rearmed after {0} seconds (E72E={1}, E659=0x{2}).', f"{fields.get('elapsed_s', 0):.2f}", fields.get('e72e'), f"{fields.get('e659', 0):02X}"),
                    "ok",
                )
            elif event == "native_fast_read_reentry_blocked":
                log_fn(
                    OperatorText('Native-fast selector entry blocked before rate change: {0} (E72E={1}, E659=0x{2}).', fields.get('reason', 'unknown state'), fields.get('e72e'), f"{fields.get('e659', 0):02X}"),
                    "warn",
                )

        try:
            result = self._run_via_native_fast_ds2(
                lambda port, pf, _lf: (
                    ds2_fast_read.read_full_d2xx(
                        port, progress_cb=pf, event_cb=event_cb,
                        echo=self._connection_echo)
                    if which == "full"
                    else ds2_fast_read.read_partial_d2xx(
                        port, progress_cb=pf, event_cb=event_cb,
                        echo=self._connection_echo)
                ),
                log_fn,
                progress_fn,
                expected_identity=expected_identity,
            )
            self._transfer_rate_observed.emit(
                transfer_rates.get_high_baud(), "native DS2 read")
            return bytes(result.file_image if which == "full" else result.data)
        except Exception as error:
            # The read-only native session performs bounded high/low recovery.
            # Only a successfully reopened normal DS2 session authorizes a
            # whole-operation fallback; an unknown physical rate fails closed.
            if self._ds2 is None:
                raise RuntimeError(
                    f"Native fast DS2 failed and normal low state was not confirmed: {error}"
                ) from error
            log_fn(
                OperatorText('Native fast DS2 failed before completion ({0}). Restarting the entire read at normal DS2 9600.', error),
                "warn",
            )
            return bytes(self._ds2_read(which, progress_fn, log_fn))

    def _run_via_native_fast_write(
        self,
        op_fn,
        log_fn,
        progress_fn,
        *,
        reopen_after_success: bool,
    ):
        """Run a native destructive state machine with recovery-aware ownership."""
        port = self._connection_port
        if not port:
            raise RuntimeError("No connected serial port is available for native fast DS2.")
        expected_identity = bytes(self._last_ident_raw)
        if len(expected_identity) != ds2_fast_read.IDENTITY_LENGTH:
            raise RuntimeError(
                "Native fast DS2 write requires the complete "
                f"{ds2_fast_read.IDENTITY_LENGTH}-byte original ECU identity; "
                "disconnect and reconnect before retrying."
            )
        if self._ds2 is not None:
            try:
                self._ds2.close()
            except Exception:
                pass
            self._ds2 = None
        self._port_owner.release("flasher")
        self._port_owner.acquire("native_fast_ds2")
        hold_for_recovery = False
        succeeded = False
        try:
            result = op_fn(port, progress_fn, log_fn)
            succeeded = True
            return result
        except ds2_native_fast_service.NativeWriteRecoveryRequired as error:
            # Deliberately retain both D2XX and the port-owner claim.  Closing,
            # reopening, downshifting, or cycling here would discard the stock
            # ECU's recoverable RAM listener.
            hold_for_recovery = True
            self._native_write_recovery = error.recovery
            raise
        finally:
            if not hold_for_recovery:
                self._port_owner.release("native_fast_ds2")
                self._port_owner.acquire("flasher")
                if not succeeded or reopen_after_success:
                    progress_fn(0, 0, "Reopening normal DS2 at 9600")
                    self._reopen_ds2_with_retry(
                        port,
                        log_fn,
                        expected_identity=expected_identity,
                    )

    def _native_fast_write_with_fallback(
        self,
        which,
        image_bytes,
        connected_family,
        log_fn,
        progress_fn,
        *,
        verify_write,
        variant_conversion=False,
    ):
        """Try native high rate, then restart at 9600 only if no erase began."""
        recovery_kind, recovery = self._active_write_recovery()
        if recovery is not None:
            raise RuntimeError(
                f"A {recovery_kind} flash recovery session is already active. Retry that "
                "recovery before starting another write."
            )
        self._require_previous_write_cycle(log_fn)
        reopen_after_success = which == "tune"

        def operation(port, pf, _lf):
            if which == "tune":
                return ds2_native_fast_service.write_partial_d2xx(
                    port,
                    bytes(image_bytes),
                    verify_write=verify_write,
                    progress_cb=pf,
                )
            return ds2_native_fast_service.write_full_d2xx(
                port,
                bytes(image_bytes),
                connected_family=connected_family,
                verify_write=verify_write,
                variant_conversion=variant_conversion,
                progress_cb=pf,
            )

        try:
            result = self._run_via_native_fast_write(
                operation,
                log_fn,
                progress_fn,
                reopen_after_success=reopen_after_success,
            )
            self._transfer_rate_observed.emit(
                transfer_rates.get_high_baud(), "native DS2 write")
            return result
        except ds2_native_fast_service.NativeWriteRecoveryRequired:
            raise
        except ds2_native_fast_service.NativeFastPreEraseFailure as error:
            if error.reentry_not_ready:
                raise StockWriteNotStarted(
                    f"{error}. Normal DS2 at 9600 was restored and nothing was "
                    "erased. Turn ignition OFF, wait at least 10 seconds, turn "
                    "ignition ON, then retry."
                ) from error
            if error.seed_unavailable:
                raise StockWriteNotStarted(
                    "The ECU remained safely locked and did not make a write seed "
                    "available. Normal DS2 at 9600 was restored and nothing was erased. "
                    "A slow-write fallback would repeat the same authorization request, "
                    "so it was not attempted. Turn ignition OFF, wait at least 10 seconds, "
                    "turn ignition ON, then retry."
                ) from error
            if not error.safe_legacy_fallback or self._ds2 is None:
                raise StockWriteNotStarted(
                    "The write did not start. Nothing was erased or programmed by "
                    "this attempt. Safe fallback to DS2 at 9600 could not be "
                    "confirmed. Turn ignition OFF, wait at least 10 seconds, turn "
                    "ignition ON, then reconnect and retry.\n\n"
                    f"Details: {error}"
                ) from error
            log_fn(
                OperatorText('Native fast write could not establish a reliable high-rate session before erase ({0}). Restarting the complete write at DS2 9600.', error),
                "warn",
            )
            self._ds2_write(
                which, bytes(image_bytes), progress_fn, log_fn, verify_write=verify_write)
            return None
        except Exception as error:
            # Transport setup failed before a session could erase anything.  The
            # ownership wrapper has already reopened and identified normal DS2;
            # that confirmed low-rate link is the authority for a full restart.
            if (
                self._ds2 is None
                or len(bytes(self._last_ident_raw))
                != ds2_fast_read.IDENTITY_LENGTH
            ):
                raise
            log_fn(
                OperatorText('Native fast transport setup failed before erase ({0}). Restarting the complete write at DS2 9600.', error),
                "warn",
            )
            self._ds2_write(
                which, bytes(image_bytes), progress_fn, log_fn, verify_write=verify_write)
            return None

    def _start_softbsl_install_recovery(self, confirmed=False):
        """Resume the interrupted installer through its exact retained transport."""
        recovery = self._softbsl_install_recovery
        if recovery is None or not recovery.is_open:
            QMessageBox.warning(
                self,
                ui_language.tr("Installer Recovery Unavailable"),
                ui_language.tr("No live Soft-BSL installer recovery session is available."),
            )
            return
        if not recovery.retry_supported:
            self._offer_active_flash_recovery(
                "The retained installer handler is no longer qualified for another "
                "erase/write replay."
            )
            return
        phase_name = (
            "temporary program-only bootstrap"
            if recovery.phase == "bootstrap"
            else "persistent boot/program target"
        )
        if not confirmed and QMessageBox.warning(
            self,
            ui_language.tr("Retry Soft-BSL Installation"),
            ui_language.tr('The ECU must remain powered and the adapter must stay connected.\n\nThe {0} will be re-erased and re-flashed through the same retained session. After it succeeds, the installer will continue its remaining phase(s) and final validation.\n\nProceed?', phase_name),
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        ) != QMessageBox.Yes:
            return

        def task(log_fn, progress_fn):
            log_fn(
                "Resuming retained Soft-BSL installation. DO NOT TURN IGNITION OFF.",
                "warn",
            )
            try:
                return softbsl_install.resume_install(
                    recovery,
                    log_fn,
                    progress_cb=progress_fn,
                )
            except softbsl_install.SoftBSLInstallRecoveryRequired as error:
                self._softbsl_install_recovery = error.recovery
                raise

        def on_success(_result):
            self._softbsl_install_recovery = None
            self.btn_native_recovery.setVisible(False)
            self.btn_native_recovery.setEnabled(False)
            self._on_softbsl_install_success(recovery.port)

        def on_failure(error):
            current = self._softbsl_install_recovery
            still_live = current is not None and current.is_open
            retry_supported = still_live and current.retry_supported
            self.btn_native_recovery.setVisible(retry_supported)
            self.btn_native_recovery.setEnabled(retry_supported)
            self._log(OperatorText('Soft-BSL installer recovery failed: {0}', error), "error")
            if retry_supported:
                QMessageBox.critical(
                    self,
                    ui_language.tr("INSTALL RECOVERY INCOMPLETE - KEEP IGNITION ON"),
                    ui_language.tr('Recovery failed again:\n{0}\n\nDO NOT TURN IGNITION OFF or disconnect the adapter. The same installer recovery session remains open and can be retried.', error),
                )
                return
            if still_live:
                self._offer_active_flash_recovery(f"Recovery failed again:\n{error}")
                return
            self._softbsl_install_recovery = None
            self._release_softbsl_port(recovery.port)
            QMessageBox.critical(
                self,
                ui_language.tr("Soft-BSL Installation Recovery Failed"),
                ui_language.tr('{0}\n\nThe retained session is no longer open. Inspect the ECU connection/state before starting another operation.', error),
            )

        self._run_state_changing_task(
            task, on_success=on_success, on_failure=on_failure)

    def _start_softbsl_flash_recovery(self, confirmed=False):
        """Resume the same target through the retained Soft-BSL RAM-agent session."""
        recovery = self._softbsl_write_recovery
        if recovery is None or not recovery.is_open:
            QMessageBox.warning(
                self,
                ui_language.tr("Soft-BSL Recovery Unavailable"),
                ui_language.tr("No live Soft-BSL RAM-agent recovery session is available."),
            )
            return
        if not getattr(recovery, "retry_supported", True):
            self._offer_active_flash_recovery(str(recovery.error))
            return
        verify_note = (
            "Read-back verification will run because Verify was selected."
            if recovery.do_verify
            else "Read-back verification is disabled, matching the original write request."
        )
        target_name = "24 KB calibration" if recovery.operation == "tune" else "full ROM image"
        bottom = getattr(recovery, "expected_bank", None) == "B"
        write_top = recovery.operation == "cross_bank"
        if bottom:
            target_name = ui_language.tr("BOTTOM image")
            verify_note = ui_language.tr("Keep the switch on LOWER. BOTTOM will be verified.")
        elif write_top:
            target_name = ui_language.tr("TOP image")
            verify_note = ui_language.tr("Keep the switch on UPPER for retry. Return to LOWER only when prompted after verification.")
        if not confirmed and QMessageBox.warning(
            self,
            ui_language.tr("Retry Soft-BSL Flash Recovery"),
            ui_language.tr('The ECU must still be powered and the adapter must remain connected.\n\nThe same prepared {0} will be re-erased and re-flashed through the retained RAM agent at its current baud.\n\n{1}\n\nProceed?', target_name, verify_note),
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        ) != QMessageBox.Yes:
            return

        def task(log_fn, progress_fn):
            log_fn(
                "Resuming retained Soft-BSL recovery. DO NOT TURN IGNITION OFF.",
                "warn",
            )
            try:
                result = softbsl_service.resume_write_recovery(
                    recovery,
                    progress_cb=self._crossbank_progress(log_fn, progress_fn) if write_top else progress_fn,
                    log=log_fn,
                )
            except softbsl_service.SoftBSLWriteRecoveryRequired:
                raise
            except softbsl_service.SoftBSLRecoveryStateError:
                self._port_owner.release("softbsl")
                raise
            except Exception:
                # Finalization may have reset the ECU even if confirmation failed.  If the service
                # closed the retained handle, release ownership and attempt a normal DS2 reopen.
                if not recovery.is_open:
                    self._port_owner.release("softbsl")
                    if not bottom and not write_top:
                        self._port_owner.acquire("flasher")
                        self._reopen_ds2_with_retry(recovery.port, log_fn)
                raise
            self._port_owner.release("softbsl")
            if recovery.operation == "tune":
                self._port_owner.acquire("flasher")
                self._reopen_ds2_with_retry(recovery.port, log_fn)
            return result

        def on_success(_result):
            self._softbsl_write_recovery = None
            self.btn_native_recovery.setVisible(False)
            self.btn_native_recovery.setEnabled(False)
            if write_top:
                return self._top_write_complete(_result)
            message = (
                "Soft-BSL flash recovery completed and read-back verification passed."
                if recovery.do_verify
                else f"Soft-BSL flash recovery completed. {VERIFY_OFF_MESSAGE}"
            )
            self._finish_flash_success("Flash Recovery Complete", message)
            if recovery.operation != "tune":
                self._disconnect()

        def on_failure(error_msg):
            if write_top:
                return self._on_softbsl_crossbank_failure(error_msg)
            still_live = recovery.is_open
            if bottom and not still_live:
                return self._bottom_recovery_failed(error_msg)
            if not still_live:
                self._softbsl_write_recovery = None
            self._log(OperatorText('Soft-BSL flash recovery failed: {0}', error_msg), "error")
            if still_live and not recovery.retry_supported:
                self._offer_active_flash_recovery(str(error_msg))
                return
            self.btn_native_recovery.setVisible(still_live)
            self.btn_native_recovery.setEnabled(still_live)
            if still_live:
                QMessageBox.critical(
                    self,
                    ui_language.tr("RECOVERY INCOMPLETE — KEEP IGNITION ON"),
                    ui_language.tr('Recovery failed again:\n{0}\n\nDO NOT TURN IGNITION OFF or disconnect the adapter. The RAM-agent session remains open and can be retried.', error_msg),
                )
            else:
                QMessageBox.critical(
                    self,
                    ui_language.tr("Soft-BSL Finalization Unconfirmed"),
                    ui_language.tr('The recovery write returned an error after the retained session closed:\n{0}\n\nInspect the ECU connection/state before another operation.', error_msg),
                )

        self._run_state_changing_task(
            task, on_success=on_success, on_failure=on_failure)

    def _forget_flash_recovery(self, recovery):
        """Release only the retained host session. Leave backup files and logs intact."""
        for attribute in ("_softbsl_install_recovery", "_softbsl_write_recovery", "_native_write_recovery"):
            if getattr(self, attribute, None) is recovery:
                setattr(self, attribute, None)
        self._softbsl_handoff_port = None
        for owner in ("native_fast_ds2", "softbsl"):
            self._port_owner.release(owner)
        self._disconnect()

    def _end_flash_recovery(self):
        if self._task_busy:
            return
        _, recovery = self._active_write_recovery()
        if recovery is None:
            self._set_all_buttons_enabled(True)
            return
        warning = ui_language.tr(
            "Ending recovery releases the adapter and discards the live retry. "
            "The flash may be incomplete. Saved backups and logs are kept.")
        if getattr(recovery, "expected_bank", None) == "B":
            warning += "\n\n" + ui_language.tr("Select Golden TOP before restarting.")
        elif getattr(recovery, "operation", None) == "cross_bank":
            warning += "\n\n" + ui_language.tr("Return the bank switch to LOWER before restarting.")
        if QMessageBox.warning(self, ui_language.tr("End recovery?"), warning,
                               QMessageBox.Yes | QMessageBox.Cancel, QMessageBox.Cancel) != QMessageBox.Yes:
            return
        if self._task_busy or self._active_write_recovery()[1] is not recovery:
            return
        try:
            # All MS41 recovery owners close only their transport here. No ignition
            # cycle, ECU contact, retry or success acknowledgement is implied.
            recovery.close_after_confirmed_power_cycle()
        except Exception as error:
            QMessageBox.critical(self, ui_language.tr("Recovery Session Release Failed"), ui_language.operator_message(error))
            if recovery.is_open:
                return
        self._log("Recovery ended by the operator. Flash status remains unconfirmed.", "warn")
        self._forget_flash_recovery(recovery)

    def _release_flash_recovery_after_cycle(self):
        """Release a cycle-qualified session only after the operator confirms the cycle."""
        recovery_kind, recovery = self._active_write_recovery()
        if (self._task_busy or recovery is None
                or getattr(recovery, "retry_supported", True)
                or not getattr(recovery, "power_cycle_required", False)):
            return
        if QMessageBox.warning(
                self, ui_language.tr("Confirm Ignition Cycle"),
                ui_language.tr("Confirm that ignition has been turned OFF for at least 10 seconds "
                "and then ON. This releases the old session so you can reconnect; "
                "it does not retry the write.\n\nHas that ignition cycle completed?"),
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        try:
            recovery.close_after_confirmed_power_cycle()
        except Exception as error:
            QMessageBox.critical(self, ui_language.tr("Recovery Session Release Failed"), ui_language.operator_message(error))
            return
        self._log(OperatorText('Released the retained {0} session after the confirmed ignition cycle. Reconnect before another write.', recovery_kind), "warn")
        self._forget_flash_recovery(recovery)

    def _start_native_flash_recovery(self, confirmed=False):
        if self._is_ms42_ms43():
            return self._ms42_ms43_retry()
        _kind, active_recovery = self._active_write_recovery()
        if (active_recovery is not None
                and not getattr(active_recovery, "retry_supported", True)
                and getattr(active_recovery, "power_cycle_required", False)):
            return self._release_flash_recovery_after_cycle()
        if (self._softbsl_install_recovery is not None
                and self._softbsl_install_recovery.is_open):
            return self._start_softbsl_install_recovery(confirmed=confirmed)
        if (self._softbsl_write_recovery is not None
                and self._softbsl_write_recovery.is_open):
            return self._start_softbsl_flash_recovery(confirmed=confirmed)
        recovery = self._native_write_recovery
        legacy = isinstance(recovery, LegacyWriteRecovery)
        mode = "DS2 at 9600" if legacy else "native-fast DS2"
        if recovery is None or not recovery.is_open:
            QMessageBox.warning(
                self,
                ui_language.tr("Flash Recovery Unavailable"),
                ui_language.tr("No live stock DS2 recovery session is available."),
            )
            return
        if not recovery.retry_supported:
            self._offer_active_flash_recovery(
                "The retained stock DS2 handler is no longer qualified for another "
                "erase/write replay."
            )
            return
        verify_note = (
            "Read-back verification will run because Verify was selected."
            if getattr(recovery if legacy else recovery.session, "verify_write", False)
            else "Verify remains off for this recovery attempt."
        )
        if not confirmed and QMessageBox.warning(
            self,
            ui_language.tr("Retry Flash Recovery"),
            ui_language.tr('The ECU must still be powered and the adapter must remain connected.\n\nThe same prepared target will be recovered using the retained {0} session.\n\n{1}\n\nProceed?', mode, verify_note),
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        ) != QMessageBox.Yes:
            return

        def task(log_fn, progress_fn):
            log_fn(
                OperatorText('Resuming retained {0} recovery. DO NOT TURN IGNITION OFF.', mode),
                "warn",
            )
            if legacy:
                try:
                    resume_legacy_recovery(recovery, progress_cb=progress_fn, log_fn=log_fn)
                    self._ds2 = recovery.ds2
                    if recovery.verify_write:
                        self._ds2_verify_after_write(
                            recovery.operation, recovery.target, log_fn, progress_fn)
                except Exception as error:
                    self._ds2 = None
                    if recovery.completed and not isinstance(error, LegacyWriteRecoveryRequired):
                        recovery.error = error
                        raise LegacyWriteRecoveryRequired(recovery) from error
                    raise
                return None
            result = ds2_native_fast_service.resume_recovery(
                recovery,
                progress_cb=progress_fn,
            )
            self._port_owner.release("native_fast_ds2")
            self._port_owner.acquire("flasher")
            if result.final_link.name.lower() == "low":
                self._reopen_ds2_with_retry(recovery.port, log_fn)
            return result

        def on_success(result):
            self._native_write_recovery = None
            self.btn_native_recovery.setVisible(False)
            self.btn_native_recovery.setEnabled(False)
            message = (
                "Flash recovery completed and read-back verification passed."
                if (recovery.verify_write if legacy else getattr(result, "verified", False))
                else f"Flash recovery completed. {VERIFY_OFF_MESSAGE}"
            )
            self._finish_flash_success("Flash Recovery Complete", message)
            if ((legacy and recovery.operation == "full")
                    or (not legacy and result.final_link.name.lower() == "high")):
                self._disconnect()

        def on_failure(error_msg):
            self._log(OperatorText('{0} recovery failed: {1}', mode, error_msg), "error")
            retry_supported = recovery.retry_supported
            self.btn_native_recovery.setVisible(retry_supported)
            self.btn_native_recovery.setEnabled(retry_supported)
            if retry_supported:
                QMessageBox.critical(
                    self,
                    ui_language.tr("RECOVERY INCOMPLETE — KEEP IGNITION ON"),
                    ui_language.tr('Recovery failed again:\n{0}\n\nDO NOT TURN IGNITION OFF or disconnect the adapter. The recovery session remains open and can be retried.', error_msg),
                )
            else:
                self._offer_active_flash_recovery(
                    f"Retained recovery replay failed:\n{error_msg}"
                )

        self._run_state_changing_task(
            task, on_success=on_success, on_failure=on_failure)

    def _mark_ds2_reconnect_failed(self):
        """Expose a failed handoff restore as a real, reusable disconnection.

        Keep archived files, but discard live evidence when the session is lost.
        """
        self._ecu_identity_source = None
        self._last_ident_raw = b""
        self._ecu_softbsl_marker = None
        self._ecu_softbsl_hook_present = False
        self._ms41_v4_session = None
        self._ms41_normal_entry = False
        self._ecu_chip_sig = b""
        self._identity_cache_key = self._identity_cache_time = None
        self._identity_isn = self._identity_isn_key = None
        self._session_backup_read = False
        self._ds2 = None
        self._port_owner.release("flasher")
        self._connection_port = None
        self._d2xx_checked = False
        self._d2xx_ok = False
        self._ds2_reconnect_failed.emit()

    def _show_ds2_reconnect_failed(self):
        """Refresh widgets on the GUI thread after transport cleanup."""
        if self._ds2 is not None or self._closing:
            return
        self._reset_disconnected_ecu()
        self._update_d2xx_warning()
        self._set_ecu_buttons_enabled(False)

    def _reopen_ds2_with_retry(
        self,
        port,
        log_fn,
        attempts=12,
        delay=0.3,
        *,
        expected_identity=None,
        expected_top_identity=None,
    ):
        """Reopen the plain DS2 connection after a Fast op. The soft-BSL recovery WDT-reboots the
        ECU, so for the first ~1-2 s the port may open while the ECU is still booting and not yet
        answering — confirm with an identify() and retry until it responds (these early retries are
        expected, not errors, so they aren't logged per-attempt). self._ds2 stays None if the ECU
        never comes back."""
        # A COM name and DS2 response can both be shared by different units.
        if expected_top_identity is None:
            expected_top_identity = self._expected_top_identity
        if expected_top_identity is not None and expected_identity is None:
            expected_identity = self._last_ident_raw or None
        try:
            self._ds2, _identity = open_identified(
                port,
                echo=self._connection_echo,
                expected_identity=expected_identity,
                attempts=attempts,
                delay=delay,
                interface_factory=DS2Interface,
                log_fn=log_fn,
            )
            if expected_top_identity is not None:
                live = self._read_live_identity_source(self._ds2, log_fn)
                if live is not None and not self._same_bank_identity(expected_top_identity, live):
                    self._ds2.close()
                    raise DS2Error("Golden TOP identity changed. Identify the ECU and read TOP again.")
            if self._ecu_variant in ms42_ms43_image.PROFILES:
                try:
                    self._ds2 = ms42_ms43.detect_connected(self._ds2, ident=_identity)
                except Exception:
                    self._ds2.close()
                    raise
                if getattr(self._ds2, "family", None) != self._ecu_variant:
                    self._ds2.close()
                    raise DS2Error("The reconnected ECU family differs from the active session.")
        except Exception as error:
            self._ds2 = None
            log_fn(OperatorText('Could not reconnect to {0} after the Fast operation ({1}). Key-cycle the ECU and press Connect.', port, error), "error")
            self._mark_ds2_reconnect_failed()
            return False
        self._d2xx_checked = True
        self._d2xx_ok = bool(getattr(self._ds2, "uses_d2xx", False))
        # A normal reopen replaces the adapter object. Matching IDENT only
        # permits a fresh bank/door check when a covered clear is pending.
        if self._ms41_v4_session is not None:
            _, key, ident = self._ms41_v4_session
            same_ecu = (port == self._connection_port and _identity == ident
                        and self._identity_connection_key() == key)
            self._ms41_v4_session = (self._ds2, key, ident) if same_ecu else None
        return True

    @staticmethod
    def _crossbank_progress(log_fn, progress_fn, *, bottom=False):
        """Present backend byte counts as named user-facing phases."""
        last_phase = None
        log_fn("Preparing BOTTOM recovery. Keep ignition ON." if bottom else
               "Preparing backup-bank connection. Keep ignition ON.")
        progress_fn(0, 0, "Preparing connection")

        def update(done, total, phase="read"):
            nonlocal last_phase
            label = {"erase": "Writing backup bank", "program": "Writing backup bank",
                     "verify": "Verifying backup bank", "read": "Reading backup bank",
                     "reset": "Restarting ECU"}.get(phase, phase)
            if bottom:
                label = {"erase": "Erasing BOTTOM", "program": "Writing BOTTOM",
                         "verify": "Verifying BOTTOM"}.get(phase, label)
            if label != last_phase:
                log_fn(label + "…")
                last_phase = label
            progress_fn(done, total, label)
        return update

    def _acquire_crossbank_port(self, image, key):
        """Both bank directions must still own the confirmed image after any dialog."""
        reminder_key = self._ms41_restart_reminder_key("auto")
        if reminder_key and not self._ask_ms41_restart():
            return None
        if (self._softbsl_image is not image or self._identity_connection_key() != key
                or self._ds2 is None or self._task_busy or not self._ecu_softbsl_hook_present):
            return None
        if (self._expected_bottom_identity is not None
                and not self._same_bank_identity(self._expected_bottom_identity, self._ecu_identity_source)):
            self._reset_crossbank_source()
            QMessageBox.warning(self, ui_language.tr("ECU Identity Unavailable"),
                                ui_language.tr("BOTTOM identity changed. Reconnect and reload the file."))
            return None
        port = self._acquire_softbsl_port(allow_handoff=True)
        if port and reminder_key:
            self._live_settings().remove(reminder_key)
        return port

    def _on_recover_bottom(self):
        image = self._softbsl_image
        if (self._task_busy or self._ds2 is None or self._ecu_softbsl_marker != "T"
                or not self._ecu_softbsl_hook_present or self._fast_chip_family() != "amd"
                or not image or softbsl_service.marker(image) != "B"):
            return
        expected_top = self._expected_top_identity
        key = self._identity_connection_key()
        if (expected_top is not None and self._ecu_identity_source is not None
                and not self._same_bank_identity(expected_top, self._ecu_identity_source)):
            self._invalidate_current_full_read()
            QMessageBox.warning(self, ui_language.tr("TOP Read Failed"),
                                ui_language.tr("Reconnect to Golden TOP and read the full image again."))
            return
        if not typed_confirmation(
                self, ui_language.tr("Recover BOTTOM bank"),
                ui_language.tr("Selected image: {0}\n{1}\n\n"
                               "This restores BOTTOM including its bootloader if needed. Start on Golden TOP. "
                               "Use only a dual-bank 29F400 with a bank switch. Keep ignition ON "
                               "and select LOWER only when prompted.\n\nType FLASH BOTTOM to continue:",
                               self._softbsl_xbank_base_source, ui_language.tr(self._bottom_identity_notice())),
                "FLASH BOTTOM"):
            return
        covered_key = self._ms41_v4_pending_key("auto")
        port = self._acquire_crossbank_port(image, key)
        if not port:
            return
        baud = "high" if self._d2xx_ok else "low"

        def task(log_fn, progress_fn):
            return softbsl_service.run_bottom_recovery(
                port, image, self._bottom_switch_prompt, lambda message: log_fn(message, "debug"),
                chip_family="amd", baud=baud,
                progress_cb=self._crossbank_progress(log_fn, progress_fn, bottom=True),
                **({"expected_top_identity": expected_top} if expected_top is not None else {}))

        def done(_result):
            if covered_key and _result is True:
                self._live_settings().remove(covered_key)
            self._release_softbsl_port(port, restore_ds2=False)
            self._log("BOTTOM restored and verified. Leave the switch on LOWER.", "ok")
            self._disconnect()

        if not self._run_state_changing_task(task, on_success=done, on_failure=self._bottom_recovery_failed):
            self._release_softbsl_port(port)

    def _bottom_recovery_failed(self, error):
        self._softbsl_handoff_port = None
        if isinstance(error, softbsl_service.SoftBSLWriteRecoveryRequired):
            self._softbsl_write_recovery = error.recovery
            if self._offer_active_flash_recovery(ui_language.tr(
                    "BOTTOM recovery stopped. Leave the switch on LOWER for retry.")):
                return
        self._softbsl_write_recovery = None
        self._port_owner.release("softbsl")
        self._disconnect()
        message = str(error).replace(" No erase was issued.", "\nNo erase was issued.")
        detail = ui_language.operator_message(message)
        if "Select Golden TOP before restarting" not in message:
            detail = ui_language.tr("Select Golden TOP before restarting. BOTTOM is unconfirmed.\n\n{0}", detail)
        QMessageBox.critical(self, ui_language.tr("BOTTOM recovery stopped"), detail)

    def _on_softbsl_cross_bank(self):
        if (self._ds2 is None or self._task_busy or self._ecu_softbsl_marker != "B"
                or not self._ecu_softbsl_hook_present or self._fast_chip_family() != "amd"):
            QMessageBox.warning(self, ui_language.tr("Cross-bank Unavailable"),
                                ui_language.tr("Connect to the working BOTTOM bank with Soft-BSL installed."))
            return
        if not self._softbsl_image:
            QMessageBox.information(
                self, ui_language.tr("Prepare a Backup Image First"),
                ui_language.tr("Load a full MS41.0–MS41.3 file, or connect to the BOTTOM working bank and "
                "choose Read TOP bank. The app will prepare the backup image before writing."))
            return
        if (len(self._softbsl_image) != identity.FULL_ROM_SIZE
                or softbsl_service.marker(self._softbsl_image) != "T"):
            QMessageBox.warning(
                self, ui_language.tr("Not a Golden TOP Image"),
                ui_language.tr("Cross-bank requires a complete 256 KB golden-TOP image with bank marker 'T'. "
                "The loaded image cannot be used for this operation."))
            return
        chip_family = self._fast_chip_family()
        try:
            softbsl_service.validate_flash_image_family(
                self._softbsl_image, chip_family, write_bootloader=True)
        except softbsl_service.FlashFamilyMismatchError as error:
            QMessageBox.critical(self, ui_language.tr("Flash-Chip Family Mismatch"), ui_language.operator_message(error))
            self._log(OperatorText('Cross-bank write blocked — {0}', error), "error")
            return
        image = self._softbsl_image
        expected_bottom = self._expected_bottom_identity
        key = self._identity_connection_key()
        ok = typed_confirmation(
            self, ui_language.tr("Write TOP Backup Bank"),
            ui_language.tr('Selected image: {0}\n\nThis replaces the entire TOP backup bank, including its bootloader. Start from the intact BOTTOM working bank and keep ignition ON.\n\nUse only a dual-bank 29F400 with a bank switch. The detected AMD driver alone cannot confirm that this hardware is fitted.\n\nMove the switch only when prompted. Type FLASH TOP to continue:', self._softbsl_xbank_base_source or 'prepared image'),
            "FLASH TOP")
        if not ok:
            return
        covered_key = self._ms41_v4_pending_key("auto")
        port = self._acquire_crossbank_port(image, key)
        if not port:
            return
        baud = "high" if self._d2xx_ok else "low"

        def task(log_fn, progress_fn):
            return softbsl_service.run_cross_bank(
                port, image, self._top_switch_prompt, lambda message: log_fn(message, "debug"),
                chip_family=chip_family, baud=baud,
                progress_cb=self._crossbank_progress(log_fn, progress_fn),
                **({"expected_bottom_identity": expected_bottom} if expected_bottom is not None else {}))

        def done(_result):
            if covered_key and _result is True:
                self._live_settings().remove(covered_key)
            self._release_softbsl_port(port, restore_ds2=False)
            self._top_write_complete(_result)

        if not self._run_state_changing_task(task, on_success=done, on_failure=self._on_softbsl_crossbank_failure):
            self._release_softbsl_port(port)

    def _top_write_complete(self, result):
        if result is not True:
            return self._on_softbsl_crossbank_failure(
                softbsl_service.SoftBSLRecoveryStateError("Restart on BOTTOM was not confirmed."))
        self._log("Backup bank written and verified. The switch is back in LOWER and the ECU has restarted.", "ok")
        self._disconnect()

    def _on_softbsl_crossbank_failure(self, error):
        """Keep the live agent on UPPER for retry. Only restart on the working LOWER bank."""
        self._softbsl_handoff_port = None
        self._log(OperatorText('Cross-bank failure: {0}', error), "debug")
        if isinstance(error, softbsl_service.SoftBSLWriteRecoveryRequired):
            self._softbsl_write_recovery = error.recovery
            if self._offer_active_flash_recovery(ui_language.tr(
                    "TOP write stopped. Leave the switch on UPPER for retry."
                    if error.recovery.retry_supported else "Backup Bank Write Stopped")):
                return
        self._softbsl_write_recovery = None
        self._port_owner.release("softbsl")
        if getattr(error, "destructive_started", None) is False:
            message = "No erase was issued. Return the bank switch to LOWER before restarting."
        elif getattr(error, "top_verified", False):
            message = "TOP verified. Restart on BOTTOM was not confirmed. Return the bank switch to LOWER before restarting."
        else:
            message = ("Writing did not complete. Return the bank switch to LOWER before restarting. "
                       "The TOP backup bank is not ready to use.")
        self._log(message, "error")
        self._disconnect()
        box = QMessageBox(QMessageBox.Critical, ui_language.tr("Backup Bank Write Stopped"),
                          ui_language.tr(message), QMessageBox.Ok, self)
        box.setTextFormat(Qt.PlainText)
        box.setDetailedText(ui_language.operator_message(error))
        box.exec_()

    def _ecu_patch_version(self):
        """Best-effort consistent patch target for the connected ECU."""
        program = getattr(self, "_ecu_program_variant", None)
        calibration = getattr(self, "_ecu_variant", None)
        if program in _SOFTBSL_PATCH_VERSIONS and calibration in (None, program):
            return program
        if program is None and calibration in _SOFTBSL_PATCH_VERSIONS:
            return calibration
        return None

    def _target_patch_version(self):
        return self._ecu_patch_version() or getattr(self, "_softbsl_last_version", None)

    def _update_softbsl_install_options(self):
        """Expose cal preservation for a live, consistent supported MS41 ECU."""
        if self._ds2 is None:
            self.chk_install_preserve_cal.setChecked(True)
            self.chk_install_preserve_cal.setEnabled(False)
        elif self._ecu_patch_version() in _SOFTBSL_PATCH_VERSIONS:
            self.chk_install_preserve_cal.setEnabled(True)
        else:
            self.chk_install_preserve_cal.setChecked(False)
            self.chk_install_preserve_cal.setEnabled(False)

    def _graft_softbsl_target(self, target_path, session_image=None):
        """Graft this ECU's production identity/AIF into a selected full base image.

        Prefer a cached full ROM when present; otherwise use the exact-range identity
        snapshot captured during connection. No 256 KB ECU read is required.
        """
        # The installer hands DS2 ownership to Soft-BSL before choosing the base.
        source, info = self._identity_graft_source(session_image)
        if not source:
            return target_path, None
        with open(target_path, "rb") as f:
            target_bytes = f.read()
        if len(target_bytes) != identity.FULL_ROM_SIZE:
            return target_path, None
        grafted = identity.graft_identity(target_bytes, source)
        fd, out_path = tempfile.mkstemp(suffix="_grafted.bin", prefix="softbsl_target_")
        with os.fdopen(fd, "wb") as f:
            f.write(grafted)
        return out_path, info

    def _select_softbsl_base_file(self):
        """Pick and validate a complete, internally-consistent supported MS41 base."""
        path, _ = QFileDialog.getOpenFileName(
            self, ui_language.tr("Select a full MS41.0-MS41.3 base .bin"), "",
            ui_language.file_filters("Binary (*.bin);;All files (*)"))
        if not path:
            return None
        try:
            with open(path, "rb") as handle:
                data = handle.read()
        except OSError as error:
            QMessageBox.critical(self, ui_language.tr("Base Image Read Failed"), ui_language.tr('Could not read the selected image:\n{0}', error))
            return None
        if len(data) != identity.FULL_ROM_SIZE:
            QMessageBox.warning(
                self, ui_language.tr("Invalid Base Image"),
                ui_language.tr('The base must be a 256 KB full MS41.0-MS41.3 image ({0} bytes); received {1} bytes.', f'{identity.FULL_ROM_SIZE:,}', f'{len(data):,}'))
            return None
        program_variant = MS41ECU.detect_program_variant(data)
        cal_variant = MS41ECU.detect_variant(data)
        if (program_variant not in _SOFTBSL_PATCH_VERSIONS
                or cal_variant != program_variant):
            QMessageBox.warning(
                self, ui_language.tr("Invalid Base Image"),
                ui_language.tr('The selected base is not a consistent MS41.0-MS41.3 image (program={0}, cal={1}).', program_variant or 'unknown', cal_variant or 'unknown'))
            return None
        return path

    def _on_softbsl_install(self):
        # Ask while DS2 is still connected. Keep the reminder if setup is cancelled.
        reminder_key = self._ms41_restart_reminder_key()
        if reminder_key and not self._ask_ms41_restart():
            return
        current_full_read = self._current_full_read_for_connection()
        battery_notice = self._prewrite_battery_notice()
        port = self._acquire_softbsl_port(allow_handoff=True)
        if not port:
            return
        prompt = self._softbsl_prompt
        with_calguard = self.chk_install_calguard.isChecked()
        force_base = self.chk_install_force_base.isChecked()
        preserve_identity = self.chk_install_preserve_identity.isChecked()
        live_version = self._target_patch_version()
        target_version = live_version
        forced_base_path = None
        if force_base:
            forced_base_path = self._select_softbsl_base_file()
            if not forced_base_path:
                self._release_softbsl_port(port)
                return
            try:
                with open(forced_base_path, "rb") as selected_base:
                    target_version = MS41ECU.resolve_version(selected_base.read())["program"]
            except OSError as error:
                self._release_softbsl_port(port)
                QMessageBox.critical(
                    self, ui_language.tr("Base Image Read Failed"),
                    ui_language.tr('Could not reopen the selected base image:\n{0}', error))
                return
            if preserve_identity:
                try:
                    forced_base_path, forced_info = self._graft_softbsl_target(forced_base_path, current_full_read)
                except Exception as error:
                    self._release_softbsl_port(port)
                    QMessageBox.critical(self, ui_language.tr("Identity Preservation Failed"),
                                         ui_language.tr("Could not preserve the connected ECU's identity/AIF history:\n{0}", error))
                    return
                if not forced_info:
                    self._release_softbsl_port(port)
                    QMessageBox.critical(
                        self, ui_language.tr("Identity Data Unavailable"),
                        ui_language.tr("Preserve ECU identity / AIF history is checked, but no valid live snapshot is "
                        "available. Reconnect and retry, or explicitly uncheck identity preservation."))
                    return
        preserve_cal = (self.chk_install_preserve_cal.isChecked()
                        and live_version == target_version
                        and target_version in _SOFTBSL_PATCH_VERSIONS)
        reinstall_preconfirmed = False
        installed_marker = getattr(self, "_ecu_softbsl_marker", None)
        if installed_marker:
            if QMessageBox.question(
                    self, ui_language.tr("Confirm Soft-BSL Reinstallation"),
                    ui_language.tr('This ECU already reports a Soft-BSL installation (bank marker {0}).\n\nDo you want to continue and reinstall it? This will rewrite the boot and program regions. Continue only if you intentionally want to repair or replace the existing installation.', f'{installed_marker!r}'),
                    QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
                self._release_softbsl_port(port)
                return
            reinstall_preconfirmed = True

        if (target_version in _SOFTBSL_PATCH_VERSIONS
                and live_version == target_version):
            # Reuse this session's full read when available. It is already tied
            # to the connected ECU and avoids another ~5 minute stock-DS2 read.
            cached_base = None if force_base else current_full_read
            base_note = ("uses the selected base .bin without an ECU full read"
                         if force_base else
                         "reuses this session's cached full read"
                         if cached_base is not None else
                         "reads this ECU once as the patch base")
            identity_note = ("The connected ECU's production identity and AIF history will be preserved."
                             if (preserve_identity or not force_base) else
                             "Identity preservation is disabled; identity/AIF data from the base may be written.")
            if QMessageBox.warning(
                    self, ui_language.tr("Confirm Soft-BSL Installation"),
                    ui_language.tr("Port: {0}\nSource: {1}.\n\nCalibration: {2}.\nIdentity: {3}\n\nPre-install snapshot — {4}\n\nInstallation requires one ignition cycle and writes the ECU's boot/parameter and program regions. Keep stable power connected. An interrupted boot-region write may require hardware BSL recovery.\n\nContinue?", port, base_note, 'preserved from this ' + target_version + ' ECU' if preserve_cal else 'replaced from the base image', identity_note, battery_notice),
                    QMessageBox.Yes | QMessageBox.Cancel, QMessageBox.Cancel) != QMessageBox.Yes:
                self._release_softbsl_port(port)
                return
            base_path = forced_base_path if force_base else cached_base
            allow_convert = False
        else:
            # Unsupported/unknown live firmware, or an explicitly selected cross-version base:
            # conversion is a FULL write that replaces the calibration.
            variant = (self._ecu_program_variant or self._ecu_variant
                       or "an unsupported/unknown MS41 variant")
            target_label = target_version or "the selected MS41 target"
            conversion_title, conversion_risk = self._conversion_warning_policy()
            if QMessageBox.warning(
                    self, ui_language.tr(conversion_title),
                    ui_language.tr('This ECU appears to be {0}; the Soft-BSL target is {1}.\n\nConversion erases and replaces the current calibration and writes the target boot/parameter region.\n\n{2}\n\nPre-install snapshot — {3}\n\n{4}', variant, target_label, conversion_risk, battery_notice, 'Continue with the selected base image?' if force_base else 'Continue and pick a consistent MS41.0-MS41.3 base image?'),
                    QMessageBox.Yes | QMessageBox.Cancel, QMessageBox.Cancel) != QMessageBox.Yes:
                self._release_softbsl_port(port)
                return
            path = forced_base_path if force_base else self._select_softbsl_base_file()
            if not path:
                self._release_softbsl_port(port)
                return
            if force_base:
                base_path, allow_convert = path, True
            elif preserve_identity:
                # Preserve THIS ECU's per-unit identity by grafting it onto the base before it is composed,
                # so the convert keeps the ISN/VIN and EWS stays paired. Needs a cached full read of this ECU.
                # Guarded: any I/O failure here must release the port (unlike an early return, this call runs
                # after acquire()), or the port stays wedged as 'softbsl' until restart.
                try:
                    base_path, info = self._graft_softbsl_target(path, current_full_read)
                except Exception as e:
                    self._release_softbsl_port(port)
                    QMessageBox.critical(self, ui_language.tr("Base Image Preparation Failed"),
                                         ui_language.tr('Could not prepare the selected base image:\n{0}', e))
                    return
                allow_convert = True
                if info:
                    if QMessageBox.question(
                            self, ui_language.tr("Confirm Identity Preservation"),
                            ui_language.tr("The connected ECU's identity will be carried onto the base:\n  Serial : {0}\n  ISN    : {1}\n  VIN    : {2}\n\nProceed with the conversion?", info.serial or '—', info.isn4 or '—', info.vin or '—'),
                            QMessageBox.Yes | QMessageBox.Cancel, QMessageBox.Cancel) != QMessageBox.Yes:
                        self._release_softbsl_port(port)
                        return
                else:
                    self._release_softbsl_port(port)
                    QMessageBox.critical(
                        self, ui_language.tr("Identity Data Unavailable"),
                        ui_language.tr("Preserve ECU identity / AIF history is checked, but no valid live snapshot is "
                        "available. Reconnect and retry, or explicitly uncheck identity preservation."))
                    return
            else:
                base_path, allow_convert = path, True
                if QMessageBox.warning(
                        self, ui_language.tr("Confirm Identity Replacement"),
                        ui_language.tr("Preserve ECU identity / AIF history is unchecked. The selected base image's "
                        "identity and programming history will be written, and EWS may require "
                        "re-alignment. Continue?"),
                        QMessageBox.Yes | QMessageBox.Cancel, QMessageBox.Cancel) != QMessageBox.Yes:
                    self._release_softbsl_port(port)
                    return

        def task(log_fn, progress_fn):
            install_baud = "high" if self._d2xx_ok else "low"
            reinstall_confirm = ((lambda _message: True)
                                 if reinstall_preconfirmed else self._softbsl_confirm)
            try:
                rc = softbsl_install.install_compose(
                    port,
                    base_path,
                    with_calguard,
                    allow_convert,
                    prompt,
                    log_fn,
                    baud=install_baud,
                    progress_cb=progress_fn,
                    confirm_reinstall=reinstall_confirm,
                    preserve_cal=preserve_cal,
                )
            except softbsl_install.SoftBSLInstallRecoveryRequired as error:
                # Keep the installer-owned port claim and exact live transport.
                # The completion callback must not reopen DS2 after erase.
                self._softbsl_install_recovery = error.recovery
                raise
            if rc != 0:
                raise RuntimeError(f"installation returned status {rc}")
        started = self._run_state_changing_task(
            task,
            on_success=lambda _r: self._on_softbsl_install_success(port),
            on_failure=lambda error: self._on_softbsl_install_failure(port, error))
        if not started:
            self._release_softbsl_port(port)
        elif reminder_key:
            self._live_settings().remove(reminder_key)

    def _on_softbsl_install_success(self, port):
        """Leave the app disconnected after a verified persistent installation."""
        self._log("Soft-BSL installation completed and verified.", "ok")
        self._release_softbsl_port(port, restore_ds2=False)
        # The Connect toggle remains checked during the install handoff. Block
        # its toggled(False) signal so this explicit teardown runs exactly once.
        signals_were_blocked = self.btn_connect.blockSignals(True)
        try:
            self._disconnect()
        finally:
            self.btn_connect.blockSignals(signals_were_blocked)
        QMessageBox.information(
            self, ui_language.tr("Soft-BSL Installed"),
            ui_language.tr("Soft-BSL was installed and verified successfully.\n\n"
            "The ECU connection was closed intentionally. Press Connect to identify the new "
            "installation; supported reads and writes will then use Soft-BSL automatically."))

    def _on_softbsl_install_failure(self, port, error):
        """Retain post-erase sessions; release the port for ordinary failures."""
        if isinstance(error, softbsl_install.SoftBSLInstallCancelled):
            self._release_softbsl_port(port)
            self._log(OperatorText('Soft-BSL installation paused safely: {0}', error), "warn")
            cancel_phase = getattr(error, "phase", None)
            if cancel_phase in ("pre_phase1", "pre_phase1_authorization"):
                if cancel_phase == "pre_phase1_authorization":
                    detail = (
                        "The ECU did not confirm the stock DS2 authorization key, "
                        "but no erase or flash command was sent and nothing was erased."
                        "\n\nTurn ignition OFF, wait at least 10 seconds, then turn "
                        "ignition ON before reconnecting or starting another write."
                    )
                else:
                    detail = (
                        "No challenge, selector, erase, or flash command was sent, "
                        "and nothing was erased."
                    )
                QMessageBox.information(
                    self,
                    ui_language.tr("Soft-BSL Installation Cancelled"),
                    ui_language.tr('The installation was cancelled before the temporary Phase 1 write. {0}\n\nThe ECU connection remains closed. Press Connect when you are ready to identify the ECU again.', detail),
                )
                return
            QMessageBox.information(
                self,
                ui_language.tr("Soft-BSL Installation Paused"),
                ui_language.tr("The temporary Phase 1 entry path was written, but Phase 2 was not started. "
                "No persistent-image erase occurred.\n\n"
                "Complete the ignition OFF → wait approximately 10 seconds → ignition ON "
                "cycle, reconnect if necessary, and run Install Soft-BSL again."),
            )
            return
        if isinstance(error, softbsl_install.SoftBSLInstallRecoveryRequired):
            self._softbsl_install_recovery = error.recovery
            self._log(OperatorText('Soft-BSL installation incomplete: {0}', error), "error")
            if self._offer_active_flash_recovery(str(error)):
                return
        self._release_softbsl_port(port)
        self._log(OperatorText('Soft-BSL installation failed: {0}', error), "error")
        QMessageBox.critical(
            self, ui_language.tr("Soft-BSL Installation Failed"),
            ui_language.tr('{0}\n\nReview the log before retrying. If the failure occurred while writing the boot/parameter region and the ECU no longer responds, use the hardware BSL recovery tab.', error))

    # ── BSL-Unbricker tab (in-process hardware-BSL recovery) ──

    def _bsl_region_choices(self):
        chip, half = self.cb_bsl_chip.currentData(), self.cb_bsl_half.currentData()
        return bsl_service.flash_regions(chip, half, family=self._bsl_family())

    def _build_bsl_tab(self):
        tab = QWidget()
        lay = QVBoxLayout(tab)
        lay.setContentsMargins(12, 12, 12, 12)
        lay.setSpacing(12)
        guidance = QVBoxLayout()
        guidance.setSpacing(4)

        warn = ui_language.caption(QLabel("⚠ BSL-Unbricker drives the CPU's built-in silicon bootstrap loader over a "
                       "dedicated DIRECT full-duplex serial tap (NOT K-line, no echo) — for a "
                       "bricked/unbootable ECU. DTR pulses RSTIN#; NMI# must be held low and ALE "
                       "sampled high at reset. Disconnect the DS2 session first."))
        warn.setWordWrap(True)
        warn.setStyleSheet("color:#e8c46a;")
        guidance.addWidget(warn)
        self.lbl_bsl_warning = warn

        order = ui_language.caption(QLabel("Last resort only — use this when the ECU no longer responds over DS2 or "
                       "Soft-BSL. Select the chip/half below, then Preview before "
                       "arming a real write."))
        order.setWordWrap(True)
        order.setStyleSheet("color:#aaa; font-style:italic;")
        guidance.addWidget(order)
        lay.addLayout(guidance)
        self.lbl_bsl_order = order

        transport = ResponsiveRow()
        transport.addWidget(ui_language.caption(QLabel("BSL Port:")))
        self.cb_bsl_port = ConfigComboBox()
        self.cb_bsl_port.setMinimumWidth(140)
        ui_language.bind(self.cb_bsl_port, "toolTip", "Dedicated FT232 COM port wired directly to ASC0 TxD0/RxD0. Hardware BSL is full-duplex "
            "and never uses K-Line echo handling.")
        transport.addWidget(self.cb_bsl_port)
        self.btn_bsl_refresh = ui_language.caption(QPushButton("⟳ Refresh"))
        self.btn_bsl_refresh.setMinimumWidth(84)
        ui_language.bind(self.btn_bsl_refresh, "toolTip", "Refresh both serial-port lists")
        self.btn_bsl_refresh.clicked.connect(self._refresh_ports)
        transport.addWidget(self.btn_bsl_refresh)
        transport.addWidget(ui_language.caption(QLabel("Baud:")))
        self.cb_bsl_baud = ConfigComboBox()
        self.cb_bsl_baud.setSizeAdjustPolicy(QComboBox.AdjustToContents)
        self.cb_bsl_baud.addItem("Low (9,600)", 9600)
        self.cb_bsl_baud.addItem("Mid (19,200)", 19200)
        self.cb_bsl_baud.addItem("High (38,400)", 38400)
        self.cb_bsl_baud.setCurrentIndex(2)
        ui_language.bind(self.cb_bsl_baud, "toolTip", "High (38,400) is the preferred rate. Use Mid or Low as a manual fallback "
            "when the adapter or direct-tap wiring is unstable.")
        transport.addWidget(self.cb_bsl_baud)
        self.lbl_bsl_transport_mode = ui_language.caption(QLabel("Direct ASC0 | 8N1 | no echo | DTR reset"))
        self.lbl_bsl_transport_mode.setWordWrap(True)
        self.lbl_bsl_transport_mode.setStyleSheet(
            "color:#7ec8e3; font-weight:bold;")
        ui_language.bind(self.lbl_bsl_transport_mode, "toolTip", "Hardware BSL uses a separate full-duplex ASC0 tap. DTR pulses the active-low ECU reset "
            "before each BSL synchronization; ALE-high and NMI#-low remain physical entry straps.")
        transport.addStretch()
        transport_status = QVBoxLayout()
        transport_status.setSpacing(4)
        transport_status.addLayout(transport)
        transport_status.addWidget(self.lbl_bsl_transport_mode)
        connection_options = QVBoxLayout()
        connection_options.setSpacing(8)
        connection_options.addLayout(transport_status)

        top = ResponsiveRow()
        family_row = ResponsiveRow()
        family_row.addWidget(ui_language.caption(QLabel("ECU:")))
        self.cb_bsl_family = ConfigComboBox()
        self.cb_bsl_family.addItems(["MS41", "MS42", "MS43"])
        family_row.addWidget(self.cb_bsl_family)
        top.addLayout(family_row)
        chip_row = ResponsiveRow()
        self.lbl_bsl_chip = ui_language.caption(QLabel("Chip:"))
        chip_row.addWidget(self.lbl_bsl_chip)
        self.cb_bsl_chip = ConfigComboBox()
        ui_language.choice(self.cb_bsl_chip, "Auto-detect", "auto")
        self.cb_bsl_chip.addItem("Intel 28F200", "28f200")
        self.cb_bsl_chip.addItem("AMD 29F200", "29f200")
        self.cb_bsl_chip.addItem("AMD 29F400", "29f400")
        chip_row.addWidget(self.cb_bsl_chip)
        top.addLayout(chip_row)
        half_row = ResponsiveRow()
        self.lbl_bsl_half = ui_language.caption(QLabel("Half (29F400 only):"))
        half_row.addWidget(self.lbl_bsl_half)
        self.cb_bsl_half = ConfigValueCombo()
        self.cb_bsl_half.addItems(["upper", "lower"])
        half_row.addWidget(self.cb_bsl_half)
        top.addLayout(half_row)
        top.addStretch()
        connection_options.addLayout(top)
        lay.addLayout(connection_options)

        # ── non-destructive reads ──
        rg = ui_language.caption(QGroupBox("Read Flash"), "title")
        rg.setStyleSheet(_SECTION_GB)
        rg.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Maximum)
        rl = QVBoxLayout(rg)
        rl.setContentsMargins(12, 12, 12, 12)
        rl.setSpacing(4)
        read_note = ui_language.caption(QLabel(
            "Full: visible 256 KB bank → standard file order; unmapped window filled with 0xFF.\n"
            "Tune: CPU/DS2 0x10000–0x15FFF → standard 24 KB file. "
            "Both save automatically to Bins; an optional extra copy is offered."))
        read_note.setWordWrap(True)
        read_note.setStyleSheet("color:#aaa;")
        rl.addWidget(read_note)
        self.lbl_bsl_read_note = read_note
        self.btn_bsl_read_full = self._op_btn(
            "Read Full Flash (256 KB)…", "#2a5d3a", self._on_bsl_read_full)
        ui_language.bind(self.btn_bsl_read_full, "toolTip", "Read the complete visible 256 KB flash bank through the direct ASC0 hardware-BSL "
            "tap. The image is converted to standard file order and saved automatically to Bins; "
            "you can then save an additional copy elsewhere.")
        self.btn_bsl_read_tune = self._op_btn(
            "Read Tune (24 KB)…", "#2a5d3a", self._on_bsl_read_tune)
        ui_language.bind(self.btn_bsl_read_tune, "toolTip", "Read CPU/DS2 addresses 0x10000–0x15FFF as the standard 24 KB calibration partial "
            "and save it automatically to Bins; you can then save an additional copy elsewhere.")
        read_actions = ResponsiveRow()
        read_actions.addWidget(self.btn_bsl_read_full, 1)
        read_actions.addWidget(self.btn_bsl_read_tune, 1)
        rl.addLayout(read_actions)
        lay.addWidget(rg)

        # ── flash (preview -> frozen plan -> execute) ──
        fg = ui_language.caption(QGroupBox("Flash Region"), "title")
        fg.setStyleSheet(_SECTION_GB)
        fl = QVBoxLayout(fg)
        fl.setContentsMargins(12, 12, 12, 12)
        fl.setSpacing(8)
        r1 = ResponsiveRow()
        r1.addWidget(ui_language.caption(QLabel("Region:")))
        self.cb_bsl_region = ConfigValueCombo()
        self.cb_bsl_region.addItems(self._bsl_region_choices())
        r1.addWidget(self.cb_bsl_region)
        self.cb_bsl_chip.currentTextChanged.connect(self._on_bsl_geometry_changed)
        self.cb_bsl_half.currentTextChanged.connect(self._on_bsl_geometry_changed)
        self.cb_bsl_region.currentTextChanged.connect(self._invalidate_bsl_plan)
        self.cb_bsl_region.currentTextChanged.connect(self._update_bsl_restore_option)
        r1.addStretch()
        r2 = ResponsiveRow()
        self.btn_bsl_ref = self._op_btn("Reference image…", "#3d3d3d", self._on_bsl_pick_ref)
        r2.addWidget(self.btn_bsl_ref)
        self._bsl_ref = None
        self._bsl_ref_sha256 = None
        self._bsl_ref_source = None
        self._bsl_ref_lbl = ui_language.caption(QLabel("(none)"))
        self._bsl_ref_lbl.setWordWrap(True)
        r2.addWidget(self._bsl_ref_lbl, 1)
        file_options = ResponsiveRow()
        file_options.addLayout(r1)
        file_options.addStretch()
        file_options.addLayout(r2, 1)
        fl.addLayout(file_options)
        r3 = ResponsiveRow()
        self.chk_bsl_fix_cksum = ui_language.caption(WrapCheckBox("Fix checksums before flashing"))
        self.chk_bsl_force = ui_language.caption(WrapCheckBox("Force (override cross-variant / bad-checksum guard — brick risk)"))
        self.chk_bsl_exact_restore = ui_language.caption(WrapCheckBox("Restore exact backup (replace identity and retained data)"))
        ui_language.bind(self.chk_bsl_exact_restore, "toolTip", "Full recovery normally preserves valid live identity and retained data. "
            "Enable only to restore these areas from the selected exact ECU backup.")
        self.chk_bsl_fix_cksum.toggled.connect(self._invalidate_bsl_plan)
        self.chk_bsl_force.toggled.connect(self._invalidate_bsl_plan)
        self.chk_bsl_exact_restore.toggled.connect(self._invalidate_bsl_plan)
        self.chk_bsl_exact_restore.toggled.connect(self._on_bsl_exact_restore_changed)
        r3.addWidget(self.chk_bsl_fix_cksum)
        r3.addWidget(self.chk_bsl_force)
        r3.addWidget(self.chk_bsl_exact_restore)
        r3.addStretch()
        fl.addLayout(r3)

        self._bsl_preview = _CompactTextEdit()
        self._bsl_preview.setReadOnly(True)
        self._bsl_preview.setFont(monospace_font(self))
        self._bsl_preview.setStyleSheet("background:#1a1a1a; color:#aaa; border:1px solid #444; padding:2px;")
        fl.addWidget(self._bsl_preview)

        r4 = ResponsiveRow()
        self.btn_bsl_dryrun = self._op_btn("Review Flash Plan…", "#3d3d3d", self._on_bsl_dry_run)
        self.btn_bsl_arm = self._op_btn("Confirm and Flash…", "#7a2d2d", self._on_bsl_arm)
        self.btn_bsl_arm.setEnabled(False)
        self._bsl_plan = None
        r4.addWidget(self.btn_bsl_dryrun)
        r4.addWidget(self.btn_bsl_arm)
        r4.addStretch()
        fl.addLayout(r4)
        lay.addWidget(fg, 1)

        # ── diagnostics (collapsed by default) ──
        diag = ui_language.caption(QGroupBox("Diagnostics (Advanced)"), "title")
        self.bsl_diag_group = diag
        diag.setStyleSheet(_SECTION_GB)
        diag.setCheckable(True)
        diag.setChecked(False)
        diag_lay = QVBoxLayout(diag)
        diag_inner = QWidget()
        diag_inner.setVisible(False)
        diag.toggled.connect(diag_inner.setVisible)
        diag_lay.addWidget(diag_inner)
        dg = ResponsiveRow(diag_inner)
        self.btn_bsl_sync = self._op_btn("Sync", "#3d3d3d", self._on_bsl_sync)
        self.btn_bsl_id = self._op_btn("Chip ID", "#3d3d3d", self._on_bsl_id)
        self.btn_bsl_businfo = self._op_btn("Bus Info", "#3d3d3d", self._on_bsl_businfo)
        self.btn_bsl_alias = self._op_btn("Verify Alias", "#3d3d3d", self._on_bsl_verify_alias)
        for button in (self.btn_bsl_sync, self.btn_bsl_id,
                       self.btn_bsl_businfo, self.btn_bsl_alias):
            dg.addWidget(button)
        self.btn_bsl_vpp = self._op_btn("VPP On", "#7a2d2d", self._on_bsl_vpp_on)
        self.btn_bsl_vpp.setEnabled(False)
        dg.addWidget(self.btn_bsl_vpp)
        dg.addStretch()
        lay.addWidget(diag)

        self.cb_bsl_port.currentTextChanged.connect(self._invalidate_bsl_plan)
        self.cb_bsl_baud.currentIndexChanged.connect(self._invalidate_bsl_plan)
        self._bsl_ms41_labels = [
            (widget, prop, widget.property("_i18n_" + prop)[0])
            for widget in (self.lbl_bsl_warning, self.lbl_bsl_order, self.lbl_bsl_transport_mode,
                           self.lbl_bsl_read_note, self.btn_bsl_read_full, self.btn_bsl_read_tune,
                           self.cb_bsl_port, self.cb_bsl_baud)
            for prop in ("text", "toolTip") if widget.property("_i18n_" + prop)]
        self.cb_bsl_family.currentTextChanged.connect(self._on_bsl_family_changed)
        self._on_bsl_family_changed()

        self._bsl_tab_index = ui_language.tab(self.tabs, tab, "  BSL-Unbricker  ")

    def _acquire_bsl_port(self):
        port = self.cb_bsl_port.currentText()
        if not port or port.startswith("("):
            QMessageBox.warning(
                self, ui_language.tr("No BSL Serial Port"),
                ui_language.tr("Select the hardware-BSL COM port in the BSL-Unbricker tab."))
            return None
        try:
            self._port_owner.acquire("bsl")
        except PortBusyError as e:
            QMessageBox.warning(self, ui_language.tr("Port Busy"),
                                ui_language.tr("The port is held by '{0}'. Disconnect the DS2 session first.", e.holder))
            return None
        return port

    def _bsl_chip_half(self):
        if self._bsl_family() != "MS41":
            return "29f400", "full"
        return self.cb_bsl_chip.currentData(), self.cb_bsl_half.currentData()

    def _bsl_family(self):
        return self.cb_bsl_family.currentText()

    def _bsl_baud(self):
        return int(self.cb_bsl_baud.currentData())

    def _bsl_transport_options(self):
        family = self._bsl_family()
        return dict(baud=self._bsl_baud(), family=family,
                    reset_line="dtr" if family == "MS41" else None)

    def _on_bsl_family_changed(self, *_args):
        family = self._bsl_family()
        ms41 = family == "MS41"
        self.cb_bsl_baud.blockSignals(True)
        self.cb_bsl_baud.clear()
        rates = (bsl_service.BSL_BAUD_RATES if ms41 else
                 bsl_service.MS42_MS43_BSL_BAUD_RATES[family])
        for rate in rates:
            self.cb_bsl_baud.addItem(f"{rate:,}", rate)
        self.cb_bsl_baud.setCurrentIndex(2 if ms41 else 0)
        self.cb_bsl_baud.blockSignals(False)
        for widget in (self.lbl_bsl_chip, self.cb_bsl_chip, self.lbl_bsl_half,
                       self.cb_bsl_half, self.chk_bsl_force, self.btn_bsl_businfo,
                       self.btn_bsl_alias, self.btn_bsl_vpp):
            widget.setVisible(ms41)
        self.chk_bsl_exact_restore.setChecked(False)
        if ms41:
            for widget, prop, source in self._bsl_ms41_labels:
                ui_language.bind(widget, prop, source)
        else:
            tune_kb = ms42_ms43_image.PROFILES[family].partial_size // 1024
            ui_language.bind(self.lbl_bsl_warning, "text", '{0} hardware BSL uses K-line with echo. Enter hardware boot mode manually using verified instructions for your ECU, then start an operation. Disconnect the DS2 session first; this route does not pulse DTR or reset the ECU.', family)
            ui_language.bind(self.lbl_bsl_order, "text", "Recovery for an unbootable ECU. Each operation needs fresh hardware boot entry. "
                "Full recovery preserves valid live identity and retained data unless exact restore is selected.")
            ui_language.bind(self.lbl_bsl_transport_mode, "text", "K-line | 8N1 | echo | manual boot entry")
            ui_language.bind(self.lbl_bsl_transport_mode, "toolTip", "Bootstrap: 38,400 baud; selected baud applies to the RAM agent.")
            ui_language.bind(self.cb_bsl_port, "toolTip", "K-line adapter connected to the manually bootstrapped ECU.")
            ui_language.bind(self.cb_bsl_baud, "toolTip", "RAM-agent transfer rate; bootstrap remains at 38,400 baud.")
            ui_language.bind(self.lbl_bsl_read_note, "text", 'Full: raw 512 KB flash. Tune: {0} KB calibration. Both save automatically to Bins; an optional extra copy is offered.', tune_kb)
            ui_language.bind(self.btn_bsl_read_full, "text", "Read Full Flash (512 KB)…")
            ui_language.bind(self.btn_bsl_read_tune, "text", 'Read Tune ({0} KB)…', tune_kb)
            ui_language.bind(self.btn_bsl_read_full, "toolTip", "Read all 512 KB in raw file order and save automatically to Bins.")
            ui_language.bind(self.btn_bsl_read_tune, "toolTip", 'Read the {0} {1} KB calibration and save automatically to Bins.', family, tune_kb)
        self._on_bsl_geometry_changed()
        self._update_bsl_restore_option()

    def _update_bsl_restore_option(self, *_args):
        available = self._bsl_family() != "MS41" and self.cb_bsl_region.currentData() == "all"
        self.chk_bsl_exact_restore.setVisible(available)
        if not available:
            self.chk_bsl_exact_restore.setChecked(False)

    def _on_bsl_exact_restore_changed(self, checked):
        if checked:
            self.chk_bsl_fix_cksum.setChecked(False)
        self.chk_bsl_fix_cksum.setEnabled(not checked and not getattr(self, "_task_busy", False))

    def _invalidate_bsl_plan(self, *_args):
        self._bsl_plan = None
        if hasattr(self, "btn_bsl_arm"):
            self.btn_bsl_arm.setEnabled(False)

    def _on_bsl_geometry_changed(self, *_args):
        current = self.cb_bsl_region.currentData()
        self.cb_bsl_region.blockSignals(True)
        self.cb_bsl_region.clear()
        choices = self._bsl_region_choices()
        self.cb_bsl_region.addItems(choices)
        if current in choices:
            self.cb_bsl_region.select_source(current)
        self.cb_bsl_region.blockSignals(False)
        self.cb_bsl_half.setEnabled(self._bsl_family() == "MS41" and self.cb_bsl_chip.currentData() == "29f400")
        self._update_bsl_vpp_control(not getattr(self, "_task_busy", False))
        self._invalidate_bsl_plan()

    def _update_bsl_vpp_control(self, controls_enabled=True):
        """Explain and enforce that manual VPP control is Intel-28F200-only."""
        chip = self.cb_bsl_chip.currentData()
        self.btn_bsl_vpp.setEnabled(bool(controls_enabled) and self._bsl_family() == "MS41" and chip == "28f200")
        if chip == "28f200":
            ui_language.bind(self.btn_bsl_vpp, "text", "VPP On")
            tip = (
                "Temporarily drive P2.6 to enable the external 12 V VPP/RP# rail for an Intel "
                "28F200 voltage check. The next BSL command or ECU reset turns it off.")
        elif chip == "auto":
            ui_language.bind(self.btn_bsl_vpp, "text", "VPP On (select 28F200)")
            tip = (
                "Disabled while Chip is Auto-detect. Select Intel 28F200 to test its external "
                "12 V VPP/RP# rail; AMD/JEDEC flash parts are single-supply.")
        else:
            ui_language.bind(self.btn_bsl_vpp, "text", "VPP N/A (AMD)")
            tip = (
                "Not applicable to AMD/JEDEC 29F200/29F400 flash. These chips are single-supply "
                "and do not use the Intel 12 V VPP control.")
        self.btn_bsl_vpp.setToolTip(tip)

    def _set_bsl_controls_enabled(self, enabled):
        if not hasattr(self, "btn_bsl_dryrun"):
            return
        for widget in (self.cb_bsl_family, self.cb_bsl_port, self.btn_bsl_refresh, self.cb_bsl_baud,
                       self.cb_bsl_chip, self.cb_bsl_region, self.chk_bsl_fix_cksum,
                       self.chk_bsl_force, self.btn_bsl_ref, self.btn_bsl_dryrun,
                       self.btn_bsl_sync, self.btn_bsl_id, self.btn_bsl_businfo,
                       self.btn_bsl_alias, self.btn_bsl_read_full,
                       self.btn_bsl_read_tune, self.chk_bsl_exact_restore):
            widget.setEnabled(enabled)
        self.cb_bsl_half.setEnabled(enabled and self._bsl_family() == "MS41" and self.cb_bsl_chip.currentData() == "29f400")
        self.chk_bsl_fix_cksum.setEnabled(enabled and not self.chk_bsl_exact_restore.isChecked())
        self._update_bsl_vpp_control(enabled)
        self.btn_bsl_arm.setEnabled(enabled and self._bsl_plan is not None)
        self._apply_transmission_recovery_quarantine()

    def _on_bsl_pick_ref(self):
        path, _ = QFileDialog.getOpenFileName(self, ui_language.tr("Reference Image"), "", ui_language.file_filters("Binary (*.bin);;All Files (*)"))
        if path:
            self._bsl_ref = path
            self._bsl_ref_sha256 = None
            self._bsl_ref_source = None
            self._bsl_ref_lbl.setText(os.path.basename(path))
            self._invalidate_bsl_plan()

    def _on_bsl_dry_run(self):
        self._invalidate_bsl_plan()
        self._bsl_preview.clear()
        family = self._bsl_family()
        if not self._bsl_ref:
            QMessageBox.warning(
                self, ui_language.tr("Reference Image Required"),
                ui_language.tr('Select a matching {0} calibration or full reference image before previewing the plan.', family))
            return
        port = self.cb_bsl_port.currentText()
        if not port or port.startswith("("):
            QMessageBox.warning(
                self, ui_language.tr("No BSL Serial Port"),
                ui_language.tr("Select the hardware-BSL COM port in this tab. Preview records that port "
                "but does not open it."))
            return
        chip, half = self._bsl_chip_half()
        if chip == "auto":
            QMessageBox.warning(
                self, ui_language.tr("Select Flash Chip"),
                ui_language.tr("Auto-detect is safe for Chip ID only. Select Intel 28F200, AMD 29F200, "
                "or AMD 29F400 before reviewing a flash plan because their erase "
                "geometries differ."))
            return
        region = self.cb_bsl_region.currentData()
        fix_cksum = self.chk_bsl_fix_cksum.isChecked()
        force = family == "MS41" and self.chk_bsl_force.isChecked()
        ref = self._bsl_ref
        lines = []
        try:
            plan = bsl_service.create_flash_plan(
                port, region, ref, chip, half, fix_cksum, force,
                **self._bsl_transport_options(),
                preserve_identity=not self.chk_bsl_exact_restore.isChecked())
            # Check the same snapshot the plan will use, without reopening the file.
            if (self._bsl_ref_sha256 is not None
                    and hashlib.sha256(plan.ref_bytes).hexdigest() != self._bsl_ref_sha256):
                raise ValueError("catalogue file failed its content check")
            if region == "all" and self._family_boot_incomplete(plan.ref_bytes, self._bsl_ref_source):
                raise ValueError(self._incomplete_boot_message())
        except Exception as error:
            QMessageBox.warning(self, ui_language.tr("Invalid BSL Plan"), ui_language.operator_message(error))
            return
        rc = bsl_service.flash_dry_run(plan, lines.append)
        preview = "\n".join(lines)
        for old, new in (
            ("DRY RUN", "PLAN REVIEW COMPLETE"),
            ("Dry-run", "Plan review"),
            ("dry-run", "plan review"),
            ("--arm", "Confirm and Flash"),
            ("--fix-checksums", "'Fix checksums before flashing'"),
            ("--force", "'Force' override"),
            ("--half lower", "Lower half"),
            ("--half upper", "Upper half"),
            ("--cpu-order", "CPU-order output"),
            ("`dump --file-order`", "a standard file-order dump"),
        ):
            preview = preview.replace(old, new)
        self._bsl_preview.setPlainText(preview)
        self._bsl_plan = plan if rc == 0 else None
        self.btn_bsl_arm.setEnabled(self._bsl_plan is not None)
        if rc != 0:
            self._log(OperatorText('BSL flash-plan review failed (exit {0})', rc), "error")

    def _on_bsl_arm(self):
        plan = self._bsl_plan
        if plan is None:
            QMessageBox.warning(self, ui_language.tr("Preview Required"), ui_language.tr("Preview this exact flash plan first."))
            return
        port = self._acquire_bsl_port()
        if not port:
            return
        if port != plan.port or self._bsl_family() != plan.family:
            self._port_owner.release("bsl")
            self._invalidate_bsl_plan()
            QMessageBox.warning(self, ui_language.tr("Plan Changed"), ui_language.tr("The selected port or ECU family changed. Preview again."))
            return
        chip, region = plan.chip, plan.region
        chip_label = {
            "28f200": "Intel 28F200",
            "29f200": "AMD 29F200",
            "29f400": "AMD 29F400",
        }.get(chip, chip)
        force_note = ("\n\nFORCE IS ENABLED: checksum and variant safety guards may be overridden."
                      if plan.force else "")
        if plan.family == "MS41":
            transport = (f"{chip_label} over the direct ASC0 hardware-BSL link using {plan.port} "
                         f"at {plan.baud:,} baud, no echo, with DTR reset")
        else:
            transport = (f"the explicitly selected {plan.family} using {plan.port}, K-line with echo, "
                         f"manual boot entry and a {plan.baud:,}-baud RAM agent")
            if region == "all":
                force_note = ("\n\nValid live identity and retained data will be preserved."
                              if plan.preserve_identity else
                              "\n\nEXACT RESTORE: identity and retained data will be replaced by the selected backup.")
        ok = typed_confirmation(
            self, ui_language.tr("BRICK-CLASS — Hardware BSL Flash"),
            ui_language.tr("This ERASES + PROGRAMS + VERIFIES region '{0}' on {1}. A failed/interrupted write can leave the ECU unbootable by anything but this same tool.{2}\n\nType  FLASH {3}  to proceed:", region, transport, force_note, region.upper()),
            f"FLASH {region.upper()}")
        if not ok:
            self._port_owner.release("bsl")
            return
        def task(log_fn, progress_fn):
            rc = bsl_service.flash_arm(plan, log_fn, progress_fn)
            if rc != 0:
                raise RuntimeError(f"flash failed with code {rc}")
        started = self._run_state_changing_task(
                       task,
                       on_success=lambda _r: (self._port_owner.release("bsl"),
                                              self._invalidate_bsl_plan(),
                                              self._log(OperatorText("BSL flash of '{0}' complete", region), "ok"),
                                              QMessageBox.information(
                                                  self, ui_language.tr("BSL Flash Complete"),
                                                  ui_language.tr("Region '{0}' was erased, programmed, and verified.\n\nReset the ECU and remove the BSL entry straps before normal use.", region))),
                       on_failure=lambda e: (self._port_owner.release("bsl"),
                                             self._log(OperatorText('BSL flash failed: {0}', e), "error"),
                                             QMessageBox.critical(
                                                 self, ui_language.tr("BSL Flash Failed"),
                                                 ui_language.tr('{0}\n\nKeep the BSL entry wiring available. Do not assume the written region is valid; review the log and retry recovery as needed.', e))))
        if not started:
            self._port_owner.release("bsl")

    def _run_bsl_diag(
            self, fn, *extra_args, label, state_changing=False):
        port = self._acquire_bsl_port()
        if not port:
            return
        chip, half = self._bsl_chip_half()
        options = self._bsl_transport_options()
        def task(log_fn, progress_fn):
            bsl_service._log_transport(log_fn, port, options["baud"], options["reset_line"], options["family"])
            rc = fn(
                port, *extra_args, chip, half, log_fn,
                **options, progress=progress_fn)
            if rc != 0:
                raise RuntimeError(f"{label} exited with code {rc}")
        run = (
            self._run_state_changing_task
            if state_changing else self._run_task
        )
        started = run(
            task,
            on_success=lambda _r: (
                self._port_owner.release("bsl"), self._log(OperatorText('{0} complete', label))),
            on_failure=lambda e: (
                self._port_owner.release("bsl"),
                self._log(OperatorText('{0} failed: {1}', label, e), "error")),
        )
        if state_changing and not started:
            self._port_owner.release("bsl")

    def _on_bsl_sync(self):
        self._run_bsl_diag(bsl_service.sync, label="BSL sync")

    def _on_bsl_id(self):
        self._run_bsl_diag(bsl_service.chip_id, label="BSL chip ID")

    def _on_bsl_businfo(self):
        self._run_bsl_diag(bsl_service.businfo, label="BSL bus info")

    def _on_bsl_verify_alias(self):
        self._run_bsl_diag(bsl_service.verify_alias, label="BSL verify-alias")

    def _on_bsl_vpp_on(self):
        if self._bsl_family() != "MS41":
            return
        if QMessageBox.warning(
                self, ui_language.tr("Enable Intel Programming Voltage"),
                ui_language.tr("Enable the Intel 28F200 programming-voltage output (P2.6) so you can measure "
                "approximately 12 V at VPP? This control is not used for AMD/JEDEC flash. The "
                "next hardware-BSL command or ECU reset turns it off."),
                QMessageBox.Yes | QMessageBox.Cancel, QMessageBox.Cancel) != QMessageBox.Yes:
            return
        self._run_bsl_diag(
            bsl_service.vpp_on, label="BSL VPP-on", state_changing=True)

    def _on_bsl_read_full(self):
        self._on_bsl_dump("full")

    def _on_bsl_read_tune(self):
        self._on_bsl_dump("tune")

    def _on_bsl_dump(self, mode):
        """Read a full or tune image through hardware BSL, save it, and catalogue it."""
        if mode not in ("full", "tune"):
            raise ValueError(f"unsupported BSL dump mode: {mode}")
        family = self._bsl_family()
        full_size, tune_size = (MS41ECU.FULL_ROM_SIZE, MS41ECU.TUNE_SIZE) if family == "MS41" else (
            ms42_ms43_image.FULL_SIZE, ms42_ms43_image.PROFILES[family].partial_size)
        size = full_size if mode == "full" else tune_size
        kind = f"full {size // 1024} KB flash" if mode == "full" else f"{size // 1024} KB tune"
        stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        suggested = f"{family.lower()}_bsl_{mode}_{stamp}.bin"
        port = self._acquire_bsl_port()
        if not port:
            return
        try:
            temporary = tempfile.TemporaryDirectory(prefix=f"bimmerstein_bsl_{mode}_")
            path = os.path.join(temporary.name, "read.bin")
        except OSError as error:
            self._port_owner.release("bsl")
            QMessageBox.critical(
                self, ui_language.tr("BSL Read Failed"),
                ui_language.tr('Could not prepare temporary storage for the {0}:\n{1}', kind, error))
            return
        chip, half = self._bsl_chip_half()
        options = self._bsl_transport_options()
        read_fn = bsl_service.dump_full if mode == "full" else bsl_service.dump_tune

        def remove_temporary_output():
            try:
                temporary.cleanup()
            except OSError:
                pass

        def task(log_fn, progress_fn):
            bsl_service._log_transport(log_fn, port, options["baud"], options["reset_line"], family)
            log_fn(OperatorText('Reading {0} {1} through hardware BSL.', family, kind))
            rc = read_fn(
                port, path, chip, half, log_fn, progress_fn,
                **options)
            if rc != 0:
                raise RuntimeError(f"hardware-BSL {mode} read exited with code {rc}")
            with open(path, "rb") as handle:
                data = handle.read()
            if len(data) != size:
                raise RuntimeError(
                    f"hardware-BSL {mode} read saved {len(data):,} bytes; expected {size:,}")
            return data

        def on_success(data):
            self._port_owner.release("bsl")
            try:
                entry = self._backup_mgr.add_data(
                    data, suggested, source="BSL-Unbricker read",
                    notes=(f"{family} hardware BSL {mode} read at {options['baud']:,} baud; "
                           f"chip={chip}, half={half}"))
            except Exception as error:
                self._save_unarchived_read(data, suggested, error)
                remove_temporary_output()
                return
            remove_temporary_output()
            self._refresh_backup_table()
            self._log(
                OperatorText('BSL {0} read complete: {1}', mode, entry.path), "ok")
            copy_label = (
                f"BSL Full Flash ({size // 1024} KB)" if mode == "full" else f"BSL Tune ({size // 1024} KB)")
            self._offer_additional_read_copy(
                data, entry, copy_label, dialog_title="BSL Read Complete")

        def on_failure(error):
            self._port_owner.release("bsl")
            remove_temporary_output()
            self._log(OperatorText('BSL {0} read failed: {1}', mode, error), "error")
            QMessageBox.critical(
                self, ui_language.tr("BSL Read Failed"),
                ui_language.tr('The {0} could not be read completely:\n{1}\n\nNo incomplete image was added to Bins.', kind, error))

        self._run_task(task, on_success=on_success, on_failure=on_failure)

    # ── Patches tab ──────────────────────────────────────────────────────

    def _build_patches_tab(self):
        tab = QWidget()
        lay = QVBoxLayout(tab)
        self._patch_base = None
        self._patch_base_source = ""
        self._patch_checkboxes = {}
        self._patch_rows = {}
        self._patch_installed_ids = set()
        self._patch_entries = {}
        self._patch_parameter_groups = {}
        self._patch_configure_buttons = {}
        self._patch_remove_buttons = {}
        self._patch_revision = 0
        self._patch_parameter_changes = {}
        self._patch_removed_ids = set()
        self._patch_boot_removals = ""
        self._patch_change_base = None
        self._patch_dependency_sync = False

        bar = ResponsiveRow()
        btn_load = ui_language.caption(QPushButton("Load Base .bin…"))
        btn_load.clicked.connect(self._on_patches_load_base)
        bar.addWidget(btn_load)
        self.btn_import_patch_list = ui_language.caption(QPushButton("Import patch list…"))
        self.btn_import_patch_list.clicked.connect(self._import_patch_list)
        bar.addWidget(self.btn_import_patch_list)
        self.btn_patches_read = ui_language.caption(QPushButton("Read Base from ECU"))
        self.btn_patches_read.setEnabled(False)
        ui_language.bind(self.btn_patches_read, "toolTip", "Read a full ROM through the connected ECU family's normal read workflow.")
        self.btn_patches_read.clicked.connect(self._on_patches_read_ecu)
        bar.addWidget(self.btn_patches_read)
        bar.addStretch()
        lay.addLayout(bar)

        self.lbl_patch_base = ui_language.caption(_ElidedLabel("No base loaded."))
        ui_language.bind(self.lbl_patch_base, "accessibleName", "Patch base image")
        self.lbl_patch_base.setStyleSheet("color:#aaa;")

        self._patch_group = QWidget()
        self._patch_group_lay = QVBoxLayout(self._patch_group)
        self._patch_group_lay.setContentsMargins(0, 0, 0, 0)
        self._patch_header = None
        self._patch_columns = []
        self._patch_wide_width = 0
        self._patch_status_labels = {}
        self._patch_placeholder = ui_language.caption(QLabel("Load a base image to see the patches that apply to it."))
        self._patch_placeholder.setStyleSheet("color:#aaa;")
        self._patch_group_lay.addWidget(self._patch_placeholder)
        self.patches_splitter = _PanelSplitter("patches", Qt.Vertical, [320, 96])
        patch_scroll = _PatchListScroll()
        patch_scroll.setWidgetResizable(True)
        patch_scroll.setFrameShape(QScrollArea.NoFrame)
        patch_scroll.setWidget(self._patch_group)
        self._native_patch_scroll = patch_scroll
        patch_scroll.widthChanged.connect(self._fit_patch_columns)
        self._external_patches = ExternalPatchesPanel(self)
        self._external_patches.hide()
        self._external_patches.changed.connect(self._patch_document_changed)
        self._patch_group_lay.setAlignment(Qt.AlignTop)
        self.patches_splitter.addWidget(patch_scroll)
        lay.addWidget(self.patches_splitter, 1)
        output_panel = QWidget()
        output_layout = QVBoxLayout(output_panel)
        output_layout.setContentsMargins(0, 0, 0, 0)
        self.patches_splitter.addWidget(output_panel)
        self.patches_splitter.setStretchFactor(0, 1)
        self.patches_splitter.setStretchFactor(1, 0)

        draft_actions = QWidget()
        build_bar = ResponsiveRow(draft_actions)
        build_bar.setContentsMargins(0, 0, 0, 0)
        self.btn_patches_build = ui_language.caption(QPushButton("Save to Bins…"))
        self.btn_patches_build.setEnabled(False)
        self.btn_patches_build.clicked.connect(self._on_patches_build)
        build_bar.addWidget(self.btn_patches_build)
        self.btn_patches_flash = ui_language.caption(QPushButton("Flash without saving…"))
        ui_language.bind(self.btn_patches_flash, "toolTip", "Review the modified image for flashing or export without adding it to Bins.")
        self.btn_patches_flash.setEnabled(False)
        self.btn_patches_flash.clicked.connect(lambda: self._on_patches_build(temporary=True))
        build_bar.addWidget(self.btn_patches_flash)
        build_bar.addStretch()
        output_layout.addWidget(draft_actions)
        self._patch_saved_actions = SavedImageActions(self, draft_actions=draft_actions)
        output_layout.addWidget(self._patch_saved_actions)

        self.patches_log = _CompactTextEdit()
        self.patches_log.setReadOnly(True)
        self.patches_log.setFont(QFont("Courier New", 9))
        self.patches_log.setStyleSheet("background:#1a1a1a;color:#aaa;border:1px solid #444;padding:2px;")
        self.patches_log.setMinimumHeight(3 * self.patches_log.fontMetrics().lineSpacing() + 8)
        self.patches_log.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Ignored)
        output_layout.addWidget(self.patches_log, 1)

        self._patch_tab_index = ui_language.tab(self.tabs, tab, "  Patches  ")

    def _set_patch_base(self, data, source, *, reset_changes=True):
        if len(data) == ms42_ms43_image.FULL_SIZE:
            data = bytes(data)
            ms42_ms43_image.extract_calibration(data)
            info = ms42_ms43_image.image_identity(data)
            self._external_patches.open_image(data)
            self._patch_saved_actions.clear()
            self._set_patch_panel(self._external_patches)
            self._patch_base, self._patch_base_source = data, source
            summary = f"{os.path.basename(source)} · {info['family']} {info['software_id']}"
            self.lbl_patch_base.setText(summary)
            self.lbl_patch_base.setToolTip(source)
            self.lbl_patch_base.setAccessibleDescription(summary)
            self.lbl_patch_base.setStyleSheet("color:#aaa;")
            self._update_patch_buttons()
            return
        self._set_patch_panel(self._native_patch_scroll)
        selected = {
            pid for pid, cb in self._patch_checkboxes.items()
            if not reset_changes and cb.isChecked() and pid not in self._patch_installed_ids
        }
        data = bytes(data)
        r = MS41ECU.resolve_version(data)
        self._patch_saved_actions.clear()
        self._patch_base = data
        self._patch_base_source = source
        if reset_changes:
            self._patch_removed_ids.clear()
            self._patch_parameter_changes.clear()
            self._patch_change_base = data
            self._patch_boot_removals = self._saved_boot_removals(source, data)
        brief_source = "ECU read" if source.startswith("ECU read") else os.path.basename(source)
        program, calibration = r["program"] or "?", r["cal"] or "?"
        summary = "Base: {0} · Program {1} · Cal {2}"
        detail = "Base: {0}  —  program {1} / cal {2}"
        args = (source, program, calibration)
        if r["hybrid"]:
            summary = "⚠ Hybrid · " + summary
            detail += "   ⚠ HYBRID: {3}"
            args += (r["hybrid"],)
        ui_language.bind(self.lbl_patch_base, "text", summary, brief_source, program, calibration)
        ui_language.bind(self.lbl_patch_base, "toolTip", detail, *args)
        ui_language.bind(self.lbl_patch_base, "accessibleDescription", detail, *args)
        self.lbl_patch_base.setStyleSheet("color:#e8c46a;" if r["hybrid"] else "color:#aaa;")
        self._refresh_patch_list(selected)

    def _set_patch_panel(self, panel):
        if self.patches_splitter.widget(0) is not panel:
            old = self.patches_splitter.replaceWidget(0, panel)
            old.hide()
            old.setParent(self)
            panel.show()

    def _import_patch_list(self):
        path, _ = QFileDialog.getOpenFileName(self, ui_language.tr("Import community patch list"), "", ui_language.file_filters("XDF patch list (*.xdf)"))
        if path:
            try:
                title = self._external_patches.import_catalog(path)
                self.patches_log.append(ui_language.tr("Imported patch list:") + " " + escape(title))
            except (OSError, ValueError) as error:
                QMessageBox.warning(self, ui_language.tr("Patch list import failed"), ui_language.operator_message(error))

    def _on_patch_remove(self, patch_id):
        """Revert one already-applied patch from the loaded base (restores its stock bytes),
        so it can be re-patched with something else (e.g. ignition_cut V1-V4 -> V5)."""
        if self._patch_base is None:
            return
        remove = self._patch_remove_buttons.get(patch_id)
        if remove is not None and not remove.isEnabled():
            return
        title = patch_service.definitions().get(patch_id, {}).get("title", patch_id)
        if QMessageBox.question(
                self, ui_language.tr("Remove Patch"),
                ui_language.tr("Remove '{0}' from the loaded base?\n\n{1}\n\nThis restores the original stock bytes at every offset this patch touched. Declared parameter values remain in calibration but become inactive. Choose Save to Bins or Flash without saving to apply your changes.", patch_id, title),
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        try:
            new_data = patch_service.revert_patch(self._patch_base, patch_id)
        except patch_service.PatchError as e:
            QMessageBox.critical(self, ui_language.tr("Remove Failed"), ui_language.tr(str(e)))
            self.patches_log.append(ui_language.tr("REMOVE FAILED: {0}", escape(ui_language.operator_message(e))))
            return
        self.patches_log.append(ui_language.tr("Removed {0} — restored stock bytes.", patch_id))
        self._patch_parameter_changes.pop(patch_id, None)
        for pid, entry in self._patch_entries.items():
            if entry.get("retained_by") and any(old["id"] == patch_id for old in entry["legacy"]):
                box = self._patch_checkboxes[pid]
                with QSignalBlocker(box):
                    box.setChecked(False)
                self._patch_parameter_changes.pop(pid, None)
        self._patch_removed_ids.add(patch_id)
        self._set_patch_base(
            new_data,
            f"{self._patch_base_source} (patch removed: {patch_id})",
            reset_changes=False,
        )

    def _refresh_patch_list(self, selected=()):
        self._patch_columns = []
        self._patch_status_labels = {}
        if self._patch_header is not None:
            self._patch_header.setParent(None)
            self._patch_header.deleteLater()
            self._patch_header = None
        for row in self._patch_rows.values():
            row.close()
            row.setParent(None)
            row.deleteLater()
        self._patch_rows = {}
        self._patch_checkboxes = {}
        self._patch_installed_ids = set()
        self._patch_entries = {}
        self._patch_parameter_groups = {}
        self._patch_configure_buttons = {}
        self._patch_remove_buttons = {}
        avail = patch_service.available_patches(self._patch_base) if self._patch_base else []
        if not avail:
            ui_language.bind(self._patch_placeholder, "text", "No patches match this base's version.")
            self._patch_placeholder.setVisible(True)
            pending_removals = bool(self._patch_removed_ids)
            pending_parameters = bool(self._patch_parameter_changes)
            self._patch_document_changed()
            if pending_removals or pending_parameters:
                ui_language.bind(self.btn_patches_build, "toolTip", "Save the image with pending patch changes to Bins.")
            return
        self._patch_placeholder.setVisible(False)
        self._patch_entries = {patch["id"]: patch for patch in avail}
        try:
            self._patch_parameter_groups = {
                group["patch_id"]: group
                for group in patch_service.editable_parameters(self._patch_base)
            }
        except patch_service.PatchError:
            self._patch_parameter_groups = {}
        definitions = patch_service.definitions()
        short_names = {
            "softbsl_loader": "Soft-BSL",
            "cal_guard": "CalGuard",
        }
        header = QWidget()
        header.setObjectName("patch_table_header")
        header.setAttribute(Qt.WA_StyledBackground, True)
        header.setStyleSheet("QWidget#patch_table_header{background:#303030;border-bottom:1px solid #444;}")
        header_font = self._patch_group.font()
        header_font.setBold(True)
        header.setFont(header_font)
        metrics = header.fontMetrics()
        column_widths = {
            1: max(metrics.horizontalAdvance(ui_language.tr(text)) for text in
                   ["Version"] + [p.get("version", "") for p in avail]) + 8,
            2: max(metrics.horizontalAdvance(ui_language.tr(text)) for text in
                   ["Maturity"] + [p.get("maturity", "—") for p in avail]) + 8,
            3: max(metrics.horizontalAdvance(ui_language.tr(text)) for text in
                   ("Installed", "Not installed", "Install pending", "Removal pending", "State")) + 8,
            4: max(metrics.horizontalAdvance(ui_language.tr(text)) for text in
                   ["Validation"] + [p.get("validation", "—") for p in avail]) + 8,
        }
        probe_button = QPushButton()
        probe_button.setFont(self._patch_group.font())
        action_width = 0
        for text in ("Configure *", "✕ Remove", "Details"):
            probe_button.setText(ui_language.tr(text))
            action_width = max(action_width, probe_button.sizeHint().width())
        probe_button.deleteLater()
        column_widths.update({column: action_width for column in (5, 6, 7)})
        header_layout = _PatchColumns()
        header.setLayout(header_layout)
        header_layout.setContentsMargins(0, 5, 0, 5)
        self._patch_columns.append(header_layout)
        for column, name, title in (
                (0, "patch", "Patch"), (1, "version", "Version"),
                (2, "maturity", "Maturity"), (3, "state", "State"),
                (4, "validation", "Validation"), (5, "actions", "Actions")):
            label = ui_language.caption(QLabel(title))
            label.setObjectName(f"patch_header_{name}")
            label.setStyleSheet("color:#aaa;")
            if column == 0:
                label.setIndent(18)
                header_layout.addWidget(label, 0, 0)
            else:
                label.setFixedWidth(column_widths[column] if column < 5 else action_width * 3 + 16)
                label.setAlignment(Qt.AlignCenter)
                (header_layout.metadata if column < 5 else header_layout.actions).addWidget(label)
        self._patch_group_lay.addWidget(header)
        self._patch_header = header
        for p in avail:
            row = QWidget()
            row_layout = QVBoxLayout(row)
            row_layout.setContentsMargins(0, 4, 0, 4)
            row_layout.setSpacing(4)
            rlay = _PatchColumns()
            self._patch_columns.append(rlay)
            cells = {}
            for column, width in column_widths.items():
                if column >= 5:
                    continue
                cell = QLabel()
                cell.setFixedWidth(width)
                cell.setAlignment(Qt.AlignCenter)
                column_name = {1: "version", 2: "maturity", 3: "state", 4: "validation"}[column]
                cell.setObjectName(f"patch_{column_name}_{p['id']}")
                rlay.metadata.addWidget(cell)
                cells[column] = cell
            row_layout.addLayout(rlay)
            details = QDialog(row, Qt.Popup)
            details.setObjectName(f"patch_details_{p['id']}")
            details.setStyleSheet("QDialog{border:1px solid #555;}")
            details.setWindowTitle(f"{ui_language.tr(p['title'])} {p.get('version', '')}".strip())
            popup_layout = QVBoxLayout(details)
            popup_layout.setContentsMargins(1, 1, 1, 1)
            details_scroll = QScrollArea()
            details_scroll.setWidgetResizable(True)
            details_scroll.setFrameShape(QScrollArea.NoFrame)
            details_body = QWidget()
            details_layout = QVBoxLayout(details_body)
            details_layout.setContentsMargins(12, 12, 12, 12)
            details_layout.setSpacing(8)
            details_layout.setAlignment(Qt.AlignTop)
            details_scroll.setWidget(details_body)
            popup_layout.addWidget(details_scroll)
            details_button = ui_language.caption(QPushButton("Details"))
            details_button.setObjectName(f"patch_details_toggle_{p['id']}")
            ui_language.bind(details_button, "toolTip", "Show description and requirements. Close with Escape or click outside.")
            details_button.clicked.connect(
                lambda _=False, popup=details, button=details_button:
                self._show_patch_details(popup, button))
            details_button.setFixedWidth(action_width)

            cb = ui_language.caption(WrapCheckBox(p['title']))
            # An atomic upgrade reports its own availability and any occupied space.
            # The legacy row offers removal independently in either case.
            legacy_to_remove = [] if "can_upgrade" in p or p.get("retained_by") else p.get("legacy", [])
            cb.setProperty("install_blocked", bool(legacy_to_remove) or not p["ok"])
            cb.setStyleSheet("QCheckBox{font-weight:normal;color:#d4d4d4;}")
            user_tip = ui_language.tr(p.get("user_description") or p["description"])
            upgrade = patch_service.fuel_upgrade_preview(self._patch_parameter_groups.get(p["id"], {}), {})
            if upgrade:
                user_tip += "\n\n" + upgrade
            elif p.get("can_upgrade") or p.get("retained_by"):
                user_tip += "\n\n" + ui_language.tr("Selecting this revision upgrades the installed patch and keeps its settings.")
            required_names = []
            for required_id in p.get("requires", []):
                names = []
                for candidate in (required_id, *p.get("compatible_requires", {}).get(required_id, ())):
                    required = definitions.get(candidate, {})
                    title = required.get("title", candidate).split(" - ", 1)[0]
                    names.append(f"{ui_language.tr(title)} {required.get('version', '')}".strip())
                required_names.append((" " + ui_language.tr("or") + " ").join(names))
            if required_names:
                user_tip += (
                    "\n\n" + ui_language.tr("Required patch:") + " " + ", ".join(required_names)
                    + ui_language.tr(". Selecting this patch automatically selects available requirements.")
                )
            user_tip = ui_language.tr(p["title"]) + "\n\n" + user_tip
            cb.setToolTip(user_tip)
            cb.setChecked(p["installed"] or p["id"] in selected)
            rlay.addWidget(cb, 0, 0)
            heading = QLabel(details.windowTitle())
            heading.setStyleSheet("font-weight:bold;")
            heading.setWordWrap(True)
            details_layout.addWidget(heading)
            summary = ui_language.caption(QLabel(p.get('user_description') or p['description']))
            summary.setWordWrap(True)
            summary.setStyleSheet("color:#aaa;")
            summary.setTextInteractionFlags(Qt.TextSelectableByMouse)
            details_layout.addWidget(summary)
            identifier = QLabel(p['id'])
            identifier.setStyleSheet("color:#aaa;")
            identifier.setTextInteractionFlags(Qt.TextSelectableByMouse)
            identifier.setWordWrap(True)
            details_layout.addWidget(identifier)

            cells[1].setText(p.get("version") or "—")
            ui_language.bind(cells[2], "text", p.get("maturity", "—"))
            self._patch_status_labels[p["id"]] = cells[3]
            ui_language.bind(cells[4], "text", p.get("validation", "—"))
            proof = "\n\n".join(text for text in
                                (p.get("status"), p.get("verification")) if text)
            ui_language.bind(cells[4], "toolTip", proof or "No validation details recorded.")
            if p.get("tested") is False:
                cells[4].setStyleSheet("color:#e8c46a;")
            if proof:
                status_badge = ui_language.caption(QLabel(proof))
                status_badge.setWordWrap(True)
                status_badge.setTextInteractionFlags(Qt.TextSelectableByMouse)
                details_layout.addWidget(status_badge)
            for required_id, required_name in zip(
                    p.get("requires", []), required_names):
                required_short = required_name
                if required_id in short_names:
                    required_short = (
                        f"{short_names[required_id]} "
                        f"{definitions.get(required_id, {}).get('version', '')}"
                    ).strip()
                requirement = ui_language.bind(QLabel(""), "text", 'Requires: {0}', required_short)
                requirement.setWordWrap(True)
                ui_language.bind(requirement, "toolTip", '{0} requires {1}. Selecting this patch also selects that requirement when it is available. Conflicting selections are never removed automatically.', p['title'], required_name)
                details_layout.addWidget(requirement)
            if p.get("needs_boot"):
                bb = ui_language.caption(QLabel("Boot-region write: Soft-BSL or hardware BSL required"))
                bb.setWordWrap(True)
                ui_language.bind(bb, "toolTip", "Writes the boot/parameter region (file 0x4000–0x5FFF). Enable "
                              "boot-region writes on the Flash tab, or use hardware BSL recovery; "
                              "plain DS2 cannot deliver these bytes.")
                details_layout.addWidget(bb)
            parameter_group = self._patch_parameter_groups.get(p["id"])
            btn_configure = ui_language.caption(QPushButton("Configure"))
            btn_configure.setObjectName(f"patch_configure_{p['id']}")
            btn_configure.setFixedWidth(action_width)
            btn_configure.setEnabled(False)
            ui_language.bind(btn_configure, "toolTip", "This patch has no configurable settings.")
            rlay.actions.addWidget(btn_configure)
            if parameter_group is not None:
                btn_configure.clicked.connect(
                    lambda _=False, pid=p["id"]: self._on_patch_configure(pid)
                )
                self._patch_configure_buttons[p["id"]] = btn_configure
            btn_rm = ui_language.caption(QPushButton("✕ Remove"))
            btn_rm.setObjectName(f"patch_remove_{p['id']}")
            btn_rm.setStyleSheet("QPushButton:enabled{color:#f0a0a0;}")
            btn_rm.setFixedWidth(action_width)
            btn_rm.setEnabled(False)
            ui_language.bind(btn_rm, "toolTip", "This patch is not installed in the loaded base image.")
            rlay.actions.addWidget(btn_rm)
            rlay.actions.addWidget(details_button)
            if p["installed"]:
                btn_rm.setEnabled(p.get("removable", True))
                if p.get("removable", True) and not p.get("required_by"):
                    self._patch_remove_buttons[p["id"]] = btn_rm
                ui_language.bind(btn_rm, "toolTip", "Remove this patch from the loaded base image.")
                if not btn_rm.isEnabled() and not p["ok"]:
                    btn_rm.setToolTip(ui_language.operator_message(p["badge"]))
                btn_rm.clicked.connect(lambda _=False, pid=p["id"]: self._on_patch_remove(pid))
                required_by = p.get("required_by", [])
                if required_by:
                    dependent_names = []
                    for pid in required_by:
                        dependent = definitions.get(pid, {})
                        dependent_title = short_names.get(
                            pid, dependent.get("title", pid).split(
                                " - ", 1)[0].split(" / ", 1)[0])
                        dependent_names.append(
                            f"{dependent_title} {dependent.get('version', '')}".strip())
                    joined = ", ".join(dependent_names)
                    dependency_badge = ui_language.bind(QLabel(""), "text", 'Used by: {0}', joined)
                    dependency_badge.setWordWrap(True)
                    ui_language.bind(dependency_badge, "toolTip", '{0} is required by installed patch(es): {1}.', p['title'], joined)
                    details_layout.addWidget(dependency_badge)
                    btn_rm.setEnabled(False)
                    btn_rm.setToolTip(ui_language.tr(
                        "TOP-bank protection requires the AMD driver; "
                        "it cannot be removed from this image.") if "top_ds2_guard" in required_by else ui_language.tr(
                        "Cannot remove {0} while installed patch(es) {1} still require it. Remove the dependent patch first.",
                        ui_language.tr(p["title"]), joined))
            for leg in legacy_to_remove:
                warning = ui_language.bind(QLabel(""), "text", '⚠ {0} ({1}) INSTALLED', leg['id'].upper(), leg['label'])
                warning.setWordWrap(True)
                warning.setStyleSheet("color:#f47171;")
                row_layout.addWidget(warning)
                btn_rm_legacy = ui_language.bind(QPushButton(""), "text", '✕ Remove {0} ({1})', leg['id'], leg['label'])
                btn_rm_legacy.setStyleSheet("QPushButton:enabled{color:#f0a0a0;}")
                btn_rm_legacy.clicked.connect(lambda _=False, pid=leg["id"]: self._on_patch_remove(pid))
                if leg.get("removal_error"):
                    btn_rm_legacy.setEnabled(False)
                    btn_rm_legacy.setToolTip(ui_language.operator_message(leg["removal_error"]))
                elif leg.get("required_by"):
                    dependent_names = [
                        (
                            definitions.get(pid, {}).get("title", pid)
                            .split(" - ", 1)[0].split(" / ", 1)[0]
                        )
                        for pid in leg["required_by"]
                    ]
                    btn_rm_legacy.setEnabled(False)
                    ui_language.bind(btn_rm_legacy, "toolTip", 'Cannot remove this loader while installed patch(es) {0} still require it. Remove the dependent patch first.', ', '.join(dependent_names))
                row_layout.addWidget(btn_rm_legacy)
            if not p["ok"]:
                warning = QLabel("⚠ " + ui_language.operator_message(p["badge"]))
                warning.setWordWrap(True)
                warning.setStyleSheet("color:#f47171;")
                row_layout.addWidget(warning)
            if p["installed"]:
                self._patch_installed_ids.add(p["id"])
                cb.setEnabled(False)
                cb.setToolTip(user_tip + "\n\n" + ui_language.tr("Already present in this base image."))
            elif legacy_to_remove and p["ok"]:
                cb.setEnabled(False)
                legacy_ids = ", ".join(f"{leg['id']} ({leg['label']})" for leg in legacy_to_remove)
                cb.setToolTip(user_tip + "\n\n" + ui_language.tr("This base already has a superseded patch applied "
                             "({0}). Remove the deprecated/unsafe revision above, or build from a clean base, "
                             "before applying this version.", legacy_ids))
            elif not p["ok"]:
                cb.setEnabled(False)
                cb.setToolTip(user_tip + "\n\n" + ui_language.operator_message(p["badge"]))
            cb.stateChanged.connect(self._on_patch_selection_changed)
            self._patch_group_lay.addWidget(row)
            self._patch_rows[p["id"]] = row
            self._patch_checkboxes[p["id"]] = cb
        title_width = max(cb.sizeHint().width() for cb in self._patch_checkboxes.values())
        self._patch_wide_width = title_width + sum(column_widths.values()) + 7 * header_layout.horizontalSpacing()
        self._fit_patch_columns()
        self._on_patch_selection_changed()

    def _fit_patch_columns(self):
        if self._patch_columns:
            scroll = self._native_patch_scroll
            # Reserve the vertical scroll bar in both layouts so the breakpoint stays stable.
            width = scroll.maximumViewportSize().width() - scroll.verticalScrollBar().sizeHint().width()
            title_width = min(max(box.sizeHint().width() for box in self._patch_checkboxes.values()), 360)
            actions_width = max(columns.actions.sizeHint().width() for columns in self._patch_columns)
            for columns in self._patch_columns:
                columns.set_compact(width < self._patch_wide_width, width < title_width + 8 + actions_width)

    def _show_patch_details(self, popup, button):
        available = button.screen().availableGeometry().adjusted(8, 8, -8, -8)
        width = min(560, available.width())
        scroll = popup.findChild(QScrollArea)
        body = scroll.widget()
        body_width = width - 2 - scroll.verticalScrollBar().sizeHint().width()
        height = body.layout().heightForWidth(body_width) + 2
        popup.resize(width, min(height, available.height()))
        anchor = button.mapToGlobal(button.rect().bottomRight())
        popup.move(
            max(available.left(), min(anchor.x() - width, available.right() - width + 1)),
            max(available.top(), min(anchor.y() + 4, available.bottom() - popup.height() + 1)),
        )
        popup.show()
        popup.setFocus()

    def _build_patch_image(self, selected, *, skip_parameters_for=None):
        if selected and self._patch_removed_ids:
            image, log = patch_service.build_image(
                self._patch_base, selected, removal_source=self._patch_change_base)
        elif selected:
            image, log = patch_service.build_image(self._patch_base, selected)
        else:
            image, log = bytes(self._patch_base), []
        for patch_id, draft in self._patch_parameter_changes.items():
            if patch_id == skip_parameters_for:
                continue
            image, report = patch_service.apply_parameter_changes(
                image, patch_id, draft["changes"],
                expected_descriptor_token=draft["descriptor_token"],
            )
            log.extend(
                f"Configured {patch_id} {change['parameter_id']}: "
                f"{change['before']} -> {change['after']}"
                for change in report["changes"]
            )
        return image, log

    def _on_patch_configure(self, patch_id):
        if self._patch_base is None:
            return
        selected = [pid for pid, cb in self._patch_checkboxes.items()
                    if cb.isChecked() and pid not in self._patch_installed_ids]
        group = self._patch_parameter_groups.get(patch_id)
        if (group is None or not group.get("editable")
                or patch_id not in set(selected) | self._patch_installed_ids):
            QMessageBox.warning(
                self,
                ui_language.tr("Parameters Unavailable"),
                ui_language.tr((group or {}).get("blocked_reason")
                or "Select a compatible patch with editable parameters first."),
            )
            return

        loaded_base = self._patch_base
        try:
            source, _log = self._build_patch_image(selected, skip_parameters_for=patch_id)
            original_group = next(
                item for item in patch_service.editable_parameters(source)
                if item["patch_id"] == patch_id
            )
            draft = self._patch_parameter_changes.get(patch_id)
            if draft:
                source, _report = patch_service.apply_parameter_changes(
                    source, patch_id, draft["changes"],
                    expected_descriptor_token=draft["descriptor_token"],
                )
            group = next(
                item for item in patch_service.editable_parameters(source)
                if item["patch_id"] == patch_id
            )
        except patch_service.PatchError as error:
            QMessageBox.warning(self, ui_language.tr("Parameters Unavailable"), ui_language.operator_message(error))
            return

        dialog = _PatchSettingsDialog(self)
        dialog.setWindowTitle(ui_language.tr("Configure {0} {1}", ui_language.tr(group["title"]), group["version"]).strip())
        width = min(720, self.screen().availableGeometry().width() - 40)
        layout = QVBoxLayout(dialog)
        intro = ui_language.caption(QLabel(
            "Settings apply to the next patched image. Review Changes shows any rounding."
        ))
        intro.setWordWrap(True)
        layout.addWidget(intro)
        error_summary = _PatchFeedbackLabel()
        error_summary.setObjectName("patch_error")
        error_summary.setWordWrap(True)
        error_summary.setStyleSheet("color:#f47171;")
        error_summary.hide()
        layout.addWidget(error_summary)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        body = _PatchSettingsBody()
        # Keep presentation hierarchy independent of the backend schema. Both
        # strategies retain their positions and any temporarily hidden values.
        available_parameters = {p["id"]: p for p in group["parameters"]}
        parameters = []
        section_starts = {}
        for anchor, sections in _PATCH_PARAMETER_SECTIONS.items():
            if anchor not in available_parameters:
                continue
            for key, title, ids in sections:
                members = [available_parameters.pop(pid) for pid in ids if pid in available_parameters]
                if members:
                    section_starts[members[0]["id"]] = key, title
                    parameters.extend(members)
            break
        if available_parameters:
            remaining = list(available_parameters.values())
            section_starts[remaining[0]["id"]] = None, None
            parameters.extend(remaining)
        editors = {}
        rows = {}
        row_widgets = {}
        help_labels = {}
        error_labels = {}
        focus_widgets = []
        for parameter in parameters:
            if parameter["id"] in section_starts:
                body.add_section(*section_starts[parameter["id"]])
            label = ui_language.caption(QLabel(parameter["label"]))
            label.setObjectName(parameter["id"] + "_label")
            ui_language.bind(label, "toolTip", parameter["description"])
            if parameter["kind"] == "choice":
                editor = ConfigComboBox()
                editor.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
                editor.setMinimumContentsLength(12)
                editor.setObjectName(parameter["id"])
                for option in parameter["choices"]:
                    ui_language.choice(editor, option["label"], option["value"])
                current_index = editor.findData(parameter["current"])
                if current_index < 0:
                    editor.insertItem(0, parameter["current_display"], parameter["current"])
                    current_index = 0
                editor.setCurrentIndex(current_index)
                controls = editor
                input_widget = editor
            else:
                editor = _PatchNumberEditor(parameter)
                controls = editor
                input_widget = editor.spin
            label.setBuddy(input_widget)
            ui_language.bind(input_widget, "accessibleName", parameter["label"])
            focus_widgets.append(input_widget)
            if isinstance(editor, _PatchNumberEditor):
                focus_widgets.extend(button for _option, button in editor.modes)
            field = QWidget()
            field.setObjectName(parameter["id"] + "_field")
            field.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Maximum)
            field_layout = QVBoxLayout(field)
            field_layout.setContentsMargins(0, 0, 0, 0)
            field_layout.setSpacing(4)
            field_layout.setAlignment(Qt.AlignTop)
            field_layout.addWidget(controls)
            if (parameter.get("step") is not None or parameter["id"] == "LC_RELEASE"
                    or parameter["id"].endswith("_PROGRESSIVE_MAX")):
                current = _PatchFeedbackLabel()
                current.setObjectName(parameter["id"] + "_help")
                current.setStyleSheet("color:#aaa;")
                current.setWordWrap(True)
                field_layout.addWidget(current)
                help_labels[parameter["id"]] = current
            error = _PatchFeedbackLabel()
            error.setObjectName(parameter["id"] + "_error")
            error.setWordWrap(True)
            error.setStyleSheet("color:#f47171;")
            error.hide()
            field_layout.insertWidget(1, error)
            error_labels[parameter["id"]] = error
            ui_language.bind(editor, "toolTip", "Loaded: {0}\n{1}", parameter["current_display"], ui_language.tr(parameter["description"]))
            row_widgets[parameter["id"]] = body.add_row(label, field, editor)
            rows[parameter["id"]] = label, field
            editors[parameter["id"]] = (parameter, editor)
        visible_rows = tuple(rows)

        def refresh_parameter_feedback(*_):
            nonlocal visible_rows
            values = {parameter_id: (str(editor.currentData()) if parameter["kind"] == "choice"
                                     else editor.input_value())
                      for parameter_id, (parameter, editor) in editors.items()}
            visibility = dict.fromkeys(rows, True)
            for prefix, cap in (("CUT", "CUT_IGN_ANGLE"), ("LC", "LC_CUT_IGN_ANGLE"),
                                ("LC_FUEL", "LC_IGN_ANGLE")):
                mode = values.get(prefix + "_MODE")
                if mode is None:
                    continue
                visibility.update({prefix + "_REL": mode == "relative", cap: mode == "absolute",
                                   prefix + "_TRANSITION": mode != "off", prefix + "_RETARD_RANGE": mode != "off"})
            if "LC_MODE" in values:
                strategy = values["LC_CUTTYPE"]
                for key, widgets in rows.items():
                    if key in ("LC_HARDRPM", "LC_IGN_ANGLE", "LC_FUEL_MODE", "LC_FUEL_REL",
                               "LC_FUEL_HYST_A", "LC_FUEL_HYST_B"):
                        enabled = strategy != "ignition"
                    elif key in ("LC_HYST", "LC_MODE", "LC_TRANSITION", "LC_RETARD_RANGE",
                                 "LC_CUT_IGN_ANGLE", "LC_REL", "LC_FUEL_PCT"):
                        enabled = strategy != "fuel"
                    elif key.startswith("LC_PROGRESSIVE_") or key == "LC_MAX_ECT":
                        visibility[key] = strategy == "ignition"
                        continue
                    elif key == "LC_CLUTCHPOL":
                        enabled = values["LC_SW"] != "always"
                    elif key == "LC_RELEASE":
                        enabled = values["LC_SW"] in ("pin80", "pin81", "pin82")
                    else:
                        continue
                    for widget in widgets:
                        widget.setEnabled(enabled)
            next_rows = tuple(key for key in rows if visibility[key])
            if next_rows != visible_rows:
                for key, row in row_widgets.items():
                    row.setVisible(visibility[key])
                visible_rows = next_rows
            feedback = patch_service.parameter_feedback(group["parameters"], values, revision=group["version"],
                                                        translate=ui_language.tr)
            for parameter_id, hint in help_labels.items():
                parameter, editor = editors[parameter_id]
                if parameter_id == "LC_RELEASE":
                    hint.setText(feedback.get(parameter_id, ""))
                    hint.setVisible(bool(hint.text()))
                    continue
                if parameter_id.endswith("_PROGRESSIVE_MAX"):
                    range_id = parameter_id.replace("_MAX", "_RANGE")
                    try:
                        inactive = Decimal(values[range_id]) == 0
                    except ArithmeticError:
                        inactive = False
                    hint.setText(ui_language.tr("Inactive while progressive cut range is 0 RPM.") if inactive else "")
                    hint.setVisible(inactive)
                    continue
                details = ui_language.tr("Step: {0} {1}", parameter["step"], parameter.get("units", ""))
                preview = feedback.get(parameter_id, "")
                if (parameter_id.endswith("_PROGRESSIVE_RANGE")
                        and parameter_id.replace("_RANGE", "_MAX") in help_labels
                        and preview == ui_language.tr("Progressive spark cut is off.")):
                    # The adjacent maximum already explains the zero-range
                    # inactive state. Preserve every other preview or warning.
                    preview = ""
                hint.setText(details + (" · " + preview if preview else ""))
            body.reflow()

        dialog.refresh_feedback = refresh_parameter_feedback
        for parameter, editor in editors.values():
            if parameter["kind"] == "choice":
                editor.currentIndexChanged.connect(refresh_parameter_feedback)
            else:
                editor.spin.lineEdit().textChanged.connect(refresh_parameter_feedback)
                editor.spin.valueChanged.connect(refresh_parameter_feedback)
                for _option, button in editor.modes:
                    button.toggled.connect(refresh_parameter_feedback)
        refresh_parameter_feedback()
        scroll.setWidget(body)
        layout.addWidget(scroll)

        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        buttons.addStretch()
        cancel = ui_language.caption(QPushButton("Cancel"))
        cancel.setObjectName("patch_cancel")
        cancel.setAutoDefault(False)
        cancel.clicked.connect(dialog.reject)
        apply_button = ui_language.caption(QPushButton("Review Changes"))
        apply_button.setObjectName("patch_review")
        apply_button.setDefault(True)
        apply_button.clicked.connect(dialog.accept)
        buttons.addWidget(cancel)
        buttons.addWidget(apply_button)
        layout.addLayout(buttons)

        def refresh_actions():
            action_width = max(cancel.sizeHint().width(), apply_button.sizeHint().width())
            available_width = dialog.width() - layout.contentsMargins().left() - layout.contentsMargins().right()
            stacked = action_width * 2 + buttons.spacing() > available_width
            buttons.setDirection(QHBoxLayout.TopToBottom if stacked else QHBoxLayout.LeftToRight)
            buttons.setAlignment(Qt.AlignRight)
            for button in (cancel, apply_button):
                button.setFixedWidth(available_width if stacked else action_width)

        dialog.refresh_actions = refresh_actions

        def refresh_metrics():
            probes = (QComboBox(), QSpinBox(), QPushButton())
            for probe in probes:
                probe.setFont(body.font())
            control_height = max(28, max(probe.sizeHint().height() for probe in probes) + 4)
            body.control_height = control_height
            for probe in probes:
                probe.deleteLater()
            for key, (label, field) in rows.items():
                editor = editors[key][1]
                if isinstance(editor, _PatchNumberEditor):
                    editor.input_stack.setFixedHeight(control_height)
                    editor.spin.setFixedHeight(control_height)
                    editor.mode_value.setFixedHeight(control_height)
                    editor.mode_buttons.setFixedHeight(control_height)
                    for _option, button in editor.modes:
                        button.setFixedHeight(control_height)
                else:
                    editor.setFixedHeight(control_height)
            for button in (cancel, apply_button):
                button.setFixedHeight(control_height)
            refresh_actions()
            body.reflow()

        dialog.refresh_metrics = refresh_metrics
        refresh_metrics()
        for before, after in zip(focus_widgets + [cancel], focus_widgets[1:] + [cancel, apply_button]):
            QWidget.setTabOrder(before, after)

        error_scroll = QTimer(dialog)
        error_scroll.setSingleShot(True)

        def reveal_error():
            scroll.ensureWidgetVisible(dialog.error_hint, 0, 4)
            # Keep keyboard focus visible if the complete explanation cannot
            # fit alongside the input in a particularly short viewport.
            scroll.ensureWidgetVisible(dialog.error_target, 0, 4)

        error_scroll.timeout.connect(reveal_error)
        dialog.finished.connect(error_scroll.stop)

        def validate_changes():
            error_scroll.stop()
            dialog.parameter_result = None
            error_summary.hide()
            for key, hint in error_labels.items():
                hint.hide()
                editor = editors[key][1]
                target = editor.spin if isinstance(editor, _PatchNumberEditor) else editor
                target.setAccessibleDescription("")
            changes = {}
            for parameter_id, (parameter, editor) in editors.items():
                value = str(editor.currentData()) if parameter["kind"] == "choice" else editor.input_value()
                if value != parameter["current"]:
                    changes[parameter_id] = value
            # Reviewing unchanged settings explicitly offers a curve-only repair.
            # Editing unrelated controls must leave an imported tune untouched.
            if not changes:
                changes = {key: item["current"] for key, (item, _) in editors.items()
                           if key.endswith("_PROGRESSIVE_RANGE") and item.get("curve_mismatch")}
            if not changes:
                QMessageBox.information(dialog, ui_language.tr("No Changes"), ui_language.tr("No patch parameters were changed."))
                return True

            error_key = None
            try:
                if self._patch_base != loaded_base:
                    raise patch_service.PatchError("The loaded base changed; reopen Configure.")
                for parameter_id, value in changes.items():
                    error_key = parameter_id
                    changes[parameter_id] = patch_service.normalize_parameter_value(editors[parameter_id][0], value)
                error_key = None
                changes = {key: value for key, value in changes.items()
                           if value != editors[key][0]["current"] or editors[key][0].get("curve_mismatch")}
                if not changes:
                    QMessageBox.information(dialog, ui_language.tr("No Changes"),
                                            ui_language.tr("The rounded values already match the current settings."))
                    return True
                dialog.parameter_result = patch_service.apply_parameter_changes(
                    source, patch_id, changes,
                    expected_sha256=hashlib.sha256(source).hexdigest(),
                    expected_descriptor_token=group["descriptor_token"],
                )
            except patch_service.PatchError as error:
                if error_key is None:
                    match = re.search(r"\b(?:" + "|".join(map(re.escape, editors)) + r")\b", str(error))
                    error_key = match.group() if match else None
                message = ui_language.operator_message(error)
                # Keep engine identifiers in logs; use the visible field names
                # in the correction the operator reads beside the control.
                for key, (parameter, _editor) in editors.items():
                    message = re.sub(r"\b" + re.escape(key) + r"\b", lambda _m, p=parameter: ui_language.tr(p["label"]), message)
                target_hint = error_labels[error_key] if error_key in visible_rows else error_summary
                target_hint.setText(ui_language.tr("Error: {0}", message))
                target_hint.show()
                body.reflow()
                if error_key in visible_rows:
                    editor = editors[error_key][1]
                    target = editor.spin if isinstance(editor, _PatchNumberEditor) else editor
                    target.setAccessibleDescription(target_hint.text())
                    if not target.isEnabled() and isinstance(editor, _PatchNumberEditor):
                        target = next((button for _option, button in editor.modes if button.isEnabled()), target)
                    target.setFocus(Qt.OtherFocusReason)
                    # Wait for the wrapped error to take its place in the form.
                    dialog.error_hint = target_hint
                    dialog.error_target = target
                    error_scroll.start(0)
                self.patches_log.append(ui_language.tr("PARAMETER CHANGE REJECTED: {0}", escape(ui_language.operator_message(error))))
                return False
            return True

        dialog.validate_changes = validate_changes
        dialog.parameter_result = None
        margins = layout.contentsMargins()
        body_width = width - margins.left() - margins.right() - scroll.frameWidth() * 2
        body.reflow(body_width)
        body_height = body.minimumSizeHint().height()
        content_height = (body_height + intro.heightForWidth(width - 32)
                          + buttons.sizeHint().height() + margins.top() + margins.bottom()
                          + layout.spacing() * 2 + scroll.frameWidth() * 2)
        # Keep the additional coolant row and the last fuel control visible
        # together at normal text size when the monitor has room.
        height_limit = 760 if "CUT_MAX_ECT" in editors else 680
        fit_window_to_screen(dialog, width, min(content_height, height_limit))
        result = dialog.exec_()
        parameter_result = dialog.parameter_result
        dialog.deleteLater()
        opener = self._patch_configure_buttons.get(patch_id)
        if opener is not None and opener.isEnabled():
            opener.setFocus(Qt.OtherFocusReason)
        if result != QDialog.Accepted or parameter_result is None:
            return
        output, report = parameter_result

        review = "\n".join(
            f"  • {ui_language.tr(change['label'])}: {ui_language.tr(change['before'])} → {ui_language.tr(change['after'])}"
            for change in report["changes"]
        )
        definition = patch_service.definitions().get(patch_id, {})
        untested_warning = (
            "\n\n" + ui_language.tr("WARNING: This patch is marked untested on a vehicle. Parameter validation "
                                     "does not prove the physical behavior is safe.")
            if definition.get("tested") is False else ""
        )
        if not scrollable_confirmation(
                self,
                ui_language.tr("Apply Parameter Changes?"),
                ui_language.tr("{0} {1}\n\n{2}\n\nResult SHA-256: {3}{4}\n\nKeep these settings for the next build?",
                               ui_language.tr(group["title"]), group["version"], review, report["result_sha256"], untested_warning),
                warning=definition.get("tested") is False):
            return

        original_values = {item["id"]: item["current"]
                           for item in original_group["parameters"]}
        updated_group = next(
            item for item in patch_service.editable_parameters(output)
            if item["patch_id"] == patch_id
        )
        pending = {
            item["id"]: item["current"] for item in updated_group["parameters"]
            if item["current"] != original_values[item["id"]]
        }
        for item in original_group["parameters"]:
            key = item["id"]
            if (item.get("curve_mismatch") and key.endswith("_PROGRESSIVE_RANGE")
                    and not any(p.get("curve_mismatch") for p in updated_group["parameters"])):
                pending.setdefault(key, item["current"])
        if pending:
            self._patch_parameter_changes[patch_id] = {
                "changes": pending, "descriptor_token": group["descriptor_token"],
            }
        else:
            self._patch_parameter_changes.pop(patch_id, None)
        self._on_patch_selection_changed()
        for line in report["changes"]:
            self.patches_log.append(ui_language.tr("Pending {0} {1}: {2} -> {3}", patch_id, line["parameter_id"],
                                                    ui_language.tr(line["before"]), ui_language.tr(line["after"])))

    def _on_patch_selection_changed(self):
        # already-installed patches are checked+disabled (status display only) and must not
        # be re-applied, since their bytes no longer match the pre-patch `expect` values.
        if self._patch_dependency_sync:
            return

        # A retained Launch uses the new engine and can be edited before applying.
        sender = self.sender()
        for pid, box in self._patch_checkboxes.items():
            owner_id = self._patch_entries[pid].get("retained_by")
            if owner_id and not box.property("install_blocked"):
                owner = self._patch_checkboxes.get(owner_id)
                if owner is not None and not owner.property("install_blocked") and sender in (box, owner):
                    partner = owner if sender is box else box
                    with QSignalBlocker(partner):
                        partner.setChecked(sender.isChecked())
        # Expand selected patches to their available requirements. This only adds
        # requirements; it never clears a conflicting user selection.
        self._patch_dependency_sync = True
        try:
            while True:
                selected = [
                    pid for pid, cb in self._patch_checkboxes.items()
                    if cb.isChecked() and pid not in self._patch_installed_ids
                ]
                blocked = patch_service.collisions(selected)
                present = self._patch_installed_ids.union(selected)
                changed = False
                for pid in selected:
                    for required_id in patch_service.missing_selected_requirements(
                            self._patch_entries.get(pid, {}), present):
                        required_cb = self._patch_checkboxes.get(required_id)
                        if (required_cb is not None and not required_cb.isChecked()
                                and not required_cb.property("install_blocked")
                                and required_id not in blocked):
                            required_cb.setChecked(True)
                            changed = True
                if not changed:
                    break
        finally:
            self._patch_dependency_sync = False

        selected = [pid for pid, cb in self._patch_checkboxes.items()
                    if cb.isChecked() and pid not in self._patch_installed_ids]
        blocked = patch_service.collisions(selected)
        for pid, cb in self._patch_checkboxes.items():
            state = self._patch_status_labels[pid]
            if pid in selected or pid in self._patch_removed_ids:
                ui_language.bind(state, "text", "Install pending" if pid in selected else "Removal pending")
                state.setStyleSheet("color:#e8c46a;")
                ui_language.bind(state, "toolTip", "This change will be included in the edited image.")
            elif pid == "cal_guard" and pid in self._patch_installed_ids and not self._patch_entries[pid]["ok"]:
                ui_language.bind(state, "text", "Incomplete")
                state.setStyleSheet("color:#f47171;")
                state.setToolTip(ui_language.operator_message(self._patch_entries[pid]["badge"]))
            else:
                installed = pid in self._patch_installed_ids
                ui_language.bind(state, "text", "Installed" if installed else "Not installed")
                state.setStyleSheet("color:#9ece6a;" if installed else "color:#aaa;")
                ui_language.bind(state, "toolTip", "Patch presence in the loaded base image.")
            if pid in self._patch_installed_ids:
                continue
            if cb.property("install_blocked"):
                cb.setEnabled(False)
                continue
            cb.setEnabled(pid in selected or pid not in blocked)

        selected_or_installed = set(selected) | self._patch_installed_ids
        # Only protect an installed dependency while a pending selection needs
        # it. Removing it would immediately trigger a fresh install with defaults.
        for pid, button in self._patch_remove_buttons.items():
            others = selected_or_installed - {pid}
            users = [
                self._patch_checkboxes[dep].text() for dep in selected
                if set(patch_service.missing_selected_requirements(self._patch_entries[dep], others))
                - set(patch_service.missing_selected_requirements(self._patch_entries[dep], selected_or_installed))
            ]
            button.setEnabled(not users)
            if users:
                ui_language.bind(button, "toolTip", "Used by: {0}", ", ".join(users))
            else:
                ui_language.bind(button, "toolTip", "Remove this patch from the loaded base image.")
        for pid in list(self._patch_parameter_changes):
            if pid not in selected_or_installed:
                del self._patch_parameter_changes[pid]
        for pid, button in self._patch_configure_buttons.items():
            group = self._patch_parameter_groups[pid]
            button.setEnabled(pid in selected_or_installed and group["editable"])
            ui_language.bind(button, "text", "Configure *" if pid in self._patch_parameter_changes else "Configure")
            ui_language.bind(button, "toolTip",
                group["blocked_reason"] or (
                    "Edit settings for the next build."
                    if pid in selected_or_installed else "Select this patch to configure it."
                )
            )
        missing = {
            required_id
            for pid in selected
            for required_id in patch_service.missing_selected_requirements(
                self._patch_entries.get(pid, {}), selected_or_installed)
        }
        pending_removals = bool(self._patch_removed_ids)
        pending_parameters = bool(self._patch_parameter_changes)
        self._patch_document_changed()
        if missing:
            definitions = patch_service.definitions()
            names = [
                definitions.get(pid, {}).get("title", pid).split(" - ", 1)[0]
                for pid in sorted(missing)
            ]
            self.btn_patches_build.setToolTip(
                ui_language.tr("Required patch unavailable or blocked by a conflict:") + " " +
                ", ".join(ui_language.tr(name) for name in names))
        elif pending_removals or pending_parameters:
            ui_language.bind(self.btn_patches_build, "toolTip", "Save the selected additions, removals, and parameter changes to Bins.")
        else:
            ui_language.bind(self.btn_patches_build, "toolTip", "Save the image with the selected patches to Bins. Available required patches are "
                "selected automatically.")

    def _has_patch_changes(self):
        if self._patch_base is None:
            return False
        if self.patches_splitter.widget(0) is self._external_patches:
            return self._external_patches.has_changes()
        return bool(self._patch_removed_ids or self._patch_parameter_changes or any(
            checkbox.isChecked() and patch_id not in self._patch_installed_ids
            for patch_id, checkbox in self._patch_checkboxes.items()))

    def _confirm_discard_patches(self):
        return not self._has_patch_changes() or QMessageBox.question(
            self, ui_language.tr("Discard patch changes?"),
            ui_language.tr("Discard the unsaved changes for this list?"),
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No) == QMessageBox.Yes

    def _patch_document_changed(self):
        self._patch_revision += 1
        self._update_patch_buttons()

    def _update_patch_buttons(self):
        idle = not self._task_busy
        self.btn_patches_read.setEnabled(idle and self._ds2 is not None and not self._ms42_ms43_link_unavailable())
        self.btn_import_patch_list.setEnabled(idle)
        if self.patches_splitter.widget(0) is self._external_patches:
            pending = self._external_patches.has_changes()
            self.btn_patches_build.setEnabled(idle and pending)
            self.btn_patches_flash.setEnabled(idle and pending)
            ui_language.bind(self.btn_patches_build, "toolTip", "Save the image with your XDF changes to Bins.")
            self._patch_saved_actions.set_pending(pending)
            return
        selected = {
            pid for pid, checkbox in self._patch_checkboxes.items()
            if checkbox.isChecked() and pid not in self._patch_installed_ids
        }
        present = selected | self._patch_installed_ids
        missing = any(patch_service.missing_selected_requirements(self._patch_entries.get(pid, {}), present)
                      for pid in selected)
        pending = bool(selected or self._patch_removed_ids or self._patch_parameter_changes)
        editable = idle and self._patch_base is not None and not missing and pending
        self.btn_patches_build.setEnabled(editable)
        self.btn_patches_flash.setEnabled(editable)
        self._patch_saved_actions.set_pending(pending)

    def _load_patch_base_path(self, path, data=None):
        try:
            if data is None:
                data = Path(path).read_bytes()
        except OSError as e:
            QMessageBox.critical(self, ui_language.tr("Patch Base Read Failed"), ui_language.tr(str(e)))
            return False
        if len(data) not in (MS41ECU.FULL_ROM_SIZE, ms42_ms43_image.FULL_SIZE):
            QMessageBox.warning(
                self,
                ui_language.tr("Not a Full ROM"),
                ui_language.tr('Expected a 256 KiB MS41 or a 512 KiB MS42/MS43 full ROM; received {0} bytes.', f'{len(data):,}'),
            )
            return False
        if not self._confirm_discard_patches():
            return False
        try:
            self._set_patch_base(data, os.path.abspath(path))
        except (OSError, ValueError) as error:
            QMessageBox.warning(self, ui_language.tr("Patch base unavailable"), ui_language.operator_message(error))
            return False
        self.patches_log.append(ui_language.tr("Loaded base: {0}", escape(os.path.basename(path))))
        return True

    def _on_patches_load_base(self):
        path, _ = QFileDialog.getOpenFileName(
            self, ui_language.tr("Load Base .bin"), "", ui_language.file_filters("BIN files (*.bin);;All files (*)"))
        if path:
            self._load_patch_base_path(path)

    def _read_base_from_ecu(self, log_fn, progress_fn, route=None, entry_mode=None):
        """Read a full patch base through the same route used by the Flash tab."""
        route = route or self._auto_transfer_route()
        data = self._read_image_auto("full", log_fn, progress_fn, route=route, entry_mode=entry_mode)
        labels = {
            "softbsl": "ECU read (Soft-BSL fast)",
            "native_ds2": "ECU read (native DS2 fast)",
            "legacy_ds2": "ECU read (DS2)",
        }
        return bytes(data), labels[route]

    def _on_patches_read_ecu(self):
        if self._task_busy:
            return
        if not self._confirm_discard_patches():
            return
        revision = self._patch_revision

        def load_if_current(data, source):
            # A modal editor can still hold uncommitted input in its nested Qt event loop.
            editing = self.tabs.currentIndex() == self._patch_tab_index and QApplication.activeModalWidget()
            if self._patch_revision != revision or editing:
                self.patches_log.append(ui_language.tr(
                    "Patches changed during the read. Your current image and edits were kept."))
                return
            self._set_patch_base(data, source)

        if self._is_ms42_ms43():
            def on_archived(data, entry):
                try:
                    load_if_current(data, entry.path)
                except (OSError, ValueError) as error:
                    QMessageBox.warning(self, ui_language.tr("Patch base unavailable"), ui_language.tr(
                        "The image is saved in Bins as {0}, but the Patches view could not be updated: {1}\n\nThe previous base and pending edits were kept.",
                        entry.filename, ui_language.operator_message(error)))
            self._ms42_ms43_read("full", on_archived=on_archived)
            return
        if not self._ds2:
            QMessageBox.information(self, ui_language.tr("Not Connected"), ui_language.tr("Connect to the ECU first (Connect button)."))
            return

        route = self._auto_transfer_route()
        if not self._confirm_ms41_read_route(route):
            return
        entry_mode = self._softbsl_entry_mode()

        def task(log_fn, progress_fn):
            return self._read_base_from_ecu(log_fn, progress_fn, route, entry_mode)

        def on_done(result):
            data, source = result
            data = bytes(data)
            cache_key = self._identity_connection_key()
            if cache_key is not None:
                self._last_full_read = data
                self._last_full_read_key = cache_key
            self.patches_log.append(ui_language.tr("Read {0} bytes from ECU ({1}).", len(data), escape(source)))
            load_if_current(data, source)

        self._run_task(task, on_success=on_done)

    def _on_patches_build(self, *, temporary=False):
        if self._task_busy:
            return
        if self.patches_splitter.widget(0) is self._external_patches:
            self._external_patches.build_output(temporary=temporary)
            return
        # Already-installed patches show up checked (status display only, see
        # _refresh_patch_list) — they must NOT be sent to build_image, since their bytes are
        # no longer stock and would fail the expect-byte check. Only newly-checked patches
        # get installed; pending settings are then applied to the composed image.
        selected = [pid for pid, cb in self._patch_checkboxes.items()
                    if cb.isChecked() and pid not in self._patch_installed_ids]
        removed = sorted(self._patch_removed_ids)
        configured = sum(len(draft["changes"])
                         for draft in self._patch_parameter_changes.values())
        if (not selected and not removed and not configured) or not self._patch_base:
            return
        loaded = patch_service.definitions()
        untested = [
            pid for pid in selected
            if loaded.get(pid, {}).get("tested") is False
        ]
        if untested:
            untested_names = [
                loaded.get(pid, {}).get("title", pid) for pid in untested
            ]
            ignition_cut_warning = ""
            if any(
                    str(loaded.get(pid, {}).get("family_id") or pid)
                    .startswith(("ignition_cut", "launch_control"))
                    for pid in untested):
                ignition_cut_warning = (
                    "\n\nIgnition Cut and Launch Control are HIGHLY EXPERIMENTAL. "
                    "Ignition Cut may suppress spark while "
                    "injection continues with native fueling or the configured percentage correction. "
                    "Unburned fuel can damage catalytic converters and exhaust components. "
                    "Its fuel-adaptation and diagnostic guards are offline exact-byte verified but "
                    "not vehicle-validated. Never use it on a car with catalytic converters."
                )
            upgrades = {}
            for pid in selected:
                group = self._patch_parameter_groups.get(pid, {})
                changes = self._patch_parameter_changes.get(pid, {}).get("changes", {})
                preview = patch_service.fuel_upgrade_preview(group, changes)
                if preview:
                    owners = upgrades.setdefault(preview, [])
                    if group.get("fuel_upgrade_notice"):
                        owners.append(f"{group['title']} {group['version']}")
            for preview, owners in upgrades.items():
                heading = ", ".join(owners) + "\n" if owners else ""
                ignition_cut_warning += "\n\n" + heading + preview
            if QMessageBox.warning(
                    self, ui_language.tr("Untested Patch"),
                    ui_language.tr("These patches are marked untested:\n"
                    + "\n".join(f"  • {name}" for name in untested_names)
                    + ignition_cut_warning
                    + "\n\n"
                    "These patches have not completed vehicle testing. Continue?"),
                    QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
                return
        try:
            out, buildlog = self._build_patch_image(selected)
        except patch_service.PatchError as e:
            QMessageBox.critical(self, ui_language.tr("Build Failed"), ui_language.operator_message(e))
            self.patches_log.append(ui_language.tr("BUILD FAILED: {0}", escape(ui_language.operator_message(e))))
            return

        change_parts = []
        if selected:
            change_parts.append("added " + ", ".join(selected))
        if removed:
            change_parts.append("removed " + ", ".join(removed))
        if configured:
            change_parts.append(f"configured {configured} parameter(s)")
        change_summary = "; ".join(change_parts)

        comparison_base = self._patch_change_base or self._patch_base
        boot_changed = (out[patch_service.SA1_LO:patch_service.SA1_HI]
                        != comparison_base[patch_service.SA1_LO:patch_service.SA1_HI])
        boot_removals = self._patch_boot_removals
        if boot_changed and (removed or boot_removals):
            installed_titles = {loaded[pid]["title"] for pid in patch_service.boot_write_patches_in(out)}
            previous = patch_service.boot_write_patches_in(comparison_base)
            names = [*boot_removals.split(", "), *(loaded[pid]["title"] for pid in removed if pid in previous)]
            boot_removals = ", ".join(name for name in dict.fromkeys(names) if name and name not in installed_titles)
        changed_ids = set(selected) | set(removed) | set(self._patch_parameter_changes)
        title = "Rollback" if set(removed) == changed_ids else "Patched"
        if len(changed_ids) == 1 and not removed:
            pid = next(iter(changed_ids))
            title = loaded.get(pid, {}).get("title", pid).split(" - ", 1)[0]
        for line in buildlog:
            self.patches_log.append("  " + escape(ui_language.operator_message(line)))
        self._patch_output(out, "MS41", title, change_summary, temporary=temporary,
                           source="patched: " + change_summary, notes="Patched build: " + change_summary,
                           require_boot_write=boot_changed, boot_patch_removals=boot_removals)

    def _patch_output(self, image, family, title, summary, *, source, notes,
                      temporary=False, require_boot_write=False, boot_patch_removals="",
                      before_output=None, original=None):
        image = bytes(image)
        title = title.removeprefix("[PATCH]").strip()
        title = " ".join(re.sub(r'[<>:"/\\|?*\x00-\x1f]', " ", title).split())[:48].rstrip(" .")
        name = f"{family} {title or 'Patched'}.bin"

        def write(data, filename):
            self._write_edited_image(data, filename, family, require_boot_write=require_boot_write,
                                     boot_patch_removals=boot_patch_removals,
                                     disconnect_after_success=family == "MS41",
                                     write_notes="Patch changes: " + summary, original=original)

        def review(data, filename, *, temporary=False):
            self._review_edited_bin(
                data, filename, write, temporary=temporary, before_output=before_output if temporary else None,
                flash_reason=lambda: self._edited_image_flash_reason(data, family, original=original))

        if temporary:
            review(image, name, temporary=True)
            return
        source = self._edited_image_source(source, original)
        entry = self._save_edited_bin(image, name, "Patched", source=source, notes=notes,
                                      before_output=before_output, boot_patch_removals=boot_patch_removals)
        if entry is None:
            return
        try:
            self._set_patch_base(image, entry.path)
        except (OSError, ValueError) as error:
            message = ui_language.tr(
                "The image is saved in Bins as {0}, but the Patches view could not be updated: {1}\n\nThe previous base and pending edits were kept.",
                entry.filename, ui_language.operator_message(error))
            self.patches_log.append(escape(message))
            QMessageBox.warning(self, ui_language.tr("Patch base unavailable"), message)
            return
        self._patch_saved_actions.show_saved(entry, image, review)
        self.patches_log.append(f"<span>Saved {escape(entry.filename)} — {escape(summary)}</span>")

    # ── Backups tab ──────────────────────────────────────────────────────

    def _build_backups_tab(self):
        tab = QWidget()
        lay = QVBoxLayout(tab)
        lay.setSpacing(12)

        btn_bar = ResponsiveRow()
        self.btn_backup_ecu = self._op_btn(
            "ECU Backup…", "#1e5080", self._on_backup_from_ecu)
        self.btn_backup_ecu.setEnabled(False)
        ui_language.bind(self.btn_backup_ecu, "toolTip", "Read the connected ECU through the automatic transfer path (Soft-BSL, "
            "native-fast DS2, or normal DS2) and add the full ROM or 24 KB tune to "
            "this catalogue with ECU ID, VIN, and CAL ID metadata.")
        self.btn_backup_add = self._op_btn(
            "Import Bin…", "#3d3d3d", self._on_backup_add)
        self.btn_backup_compare = self._op_btn(
            "Compare", "#3d3d3d", self._on_backup_compare)
        ui_language.bind(self.btn_backup_compare, "toolTip", "Compare exactly two selected Bins. This is read-only and does not "
            "connect to an ECU or modify either file.")
        self.btn_backup_flash = self._op_btn(
            "Flash", "#7a1f1f", self._on_backup_flash)

        self.backup_open_menu = QMenu(self)
        self.act_backup_tuning = ui_language.menu_action(self.backup_open_menu, "Tuning Suite", self._on_backup_open_tuning)
        self.act_backup_open_bsl = ui_language.menu_action(self.backup_open_menu, "BSL-Unbricker", self._on_backup_open_in_bsl)
        ui_language.bind(self.act_backup_open_bsl, "toolTip", "Load the selected Bin as the BSL reference image and open the BSL-Unbricker tab. "
            "This only prepares the tab; it does not open hardware or flash anything.")
        self.act_backup_patches = ui_language.menu_action(self.backup_open_menu, "Patches", self._on_backup_open_patches)
        ui_language.bind(self.act_backup_patches, "toolTip", "Load the selected full ROM into Patches to save a modified copy or review it for flashing.")
        self.act_backup_config = ui_language.menu_action(self.backup_open_menu, "ECU Config", self._on_backup_edit_config)
        ui_language.bind(self.act_backup_config, "toolTip",
                         "Open the selected Bin in ECU Config to review its settings and save an edited copy to Bins.")
        self.act_backup_eeprom = ui_language.menu_action(self.backup_open_menu, "EEPROM", self._on_backup_open_eeprom)
        ui_language.bind(self.act_backup_eeprom, "toolTip", "Load the selected 512-byte image into the EEPROM tab without writing it.")

        self.backup_organize_menu = QMenu(self)
        self.act_backup_rename = ui_language.menu_action(self.backup_organize_menu, "Rename image…", self._on_backup_rename)
        self.act_backup_move = ui_language.menu_action(self.backup_organize_menu, "Move to folder…", self._on_backup_move)
        self.act_backup_notes = ui_language.menu_action(self.backup_organize_menu, "Notes", self._on_backup_notes)
        self.backup_organize_menu.addSeparator()
        for title, callback in (("New folder…", self._on_backup_create_folder),
                                ("Rename folder…", self._on_backup_rename_folder)):
            ui_language.menu_action(self.backup_organize_menu, title, callback)
        self.backup_organize_menu.addSeparator()
        self.act_backup_del = ui_language.menu_action(self.backup_organize_menu, "Delete", self._on_backup_delete)

        self.backup_browse_menu = QMenu(self)
        self.act_backup_open_folder = ui_language.menu_action(self.backup_browse_menu, "Open Folder", self._on_backup_open_folder)
        self.act_backup_refresh = ui_language.menu_action(self.backup_browse_menu, "Refresh", self._on_backup_refresh)
        for title, area in (("Browse logs…", "Logs"), ("Browse recovery files…", "Recovery")):
            ui_language.menu_action(self.backup_browse_menu, title, lambda _checked=False, selected=area:
                self._on_browse_library_artifacts(selected))

        for button in (self.btn_backup_add, self.btn_backup_ecu,
                       self.btn_backup_compare, self.btn_backup_flash):
            button.setMinimumHeight(32)
        import_actions = ResponsiveRow()
        import_actions.addWidget(self.btn_backup_add)
        import_actions.addWidget(self.btn_backup_ecu)
        btn_bar.addLayout(import_actions)
        btn_bar.addStretch()
        file_actions = ResponsiveRow()
        file_actions.addWidget(self.btn_backup_compare)
        for title, menu in (("Open in", self.backup_open_menu),
                            ("Organize", self.backup_organize_menu),
                            ("Browse", self.backup_browse_menu)):
            menu.setStyleSheet(
                "QMenu { background:#2b2b2b; border:1px solid #444; }"
                "QMenu::item { padding:6px 18px; color:#d4d4d4; }"
                "QMenu::item:selected { background:#2a6099; }"
                "QMenu::item:disabled { color:#888; }"
                "QMenu::separator { height:1px; background:#444; margin:4px 8px; }")
            menu.setToolTipsVisible(True)
            menu.aboutToShow.connect(self._set_backup_buttons_enabled)
            button = ui_language.caption(QPushButton(title))
            button.setMinimumHeight(32)
            button.setStyleSheet(self.btn_backup_compare.styleSheet() +
                                "QPushButton { padding-right:20px; }"
                                "QPushButton::menu-indicator {"
                                " subcontrol-position:right center; right:6px; }")
            button.setMenu(menu)
            file_actions.addWidget(button)
        file_actions.addWidget(self.btn_backup_flash)
        btn_bar.addLayout(file_actions)
        lay.addLayout(btn_bar)

        # Folder and search share the remaining row; Qt sizes both in logical pixels.
        search_bar = ResponsiveRow()
        folder_row = QHBoxLayout()
        folder_row.setSpacing(8)
        folder_label = ui_language.caption(QLabel("Folder:"))
        folder_row.addWidget(folder_label)
        self.cb_backup_folder = ConfigComboBox()
        self.cb_backup_folder.setMinimumContentsLength(14)
        self.cb_backup_folder.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        ui_language.choice(self.cb_backup_folder, "All images", None)
        ui_language.choice(self.cb_backup_folder, "Unfiled", "")
        self.cb_backup_folder.currentIndexChanged.connect(
            lambda: self._on_backup_search(self._backup_search.text()))
        folder_label.setBuddy(self.cb_backup_folder)
        folder_row.addWidget(self.cb_backup_folder, 1)
        search_bar.addLayout(folder_row, 1)
        self._backup_search = QLineEdit()
        ui_language.bind(self._backup_search, "placeholderText", "Search by notes, filename, variant, type…")
        self._backup_search.setStyleSheet(
            "QLineEdit { background:#2a2a2a; color:#d4d4d4; border:1px solid #444;"
            " border-radius:3px; padding:4px 8px; }"
            "QLineEdit:focus { border:1px solid #2a6099; }"
        )
        self._backup_search.setClearButtonEnabled(True)
        self._backup_search.textChanged.connect(self._on_backup_search)
        search_bar.addWidget(self._backup_search, 3)
        lay.addLayout(search_bar)

        self.backup_table = _CompactTableWidget(0, 8)
        ui_language.headers(self.backup_table, ["Date", "Filename", "Type", "Variant", "Source", "Checksum", "Notes", "Folder"])
        self.backup_table.setFont(monospace_font(self.backup_table))
        header = self.backup_table.horizontalHeader()
        header.setMinimumSectionSize(64)
        header.setDefaultSectionSize(90)
        header.resizeSection(0, self.backup_table.fontMetrics().horizontalAdvance("0000-00-00  00:00") + 12)
        header.resizeSection(1, self.backup_table.fontMetrics().horizontalAdvance("M" * 34))
        header.setSectionResizeMode(6, QHeaderView.Stretch)
        self.backup_table.setItemDelegateForColumn(1, _BinFilenameDelegate(self.backup_table))
        self.backup_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.backup_table.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.backup_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.backup_table.setAlternatingRowColors(True)
        self.backup_table.setStyleSheet("""
            QTableWidget { background:#1e1e1e; color:#d4d4d4;
                           gridline-color:#333; border:1px solid #444; }
            QTableWidget::item:alternate { background:#252525; }
            QHeaderView::section { background:#2a2a2a; color:#aaa;
                                   border:1px solid #444; padding:4px; font-weight:bold; }
            QTableWidget::item:selected { background:#2a6099; }
        """)
        self.backup_table.setMinimumHeight(
            self.backup_table.horizontalHeader().sizeHint().height()
            + 2 * max(self.backup_table.verticalHeader().defaultSectionSize(),
                      self.backup_table.fontMetrics().height() + 8)
            + self.backup_table.horizontalScrollBar().sizeHint().height()
            + 2 * self.backup_table.frameWidth())
        install_header_caption_sizing(self.backup_table)
        lay.addWidget(self.backup_table, 1)
        self.backup_table.selectionModel().selectionChanged.connect(
            lambda: self._set_backup_buttons_enabled(getattr(self, "_ds2", None) is not None)
        )

        self._backup_tab_index = ui_language.tab(self.tabs, tab, "  Bins  ")
        self.tabs.currentChanged.connect(
            lambda index: self._on_backup_refresh() if index == self._backup_tab_index else None)
        self._refresh_backup_table()
        self._set_backup_buttons_enabled(False)

    def _refresh_backup_table(self, selected=None):
        table = self.backup_table
        if selected is None:
            selected = [table.item(row, 1).data(Qt.UserRole) for row in self._selected_backup_rows()
                        if table.item(row, 1) is not None]
        selected = set(selected)
        current = table.item(table.currentRow(), 1)
        current_key = current.data(Qt.UserRole) if current is not None else None
        horizontal, vertical = table.horizontalScrollBar().value(), table.verticalScrollBar().value()
        self._backup_mgr.refresh()
        selected_folder = self.cb_backup_folder.currentData()
        self.cb_backup_folder.blockSignals(True)
        self.cb_backup_folder.clear()
        ui_language.choice(self.cb_backup_folder, "All images", None)
        ui_language.choice(self.cb_backup_folder, "Unfiled", "")
        for folder in self._backup_mgr.folders:
            self.cb_backup_folder.addItem(folder, folder)
        index = self.cb_backup_folder.findData(selected_folder)
        self.cb_backup_folder.setCurrentIndex(max(0, index))
        self.cb_backup_folder.blockSignals(False)
        self.backup_table.setRowCount(0)
        for entry in self._backup_mgr.entries:
            row = self.backup_table.rowCount()
            self.backup_table.insertRow(row)
            if entry.file_type == "EEPROM":
                cs_text = (
                    "UNKNOWN" if entry.variant == "Unknown" or entry.cs_ok is None else
                    "RECORDS OK" if entry.cs_ok else "RECORDS INVALID")
            else:
                cs_text = entry.checksum_label
            cs_color = "#e8c46a" if entry.cs_ok is None else "#5f5" if entry.cs_ok else "#f47171"
            # Live ECU pulls green, patched builds amber, imported files grey (the Source column
            # doubles as the bin's "kind").
            src = entry.source or "imported"
            if src.startswith("ECU"):
                src_color = "#9ece6a"
            elif src.startswith("patched"):
                src_color = "#e8c46a"
            elif src == IDENTITY_BACKUP_SOURCE:
                src_color = "#c099ff"
            else:
                src_color = "#aaa"
            items = [
                (entry.display_date, "#aaa"),
                (os.path.basename(entry.filename), "#d4d4d4"),
                ("Raw flash" if entry.file_type == "Retained Data" and entry.variant == "MS43"
                 else entry.file_type, "#aaa"),
                (entry.variant,      "#7ec8e3"),
                (src,                src_color),
                (cs_text,            cs_color),
                (entry.notes,        "#aaa"),
                (entry.folder,       "#aaa"),
            ]
            for col, (text, colour) in enumerate(items):
                item = QTableWidgetItem(text)
                item.setForeground(QBrush(QColor(colour)))
                if col in (2, 5) or (col == 4 and src in ("imported", "ECU read")):
                    item.setData(Qt.UserRole + 32, text)
                    item.setText(ui_language.tr(text))
                if col == 1:
                    item.setToolTip(text)
                    item.setData(Qt.UserRole, (entry.filename, entry.sha256))
                elif col == 5 and entry.read_checksum_summary:
                    item.setToolTip(entry.read_checksum_summary)
                self.backup_table.setItem(row, col, item)
        self.backup_table.resizeRowsToContents()
        self.backup_table.clearSelection()
        self.backup_table.setCurrentIndex(self.backup_table.model().index(-1, -1))
        # Re-evaluate button states (row count just changed).  Refreshes only
        # happen while idle, so connection state is the interactivity gate.
        self._set_backup_buttons_enabled(getattr(self, "_ds2", None) is not None)
        self._on_backup_search(self._backup_search.text())
        selection = table.selectionModel()
        for row in range(table.rowCount()):
            key = table.item(row, 1).data(Qt.UserRole)
            if key in selected and not table.isRowHidden(row):
                index = table.model().index(row, 1)
                selection.select(index, selection.Select | selection.Rows)
                if key == current_key or not selection.currentIndex().isValid():
                    selection.setCurrentIndex(index, selection.NoUpdate)
        table.horizontalScrollBar().setValue(horizontal)
        table.verticalScrollBar().setValue(vertical)

    def _on_backup_search(self, text: str):
        SEARCH_COLS = (1, 2, 3, 4, 6, 7)
        query = text.strip().lower()
        folder = self.cb_backup_folder.currentData()
        for row in range(self.backup_table.rowCount()):
            match = not query or any(
                query in (self.backup_table.item(row, col).text().lower()
                          if self.backup_table.item(row, col) else "")
                for col in SEARCH_COLS
            )
            folder_item = self.backup_table.item(row, 7)
            folder_matches = folder is None or (folder_item is not None and
                                                folder_item.text() == folder)
            self.backup_table.setRowHidden(row, not (match and folder_matches))
        self._set_backup_buttons_enabled()

    def _selected_backup_rows(self):
        indexes = self.backup_table.selectionModel().selectedRows()
        return sorted({
            index.row() for index in indexes
            if not self.backup_table.isRowHidden(index.row())
        })

    def _selected_backups(self):
        rows = self._selected_backup_rows()
        entries = self._backup_mgr.entries
        return [entries[row] for row in rows if 0 <= row < len(entries)]

    def _selected_backup(self):
        entries = self._selected_backups()
        return entries[0] if len(entries) == 1 else None

    def _on_backup_compare(self):
        entries = self._selected_backups()
        if len(entries) != 2:
            return
        if all(entry.file_type in ("EEPROM", "Retained Data") or entry.size == 16384 for entry in entries):
            from eeprom_editor import EepromComparisonDialog
            first, second = entries
            variant = first.variant if (first.variant == second.variant and
                                        first.variant in _SOFTBSL_PATCH_VERSIONS) else None
            try:
                before = self._backup_mgr.read_data(first.filename, first.sha256)
                after = self._backup_mgr.read_data(second.filename, second.sha256)
                storage_options = {}
                if len(before) in (2048, 16384) or len(after) in (2048, 16384):
                    from ms42_ms43_storage_edit import compare_library_storage
                    report = compare_library_storage(before, after, first.variant, second.variant,
                                                     first.cal_id, second.cal_id)
                    storage_options = dict(storage_comparison=report, title="Storage comparison")
                    variant = None
                warning = ("Archived file comparison." if variant or storage_options
                           else "Layouts are unknown or differ; only raw bytes are compared.")
                if variant:
                    for label, image in ((first.filename, before), (second.filename, after)):
                        warnings = eeprom_ram.inspect_image(image, variant)["warnings"]
                        if warnings:
                            warning += "\n" + label + ": " + "; ".join(warnings)
                dialog = EepromComparisonDialog(
                    self, before, after, variant, before_label=first.filename,
                    after_label=second.filename, warning=warning, **storage_options)
                dialog.exec_()
            except (OSError, ValueError) as error:
                QMessageBox.warning(self, ui_language.tr("Compare EEPROM Files Failed"), ui_language.operator_message(error))
            return
        try:
            options = ({"context_provider": self._backup_mgr.checksum_context}
                       if any(entry.variant == "MS43" for entry in entries) else {})
            report = bin_compare.compare_entries(*entries, **options)
        except Exception as error:
            QMessageBox.critical(self, ui_language.tr("Compare Bins Failed"), ui_language.operator_message(error))
            return

        dialog = QDialog(self)
        ui_language.bind(dialog, "windowTitle", "Compare Bins")
        layout = QVBoxLayout(dialog)
        layout.setSpacing(12)
        report_view = _CompactTextEdit()
        report_view.setReadOnly(True)
        report_view.setLineWrapMode(QTextEdit.NoWrap)
        report_view.setFont(monospace_font(report_view))
        report_view.setPlainText(report)
        layout.addWidget(report_view, 1)
        copy_button = ui_language.caption(QPushButton("Copy Report"))
        copy_button.clicked.connect(
            lambda: QGuiApplication.clipboard().setText(report))
        close_button = ui_language.caption(QPushButton("Close"))
        close_button.clicked.connect(dialog.accept)
        layout.addWidget(AdaptiveDialogActions([copy_button, close_button]))
        fit_window_to_screen(dialog, 780, 620)
        dialog.exec_()

    def _on_backup_add(self):
        path, _ = QFileDialog.getOpenFileName(
            self, ui_language.tr("Select ROM, Tune, or EEPROM Bin to Back Up"),
            "", ui_language.file_filters("Binary Files (*.bin);;All Files (*)")
        )
        if not path:
            return
        notes, ok = QInputDialog.getText(
            self, ui_language.tr("Backup Notes"),
            ui_language.tr("Optional notes for this backup (ECU mileage, date, description):")
        )
        if not ok:
            notes = ""
        try:
            entry = self._backup_mgr.add(
                path, notes=notes, folder=self.cb_backup_folder.currentData() or "")
            self._refresh_backup_table()
            self._log(
                OperatorText('Backup added: {0} ({1}, {2}, checksum {3})', entry.filename, entry.file_type, entry.variant, entry.checksum_label),
                "ok"
            )
        except Exception as e:
            QMessageBox.critical(self, ui_language.tr("Backup Failed"), ui_language.tr(str(e)))

    def _on_backup_from_ecu(self):
        """Read the connected ECU (full ROM or 24 KB tune) and add it to the catalogue."""
        if self._ds2 is None:
            QMessageBox.information(self, ui_language.tr("Not Connected"),
                ui_language.tr("Connect to the ECU over DS2 first."))
            return
        later_family = self._is_ms42_ms43()
        size = self._ds2.profile.partial_size // 1024 if later_family else 24
        choices = {
            ui_language.tr("Tune Region ({0} KB)", size): "tune",
            ui_language.tr("Full ROM (512 KiB)" if later_family else "Full ROM (256 KB)"): "full",
        }
        choice, ok = QInputDialog.getItem(
            self, ui_language.tr("Back Up From ECU"), ui_language.tr("Read and catalogue:"),
            list(choices), 0, False)
        if not ok or choice not in choices:
            return
        mode = choices[choice]
        if later_family:
            self._ms42_ms43_read(mode)
            return
        route = self._auto_transfer_route()
        if not self._confirm_ms41_read_route(route):
            return
        entry_mode = self._softbsl_entry_mode()

        def task(log_fn, progress_fn):
            log_fn(OperatorText('Reading {0} from ECU for backup…', 'full 256 KB ROM' if mode == 'full' else '24 KB tune'))
            return self._read_image_auto(mode, log_fn, progress_fn, route=route, entry_mode=entry_mode)

        def on_success(data):
            try:
                source = "ECU read"
                if mode == "full":
                    source = "ECU read (raw Soft-BSL RAM)" if route == "softbsl" else "ECU read (stock DS2)"
                entry = self._backup_save_bytes(bytearray(data), mode, source=source)
                self._refresh_backup_table()
            except Exception as error:
                self._save_unarchived_read(data, f"ms41_{mode}.bin", error)
                return
            self._log(OperatorText('ECU backup saved: {0}  ({1}, {2}, checksum {3})', entry.filename, entry.file_type, entry.variant, entry.checksum_label), "ok")
            QMessageBox.information(self, ui_language.tr("Backup Saved"),
                ui_language.tr('Saved {0} backup:\n{1}', entry.file_type, entry.filename))

        self._run_task(task, on_success=on_success)

    def _verified_ms41_read_backup(self, data):
        """Find an intact catalogue copy of the exact image read from the connected ECU."""
        digest = hashlib.sha256(data).hexdigest()
        for entry in self._backup_mgr.entries:
            if entry.sha256 == digest and entry.source.startswith("ECU read"):
                try:
                    self._backup_mgr.read_data(entry.filename, digest)
                except (OSError, ValueError):
                    continue
                return entry
        return None

    def _backup_ms41_before_write(self, log_fn, progress_fn, *, route, entry_mode, source="ECU read (pre-write)"):
        log_fn("Reading the full 256 KiB ECU image for the pre-write backup…")
        # The worker uses the original read exception to retain completed data
        # and recover the connection when a Soft-BSL return is unconfirmed.
        data = self._read_image_auto("full", log_fn, progress_fn, route=route, entry_mode=entry_mode)
        try:
            if len(data) != MS41ECU.FULL_ROM_SIZE:
                raise ValueError(f"expected {MS41ECU.FULL_ROM_SIZE:,} bytes, got {len(data):,}")
            entry = self._backup_save_bytes(data, "full", source=source)
        except Exception as error:
            raise MS41WriteNotStarted(
                f"The full ECU backup could not be saved before writing: {error}") from error
        log_fn(OperatorText('Pre-write backup saved: {0}', entry.filename), "ok")
        return entry

    def _backup_save_bytes(self, data, mode: str, source: str, *, checksum_context=None,
                           read_checksum_summary=""):
        """Save an in-memory ECU image to the backup catalogue with a derived name."""
        eid = self._ecu_id or ""
        vin = self._ecu_vin or ""
        safe_eid = "".join(ch for ch in eid if ch.isalnum()) or "ecu"
        safe_vin = "".join(ch for ch in vin if ch.isalnum())
        typ = "full" if mode == "full" else "partial"
        ts  = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        family = self._ds2.family.lower() if self._is_ms42_ms43() else "ms41"
        parts = [family, safe_eid, typ] + ([safe_vin] if safe_vin else []) + [ts]
        name = "_".join(parts) + ".bin"
        return self._backup_mgr.add_data(bytes(data), name, source=source,
                                         ecu_id=eid, vin=vin, checksum_context=checksum_context,
                                         read_checksum_summary=read_checksum_summary)

    def _record_full_ecu_read(self, data, source="ECU read"):
        """Cache and catalogue one authoritative full ECU read from any GUI workflow."""
        data = bytes(data)
        if len(data) != MS41ECU.FULL_ROM_SIZE:
            raise ValueError(
                f"full ECU read must be {MS41ECU.FULL_ROM_SIZE:,} bytes "
                f"(got {len(data):,})")
        # Persist first. A requested backup is not considered available until the
        # bytes and catalogue entry have both been written successfully.
        entry = self._backup_save_bytes(bytearray(data), "full", source=source)
        program_variant = MS41ECU.detect_program_variant(data)
        if program_variant:
            self._ecu_program_variant = program_variant
            if self._ecu_variant != program_variant:
                self._ecu_variant = program_variant
                self._log(OperatorText('Program variant confirmed from full read: {0}', program_variant), "ok")
        program_compatibility_id = MS41ECU.read_program_compatibility_id(data)
        if program_compatibility_id:
            self._ecu_program_compatibility_id = program_compatibility_id
        identity_info = identity.decode_identity(data)
        if identity_info.serial and not self._ecu_identity_source:
            self._ecu_identity_source = data[:identity.BOOT_DATA_OFF + identity.BOOT_DATA_SIZE]
        self._session_backup_read = True
        self._last_full_read = data
        self._last_full_read_key = self._identity_connection_key(
            identity_info.serial)
        self._refresh_backup_table()
        return entry

    def _on_backup_flash(self):
        entry = self._selected_backup()
        if not entry:
            return
        if self._ds2 is None:
            QMessageBox.information(self, ui_language.tr("Not Connected"), ui_language.tr("Connect to the ECU first."))
            return
        mode = "full" if entry.file_type == "Full ROM" else "tune"
        expected = MS41ECU.FULL_ROM_SIZE if mode == "full" else MS41ECU.TUNE_SIZE
        try:
            data = bytearray(self._backup_mgr.read_data(entry.filename, entry.sha256))
        except (OSError, ValueError, BackupIndexError) as error:
            QMessageBox.warning(self, ui_language.tr("Backup Unavailable"), ui_language.operator_message(error))
            return
        if self._is_ms42_ms43():
            return self._ms42_ms43_write(data, os.path.basename(entry.path), mode, source=entry.source)
        if len(data) != expected:
            QMessageBox.critical(self, ui_language.tr("Size Error"),
                ui_language.tr('Backup file size mismatch: {0} vs {1} bytes.', f'{len(data):,}', f'{expected:,}'))
            return
        # Sanity check (backup file could have been corrupted or replaced externally)
        ff_ratio   = data.count(0xFF) / len(data)
        zero_ratio = data.count(0x00) / len(data)
        if ff_ratio > 0.95:
            QMessageBox.critical(self, ui_language.tr("Invalid Backup"),
                ui_language.tr('Backup is {0}% 0xFF — appears to be a blank erased chip.\nFlash aborted.', f'{ff_ratio * 100:.0f}'))
            return
        if zero_ratio > 0.95:
            QMessageBox.critical(self, ui_language.tr("Invalid Backup"),
                ui_language.tr('Backup is {0}% zero bytes and is not a valid ROM.\nFlash aborted.', f'{zero_ratio * 100:.0f}'))
            return
        # Route through the DS2 write path (with its variant/CAL-ID guard,
        # confirmation, retry and optional verify).
        if mode == "full":
            identity_edit = entry.source == IDENTITY_BACKUP_SOURCE
            self._ds2_write_full(
                data, os.path.basename(entry.path),
                require_boot_write=identity_edit,
                boot_patch_removals=entry.boot_patch_removals,
                preserve_boot_identity=False if identity_edit else None)
        else:
            self._ds2_write_tune(data, os.path.basename(entry.path))

    def _on_backup_open_in_bsl(self):
        """Load the selected catalogue file as a reference without starting hardware BSL."""
        entry = self._selected_backup()
        if not entry:
            return
        path = os.path.abspath(entry.path)
        if not os.path.isfile(path):
            QMessageBox.critical(
                self, ui_language.tr("File Missing"), ui_language.tr('Selected Bin file was not found:\n{0}', path))
            return
        try:
            size = os.path.getsize(path)
            profile = None
            if size in (0x8000, 0x10000, ms42_ms43_image.FULL_SIZE):
                with open(path, "rb") as handle:
                    profile = ms42_ms43_image.image_profile(handle.read())
        except OSError as error:
            QMessageBox.critical(
                self, ui_language.tr("File Unavailable"), ui_language.tr('Could not inspect the selected Bin:\n{0}', error))
            return
        if size not in (MS41ECU.TUNE_SIZE, MS41ECU.FULL_ROM_SIZE) and profile is None:
            QMessageBox.critical(
                self, ui_language.tr("Unsupported BSL Reference"),
                ui_language.tr('Selected Bin is {0} bytes. Use an MS41 tune/full ROM or a recognized MS42/MS43 calibration/full image.', f'{size:,}'))
            return

        self._bsl_ref = path
        self._bsl_ref_sha256 = entry.sha256
        self._bsl_ref_source = getattr(entry, "source", None)
        self._bsl_ref_lbl.setText(os.path.basename(path))
        self.cb_bsl_family.setCurrentText(profile.name if profile else "MS41")
        if size == (profile.partial_size if profile else MS41ECU.TUNE_SIZE):
            tune_index = self.cb_bsl_region.findData("tune")
            if tune_index >= 0:
                self.cb_bsl_region.setCurrentIndex(tune_index)
        self._invalidate_bsl_plan()
        self.tabs.setCurrentIndex(self._bsl_tab_index)
        self._log(OperatorText('BSL reference loaded from Bins: {0}', os.path.basename(path)))

    def _on_backup_edit_config(self):
        """Load the selected backup into the ECU Config tab (FILE mode) and switch to it."""
        entry = self._selected_backup()
        if not entry:
            return
        try:
            data = self._backup_mgr.read_data(entry.filename, entry.sha256)
        except (OSError, ValueError, BackupIndexError) as error:
            QMessageBox.warning(self, ui_language.tr("Configuration Unavailable"), ui_language.operator_message(error))
            return
        if self._load_config_from_path(entry.path, data):
            self.tabs.setCurrentIndex(self._config_tab_index)

    def _on_backup_open_patches(self):
        entry = self._selected_backup()
        if not entry:
            return
        try:
            data = self._backup_mgr.read_data(entry.filename, entry.sha256)
        except (OSError, ValueError, BackupIndexError) as error:
            QMessageBox.warning(self, ui_language.tr("Patch base unavailable"), ui_language.operator_message(error))
            return
        if self._load_patch_base_path(entry.path, data):
            self.tabs.setCurrentIndex(self._patch_tab_index)

    def _on_backup_open_eeprom(self):
        entry = self._selected_backup()
        if entry is None or entry.file_type not in ("EEPROM", "Retained Data"):
            return
        try:
            image = self._backup_mgr.read_data(entry.filename, entry.sha256)
            if len(image) in (2048, 16384):
                if self._ms42_ms43_interrupted():
                    raise ValueError("Complete the pending storage write before replacing its target.")
                family = entry.variant if entry.variant in ("MS42", "MS43") else None
                kind = "eeprom" if len(image) == 2048 else "retained"
                if self._ms42_ms43_load_storage_bytes(
                        image, f"Bins: {entry.filename}", family=family, kind=kind,
                        software_id=entry.cal_id):
                    self.tabs.setCurrentIndex(self._eeprom_tab_index)
                return
            variant = (
                entry.variant if entry.variant in _SOFTBSL_PATCH_VERSIONS
                else None)
            if not self._confirm_eeprom_target_replace(
                    "Loading the selected Bins image"):
                return
            self._show_eeprom_image(
                image, f"Bins: {entry.filename}", variant=variant)
        except Exception as error:
            QMessageBox.critical(
                self, ui_language.tr("EEPROM Image Unavailable"), ui_language.operator_message(error))
            return
        self.tabs.setCurrentIndex(self._eeprom_tab_index)

    def _on_backup_notes(self):
        entry = self._selected_backup()
        if not entry:
            return
        notes, ok = QInputDialog.getText(
            self, ui_language.tr("Edit Notes"), ui_language.tr("Notes:"), text=entry.notes
        )
        if ok:
            try:
                self._backup_mgr.update_notes(entry, notes)
            except (OSError, ValueError, BackupIndexError) as error:
                QMessageBox.warning(self, ui_language.tr("Notes Not Saved"), ui_language.operator_message(error))
                return
            self._refresh_backup_table()

    def _on_backup_rename(self):
        entry = self._selected_backup()
        if entry is None or self._task_busy:
            return
        name, accepted = QInputDialog.getText(
            self, ui_language.tr("Rename Image"), ui_language.tr("Filename:"), text=os.path.basename(entry.filename))
        if accepted:
            try:
                renamed = self._backup_mgr.rename_exact(entry.filename, entry.sha256, name)
                self._refresh_backup_table(selected=[(renamed.filename, renamed.sha256)])
            except (OSError, ValueError) as error:
                QMessageBox.warning(self, ui_language.tr("Image Not Renamed"), ui_language.operator_message(error))

    def _on_backup_move(self):
        entries = self._selected_backups()
        if not entries or self._task_busy:
            return
        folders = ["", *self._backup_mgr.folders]
        dialog = QInputDialog(self)
        dialog.setWindowTitle(ui_language.tr("Move Images"))
        dialog.setLabelText(ui_language.tr("Destination folder:"))
        dialog.setComboBoxItems([ui_language.tr("Unfiled"), *folders[1:]])
        dialog.setComboBoxEditable(False)
        if dialog.exec_() == QDialog.Accepted:
            folder = folders[dialog.findChild(QComboBox).currentIndex()]
            try:
                moved = []
                for entry in entries:
                    target = self._backup_mgr.update_folder_exact(entry.filename, entry.sha256, folder)
                    moved.append((target.filename, target.sha256))
                self._refresh_backup_table(selected=moved)
            except (OSError, ValueError) as error:
                QMessageBox.warning(self, ui_language.tr("Folder Update Incomplete"), ui_language.operator_message(error))

    def _on_backup_create_folder(self):
        if self._task_busy:
            return
        name, accepted = QInputDialog.getText(self, ui_language.tr("New Folder"), ui_language.tr("Folder name:"))
        if accepted:
            try:
                name = self._backup_mgr.create_folder(name)
                self._refresh_backup_table()
                self.cb_backup_folder.setCurrentIndex(self.cb_backup_folder.findData(name.strip()))
            except (OSError, ValueError) as error:
                QMessageBox.warning(self, ui_language.tr("Folder Not Created"), ui_language.operator_message(error))

    def _on_backup_rename_folder(self):
        folder = self.cb_backup_folder.currentData()
        if not folder or self._task_busy:
            return
        name, accepted = QInputDialog.getText(
            self, ui_language.tr("Rename Folder"), ui_language.tr("Folder name:"), text=folder)
        if accepted:
            try:
                name = self._backup_mgr.normalize_folder(name)
                selected = [(name + entry.filename[len(folder):], entry.sha256)
                            for entry in self._selected_backups()]
                self._backup_mgr.rename_folder(folder, name)
                self._refresh_backup_table(selected=selected)
                self.cb_backup_folder.setCurrentIndex(self.cb_backup_folder.findData(name.strip()))
            except (OSError, ValueError) as error:
                QMessageBox.warning(self, ui_language.tr("Folder Not Renamed"), ui_language.operator_message(error))

    def _on_backup_open_tuning(self):
        from tuning_suite import handoff_editor
        from PyQt5.QtCore import QProcess
        if self._task_busy:
            return
        entry = self._selected_backup()
        if entry is None or entry.file_type not in ("Full ROM", "Tune"):
            return
        executable, reason = handoff_editor()  # Recheck if uninstalled since selection.
        if executable is None:
            self._set_backup_buttons_enabled()
            QMessageBox.information(self, ui_language.tr("Tuning Suite Unavailable"), ui_language.tr(reason))
            return
        working = None
        try:
            data = self._backup_mgr.read_data(entry.filename, entry.sha256)
            directory = mutable_path("editor")
            directory.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(
                    prefix=Path(entry.filename).stem + "-", suffix=".bin",
                    dir=directory, delete=False) as stream:
                working = Path(stream.name)
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
            started, _pid = QProcess.startDetached(
                str(executable), ["--open", str(working)], str(executable.parent))
            if not started:
                raise OSError("The installed Tuning Suite could not be started.")
        except (OSError, ValueError) as error:
            if working is not None:
                try:
                    working.unlink()
                except OSError:
                    pass
            QMessageBox.warning(self, ui_language.tr("Tuning Suite Unavailable"), ui_language.operator_message(error))
            return
        self._log(OperatorText('Tuning Suite editing copy: {0}. Import the saved result into Bins.', working), "ok")

    def _on_browse_library_artifacts(self, area):
        from library_browser import LibraryBrowser
        roots = ([Path(LOG_DIR)] if area == "Logs" else
                 [Path(IDENTITY_RECOVERY_DIR), Path(EEPROM_BACKUP_DIR),
                  Path(BACKUP_DIR) / "native_fast", Path(BACKUP_DIR) / "transmission"])
        if area == "Recovery":
            roots.extend((Path(BACKUP_DIR) / "bsl", Path(BACKUP_DIR) / "ms42_ms43" / "journals"))
        dialog = LibraryBrowser(self, area, roots)
        dialog.show()

    def _on_backup_delete(self):
        entry = self._selected_backup()
        if not entry:
            return
        ans = QMessageBox.question(
            self, ui_language.tr("Confirm Delete"),
            ui_language.tr('Delete backup file:\n{0}\n\nThis cannot be undone.', entry.filename),
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No,
        )
        if ans == QMessageBox.Yes:
            try:
                self._backup_mgr.remove(entry)
                self._refresh_backup_table()
            except (OSError, ValueError, BackupIndexError) as error:
                QMessageBox.warning(self, ui_language.tr("Backup Delete Failed"), ui_language.operator_message(error))
                return
            self._log(OperatorText('Backup deleted: {0}', entry.filename), "warn")

    def _on_backup_open_folder(self):
        selected = self.cb_backup_folder.currentData()
        entry = self._selected_backup()
        folder = self._backup_mgr.folder_path(
            selected if selected is not None else (entry.folder if entry else ""))
        if not QDesktopServices.openUrl(QUrl.fromLocalFile(folder)):
            QMessageBox.warning(self, ui_language.tr("Open Folder Failed"), ui_language.tr('Could not open:\n{0}', folder))

    def _on_backup_refresh(self):
        if self._task_busy:
            return
        try:
            self._refresh_backup_table()
        except (OSError, ValueError, BackupIndexError) as error:
            QMessageBox.warning(self, ui_language.tr("Bins Refresh Failed"), ui_language.operator_message(error))

    def _set_backup_buttons_enabled(self, enabled: bool=True):
        # State is recomputed from busy/connection/selection rather than the
        # `enabled` arg (kept for call-site compatibility): local file operations
        # must stay available while disconnected.
        busy           = getattr(self, "_task_busy", False)
        connected      = getattr(self, "_ds2", None) is not None
        if self._ms42_ms43_link_unavailable():
            connected = False
        selected_count = len(self._selected_backup_rows())
        single         = selected_count == 1
        entry          = self._selected_backup() if single else None
        is_eeprom      = bool(entry and entry.file_type in ("EEPROM", "Retained Data"))
        is_full        = bool(entry and entry.file_type == "Full ROM")
        is_rom         = bool(entry and entry.file_type in ("Full ROM", "Tune"))
        idle           = not busy
        # ECU operations — need a live DS2 connection.
        self.btn_backup_ecu.setEnabled(idle and connected)
        self.btn_backup_flash.setEnabled(idle and connected and is_rom)
        ui_language.bind(self.btn_backup_flash, "toolTip", "Review the selected image for flashing.")
        self.btn_backup_compare.setEnabled(idle and selected_count == 2)
        # Local file operations — work offline, just need a selected row.
        self.act_backup_open_bsl.setEnabled(idle and is_rom)
        self.act_backup_patches.setEnabled(idle and is_full)
        self.act_backup_config.setEnabled(idle and is_rom)
        self.act_backup_eeprom.setEnabled(idle and is_eeprom)
        self.act_backup_eeprom.setText("ECU Data" if getattr(entry, "variant", None) in ("MS42", "MS43") else "EEPROM")
        self.act_backup_notes.setEnabled(idle and single)
        self.act_backup_del.setEnabled(idle and single)
        self.act_backup_rename.setEnabled(idle and single)
        self.act_backup_move.setEnabled(idle and selected_count > 0)
        self.act_backup_refresh.setEnabled(idle)
        from tuning_suite import handoff_editor
        executable, reason = handoff_editor()
        self.act_backup_tuning.setEnabled(idle and is_rom and executable is not None)
        self.act_backup_tuning.setToolTip(reason)
        self._apply_transmission_recovery_quarantine()

    def _read_workflow_file(self, path, title):
        try:
            return Path(path).read_bytes()
        except OSError as error:
            QMessageBox.warning(self, ui_language.tr(title), ui_language.operator_message(error))
            return None

    def _on_check_file(self):
        path, _ = QFileDialog.getOpenFileName(
            self, ui_language.tr("Select ROM / Tune file"), "", ui_language.file_filters("Binary Files (*.bin);;All Files (*)")
        )
        if not path:
            return
        data = self._read_workflow_file(path, "Checksum Verification Unavailable")
        if data is None:
            return
        data = bytearray(data)
        if ms42_ms43_image.image_profile(data):
            status = ms42_ms43_image.checksum_status(
                data, context=self._backup_mgr.checksum_context(data))
            self._log(OperatorText('--- Verify checksums: {0} ---', os.path.basename(path)))
            for detail in status["details"]:
                self._log(detail, "info")
            return
        ok, details = verify_checksum(data)
        self._log(OperatorText('--- Verify checksums: {0} ---', os.path.basename(path)))
        for d in details:
            self._log(d, "ok" if ok else "warn")
        self._log("Result: ALL VALID" if ok else "Result: MISMATCH — use Correct Checksums",
                  "ok" if ok else "error")

    def _on_fix_file(self):
        path, _ = QFileDialog.getOpenFileName(
            self, ui_language.tr("Select ROM or calibration to correct checksums"), "",
            ui_language.file_filters("Binary Files (*.bin);;All Files (*)")
        )
        if not path:
            return
        data = self._read_workflow_file(path, "Checksum Correction Unavailable")
        if data is None:
            return
        data = bytearray(data)
        profile = ms42_ms43_image.image_profile(data)
        if profile:
            context = self._backup_mgr.checksum_context(data)
            if profile.name == "MS43" and len(data) == profile.partial_size and context is None:
                context_path, _ = QFileDialog.getOpenFileName(
                    self, ui_language.tr("Select Matching MS43 Full Image for Checksum Context"), "",
                    ui_language.file_filters("Binary Files (*.bin);;All Files (*)"))
                if not context_path:
                    return
                try:
                    context = Path(context_path).read_bytes()
                except OSError as error:
                    QMessageBox.warning(self, ui_language.tr("Context Not Loaded"), ui_language.operator_message(error))
                    return
            try:
                patched, details = ms42_ms43_image.correct_checksums(data, profile.name, context)
            except ValueError as error:
                QMessageBox.warning(self, ui_language.tr("Checksum Correction Unavailable"), ui_language.operator_message(error))
                return
        elif len(data) not in (MS41ECU.FULL_ROM_SIZE, MS41ECU.TUNE_SIZE):
            QMessageBox.warning(self, ui_language.tr("Wrong Size"),
                ui_language.tr("Checksum correction needs a 256 KB full ROM or a 24 KB partial."))
            return
        else:
            try:
                patched, details = correct_verified_checksums(data)
            except ValueError as error:
                QMessageBox.warning(self, ui_language.tr("Checksum Correction Unavailable"), ui_language.operator_message(error))
                return
        source = Path(path)
        out, _ = QFileDialog.getSaveFileName(
            self, ui_language.tr("Save checksum-corrected image"),
            str(source.with_name(timestamped_bin_name(source.stem + "_cksum"))),
            ui_language.file_filters("Binary Files (*.bin);;All Files (*)")
        )
        if not out:
            return
        try:
            write_bin(out, patched)
        except OSError as error:
            QMessageBox.warning(self, ui_language.tr("File Not Saved"), ui_language.operator_message(error))
            return
        self._log(OperatorText('--- Correct checksums: {0} ---', os.path.basename(path)))
        for d in details:
            self._log(d)
        self._log(OperatorText('Saved: {0}', out), "ok")

    # -------------------------------------------------------------------
    # DTC
    # -------------------------------------------------------------------

    def _reset_module_coding(self):
        self._module_coding_state = None
        if not hasattr(self, "_coding_settings_layout"):
            return
        while self._coding_settings_layout.count():
            item = self._coding_settings_layout.takeAt(0)
            if item.widget() is not None:
                item.widget().deleteLater()
        self._coding_controls.clear()
        self._coding_rows.clear()
        self._coding_notes.clear()
        self.btn_write_module_coding.setEnabled(False)

    def _refresh_transmission_recovery_quarantine(
            self, identity=None, *, announce=False):
        """Bind the newest incomplete journal only to its exact connected DME."""
        identity = bytes(
            self._last_ident_raw if identity is None else identity
        )
        if not identity:
            return bool(self._transmission_recovery_quarantine_id)
        previous = self._transmission_recovery_quarantine_id
        match = None
        try:
            for record in transmission_conversion.recoverable_connected_swaps(
                    self._transmission_swap_journal):
                session = transmission_conversion.load_connected_swap_journal(
                    record)
                if session.dme_ident == identity:
                    match = record, session
                    break
        except Exception as error:
            message = str(error)
            changed = message != self._transmission_recovery_quarantine_error
            self._transmission_recovery_quarantine_error = message
            if changed or announce:
                self._log(
                    OperatorText('Could not inspect transmission recovery records: {0}', error),
                    "error",
                )
                if hasattr(self, "transmission_swap_details"):
                    self.transmission_swap_details.setPlainText(
                        "Transmission recovery records could not be verified, so "
                        "ECU writes are disabled. Read-only diagnostics remain "
                        "available.\n\nKeep the recovery files intact and correct "
                        f"the reported problem in:\n"
                        f"{self._transmission_swap_journal.directory}\n\n"
                        f"Details: {error}"
                    )
            if hasattr(self, "btn_transmission_swap_check"):
                self._update_transmission_swap_actions()
            self._apply_transmission_recovery_quarantine()
            return True

        self._transmission_recovery_quarantine_error = None
        if match is None:
            self._transmission_recovery_quarantine_id = None
            self._transmission_recovery_quarantine_token = None
            if hasattr(self, "btn_transmission_swap_check"):
                self._update_transmission_swap_actions()
            return False

        record, session = match
        self._transmission_recovery_quarantine_id = record.operation_id
        self._transmission_recovery_quarantine_token = session.token
        if announce and previous != record.operation_id:
            self._log(
                "An unfinished transmission conversion matches this engine "
                "computer. Other writes are quarantined until guided recovery "
                "finishes.",
                "warn",
            )
            if (hasattr(self, "transmission_swap_details")
                    and getattr(self, "_transmission_swap_phase", "idle")
                    not in {"awaiting_cycle", "recovery"}):
                self.transmission_swap_details.setPlainText(
                    "Interrupted transmission conversion found for this engine "
                    "computer.\n\nOther ECU writes are disabled. Read-only "
                    "diagnostics remain available. Use Recover Interrupted "
                    "Conversion to finish the reviewed conversion or restore the "
                    "archived original coding."
                )
        if hasattr(self, "btn_transmission_swap_check"):
            self._update_transmission_swap_actions()
        self._apply_transmission_recovery_quarantine()
        return True

    def _transmission_recovery_quarantined(self):
        return bool(
            self._transmission_recovery_quarantine_id
            or self._transmission_recovery_quarantine_error
            or getattr(self, "_transmission_swap_phase", "idle")
            in {"awaiting_cycle", "recovery"}
        )

    def _apply_transmission_recovery_quarantine(self):
        if not self._transmission_recovery_quarantined():
            return
        for name in self._TRANSMISSION_QUARANTINED_BUTTONS:
            button = getattr(self, name, None)
            if button is not None:
                button.setEnabled(False)
        for button in getattr(self, "actuator_buttons", {}).values():
            button.setEnabled(False)
        resolve = getattr(self, "btn_eeprom_resolve", None)
        if resolve is not None:
            resolve.setEnabled(False)

    def _run_state_changing_task(
            self, task_fn, on_success=None, on_failure=None, *,
            transmission_recovery=False):
        """Recheck durable recovery state immediately before any ECU mutation."""
        if self._task_busy:
            return False
        self._refresh_transmission_recovery_quarantine(announce=True)
        if (self._transmission_recovery_quarantined()
                and (not transmission_recovery
                     or self._transmission_recovery_quarantine_error)):
            self._apply_transmission_recovery_quarantine()
            if self._transmission_recovery_quarantine_error:
                detail = (
                    "Transmission recovery records could not be verified, so ECU "
                    "writes are disabled. Keep the recovery files intact and correct "
                    "the reported problem in:\n"
                    f"{self._transmission_swap_journal.directory}\n\n"
                    f"Details: {self._transmission_recovery_quarantine_error}"
                )
            else:
                detail = (
                    "An unfinished transmission conversion matches this engine "
                    "computer. Other writes are disabled until it is resolved.\n\n"
                    "Read-only diagnostics remain available. Open Coding and use "
                    "Recover Interrupted Conversion."
                )
            QMessageBox.warning(
                self,
                ui_language.tr("Transmission Recovery Required"),
                ui_language.tr(detail),
            )
            return False
        return self._run_task(
            task_fn, on_success=on_success, on_failure=on_failure)

    def _mark_transmission_journal_failed(self, operation_id, error, log_fn):
        """Keep the original operation error authoritative if journaling also fails."""
        try:
            record = self._transmission_swap_journal.load(operation_id)
            if record.phase in {"writing", "awaiting_cycle"}:
                message = f"{type(error).__name__}: {error}"[:4096]
                self._transmission_swap_journal.mark_failed(
                    operation_id, message)
        except Exception as journal_error:
            log_fn(
                OperatorText('Could not update the transmission recovery record: {0}', journal_error),
                "error",
            )

    def _resume_transmission_journal(self, operation_id, expected_phase):
        record = self._transmission_swap_journal.load(operation_id)
        if record.phase == "failed":
            if record.failed_from != expected_phase:
                raise RuntimeError(
                    "The recovery record is not at the expected conversion stage.")
            record = self._transmission_swap_journal.resume(operation_id)
        if record.phase != expected_phase:
            raise RuntimeError(
                "The recovery record no longer matches this conversion stage.")

    def _finish_transmission_eeprom(
            self, session, image, operation_id, *, restoring_original=False):
        if restoring_original:
            return transmission_conversion.mark_original_eeprom_written(
                session,
                image,
                journal=self._transmission_swap_journal,
                journal_id=operation_id,
            )
        return transmission_conversion.mark_eeprom_written(
            session,
            image,
            journal=self._transmission_swap_journal,
            journal_id=operation_id,
        )

    def _read_transmission_eeprom_record(
            self, family, expected_identity, log_fn, progress_fn):
        """Read the one MS41 EEPROM record owned by transmission conversion."""
        expected_identity = bytes(expected_identity)

        def event_cb(event, fields):
            if event == "automatic_read_recovery":
                log_fn(
                    "Stock K-Line record-read recovery "
                    + ("confirmed normal communication."
                       if fields.get("recovered") else
                       "could not confirm normal communication."),
                    "warn",
                )

        result = self._run_via_native_fast_ds2(
            lambda port, pf, _lf: ds2_fast_read.read_eeprom_record_d2xx(
                port,
                family,
                expected_identity=expected_identity,
                progress_cb=pf,
                event_cb=event_cb,
                echo=self._connection_echo,
            ),
            log_fn,
            progress_fn,
            expected_identity=expected_identity,
        )
        if bytes(result.identity) != expected_identity:
            raise RuntimeError(
                "The engine computer identity changed during the record read.")
        record = bytes(result.record)
        if len(record) != 4:
            raise RuntimeError("The DME returned an invalid transmission record.")
        return record

    def _write_transmission_eeprom_record(
            self, family, expected_record, target_record, expected_identity,
            log_fn, progress_fn):
        """Compare, write, and read back one checked MS41 transmission record."""
        expected_identity = bytes(expected_identity)
        target_record = bytes(target_record)
        result = self._run_via_native_fast_ds2(
            lambda port, pf, _lf:
            ds2_native_fast_service.write_eeprom_record_d2xx(
                port,
                family,
                bytes(expected_record),
                target_record,
                expected_identity=expected_identity,
                progress_cb=pf,
            ),
            log_fn,
            progress_fn,
            expected_identity=expected_identity,
        )
        if bytes(result.identity) != expected_identity:
            raise RuntimeError(
                "The engine computer identity changed during the record write.")
        if bytes(result.record) != target_record:
            raise RuntimeError(
                "The DME transmission-record readback differs from the reviewed target.")
        return bytes(result.record)

    def _prepare_transmission_swap_core(self, target, log_fn, progress_fn):
        """Build one live, zero-write conversion plan from all fitted owners."""
        if self._ds2 is None:
            raise RuntimeError("A normal K-Line connection is required.")
        identity_bytes = bytes(self._diagnostic_link().identify())
        for record in transmission_conversion.recoverable_connected_swaps(
                self._transmission_swap_journal):
            pending = transmission_conversion.load_connected_swap_journal(record)
            if pending.dme_ident == identity_bytes:
                raise RuntimeError(
                    "An interrupted transmission conversion exists for this engine "
                    "computer. Use Recover Interrupted Conversion before starting "
                    "another plan.")
        def read_eeprom_record(family, expected_identity):
            progress_fn(0, 0, "Reading the DME transmission record")
            record = self._read_transmission_eeprom_record(
                family, expected_identity, log_fn, progress_fn,
            )
            if self._ds2 is None:
                raise RuntimeError(
                    "Normal K-Line did not reconnect after the record read.")
            return record

        progress_fn(0, 0, "Reading the fitted coding modules")
        session = transmission_conversion.prepare_connected_swap(
            self._diagnostic_link(), target, read_eeprom_record=read_eeprom_record,
            expected_identity=identity_bytes)
        if session.ready:
            self._transmission_swap_sessions[session.token] = session
            log_fn("Every required coding owner agrees with the source vehicle.", "ok")
        return session.wire()

    def _execute_transmission_swap_core(
            self, token, mechanical_confirmed, log_fn, progress_fn):
        """Write or verify one previously admitted conversion transaction."""
        session = self._transmission_swap_sessions.get(token)
        if session is None:
            raise RuntimeError(
                "This compatibility result is no longer active. Check again.")
        if not mechanical_confirmed:
            raise RuntimeError("Confirm the completed mechanical swap before coding.")
        if self._ds2 is None:
            raise RuntimeError("A normal K-Line connection is required.")
        operation_id = self._transmission_swap_journal_ids.get(token, token)

        if session.phase == "prepared":
            self._transmission_swap_journal_ids[token] = operation_id
            eeprom_current = None
            if session.family.startswith("MS41"):
                progress_fn(0, 0, "Rechecking the DME transmission record")
                eeprom_current = self._read_transmission_eeprom_record(
                    session.family, session.dme_ident, log_fn, progress_fn,
                )
                if self._ds2 is None:
                    raise RuntimeError(
                        "Normal K-Line did not reconnect after the record check.")
            progress_fn(0, 0, "Archiving and writing the fitted coding modules")
            try:
                result = transmission_conversion.write_connected_modules(
                    self._diagnostic_link(),
                    session,
                    archive_dir=os.path.join(BACKUP_DIR, "transmission"),
                    journal=self._transmission_swap_journal,
                    journal_id=operation_id,
                    eeprom_current=eeprom_current,
                )
            except Exception as error:
                self._mark_transmission_journal_failed(
                    operation_id, error, log_fn)
                if not session.written or session.phase == "rolled_back":
                    self._transmission_swap_sessions.pop(token, None)
                raise
            if not session.family.startswith("MS41"):
                return result

            progress_fn(0, 0, "Writing the reviewed DME EEPROM record")
            try:
                transmission_conversion.mark_eeprom_write_intent(
                    session,
                    self._transmission_swap_journal,
                    journal_id=operation_id,
                )
                after = self._write_transmission_eeprom_record(
                    session.family,
                    eeprom_current,
                    transmission_conversion.connected_swap_eeprom_record(
                        session, target=True),
                    session.dme_ident,
                    log_fn,
                    progress_fn,
                )
            except Exception:
                session.phase = "recovery"
                session.status = "action_required"
                session.title = "Transmission-record write needs guided recovery"
                raise
            return self._finish_transmission_eeprom(
                session, after, operation_id)

        if session.phase not in {"awaiting_cycle", "rollback_awaiting_cycle"}:
            raise RuntimeError(
                "This conversion cannot continue until its pending recovery is resolved.")
        self._resume_transmission_journal(operation_id, "awaiting_cycle")
        try:
            if bytes(self._diagnostic_link().identify()) != session.dme_ident:
                raise RuntimeError(
                    "The connected engine computer differs from the conversion plan.")
        except DS2Error:
            port = self._connection_port
            try:
                self._ds2.close()
            except Exception:
                pass
            self._ds2 = None
            if not port or not self._reopen_ds2_with_retry(
                    port, log_fn, expected_identity=session.dme_ident):
                raise RuntimeError(
                    "Normal K-Line did not return after the ignition cycle.")
        try:
            eeprom_after = None
            if session.family.startswith("MS41"):
                progress_fn(
                    0, 0, "Reading the DME transmission record after the ignition cycle")
                eeprom_after = self._read_transmission_eeprom_record(
                    session.family, session.dme_ident, log_fn, progress_fn,
                )
                if self._ds2 is None:
                    raise RuntimeError(
                        "Normal K-Line did not reconnect after the record "
                        "verification read.")
            progress_fn(0, 0, "Independently verifying every changed module")
            verify = (
                transmission_conversion.verify_connected_original
                if session.phase == "rollback_awaiting_cycle"
                else transmission_conversion.verify_connected_swap
            )
            result = verify(
                self._diagnostic_link(),
                session,
                eeprom_after=eeprom_after,
                journal=self._transmission_swap_journal,
                journal_id=operation_id,
            )
        except Exception as error:
            self._mark_transmission_journal_failed(
                operation_id, error, log_fn)
            raise
        try:
            transmission_conversion.settle_superseded_connected_swaps(
                self._transmission_swap_journal, operation_id)
        except Exception as error:
            log_fn(
                OperatorText('The vehicle passed final verification, but older local recovery records could not be settled: {0}', error),
                "warn",
            )
        self._transmission_swap_sessions.pop(token, None)
        self._transmission_swap_journal_ids.pop(token, None)
        return result

    def _recover_transmission_swap_core(
            self, record, session, action, log_fn, progress_fn):
        """Run one explicit finish-or-restore recovery from its durable archive."""
        if self._ds2 is None:
            raise RuntimeError("A normal K-Line connection is required.")
        operation_id = f"{session.token}-{action}-{uuid.uuid4().hex[:8]}"
        self._transmission_swap_sessions[session.token] = session
        self._transmission_swap_journal_ids[session.token] = operation_id
        eeprom_current = None
        if session.family.startswith("MS41"):
            progress_fn(0, 0, "Checking the DME transmission record before recovery")
            eeprom_current = self._read_transmission_eeprom_record(
                session.family, session.dme_ident, log_fn, progress_fn,
            )
            if self._ds2 is None:
                raise RuntimeError(
                    "Normal K-Line did not reconnect after the record recovery check.")
        progress_fn(0, 0, "Restoring a known baseline before recovery coding")
        try:
            result = transmission_conversion.recover_connected_modules(
                self._diagnostic_link(),
                session,
                action,
                journal=self._transmission_swap_journal,
                journal_id=operation_id,
                supersedes=record.operation_id,
                eeprom_current=eeprom_current,
            )
        except Exception as error:
            self._mark_transmission_journal_failed(
                operation_id, error, log_fn)
            raise
        if result.get("completed"):
            self._transmission_swap_sessions.pop(session.token, None)
            self._transmission_swap_journal_ids.pop(session.token, None)
            result["recovery_action"] = action
            return result
        if not session.family.startswith("MS41"):
            result["recovery_action"] = action
            return result
        if session.phase == "rollback_awaiting_cycle":
            result["recovery_action"] = action
            return result

        restoring_original = action == "original"
        target = transmission_conversion.connected_swap_eeprom_record(
            session, target=not restoring_original)
        progress_fn(0, 0, "Writing the archived DME transmission record")
        try:
            transmission_conversion.mark_eeprom_write_intent(
                session,
                self._transmission_swap_journal,
                journal_id=operation_id,
                restoring_original=restoring_original,
            )
            after = self._write_transmission_eeprom_record(
                session.family,
                eeprom_current,
                target,
                session.dme_ident,
                log_fn,
                progress_fn,
            )
        except Exception:
            session.phase = "recovery"
            session.status = "action_required"
            session.title = "Transmission-record write needs guided recovery"
            raise
        result = self._finish_transmission_eeprom(
            session,
            after,
            operation_id,
            restoring_original=restoring_original,
        )
        result["recovery_action"] = action
        return result

    def _show_transmission_swap_awaiting_cycle(self, token, result):
        self._transmission_swap_token = token
        self._transmission_swap_phase = "awaiting_cycle"
        self.chk_transmission_swap_cycle.setChecked(False)
        self.transmission_swap_details.setPlainText(
            self._format_transmission_swap_result(result))
        for widget in (
                self.lbl_transmission_swap_cycle,
                self.chk_transmission_swap_cycle,
                self.btn_transmission_swap_verify):
            widget.setVisible(True)
        self._update_transmission_swap_actions()

    def _choose_transmission_recovery_action(self, session):
        prompt = QMessageBox(self)
        prompt.setIcon(QMessageBox.Warning)
        ui_language.bind(prompt, "windowTitle", "Recover Interrupted Conversion")
        ui_language.bind(prompt, "text", "A checked local recovery record matches the connected engine computer.")
        ui_language.bind(prompt, "informativeText",
            "Choose Finish reviewed conversion to apply the archived target, or "
            "Restore original coding to put the saved values back. This works with "
            "either transmission fitted.\n\nKeep ignition ON and the engine OFF until the tool asks "
            "for the ignition cycle."
        )
        finish = prompt.addButton(
            ui_language.tr("Finish Reviewed Conversion"), QMessageBox.AcceptRole)
        restore = prompt.addButton(
            ui_language.tr("Restore Original Coding"), QMessageBox.ActionRole)
        cancel = prompt.addButton(QMessageBox.Cancel)
        prompt.setDefaultButton(cancel)
        prompt.setEscapeButton(cancel)
        prompt.exec_()
        if prompt.clickedButton() is finish:
            return "target"
        if prompt.clickedButton() is restore:
            return "original"
        return None

    def _on_recover_transmission_swap(self):
        if self._ds2 is None:
            return

        def task(log_fn, progress_fn):
            progress_fn(0, 0, "Checking durable transmission recovery records")
            records = transmission_conversion.recoverable_connected_swaps(
                self._transmission_swap_journal)
            if not records:
                return None
            identity = bytes(self._diagnostic_link().identify())
            match = None
            for record in records:
                session = transmission_conversion.load_connected_swap_journal(
                    record)
                if session.dme_ident == identity:
                    match = record, session
                    break
            if match is None:
                raise RuntimeError(
                    "No unfinished transmission conversion matches the connected "
                    "engine computer. No coding was changed.")
            record, session = match
            if "awaiting_cycle" in session.phase:
                self._resume_transmission_journal(
                    record.operation_id, "awaiting_cycle")
            return record, session

        def on_success(loaded):
            if loaded is None:
                QMessageBox.information(
                    self,
                    ui_language.tr("No Interrupted Conversion"),
                    ui_language.tr("No unfinished transmission conversion was found."),
                )
                return
            record, session = loaded
            if "awaiting_cycle" in session.phase:
                self._transmission_swap_sessions[session.token] = session
                self._transmission_swap_journal_ids[
                    session.token] = record.operation_id
                self._show_transmission_swap_awaiting_cycle(
                    session.token, session.wire(requires_key_cycle=True))
                self._log(
                    "Restored the interrupted conversion at its ignition-cycle "
                    "verification step.",
                    "warn",
                )
                return
            action = self._choose_transmission_recovery_action(session)
            if action is None:
                return

            def recover_task(log_fn, progress_fn):
                return self._recover_transmission_swap_core(
                    record, session, action, log_fn, progress_fn)

            def recovery_success(result):
                completed = bool(
                    self._transmission_swap_value(result, "completed", False))
                restored = bool(
                    self._transmission_swap_value(result, "restored", False))
                if completed or restored:
                    self._transmission_swap_sessions.pop(session.token, None)
                    self._transmission_swap_journal_ids.pop(session.token, None)
                    self._transmission_swap_token = None
                    self._transmission_swap_phase = "complete"
                    self.transmission_swap_details.setPlainText(
                        self._format_transmission_swap_result(result))
                    for widget in (
                            self.lbl_transmission_swap_cycle,
                            self.chk_transmission_swap_cycle,
                            self.btn_transmission_swap_verify):
                        widget.setVisible(False)
                    self._show_verified_transmission_mode(result)
                    self._update_transmission_swap_actions()
                    self._log(
                        "Original transmission coding restored and verified."
                        if restored else
                        "Interrupted transmission conversion finished and verified.",
                        "ok",
                    )
                    QMessageBox.information(
                        self,
                        ui_language.tr("Transmission Recovery Complete"),
                        ui_language.tr("Every fitted module passed final verification."),
                    )
                    return
                self._show_transmission_swap_awaiting_cycle(
                    session.token, result)
                self._log(
                    "Recovery coding passed readback; the ignition cycle and final "
                    "verification are still required.",
                    "warn",
                )

            def recovery_failure(error):
                if session.token in self._transmission_swap_journal_ids:
                    self._mark_transmission_journal_failed(
                        self._transmission_swap_journal_ids[session.token],
                        error,
                        self._log,
                    )
                self._transmission_swap_token = session.token
                self._transmission_swap_phase = "blocked"
                self.transmission_swap_details.setPlainText(
                    "Recovery did not complete. No success is assumed.\n\n"
                    f"{error}\n\nUse Recover Interrupted Conversion to resume from "
                    "the newest durable record."
                )
                self._update_transmission_swap_actions()
                QMessageBox.critical(
                    self, ui_language.tr("Transmission Recovery Failed"), ui_language.operator_message(error))

            self._run_state_changing_task(
                recover_task,
                on_success=recovery_success,
                on_failure=recovery_failure,
                transmission_recovery=True,
            )

        def on_failure(error):
            QMessageBox.critical(
                self, ui_language.tr("Transmission Recovery Unavailable"), ui_language.operator_message(error))

        self._run_task(task, on_success=on_success, on_failure=on_failure)

    @staticmethod
    def _transmission_swap_value(result, key, default=None):
        if isinstance(result, dict):
            return result.get(key, default)
        return getattr(result, key, default)

    def _show_verified_transmission_mode(self, result):
        self._refresh_transmission_recovery_quarantine()
        restored = bool(
            self._transmission_swap_value(result, "restored", False))
        value = self._transmission_swap_value(
            result, "source" if restored else "target")
        value = getattr(value, "value", value)
        label = getattr(self, "_info_labels", {}).get("Transmission Mode")
        if label is not None and value:
            label.setText(str(value).title())
        self._update_transmission_swap_status()

    def _format_transmission_swap_result(self, result):
        value = self._transmission_swap_value
        title = value(result, "title") or "Compatibility check complete"
        lines = [str(title)]
        family = value(result, "family")
        chassis = value(result, "chassis")
        source = value(result, "source")
        target = value(result, "target")
        recovery_action = value(result, "recovery_action")
        restored = bool(value(result, "restored", False))
        identity = " / ".join(str(item) for item in (chassis, family) if item)
        if identity:
            lines.extend(("", f"Vehicle: {identity}"))
        if recovery_action == "original" or restored:
            lines.append(
                f"Recovery choice: restore the original "
                f"{str(source or 'transmission').title()} coding"
            )
        elif source or target:
            lines.append(
                f"Transmission: {str(source or 'unknown').title()} → "
                f"{str(target or 'unknown').title()}"
            )
        for key, heading in (
                ("reasons", "Why it cannot continue"),
                ("warnings", "Important before continuing"),
                ("changes", "Changes the tool will make")):
            items = value(result, key, ()) or ()
            if isinstance(items, str):
                items = (items,)
            if items:
                lines.extend(("", f"{heading}:"))
                lines.extend(f"• {item}" for item in items)
        return "\n".join(lines)

    def _reset_transmission_swap_plan(self, message=None):
        old_token = getattr(self, "_transmission_swap_token", None)
        if old_token:
            self._transmission_swap_sessions.pop(old_token, None)
            self._transmission_swap_journal_ids.pop(old_token, None)
        self._transmission_swap_token = None
        self._transmission_swap_phase = "idle"
        if not hasattr(self, "transmission_swap_details"):
            return
        self.transmission_swap_details.setPlainText(
            message or "Choose the intended transmission, then check compatibility."
        )
        self.chk_transmission_swap_mechanical.setChecked(False)
        self.chk_transmission_swap_cycle.setChecked(False)
        for widget in (
                self.lbl_transmission_swap_cycle,
                self.chk_transmission_swap_cycle,
                self.btn_transmission_swap_verify):
            widget.setVisible(False)
        self._update_transmission_swap_actions()

    def _on_transmission_swap_target_changed(self, _index=None):
        if not hasattr(self, "btn_transmission_swap_convert"):
            return
        target = self.cb_transmission_swap_target.currentData() or "manual"
        ui_language.bind(self.btn_transmission_swap_convert, "text", 'Convert to {0}', str(target).title())
        self._reset_transmission_swap_plan(
            "Target changed. Run the compatibility check again before conversion."
        )

    def _update_transmission_swap_actions(self, *_args):
        if not hasattr(self, "btn_transmission_swap_check"):
            return
        available = bool(
            self._ds2 is not None and not self._task_busy
            and not self._actuator_cleanup_pending
            and not self._ms42_ms43_link_unavailable()
        )
        phase = getattr(self, "_transmission_swap_phase", "idle")
        awaiting_cycle = phase == "awaiting_cycle"
        locked = phase in {"awaiting_cycle", "recovery"}
        quarantined = bool(
            self._transmission_recovery_quarantine_id
            or self._transmission_recovery_quarantine_error)
        self.cb_transmission_swap_target.setEnabled(
            available and not locked and not quarantined)
        self.btn_transmission_swap_check.setEnabled(
            available and not locked and not quarantined)
        self.btn_transmission_swap_recover.setEnabled(available and not locked)
        self.chk_transmission_swap_mechanical.setEnabled(
            available and phase == "prepared" and not quarantined
        )
        self.btn_transmission_swap_convert.setEnabled(bool(
            available
            and phase == "prepared"
            and not quarantined
            and self._transmission_swap_token
            and self.chk_transmission_swap_mechanical.isChecked()
        ))
        self.chk_transmission_swap_cycle.setEnabled(available and awaiting_cycle)
        self.btn_transmission_swap_verify.setEnabled(bool(
            available
            and awaiting_cycle
            and self._transmission_swap_token
            and self.chk_transmission_swap_cycle.isChecked()
        ))

    def _show_transmission_swap_plan(self, result):
        status = str(
            self._transmission_swap_value(result, "status", "unsupported")
        ).lower()
        token = (
            self._transmission_swap_value(result, "token")
            or self._transmission_swap_value(result, "plan_token")
        )
        ready = status == "ready" and bool(token)
        self._transmission_swap_token = token if ready else None
        self._transmission_swap_phase = "prepared" if ready else "blocked"
        self.transmission_swap_details.setPlainText(
            self._format_transmission_swap_result(result)
        )
        self.chk_transmission_swap_mechanical.setChecked(False)
        self._update_transmission_swap_actions()

    def _on_prepare_transmission_swap(self):
        if not self._ds2:
            return
        target = self.cb_transmission_swap_target.currentData() or "manual"

        def task(log_fn, progress_fn):
            log_fn("Checking vehicle compatibility for transmission conversion…")
            return self._prepare_transmission_swap_core(
                target, log_fn, progress_fn
            )

        def on_success(result):
            self._show_transmission_swap_plan(result)
            if self._transmission_swap_phase == "prepared":
                self._log("Transmission conversion compatibility check passed.", "ok")
            else:
                self._log("Transmission conversion is not available for this vehicle.", "warn")

        def on_failure(error):
            self._reset_transmission_swap_plan(
                f"Compatibility check failed:\n{error}"
            )
            QMessageBox.critical(self, ui_language.tr("Compatibility Check Failed"), ui_language.operator_message(error))

        self._reset_transmission_swap_plan("Checking the fitted vehicle modules…")
        self._run_task(task, on_success=on_success, on_failure=on_failure)

    def _on_execute_transmission_swap(self):
        if (not self._transmission_swap_token
                or not self.chk_transmission_swap_mechanical.isChecked()):
            return
        target = self.cb_transmission_swap_target.currentData() or "manual"
        answer = QMessageBox.question(
            self,
            ui_language.tr('Convert to {0}?', str(target).title()),
            ui_language.tr(CODING_EXPERIMENTAL_NOTICE + "\n\n"
            "The compatibility check passed and the physical swap was confirmed.\n\n"
            "Keep the ignition ON and the engine OFF. Do not cycle the ignition until "
            "the tool explicitly asks you to.\n\nBegin the conversion?"),
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            return
        self._run_transmission_swap_execute(verify=False)

    def _on_verify_transmission_swap(self):
        if (not self._transmission_swap_token
                or not self.chk_transmission_swap_cycle.isChecked()):
            return
        self._run_transmission_swap_execute(verify=True)

    def _run_transmission_swap_execute(self, *, verify):
        token = self._transmission_swap_token

        def task(log_fn, progress_fn):
            log_fn(
                "Verifying the completed transmission conversion…"
                if verify else "Writing the verified transmission conversion…"
            )
            return self._execute_transmission_swap_core(
                token, True, log_fn, progress_fn
            )

        def on_success(result):
            next_token = (
                self._transmission_swap_value(result, "token")
                or self._transmission_swap_value(result, "plan_token")
                or token
            )
            completed = bool(
                self._transmission_swap_value(result, "completed", False)
            )
            requires_cycle = bool(
                self._transmission_swap_value(
                    result, "requires_key_cycle", False
                )
            )
            self.transmission_swap_details.setPlainText(
                self._format_transmission_swap_result(result)
            )
            if completed:
                restored = bool(
                    self._transmission_swap_value(result, "restored", False))
                self._transmission_swap_token = None
                self._transmission_swap_phase = "complete"
                for widget in (
                        self.lbl_transmission_swap_cycle,
                        self.chk_transmission_swap_cycle,
                        self.btn_transmission_swap_verify):
                    widget.setVisible(False)
                self.chk_transmission_swap_mechanical.setChecked(False)
                self._show_verified_transmission_mode(result)
                self._log(
                    "Original transmission coding restored and verified."
                    if restored else
                    "Transmission conversion completed and verified.",
                    "ok",
                )
                QMessageBox.information(
                    self,
                    (ui_language.tr("Original Coding Restored" if restored else
                     "Transmission Conversion Complete")),
                    (ui_language.tr("The saved transmission coding matched the readback on every reviewed module."
                     if restored else
                     "The vehicle was converted and the fitted modules passed final "
                     "verification.")),
                )
            elif requires_cycle:
                self._show_transmission_swap_awaiting_cycle(
                    next_token, result)
                self._log(
                    "Transmission coding readback passed; ignition cycle and final "
                    "verification are still required.", "warn"
                )
            else:
                self._transmission_swap_token = None
                self._transmission_swap_phase = "blocked"
            self._update_transmission_swap_actions()

        def on_failure(error):
            session = self._transmission_swap_sessions.get(token)
            recovery_pending = bool(
                session is not None and session.phase == "recovery")
            retry_verification = bool(
                session is not None and session.phase in {
                    "awaiting_cycle", "rollback_awaiting_cycle"})
            if token in self._transmission_swap_journal_ids:
                self._mark_transmission_journal_failed(
                    self._transmission_swap_journal_ids[token], error, self._log)
            if recovery_pending:
                self._transmission_swap_token = token
                self._transmission_swap_phase = "blocked"
                self.transmission_swap_details.setPlainText(
                    "The DME transmission-record write did not complete. No success "
                    "or rollback is assumed.\n\n"
                    f"{error}\n\nKeep ignition ON and use Recover Interrupted "
                    "Conversion. The tool will read the record before deciding what "
                    "must be written."
                )
                self._refresh_transmission_recovery_quarantine()
            elif retry_verification:
                self._transmission_swap_token = token
                self._transmission_swap_phase = "awaiting_cycle"
                for widget in (
                        self.lbl_transmission_swap_cycle,
                        self.chk_transmission_swap_cycle,
                        self.btn_transmission_swap_verify):
                    widget.setVisible(True)
                self.transmission_swap_details.setPlainText(
                    "The written conversion has not passed final verification. "
                    "Correct the reported connection/module issue, then verify again.\n\n"
                    f"{error}"
                )
            else:
                self._transmission_swap_token = None
                self._transmission_swap_phase = "blocked"
                self._transmission_swap_journal_ids.pop(token, None)
                self.transmission_swap_details.setPlainText(
                    "Conversion did not complete. No success is assumed.\n\n"
                    f"{error}\n\nRun the compatibility check again before retrying."
                )
            self._update_transmission_swap_actions()
            QMessageBox.critical(
                self, ui_language.tr("Transmission Conversion Failed"), ui_language.operator_message(error)
            )

        self._run_state_changing_task(
            task,
            on_success=on_success,
            on_failure=on_failure,
            transmission_recovery=verify,
        )

    def _update_transmission_swap_status(self):
        if not hasattr(self, "lbl_transmission_swap_status"):
            return
        family = self._ecu_program_variant or self._ecu_variant or ui_language.tr("Unavailable")
        transmission = ui_language.tr("Unavailable")
        label = getattr(self, "_info_labels", {}).get("Transmission Mode")
        if label is not None and label.text() not in ("", "—"):
            transmission = ui_language.tr(label.text())
        if self._ds2 is None:
            egs = "Connect and scan"
        elif hasattr(self, "cb_diag_module") and self.cb_diag_module.findData("egs") >= 0:
            egs = "Responded (compatibility not identified)"
        else:
            egs = "Not observed in the current scan"
        connection = (
            "Normal K-Line ready"
            if self._ds2 is not None
            else "Normal K-Line required"
        )
        connection = ui_language.tr(connection)
        if self._transmission_recovery_quarantine_error:
            connection += " — " + ui_language.tr("recovery records need attention")
        elif self._transmission_recovery_quarantine_id:
            connection += " — " + ui_language.tr("interrupted conversion recovery required")
        ui_language.bind(self.lbl_transmission_swap_status, "text", 'Connection: {0}    |    Engine computer: {1}\nEngine-reported transmission mode: {2}    |    Automatic-transmission computer: {3}', connection, family, transmission, ui_language.tr(egs))
        self._update_transmission_swap_actions()

    def _apply_coding_filter(self, *_args):
        if not hasattr(self, "_coding_rows"):
            return
        advanced = self.chk_coding_advanced.isChecked()
        query = self.txt_coding_search.text().strip().casefold()
        state = self._module_coding_state
        for key, (row, setting) in self._coding_rows.items():
            searchable = " ".join((
                setting.label, setting.description, ui_language.tr(setting.label), ui_language.tr(setting.description), setting.reference, key,
            )).casefold()
            row.setVisible(
                (setting.level == "basic" or advanced)
                and (not query or query in searchable)
            )
            for widget, prop, separator in (
                (self._coding_notes[key], "text", "  ·  "),
                (self._coding_controls[key], "toolTip", "\n"),
            ):
                if advanced:
                    reference = ui_language.tr("Reference: {0}", setting.reference)
                    getattr(widget, "setText" if prop == "text" else "setToolTip")(
                        ui_language.tr(setting.description) + separator + reference
                    )
                else:
                    ui_language.bind(widget, prop, setting.description)
        if state is not None:
            reference = (
                f" Reference: {state.profile.key}." if advanced else ""
            )
            custom = sum(
                value is None for value in state.decoded_values.values()
            )
            preserved = (
                f" {custom} custom setting{'s' if custom != 1 else ''} will be "
                "left unchanged."
                if custom else ""
            )
            if state.recovery_original is not None:
                ui_language.bind(self.lbl_module_coding, "text", "A cluster coding write was interrupted. Restore the saved original settings.")
                return
            ui_language.bind(self.lbl_module_coding, "text", '{0} settings were read from an exact built-in profile.{1}{2}', state.profile.name, reference, preserved)

    def _selected_coding_target(self):
        if not hasattr(self, "cb_coding_module"):
            return None
        return TARGET_BY_KEY.get(self.cb_coding_module.currentData())

    def _on_coding_chassis_changed(self, *_args):
        if not hasattr(self, "cb_coding_module"):
            return
        self._reset_module_coding()
        self.cb_coding_module.blockSignals(True)
        self.cb_coding_module.clear()
        for target in targets_for_chassis(self.cb_coding_chassis.currentText()):
            suffix = " — ADS/L-line required" if not target.available else ""
            self.cb_coding_module.addItem(target.name + suffix, target.key)
            if target.unavailable_reason:
                self.cb_coding_module.setItemData(
                    self.cb_coding_module.count() - 1,
                    target.unavailable_reason,
                    Qt.ToolTipRole,
                )
        self.cb_coding_module.blockSignals(False)
        self._on_coding_target_changed()

    def _on_coding_target_changed(self, *_args):
        self._reset_module_coding()
        target = self._selected_coding_target()
        if target is None:
            ui_language.bind(self.lbl_module_coding, "text", "No built-in coding modules are available.")
        elif not target.available:
            ui_language.bind(self.lbl_module_coding, "text", target.unavailable_reason)
        elif self._ds2 is None:
            ui_language.bind(self.lbl_module_coding, "text", 'Connect in normal K-Line mode, then read {0}.', target.name)
        elif not self._connection_echo:
            ui_language.bind(self.lbl_module_coding, "text", "Module coding requires normal K-Line mode. Direct Tap reaches "
                "the Engine ECU only.")
        else:
            ui_language.bind(self.lbl_module_coding, "text", 'Ready to read {0}.', target.name)
        self._update_coding_actions()

    @staticmethod
    def _coding_value_label(setting, value):
        if value is None:
            return "Custom value"
        if type(value) is bool and setting.toggle:
            value = setting.toggle[0 if value else 1]
        choice = next(
            (item for item in setting.choices if item.value == value), None
        )
        if choice is not None:
            return choice.label
        return "On" if value is True else "Off" if value is False else str(value)

    def _show_module_coding_state(self, state: ModuleCodingState):
        self._reset_module_coding()
        self._module_coding_state = state
        values = state.decoded_values
        for setting in state.profile.settings:
            row = QWidget()
            row_lay = QVBoxLayout(row)
            row_lay.setContentsMargins(0, 0, 0, 4)
            row_lay.setSpacing(4)
            current = values[setting.key]
            if setting.toggle and type(current) is bool:
                control = ui_language.caption(WrapCheckBox(setting.label))
                control.setChecked(current)
                row_lay.addWidget(control)
            else:
                label = ui_language.caption(QLabel(setting.label))
                label.setWordWrap(True)
                row_lay.addWidget(label)
                control = ConfigComboBox()
                if current is None:
                    ui_language.choice(control, "Custom value — leave unchanged", None)
                for choice in setting.choices:
                    ui_language.choice(control, choice.label, choice.value)
                if current is not None:
                    control.setCurrentIndex(control.findData(current))
                row_lay.addWidget(control)
            ui_language.bind(control, "toolTip", setting.description)
            note = ui_language.caption(QLabel(setting.description))
            note.setWordWrap(True)
            inset = (control.style().pixelMetric(control.style().PM_IndicatorWidth) + 8
                     if isinstance(control, QCheckBox) else 0)
            note.setStyleSheet(f"color:#aaa; padding:0 0 4px {inset}px;")
            row_lay.addWidget(note)
            self._coding_settings_layout.addWidget(row)
            self._coding_controls[setting.key] = control
            self._coding_rows[setting.key] = (row, setting)
            self._coding_notes[setting.key] = note
        self._apply_coding_filter()
        self._update_coding_actions()

    def _update_coding_actions(self):
        if not hasattr(self, "btn_read_module_coding"):
            return
        target = self._selected_coding_target()
        available = bool(
            self._ds2 is not None and self._connection_echo and not self._task_busy
            and not self._actuator_cleanup_pending
            and not self._ms42_ms43_link_unavailable()
            and target is not None and target.available
        )
        self.cb_coding_chassis.setEnabled(not self._task_busy)
        self.cb_coding_module.setEnabled(not self._task_busy)
        self.btn_read_module_coding.setEnabled(available)
        state = self._module_coding_state
        editable = bool(
            available and state is not None and state.profile.target == target.key
        )
        recovering = state is not None and state.recovery_original is not None
        ui_language.bind(self.btn_write_module_coding, "text",
                         "Restore original coding" if recovering else "Write Changes")
        self.btn_write_module_coding.setEnabled(editable)
        for control in self._coding_controls.values():
            control.setEnabled(editable and not recovering)
        if self._ds2 is not None and not self._connection_echo:
            ui_language.bind(self.lbl_module_coding, "text", "Module coding requires normal K-Line mode. Direct Tap reaches "
                "the Engine ECU only.")
        self._update_transmission_swap_status()
        self._apply_transmission_recovery_quarantine()

    def _on_read_module_coding(self):
        target = self._selected_coding_target()
        if target is None:
            return
        if not target.available:
            ui_language.bind(self.lbl_module_coding, "text", target.unavailable_reason)
            QMessageBox.warning(
                self, ui_language.tr("Additional Hardware Required"), ui_language.tr(target.unavailable_reason)
            )
            return
        if not self._ds2 or not self._connection_echo:
            self._update_coding_actions()
            return
        target_key = target.key

        def task(log_fn, progress_fn):
            log_fn(OperatorText('Reading {0} settings…', target.name))
            return read_module_coding(self._diagnostic_link(), target_key)

        def on_success(state):
            self._show_module_coding_state(state)
            self._log(OperatorText('{0} settings read with {1}.', target.name, state.profile.key), "ok")

        def on_failure(error):
            self._reset_module_coding()
            self.lbl_module_coding.setText(str(error))
            QMessageBox.critical(self, ui_language.tr("Settings Read Failed"), ui_language.operator_message(error))

        self._reset_module_coding()
        ui_language.bind(self.lbl_module_coding, "text", 'Reading {0} settings…', target.name)
        self._run_task(task, on_success=on_success, on_failure=on_failure)

    def _on_write_module_coding(self):
        state = self._module_coding_state
        if not self._ds2 or state is None:
            return
        requested = {}
        for setting in state.profile.settings:
            control = self._coding_controls[setting.key]
            value = (
                control.isChecked() if isinstance(control, QCheckBox)
                else control.currentData()
            )
            if value is not None:
                requested[setting.key] = value
        changes = []
        current = state.decoded_values
        for setting in state.profile.settings:
            if setting.key in requested and requested[setting.key] != current[setting.key]:
                changes.append(
                    f"• {ui_language.tr(setting.label)}: "
                    f"{ui_language.tr(self._coding_value_label(setting, current[setting.key]))} → "
                    f"{ui_language.tr(self._coding_value_label(setting, requested[setting.key]))}"
                )
        recovering = state.recovery_original is not None
        requested = {key: value for key, value in requested.items() if value != current[key]}
        if recovering:
            requested = {}
            changes = ["Restore the cluster coding saved before the interrupted write."]
        if not changes:
            QMessageBox.information(self, ui_language.tr("Vehicle Coding"), ui_language.tr("No settings changed."))
            return
        voltage_notice = self._prewrite_battery_notice()
        title = "Restore original coding?" if recovering else f"Write {state.profile.name} Settings?"
        answer = QMessageBox.question(
            self, ui_language.tr(title),
            ui_language.tr((f"Reference: {state.profile.key}\n\n"
             if self.chk_coding_advanced.isChecked() else "") + "\n".join(changes)
            + f"\n\n{CODING_EXPERIMENTAL_NOTICE}\n\n{voltage_notice}\n\n"
            + ("Keep ignition ON and engine OFF until the original coding is verified." if recovering
               else "Keep ignition ON and engine OFF. Write these settings?")),
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            return

        def task(log_fn, progress_fn):
            log_fn("Restoring original cluster coding…" if recovering else
                   f"Writing {len(changes)} {state.profile.name} setting change(s)…")
            return write_module_coding(
                self._diagnostic_link(), state.profile.target, state.profile.key,
                state.raw_data, requested, restore_original=recovering,
            )

        def on_success(updated):
            self._show_module_coding_state(updated)
            result = "Original coding restored" if recovering else f"{state.profile.name} settings written"
            self._log(OperatorText('{0} and verified by exact readback.', result), "ok")
            QMessageBox.information(
                self, ui_language.tr("Vehicle Coding Complete"),
                ui_language.tr('{0} and verified. Cycle the ignition before testing the settings.', result)
            )

        def on_failure(error):
            self._reset_module_coding()
            ui_language.bind(self.lbl_module_coding, "text", 'Write status is not trusted: {0}. Read the module again.', error)
            QMessageBox.critical(self, ui_language.tr("Vehicle Coding Failed"), ui_language.operator_message(error))

        self._run_state_changing_task(
            task, on_success=on_success, on_failure=on_failure)

    def _reset_diag_scan(self, connected: bool):
        self.cb_diag_module.blockSignals(True)
        self.cb_diag_module.clear()
        ui_language.choice(self.cb_diag_module, "Engine ECU", "dme")
        self.cb_diag_module.blockSignals(False)
        ui_language.bind(self.lbl_diag_scan, "text",
            "Ready to scan vehicle modules."
            if connected else "Connect, then scan the vehicle.")
        self._on_diag_module_changed()
        self._update_transmission_swap_status()

    def _selected_diag_key(self):
        return self.cb_diag_module.currentData() or "dme"

    def _selected_fault_profile_key(self):
        return self.cb_diag_profile.currentData()

    def _update_diag_actions(self):
        connected = (self._ds2 is not None and not self._task_busy
                     and not self._actuator_cleanup_pending
                     and not self._ms42_ms43_link_unavailable())
        module_key = self._selected_diag_key()
        engine = module_key == "dme"
        self.cb_diag_profile.setVisible(not engine)
        self.lbl_diag_profile.setVisible(not engine)
        profile = PROFILE_BY_FAULT_KEY.get(self._selected_fault_profile_key())
        supported = engine or (profile is not None and self._connection_echo)
        scan_available = connected and self._connection_echo
        self.btn_scan_modules.setEnabled(scan_available)
        self.cb_diag_module.setEnabled(connected)
        self.cb_diag_profile.setEnabled(
            connected and not engine and self._connection_echo
            and any(p.module_key == module_key for p in FAULT_PROFILES))
        self.btn_read_dtc.setEnabled(connected and supported)
        self.btn_clear_dtc.setEnabled(connected and supported)
        self.btn_export_dtc.setEnabled(connected and supported)
        if connected and not self._connection_echo:
            ui_language.bind(self.lbl_diag_scan, "text", "Vehicle module scan requires normal K-Line mode. Direct Tap reaches "
                "the Engine ECU only.")
        if engine:
            ui_language.bind(self.lbl_diag_module, "text", "Engine ECU fault memory is decoded below. Module addresses and raw "
                "identification remain technical references only.")
        elif module_key == "abs" and profile is None:
            ui_language.bind(self.lbl_diag_module, "text", "Choose the exact fitted brake system before reading or clearing faults. "
                "The supported fault-memory layouts are not interchangeable.")
        elif module_key == "egs" and profile is None:
            ui_language.bind(self.lbl_diag_module, "text", "Choose the exact fitted transmission before reading or clearing faults.")
        elif profile is not None:
            ui_language.bind(self.lbl_diag_module, "text", 'Faults will use the embedded {0} profile. Raw records remain available as technical references.', profile.name)
        else:
            ui_language.bind(self.lbl_diag_module, "text", "This module responded to identification. Its fault format and text "
                "table are not embedded yet, so fault reading and clearing stay unavailable.")
        self.lbl_diag_module.setVisible(not engine)
        self._apply_transmission_recovery_quarantine()

    def _on_diag_module_changed(self, _index=None):
        module_key = self._selected_diag_key()
        profiles = [p for p in FAULT_PROFILES if p.module_key == module_key]
        self.cb_diag_profile.blockSignals(True)
        self.cb_diag_profile.clear()
        if module_key == "dme":
            family = self._ds2.family if self._is_ms42_ms43() else "MS41"
            ui_language.choice(self.cb_diag_profile,
                               OperatorText("{0} {1}", family, OperatorText("Engine ECU")), "dme")
        else:
            if module_key == "abs":
                ui_language.choice(self.cb_diag_profile, "Choose fitted brake system…", None)
            elif module_key == "egs":
                ui_language.choice(self.cb_diag_profile, "Choose fitted transmission…", None)
            for profile in profiles:
                ui_language.choice(self.cb_diag_profile, profile.name, profile.key)
            if not profiles:
                ui_language.choice(self.cb_diag_profile, "Not available", None)
        self.cb_diag_profile.blockSignals(False)
        self._on_diag_profile_changed()

    def _on_diag_profile_changed(self, _index=None):
        self._dtcs = []
        self._fault_memories = {}
        if hasattr(self, "cb_dtc_memory"):
            self.cb_dtc_memory.setEnabled(False)
            self.cb_dtc_memory.setCurrentIndex(0)
        if hasattr(self, "dtc_table"):
            self._populate_dtc_table([])
            self.dtc_detail.clear()
            ui_language.bind(self.lbl_dtc_count, "text", "No data")
            self.lbl_dtc_count.setStyleSheet("color:#aaa; padding:4px;")
        if hasattr(self, "btn_read_dtc"):
            self._update_diag_actions()

    def _on_scan_modules(self):
        if not self._ds2 or not self._connection_echo:
            return

        def task(log_fn, progress_fn):
            log_fn("Scanning supported vehicle modules…")
            results = scan_modules(self._diagnostic_link())
            for result in results:
                level = "ok" if result.responded else "warn"
                log_fn(OperatorText('{0}: {1}', result.profile.name, result.status_text), level)
            return results

        def on_success(results):
            responsive = [result for result in results if result.responded]
            missing = [
                result.profile.name for result in results
                if result.error == "No response"
            ]
            errors = [
                result.profile.name for result in results
                if result.error and result.error != "No response"
            ]

            self.cb_diag_module.blockSignals(True)
            self.cb_diag_module.clear()
            for result in results:
                if result.responded or result.profile.key == "dme":
                    ui_language.choice(self.cb_diag_module,
                                       result.profile.name, result.profile.key)
                    index = self.cb_diag_module.count() - 1
                    raw = result.response.hex(" ").upper() or "No response"
                    self.cb_diag_module.setItemData(
                        index,
                        f"Address 0x{result.profile.address:02X}\n"
                        f"{result.status_text}\nRaw identification: {raw}",
                        Qt.ToolTipRole,
                    )
            self.cb_diag_module.blockSignals(False)

            parts = [
                f"Responded: {len(responsive)} of {len(MODULE_PROFILES)}."
            ]
            if missing:
                parts.append("No response: " + ", ".join(missing) + ".")
            if errors:
                parts.append("Communication error: " + ", ".join(errors) + ".")
            parts.append(
                "Other body, lighting, airbag, and cluster profiles need additional "
                "transport or module-specific support."
            )
            parts.append(
                "Cabin OBD may expose only powertrain modules; use the BMW 20-pin "
                "diagnostic path when applicable."
            )
            self.lbl_diag_scan.setText(" ".join(parts))
            self._on_diag_module_changed()
            self._update_transmission_swap_status()
            self._log(
                OperatorText('Vehicle module scan complete: {0} response(s).', len(responsive)), "ok")

        self._run_task(task, on_success=on_success)

    def _on_read_dtc(self):
        if self._is_ms42_ms43() and self._selected_diag_key() == "dme":
            return self._ms42_ms43_read_faults()
        if not self._ds2:
            return
        engine = self._selected_diag_key() == "dme"
        profile_key = self._selected_fault_profile_key()
        profile = PROFILE_BY_FAULT_KEY.get(profile_key)
        if not engine and profile is None:
            return

        def task(log_fn, progress_fn):
            if engine:
                log_fn("Reading stored and shadow Engine ECU fault memory…")
                memory = read_ms41_fault_memory(
                    self._ds2, self._ecu_program_variant or self._ecu_variant)
                return {"stored": list(memory.stored), "shadow": list(memory.shadow)}
            else:
                log_fn(OperatorText('Requesting {0} faults…', profile.name))
                faults = read_module_faults(self._diagnostic_link(), profile_key)
            log_fn(OperatorText('Decoded {0} fault(s)', len(faults)))
            return {"stored": faults}

        def on_success(memories):
            self._display_fault_memories(memories)
            self._log("Fault-memory read complete.", "ok")

        def on_failure(_error):
            ui_language.bind(self.lbl_dtc_count, "text", "Read failed — see log")
            self.lbl_dtc_count.setStyleSheet("color:#f47171; padding:4px;")

        self._dtcs = []
        self._fault_memories = {}
        self.cb_dtc_memory.setEnabled(False)
        self._populate_dtc_table([])
        self.dtc_detail.clear()
        ui_language.bind(self.lbl_dtc_count, "text", "Reading…")
        self.lbl_dtc_count.setStyleSheet("color:#aaa; padding:4px;")
        if self._run_task(task, on_success=on_success, on_failure=on_failure) is False:
            ui_language.bind(self.lbl_dtc_count, "text", "Read not started — see log")

    def _display_fault_memories(self, memories):
        self._fault_memories = memories
        selected = "shadow" if not memories.get("stored") and memories.get("shadow") else "stored"
        with QSignalBlocker(self.cb_dtc_memory):
            self.cb_dtc_memory.setEnabled("shadow" in memories)
            self.cb_dtc_memory.setCurrentIndex(self.cb_dtc_memory.findData(selected))
        self._show_dtc_memory()

    def _show_dtc_memory(self, _index=None):
        memory = self.cb_dtc_memory.currentData() or "stored"
        self._dtcs = self._fault_memories.get(memory, [])
        self._populate_dtc_table(self._dtcs)
        self.dtc_detail.clear()
        if self._dtcs:
            self.dtc_table.selectRow(0)
        active = sum(fault.is_active for fault in self._dtcs)
        if "shadow" in self._fault_memories and not self._is_ms42_ms43():
            ui_language.bind(self.lbl_dtc_count, "text", "{0} stored and {1} shadow, {2} active in this view",
                             len(self._fault_memories["stored"]), len(self._fault_memories["shadow"]), active)
            warning = any(self._fault_memories.values())
        else:
            ui_language.bind(self.lbl_dtc_count, "text", '{0} {1} fault(s), {2} active', len(self._dtcs), memory, active)
            warning = bool(self._dtcs)
        self.lbl_dtc_count.setStyleSheet(
            "color:#e8c46a; padding:4px;" if warning else "color:#5f5; padding:4px;")

    def _on_clear_dtc(self):
        if self._is_ms42_ms43() and self._selected_diag_key() == "dme":
            return self._ms42_ms43_read_faults(clear=True)
        if not self._ds2:
            return
        engine = self._selected_diag_key() == "dme"
        profile_key = self._selected_fault_profile_key()
        profile = PROFILE_BY_FAULT_KEY.get(profile_key)
        if not engine and profile is None:
            return
        target = "Engine ECU" if engine else profile.name
        if engine:
            title = ui_language.tr("Clear Engine Faults")
            prompt = ui_language.tr("Clear stored and shadow engine faults and read back both memories?")
            prompt += "\n\n" + self._ms41_shutdown_guidance()
        else:
            title = ui_language.tr('Confirm Clear {0} Faults', target)
            prompt = ui_language.tr('This will erase all stored faults from {0}.\n\nProceed?', target)
        ans = QMessageBox.question(
            self, title, prompt,
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No,
        )
        if ans != QMessageBox.Yes:
            return

        def task(log_fn, progress_fn):
            log_fn(OperatorText('Clearing {0} faults…', target))
            if engine:
                self._ds2.clear_dtc()
                self._remember_ms41_clear(v4_covered=True)
                try:
                    memory = read_ms41_fault_memory(
                        self._ds2, self._ecu_program_variant or self._ecu_variant)
                    return {"stored": list(memory.stored), "shadow": list(memory.shadow)}, None
                except Exception as error:
                    return None, str(error)
            else:
                clear_module_faults(self._diagnostic_link(), profile_key)
            return None, None

        def on_success(result):
            memories, error = result
            self._display_fault_memories(memories or {})
            if memories is not None:
                message = OperatorText("Clear accepted. Immediate read found {0} stored and {1} shadow.",
                                       len(memories["stored"]), len(memories["shadow"]))
            elif error is not None:
                message = OperatorText("Clear accepted. The confirmation read failed. {0}", error)
            else:
                message = "Clear accepted — read again to confirm"
            if engine:
                message = OperatorText("{0}\n{1}", message, OperatorText(self._MS41_SHUTDOWN_GUIDANCE))
            warning = not memories or any(memories.values())
            ui_language.bind(self.lbl_dtc_count, "text", message)
            self.lbl_dtc_count.setStyleSheet("color:#e8c46a; padding:4px;" if warning
                                            else "color:#5f5; padding:4px;")
            self._log(message, "warn" if warning else "ok")

        def on_failure(error):
            self._display_fault_memories({})
            ui_language.bind(self.lbl_dtc_count, "text", "Fault Clear Failed")
            self.lbl_dtc_count.setStyleSheet("color:#f47171; padding:4px;")
            QMessageBox.critical(self, ui_language.tr("Fault Clear Failed"), ui_language.operator_message(error))

        self._run_state_changing_task(task, on_success=on_success, on_failure=on_failure if engine else None)

    def _on_export_dtc(self):
        if self._is_ms42_ms43() and self._selected_diag_key() == "dme":
            return self._ms42_ms43_export_faults()
        memories = getattr(self, "_fault_memories", {})
        if not self._dtcs and not memories:
            QMessageBox.information(self, ui_language.tr("No Data"), ui_language.tr("Read DTCs first."))
            return
        path, _ = QFileDialog.getSaveFileName(
            self, ui_language.tr("Export DTCs"), "dtc_report.txt", ui_language.file_filters("Text Files (*.txt);;All Files (*)")
        )
        if not path:
            return
        text = "\n\n".join(
            f"{ui_language.tr(name.upper() + ' FAULT MEMORY')}\n{format_dtc_table(records, ui_language.tr)}"
            for name, records in memories.items()) if memories else format_dtc_table(self._dtcs, ui_language.tr)
        try:
            Path(path).write_text(text, encoding="utf-8")
        except OSError as error:
            QMessageBox.warning(self, ui_language.tr("Report Not Saved"), ui_language.operator_message(error))
            return
        self._log(OperatorText('DTC report saved → {0}', path), "ok")

    @staticmethod
    def _dtc_display_status(dtc):
        if isinstance(dtc, ModuleFault):
            text = ui_language.tr(dtc.state_text or ("Current" if dtc.current else "Stored"))
            if dtc.frequency is not None:
                text += " " + ui_language.tr("· frequency {0}", dtc.frequency)
            return text
        return ui_language.operator_message(dtc.status_text)

    def _populate_dtc_table(self, dtcs: list):
        self.dtc_table.setRowCount(0)
        for dtc in dtcs:
            row = self.dtc_table.rowCount()
            self.dtc_table.insertRow(row)

            items = [
                dtc.code_hex,
                dtc.sae_code,
                dtc.system,
                dtc.status_text,
                dtc.description,
            ]
            for col, text in enumerate(items):
                display = (self._dtc_display_status(dtc) if col == 3 else
                           ui_language.operator_message(text) if col >= 2 else text)
                item = QTableWidgetItem(display)
                item.setTextAlignment(Qt.AlignVCenter | Qt.AlignLeft)

                # Colour the status cell by status
                if col == 3:
                    for keyword, colour in STATUS_COLOURS.items():
                        if keyword in text:
                            item.setForeground(QBrush(colour))
                            break

                # Colour the system cell
                if col == 2:
                    colour = SYSTEM_COLOURS.get(dtc.system)
                    if colour:
                        item.setForeground(QBrush(QColor(colour)))

                # Highlight active faults in red on BMW code
                if col == 0 and dtc.is_active:
                    item.setForeground(QBrush(QColor("#f47171")))

                self.dtc_table.setItem(row, col, item)

        self.dtc_table.resizeRowsToContents()

    def _on_dtc_selected(self):
        if self._is_ms42_ms43() and self._selected_diag_key() == "dme":
            return self._ms42_ms43_fault_detail()
        rows = self.dtc_table.selectedItems()
        if not rows:
            self.dtc_detail.clear()
            return
        row = self.dtc_table.currentRow()
        if row < 0 or row >= len(self._dtcs):
            self.dtc_detail.clear()
            return
        d = self._dtcs[row]

        def kv(label, value, val_color="#e0e0e0"):
            return (
                f'<tr>'
                f'<td style="color:#aaa; padding:1px 10px 1px 0; white-space:nowrap;">{escape(ui_language.tr(label))}</td>'
                f'<td style="color:{val_color}; padding:1px 0;">{value}</td>'
                f'</tr>'
            )

        def flag(yes, yes_label="Yes", no_label="No"):
            return (f'<span style="color:#5f5;">{ui_language.tr(yes_label)}</span>' if yes
                    else f'<span style="color:#aaa;">{ui_language.tr(no_label)}</span>')

        if isinstance(d, DS2DTCRecord):
            active_color = "#f47171" if d.is_active else "#5f5"
            reason_row = (
                kv("Self-Test Reason", f'<b>{d.self_test_reason}</b>')
                if d.self_test_reason is not None else ""
            )
            rows_html = (
                '<tr><td colspan="2" style="color:#d4d4d4; padding:0 0 4px;"><b>' + ui_language.tr("Freeze Frame") + '</b></td></tr>'
                + ("".join(kv(value.label, f"{value.value:g} {value.unit}")
                           for value in d.freeze_frame)
                   if d.freeze_frame else kv("Snapshot", ui_language.tr("No decoded snapshot available for this fault.")))
                + '<tr><td colspan="2" style="color:#d4d4d4; padding:8px 0 4px;"><b>' + ui_language.tr("Fault Details") + '</b></td></tr>'
                + kv("DS2 Code", f'<b style="color:#7ec8e3;">{d.code}</b>  <span style="color:#aaa;">({d.sae_code})</span>')
                + kv("System", escape(ui_language.tr(d.system)), "#c8a85f")
                + kv("Status", f'{escape(self._dtc_display_status(d))}  <span style="color:#aaa;">raw=0x{d.status_raw:02X}</span>')
                + kv("Active", flag(d.is_active), active_color)
                + kv("Memory", ui_language.tr(d.memory.title()))
                + (kv("Debounce counter", d.debounce_counter) if d.debounce_counter is not None else "")
                + (kv("Frequency", d.frequency) if d.frequency is not None else "")
                + (kv("Occurred hours ago", f"{d.occurred_hours_ago:g}")
                   if d.occurred_hours_ago is not None else "")
                + (kv("Operating hours", f"{d.operating_hours:g}")
                   if d.operating_hours is not None else "")
                + (kv("Conditions", "<br>".join(escape(ui_language.tr(q)) for q in d.qualifiers)) if d.qualifiers else "")
                + reason_row
                + kv("Raw", f'<span style="color:#aaa;">{d.raw_record.hex(" ").upper()}</span>')
                + kv("Description", f'<b>{escape(ui_language.operator_message(d.description))}</b>')
            )
        elif isinstance(d, ModuleFault):
            active_color = "#f47171" if d.is_active else "#5f5"
            conditions = "<br>".join(escape(ui_language.operator_message(text)) for text in d.conditions) or ui_language.tr("No recorded conditions")
            rows_html = (
                kv("Fault Code", f'<b style="color:#7ec8e3;">{d.code_hex}</b>')
                + kv("System", escape(ui_language.tr(d.system)), "#c8a85f")
                + kv("Status", f'{escape(self._dtc_display_status(d))}  <span style="color:#aaa;">raw=0x{d.status:02X}</span>')
                + kv("Current", flag(d.is_active), active_color)
                + (kv("Frequency", d.frequency) if d.frequency is not None else "")
                + (kv("Module Fault Count", d.reported_total)
                   if d.reported_total is not None else "")
                + (kv("Vehicle Speed", f"{d.speed_kmh:g} km/h") if d.speed_kmh is not None else "")
                + kv("Conditions", conditions)
                + (kv("Unknown Status Bits", f"0x{d.unknown_status_bits:02X}") if d.unknown_status_bits else "")
                + (kv("Raw environment / detail", d.environment_raw.hex(" ").upper()) if d.environment_raw else "")
                + kv("Raw", f'<span style="color:#aaa;">{d.raw_record.hex(" ").upper()}</span>')
                + kv("Description", f'<b>{escape(ui_language.operator_message(d.description))}</b>')
            )
        else:
            active_color = "#f47171" if d.is_active else "#5f5"
            rows_html = (
                kv("BMW Code", f'<b style="color:#7ec8e3;">{d.code_hex}</b>')
                + kv("SAE Code", d.sae_code, "#aaa")
                + kv("System", escape(ui_language.tr(d.system)), "#c8a85f")
                + kv("Status", f'{escape(self._dtc_display_status(d))}  <span style="color:#aaa;">raw=0x{d.status:02X}</span>')
                + kv("Flags",
                     ui_language.tr('Active: {0} &nbsp;&nbsp; Confirmed: {1} &nbsp;&nbsp; Pending: {2}',
                                    flag(d.is_active), flag(d.is_confirmed), flag(d.is_pending)))
                + kv("Description", f'<b>{escape(ui_language.operator_message(d.description))}</b>')
            )

        html = (
            '<html><body style="'
            'background:#1a1a1a; color:#d4d4d4; margin:0; padding:0;">'
            f'<table style="border-spacing:0; padding:2px;">{rows_html}</table>'
            '</body></html>'
        )
        self.dtc_detail.setHtml(html)

    # -------------------------------------------------------------------
    # Shared task runner
    # -------------------------------------------------------------------

    def _ds2_read(self, which: str, progress_fn, log_fn):
        """Read 'full' or 'tune' over DS2 (9600)."""
        fn = self._ds2.read_full if which == "full" else self._ds2.read_partial
        data = fn(progress_cb=progress_fn, log_fn=log_fn)
        self._transfer_rate_observed.emit(int(self._ds2.baud), "DS2 read")
        return data

    def _ds2_write(self, which: str, image_bytes, progress_fn, log_fn, *, verify_write=False):
        """Run the shared slow writer and preserve its exact post-erase context."""
        if self._active_write_recovery()[1] is not None:
            raise RuntimeError("Resolve the retained flash recovery before another write.")
        self._require_previous_write_cycle(log_fn)
        ds2 = self._ds2
        fn = ds2.write_full if which == "full" else ds2.write_partial
        try:
            fn(image_bytes, progress_cb=progress_fn, log_fn=log_fn)
            if verify_write:
                self._ds2_verify_after_write(which, bytes(image_bytes), log_fn, progress_fn)
            self._transfer_rate_observed.emit(int(ds2.baud), "DS2 write")
        except Exception as error:
            recovery = (
                error.recovery if isinstance(error, LegacyWriteRecoveryRequired)
                else getattr(ds2, "write_recovery", None)
            )
            if recovery is not None and (
                isinstance(error, LegacyWriteRecoveryRequired) or recovery.completed
            ):
                recovery.verify_write = bool(verify_write)
                if not isinstance(error, LegacyWriteRecoveryRequired):
                    recovery.error = error
                self._native_write_recovery = recovery
                self._ds2 = None
                if not isinstance(error, LegacyWriteRecoveryRequired):
                    raise LegacyWriteRecoveryRequired(recovery) from error
            raise

    def _require_previous_write_cycle(self, log_fn) -> None:
        """Prove a requested post-write power cycle before another stock write.

        A successful write can leave E658=2 even after the partial-write path
        has returned to normal DS2 at 9600.  Reusing that authorization for a
        brand-new operation is unsafe: live testing reached programming and
        then failed in the next finalizer.  This guard runs before ownership is
        handed to either native-fast or conventional DS2 write code.
        """
        if not self._post_write_cycle_pending:
            return
        if self._ds2 is None:
            raise StockWriteNotStarted(
                "A previous write still requires ignition OFF for at least 10 seconds, "
                "then ON. Reconnect after that cycle before starting another write."
            )
        try:
            state_raw = self._ds2.read_mem(AUTHORIZATION_STATE_ADDRESS, 1)
        except Exception as error:
            raise StockWriteNotStarted(
                "Could not confirm that the required post-write ignition cycle completed. "
                "Turn ignition OFF for at least 10 seconds, turn it ON, reconnect, and retry. "
                "Nothing was erased by this attempt."
            ) from error
        if len(state_raw) != 1:
            raise StockWriteNotStarted(
                "Post-write authorization check returned an invalid response. Nothing was "
                "erased; complete the OFF / 10 seconds / ON cycle and reconnect."
            )
        state = state_raw[0]
        if state != 0:
            raise StockWriteNotStarted(
                "The previous write authorization is still active "
                f"(E658={state}). Nothing was erased by this attempt. Turn ignition OFF, "
                "wait at least 10 seconds, turn ignition ON, then retry."
            )
        self._post_write_cycle_pending = False
        log_fn("Required post-write ignition cycle confirmed (E658=0).", "ok")

    def _read_image_auto(self, which: str, log_fn, progress_fn, *, route=None, entry_mode=None):
        """Use Soft-BSL, otherwise native fast DS2, otherwise normal DS2."""
        if self._is_ms42_ms43():
            read = self._ds2.read_full if which == "full" else self._ds2.read_tune
            with self._ds2.transfer(force_slow=self.chk_force_slow_ds2.isChecked()):
                return read(progress_cb=progress_fn, log_fn=log_fn)
        route = route or self._auto_transfer_route()
        if route == "softbsl":
            entry_mode = entry_mode or self._softbsl_entry_mode()
            if entry_mode == "retained":
                log_fn(
                    "Retained CalGuard/Soft-BSL recovery read; COM stays open.",
                    "ok",
                )
                return softbsl_service.read_boot_recovery(
                    self._softbsl_boot_session,
                    which,
                    progress_fn,
                    log_fn,
                )
            label = (
                "Direct Soft-BSL 0x5A recovery read"
                if entry_mode == "direct" else
                "Direct Soft-BSL 0x5A CalGuard recovery read (auto)"
                if self._calguard_recovery_available() else
                "Fast (Soft-BSL) read — RAM agent, high baud (auto)"
            )
            log_fn(label + ".", "ok")
            fam = self._fast_chip_family()
            return self._run_via_softbsl(
                lambda port, pf, lf: softbsl_service.read_image(port, which, "high", pf, lf,
                                                                chip_family=fam,
                                                                entry_mode=entry_mode),
                log_fn, progress_fn, entry_mode=entry_mode)
        if route == "native_ds2":
            log_fn(
                OperatorText('Fast native DS2 read — direct 9600 → {0}, normal DS2 fallback.', transfer_rates.get_high_baud()),
                "ok",
            )
            return self._native_fast_read_with_fallback(which, log_fn, progress_fn)
        log_fn(OperatorText('Reading {0} over DS2 (9600)…', 'full 256 KB ROM' if which == 'full' else '24 KB tune'))
        return self._ds2_read(which, progress_fn, log_fn)

    def _write_tune_auto(
        self,
        image_bytes,
        log_fn,
        progress_fn,
        *,
        verify_write,
        route=None,
        entry_mode=None,
        coding_family=None,
    ):
        """Write a tune through the same automatic route as the Flash tab."""
        family = coding_family or self._live_coding_family()
        prepared = MS41ECU.graft_coding_family(bytes(image_bytes), family)
        if prepared != bytes(image_bytes):
            log_fn(
                OperatorText('Calibration coding family normalized to live boot family {0}.', family.decode('ascii')),
                "warn",
            )
            prepared, details = correct_checksums(
                prepared, correct_program=False
            )
            for detail in details:
                log_fn(detail)
        image_bytes = bytes(prepared)
        route = route or self._auto_transfer_route()
        if route == "softbsl":
            entry_mode = entry_mode or self._softbsl_entry_mode()
            if entry_mode == "retained":
                log_fn(
                    "Retained CalGuard/Soft-BSL recovery tune write; no route fallback.",
                    "ok",
                )
                self._run_retained_softbsl_write(
                    lambda session: softbsl_service.write_tune_boot_recovery(
                        session,
                        bytes(image_bytes),
                        log_fn,
                        progress_cb=progress_fn,
                        do_verify=verify_write,
                    )
                )
                if not verify_write:
                    log_fn(VERIFY_OFF_MESSAGE, "warn")
                return
            label = (
                "Direct Soft-BSL 0x5A recovery write"
                if entry_mode == "direct" else
                "Direct Soft-BSL 0x5A CalGuard recovery write (auto)"
                if self._calguard_recovery_available() else
                "Fast (Soft-BSL) write — RAM agent, high baud (auto)"
            )
            log_fn(label + ".", "ok")
            fam = self._fast_chip_family()
            self._run_via_softbsl(
                lambda port, pf, lf: softbsl_service.write_tune(
                    port, bytes(image_bytes), lf, baud="high",
                    progress_cb=pf, do_verify=verify_write, chip_family=fam,
                    entry_mode=entry_mode),
                log_fn, progress_fn, entry_mode=entry_mode)
            if not verify_write:
                log_fn(VERIFY_OFF_MESSAGE, "warn")
        elif route == "native_ds2":
            self._native_fast_write_with_fallback(
                "tune",
                bytes(image_bytes),
                self._fast_chip_family(),
                log_fn,
                progress_fn,
                verify_write=verify_write,
            )
        else:
            self._ds2_write(
                "tune", bytes(image_bytes), progress_fn, log_fn, verify_write=verify_write)

    def _run_retained_softbsl_write(self, operation):
        """Run one write on the connected recovery agent and transfer failures safely."""
        session = self._softbsl_boot_session
        if session is None or not session.is_open:
            raise RuntimeError("The retained CalGuard recovery session is not open.")
        try:
            result = operation(session)
        except softbsl_service.SoftBSLWriteRecoveryRequired as error:
            self._softbsl_write_recovery = error.recovery
            self._softbsl_boot_session = None
            raise
        except Exception:
            if not session.is_open:
                self._softbsl_boot_session = None
            raise
        self._softbsl_boot_session = None
        return result

    def _prepare_softbsl_recovery_failure(self, error):
        """Keep a completed capture without accepting an unconfirmed ECU recovery."""
        details = [str(error)]
        original = error.__cause__ or error.__context__
        if original is not None:
            details.append(f"Original operation error: {original}")
        data = error.read_data
        unsaved = None
        if data and len(data) in (
                MS41ECU.FULL_ROM_SIZE, MS41ECU.TUNE_SIZE,
                identity.BOOT_DATA_SIZE, identity.IDENTITY_SECTOR_SIZE,
                identity.TOP_IDENTITY_SECTOR_SIZE):
            stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S_%f")
            name = f"ms41_softbsl_read_{len(data)}bytes_{stamp}.bin"
            try:
                entry = self._backup_mgr.add_data(
                    data, name,
                    source="Soft-BSL read (recovery unconfirmed)",
                    notes="Complete capture; the return to E740=0 was not confirmed.",
                    ecu_id=self._ecu_id or "", vin=self._ecu_vin or "")
            except Exception as save_error:
                details.append(f"Bins archive failed:\n{save_error}")
                unsaved = (data, name, save_error)
            else:
                details.append(f"The completed read was saved to Bins:\n{entry.path}")
                try:
                    self._refresh_backup_table()
                except Exception as refresh_error:
                    details.append(f"Bins refresh failed:\n{refresh_error}")
        details.append(
            "Turn ignition OFF, wait at least 10 seconds, then ON. Reconnect and "
            "confirm normal ECU communication before retrying.")
        self._disconnect(keep_session_log=True)
        if unsaved:
            path = self._save_unarchived_read(*unsaved)
            if path:
                details.append(f"The completed read was saved to:\n{path}")
        error.args = ("\n\n".join(details),)

    def _run_task(self, task_fn, on_success=None, on_failure=None):
        if self._task_busy:
            return False
        if (getattr(self, "_actuator_cleanup_pending", False)
                and not self._actuator_retrying_stop):
            ui_language.bind(self.lbl_actuator_result, "text", "Retry Stop before starting another ECU operation.")
            return False
        # A live-data poller owns the same DS2 link from a background thread.
        # Stop and join it before any ECU task so authorization recovery can
        # provide a genuinely silent bus interval and no request races a port
        # handoff or baud transition.
        if self._poller is not None:
            self._on_live_stop()
        if not self._on_roughness_stop():
            QMessageBox.warning(
                self, ui_language.tr("Roughness Session Still Active"),
                ui_language.tr("Wait for roughness cleanup to finish. If Stop is unconfirmed, "
                "select Retry Stop in Diagnostics → Roughness."))
            return False
        self._task_busy = True
        self._update_footer_status()
        self._set_all_buttons_enabled(False)
        self.progress_bar.setVisible(True)
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)

        connect_attempt = getattr(self, "_connect_attempt", None)
        worker = self._worker = (
            _ConnectWorker(task_fn) if connect_attempt is not None else WorkerThread(task_fn))
        if connect_attempt is not None:
            connect_attempt.worker = worker
            worker.cleanup_signal.connect(
                lambda error: self._finish_connect_cleanup(connect_attempt, error))

        def current():
            return (not getattr(self, "_closing", False) and self._worker is worker
                    and (connect_attempt is None or self._connect_attempt is connect_attempt))

        worker.log_signal.connect(lambda message, level: self._log(message, level) if current() else None)
        worker.progress_signal.connect(lambda done, total, label: self._on_progress(done, total, label) if current() else None)
        if connect_attempt is None and self._is_ms42_ms43():
            ecu = self._ds2
            def task_with_rate(log_fn, progress_fn):
                previous = getattr(ecu, "transfer_rate_cb", None)
                ecu.transfer_rate_cb = worker.rate_signal.emit
                try:
                    return task_fn(log_fn=log_fn, progress_fn=progress_fn)
                finally:
                    ecu.transfer_rate_cb = previous
            worker.task_fn = task_with_rate
            worker.rate_signal.connect(lambda baud, source: self._ms42_ms43_show_transfer_rate(
                baud, source) if current() and self._ds2 is ecu else None)

        def _done(success, result):
            if not current():
                if connect_attempt is not None and self._connect_pending is connect_attempt:
                    (on_success if success else on_failure)(result)
                return
            self._task_busy = False
            self.progress_bar.setVisible(False)
            self.progress_label.setText("")
            try:
                # Completion callbacks may release a Soft-BSL port handoff and reopen DS2.
                # Run them BEFORE deriving final button state; otherwise `_ds2 is None` at
                # the old restore point and every ECU tab remains falsely disconnected.
                if success:
                    if on_success:
                        on_success(result)
                    elif isinstance(result, str):
                        self._log(result, "ok")
                else:
                    if (isinstance(result, softbsl_service.SoftBSLRecoveryStateError)
                            and on_failure not in (self._bottom_recovery_failed, self._on_softbsl_crossbank_failure)
                            and getattr(self._softbsl_write_recovery, "expected_bank", None) != "B"
                            and getattr(self._softbsl_write_recovery, "operation", None) != "cross_bank"):
                        self._prepare_softbsl_recovery_failure(result)
                    if isinstance(result, MS41WriteNotStarted):
                        self._log(OperatorText('Write not started: {0}', result), "warn")
                    elif on_failure == self._on_softbsl_crossbank_failure:
                        # This callback presents an actionable message and expandable details.
                        self._log(OperatorText('ERROR: {0}', result), "debug")
                    else:
                        self._log(OperatorText('ERROR: {0}', result), "error")
                    if on_failure:
                        on_failure(result)
                    elif getattr(result, "programming_completed", False):
                        QMessageBox.warning(self, ui_language.tr("Programming Completed — Follow-up Failed"), ui_language.tr(str(result)))
                    else:
                        QMessageBox.critical(self, ui_language.tr("Operation Failed"), ui_language.tr(str(result)))
            finally:
                if self._worker is worker and not getattr(self, "_closing", False):
                    self._set_all_buttons_enabled(not self._task_busy)

        worker.done_signal.connect(_done)
        if connect_attempt is not None:
            ui_language.bind(self.btn_connect, "text", "Cancel")
            self.btn_connect.setEnabled(True)
        worker.start()
        return True

    def _on_progress(self, done: int, total: int, label: str):
        if (getattr(self, "_actuator_stop_event", None) is not None
                or getattr(self, "_actuator_cleanup_pending", False)):
            ui_language.bind(self.lbl_actuator_result, "text", label)
        if total == 0:
            # Finalization, baud return, and reconnect are active protocol
            # phases, but they do not transfer another byte range.  Preserve
            # the completed bar and keep the current work visible by label.
            if self.progress_bar.value() == 0:
                self.progress_bar.setRange(0, 0)
            ui_language.bind(self.progress_label, "text", label)
            return
        if total > 0:
            self.progress_bar.setRange(0, 100)
            self.progress_bar.setValue(int(done * 100 / total))
            if done == 0 and total == 1:
                # Native-fast phase transitions are status-only updates.  They
                # deliberately reset the completed base-read bar without
                # pretending that authorization or erase settling are bytes.
                ui_language.bind(self.progress_label, "text", label)
            else:
                ui_language.bind(self.progress_label, "text", '{0}  {1}/{2} KB', label, done // 1024, total // 1024)

    # -------------------------------------------------------------------
    # Logging
    # -------------------------------------------------------------------

    def _log(self, msg: str, level: str = "info"):
        text = str(msg)
        level = str(level).lower()
        # DEBUG is the machine-facing tier: retain it for beta reports while
        # keeping the compact operator log focused on actionable information.
        if self._log_file:
            ts = datetime.datetime.now().strftime("%H:%M:%S")
            try:
                self._log_file.write(f"[{ts}] [{level.upper():5s}] {text}\n")
                self._log_file.flush()
            except Exception:
                pass
        if level == "debug":
            return
        message = msg if isinstance(msg, str) else text
        self._operator_history.append((message, level))
        self.log_view.append(self._operator_log_html(message, level))
        self.log_view.moveCursor(QTextCursor.End)

    def _clear_operator_log(self):
        self._operator_history.clear()
        self.log_view.clear()

    @staticmethod
    def _operator_log_html(msg, level):
        colours = {
            "info":  "#d4d4d4",
            "ok":    "#6adf6a",
            "warn":  "#e8c46a",
            "error": "#f47171",
        }
        colour  = colours.get(level, "#d4d4d4")
        escaped = escape(ui_language.operator_message(msg), quote=False)
        return f'<span style="color:{colour};">{escaped}</span>'

    def _start_session_log(self):
        if self._log_file:
            self._end_session_log()
        ts       = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        path     = os.path.join(LOG_DIR, f"session_{ts}.txt")
        try:
            os.makedirs(LOG_DIR, exist_ok=True)
            self._log_file = open(path, "w", encoding="utf-8")
            header = (
                f"BimmerStein ECU Tool — Session log\n"
                f"Started : {datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n"
                f"Build   : {self._build_info_summary}\n"
                f"DEBUG entries are retained here but hidden from the in-app log window.\n"
                f"{'=' * 60}\n\n"
            )
            self._log_file.write(header)
            self._log_file.flush()
        except Exception:
            self._log_file = None

    def _end_session_log(self):
        if self._log_file:
            try:
                self._log_file.write(
                    f"\n{'=' * 60}\n"
                    f"Session ended : {datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n"
                )
                self._log_file.close()
            except Exception:
                pass
            self._log_file = None

    # -------------------------------------------------------------------
    # Button state management
    # -------------------------------------------------------------------

    def _set_ecu_buttons_enabled(self, enabled: bool):
        ecu_btns = [
            self.btn_read_full, self.btn_read_tune,
            self.btn_write_full, self.btn_write_tune,
            self.btn_scan_modules, self.btn_read_dtc,
            self.btn_clear_dtc, self.btn_export_dtc,
            self.btn_read_module_coding, self.btn_write_module_coding,
            self.btn_transmission_swap_check,
            self.btn_transmission_swap_recover,
            self.btn_transmission_swap_convert,
            self.btn_transmission_swap_verify,
            self.btn_info, self.btn_reset_adapt,
            self.btn_read_adaptations,
            self.btn_id_read_flash_ecu, self.btn_id_read_ecu,
            self.btn_softbsl_install,
        ]
        for btn in ecu_btns:
            btn.setEnabled(enabled)
        self.cb_diag_module.setEnabled(enabled)
        self.cb_diag_profile.setEnabled(enabled)
        if not enabled:
            if hasattr(self, "btn_id_vin_apply"):
                self.btn_id_vin_apply.setEnabled(False)
            if hasattr(self, "btn_ews_send"):
                self.btn_ews_send.setEnabled(False)
            if hasattr(self, "btn_virginize"):
                self.btn_virginize.setEnabled(False)
        self._set_live_buttons_enabled(enabled)
        self._set_roughness_buttons_enabled()
        self._set_backup_buttons_enabled(enabled)
        # Config-tab buttons depend on file/ECU mode + connection, not `enabled`
        # alone (file editing works offline), so recompute from current state.
        self._update_config_buttons()
        self._update_softbsl_crossbank_button()
        self._update_eeprom_buttons()

    def _set_all_buttons_enabled(self, enabled: bool):
        enabled = enabled and not self._actuator_cleanup_pending
        if enabled and not self._task_busy and self._ds2 is None:
            for recovery in (self._softbsl_write_recovery, self._softbsl_install_recovery, self._native_write_recovery):
                if recovery is not None and not recovery.is_open:
                    self._log("Recovery transport closed. Flash status remains unconfirmed.", "warn")
                    if getattr(recovery, "expected_bank", None) == "B":
                        self._log("Select Golden TOP before restarting.", "warn")
                    elif getattr(recovery, "operation", None) == "cross_bank":
                        self._log("Return the bank switch to LOWER before restarting.", "warn")
                    self._forget_flash_recovery(recovery)
                    return
        if enabled:
            self._refresh_transmission_recovery_quarantine()
        for button in (
                self.rb_recovery_auto, self.chk_force_slow_ds2,
                self.chk_force_softbsl, self.rb_recovery_boot):
            button.setEnabled(enabled)
        if enabled and self._calguard_boot_session_active():
            self._set_calguard_boot_buttons_enabled()
        elif enabled and self._ds2 is not None:
            self._set_ds2_buttons_enabled()          # DS2 connected: enable ECU ops
        else:
            self._set_ecu_buttons_enabled(False)     # disconnected: disable ECU ops
        for w in [self.btn_check_file, self.btn_fix_file, self.btn_connect]:
            w.setEnabled(enabled)
        # Direct Tap controls transport construction (echo suppression) and cannot be changed
        # on an already-open DS2 session. Keep the selected value, but lock it with the port.
        connection_editable = (
            enabled
            and self._ds2 is None
            and not self._calguard_boot_session_active()
        )
        self.cb_port.setEnabled(connection_editable)
        self.chk_direct_tap.setEnabled(connection_editable)
        if self._calguard_boot_session_active():
            for button in (
                    self.rb_recovery_auto, self.chk_force_slow_ds2,
                    self.chk_force_softbsl, self.rb_recovery_boot):
                button.setEnabled(False)
        self._set_bsl_controls_enabled(enabled and self._connect_pending is None)
        self._update_softbsl_crossbank_button()
        self._update_patch_buttons()
        self._update_transfer_mode()
        _recovery_kind, active_recovery = self._active_write_recovery()
        recovery_active = active_recovery is not None
        retry_supported = bool(
            recovery_active and getattr(active_recovery, "retry_supported", True))
        cycle_allowed = bool(
            recovery_active and getattr(active_recovery, "power_cycle_required", False))
        recovery_available = enabled and (retry_supported or cycle_allowed)
        ui_language.bind(self.btn_native_recovery, "text",
            "Retry Flash Recovery" if retry_supported else "Confirm Ignition Cycle")
        ui_language.bind(self.btn_native_recovery, "toolTip",
            "Continue the retained session. Keep ignition ON and the adapter connected."
            if retry_supported else
            "Release the old session after confirming ignition OFF for 10 seconds, then ON.")
        self.btn_native_recovery.setVisible(recovery_available)
        self.btn_native_recovery.setEnabled(recovery_available)
        self.btn_end_recovery.setVisible(recovery_active)
        self.btn_end_recovery.setEnabled(enabled and recovery_active)
        if recovery_active and recovery_available:
            width = max(self.btn_native_recovery.sizeHint().width(), self.btn_end_recovery.sizeHint().width())
            self.btn_native_recovery.setMinimumWidth(width)
            self.btn_end_recovery.setMinimumWidth(width)
        else:
            self.btn_native_recovery.setMinimumWidth(0)
            self.btn_end_recovery.setMinimumWidth(0)
        if recovery_active:
            self.btn_connect.setEnabled(False)
            self.cb_port.setEnabled(False)
            self.chk_direct_tap.setEnabled(False)
        eeprom_recovery = self._pending_eeprom_recovery()
        if eeprom_recovery is not None:
            self.btn_connect.setEnabled(False)
            self.cb_port.setEnabled(False)
            self.chk_direct_tap.setEnabled(False)
        self._update_eeprom_buttons()
        self._update_diag_actions()
        self._update_coding_actions()
        transmission_phase = getattr(
            self, "_transmission_swap_phase", "idle")
        if transmission_phase in {"awaiting_cycle", "recovery"}:
            self._update_transmission_swap_actions()
            reconnect_needed = (
                transmission_phase == "awaiting_cycle" and self._ds2 is None)
            if reconnect_needed:
                self.btn_connect.setEnabled(True)
                self.cb_port.setEnabled(True)
                self.chk_direct_tap.setEnabled(True)
        if self._is_ms42_ms43():
            if enabled:
                self._ms42_ms43_controls()
            else:
                self.btn_virginize.setEnabled(False)
            pending = self._ms42_ms43_interrupted()
            ui_language.bind(self.btn_native_recovery, "text", self._ms42_ms43_retry_label())
            self.btn_native_recovery.setVisible(pending)
            self.btn_native_recovery.setEnabled(
                enabled and pending and getattr(
                    self._ds2, "can_retry_write", not getattr(self._ds2, "baud_uncertain", False)))
            if pending:
                ui_language.bind(self.btn_native_recovery, "toolTip", "Continue the interrupted operation with the same ECU powered and connected.")
        self._apply_transmission_recovery_quarantine()
        if self._connect_pending is not None:
            active = self._connect_attempt is not None
            ui_language.bind(self.btn_connect, "text", "Cancel" if active else "Closing connection")
            self.btn_connect.setEnabled(active)
            self.cb_port.setEnabled(False)
            self.chk_direct_tap.setEnabled(False)
        self._set_actuator_buttons_enabled()
        if self._actuator_cleanup_pending and not self._task_busy:
            self.btn_connect.setEnabled(True)

    def _confirm_close_drafts(self):
        pending = []
        if self._has_patch_changes():
            pending.append(ui_language.tr("Patches"))
        if (self._config_data is not None and self._config_selection() !=
                getattr(self, "_saved_config_selection", self._config_selection())):
            pending.append(ui_language.tr("ECU Config"))
        if self._eeprom_modified or self._ms42_ms43_storage_dirty:
            pending.append(ui_language.tr("EEPROM"))
        return not pending or QMessageBox.question(
            self, ui_language.tr("Discard unsaved changes?"),
            ui_language.tr("Closing will discard unsaved changes in: {0}.\n\nClose anyway?", ", ".join(pending)),
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No) == QMessageBox.Yes

    def closeEvent(self, event):
        if (self._actuator_stop_event is not None
                or (self._actuator_cleanup_pending and self._task_busy)):
            self._actuator_close_pending = True
            self._on_stop_actuator()
            event.ignore()
            return
        if not self._confirm_close_drafts():
            event.ignore()
            return
        # Don't silently close over a running read/write/flash — a half-written flash can need
        # re-flashing to recover. Let the user abort the close instead.
        eeprom_recovery = self._pending_eeprom_recovery()
        eeprom_owned = self._port_owner.owner == "eeprom"
        recovery_kind, recovery = self._active_write_recovery()
        pending = self._connect_pending
        if (pending is not None and recovery is None and eeprom_recovery is None
                and not eeprom_owned
                and (self._worker is pending.worker or not self._task_busy)):
            self._cancel_connect()
            self._closing = True
            self._end_session_log()
            # Ordinary Connect has made no ECU mutation. Its daemon retains the
            # provisional handle; never close it from this GUI thread or free its port.
            super().closeEvent(event)
            return
        if getattr(self, "_task_busy", False):
            if (
                self._eeprom_task_busy
                or eeprom_owned
                or eeprom_recovery is not None
            ):
                QMessageBox.warning(
                    self,
                    ui_language.tr("EEPROM Operation In Progress"),
                    ui_language.tr("An EEPROM operation still owns hardware. Wait for it or for "
                    "retained-session recovery to return before closing."),
                )
                event.ignore()
                return
            if recovery is not None:
                QMessageBox.warning(
                    self,
                    ui_language.tr("Flash Recovery In Progress"),
                    ui_language.tr('The {0} recovery retry is still running. Wait for it to return before retrying again or abandoning the retained session.', recovery_kind),
                )
                event.ignore()
                return
            if QMessageBox.warning(
                    self, ui_language.tr("Operation In Progress"),
                    ui_language.tr("A read / write / flash is still running. Closing now can interrupt it and leave "
                    "the ECU in an intermediate state (a half-written flash may need re-flashing).\n\n"
                    "Close anyway?"),
                    QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
                event.ignore()
                return
        if eeprom_recovery is not None:
            recovery_instruction = (
                "The EEPROM commit is still unresolved and the RAM-agent session "
                "is being retained.\n\nIf ignition is still ON, choose Cancel and use "
                "Resolve Pending Write."
                if eeprom_recovery.is_open else
                "The previous EEPROM recovery cleanup did not finish. Retry it only "
                "after confirming the ECU remains powered OFF."
            )
            answer = QMessageBox.warning(
                self,
                ui_language.tr("EEPROM Recovery Active"),
                ui_language.tr('{0}\n\nChoose Close only after confirming the ECU has been powered OFF continuously for at least 10 seconds. This only abandons the live session; it does not clear E740=1 or resolve the EEPROM contents. Reconnect through installed Soft-BSL and read the EEPROM before normal ECU use.', recovery_instruction),
                QMessageBox.Close | QMessageBox.Cancel,
                QMessageBox.Cancel,
            )
            if answer != QMessageBox.Close:
                event.ignore()
                return
            try:
                eeprom_recovery.close_after_confirmed_power_cycle()
            except Exception as error:
                self._log(
                    OperatorText('Retained EEPROM session cleanup failed: {0}', error), "error")
                QMessageBox.critical(
                    self,
                    ui_language.tr("EEPROM Recovery Cleanup Failed"),
                    ui_language.tr('{0}\n\nThe application will remain open and retain the recovery/audit state. Correct the adapter or storage problem, then close again to retry cleanup.', error),
                )
                self._update_eeprom_buttons()
                event.ignore()
                return
            self._eeprom_write_recovery = None
            self._port_owner.release("eeprom")
            self._log(
                "Abandoned the retained EEPROM session after explicit power-off "
                "confirmation; E740/EEPROM state still requires a fresh Soft-BSL read.",
                "warn",
            )
        if recovery is not None:
            retry_instruction = (
                "If ignition is still ON, do not close the application; use Retry Flash "
                "Recovery first."
                if getattr(recovery, "retry_supported", True)
                else (
                "Same-session replay is unavailable because the retained ECU handler "
                "is no longer qualified. Close only when you are ready to abandon it "
                "and perform the recovery ignition cycle."
                if getattr(recovery, "power_cycle_required", False)
                else
                "Same-session replay is unavailable while the flash result remains "
                "unknown. Keep ECU power on, export a Support Bundle, and contact "
                "support before any ignition cycle; do not close merely to dismiss "
                "the warning."
                )
            )
            if getattr(recovery, "operation", None) == "cross_bank":
                retry_instruction = ui_language.tr(
                    "Keep the switch on UPPER for retry. Return to LOWER only when prompted after verification."
                    if recovery.retry_supported else
                    "Use End recovery on the Flash tab. Return the bank switch to LOWER before restarting.")
            answer = QMessageBox.warning(
                self,
                ui_language.tr("Flash Recovery Active"),
                ui_language.tr('A post-erase {0} flash recovery session is still active.\n\n{1}\n\nIf you have already turned ignition OFF for at least 10 seconds, recovered the ECU by another method, or otherwise know the retained session is no longer usable, choose Close to abandon it and exit.', recovery_kind, retry_instruction),
                QMessageBox.Close | QMessageBox.Cancel,
                QMessageBox.Cancel,
            )
            if answer != QMessageBox.Close:
                event.ignore()
                return
            try:
                recovery.close_after_confirmed_power_cycle()
            except Exception as error:
                self._log(
                    OperatorText('Retained {0} session close reported: {1}', recovery_kind, error),
                    "warn",
                )
            for attribute in (
                "_softbsl_install_recovery",
                "_softbsl_write_recovery",
                "_native_write_recovery",
            ):
                if getattr(self, attribute, None) is recovery:
                    setattr(self, attribute, None)
            for owner in ("native_fast_ds2", "softbsl"):
                try:
                    self._port_owner.release(owner)
                except Exception:
                    pass
            self.btn_native_recovery.setVisible(False)
            self.btn_native_recovery.setEnabled(False)
            self._log(
                OperatorText('Abandoned the retained {0} session after explicit close confirmation.', recovery_kind),
                "warn",
            )
        self._on_live_stop()
        if self._disconnect() is False:
            event.ignore()
            return
        # Defensively release the soft-BSL owner too: a Fast op normally releases it in its own finally,
        # but a mid-flight close might not have reached that, which would leave the port marked busy.
        try:
            self._port_owner.release("softbsl")
        except Exception:
            pass
        try:
            self._port_owner.release("eeprom")
        except Exception:
            pass
        self._end_session_log()
        self._closing = True
        super().closeEvent(event)

    # -------------------------------------------------------------------
    # Helpers
    # -------------------------------------------------------------------

    def _op_btn(self, label: str, colour: str, slot) -> QPushButton:
        btn = ui_language.caption(QPushButton(label))
        btn.setMinimumHeight(max(34, btn.fontMetrics().lineSpacing() + 12))
        btn.setStyleSheet(
            f"QPushButton {{ background:{colour}; color:white; border-radius:4px; "
            f"font-weight:bold; padding:4px 10px; }}"
            f"QPushButton:hover {{ background:{colour}cc; }}"
            f"QPushButton:disabled {{ background:#333; color:#888; }}"
        )
        btn.clicked.connect(slot)
        return btn


def run_gui() -> int:
    app = QApplication(sys.argv)
    configure_application(app)
    ui_language.load_preference()
    guard = app_updates.RunningGuard() if getattr(sys, "frozen", False) and os.name == "nt" else None
    if guard and guard.installing():
        QMessageBox.warning(None, ui_language.tr("Software updates"),
                            ui_language.tr("Wait for the installer to finish."))
        return 1
    install_exception_handler()
    try:
        window = MS41FlashGUI()
    except BackupIndexError as error:
        QMessageBox.critical(None, ui_language.tr("Backup Catalogue Error"), ui_language.operator_message(error))
        return 1
    window.show_fitted()
    result = app.exec_()
    service = window._updates
    if service:
        service.cancel.set()
    if guard:
        guard.close()
    if service and service.handoff:
        path, package = service.handoff
        try:
            app_updates.launch(path, package, service.build, install_root())
            service.settings.setValue(service.prefix+"pending", package.release)
            service.settings.sync()
        except (OSError, ValueError):
            QMessageBox.warning(None, ui_language.tr("Software updates"),
                                ui_language.tr("The installer could not start. Reopen the app and check again."))
            return 1
    return result


if __name__ == "__main__":
    raise SystemExit(run_gui())
