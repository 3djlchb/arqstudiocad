"""BOUNDARY (ADR 0066 D5, delivery 5a): AutoCAD's -BOUNDARY prompts and
report, a closed polyline or a region round each point picked, the islands
inside, the objects kept, one undo step, and the ways in: Draw > Boundary
and the slide-out panel of Home's Draw group."""

from pytestqt.qtbot import QtBot
from test_commands import SELECT_OBJECTS, Harness, harness
from ui_fakes import QuietUi, Zooms

from arqstudiocad.commands import BoundaryState
from arqstudiocad.core import CadDocument
from arqstudiocad.events import CommandCancelled, CommandFinished
from arqstudiocad.i18n import set_language
from arqstudiocad.ui.main_window import MainWindow

PICK = "Pick internal point [Advanced options(A)]:"


def drawing() -> tuple[Harness, CadDocument]:
    """A 4 x 4 square of lines with a circle inside, and a lone line."""
    h = harness()
    h.session.new_document()
    document = h.session.active
    assert document is not None
    for start, end in (((0, 0), (4, 0)), ((4, 0), (4, 4)), ((4, 4), (0, 4)), ((0, 4), (0, 0))):
        document.add_line(start, end)
    document.add_circle((2, 2), 1)
    document.add_line((10, 0), (12, 0))
    return h, document


def kinds(document: CadDocument) -> list[str]:
    return sorted(e.kind for e in document.get_entities())


def test_a_point_inside_makes_the_loop_and_its_island_as_polylines() -> None:
    h, document = drawing()
    steps = len(list(document.undo_history))
    h.run("-BOUNDARY")
    assert h.prompts()[-1] == PICK
    h.run("2,0.5")
    assert h.messages()[-2:] == ["Analyzing the selected data...", "Analyzing internal islands..."]
    assert h.prompts()[-1] == PICK, "another point, until Enter"
    h.run("")
    assert h.messages()[-1] == "BOUNDARY created 2 polylines"
    made = [e for e in document.get_entities() if e.kind == "LWPOLYLINE"]
    assert len(made) == 2
    assert kinds(document).count("LINE") == 5, "the objects are kept"
    assert h.of(CommandFinished)[-1].name == "-BOUNDARY"
    assert len(list(document.undo_history)) == steps + 1
    assert list(document.undo_history)[-1] == "BOUNDARY"
    h.run("UNDO")
    assert kinds(document) == ["CIRCLE", "LINE", "LINE", "LINE", "LINE", "LINE"]


def test_a_point_outside_says_so_and_enter_makes_nothing() -> None:
    h, document = drawing()
    steps = list(document.undo_history)
    h.run("BO", "9,9")
    assert h.messages()[-1] == "No closed boundary was found around that point."
    assert h.prompts()[-1] == PICK
    h.run("")
    assert h.messages()[-1] == "BOUNDARY created 0 polylines"
    assert list(document.undo_history) == steps, "no undo step"


def test_the_advanced_options_are_autocad_s_and_are_kept() -> None:
    h, document = drawing()
    h.run("-BO", "A")
    assert h.prompts()[-1] == (
        "Enter an option [Boundary set(B)/Island detection(I)/Object type(O)]:"
    )
    h.run("I")
    assert h.prompts()[-1] == "Do you want island detection? [Yes(Y)/No(N)] <Y>:"
    h.run("N")
    assert h.prompts()[-1] == PICK, "back to the points"
    h.run("A", "O")
    assert h.prompts()[-1] == "Enter type of boundary object [Region(R)/Polyline(P)] <P>:"
    h.run("R", "2,0.5")
    assert h.messages()[-1] == "Analyzing the selected data...", "no islands looked for"
    h.run("")
    assert h.messages()[-1] == "BOUNDARY created 1 region"
    assert kinds(document).count("REGION") == 1
    h.run("-BOUNDARY", "A", "O")
    assert h.prompts()[-1].endswith("<R>:"), "the options asked last"
    h.run("R", "A", "I")
    assert h.prompts()[-1].endswith("<N>:")
    h.run("Y", "2,2", "")
    assert h.messages()[-1] == "BOUNDARY created 1 region", "the circle, an object type kept"


def test_a_new_boundary_set_bounds_with_its_objects_only() -> None:
    h, document = drawing()
    circle = next(e.id for e in document.get_entities() if e.kind == "CIRCLE")
    h.run("-BOUNDARY", "A", "B")
    assert h.prompts()[-1] == "Specify candidate set for boundary [New(N)/Everything(E)] <E>:"
    h.run("N")
    assert h.prompts()[-1] == SELECT_OBJECTS
    h.session.select(document, [circle])
    h.run("")
    assert h.prompts()[-1] == PICK
    h.run("2,0.5")
    assert h.messages()[-1] == "No closed boundary was found around that point.", "no square"
    h.run("2,2", "")
    assert h.messages()[-1] == "BOUNDARY created 1 polyline"
    h.run("-BOUNDARY", "A", "B", "E", "2,0.5", "")
    assert h.messages()[-1] == "BOUNDARY created 2 polylines", "everything again"


def test_draw_offers_boundary_before_region(qtbot: QtBot) -> None:
    window = MainWindow(ui=QuietUi())
    qtbot.addWidget(window)
    actions = window._draw_menu.actions()
    found = window.command_actions["BOUNDARY"]
    # After the points, with HATCH between them (ADR 0070 D4).
    assert actions.index(found) == actions.index(window._point_menu.menuAction()) + 2
    assert actions.index(window.command_actions["REGION"]) == actions.index(found) + 1
    assert (found.text(), found.statusTip()) == ("Boun&dary…", "BOUNDARY")


def test_boundary_is_contorno_in_spanish() -> None:
    h = harness()
    set_language("es")
    try:
        found = {n: h.runner.registry.find(n) for n in ("CONTORNO", "-CONTORNO", "BO", "-BO")}
        assert {n: c.name if c else None for n, c in found.items()} == {
            "CONTORNO": "BOUNDARY",
            "-CONTORNO": "-BOUNDARY",
            "BO": "BOUNDARY",
            "-BO": "-BOUNDARY",
        }
    finally:
        set_language("en")


def test_the_boundary_set_is_what_the_view_shows_in_plan() -> None:
    # The view shows x from -25 to 35, y from -14 to 26 (Zooms' frame).
    view = Zooms()
    h = harness(QuietUi(zooms=view))
    h.session.new_document()
    document = h.session.active
    assert document is not None
    for x in (0, 100):
        document.add_polyline([((x, 0), 0), ((x + 4, 0), 0), ((x + 4, 4), 0), ((x, 4), 0)], True)
    h.run("-BOUNDARY", "102,2")
    assert h.messages()[-1] == "No closed boundary was found around that point.", "unseen"
    h.run("2,2", "")
    assert h.messages()[-1] == "BOUNDARY created 1 polyline"
    view.set_view("front")
    h.run("-BOUNDARY", "102,2", "")
    assert h.messages()[-1] == "BOUNDARY created 1 polyline", "not in plan: everything"


def dialog_drawing(*answers: object) -> tuple[Harness, CadDocument, QuietUi]:
    """drawing()'s objects, with a Boundary Creation dialog answering
    ``answers`` in turn."""
    ui = QuietUi(boundary_dialog=list(answers))  # type: ignore[arg-type]
    h = harness(ui)
    h.session.new_document()
    document = h.session.active
    assert document is not None
    for start, end in (((0, 0), (4, 0)), ((4, 0), (4, 4)), ((4, 4), (0, 4)), ((0, 4), (0, 0))):
        document.add_line(start, end)
    document.add_circle((2, 2), 1)
    document.add_line((10, 0), (12, 0))
    return h, document, ui


def test_boundary_shows_the_dialog_and_pick_points_asks_without_options() -> None:
    h, document, ui = dialog_drawing(("pick_points", {"regions": True}))
    steps = len(list(document.undo_history))
    h.run("BOUNDARY")
    assert ui.boundary_shown == [BoundaryState()], "islands on, polylines, the viewport"
    assert h.prompts()[-1] == "Pick internal point:", "no Advanced options in the dialog's"
    h.run("2,0.5", "")
    assert h.messages()[-1] == "BOUNDARY created 2 regions", "the dialog's object type"
    assert len(list(document.undo_history)) == steps + 1
    assert h.of(CommandFinished)[-1].name == "BOUNDARY"
    h.run("-BOUNDARY", "A", "O")
    assert h.prompts()[-1].endswith("<R>:"), "the dialog's choice, -BOUNDARY's too"


def test_cancel_changes_nothing_and_ok_keeps_the_options() -> None:
    h, document, ui = dialog_drawing(None, ("ok", {"islands": False}), None)
    steps = list(document.undo_history)
    h.run("BO")
    assert h.of(CommandCancelled)[-1].name == "BOUNDARY", "cancelled, not finished"
    assert not h.of(CommandFinished)
    assert list(document.undo_history) == steps
    h.run("BO")
    assert list(document.undo_history) == steps, "OK alone makes nothing"
    h.run("BO")
    assert ui.boundary_shown[-1] == BoundaryState(islands=False), "OK kept island detection"


def test_new_selects_the_set_and_opens_the_dialog_again() -> None:
    h, document, ui = dialog_drawing(("new_set", {}), ("pick_points", {}))
    circle = next(e.id for e in document.get_entities() if e.kind == "CIRCLE")
    h.run("BOUNDARY")
    assert h.prompts()[-1] == SELECT_OBJECTS
    h.session.select(document, [circle])
    h.run("")
    assert ui.boundary_shown[-1] == BoundaryState(existing=True, has_set=True)
    h.run("2,0.5")
    assert h.messages()[-1] == "No closed boundary was found around that point.", "no square"
    h.run("2,2", "")
    assert h.messages()[-1] == "BOUNDARY created 1 polyline"


def test_the_current_viewport_set_aside_keeps_the_existing_one() -> None:
    h, document, ui = dialog_drawing(
        ("new_set", {}), ("pick_points", {"existing": False}), ("ok", {})
    )
    circle = next(e.id for e in document.get_entities() if e.kind == "CIRCLE")
    h.run("BOUNDARY")
    h.session.select(document, [circle])
    h.run("", "2,0.5", "")
    assert h.messages()[-1] == "BOUNDARY created 2 polylines", "the viewport: everything"
    h.run("BOUNDARY")
    assert ui.boundary_shown[-1] == BoundaryState(existing=False, has_set=True)


def test_select_objects_makes_each_closed_object_s_boundary() -> None:
    h, document, _ = dialog_drawing(("select_objects", {}))
    circle = next(e.id for e in document.get_entities() if e.kind == "CIRCLE")
    lone = [e.id for e in document.get_entities() if e.kind == "LINE"][-1]
    steps = len(list(document.undo_history))
    h.run("BOUNDARY")
    assert h.prompts()[-1] == SELECT_OBJECTS
    h.session.select(document, [circle, lone])
    h.run("")
    assert h.messages()[-2:] == [
        "1 open or unsupported object rejected.",
        "BOUNDARY created 1 polyline",
    ]
    assert kinds(document).count("LWPOLYLINE") == 1 and "CIRCLE" in kinds(document)
    assert len(list(document.undo_history)) == steps + 1
    h.run("UNDO")
    assert "LWPOLYLINE" not in kinds(document)


def test_objects_rejected_are_said_in_the_plural_and_nothing_is_made() -> None:
    h, document, _ = dialog_drawing(("select_objects", {"regions": True}))
    lines = [e.id for e in document.get_entities() if e.kind == "LINE"][:2]
    steps = list(document.undo_history)
    h.run("BOUNDARY")
    h.session.select(document, lines)
    h.run("")
    assert h.messages()[-2:] == [
        "2 open or unsupported objects rejected.",
        "BOUNDARY created 0 regions",
    ]
    assert list(document.undo_history) == steps
