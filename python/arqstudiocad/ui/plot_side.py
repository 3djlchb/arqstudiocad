"""The side of a window where the sheet is seen as it will come out (ADR 0074
D1, D11): the paper and its size above, what to know with what can be done about
it, and the view."""

from collections.abc import Callable, Collection, Mapping

from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QPainter, QPainterPath, QPalette
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from arqstudiocad.i18n import tr
from arqstudiocad.plot_asking import Remedy
from arqstudiocad.plotting import PlotLook
from arqstudiocad.ui.dialog_look import accent, small
from arqstudiocad.ui.plot_fields import BUTTON
from arqstudiocad.ui.plot_view import NOTCH, PlotView

#: How tall its bar is, and what is around the groups, in pixels.
HEADER, AROUND = 34, 10


class PlotSide(QWidget):
    """The view of a sheet, with its bars. ``remedies`` are what may be done
    about what is said: the name of each and what it does. ``make`` makes the
    view."""

    def __init__(
        self,
        look: PlotLook,
        remedies: Mapping[Remedy, tuple[str, Callable[[], object]]],
        parent: QWidget | None = None,
        make: Callable[[PlotLook, QWidget], PlotView] = PlotView,
    ) -> None:
        super().__init__(parent)
        self.view = make(look, self)
        right = QVBoxLayout(self)
        right.setContentsMargins(0, 0, 0, 0)
        right.setSpacing(0)
        header = QHBoxLayout()
        header.setContentsMargins(AROUND, 4, AROUND, 4)
        header.setSpacing(6)
        #: The paper, and how large the sheet comes out on it.
        self.header = QLabel(self)
        self.header.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.header.setMinimumHeight(HEADER - 8)
        header.addWidget(self.header, 1)
        for text, tip, does in (
            ("\u2212", tr("Zoom out"), lambda: self.view.zoom_by(1.0 / NOTCH)),
            ("+", tr("Zoom in"), lambda: self.view.zoom_by(NOTCH)),
            (tr("Whole"), tr("The whole paper"), self.view.zoom_whole),
        ):
            button = QPushButton(text, self)
            button.setToolTip(tip)
            button.setAccessibleName(tip)
            button.setAutoDefault(False)
            small(button, max(BUTTON, button.fontMetrics().horizontalAdvance(text) + 18), BUTTON)
            button.clicked.connect(lambda _on=False, does=does: does())
            header.addWidget(button)
        right.addLayout(header)
        #: What to know before plotting, and what can be done about it.
        self.notice_bar = QWidget(self)
        self.notice_bar.setObjectName("plot_notice")
        row = QHBoxLayout(self.notice_bar)
        row.setContentsMargins(AROUND, 6, AROUND, 6)
        row.setSpacing(6)
        row.addWidget(WarningMark(self.notice_bar))
        self.notice = QLabel(self.notice_bar)
        self.notice.setWordWrap(True)
        row.addWidget(self.notice, 1)
        #: The button of each thing that may be done.
        self.remedies: dict[Remedy, QPushButton] = {}
        for remedy, (name, act) in remedies.items():
            button = QPushButton(name, self.notice_bar)
            button.setAutoDefault(False)
            button.clicked.connect(lambda _on=False, act=act: act())
            self.remedies[remedy] = button
            row.addWidget(button)
        self.notice_bar.hide()
        right.addWidget(self.notice_bar)
        right.addWidget(self.view, 1)

    def say(self, header: str, notice: str, remedies: Collection[Remedy] = ()) -> None:
        """What it is, and what to know of it, empty for nothing."""
        self.header.setText(header)
        self.header.setToolTip(header)
        self.notice.setText(notice)
        self.notice_bar.setHidden(not notice)
        for remedy, button in self.remedies.items():
            button.setHidden(remedy not in remedies)


def line_across(parent: QWidget) -> QWidget:
    """The line over a window's last buttons."""
    line = QWidget(parent)
    line.setFixedHeight(1)
    line.setAutoFillBackground(True)
    line.setBackgroundRole(QPalette.ColorRole.Mid)
    return line


class WarningMark(QWidget):
    """A triangle in the house orange."""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setFixedSize(16, 16)

    def paintEvent(self, _event: QEvent) -> None:  # noqa: N802 (Qt API)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        shape = QPainterPath()
        shape.moveTo(8, 1.5)
        shape.lineTo(15, 14)
        shape.lineTo(1, 14)
        shape.closeSubpath()
        painter.fillPath(shape, accent(self.palette()))
        painter.setPen(self.palette().window().color())
        painter.drawText(self.rect().adjusted(0, 2, 0, 0), Qt.AlignmentFlag.AlignCenter, "!")
        painter.end()
