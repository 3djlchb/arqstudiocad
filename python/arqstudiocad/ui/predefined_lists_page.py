"""Interface Settings > Predefined Lists (ADR 0060 D5): how every dropdown
of the application opens.

On the left, the dropdowns by where they are, one or several chosen; in the
middle, the settings of those chosen, a change going to all of them; on the
right, the first one chosen, open as it will look."""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import replace

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QPainter, QPaintEvent
from PySide6.QtWidgets import (
    QAbstractItemView,
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QSizePolicy,
    QStyle,
    QStyleOptionComboBox,
    QToolButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from arqstudiocad.core import CadDocument
from arqstudiocad.i18n import tr
from arqstudiocad.ui.app_style import SearchBar
from arqstudiocad.ui.list_settings import (
    DEFAULTS,
    DROPDOWN_ROWS,
    FEWEST_ROWS,
    MOST_ROWS,
    ListSettings,
    matches,
    ordered_rows,
)
from arqstudiocad.ui.predefined_lists import (
    COMPUTER,
    DIALOGS,
    DRAWING,
    FIXED,
    PALETTES,
    RECENT,
    RIBBON,
    ListGroup,
    PredefinedList,
    Row,
    example_drawing,
    predefined_lists,
)

#: The filters beside those by place.
_ALL, _OF_DRAWING = "all", "of_drawing"
_KEY = Qt.ItemDataRole.UserRole
_NAME, _HOLDS, _ROWS, _BAR, _SEARCH = range(5)

#: The width of the control the preview shows.
CONTROL_WIDTH = 190

#: A button that stays pressed while its choice holds.
CHOICE_SHEET = """
QPushButton { padding: 3px 10px; border: 1px solid palette(placeholder-text); border-radius: 4px; }
QPushButton:hover, QPushButton:focus { border-color: palette(highlight); }
QPushButton:checked { background: palette(highlight); color: palette(highlighted-text);
    border-color: palette(highlight); }
"""
#: The dark theme's boxes were as dark as the rows.
BOX_SHEET = """
QTreeView::indicator:unchecked { border: 1px solid palette(placeholder-text);
    border-radius: 2px; }
"""


class SettingChoices(QWidget):
    """One setting: its title, its choices side by side, and what it does."""

    def __init__(
        self,
        title: str,
        hint: str,
        choices: Sequence[tuple[str, object]],
        chosen: Callable[[object], None],
    ) -> None:
        super().__init__()
        self._title = title
        self.title = QLabel(title)
        self.setAccessibleName(title)
        self.group = QButtonGroup(self)
        self.buttons: dict[object, QPushButton] = {}
        row = QHBoxLayout()
        row.setSpacing(4)
        for name, value in choices:
            button = QPushButton(name)
            button.setCheckable(True)
            button.setStyleSheet(CHOICE_SHEET)
            button.setAutoDefault(False)
            button.clicked.connect(lambda _checked, value=value: chosen(value))
            self.group.addButton(button)
            self.buttons[value] = button
            row.addWidget(button)
        row.addStretch(1)
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(4)
        column.addWidget(self.title)
        column.addLayout(row)
        column.addWidget(hint_line(hint))

    def show_value(self, value: object, varies: bool) -> None:
        """``value`` pressed; none where the lists chosen differ."""
        self.group.setExclusive(False)
        for each, button in self.buttons.items():
            button.setChecked(not varies and each == value)
        self.group.setExclusive(True)
        self.title.setText(f"{self._title} · {tr('*Varies*')}" if varies else self._title)


class _ClosedList(QWidget):
    """A dropdown as it is while closed; it does not open."""

    def __init__(self) -> None:
        super().__init__()
        self.text = ""
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)

    def sizeHint(self) -> QSize:  # noqa: N802 (Qt API)
        return QSize(CONTROL_WIDTH, self.fontMetrics().height() + 10)

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802 (Qt API)
        option = QStyleOptionComboBox()
        option.initFrom(self)
        option.editable = False
        option.currentText = self.text
        painter = QPainter(self)
        style = self.style()
        style.drawComplexControl(QStyle.ComplexControl.CC_ComboBox, option, painter, self)
        style.drawControl(QStyle.ControlElement.CE_ComboBoxLabel, option, painter, self)
        painter.end()


class ListPreview(QWidget):
    """One dropdown open, with its own rows, as its settings say."""

    def __init__(self) -> None:
        super().__init__()
        self.title = QLabel()
        self.title.setWordWrap(True)
        bold = self.title.font()
        bold.setBold(True)
        self.title.setFont(bold)
        self.closed = _ClosedList()
        self.list = QListWidget()
        self.list.setObjectName("list_preview")
        self.list.setFrameShape(QFrame.Shape.NoFrame)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.search = SearchBar(self.list)
        self.search.field.textChanged.connect(self._filter)
        self.open = QFrame()
        self.open.setFrameShape(QFrame.Shape.Box)
        self.open.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Maximum)
        inside = QVBoxLayout(self.open)
        inside.setContentsMargins(0, 0, 0, 0)
        inside.setSpacing(0)
        inside.addWidget(self.search)
        inside.addWidget(self.list, 1)
        self.note = hint_line("")
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.addWidget(self.title)
        column.addSpacing(4)
        column.addWidget(self.closed)
        column.addWidget(self.open, 100)
        column.addWidget(self.note)
        column.addStretch(1)

    def show_list(self, title: str, rows: Sequence[Row], look: ListSettings) -> None:
        """The list named ``title`` with ``rows``, opened as ``look``."""
        self.title.setText(tr("Preview: {name}", name=title))
        names = [name for name, _icon in rows]
        order = ordered_rows(names) if look.order == "alphabetical" else range(len(rows))
        self.list.clear()
        sample = QSize(0, 0)
        for row in order:
            name, icon = rows[row]
            item = QListWidgetItem(name or "")
            self.list.addItem(item)
            if name is None:
                item.setFlags(Qt.ItemFlag.NoItemFlags)
                item.setSizeHint(QSize(1, 5))
                line = QFrame()
                line.setFrameShape(QFrame.Shape.HLine)
                self.list.setItemWidget(item, line)
            elif icon is not None and look.samples:
                item.setIcon(icon)
                for size in icon.availableSizes()[:1]:
                    sample = sample.expandedTo(size)
        self.list.setIconSize(sample if sample.width() else QSize(16, 16))
        self.closed.text = next((name for name in names if name), "")
        self.closed.update()
        self.search.field.clear()
        self.search.setVisible(look.searched(len(rows)))
        policy = Qt.ScrollBarPolicy
        self.list.setVerticalScrollBarPolicy(
            policy.ScrollBarAlwaysOn if look.bar == "always" else policy.ScrollBarAsNeeded
        )
        shown = min(look.rows, len(rows))
        self.list.setMaximumHeight(sum(self.list.sizeHintForRow(row) for row in range(shown)))
        self.list.setMinimumHeight(min(self.list.maximumHeight(), 60))
        width = CONTROL_WIDTH
        if look.width == "longest":
            bar = self.list.verticalScrollBar().sizeHint().width()  # as popup_width
            needed = self.list.sizeHintForColumn(0) + 2 * self.open.frameWidth()
            width = max(width, needed + (bar if look.scrolled(len(rows)) else 0))
        self.open.setFixedWidth(width)
        self.note.setText(
            tr(
                "Shows {shown} of {count}: the rest with the scroll bar, the mouse "
                "wheel or the arrow keys.",
                shown=shown,
                count=len(rows),
            )
            if shown < len(rows)
            else tr("All its rows fit: {count}.", count=len(rows))
        )
        self.closed.show()
        self.open.show()

    def show_nothing(self) -> None:
        self.title.setText(tr("Preview"))
        self.closed.hide()
        self.open.hide()
        self.note.setText(tr("Choose a list to see it."))

    def _filter(self, typed: str) -> None:
        typed = typed.strip()
        for row in range(self.list.count()):
            name = self.list.item(row).text()
            self.list.setRowHidden(row, bool(typed) and not (name and matches(name, typed)))


class PredefinedListsPage(QWidget):
    """The Predefined Lists page."""

    def __init__(
        self,
        lists: Mapping[str, ListSettings],
        document: CadDocument | None = None,
        groups: Sequence[ListGroup] | None = None,
    ) -> None:
        """``lists``: the settings now of those that do not open as the
        defaults; ``document``: the drawing whose rows the preview shows."""
        super().__init__()
        self.setObjectName("predefined_lists_page")
        self._document = document if document is not None and document.is_open else None
        self._groups = tuple(predefined_lists() if groups is None else groups)
        self._lists = {each.key: each for group in self._groups for each in group.lists}
        self._places = {each.key: group for group in self._groups for each in group.lists}
        self._looks = dict(lists)
        self._chosen: set[str] = set()
        self._items: dict[str, QTreeWidgetItem] = {}
        self._place = _ALL
        self._filling = False
        #: The box of the row pressed, to tell a click on it from one on
        #: the name.
        self._pressed: Qt.CheckState | None = None

        about = hint_line(
            tr(
                "The application's dropdown lists: how many rows each one shows when it "
                "opens, its scroll bar, search, samples and order. One or several at a time."
            )
        )
        panes = QHBoxLayout()
        panes.setSpacing(14)
        panes.addLayout(self._left(), 5)
        panes.addWidget(self._middle())
        self.preview = ListPreview()
        panes.addWidget(self.preview, 3)
        layout = QVBoxLayout(self)
        layout.addWidget(about)
        layout.addLayout(panes, 1)
        self._fill()
        self.choose([next(iter(self._lists))])

    # What it holds

    def settings(self) -> dict[str, ListSettings]:
        """The lists that do not open as the defaults."""
        return {key: look for key, look in self._looks.items() if look != DEFAULTS}

    def chosen(self) -> list[PredefinedList]:
        """The lists chosen, in the page's order."""
        return [each for key, each in self._lists.items() if key in self._chosen]

    def shown(self) -> list[PredefinedList]:
        """The lists the search and the filter leave."""
        typed = self.search.text().strip()
        return [
            each
            for key, each in self._lists.items()
            if self._place in (_ALL, self._places[key].place)
            or (self._place == _OF_DRAWING and each.holds == DRAWING)
            if not typed or matches(f"{each.name} {self._places[key].title}", typed)
        ]

    def look_of(self, key: str) -> ListSettings:
        return self._looks.get(key, DEFAULTS)

    # Changes

    def choose(self, keys: Sequence[str]) -> None:
        """Chooses the lists ``keys`` alone."""
        self._chosen = set(keys)
        self._show_chosen()

    def change(self, **values: object) -> None:
        """Gives every list chosen the settings ``values``."""
        for each in self.chosen():
            self._looks[each.key] = replace(self.look_of(each.key), **values)  # type: ignore[arg-type]
        self._show_chosen()

    def step_rows(self, step: int) -> None:
        """One row more or less, from what the lists chosen share."""
        rows = {self.look_of(each.key).rows for each in self.chosen()}
        now = rows.pop() if len(rows) == 1 else DROPDOWN_ROWS
        self.change(rows=min(MOST_ROWS, max(FEWEST_ROWS, now + step)))

    def reset_chosen(self) -> None:
        for each in self.chosen():
            self._looks.pop(each.key, None)
        self._show_chosen()

    def reset_all(self) -> None:
        self._looks.clear()
        self._show_chosen()

    # Its parts

    def _left(self) -> QVBoxLayout:
        self.search = QLineEdit()
        self.search.setObjectName("lists_search")
        self.search.setPlaceholderText(tr("Search for a list…"))
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(lambda _text: self._fill())
        self.count = QLabel()
        top = QHBoxLayout()
        top.addWidget(self.search, 1)
        top.addWidget(self.count)

        self.filters = QButtonGroup(self)
        chips = QHBoxLayout()
        chips.setSpacing(4)
        for name, place in (
            (tr("All lists"), _ALL),
            (tr("Ribbon"), RIBBON),
            (tr("Palettes"), PALETTES),
            (tr("Dialogs"), DIALOGS),
            (tr("With the drawing's content"), _OF_DRAWING),
        ):
            chip = QPushButton(name)
            chip.setObjectName(f"lists_{place}")
            chip.setCheckable(True)
            chip.setChecked(place == _ALL)
            chip.setStyleSheet(CHOICE_SHEET)
            chip.setAutoDefault(False)
            chip.clicked.connect(lambda _checked, place=place: self._filter_by(place))
            self.filters.addButton(chip)
            chips.addWidget(chip)
        chips.addStretch(1)

        self.tree = QTreeWidget()
        self.tree.setObjectName("predefined_lists")
        self.tree.setHeaderLabels([tr("List"), tr("Contents"), tr("Rows"), tr("Bar"), tr("Search")])
        self.tree.setStyleSheet(BOX_SHEET)
        self.tree.setRootIsDecorated(False)
        self.tree.setItemsExpandable(False)
        self.tree.setIndentation(8)
        self.tree.setUniformRowHeights(True)
        self.tree.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        header = self.tree.header()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(_NAME, QHeaderView.ResizeMode.Stretch)
        self.tree.itemPressed.connect(self._row_pressed)
        self.tree.itemClicked.connect(self._row_clicked)
        self.tree.itemChanged.connect(self._box_changed)

        every, none = QPushButton(tr("Select all")), QPushButton(tr("Select none"))
        every.clicked.connect(lambda: self.choose([each.key for each in self.shown()]))
        none.clicked.connect(lambda: self.choose([]))
        self.select_all, self.select_none = every, none
        bottom = QHBoxLayout()
        bottom.addWidget(every)
        bottom.addWidget(none)
        bottom.addWidget(
            hint_line(tr("Click a name: that list alone. Click its box: add it or take it away.")),
            1,
        )
        for button in (every, none):
            button.setAutoDefault(False)
        column = QVBoxLayout()
        column.addLayout(top)
        column.addLayout(chips)
        column.addWidget(self.tree, 1)
        column.addLayout(bottom)
        return column

    def _middle(self) -> QWidget:
        self.settings_title = QLabel()
        bold = self.settings_title.font()
        bold.setBold(True)
        self.settings_title.setFont(bold)
        self.settings_title.setWordWrap(True)
        self.settings_note = hint_line("")

        self.fewer, self.more = QToolButton(), QToolButton()
        self.rows_shown = QLabel()
        self.rows_shown.setObjectName("list_rows")
        self.rows_shown.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.rows_shown.setFrameShape(QFrame.Shape.StyledPanel)
        self.rows_shown.setMinimumWidth(64)
        rows = QHBoxLayout()
        for button, text, name, step in (
            (self.fewer, "\N{MINUS SIGN}", tr("Fewer rows"), -1),
            (self.more, "+", tr("More rows"), 1),
        ):
            button.setText(text)
            button.setAccessibleName(name)
            button.setToolTip(name)
            button.setAutoRepeat(True)
            button.setFixedWidth(28)
            button.clicked.connect(lambda _checked=False, step=step: self.step_rows(step))
        rows.addWidget(self.fewer)
        rows.addWidget(self.rows_shown)
        rows.addWidget(self.more)
        rows.addWidget(
            hint_line(
                tr(
                    "{fewest} to {most}, {default} by default",
                    fewest=FEWEST_ROWS,
                    most=MOST_ROWS,
                    default=DROPDOWN_ROWS,
                )
            ),
            1,
        )

        self.choices = {
            "bar": SettingChoices(
                tr("Scroll bar"),
                tr("On the right of the list, for the rows that do not fit."),
                [(tr("When needed"), "needed"), (tr("Always"), "always")],
                lambda value: self.change(bar=value),
            ),
            "width": SettingChoices(
                tr("Width when open"),
                tr("Wider than the control if a name does not fit."),
                [(tr("As the control"), "control"), (tr("As the longest name"), "longest")],
                lambda value: self.change(width=value),
            ),
            "search": SettingChoices(
                tr("Search as you type"),
                tr("A field on top that filters the rows as you type."),
                [
                    (tr("If not all rows fit"), "long"),
                    (tr("Always"), "always"),
                    (tr("Never"), "never"),
                ],
                lambda value: self.change(search=value),
            ),
            "samples": SettingChoices(
                tr("Samples"),
                tr("The color, line or picture beside the name."),
                [(tr("Shown"), True), (tr("Name only"), False)],
                lambda value: self.change(samples=value),
            ),
            "order": SettingChoices(
                tr("Order"),
                tr("ByLayer and ByBlock always stay first."),
                [(tr("As the drawing's"), "drawing"), (tr("Alphabetical"), "alphabetical")],
                lambda value: self.change(order=value),
            ),
        }

        self.reset_button = QPushButton(tr("Reset chosen"))
        self.reset_button.clicked.connect(self.reset_chosen)
        self.reset_all_button = QPushButton(tr("Reset all"))
        self.reset_all_button.clicked.connect(self.reset_all)
        resets = QHBoxLayout()
        for reset in (self.reset_button, self.reset_all_button):
            reset.setAutoDefault(False)
            resets.addWidget(reset)
        resets.addStretch(1)

        pane = QFrame()
        pane.setFrameShape(QFrame.Shape.StyledPanel)
        pane.setFixedWidth(330)
        column = QVBoxLayout(pane)
        column.setSpacing(10)
        column.addWidget(self.settings_title)
        column.addWidget(self.settings_note)
        column.addWidget(QLabel(tr("Rows shown when open")))
        column.addLayout(rows)
        for choices in self.choices.values():
            column.addWidget(choices)
        column.addStretch(1)
        column.addLayout(resets)
        return pane

    # Shown

    def _filter_by(self, place: str) -> None:
        self._place = place
        self._fill()

    def _fill(self) -> None:
        """The rows of the left, by group, as the search and filter leave."""
        holds = {
            DRAWING: tr("The drawing's"),
            FIXED: tr("Fixed"),
            RECENT: tr("Fixed and recent"),
            COMPUTER: tr("The computer's"),
        }
        self._filling = True
        try:
            self.tree.clear()
            self._items.clear()
            shown = self.shown()
            for group in self._groups:
                lists = [each for each in group.lists if each in shown]
                if not lists:
                    continue
                title = QTreeWidgetItem([group.title, tr("Select group")])
                title.setFlags(Qt.ItemFlag.ItemIsEnabled)
                bold = title.font(_NAME)
                bold.setBold(True)
                title.setFont(_NAME, bold)
                title.setForeground(_HOLDS, self.palette().link())
                title.setData(_NAME, _KEY, [each.key for each in lists])
                for column in range(self.tree.columnCount()):
                    title.setBackground(column, self.palette().button())
                self.tree.addTopLevelItem(title)
                for each in lists:
                    item = QTreeWidgetItem([each.name, holds[each.holds]])
                    item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsUserCheckable)
                    item.setData(_NAME, _KEY, each.key)
                    title.addChild(item)
                    self._items[each.key] = item
                title.setExpanded(True)
        finally:
            self._filling = False
        self._show_chosen()

    def _show_chosen(self) -> None:
        """The boxes, the settings and the preview, as the lists chosen."""
        bars = {"needed": tr("If needed"), "always": tr("Always")}
        searches = {"long": tr("If long"), "always": tr("Always"), "never": tr("Never")}
        self._filling = True
        try:
            for key, item in self._items.items():
                on, look = key in self._chosen, self.look_of(key)
                item.setCheckState(_NAME, Qt.CheckState.Checked if on else Qt.CheckState.Unchecked)
                item.setText(_ROWS, str(look.rows))
                item.setText(_BAR, bars[look.bar])
                item.setText(_SEARCH, searches[look.search])
                tint = self.palette().highlight().color()
                tint.setAlpha(50 if on else 0)
                for column in range(self.tree.columnCount()):
                    item.setBackground(column, tint)
        finally:
            self._filling = False
        chosen = self.chosen()
        count = tr("{chosen} of {count} chosen", chosen=len(chosen), count=len(self._lists))
        if self.search.text().strip():
            count += " · " + tr("{found} found", found=len(self._items))
        self.count.setText(count)
        self._show_settings(chosen)
        if chosen:
            first = chosen[0]
            document = self._document or example_drawing()
            self.preview.show_list(first.name, first.rows(document), self.look_of(first.key))
        else:
            self.preview.show_nothing()

    def _show_settings(self, chosen: Sequence[PredefinedList]) -> None:
        if not chosen:
            title, note = tr("No list chosen"), tr("Choose one or several lists on the left.")
        elif len(chosen) == 1:
            title = tr("Settings of “{name}”", name=chosen[0].name)
            note = self._places[chosen[0].key].title
        else:
            title = tr("Settings of {count} lists", count=len(chosen))
            note = tr("A change goes to all of them. *Varies* where they differ.")
        self.settings_title.setText(title)
        self.settings_note.setText(note)
        looks = [self.look_of(each.key) for each in chosen]
        rows = {look.rows for look in looks}
        self.rows_shown.setText(
            tr("*Varies*") if len(rows) > 1 else str(rows.pop()) if rows else "—"
        )
        shared = looks[0].rows if looks and all(e.rows == looks[0].rows for e in looks) else None
        self.fewer.setEnabled(bool(looks) and shared != FEWEST_ROWS)
        self.more.setEnabled(bool(looks) and shared != MOST_ROWS)
        for name, choices in self.choices.items():
            values = {getattr(look, name) for look in looks}
            choices.show_value(next(iter(values), None), len(values) > 1)
            choices.setEnabled(bool(looks))
        # Most lists have names alone.
        self.choices["samples"].setEnabled(any(each.samples for each in chosen))
        self.reset_button.setEnabled(any(look != DEFAULTS for look in looks))
        self.reset_all_button.setEnabled(bool(self.settings()))

    # Clicks

    def _row_pressed(self, item: QTreeWidgetItem) -> None:
        self._pressed = item.checkState(_NAME)

    def _row_clicked(self, item: QTreeWidgetItem, column: int) -> None:
        key = item.data(_NAME, _KEY)
        if item.parent() is None:
            if column == _HOLDS:
                self.choose(key)
        elif item.checkState(_NAME) == self._pressed:  # not on its box
            self.choose([key])

    def _box_changed(self, item: QTreeWidgetItem) -> None:
        if self._filling or item.parent() is None:
            return
        key = item.data(_NAME, _KEY)
        if item.checkState(_NAME) == Qt.CheckState.Checked:
            self._chosen.add(key)
        else:
            self._chosen.discard(key)
        self._show_chosen()


def hint_line(text: str) -> QLabel:
    """A line that explains, fainter than what it explains."""
    label = QLabel(text)
    label.setWordWrap(True)
    label.setForegroundRole(label.palette().ColorRole.PlaceholderText)
    return label
