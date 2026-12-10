"""The custom mark beside what the user made (ADR 0050 D6).

A filled silhouette, head and shoulders, in the theme's stroke color, on
the right of an item the user made rather than one built in: POLAR's
additional angles in the status bar's menu and in Drafting Settings'
list. On a highlighted row it is drawn in the highlighted text's color.
"""

from typing import cast

from PySide6.QtCore import QEvent, QModelIndex, QPersistentModelIndex, QRect, QSize
from PySide6.QtGui import QAction, QColor, QPainter, QPaintEvent, QPalette, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QMenu,
    QProxyStyle,
    QStyle,
    QStyledItemDelegate,
    QStyleOption,
    QStyleOptionViewItem,
    QWidget,
)

from arqstudiocad.ui.command_icons import SMALL_ICON, mark_icon
from arqstudiocad.ui.theme import Theme

#: Space kept on an item's right for the mark: its side and a margin each
#: side of it.
MARK_MARGIN = 6
MARK_SPACE = SMALL_ICON + 2 * MARK_MARGIN


def palette_theme(palette: QPalette) -> Theme:
    """The theme a palette belongs to, by its windows' lightness."""
    return "dark" if palette.color(QPalette.ColorRole.Window).lightness() < 128 else "light"


def mark_pixmap(palette: QPalette, ratio: float, color: QColor | None = None) -> QPixmap:
    """The custom mark at the small icons' side for ``palette``'s theme,
    drawn at the screen's pixel ``ratio``; all of it in ``color`` when one
    is given (a highlighted row)."""
    icon = mark_icon("custom", palette_theme(palette))
    pixmap = icon.pixmap(QSize(SMALL_ICON, SMALL_ICON), ratio)
    if color is not None:
        painter = QPainter(pixmap)
        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
        painter.fillRect(pixmap.rect(), color)
        painter.end()
    return pixmap


def mark_rect(item: QRect) -> QRect:
    """Where the mark goes in an item's rectangle: on its right, centred
    up and down."""
    return QRect(
        item.right() + 1 - MARK_MARGIN - SMALL_ICON,
        item.top() + (item.height() - SMALL_ICON) // 2,
        SMALL_ICON,
        SMALL_ICON,
    )


def paint_mark(painter: QPainter, item: QRect, palette: QPalette, highlighted: bool) -> None:
    """The custom mark on the right of ``item``."""
    color = palette.color(QPalette.ColorRole.HighlightedText) if highlighted else None
    ratio = painter.device().devicePixelRatioF() if painter.device() else 1.0
    painter.drawPixmap(mark_rect(item), mark_pixmap(palette, ratio, color))


class _MarkSpace(QProxyStyle):
    """The application's style, with every item of a menu that shows a
    mark widened by the mark's space, so the highlight and the separators
    reach it."""

    def __init__(self, menu: "MarkedMenu") -> None:
        super().__init__()
        self.setParent(menu)
        self._menu = menu

    def sizeFromContents(  # noqa: N802 (Qt's name)
        self,
        kind: QStyle.ContentsType,
        option: QStyleOption,
        size: QSize,
        widget: QWidget | None = None,
    ) -> QSize:
        # Qt takes no widget as well; PySide6's stub says it needs one.
        result = super().sizeFromContents(kind, option, size, cast(QWidget, widget))
        if (
            kind == QStyle.ContentsType.CT_MenuItem
            and widget is self._menu
            and self._menu.shown_marks()
        ):
            result.setWidth(result.width() + MARK_SPACE)
        return result


class MarkedMenu(QMenu):
    """A menu whose user-made items carry the custom mark on their right."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.marked: set[QAction] = set()
        self.setStyle(_MarkSpace(self))

    def mark(self, action: QAction) -> None:
        """Show the custom mark on ``action``'s right."""
        self.marked.add(action)
        self._relayout()

    def unmark(self, action: QAction) -> None:
        self.marked.discard(action)
        self._relayout()

    def _relayout(self) -> None:
        # A style change makes the menu measure its items again.
        QApplication.sendEvent(self, QEvent(QEvent.Type.StyleChange))

    def shown_marks(self) -> list[QAction]:
        """The marked actions listed and visible."""
        listed = set(self.actions())
        return [a for a in self.marked if a in listed and a.isVisible()]

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802 (Qt's name)
        super().paintEvent(event)
        shown = self.shown_marks()
        if not shown:
            return
        painter = QPainter(self)
        for action in shown:
            highlighted = self.activeAction() is action and action.isEnabled()
            paint_mark(painter, self.actionGeometry(action), self.palette(), highlighted)
        painter.end()


class MarkDelegate(QStyledItemDelegate):
    """A list's items, each the user's own, with the custom mark on their
    right."""

    def paint(
        self,
        painter: QPainter,
        option: QStyleOptionViewItem,
        index: QModelIndex | QPersistentModelIndex,
    ) -> None:
        super().paint(painter, option, index)
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        paint_mark(painter, option.rect, option.palette, selected)

    def sizeHint(  # noqa: N802 (Qt's name)
        self, option: QStyleOptionViewItem, index: QModelIndex | QPersistentModelIndex
    ) -> QSize:
        size = super().sizeHint(option, index)
        return QSize(size.width() + MARK_SPACE, max(size.height(), SMALL_ICON + 2))
