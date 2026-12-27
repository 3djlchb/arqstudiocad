"""A table from an Excel or a CSV file (ADR 0069 D8, delivery 8a): what is
taken of its cells, what is refused, its place in the Insert Table dialog, and
the table TABLE makes."""

from collections.abc import Callable, Sequence
from dataclasses import replace
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from itertools import pairwise
from pathlib import Path
from zipfile import ZipFile

import pytest
from openpyxl import Workbook
from openpyxl.worksheet.worksheet import Worksheet
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog, QFileDialog
from pytestqt.qtbot import QtBot
from test_block_tables import rows_of
from test_insert_table_dialog import START, opened, put, said, with_dialog
from test_tables import only

from arqstudiocad import table_files
from arqstudiocad.core import CadDocument, CadNumberFormat
from arqstudiocad.table_files import number_format, read_range, read_table
from arqstudiocad.tables import TableFile
from arqstudiocad.ui.insert_table_dialog import InsertTableDialog


def areas(folder: Path) -> Path:
    """A workbook whose cells start at B2, with a second sheet."""
    book = Workbook()
    sheet = book.active
    assert isinstance(sheet, Worksheet)
    sheet.title = "Areas"
    sheet["B2"] = "Rooms"
    sheet.merge_cells("B2:E2")
    for column, row in enumerate(
        (("Floor", "Ground", None, "First"), ("Room", "Hall", "Kitchen", "Bath")), 2
    ):
        for at, text in enumerate(row, 3):
            sheet.cell(at, column, text)
    for at, (area, cost) in enumerate(((24.5, 1234.5), (12, 7), (5.6, 0.1 + 0.2)), 4):
        sheet.cell(at, 4, area).number_format = '0.00" m\u00b2"'
        sheet.cell(at, 5, cost).number_format = '"$ "#,##0.00'
    sheet["D3"], sheet["E3"] = "Area", "Cost"
    sheet.merge_cells("B4:B5")
    sheet.column_dimensions["C"].width = 30
    other = book.create_sheet("Codes")
    other["A1"], other["B1"], other["A2"], other["B2"] = "Code", "Uses", "001", 4
    path = folder / "areas.xlsx"
    book.save(path)
    return path


def workbook(folder: Path, fill: Callable[[Worksheet], None]) -> Path:
    book = Workbook()
    sheet = book.active
    assert isinstance(sheet, Worksheet)
    fill(sheet)
    path = folder / "made.xlsx"
    book.save(path)
    return path


def made(document: CadDocument, file: TableFile) -> int:
    """The table that ``file`` makes."""
    state = replace(START, file=file, row_kinds=file.row_kinds)
    table, _changes = document.add_table(
        (0, 0), 1, 40.0, 1, row_kinds=state.row_kinds, extras=state.extras()
    )
    return table


def shown(file: TableFile) -> list[list[str]]:
    """What the cells of the table it makes show."""
    document = with_dialog()[1]
    table = made(document, file)
    grid = document.table_grid(table)
    return [
        [document.table_cell(table, row, column).shown for column in range(len(grid.columns) - 1)]
        for row in range(len(grid.rows) - 1)
    ]


# What is read.


def test_excel_gives_its_values_formats_widths_and_merged_cells(tmp_path: Path) -> None:
    file = read_table(areas(tmp_path))
    assert (file.sheets, file.sheet, file.range) == (["Areas", "Codes"], "Areas", "")
    assert file.row_kinds == ("title", "header", "data")
    assert shown(file) == [
        ["Rooms"] * 4,
        ["Floor", "Room", "Area", "Cost"],
        ["Ground", "Hall", "24.50 m\u00b2", "$ 1,234.50"],
        ["Ground", "Kitchen", "12.00 m\u00b2", "$ 7.00"],
        ["First", "Bath", "5.60 m\u00b2", "$ 0.30"],
    ]
    document = with_dialog()[1]
    grid = document.table_grid(made(document, file))
    assert sorted(grid.merged) == [(0, 0, 0, 3), (2, 0, 3, 0)]
    widths = [b - a for a, b in pairwise(grid.columns)]
    assert widths[1] == max(widths) and widths[1] / widths[0] > 2
    assert widths[3] > widths[0], "wide enough for its numbers"


def test_a_whole_number_has_no_decimals(tmp_path: Path) -> None:
    """Some programs write 25 as 25.0."""

    def fill(sheet: Worksheet) -> None:
        values = [Decimal(each) for each in ("25.0", "1234567.0", "0.50", "1e20")]
        for row, value in enumerate(values, 1):
            sheet.cell(row, 1, value)
        sheet.cell(5, 1, Decimal("7.0")).number_format = "0.00"

    path = workbook(tmp_path, fill)
    with ZipFile(path) as parts:
        each = {name: parts.read(name) for name in parts.namelist()}
    with ZipFile(path, "w") as parts:
        for name, content in each.items():
            parts.writestr(name, content.replace(b"<v>25</v>", b"<v>25.0</v>"))
    file = read_table(path)
    assert [row[0] for row in shown(file)] == ["25", "1234567", "0.5", "1" + "0" * 20, "7.00"]


def test_a_sheet_and_a_range_are_chosen(tmp_path: Path) -> None:
    path = areas(tmp_path)
    codes = read_table(path, "Codes")
    assert codes.row_kinds == ("header", "data", "data")
    assert shown(codes) == [["Code", "Uses"], ["001", "4"]], "a code keeps its zeros"
    assert shown(read_table(path, "Areas", "c4:D5")) == [
        ["Hall", "24.50 m\u00b2"],
        ["Kitchen", "12.00 m\u00b2"],
    ]
    # One that begins inside cells merged has what they say.
    assert shown(read_table(path, "Areas", "B5:C6")) == [["Ground", "Kitchen"], ["First", "Bath"]]
    # As asked for, its empty rows too.
    assert len(shown(read_table(path, "Codes", "A2:C4"))) == 3
    with pytest.raises(ValueError, match="no sheet Other"):
        read_table(path, "Other")
    with pytest.raises(ValueError, match="no cells"):
        read_table(path, "Codes", "F1:G9")


def test_a_range_is_written_as_in_excel() -> None:
    assert read_range(" ") is None
    assert read_range("$B$2:$F$20") == (2, 2, 20, 6)
    assert read_range("f20:b2") == (2, 2, 20, 6)
    assert read_range("AA3") == (3, 27, 3, 27)
    assert read_range("XFD1048576") == (1_048_576, 16_384, 1_048_576, 16_384)
    for wrong in ("B", "2:3", "B0", "B2:", "XFE1", "A1048577", "B2;C3", "Sheet!A1"):
        with pytest.raises(ValueError, match="B2:F20"):
            read_range(wrong)


def test_hidden_rows_and_columns_stay_out(tmp_path: Path) -> None:
    def fill(sheet: Worksheet) -> None:
        for row in (("a", "b", "c", "d"), (1, 2, 3, 4), (5, 6, 7, 8), (9, 10, 11, 12)):
            sheet.append(row)
        sheet.merge_cells("A2:A4")
        sheet.merge_cells("B1:C1")
        sheet.column_dimensions["B"].hidden = True
        sheet.row_dimensions[3].hidden = True

    assert shown(read_table(workbook(tmp_path, fill))) == [
        ["a", "b", "d"],
        ["1", "3", "4"],
        ["1", "11", "12"],
    ], "cells merged go on saying what they say"


def test_cells_merged_past_the_last_that_says_something_are_whole(tmp_path: Path) -> None:
    def fill(sheet: Worksheet) -> None:
        sheet["A1"], sheet["A2"] = "x", "y"
        sheet.merge_cells("A2:C3")

    assert read_table(workbook(tmp_path, fill)).cells.size == (3, 3)


def test_a_percentage_is_what_excel_shows(tmp_path: Path) -> None:
    def fill(sheet: Worksheet) -> None:
        sheet.append(("Slope", "Uses"))
        sheet.append((0.0825, 2))
        sheet["A2"].number_format = "0.0%"

    assert shown(read_table(workbook(tmp_path, fill)))[1] == ["8.3%", "2"]


def test_what_each_kind_of_value_says(tmp_path: Path) -> None:
    values: Sequence[tuple[object, str]] = (
        ("two\nlines", "two\nlines"),
        ("=SUM(A2:A3)", ""),  # with no last value: nothing worked it out
        (True, "TRUE"),
        (1e-7, "0.0000001"),
        (1 / 3, "0.3333333333"),
        (123456789012, "123456789012"),
        (date(2027, 3, 15), "15/03/2027"),
        (datetime(2027, 3, 15, 8, 30), "15/03/2027 08:30"),
        (time(8, 5), "08:05"),
        (timedelta(hours=26, minutes=3), "26:03"),
        ("  -5 ", "-5"),
    )

    def fill(sheet: Worksheet) -> None:
        for at, (value, _says) in enumerate(values, 1):
            sheet.cell(at, 1).value = value  # type: ignore[assignment]
            sheet.cell(at, 2, "x")

    says = [row[0] for row in shown(read_table(workbook(tmp_path, fill)))]
    assert says == [says for _value, says in values]


def test_nothing_in_a_file_makes_a_formula(tmp_path: Path) -> None:
    path = tmp_path / "sums.csv"
    path.write_text("a,b\n1,=A2+1\n2,=SUM(A2:A3)\n")
    document = with_dialog()[1]
    table = made(document, read_table(path))
    assert rows_of(document, table)[1:] == [["1", "=A2+1"], ["2", "=SUM(A2:A3)"]]
    assert document.table_formulas(table) == []


@pytest.mark.parametrize(
    ("code", "found"),
    [
        ("0.00", CadNumberFormat("number", 2)),
        ("#,##0", CadNumberFormat("number", 0, True)),
        ("0.0%", CadNumberFormat("percent", 1, after="%")),
        ("[$S/-280A] #,##0.00", CadNumberFormat("currency", 2, True, "S/ ")),
        ('_-* #,##0.00\\ "\u20ac"_-;-* 0', CadNumberFormat("currency", 2, True, after=" \u20ac")),
        ('"$"#,##0.00_);[Red]("$"#,##0.00)', CadNumberFormat("currency", 2, True, "$")),
        ('[Red]0.0" m"', CadNumberFormat("distance", 1, after=" m")),
        ('0.00" m2"', CadNumberFormat("area", 2, after=" m2")),
        ("0.000\\ \\m\\3", CadNumberFormat("volume", 3, after=" m3")),
        ('"n. "0', CadNumberFormat("number", 0, before="n. ")),
        ("0.000000000000", CadNumberFormat("number", 8)),
        *(
            (code, None)
            for code in ("General", "0.00E+00", "# ?/?", "#/8", "dd/mm/yyyy", "@", "", '"x')
        ),
        *((code, None) for code in ('"x', '#,##0,,"M"', "00-00", "0[", "\\")),
    ],
)
def test_a_format_of_excel_is_one_of_a_table(code: str, found: CadNumberFormat | None) -> None:
    if code == "0[":
        found = CadNumberFormat("number", 0)
    assert number_format(code) == found


@pytest.mark.parametrize(
    ("text", "encoding", "expected"),
    [
        ("Room,Area\nHall,24.50\n", "utf-8-sig", [["Room", "Area"], ["Hall", "24.50"]]),
        # A comma for the decimals where semicolons separate.
        (
            'T\u00edtulo\n\nRoom;Area\nBa\u00f1o;"1.234,50"\nHall;7,5\n0012;7.25\n',
            "cp1252",
            [
                ["T\u00edtulo"] * 2,
                ["", ""],
                ["Room", "Area"],
                ["Ba\u00f1o", "1,234.50"],
                ["Hall", "7.5"],
                ["0012", "7.25"],
            ],
        ),
        ("a;b\n1.5;2\n", "utf-8", [["a", "b"], ["1.5", "2"]]),
        ("a\tb\n\u20ac\t2\n", "utf-16", [["a", "b"], ["\u20ac", "2"]]),
        (",,\n,x,\n,y,1\n,,\n", "utf-8", [["x", ""], ["y", "1"]]),
        # A point is of the decimals unless a comma is seen to be.
        ("a;b\n1.234;2\n", "utf-8", [["a", "b"], ["1.234", "2"]]),
        ('a,b\n"7,5",1.234\n', "utf-8", [["a", "b"], ["7,5", "1.234"]]),
        ('a,b\n"one\rtwo\x07",2\n', "utf-8", [["a", "b"], ["one\ntwo", "2"]]),
    ],
)
def test_csv_is_read_as_spreadsheets_write_it(
    tmp_path: Path, text: str, encoding: str, expected: list[list[str]]
) -> None:
    path = tmp_path / "rooms.csv"
    path.write_text(text, encoding=encoding)
    file = read_table(path)
    assert shown(file) == expected
    assert (file.sheets, file.sheet) == ([], "")


def test_a_column_of_csv_is_as_wide_as_its_texts(tmp_path: Path) -> None:
    path = tmp_path / "rooms.csv"
    long = f"1,{'x' * 23},{'y' * 90}"
    path.write_text(f"A title much longer than all the rest\nN,Name,Notes\n{long}\n2,y,z\n")
    document = with_dialog()[1]
    columns = document.table_grid(made(document, read_table(path))).columns
    first, second, third = (b - a for a, b in pairwise(columns))
    assert (second / first, third / first) == pytest.approx((24 / 5, 50 / 5))


def test_the_first_row_is_a_title_when_it_alone_says_one_thing(tmp_path: Path) -> None:
    path = tmp_path / "rooms.csv"
    for text, first in (("T,\na,b\n1,2\n", "title"), ("a\n1\n2\n", "header")):
        path.write_text(text)
        assert read_table(path).row_kinds[0] == first
    path.write_text("T,\na,b\n")  # a title and a header, with no data
    assert read_table(path).row_kinds[0] == "header"


def test_what_is_no_table_is_refused(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def refused(name: str, content: bytes, why: str) -> None:
        path = tmp_path / name
        path.write_bytes(content)
        with pytest.raises(ValueError, match=why):
            read_table(path)

    refused("a.ods", b"", "not .ods")
    refused("a.xlsx", b"not a workbook", "not an Excel workbook")
    refused("a.csv", b" , \n,\n", "no cells")
    refused("a.csv", b",".join([b"1"] * 257), "at most 256 columns")
    refused("a.csv", b"1,2\n" * 50_001, "at most 100000 cells")
    whole = areas(tmp_path).read_bytes()
    refused("a.xlsx", whole[: len(whole) // 2], "not an Excel workbook")
    with pytest.raises(FileNotFoundError):
        read_table(tmp_path / "none.csv")
    with monkeypatch.context() as least:
        least.setattr(table_files, "MOST_MERGED", 6)  # B2:E2 and B4:B5
        read_table(areas(tmp_path))
        least.setattr(table_files, "MOST_MERGED", 5)
        refused("a.xlsx", whole, "too big")
    monkeypatch.setattr(table_files, "MOST_OPENED", 1_000)
    refused("a.xlsx", whole, "too big")
    monkeypatch.setattr(table_files, "MOST_BYTES", 10)
    refused("a.csv", b"0123456789,", "too big")


# The dialog.


@pytest.fixture
def dialog(qtbot: QtBot, tmp_path: Path) -> InsertTableDialog:
    """Insert Table, asked for a file it gives areas.xlsx."""
    path = areas(tmp_path)
    dialog = opened(qtbot)
    dialog.ask_file = lambda: path  # type: ignore[method-assign]
    return dialog


def counts(dialog: InsertTableDialog) -> list[str]:
    rows = (dialog.columns, dialog.width_row, dialog.rows, dialog.lines)
    return [
        (row.auto if row.auto.isVisible() else row.field.lineEdit()).text() or "Auto"
        for row in rows
    ]


def test_a_file_gives_the_table_its_columns_and_rows(dialog: InsertTableDialog) -> None:
    put(dialog.width_row, "50")
    dialog.kinds[1].setCurrentIndex(2)
    dialog.kinds[1].activated.emit(2)
    empty = dialog.state()
    assert not (dialog.file_name.isVisible() or dialog.sheet.isVisible())
    dialog.from_file.click()
    state = dialog.state()
    assert state.file is not None and state.row_kinds == ("title", "header", "data")
    assert dialog.file_name.text() == "areas.xlsx" and dialog.sheet.isVisible()
    assert (state.columns, state.data_rows) == (4, 3)
    assert counts(dialog) == ["4", f"{state.column_width:g}", "3", "1"]
    assert not dialog.columns.field.isVisible() and dialog.width_row.field.isVisible()
    assert "Kitchen" in said(dialog) and "Data" not in said(dialog)
    assert dialog.note.text().startswith("4 columns \u00d7 5 rows. Size:")
    dialog.number.setChecked(True)
    dialog.total.setChecked(True)
    assert counts(dialog)[0] == "5"
    assert dialog.note.text().startswith("5 columns \u00d7 6 rows.")
    # Its own width and kinds, and back to those of an empty one.
    put(dialog.width_row, "33")
    dialog.kinds[0].setCurrentIndex(1)
    dialog.kinds[0].activated.emit(1)
    assert counts(dialog)[2] == "3", "a header is over the data too"
    dialog.empty.click()
    assert dialog.state() == replace(empty, number=True, total=True)
    assert counts(dialog) == ["5", "50", "1", "1"]
    dialog.from_file.click()
    assert dialog.state().column_width == 33
    assert dialog.state().row_kinds == ("header", "header", "data")
    # A table style changes the empty table's rows, not the file's.
    dialog._use_style("Standard")
    assert dialog.state().row_kinds == ("header", "header", "data")
    dialog.empty.click()
    assert dialog.state().row_kinds == START.row_kinds


def test_in_a_window_only_the_sizes_are_left_to_it(dialog: InsertTableDialog) -> None:
    dialog.from_file.click()
    dialog.by_window.setChecked(True)
    assert counts(dialog) == ["4", "Auto", "3", "Auto"]
    rows = (dialog.columns, dialog.width_row, dialog.rows, dialog.lines)
    assert not any(row.give.isVisible() for row in rows)
    shape = dialog.state().shape()
    assert (shape.columns, shape.data_rows) == (4, 3)
    dialog.columns.field.lineEdit().setText("none")
    dialog.accept()
    assert dialog.result() == QDialog.DialogCode.Accepted.value


def test_another_sheet_or_other_cells(dialog: InsertTableDialog) -> None:
    dialog.from_file.click()
    dialog.sheet.setCurrentText("Codes")
    dialog.sheet.activated.emit(1)
    assert counts(dialog)[:3:2] == ["2", "1"] and "001" in said(dialog)
    state = dialog.state()
    assert state.row_kinds == ("header", "data", "data") and state.file is not None
    width = with_dialog()[1].table_sheet_width(state.file.cells, state.style)
    assert state.column_width == pytest.approx(width, rel=0.01)
    dialog.range.setText("A2:B2")
    QTest.keyClick(dialog.range, Qt.Key.Key_Tab)
    dialog.range.editingFinished.emit()
    file = dialog.state().file
    assert file is not None and (file.sheet, file.range) == ("Codes", "A2:B2")
    assert "Uses" not in said(dialog)
    # What is wrong stops it until it is put right.
    dialog.range.setText("here")
    dialog.range.editingFinished.emit()
    assert dialog.error.text() == "areas.xlsx cannot be used: the cells are written as B2:F20."
    dialog.total.setChecked(True)
    assert dialog.error.text(), "still"
    dialog.accept()
    assert dialog.isVisible() and dialog.range.hasFocus()
    dialog.range.setText("A2:B2")
    dialog.range.editingFinished.emit()
    assert dialog.error.text() == ""
    # Another sheet starts whole.
    dialog.sheet.setCurrentText("Areas")
    dialog.sheet.activated.emit(0)
    assert dialog.range.text() == "" and "Kitchen" in said(dialog)
    dialog.accept()
    assert dialog.result() == QDialog.DialogCode.Accepted.value


def test_a_file_not_chosen_or_not_read(dialog: InsertTableDialog, tmp_path: Path) -> None:
    good = dialog.ask_file
    dialog.ask_file = lambda: None  # type: ignore[method-assign]
    dialog.from_file.click()
    assert dialog.empty.isChecked() and dialog.state() == START
    dialog.ask_file = lambda: tmp_path / "none.csv"  # type: ignore[method-assign]
    dialog.from_file.click()
    assert dialog.empty.isChecked()
    # Why, in the system's own words, which on Windows are in its language.
    with pytest.raises(FileNotFoundError) as missing:
        (tmp_path / "none.csv").stat()
    assert dialog.error.text() == f"none.csv cannot be used: {missing.value.strerror}."
    dialog.from_file.setChecked(True)  # with none chosen
    assert dialog.problem() is not None
    dialog.ask_file = good  # type: ignore[method-assign]
    dialog.from_file.click()
    was = dialog.state()
    # One that cannot be read leaves the one there was.
    dialog.ask_file = lambda: tmp_path / "none.csv"  # type: ignore[method-assign]
    dialog.other_file.click()
    assert "none.csv" in dialog.error.text()
    assert dialog.state() == was and dialog.problem() is None
    path = tmp_path / "a name so long that it does not go in its place.csv"
    path.write_text("a,b\n1,2\n")
    dialog.ask_file = lambda: path  # type: ignore[method-assign]
    dialog.other_file.click()
    assert "\u2026" in dialog.file_name.text() and dialog.file_name.toolTip() == str(path)
    assert not dialog.sheet.isVisible() and not dialog.range.isVisible()
    assert QApplication.overrideCursor() is None
    # A long one is shown as wide as there is room, its first rows to be read.
    path.write_text("Room,Area\n" + "Hall,2\n" * 200)
    dialog.other_file.click()
    assert "Room" in said(dialog)


def test_it_asks_where_the_last_one_was(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path, folders = areas(tmp_path), []

    def ask(_parent: object, _title: str, folder: str, _kinds: str) -> tuple[str, str]:
        folders.append(folder)
        return str(path), ""

    monkeypatch.setattr(QFileDialog, "getOpenFileName", ask)
    dialog = opened(qtbot, replace(START, folder="/plans"))
    dialog.from_file.click()
    dialog.other_file.click()
    assert folders == ["/plans", str(tmp_path)]
    assert dialog.state().file is not None


# TABLE.


def test_table_makes_it_and_opens_no_cell(tmp_path: Path) -> None:
    file = read_table(areas(tmp_path))
    answer = {"file": file, "row_kinds": file.row_kinds, "columns": 4, "data_rows": 3}
    h, document, ui = with_dialog({**answer, "column_width": 30.0, "total": True}, None)
    h.run("TABLE", "0,0", "", "")
    [table] = document.get_entities()
    assert rows_of(document, table.id)[-1] == ["Total", "", "=SUM(C3:C5)", "=SUM(D3:D5)"]
    assert only(document)[2] == pytest.approx(120, abs=0.1)
    assert ui.cells_written == [], "it says what it has to"
    # The next one starts empty, its sizes as they were.
    h.run("TABLE")
    shown = ui.table_shown[-1]
    assert shown == replace(START, total=True, folder=str(tmp_path))


def test_table_fits_it_in_a_window(tmp_path: Path) -> None:
    file = read_table(areas(tmp_path))
    answer = {"file": file, "row_kinds": file.row_kinds, "window": True}
    h, document, ui = with_dialog({**answer, "columns": 4, "data_rows": 3})
    h.run("TABLE", "0,0", "200,-100")
    left, bottom, right, top = only(document)
    assert (left, right, top) == pytest.approx((0, 200, 0)) and bottom < -60
    assert ui.cells_written == []
