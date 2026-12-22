"""Dynamic Input's pointer input (ADR 0062 delivery 1): its settings
(DYNMODE, DYNPICOORDS, DYNPIFORMAT), the fields beside the cursor as typed,
the answer the command line is given, F12 and the status bar's DYN, the
commands, the Drafting Settings tab, and what is kept for the next
session."""

import math
from pathlib import Path

import pytest
from PySide6.QtCore import QEvent, QSettings, Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QApplication
from pytestqt.qtbot import QtBot
from test_point_input import history, mouse, plan
from ui_fakes import QuietUi

from arqstudiocad.commands import Command, CommandContext, CommandScript
from arqstudiocad.core import CadUnits
from arqstudiocad.dynamic_input import (
    DIMENSIONAL,
    POINTER,
    DynamicInput,
    PointerInput,
    exact_values,
    live_values,
)
from arqstudiocad.points import parse_point
from arqstudiocad.ui.drafting_settings_dialog import DraftingSettingsDialog
from arqstudiocad.ui.main_window import (
    DYNMODE_SETTING,
    DYNPICOORDS_SETTING,
    DYNPIFORMAT_SETTING,
    MainWindow,
    saved_dynamic_input,
)
from arqstudiocad.ui.overlay import Fill, Label, Stroke
from arqstudiocad.ui.pointer_fields import FIELD_OFFSET, field_boxes, field_texts
from arqstudiocad.ui.viewport import Viewport

#: The settings at first: on, next points relative and polar.
DEFAULT = DynamicInput()
CARTESIAN = DynamicInput(format=1)
ABSOLUTE = DynamicInput(coords=1)


def typed(pointer: PointerInput, keys: str) -> PointerInput:
    """``keys`` typed, ``\\t`` Tab and ``\\b`` Shift+Tab."""
    for key in keys:
        if key == "\t":
            pointer.tab(1)
        elif key == "\b":
            pointer.tab(-1)
        else:
            assert pointer.type(key), key
    return pointer


# The settings


def test_the_settings_are_autocad_s_and_on_at_first() -> None:
    assert (DEFAULT.mode, DEFAULT.coords, DEFAULT.format) == (3, 0, 0)
    assert DEFAULT.on and DEFAULT.pointer
    assert not DynamicInput(mode=2).pointer, "dimensional input alone"
    assert DynamicInput(mode=1).pointer
    assert not DynamicInput(mode=-3).on and not DynamicInput(mode=-3).pointer
    for wrong in ({"mode": 4}, {"mode": -4}, {"coords": 2}, {"format": -1}):
        with pytest.raises(ValueError):
            DynamicInput(**wrong)


def test_f12_off_remembers_the_parts_and_on_brings_them_back() -> None:
    off = DynamicInput(mode=1).switched(False)
    assert off.mode == -1 and not off.on
    assert off.switched(True).mode == 1, "pointer input alone, as it was"
    assert DynamicInput(mode=0).switched(True).mode == 3, "from 0, every part"
    assert DEFAULT.switched(True) is DEFAULT


def test_the_tab_s_check_boxes_set_the_parts() -> None:
    assert DEFAULT.with_part(POINTER, False).mode == 2
    assert DEFAULT.with_part(DIMENSIONAL, False).mode == 1
    assert DynamicInput(mode=2).with_part(POINTER, True).mode == 3
    assert DynamicInput(mode=-2).with_part(POINTER, True).mode == -3, "still off"
    assert DynamicInput(mode=1).with_part(POINTER, False).mode == 0


# The fields as typed


def test_the_first_point_is_x_and_y_absolute() -> None:
    pointer = PointerInput(DEFAULT, first=True)
    assert pointer.kinds == ("x", "y") and not pointer.relative
    assert typed(pointer, "10,15").answer(("0", "0")) == "10,15"
    for locked in ("10\t", "10,"):
        only_x = typed(PointerInput(DEFAULT, first=True), locked)
        assert only_x.answer(("3", "4")) == "10,4", "X locked: Y where the cursor is"
        assert only_x.locked == [True, False]


@pytest.mark.parametrize("settings", [DEFAULT, CARTESIAN, ABSOLUTE])
@pytest.mark.parametrize("first", [True, False])
@pytest.mark.parametrize("alone", ["3P", "2P", "5", "2'6"])
def test_one_value_alone_is_sent_as_typed(settings: DynamicInput, first: bool, alone: str) -> None:
    assert typed(PointerInput(settings, first), alone).answer(("8", "9")) == alone


@pytest.mark.parametrize(
    "units",
    [
        CadUnits(length_type=length, angle_type=angle, clockwise=clockwise, angle_base=base)  # type: ignore[arg-type]
        for length, angle in (
            ("decimal", "decimal_degrees"),
            ("scientific", "deg_min_sec"),
            ("engineering", "grads"),
            ("architectural", "radians"),
            ("fractional", "surveyor"),
        )
        for clockwise, base in ((False, 0.0), (True, math.pi / 2))
    ],
)
def test_the_cursor_s_value_is_exact_in_the_answer(units: CadUnits) -> None:
    """Not the four decimals shown: read back by the command line's parser,
    it is the point under the cursor, whatever the units."""
    base, point = (500000.0, 4500000.0), (500000.0 + 1 / 3, 4500000.0 - 2 / 7)
    for settings in (DEFAULT, CARTESIAN, ABSOLUTE):
        pointer = PointerInput(settings, first=False)
        live = exact_values(pointer, point, base, units)
        pointer.texts[0], pointer.locked[0] = live[0], True
        assert parse_point(pointer.answer(live), base, units=units) == pytest.approx(
            point, rel=0, abs=5e-9
        ), settings


def test_a_next_point_is_relative_and_polar_at_first() -> None:
    pointer = PointerInput(DEFAULT, first=False)
    assert pointer.kinds == ("distance", "angle") and pointer.relative
    assert typed(pointer, "5<30").answer(("1", "2")) == "@5<30"
    tabbed = typed(PointerInput(DEFAULT, first=False), "5\t30")
    assert tabbed.answer(("1", "2")) == "@5<30", "Tab to the angle as <"
    alone = typed(PointerInput(DEFAULT, first=False), "12")
    assert alone.answer(("1", "2")) == "12", "a distance alone: toward the cursor"
    locked = typed(PointerInput(DEFAULT, first=False), "12\t")
    assert locked.answer(("1", "45")) == "@12<45", "locked: the angle shown"
    angle = typed(PointerInput(DEFAULT, first=False), "\t")
    assert not angle.typing, "Tab with nothing typed is the snaps'"


def test_a_comma_turns_polar_fields_cartesian_and_a_third_value_is_z() -> None:
    pointer = typed(PointerInput(DEFAULT, first=False), "3,4")
    assert pointer.kinds == ("x", "y") and pointer.answer(("0", "0")) == "@3,4"
    z = typed(PointerInput(DEFAULT, first=False), "3,4,5")
    assert z.kinds == ("x", "y", "z") and z.answer(("0", "0")) == "@3,4,5"
    back = typed(PointerInput(CARTESIAN, first=False), "3<45")
    assert back.kinds == ("distance", "angle") and back.answer(("0", "0")) == "@3<45"


def test_the_settings_and_the_prefixes_say_relative_or_absolute() -> None:
    assert typed(PointerInput(CARTESIAN, first=False), "3,4").answer(("0", "0")) == "@3,4"
    assert typed(PointerInput(ABSOLUTE, first=False), "3,4").answer(("0", "0")) == "3,4"
    assert typed(PointerInput(ABSOLUTE, first=False), "5<30").answer(("0", "0")) == "5<30"
    for prefix in "#*":
        pointer = typed(PointerInput(DEFAULT, first=False), prefix + "3,4")
        assert not pointer.relative and pointer.answer(("0", "0")) == prefix + "3,4"
    at = typed(PointerInput(ABSOLUTE, first=False), "@3,4")
    assert at.relative and at.answer(("0", "0")) == "@3,4"
    assert typed(PointerInput(DEFAULT, first=False), "@").answer(("0", "0")) == "@"
    assert typed(PointerInput(DEFAULT, first=True), "#3,4").answer(("0", "0")) == "#3,4"


def test_an_untyped_field_takes_the_cursor_s_value() -> None:
    angle_only = typed(PointerInput(DEFAULT, first=False), "\t")
    assert angle_only.index == 0, "nothing typed: Tab moved nothing"
    pointer = typed(PointerInput(CARTESIAN, first=False), "3\t")
    assert pointer.locked == [True, False] and pointer.index == 1
    assert pointer.answer(("9", "7")) == "@3,7", "X locked: Y where the cursor is"
    assert typed(PointerInput(CARTESIAN, first=False), "3").answer(("9", "7")) == "3", (
        "not locked: a distance toward the cursor"
    )
    y_only = typed(PointerInput(CARTESIAN, first=False), "3\t2\b")
    assert y_only.index == 0 and y_only.locked == [True, True]
    assert y_only.answer(("9", "7")) == "@3,2"


def test_tab_locks_and_shift_tab_goes_back() -> None:
    pointer = typed(PointerInput(DEFAULT, first=False), "5")
    assert pointer.tab(1) and pointer.locked == [True, False] and pointer.index == 1
    assert pointer.tab(1) and pointer.index == 0, "round again"
    assert pointer.tab(-1) and pointer.index == 1
    assert pointer.type("6") and pointer.texts == ["5", "6"]
    assert pointer.locked == [True, False], "being typed: not locked yet"


def test_only_a_number_or_a_prefix_starts_the_fields() -> None:
    pointer = PointerInput(DEFAULT, first=False)
    for key in ("C", "U", "E", " ", "", "<", ","):
        assert not pointer.type(key), f"{key!r}: an option or a snap, for the command line"
    assert not pointer.typing
    assert pointer.type("-") and pointer.type("1") and pointer.type("'"), "feet and inches"
    assert pointer.type("d"), "once started, the drawing's units are typed"
    assert pointer.texts[0] == "-1'd"


def test_backspace_edits_goes_back_and_clears_the_prefix() -> None:
    pointer = typed(PointerInput(CARTESIAN, first=False), "#3,4,5")
    assert pointer.backspace() and pointer.texts[2] == ""
    assert pointer.backspace() and pointer.kinds == ("x", "y"), "Z gone"
    assert pointer.backspace() and pointer.texts == ["3", ""]
    assert pointer.backspace() and pointer.index == 0
    assert pointer.backspace() and pointer.texts == ["", ""]
    assert pointer.prefix == "#" and pointer.backspace() and not pointer.typing
    assert not pointer.backspace(), "nothing typed: the command line's"


def test_the_cursor_s_values_in_the_drawing_s_units() -> None:
    units = CadUnits(length_precision=2)
    polar = PointerInput(DEFAULT, first=False)
    assert live_values(polar, (13.0, 14.0), (10.0, 10.0), units) == ("5.00", "53")
    cartesian = PointerInput(CARTESIAN, first=False)
    assert live_values(cartesian, (13.0, 14.0), (10.0, 10.0), units) == ("3.00", "4.00")
    absolute = PointerInput(ABSOLUTE, first=False)
    distance, _ = live_values(absolute, (3.0, 4.0), (10.0, 10.0), units)
    assert distance == "5.00", "from the origin"
    first = PointerInput(DEFAULT, first=True)
    assert live_values(first, (13.0, 14.0), None, units) == ("13.00", "14.00")
    feet = CadUnits(length_type="architectural", length_precision=0)
    assert live_values(cartesian, (28.0, 10.0), (10.0, 10.0), feet)[0] == "1'-6\""


def test_the_fields_show_what_is_typed_or_the_cursor() -> None:
    pointer = PointerInput(DEFAULT, first=False)
    assert field_texts(pointer, ("5.0000", "30"), degrees=True) == ["5.0000", "30°"]
    typed(pointer, "@7")
    assert field_texts(pointer, ("5.0000", "30"), degrees=True) == ["@7", "30°"]
    assert field_texts(pointer, ("5.0000", "30"), degrees=False)[1] == "30"


def test_the_fields_sit_above_right_of_the_cursor_or_turn_at_the_edge() -> None:
    dx, dy = FIELD_OFFSET
    boxes = field_boxes([60.0, 50.0], 20.0, (100.0, 100.0), (800.0, 600.0))
    assert boxes[0] == (100.0 + dx, 100.0 - dy - 20.0, 60.0, 20.0)
    assert boxes[1][0] == pytest.approx(boxes[0][0] + 60.0 + 4.0), "side by side"
    turned = field_boxes([60.0, 50.0], 20.0, (790.0, 10.0), (800.0, 600.0))
    assert turned[1][0] + 50.0 <= 790.0, "left of the cursor at the right edge"
    assert turned[0][1] == 10.0 + dy, "below it at the top edge"


def test_settings_are_kept_and_a_wrong_one_is_as_at_first(tmp_path: Path) -> None:
    settings = QSettings(str(tmp_path / "s.ini"), QSettings.Format.IniFormat)
    assert saved_dynamic_input(settings) == DEFAULT
    settings.setValue(DYNMODE_SETTING, "-1")
    settings.setValue(DYNPICOORDS_SETTING, "1")
    settings.setValue(DYNPIFORMAT_SETTING, "7")
    assert saved_dynamic_input(settings) == DynamicInput(mode=-1, coords=1, format=0)
    settings.setValue(DYNMODE_SETTING, "lots")
    assert saved_dynamic_input(settings).mode == 3


# In the window


@pytest.fixture
def window(qtbot: QtBot) -> MainWindow:
    ui = QuietUi()
    w = MainWindow(ui=ui)
    ui.view_for = w.viewport_for
    qtbot.addWidget(w)
    w.resize(900, 600)
    w.show()
    qtbot.waitExposed(w)
    return w


def from_ten(ctx: CommandContext) -> CommandScript:
    """A test command: one point from (10, 10), and the point said."""
    point = yield ctx.point("Next point", base=(10.0, 10.0))
    ctx.message(f"got {point[0]:.6g},{point[1]:.6g}")


def keys(viewport: Viewport, text: str) -> None:
    """``text`` typed in the viewport, ``\\t`` Tab, ``\\n`` Enter, ``\\x08``
    Backspace."""
    for ch in text:
        if ch == "\n":
            key, sent = Qt.Key.Key_Return, "\r"
        elif ch == "\t":
            key, sent = Qt.Key.Key_Tab, "\t"
        elif ch == "\x08":
            key, sent = Qt.Key.Key_Backspace, "\x08"
        else:
            key, sent = Qt.Key.Key_unknown, ch
        event = QKeyEvent(QEvent.Type.KeyPress, key, Qt.KeyboardModifier.NoModifier, sent)
        QApplication.sendEvent(viewport, event)


def got(window: MainWindow) -> tuple[float, float]:
    line = next(line for line in reversed(history(window)) if line.startswith("got "))
    x, y = (float(v) for v in line.removeprefix("got ").split(","))
    return x, y


def asking(window: MainWindow, tmp_path: Path) -> Viewport:
    viewport = plan(window, tmp_path)
    window.drafting_bar.osnap_action.trigger()  # off: the cursor is the point
    window.runner.registry.register(Command("FROMTEN", from_ten))
    window.runner.execute("FROMTEN")
    mouse(viewport, QEvent.Type.MouseMove, (10.0, 40.0))  # straight up from (10,10)
    return viewport


def test_typing_beside_the_cursor_answers_relative_and_shows_in_the_history(
    window: MainWindow, tmp_path: Path
) -> None:
    viewport = asking(window, tmp_path)
    keys(viewport, "5,0")
    pointer = viewport.pointer_input
    assert pointer is not None and pointer.texts == ["5", "0"]
    assert window.command_window.input.text() == "", "not typed on the command line"
    keys(viewport, "\n")
    assert got(window) == pytest.approx((15.0, 10.0)), "@5,0 from (10,10)"
    assert history(window)[-2].endswith(" @5,0"), "the command line shows the answer"


def test_a_polar_point_and_a_distance_alone(window: MainWindow, tmp_path: Path) -> None:
    viewport = asking(window, tmp_path)
    keys(viewport, "10<90\n")
    assert got(window) == pytest.approx((10.0, 20.0), abs=1e-9)
    window.runner.execute("FROMTEN")
    mouse(viewport, QEvent.Type.MouseMove, (40.0, 10.0))  # to the right
    keys(viewport, "7\n")
    assert got(window) == pytest.approx((17.0, 10.0), abs=1e-9), "toward the cursor"


def test_tab_locks_the_distance_and_the_cursor_gives_the_angle(
    window: MainWindow, tmp_path: Path
) -> None:
    viewport = asking(window, tmp_path)
    keys(viewport, "3\t")
    pointer = viewport.pointer_input
    assert pointer is not None and pointer.locked == [True, False] and pointer.index == 1
    labels = [item.text for item in viewport.overlay().labels]
    assert "3" in labels and "90°" in labels, "the angle where the cursor is"
    padlocks = [item for item in viewport.overlay().items if isinstance(item, Stroke)]
    assert any(len(item.points) == 5 for item in padlocks), "the locked field's padlock"
    keys(viewport, "\n")
    assert got(window) == pytest.approx((10.0, 13.0), abs=1e-9)


def test_an_option_that_starts_with_a_number(window: MainWindow, tmp_path: Path) -> None:
    viewport = plan(window, tmp_path)
    window.runner.execute("CIRCLE")
    mouse(viewport, QEvent.Type.MouseMove, (33.0, 21.0))
    keys(viewport, "3P\n")
    assert history(window)[-1].endswith(" 3P"), "the option, not X with the cursor's Y"
    assert "first point" in window.command_window.prompt.text().lower()


def test_a_reference_length_typed_without_a_base(window: MainWindow, tmp_path: Path) -> None:
    """A distance prompt with no last point takes the number, not a point."""

    def reference(ctx: CommandContext) -> CommandScript:
        value = yield ctx.distance("Reference length", None)
        ctx.message(f"length {value}")

    viewport = plan(window, tmp_path)
    window.runner.registry.register(Command("REFLENGTH", reference))
    window.runner.execute("REFLENGTH")
    mouse(viewport, QEvent.Type.MouseMove, (33.0, 21.0))
    keys(viewport, "7\n")
    assert history(window)[-1] == "length 7.0"


def test_a_locked_x_keeps_the_snapped_y_exactly(window: MainWindow, tmp_path: Path) -> None:
    window.session.drafting.set_dynamic_input(DynamicInput(mode=1, coords=1, format=1))
    viewport = plan(window, tmp_path)
    for line in ("LINE", "20,0.3333333333333333", "30,50", ""):
        window.runner.execute(line)
    found: list[tuple[float, float]] = []

    def take(ctx: CommandContext) -> CommandScript:
        found.append((yield ctx.point("Next point", base=(10.0, 10.0))))

    window.runner.registry.register(Command("TAKE", take))
    window.runner.execute("TAKE")
    mouse(viewport, QEvent.Type.MouseMove, (20.2, 1.0))
    assert viewport.target == (20.0, 1 / 3), "snapped to the line's end"
    keys(viewport, "3\t\n")
    assert found == [(3.0, 1 / 3)]


def test_hash_makes_a_next_point_absolute(window: MainWindow, tmp_path: Path) -> None:
    viewport = asking(window, tmp_path)
    keys(viewport, "#3,4\n")
    assert got(window) == pytest.approx((3.0, 4.0))


def test_absolute_coordinates_as_the_setting_says(window: MainWindow, tmp_path: Path) -> None:
    window.session.drafting.set_dynamic_input(DynamicInput(coords=1, format=1))
    viewport = asking(window, tmp_path)
    keys(viewport, "3,4\n")
    assert got(window) == pytest.approx((3.0, 4.0))


def test_the_fields_show_the_cursor_s_values_at_rest(window: MainWindow, tmp_path: Path) -> None:
    viewport = asking(window, tmp_path)
    overlay = viewport.overlay()
    labels = [item.text for item in overlay.labels if isinstance(item, Label)]
    assert "30.0000" in labels and "90°" in labels, "distance and angle from (10,10)"
    highlight = viewport.palette().highlight().color()
    fills = [item for item in overlay.items if isinstance(item, Fill)]
    assert any(
        item.color[:3] == (highlight.red(), highlight.green(), highlight.blue()) for item in fills
    ), "the current field in the selection colors"


def test_off_typing_goes_to_the_command_line_as_before(window: MainWindow, tmp_path: Path) -> None:
    window.dynamic_input_switch.action.trigger()  # F12's action: off
    assert window.session.drafting.dynamic_input.mode == -3
    viewport = asking(window, tmp_path)
    assert viewport.pointer_input is None
    keys(viewport, "3,4")
    assert window.command_window.input.text() == "3,4"
    keys(viewport, "\n")
    assert got(window) == pytest.approx((3.0, 4.0)), "absolute, as the command line reads"
    labels = [item.text for item in viewport.overlay().labels]
    assert "90°" not in labels


def test_an_option_key_goes_to_the_command_line(window: MainWindow, tmp_path: Path) -> None:
    viewport = plan(window, tmp_path)
    window.runner.execute("LINE")
    keys(viewport, "0,0\n")
    keys(viewport, "C")
    assert window.command_window.input.text() == "C", "not a number: the command line's"
    pointer = viewport.pointer_input
    assert pointer is not None and not pointer.typing


def test_tab_with_nothing_typed_still_cycles_the_snaps(window: MainWindow, tmp_path: Path) -> None:
    viewport = asking(window, tmp_path)
    calls: list[int] = []

    def cycle(step: int = 1) -> bool:
        calls.append(step)
        return True

    viewport.cycle_snap = cycle  # type: ignore[method-assign]
    keys(viewport, "\t")
    assert calls == [1], "the snaps' Tab"
    keys(viewport, "5\t")
    assert calls == [1], "typing: the fields' Tab"


def test_backspace_and_esc_in_the_fields(window: MainWindow, tmp_path: Path) -> None:
    viewport = asking(window, tmp_path)
    keys(viewport, "12\x08")
    pointer = viewport.pointer_input
    assert pointer is not None and pointer.texts[0] == "1"
    QApplication.sendEvent(
        viewport,
        QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Escape, Qt.KeyboardModifier.NoModifier),
    )
    assert window.runner.active is None, "Esc cancels, as on the command line"
    assert viewport.pointer_input is None


def test_a_wrong_answer_is_said_and_the_fields_start_again(
    window: MainWindow, tmp_path: Path
) -> None:
    viewport = asking(window, tmp_path)
    keys(viewport, "5<x\n")
    assert window.runner.active is not None, "asked again"
    pointer = viewport.pointer_input
    assert pointer is not None and not pointer.typing


def test_a_z_on_the_xy_plane_is_dropped_and_said(window: MainWindow, tmp_path: Path) -> None:
    viewport = asking(window, tmp_path)
    keys(viewport, "1,2,3\n")
    assert got(window) == pytest.approx((11.0, 12.0))
    assert any("Z is ignored" in line for line in history(window))


def test_f12_the_status_bar_and_the_commands(window: MainWindow) -> None:
    switch = window.dynamic_input_switch
    assert switch.action.isChecked() and switch.action.shortcut().toString() == "F12"
    assert switch.action in window.actions(), "the window takes F12"
    switch.action.trigger()
    assert not window.session.drafting.dynamic_input.on and not switch.action.isChecked()
    window.runner.execute("DYNMODE")
    window.runner.execute("1")
    assert window.session.drafting.dynamic_input.mode == 1 and switch.action.isChecked()
    window.runner.execute("DYNMODE")
    window.runner.execute("5")
    assert window.runner.active is not None, "out of range: asked again"
    window.runner.cancel()
    window.runner.execute("DYNPICOORDS")
    window.runner.execute("1")
    window.runner.execute("DYNPIFORMAT")
    window.runner.execute("1")
    assert window.session.drafting.dynamic_input == DynamicInput(mode=1, coords=1, format=1)
    window.runner.execute("DYNPIFORMAT")
    window.runner.execute("2")
    assert any("DYNPIFORMAT is 0" in line for line in history(window))
    window.runner.cancel()


def test_the_window_keeps_the_settings(qtbot: QtBot, tmp_path: Path) -> None:
    settings = QSettings(str(tmp_path / "s.ini"), QSettings.Format.IniFormat)
    first = MainWindow(ui=QuietUi(), settings=settings)
    first.session.drafting.set_dynamic_input(DynamicInput(mode=-1, coords=1))
    first.close()
    second = MainWindow(ui=QuietUi(), settings=settings)
    assert second.session.drafting.dynamic_input == DynamicInput(mode=-1, coords=1)
    assert not second.dynamic_input_switch.action.isChecked()
    second.close()


def test_the_dynamic_input_tab(window: MainWindow) -> None:
    drafting = window.session.drafting
    dialog = DraftingSettingsDialog(drafting, window, "dynamic_input")
    page = dialog.dynamic_input_page
    assert dialog.tabs.currentWidget() is page
    assert dialog.tabs.tabText(dialog.tabs.indexOf(page)) == "Dynamic Input"
    assert page.pointer_box.isChecked() and page.polar_button.isChecked()
    assert page.relative_button.isChecked()
    assert page.dimension_box.isEnabled() and page.dimension_box.isChecked()
    assert page.prompt_box.isEnabled() and page.prompt_box.isChecked()
    page.cartesian_button.setChecked(True)
    page.absolute_button.setChecked(True)
    page.pointer_box.setChecked(False)
    assert not page.format_group.isEnabled()
    dialog.accept()
    assert drafting.dynamic_input == DynamicInput(mode=2, coords=1, format=1)
    dialog = DraftingSettingsDialog(drafting, window, "dynamic_input")
    assert not dialog.dynamic_input_page.pointer_box.isChecked()
    dialog.dynamic_input_page.dimension_box.setChecked(False)
    dialog.reject()
    assert drafting.dynamic_input.mode == 2, "Cancel leaves it"
    dialog = DraftingSettingsDialog(drafting, window, "dynamic_input")
    dialog.dynamic_input_page.pointer_box.setChecked(True)
    dialog.dynamic_input_page.dimension_box.setChecked(False)
    dialog.accept()
    assert drafting.dynamic_input.mode == 1


def test_the_switch_s_menu_opens_the_tab(
    window: MainWindow, monkeypatch: pytest.MonkeyPatch
) -> None:
    opened: list[str] = []
    monkeypatch.setattr(window, "show_drafting_settings", lambda tab="": opened.append(tab))
    window.dynamic_input_switch.settings_action.trigger()
    assert opened == ["dynamic_input"]


def test_live_values_angles_are_directions() -> None:
    """ANGBASE and ANGDIR turn the angle shown, as the command line reads
    it (ADR 0053)."""
    units = CadUnits(angle_base=math.pi / 2, clockwise=True)
    pointer = PointerInput(DEFAULT, first=False)
    _, angle = live_values(pointer, (11.0, 10.0), (10.0, 10.0), units)
    assert angle == "90", "east is 90 when north is 0 and clockwise"
