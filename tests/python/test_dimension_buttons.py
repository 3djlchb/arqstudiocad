"""The Dimensions groups' three buttons (ADR 0061 D3): lengths, angles and
radii, and chained dimensions, each showing the kind last picked from its
list, the same in Home and in Annotate."""

import pytest
from PySide6.QtCore import QSettings
from pytestqt.qtbot import QtBot
from ribbon_groups import ribbon_groups

from arqstudiocad.ui.main_window import MainWindow
from arqstudiocad.ui.ribbon import IconList, LargeButton, RibbonGroupWidget
from arqstudiocad.workspaces import (
    DIMENSION_ASSOCIATIVE,
    DIMENSION_CONTROLS,
    DIMENSION_STYLE,
    RibbonGroup,
    RibbonTab,
    arranged_tab,
    tab_arrangement,
)

GROUPS = ("home_dimensions", "dimensions")
LISTS = [
    ["DIMLINEAR", "DIMALIGNED"],
    ["DIMANGULAR", "DIMRADIUS", "DIMDIAMETER"],
    ["DIMBASELINE", "DIMCONTINUE"],
]


def make_window(qtbot: QtBot, settings: QSettings | None = None) -> MainWindow:
    window = MainWindow(settings)
    qtbot.addWidget(window)
    window.resize(1366, 768)
    window.show()
    qtbot.waitExposed(window)
    return window


def group(window: MainWindow, name: str) -> RibbonGroupWidget:
    return next(g for g in ribbon_groups(window) if g.group.name == name)


def shown(window: MainWindow, name: str) -> list[str]:
    """The commands the group's buttons run now."""
    commands = {window.command_actions[name]: name for names in LISTS for name in names}
    return [commands[button.defaultAction()] for button in group(window, name).buttons]


def pick(window: MainWindow, name: str, button: int, command: str) -> None:
    """Picks ``command`` from the list of the group's ``button``."""
    menu = group(window, name).buttons[button].menu()
    assert isinstance(menu, IconList)
    menu.picked.emit(window.command_actions[command])


@pytest.mark.parametrize("name", GROUPS)
def test_three_buttons_list_every_kind_once(qtbot: QtBot, name: str) -> None:
    window = make_window(qtbot)
    dimensions = group(window, name)
    assert shown(window, name) == ["DIMLINEAR", "DIMRADIUS", "DIMBASELINE"]
    assert [isinstance(b, LargeButton) for b in dimensions.buttons] == [True, False, False]
    listed = []
    for button in dimensions.buttons:
        menu = button.menu()
        assert isinstance(menu, IconList)
        listed.append(menu.items)
    assert listed == [[window.command_actions[c] for c in names] for names in LISTS]


def test_each_button_shows_its_last_pick_in_both_tabs(qtbot: QtBot) -> None:
    window = make_window(qtbot)
    pick(window, "home_dimensions", 0, "DIMALIGNED")
    pick(window, "dimensions", 1, "DIMANGULAR")
    for name in GROUPS:
        assert shown(window, name) == ["DIMALIGNED", "DIMANGULAR", "DIMBASELINE"], name
    pick(window, "dimensions", 2, "DIMCONTINUE")
    for name in GROUPS:
        assert shown(window, name) == ["DIMALIGNED", "DIMANGULAR", "DIMCONTINUE"], name


def test_the_picks_are_kept_between_sessions(qtbot: QtBot, tmp_path: object) -> None:
    settings = QSettings(f"{tmp_path}/w.ini", QSettings.Format.IniFormat)
    pick(make_window(qtbot, settings), "dimensions", 1, "DIMDIAMETER")
    again = make_window(qtbot, settings)
    for name in GROUPS:
        assert shown(again, name) == ["DIMLINEAR", "DIMDIAMETER", "DIMBASELINE"], name


@pytest.mark.parametrize("language", ["en", "es"])
def test_the_large_button_keeps_its_width(qtbot: QtBot, language: str) -> None:
    window = make_window(qtbot)
    window.change_language(language)
    large = group(window, "dimensions").buttons[0]
    width = large.sizeHint().width()
    pick(window, "dimensions", 0, "DIMALIGNED")
    assert large.sizeHint().width() == width
    assert isinstance(large, LargeButton)
    large.keep_room(())
    alone = large.sizeHint().width()
    pick(window, "dimensions", 0, "DIMLINEAR")
    assert large.sizeHint().width() < alone == width, "the longest name's"


def test_annotate_has_the_style_at_the_right_of_the_small_buttons(qtbot: QtBot) -> None:
    window = make_window(qtbot)
    dimensions = group(window, "dimensions")
    layout = dimensions.layout()
    assert layout is not None
    layout.activate()
    _, radial, chained = dimensions.buttons
    style = dimensions.controls[DIMENSION_STYLE]
    associative = dimensions.controls[DIMENSION_ASSOCIATIVE]
    assert radial.x() == chained.x() and radial.y() < chained.y()
    assert style.x() >= radial.geometry().right()
    assert style.y() == radial.y() and associative.y() == chained.y()


def test_home_has_the_style_in_the_panel_under_its_name(qtbot: QtBot) -> None:
    dimensions = group(make_window(qtbot), "home_dimensions")
    assert not dimensions.controls
    assert dimensions.group.name_panel == DIMENSION_CONTROLS
    assert dimensions.name_panel is not None


def test_a_column_starts_only_at_a_small_button_or_control() -> None:
    def make(start: str) -> RibbonGroup:
        return RibbonGroup(
            "g",
            lambda: "G",
            ("LINE", "ARC", "ERASE"),
            large=frozenset({"LINE"}),
            column_starts=frozenset({start}),
        )

    for name in ("LINE", "MOVE"):
        with pytest.raises(ValueError, match="starts no column"):
            make(name)
    tab = RibbonTab("t", lambda: "T", (make("ERASE"),))
    arranged = arranged_tab(tab, tab_arrangement(tab))
    assert arranged.groups[0].column_starts == {"ERASE"}, "kept when the user arranges the tab"
