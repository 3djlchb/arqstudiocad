"""A table written to a file (ADR 0069 D8, delivery 8b): what goes to Excel and
to CSV, TABLEEXPORT (EXPORTATABLA) and the menu of a table's cells."""

import csv
import sys
from datetime import datetime
from pathlib import Path
from zipfile import ZipFile

import pytest
from openpyxl import load_workbook
from openpyxl.worksheet.worksheet import Worksheet
from PySide6.QtWidgets import QFileDialog, QWidget
from pytestqt.qtbot import QtBot
from test_block_tables import furnished, rows_of
from test_commands import Harness
from test_commands import harness as harness_of
from test_table_editor import B3
from test_table_files import made
from test_table_tools import Editor
from test_tables import drawing
from ui_fakes import QuietUi

from arqstudiocad.block_tables import template_table
from arqstudiocad.budget_export import ExcelUnavailableError
from arqstudiocad.core import CadColor, CadDocument, CadNumberFormat
from arqstudiocad.events import CommandCancelled
from arqstudiocad.points import NO_SNAP
from arqstudiocad.table_export import _said, export_table, table_name
from arqstudiocad.table_files import read_table
from arqstudiocad.ui.qt_services import QtUiServices

MONEY = CadNumberFormat("currency", 2, True, "S/ ")


def rooms(document: CadDocument) -> int:
    """A table with a title, a header, two rooms, some odd cells and a total."""
    table, _ = document.add_table((0, 0), 4, 40.0, 4)
    rows = (
        ("Rooms: [ground] floor",),
        ("Room", "Area", "Cost", "Day"),
        ("Hall", "24.50", "1234.5", "15/03/2027"),
        ("001", "12", "=B4*0.1/3", "=NE(B3,B4)"),
        ("=A1", "8.25%", '=IF(B4>5,"a<b","")', "=B3/0"),
        ("Total", "=SUM(B3:B4)", "=SERIAL()", "\u2022\tone\n\u2022\ttwo"),
    )
    cells = [(r, c, text) for r, row in enumerate(rows) for c, text in enumerate(row)]
    document.set_table_cells(table, cells)
    document.set_table_number_format(table, (2, 2, 3, 2), MONEY)
    return table


def sheet_of(path: Path, results: bool = False) -> Worksheet:
    sheet = load_workbook(path, data_only=results).active
    assert isinstance(sheet, Worksheet)
    return sheet


def column(sheet: Worksheet, letter: str) -> list[object]:
    return [cell.value for cell in sheet[letter]]


def csv_rows(path: Path, delimiter: str = ",") -> list[list[str]]:
    assert path.read_bytes().startswith(b"\xef\xbb\xbf"), "accents are read"
    return list(csv.reader(path.open(encoding="utf-8-sig", newline=""), delimiter=delimiter))


# Excel


def test_excel_gets_values_formulas_and_what_they_give(tmp_path: Path) -> None:
    document = drawing()[1]
    table = rooms(document)
    path = tmp_path / "rooms.xlsx"
    export_table(document, table, path)
    sheet = sheet_of(path)
    assert sheet.title == "Rooms ground floor"
    title = "Rooms: [ground] floor"
    assert column(sheet, "A") == [title, "Room", "Hall", "001", "=A1", "Total"]
    assert column(sheet, "B") == [None, "Area", 24.5, 12, 0.0825, "=SUM(B3:B4)"]
    assert column(sheet, "C") == [None, "Cost", 1234.5, "=B4*0.1/3", '=IF(B4>5,"a<b","")', 1]
    assert column(sheet, "D")[2:] == [
        datetime(2027, 3, 15), "=B3<>B4", "=B3/0", "\u2022 one\n\u2022 two"
    ]  # fmt: skip
    given = sheet_of(path, results=True)
    assert [given[at].value for at in ("B6", "C4", "C5", "D4", "D5")] == [
        36.5, pytest.approx(0.4, abs=1e-14), "a<b", True, "#VALUE!"
    ]  # fmt: skip
    formats = [sheet[at].number_format for at in ("B3", "B4", "B5", "C3", "C4", "D3")]
    money = '"S/ "#,##0.00'
    assert formats == ["0.00", "General", "0.00%", money, money, "dd/mm/yyyy"]
    assert [str(area) for area in sheet.merged_cells.ranges] == ["A1:D1"]


def test_a_text_is_never_a_formula_in_excel(tmp_path: Path) -> None:
    document = drawing()[1]
    path = tmp_path / "sums.csv"
    path.write_text("a,b\n1,=A2+1\n2,#REF!\n")
    table = made(document, read_table(path))
    export_table(document, table, tmp_path / "sums.xlsx")
    cells = [sheet_of(tmp_path / "sums.xlsx")[at] for at in ("B2", "B3")]
    assert [(cell.value, cell.data_type) for cell in cells] == [("=A2+1", "s"), ("#REF!", "s")]


def test_excel_gets_how_the_cells_look(tmp_path: Path) -> None:
    document = drawing()[1]
    table = rooms(document)
    red, blue = CadColor.from_rgb(200, 0, 0), CadColor.from_rgb(0, 0, 90)
    white = CadColor.from_rgb(255, 255, 255)
    document.set_table_fill(table, (1, 0, 1, 1), blue)
    document.set_table_text_color(table, (1, 0, 1, 0), white)
    document.set_table_text_color(table, (2, 0, 2, 0), red)
    document.set_table_text_color(table, (3, 0, 3, 0), white)
    document.set_table_text_color(table, (4, 0, 4, 0), CadColor.from_index(7))
    document.set_table_emphasis(table, (2, 0, 2, 0), bold=True, italic=True, underline=True)
    document.align_table_cells(table, (2, 0, 2, 0), "left", "bottom")
    document.turn_table_text(table, (2, 1, 2, 1), 1)
    document.align_table_cells(table, (3, 0, 5, 0), "left", "middle")
    document.justify_table_text(table, (4, 0, 4, 0))
    document.indent_table_text(table, (5, 0, 5, 0))
    document.set_table_sizes(table, columns=[(0, 80.0)])
    document.set_table_text_height(table, (3, 0, 3, 0), 9.0)
    export_table(document, table, tmp_path / "rooms.xlsx")
    sheet = sheet_of(tmp_path / "rooms.xlsx")
    fills = [sheet[at].fill.start_color.rgb for at in ("A2", "B2", "C2")]
    assert fills == ["0000005A", "0000005A", "00000000"]
    colors = [sheet[at].font.color for at in ("A2", "A3", "A4", "A5", "B2")]
    seen = [color.rgb if color is not None and color.type == "rgb" else None for color in colors]
    assert seen == ["00FFFFFF", "00C80000", None, "00000000", None], "white on white is not seen"
    font = sheet["A3"].font
    assert (font.b, font.i, font.u) == (True, True, "single")
    assert not sheet["B3"].font.b
    # As high as the letters of the table, in proportion.
    assert [sheet[at].font.sz for at in ("A1", "A3", "A4")] == [14.7, 11, 22]
    place = sheet["A3"].alignment
    assert (place.horizontal, place.vertical, place.wrap_text) == ("left", "bottom", True)
    assert sheet["A1"].alignment.horizontal == "center"
    # Two that differ in one thing alone.
    left, justified, indented = (sheet[at].alignment for at in ("A4", "A5", "A6"))
    assert [each.horizontal for each in (left, justified, indented)] == ["left", "justify", "left"]
    assert (left.vertical, indented.vertical) == ("center", "center")
    assert (left.indent, indented.indent) == (0, 1)
    assert [sheet[at].alignment.wrap_text for at in ("C4", "C5")] == [None, True]
    assert sheet["B4"].alignment.textRotation == 0
    assert sheet["B3"].alignment.textRotation == 90 and not sheet["B3"].alignment.wrap_text
    widths = [sheet.column_dimensions[letter].width for letter in "ABC"]
    assert widths[0] == pytest.approx(77 / (0.8 * 4.5), abs=0.01), "as many figures fit"
    # A number does not fit in fewer than its own.
    assert widths[1] < widths[2] == len("S/ 1,234.50") + 1


def test_what_excel_cannot_take_is_made_so_it_can(tmp_path: Path) -> None:
    document = drawing()[1]
    table = rooms(document)
    document.set_table_cells(table, [(2, 0, "one\x01two"), (3, 0, '="a<"&"\x02b"')])
    document.set_table_cells(table, [(5, 1, "=B4*2")])
    document.turn_table_text(table, (2, 0, 2, 0), 3)
    document.set_table_text_height(table, (2, 0, 2, 0), 0.5)
    document.set_table_text_height(table, (3, 0, 3, 0), 900.0)
    document.set_table_sizes(table, columns=[(1, 1.0), (3, 99999.0)])
    path = tmp_path / "rooms.xlsx"
    export_table(document, table, path)
    sheet = sheet_of(path)
    assert sheet["A3"].value == "one two" and sheet_of(path, results=True)["A4"].value == "a< b"
    with ZipFile(path) as parts:
        # Some programs would show 24.0.
        assert b"<f>B4*2</f><v>24</v>" in parts.read("xl/worksheets/sheet1.xml")
    assert [sheet[at].font.sz for at in ("A3", "A4")] == [6, 72]
    assert sheet["A3"].alignment.textRotation == 180
    # The widest number tells it: 24.50, 8.25% and one more.
    assert [sheet.column_dimensions[at].width for at in "BD"] == [6, 255]


def test_what_goes_out_comes_back_the_same(tmp_path: Path) -> None:
    document = drawing()[1]
    table = rooms(document)
    export_table(document, table, tmp_path / "rooms.xlsx")
    file = read_table(tmp_path / "rooms.xlsx")
    assert file.row_kinds == ("title", "header", "data")
    back = made(document, file)

    def shown(table: int) -> list[list[str]]:
        rows = document.table_texts(table)
        return [[cell.shown.replace("\t", " ") for cell in row] for row in rows]

    was = shown(table)
    was[4][3] = "#VALUE!"
    assert [row[1:] if at == 0 else row for at, row in enumerate(shown(back))] == [
        row[1:] if at == 0 else row for at, row in enumerate(was)
    ]
    assert rows_of(document, back)[0][0] == "Rooms: [ground] floor"
    assert document.table_grid(back).merged == document.table_grid(table).merged


def test_a_table_of_blocks_goes_without_their_pictures(tmp_path: Path) -> None:
    document = furnished()
    table, _ = document.add_block_table((0, 0), template_table("budget"))
    export_table(document, table, tmp_path / "budget.xlsx")
    sheet = sheet_of(tmp_path / "budget.xlsx")
    rows = [[cell.value for cell in row] for row in sheet.iter_rows()]
    assert rows[1][2] == "Block" and all(row[2] is None for row in rows[3:6])
    amounts = {sheet.cell(at + 1, 12).number_format for at, row in enumerate(rows) if row[11]}
    assert '"$ "0.00' in amounts and '"\u20ac "0.00' in amounts


def test_a_table_is_called_by_its_title(tmp_path: Path) -> None:
    document = drawing()[1]
    table = rooms(document)
    assert table_name(document, table) == "Rooms ground floor"
    for title, name in (
        ("", "Table"),
        ("'Doors / windows'", "Doors windows"),
        ("a" * 40, "a" * 31),
        ("??", "Table"),
    ):
        document.set_table_cells(table, [(0, 0, title)])
        assert table_name(document, table) == name
    document.set_table_cells(table, [(0, 0, "Rooms")])
    document.unmerge_table_cells(table, (0, 0, 0, 3))
    assert table_name(document, table) == "Table", "a header says a column's name"


# CSV


def test_csv_says_what_the_cells_show(tmp_path: Path) -> None:
    document = drawing()[1]
    table = rooms(document)
    path = tmp_path / "rooms.csv"
    export_table(document, table, path)
    rows = csv_rows(path)
    assert rows[0] == ["Rooms: [ground] floor", "", "", ""]
    assert rows[2] == ["Hall", "24.50", "S/ 1,234.50", "15/03/2027"]
    assert rows[3] == ["001", "12", "S/ 0.40", "TRUE"]
    assert rows[4] == [rows[0][0], "8.25%", "a<b", "####"]
    assert rows[5] == ["Total", "36.5", "1", "\u2022 one\n\u2022 two"]


def test_csv_has_numbers_that_a_spreadsheet_reads(tmp_path: Path) -> None:
    document = drawing()[1]
    table, _ = document.add_table((0, 0), 2, 40.0, 5, row_kinds=("data", "data", "data"))
    texts = ("1,234,567.50", "=PMT(1%,12,-1000)", "=1/3", "=2/3*10%", "1e3", "-0.5")
    document.set_table_cells(table, [(row, 0, text) for row, text in enumerate(texts)])
    path = tmp_path / "numbers.csv"
    export_table(document, table, path)
    said = [row[0] for row in csv_rows(path)]
    # One that is rounded has the figures it does not show.
    assert said[:2] == ["1234567.50", "88.8487886783417"]
    assert said[2] == "0.333333333333333" and said[4:6] == ["1e3", "-0.5"]
    # With a decimal comma, as the drawing writes its amounts.
    currencies, principal = document.currencies
    document.set_currencies(currencies, principal, ".", ",")
    export_table(document, table, path)
    amounts = [(3, 0, "$ 1.234,50"), (4, 0, "=10^13+10^3")]
    document.set_table_cells(table, amounts)
    export_table(document, table, path)
    said = [row[0] for row in csv_rows(path, ";")]
    assert said[3:5] == ["$ 1.234,50", "10000000001000"], "all its figures"
    assert said[:2] == ["1234567,50", "88,8487886783417"]


def test_a_number_that_is_not_read_as_written_goes_as_it_is() -> None:
    assert _said(("1.234.567", 1234567.0, "#,##0", None), ".") == "1234567"


def test_another_type_and_no_openpyxl_are_told(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    document = drawing()[1]
    table = rooms(document)
    with pytest.raises(ValueError, match=r"not \.ods"):
        export_table(document, table, tmp_path / "rooms.ods")
    monkeypatch.setitem(sys.modules, "openpyxl", None)
    path = tmp_path / "rooms.xlsx"
    path.write_text("the one there was")
    with pytest.raises(ExcelUnavailableError, match="needs openpyxl"):
        export_table(document, table, path)
    assert path.read_text() == "the one there was"
    export_table(document, table, tmp_path / "rooms.csv")


# TABLEEXPORT


def harness(path: Path | None) -> tuple[Harness, CadDocument, QuietUi]:
    ui = QuietUi(export_path=path)
    h = harness_of(ui)
    document = h.session.new_document()
    return h, document, ui


def reasons(h: Harness) -> list[str]:
    return [event.reason for event in h.of(CommandCancelled)]


def test_it_writes_the_table_selected_or_the_one_picked(tmp_path: Path) -> None:
    path = tmp_path / "rooms.CSV"
    h, document, ui = harness(path)
    table = rooms(document)
    line, _ = document.add_line((0, 50), (5, 55))
    h.session.select(document, [table, line])
    steps = len(list(document.undo_history))
    h.run("TABLEEXPORT")
    assert ui.asked[-1] == f"export table {document.name} - Rooms ground floor.xlsx"
    assert h.messages()[-1] == f"Table exported to {path}."
    assert csv_rows(path)[1] == ["Room", "Area", "Cost", "Day"]
    assert len(list(document.undo_history)) == steps, "the drawing stays as it was"
    path.unlink()
    h.session.clear_selection(document)
    h.run("TABLEEXPORT")
    assert h.prompts()[-1] == "Pick the table to export:"
    assert h.session.drafting.override == NO_SNAP
    h.run("0,100")
    assert h.messages()[-1] == "There is no table at that point." and not path.exists()
    h.run("10,-15")
    assert path.exists()
    # Of two selected, one is picked.
    other, _ = document.add_table((500, 0), 1, 40.0, 1)
    h.session.select(document, [table, other])
    h.run("TABLEEXPORT")
    assert h.prompts()[-1] == "Pick the table to export:"
    h.run("510,-15")
    assert len(csv_rows(path)[0]) == 1


def test_cancelled_or_failing_it_writes_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    h, document, ui = harness(None)
    table = rooms(document)

    def run(path: Path | None) -> str:
        ui.export_path = path
        h.session.select(document, [table])
        h.run("TABLEEXPORT")
        return reasons(h)[-1]

    run(None)
    assert len(reasons(h)) == 1
    assert run(tmp_path / "rooms.pdf") == "A table is exported to .xlsx or .csv, not .pdf."
    for name in ("rooms.csv", "rooms.xlsx"):
        assert run(tmp_path / "missing" / name).startswith(f"{name} could not be written: ")
    monkeypatch.setitem(sys.modules, "openpyxl", None)
    assert "needs openpyxl" in run(tmp_path / "rooms.xlsx")
    assert list(tmp_path.iterdir()) == []


def test_without_an_interface_the_file_is_typed(tmp_path: Path) -> None:
    h, document = drawing()
    h.session.select(document, [rooms(document)])
    h.run("TABLEEXPORT")
    assert h.prompts()[-1] == "File to export to (.xlsx or .csv):"
    h.run(str(tmp_path / "rooms.csv"))
    assert len(csv_rows(tmp_path / "rooms.csv")) == 6


def test_the_menu_of_the_cells_exports_their_table(qtbot: QtBot, tmp_path: Path) -> None:
    table = Editor(qtbot)
    path = tmp_path / "table.csv"
    suggested: list[str] = []

    def choose(name: str) -> Path:
        suggested.append(name)
        return path

    table.ui.choose_table_export_path = choose  # type: ignore[method-assign, assignment]
    table.click(B3)
    menu = table.menu(B3)
    assert menu is not None
    [export] = [action for action in menu.actions() if action.objectName() == "export"]
    assert export.text() == "Export Table\u2026"
    export.trigger()
    assert csv_rows(path) == [["T", "", ""], ["A", "B", "C"], ["1", "2", "3"], ["4", "5", "6"]]
    assert suggested == [f"{Path(table.document.name).stem} - T.xlsx"]


def test_the_save_dialog_is_the_budget_s(
    qtbot: QtBot, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    parent = QWidget()
    qtbot.addWidget(parent)
    titles: list[str] = []

    def dialog(_parent: QWidget, title: str, _start: str, filters: str) -> tuple[str, str]:
        titles.append(title)
        return str(tmp_path / "rooms"), filters.split(";;")[1]

    monkeypatch.setattr(QFileDialog, "getSaveFileName", dialog)
    services = QtUiServices(parent)
    assert services.choose_table_export_path("Rooms.xlsx") == tmp_path / "rooms.csv"
    assert titles == ["Export table"]
