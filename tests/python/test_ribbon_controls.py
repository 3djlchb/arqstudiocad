"""The ribbon's controls (ADR 0049 D6): the current layer's list in the
Layers group and the current color's, linetype's and lineweight's in the
Properties group, one row high and as wide as the mockup's, following the
active drawing and changing it as one undo step."""

import pytest
from PySide6.QtGui import QAction, QStandardItemModel
from PySide6.QtWidgets import QComboBox
from pytestqt.qtbot import QtBot
from test_workspaces import make_window, ribbon

import arqstudiocad.ui.ribbon_controls as ribbon_controls
from arqstudiocad.commands.views import BUILT_STYLES, VISUAL_STYLES
from arqstudiocad.core import CadColor, CadError
from arqstudiocad.events import CommandMessage
from arqstudiocad.i18n import set_language
from arqstudiocad.ui.color_picker import ColorPickerDialog
from arqstudiocad.ui.list_samples import LAYER_SAMPLE
from arqstudiocad.ui.main_window import MainWindow
from arqstudiocad.ui.ribbon import ROW_HEIGHT, Ribbon, RibbonGroupWidget
from arqstudiocad.ui.ribbon_controls import (
    MORE_COLORS,
    OPENS,
    CurrentColorControl,
    CurrentLayerControl,
    CurrentLinetypeControl,
    CurrentLineweightControl,
    VisualStyleControl,
    index_of,
)
from arqstudiocad.ui.viewport import Viewport
from arqstudiocad.workspaces import (
    CAD,
    CURRENT_COLOR,
    CURRENT_LAYER,
    CURRENT_LINETYPE,
    CURRENT_LINEWEIGHT,
    LAYER_TOOLS,
    VISUAL_STYLE,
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


def color_control(window: MainWindow) -> CurrentColorControl:
    control = group_of(window, "properties").controls[CURRENT_COLOR]
    assert isinstance(control, CurrentColorControl)
    return control


def lineweight_control(window: MainWindow) -> CurrentLineweightControl:
    control = group_of(window, "properties").controls[CURRENT_LINEWEIGHT]
    assert isinstance(control, CurrentLineweightControl)
    return control


def entries(control: QComboBox) -> list[str]:
    return [control.itemText(i) for i in range(control.count())]


# The data, without Qt


def test_the_home_groups_name_the_controls_at_the_mockup_s_widths() -> None:
    home = CAD.ribbon[0]
    groups = {group.name: group for group in home.groups}
    assert groups["layers"].commands == ("LAYER", CURRENT_LAYER, *LAYER_TOOLS)
    assert groups["layers"].control_width(CURRENT_LAYER) == 210
    properties = groups["properties"]
    assert properties.commands == (
        "MATCHPROP",
        CURRENT_COLOR,
        CURRENT_LINEWEIGHT,
        CURRENT_LINETYPE,
    ), "AutoCAD's order, top to bottom (ADR 0060 D3)"
    for control in (CURRENT_COLOR, CURRENT_LINETYPE, CURRENT_LINEWEIGHT):
        assert properties.control_width(control) == 150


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


@pytest.mark.parametrize("name", ["ERASE", "LAYER", CURRENT_LAYER])
def test_only_small_buttons_of_the_group_stand_side_by_side(name: str) -> None:
    with pytest.raises(ValueError, match="is not a small button"):
        RibbonGroup(
            "g",
            lambda: "G",
            ("LAYER", CURRENT_LAYER, "LAYOFF"),
            large=frozenset({"LAYER"}),
            in_row=frozenset({"LAYOFF", name}),
        )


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
    shown = (
        (layer_control(window), 210),
        (color_control(window), 150),
        (linetype_control(window), 150),
        (lineweight_control(window), 150),
    )
    for control, width in shown:
        assert control.height() == ROW_HEIGHT
        assert control.width() == width
    rows = [color_control(window), lineweight_control(window), linetype_control(window)]
    tops = [control.geometry().top() for control in rows]
    assert tops == sorted(tops) and len(set(tops)) == 3, "three rows, color first"
    assert len({control.geometry().left() for control in rows}) == 1, "one column"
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
    sample = control.itemIcon(1).pixmap(LAYER_SAMPLE).toImage()
    red = sample.pixelColor(sample.width() - 8, 8)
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
    names = [control.itemData(i) for i in range(control.count() - 1)]
    assert control.itemData(control.count() - 1) is OPENS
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


# The current color


def test_the_color_list_offers_bylayer_byblock_and_the_standard_colors(qtbot: QtBot) -> None:
    window = make_window(qtbot)
    document = window.session.new_document()
    layer_id = document.current_layer.id
    window.session.report(document, document.set_layer_color(layer_id, CadColor.from_index(3)))
    control = color_control(window)
    colors = [control.itemData(i) for i in range(control.count())]
    assert colors[:2] == [CadColor.by_layer(), CadColor.by_block()]
    assert colors[2:11] == [CadColor.from_index(i) for i in range(1, 10)]
    assert colors[-1] == MORE_COLORS
    assert control.currentText() == "ByLayer"
    green = control.itemIcon(0).pixmap(10, 10).toImage().pixelColor(5, 5)
    assert (green.red(), green.green(), green.blue()) == (0, 255, 0), "the layer's color"


def test_choosing_a_color_makes_it_current_as_one_undo_step(qtbot: QtBot) -> None:
    window = make_window(qtbot)
    document = window.session.new_document()
    control = color_control(window)
    control.activated.emit(index_of(control, CadColor.from_index(5)))
    assert document.current_color == CadColor.from_index(5)
    assert control.currentText() == "Blue"
    window.session.report(document, document.undo())
    assert document.current_color == CadColor.by_layer()
    assert control.currentData() == CadColor.by_layer(), "it follows the undo"
    window.session.edit(document, lambda d: d.set_current_color(CadColor.by_block()))
    assert control.currentData() == CadColor.by_block(), "and a change made elsewhere"


def test_more_colors_opens_the_picker_and_a_true_color_is_listed(
    qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    window = make_window(qtbot)
    document = window.session.new_document()
    control = color_control(window)
    picked = CadColor.from_rgb(10, 20, 30)
    answers = [True, False]
    picks = [picked, CadColor.from_rgb(40, 50, 60)]

    class Picker:
        DialogCode = ColorPickerDialog.DialogCode

        def __init__(self, current: CadColor | None, **given: object) -> None:
            assert current == document.current_color and given["document"] is document

        def exec(self) -> object:
            accepted = answers.pop(0)
            return self.DialogCode.Accepted if accepted else self.DialogCode.Rejected

        def selected_color(self) -> CadColor:
            return picks.pop(0)

    monkeypatch.setattr(ribbon_controls, "ColorPickerDialog", Picker)
    control.activated.emit(control.findData(MORE_COLORS))
    assert document.current_color == picked
    assert control.currentData() == picked
    assert control.currentText() == "10,20,30"
    undo_steps = len(document.undo_history)
    control.setCurrentIndex(control.findData(MORE_COLORS))
    control.activated.emit(control.currentIndex())  # cancelled this time
    assert document.current_color == picked
    assert len(document.undo_history) == undo_steps, "nothing recorded"
    assert control.currentData() == picked, "the list shows the drawing as it is"


def test_a_current_true_color_set_elsewhere_is_listed(qtbot: QtBot) -> None:
    window = make_window(qtbot)
    document = window.session.new_document()
    control = color_control(window)
    unseen = CadColor.from_rgb(1, 2, 3)  # never picked here, so not recent
    window.session.edit(document, lambda d: d.set_current_color(unseen))
    assert control.currentData() == unseen
    assert control.currentText() == "1,2,3"


# The current lineweight


def test_the_lineweight_list_offers_bylayer_byblock_default_and_the_standard_ones(
    qtbot: QtBot,
) -> None:
    window = make_window(qtbot)
    window.session.new_document()
    control = lineweight_control(window)
    values = [control.itemData(i) for i in range(control.count() - 1)]
    assert control.itemData(control.count() - 1) is OPENS
    assert values[:3] == ["ByLayer", "ByBlock", "Default"]
    assert "0.25 mm" in values and values[-1] == "2.11 mm"
    assert len(values) == 3 + 24, "AutoCAD's 24 standard lineweights"
    assert control.currentText() == "ByLayer"


def test_choosing_a_lineweight_makes_it_current_as_one_undo_step(qtbot: QtBot) -> None:
    window = make_window(qtbot)
    document = window.session.new_document()
    control = lineweight_control(window)
    control.activated.emit(control.findData("0.50 mm"))
    assert document.current_lineweight == "0.50 mm"
    window.session.report(document, document.undo())
    assert document.current_lineweight == "ByLayer"
    assert control.currentData() == "ByLayer", "it follows the undo"
    window.session.edit(document, lambda d: d.set_current_lineweight("Default"))
    assert control.currentData() == "Default", "and a change made elsewhere"


def test_the_property_lists_speak_the_user_s_language(qtbot: QtBot) -> None:
    window = make_window(qtbot)
    document = window.session.new_document()
    window.session.edit(document, lambda d: d.set_current_lineweight("0.25 mm"))
    try:
        set_language("es")
        window.retranslate()
        assert color_control(window).currentText() == "Por capa"
        assert color_control(window).toolTip() == "Color actual"
        assert color_control(window).itemText(color_control(window).count() - 1) == "Más colores…"
        lineweights = lineweight_control(window)
        assert lineweights.itemText(0) == "Por capa"
        assert lineweights.itemText(2) == "Por defecto"
        assert lineweights.currentText() == "0.25 mm"
        assert lineweights.toolTip() == "Grosor de línea actual"
    finally:
        set_language("en")
        window.retranslate()


# The core's API, as the lists use it


def test_the_core_refuses_a_current_color_or_lineweight_no_entity_may_take(
    qtbot: QtBot,
) -> None:
    window = make_window(qtbot)
    document = window.session.new_document()
    for refused in ("0.51 mm", "bylayer", "", "2.12 mm"):
        with pytest.raises(CadError):
            document.set_current_lineweight(refused)
    assert document.current_lineweight == "ByLayer"
    changes = document.set_current_color(CadColor.from_index(2))
    assert changes.document_changed
    assert document.undo_name == "CECOLOR"


# The visual style (ADR 0057 D7)


def test_a_style_not_built_yet_shows_disabled_coming_later(
    qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Every style is drawn since ADR 0057 delivery 4: one added before it
    # is drawn shows so.
    assert list(BUILT_STYLES) == list(VISUAL_STYLES)
    monkeypatch.setattr(ribbon_controls, "BUILT_STYLES", VISUAL_STYLES[:-1])
    window = make_window(qtbot)
    window.session.new_document()
    control = group_of(window, "visual_styles").controls[VISUAL_STYLE]
    assert isinstance(control, VisualStyleControl)
    model = control.model()
    assert isinstance(model, QStandardItemModel)
    waiting = [i for i in range(control.count()) if not model.item(i).isEnabled()]
    assert [control.itemData(i) for i in waiting] == [VISUAL_STYLES[-1]]
    assert model.item(waiting[0]).toolTip() == "Coming later"


def test_the_visual_style_list_shows_and_sets_the_current_viewport_s(qtbot: QtBot) -> None:
    window = make_window(qtbot)
    control = group_of(window, "visual_styles").controls[VISUAL_STYLE]
    assert isinstance(control, VisualStyleControl)
    assert not control.isEnabled(), "no drawing open"
    document = window.session.new_document()
    viewport = window.viewport_for(document)
    assert isinstance(viewport, Viewport)
    assert control.isEnabled()
    assert [control.itemData(i) for i in range(control.count())] == list(VISUAL_STYLES)
    model = control.model()
    assert isinstance(model, QStandardItemModel)
    built = [control.itemData(i) for i in range(control.count()) if model.item(i).isEnabled()]
    assert built == list(BUILT_STYLES), "those not built yet are disabled"
    assert not any(control.itemIcon(i).isNull() for i in range(control.count()))
    assert control.currentData() == "2dwireframe"
    control.activated.emit(index_of(control, "shaded"))
    assert viewport.visual_style == "shaded" and viewport.view.shaded
    # Set from the bracket's menu: the list follows.
    window._set_style(viewport, "wireframe")
    assert control.currentData() == "wireframe"
    assert not viewport.view.shaded
