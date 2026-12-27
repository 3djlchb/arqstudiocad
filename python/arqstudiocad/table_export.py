"""A table written to a file (ADR 0069 D8): an Excel workbook or a CSV file.

To Excel go the values, each number with all its figures and shown as its cell
shows it, the formulas Excel has, with what they give, the merged cells, how
wide the columns are and how the cells look: their fills, the color of their
texts, their emphasis and their alignment. A block's picture leaves its cell
empty.

CSV is what the cells show, as AutoCAD's: a number alone goes with no
thousands separator, for a spreadsheet to read it, and one with a currency or a
unit as it is. When the drawing writes its amounts with a decimal comma, so do
the numbers alone, with semicolons between the cells, as spreadsheets in those
languages expect.

Excel needs openpyxl, imported only here and only when used."""

import csv
import re
from collections import Counter
from collections.abc import Callable, Mapping
from decimal import Decimal, InvalidOperation
from html import escape
from io import BytesIO
from pathlib import Path
from typing import TYPE_CHECKING

from arqstudiocad.budget_export import ExcelUnavailableError
from arqstudiocad.core import CadDocument, CadTableCell
from arqstudiocad.currencies import register_of
from arqstudiocad.i18n import tr

if TYPE_CHECKING:
    from openpyxl.cell.cell import Cell
    from openpyxl.worksheet.worksheet import Worksheet

#: The file types it writes, by suffix.
SUFFIXES = (".xlsx", ".csv")

#: What a cell gives: what it shows, its number or whether it is true, how
#: Excel shows it, and its formula as Excel writes it.
type CellOut = tuple[str, float | bool | None, str, str | None]

#: What a name of a sheet cannot have, nor one of a file.
FORBIDDEN = re.compile(r'[\[\]:*?/\\<>|"\x00-\x1f]+')
MOST_IN_NAME = 31
#: The size of the letters of most cells, in points, and those there are.
USUAL_SIZE, LEAST_SIZE, MOST_SIZE = 11, 6, 72
#: How many figures fit across a column of Excel.
LEAST_WIDTH, MOST_WIDTH = 2.0, 255.0
WHITE = (255, 255, 255)


def table_name(document: CadDocument, table: int) -> str:
    """What to call the file and its sheet: its title, or that it is one."""
    cells = document.table_out(table)
    grid = document.table_grid(table)
    whole = (0, 0, 0, len(cells[0]) - 1)
    title = cells[0][0][0] if whole in map(tuple, grid.merged) else ""
    # Excel takes no quotes at its ends.
    name = " ".join(FORBIDDEN.sub(" ", title).split())[:MOST_IN_NAME].strip(" '.")
    return name or tr("Table")


def export_table(document: CadDocument, table: int, path: Path) -> None:
    """Writes ``table`` to ``path``, as CSV or Excel by its suffix. Raises
    ValueError for another suffix, ExcelUnavailableError without openpyxl,
    and OSError when the file cannot be written."""
    suffix = path.suffix.lower()
    if suffix not in SUFFIXES:
        raise ValueError(tr("A table is exported to .xlsx or .csv, not {suffix}.", suffix=suffix))
    if suffix == ".csv":
        decimal = register_of(document).decimal
        rows = [[_said(cell, decimal) for cell in row] for row in document.table_out(table)]
        with path.open("w", encoding="utf-8-sig", newline="") as file:
            csv.writer(file, delimiter=";" if decimal == "," else ",").writerows(rows)
        return
    # Whole before the file there is goes.
    path.write_bytes(_workbook(document, table))


def _plain(text: str) -> str:
    """What a cell shows: an item of a list has a tab after its mark."""
    return text.replace("\t", " ")


# CSV


def _said(cell: CellOut, decimal: str) -> str:
    """A cell in CSV; a number alone has the decimals it shows if they are
    all it has."""
    text, held, code, _ = cell
    # What goes round a number, as its currency, is not lost.
    if held is None or isinstance(held, bool) or '"' in code or code.startswith("dd/"):
        return _plain(text)
    percent = code.endswith("%")
    number = Decimal(f"{held:.15g}") * (100 if percent else 1)
    figures = text.strip().rstrip("%").rstrip().replace(",", "")
    try:
        same = Decimal(figures) == number
    except InvalidOperation:
        same = False
    said = figures if same else f"{number.normalize():f}"
    return said.replace(".", decimal) + ("%" if percent else "")


# Excel


def _workbook(document: CadDocument, table: int) -> bytes:
    try:
        from openpyxl import Workbook
        from openpyxl.cell.cell import MergedCell
        from openpyxl.utils import get_column_letter
    except ImportError as error:
        raise ExcelUnavailableError(
            tr("Excel export needs openpyxl, which is not installed. Export to CSV instead.")
        ) from error
    book = Workbook()
    sheet = book.active
    assert sheet is not None
    sheet.title = table_name(document, table)
    cells = document.table_out(table)
    looks = document.table_texts(table)
    dress = _dresser(Counter(look.height for row in looks for look in row).most_common(1)[0][0])
    gave: dict[str, tuple[str, str]] = {}
    for row, (outs, own) in enumerate(zip(cells, looks, strict=True), 1):
        for column, (out, look) in enumerate(zip(outs, own, strict=True), 1):
            cell = sheet.cell(row, column)
            assert not isinstance(cell, MergedCell)  # none is until the end
            _fill(cell, out, gave)
            dress(cell, look, out)
    widths = _widths(document, table, cells)
    for column, width in enumerate(widths, 1):
        sheet.column_dimensions[get_column_letter(column)].width = width
    _merge(sheet, document.table_grid(table).merged)
    file = BytesIO()
    book.save(file)
    return _with_results(file.getvalue(), gave) if gave else file.getvalue()


def _fill(cell: "Cell", out: CellOut, gave: dict[str, tuple[str, str]]) -> None:
    """What ``cell`` holds; ``gave`` takes what its formula gives, with the
    kind Excel gives it."""
    from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE

    text, held, code, formula = out
    text = str(ILLEGAL_CHARACTERS_RE.sub(" ", _plain(text)))
    if formula is not None:
        cell.value = f"={formula}"
        match held:
            case bool():
                gave[cell.coordinate] = ("b", str(int(held)))
            case float():
                gave[cell.coordinate] = ("n", repr(held).removesuffix(".0"))
            case _ if text == "####":
                gave[cell.coordinate] = ("e", "#VALUE!")
            case _:
                gave[cell.coordinate] = ("str", text)
    elif held is not None:
        cell.value = held
    elif text:
        cell.value = text
        # Whatever it begins with, it is a text.
        cell.data_type = "s"
    if code:
        cell.number_format = code


#: Where a text goes in its cell, from left to right and from top to bottom.
ACROSS, UP = ("left", "center", "right"), ("top", "center", "bottom")


def _dresser(usual: float) -> "Callable[[Cell, CadTableCell, CellOut], None]":
    """What gives a cell its look; ``usual`` is how high most texts are."""
    from openpyxl.styles import Alignment, Font, PatternFill

    fonts: dict[object, Font] = {}
    fills: dict[object, PatternFill] = {}
    places: dict[object, Alignment] = {}

    def dress(cell: "Cell", look: CadTableCell, out: CellOut) -> None:
        fill = None if look.fill is None else _hex(look.fill.display_rgb(WHITE))
        color = None
        if look.color.kind in ("index", "rgb"):
            color = _hex(look.color.display_rgb(WHITE))
            if color == (fill or "FFFFFF"):
                color = None  # it would not be seen
        size = round(min(max(USUAL_SIZE * look.height / usual, LEAST_SIZE), MOST_SIZE), 1)
        letters = (size, look.bold, look.italic, look.underline, color)
        if letters != (USUAL_SIZE, False, False, False, None):
            if letters not in fonts:
                fonts[letters] = Font(
                    name="Calibri",
                    size=size,
                    bold=look.bold,
                    italic=look.italic,
                    underline="single" if look.underline else None,
                    color=color,
                )
            cell.font = fonts[letters]
        if fill is not None:
            if fill not in fills:
                fills[fill] = PatternFill("solid", start_color=fill)
            cell.fill = fills[fill]
        # A number does not go in lines: Excel would say it does not fit.
        lines = out[1] is None
        place = (look.alignment, look.justified, look.quarters, look.indent, lines)
        if place not in places:
            up, across = divmod(look.alignment - 1, 3)
            places[place] = Alignment(
                horizontal="justify" if look.justified else ACROSS[across],
                vertical=UP[up],
                wrap_text=lines,
                text_rotation={1: 90, 3: 180}.get(look.quarters, 0),
                indent=look.indent,
            )
        cell.alignment = places[place]

    return dress


def _hex(color: tuple[int, int, int]) -> str:
    return "{:02X}{:02X}{:02X}".format(*color)


def _widths(document: CadDocument, table: int, cells: list[list[CellOut]]) -> list[float]:
    """How many figures fit across each column: as many as in the table, or
    those of its longest number, which Excel shows whole or not at all."""
    widths = document.table_figures(table)
    for column, room in enumerate(widths):
        numbers = [len(row[column][0]) + 1 for row in cells if row[column][1] is not None]
        widths[column] = min(max(room, LEAST_WIDTH, *numbers), MOST_WIDTH)
    return widths


def _merge(sheet: "Worksheet", merged: list[tuple[int, int, int, int]]) -> None:
    for top, left, bottom, right in merged:
        sheet.merge_cells(
            start_row=top + 1, start_column=left + 1, end_row=bottom + 1, end_column=right + 1
        )


#: A cell with a formula, as openpyxl writes it: with nothing of what it gives.
FORMULA = re.compile(rb'<c r="([A-Z]+[0-9]+)"([^>]*)>(<f>[^<]*</f>)<v\s*(?:/>|></v>)</c>')


def _with_results(book: bytes, gave: Mapping[str, tuple[str, str]]) -> bytes:
    """``book`` with what its formulas give, which openpyxl does not write:
    for the programs that show a workbook and do not work it out."""
    from zipfile import ZIP_DEFLATED, ZipFile

    def put(match: re.Match[bytes]) -> bytes:
        kind, says = gave[match[1].decode()]
        head = b'<c r="%s"%s t="%s">' % (match[1], match[2], kind.encode())
        return head + match[3] + b"<v>" + escape(says).encode() + b"</v></c>"

    new = BytesIO()
    with ZipFile(BytesIO(book)) as parts, ZipFile(new, "w", ZIP_DEFLATED) as made:
        for part in parts.infolist():
            content = parts.read(part)
            if part.filename == "xl/worksheets/sheet1.xml":
                content = FORMULA.sub(put, content)
            made.writestr(part, content)
    return new.getvalue()


__all__ = ["SUFFIXES", "export_table", "table_name"]
