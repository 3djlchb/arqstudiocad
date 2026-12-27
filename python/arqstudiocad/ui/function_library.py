"""The functions of a table's formulas explained (ADR 0069 D7): what each
does, what it asks for and an example, for the window that lists them and for
the line that helps while a formula is written. Which there are, and what they
give, is the core's: here are only the words."""

import re
from collections.abc import Sequence
from dataclasses import dataclass

from arqstudiocad.i18n import fold_name, tr
from arqstudiocad.ui.cell_formulas import FIELD_FUNCTIONS, PART, function_names, in_language

#: The groups that are none of the functions' own: all of them, and those
#: used last.
ALL, RECENT = "all", "recent"
#: Those used last, before any is.
FIRST_USED = ("SUM", "AVERAGE", "IF", "ROUND", "XLOOKUP")
#: How many of those used last are kept.
MOST_USED = 10
#: How many names the line that helps offers at most.
OFFERED = 9
#: Stands for more values like those before it.
MORE = "…"

_TEXT = re.compile(r'"(?:[^"]|"")*"?')
#: A name being written, of two letters at least.
_BEGUN = re.compile(r"(?:^|[^\w.])([^\W\d][\w.]+)$")


@dataclass(frozen=True)
class Function:
    """One of the functions: its name in a drawing, the values it asks for,
    in brackets those that may be left out, what it does, and an example over
    the cells of :func:`example_cells`, with its names in English."""

    name: str
    takes: str
    about: str
    example: str

    @property
    def values(self) -> tuple[str, ...]:
        return tuple(self.takes.split())

    @property
    def is_autocad(self) -> bool:
        """Whether AutoCAD works it out too."""
        return self.name in FIELD_FUNCTIONS


def group_titles() -> dict[str, str]:
    """The groups, as Excel's, by key."""
    return {
        "financial": tr("Financial"),
        "logical": tr("Logical"),
        "text": tr("Text"),
        "date": tr("Date and Time"),
        "lookup": tr("Lookup and Reference"),
        "math": tr("Math and Trigonometry"),
        "statistical": tr("Statistical"),
        "engineering": tr("Engineering"),
        "information": tr("Information"),
        "blocks": tr("Blocks"),
    }


def library() -> dict[str, tuple[Function, ...]]:
    """The functions of each group, by its key."""
    return {
        "financial": (
            Function(
                "PMT",
                "rate nper pv [fv] [type]",
                tr("The fixed payment of a loan."),
                "PMT(1%,12,-10000)",
            ),
            Function(
                "IPMT",
                "rate per nper pv [fv] [type]",
                tr("The part of a payment that is interest."),
                "IPMT(1%,1,12,-10000)",
            ),
            Function(
                "PPMT",
                "rate per nper pv [fv] [type]",
                tr("The part of a payment that pays back the loan."),
                "PPMT(1%,1,12,-10000)",
            ),
            Function(
                "PV",
                "rate nper pmt [fv] [type]",
                tr("What some equal future payments are worth today."),
                "PV(1%,12,-888.49)",
            ),
            Function(
                "FV",
                "rate nper pmt [pv] [type]",
                tr("What is gathered in the end with equal payments."),
                "FV(0.5%,24,-200)",
            ),
            Function(
                "NPER",
                "rate pmt pv [fv] [type]",
                tr("How many payments are needed."),
                "NPER(1%,-500,10000)",
            ),
            Function(
                "RATE",
                "nper pmt pv [fv] [type]",
                tr("The interest of each period of a loan."),
                "RATE(12,-888.49,10000)",
            ),
            Function(
                "NPV",
                "rate value1 …",
                tr("What some future income and expenses are worth today."),
                "NPV(10%,400,500,600)",
            ),
            Function(
                "IRR",
                "values",
                tr("The return of an investment: the first value is what is put in."),
                "IRR({-1000,400,500,600})",
            ),
            Function(
                "SLN",
                "cost salvage life",
                tr("The same depreciation in each period."),
                "SLN(12000,2000,5)",
            ),
            Function(
                "EFFECT",
                "nominal per_year",
                tr("The effective annual interest of a nominal one."),
                "EFFECT(12%,12)",
            ),
            Function(
                "NOMINAL",
                "effective per_year",
                tr("The nominal annual interest of an effective one."),
                "NOMINAL(12.68%,12)",
            ),
        ),
        "logical": (
            Function(
                "IF",
                "test if_true [if_false]",
                tr("Gives one value if the test holds and another if it does not."),
                tr('IF(C3>20,"Large","Normal")'),
            ),
            Function(
                "IFS",
                "test1 value1 …",
                tr("Gives the value of the first test that holds."),
                'IFS(C3>20,"A",C3>10,"B")',
            ),
            Function(
                "IFERROR",
                "value if_error",
                tr("Gives another value when the calculation fails."),
                tr('IFERROR(C3/0,"No data")'),
            ),
            Function("AND", "test1 …", tr("True if all the tests hold."), "AND(C3>20,D3>=20)"),
            Function("OR", "test1 …", tr("True if at least one test holds."), "OR(C3>50,D3>=20)"),
            Function(
                "XOR",
                "test1 …",
                tr("True if an odd number of the tests hold."),
                "XOR(C3>50,D3>=20)",
            ),
            Function("NOT", "test", tr("The opposite of the test."), "NOT(C3>20)"),
            Function(
                "NE",
                "value1 value2",
                tr(
                    "True if the two values are not equal, and false if they are. Capitals make no"
                    " difference in texts. It is the same as writing value1<>value2."
                ),
                "NE(C3,C4)",
            ),
            Function(
                "SWITCH",
                "value case1 result1 …",
                tr(
                    "Compares a value with several cases and gives the result of its own; the one "
                    "for all others can go at the end."
                ),
                tr('SWITCH(A8,"Roof","RF","Other")'),
            ),
            Function("TRUE", "", tr("The value true."), "TRUE()"),
            Function("FALSE", "", tr("The value false."), "FALSE()"),
        ),
        "text": (
            Function(
                "CONCAT", "text1 …", tr("Joins several texts or cells."), 'CONCAT(A3," - ",B3)'
            ),
            Function(
                "TEXTJOIN",
                "separator skip_empty text1 …",
                tr("Joins texts with a separator between them."),
                'TEXTJOIN(", ",TRUE,B5:B7)',
            ),
            Function(
                "TEXT",
                "value format",
                tr("Writes a number or a date in the given format."),
                'TEXT(1234.5,"#,##0.00")',
            ),
            Function(
                "FIXED",
                "number [decimals]",
                tr("Writes a number with fixed decimals and thousands separators."),
                "FIXED(12345.678,1)",
            ),
            Function(
                "VALUE",
                "text",
                tr("Turns a text that looks like a number into one."),
                'VALUE("24.50")',
            ),
            Function("LEFT", "text [how_many]", tr("The first characters."), "LEFT(B3,3)"),
            Function("RIGHT", "text [how_many]", tr("The last characters."), tr("RIGHT(A3,5)")),
            Function(
                "MID",
                "text position how_many",
                tr("Characters from the middle, from a position on."),
                tr("MID(A3,8,5)"),
            ),
            Function("LEN", "text", tr("How many characters it has."), "LEN(B3)"),
            Function("UPPER", "text", tr("Turns the text into capitals."), "UPPER(B3)"),
            Function("LOWER", "text", tr("Turns the text into small letters."), "LOWER(B3)"),
            Function(
                "PROPER",
                "text",
                tr("Puts the first letter of each word in capitals."),
                "PROPER(A3)",
            ),
            Function(
                "TRIM",
                "text",
                tr("Takes out the spaces that are not needed."),
                tr('TRIM("  Large   room ")'),
            ),
            Function(
                "SUBSTITUTE",
                "text find_text new_text [instance]",
                tr("Changes one text for another."),
                tr('SUBSTITUTE(A3,"Ground","G.")'),
            ),
            Function(
                "FIND",
                "find_text text [start]",
                tr("The position of a text in another; capitals make a difference."),
                tr('FIND("f",A3)'),
            ),
            Function(
                "SEARCH",
                "find_text text [start]",
                tr("The position of a text in another; capitals make no difference."),
                tr('SEARCH("FLOOR",A3)'),
            ),
            Function("REPT", "text times", tr("Repeats a text."), 'REPT("*",5)'),
            Function(
                "EXACT",
                "text1 text2",
                tr("True if they are the same, capitals included."),
                "EXACT(A3,A4)",
            ),
        ),
        "date": (
            Function("TODAY", "", tr("The date of the day the table is calculated."), "TODAY()"),
            Function("NOW", "", tr("The date and the time the table is calculated."), "NOW()"),
            Function("DATE", "year month day", tr("Makes a date."), "DATE(2027,3,15)"),
            Function("YEAR", "date", tr("The year of a date."), 'YEAR("15/03/2027")'),
            Function("MONTH", "date", tr("The month, from 1 to 12."), 'MONTH("15/03/2027")'),
            Function("DAY", "date", tr("The day of the month."), 'DAY("15/03/2027")'),
            Function("HOUR", "time", tr("The hour, from 0 to 23."), "HOUR(0.75)"),
            Function("MINUTE", "time", tr("The minutes, from 0 to 59."), "MINUTE(0.51)"),
            Function(
                "WEEKDAY",
                "date [week_type]",
                tr("The day of the week: 1 is Sunday; with 2, 1 is Monday."),
                'WEEKDAY("15/03/2027",2)',
            ),
            Function(
                "DAYS",
                "end_date start_date",
                tr("The days between two dates."),
                'DAYS("15/03/2027","01/01/2027")',
            ),
            Function(
                "EDATE",
                "date months",
                tr("The date some months before or after."),
                'EDATE("31/01/2027",1)',
            ),
            Function(
                "EOMONTH",
                "date months",
                tr("The last day of the month, some months before or after."),
                'EOMONTH("15/02/2027",0)',
            ),
            Function(
                "NETWORKDAYS",
                "start_date end_date [holidays]",
                tr("The working days between two dates, both included."),
                'NETWORKDAYS("01/03/2027","31/03/2027")',
            ),
            Function(
                "WORKDAY",
                "start_date days [holidays]",
                tr("The date so many working days away."),
                'WORKDAY("01/03/2027",10)',
            ),
        ),
        "lookup": (
            Function(
                "VLOOKUP",
                "value range column [approximate]",
                tr("Looks in the first column of a range and gives another column of that row."),
                tr('VLOOKUP("Roof",A3:D8,3,FALSE)'),
            ),
            Function(
                "HLOOKUP",
                "value range row [approximate]",
                tr("Looks in the first row of a range and gives another row of that column."),
                tr('HLOOKUP("Room",A2:D8,3,FALSE)'),
            ),
            Function(
                "XLOOKUP",
                "value look_in give [if_missing]",
                tr("Looks in a range and gives what is at the same place of another."),
                tr('XLOOKUP("Kitchen",B3:B8,C3:C8)'),
            ),
            Function(
                "INDEX",
                "range row [column]",
                tr("The cell of a range in that row and column."),
                "INDEX(A3:D8,2,2)",
            ),
            Function(
                "MATCH",
                "value range [match_type]",
                tr("The place of a value in a range."),
                tr('MATCH("Bathroom",B3:B8,0)'),
            ),
            Function(
                "CHOOSE",
                "number value1 …",
                tr("The value of a list that has that number."),
                tr('CHOOSE(2,"Low","Medium","High")'),
            ),
            Function(
                "SERIAL",
                "",
                tr(
                    "Numbers the rows one after another: 1, 2, 3… It counts the cells numbered so "
                    "above it in its column; titles and subtotals do not count, and it follows the"
                    " rows added, removed or sorted."
                ),
                "SERIAL()",
            ),
            Function(
                "ROW",
                "[cell]",
                tr("The row number of a cell, or of the one that holds it."),
                "ROW(C5)",
            ),
            Function(
                "COLUMN",
                "[cell]",
                tr("The column number of a cell, or of the one that holds it."),
                "COLUMN(C5)",
            ),
            Function("ROWS", "range", tr("How many rows a range has."), "ROWS(A3:D8)"),
            Function("COLUMNS", "range", tr("How many columns a range has."), "COLUMNS(A3:D8)"),
        ),
        "math": (
            Function("SUM", "number1 …", tr("Adds up numbers and ranges."), "SUM(C3:C8)"),
            Function(
                "SUMIF",
                "range criterion [sum_range]",
                tr("Adds up the cells that meet a condition."),
                tr('SUMIF(A3:A8,"Upper floor",C3:C8)'),
            ),
            Function(
                "SUMIFS",
                "sum_range range1 criterion1 …",
                tr("Adds up the cells that meet several conditions."),
                tr('SUMIFS(C3:C8,A3:A8,"Upper*",C3:C8,">10")'),
            ),
            Function(
                "PRODUCT", "number1 …", tr("Multiplies numbers and ranges."), "PRODUCT(C3,2.7)"
            ),
            Function(
                "SUMPRODUCT",
                "range1 …",
                tr("Multiplies the ranges cell by cell and adds up the results."),
                "SUMPRODUCT(C3:C8,D3:D8)",
            ),
            Function(
                "ROUND", "number decimals", tr("Rounds to so many decimals."), "ROUND(24.567,1)"
            ),
            Function(
                "ROUNDUP", "number decimals", tr("Rounds away from zero."), "ROUNDUP(24.501,1)"
            ),
            Function(
                "ROUNDDOWN", "number decimals", tr("Rounds towards zero."), "ROUNDDOWN(24.59,1)"
            ),
            Function(
                "MROUND",
                "number multiple",
                tr("Rounds to the nearest multiple."),
                "MROUND(1.43,0.05)",
            ),
            Function("INT", "number", tr("The whole number equal or just below."), "INT(8.9)"),
            Function(
                "TRUNC",
                "number [decimals]",
                tr("Takes out the decimals without rounding."),
                "TRUNC(8.96,1)",
            ),
            Function("ABS", "number", tr("The number without its sign."), "ABS(-12.5)"),
            Function("MOD", "number divisor", tr("What is left of a division."), "MOD(17,5)"),
            Function(
                "QUOTIENT", "number divisor", tr("The whole part of a division."), "QUOTIENT(17,5)"
            ),
            Function("POWER", "number power", tr("Raises a number to a power."), "POWER(3,4)"),
            Function("SQRT", "number", tr("The square root."), "SQRT(144)"),
            Function("PI", "", tr("The number π."), "PI()"),
            Function("SIN", "angle", tr("The sine of an angle in radians."), "SIN(RADIANS(30))"),
            Function("COS", "angle", tr("The cosine of an angle in radians."), "COS(RADIANS(60))"),
            Function("TAN", "angle", tr("The tangent of an angle in radians."), "TAN(RADIANS(45))"),
            Function(
                "ASIN", "number", tr("The angle, in radians, with that sine."), "DEGREES(ASIN(0.5))"
            ),
            Function(
                "ACOS",
                "number",
                tr("The angle, in radians, with that cosine."),
                "DEGREES(ACOS(0.5))",
            ),
            Function(
                "ATAN",
                "number",
                tr("The angle, in radians, with that tangent."),
                "DEGREES(ATAN(1))",
            ),
            Function("DEGREES", "angle", tr("Turns radians into degrees."), "DEGREES(PI())"),
            Function("RADIANS", "degrees", tr("Turns degrees into radians."), "RADIANS(180)"),
            Function("EXP", "number", tr("The number e raised to a power."), "EXP(1)"),
            Function("LN", "number", tr("The natural logarithm."), "LN(10)"),
            Function(
                "LOG",
                "number [base]",
                tr("The logarithm in a base; without one, in base 10."),
                "LOG(8,2)",
            ),
            Function("LOG10", "number", tr("The logarithm in base 10."), "LOG10(1000)"),
        ),
        "statistical": (
            Function(
                "AVERAGE", "number1 …", tr("The mean of numbers and ranges."), "AVERAGE(C3:C8)"
            ),
            Function(
                "AVERAGEIF",
                "range criterion [mean_range]",
                tr("The mean of the cells that meet a condition."),
                tr('AVERAGEIF(A3:A8,"Ground floor",C3:C8)'),
            ),
            Function("COUNT", "value1 …", tr("How many cells have numbers."), "COUNT(A3:C8)"),
            Function("COUNTA", "value1 …", tr("How many cells are not empty."), "COUNTA(A3:C8)"),
            Function("COUNTBLANK", "range", tr("How many cells are empty."), "COUNTBLANK(A1:D2)"),
            Function(
                "COUNTIF",
                "range criterion",
                tr("How many cells meet a condition."),
                'COUNTIF(C3:C8,">10")',
            ),
            Function(
                "COUNTIFS",
                "range1 criterion1 …",
                tr("How many rows meet several conditions."),
                tr('COUNTIFS(A3:A8,"Upper floor",C3:C8,">10")'),
            ),
            Function("MAX", "number1 …", tr("The greatest."), "MAX(C3:C8)"),
            Function("MIN", "number1 …", tr("The least."), "MIN(C3:C8)"),
            Function("MEDIAN", "number1 …", tr("The value in the middle."), "MEDIAN(C3:C8)"),
            Function(
                "MODE.SNGL", "number1 …", tr("The value found most often."), "MODE.SNGL(2,3,3,5)"
            ),
            Function(
                "STDEV.S",
                "number1 …",
                tr("How far from the mean the values of a sample are."),
                "STDEV.S(C3:C8)",
            ),
            Function("VAR.S", "number1 …", tr("The variance of a sample."), "VAR.S(C3:C8)"),
            Function(
                "LARGE",
                "range k",
                tr("The one in place k from the greatest to the least."),
                "LARGE(C3:C8,2)",
            ),
            Function(
                "SMALL",
                "range k",
                tr("The one in place k from the least to the greatest."),
                "SMALL(C3:C8,2)",
            ),
            Function(
                "RANK.EQ",
                "number range [ascending]",
                tr("The place of a number in a range."),
                "RANK.EQ(C3,C3:C8)",
            ),
        ),
        "engineering": (
            Function(
                "CONVERT",
                "number from_unit to_unit",
                tr(
                    "Changes the unit: m, cm, mm, km, in, ft, yd, mi; m2, ft2, in2, ha; m3, l, "
                    "ft3, gal; g, kg, lbm; C, F, K."
                ),
                'CONVERT(C3,"m2","ft2")',
            ),
            Function("DEC2BIN", "number", tr("Turns a decimal number into binary."), "DEC2BIN(10)"),
            Function(
                "BIN2DEC", "number", tr("Turns a binary number into decimal."), 'BIN2DEC("1010")'
            ),
            Function(
                "DEC2HEX", "number", tr("Turns a decimal number into hexadecimal."), "DEC2HEX(255)"
            ),
            Function(
                "HEX2DEC", "number", tr("Turns a hexadecimal number into decimal."), 'HEX2DEC("FF")'
            ),
        ),
        "information": (
            Function("ISBLANK", "value", tr("True if the cell is empty."), "ISBLANK(B1)"),
            Function("ISNUMBER", "value", tr("True if it is a number."), "ISNUMBER(C3)"),
            Function("ISTEXT", "value", tr("True if it is a text."), "ISTEXT(B3)"),
            Function("ISERROR", "value", tr("True if the calculation fails."), "ISERROR(C3/0)"),
            Function("ISEVEN", "number", tr("True if the number is even."), "ISEVEN(4)"),
            Function("ISODD", "number", tr("True if the number is odd."), "ISODD(4)"),
        ),
        "blocks": (
            Function(
                "BLOCK",
                "block_name",
                tr("Draws a block in the cell, fitted to it and always as the drawing has it."),
                f'BLOCK("{tr("Door-100")}")',
            ),
            Function(
                "BLOCK.DATA",
                "block datum",
                tr(
                    "One of a block's data: Name, Code, Type, Category, Subcategory, Model, "
                    "Material, Supplier or Cost."
                ),
                f'BLOCK.DATA("{tr("Door-100")}","Type")',
            ),
            Function(
                "BLOCK.COUNT",
                "block",
                tr("How many of a block the drawing has."),
                f'BLOCK.COUNT("{tr("Door-100")}")',
            ),
        ),
    }


def value_words() -> dict[str, tuple[str, str]]:
    """What a function asks for: its name and what it is, by the name it has
    in :attr:`Function.takes`."""
    return {
        "angle": (tr("angle"), tr("in radians")),
        "approximate": (tr("approximate"), tr("FALSE to find the exact value")),
        "ascending": (tr("ascending"), tr("1 to count from the least to the greatest")),
        "base": (tr("base"), tr("the base of the logarithm")),
        "block": (tr("block"), tr("a cell with a block, or the block's name")),
        "block_name": (tr("block_name"), tr("the block's name, in quotes")),
        "case": (tr("case"), tr("the value it is compared with")),
        "cell": (tr("cell"), tr("a cell, as C5")),
        "column": (tr("column"), tr("the column number inside the range")),
        "cost": (tr("cost"), tr("the price it was bought at")),
        "criterion": (tr("criterion"), tr('as "Upper floor" or ">10"')),
        "date": (tr("date"), tr("a date or a cell with one")),
        "datum": (tr("datum"), tr('as "Type", "Material" or "Cost"')),
        "day": (tr("day"), tr("the day of the month")),
        "days": (tr("days"), tr("how many; negative, backwards")),
        "decimals": (tr("decimals"), tr("how many decimals")),
        "degrees": (tr("degrees"), tr("an angle in degrees")),
        "divisor": (tr("divisor"), tr("what it is divided by")),
        "effective": (tr("effective"), tr("the effective annual interest")),
        "end_date": (tr("end_date"), tr("the last date")),
        "find_text": (tr("find_text"), tr("the text looked for")),
        "format": (tr("format"), tr('as "0.00", "#,##0" or "dd/mm/yyyy"')),
        "from_unit": (tr("from_unit"), tr("the unit it has, in quotes")),
        "fv": (tr("fv"), tr("what is left at the end; 0 if it is left out")),
        "give": (tr("give"), tr("the cells the result comes from")),
        "holidays": (tr("holidays"), tr("a range with the holidays")),
        "how_many": (tr("how_many"), tr("how many characters; 1 if it is left out")),
        "if_error": (tr("if_error"), tr("what it gives if it fails")),
        "if_false": (tr("if_false"), tr("what it gives if it does not hold")),
        "if_missing": (tr("if_missing"), tr("what it gives if it is not found")),
        "if_true": (tr("if_true"), tr("what it gives if it holds")),
        "instance": (tr("instance"), tr("which of them; all if it is left out")),
        "k": (tr("k"), tr("which place it has")),
        "life": (tr("life"), tr("the number of periods")),
        "look_in": (tr("look_in"), tr("the cells to look in")),
        "match_type": (tr("match_type"), tr("0 for the exact value")),
        "mean_range": (tr("mean_range"), tr("the cells of the mean")),
        "month": (tr("month"), tr("from 1 to 12")),
        "months": (tr("months"), tr("how many; negative, backwards")),
        "multiple": (tr("multiple"), tr("to a multiple of what")),
        "new_text": (tr("new_text"), tr("the text put in its place")),
        "nominal": (tr("nominal"), tr("the nominal annual interest")),
        "nper": (tr("nper"), tr("the total number of payments")),
        "number": (tr("number"), tr("a number or a cell")),
        "per": (tr("per"), tr("which payment, from 1")),
        "per_year": (tr("per_year"), tr("how many times a year it is applied")),
        "pmt": (tr("pmt"), tr("the amount of each payment")),
        "position": (tr("position"), tr("from which character")),
        "power": (tr("power"), tr("the exponent")),
        "pv": (tr("pv"), tr("what it is worth today, what is lent")),
        "range": (tr("range"), tr("cells, as A3:D8")),
        "rate": (tr("rate"), tr("the interest of each period")),
        "result": (tr("result"), tr("what it gives in that case")),
        "row": (tr("row"), tr("the row number inside the range")),
        "salvage": (tr("salvage"), tr("what it is worth at the end of its life")),
        "separator": (tr("separator"), tr("the text that goes between them")),
        "skip_empty": (tr("skip_empty"), tr("TRUE to skip the empty ones")),
        "start": (tr("start"), tr("from which character")),
        "start_date": (tr("start_date"), tr("the first date")),
        "sum_range": (tr("sum_range"), tr("the cells added up")),
        "test": (tr("test"), tr("what is checked, as C3>20")),
        "text": (tr("text"), tr("a text in quotes or a cell")),
        "time": (tr("time"), tr("a date with a time, or a part of a day")),
        "times": (tr("times"), tr("how many times")),
        "to_unit": (tr("to_unit"), tr("the unit wanted, in quotes")),
        "type": (tr("type"), tr("0 if paid at the end of the period, 1 at the beginning")),
        "value": (tr("value"), tr("a number, a text or a cell")),
        "values": (tr("values"), tr("a range or a list of amounts")),
        "week_type": (tr("week_type"), tr("1 begins on Sunday, 2 on Monday")),
        "year": (tr("year"), tr("with four figures")),
    }


def example_cells() -> list[list[str]]:
    """The cells of the table every example is about: a schedule of areas."""
    ground, upper, roof = tr("Ground floor"), tr("Upper floor"), tr("Roof")
    return [
        [tr("Schedule of areas"), "", "", ""],
        [tr("Floor"), tr("Room"), tr("Area (m²)"), tr("Perimeter (m)")],
        [ground, tr("Living room"), "24.50", "20.00"],
        [ground, tr("Kitchen"), "12.00", "14.00"],
        [upper, tr("Bedroom 1"), "14.40", "15.20"],
        [upper, tr("Bedroom 2"), "11.20", "13.40"],
        [upper, tr("Bathroom"), "5.60", "9.60"],
        [roof, tr("Laundry"), "8.10", "11.60"],
    ]


def example_blocks() -> list[tuple[str, str, int]]:
    """The blocks the examples name: each its name, its type and how many
    there are."""
    return [(tr("Door-100"), tr("Door"), 4)]


def all_functions() -> list[Function]:
    """Every function, by the name it has in the user's language."""
    names = function_names()
    every = [each for group in library().values() for each in group]
    return sorted(every, key=lambda each: fold_name(names[each.name]))


def by_name() -> dict[str, Function]:
    return {each.name: each for group in library().values() for each in group}


def found(words: str) -> list[Function]:
    """The functions whose name, in either language, or what they do has
    ``words``, whatever their capitals and accents: first those whose name
    begins so."""
    looked, names = fold_name(words), function_names()

    def called(each: Function) -> tuple[str, str]:
        return fold_name(names[each.name]), each.name

    those = [e for e in all_functions() if looked in " ".join((*called(e), fold_name(e.about)))]
    return sorted(
        those,
        key=lambda each: (
            looked not in called(each),
            not any(name.startswith(looked) for name in called(each)),
            not any(looked in name for name in called(each)),
        ),
    )


def used(names: Sequence[str], before: Sequence[str]) -> list[str]:
    """Those used last, ``names`` just now: the last one first."""
    return list(dict.fromkeys((*reversed(names), *before)))[:MOST_USED]


def value_name(value: str) -> str:
    """What a function asks for, as it is shown: ``[type]``, ``value1``."""
    word = value.strip("[]").rstrip("0123456789")
    if not word or word == MORE:
        return value
    return value.replace(word, value_words()[word][0])


def value_meaning(value: str) -> str:
    """What something a function asks for is."""
    if value == MORE:
        return tr("more can be added")
    meaning = value_words()[value.strip("[]").rstrip("0123456789")][1]
    return tr("{meaning} (optional)", meaning=meaning) if value.startswith("[") else meaning


def syntax(function: Function) -> str:
    """How it is written: ``ROUND(number, decimals)``."""
    values = ", ".join(value_name(value) for value in function.values)
    return f"{function_names()[function.name]}({values})"


def example(function: Function) -> str:
    """Its example, as it is written in a cell."""
    return in_language(f"={function.example}")


def open_function(text: str) -> tuple[Function, int] | None:
    """The function whose parentheses are open at the end of the formula
    ``text``, and which of its values comes now, from 0."""
    english = {fold_name(name): each for each, name in function_names().items()}
    known = by_name()
    opened: list[tuple[Function | None, int]] = []
    for part in PART.finditer(text):
        said = part[0]
        if said[-1] in "({":
            name = (part[1] or "").upper()
            opened.append((known.get(english.get(fold_name(name), name)), 0))
        elif said in (")", "}"):
            if opened:
                opened.pop()
        elif said in (";", ",") and opened:
            function, at = opened[-1]
            opened[-1] = (function, at + 1)
    for function, at in reversed(opened):
        if function is not None:
            return function, at
    return None


def hint(text: str) -> str:
    """What helps to go on with the formula ``text``, written so far: the
    functions whose name begins as what is being written, or the one that is
    open and what it asks for now."""
    names = function_names()
    begun = _BEGUN.search(_TEXT.sub(" ", text))
    if begun is not None:
        word = fold_name(begun[1])
        those = [name for name in names.values() if fold_name(name).startswith(word)]
        if those:
            offered = sorted(those, key=fold_name)[:OFFERED]
            return tr("Functions: {names}", names=" · ".join(offered))
    now = open_function(text)
    if now is None:
        return tr(
            "Formula: type it, click the cells it needs, or press Shift+F3 for the functions."
        )
    function, at = now
    values, written = function.values, syntax(function)
    if at < len(values) and values[at] != MORE:
        value = values[at]
        return tr(
            "{function}. Now {value}: {meaning}.",
            function=written,
            value=value_name(value).strip("[]"),
            meaning=value_meaning(value),
        )
    if MORE in values:
        return tr("{function}. More can be added, or ) ends it.", function=written)
    if values:
        return tr("{function}. It takes no more values.", function=written)
    return tr("{function}. It takes no values.", function=written)


__all__ = [
    "ALL",
    "FIRST_USED",
    "MORE",
    "RECENT",
    "Function",
    "all_functions",
    "by_name",
    "example",
    "example_cells",
    "found",
    "group_titles",
    "hint",
    "library",
    "open_function",
    "syntax",
    "used",
    "value_meaning",
    "value_name",
    "value_words",
]
