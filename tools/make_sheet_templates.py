"""Builds the templates of sheets shipped with the application (ADR 0072 D7).

    uv run python tools/make_sheet_templates.py [folder]

Writes `resources/templates/arqstudiocad-sheets.<language>.dwt`, one for each
language of the interface: sheets from A0 to A4 with their frame, folding
marks and title block, each with a viewport ready for the model, which is
empty. All of it is drawn by this script alone, never copied from another
application's templates, and dedicated to the public domain (CC0 1.0, see
`resources/templates/README.md`).

A title block is a block, on the paper at 1:1, with its lines and the names
of its data. The data are texts of the sheet, over it, changed one by one
until blocks have attributes (milestone 04.10).
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import NamedTuple

from arqstudiocad.core import CadApplication, CadColor, CadDocument

DEFAULT_OUTPUT = Path(__file__).resolve().parents[1] / "resources" / "templates"
NAME = "arqstudiocad-sheets.{language}.dwt"

type Point = tuple[float, float]
type Box = tuple[Point, Point]

#: The frame, from the edges of the paper: the left is for filing (ISO 5457).
FILING, EDGE = 20.0, 10.0
#: The title block, as wide as an A4 leaves (ISO 7200), and its rows.
WIDTH, ROW = 180.0, 14.0
HEIGHT = 3 * ROW
#: How long the folding marks are, outward from the frame, and how far the
#: viewport stays from what is around it.
MARK, GAP = 5.0, 5.0

#: The papers, as they lie, and where they are folded to A4 with the filing
#: margin free (DIN 824, form A): from the left, and from the bottom.
PAPERS: dict[str, tuple[Point, tuple[float, ...], tuple[float, ...]]] = {
    "A0": ((1189.0, 841.0), (210.0, 319.5, 429.0, 619.0, 809.0, 999.0), (297.0, 594.0)),
    "A1": ((841.0, 594.0), (210.0, 335.5, 461.0, 651.0), (297.0,)),
    "A2": ((594.0, 420.0), (210.0, 402.0), (297.0,)),
    "A3": ((420.0, 297.0), (125.0, 230.0), ()),
    "A4": ((210.0, 297.0), (), ()),
}

#: The layers: their color, their lineweight, and whether they are plotted.
FRAME, LINES, TEXTS, DATA, WINDOWS = (
    "A-ANNO-TTLB",
    "A-ANNO-TTLB-GRID",
    "A-ANNO-TTLB-TEXT",
    "A-ANNO-TTLB-DATA",
    "A-ANNO-NPLT",
)
LAYERS = {
    FRAME: (7, "0.70 mm", True),
    LINES: (7, "0.25 mm", True),
    TEXTS: (8, "0.18 mm", True),
    DATA: (7, "0.25 mm", True),
    WINDOWS: (4, "0.18 mm", False),
}
STYLE = "Title block"
LABEL, SMALL, LARGE = 2.0, 3.5, 5.0


class Cell(NamedTuple):
    """One of the title block's: its row from the top, the thirds of the
    width it takes, and the height of its data."""

    row: int
    first: int
    last: int
    size: float


CELLS = {
    "project": Cell(0, 0, 3, LARGE),
    "drawing": Cell(1, 0, 2, SMALL),
    "scale": Cell(1, 2, 3, SMALL),
    "drawn": Cell(2, 0, 1, SMALL),
    "date": Cell(2, 1, 2, SMALL),
    "number": Cell(2, 2, 3, LARGE),
}


class Words(NamedTuple):
    """What the sheets say in a language."""

    block: str
    titled: str
    empty: str
    plain: str
    labels: dict[str, str]
    data: dict[str, str]


LANGUAGES = {
    "en": Words(
        block="Title block {paper}",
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
        block="Cajetín {paper}",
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


def frame_of(size: Point) -> Box:
    return (FILING, EDGE), (size[0] - EDGE, size[1] - EDGE)


def title_box(size: Point) -> Box:
    """Where the title block is: the corner that is seen when folded."""
    _, (right, _) = frame_of(size)
    return (right - WIDTH, EDGE), (right, EDGE + HEIGHT)


def cell_box(size: Point, cell: Cell) -> Box:
    (left, _), (_, top) = title_box(size)
    third = WIDTH / 3
    high = top - ROW * cell.row
    return (left + third * cell.first, high - ROW), (left + third * cell.last, high)


def rectangle(doc: CadDocument, box: Box) -> int:
    (x0, y0), (x1, y1) = box
    corners = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    return doc.add_polyline([(corner, 0.0) for corner in corners], closed=True)[0]


def on(doc: CadDocument, layer: str) -> None:
    doc.set_current_layer(next(each.id for each in doc.get_layers(False) if each.name == layer))


def folding_marks(doc: CadDocument, paper: str) -> list[int]:
    """Short lines outside the frame, where the paper is folded."""
    size, across, upward = PAPERS[paper]
    (left, bottom), (right, top) = frame_of(size)
    marks = []
    for x in across:
        marks += [((x, bottom - MARK), (x, bottom)), ((x, top), (x, top + MARK))]
    for y in upward:
        marks += [((left - MARK, y), (left, y)), ((right, y), (right + MARK, y))]
    return [doc.add_line(start, end)[0] for start, end in marks]


def title_block(doc: CadDocument, paper: str, words: Words) -> None:
    """The frame, the marks and the title block, made a block and left on the
    sheet in front, from the corner of its paper."""
    size, _, _ = PAPERS[paper]
    on(doc, FRAME)
    parts = [rectangle(doc, frame_of(size)), rectangle(doc, title_box(size))]
    on(doc, LINES)
    parts += folding_marks(doc, paper)
    (left, bottom), (right, _) = title_box(size)
    third = WIDTH / 3
    for start, end in (
        ((left, bottom + 2 * ROW), (right, bottom + 2 * ROW)),
        ((left, bottom + ROW), (right, bottom + ROW)),
        ((left + third, bottom), (left + third, bottom + ROW)),
        ((left + 2 * third, bottom), (left + 2 * third, bottom + 2 * ROW)),
    ):
        parts.append(doc.add_line(start, end)[0])
    on(doc, TEXTS)
    for name, cell in CELLS.items():
        (x, _), (_, y) = cell_box(size, cell)
        label, _ = doc.add_text(words.labels[name], (x + 2.0, y - 2.0 - LABEL), LABEL, 0.0)
        parts.append(label)
    # Without units, so that it is put at 1:1 on any sheet.
    on(doc, FRAME)
    name = words.block.format(paper=paper)
    if name in doc.block_names:
        doc.delete_entities(parts)
        doc.insert_block(name, (0.0, 0.0))
    else:
        doc.define_block(name, (0.0, 0.0), parts, units=0)


def sheet_data(doc: CadDocument, paper: str, words: Words) -> None:
    size, _, _ = PAPERS[paper]
    on(doc, DATA)
    for name, cell in CELLS.items():
        (x, y), _ = cell_box(size, cell)
        doc.add_text(words.data[name], (x + 2.0, y + 2.5), cell.size, 0.0)


def window(doc: CadDocument, paper: str, titled: bool) -> None:
    """A viewport as large as the frame leaves, over the title block."""
    size, _, _ = PAPERS[paper]
    (left, bottom), (right, top) = frame_of(size) if titled else ((EDGE,) * 2, frame_of(size)[1])
    if titled:
        left, bottom, right, top = left + GAP, bottom + HEIGHT + GAP, right - GAP, top - GAP
    on(doc, WINDOWS)
    made, _ = doc.add_viewports([((left, bottom), (right, top))], locked=True)
    doc.change_viewports(made, reduction=100.0)


def build(words: Words) -> CadDocument:
    doc = CadApplication().create_document("sheets")
    doc.set_units(doc.units.replace(insertion_units=6))
    for name, (color, weight, plotted) in LAYERS.items():
        layer, _ = doc.create_layer(name)
        doc.set_layer_color(layer, CadColor.from_index(color))
        doc.set_layer_lineweight(layer, weight)
        doc.set_layer_plottable(layer, plotted)
    doc.create_text_style(STYLE)
    style = doc.text_style(STYLE)
    assert style is not None
    doc.set_text_style(STYLE, style.replace(font_file="arial.ttf", font_family="Arial"))
    doc.set_current_text_style(STYLE)
    given = [each.id for each in doc.layouts]
    for paper, kind in SHEETS:
        name = getattr(words, kind).format(paper=paper)
        made, _ = doc.add_layout(name, PAPERS[paper][0], (0.0, 0.0, 0.0, 0.0))
        doc.bring_to_front(made)
        if kind != "plain":
            title_block(doc, paper, words)
            sheet_data(doc, paper, words)
        if kind != "empty":
            window(doc, paper, kind != "plain")
    for each in given:
        doc.delete_layout(each)
    on(doc, "0")
    doc.set_current_text_style("Standard")
    doc.bring_to_front(None)
    return doc


def main() -> int:
    folder = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_OUTPUT
    for language, words in LANGUAGES.items():
        path = folder / NAME.format(language=language)
        build(words).save(path)
        print(f"Wrote {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
