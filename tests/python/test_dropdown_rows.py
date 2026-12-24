"""Every dropdown opens with at most 10 rows and a scroll bar on its right
for the rest (ADR 0060 D4): the ribbon's, the palettes', the dialogs'."""

import re
from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtWidgets import QApplication, QComboBox, QWidget
from pytestqt.qtbot import QtBot
from test_workspaces import make_window

from arqstudiocad.core import CadUnits
from arqstudiocad.ui.app_style import Dropdown, DropdownStyle, install_style
from arqstudiocad.ui.list_settings import DROPDOWN_ROWS
from arqstudiocad.ui.ribbon_controls import CurrentLayerControl, CurrentLineweightControl
from arqstudiocad.ui.theme import apply_theme
from arqstudiocad.ui.units_dialog import UnitsDialog

SOURCES = Path(__file__).parents[2] / "python" / "arqstudiocad"


@pytest.fixture
def app() -> Iterator[QApplication]:
    """The application with its own style, as the program starts it; the
    style the tests had, put back after."""
    application = QApplication.instance()
    assert isinstance(application, QApplication)
    original = application.style().name()
    install_style(application)
    yield application
    application.setStyle(original)


def rows_shown(qtbot: QtBot, box: QComboBox) -> int:
    """The rows ``box`` shows when it opens, the scroll bar for the rest."""
    box.showPopup()
    view = box.view()
    qtbot.waitUntil(view.isVisible)
    area = view.viewport().rect()
    column = box.modelColumn()
    shown = sum(
        1
        for row in range(box.count())
        if area.top() <= view.visualRect(view.model().index(row, column)).top()
        and view.visualRect(view.model().index(row, column)).bottom() <= area.bottom()
    )
    assert view.sizeHintForColumn(column) <= area.width(), f"{box.objectName()}: a row is cut short"
    scrolls = view.verticalScrollBar().maximum() > 0
    rows = [view.visualRect(view.model().index(row, column)) for row in range(box.count())]
    seen = (
        f"{box.objectName()}: viewport {area.height()} px, popup {view.window().height()} px, "
        f"rows {[(r.top(), r.height()) for r in rows[: box.maxVisibleItems() + 1]]}, "
        f"horizontal bar {view.horizontalScrollBar().isVisible()}, "
        f"screen {box.screen().availableGeometry().height()} px"
    )
    box.hidePopup()
    assert scrolls == (box.count() > box.maxVisibleItems()), seen
    if shown != min(box.count(), box.maxVisibleItems()):
        print(seen)
    return shown


def long_lists(widget: QWidget) -> list[QComboBox]:
    """The dropdowns of ``widget`` that hold more rows than they show."""
    return [
        box
        for box in widget.findChildren(QComboBox)
        if box.isVisible() and box.isEnabled() and box.count() > DROPDOWN_ROWS
    ]


def test_a_long_dropdown_opens_with_ten_rows(qtbot: QtBot, app: QApplication) -> None:
    box = Dropdown("ribbon.layer")
    qtbot.addWidget(box)
    box.addItems([f"Layer {n}" for n in range(30)])
    box.show()
    assert box.maxVisibleItems() == DROPDOWN_ROWS
    assert rows_shown(qtbot, box) == DROPDOWN_ROWS


def test_a_style_sheet_keeps_the_ten_rows(qtbot: QtBot, app: QApplication) -> None:
    # The ribbon and the palettes have style sheets of their own.
    parent = QWidget()
    qtbot.addWidget(parent)
    parent.setStyleSheet("QComboBox { padding: 1px 6px; }")
    box = Dropdown("ribbon.layer", parent)
    box.addItems([str(n) for n in range(25)])
    parent.show()
    assert rows_shown(qtbot, box) == DROPDOWN_ROWS


def test_a_short_dropdown_shows_all_its_rows(qtbot: QtBot, app: QApplication) -> None:
    box = Dropdown("ribbon.layer")
    qtbot.addWidget(box)
    box.addItems(["ByLayer", "ByBlock", "Continuous"])
    box.show()
    assert rows_shown(qtbot, box) == 3


def test_every_dropdown_of_the_window_opens_with_ten_rows(qtbot: QtBot, app: QApplication) -> None:
    window = make_window(qtbot)
    document = window.session.new_document()
    for n in range(30):
        _layer, changes = document.create_layer(f"A-Layer {n:02}")
        window.session.report(document, changes)
    found = long_lists(window)
    kinds = {type(box) for box in found}
    assert {CurrentLayerControl, CurrentLineweightControl} <= kinds, "the 31 layers, 27 weights"
    for box in found:
        assert rows_shown(qtbot, box) == DROPDOWN_ROWS, type(box).__name__


def test_a_dialog_s_long_dropdown_opens_with_ten_rows(qtbot: QtBot, app: QApplication) -> None:
    dialog = UnitsDialog(CadUnits())
    qtbot.addWidget(dialog)
    dialog.show()
    found = long_lists(dialog)
    assert dialog.insertion in found, "21 insertion units"
    for box in found:
        assert rows_shown(qtbot, box) == DROPDOWN_ROWS


def test_a_list_is_as_wide_as_its_longest_row(qtbot: QtBot, app: QApplication) -> None:
    box = Dropdown("ribbon.layer")
    qtbot.addWidget(box)
    box.addItems([f"Row {n}" for n in range(5)] + ["A layer name far longer than its control"])
    box.setFixedWidth(60)
    box.show()
    rows_shown(qtbot, box)
    box.showPopup()
    assert box.view().width() > 60, "the list keeps the control's width"
    box.hidePopup()


def test_the_theme_gives_the_application_fusion_and_the_dropdowns_their_style(
    qtbot: QtBot, app: QApplication
) -> None:
    app.setStyle("Windows")
    apply_theme(app, "dark")
    # Fusion itself: a style of Python's, asked for every widget's hints,
    # cost start-up about 80 ms on the reference machine.
    assert not isinstance(app.style(), DropdownStyle)
    assert app.style().name().lower() == "fusion"
    box = Dropdown("ribbon.layer")
    qtbot.addWidget(box)
    assert isinstance(box.style(), DropdownStyle)
    assert box.style().name().lower() == "fusion"


def test_every_dropdown_is_a_dropdown() -> None:
    # A plain QComboBox would open as Fusion's popup, every row tall.
    made = re.compile(r"\bQComboBox\(|^class \w+\(.*\bQComboBox\b", re.MULTILINE)
    for path in SOURCES.rglob("*.py"):
        if path.name == "app_style.py":
            continue
        assert not made.search(path.read_text(encoding="utf-8")), f"{path.name}: use Dropdown"


def test_nothing_brings_back_the_popup_or_more_rows() -> None:
    # A style sheet's `combobox-popup: 1` or a larger maxVisibleItems would
    # undo the rule for one list; the Predefined Lists tab (D5) is where a
    # list gets other rows, which Dropdown alone gives it.
    for path in SOURCES.rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        assert "combobox-popup" not in text, path.name
        if path.name != "app_style.py":
            assert "setMaxVisibleItems" not in text, path.name


def test_a_list_makes_room_for_its_scroll_bar_as_wide_as_it_is(
    qtbot: QtBot, app: QApplication
) -> None:
    # Offscreen on macOS the bar is 18 pixels wide where the style, asked
    # without the bar's own font, says 14: the longest row was cut short.
    box = Dropdown("ribbon.layer")
    qtbot.addWidget(box)
    box.addItems([f"A row longer than its control {n:02}" for n in range(30)])
    box.setFixedWidth(60)
    box.view().verticalScrollBar().setStyleSheet("QScrollBar:vertical { width: 30px; }")
    box.show()
    assert rows_shown(qtbot, box) == DROPDOWN_ROWS
    assert box.view().verticalScrollBar().width() == 30
    box.hidePopup()
