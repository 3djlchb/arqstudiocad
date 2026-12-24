"""How each dropdown opens (ADR 0060 D5): its rows, scroll bar, width,
search field, samples and order. They are the user's, the same in every
workspace, kept in the settings file by the dropdown's fixed key
(``dropdowns/<key>/rows``); only what differs from the defaults is written.

This module is read at start-up; what every dropdown is and holds is in
``predefined_lists``, read when Interface Settings opens."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, fields, replace

from PySide6.QtCore import QSettings

from arqstudiocad.i18n import fold_name, tr

#: The rows a dropdown shows when it opens; the rest scroll (ADR 0060 D4).
DROPDOWN_ROWS = 10
#: The rows a list may be given.
FEWEST_ROWS, MOST_ROWS = 5, 30

#: The settings' group in the settings file.
DROPDOWNS_SETTING = "dropdowns"

#: What each setting may be, its default first.
BARS = ("needed", "always")
WIDTHS = ("longest", "control")
SEARCHES = ("long", "always", "never")
ORDERS = ("drawing", "alphabetical")
CHOICES = {"bar": BARS, "width": WIDTHS, "search": SEARCHES, "order": ORDERS}


@dataclass(frozen=True)
class ListSettings:
    """How one dropdown opens; made without arguments, the defaults."""

    rows: int = DROPDOWN_ROWS
    #: ``needed``: a scroll bar only when not all rows fit.
    bar: str = BARS[0]
    #: ``longest``: as wide as its longest row; ``control``: as its control.
    width: str = WIDTHS[0]
    #: ``long``: a search field when it holds more rows than it shows.
    search: str = SEARCHES[0]
    #: The color, line or picture beside each name.
    samples: bool = True
    #: ``drawing``: as it is filled; ``alphabetical``, see `ordered_rows`.
    order: str = ORDERS[0]

    def searched(self, count: int) -> bool:
        """Whether a list of ``count`` rows opens with a search field."""
        return self.search == "always" or (self.search == "long" and count > self.rows)

    def scrolled(self, count: int) -> bool:
        """Whether a list of ``count`` rows opens with a scroll bar."""
        return self.bar == "always" or count > self.rows


DEFAULTS = ListSettings()

_in_use: dict[str, ListSettings] = {}


def settings_of(key: str) -> ListSettings:
    """How the dropdown ``key`` opens now."""
    return _in_use.get(key, DEFAULTS)


def settings_in_use() -> dict[str, ListSettings]:
    """The lists that do not open as the defaults, by their key."""
    return dict(_in_use)


def use_settings(lists: Mapping[str, ListSettings]) -> None:
    """Every dropdown opens as ``lists`` says from now on."""
    _in_use.clear()
    _in_use.update({key: look for key, look in lists.items() if look != DEFAULTS})


def saved_settings(settings: QSettings | None) -> dict[str, ListSettings]:
    """The lists' settings kept in ``settings``; a value that is not one of
    a setting's own is its default."""
    if settings is None:
        return {}
    lists = {}
    settings.beginGroup(DROPDOWNS_SETTING)
    try:
        for key in settings.childGroups():
            look = DEFAULTS
            for name, among in CHOICES.items():
                if (value := settings.value(f"{key}/{name}")) in among:
                    look = replace(look, **{name: value})
            try:
                rows = int(str(settings.value(f"{key}/rows")))
            except ValueError:
                rows = DROPDOWN_ROWS
            if FEWEST_ROWS <= rows <= MOST_ROWS:
                look = replace(look, rows=rows)
            # An INI file keeps it as text.
            if settings.value(f"{key}/samples") in (False, "false"):
                look = replace(look, samples=False)
            if look != DEFAULTS:
                lists[key] = look
    finally:
        settings.endGroup()
    return lists


def save_settings(settings: QSettings, lists: Mapping[str, ListSettings]) -> None:
    """Keeps ``lists`` in ``settings``, and nothing of any other list."""
    settings.remove(DROPDOWNS_SETTING)
    for key, look in lists.items():
        for field in fields(ListSettings):
            value = getattr(look, field.name)
            if value != field.default:
                settings.setValue(f"{DROPDOWNS_SETTING}/{key}/{field.name}", value)


def ordered_rows(names: Sequence[str | None]) -> list[int]:
    """The rows of ``names`` in alphabetical order, None a separator:
    ByLayer, ByBlock, Default and *Varies* stay first and what opens a
    dialog (its name ends in …) last, after the separator. A number in a
    name counts as one: 2 before 10."""
    first = (tr("*Varies*"), tr("ByLayer"), tr("ByBlock"), tr("Default"))

    def place(row: int) -> tuple[int, int, list[tuple[int, float, str]]]:
        name = names[row]
        if name is None:
            return 2, row, []
        if name in first:
            return 0, first.index(name), []
        if name.endswith("…"):
            return 3, row, []
        return 1, 0, _natural(name)

    return sorted(range(len(names)), key=place)


def matches(name: str, typed: str) -> bool:
    """Whether ``name`` holds what was ``typed``, in any case and with or
    without its accents."""
    return fold_name(typed) in fold_name(name)


def _natural(name: str) -> list[tuple[int, float, str]]:
    """``name`` as its words and numbers, each compared with its like."""
    parts: list[tuple[int, float, str]] = []
    word = digits = ""
    for letter in fold_name(name) + "\0":
        if letter.isdecimal():
            if word:
                parts.append((1, 0, word))
                word = ""
            digits += letter
            continue
        if digits:
            parts.append((0, float(digits), ""))
            digits = ""
        word += letter
    parts.append((1, 0, word.rstrip("\0")))
    return parts
