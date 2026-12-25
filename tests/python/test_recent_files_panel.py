"""Recent Files in the quick access toolbar (ADR 0065, delivery 1): the
button after Open, and its list of the recent drawings, the one of File >
Open Recent and the start page."""

import os
import time
from collections.abc import Iterator
from pathlib import Path, PureWindowsPath

import pytest
from PySide6.QtCore import QDateTime, QLocale, QPoint, QSettings, Qt, QTime
from PySide6.QtGui import QColor, QGuiApplication
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QToolButton
from pytestqt.qtbot import QtBot
from test_dwg_preview import LaterWorker, dwg, picture
from ui_fakes import QuietUi

from arqstudiocad.dwg_preview import PNG
from arqstudiocad.i18n import set_language
from arqstudiocad.ui.interface_settings_dialog import ToolbarsPage
from arqstudiocad.ui.main_window import MainWindow
from arqstudiocad.ui.previews import Previews
from arqstudiocad.ui.qt_services import QtUiServices
from arqstudiocad.ui.recent_files_panel import (
    BY_NAME,
    BY_TYPE,
    PICTURES_AFTER,
    ROW_HEIGHT,
    SORT_SETTING,
    THUMBNAIL,
    RecentFilesPanel,
    RecentFilesPopup,
    RecentRow,
    folder_text,
    in_order,
    matches,
    when_text,
)
from arqstudiocad.ui.recent_menu import (
    RECENT_FILES_SETTING,
    RECENT_PINNED_SETTING,
    RecentFilesMenu,
)
from arqstudiocad.ui.theme import apply_theme
from arqstudiocad.workspaces import QUICK_ACCESS_TOOLBAR, RECENT_FILES_BUTTON, builtin_workspaces


@pytest.fixture(autouse=True)
def _dark_again(qapp: QApplication) -> Iterator[None]:
    """The application's theme back as it was after a test."""
    yield
    apply_theme(qapp, "dark")


def settings_at(tmp_path: Path) -> QSettings:
    return QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)


def drawings(tmp_path: Path, *names: str) -> list[Path]:
    """Files named ``names`` in ``tmp_path/projects``, the first the newest."""
    folder = tmp_path / "projects"
    folder.mkdir(exist_ok=True)
    paths = []
    for age, name in enumerate(names):
        path = folder / name
        path.write_text("0\nEOF\n", encoding="ascii")
        stamp = 1_700_000_000 - age * 86_400
        os.utime(path, (stamp, stamp))
        paths.append(path)
    return paths


def make(
    qtbot: QtBot, tmp_path: Path, recent: list[Path], pinned: tuple[Path, ...] = ()
) -> MainWindow:
    settings = settings_at(tmp_path)
    settings.setValue(RECENT_FILES_SETTING, [str(p) for p in recent])
    settings.setValue(RECENT_PINNED_SETTING, [str(p) for p in pinned])
    window = MainWindow(settings, ui=QuietUi())
    qtbot.addWidget(window)
    window.show()
    qtbot.waitExposed(window)
    return window


def panel_of(window: MainWindow) -> RecentFilesPanel:
    """The list's panel, filled as when the list opens."""
    panel = window.recent_popup.panel
    panel.opened()
    return panel


def headings(panel: RecentFilesPanel) -> list[str]:
    items = (panel.rows.item(i) for i in range(panel.rows.count()))
    return [item.text() for item in items if item is not None and item.text()]


# Pieces


def test_dates_say_today_and_yesterday() -> None:
    locale = QLocale(QLocale.Language.English, QLocale.Country.UnitedStates)
    now = QDateTime.fromSecsSinceEpoch(1_700_000_000)
    morning = QDateTime(now.date(), QTime(9, 15))
    time = locale.toString(QTime(9, 15), QLocale.FormatType.ShortFormat)
    assert when_text(morning.toSecsSinceEpoch(), now, locale) == f"today {time}"
    assert when_text(now.addDays(-1).toSecsSinceEpoch(), now, locale) == "yesterday"
    older = now.addDays(-30)
    assert when_text(older.toSecsSinceEpoch(), now, locale) == locale.toString(
        older.date(), QLocale.FormatType.ShortFormat
    )


def test_order_search_and_folder() -> None:
    a, b, c = Path("/p/zeta.dxf"), Path("/q/alpha.dwg"), Path("/p/beta.dwg")
    assert in_order([a, b, c], "use") == [a, b, c], "the list's own"
    assert in_order([a, b, c], BY_NAME) == [b, c, a]
    assert in_order([a, b, c], BY_TYPE) == [b, c, a], "DWG before DXF, then by name"
    assert matches(b, "ALP") and not matches(a, "alp")
    assert matches(b, "/q") and matches(b, "\\q"), "either separator, on any system"
    assert not matches(a, "/q")
    assert matches(a, "  "), "nothing typed: everything"
    assert folder_text(Path("/p/zeta.dxf")) == str(Path("/p")) + os.sep
    assert folder_text(PureWindowsPath(r"D:\Obra\a.dwg")) == "D:\\Obra\\"
    assert matches(PureWindowsPath(r"D:\Obra\a.dwg"), "d:/obra"), "a Windows folder, typed with /"


# The button


def test_the_button_is_after_open_and_opens_the_list(qtbot: QtBot, tmp_path: Path) -> None:
    window = make(qtbot, tmp_path, drawings(tmp_path, "a.dwg"))
    quick = window.quick_access
    names = [a.objectName() for a in quick.actions() if not a.isSeparator()]
    assert names[:3] == ["action_new", "action_open", "action_recent_files_button"]
    button = quick.widgetForAction(window.recent_button)
    assert isinstance(button, QToolButton)
    assert button.popupMode() == QToolButton.ToolButtonPopupMode.InstantPopup, "▾: a list only"
    assert button.toolTip() == "Recent Files" and not button.icon().isNull()
    assert window.recent_button.menu() is window.recent_popup


def test_the_texts_follow_the_language(qtbot: QtBot, tmp_path: Path) -> None:
    window = make(qtbot, tmp_path, drawings(tmp_path, "a.dwg"))
    try:
        window.change_language("es")
        panel = panel_of(window)
        assert window.recent_button.text() == "Archivos recientes"
        assert panel.title.text() == "Archivos recientes"
        assert panel.clear_button.text() == "&Vaciar la lista"
        assert headings(panel) == ["RECIENTES"]
    finally:
        window.change_language("en")
        set_language("en")


# The list


def test_pinned_first_then_recent_numbered(qtbot: QtBot, tmp_path: Path) -> None:
    a, b, c = drawings(tmp_path, "a.dwg", "b.dwg", "c.dxf")
    window = make(qtbot, tmp_path, [a, b, c], pinned=(c,))
    panel = panel_of(window)
    assert panel.shown_paths == [c, a, b], "the pinned first"
    texts = [panel.rows.item(i).text() for i in range(panel.rows.count())]
    assert texts[0] == "PINNED" and texts[2] == "RECENT", "a heading over each part"
    heading = panel.rows.item(0)
    assert heading.flags() == Qt.ItemFlag.NoItemFlags, "not a row to choose"
    numbers = [panel.row_widget(p).number.text() for p in (c, a, b)]  # type: ignore[union-attr]
    assert numbers == ["1", "2", "3"]
    row = panel.row_widget(a)
    assert row is not None and row.name.text() == "a.dwg"
    assert row.folder.text() == folder_text(a) and row.date.text() != "not found"
    assert panel.count.text() == "3 recent files, 1 pinned."


def test_a_pin_is_the_one_list_s(qtbot: QtBot, tmp_path: Path) -> None:
    a, b = drawings(tmp_path, "a.dwg", "b.dwg")
    window = make(qtbot, tmp_path, [a, b])
    panel = panel_of(window)
    row = panel.row_widget(b)
    assert row is not None and row.pin.toolTip() == "Pin b.dwg to the list"
    row.pin.click()
    assert window.recent_menu.recent.is_pinned(b), "File > Open Recent's list"
    assert panel.shown_paths == [b, a]
    assert window.recent_menu.actions()[0].text().endswith("b.dwg"), "the menu follows"
    again = panel.row_widget(b)
    assert again is not None and again.pin.toolTip() == "Unpin b.dwg from the list"
    window.recent_menu.remove(a)
    assert panel.shown_paths == [b], "a removal elsewhere shows here"


def test_search_filters_by_name_and_folder(qtbot: QtBot, tmp_path: Path) -> None:
    a, b = drawings(tmp_path, "house.dwg", "shed.dwg")
    window = make(qtbot, tmp_path, [a, b])
    panel = panel_of(window)
    panel.search.setText("SHED")
    assert panel.shown_paths == [b]
    panel.search.setText("projects")
    assert panel.shown_paths == [a, b], "the folder too"
    panel.search.setText("nothing")
    assert panel.shown_paths == [] and panel.empty.isVisibleTo(panel)
    assert panel.empty.text() == "No recent file matches. Try another part of the name."


def test_an_empty_list_says_what_will_show(qtbot: QtBot, tmp_path: Path) -> None:
    window = make(qtbot, tmp_path, [])
    panel = panel_of(window)
    assert panel.shown_paths == [] and not panel.rows.isVisibleTo(panel)
    assert panel.empty.text() == "The drawings you open or save will show here."
    assert not panel.clear_button.isEnabled() and panel.count.text() == ""


def test_the_order_is_kept(qtbot: QtBot, tmp_path: Path) -> None:
    a, b, c = drawings(tmp_path, "zeta.dxf", "alpha.dwg", "beta.dwg")
    window = make(qtbot, tmp_path, [a, b, c])
    panel = panel_of(window)
    assert panel.shown_paths == [a, b, c], "by last use, as it comes"
    panel.sort.setCurrentIndex(panel.sort.findData(BY_NAME))
    assert panel.shown_paths == [b, c, a]
    settings = window._settings
    assert settings is not None and settings.value(SORT_SETTING) == BY_NAME
    settings.sync()
    again = MainWindow(settings_at(tmp_path), ui=QuietUi())
    qtbot.addWidget(again)
    assert panel_of(again).shown_paths == [b, c, a], "kept"


# Opening


def test_a_click_enter_or_number_opens_and_closes(qtbot: QtBot, tmp_path: Path) -> None:
    a, b, c = drawings(tmp_path, "a.dwg", "b.dwg", "c.dwg")
    window = make(qtbot, tmp_path, [a, b, c])
    panel = panel_of(window)
    opened: list[Path] = []
    done: list[bool] = []
    panel.open_requested.connect(opened.append)
    panel.done.connect(lambda: done.append(True))
    panel.focus_rows()
    QTest.keyClick(panel.rows, Qt.Key.Key_Down)
    QTest.keyClick(panel.rows, Qt.Key.Key_Return)
    assert opened == [b] and done == [True], "Enter on the second row"
    QTest.keyClick(panel.rows, Qt.Key.Key_1)
    QTest.keyClick(panel.rows, Qt.Key.Key_3)
    assert opened == [b, a, c], "its number"
    QTest.keyClick(panel.rows, Qt.Key.Key_9)
    assert opened == [b, a, c], "no ninth row"
    first = panel.rows.item(1)
    assert first is not None
    panel.rows.itemClicked.emit(first)
    assert opened == [b, a, c, a], "a click"


def test_the_window_opens_the_drawing_chosen(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (a,) = drawings(tmp_path, "a.dwg")
    window = make(qtbot, tmp_path, [a])
    asked: list[Path] = []
    monkeypatch.setattr(window, "_open_recent", asked.append)
    window.recent_popup.panel.open_requested.disconnect()
    window.recent_popup.panel.open_requested.connect(window._open_recent)
    panel_of(window).open_path(a)
    assert asked == [a]


def test_open_and_browse_run_open(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (a,) = drawings(tmp_path, "a.dwg")
    window = make(qtbot, tmp_path, [a])
    ran: list[str] = []
    monkeypatch.setattr(window.runner, "execute", ran.append)
    panel = panel_of(window)
    panel.open_button.click()
    assert ran == ["OPEN"], "Open…: the dialog of always"
    services = QtUiServices(window)
    window.ui = services
    gone = tmp_path / "projects" / "moved" / "deeper" / "gone.dwg"
    window._browse_for(gone)
    assert ran == ["OPEN", "OPEN"]
    assert services.last_folder == str(tmp_path / "projects"), "the nearest folder still there"


# A drawing not found


def test_a_drawing_not_found_is_struck_through_and_asks(qtbot: QtBot, tmp_path: Path) -> None:
    (a,) = drawings(tmp_path, "a.dwg")
    gone = tmp_path / "projects" / "gone.dwg"
    window = make(qtbot, tmp_path, [a, gone])
    panel = panel_of(window)
    row = panel.row_widget(gone)
    assert row is not None and row.name.font().strikeOut() and row.date.text() == "not found"
    found = panel.row_widget(a)
    assert found is not None and not found.name.font().strikeOut()
    opened: list[Path] = []
    panel.open_requested.connect(opened.append)
    panel.open_path(gone)
    assert opened == [] and panel.notice.isVisibleTo(panel)
    assert "gone.dwg" in panel.notice_text.text() and str(gone.parent) in panel.notice_text.text()
    panel.keep_button.click()
    assert not panel.notice.isVisibleTo(panel) and gone in panel.shown_paths, "kept"
    browsed: list[Path] = []
    panel.browse_requested.connect(browsed.append)
    panel.open_path(gone)
    panel.browse_button.click()
    assert browsed == [gone] and not panel.notice.isVisibleTo(panel)
    panel.open_path(gone)
    panel.remove_button.click()
    assert panel.shown_paths == [a] and not panel.notice.isVisibleTo(panel)
    assert gone not in window.recent_menu.recent.paths, "the one list's"


# Clearing, the ⋯ menu, Delete


def test_clear_asks_first_and_keeps_the_pinned(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    a, b = drawings(tmp_path, "a.dwg", "b.dwg")
    window = make(qtbot, tmp_path, [a, b], pinned=(b,))
    panel = panel_of(window)
    asked: list[str] = []
    answer = [False]

    def confirm(text: str) -> bool:
        asked.append(text)
        return answer[0]

    monkeypatch.setattr(panel, "confirm", confirm)
    panel.clear_button.click()
    assert len(asked) == 1 and panel.shown_paths == [b, a], "No: nothing changes"
    answer[0] = True
    panel.clear_button.click()
    assert panel.shown_paths == [b], "the pinned stay"
    assert not panel.clear_button.isEnabled(), "nothing left to clear"


def test_the_row_menu(qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    a, b = drawings(tmp_path, "a.dwg", "b.dwg")
    window = make(qtbot, tmp_path, [a, b])
    panel = panel_of(window)
    menu = panel.row_menu(a)
    texts = [x.text() for x in menu.actions() if not x.isSeparator()]
    assert texts == [
        "&Open",
        "Pin to the list",
        "&Copy Path",
        "Open Containing &Folder",
        "&Remove from List",
    ]
    assert menu.defaultAction() is menu.actions()[0]
    folders: list[Path] = []
    monkeypatch.setattr(panel, "open_folder", folders.append)
    by_text = {x.text(): x for x in menu.actions()}
    by_text["&Copy Path"].trigger()
    clipboard = QGuiApplication.clipboard()
    assert clipboard is not None and clipboard.text() == str(a)
    by_text["Open Containing &Folder"].trigger()
    assert folders == [a]
    by_text["Pin to the list"].trigger()
    assert window.recent_menu.recent.is_pinned(a)
    by_text["&Remove from List"].trigger()
    assert panel.shown_paths == [b]


def test_delete_removes_the_chosen_row(qtbot: QtBot, tmp_path: Path) -> None:
    a, b = drawings(tmp_path, "a.dwg", "b.dwg")
    window = make(qtbot, tmp_path, [a, b])
    panel = panel_of(window)
    panel.focus_rows()
    QTest.keyClick(panel.rows, Qt.Key.Key_Delete)
    assert panel.shown_paths == [b]
    current = panel.rows.currentItem()
    assert current is not None and current.data(Qt.ItemDataRole.UserRole) == b, "the next chosen"


def test_a_window_closed_as_the_list_opens_asks_for_no_pictures(
    qtbot: QtBot, tmp_path: Path
) -> None:
    # The pictures are asked for a moment after the list opens; by then the
    # window may have closed and ended its threads.
    window = make(qtbot, tmp_path, drawings(tmp_path, "a.dwg"))
    panel = panel_of(window)
    panel.focus_rows()
    with qtbot.captureExceptions() as raised:
        window.close()
        qtbot.wait(PICTURES_AFTER * 3)
    assert raised == []


# Interface Settings


def test_the_toolbars_page_offers_it_for_the_quick_access_toolbar_only(
    qtbot: QtBot, tmp_path: Path
) -> None:
    window = make(qtbot, tmp_path, [])
    discipline = builtin_workspaces().get("cad")
    assert discipline is not None
    page = ToolbarsPage(discipline, {}, window.toolbar_actions)
    qtbot.addWidget(page)
    groups = dict(page.shown_commands())
    assert groups["Quick Access Toolbar"] == [RECENT_FILES_BUTTON], "a group of its own, first"
    assert page.shown_commands()[0][0] == "Quick Access Toolbar"
    page.choose_bar(QUICK_ACCESS_TOOLBAR)
    page.bar_list.setCurrentRow(page.toolbars()[QUICK_ACCESS_TOOLBAR].index(RECENT_FILES_BUTTON))
    page.remove()
    assert RECENT_FILES_BUTTON not in page.toolbars()[QUICK_ACCESS_TOOLBAR]
    page.choose_command(RECENT_FILES_BUTTON)
    page.add()
    assert RECENT_FILES_BUTTON in page.toolbars()[QUICK_ACCESS_TOOLBAR], "back"
    classic = next(bar for bar in page.toolbars() if bar != QUICK_ACCESS_TOOLBAR)
    page.choose_bar(classic)
    before = page.toolbars()[classic]
    page.choose_command(RECENT_FILES_BUTTON)
    page.add()
    assert page.toolbars()[classic] == before, "not on a Classic toolbar"
    assert page.note.text() == "Recent Files goes on the quick access toolbar only."


def test_a_quick_access_toolbar_without_it_stays_so(qtbot: QtBot, tmp_path: Path) -> None:
    """A user who removed it keeps theirs; the default has it."""
    window = make(qtbot, tmp_path, [])
    discipline = window.workspaces.discipline
    assert discipline is not None
    window.workspaces.set_toolbar_items(discipline.name, QUICK_ACCESS_TOOLBAR, ("SAVE",))
    assert window.quick_access.items == ("SAVE",)
    assert window.quick_access.widgetForAction(window.recent_button) is None
    window.workspaces.set_toolbar_items(discipline.name, QUICK_ACCESS_TOOLBAR, None)
    assert window.quick_access.widgetForAction(window.recent_button) is not None


# Closed, the list builds no rows: it fills as it opens


def test_a_closed_list_builds_no_rows(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    filled: list[int] = []
    fill = RecentFilesPanel._fill

    def counted(panel: RecentFilesPanel) -> None:
        filled.append(1)
        fill(panel)

    monkeypatch.setattr(RecentFilesPanel, "_fill", counted)
    paths = drawings(tmp_path, *(f"{i}.dwg" for i in range(10)))
    window = make(qtbot, tmp_path, paths)
    panel = window.recent_popup.panel
    window.retranslate()
    window._set_theme("light" if window.theme == "dark" else "dark")
    window.recent_menu.pin(paths[3], True)
    assert filled == [] and panel.rows.count() == 0
    open_list(qtbot, window)
    assert len(filled) == 1
    assert panel.shown_paths == [paths[3], *(p for p in paths if p != paths[3])]
    window.recent_popup.close()
    window.recent_menu.pin(paths[3], False)
    window.retranslate()
    assert len(filled) == 1, "nor once it has closed again"


def test_what_changed_while_closed_shows_as_it_opens(qtbot: QtBot, tmp_path: Path) -> None:
    a, b, c = drawings(tmp_path, "a.dwg", "b.dwg", "c.dwg")
    window = make(qtbot, tmp_path, [a, b, c])
    panel = open_list(qtbot, window)
    popup = window.recent_popup
    tall = popup.height()
    row = panel.row_widget(a)
    assert row is not None and row.date.text() == when_text(a.stat().st_mtime)
    popup.close()

    window.recent_menu.remove(b)
    window.recent_menu.pin(c, True)
    dark = window.theme == "dark"
    window._set_theme("light" if dark else "dark")
    set_language("es")
    try:
        window.retranslate()
        open_list(qtbot, window)
        assert panel.shown_paths == [c, a]
        headings = [panel.rows.item(i).text() for i in range(panel.rows.count())]
        assert [h for h in headings if h] == ["FIJADOS", "RECIENTES"]
        row = panel.row_widget(c)
        assert row is not None and row.pin.toolTip().startswith("Soltar")
        # The new theme's icons, not those of the theme it was last open in;
        # the row chosen then is the chosen one still.
        chosen = panel.row_widget(a)
        assert chosen is not None
        assert chosen.pin.icon().cacheKey() == panel.pins[2].cacheKey()
        assert popup.height() >= panel.height() and popup.height() < tall + ROW_HEIGHT
        opened: list[Path] = []
        panel.open_requested.disconnect()
        panel.open_requested.connect(opened.append)
        QTest.keyClick(panel.rows, Qt.Key.Key_2)
        assert opened == [a], "the numbers are the new rows'"
    finally:
        set_language("en")
        popup.close()


@pytest.mark.parametrize("before", [1, 6])
def test_the_popup_has_the_size_of_the_rows_it_opens_with(
    qtbot: QtBot, tmp_path: Path, before: int
) -> None:
    paths = drawings(tmp_path, *(f"{i}.dwg" for i in range(6)))
    window = make(qtbot, tmp_path, paths[:before])
    panel = open_list(qtbot, window)
    popup = window.recent_popup
    around = popup.height() - panel.height()
    assert panel.rows.height() >= before * ROW_HEIGHT and around >= 0
    popup.close()
    if before == 1:
        for path in paths[1:]:
            window.recent_menu.add(path)
    else:
        for path in paths[1:]:
            window.recent_menu.remove(path)
    open_list(qtbot, window)
    now = len(panel.shown_paths)
    assert now == (6 if before == 1 else 1)
    assert panel.rows.height() >= now * ROW_HEIGHT
    assert popup.height() - panel.height() == around, "neither cut nor with a gap"
    popup.close()


# The thumbnails, the larger preview and the last use (delivery 2)


def open_list(qtbot: QtBot, window: MainWindow) -> RecentFilesPanel:
    window.recent_popup.popup(window.mapToGlobal(QPoint(20, 20)))
    qtbot.waitUntil(window.recent_popup.isVisible)
    panel = window.recent_popup.panel
    qtbot.waitUntil(lambda: panel.peek is not None and panel.peek.isVisible())
    return panel


def with_previews(
    qtbot: QtBot, tmp_path: Path, names: tuple[str, ...]
) -> tuple[RecentFilesPopup, list[Path], LaterWorker]:
    """The list alone, its drawings' pictures read when the test asks."""
    folder = tmp_path / "projects"
    folder.mkdir()
    paths = [dwg(folder / name, (PNG, picture("PNG", 240, 132))) for name in names]
    menu = RecentFilesMenu(None)
    qtbot.addWidget(menu)
    for path in reversed(paths):
        menu.add(path)
    worker = LaterWorker()
    popup = RecentFilesPopup(menu, None, None, Previews(worker))
    qtbot.addWidget(popup)
    return popup, paths, worker


def test_the_pictures_are_asked_for_when_the_list_opens(qtbot: QtBot, tmp_path: Path) -> None:
    popup, (a, b), worker = with_previews(qtbot, tmp_path, ("a.dwg", "b.dwg"))
    assert worker.waiting == [], "nothing read before it opens"
    popup.popup(QPoint(20, 20))
    panel = popup.panel
    qtbot.waitUntil(lambda: panel.peek is not None and panel.peek.isVisible())
    qtbot.waitUntil(lambda: len(worker.waiting) == 2)
    row = panel.row_widget(b)
    assert row is not None and row.picture.picture is None
    peek = panel.peek
    assert peek is not None and peek.path == a and peek.no_picture.isVisible()
    worker.work()
    assert row.picture.picture is not None
    assert peek.picture.picture is not None and not peek.no_picture.isVisible()
    assert peek.grab().toImage().pixelColor(100, 60) == QColor("#204060")
    popup.close()
    assert not peek.isVisible(), "it goes with the list"
    popup.popup(QPoint(20, 20))
    again = panel.row_widget(b)
    assert again is not None and again.picture.picture is not None, "kept: there at once"
    popup.close()


def test_the_preview_follows_the_pointer_and_the_keyboard(qtbot: QtBot, tmp_path: Path) -> None:
    a, b = drawings(tmp_path, "a.dwg", "b.dxf")
    window = make(qtbot, tmp_path, [a, b])
    panel = open_list(qtbot, window)
    peek = panel.peek
    assert peek is not None and peek.path == a, "the chosen row, as the list opens"
    QTest.keyClick(panel.rows, Qt.Key.Key_Down)
    assert peek.path == b
    assert peek.whole_path.accessibleName() == str(b)
    assert peek.about.text().startswith("Modified ") and peek.about.text().endswith("· DXF")
    row = panel.row_widget(a)
    assert row is not None
    row.entered.emit()
    assert peek.path == a
    panel.search.setText("b")
    assert not peek.isVisible(), "not while searching"
    window.recent_popup.close()


def test_a_notice_takes_the_previews_place(qtbot: QtBot, tmp_path: Path) -> None:
    gone = tmp_path / "gone.dwg"
    window = make(qtbot, tmp_path, [gone])
    panel = open_list(qtbot, window)
    assert panel.peek is not None and panel.peek.about.text() == "Not found in its folder."
    panel.open_path(gone)
    assert not panel.peek.isVisible()
    panel.show_peek(gone)
    assert not panel.peek.isVisible()
    window.recent_popup.close()


def test_a_long_name_leaves_the_pin_in_sight(qtbot: QtBot, tmp_path: Path) -> None:
    (a,) = drawings(tmp_path, "a_very_long_name_" * 8 + ".dwg")
    window = make(qtbot, tmp_path, [a])
    panel = open_list(qtbot, window)
    row = panel.row_widget(a)
    assert isinstance(row, RecentRow)
    assert row.height() == ROW_HEIGHT and row.picture.size() == THUMBNAIL
    assert row.width() <= panel.rows.viewport().width()
    assert row.more.geometry().right() <= row.width()
    window.recent_popup.close()


def test_the_last_use_is_kept_and_an_old_list_shows_the_files_date(
    qtbot: QtBot, tmp_path: Path
) -> None:
    a, b = drawings(tmp_path, "a.dwg", "b.dwg")
    window = make(qtbot, tmp_path, [a, b])
    panel = panel_of(window)
    window.recent_menu.add(b)
    used, old = panel.row_widget(b), panel.row_widget(a)
    assert used is not None and used.date.text().startswith("today ")
    assert old is not None and old.date.text() == when_text(a.stat().st_mtime)
    settings = settings_at(tmp_path)
    settings.sync()
    again = RecentFilesMenu(settings)
    qtbot.addWidget(again)
    assert again.recent.last_used(b) == pytest.approx(time.time(), abs=60)
    assert again.recent.last_used(a) is None


def test_choosing_a_drawing_already_open_moves_it_first(qtbot: QtBot, tmp_path: Path) -> None:
    window = make(qtbot, tmp_path, [])
    paths = [tmp_path / "a.dxf", tmp_path / "b.dxf"]
    for path in paths:
        document = window.session.new_document()
        window.session.save(document, path)
    assert window.recent_menu.recent.paths == [paths[1], paths[0]]
    window._open_recent(paths[0])
    assert window.session.active is not None and window.session.active.path == paths[0]
    assert window.recent_menu.recent.paths == paths
