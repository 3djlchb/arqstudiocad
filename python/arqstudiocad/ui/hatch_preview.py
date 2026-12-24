"""The hatch being made, seen in the drawing before it is (ADR 0070 D4): what
is picked and the area under the cursor filled as they would be, their
outlines, the islands left empty and where the pattern starts; and, over the
drawing, why a pattern would not be told at its scale, with another offered.

The core makes the picture, the same strokes the hatch would have; it is made
again only when the view, the areas or the hatch's look change. Where looking
for the area or drawing it takes long, both wait for the cursor to rest: the
crosshair never does.

Read when a hatch is first made, not at start-up."""

import math
import time
from collections.abc import Callable, Sequence
from typing import TYPE_CHECKING

from PySide6.QtCore import QPointF, Qt, QTimer
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QWidget

from arqstudiocad.commands.hatch_making import HatchMaking
from arqstudiocad.core import CadError, CadHatchArea, CadHatchLook, Point
from arqstudiocad.i18n import tr
from arqstudiocad.ui.interface_font import section
from arqstudiocad.ui.overlay import Overlay, Picture, Stroke, circle, rgba

if TYPE_CHECKING:
    from arqstudiocad.ui.viewport import Viewport

#: The outline of what is filled, the islands' mark and the origin's (the
#: mockup's).
EDGE, ISLAND, ORIGIN = QColor("#FF8A1F"), QColor(79, 184, 240, 77), QColor("#4ADE80")
#: Work of more seconds than this waits for the cursor to rest so many
#: milliseconds.
SLOW, REST = 0.05, 120
#: An arc's outline is drawn in chords of this angle at most.
CHORD = math.pi / 24


class HatchPreview:
    """Shows ``making`` in ``panes``, the views of its drawing."""

    def __init__(
        self, making: HatchMaking, panes: Sequence["Viewport"], marks: Callable[[], bool]
    ) -> None:
        self.making = making
        self._marks = marks
        self._panes: tuple[Viewport, ...] = ()
        self._look: tuple[object, CadHatchLook] | None = None
        self._pictures: dict[Viewport, tuple[object, Picture | None]] = {}
        self._outlines: dict[Viewport, tuple[object, list[Stroke]]] = {}
        #: How long the last picture took to make, in seconds.
        self.cost = 0.0
        self._wanted: Point | None = None
        self._aiming = _resting(self._aim_now)
        self._drawing = _resting(self._draw_now)
        #: What each pane waits to draw, and those whose time has come.
        self._waiting: dict[Viewport, object] = {}
        self._due: set[Viewport] = set()
        self.warning: ScaleWarning | None = None
        self._trouble: tuple[object, tuple[str, float] | None] = (None, None)
        self.show_in(panes)
        making.heard.append(self.changed)

    def show_in(self, panes: Sequence["Viewport"]) -> None:
        """Shows it in ``panes``, and in no other."""
        for pane in self._panes:
            pane.hatching = None
            pane.update()
        self._panes = tuple(panes)
        self._pictures.clear()
        self._outlines.clear()
        for pane in self._panes:
            pane.hatching = self
            pane.update()

    def end(self) -> None:
        """Shows nothing more."""
        self._aiming.stop()
        self._drawing.stop()
        self.warn(None)
        self.show_in(())

    @property
    def free(self) -> bool:
        """Whether a click is for what is under it: no snap takes it."""
        return self.making.mode != "origin" and not self.making.asking

    # What it follows

    def aim(self, point: Point | None) -> None:
        """The cursor is at ``point``, or away."""
        self._wanted = point
        if point is not None and self.making.cost > SLOW:
            self._aiming.start()
        else:
            self._aiming.stop()
            self._aim_now()

    def _aim_now(self) -> None:
        if self.making.aim(self._wanted):
            self.changed()

    def changed(self) -> None:
        """What is to be filled, or how, is other."""
        self._look = None
        for pane in self._panes:
            pane.update()
        self.warn(self.trouble())

    def trouble(self) -> tuple[str, float] | None:
        """:meth:`HatchMaking.trouble`, looked for once."""
        areas = self.making.shown()
        key = (areas, self.look(areas) if areas else None)
        if key != self._trouble[0]:
            self._trouble = key, self.making.trouble()
        return self._trouble[1]

    def look(self, areas: Sequence[CadHatchArea]) -> CadHatchLook:
        if self._look is None or self._look[0] is not areas:
            self._look = areas, self.making.look(areas)
        return self._look[1]

    # What is drawn

    def draw(self, pane: "Viewport", out: Overlay) -> None:
        """Adds it to ``out``, what is drawn over the drawing in ``pane``."""
        areas = self.making.shown()
        if not areas:
            return
        picture = self._picture(pane, areas)
        if picture is not None:
            out.items.insert(0, picture)  # under the axes too
        out.items.extend(self._edges(pane))
        settings = self.making.settings
        if settings.kind in ("pattern", "lines") and settings.origin != (0.0, 0.0):
            at = pane.screen_point(settings.origin_in(areas))
            out.items.extend(_origin_mark(at))

    def _seen(self, pane: "Viewport") -> tuple[object, ...]:
        view = pane.view
        size = view.width, view.height
        return (view.frame(), size, pane.devicePixelRatioF(), view.background, pane.visual_style)

    def _picture(self, pane: "Viewport", areas: Sequence[CadHatchArea]) -> Picture | None:
        seen, marks = self._seen(pane), self._marks()
        key = (areas, self.look(areas), seen, marks)
        before = self._pictures.get(pane)
        if before is not None and before[0] == key:
            return before[1]
        if self.cost > SLOW and pane not in self._due:
            # The one there was goes on while the view is the same. Only
            # something else to draw starts the wait again, not a repaint.
            if self._waiting.get(pane) != key or not self._drawing.isActive():
                self._waiting[pane] = key
                self._drawing.start()
            same = before is not None and before[0][2] == seen  # type: ignore[index]
            return before[1] if same and before is not None else None
        self._due.discard(pane)
        self._waiting.pop(pane, None)
        started = time.perf_counter()
        picture = self._made(pane, areas, marks)
        self.cost = time.perf_counter() - started
        self._pictures[pane] = key, picture
        return picture

    def _draw_now(self) -> None:
        self._due = set(self._panes)
        for pane in self._panes:
            pane.update()

    def _made(self, pane: "Viewport", areas: Sequence[CadHatchArea], marks: bool) -> Picture | None:
        painted = self.making.painted()
        try:
            found = pane.view.hatch_preview(painted, self.look(painted)) if painted else None
        except CadError:
            return None
        premultiplied = QImage.Format.Format_RGBA8888_Premultiplied
        if found is not None:
            (left, top, width, height), pixels = found
            # Its own copy: the bytes go when this returns.
            image = QImage(pixels, width, height, 4 * width, premultiplied).copy()
        elif marks:
            left, top, width, height = 0, 0, pane.view.width, pane.view.height
            image = QImage(width, height, premultiplied)
            image.fill(0)
        else:
            return None
        if marks:
            painter = QPainter(image)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.translate(-left, -top)
            for area in areas:
                painter.fillPath(_islands(pane, area), ISLAND)
            painter.end()
        ratio = pane.devicePixelRatioF()
        return Picture(
            image, (left / ratio, top / ratio), (width / ratio, 0.0), (0.0, height / ratio)
        )

    def _edges(self, pane: "Viewport") -> list[Stroke]:
        """The outlines: of what is picked, and dashed under the cursor."""
        making = self.making
        picked, under = making.areas(), making.hovered()
        key = (picked, under, self._seen(pane))
        before = self._outlines.get(pane)
        if before is not None and before[0] == key:
            return before[1]
        ratio, color = pane.devicePixelRatioF(), rgba(EDGE)
        out = []
        for area, dashed in (
            *((each, False) for each in picked),
            *((each, True) for each in under),
        ):
            for kind, vertices in area.loops:
                if kind == "text":
                    continue
                points = tuple((x / ratio, y / ratio) for x, y in _on_screen(pane, vertices))
                out.append(Stroke(points, color, 2.0, dashed=dashed, closed=True))
        self._outlines[pane] = key, out
        return out

    # The scale's warning

    def warn(self, trouble: tuple[str, float] | None) -> None:
        """Shows why the pattern is not told, or nothing."""
        pane = next((pane for pane in self._panes if pane.current), None)
        if trouble is None or pane is None:
            if self.warning is not None:
                self.warning.hide()
                self.warning.deleteLater()
                self.warning = None
            return
        if self.warning is None or self.warning.parent() is not pane:
            self.warn(None)
            self.warning = ScaleWarning(pane)
            self.warning.use.clicked.connect(lambda _on=False: self._use())
        why, scale = trouble
        now = self.making.settings.scale_in(self.making.document)
        self.warning.say(why, now, scale)

    def _use(self) -> None:
        trouble = self.trouble()
        if trouble is not None:
            self.making.settings.scale = trouble[1]
            self.making.changed()
        for pane in self._panes:
            if pane.current:
                pane.setFocus()


class ScaleWarning(QFrame):
    """At the top of the drawing: why its pattern would not be told, and a
    button with a scale at which it is."""

    def __init__(self, pane: QWidget) -> None:
        super().__init__(pane)
        if pane.testAttribute(Qt.WidgetAttribute.WA_NativeWindow):
            # Over a window the GPU draws, only another window is seen.
            self.setAttribute(Qt.WidgetAttribute.WA_NativeWindow)
        self.setObjectName("hatch_scale_warning")
        section(self, "ribbon")
        self.setAutoFillBackground(True)
        self.setCursor(Qt.CursorShape.ArrowCursor)
        self.setStyleSheet(
            f"#hatch_scale_warning {{ background: palette(window); "
            f"border: 1px solid {EDGE.name()}; }}"
        )
        self.text = QLabel(self)
        self.use = QPushButton(self)
        self.use.setAutoDefault(False)
        self.use.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        row = QHBoxLayout(self)
        row.setContentsMargins(12, 6, 8, 6)
        row.setSpacing(12)
        row.addWidget(self.text)
        row.addWidget(self.use)

    def say(self, why: str, now: float, scale: float) -> None:
        shown = f"{now:.10g}"
        self.text.setText(
            tr("At scale {scale} the lines are so close that they look like a stain.", scale=shown)
            if why == "smudge"
            else tr("At scale {scale} no line of the pattern falls in the area.", scale=shown)
        )
        self.use.setText(tr("Use scale {scale}", scale=f"{scale:.10g}"))
        self.adjustSize()
        pane = self.parentWidget()
        assert pane is not None
        self.move(max(0, (pane.width() - self.width()) // 2), 12)
        self.show()
        self.raise_()


def _resting(does: Callable[[], None]) -> QTimer:
    timer = QTimer()
    timer.setSingleShot(True)
    timer.setInterval(REST)
    timer.timeout.connect(does)
    return timer


def _on_screen(
    pane: "Viewport", vertices: Sequence[tuple[float, float, float]]
) -> list[tuple[float, float]]:
    """A loop's points in physical pixels, its arcs in chords."""
    out = []
    for at, (x, y, bulge) in enumerate(vertices):
        out.append(pane.view.plane_to_screen(x, y))
        if bulge:
            bx, by, _next = vertices[(at + 1) % len(vertices)]
            out.extend(pane.view.plane_to_screen(*p) for p in _arc((x, y), (bx, by), bulge))
    return out


def _arc(a: Point, b: Point, bulge: float) -> list[Point]:
    """The points between ``a`` and ``b`` of the arc of ``bulge``, the
    tangent of a quarter of its angle, positive to the left."""
    sweep = 4 * math.atan(bulge)
    pieces = math.ceil(abs(sweep) / CHORD)
    # The center, from the middle of the chord.
    off = (1 / bulge - bulge) / 4
    cx = (a[0] + b[0]) / 2 - (b[1] - a[1]) * off
    cy = (a[1] + b[1]) / 2 + (b[0] - a[0]) * off
    dx, dy = a[0] - cx, a[1] - cy
    turns = [sweep * n / pieces for n in range(1, pieces)]
    return [
        (cx + dx * math.cos(t) - dy * math.sin(t), cy + dx * math.sin(t) + dy * math.cos(t))
        for t in turns
    ]


def _islands(pane: "Viewport", area: CadHatchArea) -> QPainterPath:
    """What ``area`` leaves empty, in physical pixels."""
    path = QPainterPath()  # odd and even, as the hatch
    for kind, vertices in area.loops:
        if kind != "outer":
            first, *rest = _on_screen(pane, vertices)
            path.moveTo(*first)
            for point in rest:
                path.lineTo(*point)
            path.closeSubpath()
    return path


def _origin_mark(at: QPointF) -> list[Stroke]:
    x, y, color = at.x(), at.y(), rgba(ORIGIN)
    return [
        Stroke(circle((x, y), 5.0), color, 2.0, closed=True),
        Stroke(((x - 9, y), (x + 9, y)), color, 2.0),
        Stroke(((x, y - 9), (x, y + 9)), color, 2.0),
    ]


__all__ = ["HatchPreview", "ScaleWarning"]
