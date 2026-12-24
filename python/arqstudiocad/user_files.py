"""Writing the files the user's own things are kept in, such as the custom
palettes and the library of lists: whole or not at all, and never over one
that could not be read."""

import json
import logging
import os
from collections.abc import Mapping
from pathlib import Path
from typing import Any

_log = logging.getLogger(__name__)


def write_whole(path: Path, contents: Mapping[str, Any]) -> None:
    """Writes ``contents`` to ``path`` as JSON: to a file beside it first,
    then put in its place."""
    write_text_whole(path, json.dumps(contents, ensure_ascii=False, indent=2) + "\n")


def write_text_whole(path: Path, text: str) -> None:
    """Writes ``text`` to ``path`` as :func:`write_whole` does."""
    partial = path.with_name(path.name + ".tmp")
    partial.write_text(text, encoding="utf-8", newline="\n")
    os.replace(partial, path)


def keep_aside(path: Path) -> None:
    """Gives ``path``, a file that could not be read, another name beside
    it, so it is not lost to the one written in its place."""
    if not path.exists():
        return
    aside = path.with_name(path.stem + ".unreadable" + path.suffix)
    index = 1
    while aside.exists():
        index += 1
        aside = path.with_name(f"{path.stem}.unreadable-{index}{path.suffix}")
    os.replace(path, aside)
    _log.warning("The unreadable file %s was kept as %s", path, aside)
