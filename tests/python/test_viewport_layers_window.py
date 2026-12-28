"""The Layers palette's column of the viewports chosen, and what the sheet
shows of it (ADR 0072 D8; delivery 6)."""

from pathlib import Path
from typing import cast

from pytestqt.qtbot import QtBot
from test_layouts_work import UNLOCKED, on_sheet, pixel

from arqstudiocad.core import CadChangeSet, CadDocument
from arqstudiocad.ui.layers_panel import FROZEN_HERE, LayersPanel
from arqstudiocad.ui.main_window import MainWindow


def panel(window: MainWindow) -> LayersPanel:
    return cast(LayersPanel, window.panels["layers"])


def row_of(shown: LayersPanel, layer: int) -> int:
    return next(r for r in range(shown.table.rowCount()) if shown.layer_id_at(r) == layer)


def frozen(document: CadDocument) -> list[frozenset[int]]:
    front = document.layouts[0].id
    return [frozenset(v.frozen_layers) for v in document.layout_viewports(front)]


def test_the_column_is_there_while_a_viewport_is_chosen(qtbot: QtBot, tmp_path: Path) -> None:
    window, document, _, viewport = on_sheet(qtbot, tmp_path, **UNLOCKED)
    shown = panel(window)
    assert shown.table.isColumnHidden(FROZEN_HERE)
    window.session.select(document, (viewport,))
    assert not shown.table.isColumnHidden(FROZEN_HERE)
    header = shown.table.horizontalHeaderItem(FROZEN_HERE)
    assert header is not None and header.text() == "Frozen in Viewport"
    window.session.clear_selection(document)
    assert shown.table.isColumnHidden(FROZEN_HERE)
    window.runner.execute("MSPACE")
    assert document.entered_viewport == viewport
    assert not shown.table.isColumnHidden(FROZEN_HERE)
    window.session.show_layout(document, None)
    assert shown.table.isColumnHidden(FROZEN_HERE)


def test_a_click_freezes_the_layer_there_alone(qtbot: QtBot, tmp_path: Path) -> None:
    window, document, _, viewport = on_sheet(qtbot, tmp_path, **UNLOCKED)
    other: list[int] = []

    def add(d: CadDocument) -> CadChangeSet:
        made, changes = d.add_viewports([((320.0, 20.0), (400.0, 90.0))])
        other.extend(made)
        return changes

    window.session.edit(document, add)
    layer, _ = document.create_layer("Walls")
    shown = panel(window)
    shown.refresh()
    window.session.select(document, (viewport,))
    before = frozen(document)
    row = row_of(shown, layer)

    def icon() -> int:
        item = shown.table.item(row, FROZEN_HERE)
        assert item is not None
        return item.icon().cacheKey()

    off = icon()
    shown.table.cellClicked.emit(row, FROZEN_HERE)
    assert frozen(document) == [before[0] | {layer}, before[1]] and icon() != off
    assert not document.get_layer(layer).is_frozen
    # With both, it is frozen when it is so in the two of them.
    window.session.select(document, (other[0],))
    assert icon() == off
    shown.table.cellClicked.emit(row, FROZEN_HERE)
    assert all(layer in each for each in frozen(document)) and icon() != off
    shown.table.cellClicked.emit(row, FROZEN_HERE)
    assert not any(layer in each for each in frozen(document)) and icon() == off
    window.runner.execute("U")
    assert all(layer in each for each in frozen(document)), "each click is a step"
    assert icon() != off, "the table follows"


def test_the_sheet_shows_it_at_once(qtbot: QtBot, tmp_path: Path) -> None:
    window, document, view, viewport = on_sheet(qtbot, tmp_path, **UNLOCKED)
    view.zoom_extents()
    with_it = view.grab().toImage()
    window.session.select(document, (viewport,))
    shown = panel(window)
    selected = view.grab().toImage()
    assert selected != with_it
    model_layers = model_layers_of(document)
    for layer in model_layers:
        shown.table.cellClicked.emit(row_of(shown, layer), FROZEN_HERE)
    window.session.clear_selection(document)
    assert view.grab().toImage() != with_it
    for _ in model_layers:
        window.runner.execute("U")
    assert view.grab().toImage() == with_it


def model_layers_of(document: CadDocument) -> set[int]:
    front = document.front_layout
    document.bring_to_front(None)
    names = {entity.layer for entity in document.get_entities()}
    document.bring_to_front(front)
    return {layer.id for layer in document.get_layers() if layer.name in names}


def test_the_sheet_follows_an_edge_that_changes(qtbot: QtBot, tmp_path: Path) -> None:
    window, document, view, _ = on_sheet(qtbot, tmp_path, **UNLOCKED)
    circle, changes = document.add_circle((360.0, 60.0), 15.0)
    window.session.report(document, changes)
    clipped, changes = document.add_clipped_viewport(circle)
    window.session.report(document, changes)
    made = next(v for v in document.layout_viewports(document.layouts[0].id) if v.id == clipped)
    window.runner.execute("MSPACE")
    y = made.view_center[1]
    _, changes = document.add_line((-1000.0, y), (1000.0, y))
    window.session.report(document, changes)
    window.runner.execute("PSPACE")
    window.session.clear_selection(document)
    view.zoom_extents()

    def crossed() -> bool:
        """Whether the model's line is seen 20 to the right of the center,
        beyond the first edge."""
        at, image = pixel(view, (380.0, 60.0)), view.grab().toImage()
        ratio = image.devicePixelRatio()
        x, middle = round(at.x() * ratio), round(at.y() * ratio)
        paper = image.pixelColor(x, middle - 12)
        return any(image.pixelColor(x, middle + d) != paper for d in range(-3, 4))

    assert not crossed()
    window.session.edit(document, lambda d: d.scale_entities([circle], (360.0, 60.0), 5.0 / 3.0))
    assert crossed()
    window.runner.execute("U")
    assert not crossed()
