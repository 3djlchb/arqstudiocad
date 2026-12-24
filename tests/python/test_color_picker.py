"""The color selector (ADR 0071): the drawing's colors, the index, RGB and
the books, in one dialog."""

import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QHelpEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog, QToolTip
from pytestqt.qtbot import QtBot
from test_workspaces import make_window

from arqstudiocad.core import CadApplication, CadColor, CadDocument
from arqstudiocad.i18n import set_language
from arqstudiocad.ui import color_picker, layers_panel
from arqstudiocad.ui.color_books import OWN, book_colors, book_names
from arqstudiocad.ui.color_fields import SwatchGrid
from arqstudiocad.ui.color_picker import (
    BOOKS,
    DRAWING,
    INDEX,
    RGB,
    ColorPickerDialog,
    color_details,
    color_name,
    matches_color,
    matching_index_colors,
)
from arqstudiocad.ui.properties_panel import _PICK_COLOR, _color_choices
from arqstudiocad.ui.theme import Theme, palette

TEAL = CadColor.from_rgb(0, 128, 128)
LEFT = Qt.MouseButton.LeftButton


@pytest.fixture(autouse=True)
def no_recent(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(color_picker, "_recent_colors", [])


@pytest.fixture
def drawing() -> CadDocument:
    """Two layers of color 30, one of 5, and two lines of their own teal."""
    document = CadApplication().create_document("colors")
    for name, color in (("Walls", 30), ("Roof", 30), ("Water", 5)):
        layer, _ = document.create_layer(name)
        document.set_layer_color(layer, CadColor.from_index(color))
    lines = [document.add_line((0, y), (1, y))[0] for y in range(2)]
    document.set_entity_color(lines, TEAL)
    return document


def picker_of(
    qtbot: QtBot,
    current: CadColor | None = None,
    document: CadDocument | None = None,
    allow_special: bool = True,
) -> ColorPickerDialog:
    picker = ColorPickerDialog(current, document=document, allow_special=allow_special)
    qtbot.addWidget(picker)
    picker.show()
    return picker


def shown(grid: SwatchGrid) -> list[CadColor]:
    return [each.color for each in grid.swatches]


def index_of(grid: SwatchGrid, color: int) -> int:
    return shown(grid).index(CadColor.from_index(color))


def click(grid: SwatchGrid, at: int) -> None:
    QTest.mouseClick(grid, LEFT, pos=grid.rect_of(at).center())


def test_index_search_matches_names_numbers_and_rgb_values() -> None:
    assert matching_index_colors("") == tuple(range(1, 256))
    assert matching_index_colors(color_name(CadColor.from_index(5))) == (5,)
    assert matching_index_colors("255") == (255,)
    assert 5 in matching_index_colors("0,0,255")
    assert matching_index_colors("0, 0, 255") == matching_index_colors("0,0,255")
    assert matches_color("#0080", "Teal", TEAL) and not matches_color("#81", "Teal", TEAL)


def test_a_search_has_no_accents_nor_capitals() -> None:
    assert matches_color("hormigon", "Hormigón claro", TEAL)
    assert matches_color("CLARO", "Hormigón claro", TEAL)


def test_the_drawings_colors_are_counted(drawing: CadDocument) -> None:
    used = {color: (layers, objects) for color, layers, objects in drawing.used_colors()}
    assert used[CadColor.from_index(30)] == (2, 0)
    assert used[TEAL] == (0, 2)
    assert CadColor.by_layer() not in used


def test_the_drawing_tab_shows_its_colors_in_each_order(qtbot: QtBot, drawing: CadDocument) -> None:
    water, roof = CadColor.from_index(5), CadColor.from_index(30)
    color_picker.remember_color(CadColor.from_index(200))
    color_picker.remember_color(water)
    picker = picker_of(qtbot, roof, drawing)
    assert picker.tabs.currentIndex() == DRAWING
    # The last one chosen first, one the drawing does not have too.
    assert shown(picker.grid)[:2] == [water, CadColor.from_index(200)]
    assert set(shown(picker.grid)) >= {roof, TEAL}
    chosen = picker.grid.chosen_at()
    assert chosen is not None and shown(picker.grid)[chosen] == roof

    picker.order.setCurrentIndex(picker.order.findData(color_picker.MOST_USED))
    assert set(shown(picker.grid)[:2]) == {roof, TEAL}
    assert shown(picker.grid)[-1] == CadColor.from_index(200)

    picker.order.setCurrentIndex(picker.order.findData(color_picker.BY_NUMBER))
    numbers = [color.index for color in shown(picker.grid)]
    assert numbers == [*sorted(n for n in numbers if n is not None), None]


def test_the_list_says_where_a_color_is_used(qtbot: QtBot, drawing: CadDocument) -> None:
    picker = picker_of(qtbot, None, drawing)
    picker.as_list.click()
    assert picker.named.currentWidget() is picker.list
    rows = {picker.list.item(at).text(): at for at in range(picker.list.count())}
    row = next(at for text, at in rows.items() if text.startswith("Color 30"))
    assert "Layers: 2 · Objects: 0" in picker.list.item(row).text()
    picker.list.setCurrentRow(row)
    assert picker.selected_color() == CadColor.from_index(30)
    picker.search.setText("teal is not a name here")
    assert picker.named.currentWidget() not in (picker.list, picker.grid_page)
    assert picker.selected_color() == CadColor.from_index(30)
    picker.search.setText("0,128,128")
    assert picker.list.count() == 1


def test_without_a_drawing_the_first_tab_has_the_recent_ones(qtbot: QtBot) -> None:
    assert picker_of(qtbot).grid.swatches == []
    color_picker.remember_color(TEAL)
    assert shown(picker_of(qtbot).grid) == [TEAL]


def test_the_index_has_the_255_and_the_search_dims_the_others(qtbot: QtBot) -> None:
    picker = picker_of(qtbot, CadColor.from_index(7))
    picker.tabs.setCurrentIndex(INDEX)
    grids = (picker.standard, picker.families, picker.grays)
    everyone = [color.index for grid in grids for color in shown(grid)]
    assert sorted(each for each in everyone if each is not None) == list(range(1, 256))
    # A family is a column: 10 over 11, 20 beside it.
    at = index_of(picker.families, 10)
    assert index_of(picker.families, 11) == at + 24
    assert index_of(picker.families, 20) == at + 1

    picker.search.setText("42")
    left = [
        grid.swatches[at].color.index
        for grid in grids
        for at in range(len(grid.swatches))
        if not grid.is_dimmed(at)
    ]
    assert left == [42]
    click(picker.families, index_of(picker.families, 43))
    assert picker.selected_color() == CadColor.from_index(7)
    click(picker.families, index_of(picker.families, 42))
    assert picker.selected_color() == CadColor.from_index(42)


def test_bylayer_and_byblock_only_where_they_are_a_color(qtbot: QtBot) -> None:
    picker = picker_of(qtbot)
    picker.tabs.setCurrentIndex(INDEX)
    by_layer = CadColor.by_layer()
    QTest.mouseClick(picker.special[by_layer], LEFT)
    assert picker.selected_color() == by_layer
    click(picker.standard, 2)
    assert picker.selected_color() == CadColor.from_index(3)
    assert not picker.special[by_layer].isChecked()
    assert not picker_of(qtbot, allow_special=False).special


def test_rgb_by_the_field_the_bar_the_numbers_and_the_code(qtbot: QtBot) -> None:
    picker = picker_of(qtbot, CadColor.from_rgb(255, 0, 0))
    picker.tabs.setCurrentIndex(RGB)
    tone = picker.tone
    QTest.mouseClick(tone, LEFT, pos=QPoint(tone.width() - 1, 0))
    assert picker.selected_color() == CadColor.from_rgb(255, 0, 0)
    bar = picker.hue
    QTest.mouseClick(bar, LEFT, pos=QPoint(round((bar.width() - 1) / 3), 5))
    rgb = picker.selected_color().rgb
    assert rgb is not None and rgb[1] == 255 and max(rgb[0], rgb[2]) < 6

    blue = picker.channels[2]
    blue.selectAll()
    QTest.keyClicks(blue, "200")
    assert picker.selected_color().rgb == (rgb[0], 255, 200)
    assert picker.code.text() == f"#{rgb[0]:02X}FFC8"
    picker.code.setText("")
    QTest.keyClicks(picker.code, "#12345")
    assert picker.selected_color().rgb == (rgb[0], 255, 200)
    QTest.keyClicks(picker.code, "6")
    assert picker.selected_color() == CadColor.from_rgb(0x12, 0x34, 0x56)
    assert [box.text() for box in picker.channels] == ["18", "52", "86"]


def test_a_number_out_of_range_is_not_taken_and_goes_back(qtbot: QtBot) -> None:
    picker = picker_of(qtbot, TEAL)
    picker.tabs.setCurrentIndex(RGB)
    red = picker.channels[0]
    for typed in ("256", "", "x"):
        red.selectAll()
        QTest.keyClick(red, Qt.Key.Key_Delete)
        QTest.keyClicks(red, typed)
        assert red.text() == typed
        red.editingFinished.emit()
        # What the 2 and the 5 of 256 gave, one after the other.
        assert [box.text() for box in picker.channels] == ["25", "128", "128"]
        assert picker.selected_color() == CadColor.from_rgb(25, 128, 128)


def test_what_is_being_typed_is_left_as_it_is(qtbot: QtBot) -> None:
    picker = picker_of(qtbot, TEAL)
    picker.tabs.setCurrentIndex(RGB)
    red = picker.channels[0]
    red.selectAll()
    QTest.keyClicks(red, "007")
    assert red.text() == "007"
    assert picker.selected_color() == CadColor.from_rgb(7, 128, 128)
    red.editingFinished.emit()
    assert red.text() == "7"


def test_a_gray_keeps_the_hue_it_was_taken_from(qtbot: QtBot) -> None:
    picker = picker_of(qtbot, CadColor.from_rgb(0, 0, 255))
    picker.tabs.setCurrentIndex(RGB)
    tone = picker.tone
    for _step in range(100):
        QTest.keyClick(tone, Qt.Key.Key_Left)
    assert picker.selected_color() == CadColor.from_rgb(255, 255, 255)
    QTest.mouseClick(tone, LEFT, pos=QPoint(tone.width() - 1, 0))
    assert picker.selected_color() == CadColor.from_rgb(0, 0, 255)


@pytest.mark.parametrize("theme", ["dark", "light"])
def test_the_numbers_are_read_in_both_themes(qtbot: QtBot, theme: Theme) -> None:
    app = QApplication.instance()
    assert isinstance(app, QApplication)
    before = app.palette()
    try:
        app.setPalette(palette(theme))
        picker = picker_of(qtbot, CadColor.from_rgb(88, 88, 88))
        picker.tabs.setCurrentIndex(RGB)
        image = picker.channels[0].grab(picker.channels[0].rect().adjusted(3, 3, -3, -3)).toImage()
        ground = image.pixelColor(0, 0).lightness()
        places = [(x, y) for x in range(image.width()) for y in range(image.height())]
        assert max(abs(image.pixelColor(*at).lightness() - ground) for at in places) > 100
    finally:
        app.setPalette(before)


def test_a_dark_color_does_not_move_the_hue(qtbot: QtBot) -> None:
    """Its RGB are few steps, which say a hue somewhat away."""
    picker = picker_of(qtbot, CadColor.from_rgb(255, 0, 0))
    picker.tabs.setCurrentIndex(RGB)
    picker.hue.changed.emit(0.55)
    bright = picker.selected_color()
    picker.tone.changed.emit(1.0, 0.02)
    assert picker.selected_color() != bright
    picker.tone.changed.emit(1.0, 1.0)
    assert picker.selected_color() == bright


def test_the_books_are_of_true_colors_with_their_names(qtbot: QtBot) -> None:
    picker = picker_of(qtbot)
    picker.tabs.setCurrentIndex(BOOKS)
    assert not picker.order.isVisibleTo(picker) and picker.book.isVisibleTo(picker)
    assert picker.book.count() == len(book_names())
    for at, book in enumerate(book_names()):
        named = book_colors(book)
        if book == OWN:  # none is saved here
            assert named == []
            continue
        assert len({name for name, _color in named}) == len(named) > 30
        assert all(color.rgb is not None for _name, color in named)
        picker.book.setCurrentIndex(at)
        assert shown(picker.grid) == [color for _name, color in named]
    picker.search.setText("teal")
    assert shown(picker.grid) == [TEAL]
    click(picker.grid, 0)
    assert picker.selected_color() == TEAL


def test_the_current_color_is_one_click_away(qtbot: QtBot) -> None:
    picker = picker_of(qtbot, TEAL)
    picker._select(CadColor.from_index(1))
    assert color_details(CadColor.from_index(1)) in picker.after.text()
    assert color_details(TEAL) in picker.before.text()
    QTest.mouseClick(picker.before, LEFT)
    assert picker.selected_color() == TEAL


def test_two_clicks_choose_and_close(qtbot: QtBot) -> None:
    picker = picker_of(qtbot)
    picker.tabs.setCurrentIndex(INDEX)
    at = index_of(picker.families, 30)
    QTest.mouseDClick(picker.families, LEFT, pos=picker.families.rect_of(at).center())
    assert picker.result() == QDialog.DialogCode.Accepted
    assert picker.selected_color() == CadColor.from_index(30)
    assert color_picker.recent_colors() == (CadColor.from_index(30),)


def test_giving_up_remembers_nothing(qtbot: QtBot) -> None:
    picker = picker_of(qtbot)
    picker._select(CadColor.from_index(30))
    picker.reject()
    assert color_picker.recent_colors() == ()


def test_the_arrows_go_along_a_grid_and_stop_at_its_edges(qtbot: QtBot) -> None:
    picker = picker_of(qtbot, CadColor.from_index(10))
    picker.tabs.setCurrentIndex(INDEX)
    keys = Qt.Key
    for key, now in ((keys.Key_Right, 20), (keys.Key_Down, 21), (keys.Key_Left, 11)):
        QTest.keyClick(picker.families, key)
        assert picker.selected_color() == CadColor.from_index(now)
    for key, now in ((keys.Key_Left, 11), (keys.Key_Up, 10), (keys.Key_Up, 10)):
        QTest.keyClick(picker.families, key)
        assert picker.selected_color() == CadColor.from_index(now)
    assert picker.families.accessibleDescription() == ""
    QTest.keyClick(picker.standard, keys.Key_Right)
    assert picker.selected_color() == CadColor.from_index(1)
    assert picker.standard.accessibleDescription() == "Red"


def test_a_colors_tip_says_what_it_is(qtbot: QtBot, drawing: CadDocument) -> None:
    picker = picker_of(qtbot, None, drawing)
    at = shown(picker.grid).index(CadColor.from_index(30))
    where = picker.grid.rect_of(at).center()
    event = QHelpEvent(QEvent.Type.ToolTip, where, picker.grid.mapToGlobal(where))
    QApplication.sendEvent(picker.grid, event)
    text = QToolTip.text()
    QToolTip.hideText()
    assert "Color 30" in text and "ACI 30" in text and "Layers: 2" in text


def test_a_grid_paints_each_color_and_marks_the_chosen(qtbot: QtBot) -> None:
    picker = picker_of(qtbot, CadColor.from_index(3))
    picker.tabs.setCurrentIndex(INDEX)
    grid = picker.standard
    image = grid.grab().toImage()
    ratio = image.devicePixelRatio()

    def pixel(at: int, inside: bool) -> tuple[int, int, int]:
        rect = grid.rect_of(at)
        point = QPointF(rect.center() if inside else rect.topLeft() + QPoint(5, -1)) * ratio
        color = image.pixelColor(point.toPoint())
        return color.red(), color.green(), color.blue()

    assert [pixel(at, True) for at in (0, 2, 4)] == [(255, 0, 0), (0, 255, 0), (0, 0, 255)]
    chosen = grid.palette().highlight().color()
    assert pixel(2, False) == (chosen.red(), chosen.green(), chosen.blue()) != pixel(1, False)


def test_the_layers_panel_gives_its_drawing(qtbot: QtBot, monkeypatch: pytest.MonkeyPatch) -> None:
    """The layers' selector has their drawing's colors, and no ByLayer."""
    seen: list[ColorPickerDialog] = []

    def exec_(picker: ColorPickerDialog) -> QDialog.DialogCode:
        seen.append(picker)
        return QDialog.DialogCode.Rejected

    monkeypatch.setattr(ColorPickerDialog, "exec", exec_)
    window = make_window(qtbot)
    document = window.session.new_document()
    layer, _ = document.create_layer("Walls")
    document.set_layer_color(layer, CadColor.from_index(30))
    window.layers_panel._pick_color(layer)
    assert CadColor.from_index(30) in shown(seen[0].grid)
    assert seen[0].selected_color() == CadColor.from_index(30) and not seen[0].special


def test_the_dialog_is_in_spanish(qtbot: QtBot) -> None:
    assert set_language("es")
    try:
        picker = picker_of(qtbot)
        titles = [picker.tabs.tabText(at) for at in range(picker.tabs.count())]
        assert titles == ["Dibujo", "Índice (ACI)", "RGB", "Libros"]
        assert ("Hormigón", CadColor.from_rgb(0x96, 0x95, 0x8E)) in book_colors("materials")
    finally:
        set_language("en")


def test_recent_colors_are_session_scoped_and_bounded() -> None:
    colors = [CadColor.from_rgb(index, index + 1, index + 2) for index in range(10)]
    for color in colors:
        color_picker.remember_color(color)

    assert color_picker.recent_colors() == tuple(reversed(colors[-8:]))


def test_properties_color_list_stops_at_light_gray_then_shows_recents(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    recent = [CadColor.from_index(42), CadColor.from_rgb(20, 40, 60)]
    monkeypatch.setattr(color_picker, "_recent_colors", recent)

    choices = _color_choices(CadColor.from_index(42))
    colors = [choice.value for choice in choices if isinstance(choice.value, CadColor)]

    assert [color.index for color in colors if color.index is not None] == [
        *list(range(1, 10)),
        42,
    ]
    assert CadColor.from_rgb(20, 40, 60) in colors
    assert CadColor.from_index(10) not in colors
    assert choices[-1].value == _PICK_COLOR

    layer_menu_colors = layers_panel.quick_color_choices()
    assert [color.index for color in layer_menu_colors if color.index is not None] == [
        *list(range(1, 10)),
        42,
    ]
    assert CadColor.from_rgb(20, 40, 60) in layer_menu_colors
    assert CadColor.from_index(10) not in layer_menu_colors


def test_color_picker_opens_within_available_screen_geometry(qtbot: QtBot) -> None:
    picker = picker_of(qtbot, CadColor.from_index(7))
    available = picker.screen().availableGeometry()

    assert picker.width() <= available.width() - 32
    assert picker.height() <= available.height() - 48


def test_the_rgb_fields_do_not_stretch_the_dialog(qtbot: QtBot) -> None:
    """They share their page's width, whatever the font would ask for."""
    picker = picker_of(qtbot)
    page = picker.tone.parentWidget()
    assert page is not None
    fields = (*picker.channels, picker.code)
    assert page.sizeHint().width() < sum(field.sizeHint().width() for field in fields)
