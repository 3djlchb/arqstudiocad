"""What a table being placed is, for TABLE and its preview (ADR 0069 D3)."""

from dataclasses import dataclass

type Point = tuple[float, float]


@dataclass(frozen=True, slots=True)
class TableShape:
    """A table being placed, in the current table style: the cursor gives
    where its first corner goes or, with ``corner``, the opposite corner of
    the window it fills."""

    #: How many columns; None, as many as the window holds.
    columns: int | None
    column_width: float
    #: How many data rows; None, as many as the window holds.
    data_rows: int | None
    #: The data rows' height, in lines of text.
    row_lines: int = 1
    #: The window's first corner, once picked.
    corner: Point | None = None


__all__ = ["TableShape"]
