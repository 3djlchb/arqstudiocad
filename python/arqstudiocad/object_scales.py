"""The scales of annotative objects (ADR 0073 D6), for the commands, the
dialog and Properties: given and taken away in one undo step, what came of it
said in a line, and what a list of them is while it is edited."""

from collections.abc import Sequence
from enum import Enum

from arqstudiocad.core import CadDocument, CadObjectScales, CadScalesChange
from arqstudiocad.i18n import tr
from arqstudiocad.layout_viewports import same_scale
from arqstudiocad.session import Session

#: What of a selection of texts goes without asking the drawing.
TEXTS = frozenset({"TEXT", "MTEXT"})


def change_scales(
    session: Session,
    document: CadDocument,
    ids: Sequence[int],
    add: Sequence[float] = (),
    remove: Sequence[float] = (),
) -> CadScalesChange:
    """Gives the objects ``ids`` the scales of ``add`` they lack, 50 for
    1:50, takes from them those of ``remove``, and announces it: one undo
    step, or none when nothing changed."""
    change = document.annotations.change_scales(ids, add, remove)
    session.report(document, change.changes)
    return change


def none_annotative() -> str:
    return tr("They are not annotative: make them so in Properties.")


def added_text(change: CadScalesChange, scale: str) -> str:
    """What came of adding ``scale``."""
    said = []
    if change.added:
        said.append(tr("Scale {scale} added to {count}.", scale=scale, count=str(change.added)))
    if change.unable:
        said.append(unable_text(change.unable))
    if change.locked:
        said.append(
            tr("1 was on a locked layer.")
            if change.locked == 1
            else tr("{count} were on a locked layer.", count=str(change.locked))
        )
    return " ".join(said) or tr("They had the scale {scale} already.", scale=scale)


def removed_text(change: CadScalesChange, scale: str) -> str:
    """What came of taking ``scale`` away."""
    if change.removed:
        said = tr("Scale {scale} removed from {count}.", scale=scale, count=str(change.removed))
        return f"{said} {last_text(change.last)}" if change.last else said
    if change.last:
        return last_text(change.last)
    return tr("They did not have the scale {scale}.", scale=scale)


def changed_text(change: CadScalesChange, count: int) -> str:
    """What came of leaving the list of ``count`` objects otherwise."""
    said = tr("Scales changed; annotative objects: {count}.", count=str(count))
    return f"{said} {unable_text(change.unable)}" if change.unable else said


def unable_text(count: int) -> str:
    return tr(
        "Not given to {count}: leaders, tolerances and some dimensions do not take scales yet.",
        count=str(count),
    )


def last_text(count: int) -> str:
    return tr("Kept by {count}: it is their only scale.", count=str(count))


class Has(Enum):
    """Whether the objects have a scale."""

    ALL = "all"
    SOME = "some"
    NONE = "none"


class ObjectScalesEdit:
    """The scales of several objects while they are edited: nothing is written
    until it is asked what to add and what to remove."""

    def __init__(self, held: CadObjectScales) -> None:
        self.held = held
        #: How many objects they are.
        self.count = len(held.annotative)
        self._first = [self._has(objects) for _name, _reduction, objects in held.scales]
        #: Whether they have each scale, as ``held`` lists them.
        self.now = list(self._first)

    def _has(self, objects: int) -> Has:
        if objects == 0:
            return Has.NONE
        return Has.ALL if objects == self.count else Has.SOME

    def toggle(self, at: int) -> None:
        """Gives them all the scale ``at``, or takes it from all."""
        self.now[at] = Has.NONE if self.now[at] is Has.ALL else Has.ALL

    @property
    def complete(self) -> bool:
        """Whether each object is left with some scale."""
        if Has.ALL in self.now:
            return True
        kept = [
            reduction
            for (_name, reduction, _objects), has in zip(self.held.scales, self.now, strict=True)
            if has is Has.SOME
        ]
        return all(any(same_scale(a, b) for a in kept for b in held) for held in self.held.sets)

    @property
    def add(self) -> list[float]:
        return self._changed_to(Has.ALL)

    @property
    def remove(self) -> list[float]:
        return self._changed_to(Has.NONE)

    def _changed_to(self, wanted: Has) -> list[float]:
        return [
            reduction
            for (_name, reduction, _objects), was, has in zip(
                self.held.scales, self._first, self.now, strict=True
            )
            if has is wanted and was is not wanted
        ]


__all__ = [
    "TEXTS",
    "Has",
    "ObjectScalesEdit",
    "added_text",
    "change_scales",
    "changed_text",
    "last_text",
    "none_annotative",
    "removed_text",
    "unable_text",
]
