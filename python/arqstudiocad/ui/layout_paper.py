"""How a layout's sheet is laid on the screen (ADR 0072 D3): the color
around the paper, and the paper of a layout the drawing gives none."""

from arqstudiocad.core import CadDocument

#: The color around the paper, the approved mockup's.
DESK_COLOR = "#6a6a70"
#: The paper, white, and what color 7 is seen on.
PAPER_COLOR = (255, 255, 255)
#: The papers a layout without one may be shown on, lying down, in
#: millimeters.
PAPERS: dict[str, tuple[float, float]] = {
    "A4": (297.0, 210.0),
    "A3": (420.0, 297.0),
    "A2": (594.0, 420.0),
    "A1": (841.0, 594.0),
    "A0": (1189.0, 841.0),
    "Letter": (279.4, 215.9),
    "Tabloid": (431.8, 279.4),
}
#: The one at first.
PAPER = "A4"
#: Its margins, in millimeters: what printers usually do not reach.
MARGIN = 5.0

#: A paper as the core takes it: its size, and its margins at the left, the
#: bottom, the right and the top.
type GivenPaper = tuple[tuple[float, float], tuple[float, float, float, float]]


def given_paper(key: str) -> GivenPaper:
    """The paper ``key`` for the layouts without one."""
    return PAPERS.get(key, PAPERS[PAPER]), (MARGIN, MARGIN, MARGIN, MARGIN)


def layout_name(document: CadDocument, layout: int) -> str:
    """A layout's name, as its tab shows it."""
    return next((each.name for each in document.layouts if each.id == layout), "")
