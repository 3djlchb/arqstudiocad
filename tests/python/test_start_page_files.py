"""The start page's recent drawings in their two views (ADR 0063 D3, D7):
the cards that fit, the mouse, the keyboard, the menu, a drawing not found."""

from pathlib import Path

import pytest
from PySide6.QtCore import QSettings, Qt
from PySide6.QtGui import QContextMenuEvent, QIcon, QPixmap
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget
from pytestqt.qtbot import QtBot
from test_dwg_preview import LaterWorker, dwg, picture
from ui_fakes import QuietUi

from arqstudiocad.dwg_preview import PNG
from arqstudiocad.ui.command_icons import start_icon_file
from arqstudiocad.ui.main_window import START_PAGE_VIEW_SETTING, MainWindow
from arqstudiocad.ui.previews import Previews
from arqstudiocad.ui.recent_menu import RecentFilesMenu
from arqstudiocad.ui.start_page import StartPage
from arqstudiocad.ui.start_page_files import CARD_WIDTH, FOUND_ROLE, PICTURE_ROLE, VIEWS
from arqstudiocad.ui.theme import THEMES


@pytest.fixture
def files(tmp_path: Path) -> list[Path]:
    return [
        dwg(tmp_path / f"{n:02}.dwg", (PNG, picture("PNG", color=f"#{n:02x}4060")))
        for n in range(10)
    ]


def make_page(qtbot: QtBot, files: list[Path], previews: Previews | None = None) -> StartPage:
    menu = RecentFilesMenu(None)
    qtbot.addWidget(menu)
    for path in reversed(files):
        menu.add(path)
    page = StartPage(menu, "dark", previews=previews)
    qtbot.addWidget(page)
    page.resize(1366, 640)
    page.show()
    QApplication.processEvents()
    return page


def test_the_cards_fill_the_rows_at_every_width(qtbot: QtBot, files: list[Path]) -> None:
    page = make_page(qtbot, files)
    cards = page.list
    assert cards.view == "thumbnails", "the default"
    for width in range(900, 1960, 53):
        page.resize(width, 640)
        QApplication.processEvents()
        cards.doItemsLayout()
        tops = [cards.visualItemRect(cards.item(i)).top() for i in range(cards.count())]
        first_row = tops.count(tops[0])
        assert first_row == min(10, cards.per_row), f"{width}: as many as measured"
        assert cards.entry_size().width() >= CARD_WIDTH, width


def test_the_scroll_bar_shows_only_when_the_cards_do_not_fit(
    qtbot: QtBot, files: list[Path]
) -> None:
    page = make_page(qtbot, files)
    assert not page.list.verticalScrollBar().isVisible()
    page.resize(1366, 300)
    QApplication.processEvents()
    assert page.list.verticalScrollBar().isVisible()
    page.list.doItemsLayout()
    tops = [page.list.visualItemRect(page.list.item(i)).top() for i in range(10)]
    assert tops.count(tops[0]) == page.list.per_row


def test_a_click_opens_and_the_pin_only_pins(qtbot: QtBot, files: list[Path]) -> None:
    page = make_page(qtbot, files)
    opened: list[Path] = []
    page.recent_requested.connect(opened.append)
    for view in VIEWS:
        page.set_view(view)
        QApplication.processEvents()
        opened.clear()
        third = page.list.paths()[2]
        view_port = page.list.viewport()
        QTest.mouseClick(view_port, Qt.MouseButton.LeftButton, pos=page.list.pin_place(2).center())
        assert opened == [] and page.list.paths()[0] == third, f"{view}: pinned, first"
        QTest.mouseClick(view_port, Qt.MouseButton.LeftButton, pos=page.list.pin_place(0).center())
        assert page.list.paths()[2] == third, f"{view}: unpinned, back at its age"
        middle = page.list.visualItemRect(page.list.item(1)).center()
        QTest.mouseClick(view_port, Qt.MouseButton.LeftButton, pos=middle)
        assert opened == [page.list.paths()[1]], f"{view}: one click opens"
        QTest.mouseDClick(view_port, Qt.MouseButton.LeftButton, pos=middle)
        assert len(opened) == 1, f"{view}: a double click opens once"


def test_the_arrows_move_by_cards_and_rows(qtbot: QtBot, files: list[Path]) -> None:
    page = make_page(qtbot, files)
    cards = page.list
    row = cards.per_row
    assert 1 < row < 10
    keys = Qt.Key
    for key, expected in (
        (keys.Key_Right, 1),
        (keys.Key_Down, 1 + row),
        (keys.Key_Left, row),
        (keys.Key_Up, 0),
        (keys.Key_Up, 0),
        (keys.Key_End, 9),
        (keys.Key_Right, 9),
        (keys.Key_Home, 0),
    ):
        QTest.keyClick(cards, key)
        assert cards.currentRow() == expected, key
    page.set_view("list")
    QTest.keyClick(cards, keys.Key_Down)
    QTest.keyClick(cards, keys.Key_Right)
    assert cards.currentRow() == 1, "a list moves by rows alone"


def test_the_menu_key_opens_the_chosen_entrys_menu(qtbot: QtBot, files: list[Path]) -> None:
    page = make_page(qtbot, files)
    asked: list[Path] = []
    page.list.menu_requested.disconnect()
    page.list.menu_requested.connect(lambda path, _at: asked.append(path))
    page.list.choose(3)
    middle = page.list.viewport().rect().center()
    event = QContextMenuEvent(
        QContextMenuEvent.Reason.Keyboard, middle, page.list.viewport().mapToGlobal(middle)
    )
    page.list.contextMenuEvent(event)
    assert asked == [files[3]], "the chosen one, not the one in the middle"
    texts = [a.text() for a in page.entry_menu(files[3]).actions()]
    assert texts == ["&Open", "Pin to the list", "Remove from List"]


def test_the_pictures_come_after_the_page(qtbot: QtBot, files: list[Path]) -> None:
    worker = LaterWorker()
    page = make_page(qtbot, files, Previews(worker))
    item = page.list.item(0)
    qtbot.waitUntil(lambda: len(worker.waiting) == 10)
    assert item.data(PICTURE_ROLE) is None
    worker.work()
    shown = item.data(PICTURE_ROLE)
    assert isinstance(shown, QPixmap) and page.list.picture_ground(shown).name() == "#004060"


def test_the_pictures_are_asked_for_once_the_page_is_painted(
    qtbot: QtBot, files: list[Path]
) -> None:
    """Read while the page is made, they would hold it back (ADR 0063 D5)."""
    worker = LaterWorker()
    menu = RecentFilesMenu(None)
    qtbot.addWidget(menu)
    for path in files:
        menu.add(path)
    page = StartPage(menu, "dark", previews=Previews(worker))
    qtbot.addWidget(page)
    assert page.list.count() == 10 and worker.waiting == []
    page.show()
    qtbot.waitUntil(lambda: len(worker.waiting) == 10)
    worker.work()
    assert all(page.list.item(row).data(PICTURE_ROLE) is not None for row in range(10))
    # Later entries ask as they are made.
    files[0].write_bytes(files[1].read_bytes() + b" ")
    menu.pin(files[0])
    assert len(worker.waiting) == 1


def test_a_drawing_not_found_asks_what_to_do(
    qtbot: QtBot, files: list[Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    files[1].unlink()
    page = make_page(qtbot, files)
    assert page.list.item(1).data(FOUND_ROLE) is False
    opened: list[Path] = []
    browsed: list[Path] = []
    page.recent_requested.connect(opened.append)
    page.browse_requested.connect(browsed.append)
    page.list.choose(1)
    for answer in ("keep", "browse", "remove"):
        monkeypatch.setattr(page, "ask_missing", lambda _path, a=answer: a)
        assert files[1] in page.list.paths()
        QTest.keyClick(page.list, Qt.Key.Key_Return)
    assert opened == [] and browsed == [files[1]] and files[1] not in page.list.paths()


def test_the_view_chosen_is_remembered(qtbot: QtBot, tmp_path: Path) -> None:
    path = str(tmp_path / "s.ini")
    settings = QSettings(path, QSettings.Format.IniFormat)
    window = MainWindow(settings, ui=QuietUi())
    qtbot.addWidget(window)
    window.show()
    window.show_start_page()
    page = window.start_page
    assert page is not None and page.list.view == "thumbnails"
    page.view_buttons["list"].click()
    assert settings.value(START_PAGE_VIEW_SETTING) == "list"
    assert not page.headings.isHidden()
    later = MainWindow(settings, ui=QuietUi())
    qtbot.addWidget(later)
    later.show_start_page()
    assert later.start_page is not None and later.start_page.list.view == "list"


def test_the_focus_goes_through_the_page_in_order(qtbot: QtBot, files: list[Path]) -> None:
    page = make_page(qtbot, files)
    expected = [
        page.open_button,
        page.new_button,
        page.startup_box,
        page.search,
        page.view_buttons["thumbnails"],
        page.view_buttons["list"],
        page.list,
    ]
    widget = page.open_button.nextInFocusChain()
    found: list[QWidget] = [page.open_button]
    while widget is not None and widget is not page.open_button:
        stops = bool(widget.focusPolicy() & Qt.FocusPolicy.TabFocus)
        if stops and widget.isEnabled() and widget.isVisible() and page.isAncestorOf(widget):
            found.append(widget)
        widget = widget.nextInFocusChain()
    assert found == expected


def test_the_start_icons_exist_in_both_themes() -> None:
    names = [
        "help",
        "whats-new",
        "thumbnails",
        "list",
        "manuals",
        "drawing-file",
        "close-tab",
        "plus",
    ]
    names += ["start-page-16", "start-page-32"]
    for theme in THEMES:
        for name in names:
            path = start_icon_file(name, theme)
            assert path.is_file() and not QIcon(str(path)).pixmap(16, 16).isNull(), path
