"""Palette Settings' second page, Custom Palettes (ADR 0058 D5 to D7), as
AutoCAD's Customize dialog for tool palettes, in three columns:

1. the palettes, made, deleted and ordered here, and the palette groups:
   one shown at a time, which opens its palettes and closes the other
   custom ones; the group chosen lists which palettes are in it; a
   palette or a group exported to a file, and palettes imported from
   one (D14);
2. the palette chosen: its name and its tools in order, dragged to
   reorder, chosen to see their properties, removed by their ✕; under
   them, what can be added, by kind: commands from the ribbon, the
   drawing's and the template's blocks, what there is to fill a hatch with,
   a text, a separator;
3. the tool's properties, the palette's view options (icons only, icons
   and text, a list; small, medium, large) and the palette as it will
   look, beside the tabs of the custom palettes that share its place.

Every change goes to the window at once, which keeps it (``changed``)."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QFont, QIcon
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QButtonGroup,
    QCheckBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QTabBar,
    QToolButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from arqstudiocad.i18n import tr
from arqstudiocad.tool_palettes import (
    ALL_GROUP,
    BLOCK,
    COMMAND,
    HATCH,
    ICON_SIZES,
    ICONS,
    ICONS_TEXT,
    LIST,
    SEPARATOR,
    TEXT,
    Tool,
    ToolPalette,
    ToolPalettes,
    command_tool,
    exported,
    import_into,
    read_exported,
    write_exported,
)
from arqstudiocad.ui.list_settings import matches
from arqstudiocad.ui.tool_palette_view import IconOf, ToolPaletteView, tool_problem

if TYPE_CHECKING:
    from arqstudiocad.ui.hatch_tool_form import FormHooks

#: The picture of what a hatch tool fills with, in the lists.
OFFER_PICTURE = QSize(36, 18)
#: The kinds the add tabs offer, in order.
ADD_KINDS = (COMMAND, BLOCK, HATCH, TEXT, SEPARATOR)


def kind_titles() -> dict[str, str]:
    return {
        COMMAND: tr("Command"),
        BLOCK: tr("Block"),
        HATCH: tr("Hatch"),
        TEXT: tr("Text"),
        SEPARATOR: tr("Separator"),
    }


def view_titles() -> dict[str, str]:
    return {ICONS: tr("Icons Only"), ICONS_TEXT: tr("Icons and Text"), LIST: tr("List")}


def size_titles() -> dict[int, str]:
    """Each icon size's button."""
    return {16: tr("Small"), 24: tr("Medium"), 32: tr("Large")}


def palette_name(palette: ToolPalette) -> str:
    return palette.name or tr("Untitled palette")


def group_name(palettes: ToolPalettes, group_id: int) -> str:
    group = palettes.group(group_id)
    return tr("All Palettes") if group.id == ALL_GROUP else group.name or tr("Untitled group")


@dataclass(frozen=True)
class Offer:
    """Something the add list offers: where it comes from, its name, a
    note, and the tool it makes."""

    group: str
    label: str
    note: str
    tool: Tool
    #: Another name it is found by.
    also: str = ""


@dataclass(frozen=True)
class CustomHooks:
    """What the window does for the page."""

    #: The user's custom palettes, changed in place by the page.
    palettes: Callable[[], ToolPalettes]
    #: They changed: the window follows and keeps them; the new palette's
    #: id when one was made, to open it in front.
    changed: Callable[[int | None], None]
    #: Shows a group: its palettes open, the other custom ones closed.
    show_group: Callable[[int], None]
    #: The commands to offer: (ribbon group, name, command).
    commands: Callable[[], list[tuple[str, str, str]]]
    #: The blocks to offer: (where from, block, file; empty for the drawing).
    blocks: Callable[[], list[tuple[str, str, str]]]
    #: A tool's icon.
    icon_of: IconOf
    #: The custom mark, each custom palette's icon.
    mark: Callable[[], QIcon]
    #: The custom palettes sharing a palette's place, its own included, in
    #: order: (id, name).
    sharing: Callable[[int], list[tuple[int, str]]]
    #: What to fill a hatch with: (where from, name, another it is found by,
    #: the tool).
    fillings: Callable[[], list[tuple[str, str, str, Tool]]]
    #: What a hatch tool's properties ask of the window.
    hatch_form: Callable[[], FormHooks]


def segmented(
    titles: list[tuple[object, str, str]], picked: Callable[[object], None]
) -> tuple[QWidget, dict[object, QToolButton]]:
    """Buttons side by side, one pressed at a time: (key, text, tip)."""
    widget = QWidget()
    row = QHBoxLayout(widget)
    row.setContentsMargins(0, 0, 0, 0)
    row.setSpacing(0)
    group = QButtonGroup(widget)
    buttons: dict[object, QToolButton] = {}
    for key, text, tip in titles:
        button = QToolButton(widget)
        button.setCheckable(True)
        button.setText(text)
        button.setToolTip(tip)
        button.clicked.connect(lambda _checked=False, k=key: picked(k))
        group.addButton(button)
        row.addWidget(button)
        buttons[key] = button
    row.addStretch(1)
    return widget, buttons


class ToolList(QListWidget):
    """A palette's tools, dragged to reorder."""

    def __init__(self, moved: Callable[[], None], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._moved = moved
        self.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.setDefaultDropAction(Qt.DropAction.MoveAction)

    def dropEvent(self, event: object) -> None:  # noqa: N802 (Qt API)
        super().dropEvent(event)  # type: ignore[arg-type]
        QTimer.singleShot(0, self._moved)


class CustomPalettesPage(QWidget):
    """The page (see the module)."""

    def __init__(self, hooks: CustomHooks, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("custom-palettes")
        self._hooks = hooks
        #: The palette and the tool chosen, and the group chosen to edit.
        self.chosen: int | None = None
        self.tool_index: int | None = None
        self.group_chosen = ALL_GROUP
        self.kind = COMMAND
        self._syncing = False

        # The palettes and the groups
        self.palettes_title = QLabel()
        self.palette_list = QListWidget()
        self.palette_list.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.palette_list.model().rowsMoved.connect(lambda *_a: self._palettes_moved())
        self.palette_list.currentRowChanged.connect(self._palette_picked)
        self.no_palettes = QLabel()
        self.no_palettes.setWordWrap(True)
        self.no_palettes.setEnabled(False)
        self.new_button = QPushButton()
        self.new_button.clicked.connect(self.new_palette)
        self.delete_button = QPushButton()
        self.delete_button.clicked.connect(self.delete_palette)
        self.export_button = QPushButton()
        self.export_menu = QMenu(self.export_button)
        self.export_palette_action = self.export_menu.addAction("")
        self.export_palette_action.triggered.connect(self.export_palette)
        self.export_group_action = self.export_menu.addAction("")
        self.export_group_action.triggered.connect(self.export_group)
        self.export_button.setMenu(self.export_menu)
        self.import_button = QPushButton()
        self.import_button.clicked.connect(self.import_palettes)
        #: What the last export or import did, or why it could not.
        self.file_note = QLabel()
        self.file_note.setWordWrap(True)
        self.file_note.hide()
        self.groups_title = QLabel()
        self.group_list = QTreeWidget()
        self.group_list.setHeaderHidden(True)
        self.group_list.setRootIsDecorated(False)
        self.group_list.setColumnCount(2)
        self.group_list.currentItemChanged.connect(lambda item, _old: self._group_picked(item))
        self.group_shown = QButtonGroup(self)
        self.new_group_button = QPushButton()
        self.new_group_button.clicked.connect(self.new_group)
        self.delete_group_button = QPushButton()
        self.delete_group_button.clicked.connect(self.delete_group)
        self.group_box = QFrame()
        self.group_box.setFrameShape(QFrame.Shape.StyledPanel)
        self.group_name = QLineEdit()
        self.group_name.editingFinished.connect(self._group_renamed)
        self.group_members_title = QLabel()
        self.group_members = QVBoxLayout()
        self.member_boxes: dict[int, QCheckBox] = {}
        box = QVBoxLayout(self.group_box)
        box.addWidget(self.group_name)
        box.addWidget(self.group_members_title)
        box.addLayout(self.group_members)
        first = QVBoxLayout()
        first.addWidget(self.palettes_title)
        first.addWidget(self.palette_list, 2)
        first.addWidget(self.no_palettes)
        buttons = QHBoxLayout()
        for button in (self.new_button, self.delete_button, self.export_button, self.import_button):
            buttons.addWidget(button)
        first.addLayout(buttons)
        first.addWidget(self.file_note)
        first.addWidget(self.groups_title)
        first.addWidget(self.group_list, 1)
        group_buttons = QHBoxLayout()
        group_buttons.addWidget(self.new_group_button)
        group_buttons.addWidget(self.delete_group_button)
        first.addLayout(group_buttons)
        first.addWidget(self.group_box)

        # The palette chosen: its name, its tools, what may be added
        self.name_title = QLabel()
        self.name_edit = QLineEdit()
        self.name_edit.editingFinished.connect(self._renamed)
        self.tools_title = QLabel()
        self.tools_title.setWordWrap(True)
        self.tool_list = ToolList(self._tools_moved)
        self.tool_list.currentRowChanged.connect(self._tool_picked)
        self.kinds = QTabBar()
        self.kinds.setExpanding(False)
        for _kind in ADD_KINDS:
            self.kinds.addTab("")
        self.kinds.currentChanged.connect(self._kind_picked)
        #: Filters what there is to fill a hatch with.
        self.search = QLineEdit()
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(lambda _text: self._filter_offers())
        self.offers = QTreeWidget()
        self.offers.setIconSize(OFFER_PICTURE)
        # A long name is cut, so that its + is always seen.
        self.offers.setColumnCount(3)
        header = self.offers.header()
        header.setStretchLastSection(False)
        header.setMinimumSectionSize(28)
        for column in range(3):
            fit = QHeaderView.ResizeMode.Stretch if column == 1 else QHeaderView.ResizeMode.Fixed
            header.setSectionResizeMode(column, fit)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        header.resizeSection(2, 36)
        self.offers.setHeaderHidden(True)
        self.offers.setRootIsDecorated(False)
        self.offer_items: list[Offer] = []
        self.nothing = QLabel()
        self.nothing.setEnabled(False)
        self.nothing.hide()
        self.drag_note = QLabel()
        self.drag_note.setWordWrap(True)
        self.drag_note.setEnabled(False)
        second = QVBoxLayout()
        second.addWidget(self.name_title)
        second.addWidget(self.name_edit)
        second.addWidget(self.tools_title)
        second.addWidget(self.tool_list, 2)
        second.addWidget(self.kinds)
        second.addWidget(self.search)
        second.addWidget(self.offers, 2)
        second.addWidget(self.nothing)
        second.addWidget(self.drag_note)

        # The tool's properties, the view options, the look
        self.properties_title = QLabel()
        self.properties = QFrame()
        self.properties.setFrameShape(QFrame.Shape.StyledPanel)
        self.form = QFormLayout(self.properties)
        self.no_tool = QLabel()
        self.no_tool.setEnabled(False)
        self.view_title = QLabel()
        self.views_widget, self.view_buttons = segmented(
            [(k, "", "") for k in (ICONS, ICONS_TEXT, LIST)], self._view_picked
        )
        self.sizes_widget, self.size_buttons = segmented(
            [(k, "", "") for k in ICON_SIZES], self._size_picked
        )
        views = QHBoxLayout()
        views.addWidget(self.views_widget)
        views.addWidget(self.sizes_widget)
        self.look_title = QLabel()
        self.look_title.setWordWrap(True)
        self.look_name = QLabel()
        font = QFont(self.look_name.font())
        font.setBold(True)
        self.look_name.setFont(font)
        self.look = ToolPaletteView(hooks.icon_of, lambda _tool: None)
        look_scroll = QScrollArea()
        look_scroll.setWidgetResizable(True)
        look_scroll.setWidget(self.look)
        self.side_tabs = QTabBar()
        self.side_tabs.setShape(QTabBar.Shape.RoundedEast)
        self.side_tabs.currentChanged.connect(self._side_tab_picked)
        self._side_ids: list[int] = []
        framed = QFrame()
        framed.setFrameShape(QFrame.Shape.StyledPanel)
        framed.setMinimumSize(280, 220)
        inside = QHBoxLayout(framed)
        inside.setContentsMargins(0, 0, 0, 0)
        column = QVBoxLayout()
        column.addWidget(self.look_name)
        column.addWidget(look_scroll, 1)
        inside.addLayout(column, 1)
        inside.addWidget(self.side_tabs, 0, Qt.AlignmentFlag.AlignTop)
        third = QVBoxLayout()
        third.addWidget(self.properties_title)
        third.addWidget(self.properties)
        third.addWidget(self.view_title)
        third.addLayout(views)
        third.addWidget(self.look_title)
        third.addWidget(framed, 1)

        self.chosen_side = QWidget()
        sides = QHBoxLayout(self.chosen_side)
        sides.setContentsMargins(0, 0, 0, 0)
        sides.addLayout(second, 4)
        sides.addLayout(third, 4)
        self.choose_one = QLabel()
        self.choose_one.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.choose_one.setEnabled(False)
        layout = QHBoxLayout(self)
        layout.addLayout(first, 2)
        layout.addWidget(self.chosen_side, 8)
        layout.addWidget(self.choose_one, 8)
        self.retranslate()

    # Reading

    def model(self) -> ToolPalettes:
        return self._hooks.palettes()

    def chosen_palette(self) -> ToolPalette | None:
        model = self.model()
        return next((p for p in model.palettes if p.id == self.chosen), None)

    def tool(self) -> Tool | None:
        palette = self.chosen_palette()
        if palette is None or self.tool_index is None:
            return None
        return palette.tools[self.tool_index] if self.tool_index < len(palette.tools) else None

    # Showing

    def retranslate(self) -> None:
        self.palettes_title.setText(tr("Custom Palettes"))
        self.no_palettes.setText(tr("There are no palettes yet. Press New."))
        self.new_button.setText(tr("&New"))
        self.delete_button.setText(tr("Delete"))
        self.export_button.setText(tr("Export"))
        self.export_palette_action.setText(tr("This Palette…"))
        self.import_button.setText(tr("Import…"))
        self.import_button.setToolTip(tr("Adds the palettes of a file exported here or elsewhere."))
        self.groups_title.setText(tr("Palette Groups"))
        self.new_group_button.setText(tr("New Group"))
        self.delete_group_button.setText(tr("Delete Group"))
        self.name_title.setText(tr("Palette name"))
        self.tools_title.setText(
            tr("Tools, in this order (drag to reorder; choose one to see its properties)")
        )
        titles = kind_titles()
        for index, kind in enumerate(ADD_KINDS):
            self.kinds.setTabText(index, f"+ {titles[kind]}")
        self.search.setPlaceholderText(tr("Search a pattern, a color or a gradient"))
        self.search.setAccessibleName(tr("Search a pattern, a color or a gradient"))
        self.nothing.setText(tr("Nothing with that name."))
        self.drag_note.setText(
            tr(
                "A tool is also added by dragging onto the palette, in the window, an object "
                "of the drawing, a block of the Blocks palette or a command of the ribbon."
            )
        )
        self.properties_title.setText(tr("Tool Properties"))
        self.no_tool.setText(tr("Choose a tool of the list."))
        self.view_title.setText(tr("View Options"))
        for key, text in view_titles().items():
            self.view_buttons[key].setText(text)
        for size, text in size_titles().items():
            self.size_buttons[size].setText(text)
            self.size_buttons[size].setToolTip(tr("{size} px", size=size))
        self.look_title.setText(
            tr("As it will look (with the tabs of the custom palettes sharing its place)")
        )
        self.choose_one.setText(tr("Choose or create a palette."))
        self.refresh()

    def refresh(self) -> None:
        """Everything as the palettes are now."""
        if self._syncing:
            return
        self._syncing = True
        try:
            self._show_palettes()
            self._show_groups()
            self._show_palette()
        finally:
            self._syncing = False

    def _show_palettes(self) -> None:
        model = self.model()
        if self.chosen is not None and all(p.id != self.chosen for p in model.palettes):
            self.chosen = None
        self.palette_list.clear()
        for palette in model.palettes:
            item = QListWidgetItem(f"{palette_name(palette)} ({len(palette.tools)})")
            item.setData(Qt.ItemDataRole.UserRole, palette.id)
            item.setIcon(self._hooks.mark())
            self.palette_list.addItem(item)
            if palette.id == self.chosen:
                self.palette_list.setCurrentItem(item)
        self.no_palettes.setVisible(not model.palettes)
        self.delete_button.setEnabled(self.chosen is not None)
        self.export_button.setEnabled(bool(model.palettes))
        self.export_palette_action.setEnabled(self.chosen is not None)

    def _show_groups(self) -> None:
        model = self.model()
        if all(g.id != self.group_chosen for g in model.groups):
            self.group_chosen = ALL_GROUP
        self.group_list.clear()
        for button in self.group_shown.buttons():
            self.group_shown.removeButton(button)
        for group in model.groups:
            item = QTreeWidgetItem(self.group_list)
            item.setData(0, Qt.ItemDataRole.UserRole, group.id)
            radio = QRadioButton(group_name(model, group.id))
            radio.setToolTip(tr("Show this group"))
            radio.setChecked(group.id == model.shown)
            radio.clicked.connect(lambda _checked=False, g=group.id: self.show_group(g))
            self.group_shown.addButton(radio)
            self.group_list.setItemWidget(item, 0, radio)
            item.setText(1, tr("{count} palettes", count=len(group.palettes)))
            if group.id == self.group_chosen:
                self.group_list.setCurrentItem(item)
        self.group_list.resizeColumnToContents(1)
        first = self.group_chosen == ALL_GROUP
        self.delete_group_button.setEnabled(not first)
        self.group_name.setEnabled(not first)
        self.group_name.setText(group_name(model, self.group_chosen))
        self.group_members_title.setText(
            tr("Palettes in «{name}»", name=group_name(model, self.group_chosen))
        )
        self.export_group_action.setText(
            tr("Group «{name}»…", name=group_name(model, self.group_chosen))
        )
        self.export_group_action.setEnabled(bool(model.in_group(self.group_chosen)))
        while self.group_members.count():
            taken = self.group_members.takeAt(0)
            gone = taken.widget() if taken is not None else None
            if gone is not None:
                gone.deleteLater()
        self.member_boxes = {}
        members = model.in_group(self.group_chosen)
        for palette in model.palettes:
            check = QCheckBox(palette_name(palette))
            check.setChecked(palette.id in members)
            check.setEnabled(not first)
            check.toggled.connect(lambda on, p=palette.id: self._member(p, on))
            self.group_members.addWidget(check)
            self.member_boxes[palette.id] = check

    def _show_palette(self) -> None:
        palette = self.chosen_palette()
        self.chosen_side.setVisible(palette is not None)
        self.choose_one.setVisible(palette is None)
        if palette is None:
            self.tool_index = None
            return
        self.name_edit.setText(palette.name)
        if self.tool_index is not None and self.tool_index >= len(palette.tools):
            self.tool_index = None
        self.tool_list.clear()
        titles = kind_titles()
        for index, tool in enumerate(palette.tools):
            item = QListWidgetItem()
            item.setData(Qt.ItemDataRole.UserRole, index)
            self.tool_list.addItem(item)
            row = self._tool_row(tool, index, titles)
            item.setSizeHint(row.sizeHint())
            self.tool_list.setItemWidget(item, row)
            if index == self.tool_index:
                self.tool_list.setCurrentItem(item)
        self._show_offers()
        self._show_properties()
        self.view_buttons[palette.view].setChecked(True)
        self.size_buttons[palette.icon_size].setChecked(True)
        self.look_name.setText(palette_name(palette).upper())
        self.look.show_palette(palette)
        while self.side_tabs.count():
            self.side_tabs.removeTab(0)
        self._side_ids = []
        for palette_id, name in self._hooks.sharing(palette.id):
            self.side_tabs.addTab(name)
            self._side_ids.append(palette_id)
        if palette.id in self._side_ids:
            self.side_tabs.setCurrentIndex(self._side_ids.index(palette.id))

    def _tool_row(self, tool: Tool, index: int, titles: dict[str, str]) -> QWidget:
        """A tool's row: its kind, its name, its ✕."""
        row = QWidget()
        line = QHBoxLayout(row)
        line.setContentsMargins(4, 1, 2, 1)
        grip = QLabel("⠿")
        grip.setEnabled(False)
        kind = QLabel(titles.get(tool.kind, tool.kind))
        kind.setFixedWidth(72)
        kind.setEnabled(False)
        name = QLabel("─" * 8 if tool.kind == SEPARATOR else tool.label)
        problem = tool_problem(tool)
        if problem is not None:
            name.setEnabled(False)
            row.setToolTip(problem)
        remove = QToolButton()
        remove.setAutoRaise(True)
        remove.setText("✕")
        remove.setToolTip(tr("Remove"))
        remove.setObjectName("remove")
        remove.clicked.connect(lambda _checked=False, i=index: self.remove_tool(i))
        line.addWidget(grip)
        line.addWidget(kind)
        if tool.kind == HATCH and tool.known:
            picture = QLabel()
            icon = self._picture(tool)
            if icon is not None:
                picture.setPixmap(icon.pixmap(OFFER_PICTURE, self.devicePixelRatioF()))
            line.addWidget(picture)
        line.addWidget(name, 1)
        line.addWidget(remove)
        return row

    @staticmethod
    def _picture(tool: Tool) -> QIcon | None:
        """What a hatch tool fills with, as wide as a row's."""
        # Not at start-up: with the first hatch tool.
        from arqstudiocad.ui.hatch_tool_form import tool_icon

        return tool_icon(tool, OFFER_PICTURE, QApplication.palette())

    def _filter_offers(self) -> None:
        """Hides what is not called as typed."""
        typed = self.search.text().strip() if self.kind == HATCH else ""
        some = False
        for row, offer in enumerate(self.offer_items):
            item = self.offers.topLevelItem(row)
            if item is not None:
                found = any(matches(each, typed) for each in (offer.label, offer.also, offer.group))
                item.setHidden(not found)
                some = some or found
        self.nothing.setVisible(self.kind == HATCH and not some)

    def _show_offers(self) -> None:
        self.search.setVisible(self.kind == HATCH)
        offered = self.offered(self.kind)
        if offered == self.offer_items and self.offers.topLevelItemCount() == len(offered):
            return  # it stays where it was scrolled to
        self.offers.clear()
        self.offer_items = offered
        for offer in self.offer_items:
            item = QTreeWidgetItem(self.offers, [offer.group, f"{offer.label}  {offer.note}"])
            if offer.tool.kind == HATCH:
                item.setIcon(1, self._picture(offer.tool) or QIcon())
            add = QToolButton()
            add.setText("+")
            add.setToolTip(tr("Add to the palette"))
            add.clicked.connect(lambda _checked=False, o=offer: self.add_tool(o.tool))
            self.offers.setItemWidget(item, 2, add)
        self._filter_offers()

    def offered(self, kind: str) -> list[Offer]:
        """What the add list offers for ``kind``."""
        if kind == COMMAND:
            return [
                Offer(group, label, command, command_tool(command, label))
                for group, label, command in self._hooks.commands()
            ]
        if kind == BLOCK:
            return [
                Offer(where, block, "", Tool(BLOCK, label=block, block=block, source=source))
                for where, block, source in self._hooks.blocks()
            ]
        if kind == HATCH:
            return [
                Offer(where, name, "", tool, also)
                for where, name, also, tool in self._hooks.fillings()
            ]
        if kind == TEXT:
            heading = tr("Section")
            return [
                Offer(
                    tr("Label"),
                    tr("Section text"),
                    tr("a heading between tools"),
                    Tool(TEXT, label=heading),
                )
            ]
        if kind == SEPARATOR:
            return [Offer(tr("Line"), tr("Separator"), tr("divides the palette"), Tool(SEPARATOR))]
        return []

    def _show_properties(self) -> None:
        while self.form.rowCount():
            # Not removed at once: one of them may be telling this change.
            # What leaves tells nothing more, nor is it found by its name.
            gone = self.form.takeRow(0)
            for part in (gone.labelItem, gone.fieldItem):
                widget = None if part is None else part.widget()
                if widget is not None:
                    widget.blockSignals(True)
                    widget.setObjectName("")
                    widget.hide()
                    widget.deleteLater()
        tool = self.tool()
        if tool is None or tool.kind == SEPARATOR or not tool.known:
            self.no_tool = QLabel(
                tr("A separator has no properties.")
                if tool is not None and tool.kind == SEPARATOR
                else tool_problem(tool) or ""
                if tool is not None
                else tr("Choose a tool of the list.")
            )
            self.no_tool.setWordWrap(True)
            self.no_tool.setEnabled(False)
            self.form.addRow(self.no_tool)
            return
        name = QLineEdit(tool.label)
        name.setObjectName("label")
        name.editingFinished.connect(lambda: self._set_tool(label=name.text()))
        self.form.addRow(tr("Text") if tool.kind == TEXT else tr("Name"), name)
        if tool.kind == COMMAND:
            macro = QLineEdit(tool.macro)
            macro.setObjectName("macro")
            macro.setToolTip(tr("A macro: ^C cancels, ; or a space is Enter."))
            macro.editingFinished.connect(lambda: self._set_tool(macro=macro.text()))
            self.form.addRow(tr("Command"), macro)
        elif tool.kind == BLOCK:
            block = QLineEdit(tool.block)
            block.setObjectName("block")
            block.editingFinished.connect(lambda: self._set_tool(block=block.text()))
            self.form.addRow(tr("Block"), block)
            source = QLineEdit(tool.source)
            source.setObjectName("source")
            source.setPlaceholderText(tr("This drawing"))
            source.editingFinished.connect(lambda: self._set_tool(source=source.text()))
            self.form.addRow(tr("File"), source)
            scale = QDoubleSpinBox()
            scale.setObjectName("scale")
            scale.setDecimals(4)
            scale.setRange(0.0001, 1e6)
            scale.setValue(tool.scale)
            scale.valueChanged.connect(lambda value: self._set_tool(scale=value))
            self.form.addRow(tr("Scale"), scale)
            rotation = QDoubleSpinBox()
            rotation.setObjectName("rotation")
            rotation.setDecimals(2)
            rotation.setRange(-360.0, 360.0)
            rotation.setSuffix("°")
            rotation.setValue(tool.rotation)
            rotation.valueChanged.connect(lambda value: self._set_tool(rotation=value))
            self.form.addRow(tr("Rotation"), rotation)
            explode = QCheckBox()
            explode.setObjectName("explode")
            explode.setChecked(tool.explode)
            explode.toggled.connect(lambda on: self._set_tool(explode=on))
            self.form.addRow(tr("Explode"), explode)
        elif tool.kind == HATCH:
            from arqstudiocad.ui.hatch_tool_form import HatchToolForm

            HatchToolForm(self.form, tool, self._hooks.hatch_form(), self._put_tool)
        if tool.kind in (COMMAND, BLOCK) and (tool.layer or tool.color):
            # Those of the object it was dragged from, kept for later (D14).
            later = tr("Kept with the tool; used once a tool can set them.")
            for key, title, value in (
                ("layer", tr("Layer"), tool.layer),
                ("color", tr("Color"), tool.color),
            ):
                if value:
                    shown = QLineEdit(value)
                    shown.setObjectName(key)
                    shown.setReadOnly(True)
                    shown.setEnabled(False)
                    shown.setToolTip(later)
                    self.form.addRow(title, shown)

    # Changing

    def _changed(self, made: int | None = None) -> None:
        self._hooks.changed(made)
        self.refresh()

    def _update(self, palette: ToolPalette) -> None:
        self.model().update(palette)
        self._changed()

    def new_palette(self) -> None:
        """A new palette, chosen, open in front in the window."""
        model = self.model()
        palette = model.new_palette(tr("New Palette"))
        self.chosen = palette.id
        self.tool_index = None
        self._changed(palette.id)
        self.name_edit.setFocus()
        self.name_edit.selectAll()

    # Exporting and importing (D14)

    def ask_export_path(self, name: str) -> Path | None:
        """Where to export to, asked; None when cancelled."""
        chosen, _filter = QFileDialog.getSaveFileName(
            self, tr("Export Palettes"), f"{name}.json", tr("Palettes (*.json)")
        )
        if not chosen:
            return None
        path = Path(chosen)
        return path if path.suffix else path.with_suffix(".json")

    def ask_import_path(self) -> Path | None:
        """The file to import, asked; None when cancelled."""
        chosen, _filter = QFileDialog.getOpenFileName(
            self, tr("Import Palettes"), "", tr("Palettes (*.json);;All files (*)")
        )
        return Path(chosen) if chosen else None

    def _note(self, text: str) -> None:
        self.file_note.setText(text)
        self.file_note.setVisible(bool(text))

    def export_palette(self) -> None:
        """Exports the palette chosen to a file."""
        palette = self.chosen_palette()
        if palette is not None:
            self._export(palette_name(palette), (palette.id,), None)

    def export_group(self) -> None:
        """Exports the group chosen, with its palettes, to a file."""
        model = self.model()
        members = model.in_group(self.group_chosen)
        if members:
            self._export(group_name(model, self.group_chosen), members, self.group_chosen)

    def _export(self, name: str, palette_ids: tuple[int, ...], group_id: int | None) -> None:
        path = self.ask_export_path(name)
        if path is None:
            return
        try:
            write_exported(exported(self.model(), palette_ids, group_id), path)
        except OSError as error:
            self._note(tr("The palettes could not be exported: {error}", error=str(error)))
            return
        self._note(
            tr("{count} palettes exported to {file}.", count=len(palette_ids), file=path.name)
        )

    def import_palettes(self) -> None:
        """Adds the palettes of a file; the first of them chosen."""
        path = self.ask_import_path()
        if path is None:
            return
        try:
            added = import_into(self.model(), read_exported(path))
        except (OSError, ValueError) as error:
            reason = str(error) if isinstance(error, OSError) else tr("it holds no palettes")
            self._note(tr("{file} could not be imported: {reason}", file=path.name, reason=reason))
            return
        note = tr(
            "{count} palettes imported from {file}.", count=len(added.palettes), file=path.name
        )
        if added.unread:
            note += " " + tr("{count} could not be read.", count=added.unread)
        self.chosen = added.palettes[0].id
        self.tool_index = None
        self._changed(added.palettes[0].id)
        self._note(note)

    def delete_palette(self) -> None:
        if self.chosen is None:
            return
        self.model().remove_palette(self.chosen)
        self.chosen = None
        self._changed()

    def _renamed(self) -> None:
        palette = self.chosen_palette()
        if palette is not None and self.name_edit.text() != palette.name:
            self._update(replace(palette, name=self.name_edit.text().strip()))

    def add_tool(self, tool: Tool) -> None:
        """``tool`` at the end of the palette chosen, chosen."""
        palette = self.chosen_palette()
        if palette is None:
            return
        self.tool_index = len(palette.tools)
        self._update(replace(palette, tools=(*palette.tools, tool)))

    def remove_tool(self, index: int) -> None:
        palette = self.chosen_palette()
        if palette is None or not 0 <= index < len(palette.tools):
            return
        tools = list(palette.tools)
        del tools[index]
        self.tool_index = None
        self._update(replace(palette, tools=tuple(tools)))

    def move_tool(self, index: int, to: int) -> None:
        """Moves a tool to place ``to``, as dragging its row does."""
        palette = self.chosen_palette()
        if palette is None:
            return
        tools = list(palette.tools)
        tool = tools.pop(index)
        tools.insert(max(0, min(to, len(tools))), tool)
        self.tool_index = tools.index(tool)
        self._update(replace(palette, tools=tuple(tools)))

    def _tools_moved(self) -> None:
        palette = self.chosen_palette()
        if palette is None:
            return
        order = []
        for row in range(self.tool_list.count()):
            item = self.tool_list.item(row)
            if item is not None:
                order.append(item.data(Qt.ItemDataRole.UserRole))
        if sorted(order) != list(range(len(palette.tools))):
            self.refresh()
            return
        self.tool_index = None
        self._update(replace(palette, tools=tuple(palette.tools[i] for i in order)))

    def _set_tool(self, **values: object) -> None:
        tool = self.tool()
        if tool is not None:
            changed = replace(tool, **values)  # type: ignore[arg-type]
            if changed != tool:
                self._put_tool(changed)

    def _put_tool(self, changed: Tool) -> None:
        """``changed`` in place of the tool chosen."""
        palette = self.chosen_palette()
        if self._syncing or palette is None or self.tool_index is None:
            return
        if changed == self.tool():
            self.refresh()  # a list goes back to what the tool has
            return
        typing = QApplication.focusWidget()
        inside = typing is not None and self.properties.isAncestorOf(typing)
        name = typing.objectName() if typing is not None and inside else ""
        tools = list(palette.tools)
        tools[self.tool_index] = changed
        self._update(replace(palette, tools=tuple(tools)))
        # The keyboard stays in the row it was in.
        again = self.properties.findChild(QWidget, name) if name else None
        if again is not None:
            again.show()  # or it would wait for its row to be laid out
            again.setFocus()

    def _view_picked(self, view: object) -> None:
        palette = self.chosen_palette()
        if palette is not None and isinstance(view, str):
            self._update(replace(palette, view=view))

    def _size_picked(self, size: object) -> None:
        palette = self.chosen_palette()
        if palette is not None and isinstance(size, int):
            self._update(replace(palette, icon_size=size))

    def _palettes_moved(self) -> None:
        if self._syncing:
            return
        model = self.model()
        order = []
        for row in range(self.palette_list.count()):
            item = self.palette_list.item(row)
            if item is not None:
                order.append(item.data(Qt.ItemDataRole.UserRole))
        for index, palette_id in enumerate(order):
            model.move_palette(palette_id, index)
        self._changed()

    def new_group(self) -> None:
        group = self.model().new_group(tr("New Group"))
        self.group_chosen = group.id
        self._changed()
        self.group_name.setFocus()
        self.group_name.selectAll()

    def delete_group(self) -> None:
        self.model().remove_group(self.group_chosen)
        self.group_chosen = ALL_GROUP
        self._changed()

    def _group_renamed(self) -> None:
        if self.group_chosen != ALL_GROUP:
            self.model().rename_group(self.group_chosen, self.group_name.text().strip())
            self._changed()

    def _member(self, palette_id: int, member: bool) -> None:
        if not self._syncing:
            self.model().set_member(self.group_chosen, palette_id, member)
            self._changed()

    def show_group(self, group_id: int) -> None:
        """Shows a group, as its round button does."""
        self._hooks.show_group(group_id)
        self.refresh()

    # Choosing

    def choose(self, palette_id: int | None) -> None:
        """Chooses a palette, as clicking it in the list does."""
        self.chosen = palette_id
        self.tool_index = None
        self.refresh()

    def choose_tool(self, index: int | None) -> None:
        self.tool_index = index
        self.refresh()

    def _palette_picked(self, row: int) -> None:
        if self._syncing:
            return
        item = self.palette_list.item(row)
        self.choose(item.data(Qt.ItemDataRole.UserRole) if item is not None else None)

    def _tool_picked(self, row: int) -> None:
        if not self._syncing:
            self.choose_tool(row if row >= 0 else None)

    def _group_picked(self, item: QTreeWidgetItem | None) -> None:
        if self._syncing or item is None:
            return
        self.group_chosen = item.data(0, Qt.ItemDataRole.UserRole)
        self.refresh()

    def _kind_picked(self, index: int) -> None:
        self.kind = ADD_KINDS[index] if 0 <= index < len(ADD_KINDS) else COMMAND
        if not self._syncing:
            self._show_offers()

    def choose_kind(self, kind: str) -> None:
        self.kinds.setCurrentIndex(ADD_KINDS.index(kind))

    def _side_tab_picked(self, index: int) -> None:
        if not self._syncing and 0 <= index < len(self._side_ids):
            self.choose(self._side_ids[index])
