"""The ribbon's names go with the size (ADR 0067 D1): a large icon keeps
its name, a small one stands alone, in the ribbon, in a button's list and
in a group's panel. Without an icon, the name shows."""

from collections.abc import Iterator

import pytest
from PySide6.QtCore import QPoint, QRect, QSize, Qt
from PySide6.QtGui import QAccessible, QAction, QIcon, QPixmap
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QToolButton, QWidget
from pytestqt.qtbot import QtBot
from shiboken6 import delete
from test_workspaces import make_window, ribbon

from arqstudiocad.i18n import set_language
from arqstudiocad.ui.command_icons import LARGE_ICON, SMALL_ICON
from arqstudiocad.ui.main_window import MainWindow
from arqstudiocad.ui.ribbon import (
    LARGE_LIST_HEIGHT,
    LIST_WIDTH,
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
    small one's: a row of icons."""
    seen = set()
    for button in (b for g in ribbon(window).groups for b in g.buttons):
        menu = button.menu()
        if not isinstance(menu, IconList):
            continue
        large = isinstance(button, LargeButton)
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
    assert seen == {True, False}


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
