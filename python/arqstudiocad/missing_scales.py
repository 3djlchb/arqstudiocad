"""The annotations that are not seen because they lack a scale (ADR 0073 D4),
for the commands and the interface: those a viewport leaves out, said and
given it; and what choosing a scale does with them, in a viewport or in the
model. No Qt."""

from collections.abc import Sequence
from dataclasses import dataclass

from arqstudiocad.annotation_scales import change_annotations
from arqstudiocad.core import CadDocument
from arqstudiocad.events import ViewportsScaled
from arqstudiocad.i18n import tr
from arqstudiocad.object_scales import added_text, change_scales, unable_text
from arqstudiocad.session import Session


@dataclass(frozen=True, slots=True)
class MissingScales:
    """What some viewports at one scale leave out."""

    viewports: tuple[int, ...]
    #: The scale, by its name, and how many times smaller than life it is.
    scale: str
    reduction: float
    #: Those seen through them that lack it and can be given it.
    lacking: tuple[int, ...]
    #: How many more lack it and cannot be given it yet.
    unable: int
    #: Whether the scale is one of the drawing's list, and not what a zoom
    #: left: only one of them is offered.
    listed: bool


def missing_scales(document: CadDocument, viewports: Sequence[int]) -> MissingScales | None:
    """What ``viewports`` of the layouts leave out; None when it is nothing,
    or when they are not at one scale."""
    seen = [document.annotations.through(viewport) for viewport in viewports]
    if not seen or any(each.scale != seen[0].scale for each in seen):
        return None
    # One seen through two of them is one.
    lacking = tuple(dict.fromkeys(each for one in seen for each in one.lacking))
    unable = max(one.unable for one in seen)
    if not lacking and not unable:
        return None
    scale = seen[0].scale
    return MissingScales(
        tuple(viewports), scale.name, scale.reduction, lacking, unable, seen[0].listed
    )


def missing_text(missing: MissingScales) -> str:
    """How many they are, and why some cannot be given it."""
    count, scale = len(missing.lacking) + missing.unable, missing.scale
    if len(missing.viewports) == 1:
        said = (
            tr("1 annotation of this viewport lacks {scale}, and does not show.", scale=scale)
            if count == 1
            else tr(
                "{count} annotations of this viewport lack {scale}, and do not show.",
                count=str(count),
                scale=scale,
            )
        )
    else:
        said = (
            tr("1 annotation of these viewports lacks {scale}, and does not show.", scale=scale)
            if count == 1
            else tr(
                "{count} annotations of these viewports lack {scale}, and do not show.",
                count=str(count),
                scale=scale,
            )
        )
    return f"{said} {unable_text(missing.unable)}" if missing.unable else said


def give_missing(
    session: Session, document: CadDocument, missing: MissingScales, ids: Sequence[int]
) -> str:
    """Gives ``ids``, some of those that lack it, the scale: one undo step.
    Returns what came of it."""
    return added_text(change_scales(session, document, ids, add=[missing.reduction]), missing.scale)


def viewports_scaled(session: Session, document: CadDocument, viewports: Sequence[int]) -> str:
    """What follows from ``viewports`` having been given a scale, in the undo
    step that gives it: with ANNOAUTOSCALE all the drawing's annotations take
    it; those left out are announced, for the interface to offer it. Returns
    what is to be said, or nothing."""
    if not document.annotations.exist:
        return ""
    alike: dict[str, list[int]] = {}
    for viewport in viewports:
        scale = document.annotations.of_viewport(viewport).name
        alike.setdefault(scale, []).append(viewport)
    said = []
    for together in alike.values():
        if session.auto_scale.on and document.annotations.through(together[0]).listed:
            said.append(_give_all(session, document, together[0]))
        missing = missing_scales(document, together)
        if missing is not None:
            said.append(missing_text(missing))
            session.bus.publish(ViewportsScaled(document.id, missing.viewports))
    return " ".join(each for each in said if each)


def choose_current_scale(session: Session, document: CadDocument, scale: str) -> str | None:
    """Makes ``scale``, a name of the list or ``1:35``, the model's current
    one (CANNOSCALE); with ANNOAUTOSCALE all the drawing's annotations take
    it, one undo step. Returns what is to be said; None when it was the
    current one. The core's error for what is no scale."""
    if not change_annotations(session, document, lambda a: a.set_current(scale)):
        return None
    said = tr("Annotation scale: {scale}.", scale=document.annotations.current.name)
    if session.auto_scale.on:
        more = _give_all(session, document, None)
    else:
        _reduction, lacking = document.annotations.without()
        more = lacking_text(len(lacking))
    return f"{said} {more}" if more else said


def lacking_text(count: int) -> str:
    """How many annotations of the drawing lack the current scale."""
    if count == 0:
        return ""
    if count == 1:
        return tr("1 annotation lacks it.")
    return tr("{count} annotations lack it.", count=str(count))


def auto_scale_text(on: bool) -> str:
    """What ANNOAUTOSCALE does from now on."""
    if on:
        return tr("A scale chosen will be added to all the drawing's annotations.")
    return tr("Scales are no longer added by themselves.")


def _give_all(session: Session, document: CadDocument, viewport: int | None) -> str:
    """Gives all the drawing's annotations on layers that show the scale of
    ``viewport``, or the model's current one."""
    annotations = document.annotations
    reduction, lacking = annotations.without(viewport)
    if not lacking:
        return ""
    name = (annotations.current if viewport is None else annotations.of_viewport(viewport)).name
    return added_text(change_scales(session, document, lacking, add=[reduction]), name)


__all__ = [
    "MissingScales",
    "auto_scale_text",
    "choose_current_scale",
    "give_missing",
    "lacking_text",
    "missing_scales",
    "missing_text",
    "viewports_scaled",
]
