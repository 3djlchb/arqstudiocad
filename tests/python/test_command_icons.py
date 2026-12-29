"""Command and drafting icons at Open CAD Studio's sizes (maintainer,
2026-12-07): 16 and 32 px drawings, a ribbon of large and small buttons in
three rows, classic toolbars at 16 px, and ORTHO's icon in the status bar
where the theme has artwork for it."""

import re
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest
from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QAction, QIcon, QImage, QPainter
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QGridLayout, QToolBar, QToolButton
from pytestqt.qtbot import QtBot
from ribbon_groups import ribbon_groups
from ui_fakes import QuietUi

from arqstudiocad.paths import icons_dir
from arqstudiocad.ui.command_icons import (
    LARGE_ICON,
    SMALL_ICON,
    command_icon,
    drafting_icon,
    draw_icon_files,
)
from arqstudiocad.ui.main_window import MainWindow
from arqstudiocad.ui.ribbon import (
    LARGE_HEIGHT,
    ROW_HEIGHT,
    ROWS,
    Ribbon,
    RibbonGroupWidget,
    RibbonPage,
)
from arqstudiocad.ui.theme import THEMES, Theme
from arqstudiocad.workspaces import RibbonGroup

DRAW_COMMANDS = ["LINE", "PLINE", "RECTANG", "CIRCLE", "ARC", "ELLIPSE", "SPLINE", "POINT"]
#: Drawn as the Draw group's, though no buttons of its toolbar.
POINT_STYLE = "PTYPE"
MARKING = ("DIVIDE", "MEASURE")
#: In the same slide-out panel (ADR 0066 D4, D5).
PANEL = ("BOUNDARY", "REGION")


@pytest.mark.parametrize("command", [*DRAW_COMMANDS, POINT_STYLE, *MARKING, *PANEL])
def test_the_draw_commands_have_16_and_32_px_artwork_in_both_themes(
    qtbot: QtBot, command: str
) -> None:
    # qtbot: drawing a pixmap needs the application.
    assert (SMALL_ICON, LARGE_ICON) == (16, 32), "Open CAD Studio's sizes"
    for theme in THEMES:
        files = draw_icon_files(command, theme)
        assert sorted(files) == [16, 32], theme
        assert all(p.is_file() for p in files.values()), theme
        pixmap = command_icon(command, theme).pixmap(32, 32)
        assert not pixmap.isNull() and pixmap.width() == 32
    assert draw_icon_files("GRIP", "dark") == {} and command_icon("GRIP", "dark").isNull()


def test_only_the_16_and_32_px_drawings_are_left() -> None:
    """The 18, 24, 48 and 54 px drawings went with the one-row ribbon."""
    folder = draw_icon_files("LINE", "dark")[16].parent.parent
    sizes = {p.stem.rsplit("-", 1)[1] for p in folder.glob("*/*.svg")}
    assert sizes == {"16", "32"}


#: The house style of the draw icons (resources/icons/README.md): one 24-unit
#: drawing, its stroke and pick-point dots sized for each pixel size.
STROKE = {"dark": "#D4D7DC", "light": "#3D434B"}
METRICS = {16: (2.25, 2.5), 32: (1.5, 2.0)}


@pytest.mark.parametrize("command", [*DRAW_COMMANDS, POINT_STYLE, *MARKING, *PANEL])
def test_the_draw_icons_follow_the_house_style(command: str) -> None:
    for theme in THEMES:
        for size, path in draw_icon_files(command, theme).items():
            root = ET.parse(path).getroot()
            assert root.get("viewBox") == "0 0 24 24", path.name
            assert root.get("width") == root.get("height") == str(size), path.name
            shapes = [e for e in root if e.get("stroke")]
            filled = [e for e in root if e.get("fill") == "#FF8A1F"]
            dots = [e for e in filled if e.tag.endswith("circle")]
            assert shapes and dots, f"{path.name}: a drawing and its pick points"
            # A face, as REGION's and BOUNDARY's, is the house orange seen
            # through (ADR 0066 D4, D5).
            faces = [e for e in filled if e not in dots]
            assert all(0 < float(f.get("fill-opacity", "1")) < 1 for f in faces), path.name
            width, radius = METRICS[size]
            for shape in shapes:
                assert shape.get("stroke") == STROKE[theme], path.name
                assert float(shape.get("stroke-width", "0")) == width, path.name
            assert all(float(d.get("r", "0")) == radius for d in dots), path.name


#: The status bar's switches, each with its icon (maintainer, 2026-12-10:
#: proposal B of the canvas, the house's grey and orange).
SWITCHES = (
    "GRID",
    "SNAP",
    "OSNAP",
    "OTRACK",
    "POLAR",
    "ORTHO",
    "ISODRAFT",
    "DYN",
    "LWT",
    "TRANSPARENCY",
    "ANNOALL",
    "ANNOAUTO",
)


@pytest.mark.parametrize("switch", SWITCHES)
def test_the_drafting_switches_have_icons_in_both_themes(qtbot: QtBot, switch: str) -> None:
    # qtbot: drawing a pixmap needs the application.
    dark, light = drafting_icon(switch, "dark"), drafting_icon(switch, "light")
    assert not dark.isNull() and not light.isNull()
    assert dark.pixmap(18, 18).toImage() != light.pixmap(18, 18).toImage(), "each its colors"
    assert drafting_icon("DUCS", "dark").isNull(), "none for a switch without artwork"


def test_the_new_switch_icons_follow_the_house_style() -> None:
    """The theme's grey for what is there and the house orange for what the
    switch acts on, in every new drawing (the older ORTHO and OSNAP keep
    their single grey)."""
    names = ("grid", "snap", "isodraft", "object-tracking", "polar-tracking", "lineweight")
    for name in (*names, "transparency", "dynamic-input"):
        for theme, folder in (("dark", "dark-themes"), ("light", "clear-themes")):
            text = (icons_dir() / "icons_snaps" / folder / f"{name}-18.svg").read_text()
            colors = {c.upper() for c in re.findall(r"#[0-9a-fA-F]{6}\b", text)}
            assert colors == {STROKE[theme].upper(), "#FF8A1F"}, (name, theme)
            assert 'width="18" height="18" viewBox="0 0 24 24"' in text, name


@pytest.fixture
def window(qtbot: QtBot) -> MainWindow:
    w = MainWindow(ui=QuietUi())
    qtbot.addWidget(w)
    w.resize(1100, 700)
    w.show()
    qtbot.waitExposed(w)
    return w


def _position(group: RibbonGroupWidget, command: str) -> tuple[QToolButton, int, int, int]:
    """A command's button and its row, column and row span in its group."""
    button = group.buttons[group.group.commands.index(command)]
    grid = group.findChild(QGridLayout)
    assert grid is not None
    position: tuple[int, int, int, int] = grid.getItemPosition(grid.indexOf(button))  # type: ignore[assignment]
    row, column, row_span, _ = position
    return button, row, column, row_span


def test_the_draw_group_has_large_and_small_buttons_in_three_rows(window: MainWindow) -> None:
    """Open CAD Studio's Draw panel: Line, Polyline, Circle and Arc large,
    then Rectangle, Ellipse and Spline stacked in one column."""
    (draw,) = [g for g in ribbon_groups(window) if g.group.name == "draw"]
    assert (ROWS, ROW_HEIGHT, LARGE_HEIGHT) == (3, 22, 70)
    for column, command in enumerate(["LINE", "PLINE", "CIRCLE", "ARC"]):
        button, row, at, span = _position(draw, command)
        assert (row, at, span) == (0, column, ROWS), command
        assert button.iconSize() == QSize(LARGE_ICON, LARGE_ICON), command
        assert button.toolButtonStyle() == Qt.ToolButtonStyle.ToolButtonTextUnderIcon, command
        assert button.height() == LARGE_HEIGHT, command
    for row, command in enumerate(["RECTANG", "ELLIPSE", "SPLINE"]):
        button, at_row, at, span = _position(draw, command)
        assert (at_row, at, span) == (row, 4, 1), command
        assert button.iconSize() == QSize(SMALL_ICON, SMALL_ICON), command
        assert button.toolButtonStyle() == Qt.ToolButtonStyle.ToolButtonIconOnly, command
        assert button.height() == ROW_HEIGHT, command


def test_small_buttons_fill_columns_of_three_and_show_names_without_artwork(
    window: MainWindow,
) -> None:
    (modify,) = [g for g in ribbon_groups(window) if g.group.name == "modify"]
    assert not modify.group.large, "Open CAD Studio's Modify panel: small buttons only"
    for index, command in enumerate(modify.group.commands):
        button, row, column, span = _position(modify, command)
        assert (row, column, span) == (index % ROWS, index // ROWS, 1), command
        assert button.height() == ROW_HEIGHT, command
        if command in window.command_actions and window.command_actions[command].icon().isNull():
            assert button.toolButtonStyle() == Qt.ToolButtonStyle.ToolButtonTextOnly, command


def test_small_buttons_after_a_large_one_share_the_next_column(window: MainWindow) -> None:
    (block,) = [g for g in ribbon_groups(window) if g.group.name == "block"]
    assert block.group.commands[0] == "INSERT" and block.group.large == {"INSERT"}
    assert _position(block, "INSERT")[1:] == (0, 0, ROWS)
    assert _position(block, "BLOCK")[1:] == (0, 1, 1)
    assert _position(block, "BEDIT")[1:] == (1, 1, 1)


def test_a_large_button_after_small_ones_starts_its_own_column(qtbot: QtBot) -> None:
    actions = {name: QAction(name) for name in ("A", "B", "BIG", "C")}
    group = RibbonGroupWidget(
        RibbonGroup("test", lambda: "Test", ("A", "B", "BIG", "C"), large=frozenset({"BIG"})),
        actions,
    )
    qtbot.addWidget(group)
    assert _position(group, "A")[1:] == (0, 0, 1)
    assert _position(group, "B")[1:] == (1, 0, 1)
    assert _position(group, "BIG")[1:] == (0, 1, ROWS), "not under B"
    assert _position(group, "C")[1:] == (0, 2, 1)


def test_every_group_is_three_rows_high_at_most(window: MainWindow) -> None:
    """Compact, as Open CAD Studio's: no group taller than a large button
    and its title."""
    for group in ribbon_groups(window):
        grid = group.findChild(QGridLayout)
        assert grid is not None and grid.rowCount() <= ROWS, group.group.name
        assert grid.sizeHint().height() <= LARGE_HEIGHT, group.group.name


def test_the_switches_show_their_theme_s_icon_alone(window: MainWindow) -> None:
    bar = window.drafting_bar
    switches = [
        (window.grid_switch.action, window.grid_switch.button, "GRID", "GRID"),
        (window.snap_switch.action, window.snap_switch.button, "SNAP", "SNAP"),
        (bar.osnap_action, bar.osnap_button, "OSNAP", "OSNAP"),
        (bar.otrack_action, bar.otrack_button, "OTRACK", "OTRACK"),
        (bar.polar_action, bar.polar_button, "POLAR", "POLAR"),
        (bar.ortho_action, bar.ortho_button, "ORTHO", "ORTHO"),
        (window.isodraft_switch.action, window.isodraft_switch.button, "ISODRAFT", "ISODRAFT"),
        (window.dynamic_input_switch.action, window.dynamic_input_switch.button, "DYN", "DYN"),
        (window.lineweight_switch.action, window.lineweight_switch.button, "LWT", "LWT"),
        (
            window.transparency_switch.action,
            window.transparency_switch.button,
            "TRANSPARENCY",
            "TPY",
        ),
        (
            window.annotation_scale_button.all_action,
            window.annotation_scale_button.all_button,
            "ANNOALL",
            "ALL",
        ),
        (
            window.annotation_scale_button.auto_action,
            window.annotation_scale_button.auto_button,
            "ANNOAUTO",
            "AUTO",
        ),
    ]
    assert {name for _, _, name, _ in switches} == set(SWITCHES)
    assert window.theme == "dark"
    for action, button, name, text in switches:
        assert button.toolButtonStyle() == Qt.ToolButtonStyle.ToolButtonIconOnly, name
        assert not action.icon().isNull() and button.iconSize() == QSize(18, 18), name
        assert action.text().startswith(text) and action.toolTip(), (
            "the name stays for tooltips and screen readers"
        )
    dark = [action.icon().pixmap(18, 18).toImage() for action, *_ in switches]
    window.change_theme("light")
    for (action, button, name, _), was in zip(switches, dark, strict=True):
        assert button.toolButtonStyle() == Qt.ToolButtonStyle.ToolButtonIconOnly, name
        assert button.iconSize() == QSize(18, 18), name
        shown = action.icon().pixmap(18, 18).toImage()
        assert shown == drafting_icon(name, "light").pixmap(18, 18).toImage() != was, name
    window.change_theme("dark")
    for (action, button, name, _), was in zip(switches, dark, strict=True):
        assert button.toolButtonStyle() == Qt.ToolButtonStyle.ToolButtonIconOnly, name
        assert action.icon().pixmap(18, 18).toImage() == was, name


def test_a_ribbon_wider_than_the_window_scrolls_sideways(qtbot: QtBot, window: MainWindow) -> None:
    """A tab wider than the window scrolls, so the window can still be
    narrow (small screens)."""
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


def test_the_classic_draw_toolbar_shows_16_px_icons_in_both_themes(window: MainWindow) -> None:
    """The classic layout's toolbars share the ribbon's actions, so they show
    the same artwork, AutoCAD's small size, and follow the theme."""
    window.workspaces.show(None, "classic")
    (toolbar,) = [t for t in window.findChildren(QToolBar) if t.objectName() == "toolbar_cad_draw"]
    assert toolbar.isVisible()
    assert toolbar.iconSize() == QSize(SMALL_ICON, SMALL_ICON)
    for theme in ("light", "dark"):
        window.change_theme(theme)
        for command in DRAW_COMMANDS:
            button = toolbar.widgetForAction(window.command_actions[command])
            assert isinstance(button, QToolButton), command
            assert button.toolButtonStyle() == Qt.ToolButtonStyle.ToolButtonIconOnly, command
            assert button.iconSize() == QSize(SMALL_ICON, SMALL_ICON), command
            shown = button.icon().pixmap(SMALL_ICON, SMALL_ICON).toImage()
            drawn = QIcon(str(draw_icon_files(command, theme)[16])).pixmap(16, 16).toImage()
            assert shown == drawn, f"{theme} {command}: the theme's own 16 px drawing"


def _rendered(path: Path, side: int) -> QImage:
    image = QImage(side, side, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    QSvgRenderer(str(path)).render(painter, QRectF(0, 0, side, side))
    painter.end()
    return image


@pytest.mark.parametrize("theme", THEMES)
def test_each_size_draws_the_drawing_made_for_it(qtbot: QtBot, theme: Theme) -> None:
    """Not the last file scaled, as Qt's SVG engine does: the 16 px drawing
    below 24 px, the 32 px one from 24 px up (Open CAD Studio's
    ``LARGE_ART_MIN``), and a 2x screen the logical size's drawing."""
    files = draw_icon_files("RECTANG", theme)
    icon = command_icon("RECTANG", theme)
    for asked, drawing in ((12, 16), (16, 16), (18, 16), (23, 16), (24, 32), (32, 32), (54, 32)):
        shown = (
            icon.pixmap(QSize(asked, asked))
            .toImage()
            .convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)
        )
        assert shown == _rendered(files[drawing], asked), (asked, drawing)
    sharp = icon.pixmap(QSize(16, 16), 2.0)
    assert sharp.devicePixelRatio() == 2.0 and sharp.width() == 32
    assert sharp.toImage().convertToFormat(QImage.Format.Format_ARGB32_Premultiplied) == (
        _rendered(files[16], 32)
    ), "the 16 px drawing, twice as sharp"
    disabled = icon.pixmap(QSize(16, 16), QIcon.Mode.Disabled).toImage()
    assert not disabled.isNull() and disabled != icon.pixmap(QSize(16, 16)).toImage()
