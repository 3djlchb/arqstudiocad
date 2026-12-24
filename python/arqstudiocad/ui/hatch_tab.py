"""The fields of the Hatch tab (ADR 0070 D4), as the mockup the maintainer
approved on 2026-12-24: the patterns, gradients and colors to fill with, and
what the hatch has, which follows its kind. Each shows how the hatch being
made is and changes it at once; what does it is
:class:`~arqstudiocad.ui.hatch_tools.HatchTools`.

Read when a hatch is first made, not at start-up."""

import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from functools import partial
from typing import ClassVar

from PySide6.QtCore import QEvent, QPointF, QRect, QSize, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QImage,
    QKeyEvent,
    QPainter,
    QPaintEvent,
    QPalette,
    QPen,
    QPixmap,
    QPolygonF,
    QResizeEvent,
    QWheelEvent,
)
from PySide6.QtWidgets import (
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLayout,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QPushButton,
    QSizePolicy,
    QStackedLayout,
    QToolButton,
    QVBoxLayout,
    QWidget,
    QWidgetAction,
)

from arqstudiocad.core import CadColor, CadDocument, CadLayerInfo, gradient_shades
from arqstudiocad.hatch_patterns import HatchPattern, pictured_span
from arqstudiocad.hatch_settings import GRADIENTS, MOST_TRANSPARENCY, HatchSettings
from arqstudiocad.i18n import tr
from arqstudiocad.ui.app_style import Dropdown
from arqstudiocad.ui.color_picker import ColorPickerDialog, color_name, remember_color
from arqstudiocad.ui.command_icons import LARGE_ICON, SMALL_ICON, hatch_icon
from arqstudiocad.ui.dialog_look import NumberField, accent
from arqstudiocad.ui.hatch_tools import HatchTools
from arqstudiocad.ui.help_popup import explain
from arqstudiocad.ui.interface_font import section
from arqstudiocad.ui.layers_panel import quick_color_choices, swatch
from arqstudiocad.ui.list_settings import matches
from arqstudiocad.ui.number_format import format_number, parse_number
from arqstudiocad.ui.panel_style import toggle_focus_style
from arqstudiocad.ui.pattern_picture import PatternGallery, around, paint_pattern
from arqstudiocad.ui.pattern_texts import (
    ALL,
    DRAWN,
    MINE,
    alike,
    described,
    gradient_names,
    group_names,
)
from arqstudiocad.ui.popup import popup
from arqstudiocad.ui.ribbon import (
    ROW_GAP,
    LargeButton,
    SmallButton,
    large_height,
)

#: How many cards the strip shows, their size and the gap between them.
CARDS, CARD, CARD_GAP = 5, QSize(58, 70), 4
#: How many are left in a narrow window, and the arrows' width.
FEWEST, STEP = 3, 18
#: The margins at the strip's left and right.
SIDES = (6, 2)
#: How much of what suits a pattern is seen in a card.
CARD_PART = 0.4
#: The gallery's cards' side.
PANEL_CARD = 88
MORE = "more"


# What there is to fill with.


@dataclass(frozen=True, eq=False)
class Fill:
    """Something to fill with, by its ``name``: a pattern, a gradient's name
    in the files, or a color, None for the current one."""

    name: str
    says: str
    group: str
    value: HatchPattern | str | CadColor | None


def fills(tools: HatchTools, settings: HatchSettings, document: CadDocument) -> list[Fill]:
    """What the hatch can be filled with, being of the kind it is."""
    if settings.kind == "gradient":
        names = gradient_names()
        return [Fill(name, names[name], ALL, name) for name in GRADIENTS]
    if settings.kind == "solid":
        colors: list[CadColor | None] = [None, CadColor.by_layer(), *quick_color_choices()]
        if settings.color is not None and settings.color not in colors:
            colors.append(settings.color)
        return [Fill(color_says(color), color_says(color), ALL, color) for color in colors]
    return [Fill(p.name, described(p), group, p) for group, p in tools.offered]


def filling(settings: HatchSettings) -> object:
    """What it is filled with now, as :attr:`Fill.value`."""
    if settings.kind == "gradient":
        return settings.gradient
    if settings.kind == "solid":
        return settings.color
    return settings.pattern if settings.kind == "pattern" else MORE


def is_filled(fill: Fill, settings: HatchSettings) -> bool:
    """Whether ``fill`` is what it is filled with."""
    now = filling(settings)
    if isinstance(fill.value, HatchPattern):
        return isinstance(now, HatchPattern) and now.name.upper() == fill.value.name.upper()
    return bool(fill.value == now)


def color_says(color: CadColor | None) -> str:
    """The name of a color of the lists; None is the current one."""
    return tr("Current color") if color is None else color_name(color)


def title_of(settings: HatchSettings) -> str:
    """What the hatch is filled with, the group's name."""
    if settings.kind == "gradient":
        return tr("Gradient: {name}", name=gradient_names()[settings.gradient])
    if settings.kind == "solid" and settings.color is None:
        return color_says(None)
    if settings.kind == "solid":
        return tr("Color: {name}", name=color_says(settings.color))
    if settings.kind == "lines" or settings.pattern is None:
        return tr("Lines")
    return described(settings.pattern)


def layer_of(settings: HatchSettings, document: CadDocument) -> CadLayerInfo:
    """The layer the hatch goes to."""
    current = document.current_layer
    layers = [] if settings.layer is None else document.get_layers(count_objects=False)
    return next((layer for layer in layers if layer.name == settings.layer), current)


def seen_color(color: CadColor | None, settings: HatchSettings, document: CadDocument) -> QColor:
    """``color`` as the hatch would have it: ByLayer is its layer's."""
    if color is None:
        color = document.current_color
    if color.kind == "bylayer":
        color = layer_of(settings, document).color
    return QColor(*color.display_rgb())


def gradient_picture(name: str, colors: Sequence[QColor], centered: bool, size: QSize) -> QImage:
    """The gradient called ``name`` in an image of ``size`` pixels."""
    width, height = size.width(), size.height()
    shades = gradient_shades(name, 0.0, centered, width, height)
    if shades is None:
        return QImage()
    # Each shade is a place between the two colors: a palette of 256.
    image = QImage(shades, width, height, width, QImage.Format.Format_Indexed8)
    first, second = colors

    def between(at: float) -> int:
        return QColor(
            *(
                round(a + (b - a) * at)
                for a, b in zip(first.getRgb()[:3], second.getRgb()[:3], strict=True)  # type: ignore[index]
            )
        ).rgb()

    image.setColorTable([between(each / 255) for each in range(256)])
    return image.convertToFormat(QImage.Format.Format_RGB32)


def card(
    fill: Fill,
    settings: HatchSettings,
    document: CadDocument,
    size: QSize,
    palette: QPalette,
    ratio: float,
) -> QPixmap:
    """The picture of ``fill``."""
    picture = QPixmap(size * ratio)
    picture.setDevicePixelRatio(ratio)
    picture.fill(palette.base().color())
    painter = QPainter(picture)
    rect = QRect(QPointF(0, 0).toPoint(), size)
    if isinstance(fill.value, HatchPattern):
        span = pictured_span(fill.value.lines) * CARD_PART * size.width() / CARD.width()
        paint_pattern(painter, rect, fill.value, span, palette.text().color())
    elif isinstance(fill.value, str):
        colors = [QColor(*color.display_rgb()) for color in settings.colors]
        painter.drawImage(
            rect, gradient_picture(fill.value, colors, settings.centered, picture.size())
        )
    else:
        painter.fillRect(rect, seen_color(fill.value, settings, document))
    painter.end()
    return picture


# The gallery.


class _Step(QToolButton):
    """A narrow button of the gallery: an arrow, over a line when it opens
    the whole gallery."""

    def __init__(self, up: bool, opens: bool = False) -> None:
        super().__init__()
        self._up, self._opens = up, opens
        self.setAutoRaise(True)
        self.setFixedWidth(STEP)

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802 (Qt API)
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        group = QPalette.ColorGroup.Active if self.isEnabled() else QPalette.ColorGroup.Disabled
        ink = self.palette().color(group, QPalette.ColorRole.ButtonText)
        middle = QPointF(self.width() / 2, self.height() / 2 - (2 if self._opens else 0))
        tip = -2 if self._up else 2
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(ink)
        painter.drawPolygon(
            QPolygonF([middle + QPointF(x, y) for x, y in ((-4, -tip), (4, -tip), (0, tip))])
        )
        if self._opens:
            painter.setPen(QPen(ink, 1))
            y = round(middle.y()) + 5.5
            painter.drawLine(QPointF(middle.x() - 4, y), QPointF(middle.x() + 4, y))
        painter.end()


class _Card(QToolButton):
    """One of the strip's: its picture, framed when it is the one."""

    def __init__(self) -> None:
        super().__init__()
        self.setCheckable(True)
        self.setFixedSize(CARD)
        self.fill: Fill | None = None
        self.picture = QPixmap()
        explain(self, "hatch:card")

    def help_note(self) -> str:
        """A pattern's name in the files, for its popup."""
        fill = self.fill
        return fill.name if fill is not None and isinstance(fill.value, HatchPattern) else ""

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802 (Qt API)
        painter = QPainter(self)
        painter.drawPixmap(0, 0, self.picture)
        palette = self.palette()
        lit = self.isChecked() or self.hasFocus()
        edge = accent(palette) if lit else palette.mid().color()
        if self.underMouse() and not lit:
            edge = palette.text().color()
        wide = 2 if self.isChecked() else 1
        painter.setPen(QPen(edge, wide))
        inset = wide // 2
        painter.drawRect(self.rect().adjusted(inset, inset, -1, -1))
        painter.end()


class Gallery(QWidget):
    """Five of what there is to fill with, or as many as a narrow window has
    room for, the rest by rows with its arrows and the wheel; the last button
    opens all of them."""

    #: What the hatch is filled with changed: the group's name.
    titled = Signal(str)

    def __init__(self, tools: HatchTools) -> None:
        super().__init__()
        self._tools = tools
        self.setObjectName("hatch_gallery")
        self._fills: list[Fill] = []
        #: How many are in a row; what the fills were made for.
        self.room = CARDS
        self._made_for: object = None
        self._shown: object = None
        self.row = 0
        self._title = ""
        self.cards = [_Card() for _ in range(CARDS)]
        self.panel: FillPanel | None = None
        layout = QHBoxLayout(self)
        layout.setContentsMargins(SIDES[0], 0, SIDES[1], 0)
        layout.setSpacing(CARD_GAP)
        for each in self.cards:
            each.clicked.connect(partial(self._pick, each))
            layout.addWidget(each)
        layout.addStretch(1)
        layout.setSizeConstraint(QLayout.SizeConstraint.SetNoConstraint)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        self.up, self.down, self.more = _Step(True), _Step(False), _Step(False, opens=True)
        self.up.setObjectName("hatch_gallery_up")
        self.down.setObjectName("hatch_gallery_down")
        self.more.setObjectName("hatch_gallery_more")
        steps = QVBoxLayout()
        steps.setSpacing(1)
        for button, does in (
            (self.up, partial(self.turn, -1)),
            (self.down, partial(self.turn, 1)),
            (self.more, self.open),
        ):
            button.clicked.connect(partial(_plainly, does))
            explain(button, button.objectName().replace("hatch_gallery_", "hatch:"))
            steps.addWidget(button)
        layout.addLayout(steps)
        tools.refreshed.connect(self.refresh)
        self.retranslate()

    def retranslate(self) -> None:
        for button, name in (
            (self.up, tr("Previous Row")),
            (self.down, tr("Next Row")),
            (self.more, tr("Open the Gallery")),
        ):
            button.setAccessibleName(name)
        self._made_for = self._shown = None
        self._title = ""
        self.refresh()

    def parts(self) -> list[QWidget]:
        """What it is made of, each with its popup."""
        return [*self.cards, self.up, self.down, self.more]

    def _wide(self, cards: int) -> int:
        """How wide it is with so many cards."""
        return sum(SIDES) + cards * (CARD.width() + CARD_GAP) + STEP

    def sizeHint(self) -> QSize:  # noqa: N802 (Qt API)
        return QSize(self._wide(CARDS), CARD.height())

    def minimumSizeHint(self) -> QSize:  # noqa: N802 (Qt API)
        return QSize(self._wide(FEWEST), CARD.height())

    def resizeEvent(self, event: QResizeEvent) -> None:  # noqa: N802 (Qt API)
        super().resizeEvent(event)
        room = next((n for n in range(CARDS, FEWEST, -1) if self._wide(n) <= self.width()), FEWEST)
        if room != self.room:
            first = self.row * self.room
            self.room = room
            self.row = first // room
            self._show()

    @property
    def last_row(self) -> int:
        return max(0, math.ceil(len(self._fills) / self.room) - 1)

    def refresh(self) -> None:
        """Shows what there is to fill with, and what the hatch has."""
        making = self._tools.making
        if making is None:
            return
        settings, document = making.settings, making.document
        made_for = (self._tools.kind, self._tools.offered, settings.color, document.id)
        if made_for != self._made_for:
            self._made_for, now = made_for, filling(settings)
            self._fills = fills(self._tools, settings, document)
            self._to(now)
        elif filling(settings) != self._filled:
            self._to(filling(settings))
        self._show()
        title = title_of(settings)
        if title != self._title:
            self._title = title
            self.titled.emit(title)

    def _to(self, now: object) -> None:
        """Turns to the row of what the hatch has."""
        self._filled = now
        making = self._tools.making
        assert making is not None
        at = next((n for n, f in enumerate(self._fills) if is_filled(f, making.settings)), 0)
        self.row = at // self.room

    def turn(self, by: int) -> None:
        """Shows the row ``by`` after."""
        self.row = max(0, min(self.last_row, self.row + by))
        self._show()

    def _show(self) -> None:
        making = self._tools.making
        if making is None:
            return
        settings, document = making.settings, making.document
        self.row = min(self.row, self.last_row)
        self.up.setEnabled(self.row > 0)
        self.down.setEnabled(self.row < self.last_row)
        seen = self._fills[self.row * self.room :][: self.room]
        palette, ratio = self.palette(), self.devicePixelRatioF()
        drawn = (
            tuple(seen),
            layer_of(settings, document).color,
            settings.colors,
            settings.centered,
            palette.base().color().rgb(),
            ratio,
            document.id,
        )
        for n, each in enumerate(self.cards):
            each.setVisible(n < len(seen))
            each.fill = seen[n] if n < len(seen) else None
            if each.fill is None:
                continue
            if drawn != self._shown:
                each.picture = card(each.fill, settings, document, CARD, palette, ratio)
                each.setAccessibleName(each.fill.says)
            each.setChecked(is_filled(each.fill, settings))
            each.update()
        self._shown = drawn

    def _pick(self, clicked: _Card, _checked: bool = False) -> None:
        if clicked.fill is not None:
            choose(self._tools, clicked.fill)
        self._tools.leave()

    def open(self) -> None:
        """All of them: the panel of patterns or gradients; for a color, the
        window that takes any."""
        making = self._tools.making
        if making is None:
            return
        if self._tools.kind == "solid":
            color = ask_color(self, making.settings.color, making.document)
            if color is not None:
                self._tools.change(color=color)
            return
        if self.panel is None:
            self.panel = FillPanel(self._tools, self)
        self.panel.prepare(self._fills)
        popup(self.panel, self.mapToGlobal(self.rect().bottomLeft()))
        self.panel.search.setFocus()

    def wheelEvent(self, event: QWheelEvent) -> None:  # noqa: N802 (Qt API)
        steps = event.angleDelta().y()
        if steps:
            self.turn(-1 if steps > 0 else 1)
        event.accept()

    def changeEvent(self, event: QEvent) -> None:  # noqa: N802 (Qt API)
        super().changeEvent(event)
        if event.type() == QEvent.Type.PaletteChange:
            self._show()


def _plainly(does: Callable[[], None], _checked: bool = False) -> None:
    does()


def choose(tools: HatchTools, fill: Fill) -> None:
    """Fills with ``fill``."""
    if isinstance(fill.value, HatchPattern):
        tools.choose(fill.value)
    elif isinstance(fill.value, str):
        tools.change(gradient=fill.value)
    else:
        tools.change(color=fill.value)


class _FillGallery(PatternGallery):
    """The panel's cards: patterns, or gradients in the hatch's colors."""

    def __init__(self, tools: HatchTools, parent: QWidget) -> None:
        super().__init__(parent, PANEL_CARD)
        self._tools = tools

    def picture_key(self, thing: object) -> object:
        making = self._tools.making
        return None if making is None else (making.settings.colors, making.settings.centered)

    def picture(self, thing: object, size: QSize, palette: QPalette, ratio: float) -> QPixmap:
        making = self._tools.making
        assert isinstance(thing, Fill) and making is not None
        return card(thing, making.settings, making.document, size, palette, ratio)


class FillPanel(QMenu):
    """Everything there is to fill with, searched and by groups; a click on
    one takes it and closes the panel."""

    def __init__(self, tools: HatchTools, parent: QWidget) -> None:
        super().__init__(parent)
        section(self, "ribbon")
        self.setObjectName("hatch_gallery_panel")
        self._tools = tools
        self._fills: list[Fill] = []
        body = QWidget()
        body.setFixedSize(740, 506)
        column = QVBoxLayout(body)
        column.setContentsMargins(10, 10, 10, 10)
        column.setSpacing(8)
        self.search = QLineEdit()
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(lambda _text: self.refresh())
        self.count = QLabel()
        top = QHBoxLayout()
        top.setSpacing(10)
        top.addWidget(self.search, 1)
        top.addWidget(self.count)
        column.addLayout(top)
        self.groups = QListWidget()
        self.groups.setFixedWidth(196)
        self.groups.currentItemChanged.connect(lambda *_items: self.refresh())
        self.gallery = _FillGallery(tools, body)
        self.gallery.itemClicked.connect(lambda _item: self.take())
        self.gallery.itemActivated.connect(lambda _item: self.take())
        self.nothing = QLabel()
        self.nothing.setAlignment(Qt.AlignmentFlag.AlignCenter)
        middle = QHBoxLayout()
        middle.setSpacing(10)
        middle.addWidget(self.groups)
        middle.addWidget(self.gallery, 1)
        middle.addWidget(self.nothing, 1)
        column.addLayout(middle, 1)
        self.manager = QPushButton()
        self.manager.setAutoDefault(False)
        self.manager.clicked.connect(self._manage)
        bottom = QHBoxLayout()
        bottom.addWidget(self.manager)
        bottom.addStretch(1)
        column.addLayout(bottom)
        holder = QWidgetAction(self)
        holder.setDefaultWidget(body)
        self.addAction(holder)

    def prepare(self, offered: Sequence[Fill]) -> None:
        """Shows all of ``offered``, what the hatch has chosen."""
        self._fills = list(offered)
        self.search.setPlaceholderText(tr("Search: brick, wood, EARTH…"))
        self.search.setAccessibleName(tr("Search a pattern"))
        self.groups.setAccessibleName(tr("Groups"))
        self.nothing.setText(tr("No pattern with that name in this group."))
        self.manager.setText(tr("Hatch Patterns…"))
        grouped = self._tools.kind == "pattern"
        for part in (self.groups, self.search, self.count, self.manager):
            part.setVisible(grouped)
        titles = group_names() | {MINE: tr("Mine"), DRAWN: tr("In the drawing")}
        self.groups.blockSignals(True)
        self.groups.clear()
        for key in dict.fromkeys((ALL, *(fill.group for fill in self._fills))):
            item = QListWidgetItem(self.groups)
            item.setData(Qt.ItemDataRole.UserRole, key)
            item.setData(
                Qt.ItemDataRole.UserRole + 1,
                tr("All patterns") if key == ALL else titles.get(key, key),
            )
        self.groups.setCurrentRow(0)
        self.groups.blockSignals(False)
        self.search.blockSignals(True)
        self.search.clear()
        self.search.blockSignals(False)
        self.refresh()

    def refresh(self) -> None:
        """Shows those of the group and the search."""
        making, typed = self._tools.making, self.search.text().strip()
        if making is None:
            return
        found: list[tuple[Fill, str]] = []
        for fill in self._fills:
            badge = ""
            if not (matches(fill.name, typed) or matches(fill.says, typed)):
                badge = alike(fill.value, typed) if isinstance(fill.value, HatchPattern) else ""
                if not badge:
                    continue
            found.append((fill, badge))
        for row in range(self.groups.count()):
            item = self.groups.item(row)
            key = item.data(Qt.ItemDataRole.UserRole)
            some = sum(key in (ALL, fill.group) for fill, _badge in found)
            item.setText(f"{item.data(Qt.ItemDataRole.UserRole + 1)}  ({some})")
        at = self.groups.currentItem()
        inside = ALL if at is None else at.data(Qt.ItemDataRole.UserRole)
        shown = [(f, f.says, badge) for f, badge in found if inside in (ALL, f.group)]
        now = next((f.name for f, *_ in shown if is_filled(f, making.settings)), None)
        self.gallery.show_things(shown, now)
        self.count.setText(
            tr("{shown} of {count} patterns", shown=len(shown), count=len(self._fills))
        )
        self.gallery.setVisible(bool(shown))
        self.nothing.setVisible(not shown)

    def take(self) -> None:
        """Fills with the one chosen."""
        fill = self.gallery.thing()
        self.close()
        if isinstance(fill, Fill):
            choose(self._tools, fill)
        self._tools.leave()

    def _manage(self) -> None:
        self.close()
        self._tools.actions["hatch:manager"].trigger()

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802 (Qt API)
        key, at = event.key(), self.focusWidget()
        if at is self.search and key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            # The first found, or the one chosen.
            if self.gallery.thing() is None and self.gallery.count():
                self.gallery.setCurrentRow(0)
            self.take()
            return
        if at is self.search and key == Qt.Key.Key_Down and self.gallery.count():
            if self.gallery.thing() is None:
                self.gallery.setCurrentRow(0)
            self.gallery.setFocus()
            return
        if key == Qt.Key.Key_Escape:
            self.close()
            return
        # The others are the field's or the list's: a menu's own keys would
        # look for an entry that begins so.
        event.accept()


# The fields.


def ask_color(parent: QWidget, now: CadColor | None, document: CadDocument) -> CadColor | None:
    """The color chosen in the window that takes any; None if none was."""
    picker = ColorPickerDialog(now, document=document, parent=parent.window())
    if picker.exec() != ColorPickerDialog.DialogCode.Accepted:
        return None
    chosen = picker.selected_color()
    if isinstance(chosen, CadColor):
        remember_color(chosen)
        return chosen
    return None


class _Mark(QLabel):
    """What stands before a field, which changes with the hatch's kind."""

    def __init__(self) -> None:
        super().__init__()
        self._name = ""
        self.setFixedSize(SMALL_ICON, SMALL_ICON)

    def show_icon(self, name: str) -> None:
        if name != self._name:
            self._name = name
            self._themed()

    def _themed(self) -> None:
        dark = self.palette().window().color().lightness() < 128
        icon = hatch_icon(self._name, "dark" if dark else "light")
        self.setPixmap(icon.pixmap(QSize(SMALL_ICON, SMALL_ICON), self.devicePixelRatioF()))

    def changeEvent(self, event: QEvent) -> None:  # noqa: N802 (Qt API)
        super().changeEvent(event)
        if event.type() == QEvent.Type.PaletteChange:
            self._themed()


class _Field(QWidget):
    """A field of the tab after its picture. It hears the tools while it
    lives."""

    def __init__(self, tools: HatchTools, name: str) -> None:
        super().__init__()
        self.tools = tools
        self.setObjectName(f"hatch_{name}")
        self.mark = _Mark()
        self.row = QHBoxLayout(self)
        self.row.setContentsMargins(2, 0, 0, 0)
        self.row.setSpacing(4)
        self.row.addWidget(self.mark)
        tools.refreshed.connect(self._refreshed)

    def _refreshed(self) -> None:
        if self.tools.making is not None:
            self.refresh(self.tools.making.settings, self.tools.making.document)

    def refresh(self, settings: HatchSettings, document: CadDocument) -> None:
        raise NotImplementedError


class _ListField(_Field):
    """A field that is a list."""

    def __init__(self, tools: HatchTools, name: str, box: Dropdown) -> None:
        super().__init__(tools, name)
        self.list = box
        self.list.setIconSize(QSize(14, 14))
        self.setFocusProxy(self.list)
        self.list.activated.connect(self._chosen)
        self.row.addWidget(self.list, 1)
        self._rows: object = None
        self.retranslate()

    def retranslate(self) -> None:
        self._rows = None
        self._refreshed()

    def _chosen(self, index: int) -> None:
        self.choose(self.list.itemData(index))
        # As it is when nothing was chosen in the colors' window.
        self._refreshed()
        self.tools.leave()

    def choose(self, value: object) -> None:
        raise NotImplementedError


class ColorField(_ListField):
    """The hatch's ``color``: the pattern's or the solid's, or a gradient's
    first; or its ``second_color``: the one behind the pattern, or the
    gradient's second. A solid has no other."""

    def __init__(self, tools: HatchTools, part: str) -> None:
        self._second = part == "second_color"
        self._part = part
        box = (
            Dropdown("ribbon.hatch_second_color")
            if self._second
            else Dropdown("ribbon.hatch_color")
        )
        super().__init__(tools, part, box)

    def _name(self) -> str:
        if self.tools.kind == "gradient":
            return tr("Second color") if self._second else tr("First color")
        return tr("Background color") if self._second else tr("Color")

    def _color(self, settings: HatchSettings) -> CadColor | None:
        if settings.kind == "gradient":
            return settings.colors[self._second]
        return settings.background if self._second else settings.color

    def refresh(self, settings: HatchSettings, document: CadDocument) -> None:
        kind, now = self.tools.kind, self._color(settings)
        solid = kind == "solid"
        self.list.setEnabled(not (solid and self._second))
        self.mark.show_icon(f"{self._part}:{'pattern' if solid and self._second else kind}")
        self.setAccessibleName(self._name())
        self.list.setAccessibleName(self._name())
        plain: list[CadColor | None] = []
        if kind != "gradient":
            plain = [None] if self._second else [None, CadColor.by_layer(), CadColor.by_block()]
        colors = [*plain, *quick_color_choices()]
        if now is not None and now not in colors:
            colors.append(now)
        rows = (kind, colors, settings.layer, document.id)
        if rows != self._rows:
            self._rows = rows
            self.list.clear()
            for color in colors:
                if color is None and self._second:
                    self.list.addItem(tr("None"), None)
                    continue
                seen = seen_color(color, settings, document)
                icon = swatch(CadColor.from_rgb(seen.red(), seen.green(), seen.blue()))
                self.list.addItem(icon, color_says(color), color)
            self.list.addItem(tr("More colors…"), MORE)
        self.list.setCurrentIndex(colors.index(now))

    def choose(self, value: object) -> None:
        making = self.tools.making
        if making is None:
            return
        settings = making.settings
        if value == MORE:
            value = ask_color(self, self._color(settings), making.document)
            if value is None:
                return
        assert value is None or isinstance(value, CadColor)
        if settings.kind == "gradient":
            assert value is not None
            first, second = settings.colors
            self.tools.change(colors=(first, value) if self._second else (value, second))
        elif self._second:
            self.tools.change(background=value)
        else:
            self.tools.change(color=value)


class LayerField(_ListField):
    """The layer the hatch goes to."""

    def __init__(self, tools: HatchTools) -> None:
        super().__init__(tools, "layer", Dropdown("ribbon.hatch_layer"))

    def refresh(self, settings: HatchSettings, document: CadDocument) -> None:
        self.mark.show_icon(f"layer:{self.tools.kind}")
        self.setAccessibleName(tr("Layer"))
        self.list.setAccessibleName(tr("Layer"))
        layers = document.get_layers(count_objects=False)
        rows = [(layer.id, layer.name, layer.color) for layer in layers]
        if rows != self._rows:
            self._rows = rows
            self.list.clear()
            self.list.addItem(tr("Current layer"), None)
            for layer in layers:
                self.list.addItem(swatch(layer.color), layer.name, layer.name)
        names = [None, *(layer.name for layer in layers)]
        self.list.setCurrentIndex(names.index(settings.layer) if settings.layer in names else 0)

    def choose(self, value: object) -> None:
        self.tools.change(layer=value)


class _Number(NumberField):
    """A number of the ribbon: Enter goes back to the drawing, Esc too, with
    what there was."""

    entered = Signal()
    given_up = Signal()

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802 (Qt API)
        if event.key() == Qt.Key.Key_Escape:
            self.given_up.emit()
            event.accept()
            return
        super().keyPressEvent(event)
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.entered.emit()
            event.accept()


class _Turning(_Number):
    """An angle: its arrows go around the circle one degree by one."""

    def _stepped(self, up: bool) -> float | None:
        value = parse_number(self.lineEdit().text())
        return None if value is None else around(value + (1 if up else -1))


class _NumberControl(_Field):
    """A field that is a number: what is typed is seen in the drawing as it
    is typed, as long as it is one."""

    def __init__(self, tools: HatchTools, name: str, field: _Number, after: str = "") -> None:
        super().__init__(tools, name)
        self.field = field
        self.setFocusProxy(field)
        self.row.addWidget(field, 1)
        if after:
            unit = QLabel(after)
            self.row.setSpacing(3)
            self.row.addWidget(unit)
        #: What there was when the typing began; None while nothing is typed.
        self._before: tuple[float | None] | None = None
        field.lineEdit().textEdited.connect(self._typed)
        field.editingFinished.connect(self._done)
        field.entered.connect(tools.leave_now)
        field.given_up.connect(self._give_up)
        self.retranslate()

    def retranslate(self) -> None:
        self.setAccessibleName(self.name())
        self.field.setAccessibleName(self.name())
        self._refreshed()

    def refresh(self, settings: HatchSettings, document: CadDocument) -> None:
        self.setAccessibleName(self.name())
        self.field.setAccessibleName(self.name())
        self.mark.show_icon(self.icon())
        self.field.setEnabled(self.usable(settings))
        self.field.lineEdit().setPlaceholderText(self.instead(settings, document))
        if self._before is None:
            value = self.value(settings, document)
            self.field.lineEdit().setText("" if value is None else format_number(value))

    def _typed(self, text: str) -> None:
        making = self.tools.making
        if making is None:
            return
        if self._before is None:
            self._before = (self.value(making.settings, making.document),)
        if not text.strip():
            if self.EMPTY:
                self.put(None)
            return
        value = parse_number(text)
        if value is not None and math.isfinite(value) and self.takes(value):
            self.put(value)

    def _done(self) -> None:
        self._before = None
        self._refreshed()

    def _give_up(self) -> None:
        if self._before is not None:
            (before,) = self._before
            self._before = None
            self.put(before)
        self._refreshed()
        self.tools.leave()

    #: Whether it may be left empty.
    EMPTY: ClassVar[bool] = False

    def name(self) -> str:
        raise NotImplementedError

    def icon(self) -> str:
        raise NotImplementedError

    def usable(self, settings: HatchSettings) -> bool:
        return True

    def instead(self, settings: HatchSettings, document: CadDocument) -> str:
        """What it says while it is empty."""
        return ""

    def value(self, settings: HatchSettings, document: CadDocument) -> float | None:
        raise NotImplementedError

    def takes(self, value: float) -> bool:
        raise NotImplementedError

    def put(self, value: float | None) -> None:
        raise NotImplementedError


class PercentField(_NumberControl):
    """How transparent the hatch is, in percent, or only the color behind
    its pattern; empty, as its layer, or as the pattern over it."""

    EMPTY = True

    def __init__(self, tools: HatchTools, part: str) -> None:
        self._part = part
        super().__init__(tools, part, _Number(), "%")

    @property
    def _behind(self) -> bool:
        return self._part == "background_transparency"

    def name(self) -> str:
        return tr("Transparency of the background") if self._behind else tr("Transparency")

    def icon(self) -> str:
        return self._part if self._behind else f"transparency:{self.tools.kind}"

    def usable(self, settings: HatchSettings) -> bool:
        return not self._behind or (
            settings.kind in ("pattern", "lines") and settings.background is not None
        )

    def instead(self, settings: HatchSettings, document: CadDocument) -> str:
        if self._behind and settings.transparency is not None:
            return str(settings.transparency)
        return layer_of(settings, document).transparency.rstrip("%")

    def value(self, settings: HatchSettings, document: CadDocument) -> float | None:
        return settings.background_transparency if self._behind else settings.transparency

    def takes(self, value: float) -> bool:
        return 0 <= value <= MOST_TRANSPARENCY and value == int(value)

    def put(self, value: float | None) -> None:
        self.tools.change(**{self._part: None if value is None else int(value)})


class AngleField(_NumberControl):
    """How much the pattern, or the gradient, is turned, in degrees."""

    def __init__(self, tools: HatchTools) -> None:
        super().__init__(tools, "angle", _Turning(None), "°")

    def name(self) -> str:
        return tr("Angle")

    def icon(self) -> str:
        return "angle"

    def usable(self, settings: HatchSettings) -> bool:
        return settings.kind != "solid"

    def value(self, settings: HatchSettings, document: CadDocument) -> float | None:
        return around(math.degrees(settings.angle))

    def takes(self, value: float) -> bool:
        return True

    def put(self, value: float | None) -> None:
        assert value is not None
        self.tools.change(angle=math.radians(value))


class ScaleField(_NumberControl):
    """How large the pattern is; how far apart the lines are, of a hatch of
    lines."""

    def __init__(self, tools: HatchTools) -> None:
        super().__init__(tools, "scale", _Number(zero=False))

    def _lines(self) -> bool:
        making = self.tools.making
        return making is not None and making.settings.kind == "lines"

    def name(self) -> str:
        return tr("Spacing") if self._lines() else tr("Scale")

    def icon(self) -> str:
        return "scale"

    def usable(self, settings: HatchSettings) -> bool:
        return settings.kind in ("pattern", "lines")

    def value(self, settings: HatchSettings, document: CadDocument) -> float | None:
        return settings.spacing if settings.kind == "lines" else settings.scale_in(document)

    def takes(self, value: float) -> bool:
        return value > 0

    def put(self, value: float | None) -> None:
        self.tools.change(**{"spacing" if self._lines() else "scale": value})


class GapField(_NumberControl):
    """The widest gap closed between the ends of the objects, in drawing
    units."""

    def __init__(self, tools: HatchTools) -> None:
        super().__init__(tools, "gap", _Number())

    def name(self) -> str:
        return tr("Gap tolerance")

    def icon(self) -> str:
        return "gap"

    def value(self, settings: HatchSettings, document: CadDocument) -> float | None:
        return settings.gap

    def takes(self, value: float) -> bool:
        return value >= 0

    def put(self, value: float | None) -> None:
        self.tools.change(gap=value)


class OriginField(QWidget):
    """Where the pattern starts: a point, a corner of what is filled or its
    center, or the drawing's origin. A gradient is centered or not; a color
    starts nowhere."""

    #: The small buttons, by rows.
    PLACES = (("tl", "tr"), ("bl", "br"), ("c", "drawing"))

    def __init__(self, tools: HatchTools) -> None:
        super().__init__()
        self._tools = tools
        self.setObjectName("hatch_origin")
        self.buttons: dict[str, QToolButton] = {}
        self.pages = QStackedLayout(self)
        self.pages.setContentsMargins(0, 0, 0, 0)
        pattern = QWidget()
        grid = QGridLayout(pattern)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(ROW_GAP)
        grid.addWidget(self._button("hatch:origin", large=True), 0, 0, 3, 1)
        for row, places in enumerate(self.PLACES):
            for col, place in enumerate(places):
                grid.addWidget(self._button(f"hatch:origin_{place}"), row, col + 1)
        gradient = QWidget()
        beside = QHBoxLayout(gradient)
        beside.setContentsMargins(0, 0, 0, 0)
        beside.addWidget(
            self._button("hatch:centered", large=True), 0, Qt.AlignmentFlag.AlignCenter
        )
        self.none = QLabel()
        self.none.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.none.setEnabled(False)
        for page in (pattern, gradient, self.none):
            self.pages.addWidget(page)
        tools.refreshed.connect(self.refresh)
        self.retranslate()

    def _button(self, name: str, large: bool = False) -> QToolButton:
        button = LargeButton() if large else SmallButton()
        button.setObjectName(f"ribbon_button_{name.replace(':', '_')}")
        button.setDefaultAction(self._tools.actions[name])
        side = LARGE_ICON if large else SMALL_ICON
        button.setIconSize(QSize(side, side))
        button.setToolButtonStyle(
            Qt.ToolButtonStyle.ToolButtonTextUnderIcon
            if large
            else Qt.ToolButtonStyle.ToolButtonIconOnly
        )
        if large:
            button.setFixedHeight(large_height(button.fontMetrics()))
        button.setAutoRaise(True)
        button.setStyleSheet(toggle_focus_style())
        explain(button, name)
        self.buttons[name] = button
        return button

    def parts(self) -> list[QWidget]:
        """What it is made of, each with its popup."""
        return list(self.buttons.values())

    def retranslate(self) -> None:
        self.none.setText(tr("A color has\nno origin"))
        self.refresh()

    def refresh(self) -> None:
        self.pages.setCurrentIndex({"pattern": 0, "gradient": 1, "solid": 2}[self._tools.kind])


__all__ = [
    "AngleField",
    "ColorField",
    "FillPanel",
    "Gallery",
    "GapField",
    "LayerField",
    "OriginField",
    "PercentField",
    "ScaleField",
]
