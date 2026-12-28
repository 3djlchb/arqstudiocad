"""A property grid after OpenCADStudio's (ADR 0015): a caption naming what
is shown, then foldable sections of name and value rows.

Read-only for now; editors per value (color, layer, linetype…) come with
selection in milestone 2.5.
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from functools import partial
from typing import cast

from PySide6.QtCore import QModelIndex, QPersistentModelIndex, Qt, Signal
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPalette, QPen, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QCompleter,
    QHeaderView,
    QLabel,
    QStackedLayout,
    QStyle,
    QStyleOptionViewItem,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from arqstudiocad.i18n import tr
from arqstudiocad.ui.app_style import Dropdown
from arqstudiocad.ui.interface_font import dress, follow
from arqstudiocad.ui.panel_style import (
    KeepColoursDelegate,
    apply_property_grid_style,
    steady_icon,
)
from arqstudiocad.value_lists import FIELDS, MAX_TEXT

#: Where a section title keeps its key and its title without the arrow.
KEY = Qt.ItemDataRole.UserRole
TITLE = Qt.ItemDataRole.UserRole + 1
EDIT_KEY = Qt.ItemDataRole.UserRole + 2
DIALOG = Qt.ItemDataRole.UserRole + 3

#: The value a double click on a property edited in a window sends.
EDIT_IN_DIALOG = "__edit_in_dialog__"


#: The lists whose key is not their property's.
_LISTS = {
    "current_linetype": "linetype",
    "spline.point": "spline_point",
    "block_data.currency": "currency",
    **{f"block_data.{each}": "block_value" for each in FIELDS},
    "hatch.pattern": "hatch_pattern",
    "hatch.gradient": "hatch_gradient",
    "hatch.first": "hatch_color",
    "hatch.second": "hatch_color",
    "hatch.background": "hatch_color",
}


def list_key(prop: str) -> str:
    """What the list of property ``prop`` keeps its settings by (ADR 0060
    D5); all of a dimension's open alike, all of a block's data, and a
    hatch's short ones."""
    name = _LISTS.get(prop, prop)
    for kind in ("dimension", "hatch"):
        if name.startswith(f"{kind}."):
            name = kind
    return f"properties.{name}"


@dataclass(frozen=True)
class Choice:
    """One option in a property editor, optionally painted with a swatch."""

    label: str
    value: object
    color: tuple[int, int, int] | None = None
    #: A picture shown before the label, as a linetype's preview.
    icon: QIcon | None = None


@dataclass(frozen=True)
class Property:
    """One displayed property, with an optional editor."""

    key: str
    name: str
    value: str
    editable: bool = False
    choices: Sequence[Choice] = ()
    choice_value: object = None
    accent: bool = False
    searchable: bool = False
    #: A dropdown where a value that is not a row may be typed.
    typed: bool = False
    #: Edited in a window, opened by a double click (several lines of text).
    dialog: bool = False
    #: All a long list has, asked when it opens: ``choices`` has only the
    #: one it shows until then.
    fuller: Callable[[], Sequence[Choice]] | None = field(default=None, compare=False)


@dataclass(frozen=True)
class Section:
    """Rows under a foldable title; ``key`` keeps it folded across refreshes
    and languages."""

    key: str
    title: str
    rows: Sequence[tuple[str, str] | Property]


def _shape(sections: Sequence[Section]) -> list[object]:
    """What of ``sections`` makes their rows and editors: all but the values
    and what a list offers."""
    shape: list[object] = []
    for section in sections:
        shape.append((section.key, section.title))
        for row in section.rows:
            if isinstance(row, Property):
                later = row.fuller is not None
                kind = (row.editable, row.accent, row.searchable, row.typed, row.dialog, later)
                shape.append((row.key, row.name, bool(row.choices), kind))
            else:
                shape.append(row[0])
    return shape


class PropertyGridDelegate(KeepColoursDelegate):
    """Paints property fields and section bands after the reference palette."""

    def __init__(self, tree: QTreeWidget) -> None:
        super().__init__(tree)
        self.tree = tree

    def paint(
        self,
        painter: QPainter,
        option: QStyleOptionViewItem,
        index: QModelIndex | QPersistentModelIndex,
    ) -> None:
        index = cast(QModelIndex, index)
        item = self.tree.itemFromIndex(index)
        if item is None:
            super().paint(painter, option, index)
            return

        column = index.column()
        if item.parent() is None:
            if column == 0:
                self._paint_section(painter, option, item)
            return
        if column == 0:
            option = QStyleOptionViewItem(option)
            option.palette.setColor(
                QPalette.ColorRole.Text,
                QColor(str(self.tree.property("propertyLabelColor") or "#8a8a8a")),
            )
            super().paint(painter, option, index)
            return
        if column == 1:
            self._paint_value(painter, option, index)
            return
        super().paint(painter, option, index)

    def _paint_section(
        self, painter: QPainter, option: QStyleOptionViewItem, item: QTreeWidgetItem
    ) -> None:
        rect = option.rect
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        painter.save()
        painter.fillRect(
            rect,
            QColor(str(self.tree.property("propertySectionColor") or "#3a3a3e")),
        )
        if selected:
            painter.fillRect(rect, QColor(117, 143, 164, 48))
        painter.setPen(QPen(QColor(str(self.tree.property("propertyBorderColor") or "#46464c"))))
        if selected:
            painter.setPen(QPen(QColor(0, 140, 255, 230)))
            painter.drawLine(rect.left(), rect.top(), rect.right(), rect.top())
        painter.drawLine(rect.left(), rect.bottom(), rect.right(), rect.bottom())
        painter.setFont(item.font(0).resolve(option.font))
        painter.setPen(QColor(str(self.tree.property("propertySectionTextColor") or "#e0e0e0")))
        text_rect = rect.adjusted(7, 0, -22, 0)
        painter.drawText(
            text_rect,
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            str(item.data(0, TITLE)),
        )
        center_x = rect.right() - 12
        center_y = rect.center().y()
        if item.isExpanded():
            points = (
                (center_x - 4, center_y - 2),
                (center_x, center_y + 2),
                (center_x + 4, center_y - 2),
            )
        else:
            points = (
                (center_x - 2, center_y - 4),
                (center_x + 2, center_y),
                (center_x - 2, center_y + 4),
            )
        painter.setPen(
            QPen(QColor(str(self.tree.property("propertySectionTextColor") or "#e0e0e0")), 1.5)
        )
        painter.drawLine(*points[0], *points[1])
        painter.drawLine(*points[1], *points[2])
        painter.restore()

    def _paint_value(
        self, painter: QPainter, option: QStyleOptionViewItem, index: QModelIndex
    ) -> None:
        rect = option.rect.adjusted(1, 2, -2, -2)
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        painter.save()
        painter.fillRect(rect, QColor(str(self.tree.property("propertyBaseColor") or "#1e1e20")))
        if selected:
            painter.fillRect(rect, QColor(117, 143, 164, 48))
        painter.setPen(QPen(QColor(str(self.tree.property("propertyBorderColor") or "#46464c"))))
        painter.drawRect(rect)
        if selected:
            painter.setPen(QPen(QColor(0, 140, 255, 230)))
            painter.drawLine(
                option.rect.left(), option.rect.top(), option.rect.right(), option.rect.top()
            )
            painter.drawLine(
                option.rect.left(), option.rect.bottom(), option.rect.right(), option.rect.bottom()
            )
        text_rect = rect.adjusted(6, 0, -4, 0)
        text = str(index.data() or "")
        painter.setFont(option.font)
        metrics = painter.fontMetrics()
        painter.setPen(QColor(str(self.tree.property("propertyTextColor") or "#e0e0e0")))
        painter.drawText(
            text_rect,
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            metrics.elidedText(text, Qt.TextElideMode.ElideRight, text_rect.width()),
        )
        painter.restore()


class _Editor(Dropdown):
    """A property's list, which may get its rows as it opens."""

    opening: Callable[[], None] | None = None

    def showPopup(self) -> None:  # noqa: N802 (Qt API)
        if self.opening is not None:
            self.opening()
        super().showPopup()


class _Rows:
    """The rows of one shape, made: a list in one takes several
    milliseconds to make, so they are kept for the next selection alike."""

    def __init__(self, tree: QTreeWidget) -> None:
        self.tree = tree
        #: None until they are whole: half made, they are not found again.
        self.shape: list[object] | None = None
        #: What each list offers now.
        self.choices: dict[QComboBox, list[Choice]] = {}
        #: The lists that get all their rows when they open.
        self.fuller: dict[QComboBox, Property] = {}


#: The rows kept: of the last kinds of object selected, and of the drawing.
KEPT_ROWS = 8


class PropertyGrid(QWidget):
    property_edited = Signal(str, object)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.caption = QLabel()
        self.caption.setContentsMargins(6, 3, 6, 3)
        self.caption.setAutoFillBackground(True)
        self.caption.setBackgroundRole(QPalette.ColorRole.Base)
        #: The rows made, the last shown first.
        self._kept = [self._new_rows()]
        self._trees = QStackedLayout()
        self._trees.addWidget(self.tree)
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)
        column.addWidget(self.caption)
        column.addLayout(self._trees, 1)
        follow(self, PropertyGrid._fit)
        #: The sections the user folded, by key.
        self.folded: set[str] = set()
        self._filling = False

    @property
    def tree(self) -> QTreeWidget:
        """The rows shown."""
        return self._kept[0].tree

    def _fit(self) -> None:
        for rows in self._kept:
            rows.tree.resizeColumnToContents(0)

    def _new_rows(self) -> _Rows:
        """A tree with no rows yet."""
        tree = QTreeWidget()
        tree.setColumnCount(2)
        tree.setHeaderHidden(True)
        tree.setRootIsDecorated(False)
        tree.setIndentation(10)
        tree.setAlternatingRowColors(False)
        tree.setSelectionMode(QTreeWidget.SelectionMode.SingleSelection)
        tree.setItemDelegate(PropertyGridDelegate(tree))
        apply_property_grid_style(tree)
        header = tree.header()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Interactive)
        header.setStretchLastSection(True)
        tree.itemClicked.connect(self._on_clicked)
        tree.itemDoubleClicked.connect(self._on_double_clicked)
        tree.itemChanged.connect(self._on_item_changed)
        tree.itemExpanded.connect(self._remember)
        tree.itemCollapsed.connect(self._remember)
        return _Rows(tree)

    def _bring(self, shape: list[object]) -> bool:
        """Puts the rows of ``shape`` in front; whether they were made
        already. While a value is being written its rows are not kept: its
        editor would come back with them."""
        front = self._kept[0]
        left = self._kept.pop(0) if self._typing() or front.shape is None else None
        found = next((rows for rows in self._kept if rows.shape == shape), None)
        if found is not None:
            self._kept.remove(found)
        elif front.shape is None and front.tree.topLevelItemCount() == 0:
            found, left = front, None  # the first one, still empty
        else:
            found = self._new_rows()
            self._trees.addWidget(found.tree)
        self._kept.insert(0, found)
        # In front before the others go, so the keyboard passes to it.
        self._trees.setCurrentWidget(found.tree)
        if left is not None:
            self._drop(left)
        while len(self._kept) > KEPT_ROWS:
            self._drop(self._kept.pop())
        return found.shape is not None

    def _drop(self, rows: _Rows) -> None:
        self._trees.removeWidget(rows.tree)
        rows.tree.hide()
        rows.tree.deleteLater()

    def show_sections(self, caption: str, sections: Sequence[Section]) -> None:
        self.caption.setText(caption)
        shape = _shape(sections)
        self._filling = True
        try:
            if self._bring(shape):
                self._show_values(sections)
                return
            # Only bold: the family and the size are the grid's then.
            bold = QFont()
            bold.setBold(True)
            for section in sections:
                title = QTreeWidgetItem([section.title])
                title.setData(0, KEY, section.key)
                title.setData(0, TITLE, section.title)
                title.setFont(0, bold)
                self._paint_title(title)
                self.tree.addTopLevelItem(title)
                title.setFirstColumnSpanned(True)
                for prop in section.rows:
                    if isinstance(prop, Property):
                        row = QTreeWidgetItem([prop.name, prop.value])
                        title.addChild(row)
                        row.setData(1, EDIT_KEY, prop.key)
                        if prop.choices:
                            editor = _Editor(list_key(prop.key), self.tree)
                            editor.opening = partial(self._fill, editor)
                            editor.setEditable(prop.searchable or prop.typed)
                            if editor.isEditable():
                                editor.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
                            if prop.accent:
                                editor.setObjectName("propertyAccentEditor")
                            self._offer(editor, prop)
                            if prop.searchable:
                                completer = editor.completer()
                                if completer is not None:
                                    completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
                                    completer.setFilterMode(Qt.MatchFlag.MatchContains)
                                    completer.setCompletionMode(
                                        QCompleter.CompletionMode.PopupCompletion
                                    )
                                editor.setToolTip(tr("Search colors by name, index, or RGB value."))
                            editor.currentIndexChanged.connect(
                                lambda index, combo=editor, key=prop.key: self._choice_changed(
                                    key, combo, index
                                )
                            )
                            line = editor.lineEdit()
                            if prop.typed and line is not None:
                                line.setMaxLength(MAX_TEXT)
                                line.editingFinished.connect(
                                    lambda combo=editor, key=prop.key: self._typed(key, combo)
                                )
                            self.tree.setItemWidget(row, 1, editor)
                        elif prop.dialog:
                            row.setData(1, DIALOG, True)
                        elif prop.editable:
                            row.setFlags(row.flags() | Qt.ItemFlag.ItemIsEditable)
                        row.setToolTip(1, _tip(prop))
                    else:
                        name, value = prop
                        row = QTreeWidgetItem([name, value])
                        title.addChild(row)
                        row.setToolTip(1, value)
                title.setExpanded(section.key not in self.folded)
            self.tree.resizeColumnToContents(0)
            dress(self)
            self._kept[0].shape = shape
        finally:
            self._filling = False

    def _typing(self) -> bool:
        """Whether a value is being written: its editor goes with its row."""
        return self.tree.state() == QTreeWidget.State.EditingState

    def _show_values(self, sections: Sequence[Section]) -> None:
        """Puts the values of ``sections`` in the rows there are: making the
        lists again at every cell an arrow goes over would be seen."""
        for index, section in enumerate(sections):
            title = self.tree.topLevelItem(index)
            if title is None:
                continue
            self._paint_title(title)
            for child, prop in enumerate(section.rows):
                row = title.child(child)
                if row is None:
                    continue
                if not isinstance(prop, Property):
                    row.setText(1, prop[1])
                    row.setToolTip(1, prop[1])
                    continue
                row.setText(1, prop.value)
                row.setToolTip(1, _tip(prop))
                editor = self.tree.itemWidget(row, 1)
                if isinstance(editor, QComboBox):
                    self._offer(editor, prop)
            title.setExpanded(section.key not in self.folded)

    def _fill(self, editor: QComboBox) -> None:
        """A list that opens has all there is."""
        prop = self._kept[0].fuller.get(editor)
        if prop is None or prop.fuller is None:
            return
        self._filling = True
        try:
            self._put(editor, prop, list(prop.fuller()))
        finally:
            self._filling = False

    def _offer(self, editor: QComboBox, prop: Property) -> None:
        """Gives a list what ``prop`` offers, and shows the one it has."""
        if prop.fuller is not None:
            self._kept[0].fuller[editor] = prop
        self._put(editor, prop, list(prop.choices))

    def _put(self, editor: QComboBox, prop: Property, choices: list[Choice]) -> None:
        if self._kept[0].choices.get(editor) != choices:
            self._kept[0].choices[editor] = choices
            editor.clear()
            for choice in choices:
                if choice.icon is not None:
                    editor.addItem(choice.icon, choice.label, choice.value)
                    size = choice.icon.availableSizes()
                    if size:
                        editor.setIconSize(size[0])
                elif choice.color is None:
                    editor.addItem(choice.label, choice.value)
                else:
                    editor.addItem(_swatch(choice.color), choice.label, choice.value)
        values = [choice.value for choice in choices]
        index = values.index(prop.choice_value) if prop.choice_value in values else -1
        editor.setCurrentIndex(index)  # over what was typed and not taken
        if not prop.searchable:  # the column may cut it
            editor.setToolTip(editor.currentText())

    def restyle(self) -> None:
        """Refreshes the palette-specific property appearance for the theme."""
        for rows in self._kept:
            apply_property_grid_style(rows.tree)
            for index in range(rows.tree.topLevelItemCount()):
                title = rows.tree.topLevelItem(index)
                if title is not None:
                    self._paint_title(title)

    def _paint_title(self, title: QTreeWidgetItem) -> None:
        # The application's palette: the theme, even before it reaches here.
        button = QApplication.palette(self).button()
        title.setBackground(0, button)
        title.setBackground(1, button)

    def sections(self) -> list[tuple[str, list[tuple[str, str]]]]:
        """What the grid shows: each section's title and rows."""
        shown = []
        for index in range(self.tree.topLevelItemCount()):
            title = self.tree.topLevelItem(index)
            if title is None:
                continue
            rows = []
            for child in range(title.childCount()):
                row = title.child(child)
                if row is not None:
                    editor = self.tree.itemWidget(row, 1)
                    value = editor.currentText() if isinstance(editor, QComboBox) else row.text(1)
                    rows.append((row.text(0), value))
            shown.append((str(title.data(0, TITLE)), rows))
        return shown

    def _on_clicked(self, item: QTreeWidgetItem) -> None:
        """One click on a section title folds or unfolds it (rows have
        nothing to fold)."""
        item.setExpanded(not item.isExpanded())

    def _remember(self, item: QTreeWidgetItem) -> None:
        key = item.data(0, KEY)
        if not isinstance(key, str) or self._filling:
            return
        if item.isExpanded():
            self.folded.discard(key)
        else:
            self.folded.add(key)
        self.tree.viewport().update()

    def _choice_changed(self, key: str, editor: QComboBox, index: int) -> None:
        if self._filling or index < 0:
            return
        self.property_edited.emit(key, editor.itemData(index))

    def _typed(self, key: str, editor: QComboBox) -> None:
        """What was typed in a dropdown that takes it: a row chosen says so
        itself, and what the property has already is no change."""
        text = editor.currentText().strip()
        row = editor.currentIndex()
        if self._filling or (row >= 0 and text == editor.itemText(row)):
            return
        self.property_edited.emit(key, text)

    def _on_double_clicked(self, item: QTreeWidgetItem) -> None:
        """A double click on a property edited in a window asks for it."""
        if item.data(1, DIALOG):
            self.property_edited.emit(item.data(1, EDIT_KEY), EDIT_IN_DIALOG)

    def _on_item_changed(self, item: QTreeWidgetItem, column: int) -> None:
        if self._filling or column != 1:
            return
        key = item.data(1, EDIT_KEY)
        if isinstance(key, str):
            self.property_edited.emit(key, item.text(1))


def _tip(prop: Property) -> str:
    return tr("Double-click to edit.") if prop.dialog else prop.value


_VARIES = "__varies__"


def _swatch(rgb: tuple[int, int, int]) -> QIcon:
    pixmap = QPixmap(14, 14)
    pixmap.fill(QColor(*rgb))
    painter = QPainter(pixmap)
    painter.setPen(QPalette().color(QPalette.ColorRole.Mid))
    painter.drawRect(0, 0, 13, 13)
    painter.end()
    return steady_icon(pixmap)
