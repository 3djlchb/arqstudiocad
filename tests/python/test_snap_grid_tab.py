"""Drafting Settings' Snap and Grid tab (milestone 02.18): what it shows,
what applies when, what OK gives the drawing and the user's settings, and
the status bar menus that open it."""

import pytest
from pytestqt.qtbot import QtBot
from ui_fakes import QuietUi

from arqstudiocad.core import CadGridSnap
from arqstudiocad.drafting import Drafting
from arqstudiocad.events import EventBus
from arqstudiocad.i18n import set_language, tr
from arqstudiocad.ui import main_window as main_window_module
from arqstudiocad.ui.drafting_settings_dialog import (
    OBJECT_SNAP_TAB,
    SNAP_GRID_TAB,
    DraftingSettingsDialog,
)
from arqstudiocad.ui.main_window import MainWindow
from arqstudiocad.ui.snap_grid_tab import SnapGridTab

#: A drawing's snap and grid, none of them the defaults.
SETTINGS = CadGridSnap().replace(
    snap=True,
    grid=False,
    snap_spacing=(2.5, 4.0),
    grid_spacing=(10.0, 20.0),
    grid_major=7,
    adaptive=False,
    subdivide=False,
    beyond_limits=False,
    follow_ucs=True,
)


@pytest.fixture
def drafting() -> Drafting:
    return Drafting(EventBus())


def tab(qtbot: QtBot, settings: CadGridSnap | None = SETTINGS, **kw: object) -> SnapGridTab:
    page = SnapGridTab(
        settings,
        kw.get("snap_type", "grid"),  # type: ignore[arg-type]
        kw.get("polar_distance", 0.0),  # type: ignore[arg-type]
    )
    qtbot.addWidget(page)
    return page


# The tab


def test_it_shows_the_drawing_s_snap_and_grid(qtbot: QtBot) -> None:
    page = tab(qtbot, snap_type="polar", polar_distance=1.25)
    assert page.snap_box.isChecked() and not page.grid_box.isChecked()
    assert (page.snap_x.text(), page.snap_y.text()) == ("2.5", "4")
    assert not page.equal_box.isChecked(), "X and Y differ"
    assert (page.grid_x.text(), page.grid_y.text(), page.major.text()) == ("10", "20", "7")
    assert page.polar_snap.isChecked() and not page.grid_snap.isChecked()
    assert page.rectangular.isChecked() and not page.isometric.isChecked()
    assert page.polar_distance.text() == "1.25"
    assert not page.adaptive.isChecked() and not page.subdivide.isChecked()
    assert not page.beyond.isChecked() and page.follow.isChecked()
    assert page.no_drawing.isHidden()


def test_values_show_ten_significant_digits(qtbot: QtBot) -> None:
    page = tab(qtbot, CadGridSnap().replace(snap_spacing=(1 / 3, 1 / 3)))
    assert page.snap_x.text() == "0.3333333333"
    assert page.equal_box.isChecked()


def test_what_applies_follows_the_choices(qtbot: QtBot) -> None:
    page = tab(qtbot)
    page.grid_snap.setChecked(True)
    assert not page.polar_distance.isEnabled(), "only for PolarSnap"
    assert page.rectangular.isEnabled() and page.isometric.isEnabled()
    page.polar_snap.setChecked(True)
    assert page.polar_distance.isEnabled()
    assert not page.rectangular.isEnabled() and not page.isometric.isEnabled()
    page.grid_snap.setChecked(True)
    page.isometric.setChecked(True)
    assert not page.snap_x.isEnabled() and not page.equal_box.isEnabled()
    assert not page.grid_x.isEnabled(), "isometric uses Y only"
    assert page.snap_y.isEnabled() and page.grid_y.isEnabled()
    page.rectangular.setChecked(True)
    assert page.snap_x.isEnabled() and page.grid_x.isEnabled()
    assert not page.subdivide.isEnabled(), "only for an adaptive grid"
    page.adaptive.setChecked(True)
    assert page.subdivide.isEnabled()


def test_equal_spacing_keeps_x_and_y_together(qtbot: QtBot) -> None:
    page = tab(qtbot)
    page.equal_box.setChecked(True)
    assert page.snap_y.text() == "2.5", "checking it copies X to Y"
    page.snap_x.setText("3")
    page.snap_x.textEdited.emit("3")
    assert page.snap_y.text() == "3"
    page.snap_y.setText("6")
    page.snap_y.textEdited.emit("6")
    assert page.snap_x.text() == "6"
    page.equal_box.setChecked(False)
    page.snap_x.setText("1")
    page.snap_x.textEdited.emit("1")
    assert page.snap_y.text() == "6"


def test_the_choice_is_the_settings_as_typed(qtbot: QtBot) -> None:
    page = tab(qtbot)
    page.snap_box.setChecked(False)
    page.grid_box.setChecked(True)
    page.snap_x.setText("1.5")
    page.snap_y.setText("2")
    page.grid_x.setText("0")
    page.grid_y.setText("3")
    page.major.setText("5")
    page.isometric.setChecked(True)
    page.adaptive.setChecked(True)
    page.subdivide.setChecked(True)
    page.beyond.setChecked(True)
    page.follow.setChecked(False)
    page.polar_snap.setChecked(True)
    page.polar_distance.setText("0.75")
    choice = page.chosen()
    assert choice is not None
    assert choice.settings == SETTINGS.replace(
        snap=False,
        grid=True,
        snap_spacing=(1.5, 2.0),
        grid_spacing=(0.0, 3.0),
        grid_major=5,
        isometric=True,
        adaptive=True,
        subdivide=True,
        beyond_limits=True,
        follow_ucs=False,
    )
    assert (choice.snap_type, choice.polar_distance) == ("polar", 0.75)


def test_subdivision_is_kept_only_for_an_adaptive_grid(qtbot: QtBot) -> None:
    page = tab(qtbot, SETTINGS.replace(adaptive=True, subdivide=True))
    page.adaptive.setChecked(False)
    choice = page.chosen()
    assert choice is not None and choice.settings is not None
    assert not choice.settings.subdivide


@pytest.mark.parametrize(
    ("field", "typed", "message"),
    [
        ("snap_x", "0", "Type a number greater than zero."),
        ("snap_y", "-1", "Type a number greater than zero."),
        ("snap_x", "abc", "Type a number greater than zero."),
        ("grid_x", "-0.5", "Type a number zero or greater."),
        ("grid_y", "inf", "Type a number zero or greater."),
        ("polar_distance", "-2", "Type a number zero or greater."),
        ("major", "0", "Type a whole number from 1 to 100."),
        ("major", "101", "Type a whole number from 1 to 100."),
        ("major", "2.5", "Type a whole number from 1 to 100."),
    ],
)
def test_a_value_the_drawing_cannot_keep_is_named(
    qtbot: QtBot, field: str, typed: str, message: str
) -> None:
    page = tab(qtbot)
    page.show()
    qtbot.waitExposed(page)
    page.polar_snap.setChecked(True)
    getattr(page, field).setText(typed)
    assert page.chosen() is None
    assert page.problem.text() == tr(message)
    assert page.focusWidget() is getattr(page, field)


def test_zero_grid_spacing_and_polar_distance_are_values(qtbot: QtBot) -> None:
    page = tab(qtbot)
    page.grid_y.setText("0")
    page.polar_distance.setText("0")
    choice = page.chosen()
    assert choice is not None and page.problem.text() == ""


def test_with_grid_snap_the_polar_distance_kept_is_left_as_it_was(qtbot: QtBot) -> None:
    page = tab(qtbot, polar_distance=1.5)
    page.polar_distance.setText("-1")
    choice = page.chosen()
    assert choice is not None and choice.polar_distance == 1.5, "disabled, not read"


def test_with_no_drawing_only_the_user_s_settings_change(qtbot: QtBot) -> None:
    page = tab(qtbot, None, snap_type="grid", polar_distance=0.0)
    assert not page.no_drawing.isHidden()
    for widget in (page.snap_box, page.snap_x, page.grid_box, page.grid_y, page.adaptive):
        assert not widget.isEnabled(), widget.objectName()
    assert page.grid_snap.isEnabled() and page.polar_snap.isEnabled()
    page.polar_snap.setChecked(True)
    page.polar_distance.setText("2")
    page.snap_x.setText("not read")
    choice = page.chosen()
    assert choice is not None
    assert (choice.settings, choice.snap_type, choice.polar_distance) == (None, "polar", 2.0)


# The window


def test_it_is_the_first_tab(qtbot: QtBot, drafting: Drafting) -> None:
    dialog = DraftingSettingsDialog(drafting, tab=SNAP_GRID_TAB, grid_snap=SETTINGS)
    qtbot.addWidget(dialog)
    assert dialog.tabs.tabText(0) == "Snap and Grid"
    assert dialog.tabs.currentWidget() is dialog.snap_grid_page


def test_ok_gives_the_drawing_s_settings_and_the_user_s(qtbot: QtBot, drafting: Drafting) -> None:
    dialog = DraftingSettingsDialog(drafting, grid_snap=SETTINGS)
    qtbot.addWidget(dialog)
    page = dialog.snap_grid_page
    page.grid_box.setChecked(True)
    page.polar_snap.setChecked(True)
    page.polar_distance.setText("3")
    dialog.accept()
    assert dialog.grid_snap == SETTINGS.replace(grid=True)
    assert (drafting.snap_type, drafting.polar_distance) == ("polar", 3.0)


def test_a_bad_value_keeps_it_open_at_the_tab_changing_nothing(
    qtbot: QtBot, drafting: Drafting
) -> None:
    dialog = DraftingSettingsDialog(drafting, grid_snap=SETTINGS)
    qtbot.addWidget(dialog)
    page = dialog.snap_grid_page
    page.polar_snap.setChecked(True)
    page.snap_x.setText("0")
    dialog.osnap_box.setChecked(not drafting.osnap)
    osnap = drafting.osnap
    dialog.accept()
    assert dialog.result() != DraftingSettingsDialog.DialogCode.Accepted
    assert dialog.tabs.currentWidget() is page
    assert dialog.grid_snap is None
    assert drafting.snap_type == "grid" and drafting.osnap == osnap


def test_cancel_changes_nothing(qtbot: QtBot, drafting: Drafting) -> None:
    dialog = DraftingSettingsDialog(drafting, grid_snap=SETTINGS)
    qtbot.addWidget(dialog)
    dialog.snap_grid_page.polar_snap.setChecked(True)
    dialog.snap_grid_page.polar_distance.setText("4")
    dialog.reject()
    assert dialog.grid_snap is None
    assert (drafting.snap_type, drafting.polar_distance) == ("grid", 0.0)


def test_the_tab_in_spanish(qtbot: QtBot, drafting: Drafting) -> None:
    set_language("es")
    try:
        dialog = DraftingSettingsDialog(drafting, grid_snap=SETTINGS)
        qtbot.addWidget(dialog)
        assert dialog.tabs.tabText(0) == "Forzcursor y rejilla"
        assert dialog.snap_grid_page.snap_box.text() == "Forzcursor activado (F9)"
        assert dialog.snap_grid_page.grid_box.text() == "Rejilla activada (F7)"
    finally:
        set_language("en")


# The main window


@pytest.fixture
def window(qtbot: QtBot) -> MainWindow:
    w = MainWindow(ui=QuietUi())
    qtbot.addWidget(w)
    return w


class Asked:
    """A stand-in for the window: what it was given, and what it answers."""

    def __init__(self, answer: CadGridSnap | bool | None) -> None:
        self.answer = answer
        self.calls: list[tuple[str, CadGridSnap | None]] = []

    def __call__(
        self,
        _parent: object,
        _drafting: Drafting,
        tab: str = OBJECT_SNAP_TAB,
        grid_snap: CadGridSnap | None = None,
    ) -> CadGridSnap | bool | None:
        self.calls.append((tab, grid_snap))
        return self.answer


@pytest.mark.parametrize("switch", ["grid_switch", "snap_switch"])
def test_the_status_bar_menus_open_the_tab(
    window: MainWindow, monkeypatch: pytest.MonkeyPatch, switch: str
) -> None:
    asked = Asked(False)
    monkeypatch.setattr(main_window_module, "ask_drafting_settings", asked)
    menu_switch = getattr(window, switch)
    assert menu_switch.menu.actions()[-1] is menu_switch.settings_action
    menu_switch.settings_action.trigger()
    assert asked.calls == [(SNAP_GRID_TAB, None)], "no drawing open"


def test_ok_sets_the_drawing_s_snap_and_grid_without_an_edit(
    window: MainWindow, monkeypatch: pytest.MonkeyPatch
) -> None:
    document = window.session.new_document()
    chosen = document.grid_snap.replace(snap=True, snap_spacing=(5.0, 5.0))
    asked = Asked(chosen)
    monkeypatch.setattr(main_window_module, "ask_drafting_settings", asked)
    window.grid_switch.settings_action.trigger()
    assert asked.calls == [(SNAP_GRID_TAB, CadGridSnap())], "given the drawing's"
    assert document.grid_snap == chosen
    assert document.undo_history == [] and not document.is_modified, "no edit"
    assert window.snap_switch.action.isChecked(), "the status bar follows"


def test_cancel_leaves_the_drawing_as_it_was(
    window: MainWindow, monkeypatch: pytest.MonkeyPatch
) -> None:
    document = window.session.new_document()
    monkeypatch.setattr(main_window_module, "ask_drafting_settings", Asked(False))
    window.snap_switch.settings_action.trigger()
    assert document.grid_snap == CadGridSnap()
