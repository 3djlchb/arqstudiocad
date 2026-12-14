"""The user's command aliases (Interface Settings' Command Aliases, ADR
0055 D4), as AutoCAD keeps them in ``acad.pgp`` and edits them with
ALIASEDIT.

The aliases that come with the application are each command's English
aliases and the names the active language adds (``commands.json``). The
user adds aliases of their own and turns built-in ones off; a built-in
alias is never deleted. A user alias of the same name as a built-in one
replaces it. These are the user's settings, one set for every workspace,
never written into the catalogs. No Qt here: the window keeps them.
"""

import json
from collections.abc import Mapping
from dataclasses import dataclass, field

from arqstudiocad.i18n import fold_name


@dataclass(frozen=True)
class AliasSettings:
    """The user's aliases, each to the English name of its command, and the
    built-in aliases turned off; every name folded (upper case, no
    accents)."""

    user: Mapping[str, str] = field(default_factory=dict)
    disabled: frozenset[str] = frozenset()

    def __post_init__(self) -> None:
        object.__setattr__(self, "user", {fold_name(a): fold_name(c) for a, c in self.user.items()})
        object.__setattr__(self, "disabled", frozenset(fold_name(a) for a in self.disabled))

    @property
    def empty(self) -> bool:
        """Whether it changes nothing: the built-in aliases alone."""
        return not self.user and not self.disabled

    def to_json(self) -> str:
        """As the window keeps it in the user's settings."""
        return json.dumps(
            {"user": dict(sorted(self.user.items())), "disabled": sorted(self.disabled)}
        )

    @staticmethod
    def from_json(value: object) -> "AliasSettings":
        """Read back from the settings; what is not one is left out, so a
        damaged setting never stops commands from being found."""
        if not isinstance(value, str):
            return AliasSettings()
        try:
            data = json.loads(value)
        except ValueError:
            return AliasSettings()
        if not isinstance(data, dict):
            return AliasSettings()
        user = data.get("user")
        disabled = data.get("disabled")
        return AliasSettings(
            {
                alias: command
                for alias, command in (user.items() if isinstance(user, dict) else ())
                if isinstance(alias, str) and isinstance(command, str)
            },
            frozenset(
                alias
                for alias in (disabled if isinstance(disabled, list) else ())
                if isinstance(alias, str)
            ),
        )


@dataclass(frozen=True)
class AliasRow:
    """One alias, as the Command Aliases page lists it: the alias, the
    English name of its command, the language that adds it (``"en"`` for
    English aliases, the active language's code for its names, ``""`` for
    the user's), whether it is the user's, and whether it works."""

    alias: str
    command: str
    language: str
    user: bool
    enabled: bool = True
