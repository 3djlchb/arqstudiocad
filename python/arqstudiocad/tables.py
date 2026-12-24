"""What a table being placed is, for TABLE and its preview (ADR 0069 D3)."""

from dataclasses import dataclass
from typing import Literal

from arqstudiocad.core import CadBlockTable

type Point = tuple[float, float]
#: The cell style of a row.
type RowKind = Literal["title", "header", "data"]
#: The first row's, the second's and all others'.
type RowKinds = tuple[RowKind, RowKind, RowKind]

#: The most columns a table has, the most data rows asked for, and the most
#: cells: the core refuses a table of more.
MOST_COLUMNS = 256
MOST_ROWS = 100_000
MOST_CELLS = 100_000


@dataclass(frozen=True, slots=True)
class TableShape:
    """A table being placed: the cursor gives where its first corner goes
    or, with ``corner``, the opposite corner of the window it fills."""

    #: How many columns; None, as many as the window holds.
    columns: int | None
    column_width: float
    #: How many data rows; None, as many as the window holds.
    data_rows: int | None
    #: The data rows' height, in lines of text.
    row_lines: int = 1
    #: The window's first corner, once picked.
    corner: Point | None = None
    #: Its table style; None, the current one.
    style: str | None = None
    #: Its rows' cell styles; None, the table style's.
    row_kinds: RowKinds | None = None
    #: The lines of one made from the blocks (D9), which the rest does not
    #: describe: the ends of each, x and y down from the first corner.
    lines: tuple[tuple[float, float, float, float], ...] = ()


@dataclass(frozen=True, slots=True)
class TableDialogState:
    """What the Insert Table dialog holds. With ``window``, the table fills
    one: of the columns and their width, and of the data rows and their
    height, one is given and the window decides the other."""

    style: str
    row_kinds: RowKinds
    column_width: float
    columns: int = 5
    data_rows: int = 1
    row_lines: int = 1
    window: bool = False
    #: With a window: the columns are given, not their width.
    fix_columns: bool = True
    #: With a window: the data rows are given, not their height.
    fix_rows: bool = False
    #: Whether the preview is shown.
    preview: bool = True
    #: Whether it is made from the drawing's blocks, and how (D9): then the
    #: columns, the rows and the window are not used. ``config`` is what
    #: Configure Block Table made of its template; None, the template as it
    #: is.
    from_blocks: bool = False
    template: str = "budget"
    config: CadBlockTable | None = None

    def shape(self) -> TableShape:
        """The table it describes."""
        return TableShape(
            None if self.window and not self.fix_columns else self.columns,
            self.column_width,
            None if self.window and not self.fix_rows else self.data_rows,
            self.row_lines,
            style=self.style,
            row_kinds=self.row_kinds,
        )


__all__ = [
    "MOST_CELLS",
    "MOST_COLUMNS",
    "MOST_ROWS",
    "Point",
    "RowKind",
    "RowKinds",
    "TableDialogState",
    "TableShape",
]
