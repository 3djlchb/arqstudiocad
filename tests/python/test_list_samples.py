"""The look of the ribbon's lists (ADR 0060 D3): each lineweight and
linetype with its line, the rows that open a dialog, and the layer list's
states, clicked with the list open."""

from collections.abc import Iterator

import pytest
from PySide6.QtCore import QEvent, QModelIndex, QPoint, QRect, QSize, Qt
from PySide6.QtGui import QHelpEvent, QIcon, QStandardItemModel
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QScrollArea, QStyleOptionComboBox, QToolTip
from pytestqt.qtbot import QtBot
from test_ribbon_controls import (
    layer_control,
    linetype_control,
    lineweight_control,
)
from test_workspaces import make_window

from arqstudiocad.core import CadDocument
from arqstudiocad.events import CommandMessage
from arqstudiocad.ui.layers_panel import layer_state_icon
from arqstudiocad.ui.linetype_preview import linetype_preview
from arqstudiocad.ui.list_samples import (
    LAYER_SAMPLE,
    LINE_SAMPLE,
    STATE,
    STATE_STEP,
    STATES,
    lineweight_pixels,
    state_at,
)
from arqstudiocad.ui.main_window import MainWindow
from arqstudiocad.ui.options_dialog import OptionsDialog
from arqstudiocad.ui.ribbon_controls import CurrentLayerControl


@pytest.fixture
def window(qtbot: QtBot) -> MainWindow:
    window = make_window(qtbot)
    document = window.session.new_document()
    dashes = [("DASHED", "", [0.5, -0.25]), ("CENTER", "", [1.25, -0.25, 0.25, -0.25])]
    window.session.report(document, document.load_linetypes(dashes))
    for name in ("Doors", "Walls"):
        window.session.report(document, document.create_layer(name)[1])
    return window


def drawing(window: MainWindow) -> CadDocument:
    document = window.session.active
    assert document is not None
    return document


def layer_id(window: MainWindow, name: str) -> int:
    return next(x.id for x in drawing(window).get_layers() if x.name == name)


def pixels(icon: QIcon, size: QSize = LINE_SAMPLE) -> bytes:
    return bytes(icon.pixmap(size).toImage().constBits())


def rows_drawn(icon: QIcon) -> int:
    """How many rows of ``icon`` a line covers, halfway along it."""
    image = icon.pixmap(LINE_SAMPLE).toImage()
    middle = image.width() // 2
    return sum(image.pixelColor(middle, y).alpha() > 128 for y in range(image.height()))


# The lines


def test_a_lineweight_is_drawn_as_wide_as_on_the_screen() -> None:
    # As the viewport draws them: 0.50 mm 2 pixels, 2.11 mm 8 (ADR 0047).
    shown = {"0.00 mm": 1, "0.25 mm": 1, "0.50 mm": 2, "1.00 mm": 4, "2.11 mm": 8}
    assert {value: lineweight_pixels(value, 0.25) for value in shown} == shown
    assert lineweight_pixels("Default", 1.0) == lineweight_pixels("ByBlock", 1.0) == 4


def test_each_lineweight_shows_its_line_and_bylayer_the_layers(window: MainWindow) -> None:
    document, session = drawing(window), window.session
    control = lineweight_control(window)
    for value in ("0.00 mm", "0.50 mm", "2.11 mm"):
        icon = control.itemIcon(control.findData(value))
        assert rows_drawn(icon) == lineweight_pixels(value, 0.25), value
    assert control.itemIcon(control.count() - 1).isNull(), "Lineweight Settings…"
    assert rows_drawn(control.itemIcon(0)) == 1
    walls = layer_id(window, "Walls")
    session.edit(document, lambda d: d.set_layer_lineweight(walls, "2.11 mm"))
    assert rows_drawn(control.itemIcon(0)) == 1, "not the current layer's"
    session.edit(document, lambda d: d.set_current_layer(walls))
    assert rows_drawn(control.itemIcon(0)) == 8
    # The selected entities' layer, not the current one.
    session.edit(document, lambda d: d.set_current_layer(layer_id(window, "0")))
    line, changes = document.add_line((0, 0), (1, 0))
    session.report(document, changes)
    session.edit(document, lambda d: d.set_entity_layer([line], walls))
    session.select(document, [line])
    assert rows_drawn(control.itemIcon(0)) == 8
    session.clear_selection(document)
    assert rows_drawn(control.itemIcon(0)) == 1


def test_default_is_as_wide_as_lwdefault(window: MainWindow) -> None:
    control = lineweight_control(window)
    row = control.findData("Default")
    assert rows_drawn(control.itemIcon(row)) == 1
    values = window.options_values()
    window.apply_options(type(values)(**{**vars(values), "lineweight_default": 1.0}))
    assert rows_drawn(control.itemIcon(row)) == 4
    assert control.currentData() == "ByLayer", "and the value stays shown"


def test_each_linetype_shows_its_line_and_bylayer_the_layers(window: MainWindow) -> None:
    document, session = drawing(window), window.session
    control = linetype_control(window)

    def line(pattern: tuple[float, ...]) -> bytes:
        return pixels(linetype_preview(pattern, (), LINE_SAMPLE.width()))

    def shown(row: int) -> bytes:
        return pixels(control.itemIcon(row))

    assert shown(control.findData("DASHED")) == line((0.5, -0.25))
    assert shown(control.findData("CENTER")) == line((1.25, -0.25, 0.25, -0.25))
    assert shown(control.findData("Continuous")) == shown(0) == line(())
    session.edit(document, lambda d: d.set_layer_linetype(layer_id(window, "0"), "DASHED"))
    assert shown(0) == line((0.5, -0.25))
    # Loaded again with another pattern: drawn anew.
    session.report(document, document.load_linetypes([("DOT", "", [0.0, -0.25])]))
    assert shown(control.findData("DOT")) == line((0.0, -0.25))


def test_the_lines_follow_the_theme(window: MainWindow) -> None:
    window.change_theme("dark")
    lists = (lineweight_control(window), linetype_control(window), layer_control(window))
    dark = [pixels(control.itemIcon(0), control.iconSize()) for control in lists]
    window.change_theme("light")
    light = [pixels(control.itemIcon(0), control.iconSize()) for control in lists]
    assert all(a != b for a, b in zip(dark, light, strict=True))


def test_a_long_name_closed_ends_in_an_ellipsis(window: MainWindow) -> None:
    document, session = drawing(window), window.session
    control = layer_control(window)

    def closed() -> str:
        option = QStyleOptionComboBox()
        control.initStyleOption(option)
        assert not option.currentIcon.isNull(), "its states stay"
        return option.currentText

    assert closed() == "0"
    long = "Setting out of the whole building on all floors"
    session.edit(document, lambda d: d.rename_layer(layer_id(window, "Walls"), long))
    session.edit(document, lambda d: d.set_current_layer(layer_id(window, long)))
    assert closed().endswith("…") and long.startswith(closed()[:-1])
    assert control.currentText() == long


# The rows that open a dialog


def test_the_last_rows_open_their_dialogs_and_choose_nothing(
    window: MainWindow, monkeypatch: pytest.MonkeyPatch
) -> None:
    document = drawing(window)
    opened: list[str] = []
    window.command_actions["LINETYPE"].triggered.connect(lambda: opened.append("linetypes"))

    def shown(dialog: OptionsDialog) -> int:
        dialog.resize(dialog.width(), 300)  # its lineweights below the fold
        dialog.show()
        QApplication.processEvents()
        QApplication.processEvents()
        assert dialog.section() == "display"
        page = dialog.pages.currentWidget()
        assert isinstance(page, QScrollArea)
        top = dialog.lineweight_group.mapTo(page.viewport(), QPoint(0, 0)).y()
        assert 0 <= top < page.viewport().height(), "its lineweights are in view"
        opened.append("options")
        dialog.close()
        return 0

    monkeypatch.setattr(OptionsDialog, "exec", shown)
    steps = len(document.undo_history)
    for control in (linetype_control(window), lineweight_control(window)):
        last = control.count() - 1
        control.setCurrentIndex(last)
        control.activated.emit(last)
        assert control.currentData() == "ByLayer", "it shows the value again"
    assert opened == ["linetypes", "options"]
    assert len(document.undo_history) == steps


# The layer list's states


def sample_rect(control: CurrentLayerControl, index: QModelIndex) -> QRect:
    assert control._states is not None, "made as the list opens"
    return control._states.sample_rect(control.view(), index)


def click(control: CurrentLayerControl, name: str, state: str, double: bool = False) -> None:
    index = control.model().index(control.findText(name), 0)
    rect = sample_rect(control, index)
    x = rect.left() + STATES.index(state) * STATE_STEP + STATE // 2
    at = QPoint(x, rect.center().y())
    viewport = control.view().viewport()
    left, none = Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier
    # Pointed at first, as by hand: Qt closes the list on a release over the
    # row pointed at.
    QTest.mouseMove(viewport, at)
    QApplication.processEvents()
    if double:  # its second press; QTest sends no more
        QTest.mouseDClick(viewport, left, none, at)
    else:
        QTest.mousePress(viewport, left, none, at)
    QTest.mouseRelease(viewport, left, none, at)


@pytest.fixture
def opened(window: MainWindow) -> Iterator[CurrentLayerControl]:
    # Qt keeps the list open for a release this soon after opening it.
    interval = QApplication.doubleClickInterval()
    QApplication.setDoubleClickInterval(10)
    control = layer_control(window)
    control.showPopup()
    QTest.qWait(50)
    assert control.view().isVisible()
    yield control
    control.hidePopup()
    QApplication.setDoubleClickInterval(interval)


def test_a_place_in_the_sample_is_a_state_or_the_color() -> None:
    places = [state_at(x) for x in (-1, 0, 17, 18, 36, 53, 54, 200)]
    states = ["visible", "visible", "frozen", "locked", "locked"]
    assert places == [None, *states, None, None]


@pytest.mark.parametrize("state", STATES)
def test_a_click_on_a_state_toggles_it_and_the_list_stays_open(
    window: MainWindow, opened: CurrentLayerControl, state: str
) -> None:
    document = drawing(window)
    walls = layer_id(window, "Walls")
    steps, row = len(document.undo_history), opened.findText("Walls")

    def on() -> bool:
        return bool(getattr(document.get_layer(walls), f"is_{state}"))

    before, look = on(), pixels(opened.itemIcon(row), opened.iconSize())
    others = pixels(opened.itemIcon(0), opened.iconSize())
    click(opened, "Walls", state)
    assert on() != before
    assert len(document.undo_history) == steps + 1
    assert opened.view().isVisible(), "the list stays open"
    assert pixels(opened.itemIcon(row), opened.iconSize()) != look, "and shows it"
    assert pixels(opened.itemIcon(0), opened.iconSize()) == others
    assert document.current_layer.name == "0" == opened.currentText()
    # Again, quickly: Qt tells a double click.
    click(opened, "Walls", state, double=True)
    assert opened.view().isVisible() and on() == before
    assert len(document.undo_history) == steps + 2


def test_a_frozen_layer_is_thawed_from_its_row(
    window: MainWindow, opened: CurrentLayerControl
) -> None:
    def row() -> tuple[bool, bool, str]:
        """Whether it can be chosen, whether it says why not, and its name
        read aloud."""
        model = opened.model()
        assert isinstance(model, QStandardItemModel)
        item = model.item(opened.findText("Walls"))
        read = item.data(Qt.ItemDataRole.AccessibleTextRole)
        return item.isEnabled(), bool(item.toolTip()), read

    click(opened, "Walls", "frozen")
    assert row() == (False, True, "Walls, Frozen")
    click(opened, "Walls", "frozen")
    assert row() == (True, False, "Walls")


@pytest.mark.parametrize(
    ("state", "drawn"), list(zip(STATES, ("bulb", "sun", "lock"), strict=True))
)
def test_each_state_has_its_icon_in_its_place(window: MainWindow, state: str, drawn: str) -> None:
    document = drawing(window)
    walls = layer_id(window, "Walls")
    control = layer_control(window)
    changes = {
        "visible": document.set_layer_visible,
        "frozen": document.set_layer_frozen,
        "locked": document.set_layer_locked,
    }
    for on in (True, False):
        window.session.report(document, changes[state](walls, on))
        sample = control.itemIcon(control.findText("Walls")).pixmap(LAYER_SAMPLE).toImage()
        place = sample.copy(STATES.index(state) * STATE_STEP, 0, STATE, STATE)
        icon = layer_state_icon(f"{drawn}-{'on' if on else 'off'}.svg")
        alone = icon.pixmap(STATE, STATE).toImage().convertToFormat(place.format())
        assert place == alone, on


def test_the_current_layer_is_not_frozen_and_it_is_said(
    window: MainWindow, opened: CurrentLayerControl
) -> None:
    messages: list[CommandMessage] = []
    window.bus.subscribe(CommandMessage, messages.append)
    click(opened, "0", "frozen")
    assert not drawing(window).current_layer.is_frozen
    assert [m.text for m in messages] == ["The current layer cannot be frozen."]
    assert opened.view().isVisible()


def test_a_click_on_the_name_still_chooses_the_layer(
    window: MainWindow, opened: CurrentLayerControl
) -> None:
    rect = opened.view().visualRect(opened.model().index(opened.findText("Walls"), 0))
    at = QPoint(rect.right() - 12, rect.center().y())
    viewport = opened.view().viewport()
    QTest.mouseMove(viewport, at)
    QTest.mouseClick(viewport, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, at)
    assert not opened.view().isVisible()
    assert drawing(window).current_layer.name == "Walls"


def test_a_press_released_elsewhere_changes_nothing(
    window: MainWindow, opened: CurrentLayerControl
) -> None:
    steps = len(drawing(window).undo_history)
    viewport, view = opened.view().viewport(), opened.view()
    first = sample_rect(opened, opened.model().index(0, 0)).topLeft()
    last = sample_rect(opened, opened.model().index(2, 0)).topLeft()
    none = Qt.KeyboardModifier.NoModifier
    QTest.mousePress(viewport, Qt.MouseButton.LeftButton, none, first + QPoint(8, 8))
    QTest.mouseRelease(viewport, Qt.MouseButton.LeftButton, none, last + QPoint(8, 8))
    assert len(drawing(window).undo_history) == steps and view.isVisible()


def test_a_state_says_what_a_click_does(
    window: MainWindow, opened: CurrentLayerControl, monkeypatch: pytest.MonkeyPatch
) -> None:
    said: list[str] = []
    monkeypatch.setattr(QToolTip, "showText", lambda _at, text, *_: said.append(text))
    view = opened.view()
    left = sample_rect(opened, opened.model().index(0, 0)).topLeft()
    for place in range(len(STATES)):
        at = left + QPoint(place * STATE_STEP + 8, 8)
        event = QHelpEvent(QEvent.Type.ToolTip, at, view.viewport().mapToGlobal(at))
        QApplication.sendEvent(view.viewport(), event)
    assert said == [
        "Turns the layer on or off.",
        "Freezes or thaws the layer.",
        "Locks or unlocks the layer.",
    ]


def test_most_changes_leave_the_rows_as_they_are(window: MainWindow) -> None:
    document = drawing(window)
    lists = (layer_control(window), linetype_control(window), lineweight_control(window))
    filled: list[str] = []
    for control in lists:
        control.model().rowsInserted.connect(lambda *_: filled.append("rows"))
    window.session.report(document, document.add_line((0, 0), (1, 0))[1])
    walls = layer_id(window, "Walls")
    window.session.edit(document, lambda d: d.set_layer_locked(walls, True))
    assert filled == []
    window.session.report(document, document.create_layer("New")[1])
    assert filled and layer_control(window).findText("New") >= 0
