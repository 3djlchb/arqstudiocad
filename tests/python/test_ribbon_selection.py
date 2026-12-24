"""The ribbon's layer, color, lineweight and linetype lists follow the
selection (ADR 0060 D1): the current values with nothing selected; else
what the selected entities share, which a choice gives them all."""

import pytest
from PySide6.QtGui import QStandardItemModel
from pytestqt.qtbot import QtBot
from test_ribbon_controls import (
    color_control,
    layer_control,
    linetype_control,
    lineweight_control,
)
from test_workspaces import make_window

import arqstudiocad.ui.ribbon_controls as ribbon_controls
from arqstudiocad.core import CadColor, CadDocument
from arqstudiocad.events import CommandMessage
from arqstudiocad.ui.color_picker import ColorPickerDialog
from arqstudiocad.ui.main_window import MainWindow
from arqstudiocad.ui.ribbon_controls import MORE_COLORS, index_of

RED, BLUE = CadColor.from_index(1), CadColor.from_index(5)


@pytest.fixture
def window(qtbot: QtBot) -> MainWindow:
    window = make_window(qtbot)
    document = window.session.new_document()
    window.session.report(document, document.load_linetypes([("DASHED", "__ __", [0.5, -0.25])]))
    return window


def drawing(window: MainWindow) -> CadDocument:
    document = window.session.active
    assert document is not None
    return document


def line(window: MainWindow, y: float = 0.0) -> int:
    document = drawing(window)
    entity_id, changes = document.add_line((0.0, y), (10.0, y))
    window.session.report(document, changes)
    return entity_id


def layer(window: MainWindow, name: str) -> int:
    document = drawing(window)
    layer_id, changes = document.create_layer(name)
    window.session.report(document, changes)
    return layer_id


def said(window: MainWindow) -> list[str]:
    messages: list[str] = []
    window.bus.subscribe(CommandMessage, lambda event: messages.append(event.text))
    return messages


def test_they_show_the_selections_values_and_the_current_ones_without_it(
    window: MainWindow,
) -> None:
    document, session = drawing(window), window.session
    walls = layer(window, "Walls")
    a = line(window)
    session.edit(document, lambda d: d.set_entity_layer([a], walls))
    session.edit(document, lambda d: d.set_entity_color([a], RED))
    session.edit(document, lambda d: d.set_entity_linetype([a], "DASHED"))
    session.edit(document, lambda d: d.set_current_lineweight("0.50 mm"))
    lists = (
        layer_control(window),
        color_control(window),
        linetype_control(window),
        lineweight_control(window),
    )
    current = ["0", "ByLayer", "ByLayer", "0.50 mm"]
    assert [c.currentText() for c in lists] == current
    session.select(document, [a])
    assert [c.currentText() for c in lists] == ["Walls", "Red", "DASHED", "ByLayer"]
    session.clear_selection(document)
    assert [c.currentText() for c in lists] == current


def test_a_choice_gives_the_value_to_them_all_as_one_undo_step(window: MainWindow) -> None:
    document, session = drawing(window), window.session
    walls = layer(window, "Walls")
    ids = [line(window, y) for y in (0.0, 1.0)]
    session.select(document, ids)
    steps = len(document.undo_history)
    color, linetype, layers = color_control(window), linetype_control(window), layer_control(window)
    color.activated.emit(index_of(color, BLUE))
    linetype.activated.emit(linetype.findData("DASHED"))
    layers.activated.emit(layers.findText("Walls"))
    assert len(document.undo_history) == steps + 3
    entities = document.get_entities(ids)
    assert {(e.layer, e.linetype) for e in entities} == {("Walls", "DASHED")}
    assert all(e.color == BLUE for e in entities)
    # What new entities get is as it was.
    assert document.current_layer.id != walls
    assert document.current_color == CadColor.by_layer()
    assert document.current_linetype.casefold() == "bylayer"
    assert (layers.currentText(), color.currentText()) == ("Walls", "Blue")
    window.runner.execute("U")
    assert {e.layer for e in document.get_entities(ids)} == {"0"}


def test_where_they_differ_nothing_shows_and_a_choice_makes_them_equal(
    window: MainWindow,
) -> None:
    document, session = drawing(window), window.session
    a, b = line(window), line(window, 1.0)
    session.edit(document, lambda d: d.set_entity_color([a], RED))
    session.select(document, [a, b])
    color = color_control(window)
    assert color.currentIndex() == -1 and color.currentText() == ""
    assert layer_control(window).currentText() == "0", "they share this one"
    color.activated.emit(0)
    assert [e.color for e in document.get_entities([a, b])] == [CadColor.by_layer()] * 2
    assert color.currentText() == "ByLayer"


def test_the_value_they_have_already_makes_no_undo_step(window: MainWindow) -> None:
    document = drawing(window)
    a = line(window)
    window.session.select(document, [a])
    steps = len(document.undo_history)
    for control in (color_control(window), linetype_control(window), layer_control(window)):
        control.activated.emit(control.currentIndex())
    assert len(document.undo_history) == steps


def test_those_on_a_locked_layer_are_left_and_counted(window: MainWindow) -> None:
    document, session = drawing(window), window.session
    old = layer(window, "Old")
    a, b = line(window), line(window, 1.0)
    session.edit(document, lambda d: d.set_entity_layer([b], old))
    session.edit(document, lambda d: d.set_layer_locked(old, True))
    session.select(document, [a, b])
    messages = said(window)
    color = color_control(window)
    color.activated.emit(index_of(color, RED))
    assert [e.color for e in document.get_entities([a, b])] == [RED, CadColor.by_layer()]
    assert messages == ["1 was on a locked layer."]
    # All of them locked: nothing changes, and it is said.
    session.clear_selection(document)
    session.select(document, [b])
    steps = len(document.undo_history)
    color.activated.emit(index_of(color, RED))
    assert len(document.undo_history) == steps and len(messages) == 2
    assert color.currentText() == "ByLayer"


def test_a_frozen_layer_takes_entities_but_is_never_current(window: MainWindow) -> None:
    document, session = drawing(window), window.session
    old = layer(window, "Old")
    session.edit(document, lambda d: d.set_layer_frozen(old, True))
    a = line(window)
    control = layer_control(window)
    model = control.model()
    assert isinstance(model, QStandardItemModel)
    row = control.findText("Old")
    assert not model.item(row).isEnabled()
    session.select(document, [a])
    assert model.item(row).isEnabled()
    control.activated.emit(row)
    assert document.get_entity(a).layer == "Old"
    session.clear_selection(document)
    assert not model.item(control.findText("Old")).isEnabled()


def test_a_true_color_of_theirs_is_listed_and_the_picker_starts_on_it(
    window: MainWindow, monkeypatch: pytest.MonkeyPatch
) -> None:
    document, session = drawing(window), window.session
    a = line(window)
    own, picked = CadColor.from_rgb(1, 2, 4), CadColor.from_rgb(9, 8, 7)
    session.edit(document, lambda d: d.set_entity_color([a], own))
    session.select(document, [a])
    control = color_control(window)
    assert control.currentData() == own and control.currentText() == "1,2,4"
    started: list[CadColor | None] = []

    class Picker:
        DialogCode = ColorPickerDialog.DialogCode

        def __init__(self, current: CadColor | None, document: object, parent: object) -> None:
            assert document is window.session.active
            started.append(current)

        def exec(self) -> object:
            return self.DialogCode.Accepted

        def selected_color(self) -> CadColor:
            return picked

    monkeypatch.setattr(ribbon_controls, "ColorPickerDialog", Picker)
    control.activated.emit(control.findData(MORE_COLORS))
    assert started == [own]
    assert document.get_entity(a).color == picked
    assert document.current_color == CadColor.by_layer()


def test_bylayer_is_shown_in_the_color_of_their_layer(window: MainWindow) -> None:
    document, session = drawing(window), window.session
    walls = layer(window, "Walls")
    session.edit(document, lambda d: d.set_layer_color(walls, RED))
    a = line(window)
    session.edit(document, lambda d: d.set_entity_layer([a], walls))
    session.select(document, [a])
    shown = color_control(window).itemIcon(0).pixmap(10, 10).toImage().pixelColor(5, 5)
    assert (shown.red(), shown.green(), shown.blue()) == (255, 0, 0)


def test_the_lineweight_list_gives_theirs_and_leaves_the_current_one(window: MainWindow) -> None:
    document, session = drawing(window), window.session
    session.edit(document, lambda d: d.set_current_lineweight("0.50 mm"))
    a, b = line(window), line(window, 1.0)
    session.edit(document, lambda d: d.set_current_lineweight("ByLayer"))
    control = lineweight_control(window)
    session.select(document, [a])
    assert control.currentText() == "0.50 mm" and control.isEnabled()
    session.select(document, [a, b])
    steps = len(document.undo_history)
    control.activated.emit(control.findData("0.25 mm"))
    assert [e.lineweight for e in document.get_entities([a, b])] == ["0.25 mm"] * 2
    assert len(document.undo_history) == steps + 1
    assert control.currentText() == "0.25 mm"
    assert document.current_lineweight == "ByLayer"
    control.activated.emit(control.findData("0.25 mm"))
    assert len(document.undo_history) == steps + 1, "they have it already"
    session.edit(document, lambda d: d.set_entity_lineweight([a], "ByBlock"))
    assert control.currentIndex() == -1, "they differ"
    session.clear_selection(document)
    assert control.currentText() == "ByLayer" and control.isEnabled()


def test_erasing_the_selection_and_changing_drawing_leave_the_current_values(
    window: MainWindow,
) -> None:
    document, session = drawing(window), window.session
    a = line(window)
    session.edit(document, lambda d: d.set_entity_color([a], RED))
    session.select(document, [a])
    control = color_control(window)
    session.new_document()
    assert control.currentText() == "ByLayer", "the drawing in front has no selection"
    session.activate(document)
    assert control.currentText() == "Red"
    window.runner.execute("ERASE")
    assert control.currentText() == "ByLayer"
    window.runner.execute("U")
    assert control.currentText() == "ByLayer"


def test_a_large_mixed_selection_is_read_no_further_than_needed(
    window: MainWindow, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(ribbon_controls, "READ_AT_A_TIME", 2)
    document, session = drawing(window), window.session
    ids = [line(window, float(y)) for y in range(5)]
    session.edit(document, lambda d: d.set_entity_color([ids[4]], RED))
    session.select(document, ids)
    assert color_control(window).currentIndex() == -1, "found in the last part"
    assert layer_control(window).currentText() == "0"
