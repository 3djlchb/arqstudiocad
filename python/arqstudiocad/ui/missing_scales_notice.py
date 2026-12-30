"""The notice of the annotations a viewport leaves out for lack of its scale
(ADR 0073 D4): how many they are, over the drawing and stopping nothing. It
gives them the scale, all or those left when it points at them: each is drawn
where and as large as it would be, and a click leaves it out or puts it back.

Read when some annotation is first left out, not at start-up."""

import math
from collections.abc import Callable, Sequence
from itertools import pairwise
from typing import TYPE_CHECKING

from PySide6.QtCore import QEvent, QObject, QPointF, Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QWidget

from arqstudiocad.core import CadDocument, CadError, CadOtherPlaces
from arqstudiocad.events import CommandMessage, DocumentClosed
from arqstudiocad.i18n import tr
from arqstudiocad.missing_scales import (
    MissingScales,
    give_missing,
    missing_scales,
    missing_text,
)
from arqstudiocad.session import Session
from arqstudiocad.ui.event_bridge import QtEventBridge
from arqstudiocad.ui.interface_font import section
from arqstudiocad.ui.overlay import Overlay, Stroke, rgba

if TYPE_CHECKING:
    from arqstudiocad.ui.viewport import Viewport

type Path = tuple[tuple[float, float], ...]

#: What will be given the scale, the notice's edge, and what will not.
GIVEN, LEFT = QColor("#FF8A1F"), QColor("#8A8F98")
#: How far from a line, in logical pixels, a click still takes it.
REACH = 6.0
#: How far the notice stays from the foot of the drawing.
MARGIN = 14


class Pointed:
    """The annotations pointed at in the view of their drawing, each as it
    would be with the scale, and which of them are to be given it."""

    def __init__(
        self,
        pane: "Viewport",
        ids: Sequence[int],
        places: Sequence[CadOtherPlaces],
        changed: Callable[[], None],
        leave: Callable[[], None],
    ) -> None:
        self.pane = pane
        self._places = dict(zip(ids, places, strict=True))
        self._changed = changed
        #: Stops pointing: Esc.
        self.leave = leave
        #: Those to be given it.
        self.chosen = set(ids)
        self._drawn: tuple[object, dict[int, list[Path]]] = (None, {})
        pane.pointed = self
        pane.update()

    def end(self) -> None:
        if self.pane.pointed is self:
            self.pane.pointed = None
            self.pane.update()

    def paths(self) -> dict[int, list[Path]]:
        """What each draws, in logical pixels; made again when the view is
        another."""
        view, ratio = self.pane.view, self.pane.devicePixelRatioF()
        corners = [view.to_screen(x, y) for x, y in ((0.0, 0.0), (1.0, 0.0), (0.0, 1.0))]
        seen = (corners, view.width, view.height, ratio)
        if self._drawn[0] != seen:
            made = {
                each: [
                    tuple((x / ratio, y / ratio) for x, y in path)
                    for path in view.other_places_outlines(place)
                ]
                for each, place in self._places.items()
            }
            self._drawn = seen, made
        return self._drawn[1]

    def draw(self, out: Overlay) -> None:
        """Adds them to what is drawn over the drawing."""
        given, left = rgba(GIVEN), rgba(LEFT)
        for each, paths in self.paths().items():
            if each in self.chosen:
                out.items.extend(Stroke(path, given, 1.5) for path in paths)
            else:
                out.items.extend(Stroke(path, left, 1.0, dashed=True) for path in paths)

    def at(self, position: QPointF) -> int | None:
        """The one under ``position``: the nearest line, or the box it is
        in."""
        point = position.x(), position.y()
        best: tuple[float, int] | None = None
        for each, paths in self.paths().items():
            far = min((_distance(path, point) for path in paths), default=math.inf)
            if far <= REACH and (best is None or far < best[0]):
                best = far, each
        return None if best is None else best[1]

    def press(self, position: QPointF) -> None:
        """Leaves out the one clicked, or puts it back."""
        found = self.at(position)
        if found is not None:
            self.chosen ^= {found}
            self.pane.update()
            self._changed()


def _distance(path: Path, point: tuple[float, float]) -> float:
    """From ``point`` to a path; none within one that is closed, a box."""
    x, y = point
    far, inside = math.inf, False
    for (x0, y0), (x1, y1) in pairwise(path):
        along = (x1 - x0) ** 2 + (y1 - y0) ** 2
        t = 0.0 if along == 0.0 else ((x - x0) * (x1 - x0) + (y - y0) * (y1 - y0)) / along
        t = min(1.0, max(0.0, t))
        far = min(far, math.hypot(x0 + t * (x1 - x0) - x, y0 + t * (y1 - y0) - y))
        if (y0 > y) != (y1 > y) and x < x0 + (y - y0) / (y1 - y0) * (x1 - x0):
            inside = not inside
    return 0.0 if inside and path[0] == path[-1] else far


class ScaleNotice(QFrame):
    """The notice itself, at the foot of the drawing."""

    def __init__(self, pane: QWidget) -> None:
        super().__init__(pane)
        if pane.testAttribute(Qt.WidgetAttribute.WA_NativeWindow):
            # Over a window the GPU draws, only another window is seen.
            self.setAttribute(Qt.WidgetAttribute.WA_NativeWindow)
        self.setObjectName("missing_scales_notice")
        section(self, "ribbon")
        self.setAutoFillBackground(True)
        self.setCursor(Qt.CursorShape.ArrowCursor)
        self.setStyleSheet(
            f"#missing_scales_notice {{ background: palette(window); "
            f"border: 1px solid {GIVEN.name()}; }}"
        )
        self.text = QLabel(self)
        self.point, self.add, self.close_button = (QPushButton(self) for _ in range(3))
        row = QHBoxLayout(self)
        row.setContentsMargins(12, 6, 8, 6)
        row.setSpacing(8)
        row.addWidget(self.text)
        row.addSpacing(4)
        for button in (self.point, self.add, self.close_button):
            button.setAutoDefault(False)
            button.setFocusPolicy(Qt.FocusPolicy.TabFocus)
            row.addWidget(button)
        pane.installEventFilter(self)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802 (Qt API)
        if event.type() == QEvent.Type.Resize:
            self.place()
        return super().eventFilter(watched, event)

    def place(self) -> None:
        """In the middle, at the foot of the drawing; folded where it is too
        narrow for a line."""
        pane = self.parentWidget()
        if pane is None:
            return
        self.text.setWordWrap(False)
        self.adjustSize()
        room = pane.width() - 2 * MARGIN
        if self.width() > room > 0:
            self.text.setWordWrap(True)
            self.resize(room, max(self.heightForWidth(room), self.minimumSizeHint().height()))
        self.move(
            max(0, (pane.width() - self.width()) // 2),
            max(0, pane.height() - self.height() - MARGIN),
        )

    def say(self, missing: MissingScales, chosen: int | None) -> None:
        """What is left out; while they are pointed at, how many of them are
        ``chosen``."""
        count = len(missing.lacking)
        if chosen is None:
            self.text.setText(missing_text(missing))
        else:
            self.text.setText(
                tr(
                    "They will be given {scale}: {chosen} of {count}. Click one to leave it out "
                    "or put it back.",
                    scale=missing.scale,
                    chosen=str(chosen),
                    count=str(count),
                )
            )
        self.point.setText(tr("Point at Them"))
        # Through one: which of several to look through nobody said.
        self.point.setVisible(chosen is None and count > 0 and len(missing.viewports) == 1)
        self.add.setText(tr("Add {scale}", scale=missing.scale))
        self.add.setVisible(count > 0)
        self.add.setEnabled(chosen != 0)
        self.close_button.setText(tr("Not Now") if count else tr("Close"))
        self.place()
        self.show()
        self.raise_()


class MissingScalesOffer(QObject):
    """Offers the scale to what a viewport leaves out: when the viewport
    takes it, and when one is entered that left some out before."""

    def __init__(
        self,
        session: Session,
        events: QtEventBridge,
        pane: Callable[[], "Viewport | None"],
        idle: Callable[[], bool],
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._session = session
        self._pane = pane
        self._idle = idle
        self.notice: ScaleNotice | None = None
        self.pointed: Pointed | None = None
        self.missing: MissingScales | None = None
        self._document: CadDocument | None = None
        #: Those that come after the one shown.
        self._waiting: list[tuple[int, ...]] = []
        #: The viewports, and their scales, it was told not now of.
        self._declined: set[tuple[int, int, str]] = set()
        self._entered: tuple[int, int | None] | None = None
        events.viewports_changed.connect(lambda _event: self.follow())
        events.active_document_changed.connect(lambda _event: self.follow())
        events.document_changed.connect(lambda _event: self.renew())
        events.document_closed.connect(self._forget)
        events.command_started.connect(lambda _event: self.stop_pointing())
        events.language_changed.connect(lambda _event: self._say())

    # When

    def offer(self, document: CadDocument, viewports: Sequence[int]) -> None:
        """``viewports`` of ``document`` took a scale that some lack."""
        if document is not self._session.active or not document.is_open:
            return
        if self.notice is not None and document is self._document:
            shown = self.missing.viewports if self.missing is not None else ()
            if not set(shown) & set(viewports):
                self._waiting.append(tuple(viewports))
                return
        self.end()
        self._show(document, viewports)

    def _show(self, document: CadDocument, viewports: Sequence[int]) -> bool:
        """Shows the notice of those viewports; not when they are no longer
        on the sheet in front, or leave nothing out."""
        pane, front = self._pane(), document.front_layout
        if pane is None or front is None:
            return False
        if not set(viewports) <= {each.id for each in document.layout_viewports(front)}:
            return False
        missing = missing_scales(document, viewports)
        if missing is None or not missing.listed:
            return False
        self._document, self.missing = document, missing
        self._entered = document.id, document.entered_viewport
        self.notice = ScaleNotice(pane)
        self.notice.point.clicked.connect(lambda _on=False: self.point())
        self.notice.add.clicked.connect(lambda _on=False: self.add())
        self.notice.close_button.clicked.connect(lambda _on=False: self.decline())
        self._say()
        return True

    def follow(self) -> None:
        """Another drawing or tab in front, or a viewport entered or left."""
        document = self._session.active
        now = None if document is None else (document.id, document.entered_viewport)
        entered = now is not None and now != self._entered
        self._entered = now
        if self.notice is not None:
            missing, pane = self.missing, self._pane()
            there = (
                document is not None
                and document is self._document
                and pane is self.notice.parentWidget()
                and missing is not None
            )
            if not there:
                self.end()
            elif self.pointed is not None:
                assert document is not None and missing is not None
                if document.entered_viewport not in missing.viewports:
                    self.stop_pointing()
        if document is None or not entered or document.entered_viewport is None:
            return
        viewport = document.entered_viewport
        if self.notice is not None or not document.annotations.exist:
            return
        seen = document.annotations.through(viewport)
        if seen.lacking and (document.id, viewport, seen.scale.name) not in self._declined:
            self._show(document, (viewport,))

    def renew(self) -> None:
        """The drawing is another: what is left out may be."""
        document, before = self._document, self.missing
        if self.notice is None or document is None or before is None:
            return
        if not document.is_open:
            self.end()
            return
        front = document.front_layout
        there = [] if front is None else document.layout_viewports(front)
        gone = set(before.viewports) - {each.id for each in there}
        now = None if gone else missing_scales(document, before.viewports)
        if now is None or now.scale != before.scale:
            self._next()
        elif now != before:
            self.stop_pointing()
            self.missing = now
            self._say()

    # What it does

    def _say(self) -> None:
        if self.notice is not None and self.missing is not None:
            chosen = None if self.pointed is None else len(self.pointed.chosen)
            self.notice.say(self.missing, chosen)

    def point(self) -> None:
        """Enters the viewport and shows them there."""
        document, missing, pane = self._document, self.missing, self._pane()
        if document is None or missing is None or pane is None or not self._idle():
            return
        try:
            self._session.enter_viewport(document, missing.viewports[0])
            places = document.annotations.places_given(missing.viewports[0], missing.lacking)
        except CadError as error:
            self._tell(tr("Error: {message}", message=str(error)))
            return
        self.pointed = Pointed(pane, missing.lacking, places, self._say, self.stop_pointing)
        pane.setFocus()
        self._say()

    def stop_pointing(self) -> None:
        if self.pointed is not None:
            self.pointed.end()
            self.pointed = None
            self._say()

    def add(self) -> None:
        """Gives it to them, or to those not left out: one undo step."""
        document, missing = self._document, self.missing
        if document is None or missing is None or not self._idle():
            return
        ids = missing.lacking
        if self.pointed is not None:
            ids = tuple(each for each in ids if each in self.pointed.chosen)
        # Those left out were left on purpose.
        self._decline(document, missing)
        waiting, self._waiting = self._waiting, []
        self.end()
        try:
            self._tell(give_missing(self._session, document, missing, ids))
        except CadError as error:
            self._tell(tr("Error: {message}", message=str(error)))
        self._waiting = waiting
        self._next()

    def decline(self) -> None:
        """Not now: they stay as they are, until the viewport takes a scale
        again."""
        if self._document is not None and self.missing is not None:
            self._decline(self._document, self.missing)
        self._next()

    def _decline(self, document: CadDocument, missing: MissingScales) -> None:
        self._declined |= {(document.id, each, missing.scale) for each in missing.viewports}

    def _next(self) -> None:
        """The notice of those that wait, or none."""
        document, waiting = self._document, self._waiting
        self.end()
        while document is not None and waiting:
            if self._show(document, waiting.pop(0)):
                self._waiting = waiting
                return

    def end(self) -> None:
        """Takes it away, and those that wait."""
        self._waiting = []
        self.missing = None
        self.stop_pointing()
        notice, self.notice = self.notice, None
        if notice is not None:
            pane = notice.parentWidget()
            notice.hide()
            notice.deleteLater()
            if pane is not None and notice.isAncestorOf(pane.focusWidget() or pane):
                pane.setFocus()

    def _forget(self, event: DocumentClosed) -> None:
        self._declined = {each for each in self._declined if each[0] != event.document_id}
        if self._document is not None and self._document.id == event.document_id:
            self.end()
            self._document = None

    def _tell(self, text: str) -> None:
        self._session.bus.publish(CommandMessage(text))


__all__ = ["MissingScalesOffer", "Pointed", "ScaleNotice"]
