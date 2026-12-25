"""Interface Settings > Predefined Lists (ADR 0060 D5): each dropdown opens
as the user says (its rows, bar, width, search, samples, order), kept by its
fixed key; and the page where the user says so."""

import ast
from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtCore import QPoint, QSettings, QSize, Qt
from PySide6.QtGui import QFontDatabase
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QComboBox, QListWidget, QWidget
from pytestqt.qtbot import QtBot
from test_dropdown_rows import SOURCES
from test_ribbon_text_group import add_style, group_of, style_of
from test_workspaces import make_window, ribbon

from arqstudiocad.core import CadUnits
from arqstudiocad.i18n import set_language
from arqstudiocad.ui import interface_settings_dialog as dialog_module
from arqstudiocad.ui.app_style import Dropdown, install_style
from arqstudiocad.ui.block_data_dialog import BlockDataDialog
from arqstudiocad.ui.interface_settings_dialog import Choices, default_order
from arqstudiocad.ui.list_settings import (
    DEFAULTS,
    ListSettings,
    ordered_rows,
    save_settings,
    saved_settings,
    settings_in_use,
    settings_of,
    use_settings,
)
from arqstudiocad.ui.predefined_lists import DRAWING, example_drawing, predefined_lists
from arqstudiocad.ui.predefined_lists_page import CONTROL_WIDTH, PredefinedListsPage
from arqstudiocad.ui.property_grid import PropertyGrid, list_key
from arqstudiocad.ui.ribbon_controls import (
    CurrentLayerControl,
    CurrentLinetypeControl,
)
from arqstudiocad.ui.units_dialog import UnitsDialog

KEY = "ribbon.layer"
#: The widgets a test's lists are in, alive until it ends.
KEPT: list[QWidget] = []
LISTS = {each.key: each for group in predefined_lists() for each in group.lists}


@pytest.fixture(autouse=True)
def app(qapp: QApplication) -> Iterator[QApplication]:
    original = qapp.style().name()
    install_style(qapp)
    yield qapp
    KEPT.clear()
    use_settings({})
    qapp.setStyle(original)


def opened(qtbot: QtBot, names: list[str], look: ListSettings = DEFAULTS) -> Dropdown:
    """A dropdown of ``names``, open as ``look``."""
    use_settings({KEY: look})
    parent = QWidget()
    KEPT.append(parent)
    parent.resize(400, 60)
    box = Dropdown(KEY, parent)
    box.setFixedWidth(120)
    box.addItems(names)
    parent.show()
    box.showPopup()
    qtbot.waitUntil(box.view().isVisible)
    return box


def seen(box: QComboBox) -> list[str]:
    """The rows of the open list, from top to bottom, those out of sight
    too."""
    view = box.view()
    places = {}
    for row in range(box.count()):
        index = box.model().index(row, 0)
        rect = view.visualRect(index)
        if rect.height() > 0:
            places[rect.top()] = box.itemText(row)
    return [places[top] for top in sorted(places)]


def in_sight(box: QComboBox) -> int:
    area = box.view().viewport().rect()
    rects = [box.view().visualRect(box.model().index(row, 0)) for row in range(box.count())]
    return sum(1 for rect in rects if rect.height() > 0 and area.contains(rect))


def field_of(box: Dropdown):  # type: ignore[no-untyped-def]
    assert box._search is not None
    return box._search.field


def names(count: int) -> list[str]:
    return [f"Layer {number}" for number in range(count)]


# How a list opens


@pytest.mark.parametrize("rows", [5, 10, 17])
def test_a_list_opens_with_the_rows_it_is_given(qtbot: QtBot, rows: int) -> None:
    for search in ("never", "always"):
        box = opened(qtbot, names(40), ListSettings(rows=rows, search=search))
        assert in_sight(box) == rows, search
        box.hidePopup()


def test_a_short_list_has_a_bar_only_when_asked(qtbot: QtBot) -> None:
    box = opened(qtbot, names(3))
    assert not box.view().verticalScrollBar().isVisible()
    box.hidePopup()
    box = opened(qtbot, names(3), ListSettings(bar="always"))
    assert box.view().verticalScrollBar().isVisible()
    assert in_sight(box) == 3


def test_a_list_opens_as_wide_as_its_control_when_asked(qtbot: QtBot) -> None:
    long = [*names(3), "A layer name far longer than its control, by a good deal"]
    box = opened(qtbot, long, ListSettings(width="control"))
    assert box.view().window().width() <= box.width()
    box.hidePopup()
    box = opened(qtbot, long)
    assert box.view().window().width() > box.width()


def test_the_bar_does_not_cover_the_longest_row(qtbot: QtBot) -> None:
    box = opened(qtbot, [*names(20), "A layer name far longer than its control"])
    view = box.view()
    assert view.verticalScrollBar().isVisible()
    assert view.sizeHintForColumn(0) <= view.viewport().width()


@pytest.mark.parametrize(
    ("search", "count", "shown"),
    [
        ("long", 11, True),
        ("long", 10, False),
        ("always", 2, True),
        ("never", 40, False),
    ],
)
def test_the_search_field_shows_as_its_setting_says(
    qtbot: QtBot, search: str, count: int, shown: bool
) -> None:
    box = opened(qtbot, names(count), ListSettings(search=search))
    assert (box._search is not None and box._search.isVisible()) == shown


def test_a_list_that_no_longer_needs_its_field_loses_it(qtbot: QtBot) -> None:
    box = opened(qtbot, names(30))
    tall = box.view().window().height()
    box.hidePopup()
    use_settings({KEY: ListSettings(search="never")})
    box.showPopup()
    assert box._search is not None and not box._search.isVisible()
    assert box.view().window().height() < tall
    assert in_sight(box) == 10


def test_typing_filters_the_rows_and_enter_takes_the_first(qtbot: QtBot) -> None:
    box = opened(qtbot, ["Walls", "Doors", *names(12), "Baños", "Bañera"])
    chosen: list[int] = []
    box.activated.connect(chosen.append)
    assert field_of(box).hasFocus(), "typed in at once"
    QTest.keyClicks(field_of(box), "BANO")
    assert seen(box) == ["Baños"], "any case, with or without accents"
    QTest.keyClick(field_of(box), Qt.Key.Key_Return)
    assert not box.view().isVisible()
    assert box.currentText() == "Baños" and chosen == [14]


def test_the_arrows_go_through_the_rows_left(qtbot: QtBot) -> None:
    box = opened(qtbot, [*names(12), "Doors", "Walls", "Windows"])
    QTest.keyClicks(field_of(box), "w")
    assert seen(box) == ["Walls", "Windows"]
    QTest.keyClick(field_of(box), Qt.Key.Key_Down)
    QTest.keyClick(field_of(box), Qt.Key.Key_Enter)
    assert box.currentText() == "Windows"


def test_enter_takes_nothing_when_no_row_is_left(qtbot: QtBot) -> None:
    box = opened(qtbot, names(12))
    QTest.keyClicks(field_of(box), "nothing like it")
    assert seen(box) == []
    chosen: list[int] = []
    box.activated.connect(chosen.append)
    QTest.keyClick(field_of(box), Qt.Key.Key_Return)
    assert chosen == [] and box.view().isVisible()
    QTest.keyClick(field_of(box), Qt.Key.Key_Escape)
    assert not box.view().isVisible()


def test_a_list_opens_whole_again_after_a_search(qtbot: QtBot) -> None:
    box = opened(qtbot, names(12))
    QTest.keyClicks(field_of(box), "3")
    assert seen(box) == ["Layer 3"]
    QTest.keyClick(field_of(box), Qt.Key.Key_Escape)
    box.showPopup()
    assert field_of(box).text() == ""
    assert len(seen(box)) == 12 and in_sight(box) == 10


def test_a_press_on_the_field_leaves_the_list_open(qtbot: QtBot) -> None:
    box = opened(qtbot, names(12))
    bar = box._search
    assert bar is not None
    QTest.mouseClick(bar, Qt.MouseButton.LeftButton, pos=QPoint(1, 1))
    QTest.mouseClick(bar.field, Qt.MouseButton.LeftButton)
    assert box.view().isVisible()


# The alphabetical order


def test_the_order_keeps_what_belongs_first_and_last() -> None:
    rows = ["b", "ByBlock", "Ábaco", "item 10", "Other…", None, "item 9", "ByLayer", "A"]
    assert [rows[row] for row in ordered_rows(rows)] == [
        "ByLayer",
        "ByBlock",
        "A",
        "Ábaco",
        "b",
        "item 9",
        "item 10",
        None,
        "Other…",
    ]


def test_the_order_knows_bylayer_in_the_user_s_language() -> None:
    set_language("es")
    rows = ["Azul", "Por bloque", "Por capa"]
    assert [rows[row] for row in ordered_rows(rows)] == ["Por capa", "Por bloque", "Azul"]


def test_an_alphabetical_list_keeps_its_rows_numbers(qtbot: QtBot) -> None:
    box = opened(qtbot, ["Walls", "Doors", "ByLayer"], ListSettings(order="alphabetical"))
    chosen: list[int] = []
    box.activated.connect(chosen.append)
    assert seen(box) == ["ByLayer", "Doors", "Walls"]
    row = box.view().visualRect(box.model().index(1, 0))
    QTest.mouseMove(box.view().viewport(), row.center())
    QTest.mouseClick(box.view().viewport(), Qt.MouseButton.LeftButton, pos=row.center())
    qtbot.waitUntil(lambda: not box.view().isVisible())
    assert box.currentText() == "Doors" and chosen == [1]
    assert [box.itemText(row) for row in range(3)] == ["Walls", "Doors", "ByLayer"]
    # Down in the open list goes to the row under it, not to the next one.
    box.showPopup()
    QTest.keyClick(box.view(), Qt.Key.Key_Down)
    QTest.keyClick(box.view(), Qt.Key.Key_Return)
    assert box.currentText() == "Walls"
    use_settings({})
    box.showPopup()
    assert seen(box) == ["Walls", "Doors", "ByLayer"], "the drawing's order again"


def test_an_alphabetical_list_looks_as_any_other(qtbot: QtBot) -> None:
    plain = opened(qtbot, names(30))
    size = plain.view().window().size()
    row = plain.view().visualRect(plain.model().index(0, 0)).size()
    plain.hidePopup()
    box = opened(qtbot, names(30), ListSettings(order="alphabetical"))
    assert box.view().window().size() == size
    qtbot.waitUntil(lambda: box.view().visualRect(box.model().index(0, 0)).size() == row)
    assert in_sight(box) == 10
    QTest.keyClicks(field_of(box), "Layer 2")
    assert seen(box)[:3] == ["Layer 2", "Layer 20", "Layer 21"]


def layers_window(qtbot: QtBot):  # type: ignore[no-untyped-def]
    window = make_window(qtbot)
    document = window.session.new_document()
    for name in ("Walls", "Doors", "Axes"):
        _layer, changes = document.create_layer(name)
        window.session.report(document, changes)
    ribbon(window)
    control = next(c for c in window.findChildren(CurrentLayerControl) if c.isVisible())
    return document, control


def test_the_layer_list_s_states_are_clicked_in_any_order(qtbot: QtBot) -> None:
    document, control = layers_window(qtbot)
    use_settings({KEY: ListSettings(order="alphabetical")})
    control.showPopup()
    qtbot.waitUntil(control.view().isVisible)
    assert seen(control) == ["0", "Axes", "Doors", "Walls"]
    assert control.view().iconSize() == control.iconSize()
    doors = control.findText("Doors")
    index = control.model().index(doors, 0)
    assert control._states is not None and control.itemDelegate() is control._states
    rect = control._states.sample_rect(control.view(), index)
    QTest.mouseClick(
        control.view().viewport(), Qt.MouseButton.LeftButton, pos=rect.topLeft() + QPoint(5, 5)
    )
    off = [layer.name for layer in document.get_layers() if not layer.is_visible]
    assert off == ["Doors"]
    assert control.view().isVisible(), "it stays open"
    control.hidePopup()


def test_the_text_style_s_picture_follows_an_alphabetical_list(qtbot: QtBot) -> None:
    window = make_window(qtbot)
    window.session.new_document()
    add_style(window, "Aa")
    ribbon(window).setCurrentIndex([t.name for t in ribbon(window).tabs].index("annotate"))
    control = style_of(group_of(window, "text"))
    use_settings({"ribbon.text_style": ListSettings(order="alphabetical")})
    control.showPopup()
    qtbot.waitUntil(control.view().isVisible)
    assert seen(control)[:2] == ["Aa", "Standard"]
    QTest.keyClick(control.view(), Qt.Key.Key_Up)
    assert control.view().currentIndex().row() == control.findText("Aa")
    assert control.peek is not None and control.peek.isVisible()
    control.hidePopup()


def test_a_separator_is_a_line_in_any_order(qtbot: QtBot) -> None:
    for order in ("drawing", "alphabetical"):
        box = opened(qtbot, ["b", "a"], ListSettings(order=order))
        box.hidePopup()
        box.insertSeparator(2)
        box.addItem("More…")
        box.showPopup()
        view = box.view()
        line = view.visualRect(box.model().index(2, 0))
        assert 0 < line.height() < view.visualRect(box.model().index(0, 0)).height()
        drawn = view.viewport().grab(line.adjusted(0, -2, 0, 2)).toImage()
        ratio = drawn.devicePixelRatio()
        middle = [drawn.pixelColor(int(10 * ratio), y).name() for y in range(drawn.height())]
        assert len(set(middle)) > 1, f"{order}: nothing drawn"
        assert seen(box)[-1] == "More…"
        box.hidePopup()


# The samples


def test_a_list_can_leave_its_samples_out(qtbot: QtBot) -> None:
    window = make_window(qtbot)
    window.session.new_document()
    control = window.findChildren(CurrentLinetypeControl)[0]
    control.showPopup()
    assert control.view().iconSize() == control.iconSize()
    control.hidePopup()
    use_settings({"ribbon.linetype": ListSettings(samples=False)})
    control.showPopup()
    assert control.view().iconSize() == QSize(0, 0)
    control.hidePopup()
    use_settings({})
    control.showPopup()
    assert control.view().iconSize() == control.iconSize()
    control.hidePopup()


def test_a_layer_s_states_stay_without_its_color(qtbot: QtBot) -> None:
    _document, control = layers_window(qtbot)
    closed = control.itemIcon(0).pixmap(control.iconSize()).toImage()
    use_settings({KEY: ListSettings(samples=False)})
    control.showPopup()
    plain = control.itemIcon(0).pixmap(control.iconSize()).toImage()
    half = closed.width() // 2
    assert plain.copy(0, 0, half, closed.height()) == closed.copy(0, 0, half, closed.height())
    assert plain != closed, "no color"
    control.hidePopup()
    assert control.itemIcon(0).pixmap(control.iconSize()).toImage() == closed


# The settings file


def test_the_settings_come_back_as_kept(tmp_path: Path) -> None:
    file = str(tmp_path / "settings.ini")
    lists = {
        KEY: ListSettings(17, "always", "control", "never", False, "alphabetical"),
        "units.insertion": ListSettings(rows=22),
    }
    settings = QSettings(file, QSettings.Format.IniFormat)
    save_settings(settings, lists)
    settings.sync()
    kept = QSettings(file, QSettings.Format.IniFormat)
    assert saved_settings(kept) == lists
    assert str(kept.value("dropdowns/units.insertion/rows")) == "22"
    assert not kept.contains("dropdowns/units.insertion/bar"), "a default is not kept"
    save_settings(kept, {})
    assert saved_settings(kept) == {} and not kept.allKeys()


def test_a_setting_that_makes_no_sense_is_its_default(tmp_path: Path) -> None:
    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    for name, value in (("rows", "300"), ("bar", "sideways"), ("order", "alphabetical")):
        settings.setValue(f"dropdowns/{KEY}/{name}", value)
    settings.setValue("dropdowns/ribbon.color/rows", "many")
    assert saved_settings(settings) == {KEY: ListSettings(order="alphabetical")}


# Every dropdown is on the page


def used_keys() -> dict[str, str]:
    """Each key given to a dropdown in the sources, and where: a name of
    ``KEY``, a call's first argument, an f-string's beginning."""
    found: dict[str, str] = {}
    for path in SOURCES.rglob("*.py"):
        if path.name == "app_style.py":
            continue
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            where = f"{path.name}:{getattr(node, 'lineno', 0)}"
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                other = path.name in ("renderer.py", "main_window.py", "options_dialog.py")
                grid = path.name.endswith(("property_grid.py", "_properties.py", "_panel.py"))
                name = node.func.id
                if name not in ("Dropdown", "ColorChoice") and (name != "Choice" or other or grid):
                    continue
                assert node.args, f"{where}: a dropdown without a key"
                key = node.args[0]
                if isinstance(key, ast.Constant):
                    found[str(key.value)] = where
                elif isinstance(key, ast.JoinedStr) and isinstance(key.values[0], ast.Constant):
                    found[str(key.values[0].value)] = where
                else:
                    assert path.name == "property_grid.py", f"{where}: not a fixed key"
            elif isinstance(node, ast.ClassDef):
                for each in node.body:
                    if (
                        isinstance(each, ast.Assign)
                        and isinstance(each.targets[0], ast.Name)
                        and each.targets[0].id == "KEY"
                        and isinstance(each.value, ast.Constant)
                        and each.value.value
                    ):
                        found[str(each.value.value)] = where
    return found


def test_every_dropdown_of_the_sources_is_on_the_page() -> None:
    used = used_keys()
    assert len(used) > 50
    for key, where in used.items():
        known = key in LISTS or (key.endswith(".") and any(k.startswith(key) for k in LISTS))
        assert known, f"{where}: {key} is not in predefined_lists"
    for key in LISTS:
        made = key in used or any(u.endswith(".") and key.startswith(u) for u in used)
        assert made or key.startswith("properties.") or key == "ribbon.visual_style", (
            f"{key}: no dropdown has it"
        )


def test_every_dropdown_of_the_window_is_on_the_page(qtbot: QtBot) -> None:
    window = make_window(qtbot)
    document = window.session.new_document()
    line, changes = document.add_line((0.0, 0.0), (5.0, 5.0))
    window.session.report(document, changes)
    window.session.select(document, [line])
    boxes = window.findChildren(Dropdown)
    keys = {box.key for box in boxes}
    assert keys <= set(LISTS), keys - set(LISTS)
    assert {"ribbon.layer", "properties.layer", "properties.color"} <= keys
    grid = window.findChildren(PropertyGrid)
    assert grid and list_key("dimension.arrow1") in LISTS
    assert {list_key(p) for p in ("current_linetype", "spline.point", "block_data.currency")} <= (
        set(LISTS)
    )
    line, _ = document.add_line((0.0, 0.0), (1.0, 0.0))
    document.create_block("MESA", (0.0, 0.0), [line])
    # Their keys are made of a prefix and a name: the sources do not say them.
    for dialog in (UnitsDialog(CadUnits()), BlockDataDialog(document, "MESA")):
        qtbot.addWidget(dialog)
        found = {box.key for box in dialog.findChildren(Dropdown)}
        assert found and found <= set(LISTS), found - set(LISTS)


def test_each_list_shows_its_own_rows(qtbot: QtBot, monkeypatch: pytest.MonkeyPatch) -> None:
    # Fonts known beforehand: Windows' continuous integration has none.
    fonts = ["@Upright", "One Sans", "Two Serif"]
    monkeypatch.setattr(QFontDatabase, "families", staticmethod(lambda: fonts))
    monkeypatch.setattr(QFontDatabase, "isPrivateFamily", staticmethod(lambda _family: False))
    document = example_drawing()
    assert [name for name, _icon in LISTS["text_styles.font"].rows(document)] == fonts[1:]
    for key, each in LISTS.items():
        rows = each.rows(document)
        assert len(rows) >= (1 if each.holds == DRAWING else 2), key
        assert any(icon is not None for _name, icon in rows) == each.samples, key
        assert all(name is None or name.strip() for name, _icon in rows), key


def test_the_preview_shows_the_same_rows_as_the_list(qtbot: QtBot) -> None:
    """The ribbon's and the units' lists, against the real ones."""
    window = make_window(qtbot)
    document = window.session.new_document()
    dialog = UnitsDialog(CadUnits())
    qtbot.addWidget(dialog)
    compared = set()
    for box in (*window.findChildren(Dropdown), *dialog.findChildren(Dropdown)):
        # What was used last, and the templates of this computer, differ.
        if box.key in ("ribbon.text_height", "blocks.template") or box.key in compared:
            continue
        if not box.count() or box.key.endswith("_precision"):
            continue
        rows = [name or "" for name, _icon in LISTS[box.key].rows(document)]
        assert [box.itemText(row) for row in range(box.count())] == rows, box.key
        compared.add(box.key)
    assert {"ribbon.layer", "ribbon.color", "ribbon.lineweight", "units.insertion"} <= compared


# The page


@pytest.fixture
def page(qtbot: QtBot) -> PredefinedListsPage:
    page = PredefinedListsPage({})
    qtbot.addWidget(page)
    page.resize(1100, 600)
    page.show()
    return page


def box_at(page: PredefinedListsPage, key: str) -> QPoint:
    """The middle of the box of the row of ``key``."""
    item = page._items[key]
    page.tree.scrollToItem(item)
    rect = page.tree.visualItemRect(item)
    return QPoint(rect.left() + 9, rect.center().y())


def click(page: PredefinedListsPage, at: QPoint) -> None:
    QTest.mouseClick(page.tree.viewport(), Qt.MouseButton.LeftButton, pos=at)


def test_a_click_on_a_name_or_on_its_box(page: PredefinedListsPage) -> None:

    def keys() -> list[str]:
        return [each.key for each in page.chosen()]

    assert keys() == ["ribbon.layer"]
    click(page, box_at(page, "ribbon.color"))
    assert keys() == ["ribbon.layer", "ribbon.color"], "the box adds it"
    click(page, box_at(page, "ribbon.layer"))
    assert keys() == ["ribbon.color"], "and takes it away"
    click(page, box_at(page, "ribbon.lineweight") + QPoint(60, 0))
    assert keys() == ["ribbon.lineweight"], "the name, that one alone"
    page.tree.setCurrentItem(page._items["ribbon.layer"])
    QTest.keyClick(page.tree, Qt.Key.Key_Space)
    assert keys() == ["ribbon.layer", "ribbon.lineweight"]
    click(page, box_at(page, "ribbon.color") + QPoint(60, 0))
    assert keys() == ["ribbon.color"], "after the keyboard too"


def test_a_group_is_chosen_whole(page: PredefinedListsPage) -> None:
    title = page.tree.topLevelItem(1)
    assert title is not None
    rect = page.tree.visualItemRect(title)
    across = page.tree.columnViewportPosition(1) + 10
    click(page, QPoint(across, rect.center().y()))
    assert [each.key for each in page.chosen()] == [
        "ribbon.text_style",
        "ribbon.text_height",
        "ribbon.text_justify",
        "ribbon.dimension_style",
    ]


def test_the_search_and_the_filters_leave_some_lists(page: PredefinedListsPage) -> None:
    for name, prefixes in (
        ("ribbon", ("ribbon.",)),
        ("palettes", ("properties.", "blocks.")),
    ):
        QTest.mouseClick(chip(page, name), Qt.MouseButton.LeftButton)
        assert page._items
        assert all(key.startswith(prefixes) for key in page._items), name
    QTest.mouseClick(chip(page, "of_drawing"), Qt.MouseButton.LeftButton)
    assert set(page._items) == {key for key, each in LISTS.items() if each.holds == DRAWING}
    QTest.mouseClick(chip(page, "all"), Qt.MouseButton.LeftButton)
    page.search.setText("insertion")
    assert list(page._items) == ["units.insertion"]
    assert page.count.text().endswith("1 found")
    page.select_all.click()
    assert [each.key for each in page.chosen()] == ["units.insertion"], "all of those shown"


def chip(page: PredefinedListsPage, name: str) -> QWidget:
    found = page.findChild(QWidget, f"lists_{name}")
    assert found is not None
    return found


def test_a_change_goes_to_every_list_chosen(page: PredefinedListsPage) -> None:
    page.choose(["ribbon.color"])
    page.more.click()
    page.choices["order"].buttons["alphabetical"].click()
    assert page.settings() == {"ribbon.color": ListSettings(rows=11, order="alphabetical")}
    page.choose(["ribbon.layer", "ribbon.color"])
    assert page.rows_shown.text() == "*Varies*"
    assert "*Varies*" in page.choices["order"].title.text()
    assert not any(b.isChecked() for b in page.choices["order"].buttons.values())
    assert "*Varies*" not in page.choices["bar"].title.text()
    page.choices["search"].buttons["never"].click()
    assert page.settings() == {
        "ribbon.layer": ListSettings(search="never"),
        "ribbon.color": ListSettings(rows=11, search="never", order="alphabetical"),
    }
    row = page._items["ribbon.color"]
    assert [row.text(column) for column in (2, 3, 4)] == ["11", "If needed", "Never"]
    page.choose(["ribbon.color"])
    page.reset_button.click()
    assert page.settings() == {"ribbon.layer": ListSettings(search="never")}
    page.reset_all_button.click()
    assert page.settings() == {} and not page.reset_all_button.isEnabled()


def test_the_rows_stay_between_5_and_30(page: PredefinedListsPage) -> None:
    for _ in range(40):
        page.more.click()
    assert page.look_of(KEY).rows == 30 and not page.more.isEnabled()
    for _ in range(40):
        page.fewer.click()
    assert page.look_of(KEY).rows == 5 and not page.fewer.isEnabled()
    page.step_rows(-1)
    assert page.look_of(KEY).rows == 5


def test_the_samples_are_asked_only_where_there_are(page: PredefinedListsPage) -> None:
    page.choose(["units.insertion"])
    assert not page.choices["samples"].isEnabled()
    page.choose(["units.insertion", "ribbon.color"])
    assert page.choices["samples"].isEnabled()
    page.choose([])
    assert not page.more.isEnabled() and not page.choices["bar"].isEnabled()
    assert page.settings_title.text() == "No list chosen"
    assert not page.preview.open.isVisible()


def rows_of(view: QListWidget) -> list[str]:
    return [view.item(row).text() for row in range(view.count()) if not view.isRowHidden(row)]


def test_the_preview_opens_as_the_list_will(qtbot: QtBot, page: PredefinedListsPage) -> None:
    preview = page.preview
    page.choose(["units.insertion"])
    assert preview.search.isVisible()
    row = preview.list.sizeHintForRow(0)
    assert preview.list.height() == 10 * row
    assert preview.note.text().startswith("Shows 10 of 22")
    page.change(rows=6, search="never", order="alphabetical")
    assert preview.list.height() == 6 * row and not preview.search.isVisible()
    texts = rows_of(preview.list)
    assert texts == sorted(texts, key=str.casefold)
    page.change(search="always")
    preview.search.field.setText("inch")
    assert rows_of(preview.list) == ["Inches", "Microinches"]
    page.choose(["ribbon.color"])
    assert not preview.list.item(0).icon().isNull()
    page.change(samples=False)
    assert preview.list.item(0).icon().isNull()
    page.choose(["options.during_command"])
    assert preview.open.width() > CONTROL_WIDTH, "as wide as its longest row"
    page.change(width="control")
    assert preview.open.width() == CONTROL_WIDTH
    page.choose(["options.crosshair_type"])
    assert preview.note.text().startswith("All its rows fit")
    bar = preview.list.verticalScrollBar()
    qtbot.waitUntil(lambda: not bar.isVisible())
    page.change(bar="always")
    qtbot.waitUntil(bar.isVisible)


# With the window


def test_ok_opens_the_lists_as_chosen_and_keeps_it(
    qtbot: QtBot, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    save_settings(settings, {"ribbon.color": ListSettings(rows=7)})
    window = make_window(qtbot, settings)
    document = window.session.new_document()
    assert settings_of("ribbon.color").rows == 7, "as kept, from the start"
    asked = []
    answer = {KEY: ListSettings(rows=12)}

    def ask(*args: object, **_named: object) -> Choices:
        asked.append(args[-3:-1])
        discipline = args[1]
        return Choices(default_order(discipline), {}, lists=answer)  # type: ignore[arg-type]

    monkeypatch.setattr(dialog_module, "ask_interface_settings", ask)
    window.show_interface_settings()
    assert asked == [({"ribbon.color": ListSettings(rows=7)}, document)]
    assert settings_in_use() == answer
    assert saved_settings(settings) == answer


def test_the_tab_comes_after_toolbars(qtbot: QtBot) -> None:
    window = make_window(qtbot)
    discipline = window.workspaces.discipline
    assert discipline is not None
    dialog = dialog_module.InterfaceSettingsDialog(
        discipline,
        (),
        {},
        window.command_actions.by_command,
        dialog_module.LISTS_PAGE,
        registry=window.runner.registry,
        toolbars={},
        lists={KEY: ListSettings(rows=8)},
    )
    qtbot.addWidget(dialog)
    titles = [dialog.pages.tabText(index) for index in range(dialog.pages.count())]
    assert titles[:4] == ["Ribbon Tabs", "Command Aliases", "Toolbars", "Predefined Lists"]
    assert dialog.pages.currentIndex() == 3
    assert dialog.choices().lists == {KEY: ListSettings(rows=8)}


def test_the_preview_makes_room_for_its_scroll_bar_as_wide_as_it_is(
    qtbot: QtBot, page: PredefinedListsPage
) -> None:
    # As the lists themselves: on macOS the bar is wider than the style says.
    page.preview.list.verticalScrollBar().setStyleSheet("QScrollBar:vertical { width: 200px; }")
    page.choose(["units.insertion"])
    page.change(rows=6, width="longest")
    shown = page.preview.list
    qtbot.waitUntil(lambda: shown.verticalScrollBar().isVisible())
    qtbot.waitUntil(lambda: shown.viewport().width() >= shown.sizeHintForColumn(0))
