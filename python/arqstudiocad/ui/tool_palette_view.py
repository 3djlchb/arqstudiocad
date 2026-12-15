"""A custom palette's contents (ADR 0058 D5): its tools as buttons, as the
palette's view options say, icons only, icons with their names, or a list;
a text tool a heading across, a separator a line. A click runs the tool.
The same view shows the palette in its dock and in Palette Settings'
preview. A command of the ribbon, a block of the Blocks palette or objects
of the drawing dropped on a palette's dock become its tools there (D14)."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QMimeData, QPoint, QRect, QSize, Qt
from PySide6.QtGui import QDragEnterEvent, QDragMoveEvent, QDropEvent, QFont, QIcon
from PySide6.QtWidgets import (
    QDockWidget,
    QFrame,
    QLabel,
    QLayout,
    QLayoutItem,
    QScrollArea,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from arqstudiocad.i18n import tr
from arqstudiocad.tool_palettes import (
    BLOCK,
    COMMAND,
    HATCH,
    ICONS,
    LIST,
    SEPARATOR,
    TEXT,
    Tool,
    ToolPalette,
    macro_command,
)

#: A tool's icon, by tool.
IconOf = Callable[[Tool], QIcon]
#: Whether a drag carries something a palette takes as tools.
Takes = Callable[[QMimeData], bool]
#: Something dropped on a palette: its id, the drag, the place among its
#: tools it goes to.
Dropped = Callable[[int, QMimeData, int], None]


class FlowLayout(QLayout):
    """Widgets placed left to right, wrapping onto new rows (Qt's own
    example of a flow layout, written again here)."""

    def __init__(self, parent: QWidget | None = None, spacing: int = 4) -> None:
        super().__init__(parent)
        self._items: list[QLayoutItem] = []
        self.setSpacing(spacing)
        self.setContentsMargins(0, 0, 0, 0)

    def addItem(self, item: QLayoutItem) -> None:  # noqa: N802 (Qt API)
        self._items.append(item)

    def count(self) -> int:
        return len(self._items)

    def itemAt(self, index: int) -> QLayoutItem | None:  # noqa: N802 (Qt API)
        return self._items[index] if 0 <= index < len(self._items) else None

    def takeAt(self, index: int) -> QLayoutItem | None:  # noqa: N802 (Qt API)
        return self._items.pop(index) if 0 <= index < len(self._items) else None

    def expandingDirections(self) -> Qt.Orientation:  # noqa: N802 (Qt API)
        return Qt.Orientation(0)

    def hasHeightForWidth(self) -> bool:  # noqa: N802 (Qt API)
        return True

    def heightForWidth(self, width: int) -> int:  # noqa: N802 (Qt API)
        return self._place(QRect(0, 0, width, 0), move=False)

    def setGeometry(self, rect: QRect) -> None:  # noqa: N802 (Qt API)
        super().setGeometry(rect)
        self._place(rect, move=True)

    def sizeHint(self) -> QSize:  # noqa: N802 (Qt API)
        return self.minimumSize()

    def minimumSize(self) -> QSize:  # noqa: N802 (Qt API)
        size = QSize()
        for item in self._items:
            size = size.expandedTo(item.minimumSize())
        return size

    def _place(self, rect: QRect, move: bool) -> int:
        x, y, row = rect.x(), rect.y(), 0
        gap = self.spacing()
        for item in self._items:
            hint = item.sizeHint()
            if x + hint.width() > rect.right() + 1 and row > 0:
                x = rect.x()
                y += row + gap
                row = 0
            if move:
                item.setGeometry(QRect(QPoint(x, y), hint))
            x += hint.width() + gap
            row = max(row, hint.height())
        return y + row - rect.y()


def tool_problem(tool: Tool) -> str | None:
    """Why a tool cannot be used, None when it can: a hatch before
    hatches exist, a kind this version does not know."""
    if not tool.known:
        return tr("This tool is of a kind this version does not know: {kind}.", kind=tool.kind)
    if tool.kind == HATCH:
        return tr("Hatch tools work once hatches exist.")
    if tool.kind == BLOCK and tool.source and not Path(tool.source).is_file():
        return tr("The file {path} cannot be found.", path=tool.source)
    return None


def tool_tip(tool: Tool) -> str:
    """What a tool's button says when the mouse rests on it."""
    problem = tool_problem(tool)
    if problem is not None:
        return problem
    if tool.kind == COMMAND:
        return f"{tool.label}\n{tool.macro}"
    if tool.kind == BLOCK:
        return tr("Insert block {name}", name=tool.block)
    return tool.label


class ToolPaletteView(QWidget):
    """The tools of one palette (see the module)."""

    def __init__(
        self,
        icon_of: IconOf,
        run: Callable[[Tool], None],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("tool-palette-view")
        self._icon_of = icon_of
        self._run = run
        self.palette_shown: ToolPalette | None = None
        #: The tools' buttons, in order: a text tool's and a separator's
        #: are None.
        self.buttons: list[QToolButton | None] = []
        #: Each tool's widget, in order: its button, heading or line.
        self.widgets: list[QWidget] = []
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        #: What is shown, made anew for each palette shown.
        self.body = QWidget(self)
        self._layout.addWidget(self.body)
        self.empty: QLabel | None = None

    def show_palette(self, palette: ToolPalette | None) -> None:
        """Shows ``palette``'s tools anew, as its view options say."""
        self.palette_shown = palette
        self._layout.removeWidget(self.body)
        # Hidden now: deleted only once the event loop comes back.
        self.body.hide()
        self.body.deleteLater()
        self.body = QWidget(self)
        self._layout.addWidget(self.body)
        column = QVBoxLayout(self.body)
        column.setContentsMargins(6, 6, 6, 6)
        column.setSpacing(4)
        self.buttons = []
        self.widgets = []
        self.empty = None
        if palette is None or not palette.tools:
            self.empty = QLabel(tr("This palette has no tools yet."), self.body)
            self.empty.setWordWrap(True)
            self.empty.setEnabled(False)
            column.addWidget(self.empty)
            column.addStretch(1)
            return
        row: QVBoxLayout | FlowLayout | None = None
        for tool in palette.tools:
            if tool.kind in (TEXT, SEPARATOR):
                row = None
                self.buttons.append(None)
                divider = self._divider(tool)
                self.widgets.append(divider)
                column.addWidget(divider)
                continue
            if row is None:
                holder = QWidget(self.body)
                row = QVBoxLayout(holder) if palette.view == LIST else FlowLayout(holder)
                row.setContentsMargins(0, 0, 0, 0)
                row.setSpacing(2 if palette.view == LIST else 4)
                column.addWidget(holder)
            button = self._button(tool, palette)
            row.addWidget(button)
            self.buttons.append(button)
            self.widgets.append(button)
        column.addStretch(1)

    def index_at(self, point: QPoint) -> int:
        """Where a tool dropped at ``point`` (in this view) goes among the
        tools: before the first one past it, reading row by row; last when
        none is."""
        for index, widget in enumerate(self.widgets):
            rect = QRect(widget.mapTo(self, QPoint(0, 0)), widget.size())
            if point.y() < rect.top():
                return index
            if point.y() <= rect.bottom() and point.x() < rect.center().x():
                return index
        return len(self.widgets)

    def _divider(self, tool: Tool) -> QWidget:
        if tool.kind == SEPARATOR:
            line = QFrame(self.body)
            line.setFrameShape(QFrame.Shape.HLine)
            line.setFrameShadow(QFrame.Shadow.Sunken)
            return line
        label = QLabel(tool.label, self.body)
        font = QFont(label.font())
        font.setBold(True)
        label.setFont(font)
        return label

    def _button(self, tool: Tool, palette: ToolPalette) -> QToolButton:
        button = QToolButton(self.body)
        button.setAutoRaise(True)
        button.setIcon(self._icon_of(tool))
        button.setIconSize(QSize(palette.icon_size, palette.icon_size))
        button.setText(tool.label)
        button.setToolTip(tool_tip(tool))
        if palette.view == ICONS:
            button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
        elif palette.view == LIST:
            button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
            button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        else:
            button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
            button.setFixedWidth(max(64, palette.icon_size * 3))
        button.setEnabled(tool_problem(tool) is None)
        button.clicked.connect(lambda _checked=False, t=tool: self._run(t))
        return button


class ToolPaletteDock(QDockWidget):
    """A custom palette in the window: its name as the title, its tools
    scrolled inside."""

    def __init__(
        self,
        palette: ToolPalette,
        icon_of: IconOf,
        run: Callable[[Tool], None],
        parent: QWidget | None = None,
        takes: Takes | None = None,
        dropped: Dropped | None = None,
    ) -> None:
        super().__init__(parent)
        self.palette_id = palette.id
        self._takes = takes
        self._dropped = dropped
        self.setAcceptDrops(takes is not None and dropped is not None)
        self.setObjectName(f"tool_palette_{palette.id}")
        self.view = ToolPaletteView(icon_of, run)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidget(self.view)
        self.setWidget(scroll)
        self.set_palette(palette)

    def set_palette(self, palette: ToolPalette) -> None:
        self.setWindowTitle(palette.name or tr("Untitled palette"))
        self.view.show_palette(palette)

    # Dropping tools on it (D14)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:  # noqa: N802 (Qt API)
        self._consider(event)

    def dragMoveEvent(self, event: QDragMoveEvent) -> None:  # noqa: N802 (Qt API)
        self._consider(event)

    def _consider(self, event: QDragMoveEvent) -> None:
        if self._takes is not None and self._takes(event.mimeData()):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dropEvent(self, event: QDropEvent) -> None:  # noqa: N802 (Qt API)
        if self._dropped is None or self._takes is None or not self._takes(event.mimeData()):
            event.ignore()
            return
        event.acceptProposedAction()
        at = self.view.mapFrom(self, event.position().toPoint())
        self._dropped(self.palette_id, event.mimeData(), self.view.index_at(at))


def command_of_tool(tool: Tool) -> str:
    """The command whose icon a tool shows: its macro's first, INSERT for a
    block; empty for others."""
    if tool.kind == COMMAND:
        return macro_command(tool.macro)
    if tool.kind == BLOCK:
        return "INSERT"
    return ""
