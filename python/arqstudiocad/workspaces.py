"""Workspaces: a discipline's tools shown in a layout (ADR 0015).

A discipline is data: its ribbon tabs, shown by the Ribbon layout, and, for
2D drafting only so far, its toolbars, shown by the Classic layout; each
lists command names. The window turns the names into the one action of each
command (ADR 0013, D5.1).
Titles are functions calling ``tr()``, so they follow the language. No Qt
here: discipline plugins declare theirs the same way.
"""

from collections.abc import Callable, Container, Iterable, Iterator
from dataclasses import dataclass, replace
from itertools import batched, groupby
from typing import Literal, get_args

from arqstudiocad.i18n import tr

Layout = Literal["ribbon", "classic"]
#: The layouts, the first one the default (ADR 0015: Ribbon on first run).
LAYOUTS: tuple[Layout, ...] = get_args(Layout)

#: A title in the interface language, asked for whenever it is shown.
Title = Callable[[], str]


#: A toolbar's buttons in order; ``None`` is a separator.
ToolbarItems = tuple[str | None, ...]


@dataclass(frozen=True)
class Toolbar:
    """A Classic toolbar; ``None`` in ``commands`` is a separator."""

    name: str
    title: Title
    commands: ToolbarItems


#: The quick access toolbar's name among the toolbars the user edits
#: (Interface Settings, ADR 0055 D5); no Classic toolbar takes it.
QUICK_ACCESS_TOOLBAR = "quick_access"
#: The start of a ribbon button's name that is a drop-down list only, not
#: a command (AutoCAD's Array button).
MENU_PREFIX = "menu:"
#: The quick access toolbar's Recent Files button, a drop-down the window
#: builds (ADR 0065 D1): an item of that toolbar only, not a command.
RECENT_FILES_BUTTON = MENU_PREFIX + "recent_files"
#: The quick access toolbar's own buttons (ADR 0049 D3; Recent Files after
#: Open, ADR 0065 D1).
QUICK_ACCESS: ToolbarItems = (
    "NEW",
    "OPEN",
    RECENT_FILES_BUTTON,
    "SAVE",
    "SAVEAS",
    None,
    "UNDO",
    "REDO",
)
#: The start of a ribbon entry's name that is a control the window builds,
#: not a command: a list one row high, as AutoCAD's Layer and Properties
#: controls (ADR 0049 D6). Kept as data here, without Qt.
CONTROL_PREFIX = "control:"
#: The start of a ribbon button's name that opens a panel the window
#: builds, not a list of commands: the viewport's own panels, the same as
#: its brackets' (ADR 0052 D5, the View tab approved on 2026-12-11).
PANEL_PREFIX = "panel:"
#: The start of a button's name that is a tool of the table whose cells are
#: selected, not a command: it acts on them, so nothing is asked (ADR 0069
#: D5). Only the Table Editor tab has them.
TABLE_TOOL_PREFIX = "table:"
#: That of a tool of the hatch being made: only the Hatch tab has them (ADR
#: 0070 D4).
HATCH_TOOL_PREFIX = "hatch:"
#: That of a tool of the viewports chosen on a layout: only the Layout tab has
#: them (ADR 0072 D4).
VIEWPORT_TOOL_PREFIX = "viewport:"
#: The buttons that are tools of what is being done, not commands: no toolbar
#: takes them, nor are they dragged to a palette.
TOOL_PREFIXES = (TABLE_TOOL_PREFIX, HATCH_TOOL_PREFIX, VIEWPORT_TOOL_PREFIX)
#: The view panel of the current viewport: its views, projection and
#: custom views.
VIEWS_PANEL = PANEL_PREFIX + "views"
#: The twelve viewport layouts.
VIEWPORTS_PANEL = PANEL_PREFIX + "viewports"
#: The layer new entities go to, chosen from the drawing's layers.
CURRENT_LAYER = CONTROL_PREFIX + "current_layer"
#: The color new entities get (CECOLOR).
CURRENT_COLOR = CONTROL_PREFIX + "current_color"
#: The linetype new entities get (CELTYPE).
CURRENT_LINETYPE = CONTROL_PREFIX + "current_linetype"
#: The lineweight new entities get (CELWEIGHT).
CURRENT_LINEWEIGHT = CONTROL_PREFIX + "current_lineweight"
#: The text style new texts take (TEXTSTYLE, ADR 0061 D7).
TEXT_STYLE = CONTROL_PREFIX + "text_style"
#: The height new texts take (TEXTSIZE), or the style's fixed one.
TEXT_HEIGHT = CONTROL_PREFIX + "text_height"
#: The justification new multiline texts take.
TEXT_JUSTIFY = CONTROL_PREFIX + "text_justify"
#: The dimension style: the selected dimensions' or the current one
#: (DIMSTYLE, ADR 0059 delivery 8).
DIMENSION_STYLE = CONTROL_PREFIX + "dimension_style"
#: Whether new dimensions are associative (DIMASSOC 2) or not (1).
DIMENSION_ASSOCIATIVE = CONTROL_PREFIX + "dimension_associative"
#: The current viewport's visual style (ADR 0057 D7).
VISUAL_STYLE = CONTROL_PREFIX + "visual_style"
#: The width of the selected columns of a table, and the height of its rows
#: (ADR 0069 D5).
COLUMN_WIDTH = CONTROL_PREFIX + "column_width"
ROW_HEIGHT = CONTROL_PREFIX + "row_height"
#: The height of the texts of a table's selected cells, how they show
#: numbers, and the panels with the colors for their texts and their fill.
TABLE_TEXT_HEIGHT = CONTROL_PREFIX + "table_text_height"
TABLE_NUMBER_FORMAT = CONTROL_PREFIX + "table_number_format"
TABLE_TEXT_COLOR_PANEL = PANEL_PREFIX + "table_text_color"
TABLE_FILL_PANEL = PANEL_PREFIX + "table_fill"
TABLE_DESIGNS_PANEL = PANEL_PREFIX + "table_designs"
TABLE_DESIGN_COLOR_PANEL = PANEL_PREFIX + "table_design_color"
#: The Hatch tab's (ADR 0070 D4): the patterns, gradients or colors to fill
#: with; the colors, or the pattern's and the one behind it, and the layer;
#: the transparencies, the angle and the scale; where the pattern starts; and
#: the widest gap closed. What each holds follows the kind of the hatch.
HATCH_GALLERY = CONTROL_PREFIX + "hatch_gallery"
HATCH_COLOR = CONTROL_PREFIX + "hatch_color"
HATCH_SECOND_COLOR = CONTROL_PREFIX + "hatch_second_color"
HATCH_LAYER = CONTROL_PREFIX + "hatch_layer"
HATCH_TRANSPARENCY = CONTROL_PREFIX + "hatch_transparency"
HATCH_BACK_TRANSPARENCY = CONTROL_PREFIX + "hatch_background_transparency"
HATCH_ANGLE = CONTROL_PREFIX + "hatch_angle"
HATCH_SCALE = CONTROL_PREFIX + "hatch_scale"
HATCH_ORIGIN = CONTROL_PREFIX + "hatch_origin"
HATCH_GAP = CONTROL_PREFIX + "hatch_gap"
#: The Layout tab's: the scale of the viewports chosen (ADR 0072 D5).
VIEWPORT_SCALE = CONTROL_PREFIX + "viewport_scale"


def command_of(item: str) -> str:
    """The command of a button or drop-down item: ``"CIRCLE 2P"``, the
    circle by two points, is CIRCLE answered with 2P, as typed."""
    return item.split(" ", 1)[0]


@dataclass(frozen=True)
class DropDown:
    """A ribbon button's drop-down list (AutoCAD's split buttons;
    maintainer, 2026-12-07). ``name`` is the button: a command, which a
    click runs while its arrow opens the list, or a :data:`MENU_PREFIX`
    name, which a click opens, shown as ``title``. ``items`` are commands,
    or a command and the option it starts with (``"CIRCLE 2P"``).

    ``icon``: whose icon a :data:`MENU_PREFIX` button shows; its first
    item's without one.

    ``remember``: a split button that remembers (ADR 0061 D1). It shows
    the item last picked from its list, ``name`` (one of its items) until
    one is; buttons with the same items share what they remember."""

    name: str
    items: tuple[str, ...]
    title: Title | None = None
    remember: bool = False
    icon: str | None = None
    #: A large button as wide as the longest of its items' names needs, so
    #: that its group keeps its width whatever it shows (ADR 0061 D3).
    steady: bool = False
    #: A small button's list with names: a row for each item, its icon and
    #: its name (ADR 0069 D5), where icons alone would not tell them apart.
    named: bool = False
    #: The items of a named list with a line over them.
    lines: frozenset[str] = frozenset()
    #: The lists that the :data:`MENU_PREFIX` items of a named one open
    #: beside it.
    branches: tuple["DropDown", ...] = ()

    def __post_init__(self) -> None:
        if self.name.startswith(MENU_PREFIX) and self.title is None:
            raise ValueError(f"drop-down {self.name!r} needs a title")
        if not self.items:
            raise ValueError(f"drop-down {self.name!r} has no items")
        if self.remember and self.name not in self.items:
            raise ValueError(f"drop-down {self.name!r} remembers, so it lists itself")
        if (self.lines or self.branches) and not self.named:
            raise ValueError(f"drop-down {self.name!r} has lines or lists, so it needs names")
        if not self.lines <= set(self.items):
            raise ValueError(f"drop-down {self.name!r} has a line over none of its items")
        lists = {item for item in self.items if item.startswith(MENU_PREFIX)}
        if lists != {branch.name for branch in self.branches}:
            raise ValueError(f"drop-down {self.name!r} and its lists do not agree")
        if any(branch.branches for branch in self.branches):
            raise ValueError(f"drop-down {self.name!r} has lists of lists")

    @property
    def commands(self) -> tuple[str, ...]:
        """Its items, those of the lists they open in their place."""
        lists = {branch.name: branch.items for branch in self.branches}
        return tuple(name for item in self.items for name in lists.get(item, (item,)))

    @property
    def memory_key(self) -> str:
        """What buttons with this list share what they remember by."""
        return ",".join(self.items)


@dataclass(frozen=True)
class Panel:
    """A :data:`PANEL_PREFIX` button: shown as ``title`` with command
    ``icon``'s icon and an arrow; a click opens the panel the window
    builds for ``name``."""

    name: str
    title: Title
    icon: str

    def __post_init__(self) -> None:
        if not self.name.startswith(PANEL_PREFIX):
            raise ValueError(f"panel {self.name!r} is not named {PANEL_PREFIX}…")


#: The most buttons a row of :attr:`RibbonGroup.in_row` holds, unless its
#: group says.
IN_ROW = 6


@dataclass(frozen=True)
class RibbonGroup:
    """Buttons with a title underneath, inside a ribbon tab."""

    name: str
    title: Title
    commands: tuple[str, ...]
    #: The commands shown as large buttons, three rows high; the others are
    #: small, stacked three to a column (Open CAD Studio's ribbon,
    #: maintainer 2026-12-07). A control may be as high as they are (the
    #: patterns of the Hatch tab, ADR 0070 D4).
    large: frozenset[str] = frozenset()
    #: The small buttons that stand side by side: those that follow each
    #: other in ``commands`` share a row, :attr:`row_length` at most and the rest
    #: under them, spread to their column's width (the layer tools under the
    #: layer list, ADR 0060 D3).
    in_row: frozenset[str] = frozenset()
    #: The most of them in a row.
    row_length: int = IN_ROW
    #: Those that start a row of their own, the one before them not being
    #: full: such rows are each spread by itself, and may have controls (the
    #: Format group of the Table Editor tab, ADR 0069 D5).
    row_starts: frozenset[str] = frozenset()
    #: The small buttons and controls that start a column of their own, the
    #: one before them not being full (the dimension style beside the two
    #: small buttons of the Dimensions group, ADR 0061 D3).
    column_starts: frozenset[str] = frozenset()
    #: The buttons with a drop-down list, each named in ``commands``.
    dropdowns: tuple[DropDown, ...] = ()
    #: The width of each :data:`CONTROL_PREFIX` entry in ``commands``, in
    #: pixels (the mockup's: 170 for the layer, 130 for a property).
    control_widths: tuple[tuple[str, int], ...] = ()
    #: The :data:`PANEL_PREFIX` buttons, each named in ``commands``.
    panels: tuple[Panel, ...] = ()
    #: A command button's own name on the ribbon, where it differs from its
    #: menu label (Configuration for CUI, ADR 0055 D1).
    titles: tuple[tuple[str, Title], ...] = ()
    #: The command of the group's settings dialog, which the small gear at
    #: the right of its name runs (ADR 0061 D4); None: no gear.
    settings: str | None = None
    #: What the group's own panel holds, which opens under its name (ADR
    #: 0061 D7), one to a row: controls, each with its title, and commands
    #: (``"MULTIPLE POINT"`` too, as a drop-down's items), each a button
    #: that runs it and closes the panel, as AutoCAD's slide-out panel
    #: (ADR 0066 D1), with an arrow beside it when it has a drop-down of
    #: names; none: no panel, and no arrow after the name.
    name_panel: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        for name in self.name_panel:
            if name.startswith((MENU_PREFIX, PANEL_PREFIX)):
                raise ValueError(
                    f"{name!r} in the panel of {self.name!r} is not a control or a command"
                )
        for dropdown in self.dropdowns:
            if dropdown.name in self.name_panel and not dropdown.named:
                raise ValueError(f"drop-down {dropdown.name!r} in a panel needs names")
        for name in self.in_row:
            if (
                name not in self.commands
                or name in self.large
                or (name.startswith(CONTROL_PREFIX) and not self.row_starts)
            ):
                raise ValueError(f"{name!r} is not a small button of {self.name!r}")
        for name in self.row_starts:
            if name not in self.in_row:
                raise ValueError(f"{name!r} starts no row of {self.name!r}")
        for name in self.column_starts:
            if name not in self.commands or name in self.large:
                raise ValueError(f"{name!r} starts no column of {self.name!r}")
        for panel in self.panels:
            if panel.name not in self.commands:
                raise ValueError(f"panel {panel.name!r} is not a button of {self.name!r}")
        for dropdown in self.dropdowns:
            if dropdown.name not in (*self.commands, *self.name_panel):
                raise ValueError(f"drop-down {dropdown.name!r} is not a button of {self.name!r}")
        for name in self.commands:
            if name.startswith(MENU_PREFIX) and self.dropdown(name) is None:
                raise ValueError(f"button {name!r} of {self.name!r} has no drop-down")
            if name.startswith(PANEL_PREFIX) and self.panel(name) is None:
                raise ValueError(f"button {name!r} of {self.name!r} has no panel")
        for name, _title in self.titles:
            if name not in self.commands or name.startswith(
                (MENU_PREFIX, CONTROL_PREFIX, PANEL_PREFIX)
            ):
                raise ValueError(f"{name!r} is not a command button of {self.name!r}")
        for name, width in self.control_widths:
            if not name.startswith(CONTROL_PREFIX) or name not in self.commands:
                raise ValueError(f"{name!r} is not a control of {self.name!r}")
            if width <= 0:
                raise ValueError(f"control {name!r} of {self.name!r} needs a width")

    def dropdown(self, name: str) -> DropDown | None:
        """The drop-down list of button ``name``, if it has one."""
        return next((d for d in self.dropdowns if d.name == name), None)

    def panel(self, name: str) -> Panel | None:
        """The panel of button ``name``, if it opens one."""
        return next((p for p in self.panels if p.name == name), None)

    def rows(self) -> list[tuple[tuple[str, ...], int]]:
        """The rows of its :attr:`in_row` buttons, each with the places it
        is spread over: those of the rows it stands under, so that the
        buttons are in columns."""
        rows: list[tuple[tuple[str, ...], int]] = []
        for together, names in groupby(self.commands, lambda name: name in self.in_row):
            if together and self.row_starts:
                own: list[list[str]] = []
                for name in names:
                    if not own or name in self.row_starts:
                        own.append([])
                    own[-1].append(name)
                rows += [(tuple(row), len(row)) for row in own]
            elif together:
                run = list(batched(names, self.row_length))
                rows += [(row, len(run[0])) for row in run]
        return rows

    def button_title(self, name: str) -> Title | None:
        """Button ``name``'s own name on the ribbon, if the group gives one."""
        return dict(self.titles).get(name)

    def control_width(self, name: str) -> int | None:
        """The width of control ``name``, if the group gives one."""
        return dict(self.control_widths).get(name)

    def items(self) -> set[str]:
        """Its commands and drop-down items, its panel's commands too,
        without the drop-down-only buttons, the panels, the controls and a
        table's tools."""
        names = {
            name
            for name in (*self.commands, *self.name_panel)
            if not name.startswith((MENU_PREFIX, CONTROL_PREFIX, PANEL_PREFIX))
        }
        for dropdown in self.dropdowns:
            names.update(dropdown.commands)
        return {name for name in names if not name.startswith(TOOL_PREFIXES)}


#: The context of the block editor's contextual ribbon tab.
BLOCK_EDITOR = "block_editor"
#: That of the Table Editor's, while a cell of a table is selected. Leaving
#: it goes back to the tab there was before (ADR 0069 D5).
TABLE_EDITOR = "table_editor"
#: That of the Hatch tab, while HATCH or GRADIENT runs; it goes back too.
HATCHING = "hatching"
#: That of the Layout tab, while a layout's sheet is in front (ADR 0072 D4).
LAYOUT_SHEET = "layout_sheet"


@dataclass(frozen=True)
class RibbonTab:
    name: str
    title: Title
    groups: tuple[RibbonGroup, ...]
    #: A contextual tab (AutoCAD's) shows only in this context, e.g. while a
    #: block editor is the active document; ``None``: always shown.
    context: str | None = None


@dataclass(frozen=True)
class Discipline:
    """The tools of one discipline (2D drafting, BIM architecture…).

    Every discipline has a ribbon; only those with toolbars (2D drafting)
    can also be shown in the Classic layout (ADR 0015)."""

    name: str
    title: Title
    ribbon: tuple[RibbonTab, ...]
    toolbars: tuple[Toolbar, ...] = ()

    def __post_init__(self) -> None:
        if not self.ribbon:
            raise ValueError(f"discipline {self.name!r} has no ribbon")

    @property
    def layouts(self) -> tuple[Layout, ...]:
        """The layouts it can be shown in, the default first."""
        return LAYOUTS if self.toolbars else ("ribbon",)

    def commands(self) -> set[str]:
        """Every command the discipline shows, in either layout."""
        names = {name for toolbar in self.toolbars for name in toolbar.commands if name}
        for tab in self.ribbon:
            for group in tab.groups:
                names.update(command_of(item) for item in group.items())
        return names

    def items(self) -> set[str]:
        """Every action the discipline shows: its commands, and the
        drop-downs' commands started with an option (``"CIRCLE 2P"``)."""
        names = {name for toolbar in self.toolbars for name in toolbar.commands if name}
        for tab in self.ribbon:
            for group in tab.groups:
                names.update(group.items())
        return names


def default_toolbars(discipline: Discipline) -> dict[str, ToolbarItems]:
    """The toolbars the user can edit, as they come (ADR 0055 D5): the quick
    access toolbar, then the discipline's Classic toolbars."""
    bars = {QUICK_ACCESS_TOOLBAR: QUICK_ACCESS}
    bars.update((toolbar.name, toolbar.commands) for toolbar in discipline.toolbars)
    return bars


def kept_items(items: Iterable[object], known: Container[str]) -> ToolbarItems:
    """A toolbar's buttons as read back: a separator, or a ``known`` command
    once (a toolbar shows an action once); anything else is left out."""
    kept: list[str | None] = []
    for item in items:
        if item is None:
            kept.append(None)
        elif isinstance(item, str) and item in known and item not in kept:
            kept.append(item)
    return tuple(kept)


def group_commands(group: RibbonGroup) -> tuple[str, ...]:
    """The commands a ribbon group offers a toolbar, in its order: its
    buttons, each drop-down's items in its place; not its controls or
    panels."""
    names: list[str] = []
    for name in group.commands:
        if name.startswith(MENU_PREFIX):
            dropdown = group.dropdown(name)
            names += dropdown.commands if dropdown is not None else ()
        elif not name.startswith((CONTROL_PREFIX, PANEL_PREFIX)):
            names.append(name)
            dropdown = group.dropdown(name)
            names += dropdown.commands if dropdown is not None else ()
    return tuple(dict.fromkeys(names))


def ordered_tabs(discipline: Discipline, names: Iterable[str] = ()) -> tuple[RibbonTab, ...]:
    """The discipline's ribbon tabs in the user's order (the Manage tab's
    Configuration, maintainer 2026-12-07): the tabs ``names`` gives, in that
    order, then any it leaves out (a tab added since) in the default order;
    contextual tabs always last. Unknown or repeated names are ignored."""
    fixed = [tab for tab in discipline.ribbon if tab.context is None]
    by_name = {tab.name: tab for tab in fixed}
    chosen: list[RibbonTab] = []
    for name in names:
        tab = by_name.pop(name, None)
        if tab is not None:
            chosen.append(tab)
    chosen += [tab for tab in fixed if tab.name in by_name]
    return (*chosen, *(tab for tab in discipline.ribbon if tab.context is not None))


#: A ribbon tab's buttons as the user placed them (Interface Settings,
#: ADR 0055 D3): each group's name and its buttons, in order.
Arrangement = tuple[tuple[str, tuple[str, ...]], ...]


def tab_arrangement(tab: RibbonTab) -> Arrangement:
    """``tab``'s buttons as the discipline places them."""
    return tuple((group.name, group.commands) for group in tab.groups)


def group_order(tab: RibbonTab, arrangement: Arrangement) -> tuple[str, ...]:
    """``tab``'s groups in the order ``arrangement`` gives them (the Ribbon
    Tabs page, maintainer 2026-12-14): its known groups once, then any it
    leaves out (one added since) in the tab's own order."""
    names = [group.name for group in tab.groups]
    given = [name for name, _buttons in arrangement if name in names]
    ordered = list(dict.fromkeys(given))
    return tuple(ordered + [name for name in names if name not in ordered])


def placed_buttons(tab: RibbonTab, arrangement: Arrangement) -> Arrangement:
    """Every group of ``tab``, in the order ``arrangement`` gives them, with
    the buttons it places in each, as :func:`arranged_tab` places them; a
    group may be left with none."""
    owner = {name for group in tab.groups for name in group.commands}
    placed: dict[str, list[str]] = {group.name: [] for group in tab.groups}
    seen: set[str] = set()
    for group_name, names in arrangement:
        if group_name not in placed:
            continue
        for name in names:
            if name in owner and name not in seen:
                placed[group_name].append(name)
                seen.add(name)
    for group in tab.groups:
        placed[group.name] += [name for name in group.commands if name not in seen]
    return tuple((name, tuple(placed[name])) for name in group_order(tab, arrangement))


def arranged_tab(tab: RibbonTab, arrangement: Arrangement) -> RibbonTab:
    """``tab`` with its groups in the order ``arrangement`` gives and its
    buttons where it puts them, each only within its own tab (ADR 0055 D3):
    a button keeps its size, drop-down list, panel and width in whichever
    group it goes. A button the arrangement leaves out (one added since)
    comes last in its own group, a group it leaves out last in the tab;
    unknown names, other tabs' buttons, repeated ones and unknown groups
    are ignored. A group left with no button is not shown."""
    owner = {name: group for group in tab.groups for name in group.commands}
    by_name = {group.name: group for group in tab.groups}
    groups = []
    for group_name, names in placed_buttons(tab, arrangement):
        group = by_name[group_name]
        if not names:
            continue
        # Those of its name's panel stay with it.
        found = [owner[name].dropdown(name) for name in names]
        found += [group.dropdown(name) for name in group.name_panel if name not in names]
        panels = (owner[name].panel(name) for name in names)
        widths = ((name, owner[name].control_width(name)) for name in names)
        groups.append(
            replace(
                group,
                commands=names,
                large=frozenset(name for name in names if name in owner[name].large),
                in_row=frozenset(name for name in names if name in owner[name].in_row),
                row_starts=frozenset(name for name in names if name in owner[name].row_starts),
                column_starts=frozenset(
                    name for name in names if name in owner[name].column_starts
                ),
                dropdowns=tuple(d for d in found if d is not None),
                panels=tuple(p for p in panels if p is not None),
                control_widths=tuple((n, w) for n, w in widths if w is not None),
                titles=tuple(
                    (name, title)
                    for name in names
                    if (title := owner[name].button_title(name)) is not None
                ),
            )
        )
    return replace(tab, groups=tuple(groups))


def layout_title(layout: Layout) -> str:
    return tr("Ribbon") if layout == "ribbon" else tr("Classic")


class WorkspaceRegistry:
    """The disciplines that can be chosen, in the order registered."""

    def __init__(self) -> None:
        self._disciplines: dict[str, Discipline] = {}

    def register(self, discipline: Discipline) -> None:
        if discipline.name in self._disciplines:
            raise ValueError(f"discipline {discipline.name!r} is already registered")
        self._disciplines[discipline.name] = discipline

    def get(self, name: str) -> Discipline | None:
        return self._disciplines.get(name)

    def __iter__(self) -> Iterator[Discipline]:
        return iter(self._disciplines.values())

    def __len__(self) -> int:
        return len(self._disciplines)


#: The layer tools the Layers group shows under its list, in two rows: what
#: undoes a tool stands under it (ADR 0060 D3).
LAYER_TOOLS = (
    *("LAYOFF", "LAYISO", "LAYFRZ", "LAYLCK", "LAYMCUR", "LAYMCH"),
    *("LAYON", "LAYUNISO", "LAYTHW", "LAYULK", "LAYCUR"),
)

#: The Table Editor tab's Format and Number groups, three rows each (ADR 0069
#: D5, their mockup's).
_FORMAT_TOOLS = (
    *(TABLE_TEXT_HEIGHT, "table:grow_text", "table:shrink_text"),
    *(TABLE_TEXT_COLOR_PANEL, TABLE_FILL_PANEL, "menu:table_borders"),
    *("table:clear_format", "table:bold", "table:italic", "table:underline"),
)
_NUMBER_TOOLS = (
    TABLE_NUMBER_FORMAT,
    *("table:currency", "table:percent", "table:thousands"),
    *("table:more_decimals", "table:fewer_decimals"),
)

#: The data of a block its cells may show, and how many there are (D10).
BLOCK_DATA = (
    *("name", "code", "type", "category", "subcategory"),
    *("model", "material", "supplier", "cost", "quantity"),
)

#: The Text button of Home and Annotate: Multiline Text until the user
#: picks Single Line Text from its list (ADR 0061 D2).
TEXT_DROPDOWN = DropDown("MTEXT", ("MTEXT", "TEXT"), remember=True)

#: What the Text groups show of the text used last: beside the button in
#: Annotate, in the panel under the group's name in Home (ADR 0061 D7).
TEXT_CONTROLS = (TEXT_STYLE, TEXT_HEIGHT, TEXT_JUSTIFY)

#: What the Dimensions groups show of the dimension style and DIMASSOC: at
#: the right in Annotate, in the panel under the group's name in Home, as
#: the Text groups (ADR 0059 delivery 8, the mockup approved 2026-12-22).
DIMENSION_CONTROLS = (DIMENSION_STYLE, DIMENSION_ASSOCIATIVE)

#: The dimensions' three buttons, the same in Home and Annotate, each
#: showing the kind last picked from its list (ADR 0061 D3, maintainer,
#: 2026-12-23): the lengths, large; the angles and radii; and those that go
#: on from another one.
LENGTH_DROPDOWN = DropDown("DIMLINEAR", ("DIMLINEAR", "DIMALIGNED"), remember=True, steady=True)
RADIAL_DROPDOWN = DropDown("DIMRADIUS", ("DIMANGULAR", "DIMRADIUS", "DIMDIAMETER"), remember=True)
CHAINED_DROPDOWN = DropDown("DIMBASELINE", ("DIMBASELINE", "DIMCONTINUE"), remember=True)
DIMENSION_DROPDOWNS = (LENGTH_DROPDOWN, RADIAL_DROPDOWN, CHAINED_DROPDOWN)
DIMENSION_BUTTONS = tuple(dropdown.name for dropdown in DIMENSION_DROPDOWNS)

#: 2D drafting, the discipline of milestone 2.4.
CAD = Discipline(
    name="cad",
    title=lambda: tr("2D drafting"),
    ribbon=(
        RibbonTab(
            "home",
            lambda: tr("Home"),
            (
                # New, Open, Save, Save As, Undo and Redo are in the quick
                # access toolbar, Close in the File menu (ADR 0049 D4).
                # Open CAD Studio's Home tab (ADR 0049; the ribbon mockup,
                # maintainer 2026-12-07): Draw, Modify, Text, Layers, Block,
                # Properties, with AutoCAD's drop-down buttons.
                RibbonGroup(
                    "draw",
                    lambda: tr("Draw"),
                    ("LINE", "PLINE", "CIRCLE", "ARC", "RECTANG", "ELLIPSE", "SPLINE", "HATCH"),
                    large=frozenset({"LINE", "PLINE", "CIRCLE", "ARC"}),
                    dropdowns=(
                        DropDown("CIRCLE", ("CIRCLE", "CIRCLE 2P", "CIRCLE 3P")),
                        DropDown("ARC", ("ARC", "ARC C")),
                        # Its mockup's, 2026-12-24 (ADR 0070 D4).
                        DropDown("HATCH", ("HATCH", "GRADIENT", "BOUNDARY")),
                    ),
                    # AutoCAD's slide-out panel (ADR 0066 D1, D4).
                    name_panel=(
                        "MULTIPLE POINT",
                        "DIVIDE",
                        "MEASURE",
                        "PTYPE",
                        "BOUNDARY",
                        "REGION",
                    ),
                ),
                RibbonGroup(
                    "modify",
                    lambda: tr("Modify"),
                    (
                        "MOVE",
                        "COPY",
                        "STRETCH",
                        "ROTATE",
                        "MIRROR",
                        "SCALE",
                        "TRIM",
                        "FILLET",
                        "menu:array",
                        "ERASE",
                        "EXPLODE",
                        "OFFSET",
                        "BREAK",
                        "JOIN",
                    ),
                    dropdowns=(
                        DropDown("TRIM", ("TRIM", "EXTEND")),
                        DropDown("FILLET", ("FILLET", "CHAMFER")),
                        DropDown(
                            "menu:array",
                            ("ARRAYRECT", "ARRAYPOLAR", "ARRAYPATH"),
                            title=lambda: tr("Array"),
                        ),
                    ),
                ),
                RibbonGroup(
                    "home_text",
                    lambda: tr("Text"),
                    ("MTEXT",),
                    large=frozenset({"MTEXT"}),
                    dropdowns=(TEXT_DROPDOWN,),
                    settings="STYLE",
                    name_panel=TEXT_CONTROLS,
                ),
                RibbonGroup(
                    "home_dimensions",
                    lambda: tr("Dimensions"),
                    DIMENSION_BUTTONS,
                    large=frozenset({LENGTH_DROPDOWN.name}),
                    dropdowns=DIMENSION_DROPDOWNS,
                    settings="DIMSTYLE",
                    name_panel=DIMENSION_CONTROLS,
                ),
                RibbonGroup(
                    "layers",
                    lambda: tr("Layers"),
                    ("LAYER", CURRENT_LAYER, *LAYER_TOOLS),
                    large=frozenset({"LAYER"}),
                    in_row=frozenset(LAYER_TOOLS),
                    control_widths=((CURRENT_LAYER, 210),),
                ),
                RibbonGroup(
                    "home_block",
                    lambda: tr("Block"),
                    ("INSERT", "BLOCK", "BEDIT"),
                    large=frozenset({"INSERT"}),
                    dropdowns=(DropDown("INSERT", ("INSERT", "BLOCKSPALETTE")),),
                ),
                RibbonGroup(
                    "properties",
                    lambda: tr("Properties"),
                    ("MATCHPROP", CURRENT_COLOR, CURRENT_LINEWEIGHT, CURRENT_LINETYPE),
                    large=frozenset({"MATCHPROP"}),
                    control_widths=(
                        (CURRENT_COLOR, 150),
                        (CURRENT_LINEWEIGHT, 150),
                        (CURRENT_LINETYPE, 150),
                    ),
                ),
            ),
        ),
        # Blocks, as AutoCAD's Insert tab (ADR 0023 D4).
        RibbonTab(
            "insert",
            lambda: tr("Insert"),
            (
                RibbonGroup(
                    "block",
                    lambda: tr("Block"),
                    ("INSERT", "BLOCK", "BEDIT"),
                    large=frozenset({"INSERT"}),
                ),
            ),
        ),
        # Annotation tools, as AutoCAD's Annotate tab: texts first, then
        # dimensions (ADR 0059) and tables (ADR 0069); leaders join them in
        # phase 04.
        RibbonTab(
            "annotate",
            lambda: tr("Annotate"),
            (
                # The same button as Home's, remembering with it (ADR 0061 D2).
                RibbonGroup(
                    "text",
                    lambda: tr("Text"),
                    ("MTEXT", *TEXT_CONTROLS),
                    large=frozenset({"MTEXT"}),
                    dropdowns=(TEXT_DROPDOWN,),
                    control_widths=tuple((name, 150) for name in TEXT_CONTROLS),
                    settings="STYLE",
                ),
                RibbonGroup(
                    "dimensions",
                    lambda: tr("Dimensions"),
                    (*DIMENSION_BUTTONS, *DIMENSION_CONTROLS),
                    large=frozenset({LENGTH_DROPDOWN.name}),
                    column_starts=frozenset({DIMENSION_STYLE}),
                    dropdowns=DIMENSION_DROPDOWNS,
                    control_widths=((DIMENSION_STYLE, 150),),
                    settings="DIMSTYLE",
                ),
                RibbonGroup(
                    "tables",
                    lambda: tr("Tables"),
                    ("TABLE",),
                    large=frozenset({"TABLE"}),
                    settings="TABLESTYLE",
                ),
                # As AutoCAD's group (ADR 0073 D6).
                RibbonGroup(
                    "annotation_scaling",
                    lambda: tr("Annotation Scaling"),
                    (
                        "AIOBJECTSCALEADD",
                        "AIOBJECTSCALEREMOVE",
                        "OBJECTSCALE",
                        "SCALELISTEDIT",
                        "ANNORESET",
                    ),
                    large=frozenset({"AIOBJECTSCALEADD", "AIOBJECTSCALEREMOVE"}),
                ),
            ),
        ),
        # Measuring, creating and editing solids (maintainer, 2026-10-31):
        # making them first, then combining them (ADR 0032 D5), then
        # measuring, as AutoCAD's Modeling, Solid Editing and Analysis
        # groups.
        RibbonTab(
            "3d",
            lambda: tr("3D"),
            (
                RibbonGroup(
                    "modeling",
                    lambda: tr("Modeling"),
                    ("BOX", "WEDGE", "CYLINDER", "CONE", "SPHERE", "TORUS", "EXTRUDE", "REVOLVE"),
                    large=frozenset({"EXTRUDE", "REVOLVE"}),
                ),
                RibbonGroup(
                    "solid_editing",
                    lambda: tr("Solid Editing"),
                    ("UNION", "SUBTRACT", "INTERSECT"),
                    large=frozenset({"UNION", "SUBTRACT", "INTERSECT"}),
                ),
                RibbonGroup(
                    "analysis", lambda: tr("Analysis"), ("MASSPROP",), large=frozenset({"MASSPROP"})
                ),
            ),
        ),
        RibbonTab(
            "view",
            lambda: tr("View"),
            (
                RibbonGroup(
                    "navigate",
                    lambda: tr("Navigate"),
                    ("PAN", "ZOOM"),
                    large=frozenset({"PAN", "ZOOM"}),
                ),
                # The current viewport's view panel, its bracket's (ADR
                # 0030 D5, ADR 0051; maintainer 2026-12-11).
                RibbonGroup(
                    "views",
                    lambda: tr("Views"),
                    (VIEWS_PANEL,),
                    large=frozenset({VIEWS_PANEL}),
                    panels=(Panel(VIEWS_PANEL, lambda: tr("3D Views"), "-VIEW"),),
                ),
                # AutoCAD's Model Viewports (ADR 0052 D5): the twelve
                # layouts, the fourth bracket's, and Join; named Viewports
                # (maintainer, 2026-12-14).
                RibbonGroup(
                    "viewports",
                    lambda: tr("Viewports"),
                    (VIEWPORTS_PANEL, "-VPORTS J"),
                    large=frozenset({VIEWPORTS_PANEL}),
                    panels=(Panel(VIEWPORTS_PANEL, lambda: tr("Viewports"), "-VPORTS"),),
                ),
                # The current viewport's visual style, each with its
                # picture (ADR 0057 D7), as AutoCAD's Visual Styles list.
                RibbonGroup(
                    "visual_styles",
                    lambda: tr("Visual Styles"),
                    (VISUAL_STYLE,),
                    control_widths=((VISUAL_STYLE, 150),),
                ),
                # Palettes: one button, Active Palettes, pressed while any
                # palette is open (maintainer, 2026-12-14; each palette had
                # its own button, ADR 0025 D2).
                RibbonGroup(
                    "palettes",
                    lambda: tr("Palettes"),
                    ("PALETTES",),
                    large=frozenset({"PALETTES"}),
                ),
            ),
        ),
        # Tools that manage the drawing (ADR 0053 D6, maintainer
        # 2026-12-12: Units now; Limits, Purge and Rename later) and the
        # interface itself: Configuration opens Interface Settings (ADR
        # 0055 D1; before, a list whose item ordered the tabs).
        RibbonTab(
            "manage",
            lambda: tr("Manage"),
            (
                # Interface first (maintainer, 2026-12-14).
                RibbonGroup(
                    "interface",
                    lambda: tr("Interface"),
                    ("CUI",),
                    large=frozenset({"CUI"}),
                    titles=(("CUI", lambda: tr("Configuration")),),
                ),
                RibbonGroup(
                    "drawing",
                    lambda: tr("Drawing"),
                    ("UNITS", "SCALELISTEDIT"),
                    large=frozenset({"UNITS"}),
                ),
            ),
        ),
        # AutoCAD's contextual Block Editor tab: only while a block editor
        # is the active document (ADR 0023 D3).
        RibbonTab(
            "block_editor",
            lambda: tr("Block Editor"),
            (
                RibbonGroup(
                    "block_editor",
                    lambda: tr("Block Editor"),
                    ("BSAVE", "BCLOSE"),
                    large=frozenset({"BSAVE", "BCLOSE"}),
                ),
            ),
            context=BLOCK_EDITOR,
        ),
        # The tools of the table a cell is selected in (ADR 0069 D5), its
        # mockup approved on 2026-12-23.
        RibbonTab(
            "table_editor",
            lambda: tr("Table Editor"),
            (
                RibbonGroup(
                    "table_clipboard",
                    lambda: tr("Clipboard"),
                    ("table:paste", "table:cut", "table:copy", "table:format_painter"),
                    large=frozenset({"table:paste"}),
                ),
                RibbonGroup(
                    "table_format",
                    lambda: tr("Format"),
                    _FORMAT_TOOLS,
                    in_row=frozenset(_FORMAT_TOOLS),
                    row_starts=frozenset(
                        {TABLE_TEXT_HEIGHT, TABLE_TEXT_COLOR_PANEL, "table:clear_format"}
                    ),
                    dropdowns=(
                        DropDown(
                            "menu:table_borders",
                            (
                                "table:borders_all",
                                "table:borders_outer",
                                "table:borders_inner",
                                "table:borders_top",
                                "table:borders_bottom",
                                "table:borders_none",
                                "table:borders_style",
                            ),
                            lambda: tr("Borders"),
                            icon="table:borders_outer",
                        ),
                    ),
                    panels=(
                        Panel(TABLE_TEXT_COLOR_PANEL, lambda: tr("Text Color"), "table:text_color"),
                        Panel(TABLE_FILL_PANEL, lambda: tr("Fill Color"), "table:fill"),
                    ),
                    control_widths=((TABLE_TEXT_HEIGHT, 74),),
                ),
                RibbonGroup(
                    "table_alignment",
                    lambda: tr("Alignment"),
                    (
                        "table:top",
                        "table:middle",
                        "table:bottom",
                        "table:left",
                        "table:center",
                        "table:right",
                        "menu:table_merge",
                        "table:wrap",
                        "table:justify",
                    ),
                    in_row=frozenset(
                        {
                            "table:top",
                            "table:middle",
                            "table:bottom",
                            "table:left",
                            "table:center",
                            "table:right",
                            "menu:table_merge",
                            "table:wrap",
                            "table:justify",
                        }
                    ),
                    row_length=3,
                    dropdowns=(
                        DropDown(
                            "menu:table_merge",
                            (
                                "table:merge_all",
                                "table:merge_rows",
                                "table:merge_columns",
                                "table:unmerge",
                            ),
                            lambda: tr("Merge"),
                        ),
                        DropDown(
                            "table:wrap",
                            (
                                "table:stack",
                                "table:flat",
                                "table:turn_up",
                                "table:turn_down",
                                "menu:table_across",
                                "table:wrap",
                                "table:shrink",
                                "table:fit_rows",
                            ),
                            named=True,
                            lines=frozenset({"menu:table_across", "table:wrap"}),
                            branches=(
                                DropDown(
                                    "menu:table_across",
                                    ("table:across_row", "table:across_column"),
                                    lambda: tr("Center Across Selection"),
                                    named=True,
                                ),
                            ),
                        ),
                        DropDown(
                            "table:bullets",
                            (
                                "table:bullet_dot",
                                "table:bullet_circle",
                                "table:bullet_square",
                                "table:bullet_dash",
                                "table:bullet_check",
                                "table:bullets_off",
                            ),
                            named=True,
                            lines=frozenset({"table:bullets_off"}),
                        ),
                        DropDown(
                            "table:numbering",
                            (
                                "table:number_figures",
                                "table:number_paren",
                                "table:number_capitals",
                                "table:number_letters",
                                "table:number_capital_roman",
                                "table:number_roman",
                                "table:number_from_one",
                                "table:number_go_on",
                                "table:numbers_off",
                            ),
                            named=True,
                            lines=frozenset({"table:number_from_one"}),
                        ),
                    ),
                    # As Word's, for the texts of the cells.
                    name_panel=(
                        "table:bullets",
                        "table:numbering",
                        "table:indent_less",
                        "table:indent_more",
                    ),
                ),
                RibbonGroup(
                    "table_number",
                    lambda: tr("Number"),
                    _NUMBER_TOOLS,
                    in_row=frozenset(_NUMBER_TOOLS),
                    row_starts=frozenset(
                        {TABLE_NUMBER_FORMAT, "table:currency", "table:more_decimals"}
                    ),
                    control_widths=((TABLE_NUMBER_FORMAT, 120),),
                ),
                RibbonGroup(
                    "table_formulas",
                    lambda: tr("Formulas"),
                    (
                        "table:function",
                        "table:autosum",
                        "table:recent",
                        "table:show_formulas",
                    ),
                    large=frozenset({"table:function", "table:autosum"}),
                    dropdowns=(
                        DropDown(
                            "table:autosum",
                            (
                                "table:sum",
                                "table:average",
                                "table:count",
                                "table:max",
                                "table:min",
                                "table:number_rows",
                                "table:more_functions",
                            ),
                            named=True,
                            lines=frozenset({"table:number_rows", "table:more_functions"}),
                        ),
                    ),
                    # The library at each of its groups.
                    name_panel=(
                        "table:financial",
                        "table:logical",
                        "table:text",
                        "table:date",
                        "table:lookup",
                        "table:math",
                        "table:statistical",
                        "table:engineering",
                        "table:information",
                        "table:blocks",
                    ),
                ),
                RibbonGroup(
                    "table_blocks",
                    lambda: tr("Blocks"),
                    ("table:block_in_cell", "menu:table_data", "table:configure"),
                    dropdowns=(
                        DropDown(
                            "menu:table_data",
                            tuple(f"table:data_{name}" for name in BLOCK_DATA),
                            lambda: tr("Data from the Block"),
                            icon="table:block_data",
                            named=True,
                            lines=frozenset({"table:data_quantity"}),
                        ),
                    ),
                ),
                RibbonGroup(
                    "table_rows_and_columns",
                    lambda: tr("Rows and Columns"),
                    (
                        "menu:table_insert",
                        "menu:table_delete",
                        COLUMN_WIDTH,
                        ROW_HEIGHT,
                        "table:even_columns",
                        "table:even_rows",
                        "table:fit",
                    ),
                    large=frozenset({"menu:table_insert", "menu:table_delete"}),
                    in_row=frozenset({"table:even_columns", "table:even_rows", "table:fit"}),
                    dropdowns=(
                        DropDown(
                            "menu:table_insert",
                            (
                                "table:row_above",
                                "table:row_below",
                                "table:column_left",
                                "table:column_right",
                            ),
                            lambda: tr("Insert"),
                            icon="table:insert",
                        ),
                        DropDown(
                            "menu:table_delete",
                            ("table:delete_rows", "table:delete_columns"),
                            lambda: tr("Delete"),
                        ),
                    ),
                    control_widths=((COLUMN_WIDTH, 116), (ROW_HEIGHT, 116)),
                ),
                RibbonGroup(
                    "table_data",
                    lambda: tr("Data"),
                    (
                        "table:subtotals",
                        "table:total_row",
                        "table:sort_up",
                        "table:sort_down",
                        "table:fill_down",
                    ),
                    large=frozenset({"table:subtotals", "table:total_row"}),
                ),
                RibbonGroup(
                    "table_design",
                    lambda: tr("Design"),
                    (
                        TABLE_DESIGNS_PANEL,
                        TABLE_DESIGN_COLOR_PANEL,
                        "table:save_design",
                        "table:remove_design",
                    ),
                    large=frozenset({TABLE_DESIGNS_PANEL}),
                    panels=(
                        Panel(TABLE_DESIGNS_PANEL, lambda: tr("Designs"), "table:designs"),
                        Panel(
                            TABLE_DESIGN_COLOR_PANEL,
                            lambda: tr("Design Color"),
                            "table:design_color",
                        ),
                    ),
                    # Which parts of it the table shows.
                    name_panel=("control:table_design",),
                ),
                RibbonGroup(
                    "table_configuration",
                    lambda: tr("Configuration"),
                    ("table:group_order",),
                    large=frozenset({"table:group_order"}),
                ),
                RibbonGroup(
                    "table_close",
                    lambda: tr("Close"),
                    ("table:close",),
                    large=frozenset({"table:close"}),
                ),
            ),
            context=TABLE_EDITOR,
        ),
        # The hatch being made (ADR 0070 D4), its mockup approved on
        # 2026-12-24. What associates it with its boundary comes with that
        # (delivery 6).
        RibbonTab(
            HATCHING,
            lambda: tr("Hatch"),
            (
                RibbonGroup(
                    "hatch_boundaries",
                    lambda: tr("Boundaries"),
                    ("hatch:points", "hatch:objects", "hatch:remove", "hatch:recreate"),
                    large=frozenset({"hatch:points"}),
                ),
                RibbonGroup(
                    "hatch_fill",
                    lambda: tr("Fill"),
                    ("hatch:solid", "hatch:gradient", "hatch:pattern", HATCH_GALLERY),
                    large=frozenset(
                        {"hatch:solid", "hatch:gradient", "hatch:pattern", HATCH_GALLERY}
                    ),
                    settings="hatch:manager",
                ),
                RibbonGroup(
                    "hatch_properties",
                    lambda: tr("Properties"),
                    (
                        HATCH_COLOR,
                        HATCH_SECOND_COLOR,
                        HATCH_LAYER,
                        HATCH_TRANSPARENCY,
                        HATCH_BACK_TRANSPARENCY,
                        HATCH_ANGLE,
                        HATCH_SCALE,
                    ),
                    column_starts=frozenset({HATCH_ANGLE}),
                    control_widths=(
                        (HATCH_COLOR, 142),
                        (HATCH_SECOND_COLOR, 142),
                        (HATCH_LAYER, 142),
                        (HATCH_TRANSPARENCY, 82),
                        (HATCH_BACK_TRANSPARENCY, 82),
                        (HATCH_ANGLE, 100),
                        (HATCH_SCALE, 100),
                    ),
                ),
                RibbonGroup(
                    "hatch_origin",
                    lambda: tr("Origin"),
                    (HATCH_ORIGIN,),
                    large=frozenset({HATCH_ORIGIN}),
                ),
                RibbonGroup(
                    "hatch_islands",
                    lambda: tr("Islands"),
                    (
                        "hatch:normal",
                        "hatch:outer",
                        "hatch:ignore",
                        "hatch:texts",
                        "hatch:island",
                        "hatch:marks",
                    ),
                    large=frozenset({"hatch:normal", "hatch:outer", "hatch:ignore"}),
                ),
                RibbonGroup(
                    "hatch_options",
                    lambda: tr("Options"),
                    ("hatch:associative", "hatch:separate", "hatch:match", HATCH_GAP),
                    control_widths=((HATCH_GAP, 84),),
                ),
                RibbonGroup(
                    "hatch_close",
                    lambda: tr("Close"),
                    ("hatch:close",),
                    large=frozenset({"hatch:close"}),
                ),
            ),
            context=HATCHING,
        ),
        # A layout in front (ADR 0072 D4), its mockup approved with the ADR.
        RibbonTab(
            LAYOUT_SHEET,
            lambda: tr("Layout"),
            (
                RibbonGroup(
                    "layout_page",
                    lambda: tr("Layout"),
                    ("LAYOUTNEW", "PAGESETUP"),
                    large=frozenset({"LAYOUTNEW", "PAGESETUP"}),
                    dropdowns=(DropDown("LAYOUTNEW", ("LAYOUTNEW", "LAYOUT T")),),
                    titles=(
                        ("LAYOUTNEW", lambda: tr("New")),
                        ("PAGESETUP", lambda: tr("Page Setup")),
                    ),
                ),
                RibbonGroup(
                    "layout_plotting",
                    lambda: tr("Plot"),
                    ("PLOT", "PREVIEW", "ASPLOTTED", "STYLESMANAGER"),
                    large=frozenset({"PLOT", "PREVIEW", "ASPLOTTED", "STYLESMANAGER"}),
                    titles=(
                        ("PLOT", lambda: tr("Plot PDF")),
                        ("PREVIEW", lambda: tr("Preview")),
                        ("ASPLOTTED", lambda: tr("As Plotted")),
                        ("STYLESMANAGER", lambda: tr("Manage Tables")),
                    ),
                ),
                RibbonGroup(
                    "layout_viewports",
                    lambda: tr("Viewports"),
                    ("MVIEW NE", "MVIEW", "menu:viewports"),
                    large=frozenset({"MVIEW NE", "MVIEW", "menu:viewports"}),
                    dropdowns=(
                        DropDown("MVIEW", ("MVIEW", "MVIEW P", "MVIEW O")),
                        DropDown(
                            "menu:viewports",
                            ("MVIEW F", "MVIEW 2", "MVIEW 3", "MVIEW 4"),
                            lambda: tr("Multiple"),
                            icon="MVIEW 4",
                        ),
                    ),
                    titles=(
                        ("MVIEW NE", lambda: tr("New View")),
                        ("MVIEW", lambda: tr("Rectangular")),
                    ),
                ),
                RibbonGroup(
                    "layout_viewport",
                    lambda: tr("Selected Viewport"),
                    (
                        VIEWPORT_SCALE,
                        "viewport:content",
                        "viewport:lock",
                        "viewport:maximize",
                    ),
                    large=frozenset({"viewport:lock", "viewport:maximize"}),
                    control_widths=((VIEWPORT_SCALE, 104),),
                ),
            ),
            context=LAYOUT_SHEET,
        ),
    ),
    toolbars=(
        Toolbar(
            "standard",
            lambda: tr("Standard"),
            ("NEW", "OPEN", "SAVE", None, "UNDO", "REDO", None, "ZOOM"),
        ),
        Toolbar(
            "draw",
            lambda: tr("Draw"),
            (
                "LINE",
                "PLINE",
                "RECTANG",
                "CIRCLE",
                "ARC",
                "ELLIPSE",
                "SPLINE",
                None,
                "INSERT",
                "BLOCK",
                "BEDIT",
                "POINT",
                None,
                "MTEXT",
                "TEXT",
            ),
        ),
        Toolbar(
            "modify",
            lambda: tr("Modify"),
            (
                "ERASE",
                "COPY",
                "MIRROR",
                "OFFSET",
                "TRIM",
                "EXTEND",
                "BREAK",
                "JOIN",
                "ARRAYRECT",
                "ARRAYPOLAR",
                "ARRAYPATH",
                "FILLET",
                "CHAMFER",
                None,
                "MOVE",
                "STRETCH",
                "ROTATE",
                "SCALE",
                None,
                "EXPLODE",
            ),
        ),
        Toolbar("layers", lambda: tr("Layers"), ("LAYER", "MATCHPROP")),
    ),
)


def builtin_workspaces() -> WorkspaceRegistry:
    registry = WorkspaceRegistry()
    registry.register(CAD)
    return registry
