"""A table from a file (ADR 0069 D8): the cells of a sheet of an Excel
workbook, or of a CSV file, as the core takes them.

It is a copy of what the file says: Excel's formulas come as their last
values and nothing in it is run. Hidden rows and columns stay out, and so do
the empty ones round the cells. A file is data from outside: one too big is
refused before it is read.

Excel needs openpyxl, imported only here and only when used."""

import re
from collections.abc import Mapping, Sequence
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from pathlib import Path
from typing import TYPE_CHECKING, Literal

from arqstudiocad.budget_export import ExcelUnavailableError
from arqstudiocad.core import CadNumberFormat, CadTableSheet
from arqstudiocad.csv_files import read_csv
from arqstudiocad.i18n import tr
from arqstudiocad.tables import MOST_CELLS, MOST_COLUMNS, RowKinds, TableFile

if TYPE_CHECKING:
    from zipfile import ZipFile

    from openpyxl.cell.cell import Cell, MergedCell
    from openpyxl.worksheet.cell_range import CellRange
    from openpyxl.worksheet.worksheet import Worksheet

#: The file types, by suffix.
SUFFIXES = (".xlsx", ".xlsm", ".csv", ".txt")
#: The most a file has, in bytes: as it is, and an Excel one opened.
MOST_BYTES, MOST_OPENED = 20_000_000, 60_000_000
#: The most cells merged in the whole workbook: openpyxl makes them one by one.
MOST_MERGED = 2_000_000
#: How many characters fit across a column of a sheet that does not say, and
#: the least and the most across one of a CSV file.
USUAL_WIDTH, LEAST_WIDTH, MOST_WIDTH = 8.43, 5, 50
#: The last cell of a sheet of Excel.
LAST_ROW, LAST_COLUMN = 1_048_576, 16_384

type Unit = Literal["number", "currency", "distance", "area", "volume"]
type SheetCell = tuple[str, bool, CadNumberFormat | None]
type Box = tuple[int, int, int, int]

EMPTY: SheetCell = ("", False, None)


def read_table(path: Path, sheet: str = "", cells: str = "") -> TableFile:
    """The cells of ``path``: of its ``sheet``, or the one Excel shows first,
    and of those only ``cells``, as ``B2:F20``. Raises ValueError for a file
    of another kind, too big or not what it says, ExcelUnavailableError
    without openpyxl, and OSError when it cannot be read."""
    suffix = path.suffix.lower()
    if suffix not in SUFFIXES:
        raise ValueError(tr("a table is read from .xlsx or .csv, not {suffix}", suffix=suffix))
    if path.stat().st_size > MOST_BYTES:
        raise ValueError(tr("the file is too big"))
    if suffix in (".csv", ".txt"):
        rows = _csv_cells(path)
        found = _table(rows, [], _csv_widths(rows))
        return TableFile(path, found, _kinds(rows))
    return _read_excel(path, sheet, cells)


def _table(
    rows: Sequence[Sequence[SheetCell]], merged: list[Box], widths: list[float]
) -> CadTableSheet:
    if not rows:
        raise ValueError(tr("it has no cells with anything in them"))
    if len(widths) > MOST_COLUMNS:
        raise ValueError(tr("a table has at most {most} columns", most=MOST_COLUMNS))
    if len(widths) * len(rows) > MOST_CELLS:
        raise ValueError(tr("a table has at most {most} cells", most=MOST_CELLS))
    return CadTableSheet(rows, merged, widths)


def _kinds(rows: Sequence[Sequence[SheetCell]]) -> RowKinds:
    """A first row with only one text is a title."""
    says = sum(1 for cell in rows[0] if cell[0])
    if len(rows[0]) > 1 and says == 1 and len(rows) > 2:
        return ("title", "header", "data")
    return ("header", "data", "data")


def _trimmed(rows: list[list[SheetCell]]) -> list[list[SheetCell]]:
    """The rows and columns from the first cells that say something to the
    last ones."""
    full = [at for at, row in enumerate(rows) if any(cell[0] for cell in row)]
    if not full:
        return []
    columns = [at for row in rows for at, cell in enumerate(row) if cell[0]]
    top, bottom, left, right = full[0], full[-1], min(columns), max(columns)
    inside = [[*row, *[EMPTY] * (right + 1 - len(row))] for row in rows[top : bottom + 1]]
    return [row[left : right + 1] for row in inside]


# CSV

#: A number with a point for its decimals, and one with a comma for them; none
#: begins with more than one 0, as codes do.
POINT = re.compile(r"[-+]?(0|[1-9]\d*|[1-9]\d{0,2}(,\d{3})+)(\.\d+)?%?")
COMMA = re.compile(r"[-+]?(0|[1-9]\d*|[1-9]\d{0,2}(\.\d{3})+)(,\d+)?%?")
SWAP = str.maketrans(",.", ".,")


def _csv_cells(path: Path) -> list[list[SheetCell]]:
    read, delimiter = read_csv(path)
    # Those that separate with semicolons keep the comma for the decimals.
    commas = delimiter == ";" and any(
        "," in text and COMMA.fullmatch(text.strip()) for row in read for text in row
    )
    return _trimmed([[_csv_cell(text, commas) for text in row] for row in read])


def _csv_cell(text: str, commas: bool) -> SheetCell:
    text = _clean(text)
    if (COMMA if commas else POINT).fullmatch(text):
        return (text.translate(SWAP) if commas else text, True, None)
    return (text, False, None)


def _csv_widths(rows: Sequence[Sequence[SheetCell]]) -> list[float]:
    """As wide as the longest line of each column needs; a title goes across
    them all."""
    below = rows[1:] if rows and _kinds(rows)[0] == "title" else rows
    widths = []
    for column in zip(*below, strict=True):
        longest = max(len(line) for cell in column for line in (cell[0] or " ").split("\n"))
        widths.append(float(min(MOST_WIDTH, max(LEAST_WIDTH, longest + 1))))
    return widths


def _clean(text: str) -> str:
    """``text`` without what cannot be drawn, its lines kept."""
    lines = text.replace("\r\n", "\n").replace("\r", "\n").strip().split("\n")
    return "\n".join(
        "".join(each if each.isprintable() else " " for each in line).rstrip() for line in lines
    )


# Excel


def _read_excel(path: Path, name: str, cells: str) -> TableFile:
    try:
        from openpyxl import load_workbook
        from openpyxl.utils.exceptions import InvalidFileException
    except ImportError as error:
        raise ExcelUnavailableError(
            tr("Excel files need openpyxl, which is not installed. Use CSV instead.")
        ) from error
    from xml.etree.ElementTree import ParseError
    from zipfile import BadZipFile, ZipFile

    broken = (InvalidFileException, BadZipFile, ParseError, LookupError, TypeError, ValueError)
    try:
        with ZipFile(path) as parts:
            big = sum(part.file_size for part in parts.infolist()) > MOST_OPENED
            big = big or _merged(parts) > MOST_MERGED
        book = None if big else load_workbook(path, data_only=True, keep_links=False)
    except broken as error:
        raise ValueError(tr("it is not an Excel workbook")) from error
    if book is None:
        raise ValueError(tr("the file is too big"))
    try:
        sheets = {sheet.title: sheet for sheet in book.worksheets}
        if not sheets:
            raise ValueError(tr("it has no sheets"))
        first = book.active
        chosen = first.title if first is not None and first.title in sheets else next(iter(sheets))
        if name:
            if name not in sheets:
                raise ValueError(tr("it has no sheet {name}", name=name))
            chosen = name
        rows, merged, widths = _sheet(sheets[chosen], cells)
        found = _table(rows, merged, widths)
        return TableFile(path, found, _kinds(rows), list(sheets), chosen, cells)
    finally:
        book.close()


MERGED = re.compile(rb"""<(?:\w+:)?mergeCell\s[^>]*?ref=["']([A-Z]+[0-9]+:[A-Z]+[0-9]+)["']""")


def _merged(parts: "ZipFile") -> int:
    """How many cells are merged with others in the sheets of a workbook."""
    count = 0
    for name in parts.namelist():
        if name.startswith("xl/worksheets/") and name.endswith(".xml"):
            for match in MERGED.finditer(parts.read(name)):
                if (box := read_range(match[1].decode())) is not None:
                    count += (box[2] - box[0] + 1) * (box[3] - box[1] + 1)
    return count


def read_range(text: str) -> Box | None:
    """The first row and column of ``text``, as ``B2:F20``, and its last
    ones, from 1; None for nothing. Raises ValueError for what is none."""
    text = "".join(text.split()).replace("$", "").upper()
    if not text:
        return None
    match = re.fullmatch(r"([A-Z]{1,3})([1-9]\d{0,6})(?::([A-Z]{1,3})([1-9]\d{0,6}))?", text)
    if match is not None:
        left, top, right, bottom = match.groups()
        columns = sorted((_column(left), _column(right or left)))
        rows = sorted((int(top), int(bottom or top)))
        if columns[1] <= LAST_COLUMN and rows[1] <= LAST_ROW:
            return rows[0], columns[0], rows[1], columns[1]
    raise ValueError(tr("the cells are written as B2:F20"))


def _column(letters: str) -> int:
    number = 0
    for letter in letters:
        number = number * 26 + ord(letter) - ord("A") + 1
    return number


def _sheet(sheet: "Worksheet", cells: str) -> tuple[list[list[SheetCell]], list[Box], list[float]]:
    """What ``sheet`` shows in ``cells``: its rows, those merged and how wide
    its columns are."""
    asked = read_range(cells)
    said = {at: _cell(cell) for at, cell in sheet._cells.items() if cell.value is not None}
    said = {at: cell for at, cell in said.items() if cell[0]}
    ends = {(area.min_row, area.min_col): area for area in sheet.merged_cells.ranges}
    top, left, bottom, right = asked or _around(said, ends)
    seen_columns, widths = _columns(sheet, left, right)
    lines = sheet.row_dimensions
    seen_rows = [at for at in range(top, bottom + 1) if at not in lines or not lines[at].hidden]
    if len(seen_rows) * len(seen_columns) > MOST_CELLS:
        raise ValueError(tr("a table has at most {most} cells", most=MOST_CELLS))
    rows = [[said.get((row, column), EMPTY) for column in seen_columns] for row in seen_rows]
    merged = []
    for at, area in ends.items():
        across = [k for k, c in enumerate(seen_columns) if area.min_col <= c <= area.max_col]
        down = [k for k, r in enumerate(seen_rows) if area.min_row <= r <= area.max_row]
        if across and down:
            merged.append((down[0], across[0], down[-1], across[-1]))
            # What it says is in its first cell, which may be hidden.
            rows[down[0]][across[0]] = said.get(at, EMPTY)
    for place, column in enumerate(zip(*rows, strict=True)):
        # A number is seen whole, as Excel widens a column for it.
        widths[place] = max([widths[place], *(_length(cell) + 1.0 for cell in column if cell[1])])
    return (rows if any(c[0] for row in rows for c in row) else []), merged, widths


def _around(
    said: Mapping[tuple[int, int], SheetCell], ends: "Mapping[tuple[int, int], CellRange]"
) -> Box:
    """From the first row and column with something in them to the last ones,
    with those merged with them; those of no cells with none."""
    if not said:
        return (1, 1, 0, 0)
    last = [(ends[at].max_row, ends[at].max_col) if at in ends else at for at in said]
    return (
        min(row for row, _ in said),
        min(column for _, column in said),
        max(row for row, _ in last),
        max(column for _, column in last),
    )


def _columns(sheet: "Worksheet", left: int, right: int) -> tuple[list[int], list[float]]:
    """The columns of ``sheet`` not hidden, and how many characters fit
    across each. A width is said once for several alike."""
    usual = sheet.sheet_format.defaultColWidth or USUAL_WIDTH
    widths = dict.fromkeys(range(left, right + 1), usual)
    for own in sheet.column_dimensions.values():
        for at in range(max(own.min or 0, left), min(own.max or 0, right) + 1):
            widths[at] = 0.0 if own.hidden else own.width or usual
    seen = {at: width for at, width in widths.items() if width > 0}
    return list(seen), list(seen.values())


def _cell(cell: "Cell | MergedCell") -> SheetCell:
    value = cell.value
    match value:
        case None:
            return EMPTY
        case bool():
            return (tr("TRUE") if value else tr("FALSE"), False, None)
        case int() | float() | Decimal():
            return _number(value, cell.number_format)
        case datetime() | date() | time() | timedelta():
            return (_moment(value), False, None)
        case _:
            return (_clean(str(value)), False, None)


def _length(cell: SheetCell) -> int:
    """How many characters a number is shown with."""
    text, _, shown = cell
    if shown is None or shown.kind == "percent":
        return len(text)
    figures = f"{Decimal(text):{',' if shown.thousands else ''}.{shown.decimals}f}"
    return len(shown.before + figures + shown.after)


def _moment(value: datetime | date | time | timedelta) -> str:
    """A date or a time as the cells of a table say it, day first."""
    match value:
        case datetime() if value.time() != time():
            return value.strftime("%d/%m/%Y %H:%M")
        case datetime() | date():
            return value.strftime("%d/%m/%Y")
        case time():
            return value.strftime("%H:%M")
        case _:
            minutes = round(value.total_seconds() / 60)
            return f"{minutes // 60}:{minutes % 60:02}"


def _number(value: float | Decimal, code: str) -> SheetCell:
    try:
        exact = Decimal(repr(value) if isinstance(value, float) else value)
        if not exact.is_finite():
            return (str(value), False, None)
    except ArithmeticError:
        return (str(value), False, None)
    shown = number_format(code)
    if shown is not None and shown.kind == "percent":
        return (f"{exact * 100:f}%", True, shown)
    if exact == exact.to_integral_value():
        exact = exact.to_integral_value()  # some write 25.0
    elif shown is None:
        # As Excel shows one with no format: about ten figures.
        exact = Decimal(f"{exact:.10g}")
    return (f"{exact:f}", True, shown)


#: The figures of a format of Excel, in the first of its parts.
FIGURES = re.compile(r"[#0?][#0?,]*(?:\.([#0?]+))?")
#: What a unit after a number counts.
UNITS: dict[str, Unit] = {
    "m": "distance", "cm": "distance", "mm": "distance", "km": "distance", "ml": "distance",
    "m\u00b2": "area", "m2": "area", "cm\u00b2": "area", "ha": "area",
    "m\u00b3": "volume", "m3": "volume",
}  # fmt: skip
CURRENCY = re.compile(
    r"[$\u20ac\u00a3\u00a5\u20a1\u20b2\u20a9\u20ba\u20b9]|S/|Bs|USD|EUR|PEN|MXN|COP"
)


def number_format(code: str) -> CadNumberFormat | None:
    """What format ``code`` of Excel is in a table; None for one with none,
    or with what a table does not have, as fractions and exponents."""
    plain = _plain(code)
    figures = FIGURES.search(plain)
    if figures is None:
        return None
    before, after = plain[: figures.start()], plain[figures.end() :]
    # A comma after them divides by thousands; figures after them are those of
    # a fraction or of an exponent.
    if FIGURES.search(after) or "/" in after or figures[0][-1] == "," or "@" in plain:
        return None
    before, after = (_quoted(text) for text in (before, after))
    decimals = min(8, len(figures[1] or ""))
    thousands = "," in figures[0]
    if "%" in before + after:
        return CadNumberFormat("percent", decimals, thousands, after="%")
    around = before.strip() + after.strip()
    kind: Unit
    kind = "currency" if CURRENCY.search(around) else UNITS.get(after.strip().lower(), "number")
    try:
        return CadNumberFormat(kind, decimals, thousands, before, after)
    except ValueError:
        return None


#: Quoted text goes through as letters of the private use area, so that its
#: figures and signs are not taken for the format's.
PRIVATE = 0xF0000


def _plain(code: str) -> str:
    """The part of ``code`` for the numbers over 0, its texts hidden."""
    out, at = [], 0
    while at < len(code):
        each = code[at]
        if each == ";":
            break
        if each == '"':
            end = code.find('"', at + 1)
            end = len(code) if end < 0 else end
            out += [chr(PRIVATE + ord(c)) for c in code[at + 1 : end] if ord(c) < 0xFFFF]
            at = end + 1
        elif each == "[":
            end = code.find("]", at)
            end = len(code) if end < 0 else end
            inside = code[at + 1 : end]
            if inside.startswith("$"):
                sign = inside[1:].split("-")[0]
                out += [chr(PRIVATE + ord(c)) for c in sign if ord(c) < 0xFFFF]
            at = end + 1
        elif each in "\\_*":
            # The next one as it is, room for it, or it as many times as fit.
            if each == "\\" and at + 1 < len(code):
                out.append(chr(PRIVATE + min(ord(code[at + 1]), 0xFFFF)))
            at += 2
        else:
            out.append(each)
            at += 1
    return "".join(out)


def _quoted(text: str) -> str:
    """``text`` with those :func:`_plain` hid back."""
    return "".join(chr(ord(c) - PRIVATE) if ord(c) >= PRIVATE else c for c in text)


__all__ = ["SUFFIXES", "number_format", "read_range", "read_table"]
