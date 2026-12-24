"""The user's library of lists of values (ADR 0060 D6): lists for every
drawing, kept in one JSON file in the user's settings folder, as the custom
palettes (ADR 0058 D8). A drawing whose field uses one has a copy of its own,
so it never depends on a file another machine lacks.

Each list has an id, by which the drawings' copies know it, and may depend on
another of the library, by its name. The file is read defensively: a file
that is not understood whole is left alone, and kept under another name when
the library is saved."""

import json
import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from arqstudiocad.core import CadListValue, CadValueList
from arqstudiocad.list_drafts import drafts_of, new_id
from arqstudiocad.user_files import keep_aside, write_whole
from arqstudiocad.value_lists import MAX_TEXT, folded

_log = logging.getLogger(__name__)

#: The file in the user's settings folder the library is kept in.
LIBRARY_FILE = "value_lists.json"
#: The file's format, written in it.
FORMAT = 1


@dataclass
class ValueLibrary:
    """The library's lists, each with its id in ``library``, and whether the
    file they come from was read."""

    lists: list[CadValueList] = field(default_factory=list)
    readable: bool = True


def load(path: Path) -> ValueLibrary:
    """The library kept in ``path``; empty when it does not exist or cannot
    be read (logged; the file is not touched)."""
    try:
        return ValueLibrary(_lists(json.loads(path.read_text(encoding="utf-8"))))
    except FileNotFoundError:
        return ValueLibrary()
    except (OSError, ValueError, TypeError, KeyError):
        _log.warning("The library of lists %s could not be read", path, exc_info=True)
        return ValueLibrary(readable=False)


def save(library: ValueLibrary, path: Path) -> None:
    """Writes ``library`` to ``path`` whole or not at all; a file that could
    not be read is kept aside, not lost. OSError when it cannot be."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if not library.readable:
        keep_aside(path)
        library.readable = True
    write_whole(path, {"format": FORMAT, "lists": [_as_json(each) for each in library.lists]})


def _as_json(each: CadValueList) -> dict[str, Any]:
    return {
        "id": each.library,
        "name": each.name,
        "parent": each.parent,
        "others": each.others,
        "alphabetical": each.alphabetical,
        "required": each.required,
        "values": [
            {
                key: text
                for key, text in (
                    ("text", value.text),
                    ("code", value.code),
                    ("description", value.description),
                    ("parent", value.parent),
                )
                if text
            }
            for value in each.values
        ],
    }


def _lists(data: object) -> list[CadValueList]:
    """The lists of a file's contents; ValueError when it is not one of this
    format, or a list breaks what one is."""
    if not isinstance(data, Mapping) or data.get("format") != FORMAT:
        raise ValueError("format")
    lists = [_list(each) for each in data["lists"]]
    _check(lists)
    return lists


def _list(data: Mapping[str, Any]) -> CadValueList:
    return CadValueList(
        _text(data, "name"),
        [
            CadListValue(
                _text(value, "text"),
                _text(value, "code"),
                _text(value, "description"),
                _text(value, "parent"),
            )
            for value in data["values"]
        ],
        others=bool(data.get("others", False)),
        alphabetical=bool(data.get("alphabetical", False)),
        required=bool(data.get("required", False)),
        parent=_text(data, "parent"),
        library=_text(data, "id") or new_id(),
    )


def _text(data: Mapping[str, Any], key: str) -> str:
    """A text as the core takes it."""
    if not isinstance(data, Mapping):
        raise TypeError(key)
    text = data.get(key, "")
    if not isinstance(text, str) or len(text) > MAX_TEXT or not text.isprintable():
        raise ValueError(key)
    return text.strip()


def _check(lists: Sequence[CadValueList]) -> None:
    """ValueError when the lists are not as a drawing could have them."""
    names = [folded(each.name) for each in lists]
    if not all(names) or len(set(names)) != len(names):
        raise ValueError("names")
    if len({each.library for each in lists}) != len(lists):
        raise ValueError("ids")
    for draft, each in zip(drafts_of(lists), lists, strict=True):
        above, seen = draft.parent, [draft]
        while above is not None:  # one that depends on itself never ends
            if any(above is other for other in seen):
                raise ValueError("parent")
            seen.append(above)
            above = above.parent
        parents = {folded(v.text) for v in draft.parent.values} if draft.parent else set()
        if (each.parent and draft.parent is None) or any(
            value.parent and folded(value.parent) not in parents for value in each.values
        ):
            raise ValueError("parent")
        kept: dict[str, set[str]] = {}
        for value in each.values:
            places, place = kept.setdefault(folded(value.text), set()), folded(value.parent)
            if not value.text or place in places or "" in places or (places and not place):
                raise ValueError("values")
            places.add(place)
