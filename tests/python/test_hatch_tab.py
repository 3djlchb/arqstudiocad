"""The Hatch tab (ADR 0070 D4, delivery 4b): when it is there, what its
buttons and fields do to the hatch being made, the gallery, and that hatch
seen in the drawing before it is made."""

import math
from collections.abc import Iterator

import pytest
from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtGui import QColor, QImage, QKeyEvent, QMouseEvent, QWheelEvent
from PySide6.QtWidgets import QApplication, QToolButton, QWidget
from pytestqt.qtbot import QtBot
from test_workspaces import ribbon
from ui_fakes import QuietUi

from arqstudiocad.core import CadColor, CadDocument
from arqstudiocad.hatch_patterns import HatchPattern, PatternLine
from arqstudiocad.hatch_settings import GradientFill, SolidFill
from arqstudiocad.i18n import set_language
from arqstudiocad.pattern_drafts import PatternDraft
from arqstudiocad.ui import color_picker, hatch_tab
from arqstudiocad.ui.command_icons import hatch_icon, hatch_icon_files
from arqstudiocad.ui.hatch_fills import Fill
from arqstudiocad.ui.hatch_manager import HatchManager
from arqstudiocad.ui.hatch_preview import EDGE, ORIGIN
from arqstudiocad.ui.hatch_tab import (
    AngleField,
    ColorField,
    Gallery,
    GapField,
    LayerField,
    OriginField,
    PercentField,
    ScaleField,
)
from arqstudiocad.ui.hatch_tools import HatchTools, tool_labels
from arqstudiocad.ui.help_popup import Explained
from arqstudiocad.ui.main_window import MainWindow
from arqstudiocad.ui.overlay import Overlay, Picture, Stroke, rgba
from arqstudiocad.ui.theme import Theme
from arqstudiocad.ui.viewport import Viewport
from arqstudiocad.workspaces import CONTROL_PREFIX, HATCH_GALLERY, HATCHING, builtin_workspaces

#: The user's: symbols on paper, lines 3 apart; and a floor of real 300.
SYMBOL = HatchPattern(
    "RAYAS", "", (PatternLine(0.0, (0.0, 0.0), 0.0, 3.0),), comments=("%TYPE=DRAFTING",)
)
FLOOR = HatchPattern(
    "PISO", "", (PatternLine(0.0, (0.0, 0.0), 0.0, 300.0),), comments=("%TYPE=MODEL",)
)
#: In the room, in its column, in the hole of the column and in the yard.
ROOM, COLUMN, HOLE, YARD = (600.0, 600.0), (2000.0, 1150.0), (2000.0, 1500.0), (5000.0, 1000.0)


class Plan:
    """A window over a room of 4000 x 3000 with a column of 500 of radius,
    hollow, and a yard of 2800 x 3000 beside it."""

    def __init__(self, qtbot: QtBot) -> None:
        self.ui = QuietUi()
        self.window = window = MainWindow(ui=self.ui)
        self.ui.view_for = window.viewport_for
        self.ui.show_hatching = window.show_hatching  # type: ignore[method-assign]
        self.ui.own_hatch_patterns = window.own_hatch_patterns  # type: ignore[method-assign]
        window.own_hatch_patterns = lambda: [SYMBOL, FLOOR]  # type: ignore[method-assign]
        qtbot.addWidget(window)
        window.resize(2000, 900)  # the texts are wide where there are no fonts
        window.show()
        qtbot.waitExposed(window)
        self.document: CadDocument = window.session.new_document()
        self.run("RECTANG", "0,0", "4000,3000", "RECTANG", "4200,0", "7000,3000")
        self.run("CIRCLE", "2000,1500", "500", "CIRCLE", "2000,1500", "200")
        self.view: Viewport = window.viewports[self.document.id]
        self.view.show_navigation(cube=False, bar=False, controls=False, axes=False)
        self.view.zoom_extents()

    def run(self, *lines: str) -> None:
        for line in lines:
            self.window.runner.execute(line)

    def mouse(self, kind: QEvent.Type, at: tuple[float, float], held: Qt.MouseButton) -> None:
        place = self.view.screen_point(at)
        event = QMouseEvent(
            kind, place, self.view.mapToGlobal(place), held, held, Qt.KeyboardModifier.NoModifier
        )
        QApplication.sendEvent(self.view, event)

    def move(self, at: tuple[float, float]) -> None:
        self.mouse(QEvent.Type.MouseMove, at, Qt.MouseButton.NoButton)

    def click(self, at: tuple[float, float]) -> None:
        self.move(at)
        self.mouse(QEvent.Type.MouseButtonPress, at, Qt.MouseButton.LeftButton)
        self.mouse(QEvent.Type.MouseButtonRelease, at, Qt.MouseButton.LeftButton)

    @property
    def tools(self) -> HatchTools:
        return self.window.hatch_tools

    @property
    def making(self):  # type: ignore[no-untyped-def]
        making = self.tools.making
        assert making is not None
        return making

    @property
    def settings(self):  # type: ignore[no-untyped-def]
        return self.making.settings

    def press(self, tool: str) -> None:
        """The button of the ribbon that is ``hatch:tool``."""
        name = f"ribbon_button_hatch_{tool}"
        found = self.window.findChild(QToolButton, name)
        assert found is not None, name
        found.click()

    def pressed(self, *tools: str) -> list[bool]:
        return [self.tools.actions[f"hatch:{tool}"].isChecked() for tool in tools]

    def field[W: QWidget](self, kind: type[W], part: str = "") -> W:
        found = [w for w in self.window.findChildren(kind) if part in w.objectName()]
        assert found, (kind, part)
        return min(found, key=lambda w: len(w.objectName()))

    @property
    def gallery(self) -> Gallery:
        return self.field(Gallery)

    @property
    def tab(self) -> str:
        shown = ribbon(self.window)
        return shown.tabs[shown.currentIndex()].name

    def drawn(self) -> Overlay:
        return self.view.overlay()

    def picture(self) -> QImage | None:
        """The hatch still to be made, as it is seen."""
        first = self.drawn().items[0] if self.drawn().items else None
        return first.image if isinstance(first, Picture) else None

    def outlines(self) -> list[bool]:
        """Whether each outline of what is filled is dashed."""
        color = rgba(EDGE)
        return [s.dashed for s in self.drawn().items if isinstance(s, Stroke) and s.color == color]

    def hatches(self) -> list[int]:
        return [e.id for e in self.document.get_entities() if e.kind == "HATCH"]

    @property
    def said(self) -> str:
        return self.window.command_window.history.toPlainText().splitlines()[-1]


@pytest.fixture
def plan(qtbot: QtBot, previews_at_once: None) -> Iterator[Plan]:
    yield Plan(qtbot)


@pytest.fixture
def hatch(plan: Plan) -> Plan:
    plan.run("HATCH")
    return plan


def key(widget: QWidget, key: Qt.Key, text: str = "") -> None:
    event = QKeyEvent(QEvent.Type.KeyPress, key, Qt.KeyboardModifier.NoModifier, text)
    QApplication.sendEvent(widget, event)


def types(field: QWidget, text: str) -> None:
    """Types ``text`` in place of what the field has."""
    box = field.field.lineEdit()  # type: ignore[attr-defined]
    box.selectAll()
    for letter in text:
        box.insert(letter)
        box.textEdited.emit(box.text())


# The tab


def test_the_tab_is_there_while_a_hatch_is_made(plan: Plan) -> None:
    shown = ribbon(plan.window)
    shown.setCurrentIndex(2)
    assert plan.tab == "annotate"
    plan.run("HATCH")
    assert plan.tab == HATCHING and plan.pressed("points", "pattern", "normal") == [True] * 3
    plan.run("")
    assert plan.tab == "annotate" and plan.tools.making is None
    names = [tab.name for i, tab in enumerate(shown.tabs) if shown.isTabVisible(i)]
    assert HATCHING not in names
    plan.run("GRADIENT")
    assert plan.tab == HATCHING and plan.pressed("gradient", "pattern") == [True, False]
    plan.window.runner.cancel()
    assert plan.tab == "annotate" and plan.view.hatching is None


def test_the_prompts_alone_with_no_ribbon_and_for_the_command_line(plan: Plan) -> None:
    plan.run("-HATCH")
    assert plan.tab == "home" and plan.tools.making is None and plan.view.hatching is None
    plan.window.runner.cancel()
    plan.window.workspaces.show(None, "classic")
    plan.run("HATCH")
    assert plan.view.hatching is not None, "seen in the drawing all the same"
    plan.click(ROOM)
    making = plan.window.hatch_preview
    assert making is not None
    making.making.settings.choose(SYMBOL)
    making.making.settings.scale = 0.01
    plan.run("")
    prompt = plan.window.runner.prompt
    assert prompt is not None and "Use scale" in prompt.message, "no tab offers it"


def test_another_drawing_in_front_hides_it(hatch: Plan) -> None:
    window = hatch.window
    window.session.new_document()
    assert hatch.tab != HATCHING


def test_every_tool_has_its_icon_its_name_and_a_place() -> None:
    (cad, *_rest) = builtin_workspaces()
    (tab,) = [tab for tab in cad.ribbon if tab.context == HATCHING]
    placed = {name for group in tab.groups for name in group.commands}
    placed |= {group.settings for group in tab.groups if group.settings}
    of_origin = {f"hatch:origin{end}" for end in ("", "_tl", "_tr", "_bl", "_br", "_c", "_drawing")}
    assert set(tool_labels()) == {
        name for name in placed if not name.startswith(CONTROL_PREFIX)
    } | of_origin | {"hatch:centered"}
    for name in {*tool_labels(), "angle", "scale", "gap", "background_transparency"}:
        for theme in ("dark", "light"):
            if name != "hatch:manager":  # the gear
                assert not hatch_icon(name, theme).isNull(), name
            for path in hatch_icon_files(name, theme).values():
                assert path.is_file(), path


def test_every_drawing_of_theirs_is_used_in_both_themes() -> None:
    kinds = ("solid", "gradient", "pattern")
    parts = ("color", "second_color", "layer", "transparency")
    names = [*tool_labels(), "background_transparency", "angle", "gap"]
    names += [f"{part}:{kind}" for part in parts for kind in kinds]
    themes: tuple[tuple[Theme, str], ...] = (("dark", "dark-themes"), ("light", "clear-themes"))
    for theme, folder in themes:
        used = {path for name in names for path in hatch_icon_files(name, theme).values()}
        assert len(used) == 68 and {path.parent.name for path in used} == {folder}
        assert set(next(iter(used)).parent.glob("*.svg")) == used


def test_the_pictures_before_the_fields_follow_the_kind(hatch: Plan) -> None:
    color = hatch.field(ColorField, "hatch_color")
    second, layer = hatch.field(ColorField, "second"), hatch.field(LayerField)
    seen, clear = hatch.field(PercentField, "hatch_transparency"), []
    for kind in ("solid", "gradient", "pattern"):
        hatch.press(kind)
        clear.append([f.mark._name for f in (color, layer, seen)])
        usable = (second.list, hatch.field(AngleField).field, hatch.field(ScaleField).field)
        assert [w.isEnabled() for w in usable] == [
            kind != "solid",
            kind != "solid",
            kind == "pattern",
        ]
        page = hatch.field(OriginField).pages.currentIndex()
        assert page == ("pattern", "gradient", "solid").index(kind)
    assert clear == [
        [f"{part}:{kind}" for part in ("color", "layer", "transparency")]
        for kind in ("solid", "gradient", "pattern")
    ]
    assert color.accessibleName() == "Color" and second.accessibleName() == "Background color"
    hatch.press("gradient")
    assert (color.accessibleName(), second.accessibleName()) == ("First color", "Second color")


# What a click is for


def test_a_click_is_for_what_the_button_pressed_says(hatch: Plan) -> None:
    assert not hatch.tools.actions["hatch:island"].isEnabled(), "nothing is picked"
    hatch.click(ROOM)
    assert hatch.window.cell_sums.text() == "Areas: 1. Islands: 1. Filled: 11.34 m²."
    hatch.press("island")
    assert hatch.pressed("points", "island") == [False, True]
    hatch.click(COLUMN)
    assert hatch.window.cell_sums.text() == "Areas: 1. Islands: 0. Filled: 12.00 m²."
    hatch.press("island")  # again: points
    assert hatch.pressed("points", "island") == [True, False]
    hatch.click(YARD)
    hatch.press("remove")
    hatch.click(ROOM)
    assert hatch.window.cell_sums.text() == "Areas: 1. Islands: 0. Filled: 8.40 m²."
    hatch.press("close")
    assert len(hatch.hatches()) == 1 and hatch.tools.making is None
    assert hatch.window.cell_sums.isHidden()


def test_a_button_ends_the_questions_of_an_option(hatch: Plan) -> None:
    hatch.click(ROOM)
    hatch.run("P")
    assert hatch.making.asking
    hatch.press("origin")
    assert hatch.making.mode == "origin" and not hatch.making.asking
    hatch.click((1000.0, 1000.0))
    assert hatch.settings.origin == pytest.approx((1000.0, 1000.0), abs=20)
    assert hatch.pressed("points", "origin", "origin_drawing") == [True, True, False]
    hatch.run("I")
    hatch.press("close")
    assert len(hatch.hatches()) == 1


def test_objects_are_selected_and_filled(hatch: Plan) -> None:
    hatch.press("objects")
    assert hatch.pressed("objects", "points") == [True, False]
    hatch.click((4200.0, 1500.0))
    hatch.run("")
    assert hatch.window.cell_sums.text() == "Areas: 1. Islands: 0. Filled: 8.40 m²."
    assert hatch.pressed("objects", "points") == [False, True]
    hatch.press("objects")
    hatch.press("objects")  # again: no selection
    assert hatch.making.mode == "points" and not hatch.making.asking


def test_the_switches_and_the_corners(hatch: Plan) -> None:
    hatch.click(ROOM)
    for islands in ("outer", "ignore", "normal"):
        hatch.press(islands)
        assert hatch.settings.islands == islands and hatch.pressed(islands) == [True]
        assert hatch.tools.actions["hatch:texts"].isEnabled() is (islands != "ignore")
        assert hatch.pressed("texts") == [islands != "ignore"]
    assert hatch.pressed("texts", "separate") == [True, False]
    hatch.press("texts")
    hatch.press("separate")
    assert (hatch.settings.texts, hatch.settings.separate) == (False, True)
    assert hatch.pressed("texts", "separate") == [False, True]
    for corner, at in {"tl": (0, 3000), "br": (4000, 0), "c": (2000, 1500)}.items():
        hatch.press(f"origin_{corner}")
        assert hatch.settings.origin == corner and hatch.pressed(f"origin_{corner}") == [True]
        assert hatch.settings.origin_in(hatch.making.areas()) == pytest.approx(at)
    hatch.press("origin_drawing")
    assert hatch.settings.origin == (0.0, 0.0)
    assert hatch.pressed("origin_drawing", "origin_c", "origin") == [True, False, False]
    hatch.press("gradient")
    hatch.press("centered")
    assert hatch.settings.centered is False and hatch.pressed("centered") == [False]


def test_another_hatch_is_matched(hatch: Plan) -> None:
    hatch.click(YARD)
    hatch.settings.kind = "solid"
    hatch.settings.color = CadColor.from_index(3)
    hatch.press("close")
    hatch.run("HATCH")
    hatch.press("pattern")
    hatch.press("match")
    hatch.click(YARD)
    assert hatch.settings.kind == "solid" and hatch.settings.color == CadColor.from_index(3)
    assert hatch.pressed("solid", "points", "match") == [True, True, False]


# The fields


def test_a_number_is_seen_as_it_is_typed(hatch: Plan) -> None:
    hatch.click(ROOM)
    scale = hatch.field(ScaleField)
    assert scale.field.lineEdit().text() == "1"
    scale.field.setFocus()
    before = hatch.picture()
    types(scale, "2.5")
    assert hatch.settings.scale == 2.5 and hatch.picture() != before
    key(scale.field, Qt.Key.Key_Return)
    assert hatch.view.hasFocus(), "back to the drawing"
    scale.field.setFocus()
    types(scale, "0")
    assert hatch.settings.scale == 2.5, "no scale"
    types(scale, "7")
    assert hatch.settings.scale == 7
    key(scale.field, Qt.Key.Key_Escape)
    assert hatch.settings.scale == 2.5 and scale.field.lineEdit().text() == "2.5"
    assert hatch.view.hasFocus() and hatch.tools.making is not None, "Esc was the field's"
    angle = hatch.field(AngleField)
    types(angle, "450")
    assert hatch.settings.angle == pytest.approx(math.radians(450))
    angle.field.editingFinished.emit()
    assert angle.field.lineEdit().text() == "90"
    angle.field.stepBy(1)
    assert hatch.settings.angle == pytest.approx(math.radians(91))
    types(hatch.field(GapField), "12.5")
    assert hatch.settings.gap == 12.5


def test_the_transparencies(hatch: Plan) -> None:
    seen = hatch.field(PercentField, "hatch_transparency")
    behind = hatch.field(PercentField, "background")
    assert seen.field.lineEdit().placeholderText() == "0", "the layer's"
    assert not behind.field.isEnabled(), "nothing is behind"
    types(seen, "40")
    assert hatch.settings.transparency == 40
    types(seen, "95")
    assert hatch.settings.transparency == 9, "95 is too much"
    types(seen, "40")
    hatch.tools.change(background=CadColor.from_index(5))
    assert behind.field.isEnabled() and behind.field.lineEdit().placeholderText() == "40"
    types(behind, "70")
    assert hatch.settings.background_transparency == 70
    box = behind.field.lineEdit()
    box.clear()
    box.textEdited.emit("")
    assert hatch.settings.background_transparency is None
    hatch.press("gradient")
    assert not behind.field.isEnabled()


def test_colors_and_layers_are_chosen(hatch: Plan, monkeypatch: pytest.MonkeyPatch) -> None:
    color, second = hatch.field(ColorField, "hatch_color"), hatch.field(ColorField, "second")

    def choose(field: ColorField | LayerField, name: str) -> None:
        at = field.list.findText(name)
        assert at >= 0, name
        field.list.setCurrentIndex(at)
        field.list.activated.emit(at)

    assert (color.list.currentText(), second.list.currentText()) == ("Current color", "None")
    choose(color, "Red")
    choose(second, "Blue")
    red, blue = CadColor.from_index(1), CadColor.from_index(5)
    assert (hatch.settings.color, hatch.settings.background) == (red, blue)
    choose(second, "None")
    assert hatch.settings.background is None
    any_color = CadColor.from_rgb(10, 200, 30)
    monkeypatch.setattr(hatch_tab, "ask_color", lambda *_given: any_color)
    choose(color, "More colors…")
    assert hatch.settings.color == any_color and color.list.currentText() == "10,200,30"
    monkeypatch.setattr(hatch_tab, "ask_color", lambda *_given: None)
    choose(color, "More colors…")
    assert hatch.settings.color == any_color and color.list.currentText() == "10,200,30"
    hatch.press("gradient")
    assert color.list.findText("Current color") < 0, "a gradient's are colors"
    choose(color, "Red")
    choose(second, "Blue")
    assert hatch.settings.colors == (red, blue) and hatch.settings.color == any_color
    layer, _changes = hatch.document.create_layer("Floors")
    hatch.tools.refresh()
    choose(hatch.field(LayerField), "Floors")
    assert hatch.settings.layer == "Floors" and layer


# The gallery


def test_the_strip_shows_rows_and_fills_with_the_one_clicked(hatch: Plan) -> None:
    gallery = hatch.gallery
    group = next(
        g for g in ribbon(hatch.window).tab_groups(HATCHING) if HATCH_GALLERY in g.controls
    )
    shown = [each.fill for each in gallery.cards]
    assert [each.isChecked() for each in gallery.cards].count(True) == 1
    assert group.title.text() == "Parquet, herringbone, 350x70"
    gallery.down.click()
    assert [each.fill for each in gallery.cards] != shown and gallery.up.isEnabled()
    gallery.up.click()
    assert [each.fill for each in gallery.cards] == shown
    row = gallery.row
    turned = QWheelEvent(
        QPointF(5, 5),
        QPointF(5, 5),
        QPointF(0, 0).toPoint(),
        QPointF(0, -120).toPoint(),
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
        Qt.ScrollPhase.NoScrollPhase,
        False,
    )
    QApplication.sendEvent(gallery, turned)
    assert gallery.row == row + 1
    first = gallery.cards[0]
    assert first.fill is not None
    first.click()
    assert hatch.settings.pattern is first.fill.value and first.isChecked()
    assert group.title.text() == first.fill.says == first.accessibleName()
    assert gallery.row == row + 1, "the row stays"
    gallery.turn(1000)
    assert not gallery.down.isEnabled() and gallery.row == gallery.last_row


def test_it_shows_gradients_and_colors_too(hatch: Plan, monkeypatch: pytest.MonkeyPatch) -> None:
    gallery = hatch.gallery
    hatch.press("gradient")
    assert [each.fill.value for each in gallery.cards if each.fill] == [
        "LINEAR",
        "CYLINDER",
        "INVCYLINDER",
        "SPHERICAL",
        "INVSPHERICAL",
    ]
    hatch.tools.change(colors=(CadColor.from_index(1), CadColor.from_index(5)))
    linear = gallery.cards[0].picture.toImage()
    left, right = linear.pixelColor(1, 30), linear.pixelColor(linear.width() - 2, 30)
    assert left.red() > 240 > 20 > left.blue() and right.blue() > 240 > 20 > right.red()
    gallery.cards[3].click()
    assert hatch.settings.gradient == "SPHERICAL"
    hatch.press("solid")
    assert hatch.settings.kind == "solid" and gallery.cards[0].isChecked(), "the current color"
    gallery.cards[2].click()
    assert hatch.settings.color == CadColor.from_index(1)
    assert gallery.cards[2].picture.toImage().pixelColor(9, 9) == QColor(255, 0, 0)
    any_color = CadColor.from_rgb(1, 2, 3)
    monkeypatch.setattr(hatch_tab, "ask_color", lambda *_given: any_color)
    gallery.more.click()
    assert gallery.panel is not None and gallery.panel.any_color.isVisible()
    gallery.panel.any_color.click()
    assert hatch.settings.color == any_color
    assert any(each.isChecked() for each in gallery.cards), "it has a card of its own"


def test_the_whole_gallery_is_searched_and_takes_one(hatch: Plan) -> None:
    gallery = hatch.gallery
    gallery.more.click()
    panel = gallery.panel
    assert panel is not None and panel.isVisible()
    now = panel.gallery.thing()
    assert isinstance(now, Fill) and now.name == "PARQUET-HERRINGBONE"
    every = panel.gallery.count()
    names = [panel.groups.item(row).text() for row in range(panel.groups.count())]
    assert names[0] == f"All patterns  ({every})" and "Mine  (2)" in names
    panel.groups.setCurrentRow(names.index("Mine  (2)"))
    assert panel.gallery.count() == 2
    panel.search.setText("PIS")
    assert panel.gallery.count() == 1 and panel.count.text() == f"1 of {every}"
    panel.groups.setCurrentRow(0)
    panel.search.setText("nothing like it")
    assert panel.gallery.isHidden() and not panel.nothing.isHidden()
    panel.search.setText("piso")
    panel.search.setFocus()
    key(panel, Qt.Key.Key_Return)
    assert not panel.isVisible() and hatch.settings.pattern is FLOOR
    hatch.press("gradient")
    gallery.more.click()
    assert panel.gallery.count() == 9 and panel.search.placeholderText() == "Search by its name"
    panel.gallery.setCurrentRow(7)
    panel.take()
    assert hatch.settings.gradient == "CURVED"


def test_the_users_colors_and_gradients_are_there(
    hatch: Plan, monkeypatch: pytest.MonkeyPatch
) -> None:
    """In the strip, the gallery and the lists of colors; and the manager
    opens over the hatch and gives one."""
    monkeypatch.setattr(color_picker, "_recent_colors", [])
    brick = SolidFill("Brick wall", CadColor.from_rgb(169, 82, 58))
    dusk = GradientFill("Dusk", "CURVED", (CadColor.from_index(1), brick.color), 0.5, False)
    gallery, window = hatch.gallery, hatch.window
    opened: list[HatchManager] = []

    def run(asks: HatchManager) -> int:
        """Saves both, and hatches with the gradient."""
        opened.append(asks)
        asks.solids.change(color=brick.color)
        asks.solids.name.setText(brick.name)
        asks.solids.keep()
        asks.gradients.settings.fill_with(dusk)
        asks.gradients.name.setText(dusk.name)
        asks.gradients.keep()
        asks.gradients.hatch()
        return 0

    monkeypatch.setattr(HatchManager, "exec", run)
    hatch.tools.actions["hatch:manager"].trigger()
    assert opened[0].tabs.currentIndex() == 2, "at the patterns, as the hatch"
    settings = hatch.settings
    assert settings.kind == "gradient" and settings.is_with(dusk)
    group = next(g for g in ribbon(window).tab_groups(HATCHING) if HATCH_GALLERY in g.controls)
    assert group.title.text() == "Gradient: Dusk"
    now = [each.fill.name for each in gallery.cards if each.fill and each.isChecked()]
    assert now == ["Dusk"] and gallery.row == gallery.last_row
    # A change makes it the bundled one again, on its row.
    hatch.tools.change(angle=0.0)
    assert group.title.text() == "Gradient: Curved" and gallery.row == 1
    hatch.press("solid")
    assert gallery._fills[-1].value == brick
    gallery.open()
    panel = gallery.panel
    assert panel is not None
    names = [panel.groups.item(row).text() for row in range(panel.groups.count())]
    assert names == ["All the colors  (12)", "Bundled  (11)", "Mine  (1)"]
    panel.groups.setCurrentRow(2)
    panel.gallery.setCurrentRow(0)
    panel.take()
    assert settings.color == brick.color and group.title.text() == "Color: Brick wall"
    color, second = hatch.field(ColorField, "hatch_color"), hatch.field(ColorField, "second")
    assert color.list.currentText() == "Brick wall"
    hatch.press("pattern")
    at = second.list.findText("Brick wall")
    second.list.setCurrentIndex(at)
    second.list.activated.emit(at)
    assert settings.background == brick.color and second.list.currentText() == "Brick wall"
    gallery.open()
    assert panel.any_color.isHidden(), "only for a color"
    panel.close()
    hatch.press("solid")

    # Without the manager's choice the hatch stays as it is; what was saved
    # is there, once for each color.
    def save(asks: HatchManager) -> int:
        opened.append(asks)
        for name, index in (("Door", 1), ("Lawn", 90)):
            asks.solids.change(color=CadColor.from_index(index))
            asks.solids.name.setText(name)
            asks.solids.keep()
        return 0

    monkeypatch.setattr(HatchManager, "exec", save)
    hatch.tools.actions["hatch:manager"].trigger()
    assert opened[-1].tabs.currentIndex() == 0 and settings.color == brick.color
    assert [fill.name for fill in gallery._fills[-3:]] == ["Brick wall", "Door", "Lawn"]
    listed = [color.list.itemText(row) for row in range(color.list.count())]
    assert listed[-3:] == ["Brick wall", "Lawn", "More colors…"] and listed.count("Red") == 1


def test_a_narrow_window_shows_fewer_cards(hatch: Plan) -> None:
    gallery = hatch.gallery
    assert gallery.room == 5
    gallery.resize(gallery.minimumSizeHint())
    shown = [each for each in gallery.cards if not each.isHidden()]
    assert gallery.room == len(shown) == 3
    assert any(each.isChecked() for each in shown) or gallery.row


def test_the_gear_opens_the_manager_over_the_hatch(hatch: Plan) -> None:
    window = hatch.window
    answers: list[PatternDraft | HatchPattern | bool] = [FLOOR, True, PatternDraft(pick="objects")]

    def answer(draft: PatternDraft | None = None) -> PatternDraft | HatchPattern | bool:
        return answers.pop(0)

    window.show_hatch_patterns = answer  # type: ignore[method-assign]
    hatch.click(ROOM)
    gear = hatch.tools.actions["hatch:manager"]
    gear.trigger()
    assert hatch.settings.pattern is FLOOR and hatch.making.picks
    gear.trigger()
    assert hatch.settings.pattern is FLOOR, "closed with nothing"
    gear.trigger()
    # What it is made of is picked in the drawing: another command.
    assert hatch.tools.making is None and window.runner.active == "HATCHPATTERNS"
    assert hatch.hatches() == []


# In the drawing


def test_the_area_under_the_cursor_is_seen_before_a_click(hatch: Plan) -> None:
    assert hatch.picture() is None and hatch.outlines() == []
    hatch.view.show_navigation(cube=False, bar=False, controls=False, axes=True)
    hatch.move(ROOM)
    assert hatch.outlines() == [True] * 3, "the room, its column and the hole"
    assert hatch.picture() is not None, "under all the rest"
    assert hatch.window.cell_sums.isHidden(), "not picked yet"
    hatch.move((-500.0, -500.0))
    assert hatch.outlines() == [] and hatch.picture() is None
    hatch.click(ROOM)
    hatch.move(YARD)
    assert sorted(hatch.outlines()) == [False] * 3 + [True]
    QApplication.sendEvent(hatch.view, QEvent(QEvent.Type.Leave))
    assert hatch.outlines() == [False] * 3
    hatch.press("close")
    assert hatch.outlines() == [] and hatch.view.hatching is None


def test_an_island_filled_stays_so_under_the_cursor(hatch: Plan) -> None:
    hatch.click(ROOM)
    hatch.press("island")
    hatch.click(COLUMN)
    hatch.press("remove")
    hatch.click(ROOM)
    hatch.press("points")
    hatch.move(ROOM)
    assert hatch.outlines() == [True], "as a click would fill it"


def test_it_is_seen_as_it_will_be(hatch: Plan) -> None:
    hatch.press("solid")
    hatch.tools.change(color=CadColor.from_rgb(200, 100, 50))
    hatch.click(ROOM)

    def at(world: tuple[float, float]) -> tuple[int, ...]:
        (picture, *_rest) = hatch.drawn().items
        assert isinstance(picture, Picture)
        place, ratio = hatch.view.screen_point(world), hatch.view.devicePixelRatioF()
        x, y = (place.x() - picture.at[0]) * ratio, (place.y() - picture.at[1]) * ratio
        color = picture.image.pixelColor(int(x), int(y))
        return color.red(), color.green(), color.blue(), color.alpha()

    assert at(ROOM) == (200, 100, 50, 255) == at(HOLE)
    assert at(COLUMN)[3] == 0, "an island"
    hatch.press("marks")
    red, _green, blue, alpha = at(COLUMN)
    assert 70 < alpha < 85 and blue > red, "tinted"
    assert at(ROOM) == (200, 100, 50, 255) == at(HOLE)


def test_no_snap_takes_a_point_inside_an_area(hatch: Plan) -> None:
    drafting = hatch.window.session.drafting
    assert drafting.active_snaps(), "object snaps are on"
    hatch.click(ROOM)
    corner = (20.0, 20.0)
    hatch.move(corner)
    assert hatch.view.snap is None and hatch.view.target == pytest.approx(corner, abs=20)
    hatch.press("origin")
    hatch.move(corner)
    assert hatch.view.snap is not None and hatch.view.target == (0.0, 0.0)


def test_where_the_pattern_starts_is_marked(hatch: Plan) -> None:
    hatch.click(ROOM)
    color = rgba(ORIGIN)

    def marks() -> list[Stroke]:
        return [s for s in hatch.drawn().items if isinstance(s, Stroke) and s.color == color]

    assert not marks(), "the drawing's"
    hatch.press("origin_c")
    (ring, *_cross) = marks()
    middle = hatch.view.screen_point((2000, 1500))
    xs = [x for x, _y in ring.points]
    assert (min(xs) + max(xs)) / 2 == pytest.approx(middle.x(), abs=0.5)
    hatch.press("solid")
    assert not marks()


def test_a_pattern_not_told_at_its_scale_is_said_over_the_drawing(hatch: Plan) -> None:
    hatch.click(ROOM)
    preview = hatch.view.hatching
    assert preview is not None and preview.warning is None
    hatch.tools.fill_with(SYMBOL)
    hatch.tools.change(scale=1.0)
    warning = preview.warning
    assert warning is not None and warning.isVisible()
    assert "so close" in warning.text.text() and warning.use.text() == "Use scale 20"
    assert warning.parentWidget() is hatch.view
    warning.use.click()
    assert hatch.settings.scale == 20 and preview.warning is None
    hatch.tools.change(scale=90_000.0, origin=(0.0, -10.0))
    assert preview.warning is not None and "no line" in preview.warning.text.text()
    hatch.run("")
    assert hatch.said == "HATCH created 1 hatch", "nothing is asked at the end"
    assert preview.warning is None


#: Seconds over any limit, that of `previews_at_once` too.
LONG = math.inf


def test_slow_work_waits_for_the_cursor_to_rest(hatch: Plan, qtbot: QtBot) -> None:
    preview = hatch.view.hatching
    assert preview is not None
    hatch.making.cost = LONG
    hatch.move(ROOM)
    assert hatch.outlines() == [], "not while it moves"
    qtbot.waitUntil(lambda: hatch.outlines() == [True] * 3)
    # The picture, the same.
    before = hatch.picture()
    preview.cost = LONG
    hatch.press("solid")
    assert hatch.picture() == before
    qtbot.waitUntil(lambda: hatch.picture() != before)
    preview.cost = LONG
    hatch.view.zoom(0.5)
    assert hatch.picture() is None, "one of another view is not left there"
    qtbot.waitUntil(lambda: hatch.picture() is not None)


def test_repaints_do_not_put_off_slow_work(hatch: Plan, qtbot: QtBot) -> None:
    hatch.press("solid")
    hatch.click(ROOM)
    before = hatch.picture()
    preview = hatch.view.hatching
    assert preview is not None
    # A wait far longer than the test, so that no load of the machine ends it.
    preview._drawing.setTimerType(Qt.TimerType.PreciseTimer)
    preview._drawing.setInterval(60_000)
    preview.cost = LONG
    hatch.tools.change(color=CadColor.from_index(1))
    assert hatch.picture() == before
    left = preview._drawing.remainingTime()
    qtbot.wait(200)
    assert hatch.picture() == before
    rested = preview._drawing.remainingTime()
    assert rested <= left - 150
    preview.cost = LONG
    hatch.tools.change(color=CadColor.from_index(5))
    hatch.drawn()
    assert preview._drawing.remainingTime() > rested, "something else: it waits again"


def test_quitting_ends_the_hatch(hatch: Plan) -> None:
    hatch.click(ROOM)
    assert hatch.window.close()
    assert hatch.window.runner.active is None and hatch.window.hatch_preview is None


def test_each_viewport_shows_it(plan: Plan) -> None:
    plan.run("-VPORTS", "2", "V")
    panes = plan.window._panes(plan.document.id)
    assert len(panes) == 2
    plan.run("HATCH")
    assert len({id(pane.hatching) for pane in panes}) == 1 and panes[0].hatching
    plan.view = plan.window.viewports[plan.document.id]
    plan.view.zoom_extents()
    plan.click(ROOM)
    for pane in panes:
        strokes = [i for i in pane.overlay().items if isinstance(i, Stroke)]
        assert any(s.color == rgba(EDGE) for s in strokes)
    plan.window.runner.cancel()
    assert [pane.hatching for pane in panes] == [None, None]


# The language and the theme


def test_it_follows_the_language_and_the_theme(hatch: Plan) -> None:
    window = hatch.window
    try:
        window.change_language("es")
        assert hatch.tools.actions["hatch:solid"].text() == "Sólido"
        assert hatch.gallery.up.accessibleName() == "Fila anterior"
        assert hatch.field(ColorField, "second").accessibleName() == "Color de fondo"
        group = next(g for g in ribbon(window).tab_groups(HATCHING) if HATCH_GALLERY in g.controls)
        assert group.title.text().startswith("Parquet en espiga")
        group.retranslate()
        assert group.title.text().startswith("Parquet en espiga"), "not the group's name"
    finally:
        window.change_language("en")
        set_language("en")
    papers, icons = [], []
    for theme in ("light", "dark"):
        window.change_theme(theme)
        QApplication.processEvents()
        card = hatch.gallery.cards[1].picture.toImage()
        papers.append(max(card.pixelColor(x, y).lightness() for x in range(5) for y in range(5)))
        icons.append(hatch.tools.actions["hatch:solid"].icon().pixmap(32, 32).toImage())
        assert hatch.gallery.palette().base().color() == card.pixelColor(0, 0), theme
    assert papers[0] > 200 and icons[0] != icons[1]


def test_every_part_has_its_popup(hatch: Plan) -> None:
    gallery, origin = hatch.gallery, hatch.field(OriginField)
    for part in (*gallery.parts(), *origin.parts()):
        (popup,) = [each for each in part.children() if isinstance(each, Explained)]
        said = popup.source()
        assert said is not None and said.name and said.text, part.objectName()
    card = gallery.cards[0]
    assert card.fill is not None and card.help_note() == card.fill.name
