"""The drawing commands of milestone 2.5 (ADR 0016 D8): LINE, CIRCLE and ARC;
TEXT and MTEXT, AutoCAD's single-line and multiline texts, and PLINE, in
milestone 02.8 (ADR 0022); RECTANG, in milestone 02.14 (ADR 0035 D4).

They ask for points as AutoCAD does (typed or picked, with snaps and
ORTHO) and build the curve with the core's constructors: Python never
computes geometry itself (contract §5). Everything one run of a command
draws is one undo step; what was drawn before Esc stays, as in AutoCAD.
"""

import math
from collections.abc import Callable, Generator
from typing import Any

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
    CadCircle,
    CadDocument,
    CadLine,
    CadRectangle,
    CadUnits,
    InvalidGeometryError,
)
from arqstudiocad.events import Drag
from arqstudiocad.i18n import tr
from arqstudiocad.points import Point

#: The last circle radius, remembered as AutoCAD's CIRCLERAD.
CIRCLE_RADIUS = "CIRCLERAD"
#: RECTANG's last rotation, length, width, area and the side the area
#: was given with; its corners' fillet radius or chamfer distances (one
#: of them at most, zero for none); and its polyline's elevation,
#: thickness and width, kept for the session as AutoCAD keeps them;
#: AutoCAD's defaults until then.
RECTANG_FILLET = "RECTANG_FILLET"
RECTANG_CHAMFER = "RECTANG_CHAMFER"
RECTANG_ROTATION = "RECTANG_ROTATION"
RECTANG_LENGTH = "RECTANG_LENGTH"
RECTANG_WIDTH = "RECTANG_WIDTH"
RECTANG_AREA = "RECTANG_AREA"
RECTANG_AREA_SIDE = "RECTANG_AREA_SIDE"
RECTANG_ELEVATION = "RECTANG_ELEVATION"
RECTANG_THICKNESS = "RECTANG_THICKNESS"
RECTANG_LINE_WIDTH = "RECTANG_LINE_WIDTH"
RECTANG_DEFAULTS = {
    RECTANG_FILLET: 0.0,
    RECTANG_CHAMFER: (0.0, 0.0),
    RECTANG_ROTATION: 0.0,
    RECTANG_LENGTH: 10.0,
    RECTANG_WIDTH: 10.0,
    RECTANG_AREA: 100.0,
    RECTANG_AREA_SIDE: "L",
    RECTANG_ELEVATION: 0.0,
    RECTANG_THICKNESS: 0.0,
    RECTANG_LINE_WIDTH: 0.0,
}
#: The last text height and rotation, remembered as AutoCAD remembers them.
TEXT_HEIGHT = "TEXTSIZE"
TEXT_ROTATION = "TEXT_ROTATION"
#: Line spacing of single-line texts, in text heights (AutoCAD's).
LINE_SPACING = 5 / 3
#: The last multiline text justification, by its option key.
MTEXT_JUSTIFY = "MTEXT_JUSTIFY"
#: MTEXT justifications: option key → AutoCAD's attachment point, and where
#: it hangs on the rectangle (0 left or bottom, 0.5 middle, 1 right or top).
JUSTIFICATIONS = {
    "TL": ("TopLeft", 0.0, 1.0),
    "TC": ("TopCenter", 0.5, 1.0),
    "TR": ("TopRight", 1.0, 1.0),
    "ML": ("MiddleLeft", 0.0, 0.5),
    "MC": ("MiddleCenter", 0.5, 0.5),
    "MR": ("MiddleRight", 1.0, 0.5),
    "BL": ("BottomLeft", 0.0, 0.0),
    "BC": ("BottomCenter", 0.5, 0.0),
    "BR": ("BottomRight", 1.0, 0.0),
}


def line(ctx: CommandContext) -> CommandScript:
    """Segments from point to point until Enter; Undo takes back the last
    one, Close joins the last point to the first."""
    document = ctx.document()
    document.begin_group("LINE")
    try:
        points: list[Point] = [(yield ctx.point(tr("Specify first point")))]
        segments: list[int] = []
        while True:
            options = [Option("U", tr("Undo"))]
            if len(segments) >= 2:
                options.append(Option("C", tr("Close")))
            answer = yield ctx.point(
                tr("Specify next point"), base=points[-1], options=options, optional=True
            )
            if answer is None:
                return
            if answer == "U":
                if not segments:
                    ctx.message(tr("All segments already undone."))
                    continue
                ctx.session.report(document, document.delete_entities([segments.pop()]))
                points.pop()
                continue
            end = points[0] if answer == "C" else answer
            try:
                entity_id, changes = document.add_line(points[-1], end)
            except InvalidGeometryError:
                ctx.message(tr("The two points must differ."))
                continue
            ctx.session.report(document, changes)
            if answer == "C":
                return
            segments.append(entity_id)
            points.append(end)
    finally:
        # Esc keeps what was drawn, as one undo step.
        document.end_group()


def pline(ctx: CommandContext) -> CommandScript:
    """A polyline of straight segments and arcs, each arc tangent to the
    segment before it (East for the first), as AutoCAD's PLINE: Arc and
    Line switch between them, Undo takes back the last segment, Close
    joins the last point to the first. The polyline grows as points are
    picked; Esc keeps it, as one undo step."""
    document = ctx.document()
    document.begin_group("PLINE")
    try:
        yield from trace(ctx, document)
    finally:
        # Esc keeps what was drawn, as one undo step.
        document.end_group()


def trace(
    ctx: CommandContext, document: CadDocument, *, closed: bool = False
) -> Generator[Prompt, Any, int | None]:
    """PLINE's points: the polyline they draw, growing as they are picked;
    returns it. With ``closed`` Enter closes it, once it has three points."""
    shown: int | None = None

    def show(vertices: list[tuple[Point, float]], closed: bool) -> None:
        nonlocal shown
        if shown is not None:
            ctx.session.report(document, document.delete_entities([shown]))
            shown = None
        if len(vertices) >= 2:
            shown, changes = document.add_polyline(vertices, closed)
            ctx.session.report(document, changes)

    start = yield ctx.point(tr("Specify start point"))
    # Each vertex with the bulge of the segment leaving it.
    vertices: list[tuple[Point, float]] = [(start, 0.0)]
    # The direction each segment ends in, for the next tangent arc.
    directions: list[float] = []
    arcs = False
    while True:
        options = [Option("L", tr("Line")) if arcs else Option("A", tr("Arc"))]
        options.append(Option("U", tr("Undo")))
        closes = len(vertices) >= 3 or (arcs and len(vertices) >= 2)
        if closes:
            options.append(Option("C", tr("Close")))
        last = vertices[-1][0]
        message = tr("Specify end point of arc") if arcs else tr("Specify next point")
        answer = yield ctx.point(message, base=last, options=options, optional=True)
        if answer is None and closed:
            if not closes:
                ctx.message(tr("The outline needs three points."))
                continue
            answer = "C"
        if answer is None:
            return shown
        if answer in ("A", "L"):
            arcs = answer == "A"
            continue
        if answer == "U":
            if len(vertices) == 1:
                ctx.message(tr("All segments already undone."))
                continue
            # The next segment sets the new last vertex's bulge again.
            vertices.pop()
            directions.pop()
            show(vertices, False)
            continue
        end = vertices[0][0] if answer == "C" else answer
        try:
            if arcs:
                heading = directions[-1] if directions else 0.0
                bulge, direction = CadArc.tangent_bulge(last, heading, end)
            else:
                bulge, direction = 0.0, CadLine(last, end).direction
        except InvalidGeometryError:
            ctx.message(
                tr("No arc tangent to the last segment reaches that point.")
                if arcs and end != last
                else tr("The two points must differ.")
            )
            continue
        vertices[-1] = (last, bulge)
        if answer == "C":
            show(vertices, True)
            return shown
        vertices.append((end, 0.0))
        directions.append(direction)
        show(vertices, False)


def circle(ctx: CommandContext) -> CommandScript:
    """A circle by center and radius (or Diameter), by the two ends of a
    diameter (2P) or through three points (3P)."""
    document = ctx.document()
    answer = yield ctx.point(
        tr("Specify center point for circle"), options=[Option("3P", "3P"), Option("2P", "2P")]
    )
    if answer == "3P":
        a = yield ctx.point(tr("Specify first point on circle"))
        b = yield ctx.point(tr("Specify second point on circle"), base=a)
        c = yield ctx.point(tr("Specify third point on circle"), base=b)
        geometry = _build(
            lambda: CadCircle.through(a, b, c), tr("Three points on one line define no circle.")
        )
    elif answer == "2P":
        a = yield ctx.point(tr("Specify first end point of circle's diameter"))
        b = yield ctx.point(tr("Specify second end point of circle's diameter"), base=a)
        geometry = _build(lambda: CadCircle.from_diameter(a, b), tr("The two points must differ."))
    else:
        center = answer
        last = ctx.remembered.get(CIRCLE_RADIUS)
        radius = yield ctx.distance(
            tr("Specify radius of circle"),
            base=center,
            options=[Option("D", tr("Diameter"))],
            default=last,
        )
        if radius == "D":
            diameter = yield ctx.distance(
                tr("Specify diameter of circle"),
                base=center,
                default=None if last is None else 2 * last,
            )
            radius = diameter / 2
        geometry = CadCircle(center, radius)
    _add(ctx, document, geometry)
    ctx.remembered[CIRCLE_RADIUS] = geometry.radius


def arc(ctx: CommandContext) -> CommandScript:
    """An arc through three points, or by its start, center and end (the
    end gives only the direction; arcs run counterclockwise)."""
    document = ctx.document()
    answer = yield ctx.point(tr("Specify start point of arc"), options=[Option("C", tr("Center"))])
    if answer == "C":
        center = yield ctx.point(tr("Specify center point of arc"))
        start = yield ctx.point(tr("Specify start point of arc"), base=center)
        end = yield ctx.point(tr("Specify end point of arc"), base=center)
        geometry = _start_center_end(start, center, end)
    else:
        start = answer
        second = yield ctx.point(
            tr("Specify second point of arc"),
            base=start,
            options=[Option("C", tr("Center")), Option("E", tr("End"))],
        )
        if second == "C":
            center = yield ctx.point(tr("Specify center point of arc"), base=start)
            end = yield ctx.point(tr("Specify end point of arc"), base=center)
            geometry = _start_center_end(start, center, end)
        elif second == "E":
            end = yield ctx.point(tr("Specify end point of arc"), base=start)
            center = yield ctx.point(tr("Specify center point of arc"), base=end)
            geometry = _start_center_end(start, center, end)
        else:
            end = yield ctx.point(tr("Specify end point of arc"), base=second)
            geometry = _build(
                lambda: CadArc.through(start, second, end),
                tr("Three points on one line define no arc."),
            )
    _add(ctx, document, geometry)


def rectang(ctx: CommandContext) -> CommandScript:
    """A rectangle, a closed polyline, as AutoCAD's RECTANG: by its first
    and opposite corners, or by its Area and one side, or by its
    Dimensions and the quarter a point picks; its sides along the
    Rotation typed or shown by two points; its corners square, or
    rounded by a Fillet or cut by a Chamfer, set before the first corner.
    The corners, rotation, sizes and area are remembered for the next
    one."""
    document = ctx.document()
    memory = ctx.remembered
    for key, value in RECTANG_DEFAULTS.items():
        memory.setdefault(key, value)
    first = yield from _rectangle_first_corner(ctx, memory)
    fillet, chamfer = memory[RECTANG_FILLET], memory[RECTANG_CHAMFER]
    options = [Option("A", tr("Area")), Option("D", tr("Dimensions")), Option("R", tr("Rotation"))]
    size: tuple[float, float] | None = None
    while True:
        rotation = memory[RECTANG_ROTATION]
        drag = Drag(
            "rectangle", band=False, rotation=rotation, size=size, fillet=fillet, chamfer=chamfer
        )
        answer = yield ctx.point(
            tr("Specify other corner point"), base=first, options=options, drag=drag
        )
        if answer == "A":
            area = yield ctx.number(
                tr("Enter area of rectangle in current units"), default=memory[RECTANG_AREA]
            )
            side = yield ctx.choose(
                tr("Calculate rectangle dimensions based on"),
                [Option("L", tr("Length")), Option("W", tr("Width"))],
                default=memory[RECTANG_AREA_SIDE],
            )
            by_length = side == "L"
            known = RECTANG_LENGTH if by_length else RECTANG_WIDTH
            given = yield ctx.distance(
                tr("Enter rectangle length") if by_length else tr("Enter rectangle width"),
                base=first,
                default=memory[known],
            )
            try:
                rectangle = CadRectangle.of_area(
                    first, area, given, by_length, rotation, fillet, chamfer
                )
            except InvalidGeometryError:
                ctx.message(tr("That area and side leave no rectangle."))
                continue
            memory[RECTANG_AREA], memory[RECTANG_AREA_SIDE], memory[known] = area, side, given
            break
        if answer == "D":
            length = yield ctx.distance(
                tr("Specify length for rectangles"), base=first, default=memory[RECTANG_LENGTH]
            )
            width = yield ctx.distance(
                tr("Specify width for rectangles"), base=first, default=memory[RECTANG_WIDTH]
            )
            memory[RECTANG_LENGTH], memory[RECTANG_WIDTH] = length, width
            size = (length, width)
            continue
        if answer == "R":
            memory[RECTANG_ROTATION] = yield from _rectangle_rotation(ctx, first, rotation)
            continue
        try:
            if size is not None:
                rectangle = CadRectangle.sized(first, size[0], size[1], rotation, answer)
            else:
                rectangle = CadRectangle(first, answer, rotation)
        except InvalidGeometryError:
            ctx.message(tr("The corners must differ in both directions."))
            continue
        break
    try:
        vertices = rectangle.path(fillet, chamfer)
    except InvalidGeometryError:
        # Too small for its corners: drawn square, as AutoCAD draws it.
        vertices = rectangle.vertices
        ctx.message(
            tr("The rectangle is too small for its fillets; its corners are square.")
            if fillet
            else tr("The rectangle is too small for its chamfers; its corners are square.")
        )
    # One undo step under RECTANG's name, not the polyline's; reported once
    # the step is closed, so whoever listens sees it in the history.
    document.begin_group("RECTANG")
    try:
        _, changes = document.add_polyline(
            vertices,
            True,
            elevation=memory[RECTANG_ELEVATION],
            thickness=memory[RECTANG_THICKNESS],
            width=memory[RECTANG_LINE_WIDTH],
        )
    finally:
        document.end_group()
    ctx.session.report(document, changes)


def _rectangle_first_corner(
    ctx: CommandContext, memory: dict[str, Any]
) -> Generator[Prompt | Background, Any, Point]:
    """RECTANG's first corner, after the options that set this rectangle
    and the next ones, as AutoCAD's: Chamfer or Fillet for the corners
    (one replaces the other, zero squares them), and the polyline's
    Elevation, Thickness and Width. The modes not at zero are said first."""
    modes = _rectangle_modes(memory, ctx.units())
    if modes:
        ctx.message(tr("Current rectangle modes: {modes}", modes=modes))
    options = [
        Option("C", tr("Chamfer")),
        Option("E", tr("Elevation")),
        Option("F", tr("Fillet")),
        Option("T", tr("Thickness")),
        # "Width" is Area's side too, translated otherwise (Anchura).
        Option("W", tr("Line width")),
    ]
    while True:
        answer = yield ctx.point(tr("Specify first corner point"), options=options)
        if answer == "C":
            first_distance = yield ctx.number(
                tr("Specify first chamfer distance for rectangles"),
                default=memory[RECTANG_CHAMFER][0],
                zero=True,
                measure="length",
            )
            second_distance = yield ctx.number(
                tr("Specify second chamfer distance for rectangles"),
                default=first_distance,
                zero=True,
                measure="length",
            )
            memory[RECTANG_CHAMFER] = (first_distance, second_distance)
            memory[RECTANG_FILLET] = 0.0
            continue
        if answer == "F":
            memory[RECTANG_FILLET] = yield ctx.number(
                tr("Specify fillet radius for rectangles"),
                default=memory[RECTANG_FILLET],
                zero=True,
                measure="length",
            )
            memory[RECTANG_CHAMFER] = (0.0, 0.0)
            continue
        if answer == "E":
            memory[RECTANG_ELEVATION] = yield ctx.number(
                tr("Specify the elevation for rectangles"),
                default=memory[RECTANG_ELEVATION],
                signed=True,
                measure="length",
            )
            continue
        if answer == "T":
            memory[RECTANG_THICKNESS] = yield ctx.number(
                tr("Specify thickness for rectangles"),
                default=memory[RECTANG_THICKNESS],
                signed=True,
                measure="length",
            )
            continue
        if answer == "W":
            memory[RECTANG_LINE_WIDTH] = yield ctx.number(
                tr("Specify line width for rectangles"),
                default=memory[RECTANG_LINE_WIDTH],
                zero=True,
                measure="length",
            )
            continue
        corner: Point = answer
        return corner


def _rectangle_modes(memory: dict[str, Any], units: CadUnits) -> str:
    """RECTANG's modes not at zero, as AutoCAD lists them: the corners,
    then elevation, thickness and width, in the drawing's units."""
    shown = units.length_text

    fillet, chamfer = memory[RECTANG_FILLET], memory[RECTANG_CHAMFER]
    modes = []
    if fillet:
        modes.append(tr("Fillet={radius}", radius=shown(fillet)))
    elif chamfer[0] and chamfer[1]:
        modes.append(
            tr("Chamfer={first} x {second}", first=shown(chamfer[0]), second=shown(chamfer[1]))
        )
    if memory[RECTANG_ELEVATION]:
        modes.append(tr("Elevation={value}", value=shown(memory[RECTANG_ELEVATION])))
    if memory[RECTANG_THICKNESS]:
        modes.append(tr("Thickness={value}", value=shown(memory[RECTANG_THICKNESS])))
    if memory[RECTANG_LINE_WIDTH]:
        modes.append(tr("Line width={value}", value=shown(memory[RECTANG_LINE_WIDTH])))
    return "  ".join(modes)


def _rectangle_rotation(
    ctx: CommandContext, first: Point, last: float
) -> Generator[Prompt | Background, Any, float]:
    """RECTANG's Rotation: an angle typed or shown from the first corner,
    or the direction between two points picked (Pick points)."""
    while True:
        answer = yield ctx.angle(
            tr("Specify rotation angle"),
            base=first,
            default=last,
            options=[Option("P", tr("Pick points"))],
        )
        if answer != "P":
            return float(answer)
        a = yield ctx.point(tr("Specify first point"))
        b = yield ctx.point(tr("Specify second point"), base=a)
        try:
            return CadLine(a, b).direction
        except InvalidGeometryError:
            ctx.message(tr("The two points must differ."))


def _start_center_end(start: Point, center: Point, end: Point) -> CadArc:
    return _build(
        lambda: CadArc.from_start_center_end(start, center, end),
        tr("The start, the center and the end must be three different directions."),
    )


def _build[T](make: Callable[[], T], refused: str) -> T:
    """The curve ``make`` builds, or stop with ``refused``: the core said
    the points define none."""
    try:
        return make()
    except InvalidGeometryError:
        raise CommandCancelledError(refused) from None


def _add(ctx: CommandContext, document: CadDocument, geometry: CadCircle | CadArc) -> None:
    _, changes = document.add_geometry(geometry)
    ctx.session.report(document, changes)


def text(ctx: CommandContext) -> CommandScript:
    """Single-line texts from a start point, one per line typed, each below
    the last, until an empty line (ADR 0022 D1). One undo step."""
    document = ctx.document()
    start = yield ctx.point(tr("Specify start point of text"))
    # A style of fixed height gives it, and it is not asked (ADR 0061 D4).
    height = text_style_height(document) or (
        yield ctx.distance(
            tr("Specify height"),
            base=start,
            default=ctx.remembered.get(TEXT_HEIGHT, document.text_size),
        )
    )
    rotation = yield ctx.angle(
        tr("Specify rotation angle of text"),
        base=start,
        default=ctx.remembered.get(TEXT_ROTATION, 0.0),
    )
    if not text_style_height(document):
        ctx.remembered[TEXT_HEIGHT] = height
    ctx.remembered[TEXT_ROTATION] = rotation
    # The next line starts this far below, across the reading direction.
    step = LINE_SPACING * height
    down = (math.sin(rotation) * step, -math.cos(rotation) * step)
    at = start
    document.begin_group("TEXT")
    try:
        while line := (yield ctx.ask(tr("Enter text"), optional=True)):
            _, changes = document.add_text(line, at, height, rotation)
            ctx.session.report(document, changes)
            at = (at[0] + down[0], at[1] + down[1])
    finally:
        document.end_group()


def mtext(ctx: CommandContext) -> CommandScript:
    """A multiline text in the rectangle of two corners, its paragraphs
    wrapped to the rectangle's width (ADR 0022 D6). Height, Justify and
    Rotation are options of the second corner. One undo step."""
    document = ctx.document()
    height = text_style_height(document) or ctx.remembered.get(TEXT_HEIGHT, document.text_size)
    rotation = ctx.remembered.get(TEXT_ROTATION, 0.0)
    justify = ctx.remembered.get(MTEXT_JUSTIFY, "TL")
    first = yield ctx.point(tr("Specify first corner"))
    options = [
        Option("H", tr("Height")),
        Option("J", tr("Justify")),
        Option("R", tr("Rotation")),
    ]
    while True:
        answer = yield ctx.point(tr("Specify opposite corner"), base=first, options=options)
        if answer == "H":
            height = yield ctx.distance(tr("Specify height"), base=first, default=height)
        elif answer == "R":
            rotation = yield ctx.angle(tr("Specify rotation angle"), base=first, default=rotation)
        elif answer == "J":
            justify = yield ctx.choose(
                tr("Enter justification"),
                [Option(key, justification_label(key)) for key in JUSTIFICATIONS],
                default=justify,
            )
        else:
            opposite = answer
            break
    # The rectangle, in the reading direction: its width and the point the
    # justification hangs the text from.
    cos, sin = math.cos(rotation), math.sin(rotation)
    dx, dy = opposite[0] - first[0], opposite[1] - first[1]
    along, across = dx * cos + dy * sin, -dx * sin + dy * cos
    name, fx, fy = JUSTIFICATIONS[justify]
    x = min(0.0, along) + fx * abs(along)
    y = min(0.0, across) + fy * abs(across)
    anchor = (first[0] + x * cos - y * sin, first[1] + x * sin + y * cos)
    if ctx.ui is not None:
        content = ctx.ui.edit_text(tr("Multiline text"))
    else:
        lines = []
        while line := (yield ctx.ask(tr("Enter text"), optional=True)):
            lines.append(line)
        content = "\n".join(lines)
    if not content or not content.strip():
        return  # nothing typed: nothing drawn, no step
    _, changes = document.add_mtext(content, anchor, height, rotation, abs(along), name)
    ctx.session.report(document, changes)
    if height != text_style_height(document):  # a style's fixed height is not the user's
        ctx.remembered[TEXT_HEIGHT] = height
    ctx.remembered[TEXT_ROTATION] = rotation
    ctx.remembered[MTEXT_JUSTIFY] = justify


def text_style_height(document: CadDocument) -> float:
    """The current text style's fixed height; 0 when it asks for one."""
    style = document.text_style(document.current_text_style())
    return style.height if style is not None else 0.0


def justification_label(key: str) -> str:
    """An MTEXT justification option, translated."""
    return {
        "TL": tr("Top left"),
        "TC": tr("Top center"),
        "TR": tr("Top right"),
        "ML": tr("Middle left"),
        "MC": tr("Middle center"),
        "MR": tr("Middle right"),
        "BL": tr("Bottom left"),
        "BC": tr("Bottom center"),
        "BR": tr("Bottom right"),
    }[key]


#: The drawing commands, with AutoCAD's aliases.
DRAW_COMMANDS = (
    Command("LINE", line, ("L",)),
    Command("PLINE", pline, ("PL",)),
    Command("CIRCLE", circle, ("C",)),
    Command("ARC", arc, ("A",)),
    Command("RECTANG", rectang, ("REC", "RECTANGLE")),
    Command("TEXT", text, ("DT",)),
    Command("MTEXT", mtext, ("T", "MT")),
)
