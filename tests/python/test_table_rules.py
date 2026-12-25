"""The rules that give a table's cells a format by what they hold (ADR 0069
D13), through the Python API."""

import pytest

from arqstudiocad.core import CadApplication, CadDocument

type Rule = list[tuple[str, str]]

HIGH: Rule = [
    ("rule", "value"),
    ("cells", "B3:B5"),
    ("is", "above"),
    ("value", "10"),
    ("fill", "#FFC7CE"),
]
BAR: Rule = [
    ("rule", "bar"),
    ("cells", "B3:B5"),
    ("color", "#4A90D0"),
    ("solid", "1"),
    ("only", "0"),
    ("limit", "automatic "),
    ("limit", "automatic "),
]


@pytest.fixture
def sheet() -> tuple[CadDocument, int]:
    """A title, a header and three data rows, with 5, 20 and 30 in B3 to B5."""
    document = CadApplication().create_document("Plano")
    table, _ = document.add_table((0, 0), 2, 50, 3)
    document.set_table_cells(table, [(2, 1, "5"), (3, 1, "20"), (4, 1, "30")])
    return document, table


def test_rules_are_given_and_taken_back(sheet: tuple[CadDocument, int]) -> None:
    document, table = sheet
    assert document.table_rules(table) == []
    assert document.add_table_rule(table, HIGH).modified == (table,)
    document.add_table_rule(table, BAR)
    assert document.table_rules(table) == [BAR, HIGH]
    # One of its kind on the same cells gives way.
    green = [(name, "#69A644" if name == "color" else value) for name, value in BAR]
    document.add_table_rule(table, green, instead=True)
    assert document.table_rules(table) == [green, HIGH]

    document.set_table_rules(table, [HIGH, green])
    assert document.table_rules(table) == [HIGH, green]
    document.clear_table_rules(table, (2, 1, 2, 1))
    assert [dict(rule)["cells"] for rule in document.table_rules(table)] == ["B4:B5", "B4:B5"]
    document.clear_table_rules(table)
    assert document.table_rules(table) == []
    document.undo()
    assert len(document.table_rules(table)) == 2


def test_rules_follow_the_rows(sheet: tuple[CadDocument, int]) -> None:
    document, table = sheet
    document.add_table_rule(table, HIGH)
    document.insert_table_rows(table, 2, 1, False)
    document.insert_table_rows(table, 5, 1, True)
    assert dict(document.table_rules(table)[0])["cells"] == "B4:B7"


@pytest.mark.parametrize(
    ("changed", "why"),
    [
        ({}, None),
        ({"cells": "B3:B9"}, "cells"),
        ({"cells": "here"}, "cells"),
        ({"value": ""}, "value"),
        ({"value": "=SUM("}, "formula"),
    ],
)
def test_why_a_rule_cannot_be(
    sheet: tuple[CadDocument, int], changed: dict[str, str], why: str | None
) -> None:
    document, table = sheet
    rule = [(name, changed.get(name, value)) for name, value in HIGH]
    assert document.table_rule_problem(table, rule) == why
    if why is not None:
        with pytest.raises(Exception, match="rule"):
            document.add_table_rule(table, rule)
        assert document.table_rules(table) == []


def test_what_says_no_rule_is_refused(sheet: tuple[CadDocument, int]) -> None:
    document, table = sheet
    for pairs in ([], [("rule", "other"), ("cells", "A1")]):
        with pytest.raises(ValueError, match="no rule"):
            document.add_table_rule(table, pairs)
        with pytest.raises(ValueError, match="no rule"):
            document.table_rule_problem(table, pairs)
