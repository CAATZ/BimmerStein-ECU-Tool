"""Shared Qt controls for configuration editing."""

from PyQt5.QtCore import QEvent, QObject, QPointF, QRect, QRectF, QSize, Qt, QTimer, pyqtSignal
from PyQt5.QtGui import QColor, QFont, QPainter, QPalette, QPen, QTextOption, QWheelEvent
from PyQt5.QtWidgets import (QApplication, QAbstractScrollArea, QBoxLayout, QCheckBox, QComboBox,
                            QDialog, QGridLayout, QHBoxLayout, QHeaderView, QLabel, QLayout, QLineEdit, QPushButton, QRadioButton,
                            QScrollArea, QSizePolicy, QSpinBox, QStyle, QStyleOptionButton, QTextEdit,
                            QStyleOptionHeader, QStylePainter, QVBoxLayout, QWidget)

SECTION_STYLE = (
    "QGroupBox { color:#d4d4d4; font-weight:bold; border:1px solid #444; "
    "border-radius:4px; margin-top:6px; padding-top:6px; } "
    "QGroupBox::title { subcontrol-origin:margin; left:10px; padding:0 4px; }"
)


def monospace_font(widget):
    """Use fixed-width technical text without replacing the active text size."""
    font = QFont(widget.font())
    font.setFamilies(["Consolas"])
    font.setStyleHint(QFont.Monospace)
    return font


class ResponsiveRow(QBoxLayout):
    """Wrap logical groups, measuring their height at the width they receive."""

    def __init__(self, parent=None):
        super().__init__(QBoxLayout.LeftToRight, parent)
        self.setContentsMargins(0, 0, 0, 0)
        self.setSpacing(8)
        self._stacked = False

    def _entries(self):
        entries = []
        for index in range(self.count()):
            item = self.itemAt(index)
            spacer = item.spacerItem()
            if spacer is not None:
                fixed = not spacer.expandingDirections()
                width = spacer.sizeHint().width() if fixed else 0
                entries.append([item, width, width, width if fixed else 16777215,
                                self.stretch(index) or (0 if fixed else 1), True])
            elif not item.isEmpty():
                widget, child = item.widget(), item.layout()
                preferred = child._required_width() if isinstance(child, ResponsiveRow) else item.sizeHint().width()
                if isinstance(widget, QLabel) and widget.wordWrap():
                    preferred = min(preferred, 280)
                minimum = item.minimumSize().width()
                maximum = item.maximumSize().width()
                entries.append([item, max(minimum, preferred), minimum, maximum,
                                self.stretch(index), False])
        return entries

    def _required_width(self):
        entries = self._entries()
        margins = self.contentsMargins()
        return (sum(entry[1] for entry in entries)
                + max(0, sum(not entry[5] for entry in entries) - 1) * self.spacing()
                + margins.left() + margins.right())

    def minimumSize(self):
        margins = self.contentsMargins()
        minimum = max((entry[2] for entry in self._entries() if not entry[5]), default=0)
        return QSize(minimum + margins.left() + margins.right(),
                     self.minimumHeightForWidth(self._required_width()))

    def sizeHint(self):
        width = self._required_width()
        return QSize(width, self.heightForWidth(width))

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, width):
        return self._arrange(width)[1]

    def minimumHeightForWidth(self, width):
        return self._arrange(width, minimum=True)[1]

    def _arrange(self, width, minimum=False):
        margins = self.contentsMargins()
        inner = max(1, width - margins.left() - margins.right())
        lines, current, used, controls = [], [], 0, 0
        for entry in self._entries():
            natural = min(inner, entry[1])
            gap = self.spacing() if controls and not entry[5] else 0
            if controls and not entry[5] and used + gap + natural > inner:
                trailing = 0
                while current and current[-1][5]:
                    trailing += current.pop()[1]
                lines.append((current, self.spacing() + trailing))
                current, used, controls, gap = [], 0, 0, 0
            current.append(entry)
            used += gap + natural
            controls += not entry[5]
        if current:
            lines.append((current, 0))

        placed, y = [], margins.top()
        for entries, after in lines:
            gaps = max(0, sum(not entry[5] for entry in entries) - 1) * self.spacing()
            widths = [max(entry[2], min(inner, entry[1])) for entry in entries]
            extra = max(0, inner - sum(widths) - gaps)
            candidates = [i for i, entry in enumerate(entries) if entry[4] and widths[i] < entry[3]]
            if not candidates:
                candidates = [i for i, entry in enumerate(entries) if not entry[5] and widths[i] < entry[3]]
            while extra and candidates:
                weight = sum(entries[i][4] or 1 for i in candidates)
                previous = extra
                for i in candidates:
                    share = max(1, previous * (entries[i][4] or 1) // weight)
                    added = min(extra, share, max(0, entries[i][3] - widths[i]))
                    widths[i] += added
                    extra -= added
                candidates = [i for i in candidates if widths[i] < entries[i][3]]
                if extra == previous:
                    break
            heights = []
            for entry, assigned in zip(entries, widths):
                item = entry[0]
                if entry[5]:
                    height = 0
                elif item.hasHeightForWidth():
                    height = item.minimumHeightForWidth(assigned) if minimum else item.heightForWidth(assigned)
                    widget = item.widget()
                    height = max(widget.minimumHeight() if widget is not None else 0, height)
                else:
                    height = item.minimumSize().height() if minimum else item.sizeHint().height()
                heights.append(max(0, height))
            row_height = max(heights, default=0)
            x, controls = margins.left(), 0
            for entry, assigned in zip(entries, widths):
                if not entry[5] and controls:
                    x += self.spacing()
                placed.append((entry[0], QRect(x, y, assigned, row_height)))
                x += assigned
                controls += not entry[5]
            y += row_height + after
        return placed, y + margins.bottom(), len(lines)

    def setGeometry(self, rect):
        QLayout.setGeometry(self, rect)
        placed, _, lines = self._arrange(rect.width())
        self._stacked = lines > 1
        for item, geometry in placed:
            item.setGeometry(geometry.translated(rect.topLeft()))


class ConnectionHeaderLayout(ResponsiveRow):
    """Keep status beside the warning when the normal single row no longer fits."""

    def _required_width(self):
        entries = self._entries()
        if len(entries) != 3:
            return super()._required_width()
        label = entries[1][0].widget()
        notice_width = max(entries[1][2], label.fontMetrics().horizontalAdvance(label.text()) + 8)
        margins = self.contentsMargins()
        return entries[0][1] + entries[2][1] + notice_width + 2 * self.spacing() + margins.left() + margins.right()

    def _arrange(self, width, minimum=False):
        entries = self._entries()
        if len(entries) != 3:
            return super()._arrange(width, minimum)
        actions, notice, status = [entry[0] for entry in entries]
        margins = self.contentsMargins()
        inner = max(1, width - margins.left() - margins.right())
        gap = self.spacing()

        def height(item, assigned):
            if item.hasHeightForWidth():
                measured = item.heightForWidth(assigned)
            else:
                measured = item.sizeHint().height()
            return max(item.minimumSize().height() if not item.hasHeightForWidth() else 0,
                       measured)

        action_width, status_width = entries[0][1], entries[2][1]
        label = notice.widget()
        notice_width = max(entries[1][2], label.fontMetrics().horizontalAdvance(label.text()) + 8)
        left_width = max(action_width, status_width)
        notice_minimum = max(entries[1][2], label.fontMetrics().horizontalAdvance("M" * 18) + 8)
        placed = []
        if action_width + status_width + notice_width + 2 * gap <= inner:
            notice_width = inner - action_width - status_width - 2 * gap
            row_height = max(height(actions, action_width), height(notice, notice_width), height(status, status_width))
            placed = [(actions, QRect(0, 0, action_width, row_height)),
                      (notice, QRect(action_width + gap, 0, notice_width, row_height)),
                      (status, QRect(inner - status_width, 0, status_width, row_height))]
            rows = 1
        elif left_width + gap + notice_minimum <= inner:
            notice_width = inner - left_width - gap
            action_height, status_height = height(actions, left_width), height(status, left_width)
            row_height = max(action_height + gap + status_height, height(notice, notice_width))
            placed = [(actions, QRect(0, 0, left_width, action_height)),
                      (status, QRect(0, action_height + gap, left_width, status_height)),
                      (notice, QRect(left_width + gap, 0, notice_width, row_height))]
            rows = 2
        else:
            row_height = 0
            for item in (actions, status, notice):
                item_height = height(item, inner)
                placed.append((item, QRect(0, row_height, inner, item_height)))
                row_height += item_height + gap
            row_height -= gap
            rows = 3
        result = ([(item, rect.translated(margins.left(), margins.top())) for item, rect in placed],
                  row_height + margins.top() + margins.bottom(), rows)
        flowing = super()._arrange(width, minimum)
        return flowing if flowing[1] < result[1] else result


class _HeaderCaptionSizer(QObject):
    """Fit automatic column captions without taking over user-resized columns."""

    def __init__(self, table):
        super().__init__(table)
        self.table = table
        header = table.horizontalHeader()
        self.header = header
        self.viewport = header.viewport()
        self.base = {column: header.sectionSize(column) for column in range(table.columnCount())}
        self.automatic = dict(self.base)
        self.manual = set()
        self.adjusting = False
        self._resizing_by_mouse = False
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.refresh)
        table.installEventFilter(self)
        header.installEventFilter(self)
        self.viewport.installEventFilter(self)
        header.sectionResized.connect(self._section_resized)
        header.sectionHandleDoubleClicked.connect(self.manual.add)
        table.model().headerDataChanged.connect(self._header_changed)
        self.timer.start(0)

    def _section_resized(self, column, old, new):
        if (not self.adjusting and self._resizing_by_mouse
                and self.header.sectionResizeMode(column) == QHeaderView.Interactive):
            if new != self.automatic.get(column):
                self.manual.add(column)

    def _header_changed(self, orientation, first, last):
        if orientation == Qt.Horizontal:
            self.timer.start(0)

    def eventFilter(self, watched, event):
        if watched is self.viewport:
            if event.type() in (QEvent.MouseButtonPress, QEvent.MouseButtonDblClick) and event.button() == Qt.LeftButton:
                self._resizing_by_mouse = True
            elif event.type() == QEvent.MouseButtonRelease:
                self._resizing_by_mouse = False
        if event.type() in (QEvent.FontChange, QEvent.LanguageChange, QEvent.StyleChange, QEvent.Show):
            self.timer.start(0)
        return super().eventFilter(watched, event)

    def refresh(self):
        header = self.header
        self.adjusting = True
        try:
            for column in range(self.table.columnCount()):
                item = self.table.horizontalHeaderItem(column)
                if item is None:
                    continue
                text = item.text()
                if item.toolTip() != text:
                    item.setToolTip(text)
                if column in self.manual or header.sectionResizeMode(column) != QHeaderView.Interactive:
                    continue
                option = QStyleOptionHeader()
                option.initFrom(header)
                option.text = text
                option.section = column
                metrics = header.fontMetrics()
                content = QSize(metrics.horizontalAdvance(text), metrics.height())
                required = header.style().sizeFromContents(QStyle.CT_HeaderSection, option, content, header).width()
                required = max(required, content.width() + 12)
                if header.isSortIndicatorShown() and header.sortIndicatorSection() == column:
                    required += header.style().pixelMetric(QStyle.PM_HeaderMarkSize, option, header)
                target = max(self.base.setdefault(column, header.sectionSize(column)), required)
                self.automatic[column] = target
                if header.sectionSize(column) != target:
                    header.resizeSection(column, target)
        finally:
            self.adjusting = False


def install_header_caption_sizing(table):
    if not hasattr(table, "_header_caption_sizer"):
        table._header_caption_sizer = _HeaderCaptionSizer(table)
    return table._header_caption_sizer


class DataPageLayout(QVBoxLayout):
    """Expose usable control height while the embedded data view can shrink."""

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, width):
        margins = self.contentsMargins()
        inner = max(1, width - margins.left() - margins.right())
        heights, fixed = [], 0
        for index in range(self.count()):
            item = self.itemAt(index)
            if item.spacerItem() is not None:
                if not item.spacerItem().expandingDirections():
                    fixed += item.spacerItem().sizeHint().height()
                continue
            if item.isEmpty():
                continue
            if item.hasHeightForWidth():
                height = (item.minimumHeightForWidth(inner) if item.layout() is not None
                          else item.heightForWidth(inner))
            else:
                height = item.minimumSize().height()
            heights.append(max(0, height))
        return (sum(heights) + fixed + max(0, len(heights) - 1) * self.spacing()
                + margins.top() + margins.bottom())

    def minimumHeightForWidth(self, width):
        return self.heightForWidth(width)


class AdaptivePageScrollArea(QScrollArea):
    """Let data views shrink first; scroll the page only below its usable minimum."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFrameShape(QScrollArea.NoFrame)
        self._fitting = False
        self._fit_timer = QTimer(self)
        self._fit_timer.setSingleShot(True)
        self._fit_timer.timeout.connect(self._fit_content)

    def setWidget(self, widget):
        previous = self.widget()
        if previous is not None:
            previous.removeEventFilter(self)
        super().setWidget(widget)
        widget.installEventFilter(self)
        self._fit_timer.start(0)

    def _fit_content(self):
        body = self.widget()
        if body is None or self._fitting:
            return
        self._fitting = True
        try:
            layout = body.layout()
            width = max(self.viewport().width(), body.minimumSizeHint().width(), body.minimumWidth())
            minimum = body.minimumSizeHint().height()
            if layout is not None and layout.hasHeightForWidth():
                minimum = layout.minimumHeightForWidth(width)
            body.resize(width, max(self.viewport().height(), body.minimumHeight(), minimum))
        finally:
            self._fitting = False

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._fit_content()

    def eventFilter(self, watched, event):
        if watched is self.widget() and event.type() in (QEvent.LayoutRequest, QEvent.FontChange, QEvent.StyleChange, QEvent.Show):
            self._fit_timer.start(0)
        return super().eventFilter(watched, event)


class _WrappedChoice:
    """Native choice indicator with a wrapping, fully clickable text label."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Minimum)

    def _indicator_width(self):
        metric = QStyle.PM_ExclusiveIndicatorWidth if isinstance(self, QRadioButton) else QStyle.PM_IndicatorWidth
        return self.style().pixelMetric(metric, None, self) + 8

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, width):
        text_width = max(1, width - self._indicator_width())
        height = self.fontMetrics().boundingRect(0, 0, text_width, 100000,
                                                Qt.TextWordWrap | Qt.TextShowMnemonic, self.text()).height()
        return max(28, height + 4)

    def minimumSizeHint(self):
        return QSize(self._indicator_width() + 40, 28)

    def sizeHint(self):
        return QSize(self.fontMetrics().horizontalAdvance(self.text()) + self._indicator_width() + 4,
                     max(28, super().sizeHint().height()))

    def hitButton(self, point):
        return self.rect().contains(point)

    def paintEvent(self, event):
        option = QStyleOptionButton()
        self.initStyleOption(option)
        option.text = ""
        painter = QStylePainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setRenderHint(QPainter.TextAntialiasing)
        control = QStyle.CE_RadioButton if isinstance(self, QRadioButton) else QStyle.CE_CheckBox
        painter.drawControl(control, option)
        text_rect = self.rect().adjusted(self._indicator_width(), 2, -2, -2)
        self.style().drawItemText(painter, text_rect, Qt.AlignLeft | Qt.AlignVCenter | Qt.TextWordWrap | Qt.TextShowMnemonic,
                                  self.palette(), self.isEnabled(), self.text(), QPalette.WindowText)
        painter.end()


class WrapCheckBox(_WrappedChoice, QCheckBox):
    pass


class WrapRadioButton(_WrappedChoice, QRadioButton):
    pass


class ConfigInputOutline:
    """Clarify input bounds while retaining native Fusion painting and hit areas."""

    def paintEvent(self, event):
        super().paintEvent(event)
        if not self.isEnabled() or self.isReadOnly():
            color = QColor("#555555")
        elif self.hasFocus():
            color = self.palette().color(QPalette.Highlight).lighter(150)
        else:
            color = QColor("#777777")
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setRenderHint(QPainter.TextAntialiasing)
        painter.setPen(QPen(color, 1))
        painter.setBrush(Qt.NoBrush)
        painter.drawRoundedRect(QRectF(self.rect()).adjusted(.5, .5, -.5, -.5), 2, 2)
        painter.end()


class ConfigLineEdit(ConfigInputOutline, QLineEdit):
    """Lossless text entry with the same outline as patch numeric controls."""


class AdaptiveDialogActions(QWidget):
    """Equal native actions, in supplied order, stacked when their text needs it."""

    def __init__(self, buttons, parent=None):
        super().__init__(parent)
        self.buttons = list(buttons)
        self._refreshing = False
        self._geometry_state = None
        self._grid = len(self.buttons) >= 4
        self._actions = QGridLayout(self) if self._grid else QBoxLayout(QBoxLayout.LeftToRight, self)
        self._actions.setContentsMargins(0, 0, 0, 0)
        self._actions.setSizeConstraint(QLayout.SetNoConstraint)
        self._actions.setSpacing(8)
        if not self._grid:
            self._actions.addStretch()
        for index, button in enumerate(self.buttons):
            if self._grid:
                self._actions.addWidget(button, 0, index + 1)
            else:
                self._actions.addWidget(button)
            button.installEventFilter(self)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.refresh()

    def minimumSizeHint(self):
        return QSize(0, self.height())

    def refresh(self):
        if self._refreshing or not self.buttons:
            return
        self._refreshing = True
        try:
            visible = [button for button in self.buttons if not button.isHidden()]
            width = max((button.sizeHint().width() for button in visible), default=0)
            height = max([28] + [button.sizeHint().height() for button in visible])
            stacked = len(visible) * width + 8 * max(0, len(visible) - 1) > self.width()
            columns = max(1, min(len(visible), (self.width() + 8) // max(1, width + 8))) if self._grid else 1
            rows = (len(visible) + columns - 1) // columns if self._grid else len(visible)
            state = (width, height, self.width(), stacked, tuple(visible), columns)
            if state == self._geometry_state:
                return
            self._geometry_state = state
            self.stacked = stacked
            if self._grid:
                for column in range(len(self.buttons) + 1):
                    self._actions.setColumnStretch(column, 0)
                    self._actions.setColumnMinimumWidth(column, 0)
                for button in self.buttons:
                    self._actions.removeWidget(button)
                for index, button in enumerate(visible):
                    self._actions.addWidget(button, index // columns, 1 + index % columns)
                self._actions.setColumnStretch(0, 0 if stacked else 1)
                for column in range(1, columns + 1):
                    self._actions.setColumnStretch(column, 1 if stacked else 0)
            else:
                self._actions.setDirection(QBoxLayout.TopToBottom if self.stacked else QBoxLayout.LeftToRight)
                self._actions.setStretch(0, 0 if self.stacked else 1)
            for button in self.buttons:
                button.setFixedHeight(height)
                button.setMinimumWidth(0 if self.stacked else width)
                # Keep width unconstrained above the shared minimum: Qt suppresses
                # text-change geometry notifications on completely fixed widgets.
                # The leading stretch absorbs spare horizontal space.
                button.setMaximumWidth(16777215)
            self.setFixedHeight(rows * height + 8 * max(0, rows - 1)
                                if self.stacked else height)
            self._actions.invalidate()
        finally:
            self._refreshing = False

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.refresh()

    def eventFilter(self, watched, event):
        if event.type() in (QEvent.FontChange, QEvent.LanguageChange, QEvent.LayoutRequest, QEvent.Show, QEvent.Hide):
            self.refresh()
        return super().eventFilter(watched, event)

    def event(self, event):
        result = super().event(event)
        if hasattr(self, "_actions") and event.type() in (QEvent.FontChange, QEvent.LayoutRequest):
            self.refresh()
        return result


class ElidedLabel(QLabel):
    """Single-line text that can shrink without losing its full value."""
    textChanged = pyqtSignal()

    def __init__(self, text="", *, elide=Qt.ElideRight):
        super().__init__(text)
        self._elide = elide
        self.setTextFormat(Qt.PlainText)
        self.setToolTip(text)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)

    def setText(self, text):
        super().setText(text)
        self.setToolTip(text)
        self.textChanged.emit()

    def sizeHint(self):
        return QSize(0, self.fontMetrics().height())

    def minimumSizeHint(self):
        return self.sizeHint()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setPen(self.palette().windowText().color())
        painter.drawText(
            self.contentsRect(), self.alignment(),
            self.fontMetrics().elidedText(
                " ".join(self.text().splitlines()), self._elide, self.contentsRect().width()))


def fit_window_to_screen(window, width, height):
    """Leave room for the window frame on the owner's screen."""
    owner = window.parentWidget() or window
    area = owner.screen().availableGeometry()
    window.resize(min(width, area.width() - 40), min(height, area.height() - 70))


def scrollable_confirmation(parent, title, text, *, warning=False):
    """Keep a complete plain-text review scrollable with a safe, visible No default."""
    import gui_language as language
    dialog = QDialog(parent)
    dialog.setObjectName("scrollable_confirmation")
    dialog.setWindowTitle(title)
    if parent is not None:
        dialog.setFont(parent.font())
    outer = QVBoxLayout(dialog)
    outer.setContentsMargins(12, 12, 12, 12)
    outer.setSpacing(12)
    content = QHBoxLayout()
    content.setSpacing(12)
    icon = QLabel()
    standard = QStyle.SP_MessageBoxWarning if warning else QStyle.SP_MessageBoxQuestion
    icon.setPixmap(dialog.style().standardIcon(standard).pixmap(32, 32))
    content.addWidget(icon, 0, Qt.AlignTop)
    review = QTextEdit(dialog)
    review.setObjectName("confirmation_text")
    review.setReadOnly(True)
    review.setFrameShape(QTextEdit.NoFrame)
    review.setStyleSheet("QTextEdit { background:transparent; border:none; }")
    review.setWordWrapMode(QTextOption.WrapAtWordBoundaryOrAnywhere)
    review.setFont(dialog.font())
    review.document().setDefaultFont(dialog.font())
    review.setPlainText(text)
    review.setAccessibleName(title)
    content.addWidget(review, 1)
    outer.addLayout(content, 1)
    no = language.caption(QPushButton("No"))
    yes = language.caption(QPushButton("Yes"))
    no.setFont(dialog.font())
    yes.setFont(dialog.font())
    no.setObjectName("confirmation_no")
    yes.setObjectName("confirmation_yes")
    no.setDefault(True)
    no.setAutoDefault(True)
    yes.setAutoDefault(True)
    no.clicked.connect(dialog.reject)
    yes.clicked.connect(dialog.accept)
    actions = AdaptiveDialogActions([no, yes])
    actions.setObjectName("confirmation_actions")
    outer.addWidget(actions)
    review.document().setTextWidth(600)
    fit_window_to_screen(dialog, 680, min(620, max(280, int(review.document().size().height()) + 100)))
    no.setFocus(Qt.OtherFocusReason)
    return dialog.exec_() == QDialog.Accepted


def typed_confirmation(parent, title, review, phrase, *, case_sensitive=True):
    """Keep a long review scrollable while its confirmation and Cancel stay visible."""
    import gui_language as language
    dialog = QDialog(parent)
    dialog.setObjectName("typed_confirmation")
    dialog.setWindowTitle(title)
    outer = QVBoxLayout(dialog)
    outer.setSpacing(12)
    area = QScrollArea()
    area.setFrameShape(QScrollArea.NoFrame)
    area.setWidgetResizable(True)
    message = QLabel(review)
    message.setTextFormat(Qt.PlainText)
    message.setWordWrap(True)
    message.setAlignment(Qt.AlignLeft | Qt.AlignTop)
    message.setTextInteractionFlags(Qt.TextSelectableByMouse)
    area.setWidget(message)
    outer.addWidget(area, 1)
    label = language.bind(QLabel(), "text", "Type {0} to confirm.", phrase)
    entry = ConfigLineEdit()
    entry.setObjectName("confirmation_phrase")
    entry.setAccessibleName(language.tr("Confirmation"))
    entry.setMinimumHeight(max(28, entry.sizeHint().height()))
    label.setBuddy(entry)
    outer.addWidget(label)
    outer.addWidget(entry)
    cancel = language.caption(QPushButton("Cancel"))
    proceed = language.caption(QPushButton("Continue"))
    cancel.setAutoDefault(False)
    proceed.setAutoDefault(False)
    cancel.setDefault(True)
    proceed.setEnabled(False)
    def valid(text):
        text = text.strip()
        return text == phrase if case_sensitive else text.casefold() == phrase.casefold()
    def update_confirmation(value):
        accepted = valid(value)
        proceed.setEnabled(accepted)
        cancel.setDefault(not accepted)
        proceed.setDefault(accepted)
    entry.textChanged.connect(update_confirmation)
    cancel.clicked.connect(dialog.reject)
    proceed.clicked.connect(lambda: dialog.accept() if valid(entry.text()) else None)
    outer.addWidget(AdaptiveDialogActions([cancel, proceed]))
    fit_window_to_screen(dialog, 680, min(620, max(260, message.heightForWidth(630) + 150)))
    entry.setFocus()
    result = dialog.exec_() == QDialog.Accepted
    dialog.deleteLater()
    return result


def scroll_editor_wheel(widget, event, popup=None):
    area = popup or widget.parentWidget()
    while area is not None:
        if isinstance(area, QAbstractScrollArea):
            target = area.viewport()
            forwarded = QWheelEvent(
                QPointF(target.mapFromGlobal(event.globalPos())), event.globalPosF(),
                event.pixelDelta(), event.angleDelta(), event.buttons(), event.modifiers(),
                event.phase(), event.inverted(), event.source())
            forwarded.setTimestamp(event.timestamp())
            QApplication.sendEvent(target, forwarded)
            if forwarded.isAccepted() or popup is not None:
                break
        area = area.parentWidget()
    event.accept()


class ConfigComboBox(QComboBox):
    """Wheel movement scrolls the surrounding page or popup, never edits a value."""

    def wheelEvent(self, event):
        scroll_editor_wheel(self, event, self.view() if self.view().isVisible() else None)


class ConfigValueCombo(ConfigComboBox):
    """Keep the configuration engine's option key in the item's data role."""

    def addItem(self, source):
        from gui_language import operator_message
        super().addItem(operator_message(source), source)

    def addItems(self, sources):
        for source in sources:
            self.addItem(source)

    def select_source(self, source):
        index = self.findData(source)
        if index >= 0:
            self.setCurrentIndex(index)

    def refresh_language(self):
        from gui_language import operator_message
        blocked = self.blockSignals(True)
        try:
            for index in range(self.count()):
                self.setItemText(index, operator_message(self.itemData(index)))
        finally:
            self.blockSignals(blocked)


class ConfigSpinBox(QSpinBox):
    def wheelEvent(self, event):
        scroll_editor_wheel(self, event)
