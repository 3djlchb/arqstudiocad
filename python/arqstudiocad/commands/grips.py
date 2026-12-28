"""Multifunction grips (ADR 0016 D7).

Selected entities show grips (:func:`shown_grips`) while no command runs.
Clicking one makes it hot and starts a grip edit (:func:`grip_edit`), which
asks on the command line, as AutoCAD: its first mode is Stretch, and Enter
or Space cycles Stretch → Move → Rotate → Scale → Mirror around the hot
grip. Base point picks another base, Copy makes each pick a copy (Enter
then ends), Undo takes back the last copy, eXit ends. Rotate and Scale
also offer Reference, as AutoCAD: a reference angle or length, typed or
shown by two points, after which each answer is the new angle or length,
the objects turned by the difference or grown by the ratio, until the mode
changes. Stretch moves a
line's end, changes a circle's radius by a quadrant, reshapes an arc by an
end (through its midpoint and other end), sets an ellipse's semi-axis by
the end of its axis and slides an elliptical arc's end along it (ADR 0041),
moves an entity by its midpoint, center or insertion point, moves one
polyline vertex at a time, and a spline's fit point (the spline fitted
again) or control vertex (ADR 0043 D4), and a dimension's extension line
origin, dimension line or text (ADR 0059 D5), the dimension shown as the
grip would leave it, and a table's columns' ends, rows' ends or corner (ADR
0069 D5), which change its sizes, and a layout's viewport's corners (ADR 0072
D4), whose scale stays. Move,
Rotate, Scale and Mirror apply to every selected entity that can be transformed.
An annotative text or block (ADR 0073 D6) is stretched and moved at the scale it
is seen at and stays where it was at its others; so are the line and the text of
a dimension. Turned, scaled, mirrored or copied, it is so at all of them.
A grip edit is one
undo step and keeps the selection.
"""

import math
from typing import Any

from arqstudiocad.commands import (
    Command,
    CommandContext,
    CommandScript,
    Option,
    Prompt,
)
from arqstudiocad.commands.modify import reference_angle, reference_length
from arqstudiocad.core import (
    CadArc,
    CadChangeSet,
    CadCircle,
    CadDocument,
    CadEllipse,
    CadError,
    CadGrip,
    CadLine,
    InvalidGeometryError,
)
from arqstudiocad.events import Drag
from arqstudiocad.i18n import tr
from arqstudiocad.points import Point
from arqstudiocad.session import Session

#: AutoCAD's GRIPOBJLIMIT: with more entities selected, no grips are shown.
GRIP_LIMIT = 100

#: The modes Enter cycles through, in AutoCAD's order.
MODES = ("STRETCH", "MOVE", "ROTATE", "SCALE", "MIRROR")

#: Grips that move their entity when stretched.
MOVING = {"MID", "CEN", "INS", "VTX"}

#: Grips that move one point of their entity: a polyline's vertex, a
#: spline's fit point or control vertex, a dimension's point, a table's edge,
#: a viewport's corner.
POINTS = {"VTX", "FIT", "CV", "DIM", "TBL", "VP"}


def shown_grips(session: Session, document: CadDocument) -> list[CadGrip]:
    """The grips of the selection: none past :data:`GRIP_LIMIT` entities,
    and none of entities on locked layers, which cannot be edited."""
    selected = session.selection(document)
    if len(selected) > GRIP_LIMIT:
        return []
    return document.grips(_unlocked(document, selected))


def grip_edit(grip: CadGrip) -> Command:
    """The grip edit a click on ``grip`` starts."""
    return Command("GRIP", lambda ctx: _edit(ctx, grip), repeat=False)


def _edit(ctx: CommandContext, grip: CadGrip) -> CommandScript:
    document = ctx.document()
    selected = _unlocked(document, ctx.session.selection(document))
    movable = tuple(e.id for e in document.get_entities(selected) if e.is_transformable)
    base = grip.point
    mode = 0
    copy = False
    copies: list[list[int]] = []
    # Rotate's reference angle or Scale's reference length, once given.
    reference: float | None = None
    document.begin_group("GRIP")
    try:
        while True:
            answer = yield _ask(ctx, MODES[mode], grip, base, movable, reference)
            if answer is None:
                if copy:
                    return  # Enter ends a run of copies
                mode = (mode + 1) % len(MODES)
                reference = None
                continue
            if answer == "R":
                if MODES[mode] == "ROTATE":
                    reference = yield from reference_angle(ctx)
                else:
                    reference = yield from reference_length(ctx)
                continue
            if reference is not None:
                # The new angle or length: the turn or the factor from it.
                answer = answer - reference if MODES[mode] == "ROTATE" else answer / reference
            if answer == "X":
                return
            if answer == "B":
                base = yield ctx.point(tr("Specify base point"))
                continue
            if answer == "C":
                copy = True
                continue
            if answer == "U":
                if copies:
                    ctx.session.report(document, document.delete_entities(copies.pop()))
                else:
                    ctx.message(tr("Nothing to undo."))
                continue
            made = _apply(ctx, document, MODES[mode], grip, base, movable, answer, copy)
            if made is None:
                continue  # refused: asked again
            if not copy:
                return
            copies.append(made)
    finally:
        document.end_group()


def _ask(
    ctx: CommandContext,
    mode: str,
    grip: CadGrip,
    base: Point,
    movable: tuple[int, ...],
    reference: float | None = None,
) -> Prompt:
    options = [
        Option("B", tr("Base point")),
        Option("C", tr("Copy")),
        Option("U", tr("Undo")),
        Option("X", tr("Exit")),
    ]
    if mode in ("ROTATE", "SCALE"):
        # AutoCAD's order: Base point/Copy/Undo/Reference/eXit.
        options.insert(3, Option("R", tr("Reference")))
    if mode == "STRETCH":
        # The generic drag overlay translates whole entities. A vertex grip
        # edits one point, so do not show a misleading whole-polyline preview.
        drag = Drag("move", (grip.entity_id,)) if grip.kind in MOVING - POINTS else None
        if grip.kind == "DIM" and grip.vertex_index is not None:
            # A dimension is drawn again as the grip leaves it.
            where = (grip.vertex_index, grip.point)
            drag = Drag("dimension_grip", (grip.entity_id,), grip=where)
        if grip.kind == "TBL" and grip.vertex_index is not None:
            where = (grip.vertex_index, grip.point)
            drag = Drag("table_grip", (grip.entity_id,), grip=where)
        if grip.kind == "VP" and grip.vertex_index is not None:
            where = (grip.vertex_index, grip.point)
            drag = Drag("viewport_grip", (grip.entity_id,), grip=where)
        message = tr("** STRETCH ** Specify stretch point")
        return ctx.point(message, base=base, options=options, optional=True, drag=drag)
    if mode == "MOVE":
        message = tr("** MOVE ** Specify move point")
        return ctx.point(message, base, options, optional=True, drag=Drag("move", movable))
    if mode == "ROTATE":
        message = (
            tr("** ROTATE ** Specify rotation angle")
            if reference is None
            else tr("** ROTATE ** Specify new angle")
        )
        if reference is None:
            # A rotation amount, measured from ANGBASE (ADR 0053 D5).
            angle_base = ctx.document().units.angle_base
            drag = Drag("rotate", movable, reference=angle_base)
            return ctx.angle(message, base, drag=drag, options=options, optional=True, amount=True)
        drag = Drag("rotate", movable, reference=reference)
        return ctx.angle(message, base, drag=drag, options=options, optional=True)
    if mode == "SCALE":
        message = (
            tr("** SCALE ** Specify scale factor")
            if reference is None
            else tr("** SCALE ** Specify new length")
        )
        drag = Drag("scale", movable, reference=reference)
        return ctx.distance(message, base, options, drag=drag, optional=True)
    message = tr("** MIRROR ** Specify second point")
    return ctx.point(message, base, options, optional=True, drag=Drag("mirror", movable))


def _apply(
    ctx: CommandContext,
    document: CadDocument,
    mode: str,
    grip: CadGrip,
    base: Point,
    movable: tuple[int, ...],
    answer: Any,
    copy: bool,
) -> list[int] | None:
    """Does one edit; returns the copies made (none without Copy), or None
    if it was refused and nothing changed. The grip edit's group makes all
    of it one undo step, so each operation reports its own changes."""
    if mode == "STRETCH":
        target = (grip.point[0] + answer[0] - base[0], grip.point[1] + answer[1] - base[1])
        return _stretch(ctx, document, grip, target, copy)
    if mode == "MIRROR" and answer == base:
        ctx.message(tr("The two points must differ."))
        return None
    if not movable:
        ctx.message(tr("The selected objects cannot be transformed yet."))
        return None
    ids = list(movable)
    if copy:
        ids, changes = document.copy_entities(ids, (0.0, 0.0))
        ctx.session.report(document, changes)
    if mode == "MOVE":
        changes = _moved(document, ids, (answer[0] - base[0], answer[1] - base[1]), copy)
    elif mode == "ROTATE":
        changes = document.rotate_entities(ids, base, answer)
    elif mode == "SCALE":
        changes = document.scale_entities(ids, base, answer)
    else:
        changes = document.mirror_entities(ids, base, answer)
    ctx.session.report(document, changes)
    return ids if copy else []


def _moved(document: CadDocument, ids: list[int], offset: Point, copy: bool) -> CadChangeSet:
    """Moves them where they are seen: an annotation at that scale alone (ADR
    0073 D6), but a copy, which is new, at all of its scales."""
    if copy:
        return document.move_entities(ids, offset)
    return document.annotations.move_where_seen(ids, offset)


def _stretch(
    ctx: CommandContext, document: CadDocument, grip: CadGrip, target: Point, copy: bool
) -> list[int] | None:
    entity_id = grip.entity_id
    if grip.kind == "DIM":
        return _stretch_dimension(ctx, document, grip, target, copy)
    if grip.kind == "TBL":
        return _stretch_table(ctx, document, grip, target, copy)
    if grip.kind == "VP":
        return _stretch_viewport(ctx, document, grip, target, copy)
    shape = None
    if grip.kind in ("FIT", "CV"):
        # Checked first: a refusal within the grip edit's group undoes it.
        assert grip.vertex_index is not None
        try:
            document.spline_with_point(entity_id, grip.vertex_index, target)
        except InvalidGeometryError:
            ctx.message(tr("The object cannot take that shape."))
            return None
    if grip.kind not in MOVING | POINTS:
        geometry = document.get_entity(entity_id).geometry
        # An arc keeps its midpoint, as the core puts it.
        mid = next((g.point for g in document.grips([entity_id]) if g.kind == "MID"), target)
        try:
            shape = _reshaped(geometry, grip, target, mid)
        except InvalidGeometryError:
            ctx.message(tr("The object cannot take that shape."))
            return None
    if copy:
        (entity_id,), changes = document.copy_entities([entity_id], (0.0, 0.0))
        ctx.session.report(document, changes)
    if grip.kind == "VTX":
        assert grip.vertex_index is not None
        changes = document.set_polyline_vertex(entity_id, grip.vertex_index, target)
    elif grip.kind in ("FIT", "CV"):
        assert grip.vertex_index is not None
        changes = document.set_spline_point(entity_id, grip.vertex_index, target)
    elif shape is None:
        offset = (target[0] - grip.point[0], target[1] - grip.point[1])
        changes = _moved(document, [entity_id], offset, copy)
    else:
        changes = document.set_entity_geometry(entity_id, shape)
    ctx.session.report(document, changes)
    return [entity_id] if copy else []


def _stretch_dimension(
    ctx: CommandContext, document: CadDocument, grip: CadGrip, target: Point, copy: bool
) -> list[int] | None:
    """A dimension's point moved by its grip (ADR 0059 D5); with Copy, a
    copy's. A shape that measures nothing is refused."""
    assert grip.vertex_index is not None
    entity_id = grip.entity_id
    try:
        # Checked first: a refusal within the grip edit's group undoes it.
        document.check_dimension_grip(entity_id, grip.vertex_index, target)
    except InvalidGeometryError:
        ctx.message(tr("The object cannot take that shape."))
        return None
    if copy:
        (entity_id,), changes = document.copy_entities([entity_id], (0.0, 0.0))
        ctx.session.report(document, changes)
    changes = document.set_dimension_grip(entity_id, grip.vertex_index, target)
    ctx.session.report(document, changes)
    return [entity_id] if copy else []


def _stretch_table(
    ctx: CommandContext, document: CadDocument, grip: CadGrip, target: Point, copy: bool
) -> list[int] | None:
    """A table's column, row or corner taken by its grip (ADR 0069 D5); with
    Copy, a copy's. A column or a row with no size is refused."""
    assert grip.vertex_index is not None
    entity_id = grip.entity_id
    try:
        # Checked first: a refusal within the grip edit's group undoes it.
        document.check_table_grip(entity_id, grip.vertex_index, target)
    except CadError:
        ctx.message(tr("The object cannot take that shape."))
        return None
    if copy:
        (entity_id,), changes = document.copy_entities([entity_id], (0.0, 0.0))
        ctx.session.report(document, changes)
    changes = document.set_table_grip(entity_id, grip.vertex_index, target)
    ctx.session.report(document, changes)
    return [entity_id] if copy else []


def _stretch_viewport(
    ctx: CommandContext, document: CadDocument, grip: CadGrip, target: Point, copy: bool
) -> list[int] | None:
    """A viewport's corner taken by its grip (ADR 0072 D4), or a copy's: what
    it shows stays where it was, at its scale."""
    assert grip.vertex_index is not None
    entity_id = grip.entity_id
    try:
        # Checked first: a refusal within the grip edit's group undoes it.
        frame = document.viewport_with_corner(entity_id, grip.vertex_index, target)
    except CadError:
        ctx.message(tr("The object cannot take that shape."))
        return None
    if copy:
        (entity_id,), changes = document.copy_entities([entity_id], (0.0, 0.0))
        ctx.session.report(document, changes)
    ctx.session.report(document, document.change_viewports([entity_id], frame=frame))
    ctx.message(tr("Viewport stretched; its scale does not change."))
    return [entity_id] if copy else []


def _reshaped(
    geometry: Any, grip: CadGrip, target: Point, mid: Point
) -> CadLine | CadCircle | CadArc | CadEllipse:
    """A line's end, a circle's quadrant or an arc's end moved to
    ``target``; an arc goes on through its midpoint ``mid``. An ellipse's
    axis end sets that semi-axis to the distance from its center; an
    elliptical arc's end slides along the ellipse toward ``target``."""
    if isinstance(geometry, CadEllipse):
        if grip.kind == "END":
            first = geometry.points()[0]
            return geometry.with_end_at(_same(first, grip.point), target)
        cx, cy = geometry.center
        mx, my = geometry.major_axis
        on_major = _same(grip.point, (cx + mx, cy + my)) or _same(grip.point, (cx - mx, cy - my))
        return geometry.with_semi_axis(on_major, math.dist(geometry.center, target))
    if isinstance(geometry, CadLine):
        start_moves = _same(geometry.start, grip.point)
        other = geometry.end if start_moves else geometry.start
        return CadLine(target, other) if start_moves else CadLine(other, target)
    if isinstance(geometry, CadCircle):
        return CadCircle(geometry.center, math.dist(geometry.center, target))
    assert isinstance(geometry, CadArc)
    if _same(geometry.start_point, grip.point):
        return CadArc.through(target, mid, geometry.end_point)
    return CadArc.through(geometry.start_point, mid, target)


def _same(a: Point, b: Point) -> bool:
    return math.dist(a, b) <= 1e-9 * (1.0 + abs(a[0]) + abs(a[1]))


def _unlocked(document: CadDocument, ids: tuple[int, ...]) -> tuple[int, ...]:
    locked = {layer.name for layer in document.get_layers(count_objects=False) if layer.is_locked}
    return tuple(e.id for e in document.get_entities(ids) if e.layer not in locked)
