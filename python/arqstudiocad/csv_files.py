"""Reading CSV as spreadsheets write it: with semicolons, commas or tabs
between its cells, in UTF-8, UTF-16 or as older ones do."""

import codecs
import csv
import io
from pathlib import Path

#: What goes between the cells, and the lines read to know which it is: a
#: title over them has none.
DELIMITERS, LINES = ";,\t", 20


def read_csv(path: Path) -> tuple[list[list[str]], str]:
    """The cells of ``path``, a list for each row, and what goes between
    them. Raises ValueError for one that is not CSV, and OSError when it
    cannot be read."""
    raw = path.read_bytes()
    if raw.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        text = raw.decode("utf-16", errors="replace")
    else:
        try:
            text = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            # As Excel writes "CSV" in Western Europe and America.
            text = raw.decode("cp1252", errors="replace")
    first = "\n".join(text.split("\n", LINES)[:LINES])
    delimiter = max(DELIMITERS, key=first.count)
    try:
        return list(csv.reader(io.StringIO(text, newline=""), delimiter=delimiter)), delimiter
    except csv.Error as error:
        raise ValueError(str(error)) from error


__all__ = ["read_csv"]
