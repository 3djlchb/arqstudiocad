"""The ribbon makes a tab's groups when the tab first comes to the front:
at start-up only the tab in front is made (start-up on the reference
machine, 2026-12-15)."""

from collections.abc import Iterator

import pytest
from pytestqt.qtbot import QtBot
from ui_fakes import QuietUi

from arqstudiocad.i18n import set_language
from arqstudiocad.ui.main_window import MainWindow
from arqstudiocad.ui.ribbon import Ribbon, RibbonGroupWidget


@pytest.fixture
def english() -> Iterator[None]:
    set_language("en")
    yield
    set_language("en")


def ribbon_of(qtbot: QtBot) -> tuple[MainWindow, Ribbon]:
    window = MainWindow(ui=QuietUi())
    qtbot.addWidget(window)
    return window, window.findChildren(Ribbon)[0]


def test_only_the_tab_in_front_is_made_at_start(qtbot: QtBot, english: None) -> None:
    window, ribbon = ribbon_of(qtbot)
    front = ribbon.tabs[ribbon.currentIndex()].name
    made = [tab.name for tab in ribbon.tabs if ribbon.is_filled(tab.name)]
    assert made == [front]
    groups = window.findChildren(RibbonGroupWidget)
    assert groups and all(g in ribbon.tab_groups(front) for g in groups)


def test_a_tab_brought_forward_is_made_in_the_language_shown(qtbot: QtBot, english: None) -> None:
    _, ribbon = ribbon_of(qtbot)
    names = [tab.name for tab in ribbon.tabs]
    later = names.index("manage")
    assert not ribbon.is_filled("manage")
    set_language("es")
    ribbon.retranslate()
    ribbon.setCurrentIndex(later)
    assert ribbon.is_filled("manage")
    groups = ribbon.tab_groups("manage")
    assert groups
    for group in groups:
        shown = group.title.text()
        group.retranslate()
        assert group.title.text() == shown, "made already in Spanish"


def test_asking_for_a_tab_s_groups_makes_it(qtbot: QtBot, english: None) -> None:
    _, ribbon = ribbon_of(qtbot)
    assert not ribbon.is_filled("view")
    first = ribbon.tab_groups("view")
    assert first and ribbon.is_filled("view")
    assert ribbon.tab_groups("view") == first, "made once"
    assert not all(ribbon.is_filled(tab.name) for tab in ribbon.tabs)
    ribbon.groups  # noqa: B018 (every tab, made as asked)
    assert all(ribbon.is_filled(tab.name) for tab in ribbon.discipline.ribbon)


def test_every_tab_shows_its_groups_as_tall_as_the_first(qtbot: QtBot, english: None) -> None:
    """Made later, a tab would make the ribbon jump if it were taller."""
    window, ribbon = ribbon_of(qtbot)
    window.resize(1600, 900)
    window.show()
    qtbot.waitExposed(window)
    height = ribbon.height()
    for index in range(ribbon.count()):
        if ribbon.isTabVisible(index):
            ribbon.setCurrentIndex(index)
            qtbot.wait(1)
            name = ribbon.tabs[index].name
            assert ribbon.height() == height, name
            assert all(g.isVisible() for g in ribbon.tab_groups(name)), name


def test_a_new_arrangement_waits_for_its_tab_unless_it_is_in_front(
    qtbot: QtBot, english: None
) -> None:
    _, ribbon = ribbon_of(qtbot)
    front = ribbon.tabs[ribbon.currentIndex()].name
    ribbon.set_arrangement("view", None)
    assert not ribbon.is_filled("view")
    before = ribbon.tab_groups(front)
    ribbon.set_arrangement(front, None)
    assert ribbon.is_filled(front)
    after = ribbon.tab_groups(front)
    assert after and all(a is not b for a, b in zip(after, before, strict=False))
