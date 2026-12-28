"""The outlines of many entities at once (ADR 0034 D4): made by the core,
painted once and kept, and the same to look at as one stroke each."""

import math

import pytest
from PySide6.QtCore import QPointF
from PySide6.QtGui import QFont, QImage, QTransform
from pytestqt.qtbot import QtBot

from arqstudiocad.core import CadApplication, CadDocument, CadView
from arqstudiocad.ui import viewport as viewport_module
from arqstudiocad.ui.overlay import Outlines, Overlay, Stroke, to_core
from arqstudiocad.ui.viewport import MANY_OUTLINES, SELECTED, Viewport

BLUE = (30, 144, 255, 255)


def lines(count: int) -> tuple[CadDocument, tuple[int, ...]]:
    """``count`` lines, slanted each its way, and circles among them."""
    document = CadApplication().create_document("many")
    ids = []
    for i in range(count):
        x, y = 12.0 * (i % 25), 12.0 * (i // 25)
        if i % 10 == 0:
            ids.append(document.add_circle((x, y), 4.0)[0])
        else:
            turn = 0.7 * i
            ids.append(
                document.add_line((x, y), (x + 9 * math.cos(turn), y + 9 * math.sin(turn)))[0]
            )
    return document, tuple(ids)


def shown(qtbot: QtBot, document: CadDocument) -> Viewport:
    viewport = Viewport(document)
    qtbot.addWidget(viewport)
    viewport.resize(640, 480)
    viewport.show()  # its size reaches the view
    viewport.view.zoom_extents()
    viewport._redraw()
    return viewport


def outlines(overlay: Overlay) -> list[Outlines]:
    return [item for item in overlay.items if isinstance(item, Outlines)]


def test_few_are_strokes_and_many_one_item(qtbot: QtBot) -> None:
    document, ids = lines(MANY_OUTLINES + 1)
    viewport = shown(qtbot, document)
    viewport.show_selection(ids[:-1])
    few = viewport.overlay()
    assert outlines(few) == []
    assert sum(isinstance(i, Stroke) and i.color == BLUE for i in few.items) == MANY_OUTLINES
    viewport.show_selection(ids)
    (item,) = outlines(viewport.overlay())
    assert (item.entity_ids, item.color, item.width, item.moved) == (ids, BLUE, 2.0, None)
    assert SELECTED.getRgb() == BLUE


def test_the_gpu_is_told_the_entities_and_no_image_is_painted(qtbot: QtBot) -> None:
    def never() -> QImage:
        raise AssertionError("the GPU draws them itself")

    overlay = Overlay([Outlines((4, 5), BLUE, 2.0, (1.0, 0.0, 0.0, 1.0, 3.0, 4.0), never)])
    items, _ = to_core(overlay, QFont(), 1.0)
    assert items == [("outlines", (4, 5), BLUE, 2.0, (1.0, 0.0, 0.0, 1.0, 3.0, 4.0))]


def test_the_image_is_the_views_and_moves_as_asked() -> None:
    document = CadApplication().create_document("one")
    line, _ = document.add_line((0, 0), (10, 0))
    view = CadView(document, 200, 100)
    ((x0, y0), (x1, _)) = view.outlines([line])[0]

    def covered(pixels: bytes, x: float, y: float) -> int:
        assert len(pixels) == 200 * 100 * 4
        # Above or below the line's middle, whichever pixel holds it.
        at = (math.floor(y) * 200 + math.floor(x)) * 4
        return pixels[at + 3]

    middle = (x0 + x1) / 2
    still = view.outline_image([line], (255, 0, 0, 255), 4.0)
    assert covered(still, middle, y0) == 255
    assert covered(still, middle, y0 + 20) == 0
    moved = view.outline_image([line], (255, 0, 0, 255), 4.0, (1, 0, 0, 1, 0, 20))
    assert covered(moved, middle, y0) == 0
    assert covered(moved, middle, y0 + 20) == 255
    assert not any(view.outline_image([10**9], (255, 0, 0, 255), 4.0)), "unknown: nothing"


@pytest.mark.parametrize("dragged", [False, True])
def test_many_look_as_one_stroke_each(
    qtbot: QtBot, monkeypatch: pytest.MonkeyPatch, dragged: bool
) -> None:
    document, ids = lines(400)
    viewport = shown(qtbot, document)
    turn = QTransform().translate(30, -20).rotate(12) if dragged else None

    def picture(many: int) -> QImage:
        monkeypatch.setattr(viewport_module, "MANY_OUTLINES", many)
        overlay = Overlay()
        viewport._outline_strokes(overlay, ids, BLUE, 2.0, turn)
        assert bool(outlines(overlay)) == (many < len(ids))
        image = QImage(640, 480, QImage.Format.Format_RGBA8888_Premultiplied)
        image.fill(0)
        painter = viewport_module.QPainter(image)
        viewport_module.paint_overlay(painter, overlay)
        painter.end()
        return image

    one_by_one, at_once = picture(10_000), picture(0)
    a = bytes(one_by_one.constBits())[3::4]
    b = bytes(at_once.constBits())[3::4]
    assert sum(a) > 255 * 10_000, "something is drawn"
    # The same ink, and where one is solid the other is not empty.
    assert sum(b) == pytest.approx(sum(a), rel=0.03)
    assert not any((p > 200 and q == 0) or (q > 200 and p == 0) for p, q in zip(a, b, strict=True))


def test_moving_the_cursor_paints_no_outline_again(
    qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    document, ids = lines(300)
    viewport = shown(qtbot, document)
    viewport.show_selection(ids)
    made: list[QImage] = []

    def kept() -> QImage:
        (item,) = outlines(viewport.overlay())
        image = item.image()
        if not any(image is seen for seen in made):
            made.append(image)
        return image

    first = kept()
    viewport._cursor_at = QPointF(100.0, 90.0)
    viewport.grab()
    assert kept() is first
    viewport.show_selection(ids[1:])
    assert kept() is not first, "another selection"
    viewport.show_selection(ids)
    second = kept()
    viewport.view.pan(10.0, 5.0)
    viewport._redraw()
    third = kept()
    assert third is not second, "another view"
    assert third != second


def test_an_edit_is_followed(qtbot: QtBot) -> None:
    document, ids = lines(300)
    viewport = shown(qtbot, document)
    viewport.show_selection(ids)
    before = viewport.grab().toImage()
    change = document.move_entities(list(ids), (40, 0))
    viewport.apply(change)
    (item,) = outlines(viewport.overlay())
    fresh = bytes(viewport.view.outline_image(ids, BLUE, 2.0 * viewport.devicePixelRatioF()))
    assert bytes(item.image().constBits()) == fresh
    assert viewport.grab().toImage() != before
