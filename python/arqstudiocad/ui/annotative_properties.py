"""The Annotative group of Properties (ADR 0073 D6): whether the objects are
annotative, how high their texts are on the paper and in the model at the
current scale, and their scales."""

from collections.abc import Callable, Sequence

from arqstudiocad.core import CadChangeSet, CadDocument, CadEntityInfo, CadObjectScales
from arqstudiocad.i18n import tr
from arqstudiocad.object_scales import TEXTS
from arqstudiocad.scale_lists import IMPERIAL_UNITS
from arqstudiocad.session import Session
from arqstudiocad.ui.number_format import format_number, parse_number
from arqstudiocad.ui.property_grid import Choice, Property, Section

VARIES = "__varies__"
#: The row whose double click opens the list of their scales.
SCALES = "annotative.scales"


def annotation_scales_of(
    document: CadDocument, entities: Sequence[CadEntityInfo]
) -> CadObjectScales | None:
    """What the entities have of annotation scales; None when none is
    annotative nor may be."""
    if not any(e.kind in TEXTS for e in entities) and not document.annotations.exist:
        return None
    held = document.annotations.of_objects([entity.id for entity in entities])
    return held if held.annotative or held.switchable else None


def annotative_section(
    document: CadDocument, held: CadObjectScales, entities: Sequence[CadEntityInfo]
) -> Section:
    """The rows of ``entities``, which have ``held``."""
    count, annotative = len(entities), len(held.annotative)
    texts = held.switchable == count
    value: object = annotative > 0
    shown = tr("Yes") if annotative else tr("No")
    choices = [Choice(tr("Yes"), True), Choice(tr("No"), False)]
    if 0 < annotative < count:
        value, shown = VARIES, tr("*Varies*")
        choices.insert(0, Choice(shown, VARIES))
    rows: list[tuple[str, str] | Property] = [
        Property("annotative.is", tr("Annotative"), shown, choices=choices, choice_value=value)
        if texts
        else (tr("Annotative"), shown)
    ]
    if annotative < count:
        return Section("annotative", tr("Annotative"), rows)
    if texts:
        editable = all(e.text is not None and e.text.sizes_editable for e in entities)
        rows.append(
            Property(
                "annotative.paper",
                tr("Height on paper"),
                _one(held.paper_heights, lambda height: paper_text(document, height)),
                editable=editable,
            )
        )
        rows.append(
            Property(
                "annotative.model",
                tr("Height in the model"),
                _one(held.heights, document.units.length_text),
                editable=editable,
            )
        )
    rows.append(Property(SCALES, tr("Scales"), scales_text(held), dialog=True))
    if held.current is not None:
        rows.append((tr("Current scale"), current_text(held)))
    return Section("annotative", tr("Annotative"), rows)


def _one(values: Sequence[float], text: Callable[[float], str]) -> str:
    return text(values[0]) if len(values) == 1 else tr("*Varies*")


def _paper_unit(document: CadDocument) -> str:
    """What the paper is measured in: millimetres or inches; nothing in a
    drawing whose scales measure it otherwise."""
    unit = document.model_unit
    if unit is None or not document.scale_list().configured:
        return ""
    return "in" if unit in IMPERIAL_UNITS else "mm"


def paper_text(document: CadDocument, height: float) -> str:
    """A height on the paper: 2.5 mm."""
    return f"{format_number(height)} {_paper_unit(document)}".rstrip()


def scales_text(held: CadObjectScales) -> str:
    """The scales they have; that they vary, when not all have the same."""
    if len(held.sets) != 1:
        return tr("*Varies*")
    return ", ".join(name for name, _reduction, objects in held.scales if objects)


def current_text(held: CadObjectScales) -> str:
    """The current scale, and whether they lack it: then their heights are
    those at the nearest one they have."""
    scale = "" if held.current is None else held.current.name
    lacking = len(held.annotative) - held.with_current
    if not lacking:
        return scale
    if len(held.annotative) == 1:
        return tr("{scale} (it lacks it)", scale=scale)
    return tr("{scale} (without it: {count})", scale=scale, count=str(lacking))


def edit_annotative(
    session: Session,
    document: CadDocument,
    ids: Sequence[int],
    key: str,
    value: object,
    unit: int | None = None,
) -> None:
    """One row changed, one undo step, in which ``unit`` is said to be what a
    unit of the model is, if given. ``ValueError`` for what is no height,
    ``CadError`` for what the core refuses."""
    if key == "annotative.is":
        if isinstance(value, bool):
            _make(session, document, ids, value, unit)
        return
    on_paper = key == "annotative.paper"
    height = _paper_height(str(value)) if on_paper else document.units.parse_length(str(value))
    if height is None:
        raise ValueError(str(value))
    session.edit(document, lambda doc: _set_height(doc, ids, height, on_paper))


def _make(
    session: Session, document: CadDocument, ids: Sequence[int], on: bool, unit: int | None
) -> None:
    with document.group("PROPERTIES") as group:
        if unit is not None:
            document.set_scale_unit(unit)
        document.annotations.set_annotative(ids, on)
    if group.changes is not None:
        session.report(document, group.changes)


def _set_height(
    document: CadDocument, ids: Sequence[int], height: float, on_paper: bool
) -> CadChangeSet:
    return document.annotations.set_height(ids, height, on_paper=on_paper)


def set_text_height(
    session: Session, document: CadDocument, ids: Sequence[int], height: float
) -> None:
    """The height in the model of texts that may be annotative or not, one
    undo step: of the annotative ones, that at the current scale."""
    scaled = set(document.annotations.of_objects(ids).annotative)
    plain = [each for each in ids if each not in scaled]
    if not scaled:
        session.edit(document, lambda doc: doc.set_text(ids, height=height))
        return
    with document.group("PROPERTIES") as group:
        document.annotations.set_height(list(scaled), height, on_paper=False)
        if plain:
            document.set_text(plain, height=height)
    if group.changes is not None:
        session.report(document, group.changes)


def _paper_height(text: str) -> float | None:
    """A height as :func:`paper_text` writes it, or without its unit."""
    typed = text.strip().casefold()
    for unit in ("mm", "in", '"'):
        typed = typed.removesuffix(unit)
    return parse_number(typed.strip())


__all__ = [
    "SCALES",
    "annotation_scales_of",
    "annotative_section",
    "current_text",
    "edit_annotative",
    "paper_text",
    "scales_text",
    "set_text_height",
]
