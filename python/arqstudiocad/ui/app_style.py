"""The application's style: Fusion, and every dropdown a `Dropdown`, which
opens as a list of at most its visible rows and a scroll bar on its right
(ADR 0060 D4).

Fusion opens a dropdown that cannot be typed in as a "popup" laid over the
control. Qt sizes that popup to all its rows and ignores
``QComboBox.maxVisibleItems``: a drawing with 31 layers opened a layer list
31 rows tall. Here every dropdown opens below its control, as AutoCAD's,
``maxVisibleItems`` rows tall (10 unless a list says otherwise). Widgets
with a style sheet of their own (the ribbon, the palettes) draw through
this style too, so the rule holds for them.

Qt widens only the overlaid popup to its longest row; a list opened below
its control kept the control's width and cut a longer row short (a color
name on Windows). Here the list is as wide as its longest row, never
narrower than its control.

Only the dropdowns get `DropdownStyle`: as the application's style, Qt
asked its Python `styleHint` thousands of times for every widget, which
cost start-up about 80 ms on the reference machine (2026-12-15).

Each dropdown has a fixed key, by which the user gives it other rows, a
search field, another order… in Interface Settings > Predefined Lists
(ADR 0060 D5, ``list_settings``). They are asked as the list opens."""

from PySide6.QtCore import (
    QEvent,
    QModelIndex,
    QObject,
    QPersistentModelIndex,
    QRect,
    QSize,
    Qt,
)
from PySide6.QtGui import QKeyEvent, QPainter, QPalette, QResizeEvent
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLineEdit,
    QListView,
    QProxyStyle,
    QStyle,
    QStyledItemDelegate,
    QStyleFactory,
    QStyleHintReturn,
    QStyleOption,
    QStyleOptionComplex,
    QStyleOptionViewItem,
    QTableView,
    QWidget,
)

from arqstudiocad.i18n import tr
from arqstudiocad.ui.list_settings import matches, ordered_rows, settings_of


class DropdownStyle(QProxyStyle):
    """Fusion, a dropdown opening as a list of its visible rows."""

    def name(self) -> str:
        """Fusion's: what the style is, for whoever asks its name."""
        return self.baseStyle().name()

    def styleHint(  # noqa: N802 (Qt API)
        self,
        hint: QStyle.StyleHint,
        option: QStyleOption | None = None,
        widget: QWidget | None = None,
        returnData: QStyleHintReturn | None = None,  # noqa: N803 (Qt API)
    ) -> int:
        if hint == QStyle.StyleHint.SH_ComboBox_Popup:
            return 0
        return super().styleHint(hint, option, widget, returnData)

    def subControlRect(  # noqa: N802 (Qt API)
        self,
        control: QStyle.ComplexControl,
        option: QStyleOptionComplex,
        sub: QStyle.SubControl,
        widget: QWidget | None = None,
    ) -> QRect:
        # Qt takes no widget here; PySide6's stub asks for one.
        rect = super().subControlRect(control, option, sub, widget)  # type: ignore[arg-type]
        if (
            control == QStyle.ComplexControl.CC_ComboBox
            and sub == QStyle.SubControl.SC_ComboBoxListBoxPopup
            and isinstance(widget, Dropdown)
            and settings_of(widget.key).width == "longest"
        ):
            rect.setWidth(max(rect.width(), popup_width(widget)))
        return rect


def popup_width(box: "Dropdown") -> int:
    """The width ``box``'s list needs to show its longest row whole: the
    row, the scroll bar when the list scrolls, the frames of the list and of
    the window around it."""
    view = box.view()
    width = view.sizeHintForColumn(box.modelColumn()) + 2 * view.frameWidth()
    container = view.parentWidget()
    if isinstance(container, QFrame):
        width += 2 * container.frameWidth()
    if settings_of(box.key).scrolled(box.count()):
        # The bar's own width, as the list lays it out: the style asked
        # without the bar's font can say another (on macOS).
        width += view.verticalScrollBar().sizeHint().width()
    return width


def install_style(app: QApplication) -> None:
    """Gives ``app`` the application's style, Fusion: every widget polished
    again."""
    app.setStyle(QStyleFactory.create("Fusion"))


_dropdown_style: DropdownStyle | None = None


def dropdown_style() -> DropdownStyle:
    """The one style every dropdown shares, made once it is first asked."""
    global _dropdown_style
    if _dropdown_style is None:
        _dropdown_style = DropdownStyle(QStyleFactory.create("Fusion"))
    return _dropdown_style


#: What moves through the open list, or takes or leaves it, typed in the
#: search field too.
_LIST_KEYS = {
    Qt.Key.Key_Up,
    Qt.Key.Key_Down,
    Qt.Key.Key_PageUp,
    Qt.Key.Key_PageDown,
    Qt.Key.Key_Return,
    Qt.Key.Key_Enter,
    Qt.Key.Key_Escape,
}


class SearchBar(QFrame):
    """The field over a list that filters its rows as it is typed in."""

    def __init__(self, view: QAbstractItemView | None = None, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("dropdown_search")
        # The list closes on a press outside its rows.
        self.setAttribute(Qt.WidgetAttribute.WA_NoMousePropagation)
        self.view = view
        self.field = QLineEdit(self)
        self.field.setObjectName("dropdown_search_field")
        self.field.setPlaceholderText(tr("Type to filter…"))
        self.field.setAccessibleName(tr("Search the list"))
        self.field.installEventFilter(self)
        row = QHBoxLayout(self)
        row.setContentsMargins(3, 3, 3, 3)
        row.addWidget(self.field)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802 (Qt API)
        if (
            event.type() == QEvent.Type.KeyPress
            and isinstance(event, QKeyEvent)
            and event.key() in _LIST_KEYS
            and self.view is not None
        ):
            QApplication.sendEvent(self.view, event)
            return True
        return super().eventFilter(watched, event)


def is_separator(index: QModelIndex | QPersistentModelIndex) -> bool:
    """Whether ``index`` is a line between a dropdown's rows, as Qt tells."""
    return bool(index.data(Qt.ItemDataRole.AccessibleDescriptionRole) == "separator")


class _SeparatedRows(QStyledItemDelegate):
    """Draws the rows as Qt's own delegate for a dropdown: a separator as a
    line."""

    def paint(
        self,
        painter: QPainter,
        option: QStyleOptionViewItem,
        index: QModelIndex | QPersistentModelIndex,
    ) -> None:
        if not is_separator(index):
            super().paint(painter, option, index)
            return
        middle = option.rect.center().y()
        painter.save()
        painter.setPen(option.palette.color(QPalette.ColorRole.Mid))
        painter.drawLine(option.rect.left(), middle, option.rect.right(), middle)
        painter.restore()

    def sizeHint(  # noqa: N802 (Qt API)
        self, option: QStyleOptionViewItem, index: QModelIndex | QPersistentModelIndex
    ) -> QSize:
        return QSize(1, 1) if is_separator(index) else super().sizeHint(option, index)


class _OrderedRows(QTableView):
    """A list whose rows are seen in another order than its model's, which
    a QListView cannot: whatever counts a dropdown's rows goes on counting
    the model's."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setShowGrid(False)
        self.setWordWrap(False)
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        for header in (self.horizontalHeader(), self.verticalHeader()):
            header.hide()
            header.setMinimumSectionSize(1)
        self.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.verticalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Fixed)

    def put_in_order(self, rows: list[int]) -> None:
        """Shows the model's ``rows`` one under another, each as tall as in
        a list."""
        header = self.verticalHeader()
        for place, row in enumerate(rows):
            header.moveSection(header.visualIndex(row), place)
            index = self.model().index(row, 0)
            header.resizeSection(row, self.sizeHintForIndex(index).height())


class Dropdown(QComboBox):
    """Every dropdown of the application: a QComboBox that opens as a list
    of at most its rows, as wide as its longest row, or as its settings say.
    A style sheet over it still draws it, through its style."""

    def __init__(self, key: str, parent: QWidget | None = None) -> None:
        """``key``: what its settings are kept by, never changed once
        released; ``predefined_lists`` names each."""
        super().__init__(parent)
        self.key = key
        self._search: SearchBar | None = None
        self.setStyle(dropdown_style())

    def showPopup(self) -> None:  # noqa: N802 (Qt API)
        look = settings_of(self.key)
        self.setMaxVisibleItems(look.rows)
        view = self.view()
        alphabetical = look.order == "alphabetical"
        if alphabetical and not isinstance(view, _OrderedRows):
            view = self._seen_in_order()
        policy = Qt.ScrollBarPolicy
        view.setVerticalScrollBarPolicy(
            policy.ScrollBarAlwaysOn if look.bar == "always" else policy.ScrollBarAsNeeded
        )
        self.show_samples(look.samples)
        self._filter("")
        if isinstance(view, _OrderedRows):
            rows = list(range(self.count()))
            view.put_in_order(ordered_rows(self._names()) if alphabetical else rows)
        searched = look.searched(self.count())
        self._make_room(searched)
        super().showPopup()
        if self._search is not None:
            self._search.setVisible(searched)
            if searched and view.isVisible():
                self._search.field.clear()
                self._search.field.setFocus()

    def watch_view(self, view: QAbstractItemView) -> None:
        """Called with the view of the open list, and again with the one
        that takes its place: what listens to it is put here."""

    def show_samples(self, shown: bool) -> None:
        """Whether the open list draws what stands beside each name."""
        self.view().setIconSize(self.iconSize() if shown else QSize(0, 0))

    def _names(self) -> list[str | None]:
        """Each row's name, None a separator."""
        return [
            None if self._is_separator(row) else self.itemText(row) for row in range(self.count())
        ]

    def _is_separator(self, row: int) -> bool:
        return is_separator(self.model().index(row, self.modelColumn(), self.rootModelIndex()))

    def _seen_in_order(self) -> _OrderedRows:
        """A view that shows the rows in any order, in place of Qt's."""
        delegate = self.itemDelegate()
        own = delegate.parent() is self  # else Qt's, gone with its view
        view = _OrderedRows()
        view.setTextElideMode(self.view().textElideMode())
        view.setIconSize(self.iconSize())
        self.setView(view)
        self.setItemDelegate(delegate if own else _SeparatedRows(self))
        self.watch_view(view)
        return view

    def _make_room(self, searched: bool) -> None:
        """The search field's place over the rows: a margin of the window
        around them, which Qt counts in its height and place."""
        container = self.view().parentWidget()
        if not isinstance(container, QFrame) or (not searched and self._search is None):
            return
        if self._search is None:
            self._search = SearchBar(self.view(), container)
            self._search.field.textChanged.connect(self._filter)
            container.installEventFilter(_AcrossTop(self._search))
        self._search.view = self.view()
        frame = container.frameWidth()
        height = self._search.sizeHint().height() if searched else 0
        container.setContentsMargins(frame, frame + height, frame, frame)

    def _filter(self, typed: str) -> None:
        """Leaves in the open list the rows whose name holds ``typed``, the
        first that can be chosen under the cursor."""
        view = self.view()
        if not isinstance(view, QListView | QTableView):
            return
        typed = typed.strip()
        found = None
        rows = list(range(self.count()))
        if isinstance(view, _OrderedRows):
            rows = [view.verticalHeader().logicalIndex(place) for place in rows]
        for row in rows:
            name = None if self._is_separator(row) else self.itemText(row)
            shown = not typed or (name is not None and matches(name, typed))
            if view.isRowHidden(row) == shown:
                view.setRowHidden(row, not shown)
            index = self.model().index(row, self.modelColumn(), self.rootModelIndex())
            if found is None and shown and index.flags() & Qt.ItemFlag.ItemIsEnabled:
                found = index
        if not view.isVisible():
            return
        if not typed and self.currentIndex() >= 0:
            found = self.model().index(
                self.currentIndex(), self.modelColumn(), self.rootModelIndex()
            )
        if found is None:
            view.clearSelection()
            view.setCurrentIndex(self.rootModelIndex())
        else:
            view.setCurrentIndex(found)
            view.scrollTo(found)


class _AcrossTop(QObject):
    """Keeps the search field across the top of the window it is in."""

    def __init__(self, bar: SearchBar) -> None:
        super().__init__(bar)
        self._bar = bar

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802 (Qt API)
        if isinstance(event, QResizeEvent) and isinstance(watched, QFrame):
            frame = watched.frameWidth()
            height = self._bar.sizeHint().height()
            self._bar.setGeometry(frame, frame, event.size().width() - 2 * frame, height)
        return False
