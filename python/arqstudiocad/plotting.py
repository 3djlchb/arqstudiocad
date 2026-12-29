"""Plotting sheets to a PDF (ADR 0074): how each is plotted, where the file
goes, and writing it whole or not at all. The core places the sheet and draws
it; here nothing is asked and nothing is shown."""

import math
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Literal

from arqstudiocad.core import (
    CadChangeSet,
    CadDocument,
    CadLayout,
    CadPlotPreview,
    CadPlotStyles,
    CadPlottedSheet,
    CadPlotter,
)
from arqstudiocad.i18n import tr
from arqstudiocad.layout_making import GivenPaper
from arqstudiocad.product import APP_NAME
from arqstudiocad.user_files import write_bytes_whole

SUFFIX = ".pdf"
#: What a file may not be called in Windows, the strictest.
_NOT_IN_A_NAME = re.compile(r'[<>:"/\\|?*\x00-\x1f]')

#: What of a sheet is plotted: all of it, what is drawn, or a box of it, its
#: lower left corner and its upper right one. Of the model, never the first,
#: and what the screen shows.
type Area = Literal["layout", "extents", "display"] | tuple[float, float, float, float]
#: What complex linetypes draw, for the core.
type Glyphs = list[
    tuple[str, int, float, float, str, float, float, list[list[tuple[float, float]]]]
]


@dataclass(frozen=True, slots=True)
class PlotSettings:
    """How a sheet is plotted. As it is made, the whole sheet on its own
    paper."""

    #: The page's width and height in millimeters; None, the sheet's own.
    paper: tuple[float, float] | None = None
    #: What of the page stays free, left, bottom, right and top in
    #: millimeters; None, as the sheet's.
    margins: tuple[float, float, float, float] | None = None
    area: Area = "layout"
    #: Millimeters of paper for each of the sheet; None, as large as fits.
    scale: float | None = 1.0
    #: How far from the corner, in millimeters; None, centred.
    offset: tuple[float, float] | None = (0.0, 0.0)
    upside_down: bool = False
    #: The plot style table, by its name; empty, none.
    plot_styles: str = ""
    #: Whether it is plotted with it, else in the drawing's own colors.
    styled: bool = True
    lineweights: bool = True
    scale_lineweights: bool = False
    transparency: bool = True
    #: Whether the PDF has the drawing's layers.
    layers: bool = True
    #: Whether the paper's own objects go over what the viewports show.
    paper_on_top: bool = True


@dataclass(frozen=True, slots=True)
class PlotSheet:
    """A sheet to plot: its layout, how, and its table, found already."""

    layout: int
    settings: PlotSettings
    table: CadPlotStyles | None = None


@dataclass(frozen=True, slots=True)
class OtherPage:
    """The page a sheet would have: its margins, left, bottom, right and top
    in millimeters, and where its paper is on the sheet, in its units."""

    margins: tuple[float, float, float, float]
    on_sheet: tuple[float, float, float, float]


@dataclass(frozen=True, slots=True)
class PlotLook:
    """What the application knows and the drawing does not say."""

    #: The paper of the layouts that have none.
    given: GivenPaper | None = None
    #: How wide the default lineweight is, in millimeters.
    lineweight_default: float = 0.25
    glyphs: Glyphs = field(default_factory=list)
    #: What the screen shows of the model, a box on the plane it is seen on.
    shown: tuple[float, float, float, float] | None = None


@dataclass(frozen=True, slots=True)
class PlottedFile:
    """A PDF and what was plotted on each of its pages."""

    pdf: bytes
    sheets: tuple[CadPlottedSheet, ...]
    layers: tuple[str, ...]


def sheets_of(document: CadDocument) -> list[CadLayout]:
    """What can be plotted: its layouts and, the last, the model."""
    return [*document.layouts, document.model_layout]


def name_of(sheet: CadLayout) -> str:
    """What ``sheet`` is called."""
    return tr("Model") if sheet.is_model else sheet.name


def page_settings(sheet: CadLayout) -> PlotSettings:
    """How the page of ``sheet`` says it is plotted. What is translucent is
    plotted as it is seen, unless the page says it is not. The lineweights of
    the model are never scaled: at 1:100 there would be none."""
    return PlotSettings(
        area=sheet.plot_area,
        scale=sheet.plot_scale,
        offset=sheet.plot_offset,
        upside_down=sheet.plots_upside_down,
        plot_styles=sheet.plot_styles,
        styled=sheet.plots_styles,
        lineweights=sheet.plots_lineweights,
        scale_lineweights=sheet.scales_lineweights and not sheet.is_model,
        transparency=sheet.plots_transparency is not False,
        paper_on_top=sheet.paper_on_top,
    )


def as_the_sheet(how: PlotSettings) -> bool:
    """Whether it is the whole sheet on its own paper, at its size and
    place: fitted to it, or centred, it is the same."""
    return (
        how.paper is None
        and how.area == "layout"
        and (how.scale is None or (how.scale == 1.0 and how.offset in (None, (0.0, 0.0))))
    )


def _plain(how: PlotSettings) -> PlotSettings:
    """``how`` as its page says it: the sheet as it is in one way only, and
    without what the page does not keep."""
    if as_the_sheet(how):
        how = replace(how, scale=1.0, offset=(0.0, 0.0))
    # A whole sheet goes corner on corner, whatever its margins.
    margins = None if how.area == "layout" else how.margins
    return replace(how, margins=margins, layers=True)


def alike(one: PlotSettings, other: PlotSettings) -> bool:
    """Whether a sheet is plotted the same with both, but for the layers."""
    one, other = _plain(one), _plain(other)
    if one.scale and other.scale and math.isclose(one.scale, other.scale, rel_tol=1e-9):
        # Written as how much of the drawing a unit of paper is, and back.
        other = replace(other, scale=one.scale)
    return one == other


def is_kept(sheet: CadLayout, how: PlotSettings) -> bool:
    """Whether the page of ``sheet`` says it is plotted like ``how``."""
    if sheet.is_model and sheet.paper_size is not None:
        # The paper is its page's too.
        if how.paper == sheet.paper_size:
            how = replace(how, paper=None)
        if how.margins == sheet.margins:
            how = replace(how, margins=None)
    return alike(how, page_settings(sheet))


def keep(document: CadDocument, sheet: CadLayout, how: PlotSettings) -> CadChangeSet:
    """Keeps ``how`` in the page of ``sheet``, one undo step. What goes on
    another paper is of that paper: then only the table and the options."""
    unsaid = sheet.plots_transparency is None and how.transparency
    own = how.paper is None
    how = _plain(how)
    return document.set_plot_setup(
        sheet.id,
        how.plot_styles,
        uses_plot_styles=how.styled,
        lineweights=how.lineweights,
        scale_lineweights=how.scale_lineweights,
        transparency=None if unsaid else how.transparency,
        paper_on_top=how.paper_on_top,
        placing=(how.area, how.scale, how.offset, how.upside_down) if own else None,
    )


def _area(how: PlotSettings, look: PlotLook) -> Area:
    """What is plotted now: what the screen shows is a box of it."""
    if how.area != "display":
        return how.area
    return "extents" if look.shown is None else look.shown


def preview(
    document: CadDocument, layout: int, table: CadPlotStyles | None, look: PlotLook
) -> CadPlotPreview:
    """The sheet of ``layout`` to see how it comes out with ``table``. On any
    thread. Raises ``ValueError`` when there is no such layout."""
    return CadPlotPreview(
        document, layout, given=look.given, plot_styles=table, linetype_glyphs=look.glyphs
    )


def draw(
    seen: CadPlotPreview,
    how: PlotSettings,
    look: PlotLook,
    size: tuple[int, int],
    zoom: float,
    corner: tuple[float, float],
    page: OtherPage | None = None,
) -> tuple[CadPlottedSheet, bytes]:
    """``seen`` as :func:`plot` plots it, in ``size`` dots: ``zoom`` of them to
    a millimeter of paper, whose upper left corner is at ``corner``; on
    ``page``, in place of the sheet's own. On any thread.
    Raises ``ValueError`` as `CadPlotPreview.draw`."""
    return seen.draw(
        *size,
        zoom,
        corner,
        paper=how.paper,
        margins=how.margins if page is None else page.margins,
        on_sheet=None if page is None else page.on_sheet,
        area=_area(how, look),
        scale=how.scale,
        offset=how.offset,
        upside_down=how.upside_down,
        lineweights=how.lineweights,
        scale_lineweights=how.scale_lineweights,
        transparency=how.transparency,
        paper_on_top=how.paper_on_top,
        lineweight_default=look.lineweight_default,
    )


def plot(
    document: CadDocument,
    sheets: Sequence[PlotSheet],
    look: PlotLook,
    title: str = "",
    told: Callable[[int], None] = lambda done: None,
) -> PlottedFile:
    """The PDF of ``sheets``, a page each. ``told`` is called with how many
    are done. On any thread. Raises ``ValueError`` as `CadPlotter.add_sheet`."""
    plotter = CadPlotter(title, APP_NAME)
    pages = []
    for each in sheets:
        how = each.settings
        pages.append(
            plotter.add_sheet(
                document,
                each.layout,
                given=look.given,
                paper=how.paper,
                margins=how.margins,
                area=_area(how, look),
                scale=how.scale,
                offset=how.offset,
                upside_down=how.upside_down,
                plot_styles=each.table,
                lineweights=how.lineweights,
                scale_lineweights=how.scale_lineweights,
                transparency=how.transparency,
                layers=how.layers,
                paper_on_top=how.paper_on_top,
                lineweight_default=look.lineweight_default,
                linetype_glyphs=look.glyphs,
            )
        )
        told(len(pages))
    pdf, layers = plotter.finish()
    return PlottedFile(pdf, tuple(pages), tuple(layers))


def write(path: Path, plotted: PlottedFile) -> None:
    """Writes it whole or not at all: one that was there is replaced only by
    a finished one. Raises ``OSError``."""
    try:
        write_bytes_whole(path, plotted.pdf)
    except OSError:
        # Nothing half made stays beside it.
        path.with_name(path.name + ".tmp").unlink(missing_ok=True)
        raise


def suggested_path(document: CadDocument, sheet: CadLayout | None) -> Path:
    """Beside the drawing, named after it, and after the sheet when it has
    several."""
    own = document.path
    folder = Path.home() if own is None else own.parent
    name = Path(document.name).stem or "plot"
    if sheet is not None and (sheet.is_model or len(document.layouts) > 1):
        name = f"{name}-{file_part(name_of(sheet))}"
    return folder / f"{name}{SUFFIX}"


def file_part(name: str) -> str:
    """``name`` as it can be in a file's."""
    return _NOT_IN_A_NAME.sub("_", name).strip(" .") or "_"


def typed_path(typed: str, suggested: Path) -> Path:
    """The file a user means by ``typed``: in the folder of ``suggested``
    unless it says another, and a PDF."""
    path = suggested.parent / Path(typed.strip().strip('"')).expanduser()
    if path.suffix.casefold() != SUFFIX:
        path = path.with_name(path.name + SUFFIX)
    return path


def scale_of(text: str) -> float | None:
    """The scale ``text`` says, as millimeters of paper for each of the
    drawing: ``1:2``, ``1=2`` or ``0.5``. None when it is no scale."""
    paper, sign, drawing = text.strip().replace("=", ":").partition(":")
    try:
        scale = float(paper) / (float(drawing) if sign else 1.0)
    except (ValueError, ZeroDivisionError):
        return None
    return scale if math.isfinite(scale) and scale > 0.0 else None


def scale_text(scale: float) -> str:
    """A scale as it is said: ``1:1``, ``1:2``, ``2:1``, and one that is no
    whole number of times as a percentage."""
    for number, said in ((1.0 / scale, "1:{}"), (scale, "{}:1")):
        if number >= 1.0 and math.isclose(number, round(number), rel_tol=1e-6):
            return said.format(round(number))
    return f"{scale * 100.0:.4g} %"


__all__ = [
    "SUFFIX",
    "Area",
    "Glyphs",
    "OtherPage",
    "PlotLook",
    "PlotSettings",
    "PlotSheet",
    "PlottedFile",
    "alike",
    "as_the_sheet",
    "draw",
    "file_part",
    "is_kept",
    "keep",
    "name_of",
    "page_settings",
    "plot",
    "preview",
    "scale_of",
    "scale_text",
    "sheets_of",
    "suggested_path",
    "typed_path",
    "write",
]
