"""The approved look of the style dialogs (ADR 0059 delivery 8b): the
numbers' steps, the aligned columns and the tabs of Modify Dimension Style."""

import pytest
from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QImage, QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QComboBox, QLineEdit
from pytestqt.qtbot import QtBot

from arqstudiocad.core import CadApplication
from arqstudiocad.ui.dialog_look import Check, Choice, Fieldset, NumberField, step_of
from arqstudiocad.ui.dimension_style_editor import DimensionStyleEditor


@pytest.fixture
def editor(qtbot: QtBot) -> DimensionStyleEditor:
    document = CadApplication().create_document("cotas")
    settings = document.dimension_style_settings("ISO-25")
    editor = DimensionStyleEditor(document, "ISO-25", settings, "Modify")
    qtbot.addWidget(editor)
    editor.show()
    return editor


def field(qtbot: QtBot, text: str, least: float | None = 0.0, zero: bool = True) -> NumberField:
    number = NumberField(least, zero)
    qtbot.addWidget(number)
    number.lineEdit().setText(text)
    return number


@pytest.mark.parametrize(
    ("value", "step"),
    [(0, 0.01), (0.05, 0.01), (0.625, 0.01), (2.5, 0.1), (-2.5, 0.1), (25, 1.0), (1000, 100.0)],
)
def test_a_step_is_a_tenth_of_the_values_size(value: float, step: float) -> None:
    assert step_of(value) == pytest.approx(step)


def test_the_arrows_change_the_number_and_tell_it(qtbot: QtBot) -> None:
    number = field(qtbot, "2.5")
    told: list[str] = []
    number.lineEdit().textEdited.connect(told.append)
    QTest.keyClick(number, Qt.Key.Key_Up)
    QTest.keyClick(number, Qt.Key.Key_Down)
    QTest.keyClick(number, Qt.Key.Key_Down)
    assert told == ["2.6", "2.5", "2.4"]


def test_a_step_stops_at_the_least_value_and_skips_a_zero_not_allowed(qtbot: QtBot) -> None:
    number = field(qtbot, "0.005")
    number.stepBy(-1)
    assert number.lineEdit().text() == "0"
    assert not number.stepEnabled() & NumberField.StepEnabledFlag.StepDownEnabled
    factor = field(qtbot, "0.01", least=None, zero=False)
    factor.stepBy(-1)
    assert factor.lineEdit().text() == "0.01"
    assert not field(qtbot, "ancho").stepEnabled(), "not a number: no step"


def test_the_wheel_over_a_number_not_focused_leaves_it(qtbot: QtBot) -> None:
    number = field(qtbot, "2.5")
    at = QPointF(5, 5)
    event = QWheelEvent(
        at,
        at,
        QPoint(),
        QPoint(0, 120),
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
        Qt.ScrollPhase.NoScrollPhase,
        False,
    )
    QApplication.sendEvent(number, event)
    assert number.lineEdit().text() == "2.5"


def test_every_group_shares_its_columns(editor: DimensionStyleEditor) -> None:
    boxes = editor.findChildren(Fieldset)
    labels = [label for box in boxes for label in box.labels]
    assert len(boxes) == 13 and len(labels) > 20
    assert len({label.width() for label in labels}) == 1
    assert all(label.sizeHint().width() <= label.width() for label in labels), "none is cut"
    lists = editor.findChildren(QComboBox)
    assert len({combo.width() for combo in lists}) == 1
    assert len({number.width() for number in editor.findChildren(NumberField)}) == 1
    assert max(n.width() for n in editor.findChildren(NumberField)) < lists[0].width()


def test_the_seven_tabs_are_in_view_and_ctrl_tab_turns_them(
    qtbot: QtBot, editor: DimensionStyleEditor
) -> None:
    tabs = editor.tabs
    assert tabs.count() == 7
    assert tabs.tabRect(6).right() <= tabs.width(), "none behind a pair of arrows"
    seen = [tabs.currentIndex()]
    for _ in range(5):
        QTest.keyClick(editor, Qt.Key.Key_Tab, Qt.KeyboardModifier.ControlModifier)
        seen.append(tabs.currentIndex())
        assert editor.pages.currentIndex() == tabs.currentIndex()
    assert seen == [0, 1, 2, 3, 4, 0], "the greyed ones are passed over"


def test_the_precision_is_written_with_the_styles_separator(editor: DimensionStyleEditor) -> None:
    lists = [
        combo
        for combo in editor.findChildren(QComboBox)
        if combo.findText("0,00") >= 0 or combo.findText("0.00") >= 0
    ]
    assert lists and all(combo.findText("0,00") >= 0 for combo in lists)
    editor.set_value("DIMDSEP", ".")
    assert all(combo.findText("0.00") >= 0 and combo.findText("0,00") < 0 for combo in lists)


def test_a_check_and_a_list_draw_what_a_style_sheet_leaves_out(
    editor: DimensionStyleEditor,
) -> None:
    def tones(image: QImage) -> int:
        return len({image.pixel(x, y) for x in range(image.width()) for y in range(image.height())})

    check = Check(editor)
    check.resize(24, 24)
    clear = tones(check.grab().toImage())
    check.setChecked(True)
    assert tones(check.grab().toImage()) > clear, "its tick, not only its square"
    combo = next(c for c in editor.findChildren(Choice) if c.isVisible())
    image = combo.grab().toImage()
    arrow = combo.palette().buttonText().color()
    x, y = image.width() - 12, image.height() // 2
    assert image.pixelColor(x, y) == arrow


def test_no_field_is_a_plain_line_but_the_prefix(editor: DimensionStyleEditor) -> None:
    plain = [
        line
        for line in editor.findChildren(QLineEdit)
        if not isinstance(line.parentWidget(), NumberField | QComboBox)
    ]
    assert len(plain) == 1
