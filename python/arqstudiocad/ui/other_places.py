"""The selected annotations at their other scales (ADR 0073 D6): dashed over
the drawing, as AutoCAD shows them, while their grips move the one that is
seen."""

from collections.abc import Callable

from arqstudiocad.commands.grips import GRIP_LIMIT
from arqstudiocad.core import CadDocument, CadOtherPlaces, CadView
from arqstudiocad.session import Session
from arqstudiocad.ui.overlay import RGBA, Overlay, Stroke


def places_elsewhere(session: Session, document: CadDocument) -> CadOtherPlaces | None:
    """What the selection draws at the scales it is not seen at; None when it
    is nothing, or as many objects as show no grips."""
    selected = session.selection(document)
    if not selected or len(selected) > GRIP_LIMIT:
        return None
    return document.annotations.other_places(selected) or None


def other_places_items(
    out: Overlay,
    view: CadView,
    places: CadOtherPlaces,
    color: RGBA,
    logical: Callable[[list[tuple[float, float]]], tuple[tuple[float, float], ...]],
) -> None:
    """``places`` dashed, their pixels made ``logical``."""
    for path in view.other_places_outlines(places):
        out.items.append(Stroke(logical(path), color, 1.0, dashed=True))


__all__ = ["other_places_items", "places_elsewhere"]
