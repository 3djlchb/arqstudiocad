"""The Modify group's icons (maintainer, 2026-12-07): drawn at Open CAD
Studio's 16 and 32 px in both themes, in the house style with three roles
(what is there, what the command makes or changes, what goes), shown by the
ribbon, the Modify menu and the classic Modify toolbar."""

import xml.etree.ElementTree as ET
from pathlib import Path

import pytest
from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QImage, QPainter
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QToolBar, QToolButton
from pytestqt.qtbot import QtBot
from ribbon_groups import ribbon_groups
from ui_fakes import QuietUi

from arqstudiocad.ui.command_icons import command_icon, draw_icon_files, modify_icon_files
from arqstudiocad.ui.main_window import MainWindow
from arqstudiocad.ui.theme import THEMES, Theme

MODIFY_COMMANDS = [
    "MOVE",
    "COPY",
    "STRETCH",
    "ROTATE",
    "SCALE",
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
    "ERASE",
    "EXPLODE",
]
STROKE = {"dark": "#D4D7DC", "light": "#3D434B"}
ACCENT = "#FF8A1F"
FAINT = "0.45"
#: Stroke width and pick point radius by size.
METRICS = {16: (2.25, 2.5), 32: (1.5, 2.0)}


@pytest.mark.parametrize("command", MODIFY_COMMANDS)
def test_the_modify_commands_have_16_and_32_px_artwork_in_both_themes(
    qtbot: QtBot, command: str
) -> None:
    # qtbot: drawing a pixmap needs the application.
    for theme in THEMES:
        files = modify_icon_files(command, theme)
        assert sorted(files) == [16, 32], theme
        assert all(p.is_file() for p in files.values()), theme
        assert files[16].parent.parent.name == "icons_modify", "the Modify group's folder"
        assert draw_icon_files(command, theme) == {}, "one folder per command"
        pixmap = command_icon(command, theme).pixmap(32, 32)
        assert not pixmap.isNull() and pixmap.width() == 32, theme
    assert modify_icon_files("LINE", "dark") == {} and modify_icon_files("PURGE", "dark") == {}


def test_the_modify_folder_holds_only_these_drawings() -> None:
    folder = modify_icon_files("MOVE", "dark")[16].parent.parent
    for theme_directory in ("dark-themes", "clear-themes"):
        names = {p.name for p in (folder / theme_directory).glob("*.svg")}
        expected = {p.name for c in MODIFY_COMMANDS for p in modify_icon_files(c, "dark").values()}
        assert names == expected, theme_directory


@pytest.mark.parametrize("command", MODIFY_COMMANDS)
def test_the_modify_icons_follow_the_house_style(command: str) -> None:
    """Theme strokes for what is there, faint ones for what goes, orange for
    what the command makes and the points it asks for."""
    for theme in THEMES:
        for size, path in modify_icon_files(command, theme).items():
            root = ET.parse(path).getroot()
            assert root.get("viewBox") == "0 0 24 24", path.name
            assert root.get("width") == root.get("height") == str(size), path.name
            assert root.get("fill") == "none", path.name
            assert root.get("stroke-linecap") == root.get("stroke-linejoin") == "round"
            width, radius = METRICS[size]
            accents = 0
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
                opacity = element.get("stroke-opacity")
                if stroke == ACCENT:
                    assert opacity is None, f"{path.name}: the accent is never faint"
                    accents += 1
                else:
                    assert stroke == STROKE[theme], path.name
                    assert opacity in (None, FAINT), path.name
            assert accents, f"{path.name}: shows what the command does"
            text = path.read_text(encoding="utf-8")
            assert "<image" not in text and "<style" not in text and "inkscape" not in text


@pytest.mark.parametrize("command", MODIFY_COMMANDS)
def test_both_themes_draw_the_same_shapes(command: str) -> None:
    """The light theme's drawings differ from the dark one's in color only."""
    for size in (16, 32):
        dark = modify_icon_files(command, "dark")[size].read_text(encoding="utf-8")
        light = modify_icon_files(command, "light")[size].read_text(encoding="utf-8")
        assert dark.replace(STROKE["dark"], STROKE["light"]) == light, (command, size)


@pytest.fixture
def window(qtbot: QtBot) -> MainWindow:
    w = MainWindow(ui=QuietUi())
    qtbot.addWidget(w)
    w.resize(1100, 700)
    w.show()
    qtbot.waitExposed(w)
    return w


def test_the_ribbon_and_the_modify_menu_show_the_icons(window: MainWindow) -> None:
    (modify,) = [g for g in ribbon_groups(window) if g.group.name == "modify"]
    assert modify.group.items() == set(MODIFY_COMMANDS)
    assert set(modify.actions_shown()) == {window.command_actions[c] for c in MODIFY_COMMANDS}
    for name, button in zip(modify.group.commands, modify.buttons, strict=True):
        if name in window.command_actions:
            assert button.defaultAction() is window.command_actions[name], name
        assert not button.icon().isNull(), name
        assert button.toolButtonStyle() != Qt.ToolButtonStyle.ToolButtonTextOnly, name
    for command in MODIFY_COMMANDS:
        assert not window.command_actions[command].icon().isNull(), command


def _rendered(path: Path, side: int) -> QImage:
    image = QImage(side, side, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    QSvgRenderer(str(path)).render(painter, QRectF(0, 0, side, side))
    painter.end()
    return image


def _ink(path: Path) -> list[float]:
    """How much of each pixel the 16 px drawing covers, whatever its color."""
    image = _rendered(path, 16)
    return [image.pixelColor(x, y).alphaF() for y in range(16) for x in range(16)]


@pytest.mark.parametrize("pair", [("BREAK", "JOIN"), ("MOVE", "COPY"), ("FILLET", "CHAMFER")])
def test_the_pairs_once_alike_are_told_apart_by_their_shape(
    qtbot: QtBot, pair: tuple[str, str]
) -> None:
    """Small icons show no name (ADR 0067 D4): at 16 px the two drawings
    share less than half of what they cover. The first ones shared 0.55,
    0.79 and 0.76."""
    for theme in THEMES:
        one, other = (_ink(modify_icon_files(command, theme)[16]) for command in pair)
        shared = sum(map(min, one, other)) / sum(map(max, one, other))
        assert 0 < shared < 0.45, f"{theme} {pair}: {shared:.2f}"


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_the_classic_modify_toolbar_shows_the_theme_s_drawings(
    window: MainWindow, theme: Theme
) -> None:
    window.workspaces.show(None, "classic")
    window.change_theme(theme)
    (toolbar,) = [
        t for t in window.findChildren(QToolBar) if t.objectName() == "toolbar_cad_modify"
    ]
    assert toolbar.isVisible()
    side = toolbar.iconSize().width()
    for command in MODIFY_COMMANDS:
        button = toolbar.widgetForAction(window.command_actions[command])
        assert isinstance(button, QToolButton), command
        assert button.toolButtonStyle() == Qt.ToolButtonStyle.ToolButtonIconOnly, command
        shown = (
            button.icon()
            .pixmap(side, side)
            .toImage()
            .convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)
        )
        drawn = [_rendered(p, side) for p in modify_icon_files(command, theme).values()]
        assert shown in drawn, f"{theme} {command}: one of the theme's own drawings"
