"""Configure Block Table (ADR 0069 D9, delivery 4c): the gear of Insert
Table, the window's fields, the table that is its preview with its grips and
pictures, the choice of a block, the user's templates, and BLOCKTABLE and a
double click on a picture over a table there is."""

import contextlib
from collections.abc import Callable, Iterator
from dataclasses import replace

import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, QSettings, Qt
from PySide6.QtGui import QHelpEvent, QKeyEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog, QToolTip, QWidget
from pytestqt.qtbot import QtBot
from test_block_table_setup import furnished, grouped
from test_block_tables import Blocks, rows_of
from test_budget_panel import furnish
from test_commands import Harness, harness
from test_insert_table_dialog import START
from ui_fakes import QuietUi

from arqstudiocad.block_table_setup import (
    OwnTemplates,
    blocks_in,
    changed,
    fields_of,
    with_free_column,
    without_field,
)
from arqstudiocad.block_tables import template_table
from arqstudiocad.core import CadBlockTable, CadDocument
from arqstudiocad.events import CommandCancelled, CommandFinished
from arqstudiocad.i18n import set_language
from arqstudiocad.ui import choose_block_dialog
from arqstudiocad.ui.block_table_dialog import OWN, BlockTableDialog, configure_block_table
from arqstudiocad.ui.block_table_view import COLUMN, HEIGHT, READ, WIDTH, Thing
from arqstudiocad.ui.choose_block_dialog import ChooseBlockDialog, choose_block
from arqstudiocad.ui.insert_table_dialog import InsertTableDialog
from arqstudiocad.ui.qt_services import BLOCK_TEMPLATES_SETTING, QtUiServices

BUDGET = template_table("budget")
LEFT = Qt.MouseButton.LeftButton
ACCEPTED, REJECTED = QDialog.DialogCode.Accepted, QDialog.DialogCode.Rejected


@pytest.fixture
def spanish() -> Iterator[None]:
    set_language("es")
    yield
    set_language("en")


def opened(
    qtbot: QtBot,
    document: CadDocument | None = None,
    config: CadBlockTable = BUDGET,
    own: OwnTemplates | None = None,
) -> BlockTableDialog:
    dialog = BlockTableDialog(document or furnished(), config, own or OwnTemplates())
    qtbot.addWidget(dialog)
    dialog.show()
    return dialog


def center(dialog: BlockTableDialog, thing: Thing) -> QPoint:
    return dict(dialog.view.grips())[thing].center().toPoint()


def drag(dialog: BlockTableDialog, thing: Thing, to: QPoint) -> None:
    """``thing`` carried by its grip to ``to``."""
    view = dialog.view
    QTest.mousePress(view, LEFT, pos=center(dialog, thing))
    QTest.mouseMove(view, to)
    QTest.mouseRelease(view, LEFT, pos=to)


def edge(dialog: BlockTableDialog, thing: Thing, after: bool = False) -> QPoint:
    """Just past the middle of ``thing``'s grip, or just before it."""
    box = dict(dialog.view.grips())[thing]
    by = 3 if after else -3
    point = box.center() + (QPointF(by, 0) if thing[0] == COLUMN else QPointF(0, by))
    return point.toPoint()


def shown_blocks(dialog: BlockTableDialog) -> list[str]:
    return blocks_in(dialog.view.rows)


# The gear.


def test_the_gear_of_insert_table_configures_what_it_places(
    qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    dialog = InsertTableDialog(furnished(), START)
    qtbot.addWidget(dialog)
    dialog.show()
    seen: list[tuple[CadBlockTable, str]] = []

    def configure(opened: BlockTableDialog) -> int:
        seen.append((opened.config, opened.template))
        opened.fields["supplier"].click()
        return ACCEPTED.value

    monkeypatch.setattr(BlockTableDialog, "exec", configure)
    dialog.configure.click()
    assert dialog.from_blocks.isChecked(), "the option is chosen with it"
    assert seen == [(BUDGET, "budget")]
    assert dialog.state().config == without_field(BUDGET, "supplier")
    assert "Supplier" not in [says for says, *_rest in dialog.preview.names()]
    # It opens again where it was left; cancelled, nothing changes.
    monkeypatch.setattr(BlockTableDialog, "exec", lambda self: REJECTED.value)
    before = dialog.state()
    dialog.configure.click()
    assert dialog.state() == before
    # A template chosen starts as it is.
    dialog.template.setCurrentIndex(1)
    dialog.template.activated.emit(1)
    assert (dialog.state().template, dialog.state().config) == ("legend", None)


def test_the_gear_is_small_and_explained(qtbot: QtBot) -> None:
    dialog = InsertTableDialog(furnished(), START)
    qtbot.addWidget(dialog)
    dialog.show()
    assert (dialog.configure.width(), dialog.configure.height()) == (30, 26)
    assert not dialog.configure.icon().isNull()
    assert dialog.configure.toolTip().startswith("Configure Block Table")


def test_an_own_template_saved_there_is_in_insert_table(
    qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    own = OwnTemplates()
    dialog = InsertTableDialog(furnished(), START, None, own)
    qtbot.addWidget(dialog)

    def save(opened: BlockTableDialog) -> int:
        opened.fields["code"].click()
        opened.title.setText("Mine")
        opened.title.textEdited.emit("Mine")
        opened.save.click()
        return ACCEPTED.value

    monkeypatch.setattr(BlockTableDialog, "exec", save)
    dialog.configure.click()
    assert dialog.template.currentText() == "Mine"
    mine = changed(without_field(BUDGET, "code"), title="Mine")
    assert (dialog.state().template, dialog.state().config) == (OWN + "Mine", mine)
    # Next time it opens at it, with what it holds.
    again = InsertTableDialog(
        furnished(), replace(START, from_blocks=True, template=OWN + "Mine"), None, own
    )
    qtbot.addWidget(again)
    assert again.state().config == mine
    gone = InsertTableDialog(
        furnished(), replace(START, from_blocks=True, template=OWN + "Gone"), None, own
    )
    qtbot.addWidget(gone)
    assert (gone.state().template, gone.state().config) == ("budget", None)


def test_the_templates_are_kept_in_the_settings(
    qtbot: QtBot, monkeypatch: pytest.MonkeyPatch, tmp_path: object
) -> None:
    settings = QSettings(f"{tmp_path}/s.ini", QSettings.Format.IniFormat)
    parent = QWidget()
    qtbot.addWidget(parent)

    def save(opened: BlockTableDialog) -> int:
        opened.save.click()
        return REJECTED.value

    monkeypatch.setattr(BlockTableDialog, "exec", save)
    document = furnished()
    table, _ = document.add_block_table((0, 0), BUDGET)
    ui = QtUiServices(parent, settings=settings)
    assert ui.configure_block_table(document, table, BUDGET) is None, "cancelled: it stays saved"
    settings.sync()
    text = str(
        QSettings(f"{tmp_path}/s.ini", QSettings.Format.IniFormat).value(BLOCK_TEMPLATES_SETTING)
    )
    assert OwnTemplates(text).tables == {"Budget": BUDGET}
    monkeypatch.setattr(BlockTableDialog, "exec", lambda self: ACCEPTED.value)
    assert ui.configure_block_table(document, table, BUDGET) == BUDGET
    assert QtUiServices(parent)._block_templates().tables == {}


# Its fields.


def test_it_opens_with_everything_the_table_is_made_of(qtbot: QtBot) -> None:
    dialog = opened(qtbot)
    assert dialog.windowTitle() == "Configure Block Table"
    ticked = [name for name, check in dialog.fields.items() if check.isChecked()]
    assert sorted(ticked) == sorted(fields_of(BUDGET))
    assert dialog.title.text() == "Budget"
    assert dialog.grouping.currentData() == "subcategories"
    assert (dialog.order.currentData(), dialog.costless.currentData()) == ("type", "apart")
    assert all(c.isChecked() for c in (dialog.headings, dialog.subtotals, dialog.total))
    assert [c.text().lower() for c in dialog.categories.things] == [  # type: ignore[attr-defined]
        *("mobiliario", "sanitarios", "no category")
    ]
    assert not dialog.out.isVisible() and not dialog.empty.isVisible()
    assert dialog.config == BUDGET


def test_ticks_put_fields_in_and_out_and_choose_them(qtbot: QtBot) -> None:
    dialog = opened(qtbot)
    dialog.fields["name"].click()
    assert "name" in fields_of(dialog.config) and dialog.view.picked == (COLUMN, "name")
    dialog.fields["name"].click()
    assert dialog.config == BUDGET
    for name in fields_of(BUDGET)[1:]:
        dialog.fields[name].click()
    dialog.fields["number"].click()
    assert fields_of(dialog.config) == ["number"] and dialog.fields["number"].isChecked()
    assert dialog.note.text() == "The table needs at least one field."
    assert not dialog.subtotals.isVisible() and not dialog.total.isVisible()
    dialog.fields["amount"].click()
    assert dialog.subtotals.isVisible() and "least" not in dialog.note.text()


def test_free_columns_come_and_go_with_their_tick(qtbot: QtBot) -> None:
    dialog = opened(qtbot)
    dialog.add_text.click()
    dialog.add_text.click()
    assert fields_of(dialog.config)[-2:] == ["text1", "text2"]
    assert dialog.heading.hasFocus() or not dialog.isActiveWindow()
    dialog.heading.setText("Finish")
    dialog.heading.textEdited.emit("Finish")
    qtbot.waitUntil(lambda: not dialog.typing.isActive())
    assert dialog.fields["text2"].text() == "Text: Finish"
    dialog.fields["text1"].click()
    assert "text1" not in dialog.fields and fields_of(dialog.config)[-1] == "text2"


def test_the_rows_are_grouped_and_ordered(qtbot: QtBot) -> None:
    dialog = opened(qtbot, config=changed(BUDGET, groups=["x"]))
    for choice, value, says in (
        (dialog.grouping, "none", lambda: (dialog.config.grouping, dialog.config.groups)),
        (dialog.costless, "with", lambda: dialog.config.costless),
        (dialog.order, "quantity", lambda: dialog.config.order),
        (dialog.order, "hand", lambda: (dialog.config.order, dialog.config.blocks)),
    ):
        before = shown_blocks(dialog)
        at = choice.findData(value)
        choice.setCurrentIndex(at)
        choice.activated.emit(at)
        expected = {"none": ("none", []), "hand": ("hand", before)}.get(value, value)
        assert says() == expected
    assert shown_blocks(dialog) == before, "by hand, as they were"
    assert not dialog.headings.isEnabled(), "there are no groups"
    for check, name in (
        (dialog.headings, "headings"),
        (dialog.subtotals, "subtotals"),
        (dialog.total, "total"),
    ):
        check.setEnabled(True)
        check.click()
        assert getattr(dialog.config, name) is False


def test_a_category_is_left_out_and_the_table_may_be_empty(qtbot: QtBot) -> None:
    dialog = opened(qtbot)
    ticks = list(dialog.categories.things)
    for tick in ticks:
        tick.click()  # type: ignore[attr-defined]
    assert dialog.categories.things == ticks, "the same ones, with their focus"
    assert shown_blocks(dialog) == [] and dialog.empty.isVisible()
    ticks[0].click()  # type: ignore[attr-defined]
    assert not dialog.empty.isVisible()


def test_the_sizes_are_in_the_drawing_s_units(qtbot: QtBot) -> None:
    dialog = opened(qtbot)
    dialog.view.pick((COLUMN, "picture"))
    dialog._show_bar()
    assert dialog.width_field.lineEdit().text() == "30"
    assert dialog.height_field.lineEdit().text() == "14" and dialog.turn.isVisible()
    for field, text in ((dialog.width_field, "45"), (dialog.height_field, "9")):
        field.lineEdit().setText(text)
        field.lineEdit().textEdited.emit(text)
    assert dialog.config.columns[2][2] == pytest.approx(10)
    assert dialog.config.picture == pytest.approx(2)
    qtbot.waitUntil(lambda: not dialog.typing.isActive())
    left, right = dialog.view.columns[2]
    assert right - left == pytest.approx(45)
    before = dialog.config
    for field, name in ((dialog.width_field, "Width"), (dialog.height_field, "Height")):
        for wrong in ("0", "x", ""):
            field.lineEdit().setText(wrong)
            field.lineEdit().textEdited.emit(wrong)
            assert dialog.note.text() == f"{name}: a number greater than 0."
            assert dialog.config == before
    dialog.turn.setCurrentIndex(1)
    dialog.turn.activated.emit(1)
    assert dialog.config.turn == 1
    dialog.view.pick((COLUMN, "code"))
    dialog._show_bar()
    assert not dialog.height_field.isVisible() and not dialog.turn.isVisible()


def test_the_table_is_drawn_once_when_the_typing_ends(
    qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    dialog = opened(qtbot)
    drawn: list[str] = []
    draw = dialog._draw

    def count(config: CadBlockTable) -> bool:
        drawn.append(config.title)
        return draw(config)

    monkeypatch.setattr(dialog, "_draw", count)
    for text in ("P", "Pl", "Plan"):
        dialog.title.textEdited.emit(text)
    assert dialog.config.title == "Plan" and drawn == []
    qtbot.waitUntil(lambda: not dialog.typing.isActive())
    assert drawn == ["Plan"]
    # Anything else draws what was typed too, at once.
    dialog.title.textEdited.emit("Plans")
    dialog.headings.click()
    assert drawn == ["Plan", "Plans"] and not dialog.typing.isActive()
    dialog.title.textEdited.emit("End")
    dialog.buttons.accepted.emit()
    assert dialog.config.title == "End", "accepted before it was drawn"


def test_a_scaled_table_s_sizes_are_its_own(qtbot: QtBot) -> None:
    document = furnished()
    table, _ = document.add_block_table((0, 0), BUDGET)
    document.scale_entities([table], (0, 0), 2.0)
    config = document.block_table(table)
    assert config is not None
    dialog = BlockTableDialog(document, config, OwnTemplates(), table=table)
    qtbot.addWidget(dialog)
    dialog.view.pick((COLUMN, "picture"))
    dialog._show_bar()
    assert dialog.width_field.lineEdit().text() == "60"


# The table.


def test_it_is_seen_whole_or_scrolls_when_it_would_not_be_read(qtbot: QtBot) -> None:
    dialog = opened(qtbot, config=changed(template_table("legend"), added=[]))
    scale, _corner = dialog.view.placed()
    sample = dialog.view.sample
    assert sample is not None
    assert dialog.view.height() == HEIGHT - 2
    assert sample[0][1] * scale <= HEIGHT and sample[0][0] * scale <= WIDTH
    document = furnished()
    for at in range(40):
        line, _ = document.add_line((at, 0), (at, 1))
        document.create_block(f"B{at}", (at, 0), [line])
    dialog = opened(qtbot, document)
    scale, _corner = dialog.view.placed()
    assert dialog.view.height() > 2 * HEIGHT
    assert 4.5 * scale >= READ - 1e-6
    bar = dialog.area.verticalScrollBar()
    assert bar.maximum() > 0 and dialog.view.width() <= dialog.area.viewport().width()
    # By the keys, what is chosen is always in sight.
    last = shown_blocks(dialog)[-1]
    dialog.view.setFocus()
    QTest.keyClick(dialog.view, Qt.Key.Key_Up)
    assert dialog.view.picked == ("block", last)
    assert bar.value() > 0


def test_a_column_is_dragged_by_its_grip(qtbot: QtBot) -> None:
    dialog = opened(qtbot)
    drag(dialog, (COLUMN, "amount"), edge(dialog, (COLUMN, "code")))
    assert fields_of(dialog.config)[2:5] == ["picture", "amount", "code"]
    assert dialog.view.picked == (COLUMN, "amount")
    drag(dialog, (COLUMN, "amount"), QPoint(WIDTH, 10))
    assert dialog.config == BUDGET
    # Hardly moved, or left where it was, nothing changes.
    before = dialog.config
    drag(dialog, (COLUMN, "type"), center(dialog, (COLUMN, "type")) + QPoint(3, 0))
    drag(dialog, (COLUMN, "type"), center(dialog, (COLUMN, "type")) + QPoint(8, 0))
    assert dialog.config == before


def test_rows_and_groups_are_dragged_with_a_mark(qtbot: QtBot) -> None:
    dialog = opened(qtbot, grouped())
    sofa, chair = ("block", "SOFA"), ("block", "SILLA")
    names, config = shown_blocks(dialog), dialog.config
    view = dialog.view
    QTest.mousePress(view, LEFT, pos=center(dialog, sofa))
    assert view.mark() is None
    # Hardly moved, it is not carried; left where it was, the order stays.
    marks = []
    for by in (3, 5):
        QTest.mouseMove(view, center(dialog, sofa) + QPoint(0, by))
        marks.append(view.mark() is not None)
    assert marks == [False, True]
    QTest.mouseRelease(view, LEFT, pos=center(dialog, sofa) + QPoint(0, 5))
    assert dialog.config == config and shown_blocks(dialog) == names
    QTest.mousePress(view, LEFT, pos=center(dialog, sofa))
    end = edge(dialog, chair, after=True)
    QTest.mouseMove(view, end)
    mark = view.mark()
    row = view.row(chair)
    assert mark is not None and row is not None
    scale, corner = view.placed()
    assert mark.center().y() == pytest.approx(corner.y() + row.bottom * scale)
    QTest.mouseRelease(view, LEFT, pos=end)
    assert view.mark() is None
    at = names.index("SOFA")
    assert shown_blocks(dialog)[at : at + 2] == ["SILLA", "SOFA"]
    assert dialog.config.order == "hand" and dialog.order.currentData() == "hand"
    # A group, with its blocks; and back with the buttons.
    tables = ("heading", "furniture/tables")
    drag(dialog, tables, QPoint(20, 0))
    assert shown_blocks(dialog)[at : at + 3] == ["MESA", "SILLA", "SOFA"]
    assert dialog.up.isVisible() and not dialog.up.isEnabled() and not dialog.change.isVisible()
    dialog.down.click()
    assert shown_blocks(dialog)[at : at + 3] == ["SILLA", "SOFA", "MESA"]
    dialog.up.click()
    assert shown_blocks(dialog)[at] == "MESA"


def test_the_bar_moves_and_removes_what_is_chosen(qtbot: QtBot) -> None:
    dialog = opened(qtbot)
    assert dialog.what.text().startswith("Drag the grips")
    assert not dialog.back.isVisible() and not dialog.up.isVisible()
    QTest.mouseClick(dialog.view, LEFT, pos=center(dialog, (COLUMN, "number")))
    assert dialog.what.text() == "Serial (1, 2, 3…):"
    assert not dialog.back.isEnabled() and dialog.heading.text() == "Serial"
    dialog.forward.click()
    assert fields_of(dialog.config)[:2] == ["item", "number"]
    dialog.back.click()
    assert dialog.config == BUDGET
    dialog.remove_column.click()
    assert fields_of(dialog.config)[0] == "item" and dialog.view.picked is None
    QTest.mouseClick(dialog.view, LEFT, pos=center(dialog, ("block", "SILLA")))
    assert dialog.what.text() == "Row Silla:"
    dialog.remove_row.click()
    assert "SILLA" not in shown_blocks(dialog)
    [back] = dialog.out.things
    assert back.text() == "Silla" and back.isVisible()  # type: ignore[attr-defined]
    back.click()  # type: ignore[attr-defined]
    assert "SILLA" in shown_blocks(dialog) and not dialog.out_label.isVisible()
    assert dialog.view.picked == ("block", "SILLA")


def test_the_grips_and_pictures_say_what_they_do(
    qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    dialog = opened(qtbot)
    view = dialog.view
    said: list[str] = []
    monkeypatch.setattr(QToolTip, "showText", lambda _at, text, _widget: said.append(text))
    pictures = dict(view.pictures_at())
    for at in (
        center(dialog, (COLUMN, "type")),
        center(dialog, ("block", "SILLA")),
        pictures["SILLA"].center().toPoint(),
        QPoint(2, 2),
    ):
        QApplication.sendEvent(view, QHelpEvent(QEvent.Type.ToolTip, at, at))
        QTest.mouseMove(view, at)
    assert said == [
        "Type (item): drag it to another place",
        "Silla: drag it to another place",
        "Change block Silla",
        "",
    ]


def test_it_draws_the_grips_the_chosen_one_in_orange(qtbot: QtBot) -> None:
    dialog = opened(qtbot)
    dialog.view.pick((COLUMN, "type"))
    image = dialog.view.grab().toImage()
    boxes = dict(dialog.view.grips())
    ratio = dialog.view.devicePixelRatioF()

    def color(name: str) -> tuple[int, int, int]:
        box = boxes[(COLUMN, name)]
        pixel = image.pixelColor(round((box.x() + 4) * ratio), round((box.y() + 4) * ratio))
        return pixel.red(), pixel.green(), pixel.blue()

    red, green, blue = color("type")
    assert red > green > blue and color("type") != color("model")


# The choice of a block.


class Tried:
    """What the window puts in the table; ``refuse`` stops one."""

    def __init__(self, refuse: str = "") -> None:
        self.names: list[str] = []
        self._refuse = refuse

    def __call__(self, name: str) -> str:
        self.names.append(name)
        return "No." if name == self._refuse else ""


def choosing(
    qtbot: QtBot, was: str | None = "SILLA", tried: Callable[[str], str] | None = None
) -> ChooseBlockDialog:
    document = furnished()
    dialog = ChooseBlockDialog(document, was, ["SILLA", "MESA"], tried or Tried())
    qtbot.addWidget(dialog)
    dialog.show()
    dialog.activateWindow()
    return dialog


def names(dialog: ChooseBlockDialog) -> list[str]:
    return [block.name for block in dialog.found()]


def click(dialog: ChooseBlockDialog, name: str) -> None:
    at = names(dialog).index(name)
    dialog.list.itemClicked.emit(dialog.list.item(at))


def test_it_opens_among_the_blocks_like_the_one_there_is(qtbot: QtBot) -> None:
    dialog = choosing(qtbot)
    assert dialog.windowTitle() == "Another block for the row of SILLA"
    assert names(dialog) == ["MESA", "SILLA", "SOFA"]
    assert dialog.filters["category"].currentText().lower() == "mobiliario"
    assert dialog.filters["subcategory"].currentText() == "No subcategory"
    assert dialog.count.text() == "3 of 8 blocks"
    assert dialog.note.text() == "Silla · Madera · Muebles SA · $ 50.00 · 9 in the drawing"
    # Typing looks among them all; the filters chosen then stay.
    dialog.field.setText("inodo")
    assert names(dialog) == ["INODORO"]
    assert dialog.filters["category"].currentData() is None
    dialog.field.setText("")
    assert len(names(dialog)) == 8
    choice = dialog.filters["material"]
    choice.setCurrentIndex(choice.findData("madera"))
    choice.activated.emit(1)
    assert names(dialog) == ["MESA", "SILLA"]
    dialog.field.setText("mesa")
    assert names(dialog) == ["MESA"] and choice.currentData() == "madera"
    dialog.field.setText("nothing")
    assert dialog.none.isVisible() and dialog.count.text() == "0 of 8 blocks"
    dialog.clear.click()
    assert len(names(dialog)) == 8 and dialog.field.text() == "" and not dialog.none.isVisible()


def test_a_new_row_starts_with_every_block(qtbot: QtBot) -> None:
    dialog = choosing(qtbot, None)
    assert dialog.windowTitle() == "The new row's block"
    assert len(names(dialog)) == 8
    assert dialog.note.text() == "Click a block: the table shows it at once."


def test_a_click_shows_it_at_once_and_a_double_click_ends(qtbot: QtBot) -> None:
    tried = Tried(refuse="MESA")
    dialog = choosing(qtbot, tried=tried)
    click(dialog, "SOFA")
    assert tried.names == ["SOFA"] and dialog.now == "SOFA" and dialog.isVisible()
    click(dialog, "SOFA")
    assert tried.names == ["SOFA"], "it is there already"
    click(dialog, "MESA")
    assert dialog.now == "SOFA" and dialog.note.text() == "No."
    dialog.list.itemDoubleClicked.emit(dialog.list.item(names(dialog).index("MESA")))
    assert dialog.isVisible(), "a refused one does not end it"
    dialog.list.itemDoubleClicked.emit(dialog.list.item(names(dialog).index("SOFA")))
    assert dialog.result() == ACCEPTED.value


def test_enter_takes_the_first_found_and_then_ends(qtbot: QtBot) -> None:
    tried = Tried()
    dialog = choosing(qtbot, tried=tried)
    dialog.field.setFocus()
    dialog.field.setText("puerta")
    dialog.keyPressEvent(_enter())
    assert tried.names == ["PUERTA"] and dialog.isVisible()
    dialog.keyPressEvent(_enter())
    assert dialog.result() == ACCEPTED.value
    # Nothing typed: the one there is stays.
    dialog = choosing(qtbot)
    dialog.field.setFocus()
    dialog.keyPressEvent(_enter())
    assert dialog.result() == ACCEPTED.value and dialog.now == "SILLA"
    # Nothing found: nothing happens.
    dialog = choosing(qtbot, None, tried)
    dialog.field.setFocus()
    dialog.field.setText("nothing")
    dialog.keyPressEvent(_enter())
    assert dialog.isVisible() and tried.names == ["PUERTA"]


def _enter() -> QKeyEvent:
    return QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Return, Qt.KeyboardModifier.NoModifier)


def test_the_list_answers_the_keys(qtbot: QtBot) -> None:
    tried = Tried()
    dialog = choosing(qtbot, tried=tried)
    dialog.list.setCurrentRow(names(dialog).index("SOFA"))
    QTest.keyClick(dialog.list, Qt.Key.Key_Space)
    assert tried.names == ["SOFA"] and dialog.isVisible()
    QTest.keyClick(dialog.list, Qt.Key.Key_Space)
    assert dialog.isVisible()
    QTest.keyClick(dialog.list, Qt.Key.Key_Return)
    assert dialog.result() == ACCEPTED.value


def test_the_blocks_say_how_many_there_are(qtbot: QtBot) -> None:
    dialog = choosing(qtbot, None)
    tips = {block.name: dialog.list.item(at).toolTip() for at, block in enumerate(dialog.found())}
    assert tips["ROTULO"] == "ROTULO: not in the drawing yet"
    assert tips["PUERTA"] == "PUERTA: 2 in the drawing"
    assert tips["SILLA"] == "SILLA (Silla): 9 in the drawing; it has its row already"
    assert not dialog.list.grab().isNull() and dialog.previews.drawn > 0


def test_choose_block_says_whether_it_stays(qtbot: QtBot, monkeypatch: pytest.MonkeyPatch) -> None:
    for answer in (ACCEPTED, REJECTED):
        monkeypatch.setattr(ChooseBlockDialog, "exec", lambda self, a=answer: a.value)
        assert choose_block(furnished(), "SILLA", [], Tried()) is (answer == ACCEPTED)
    seen: list[tuple[object, ...]] = []
    monkeypatch.setattr(choose_block_dialog, "choose_block", lambda *given: seen.append(given))
    parent, document, pick = QWidget(), furnished(), Tried()
    qtbot.addWidget(parent)
    QtUiServices(parent).choose_row_block(document, "SILLA", ["MESA"], pick)
    QtUiServices(parent).choose_row_block(document, None, (), pick, cell=True)
    assert seen == [
        (document, "SILLA", ["MESA"], pick, parent, False),
        (document, None, (), pick, parent, True),
    ]


def test_a_picture_clicked_changes_its_block(qtbot: QtBot, monkeypatch: pytest.MonkeyPatch) -> None:
    dialog = opened(qtbot, config=template_table("legend"))
    before, order = dialog.config, shown_blocks(dialog)
    seen: list[tuple[str | None, list[str]]] = []

    def pick(*blocks: str, result: QDialog.DialogCode = ACCEPTED) -> None:
        def run(opened: ChooseBlockDialog) -> int:
            seen.append((opened.now, sorted(opened.taken)))
            for block in blocks:
                opened.choose(block)
                seen.append((opened.now, shown_blocks(dialog)))
            return result.value

        monkeypatch.setattr(ChooseBlockDialog, "exec", run)

    picture = dict(dialog.view.pictures_at())[order[2]].center().toPoint()
    pick("ROTULO", order[0], result=REJECTED)
    QTest.mouseClick(dialog.view, LEFT, pos=picture)
    changed_order = [*order[:2], "ROTULO", *order[3:]]
    others = sorted(name for name in order if name != order[2])
    assert seen == [(order[2], others), ("ROTULO", changed_order), ("ROTULO", changed_order)]
    assert dialog.config == before, "cancelled, it is as it was"
    assert dialog.view.picked == ("block", order[2])
    pick("ROTULO")
    dialog.change.click()
    assert shown_blocks(dialog) == changed_order and dialog.view.picked == ("block", "ROTULO")
    assert len(dialog.out.things) == 1
    pick(order[2])
    dialog.add_row.click()
    assert sorted(shown_blocks(dialog)) == sorted([*order, "ROTULO"])


# Its templates and its answer.


def test_own_templates_are_saved_and_chosen(qtbot: QtBot) -> None:
    own = OwnTemplates()
    dialog = opened(qtbot, own=own)
    dialog.fields["code"].click()
    dialog.title.setText("  ")
    dialog.title.textEdited.emit("  ")
    dialog.save.click()
    assert dialog.templates.currentText() == "My template"
    assert dialog.note.text() == "Saved as template “My template”."
    mine = dialog.config
    dialog.templates.setCurrentIndex(0)
    dialog.templates.activated.emit(0)
    assert dialog.config == BUDGET and dialog.fields["code"].isChecked()
    at = dialog.templates.findText("My template")
    dialog.templates.setCurrentIndex(at)
    dialog.templates.activated.emit(at)
    assert dialog.config == mine and dialog.title.text() == "  "


def test_configure_gives_what_it_holds_or_none(monkeypatch: pytest.MonkeyPatch) -> None:
    for answer, expected in ((ACCEPTED, (BUDGET, "legend")), (REJECTED, None)):
        monkeypatch.setattr(BlockTableDialog, "exec", lambda self, a=answer: a.value)
        assert configure_block_table(furnished(), BUDGET, OwnTemplates(), "legend") == expected


def test_what_cannot_be_leaves_the_table_as_it_was(
    qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    dialog = opened(qtbot)
    twice = changed(BUDGET, columns=[*BUDGET.columns, BUDGET.columns[0]])
    dialog._set(twice)
    assert dialog.config == BUDGET and "once" in dialog.note.text()


def test_it_speaks_spanish_and_nothing_is_cut(qtbot: QtBot, spanish: None) -> None:
    dialog = opened(qtbot, config=with_free_column(template_table("budget"))[0])
    assert dialog.windowTitle() == "Configurar tabla de bloques"
    letters = dialog.fontMetrics()
    if letters.horizontalAdvance("i") == letters.horizontalAdvance("W"):
        # Offscreen on Windows Qt finds no fonts and every letter is a wide
        # box: nothing fits as it does with any font.
        pytest.skip("no fonts to measure the texts with")
    size = dialog.size()
    for check in (*dialog.fields.values(), dialog.headings, dialog.subtotals, dialog.total):
        assert check.width() >= check.sizeHint().width(), check.text()
    for thing in (None, (COLUMN, "picture"), (COLUMN, "text1"), ("block", "SILLA")):
        dialog.view.pick(thing)
        dialog._show_bar()
        QApplication.processEvents()
        assert dialog.size() == size
        bar = dialog.what.parentWidget()
        assert bar is not None
        for widget in (dialog.what, dialog.remove_column, dialog.remove_row, dialog.change):
            if widget.isVisible():
                assert widget.geometry().right() <= bar.width(), (thing, widget.text())
                assert widget.width() >= widget.sizeHint().width(), widget.text()


# Over a table there is.


def with_table(ui: QuietUi) -> tuple[Harness, CadDocument, int]:
    h = harness(ui)
    h.session.new_document()
    document = h.session.active
    assert document is not None
    furnish(document)
    table, changes = document.add_block_table((0, 0), BUDGET)
    h.session.report(document, changes)
    return h, document, table


def test_blocktable_configures_the_one_picked_in_one_undo_step() -> None:
    new = without_field(BUDGET, "supplier")
    ui = QuietUi(block_table_dialog=[new, None, new])
    h, document, table = with_table(ui)
    steps = len(list(document.undo_history))
    h.run("BLOCKTABLE")
    assert h.prompts()[-1] == "Pick a table made from the blocks:"
    h.run("-50,-50")
    assert any("no table made from the blocks at that point" in line for line in h.messages())
    h.run("5,-3")
    assert ui.block_tables_shown == [(table, BUDGET)]
    assert document.block_table(table) == new
    assert len(list(document.undo_history)) == steps + 1
    h.run("UNDO")
    assert document.block_table(table) == BUDGET
    # The one selected is not asked for; cancelled, nothing changes.
    h.session.select(document, [table])
    h.run("BLOCKTABLE")
    assert h.of(CommandCancelled)[-1].name == "BLOCKTABLE"
    assert document.block_table(table) == BUDGET and len(ui.block_tables_shown) == 2
    # What it was already is no step.
    h.run("BLOCKTABLE")
    steps = len(list(document.undo_history))
    ui.block_table_dialog.append(new)
    h.session.select(document, [table])
    h.run("BLOCKTABLE")
    assert h.of(CommandFinished)[-1].name == "BLOCKTABLE"
    assert len(list(document.undo_history)) == steps


def test_table_places_what_was_configured_and_forgets_it_in_another_drawing() -> None:
    new = without_field(BUDGET, "supplier")
    answer = {"from_blocks": True, "config": new}
    ui = QuietUi(table_dialog=[answer, None, None])
    h = harness(ui)
    h.session.new_document()
    h.run("TABLE", "0,0", "", "")
    document = h.session.active
    assert document is not None
    [table] = document.get_entities()
    assert document.block_table(table.id) == new
    h.run("TABLE")
    assert ui.table_shown[-1].config == new
    h.session.new_document()
    h.run("TABLE")
    last = ui.table_shown[-1]
    assert last.from_blocks and last.config is None


@pytest.fixture
def blocks(qtbot: QtBot) -> Blocks:
    return Blocks(qtbot)


def test_a_double_click_on_a_picture_changes_the_row_s_block(blocks: Blocks) -> None:
    before = rows_of(blocks.document, blocks.table)
    config = blocks.document.block_table(blocks.table)
    row = blocks.row("SILLA")
    steps = len(blocks.steps)
    # Two tried and kept: one step, from what there was.
    blocks.ui.row_blocks = [(["ROTULO", "MESA", "INODORO", "ROTULO"], True)]
    blocks.double_click(blocks.middle(row, 2))
    has = "MESA has its row in this table already."
    assert blocks.ui.row_answers[:2] == ["", has]
    now = blocks.document.block_table(blocks.table)
    assert now is not None and now.hidden == ["SILLA"] and now.added == ["ROTULO"]
    assert blocks.steps[steps:] == ["BLOCKTABLE"]
    blocks.window.runner.execute("UNDO")
    assert rows_of(blocks.document, blocks.table) == before
    assert blocks.document.block_table(blocks.table) == config
    # Cancelled, it is as it was, and no step is left.
    blocks.ui.row_blocks = [(["ROTULO"], False)]
    blocks.double_click(blocks.middle(row, 2))
    assert rows_of(blocks.document, blocks.table) == before
    assert len(blocks.steps) == steps and not blocks.document.in_group
    # Back to the one there was, nothing is left of the one tried.
    blocks.ui.row_blocks = [(["ROTULO", "SILLA"], True)]
    blocks.double_click(blocks.middle(row, 2))
    assert rows_of(blocks.document, blocks.table) == before
    assert not blocks.document.in_group


def test_an_error_in_the_choice_leaves_no_group(
    blocks: Blocks, monkeypatch: pytest.MonkeyPatch
) -> None:
    before = rows_of(blocks.document, blocks.table)

    def fail(*_given: object) -> bool:
        raise RuntimeError("no window")

    monkeypatch.setattr(blocks.ui, "choose_row_block", fail)
    with contextlib.suppress(RuntimeError):
        blocks.double_click(blocks.middle(blocks.row("SILLA"), 2))
    assert not blocks.document.in_group and rows_of(blocks.document, blocks.table) == before
