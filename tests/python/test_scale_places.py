"""Where annotative objects are at each of their scales (ADR 0073 D6, delivery
6): their grips, which move them at the one they are seen at, ANNORESET, and
their other places, dashed."""

from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace
from typing import cast

import pytest
from annotation_samples import Places, annotated_file
from pytestqt.qtbot import QtBot
from test_layouts_window import make_window
from test_object_scales import Notes, ids_of

from arqstudiocad.annotation_scales import change_annotations
from arqstudiocad.commands.grips import GRIP_LIMIT, grip_edit, shown_grips
from arqstudiocad.core import CadApplication, CadDocument, CadGrip, CadPlacesReset
from arqstudiocad.events import DocumentChanged
from arqstudiocad.scale_places import reset_text
from arqstudiocad.ui.main_window import MainWindow
from arqstudiocad.ui.overlay import Overlay, Stroke
from arqstudiocad.ui.viewport import Viewport

type Point = tuple[float, float]

BOTH = ("1:50", "1:100")
NOTE: dict[str, Places] = {"both": {50: (0.0, 1.0), 100: (0.0, 3.0)}}


def places(document: CadDocument, entity_id: int) -> list[Point]:
    """Where its grip is at 1:50 and at 1:100; the current scale stays."""
    current = document.annotations.current.name
    found = []
    for scale in BOTH:
        document.annotations.set_current(scale)
        (grip,) = document.grips([entity_id])
        found.append(grip.point)
    document.annotations.set_current(current)
    return found


@pytest.fixture
def notes(tmp_path: Path) -> Notes:
    return Notes(tmp_path)


def take(h: Notes, entity_id: int) -> CadGrip:
    """Selects the object and takes it by its grip."""
    h.select(entity_id)
    (grip,) = shown_grips(h.session, h.document)
    h.runner.start(grip_edit(grip))
    return grip


# Moved by their grips


@pytest.mark.parametrize(
    ("scale", "keys", "there"),
    [
        ("1:50", ["2,2"], [(2.0, 2.0), (0.0, 3.0)]),
        ("1:100", ["2,2"], [(0.0, 1.0), (2.0, 2.0)]),
        # Enter goes on to Move, which does the same.
        ("1:100", ["", "2,2"], [(0.0, 1.0), (2.0, 2.0)]),
    ],
)
def test_a_grip_moves_the_scale_that_is_seen(
    notes: Notes, scale: str, keys: list[str], there: list[Point]
) -> None:
    h = notes
    h.document.annotations.set_current(scale)
    steps = len(h.document.undo_history)
    grip = take(h, h.both)
    assert grip.point == ((0.0, 1.0) if scale == "1:50" else (0.0, 3.0))
    for key in keys:
        h.runner.execute(key)
    assert h.runner.active is None
    assert places(h.document, h.both) == there
    assert h.document.undo_history[steps:] == ["GRIP"]
    changed = [e.changes for e in h.events if isinstance(e, DocumentChanged)][-1]
    assert changed.modified == (h.both,)
    h.run("UNDO")
    assert places(h.document, h.both) == [(0.0, 1.0), (0.0, 3.0)]


def test_a_copy_goes_whole_and_move_takes_them_all(notes: Notes) -> None:
    h = notes
    take(h, h.both)
    h.runner.execute("C")
    h.runner.execute("4,1")
    h.runner.execute("")
    copy = max(e.id for e in h.document.get_entities())
    assert copy not in (h.both, h.one)
    assert places(h.document, copy) == [(4.0, 1.0), (4.0, 3.0)]
    assert places(h.document, h.both) == [(0.0, 1.0), (0.0, 3.0)]
    # With Move's Copy too.
    take(h, h.both)
    for key in ("", "C", "0,11", ""):
        h.runner.execute(key)
    copy = max(e.id for e in h.document.get_entities())
    assert places(h.document, copy) == [(0.0, 11.0), (0.0, 13.0)]
    h.select(h.both)
    h.run("MOVE", "0,0", "10,0")
    assert places(h.document, h.both) == [(10.0, 1.0), (10.0, 3.0)]


@pytest.mark.parametrize("kind", ["dwg", "dxf"])
def test_each_place_is_kept_in_the_file(notes: Notes, tmp_path: Path, kind: str) -> None:
    h = notes
    h.document.annotations.set_current("1:100")
    h.document.annotations.move_where_seen([h.both, h.one], (1.0, 0.5))
    path = tmp_path / f"placed.{kind}"
    h.session.app.save_document(h.document.id, path)
    again = CadApplication().open_document(path)
    ids = ids_of(again)
    assert places(again, ids["both"]) == [(0.0, 1.0), (1.0, 3.5)]
    assert places(again, ids["one"]) == [(6.0, 1.5), (6.0, 1.5)], "its only one"


# ANNORESET


def test_they_are_put_together_where_they_are_seen(notes: Notes) -> None:
    h = notes
    steps = len(h.document.undo_history)
    h.document.annotations.set_current("1:100")
    h.select(h.both, h.one)
    h.run("ANNORESET")
    assert h.messages()[-1] == "In one place at all their scales: 1."
    assert places(h.document, h.both) == [(0.0, 3.0), (0.0, 3.0)]
    changed = [e.changes for e in h.events if isinstance(e, DocumentChanged)][-1]
    assert changed.modified == (h.both,), "the views are told"
    assert h.session.selection(h.document) == (h.both, h.one), "still selected"
    h.run("ANNORESET")
    assert h.messages()[-1] == "They were in one place at all their scales already."
    assert h.document.undo_history[steps:] == ["ANNORESET"], "one step, none for nothing"
    h.run("UNDO")
    assert places(h.document, h.both) == [(0.0, 1.0), (0.0, 3.0)]


def test_what_it_cannot_put_together_is_said(notes: Notes) -> None:
    h = notes
    line = h.line((0.0, 0.0), (1.0, 0.0))
    h.select(line)
    h.run("ANNORESET")
    assert h.messages()[-1] == "They are not annotative: make them so in Properties."
    reset = h.document.annotations.reset_places([h.both, line])
    assert (reset.moved, reset.together, reset.unable, reset.locked) == (1, 1, 0, 0)
    assert reset.changes.modified == (h.both,)
    some = SimpleNamespace(moved=2, together=1, unable=3)
    assert reset_text(cast(CadPlacesReset, some)) == (
        "In one place at all their scales: 2. Left as they are: 3. Leaders, hatches "
        "and some dimensions are not moved at one scale yet."
    )


def test_on_the_paper_there_is_no_scale_to_put_them_at(tmp_path: Path) -> None:
    h = Notes(tmp_path)
    sheet = h.document.annotations
    assert sheet.other_places([h.both])
    h.document.bring_to_front(h.document.layouts[0].id)
    assert not sheet.other_places([h.both])
    steps = h.document.undo_history
    h.run("ANNORESET")
    assert h.messages()[-1].startswith("On the paper there is no current scale")
    assert h.document.undo_history == steps


# In the window


@pytest.fixture
def window(qtbot: QtBot, tmp_path: Path) -> Iterator[MainWindow]:
    window = make_window(qtbot)
    document = window.session.open_document(annotated_file(tmp_path, NOTE))
    document.annotations.set_current("1:50")
    yield window
    document.close()


def parts(window: MainWindow) -> tuple[CadDocument, Viewport, int]:
    document = window.session.active
    assert document is not None
    viewport = window._shown_viewport()
    assert viewport is not None
    return document, viewport, ids_of(document)["both"]


def dashed(viewport: Viewport) -> list[Stroke]:
    out: Overlay = viewport.overlay()
    return [i for i in out.items if isinstance(i, Stroke) and i.dashed]


def test_the_other_places_are_dashed_while_it_is_selected(window: MainWindow) -> None:
    document, viewport, both = parts(window)
    assert not dashed(viewport)
    window.session.select(document, [both])
    (box,) = dashed(viewport)
    ratio = viewport.devicePixelRatioF()
    _, y = viewport.view.to_screen(0.0, 3.0)
    assert max(p[1] for p in box.points) == pytest.approx(y / ratio, abs=1.0)
    # At the other scale it is the other one, and its grip is there.
    window.runner.execute("CANNOSCALE")
    window.runner.execute("1:100")
    (box,) = dashed(viewport)
    _, y = viewport.view.to_screen(0.0, 1.0)
    assert max(p[1] for p in box.points) == pytest.approx(y / ratio, abs=1.0)
    assert [grip.point for grip in viewport.grips] == [(0.0, 3.0)]
    # The status bar's scale, which is no command.
    change_annotations(window.session, document, lambda seen: seen.set_current("1:50"))
    assert [grip.point for grip in viewport.grips] == [(0.0, 1.0)]
    # Another command, which moves them all, hides them.
    window.runner.execute("MOVE")
    assert not dashed(viewport)
    window.runner.cancel()
    window.session.clear_selection(document)
    assert not dashed(viewport)


def test_they_stay_while_a_grip_is_dragged_and_follow_what_changes(window: MainWindow) -> None:
    document, viewport, both = parts(window)
    window.session.select(document, [both])
    before = dashed(viewport)
    window._edit_grip(viewport.grips[0])
    assert dashed(viewport)[: len(before)] == before
    window.runner.execute("0,3")
    assert window.runner.active is None and dashed(viewport) == before
    window.command_actions["ANNORESET"].trigger()
    assert places(document, both) == [(0.0, 3.0), (0.0, 3.0)]
    window.command_actions["UNDO"].trigger()
    window.command_actions["UNDO"].trigger()
    assert [grip.point for grip in viewport.grips] == [(0.0, 1.0)]


def test_they_are_painted_when_they_change(
    window: MainWindow, monkeypatch: pytest.MonkeyPatch
) -> None:
    document, viewport, both = parts(window)
    painted: list[bool] = []
    monkeypatch.setattr(viewport, "update", lambda: painted.append(True))
    shown = document.annotations.other_places([both])
    viewport.show_other_places(shown)
    viewport.show_other_places(shown)
    assert painted == [True], "once"
    viewport.show_other_places(None)
    assert len(painted) == 2


def test_too_many_objects_show_neither(window: MainWindow) -> None:
    document, viewport, both = parts(window)
    more = [document.add_text("x", (n, 0.0), 0.1, 0.0)[0] for n in range(GRIP_LIMIT)]
    window.session.select(document, [both, *more[:-1]])
    assert dashed(viewport)
    window.session.select(document, [both, *more])
    assert not dashed(viewport) and not viewport.grips
