"""The user's own lists of values (ADR 0060 D6), which the block data's
fields take theirs from. The drawing keeps them and the core enforces them;
here is what the interface asks of them, and the draft the Custom Lists page
edits, which reaches the drawing whole, in one undo step."""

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


def spelled(values: CadValueList, text: str) -> str | None:
    """The value ``text`` is, as the list spells it; None when it lacks it."""
    wanted = folded(text)
    return next((v.text for v in values.values if folded(v.text) == wanted), None)


def data_problem(
    lists: Mapping[str, CadValueList],
    data: CadBlockData,
    had: CadBlockData,
    empty_keeps: bool = False,
) -> str:
    """Why the ``lists`` do not let a block that ``had`` its data have
    ``data``, or empty. A value it had stays, in its list or not. A required
    field may be empty in a block without budget data, and, with
    ``empty_keeps``, where an empty field keeps what the block had."""
    without = without_code(data) == CadBlockData()
    for name in FIELDS:
        values = lists.get(name)
        if values is None:
            continue
        text, old = getattr(data, name), getattr(had, name)
        if not text:
            if values.required and not without and not (empty_keeps and old):
                return tr("{field} cannot be empty.", field=field_name(name))
        elif not values.others and folded(text) != folded(old) and spelled(values, text) is None:
            return tr("{value} is not in the list {name}.", value=text, name=values.name)
    return ""


def new_values(
    lists: Mapping[str, CadValueList], data: CadBlockData, had: CadBlockData
) -> list[tuple[str, CadValueList]]:
    """The values of ``data`` that its fields' lists lack and take, with
    each one's list, but those the block ``had``: what is offered to be
    added to them."""
    found: list[tuple[str, CadValueList]] = []
    for name in FIELDS:
        values, text = lists.get(name), getattr(data, name).strip()
        if (
            values is not None
            and values.others
            and text
            and folded(text) != folded(getattr(had, name))
            and spelled(values, text) is None
            and all(folded(text) != folded(t) or values != v for t, v in found)
        ):
            found.append((text, values))
    return found


def with_values(
    lists: Sequence[CadValueList], added: Sequence[tuple[str, CadValueList]]
) -> list[CadValueList]:
    """``lists``, each with the values ``added`` to it at its end."""
    result = []
    for each in lists:
        more = [CadListValue(text) for text, values in added if values.id == each.id]
        result.append(
            CadValueList(
                each.name,
                [*each.values, *more],
                each.fields,
                each.others,
                each.alphabetical,
                each.required,
                each.id,
            )
        )
    return result


#: Asks whether to add values, each with its list's name, to their lists.
type AskToAdd = Callable[[Sequence[tuple[str, str]]], bool]


def asked_values(
    document: CadDocument, name: str, data: CadBlockData, ask: AskToAdd | None
) -> list[tuple[str, CadValueList]]:
    """The values block ``name`` would get with ``data`` that its lists lack
    and ``ask`` says to add to them."""
    more = new_values(lists_by_field(document), data, held_data(document, name))
    if not more or ask is None or not ask([(text, each.name) for text, each in more]):
        return []
    return more


def write_data(
    document: CadDocument, name: str, data: CadBlockData, ask: AskToAdd | None = None
) -> CadChangeSet | None:
    """Gives block ``name`` its ``data``, and its lists the new values
    ``ask`` says, in one undo step; None when nothing changed."""
    more = asked_values(document, name, data, ask)
    with document.group("BLOCKDATA") as group:
        document.set_block_data(name, data)
        if more:
            document.set_value_lists(with_values(document.value_lists, more))
    return None if group.changes is None or group.changes.is_empty else group.changes


@dataclass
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

    def as_list(self) -> CadValueList:
        return CadValueList(
            self.name,
            self.values,
            [each for each in FIELDS if each in self.fields],
            self.others,
            self.alphabetical,
            self.required,
            self.id,
        )


class ListsDraft:
    """The lists of ``document`` as they are edited, and the values its
    blocks would have with them. Nothing is written: ``lists`` and
    ``changes`` are what ``CadDocument.set_value_lists`` takes."""

    def __init__(self, document: CadDocument) -> None:
        self.drafts = [
            DraftList(
                each.name,
                each.values,
                each.fields,
                each.others,
                each.alphabetical,
                each.required,
                each.id,
            )
            for each in document.value_lists
        ]
        every = document.blocks_data
        #: Each block's values by field, as they are and as they would be.
        self._had = {
            block: {name: getattr(every[block], name).strip() for name in FIELDS}
            for block in sorted(every, key=str.lower)
        }
        self._blocks = {block: dict(values) for block, values in self._had.items()}
        self._first = self.lists()

    # What it is

    def lists(self) -> list[CadValueList]:
        return [each.as_list() for each in self.drafts]

    def changes(self) -> list[tuple[str, str, str]]:
        """The values the blocks change: field, the one now, the new one."""
        found: dict[tuple[str, str], tuple[str, str, str]] = {}
        for block, values in self._blocks.items():
            for name, text in values.items():
                had = self._had[block][name]
                if text != had:
                    found.setdefault((name, folded(had)), (name, had, text))
        return list(found.values())

    @property
    def changed(self) -> bool:
        return self.lists() != self._first or bool(self.changes())

    def uses(self, draft: DraftList, text: str) -> int:
        """How many blocks have value ``text`` in a field of ``draft``."""
        wanted = folded(text)
        return sum(
            any(folded(values[name]) == wanted for name in draft.fields)
            for values in self._blocks.values()
        )

    def outside(self, draft: DraftList) -> list[tuple[str, int]]:
        """The values the blocks have in the fields of ``draft`` that it
        lacks, each once, and in how many blocks."""
        within = {folded(value.text) for value in draft.values}
        found: dict[str, str] = {}
        for name in FIELDS:
            if name in draft.fields:
                for text in self._in_use(name):
                    if folded(text) not in within:
                        found.setdefault(folded(text), text)
        return [(text, self.uses(draft, text)) for text in found.values()]

    def user_of(self, name: str) -> DraftList | None:
        """The list field ``name`` uses."""
        return next((each for each in self.drafts if name in each.fields), None)

    def name_problem(self, draft: DraftList, name: str) -> str:
        """Why ``draft`` cannot be called ``name``, or empty."""
        if not name.strip():
            return tr("A list needs a name.")
        if any(each is not draft and folded(each.name) == folded(name) for each in self.drafts):
            return tr("There is another list called {name}.", name=name.strip())
        return ""

    def value_problem(self, draft: DraftList, text: str, row: int | None = None) -> str:
        """Why ``draft`` cannot have ``text``, in ``row`` or as a new value;
        or empty."""
        if not text.strip():
            return tr("A value cannot be empty.")
        if any(
            at != row and folded(value.text) == folded(text)
            for at, value in enumerate(draft.values)
        ):
            return tr("{value} is already in the list.", value=text.strip())
        return ""

    # What changes it

    def add(self) -> DraftList:
        """A new list, empty, its name not taken."""
        draft = DraftList(self._free_name(tr("New list")))
        self.drafts.append(draft)
        return draft

    def duplicate(self, draft: DraftList) -> DraftList:
        """A copy of ``draft`` after it, which no field uses: a field has
        one list."""
        copy = DraftList(
            self._free_name(tr("{name} - copy", name=draft.name)),
            list(draft.values),
            [],
            draft.others,
            draft.alphabetical,
            draft.required,
        )
        self.drafts.insert(self._at(draft) + 1, copy)
        return copy

    def delete(self, draft: DraftList) -> None:
        """Takes ``draft`` away; the blocks keep their values."""
        del self.drafts[self._at(draft)]

    def rename(self, draft: DraftList, name: str) -> None:
        if not self.name_problem(draft, name):
            draft.name = name.strip()[:MAX_TEXT]

    def add_value(self, draft: DraftList, text: str, row: int | None = None) -> None:
        """Puts value ``text`` in ``row``, or last."""
        if not self.value_problem(draft, text):
            at = len(draft.values) if row is None else row
            draft.values.insert(at, CadListValue(text.strip()[:MAX_TEXT]))

    def edit_value(
        self,
        draft: DraftList,
        row: int,
        *,
        text: str | None = None,
        code: str | None = None,
        description: str | None = None,
    ) -> None:
        """Changes the value of ``row``; another text goes to every block
        that has it."""
        old = draft.values[row]
        new = old.text if text is None or self.value_problem(draft, text, row) else text.strip()
        draft.values[row] = CadListValue(
            new[:MAX_TEXT],
            old.code if code is None else code.strip()[:MAX_TEXT],
            old.description if description is None else description.strip()[:MAX_TEXT],
        )
        if draft.values[row].text != old.text:
            self._replace(draft, old.text, draft.values[row].text)

    def remove_value(self, draft: DraftList, row: int, replacement: str | None = None) -> None:
        """Takes the value of ``row`` away; the blocks that have it get
        ``replacement``, if given: another value, or none (empty)."""
        old = draft.values.pop(row)
        if replacement is not None:
            self._replace(draft, old.text, replacement)

    def move_value(self, draft: DraftList, row: int, to: int) -> int:
        """Moves the value of ``row`` to ``to``, within the list; where it
        is then."""
        to = min(max(to, 0), len(draft.values) - 1)
        draft.values.insert(to, draft.values.pop(row))
        return to

    def assign(self, draft: DraftList, name: str, used: bool) -> None:
        """Field ``name`` uses ``draft``, and no other list, or not. A list
        still empty takes the values the drawing has there."""
        for each in self.drafts:
            if name in each.fields:
                each.fields.remove(name)
        if used:
            draft.fields.append(name)
            if not draft.values:
                self.add_outside(draft)

    def add_outside(self, draft: DraftList) -> None:
        """Adds to ``draft`` the values its fields have and it lacks."""
        draft.values += [CadListValue(text) for text, _uses in self.outside(draft)]

    def _replace(self, draft: DraftList, old: str, new: str) -> None:
        for values in self._blocks.values():
            for name in draft.fields:
                if folded(values[name]) == folded(old):
                    values[name] = new

    def _in_use(self, name: str) -> list[str]:
        """The values the blocks have in field ``name``, each once, sorted."""
        found: dict[str, str] = {}
        for values in self._blocks.values():
            if values[name]:
                found.setdefault(folded(values[name]), values[name])
        return sorted(found.values(), key=str.lower)

    def _at(self, draft: DraftList) -> int:
        return next(at for at, each in enumerate(self.drafts) if each is draft)

    def _free_name(self, name: str) -> str:
        taken = {folded(each.name) for each in self.drafts}
        free, number = name, 2
        while folded(free) in taken:
            free, number = f"{name} {number}", number + 1
        return free
