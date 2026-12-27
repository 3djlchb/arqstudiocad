"""DIMLINEAR and DIMALIGNED, following AutoCAD's (ADR 0059, delivery 3a):
two extension line origins, picked or taken from a line or an arc, then
where the dimension line goes, the dimension following the cursor; its
text, the text's angle and, for DIMLINEAR, the line's direction changed
on the way. DIMRADIUS and DIMDIAMETER (delivery 5b): an arc or a circle,
then where the text goes; DIMCENTER marks an arc's or a circle's center.
DIMANGULAR (delivery 6b): an arc, a circle, two lines or three points,
then where its arc goes, the sector the cursor is in measured unless the
Quadrant option fixed it. DIMBASELINE and DIMCONTINUE (delivery 7): more
dimensions from the last linear, aligned or angular one made, or one
selected, each from the same first point further out, or on from the
last one's second point. The dimension, its block and its text are the core's."""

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
    EntityNotFoundError,
    InvalidGeometryError,
    InvalidOperationError,
)
from arqstudiocad.dimensions import (
    AngularShape,
    ChainShape,
    DimensionShape,
    RadialShape,
    rotation,
)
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
        made, changes = document.add_dimension(
            first, second, at, aligned, turned, text, angle, snaps=snaps, picked=picked
        )
    except (InvalidGeometryError, InvalidOperationError) as error:
        message = tr("That dimension cannot be made: {error}", error=error)
        raise CommandCancelledError(message) from error
    ctx.session.report(document, changes)
    _remember_made(ctx, document, made)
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


type Anchor = tuple[str, int | None] | None
#: The object snaps a dimension follows (ADR 0059 D4).
FOLLOWED_SNAPS = ("END", "MID", "CEN", "INT", "APP")


def dimangular(ctx: CommandContext) -> CommandScript:
    """The angle of an arc, of two points on a circle, between two lines,
    or at a vertex between two points, as AutoCAD's DIMANGULAR; associative
    to what was picked (ADR 0059 delivery 6b)."""
    document = ctx.document()
    if not _in_plan(ctx, document, "DIMANGULAR"):
        return
    shape, anchors = yield from _angle_measured(ctx, document)
    options = [Option("T", tr("Text")), Option("A", tr("Angle")), Option("Q", tr("Quadrant"))]
    while True:
        answer = yield ctx.point(
            tr("Specify dimension arc line location"),
            options=options,
            drag=Drag("angular_dimension", band=False, angular=shape),
        )
        if isinstance(answer, tuple):
            break
        if answer == "T":
            text = yield ctx.ask(tr("Enter dimension text"), optional=True)
            shape = replace(shape, text=text or None)
        elif answer == "A":
            angle = yield ctx.angle(tr("Specify angle of dimension text"), base=None)
            shape = replace(shape, text_angle=_angle(angle))
        elif answer == "Q":
            quadrant = yield ctx.point(
                tr("Specify quadrant"),
                drag=Drag("angular_dimension", band=False, angular=shape),
            )
            assert isinstance(quadrant, tuple)
            shape = replace(shape, quadrant=quadrant)
    at: Point = answer
    arguments = (shape.points, at, shape.lines, shape.quadrant, shape.text, shape.text_angle)
    try:
        measured = document.angular_dimension_text(*arguments)
        made, changes = document.add_angular_dimension(*arguments, anchors=anchors)
    except (InvalidGeometryError, InvalidOperationError) as error:
        message = tr("That dimension cannot be made: {error}", error=error)
        raise CommandCancelledError(message) from error
    ctx.session.report(document, changes)
    _remember_made(ctx, document, made)
    if measured is not None:
        ctx.message(tr("Dimension text = {text}", text=measured))


def _angle_measured(
    ctx: CommandContext, document: CadDocument
) -> Generator[Prompt | Background, Any, tuple[AngularShape, list[Anchor]]]:
    """What DIMANGULAR measures, as AutoCAD asks it, and what each of its
    points was picked by: an arc (its center and ends), a circle (its
    center, the point picked on it and a second point), two lines, or,
    with Enter, a vertex and two points."""
    while True:
        picked = yield ctx.entity(
            tr("Select arc, circle, line, or <specify vertex>"), optional=True
        )
        if picked is None:
            return (yield from _three_points(ctx))
        assert isinstance(picked, Picked)
        entity = picked.entity_id
        geometry = document.get_entity(entity).geometry
        if isinstance(geometry, CadArc):
            points = (geometry.center, geometry.start_point, geometry.end_point)
            return AngularShape(points), [("CEN", entity), ("END", entity), ("END", entity)]
        if isinstance(geometry, CadCircle):
            second = yield ctx.point(tr("Specify second angle endpoint"), base=geometry.center)
            assert isinstance(second, tuple)
            points = (geometry.center, _on_circle(geometry, picked.point), second)
            # The second point follows what it was picked by, or the circle
            # when it is on it; elsewhere it is free (ProgeCAD's way).
            at = _snapped(ctx)
            if at is None or at[0] not in FOLLOWED_SNAPS:
                at = ("NEA", entity)
            return AngularShape(points), [("CEN", entity), ("NEA", entity), at]
        if isinstance(geometry, CadLine):
            other = yield from _second_line(ctx, document, entity)
            line = document.get_entity(other).geometry
            assert isinstance(line, CadLine)
            ends: list[Anchor] = [("END", entity), ("END", entity), ("END", other), ("END", other)]
            shape = AngularShape((geometry.start, geometry.end, line.start, line.end), lines=True)
            return shape, ends
        ctx.message(tr("Select an arc, a circle or a line."))


def _on_circle(circle: CadCircle, point: Point) -> Point:
    """The point of ``circle`` nearest ``point``, which was picked by it."""
    (x, y), away = circle.center, math.dist(circle.center, point)
    if away == 0.0:
        return point
    scale = circle.radius / away
    return (x + (point[0] - x) * scale, y + (point[1] - y) * scale)


def _second_line(
    ctx: CommandContext, document: CadDocument, first: int
) -> Generator[Prompt | Background, Any, int]:
    """The second line of a two-line angle, not parallel to the first."""
    while True:
        picked = yield ctx.entity(tr("Select second line"))
        assert isinstance(picked, Picked)
        if picked.entity_id != first and isinstance(
            document.get_entity(picked.entity_id).geometry, CadLine
        ):
            return picked.entity_id
        ctx.message(tr("Select another line."))


def _three_points(
    ctx: CommandContext,
) -> Generator[Prompt | Background, Any, tuple[AngularShape, list[Anchor]]]:
    """A vertex and a point on each side, each by its object snap."""
    vertex = yield ctx.point(tr("Specify angle vertex"))
    assert isinstance(vertex, tuple)
    anchors = [_snapped(ctx)]
    first = yield ctx.point(tr("Specify first angle endpoint"), base=vertex)
    assert isinstance(first, tuple)
    anchors.append(_snapped(ctx))
    second = yield ctx.point(tr("Specify second angle endpoint"), base=vertex)
    assert isinstance(second, tuple)
    anchors.append(_snapped(ctx))
    return AngularShape((vertex, first, second)), anchors


def _snapped(ctx: CommandContext) -> Anchor:
    """The object snap the last point was picked with, for it to follow."""
    return None if ctx.snapped is None else (ctx.snapped, None)


#: The last linear, aligned or angular dimension made in each drawing this
#: session, by the drawing's id: what DIMBASELINE and DIMCONTINUE start
#: from, as AutoCAD's.
LAST_DIMENSION = "DIM_LAST_CHAINABLE"
#: The kinds a baseline or continued dimension comes from (delivery 7).
CHAINED_KINDS = (
    "DIMENSION_LINEAR",
    "DIMENSION_ALIGNED",
    "DIMENSION_ANGULAR_2LINE",
    "DIMENSION_ANGULAR_3POINT",
)


def _remember_made(ctx: CommandContext, document: CadDocument, made: list[int]) -> None:
    """Remembers ``made``, one dimension, as the drawing's last."""
    if len(made) == 1:
        ctx.remembered.setdefault(LAST_DIMENSION, {})[document.id] = made[0]


def _chainable(document: CadDocument, entity_id: int) -> bool:
    try:
        return document.get_entity(entity_id).kind in CHAINED_KINDS
    except EntityNotFoundError:
        return False  # erased since


def dimbaseline(ctx: CommandContext) -> CommandScript:
    """Dimensions from the same first point, each DIMDLI further out."""
    yield from _chained(ctx, continued=False)


def dimcontinue(ctx: CommandContext) -> CommandScript:
    """Dimensions on from the last one's second point, on its line."""
    yield from _chained(ctx, continued=True)


def _chained(ctx: CommandContext, continued: bool) -> CommandScript:
    """DIMBASELINE's and DIMCONTINUE's loop, as AutoCAD's: a point picked
    makes the next dimension from the base, which it then becomes; Select
    picks another base, Undo takes back the last one made; Enter at the
    selection ends it."""
    document = ctx.document()
    if not _in_plan(ctx, document, "DIMCONTINUE" if continued else "DIMBASELINE"):
        return
    last = ctx.remembered.get(LAST_DIMENSION, {}).get(document.id)
    # The base and its shared point: baseline from its first, continued
    # from its second.
    base: tuple[int, int] | None = None
    if last is not None and _chainable(document, last):
        base = (last, 1 if continued else 0)
    made: list[tuple[int, int]] = []  # the bases before each made, for Undo
    options = [Option("U", tr("Undo")), Option("S", tr("Select"))]
    while True:
        if base is None:
            base = yield from _base_dimension(ctx, document, continued)
            if base is None:
                return
        answer = yield ctx.point(
            tr("Specify a second extension line origin"),
            options=options,
            default="S",
            drag=Drag(
                "chained_dimension", band=False, chain=ChainShape(base[0], base[1], continued)
            ),
        )
        if answer == "S":
            base = None
            continue
        if answer == "U":
            if not made:
                ctx.message(tr("Nothing to undo."))
                continue
            ctx.session.edit(document, lambda d: d.undo())
            base = made.pop()
            continue
        assert isinstance(answer, tuple)
        snap = ctx.snapped
        try:
            measured = document.chained_dimension_text(base[0], answer, continued, base[1])
            ids, changes = document.add_chained_dimension(
                base[0], answer, continued, base[1], snap=snap
            )
        except (InvalidGeometryError, InvalidOperationError) as error:
            ctx.message(tr("That dimension cannot be made: {error}", error=error))
            continue
        ctx.session.report(document, changes)
        if measured is not None:
            ctx.message(tr("Dimension text = {text}", text=measured))
        if len(ids) != 1:
            return  # DIMASSOC 0: its parts, nothing to go on from
        made.append(base)
        _remember_made(ctx, document, ids)
        # Its first point is the shared one: a baseline goes on from it, a
        # continued one from its second.
        base = (ids[0], 1 if continued else 0)


def _base_dimension(
    ctx: CommandContext, document: CadDocument, continued: bool
) -> Generator[Prompt | Background, Any, tuple[int, int] | None]:
    """The dimension picked to go on from, and its extension line nearer
    the pick; None for Enter."""
    message = tr("Select continued dimension") if continued else tr("Select base dimension")
    while True:
        picked = yield ctx.entity(message, optional=True)
        if picked is None:
            return None
        assert isinstance(picked, Picked)
        if not _chainable(document, picked.entity_id):
            ctx.message(tr("Select a linear, aligned or angular dimension."))
            continue
        return picked.entity_id, document.chained_dimension_from(picked.entity_id, picked.point)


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
DIMANGULAR_COMMAND = Command("DIMANGULAR", dimangular, ("DAN",))
DIMBASELINE_COMMAND = Command("DIMBASELINE", dimbaseline, ("DBA",))
DIMCONTINUE_COMMAND = Command("DIMCONTINUE", dimcontinue, ("DCO",))
