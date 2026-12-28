"""HATCH (ADR 0070 D4, delivery 4a): the areas around the points picked and
those of the objects selected, filled with a pattern, lines, a gradient or a
solid color in one undo step; the scale offered, and what stays for the
next one."""

import math
from pathlib import Path

import pytest
from pytestqt.qtbot import QtBot
from test_commands import SELECT_OBJECTS, Harness, harness
from ui_fakes import QuietUi

from arqstudiocad import pattern_library
from arqstudiocad.commands.hatch import parse_color, typed_color
from arqstudiocad.commands.hatch_making import filled_size
from arqstudiocad.core import CadColor, CadDocument
from arqstudiocad.events import CommandFinished
from arqstudiocad.hatch_patterns import HatchPattern, PatternLine, bundled_patterns
from arqstudiocad.hatch_settings import (
    Filling,
    GradientFill,
    HatchSettings,
    SolidFill,
    fitting_scale,
    starting_scale,
)
from arqstudiocad.i18n import set_language
from arqstudiocad.pattern_drafts import PatternDraft
from arqstudiocad.ui.main_window import MainWindow

#: Symbols on paper, lines 3 apart, and a floor of real tiles of 300.
SYMBOL = HatchPattern(
    "RAYAS", "", (PatternLine(0.0, (0.0, 0.0), 0.0, 3.0),), comments=("%TYPE=DRAFTING",)
)
FLOOR = HatchPattern(
    "PISO", "", (PatternLine(0.0, (0.0, 0.0), 0.0, 300.0),), comments=("%TYPE=MODEL",)
)


class PatternsUi(QuietUi):
    """Everything is looked in, as with no view; the user has two patterns."""

    def view(self, document: CadDocument) -> None:
        return None

    def own_hatch_patterns(self) -> list[HatchPattern]:
        return [SYMBOL, FLOOR]


def drawing() -> tuple[Harness, CadDocument]:
    """A room of 4000 x 3000 with a column of 300 of radius, and a loose
    line."""
    h = harness(PatternsUi())
    h.session.new_document()
    document = h.session.active
    assert document is not None
    document.add_polyline([((0, 0), 0), ((4000, 0), 0), ((4000, 3000), 0), ((0, 3000), 0)], True)
    document.add_circle((2000, 1500), 300)
    document.add_line((9000, 0), (9900, 0))
    return h, document


def hatches(document: CadDocument) -> list[int]:
    return [e.id for e in document.get_entities() if e.kind == "HATCH"]


def test_a_room_is_filled_around_its_column_in_one_step() -> None:
    h, document = drawing()
    steps = len(list(document.undo_history))
    h.run("HATCH")
    assert h.messages()[-1] == "Current hatch: pattern PARQUET-HERRINGBONE, scale 1, angle 0"
    assert h.prompts()[-1] == (
        "Pick internal point [Select objects(S)/Properties(P)/Islands(I)/Origin(O)/Color(CO)/"
        "Background(B)/Layer(LA)/Transparency(T)/Gap tolerance(G)/Separate hatches(SE)/"
        "Associative hatch(A)/Match(M)]:"
    )
    h.run("100,100")
    # 4 x 3 metres without a column of 0.3 of radius: 12 - 0.2827.
    assert h.messages()[-1] == "Areas: 1. Islands: 1. Filled: 11.72 m²."
    assert "/Undo(U)]" in h.prompts()[-1]
    h.run("200,200")
    assert h.messages()[-1] == "That area is filled already."
    h.run("7000,7000")
    assert h.messages()[-1] == "No closed boundary was found around that point."
    assert not hatches(document), "nothing until Enter"
    h.run("")
    assert h.messages()[-1] == "HATCH created 1 hatch"
    assert len(hatches(document)) == 1
    assert len(list(document.undo_history)) == steps + 1
    assert list(document.undo_history)[-1] == "HATCH"
    assert h.of(CommandFinished)[-1].name == "HATCH"
    ((_name, *_rest), uses) = document.hatch_patterns()[0]
    assert (_name, uses) == ("PARQUET-HERRINGBONE", 1)
    # It is picked by what it fills, and not in its island.
    assert document.pick((2000, 1500), 1.0) is None
    h.run("UNDO")
    assert not hatches(document)


def test_what_is_out_of_the_view_counts_too() -> None:
    # The view is 60 x 40 around (5, 6): it shows only a corner of the room.
    h = harness(QuietUi())
    h.session.new_document()
    document = h.session.active
    assert document is not None
    document.add_polyline([((0, 0), 0), ((4000, 0), 0), ((4000, 3000), 0), ((0, 3000), 0)], True)
    document.add_circle((2000, 1500), 300)
    h.run("HATCH", "10,10")
    assert h.messages()[-1] == "Areas: 1. Islands: 1. Filled: 11.72 m²."
    # Nothing around the column is seen, and it is found.
    h.run("2000,1500")
    assert h.messages()[-1] == "Areas: 2. Islands: 1. Filled: 12.00 m²."
    h.run("-10,-10")
    assert h.messages()[-1] == "No closed boundary was found around that point."
    h.run("")
    # Seen from near, none of the walls of a room is in the view.
    h.session.new_document()
    document = h.session.active
    assert document is not None
    corners = [(-9000, -9000), (9000, -9000), (9000, 9000), (-9000, 9000)]
    document.add_polyline([(corner, 0) for corner in corners], True)
    h.run("HATCH", "10,10")
    assert h.messages()[-1] == "Areas: 1. Islands: 0. Filled: 324.00 m²."


def test_undo_takes_the_last_area_back_and_enter_alone_makes_nothing() -> None:
    h, document = drawing()
    h.run("-HATCH", "100,100", "2000,1500")
    assert h.messages()[-1] == "Areas: 2. Islands: 1. Filled: 12.00 m²."
    h.run("U")
    assert h.messages()[-1] == "Areas: 1. Islands: 1. Filled: 11.72 m²."
    h.run("U", "")
    assert not hatches(document)
    assert h.of(CommandFinished)[-1].name == "-HATCH"


def test_an_island_is_filled_and_left_empty_again_by_a_click() -> None:
    h, document = drawing()
    h.run("HATCH", "100,100", "IS")
    assert h.prompts()[-1].startswith("Click the island to fill, or to leave empty again [Pick po")
    h.run("100,100")
    assert h.messages()[-1] == "There is no island there."
    h.run("2000,1500")
    assert h.messages()[-1] == "Areas: 1. Islands: 0. Filled: 12.00 m²."
    h.run("2100,1500")
    assert h.messages()[-1] == "Areas: 1. Islands: 1. Filled: 11.72 m²."
    h.run("U")
    assert h.messages()[-1] == "Areas: 1. Islands: 0. Filled: 12.00 m²."
    # Enter goes back to the points; another, ends.
    h.run("")
    assert h.prompts()[-1].startswith("Pick internal point [")
    h.run("")
    assert [document.hatch_at((2000, 1500))] == hatches(document)


def test_an_area_is_taken_out_by_a_click() -> None:
    h, document = drawing()
    document.add_circle((3500, 500), 100)
    h.run("HATCH", "S", "ALL", "", "R", "-50,-50")
    assert h.messages()[-1] == "There is nothing to take out there."
    # An island goes into the area around it, and the area away whole.
    h.run("3500,500")
    assert h.messages()[-1] == "Areas: 1. Islands: 1. Filled: 11.72 m²."
    h.run("100,100")
    assert h.messages()[-1] == "Areas: 0. Islands: 0. Filled: 0.00 m²."
    assert "Remove(R)" not in h.prompts()[-1]
    h.run("U", "K", "")
    assert len(hatches(document)) == 1


def test_a_hatch_is_made_like_another() -> None:
    h, document = drawing()
    document.add_circle((9000, 5000), 1000)
    h.run("HATCH", "M", "9000,5000")
    assert h.messages()[-1] == "There is no hatch there."
    h.run("K", "P", "RAYAS", "40", "30", "CO", "3", "T", "25", "B", "5", "60", "I", "O", "Y")
    h.run("O", "7,8", "100,100", "", "HATCH", "P", "S", "CO", "C", "T", "L", "B", "N")
    h.run("O", "", "I", "I", "M", "100,100")
    assert h.messages()[-1] == "Current hatch: pattern RAYAS, scale 40, angle 30"
    h.run("9000,5000", "")
    first, second = (document.hatch_look(each) for each in hatches(document))
    assert first is not None and second is not None
    assert first.origin == (7, 8) and second.origin == (0, 0), "all but where it starts"
    assert first.pattern is not None and first.pattern[0] == "RAYAS"
    assert math.isclose(second.angle, math.radians(30)) and second.scale == 40
    assert (second.color, second.transparency) == (CadColor.from_index(3), 25)
    assert second.background == first.background == (CadColor.from_index(5), 60)
    assert second.islands == "outer"
    # A gradient too, and lines typed.
    for typed in (("G", "SPHERICAL", "1", "2", "0", "Y"), ("U", "45", "250", "Y")):
        h.run("HATCH", "P", *typed, "2000,1500", "", "HATCH", "P", "S", "M", "2000,1500")
        h.run("9000,5000", "")
        *_others, one, other = (document.hatch_look(each) for each in hatches(document))
        assert one == other and one is not None and one.kind != "solid"


def test_the_pattern_starts_at_a_corner_of_what_is_filled() -> None:
    h, document = drawing()
    for corner, wanted in (
        ("BL", (0, 0)), ("BR", (4000, 0)), ("TL", (0, 3000)), ("TR", (4000, 3000)),
        ("CE", (2000, 1500)), ("D", (0, 0)),
    ):  # fmt: skip
        h.run("HATCH", "O", corner, "100,100", "")
        look = document.hatch_look(hatches(document)[-1])
        assert look is not None and look.origin == wanted, corner


def test_gradient_is_hatch_with_the_last_gradient() -> None:
    h, document = drawing()
    h.run("GRADIENT")
    assert h.messages()[-1] == "Current hatch: gradient LINEAR, angle 0"
    h.run("100,100", "")
    look = document.hatch_look(hatches(document)[0])
    assert look is not None and look.kind == "gradient"
    assert h.messages()[-1] == "HATCH created 1 hatch"


def test_the_closed_objects_selected_are_filled() -> None:
    h, document = drawing()
    h.run("H", "S")
    assert h.prompts()[-1] == SELECT_OBJECTS
    h.run("ALL", "")
    assert h.messages()[-2:] == [
        "1 open or unsupported object rejected.",
        "Areas: 1. Islands: 1. Filled: 11.72 m².",
    ]
    h.run("")
    assert len(hatches(document)) == 1


def test_areas_are_one_hatch_or_one_each() -> None:
    h, document = drawing()
    h.run("HATCH", "100,100", "2000,1500", "")
    assert len(hatches(document)) == 1
    h.run("HATCH", "SE", "Y", "100,100", "2000,1500", "")
    assert h.messages()[-1] == "HATCH created 2 hatches"
    assert len(hatches(document)) == 3


def test_islands_and_gaps_are_looked_for_again_when_changed() -> None:
    h, document = drawing()
    h.run("HATCH", "100,100", "I", "I")
    assert h.messages()[-1] == "Areas: 1. Islands: 0. Filled: 12.00 m²."
    h.run("I", "O", "N")
    assert h.messages()[-1] == "Areas: 1. Islands: 1. Filled: 11.72 m²."
    h.run("")
    # A square open by 5 at a corner.
    for start, end in (((0, -10), (0, -1000)), ((0, -1000), (1000, -1000))):
        document.add_line(start, end)
    for start, end in (((1000, -1000), (1000, -10)), ((1000, -10), (5, -10))):
        document.add_line(start, end)
    h.run("HATCH", "500,-500")
    assert h.messages()[-1] == "No closed boundary was found around that point."
    h.run("G", "5", "500,-500")
    assert h.messages()[-1] == "Areas: 1. Islands: 0. Filled: 0.99 m²."


def test_each_kind_is_made_as_asked() -> None:
    h, document = drawing()
    h.run("HATCH", "P", "nada")
    assert h.messages()[-1] == "There is no pattern called nada."
    h.run("piso", "2", "30", "100,100", "")
    ((name, _about, _notes, lines), _uses) = document.hatch_patterns()[0]
    # As the pattern is: the scale and the angle are the hatch's.
    assert name == "PISO" and lines[0][3] == pytest.approx(300) and lines[0][0] == pytest.approx(0)
    h.run("HATCH")
    assert h.messages()[-1] == "Current hatch: pattern PISO, scale 2, angle 30"
    h.run("P", "U", "45", "250", "Y")
    assert h.messages()[-1] == "Current hatch: lines 250.0000 apart, angle 45"
    h.run("100,100", "", "HATCH", "P", "S")
    assert h.messages()[-1] == "Current hatch: solid"
    h.run("100,100", "", "HATCH", "P", "G", "INVCURVED", "red", "0,0,255", "90", "N")
    assert h.messages()[-1] == "Current hatch: gradient INVCURVED, angle 90"
    h.run("100,100", "")
    assert len(hatches(document)) == 4
    names = {pattern[0]: uses for pattern, uses in document.hatch_patterns()}
    assert names == {"PISO": 1}, "typed lines, a solid and a gradient have no pattern"


def test_the_list_of_patterns_has_the_user_s() -> None:
    h, _document = drawing()
    h.run("HATCH", "P", "?")
    listed = h.messages()[1:]
    assert len(listed) == len(bundled_patterns()) + 2
    assert "RAYAS" in listed and listed == sorted(listed)


def test_its_color_layer_transparency_and_background() -> None:
    h, document = drawing()
    document.create_layer("SOMBREADO")
    h.run("HATCH", "CO", "verdoso")
    assert h.messages()[-1] == ("Type a color's name, its number from 1 to 255, or red,green,blue.")
    h.run("3", "LA", "nada")
    assert h.messages()[-1] == "There is no layer called nada."
    h.run("sombreado", "T", "95")
    assert h.messages()[-1] == "Type a whole number from 0 to 90."
    h.run("40", "B", "200,150,100", "70", "O", "50,60", "100,100", "")
    made = document.get_entity(hatches(document)[0])
    assert made.layer == "SOMBREADO" and made.color == CadColor.from_index(3)
    kept = [v for v in h.runner.context.remembered.values() if isinstance(v, HatchSettings)]
    assert kept[0].origin == (50, 60)
    used = {color: objects for color, _layers, objects in document.used_colors()}
    assert used.get(CadColor.from_rgb(200, 150, 100)) == 1
    # They stay for the next one, and can be left again.
    h.run("HATCH", "CO", "C", "LA", "C", "T", "L", "B", "N", "O", "", "100,100", "")
    assert kept[0].origin == (0, 0)
    plain = document.get_entity(hatches(document)[1])
    assert plain.layer == document.current_layer.name
    assert plain.color == document.current_color


def test_a_scale_is_offered_when_the_pattern_would_not_be_told() -> None:
    h, document = drawing()
    # Lines 3 apart in 4 metres: a smudge. A tenth of them is told: 120.
    h.run("HATCH", "P", "RAYAS", "1", "0", "100,100", "")
    assert h.messages()[-1] == ("At this scale the lines are so close that the hatch looks solid.")
    assert h.prompts()[-1] == "Use scale 20? [Yes(Y)/No(N)] <Y>:"
    h.run("")
    ((_pattern, _uses),) = document.hatch_patterns()
    h.run("HATCH")
    assert h.messages()[-1] == "Current hatch: pattern RAYAS, scale 20, angle 0"
    # None of its lines fall in the column when they are 3000 apart.
    h.run("P", "RAYAS", "1000", "0", "O", "0,100", "2000,1500", "")
    assert h.messages()[-1] == "At this scale no line of the pattern falls in the area."
    h.run("N")
    assert len(hatches(document)) == 2, "as it was typed"
    # A floor is the size it is: no other is offered, however large the room.
    h.run("HATCH", "P", "PISO", "0.01", "0", "100,100", "")
    assert h.prompts()[-1] == "Use scale 1? [Yes(Y)/No(N)] <Y>:"
    h.run("")
    assert h.messages()[-1] == "HATCH created 1 hatch"
    h.run("HATCH", "100,100", "")
    assert h.messages()[-1] == "HATCH created 1 hatch"
    h.run("HATCH", "P", "PISO", "1000", "0", "O", "0,100", "2000,1500", "")
    assert h.prompts()[-1] == "Use scale 1? [Yes(Y)/No(N)] <Y>:", "no line of it in the column"
    h.run("")


def test_the_scale_offered_is_a_round_one_that_fits() -> None:
    _h, document = drawing()
    room = document.hatch_areas_of([e.id for e in document.get_entities()], "normal", True, 0.0)[0]
    # Its first line is under the room: far apart, no other reaches it.
    settings = HatchSettings(pattern=SYMBOL, origin=(0.0, -10.0))
    for scale, wanted in ((0.001, 20), (3.3, 20), (3.4, None), (100, None), (90_000, 50)):
        settings.scale = scale
        assert fitting_scale(settings, room, document) == wanted, scale
    settings.kind = "solid"
    assert fitting_scale(settings, room, document) is None
    assert fitting_scale(HatchSettings(pattern=SYMBOL), [], document) is None


def test_what_a_unit_is_was_said_once_for_the_hatches_too() -> None:
    # A room of 4 x 3 metres, in a drawing that declares millimetres.
    _h, document = drawing()
    document.set_units(document.units.replace(insertion_units=4))
    room, _changes = document.add_polyline(
        [((0, 0), 0), ((4, 0), 0), ((4, 3), 0), ((0, 3), 0)], True
    )
    areas = document.hatch_areas_of([room], "normal", True, 0.0)[0]
    assert starting_scale(document, real=True) == 1.0
    size, unit = filled_size(document, areas)
    assert size == pytest.approx(12e-6) and unit == "m²"
    # Said where a sheet's scale asked it (ADR 0072 P3): the tiles come out
    # the size they are, the area is right, and so are the scales.
    document.set_scale_unit(6)
    assert starting_scale(document, real=True) == 0.001
    size, unit = filled_size(document, areas)
    assert size == pytest.approx(12.0) and unit == "m²"
    assert document.model_unit == document.millimetres_per_unit() == 1000.0
    # Its blocks are still inserted as it declares.
    assert document.units.insertion_units == 4
    # Choosing its units replaces what was said, in one step with them.
    document.set_units(document.units.replace(insertion_units=5))
    assert (document.scale_unit, document.model_unit) == (None, 10.0)
    assert starting_scale(document, real=True) == 0.1
    document.undo()
    assert (document.scale_unit, document.model_unit) == (6, 1000.0)


def test_a_pattern_starts_at_the_drawing_s_scale() -> None:
    _h, document = drawing()
    assert starting_scale(document, real=True) == 1.0
    name = document.current_dimension_style()
    for text, overall, wanted in ((2.5, 50, 50), (125, 1, 50), (0.18, 25, 25), (2.5, 0, 1)):
        document.set_dimension_style(name, {"DIMTXT": text, "DIMSCALE": overall})
        assert starting_scale(document, real=False) == pytest.approx(wanted), (text, overall)
    settings = HatchSettings(pattern=SYMBOL, scale=7.0)
    assert settings.scale_in(document) == 7.0
    settings.choose(SYMBOL)
    assert settings.scale == 7.0, "as typed"
    settings.choose(FLOOR)
    assert settings.scale is None and settings.scale_in(document) == 1.0


def test_colors_are_read_as_they_are_typed() -> None:
    for color in (
        CadColor.by_layer(),
        CadColor.by_block(),
        CadColor.from_index(137),
        CadColor.from_rgb(1, 20, 255),
    ):
        assert parse_color(typed_color(color)) == color
    assert parse_color(" Magenta ") == CadColor.from_index(6)
    for wrong in ("", "0", "256", "1,2", "1,2,256", "-1", "rojo", "1,2,3,4"):
        assert parse_color(wrong) is None, wrong


def test_it_is_in_the_draw_menu_and_speaks_spanish(qtbot: QtBot) -> None:
    window = MainWindow(ui=QuietUi())
    qtbot.addWidget(window)
    found = window.command_actions["HATCH"]
    assert found in window._draw_menu.actions()
    set_language("es")
    try:
        h, document = drawing()
        h.run("SOMBREADO")
        assert h.prompts()[-1].startswith("Designe punto interno [Designe objetos(S)")
        h.run("Propiedades", "Sólido", "100,100", "")
        assert h.messages()[-1] == "SOMBREA ha creado 1 sombreado"
        assert len(hatches(document)) == 1
    finally:
        set_language("en")


def test_the_manager_hatches_with_the_color_or_the_gradient_chosen() -> None:
    red, blue = CadColor.from_index(1), CadColor.from_index(5)
    given: list[Filling] = [
        SolidFill("", red),
        GradientFill("", "CURVED", (red, blue), 0.5, False),
    ]

    class Chosen(PatternsUi):
        def show_hatch_patterns(self, draft: PatternDraft | None = None) -> Filling:
            return given.pop(0)

    h = harness(Chosen())
    h.session.new_document()
    document = h.session.active
    assert document is not None
    document.add_circle((0, 0), 1000)
    looks = []
    for _each in range(2):
        h.run("HATCHPATTERNS", "0,0", "")
        looks.append(document.hatch_look(document.get_entities()[-1].id))
    solid, gradient = looks
    assert solid is not None and (solid.kind, solid.color) == ("solid", red)
    assert gradient is not None and gradient.gradient == ("CURVED", red, blue, False)
    assert math.isclose(gradient.angle, 0.5)


def test_the_manager_hatches_with_the_pattern_chosen(tmp_path: Path) -> None:
    class Chosen(PatternsUi):
        def show_hatch_patterns(self, draft: PatternDraft | None = None) -> HatchPattern:
            return FLOOR

    h = harness(Chosen())
    h.session.new_document()
    document = h.session.active
    assert document is not None
    document.add_circle((0, 0), 1000)
    h.run("HATCHPATTERNS")
    assert h.messages()[-1] == "Current hatch: pattern PISO, scale 1, angle 0"
    h.run("0,0", "")
    assert document.hatch_patterns()[0][0][0] == "PISO"
    # The user's are read from their file.
    file = tmp_path / "mine.pat"
    pattern_library.save(pattern_library.PatternLibrary([SYMBOL]), file)
    assert [p.name for p in pattern_library.load(file).patterns] == ["RAYAS"]
    assert math.isclose(document.hatch_patterns()[0][0][3][0][3], 300)
