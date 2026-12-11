"""Drafting Settings (DSETTINGS, milestone 02.16): its Object Snap tab, the
commands and menu items that open it, and the running snaps kept in the
user's settings, as AutoCAD keeps OSMODE, not in the drawing."""

from pathlib import Path

import pytest
from PySide6.QtCore import QSettings
from pytestqt.qtbot import QtBot
from ui_fakes import QuietUi

from arqstudiocad.drafting import Drafting, snaps_from_text, snaps_text
from arqstudiocad.events import EventBus
from arqstudiocad.i18n import set_language, tr
from arqstudiocad.points import DEFAULT_SNAPS, SNAP_KEYS
from arqstudiocad.ui import main_window as main_window_module
from arqstudiocad.ui.drafting_settings_dialog import OBJECT_SNAP_TAB, DraftingSettingsDialog
from arqstudiocad.ui.main_window import OSNAP_SETTING, SNAPS_SETTING, MainWindow

# How the settings keep the running snaps, no Qt


def test_the_snaps_are_kept_as_their_keys_in_autocads_order() -> None:
    assert snaps_text(frozenset({"NEA", "END", "INT"})) == "END,INT,NEA"
    assert snaps_text(()) == ""


def test_kept_snaps_are_read_back_and_unknown_ones_left_out() -> None:
    assert snaps_from_text("END,INT,NEA") == frozenset({"END", "INT", "NEA"})
    assert snaps_from_text(" end , XYZ,MID") == frozenset({"END", "MID"}), "a later version's XYZ"
    assert snaps_from_text("EXT,PAR") == frozenset({"EXT", "PAR"})
    assert snaps_from_text("") == frozenset(), "none chosen is a choice"
    assert snaps_from_text(None) is None, "nothing kept"
    assert snaps_from_text(["END"]) is None


# The window


@pytest.fixture
def drafting() -> Drafting:
    return Drafting(EventBus())


def test_the_tab_shows_the_running_snaps(qtbot: QtBot, drafting: Drafting) -> None:
    drafting.set_osnap(False)
    dialog = DraftingSettingsDialog(drafting)
    qtbot.addWidget(dialog)
    assert dialog.tabs.tabText(2) == "Object Snap"
    assert dialog.tabs.currentIndex() == 2, "DSETTINGS opens at it"
    assert not dialog.osnap_box.isChecked()
    assert list(dialog.snap_boxes) == list(SNAP_KEYS)
    assert dialog.chosen() == DEFAULT_SNAPS
    assert not dialog.snap_boxes["NOD"].icon().isNull(), "each shows its marker"


def test_ok_gives_the_choice_to_the_session(qtbot: QtBot, drafting: Drafting) -> None:
    dialog = DraftingSettingsDialog(drafting)
    qtbot.addWidget(dialog)
    dialog.snap_boxes["END"].setChecked(False)
    dialog.snap_boxes["NOD"].setChecked(True)
    dialog.osnap_box.setChecked(False)
    dialog.accept()
    assert drafting.snaps == ("MID", "CEN", "NOD", "INT")
    assert not drafting.osnap


def test_cancel_leaves_them_as_they_were(qtbot: QtBot, drafting: Drafting) -> None:
    dialog = DraftingSettingsDialog(drafting)
    qtbot.addWidget(dialog)
    dialog.clear_all.click()
    dialog.osnap_box.setChecked(False)
    dialog.reject()
    assert set(drafting.snaps) == DEFAULT_SNAPS and drafting.osnap


def test_select_all_and_clear_all(qtbot: QtBot, drafting: Drafting) -> None:
    dialog = DraftingSettingsDialog(drafting)
    qtbot.addWidget(dialog)
    dialog.select_all.click()
    assert dialog.chosen() == frozenset(SNAP_KEYS)
    dialog.clear_all.click()
    dialog.accept()
    assert drafting.snaps == ()


def test_the_window_in_spanish(qtbot: QtBot, drafting: Drafting) -> None:
    try:
        set_language("es")
        dialog = DraftingSettingsDialog(drafting)
        qtbot.addWidget(dialog)
        assert dialog.windowTitle() == "Parámetros de dibujo"
        assert dialog.tabs.tabText(2) == "Referencia a objetos"
        assert dialog.osnap_box.text() == "Referencia a objetos activada (F3)"
    finally:
        set_language("en")


# Opening it


@pytest.fixture
def window(qtbot: QtBot) -> MainWindow:
    w = MainWindow(ui=QuietUi())
    qtbot.addWidget(w)
    return w


@pytest.mark.parametrize("typed", ["DSETTINGS", "ds", "SE", "OS", "osnap"])
def test_dsettings_and_its_aliases_open_it(window: MainWindow, typed: str) -> None:
    window.runner.execute(typed)
    assert isinstance(window.ui, QuietUi) and window.ui.drafting_settings_shown == 1
    assert window.runner.active is None


def test_the_tools_menu_offers_it(window: MainWindow) -> None:
    action = window.command_actions["DSETTINGS"]
    assert action in window._tools_menu.actions()
    assert action.text() == tr("&Drafting Settings…")


@pytest.fixture
def opened(monkeypatch: pytest.MonkeyPatch) -> list[tuple[Drafting, str]]:
    """The windows opened, by the drafting they were given and the tab."""
    shown: list[tuple[Drafting, str]] = []

    def ask(
        _parent: object, drafting: Drafting, tab: str = OBJECT_SNAP_TAB, _grid_snap: object = None
    ) -> bool:
        shown.append((drafting, tab))
        return True

    monkeypatch.setattr(main_window_module, "ask_drafting_settings", ask)
    return shown


def test_the_osnap_buttons_menu_ends_with_its_settings(
    window: MainWindow, opened: list[tuple[Drafting, str]]
) -> None:
    bar = window.drafting_bar
    assert bar.snaps_menu.actions()[-1] is bar.settings_action
    bar.settings_action.trigger()
    assert opened == [(window.session.drafting, OBJECT_SNAP_TAB)]


def test_the_snap_menus_item_opens_it_without_ending_the_command(
    qtbot: QtBot, window: MainWindow, opened: list[tuple[Drafting, str]]
) -> None:
    window.show()
    qtbot.waitExposed(window)
    window.session.new_document()
    window.runner.execute("LINE")
    document = window.session.active
    assert document is not None
    window._on_snap_menu_requested(
        window.viewport_for(document),  # type: ignore[arg-type]
        document,
        window.rect().center(),
    )
    menu = window.context_menu
    assert menu is not None
    item = menu.actions()[-1]
    assert item.objectName() == "DSETTINGS"
    item.trigger()
    menu.close()
    assert opened == [(window.session.drafting, OBJECT_SNAP_TAB)]
    assert window.runner.active == "LINE", "as AutoCAD's transparent 'DSETTINGS"


# Kept in the user's settings


def settings_at(tmp_path: Path) -> QSettings:
    return QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)


def test_the_running_snaps_are_kept_for_the_next_session(qtbot: QtBot, tmp_path: Path) -> None:
    first = MainWindow(ui=QuietUi(), settings=settings_at(tmp_path))
    qtbot.addWidget(first)
    first.session.drafting.set_snaps(frozenset({"NOD", "PER"}))
    first.drafting_bar.osnap_action.trigger()  # F3: off
    first.close()
    second = MainWindow(ui=QuietUi(), settings=settings_at(tmp_path))
    qtbot.addWidget(second)
    assert second.session.drafting.snaps == ("NOD", "PER")
    assert not second.session.drafting.osnap
    assert not second.drafting_bar.osnap_action.isChecked()
    assert second.drafting_bar.snap_actions["NOD"].isChecked()


def test_none_chosen_is_kept_too(qtbot: QtBot, tmp_path: Path) -> None:
    first = MainWindow(ui=QuietUi(), settings=settings_at(tmp_path))
    qtbot.addWidget(first)
    first.session.drafting.set_snaps(frozenset())
    second = MainWindow(ui=QuietUi(), settings=settings_at(tmp_path))
    qtbot.addWidget(second)
    assert second.session.drafting.snaps == ()


def test_with_nothing_kept_the_defaults_stay(qtbot: QtBot, tmp_path: Path) -> None:
    window = MainWindow(ui=QuietUi(), settings=settings_at(tmp_path))
    qtbot.addWidget(window)
    assert set(window.session.drafting.snaps) == DEFAULT_SNAPS
    assert window.session.drafting.osnap


def test_a_later_versions_snaps_still_open(qtbot: QtBot, tmp_path: Path) -> None:
    settings = settings_at(tmp_path)
    settings.setValue(OSNAP_SETTING, True)
    settings.setValue(SNAPS_SETTING, "END,XYZ,QQQ")
    window = MainWindow(ui=QuietUi(), settings=settings)
    qtbot.addWidget(window)
    assert window.session.drafting.snaps == ("END",)
