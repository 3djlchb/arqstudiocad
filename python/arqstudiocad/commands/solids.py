"""The 3D commands of milestone 02.8 (ADR 0024), in the ribbon's 3D tab:
BOX, WEDGE, CYLINDER, CONE, SPHERE and TORUS, which make solids (steps 4a
and 4b), EXTRUDE and REVOLVE, which make them of closed profiles (steps
4c and 4d), UNION, SUBTRACT and INTERSECT, which combine solids of flat
faces (step 5b, ADR 0032), and MASSPROP, which measures them. REGION
makes regions of closed loops, and DELOBJ says whether REGION and EXTRUDE
erase what they are made from (ADR 0066 D4).

MASSPROP reports the volume, surface area, bounding box and centroid of the
solids selected, together, as AutoCAD's MASSPROP reports a selection;
block references count the solids inside them (maintainer, 2026-11-01).
Moments of inertia, and writing the report to a file, come later. The
figures show every digit the kernel guarantees: precision is lowered only
for files read from or written for another application (maintainer,
2026-11-01).
"""

import math
from collections.abc import Callable, Generator
from pathlib import Path
from typing import Any

from arqstudiocad.commands import (
    Command,
    CommandCancelledError,
    CommandContext,
    CommandScript,
    Option,
    Prompt,
)
from arqstudiocad.commands.modify import done_selecting, select_objects
from arqstudiocad.core import (
    CadChangeSet,
    CadDocument,
    CadLine,
    CadMassProperties,
    CadSolidMeasures,
)
from arqstudiocad.i18n import tr

#: Significant digits shown: the kernel refines each measure until it
#: settles to 1e-11 (ADR 0024 step 3), so ten hold.
DIGITS = 10
#: Significant digits a double holds.
DOUBLE_DIGITS = 15


def refusals() -> dict[str, Callable[[int], str]]:
    """Why entities were not measured, by the API's reason, in the order
    said. Written as literal tr() calls so the translation test sees every
    one."""
    return {
        "not_a_solid": lambda n: tr("{count} were not solids.", count=n),
        "untranslated": lambda n: tr("{count} solids cannot be read yet.", count=n),
        "empty": lambda n: tr("{count} solids have no faces.", count=n),
        "not_closed": lambda n: tr("{count} do not close around a volume.", count=n),
        "unsupported": lambda n: tr("{count} have faces that cannot be measured yet.", count=n),
        "not_converged": lambda n: tr("{count} could not be measured precisely.", count=n),
        "uneven_scale": lambda n: tr("{count} block references are scaled unevenly.", count=n),
    }


def massprop(ctx: CommandContext) -> CommandScript:
    """MASSPROP, AutoCAD's: the mass properties of the solids selected."""
    document = ctx.document()
    ids = yield from select_objects(ctx, document, edits=False)
    if not ids:
        return
    measures: CadSolidMeasures = yield ctx.background(
        lambda: document.measure_solids(ids), tr("Measuring solids…")
    )
    done_selecting(ctx, document, ids)
    reasons = [why for _, why, _ in measures.refused]
    for why, said in refusals().items():
        if count := reasons.count(why):
            ctx.message(said(count))
    if measures.total is None:
        raise CommandCancelledError(tr("No solid could be measured."))
    lines = report(measures.total, measures.solids)
    for line in lines:
        ctx.message(line)
    write = yield ctx.choose(
        tr("Write analysis to a file?"),
        [Option("Y", tr("Yes")), Option("N", tr("No"))],
        default="N",
    )
    if write != "Y":
        return
    suggested = f"{Path(document.name).stem or 'massprop'}.mpr"
    if ctx.ui is not None:
        path = ctx.ui.choose_mass_report_path(suggested)
        if path is None:
            return
    else:
        path = Path((yield ctx.ask(tr("File to write the analysis to (.mpr)"), default=suggested)))
    # Written for other CAD applications: in their precision, the
    # drawing's LUPREC, as AutoCAD writes it (maintainer, 2026-12-04).
    written = report(measures.total, measures.solids, document.linear_precision)
    try:
        path.write_text("\n".join(written) + "\n", encoding="utf-8")
    except OSError as error:
        raise CommandCancelledError(
            tr("The analysis could not be written: {reason}", reason=str(error))
        ) from error
    ctx.message(tr("Analysis written to {path}.", path=str(path)))


def report(total: CadMassProperties, solids: int, decimals: int | None = None) -> list[str]:
    """The lines of MASSPROP's report, its labels aligned: AutoCAD's, a
    density of 1 making the mass the volume, with the surface area and the
    solids counted too. On screen every digit that holds is shown;
    ``decimals`` gives every value that many instead, as written for other
    CAD applications."""
    low, high = total.bounds
    size = max(b - a for a, b in zip(low, high, strict=True))
    largest = max(abs(c) for c in (*low, *high))
    # A coordinate's digits count across the solids, not from the origin.
    length, area, volume = _places(size, largest), _places(total.area), _places(total.volume)
    if decimals is not None:
        length = area = volume = decimals
    labels = {
        "solids": tr("Solids:"),
        "mass": tr("Mass:"),
        "volume": tr("Volume:"),
        "area": tr("Surface area:"),
        "bounds": tr("Bounding box:"),
        "centroid": tr("Centroid:"),
        "moments": tr("Moments of inertia:"),
        "products": tr("Products of inertia:"),
        "radii": tr("Radii of gyration:"),
    }
    width = max(len(label) for label in labels.values()) + 2

    def row(label: str, value: str) -> str:
        return label.ljust(width) + value

    lines = [
        f"{'-' * 16}   {tr('SOLIDS')}   {'-' * 16}",
        row(labels["solids"], str(solids)),
        row(labels["mass"], _fixed(total.volume, volume)),
        row(labels["volume"], _fixed(total.volume, volume)),
        row(labels["area"], _fixed(total.area, area)),
    ]
    for index, axis in enumerate("XYZ"):
        span = f"{axis}: {_fixed(low[index], length)}  --  {_fixed(high[index], length)}"
        lines.append(row(labels["bounds"] if index == 0 else "", span))
    for index, axis in enumerate("XYZ"):
        at = f"{axis}: {_fixed(total.centroid[index], length)}"
        lines.append(row(labels["centroid"] if index == 0 else "", at))
    moments, products = total.moments_of_inertia, total.products_of_inertia
    radii, principal = total.radii_of_gyration, total.principal_moments
    if moments is None or products is None or radii is None or principal is None:
        lines.append(tr("The inertia of a solid could not be measured precisely."))
        return lines
    inertia = _places(max(abs(v) for v in (*moments, *products)) or 1.0)
    if decimals is not None:
        inertia = decimals
    for title, names, values in (
        (labels["moments"], ("X", "Y", "Z"), moments),
        (labels["products"], ("XY", "YZ", "ZX"), products),
    ):
        for index, name in enumerate(names):
            at = f"{name}: {_fixed(values[index], inertia)}"
            lines.append(row(title if index == 0 else "", at))
    for index, axis in enumerate("XYZ"):
        at = f"{axis}: {_fixed(radii[index], length)}"
        lines.append(row(labels["radii"] if index == 0 else "", at))
    lines.append(tr("Principal moments and X-Y-Z directions about centroid:"))
    # About the centroid they are smaller: digits of their own.
    central = _places(max(abs(v) for v, _ in principal) or 1.0)
    if decimals is not None:
        central = decimals
    for name, (value, direction) in zip("IJK", principal, strict=True):
        # Adding zero turns a rounded -0.0 into 0.0.
        along = " ".join(f"{round(c, 4) + 0.0:.4f}" for c in direction)
        lines.append(row("", f"{name}: {_fixed(value, central)} " + tr("along [{d}]", d=along)))
    return lines


def _places(scale: float, largest: float = 0.0) -> int:
    """Decimal places that show ``DIGITS`` significant digits of
    ``scale``, but no more than a double keeps of ``largest`` (a coordinate
    far from the origin)."""
    places = DIGITS - 1 - math.floor(math.log10(scale)) if scale > 0.0 else DIGITS
    if largest > 0.0:
        places = min(places, DOUBLE_DIGITS - 1 - math.floor(math.log10(largest)))
    return max(0, places)


def _fixed(value: float, places: int) -> str:
    # Adding zero turns a rounded -0.0 into 0.0.
    return f"{round(value, places) + 0.0:.{places}f}"


#: The last box height, remembered as AutoCAD remembers it.
BOX_HEIGHT = "BOX_HEIGHT"
#: The last wedge height.
WEDGE_HEIGHT = "WEDGE_HEIGHT"
#: The last radius and height of each round solid.
CYLINDER_RADIUS, CYLINDER_HEIGHT = "CYLINDER_RADIUS", "CYLINDER_HEIGHT"
CONE_RADIUS, CONE_HEIGHT = "CONE_RADIUS", "CONE_HEIGHT"
SPHERE_RADIUS = "SPHERE_RADIUS"
TORUS_RADIUS, TUBE_RADIUS = "TORUS_RADIUS", "TUBE_RADIUS"
EXTRUDE_HEIGHT = "EXTRUDE_HEIGHT"
REVOLVE_ANGLE = "REVOLVE_ANGLE"

#: Makes a solid in ``document`` between two opposite corners ``(x, y, z)``.
type Maker = Callable[[CadDocument, tuple[float, float, float], tuple[float, float, float]], Any]


def box(ctx: CommandContext) -> CommandScript:
    """BOX, AutoCAD's (Spanish PRISMARECT): a box on the XY plane, its
    sides along the axes, between two corners or about its center, as high
    as typed, up or down (ADR 0024 step 4a)."""
    yield from _between(
        ctx,
        lambda d, a, b: d.add_box(a, b),
        BOX_HEIGHT,
        tr("The box needs a length and a width."),
    )


def wedge(ctx: CommandContext) -> CommandScript:
    """WEDGE, AutoCAD's (Spanish CUÑA): asked for as BOX, upright at its
    first corner and sloping down toward the other (ADR 0024 step 4b)."""
    yield from _between(
        ctx,
        lambda d, a, b: d.add_wedge(a, b),
        WEDGE_HEIGHT,
        tr("The wedge needs a length and a width."),
    )


def _between(ctx: CommandContext, make: Maker, remembered: str, flat: str) -> CommandScript:
    """A solid in the box BOX asks for: two corners or a center, a cube or
    its sides, a height; ``make`` gets the corner it starts at first."""
    document = ctx.document()
    first = yield ctx.point(tr("Specify first corner"), options=[Option("C", tr("Center"))])
    center = None
    if first == "C":
        center = yield ctx.point(tr("Specify center"))
        first = center
    sizes = [Option("C", tr("Cube")), Option("L", tr("Length"))]
    while True:
        message = tr("Specify corner") if center is not None else tr("Specify other corner")
        answer = yield ctx.point(message, base=first, options=sizes)
        height = None
        if answer == "C":
            side = yield ctx.distance(tr("Specify length"), base=first)
            low, high, height = (*_sized(first, side, side, center), side)
        elif answer == "L":
            length = yield ctx.distance(tr("Specify length"), base=first)
            width = yield ctx.distance(tr("Specify width"), base=first)
            low, high = _sized(first, length, width, center)
        elif center is not None:
            low, high = answer, _mirror(answer, center)
        else:
            low, high = first, answer
        if low[0] != high[0] and low[1] != high[1]:
            break
        ctx.message(flat)
    if height is None:
        height = yield from _height(ctx, remembered)
        assert isinstance(height, float)
    ctx.remembered[remembered] = height
    # About its center the solid is centered in height too, as AutoCAD's.
    bottom = -height / 2 if center is not None else 0.0
    _, changes = make(document, (*low, bottom), (*high, bottom + height))
    ctx.session.report(document, changes)


def cylinder(ctx: CommandContext) -> CommandScript:
    """CYLINDER, AutoCAD's (Spanish CILINDRO), its basic options: a base
    circle on the XY plane, by its center and radius or diameter, and a
    height up or down (ADR 0024 step 4b). 3P, 2P, Ttr, Elliptical and Axis
    endpoint wait for the user coordinate systems."""
    document = ctx.document()
    center = yield ctx.point(tr("Specify center point of base"))
    radius = yield from _radius(ctx, center, CYLINDER_RADIUS)
    height = yield from _height(ctx, CYLINDER_HEIGHT)
    assert isinstance(height, float)
    _, changes = document.add_cylinder((*center, 0.0), radius, height)
    ctx.session.report(document, changes)


def cone(ctx: CommandContext) -> CommandScript:
    """CONE, AutoCAD's (Spanish CONO), its basic options: as CYLINDER, to a
    point or, given a top radius, to a smaller or larger circle (a
    frustum; ADR 0024 step 4b)."""
    document = ctx.document()
    center = yield ctx.point(tr("Specify center point of base"))
    base = yield from _radius(ctx, center, CONE_RADIUS)
    top = 0.0
    top_radius = Option("T", tr("Top radius"))
    while (height := (yield from _height(ctx, CONE_HEIGHT, (top_radius,)))) == "T":
        top = yield from _top_radius(ctx, top)
    assert isinstance(height, float)
    _, changes = document.add_cone((*center, 0.0), base, top, height)
    ctx.session.report(document, changes)


def extrusion_refusals() -> dict[str, Callable[[int], str]]:
    """Why profiles were not extruded, by the API's reason, in the order
    said. Written as literal tr() calls so the translation test sees every
    one."""
    return {
        "not_a_profile": lambda n: tr("{count} were not closed polylines or circles.", count=n),
        "open": lambda n: tr("{count} polylines were not closed.", count=n),
        "tilted": lambda n: tr("{count} were not in plan.", count=n),
        "crossing": lambda n: tr("{count} cross themselves.", count=n),
        "flat": lambda n: tr("{count} enclose no area.", count=n),
    }


def extrude(ctx: CommandContext) -> CommandScript:
    """EXTRUDE, AutoCAD's (Spanish EXTRUSION), with its height: the closed
    polylines and circles selected made solids on their layers, and
    erased unless DELOBJ is 0, as AutoCAD's (ADR 0024 step 4c). Direction,
    Path and Taper angle come later."""
    document = ctx.document()
    ids = yield from select_objects(ctx, document)
    if not ids:
        return
    height = yield from _height(ctx, EXTRUDE_HEIGHT)
    assert isinstance(height, float)
    made, refused, changes = document.extrude(list(ids), height)
    done_selecting(ctx, document, ids)
    reasons = [why for _, why in refused]
    for why, said in extrusion_refusals().items():
        if count := reasons.count(why):
            ctx.message(said(count))
    if not made:
        raise CommandCancelledError(tr("Nothing could be extruded."))
    ctx.session.report(document, changes)


def revolution_refusals() -> dict[str, Callable[[int], str]]:
    """Why profiles were not revolved, by the API's reason, in the order
    said: EXTRUDE's, and the axis's. Literal tr() calls so the translation
    test sees every one."""
    return {
        **extrusion_refusals(),
        "crosses_axis": lambda n: tr("{count} reach across the axis.", count=n),
        "self_crossing_torus": lambda n: tr(
            "{count} have an arc that would sweep a torus crossing itself.", count=n
        ),
    }


def revolve(ctx: CommandContext) -> CommandScript:
    """REVOLVE, AutoCAD's (Spanish REVOLUCION): the closed polylines and
    circles selected turned about an axis in plan, given by two points, a
    line (Object) or the X or Y axis, by an angle in degrees, 360 a whole
    turn and negative the other way (ADR 0024 step 4d). Each solid is on
    its profile's layer; the profiles are erased, as EXTRUDE does."""
    document = ctx.document()
    ids = yield from select_objects(ctx, document)
    if not ids:
        return
    done_selecting(ctx, document, ids)
    axis = yield from _axis(ctx, document)
    angle = yield from _revolution_angle(ctx)
    made, refused, changes = document.revolve(list(ids), axis[0], axis[1], angle)
    reasons = [why for _, why in refused]
    for why, said in revolution_refusals().items():
        if count := reasons.count(why):
            ctx.message(said(count))
    if not made:
        raise CommandCancelledError(tr("Nothing could be revolved."))
    ctx.session.report(document, changes)


def _axis(
    ctx: CommandContext, document: CadDocument
) -> Generator[Prompt, Any, tuple[tuple[float, float], tuple[float, float]]]:
    """The axis: two points, a line picked (Object), or X or Y through the
    origin."""
    options = [Option("O", tr("Object")), Option("X", "X"), Option("Y", "Y")]
    start = yield ctx.point(tr("Specify axis start point"), options=options)
    if start == "X":
        return (0.0, 0.0), (1.0, 0.0)
    if start == "Y":
        return (0.0, 0.0), (0.0, 1.0)
    if start == "O":
        axis = yield from _axis_line(ctx, document)
        return axis
    end = yield ctx.point(tr("Specify axis endpoint"), base=start)
    while end == start:
        ctx.message(tr("The axis needs two different points."))
        end = yield ctx.point(tr("Specify axis endpoint"), base=start)
    return start, end


def _axis_line(
    ctx: CommandContext, document: CadDocument
) -> Generator[Prompt, Any, tuple[tuple[float, float], tuple[float, float]]]:
    """A line selected as the axis."""
    while True:
        ctx.session.clear_selection(document)
        yield ctx.select(tr("Select a line for the axis"))
        chosen = ctx.session.selection(document)
        lines = [document.get_entity(i).geometry for i in chosen]
        ctx.session.clear_selection(document)
        if len(lines) == 1 and isinstance(lines[0], CadLine):
            return lines[0].start, lines[0].end
        ctx.message(tr("Select one line."))


def _revolution_angle(ctx: CommandContext) -> Generator[Prompt, Any, float]:
    """The angle, typed in the drawing's angle units, its sign the sense
    about the axis; a full turn by default, the last one after; in
    radians, a full turn at most (ADR 0053)."""
    last = ctx.remembered.get(REVOLVE_ANGLE, math.tau)
    while True:
        angle = yield ctx.number(
            tr("Specify angle of revolution"), default=last, signed=True, measure="angle"
        )
        if angle != 0.0:
            ctx.remembered[REVOLVE_ANGLE] = angle
            return max(-math.tau, min(math.tau, float(angle)))
        ctx.message(tr("The angle cannot be zero."))


def sphere(ctx: CommandContext) -> CommandScript:
    """SPHERE, AutoCAD's (Spanish ESFERA), its basic options: a center on
    the XY plane and a radius or diameter (ADR 0024 step 4b). 3P, 2P and
    Ttr wait for the user coordinate systems."""
    document = ctx.document()
    center = yield ctx.point(tr("Specify center point"))
    radius = yield from _radius(ctx, center, SPHERE_RADIUS, tr("Specify radius"))
    _, changes = document.add_sphere((*center, 0.0), radius)
    ctx.session.report(document, changes)


def torus(ctx: CommandContext) -> CommandScript:
    """TORUS, AutoCAD's (Spanish TOROIDE), its basic options: a center on
    the XY plane, the torus's radius and the tube's, each or its diameter
    (ADR 0024 step 4b). The tube must be thinner than the torus is wide:
    a self-crossing torus waits."""
    document = ctx.document()
    center = yield ctx.point(tr("Specify center point"))
    radius = yield from _radius(ctx, center, TORUS_RADIUS, tr("Specify radius"))
    while True:
        tube = yield from _radius(ctx, center, TUBE_RADIUS, tr("Specify tube radius"))
        if tube < radius:
            break
        ctx.message(tr("The tube must be thinner than the torus's radius."))
    _, changes = document.add_torus((*center, 0.0), radius, tube)
    ctx.session.report(document, changes)


def _radius(
    ctx: CommandContext, center: tuple[float, float], remembered: str, message: str | None = None
) -> Generator[Prompt, Any, float]:
    """A radius (``message``; a base radius by default), or a diameter
    halved, from ``center``; the last one, kept as ``remembered``, by
    default."""
    answer = yield ctx.distance(
        message or tr("Specify base radius"),
        base=center,
        options=[Option("D", tr("Diameter"))],
        default=ctx.remembered.get(remembered),
    )
    if answer == "D":
        diameter = yield ctx.distance(tr("Specify diameter"), base=center)
        answer = diameter / 2
    ctx.remembered[remembered] = answer
    return float(answer)


def _top_radius(ctx: CommandContext, last: float) -> Generator[Prompt, Any, float]:
    """A cone's top radius: 0 or more, typed in the drawing's units;
    ``last`` by default."""
    radius = yield ctx.number(tr("Specify top radius"), default=last, zero=True, measure="length")
    return float(radius)


def _sized(
    at: tuple[float, float], length: float, width: float, center: tuple[float, float] | None
) -> tuple[tuple[float, float], tuple[float, float]]:
    """Two opposite corners of a base ``length`` along X and ``width``
    along Y, from corner ``at`` or about ``center``."""
    if center is not None:
        x, y = center
        return (x - length / 2, y - width / 2), (x + length / 2, y + width / 2)
    return at, (at[0] + length, at[1] + width)


def _mirror(point: tuple[float, float], center: tuple[float, float]) -> tuple[float, float]:
    """``point`` reflected through ``center``."""
    return (2 * center[0] - point[0], 2 * center[1] - point[1])


def _height(
    ctx: CommandContext, remembered: str, more: tuple[Option, ...] = ()
) -> Generator[Prompt, Any, float | str]:
    """A height, typed (negative: down) or the distance between two points
    (2Point); the last one, kept as ``remembered``, by default; or the key
    of one of ``more`` options."""
    two_points = Option("2P", tr("2Point"))
    while True:
        answer = yield ctx.number(
            tr("Specify height"),
            default=ctx.remembered.get(remembered),
            signed=True,
            options=(two_points, *more),
            measure="length",
        )
        if answer in (option.key for option in more):
            return str(answer)
        if answer == two_points.key:
            a = yield ctx.point(tr("Specify first point"))
            b = yield ctx.point(tr("Specify second point"), base=a)
            height = math.dist(a, b)
        else:
            height = float(answer)
        if height != 0.0:
            ctx.remembered[remembered] = height
            return height
        ctx.message(tr("The height cannot be zero."))


def _combined(
    ctx: CommandContext,
    document: CadDocument,
    result: tuple[str, int | None, list[int], list[int], CadChangeSet],
    too_few: str,
    empty: str,
) -> None:
    """Says how UNION, SUBTRACT or INTERSECT went: the entities left out,
    then the result, or why nothing changed (maintainer, 2026-11-07)."""
    outcome, _, solids, not_solids, changes = result
    if not_solids:
        ctx.message(tr("{count} were not solids.", count=len(not_solids)))
    if outcome == "made":
        ctx.session.report(document, changes)
        return
    if outcome == "curved":
        ctx.message(
            tr(
                "{count} solids have faces that cannot be combined yet: spheres, tori, "
                "free-form surfaces, or curved faces crossing each other (only cylinders "
                "with parallel axes do).",
                count=len(solids),
            )
        )
    elif outcome == "unreadable":
        ctx.message(tr("{count} solids cannot be read yet.", count=len(solids)))
    elif outcome == "too_few":
        ctx.message(too_few)
    else:
        ctx.message(empty)
    raise CommandCancelledError(tr("Nothing changed."))


def union(ctx: CommandContext) -> CommandScript:
    """UNION, AutoCAD's (Spanish UNION): the solids selected made one, the
    first chosen keeping its properties; solids apart are pieces of it
    (ADR 0032 D5)."""
    document = ctx.document()
    ids = yield from select_objects(ctx, document)
    if not ids:
        return
    done_selecting(ctx, document, ids)
    _combined(
        ctx,
        document,
        document.union_solids(list(ids)),
        tr("Select at least two solids."),
        tr("Nothing would be left."),
    )


def intersect(ctx: CommandContext) -> CommandScript:
    """INTERSECT, AutoCAD's (Spanish INTERSEC): what the solids selected
    share, in the first chosen; nothing changes when they do not overlap
    (ADR 0032 D5)."""
    document = ctx.document()
    ids = yield from select_objects(ctx, document)
    if not ids:
        return
    done_selecting(ctx, document, ids)
    _combined(
        ctx,
        document,
        document.intersect_solids(list(ids)),
        tr("Select at least two solids."),
        tr("The solids do not overlap."),
    )


def subtract(ctx: CommandContext) -> CommandScript:
    """SUBTRACT, AutoCAD's (Spanish DIFERENCIA): the solids to subtract
    from, united, less the solids to subtract, in the first chosen; nothing
    changes when nothing would be left (ADR 0032 D5)."""
    document = ctx.document()
    ctx.message(tr("Select solids to subtract from…"))
    keep = yield from select_objects(ctx, document)
    if not keep:
        return
    done_selecting(ctx, document, keep)
    ctx.message(tr("Select solids to subtract…"))
    cut = yield from select_objects(ctx, document)
    if not cut:
        return
    done_selecting(ctx, document, cut)
    _combined(
        ctx,
        document,
        document.subtract_solids(list(keep), list(cut)),
        tr("Select solids to subtract from and solids to subtract."),
        tr("Nothing would be left."),
    )


#: The 3D commands.
def region(ctx: CommandContext) -> CommandScript:
    """REGION, AutoCAD's (Spanish REGION): a region for each closed loop the
    selected objects make (ADR 0066 D4). Closed polylines and circles are
    loops of their own; lines, arcs and open polylines are chained where
    their ends meet, never where they cross. Each region is on its first
    object's layer; the objects are erased unless DELOBJ is 0. It reports
    as AutoCAD's: the objects rejected, the loops and the regions."""
    document = ctx.document()
    ids = yield from select_objects(ctx, document)
    if not ids:
        return
    done_selecting(ctx, document, ids)
    made, rejected, changes = document.make_regions(list(ids))
    if count := len(rejected):
        if count == 1:
            ctx.message(tr("1 closed, degenerate or unsupported object rejected."))
        else:
            ctx.message(
                tr("{count} closed, degenerate or unsupported objects rejected.", count=count)
            )
    count = len(made)
    if count == 1:
        ctx.message(tr("1 loop extracted."))
        ctx.message(tr("1 Region created."))
    else:
        ctx.message(tr("{count} loops extracted.", count=count))
        ctx.message(tr("{count} Regions created.", count=count))
    if made:
        ctx.session.report(document, changes)


def delobj(ctx: CommandContext) -> CommandScript:
    """DELOBJ, as AutoCAD's system variable: 1 erases the objects REGION
    and EXTRUDE are made from, 0 keeps them (ADR 0066 D4). The drawing keeps
    only which, so AutoCAD's 2 and 3 are taken as 1; its negative values,
    which ask each time, are not taken."""
    document = ctx.document()
    current = 1 if document.delete_objects() else 0
    while True:
        value = yield ctx.number(tr("Enter new value for DELOBJ"), default=current, signed=True)
        if value.is_integer() and 0 <= value <= 3:
            break
        ctx.message(tr("DELOBJ is 0, which keeps the objects, or 1, which erases them."))
    ctx.session.edit(document, lambda doc: doc.set_delete_objects(value > 0))


SOLID_COMMANDS = (
    Command("BOX", box),
    Command("WEDGE", wedge, ("WE",)),
    Command("CYLINDER", cylinder, ("CYL",)),
    Command("CONE", cone),
    Command("SPHERE", sphere),
    Command("TORUS", torus, ("TOR",)),
    Command("EXTRUDE", extrude, ("EXT",)),
    Command("REVOLVE", revolve, ("REV",)),
    Command("UNION", union, ("UNI",)),
    Command("SUBTRACT", subtract, ("SU",)),
    Command("INTERSECT", intersect, ("IN",)),
    Command("MASSPROP", massprop),
    Command("REGION", region, ("REG",)),
    Command("DELOBJ", delobj),
)

__all__ = ["SOLID_COMMANDS", "report"]
