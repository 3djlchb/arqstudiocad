"""PLOT and PREVIEW: a layout, or the model, to a PDF, chosen in the Plot window beside the
view of its sheet; and -PLOT, asked on the command line as AutoCAD's, for who
types and for scripts (ADR 0074 D1). The device is always the PDF, so it is
not asked."""

from collections.abc import Generator, Sequence
from contextlib import suppress
from dataclasses import replace
from functools import partial
from pathlib import Path
from typing import Any, Literal

from arqstudiocad.commands import (
    Background,
    CommandCancelledError,
    CommandContext,
    CommandScript,
    Option,
    Prompt,
)
from arqstudiocad.commands.layouts import drawing_of, typed_page
from arqstudiocad.commands.plot_styles import typed_table
from arqstudiocad.commands.plot_tables import look_of, table_tools
from arqstudiocad.commands.units import units
from arqstudiocad.commands.viewports import ask_unit
from arqstudiocad.core import CadDocument, CadLayout, CadPlottedSheet
from arqstudiocad.events import Drag
from arqstudiocad.i18n import tr
from arqstudiocad.layout_making import find_layout, page_text
from arqstudiocad.layout_viewports import front_layout
from arqstudiocad.model_plotting import model_scale_text
from arqstudiocad.page_setups import find_setup
from arqstudiocad.plot_asking import PlotChoices, PlotDraft, PlotTools
from arqstudiocad.plot_sheets import files_of, setup_of
from arqstudiocad.plot_styles import sheet_of
from arqstudiocad.plotting import (
    Area,
    PlotSettings,
    PlotSheet,
    PlottedFile,
    is_kept,
    keep,
    name_of,
    page_settings,
    plot,
    scale_of,
    scale_text,
    sheets_of,
    suggested_path,
    typed_path,
    write,
)

type Asking[T] = Generator[Prompt | Background, Any, T]


def plot_window(ctx: CommandContext, enlarged: bool = False, every: bool = False) -> CommandScript:
    """PLOT, with ``enlarged`` PREVIEW and with ``every`` PUBLISH: the layout
    in front, the model when no one is, or all the layouts. The window closes
    to pick in the drawing, and comes back as it was; also when the PDF could
    not be made, saying why."""
    if ctx.ui is None:
        yield from plot_typed(ctx)
        return
    document = drawing_of(ctx)
    layouts = document.layouts
    sheet = front_layout(document) or document.model_layout
    if every:
        if not layouts:
            raise CommandCancelledError(tr("The drawing has no layouts to plot."))
        sheet = layouts[0] if sheet.is_model else sheet

    def ask_for_unit() -> int | Literal["units"] | None:
        assert ctx.ui is not None
        answer = ctx.ui.ask_scale_unit(document)
        if isinstance(answer, int):
            ctx.session.edit(document, lambda d: d.set_scale_unit(answer))
        return answer

    draft = PlotDraft(
        page_settings(sheet),
        suggested_path(document, None if every else sheet),
        enlarged=enlarged,
        sheets=tuple(each.id for each in layouts) if every else None,
    )
    while True:
        # Again each time: what the screen shows may be other.
        tools = PlotTools(
            table_tools(ctx, document, sheet),
            partial(_keep, ctx, document),
            partial(_add_setup, ctx, document),
            ask_for_unit,
        )
        answer = ctx.ui.plot(document, sheet, draft, tools)
        if answer is None:
            raise CommandCancelledError()
        way, draft = answer
        if draft.layout is None:
            draft = replace(draft, layout=sheet.id)
        # The one that is seen now, as it is now.
        assert draft.layout is not None
        sheet = sheet_of(document, draft.layout) or sheet
        if way == "units":
            with suppress(CommandCancelledError):
                yield from units(ctx)
            continue
        if way == "pick":
            area = yield from pick_box(ctx, document, sheet)
            # Large and in the middle, as one that is picked is wanted.
            settings = replace(draft.settings, area=area, scale=None, offset=None)
            draft = replace(draft, settings=settings, enlarged=False)
            continue
        wanted = (sheet.id,) if draft.sheets is None else draft.sheets
        jobs = [(each, draft.how(each)) for each in sheets_of(document) if each.id in wanted]
        choices = draft.choices or PlotChoices()
        try:
            files = yield from plot_to(ctx, document, jobs, draft.path, choices.apart)
        except CommandCancelledError as error:
            draft = replace(draft, problem=str(error))
            continue
        break
    if draft.choices is None:
        return
    if choices.keeps:
        document.begin_group("PLOT")
        try:
            said = [_keep(ctx, document, each.id, how, whole=False) for each, how in jobs]
        finally:
            document.end_group()
        for text in filter(None, said):
            ctx.message(text)
    if choices.opens:
        ctx.ui.open_file(files[0])


def _add_setup(
    ctx: CommandContext, document: CadDocument, layout: int, name: str, how: PlotSettings
) -> str:
    """Keeps how the layout is plotted as the page setup ``name``."""
    sheet = sheet_of(document, layout)
    assert sheet is not None
    page = setup_of(sheet, how, ctx.layout_paper()).core()
    if sheet.is_model:
        ctx.session.edit(document, lambda d: d.put_model_page_setup(name, page))
        return tr("{name} made.", name=name)
    there = find_setup(document, name)
    old = None if there is None else there.name
    ctx.session.edit(document, lambda d: d.put_page_setup(name, page, old))
    return tr("{name} made.", name=name)


def _keep(
    ctx: CommandContext, document: CadDocument, layout: int, how: PlotSettings, whole: bool = True
) -> str:
    """Keeps ``how`` in the layout, and says what was kept; without
    ``whole``, only what was not."""
    sheet = sheet_of(document, layout)
    if sheet is None:
        return ""
    if not is_kept(sheet, how):
        if sheet.is_model:
            page = setup_of(sheet, how, ctx.layout_paper()).core()
            ctx.session.edit(document, lambda d: d.set_model_page(page))
        else:
            ctx.session.edit(document, partial(keep, sheet=sheet, how=how))
        sheet = sheet_of(document, layout) or sheet
    if is_kept(sheet, how):
        return tr("Settings kept in {name}.", name=name_of(sheet)) if whole else ""
    if is_kept(sheet, replace(how, margins=None)):
        return tr(
            "Settings kept in {name}, but for the margins: its page has its own.", name=sheet.name
        )
    if how.paper is not None:
        return tr(
            "The plot styles and the options were kept in {name}. The other paper was not, nor "
            "what goes with it: the layout has its own.",
            name=sheet.name,
        )
    return tr(
        "The plot styles and the options were kept in {name}. The scale was not: its page has "
        "another already, which its sheet is measured by.",
        name=sheet.name,
    )


def plot_typed(ctx: CommandContext) -> CommandScript:
    """-PLOT, with AutoCAD's questions in its order."""
    document = drawing_of(ctx)
    detailed = yield from _yes_no(ctx, tr("Detailed plot configuration?"), False)
    sheet = yield from _which_sheet(ctx, document)
    settings = page_settings(sheet)
    if detailed:
        settings = yield from _detailed(ctx, document, sheet, settings)
    path = yield from _file(ctx, suggested_path(document, sheet))
    if not (yield from _yes_no(ctx, tr("Proceed with plot"), True)):
        raise CommandCancelledError()
    yield from plot_to(ctx, document, [(sheet, settings)], path)


def _which_sheet(ctx: CommandContext, document: CadDocument) -> Asking[CadLayout]:
    """A layout, or the model, by its name."""
    model = document.model_layout
    front = front_layout(document) or model
    while True:
        typed = str(
            (yield ctx.ask(tr("Enter a layout name, or Model"), default=name_of(front)))
        ).strip()
        found = find_layout(document, typed)
        if found is not None:
            return found
        if typed.casefold() in ("model", name_of(model).casefold()):
            return model
        ctx.message(tr("There is no layout {name}.", name=typed))


def _detailed(
    ctx: CommandContext, document: CadDocument, sheet: CadLayout, now: PlotSettings
) -> Asking[PlotSettings]:
    own = sheet.paper_size or ctx.layout_paper()[0]
    paper = yield from typed_page(ctx, sheet)
    upside_down = yield from _yes_no(ctx, tr("Plot upside down?"), now.upside_down)
    area = yield from _area(ctx, document, sheet, now.area)
    whole = area == "layout"
    # A sheet on its own paper is as it is; on another, or a part, it fits.
    fits = not whole or paper != own
    scale = yield from _scale(ctx, None if fits else 1.0, sheet.is_model)
    if sheet.is_model and scale is not None and document.model_unit is None:
        # What a millimeter of the model is, is not known.
        yield from ask_unit(ctx, document)
    offset = yield from _offset(ctx, centred=fits)
    named = now.styled and bool(now.plot_styles)
    styles = yield from _yes_no(ctx, tr("Plot with plot styles?"), named)
    table = (yield from typed_table(ctx, now.plot_styles)) if styles else now.plot_styles
    lineweights = yield from _yes_no(ctx, tr("Plot with lineweights?"), now.lineweights)
    thinner = (
        lineweights
        and not sheet.is_model
        and (
            yield from _yes_no(ctx, tr("Scale lineweights with plot scale?"), now.scale_lineweights)
        )
    )
    see_through = yield from _yes_no(ctx, tr("Plot transparency?"), now.transparency)
    layers = yield from _yes_no(ctx, tr("Include the drawing's layers in the PDF?"), now.layers)
    return replace(
        now,
        paper=None if paper == own else paper,
        area=area,
        scale=scale,
        offset=offset,
        upside_down=upside_down,
        plot_styles=table,
        styled=styles,
        lineweights=lineweights,
        scale_lineweights=thinner,
        transparency=see_through,
        layers=layers,
    )


def _yes_no(ctx: CommandContext, message: str, yes: bool) -> Asking[bool]:
    options = [Option("Y", tr("Yes")), Option("N", tr("No"))]
    answer = yield ctx.choose(message, options, default="Y" if yes else "N")
    return bool(answer == "Y")


def _area(ctx: CommandContext, document: CadDocument, sheet: CadLayout, now: Area) -> Asking[Area]:
    names: dict[str, Area] = {"L": "layout", "D": "display", "E": "extents"}
    texts = {"L": tr("Layout"), "D": tr("Display"), "E": tr("Extents")}
    del names["L" if sheet.is_model else "D"]
    options = [*(Option(key, texts[key]) for key in names), Option("W", tr("Window"))]
    default = "L"
    if sheet.is_model:
        default = "D" if now == "display" else "E"
    answer = yield ctx.choose(tr("Enter plot area"), options, default=default)
    if answer in names:
        return names[str(answer)]
    return (yield from pick_box(ctx, document, sheet))


def pick_box(
    ctx: CommandContext, document: CadDocument, sheet: CadLayout
) -> Asking[tuple[float, float, float, float]]:
    """A box picked on the sheet, or on the model, by two corners."""
    front, wanted = front_layout(document), None if sheet.is_model else sheet.id
    if (None if front is None else front.id) != wanted:
        # Its corners are picked on it.
        ctx.session.show_layout(document, wanted)
    if document.entered_viewport is not None:
        ctx.session.enter_viewport(document, None)
    first = yield ctx.point(tr("Specify first corner"))
    while True:
        drag = Drag("rectangle", band=False)
        second = yield ctx.point(tr("Specify opposite corner"), first, drag=drag)
        if second[0] != first[0] and second[1] != first[1]:
            break
        ctx.message(tr("The plot area needs a width and a height."))
    if sheet.is_model:
        # As it is seen, from wherever it is.
        first, second = document.seen_from_plan(first), document.seen_from_plan(second)
    return (
        min(first[0], second[0]),
        min(first[1], second[1]),
        max(first[0], second[0]),
        max(first[1], second[1]),
    )


def _scale(ctx: CommandContext, now: float | None, of_model: bool = False) -> Asking[float | None]:
    fit = tr("Fit")
    message = (
        tr("Enter plot scale (1:100, or plotted millimeters=drawing millimeters) or Fit")
        if of_model
        else tr("Enter plot scale (plotted millimeters=drawing millimeters) or Fit")
    )
    default = fit if now is None else scale_text(now)
    while True:
        typed = str((yield ctx.ask(message, default=default))).strip()
        if typed.casefold() in ("f", "fit", fit.casefold()):
            return None
        scale = scale_of(typed)
        if scale is not None:
            return scale
        ctx.message(tr("{text} is not a scale.", text=typed))


def _offset(ctx: CommandContext, centred: bool) -> Asking[tuple[float, float] | None]:
    center = tr("Center")
    while True:
        typed = str(
            (
                yield ctx.ask(
                    tr("Enter plot offset (x,y in millimeters) or Center"),
                    default=center if centred else "0,0",
                )
            )
        ).strip()
        if typed.casefold() in ("c", "center", center.casefold()):
            return None
        x, _, y = typed.partition(",")
        try:
            return float(x), float(y)
        except ValueError:
            ctx.message(tr("{text} is not an offset.", text=typed))


def _file(ctx: CommandContext, suggested: Path) -> Asking[Path]:
    """Where to write it; another file by its name only when told so."""
    while True:
        typed = str((yield ctx.ask(tr("Enter file name"), default=str(suggested))))
        path = typed_path(typed, suggested)
        if not path.exists():
            return path
        question = tr("{name} already exists. Replace it?", name=path.name)
        if (yield from _yes_no(ctx, question, False)):
            return path


def plot_to(
    ctx: CommandContext,
    document: CadDocument,
    jobs: Sequence[tuple[CadLayout, PlotSettings]],
    path: Path,
    apart: bool = False,
) -> Generator[Prompt | Background, Any, list[Path]]:
    """Plots each sheet as it is said to ``path``, a page each, or to a file
    each when ``apart``; says what was done and what the user has to know of
    it. The files it made."""
    look = look_of(ctx, document)
    pages = [
        PlotSheet(sheet.id, how, ctx.plot_styles.find(how.plot_styles) if how.styled else None)
        for sheet, how in jobs
    ]
    names = [name_of(sheet) for sheet, _ in jobs]
    files = files_of(path, names, apart)
    stem = Path(document.name).stem
    done = 0

    def told(_pages: int) -> None:
        nonlocal done
        done += 1

    def work() -> list[PlottedFile]:
        made = []
        # All of them first: when one cannot be, none is written.
        for number in range(len(files)):
            own = pages if len(files) == 1 else [pages[number]]
            title = f"{stem} - {names[number]}" if len(own) == 1 else stem
            made.append(plot(document, own, look, title, told))
        for file, each in zip(files, made, strict=True):
            writing.append(file)
            write(file, each)
        return made

    writing: list[Path] = []
    message = (
        tr("Plotting {name}…", name=names[0])
        if len(jobs) == 1
        else tr("Plotting {count} sheets…", count=len(jobs))
    )
    try:
        made = yield ctx.background(work, message)
    except ValueError as error:
        text = tr("The layout {name} has nothing to plot with these settings.", name=names[done])
        if jobs[done][0].is_model:
            text = tr("The model has nothing to plot with these settings.")
        raise CommandCancelledError(text) from error
    except OSError as error:
        raise CommandCancelledError(
            tr(
                "{name} could not be written. Is it open in another program? {reason}",
                name=writing[-1].name,
                reason=str(error),
            )
        ) from error
    sheets = [sheet for each in made for sheet in each.sheets]
    if len(jobs) == 1:
        scale = sheets[0].scale
        of_model = jobs[0][0].is_model
        ctx.message(
            tr(
                "Plotted {name}: {page}, scale {scale}.",
                name=str(path),
                page=page_text(sheets[0].paper),
                scale=model_scale_text(document, scale) if of_model else scale_text(scale),
            )
        )
    elif apart:
        text = tr("Plotted to {folder}: {count} PDFs.", folder=str(path.parent), count=len(files))
        ctx.message(text)
    else:
        ctx.message(tr("Plotted {name}: {count} sheets.", name=str(path), count=len(jobs)))
    _say_sheets(ctx, names, sheets, jobs[0][0].is_model)
    tables = {how.plot_styles.casefold(): how.plot_styles for _, how in jobs if how.styled}
    for name in tables.values():
        _say_table(ctx, name)
    return files


def _say_sheets(
    ctx: CommandContext, names: list[str], sheets: list[CadPlottedSheet], of_model: bool
) -> None:
    """What the user has to know of what was plotted, the first of it the
    model or not."""
    off = [name for name, sheet in zip(names, sheets, strict=True) if not sheet.fits]
    if off and len(names) == 1:
        ctx.message(
            tr("Part of the model is off the paper.")
            if of_model
            else tr("Part of the layout is off the paper.")
        )
    elif off:
        ctx.message(tr("Part of these layouts is off the paper: {names}.", names=", ".join(off)))
    missing = sum(sheet.missing for sheet in sheets)
    if missing:
        ctx.message(tr("Objects not drawn yet, plotted as a dashed box: {count}.", count=missing))


def _say_table(ctx: CommandContext, name: str) -> None:
    """Why the sheet was plotted without the table it names."""
    match ctx.plot_styles.state(name):
        case "missing":
            ctx.message(
                tr(
                    "{name} is not among your plot styles, so it was plotted in the drawing's own "
                    "colors. Bring it in or choose another with STYLESMANAGER.",
                    name=name,
                )
            )
        case "by_name":
            ctx.message(
                tr(
                    "{name} is a table of named plot styles, which are not used yet: it was "
                    "plotted in the drawing's own colors.",
                    name=name,
                )
            )
        case _:
            pass


__all__ = ["pick_box", "plot_to", "plot_typed", "plot_window"]
