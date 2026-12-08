"""Object snaps for one point (milestone 02.16): From and Mid Between 2
Points typed at a point prompt, None, and the Shift + right-click menu that
offers them with every object snap, as AutoCAD's."""

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QContextMenuEvent
from PySide6.QtWidgets import QApplication, QMenu
from pytestqt.qtbot import QtBot
from test_point_input import Harness, two_points
from ui_fakes import QuietUi

from arqstudiocad.commands import Command
from arqstudiocad.i18n import set_language
from arqstudiocad.ui.main_window import MainWindow
from arqstudiocad.ui.snap_menu import item_name
from arqstudiocad.ui.viewport import Viewport

# The command system, no Qt


def harness() -> Harness:
    h = Harness()
    h.runner.registry.register(Command("TWOPOINTS", two_points))
    h.runner.execute("TWOPOINTS")
    return h


def test_from_takes_a_base_point_then_an_offset_from_it() -> None:
    h = harness()
    h.runner.execute("from")
    prompt = h.prompts()[-1]
    assert (prompt.text, prompt.point, prompt.base) == ("Base point:", True, None)
    h.runner.execute("10,10")
    prompt = h.prompts()[-1]
    assert (prompt.text, prompt.base) == ("<Offset>:", (10.0, 10.0)), "a rubber band"
    h.runner.execute("@5,-2")
    prompt = h.prompts()[-1]
    assert (prompt.text, prompt.base) == ("Next point:", (15.0, 8.0))


def test_a_point_picked_for_the_offset_is_where_it_was_picked() -> None:
    h = harness()
    h.runner.execute("FRO")
    h.runner.answer_point((10.0, 10.0))
    h.runner.answer_point((3.0, 4.0))
    assert h.prompts()[-1].base == (3.0, 4.0)


def test_a_distance_typed_alone_goes_from_the_base_point() -> None:
    h = harness()
    h.session.drafting.cursor = (20.0, 10.0)
    h.runner.execute("from")
    h.runner.execute("10,10")
    h.runner.execute("4")
    assert h.prompts()[-1].base == (14.0, 10.0)


def test_mid_between_2_points_gives_their_middle() -> None:
    h = harness()
    h.runner.execute("M2P")
    assert h.prompts()[-1].text == "First point of mid:"
    h.runner.execute("0,0")
    prompt = h.prompts()[-1]
    assert (prompt.text, prompt.base) == ("Second point of mid:", (0.0, 0.0))
    h.runner.answer_point((4.0, 2.0))
    assert h.prompts()[-1].base == (2.0, 1.0)
    h.runner.cancel()
    h.runner.execute("FROMORIGIN")
    h.runner.execute("mtp")  # AutoCAD's other key
    h.runner.execute("2,1")
    h.runner.execute("6,-1")
    assert h.messages()[-1] == "got 4,0"


def test_a_helper_answers_a_distance_prompt_too() -> None:
    h = Harness()
    h.runner.execute("DI")
    h.runner.execute("0,0")
    h.runner.execute("m2p")
    h.runner.execute("6,0")
    h.runner.execute("6,16")
    assert h.messages()[-2].startswith("Distance = 10.0000")


def test_a_snap_typed_inside_a_helper_is_for_its_next_point() -> None:
    h = harness()
    h.runner.execute("from")
    h.runner.execute("end")
    assert h.session.drafting.override == "END"
    h.runner.answer_point((1.0, 1.0))
    assert h.session.drafting.override is None
    assert h.prompts()[-1].text == "<Offset>:"


def test_a_helper_inside_a_helper_is_refused() -> None:
    h = harness()
    h.runner.execute("from")
    h.runner.execute("m2p")
    assert h.messages()[-1] == "Finish the point being given first."
    assert h.prompts()[-1].text == "Base point:"


def test_esc_ends_the_command_and_the_helper() -> None:
    h = harness()
    h.runner.execute("m2p")
    h.runner.execute("1,1")
    h.runner.cancel()
    assert h.runner.active is None
    h.runner.execute("TWOPOINTS")
    h.runner.execute("5,5")
    assert h.prompts()[-1].text == "Next point:", "no helper left over"
    assert h.prompts()[-1].base == (5.0, 5.0)


def test_id_in_space_refuses_the_helpers() -> None:
    h = Harness()
    h.runner.execute("ID")
    assert h.runner.spatial
    h.runner.execute("from")
    assert h.messages()[-1] == "FROM and M2P are not available here."
    assert h.prompts()[-1].text == "Specify point:"


def test_none_turns_the_running_snaps_off_for_one_point() -> None:
    h = harness()
    drafting = h.session.drafting
    assert drafting.active_snaps()
    for typed in ("non", "NONE"):
        h.runner.execute(typed)
        assert drafting.override == "NON" and drafting.active_snaps() == ()
    h.runner.answer_point((1.0, 1.0))
    assert drafting.override is None and drafting.active_snaps()


def test_the_runner_says_when_a_point_is_asked_for() -> None:
    h = Harness()
    assert not h.runner.takes_points
    h.runner.execute("LINE")
    assert h.runner.takes_points and not h.runner.spatial


# The menu


@pytest.fixture
def window(qtbot: QtBot) -> MainWindow:
    w = MainWindow(ui=QuietUi())
    qtbot.addWidget(w)
    w.resize(1000, 700)
    w.show()
    qtbot.waitExposed(w)
    w.session.new_document()
    return w


def viewport_of(window: MainWindow) -> Viewport:
    document = window.session.active
    assert document is not None
    viewport = window.viewport_for(document)
    assert isinstance(viewport, Viewport)
    return viewport


def right_click(
    viewport: Viewport, held: Qt.KeyboardModifier = Qt.KeyboardModifier.ShiftModifier
) -> None:
    at = QPoint(40, 30)
    event = QContextMenuEvent(QContextMenuEvent.Reason.Mouse, at, viewport.mapToGlobal(at), held)
    QApplication.sendEvent(viewport, event)


def opened(window: MainWindow) -> QMenu:
    menu = window.context_menu
    assert menu is not None and menu.isVisible()
    return menu


def test_shift_right_click_at_a_point_prompt_opens_the_snap_menu(window: MainWindow) -> None:
    window.runner.execute("LINE")
    right_click(viewport_of(window))
    menu = opened(window)
    keys = [a.objectName() or "-" for a in menu.actions()]
    assert keys == [
        *("FROM", "M2P", "-", "END", "MID", "-", "INT", "APP", "EXT", "-"),
        *("CEN", "GCE", "QUA", "TAN", "-", "PER", "PAR", "NOD", "INS", "NEA", "-", "NON"),
        *("-", "DSETTINGS"),
    ]
    texts = {a.objectName(): a.text() for a in menu.actions()}
    assert texts["M2P"] == "Mid Between 2 Points" and texts["NOD"] == "Node"
    assert not menu.actions()[3].icon().isNull(), "a snap shows its marker"
    menu.close()


def test_ctrl_right_click_opens_it_too(window: MainWindow) -> None:
    window.runner.execute("LINE")
    right_click(viewport_of(window), Qt.KeyboardModifier.ControlModifier)
    assert opened(window).actions()[0].objectName() == "FROM"
    opened(window).close()


def test_an_item_is_typed_on_the_command_line(window: MainWindow) -> None:
    window.runner.execute("LINE")
    right_click(viewport_of(window))
    menu = opened(window)
    next(a for a in menu.actions() if a.objectName() == "END").trigger()
    assert window.session.drafting.override == "END"
    assert window.command_window.history.toPlainText().splitlines()[-1].endswith(" END")
    right_click(viewport_of(window))
    next(a for a in opened(window).actions() if a.objectName() == "FROM").trigger()
    assert window.runner.prompt is not None
    assert window.runner.prompt.message == "Base point"


def test_without_a_point_prompt_it_is_a_right_click(window: MainWindow) -> None:
    right_click(viewport_of(window))
    menu = opened(window)
    assert menu.actions()[0].objectName() == "repeat", "the model-space menu"
    menu.close()


def test_id_reading_points_in_space_offers_only_the_snaps_found_there(
    window: MainWindow,
) -> None:
    window.runner.execute("ID")
    assert window.runner.spatial
    right_click(viewport_of(window))
    enabled = {a.objectName() for a in opened(window).actions() if a.isEnabled()}
    assert enabled == {
        *("END", "MID", "CEN", "GCE", "NOD", "QUA", "INS", "APP", "NON", "DSETTINGS", "")
    }
    opened(window).close()


def test_the_menu_in_spanish() -> None:
    try:
        set_language("es")
        assert item_name("FROM") == "Desde"
        assert item_name("M2P") == "Punto medio entre 2 puntos"
        assert item_name("NON") == "&Ninguno"
        assert item_name("GCE") == "Centro geométrico"
    finally:
        set_language("en")
