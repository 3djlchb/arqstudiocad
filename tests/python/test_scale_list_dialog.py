"""The dialog of the list of scales and its Help (ADR 0073 D2)."""

from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QDialog, QPushButton, QTableWidget
from pytestqt.qtbot import QtBot
from test_layout_viewports import on_sheet as sheet_harness

from arqstudiocad.core import CadApplication, CadDocument
from arqstudiocad.i18n import set_language
from arqstudiocad.ui import scale_list_dialog
from arqstudiocad.ui.scale_list_dialog import (
    ScaleHelpDialog,
    ScaleListDialog,
    edit_scale_list,
)


def drawing(unit: int) -> CadDocument:
    document = CadApplication().create_document("Plan")
    document.set_units(document.units.replace(insertion_units=unit))
    return document


def opened(qtbot: QtBot, document: CadDocument) -> ScaleListDialog:
    dialog = ScaleListDialog(document)
    qtbot.addWidget(dialog)
    dialog.show()
    return dialog


def shown(table: QTableWidget) -> list[list[str]]:
    rows = []
    for row in range(table.rowCount()):
        items = [table.item(row, column) for column in range(table.columnCount())]
        rows.append([item.text() for item in items if item is not None])
    return rows


def headings(table: QTableWidget) -> list[str]:
    items = [table.horizontalHeaderItem(column) for column in range(table.columnCount())]
    return [item.text() for item in items if item is not None]


def retype(dialog: ScaleListDialog, name: str) -> None:
    dialog.name.setFocus()
    dialog.name.selectAll()
    QTest.keyClicks(dialog.name, name)


@pytest.mark.parametrize(
    ("unit", "header", "columns"),
    [
        (4, "Drawing in millimeters: a scale is kept with its own number.", ("mm", "mm")),
        (
            5,
            "Drawing in centimeters: 1 cm is 10 mm of paper, so 1:100 is kept as 10 = 100.",
            ("mm", "cm"),
        ),
        (
            6,
            "Drawing in meters: 1 m is 1000 mm of paper, so 1:100 is kept as 1000 = 100.",
            ("mm", "m"),
        ),
        (2, 'Drawing in feet: 1/4" = 1\'-0" is kept as 0.25 = 1.', ("inches", "ft")),
        (1, 'Drawing in inches: 1/4" = 1\'-0" is kept as 0.25 = 12.', ("inches", "in")),
        (
            0,
            "This drawing says no units: a scale is kept with its own number.",
            ("mm", "unitless"),
        ),
    ],
)
def test_it_says_how_a_scale_is_kept(
    qtbot: QtBot, unit: int, header: str, columns: tuple[str, str]
) -> None:
    dialog = opened(qtbot, drawing(unit))
    assert dialog.header.text() == header
    paper, own = columns
    assert headings(dialog.table)[:4] == [
        "Scale",
        f"Paper ({paper})",
        f"Drawing ({own})",
        "Used by",
    ]


def test_its_rows_are_the_list_and_who_uses_it(qtbot: QtBot, tmp_path: Path) -> None:
    _, document = sheet_harness(tmp_path)
    document.set_scale_list(
        [
            *((s.id, s.name, s.paper, s.drawing) for s in document.scale_list().scales),
            (None, "Joint", 1000, 3),
        ]
    )
    dialog = opened(qtbot, document)
    rows = {row[0]: row[1:] for row in shown(dialog.table)}
    assert rows["1:50"] == ["1000", "50", "1 viewport"]
    assert rows["1:100"] == ["1000", "100", "nobody"]
    assert rows["Joint  (1:3)"] == ["1000", "3", "nobody"], "what it is beside its own name"
    enabled = {b.objectName(): b.isEnabled() for b in dialog.table.findChildren(QPushButton)}
    assert not enabled["remove:1:50"] and enabled["remove:1:100"]


def test_a_name_fills_both_numbers_and_it_is_added(qtbot: QtBot) -> None:
    dialog = opened(qtbot, drawing(5))
    assert (dialog.name.text(), dialog.paper.text(), dialog.drawing.text()) == ("1:15", "10", "15")
    retype(dialog, "1:30")
    assert (dialog.paper.text(), dialog.drawing.text()) == ("10", "30")
    assert dialog.check.text() == "1 m (100 cm) measures 33.33 mm on the paper: it is 1:30."
    assert dialog.good is True
    dialog.add_button.click()
    assert dialog.said.text() == "There is a scale 1:30 already."
    retype(dialog, "1:35")
    QTest.keyClick(dialog.name, Qt.Key.Key_Return)
    assert dialog.isVisible() and dialog.said.text() == "1:35 added."
    assert dialog.edited.find("1:35") is not None
    assert ["1:35", "10", "35", "nobody"] in shown(dialog.table)
    assert dialog.name.text() == ""


def test_numbers_that_are_not_what_the_name_says_are_told(qtbot: QtBot) -> None:
    dialog = opened(qtbot, drawing(5))
    dialog.paper.setFocus()
    dialog.paper.selectAll()
    QTest.keyClicks(dialog.paper, "100")
    assert dialog.good is False
    assert dialog.check.text() == (
        "1 m (100 cm) measures 666.67 mm on the paper: it is 1:1.5. For 1:15, write 10 = 15."
    )
    dialog.paper.clear()
    QTest.keyClicks(dialog.paper, "a")
    assert dialog.good is None and "Write both numbers" in dialog.check.text()
    dialog.add_button.click()
    assert "needs its name" in dialog.said.text() and not dialog.edited.changed
    # A comma is read as a point.
    dialog.paper.clear()
    QTest.keyClicks(dialog.paper, "2,5")
    retype(dialog, "Joint")
    assert dialog.paper.text() == "2,5" and dialog.good is True
    dialog.add_button.click()
    row = dialog.edited.find("Joint")
    assert row is not None and row.paper == 2.5


def test_a_scale_clicked_is_changed(qtbot: QtBot) -> None:
    dialog = opened(qtbot, drawing(6))
    at = next(i for i, row in enumerate(dialog.edited.rows) if row.name == "1:16")
    dialog.table.selectRow(at)
    assert dialog.add_button.text() == "Change" and dialog.drawing.text() == "16"
    retype(dialog, "1:15")
    assert dialog.drawing.text() == "16", "its numbers are its own"
    assert dialog.good is False
    dialog.drawing.clear()
    QTest.keyClicks(dialog.drawing, "15")
    dialog.add_button.click()
    assert dialog.said.text() == "1:15 changed." and dialog.add_button.text() == "Add"
    names = [row.name for row in dialog.edited.rows]
    assert "1:15" in names and "1:16" not in names


def test_one_in_use_is_not_changed_nor_taken_away(qtbot: QtBot, tmp_path: Path) -> None:
    _, document = sheet_harness(tmp_path)
    dialog = opened(qtbot, document)
    at = next(i for i, row in enumerate(dialog.edited.rows) if row.name == "1:50")
    dialog.table.setFocus()
    dialog.table.selectRow(at)
    assert dialog.changing is None and dialog.add_button.text() == "Add"
    assert dialog.said.text() == "1:50 is in use, by 1 viewport: it stays as it is."
    dialog.remove(dialog.edited.rows[at])
    assert "in use" in dialog.said.text() and not dialog.edited.changed


def test_one_is_taken_away_and_the_usual_ones_come_back(qtbot: QtBot) -> None:
    dialog = opened(qtbot, drawing(6))
    whole = [row[0] for row in shown(dialog.table)]
    button = dialog.table.findChild(QPushButton, "remove:1:16")
    assert button is not None
    button.click()
    assert dialog.said.text() == "1:16 removed." and dialog.edited.find("1:16") is None
    dialog.table.setFocus()
    dialog.table.selectRow(0)
    QTest.keyClick(dialog.table, Qt.Key.Key_Delete)
    assert dialog.table.rowCount() == len(whole) - 2 and dialog.changing is None
    dialog.usual_button.click()
    assert [row[0] for row in shown(dialog.table)] == whole


# Its help


def test_the_help_opens_beside_it_and_goes_first(qtbot: QtBot) -> None:
    dialog = opened(qtbot, drawing(6))
    dialog.help_button.click()
    assert dialog.help is not None and dialog.help.isVisible() and not dialog.help.isModal()
    QTest.keyClick(dialog, Qt.Key.Key_Escape)
    assert not dialog.help.isVisible() and dialog.isVisible()
    dialog.help_button.click()
    dialog.help_button.click()
    assert not dialog.help.isVisible(), "the same button closes it"
    QTest.keyClick(dialog, Qt.Key.Key_Escape)
    assert not dialog.isVisible()


def test_the_help_shows_each_unit_and_the_drawing_s_stands_out(qtbot: QtBot) -> None:
    dialog = ScaleHelpDialog(5)
    qtbot.addWidget(dialog)
    table = dialog.table
    assert headings(table) == ["Scale", "Millimeters", "Centimeters", "Meters"]
    rows = {row[0]: row[1:] for row in shown(table)}
    assert rows["1:10"] == ["1 = 10", "10 = 10", "1000 = 10"]
    assert rows["2:1"] == ["2 = 1", "20 = 1", "2000 = 1"]
    marked = {
        column
        for column in range(4)
        if (item := table.item(3, column)) is not None
        and item.background().style() != Qt.BrushStyle.NoBrush
    }
    assert marked == {2} and "stands out" in dialog.note.text()
    assert table.editTriggers() == table.EditTrigger.NoEditTriggers
    assert table.horizontalScrollBarPolicy() == Qt.ScrollBarPolicy.ScrollBarAlwaysOff
    dialog.family.setCurrentIndex(dialog.family.findData("imperial"))
    assert headings(table) == ["Scale", "Inches", "Feet"]
    rows = {row[0]: row[1:] for row in shown(table)}
    assert rows['1/4" = 1\'-0"'] == ["0.25 = 12", "0.25 = 1"]
    assert "This drawing is in: Centimeters." in dialog.note.text()


def test_the_help_of_an_imperial_drawing_starts_there(qtbot: QtBot) -> None:
    dialog = ScaleHelpDialog(2)
    qtbot.addWidget(dialog)
    assert dialog.family.currentData() == "imperial" and "stands out" in dialog.note.text()


def test_it_answers_the_list_only_when_accepted(
    qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    document = drawing(6)
    answers = iter([QDialog.DialogCode.Accepted, QDialog.DialogCode.Rejected])
    monkeypatch.setattr(ScaleListDialog, "exec", lambda _self: next(answers))
    edited = edit_scale_list(document)
    assert edited is not None and len(edited.rows) == 28
    assert edit_scale_list(document) is None


def test_it_is_all_in_spanish(qtbot: QtBot) -> None:
    set_language("es")
    try:
        dialog = opened(qtbot, drawing(5))
        assert dialog.header.text() == (
            "Dibujo en centímetros: 1 cm son 10 mm de papel, y por eso 1:100 se guarda "
            "como 10 = 100."
        )
        assert dialog.check.text() == "1 m (100 cm) mide 66.67 mm en el papel: es 1:15."
        assert dialog.usual_button.text() == "Volver a las de siempre"
        assert scale_list_dialog.family_names()["imperial"] == "Imperiales"
    finally:
        set_language("en")
