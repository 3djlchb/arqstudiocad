"""The kinds of plan of the sheets, and how each numbers its own (ADR 0074
D12, P3): A-01, A-02… for architecture, S-01… for structures. The user has one
list for every drawing; a sheet says its kind whole, so that a drawing of
somebody else's numbers its next ones as they did."""

import json
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from arqstudiocad.core import CadDocument
from arqstudiocad.i18n import current_language, tr
from arqstudiocad.layout_making import find_layout, next_name
from arqstudiocad.user_files import keep_aside, write_whole

#: The file with the user's, in the folder of their templates.
KINDS_FILE: Final = "plan_kinds.json"
#: How many figures a number may be said to have.
FIGURES: Final = range(1, 4)
#: What no layout may have in its name, and so neither may a prefix.
FORBIDDEN: Final = '<>/\\":;?*|,=`'
#: What the numbers of the usual kinds start with in each language.
_PREFIXES: Final[Mapping[str, tuple[str, str, str, str]]] = {
    "en": ("A-", "S-", "P-", "E-"),
    "es": ("A-", "E-", "IS-", "IE-"),
}


@dataclass(frozen=True, slots=True)
class PlanKind:
    """A kind of plan: its name, what its numbers start with, and how many
    figures they have at least."""

    name: str
    prefix: str
    digits: int = 2

    def number(self, count: int) -> str:
        """The number of the sheet ``count`` of it."""
        return f"{self.prefix}{count:0{self.digits}d}"

    def split(self, name: str) -> tuple[int, str]:
        """The number and the title of a sheet of it called ``name``; 0 when
        it has none."""
        if name.casefold().startswith(self.prefix.casefold()):
            found = re.match(r"([0-9]{1,9})(?:\s+(.*))?$", name[len(self.prefix) :], re.DOTALL)
            if found is not None:
                return int(found[1]), (found[2] or "").strip()
        return 0, name

    def same(self, other: "PlanKind | None") -> bool:
        """Whether ``other`` is called as this one."""
        return other is not None and self.name.casefold() == other.name.casefold()

    def core(self) -> tuple[str, str, int]:
        return self.name, self.prefix, self.digits


def usual_kinds() -> list[PlanKind]:
    """Those there are until the user says others."""
    names = (
        tr("Architecture"),
        tr("Structures"),
        tr("Plumbing"),
        tr("Electrical"),
    )
    prefixes = _PREFIXES.get(current_language(), _PREFIXES["en"])
    return [PlanKind(name, prefix) for name, prefix in zip(names, prefixes, strict=True)]


class KindsFile:
    """The user's list. Without a ``folder`` it is the usual one, and is not
    kept."""

    def __init__(self, folder: Path | None = None) -> None:
        self._path = None if folder is None else folder / KINDS_FILE

    def load(self) -> list[PlanKind]:
        """The user's, or the usual ones when they said none or their file
        cannot be read."""
        if self._path is None:
            return usual_kinds()
        try:
            data = json.loads(self._path.read_text(encoding="utf-8"))
            return _read(data["kinds"])
        except (OSError, ValueError, KeyError, TypeError):
            return usual_kinds()

    def save(self, kinds: Iterable[PlanKind]) -> None:
        """Keeps ``kinds``. A file that could not be read is left beside.
        Raises ``OSError``."""
        if self._path is None:
            raise OSError("there is no folder for the kinds of plan")
        self._path.parent.mkdir(parents=True, exist_ok=True)
        try:
            _read(json.loads(self._path.read_text(encoding="utf-8"))["kinds"])
        except OSError:
            pass
        except (ValueError, KeyError, TypeError):
            keep_aside(self._path)
        rows = [{"name": k.name, "prefix": k.prefix, "digits": k.digits} for k in kinds]
        write_whole(self._path, {"kinds": rows})


def _read(rows: object) -> list[PlanKind]:
    """What a file says; raises ``ValueError`` when they are none."""
    if not isinstance(rows, list):
        raise ValueError("not a list")
    kinds = []
    for row in rows:
        name, prefix, digits = row["name"], row["prefix"], row["digits"]
        if not (isinstance(name, str) and isinstance(prefix, str) and isinstance(digits, int)):
            raise ValueError("not a kind of plan")
        kinds.append(PlanKind(name, prefix, digits))
    if kinds_problem(kinds):
        raise ValueError("kinds that cannot be")
    return kinds


def kinds_problem(kinds: Sequence[PlanKind]) -> str:
    """Why ``kinds`` cannot be a list; empty when they can."""
    if any(not each.name.strip() for each in kinds):
        return tr("A kind has no name.")
    if len({each.name.casefold() for each in kinds}) < len(kinds):
        return tr("Two kinds are called alike.")
    if any(each in FORBIDDEN or ord(each) < 32 for kind in kinds for each in kind.prefix):
        return tr("A name cannot have any of {characters}", characters=FORBIDDEN)
    if any(kind.prefix[-1:].isdigit() for kind in kinds):
        return tr("What a number starts with cannot end in a figure.")
    if len({each.prefix.casefold() for each in kinds}) < len(kinds):
        return tr("The numbers of two kinds start alike.")
    if any(each.digits not in FIGURES for each in kinds):
        return tr("A number has from 1 to 3 figures.")
    return ""


# In a drawing


def kind_of(document: CadDocument, layout: int) -> PlanKind | None:
    """The kind of plan ``layout`` is, if one is said."""
    said = document.sheet_kind(layout)
    return None if said is None else PlanKind(*said)


def kinds_for(document: CadDocument, own: Sequence[PlanKind]) -> list[PlanKind]:
    """The user's ``own``, then those only the sheets of ``document`` have."""
    kinds = list(own)
    for each in document.layouts:
        kind = kind_of(document, each.id)
        if kind is not None and not any(kind.same(other) for other in kinds):
            kinds.append(kind)
    return kinds


def next_sheet(document: CadDocument, kind: PlanKind, title: str = "", apart: int = 0) -> str:
    """How the next sheet of ``kind`` is called, ``title`` after its number:
    the one after the last there is, ``apart`` not counted."""
    last = 0
    for each in document.layouts:
        its = kind_of(document, each.id)
        if each.id != apart and its is not None and kind.same(its):
            last = max(last, its.split(each.name)[0], kind.split(each.name)[0])
    taken = {each.name.casefold() for each in document.layouts if each.id != apart}
    while True:
        last += 1
        name = f"{kind.number(last)} {title}".strip()
        if name.casefold() not in taken:
            return name


def title_of(document: CadDocument, layout: int, known: Iterable[PlanKind] = ()) -> str:
    """What ``layout`` is called without the number of its kind, or of one of
    ``known``; nothing for one with the name of a new one."""
    name = next(each.name for each in document.layouts if each.id == layout)
    its = kind_of(document, layout)
    kinds: list[PlanKind] = [*([] if its is None else [its]), *known]
    for kind in kinds:
        number, title = kind.split(name)
        if number:
            return title
    # One that is called as those just made: Layout3 says nothing of it.
    new = tr("Layout{number}", number="")
    return "" if re.fullmatch(re.escape(new) + "[0-9]+", name, re.IGNORECASE) else name


def name_with(
    document: CadDocument, layout: int, kind: PlanKind | None, known: Iterable[PlanKind] = ()
) -> str:
    """How ``layout`` is called once it is of ``kind``: the next number of it
    and its title, or its title alone. One that somebody numbered by hand
    keeps its number; that of another kind of ``known`` goes."""
    now = kind_of(document, layout)
    name = next(each.name for each in document.layouts if each.id == layout)
    if (kind is None and now is None) or (kind is not None and kind.same(now)):
        return name
    if kind is not None and kind.split(name)[0]:
        return name
    title = title_of(document, layout, known)
    if kind is not None:
        return next_sheet(document, kind, title, layout)
    taken = find_layout(document, title) if title else None
    free = title and (taken is None or taken.id == layout)
    return title if free else next_name(document)


def copy_name(document: CadDocument, layout: int, usual: str) -> str:
    """What a copy of ``layout`` is offered to be called: the next number of
    its kind and its title; ``usual`` for one without a number."""
    kind = kind_of(document, layout)
    name = next(each.name for each in document.layouts if each.id == layout)
    if kind is None or not kind.split(name)[0]:
        return usual
    return next_sheet(document, kind, kind.split(name)[1])


@dataclass(frozen=True, slots=True)
class Renumbered:
    """What the sheets of a drawing become when the kinds change."""

    names: list[tuple[int, str]]
    kinds: list[tuple[int, PlanKind]]

    def give(self, document: CadDocument) -> None:
        """Does it, in the undo step that is open. Raises ``CadError``."""
        for layout, kind in self.kinds:
            document.set_sheet_kind(layout, kind.core())
        document.rename_layouts(self.names)


def renumbered(
    document: CadDocument, become: Mapping[str, PlanKind], again: bool = False
) -> Renumbered:
    """The sheets of ``document`` once the kind called as each key of
    ``become``, in lower case, is what it says there. Each keeps its number,
    unless they are numbered ``again``, in the order of their tabs, or it has
    none: then it takes the next."""
    names: list[tuple[int, str]] = []
    kinds: list[tuple[int, PlanKind]] = []
    waiting: list[tuple[int, PlanKind, str]] = []
    counts: dict[str, int] = {}
    others = {each.name.casefold() for each in document.layouts}
    for each in document.layouts:
        was = kind_of(document, each.id)
        now = None if was is None else become.get(was.name.casefold())
        if was is None or now is None:
            continue
        others.discard(each.name.casefold())
        if now != was:
            kinds.append((each.id, now))
        number, title = was.split(each.name)
        if not number:
            title = title_of(document, each.id)
        if again or not number:
            waiting.append((each.id, now, title))
            continue
        counts[now.name] = max(counts.get(now.name, 0), number)
        names.append((each.id, f"{now.number(number)} {title}".strip()))
    taken = others | {name.casefold() for _, name in names}
    for layout, kind, title in waiting:
        while True:
            counts[kind.name] = counts.get(kind.name, 0) + 1
            name = f"{kind.number(counts[kind.name])} {title}".strip()
            if name.casefold() not in taken:
                break
        taken.add(name.casefold())
        names.append((layout, name))
    return Renumbered(names, kinds)


__all__ = [
    "FIGURES",
    "FORBIDDEN",
    "KINDS_FILE",
    "KindsFile",
    "PlanKind",
    "Renumbered",
    "copy_name",
    "kind_of",
    "kinds_for",
    "kinds_problem",
    "name_with",
    "next_sheet",
    "renumbered",
    "title_of",
    "usual_kinds",
]
