"""The title blocks of the sheets (ADR 0074 D13): drawings in the user's
folder, one in each, that other programs open too. Ours are the layouts of a
drawing shipped with the application.

A title block is written on a paper of its size, in millimeters. On a sheet
what is fixed of it is a block, in the corner that is seen when the sheet is
folded, or a strip along its foot; and each of its data a text over it, written
there by hand. The frame of the sheet and its folding marks, which depend on
the paper alone, are another block."""

import json
from dataclasses import dataclass
from typing import Final, NamedTuple

from arqstudiocad.core import CadColor, CadDocument, CadError
from arqstudiocad.i18n import tr
from arqstudiocad.layout_viewports import Box
from arqstudiocad.sheet_templates import SheetTemplate, SheetTemplates, TemplateTools, templates_of

type Size = tuple[float, float]

#: The folder of the user's, in their settings folder.
FOLDER = "title_blocks"

#: The frame, from the edges of the paper: the left is for filing (ISO 5457).
FILING, EDGE = 20.0, 10.0
#: The title block, as wide as an A4 leaves (ISO 7200), and its rows.
WIDTH, ROW = 180.0, 14.0
#: How long the folding marks are, outward from the frame, and how far a
#: viewport stays from what is around it.
MARK, GAP = 5.0, 5.0
#: The least and the most a title block measures, in millimeters.
LEAST, MOST = 10.0, 1200.0

#: The papers, as they lie, and where they are folded to A4 with the filing
#: margin free (DIN 824, form A): from the left, and from the bottom.
PAPERS: Final[dict[str, tuple[Size, tuple[float, ...], tuple[float, ...]]]] = {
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
LAYERS: Final = {
    FRAME: (7, "0.70 mm", True),
    LINES: (7, "0.25 mm", True),
    TEXTS: (8, "0.18 mm", True),
    DATA: (7, "0.25 mm", True),
    WINDOWS: (4, "0.18 mm", False),
}


class Datum(NamedTuple):
    """A text to write on each sheet: what it says until then, and where it
    is, from the lower left corner of the title block."""

    name: str
    x: float
    y: float


@dataclass(frozen=True, slots=True)
class Said:
    """What a drawing says of the title block of a sheet."""

    #: How it is called, and whether it is the user's; no name for the paper a
    #: title block is written on.
    name: str = ""
    own: bool = False
    #: Whether it is as wide as the frame.
    strip: bool = False
    #: What it measures as it was written, and as it is on the sheet.
    width: float = 0.0
    size: Size = (0.0, 0.0)
    #: The paper it was put on.
    paper: Size = (0.0, 0.0)
    #: Where the corner of that paper was, in the units of the sheet: other
    #: margins put it elsewhere, and what is drawn stays.
    corner: Size = (0.0, 0.0)
    #: The blocks there: it, and the frame.
    block: str = ""
    frame: str = ""
    data: tuple[Datum, ...] = ()

    @property
    def text(self) -> str:
        fields = [self.name, self.own, self.strip, self.width, self.size, self.paper]
        fields += [self.corner, self.block, self.frame, self.data]
        return json.dumps(fields, ensure_ascii=False)

    @classmethod
    def read(cls, text: str | None) -> "Said | None":
        """None for nothing, or for what cannot be read."""
        if text is None:
            return None
        try:
            name, own, strip, width, size, paper, corner, block, frame, data = json.loads(text)
            texts, sides = (name, block, frame), (size, paper, corner)
            if not all(isinstance(each, str) for each in texts):
                return None
            there, on, at = ((float(x), float(y)) for x, y in sides)
            wide = float(width)
            read = tuple(Datum(str(each), float(x), float(y)) for each, x, y in data)
        except (ValueError, TypeError):
            return None
        return cls(name, bool(own), bool(strip), wide, there, on, at, block, frame, read)


def said_of(document: CadDocument, layout: int) -> Said | None:
    """What ``document`` says of the title block of ``layout``."""
    return Said.read(document.sheet_title(layout))


def is_title(said: Said | None, title: SheetTemplate) -> bool:
    """Whether ``said`` is of ``title``."""
    if said is None or not said.name or said.own != title.own:
        return False
    return said.name.casefold() == title.name.casefold()


# Those there are


def own_titles(tools: TemplateTools) -> SheetTemplates:
    """The user's, by name: kept beside their templates."""
    folder = tools.library.folder
    return SheetTemplates(None if folder is None else folder / FOLDER)


def ours(tools: TemplateTools) -> list[SheetTemplate]:
    """Those shipped with the application."""
    if tools.titles is None:
        return []
    try:
        source = tools.app.open_document(tools.titles)
    except CadError:
        return []  # its file is missing: the user's are there
    found = templates_of(source)
    tools.app.close_document(source.id)
    return found


def every_title(tools: TemplateTools) -> list[SheetTemplate]:
    """The user's, and then ours."""
    return [*own_titles(tools).own(), *ours(tools)]


def find_title(tools: TemplateTools, said: Said | None) -> SheetTemplate | None:
    """The title block that ``said`` is of, when there is one still."""
    return next((each for each in every_title(tools) if is_title(said, each)), None)


# Where it is


def frame_of(paper: Size) -> Box:
    """The frame of a ``paper``, from its corner, in millimeters."""
    return (FILING, EDGE), (paper[0] - EDGE, paper[1] - EDGE)


def title_box(paper: Size, size: Size, strip: bool) -> Box:
    """Where a title block of ``size`` is on a ``paper``: the corner that is
    seen when folded. A strip, or one wider than the frame, is as wide as
    it."""
    (left, bottom), (right, _) = frame_of(paper)
    wide = right - left if strip else min(size[0], right - left)
    return (right - wide, bottom), (right, bottom + size[1])


def room_over(paper: Size, size: Size) -> Box:
    """What the frame and a title block of ``size`` leave for the
    viewports."""
    (left, bottom), (right, top) = frame_of(paper)
    return (left + GAP, bottom + size[1] + GAP), (right - GAP, top - GAP)


# Drawing it


def layers_for(document: CadDocument) -> dict[str, int]:
    """The layers of title blocks in ``document``, made when it lacks
    them."""
    there = {each.name: each.id for each in document.get_layers(False)}
    for name, (color, weight, plotted) in LAYERS.items():
        if name not in there:
            layer, _ = document.create_layer(name)
            document.set_layer_color(layer, CadColor.from_index(color))
            document.set_layer_lineweight(layer, weight)
            document.set_layer_plottable(layer, plotted)
            there[name] = layer
    return there


def rectangle(document: CadDocument, box: Box) -> int:
    (x0, y0), (x1, y1) = box
    corners = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    return document.add_polyline([(corner, 0.0) for corner in corners], closed=True)[0]


def draw_frame(document: CadDocument, paper: Size) -> list[int]:
    """The frame of a ``paper`` and its folding marks, on the sheet in front;
    what was drawn."""
    layers = layers_for(document)
    (left, bottom), (right, top) = frame_of(paper)
    document.set_current_layer(layers[FRAME])
    parts = [rectangle(document, frame_of(paper))]
    folds = (each[1:] for each in PAPERS.values() if alike(each[0], paper))
    across, upward = next(folds, ((), ()))
    marks = []
    for x in across:
        marks += [((x, bottom - MARK), (x, bottom)), ((x, top), (x, top + MARK))]
    for y in upward:
        marks += [((left - MARK, y), (left, y)), ((right, y), (right + MARK, y))]
    document.set_current_layer(layers[LINES])
    return parts + [document.add_line(start, end)[0] for start, end in marks]


def frame_name(paper: Size) -> str:
    """What the block of the frame of a ``paper`` is called."""
    for name, (size, _, _) in PAPERS.items():
        if alike(size, paper):
            return tr("Frame {paper}", paper=name)
    return tr("Frame {paper}", paper=f"{paper[0]:g} x {paper[1]:g}")


def alike(one: Size, other: Size) -> bool:
    """Whether they are the same paper."""
    return all(abs(a - b) < 0.5 for a, b in zip(one, other, strict=True))
