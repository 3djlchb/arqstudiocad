"""The dimension styles' preview (ADR 0059 delivery 8): each value that has
a look shows in it at once, in Modify and in the manager."""

import math

import pytest
from PySide6.QtGui import QColor, QFont, QFontDatabase, QFontMetricsF, QImage, QPainter, QPalette
from pytestqt.qtbot import QtBot

from arqstudiocad.core import CadApplication, CadColor, CadDocument
from arqstudiocad.ui.dialog_look import accent
from arqstudiocad.ui.dimension_preview import DimensionPreview, dash_pattern, letter
from arqstudiocad.ui.dimension_style_editor import DimensionStyleEditor
from arqstudiocad.ui.dimension_styles_dialog import DimensionStylesDialog

RED, GREEN, BLUE = (CadColor.from_index(i) for i in (1, 3, 5))


@pytest.fixture
def document() -> CadDocument:
    document = CadApplication().create_document("cotas")
    document.load_linetypes([("DASHED", "", [0.5, -0.25])])
    return document


@pytest.fixture
def editor(qtbot: QtBot, document: CadDocument) -> DimensionStyleEditor:
    settings = document.dimension_style_settings("ISO-25")
    editor = DimensionStyleEditor(document, "ISO-25", settings, "Modify")
    qtbot.addWidget(editor)
    return editor


def picture(preview: DimensionPreview) -> QImage:
    return preview.grab().toImage()


def inked(image: QImage, color: QColor) -> int:
    """How many of its pixels are drawn in ``color``, whole."""
    wanted = color.rgb()
    return sum(
        image.pixel(x, y) == wanted for y in range(image.height()) for x in range(image.width())
    )


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("DIMCLRD", RED),
        ("DIMLTYPE", "DASHED"),
        ("DIMLWD", 100),
        ("DIMSD1", True),
        ("DIMCLRE", GREEN),
        ("DIMLTEX1", "DASHED"),
        ("DIMLTEX2", "DASHED"),
        ("DIMLWE", 100),
        ("DIMSE1", True),
        ("DIMEXE", 3.0),
        ("DIMEXO", 3.0),
        ("DIMBLK1", "_DOT"),
        ("arrow_color", GREEN),
        ("DIMASZ", 5.0),
        ("DIMCLRT", BLUE),
        ("DIMTXT", 5.0),
        ("DIMTAD", 0),
        ("DIMJUST", 1),
        ("DIMGAP", 2.0),
        ("DIMTIH", True),
        ("DIMSCALE", 2.0),
        ("DIMLUNIT", 1),
        ("DIMDEC", 0),
        ("DIMDSEP", "."),
        ("DIMRND", 5.0),
        ("DIMPOST", "<> mm"),
        ("DIMLFAC", 2.0),
        ("DIMZIN", 0),
        ("DIMAUNIT", 3),
        ("DIMADEC", 2),
    ],
)
def test_a_value_changed_shows_at_once(
    editor: DimensionStyleEditor, key: str, value: object
) -> None:
    before = picture(editor.preview)
    assert editor.values()[key] != value
    editor.set_value(key, value)
    assert picture(editor.preview) != before


@pytest.mark.parametrize("ground", ["#ffffff", "#1e1e20"])
def test_each_part_is_drawn_in_its_own_color(editor: DimensionStyleEditor, ground: str) -> None:
    # Both themes: an earlier test may have left either.
    palette = editor.preview.palette()
    palette.setColor(QPalette.ColorRole.Base, QColor(ground))
    editor.preview.setPalette(palette)
    editor.preview.zoom_button.hide()  # its icon has some of the orange
    editor.preview.setFixedSize(600, 460)
    own = accent(editor.preview.palette())
    # Thick lines: some pixels are the color whole, not blended.
    for key, value in (("DIMLWD", 100), ("DIMLWE", 100), ("DIMTXT", 5.0)):
        editor.set_value(key, value)
    colors = [QColor(*color.display_rgb()) for color in (RED, GREEN, BLUE)]
    assert inked(picture(editor.preview), own) > 100, "ByBlock: the house orange"
    for key, color, shown in zip(
        ("DIMCLRD", "DIMCLRE", "DIMCLRT"), (RED, GREEN, BLUE), colors, strict=True
    ):
        assert inked(picture(editor.preview), shown) == 0
        editor.set_value(key, color)
        assert inked(picture(editor.preview), shown) > 10, key
    assert inked(picture(editor.preview), own) == 0, "nothing left in the orange"


def test_the_arrows_are_drawn_as_the_line_or_in_their_own_color(
    editor: DimensionStyleEditor,
) -> None:
    preview = editor.preview
    preview.setFixedSize(600, 460)
    red, green = (QColor(*color.display_rgb()) for color in (RED, GREEN))
    editor.set_value("DIMASZ", 5.0)
    editor.set_value("DIMCLRD", RED)
    line_and_arrows = inked(picture(preview), red)
    editor.set_value("arrow_color", GREEN)
    arrows = inked(picture(preview), green)
    assert arrows > 100
    # What was red is still drawn, the arrows of it in green.
    assert line_and_arrows - arrows <= inked(picture(preview), red) < line_and_arrows
    # An open arrow, lines alone, too.
    editor.set_value("DIMLWD", 100)
    for key in ("DIMBLK1", "DIMBLK2"):
        editor.set_value(key, "_OPEN")
    assert inked(picture(preview), green) > 100
    # A color that depends on the dimension, in the house orange.
    editor.set_value("arrow_color", CadColor.by_layer())
    assert preview.ink("arrow", editor.values()) == accent(preview.palette())
    editor.set_value("arrow_color", None)
    assert preview.ink("arrow", editor.values()) == red
    assert preview.width_of("arrow", {"DIMLWD": 100}) == preview.width_of("line", {"DIMLWD": 100})


def test_the_manager_s_preview_shows_the_arrows_set(qtbot: QtBot, document: CadDocument) -> None:
    preview = DimensionPreview()
    qtbot.addWidget(preview)
    preview.setFixedSize(600, 460)
    preview.show_style(document, "ISO-25", None)
    green = QColor(*GREEN.display_rgb())
    assert inked(picture(preview), green) == 0
    document.set_dimension_style("ISO-25", {"arrow_color": GREEN, "DIMASZ": 5.0})
    preview.show_style(document, "ISO-25", None)
    assert inked(picture(preview), green) > 100


def test_a_color_like_the_ground_is_drawn_as_text(editor: DimensionStyleEditor) -> None:
    base = editor.preview.palette().base().color()
    same = CadColor.from_rgb(base.red(), base.green(), base.blue())
    ink = editor.preview.ink("line", {"DIMCLRD": same})
    assert ink == editor.preview.palette().text().color()


def test_each_lineweight_is_told_from_the_next() -> None:
    weights = [30, 35, 40, 50, 100, 211]
    widths = [DimensionPreview.width_of("line", {"DIMLWD": w}) for w in weights]
    assert widths == sorted(set(widths))
    assert abs(widths[-1] - 7.97) < 0.01, "2.11 mm at 96 pixels to the inch"
    thin = [DimensionPreview.width_of("line", {"DIMLWD": w}) for w in (-3, -2, -1)]
    assert thin == [1.2] * 3, "no width of its own"


def test_a_linetype_is_a_pens_dashes() -> None:
    assert dash_pattern([], 1.0) == dash_pattern([1.0], 1.0) == []
    assert dash_pattern([0.5, -0.25], 1.0) == [12.0, 6.0]
    assert dash_pattern([0.5, -0.25], 2.0) == [6.0, 3.0], "in the pen's widths"
    assert dash_pattern([-0.25, 0.5], 1.0) == [12.0, 6.0], "a dash first"
    assert dash_pattern([1.0, -1.0, 1.0], 1.0) == [12.0, 6.0], "its ends joined"
    assert dash_pattern([0.0, -1.0], 1.0) == [1.0, 18.0], "a dot"


def ink_of(family: str, text: str) -> int:
    """How many pixels ``text`` darkens in ``family``."""
    image = QImage(400, 80, QImage.Format.Format_RGB32)
    image.fill(0xFFFFFF)
    painter = QPainter(image)
    painter.setFont(QFont(family, 24))
    painter.drawText(4, 60, text)
    painter.end()
    return sum(image.pixelColor(x, y).lightness() < 128 for x in range(400) for y in range(80))


def families() -> list[str]:
    """Two fonts whose letters differ, if the system has them."""
    found: dict[int, str] = {}
    for family in QFontDatabase.families():
        # Without fonts (Windows's CI) every letter is the same empty box.
        if ink_of(family, "W") != ink_of(family, "."):
            found.setdefault(ink_of(family, "30 R15 H"), family)
        if len(found) == 2:
            break
    return list(found.values())


def test_the_text_is_drawn_in_its_styles_font(
    editor: DimensionStyleEditor, document: CadDocument
) -> None:
    fonts = families()
    if len(fonts) < 2:
        pytest.skip("no two fonts here")
    looks = [picture(editor.preview)]
    for name, family, width in (("A", fonts[0], 1.0), ("B", fonts[1], 1.0), ("C", fonts[1], 1.6)):
        document.create_text_style(name)
        style = document.text_style(name)
        assert style is not None
        document.set_text_style(
            name, style.replace(font_family=family, font_file="x.ttf", width_factor=width)
        )
        editor.set_value("DIMTXSTY", name)
        looks.append(picture(editor.preview))
    assert all(a != b for i, a in enumerate(looks) for b in looks[:i])


def test_the_object_keeps_its_place_while_values_change(editor: DimensionStyleEditor) -> None:
    def object_lines() -> list[object]:
        return [p for part, _l, _f, p in editor.preview.sample()[0] if part == "object"]

    before = object_lines()
    assert len(before) == 5
    editor.set_value("DIMTXT", 2.6)
    editor.set_value("DIMASZ", 1.0)
    first, second = before[0], object_lines()[0]
    assert isinstance(first, list) and isinstance(second, list)
    for (x, y), (x2, y2) in zip(first, second, strict=True):
        assert abs(x - x2) < 3 and abs(y - y2) < 3, "never fitted again to a small change"


def test_the_manager_shows_the_style_as_it_is_set(qtbot: QtBot, document: CadDocument) -> None:
    dialog = DimensionStylesDialog(document, lambda changes: changes)
    qtbot.addWidget(dialog)
    before = picture(dialog.preview)
    document.set_dimension_style("ISO-25", {"DIMCLRD": RED, "DIMLWD": 100})
    dialog.refresh("ISO-25")
    after = picture(dialog.preview)
    assert after != before
    assert inked(after, QColor(*RED.display_rgb())) > 20


def borrowing() -> str | None:
    """A font of another alphabet that takes its Latin letters from another
    font, which are not as tall as its own metrics say."""
    systems = QFontDatabase.WritingSystem
    latin = set(QFontDatabase.families(systems.Latin))
    for system in (systems.Arabic, systems.Hebrew, systems.Gujarati, systems.Devanagari):
        for family in QFontDatabase.families(system):
            font = QFont(family)
            font.setPixelSize(100)
            metrics = QFontMetricsF(font)
            drawn = metrics.tightBoundingRect("H").height()
            if family not in latin and abs(metrics.capHeight() - drawn) > 0.1 * drawn:
                return family
    return None


@pytest.mark.parametrize("which", ["first", "borrowing"])
def test_a_text_is_as_wide_as_its_width_factor_and_as_tall_as_it_says(
    qtbot: QtBot, which: str
) -> None:
    family = next(iter(families()), None) if which == "first" else borrowing()
    if family is None:
        pytest.skip("no such font here")

    def box(width_factor: float, angle: float = 0.0) -> tuple[int, int]:
        image = QImage(400, 400, QImage.Format.Format_RGB32)
        image.fill(0xFFFFFF)
        painter = QPainter(image)
        letter(painter, ("HH", (200, 200), 40.0, angle), family, width_factor, 0.0)
        painter.end()
        dark = [
            (x, y)
            for x in range(400)
            for y in range(400)
            if image.pixelColor(x, y).lightness() < 128
        ]
        xs, ys = [x for x, _y in dark], [y for _x, y in dark]
        assert abs((min(xs) + max(xs)) / 2 - 200) < 6 and abs((min(ys) + max(ys)) / 2 - 200) < 3
        return max(xs) - min(xs) + 1, max(ys) - min(ys) + 1

    wide, tall = box(1.0)
    assert abs(tall - 40) <= 2, "its capitals' height"
    wider, as_tall = box(2.0)
    assert abs(wider - 2 * wide) <= 3 and abs(as_tall - tall) <= 1
    upright, _ = box(1.0, math.pi / 2)
    assert abs(upright - tall) <= 2, "turned: read upwards"
