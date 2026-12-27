"""What a table style says (ADR 0069 D6), as ``CadDocument`` gives and takes
it, and the table that shows one: a short room schedule."""

from typing import TypedDict

from arqstudiocad.core import CadColor, CadNumberFormat
from arqstudiocad.i18n import tr

#: The cell styles every table style has, by ``id``: their names stay.
TITLE, HEADER, DATA = 1, 2, 3
FIXED = (TITLE, HEADER, DATA)
#: The borders of a cell style, by their place in ``borders``.
TOP, INSIDE_H, BOTTOM, LEFT, INSIDE_V, RIGHT = range(6)
#: A cell style not in the drawing yet: it is given its number then.
NEW = 0


class StyleBorder(TypedDict):
    """A border of a cell style."""

    shown: bool
    #: Hundredths of a millimetre; -1 ByLayer, -2 ByBlock, -3 Default.
    weight: int
    linetype: str
    color: CadColor
    #: How far apart its two lines are, when it is double.
    double: float | None


class CellStyle(TypedDict):
    """A cell style of a table style."""

    id: int
    name: str
    #: Whether its cells hold data, and not a label.
    data: bool
    fill: CadColor | None
    #: 1 to 9, along each row from the top left.
    alignment: int
    #: How it shows numbers; None, as they are typed.
    format: CadNumberFormat | None
    #: Whether it has a format of another program's, kept while ``format``
    #: is None.
    foreign_format: bool
    #: The margins at its sides, and over and under.
    across: float
    up: float
    #: Whether its rows are merged as they are made.
    merge: bool
    text_style: str
    height: float
    color: CadColor
    #: In radians, counterclockwise.
    turn: float
    borders: list[StyleBorder]


class TableStyle(TypedDict):
    """A table style: whether its rows go up, and its cell styles."""

    up: bool
    cells: list[CellStyle]


def copy_style(style: TableStyle) -> TableStyle:
    """``style`` apart from it: a change to either is not seen in the other."""
    return {"up": style["up"], "cells": [copy_cell(cell) for cell in style["cells"]]}


def copy_cell(cell: CellStyle) -> CellStyle:
    """``cell`` apart from it."""
    borders: list[StyleBorder] = [border.copy() for border in cell["borders"]]
    made = cell.copy()
    made["borders"] = borders
    return made


def cell_name(cell: CellStyle) -> str:
    """A cell style as the interface names it."""
    names = {TITLE: tr("Title"), HEADER: tr("Header"), DATA: tr("Data")}
    designs = {
        "band 1": tr("Band 1"),
        "band 2": tr("Band 2"),
        "side column": tr("Side Column"),
        "side column band 1": tr("Side Column, Band 1"),
        "side column band 2": tr("Side Column, Band 2"),
        "subtotal": tr("Subtotal"),
        "total": tr("Total"),
    }
    return names.get(cell["id"]) or designs.get(cell["name"].casefold()) or cell["name"]


def is_of_design(cell: CellStyle, style: TableStyle) -> bool:
    """Whether the cells take ``cell`` by their place in a design (the core's
    ``table_designs``): it is known by its name, which then stays."""
    names = {each["name"].casefold() for each in style["cells"]}
    whole = {"band 1", "side column", "subtotal", "total"} <= names
    parts = {"band 1", "band 2", "side column", "side column band 1", "side column band 2"}
    return whole and cell["name"].casefold() in parts | {"subtotal", "total"}


def free_name(name: str, taken: list[str]) -> str:
    """``name``, or it with the first number that makes it no one's."""
    known = {each.casefold() for each in taken}
    found, number = name, 2
    while found.casefold() in known:
        found = f"{name} {number}"
        number += 1
    return found


#: The columns of the sample, in heights of the data's text.
SAMPLE_COLUMNS = (9.1, 5.7, 9.1)


def sample_rows(style: TableStyle, chosen: int = 0) -> list[tuple[int, list[str]]]:
    """The sample's rows for ``CadDocument.table_style_sample``: the place of
    each one's cell style, and what it says. Its last row is in the cell
    style at ``chosen``, or else in the first own one, if there is any."""
    at = {cell["id"]: place for place, cell in reversed(list(enumerate(style["cells"])))}
    own = [place for place, cell in enumerate(style["cells"]) if cell["id"] not in FIXED]
    data = at[DATA]
    rows = [
        (at[TITLE], [tr("ROOM SCHEDULE")]),
        (at[HEADER], [tr("Room"), tr("Area"), tr("Flooring")]),
        (data, [tr("Living room"), "18.40", tr("Ceramic tile")]),
        (data, [tr("Kitchen"), "9.75", tr("Porcelain tile")]),
        (data, [tr("Bedroom"), "12.30", tr("Wood")]),
        (data, [tr("Bathroom"), "4.20", tr("Ceramic tile")]),
    ]
    if own:
        rows.append((chosen if chosen in own else own[0], [tr("Total"), "44.65", ""]))
    return rows


__all__ = [
    "BOTTOM",
    "DATA",
    "FIXED",
    "HEADER",
    "INSIDE_H",
    "INSIDE_V",
    "LEFT",
    "NEW",
    "RIGHT",
    "SAMPLE_COLUMNS",
    "TITLE",
    "TOP",
    "CellStyle",
    "StyleBorder",
    "TableStyle",
    "cell_name",
    "copy_cell",
    "copy_style",
    "free_name",
    "is_of_design",
    "sample_rows",
]
