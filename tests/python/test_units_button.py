"""The status bar's Units button (ADR 0073 D10, delivery 2): the unit seen
and changed without Drawing Units, in the Model tab and on a sheet, and the
question about it, from the model too."""

from pathlib import Path
from typing import Any

import pytest
from pytestqt.qtbot import QtBot
from test_layout_viewports_window import first
from test_layouts_window import said
from test_layouts_work import UNLOCKED, on_sheet

from arqstudiocad.core import CadDocument, sample_scale, unit_millimetres
from arqstudiocad.i18n import set_language
from arqstudiocad.ui.main_window import MainWindow


def in_units(document: CadDocument, unit: int) -> None:
    document.set_units(document.units.replace(insertion_units=unit))


def unit_of(document: CadDocument) -> tuple[int | None, int]:
    """What was said of its unit, and what it declares."""
    return document.scale_unit, document.units.insertion_units


def in_the_model(window: MainWindow, unit: int) -> CadDocument:
    """A new drawing with a line of 12, in ``unit``."""
    window.session.new_document()
    document = window.session.active
    assert document is not None
    document.add_line((0, 0), (12, 0))
    window.session.set_units(document, document.units.replace(insertion_units=unit))
    return document


def rows(window: MainWindow) -> dict[str, tuple[str, bool]]:
    """The button's list: the text of each row, by its name, and whether it
    is checked."""
    menu = window.units_button.units_menu(window)
    return {a.objectName(): (a.text(), a.isChecked()) for a in menu.actions() if a.objectName()}


def test_a_unit_is_so_long_and_writes_its_scales_so() -> None:
    assert [unit_millimetres(unit) for unit in (4, 5, 6, 0)] == [1.0, 10.0, 1000.0, None]
    assert sample_scale(6) == ("1:100", 1000.0, 100.0) and sample_scale(0) is None


def test_the_button_shows_the_unit_of_the_drawing(qtbot: QtBot, tmp_path: Path) -> None:
    window, document, _, _ = on_sheet(qtbot, tmp_path, **UNLOCKED)
    button = window.units_button
    assert document.units.insertion_units == 6
    assert not button.isHidden() and button.button.text() == "Meters", "on a sheet too"
    other = in_the_model(window, 5)
    assert button.button.text() == "Centimeters"
    window.session.edit(other, lambda d: d.set_scale_unit(6))
    assert button.button.text() == "Meters", "as it was said"
    window.runner.execute("U")
    window.runner.execute("U")
    assert button.button.text() != "Centimeters", "undone"
    for each in list(window.session.documents):
        window.session.close(each)
    assert button.isHidden()


def test_the_list_says_how_a_scale_is_in_each(qtbot: QtBot, tmp_path: Path) -> None:
    window, _, _, _ = on_sheet(qtbot, tmp_path, **UNLOCKED)
    assert rows(window) == {
        "unit:4": ("Millimeters\t1:100 is 1 = 100", False),
        "unit:5": ("Centimeters\t1:100 is 10 = 100", False),
        "unit:6": ("Meters\t1:100 is 1000 = 100", True),
        "unit:2": ('Feet\t1/4" = 1\'-0" is 0.25 = 1', False),
        "unit:1": ('Inches\t1/4" = 1\'-0" is 0.25 = 12', False),
        "unit:ask": ("Choose by the Size of the Model…", False),
        "unit:dialog": ("Drawing Units…", False),
    }
    document = in_the_model(window, 10)
    assert next(iter(rows(window))) == "unit:10" and rows(window)["unit:10"][1], "in yards"
    in_units(document, 0)
    assert not any(checked for _text, checked in rows(window).values())
    window.units_button.button.click()
    assert window.units_button.menu is not None and window.units_button.menu.actions()
    window.units_button.menu.close()


def test_a_unit_chosen_is_the_drawing_s_in_one_step(qtbot: QtBot, tmp_path: Path) -> None:
    window, _, _, _ = on_sheet(qtbot, tmp_path, **UNLOCKED)
    document = in_the_model(window, 4)
    document.set_scale_unit(5)
    lines, steps = said(window), len(document.undo_history)
    note = rows(window)["unit:declared"]
    assert note == ("Blocks are inserted in: Millimeters", False)
    window.units_button.choose(6)
    assert unit_of(document) == (None, 6)
    assert document.model_bounds is not None and document.model_bounds.width == 12
    assert lines == [
        "Drawing units: Meters; 1:100 is 1000 = 100. Nothing drawn changes size.",
    ]
    assert "unit:declared" not in rows(window)
    assert len(document.undo_history) == steps + 1 and document.undo_name == "UNITS"
    window.units_button.choose(6)
    assert len(document.undo_history) == steps + 1 and len(lines) == 1, "it was"
    window.runner.execute("U")
    assert unit_of(document) == (5, 4)
    menu = window.units_button.units_menu(window)
    next(a for a in menu.actions() if a.objectName() == "unit:2").trigger()
    assert unit_of(document) == (None, 2), "from its list"
    window.runner.execute("U")
    # The unit it declares, chosen, is no longer what had been said.
    window.units_button.choose(4)
    assert (document.scale_unit, document.model_unit) == (None, 1.0)


def test_the_unit_is_asked_from_the_model(qtbot: QtBot, tmp_path: Path) -> None:
    window, _, _, _ = on_sheet(qtbot, tmp_path, **UNLOCKED)
    document = in_the_model(window, 4)
    ui: Any = window.runner.context.ui
    lines = said(window)
    window.units_button.ask()
    assert ui.asked[-1] == "scale unit" and document.scale_unit is None, "no answer"
    ui.scale_unit_answer = 6
    window.units_button.ask()
    assert unit_of(document) == (6, 4)
    assert lines == [
        "One unit of the model: Meters; 1:100 is 1000 = 100. The drawing's units do not change."
    ]
    # That it is what it declares is an answer too: a sheet asks no more.
    window.runner.execute("U")
    assert document.scale_unit is None
    ui.scale_unit_answer = 4
    window.units_button.ask()
    assert document.scale_unit == 4
    ran: list[str] = []
    window.units_button.run = ran.append
    ui.scale_unit_answer = "units"
    window.units_button.ask()
    window.units_button._dialog()
    assert ran == ["UNITS", "UNITS"] and document.scale_unit == 4


def test_while_a_command_runs_the_unit_waits(qtbot: QtBot, tmp_path: Path) -> None:
    window, document, _, _ = on_sheet(qtbot, tmp_path, **UNLOCKED)
    ui: Any = window.runner.context.ui
    window.runner.execute("LINE")
    window.units_button.choose(4)
    window.units_button.ask()
    window.units_button._dialog()
    assert document.units.insertion_units == 6 and "scale unit" not in ui.asked
    assert window.runner.active == "LINE"


def test_a_viewport_says_its_scale_in_the_unit_chosen(qtbot: QtBot, tmp_path: Path) -> None:
    window, document, _, viewport = on_sheet(qtbot, tmp_path, **UNLOCKED)
    window.session.select(document, (viewport,))
    height = first(document).view_height
    assert window.viewport_switch.scale.text() == "1:50"
    window.units_button.choose(5)
    assert first(document).view_height == height, "nothing is resized"
    assert first(document).reduction == pytest.approx(0.5)
    assert window.viewport_switch.scale.text() == document.scale_name(0.5)


def test_it_speaks_the_interface_s_language(qtbot: QtBot, tmp_path: Path) -> None:
    window, _, _, _ = on_sheet(qtbot, tmp_path, **UNLOCKED)
    set_language("es")
    try:
        window.retranslate()
        assert window.units_button.button.text() == "Metros"
        assert rows(window)["unit:6"][0] == "Metros\t1:100 es 1000 = 100"
    finally:
        set_language("en")
