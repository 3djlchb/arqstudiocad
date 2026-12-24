"""The user's own lists of values (ADR 0060 D6), which the block data's
fields take theirs from. The drawing keeps them and the core enforces them;
here is what the interface asks of them. ``list_drafts`` has the draft the
Custom Lists page edits.

A list may depend on another: a field that uses it then takes the values
that belong to the one the field above it has. The user's library
(``value_library``) has lists for every drawing; a drawing works with a copy
of its own, which remembers whose it is."""

from collections.abc import Callable, Mapping, Sequence

from arqstudiocad.block_codes import held_data, without_code
from arqstudiocad.core import CadBlockData, CadChangeSet, CadDocument, CadListValue, CadValueList
from arqstudiocad.i18n import tr

#: The block data's fields that may use a list, as the core names them.
FIELDS = ("category", "subcategory", "type", "model", "material", "supplier")
#: The longest name, value, code or description, as the core accepts.
MAX_TEXT = 255


def field_name(field: str) -> str:
    """The name of one of the FIELDS, as the interface shows it."""
    return {
        "category": tr("Category"),
        "subcategory": tr("Subcategory"),
        "type": tr("Type"),
        "model": tr("Model"),
        "material": tr("Material"),
        "supplier": tr("Supplier"),
    }[field]


def folded(text: str) -> str:
    """What two equal values have in common, as the core compares them."""
    return text.strip().lower()


def lists_by_field(document: CadDocument) -> dict[str, CadValueList]:
    """The list each of the FIELDS uses in ``document``; those without one
    left out."""
    return {field: each for each in document.value_lists for field in each.fields}


def nearest_above(name: str, fields: Sequence[str]) -> str | None:
    """Which of ``fields``, those of the list the one of field ``name``
    depends on, says what ``name`` may take, as the core has it: the nearest
    above it, else the first."""
    places = sorted(FIELDS.index(each) for each in fields)
    if not places:
        return None
    before = [place for place in places if place < FIELDS.index(name)]
    return FIELDS[before[-1] if before else places[0]]


def field_above(lists: Mapping[str, CadValueList], name: str) -> str | None:
    """The field whose value says what field ``name`` may take, of the
    ``lists`` by field; None when its list depends on none that is used."""
    values = lists.get(name)
    if values is None or not values.parent:
        return None
    parents = (each for each in lists.values() if folded(each.name) == folded(values.parent))
    parent = next(parents, None)
    return None if parent is None else nearest_above(name, parent.fields)


def value_above(
    lists: Mapping[str, CadValueList], name: str, value_of: Callable[[str], str]
) -> str | None:
    """What the field above ``name`` has, as ``value_of`` says each one's;
    None when there is none."""
    above = field_above(lists, name)
    return None if above is None else value_of(above)


def offered(values: CadValueList, above: str | None = None) -> list[CadListValue]:
    """The values of a list that go under the value ``above``, or all when
    None; each text once."""
    found: dict[str, CadListValue] = {}
    for value in values.values:
        if above is None or not value.parent or folded(value.parent) == folded(above):
            found.setdefault(folded(value.text), value)
    return list(found.values())


def spelled(values: CadValueList, text: str, above: str | None = None) -> str | None:
    """The value ``text`` is, as the list spells it; None when it lacks it,
    or has it under other values than ``above``."""
    wanted = folded(text)
    return next((v.text for v in offered(values, above) if folded(v.text) == wanted), None)


def misplaced(values: CadValueList, text: str, above: str | None) -> bool:
    """Whether the list has ``text``, but not under ``above``."""
    return (
        above is not None
        and spelled(values, text) is not None
        and spelled(values, text, above) is None
    )


def data_problem(
    lists: Mapping[str, CadValueList],
    data: CadBlockData,
    had: CadBlockData,
    empty_keeps: bool = False,
) -> str:
    """Why the ``lists`` do not let a block that ``had`` its data have
    ``data``, or empty. A value it had stays, in its list or not, unless the
    one above changes and it does not belong there. A required field may be
    empty in a block without budget data, and, with ``empty_keeps``, where
    an empty field keeps what the block had."""

    def new(name: str) -> str:
        text: str = getattr(data, name)
        return text or (getattr(had, name) if empty_keeps else "")

    def before(name: str) -> str:
        return str(getattr(had, name))

    without = without_code(data) == CadBlockData()
    for name in FIELDS:
        values = lists.get(name)
        if values is None:
            continue
        text, old = new(name), before(name)
        above = value_above(lists, name, new)
        same_above = folded(above or "") == folded(value_above(lists, name, before) or "")
        if not text:
            if values.required and not without:
                return tr("{field} cannot be empty.", field=field_name(name))
        elif values.others or spelled(values, text, above) is not None:
            continue
        elif misplaced(values, text, above):
            if folded(text) == folded(old) and same_above:
                continue
            if not above:
                field = field_name(field_above(lists, name) or name)
                return tr("{value} needs its {field}.", value=text, field=field)
            return tr("{value} does not belong to {above}.", value=text, above=above)
        elif folded(text) != folded(old):
            return tr("{value} is not in the list {name}.", value=text, name=values.name)
    return ""


def settled(
    lists: Mapping[str, CadValueList], data: CadBlockData, had: CadBlockData
) -> CadBlockData:
    """``data`` for a block that ``had`` its own, without the values it had
    of a list that no longer belong to the one above, which changed."""
    texts = {name: str(getattr(data, name)) for name in FIELDS}
    left = True
    while left:  # one emptied leaves those under it without theirs
        left = False
        for name in FIELDS:
            values, above = lists.get(name), field_above(lists, name)
            if (
                values is not None
                and above is not None
                and texts[name]
                and folded(texts[name]) == folded(getattr(had, name))
                and folded(texts[above]) != folded(getattr(had, above))
                and misplaced(values, texts[name], texts[above])
            ):
                texts[name], left = "", True
    return CadBlockData(code=data.code, **texts, cost=data.cost, currency=data.currency)


#: A value to be added to a list.
type NewValue = tuple[CadListValue, CadValueList]


def new_values(
    lists: Mapping[str, CadValueList], data: CadBlockData, had: CadBlockData
) -> list[NewValue]:
    """The values of ``data`` that its fields' lists lack and take, with
    each one's list, but those the block ``had``: what is offered to be
    added to them, under the value above it."""
    found: list[NewValue] = []
    for name in FIELDS:
        values, text = lists.get(name), getattr(data, name).strip()
        if (
            values is None
            or not values.others
            or not text
            or folded(text) == folded(getattr(had, name))
        ):
            continue
        above_field = field_above(lists, name)
        above = None if above_field is None else getattr(data, above_field)
        if spelled(values, text, above) is not None:
            continue
        parent = ""
        if above_field is not None:
            holder = lists[above_field]
            added = [value.text for value, each in found if each == holder]
            parent = spelled(holder, above or "") or next(
                (each for each in added if folded(each) == folded(above or "")), ""
            )
            if not parent and spelled(values, text) is not None:
                continue  # it belongs elsewhere, and this place is not known
        if all(
            folded(text) != folded(v.text) or parent != v.parent or values != each
            for v, each in found
        ):
            found.append((CadListValue(text, parent=parent), values))
    return found


def with_values(lists: Sequence[CadValueList], added: Sequence[NewValue]) -> list[CadValueList]:
    """``lists``, each with the values ``added`` to it at its end."""
    return [
        CadValueList(
            each.name,
            [*each.values, *(value for value, values in added if values.id == each.id)],
            each.fields,
            each.others,
            each.alphabetical,
            each.required,
            each.id,
            each.parent,
            each.library,
        )
        for each in lists
    ]


#: Asks whether to add values, each with its list's name, to their lists.
type AskToAdd = Callable[[Sequence[tuple[str, str]]], bool]


def asked_values(
    document: CadDocument, name: str, data: CadBlockData, ask: AskToAdd | None
) -> list[NewValue]:
    """The values block ``name`` would get with ``data`` that its lists lack
    and ``ask`` says to add to them."""
    more = new_values(lists_by_field(document), data, held_data(document, name))
    if not more or ask is None or not ask([(value.text, each.name) for value, each in more]):
        return []
    return more


def write_data(
    document: CadDocument, name: str, data: CadBlockData, ask: AskToAdd | None = None
) -> CadChangeSet | None:
    """Gives block ``name`` its ``data``, less what no longer belongs under
    what it changes, and its lists the new values ``ask`` says, in one undo
    step; None when nothing changed."""
    data = settled(lists_by_field(document), data, held_data(document, name))
    more = asked_values(document, name, data, ask)
    with document.group("BLOCKDATA") as group:
        document.set_block_data(name, data)
        if more:
            document.set_value_lists(with_values(document.value_lists, more))
    return None if group.changes is None or group.changes.is_empty else group.changes
