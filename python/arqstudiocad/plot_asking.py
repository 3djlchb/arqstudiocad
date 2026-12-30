"""What the Plot window and its command say to each other (ADR 0074 D1): what
is chosen in it, what it may do in the drawing, and what it has to warn of."""

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Literal

from arqstudiocad.core import CadDocument, CadLayout, CadPlottedSheet
from arqstudiocad.i18n import tr
from arqstudiocad.layout_making import paper_name
from arqstudiocad.layout_viewports import scale_text
from arqstudiocad.plot_styles import PlotStyleLibrary
from arqstudiocad.plot_table_tools import TableTools
from arqstudiocad.plotting import PlotSettings, as_the_sheet, page_settings

#: How far out of the paper, in millimeters, is still on it.
SLACK = 0.05
#: Two scales this near are the same.
SAME = 1e-3


@dataclass(frozen=True, slots=True)
class PlotChoices:
    """What the window remembers from one plot to the next, of any drawing."""

    #: Whether the PDF has the drawing's layers.
    layers: bool = True
    #: Whether it is opened when it is done.
    opens: bool = False
    #: Whether what was changed is kept in the layout.
    keeps: bool = True
    #: Whether several sheets go to a PDF each.
    apart: bool = False


@dataclass(frozen=True, slots=True)
class PlotDraft:
    """What is chosen in the window."""

    #: Those of the sheet that is seen.
    settings: PlotSettings
    path: Path
    #: None before the window was ever shown: those of the last time.
    choices: PlotChoices | None = None
    #: Whether the view of the sheet takes the whole window.
    enlarged: bool = False
    #: Why what was asked could not be done.
    problem: str = ""
    #: The layout that is seen; None: the one the window was opened for.
    layout: int | None = None
    #: How others are plotted, those that were seen before.
    others: Mapping[int, PlotSettings] = field(default_factory=dict)
    #: The layouts to plot; None: the one that is seen, no list being shown.
    sheets: tuple[int, ...] | None = None

    def how(self, sheet: CadLayout) -> PlotSettings:
        """How ``sheet`` is plotted: as was chosen, or as its page says."""
        how = self.settings if sheet.id == self.layout else self.others.get(sheet.id)
        how = page_settings(sheet) if how is None else how
        return replace(how, layers=self.choices is None or self.choices.layers)


#: What the window closed for: to make the PDF, to pick in the drawing the
#: part to plot, or to say the drawing's units.
type PlotAnswer = tuple[Literal["make", "pick", "units"], PlotDraft]


@dataclass(frozen=True, slots=True)
class PlotTools:
    """What the window may do while it is open."""

    #: What it may do with the plot style tables.
    styles: TableTools
    #: Keeps the settings in a layout, and says what was kept.
    keep: Callable[[int, PlotSettings], str]
    #: Keeps how a layout is plotted as a page setup by a name, and says so.
    add_setup: Callable[[int, str, PlotSettings], str]
    #: Asks what unit the model is drawn in, and keeps the answer in the
    #: drawing: its unit, or ``units`` to say it with the drawing's own.
    ask_unit: Callable[[], int | Literal["units"] | None]


#: What a warning offers to do about it.
type Remedy = Literal["find", "monochrome", "scale", "fit", "center"]


@dataclass(frozen=True, slots=True)
class Notice:
    """Something to know before plotting."""

    text: str
    remedies: tuple[Remedy, ...] = ()


def notice(
    document: CadDocument,
    sheet: CadLayout,
    how: PlotSettings,
    tables: PlotStyleLibrary,
    placed: CadPlottedSheet | None,
    size: tuple[float, float] | None,
) -> Notice | None:
    """What to warn of, the most serious alone: a table that is missing, what
    falls off the paper, and scales that are no longer what the sheet says.
    ``size`` is that of what is plotted, in millimeters of the sheet."""
    if how.styled and tables.state(how.plot_styles) == "missing":
        return Notice(
            tr(
                "{name} is missing on this computer. Meanwhile it is plotted in the drawing's "
                "own colors.",
                name=how.plot_styles,
            ),
            ("find", "monochrome"),
        )
    if placed is None:
        return None
    if not placed.fits:
        too_large = size is None or any(
            side * placed.scale > room + SLACK
            for side, room in zip(size, placed.paper, strict=True)
        )
        if too_large or how.offset is None:
            name = paper_name(placed.paper) or tr("this paper")
            remedies: tuple[Remedy, ...] = ("scale", "fit") if sheet.is_model else ("fit",)
            return Notice(tr("It does not fit on {paper} and is cut.", paper=name), remedies)
        return Notice(tr("With that offset, part of it is off the paper."), ("center",))
    if sheet.is_model or as_the_sheet(how) or abs(placed.scale - 1.0) <= SAME:
        return None
    shown = [
        each
        for each in document.layout_viewports(sheet.id)
        if each.on and each.reduction is not None
    ]
    if not shown:
        return None
    main = max(shown, key=lambda each: each.width * each.height)
    assert main.reduction is not None
    return Notice(
        tr(
            "What is at {scale} comes out at {plotted} on this paper.",
            scale=scale_text(document, main),
            plotted=_reduction_text(main.reduction / placed.scale),
        )
    )


def _reduction_text(times: float) -> str:
    """How many times smaller, as a scale is said: ``1:71``."""
    return f"1:{times:.0f}" if times >= 10.0 else f"1:{times:.3g}"


def size_text(scale: float) -> str:
    """How large a sheet comes out: ``at its size, 1:1``."""
    if abs(scale - 1.0) <= SAME:
        return tr("at its size, 1:1")
    percent = f"{scale * 100.0:.3g}"
    if scale < 1.0:
        return tr("reduced to {percent} %", percent=percent)
    return tr("enlarged to {percent} %", percent=percent)


__all__ = [
    "Notice",
    "PlotAnswer",
    "PlotChoices",
    "PlotDraft",
    "PlotTools",
    "Remedy",
    "notice",
    "size_text",
]
