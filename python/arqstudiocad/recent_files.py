"""The drawings opened last, for File > Open Recent and the start page: the
newest first, without repeats, at most :data:`LIMIT`, and the pinned ones,
which stay first whatever their age and do not count towards the limit
(ADR 0063 D3, ADR 0065 D2). No Qt: the window stores the lists in its
settings and builds the menu and the page from them."""

import math
import os
from collections.abc import Iterable
from pathlib import Path

#: How many drawings the list keeps, as AutoCAD's default; the pinned ones
#: come on top of these.
LIMIT = 10


def _key(path: Path) -> str:
    """What :func:`same_file` compares."""
    return os.path.normcase(os.path.abspath(path))


def same_file(a: Path, b: Path) -> bool:
    """The same file, as the operating system compares names (Windows
    ignores case)."""
    return _key(a) == _key(b)


class RecentFiles:
    """The recent drawings: the pinned first, then the others, each group
    newest first."""

    def __init__(
        self,
        paths: Iterable[str | Path] = (),
        limit: int = LIMIT,
        pinned: Iterable[str | Path] = (),
        used: Iterable[str] = (),
    ) -> None:
        """``used``: when each was last used, as :meth:`used_strings`
        gives it; an entry that does not read so is left out."""
        self.limit = limit
        self._used: dict[str, float] = {}
        for entry in used:
            seconds, _space, name = entry.partition(" ")
            try:
                when = float(seconds)
            except ValueError:
                continue
            if name and math.isfinite(when):
                self._used[_key(Path(name))] = when
        #: Every drawing kept, newest first, pinned or not.
        self._paths: list[Path] = []
        self._pinned: list[Path] = [Path(os.path.abspath(p)) for p in pinned if str(p)]
        for path in reversed(list(paths)):
            if str(path):
                self.add(Path(path))
        # A pinned drawing missing from the list (an older settings file)
        # is kept, the oldest.
        for path in self._pinned:
            if not any(same_file(path, p) for p in self._paths):
                self._paths.append(path)

    @property
    def paths(self) -> list[Path]:
        """The list as shown: the pinned first, then the others."""
        pinned = [p for p in self._paths if self.is_pinned(p)]
        return pinned + [p for p in self._paths if not self.is_pinned(p)]

    @property
    def pinned(self) -> list[Path]:
        return [p for p in self._paths if self.is_pinned(p)]

    def is_pinned(self, path: Path) -> bool:
        return any(same_file(path, p) for p in self._pinned)

    def last_used(self, path: Path) -> float | None:
        """When ``path`` was last opened or saved, in seconds since the
        epoch; None when it was not kept (an older settings file)."""
        return self._used.get(_key(path))

    def add(self, path: Path, when: float | None = None) -> None:
        """``path`` was opened or saved, at ``when`` if given: it goes
        first (of its group)."""
        if when is not None:
            self._used[_key(path)] = when
        self._paths = [Path(os.path.abspath(path))] + [
            p for p in self._paths if not same_file(p, path)
        ]
        self._trim()

    def pin(self, path: Path, pinned: bool = True) -> None:
        """Pins ``path`` (it must be in the list) or unpins it; an unpinned
        drawing goes back among the others by its age, and the oldest leave
        if they are more than :attr:`limit`."""
        if not any(same_file(path, p) for p in self._paths):
            return
        self._pinned = [p for p in self._pinned if not same_file(p, path)]
        if pinned:
            self._pinned.append(Path(os.path.abspath(path)))
        self._trim()

    def remove(self, path: Path) -> None:
        self._paths = [p for p in self._paths if not same_file(p, path)]
        self._pinned = [p for p in self._pinned if not same_file(p, path)]

    def clear(self) -> None:
        """Empties the list but for the pinned drawings (ADR 0065 D2)."""
        self._paths = [p for p in self._paths if self.is_pinned(p)]

    def to_strings(self) -> list[str]:
        """The list as settings store it: every drawing, newest first."""
        return [str(p) for p in self._paths]

    def pinned_strings(self) -> list[str]:
        """The pinned drawings as settings store them."""
        return [str(p) for p in self.pinned]

    def used_strings(self) -> list[str]:
        """When each drawing was last used, as settings store it: the
        seconds, a space, its path."""
        return [
            f"{int(when)} {path}"
            for path in self._paths
            if (when := self.last_used(path)) is not None
        ]

    def _trim(self) -> None:
        kept: list[Path] = []
        others = 0
        for path in self._paths:
            if self.is_pinned(path):
                kept.append(path)
            elif others < self.limit:
                kept.append(path)
                others += 1
        self._paths = kept
