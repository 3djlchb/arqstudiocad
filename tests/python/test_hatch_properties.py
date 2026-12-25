"""Hatches in the Properties palette (ADR 0070 D5, delivery 5c): what of
their fill is shown, and changed, for one and for several."""

import math

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QComboBox, QTreeWidgetItem
from pytestqt.qtbot import QtBot
from test_hatch import FLOOR, SYMBOL
from test_hatch_editor import look, select, steps
from test_hatch_tab import Plan

from arqstudiocad.core import CadColor
from arqstudiocad.events import CommandMessage
from arqstudiocad.hatch_patterns import bundled_patterns
from arqstudiocad.hatch_settings import GradientFill, SolidFill
from arqstudiocad.i18n import set_language
from arqstudiocad.ui.hatch_properties import MANAGE, VARIES
from arqstudiocad.ui.properties_panel import PropertiesPanel
from arqstudiocad.ui.property_grid import EDIT_KEY

RED, BLUE = CadColor.from_index(1), CadColor.from_index(5)


@pytest.fixture
def plan(qtbot: QtBot) -> Plan:
    """The room with lines 60 apart and the yard with a color."""
    plan = Plan(qtbot)
    plan.ui.own_hatch_patterns = lambda: [SYMBOL, FLOOR]  # type: ignore[method-assign]
    plan.run("HATCH", "P", "RAYAS", "20", "0", "600,600", "")
    plan.run("HATCH", "P", "S", "CO", "4", "5000,1000", "")
    return plan


def panel(plan: Plan) -> PropertiesPanel:
    return plan.window.properties_panel


def shown(plan: Plan, section: str = "Hatch") -> dict[str, str]:
    return dict(dict(panel(plan).grid.sections())[section])


def give(plan: Plan, key: str, value: object) -> None:
    panel(plan).grid.property_edited.emit(f"hatch.{key}", value)


def said(plan: Plan) -> list[str]:
    heard: list[str] = []
    plan.window.session.bus.subscribe(CommandMessage, lambda event: heard.append(event.text))
    return heard


def row(plan: Plan, key: str) -> tuple[QTreeWidgetItem, QComboBox | None]:
    tree = panel(plan).grid.tree
    for top in range(tree.topLevelItemCount()):
        title = tree.topLevelItem(top)
        assert title is not None
        for n in range(title.childCount()):
            item = title.child(n)
            assert item is not None
            if item.data(1, EDIT_KEY) == f"hatch.{key}":
                editor = tree.itemWidget(item, 1)
                return item, editor if isinstance(editor, QComboBox) else None
    raise AssertionError(key)


def test_only_what_the_fill_uses_is_shown(plan: Plan) -> None:
    select(plan, 0)
    assert panel(plan).grid.caption.text() == "Hatch"
    assert shown(plan, "General")["Kind"] == "Hatch"
    lined = ["Background color", "Transparency", "Origin X", "Origin Y", "Islands"]
    lined.append("Follows boundary")
    assert list(shown(plan)) == ["Fill", "Pattern", "Angle", "Scale", *lined]
    assert shown(plan)["Scale"] == "20" and shown(plan)["Background color"] == "None"
    assert shown(plan)["Transparency"] == "ByLayer" and shown(plan)["Islands"] == "Normal"
    give(plan, "kind", "lines")
    assert list(shown(plan)) == ["Fill", "Angle", "Spacing", "Double", *lined]
    give(plan, "background", RED)
    assert "Background transp." in shown(plan)
    assert shown(plan)["Background transp."] == "The hatch's"
    give(plan, "kind", "gradient")
    assert list(shown(plan)) == [
        "Fill",
        "Figure",
        "First color",
        "Second color",
        "Angle",
        "Centered",
        "Transparency",
        "Islands",
        "Follows boundary",
    ]
    assert "Color" not in shown(plan, "General"), "a gradient has its own two"
    give(plan, "kind", "solid")
    assert list(shown(plan)) == ["Fill", "Transparency", "Islands", "Follows boundary"]
    assert "Color" in shown(plan, "General")


def test_how_much_they_fill_is_said_as_hatch_does(plan: Plan) -> None:
    select(plan, 0)
    room = 4 * 3 - math.pi * (0.5**2 - 0.2**2)
    assert shown(plan, "Geometry")["Area"] == f"{room:.2f} m²"
    select(plan, 0, 1)
    assert shown(plan, "Geometry")["Total area"] == f"{room + 2.8 * 3:.2f} m²"
    assert "Area" not in shown(plan, "Geometry")


def test_each_property_is_one_step_and_is_seen_in_the_tab(plan: Plan) -> None:
    select(plan, 0)
    making = plan.making
    before = steps(plan.document)
    give(plan, "angle", "30")
    give(plan, "scale", "40")
    give(plan, "transparency", "35 %")
    give(plan, "islands", "outer")
    give(plan, "background", BLUE)
    give(plan, "background_transparency", "60")
    now = look(plan.document)
    assert steps(plan.document) == before + 6
    assert now.angle == pytest.approx(math.radians(30)) and now.scale == 40
    assert (now.transparency, now.islands, now.background) == (35, "outer", (BLUE, 60))
    # The Hatch Editor is the same, and shows it.
    assert plan.making is making and plan.pressed("outer") == [True]
    assert plan.settings.transparency == 35
    assert shown(plan)["Transparency"] == "35 %"
    plan.document.undo()
    give(plan, "transparency", "")
    give(plan, "background", CadColor.none())
    now = look(plan.document)
    assert now.transparency is None and now.background is None


def test_the_origin_moves_one_way(plan: Plan) -> None:
    select(plan, 0)
    plan.press("origin_tr")
    assert look(plan.document).origin == (4000, 3000)
    give(plan, "origin.0", "150")
    assert look(plan.document).origin == (150, 3000)
    assert plan.pressed("origin_tr", "origin") == [False, True]
    give(plan, "origin.1", "-20")
    assert look(plan.document).origin == (150, -20)


def test_several_take_what_is_given_and_keep_the_rest(plan: Plan) -> None:
    plan.window.session.edit(
        plan.document,
        lambda d: d.change_hatches([(plan.hatches()[1], look(d))], ["fill", "origin"]),
    )
    select(plan, 1)
    give(plan, "angle", "90")
    give(plan, "origin.1", "7")
    select(plan, 0, 1)
    assert panel(plan).grid.caption.text() == "Hatch (2)"
    assert shown(plan)["Angle"] == shown(plan)["Origin Y"] == "*Varies*"
    assert shown(plan)["Scale"] == "20"
    # As the first one is already.
    before = steps(plan.document)
    give(plan, "angle", "0")
    assert look(plan.document, 1).angle == 0 and shown(plan)["Angle"] != "*Varies*"
    give(plan, "origin.0", "5")
    assert [look(plan.document, n).origin for n in (0, 1)] == [(5, 0), (5, 7)]
    assert steps(plan.document) == before + 2
    give(plan, "angle", VARIES)
    assert steps(plan.document) == before + 2


def test_a_mixed_selection_shows_what_all_have(plan: Plan) -> None:
    select(plan, 0, 1)
    assert shown(plan)["Fill"] == "*Varies*"
    assert list(shown(plan)) == ["Fill", "Transparency", "Islands", "Follows boundary"]
    give(plan, "kind", "pattern")
    assert look(plan.document, 0).scale == 20
    assert {look(plan.document, n).kind for n in (0, 1)} == {"pattern"}


def test_a_color_of_a_gradient_leaves_the_other(plan: Plan) -> None:
    select(plan, 0, 1)
    give(plan, "kind", "gradient")
    select(plan, 1)
    give(plan, "second", BLUE)
    select(plan, 0, 1)
    assert shown(plan)["Second color"] == "*Varies*"
    give(plan, "first", RED)
    first, second = (look(plan.document, n).gradient for n in (0, 1))
    assert first is not None and second is not None
    assert first[1] == second[1] == RED and second[2] == BLUE != first[2]
    give(plan, "gradient", "SPHERICAL")
    give(plan, "centered", False)
    assert shown(plan)["Figure"] == "Spherical" and shown(plan)["Centered"] == "No"


def test_the_patterns_are_listed_when_the_list_opens(plan: Plan, qtbot: QtBot) -> None:
    select(plan, 0)
    _item, editor = row(plan, "pattern")
    assert editor is not None and editor.count() == 1 and editor.currentText() == "RAYAS"
    before = steps(plan.document)
    editor.showPopup()
    editor.hidePopup()
    # The bundled ones, the user's two and the manager.
    assert editor.count() == len(bundled_patterns()) + 3
    assert editor.currentText() == "RAYAS" and steps(plan.document) == before
    brick = editor.findText("Brick, half bond", flags=Qt.MatchFlag.MatchStartsWith)
    assert brick >= 0 and not editor.itemIcon(brick).isNull()
    editor.setCurrentIndex(brick)
    now = look(plan.document)
    assert now.pattern is not None and now.pattern[0] == "BRICK-RUNNING"
    # Its sizes are real, and those of the one it had were on paper.
    assert now.scale == 1
    _item, editor = row(plan, "pattern")
    assert editor is not None and editor.currentText().startswith("Brick")


def test_the_manager_gives_what_is_chosen_in_it(plan: Plan) -> None:
    select(plan, 0, 1)
    chosen: list[object] = [None, SolidFill("Clay", RED), FLOOR]
    chosen.append(GradientFill("Dusk", "CURVED", (RED, BLUE), 0.5, False))
    panel(plan).manage = lambda: chosen.pop(0)  # type: ignore[assignment, return-value]
    before = steps(plan.document)
    give(plan, "pattern", MANAGE)
    assert steps(plan.document) == before
    give(plan, "pattern", MANAGE)
    assert [look(plan.document, n).color for n in (0, 1)] == [RED, RED]
    assert look(plan.document).kind == "solid"
    give(plan, "pattern", MANAGE)
    assert shown(plan)["Pattern"] == "PISO"
    give(plan, "gradient", MANAGE)
    assert look(plan.document, 1).gradient == ("CURVED", RED, BLUE, False)
    assert steps(plan.document) == before + 3


def test_another_color_is_picked(plan: Plan, monkeypatch: pytest.MonkeyPatch) -> None:
    select(plan, 0)
    asked: list[CadColor | None] = []
    answers = [None, BLUE, RED]

    def pick(current: CadColor | None) -> CadColor | None:
        asked.append(current)
        return answers.pop(0)

    monkeypatch.setattr(panel(plan), "_picked_color", pick)
    give(plan, "background", "__pick_color__")
    assert look(plan.document).background is None
    give(plan, "background", "__pick_color__")
    assert look(plan.document).background == (BLUE, None)
    give(plan, "kind", "gradient")
    give(plan, "second", "__pick_color__")
    gradient = look(plan.document).gradient
    assert gradient is not None and gradient[2] == RED and asked[:2] == [None, None]


@pytest.mark.parametrize(
    ("key", "typed", "why"),
    [
        ("angle", "abc", "Error: abc is not a number."),
        ("scale", "", "Error:  is not a number."),
        ("scale", "0", "The scale and the spacing must be greater than 0."),
        ("transparency", "91", "Type a whole number from 0 to 90."),
        ("transparency", "nan", "Error: nan is not a number."),
        ("origin.0", "x", "Error: x is not a number."),
    ],
)
def test_what_is_typed_wrong_is_said(plan: Plan, key: str, typed: str, why: str) -> None:
    select(plan, 0)
    before, heard, had = steps(plan.document), said(plan), shown(plan)
    row(plan, key)[0].setText(1, typed)
    assert heard == [why] and steps(plan.document) == before
    assert shown(plan) == had


def test_a_locked_hatch_says_why(plan: Plan) -> None:
    layer = plan.document.current_layer.id
    plan.window.session.edit(plan.document, lambda d: d.set_layer_locked(layer, True))
    select(plan, 0)
    before, heard = steps(plan.document), said(plan)
    give(plan, "angle", "45")
    assert len(heard) == 1 and heard[0].startswith("Error: ")
    assert steps(plan.document) == before


def test_it_works_alone_and_in_spanish(plan: Plan) -> None:
    alone = PropertiesPanel(plan.window.session, plan.window.events)
    select(plan, 0)
    alone.grid.property_edited.emit("hatch.angle", "15")
    assert look(plan.document).angle == pytest.approx(math.radians(15))
    set_language("es")
    panel(plan).retranslate()
    names = list(shown(plan, "Sombreado"))
    assert names[:4] == ["Relleno", "Patrón", "Ángulo", "Escala"]
    assert shown(plan, "Sombreado")["Transparencia"] == "Por capa"
