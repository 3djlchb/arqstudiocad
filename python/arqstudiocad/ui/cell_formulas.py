"""Formulas as they are written in a table's cells (ADR 0069 D7): their
functions' names in the user's language, the cells they name, and where one
more may go. A drawing, and the core, have the English names; what is typed
may use either."""

import re

from arqstudiocad.i18n import tr

#: The functions there are, by the names a drawing keeps.
FUNCTIONS = ("SUM", "AVERAGE", "COUNT")

_NAME = re.compile(r"[^\W\d]\w*(?=\s*\()")
_CELLS = re.compile(
    r"(?<![\w.$])\$?([A-Za-z]{1,3})\$?(\d{1,7})"
    r"(?:\s*:\s*\$?([A-Za-z]{1,3})\$?(\d{1,7}))?(?![\w(])"
)
#: What a cell may be named after.
_BEFORE = "=+-*/^(,;:"


def function_names() -> dict[str, str]:
    """The functions' names in the user's language, by those a drawing
    keeps."""
    return {"SUM": tr("SUM"), "AVERAGE": tr("AVERAGE"), "COUNT": tr("COUNT")}


def is_formula(text: str) -> bool:
    """Whether what a cell says is a formula, one begun included."""
    return text.lstrip().startswith("=")


def is_total(text: str) -> bool:
    """Whether a formula, as a drawing keeps it, is one function of some
    cells and nothing else: AutoSum gives it another."""
    return re.fullmatch(rf"=({'|'.join(FUNCTIONS)})\([^()]*\)", text) is not None


def _renamed(text: str, names: dict[str, str]) -> str:
    if not is_formula(text):
        return text
    return _NAME.sub(lambda found: names.get(found[0].upper(), found[0]), text)


def in_language(text: str) -> str:
    """What a cell says, a formula with its functions in the user's
    language."""
    return _renamed(text, function_names())


def in_english(text: str) -> str:
    """What was written in a cell, a formula as a drawing keeps it, with the
    parentheses left open closed."""
    text = _renamed(text, {name: english for english, name in function_names().items()})
    if is_formula(text):
        text += ")" * (text.count("(") - text.count(")"))
    return text


def takes_cell(text: str, at: int) -> bool:
    """Whether a cell may be named at ``at`` of what is being written: after
    a sign, not after another cell or a number."""
    before = text[:at].rstrip()
    after = text[at:].lstrip()
    return is_formula(before) and before[-1] in _BEFORE and not after[:1].isalnum()


def named_cells(text: str) -> list[tuple[int, int, int, int]]:
    """The cells a formula names, each its own box."""
    if not is_formula(text):
        return []
    found = []
    for column, row, last_column, last_row in _CELLS.findall(text):
        a = (int(row) - 1, _column(column))
        b = (int(last_row) - 1, _column(last_column)) if last_row else a
        if min(a[0], b[0]) >= 0:
            found.append((min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1])))
    return found


def _column(name: str) -> int:
    column = 0
    for letter in name.upper():
        column = column * 26 + ord(letter) - ord("A") + 1
    return column - 1


__all__ = [
    "FUNCTIONS",
    "function_names",
    "in_english",
    "in_language",
    "is_formula",
    "is_total",
    "named_cells",
    "takes_cell",
]
