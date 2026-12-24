"""The user's own hatch patterns (ADR 0070 D2): one `.pat` file in their
settings folder, for every drawing, in millimetres. The bundled patterns are
in files of their own, so an update never touches these.

A file with something wrong in it, which somebody may have changed by hand,
is kept under another name before it is written again: what could not be
read is not lost."""

import logging
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path

from arqstudiocad.hatch_patterns import (
    MILLIMETRES,
    HatchPattern,
    patterns_text,
    read_patterns,
)
from arqstudiocad.user_files import keep_aside, write_text_whole

_log = logging.getLogger(__name__)

#: The file in the user's settings folder.
PATTERNS_FILE = "hatch_patterns.pat"


@dataclass
class PatternLibrary:
    """The user's patterns, and whether their file was read whole."""

    patterns: list[HatchPattern] = field(default_factory=list)
    readable: bool = True


def load(path: Path) -> PatternLibrary:
    """The patterns kept in ``path``: none when it does not exist, those
    that are right when something in it is not (logged)."""
    try:
        patterns, problems = read_patterns(path)
    except FileNotFoundError:
        return PatternLibrary()
    except OSError:
        _log.warning("The hatch patterns %s could not be read", path, exc_info=True)
        return PatternLibrary(readable=False)
    if problems:
        _log.warning("Something is wrong in the hatch patterns %s: %s", path, problems)
    return PatternLibrary(patterns, not problems)


def save(library: PatternLibrary, path: Path) -> None:
    """Writes ``library`` to ``path`` whole or not at all; OSError when it
    cannot be."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if not library.readable:
        keep_aside(path)
        library.readable = True
    write_text_whole(path, file_of(library.patterns))


def file_of(patterns: Iterable[HatchPattern]) -> str:
    """The text of a file with ``patterns``, in millimetres."""
    return f"; Hatch patterns, in millimetres\n;{MILLIMETRES}\n\n{patterns_text(patterns)}"
