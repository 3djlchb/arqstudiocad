"""The preview of a dimension style (ADR 0059 delivery 8): a shape with its
dimensions, made by the core's generator and drawn here with the style's
colors, lineweights, linetypes and text font, as the values stand.

A color of its own is drawn as it is; ByBlock and ByLayer, which depend on
the dimension, in the house orange, which tells the dimensions from the
shape (the approved mockup's). A linetype is drawn at a sample's scale, as
in the linetype lists: at the drawing's it could be too fine to see. A
TrueType text is drawn in its font, though the drawing's texts keep the
built-in stroke font until milestone 04.7, as in the Text Styles dialog;
an SHX one in the stroke font.

The magnifier at its top right turns its zoom on and off (the maintainer's
choice, 2026-12-23): the wheel or a click then enlarges it at the cursor,
dragging or the arrow keys move it, and Esc brings it back to its size. The
shape stays where it is while values change, so their effect is seen close
up."""

import math
from collections.abc import Mapping

from PySide6.QtCore import QPointF, QRect, QRectF, QSize, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetricsF,
    QKeyEvent,
    QKeySequence,
    QMouseEvent,
    QPainter,
    QPaintEvent,
    QPalette,
    QPen,
    QPolygonF,
    QResizeEvent,
    QShortcut,
    QWheelEvent,
)
from PySide6.QtWidgets import QToolButton, QWidget

from arqstudiocad.core import CadColor, CadDocument, CadError
from arqstudiocad.i18n import tr
from arqstudiocad.ui.command_icons import navigation_icon, zoom_cursor
from arqstudiocad.ui.dialog_look import accent, capital_height
from arqstudiocad.ui.help_popup import Side, explain
from arqstudiocad.ui.number_format import number_locale

type SampleLine = tuple[str, str, bool, list[tuple[float, float]]]
type SampleText = tuple[str, tuple[float, float], float, float]

#: The variables with the color and the lineweight of each part of it.
COLORS = {
    "line": "DIMCLRD",
    "arrow": "arrow_color",
    "extension": "DIMCLRE",
    "text": "DIMCLRT",
}
WEIGHTS = {"line": "DIMLWD", "arrow": "DIMLWD", "extension": "DIMLWE"}
#: A line with no width of its own, in pixels.
THIN = 1.2
#: AutoCAD's screen, 96 pixels to the inch (ADR 0047 D3), for a width in
#: hundredths of a millimetre.
PIXELS = 96 / 25.4 / 100
#: How long a linetype's pattern is drawn, once through.
PATTERN = 18.0

#: How much a step of the wheel, and a click, enlarge; and the most.
WHEEL_ZOOM, CLICK_ZOOM, MOST_ZOOM = 1.3, 1.5, 20.0
#: How far a step of the wheel and an arrow key move it, in pixels, and
#: how far the pointer goes before a press is a drag and not a click.
WHEEL_PAN, KEY_PAN, DRAG = 30.0, 20.0, 3.0
#: The magnifier's side, its icon's, and its distance from the corner.
BUTTON, BUTTON_ICON, BUTTON_GAP = 28, 16, 6


def dash_pattern(pattern: list[float], width: float) -> list[float]:
    """A linetype's ``pattern`` (dashes above 0, gaps under it, dots 0) as
    a pen ``width`` pixels wide takes it, :data:`PATTERN` pixels long;
    empty when it is continuous."""
    period = sum(abs(length) for length in pattern)
    if period <= 0 or all(length >= 0 for length in pattern):
        return []
    # A pen starts with a dash.
    first = next((i for i, length in enumerate(pattern) if length >= 0), None)
    if first is None:
        return []
    dashes: list[float] = []
    drawing = False
    for length in pattern[first:] + pattern[:first]:
        pixels = max(abs(length) * PATTERN / period, 1.0) / width
        if (length >= 0) == drawing:
            dashes[-1] += pixels
        else:
            dashes.append(pixels)
            drawing = not drawing
    if len(dashes) % 2:  # it ends as it starts: one dash
        dashes[0] += dashes.pop()
    return dashes


class ZoomButton(QToolButton):
    """The magnifier in the preview's corner, orange while it is on."""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setObjectName("dimension_preview_zoom")
        self.setCheckable(True)
        self.setFixedSize(BUTTON, BUTTON)
        self.setCursor(Qt.CursorShape.ArrowCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setAccessibleName(tr("Preview zoom"))
        explain(self, "preview:zoom", Side.LEFT)

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802 (Qt's name)
        painter = QPainter(self)
        palette = self.palette()
        near = self.underMouse() or self.hasFocus()
        painter.fillRect(self.rect(), palette.button() if near else palette.base())
        line = accent(palette) if self.isChecked() else palette.color(QPalette.ColorRole.Mid)
        painter.setPen(QPen(line, 1))
        painter.drawRect(self.rect().adjusted(0, 0, -1, -1))
        dark = palette.base().color().lightness() < 128
        icon = QRect(0, 0, BUTTON_ICON, BUTTON_ICON)
        icon.moveCenter(self.rect().center())
        navigation_icon("zoom", "dark" if dark else "light").paint(painter, icon)
        painter.end()


class DimensionPreview(QWidget):
    """A style's sample, drawn anew with each value changed."""

    #: Its zoom was turned on, or off.
    zoom_turned = Signal(bool)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("dimension_style_preview")
        self.setMinimumSize(260, 200)
        self._document: CadDocument | None = None
        self.style_name = ""
        #: Values not set yet, drawn instead of the style's (Modify).
        self.settings: Mapping[str, object] | None = None
        #: How much it is enlarged while its zoom is on, None while off,
        #: and how far its middle has moved.
        self.zoom: float | None = None
        self.moved = QPointF()
        # The shape's box at its size, which holds it still while zoomed,
        # and what it was taken from.
        self._held: tuple[object, QRectF] | None = None
        # Where a press began, what had moved then, and if it is a drag.
        self._press: tuple[QPointF, QPointF, bool] | None = None
        self.zoom_button = ZoomButton(self)
        self.zoom_button.toggled.connect(self._turn_zoom)
        # Before the dialog's own Esc, wherever the focus is in it.
        self._escape = QShortcut(QKeySequence(Qt.Key.Key_Escape), self)
        self._escape.activated.connect(lambda: self.zoom_button.setChecked(False))
        self._escape.setEnabled(False)

    # The zoom.

    def _turn_zoom(self, on: bool) -> None:
        self.zoom = 1.0 if on else None
        self.moved, self._held, self._press = QPointF(), None, None
        self._escape.setEnabled(on)
        if on:
            self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
            self.setFocus()  # for the arrow keys
        else:
            if self.hasFocus():
                self.zoom_button.setFocus()
            self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._show_cursor()
        self.zoom_turned.emit(on)
        self.update()

    def _show_cursor(self) -> None:
        if self.zoom is None:
            self.unsetCursor()
        elif self._press is not None and self._press[2]:
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
        else:
            self.setCursor(zoom_cursor(self.devicePixelRatioF()))

    def _middle(self) -> QPointF:
        return QPointF(self.width() / 2, self.height() / 2)

    def zoom_at(self, at: QPointF, by: float) -> None:
        """Enlarges it ``by`` so much, what is ``at`` staying there; back
        to the middle at its own size."""
        if self.zoom is None:
            return
        zoom = max(1.0, min(MOST_ZOOM, self.zoom * by))
        from_middle = at - self._middle()
        self.moved = from_middle - (from_middle - self.moved) * (zoom / self.zoom)
        if zoom == 1.0:
            self.moved = QPointF()
        self.zoom = zoom
        self.update()

    def pan(self, dx: float, dy: float) -> None:
        """Moves it ``dx`` pixels to the right and ``dy`` down."""
        if self.zoom is not None:
            self.moved += QPointF(dx, dy)
            self.update()

    def wheelEvent(self, event: QWheelEvent) -> None:  # noqa: N802 (Qt's name)
        turned = event.angleDelta()
        steps = (turned.y() or turned.x()) / 120
        if self.zoom is None or not steps:
            event.ignore()
            return
        modifiers = event.modifiers()
        if modifiers & Qt.KeyboardModifier.ShiftModifier:
            self.pan(steps * WHEEL_PAN, 0)
        elif modifiers & Qt.KeyboardModifier.ControlModifier:
            self.pan(0, steps * WHEEL_PAN)
        else:
            self.zoom_at(event.position(), WHEEL_ZOOM**steps)
        event.accept()

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802 (Qt's name)
        if self.zoom is None or event.button() not in (
            Qt.MouseButton.LeftButton,
            Qt.MouseButton.MiddleButton,
        ):
            super().mousePressEvent(event)
            return
        self._press = (event.position(), self.moved, False)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802 (Qt's name)
        if self._press is None:
            super().mouseMoveEvent(event)
            return
        start, moved, dragged = self._press
        gone = event.position() - start
        if not dragged and gone.manhattanLength() < DRAG:
            return
        self._press = (start, moved, True)
        self.moved = moved + gone
        self._show_cursor()
        self.update()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802 (Qt's name)
        if self._press is None:
            super().mouseReleaseEvent(event)
            return
        dragged = self._press[2]
        self._press = None
        if not dragged and event.button() == Qt.MouseButton.LeftButton:
            self.zoom_at(event.position(), CLICK_ZOOM)
        self._show_cursor()

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802 (Qt's name)
        key = Qt.Key(event.key())
        ways = {
            Qt.Key.Key_Left: (KEY_PAN, 0.0),
            Qt.Key.Key_Right: (-KEY_PAN, 0.0),
            Qt.Key.Key_Up: (0.0, KEY_PAN),
            Qt.Key.Key_Down: (0.0, -KEY_PAN),
        }
        if self.zoom is not None and key in ways:
            self.pan(*ways[key])
        elif self.zoom is not None and key in (Qt.Key.Key_Plus, Qt.Key.Key_Minus):
            by = WHEEL_ZOOM if key == Qt.Key.Key_Plus else 1 / WHEEL_ZOOM
            self.zoom_at(self._middle(), by)
        else:
            super().keyPressEvent(event)

    def resizeEvent(self, event: QResizeEvent) -> None:  # noqa: N802 (Qt's name)
        super().resizeEvent(event)
        self.zoom_button.move(self.width() - BUTTON - BUTTON_GAP, BUTTON_GAP)

    # The sample.

    def show_style(
        self,
        document: CadDocument,
        name: str,
        settings: Mapping[str, object] | None = None,
    ) -> None:
        self._document, self.style_name, self.settings = document, name, settings
        self.update()

    def sizeHint(self) -> QSize:  # noqa: N802 (Qt's name)
        return QSize(320, 240)

    def sample(self) -> tuple[list[SampleLine], list[SampleText]]:
        """What it draws, in its own pixels; nothing without a style."""
        if self.zoom is None:
            return self._drawn(1.0)
        source = (self._document, self.style_name, self.size())
        if self._held is None or self._held[0] != source:
            self._held = (source, shape_box(self._drawn(1.0)[0]))
        # Asked for at the size it is seen, so an arc stays round; then
        # moved for the shape to be where the zoom has it, for the core
        # fits each sample to its own size.
        lines, texts = self._drawn(self.zoom)
        held, box = self._held[1], shape_box(lines)
        if held.width() <= 0 or box.width() <= 0:
            return lines, texts
        scale = held.width() * self.zoom / box.width()
        middle = self._middle()
        corner = middle + self.moved + (held.topLeft() - middle) * self.zoom

        def seen(point: tuple[float, float]) -> tuple[float, float]:
            return (
                corner.x() + (point[0] - box.left()) * scale,
                corner.y() + (point[1] - box.top()) * scale,
            )

        return (
            [
                (part, dashes, filled, [seen(p) for p in points])
                for part, dashes, filled, points in lines
            ],
            [(says, seen(at), height * scale, angle) for says, at, height, angle in texts],
        )

    def _drawn(self, times: float) -> tuple[list[SampleLine], list[SampleText]]:
        """The sample as the core fits it to ``times`` the preview's size."""
        if self._document is None or not self.style_name:
            return [], []
        try:
            return self._document.dimension_style_preview(
                self.style_name,
                round(self.width() * times),
                round(self.height() * times),
                None if self.settings is None else dict(self.settings),  # type: ignore[arg-type]
            )
        except CadError:
            return [], []

    def lines(self) -> list[list[tuple[float, float]]]:
        """The sample's lines alone."""
        return [points for _part, _linetype, _filled, points in self.sample()[0]]

    def values(self) -> Mapping[str, object]:
        """The style's variables as they are drawn."""
        if self.settings is not None:
            return self.settings
        if self._document is None or not self.style_name:
            return {}
        try:
            return self._document.dimension_style_settings(self.style_name)
        except CadError:
            return {}

    def ink(self, part: str, values: Mapping[str, object]) -> QColor:
        """The color ``part`` of the sample is drawn in."""
        if part not in COLORS:
            return self.palette().color(QPalette.ColorRole.Text)
        color = values.get(COLORS[part])
        if part == "arrow" and color is None:  # none of its own
            color = values.get(COLORS["line"])
        if isinstance(color, CadColor) and color not in (CadColor.by_block(), CadColor.by_layer()):
            own = QColor(*color.display_rgb())
            # White on white, black on black: read as the theme's text.
            base = self.palette().color(QPalette.ColorRole.Base)
            if abs(own.lightness() - base.lightness()) < 24 and own.saturation() < 24:
                return self.palette().color(QPalette.ColorRole.Text)
            return own
        return accent(self.palette())

    @staticmethod
    def width_of(part: str, values: Mapping[str, object]) -> float:
        """How thick ``part`` is drawn, in pixels: in proportion to its
        lineweight, so each one is told from the next."""
        weight = values.get(WEIGHTS.get(part, ""))
        if not isinstance(weight, int) or weight < 0:
            return THIN
        return max(1.0, weight * PIXELS)

    def _patterns(self) -> dict[str, list[float]]:
        if self._document is None:
            return {}
        definitions = self._document.get_linetype_definitions()
        return {name.casefold(): pattern for name, _description, pattern in definitions}

    def _text_look(self, values: Mapping[str, object]) -> tuple[str, float, float]:
        """The text style's TrueType family (none: the stroke font), width
        factor and oblique angle."""
        name = values.get("DIMTXSTY")
        if self._document is None or not isinstance(name, str):
            return "", 1.0, 0.0
        style = self._document.text_style(name)
        if style is None:
            return "", 1.0, 0.0
        return style.font_family, style.width_factor, style.oblique

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802 (Qt's name)
        painter = QPainter(self)
        palette = self.palette()
        painter.fillRect(self.rect(), palette.base())
        mid = palette.color(QPalette.ColorRole.Mid)
        painter.setPen(QPen(mid if self.zoom is None else accent(palette), 1))
        painter.drawRect(self.rect().adjusted(0, 0, -1, -1))
        painter.setClipRect(self.rect().adjusted(1, 1, -1, -1))
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        lines, texts = self.sample()
        values = self.values()
        patterns = self._patterns()
        family, width_factor, oblique = self._text_look(values)
        # A text with format codes (a stacked fraction) is laid out by the
        # core alone, in strokes.
        lettered = bool(family) and not any(c in text[0] for text in texts for c in "\\{")
        for part, linetype, filled, points in lines:
            if part == "text" and lettered:
                continue
            ink, width = self.ink(part, values), self.width_of(part, values)
            shape = QPolygonF([QPointF(x, y) for x, y in points])
            if filled:
                painter.setPen(QPen(ink, 0.5))
                painter.setBrush(ink)
                painter.drawPolygon(shape)
                continue
            pen = QPen(ink, width)
            pen.setCapStyle(Qt.PenCapStyle.FlatCap)
            pattern = patterns.get(linetype.casefold(), []) if part in WEIGHTS else []
            if dashes := dash_pattern(pattern, width):
                pen.setDashPattern(dashes)
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawPolyline(shape)
        if lettered:
            painter.setPen(self.ink("text", values))
            for text in texts:
                letter(painter, text, family, width_factor, oblique)
        if self.zoom is not None:
            self._draw_level(painter, self.zoom)
        painter.end()

    def _draw_level(self, painter: QPainter, zoom: float) -> None:
        """How much it is enlarged, at its bottom left corner."""
        level = "\u00d7" + number_locale().toString(zoom, "f", 1)
        box = QFontMetricsF(self.font()).boundingRect(level).adjusted(-5, -1, 5, 1)
        box.moveBottomLeft(QPointF(5, self.height() - 5))
        painter.fillRect(box, self.palette().base())
        painter.setPen(accent(self.palette()))
        painter.setFont(self.font())
        painter.drawText(box, Qt.AlignmentFlag.AlignCenter, level)


def shape_box(lines: list[SampleLine]) -> QRectF:
    """The box of the sample's shape, which no value of a style moves."""
    points = [p for part, _dashes, _filled, line in lines if part == "object" for p in line]
    if not points:
        return QRectF()
    xs, ys = [x for x, _y in points], [y for _x, y in points]
    return QRectF(QPointF(min(xs), min(ys)), QPointF(max(xs), max(ys)))


def letter(
    painter: QPainter, text: SampleText, family: str, width_factor: float, oblique: float
) -> None:
    """Draws ``text`` in ``family``, its capitals as tall as it says."""
    says, (x, y), height, angle = text
    font = QFont(family)
    font.setPixelSize(100)  # drawn scaled: whole pixels would make steps
    metrics = QFontMetricsF(font)
    capitals = capital_height(font)
    scale = height / capitals
    if not 0 < scale < math.inf:
        return
    painter.save()
    painter.setFont(font)
    painter.translate(x, y)
    painter.rotate(-math.degrees(angle))
    painter.shear(-math.tan(oblique), 0)
    painter.scale(scale * width_factor, scale)
    painter.drawText(QPointF(-metrics.horizontalAdvance(says) / 2, capitals / 2), says)
    painter.restore()
