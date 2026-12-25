"""The start page (ADR 0063, delivery 1): the Start tab filling the window,
the recent drawings with their pins, STARTPAGE and STARTUP."""

from pathlib import Path

from PySide6.QtCore import QLocale, QSettings, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QDockWidget, QToolBar
from pytestqt.qtbot import QtBot
from ui_fakes import QuietUi

from arqstudiocad.events import CommandCancelled, CommandFinished, Event
from arqstudiocad.i18n import set_language
from arqstudiocad.recent_files import LIMIT, RecentFiles
from arqstudiocad.ui.main_window import STARTUP_SETTING, MainWindow
from arqstudiocad.ui.recent_menu import (
    RECENT_FILES_SETTING,
    RECENT_PINNED_SETTING,
    RecentFilesMenu,
)
from arqstudiocad.ui.start_page import WIDE, StartPage
from arqstudiocad.ui.start_page_files import file_size_text


def drawing(path: Path) -> Path:
    """A DXF with one line."""
    codes = ["0", "SECTION", "2", "ENTITIES", "0", "LINE", "8", "0", "10", "0", "20", "0"]
    codes += ["30", "0", "11", "1", "21", "0", "31", "0", "0", "ENDSEC", "0", "EOF", ""]
    path.write_text("\n".join(codes), encoding="ascii")
    return path


def settings_at(tmp_path: Path) -> QSettings:
    return QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)


def make(qtbot: QtBot, settings: QSettings, ui: QuietUi | None = None) -> MainWindow:
    window = MainWindow(settings, ui=ui if ui is not None else QuietUi())
    qtbot.addWidget(window)
    window.show()
    return window


def wait(qtbot: QtBot, window: MainWindow) -> None:
    qtbot.waitUntil(lambda: window.runner.active is None, timeout=30_000)


def shown_chrome(window: MainWindow) -> set[str]:
    """The toolbars and palettes shown, and the status bar."""
    names = {
        w.objectName()
        for w in (*window.findChildren(QToolBar), *window.findChildren(QDockWidget))
        if w.parent() is window and w.isVisible()
    }
    if window.statusBar().isVisible():
        names.add("status_bar")
    return names


def page_names(page: StartPage) -> list[str]:
    return [path.name for path in page.list.paths()]


# The list and its pins


def test_pinned_drawings_come_first_and_do_not_count_towards_the_limit(tmp_path: Path) -> None:
    recent = RecentFiles()
    old, new = tmp_path / "old.dwg", tmp_path / "new.dwg"
    recent.add(old)
    recent.add(new)
    recent.pin(old)
    assert recent.paths == [old, new], "pinned first, whatever its age"
    for i in range(LIMIT + 3):
        recent.add(tmp_path / f"{i}.dwg")
    assert recent.paths[0] == old and len(recent.paths) == LIMIT + 1
    recent.pin(old, False)
    assert old not in recent.paths, "unpinned, it is the oldest and leaves"
    recent.add(old)
    recent.pin(old)
    recent.clear()
    assert recent.paths == [old], "Clear keeps the pinned drawings (ADR 0065 D2)"
    again = RecentFiles(recent.to_strings(), pinned=recent.pinned_strings())
    assert again.paths == [old] and again.is_pinned(old)
    recent.remove(old)
    assert recent.paths == [] and recent.pinned == []


def test_sizes_in_traditional_units() -> None:
    english, spanish = QLocale(QLocale.Language.English), QLocale(QLocale.Language.Spanish)
    assert file_size_text(421888, english) == "412 KB"
    assert file_size_text(1677722, english) == "1.6 MB"
    assert file_size_text(1677722, spanish) == "1,6 MB"
    assert file_size_text(100, english) == "1 KB"


# The page in the window


def test_the_start_tab_fills_the_window_and_gives_it_back(qtbot: QtBot, tmp_path: Path) -> None:
    settings = settings_at(tmp_path)
    plano = drawing(tmp_path / "plano.dxf")
    settings.setValue(RECENT_FILES_SETTING, [str(plano)])
    window = make(qtbot, settings)
    window.runner.execute("NEW")
    before = shown_chrome(window)
    assert window.command_window.objectName() in before and "status_bar" in before

    window.show_start_page()
    page = window.start_page
    assert page is not None
    assert window.tabs.indexOf(page) == 0 and window.tabs.tabText(0) == "Start"
    assert window.tabs.currentWidget() is page
    assert shown_chrome(window) == {"document_tabs"}, "only the document tabs stay (D1)"
    assert window.full_window.active
    drawing_before = window.session.active
    assert drawing_before is not None, "the drawing stays active: no panel refills"
    assert window.windowTitle() == "Start — ArqStudioCAD"
    actions = window.command_actions
    assert not actions["LINE"].isEnabled() and not actions["SAVE"].isEnabled()
    assert actions["NEW"].isEnabled() and actions["OPEN"].isEnabled()
    window.runner.execute("LINE")
    assert window.runner.active is None, "no drawing's commands on Start"
    assert "No drawing is in front." in window.command_window.history.toPlainText()
    refills: list[object] = []
    window.events.active_document_changed.connect(refills.append)

    window.tabs.bar.setCurrentIndex(1)
    assert shown_chrome(window) == before, "back as it was"
    assert window.session.active is drawing_before and refills == [], "no refill"
    assert window.windowTitle().startswith("Drawing1")
    assert actions["LINE"].isEnabled() and actions["SAVE"].isEnabled()
    qtbot.waitUntil(lambda: window._shown_viewport() is window.focusWidget())

    window.tabs.bar.setCurrentIndex(0)
    assert page_names(page) == ["plano.dxf"]
    page.list.choose(0)
    QTest.keyClick(page.list, Qt.Key.Key_Return)
    wait(qtbot, window)
    assert window.session.active is not None and window.session.active.name == "plano.dxf"
    assert window.tabs.currentWidget() is not page and shown_chrome(window) == before


def test_start_shares_the_palettes_places_once(qtbot: QtBot, tmp_path: Path) -> None:
    """Every palette hides or shows with Start: their places are shared
    once for all of them, not once for each."""
    window = make(qtbot, settings_at(tmp_path))
    window.runner.execute("NEW")
    window.show_start_page()
    qtbot.waitUntil(lambda: not window._share_waits)
    shared: list[bool] = []
    share = window.share_sides

    def counted() -> None:
        shared.append(True)
        share()

    window.share_sides = counted  # type: ignore[method-assign]
    window.tabs.bar.setCurrentIndex(1)
    assert window._share_waits and shared == []
    qtbot.waitUntil(lambda: not window._share_waits)
    qtbot.wait(50)
    assert shared == [True]


def test_closing_start_and_startpage_opens_it_again(qtbot: QtBot, tmp_path: Path) -> None:
    window = MainWindow(settings_at(tmp_path))  # the real dialogs' services
    qtbot.addWidget(window)
    window.show()
    before = shown_chrome(window)
    window.show_start_page()
    window.tabs.tabCloseRequested.emit(0)
    assert window.start_page is None and window.tabs.count() == 0
    assert window._stack.currentWidget() is window._welcome
    assert shown_chrome(window) == before
    window.runner.execute("STARTPAGE")
    assert window.start_page is not None and window.tabs.currentWidget() is window.start_page


def test_the_house_shows_while_start_is_closed_and_opens_it(qtbot: QtBot, tmp_path: Path) -> None:
    window = MainWindow(settings_at(tmp_path))
    qtbot.addWidget(window)
    window.show()
    window.start_up()
    house = window.start_page_button
    assert not house.isVisible(), "Start is there"
    window.tabs.tabCloseRequested.emit(0)
    assert window.start_page is None and window.tabs.count() == 0
    qtbot.waitUntil(house.isVisible)  # with no drawing too
    assert window.tabs_strip.isVisible()
    window.runner.execute("NEW")
    assert house.isVisible()
    assert (
        house.mapTo(window, house.rect().topRight()).x()
        <= window.tabs.bar.mapTo(window, window.tabs.bar.rect().topLeft()).x()
    )
    house.click()
    assert window.start_page is not None and window.tabs.indexOf(window.start_page) == 0
    assert window.tabs.currentWidget() is window.start_page
    assert window.full_window.active and window.runner.active is None, "STARTPAGE ended"
    qtbot.waitUntil(house.isHidden)
    window.tabs.bar.setCurrentIndex(1)
    window.runner.execute("LINE")
    assert window.runner.active == "LINE"
    window._start_page_action.trigger()
    assert window.full_window.active and window.runner.active is None, "LINE cancelled"

    window.tabs.tabCloseRequested.emit(0)
    assert window.tabs.count() == 1, "the drawing stays"
    qtbot.waitUntil(house.isVisible)
    window._start_page_action.trigger()
    assert window.start_page is not None, "File > Start Page"
    assert not window._start_page_action.icon().isNull()
    assert house.toolTip() == "Open the start page (STARTPAGE)"


def test_the_page_pins_and_removes_in_the_one_list(qtbot: QtBot, tmp_path: Path) -> None:
    settings = settings_at(tmp_path)
    a, b = drawing(tmp_path / "a.dxf"), drawing(tmp_path / "b.dxf")
    settings.setValue(RECENT_FILES_SETTING, [str(a), str(b)])
    window = make(qtbot, settings)
    window.show_start_page()
    page = window.start_page
    assert page is not None and page_names(page) == ["a.dxf", "b.dxf"]

    page.list.pin_requested.emit(b)
    assert page_names(page) == ["b.dxf", "a.dxf"], "pinned first"
    menu = [x.text() for x in window.recent_menu.actions() if not x.isSeparator()]
    assert menu[0] == "&1 b.dxf", "File > Open Recent shows the pinned first too"
    assert settings.value(RECENT_PINNED_SETTING) in ([str(b)], str(b))

    page.list.choose(1)
    QTest.keyClick(page.list, Qt.Key.Key_Delete)
    assert page_names(page) == ["b.dxf"], "Delete removes it from the list"
    page.search.setText("zzz")
    assert page.recent_stack.currentWidget() is page.empty
    page.search.clear()
    window.recent_menu.clear_list()
    assert page_names(page) == ["b.dxf"], "the pinned drawing stays"


def test_the_manuals_fold_into_the_left_column_on_small_screens(qtbot: QtBot) -> None:
    page = StartPage(_menu(qtbot), "dark")
    qtbot.addWidget(page)
    page.resize(WIDE + 200, 700)
    page.show()
    assert page.manuals.isVisible() and not page.folded_manuals.isVisible()
    page.resize(1366, 600)
    assert page.folded_manuals.isVisible() and not page.manuals.isVisible()
    assert page._left.width() == 250
    links = (*page.manuals.links, *page.folded_manuals.links)
    assert not any(link.isEnabled() for link in links), "until they exist (D4)"
    assert not page.help_button.isEnabled() and not page.news_button.isEnabled()


def _menu(qtbot: QtBot) -> RecentFilesMenu:
    menu = RecentFilesMenu(None)
    qtbot.addWidget(menu)
    return menu


def test_startup_shows_the_page_or_a_new_drawing(qtbot: QtBot, tmp_path: Path) -> None:
    settings = settings_at(tmp_path)
    window = make(qtbot, settings)
    window.start_up()
    assert window.start_page is not None and window.session.documents == []
    window.start_page.startup_box.setChecked(True)
    assert str(settings.value(STARTUP_SETTING)) == "1"
    later = make(qtbot, settings)
    later.start_up()
    assert later.start_page is None and len(later.session.documents) == 1


def test_the_workspace_arrangement_is_not_saved_while_start_is_in_front(
    qtbot: QtBot, tmp_path: Path
) -> None:
    window = make(qtbot, settings_at(tmp_path))
    saved: list[bool] = []
    window.workspaces.save_state = lambda: saved.append(window.full_window.active)  # type: ignore[method-assign]
    window.show_start_page()
    window._keep_arrangement()
    assert saved == []
    window.close()
    assert saved == [False], "quitting gives the arrangement back first"


def test_the_start_page_in_spanish(qtbot: QtBot, tmp_path: Path) -> None:
    window = make(qtbot, settings_at(tmp_path))
    window.show_start_page()
    window.change_language("es")
    set_language("es")
    page = window.start_page
    assert page is not None and window.tabs.tabText(0) == "Inicio"
    assert page.open_button.text() == "Abrir archivos…"
    assert page.startup_box.accessibleName() == "No mostrar la página de inicio al arrancar"


def test_close_on_the_last_drawing_with_start_open_ends_as_it_should(
    qtbot: QtBot, tmp_path: Path
) -> None:
    """Closing the last drawing shows Start, which stops the command
    running; that was CLOSE itself, mid-step: "generator already
    executing" in the terminal. CLOSE now ends as it always did."""
    window = make(qtbot, settings_at(tmp_path))
    window.show_start_page()
    window.runner.execute("NEW")
    wait(qtbot, window)
    events: list[Event] = []
    window.session.bus.subscribe(Event, events.append)
    window.runner.execute("CLOSE")
    wait(qtbot, window)
    assert window.tabs.count() == 1 and window.tabs.currentWidget() is window.start_page
    assert [e for e in events if isinstance(e, CommandFinished)] == [CommandFinished("CLOSE")]
    assert not [e for e in events if isinstance(e, CommandCancelled)], "not cancelled"
