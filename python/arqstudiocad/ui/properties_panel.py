"""The drawing and selected-entity properties panel (ADR 0016, D10). With
references of one block selected, its Block data group shows and edits
the block definition's budget data (ADR 0027 step 5); with dimensions,
their style, text and main overrides (ADR 0059 D5); with hatches, what
fills them (ADR 0070 D5); with annotations, their scales (ADR 0073 D6)."""

import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import replace
from typing import TYPE_CHECKING, Any, Literal

from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QDockWidget, QMessageBox, QWidget

from arqstudiocad.block_codes import code_problem, held_data, without_code
from arqstudiocad.core import (
    CadArc,
    CadBlockData,
    CadCircle,
    CadColor,
    CadDocument,
    CadEllipse,
    CadEntityInfo,
    CadError,
    CadLayerInfo,
    CadLine,
    CadSpline,
    CadText,
    CadUnits,
    CadValueList,
)
from arqstudiocad.currencies import format_amount, parse_amount, register_of
from arqstudiocad.events import CommandMessage, DocumentChanged, Event, SelectionChanged
from arqstudiocad.i18n import tr
from arqstudiocad.plot_styles import PlotStyleLibrary
from arqstudiocad.session import Session
from arqstudiocad.ui import text_dialog
from arqstudiocad.ui.annotative_properties import (
    SCALES,
    annotation_scales_of,
    annotative_section,
    edit_annotative,
    set_text_height,
)
from arqstudiocad.ui.color_picker import (
    ColorPickerDialog,
    color_name,
    recent_colors,
    remember_color,
)
from arqstudiocad.ui.dimension_properties import dimension_sections, edit_dimension
from arqstudiocad.ui.event_bridge import QtEventBridge
from arqstudiocad.ui.layers_panel import LINEWEIGHTS, lineweight_label
from arqstudiocad.ui.linetype_preview import linetype_preview
from arqstudiocad.ui.number_format import format_number, parse_number
from arqstudiocad.ui.property_grid import EDIT_IN_DIALOG, Choice, Property, PropertyGrid, Section
from arqstudiocad.ui.table_properties import (
    cell_sections,
    cells_caption,
    edit_cells,
    edit_tables,
    table_section,
)
from arqstudiocad.ui.table_tools import TableTools
from arqstudiocad.value_lists import (
    FIELDS,
    field_name,
    lists_by_field,
    spelled,
    value_above,
    write_data,
)

if TYPE_CHECKING:
    from arqstudiocad.commands.hatch_editing import HatchEditing
    from arqstudiocad.hatch_patterns import HatchPattern
    from arqstudiocad.hatch_settings import Filling

_VARIES = "__varies__"
_PICK_COLOR = "__pick_color__"

#: The AutoCAD release that introduced each drawing format.
RELEASES = {
    "AC1009": "R12",
    "AC1012": "R13",
    "AC1014": "R14",
    "AC1015": "2000",
    "AC1018": "2004",
    "AC1021": "2007",
    "AC1024": "2010",
    "AC1027": "2013",
    "AC1032": "2018",
}


def version_text(code: str) -> str:
    """``AC1032`` → ``AutoCAD 2018 (AC1032)``; an unknown code as it is."""
    release = RELEASES.get(code)
    return code if release is None else tr("AutoCAD {release} ({code})", release=release, code=code)


def drawing_properties(document: CadDocument) -> list[Section]:
    """The sections the panel shows for ``document``."""
    bounds = document.get_bounds()
    units = document.units
    extents = (
        "—"
        if bounds is None
        else tr(
            "{width} x {height}",
            width=units.length_text(bounds.width),
            height=units.length_text(bounds.height),
        )
    )
    path = document.path
    return [
        Section(
            "general",
            tr("General"),
            [
                (tr("Name"), document.name),
                (tr("File"), tr("(not saved)") if path is None else str(path)),
                (tr("Format"), version_text(document.version)),
                (tr("Unsaved changes"), tr("Yes") if document.is_modified else tr("No")),
            ],
        ),
        Section(
            "contents",
            tr("Contents"),
            [
                (tr("Entities"), str(document.entity_count)),
                (tr("Layers"), str(len(document.get_layers(count_objects=False)))),
                (tr("Current layer"), document.current_layer.name),
                # What is drawn next takes them (CELTYPE, CELTSCALE).
                _linetype_choice(
                    document,
                    "current_linetype",
                    tr("Current linetype"),
                    document.current_linetype,
                    document.current_layer,
                ),
                Property(
                    "current_linetype_scale",
                    tr("Current linetype scale"),
                    format_number(document.current_linetype_scale),
                    editable=True,
                ),
            ],
        ),
        Section("geometry", tr("Geometry"), [(tr("Extents"), extents)]),
    ]


def selection_properties(
    document: CadDocument,
    entity_ids: Sequence[int],
    currency: str | None = None,
    spline_point: int = 0,
    patterns: "Callable[[], list[tuple[str, HatchPattern]]]" = lambda: [],
    scaled: bool = True,
) -> tuple[str, list[Section]]:
    """Builds editable properties for the selected entities; ``currency``
    is the one a block's new cost will use, as chosen before it is typed;
    ``spline_point`` the fit point or vertex of one spline shown;
    ``patterns``, those a hatch can have, each with its group; ``scaled``
    is whether annotations have scales there, not so in the block editor."""
    if len(entity_ids) > 1 and document.front_layout is not None:
        # A viewport clipped to an object is one thing with it (ADR 0072 D4).
        chosen = set(entity_ids)
        edges = {e for viewport, e in document.clipped_viewports() if viewport in chosen}
        entity_ids = [each for each in entity_ids if each not in edges]
    entities = document.get_entities(entity_ids)
    if not entities:
        return tr("Drawing"), drawing_properties(document)

    kinds = {entity.kind for entity in entities}
    count = len(entities)
    if len(kinds) == 1:
        kind = _kind_name(entities[0].kind)
        caption = kind if count == 1 else tr("{kind} ({count})", kind=kind, count=count)
    else:
        caption = tr("*Varies* ({count})", count=count)

    # Names and ids only: counting each layer's objects goes through the
    # whole drawing, on every change of the selection.
    layers = document.get_layers(count_objects=False)
    layer_names = [entity.layer for entity in entities]
    layer_value = _common(layer_names)
    selected_layer = next((layer.id for layer in layers if layer.name == layer_value), _VARIES)
    selected_layer_info = next((layer for layer in layers if layer.id == selected_layer), None)
    layer_choices = [Choice(tr("*Varies*"), _VARIES)] if selected_layer == _VARIES else []
    layer_choices.extend(Choice(layer.name, layer.id) for layer in layers)

    colors = [entity.color for entity in entities]
    selected_color = _common(colors)
    color_choices = _color_choices(
        selected_color,
        None if selected_layer_info is None else selected_layer_info.color,
    )
    color_label = (
        _color_label(selected_color) if isinstance(selected_color, CadColor) else tr("*Varies*")
    )
    hatches = _hatch_sections(document, entities, patterns) if kinds == {"HATCH"} else None
    general: list[tuple[str, str] | Property] = [
        (tr("Kind"), _kind_name(entities[0].kind) if len(kinds) == 1 else tr("*Varies*")),
        _linetype_property(document, entities, selected_layer_info),
        Property(
            "linetype_scale",
            tr("Linetype scale"),
            _number_text(_common([entity.linetype_scale for entity in entities])),
            editable=True,
        ),
        _lineweight_property(entities),
        Property(
            "layer",
            tr("Layer"),
            str(layer_value) if layer_value != _VARIES else tr("*Varies*"),
            choices=layer_choices,
            choice_value=selected_layer,
        ),
        Property(
            "color",
            tr("Color"),
            color_label,
            choices=color_choices,
            choice_value=selected_color,
            accent=True,
            searchable=True,
        ),
    ]
    if hatches is not None and any(
        isinstance(row, Property) and row.key == "hatch.gradient" for row in hatches[0].rows
    ):
        general.pop()  # a gradient has its two
    tables = kinds == {"ACAD_TABLE"}
    # A table's rows and columns are in its own section, to be changed.
    own = {"Columns", "Rows"} if tables else set()
    detail_maps = [
        {name: value for name, value in entity.details if name not in own} for entity in entities
    ]
    detail_names = list(dict.fromkeys(name for details in detail_maps for name in details))
    detail_labels = {
        "Block name": tr("Block name"),
        "Insertion point": tr("Insertion point"),
        "Scale": tr("Scale"),
        "Rotation": tr("Rotation"),
        "Attributes": tr("Attributes"),
        "Columns": tr("Columns"),
        "Rows": tr("Rows"),
        "Vertices": tr("Vertices"),
        "Closed": tr("Closed"),
        "Constant width": tr("Constant width"),
        "Thickness": tr("Thickness"),
    }
    for name in detail_names:
        value = _common([details.get(name, _VARIES) for details in detail_maps])
        general.append((detail_labels.get(name, name), _metadata_text(value)))

    sections = [Section("general", tr("General"), general)]
    sections.extend(dimension_sections(document, entities))
    if tables:
        sections.append(table_section(document, entity_ids))
    if kinds == {"VIEWPORT"}:
        # Not at start-up: it comes with the first viewport selected.
        from arqstudiocad.ui.viewport_properties import viewport_sections, viewports_of

        viewports = viewports_of(document, entity_ids)
        if viewports is not None:
            sections.extend(viewport_sections(document, viewports))
            return caption, sections
    if hatches is not None:
        sections.append(hatches[0])
    block = selected_block(document, entities)
    if block is not None:
        sections.append(block_data_section(document, block, currency))
    held = annotation_scales_of(document, entities) if scaled else None
    texts = [entity.text for entity in entities]
    if all(text is not None for text in texts):
        # The height of annotative ones is said with their scales.
        plain = held is None or len(held.annotative) < count
        known = [text for text in texts if text is not None]
        sections.append(_text_section(known, document.units, height=plain))
    if held is not None:
        sections.append(annotative_section(document, held, entities))
    geometries = [entity.geometry for entity in entities]
    geometry_type = type(geometries[0])
    if (
        len(kinds) == 1
        and all(type(geometry) is geometry_type for geometry in geometries)
        and isinstance(geometries[0], (CadLine, CadCircle, CadArc, CadEllipse))
    ):
        sections.append(_geometry_section(entities, geometries, document.units))
    elif len(kinds) == 1 and all(isinstance(g, CadSpline) for g in geometries):
        sections.append(_spline_section(document, entities, spline_point))
    else:
        extent = _extent_section(entities, document.units)
        areas = [] if hatches is None else hatches[1]
        sections.append(replace(extent, rows=[*areas, *extent.rows]))
    return caption, sections


def _hatch_sections(
    document: CadDocument,
    entities: Sequence[CadEntityInfo],
    patterns: "Callable[[], list[tuple[str, HatchPattern]]]",
) -> tuple[Section, list[tuple[str, str]]] | None:
    """What the hatches are filled with, and the rows of how much; None when
    one of them cannot be changed."""
    # Not at start-up: they come with the first hatch selected.
    from arqstudiocad.hatch_patterns import bundled_patterns
    from arqstudiocad.ui.hatch_properties import hatch_sections

    known = {pattern.name.upper(): pattern for pattern in bundled_patterns()}
    ids = [entity.id for entity in entities]
    return hatch_sections(document, ids, _color_choices, patterns, known)


def _knots_name(knots: str | None) -> str:
    names = {"chord": tr("Chord"), "square_root": tr("Square root"), "uniform": tr("Uniform")}
    return names.get(knots or "", "")


def _spline_section(
    document: CadDocument, entities: Sequence[CadEntityInfo], point: int
) -> Section:
    """A spline's rows, as AutoCAD's (ADR 0043 D4): its method, degree,
    closing and knots, and its length, shown; one spline's fit point or
    control vertex, chosen by its number, its coordinates editable as its
    grip is."""
    units = document.units
    splines = [document.spline(entity.id) for entity in entities]
    shown = [s for s in splines if s is not None]
    rows: list[tuple[str, str] | Property] = []

    def text(values: list[str]) -> str:
        value = _common(values)
        return tr("*Varies*") if value == _VARIES else value

    fitted = [s.fit_points != [] for s in shown]
    rows.append((tr("Method"), text([tr("Fit") if f else tr("CV") for f in fitted])))
    rows.append((tr("Degree"), _number_text(_common([float(s.degree) for s in shown]))))
    rows.append((tr("Closed"), text([tr("Yes") if s.is_closed else tr("No") for s in shown])))
    if shown and all(fitted):
        rows.append((tr("Knots"), text([_knots_name(s.knots_method) for s in shown])))
    if len(shown) == 1:
        spline = shown[0]
        points = spline.fit_points or spline.vertices
        index = min(max(point, 0), len(points) - 1)
        label = tr("Fit point") if spline.fit_points else tr("Control vertex")
        rows.append(
            Property(
                "spline.point",
                label,
                str(index + 1),
                choices=[Choice(str(i + 1), i) for i in range(len(points))],
                choice_value=index,
            )
        )
        for name, axis in (("X", 0), ("Y", 1)):
            rows.append(
                Property(
                    f"spline.{axis}",
                    tr(name),
                    units.length_text(points[index][axis]),
                    editable=True,
                )
            )
    rows.append((tr("Length"), _length_text(units, _common([s.length for s in shown]))))
    elevations = [entity.elevation for entity in entities]
    if elevations and all(elevation is not None for elevation in elevations):
        rows.append((tr("Elevation"), _length_text(units, _common(elevations))))
    return Section("geometry", tr("Geometry"), rows)


def selected_block(document: CadDocument, entities: Sequence[CadEntityInfo]) -> str | None:
    """The block every entity is a reference of, as the drawing spells it,
    when there is one and INSERT can place it."""
    blocks = {dict(e.details).get("Block name") for e in entities}
    if len(blocks) != 1:
        return None
    (block,) = blocks
    if not isinstance(block, str):
        return None
    return next((n for n in document.block_names if n.casefold() == block.casefold()), None)


def _clear_row() -> Property:
    """Clears the block's data on a double click, confirmed first."""
    return Property(
        "block_data.clear", tr("Clear block data"), tr("Double-click to clear."), dialog=True
    )


def _listed_row(lists: Mapping[str, CadValueList], name: str, data: CadBlockData) -> Property:
    """A field of the block data: typed, or a dropdown of its list (ADR
    0060 D6), with the value the block has though the list lacks it, and
    only those that go under the one above; where the list takes others, one
    may be typed too."""
    from arqstudiocad.ui.block_data_dialog import list_choices

    values, text = lists.get(name), str(getattr(data, name))
    key, title = f"block_data.{name}", field_name(name)
    if values is None:
        return Property(key, title, text, editable=True)
    above = value_above(lists, name, lambda each: getattr(data, each))
    choices = [Choice(label, value) for label, value in list_choices(values, above)]
    held = spelled(values, text, above) if text else ""
    if held is None:
        shown = text if values.others else tr("{value} (not in the list)", value=text)
        choices.append(Choice(shown, text))
        held = text
    return Property(key, title, text, choices=choices, choice_value=held, typed=values.others)


def block_data_section(document: CadDocument, name: str, currency: str | None = None) -> Section:
    """Block ``name``'s budget data, every field editable and optional
    (ADR 0027 step 5): it belongs to the definition, so a change applies to
    every reference. The cost is shown and typed in its currency's format;
    ``currency`` is the one a new cost will use (the principal by default)."""
    applies = (tr("Applies to"), tr("Every reference of {name}", name=name))
    try:
        data = document.block_data(name) or CadBlockData()
    except CadError:
        return Section(
            "block_data",
            tr("Block data"),
            [
                applies,
                (tr("Data"), tr("Cannot be read")),
                _clear_row(),
            ],
        )
    lists = lists_by_field(document)
    register = register_of(document)
    code = data.currency or currency or register.principal
    choices = [
        Choice(f"{c.code} ({c.symbol})" if c.symbol else c.code, c.code)
        for c in register.currencies
        if c.is_active
    ]
    if all(choice.value != code for choice in choices):
        choices.append(Choice(tr("{code} (not active)", code=code), code))
    shown = next(choice.label for choice in choices if choice.value == code)
    cost = format_amount(data.cost, *register.format_of(code)) if data.cost is not None else ""
    rows: list[tuple[str, str] | Property] = [
        applies,
        Property("block_data.code", tr("Code"), data.code, editable=True),
        *(_listed_row(lists, name, data) for name in FIELDS),
        Property("block_data.cost", tr("Cost"), cost, editable=True),
        Property("block_data.currency", tr("Currency"), shown, choices=choices, choice_value=code),
    ]
    if without_code(data) != CadBlockData():
        rows.append(_clear_row())
    return Section("block_data", tr("Block data"), rows)


def _geometry_section(
    entities: Sequence[CadEntityInfo], geometries: Sequence[object], units: CadUnits
) -> Section:
    """A line's, circle's, arc's or ellipse's rows: lengths and angles in
    the drawing's units with its precision (ADR 0053 D4), as AutoCAD's
    Properties palette shows them; ratios as numbers, and areas too but
    in decimal or scientific units."""
    first = geometries[0]
    rows: list[tuple[str, str] | Property] = []

    def numeric(
        key: str, label: str, values: Sequence[float], *, editable: bool, kind: str = "length"
    ) -> None:
        value = _common(values)
        rows.append(
            Property(
                key,
                tr(label),
                _value_text(units, value, kind),
                editable=editable,
            )
        )

    if isinstance(first, CadLine):
        lines = [geometry for geometry in geometries if isinstance(geometry, CadLine)]
        for name, index in (("Start X", 0), ("Start Y", 1), ("End X", 0), ("End Y", 1)):
            end = "start" if name.startswith("Start") else "end"
            numeric(
                f"geometry.{end}.{index}",
                name,
                [getattr(line, end)[index] for line in lines],
                editable=True,
            )
        numeric("length", "Length", [line.length for line in lines], editable=False)
    elif isinstance(first, CadCircle):
        circles = [geometry for geometry in geometries if isinstance(geometry, CadCircle)]
        for name, index in (("Center X", 0), ("Center Y", 1)):
            numeric(
                f"geometry.center.{index}",
                name,
                [circle.center[index] for circle in circles],
                editable=True,
            )
        numeric("geometry.radius", "Radius", [circle.radius for circle in circles], editable=True)
        numeric(
            "circumference",
            "Circumference",
            [circle.length for circle in circles],
            editable=False,
        )
        numeric(
            "area",
            "Area",
            [math.pi * circle.radius**2 for circle in circles],
            editable=False,
            kind="area",
        )
    elif isinstance(first, CadArc):
        arcs = [geometry for geometry in geometries if isinstance(geometry, CadArc)]
        for name, index in (("Center X", 0), ("Center Y", 1)):
            numeric(
                f"geometry.center.{index}",
                name,
                [arc.center[index] for arc in arcs],
                editable=True,
            )
        numeric("geometry.radius", "Radius", [arc.radius for arc in arcs], editable=True)
        for name in ("start_angle", "end_angle"):
            numeric(
                f"geometry.{name}",
                "Start angle" if name == "start_angle" else "End angle",
                [getattr(arc, name) for arc in arcs],
                editable=True,
                kind="direction",
            )
        numeric("length", "Length", [arc.length for arc in arcs], editable=False)
        numeric(
            "delta",
            "Delta angle",
            [_arc_sweep(arc) for arc in arcs],
            editable=False,
            kind="size",
        )
        numeric(
            "area",
            "Area",
            [0.5 * arc.radius**2 * _arc_sweep(arc) for arc in arcs],
            editable=False,
            kind="area",
        )
    elif isinstance(first, CadEllipse):
        _ellipse_rows([g for g in geometries if isinstance(g, CadEllipse)], numeric)
    elevations = [entity.elevation for entity in entities]
    if elevations and all(elevation is not None for elevation in elevations):
        rows.append((tr("Elevation"), _length_text(units, _common(elevations))))
    return Section("geometry", tr("Geometry"), rows)


def _text_section(texts: Sequence[CadText], units: CadUnits, height: bool = True) -> Section:
    """Content, ``height`` when it goes here and rotation, editable where
    the core allows it (ADR 0022); the rest is shown."""
    sizes = all(text.sizes_editable for text in texts)
    content = _common([text.content for text in texts])
    editable = all(text.content_editable for text in texts)
    multiline = any(text.is_multiline for text in texts)
    shown = content if isinstance(content, str) and content != _VARIES else tr("*Varies*")
    rows: list[tuple[str, str] | Property] = [
        Property(
            "text.content",
            tr("Contents"),
            # Paragraphs on one row; a double click edits them in a window.
            shown.replace("\n", " ¶ "),
            editable=editable and not multiline,
            dialog=editable and multiline,
        ),
        *(
            [
                Property(
                    "text.height",
                    tr("Height"),
                    _length_text(units, _common([text.height for text in texts])),
                    editable=sizes,
                )
            ]
            if height
            else []
        ),
        Property(
            "text.rotation",
            tr("Rotation"),
            _angle_text(units, _common([text.rotation for text in texts])),
            editable=sizes,
        ),
        (tr("Style"), _metadata_text(_common([text.style for text in texts]))),
        (
            tr("Justification"),
            _metadata_text(_common([justification_name(text.justification) for text in texts])),
        ),
        (tr("Width factor"), _number_text(_common([text.width_factor for text in texts]))),
        *(
            [(tr("Width"), _length_text(units, _common([text.width for text in texts])))]
            if multiline
            else []
        ),
        (
            tr("Oblique angle"),
            _angle_text(units, _common([text.oblique for text in texts]), direction=False),
        ),
    ]
    return Section("text", tr("Text"), rows)


def justification_name(name: str) -> str:
    """A text justification as AutoCAD names it, translated."""
    names = {
        "Left": tr("Left"),
        "Center": tr("Center"),
        "Right": tr("Right"),
        "Aligned": tr("Aligned"),
        "Middle": tr("Middle"),
        "Fit": tr("Fit"),
        "TopLeft": tr("Top left"),
        "TopCenter": tr("Top center"),
        "TopRight": tr("Top right"),
        "MiddleLeft": tr("Middle left"),
        "MiddleCenter": tr("Middle center"),
        "MiddleRight": tr("Middle right"),
        "BottomLeft": tr("Bottom left"),
        "BottomCenter": tr("Bottom center"),
        "BottomRight": tr("Bottom right"),
    }
    return names.get(name, name)


def _extent_section(entities: Sequence[CadEntityInfo], units: CadUnits) -> Section:
    bounds = [entity.bounds for entity in entities]
    if any(bound is None for bound in bounds):
        value = tr("*Varies*")
    else:
        sizes = [
            (units.length_text(bound.width), units.length_text(bound.height))
            for bound in bounds
            if bound is not None
        ]
        width = _common([size[0] for size in sizes])
        height = _common([size[1] for size in sizes])
        value = (
            tr("*Varies*")
            if width == _VARIES or height == _VARIES
            else tr("{width} x {height}", width=width, height=height)
        )
    elevation = _common([entity.elevation for entity in entities])
    rows: list[tuple[str, str]] = [(tr("Extents"), value)]
    if any(entity.elevation is not None for entity in entities):
        rows.append((tr("Elevation"), _length_text(units, elevation)))
    return Section("geometry", tr("Geometry"), rows)


def _color_choices(
    selected: CadColor | str, by_layer_color: CadColor | None = None
) -> list[Choice]:
    choices: list[Choice] = []
    if selected == _VARIES:
        choices.append(Choice(tr("*Varies*"), _VARIES))
    current = selected if isinstance(selected, CadColor) else None
    by_layer = CadColor.by_layer()
    by_block = CadColor.by_block()
    choices.append(
        Choice(
            _color_label(by_layer),
            by_layer,
            (by_layer_color or by_layer).display_rgb(),
        )
    )
    choices.append(Choice(_color_label(by_block), by_block, by_block.display_rgb()))

    recent = list(recent_colors())
    recent_values = [color for color in recent if color.index not in range(1, 10)]
    if current is not None and current.kind in {"index", "rgb"} and current not in recent_values:
        recent_values.insert(0, current)
    shown = [CadColor.from_index(index) for index in range(1, 10)]
    shown.extend(color for color in recent_values if color not in shown)
    choices.extend(Choice(_color_label(color), color, color.display_rgb()) for color in shown)
    choices.append(Choice(tr("More colors…"), _PICK_COLOR))
    return choices


def _color_label(color: CadColor) -> str:
    if color.kind == "bylayer":
        return tr("ByLayer")
    if color.kind == "byblock":
        return tr("ByBlock")
    if color.kind == "none":
        return tr("None")
    return color_name(color)


def _kind_name(kind: str) -> str:
    names = {
        "LINE": tr("Line"),
        "CIRCLE": tr("Circle"),
        "ARC": tr("Arc"),
        "ELLIPSE": tr("Ellipse"),
        "TEXT": tr("Text"),
        "MTEXT": tr("Multiline text"),
        "DIMENSION_LINEAR": tr("Rotated dimension"),
        "DIMENSION_ALIGNED": tr("Aligned dimension"),
        "ACAD_TABLE": tr("Table"),
        "HATCH": tr("Hatch"),
        "VIEWPORT": tr("Viewport"),
    }
    return names.get(kind, kind)


def _linetype_property(
    document: CadDocument,
    entities: Sequence[CadEntityInfo],
    layer: CadLayerInfo | None,
) -> Property:
    """The selection's linetype, chosen among ByLayer, ByBlock and the
    drawing's loaded linetypes, each with its preview, as AutoCAD's
    Properties palette lists them."""
    current = _common([entity.linetype for entity in entities])
    return _linetype_choice(document, "linetype", tr("Linetype"), current, layer)


def _lineweight_property(entities: Sequence[CadEntityInfo]) -> Property:
    """The selection's lineweight, chosen among ByLayer, ByBlock, Default
    and AutoCAD's standard ones (ADR 0060 D2)."""
    current = _common([entity.lineweight for entity in entities])
    values = ["ByLayer", "ByBlock", *LINEWEIGHTS]
    if current not in values:  # they differ, or a file's own odd width
        values.insert(0, current)
    choices = [Choice(_lineweight_text(value), value) for value in values]
    return Property(
        "lineweight",
        tr("Lineweight"),
        _lineweight_text(current),
        choices=choices,
        choice_value=current,
    )


def _lineweight_text(value: str) -> str:
    return _metadata_text(lineweight_label(value))


def _linetype_choice(
    document: CadDocument, key: str, label: str, current: str, layer: CadLayerInfo | None
) -> Property:
    """A linetype row ``key``, ``current`` chosen among ByLayer, ByBlock and
    the loaded linetypes, each with its preview (ByLayer's ``layer``'s)."""
    patterns = {
        name.casefold(): (pattern, items)
        for name, _description, pattern, items in document.get_linetype_definition_details()
    }

    def preview(name: str) -> QIcon:
        pattern, items = patterns.get(name.casefold(), ([], []))
        return linetype_preview(tuple(pattern), tuple(items))

    choices = [Choice(tr("*Varies*"), _VARIES)] if current == _VARIES else []
    # ByLayer shows its layer's line when the selection is on one layer.
    choices.append(Choice(tr("ByLayer"), "ByLayer", icon=preview(layer.linetype if layer else "")))
    choices.append(Choice(tr("ByBlock"), "ByBlock", icon=preview("")))
    choices.extend(
        Choice(name, name, icon=preview(name))
        for name in document.get_linetypes()
        if name.casefold() not in ("bylayer", "byblock")
    )
    return Property(key, label, _metadata_text(current), choices=choices, choice_value=current)


def _metadata_text(value: str) -> str:
    if value == _VARIES:
        return tr("*Varies*")
    return {
        "ByLayer": tr("ByLayer"),
        "ByBlock": tr("ByBlock"),
        "Default": tr("Default"),
        "true": tr("Yes"),
        "false": tr("No"),
    }.get(value, value)


def _common[T](values: Sequence[T]) -> T | str:
    if not values:
        return _VARIES
    first = values[0]
    return first if all(value == first for value in values[1:]) else _VARIES


def _number_text(value: float | str | None) -> str:
    return format_number(value) if isinstance(value, (int, float)) else tr("*Varies*")


def _length_text(units: CadUnits, value: float | str | None) -> str:
    """A length in the drawing's units, or *Varies*."""
    return units.length_text(value) if isinstance(value, (int, float)) else tr("*Varies*")


def _angle_text(units: CadUnits, value: float | str | None, *, direction: bool = True) -> str:
    """An angle, radians, in the drawing's units: a direction from ANGBASE
    in ANGDIR's sense, or a size as it is; or *Varies*."""
    if not isinstance(value, (int, float)):
        return tr("*Varies*")
    return units.angle_text(value, direction=direction)


def _value_text(units: CadUnits, value: float | str | None, kind: str) -> str:
    """``value`` as a row of ``kind`` shows it: a length, an angle (a
    direction or a size) or a plain number."""
    if kind == "length":
        return _length_text(units, value)
    if kind in ("direction", "size"):
        return _angle_text(units, value, direction=kind == "direction")
    if kind == "area" and units.length_type in ("decimal", "scientific"):
        # In square units, with the drawing's decimals, as AutoCAD's.
        return _length_text(units, value)
    return _number_text(value)


def _arc_sweep(arc: CadArc) -> float:
    return (arc.end_angle - arc.start_angle) % (2.0 * math.pi)


def _ellipse_rows(ellipses: Sequence[CadEllipse], numeric: Any) -> None:
    """An ellipse's rows, as AutoCAD's (ADR 0041 D4): its center, radii
    and ratio, and an arc's angles from the major axis, editable; its
    major axis, an arc's ends, its length and area shown."""
    for name, index in (("Center X", 0), ("Center Y", 1)):
        values = [e.center[index] for e in ellipses]
        numeric(f"geometry.center.{index}", name, values, editable=True)
    majors = [math.hypot(*e.major_axis) for e in ellipses]
    numeric("geometry.major_radius", "Major radius", majors, editable=True)
    minors = [m * e.ratio for m, e in zip(majors, ellipses, strict=True)]
    numeric("geometry.minor_radius", "Minor radius", minors, editable=True)
    ratios = [e.ratio for e in ellipses]
    numeric("geometry.ratio", "Radius ratio", ratios, editable=True, kind="number")
    for name, index in (("Major axis X", 0), ("Major axis Y", 1)):
        numeric(f"major.{index}", name, [e.major_axis[index] for e in ellipses], editable=False)
    if not any(e.is_full for e in ellipses):
        # From the major axis: sizes, not directions.
        starts = [ellipse_angle(e, e.start_param) for e in ellipses]
        numeric("geometry.start_angle", "Start angle", starts, editable=True, kind="size")
        ends = [ellipse_angle(e, e.end_param) for e in ellipses]
        numeric("geometry.end_angle", "End angle", ends, editable=True, kind="size")
        for label, at, index in (
            ("Start X", 0, 0),
            ("Start Y", 0, 1),
            ("End X", -1, 0),
            ("End Y", -1, 1),
        ):
            values = [e.points()[at][index] for e in ellipses]
            numeric(f"ends.{at}.{index}", label, values, editable=False)
    numeric("length", "Length", [e.length for e in ellipses], editable=False)
    areas = [
        0.5 * m * n * _ellipse_sweep(e) for m, n, e in zip(majors, minors, ellipses, strict=True)
    ]
    numeric("area", "Area", areas, editable=False, kind="area")


def ellipse_angle(ellipse: CadEllipse, param: float) -> float:
    """The angle about the center, from the major axis, in [0, 2π), of
    the point at ``param``."""
    return math.atan2(ellipse.ratio * math.sin(param), math.cos(param)) % (2.0 * math.pi)


def ellipse_param(ellipse: CadEllipse, angle: float) -> float:
    """The parameter of the point at ``angle`` about the center, from the
    major axis."""
    return math.atan2(math.sin(angle), ellipse.ratio * math.cos(angle))


def _ellipse_sweep(ellipse: CadEllipse) -> float:
    if ellipse.is_full:
        return 2.0 * math.pi
    return (ellipse.end_param - ellipse.start_param) % (2.0 * math.pi)


def _replace_geometry_value(
    geometry: object, key: str, value: float
) -> CadLine | CadCircle | CadArc | CadEllipse:
    parts = key.split(".")
    if isinstance(geometry, CadEllipse):
        return _replace_ellipse_value(geometry, parts[1], parts[2:], value)
    if isinstance(geometry, CadLine):
        start = list(geometry.start)
        end = list(geometry.end)
        point = start if parts[1] == "start" else end
        point[int(parts[2])] = value
        return CadLine(start, end)
    if isinstance(geometry, CadCircle):
        center = list(geometry.center)
        if parts[1] == "center":
            center[int(parts[2])] = value
            return CadCircle(center, geometry.radius)
        return CadCircle(center, value)
    if isinstance(geometry, CadArc):
        center = list(geometry.center)
        radius = geometry.radius
        start_angle = geometry.start_angle
        end_angle = geometry.end_angle
        if parts[1] == "center":
            center[int(parts[2])] = value
        elif parts[1] == "radius":
            radius = value
        elif parts[1] == "start_angle":
            start_angle = value
        elif parts[1] == "end_angle":
            end_angle = value
        return CadArc(center, radius, start_angle, end_angle)
    raise ValueError(str(value))


def _replace_ellipse_value(
    ellipse: CadEllipse, name: str, rest: list[str], value: float
) -> CadEllipse:
    """``ellipse`` with one of its Properties rows set: its center, a radius
    (the longer becoming the major), its ratio, or an arc's angle (radians
    from the major axis)."""
    start, end = (0.0, 0.0) if ellipse.is_full else (ellipse.start_param, ellipse.end_param)
    if name == "center":
        center = list(ellipse.center)
        center[int(rest[0])] = value
        return CadEllipse(center, ellipse.major_axis, ellipse.ratio, start, end)
    if name in ("major_radius", "minor_radius"):
        return ellipse.with_semi_axis(name == "major_radius", value)
    if name == "ratio":
        return CadEllipse(ellipse.center, ellipse.major_axis, value, start, end)
    param = ellipse_param(ellipse, value)
    if name == "start_angle":
        return CadEllipse(ellipse.center, ellipse.major_axis, ellipse.ratio, param, end)
    return CadEllipse(ellipse.center, ellipse.major_axis, ellipse.ratio, start, param)


class PropertiesPanel(QDockWidget):
    """What the active drawing is, as a property grid."""

    def __init__(
        self, session: Session, events: QtEventBridge, parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self.setObjectName("properties_panel")
        self._session = session
        self.grid = PropertyGrid()
        self.setWidget(self.grid)
        for signal in (
            events.active_document_changed,
            events.document_changed,
            events.document_saved,
            events.selection_changed,
            events.viewports_changed,
            events.annotations_changed,
        ):
            signal.connect(self.refresh)
        self.grid.property_edited.connect(self._edit_property)
        #: The currency a block's new cost will use, by block, chosen
        #: before the cost is typed.
        self._currency: dict[str, str] = {}
        #: The fit point or vertex shown of one selected spline, and the
        #: selection it was chosen for.
        self._spline_point = 0
        self._spline_for: tuple[int, ...] = ()
        #: The Table Editor's tools, which know the cells selected.
        self._tools: TableTools | None = None
        #: The hatches selected, to be changed; the patterns there are; and
        #: the hatch manager, with what is chosen in it.
        self.hatches: Callable[[CadDocument, tuple[int, ...]], HatchEditing] = self._own_hatches
        self.patterns: Callable[[], list[tuple[str, HatchPattern]]] = lambda: []
        self.manage: Callable[[], Filling | None] = lambda: None
        #: Gives the viewports selected a scale, 50 for 1:50.
        self.scale_to: Callable[[float], None] = lambda reduction: None
        #: Opens the list of the scales of what is selected (OBJECTSCALE).
        self.open_scales: Callable[[], object] = lambda: None
        #: Asks what a unit of the model is (``UiServices.ask_scale_unit``):
        #: a scale needs it.
        self.ask_unit: Callable[[CadDocument], int | Literal["units"] | None] = lambda document: (
            None
        )
        #: Opens Units, when that is the answer.
        self.open_units: Callable[[], object] = lambda: None
        #: The plot style tables there are to choose from (ADR 0074 D2).
        self.plot_styles = PlotStyleLibrary()
        self.retranslate()

    def follow_cells(self, tools: TableTools) -> None:
        """Shows the cells of a table while some are selected (ADR 0069 D5):
        ``tools`` say which, and change them."""
        self._tools = tools
        tools.refreshed.connect(self.refresh)

    def _cells(self) -> TableTools | None:
        """The Table Editor's tools while cells of the active drawing are
        selected."""
        cells = None if self._tools is None else self._tools.cells
        return self._tools if cells is not None and cells.document is self._session.active else None

    def retranslate(self) -> None:
        self.setWindowTitle(tr("Properties"))
        self.refresh()

    def refresh(self, event: Event | None = None) -> None:
        document = self._session.active
        tools = self._cells()
        if document is None or not document.is_open:
            self.grid.show_sections(tr("No drawing open."), [])
        elif tools is not None and tools.cells is not None and tools.cells.cells is not None:
            # What changed is told by the tools too, once they know.
            if not isinstance(event, DocumentChanged):
                try:
                    sections = cell_sections(document, tools, _color_choices)
                except CadError:
                    return  # the table was erased: its cells are about to be left
                self.grid.show_sections(cells_caption(tools.cells.cells), sections)
        elif isinstance(event, SelectionChanged) and event.document_id != document.id:
            return
        else:
            selection = self._session.selection(document)
            if isinstance(event, DocumentChanged) and event.document_id == document.id:
                deleted = set(event.changes.deleted)
                selection = tuple(entity_id for entity_id in selection if entity_id not in deleted)
            if selection:
                block = selected_block(document, document.get_entities(selection))
                currency = self._currency.get(block) if block is not None else None
                if selection != self._spline_for:
                    self._spline_point, self._spline_for = 0, selection
                caption, sections = selection_properties(
                    document,
                    selection,
                    currency,
                    self._spline_point,
                    self.patterns,
                    self._session.block_editor_of(document) is None,
                )
                self.grid.show_sections(caption, sections)
            else:
                sections = drawing_properties(document)
                if document.front_layout is not None:
                    from arqstudiocad.ui.viewport_properties import sheet_section

                    sections = [sheet_section(document, self.plot_styles), *sections]
                self.grid.show_sections(tr("Drawing"), sections)

    def _edit_property(self, key: str, value: object) -> None:
        document = self._session.active
        if document is None:
            return
        ids = self._session.selection(document)
        try:
            if key.startswith("cell."):
                self._edit_cells(document, key, value)
            elif key.startswith("table."):
                reason = edit_tables(self._session, document, ids, key, value)
                if reason is not None:
                    self._session.bus.publish(CommandMessage(reason))
                    self.refresh()
            elif key == "layer":
                if isinstance(value, int):
                    layer_id = int(value)
                    self._session.edit(document, lambda doc: doc.set_entity_layer(ids, layer_id))
            elif key == "color":
                if value == _PICK_COLOR:
                    entities = document.get_entities(ids)
                    value = self._picked_color(entities[0].color if entities else None)
                if isinstance(value, CadColor):
                    color = value
                    self._session.edit(document, lambda doc: doc.set_entity_color(ids, color))
                    remember_color(color)
            elif key == "linetype":
                if isinstance(value, str) and value != _VARIES:
                    name = value
                    self._session.edit(document, lambda doc: doc.set_entity_linetype(ids, name))
            elif key == "lineweight":
                if isinstance(value, str) and value != _VARIES:
                    weight = value
                    self._session.edit(document, lambda doc: doc.set_entity_lineweight(ids, weight))
            elif key == "current_linetype":
                if isinstance(value, str) and value != _VARIES:
                    celtype = value
                    self._session.edit(document, lambda doc: doc.set_current_linetype(celtype))
            elif key in ("linetype_scale", "current_linetype_scale"):
                scale = parse_number(str(value))
                if scale is None or not (math.isfinite(scale) and scale > 0):
                    self._session.bus.publish(
                        CommandMessage(tr("The linetype scale must be a number greater than 0."))
                    )
                    self.refresh()
                    return
                if key == "current_linetype_scale":
                    self._session.edit(document, lambda doc: doc.set_current_linetype_scale(scale))
                else:
                    self._session.edit(
                        document, lambda doc: doc.set_entity_linetype_scale(ids, scale)
                    )
            elif key == "spline.point":
                if isinstance(value, int):
                    self._spline_point = value
                    self.refresh()
            elif key.startswith("spline."):
                self._edit_spline_point(document, ids, int(key.split(".")[1]), str(value))
            elif key.startswith("geometry."):
                self._edit_geometry(document, ids, key, str(value))
            elif key.startswith("text."):
                self._edit_text(document, ids, key, str(value))
            elif key.startswith("block_data."):
                self._edit_block_data(document, ids, key, value)
            elif key.startswith("hatch."):
                self._edit_hatches(document, ids, key, value)
            elif key == "sheet.name":
                sheet, name = document.front_layout, str(value).strip()
                if sheet is not None:
                    self._session.edit(document, lambda doc: doc.rename_layout(sheet, name))
            elif key == "sheet.plot_styles":
                front, table = document.front_layout, str(value)
                if front is not None:
                    self._session.edit(document, lambda doc: doc.set_plot_styles([front], table))
            elif key.startswith("viewport."):
                from arqstudiocad.ui.viewport_properties import edit_viewports, viewports_of

                viewports = viewports_of(document, ids)
                if viewports is not None:
                    refused = edit_viewports(
                        self._session, document, viewports, key, value, self.scale_to
                    )
                    if refused is not None:
                        self._session.bus.publish(CommandMessage(refused))
                        self.refresh()
            elif key == SCALES:
                self.open_scales()
            elif key.startswith("annotative."):
                unit = None
                if value is True and document.model_unit is None:
                    answer = self.ask_unit(document)
                    if not isinstance(answer, int):
                        if answer == "units":
                            self.open_units()
                        self.refresh()
                        return
                    unit = answer
                edit_annotative(self._session, document, ids, key, value, unit)
            elif key.startswith("dimension."):
                edit_dimension(self._session, document, ids, key, value)
        except (CadError, ValueError, OverflowError) as error:
            message = (
                str(error)
                if isinstance(error, CadError)
                else tr("{text} is not a number.", text=value)
            )
            self._session.bus.publish(CommandMessage(tr("Error: {message}", message=message)))
            self.refresh()

    def _own_hatches(self, document: CadDocument, ids: tuple[int, ...]) -> "HatchEditing":
        """The hatches ``ids``, changed with no ribbon that shows them."""
        from arqstudiocad.commands import CommandContext
        from arqstudiocad.commands.hatch_editing import HatchEditing

        return HatchEditing(CommandContext(self._session), document, ids)

    def _edit_hatches(
        self, document: CadDocument, ids: tuple[int, ...], key: str, value: object
    ) -> None:
        """One property of what fills the hatches, one undo step."""
        from arqstudiocad.ui.hatch_properties import MANAGE, edit_hatches

        editing = self.hatches(document, ids)
        if value == MANAGE:
            chosen = self.manage()
            if chosen is not None:
                editing.fill_with(chosen)
        else:
            if value == _PICK_COLOR:
                value = self._picked_color(self._hatch_color(document, ids[0], key))
                if value is None:
                    return
            reason = edit_hatches(editing, key, value)
            if reason is not None:
                self._session.bus.publish(CommandMessage(reason))
            elif isinstance(value, CadColor) and value.kind != "none":
                remember_color(value)
        # What was refused, or chosen as it was, is shown as it is.
        self.refresh()

    @staticmethod
    def _hatch_color(document: CadDocument, hatch: int, key: str) -> CadColor | None:
        """The color of a hatch a row is of."""
        look = document.hatch_look(hatch)
        if look is None:
            return None
        if look.gradient is not None:
            _figure, first, second, _centered = look.gradient
            return second if key == "hatch.second" else first
        return None if look.background is None else look.background[0]

    def _picked_color(self, current: CadColor | None) -> CadColor | None:
        """The color chosen among all of them; None, given up."""
        picker = ColorPickerDialog(current, document=self._session.active, parent=self)
        if picker.exec() != ColorPickerDialog.DialogCode.Accepted:
            self.refresh()
            return None
        return picker.selected_color()

    def _edit_cells(self, document: CadDocument, key: str, value: object) -> None:
        """One property of the cells selected, one undo step."""
        tools = self._cells()
        if tools is None or tools.cells is None:
            return
        if value == _PICK_COLOR:
            fill = key == "cell.fill"
            value = self._picked_color(tools.color("table:fill" if fill else "table:text_color"))
            if value is None:
                return
        elif value == EDIT_IN_DIALOG:
            held = tools.cells.held()
            value = text_dialog.ask_text(
                self, tr("Multiline text"), "" if held is None else held.text
            )
            if value is None:
                return
        edit_cells(document, tools, key, value)
        if isinstance(value, CadColor) and value.kind != "none":
            remember_color(value)
        self.refresh()

    def _edit_geometry(
        self, document: CadDocument, ids: Sequence[int], key: str, text: str
    ) -> None:
        """One geometry row for every selected object, one undo step: a
        length or an angle typed in the drawing's units, a ratio as a
        number (ADR 0053 D5)."""
        units = document.units
        name = key.split(".")[1]
        if name == "ratio":
            value = parse_number(text)
        elif name in ("start_angle", "end_angle"):
            arcs = all(isinstance(e.geometry, CadArc) for e in document.get_entities(ids))
            # An arc's angles are directions; an ellipse's, from its
            # major axis, are sizes.
            value = units.parse_angle(text, direction=arcs)
        else:
            value = units.parse_length(text)
        if value is None or not math.isfinite(value):
            raise ValueError(text)
        with document.group("PROPERTIES") as group:
            for entity in document.get_entities(ids):
                geometry = _replace_geometry_value(entity.geometry, key, value)
                document.set_entity_geometry(entity.id, geometry)
        if group.changes is not None:
            self._session.report(document, group.changes)

    def _edit_spline_point(
        self, document: CadDocument, ids: Sequence[int], axis: int, text: str
    ) -> None:
        """One coordinate of the spline's point shown, as its grip moves it
        (ADR 0043 D4)."""
        value = document.units.parse_length(text)
        if value is None or not math.isfinite(value):
            raise ValueError(text)
        (entity_id,) = ids
        spline = document.spline(entity_id)
        if spline is None:
            return
        points = spline.fit_points or spline.vertices
        index = min(self._spline_point, len(points) - 1)
        moved = list(points[index])
        moved[axis] = value
        with document.group("PROPERTIES") as group:
            document.set_spline_point(entity_id, index, (moved[0], moved[1]))
        if group.changes is not None:
            self._session.report(document, group.changes)

    def _edit_text(self, document: CadDocument, ids: Sequence[int], key: str, text: str) -> None:
        """One text property for every selected text, one undo step."""
        if key == "text.content":
            if text == EDIT_IN_DIALOG:
                entities = document.get_entities(ids)
                first = entities[0].text if entities else None
                typed = text_dialog.ask_text(
                    self, tr("Multiline text"), "" if first is None else first.content
                )
                if typed is None:
                    return
                text = typed
            content = text
            self._session.edit(document, lambda doc: doc.set_text(ids, content=content))
            return
        units = document.units
        value = units.parse_length(text) if key == "text.height" else units.parse_angle(text)
        if value is None or not math.isfinite(value):
            raise ValueError(text)
        if key == "text.height":
            set_text_height(self._session, document, ids, value)
        else:
            self._session.edit(document, lambda doc: doc.set_text(ids, rotation=value))

    def _edit_block_data(
        self, document: CadDocument, ids: Sequence[int], key: str, value: object
    ) -> None:
        """One field of the selected references' block's data, one undo step
        (BLOCKDATA); every field is optional. A cost typed wrong is said and
        changes nothing."""
        from arqstudiocad.ui.block_data_dialog import ask_add_to_lists

        name = selected_block(document, document.get_entities(ids))
        if name is None:
            return
        field = key.removeprefix("block_data.")
        if field == "clear":
            box = QMessageBox(
                QMessageBox.Icon.Question,
                tr("Clear block data"),
                tr("Clear the budget data of block {name}?", name=name),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                self,
            )
            box.setDefaultButton(QMessageBox.StandardButton.No)
            if box.exec() == QMessageBox.StandardButton.Yes:
                # Its code stays: it is the block's own (ADR 0027 D9).
                kept = CadBlockData(code=held_data(document, name).code)
                self._session.edit(document, lambda doc: doc.set_block_data(name, kept))
            self.refresh()
            return
        data = document.block_data(name) or CadBlockData()
        fields = {each: getattr(data, each) for each in ("code", *FIELDS)}
        register = register_of(document)
        code = data.currency or self._currency.get(name) or register.principal
        amount = data.cost
        if field in fields:
            fields[field] = str(value).strip()
            problem = code_problem(document, str(value), name) if field == "code" else ""
            if problem:
                self._session.bus.publish(CommandMessage(problem))
                self.refresh()
                return
        elif field == "currency":
            chosen = str(value)
            if amount is None:
                # No cost yet: the currency waits for one.
                self._currency[name] = chosen
                self.refresh()
                return
            code = chosen
        elif field == "cost":
            typed = str(value).strip()
            try:
                amount = parse_amount(typed, *register.format_of(code)) if typed else None
            except ValueError as error:
                self._session.bus.publish(CommandMessage(str(error)))
                self.refresh()
                return
        new = CadBlockData(
            **fields,
            cost=amount,
            currency=code if amount is not None else None,
        )
        changes = write_data(
            document, name, new, lambda values: ask_add_to_lists(values, self.window())
        )
        if changes is not None:
            self._session.report(document, changes)

    def rows(self) -> list[tuple[str, str]]:
        """Every (name, value) the panel shows, for tests."""
        return [row for _title, rows in self.grid.sections() for row in rows]
