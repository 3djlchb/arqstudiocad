"""What a table being placed is, for TABLE and its preview (ADR 0069 D3)."""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal, TypedDict

from arqstudiocad.core import CadBlockTable, CadTableSheet
from arqstudiocad.i18n import tr
from arqstudiocad.table_designs import USUAL, Design, LookOptions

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


class TableExtras(TypedDict):
    """What a new table has besides its empty rows: which parts of its
    design it shows, what the header says over a first column that numbers
    the rows, and what a row at the end that adds them up says; None for
    one without them."""

    look: LookOptions
    number: str | None
    total: str | None
    #: The cells of a file it is made with.
    sheet: CadTableSheet | None


@dataclass(frozen=True, slots=True)
class TableFile:
    """What a table is made with from ``path`` (D8): the sheet chosen of
    those it has, none in CSV, and which of its cells, all when empty."""

    path: Path
    cells: CadTableSheet
    #: The cell styles that suit its first rows.
    row_kinds: RowKinds
    sheets: list[str] = field(default_factory=list)
    sheet: str = ""
    range: str = ""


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
    extras: TableExtras | None = None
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
    #: The file it is made from, which gives it its columns and its data rows,
    #: and where the last one was.
    file: TableFile | None = None
    folder: str = ""
    #: The design to give it, made from ``style`` and called so when the
    #: dialog is accepted; None, that style as it is.
    design: Design | None = None
    design_name: str = ""
    #: Which parts of its design it shows.
    look: LookOptions = field(default_factory=USUAL.copy)
    #: Whether its first column numbers the rows, and whether a row at its
    #: end adds them up: not for one made from the blocks.
    number: bool = False
    total: bool = False

    def extras(self) -> TableExtras:
        """What it has besides its rows."""
        return {
            "look": self.look,
            "number": tr("#") if self.number else None,
            "total": tr("Total") if self.total else None,
            "sheet": None if self.file is None else self.file.cells,
        }

    def shape(self) -> TableShape:
        """The table it describes."""
        window = self.window and self.file is None
        return TableShape(
            None if window and not self.fix_columns else self.columns,
            self.column_width,
            None if window and not self.fix_rows else self.data_rows,
            self.row_lines,
            style=self.style,
            row_kinds=self.row_kinds,
            extras=self.extras(),
        )


__all__ = [
    "MOST_CELLS",
    "MOST_COLUMNS",
    "MOST_ROWS",
    "Point",
    "RowKind",
    "RowKinds",
    "TableDialogState",
    "TableExtras",
    "TableFile",
    "TableShape",
]
