"""The property grid changes its values in place while its rows are alike."""

from collections.abc import Sequence

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QComboBox, QLineEdit, QTreeWidget, QTreeWidgetItem
from pytestqt.qtbot import QtBot

from arqstudiocad.ui.property_grid import (
    KEPT_ROWS,
    Choice,
    Property,
    PropertyGrid,
    Section,
)

COLORS = [Choice("Red", 1, (255, 0, 0)), Choice("Green", 3, (0, 255, 0))]


def rows(
    width: str = "1", color: object = 1, colors: Sequence[Choice] = COLORS, note: str = "a"
) -> list[Section]:
    return [
        Section("plain", "Plain", [("Kind", note)]),
        Section(
            "own",
            "Own",
            [
                Property("width", "Width", width, editable=True),
                Property("color", "Color", "", choices=colors, choice_value=color, typed=True),
            ],
        ),
    ]


@pytest.fixture
def grid(qtbot: QtBot) -> PropertyGrid:
    grid = PropertyGrid()
    qtbot.addWidget(grid)
    grid.show()
    grid.show_sections("One", rows())
    return grid


def row(grid: PropertyGrid, section: int, at: int) -> QTreeWidgetItem:
    title = grid.tree.topLevelItem(section)
    assert title is not None
    found = title.child(at)
    assert found is not None
    return found


def color(grid: PropertyGrid) -> QComboBox:
    editor = grid.tree.itemWidget(row(grid, 1, 1), 1)
    assert isinstance(editor, QComboBox)
    return editor


def test_values_change_in_the_rows_there_are(grid: PropertyGrid) -> None:
    said: list[object] = []
    grid.property_edited.connect(lambda key, value: said.append((key, value)))
    list_, width = color(grid), row(grid, 1, 0)
    grid.show_sections("Two", rows("2", 3, note="b"))
    assert grid.caption.text() == "Two"
    assert grid.sections() == [
        ("Plain", [("Kind", "b")]),
        ("Own", [("Width", "2"), ("Color", "Green")]),
    ]
    assert color(grid) is list_ and row(grid, 1, 0) is width
    assert (width.toolTip(1), list_.toolTip()) == ("2", "Green")
    # What a list offers changes with the rest.
    more = [*COLORS, Choice("Blue", 5)]
    grid.show_sections("Two", rows("2", 5, more))
    assert color(grid) is list_ and list_.count() == 3 and list_.currentText() == "Blue"
    grid.show_sections("Two", rows("2", 9, more))
    assert (list_.currentIndex(), list_.currentText()) == (-1, "")
    assert said == [], "nobody chose anything"
    list_.setCurrentIndex(0)
    assert said == [("color", 1)]


def test_what_was_typed_and_not_taken_goes_away(grid: PropertyGrid) -> None:
    color(grid).setEditText("no color")
    grid.show_sections("One", rows())
    assert color(grid).currentText() == "Red"


def test_other_rows_are_made_again(grid: PropertyGrid) -> None:
    list_ = color(grid)
    other = rows()
    grid.show_sections("One", [other[0], Section("own", "Propio", other[1].rows)])
    assert color(grid) is not list_ and grid.sections()[1][0] == "Propio"
    locked = [Property("width", "Width", "1"), other[1].rows[1]]
    grid.show_sections("One", [other[0], Section("own", "Propio", locked)])
    assert not row(grid, 1, 0).flags() & row(grid, 1, 0).flags().ItemIsEditable
    grid.show_sections("None", [])
    assert grid.sections() == []


def test_the_rows_of_a_kind_seen_before_come_back(grid: PropertyGrid) -> None:
    said: list[object] = []
    grid.property_edited.connect(lambda key, value: said.append((key, value)))
    list_, tree = color(grid), grid.tree
    grid.show_sections("Drawing", [Section("other", "Other", [("Name", "x")])])
    assert grid.tree is not tree and not tree.isVisible() and grid.tree.isVisible()
    assert grid.sections() == [("Other", [("Name", "x")])]
    grid.show_sections("Two", rows("2", 3, note="b"))
    assert grid.tree is tree and color(grid) is list_, "not made again"
    assert grid.sections() == [
        ("Plain", [("Kind", "b")]),
        ("Own", [("Width", "2"), ("Color", "Green")]),
    ]
    assert said == [], "nobody chose anything"
    list_.setCurrentIndex(0)
    assert said == [("color", 1)]


def test_the_first_rows_go_in_the_tree_there_is(qtbot: QtBot) -> None:
    grid = PropertyGrid()
    qtbot.addWidget(grid)
    first = grid.tree
    grid.show_sections("One", rows())
    assert grid.tree is first and len(grid.findChildren(QTreeWidget)) == 1


def test_what_was_typed_is_not_given_to_the_next_kind(grid: PropertyGrid) -> None:
    said: list[object] = []
    grid.property_edited.connect(lambda key, value: said.append((key, value)))
    list_ = color(grid)
    list_.setFocus()
    list_.setEditText("no color")
    grid.show_sections("Drawing", [Section("other", "Other", [("Name", "x")])])
    grid.show_sections("One", rows())
    assert color(grid) is list_ and list_.currentText() == "Red"
    assert said == []


def test_a_value_being_written_does_not_come_back(grid: PropertyGrid) -> None:
    def written() -> QLineEdit | None:
        """The editor of a value; a list's own is inside the list."""
        only = Qt.FindChildOption.FindDirectChildrenOnly
        return grid.tree.viewport().findChild(QLineEdit, options=only)

    tree = grid.tree
    tree.editItem(row(grid, 1, 0), 1)
    assert written() is not None
    grid.show_sections("Drawing", [Section("other", "Other", [("Name", "x")])])
    grid.show_sections("One", rows())
    assert grid.tree is not tree
    assert written() is None


def test_only_the_last_kinds_are_kept(grid: PropertyGrid) -> None:
    first = grid.tree
    for name in range(KEPT_ROWS - 1):
        grid.show_sections("Other", [Section(str(name), "Other", [("Name", "x")])])
    grid.show_sections("One", rows())
    assert grid.tree is first
    for name in range(KEPT_ROWS):
        grid.show_sections("Other", [Section(str(name), "Other", [("Name", "x")])])
    grid.show_sections("One", rows())
    assert grid.tree is not first


def test_a_new_theme_reaches_the_rows_kept(grid: PropertyGrid) -> None:
    kept = grid.tree
    kept.setStyleSheet("")
    grid.show_sections("Drawing", [Section("other", "Other", [("Name", "x")])])
    grid.restyle()
    assert kept.styleSheet() == grid.tree.styleSheet() != ""


def test_a_value_being_written_goes_with_its_row(grid: PropertyGrid) -> None:
    grid.tree.editItem(row(grid, 1, 0), 1)
    writing = grid.tree.viewport().findChild(QLineEdit)
    assert writing is not None
    before = row(grid, 1, 0)
    grid.show_sections("Two", rows("2"))
    assert row(grid, 1, 0) is not before, "it was of what is no longer selected"
    assert row(grid, 1, 0).text(1) == "2"


def test_a_section_folded_elsewhere_folds(grid: PropertyGrid) -> None:
    grid.folded.add("own")
    grid.show_sections("One", rows("3"))
    title = grid.tree.topLevelItem(1)
    assert title is not None and not title.isExpanded()
