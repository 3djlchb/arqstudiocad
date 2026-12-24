"""The user's own lists of values (ADR 0060 D6), which the block data's
fields take theirs from. The drawing keeps them and the core enforces them;
here is what the interface asks of them, and the draft the Custom Lists page
edits, which reaches the drawing whole, in one undo step.

A list may depend on another: a field that uses it then takes the values
that belong to the one the field above it has. The user's library
(``value_library``) has lists for every drawing; a drawing works with a copy
of its own, which remembers whose it is."""

import uuid
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field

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
    result = []
    for each in lists:
        more = [value for value, values in added if values.id == each.id]
        draft = DraftList.of(each)
        draft.values += more
        result.append(draft.as_list(each.parent))
    return result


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


@dataclass(eq=False)
class DraftList:
    """A list as the page edits it."""

    name: str
    values: list[CadListValue] = field(default_factory=list)
    fields: list[str] = field(default_factory=list)
    others: bool = False
    alphabetical: bool = False
    required: bool = False
    #: Its id in the drawing, empty while it is not there.
    id: str = ""
    #: The list it depends on.
    parent: "DraftList | None" = None
    #: Its id in the user's library: its own there, or in the drawing that
    #: of the one it is a copy of.
    library: str = ""

    @staticmethod
    def of(values: CadValueList) -> "DraftList":
        """``values`` as a draft, but for the list it depends on."""
        return DraftList(
            values.name,
            values.values,
            values.fields,
            values.others,
            values.alphabetical,
            values.required,
            values.id,
            library=values.library,
        )

    def as_list(self, parent: str | None = None) -> CadValueList:
        """The list; ``parent`` names the one it depends on, else its own."""
        if parent is None:
            parent = self.parent.name if self.parent is not None else ""
        return CadValueList(
            self.name,
            self.values,
            [each for each in FIELDS if each in self.fields],
            self.others,
            self.alphabetical,
            self.required,
            self.id,
            parent,
            self.library,
        )

    def lineage(self) -> "list[DraftList]":
        """It, the one it depends on, the one that does on, and so on."""
        found, at = [self], self.parent
        while at is not None:
            found.append(at)
            at = at.parent
        return found


def drafts_of(lists: Sequence[CadValueList]) -> list[DraftList]:
    """``lists`` as drafts, each depending on another of them."""
    drafts = [DraftList.of(each) for each in lists]
    by_name = {folded(each.name): each for each in drafts}
    for draft, each in zip(drafts, lists, strict=True):
        draft.parent = by_name.get(folded(each.parent)) if each.parent else None
    return drafts


def under(value: CadListValue, parent: str) -> CadListValue:
    """``value`` belonging to ``parent``, or to any for ``""``."""
    return CadListValue(value.text, value.code, value.description, parent)


class ListsDraft:
    """The lists of ``document`` as they are edited, those of the user's
    ``library``, and the values the drawing's blocks would have with them.
    Nothing is written: ``lists`` and ``changes`` are what
    ``CadDocument.set_value_lists`` takes, and ``library_lists`` what the
    library is saved with."""

    def __init__(
        self, document: CadDocument | None = None, library: Sequence[CadValueList] = ()
    ) -> None:
        self.has_drawing = document is not None
        self.drafts = drafts_of(document.value_lists) if document is not None else []
        #: The library's lists.
        self.shelf = drafts_of(library)
        every = document.blocks_data if document is not None else {}
        #: Each block's values by field, as they are and as they would be.
        self._had = {
            block: {name: getattr(every[block], name).strip() for name in FIELDS}
            for block in sorted(every, key=str.lower)
        }
        self._blocks = {block: dict(values) for block, values in self._had.items()}
        self._first = self.lists()
        self._first_library = self.library_lists()

    # What it is

    def lists(self) -> list[CadValueList]:
        return [each.as_list() for each in self.drafts]

    def library_lists(self) -> list[CadValueList]:
        return [each.as_list() for each in self.shelf]

    def changes(self) -> list[tuple[str, str, str]]:
        """The values the blocks change: block, field, the new one."""
        return [
            (block, name, text)
            for block, values in self._blocks.items()
            for name, text in values.items()
            if text != self._had[block][name]
        ]

    @property
    def changed(self) -> bool:
        """Whether the drawing's differ from what they are."""
        return self.lists() != self._first or bool(self.changes())

    @property
    def library_changed(self) -> bool:
        return self.library_lists() != self._first_library

    def beside(self, draft: DraftList) -> list[DraftList]:
        """The lists of the drawing, or of the library: those of its place."""
        return self.shelf if self.in_library(draft) else self.drafts

    def in_library(self, draft: DraftList) -> bool:
        return any(each is draft for each in self.shelf)

    def below(self, draft: DraftList) -> list[DraftList]:
        """The lists that depend on ``draft``, not through another."""
        return [each for each in self.beside(draft) if each.parent is draft]

    def may_depend_on(self, draft: DraftList) -> list[DraftList]:
        """The lists ``draft`` may depend on: not one that does on it."""
        return [
            each
            for each in self.beside(draft)
            if all(above is not draft for above in each.lineage())
        ]

    def above(self, draft: DraftList, name: str) -> str | None:
        """The field whose value says what field ``name``, which uses
        ``draft``, may take."""
        return None if draft.parent is None else nearest_above(name, draft.parent.fields)

    def uses(self, draft: DraftList, value: CadListValue) -> int:
        """How many blocks have ``value`` in a field of ``draft``."""
        return sum(bool(self._where(draft, value, texts)) for texts in self._blocks.values())

    def _where(self, draft: DraftList, value: CadListValue, texts: Mapping[str, str]) -> list[str]:
        """The fields of ``draft`` where a block with ``texts`` has
        ``value``, under what it belongs to."""
        found = []
        for name in draft.fields:
            if folded(texts[name]) != folded(value.text):
                continue
            above = self.above(draft, name) if value.parent else None
            if above is None or folded(texts[above]) == folded(value.parent):
                found.append(name)
        return found

    def outside(self, draft: DraftList) -> list[tuple[CadListValue, int]]:
        """The values the blocks have in the fields of ``draft`` that it
        lacks, each once under what the block has above, and in how many
        blocks."""
        found: dict[tuple[str, str], tuple[CadListValue, set[str]]] = {}
        for name in FIELDS:
            if name not in draft.fields:
                continue
            above = self.above(draft, name)
            for block, texts in self._blocks.items():
                text, over = texts[name], None if above is None else texts[above]
                if not text or self._has(draft, text, over):
                    continue
                parent = self._spelled(draft.parent, over or "")
                value = CadListValue(text, parent=parent)
                key = (folded(text), folded(over or ""))
                found.setdefault(key, (value, set()))[1].add(block)
        ordered = sorted(found.values(), key=lambda each: each[0].text.lower())
        return [(value, len(blocks)) for value, blocks in ordered]

    @staticmethod
    def _has(draft: DraftList, text: str, above: str | None = None) -> bool:
        return any(
            folded(value.text) == folded(text)
            and (above is None or not value.parent or folded(value.parent) == folded(above))
            for value in draft.values
        )

    @staticmethod
    def _spelled(draft: DraftList | None, text: str) -> str:
        """The value ``text`` is in ``draft``, as it spells it, or empty."""
        values = draft.values if draft is not None else []
        return next((each.text for each in values if folded(each.text) == folded(text)), "")

    def user_of(self, name: str) -> DraftList | None:
        """The list field ``name`` uses."""
        return next((each for each in self.drafts if name in each.fields), None)

    def name_problem(self, draft: DraftList, name: str) -> str:
        """Why ``draft`` cannot be called ``name``, or empty."""
        if not name.strip():
            return tr("A list needs a name.")
        if any(
            each is not draft and folded(each.name) == folded(name) for each in self.beside(draft)
        ):
            return tr("There is another list called {name}.", name=name.strip())
        return ""

    def value_problem(
        self, draft: DraftList, text: str, row: int | None = None, parent: str | None = None
    ) -> str:
        """Why ``draft`` cannot have ``text``, in ``row`` or as a new value,
        belonging to ``parent``, or to what it does; or empty."""
        if not text.strip():
            return tr("A value cannot be empty.")
        if parent is None:
            parent = draft.values[row].parent if row is not None else ""
        if self._taken(draft.values, text, parent, row):
            return tr("{value} is already in the list.", value=text.strip())
        return ""

    @staticmethod
    def _taken(
        values: Sequence[CadListValue], text: str, parent: str, row: int | None = None
    ) -> bool:
        """Whether ``values`` have ``text`` under ``parent``, or one of the
        two goes with any."""
        return any(
            at != row
            and folded(value.text) == folded(text)
            and (not parent or not value.parent or folded(value.parent) == folded(parent))
            for at, value in enumerate(values)
        )

    # What changes it

    def add(self, library: bool = False, name: str = "") -> DraftList:
        """A new list, empty, called ``name`` or as near as is not taken."""
        place = self.shelf if library else self.drafts
        draft = DraftList(
            _free_name(name or tr("New list"), place), library=new_id() if library else ""
        )
        place.append(draft)
        return draft

    def duplicate(self, draft: DraftList) -> DraftList:
        """A copy of ``draft`` after it, which no field uses: a field has
        one list."""
        place = self.beside(draft)
        copy = DraftList(
            _free_name(tr("{name} - copy", name=draft.name), place),
            list(draft.values),
            [],
            draft.others,
            draft.alphabetical,
            draft.required,
            parent=draft.parent,
            library=new_id() if place is self.shelf else "",
        )
        place.insert(self._at(draft) + 1, copy)
        return copy

    def delete(self, draft: DraftList) -> None:
        """Takes ``draft`` away; the blocks keep their values, and the lists
        that depend on it do on none."""
        for each in self.below(draft):
            self.depend(each, None)
        del self.beside(draft)[self._at(draft)]

    def rename(self, draft: DraftList, name: str) -> None:
        if not self.name_problem(draft, name):
            draft.name = name.strip()[:MAX_TEXT]

    def add_value(
        self, draft: DraftList, text: str, row: int | None = None, parent: str = ""
    ) -> None:
        """Puts value ``text`` in ``row``, or last, belonging to ``parent``."""
        if not self.value_problem(draft, text, parent=parent):
            at = len(draft.values) if row is None else row
            draft.values.insert(at, CadListValue(text.strip()[:MAX_TEXT], parent=parent))

    def edit_value(
        self,
        draft: DraftList,
        row: int,
        *,
        text: str | None = None,
        code: str | None = None,
        description: str | None = None,
        parent: str | None = None,
    ) -> None:
        """Changes the value of ``row``; another text goes to every block
        that has it, and to the values that belong to it. With another
        ``parent`` the blocks keep what they have."""
        old = draft.values[row]
        belongs = old.parent if parent is None else parent
        if self.value_problem(draft, old.text, row, belongs):
            belongs = old.parent
        new = old.text
        if text is not None and not self.value_problem(draft, text, row, belongs):
            new = text.strip()[:MAX_TEXT]
        draft.values[row] = CadListValue(
            new,
            old.code if code is None else code.strip()[:MAX_TEXT],
            old.description if description is None else description.strip()[:MAX_TEXT],
            belongs,
        )
        if new != old.text:
            self._give(draft, old, new)
            self._hand_down(draft, old.text, new)

    def dependents(self, draft: DraftList, row: int) -> int:
        """How many values belong to the one of ``row`` and to no other."""
        text = draft.values[row].text
        if self._taken(draft.values, text, "", row):
            return 0  # the same under another value has them too
        return sum(
            folded(value.parent) == folded(text)
            for each in self.below(draft)
            for value in each.values
        )

    def replacements(self, draft: DraftList, row: int) -> list[str]:
        """The values that may take the place of the one of ``row`` where
        blocks have it: those that go under the same."""
        gone = draft.values[row]
        return [
            value.text
            for at, value in enumerate(draft.values)
            if at != row and (not value.parent or folded(value.parent) == folded(gone.parent))
        ]

    def may_empty(self, draft: DraftList, row: int) -> bool:
        """Whether the value of ``row`` may leave the blocks that have it
        without one, and those that belong to it with it."""
        if not self.uses(draft, draft.values[row]):
            return True
        left, required = [draft], False
        while left:
            each = left.pop()
            required = required or each.required
            left += self.below(each)
        return not required

    def remove_value(self, draft: DraftList, row: int, replacement: str = "") -> None:
        """Takes the value of ``row`` away. The blocks that have it get
        ``replacement``, which the values that belong to it then do to; or
        nothing, and those values go with it."""
        old = draft.values.pop(row)
        self._give(draft, old, replacement)
        if replacement:
            self._hand_down(draft, old.text, replacement)
        elif not self._has(draft, old.text):
            for each in self.below(draft):
                for value in [v for v in each.values if folded(v.parent) == folded(old.text)]:
                    self.remove_value(
                        each, next(at for at, v in enumerate(each.values) if v is value)
                    )

    def move_value(self, draft: DraftList, row: int, to: int) -> int:
        """Moves the value of ``row`` to ``to``, within the list; where it
        is then."""
        to = min(max(to, 0), len(draft.values) - 1)
        draft.values.insert(to, draft.values.pop(row))
        return to

    def assign(self, draft: DraftList, name: str, used: bool) -> DraftList:
        """Field ``name`` uses ``draft``, and no other list, or not. A list
        still empty takes the values the drawing has there. One of the
        library is copied to the drawing first: the one that has the field."""
        if self.in_library(draft):
            draft = self.copy_to_drawing(draft)
        for each in self.drafts:
            if name in each.fields:
                each.fields.remove(name)
        if used:
            draft.fields.append(name)
            if not draft.values:
                self.add_outside(draft)
        return draft

    def depend(self, draft: DraftList, parent: DraftList | None) -> None:
        """Makes ``draft`` depend on ``parent``, or on none. A value then
        belongs to those the blocks that have it say, or else goes with any
        until the user says; without a list above, each stays once."""
        if parent is draft.parent:
            return
        draft.parent = parent
        old, draft.values = draft.values, []
        for value in old:
            if not self._taken(draft.values, value.text, ""):
                draft.values.append(under(value, ""))
        if parent is None:
            return
        for at in reversed(range(len(draft.values))):
            value = draft.values[at]
            places = self._places(draft, parent, value.text)
            if places:
                draft.values[at : at + 1] = [under(value, each) for each in places]

    def _places(self, draft: DraftList, parent: DraftList, text: str) -> list[str]:
        """The values of ``parent`` the blocks with ``text`` have above it;
        none when one has another there, or nothing."""
        found: list[str] = []
        for name in draft.fields:
            above = self.above(draft, name)
            if above is None:
                continue
            for texts in self._blocks.values():
                if folded(texts[name]) == folded(text):
                    place = self._spelled(parent, texts[above])
                    if not place:
                        return []
                    if place not in found:
                        found.append(place)
        order = {each.text: at for at, each in enumerate(parent.values)}
        return sorted(found, key=order.__getitem__)

    def addable(self, draft: DraftList) -> list[CadListValue]:
        """The values outside ``draft`` that it can have: not one it has
        under others while what is above it is no value of a list."""
        found: list[CadListValue] = []
        for value, _uses in self.outside(draft):
            if not self._taken([*draft.values, *found], value.text, value.parent):
                found.append(value)
        return found

    def add_outside(self, draft: DraftList) -> None:
        """Adds to ``draft`` the values its fields have and it lacks."""
        draft.values += self.addable(draft)

    def merge(self, draft: DraftList, values: Sequence[CadListValue]) -> tuple[int, int]:
        """Adds to ``draft`` the ``values`` it lacks, and gives those it has
        their code and description; how many it added, and how many it could
        not have."""
        added = lost = 0
        for value in values:
            parent = self._spelled(draft.parent, value.parent)
            row = next(
                (
                    at
                    for at, each in enumerate(draft.values)
                    if folded(each.text) == folded(value.text)
                    and folded(each.parent) == folded(parent)
                ),
                None,
            )
            if row is not None:
                had = draft.values[row]
                draft.values[row] = CadListValue(
                    had.text,
                    value.code or had.code,
                    value.description or had.description,
                    had.parent,
                )
            elif self._taken(draft.values, value.text, parent):
                lost += 1
            else:
                draft.values.append(under(value, parent))
                added += 1
        return added, lost

    def replace_values(self, draft: DraftList, values: Sequence[CadListValue]) -> tuple[int, int]:
        """Puts ``values`` in the place of those of ``draft``, but the ones
        others belong to, which stay; as ``merge`` counts them."""
        needed = {folded(v.parent) for each in self.below(draft) for v in each.values}
        old, draft.values = draft.values, []
        counts = self.merge(draft, values)
        for value in old:
            if folded(value.text) in needed and not self._has(draft, value.text):
                draft.values.append(value)
        return counts

    def unplaced(self, draft: DraftList, values: Sequence[CadListValue]) -> int:
        """How many of ``values`` belong to one that is not in the list
        ``draft`` depends on, if it does on any."""
        return sum(
            bool(value.parent) and not self._spelled(draft.parent, value.parent) for value in values
        )

    def parent_for(
        self, draft: DraftList, above: str, values: Sequence[CadListValue]
    ) -> DraftList | None:
        """The list a file's ``values`` belong to those of: the one ``above``,
        their column's header, ends with; else one that has them all."""
        may = self.may_depend_on(draft)
        named = [each for each in may if folded(above).endswith(folded(each.name))]
        whole = [
            each for each in may if all(not v.parent or self._has(each, v.parent) for v in values)
        ]
        return max(named, key=lambda each: len(each.name), default=next(iter(whole), None))

    # The library

    def shelved(self, draft: DraftList) -> DraftList | None:
        """The library's list that the drawing's ``draft`` is a copy of."""
        if not draft.library or self.in_library(draft):
            return None
        return next((each for each in self.shelf if each.library == draft.library), None)

    def copy_of(self, draft: DraftList) -> DraftList | None:
        """The drawing's copy of the library's ``draft``."""
        return next((each for each in self.drafts if each.library == draft.library), None)

    def differs(self, draft: DraftList) -> bool:
        """Whether the drawing's ``draft`` is not as the library's it is a
        copy of. Its name does not count: another list may have had it."""
        kept = self.shelved(draft)
        return kept is not None and _content(kept) != _content(draft)

    def copy_to_drawing(self, draft: DraftList) -> DraftList:
        """The drawing's copy of the library's ``draft``, made if there is
        none, with those it depends on."""
        return self.copy_of(draft) or self._copy(draft, self.drafts)

    def copy_to_library(self, draft: DraftList) -> DraftList:
        """The library's copy of the drawing's ``draft``, made if there is
        none, with those it depends on."""
        kept = self.shelved(draft)
        if kept is None:
            draft.library = new_id()
            kept = self._copy(draft, self.shelf)
        return kept

    def _copy(self, draft: DraftList, place: list[DraftList]) -> DraftList:
        copy = DraftList(_free_name(draft.name, place), library=draft.library)
        self._make_as(copy, draft, place)
        place.append(copy)
        return copy

    def _make_as(self, copy: DraftList, draft: DraftList, place: list[DraftList]) -> None:
        """Gives ``copy``, of ``place``, what ``draft`` has."""
        copy.others, copy.alphabetical = draft.others, draft.alphabetical
        copy.required = draft.required
        copy.parent = None
        if draft.parent is not None:
            above = draft.parent
            if place is self.drafts:
                copy.parent = self.copy_to_drawing(above)
            else:
                copy.parent = self.copy_to_library(above)
            self.merge(copy.parent, [v for v in above.values if self._needs(draft, v)])
        self.replace_values(copy, draft.values)

    @staticmethod
    def _needs(draft: DraftList, value: CadListValue) -> bool:
        return any(folded(each.parent) == folded(value.text) for each in draft.values)

    def take_library(self, draft: DraftList) -> None:
        """Makes the drawing's ``draft`` as the library's it is a copy of;
        the blocks keep their values."""
        kept = self.shelved(draft)
        if kept is not None:
            self._make_as(draft, kept, self.drafts)

    def give_library(self, draft: DraftList) -> None:
        """Makes the library's list as the drawing's ``draft``, its copy."""
        kept = self.shelved(draft)
        if kept is not None:
            self._make_as(kept, draft, self.shelf)

    # Parts of it

    def _give(self, draft: DraftList, old: CadListValue, new: str) -> None:
        """The blocks that have value ``old`` of ``draft`` get ``new``; left
        without one, they lose the values that belonged to it."""
        for texts in self._blocks.values():
            for name in self._where(draft, old, texts):
                texts[name] = new
                if not new:
                    self._empty_below(name, texts)

    def _empty_below(self, name: str, texts: dict[str, str]) -> None:
        for each in self.drafts:
            for field_ in each.fields:
                if (
                    self.above(each, field_) == name
                    and self._has(each, texts[field_])
                    and not self._has(each, texts[field_], "")
                ):
                    texts[field_] = ""
                    self._empty_below(field_, texts)

    def _hand_down(self, draft: DraftList, old: str, new: str) -> None:
        """What belonged to value ``old`` of ``draft`` belongs to ``new``;
        to both while ``draft`` still has the old one, under another."""
        stays = self._has(draft, old)
        for each in self.below(draft):
            values: list[CadListValue] = []
            for value in each.values:
                theirs = folded(value.parent) == folded(old)
                if not theirs or stays:
                    values.append(value)
                if theirs:
                    others = [v for v in each.values if v is not value]
                    moved = under(value, new)
                    if not self._taken([*values, *others], value.text, new):
                        values.append(moved)
            each.values = values

    def _at(self, draft: DraftList) -> int:
        return next(at for at, each in enumerate(self.beside(draft)) if each is draft)


def new_id() -> str:
    """An id for a list of the library, unlike any other's."""
    return uuid.uuid4().hex


def _free_name(name: str, place: Sequence[DraftList]) -> str:
    taken = {folded(each.name) for each in place}
    free, number = name, 2
    while folded(free) in taken:
        free, number = f"{name} {number}", number + 1
    return free


def _content(draft: DraftList) -> tuple[object, ...]:
    return (
        [(v.text, v.code, v.description, v.parent) for v in draft.values],
        draft.others,
        draft.alphabetical,
        draft.required,
        draft.parent.library if draft.parent is not None else "",
    )
