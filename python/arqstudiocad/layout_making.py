"""What the commands and the interface know of making a drawing's layouts and
of their page (ADR 0072 D6): their names, their papers, and pictures of
them."""

from collections.abc import Callable, Iterable, Mapping
from pathlib import Path
from typing import Literal

from arqstudiocad.core import CadDocument, CadLayout, CadView
from arqstudiocad.i18n import tr
from arqstudiocad.paths import templates_dir

#: A paper as it is seen: its width and height, and its margins at the left,
#: the bottom, the right and the top, in millimeters.
type GivenPaper = tuple[tuple[float, float], tuple[float, float, float, float]]

#: The paper of a new layout when nobody says another.
DEFAULT_PAPER: GivenPaper = ((297.0, 210.0), (5.0, 5.0, 5.0, 5.0))
#: The longest side a paper may have, in millimeters.
LONGEST = 20_000.0
#: Two sizes this near, in millimeters, are of the same paper.
SAME = 0.5
#: The color around the paper in a picture, and the paper's.
PICTURE_DESK = (106, 106, 112)
PICTURE_PAPER = (255, 255, 255)

#: A picture: its width and height in pixels, and them, RGBA.
type Picture = tuple[int, int, bytes]
#: Asks for the picture of a layout, told when it is drawn; None if it cannot be.
type DrawLayout = Callable[[int | Path, Callable[[Picture | None], None]], None]
#: How large they are drawn, in pixels.
PICTURE = (220, 160)
#: What is chosen of a template: some of its layouts, and the user's own
#: templates by their file (ADR 0074 D12); or the layouts of
#: another drawing, or those shipped with the application.
type ChosenLayouts = list[int | Path] | Literal["another", "included"]


def is_included(template: CadDocument) -> bool:
    """Whether ``template`` is one shipped with the application (D7)."""
    return template.path is not None and template.path.parent == templates_dir()


def find_layout(document: CadDocument, name: str) -> CadLayout | None:
    """The layout called ``name``, whatever its capitals."""
    wanted = name.strip().casefold()
    return next((each for each in document.layouts if each.name.casefold() == wanted), None)


def next_name(document: CadDocument) -> str:
    """The name of the next new layout: Layout1, Layout2… the first free."""
    number = 1
    while find_layout(document, tr("Layout{number}", number=number)) is not None:
        number += 1
    return tr("Layout{number}", number=number)


def free_name(document: CadDocument, name: str) -> str:
    """``name``, or ``name (2)``, ``name (3)``… the first free."""
    free, number = name, 2
    while find_layout(document, free) is not None:
        free = f"{name} ({number})"
        number += 1
    return free


def paper_name(size: tuple[float, float]) -> str | None:
    """How the paper of ``size`` is called, whichever way it lies; None for
    one of one's own."""
    short, long = min(size), max(size)
    for name, (width, height) in CadDocument.papers():
        if abs(width - short) < SAME and abs(height - long) < SAME:
            return name
    return None


def valid_page(size: tuple[float, float], margins: Iterable[float]) -> bool:
    """Whether a paper may be so: the margins leave something to print."""
    left, bottom, right, top = margins
    return (
        all(0.0 < side <= LONGEST for side in size)
        and min(left, bottom, right, top) >= 0.0
        and left + right < size[0]
        and bottom + top < size[1]
    )


def page_text(size: tuple[float, float]) -> str:
    """A page as it is said: ``A3, landscape, 420 x 297 mm``."""
    width, height = (f"{side:g}" for side in (round(size[0], 1), round(size[1], 1)))
    lying = tr("landscape") if size[0] > size[1] else tr("portrait")
    return f"{paper_name(size) or tr('Custom')}, {lying}, {width} x {height} mm"


def device_text(name: str) -> str:
    """A printer or a plot style table as the file names it; a dash without
    one."""
    return "—" if name.lower() in ("", "none_device") else name


def left_out_text(left_out: Mapping[str, int]) -> str:
    """What did not come with a layout: ``2 OLE2FRAME, 1 WIPEOUT``."""
    return ", ".join(f"{count} {kind}" for kind, count in left_out.items())


def layout_picture(
    document: CadDocument, layout: int, paper: GivenPaper, box: tuple[int, int]
) -> Picture:
    """The sheet of ``layout``, whole, in ``box`` pixels. On any thread."""
    view = CadView(document, *box, None, layout, paper)
    view.set_desk(PICTURE_DESK, PICTURE_PAPER, True, False)
    view.zoom_extents()
    return *box, view.render()


__all__ = [
    "DEFAULT_PAPER",
    "PICTURE",
    "ChosenLayouts",
    "DrawLayout",
    "GivenPaper",
    "Picture",
    "find_layout",
    "free_name",
    "is_included",
    "layout_picture",
    "left_out_text",
    "next_name",
    "page_text",
    "paper_name",
    "valid_page",
]
