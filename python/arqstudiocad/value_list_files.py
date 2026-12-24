"""A list of values to and from a file (ADR 0060 D6): CSV or Excel, a row
for each value with its code, its description and, in a list that depends on
another, the value it belongs to. The first row names the columns.

CSV is written in UTF-8 with a byte order mark, so spreadsheets read accents,
and with semicolons, which those of most languages expect; it is read with
semicolons, commas or tabs, in UTF-8 or as older spreadsheets write it.
Excel needs openpyxl, imported only here and only when used."""

import csv
import io
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path

from arqstudiocad.budget_export import ExcelUnavailableError
from arqstudiocad.core import CadListValue, CadValueList
from arqstudiocad.i18n import tr
from arqstudiocad.value_lists import MAX_TEXT, folded

#: The file types, by suffix.
SUFFIXES = (".xlsx", ".csv")


@dataclass(frozen=True)
class Imported:
    """What a file has: its ``name``, its values, each once under what it
    belongs to, the header of the column that says so, and how many rows
    were left out for being there already."""

    name: str
    values: list[CadListValue]
    above: str = ""
    repeated: int = 0


def headers(parent: str = "") -> list[str]:
    """The columns' names; ``parent`` names the list the values belong to
    those of."""
    names = [tr("Value"), tr("Code"), tr("Description")]
    return [*names, tr("Belongs to {name}", name=parent)] if parent else names


def write_values(values: CadValueList, path: Path) -> None:
    """Writes a list to ``path``, as CSV or Excel by its suffix. Raises
    ValueError for another, ExcelUnavailableError without openpyxl, and
    OSError when the file cannot be written."""
    names = headers(values.parent)
    rows = [
        [value.text, value.code, value.description, value.parent][: len(names)]
        for value in values.values
    ]
    if _kind(path) == ".csv":
        with path.open("w", encoding="utf-8-sig", newline="") as file:
            csv.writer(file, delimiter=";").writerows([names, *rows])
    else:
        _write_excel(names, rows, values.name, path)


def read_values(path: Path) -> Imported:
    """The values ``path`` has, as CSV or Excel by its suffix. Raises
    ValueError for another or one that is not what it says, or without
    values, ExcelUnavailableError without openpyxl, and OSError when it
    cannot be read."""
    read = _read_csv(path) if _kind(path) == ".csv" else _read_excel(path)
    cells = [[*map(_cell, row), "", "", "", ""][:4] for row in read]
    rows = [row for row in cells if any(row)]
    above = ""
    if rows and [folded(text) for text in rows[0][:2]] in _first_headers():
        above = rows.pop(0)[3]
    found: list[CadListValue] = []
    taken: dict[str, set[str]] = {}
    repeated = 0
    for text, code, description, parent in rows:
        if not text:
            continue
        places, place = taken.setdefault(folded(text), set()), folded(parent)
        if place in places or "" in places or (places and not place):
            repeated += 1
            continue
        places.add(place)
        found.append(CadListValue(text, code, description, parent))
    if not found:
        raise ValueError(tr("it has no values"))
    return Imported(path.stem.strip()[:MAX_TEXT], found, above, repeated)


def _first_headers() -> list[list[str]]:
    """How the first row starts when it names the columns: in the
    interface's language, or in English."""
    return [["value", "code"], [folded(tr("Value")), folded(tr("Code"))]]


def _kind(path: Path) -> str:
    suffix = path.suffix.lower()
    if suffix not in SUFFIXES:
        raise ValueError(tr("a list is kept in .xlsx or .csv, not {suffix}", suffix=suffix))
    return suffix


def _cell(value: object) -> str:
    """A cell's text, in one line and no longer than the core takes; a whole
    number without decimals, as spreadsheets show it."""
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    line = " ".join(str(value).split())
    return "".join(each for each in line if each.isprintable())[:MAX_TEXT].strip()


def _read_csv(path: Path) -> list[list[str]]:
    raw = path.read_bytes()
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        # As Excel writes "CSV" in Western Europe and America.
        text = raw.decode("cp1252", errors="replace")
    first = text.split("\n", 1)[0]
    delimiter = max(";,\t", key=first.count)
    try:
        return list(csv.reader(io.StringIO(text, newline=""), delimiter=delimiter))
    except csv.Error as error:
        raise ValueError(str(error)) from error


def _read_excel(path: Path) -> Iterable[Sequence[object]]:
    try:
        from openpyxl import load_workbook
        from openpyxl.utils.exceptions import InvalidFileException
    except ImportError as error:
        raise _no_excel() from error
    from zipfile import BadZipFile

    try:
        book = load_workbook(path, read_only=True, data_only=True)
    except (InvalidFileException, BadZipFile, KeyError) as error:
        raise ValueError(tr("it is not an Excel workbook")) from error
    try:
        sheet = book.active
        return [] if sheet is None else [list(row) for row in sheet.iter_rows(values_only=True)]
    finally:
        book.close()


def _write_excel(
    names: Sequence[str], rows: Sequence[Sequence[str]], title: str, path: Path
) -> None:
    try:
        from openpyxl import Workbook
        from openpyxl.styles import Font
    except ImportError as error:
        raise _no_excel() from error
    book = Workbook()
    sheet = book.active
    assert sheet is not None
    # What Excel does not take in a sheet's name, and its 31 characters.
    sheet.title = "".join("-" if each in "[]:*?/\\'" else each for each in title)[:31]
    for row in (names, *rows):
        sheet.append(list(row))
    for line in sheet.iter_rows():
        for cell in line:
            cell.data_type = "s"  # a value such as =A1 is no formula
    for cell in sheet[1]:
        cell.font = Font(bold=True)
    for letter, width in zip("ABCD", (32, 12, 40, 32), strict=True):
        sheet.column_dimensions[letter].width = width
    sheet.freeze_panes = "A2"
    book.save(path)


def _no_excel() -> ExcelUnavailableError:
    return ExcelUnavailableError(
        tr("Excel files need openpyxl, which is not installed. Use CSV instead.")
    )
