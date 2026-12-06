"""Columns as wide as what they hold (maintainer, 2026-12-01): a palette's
table gives the drawing the room its titles would take. A title longer
than its column's content is shortened with an ellipsis, and shown whole
in a tooltip. The user may still drag a column wider; the next fill fits
it again."""

from collections.abc import Iterable

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHeaderView, QTableView, QTreeView

#: Room beyond a cell's own size hint, which already holds its margins.
PADDING = 4

#: The narrowest a column goes: an icon and its padding.
MINIMUM = 28


def _header(view: QTableView | QTreeView) -> QHeaderView:
    return view.horizontalHeader() if isinstance(view, QTableView) else view.header()


def fit_columns_to_content(
    view: QTableView | QTreeView, columns: Iterable[int] | None = None
) -> None:
    """Sizes ``columns`` (all by default) to their cells, not to their
    titles; each title shortened with an ellipsis when longer, its full
    text a tooltip. A cell's widget (a preview) counts as its content."""
    header = _header(view)
    model = view.model()
    header.setMinimumSectionSize(MINIMUM)
    # The header elides a title that does not fit, rather than clip it.
    header.setTextElideMode(Qt.TextElideMode.ElideRight)
    wanted = range(header.count()) if columns is None else columns
    for column in wanted:
        header.setSectionResizeMode(column, QHeaderView.ResizeMode.Interactive)
        # Qt's own measure of the cells, their widgets (a preview) included.
        width = view.sizeHintForColumn(column)
        header.resizeSection(column, max(MINIMUM, width + PADDING))
        title = model.headerData(column, Qt.Orientation.Horizontal)
        if title:
            model.setHeaderData(
                column, Qt.Orientation.Horizontal, title, Qt.ItemDataRole.ToolTipRole
            )
