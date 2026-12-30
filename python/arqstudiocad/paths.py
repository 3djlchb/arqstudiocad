"""Where the application's data lives, identically from source and frozen.

PyInstaller bundles keep data at the same relative paths as the repository,
so these functions are the only place that knows the difference.
"""

import sys
from functools import cache
from pathlib import Path


def is_frozen() -> bool:
    """True when running from a PyInstaller bundle."""
    return bool(getattr(sys, "frozen", False))


@cache
def package_dir() -> Path:
    """The `arqstudiocad` package directory (inside the bundle when frozen).
    Resolved once: every icon's path starts here, and resolving it each time
    cost start-up about 13 ms on the reference machine (2026-12-15)."""
    return Path(__file__).resolve().parent


def locales_dir() -> Path:
    """Folder holding one sub-folder per language pack."""
    return package_dir() / "locales"


@cache
def icons_dir() -> Path:
    """Folder holding the application's bundled SVG icons. Found once: the
    window asks for it four hundred times as it is made."""
    if is_frozen():
        return Path(sys._MEIPASS) / "resources" / "icons"  # type: ignore[attr-defined]
    return package_dir().parents[1] / "resources" / "icons"


def templates_dir() -> Path:
    """Folder holding the drawing templates shipped with the application."""
    if is_frozen():
        return Path(sys._MEIPASS) / "resources" / "templates"  # type: ignore[attr-defined]
    return package_dir().parents[1] / "resources" / "templates"


def linetypes_dir() -> Path:
    """Folder holding the bundled `.lin` libraries."""
    if is_frozen():
        return Path(sys._MEIPASS) / "resources" / "linetypes"  # type: ignore[attr-defined]
    return package_dir().parents[1] / "resources" / "linetypes"


def patterns_dir() -> Path:
    """Folder holding the bundled hatch patterns, `.pat` files."""
    if is_frozen():
        return Path(sys._MEIPASS) / "resources" / "patterns"  # type: ignore[attr-defined]
    return package_dir().parents[1] / "resources" / "patterns"


def sample_template() -> Path:
    """The sample template (ADR 0025 D7): simple architectural blocks,
    public domain (CC0 1.0), made by `tools/make_sample_template.py`."""
    return templates_dir() / "arqstudiocad-sample.dwt"


def sheet_template(language: str) -> Path:
    """The sheets with our title blocks (ADR 0072 D7) in ``language``, or in
    English: public domain (CC0 1.0), made by
    `tools/make_sheet_templates.py`."""
    file = templates_dir() / f"arqstudiocad-sheets.{language}.dwt"
    return file if file.is_file() else templates_dir() / "arqstudiocad-sheets.en.dwt"


def title_blocks_template(language: str) -> Path:
    """Our title blocks (ADR 0074 D13) in ``language``, or in English: public
    domain (CC0 1.0), made by `tools/make_sheet_templates.py`."""
    file = templates_dir() / f"arqstudiocad-title-blocks.{language}.dwt"
    return file if file.is_file() else templates_dir() / "arqstudiocad-title-blocks.en.dwt"


PORTABLE_MARKER = "portable.txt"


def portable_dir() -> Path | None:
    """Folder of a portable installation, or None.

    A frozen build is portable when `portable.txt` sits next to its
    executable; settings then live in that folder instead of the system
    location (Windows registry, ~/.config...).
    """
    if not is_frozen():
        return None
    folder = Path(sys.executable).resolve().parent
    return folder if (folder / PORTABLE_MARKER).is_file() else None


def authors_file() -> Path | None:
    """The AUTHORS file (single source of the credits), or None if absent."""
    if is_frozen():
        # PyInstaller sets sys._MEIPASS to the bundle's data directory.
        candidate = Path(sys._MEIPASS) / "AUTHORS"  # type: ignore[attr-defined]
    else:
        # Source checkout: python/arqstudiocad -> repository root.
        candidate = package_dir().parents[1] / "AUTHORS"
    return candidate if candidate.is_file() else None
