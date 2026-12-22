"""REGION and DELOBJ (ADR 0066 D4, delivery 4): AutoCAD's prompts and
reports, a region for each closed loop, the objects erased as DELOBJ says,
one undo step, and the ways in: Draw > Region and the slide-out panel of
Home's Draw group."""

from pytestqt.qtbot import QtBot
from test_commands import SELECT_OBJECTS, Harness, harness
from ui_fakes import QuietUi

from arqstudiocad.core import CadDocument
from arqstudiocad.events import CommandFinished
from arqstudiocad.i18n import set_language
from arqstudiocad.ui.main_window import MainWindow


def drawing() -> tuple[Harness, CadDocument]:
    h = harness()
    h.session.new_document()
    document = h.session.active
    assert document is not None
    return h, document


def kinds(document: CadDocument) -> list[str]:
    return sorted(e.kind for e in document.get_entities())


def test_region_makes_one_region_per_loop_and_reports_as_autocad() -> None:
    h, document = drawing()
    square, _ = document.add_polyline([((0, 0), 0), ((4, 0), 0), ((4, 2), 0), ((0, 2), 0)], True)
    circle, _ = document.add_circle((10, 0), 1)
    sides = [
        document.add_line((20, 0), (23, 0))[0],
        document.add_line((23, 0), (20, 3))[0],
        document.add_line((20, 3), (20, 0))[0],
    ]
    lone, _ = document.add_line((30, 0), (31, 0))
    h.run("REGION")
    assert h.prompts()[-1] == SELECT_OBJECTS
    h.session.select(document, [square, circle, *sides, lone])
    h.run("")
    assert h.messages()[-2:] == ["3 loops extracted.", "3 Regions created."]
    assert kinds(document) == ["LINE", "REGION", "REGION", "REGION"], "DELOBJ 1 erases"
    assert list(document.undo_history)[-1] == "REGION"
    assert h.of(CommandFinished)[-1].name == "REGION"
    h.run("UNDO")
    assert kinds(document) == ["CIRCLE", "LINE", "LINE", "LINE", "LINE", "LWPOLYLINE"]


def test_one_region_is_said_in_the_singular() -> None:
    h, document = drawing()
    circle, _ = document.add_circle((0, 0), 1)
    h.session.select(document, [circle])
    h.run("REG")
    assert h.messages()[-2:] == ["1 loop extracted.", "1 Region created."]


def test_objects_that_cross_are_rejected_and_nothing_changes() -> None:
    h, document = drawing()
    bow, _ = document.add_polyline([((0, 0), 0), ((2, 2), 0), ((2, 0), 0), ((0, 2), 0)], True)
    tie, _ = document.add_polyline([((5, 0), 0), ((7, 2), 0), ((7, 0), 0), ((5, 2), 0)], True)
    steps = list(document.undo_history)
    h.session.select(document, [bow, tie])
    h.run("REGION")
    assert h.messages()[-3:] == [
        "2 closed, degenerate or unsupported objects rejected.",
        "0 loops extracted.",
        "0 Regions created.",
    ]
    assert kinds(document) == ["LWPOLYLINE", "LWPOLYLINE"]
    assert list(document.undo_history) == steps, "no undo step"
    h.session.select(document, [bow])
    h.run("REGION")
    assert h.messages()[-3] == "1 closed, degenerate or unsupported object rejected."


def test_delobj_0_keeps_the_objects_and_takes_autocad_s_values() -> None:
    h, document = drawing()
    assert document.delete_objects()
    h.run("DELOBJ")
    assert h.prompts()[-1] == "Enter new value for DELOBJ <1>:"
    h.run("-1")
    assert h.messages()[-1] == "DELOBJ is 0, which keeps the objects, or 1, which erases them."
    h.run("0.5")
    assert h.messages()[-1].startswith("DELOBJ is 0")
    h.run("0")
    assert not document.delete_objects()
    assert list(document.undo_history)[-1] == "DELOBJ"
    circle, _ = document.add_circle((0, 0), 1)
    h.session.select(document, [circle])
    h.run("REGION")
    assert kinds(document) == ["CIRCLE", "REGION"], "kept"
    h.run("DELOBJ", "3")
    assert document.delete_objects(), "AutoCAD's 3 erases, as 1"
    h.run("DELOBJ")
    assert h.prompts()[-1] == "Enter new value for DELOBJ <1>:"


def test_draw_offers_region_after_the_point_menu(qtbot: QtBot) -> None:
    window = MainWindow(ui=QuietUi())
    qtbot.addWidget(window)
    actions = window._draw_menu.actions()
    region = window.command_actions["REGION"]
    assert region in actions
    assert actions.index(region) == actions.index(window._point_menu.menuAction()) + 1
    assert (region.text(), region.statusTip()) == ("Re&gion", "REGION")


def test_region_and_delobj_keep_their_names_in_spanish() -> None:
    h = harness()
    set_language("es")
    try:
        found = {n: h.runner.registry.find(n) for n in ("REGION", "DELOBJ")}
        assert {n: c.name if c else None for n, c in found.items()} == {
            "REGION": "REGION",
            "DELOBJ": "DELOBJ",
        }
    finally:
        set_language("en")
