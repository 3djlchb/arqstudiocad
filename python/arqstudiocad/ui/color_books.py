"""The books of the color selector (ADR 0071 D3): lists of colors with a
name. None is copied: the building materials' are ours, and the web's are
the names every browser knows, which Qt has. The user's own are those they
save in the hatch manager (ADR 0070 D2)."""

from pathlib import Path

from PySide6.QtGui import QColor

from arqstudiocad.core import CadColor
from arqstudiocad.i18n import tr

#: A color of a book: its name in the user's language, and the color.
type NamedColor = tuple[str, CadColor]

#: The book of the user's own.
OWN = "own"
#: The file with the user's, once the window says which.
_own_file: Path | None = None


def keep_own_in(file: Path | None) -> None:
    """The user's colors are those of ``file``, read when they are shown."""
    global _own_file
    _own_file = file


def book_names() -> dict[str, str]:
    """The books, by what they are called in the code."""
    return {"materials": tr("Materials"), "web": tr("Web colors"), OWN: tr("Mine")}


def book_colors(book: str) -> list[NamedColor]:
    """The colors of ``book``, in its order."""
    if book == OWN:
        # Not at start-up: only this book needs the hatches' modules.
        from arqstudiocad.fill_library import load

        return [] if _own_file is None else [(s.name, s.color) for s in load(_own_file).solids]
    if book == "web":
        # Grey and gray are the same colors, spelled twice.
        names = [n for n in QColor.colorNames() if n != "transparent" and "grey" not in n]
        return [(name, _color(name)) for name in names]
    return [(name, _color(code)) for name, code in _materials()]


def _color(name: str) -> CadColor:
    color = QColor(name)
    return CadColor.from_rgb(color.red(), color.green(), color.blue())


def _materials() -> list[tuple[str, str]]:
    return [
        (tr("Light concrete"), "#b9b8b1"),
        (tr("Concrete"), "#96958e"),
        (tr("Dark concrete"), "#6b6a66"),
        (tr("Mortar"), "#a9a294"),
        (tr("Plaster"), "#ece9e1"),
        (tr("Lime wash"), "#f4f0e4"),
        (tr("Brick"), "#a9523a"),
        (tr("Light brick"), "#c9805f"),
        (tr("Roof tile"), "#b7603c"),
        (tr("Adobe"), "#b08a62"),
        (tr("Limestone"), "#d5c8a9"),
        (tr("Granite"), "#7f7c7b"),
        (tr("Slate"), "#4a5158"),
        (tr("Marble"), "#e6e3de"),
        (tr("Pine"), "#d9b382"),
        (tr("Oak"), "#b98b57"),
        (tr("Walnut"), "#6f4a32"),
        (tr("Cedar"), "#a2613f"),
        (tr("Steel"), "#8b939a"),
        (tr("Rusted steel"), "#8a4a2b"),
        (tr("Aluminum"), "#bfc4c7"),
        (tr("Copper"), "#b5703f"),
        (tr("Glass"), "#a9cdd0"),
        (tr("Insulation"), "#e6c65c"),
        (tr("Asphalt"), "#46474a"),
        (tr("Gravel"), "#a39d92"),
        (tr("Sand"), "#dcc897"),
        (tr("Soil"), "#7a5a3e"),
        (tr("Lawn"), "#6f9a49"),
        (tr("Foliage"), "#3f6b3a"),
        (tr("Water"), "#5b9fc4"),
        (tr("Sky"), "#a7cde6"),
    ]
