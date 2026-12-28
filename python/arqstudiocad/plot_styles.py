"""The plot style tables a sheet can be plotted with (ADR 0074 D2): the
`.ctb` files in the user's own folder, and ours. A drawing keeps only a
table's name; here it finds its file.

Ours are made by the core, not files: Monochrome, Grayscale and Screening,
by the names AutoCAD gives the same tables. One of the user's by the same name
goes before."""

import logging
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from arqstudiocad.core import CadDocument, CadLayout, CadPlotStyles
from arqstudiocad.i18n import tr
from arqstudiocad.user_files import write_bytes_whole

_log = logging.getLogger(__name__)

#: The folder of the user's, in their settings folder.
FOLDER = "plot_styles"
SUFFIX = ".ctb"
#: That of the tables by names, which are kept as read and not used yet.
BY_NAME_SUFFIX = ".stb"
#: The largest file read: a table is a few kilobytes.
LARGEST = 4 * 1024 * 1024

#: Ours, by the name a drawing keeps.
OURS: dict[str, Callable[[], CadPlotStyles]] = {
    "monochrome.ctb": CadPlotStyles.monochrome,
    "grayscale.ctb": CadPlotStyles.grayscale,
    "Screening 25%.ctb": lambda: CadPlotStyles.screened(25),
    "Screening 50%.ctb": lambda: CadPlotStyles.screened(50),
    "Screening 75%.ctb": lambda: CadPlotStyles.screened(75),
}
#: Tables every program brings by a name we do not offer: AutoCAD's first
#: one, which changes nothing, and ProgeCAD's grays.
_KNOWN: dict[str, Callable[[], CadPlotStyles]] = {
    "acad.ctb": lambda: CadPlotStyles.screened(100),
    "screening 100%.ctb": lambda: CadPlotStyles.screened(100),
    "greyscale.ctb": CadPlotStyles.grayscale,
}

#: What a sheet's table is: none named, one we have, one we do not, or one by
#: names.
type State = Literal["none", "found", "missing", "by_name"]
#: What came of bringing a file: in the folder now, there already, one by its
#: name but not the same, or why it cannot be used.
type Outcome = Literal[
    "brought", "same", "taken", "not_a_table", "by_name", "damaged", "unreadable"
]


@dataclass(frozen=True, slots=True)
class _Read:
    """A file as it was read, and what it was like then."""

    stamp: tuple[int, int]
    table: CadPlotStyles | None


class PlotStyleLibrary:
    """The tables, by name whatever its capitals. ``folder`` is the user's;
    without one, only ours."""

    def __init__(self, folder: Path | None = None) -> None:
        self.folder = folder
        self._read: dict[Path, _Read] = {}

    def _files(self) -> dict[str, Path]:
        """The user's files, by their name in small letters."""
        if self.folder is None:
            return {}
        try:
            found = sorted(self.folder.iterdir())
        except OSError:
            return {}
        return {path.name.casefold(): path for path in found if path.suffix.casefold() == SUFFIX}

    def names(self) -> list[str]:
        """Every table there is: ours, then the user's by name."""
        files = self._files()
        ours = {name.casefold() for name in OURS}
        own = sorted(
            (path.name for key, path in files.items() if key not in ours), key=str.casefold
        )
        return [*OURS, *own]

    def find(self, name: str) -> CadPlotStyles | None:
        """The table called ``name``; None when there is none, or its file
        cannot be used."""
        wanted = name.strip().casefold()
        path = self._files().get(wanted)
        if path is not None:
            return self._table(path)
        ours = {key.casefold(): make for key, make in OURS.items()} | _KNOWN
        make = ours.get(wanted)
        return None if make is None else make()

    def _table(self, path: Path) -> CadPlotStyles | None:
        """What ``path`` holds, read again only when it changed."""
        try:
            stat = path.stat()
            stamp = (stat.st_mtime_ns, stat.st_size)
            kept = self._read.get(path)
            if kept is None or kept.stamp != stamp:
                kept = _Read(stamp, _table_of(path))
                self._read[path] = kept
        except OSError:
            _log.warning("The plot style table %s could not be read", path, exc_info=True)
            return None
        return kept.table

    def state(self, name: str) -> State:
        """What the table a sheet names is to us."""
        if not name.strip():
            return "none"
        if name.strip().casefold().endswith(BY_NAME_SUFFIX):
            return "by_name"
        return "missing" if self.find(name) is None else "found"

    def shown_with(self, document: CadDocument, layout: int) -> CadPlotStyles | None:
        """The table the sheet of ``layout`` is seen with now: the one it
        names, when it is to be seen as plotted (D4)."""
        sheet = sheet_of(document, layout)
        if sheet is None or not sheet.plot_styles_shown:
            return None
        return self.find(sheet.plot_styles)

    def bring_in(self, path: Path, replace: bool = False) -> Outcome:
        """Copies the table ``path`` to the user's folder; the original is
        not touched. Another by its name there is left, unless ``replace``."""
        if self.folder is None:
            return "unreadable"
        try:
            if path.stat().st_size > LARGEST:
                return "not_a_table"
            contents = path.read_bytes()
        except OSError:
            _log.warning("The plot style table %s could not be read", path, exc_info=True)
            return "unreadable"
        try:
            CadPlotStyles.read(contents)
        except ValueError as problem:
            return _why(problem)
        there = self._files().get(path.name.casefold())
        try:
            if there is not None:
                if there.read_bytes() == contents:
                    return "same"
                if not replace:
                    return "taken"
            self.folder.mkdir(parents=True, exist_ok=True)
            write_bytes_whole(there or self.folder / path.name, contents)
        except OSError:
            _log.warning("The plot style table %s was not copied", path, exc_info=True)
            return "unreadable"
        return "brought"


def _why(problem: ValueError) -> Outcome:
    match str(problem):
        case "by_name":
            return "by_name"
        case "damaged":
            return "damaged"
        case _:
            return "not_a_table"


def _table_of(path: Path) -> CadPlotStyles | None:
    """The table in ``path``; None when it holds none."""
    if path.stat().st_size > LARGEST:
        return None
    try:
        return CadPlotStyles.read(path.read_bytes())
    except ValueError as problem:
        _log.warning("%s is not a plot style table we can use: %s", path, problem)
        return None


def table_text(name: str) -> str:
    """The table a sheet names, as it is said."""
    return name or tr("None")


def sheet_of(document: CadDocument, layout: int) -> CadLayout | None:
    return next((each for each in document.layouts if each.id == layout), None)


def tables_in(path: Path) -> list[Path]:
    """The table ``path`` is, or those in the folder it is."""
    if not path.is_dir():
        return [path]
    return sorted(each for each in path.iterdir() if each.suffix.casefold() == SUFFIX)
