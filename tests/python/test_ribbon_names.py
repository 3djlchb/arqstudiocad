"""The ribbon's names go with the size (ADR 0067 D1): a large icon keeps
its name, a small one stands alone, in the ribbon, in a button's list and
in a group's panel. Without an icon, the name shows."""

from collections.abc import Iterator
from typing import Any

import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, QRect, QSize, Qt
from PySide6.QtGui import QAccessible, QAction, QCursor, QEnterEvent, QIcon, QMouseEvent, QPixmap
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QToolButton, QWidget
from pytestqt.qtbot import QtBot
from shiboken6 import delete
from test_workspaces import make_window, ribbon

from arqstudiocad.i18n import set_language
from arqstudiocad.ui.command_icons import LARGE_ICON, SMALL_ICON
from arqstudiocad.ui.main_window import MainWindow
from arqstudiocad.ui.ribbon import (
    LARGE_LIST_HEIGHT,
    LIST_WIDTH,
    NAMED_GAP,
    SMALL_ARROW,
    SMALL_WIDTH,
    IconList,
    LargeButton,
    NamePanel,
    RibbonGroupWidget,
)
from arqstudiocad.workspaces import DropDown, RibbonGroup

ICON_ONLY = Qt.ToolButtonStyle.ToolButtonIconOnly
TEXT_ONLY = Qt.ToolButtonStyle.ToolButtonTextOnly
BESIDE = Qt.ToolButtonStyle.ToolButtonTextBesideIcon


@pytest.fixture(autouse=True)
def _pointer_away() -> None:
    """Where no list opens: Qt sends its own Enter to what opens under it,
    wherever the test before left it."""
    QCursor.setPos(790, 790)


@pytest.fixture
def window(qtbot: QtBot) -> Iterator[MainWindow]:
    yield make_window(qtbot)
    set_language("en")


@pytest.fixture
def owner(qtbot: QtBot) -> QWidget:
    made = QWidget()
    qtbot.addWidget(made)
    return made


def drawn(name: str) -> QAction:
    """A command with an icon."""
    pixmap = QPixmap(LARGE_ICON, LARGE_ICON)
    pixmap.fill(Qt.GlobalColor.red)
    return QAction(QIcon(pixmap), name)


def small_buttons(window: MainWindow) -> list[QToolButton]:
    return [b for g in ribbon(window).groups for b in g.buttons if not isinstance(b, LargeButton)]


def test_every_small_button_is_its_icon_alone_in_every_language(window: MainWindow) -> None:
    found = small_buttons(window)
    assert len(found) > 30
    for language in ("en", "es"):
        window.change_language(language)
        for button in found:
            where = (language, button.objectName())
            assert not button.icon().isNull(), where
            assert button.toolButtonStyle() == ICON_ONLY, where
            width = SMALL_WIDTH + (SMALL_ARROW if button.menu() else 0)
            assert button.sizeHint().width() == width, where
            read = QAccessible.queryAccessibleInterface(button)
            assert read.text(QAccessible.Text.Name) == button.text() != "", where
    large = [b for g in ribbon(window).groups for b in g.buttons if isinstance(b, LargeButton)]
    assert large and all(b.toolButtonStyle() != ICON_ONLY and b.name() for b in large)


def test_home_in_spanish_fits_a_1366_px_screen(window: MainWindow) -> None:
    """It took 1682 px with the names (ADR 0067)."""
    measure = window.fontMetrics().horizontalAdvance
    if measure("i") == measure("W"):
        # Offscreen on Windows Qt finds no fonts and every letter is a wide
        # box: a width in pixels says nothing there.
        pytest.skip("no fonts to measure the names with")
    window.change_language("es")
    page = ribbon(window)._pages["home"].widget()
    assert page is not None
    assert 900 < page.sizeHint().width() < 1366


def test_a_command_without_an_icon_shows_its_name(qtbot: QtBot) -> None:
    actions = {"A": QAction("Plain"), "B": drawn("Drawn")}
    group = RibbonGroupWidget(RibbonGroup("g", lambda: "G", ("A", "B")), actions)
    qtbot.addWidget(group)
    plain, icon = group.buttons
    assert plain.toolButtonStyle() == TEXT_ONLY and icon.toolButtonStyle() == ICON_ONLY
    assert plain.sizeHint().width() >= plain.fontMetrics().horizontalAdvance("Plain")


def test_a_button_that_only_opens_its_list_draws_no_name(qtbot: QtBot) -> None:
    """Drawn here, not by Qt: the name must not show over the icon."""

    def shown(title: str) -> QToolButton:
        actions = {"A": drawn("One"), "B": drawn("Two")}
        spec = RibbonGroup(
            "g",
            lambda: "G",
            ("menu:x",),
            dropdowns=(DropDown("menu:x", ("A", "B"), title=lambda: title),),
        )
        group = RibbonGroupWidget(spec, actions)
        qtbot.addWidget(group)
        group.show()
        (button,) = group.buttons
        return button

    short, long = shown("i"), shown("WWWWWWWW")
    assert short.size() == long.size()
    image = short.grab().toImage()
    assert image == long.grab().toImage()
    arrow = QRect(SMALL_WIDTH, 0, SMALL_ARROW, short.height())
    inks = {
        image.pixelColor(x, y).name()
        for x in range(arrow.left(), arrow.right() + 1)
        for y in range(arrow.height())
    }
    assert len(inks) > 1, "its arrow"


def test_a_list_goes_with_its_button(window: MainWindow) -> None:
    """A large button's: large icons with their names, one to a row. A
    small one's: a row of icons, or small ones with their names."""
    seen = set()
    named = 0
    for button in (b for g in ribbon(window).groups for b in g.buttons):
        menu = button.menu()
        if not isinstance(menu, IconList):
            continue
        large = isinstance(button, LargeButton)
        if not menu.in_a_row() and not large:
            named += 1
            continue
        seen.add(large)
        menu.popup(QPoint(0, 0))
        side = LARGE_ICON if large else SMALL_ICON
        for one in menu.buttons:
            assert one.toolButtonStyle() == (BESIDE if large else ICON_ONLY), one.text()
            assert one.iconSize() == QSize(side, side)
            assert one.accessibleName() == one.text() != ""
        places = [one.geometry() for one in menu.buttons]
        if large:
            assert len({p.x() for p in places}) == 1 and len({p.y() for p in places}) > 1
            assert {p.height() for p in places} == {LARGE_LIST_HEIGHT}
        else:
            assert len({p.y() for p in places}) == 1 and len({p.x() for p in places}) > 1
            assert {p.width() for p in places} == {LIST_WIDTH}
        menu.close()
    assert seen == {True, False} and named == 1, "the wrapping of a table's texts"


def a_named_list(owner: QWidget) -> tuple[IconList, dict[str, QAction]]:
    beside = DropDown("menu:more", ("C", "D"), lambda: "More", named=True)
    listed = DropDown(
        "A", ("A", "menu:more", "B"), named=True, lines=frozenset({"B"}), branches=(beside,)
    )
    actions = {name: drawn(f"Command {name}") for name in listed.commands}
    assert list(actions) == ["A", "C", "D", "B"]
    menu = IconList(actions, False, owner, listed)
    menu.popup(QPoint(20, 20))
    return menu, actions


def test_a_small_button_s_list_may_have_names(owner: QWidget) -> None:
    menu, _actions = a_named_list(owner)
    assert not menu.in_a_row()
    names = [button.accessibleName() for button in menu.buttons]
    assert names == ["Command A", "More", "Command B"]
    for one in menu.buttons:
        assert one.toolButtonStyle() == BESIDE
        assert one.iconSize() == QSize(SMALL_ICON, SMALL_ICON)
        assert one.text() == NAMED_GAP + one.accessibleName(), "apart from its icon"
    first, more, last = (one.geometry() for one in menu.buttons)
    assert {g.x() for g in (first, more, last)} == {first.x()}
    assert {g.width() for g in (first, more, last)} == {first.width()}
    assert more.top() == first.bottom() + 1
    assert last.top() > more.bottom() + 1, "a line between them"
    menu.close()


def test_an_item_of_a_list_opens_another_beside_it(qtbot: QtBot, owner: QWidget) -> None:
    menu, actions = a_named_list(owner)
    ran: list[tuple[str, bool]] = []
    for name, action in actions.items():
        action.triggered.connect(lambda _=False, n=name: ran.append((n, menu.isVisible())))
    (branch,) = menu.branches
    beside = branch.menu_beside
    picked: list[QAction] = []
    menu.picked.connect(picked.append)

    # A click opens it, clear of the first; one of its commands closes both.
    branch.click()
    assert beside.isVisible() and menu.isVisible()
    edge = menu.geometry().right()
    assert edge - 8 <= beside.x() <= edge + 1
    beside.buttons[1].click()
    assert not beside.isVisible() and not menu.isVisible()
    assert ran == [("D", False)] and picked == [actions["D"]]

    # From the keyboard: Right opens it, Left and Esc go back.
    menu.popup(QPoint(20, 20))
    for back in (Qt.Key.Key_Left, Qt.Key.Key_Escape):
        branch.setFocus()
        QTest.keyClick(branch, Qt.Key.Key_Right)
        assert beside.isVisible()
        QTest.keyClick(beside, back)
        assert not beside.isVisible() and menu.isVisible()
    QTest.keyClick(branch, Qt.Key.Key_Return)
    QTest.keyClick(beside, Qt.Key.Key_Down)
    QTest.keyClick(beside.focusWidget(), Qt.Key.Key_Return)
    assert ran[1:] == [("C", False)] and not menu.isVisible()

    # The pointer resting on it opens it; one that goes by does not.
    menu.popup(QPoint(20, 20))
    at = QPointF(3, 3)
    QApplication.sendEvent(branch, QEnterEvent(at, at, at))
    QApplication.sendEvent(branch, QEvent(QEvent.Type.Leave))
    QTest.qWait(300)
    assert not beside.isVisible()
    QApplication.sendEvent(branch, QEnterEvent(at, at, at))
    qtbot.waitUntil(beside.isVisible)
    menu.close()


def test_the_list_beside_goes_as_the_pointer_does(owner: QWidget) -> None:
    menu, actions = a_named_list(owner)
    ran: list[str] = []
    actions["A"].triggered.connect(lambda: ran.append("A"))
    (branch,) = menu.branches
    beside = branch.menu_beside

    def mouse(kind: QEvent.Type, place: QPoint) -> None:
        """What the list beside hears, wherever the pointer is."""
        press = kind == QEvent.Type.MouseButtonPress
        none, left = Qt.MouseButton.NoButton, Qt.MouseButton.LeftButton
        event = QMouseEvent(
            kind,
            QPointF(beside.mapFromGlobal(place)),
            QPointF(place),
            left if press else none,
            left if press else none,
            Qt.KeyboardModifier.NoModifier,
        )
        QApplication.sendEvent(beside, event)

    def middle(widget: QWidget) -> QPoint:
        return widget.mapToGlobal(widget.rect().center())

    move, press = QEvent.Type.MouseMove, QEvent.Type.MouseButtonPress
    first = menu.buttons[0]
    branch.click()
    mouse(move, middle(branch))
    mouse(move, middle(beside.buttons[0]))
    assert beside.isVisible()
    mouse(move, middle(first))
    assert not beside.isVisible() and menu.isVisible()
    # A press on another item of the first list is on that item.
    branch.click()
    mouse(press, middle(first))
    assert ran == ["A"] and not beside.isVisible() and not menu.isVisible()
    # On its own, it closes; out of both, both do.
    menu.popup(QPoint(20, 20))
    branch.click()
    mouse(press, middle(branch))
    assert not beside.isVisible() and menu.isVisible()
    branch.click()
    mouse(press, QPoint(700, 700))
    assert not beside.isVisible() and not menu.isVisible()


def test_an_item_that_opens_a_list_shows_whether_one_of_it_is_pressed(owner: QWidget) -> None:
    menu, actions = a_named_list(owner)
    (branch,) = menu.branches
    assert not branch.isChecked()
    actions["D"].setCheckable(True)
    actions["D"].setChecked(True)
    assert branch.isChecked()
    branch.click()
    assert branch.isChecked(), "the click presses nothing"
    actions["D"].setChecked(False)
    assert not branch.isChecked()
    menu.close()


@pytest.mark.parametrize(
    ("wrong", "said"),
    [
        ({"lines": frozenset({"A"})}, "needs names"),
        ({"named": True, "lines": frozenset({"Z"})}, "line over none"),
        ({"named": True, "items": ("A", "menu:x")}, "do not agree"),
        ({"named": True, "branches": (DropDown("menu:x", ("B",), lambda: "X"),)}, "do not agree"),
    ],
)
def test_a_list_that_cannot_be_is_refused(wrong: dict[str, Any], said: str) -> None:
    with pytest.raises(ValueError, match=said):
        DropDown(**{"name": "A", "items": ("A", "B"), **wrong})


def test_a_list_s_item_without_an_icon_shows_its_name(owner: QWidget) -> None:
    for large in (True, False):
        menu = IconList({"A": QAction("Plain"), "B": drawn("Drawn")}, large, owner)
        menu.aboutToShow.emit()
        plain, icon = menu.buttons
        assert plain.toolButtonStyle() == TEXT_ONLY and icon.toolButtonStyle() != TEXT_ONLY


def test_a_panel_s_commands_are_a_row_of_icons(window: MainWindow) -> None:
    (draw,) = [g for g in ribbon(window).groups if g.group.name == "draw"]
    panel = draw.name_panel
    assert isinstance(panel, NamePanel)
    panel.popup(QPoint(0, 0))
    buttons = list(panel.commands.values())
    assert len(buttons) == 6 and {b.toolButtonStyle() for b in buttons} == {ICON_ONLY}
    assert len({b.y() for b in buttons}) == 1
    assert [b.x() for b in buttons] == sorted({b.x() for b in buttons})
    panel.close()


def test_a_list_works_from_the_keyboard(qtbot: QtBot, owner: QWidget) -> None:
    actions = {"A": drawn("One"), "B": drawn("Two"), "C": drawn("Three")}
    actions["A"].setEnabled(False)
    ran: list[tuple[str, bool]] = []
    for large in (True, False):
        menu = IconList(actions, large, owner)
        for name, action in actions.items():
            action.triggered.connect(lambda _=False, n=name, m=menu: ran.append((n, m.isVisible())))
        menu.popup(QPoint(0, 0))
        qtbot.waitUntil(menu.isVisible)
        assert menu.focusWidget() is None, "nothing lit until a key"
        QTest.keyClick(menu, Qt.Key.Key_Down)
        assert menu.focusWidget() is menu.buttons[1], "the first that can run"
        QTest.keyClick(menu.focusWidget(), Qt.Key.Key_Right)
        assert menu.focusWidget() is menu.buttons[2]
        QTest.keyClick(menu.focusWidget(), Qt.Key.Key_Down)
        assert menu.focusWidget() is menu.buttons[1], "round again"
        QTest.keyClick(menu.focusWidget(), Qt.Key.Key_Up)
        QTest.keyClick(menu.focusWidget(), Qt.Key.Key_Left)
        QTest.keyClick(menu.focusWidget(), Qt.Key.Key_Return)
        assert not menu.isVisible()
        menu.popup(QPoint(0, 0))
        QTest.keyClick(menu, Qt.Key.Key_Escape)
        assert not menu.isVisible()
        for action in actions.values():
            action.triggered.disconnect()
    assert ran == [("B", False), ("B", False)], "closed before it runs"


def test_a_list_gone_stops_hearing_its_actions(owner: QWidget) -> None:
    """A tab rebuilt by Interface Settings leaves its lists behind."""
    action = drawn("One")
    menu = IconList({"A": action}, False, owner)
    menu.aboutToShow.emit()
    action.setText("Two")
    assert menu.buttons[0].accessibleName() == "Two"
    delete(menu)
    action.setText("Three")  # nothing raised
