"""The zoom of the dimension styles' preview: the magnifier turns it on,
the wheel and a click enlarge at the cursor, dragging and the arrow keys
move it, Esc brings it back to its size."""

import pytest
from PySide6.QtCore import QPoint, QPointF, QRectF, Qt
from PySide6.QtGui import QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from pytestqt.qtbot import QtBot

from arqstudiocad.core import CadApplication, CadDocument
from arqstudiocad.ui.dialog_look import accent
from arqstudiocad.ui.dimension_preview import (
    CLICK_ZOOM,
    KEY_PAN,
    MOST_ZOOM,
    WHEEL_PAN,
    WHEEL_ZOOM,
    DimensionPreview,
    shape_box,
)
from arqstudiocad.ui.dimension_style_editor import DimensionStyleEditor
from arqstudiocad.ui.dimension_styles_dialog import DimensionStylesDialog
from arqstudiocad.ui.help_popup import Explained

LEFT, NONE = Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier
SHIFT, CTRL = Qt.KeyboardModifier.ShiftModifier, Qt.KeyboardModifier.ControlModifier


@pytest.fixture
def document() -> CadDocument:
    return CadApplication().create_document("cotas")


@pytest.fixture
def editor(qtbot: QtBot, document: CadDocument) -> DimensionStyleEditor:
    settings = document.dimension_style_settings("ISO-25")
    editor = DimensionStyleEditor(document, "ISO-25", settings, "Modify")
    qtbot.addWidget(editor)
    with qtbot.waitActive(editor):
        editor.show()
        editor.activateWindow()
    return editor


def box(preview: DimensionPreview) -> QRectF:
    return shape_box(preview.sample()[0])


def wheel(
    preview: DimensionPreview,
    at: QPoint,
    steps: float = 1,
    keys: Qt.KeyboardModifier = NONE,
) -> bool:
    """Turns the wheel over ``at``; whether the preview took it."""
    event = QWheelEvent(
        QPointF(at),
        QPointF(preview.mapToGlobal(at)),
        QPoint(),
        QPoint(0, round(steps * 120)),
        Qt.MouseButton.NoButton,
        keys,
        Qt.ScrollPhase.NoScrollPhase,
        False,
    )
    event.ignore()
    QApplication.sendEvent(preview, event)
    return event.isAccepted()


def seen_at(before: QRectF, after: QRectF, at: QPoint) -> QPointF:
    """Where what was drawn ``at`` is now, by the shape's box."""
    scale = after.width() / before.width()
    return after.topLeft() + (QPointF(at) - before.topLeft()) * scale


def test_it_does_nothing_until_it_is_turned_on(qtbot: QtBot, editor: DimensionStyleEditor) -> None:
    preview, at = editor.preview, QPoint(90, 200)
    before = box(preview)
    assert not wheel(preview, at)
    QTest.mouseClick(preview, LEFT, NONE, at)
    QTest.keyClick(preview, Qt.Key.Key_Right)
    assert preview.zoom is None and box(preview) == before
    QTest.keyClick(preview, Qt.Key.Key_Escape)
    assert not editor.isVisible(), "Esc is the dialog's"


def test_the_magnifier_turns_it_on_and_off(qtbot: QtBot, editor: DimensionStyleEditor) -> None:
    preview, button = editor.preview, editor.preview.zoom_button
    corner = preview.rect().topRight() - button.geometry().topRight()
    assert corner.x() == -corner.y() == 6, "at the top right"
    before = box(preview)
    QTest.mouseClick(button, LEFT)
    assert button.isChecked() and preview.zoom == 1.0
    turned_on = box(preview)
    assert turned_on.topLeft().x() == pytest.approx(before.left())
    assert turned_on.width() == pytest.approx(before.width()), "not enlarged yet"
    wheel(preview, QPoint(90, 200), 3)
    QTest.mouseClick(button, LEFT)
    assert not button.isChecked() and preview.zoom is None
    assert box(preview) == before
    QTest.mouseClick(button, LEFT)
    assert box(preview).left() == pytest.approx(before.left()), "anew, not where it was"


def test_the_wheel_enlarges_at_the_cursor(editor: DimensionStyleEditor) -> None:
    preview, at = editor.preview, QPoint(90, 200)
    preview.zoom_button.setChecked(True)
    before = box(preview)
    assert wheel(preview, at, 2)
    near = box(preview)
    assert near.width() / before.width() == pytest.approx(WHEEL_ZOOM**2)
    stays = seen_at(before, near, at)
    assert (stays.x(), stays.y()) == pytest.approx((at.x(), at.y()))
    # From elsewhere, it stays there too; and back.
    other = QPoint(250, 60)
    wheel(preview, other, 1)
    stays = seen_at(near, box(preview), other)
    assert (stays.x(), stays.y()) == pytest.approx((other.x(), other.y()))
    wheel(preview, other, -9)
    assert preview.zoom == 1.0
    assert box(preview).left() == pytest.approx(before.left()), "whole, it is in the middle"
    wheel(preview, other, 99)
    assert preview.zoom == MOST_ZOOM


def test_a_click_enlarges_and_a_drag_moves(qtbot: QtBot, editor: DimensionStyleEditor) -> None:
    preview, at = editor.preview, QPoint(120, 150)
    preview.zoom_button.setChecked(True)
    before = box(preview)
    QTest.mouseClick(preview, LEFT, NONE, at)
    near = box(preview)
    assert near.width() / before.width() == pytest.approx(CLICK_ZOOM)
    stays = seen_at(before, near, at)
    assert (stays.x(), stays.y()) == pytest.approx((at.x(), at.y()))
    for button in (LEFT, Qt.MouseButton.MiddleButton):
        start = box(preview)
        QTest.mousePress(preview, button, NONE, at)
        QTest.mouseMove(preview, at + QPoint(40, -25))
        assert preview.cursor().shape() == Qt.CursorShape.ClosedHandCursor
        QTest.mouseRelease(preview, button, NONE, at + QPoint(40, -25))
        assert preview.cursor().shape() != Qt.CursorShape.ClosedHandCursor
        gone = box(preview)
        assert gone.width() == pytest.approx(near.width()), "a drag does not enlarge"
        assert gone.left() - start.left() == pytest.approx(40)
        assert gone.top() - start.top() == pytest.approx(-25)


def test_it_moves_sideways_and_up_and_down(qtbot: QtBot, editor: DimensionStyleEditor) -> None:
    preview, at = editor.preview, QPoint(120, 150)
    preview.zoom_button.setChecked(True)
    assert preview.hasFocus(), "the arrow keys work at once"
    wheel(preview, at, 2)

    def gone(before: QRectF) -> tuple[float, float]:
        after = box(preview)
        assert after.width() == pytest.approx(before.width())
        return after.left() - before.left(), after.top() - before.top()

    before = box(preview)
    wheel(preview, at, 1, SHIFT)
    assert gone(before) == pytest.approx((WHEEL_PAN, 0))
    before = box(preview)
    wheel(preview, at, 1, CTRL)
    assert gone(before) == pytest.approx((0, WHEEL_PAN))
    for key, way in (
        (Qt.Key.Key_Right, (-KEY_PAN, 0)),
        (Qt.Key.Key_Left, (KEY_PAN, 0)),
        (Qt.Key.Key_Up, (0, KEY_PAN)),
        (Qt.Key.Key_Down, (0, -KEY_PAN)),
    ):
        before = box(preview)
        QTest.keyClick(preview, key)
        assert gone(before) == pytest.approx(way), key
    before = box(preview)
    QTest.keyClick(preview, Qt.Key.Key_Plus)
    assert box(preview).width() / before.width() == pytest.approx(WHEEL_ZOOM)
    QTest.keyClick(preview, Qt.Key.Key_Minus)
    assert box(preview).width() == pytest.approx(before.width())


def test_esc_leaves_the_zoom_and_then_the_dialog(
    qtbot: QtBot, editor: DimensionStyleEditor
) -> None:
    preview = editor.preview
    before = box(preview)
    for focused in (preview, editor.tabs):
        preview.zoom_button.setChecked(True)
        wheel(preview, QPoint(90, 200), 3)
        focused.setFocus()
        QTest.keyClick(focused, Qt.Key.Key_Escape)
        assert editor.isVisible(), "the dialog stays"
        assert preview.zoom is None and not preview.zoom_button.isChecked()
        assert box(preview) == before
    QTest.keyClick(editor.tabs, Qt.Key.Key_Escape)
    assert not editor.isVisible()


def test_the_shape_stays_still_while_values_change(editor: DimensionStyleEditor) -> None:
    preview = editor.preview
    whole = box(preview)
    preview.zoom_button.setChecked(True)
    wheel(preview, QPoint(90, 200), 3)
    before, lines = box(preview), preview.lines()
    editor.set_value("DIMTXT", 9.0)
    editor.set_value("DIMEXE", 12.0)
    after = box(preview)
    for side in ("left", "top", "right", "bottom"):
        assert getattr(after, side)() == pytest.approx(getattr(before, side)()), side
    assert preview.lines() != lines, "and the values show"
    preview.zoom_button.setChecked(False)
    assert box(preview).width() < whole.width(), "at its size it fits whole again"


def test_texts_are_enlarged_with_the_lines(editor: DimensionStyleEditor) -> None:
    preview = editor.preview
    preview.zoom_button.setChecked(True)
    _lines, before = preview.sample()
    wheel(preview, QPoint(90, 200), 2)
    _lines, after = preview.sample()
    assert before and len(before) == len(after)
    for one, two in zip(before, after, strict=True):
        assert two[0] == one[0] and two[3] == one[3]
        assert two[2] / one[2] == pytest.approx(WHEEL_ZOOM**2)


def test_an_arc_stays_round_close_up(editor: DimensionStyleEditor) -> None:
    preview = editor.preview

    def longest() -> int:
        return max(len(line) for part, _d, _f, line in preview.sample()[0] if part == "object")

    preview.zoom_button.setChecked(True)
    before = longest()
    wheel(preview, QPoint(90, 200), 8)
    assert longest() > before, "drawn anew, not stretched"


def test_what_the_zoom_shows_of_itself(editor: DimensionStyleEditor) -> None:
    preview = editor.preview
    said = editor._note.text()
    border = preview.grab().toImage().pixelColor(0, 100)
    preview.zoom_button.setChecked(True)
    assert editor._note.text() != said and "Esc" in editor._note.text()
    image = preview.grab().toImage()
    assert image.pixelColor(0, 100) == accent(preview.palette()) != border
    wheel(preview, QPoint(250, 60), 4)
    preview.pan(2000, 2000)  # only the level is left to see
    empty = preview.grab().toImage()
    ground = preview.palette().base().color()
    level = {empty.pixel(x, y) for x in range(5, 60) for y in range(245, 272)}
    assert level != {ground.rgb()}, "how much it is enlarged"
    middle = {empty.pixel(x, y) for x in range(5, 300) for y in range(60, 200)}
    assert middle == {ground.rgb()}
    preview.zoom_button.setChecked(False)
    assert editor._note.text() == said


def test_the_magnifier_explains_itself(editor: DimensionStyleEditor) -> None:
    button = editor.preview.zoom_button
    assert button.accessibleName() == "Preview zoom"
    assert "Esc" in button.accessibleDescription()
    assert button.findChildren(Explained)


def test_the_manager_has_it_too(qtbot: QtBot, document: CadDocument) -> None:
    manager = DimensionStylesDialog(document, lambda *_args: None)
    qtbot.addWidget(manager)
    with qtbot.waitActive(manager):
        manager.show()
        manager.activateWindow()
    preview = manager.preview
    preview.zoom_button.setChecked(True)
    wheel(preview, QPoint(90, 100), 3)
    assert box(preview).width() > 0, "drawn before its size changes"
    manager.resize(manager.width() + 120, manager.height() + 60)
    corner = preview.rect().topRight() - preview.zoom_button.geometry().topRight()
    assert corner.x() == -corner.y() == 6, "in the corner of any size"
    before = shape_box(preview._drawn(1.0)[0])
    zoom = preview.zoom
    assert zoom is not None
    assert box(preview).width() == pytest.approx(before.width() * zoom), "fitted to the new size"
    QTest.keyClick(manager, Qt.Key.Key_Escape)
    assert manager.isVisible() and preview.zoom is None
    QTest.keyClick(manager, Qt.Key.Key_Escape)
    assert not manager.isVisible()
