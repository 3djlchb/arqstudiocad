"""The drawings opened last, for File > Open Recent and the start page: the
newest first, without repeats, at most :data:`LIMIT`, and the pinned ones,
which stay first whatever their age and do not count towards the limit
(ADR 0063 D3, ADR 0065 D2). No Qt: the window stores the lists in its
settings and builds the menu and the page from them."""

import os
from collections.abc import Iterable
from pathlib import Path

#: How many drawings the list keeps, as AutoCAD's default; the pinned ones
#: come on top of these.
LIMIT = 10


def same_file(a: Path, b: Path) -> bool:
    """The same file, as the operating system compares names (Windows
    ignores case)."""
    return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


class RecentFiles:
    """The recent drawings: the pinned first, then the others, each group
    newest first."""

    def __init__(
        self,
        paths: Iterable[str | Path] = (),
        limit: int = LIMIT,
        pinned: Iterable[str | Path] = (),
    ) -> None:
        self.limit = limit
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

    def add(self, path: Path) -> None:
        """``path`` was opened or saved: it goes first (of its group)."""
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
