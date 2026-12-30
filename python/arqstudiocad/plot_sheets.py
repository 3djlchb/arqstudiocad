"""Several sheets plotted at once, and the page setups with a name as they are
used to plot (ADR 0074 D1, D6): the files they go to, and what a page setup
says of a sheet and a sheet of a page setup. Nothing is shown here."""

import math
from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path

from arqstudiocad.core import CadDocument, CadLayout
from arqstudiocad.i18n import tr
from arqstudiocad.layout_making import GivenPaper, paper_name
from arqstudiocad.page_setups import SheetPage, find_setup, name_problem, page_of, users
from arqstudiocad.plot_styles import PlotStyleLibrary
from arqstudiocad.plotting import SUFFIX, PlotSettings, file_part

#: How two sides of a paper, in millimeters, may differ and be the same.
SAME = 1e-3

type Box = tuple[float, float, float, float]


def files_of(path: Path, names: Sequence[str], apart: bool) -> list[Path]:
    """The files the sheets called ``names`` go to: ``path``, or one for each
    ``apart``, which have the sheet's name after it."""
    if not apart or len(names) < 2:
        return [path]
    files: list[Path] = []
    taken: set[str] = set()
    for name in names:
        stem, number = f"{path.stem}-{file_part(name)}", 1
        file = stem
        while file.casefold() in taken:
            # What a file cannot be called may be all that told two apart.
            number += 1
            file = f"{stem} ({number})"
        taken.add(file.casefold())
        files.append(path.with_name(file + SUFFIX))
    return files


def sheet_text(how: PlotSettings, own: tuple[float, float], tables: PlotStyleLibrary) -> str:
    """How a sheet is plotted, in a few words: its paper and its table."""
    size = how.paper or own
    paper = paper_name(size) or f"{size[0]:g} x {size[1]:g}"
    if not how.styled or not how.plot_styles:
        return tr("{paper} · no table", paper=paper)
    if tables.state(how.plot_styles) == "missing":
        return tr("{name} is missing", name=how.plot_styles)
    return f"{paper} · {how.plot_styles}"


def box_of(sheet: CadLayout, own: tuple[float, float]) -> Box:
    """The paper of ``sheet``, ``own`` large, on it and in its units."""
    if sheet.paper is None:
        return 0.0, 0.0, own[0] / sheet.unit, own[1] / sheet.unit
    return (*sheet.paper.min, *sheet.paper.max)


def as_setup(
    setup: CadLayout, sheet: CadLayout, usual: GivenPaper, now: PlotSettings
) -> PlotSettings:
    """How ``setup`` says that ``sheet``, plotted as ``now``, is plotted. The
    sheet is not given its paper."""
    if sheet.is_model:
        return _as_the_models(setup, sheet, usual, now)
    page = page_of(setup, usual)
    size, margins = page.paper
    own, free = usual if sheet.paper_size is None else (sheet.paper_size, sheet.margins)
    how = replace(page.how, layers=now.layers)
    if not _same(size, own):
        how = replace(how, paper=size)
        if isinstance(how.area, tuple) and _same(how.area, box_of(sheet, own)):
            # The whole sheet on another paper, as it has to be written.
            return replace(how, area="layout")
    return how if _same(margins, free) else replace(how, margins=margins)


def _as_the_models(
    setup: CadLayout, model: CadLayout, usual: GivenPaper, now: PlotSettings
) -> PlotSettings:
    """The same for the model. What a page setup for sheets plots is no part
    of it, nor is its scale: all of it is, as large as fits."""
    page = page_of(setup, usual)
    own, free = usual if model.paper_size is None else (model.paper_size, model.margins)
    size, margins = page.paper
    how = replace(
        page.how,
        layers=now.layers,
        paper=None if _same(size, own) else size,
        margins=None if _same(margins, free) else margins,
    )
    if setup.is_model:
        return how
    return replace(how, area="extents", scale=None, offset=None, scale_lineweights=False)


def setup_of(sheet: CadLayout, how: PlotSettings, usual: GivenPaper) -> SheetPage:
    """The page setup that says that ``sheet`` is plotted like ``how``. A
    whole sheet on another paper is a box of it: "layout" there would be a
    sheet of that paper."""
    own, free = usual if sheet.paper_size is None else (sheet.paper_size, sheet.margins)
    margins = how.margins or free
    if how.paper is not None and how.area == "layout":
        how, margins = replace(how, area=box_of(sheet, own)), (0.0, 0.0, 0.0, 0.0)
    unsaid = sheet.plots_transparency is None
    return SheetPage(
        (how.paper or own, margins),
        replace(how, paper=None, margins=None, layers=True),
        sheet.plot_styles_shown,
        unsaid,
    )


def setup_problem(document: CadDocument, name: str, of_model: bool = False) -> str:
    """Why what is chosen cannot be kept as the page setup ``name``, for the
    model or for sheets; empty when it can. One that no layout uses may be
    written over."""
    if find_setup(document, name, of_model) is None:
        return name_problem(document, name)
    count = len(users(document, name.strip()))
    if count == 0:
        return ""
    return tr("Layouts that use the one by that name: {count}. Give it another.", count=count)


def _same(a: Sequence[float], b: Sequence[float]) -> bool:
    return all(math.isclose(x, y, abs_tol=SAME) for x, y in zip(a, b, strict=True))


__all__ = ["as_setup", "box_of", "files_of", "setup_of", "setup_problem", "sheet_text"]
