"""The look the maintainer approved for the style dialogs (canvas board
"Modificar estilo de cota", ADR 0059 delivery 8b): framed groups with the
title in the frame, one column of labels, fields no wider than what they
hold, numbers with a pair of steps, and the page chosen marked in orange.

Colors come from the palette, so both themes have it."""

import math
from collections.abc import Callable

from PySide6.QtCore import QModelIndex, QPersistentModelIndex, QPointF, QRect, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetricsF,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPalette,
    QPen,
    QPolygonF,
    QWheelEvent,
)
from PySide6.QtWidgets import (
    QAbstractSpinBox,
    QCheckBox,
    QComboBox,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLayout,
    QPushButton,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionButton,
    QStyleOptionSpinBox,
    QStyleOptionViewItem,
    QVBoxLayout,
    QWidget,
)

from arqstudiocad.ui.app_style import Dropdown
from arqstudiocad.ui.number_format import format_number, parse_number

#: The house orange, and a darker one that reads on a white ground.
ACCENT = "#FF8A1F"
ACCENT_ON_LIGHT = "#B85A00"

#: Widths in pixels: the labels' column, a list, a number.
LABEL, LIST, NUMBER = 190, 168, 98
#: A list grows to its longest row up to this.
LIST_MOST = 250


def accent(palette: QPalette) -> QColor:
    """The house orange as it reads on ``palette``'s fields."""
    dark = palette.base().color().lightness() < 128
    return QColor(ACCENT if dark else ACCENT_ON_LIGHT)


def dialog_sheet(palette: QPalette, text_height: int) -> str:
    """The style sheet of a dialog of this look, for text ``text_height``
    pixels tall."""
    window, button, base = (
        palette.window().color().name(),
        palette.button().color().name(),
        palette.base().color().name(),
    )
    text, line = palette.windowText().color().name(), palette.mid().color().name()
    muted = palette.placeholderText().color().name()
    # A page not chosen: read easily, and still told from the one that is.
    ink, ground = palette.windowText().color(), palette.window().color()
    quiet = QColor.fromRgbF(
        0.72 * ink.redF() + 0.28 * ground.redF(),
        0.72 * ink.greenF() + 0.28 * ground.greenF(),
        0.72 * ink.blueF() + 0.28 * ground.blueF(),
    ).name()
    chosen = palette.highlight().color().name()
    faint = palette.color(QPalette.ColorGroup.Disabled, QPalette.ColorRole.WindowText).name()
    half = text_height // 2
    return f"""
QGroupBox {{
    border: 1px solid {line}; margin-top: {half}px; padding-top: {half}px;
}}
QGroupBox::title {{
    subcontrol-origin: margin; subcontrol-position: top left;
    left: 10px; padding: 0 4px; background: {window}; color: {text};
}}
QTabBar::tab {{
    background: {button}; color: {quiet}; border: 1px solid {line};
    border-bottom: 2px solid {line}; padding: 5px 12px; margin-right: 2px;
}}
QTabBar::tab:hover:!selected {{ color: {text}; }}
QTabBar::tab:selected {{
    background: {window}; color: {text}; border-bottom: 2px solid {accent(palette).name()};
}}
QTabBar::tab:disabled {{
    background: {window}; color: {faint}; border: 1px dashed {line};
    border-bottom: 2px solid transparent;
}}
QComboBox {{
    background: {button}; color: {text}; border: 1px solid {line}; padding: 3px 8px;
}}
QComboBox::drop-down {{ border: none; width: 22px; }}
QComboBox:hover, QComboBox:focus {{ border-color: {chosen}; }}
QComboBox:disabled {{ color: {faint}; }}
QLineEdit {{
    background: {base}; color: {text}; border: 1px solid {line}; padding: 3px 7px;
}}
QLineEdit:focus {{ border-color: {chosen}; }}
QAbstractSpinBox QLineEdit {{ background: transparent; border: none; padding: 0; }}
QAbstractSpinBox QLineEdit:disabled {{ color: {faint}; }}
QCheckBox, QRadioButton {{ spacing: 6px; }}
QCheckBox::indicator, QRadioButton::indicator, QListWidget::indicator {{
    width: 11px; height: 11px; background: {base}; border: 1px solid {muted};
}}
QRadioButton::indicator {{ border-radius: 6px; }}
QCheckBox::indicator:checked, QRadioButton::indicator:checked,
QListWidget::indicator:checked {{
    background: {chosen}; border-color: {muted};
}}
QCheckBox:focus, QRadioButton:focus {{ color: {accent(palette).name()}; }}
QPushButton {{
    background: {button}; color: {text}; border: 1px solid {line};
    padding: 6px 16px; min-width: 48px;
}}
QPushButton:checked {{ border-color: {accent(palette).name()}; }}
QPushButton:default {{ border-color: {accent(palette).name()}; }}
QPushButton:hover, QPushButton:focus {{ border-color: {chosen}; }}
QPushButton:pressed {{ background: {chosen}; }}
QPushButton:disabled {{ color: {faint}; }}
"""


def step_of(value: float) -> float:
    """How much a step changes ``value``: a tenth of its size (0.1 from 1
    to 10, 1 from 10 to 100), never less than 0.01."""
    size = abs(value)
    if size < 0.1:
        return 0.01
    # The epsilon: log10(1000) is 2.9999999999999996.
    return 10.0 ** (math.floor(math.log10(size) + 1e-9) - 1)


class NumberField(QAbstractSpinBox):
    """A number typed as everywhere (:mod:`number_format`, its digits kept
    as typed) or changed with its two arrows, ↑, ↓ or the wheel once it
    has the focus. Never under ``least`` when given one, never 0 with
    ``zero`` False. What it holds is its ``lineEdit()``'s text, whose
    ``textEdited`` tells of a step too."""

    def __init__(
        self, least: float | None = 0.0, zero: bool = True, parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self._least = least
        self._zero = zero
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)  # not by the wheel
        self.setAccelerated(True)
        self.lineEdit().textChanged.connect(lambda _text: self.update())

    def _stepped(self, up: bool) -> float | None:
        """The value a step away, None if there is none."""
        value = parse_number(self.lineEdit().text())
        if value is None:
            return None
        stepped = float(f"{value + (step_of(value) if up else -step_of(value)):.12g}")
        if self._least is not None and stepped < self._least:
            stepped = self._least
        if stepped == value or (stepped == 0 and not self._zero):
            return None
        return stepped

    def stepEnabled(self) -> QAbstractSpinBox.StepEnabledFlag:  # noqa: N802 (Qt's name)
        flags = QAbstractSpinBox.StepEnabledFlag.StepNone
        if self._stepped(up=True) is not None:
            flags |= QAbstractSpinBox.StepEnabledFlag.StepUpEnabled
        if self._stepped(up=False) is not None:
            flags |= QAbstractSpinBox.StepEnabledFlag.StepDownEnabled
        return flags

    def stepBy(self, steps: int) -> None:  # noqa: N802 (Qt's name)
        for _ in range(abs(steps)):
            value = self._stepped(steps > 0)
            if value is None:
                break
            self.lineEdit().setText(format_number(value))
        self.lineEdit().textEdited.emit(self.lineEdit().text())

    def wheelEvent(self, event: QWheelEvent) -> None:  # noqa: N802 (Qt's name)
        if self.hasFocus():
            super().wheelEvent(event)
        else:
            event.ignore()

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802 (Qt's name)
        painter = QPainter(self)
        palette = self.palette()
        painter.fillRect(self.rect(), palette.base())
        edge = QPalette.ColorRole.Highlight if self.hasFocus() else QPalette.ColorRole.Mid
        painter.setPen(QPen(palette.color(edge), 1))
        painter.drawRect(self.rect().adjusted(0, 0, -1, -1))
        option = QStyleOptionSpinBox()
        self.initStyleOption(option)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        steps = self.stepEnabled()
        for sub, flag, tip in (
            (QStyle.SubControl.SC_SpinBoxUp, QAbstractSpinBox.StepEnabledFlag.StepUpEnabled, -2),
            (QStyle.SubControl.SC_SpinBoxDown, QAbstractSpinBox.StepEnabledFlag.StepDownEnabled, 2),
        ):
            rect: QRect = self.style().subControlRect(
                QStyle.ComplexControl.CC_SpinBox, option, sub, self
            )
            on = self.isEnabled() and bool(steps & flag)
            under = on and self.underMouse() and option.activeSubControls == sub
            role = QPalette.ColorRole.Text if under else QPalette.ColorRole.PlaceholderText
            painter.setBrush(palette.color(role) if on else palette.mid().color())
            x, y = QRect(rect).center().x() + 0.5, QRect(rect).center().y() + 0.5
            painter.drawPolygon(
                QPolygonF(
                    [QPointF(x - 3, y - tip / 2), QPointF(x + 3, y - tip / 2), QPointF(x, y + tip)]
                )
            )
        painter.end()


class Choice(Dropdown):
    """A dropdown with a plain arrow: a style sheet draws its field alone."""

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802 (Qt's name)
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        group = QPalette.ColorGroup.Active if self.isEnabled() else QPalette.ColorGroup.Disabled
        painter.setBrush(self.palette().color(group, QPalette.ColorRole.ButtonText))
        x, y = self.width() - 12.0, self.height() / 2
        painter.drawPolygon(
            QPolygonF([QPointF(x - 4, y - 2), QPointF(x + 4, y - 2), QPointF(x, y + 3)])
        )
        painter.end()


def row_of(choice: QComboBox, data: object) -> int:
    """The row whose data is ``data``, or the first one. ``findData`` finds an
    object only when it is the same one, not when it is equal."""
    return next((row for row in range(choice.count()) if choice.itemData(row) == data), 0)


class Check(QCheckBox):
    """A check box whose filled square has its tick: a style sheet draws
    the square alone."""

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802 (Qt's name)
        super().paintEvent(event)
        if not self.isChecked():
            return
        option = QStyleOptionButton()
        self.initStyleOption(option)
        box = self.style().subElementRect(QStyle.SubElement.SE_CheckBoxIndicator, option, self)
        painter = QPainter(self)
        draw_tick(painter, box, self.palette())
        painter.end()


def draw_tick(painter: QPainter, box: QRect, palette: QPalette) -> None:
    """The tick of a filled square."""
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(QPen(palette.highlightedText().color(), 1.6))
    at = QPointF(box.topLeft())
    w, h = box.width(), box.height()
    painter.drawPolyline(
        QPolygonF(
            [
                at + QPointF(w * 0.24, h * 0.52),
                at + QPointF(w * 0.43, h * 0.71),
                at + QPointF(w * 0.77, h * 0.31),
            ]
        )
    )
    painter.restore()


class Ticks(QStyledItemDelegate):
    """The rows of a list whose squares have their tick too."""

    def paint(
        self,
        painter: QPainter,
        option: QStyleOptionViewItem,
        index: QModelIndex | QPersistentModelIndex,
    ) -> None:
        super().paint(painter, option, index)
        # An item says it as a number, whatever it was given.
        if index.data(Qt.ItemDataRole.CheckStateRole) in (2, Qt.CheckState.Checked):
            now = QStyleOptionViewItem(option)
            self.initStyleOption(now, index)
            style = now.widget.style()
            which = QStyle.SubElement.SE_ItemViewItemCheckIndicator
            box = style.subElementRect(which, now, now.widget)
            draw_tick(painter, box, now.palette)


class Fieldset(QGroupBox):
    """A framed group: rows of a label and its field, and lines of checks
    or radio buttons."""

    def __init__(self, title: str, parent: QWidget | None = None) -> None:
        super().__init__(title, parent)
        self.labels: list[QLabel] = []
        self._column = QVBoxLayout(self)
        self._column.setContentsMargins(10, 8, 10, 8)
        self._column.setSpacing(6)

    def field(self, text: str, widget: QWidget, *more: QWidget) -> None:
        """A row: ``text`` in the labels' column, then ``widget`` and what
        goes with it."""
        label = QLabel(text, self)
        label.setBuddy(widget)
        self.labels.append(label)
        row = QHBoxLayout()
        row.setSpacing(8)
        row.addWidget(label)
        for each in (widget, *more):
            row.addWidget(each)
        row.addStretch(1)
        self._column.addLayout(row)

    def line(self, *widgets: QWidget, title: str = "") -> None:
        """``widgets`` one after another, after ``title`` when given."""
        row = QHBoxLayout()
        row.setSpacing(16)
        if title:
            row.addWidget(QLabel(title, self))
        for widget in widgets:
            row.addWidget(widget)
        row.addStretch(1)
        self._column.addLayout(row)

    def add(self, item: QWidget | QLayout) -> None:
        """``item`` across the group."""
        if isinstance(item, QLayout):
            self._column.addLayout(item)
        else:
            self._column.addWidget(item)


def align(
    dialog: QWidget, widest: Callable[[QWidget], int] | None = None, label_width: int = LABEL
) -> None:
    """Gives every :class:`Fieldset` of ``dialog`` the same column of
    labels, at least ``label_width`` wide, and its fields their widths, at
    least the mockup's; called once they are filled."""
    hint = widest or (lambda widget: widget.sizeHint().width())
    labels = [label for box in dialog.findChildren(Fieldset) for label in box.labels]
    lists = [w for label in labels if isinstance(w := label.buddy(), QComboBox)]
    for widget in (*labels, *lists):
        widget.ensurePolished()
    column = max([label_width, *map(hint, labels)])
    for label in labels:
        label.setFixedWidth(column)
    width = min(LIST_MOST, max([LIST, *map(hint, lists)]))
    for combo in lists:
        combo.setFixedWidth(width)
    for number in dialog.findChildren(NumberField):
        number.setFixedWidth(NUMBER)
        number.setFixedHeight(max(24, number.fontMetrics().height() + 9))


def small(button: QPushButton, width: int, height: int) -> None:
    """Makes ``button`` that size: the sheet's are as wide as a word."""
    # Within its border, and in the sheet, which goes over any other size.
    wide, high = width - 2, height - 2
    button.setStyleSheet(
        f"QPushButton {{ padding: 0; min-width: {wide}px; max-width: {wide}px;"
        f" min-height: {high}px; max-height: {high}px; }}"
    )


def capital_height(font: QFont) -> float:
    """How tall ``font``'s capitals are drawn. A font without Latin letters
    draws another's, which its own metrics know nothing of."""
    capital = QPainterPath()
    capital.addText(0, 0, font, "H")
    return capital.boundingRect().height() or QFontMetricsF(font).capHeight() or 70.0
