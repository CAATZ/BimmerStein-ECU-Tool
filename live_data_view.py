"""Native Qt live and saved-log views; acquisition stays in live_data.py."""

import gui_language as ui_language
from bisect import bisect_left
import math
from pathlib import Path

from PyQt5.QtCore import QEvent, Qt, QRectF, QPointF, QSize, pyqtSignal
from PyQt5.QtGui import QColor, QPainter, QPainterPath, QPen
from PyQt5.QtWidgets import (
    QAbstractItemView, QCheckBox, QDialog, QHeaderView, QLabel,
    QLineEdit, QListWidget, QListWidgetItem, QMessageBox, QPushButton,
    QScrollArea, QSizePolicy, QSlider, QSplitter, QTabWidget, QTableWidget, QTableWidgetItem,
    QVBoxLayout, QWidget,
)

from gui_controls import (AdaptiveDialogActions, DataPageLayout, ResponsiveRow,
                          fit_window_to_screen, monospace_font)
from live_log import display_specs, parse_log as parse_log, parse_log_stream, sample_value, selected_log_definition
from live_instruments import LiveInstruments
from live_statistics import BoxSummary, box_summary


COLORS = ("#70c7ec", "#efbd65", "#93d58e", "#da9aea", "#f68b8b", "#75d8cb")
MAX_LIVE_SAMPLES = 5_000


class _LiveStatusLabel(QLabel):
    """Keep capture status on one line without losing its full text."""

    def __init__(self):
        super().__init__()
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.setTextFormat(Qt.PlainText)
        ui_language.bind(self, "accessibleName", "Live Data capture status")
        ui_language.bind(self, "text", "Not polling")

    def setText(self, text):
        text = ui_language.operator_message(text)
        super().setText(text)
        self.setToolTip(
            text + "\n" + ui_language.tr("Live history keeps 5,000 samples; CSV retains every recorded sample."))
        self.setAccessibleDescription(text)

    def sizeHint(self):
        return QSize(0, self.fontMetrics().height())

    def minimumSizeHint(self):
        return self.sizeHint()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.TextAntialiasing)
        painter.setPen(self.palette().windowText().color())
        painter.drawText(
            self.contentsRect(), Qt.AlignLeft | Qt.AlignVCenter,
            self.fontMetrics().elidedText(
                " ".join(self.text().splitlines()), Qt.ElideRight, self.contentsRect().width()))


def nearest_sample(times, timestamp):
    if not times:
        return 0
    index = bisect_left(times, timestamp)
    if index == len(times) or (index and timestamp - times[index - 1] <= times[index] - timestamp):
        index -= 1
    return index


def plot_segments(times, values, start, stop, width):
    """Bound paint work by pixels while preserving peaks and missing-data gaps."""
    step = max(1, math.ceil((stop - start) / max(1, width)))
    segment = []
    bucket = []
    def flush():
        if bucket:
            indices = sorted({bucket[0], bucket[-1],
                              min(bucket, key=values.__getitem__),
                              max(bucket, key=values.__getitem__)})
            segment.extend((times[i], values[i]) for i in indices)
            bucket.clear()
    for index in range(start, stop):
        if values[index] is None:
            flush()
            if segment:
                yield segment
                segment = []
        else:
            bucket.append(index)
            if len(bucket) >= step:
                flush()
    flush()
    if segment:
        yield segment


class _HistoryPlot(QWidget):
    def __init__(self, view):
        super().__init__()
        self.view = view
        self.setMinimumHeight(260)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)
        ui_language.bind(self, "accessibleName", "Live Data history graph")
        ui_language.bind(self, "toolTip", "Wheel: zoom time. Drag: sample cursor. Shift-drag: pan time.")
        self._drag = None

    def row_height(self):
        return max(120, self.fontMetrics().lineSpacing() * 5 + 16)

    def plot_margins(self):
        metrics = self.fontMetrics()
        return metrics.horizontalAdvance("-0.000e+000") + 8, 12

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QEvent.FontChange:
            self.setMinimumHeight(max(260, len(self.view.selected_channels()) * self.row_height()))

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setRenderHint(QPainter.TextAntialiasing)
        painter.fillRect(self.rect(), QColor("#1e1e1e"))
        view = self.view
        names = view.selected_channels()
        if not view.times or not names:
            painter.setPen(self.palette().windowText().color())
            reasons = "\n".join(f"{name}: {view.unavailable_reasons[name]}"
                                for name in names if name in view.unavailable_reasons)
            alignment = Qt.AlignLeft | Qt.AlignTop if reasons else Qt.AlignCenter
            painter.drawText(self.rect().adjusted(8, 8, -8, -8), alignment | Qt.TextWordWrap,
                             reasons or ui_language.tr("Select channels to graph" if view.times else "No samples yet"))
            return
        left, right = view.time_range()
        start = max(0, bisect_left(view.times, left) - 1)
        stop = min(len(view.times), bisect_left(view.times, right) + 1)
        line = self.fontMetrics().lineSpacing()
        left_margin, right_margin = self.plot_margins()
        chart_width = max(1, self.width() - left_margin - right_margin)
        row_height = max(self.row_height(), self.height() // len(names))
        dirty = QRectF(event.rect())
        for order, name in enumerate(names):
            top = order * row_height
            if not dirty.intersects(QRectF(0, top, self.width(), row_height)):
                continue
            if name in view.unavailable_reasons:
                painter.setPen(self.palette().windowText().color())
                painter.drawText(QRectF(8, top + 4, self.width() - 16, row_height - 8),
                                 Qt.AlignLeft | Qt.AlignVCenter | Qt.TextWordWrap,
                                 f"{name}\n{view.unavailable_reasons[name]}")
                continue
            series = view.series[name]
            color = QColor(COLORS[view.channel_colors[name] % len(COLORS)])
            rect = QRectF(left_margin, top + line + 12, chart_width, row_height - line * 2 - 24)
            numeric = [v for v in series["values"][start:stop] if v is not None]
            low, high = (min(numeric), max(numeric)) if numeric else (0, 1)
            margin = (high - low) * .05 if high > low else max(1, abs(low) * .05)
            low, high = low - margin, high + margin
            painter.setPen(QColor("#444444"))
            painter.drawRect(rect)
            painter.drawLine(QPointF(rect.left(), rect.center().y()),
                             QPointF(rect.right(), rect.center().y()))
            painter.setPen(self.palette().windowText().color())
            heading = f"{name}  {view.sample_text(name)} {series['unit']}"
            painter.drawText(QRectF(8, top + 4, self.width() - 16, line),
                             Qt.AlignLeft, self.fontMetrics().elidedText(heading, Qt.ElideRight, self.width() - 16))
            painter.drawText(QRectF(0, rect.top(), left_margin - 8, line), Qt.AlignRight, f"{high:.4g}")
            painter.drawText(QRectF(0, rect.bottom() - line, left_margin - 8, line), Qt.AlignRight, f"{low:.4g}")
            time_width = max(self.fontMetrics().horizontalAdvance(f"{value:.2f} s") for value in (left, right)) + 8
            painter.drawText(QRectF(rect.left(), rect.bottom() + 3, time_width, line),
                             Qt.AlignLeft, f"{left:.2f} s")
            painter.drawText(QRectF(rect.right() - time_width, rect.bottom() + 3, time_width, line),
                             Qt.AlignRight, f"{right:.2f} s")
            painter.save()
            painter.setClipRect(rect)
            painter.setPen(QPen(color, 1.5))
            for segment in plot_segments(view.times, series["values"], start, stop, int(chart_width)):
                path = QPainterPath()
                for index, (timestamp, value) in enumerate(segment):
                    point = QPointF(rect.left() + (timestamp - left) / (right - left) * rect.width(),
                                    rect.bottom() - (value - low) / (high - low) * rect.height())
                    if index == 0:
                        path.moveTo(point)
                    else:
                        path.lineTo(point)
                if len(segment) == 1:
                    painter.drawEllipse(point, 2, 2)
                else:
                    painter.drawPath(path)
            cursor_time = view.times[view.cursor]
            x = rect.left() + (cursor_time - left) / (right - left) * rect.width()
            painter.setPen(QPen(QColor("#eeeeee"), 1, Qt.DashLine))
            painter.drawLine(QPointF(x, rect.top()), QPointF(x, rect.bottom()))
            painter.restore()

    def _time_at(self, x):
        left, right = self.view.time_range()
        left_margin, right_margin = self.plot_margins()
        fraction = max(0., min(1., (x - left_margin) / max(1, self.width() - left_margin - right_margin)))
        return left + fraction * (right - left)

    def wheelEvent(self, event):
        if not self.view.times:
            return
        self.view.zoom(.75 if event.angleDelta().y() > 0 else 1.333,
                       self._time_at(event.pos().x()))
        event.accept()

    def mousePressEvent(self, event):
        if event.button() != Qt.LeftButton or not self.view.times:
            return
        self._drag = (event.pos().x(), self.view.time_range())
        self.view.follow.setChecked(False)
        if not event.modifiers() & Qt.ShiftModifier:
            self.view.set_cursor(nearest_sample(self.view.times, self._time_at(event.pos().x())))

    def mouseMoveEvent(self, event):
        if self._drag is None:
            return
        if event.modifiers() & Qt.ShiftModifier:
            x, (left, right) = self._drag
            offset = (x - event.pos().x()) * (right - left) / max(1, self.width() - sum(self.plot_margins()))
            self.view.set_time_range(left + offset, right + offset)
        else:
            self.view.set_cursor(nearest_sample(self.view.times, self._time_at(event.pos().x())))

    def mouseReleaseEvent(self, event):
        self._drag = None

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Left, Qt.Key_Right):
            self.view.follow.setChecked(False)
            self.view.set_cursor(self.view.cursor + (1 if event.key() == Qt.Key_Right else -1))
        else:
            super().keyPressEvent(event)


class LiveDataView(QWidget):
    """Display exact poll cycles or a validated CSV with the same controls."""
    selection_changed = pyqtSignal()
    presentation_changed = pyqtSignal(str, str)

    def __init__(self, parent=None, *, definition_path=None, live=True, splitter=None):
        super().__init__(parent)
        self.definition_path = definition_path
        self.channel_ids = {}
        self.family = None
        self.live = live
        self.times = []
        self.series = {}
        self.channel_colors = {}
        self.unavailable_reasons = {}
        self.specs = {}
        self.cursor = 0
        self._range = None
        self.dropped = 0
        self.presentations = {}
        self._numeric_channels = set()
        self._text_channels = set()
        self._extrema = {}
        self._sample_base = 0
        self._stats_start = 0
        self._card_cache = {}
        self._window_cache = {}
        self._bounds_cache = {}
        layout = DataPageLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)
        toolbar = ResponsiveRow()
        self.follow = ui_language.caption(QCheckBox("Follow latest", self))
        self.follow.setChecked(live)
        self.follow.setVisible(live)
        self.follow.toggled.connect(self._follow_changed)
        toolbar.addWidget(self.follow)
        time_actions = ResponsiveRow()
        self.time_buttons = []
        for text, callback in (("Time +", lambda: self.zoom(.5)),
                               ("Time −", lambda: self.zoom(2)), ("Fit time", self.fit)):
            button = ui_language.caption(QPushButton(text))
            button.clicked.connect(callback)
            time_actions.addWidget(button)
            self.time_buttons.append(button)
        toolbar.addLayout(time_actions)
        card_size_actions = ResponsiveRow()
        self.card_buttons = []
        for text, callback in (("Smaller", lambda: self.gauges.set_size(self.gauges.size_level - 1)),
                               ("Larger", lambda: self.gauges.set_size(self.gauges.size_level + 1)),
                               ("Fit panel", lambda: self.gauges.fit_panel()),
                               ("Reset min/max", self.reset_extrema)):
            button = ui_language.caption(QPushButton(text))
            button.clicked.connect(callback)
            if text == "Reset min/max":
                toolbar.addWidget(button)
            else:
                card_size_actions.addWidget(button)
            self.card_buttons.append(button)
        toolbar.insertLayout(toolbar.count() - 1, card_size_actions)
        ui_language.bind(self.card_buttons[-1], "toolTip", "Reset instrument min/max at the latest sample. Captured data and 30-second box plots stay intact.")
        toolbar.addStretch()
        self.position = ui_language.caption(QLabel("No samples"))
        self.position.setWordWrap(True)
        toolbar.addWidget(self.position)
        layout.addLayout(toolbar)
        splitter = splitter if splitter is not None else QSplitter()
        channels = QWidget()
        channels_layout = QVBoxLayout(channels)
        channels_layout.setContentsMargins(0, 0, 0, 0)
        channels_layout.setSpacing(8)
        channels_layout.addWidget(ui_language.caption(QLabel("Channels")))
        self.search = QLineEdit()
        ui_language.bind(self.search, "placeholderText", "Find channel…")
        self.search.textChanged.connect(self._filter_channels)
        channels_layout.addWidget(self.search)
        self.channels = QListWidget()
        self.channels.setMinimumWidth(160)
        ui_language.bind(self.channels, "accessibleName",
            "Channels to read, log and display" if live else "Channels to display")
        self.channels.itemChanged.connect(self._selection_changed)
        channels_layout.addWidget(self.channels, 1)
        self.selection_buttons = []
        for text, state in (("All", Qt.Checked), ("None", Qt.Unchecked)):
            button = ui_language.caption(QPushButton(text))
            button.clicked.connect(lambda checked=False, value=state: self._select_all(value))
            self.selection_buttons.append(button)
        buttons = AdaptiveDialogActions(self.selection_buttons)
        self.limiter_channels = []
        self.limiter_button = ui_language.caption(QPushButton("Limiter"))
        self.limiter_button.hide()
        self.limiter_button.clicked.connect(lambda: self.set_selected_channels(self.limiter_channels))
        self.selection_buttons.append(self.limiter_button)
        channels_layout.addWidget(buttons)
        channels_layout.addWidget(self.limiter_button)
        splitter.addWidget(channels)
        self.tabs = QTabWidget()
        self.table = QTableWidget(0, 3)
        ui_language.headers(self.table, ["Parameter", "Value", "Unit"])
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().hide()
        ui_language.tab(self.tabs, self.table, "Values")
        self.plot = _HistoryPlot(self)
        self.gauges = LiveInstruments(self, COLORS)
        for widget, title in ((self.plot, "Graphs"), (self.gauges, "Instruments")):
            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setWidget(widget)
            ui_language.tab(self.tabs, scroll, title)
        self.tabs.currentChanged.connect(self._tab_changed)
        splitter.addWidget(self.tabs)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([200, 700])
        layout.addWidget(splitter, 1)
        self.slider = QSlider(Qt.Horizontal)
        ui_language.bind(self.slider, "accessibleName", "Sample cursor")
        self.slider.valueChanged.connect(self._slider_changed)
        layout.addWidget(self.slider)
        self.note = (_LiveStatusLabel() if live else ui_language.caption(QLabel(
            "Wheel: zoom time · Drag: cursor · Shift-drag: pan · Arrows: one sample")))
        self.note.setWordWrap(not live)
        layout.addWidget(self.note)
        self.gauges.size_changed.connect(lambda _level: self._tab_changed())
        self._tab_changed()

    def selected_channels(self):
        return [self.channels.item(i).text() for i in range(self.channels.count())
                if self.channels.item(i).checkState() == Qt.Checked]

    def presentation_options(self, name):
        spec = self.specs.get(name, {})
        if (name in self.unavailable_reasons
                or spec.get("kind") == "status" or name in self._text_channels):
            return ("digital",)
        if (spec.get("kind") in ("dial", "raw") or name in self._numeric_channels
                or self.series.get(name, {}).get("unit")):
            return ("gauge", "digital", "box")
        return ("digital",)

    def presentation_for(self, name):
        default = ("box" if self._comparison_group(name) == "roughness" else
                   "gauge" if self.specs.get(name, {}).get("kind") == "dial" else "digital")
        requested = self.presentations.get(name, default)
        return requested if requested in self.presentation_options(name) else "digital"

    def set_presentations(self, mapping):
        self.presentations = {name: mode for name, mode in mapping.items()
                              if mode in ("gauge", "digital", "box")}
        self._card_cache.clear()
        self.gauges.update_geometry()

    def set_presentation(self, name, mode):
        if mode not in self.presentation_options(name):
            return
        self.presentations[name] = mode
        self._card_cache.pop(name, None)
        self.gauges.update_geometry()
        self.presentation_changed.emit(name, mode)

    def _comparison_group(self, name):
        if name in {f"Cylinder {index} Roughness" for index in range(1, 7)}:
            return "roughness"
        for trim in ("ST", "LT"):
            if name in (f"Fuel Trim {trim}", f"Fuel Trim {trim} B2"):
                return f"trim_{trim}"
        return None

    def _window_values(self, name):
        if name not in self._window_cache:
            item = self.series[name]
            start = bisect_left(self.times, self.times[self.cursor] - 30) if self.times else 0
            self._window_cache[name] = [value for value, label in zip(
                item["values"][start:self.cursor + 1], item["labels"][start:self.cursor + 1])
                if value is not None and label is None and math.isfinite(value)]
        return self._window_cache[name]

    def _card_bounds(self, name):
        group = self._comparison_group(name)
        key = (group or name, self.series[name]["unit"])
        if key in self._bounds_cache:
            return self._bounds_cache[key]
        names = [other for other in self.series
                 if self._comparison_group(other) == group
                 and self.series[other]["unit"] == self.series[name]["unit"]] if group else [name]
        values = [value for other in names for value in self._window_values(other)]
        low, high = (min(values), max(values)) if values else (0., 0.)
        if group or low < 0 < high:
            limit = max(1., abs(low) * 1.1, abs(high) * 1.1)
            bounds = (-limit, limit)
        else:
            margin = max((high - low) * .1, abs(low) * .05, .01)
            bounds = (low - margin, high + margin)
        self._bounds_cache[key] = bounds
        return bounds

    def card_snapshot(self, name):
        # Text formatting remains cheap; expensive distribution work is cached until
        # the next sample batch/cursor change and only requested for visible cards.
        text = self.sample_text(name)
        if name not in self._card_cache:
            item = self.series[name]
            value = item["values"][self.cursor] if self.times else None
            if self.times and item["labels"][self.cursor] is not None:
                value = None
            low, high = self._extrema.get(name, (None, None))
            if self.times and self.cursor != len(self.times) - 1:
                start = max(0, self._stats_start - self._sample_base)
                values = [v for v, label in zip(item["values"][start:self.cursor + 1],
                                               item["labels"][start:self.cursor + 1])
                          if v is not None and label is None and math.isfinite(v)]
                low, high = (min(values), max(values)) if values else (None, None)
            spec = self.specs.get(name, {})
            defined_range = spec.get("kind") == "dial"
            mode = self.presentation_for(name)
            bounds = (self._card_bounds(name) if mode == "box" or (mode == "gauge" and not defined_range)
                      else (-1., 1.))
            self._card_cache[name] = dict(
                current=None if name in self.unavailable_reasons else value,
                unit="" if name in self.unavailable_reasons else item["unit"], min=low, max=high,
                summary=box_summary(self._window_values(name))
                if mode == "box" else BoxSummary(0),
                bounds=bounds,
                gauge_bounds=(spec["minimum"], spec["maximum"]) if defined_range else bounds,
                gauge_auto=not defined_range)
        return dict(self._card_cache[name], text=text)

    def _record_value(self, name, value, label):
        if value is not None and label is None:
            self._numeric_channels.add(name)
            low, high = self._extrema.get(name, (value, value))
            self._extrema[name] = (min(low, value), max(high, value))
        elif label and label.casefold() in {
                "active", "inactive", "on", "off", "enabled", "disabled", "yes", "no", "true", "false"}:
            self._text_channels.add(name)

    def reset_extrema(self):
        if self.times and self.cursor != len(self.times) - 1:
            return
        self._extrema.clear()
        self._stats_start = self._sample_base + max(0, len(self.times) - 1)
        if self.times:
            for name, item in self.series.items():
                self._record_value(name, item["values"][-1], item["labels"][-1])
        self._refresh()

    def _tab_changed(self, *_args):
        tab = self.tabs.currentIndex()
        for button in self.time_buttons:
            button.setVisible(tab == 1)
        for button in self.card_buttons:
            button.setVisible(tab == 2)
        self.card_buttons[0].setEnabled(self.gauges.size_level > self.gauges.MIN_SIZE)
        self.card_buttons[1].setEnabled(self.gauges.size_level < self.gauges.MAX_SIZE)

    def set_selected_channels(self, names):
        selected = set(names)
        before = self.selected_channels()
        self.channels.blockSignals(True)
        for index in range(self.channels.count()):
            item = self.channels.item(index)
            item.setCheckState(Qt.Checked if item.text() in selected else Qt.Unchecked)
        self.channels.blockSignals(False)
        if self.selected_channels() != before:
            self._selection_changed()

    def set_selection_enabled(self, enabled):
        self.channels.setEnabled(enabled)
        for button in self.selection_buttons:
            button.setEnabled(enabled)

    def set_unavailable_channels(self, reasons):
        if reasons == self.unavailable_reasons:
            return
        self.unavailable_reasons = dict(reasons)
        self.channels.blockSignals(True)
        for index in range(self.channels.count()):
            item = self.channels.item(index)
            reason = reasons.get(item.text(), "")
            item.setToolTip(reason)
            item.setData(Qt.AccessibleDescriptionRole, reason)
        self.channels.blockSignals(False)
        self.gauges.update_geometry()
        self._refresh()

    def set_channels(self, rows):
        rows = list(rows)
        selected = set(self.selected_channels())
        had_channels = self.channels.count() > 0
        self.channels.blockSignals(True)
        self.channels.clear()
        previous = self.series
        self.series = {}
        for name, unit in rows:
            self.channel_colors.setdefault(name, len(self.channel_colors))
            item = previous.get(name)
            if item is None or item["unit"] != unit:
                self._numeric_channels.discard(name)
                self._text_channels.discard(name)
                self._extrema.pop(name, None)
                item = {"name": name, "unit": unit,
                        "values": [None] * len(self.times), "labels": [None] * len(self.times)}
            self.series[name] = item
        self.specs = display_specs(rows, self.definition_path, family=self.family, channel_ids=self.channel_ids)
        self.table.setRowCount(len(rows))
        self.table_rows = {}
        for index, (name, unit) in enumerate(rows):
            item = QListWidgetItem(name)
            item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
            item.setCheckState(Qt.Checked if (name in selected if had_channels else index < 3)
                               else Qt.Unchecked)
            reason = self.unavailable_reasons.get(name, "")
            item.setToolTip(reason)
            item.setData(Qt.AccessibleDescriptionRole, reason)
            self.channels.addItem(item)
            self.table_rows[name] = index
            for column, text in enumerate((name, "—", unit)):
                cell = QTableWidgetItem(text)
                if column == 1:
                    cell.setFont(monospace_font(self))
                    cell.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                self.table.setItem(index, column, cell)
        self.channels.blockSignals(False)
        self._filter_channels(self.search.text())
        self._selection_changed()

    def clear(self, rows=None):
        rows = list(rows) if rows is not None else [
            (name, item["unit"]) for name, item in self.series.items()]
        self.times = []
        self.series = {}
        self.unavailable_reasons = {}
        self.cursor = 0
        self._range = None
        self.dropped = 0
        self._numeric_channels.clear()
        self._text_channels.clear()
        self._extrema.clear()
        self._sample_base = 0
        self._stats_start = 0
        self.set_channels(rows)
        self.follow.setChecked(self.live)
        self._refresh()

    def load(self, payload):
        self.clear([(item["name"], item["unit"]) for item in payload["series"]])
        self.times = list(payload["times"])
        self.series = {item["name"]: item for item in payload["series"]}
        self.specs = payload["display_specs"]
        for name, item in self.series.items():
            for value, label in zip(item["values"], item["labels"]):
                self._record_value(name, value, label)
        self.gauges.update_geometry()
        self.cursor = 0
        self.fit()
        self._refresh()

    def append_samples(self, rows, samples, dropped=0):
        if not samples:
            return
        rows = list(rows)
        catalog = {name: item["unit"] for name, item in self.series.items()}
        if any(catalog.get(name) != unit for name, unit in rows):
            catalog.update(rows)
            self.set_channels(catalog.items())
        cursor_time = self.times[self.cursor] if self.times else 0
        numeric_before, text_before = set(self._numeric_channels), set(self._text_channels)
        self.dropped += dropped
        for _sequence, elapsed, values in samples:
            self.times.append(elapsed)
            acquired = dict(zip((name for name, _unit in rows), values))
            for name, item in self.series.items():
                value, label = sample_value(acquired.get(name))
                item["values"].append(value)
                item["labels"].append(label)
                self._record_value(name, value, label)
        # Bounded in-memory history; use the complete CSV for longer sessions.
        remove = max(0, len(self.times) - MAX_LIVE_SAMPLES)
        if remove:
            self._sample_base += remove
            del self.times[:remove]
            for item in self.series.values():
                del item["values"][:remove]
                del item["labels"][:remove]
        if self.follow.isChecked():
            self.cursor = len(self.times) - 1
            self._range = (max(0, self.times[-1] - 30), max(30, self.times[-1]))
        else:
            self.cursor = nearest_sample(self.times, cursor_time)
        if self._numeric_channels != numeric_before or self._text_channels != text_before:
            self.gauges.update_geometry()
        self._refresh()

    def sample_text(self, name):
        if name in self.unavailable_reasons:
            return self.unavailable_reasons[name]
        if not self.times:
            return "—"
        item = self.series[name]
        value, label = item["values"][self.cursor], item["labels"][self.cursor]
        return label if label is not None else (f"{value:.6g}" if value is not None else "—")

    def time_range(self):
        left, right = self._range or ((self.times[0], self.times[-1]) if self.times else (0, 1))
        return left, max(right, left + .001)

    def set_time_range(self, left, right):
        if not self.times:
            return
        span = min(max(.001, right - left), max(.001, self.times[-1] - self.times[0]))
        left = max(self.times[0], min(left, self.times[-1] - span))
        self._range = (left, left + span)
        self.plot.update()

    def zoom(self, factor, center=None):
        if not self.times:
            return
        self.follow.setChecked(False)
        left, right = self.time_range()
        center = self.times[self.cursor] if center is None else center
        center = max(left, min(right, center))
        self.set_time_range(center - (center - left) * factor,
                            center + (right - center) * factor)

    def fit(self):
        self.follow.setChecked(False)
        self._range = None
        self.plot.update()

    def set_cursor(self, index):
        self.cursor = max(0, min(index, len(self.times) - 1))
        self._refresh()

    def _slider_changed(self, value):
        self.follow.setChecked(False)
        self.set_cursor(value)

    def _follow_changed(self, checked):
        if checked and self.times:
            self._range = (max(0, self.times[-1] - 30), max(30, self.times[-1]))
            self.set_cursor(len(self.times) - 1)

    def _filter_channels(self, text):
        query = text.casefold()
        for index in range(self.channels.count()):
            item = self.channels.item(index)
            item.setHidden(query not in item.text().casefold())

    def _select_all(self, state):
        self.channels.blockSignals(True)
        for index in range(self.channels.count()):
            self.channels.item(index).setCheckState(state)
        self.channels.blockSignals(False)
        self._selection_changed()

    def _selection_changed(self, *_args):
        selected = set(self.selected_channels())
        for name, index in getattr(self, "table_rows", {}).items():
            self.table.setRowHidden(index, name not in selected)
        self.plot.setMinimumHeight(max(260, len(selected) * self.plot.row_height()))
        self.gauges.update_geometry()
        self._refresh()
        self.selection_changed.emit()

    def _refresh(self):
        self._card_cache.clear()
        self._window_cache.clear()
        self._bounds_cache.clear()
        self.slider.blockSignals(True)
        self.slider.setRange(0, max(0, len(self.times) - 1))
        self.slider.setValue(self.cursor)
        self.slider.blockSignals(False)
        self.slider.setEnabled(bool(self.times))
        for name, index in getattr(self, "table_rows", {}).items():
            if self.table.isRowHidden(index):
                continue
            value = self.sample_text(name)
            self.table.item(index, 1).setText(value)
            self.table.item(index, 1).setToolTip(value)
            self.table.item(index, 2).setText(
                "" if name in self.unavailable_reasons else self.series[name]["unit"])
        text = (ui_language.tr("{0} s · Sample {1} / {2}",
                               ui_language.numeric_locale().toString(self.times[self.cursor], "f", 3),
                               f"{self.cursor + 1:,}", f"{len(self.times):,}")
                if self.times else ui_language.tr("No samples"))
        if self.dropped:
            text += " " + ui_language.tr("· {0} display samples missed", f"{self.dropped:,}")
        if self.times and self.cursor < len(self.times) - 1:
            text = ui_language.tr("History ·") + " " + text
        self.card_buttons[-1].setEnabled(bool(self.times) and self.cursor == len(self.times) - 1)
        self.position.setText(text)
        self.plot.update()
        self.gauges.update()


def show_log(parent, path, definition_path=None, family=None):
    """Open a saved CSV without connecting to an ECU; errors stay in the UI."""
    try:
        definition_path = definition_path or selected_log_definition()

        def read_page(page):
            with open(path, encoding="utf-8-sig", newline="") as stream:
                return parse_log_stream(stream, definition_path, family, page=page)

        payload = read_page(0)
        dialog = QDialog(parent)
        dialog.setAttribute(Qt.WA_DeleteOnClose)
        ui_language.bind(dialog, "windowTitle", 'Live Data Log — {0}', Path(path).name)
        fit_window_to_screen(dialog, 1120, 780)
        dialog.setMinimumSize(min(600, dialog.width()), min(450, dialog.height()))
        layout = QVBoxLayout(dialog)
        view = LiveDataView(dialog, definition_path=definition_path, live=False)
        view.family = family
        view.load(payload)
        layout.addWidget(view)
        close = ui_language.caption(QPushButton("Close"))
        close.clicked.connect(dialog.close)
        footer = ResponsiveRow()
        if payload["has_next"]:
            previous, following = ui_language.caption(QPushButton("Previous page")), ui_language.caption(QPushButton("Next page"))
            position = QLabel()
            page = 0

            def show_page(number, data=None):
                nonlocal page
                try:
                    data = data or read_page(number)
                except (OSError, ValueError) as error:
                    QMessageBox.warning(dialog, ui_language.tr("Cannot Read Log Page"), ui_language.tr(str(error)))
                    return
                if number != page:
                    view.load(data)
                page = number
                first = data["first_sample"]
                ui_language.bind(position, "text", 'Samples {0}–{1}', f'{first:,}', f"{first + len(data['times']) - 1:,}")
                previous.setEnabled(page > 0)
                following.setEnabled(data["has_next"])

            previous.clicked.connect(lambda: show_page(page - 1))
            following.clicked.connect(lambda: show_page(page + 1))
            for control in (previous, following, position):
                footer.addWidget(control)
            show_page(0, payload)
        footer.addStretch()
        footer.addWidget(close)
        layout.addLayout(footer)
        dialog.show()
        return dialog
    except (OSError, ValueError, RuntimeError) as error:
        QMessageBox.warning(parent, ui_language.tr("Cannot Open Live Data Log"), ui_language.tr(str(error)))
        return None
