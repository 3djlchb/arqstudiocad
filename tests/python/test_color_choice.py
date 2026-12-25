"""The list of colors of the style dialogs (``ui/color_choice``)."""

import pytest
from pytestqt.qtbot import QtBot

from arqstudiocad.core import CadColor
from arqstudiocad.ui import color_picker
from arqstudiocad.ui.color_choice import ColorChoice

RED, MINE = CadColor.from_index(1), CadColor.from_rgb(12, 34, 56)


@pytest.fixture(autouse=True)
def no_recent_colors(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(color_picker, "_recent_colors", [])


class Asked:
    """What Select Color… is asked, and what it answers."""

    def __init__(self, *answers: CadColor | None) -> None:
        self.answers = list(answers)
        self.asked: list[CadColor] = []

    def __call__(self, current: CadColor) -> CadColor | None:
        self.asked.append(current)
        return self.answers.pop(0)


def listed(qtbot: QtBot, pick: Asked, without: str = "") -> tuple[ColorChoice, list[object]]:
    """The list, and what it says is chosen."""
    choice = ColorChoice("table_style.color", pick, without)
    qtbot.addWidget(choice)
    chosen: list[object] = []
    choice.chosen.connect(chosen.append)
    return choice, chosen


def test_it_has_byblock_bylayer_the_usual_ones_and_any_other(qtbot: QtBot) -> None:
    pick = Asked(None, MINE)
    choice, chosen = listed(qtbot, pick)
    rows = [choice.itemText(at) for at in range(choice.count())]
    assert rows[:3] == ["ByBlock", "ByLayer", "Red"] and rows[-1] == "Select Color…"
    assert choice.color() == CadColor.by_block() and choice.currentIndex() == 0
    choice.activated.emit(2)
    assert chosen == [RED] and choice.color() == RED and choice.currentText() == "Red"
    choice.activated.emit(choice.count() - 1)
    assert pick.asked == [RED] and chosen == [RED], "cancelled: the one it had"
    assert choice.currentText() == "Red"
    choice.activated.emit(choice.count() - 1)
    assert chosen == [RED, MINE] and choice.color() == MINE
    other, _chosen = listed(qtbot, Asked())
    assert MINE in [other.itemData(at) for at in range(other.count())], "used lately"


def test_a_color_it_has_not_got_is_added(qtbot: QtBot) -> None:
    choice, chosen = listed(qtbot, Asked())
    count = choice.count()
    choice.show_color(MINE)
    assert choice.count() == count + 1 and choice.itemData(choice.currentIndex()) == MINE
    assert choice.itemText(0) == "ByBlock" and chosen == []


def test_it_may_have_no_color_in_place_of_byblock(qtbot: QtBot) -> None:
    pick = Asked(CadColor.by_block())
    choice, chosen = listed(qtbot, pick, "None")
    assert choice.itemText(0) == "None" and choice.color() is None
    choice.activated.emit(choice.count() - 1)
    assert chosen == [None], "ByBlock is the same"
    choice.show_color(RED)
    choice.activated.emit(0)
    assert chosen == [None, None] and choice.color() is None
