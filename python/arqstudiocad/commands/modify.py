"""The editing commands of milestone 02.5 and 02.8 (ADR 0016 D3, D8):
ERASE, MOVE, COPY, ROTATE, SCALE, MIRROR and EXPLODE; OFFSET, in
milestone 02.14 (ADR 0035 D4), which picks one object at a time.

ROTATE and SCALE follow AutoCAD's prompts: after the base point, the angle
or factor, or Copy (the source stays and a copy turns or grows; typed
again, the source itself does) or Reference: an angle or length, typed or
shown by two points, and the new one, typed, shown from the base point or,
with Points, by two points; the objects turn by the difference or grow by
the ratio. Every answer is remembered as the next default, as AutoCAD.

Each works on what is selected when it starts (noun-verb) or asks "Select
objects" (verb-noun), where the viewport selects as usual and ``ALL``,
``L`` (the last entity drawn) and ``P`` (the previous selection) add to it;
Enter ends it. Entities on locked layers are left out with a message, as in
AutoCAD. While a point is asked, the selection follows the cursor moved,
rotated, scaled or mirrored. The core does every transformation, all or
nothing; each command is one undo step and empties the selection when it
ends.
"""

from collections.abc import Callable, Generator
from typing import Any, Literal

from arqstudiocad.commands import (
    Background,
    Command,
    CommandCancelledError,
    CommandContext,
    CommandScript,
    Option,
    Prompt,
)
from arqstudiocad.core import (
    CadArc,
    CadBounds2,
    CadChangeSet,
    CadCircle,
    CadDocument,
    CadEllipse,
    CadError,
    CadLine,
    CadSpline,
    InvalidGeometryError,
    InvalidOperationError,
)
from arqstudiocad.events import Drag
from arqstudiocad.i18n import tr
from arqstudiocad.points import Point

#: The last rotation angle (radians), remembered as AutoCAD remembers it,
#: and Reference's reference and new angles.
ROTATION = "ROTATE_ANGLE"
ROTATION_REFERENCE = "ROTATE_REFERENCE"
ROTATION_NEW = "ROTATE_NEW_ANGLE"
#: The last scale factor, and Reference's reference and new lengths.
SCALE_FACTOR = "SCALE_FACTOR"
SCALE_REFERENCE = "SCALE_REFERENCE"
SCALE_NEW = "SCALE_NEW_LENGTH"
#: OFFSET's distance (None for Through), whether it erases the source, and
#: the layer of what it makes ("S" the source's, "C" the current one),
#: kept for the session as AutoCAD keeps them (OFFSETDIST, OFFSETERASE).
OFFSET_DISTANCE = "OFFSETDIST"
OFFSET_ERASE = "OFFSETERASE"
OFFSET_LAYER = "OFFSET_LAYER"

type Ids = tuple[int, ...]
type Selecting = Generator[Prompt | Background, Any, Ids]


def select_objects(ctx: CommandContext, document: CadDocument, *, edits: bool = True) -> Selecting:
    """The entities to edit: the selection, or what the user selects now.
    Those on locked layers are left out when the command ``edits`` them;
    an inquiry keeps them, as AutoCAD's. Empty if nothing is left."""
    if not ctx.session.selection(document):
        ctx.session.begin_selection_history(document)
        try:
            yield from _select(ctx, document)
        finally:
            ctx.session.end_selection_history(document)
    chosen = ctx.session.selection(document)
    if not edits:
        return chosen
    locked = {layer.name for layer in document.get_layers(count_objects=False) if layer.is_locked}
    on_locked = {e.id for e in document.get_entities(chosen) if e.layer in locked}
    if on_locked:
        ctx.message(locked_message(len(on_locked)))
        ctx.session.deselect(document, on_locked)
    return tuple(i for i in chosen if i not in on_locked)


def _selection_options() -> list[Option]:
    """What every "Select objects" takes typed, besides clicks, windows
    and lassos in the viewport, as AutoCAD's."""
    return [
        Option("W", tr("Window")),
        Option("C", tr("Crossing")),
        Option("WP", tr("Window polygon")),
        Option("CP", tr("Crossing polygon")),
        Option("F", tr("Fence")),
        Option("ALL", tr("All")),
        Option("L", tr("Last")),
        Option("P", tr("Previous")),
        Option("A", tr("Add")),
        Option("R", tr("Remove")),
        Option("U", tr("Undo")),
    ]


def _select(ctx: CommandContext, document: CadDocument) -> Generator[Prompt, Any, None]:
    """Selects until Enter: in the viewport, or by a typed option. Remove
    turns selecting into removing until Add; Undo takes back the last
    operation."""
    remove = False
    while True:
        message = tr("Remove objects") if remove else tr("Select objects")
        answer = yield ctx.select(message, _selection_options(), remove=remove)
        if answer is None:
            return
        if answer in ("A", "R"):
            remove = answer == "R"
            continue
        if answer == "U":
            if not ctx.session.undo_selection(document):
                ctx.message(tr("Nothing to undo."))
            continue
        typed = yield from _typed_selection(ctx, document, answer)
        if typed is None:
            continue
        found, area, polygon = typed
        ctx.message(tr("{count} found", count=len(found)))
        if remove:
            ctx.session.deselect(document, found)
        else:
            ctx.session.select(document, found, crossing=area, polygon=polygon)


type Typed = tuple[Ids, CadBounds2 | None, tuple[Point, ...] | None]


def _typed_selection(
    ctx: CommandContext, document: CadDocument, answer: str
) -> Generator[Prompt, Any, Typed | None]:
    """What a typed option of "Select objects" finds; with a crossing's
    window or polygon, which STRETCH reads. ``None`` if it found nothing
    it could use (a polygon crossing itself, said so)."""
    if answer in ("W", "C"):
        crossing = answer == "C"
        first = yield ctx.point(tr("Specify first corner"))
        second = yield ctx.point(
            tr("Specify opposite corner"),
            base=first,
            drag=Drag("crossing" if crossing else "window", band=False),
        )
        area = CadBounds2(first, second)
        found = tuple(document.select_window(area, crossing=crossing))
        return found, area if crossing else None, None
    if answer in ("WP", "CP", "F"):
        points = yield from _outline(ctx, answer)
        if answer == "F":
            return tuple(document.select_fence(points)), None, None
        try:
            if answer == "WP":
                return tuple(document.select_window_polygon(points)), None, None
            return tuple(document.select_crossing_polygon(points)), None, tuple(points)
        except InvalidGeometryError:
            ctx.message(
                tr("Invalid crossing polygon: use at least three corners without self-crossings.")
                if answer == "CP"
                else tr(
                    "Invalid window polygon: use at least three corners without self-crossings."
                )
            )
            return None
    if answer == "ALL":
        return _all(document), None, None
    if answer == "L":
        return _all(document)[-1:], None, None
    # Previous: what still exists and can be selected.
    selectable = set(_all(document))
    previous = ctx.remembered.get(_previous(document), ())
    return tuple(i for i in previous if i in selectable), None, None


def _outline(ctx: CommandContext, answer: str) -> Generator[Prompt, Any, list[Point]]:
    """The corners of a window polygon (WP), a crossing polygon (CP) or the
    points of a fence (F), until Enter; Undo takes back the last one."""
    fence = answer == "F"
    outline: Literal["window", "crossing", "fence"] = (
        "fence" if fence else "window" if answer == "WP" else "crossing"
    )
    points: list[Point] = [
        (
            yield ctx.point(
                tr("Specify first fence point") if fence else tr("Specify first polygon point")
            )
        )
    ]
    while True:
        point = yield ctx.point(
            tr("Specify next fence point or press Enter to finish")
            if fence
            else tr("Specify next polygon point or press Enter to finish"),
            base=points[-1],
            options=[Option("U", tr("Undo"))],
            optional=True,
            polygon=tuple(points),
            outline=outline,
        )
        if point is None:
            return points
        if point == "U":
            if len(points) > 1:
                points.pop()
            else:
                ctx.message(tr("Nothing to undo."))
        else:
            points.append(point)


def erase(ctx: CommandContext) -> CommandScript:
    document = ctx.document()
    ids = yield from select_objects(ctx, document)
    if ids:
        ctx.session.report(document, document.delete_entities(ids))
        done_selecting(ctx, document, ids)


def explode(ctx: CommandContext) -> CommandScript:
    """Replaces selected block references with their transformed contents;
    those of a block that does not allow exploding are left, said so
    (ADR 0023 D2a). Dimensions become their lines, arrows and text (ADR
    0059 D5), tables their lines and texts (ADR 0069 D1), and hatches the
    lines and points of their patterns; one without any is left, said so
    (ADR 0070 D5)."""
    document = ctx.document()
    ids = yield from select_objects(ctx, document)
    if not ids:
        return
    selected = document.get_entities(ids)
    if any(
        entity.kind not in {"INSERT", "ACAD_TABLE", "HATCH"} and not _is_dimension(entity.kind)
        for entity in selected
    ):
        raise CommandCancelledError(
            tr("Only block references, dimensions, tables and hatches can be exploded.")
        )
    kept: set[str] = set()
    for entity in selected:
        name = dict(entity.details).get("Block name", "")
        info = document.block_info(name) if name else None
        if info is not None and not info.is_explodable:
            kept.add(info.name)
    for name in sorted(kept, key=str.casefold):
        ctx.message(tr("{name} does not allow exploding.", name=name))
    hatches = {entity.id for entity in selected if entity.kind == "HATCH"}
    lined = {
        hatch
        for hatch in document.hatches_among(tuple(hatches))
        if (look := document.hatch_look(hatch)) is not None and look.kind in ("pattern", "lines")
    }
    if count := len(hatches - lined):
        ctx.message(tr("Hatches with no lines to explode, left as they are: {count}.", count=count))
    closed = {name.casefold() for name in kept}
    ids = tuple(
        entity.id
        for entity in selected
        if entity.id not in hatches - lined
        and dict(entity.details).get("Block name", "").casefold() not in closed
    )
    if not ids:
        raise CommandCancelledError()
    try:
        _, changes = document.explode_entities(ids)
    except InvalidOperationError as error:
        if lined:
            raise CommandCancelledError(
                tr("A hatch has no line in its area, or too many to explode.")
            ) from error
        raise CommandCancelledError(tr("This block has nothing to explode.")) from error
    ctx.session.report(document, changes)
    done_selecting(ctx, document, ids)


def move(ctx: CommandContext) -> CommandScript:
    """From a base point to a second point; Enter at the second point
    moves by the base point's coordinates, as AutoCAD."""
    document = ctx.document()
    ids = yield from _transformable(ctx, document)
    if not ids:
        return
    base = yield ctx.point(tr("Specify base point"))
    second = yield ctx.point(
        tr("Specify second point <use first point as displacement>"),
        base=base,
        optional=True,
        drag=Drag("move", ids),
    )
    offset = base if second is None else _offset(base, second)
    ctx.session.report(document, document.move_entities(ids, offset))
    done_selecting(ctx, document, ids)


def copy(ctx: CommandContext) -> CommandScript:
    """Copies from a base point to as many second points as are given,
    until Enter; Undo takes back the last copy. One undo step."""
    document = ctx.document()
    ids = yield from _transformable(ctx, document)
    if not ids:
        return
    base = yield ctx.point(tr("Specify base point"))
    copies: list[list[int]] = []
    document.begin_group("COPY")
    try:
        while True:
            answer = yield ctx.point(
                tr("Specify second point"),
                base=base,
                options=[Option("U", tr("Undo"))],
                optional=True,
                drag=Drag("move", ids),
            )
            if answer is None:
                break
            if answer == "U":
                if copies:
                    ctx.session.report(document, document.delete_entities(copies.pop()))
                else:
                    ctx.message(tr("Nothing to undo."))
                continue
            new_ids, changes = document.copy_entities(ids, _offset(base, answer))
            ctx.session.report(document, changes)
            copies.append(new_ids)
    finally:
        document.end_group()
    done_selecting(ctx, document, ids)


def rotate(ctx: CommandContext) -> CommandScript:
    """About a base point, by an angle typed in degrees or shown by a point,
    the last one the default; or by Reference; the source or, with Copy, a
    copy of it. As AutoCAD's."""
    document = ctx.document()
    units = document.units
    ctx.message(
        tr(
            "Current positive angle in UCS: ANGDIR={sense} ANGBASE={base}",
            sense=tr("clockwise") if units.clockwise else tr("counterclockwise"),
            base=units.replace(angle_base=0.0, clockwise=False).angle_text(units.angle_base),
        )
    )
    ids = yield from _transformable(ctx, document)
    if not ids:
        return
    base = yield ctx.point(tr("Specify base point"))
    copy = False
    while True:
        answer = yield ctx.angle(
            tr("Specify rotation angle"),
            base=base,
            default=ctx.remembered.get(ROTATION, 0.0),
            # A rotation amount, measured from ANGBASE (ADR 0053 D5).
            drag=Drag("rotate", ids, reference=units.angle_base),
            options=[Option("C", tr("Copy")), Option("R", tr("Reference"))],
            amount=True,
        )
        if answer == "C":
            copy = not copy
            ctx.message(
                tr("Rotating a copy of the selected objects.")
                if copy
                else tr("Rotating the selected objects.")
            )
            continue
        if answer == "R":
            answer = yield from rotation_by_reference(ctx, base, ids)
        break
    ctx.remembered[ROTATION] = answer
    _transform(ctx, document, "ROTATE", ids, copy, lambda d, i: d.rotate_entities(i, base, answer))
    done_selecting(ctx, document, ids)


def scale(ctx: CommandContext) -> CommandScript:
    """About a base point, by a factor typed or shown as the distance from
    the base point to a point, the last one the default; or by Reference;
    the source or, with Copy, a copy of it. As AutoCAD's."""
    document = ctx.document()
    ids = yield from _transformable(ctx, document)
    if not ids:
        return
    base = yield ctx.point(tr("Specify base point"))
    copy = False
    while True:
        answer = yield ctx.distance(
            tr("Specify scale factor"),
            base=base,
            options=[Option("C", tr("Copy")), Option("R", tr("Reference"))],
            default=ctx.remembered.get(SCALE_FACTOR, 1.0),
            drag=Drag("scale", ids),
        )
        if answer == "C":
            copy = not copy
            ctx.message(
                tr("Scaling a copy of the selected objects.")
                if copy
                else tr("Scaling the selected objects.")
            )
            continue
        if answer == "R":
            answer = yield from scale_by_reference(ctx, base, ids)
        break
    ctx.remembered[SCALE_FACTOR] = answer
    try:
        _transform(
            ctx, document, "SCALE", ids, copy, lambda d, i: d.scale_entities(i, base, answer)
        )
    except InvalidOperationError as error:
        # A dimension the program does not make again keeps its block, whose
        # text would no longer say its measurement (ADR 0059, delivery 3a).
        raise CommandCancelledError(tr("These objects cannot be scaled yet.")) from error
    done_selecting(ctx, document, ids)


type Asking = Generator[Prompt | Background, Any, float]


def rotation_by_reference(
    ctx: CommandContext, base: Point, ids: Ids, *, points: bool = True
) -> Asking:
    """ROTATE's Reference: the reference angle, typed or shown by two
    points, then the new angle, typed, shown from ``base`` or, with Points
    (when ``points``), by two points. Returns the rotation, the new angle
    less the reference one; both are remembered as the next defaults."""
    reference = yield from reference_angle(ctx)
    options = [Option("P", tr("Points"))] if points else []
    new = yield ctx.angle(
        tr("Specify the new angle"),
        base=base,
        default=ctx.remembered.get(ROTATION_NEW, 0.0),
        drag=Drag("rotate", ids, reference=reference),
        options=options,
    )
    if new == "P":
        first = yield ctx.point(tr("Specify first point"))
        new = yield ctx.angle(tr("Specify second point"), base=first)
    ctx.remembered[ROTATION_NEW] = new
    rotation: float = new - reference
    return rotation


def scale_by_reference(
    ctx: CommandContext, base: Point, ids: Ids, *, points: bool = True
) -> Asking:
    """SCALE's Reference: the reference length, typed or shown by two
    points, then the new length, typed, shown from ``base`` or, with Points
    (when ``points``), by two points. Returns the factor, the new length
    over the reference one; both are remembered as the next defaults."""
    reference = yield from reference_length(ctx)
    options = [Option("P", tr("Points"))] if points else []
    new = yield ctx.distance(
        tr("Specify new length"),
        base=base,
        options=options,
        default=ctx.remembered.get(SCALE_NEW, 1.0),
        drag=Drag("scale", ids, reference=reference),
    )
    if new == "P":
        first = yield ctx.point(tr("Specify first point"))
        new = yield ctx.distance(tr("Specify second point"), base=first)
    ctx.remembered[SCALE_NEW] = new
    factor: float = new / reference
    return factor


def reference_angle(ctx: CommandContext) -> Asking:
    """Reference's reference angle: typed, or shown by two points, the
    first picked or typed at the prompt, the second from it; remembered as
    the next default."""
    answer = yield ctx.angle(
        tr("Specify the reference angle"),
        base=None,
        default=ctx.remembered.get(ROTATION_REFERENCE, 0.0),
    )
    if isinstance(answer, tuple):
        answer = yield ctx.angle(tr("Specify second point"), base=answer)
    ctx.remembered[ROTATION_REFERENCE] = answer
    angle: float = answer
    return angle


def reference_length(ctx: CommandContext) -> Asking:
    """Reference's reference length: typed, or shown by two points, the
    first picked or typed at the prompt, the second from it; remembered as
    the next default."""
    answer = yield ctx.distance(
        tr("Specify reference length"),
        base=None,
        default=ctx.remembered.get(SCALE_REFERENCE, 1.0),
    )
    if isinstance(answer, tuple):
        answer = yield ctx.distance(tr("Specify second point"), base=answer)
    ctx.remembered[SCALE_REFERENCE] = answer
    length: float = answer
    return length


def _transform(
    ctx: CommandContext,
    document: CadDocument,
    name: str,
    ids: Ids,
    copy: bool,
    apply: Callable[[CadDocument, list[int]], CadChangeSet],
) -> None:
    """Applies ``apply`` to ``ids``, or with ``copy`` to a copy of them
    left where they are, the copy and its change one undo step."""
    if not copy:
        ctx.session.report(document, apply(document, list(ids)))
        return
    with document.group(name) as group:
        copies, _ = document.copy_entities(ids, (0.0, 0.0))
        apply(document, copies)
    if group.changes is not None:
        ctx.session.report(document, group.changes)


def mirror(ctx: CommandContext) -> CommandScript:
    """About a line through two points, keeping the source objects unless
    the user says to erase them (AutoCAD's default keeps them)."""
    document = ctx.document()
    ids = yield from _transformable(ctx, document)
    if not ids:
        return
    first = yield ctx.point(tr("Specify first point of mirror line"))
    second = yield ctx.point(
        tr("Specify second point of mirror line"), base=first, drag=Drag("mirror", ids)
    )
    if first == second:
        raise CommandCancelledError(tr("The two points must differ."))
    erase_source = yield ctx.choose(
        tr("Erase source objects?"), [Option("Y", tr("Yes")), Option("N", tr("No"))], default="N"
    )
    try:
        if erase_source == "Y":
            ctx.session.report(document, document.mirror_entities(ids, first, second))
        else:
            with document.group("MIRROR") as group:
                copies, _ = document.copy_entities(ids, (0.0, 0.0))
                document.mirror_entities(copies, first, second)
            if group.changes is not None:
                ctx.session.report(document, group.changes)
    except InvalidGeometryError:
        raise CommandCancelledError(tr("The two points must differ.")) from None
    done_selecting(ctx, document, ids)


type Curve = CadLine | CadCircle | CadArc


def offset(ctx: CommandContext) -> CommandScript:
    """OFFSET, AutoCAD's (Spanish EQDIST): a copy of a line, circle, arc
    or lightweight polyline a distance away, to the side a point shows, or
    through a point (Through); one object picked at a time until Exit or
    Enter. A polyline's segments meet again at its corners, extended
    outside and trimmed inside, as AutoCAD's OFFSETGAPTYPE 0. An ellipse's
    or a spline's offset is a spline by its vertices (ADR 0043). Multiple
    offsets the last copy again; Undo takes back the last offset. The
    source may be erased (Erase) and the copy go on the current layer
    (Layer). Each offset is one undo step; the settings are remembered."""
    document = ctx.document()
    memory = ctx.remembered
    memory.setdefault(OFFSET_DISTANCE, None)
    memory.setdefault(OFFSET_ERASE, False)
    memory.setdefault(OFFSET_LAYER, "S")
    ctx.message(
        tr(
            "Current settings: Erase source={erase}  Layer={layer}",
            erase=tr("Yes") if memory[OFFSET_ERASE] else tr("No"),
            layer=tr("Source") if memory[OFFSET_LAYER] == "S" else tr("Current"),
        )
    )
    yield from _offset_settings(ctx, memory)
    steps = 0  # this command's offsets, for Undo
    while True:
        picked = yield ctx.entity(
            tr("Select object to offset"),
            [Option("E", tr("Exit")), Option("U", tr("Undo"))],
            default="E",
        )
        if picked in (None, "E"):
            return
        if picked == "U":
            steps = _undo_offset(ctx, document, steps)
            continue
        source = picked.entity_id
        if on_locked_layer(ctx, document, source):
            continue
        entity = document.get_entity(source)
        geometry = entity.geometry
        if geometry is None and entity.kind != "LWPOLYLINE":
            ctx.message(tr("Cannot offset that object."))
            continue
        # A polyline, an ellipse and a spline are offset by the core (None
        # here): an ellipse's and a spline's offset is a spline (ADR 0043).
        curve = None if isinstance(geometry, (CadEllipse, CadSpline)) else geometry
        ctx.session.select(document, (source,))
        try:
            ended, steps = yield from _offset_one(ctx, document, memory, source, curve, steps)
        finally:
            ctx.session.clear_selection(document)
        if ended:
            return


def _offset_settings(ctx: CommandContext, memory: dict[str, Any]) -> CommandScript:
    """OFFSET's first prompt: the distance or Through, and the Erase and
    Layer settings, until a distance or Through is given."""
    while True:
        distance = memory[OFFSET_DISTANCE]
        answer = yield ctx.number(
            tr("Specify offset distance"),
            default="T" if distance is None else distance,
            measure="length",
            options=[
                Option("T", tr("Through")),
                Option("E", tr("Erase")),
                Option("L", tr("Layer")),
            ],
        )
        if answer == "T":
            memory[OFFSET_DISTANCE] = None
            return
        if answer == "E":
            erase = yield ctx.choose(
                tr("Erase source object after offsetting?"),
                [Option("Y", tr("Yes")), Option("N", tr("No"))],
                default="Y" if memory[OFFSET_ERASE] else "N",
            )
            memory[OFFSET_ERASE] = erase == "Y"
            continue
        if answer == "L":
            memory[OFFSET_LAYER] = yield ctx.choose(
                tr("Enter layer option for offset objects"),
                [Option("C", tr("Current")), Option("S", tr("Source"))],
                default=memory[OFFSET_LAYER],
            )
            continue
        memory[OFFSET_DISTANCE] = float(answer)
        return


def _offset_one(
    ctx: CommandContext,
    document: CadDocument,
    memory: dict[str, Any],
    source: int,
    geometry: Curve | None,
    steps: int,
) -> Generator[Prompt | Background, Any, tuple[bool, int]]:
    """The side (or the point to pass through) for one object, once, or
    again and again from each new copy after Multiple. Returns whether the
    command ends (Exit, or Enter outside Multiple) and the offsets made."""
    distance: float | None = memory[OFFSET_DISTANCE]
    original, multiple = source, False
    while True:
        options = [Option("E", tr("Exit"))]
        if not multiple:
            options.append(Option("M", tr("Multiple")))
        options.append(Option("U", tr("Undo")))
        message = (
            tr("Specify through point")
            if distance is None
            else tr("Specify point on side to offset")
        )
        answer = yield ctx.point(message, options=options, optional=True)
        if answer == "E" or (answer is None and not multiple):
            return True, steps
        if answer is None:  # Enter in Multiple: the next object
            return False, steps
        if answer == "M":
            multiple = True
            continue
        if answer == "U":
            steps = _undo_offset(ctx, document, steps)
            continue
        made: Curve | None = None
        if geometry is not None:
            try:
                made = (
                    geometry.offset_through(answer)
                    if distance is None
                    else geometry.offset(distance, answer)
                )
            except InvalidGeometryError:
                ctx.message(tr("Cannot offset that object to that side."))
                continue
        erase = original if memory[OFFSET_ERASE] and source == original else None
        layer = memory[OFFSET_LAYER] == "C"
        new = _make_offset(ctx, document, source, made, (distance, answer), layer, erase)
        if new is None:
            continue
        steps += 1
        if not multiple:
            return False, steps
        # Multiple goes on from the copy just made.
        source, geometry = new, made


def _make_offset(
    ctx: CommandContext,
    document: CadDocument,
    source: int,
    geometry: Curve | None,
    side: tuple[float | None, Point],
    current_layer: bool,
    erase: int | None,
) -> int | None:
    """A copy of ``source`` with ``geometry``, or, for a polyline, an
    ellipse or a spline (None), offset by the core by ``side``'s distance (None: through) toward its
    point; on the current layer if asked, ``erase`` erased, all as one undo
    step named OFFSET. None, with a message, when the core refuses: no
    room on that side, or a locked layer."""
    changes: list[CadChangeSet] = []
    new: int | None = None
    document.begin_group("OFFSET")
    try:
        if geometry is None:
            distance, toward = side
            by_core = (
                document.offset_polyline
                if document.get_entity(source).kind == "LWPOLYLINE"
                else document.offset_curve
            )
            new, made = by_core(source, distance, toward)
            changes.append(made)
        else:
            ids, made = document.copy_entities([source], (0.0, 0.0))
            changes.append(made)
            new = ids[0]
            changes.append(document.set_entity_geometry(new, geometry))
        if current_layer:
            changes.append(document.set_entity_layer([new], document.current_layer.id))
        if erase is not None:
            changes.append(document.delete_entities([erase]))
    except InvalidGeometryError:
        new = None
        ctx.message(tr("Cannot offset that object to that side."))
    except CadError as error:
        new = None
        ctx.message(tr("Error: {message}", message=str(error)))
    finally:
        # An operation failing inside the group rolls the whole group back
        # and closes it (the core's rule): nothing half done stays.
        if document.in_group:
            document.end_group()
    if new is None:
        return None
    # Reported once the step is closed, so the History panel lists it.
    for change in changes:
        ctx.session.report(document, change)
    return new


def _undo_offset(ctx: CommandContext, document: CadDocument, steps: int) -> int:
    """OFFSET's Undo: the last offset of this command taken back."""
    if steps == 0:
        ctx.message(tr("Nothing to undo."))
        return 0
    ctx.session.edit(document, lambda d: d.undo())
    return steps - 1


def _is_dimension(kind: str) -> bool:
    """Whether an entity of ``kind`` is a dimension, of any type."""
    return kind.startswith("DIMENSION")


def _transformable(ctx: CommandContext, document: CadDocument) -> Selecting:
    """The entities to transform; stop with a message if some kind cannot
    be transformed yet (ADR 0016 D1)."""
    ids = yield from select_objects(ctx, document)
    kinds = sorted({e.kind for e in document.get_entities(ids) if not e.is_transformable})
    if kinds:
        raise CommandCancelledError(
            tr("These objects cannot be transformed yet: {kinds}.", kinds=", ".join(kinds))
        )
    return ids


def locked_message(count: int) -> str:
    """How many objects were left on locked layers, as AutoCAD says it."""
    if count == 1:
        return tr("1 was on a locked layer.")
    return tr("{count} were on a locked layer.", count=count)


def on_locked_layer(ctx: CommandContext, document: CadDocument, entity_id: int) -> bool:
    """Whether the object picked is on a locked layer, said if so: a
    command that edits one picked object asks for another, rather than let
    the core refuse it with its own words."""
    locked = {layer.name for layer in document.get_layers(count_objects=False) if layer.is_locked}
    if document.get_entity(entity_id).layer not in locked:
        return False
    ctx.message(locked_message(1))
    return True


def done_selecting(ctx: CommandContext, document: CadDocument, ids: Ids) -> None:
    """Remembers the selection for ``P`` and empties it."""
    ctx.remembered[_previous(document)] = ids
    ctx.session.clear_selection(document)


def remember_previous(ctx: CommandContext, document: CadDocument, ids: Ids) -> None:
    """Remembers ``ids`` for ``P``, the Previous selection: what DIVIDE
    and MEASURE made, as AutoCAD's."""
    ctx.remembered[_previous(document)] = ids


def _all(document: CadDocument) -> Ids:
    """Every entity that can be selected (not on off or frozen layers), in
    the order drawn."""
    bounds = document.get_bounds()
    return () if bounds is None else tuple(sorted(document.select_window(bounds, crossing=True)))


def _previous(document: CadDocument) -> str:
    """Where the previous selection of ``document`` is remembered."""
    return f"PREVIOUS_SELECTION:{document.id}"


def _offset(base: Point, second: Point) -> Point:
    return (second[0] - base[0], second[1] - base[1])


#: The editing commands, with AutoCAD's aliases.
MODIFY_COMMANDS = (
    Command("ERASE", erase, ("E",)),
    Command("EXPLODE", explode, ("X",)),
    Command("MOVE", move, ("M",)),
    Command("COPY", copy, ("CO", "CP")),
    Command("ROTATE", rotate, ("RO",)),
    Command("SCALE", scale, ("SC",)),
    Command("MIRROR", mirror, ("MI",)),
    Command("OFFSET", offset, ("O",)),
)

__all__ = ["MODIFY_COMMANDS", "done_selecting", "select_objects"]
