"""Dimensions in the Properties panel and MATCHPROP (ADR 0059 delivery 3c):
the style, the user text, the text position, the measurement and the
overrides the maintainer chose (2026-12-15), each edit one undo step."""

import pytest
from PySide6.QtWidgets import QComboBox
from pytestqt.qtbot import QtBot
from test_panels import property_item
from ui_fakes import QuietUi

from arqstudiocad.core import CadApplication, CadDocument
from arqstudiocad.events import CommandMessage
from arqstudiocad.ui.main_window import MainWindow


@pytest.fixture
def window(qtbot: QtBot) -> MainWindow:
    ui = QuietUi()
    w = MainWindow(ui=ui)
    ui.panel_for = w.show_panel
    qtbot.addWidget(w)
    w.resize(1100, 700)
    w.show()
    qtbot.waitExposed(w)
    return w


def drawn(window: MainWindow) -> tuple[CadDocument, int]:
    """A new drawing with one dimension, 100 long, selected."""
    window.runner.execute("NEW")
    document = window.session.active
    assert document is not None
    (dim,), _ = document.add_dimension((0.0, 0.0), (100.0, 30.0), (50.0, 60.0))
    window.session.select(document, [dim])
    return document, dim


def rows(window: MainWindow) -> dict[str, str]:
    return dict(window.properties_panel.rows())


def sections(window: MainWindow) -> list[str]:
    return [title for title, _ in window.properties_panel.grid.sections()]


def choose(window: MainWindow, name: str, label: str) -> None:
    combo = window.properties_panel.grid.tree.itemWidget(property_item(window, name), 1)
    assert isinstance(combo, QComboBox), name
    index = combo.findText(label)
    assert index >= 0, f"{name}: no {label}"
    combo.setCurrentIndex(index)


def test_a_dimension_shows_its_style_text_and_overrides(window: MainWindow) -> None:
    document, dim = drawn(window)
    assert sections(window)[1:4] == ["Dimension", "Lines & Arrows", "Dimension text"]
    shown = rows(window)
    assert shown["Dim style"] == "ISO-25"
    assert shown["Dim scale overall"] == "1"
    assert shown["Measurement"] == "100.0000"
    assert shown["Text override"] == ""
    assert (shown["Text pos X"], shown["Text pos Y"]) == ("50.0000", "62.0833")
    assert shown["Precision"] == "0.00", "ISO-25's DIMDEC 2"
    assert (shown["Arrow 1"], shown["Arrow 2"]) == ("Closed filled", "Closed filled")
    assert (shown["Ext line 1"], shown["Ext line 2"]) == ("On", "On")
    assert (shown["Arrow size"], shown["Text height"]) == ("2.5000", "2.5000")
    assert shown["Vertical position"] == "Above"
    assert shown["Text movement"] == "Keep dim line with text"
    # A line selected with it hides the dimension's sections.
    line, _ = document.add_line((0, -10), (10, -10))
    window.session.select(document, [dim, line])
    assert "Dimension" not in sections(window)


def test_two_dimensions_that_differ_show_varies(window: MainWindow) -> None:
    document, dim = drawn(window)
    (other,), _ = document.add_dimension((0.0, 100.0), (40.0, 100.0), (20.0, 110.0))
    document.set_dimension_property([other], "text_height", 5.0)
    window.session.clear_selection(document)
    window.session.select(document, [dim, other])
    shown = rows(window)
    assert shown["Text height"] == "*Varies*"
    assert shown["Measurement"] == "*Varies*"
    assert shown["Arrow size"] == "2.5000", "the same in both"
    # A change given to both makes them the same, in one step.
    steps = len(document.undo_history)
    property_item(window, "Text height").setText(1, "3")
    found = [document.dimension(i) for i in (dim, other)]
    assert [d.text_height if d else None for d in found] == [3.0, 3.0]
    assert len(document.undo_history) == steps + 1
    assert rows(window)["Text height"] == "3.0000"


def test_each_override_is_one_undo_step_and_drawn(window: MainWindow) -> None:
    document, dim = drawn(window)
    top = document.get_entity(dim).bounds
    assert top is not None
    steps = len(document.undo_history)
    property_item(window, "Dim scale overall").setText(1, "2")
    scaled = document.dimension(dim)
    assert scaled is not None and scaled.scale == 2.0
    assert document.undo_history[-1] == "PROPERTIES"
    grown = document.get_entity(dim).bounds
    assert grown is not None and grown.max[1] > top.max[1], "its text drawn twice as big"
    property_item(window, "Arrow size").setText(1, "4")
    property_item(window, "Text override").setText(1, "<> mm")
    choose(window, "Precision", "0.0")
    choose(window, "Arrow 1", "Open")
    choose(window, "Arrow 2", "Architectural tick")
    choose(window, "Ext line 2", "Off")
    choose(window, "Vertical position", "Centered")
    choose(window, "Text movement", "Move text, add leader")
    found = document.dimension(dim)
    assert found is not None
    assert (found.arrow_size, found.text, found.decimals) == (4.0, "<> mm", 1)
    assert found.arrows == ("_OPEN", "_ARCHTICK")
    assert found.extension_lines == (True, False)
    assert (found.text_above, found.text_movement) == (0, 1)
    assert len(document.undo_history) == steps + 9
    shown = rows(window)
    assert (shown["Arrow 1"], shown["Ext line 2"]) == ("Open", "Off")
    for _ in range(9):
        window.runner.execute("UNDO")
    found = document.dimension(dim)
    assert found is not None
    assert (found.scale, found.arrows, found.text) == (1.0, ("", ""), None)


def test_the_text_position_moves_the_text(window: MainWindow) -> None:
    document, dim = drawn(window)
    property_item(window, "Text pos X").setText(1, "70")
    found = document.dimension(dim)
    assert found is not None and found.text_position[0] == pytest.approx(70.0)
    assert document.undo_history[-1] == "PROPERTIES"
    property_item(window, "Text pos Y").setText(1, "80")
    found = document.dimension(dim)
    assert found is not None and found.text_position[1] == pytest.approx(80.0)
    assert rows(window)["Text pos Y"] == "80.0000"
    window.runner.execute("UNDO")
    found = document.dimension(dim)
    assert found is not None and found.text_position[1] == pytest.approx(62.0833, abs=1e-4)


def test_a_value_typed_wrong_is_said_and_changes_nothing(window: MainWindow) -> None:
    document, dim = drawn(window)
    said: list[str] = []
    window.session.bus.subscribe(CommandMessage, lambda e: said.append(e.text))
    steps = len(document.undo_history)
    property_item(window, "Text height").setText(1, "tall")
    assert said[-1] == "Error: tall is not a number."
    property_item(window, "Dim scale overall").setText(1, "-1")
    assert said[-1].startswith("Error: ")
    assert len(document.undo_history) == steps
    found = document.dimension(dim)
    assert found is not None and (found.text_height, found.scale) == (2.5, 1.0)
    assert rows(window)["Text height"] == "2.5000", "shown as it was"


def test_matchprop_gives_a_dimension_its_style_and_overrides() -> None:
    document = CadApplication().create_document("dimension-match")
    (source,), _ = document.add_dimension((0.0, 0.0), (100.0, 0.0), (50.0, 10.0))
    (target,), _ = document.add_dimension((0.0, 50.0), (40.0, 50.0), (20.0, 60.0))
    document.set_dimension_property([source], "arrow_size", 5.0)
    document.set_dimension_property([source], "arrow1", "_DOT")
    document.set_dimension_property([source], "text", "<> cm")
    changed, _, _ = document.match_properties(source, [target], ["color"])
    assert changed == 0, "Dimension not chosen"
    changed, _, _ = document.match_properties(source, [target], ["dimension"])
    assert changed == 1
    found = document.dimension(target)
    assert found is not None
    assert (found.arrow_size, found.arrows[0]) == (5.0, "_DOT")
    assert found.text is None, "the user text stays its own"
    assert found.measurement == pytest.approx(40.0)
