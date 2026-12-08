"""The ribbon's controls (ADR 0049 D6): the current layer's list in the
Layers group and the current linetype's in the Properties group, one row
high and as wide as the mockup's, following the active drawing and changing
it as one undo step."""

import pytest
from PySide6.QtGui import QAction, QStandardItemModel
from pytestqt.qtbot import QtBot
from test_workspaces import make_window, ribbon

from arqstudiocad.core import CadColor
from arqstudiocad.events import CommandMessage
from arqstudiocad.i18n import set_language
from arqstudiocad.ui.main_window import MainWindow
from arqstudiocad.ui.ribbon import ROW_HEIGHT, Ribbon, RibbonGroupWidget
from arqstudiocad.ui.ribbon_controls import CurrentLayerControl, CurrentLinetypeControl
from arqstudiocad.workspaces import (
    CAD,
    CURRENT_LAYER,
    CURRENT_LINETYPE,
    Discipline,
    RibbonGroup,
    RibbonTab,
)


def group_of(window: MainWindow, name: str) -> RibbonGroupWidget:
    return next(g for g in ribbon(window).groups if g.group.name == name)


def layer_control(window: MainWindow) -> CurrentLayerControl:
    control = group_of(window, "layers").controls[CURRENT_LAYER]
    assert isinstance(control, CurrentLayerControl)
    return control


def linetype_control(window: MainWindow) -> CurrentLinetypeControl:
    control = group_of(window, "properties").controls[CURRENT_LINETYPE]
    assert isinstance(control, CurrentLinetypeControl)
    return control


def entries(control: CurrentLayerControl | CurrentLinetypeControl) -> list[str]:
    return [control.itemText(i) for i in range(control.count())]


# The data, without Qt


def test_the_home_groups_name_the_controls_at_the_mockup_s_widths() -> None:
    home = CAD.ribbon[0]
    groups = {group.name: group for group in home.groups}
    assert groups["layers"].commands == ("LAYER", CURRENT_LAYER)
    assert groups["layers"].control_width(CURRENT_LAYER) == 170
    assert groups["properties"].commands == ("MATCHPROP", CURRENT_LINETYPE)
    assert groups["properties"].control_width(CURRENT_LINETYPE) == 130


def test_a_control_is_no_command() -> None:
    group = RibbonGroup("g", lambda: "G", ("LAYER", CURRENT_LAYER))
    assert group.items() == {"LAYER"}
    assert CURRENT_LAYER not in CAD.commands()
    assert CURRENT_LINETYPE not in CAD.items()


@pytest.mark.parametrize(
    ("commands", "large", "widths", "message"),
    [
        ((CURRENT_LAYER,), frozenset({CURRENT_LAYER}), (), "one row high"),
        (("LAYER",), frozenset(), ((CURRENT_LAYER, 170),), "is not a control"),
        (("LAYER",), frozenset(), (("LAYER", 170),), "is not a control"),
        ((CURRENT_LAYER,), frozenset(), ((CURRENT_LAYER, 0),), "needs a width"),
    ],
)
def test_a_group_refuses_a_control_it_cannot_show(
    commands: tuple[str, ...],
    large: frozenset[str],
    widths: tuple[tuple[str, int], ...],
    message: str,
) -> None:
    with pytest.raises(ValueError, match=message):
        RibbonGroup("g", lambda: "G", commands, large=large, control_widths=widths)


# The ribbon


def test_a_ribbon_without_its_controls_leaves_them_out(qtbot: QtBot) -> None:
    action = QAction("Layer")
    group = RibbonGroup(
        "g", lambda: "G", ("LAYER", CURRENT_LAYER), control_widths=((CURRENT_LAYER, 170),)
    )
    discipline = Discipline("d", lambda: "D", (RibbonTab("t", lambda: "T", (group,)),))
    bare = Ribbon(discipline, {"LAYER": action})
    qtbot.addWidget(bare)
    assert bare.groups[0].controls == {}
    assert len(bare.groups[0].buttons) == 1


def test_a_control_takes_a_small_button_s_place(qtbot: QtBot) -> None:
    window = make_window(qtbot)
    for control, width in ((layer_control(window), 170), (linetype_control(window), 130)):
        assert control.height() == ROW_HEIGHT
        assert control.width() == width
    group = group_of(window, "layers")
    large = group.buttons[0]
    control = layer_control(window)
    assert control.geometry().left() > large.geometry().right(), "beside the large button"
    first_small = group_of(window, "home_block").buttons[1]  # Create Block
    assert control.geometry().top() == first_small.geometry().top(), "on the first row"


# The current layer


def test_the_layer_list_shows_the_drawing_s_layers_and_the_current_one(qtbot: QtBot) -> None:
    window = make_window(qtbot)
    control = layer_control(window)
    assert not control.isEnabled(), "no drawing open"
    document = window.session.new_document()
    layer_id, changes = document.create_layer("Walls")
    window.session.report(document, changes)
    window.session.report(document, document.set_layer_color(layer_id, CadColor.from_index(1)))
    assert control.isEnabled()
    assert entries(control) == ["0", "Walls"]
    assert control.currentText() == "0"
    red = control.itemIcon(1).pixmap(10, 10).toImage().pixelColor(5, 5)
    assert (red.red(), red.green(), red.blue()) == (255, 0, 0), "the layer's color"


def test_choosing_a_layer_makes_it_current_as_one_undo_step(qtbot: QtBot) -> None:
    window = make_window(qtbot)
    document = window.session.new_document()
    layer_id, changes = document.create_layer("Walls")
    window.session.report(document, changes)
    control = layer_control(window)
    control.activated.emit(1)
    assert document.current_layer.id == layer_id
    assert control.currentText() == "Walls"
    window.session.report(document, document.undo())
    assert document.current_layer.name == "0"
    assert control.currentText() == "0", "it follows the undo"


def test_the_layer_list_follows_changes_made_elsewhere(qtbot: QtBot) -> None:
    window = make_window(qtbot)
    document = window.session.new_document()
    layer_id, changes = document.create_layer("Walls")
    window.session.report(document, changes)
    control = layer_control(window)
    window.session.edit(document, lambda d: d.set_current_layer(layer_id))
    assert control.currentText() == "Walls"
    window.session.edit(document, lambda d: d.rename_layer(layer_id, "Muros"))
    assert entries(control) == ["0", "Muros"]
    assert control.currentText() == "Muros"
    other = window.session.new_document()
    assert entries(control) == ["0"], "the drawing in front"
    window.session.activate(document)
    assert control.currentText() == "Muros"
    window.session.close(other)


def test_a_frozen_layer_cannot_be_chosen(qtbot: QtBot) -> None:
    window = make_window(qtbot)
    document = window.session.new_document()
    layer_id, changes = document.create_layer("Old")
    window.session.report(document, changes)
    window.session.edit(document, lambda d: d.set_layer_frozen(layer_id, True))
    control = layer_control(window)
    model = control.model()
    assert isinstance(model, QStandardItemModel)
    assert model.item(0).isEnabled()
    assert not model.item(1).isEnabled()
    messages: list[CommandMessage] = []
    window.bus.subscribe(CommandMessage, messages.append)
    control.setCurrentIndex(1)  # as if it were chosen anyway
    control.activated.emit(1)
    assert document.current_layer.name == "0", "the core refuses it"
    assert messages, "the refusal is reported"
    assert control.currentText() == "0", "the list shows the drawing as it is"


# The current linetype


def test_the_linetype_list_offers_bylayer_byblock_and_the_loaded_ones(qtbot: QtBot) -> None:
    window = make_window(qtbot)
    document = window.session.new_document()
    window.session.report(document, document.load_linetypes([("DASHED", "__ __", [0.5, -0.25])]))
    control = linetype_control(window)
    names = [control.itemData(i) for i in range(control.count())]
    assert names[:2] == ["ByLayer", "ByBlock"]
    assert "Continuous" in names and "DASHED" in names
    assert len(names) == len({name.casefold() for name in names}), "each once"
    assert control.currentText() == "ByLayer"


def test_choosing_a_linetype_makes_it_current_as_one_undo_step(qtbot: QtBot) -> None:
    window = make_window(qtbot)
    document = window.session.new_document()
    window.session.report(document, document.load_linetypes([("DASHED", "__ __", [0.5, -0.25])]))
    control = linetype_control(window)
    control.activated.emit(control.findData("DASHED"))
    assert document.current_linetype == "DASHED"
    window.session.report(document, document.undo())
    assert document.current_linetype.casefold() == "bylayer"
    assert control.currentData() == "ByLayer", "it follows the undo"
    window.session.edit(document, lambda d: d.set_current_linetype("ByBlock"))
    assert control.currentData() == "ByBlock", "and a change made elsewhere"


def test_the_controls_speak_the_user_s_language(qtbot: QtBot) -> None:
    window = make_window(qtbot)
    window.session.new_document()
    try:
        set_language("es")
        window.retranslate()
        assert linetype_control(window).currentText() == "Por capa"
        assert linetype_control(window).toolTip() == "Tipo de línea actual"
        assert layer_control(window).toolTip() == "Capa actual"
    finally:
        set_language("en")
        window.retranslate()
    assert linetype_control(window).currentText() == "ByLayer"
