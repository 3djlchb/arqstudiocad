"""A plot style table while it is edited (ADR 0074 D3): the table, what is
undone, the colors chosen and what they say together. No window here."""

from collections.abc import Callable, Iterable, Sequence
from typing import Final

from arqstudiocad.core import CadPlotStyle, CadPlotStyles
from arqstudiocad.i18n import tr

#: Every index color a table has.
ALL: Final = tuple(range(1, 256))
#: Those offices plot in black, and the grays after them.
INKED: Final = tuple(range(1, 250))
GRAYS: Final = tuple(range(250, 256))
#: What says that it is as the object says, of the numbers a table has.
OWN_LINETYPE, OWN_END, OWN_JOIN, OWN_FILL = 31, 4, 5, 73
#: The widest line there can be, in hundredths of a millimeter.
WIDEST: Final = 500


class TableEdit:
    """``table`` as it is changed. Each change can be undone; those of one
    thing made at once, as it is dragged, together."""

    def __init__(self, table: CadPlotStyles) -> None:
        self.table = table
        self.colors: tuple[int, ...] = (7,)
        self._undone: list[CadPlotStyles] = []
        self._last: tuple[str, tuple[int, ...]] | None = None

    # What they say

    def style(self, color: int) -> CadPlotStyle:
        return self.table.style(color)

    def shared[T](self, what: Callable[[CadPlotStyle], T]) -> tuple[T, ...]:
        """What the chosen colors say of ``what``, each thing once: one when
        they all say the same."""
        said: list[T] = []
        for color in self.colors:
            each = what(self.style(color))
            if each not in said:
                said.append(each)
        return tuple(said)

    @property
    def widths_used(self) -> set[int]:
        """The widths some color has, which the table has to offer."""
        widths = (self.style(color).width for color in ALL)
        return {width for width in widths if width is not None}

    @property
    def changed_colors(self) -> int:
        """How many are not plotted as the objects say."""
        plain = CadPlotStyles.screened(100)
        return sum(self.style(color) != plain.style(color) for color in ALL)

    # Changing it

    def set_color(self, rgb: tuple[int, int, int] | None) -> None:
        """One that is chosen comes out as it is: no longer in gray."""
        table = self.table.with_color(self.colors, rgb)
        self._put(table if rgb is None else table.with_value(self.colors, "grayscale", 0))

    def set_width(self, width: int | None) -> None:
        self._put(self.table.with_width(self.colors, width))

    def set_value(self, what: str, value: int, dragged: bool = False) -> None:
        """Has the chosen colors say ``value`` of ``what``; what is
        ``dragged`` is undone as one."""
        self._put(
            self.table.with_value(self.colors, what, value),
            (what, self.colors) if dragged else None,
        )

    def reset(self) -> None:
        """As the objects say, in everything."""
        self._put(self.table.without(self.colors))

    def set_widths(self, widths: Iterable[int]) -> None:
        self._put(self.table.with_widths(sorted(widths)))

    def set_description(self, text: str) -> None:
        """What it says of itself; written letter by letter, undone whole."""
        self._put(self.table.with_description(text), ("description", ()))

    def set_linetype_scale(self, factor: float | None) -> None:
        self._put(self.table.with_linetype_scale(factor), ("scale", ()))

    def _put(self, table: CadPlotStyles, of: tuple[str, tuple[int, ...]] | None = None) -> None:
        if table == self.table:
            return
        if of is None or of != self._last:
            self._undone.append(self.table)
        self._last = of
        self.table = table

    @property
    def can_undo(self) -> bool:
        return bool(self._undone)

    def undo(self) -> None:
        if self._undone:
            self.table = self._undone.pop()
            self._last = None

    def settle(self) -> None:
        """What is dragged was let go: the next change is another."""
        self._last = None


def chosen_text(colors: Sequence[int]) -> str:
    """The colors chosen, as they are said."""
    which = tuple(sorted(colors))
    if not which:
        return tr("No color chosen")
    if len(which) == 1:
        return tr("Color {number}", number=which[0])
    if which[-1] - which[0] == len(which) - 1:
        return tr("Colors {first} to {last}", first=which[0], last=which[-1])
    return tr("{count} colors", count=len(which))


def linetype_names() -> tuple[tuple[int, str], ...]:
    """The linetypes of a table, by their number, the object's first."""
    names = (
        tr("Solid"),
        tr("Dashed"),
        tr("Dotted"),
        tr("Dash dot"),
        tr("Short dash"),
        tr("Medium dash"),
        tr("Long dash"),
        tr("Short dash x2"),
        tr("Medium dash x2"),
        tr("Long dash x2"),
        tr("Medium long dash"),
        tr("Medium dash short dash short dash"),
        tr("Long dash short dash"),
        tr("Long dash dot dot"),
        tr("Long dash dot"),
        tr("Medium dash dot short dash dot"),
        tr("Sparse dot"),
        tr("ISO dash"),
        tr("ISO dash space"),
        tr("ISO long dash dot"),
        tr("ISO long dash double dot"),
        tr("ISO long dash triple dot"),
        tr("ISO dot"),
        tr("ISO long dash short dash"),
        tr("ISO long dash double short dash"),
        tr("ISO dash dot"),
        tr("ISO double dash dot"),
        tr("ISO dash double dot"),
        tr("ISO double dash double dot"),
        tr("ISO dash triple dot"),
        tr("ISO double dash triple dot"),
    )
    return ((OWN_LINETYPE, tr("The object's")), *enumerate(names))


def end_names() -> tuple[tuple[int, str], ...]:
    """How lines end, by their number, the object's first."""
    names = (tr("Butt end"), tr("Square end"), tr("Round end"), tr("Diamond end"))
    return ((OWN_END, tr("The object's")), *enumerate(names))


def join_names() -> tuple[tuple[int, str], ...]:
    """How they meet, by their number, the object's first."""
    names = (tr("Miter corner"), tr("Bevel corner"), tr("Round corner"), tr("Diamond corner"))
    return ((OWN_JOIN, tr("The object's")), *enumerate(names))


def fill_names() -> tuple[tuple[int, str], ...]:
    """What areas are filled with, by its number, the object's first."""
    names = (
        tr("Solid"),
        tr("Checkerboard"),
        tr("Crosshatch"),
        tr("Diamonds"),
        tr("Horizontal bars"),
        tr("Slant left"),
        tr("Slant right"),
        tr("Square dots"),
        tr("Vertical bars"),
    )
    return ((OWN_FILL, tr("The object's")), *enumerate(names, 64))


__all__ = [
    "ALL",
    "GRAYS",
    "INKED",
    "WIDEST",
    "TableEdit",
    "chosen_text",
    "end_names",
    "fill_names",
    "join_names",
    "linetype_names",
]
