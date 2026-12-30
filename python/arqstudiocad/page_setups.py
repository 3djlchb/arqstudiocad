"""Page setups with a name (ADR 0074 D11): what a page is as the windows edit
it, what its name may be, how the sheet is seen with it before it is given, and
what the windows may do in the drawing. Nothing is shown here."""

from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path
from typing import TYPE_CHECKING

from arqstudiocad.core import CadChangeSet, CadDocument, CadLayout, CadPage
from arqstudiocad.i18n import tr
from arqstudiocad.layout_making import GivenPaper, page_text
from arqstudiocad.plot_table_tools import TableTools
from arqstudiocad.plotting import (
    OtherPage,
    PlotSettings,
    as_the_sheet,
    page_settings,
    scale_text,
)

if TYPE_CHECKING:
    from arqstudiocad.sheet_templates import TemplateTools

#: What a name cannot have, as any of the drawing's.
FORBIDDEN = '<>/\\":;?*|,=`'
LONGEST_NAME = 255

type Margins = tuple[float, float, float, float]

#: The margins offered by name: left, bottom, right and top, in millimeters.
NORMAL = (5.0, 5.0, 5.0, 5.0)
NONE = (0.0, 0.0, 0.0, 0.0)
FILING = (25.0, 10.0, 10.0, 10.0)


@dataclass(frozen=True, slots=True)
class SheetPage:
    """A paper and how it is plotted, as the windows edit it."""

    paper: GivenPaper
    #: On that paper: its own is None.
    how: PlotSettings
    #: Whether the sheet is seen with its table while it is worked on.
    shown: bool = False
    #: Whether the page said nothing of transparency.
    unsaid: bool = False

    def core(self) -> CadPage:
        """The same, for the core. A page that said nothing of transparency
        says nothing while it is left as it was."""
        how = self.how
        if as_the_sheet(how):
            # Fitted to its own paper, or centred on it, it is the same.
            how = replace(how, scale=1.0, offset=(0.0, 0.0))
        size, margins = self.paper
        return CadPage(
            size,
            margins,
            plot_styles=how.plot_styles,
            uses_plot_styles=how.styled,
            lineweights=how.lineweights,
            scale_lineweights=how.scale_lineweights,
            transparency=None if self.unsaid and how.transparency else how.transparency,
            paper_on_top=how.paper_on_top,
            area=how.area,
            scale=how.scale,
            offset=how.offset,
            upside_down=how.upside_down,
            plot_styles_shown=self.shown,
        )


def page_of(sheet: CadLayout, usual: GivenPaper) -> SheetPage:
    """What the page of ``sheet`` says, a layout or a page setup; one without
    a paper has the ``usual``."""
    paper = usual if sheet.paper_size is None else (sheet.paper_size, sheet.margins)
    unsaid = sheet.plots_transparency is None
    return SheetPage(paper, page_settings(sheet), sheet.plot_styles_shown, unsaid)


def as_seen(now: CadLayout, how: PlotSettings) -> tuple[PlotSettings, OtherPage | None]:
    """How to plot a sheet as its page would, being ``now`` what it would be:
    the settings, and the page for them."""
    size, paper = now.paper_size, now.paper
    if size is None or paper is None:
        return how, None
    return replace(how, paper=size), OtherPage(now.margins, (*paper.min, *paper.max))


@dataclass(frozen=True, slots=True)
class PageDraft:
    """A page setup being written."""

    #: What it is called now; empty for a new one, and for a layout's own.
    name: str
    #: What is written as its name; None for a layout's own settings.
    typed: str | None
    page: SheetPage
    #: Whether it is given to the layout when it is accepted.
    use: bool = False


@dataclass(frozen=True, slots=True)
class PageAsked:
    """What the windows closed for: the part of the sheet that is plotted is to
    be picked in the drawing, and then they go on as they were."""

    layout: int
    #: The one chosen in the list; empty for the layout's own settings.
    chosen: str
    draft: PageDraft


@dataclass(frozen=True, slots=True)
class PageTools:
    """What the windows may do in the drawing while they are open."""

    #: What they may do with the plot style tables.
    styles: TableTools
    #: The paper of who has none.
    usual: GivenPaper
    #: Tells the application what was done in the drawing.
    report: Callable[[CadChangeSet], CadChangeSet]
    #: Brings the tab of a layout to the front.
    bring_to_front: Callable[[int], None]
    #: Shows all of the sheet in front.
    show_whole: Callable[[], object]
    #: Opens another drawing to read it, on any thread, and lets go of it.
    read: Callable[[Path], CadDocument]
    let_go: Callable[[CadDocument], None]
    #: The templates of sheets there are.
    templates: "TemplateTools"


def find_setup(document: CadDocument, name: str, of_model: bool = False) -> CadLayout | None:
    """The page setup called ``name``, whatever its capitals, of those for
    sheets, or of those for the model."""
    wanted = name.strip().casefold()
    setups = document.model_page_setups if of_model else document.page_setups
    return next((each for each in setups if each.name.casefold() == wanted), None)


def users(document: CadDocument, name: str) -> list[CadLayout]:
    """The layouts that use the page setup ``name``."""
    wanted = name.casefold()
    return [each for each in document.layouts if name and each.page_setup.casefold() == wanted]


def name_problem(document: CadDocument, name: str, own: str = "") -> str:
    """Why ``name`` cannot be that of a page setup, now called ``own``; empty
    when it can."""
    name = name.strip()
    if not name:
        return tr("Give it a name.")
    if len(name) > LONGEST_NAME or any(each in FORBIDDEN or ord(each) < 32 for each in name):
        return tr("A name cannot be so long, nor have any of {characters}", characters=FORBIDDEN)
    if name.casefold() != own.casefold() and document.has_page_setup(name):
        return tr("There is another page setup called {name}.", name=name)
    return ""


def new_name(document: CadDocument) -> str:
    """The name of the next new one: Setup1, Setup2… the first free."""
    number = 1
    while document.has_page_setup(tr("Setup{number}", number=number)):
        number += 1
    return tr("Setup{number}", number=number)


def sheets_text(count: int) -> str:
    """How many layouts use one."""
    return tr("1 layout") if count == 1 else tr("{count} layouts", count=count)


def plotted_text(how: PlotSettings) -> str:
    """What of the sheet is plotted, and how large: ``Extents, 1:2``."""
    names = {"layout": tr("Layout"), "extents": tr("Extents"), "display": tr("Display")}
    area = names[how.area] if isinstance(how.area, str) else tr("Window")
    if as_the_sheet(how):
        return f"{area}, 1:1"
    scale = tr("fitted to the paper") if how.scale is None else scale_text(how.scale)
    return f"{area}, {scale}"


def summary(sheet: CadLayout) -> str:
    """One in a line: its paper and its table."""
    page = tr("without a paper") if sheet.paper_size is None else page_text(sheet.paper_size)
    return f"{page} · {sheet.plot_styles}" if sheet.plot_styles else page


def tools_apart(tools: PageTools, document: CadDocument, sheet: CadLayout) -> PageTools:
    """The same for ``sheet`` of ``document``, which nobody else sees."""
    styles = replace(tools.styles, document=document, layout=sheet.id, use_everywhere=None)
    return replace(
        tools,
        styles=styles,
        report=lambda changes: changes,
        bring_to_front=lambda _layout: None,
        show_whole=lambda: None,
    )


__all__ = [
    "FILING",
    "FORBIDDEN",
    "NONE",
    "NORMAL",
    "Margins",
    "PageAsked",
    "PageDraft",
    "PageTools",
    "SheetPage",
    "as_seen",
    "find_setup",
    "name_problem",
    "new_name",
    "page_of",
    "plotted_text",
    "sheets_text",
    "summary",
    "users",
]
