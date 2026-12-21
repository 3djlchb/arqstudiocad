"""DIMLINEAR and DIMALIGNED, following AutoCAD's (ADR 0059, delivery 3a):
two extension line origins, picked or taken from a line or an arc, then
where the dimension line goes, the dimension following the cursor; its
text, the text's angle and, for DIMLINEAR, the line's direction changed
on the way. DIMRADIUS and DIMDIAMETER (delivery 5b): an arc or a circle,
then where the text goes; DIMCENTER marks an arc's or a circle's center.
The dimension, its block and its text are the core's."""

import math
from collections.abc import Generator
from dataclasses import replace
from typing import Any

from arqstudiocad.commands import (
    Background,
    Command,
    CommandCancelledError,
    CommandContext,
    CommandScript,
    Option,
    Picked,
    Prompt,
)
from arqstudiocad.core import (
    CadArc,
    CadCircle,
    CadDocument,
    CadLine,
    InvalidGeometryError,
    InvalidOperationError,
)
from arqstudiocad.dimensions import DimensionShape, RadialShape, rotation
from arqstudiocad.events import Drag
from arqstudiocad.i18n import tr

type Point = tuple[float, float]


def dimlinear(ctx: CommandContext) -> CommandScript:
    """A horizontal, vertical or rotated dimension."""
    yield from _dimension(ctx, aligned=False)


def dimaligned(ctx: CommandContext) -> CommandScript:
    """A dimension parallel to the two points it measures."""
    yield from _dimension(ctx, aligned=True)


def _dimension(ctx: CommandContext, aligned: bool) -> CommandScript:
    document = ctx.document()
    if not _in_plan(ctx, document, "DIMALIGNED" if aligned else "DIMLINEAR"):
        return
    first = yield ctx.point(
        tr("Specify first extension line origin or <select object>"), optional=True
    )
    # The object snap each origin was picked on, and the object picked:
    # what an associative dimension follows (ADR 0059 D4).
    snaps: tuple[str | None, str | None]
    picked: int | None = None
    if first is None:
        first, second, picked = yield from _object_ends(ctx, document)
        snaps = ("END", "END")
    else:
        assert isinstance(first, tuple)
        first_snap = ctx.snapped
        second = yield ctx.point(tr("Specify second extension line origin"), base=first)
        assert isinstance(second, tuple)
        snaps = (first_snap, ctx.snapped)
    if math.dist(first, second) <= 0.0:
        raise CommandCancelledError(tr("The two points must differ."))
    shape = DimensionShape(first, second, aligned=aligned)
    options = [Option("T", tr("Text")), Option("A", tr("Angle"))]
    if not aligned:
        options += [
            Option("H", tr("Horizontal")),
            Option("V", tr("Vertical")),
            Option("R", tr("Rotated")),
        ]
    while True:
        answer = yield ctx.point(
            tr("Specify dimension line location"),
            options=options,
            drag=Drag("dimension", band=False, dimension=shape),
        )
        if isinstance(answer, tuple):
            break
        if answer == "T":
            text = yield ctx.ask(tr("Enter dimension text"), optional=True)
            shape = replace(shape, text=text or None)
        elif answer == "A":
            angle = yield ctx.angle(tr("Specify angle of dimension text"), base=None)
            shape = replace(shape, text_angle=_angle(angle))
        elif answer == "H":
            shape = replace(shape, rotation=0.0)
        elif answer == "V":
            shape = replace(shape, rotation=math.pi / 2.0)
        elif answer == "R":
            angle = yield ctx.angle(tr("Specify angle of dimension line"), base=None, default=0.0)
            shape = replace(shape, rotation=_angle(angle))
    at: Point = answer
    turned = rotation(shape, at)
    text, angle = shape.text, shape.text_angle
    try:
        measured = document.dimension_text(first, second, at, aligned, turned, text, angle)
        _, changes = document.add_dimension(
            first, second, at, aligned, turned, text, angle, snaps=snaps, picked=picked
        )
    except (InvalidGeometryError, InvalidOperationError) as error:
        message = tr("That dimension cannot be made: {error}", error=error)
        raise CommandCancelledError(message) from error
    ctx.session.report(document, changes)
    if measured is not None:
        ctx.message(tr("Dimension text = {text}", text=measured))


def _angle(answer: object) -> float:
    """An angle prompt's answer: radians. A point picked with no base
    comes as ``(x, y)``: its direction from the origin, as AutoCAD reads
    a point typed there."""
    if isinstance(answer, tuple):
        return math.atan2(answer[1], answer[0])
    assert isinstance(answer, float)
    return answer


def _object_ends(
    ctx: CommandContext, document: CadDocument
) -> Generator[Prompt | Background, Any, tuple[Point, Point, int]]:
    """The two ends of a line or an arc picked (DIMLINEAR's <select
    object>), and the object."""
    while True:
        picked = yield ctx.entity(tr("Select object to dimension"))
        assert isinstance(picked, Picked)
        geometry = document.get_entity(picked.entity_id).geometry
        if isinstance(geometry, CadLine):
            return geometry.start, geometry.end, picked.entity_id
        if isinstance(geometry, CadArc):
            return geometry.start_point, geometry.end_point, picked.entity_id
        ctx.message(tr("Select a line or an arc."))


def dimradius(ctx: CommandContext) -> CommandScript:
    """The radius of an arc or a circle."""
    yield from _radial(ctx, diameter=False)


def dimdiameter(ctx: CommandContext) -> CommandScript:
    """The diameter of an arc or a circle."""
    yield from _radial(ctx, diameter=True)


def _radial(ctx: CommandContext, diameter: bool) -> CommandScript:
    document = ctx.document()
    name = "DIMDIAMETER" if diameter else "DIMRADIUS"
    if not _in_plan(ctx, document, name):
        return
    picked, (center, radius) = yield from _arc_or_circle(ctx, document)
    shape = RadialShape(center, radius, diameter=diameter)
    # As AutoCAD's, the measurement is said before the text is placed.
    measured = _radial_text(document, shape, (center[0] + 2.0 * radius, center[1]))
    if measured is not None:
        ctx.message(tr("Dimension text = {text}", text=measured))
    options = [Option("T", tr("Text")), Option("A", tr("Angle"))]
    while True:
        answer = yield ctx.point(
            tr("Specify dimension line location"),
            options=options,
            drag=Drag("radial_dimension", band=False, radial=shape),
        )
        if isinstance(answer, tuple):
            break
        if answer == "T":
            text = yield ctx.ask(tr("Enter dimension text"), optional=True)
            shape = replace(shape, text=text or None)
        elif answer == "A":
            angle = yield ctx.angle(tr("Specify angle of dimension text"), base=None)
            shape = replace(shape, text_angle=_angle(angle))
    try:
        _, changes = document.add_radial_dimension(
            center,
            radius,
            answer,
            diameter=diameter,
            text=shape.text,
            text_angle=shape.text_angle,
            of=picked,
        )
    except (InvalidGeometryError, InvalidOperationError) as error:
        message = tr("That dimension cannot be made: {error}", error=error)
        raise CommandCancelledError(message) from error
    ctx.session.report(document, changes)


def _radial_text(document: CadDocument, shape: RadialShape, at: Point) -> str | None:
    """The text ``shape`` would show with its text at ``at``."""
    try:
        return document.radial_dimension_text(
            shape.center,
            shape.radius,
            at,
            diameter=shape.diameter,
            text=shape.text,
            text_angle=shape.text_angle,
        )
    except (InvalidGeometryError, InvalidOperationError):
        return None


def dimcenter(ctx: CommandContext) -> CommandScript:
    """A center mark on an arc or a circle, as the current dimension
    style's DIMCEN draws it: lines, as AutoCAD's."""
    document = ctx.document()
    if not _in_plan(ctx, document, "DIMCENTER"):
        return
    picked, _ = yield from _arc_or_circle(ctx, document)
    ids, changes = document.add_center_mark(picked)
    ctx.session.report(document, changes)
    if not ids:
        ctx.message(tr("DIMCEN is 0: the current dimension style draws no center mark."))


def _in_plan(ctx: CommandContext, document: CadDocument, name: str) -> bool:
    """Whether the view is the Top one, else says so."""
    view = None if ctx.ui is None else ctx.ui.view(document)
    if view is not None and not view.in_plan:
        ctx.message(tr("Use PLAN to switch to the Top view before using {name}.", name=name))
        return False
    return True


def _arc_or_circle(
    ctx: CommandContext, document: CadDocument
) -> Generator[Prompt | Background, Any, tuple[int, tuple[Point, float]]]:
    """An arc or a circle picked, and its center and radius."""
    while True:
        picked = yield ctx.entity(tr("Select arc or circle"))
        assert isinstance(picked, Picked)
        geometry = document.get_entity(picked.entity_id).geometry
        if isinstance(geometry, CadArc | CadCircle):
            return picked.entity_id, (geometry.center, geometry.radius)
        ctx.message(tr("Select an arc or a circle."))


def dimassoc(ctx: CommandContext) -> CommandScript:
    """DIMASSOC (ADR 0059 D4), as AutoCAD's system variable, kept in the
    drawing: 2 makes dimensions associative, 1 non-associative, 0 exploded.
    One undo step; dimensions already made keep what they are."""
    document = ctx.document()
    while True:
        value = yield ctx.number(
            tr("Enter new value for DIMASSOC"),
            default=document.dimension_associativity,
            zero=True,
        )
        if value in (0, 1, 2):
            break
        ctx.message(tr("DIMASSOC is 0 (exploded), 1 (non-associative) or 2 (associative)."))
    ctx.session.edit(document, lambda doc: doc.set_dimension_associativity(int(value)))


DIMLINEAR_COMMAND = Command("DIMLINEAR", dimlinear, ("DLI",))
DIMALIGNED_COMMAND = Command("DIMALIGNED", dimaligned, ("DAL",))
DIMASSOC_COMMAND = Command("DIMASSOC", dimassoc)
DIMRADIUS_COMMAND = Command("DIMRADIUS", dimradius, ("DRA",))
DIMDIAMETER_COMMAND = Command("DIMDIAMETER", dimdiameter, ("DDI",))
DIMCENTER_COMMAND = Command("DIMCENTER", dimcenter, ("DCE",))
