"""The layers, properties and history panels (ADR 0013, D5.6)."""

import math
from functools import partial
from pathlib import Path

import pytest
from docked_palettes import docked_palettes
from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QColor, QIcon, QPixmap
from PySide6.QtWidgets import (
    QComboBox,
    QHeaderView,
    QInputDialog,
    QLabel,
    QMessageBox,
    QStyle,
    QStyleOptionViewItem,
    QTableWidget,
    QTableWidgetItem,
    QTreeWidgetItem,
)
from pytestqt.qtbot import QtBot
from ui_fakes import QuietUi

from arqstudiocad.core import (
    CadArc,
    CadChangeSet,
    CadCircle,
    CadColor,
    CadDocument,
    CadEllipse,
    CadLayerInfo,
    CadLine,
    CadSpline,
)
from arqstudiocad.events import DocumentChanged, WorkFinished, WorkStarted
from arqstudiocad.i18n import set_language
from arqstudiocad.ui import layers_panel, linetype_select_dialog
from arqstudiocad.ui.layers_panel import (
    COLOR,
    CURRENT,
    DESCRIPTION,
    FROZEN,
    LINETYPE,
    LINEWEIGHT,
    LOCKED,
    NAME,
    OBJECTS,
    ON,
    PLOT,
    TRANSPARENCY,
    LayersPanel,
)
from arqstudiocad.ui.linetype_load_dialog import LoadLinetypesDialog
from arqstudiocad.ui.linetype_select_dialog import SelectLinetypeDialog
from arqstudiocad.ui.main_window import MainWindow
from arqstudiocad.ui.panel_style import KeepColoursDelegate, steady_icon
from arqstudiocad.ui.properties_panel import version_text


@pytest.fixture
def ui() -> QuietUi:
    return QuietUi()


@pytest.fixture
def window(qtbot: QtBot, ui: QuietUi) -> MainWindow:
    w = MainWindow(ui=ui)
    ui.panel_for = w.show_panel
    qtbot.addWidget(w)
    w.resize(1100, 700)
    w.show()
    qtbot.waitExposed(w)
    return docked_palettes(w)


def last_line(window: MainWindow) -> str:
    return window.command_window.history.toPlainText().splitlines()[-1]


def cell(panel: LayersPanel, row: int, column: int) -> QTableWidgetItem:
    item = panel.table.item(row, column)
    assert item is not None
    return item


def names(panel: LayersPanel) -> list[str]:
    return [cell(panel, row, NAME).text() for row in range(panel.table.rowCount())]


def row_of(panel: LayersPanel, name: str) -> int:
    return names(panel).index(name)


def checked(panel: LayersPanel, row: int, column: int) -> bool:
    if column in (ON, FROZEN, LOCKED, PLOT):
        document = panel._session.active
        layer_id = panel.layer_id_at(row)
        assert document is not None and layer_id is not None
        layer = document.get_layer(layer_id)
        return {
            ON: layer.is_visible,
            FROZEN: layer.is_frozen,
            LOCKED: layer.is_locked,
            PLOT: layer.is_plottable,
        }[column]
    return cell(panel, row, column).checkState() == Qt.CheckState.Checked


def click_check(panel: LayersPanel, row: int, column: int) -> None:
    if column in (ON, FROZEN, LOCKED, PLOT):
        panel._on_click(row, column)
        return
    item = cell(panel, row, column)
    state = item.checkState()
    flipped = Qt.CheckState.Unchecked if state == Qt.CheckState.Checked else Qt.CheckState.Checked
    item.setCheckState(flipped)


# Layers


def test_the_layers_panel_follows_the_active_drawing(window: MainWindow) -> None:
    panel = window.layers_panel
    assert panel.table.rowCount() == 0 and not panel.widget().isEnabled()
    window.runner.execute("NEW")
    assert names(panel) == ["0"] and panel.widget().isEnabled()
    assert not cell(panel, 0, CURRENT).icon().isNull()
    assert not cell(panel, 0, ON).icon().isNull()
    first = window.session.active
    assert first is not None
    panel.new_layer()
    window.runner.execute("NEW")
    assert names(panel) == ["0"], "the second drawing has its own layers"
    window.session.activate(first)
    assert names(panel) == ["0", "Layer1"]


def test_new_layers_take_the_first_free_name(window: MainWindow) -> None:
    window.runner.execute("NEW")
    panel = window.layers_panel
    first = panel.new_layer()
    panel.new_layer()
    assert names(panel) == ["0", "Layer1", "Layer2"]
    document = window.session.active
    assert document is not None and document.undo_history == ["LAYER", "LAYER"]
    assert first is not None
    panel._edit(lambda d: d.delete_layer(first))
    panel.new_layer()
    assert sorted(names(panel)) == ["0", "Layer1", "Layer2"]


def test_layer_objects_update_and_description_is_editable(
    window: MainWindow, monkeypatch: pytest.MonkeyPatch
) -> None:
    window.runner.execute("NEW")
    panel = window.layers_panel
    document = window.session.active
    assert document is not None
    layer_id = panel.new_layer()
    assert layer_id is not None
    row = row_of(panel, "Layer1")
    window.session.edit(document, lambda d: d.set_current_layer(layer_id))
    window.session.edit(document, lambda d: d.add_line((0, 0), (1, 0))[1])
    window.session.edit(document, lambda d: d.add_circle((2, 0), 1)[1])
    row = row_of(panel, "Layer1")
    assert cell(panel, row, OBJECTS).text() == "2"

    monkeypatch.setattr(
        QInputDialog,
        "getMultiLineText",
        lambda *_args, **_kwargs: ("Exterior walls", True),
    )
    panel._on_click(row, DESCRIPTION)
    assert document.get_layer(layer_id).description == "Exterior walls"
    assert cell(panel, row_of(panel, "Layer1"), DESCRIPTION).text() == "Exterior walls"
    assert document.undo_name == "LAYER"

    warnings: list[str] = []
    monkeypatch.setattr(
        QInputDialog,
        "getMultiLineText",
        lambda *_args, **_kwargs: ("x" * 257, True),
    )
    monkeypatch.setattr(
        QMessageBox,
        "warning",
        lambda _parent, _title, text: warnings.append(text),
    )
    panel._on_click(row_of(panel, "Layer1"), DESCRIPTION)
    assert len(warnings) == 1
    assert document.get_layer(layer_id).description == "Exterior walls"


def test_only_the_rows_that_change_are_filled(
    window: MainWindow, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Each takes some 3 ms on the reference machine: with a hundred layers,
    any change took 0.3 s."""
    window.runner.execute("NEW")
    panel, document = window.layers_panel, window.session.active
    assert document is not None
    ids = [panel.new_layer() for _ in range(3)]
    wall = ids[1]
    assert wall is not None
    filled: list[int] = []
    fill = panel._fill_row

    def counted(row: int, layer: CadLayerInfo, current: bool) -> None:
        filled.append(row)
        fill(row, layer, current)

    monkeypatch.setattr(panel, "_fill_row", counted)

    def rows_filled() -> list[int]:
        done = sorted(filled)
        filled.clear()
        return done

    window.session.edit(document, lambda d: d.set_layer_frozen(wall, True))
    assert rows_filled() == [2]
    window.session.edit(document, lambda d: d.add_line((0, 0), (1, 0))[1])
    assert rows_filled() == [0] and cell(panel, 0, OBJECTS).text() == "1"
    window.session.edit(document, lambda d: d.set_current_layer(ids[2] or 0))
    assert rows_filled() == [0, 3], "the current one and the one before"
    panel.refresh()
    assert rows_filled() == []
    width = panel.table.columnWidth(DESCRIPTION)
    window.session.edit(document, lambda d: d.set_layer_description(wall, "Exterior walls, brick"))
    assert rows_filled() == [2] and panel.table.columnWidth(DESCRIPTION) > width
    window.runner.execute("U")
    assert rows_filled() == [2] and panel.table.columnWidth(DESCRIPTION) == width
    # One less: those after it move up.
    window.session.edit(document, lambda d: d.delete_layer(wall))
    assert rows_filled() == [2] and names(panel) == ["0", "Layer1", "Layer3"]
    # The theme and the language are seen in all of them.
    panel.restyle()
    assert rows_filled() == [0, 1, 2]
    panel.retranslate()
    assert rows_filled() == [0, 1, 2]


def test_a_name_refused_goes_back_to_the_layer_s(window: MainWindow) -> None:
    window.runner.execute("NEW")
    panel = window.layers_panel
    panel.new_layer()
    panel.new_layer()
    cell(panel, 1, NAME).setText("Layer2")
    assert names(panel) == ["0", "Layer1", "Layer2"], "taken"
    cell(panel, 1, NAME).setText("Layer1b ")
    assert names(panel) == ["0", "Layer1b", "Layer2"]
    cell(panel, 1, NAME).setText(" ")
    assert names(panel) == ["0", "Layer1b", "Layer2"], "no name"


def test_toggles_change_the_layer(window: MainWindow) -> None:
    window.runner.execute("NEW")
    panel = window.layers_panel
    layer_id = panel.new_layer()
    assert layer_id is not None
    row = row_of(panel, "Layer1")
    active_icon = cell(panel, row, ON).icon().cacheKey()
    click_check(panel, row, ON)
    document = window.session.active
    assert document is not None
    assert not document.get_layer(layer_id).is_visible
    assert not checked(panel, row_of(panel, "Layer1"), ON)
    inactive_item = cell(panel, row_of(panel, "Layer1"), ON)
    assert inactive_item.icon().cacheKey() != active_icon
    assert not inactive_item.flags() & Qt.ItemFlag.ItemIsUserCheckable
    frozen_row = row_of(panel, "Layer1")
    unfrozen_icon = cell(panel, frozen_row, FROZEN).icon().cacheKey()
    click_check(panel, row_of(panel, "Layer1"), FROZEN)
    assert document.get_layer(layer_id).is_frozen
    frozen_item = cell(panel, frozen_row, FROZEN)
    assert frozen_item.icon().cacheKey() != unfrozen_icon
    assert not frozen_item.flags() & Qt.ItemFlag.ItemIsUserCheckable
    unlocked_icon = cell(panel, frozen_row, LOCKED).icon().cacheKey()
    click_check(panel, frozen_row, LOCKED)
    locked_item = cell(panel, frozen_row, LOCKED)
    assert document.get_layer(layer_id).is_locked and checked(panel, frozen_row, LOCKED)
    assert locked_item.icon().cacheKey() != unlocked_icon
    assert not locked_item.flags() & Qt.ItemFlag.ItemIsUserCheckable
    plottable_icon = cell(panel, frozen_row, PLOT).icon().cacheKey()
    click_check(panel, frozen_row, PLOT)
    plot_item = cell(panel, frozen_row, PLOT)
    assert not document.get_layer(layer_id).is_plottable and not checked(panel, frozen_row, PLOT)
    assert plot_item.icon().cacheKey() != plottable_icon
    assert not plot_item.flags() & Qt.ItemFlag.ItemIsUserCheckable
    assert document.undo_history == ["LAYER", "LAYER", "LAYER", "LAYER", "LAYER"]


def test_layer_linetype_selector_lists_loaded_types_and_lineweight_menu_edits(
    window: MainWindow, monkeypatch: pytest.MonkeyPatch
) -> None:
    window.runner.execute("NEW")
    panel = window.layers_panel
    document = window.session.active
    assert document is not None
    layer_id = panel.layer_id_at(0)
    assert layer_id is not None
    document.set_linetype("DASHED", "Dashed", [0.5, -0.25])
    panel.refresh()
    linetype_cell = panel.table.cellWidget(0, LINETYPE)
    assert linetype_cell is not None
    preview_labels = linetype_cell.findChildren(QLabel)
    assert any(
        label.pixmap() is not None and not label.pixmap().isNull() for label in preview_labels
    )

    selections = []

    def choose_linetype(doc: CadDocument, current: str, _report: object, _parent: object) -> str:
        selections.append((doc, current))
        return "DASHED"

    monkeypatch.setattr(linetype_select_dialog, "choose_linetype", choose_linetype)
    panel._on_click(0, LINETYPE)
    assert selections == [(document, "Continuous")]
    layer = document.get_layer(layer_id)
    assert layer.linetype == "DASHED"
    assert cell(panel, 0, LINETYPE).text() == "DASHED"

    menus = []
    monkeypatch.setattr(layers_panel, "popup", lambda menu, _position: menus.append(menu))
    panel._on_click(0, LINEWEIGHT)
    quarter_mm = next(action for action in menus[-1].actions() if action.text() == "0.25 mm")
    quarter_mm.trigger()

    layer = document.get_layer(layer_id)
    assert layer.lineweight == "0.25 mm"
    assert cell(panel, 0, LINEWEIGHT).text() == "0.25 mm"
    assert document.undo_history[-1] == "LAYER"


def test_layer_linetype_load_returns_loaded_pattern_to_selector(
    window: MainWindow, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Select Linetype's Load... loads what is picked, the session hears of
    it, and it comes back selected for the layer."""
    window.runner.execute("NEW")
    document = window.session.active
    assert document is not None
    lin_file = tmp_path / "sample.lin"
    lin_file.write_text("*DASHED,Dashed pattern\nA,0.5,-0.25\n", encoding="utf-8")
    heard: list[DocumentChanged] = []
    window.session.bus.subscribe(DocumentChanged, heard.append)

    def load(self: LoadLinetypesDialog) -> int:
        self.load_file(lin_file)
        self.select(["DASHED"])
        self.load_selected()
        return self.result()

    def select(self: SelectLinetypeDialog) -> int:
        self._load_linetypes()
        self._accept_selection()
        return self.result()

    monkeypatch.setattr(LoadLinetypesDialog, "exec", load)
    monkeypatch.setattr(SelectLinetypeDialog, "exec", select)
    panel = window.layers_panel
    layer_id = panel.layer_id_at(0)
    assert layer_id is not None
    panel._on_click(0, LINETYPE)

    assert document.get_layer(layer_id).linetype == "DASHED"
    assert heard, "loading reached the session, and so the viewport"
    assert document.undo_history[-2:] == ["LINETYPE", "LAYER"]


def test_layer_transparency_dialog_edits_percentage(
    window: MainWindow, monkeypatch: pytest.MonkeyPatch
) -> None:
    window.runner.execute("NEW")
    panel = window.layers_panel
    document = window.session.active
    assert document is not None
    layer_id = panel.layer_id_at(0)
    assert layer_id is not None

    selected = []

    def choose_forty_percent(*_args: object) -> tuple[int, bool]:
        selected.append((40, True))
        return 40, True

    monkeypatch.setattr("arqstudiocad.ui.layers_panel.QInputDialog.getInt", choose_forty_percent)
    panel._on_click(0, TRANSPARENCY)
    assert selected == [(40, True)]

    layer = document.get_layer(layer_id)
    assert layer.transparency == "40%"
    assert cell(panel, 0, TRANSPARENCY).text() == "40%"
    assert document.undo_history[-1] == "LAYER"


def test_a_refused_change_is_reported_and_undone_in_the_table(window: MainWindow) -> None:
    window.runner.execute("NEW")
    panel = window.layers_panel
    click_check(panel, row_of(panel, "0"), FROZEN)
    document = window.session.active
    assert document is not None and not document.current_layer.is_frozen
    assert not checked(panel, row_of(panel, "0"), FROZEN)
    assert last_line(window).startswith("Error: ")
    assert document.undo_history == []


def test_renaming_in_the_table(window: MainWindow) -> None:
    window.runner.execute("NEW")
    panel = window.layers_panel
    layer_id = panel.new_layer()
    assert layer_id is not None
    cell(panel, row_of(panel, "Layer1"), NAME).setText("A-MUROS")
    document = window.session.active
    assert document is not None and document.get_layer(layer_id).name == "A-MUROS"
    cell(panel, row_of(panel, "A-MUROS"), NAME).setText("0")
    assert last_line(window).startswith("Error: ")
    assert names(panel) == ["0", "A-MUROS"]


def test_setting_current_deleting_and_coloring(window: MainWindow) -> None:
    window.runner.execute("NEW")
    panel = window.layers_panel
    layer_id = panel.new_layer()
    assert layer_id is not None
    panel.table.selectRow(row_of(panel, "Layer1"))
    panel.set_selected_current()
    document = window.session.active
    assert document is not None and document.current_layer.id == layer_id
    assert not cell(panel, row_of(panel, "Layer1"), CURRENT).icon().isNull()
    assert not cell(panel, row_of(panel, "0"), CURRENT).icon().isNull()
    panel.set_color(layer_id, CadColor.from_index(1))
    assert document.get_layer(layer_id).color == CadColor.from_index(1)
    assert cell(panel, row_of(panel, "Layer1"), COLOR).text() == "Red"
    panel.table.selectRow(row_of(panel, "Layer1"))
    panel.delete_selected()
    assert last_line(window).startswith("Error: "), "the current layer cannot go"
    panel.table.selectRow(row_of(panel, "0"))
    panel.set_selected_current()
    panel.table.selectRow(row_of(panel, "Layer1"))
    panel.delete_selected()
    assert names(panel) == ["0"]


def test_color_names() -> None:
    assert layers_panel.color_name(CadColor.from_index(5)) == "Blue"
    assert layers_panel.color_name(CadColor.from_index(30)) == "30"
    assert layers_panel.color_name(CadColor.from_rgb(10, 20, 30)) == "10,20,30"


def test_the_layer_command_shows_the_panel(window: MainWindow, ui: QuietUi) -> None:
    window.layers_panel.hide()
    window.runner.execute("NEW")
    window.runner.execute("LA")
    assert ui.panels_shown == ["layers"]
    assert window.layers_panel.isVisible()


def test_show_panel_knows_its_panels(window: MainWindow) -> None:
    window.history_panel.hide()
    assert window.show_panel("history") and window.history_panel.isVisible()
    assert not window.show_panel("toolpalettes")


def test_layers_and_properties_share_tabs_with_history_below(window: MainWindow) -> None:
    assert window.tabifiedDockWidgets(window.layers_panel) == [window.properties_panel]
    assert window.tabifiedDockWidgets(window.history_panel) == []
    area = Qt.DockWidgetArea.RightDockWidgetArea
    sides = {name: window.dockWidgetArea(panel) for name, panel in window.panels.items()}
    # Every palette on the right, the Budget panel too (maintainer,
    # 2026-11-19; across the bottom until then, ADR 0028).
    assert all(side == area for side in sides.values()), sides


def test_the_view_menu_toggles_the_panels(window: MainWindow) -> None:
    texts = [action.text() for action in window._view_menu.actions()]
    for title in ("Layers", "Properties", "History", "Command line"):
        assert title in texts


def test_panels_wait_while_background_work_runs(window: MainWindow) -> None:
    window.bus.publish(WorkStarted("Saving…"))
    assert not any(panel.isEnabled() for panel in window.panels.values())
    window.bus.publish(WorkFinished())
    assert all(panel.isEnabled() for panel in window.panels.values())


def test_panels_follow_the_language(window: MainWindow) -> None:
    window.runner.execute("NEW")
    try:
        window.change_language("es")
        assert window.layers_panel.windowTitle() == "Capas"
        header = window.layers_panel.table.horizontalHeaderItem(NAME)
        assert header is not None and header.text() == "Nombre"
        assert window.properties_panel.rows()[0] == ("Nombre", "Drawing1")
        window.layers_panel.new_layer()
        assert "Capa1" in names(window.layers_panel)
    finally:
        set_language("en")


# Properties


def test_properties_describe_the_drawing(window: MainWindow, tmp_path: Path) -> None:
    grid = window.properties_panel.grid
    assert grid.caption.text() == "No drawing open." and window.properties_panel.rows() == []
    window.runner.execute("NEW")
    document = window.session.active
    assert document is not None
    assert grid.caption.text() == "Drawing"
    assert [title for title, _rows in grid.sections()] == ["General", "Contents", "Geometry"]
    rows = dict(window.properties_panel.rows())
    assert rows["Name"] == document.name
    assert rows["File"] == "(not saved)"
    assert rows["Format"] == "AutoCAD 2018 (AC1032)"
    assert rows["Entities"] == "0" and rows["Layers"] == "1"
    assert rows["Current layer"] == "0" and rows["Extents"] == "—"
    assert rows["Unsaved changes"] == "No"
    window.session.edit(document, lambda d: d.add_line((0, 0), (30, 40))[1])
    window.layers_panel.new_layer()
    rows = dict(window.properties_panel.rows())
    assert rows["Entities"] == "1" and rows["Layers"] == "2"
    assert rows["Extents"] == "30.0000 x 40.0000"
    assert rows["Unsaved changes"] == "Yes"


def property_item(window: MainWindow, name: str) -> QTreeWidgetItem:
    tree = window.properties_panel.grid.tree
    for section_index in range(tree.topLevelItemCount()):
        section = tree.topLevelItem(section_index)
        if section is None:
            continue
        for row_index in range(section.childCount()):
            row = section.child(row_index)
            if row is not None and row.text(0) == name:
                return row
    raise AssertionError(f"property not found: {name}")


def test_selected_line_properties_edit_geometry_as_one_undo_step(window: MainWindow) -> None:
    window.runner.execute("NEW")
    document = window.session.active
    assert document is not None
    line_id, changes = document.add_line((1, 2), (3, 4))
    window.session.report(document, changes)
    window.session.select(document, [line_id])

    panel = window.properties_panel
    assert panel.grid.caption.text() == "Line"
    rows = dict(panel.rows())
    assert rows["Start X"] == "1.0000"
    assert rows["End Y"] == "4.0000"
    assert rows["Length"] == "2.8284"
    assert rows["Linetype"] == "ByLayer"
    assert rows["Lineweight"] == "ByLayer"

    property_item(window, "Start X").setText(1, "5")
    geometry = document.get_entity(line_id).geometry
    assert isinstance(geometry, CadLine) and geometry.start == (5.0, 2.0)
    assert document.undo_history[-1] == "PROPERTIES"
    assert dict(panel.rows())["Start X"] == "5.0000"

    window.runner.execute("UNDO")
    geometry = document.get_entity(line_id).geometry
    assert isinstance(geometry, CadLine) and geometry.start == (1.0, 2.0)


def test_the_panel_writes_and_reads_numbers_as_cad_does_in_any_language(
    decimal_comma_locale: None, window: MainWindow
) -> None:
    """A point for decimals and no thousands separator, as AutoCAD writes
    them, though the system's language uses a decimal comma (ADR 0039): a
    comma is refused, as it separates coordinates on the command line."""
    window.runner.execute("NEW")
    document = window.session.active
    assert document is not None
    line_id, changes = document.add_line((0.5, 2), (12345.25, 2))
    window.session.report(document, changes)
    window.session.select(document, [line_id])
    rows = dict(window.properties_panel.rows())
    assert rows["Start X"] == "0.5000"
    assert rows["End X"] == "12345.2500"

    property_item(window, "Start X").setText(1, "2,5")
    geometry = document.get_entity(line_id).geometry
    assert isinstance(geometry, CadLine) and geometry.start == (0.5, 2.0), "refused"

    property_item(window, "Start X").setText(1, "2.5")
    geometry = document.get_entity(line_id).geometry
    assert isinstance(geometry, CadLine) and geometry.start == (2.5, 2.0)


def test_selection_properties_edit_layer_and_color_for_mixed_entities(
    window: MainWindow,
) -> None:
    window.runner.execute("NEW")
    document = window.session.active
    assert document is not None
    line_id, _ = document.add_line((0, 0), (10, 0))
    circle_id, _ = document.add_circle((5, 5), 2)
    layer_id, changes = document.create_layer("STRUCTURE")
    window.session.report(document, changes)
    window.session.select(document, [line_id, circle_id])

    panel = window.properties_panel
    assert panel.grid.caption.text() == "*Varies* (2)"
    layer_combo = panel.grid.tree.itemWidget(property_item(window, "Layer"), 1)
    color_combo = panel.grid.tree.itemWidget(property_item(window, "Color"), 1)
    assert isinstance(layer_combo, QComboBox) and isinstance(color_combo, QComboBox)
    assert color_combo.objectName() == "propertyAccentEditor"
    assert "QComboBox#propertyAccentEditor" in panel.grid.tree.styleSheet()

    layer_combo.setCurrentIndex(layer_combo.findData(layer_id))
    color = CadColor.from_index(1)
    color_index = next(
        index for index in range(color_combo.count()) if color_combo.itemData(index) == color
    )
    color_combo.setCurrentIndex(color_index)

    assert all(
        entity.layer == "STRUCTURE" for entity in document.get_entities([line_id, circle_id])
    )
    assert all(entity.color == color for entity in document.get_entities([line_id, circle_id]))
    assert document.undo_history[-2:] == ["CHPROP", "CHPROP"]


def test_bylayer_property_swatch_uses_selected_layer_color(window: MainWindow) -> None:
    window.runner.execute("NEW")
    document = window.session.active
    assert document is not None
    line_id, _ = document.add_line((0, 0), (10, 0))
    layer_id, changes = document.create_layer("RED")
    window.session.report(document, changes)
    layer_color = CadColor.from_index(1)
    changes = document.set_layer_color(layer_id, layer_color)
    window.session.report(document, changes)
    changes = document.set_entity_layer([line_id], layer_id)
    window.session.report(document, changes)
    window.session.select(document, [line_id])

    combo = window.properties_panel.grid.tree.itemWidget(property_item(window, "Color"), 1)
    assert isinstance(combo, QComboBox)
    by_layer_index = next(
        index for index in range(combo.count()) if combo.itemData(index) == CadColor.by_layer()
    )
    image = combo.itemIcon(by_layer_index).pixmap(14, 14).toImage()
    assert image.pixelColor(7, 7) == QColor(*layer_color.display_rgb())


def test_selected_circle_shows_derived_values_and_rejects_invalid_radius(
    window: MainWindow,
) -> None:
    window.runner.execute("NEW")
    document = window.session.active
    assert document is not None
    circle_id, changes = document.add_circle((2, 3), 2)
    window.session.report(document, changes)
    window.session.select(document, [circle_id])

    rows = dict(window.properties_panel.rows())
    assert rows["Center X"] == "2.0000"
    assert rows["Circumference"] == "12.5664"
    assert rows["Area"] == "12.5664"
    property_item(window, "Radius").setText(1, "-1")
    geometry = document.get_entity(circle_id).geometry
    assert isinstance(geometry, CadCircle) and geometry.radius == 2.0
    assert document.undo_history[-1] != "PROPERTIES"
    assert last_line(window).startswith("Error: ")


def test_selected_arc_angles_are_displayed_and_edited_in_degrees(
    window: MainWindow,
) -> None:
    window.runner.execute("NEW")
    document = window.session.active
    assert document is not None
    arc_id, changes = document.add_arc((0, 0), 3, 0, 1.0)
    window.session.report(document, changes)
    window.session.select(document, [arc_id])

    rows = dict(window.properties_panel.rows())
    assert rows["Start angle"] == "0"
    assert rows["End angle"] == "57"
    property_item(window, "End angle").setText(1, "90")
    geometry = document.get_entity(arc_id).geometry
    assert isinstance(geometry, CadArc)
    assert abs(geometry.end_angle - 1.5707963267948966) < 1e-12


def test_property_sections_fold_and_stay_folded(window: MainWindow) -> None:
    window.runner.execute("NEW")
    grid = window.properties_panel.grid
    contents = grid.tree.topLevelItem(1)
    assert contents is not None and contents.isExpanded()
    assert contents.text(0) == "Contents"
    grid.tree.itemClicked.emit(contents, 0)
    assert not contents.isExpanded() and contents.text(0) == "Contents"
    window.runner.execute("NEW")  # refreshed for another drawing
    again = grid.tree.topLevelItem(1)
    assert again is not None and not again.isExpanded()
    grid.tree.itemClicked.emit(again, 0)
    assert again.isExpanded() and grid.folded == set()


def test_version_text() -> None:
    assert version_text("AC1015") == "AutoCAD 2000 (AC1015)"
    assert version_text("AC9999") == "AC9999"


# History


def history_rows(window: MainWindow) -> list[str]:
    widget = window.history_panel.list
    items = [widget.item(row) for row in range(widget.count())]
    return [item.text() for item in items if item is not None]


def add_three_lines(window: MainWindow, document: CadDocument) -> None:
    for x in (0.0, 10.0, 20.0):
        window.session.edit(document, partial(add_line, start=(x, 0.0), end=(x, 5.0)))


def add_line(
    document: CadDocument, start: tuple[float, float], end: tuple[float, float]
) -> CadChangeSet:
    return document.add_line(start, end)[1]


def test_the_history_lists_every_step(window: MainWindow) -> None:
    assert window.history_panel.list.count() == 0
    window.runner.execute("NEW")
    document = window.session.active
    assert document is not None
    add_three_lines(window, document)
    assert len(history_rows(window)) == 4 and history_rows(window)[0] == "(start)"
    assert window.history_panel.list.currentRow() == 3
    window.runner.execute("UNDO")
    assert window.history_panel.list.currentRow() == 2
    assert len(history_rows(window)) == 4, "the undone step stays, to redo"


def test_choosing_a_row_undoes_and_redoes_to_it(window: MainWindow) -> None:
    window.runner.execute("NEW")
    document = window.session.active
    assert document is not None
    add_three_lines(window, document)
    window.history_panel.list.setCurrentRow(1)
    assert document.entity_count == 1 and len(document.redo_history) == 2
    assert window.history_panel.list.currentRow() == 1
    window.history_panel.list.setCurrentRow(3)
    assert document.entity_count == 3 and not document.can_redo
    window.history_panel.list.setCurrentRow(0)
    assert document.entity_count == 0 and not document.can_undo
    assert not window.viewports[document.id].document.is_modified


def test_selected_ellipse_properties_show_and_edit_it_as_autocad(window: MainWindow) -> None:
    # About (1,2), semi-axes 5 along x and 3, from parameter 0 to π/2.
    window.runner.execute("NEW")
    document = window.session.active
    assert document is not None
    ellipse_id, changes = document.add_ellipse(CadEllipse((1, 2), (5, 0), 0.6, 0.0, math.pi / 2))
    window.session.report(document, changes)
    window.session.select(document, [ellipse_id])
    panel = window.properties_panel
    assert panel.grid.caption.text() == "Ellipse"
    rows = dict(panel.rows())
    assert (rows["Center X"], rows["Center Y"]) == ("1.0000", "2.0000")
    radii = (rows["Major radius"], rows["Minor radius"], rows["Radius ratio"])
    assert radii == ("5.0000", "3.0000", "0.6")
    assert (rows["Major axis X"], rows["Major axis Y"]) == ("5.0000", "0.0000")
    assert (rows["Start angle"], rows["End angle"]) == ("0", "90")
    ends = (rows["Start X"], rows["Start Y"], rows["End X"], rows["End Y"])
    assert ends == ("6.0000", "2.0000", "1.0000", "5.0000")
    assert float(rows["Area"]) == pytest.approx(0.25 * math.pi * 15, abs=5e-5)
    quarter = CadEllipse((1, 2), (5, 0), 0.6, 0.0, math.pi / 2)
    assert float(rows["Length"]) == pytest.approx(quarter.length, abs=5e-5)

    def geometry() -> CadEllipse:
        found = document.get_entity(ellipse_id).geometry
        assert isinstance(found, CadEllipse)
        return found

    # The center moves it; the minor radius past the major swaps them.
    property_item(window, "Center X").setText(1, "4")
    assert geometry().center == (4.0, 2.0)
    assert document.undo_history[-1] == "PROPERTIES"
    property_item(window, "Minor radius").setText(1, "8")
    assert geometry().major_axis == pytest.approx((0.0, 8.0))
    assert geometry().ratio == pytest.approx(5 / 8)
    window.runner.execute("UNDO")
    assert geometry().major_axis == (5.0, 0.0)
    # The ratio, and an end angle from the major axis: 45° on an ellipse
    # 5 by 3 is the point where y = x, about the center.
    property_item(window, "Radius ratio").setText(1, "0.5")
    assert geometry().ratio == 0.5
    property_item(window, "End angle").setText(1, "45")
    (ex, ey) = geometry().points()[-1]
    assert ex - 4.0 == pytest.approx(ey - 2.0)
    assert float(dict(panel.rows())["End angle"]) == pytest.approx(45.0)
    # A ratio above one is refused, nothing changed.
    property_item(window, "Radius ratio").setText(1, "2")
    assert geometry().ratio == 0.5
    assert last_line(window).startswith("Error: ")


def test_selected_spline_properties_show_it_and_edit_a_point(window: MainWindow) -> None:
    # Through (0,0), (3,4), (7,1), (9,6), its knots by square roots.
    window.runner.execute("NEW")
    document = window.session.active
    assert document is not None
    points = [(0.0, 0.0), (3.0, 4.0), (7.0, 1.0), (9.0, 6.0)]
    spline_id, changes = document.add_spline(CadSpline.through(points, "square_root"))
    window.session.report(document, changes)
    window.session.select(document, [spline_id])
    panel = window.properties_panel
    rows = dict(panel.rows())
    assert (rows["Method"], rows["Degree"], rows["Closed"]) == ("Fit", "3", "No")
    assert rows["Knots"] == "Square root"
    assert (rows["Fit point"], rows["X"], rows["Y"]) == ("1", "0.0000", "0.0000")
    spline = document.spline(spline_id)
    assert spline is not None and float(rows["Length"]) == pytest.approx(spline.length, abs=5e-5)
    # The third fit point, moved by its Y.
    panel.grid.property_edited.emit("spline.point", 2)
    rows = dict(panel.rows())
    assert (rows["Fit point"], rows["X"], rows["Y"]) == ("3", "7.0000", "1.0000")
    property_item(window, "Y").setText(1, "-1")
    moved = document.spline(spline_id)
    assert moved is not None and moved.fit_points[2] == (7.0, -1.0)
    assert document.undo_history[-1] == "PROPERTIES"
    assert dict(panel.rows())["Fit point"] == "3", "the same point still shown"
    # Another selection starts again at the first.
    other, changes = document.add_spline(CadSpline.by_vertices(points, 2))
    window.session.report(document, changes)
    window.session.clear_selection(document)
    window.session.select(document, [other])
    rows = dict(panel.rows())
    assert (rows["Method"], rows["Degree"], rows["Control vertex"]) == ("CV", "2", "1")
    assert "Knots" not in rows
    # Two splines: what they share, no point.
    window.session.select(document, [spline_id])
    rows = dict(panel.rows())
    assert rows["Method"] == "*Varies*" and "X" not in rows


def test_selection_properties_edit_linetype_and_its_scale(window: MainWindow) -> None:
    """As AutoCAD's Properties palette: the linetype chosen among ByLayer,
    ByBlock and the loaded ones, each with its preview; its own scale
    typed; each change one undo step for the whole selection."""
    window.runner.execute("NEW")
    document = window.session.active
    assert document is not None
    document.load_linetypes([("DASHED", "Dashed", [1.0, -1.0]), ("CENTER", "Center", [2.0, -1.0])])
    line_id, _ = document.add_line((0, 0), (10, 0))
    circle_id, changes = document.add_circle((5, 5), 2)
    document.set_entity_linetype([circle_id], "center")
    window.session.report(document, changes)
    window.session.select(document, [line_id, circle_id])

    panel = window.properties_panel
    rows = dict(panel.rows())
    assert rows["Linetype"] == "*Varies*"
    assert rows["Linetype scale"] == "1"
    combo = panel.grid.tree.itemWidget(property_item(window, "Linetype"), 1)
    assert isinstance(combo, QComboBox)
    items = [combo.itemText(index) for index in range(combo.count())]
    assert items[:3] == ["*Varies*", "ByLayer", "ByBlock"]
    assert {"Continuous", "DASHED", "CENTER"} <= set(items[3:])
    dashed = combo.findData("DASHED")
    assert not combo.itemIcon(dashed).isNull(), "each linetype shows its line"

    combo.setCurrentIndex(dashed)
    entities = document.get_entities([line_id, circle_id])
    assert [entity.linetype for entity in entities] == ["DASHED", "DASHED"]
    assert document.undo_history[-1] == "CHPROP"
    assert dict(panel.rows())["Linetype"] == "DASHED"

    property_item(window, "Linetype scale").setText(1, "2.5")
    entities = document.get_entities([line_id, circle_id])
    assert [entity.linetype_scale for entity in entities] == [2.5, 2.5]
    # Not a scale: refused, said, nothing changed.
    for wrong in ("0", "-1", "abc", "2,5"):
        property_item(window, "Linetype scale").setText(1, wrong)
        assert [e.linetype_scale for e in document.get_entities([line_id])] == [2.5], wrong
        assert last_line(window).endswith("The linetype scale must be a number greater than 0.")
    assert dict(panel.rows())["Linetype scale"] == "2.5"

    # One undo step each, for both entities at once.
    window.runner.execute("UNDO")
    assert [e.linetype_scale for e in document.get_entities([line_id, circle_id])] == [1.0, 1.0]
    window.runner.execute("UNDO")
    entities = document.get_entities([line_id, circle_id])
    assert [entity.linetype for entity in entities] == ["ByLayer", "CENTER"]


def test_selection_properties_edit_the_lineweight(window: MainWindow) -> None:
    """ADR 0060 D2: ByLayer, ByBlock, Default and the 24 standard ones;
    blank of a value where they differ; one undo step for them all."""
    window.runner.execute("NEW")
    document = window.session.active
    assert document is not None
    a, _ = document.add_line((0, 0), (10, 0))
    b, changes = document.add_line((0, 1), (10, 1))
    document.set_entity_lineweight([b], "0.50 mm")
    window.session.report(document, changes)
    window.session.select(document, [a, b])
    panel = window.properties_panel

    def combo() -> QComboBox:
        found = panel.grid.tree.itemWidget(property_item(window, "Lineweight"), 1)
        assert isinstance(found, QComboBox)
        return found

    assert dict(panel.rows())["Lineweight"] == "*Varies*"
    items = [combo().itemText(index) for index in range(combo().count())]
    assert items[:5] == ["*Varies*", "ByLayer", "ByBlock", "Default", "0.00 mm"]
    assert items[-1] == "2.11 mm" and len(items) == 1 + 3 + 24
    steps = len(document.undo_history)
    panel.grid.property_edited.emit("lineweight", combo().itemData(0))
    assert len(document.undo_history) == steps, "*Varies* is not a lineweight"
    assert "Error" not in last_line(window)
    combo().setCurrentIndex(combo().findData("0.25 mm"))
    assert [e.lineweight for e in document.get_entities([a, b])] == ["0.25 mm"] * 2
    assert len(document.undo_history) == steps + 1
    assert dict(panel.rows())["Lineweight"] == "0.25 mm"
    assert combo().itemText(0) == "ByLayer", "they agree now"
    window.runner.execute("UNDO")
    assert [e.lineweight for e in document.get_entities([a, b])] == ["ByLayer", "0.50 mm"]


def test_with_nothing_selected_properties_set_the_current_linetype_and_scale(
    window: MainWindow,
) -> None:
    """As AutoCAD's Properties palette with nothing selected: the linetype
    and scale what is drawn next takes (CELTYPE, CELTSCALE)."""
    window.runner.execute("NEW")
    document = window.session.active
    assert document is not None
    document.load_linetypes([("DASHED", "Dashed", [1.0, -1.0])])
    window.session.select(document, [])
    panel = window.properties_panel
    panel.refresh()
    rows = dict(panel.rows())
    assert rows["Current linetype"] == "ByLayer"
    assert rows["Current linetype scale"] == "1"
    combo = panel.grid.tree.itemWidget(property_item(window, "Current linetype"), 1)
    assert isinstance(combo, QComboBox)
    combo.setCurrentIndex(combo.findData("DASHED"))
    assert document.current_linetype == "DASHED"
    property_item(window, "Current linetype scale").setText(1, "3")
    assert document.current_linetype_scale == 3.0
    property_item(window, "Current linetype scale").setText(1, "-1")
    assert document.current_linetype_scale == 3.0, "refused"
    assert document.undo_history[-2:] == ["CELTYPE", "CELTSCALE"]

    window.runner.execute("LINE")
    window.runner.execute("0,0")
    window.runner.execute("5,0")
    window.runner.cancel()
    (line,) = document.get_entities()
    assert (line.linetype, line.linetype_scale) == ("DASHED", 3.0), "drawn with them"


def test_layer_columns_fit_their_content_and_titles_shorten(window: MainWindow) -> None:
    """Columns as wide as what they hold (maintainer, 2026-12-01): a title
    longer than its column's icons or text is cut with an ellipsis, its
    full text a tooltip; a column can still be dragged wider."""
    window.runner.execute("NEW")
    document = window.session.active
    assert document is not None
    _layer, changes = document.create_layer("A rather long layer name for walls")
    window.session.report(document, changes)
    table = window.layers_panel.table
    header = table.horizontalHeader()
    metrics = header.fontMetrics()
    titles = {
        column: str(table.model().headerData(column, Qt.Orientation.Horizontal))
        for column in range(table.columnCount())
    }
    for column, title in titles.items():
        tip = table.model().headerData(
            column, Qt.Orientation.Horizontal, Qt.ItemDataRole.ToolTipRole
        )
        assert tip == title, f"column {column}: the whole title as a tooltip"
        assert header.sectionResizeMode(column) == QHeaderView.ResizeMode.Interactive
    # An icon column: as wide as its icon; a longer title shortened.
    for column in (CURRENT, ON, FROZEN, LOCKED, PLOT):
        assert header.sectionSize(column) <= 48, titles[column]
    for column in (CURRENT, FROZEN, LOCKED):
        assert header.sectionSize(column) < metrics.horizontalAdvance(titles[column]) + 12
    assert header.textElideMode() == Qt.TextElideMode.ElideRight
    # A text column: its longest text whole.
    name = metrics.horizontalAdvance("A rather long layer name for walls")
    assert header.sectionSize(NAME) >= name
    # The linetype's name and its preview, a widget in the cell.
    widget = table.cellWidget(0, LINETYPE)
    assert widget is not None
    assert header.sectionSize(LINETYPE) >= widget.sizeHint().width()


def test_a_selected_cell_keeps_its_own_colours(window: MainWindow) -> None:
    """The selection is a cell's background, never a tint over its own
    colours (maintainer, 2026-11-29): a red layer's swatch stays pure red
    while its row is selected."""
    window.runner.execute("NEW")
    document = window.session.active
    assert document is not None
    layer, changes = document.create_layer("Red")
    window.session.report(document, changes)
    window.session.report(document, document.set_layer_color(layer, CadColor.from_index(1)))
    table = window.layers_panel.table
    assert isinstance(table.itemDelegate(), KeepColoursDelegate)
    assert isinstance(window.budget_panel.table.itemDelegate(), KeepColoursDelegate)
    assert isinstance(window.properties_panel.grid.tree.itemDelegate(), KeepColoursDelegate)
    row = next(
        r for r in range(table.rowCount()) if (item := table.item(r, NAME)) and item.text() == "Red"
    )
    table.selectRow(row)
    table.scrollTo(table.model().index(row, COLOR))
    cell = table.visualRect(table.model().index(row, COLOR))
    image = table.viewport().grab(cell).toImage()
    pure_red = sum(
        1
        for y in range(image.height())
        for x in range(image.width())
        if image.pixelColor(x, y) == QColor(255, 0, 0)
    )
    assert pure_red > 20, "the swatch untinted"


def test_a_steady_icon_looks_the_same_selected() -> None:
    pixmap = QPixmap(14, 14)
    pixmap.fill(QColor(255, 0, 0))
    icon = steady_icon(pixmap)
    normal = icon.pixmap(14, 14, QIcon.Mode.Normal).toImage()
    assert icon.pixmap(14, 14, QIcon.Mode.Selected).toImage() == normal
    assert icon.pixmap(14, 14, QIcon.Mode.Active).toImage() == normal


def test_the_delegate_untints_any_icon_and_swatches_are_steady(qtbot: QtBot) -> None:
    # Each on its own: the delegate for any icon a view shows, the swatch
    # for lists that draw it without that delegate (a combo box's).
    pixmap = QPixmap(14, 14)
    pixmap.fill(QColor(255, 0, 0))
    plain = QIcon(pixmap)  # Qt tints its Selected mode
    view = QTableWidget(1, 1)
    qtbot.addWidget(view)
    item = QTableWidgetItem("x")
    item.setIcon(plain)
    view.setItem(0, 0, item)
    delegate = KeepColoursDelegate(view)
    option = QStyleOptionViewItem()
    option.state = QStyle.StateFlag.State_Selected | QStyle.StateFlag.State_Enabled
    option.decorationSize = QSize(14, 14)
    delegate.initStyleOption(option, view.model().index(0, 0))
    shown = option.icon.pixmap(14, 14, QIcon.Mode.Selected).toImage()
    assert shown == pixmap.toImage()
    red = layers_panel.swatch(CadColor.from_index(1))
    assert red.pixmap(14, 14, QIcon.Mode.Selected).toImage() == red.pixmap(14, 14).toImage()
