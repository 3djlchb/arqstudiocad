"""A layout's viewport in the Properties palette (ADR 0072 D4): its scale, in
use or typed, whether it is locked and shows what it has, where it sees the
model from and how, and its place on the paper. Each change is one undo step.
A scale locks what it shows (P2)."""

from collections.abc import Callable, Sequence
from typing import Any

from arqstudiocad.commands.views import BUILT_STYLES, style_titles, view_titles
from arqstudiocad.core import CadChangeSet, CadDocument, CadLayoutViewport
from arqstudiocad.i18n import tr
from arqstudiocad.layout_making import device_text, page_text
from arqstudiocad.layout_viewports import same_scale, scale_text
from arqstudiocad.missing_scales import give_missing, missing_scales
from arqstudiocad.plot_styles import BY_NAME_SUFFIX, PlotStyleLibrary, table_text
from arqstudiocad.session import Session
from arqstudiocad.ui.number_format import parse_number
from arqstudiocad.ui.property_grid import Choice, Property, Section
from arqstudiocad.ui.view_cube import PRESET_DIRECTIONS
from arqstudiocad.ui.view_turn import same, unit

VARIES = "__varies__"
#: A scale that is none of those in use, and a view that is none's.
CUSTOM = "__custom__"
#: The row whose double click gives the annotations left out the scale.
GIVE_SCALE = "viewport.give_scale"


def _common(viewports: Sequence[CadLayoutViewport], of: Callable[[CadLayoutViewport], Any]) -> Any:
    values = [of(viewport) for viewport in viewports]
    return values[0] if all(value == values[0] for value in values) else VARIES


def viewports_of(document: CadDocument, ids: Sequence[int]) -> list[CadLayoutViewport] | None:
    """Those of the sheet in front; None when one is no viewport of it. The
    object a viewport is clipped to goes with it, and is not said."""
    front = document.front_layout
    if front is None:
        return None
    found = {viewport.id: viewport for viewport in document.layout_viewports(front)}
    edges = {found[each].boundary for each in ids if each in found}
    ids = [each for each in ids if each not in edges]
    return [found[each] for each in ids] if all(each in found for each in ids) else None


def _listed(key: str, name: str, value: object, choices: list[Choice]) -> Property:
    if value == VARIES:
        choices = [Choice(tr("*Varies*"), VARIES), *choices]
    shown = next((choice.label for choice in choices if choice.value == value), "")
    return Property(f"viewport.{key}", name, shown, choices=choices, choice_value=value)


def _yes_no(key: str, name: str, value: object) -> Property:
    return _listed(key, name, value, [Choice(tr("Yes"), True), Choice(tr("No"), False)])


def _direction_name(viewport: CadLayoutViewport) -> str:
    """The preset view it is seen in; none's when turned or in perspective."""
    if viewport.perspective or viewport.view_twist:
        return CUSTOM
    seen = unit(viewport.view_direction)
    return next((name for name, at in PRESET_DIRECTIONS.items() if same(unit(at), seen)), CUSTOM)


def _plot_styles(name: str, tables: PlotStyleLibrary) -> Property:
    """The sheet's plot style table, one of those there are (ADR 0074 D2)."""
    names = tables.names()
    known = {each.casefold(): each for each in names}
    choices = [Choice(table_text(""), ""), *(Choice(each, each) for each in names)]
    value = known.get(name.strip().casefold(), name)
    if value and value not in names:
        found = tables.state(name) == "found"
        shown = name if found else tr("{name} (not found)", name=name)
        if name.casefold().endswith(BY_NAME_SUFFIX):
            shown = tr("{name} (not used yet)", name=name)
        choices.insert(1, Choice(shown, value))
    label = next(choice.label for choice in choices if choice.value == value)
    return Property(
        "sheet.plot_styles", tr("Plot styles"), label, choices=choices, choice_value=value
    )


def sheet_section(document: CadDocument, tables: PlotStyleLibrary) -> Section:
    """The layout in front: its name, which may be written, and its page, as
    PAGESETUP says it (ADR 0072 D6)."""
    layout = next(each for each in document.layouts if each.id == document.front_layout)
    page = tr("without a paper") if layout.paper_size is None else page_text(layout.paper_size)
    return Section(
        "sheet",
        tr("Layout"),
        [
            Property("sheet.name", tr("Name"), layout.name, editable=True),
            (tr("Paper"), page),
            (tr("Printer"), device_text(layout.printer)),
            _plot_styles(layout.plot_styles, tables),
            (tr("Viewports"), str(len(document.layout_viewports(layout.id)))),
        ],
    )


def viewport_sections(
    document: CadDocument, viewports: Sequence[CadLayoutViewport]
) -> list[Section]:
    """How they show the model, and their place."""
    units = document.units

    def usual(viewport: CadLayoutViewport) -> object:
        scales = document.usual_scales()
        return next((s for _, s in scales if same_scale(s, viewport.reduction)), CUSTOM)

    scale = _common(viewports, usual)
    scales = [Choice(name, reduction) for name, reduction in document.usual_scales()]
    if scale == CUSTOM:
        scales.insert(0, Choice(tr("Custom"), CUSTOM))
    typed = _common(viewports, lambda viewport: scale_text(document, viewport))
    direction = _common(viewports, _direction_name)
    views = [Choice(title.replace("&", ""), name) for name, title in view_titles().items()]
    if direction == CUSTOM:
        views.insert(0, Choice(tr("Custom"), CUSTOM))
    style = _common(viewports, lambda viewport: viewport.visual_style)
    styles = [
        Choice(title, name)
        for name, title in style_titles().items()
        if name in BUILT_STYLES or name == style
    ]
    sides = {
        name: _common(viewports, of)
        for name, of in {
            "x": lambda viewport: viewport.center[0],
            "y": lambda viewport: viewport.center[1],
            "width": lambda viewport: viewport.width,
            "height": lambda viewport: viewport.height,
        }.items()
    }
    labels = {
        "x": tr("Center X"),
        "y": tr("Center Y"),
        "width": tr("Width"),
        "height": tr("Height"),
    }
    # One clipped to an object has that object's size.
    free = all(viewport.boundary is None for viewport in viewports)
    clipped = _common(viewports, lambda viewport: viewport.boundary is not None)
    said = {True: tr("Yes"), False: tr("No")}.get(clipped, tr("*Varies*"))

    def side(name: str) -> str:
        value = sides[name]
        return tr("*Varies*") if value == VARIES else units.length_text(value)

    annotations = _annotations(document, viewports)
    return [
        Section(
            "viewport",
            tr("View"),
            [
                _listed("scale", tr("Standard scale"), scale, scales),
                Property(
                    "viewport.custom",
                    tr("Custom scale"),
                    tr("*Varies*") if typed == VARIES else str(typed),
                    editable=True,
                ),
                _yes_no("locked", tr("View locked"), _common(viewports, lambda v: v.locked)),
                _yes_no("on", tr("Show content"), _common(viewports, lambda v: v.on)),
                _listed("view", tr("View from"), direction, views),
                _listed("style", tr("Visual style"), style, styles),
                (tr("Clipped"), said),
            ],
        ),
        *([] if annotations is None else [annotations]),
        Section(
            "geometry",
            tr("Geometry"),
            [
                Property(f"viewport.{name}", label, side(name), editable=free or name in ("x", "y"))
                for name, label in labels.items()
            ],
        ),
    ]


def _annotations(document: CadDocument, viewports: Sequence[CadLayoutViewport]) -> Section | None:
    """The scale of the annotations seen through it, how many have it, and
    how many do not and are not seen (ADR 0073 D4); None for several, or
    where there are none."""
    if len(viewports) != 1 or not document.annotations.exist:
        return None
    seen = document.annotations.through(viewports[0].id)
    left_out = len(seen.lacking) + seen.unable
    without: tuple[str, str] | Property = (tr("Without it, not seen"), str(left_out))
    if seen.lacking and seen.listed:
        without = Property(
            GIVE_SCALE,
            tr("Without it, not seen"),
            tr(
                "{count}: double-click to add {scale}",
                count=str(left_out),
                scale=seen.scale.name,
            ),
            dialog=True,
        )
    return Section(
        "viewport_annotations",
        tr("Annotations"),
        [(tr("Scale"), seen.scale.name), (tr("With it"), str(seen.shown)), without],
    )


def edit_viewports(
    session: Session,
    document: CadDocument,
    viewports: Sequence[CadLayoutViewport],
    key: str,
    value: object,
    scale_to: Callable[[float], None],
) -> str | None:
    """Does what row ``key`` says to them; returns what is to be said: why
    not, if refused.
    ``scale_to`` gives them a scale."""
    name = key.removeprefix("viewport.")
    ids = [viewport.id for viewport in viewports]

    def edit(operation: Callable[[CadDocument], CadChangeSet]) -> None:
        session.edit(document, operation)

    if key == GIVE_SCALE:
        missing = missing_scales(document, ids)
        if missing is not None:
            return give_missing(session, document, missing, missing.lacking)
        return None
    if value in (VARIES, CUSTOM):
        return None
    if name == "scale" and isinstance(value, float):
        scale_to(value)
    elif name == "custom":
        reduction = document.parse_scale(str(value))
        if reduction is None:
            return tr("{text} is not a scale.", text=value)
        scale_to(reduction)
    elif name == "locked":
        edit(lambda d: d.change_viewports(ids, locked=bool(value)))
    elif name == "on":
        edit(lambda d: d.change_viewports(ids, on=bool(value)))
    elif name == "view" and isinstance(value, str):
        edit(lambda d: d.change_viewports(ids, direction=PRESET_DIRECTIONS[value]))
    elif name == "style" and isinstance(value, str):
        edit(lambda d: d.change_viewports(ids, visual_style=value))
    elif name in ("x", "y", "width", "height"):
        number = document.units.parse_length(str(value))
        if number is None:
            number = parse_number(str(value))
        if number is None:
            return tr("{text} is not a number.", text=value)
        if name in ("width", "height") and number <= 0:
            return tr("The viewport needs a width and a height.")
        _place(session, document, viewports, name, number)
    return None


def _place(
    session: Session,
    document: CadDocument,
    viewports: Sequence[CadLayoutViewport],
    name: str,
    number: float,
) -> None:
    """Moves them, or gives them a size about their center: one undo step."""
    document.begin_group("MVIEW")
    try:
        for viewport in viewports:
            (x, y), width, height = viewport.center, viewport.width, viewport.height
            if name in ("x", "y"):
                by = (number - x, 0.0) if name == "x" else (0.0, number - y)
                session.report(document, document.move_entities([viewport.id], by))
                continue
            width, height = (number, height) if name == "width" else (width, number)
            frame = ((x - width / 2, y - height / 2), (x + width / 2, y + height / 2))
            session.report(document, document.change_viewports([viewport.id], frame=frame))
    finally:
        document.end_group()
