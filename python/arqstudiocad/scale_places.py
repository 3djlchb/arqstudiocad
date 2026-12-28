"""Where annotative objects are at each of their scales (ADR 0073 D6), for
the commands and the grips: moved at the one they are seen at, and put
together again (ANNORESET), what came of it said in a line."""

from collections.abc import Sequence

from arqstudiocad.core import CadDocument, CadPlacesReset
from arqstudiocad.i18n import tr
from arqstudiocad.session import Session


def reset_places(session: Session, document: CadDocument, ids: Sequence[int]) -> CadPlacesReset:
    """Puts the objects ``ids``, at each of their scales, where they are at
    the one they are seen at, and announces it: one undo step, or none when
    nothing moved."""
    reset = document.annotations.reset_places(ids)
    session.report(document, reset.changes)
    return reset


def reset_text(reset: CadPlacesReset) -> str:
    """What came of :func:`reset_places`."""
    said = []
    if reset.moved:
        said.append(tr("In one place at all their scales: {count}.", count=str(reset.moved)))
    elif reset.together:
        said.append(tr("They were in one place at all their scales already."))
    if reset.unable:
        said.append(
            tr(
                "Left as they are: {count}. Leaders, hatches and some dimensions "
                "are not moved at one scale yet.",
                count=str(reset.unable),
            )
        )
    return " ".join(said)


__all__ = ["reset_places", "reset_text"]
