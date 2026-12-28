"""The icons of the 3D, View and Manage tabs, the block editor's and the
menus' commands (maintainer, 2026-12-09, reviewed on the ribbon mockup's
canvas; Budget with a dollar sign; Linetype, Rename, Purge, Distance and
ID Point, 2026-12-14): drawn at Open CAD Studio's 16 and 32 px
in both themes, in the house style, each in its ribbon group's or menu's
folder, and shown wherever the command is."""

import xml.etree.ElementTree as ET
from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QAction
from PySide6.QtWidgets import QMenu, QToolButton
from pytestqt.qtbot import QtBot
from ribbon_groups import ribbon_groups
from ui_fakes import QuietUi

from arqstudiocad.commands.views import VIEWS
from arqstudiocad.ui.command_icons import (
    command_icon,
    draw_icon_files,
    group_settings_icon_file,
    home_icon_files,
    modify_icon_files,
    navigation_icon_files,
    other_icon_files,
    palette_icon_files,
    table_icon,
    table_icon_files,
    view_icon_files,
    viewport_icon_files,
)
from arqstudiocad.ui.main_window import MainWindow
from arqstudiocad.ui.ribbon import Ribbon
from arqstudiocad.ui.table_tools import tool_labels
from arqstudiocad.ui.theme import THEMES, Theme
from arqstudiocad.workspaces import Discipline, RibbonGroup, RibbonTab

#: Each command and its ribbon group's or menu's folder.
OTHER_COMMANDS = {
    "BOX": "icons_modeling",
    "WEDGE": "icons_modeling",
    "CYLINDER": "icons_modeling",
    "CONE": "icons_modeling",
    "SPHERE": "icons_modeling",
    "TORUS": "icons_modeling",
    "EXTRUDE": "icons_modeling",
    "REVOLVE": "icons_modeling",
    "UNION": "icons_modeling",
    "SUBTRACT": "icons_modeling",
    "INTERSECT": "icons_modeling",
    "MASSPROP": "icons_modeling",
    "ZOOM": "icons_view",
    "PAN": "icons_view",
    "3DORBIT": "icons_view",
    "-VIEW": "icons_view",
    "-VPORTS": "icons_view",
    "-VPORTS J": "icons_view",
    "BLOCKSPALETTE": "icons_view",
    "PROPERTIES": "icons_view",
    "BUDGET": "icons_view",
    "PALETTES": "icons_view",
    "RIBBONTABS": "icons_manage",
    "CUI": "icons_manage",
    "ALIASEDIT": "icons_manage",
    "TOOLBAR": "icons_manage",
    "UNITS": "icons_manage",
    "SCALELISTEDIT": "icons_manage",
    "AIOBJECTSCALEADD": "icons_annotate",
    "AIOBJECTSCALEREMOVE": "icons_annotate",
    "OBJECTSCALE": "icons_annotate",
    "ANNORESET": "icons_annotate",
    "BSAVE": "icons_block",
    "BCLOSE": "icons_block",
    "CLOSE": "icons_actions",
    "OPTIONS": "icons_tools",
    "DSETTINGS": "icons_tools",
    "DISTANCE": "icons_tools",
    "IDPOINT": "icons_tools",
    "SELECT": "icons_tools",
    "LINETYPE": "icons_properties",
    "RENAME": "icons_manage",
    "PURGE": "icons_manage",
    "LAYOUTNEW": "icons_layouts",
    "LAYOUT T": "icons_layouts",
    "PAGESETUP": "icons_layouts",
    "PLOT": "icons_layouts",
    "PREVIEW": "icons_layouts",
    "ASPLOTTED": "icons_layouts",
    "STYLESMANAGER": "icons_layouts",
    "MVIEW": "icons_layouts",
    "MVIEW NE": "icons_layouts",
    "MVIEW P": "icons_layouts",
    "MVIEW O": "icons_layouts",
    "MVIEW F": "icons_layouts",
    "MVIEW 2": "icons_layouts",
    "MVIEW 3": "icons_layouts",
    "MVIEW 4": "icons_layouts",
    "VPMAX": "icons_layouts",
    "VPMIN": "icons_layouts",
}
#: The tools of a layout's viewports, as they show what they do next.
VIEWPORT_TOOLS = (
    "viewport:content",
    "viewport:lock",
    "viewport:maximize",
    "viewport:restore",
    "viewport:unlock",
)
STROKE = {"dark": "#D4D7DC", "light": "#3D434B"}
ACCENT = "#FF8A1F"
#: Stroke width and pick point radius by size.
METRICS = {16: (2.25, 2.5), 32: (1.5, 2.0)}


@pytest.mark.parametrize("command", OTHER_COMMANDS)
def test_each_has_16_and_32_px_artwork_in_both_themes_in_its_folder(
    qtbot: QtBot, command: str
) -> None:
    # qtbot: drawing a pixmap needs the application.
    for theme in THEMES:
        files = other_icon_files(command, theme)
        assert sorted(files) == [16, 32], theme
        assert all(p.is_file() for p in files.values()), theme
        assert files[16].parent.parent.name == OTHER_COMMANDS[command], command
        assert files[16].parent.name == ("dark-themes" if theme == "dark" else "clear-themes")
        others = (draw_icon_files, modify_icon_files, home_icon_files)
        assert all(f(command, theme) == {} for f in others), "one drawing per command"
        pixmap = command_icon(command, theme).pixmap(32, 32)
        assert not pixmap.isNull() and pixmap.width() == 32, theme
    assert other_icon_files("LINE", "dark") == {} and other_icon_files("LAYER", "dark") == {}


@pytest.mark.parametrize(
    "folder", ["icons_layouts", "icons_modeling", "icons_view", "icons_manage", "icons_tools"]
)
def test_the_new_folders_hold_only_these_drawings(folder: str) -> None:
    for theme in THEMES:
        files = [
            p
            for c, f in OTHER_COMMANDS.items()
            if f == folder
            for p in other_icon_files(c, theme).values()
        ]
        if folder == "icons_view":
            # The navigation bar's Home and Zoom Extents (ADR 0050 D4).
            for button in ("home", "extents"):
                files.extend(navigation_icon_files(button, theme).values())
            # -VIEW's preset views.
            for view in VIEWS:
                files.extend(view_icon_files(view, theme).values())
            # The palettes without a command, for Palette Settings.
            for palette in ("history", "command_line"):
                files.extend(palette_icon_files(palette, theme).values())
        if folder == "icons_layouts":
            for tool in VIEWPORT_TOOLS:
                files.extend(viewport_icon_files(tool, theme).values())
        if folder == "icons_manage":
            # The gear on a ribbon group's name (ADR 0061 D4).
            files.append(group_settings_icon_file(theme))
        directory = files[0].parent
        assert {p.name for p in directory.glob("*.svg")} == {p.name for p in files}, theme
        assert not list(directory.parent.glob("*.svg")), "no icon for both themes"


def drawings(name: str, theme: Theme) -> dict[int, Path]:
    """A command's drawings, or those of a tool of the Table Editor tab or
    of the Layout tab."""
    return (
        other_icon_files(name, theme)
        or table_icon_files(name, theme)
        or viewport_icon_files(name, theme)
    )


@pytest.mark.parametrize("tool", tool_labels())
def test_the_table_tools_have_theirs(qtbot: QtBot, tool: str) -> None:
    for theme in THEMES:
        files = table_icon_files(tool, theme)
        assert sorted(files) == [16, 32] and all(p.is_file() for p in files.values()), theme
        assert files[16].parent.parent.name == "icons_tables"
        assert files[16].parent.name == ("dark-themes" if theme == "dark" else "clear-themes")
        assert not table_icon(tool, theme).pixmap(16, 16).isNull()
        shown = {p.name for t in tool_labels() for p in table_icon_files(t, theme).values()}
        assert {p.name for p in files[16].parent.glob("*.svg")} == shown
    assert table_icon_files("LINE", "dark") == {} and table_icon("LINE", "dark").isNull()


#: The letters of a text's format; the colors' tools, whose accent is the bar
#: of the color; every border, all of them shown, and none, all faded; the sum.
OF_ONE_COLOR = {
    *("table:bold", "table:italic", "table:text_color", "table:fill", "table:design_color"),
    *("table:borders_all", "table:borders_none"),
    *("table:autosum", "table:sum", "table:average", "table:count"),
    *("table:max", "table:min"),
}


@pytest.mark.parametrize("command", [*OTHER_COMMANDS, *tool_labels(), *VIEWPORT_TOOLS])
def test_they_follow_the_house_style(command: str) -> None:
    """The theme's strokes for what is there (faded for what goes), orange
    for what the command makes or works on and the points it asks for; the
    light drawings differ from the dark ones in color only."""
    for theme in THEMES:
        for size, path in drawings(command, theme).items():
            root = ET.parse(path).getroot()
            assert root.get("viewBox") == "0 0 24 24", path.name
            assert root.get("width") == root.get("height") == str(size), path.name
            assert root.get("fill") == "none", path.name
            assert root.get("stroke-linecap") == root.get("stroke-linejoin") == "round"
            width, radius = METRICS[size]
            accents = strokes = 0
            for element in root:
                tag = element.tag.rsplit("}", 1)[-1]
                if tag == "circle":  # a pick point
                    assert element.get("fill") == ACCENT, path.name
                    assert float(element.get("r", "0")) == radius, path.name
                    accents += 1
                    continue
                assert tag == "g", f"{path.name}: strokes sit on groups"
                assert float(element.get("stroke-width", "0")) == width, path.name
                assert element.get("stroke-opacity") in (None, "0.45"), path.name
                stroke = element.get("stroke")
                assert stroke in (ACCENT, STROKE[theme]), path.name
                assert stroke == STROKE[theme] or element.get("stroke-opacity") is None
                accents += stroke == ACCENT
                strokes += stroke == STROKE[theme]
            if command not in OF_ONE_COLOR:
                assert accents and strokes, f"{path.name}: what is there and what it does"
            text = path.read_text(encoding="utf-8")
            assert "<image" not in text and "<style" not in text and "inkscape" not in text
    for size in (16, 32):
        dark = drawings(command, "dark")[size].read_text(encoding="utf-8")
        light = drawings(command, "light")[size].read_text(encoding="utf-8")
        assert dark.replace(STROKE["dark"], STROKE["light"]) == light, (command, size)


def test_the_ribbon_shows_them(qtbot: QtBot) -> None:
    """Every ribbon button now has artwork, in every tab, the contextual
    block editor's included; the Manage tab's Configuration (CUI, ADR
    0055) shows the icon the tab order had."""
    window = MainWindow(ui=QuietUi())
    qtbot.addWidget(window)
    ribbons = window.findChildren(Ribbon)
    assert ribbons
    for ribbon in ribbons:
        for group in ribbon.groups:
            for button in group.buttons:
                assert not button.icon().isNull(), button.objectName()
                style = button.toolButtonStyle()
                assert style != Qt.ToolButtonStyle.ToolButtonTextOnly, button.objectName()
            for action in group.actions_shown():
                assert not action.icon().isNull(), action.text()
    groups = {g.group.name: g for g in ribbon_groups(window)}
    settings = groups["interface"].buttons[0]
    assert isinstance(settings, QToolButton)
    assert settings.defaultAction() is window.command_actions["CUI"]


def test_a_command_still_without_artwork_shows_its_name_alone(qtbot: QtBot) -> None:
    """Every ribbon button has artwork now; one a discipline adds without
    any still shows its name, never a placeholder (ADR 0049 D2)."""
    assert command_icon("GRIP", "dark").isNull()
    grip = QAction("Grip")
    group = RibbonGroup("g", lambda: "G", ("GRIP",))
    discipline = Discipline("d", lambda: "D", (RibbonTab("t", lambda: "T", (group,)),))
    ribbon = Ribbon(discipline, {"GRIP": grip})
    qtbot.addWidget(ribbon)
    (button,) = ribbon.groups[0].buttons
    assert button.toolButtonStyle() == Qt.ToolButtonStyle.ToolButtonTextOnly


@pytest.mark.parametrize(
    "command",
    [
        "CLOSE",
        "OPTIONS",
        "DSETTINGS",
        "UNITS",
        "SCALELISTEDIT",
        "OBJECTSCALE",
        "LINETYPE",
        "RENAME",
        "PURGE",
        "DISTANCE",
        "IDPOINT",
        "CUI",
    ],
)
def test_the_menus_show_them(qtbot: QtBot, command: str) -> None:
    window = MainWindow(ui=QuietUi())
    qtbot.addWidget(window)
    action = window.command_actions[command]
    assert not action.icon().isNull()
    menus = window.menuBar().findChildren(QMenu)
    assert any(action in menu.actions() for menu in menus), "in a menu"


def test_interface_settings_commands_have_drawings_of_their_own() -> None:
    """CUI, ALIASEDIT and TOOLBAR borrowed Ribbon Tab Order's and Rename's
    drawings until their own (maintainer, 2026-12-14): each is now its
    own, unlike any other command's."""
    for theme in THEMES:
        own = {
            c: other_icon_files(c, theme)[32].read_text(encoding="utf-8") for c in OTHER_COMMANDS
        }
        for command in ("CUI", "ALIASEDIT", "TOOLBAR"):
            same = [c for c, text in own.items() if text == own[command] and c != command]
            assert not same, (command, same)


def test_a_theme_change_redraws_them_in_its_colors(qtbot: QtBot) -> None:
    window = MainWindow(ui=QuietUi())
    qtbot.addWidget(window)
    action = window.command_actions["BOX"]
    for theme in THEMES:
        window.change_theme(theme)
        expected = command_icon("BOX", theme).pixmap(16, 16).toImage()
        assert action.icon().pixmap(16, 16).toImage() == expected, theme
