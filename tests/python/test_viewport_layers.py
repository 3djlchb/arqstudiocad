"""The layers in each viewport and the viewports clipped to an object (ADR
0072 D4, D8; delivery 6) by command: VPLAYER, and MVIEW's Object, Polygonal
and LAyer."""

from pathlib import Path

import pytest
from test_commands import Harness
from test_layout_viewports import frame, last, on_sheet, viewports, without_unit

from arqstudiocad.commands.viewport_layers import layers_named
from arqstudiocad.core import CadApplication, CadCircle, CadDocument


def layered(folder: Path) -> tuple[Harness, CadDocument, dict[str, int]]:
    """:func:`on_sheet` with a second viewport and three layers."""
    h, document = on_sheet(folder)
    h.run("MVIEW", "10,10", "110,70")
    for name in ("Walls", "Wall-text", "Axes"):
        document.create_layer(name)
    h.session.clear_selection(document)
    return h, document, {layer.name: layer.id for layer in document.get_layers()}


def frozen(document: CadDocument) -> list[set[str]]:
    """The layers frozen in each viewport of the sheet."""
    names = {layer.id: layer.name for layer in document.get_layers()}
    return [{names[each] for each in v.frozen_layers} for v in viewports(document)]


def edges(document: CadDocument) -> list[tuple[int, int]]:
    return document.clipped_viewports()


# VPLAYER


def test_layers_are_frozen_in_some_viewports_and_not_in_others(tmp_path: Path) -> None:
    h, document, _ = layered(tmp_path)
    before = frozen(document)
    first, second = (viewport.id for viewport in viewports(document))
    h.session.select(document, (second,))
    h.run("VPLAYER", "F", "wall*, AXES", "")
    assert frozen(document) == [before[0], before[1] | {"Walls", "Wall-text", "Axes"}]
    h.runner.execute("T")
    h.runner.execute("*-text")
    h.runner.execute("A")
    assert frozen(document)[1] == before[1] | {"Walls", "Axes"}
    h.runner.execute("F")
    h.runner.execute("Wall-text")
    h.runner.execute("X")
    assert "Wall-text" in frozen(document)[0] and "Wall-text" not in frozen(document)[1]
    h.runner.execute("")
    assert h.runner.active is None
    h.run("U")
    assert frozen(document) == before, "all of it is one step"
    assert first != second


def test_they_are_picked_when_none_is_and_the_paper_comes_for_it(tmp_path: Path) -> None:
    h, document, _ = layered(tmp_path)
    second = viewports(document)[1].id
    document.enter_viewport(second)
    h.run("VPLAYER", "F", "Walls", "S")
    assert document.entered_viewport is None, "they are picked by their edge"
    h.session.select(document, (second,))
    h.runner.execute("")
    assert "Walls" in frozen(document)[1] and "Walls" not in frozen(document)[0]


def test_the_viewport_entered_is_the_current_one(tmp_path: Path) -> None:
    h, document, _ = layered(tmp_path)
    document.enter_viewport(viewports(document)[1].id)
    h.run("VPLAYER", "F", "Walls", "C", "")
    assert "Walls" in frozen(document)[1] and "Walls" not in frozen(document)[0]


def test_reset_leaves_them_as_in_a_new_viewport(tmp_path: Path) -> None:
    h, document, _ = layered(tmp_path)
    h.run("VPLAYER", "V", "Axes", "F")
    assert all("Axes" not in each for each in frozen(document)), "only in those to come"
    h.runner.execute("F")
    h.runner.execute("Walls")
    h.runner.execute("A")
    h.runner.execute("R")
    h.runner.execute("Walls,Axes")
    h.runner.execute("A")
    h.runner.execute("")
    assert all("Axes" in each and "Walls" not in each for each in frozen(document))
    h.run("MVIEW", "120,10", "160,70")
    assert "Axes" in frozen(document)[-1] and "Walls" not in frozen(document)[-1]


def test_new_layers_may_start_frozen_everywhere(tmp_path: Path) -> None:
    h, document, _ = layered(tmp_path)
    h.run("VPLAYER", "N", "Notes, notes2 ,", "N", "x,Walls", "")
    assert all({"Notes", "notes2"} <= each for each in frozen(document))
    assert document.get_layer_by_name("x") is None, "one of them was there"
    assert "Layer Walls is there already." in h.messages()


def test_it_says_which_are_frozen(tmp_path: Path) -> None:
    h, document, ids = layered(tmp_path)
    first, second = (viewport.id for viewport in viewports(document))
    document.freeze_layers_in([first], list(ids.values()), False)
    document.freeze_layers_in([second], [ids["Walls"], ids["Axes"]], True)
    h.session.select(document, (first, second))
    h.run("VPLAYER", "?", "")
    assert h.messages()[-3:] == [
        "Layers frozen in viewport 1: none of them",
        "Layers frozen in viewport 2: Axes, Walls",
        "Layers frozen in new viewports: none of them",
    ]


def test_a_name_nobody_has_and_the_model_are_refused(tmp_path: Path) -> None:
    h, document, _ = layered(tmp_path)
    before = document.version
    h.run("VPLAYER", "F", "nothing*", "")
    assert "No layer is called nothing*." in h.messages() and document.version == before
    h.session.show_layout(document, None)
    h.run("VPLAYER")
    assert h.runner.active is None
    assert "layout" in h.messages()[-1]


def test_names_have_wildcards_in_any_case(tmp_path: Path) -> None:
    _, document, _ = layered(tmp_path)
    assert {layer.name for layer in layers_named(document, "WALL?, ax*")} == {"Walls", "Axes"}
    assert layers_named(document, " , ") == []


# From an object or an outline


def test_one_is_clipped_to_an_object(tmp_path: Path) -> None:
    h, document = on_sheet(tmp_path)
    circle, _ = document.add_circle((60, 60), 40)
    line, _ = document.add_line((10, 200), (60, 200))
    h.run("MVIEW", "O")
    h.runner.answer_entity(line, (30, 200))
    assert h.runner.active == "MVIEW" and "closed" in h.messages()[-1]
    h.runner.answer_entity(circle, (100, 60))
    made = last(document)
    assert h.runner.active is None and made.boundary == circle
    assert frame(made) == (20, 20, 100, 100) and made.locked
    # 10 m in 80 mm: 1:125, or the nearest in use.
    assert made.reduction is not None and 10_000 / made.reduction <= 80.0001
    assert edges(document) == [(made.id, circle)]
    assert set(h.session.selection(document)) == {made.id, circle}
    h.run("U")
    assert len(viewports(document)) == 1 and edges(document) == []
    assert document.get_entity(circle).geometry == CadCircle((60, 60), 40)


def test_an_outline_is_drawn_for_it(tmp_path: Path) -> None:
    h, document = on_sheet(tmp_path)
    before = len(document.get_entities())
    h.run("MVIEW", "P", "10,10", "110,10", "")
    assert h.runner.active == "MVIEW" and "three points" in h.messages()[-1]
    for text in ("110,90", "200,200", "U", ""):
        h.runner.execute(text)
    made = last(document)
    assert h.runner.active is None and made.boundary is not None
    assert len(document.grips([made.boundary])) == 3, "three corners"
    assert frame(made) == (10, 10, 110, 90)
    h.run("U")
    assert len(document.get_entities()) == before, "the outline and its viewport are one step"


def test_escape_leaves_nothing_of_the_outline(tmp_path: Path) -> None:
    h, document = on_sheet(tmp_path)
    before = len(document.get_entities())
    h.run("MVIEW", "P", "10,10", "110,10", "110,90")
    assert len(document.get_entities()) > before, "it is seen while it is drawn"
    h.runner.cancel()
    assert len(document.get_entities()) == before and len(viewports(document)) == 1
    h.run("MVIEW", "P", "10,10", "50,10", "90,10", "")
    assert len(document.get_entities()) == before and "nothing inside" in h.messages()[-1]


def test_pline_still_ends_open(tmp_path: Path) -> None:
    h, document = on_sheet(tmp_path)
    h.run("PLINE", "10,10", "110,10", "110,90", "")
    drawn = document.get_entities()[-1].id
    assert len(document.grips([drawn])) == 3 and not document.can_be_edge(drawn), "open"


def test_its_unit_is_asked_too(tmp_path: Path) -> None:
    h, document = on_sheet(tmp_path)
    without_unit(document)
    circle, _ = document.add_circle((60, 60), 40)
    h.run("MVIEW", "O")
    h.runner.answer_entity(circle, (100, 60))
    assert h.runner.active == "MVIEW" and len(viewports(document)) == 1
    h.runner.execute("M")
    assert last(document).boundary == circle and last(document).locked


def test_the_looks_of_the_layers_go_back(tmp_path: Path) -> None:
    h, document, ids = layered(tmp_path)
    second = viewports(document)[1].id
    document.freeze_layers_in([second], [ids["Walls"]], True)
    h.session.select(document, (second,))
    h.run("MVIEW", "LA", "N")
    assert "look" not in h.messages()[-1]
    h.run("MVIEW", "LA", "")
    assert h.messages()[-1] == "The layers look as in the drawing; those frozen stay frozen."
    assert "Walls" in frozen(document)[1]


# A viewport and its edge are one thing


@pytest.mark.parametrize("which", [0, 1])
def test_a_viewport_and_its_edge_are_selected_together(tmp_path: Path, which: int) -> None:
    h, document = on_sheet(tmp_path)
    circle, _ = document.add_circle((60, 60), 40)
    pair = (document.add_clipped_viewport(circle)[0], circle)
    h.session.select(document, (pair[which],))
    assert set(h.session.selection(document)) == set(pair)
    h.run("MOVE", "0,0", "100,0")
    assert document.get_entity(circle).geometry == CadCircle((160, 60), 40)
    assert last(document).center == pytest.approx((160, 60)), "moved once"
    h.session.select(document, pair)
    h.session.deselect(document, (pair[1 - which],))
    assert h.session.selection(document) == ()
    h.session.select(document, (pair[which],))
    h.run("ERASE")
    assert edges(document) == [] and len(viewports(document)) == 1


def test_it_is_kept_by_the_file(tmp_path: Path) -> None:
    h, document = on_sheet(tmp_path)
    h.run("MVIEW", "P", "10,10", "110,10", "110,90", "")
    walls, _ = document.create_layer("Walls")
    document.freeze_layers_in([last(document).id], [walls], True)
    for kind in ("dwg", "dxf"):
        path = tmp_path / f"kept.{kind}"
        h.session.save(document, path)
        again = CadApplication().open_document(path)
        assert len(edges(again)) == 1
        kept = again.layout_viewports(again.layouts[0].id)[-1]
        name = again.get_layer_by_name("Walls")
        assert name is not None and name.id in kept.frozen_layers
        assert frame(kept) == (10, 10, 110, 90)
