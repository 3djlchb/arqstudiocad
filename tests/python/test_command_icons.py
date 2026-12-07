"""Command and drafting icons (maintainer, 2026-10-25): the ribbon's draw
commands at 54 px, one button per row, and ORTHO's icon in the status bar
where the theme has artwork for it."""

import re
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest
from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QIcon, QImage, QPainter
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QGridLayout, QToolBar, QToolButton
from pytestqt.qtbot import QtBot
from ui_fakes import QuietUi

from arqstudiocad.ui.command_icons import (
    RIBBON_ICON,
    command_icon,
    drafting_icon,
    draw_icon_files,
)
from arqstudiocad.ui.main_window import MainWindow
from arqstudiocad.ui.ribbon import Ribbon, RibbonGroupWidget, RibbonPage
from arqstudiocad.ui.theme import THEMES, Theme

DRAW_COMMANDS = ["LINE", "PLINE", "RECTANG", "CIRCLE", "ARC", "ELLIPSE", "SPLINE"]


@pytest.mark.parametrize("command", DRAW_COMMANDS)
def test_the_draw_commands_have_artwork_at_every_size_in_both_themes(
    qtbot: QtBot, command: str
) -> None:
    # qtbot: drawing a pixmap needs the application.
    for theme in THEMES:
        files = draw_icon_files(command, theme)
        assert sorted(files) == [18, 24, 32, 48, 54], theme
        assert all(p.is_file() for p in files.values()), theme
        pixmap = command_icon(command, theme).pixmap(54, 54)
        assert not pixmap.isNull() and pixmap.width() == 54
    assert draw_icon_files("ERASE", "dark") == {} and command_icon("ERASE", "dark").isNull()


#: The house style of the draw icons (resources/icons/README.md): one 24-unit
#: drawing, its stroke and pick-point dots sized for each pixel size.
STROKE = {"dark": "#D4D7DC", "light": "#3D434B"}
METRICS = {18: (2.0, 2.5), 24: (2.0, 2.25), 32: (1.5, 2.0), 48: (1.25, 1.75), 54: (1.2, 1.7)}
NEW_DRAWINGS = ["RECTANG", "ELLIPSE", "SPLINE"]


@pytest.mark.parametrize("command", NEW_DRAWINGS)
def test_the_new_draw_icons_follow_the_house_style(command: str) -> None:
    for theme in THEMES:
        for size, path in draw_icon_files(command, theme).items():
            root = ET.parse(path).getroot()
            assert root.get("viewBox") == "0 0 24 24", path.name
            assert root.get("width") == root.get("height") == str(size), path.name
            shapes = [e for e in root if e.get("stroke")]
            dots = [e for e in root if e.get("fill") == "#FF8A1F"]
            assert shapes and dots, f"{path.name}: a drawing and its pick points"
            width, radius = METRICS[size]
            for shape in shapes:
                assert shape.get("stroke") == STROKE[theme], path.name
                assert float(shape.get("stroke-width", "0")) == width, path.name
            assert all(float(d.get("r", "0")) == radius for d in dots), path.name


def test_the_light_theme_draws_its_own_18_and_54_px_icons() -> None:
    """No longer scaled from 48 px: each size is drawn with its own stroke."""
    for command in DRAW_COMMANDS:
        for size in (18, 54):
            text = draw_icon_files(command, "light")[size].read_text()
            assert STROKE["light"] in text and STROKE["dark"] not in text, (command, size)
            widths = {float(w) for w in re.findall(r'stroke-width="([0-9.]+)"', text)}
            assert widths == {METRICS[size][0]}, (command, size)


@pytest.mark.parametrize("switch", ["ORTHO", "OSNAP"])
def test_the_drafting_switches_have_icons_in_the_dark_theme_only(switch: str) -> None:
    assert not drafting_icon(switch, "dark").isNull()
    assert drafting_icon(switch, "light").isNull()
    assert drafting_icon("POLAR", "dark").isNull(), "no artwork yet"


@pytest.fixture
def window(qtbot: QtBot) -> MainWindow:
    w = MainWindow(ui=QuietUi())
    qtbot.addWidget(w)
    w.resize(1100, 700)
    w.show()
    qtbot.waitExposed(w)
    return w


def test_the_ribbon_has_one_button_per_row_at_54_px(window: MainWindow) -> None:
    groups = window.findChildren(RibbonGroupWidget)
    assert groups
    for group in groups:
        grid = group.findChild(QGridLayout)
        assert grid is not None
        assert grid.rowCount() == 1, f"{group.group.name}: one row"
    (draw,) = [g for g in groups if "LINE" in g.group.commands]
    for command in DRAW_COMMANDS:
        button = draw.buttons[draw.group.commands.index(command)]
        assert button.iconSize() == QSize(RIBBON_ICON, RIBBON_ICON) == QSize(54, 54), command
        assert button.toolButtonStyle() == Qt.ToolButtonStyle.ToolButtonTextUnderIcon, command


def test_the_switches_show_their_icon_alone_and_their_name_without_artwork(
    window: MainWindow,
) -> None:
    bar = window.drafting_bar
    switches = [
        (bar.ortho_action, bar.ortho_button, "ORTHO", "Orthogonal mode (F8)"),
        (
            bar.osnap_action,
            bar.osnap_button,
            "OSNAP",
            "Object snaps (F3). Right-click to choose them.",
        ),
    ]
    assert window.theme == "dark"
    for action, button, name, tip in switches:
        assert button.toolButtonStyle() == Qt.ToolButtonStyle.ToolButtonIconOnly, name
        assert not action.icon().isNull() and button.iconSize() == QSize(18, 18)
        assert action.text() == name and action.toolTip() == tip, (
            "the name stays for tooltips and screen readers"
        )
    window.change_theme("light")
    for action, button, name, _ in switches:
        assert button.toolButtonStyle() == Qt.ToolButtonStyle.ToolButtonTextOnly, name
        assert action.icon().isNull()
    window.change_theme("dark")
    for _, button, name, _ in switches:
        assert button.toolButtonStyle() == Qt.ToolButtonStyle.ToolButtonIconOnly, name


def test_a_ribbon_wider_than_the_window_scrolls_sideways(qtbot: QtBot, window: MainWindow) -> None:
    """One button per row makes a tab wide: it scrolls, so the window can
    still be narrow (small screens)."""
    pages = window.findChildren(RibbonPage)
    widest = max(pages, key=lambda p: p.sizeHint().width())
    content = widest.widget()
    assert content is not None
    assert window.minimumSizeHint().width() < content.sizeHint().width(), "the window stays narrow"
    window.resize(window.minimumSizeHint().width(), 700)
    (ribbon,) = [r for r in window.findChildren(Ribbon) if r.indexOf(widest) >= 0]
    ribbon.setCurrentWidget(widest)
    qtbot.waitUntil(lambda: widest.horizontalScrollBar().isVisible())
    assert widest.height() >= content.sizeHint().height() + (
        widest.horizontalScrollBar().sizeHint().height()
    ), "room for the buttons and the scroll bar"


def test_the_classic_draw_toolbar_shows_the_draw_icons_in_both_themes(window: MainWindow) -> None:
    """The classic layout's toolbars share the ribbon's actions, so they show
    the same artwork, at the toolbar's size, and follow the theme."""
    window.workspaces.show(None, "classic")
    (toolbar,) = [t for t in window.findChildren(QToolBar) if t.objectName() == "toolbar_cad_draw"]
    assert toolbar.isVisible()
    side = toolbar.iconSize().width()
    for theme in ("light", "dark"):
        window.change_theme(theme)
        for command in DRAW_COMMANDS:
            button = toolbar.widgetForAction(window.command_actions[command])
            assert isinstance(button, QToolButton), command
            assert button.toolButtonStyle() == Qt.ToolButtonStyle.ToolButtonIconOnly, command
            shown = button.icon().pixmap(side, side).toImage()
            drawn = QIcon(str(draw_icon_files(command, theme)[24])).pixmap(side, side).toImage()
            assert shown == drawn, f"{theme} {command}: the theme's own drawing"


def _rendered(path: Path, side: int) -> QImage:
    image = QImage(side, side, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    QSvgRenderer(str(path)).render(painter, QRectF(0, 0, side, side))
    painter.end()
    return image


@pytest.mark.parametrize("theme", THEMES)
def test_each_size_draws_its_own_file(qtbot: QtBot, theme: Theme) -> None:
    """Not the last file scaled, as Qt's SVG engine does: the menus' 16 px
    take the 18 px drawing, a 2x screen the logical size's drawing."""
    files = draw_icon_files("RECTANG", theme)
    icon = command_icon("RECTANG", theme)
    for asked, drawing in ((16, 18), (18, 18), (24, 24), (32, 32), (40, 48), (54, 54), (64, 54)):
        shown = (
            icon.pixmap(QSize(asked, asked))
            .toImage()
            .convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)
        )
        assert shown == _rendered(files[drawing], asked), (asked, drawing)
    sharp = icon.pixmap(QSize(24, 24), 2.0)
    assert sharp.devicePixelRatio() == 2.0 and sharp.width() == 48
    assert sharp.toImage().convertToFormat(QImage.Format.Format_ARGB32_Premultiplied) == (
        _rendered(files[24], 48)
    ), "the 24 px drawing, twice as sharp"
    disabled = icon.pixmap(QSize(24, 24), QIcon.Mode.Disabled).toImage()
    assert not disabled.isNull() and disabled != icon.pixmap(QSize(24, 24)).toImage()
