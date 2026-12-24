"""Interface Settings (CUI; ADR 0055): the window that arranges the
interface, opened from the Manage tab's Configuration and Tools > Interface
Settings.

Its first page, Ribbon Tabs, has two parts. The upper one orders the
discipline's tabs (what RIBBONTABS ordered alone before, ADR 0049 D6). The
lower one places the groups and buttons of the tab chosen above: a group
moves left or right within its tab; a button within its group or to the
group before or after it; neither ever to another tab. A
preview shows the tab as the ribbon will. Contextual tabs (Block Editor)
are not listed: they show only in their context.

Its second page, Command Aliases (ADR 0055 D4), lists every alias, one row
each, as AutoCAD's ALIASEDIT: the user adds, changes and deletes their own,
and turns the built-in ones off or on again.

Its third page, Toolbars (ADR 0055 D5), gives the quick access toolbar and
the Classic toolbars their buttons: the commands, by ribbon tab and group,
on the left; the toolbar chosen on the right, its buttons added, removed,
moved, a separator put in, or reset, with a preview. No toolbar is created.

Its fourth page, Predefined Lists (ADR 0060 D5), says how each dropdown of
the application opens (``predefined_lists_page``).

Its fifth page, Custom Lists (ADR 0060 D6), makes the user's own lists of
values, in the drawing and in their library (``custom_lists_page``).

OK gives the choices; Cancel leaves the interface and the drawing as they
were.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QAction, QIcon
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QScrollArea,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QToolBar,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from arqstudiocad.commands import CommandRegistry
from arqstudiocad.commands.aliases import AliasRow, AliasSettings
from arqstudiocad.core import CadDocument, CadValueList
from arqstudiocad.i18n import current_language, fold_name, language_name, tr
from arqstudiocad.ui.app_style import Dropdown
from arqstudiocad.ui.command_icons import SMALL_ICON
from arqstudiocad.ui.custom_lists_page import CustomListsPage
from arqstudiocad.ui.list_settings import ListSettings
from arqstudiocad.ui.predefined_lists_page import PredefinedListsPage
from arqstudiocad.workspaces import (
    CONTROL_PREFIX,
    MENU_PREFIX,
    PANEL_PREFIX,
    QUICK_ACCESS_TOOLBAR,
    RECENT_FILES_BUTTON,
    Arrangement,
    Discipline,
    RibbonGroup,
    RibbonTab,
    ToolbarItems,
    default_toolbars,
    group_commands,
    ordered_tabs,
    placed_buttons,
    tab_arrangement,
)

#: The pages, by name: what RIBBONTABS, ALIASEDIT and TOOLBAR open on.
RIBBON_TABS_PAGE = "ribbon_tabs"
ALIASES_PAGE = "aliases"
TOOLBARS_PAGE = "toolbars"
LISTS_PAGE = "predefined_lists"
#: LISTS's; ``custom_lists:material`` shows the list that field uses.
CUSTOM_LISTS_PAGE = "custom_lists"

#: The command whose icon a ribbon control shows here: the controls have
#: none of their own.
CONTROL_ICONS = {
    "control:current_layer": "LAYER",
    "control:current_linetype": "LINETYPE",
    "control:current_lineweight": "LWDISPLAY",
    "control:text_style": "STYLE",
    "control:dimension_style": "DIMSTYLE",
}


def default_order(discipline: Discipline) -> tuple[str, ...]:
    """The tabs' names in the discipline's own order, contextual ones left out."""
    return tuple(tab.name for tab in discipline.ribbon if tab.context is None)


def control_title(name: str) -> str:
    """A ribbon control's name, as the list shows it."""
    titles = {
        "control:current_layer": tr("Current Layer"),
        "control:current_color": tr("Color"),
        "control:current_linetype": tr("Linetype"),
        "control:current_lineweight": tr("Lineweight"),
        "control:text_style": tr("Text style"),
        "control:text_height": tr("Text height"),
        "control:text_justify": tr("Justification"),
        "control:dimension_style": tr("Dimension style"),
        "control:dimension_associative": tr("Associative dimensions"),
    }
    return titles.get(name, name.removeprefix(CONTROL_PREFIX).replace("_", " "))


def plain(text: str) -> str:
    """A menu label without its mnemonic and ellipsis."""
    return text.replace("&&", "\0").replace("&", "").replace("\0", "&").removesuffix("…")


@dataclass(frozen=True)
class Choices:
    """What the user chose: the tabs' order, and every listed tab's buttons
    as placed (each group named, a group perhaps empty)."""

    order: tuple[str, ...]
    arrangements: Mapping[str, Arrangement]
    #: The user's aliases and the built-in ones turned off; None when the
    #: page was not shown (no command registry given).
    aliases: AliasSettings | None = field(default=None)
    #: Each toolbar's buttons by its name; None when the page was not shown.
    toolbars: Mapping[str, ToolbarItems] | None = field(default=None)
    #: How each dropdown opens, those as the defaults left out; None when
    #: the page was not shown.
    lists: Mapping[str, ListSettings] | None = field(default=None)
    #: The drawing's own lists of values and the values its blocks change,
    #: as ``CadDocument.set_value_lists`` takes them; None when they stay.
    value_lists: tuple[Sequence[CadValueList], Sequence[tuple[str, str, str]]] | None = field(
        default=None
    )
    #: The lists of the user's library; None when they stay.
    library: Sequence[CadValueList] | None = field(default=None)


class RibbonTabsPage(QWidget):
    """The Ribbon Tabs page: the tabs' order above, the chosen tab's
    buttons below."""

    def __init__(
        self,
        discipline: Discipline,
        order: Sequence[str],
        arrangements: Mapping[str, Arrangement],
        actions: Mapping[str, QAction],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("ribbon_tabs_page")
        self._discipline = discipline
        self._actions = actions
        self._tabs = {tab.name: tab for tab in discipline.ribbon if tab.context is None}
        self._owner = {
            name: group
            for tab in self._tabs.values()
            for group in tab.groups
            for name in group.commands
        }
        #: Each tab's buttons as placed now, every group listed.
        self._placed: dict[str, list[tuple[str, list[str]]]] = {
            name: [(g, list(n)) for g, n in placed_buttons(tab, arrangements.get(name, ()))]
            for name, tab in self._tabs.items()
        }

        # The tabs' order.
        self.tab_list = QListWidget()
        self.tab_list.setObjectName("ribbon_tab_list")
        self.tab_list.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.tab_list.currentRowChanged.connect(self._tab_chosen)
        self.tab_list.model().rowsMoved.connect(lambda *_: self._tab_chosen())
        self.up_button = QPushButton(tr("Move &Up"))
        self.up_button.clicked.connect(lambda: self._move_tab(-1))
        self.down_button = QPushButton(tr("Move &Down"))
        self.down_button.clicked.connect(lambda: self._move_tab(1))
        self.default_button = QPushButton(tr("&Default Order"))
        self.default_button.clicked.connect(
            lambda: self._fill_tabs(ordered_tabs(discipline, default_order(discipline)))
        )
        side = QVBoxLayout()
        side.addWidget(self.up_button)
        side.addWidget(self.down_button)
        side.addWidget(self.default_button)
        side.addStretch(1)
        order_row = QHBoxLayout()
        order_row.addWidget(self.tab_list, 1)
        order_row.addLayout(side)
        order_box = QGroupBox(tr("Tab Order"))
        order_layout = QVBoxLayout(order_box)
        order_layout.addWidget(QLabel(tr("The ribbon's tabs, from left to right:")))
        order_layout.addLayout(order_row)

        # The chosen tab's buttons.
        self.button_tree = QTreeWidget()
        self.button_tree.setObjectName("ribbon_button_tree")
        self.button_tree.setHeaderHidden(True)
        self.button_tree.currentItemChanged.connect(lambda *_: self._button_chosen())
        self.left_button = QPushButton(tr("Move &Left"))
        self.left_button.clicked.connect(lambda: self._shift(-1))
        self.left_button.setToolTip(tr("The group or the button chosen, to the left"))
        self.right_button = QPushButton(tr("Move &Right"))
        self.right_button.clicked.connect(lambda: self._shift(1))
        self.right_button.setToolTip(tr("The group or the button chosen, to the right"))
        self.previous_button = QPushButton(tr("To &Previous Group"))
        self.previous_button.clicked.connect(lambda: self._regroup(-1))
        self.next_button = QPushButton(tr("To &Next Group"))
        self.next_button.clicked.connect(lambda: self._regroup(1))
        self.reset_button = QPushButton(tr("Re&set Tab"))
        self.reset_button.clicked.connect(self._reset_tab)
        buttons = QVBoxLayout()
        for button in (
            self.left_button,
            self.right_button,
            self.previous_button,
            self.next_button,
            self.reset_button,
        ):
            buttons.addWidget(button)
        buttons.addStretch(1)
        self.preview = QWidget()
        self.preview.setObjectName("ribbon_tab_preview")
        self._preview_row = QHBoxLayout(self.preview)
        self._preview_row.setContentsMargins(4, 4, 4, 4)
        self._preview_row.setSpacing(2)
        preview_scroll = QScrollArea()
        preview_scroll.setWidgetResizable(True)
        preview_scroll.setWidget(self.preview)
        preview_side = QVBoxLayout()
        preview_side.addWidget(QLabel(tr("The tab, as the ribbon will show it:")))
        preview_side.addWidget(preview_scroll, 1)
        note = QLabel(
            tr(
                "Groups and buttons move only within their own tab: a group left or "
                "right, a button within its group or to another group of the tab."
            )
        )
        note.setWordWrap(True)
        preview_side.addWidget(note)
        place_row = QHBoxLayout()
        place_row.addWidget(self.button_tree, 2)
        place_row.addLayout(buttons)
        place_row.addLayout(preview_side, 3)
        self.place_box = QGroupBox()
        QVBoxLayout(self.place_box).addLayout(place_row)

        layout = QVBoxLayout(self)
        layout.addWidget(order_box)
        layout.addWidget(self.place_box, 1)
        self._fill_tabs(ordered_tabs(discipline, order))

    # What was chosen

    def choices(self) -> Choices:
        """The tabs in the order shown and each one's buttons as placed."""
        names = []
        for row in range(self.tab_list.count()):
            item = self.tab_list.item(row)
            if item is not None:
                names.append(str(item.data(Qt.ItemDataRole.UserRole)))
        arrangements = {
            name: tuple((g, tuple(n)) for g, n in placed) for name, placed in self._placed.items()
        }
        return Choices(tuple(names), arrangements)

    @property
    def current_tab(self) -> str | None:
        """The tab whose buttons show below."""
        item = self.tab_list.currentItem()
        return None if item is None else str(item.data(Qt.ItemDataRole.UserRole))

    @property
    def current_button(self) -> str | None:
        """The button chosen below, if any."""
        item = self.button_tree.currentItem()
        if item is None or item.parent() is None:
            return None
        return str(item.data(0, Qt.ItemDataRole.UserRole))

    @property
    def current_group(self) -> str | None:
        """The group chosen itself below, not one of its buttons, if any."""
        item = self.button_tree.currentItem()
        if item is None or item.parent() is not None:
            return None
        return str(item.data(0, Qt.ItemDataRole.UserRole))

    def choose_group(self, name: str) -> None:
        """Chooses group ``name`` of the tab shown below, as a click would."""
        for index in range(self.button_tree.topLevelItemCount()):
            group = self.button_tree.topLevelItem(index)
            if group is not None and group.data(0, Qt.ItemDataRole.UserRole) == name:
                self.button_tree.setCurrentItem(group)
                return

    def choose_button(self, name: str) -> None:
        """Chooses button ``name`` of the tab shown below."""
        for index in range(self.button_tree.topLevelItemCount()):
            group = self.button_tree.topLevelItem(index)
            if group is None:
                continue
            for child in range(group.childCount()):
                item = group.child(child)
                if item is not None and item.data(0, Qt.ItemDataRole.UserRole) == name:
                    self.button_tree.setCurrentItem(item)
                    return

    # The tabs' order

    def _fill_tabs(self, tabs: Sequence[RibbonTab]) -> None:
        self.tab_list.clear()
        for tab in tabs:
            if tab.context is not None:
                continue
            item = QListWidgetItem(tab.title())
            item.setData(Qt.ItemDataRole.UserRole, tab.name)
            self.tab_list.addItem(item)
        # As high as its tabs, no more: the buttons below get the room.
        rows = sum(self.tab_list.sizeHintForRow(row) for row in range(self.tab_list.count()))
        self.tab_list.setFixedHeight(rows + 2 * self.tab_list.frameWidth() + 4)
        self.tab_list.setCurrentRow(0)
        self._tab_chosen()

    def _move_tab(self, step: int) -> None:
        row = self.tab_list.currentRow()
        target = row + step
        if row < 0 or not 0 <= target < self.tab_list.count():
            return
        item = self.tab_list.takeItem(row)
        self.tab_list.insertItem(target, item)
        self.tab_list.setCurrentRow(target)

    def _tab_chosen(self) -> None:
        row = self.tab_list.currentRow()
        self.up_button.setEnabled(row > 0)
        self.down_button.setEnabled(0 <= row < self.tab_list.count() - 1)
        self._show_buttons()

    # The chosen tab's buttons

    def _show_buttons(self, chosen: str | None = None, group: str | None = None) -> None:
        name = self.current_tab
        self.button_tree.clear()
        if name is None:
            self.place_box.setTitle("")
            self._update_buttons()
            return
        tab = self._tabs[name]
        self.place_box.setTitle(tr("Buttons of the {tab} tab").format(tab=tab.title()))
        titles = {group.name: group.title() for group in tab.groups}
        for group_name, names in self._placed[name]:
            group_item = QTreeWidgetItem([titles[group_name]])
            group_item.setData(0, Qt.ItemDataRole.UserRole, group_name)
            # Chosen, a group moves as a whole (maintainer, 2026-12-14).
            group_item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
            font = group_item.font(0)
            font.setBold(True)
            group_item.setFont(0, font)
            self.button_tree.addTopLevelItem(group_item)
            for button in names:
                item = QTreeWidgetItem([self._title(button)])
                item.setIcon(0, self._icon(button))
                item.setData(0, Qt.ItemDataRole.UserRole, button)
                group_item.addChild(item)
            group_item.setExpanded(True)
        if chosen is not None:
            self.choose_button(chosen)
        elif group is not None:
            self.choose_group(group)
        self._update_buttons()
        self._show_preview()

    def _where(self) -> tuple[int, int] | None:
        """The chosen button's group and place in it."""
        name, button = self.current_tab, self.current_button
        if name is None or button is None:
            return None
        for g, (_group, names) in enumerate(self._placed[name]):
            if button in names:
                return g, names.index(button)
        return None

    def _shift(self, step: int) -> None:
        name, group = self.current_tab, self.current_group
        if name is not None and group is not None:
            placed = self._placed[name]
            g = next(i for i, (n, _b) in enumerate(placed) if n == group)
            h = g + step
            if 0 <= h < len(placed):
                placed[g], placed[h] = placed[h], placed[g]
                self._show_buttons(group=group)
            return
        at = self._where()
        if at is None or name is None:
            return
        g, i = at
        names = self._placed[name][g][1]
        j = i + step
        if not 0 <= j < len(names):
            return
        names[i], names[j] = names[j], names[i]
        self._show_buttons(names[j])

    def _regroup(self, step: int) -> None:
        at = self._where()
        name = self.current_tab
        if at is None or name is None:
            return
        g, i = at
        placed = self._placed[name]
        h = g + step
        if not 0 <= h < len(placed):
            return
        button = placed[g][1].pop(i)
        # Last in the group before, first in the group after: next to
        # where it was.
        if step < 0:
            placed[h][1].append(button)
        else:
            placed[h][1].insert(0, button)
        self._show_buttons(button)

    def _reset_tab(self) -> None:
        name = self.current_tab
        if name is None:
            return
        self._placed[name] = [(g, list(n)) for g, n in tab_arrangement(self._tabs[name])]
        self._show_buttons()

    def _button_chosen(self) -> None:
        self._update_buttons()
        self._show_preview()

    def _update_buttons(self) -> None:
        at = self._where()
        name = self.current_tab
        placed = self._placed[name] if name is not None else []
        size = len(placed[at[0]][1]) if at is not None else 0
        group = self.current_group
        g = next((i for i, (n, _b) in enumerate(placed) if n == group), None)
        self.left_button.setEnabled((at is not None and at[1] > 0) or (g is not None and g > 0))
        self.right_button.setEnabled(
            (at is not None and at[1] < size - 1) or (g is not None and g < len(placed) - 1)
        )
        self.previous_button.setEnabled(at is not None and at[0] > 0)
        self.next_button.setEnabled(at is not None and at[0] < len(placed) - 1)
        self.reset_button.setEnabled(name is not None)

    def _show_preview(self) -> None:
        """Each group of the chosen tab with its buttons' icons, as many
        rows as the ribbon's, and its title underneath."""
        while self._preview_row.count():
            child = self._preview_row.takeAt(0)
            widget = child.widget() if child is not None else None
            if widget is not None:
                # Off the preview at once, not only when deleted.
                widget.hide()
                widget.setParent(None)
                widget.deleteLater()
        name = self.current_tab
        if name is None:
            return
        titles = {group.name: group.title() for group in self._tabs[name].groups}
        for group_name, names in self._placed[name]:
            if not names:
                continue
            frame = QFrame()
            frame.setFrameShape(QFrame.Shape.StyledPanel)
            frame.setObjectName(f"preview_{group_name}")
            if group_name == self.current_group:
                # The chosen group, lit as the list lights it.
                frame.setStyleSheet(
                    f"QFrame#preview_{group_name} {{ border: 1px solid palette(highlight); }}"
                )
                frame.setProperty("chosen", True)
            column = QVBoxLayout(frame)
            column.setContentsMargins(4, 4, 4, 2)
            grid = QGridLayout()
            grid.setSpacing(2)
            for index, button in enumerate(names):
                icon = QLabel()
                icon.setToolTip(self._title(button))
                icon.setPixmap(self._icon(button).pixmap(SMALL_ICON, SMALL_ICON))
                icon.setObjectName(f"preview_button_{button}")
                if button == self.current_button:
                    # The chosen button, lit as the list lights it.
                    icon.setStyleSheet("border: 1px solid palette(highlight);")
                    icon.setProperty("chosen", True)
                grid.addWidget(icon, index % 3, index // 3)
            column.addLayout(grid)
            column.addStretch(1)
            title = QLabel(titles[group_name])
            title.setAlignment(Qt.AlignmentFlag.AlignCenter)
            column.addWidget(title)
            self._preview_row.addWidget(frame)
        self._preview_row.addStretch(1)

    def preview_group(self) -> str | None:
        """The group the preview lights, if any."""
        for frame in self.preview.findChildren(QFrame):
            if frame.property("chosen"):
                return frame.objectName().removeprefix("preview_")
        return None

    def preview_groups(self) -> list[str]:
        """The preview's groups, in order."""
        found = []
        for index in range(self._preview_row.count()):
            item = self._preview_row.itemAt(index)
            frame = item.widget() if item is not None else None
            if isinstance(frame, QFrame):
                found.append(frame.objectName().removeprefix("preview_"))
        return found

    def preview_chosen(self) -> str | None:
        """The button the preview lights, if any."""
        for label in self.preview.findChildren(QLabel):
            if label.property("chosen"):
                return label.objectName().removeprefix("preview_button_")
        return None

    def preview_buttons(self) -> list[list[str]]:
        """The preview's buttons, group by group, in order."""
        found = []
        for index in range(self._preview_row.count()):
            item = self._preview_row.itemAt(index)
            frame = item.widget() if item is not None else None
            if not isinstance(frame, QFrame):
                continue
            labels = frame.findChildren(QLabel)
            found.append(
                [
                    label.objectName().removeprefix("preview_button_")
                    for label in labels
                    if label.objectName().startswith("preview_button_")
                ]
            )
        return found

    # A button's name and icon

    def _group(self, button: str) -> RibbonGroup:
        return self._owner[button]

    def _title(self, button: str) -> str:
        group = self._group(button)
        if button.startswith(MENU_PREFIX):
            dropdown = group.dropdown(button)
            if dropdown is not None and dropdown.title is not None:
                return dropdown.title()
        if button.startswith(PANEL_PREFIX):
            panel = group.panel(button)
            if panel is not None:
                return panel.title()
        if button.startswith(CONTROL_PREFIX):
            return control_title(button)
        action = self._actions.get(button)
        return plain(action.text()) if action is not None else button

    def _icon(self, button: str) -> QIcon:
        group = self._group(button)
        source: str | None = button
        if button.startswith(MENU_PREFIX):
            dropdown = group.dropdown(button)
            source = dropdown.items[0].split(" ")[0] if dropdown and dropdown.items else None
        elif button.startswith(PANEL_PREFIX):
            panel = group.panel(button)
            source = panel.icon if panel is not None else None
        elif button.startswith(CONTROL_PREFIX):
            source = CONTROL_ICONS.get(button)
        action = self._actions.get(source) if source is not None else None
        return action.icon() if action is not None else QIcon()


#: What the Show list of the Command Aliases page offers.
ALL, ENGLISH, LANGUAGE, YOURS, OFF, WITHOUT = "all", "en", "language", "user", "off", "none"


class AliasesPage(QWidget):
    """The Command Aliases page: every alias in a table, a search, a sort
    and a filter, and the form that adds, changes, deletes, turns off and
    on."""

    def __init__(
        self,
        registry: CommandRegistry,
        actions: Mapping[str, QAction],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("aliases_page")
        self._registry = registry
        self._actions = actions
        current = registry.alias_settings
        #: The aliases as edited here, applied with OK.
        self._user = dict(current.user)
        self._disabled = set(current.disabled)
        self._rows: list[AliasRow | str] = []

        self.search = QLineEdit()
        self.search.setObjectName("alias_search")
        self.search.setPlaceholderText(tr("Search for an alias or a command"))
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(lambda _: self._fill())
        self.sort = Dropdown("interface.alias_sort")
        self.sort.addItem(tr("Alias"), "alias")
        self.sort.addItem(tr("Command"), "command")
        self.sort.currentIndexChanged.connect(lambda _: self._fill())
        self.show_list = Dropdown("interface.alias_show")
        self.show_list.addItem(tr("All aliases"), ALL)
        self.show_list.addItem(language_name("en"), ENGLISH)
        if current_language() != "en":
            self.show_list.addItem(language_name(current_language()), LANGUAGE)
        self.show_list.addItem(tr("User"), YOURS)
        self.show_list.addItem(tr("Turned off"), OFF)
        self.show_list.addItem(tr("Commands without an alias"), WITHOUT)
        self.show_list.currentIndexChanged.connect(lambda _: self._fill())
        top = QHBoxLayout()
        top.addWidget(self.search, 1)
        top.addWidget(QLabel(tr("Sort by")))
        top.addWidget(self.sort)
        top.addWidget(QLabel(tr("Show")))
        top.addWidget(self.show_list)

        self.table = QTableWidget(0, 5)
        self.table.setObjectName("alias_table")
        self.table.setHorizontalHeaderLabels(
            [tr("Alias"), tr("Command"), tr("Name"), tr("Language"), tr("Origin")]
        )
        self.table.verticalHeader().hide()
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self.table.itemSelectionChanged.connect(self._row_chosen)

        self.alias_edit = QLineEdit()
        self.alias_edit.setObjectName("alias_edit")
        self.alias_edit.textChanged.connect(lambda _: self._update_buttons())
        self.command_box = Dropdown("interface.alias_command")
        self.command_box.setObjectName("alias_command")
        self.command_box.setEditable(True)
        for name in registry.command_names():
            self.command_box.addItem(self._icon(name), name)
        self.command_box.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.command_box.currentTextChanged.connect(lambda _: self._update_buttons())
        self.new_button = QPushButton(tr("&New"))
        self.new_button.clicked.connect(self._add)
        self.change_button = QPushButton(tr("&Save Change"))
        self.change_button.clicked.connect(self._change)
        self.remove_button = QPushButton(tr("&Delete"))
        self.remove_button.clicked.connect(self._remove_or_toggle)
        self.defaults_button = QPushButton(tr("&Restore Defaults"))
        self.defaults_button.clicked.connect(self._defaults)
        form = QHBoxLayout()
        form.addWidget(QLabel(tr("Alias")))
        form.addWidget(self.alias_edit)
        form.addWidget(QLabel(tr("Command")))
        form.addWidget(self.command_box, 1)
        form.addWidget(self.new_button)
        form.addWidget(self.change_button)
        form.addWidget(self.remove_button)
        form.addStretch(1)
        form.addWidget(self.defaults_button)
        self.hint = QLabel()
        self.hint.setObjectName("alias_hint")
        self.hint.setWordWrap(True)

        layout = QVBoxLayout(self)
        layout.addLayout(top)
        layout.addWidget(self.table, 1)
        layout.addLayout(form)
        layout.addWidget(self.hint)
        self._fill()

    # What was chosen

    def settings(self) -> AliasSettings:
        """The aliases as edited here."""
        return AliasSettings(dict(self._user), frozenset(self._disabled))

    def shown(self) -> list[tuple[str, str, str, str, str]]:
        """The table's rows as shown: alias, command, name, language,
        origin."""
        return [
            tuple(  # type: ignore[misc]
                (self.table.item(row, col) or QTableWidgetItem()).text() for col in range(5)
            )
            for row in range(self.table.rowCount())
        ]

    def choose(self, alias: str) -> None:
        """Chooses the row of ``alias``, as a click would."""
        key = fold_name(alias)
        for row, entry in enumerate(self._rows):
            if isinstance(entry, AliasRow) and entry.alias == key:
                self.table.selectRow(row)
                return

    # The table

    def _fill(self, chosen: str | None = None) -> None:
        settings = self.settings()
        rows: list[AliasRow | str] = []
        show = self.show_list.currentData()
        if show == WITHOUT:
            having = {row.command for row in self._registry.alias_rows(settings) if row.enabled}
            rows = [name for name in self._registry.command_names() if name not in having]
        else:
            for entry in self._registry.alias_rows(settings):
                if (
                    (show == ENGLISH and entry.language != "en")
                    or (show == LANGUAGE and (entry.user or entry.language == "en"))
                    or (show == YOURS and not entry.user)
                    or (show == OFF and (entry.user or entry.enabled))
                ):
                    continue
                rows.append(entry)
        needle = fold_name(self.search.text())
        if needle:
            rows = [
                r
                for r in rows
                if needle in (r if isinstance(r, str) else f"{r.alias} {r.command}")
                or needle in fold_name(self._label(r if isinstance(r, str) else r.command))
            ]
        by_command = self.sort.currentData() == "command"

        def key(r: AliasRow | str) -> tuple[str, str]:
            if isinstance(r, str):
                return (r, "")
            return (r.command, r.alias) if by_command else (r.alias, r.command)

        rows.sort(key=key)
        self._rows = rows
        self.table.blockSignals(True)
        self.table.setRowCount(len(rows))
        for index, row in enumerate(rows):
            if isinstance(row, str):
                cells = ["", row, self._label(row), "", ""]
            else:
                cells = [
                    row.alias,
                    row.command,
                    self._label(row.command),
                    "—" if row.user else row.language.upper(),
                    self._origin(row),
                ]
            for col, text in enumerate(cells):
                item = QTableWidgetItem(text)
                if col == 1:
                    item.setIcon(self._icon(cells[1]))
                if not isinstance(row, str) and not row.enabled:
                    item.setForeground(self.palette().placeholderText())
                self.table.setItem(index, col, item)
        self.table.resizeColumnsToContents()
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self.table.blockSignals(False)
        if chosen is not None:
            self.choose(chosen)
        self._row_chosen()

    def _origin(self, row: AliasRow) -> str:
        if row.user:
            return tr("User")
        if row.alias in self._user:
            return tr("Built-in, replaced")
        return tr("Built-in") if row.enabled else tr("Built-in, off")

    def _current(self) -> AliasRow | str | None:
        rows = self.table.selectionModel().selectedRows()
        if not rows:
            return None
        index = rows[0].row()
        return self._rows[index] if 0 <= index < len(self._rows) else None

    def _row_chosen(self) -> None:
        row = self._current()
        if isinstance(row, AliasRow):
            self.alias_edit.setText(row.alias)
            self.command_box.setCurrentText(row.command)
        elif isinstance(row, str):
            self.alias_edit.clear()
            self.command_box.setCurrentText(row)
        self._update_buttons()

    def _update_buttons(self) -> None:
        row = self._current()
        mine = isinstance(row, AliasRow) and row.user
        builtin = isinstance(row, AliasRow) and not row.user
        self.new_button.setEnabled(bool(self.alias_edit.text().strip()))
        self.change_button.setEnabled(mine)
        self.remove_button.setEnabled(mine or builtin)
        if builtin and isinstance(row, AliasRow) and row.alias in self._disabled:
            self.remove_button.setText(tr("Turn O&n"))
        elif builtin:
            self.remove_button.setText(tr("Turn O&ff"))
        else:
            self.remove_button.setText(tr("&Delete"))
        self.defaults_button.setEnabled(bool(self._user or self._disabled))
        self.hint.setStyleSheet("")
        if mine:
            self.hint.setText(tr("A user alias: it can be changed and deleted."))
        elif builtin:
            self.hint.setText(
                tr(
                    "A built-in alias: it can be turned off, not deleted. A user alias "
                    "of the same name replaces it."
                )
            )
        elif isinstance(row, str):
            self.hint.setText(tr("A command without an alias: type one and press New."))
        else:
            self.hint.setText("")

    # Changes

    def _command(self) -> str:
        return fold_name(self.command_box.currentText())

    def _add(self) -> None:
        alias, command = fold_name(self.alias_edit.text()), self._command()
        problem = self._registry.alias_problem(alias, command, settings=self.settings())
        if problem is not None:
            self._warn(problem)
            return
        self._user[alias] = command
        self._fill(alias)

    def _change(self) -> None:
        row = self._current()
        if not isinstance(row, AliasRow) or not row.user:
            return
        alias, command = fold_name(self.alias_edit.text()), self._command()
        problem = self._registry.alias_problem(
            alias, command, replacing=row.alias, settings=self.settings()
        )
        if problem is not None:
            self._warn(problem)
            return
        del self._user[row.alias]
        self._user[alias] = command
        self._fill(alias)

    def _warn(self, problem: str) -> None:
        """Shows why an alias is refused, in the accent colour."""
        self.hint.setText(problem)
        self.hint.setStyleSheet("color: palette(highlight);")

    def _remove_or_toggle(self) -> None:
        row = self._current()
        if not isinstance(row, AliasRow):
            return
        if row.user:
            del self._user[row.alias]
            self._fill()
            return
        if row.alias in self._disabled:
            self._disabled.discard(row.alias)
        else:
            self._disabled.add(row.alias)
        self._fill(row.alias)

    def _defaults(self) -> None:
        self._user.clear()
        self._disabled.clear()
        self._fill()

    # A command's name and icon

    def _label(self, command: str) -> str:
        action = self._actions.get(command)
        return plain(action.text()) if action is not None else ""

    def _icon(self, command: str) -> QIcon:
        action = self._actions.get(command)
        return action.icon() if action is not None else QIcon()


#: The items only the quick access toolbar holds (ADR 0065 D1).
QUICK_ACCESS_ONLY = (RECENT_FILES_BUTTON,)


class ToolbarsPage(QWidget):
    """The Toolbars page: the commands, by ribbon tab and group, on the
    left; the toolbar chosen on the right, with its buttons and a preview."""

    def __init__(
        self,
        discipline: Discipline,
        toolbars: Mapping[str, ToolbarItems],
        actions: Mapping[str, QAction],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("toolbars_page")
        self._actions = actions
        self._defaults = default_toolbars(discipline)
        titles = {toolbar.name: toolbar.title for toolbar in discipline.toolbars}
        #: Each toolbar's buttons as edited here, given with OK.
        self._items = {
            bar: list(toolbars.get(bar, default)) for bar, default in self._defaults.items()
        }
        self._tabs = [tab for tab in ordered_tabs(discipline) if tab.context is None]

        # The commands, on the left.
        self.tab_box = Dropdown("interface.toolbar_tab")
        self.tab_box.setObjectName("toolbar_ribbon_tab")
        for tab in self._tabs:
            self.tab_box.addItem(tab.title(), tab.name)
        self.tab_box.currentIndexChanged.connect(lambda _: self._show_commands())
        self.command_tree = QTreeWidget()
        self.command_tree.setObjectName("toolbar_commands")
        self.command_tree.setHeaderHidden(True)
        self.command_tree.currentItemChanged.connect(lambda *_: self._update_buttons())
        self.command_tree.itemDoubleClicked.connect(lambda *_: self.add())
        left = QVBoxLayout()
        left.addWidget(QLabel(tr("Commands, by ribbon group")))
        left.addWidget(self.tab_box)
        left.addWidget(self.command_tree, 1)

        self.add_button = QPushButton(tr("&Add →"))
        self.add_button.clicked.connect(self.add)
        self.remove_button = QPushButton(tr("← &Remove"))
        self.remove_button.clicked.connect(self.remove)
        middle = QVBoxLayout()
        middle.addStretch(1)
        middle.addWidget(self.add_button)
        middle.addWidget(self.remove_button)
        middle.addStretch(1)

        # The toolbar, on the right.
        self.bar_box = Dropdown("interface.toolbar")
        self.bar_box.setObjectName("toolbar_chosen")
        for bar in self._defaults:
            title = tr("Quick Access Toolbar") if bar == QUICK_ACCESS_TOOLBAR else titles[bar]()
            self.bar_box.addItem(title, bar)
        self.bar_box.currentIndexChanged.connect(lambda _: self._show_bar())
        self.bar_list = QListWidget()
        self.bar_list.setObjectName("toolbar_items")
        self.bar_list.currentRowChanged.connect(lambda _: self._update_buttons())
        self.up_button = QPushButton(tr("Move &Up"))
        self.up_button.clicked.connect(lambda: self._move(-1))
        self.down_button = QPushButton(tr("Move &Down"))
        self.down_button.clicked.connect(lambda: self._move(1))
        self.separator_button = QPushButton(tr("&Separator"))
        self.separator_button.clicked.connect(self.add_separator)
        self.reset_button = QPushButton(tr("Reset &Toolbar"))
        self.reset_button.clicked.connect(self.reset)
        bar_buttons = QVBoxLayout()
        for button in (self.up_button, self.down_button, self.separator_button, self.reset_button):
            bar_buttons.addWidget(button)
        bar_buttons.addStretch(1)
        bar_row = QHBoxLayout()
        bar_row.addWidget(self.bar_list, 1)
        bar_row.addLayout(bar_buttons)
        self.note = QLabel()
        self.note.setObjectName("toolbar_note")
        self.note.setWordWrap(True)
        self.preview = QToolBar()
        self.preview.setObjectName("toolbar_preview")
        self.preview.setIconSize(QSize(SMALL_ICON, SMALL_ICON))
        right = QVBoxLayout()
        bar_label = QLabel(tr("Toolbar"))
        right.addWidget(bar_label)
        right.addWidget(self.bar_box)
        right.addLayout(bar_row, 1)
        right.addWidget(self.note)
        right.addWidget(QLabel(tr("Toolbar preview")))
        right.addWidget(self.preview)

        layout = QHBoxLayout(self)
        layout.addLayout(left, 3)
        layout.addLayout(middle)
        layout.addLayout(right, 3)
        self._show_commands()
        self._show_bar()

    # What was chosen

    def toolbars(self) -> dict[str, ToolbarItems]:
        """Every toolbar's buttons as edited here."""
        return {bar: tuple(items) for bar, items in self._items.items()}

    @property
    def current_bar(self) -> str:
        return str(self.bar_box.currentData())

    def choose_bar(self, bar: str) -> None:
        self.bar_box.setCurrentIndex(self.bar_box.findData(bar))

    def choose_tab(self, tab: str) -> None:
        self.tab_box.setCurrentIndex(self.tab_box.findData(tab))

    def choose_command(self, name: str) -> None:
        """Chooses ``name`` among the commands on the left."""
        for index in range(self.command_tree.topLevelItemCount()):
            group = self.command_tree.topLevelItem(index)
            for child in range(group.childCount() if group is not None else 0):
                item = group.child(child) if group is not None else None
                if item is not None and item.data(0, Qt.ItemDataRole.UserRole) == name:
                    self.command_tree.setCurrentItem(item)
                    return

    def shown_commands(self) -> list[tuple[str, list[str]]]:
        """The groups on the left and their commands, as shown."""
        shown = []
        for index in range(self.command_tree.topLevelItemCount()):
            group = self.command_tree.topLevelItem(index)
            if group is None:
                continue
            names = [
                str(child.data(0, Qt.ItemDataRole.UserRole))
                for child in (group.child(i) for i in range(group.childCount()))
                if child is not None
            ]
            shown.append((group.text(0), names))
        return shown

    def preview_items(self) -> list[str | None]:
        """The preview's buttons: each command, None a separator."""
        return [
            None if action.isSeparator() else action.data() for action in self.preview.actions()
        ]

    # Changes

    def add(self) -> None:
        """Puts the command chosen on the left after the button chosen on
        the right, else last; a command already on the toolbar says so."""
        item = self.command_tree.currentItem()
        if item is None or item.parent() is None:
            return
        name = str(item.data(0, Qt.ItemDataRole.UserRole))
        items = self._items[self.current_bar]
        if name in QUICK_ACCESS_ONLY and self.current_bar != QUICK_ACCESS_TOOLBAR:
            self.note.setText(
                tr("{command} goes on the quick access toolbar only.").format(
                    command=self._label(name)
                )
            )
            self.note.setStyleSheet("color: palette(highlight);")
            return
        if name in items:
            self.note.setText(
                tr("{command} is already on this toolbar.").format(command=self._label(name))
            )
            self.note.setStyleSheet("color: palette(highlight);")
            self.bar_list.setCurrentRow(items.index(name))
            return
        self._insert(name)

    def add_separator(self) -> None:
        self._insert(None)

    def remove(self) -> None:
        row = self.bar_list.currentRow()
        items = self._items[self.current_bar]
        if 0 <= row < len(items):
            del items[row]
            self._show_bar(min(row, len(items) - 1))

    def reset(self) -> None:
        """The toolbar chosen back to its own buttons."""
        self._items[self.current_bar] = list(self._defaults[self.current_bar])
        self._show_bar()

    def _insert(self, name: str | None) -> None:
        items = self._items[self.current_bar]
        row = self.bar_list.currentRow()
        at = row + 1 if 0 <= row < len(items) else len(items)
        items.insert(at, name)
        self._show_bar(at)

    def _move(self, step: int) -> None:
        items = self._items[self.current_bar]
        row = self.bar_list.currentRow()
        to = row + step
        if 0 <= row < len(items) and 0 <= to < len(items):
            items[row], items[to] = items[to], items[row]
            self._show_bar(to)

    # Shown

    def _show_commands(self) -> None:
        self.command_tree.clear()
        index = self.tab_box.currentIndex()
        if not 0 <= index < len(self._tabs):
            return
        # The quick access toolbar's own drop-downs first (Recent Files, ADR
        # 0065 D1): not ribbon commands, so under a group of their own.
        own = [name for name in QUICK_ACCESS_ONLY if name in self._actions]
        if own:
            group_item = QTreeWidgetItem([tr("Quick Access Toolbar")])
            group_item.setFlags(Qt.ItemFlag.ItemIsEnabled)
            self.command_tree.addTopLevelItem(group_item)
            for name in own:
                item = QTreeWidgetItem([self._label(name)])
                item.setIcon(0, self._icon(name))
                item.setData(0, Qt.ItemDataRole.UserRole, name)
                group_item.addChild(item)
            group_item.setExpanded(True)
        for group in self._tabs[index].groups:
            names = [name for name in group_commands(group) if name in self._actions]
            if not names:
                continue
            group_item = QTreeWidgetItem([group.title()])
            group_item.setFlags(Qt.ItemFlag.ItemIsEnabled)
            self.command_tree.addTopLevelItem(group_item)
            for name in names:
                item = QTreeWidgetItem([f"{self._label(name)}   {name}"])
                item.setIcon(0, self._icon(name))
                item.setData(0, Qt.ItemDataRole.UserRole, name)
                group_item.addChild(item)
            group_item.setExpanded(True)
        self._update_buttons()

    def _show_bar(self, chosen: int | None = None) -> None:
        items = self._items[self.current_bar]
        self.bar_list.blockSignals(True)
        self.bar_list.clear()
        for name in items:
            if name is None:
                entry = QListWidgetItem("──────── " + tr("separator"))
            else:
                entry = QListWidgetItem(self._icon(name), f"{self._label(name)}   {name}")
            self.bar_list.addItem(entry)
        if chosen is not None and 0 <= chosen < len(items):
            self.bar_list.setCurrentRow(chosen)
        self.bar_list.blockSignals(False)
        self.preview.clear()
        for name in items:
            if name is None:
                self.preview.addSeparator()
            else:
                action = self.preview.addAction(self._icon(name), self._label(name))
                action.setData(name)
        self.note.setStyleSheet("")
        self.note.setText(
            tr(
                "Over the ribbon, by the window's title. Its ▾ also offers More "
                "Commands…, which opens this page."
            )
            if self.current_bar == QUICK_ACCESS_TOOLBAR
            else tr("In the Classic layout.")
        )
        self._update_buttons()

    def _update_buttons(self) -> None:
        item = self.command_tree.currentItem()
        self.add_button.setEnabled(item is not None and item.parent() is not None)
        row = self.bar_list.currentRow()
        count = self.bar_list.count()
        chosen = 0 <= row < count
        self.remove_button.setEnabled(chosen)
        self.up_button.setEnabled(chosen and row > 0)
        self.down_button.setEnabled(chosen and row < count - 1)
        self.reset_button.setEnabled(
            self._items[self.current_bar] != list(self._defaults[self.current_bar])
        )

    def _label(self, name: str) -> str:
        action = self._actions.get(name)
        return plain(action.text()) if action is not None else name

    def _icon(self, name: str) -> QIcon:
        action = self._actions.get(name)
        return action.icon() if action is not None else QIcon()


class InterfaceSettingsDialog(QDialog):
    """Interface Settings, its pages in tabs."""

    def __init__(
        self,
        discipline: Discipline,
        order: Sequence[str],
        arrangements: Mapping[str, Arrangement],
        actions: Mapping[str, QAction],
        page: str = RIBBON_TABS_PAGE,
        parent: QWidget | None = None,
        registry: CommandRegistry | None = None,
        toolbars: Mapping[str, ToolbarItems] | None = None,
        lists: Mapping[str, ListSettings] | None = None,
        document: CadDocument | None = None,
        library: Sequence[CadValueList] = (),
    ) -> None:
        """``registry``: the commands whose aliases the Command Aliases page
        edits; ``toolbars``: each toolbar's buttons now, which the Toolbars
        page edits; ``lists``: how the dropdowns open now, which the
        Predefined Lists page edits, showing ``document``'s rows; its own
        lists are the Custom Lists page's. Without one, its page is not
        shown."""
        super().__init__(parent)
        self.setObjectName("interface_settings_dialog")
        self.setWindowTitle(tr("Interface Settings"))
        self.pages = QTabWidget()
        self.ribbon_tabs = RibbonTabsPage(discipline, order, arrangements, actions)
        self.pages.addTab(self.ribbon_tabs, tr("Ribbon Tabs"))
        names = [RIBBON_TABS_PAGE]
        self.aliases: AliasesPage | None = None
        if registry is not None:
            self.aliases = AliasesPage(registry, actions)
            self.pages.addTab(self.aliases, tr("Command Aliases"))
            names.append(ALIASES_PAGE)
        self.toolbars: ToolbarsPage | None = None
        if toolbars is not None:
            self.toolbars = ToolbarsPage(discipline, toolbars, actions)
            self.pages.addTab(self.toolbars, tr("Toolbars"))
            names.append(TOOLBARS_PAGE)
        self.lists: PredefinedListsPage | None = None
        if lists is not None:
            self.lists = PredefinedListsPage(lists, document)
            self.pages.addTab(self.lists, tr("Predefined Lists"))
            names.append(LISTS_PAGE)
        page, _, listed = page.partition(":")
        self.custom_lists: CustomListsPage | None = None
        if lists is not None:
            self.custom_lists = CustomListsPage(document, listed, library)
            self.pages.addTab(self.custom_lists, tr("Custom Lists"))
            names.append(CUSTOM_LISTS_PAGE)
            self.custom_lists.predefined_asked.connect(
                lambda: self.pages.setCurrentIndex(names.index(LISTS_PAGE))
            )
        if page in names:
            self.pages.setCurrentIndex(names.index(page))
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addWidget(self.pages, 1)
        layout.addWidget(buttons)
        self.resize(1120, 660)

    def choices(self) -> Choices:
        chosen = self.ribbon_tabs.choices()
        aliases = self.aliases.settings() if self.aliases is not None else None
        toolbars = self.toolbars.toolbars() if self.toolbars is not None else None
        lists = self.lists.settings() if self.lists is not None else None
        custom = self.custom_lists.value_lists() if self.custom_lists is not None else None
        library = self.custom_lists.library() if self.custom_lists is not None else None
        return Choices(chosen.order, chosen.arrangements, aliases, toolbars, lists, custom, library)


def ask_interface_settings(
    parent: QWidget | None,
    discipline: Discipline,
    order: Sequence[str],
    arrangements: Mapping[str, Arrangement],
    actions: Mapping[str, QAction],
    page: str = RIBBON_TABS_PAGE,
    registry: CommandRegistry | None = None,
    toolbars: Mapping[str, ToolbarItems] | None = None,
    lists: Mapping[str, ListSettings] | None = None,
    document: CadDocument | None = None,
    library: Sequence[CadValueList] = (),
) -> Choices | None:
    """Shows the dialog, modal; the choices made with OK, None on Cancel."""
    dialog = InterfaceSettingsDialog(
        discipline,
        order,
        arrangements,
        actions,
        page,
        parent,
        registry,
        toolbars,
        lists,
        document,
        library,
    )
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    return dialog.choices()
