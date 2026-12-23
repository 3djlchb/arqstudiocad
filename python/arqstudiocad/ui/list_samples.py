"""What the ribbon's lists draw beside a name (ADR 0060 D3): a lineweight as
a line of its width, and a layer's states and color, as AutoCAD's."""

from functools import cache

from PySide6.QtCore import QRect, QSize, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPalette, QPixmap
from PySide6.QtWidgets import QApplication

from arqstudiocad.core import CadLayerInfo
from arqstudiocad.ui.layers_panel import layer_state_icon

#: A line's sample, a lineweight's or a linetype's.
LINE_SAMPLE = QSize(48, 16)
#: A layer's states and color, before its name.
STATE = 16
STATE_STEP = STATE + 2
STATES = ("visible", "frozen", "locked")
COLOR_SIDE = 12
LAYER_SAMPLE = QSize(len(STATES) * STATE_STEP + COLOR_SIDE + 2, STATE)

#: AutoCAD's screen: 96 pixels to the inch (ADR 0047 D3).
_PIXELS_PER_MM = 96 / 25.4


def lineweight_pixels(value: str, default_mm: float) -> int:
    """How thick ``value`` (``"0.25 mm"``) is drawn, one pixel at least;
    anything but a width is ``default_mm``."""
    mm = float(value.removesuffix(" mm")) if value.endswith(" mm") else default_mm
    return max(1, round(mm * _PIXELS_PER_MM))


def lineweight_sample(value: str, default_mm: float) -> QIcon:
    """A line as thick as ``value``, in the theme's text color."""
    color = QApplication.palette().color(QPalette.ColorRole.Text).name()
    return _line(lineweight_pixels(value, default_mm), color)


@cache
def _line(pixels: int, color: str) -> QIcon:
    pixmap = QPixmap(LINE_SAMPLE)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    top = (LINE_SAMPLE.height() - pixels) // 2
    painter.fillRect(2, top, LINE_SAMPLE.width() - 4, pixels, QColor(color))
    painter.end()
    return _as_drawn(pixmap)


def layer_sample(layer: CadLayerInfo, ratio: float = 1.0, colored: bool = True) -> QIcon:
    """``layer``'s On, Freeze and Lock states and its color, one icon;
    not ``colored``, the states alone."""
    dark = QApplication.palette().color(QPalette.ColorRole.Window).lightness() < 128
    states = (layer.is_visible, layer.is_frozen, layer.is_locked)
    return _states(states, layer.color.display_rgb() if colored else None, dark, ratio)


@cache
def _states(
    states: tuple[bool, bool, bool], color: tuple[int, int, int] | None, dark: bool, ratio: float
) -> QIcon:
    pixmap = QPixmap(LAYER_SAMPLE * ratio)
    pixmap.setDevicePixelRatio(ratio)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    for place, (name, on) in enumerate(zip(("bulb", "sun", "lock"), states, strict=True)):
        icon = layer_state_icon(f"{name}-{'on' if on else 'off'}.svg")
        icon.paint(painter, QRect(place * STATE_STEP, 0, STATE, STATE))
    if color is not None:
        left, top = len(STATES) * STATE_STEP, (STATE - COLOR_SIDE) // 2
        painter.fillRect(left, top, COLOR_SIDE, COLOR_SIDE, QColor(*color))
    painter.end()
    return _as_drawn(pixmap)


def state_at(x: int) -> str | None:
    """The state drawn ``x`` pixels into a layer's sample; None: its color,
    or past it."""
    place = x // STATE_STEP
    return STATES[place] if 0 <= place < len(STATES) else None


def _as_drawn(pixmap: QPixmap) -> QIcon:
    """An icon always as drawn, in a row that cannot be chosen too: a frozen
    layer's states must still read."""
    icon = QIcon()
    for mode in QIcon.Mode:
        icon.addPixmap(pixmap, mode)
    return icon
