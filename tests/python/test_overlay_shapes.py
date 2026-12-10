"""The overlay's polygons and pictures (ADR 0050 D5): described once, painted
by QPainter here, handed to the GPU as tagged tuples. The GPU's own
drawing of them is checked in ``arq-render`` and, against this painter,
in ``test_viewport_gpu``."""

from PySide6.QtGui import QColor, QFont, QImage, QPainter
from pytestqt.qtbot import QtBot

from arqstudiocad.ui.overlay import (
    Fill,
    Overlay,
    Picture,
    Polygon,
    paint,
    picture_at,
    text_picture,
    to_core,
)

BLUE = (30, 144, 255, 255)
DARK = QColor(33, 40, 48)
RED = (255, 0, 0, 255)
GREEN = (0, 200, 0, 255)
DIAMOND = Polygon(((50.0, 30.0), (70.0, 50.0), (50.0, 70.0), (30.0, 50.0)), BLUE)


def painted(overlay: Overlay) -> QImage:
    out = QImage(100, 100, QImage.Format.Format_RGB32)
    out.fill(DARK)
    painter = QPainter(out)
    paint(painter, overlay)
    painter.end()
    return out


def rgb(shot: QImage, x: int, y: int) -> tuple[int, int, int]:
    c = shot.pixelColor(x, y)
    return (c.red(), c.green(), c.blue())


def dark() -> tuple[int, int, int]:
    return (DARK.red(), DARK.green(), DARK.blue())


def image(*colors: tuple[int, int, int, int]) -> QImage:
    """One row of opaque pixels."""
    out = QImage(len(colors), 1, QImage.Format.Format_RGBA8888_Premultiplied)
    for x, color in enumerate(colors):
        out.setPixelColor(x, 0, QColor(*color))
    return out


def test_a_polygon_is_filled_flat() -> None:
    shot = painted(Overlay([DIAMOND]))
    assert rgb(shot, 50, 50) == BLUE[:3]
    assert rgb(shot, 50, 33) == BLUE[:3], "near its top corner"
    assert rgb(shot, 35, 35) == dark(), "outside its side"
    edge = {rgb(shot, x, 50) for x in range(28, 72)}
    assert edge == {BLUE[:3], dark()}, "unsmoothed: no blend at its edge"


def test_a_polygon_of_two_points_fills_nothing() -> None:
    shot = painted(Overlay([Polygon(((10.0, 10.0), (60.0, 60.0)), BLUE)]))
    assert all(rgb(shot, x, x) == dark() for x in range(5, 70))


def test_a_picture_keeps_its_place_among_the_items() -> None:
    """Over what came before it, under what comes after."""
    red = Picture(image(RED, RED), (40.0, 45.0), (20.0, 0.0), (0.0, 10.0))
    green = Fill((55.0, 45.0), (65.0, 55.0), GREEN)
    shot = painted(Overlay([DIAMOND, red, green]))
    assert rgb(shot, 45, 50) == RED[:3], "the picture over the diamond"
    assert rgb(shot, 58, 50) == GREEN[:3], "the fill over the picture"
    assert rgb(shot, 50, 40) == BLUE[:3], "the diamond outside the picture"
    assert rgb(shot, 38, 50) == BLUE[:3], "the picture starts at x = 40"


def test_a_picture_lies_on_its_parallelogram() -> None:
    slanted = Picture(image(RED, RED), (20.0, 20.0), (20.0, 20.0), (-10.0, 10.0))
    shot = painted(Overlay([slanted]))
    assert rgb(shot, 25, 30) == RED[:3], "inside the parallelogram"
    assert rgb(shot, 30, 22) == dark(), "above its top edge"
    assert rgb(shot, 22, 20) == dark(), "beside its corner"


def test_a_picture_is_sampled_smoothly() -> None:
    ramp = Picture(image(RED, (0, 0, 255, 255)), (40.0, 80.0), (20.0, 0.0), (0.0, 10.0))
    r, g, b = rgb(painted(Overlay([ramp])), 50, 85)
    assert r > 60 and b > 60 and g < 10, "blended in the middle"


def test_a_picture_at_a_point_keeps_its_size(qtbot: QtBot) -> None:
    icon = QImage(32, 32, QImage.Format.Format_ARGB32_Premultiplied)
    icon.setDevicePixelRatio(2.0)
    picture = picture_at(icon, (5.0, 6.0))
    assert (picture.at, picture.across, picture.down) == ((5.0, 6.0), (16.0, 0.0), (0.0, 16.0))


def test_a_text_picture_is_centred_and_slanted(qtbot: QtBot) -> None:
    font = QFont()
    upright = text_picture("TOP", (255, 255, 255, 255), font, 2.0, (100.0, 50.0))
    assert upright is not None
    (ax, ay), (dx, dy) = upright.across, upright.down
    assert ay == 0 and dx == 0 and ax > 10 and dy > 5
    middle = (upright.at[0] + (ax + dx) / 2, upright.at[1] + (ay + dy) / 2)
    assert middle == (100.0, 50.0)
    assert upright.image.width() == round(2 * ax) or upright.image.width() == int(2 * ax) + 1
    assert upright.image.devicePixelRatio() == 2.0
    alphas = {upright.image.pixelColor(x, y).alpha() for x in range(0, 20) for y in range(0, 20)}
    assert 0 in alphas and max(alphas) > 200, "letters on transparency"

    slanted = text_picture(
        "TOP", (255, 255, 255, 255), font, 2.0, (100.0, 50.0), (0.5, 0.5), (-0.5, 0.5)
    )
    assert slanted is not None
    assert slanted.across == (ax * 0.5, ax * 0.5)
    assert slanted.down == (-dy * 0.5, dy * 0.5)
    (sx, sy), (tx, ty) = slanted.across, slanted.down
    assert (slanted.at[0] + (sx + tx) / 2, slanted.at[1] + (sy + ty) / 2) == (100.0, 50.0)

    assert text_picture("", (255, 255, 255, 255), font, 1.0, (0.0, 0.0)) is None


def test_the_gpu_gets_polygons_and_pictures_in_order(qtbot: QtBot) -> None:
    straight = QImage(2, 1, QImage.Format.Format_ARGB32)
    straight.fill(QColor(255, 0, 0, 128))
    picture = Picture(straight, (1.0, 2.0), (3.0, 0.0), (0.0, 4.0))
    empty = Picture(QImage(), (0.0, 0.0), (1.0, 0.0), (0.0, 1.0))
    items, _ = to_core(Overlay([DIAMOND, picture, empty]), QFont(), 1.0)
    assert items[0] == ("polygon", list(DIAMOND.points), BLUE)
    kind, width, height, pixels, at, across, down = items[1]
    assert (kind, width, height, at, across, down) == (
        "picture",
        2,
        1,
        (1.0, 2.0),
        (3.0, 0.0),
        (0.0, 4.0),
    )
    assert isinstance(pixels, bytes) and len(pixels) == 2 * 1 * 4
    assert pixels[:4] in (bytes((128, 0, 0, 128)), bytes((127, 0, 0, 128))), "premultiplied RGBA"
    assert len(items) == 2, "an empty picture is left out"


def test_painting_a_picture_leaves_the_painter_as_it_was() -> None:
    target = QImage(20, 20, QImage.Format.Format_RGB32)
    painter = QPainter(target)
    picture = Picture(image(RED), (0.0, 0.0), (5.0, 5.0), (-5.0, 5.0))
    paint(painter, Overlay([picture]))
    assert painter.transform().isIdentity()
    assert not painter.testRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    painter.end()
