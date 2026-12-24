"""BOUNDARY, AutoCAD's (Spanish CONTORNO), (ADR 0066 D5): each point picked
inside a closed area gives the loop around it, among the objects of the
boundary set, split where they cross; with island detection, the outlines
inside it too. Enter makes them closed polylines or regions on the current
layer, in one undo step; the objects are kept.

BOUNDARY shows the Boundary Creation dialog, as AutoCAD's (delivery 5b): it
closes to pick the points, and Enter ends the command, or to select a new
boundary set, and opens again. -BOUNDARY, and BOUNDARY without an
interface, ask AutoCAD's questions instead (delivery 5a). Both keep the
options of each drawing until it is closed.
"""

from collections.abc import Generator
from typing import Any

from arqstudiocad.commands import (
    Background,
    BoundaryState,
    Command,
    CommandCancelledError,
    CommandContext,
    CommandScript,
    Option,
    Prompt,
)
from arqstudiocad.commands.modify import select_objects
from arqstudiocad.core import CadBounds2, CadDocument
from arqstudiocad.i18n import tr

Ids = tuple[int, ...]


class Settings:
    """BOUNDARY's options: the objects chosen with New and whether they are
    the boundary set (else what the view shows), island detection and the
    object type."""

    def __init__(self) -> None:
        self.chosen: Ids | None = None
        self.existing = False
        self.islands = True
        self.regions = False


def boundary(ctx: CommandContext) -> CommandScript:
    """BOUNDARY: the Boundary Creation dialog; without an interface,
    -BOUNDARY's prompts."""
    if ctx.ui is None:
        yield from boundary_prompts(ctx)
        return
    document = ctx.document()
    settings = _settings(ctx, document)
    while True:
        state = BoundaryState(
            islands=settings.islands,
            regions=settings.regions,
            existing=settings.existing and settings.chosen is not None,
            has_set=settings.chosen is not None,
        )
        answer = ctx.ui.create_boundary(state)
        if answer is None:
            raise CommandCancelledError()
        action, state = answer
        settings.islands = state.islands
        settings.regions = state.regions
        settings.existing = state.existing and settings.chosen is not None
        if action == "new_set":
            ctx.session.clear_selection(document)
            ids = yield from select_objects(ctx, document)
            if ids:
                settings.chosen = tuple(ids)
                settings.existing = True
            continue
        if action == "pick_points":
            yield from _pick(ctx, document, settings, advanced=False)
        elif action == "select_objects":
            yield from _select(ctx, document, settings)
        return


def boundary_prompts(ctx: CommandContext) -> CommandScript:
    """-BOUNDARY: pick points inside, the Advanced options offered, then
    Enter."""
    document = ctx.document()
    yield from _pick(ctx, document, _settings(ctx, document), advanced=True)


def _pick(
    ctx: CommandContext, document: CadDocument, settings: Settings, advanced: bool
) -> Generator[Prompt | Background, Any, None]:
    """Points picked inside until Enter, then the boundaries made; with
    ``advanced``, -BOUNDARY's Advanced options offered too."""
    points: list[tuple[float, float]] = []
    options = [Option("A", tr("Advanced options"))] if advanced else []
    while True:
        answer = yield ctx.point(tr("Pick internal point"), options=options, optional=True)
        if answer is None:
            break
        if answer == "A":
            yield from _advanced(ctx, document, settings)
            continue
        assert isinstance(answer, tuple)
        ids = _candidates(ctx, document, settings)
        ctx.message(tr("Analyzing the selected data..."))
        if settings.islands:
            ctx.message(tr("Analyzing internal islands..."))
        if document.boundary_loops(answer, list(ids), settings.islands) == 0:
            ctx.message(tr("No closed boundary was found around that point."))
            continue
        points.append(answer)
    made: list[int] = []
    if points:
        ids = _candidates(ctx, document, settings)
        made, changes = document.make_boundaries(
            points, list(ids), settings.islands, settings.regions
        )
        ctx.session.report(document, changes)
    ctx.message(_created(len(made), settings.regions))


def _select(
    ctx: CommandContext, document: CadDocument, settings: Settings
) -> Generator[Prompt | Background, Any, None]:
    """The closed objects selected, each made its own boundary, as HATCH's
    Select objects (maintainer, 2026-12-22); the others are reported."""
    ctx.session.clear_selection(document)
    ids = yield from select_objects(ctx, document)
    made: list[int] = []
    if ids:
        made, rejected, changes = document.make_object_boundaries(list(ids), settings.regions)
        ctx.session.report(document, changes)
        if count := len(rejected):
            if count == 1:
                ctx.message(tr("1 open or unsupported object rejected."))
            else:
                ctx.message(tr("{count} open or unsupported objects rejected.", count=count))
    ctx.message(_created(len(made), settings.regions))


def _created(count: int, regions: bool) -> str:
    """AutoCAD's closing line."""
    if regions:
        if count == 1:
            return tr("BOUNDARY created 1 region")
        return tr("BOUNDARY created {count} regions", count=count)
    if count == 1:
        return tr("BOUNDARY created 1 polyline")
    return tr("BOUNDARY created {count} polylines", count=count)


def _advanced(
    ctx: CommandContext, document: CadDocument, settings: Settings
) -> Generator[Prompt | Background, Any, None]:
    """The Advanced options: Boundary set, Island detection, Object type."""
    option = yield ctx.choose(
        tr("Enter an option"),
        [
            Option("B", tr("Boundary set")),
            Option("I", tr("Island detection")),
            Option("O", tr("Object type")),
        ],
    )
    if option == "B":
        which = yield ctx.choose(
            tr("Specify candidate set for boundary"),
            [Option("N", tr("New")), Option("E", tr("Everything"))],
            default="E",
        )
        if which == "N":
            ids = yield from select_objects(ctx, document)
            if ids:
                settings.chosen = tuple(ids)
            settings.existing = settings.chosen is not None
        else:
            settings.existing = False
    elif option == "I":
        answer = yield ctx.choose(
            tr("Do you want island detection?"),
            [Option("Y", tr("Yes")), Option("N", tr("No"))],
            default="Y" if settings.islands else "N",
        )
        settings.islands = answer == "Y"
    elif option == "O":
        kind = yield ctx.choose(
            tr("Enter type of boundary object"),
            [Option("R", tr("Region")), Option("P", tr("Polyline"))],
            default="R" if settings.regions else "P",
        )
        settings.regions = kind == "R"


def _settings(ctx: CommandContext, document: CadDocument) -> Settings:
    """The options of ``document``, kept between runs."""
    key = f"BOUNDARY_SETTINGS:{document.id}"
    found = ctx.remembered.get(key)
    if not isinstance(found, Settings):
        found = Settings()
        ctx.remembered[key] = found
    return found


def _candidates(ctx: CommandContext, document: CadDocument, settings: Settings) -> Ids:
    """The boundary set: the objects chosen with New, still in the
    drawing, or everything seen in the view (everything when the view is
    not in plan)."""
    if settings.existing and settings.chosen is not None:
        here = {e.id for e in document.get_entities()}
        return tuple(i for i in settings.chosen if i in here)
    return objects_in_view(ctx, document)


def objects_in_view(ctx: CommandContext, document: CadDocument) -> Ids:
    """Everything seen in the view, where a boundary is looked for;
    everything there is when the view is not in plan."""
    view = None if ctx.ui is None else ctx.ui.view(document)
    if view is not None and view.in_plan:
        _, middle, height, width = view.frame()
        corner = (middle[0] - width / 2, middle[1] - height / 2)
        opposite = (middle[0] + width / 2, middle[1] + height / 2)
        return tuple(document.select_window(CadBounds2(corner, opposite), crossing=True))
    bounds = document.get_bounds()
    return () if bounds is None else tuple(document.select_window(bounds, crossing=True))


BOUNDARY_COMMANDS = (
    Command("BOUNDARY", boundary, ("BO",)),
    Command("-BOUNDARY", boundary_prompts, ("-BO",)),
)

__all__ = ["BOUNDARY_COMMANDS", "objects_in_view"]
