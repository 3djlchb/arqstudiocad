"""The icons approved on 2026-12-14 that are not a command's own: the Circle
and Arc drop-downs' ways, -VIEW's ten preset views and File > Open Recent
(maintainer, reviewed on the canvas). Each way and view has its own
drawing, at 16 and 32 px in both themes, shown where it is offered."""

import xml.etree.ElementTree as ET

import pytest
from PySide6.QtGui import QIcon
from pytestqt.qtbot import QtBot
from ui_fakes import QuietUi

from arqstudiocad.commands.views import VIEWS
from arqstudiocad.ui.actions import VARIANTS
from arqstudiocad.ui.command_icons import (
    command_icon,
    draw_icon_files,
    other_icon_files,
    recent_files_icon,
    recent_files_icon_files,
    view_icon,
    view_icon_files,
)
from arqstudiocad.ui.main_window import MainWindow
from arqstudiocad.ui.theme import THEMES
from arqstudiocad.workspaces import command_of

STROKE = {"dark": "#D4D7DC", "light": "#3D434B"}
ACCENT = "#FF8A1F"
#: Stroke width by size, the house style's.
WIDTH = {16: 2.25, 32: 1.5}


def _image(icon: QIcon) -> object:
    return icon.pixmap(32, 32).toImage()


@pytest.mark.parametrize("variant", VARIANTS)
def test_each_way_has_its_own_drawing_unlike_its_command(qtbot: QtBot, variant: str) -> None:
    for theme in THEMES:
        files = draw_icon_files(variant, theme) or other_icon_files(variant, theme)
        assert sorted(files) == [16, 32] and all(p.is_file() for p in files.values()), theme
        own = command_icon(variant, theme)
        assert not own.isNull(), theme
        assert _image(own) != _image(command_icon(command_of(variant), theme)), "its own"


def test_the_drop_downs_show_each_way_s_own_icon(qtbot: QtBot) -> None:
    window = MainWindow(ui=QuietUi())
    qtbot.addWidget(window)
    for theme in THEMES:
        window.change_theme(theme)
        for variant in VARIANTS:
            shown = window.command_actions[variant].icon()
            assert _image(shown) == _image(command_icon(variant, theme)), (variant, theme)


@pytest.mark.parametrize("view", VIEWS)
def test_each_view_has_16_and_32_px_artwork_in_both_themes(qtbot: QtBot, view: str) -> None:
    for theme in THEMES:
        files = view_icon_files(view, theme)
        assert sorted(files) == [16, 32] and all(p.is_file() for p in files.values()), theme
        assert files[16].parent.parent.name == "icons_view"
        assert not view_icon(view, theme).isNull()
    assert view_icon_files("plan", "dark") == {}


def test_every_view_looks_different() -> None:
    drawings = {view_icon_files(v, "dark")[16].read_text(encoding="utf-8") for v in VIEWS}
    assert len(drawings) == len(VIEWS)


def _house_style(path: object, size: int, theme: str, fills: bool) -> None:
    """The house style; the views may add an orange translucent fill (the
    face seen) and dashed hidden edges, their recorded exception."""
    root = ET.parse(path).getroot()  # type: ignore[arg-type]
    assert root.get("viewBox") == "0 0 24 24"
    assert root.get("width") == root.get("height") == str(size)
    assert root.get("fill") == "none"
    accents = strokes = 0
    for element in root:
        tag = element.tag.rsplit("}", 1)[-1]
        if tag == "circle":
            assert element.get("fill") == ACCENT
            accents += 1
            continue
        assert tag == "g"
        if element.get("fill") is not None:
            assert fills and element.get("fill") == ACCENT
            assert element.get("fill-opacity") == "0.35" and element.get("stroke") is None
            accents += 1
            continue
        stroke = element.get("stroke")
        assert stroke in (ACCENT, STROKE[theme])
        if element.get("stroke-dasharray") is not None:
            assert fills and stroke == STROKE[theme], "dashed: hidden edges"
            continue
        assert float(element.get("stroke-width", "0")) == WIDTH[size]
        assert element.get("stroke-opacity") in (None, "0.45")
        accents += stroke == ACCENT
        strokes += stroke == STROKE[theme]
    assert accents and strokes, "what is there and what it shows"


@pytest.mark.parametrize("view", VIEWS)
def test_the_views_follow_the_house_style_but_for_fills_and_dashes(view: str) -> None:
    for theme in THEMES:
        for size, path in view_icon_files(view, theme).items():
            _house_style(path, size, theme, fills=True)
    for size in (16, 32):
        dark = view_icon_files(view, "dark")[size].read_text(encoding="utf-8")
        light = view_icon_files(view, "light")[size].read_text(encoding="utf-8")
        assert dark.replace(STROKE["dark"], STROKE["light"]) == light, size


def test_the_recent_files_drawing_follows_the_house_style() -> None:
    for theme in THEMES:
        files = recent_files_icon_files(theme)
        assert sorted(files) == [16, 32]
        for size, path in files.items():
            assert path.parent.parent.name == "icons_actions"
            _house_style(path, size, theme, fills=False)


def test_the_3d_views_menu_and_open_recent_follow_the_theme(qtbot: QtBot) -> None:
    window = MainWindow(ui=QuietUi())
    qtbot.addWidget(window)
    for theme in THEMES:
        window.change_theme(theme)
        for view in VIEWS:
            shown = window.command_actions.view_actions[view].icon()
            assert _image(shown) == _image(view_icon(view, theme)), (view, theme)
        shown = window.recent_menu.menuAction().icon()
        assert _image(shown) == _image(recent_files_icon(theme)), theme


def test_inquiry_offers_distance_and_id_point(qtbot: QtBot) -> None:
    """Tools > Inquiry in AutoCAD's order, each with its icon."""
    window = MainWindow(ui=QuietUi())
    qtbot.addWidget(window)
    names = [a.statusTip() for a in window._inquiry_menu.actions()]
    assert names == ["DISTANCE", "MASSPROP", "IDPOINT"]
    for name in names:
        assert not window.command_actions[name].icon().isNull(), name
