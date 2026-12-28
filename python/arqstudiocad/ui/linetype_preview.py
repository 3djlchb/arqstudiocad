"""Small previews for simple and complex A-aligned linetype patterns, and
the name a current one is shown by."""

from functools import cache
from itertools import pairwise

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPalette, QPen, QPixmap
from PySide6.QtWidgets import QApplication

from arqstudiocad.i18n import tr
from arqstudiocad.ui.panel_style import steady_icon
from arqstudiocad.ui.shx_shapes import shape_strokes


def current_text(name: str) -> str:
    """A current linetype as shown: ByLayer and ByBlock in the user's
    language, a loaded one by its name."""
    return {"bylayer": tr("ByLayer"), "byblock": tr("ByBlock")}.get(name.casefold(), name)


def linetype_preview(
    pattern: tuple[float, ...],
    complex_items: tuple[tuple[int, str, str, str, float, float, str, float, float], ...] = (),
    width: int = 64,
) -> QIcon:
    """Returns a compact preview, ``width`` pixels long, for a
    dash/gap/dot/text/shape pattern, in the theme's text color, so it reads
    on both themes."""
    color = QApplication.palette().color(QPalette.ColorRole.Text).name()
    return _preview(pattern, complex_items, color, width)


@cache
def _preview(
    pattern: tuple[float, ...],
    complex_items: tuple[tuple[int, str, str, str, float, float, str, float, float], ...],
    color: str,
    width: int,
) -> QIcon:
    pixmap = QPixmap(width, 16)
    end = width - 2.0
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(QPen(QColor(color), 1.4))
    by_segment = {item[0]: item for item in complex_items}
    if not pattern:
        painter.drawLine(2, 8, width - 2, 8)
    else:
        period = sum(abs(value) for value in pattern)
        scale = 24.0 / period if period > 1e-12 else 1.0
        x = 2.0
        while x < end:
            for index, value in enumerate(pattern):
                length = abs(value) * scale
                if value > 0:
                    painter.drawLine(round(x), 8, round(min(x + length, end)), 8)
                elif value == 0:
                    painter.drawPoint(round(x), 8)
                    length = 1.0
                x += max(length, 0.5)
                embedded = by_segment.get(index)
                if embedded is not None and x < end:
                    _segment, kind, content, _reference, _size, angle, _mode, offset_x, offset_y = (
                        embedded
                    )
                    painter.save()
                    painter.translate(x + offset_x * scale, 8 - offset_y * scale)
                    painter.rotate(angle * 180.0 / 3.141592653589793)
                    if kind == "text":
                        painter.drawText(-1, 4, content)
                    else:
                        glyph = shape_strokes(_reference, content)
                        if glyph is None or not any(glyph[2]):
                            painter.drawRect(-3, -3, 6, 6)
                            painter.drawLine(-2, -2, 2, 2)
                            painter.drawLine(-2, 2, 2, -2)
                        else:
                            points = [point for path in glyph[2] for point in path]
                            min_x = min(point[0] for point in points)
                            max_x = max(point[0] for point in points)
                            min_y = min(point[1] for point in points)
                            max_y = max(point[1] for point in points)
                            glyph_scale = 7.0 / max(max_x - min_x, max_y - min_y, 1.0)
                            painter.translate(0, 0)
                            painter.scale(glyph_scale, -glyph_scale)
                            painter.translate(-(min_x + max_x) / 2, -(min_y + max_y) / 2)
                            for path in glyph[2]:
                                for a, b in pairwise(path):
                                    painter.drawLine(QPointF(a[0], a[1]), QPointF(b[0], b[1]))
                    painter.restore()
                    x += 4.0
                if x >= end:
                    break
    painter.end()
    return steady_icon(pixmap)
