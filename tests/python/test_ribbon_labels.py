"""A large ribbon button's name of two words or more, on two lines under
its icon, as AutoCAD's, so the button is no wider than its longer line
(maintainer, 2026-12-10)."""

import pytest
from PySide6.QtCore import QPoint, QSize, Qt
from PySide6.QtGui import QAction, QColor, QFontMetrics, QIcon, QImage, QPalette, QPixmap
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QMenu, QToolButton
from pytestqt.qtbot import QtBot
from test_workspaces import make_window, ribbon

from arqstudiocad.i18n import set_language
from arqstudiocad.ui.command_icons import LARGE_ICON
from arqstudiocad.ui.main_window import MainWindow
from arqstudiocad.ui.ribbon import (
    LARGE_ARROW,
    LARGE_ARROW_GAP,
    LARGE_GAP,
    LARGE_HEIGHT,
    LARGE_MARGIN,
    LargeButton,
    RibbonGroupWidget,
    two_lines,
)
from arqstudiocad.workspaces import DropDown, RibbonGroup


def large(window: MainWindow, group: str, name: str) -> QToolButton:
    (found,) = [g for g in ribbon(window).groups if g.group.name == group]
    shown = [c for c in found.group.commands if not c.startswith("control:")]
    button = found.buttons[shown.index(name)]
    assert isinstance(button, LargeButton)
    return button


def test_a_name_breaks_where_its_longer_line_is_shortest(qtbot: QtBot) -> None:
    metrics = QToolButton().fontMetrics()
    assert two_lines("Capas", metrics) == "Capas"
    assert two_lines("Insert Block", metrics) == "Insert\nBlock"
    assert two_lines("Cerrar editor de bloques", metrics) == "Cerrar editor\nde bloques"
    assert two_lines("Close Block Editor", metrics) == "Close Block\nEditor"
    # Spaces in excess are one break, not an empty line.
    assert two_lines("  Igualar   propiedades ", metrics) == "Igualar\npropiedades"
    # Of equal words, the first line the shorter.
    assert two_lines("ab ab ab", metrics) == "ab\nab ab"


def test_the_home_tab_s_names_stand_on_two_lines_and_narrower(qtbot: QtBot) -> None:
    window = make_window(qtbot)
    try:
        window.change_language("es")
        insert = large(window, "home_block", "INSERT")
        match = large(window, "properties", "MATCHPROP")
        layers = large(window, "layers", "LAYER")
        assert insert.text() == "Insertar\nbloque"
        assert match.text() == "Igualar\npropiedades"
        assert layers.text() == "Capas"
        metrics = QFontMetrics(match.font())
        for button, whole in ((insert, "Insertar bloque"), (match, "Igualar propiedades")):
            # Whole wherever it is read: its action, tooltip and name.
            action = button.defaultAction()
            assert action is not None and "\n" not in action.text()
            assert "\n" not in button.toolTip()
            assert button.accessibleName() == whole
            # No wider than its longer line and its margins, its arrow too.
            assert button.width() < metrics.horizontalAdvance(whole)
            assert button.height() == LARGE_HEIGHT
        # A new language, broken anew.
        window.change_language("en")
        assert insert.text() == "Insert\nBlock"
        assert match.text() == "Match\nProperties"
        assert match.accessibleName() == "Match Properties"
    finally:
        set_language("en")


def test_a_list_only_button_named_by_its_title_breaks_too(qtbot: QtBot) -> None:
    # A large list-only button shows its title, as the ribbon names it.
    title = ["More Tools"]
    group = RibbonGroup(
        "g",
        lambda: "G",
        ("menu:more",),
        large=frozenset({"menu:more"}),
        dropdowns=(DropDown("menu:more", ("ONE", "TWO"), title=lambda: title[0]),),
    )
    actions = {name: QAction(name) for name in ("ONE", "TWO")}
    widget = RibbonGroupWidget(group, actions)
    qtbot.addWidget(widget)
    (button,) = widget.buttons
    assert isinstance(button, LargeButton)
    assert button.text() == "More\nTools"
    assert button.toolTip() == button.accessibleName() == "More Tools"
    # Named again in a new language, broken anew.
    title[0] = "Más herramientas"
    widget.retranslate()
    assert button.text() == "Más\nherramientas"
    title[0] = "Configuration"
    widget.retranslate()
    assert button.text() == "Configuration"


def rendered(qtbot: QtBot, name: str) -> QImage:
    """A large button named ``name`` with a red square for its icon, as
    painted, on white."""
    red = QPixmap(LARGE_ICON, LARGE_ICON)
    red.fill(QColor("red"))
    action = QAction(QIcon(red), name)
    button = LargeButton()
    qtbot.addWidget(button)
    # Dark on white, whatever theme an earlier test left.
    button.setPalette(QPalette(QColor("white")))
    button.setIconSize(QSize(LARGE_ICON, LARGE_ICON))
    button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
    button.setAutoRaise(True)
    button.setDefaultAction(action)
    button.resize(button.sizeHint())
    image = QImage(button.size(), QImage.Format.Format_RGB32)
    image.fill(QColor("white"))
    button.render(image)
    return image


NONE = Qt.KeyboardModifier.NoModifier


def line_tops(found: list[int]) -> list[int]:
    """The first row of each line of text, a gap of three rows or less
    being within one line (thin strokes leave rows bare)."""
    return [y for y in found if not any(y - k in found for k in (1, 2, 3))]


def rows(image: QImage, red: bool) -> list[int]:
    """The rows holding red (the icon) or dark (the name) pixels."""
    found = []
    for y in range(image.height()):
        for x in range(image.width()):
            c = image.pixelColor(x, y)
            is_red = c.red() > 200 and c.green() < 60 and c.blue() < 60
            dark = c.red() < 128 and c.green() < 128 and c.blue() < 128
            if (red and is_red) or (not red and dark):
                found.append(y)
                break
    return found


@pytest.mark.parametrize("name", ["Insert Block", "Close Block Editor"])
def test_every_large_icon_stands_at_one_height_and_its_name_fits(qtbot: QtBot, name: str) -> None:
    # Its first line's letters as one word: one line, the same letters
    # (whatever the font, their ink starts where the first line's does).
    first = two_lines(name, QToolButton().fontMetrics()).split("\n")[0]
    one, two = rendered(qtbot, first.replace(" ", "")), rendered(qtbot, name)
    assert one.height() == two.height() == LARGE_HEIGHT
    icon_one, icon_two = rows(one, red=True), rows(two, red=True)
    assert icon_one and icon_one == icon_two, "the icon at the same height"
    assert len(icon_two) == LARGE_ICON
    text, single = rows(two, red=False), rows(one, red=False)
    # Its lines under the icon and inside the button: the first where a
    # single line stands, the second a line under it.
    assert text and min(text) > max(icon_two) and max(text) < LARGE_HEIGHT - 1
    tops = line_tops(text)
    # Within a pixel: where a line falls between pixels, its smoothing does.
    assert len(tops) == 2 and abs(tops[0] - min(single)) <= 1
    assert tops[1] - tops[0] >= QFontMetrics(QToolButton().font()).height() - 3


def split(qtbot: QtBot, name: str = "Insert Block") -> tuple[LargeButton, QAction, list[str]]:
    """A large split button as the ribbon builds one, its action, and the
    list's openings."""
    red = QPixmap(LARGE_ICON, LARGE_ICON)
    red.fill(QColor("red"))
    action = QAction(QIcon(red), name)
    button = LargeButton()
    qtbot.addWidget(button)
    button.setIconSize(QSize(LARGE_ICON, LARGE_ICON))
    button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
    button.setAutoRaise(True)
    button.setDefaultAction(action)
    menu = QMenu(button)
    menu.addAction("Other")
    button.setMenu(menu)
    button.setPopupMode(QToolButton.ToolButtonPopupMode.MenuButtonPopup)
    button.resize(button.sizeHint())
    button.show()
    qtbot.waitExposed(button)
    opened: list[str] = []
    button.showMenu = lambda: opened.append("list")  # type: ignore[method-assign]
    return button, action, opened


def test_a_split_button_runs_from_its_icon_and_lists_from_its_name(qtbot: QtBot) -> None:
    # As AutoCAD's: the icon above runs the command, the name and its
    # arrow below open the list, its whole width either way.
    button, action, opened = split(qtbot)
    ran: list[bool] = []
    action.triggered.connect(lambda: ran.append(True))
    right = button.width() - 2
    for x in (button.width() // 2, right):
        QTest.mouseClick(button, Qt.MouseButton.LeftButton, NONE, QPoint(x, LARGE_ICON // 2))
    assert ran == [True, True] and opened == []
    for x in (button.width() // 2, right, 2):
        QTest.mouseClick(button, Qt.MouseButton.LeftButton, NONE, QPoint(x, LARGE_HEIGHT - 10))
    assert ran == [True, True] and opened == ["list", "list", "list"]


def test_an_arrow_follows_the_name_of_a_button_with_a_list(qtbot: QtBot) -> None:
    button, _, _ = split(qtbot)
    plain = LargeButton()
    qtbot.addWidget(plain)
    plain.setIconSize(QSize(LARGE_ICON, LARGE_ICON))
    plain.setDefaultAction(QAction("Insert Block"))
    # The arrow after the longer line, "Block", widens it by its own width
    # only; no arrow at its side as Qt's.
    metrics = QFontMetrics(button.font())
    assert metrics.horizontalAdvance("Insert") > metrics.horizontalAdvance("Block")
    grown = metrics.horizontalAdvance("Block") + LARGE_ARROW_GAP + LARGE_ARROW
    extra = max(0, grown - metrics.horizontalAdvance("Insert"))
    assert button.sizeHint().width() - plain.sizeHint().width() == extra
    # Drawn after the last line: ink right of "Block", in its rows.
    image = QImage(button.size(), QImage.Format.Format_RGB32)
    image.fill(QColor("white"))
    button.render(image)
    tops = line_tops(rows(image, red=False))
    # Where the arrow is drawn: after "Block", the two centered together.
    arrow = (button.width() - grown) // 2 + metrics.horizontalAdvance("Block") + LARGE_ARROW_GAP
    line = metrics.height()
    ink = [
        (x, y)
        for x in range(arrow + 1, arrow + LARGE_ARROW - 1)
        for y in range(tops[-1], min(tops[-1] + line, LARGE_HEIGHT - 2))
        if image.pixelColor(x, y).value() < 200
    ]
    assert ink, "the arrow after the name"


def lit(qtbot: QtBot, part: str | None) -> QImage:
    """A split button drawn with the mouse over ``part``."""
    button, _, _ = split(qtbot)
    if part is not None:
        y = LARGE_ICON // 2 if part == "upper" else LARGE_HEIGHT - 10
        QTest.mouseMove(button, QPoint(button.width() // 2, y))
        qtbot.waitUntil(lambda: button._hover == part)
    image = QImage(button.size(), QImage.Format.Format_RGB32)
    image.fill(QColor("white"))
    button.render(image)
    return image


def test_each_part_of_a_split_button_lights_on_its_own(qtbot: QtBot) -> None:
    calm, upper, lower = lit(qtbot, None), lit(qtbot, "upper"), lit(qtbot, "lower")
    at = LARGE_MARGIN + LARGE_ICON + LARGE_GAP
    top = (0, 0, calm.width(), at)
    bottom = (0, at, calm.width(), calm.height() - at)
    assert upper.copy(*top) != calm.copy(*top)
    assert upper.copy(*bottom) == calm.copy(*bottom)
    assert lower.copy(*bottom) != calm.copy(*bottom)
    assert lower.copy(*top) == calm.copy(*top)
