"""The viewport controls (ADR 0050 delivery 4): AutoCAD's ``[-][Top ·
Parallel][2D Wireframe]`` top left over model space, each opening its menu
-- what shows over model space and Reset View, the preset views and the
projection, the visual styles -- with what is not built yet disabled and
marked "Coming later"; VPCONTROL and UCSICON, the user's settings to show or
hide the controls and the world axes, kept and shown in the View menu."""

import dataclasses
from pathlib import Path
from typing import Any

import pytest
from PySide6.QtCore import QPoint, QPointF, QSettings, Qt
from PySide6.QtGui import QFont, QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMenu
from pytestqt.qtbot import QtBot
from test_trim import Harness
from ui_fakes import QuietUi

import arqstudiocad.ui.viewport as viewport_module
import arqstudiocad.ui.viewport_menus as viewport_menus
from arqstudiocad.commands.views import BUILT_STYLES, VISUAL_STYLES
from arqstudiocad.core import CadApplication
from arqstudiocad.events import NavigationDisplayChanged
from arqstudiocad.i18n import SOURCE_LANGUAGE, set_language
from arqstudiocad.ui.main_window import (
    VIEWPORT_CONTROLS_SETTING,
    WORLD_AXES_SETTING,
    MainWindow,
)
from arqstudiocad.ui.overlay import Picture
from arqstudiocad.ui.view_cube import (
    BRACKET_DARK,
    BRACKET_LIGHT,
    BRACKETS_AT,
    MENUS,
    Hit,
    State,
    controls,
    hit,
)
from arqstudiocad.ui.viewport import Viewport
from arqstudiocad.ui.viewport_menus import ViewPanel, bracket_words, style_menu

TOP_AXES = ((1.0, 0.0), (0.0, -1.0), (0.0, 0.0))
WIDTH = 800
NONE = Qt.KeyboardModifier.NoModifier
WORDS = bracket_words("top", "2dwireframe")


def state(**changes: Any) -> State:
    base = State(
        width=WIDTH,
        axes=TOP_AXES,
        view="top",
        theme="dark",
        ratio=1.0,
        background=(33, 40, 48),
        cube=False,
        bar=False,
        brackets=WORDS,
    )
    return dataclasses.replace(base, **changes)


def ink(image: QImage) -> tuple[int, int, int]:
    """The color of the most opaque pixel of ``image``: its text's."""
    best = max(
        (image.pixelColor(x, y) for x in range(image.width()) for y in range(image.height())),
        key=lambda c: c.alpha(),
    )
    return best.red(), best.green(), best.blue()


def menu_hits(drawn: Any) -> list[Hit]:
    return [h for h in drawn.hits if h.target[0] == "menu"]


def test_the_words_are_autocads() -> None:
    assert WORDS == ("[-]", "[Top · Parallel]", "[2D Wireframe]")
    assert bracket_words("swiso", "wireframe")[1:] == ("[SW Isometric · Parallel]", "[Wireframe]")
    set_language("es")
    try:
        assert bracket_words("top", "2dwireframe") == (
            "[-]",
            "[Superior · Paralela]",
            "[Estructura alámbrica 2D]",
        )
    finally:
        set_language(SOURCE_LANGUAGE)


def test_three_brackets_top_left_each_its_menu(qtbot: QtBot) -> None:
    drawn = controls(state(), QFont())
    pictures = [i for i in drawn.items if isinstance(i, Picture)]
    assert len(pictures) == 3, "one text each"
    hits = menu_hits(drawn)
    # The layouts' bracket only shows with several tiled viewports' words.
    assert [h.target for h in hits] == [("menu", m) for m in reversed(MENUS[:3])], "front first"
    boxes = [h.polygon for h in reversed(hits)]
    lefts = [min(x for x, _ in b) for b in boxes]
    rights = [max(x for x, _ in b) for b in boxes]
    assert lefts[0] == BRACKETS_AT[0] and min(y for _, y in boxes[0]) == BRACKETS_AT[1]
    assert all(r < left for r, left in zip(rights, lefts[1:], strict=False)), "side by side"
    assert rights[2] - lefts[2] > rights[0] - lefts[0], "each as wide as its words"
    x, y = BRACKETS_AT
    found = hit(drawn.hits, (lefts[1] + 3, y + 5))
    assert found is not None and found.target == ("menu", "view")
    assert hit(drawn.hits, (x + 3, y + 60)) is None, "below them, the drawing"
    assert menu_hits(controls(state(brackets=()), QFont())) == [], "hidden: none"


def test_the_open_or_hovered_bracket_is_lit_and_light_backgrounds_get_dark_words(
    qtbot: QtBot,
) -> None:
    def colors(**changes: Any) -> list[tuple[int, int, int]]:
        drawn = controls(state(**changes), QFont())
        return [ink(i.image) for i in drawn.items if isinstance(i, Picture)]

    normal, lit = (c[:3] for c in BRACKET_DARK)
    assert colors() == [normal] * 3
    assert colors(menu="view") == [normal, lit, normal], "its menu open"
    assert colors(hover=("menu", "style")) == [normal, normal, lit], "the cursor on it"
    dark_normal = BRACKET_LIGHT[0][:3]
    assert colors(background=(255, 255, 255)) == [dark_normal] * 3


# In the viewport


def shown(qtbot: QtBot) -> Viewport:
    document = CadApplication().create_document("controls")
    document.add_line((0, 0), (100, 50))
    viewport = Viewport(document)
    qtbot.addWidget(viewport)
    viewport.resize(WIDTH, 500)
    viewport.show()
    qtbot.waitExposed(viewport)
    return viewport


def bracket(viewport: Viewport, menu: str) -> Hit:
    (found,) = [h for h in viewport._navigation().hits if h.target == ("menu", menu)]
    return found


def middle(found: Hit) -> QPoint:
    xs = [x for x, _ in found.polygon]
    ys = [y for _, y in found.polygon]
    return QPointF(sum(xs) / 4, sum(ys) / 4).toPoint()


def test_a_click_on_a_bracket_asks_for_its_menu_under_it(qtbot: QtBot) -> None:
    viewport = shown(qtbot)
    asked: list[object] = []
    viewport.select_requested.connect(asked.append)
    viewport.point_picked.connect(asked.append)
    menus: list[tuple[str, QPoint]] = []
    viewport.menu_requested.connect(lambda name, at: menus.append((name, at)))
    style = bracket(viewport, "style")
    QTest.mouseClick(viewport, Qt.MouseButton.LeftButton, NONE, middle(style))
    left = min(x for x, _ in style.polygon)
    bottom = max(y for _, y in style.polygon)
    assert menus == [("style", viewport.mapToGlobal(QPointF(left, bottom).toPoint()))]
    viewport.ask_point(None)
    QTest.mouseClick(viewport, Qt.MouseButton.LeftButton, NONE, middle(bracket(viewport, "view")))
    assert [m for m, _ in menus] == ["style", "view"]
    assert asked == [], "neither a selection nor a picked point"
    QTest.mouseMove(viewport, middle(bracket(viewport, "controls")))
    assert viewport.cursor().shape() == Qt.CursorShape.ArrowCursor


def test_the_brackets_follow_the_view_and_the_style(
    qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    viewport = shown(qtbot)
    assert viewport._navigation().items, "drawn"
    viewport.set_view("front")
    viewport.set_visual_style("wireframe")
    viewport._navigation()
    assert viewport._controls is not None
    # The current viewport's controls end in the layouts' bracket (ADR 0052).
    assert viewport._controls[0].brackets == (*bracket_words("front", "wireframe"), "")
    # A style added before it is drawn is refused.
    monkeypatch.setattr(viewport_module, "BUILT_STYLES", ("2dwireframe", "wireframe"))
    with pytest.raises(ValueError, match="not built"):
        viewport.set_visual_style("xray")
    assert viewport.visual_style == "wireframe", "unchanged"
    monkeypatch.undo()
    viewport.show_navigation(False, False, False)
    assert viewport._navigation().items == [] and viewport._navigation().hits == []
    assert viewport.control_at(QPointF(*BRACKETS_AT) + QPointF(4, 4)) is None


def test_shaded_draws_the_view_shaded_and_is_kept(qtbot: QtBot) -> None:
    viewport = shown(qtbot)
    assert not viewport.view.shaded, "2D wireframe at first"
    viewport.set_visual_style("shaded")
    assert viewport.view.shaded and viewport.visual_style == "shaded"
    kept = viewport.document.visual_style_of(viewport._kept_viewport())
    assert kept == "shaded", "kept in the drawing"
    viewport.set_view("swiso")
    assert viewport.view.shaded, "turning keeps it"
    viewport.set_visual_style("wireframe")
    assert not viewport.view.shaded


def test_each_shaded_style_is_drawn_and_kept(qtbot: QtBot) -> None:
    viewport = shown(qtbot)
    assert viewport.view.visual_style == "wireframe", "2D wireframe at first"
    for style in ("shaded", "shadededges", "xray", "hidden"):
        viewport.set_visual_style(style)
        assert viewport.view.shaded and viewport.view.visual_style == style
        assert viewport.visual_style == style and viewport.shaded
        kept_id = viewport._kept_viewport()
        assert kept_id is not None
        # X-Ray has no render mode of its own, and a new drawing no X-Ray
        # VISUALSTYLE object: it is kept, and read back, as Shaded (ADR
        # 0057, delivery 4's known limit).
        kept = "shaded" if style == "xray" else style
        assert viewport.document.visual_style_of(kept_id) == kept, "kept in the drawing"
    viewport.set_view("swiso")
    assert viewport.view.visual_style == "hidden", "turning keeps it"
    viewport.view.rebuild()
    assert viewport.view.visual_style == "hidden", "a rebuild keeps it"
    # Another viewport of the same drawing reads it as it was kept.
    again = Viewport(viewport.document)
    qtbot.addWidget(again)
    assert again.visual_style == "hidden" and again.view.visual_style == "hidden"
    viewport.set_visual_style("2dwireframe")
    assert not viewport.view.shaded and viewport.view.visual_style == "wireframe"
    with pytest.raises(ValueError, match="no visual style"):
        viewport.view.visual_style = "realistic"


def test_hidden_world_axes_are_not_drawn(qtbot: QtBot) -> None:
    viewport = shown(qtbot)
    viewport.show_navigation(False, False, False, True)
    assert viewport.overlay().items, "the axes at the origin"
    viewport.show_navigation(False, False, False, False)
    assert viewport.overlay().items == []
    assert viewport.navigation_shown == (False,) * 4


# The menus


def test_the_view_panel_sets_a_view_and_perspective_waits(qtbot: QtBot) -> None:
    panel = ViewPanel("swiso")
    qtbot.addWidget(panel)
    assert len(panel.buttons) == 10
    assert [v for v, b in panel.buttons.items() if b.isChecked()] == ["swiso"]
    chosen: list[str] = []
    panel.view_chosen.connect(chosen.append)
    panel.buttons["left"].click()
    assert chosen == ["left"]
    assert panel.parallel.isChecked() and panel.parallel.isEnabled()
    assert not panel.perspective.isEnabled() and panel.perspective.toolTip() == "Coming later"


def test_the_styles_not_built_yet_are_disabled_and_coming_later(
    qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    chosen: list[str] = []
    parent = QMenu()
    qtbot.addWidget(parent)
    # Every style is drawn since ADR 0057 delivery 4.
    assert list(BUILT_STYLES) == list(VISUAL_STYLES)
    # One added before it is drawn shows disabled, "Coming later".
    monkeypatch.setattr(viewport_menus, "BUILT_STYLES", VISUAL_STYLES[:-1])
    waiting = style_menu(parent, "2dwireframe", chosen.append).actions()
    assert [a.data() for a in waiting if not a.isEnabled()] == [VISUAL_STYLES[-1]]
    assert all(a.text().endswith("\tComing later") for a in waiting if not a.isEnabled())
    monkeypatch.undo()
    menu = style_menu(parent, "2dwireframe", chosen.append)
    actions = menu.actions()
    assert [a.data() for a in actions] == list(VISUAL_STYLES)
    assert all(a.isEnabled() and "\t" not in a.text() for a in actions)
    assert [a.data() for a in actions if a.isChecked()] == ["2dwireframe"]
    assert [a.data() for a in actions if a.font().bold()] == ["2dwireframe"]
    assert not any(a.icon().isNull() for a in actions), "each with its picture"
    actions[1].trigger()
    assert chosen == ["wireframe"]


@pytest.fixture
def settings(tmp_path: Path) -> QSettings:
    return QSettings(str(tmp_path / "w.ini"), QSettings.Format.IniFormat)


def window_with(qtbot: QtBot, settings: QSettings) -> MainWindow:
    # Quiet: a view changed modifies the drawing, and closing asks.
    w = MainWindow(settings, ui=QuietUi())
    qtbot.addWidget(w)
    w.show()
    qtbot.waitExposed(w)
    return w


def open_menu(window: MainWindow, viewport: Viewport, name: str) -> QMenu:
    viewport.menu_requested.emit(name, viewport.mapToGlobal(QPoint(10, 30)))
    return window.viewport_menu


def test_the_window_opens_each_menu_its_bracket_lit_while_open(
    qtbot: QtBot, settings: QSettings
) -> None:
    window = window_with(qtbot, settings)
    viewport = window.viewports[window.session.new_document().id]
    panel = open_menu(window, viewport, "view")
    assert isinstance(panel, ViewPanel)
    viewport._navigation()
    assert viewport._controls is not None and viewport._controls[0].menu == "view", "lit"
    panel.buttons["front"].click()
    assert viewport.view_name == "front"
    qtbot.waitUntil(lambda: viewport._open_menu is None)
    styles = open_menu(window, viewport, "style")
    (wire,) = [a for a in styles.actions() if a.data() == "wireframe"]
    wire.trigger()
    styles.close()
    assert viewport.visual_style == "wireframe"
    QApplication.processEvents()


def test_the_controls_menu_shows_and_hides_and_resets_the_view(
    qtbot: QtBot, settings: QSettings
) -> None:
    window = window_with(qtbot, settings)
    viewport = window.viewports[window.session.new_document().id]
    viewport.set_view("front")
    menu = open_menu(window, viewport, "controls")
    by = {a.data(): a for a in menu.actions() if a.data()}
    assert list(by) == ["view_cube", "navigation_bar", "world_axes", "grid", "reset"]
    assert all(by[f].isChecked() for f in ("view_cube", "navigation_bar", "world_axes", "grid"))
    by["grid"].trigger()
    assert not viewport.document.grid_snap.grid, "the drawing's grid, off (02.18)"
    assert not window.grid_switch.action.isChecked(), "the status bar follows"
    by["world_axes"].trigger()
    assert not window.session.navigation_display.world_axes
    assert viewport.navigation_shown == (True, True, True, False)
    assert not window.display_actions["world_axes"].isChecked(), "the View menu follows"
    by["reset"].trigger()
    qtbot.waitUntil(lambda: not viewport.turning)
    assert viewport.view_name == "swiso", "Home: the SW isometric, all of it"
    menu.close()


def test_vpcontrol_and_ucsicon_set_the_users_settings() -> None:
    h = Harness()
    h.run("VPCONTROL")
    assert h.prompt().text == "Enter new value for VPCONTROL <1>:"
    h.run("2")
    assert "VPCONTROL is 0 (viewport controls hidden) or 1 (shown)." in h.messages()
    h.run("0")
    assert h.session.navigation_display == (True, True, False, True)
    h.run("VPCONTROL")
    assert h.prompt().text == "Enter new value for VPCONTROL <0>:", "off now"
    h.run("1", "UCSICON")
    assert h.prompt().text == "Enter an option [ON/OFF] <ON>:"
    h.run("OFF")
    assert h.session.navigation_display == (True, True, True, False)
    said = [e for e in h.events if isinstance(e, NavigationDisplayChanged)]
    assert said == [
        NavigationDisplayChanged(True, True, False, True),
        NavigationDisplayChanged(True, True, True, True),
        NavigationDisplayChanged(True, True, True, False),
    ], "once for each change"
    assert h.document.undo_history == [] and not h.document.is_modified, "no edit"


def test_the_settings_are_kept_and_in_the_view_menu(qtbot: QtBot, settings: QSettings) -> None:
    window = window_with(qtbot, settings)
    viewport = window.viewports[window.session.new_document().id]
    assert list(window.display_actions) == [
        "view_cube",
        "navigation_bar",
        "viewport_controls",
        "world_axes",
    ]
    assert [a.text() for a in window.display_actions.values()][2:] == [
        "Viewport &Controls",
        "&World Axes",
    ]
    window.display_actions["viewport_controls"].trigger()
    assert viewport.navigation_shown == (True, True, False, True)
    window.runner.execute("UCSICON")
    window.runner.execute("OFF")
    assert not window.display_actions["world_axes"].isChecked()
    settings.sync()
    again = window_with(qtbot, QSettings(settings.fileName(), QSettings.Format.IniFormat))
    assert again.session.navigation_display == (True, True, False, False), "kept"
    assert not again.display_actions["viewport_controls"].isChecked()
    settings.setValue(VIEWPORT_CONTROLS_SETTING, "maybe")
    settings.setValue(WORLD_AXES_SETTING, "maybe")
    settings.sync()
    third = window_with(qtbot, QSettings(settings.fileName(), QSettings.Format.IniFormat))
    assert third.session.navigation_display == (True,) * 4, "unknown: shown, as at first"
