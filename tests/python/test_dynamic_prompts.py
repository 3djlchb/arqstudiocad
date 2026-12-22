"""Dynamic Input's prompts (ADR 0062 delivery 3): the command's prompt
beside the cursor, with the fields or alone, the Down arrow's menu of
options, DYNPROMPT, and the drafting tooltips' size and transparency."""

from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

import pytest
from PySide6.QtCore import QEvent, QPoint, QSettings, Qt
from PySide6.QtGui import QFont, QImage, QKeyEvent, QPainter, QPalette
from PySide6.QtWidgets import QApplication, QDialog
from pytestqt.qtbot import QtBot
from test_dynamic_input import keys
from test_point_input import history, mouse, plan
from ui_fakes import QuietUi

from arqstudiocad.commands import (
    Background,
    Command,
    CommandContext,
    CommandScript,
    Option,
    Prompt,
)
from arqstudiocad.core import CadUnits
from arqstudiocad.dynamic_input import DynamicInput
from arqstudiocad.ui.drafting_settings_dialog import DraftingSettingsDialog
from arqstudiocad.ui.main_window import DYNPROMPT_SETTING, MainWindow, saved_dynamic_input
from arqstudiocad.ui.overlay import (
    Fill,
    Label,
    Overlay,
    Picture,
    Polygon,
    paint,
    sized_font,
    to_core,
)
from arqstudiocad.ui.pointer_fields import PromptTip, TooltipLook, _clear_of, dynamic_input_items
from arqstudiocad.ui.tooltip_appearance_dialog import TooltipAppearanceDialog
from arqstudiocad.ui.viewport import Viewport

VIEW = (800.0, 600.0)


# The settings


def test_the_settings_at_first_and_their_ranges() -> None:
    settings = DynamicInput()
    assert (settings.prompt, settings.tooltips, settings.size, settings.transparency) == (
        1,
        1,
        0,
        0,
    )
    assert settings.prompts
    assert not replace(settings, prompt=0).prompts
    assert not settings.switched(False).prompts, "off with Dynamic Input, as AutoCAD's"
    for wrong in (
        {"prompt": 2},
        {"tooltips": -1},
        {"size": 7},
        {"size": -4},
        {"transparency": 101},
        {"transparency": -1},
    ):
        with pytest.raises(ValueError):
            DynamicInput(**wrong)


def test_a_prompt_s_tip_has_its_default_and_not_its_options() -> None:
    options = (Option("D", "Diameter"),)
    assert Prompt("Radius", "distance", options, value=2.5).tip(CadUnits()) == "Radius <2.5000>"
    assert Prompt("Next point", "point", options).tip() == "Next point"


# Drawn


def drawn(
    tip: PromptTip, anchor: tuple[float, float] = (100.0, 100.0), size: int = 0, seen: int = 0
) -> tuple[Overlay, tuple[float, float, float, float]]:
    out = Overlay()
    box = dynamic_input_items(
        out, TooltipLook(QFont(), QPalette(), size, seen), anchor, VIEW, prompt=tip
    )
    assert box is not None
    return out, box


def test_the_arrow_only_with_options(qapp: QApplication) -> None:
    with_options, wide = drawn(PromptTip("Next point", options=True))
    without, narrow = drawn(PromptTip("Next point"))
    arrows = [item for item in with_options.items if isinstance(item, Polygon)]
    assert len(arrows) == 1 and wide[2] > narrow[2], "room for the arrow"
    assert all(wide[0] < x < wide[0] + wide[2] for x, _ in arrows[0].points)
    assert not any(isinstance(item, Polygon) for item in without.items)


def test_a_long_prompt_is_cut_to_the_view_from_its_start(qapp: QApplication) -> None:
    out, box = drawn(PromptTip("Specify " * 80, options=True), (790.0, 300.0))
    assert box[0] >= 0 and box[0] + box[2] <= VIEW[0]
    assert out.labels[0].text.startswith("Specify") and out.labels[0].text.endswith("…")


def test_the_prompt_takes_the_corner_of_the_cursor_the_fields_leave() -> None:
    size, cursor = (100.0, 20.0), (400.0, 300.0)
    right = _clear_of([], size, cursor, VIEW)
    assert right[0] > 400 and right[1] < 300
    left = _clear_of([right], size, cursor, VIEW)
    assert left[0] + left[2] < 400 and left[1] < 300
    low = _clear_of([right, left], size, cursor, VIEW)
    assert low[0] + low[2] < 400 and low[1] > 300
    assert _clear_of([(0.0, 0.0, *VIEW)], size, cursor, VIEW) == right, "no room anywhere"


def test_the_size_and_the_transparency(qapp: QApplication) -> None:
    plain, box = drawn(PromptTip("Next point"))
    large, larger = drawn(PromptTip("Next point"), size=6, seen=40)
    assert larger[2] > box[2] and larger[3] > box[3]
    assert large.labels[0].size == 6 and plain.labels[0].size == 0
    fills = [next(i for i in out.items if isinstance(i, Fill)) for out in (plain, large)]
    assert fills[1].color[3] == round(fills[0].color[3] * 0.6)
    assert large.labels[0].color == plain.labels[0].color, "the text stays opaque"


def test_a_sized_label_on_the_cpu_and_the_gpu(qapp: QApplication) -> None:
    font = QFont()
    pixels = QFont()
    pixels.setPixelSize(12)
    assert sized_font(font, 6).pointSizeF() == font.pointSizeF() + 6
    assert sized_font(pixels, 3).pixelSize() == 16 and sized_font(pixels, -6).pixelSize() == 7

    def rows(*sizes: int) -> list[int]:
        """How many rows of pixels each label, one over another, inks."""
        image = QImage(200, 60 * len(sizes), QImage.Format.Format_RGB32)
        image.fill(Qt.GlobalColor.white)
        painter = QPainter(image)
        black = (0, 0, 0, 255)
        labels = [Label((5.0, 60.0 * i + 40.0), "HHHH", black, n) for i, n in enumerate(sizes)]
        paint(painter, Overlay(labels=labels))
        painter.end()
        inked = [
            any(image.pixelColor(x, y).lightness() < 128 for x in range(200))
            for y in range(image.height())
        ]
        return [sum(inked[60 * i : 60 * (i + 1)]) for i in range(len(sizes))]

    plain, large, after = rows(0, 6, 0)
    assert large > plain > 0 and after == plain, "each label at its own size"

    def gpu(size: int) -> tuple[int, int]:
        overlay = Overlay(labels=[Label((5.0, 40.0), "HHHH", (0, 0, 0, 255), size)])
        ((_, _, width, height, _),) = to_core(overlay, font, 1.0)[1]
        return width, height

    assert gpu(6)[0] > gpu(0)[0] and gpu(6)[1] > gpu(0)[1]


# In the window


@pytest.fixture
def window(qtbot: QtBot) -> MainWindow:
    ui = QuietUi()
    w = MainWindow(ui=ui)
    ui.view_for = w.viewport_for
    qtbot.addWidget(w)
    w.resize(1100, 900)
    w.show()
    qtbot.waitExposed(w)
    return w


OPTIONS = (Option("C", "Close"), Option("U", "Undo & redo"))


def script_of(*prompts: Callable[[CommandContext], Prompt]) -> Callable[..., CommandScript]:
    def script(ctx: CommandContext) -> CommandScript:
        for prompt in prompts:
            answer = yield prompt(ctx)
            ctx.message(f"got {answer}")

    return script


def asking(window: MainWindow, tmp_path: Path, script: Callable[..., CommandScript]) -> Viewport:
    viewport = plan(window, tmp_path)
    window.drafting_bar.osnap_action.trigger()
    window.drafting_bar.polar_action.setChecked(False)
    window.runner.registry.register(Command("ASK", script))
    window.runner.execute("ASK")
    mouse(viewport, QEvent.Type.MouseMove, (60.0, 40.0))
    return viewport


def texts(viewport: Viewport) -> list[str]:
    return [label.text for label in viewport.overlay().labels]


def down(viewport: Viewport, modifiers: Qt.KeyboardModifier) -> None:
    event = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Down, modifiers)
    QApplication.sendEvent(viewport, event)


NONE = Qt.KeyboardModifier.NoModifier


def test_the_prompt_shows_with_the_fields_and_goes_with_the_command(
    window: MainWindow, tmp_path: Path
) -> None:
    viewport = asking(window, tmp_path, script_of(lambda c: c.point("First corner")))
    shown = viewport.overlay()
    found = {label.text: label.at for label in shown.labels}
    assert "First corner" in found
    fields = [at for text, at in found.items() if text.startswith(("60.", "40.", "59.", "39."))]
    assert len(fields) == 2 and all(found["First corner"][0] < at[0] for at in fields)
    assert {at[1] for at in fields} == {found["First corner"][1]}, "in one row"
    window.session.drafting.set_dynamic_input(DynamicInput(prompt=0))
    assert "First corner" not in texts(viewport)
    window.session.drafting.set_dynamic_input(DynamicInput(mode=-3))
    assert "First corner" not in texts(viewport)
    window.session.drafting.set_dynamic_input(DynamicInput())
    assert "First corner" in texts(viewport)
    window.runner.cancel()
    assert "First corner" not in texts(viewport) and viewport.prompt_tip is None


def test_the_prompt_is_over_the_view_cube(window: MainWindow, tmp_path: Path) -> None:
    viewport = asking(window, tmp_path, script_of(lambda c: c.point("First corner")))
    shown = viewport.overlay()
    box = viewport._prompt_box
    assert box is not None
    last = max(i for i, item in enumerate(shown.items) if isinstance(item, Picture))
    mine = next(i for i, item in enumerate(shown.items) if getattr(item, "min", None) == box[:2])
    assert mine > last, "its background over the cube's, as its text is"


def test_it_shows_at_prompts_without_fields(window: MainWindow, tmp_path: Path) -> None:
    viewport = asking(
        window,
        tmp_path,
        script_of(
            lambda c: Prompt("Select objects", "select"),
            lambda c: Prompt("Enter a name", "text"),
            lambda c: c.number("Enter the number", default=4),
        ),
    )
    assert "Select objects" in texts(viewport)
    window.runner.execute("")
    assert "Enter a name" in texts(viewport)
    window.runner.execute("door")
    assert "Enter the number <4>" in texts(viewport)
    QApplication.sendEvent(viewport, QEvent(QEvent.Type.Leave))
    assert "Enter the number <4>" not in texts(viewport), "no cursor, nothing beside it"


def test_on_the_band_the_prompt_is_clear_of_the_fields(window: MainWindow, tmp_path: Path) -> None:
    viewport = asking(
        window, tmp_path, script_of(lambda c: c.point("Next point", base=(10.0, 10.0)))
    )
    for to in ((60.0, 40.0), (60.0, 5.0), (30.0, 60.0), (90.0, 10.0)):
        mouse(viewport, QEvent.Type.MouseMove, to)
        shown = viewport.overlay()
        assert "Next point" in [label.text for label in shown.labels]
        height = TooltipLook(viewport.font(), viewport.palette()).metrics.height()
        boxes = [
            (*item.min, *item.max)
            for item in shown.items
            if isinstance(item, Fill) and item.max[1] - item.min[1] == pytest.approx(height + 6)
        ]
        assert len(boxes) == 3
        for i, a in enumerate(boxes):
            for b in boxes[i + 1 :]:
                apart = a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1]
                assert apart, to


def test_down_opens_the_options_and_one_chosen_answers(window: MainWindow, tmp_path: Path) -> None:
    ask = script_of(lambda c: c.point("Next point", options=list(OPTIONS)))
    viewport = asking(window, tmp_path, ask)
    viewport.overlay()
    down(viewport, Qt.KeyboardModifier.ControlModifier)
    assert window.prompt_menu is None
    down(viewport, Qt.KeyboardModifier.KeypadModifier)
    menu = window.prompt_menu
    assert menu is not None and menu.isVisible()
    assert [a.text() for a in menu.actions()] == ["Close(C)", "Undo && redo(U)"]
    assert menu.activeAction() is menu.actions()[0], "Enter takes the first"
    box = viewport._prompt_box
    assert box is not None
    assert menu.pos() == viewport.mapToGlobal(QPoint(round(box[0]), round(box[1] + box[3])))
    menu.actions()[1].trigger()
    assert history(window)[-1] == "got U"
    assert any(line.endswith("U") and "Next point" in line for line in history(window))
    menu.close()


def test_the_default_option_is_current_and_a_stale_menu_answers_nothing(
    window: MainWindow, tmp_path: Path
) -> None:
    ask = script_of(lambda c: Prompt("Enter an option", "option", OPTIONS, default="U"))
    viewport = asking(window, tmp_path, ask)
    down(viewport, NONE)
    menu = window.prompt_menu
    assert menu is not None and menu.activeAction() is menu.actions()[1]
    window.runner.cancel()
    before = history(window)
    menu.actions()[0].trigger()
    assert history(window) == before, "the prompt had ended"
    menu.close()


@pytest.mark.parametrize("options", [True, False])
def test_down_does_nothing_without_the_prompt_or_options(
    window: MainWindow, qtbot: QtBot, tmp_path: Path, options: bool
) -> None:
    given = list(OPTIONS) if options else []
    viewport = asking(window, tmp_path, script_of(lambda c: c.point("Next", options=given)))
    if options:
        window.session.drafting.set_dynamic_input(DynamicInput(prompt=0))
    with qtbot.assertNotEmitted(viewport.options_requested):
        down(viewport, NONE)
    assert window.prompt_menu is None


def test_the_prompt_goes_while_work_is_done(window: MainWindow, tmp_path: Path) -> None:
    seen: list[object] = []

    def work(ctx: CommandContext) -> CommandScript:
        yield ctx.point("Where")
        yield Background(lambda: seen.append(viewport.prompt_tip), "Working")
        yield ctx.point("Then")

    window.runner.context.worker = None  # at once, in this thread
    viewport = asking(window, tmp_path, work)
    assert viewport.prompt_tip == PromptTip("Where")
    keys(viewport, "1,1\n")
    assert seen == [None] and viewport.prompt_tip == PromptTip("Then")


def test_a_snap_s_tooltip_takes_the_look_as_dyntooltips_says(
    window: MainWindow, tmp_path: Path
) -> None:
    viewport = asking(window, tmp_path, script_of(lambda c: c.point("Point")))
    window.drafting_bar.osnap_action.trigger()
    mouse(viewport, QEvent.Type.MouseMove, (99.7, 0.3))

    def sizes() -> dict[str, int]:
        return {label.text: label.size for label in viewport.overlay().labels}

    window.session.drafting.set_dynamic_input(DynamicInput(size=4))
    assert sizes()["Endpoint"] == 4 and sizes()["Point"] == 4
    window.session.drafting.set_dynamic_input(DynamicInput(size=4, tooltips=0))
    assert sizes()["Endpoint"] == 0 and sizes()["Point"] == 4


def test_the_commands(window: MainWindow) -> None:
    drafting = window.session.drafting
    for name, value, wrong in (
        ("DYNPROMPT", "0", "2"),
        ("DYNTOOLTIPS", "0", "2"),
        ("TOOLTIPSIZE", "-3", "7"),
        ("TOOLTIPTRANSPARENCY", "50", "101"),
    ):
        window.runner.execute(name)
        window.runner.execute(wrong)
        assert window.runner.active == name and f"{name} is" in " ".join(history(window)[-3:])
        window.runner.execute(value)
        assert window.runner.active is None
    assert drafting.dynamic_input == DynamicInput(prompt=0, tooltips=0, size=-3, transparency=50)


def test_the_settings_are_kept(qtbot: QtBot, tmp_path: Path) -> None:
    settings = QSettings(str(tmp_path / "s.ini"), QSettings.Format.IniFormat)
    chosen = DynamicInput(prompt=0, tooltips=0, size=2, transparency=30)
    first = MainWindow(ui=QuietUi(), settings=settings)
    first.session.drafting.set_dynamic_input(chosen)
    first.close()
    assert saved_dynamic_input(settings) == chosen
    settings.setValue(DYNPROMPT_SETTING, 9)
    assert saved_dynamic_input(settings) == replace(chosen, prompt=1)


def test_the_tab_and_the_appearance_dialog(
    window: MainWindow, monkeypatch: pytest.MonkeyPatch
) -> None:
    drafting = window.session.drafting

    def accept(dialog: TooltipAppearanceDialog) -> int:
        assert dialog.size_box.value() == 0 and dialog.all_button.isChecked()
        dialog.size_box.setValue(3)
        dialog.transparency_box.setValue(25)
        dialog.own_button.setChecked(True)
        assert dialog.preview.size_step == 3 and dialog.preview.transparency == 25
        assert not dialog.preview.grab().isNull()
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(TooltipAppearanceDialog, "exec", accept)
    dialog = DraftingSettingsDialog(drafting, window, "dynamic_input")
    page = dialog.dynamic_input_page
    page.prompt_box.setChecked(False)
    page.appearance_button.click()
    assert drafting.dynamic_input == DynamicInput(), "with the dialog's OK, not before"
    dialog.accept()
    assert drafting.dynamic_input == DynamicInput(prompt=0, tooltips=0, size=3, transparency=25)

    def cancel(dialog: TooltipAppearanceDialog) -> int:
        dialog.size_box.setValue(-1)
        return QDialog.DialogCode.Rejected

    monkeypatch.setattr(TooltipAppearanceDialog, "exec", cancel)
    dialog = DraftingSettingsDialog(drafting, window, "dynamic_input")
    dialog.dynamic_input_page.appearance_button.click()
    dialog.accept()
    assert drafting.dynamic_input.size == 3
