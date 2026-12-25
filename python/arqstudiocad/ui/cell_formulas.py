"""Formulas as they are written in a table's cells (ADR 0069 D7): their
functions' names in the user's language, the cells they name, and where one
more may go. A drawing, and the core, have the English names; what is typed
may use either."""

import re

from arqstudiocad.block_tables import datum_words
from arqstudiocad.i18n import fold_name, tr

#: The functions AutoCAD has too, by the names a drawing keeps: a formula of
#: these alone is a field, which it works out again.
FIELD_FUNCTIONS = ("SUM", "AVERAGE", "COUNT")
#: Those AutoSum has.
FUNCTIONS = (*FIELD_FUNCTIONS, "MAX", "MIN")

#: A text between quotes, one not closed yet included, or a name.
_WORD = re.compile(r'"(?:[^"]|"")*"?|[^\W\d][\w.]*(\s*\()?')
_TEXT = re.compile(r'"(?:[^"]|"")*"?')
_CELLS = re.compile(
    r"(?<![\w.$])\$?([A-Za-z]{1,3})\$?(\d{1,7})"
    r"(?:\s*:\s*\$?([A-Za-z]{1,3})\$?(\d{1,7}))?(?![\w(])"
)
#: What a formula is made of, for the values of its functions: a text, one
#: not closed yet included; a parenthesis with the name before it, or a list
#: of values; what closes them; and what goes between two values.
PART = re.compile(r'"(?:[^"]|"")*"?|(?:([^\W\d][\w.]*)\s*)?[({]|[)}]|[;,]')
#: What a cell may be named after.
_BEFORE = "=+-*/^(,;:&<>"


def function_names() -> dict[str, str]:
    """The functions' names in the user's language, by those a drawing
    keeps."""
    return {
        "ABS": tr("ABS"),
        "ACOS": tr("ACOS"),
        "AND": tr("AND"),
        "ASIN": tr("ASIN"),
        "ATAN": tr("ATAN"),
        "AVERAGE": tr("AVERAGE"),
        "AVERAGEIF": tr("AVERAGEIF"),
        "BIN2DEC": tr("BIN2DEC"),
        "BLOCK": tr("BLOCK"),
        "BLOCK.COUNT": tr("BLOCK.COUNT"),
        "BLOCK.DATA": tr("BLOCK.DATA"),
        "CHOOSE": tr("CHOOSE"),
        "COLUMN": tr("COLUMN"),
        "COLUMNS": tr("COLUMNS"),
        "CONCAT": tr("CONCAT"),
        "CONVERT": tr("CONVERT"),
        "COS": tr("COS"),
        "COUNT": tr("COUNT"),
        "COUNTA": tr("COUNTA"),
        "COUNTBLANK": tr("COUNTBLANK"),
        "COUNTIF": tr("COUNTIF"),
        "COUNTIFS": tr("COUNTIFS"),
        "DATE": tr("DATE"),
        "DAY": tr("DAY"),
        "DAYS": tr("DAYS"),
        "DEC2BIN": tr("DEC2BIN"),
        "DEC2HEX": tr("DEC2HEX"),
        "DEGREES": tr("DEGREES"),
        "EDATE": tr("EDATE"),
        "EFFECT": tr("EFFECT"),
        "EOMONTH": tr("EOMONTH"),
        "EXACT": tr("EXACT"),
        "EXP": tr("EXP"),
        "FALSE": tr("FALSE"),
        "FIND": tr("FIND"),
        "FIXED": tr("FIXED"),
        "FV": tr("FV"),
        "HEX2DEC": tr("HEX2DEC"),
        "HLOOKUP": tr("HLOOKUP"),
        "HOUR": tr("HOUR"),
        "IF": tr("IF"),
        "IFERROR": tr("IFERROR"),
        "IFS": tr("IFS"),
        "INDEX": tr("INDEX"),
        "INT": tr("INT"),
        "IPMT": tr("IPMT"),
        "IRR": tr("IRR"),
        "ISBLANK": tr("ISBLANK"),
        "ISERROR": tr("ISERROR"),
        "ISEVEN": tr("ISEVEN"),
        "ISNUMBER": tr("ISNUMBER"),
        "ISODD": tr("ISODD"),
        "ISTEXT": tr("ISTEXT"),
        "LARGE": tr("LARGE"),
        "LEFT": tr("LEFT"),
        "LEN": tr("LEN"),
        "LN": tr("LN"),
        "LOG": tr("LOG"),
        "LOG10": tr("LOG10"),
        "LOWER": tr("LOWER"),
        "MATCH": tr("MATCH"),
        "MAX": tr("MAX"),
        "MEDIAN": tr("MEDIAN"),
        "MID": tr("MID"),
        "MIN": tr("MIN"),
        "MINUTE": tr("MINUTE"),
        "MOD": tr("MOD"),
        "MODE.SNGL": tr("MODE.SNGL"),
        "MONTH": tr("MONTH"),
        "MROUND": tr("MROUND"),
        "NE": tr("NE"),
        "NETWORKDAYS": tr("NETWORKDAYS"),
        "NOMINAL": tr("NOMINAL"),
        "NOT": tr("NOT"),
        "NOW": tr("NOW"),
        "NPER": tr("NPER"),
        "NPV": tr("NPV"),
        "OR": tr("OR"),
        "PI": tr("PI"),
        "PMT": tr("PMT"),
        "POWER": tr("POWER"),
        "PPMT": tr("PPMT"),
        "PRODUCT": tr("PRODUCT"),
        "PROPER": tr("PROPER"),
        "PV": tr("PV"),
        "QUOTIENT": tr("QUOTIENT"),
        "RADIANS": tr("RADIANS"),
        "RANK.EQ": tr("RANK.EQ"),
        "RATE": tr("RATE"),
        "REPT": tr("REPT"),
        "RIGHT": tr("RIGHT"),
        "ROUND": tr("ROUND"),
        "ROUNDDOWN": tr("ROUNDDOWN"),
        "ROUNDUP": tr("ROUNDUP"),
        "ROW": tr("ROW"),
        "ROWS": tr("ROWS"),
        "SEARCH": tr("SEARCH"),
        "SERIAL": tr("SERIAL"),
        "SIN": tr("SIN"),
        "SLN": tr("SLN"),
        "SMALL": tr("SMALL"),
        "SQRT": tr("SQRT"),
        "STDEV.S": tr("STDEV.S"),
        "SUBSTITUTE": tr("SUBSTITUTE"),
        "SUM": tr("SUM"),
        "SUMIF": tr("SUMIF"),
        "SUMIFS": tr("SUMIFS"),
        "SUMPRODUCT": tr("SUMPRODUCT"),
        "SWITCH": tr("SWITCH"),
        "TAN": tr("TAN"),
        "TEXT": tr("TEXT"),
        "TEXTJOIN": tr("TEXTJOIN"),
        "TODAY": tr("TODAY"),
        "TRIM": tr("TRIM"),
        "TRUE": tr("TRUE"),
        "TRUNC": tr("TRUNC"),
        "UPPER": tr("UPPER"),
        "VALUE": tr("VALUE"),
        "VAR.S": tr("VAR.S"),
        "VLOOKUP": tr("VLOOKUP"),
        "WEEKDAY": tr("WEEKDAY"),
        "WORKDAY": tr("WORKDAY"),
        "XLOOKUP": tr("XLOOKUP"),
        "XOR": tr("XOR"),
        "YEAR": tr("YEAR"),
    }


def is_formula(text: str) -> bool:
    """Whether what a cell says is a formula, one begun included."""
    return text.lstrip().startswith("=")


def functions_of(text: str) -> list[str]:
    """The functions a formula, as a drawing keeps it, has, in its order."""
    if not is_formula(text):
        return []
    known = function_names()
    named = [found[0].removesuffix(found[1]).upper() for found in _WORD.finditer(text) if found[1]]
    return [name for name in named if name in known]


def is_total(text: str) -> bool:
    """Whether a formula, as a drawing keeps it, is one function of some
    cells and nothing else: AutoSum gives it another."""
    return re.fullmatch(rf"=({'|'.join(FUNCTIONS)})\([^()]*\)", text) is not None


def _renamed(text: str, names: dict[str, str]) -> str:
    """A formula with its functions, and what is true or not, by other names;
    its texts stay."""
    if not is_formula(text):
        return text

    def renamed(found: re.Match[str]) -> str:
        after = found[1] or ""
        name = found[0].removesuffix(after)
        new = names.get(name.upper(), name)
        # Alone they are cells, or what is true or not.
        return new + after if after or {name.upper(), new} & {"TRUE", "FALSE"} else found[0]

    return _WORD.sub(renamed, text)


def _data_called(text: str, words: dict[str, str]) -> str:
    """A formula, its functions in English, with the block's data that
    BLOCK.DATA asks for by other names, by their own folded. One that is
    worked out, and not written, stays."""
    if not is_formula(text):
        return text
    parts = [*PART.finditer(text)]
    #: The functions open, each with which of its values is being read.
    inside: list[list[str | int]] = []
    changes = []
    for at, part in enumerate(parts):
        said = part[0]
        if said[-1] in "({":
            inside.append([(part[1] or "").upper(), 0])
        elif said in ")}":
            inside = inside[:-1]
        elif said in ";,":
            if inside:
                inside[-1] = [inside[-1][0], int(inside[-1][1]) + 1]
        elif inside and inside[-1] == ["BLOCK.DATA", 1]:
            before = parts[at - 1]
            after = parts[at + 1].start() if at + 1 < len(parts) else len(text)
            alone = not text[before.end() : part.start()].strip()
            word = words.get(fold_name(said.strip('" ')))
            if word is not None and alone and not text[part.end() : after].strip():
                changes.append((part.span(), f'"{word}"'))
    for (start, end), said in reversed(changes):
        text = text[:start] + said + text[end:]
    return text


def in_language(text: str) -> str:
    """What a cell says, a formula with its functions, and the data of the
    blocks, in the user's language."""
    words = {fold_name(word): said for word, said in datum_words().items()}
    return _renamed(_data_called(text, words), function_names())


def in_english(text: str) -> str:
    """What was written in a cell, a formula as a drawing keeps it, with the
    parentheses left open closed."""
    names = function_names()
    text = _renamed(text, {name: english for english, name in names.items()})
    text = _data_called(text, {fold_name(said): word for word, said in datum_words().items()})
    if is_formula(text):
        bare = _TEXT.sub("", text)
        text += ")" * (bare.count("(") - bare.count(")"))
    return text


def takes_cell(text: str, at: int) -> bool:
    """Whether a cell may be named at ``at`` of what is being written: after
    a sign, not after another cell or a number, nor inside a text."""
    before = text[:at].rstrip()
    after = text[at:].lstrip()
    if before.count('"') % 2:
        return False
    return is_formula(before) and before[-1] in _BEFORE and not after[:1].isalnum()


def takes_function(
    text: str, start: int, end: int, name: str, asks: bool
) -> tuple[str | None, int]:
    """What puts function ``name`` in the formula ``text`` in place of what is
    from ``start`` to ``end``, added to what is there when nothing asks for
    it, and how far from its end what it is given goes; ``asks``: whether it
    is given anything. None where no function goes: in a text, or before the
    equals sign."""
    before, after = text[:start], text[end:].strip()
    if not is_formula(before) or before.count('"') % 2:
        return None, 0
    plus = "" if before.rstrip()[-1] in _BEFORE + "{" else "+"
    if not asks:
        return f"{plus}{name}()", 0
    # The last parenthesis is closed as the cell is left.
    return (f"{plus}{name}()", 1) if after else (f"{plus}{name}(", 0)


def named_cells(text: str) -> list[tuple[int, int, int, int]]:
    """The cells a formula names, each its own box."""
    if not is_formula(text):
        return []
    found = []
    for column, row, last_column, last_row in _CELLS.findall(_TEXT.sub(" ", text)):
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
    "FIELD_FUNCTIONS",
    "FUNCTIONS",
    "PART",
    "function_names",
    "functions_of",
    "in_english",
    "in_language",
    "is_formula",
    "is_total",
    "named_cells",
    "takes_cell",
    "takes_function",
]
