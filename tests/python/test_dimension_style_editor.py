"""The Modify and New Dimension Style dialog (DIMSTYLE, ADR 0059 delivery
8b): the core's dict of a style's variables, and the five tabs that edit
it beside a preview drawn with the values as they stand."""

import pytest
from PySide6.QtWidgets import QCheckBox, QLineEdit, QRadioButton, QWidget
from pytestqt.qtbot import QtBot

from arqstudiocad.core import CadApplication, CadColor, CadDocument, CadError
from arqstudiocad.ui.app_style import Dropdown
from arqstudiocad.ui.dimension_style_editor import TABS, DimensionStyleEditor


def drawing() -> tuple[CadDocument, int]:
    """ISO-25 current, with a dimension, and Planos, a copy, unused."""
    document = CadApplication().create_document("cotas")
    ids, _changes = document.add_dimension((0, 0), (100, 0), (50, 20))
    document.create_dimension_style("Planos", "ISO-25")
    return document, ids[0]


# The core's dict


def test_a_partial_dict_changes_only_what_it_names_in_one_step() -> None:
    document, dim = drawing()
    before = document.dimension_style_settings("ISO-25")
    assert before["DIMTXT"] == 2.5 and before["DIMDSEP"] == "," and before["DIMBLK1"] == ""
    assert before["DIMCLRD"] == CadColor.by_block() and before["DIMLTYPE"] == "ByBlock"
    document.set_dimension_style(
        "ISO-25", {"DIMTXT": 3.5, "DIMCLRT": CadColor.from_rgb(10, 20, 30)}
    )
    assert document.undo_name == "DIMSTYLE"
    after = document.dimension_style_settings("ISO-25")
    assert after == {**before, "DIMTXT": 3.5, "DIMCLRT": CadColor.from_rgb(10, 20, 30)}
    shown = document.dimension(dim)
    assert shown is not None and shown.text_height == 3.5, "its dimension redrawn"
    assert document.dimension_style_settings("Planos") == before, "another style untouched"


def test_an_unknown_key_or_a_wrong_value_is_refused_and_changes_nothing() -> None:
    document, _dim = drawing()
    before = document.dimension_style_settings("ISO-25")
    for wrong in ({"DIMNOPE": 1}, {"DIMTXT": "big"}, {"DIMDSEP": ".."}):
        with pytest.raises(ValueError):
            document.set_dimension_style("ISO-25", wrong)
    for refused in ({"DIMTXT": -1.0}, {"DIMTXSTY": "Nope"}, {"DIMBLK1": "NoBlock"}):
        with pytest.raises(CadError):
            document.set_dimension_style("ISO-25", refused)
    assert document.dimension_style_settings("ISO-25") == before


def test_the_arrows_color_is_kept_in_their_blocks_and_undone() -> None:
    document, dim = drawing()
    before = document.dimension_style_settings("ISO-25")
    assert before["arrow_color"] is None
    blocks = document.block_names
    red = CadColor.from_index(1)
    document.set_dimension_style("ISO-25", {"arrow_color": red})
    assert document.dimension_style_settings("ISO-25") == {**before, "arrow_color": red}
    assert document.block_names == [*blocks, "Arrow_ClosedFilled_1"]
    shown = document.dimension(dim)
    assert shown is not None and shown.arrows == ("", ""), "Properties names the arrow"
    # Other values changed leave it as it is.
    document.set_dimension_style("ISO-25", {"DIMTXT": 3.0})
    assert document.dimension_style_settings("ISO-25")["arrow_color"] == red
    document.undo()
    document.undo()
    assert document.dimension_style_settings("ISO-25") == before
    assert document.block_names == blocks
    document.set_dimension_style("ISO-25", {"arrow_color": red})
    document.set_dimension_style("ISO-25", {"arrow_color": None})
    assert document.dimension_style_settings("ISO-25") == before
    # ByBlock is the line's color, as it was: nothing to undo.
    steps = document.undo_history
    document.set_dimension_style("ISO-25", {"arrow_color": CadColor.by_block()})
    assert document.undo_history == steps
    with pytest.raises(ValueError):
        document.set_dimension_style("ISO-25", {"arrow_color": 1})


def test_the_preview_draws_values_not_set_yet() -> None:
    document, _dim = drawing()
    saved = document.dimension_style_preview("ISO-25", 300, 200)
    settings = document.dimension_style_settings("ISO-25")
    unsaved = document.dimension_style_preview(
        "ISO-25", 300, 200, {**settings, "DIMBLK1": "_DOT", "DIMBLK2": "_DOT"}
    )
    assert unsaved != saved
    assert document.dimension_style_settings("ISO-25") == settings, "nothing set"


# The five tabs


@pytest.fixture
def editor(qtbot: QtBot) -> DimensionStyleEditor:
    document, _dim = drawing()
    settings = document.dimension_style_settings("ISO-25")
    e = DimensionStyleEditor(document, "ISO-25", settings, "Modify Dimension Style: ISO-25")
    qtbot.addWidget(e)
    e.resize(900, 600)
    return e


def field[T: QWidget](editor: DimensionStyleEditor, kind: type[T], name: str) -> T:
    found = editor.findChild(QWidget, f"dimstyle_{name}")
    assert isinstance(found, kind), name
    return found


def test_the_tabs_are_autocads_the_last_two_greyed(editor: DimensionStyleEditor) -> None:
    labels = [editor.tabs.tabText(i) for i in range(editor.tabs.count())]
    assert labels == [
        "Lines",
        "Symbols and Arrows",
        "Text",
        "Fit",
        "Primary Units",
        "Alternate Units",
        "Tolerances",
    ]
    assert len(TABS) == len(labels)
    enabled = [editor.tabs.isTabEnabled(i) for i in range(editor.tabs.count())]
    assert enabled == [True] * 5 + [False] * 2
    assert editor.windowTitle() == "Modify Dimension Style: ISO-25"


def test_a_typed_value_reaches_the_values_and_the_preview(editor: DimensionStyleEditor) -> None:
    text = field(editor, QLineEdit, "DIMTXT")
    assert text.text() == "2.5"
    before = editor.preview.lines()
    text.textEdited.emit("6")
    assert editor.values()["DIMTXT"] == 6.0
    assert editor.preview.settings is not None and editor.preview.settings["DIMTXT"] == 6.0
    assert editor.preview.lines() != before
    text.textEdited.emit("abc")
    assert editor.values()["DIMTXT"] == 6.0, "what is not a number is not taken"


def test_lists_checks_and_radios_set_their_variables(editor: DimensionStyleEditor) -> None:
    arrows = field(editor, Dropdown, "DIMBLK1")
    arrows.activated.emit(arrows.findData("_OPEN"))
    assert editor.values()["DIMBLK1"] == "_OPEN"
    field(editor, QCheckBox, "DIMSE1").setChecked(True)
    assert editor.values()["DIMSE1"] is True
    field(editor, QRadioButton, "DIMATFIT_1").click()  # Arrows
    assert editor.values()["DIMATFIT"] == 1
    field(editor, QRadioButton, "DIMATFIT_3").click()  # Both
    assert editor.values()["DIMATFIT"] == 0
    editor.set_value("DIMTMOVE", 2)
    assert field(editor, QRadioButton, "DIMTMOVE_2").isChecked()


def test_zero_suppression_sets_dimzins_bits(editor: DimensionStyleEditor) -> None:
    editor.set_value("DIMZIN", 8)
    leading = field(editor, QCheckBox, "DIMZIN4")
    trailing = field(editor, QCheckBox, "DIMZIN8")
    assert not leading.isChecked() and trailing.isChecked()
    leading.setChecked(True)
    assert editor.values()["DIMZIN"] == 12
    trailing.setChecked(False)
    assert editor.values()["DIMZIN"] == 4


def test_center_marks_are_dimcens_sign_and_size(editor: DimensionStyleEditor) -> None:
    size = field(editor, QLineEdit, "DIMCEN")
    assert field(editor, QRadioButton, "DIMCEN_1").isChecked() and size.text() == "2.5"
    field(editor, QRadioButton, "DIMCEN_2").click()  # Line
    assert editor.values()["DIMCEN"] == -2.5
    size.textEdited.emit("4")
    assert editor.values()["DIMCEN"] == -4.0
    field(editor, QRadioButton, "DIMCEN_0").click()  # None
    assert editor.values()["DIMCEN"] == 0.0 and not size.isEnabled()
    editor.set_value("DIMCEN", 0.0)  # the fields read again
    field(editor, QRadioButton, "DIMCEN_1").click()
    assert editor.values()["DIMCEN"] == 4.0, "the size kept while None"


def test_text_alignment_is_dimtih_and_dimtoh_together(editor: DimensionStyleEditor) -> None:
    assert field(editor, QRadioButton, "alignment_1").isChecked(), "ISO-25: aligned"
    for index, pair in enumerate(((True, True), (False, False), (False, True))):
        field(editor, QRadioButton, f"alignment_{index}").click()
        assert (editor.values()["DIMTIH"], editor.values()["DIMTOH"]) == pair


def test_select_color_takes_the_pickers_color_and_cancel_keeps_it(
    editor: DimensionStyleEditor,
) -> None:
    picked: list[CadColor | None] = [None, CadColor.from_rgb(200, 10, 10)]
    editor.pick_color = lambda current: picked.pop(0)  # type: ignore[method-assign]
    colors = field(editor, Dropdown, "DIMCLRT")
    colors.activated.emit(colors.findData("more"))
    assert editor.values()["DIMCLRT"] == CadColor.by_block(), "cancelled"
    colors.activated.emit(colors.findData("more"))
    assert editor.values()["DIMCLRT"] == CadColor.from_rgb(200, 10, 10)
    assert colors.currentData() == CadColor.from_rgb(200, 10, 10), "listed and shown"


def test_the_arrows_color_list_starts_with_the_lines(
    editor: DimensionStyleEditor, monkeypatch: pytest.MonkeyPatch
) -> None:
    combo = field(editor, Dropdown, "arrow_color")
    texts = [combo.itemText(i) for i in range(combo.count())]
    assert texts[:3] == ["As the dimension line", "ByLayer", "Red"]
    assert "ByBlock" not in texts, "the line's color, in a block"
    assert combo.currentIndex() == 0 and editor.values()["arrow_color"] is None
    red = CadColor.from_index(1)
    combo.activated.emit(2)
    assert editor.values()["arrow_color"] == red
    combo.activated.emit(0)
    assert editor.values()["arrow_color"] is None
    # From the color picker, one not listed; cancelled, nothing.
    other = CadColor.from_rgb(1, 2, 3)
    for picked, expected in ((other, other), (None, other), (CadColor.by_block(), None)):
        monkeypatch.setattr(editor, "pick_color", lambda _now, picked=picked: picked)
        combo.activated.emit(combo.count() - 1)
        assert editor.values()["arrow_color"] == expected
        shown = combo.itemData(combo.currentIndex())
        assert shown == expected


def test_arrows_that_take_no_color_grey_its_list(editor: DimensionStyleEditor) -> None:
    combo = field(editor, Dropdown, "arrow_color")
    assert combo.isEnabled()
    editor.set_value("DIMBLK1", "_NONE")
    assert combo.isEnabled(), "the other arrow takes it"
    editor.set_value("DIMBLK2", "A block")
    assert not combo.isEnabled()
    editor.set_value("DIMBLK2", "")
    assert combo.isEnabled()
