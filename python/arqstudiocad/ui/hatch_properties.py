"""A hatch's rows in the Properties palette (ADR 0070 D5, delivery 5c), as the
mockup the maintainer approved on 2026-12-24: one section with only what the
fill of the hatches selected uses, and how much they fill. Each change goes
through :class:`~arqstudiocad.commands.hatch_editing.HatchEditing`, as the
ribbon's, in one undo step.

Read when a hatch is first selected, not at start-up."""

import math
from collections.abc import Callable, Mapping, Sequence
from functools import partial
from typing import Any, Literal

from PySide6.QtCore import QSize
from PySide6.QtGui import QIcon, QPalette
from PySide6.QtWidgets import QApplication

from arqstudiocad.commands.hatch_editing import HatchEditing, pattern_of
from arqstudiocad.commands.hatch_making import filled_size
from arqstudiocad.core import CadColor, CadDocument, CadHatchLook
from arqstudiocad.hatch_patterns import HatchPattern, same_lines
from arqstudiocad.hatch_settings import (
    GRADIENTS,
    MOST_TRANSPARENCY,
    HatchKind,
    HatchSettings,
    Islands,
)
from arqstudiocad.i18n import tr
from arqstudiocad.ui.hatch_fills import fill_icon
from arqstudiocad.ui.number_format import format_number, parse_number
from arqstudiocad.ui.pattern_texts import described, gradient_names
from arqstudiocad.ui.property_grid import Choice, Property, Section

VARIES = "__varies__"
#: Opens the hatch manager.
MANAGE = "__manage__"
#: The pictures of the lists.
PICTURE = QSize(28, 16)
#: How many hatches the area is added up for: it reads all their boundaries.
MOST_AREAS = 500

KINDS: tuple[HatchKind, ...] = ("solid", "gradient", "pattern", "lines")
STYLES: tuple[Islands, ...] = ("normal", "outer", "ignore")

#: Gives a color's list, by the one it has.
type Colors = Callable[[CadColor | str], list[Choice]]
#: Every pattern there is, each with its group.
type Offered = Callable[[], list[tuple[str, HatchPattern]]]


def kind_names() -> dict[HatchKind, str]:
    """What fills a hatch."""
    return {
        "solid": tr("Solid"),
        "gradient": tr("Gradient"),
        "pattern": tr("Pattern"),
        "lines": tr("Lines"),
    }


def island_names() -> dict[Islands, str]:
    """How what is inside an area is filled."""
    return {"normal": tr("Normal"), "outer": tr("Outer"), "ignore": tr("Ignore")}


def palette() -> QPalette:
    """The application's: the theme there is."""
    return QApplication.palette()


def pattern_choice(pattern: HatchPattern) -> Choice:
    icon = fill_icon(HatchSettings(pattern=pattern), PICTURE, palette())
    return Choice(described(pattern), pattern, icon=icon)


def pattern_choices(now: HatchPattern | None, offered: Offered) -> list[Choice]:
    """All of them, the one there is first when it is not one of them, and
    the manager."""
    patterns = list(dict.fromkeys(pattern for _group, pattern in offered()))
    if now is not None:
        # The one there is as the drawing gives it, which may have rounded it.
        name = now.name.upper()
        for n, pattern in enumerate(patterns):
            if pattern.name.upper() == name and same_lines(pattern, now):
                patterns[n] = now
        if now not in patterns:
            patterns.insert(0, now)
    choices = [pattern_choice(pattern) for pattern in patterns]
    return [*choices, Choice(tr("Hatch Manager…"), MANAGE)]


def gradient_choices(colors: tuple[CadColor, CadColor]) -> list[Choice]:
    """The nine figures, in ``colors``."""
    names = gradient_names()

    def icon(figure: str) -> QIcon:
        shown = HatchSettings(kind="gradient", gradient=figure, colors=colors)
        return fill_icon(shown, PICTURE, palette())

    return [
        *(Choice(names[figure], figure, icon=icon(figure)) for figure in GRADIENTS),
        Choice(tr("Hatch Manager…"), MANAGE),
    ]


def hatch_sections(
    document: CadDocument,
    ids: Sequence[int],
    colors: Colors,
    offered: Offered,
    known: Mapping[str, HatchPattern],
) -> tuple[Section, list[tuple[str, str]]] | None:
    """The section of the hatches ``ids``, and the rows of how much they fill;
    None when one of them is not a hatch that can be changed. ``known`` are
    the patterns by their names, in capitals."""
    looks = [look for each in ids if (look := document.hatch_look(each)) is not None]
    if len(looks) != len(ids):
        return None
    return Section("hatch", tr("Hatch"), _rows(document, looks, colors, offered, known)), _areas(
        document, ids
    )


def _areas(document: CadDocument, ids: Sequence[int]) -> list[tuple[str, str]]:
    if len(ids) > MOST_AREAS:
        return []
    each = [document.areas_of_hatch(hatch) for hatch in ids]
    if not all(each):  # one is out of the plan
        return []
    size, unit = filled_size(document, [area for areas in each for area in areas])
    label = tr("Area") if len(ids) == 1 else tr("Total area")
    return [(label, f"{format_number(round(size, 2))} {unit}")]


def _common(looks: Sequence[CadHatchLook], of: Callable[[CadHatchLook], Any]) -> Any:
    """What ``of`` gives for all of ``looks``, or that it varies."""
    first = of(looks[0])
    for look in looks[1:]:
        value = of(look)
        same = first == value
        if isinstance(first, float) and isinstance(value, float):
            same = math.isclose(first, value, rel_tol=1e-9, abs_tol=1e-12)
        if not same:
            return VARIES
    return first


def _listed(key: str, name: str, value: object, choices: list[Choice], **more: Any) -> Property:
    """A row with a list, whose value may vary."""
    if value == VARIES:
        choices = [Choice(tr("*Varies*"), VARIES), *choices]
    shown = next((c.label for c in choices if c.value == value), str(value))
    return Property(f"hatch.{key}", name, shown, choices=choices, choice_value=value, **more)


def _typed(key: str, name: str, value: Any, text: Callable[[Any], str]) -> Property:
    shown = tr("*Varies*") if value == VARIES else text(value)
    return Property(f"hatch.{key}", name, shown, editable=True)


def _yes_no(key: str, name: str, value: object) -> Property:
    return _listed(key, name, value, [Choice(tr("Yes"), True), Choice(tr("No"), False)])


def _rows(
    document: CadDocument,
    looks: Sequence[CadHatchLook],
    colors: Colors,
    offered: Offered,
    known: Mapping[str, HatchPattern],
) -> list[tuple[str, str] | Property]:
    units = document.units
    kinds = {look.kind for look in looks}
    names = kind_names()
    kind = _common(looks, lambda look: look.kind)
    rows: list[tuple[str, str] | Property] = [
        _listed("kind", tr("Fill"), kind, [Choice(names[each], each) for each in KINDS])
    ]

    def common(of: Callable[[CadHatchLook], Any]) -> Any:
        return _common(looks, of)

    def color(key: str, name: str, value: Any, none: bool = False) -> Property:
        first = [Choice(tr("None"), CadColor.none())] if none else []
        own = [c for c in colors(value) if c.value not in _PLAIN]
        return _listed(key, name, value, [*first, *own], accent=True, searchable=True)

    def percent(value: int | None) -> str:
        return tr("ByLayer") if value is None else f"{value} %"

    if kind == "pattern":
        each = [pattern_of(look, document, known) for look in looks]
        now = each[0] if all(pattern == each[0] for pattern in each) else None
        full = partial(pattern_choices, now, offered)
        rows.append(
            _listed(
                "pattern",
                tr("Pattern"),
                VARIES if now is None else now,
                [] if now is None else [pattern_choice(now)],
                fuller=full if now is not None else partial(_varied, full),
            )
        )
    if kind == "gradient":
        gradients = [look.gradient for look in looks if look.gradient is not None]
        first, second = gradients[0][1], gradients[0][2]
        rows += [
            _listed(
                "gradient",
                tr("Figure"),
                common(lambda look: look.gradient[0]),  # type: ignore[index]
                gradient_choices((first, second)),
            ),
            color("first", tr("First color"), common(lambda look: look.gradient[1])),  # type: ignore[index]
            color("second", tr("Second color"), common(lambda look: look.gradient[2])),  # type: ignore[index]
        ]
    if "solid" not in kinds:
        angle = common(lambda look: look.angle)
        rows.append(
            _typed("angle", tr("Angle"), angle, lambda v: units.angle_text(v, direction=False))
        )
    if kind == "pattern":
        rows.append(_typed("scale", tr("Scale"), common(lambda look: look.scale), format_number))
    if kind == "lines":
        rows += [
            _typed("spacing", tr("Spacing"), common(lambda look: look.spacing), units.length_text),
            _yes_no("double", tr("Double"), common(lambda look: look.double)),
        ]
    if kind == "gradient":
        rows.append(_yes_no("centered", tr("Centered"), common(lambda look: look.gradient[3])))  # type: ignore[index]
    lined = kinds <= {"pattern", "lines"}
    if lined:
        behind = common(lambda look: look.background[0] if look.background else CadColor.none())
        rows.append(color("background", tr("Background color"), behind, none=True))
        if all(look.background is not None for look in looks):
            through = common(lambda look: look.background[1])  # type: ignore[index]
            rows.append(
                _typed(
                    "background_transparency",
                    tr("Background transp."),
                    through,
                    lambda v: tr("The hatch's") if v is None else percent(v),
                )
            )
    rows.append(
        _typed("transparency", tr("Transparency"), common(lambda look: look.transparency), percent)
    )
    if lined:
        x, y = common(lambda look: look.origin[0]), common(lambda look: look.origin[1])
        rows.append(_typed("origin.0", tr("Origin X"), x, units.length_text))
        rows.append(_typed("origin.1", tr("Origin Y"), y, units.length_text))
    says = island_names()
    rows.append(
        _listed(
            "islands",
            tr("Islands"),
            common(lambda look: look.islands),
            [Choice(says[each], each) for each in STYLES],
        )
    )
    follows = common(lambda look: look.associative)
    answer = tr("*Varies*") if follows == VARIES else tr("Yes") if follows else tr("No")
    rows.append((tr("Follows boundary"), answer))
    return rows


#: The colors of a list that a gradient or a background cannot have.
_PLAIN = (VARIES, CadColor.by_layer(), CadColor.by_block())


def _varied(full: Callable[[], list[Choice]]) -> list[Choice]:
    return [Choice(tr("*Varies*"), VARIES), *full()]


def edit_hatches(editing: HatchEditing, key: str, value: object) -> str | None:
    """One row of the section changed for all the hatches of ``editing``, one
    undo step. Why it was not, or None; a number typed wrong raises
    ValueError."""
    if value == VARIES:
        return None
    name = key.removeprefix("hatch.")
    if name == "pattern":
        assert isinstance(value, HatchPattern)
        editing.fill_with(value)  # each keeps its scale, if of the same sort
        return None
    if name.startswith("origin."):
        _move_origin(editing, int(name[-1]), _length(editing.document, value))
        return None
    if name in ("first", "second"):
        assert isinstance(value, CadColor)
        which: Literal[0, 1] = 0 if name == "first" else 1
        editing.each(partial(_set_color, which, value), ["colors"])
        return None
    refused, given = _given(editing.document, name, value)
    if refused is None:
        editing.each(lambda settings: setattr(settings, name, given), [name])
    return refused


def _given(document: CadDocument, name: str, value: object) -> tuple[str | None, object]:
    """Why ``value`` cannot be the setting ``name``, and what it is for it."""
    if name == "background":
        assert isinstance(value, CadColor)
        return None, None if value.kind == "none" else value
    if name == "angle":
        angle = document.units.parse_angle(str(value), direction=False)
        if angle is None or not math.isfinite(angle):
            raise ValueError(value)
        return None, angle
    if name in ("scale", "spacing"):
        size = _length(document, value) if name == "spacing" else parse_number(str(value))
        if size is None or not math.isfinite(size):
            raise ValueError(value)
        return (None if size > 0 else larger_than_nothing()), size
    if name in ("transparency", "background_transparency"):
        return percent_typed(str(value))
    return None, value


def larger_than_nothing() -> str:
    return tr("The scale and the spacing must be greater than 0.")


def percent_typed(typed: str) -> tuple[str | None, int | None]:
    """Why a transparency cannot be the one ``typed``, and which it is:
    nothing typed, or the text for it, is that of the layer or the hatch."""
    text = typed.strip().removesuffix("%").strip()
    if text.casefold() in ("", tr("ByLayer").casefold(), tr("The hatch's").casefold()):
        return None, None
    value = parse_number(text)
    if value is None or not math.isfinite(value):
        raise ValueError(typed)
    if not 0 <= value <= MOST_TRANSPARENCY or value != int(value):
        return tr("Type a whole number from 0 to {most}.", most=MOST_TRANSPARENCY), None
    return None, int(value)


def _length(document: CadDocument, value: object) -> float:
    size = document.units.parse_length(str(value))
    if size is None or not math.isfinite(size):
        raise ValueError(value)
    return size


def _set_color(which: Literal[0, 1], color: CadColor, settings: HatchSettings) -> None:
    first, second = settings.colors
    settings.colors = (first, color) if which else (color, second)


def _move_origin(editing: HatchEditing, axis: int, value: float) -> None:
    def move(settings: HatchSettings) -> None:
        assert not isinstance(settings.origin, str)  # as the hatch has it
        x, y = settings.origin
        settings.origin = (x, value) if axis else (value, y)

    editing.each(move, ["origin"])


__all__ = [
    "KINDS",
    "MANAGE",
    "PICTURE",
    "VARIES",
    "edit_hatches",
    "gradient_choices",
    "hatch_sections",
    "kind_names",
    "larger_than_nothing",
    "pattern_choice",
    "pattern_choices",
    "percent_typed",
]
