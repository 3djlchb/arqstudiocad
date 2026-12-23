"""A dimension's rows in the Properties palette (ADR 0059 D5, delivery
3c), grouped as AutoCAD groups them: the dimension (its style, overall
scale, measurement, user text, text position and precision), its lines
and arrows, and its text. A radius's or diameter's lines and arrows are
its arrow, its center mark and its line inside (delivery 5c). An angular
one's measurement is in degrees, its precision and angle format DIMADEC
and DIMAUNIT (delivery 6c). Each change
is one undo step and makes the dimension again; a dimension the program
does not make again is shown, not edited."""

import math
from collections.abc import Callable, Sequence

from arqstudiocad.core import CadDimension, CadDocument, CadEntityInfo
from arqstudiocad.i18n import tr
from arqstudiocad.session import Session
from arqstudiocad.ui.number_format import format_number, number_locale, parse_number
from arqstudiocad.ui.property_grid import Choice, Property, Section

VARIES = "__varies__"

#: The arrows the program draws, as a style names them ("" closed filled).
ARROWS = ("", "_CLOSED", "_OPEN", "_ARCHTICK", "_OBLIQUE", "_DOT", "_NONE")
#: Those that can have a color of their own; a block has the one it holds.
COLORED_ARROWS = tuple(name for name in ARROWS if name != "_NONE")


def is_dimension(entity: CadEntityInfo) -> bool:
    return entity.kind.startswith("DIMENSION")


def arrow_name(name: str) -> str:
    """An arrow as AutoCAD's Properties names it, translated."""
    names = {
        "": tr("Closed filled"),
        "_CLOSED": tr("Closed"),
        "_OPEN": tr("Open"),
        "_ARCHTICK": tr("Architectural tick"),
        "_OBLIQUE": tr("Oblique"),
        "_DOT": tr("Dot"),
        "_NONE": tr("No arrow"),
    }
    return names.get(name, name)


def text_above_name(value: int) -> str:
    """DIMTAD as AutoCAD's Properties names it."""
    names = {
        0: tr("Centered"),
        1: tr("Above"),
        2: tr("Outside"),
        3: "JIS",
        4: tr("Below"),
    }
    return names.get(value, str(value))


def text_movement_name(value: int) -> str:
    """DIMTMOVE as AutoCAD's Properties names it."""
    names = {
        0: tr("Keep dim line with text"),
        1: tr("Move text, add leader"),
        2: tr("Move text, no leader"),
    }
    return names.get(value, str(value))


def center_mark_name(kind: int) -> str:
    """DIMCEN's kind as AutoCAD's Properties names it: 0 none, 1 a mark,
    -1 a mark and center lines."""
    names = {0: tr("No mark"), 1: tr("Mark"), -1: tr("Line")}
    return names.get(kind, str(kind))


def _center_kind(size: float) -> int:
    return 0 if size == 0.0 else (1 if size > 0.0 else -1)


def angle_format_name(value: int) -> str:
    """DIMAUNIT ``value``'s name, as AutoCAD's dimension styles name it."""
    names = {
        0: tr("Decimal Degrees"),
        1: tr("Degrees Minutes Seconds"),
        2: tr("Gradians"),
        3: tr("Radians"),
    }
    return names.get(value, str(value))


def _degrees(radians: float) -> str:
    """An angle measured, in degrees with ten significant digits (the
    program's precision on screen)."""
    return number_locale().toString(math.degrees(radians), "g", 10) + "\u00b0"


def _precision(decimals: int) -> str:
    return "0" if decimals <= 0 else "0." + "0" * decimals


def _common[T](values: Sequence[T]) -> T | str:
    first = values[0]
    return first if all(v == first for v in values[1:]) else VARIES


def dimension_sections(document: CadDocument, entities: Sequence[CadEntityInfo]) -> list[Section]:
    """The rows of the selected dimensions, or none when anything else is
    selected too."""
    if not entities or not all(is_dimension(e) for e in entities):
        return []
    found = [document.dimension(e.id) for e in entities]
    dims = [d for d in found if d is not None]
    if len(dims) != len(entities):
        return []
    units = document.units
    editable = all(d.editable for d in dims)

    def common[T](read: Callable[[CadDimension], T]) -> T | str:
        return _common([read(d) for d in dims])

    def length(value: object) -> str:
        return units.length_text(value) if isinstance(value, float) else tr("*Varies*")

    def number(value: object) -> str:
        return format_number(value) if isinstance(value, float) else tr("*Varies*")

    def yes_no(value: object) -> str:
        if value == VARIES:
            return tr("*Varies*")
        return tr("Yes") if value else tr("No")

    def text_row(key: str, name: str, shown: str) -> Property:
        return Property(key, name, shown, editable=editable)

    def choice_row(
        key: str, name: str, value: object, options: Sequence[tuple[str, object]]
    ) -> Property:
        choices = [Choice(label, v) for label, v in options]
        if value == VARIES:
            choices.insert(0, Choice(tr("*Varies*"), VARIES))
        elif all(v != value for _, v in options):
            choices.append(Choice(str(value), value))
        shown = next((c.label for c in choices if c.value == value), str(value))
        if not editable:
            return Property(key, name, shown)
        return Property(key, name, shown, choices=choices, choice_value=value)

    styles = document.dimension_styles()
    style = common(lambda d: d.style)
    text = common(lambda d: d.text)
    position = [_common([d.text_position[i] for d in dims]) for i in (0, 1)]
    angular = [d.angular for d in dims]
    decimals = common(lambda d: d.angle_decimals if d.angular else d.decimals)
    measured = common(lambda d: d.measurement)
    if all(angular):
        shown_measured = _degrees(measured) if isinstance(measured, float) else tr("*Varies*")
    elif any(angular):
        shown_measured = tr("*Varies*")  # an angle and a length
    else:
        shown_measured = length(measured)
    shown_text = tr("*Varies*") if text == VARIES else (text or "")
    general: list[tuple[str, str] | Property] = [
        choice_row("dimension.style", tr("Dim style"), style, [(s, s) for s in styles]),
        text_row("dimension.scale", tr("Dim scale overall"), number(common(lambda d: d.scale))),
        (tr("Measurement"), shown_measured),
        (tr("Associative"), yes_no(common(lambda d: d.associative))),
        text_row("dimension.text", tr("Text override"), shown_text),
        text_row("dimension.text_x", tr("Text pos X"), length(position[0])),
        text_row("dimension.text_y", tr("Text pos Y"), length(position[1])),
    ]
    if all(angular):
        general += [
            choice_row(
                "dimension.angle_format",
                tr("Angle format"),
                common(lambda d: d.angle_format),
                [(angle_format_name(n), n) for n in range(4)],
            ),
            choice_row(
                "dimension.angle_decimals",
                tr("Precision"),
                decimals,
                [(_precision(n), n) for n in range(9)],
            ),
        ]
    elif not any(angular):
        general.append(
            choice_row(
                "dimension.decimals",
                tr("Precision"),
                decimals,
                [(_precision(n), n) for n in range(9)],
            )
        )
    on_off = [(tr("On"), True), (tr("Off"), False)]
    arrows = [(arrow_name(a), a) for a in ARROWS]
    arrow_size = text_row(
        "dimension.arrow_size", tr("Arrow size"), length(common(lambda d: d.arrow_size))
    )
    radial = [d.radial for d in dims]
    lines: list[tuple[str, str] | Property]
    if all(radial):
        lines = [
            choice_row("dimension.arrow1", tr("Arrow"), common(lambda d: d.arrows[0]), arrows),
            arrow_size,
            choice_row(
                "dimension.center_mark_kind",
                tr("Center mark"),
                common(lambda d: _center_kind(d.center_mark)),
                [(center_mark_name(k), k) for k in (0, 1, -1)],
            ),
            text_row(
                "dimension.center_mark_size",
                tr("Center mark size"),
                length(common(lambda d: abs(d.center_mark))),
            ),
            choice_row(
                "dimension.line_inside",
                tr("Dim line inside"),
                common(lambda d: d.line_inside),
                on_off,
            ),
        ]
    elif any(radial):
        lines = [arrow_size]  # what a radius and a linear one share
    else:
        lines = [
            choice_row("dimension.arrow1", tr("Arrow 1"), common(lambda d: d.arrows[0]), arrows),
            choice_row("dimension.arrow2", tr("Arrow 2"), common(lambda d: d.arrows[1]), arrows),
            arrow_size,
            choice_row(
                "dimension.extension_line1",
                tr("Ext line 1"),
                common(lambda d: d.extension_lines[0]),
                on_off,
            ),
            choice_row(
                "dimension.extension_line2",
                tr("Ext line 2"),
                common(lambda d: d.extension_lines[1]),
                on_off,
            ),
        ]
    texts: list[tuple[str, str] | Property] = [
        text_row(
            "dimension.text_height", tr("Text height"), length(common(lambda d: d.text_height))
        ),
        choice_row(
            "dimension.text_above",
            tr("Vertical position"),
            common(lambda d: d.text_above),
            [(text_above_name(n), n) for n in (0, 1)],
        ),
        choice_row(
            "dimension.text_movement",
            tr("Text movement"),
            common(lambda d: d.text_movement),
            [(text_movement_name(n), n) for n in (0, 1, 2)],
        ),
    ]
    return [
        Section("dimension", tr("Dimension"), general),
        Section("dimension_lines", tr("Lines & Arrows"), lines),
        Section("dimension_text", tr("Dimension text"), texts),
    ]


def edit_dimension(
    session: Session, document: CadDocument, ids: Sequence[int], key: str, value: object
) -> None:
    """One dimension row changed for every selected dimension, one undo
    step. A value typed wrong raises ValueError; one the core refuses, a
    CadError: nothing changes."""
    if value == VARIES:
        return
    name = key.removeprefix("dimension.")
    units = document.units
    if name in ("text_x", "text_y"):
        coordinate = units.parse_length(str(value))
        if coordinate is None or not math.isfinite(coordinate):
            raise ValueError(value)
        axis = 0 if name == "text_x" else 1
        with document.group("PROPERTIES") as group:
            for entity_id in ids:
                dim = document.dimension(entity_id)
                if dim is None:
                    continue
                moved = list(dim.text_position)
                moved[axis] = coordinate
                document.set_dimension_grip(entity_id, 4, (moved[0], moved[1]))
        if group.changes is not None:
            session.report(document, group.changes)
        return
    if name in ("center_mark_kind", "center_mark_size"):
        _edit_center_mark(session, document, ids, name, value)
        return
    given: str | float | int | bool | None
    if name == "text":
        given = str(value) or None
    elif name == "scale":
        given = parse_number(str(value))
    elif name in ("text_height", "arrow_size"):
        given = units.parse_length(str(value))
    elif isinstance(value, (str, int, float, bool)):
        given = value  # a choice: a style's name, a number, an arrow, on or off
    else:
        return
    if given is None and name != "text":
        raise ValueError(value)
    if isinstance(given, float) and not math.isfinite(given):
        raise ValueError(value)
    chosen = given
    session.edit(document, lambda doc: doc.set_dimension_property(ids, name, chosen))


def _edit_center_mark(
    session: Session, document: CadDocument, ids: Sequence[int], name: str, value: object
) -> None:
    """A radius's or diameter's center mark, its kind or its size, both
    DIMCEN's: its sign the kind, its size how large. A mark turned on
    from none takes the arrow's size, as a style's starts."""
    size: float | None = None
    if name == "center_mark_size":
        size = document.units.parse_length(str(value))
        if size is None or not math.isfinite(size) or size <= 0.0:
            raise ValueError(value)
    elif value not in (0, 1, -1):
        raise ValueError(value)
    with document.group("PROPERTIES") as group:
        for entity_id in ids:
            dim = document.dimension(entity_id)
            if dim is None:
                continue
            now = dim.center_mark
            if size is not None:
                kind = _center_kind(now) or 1
                chosen = kind * size
            else:
                assert isinstance(value, int)
                chosen = value * (abs(now) or dim.arrow_size)
            document.set_dimension_property([entity_id], "center_mark", chosen)
    if group.changes is not None:
        session.report(document, group.changes)
