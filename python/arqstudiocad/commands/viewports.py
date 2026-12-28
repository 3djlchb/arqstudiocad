"""The viewports of a layout (ADR 0072 D4, D5): MVIEW makes them, by two
corners, several at once, or from a view of the model taken in its tab (New);
VPSCALE gives them a scale, which locks them; VPMAX fills the drawing area
with one, to work in the model, and VPMIN goes back to the sheet."""

from collections.abc import Generator
from typing import Any

from arqstudiocad.commands import (
    Background,
    Command,
    CommandCancelledError,
    CommandContext,
    CommandScript,
    Option,
    Prompt,
    ViewControl,
)
from arqstudiocad.commands.modify import select_objects
from arqstudiocad.commands.units import units
from arqstudiocad.commands.views import THREE, TWO
from arqstudiocad.core import CadDocument, CadLayout
from arqstudiocad.events import Drag
from arqstudiocad.i18n import tr
from arqstudiocad.layout_viewports import (
    SCALE_UNITS,
    Box,
    chosen_viewports,
    doubtful_unit,
    front_layout,
    printable,
    scale_text,
    set_scale,
    unit_names,
)
from arqstudiocad.points import Point

#: How much of the paper a new view takes at most, each way.
SHARE = 0.6
#: What the prompts for a unit take, by INSUNITS' number.
UNIT_KEYS = {4: "MM", 5: "CM", 6: "M", 2: "F", 1: "I"}

type Asking[T] = Generator[Prompt, Any, T]


def mview(ctx: CommandContext) -> CommandScript:
    """MVIEW, AutoCAD's: a viewport by two corners; Fit, on all the printer
    reaches; two, three or four at once; New, a view of the model framed in
    its tab and placed on the sheet at a scale; ON and OFF, which show and
    hide what some show; and Lock. A new one shows all of the model at the
    largest scale in use, and is locked."""
    document, layout = _on_paper(ctx)
    options = [
        Option("ON", tr("ON")),
        Option("OFF", tr("OFF")),
        Option("F", tr("Fit")),
        Option("L", tr("Lock")),
        Option("NE", tr("NEw")),
        Option("2", "2"),
        Option("3", "3"),
        Option("4", "4"),
    ]
    answer = yield ctx.point(tr("Specify corner of viewport"), options=options, default="F")
    if answer in ("ON", "OFF"):
        yield from _change(ctx, document, on=answer == "ON")
    elif answer == "L":
        locks = [Option("ON", tr("ON")), Option("OFF", tr("OFF"))]
        locked = yield ctx.choose(tr("Viewport view locking"), locks, default="ON")
        yield from _change(ctx, document, locked=locked == "ON")
    elif answer == "NE":
        yield from _new_view(ctx, document, layout)
    elif answer == "F":
        yield from _make(ctx, document, layout, _whole_sheet(layout), "single")
    elif answer in ("2", "3", "4"):
        name = yield from _arrangement(ctx, answer)
        fit = [Option("F", tr("Fit"))]
        first = yield ctx.point(tr("Specify first corner"), options=fit, default="F")
        box = _whole_sheet(layout) if first == "F" else (yield from _box(ctx, first))
        yield from _make(ctx, document, layout, box, name)
    else:
        yield from _make(ctx, document, layout, (yield from _box(ctx, answer)), "single")


def _on_paper(ctx: CommandContext) -> tuple[CadDocument, CadLayout]:
    """The drawing with a layout in front, on whose paper the command works:
    a viewport entered is left."""
    document = ctx.document()
    layout = front_layout(document)
    if layout is None:
        raise CommandCancelledError(tr("Viewports are made on a layout: choose its tab."))
    _to_paper(ctx, document)
    return document, layout


def _to_paper(ctx: CommandContext, document: CadDocument) -> None:
    if document.entered_viewport is not None:
        ctx.session.enter_viewport(document, None)


def _whole_sheet(layout: CadLayout) -> Box:
    box = printable(layout)
    if box is None:
        raise CommandCancelledError(tr("This layout has no paper: show two corners."))
    return box


def _box(ctx: CommandContext, first: Point) -> Asking[Box]:
    """The rectangle from ``first`` to a corner that gives it a size."""
    while True:
        drag = Drag("rectangle", band=False)
        second = yield ctx.point(tr("Specify opposite corner"), first, drag=drag)
        if second[0] != first[0] and second[1] != first[1]:
            return first, second
        ctx.message(tr("The viewport needs a width and a height."))


def _arrangement(ctx: CommandContext, count: str) -> Asking[str]:
    """How two or three share the rectangle, as -VPORTS'; four, equally."""
    if count == "4":
        return "four-equal"
    options = [Option("H", tr("Horizontal")), Option("V", tr("Vertical"))]
    if count == "2":
        key = yield ctx.choose(tr("Enter viewport arrangement"), options, default="V")
        return TWO[key]
    options += [
        Option("A", tr("Above")),
        Option("B", tr("Below")),
        Option("L", tr("Left")),
        Option("R", tr("Right")),
    ]
    key = yield ctx.choose(tr("Enter viewport arrangement"), options, default="R")
    return THREE[key]


def _make(
    ctx: CommandContext, document: CadDocument, layout: CadLayout, box: Box, arrangement: str
) -> CommandScript:
    """Makes them, showing the whole model: one undo step with the answer to
    what the model's unit is, when it is asked."""
    frames = document.viewport_frames(*box, arrangement)
    document.begin_group("MVIEW")
    try:
        (x0, y0), (x1, y1) = frames[0]
        yield from settle_unit(ctx, document, layout, (x1 - x0, y1 - y0))
        known = document.model_unit is not None
        made, changes = document.add_viewports(frames, locked=known)
        ctx.session.report(document, changes)
    finally:
        document.end_group()
    _tell(ctx, document, made)


def _tell(ctx: CommandContext, document: CadDocument, made: list[int]) -> None:
    """Leaves what was made selected, its scale said."""
    ctx.session.clear_selection(document)
    ctx.session.select(document, made)
    first = chosen_viewports(ctx.session, document)[0]
    if first.reduction is None:
        ctx.message(tr("The viewport shows the whole model, at no scale."))
        return
    scale = scale_text(document, first)
    ctx.message(tr("Scale {scale}; the view is locked.", scale=scale))


def _model_size(document: CadDocument) -> tuple[float, float]:
    bounds = document.model_bounds
    if bounds is None:
        return 0.0, 0.0
    return bounds.max[0] - bounds.min[0], bounds.max[1] - bounds.min[1]


def settle_unit(
    ctx: CommandContext, document: CadDocument, layout: CadLayout, room: tuple[float, float]
) -> CommandScript:
    """Asks what unit the model is drawn in, when the scales need it and the
    drawing does not say it or says what cannot be (P3): once, for what is
    said is kept in the drawing. Without an answer there is no scale."""
    if not doubtful_unit(document, layout, room, _model_size(document)):
        return
    if ctx.ui is not None:
        answer = ctx.ui.ask_scale_unit(document)
        if answer == "units":
            yield from units(ctx)
            return
    else:
        names = unit_names()
        options = [Option(UNIT_KEYS[unit], names[unit]) for unit in SCALE_UNITS]
        key = yield ctx.choose(tr("Unit the model is drawn in"), options, default="MM")
        answer = next(unit for unit, known in UNIT_KEYS.items() if known == key)
    if isinstance(answer, int):
        ctx.session.report(document, document.set_scale_unit(answer))


def _change(
    ctx: CommandContext,
    document: CadDocument,
    on: bool | None = None,
    locked: bool | None = None,
) -> CommandScript:
    """ON, OFF and Lock, of the viewports selected."""
    ids = yield from _viewports(ctx, document)
    if ids:
        ctx.session.edit(document, lambda d: d.change_viewports(ids, on=on, locked=locked))


def _viewports(
    ctx: CommandContext, document: CadDocument
) -> Generator[Prompt | Background, Any, list[int]]:
    """Viewports of the sheet, selected before or now."""
    chosen = yield from select_objects(ctx, document)
    front = document.front_layout
    there = {v.id for v in document.layout_viewports(front)} if front is not None else set()
    ids = [entity for entity in chosen if entity in there]
    if not ids:
        ctx.message(tr("No viewport is selected. One is selected by its edge."))
    return ids


# New: a view of the model, placed on the sheet


def _new_view(ctx: CommandContext, document: CadDocument, layout: CadLayout) -> CommandScript:
    """New: the model is shown whole in its tab, two corners frame what is
    wanted (again, when they were wrong), Enter goes back to the sheet, and a
    click places it at a scale, which a right click changes."""
    if ctx.ui is None:
        raise CommandCancelledError(tr("There is no view to change."))
    session = ctx.session
    session.show_layout(document, None)
    try:
        control = ctx.ui.view(document)
        if control is None:
            raise CommandCancelledError(tr("There is no view to change."))
        before = control.frame()
        control.zoom_extents()
        try:
            box = yield from _framed(ctx)
            seen = _seen(control, box)
            picture = control.picture(*box)
            style = control.visual_style
            # The view may have been turned meanwhile.
            direction = control.frame()[0]
        finally:
            control.show_frame(before)
    finally:
        if document.is_open:
            session.show_layout(document, layout.id)
    (u0, v0), (u1, v1) = seen
    size = (u1 - u0, v1 - v0)
    paper = printable(layout)
    if paper is None:
        paper = ((0.0, 0.0), (420.0 / layout.unit, 297.0 / layout.unit))
    room = (SHARE * (paper[1][0] - paper[0][0]), SHARE * (paper[1][1] - paper[0][1]))
    document.begin_group("MVIEW")
    try:
        yield from settle_unit(ctx, document, layout, room)
        scale = document.usual_scale_for(size, room, layout.id)
        factor = min(room[0] / size[0], room[1] / size[1])
        while True:
            if scale is not None and document.model_unit is not None:
                factor = document.model_unit / (scale * layout.unit)
            on_paper = (size[0] * factor, size[1] * factor)
            answer = yield _placing(ctx, document, scale, on_paper, picture)
            if answer == "S":
                scale = yield from _ask_scale(ctx, document, scale)
            elif isinstance(answer, str):
                scale = document.parse_scale(answer)
            else:
                break
        (x, y), (w, h) = answer, on_paper
        frame = ((x - w / 2, y - h / 2), (x + w / 2, y + h / 2))
        view = (direction, ((u0 + u1) / 2, (v0 + v1) / 2), size[1])
        made, changes = document.add_viewports(
            [frame], view=view, visual_style=style, locked=scale is not None
        )
        session.report(document, changes)
    finally:
        document.end_group()
    _tell(ctx, document, made)


def _framed(ctx: CommandContext) -> Asking[Box]:
    """Two corners in the model, and again until Enter."""
    first = yield ctx.point(tr("Specify first corner of the view"))
    while True:
        box = yield from _box(ctx, first)
        shown = Drag("viewport", band=False, frame=box)
        first = yield ctx.point(
            tr("Press Enter to place it on the layout, or specify another first corner"),
            optional=True,
            drag=shown,
        )
        if first is None:
            return box


def _seen(control: ViewControl, box: Box) -> Box:
    """The rectangle around ``box`` as the view sees it, on its plane."""
    (x0, y0), (x1, y1) = box
    corners = [control.seen_point(p) for p in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))]
    across, up = [u for u, _ in corners], [v for _, v in corners]
    return (min(across), min(up)), (max(across), max(up))


def _placing(
    ctx: CommandContext,
    document: CadDocument,
    scale: float | None,
    size: tuple[float, float],
    picture: tuple[int, int, bytes] | None,
) -> Prompt:
    name = "" if scale is None else document.scale_name(scale)
    drag = Drag("viewport", band=False, size=size, label=name, picture=picture)
    if scale is None:
        return ctx.point(tr("Specify where the view goes on the layout"), drag=drag)
    usual = tuple(Option(known, known) for known, _ in document.usual_scales())
    message = tr("Specify where the view goes on the layout, at {scale}", scale=name)
    return ctx.point(message, options=[Option("S", tr("Scale"))], drag=drag, menu=usual)


def _ask_scale(ctx: CommandContext, document: CadDocument, now: float | None) -> Asking[float]:
    """A scale typed: 1:75, 75 or 0.02."""
    default = None if now is None else document.scale_name(now)
    while True:
        typed = yield ctx.ask(tr("Enter scale (1:75, or a factor)"), default=default)
        if now is not None and typed == default:
            return now
        scale = document.parse_scale(typed)
        if scale is not None:
            return scale
        ctx.message(tr("{text} is not a scale.", text=typed))


def vpscale(ctx: CommandContext) -> CommandScript:
    """VPSCALE: the scale of the viewport entered, or of those selected,
    any typed one; it locks them."""
    document = ctx.document()
    layout = front_layout(document)
    if layout is None:
        raise CommandCancelledError(tr("Only a layout's viewports have a scale."))
    found = chosen_viewports(ctx.session, document)
    if not found:
        ids = yield from _viewports(ctx, document)
        found = [v for v in document.layout_viewports(layout.id) if v.id in ids]
    if not found:
        return
    ids = [viewport.id for viewport in found]
    document.begin_group("VPSCALE")
    try:
        if document.model_unit is None:
            yield from settle_unit(ctx, document, layout, (found[0].width, found[0].height))
        if document.model_unit is None:
            raise CommandCancelledError(tr("A scale needs the unit the model is drawn in."))
        # Again: a unit just said tells the scale it has.
        now = next(v for v in document.layout_viewports(layout.id) if v.id == ids[0])
        scale = yield from _ask_scale(ctx, document, now.reduction)
        set_scale(ctx.session, document, ids, scale)
    finally:
        document.end_group()
    ctx.message(tr("Scale {scale}; the view is locked.", scale=document.scale_name(scale)))


# Maximize


def vpmax(ctx: CommandContext) -> CommandScript:
    """VPMAX: a viewport fills the drawing area, to work in the model through
    it: the one entered, selected, or picked when there are several. Nothing
    of the drawing changes, whatever is zoomed then."""
    document = ctx.document()
    front = document.front_layout
    if front is None:
        raise CommandCancelledError(tr("Only a layout's viewports are maximized."))
    control = _control(ctx, document)
    if control.maximized:
        raise CommandCancelledError(tr("A viewport is maximized already."))
    viewport = document.entered_viewport
    shown = [v.id for v in document.layout_viewports(front) if v.on and not v.perspective]
    if viewport is None:
        chosen = [entity for entity in ctx.session.selection(document) if entity in shown]
        if len(chosen) == 1 or len(shown) == 1:
            viewport = (chosen or shown)[0]
    while viewport is None and shown:
        picked = yield ctx.entity(tr("Select a viewport to maximize"))
        if picked.entity_id in shown:
            viewport = picked.entity_id
    if viewport is None:
        raise CommandCancelledError(tr("This layout has no viewport that shows the model."))
    ctx.session.clear_selection(document)
    ctx.session.enter_viewport(document, viewport)
    control.maximize()


def vpmin(ctx: CommandContext) -> CommandScript:
    """VPMIN: back to the sheet, the viewport as it was."""
    document = ctx.document()
    control = _control(ctx, document)
    if not control.maximized:
        raise CommandCancelledError(tr("No viewport is maximized."))
    ctx.session.enter_viewport(document, None)
    ctx.message(tr("Viewport restored, with its scale and its center."))
    return
    yield


def _control(ctx: CommandContext, document: CadDocument) -> ViewControl:
    control = None if ctx.ui is None else ctx.ui.view(document)
    if control is None:
        raise CommandCancelledError(tr("There is no view to change."))
    return control


VIEWPORT_COMMANDS = (
    Command("MVIEW", mview, ("MV",)),
    Command("VPSCALE", vpscale),
    Command("VPMAX", vpmax),
    Command("VPMIN", vpmin),
)

__all__ = ["VIEWPORT_COMMANDS", "settle_unit"]
