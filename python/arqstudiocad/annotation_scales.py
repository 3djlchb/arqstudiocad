"""At which scale annotations are seen (ADR 0073 D1, D5, D8), for the
commands and the interface: the model's current scale, whether the
annotations without it show, whether linetypes go by it, and what a viewport
says of its own. None of it is an edit: it is kept in the drawing, without
an undo step."""

from collections.abc import Callable

from arqstudiocad.core import CadAnnotations, CadDocument, CadLayoutViewport
from arqstudiocad.events import AnnotationsChanged
from arqstudiocad.session import Session


def change_annotations(
    session: Session, document: CadDocument, change: Callable[[CadAnnotations], None]
) -> bool:
    """Has ``change`` alter how ``document``'s annotations are seen, and
    announces it when it did, which it returns. What the core refuses changes
    nothing."""
    before = _seen(document.annotations)
    change(document.annotations)
    if _seen(document.annotations) == before:
        return False
    session.bus.publish(AnnotationsChanged(document.id))
    return True


def _seen(annotations: CadAnnotations) -> tuple[object, ...]:
    return annotations.current, annotations.all_visible, annotations.scales_linetypes


def other_scale(document: CadDocument, viewport: CadLayoutViewport) -> str | None:
    """The scale of the annotations ``viewport`` shows, when it is not the
    one it shows the model at: the file came so, or it was zoomed. None when
    they are one, or the drawing has none."""
    annotations = document.annotations
    scale = annotations.of_viewport(viewport.id)
    return None if scale.matches or not annotations.exist else scale.name


__all__ = ["change_annotations", "other_scale"]
