"""What the commands and the interface know of the viewports of a layout
(ADR 0072 D4, D5): which are chosen, their scales, and the unit the model is
drawn in, which the scales need."""

from collections.abc import Sequence

from arqstudiocad.core import CadChangeSet, CadDocument, CadLayout, CadLayoutViewport
from arqstudiocad.i18n import tr
from arqstudiocad.session import Session

#: What a model unit may be for the scales, as INSUNITS numbers them.
SCALE_UNITS = (4, 5, 6, 2, 1)
#: How many times its size on paper a whole model may come out at before it
#: is asked whether its unit is the one the drawing says (P3).
LARGER_THAN_LIFE = 2.0
#: Two scales this near, relative to them, are one.
SAME = 1e-6

type Box = tuple[tuple[float, float], tuple[float, float]]


def unit_names() -> dict[int, str]:
    """The units of :data:`SCALE_UNITS`, by their number."""
    return {
        4: tr("Millimeters"),
        5: tr("Centimeters"),
        6: tr("Meters"),
        2: tr("Feet"),
        1: tr("Inches"),
    }


def front_layout(document: CadDocument) -> CadLayout | None:
    """The layout whose tab is in front; None in the Model tab."""
    front = document.front_layout
    return next((layout for layout in document.layouts if layout.id == front), None)


def chosen_viewports(session: Session, document: CadDocument) -> list[CadLayoutViewport]:
    """The viewports the tools act on: the one entered, or those selected on
    the sheet in front."""
    front = document.front_layout
    if front is None:
        return []
    entered = document.entered_viewport
    wanted = {entered} if entered is not None else set(session.selection(document))
    if not wanted:
        return []
    return [viewport for viewport in document.layout_viewports(front) if viewport.id in wanted]


def scale_text(document: CadDocument, viewport: CadLayoutViewport) -> str:
    """Its scale as it is said, `1:50`; without the model's unit, how many
    units of the sheet each of the model is."""
    if viewport.reduction is not None:
        return document.scale_name(viewport.reduction)
    if viewport.factor is not None:
        return f"{viewport.factor:.4g}\u00d7"
    return tr("No scale")


def same_scale(a: float | None, b: float | None) -> bool:
    if a is None or b is None:
        return a is b
    return abs(a - b) <= SAME * max(abs(a), abs(b))


def nearest_scale(document: CadDocument, reduction: float | None) -> tuple[str, float] | None:
    """The scale in use that shows all a viewport at ``reduction`` shows,
    the nearest; None when it is one already, or none does."""
    if reduction is None:
        return None
    usual = document.usual_scales()
    if any(same_scale(scale, reduction) for _, scale in usual):
        return None
    return next(((name, scale) for name, scale in usual if scale >= reduction), None)


def set_scale(
    session: Session, document: CadDocument, viewports: Sequence[int], reduction: float
) -> CadChangeSet:
    """Has them show the model at 1:``reduction``, about their middle, and
    locks them so that the wheel does not change it (P2): one undo step."""
    return session.edit(
        document, lambda d: d.change_viewports(viewports, reduction=reduction, locked=True)
    )


def printable(layout: CadLayout) -> Box | None:
    """What the printer reaches of its paper, in the sheet's units; None
    without a paper."""
    paper = layout.paper
    if paper is None:
        return None
    left, bottom, right, top = (margin / layout.unit for margin in layout.margins)
    (x0, y0), (x1, y1) = paper.min, paper.max
    inside = (x0 + left, y0 + bottom), (x1 - right, y1 - top)
    fits = inside[0][0] < inside[1][0] and inside[0][1] < inside[1][1]
    return inside if fits else (paper.min, paper.max)


def doubtful_unit(
    document: CadDocument, layout: CadLayout, room: tuple[float, float], size: tuple[float, float]
) -> bool:
    """Whether the unit the model is drawn in should be asked before giving
    a scale: when nobody says it, or when all of the model, ``size``, would
    come out larger than life in ``room`` of the sheet, which a building
    does when the unit is another."""
    unit = document.model_unit
    if unit is None:
        return True
    if document.scale_unit is not None or size == (0.0, 0.0):
        return False
    on_paper = max(size[0] * unit / room[0], size[1] * unit / room[1]) / layout.unit
    return on_paper * LARGER_THAN_LIFE <= 1.0


__all__ = [
    "LARGER_THAN_LIFE",
    "SCALE_UNITS",
    "Box",
    "chosen_viewports",
    "doubtful_unit",
    "front_layout",
    "nearest_scale",
    "printable",
    "same_scale",
    "scale_text",
    "set_scale",
    "unit_names",
]
