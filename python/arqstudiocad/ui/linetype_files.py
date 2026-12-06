"""Linetype definitions as LIN files hold them, for the linetype dialogs:
the bundled catalog, reading and writing LIN text, and what a drawing in
inches loads instead of millimetres. Nothing here is a window."""

from pathlib import Path

from arqstudiocad.core import CadDocument
from arqstudiocad.paths import linetypes_dir
from arqstudiocad.ui.linetype_shapes import builtin_shape
from arqstudiocad.ui.shx_shapes import shape_strokes

LinetypeComplex = tuple[int, str, str, str, float, float, str, float, float]
LinetypeDefinition = tuple[str, str, list[float], list[LinetypeComplex]]


def read_lin(path: Path) -> list[LinetypeDefinition]:
    """The definitions of LIN file ``path``; ``OSError`` or ``ValueError``
    when it cannot be read."""
    return CadDocument.parse_linetype_file_full(path.read_text(encoding="utf-8-sig"))


def lin_text(definitions: list[LinetypeDefinition]) -> str:
    """``definitions`` written as a LIN file."""
    return (
        "\n".join(
            f"*{name},{description}\nA," + pattern_to_lin(pattern, complex_items)
            for name, description, pattern, complex_items in definitions
        )
        + "\n"
    )


def unresolved_shapes(definitions: list[LinetypeDefinition]) -> list[str]:
    """The shapes of ``definitions`` neither the user's SHX files nor we can
    draw, as ``"NAME (file.shx)"``."""
    return sorted(
        {
            f"{content} ({reference})"
            for _name, _description, _pattern, complex_items in definitions
            for _index, kind, content, reference, *_rest in complex_items
            if kind == "shape"
            and shape_strokes(reference, content) is None
            and builtin_shape(content) is None
        }
    )


def pattern_to_lin(pattern: list[float], complex_items: list[LinetypeComplex]) -> str:
    """A linetype's ``A,`` line after its alignment field, as a LIN file
    writes it."""
    by_segment = {item[0]: item for item in complex_items}
    fields: list[str] = []
    for index, value in enumerate(pattern):
        fields.append(format(value, ".12g"))
        item = by_segment.get(index)
        if item is None:
            continue
        _segment, kind, content, reference, scale, rotation, mode, x, y = item
        if kind == "text":
            quoted = '"' + content.replace("\\", "\\\\").replace('"', '\\"') + '"'
            reference_value = reference
        else:
            shape = shape_strokes(reference, content)
            if shape is not None:
                content = shape[1]
            quoted = content
            reference_value = reference
        angle_key = {"relative": "R", "absolute": "A", "upright": "U"}[mode]
        options = (
            f"S={scale:.12g}",
            f"{angle_key}={rotation * 180.0 / 3.141592653589793:.12g}",
            f"X={x:.12g}",
            f"Y={y:.12g}",
        )
        fields.append(f"[{quoted},{reference_value},{','.join(options)}]")
    return ",".join(fields)


#: Millimetres in an inch: the bundled catalog is in millimetres, as
#: AutoCAD's acadiso.lin; acad.lin's values are its own divided by this.
MM_PER_INCH = 25.4


def bundled_catalog() -> Path:
    """The linetype definitions the application brings, in millimetres."""
    return linetypes_dir() / "OpenCADStudio.lin"


def in_inches(definition: LinetypeDefinition) -> LinetypeDefinition:
    """A millimetre definition in inches, as acad.lin has it: its dashes and
    gaps, and its shapes' and texts' scale and offsets, divided by 25.4;
    their rotation kept."""
    name, description, pattern, complex_items = definition
    items = [
        (
            index,
            kind,
            content,
            reference,
            size / MM_PER_INCH,
            rotation,
            mode,
            x / MM_PER_INCH,
            y / MM_PER_INCH,
        )
        for index, kind, content, reference, size, rotation, mode, x, y in complex_items
    ]
    return (name, description, [value / MM_PER_INCH for value in pattern], items)


def resolve_shape_numbers(definition: LinetypeDefinition) -> LinetypeDefinition:
    """``definition`` with each shape the user's SHX file holds named by its
    number in the file, as DWG and DXF keep a shape."""
    name, description, pattern, complex_items = definition
    resolved_items: list[LinetypeComplex] = []
    for item in complex_items:
        index, kind, content, reference, size, rotation, mode, offset_x, offset_y = item
        if kind == "shape" and (shape := shape_strokes(reference, content)):
            content = f"#{shape[0]}"
        resolved_items.append(
            (index, kind, content, reference, size, rotation, mode, offset_x, offset_y)
        )
    return (name, description, pattern, resolved_items)
