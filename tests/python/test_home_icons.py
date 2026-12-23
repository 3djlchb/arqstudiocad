"""The Home tab's Text, Layers, Block and Properties icons (maintainer,
2026-12-07, the mockup's dashed buttons; Text in option A): drawn at Open
CAD Studio's 16 and 32 px in both themes, in the house style, each in its
ribbon group's folder, and shown by the ribbon."""

import xml.etree.ElementTree as ET

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QToolButton
from pytestqt.qtbot import QtBot
from ribbon_groups import ribbon_groups
from test_other_icons import OTHER_COMMANDS
from ui_fakes import QuietUi

from arqstudiocad.ui.command_icons import (
    command_icon,
    control_icon_files,
    draw_icon_files,
    home_icon_files,
    modify_icon_files,
    other_icon_files,
)
from arqstudiocad.ui.main_window import MainWindow
from arqstudiocad.ui.theme import THEMES
from arqstudiocad.workspaces import TEXT_CONTROLS

#: Each command and its ribbon group's folder.
HOME_COMMANDS = {
    "MTEXT": "icons_annotate",
    "TEXT": "icons_annotate",
    "DIMLINEAR": "icons_annotate",
    "DIMALIGNED": "icons_annotate",
    # Drawn before their commands (ADR 0061 D6).
    "DIM": "icons_annotate",
    "DIMANGULAR": "icons_annotate",
    "DIMRADIUS": "icons_annotate",
    "DIMDIAMETER": "icons_annotate",
    "DIMJOGGED": "icons_annotate",
    "DIMARC": "icons_annotate",
    "DIMORDINATE": "icons_annotate",
    "DIMBASELINE": "icons_annotate",
    "DIMCONTINUE": "icons_annotate",
    # The Associative switch's (ADR 0067 D4).
    "DIMASSOC": "icons_annotate",
    # The Tables group's (ADR 0069 D3).
    "TABLE": "icons_annotate",
    "LAYER": "icons_layers",
    # The layer tools (ADR 0060 D3).
    "LAYOFF": "icons_layers",
    "LAYISO": "icons_layers",
    "LAYUNISO": "icons_layers",
    "LAYFRZ": "icons_layers",
    "LAYLCK": "icons_layers",
    "LAYULK": "icons_layers",
    "LAYMCUR": "icons_layers",
    "LAYMCH": "icons_layers",
    "LAYCUR": "icons_layers",
    "LAYON": "icons_layers",
    "LAYTHW": "icons_layers",
    "INSERT": "icons_block",
    "BLOCK": "icons_block",
    "BEDIT": "icons_block",
    "MATCHPROP": "icons_properties",
}
STROKE = {"dark": "#D4D7DC", "light": "#3D434B"}
ACCENT = "#FF8A1F"
#: Stroke width and pick point radius by size.
METRICS = {16: (2.25, 2.5), 32: (1.5, 2.0)}


@pytest.mark.parametrize("command", HOME_COMMANDS)
def test_each_has_16_and_32_px_artwork_in_both_themes_in_its_group_s_folder(
    qtbot: QtBot, command: str
) -> None:
    # qtbot: drawing a pixmap needs the application.
    for theme in THEMES:
        files = home_icon_files(command, theme)
        assert sorted(files) == [16, 32], theme
        assert all(p.is_file() for p in files.values()), theme
        assert files[16].parent.parent.name == HOME_COMMANDS[command], command
        assert files[16].parent.name == ("dark-themes" if theme == "dark" else "clear-themes")
        assert draw_icon_files(command, theme) == modify_icon_files(command, theme) == {}
        pixmap = command_icon(command, theme).pixmap(32, 32)
        assert not pixmap.isNull() and pixmap.width() == 32, theme
    assert home_icon_files("LINE", "dark") == {} and home_icon_files("PURGE", "dark") == {}


@pytest.mark.parametrize("folder", ["icons_annotate", "icons_block", "icons_properties"])
def test_the_new_folders_hold_only_these_drawings(folder: str) -> None:
    for theme in THEMES:
        files = [
            p
            for c, f in HOME_COMMANDS.items()
            if f == folder
            for p in home_icon_files(c, theme).values()
        ]
        # The block editor's own, drawn later (test_other_icons.py).
        files += [
            p
            for c, f in OTHER_COMMANDS.items()
            if f == folder
            for p in other_icon_files(c, theme).values()
        ]
        if folder == "icons_annotate":
            # Beside the Text group's controls (ADR 0061 D7).
            files += [control_icon_files(name, theme)[16] for name in TEXT_CONTROLS]
        directory = files[0].parent
        assert {p.name for p in directory.glob("*.svg")} == {p.name for p in files}, theme


@pytest.mark.parametrize("command", HOME_COMMANDS)
def test_they_follow_the_house_style(command: str) -> None:
    """The theme's strokes for what is there, orange for what the command
    makes or works on and the points it asks for; the light drawings differ
    from the dark ones in color only."""
    for theme in THEMES:
        for size, path in home_icon_files(command, theme).items():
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
                stroke = element.get("stroke")
                assert stroke in (ACCENT, STROKE[theme]), path.name
                accents += stroke == ACCENT
                strokes += stroke == STROKE[theme]
            assert accents and strokes, f"{path.name}: what is there and what it does"
            text = path.read_text(encoding="utf-8")
            assert "<image" not in text and "<style" not in text and "inkscape" not in text
    for size in (16, 32):
        dark = home_icon_files(command, "dark")[size].read_text(encoding="utf-8")
        light = home_icon_files(command, "light")[size].read_text(encoding="utf-8")
        assert dark.replace(STROKE["dark"], STROKE["light"]) == light, (command, size)


def test_the_ribbon_shows_them(qtbot: QtBot) -> None:
    window = MainWindow(ui=QuietUi())
    qtbot.addWidget(window)
    groups = {g.group.name: g for g in ribbon_groups(window)}

    def button(group: str, name: str) -> QToolButton:
        found = groups[group]
        return found.buttons[found.group.commands.index(name)]

    shown = {
        ("home_text", "MTEXT"): "MTEXT",  # until Single Line Text is picked
        ("layers", "LAYER"): "LAYER",
        ("home_block", "INSERT"): "INSERT",
        ("home_block", "BLOCK"): "BLOCK",
        ("home_block", "BEDIT"): "BEDIT",
        ("properties", "MATCHPROP"): "MATCHPROP",
    }
    for (group, name), command in shown.items():
        widget = button(group, name)
        assert not widget.icon().isNull(), name
        assert widget.toolButtonStyle() != Qt.ToolButtonStyle.ToolButtonTextOnly, name
        action = window.command_actions[command]
        assert widget.icon().cacheKey() == action.icon().cacheKey(), name
    assert not window.command_actions["TEXT"].icon().isNull(), "in the Text drop-down"
