"""Builds the templates of sheets shipped with the application (ADR 0072 D7).

    uv run python tools/make_sheet_templates.py [folder]

Writes `resources/templates/arqstudiocad-sheets.<language>.dwt`, one for each
language of the interface: sheets from A0 to A4 with their frame, folding
marks and title block, each with a viewport ready for the model, which is
empty; and `arqstudiocad-title-blocks.<language>.dwt`, with the title blocks,
one on each sheet (ADR 0074 D13). All of it is drawn by this script alone, never copied from another
application's templates, and dedicated to the public domain (CC0 1.0, see
`resources/templates/README.md`).

On a sheet a title block is a block, on the paper at 1:1, with its lines and
the names of its data, and the frame is another. The data are texts of the
sheet, over it, changed one by one until blocks have attributes (milestone
04.10).
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import NamedTuple

from arqstudiocad.core import CadApplication, CadDocument
from arqstudiocad.i18n import set_language
from arqstudiocad.sheet_templates import SheetTemplate
from arqstudiocad.title_blocks import (
    DATA,
    EDGE,
    LINES,
    PAPERS,
    TEXTS,
    WINDOWS,
    Said,
    Size,
    frame_of,
    layers_for,
    room_over,
)
from arqstudiocad.title_draft import STYLE
from arqstudiocad.title_placing import Title, put

DEFAULT_OUTPUT = Path(__file__).resolve().parents[1] / "resources" / "templates"
NAME = "arqstudiocad-sheets.{language}.dwt"
TITLES = "arqstudiocad-title-blocks.{language}.dwt"

#: The title blocks: that of the corner, and the strip along the foot, as wide
#: as the frame of an A3 when it is written.
WIDTH, ROW = 180.0, 14.0
CORNER, STRIP = (WIDTH, 3 * ROW), (390.0, 2 * ROW)
LABEL, SMALL, LARGE = 2.0, 3.5, 5.0


class Cell(NamedTuple):
    """One of a title block's: from the left and from the foot, how wide and
    how high it is, and the height of its data."""

    x: float
    y: float
    wide: float
    high: float
    size: float


THIRD = WIDTH / 3
CORNER_CELLS = {
    "project": Cell(0, 2 * ROW, WIDTH, ROW, LARGE),
    "drawing": Cell(0, ROW, 2 * THIRD, ROW, SMALL),
    "scale": Cell(2 * THIRD, ROW, THIRD, ROW, SMALL),
    "drawn": Cell(0, 0, THIRD, ROW, SMALL),
    "date": Cell(THIRD, 0, THIRD, ROW, SMALL),
    "number": Cell(2 * THIRD, 0, THIRD, ROW, LARGE),
}
STRIP_CELLS = {
    "project": Cell(0, 0, 130.0, 2 * ROW, LARGE),
    "drawing": Cell(130.0, 0, 130.0, 2 * ROW, LARGE),
    "scale": Cell(260.0, ROW, 40.0, ROW, SMALL),
    "drawn": Cell(260.0, 0, 40.0, ROW, SMALL),
    "date": Cell(300.0, 0, 40.0, 2 * ROW, SMALL),
    "number": Cell(340.0, 0, 50.0, 2 * ROW, LARGE),
}


class Words(NamedTuple):
    """What the sheets say in a language."""

    corner: str
    strip: str
    titled: str
    empty: str
    plain: str
    labels: dict[str, str]
    data: dict[str, str]


LANGUAGES = {
    "en": Words(
        corner="Title block",
        strip="Title block along the foot",
        titled="{paper} with title block",
        empty="{paper} with title block and no viewports",
        plain="{paper} without title block",
        labels={
            "project": "Project",
            "drawing": "Drawing",
            "scale": "Scale",
            "drawn": "Drawn by",
            "date": "Date",
            "number": "Number",
        },
        data={
            "project": "Project name",
            "drawing": "Drawing title",
            "scale": "1:n",
            "drawn": "Initials",
            "date": "YYYY-MM-DD",
            "number": "A-01",
        },
    ),
    "es": Words(
        corner="Cajetín",
        strip="Cajetín al pie",
        titled="{paper} con cajetín",
        empty="{paper} con cajetín y sin ventanas",
        plain="{paper} sin cajetín",
        labels={
            "project": "Proyecto",
            "drawing": "Plano",
            "scale": "Escala",
            "drawn": "Dibujó",
            "date": "Fecha",
            "number": "Número",
        },
        data={
            "project": "Nombre del proyecto",
            "drawing": "Título del plano",
            "scale": "1:n",
            "drawn": "Iniciales",
            "date": "DD/MM/AAAA",
            "number": "A-01",
        },
    ),
}

#: The sheets, in the order of their tabs.
SHEETS = (
    ("A4", "titled"),
    ("A3", "titled"),
    ("A3", "plain"),
    ("A2", "titled"),
    ("A2", "empty"),
    ("A1", "titled"),
    ("A0", "titled"),
)


def on(doc: CadDocument, layer: str) -> None:
    doc.set_current_layer(next(each.id for each in doc.get_layers(False) if each.name == layer))


def new_drawing(app: CadApplication, name: str) -> CadDocument:
    """One in meters with the layers and the text style of title blocks."""
    doc = app.create_document(name)
    doc.set_units(doc.units.replace(insertion_units=6))
    layers_for(doc)
    doc.create_text_style(STYLE)
    style = doc.text_style(STYLE)
    assert style is not None
    doc.set_text_style(STYLE, style.replace(font_file="arial.ttf", font_family="Arial"))
    doc.set_current_text_style(STYLE)
    return doc


def closed(doc: CadDocument, given: list[int]) -> CadDocument:
    """``doc`` as it is shipped, without the layouts it was ``given``."""
    for each in given:
        doc.delete_layout(each)
    on(doc, "0")
    doc.set_current_text_style("Standard")
    doc.bring_to_front(None)
    return doc


def title_block(
    doc: CadDocument, name: str, size: Size, cells: dict[str, Cell], strip: bool, words: Words
) -> None:
    """A title block of ``size``: a line between each two of its ``cells``,
    their names and their data. Its border is the edge of its paper."""
    made, _ = doc.add_layout(name, size, (0.0, 0.0, 0.0, 0.0))
    doc.bring_to_front(made)
    on(doc, LINES)
    for start, end in dict.fromkeys(edge for cell in cells.values() for edge in edges(cell, size)):
        doc.add_line(start, end)
    for each, cell in cells.items():
        on(doc, TEXTS)
        doc.add_text(
            words.labels[each], (cell.x + 2.0, cell.y + cell.high - 2.0 - LABEL), LABEL, 0.0
        )
        on(doc, DATA)
        up = 2.5 if cell.high == ROW else (cell.high - cell.size) / 2 - 2.0
        doc.add_text(words.data[each], (cell.x + 2.0, cell.y + up), cell.size, 0.0)
    doc.set_sheet_title(made, Said(strip=strip).text)


def edges(cell: Cell, size: Size) -> list[tuple[Size, Size]]:
    """The left and the lower side of ``cell``, when they are not of the
    border."""
    found = []
    if cell.x:
        found.append(((cell.x, cell.y), (cell.x, cell.y + cell.high)))
    if cell.y:
        found.append(((cell.x, cell.y), (cell.x + cell.wide, cell.y)))
    return found


def build_titles(app: CadApplication, words: Words) -> CadDocument:
    doc = new_drawing(app, "titles")
    given = [each.id for each in doc.layouts]
    title_block(doc, words.corner, CORNER, CORNER_CELLS, False, words)
    title_block(doc, words.strip, STRIP, STRIP_CELLS, True, words)
    return closed(doc, given)


def window(doc: CadDocument, paper: str, titled: bool) -> None:
    """A viewport as large as the frame leaves, over the title block."""
    size, _, _ = PAPERS[paper]
    low, high = room_over(size, CORNER) if titled else ((EDGE, EDGE), frame_of(size)[1])
    on(doc, WINDOWS)
    made, _ = doc.add_viewports([(low, high)], locked=True)
    doc.change_viewports(made, reduction=100.0)


def build(app: CadApplication, words: Words, titles: CadDocument) -> CadDocument:
    doc = new_drawing(app, "sheets")
    given = [each.id for each in doc.layouts]
    sheet = titles.layouts[0]
    title = Title(SheetTemplate(sheet.name, Path(NAME), sheet.name), titles, sheet)
    for paper, kind in SHEETS:
        name = getattr(words, kind).format(paper=paper)
        made, _ = doc.add_layout(name, PAPERS[paper][0], (0.0, 0.0, 0.0, 0.0))
        doc.bring_to_front(made)
        if kind != "plain":
            put(app, doc, made, title)
        if kind != "empty":
            window(doc, paper, kind != "plain")
    return closed(doc, given)


def main() -> int:
    folder = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_OUTPUT
    app = CadApplication()
    for language, words in LANGUAGES.items():
        # The frames are called as that language does.
        set_language(language)
        titles = build_titles(app, words)
        for name, doc in ((NAME, build(app, words, titles)), (TITLES, titles)):
            path = folder / name.format(language=language)
            doc.save(path)
            print(f"Wrote {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
