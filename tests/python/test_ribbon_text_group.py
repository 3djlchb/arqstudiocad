"""The Text group's style, height and justification (ADR 0061 D7): beside
the button in Annotate, in the panel under the group's name in Home, both
showing what the next text takes."""

import xml.etree.ElementTree as ET

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QComboBox, QLabel
from pytestqt.qtbot import QtBot
from test_workspaces import make_window, ribbon

from arqstudiocad.commands.draw import MTEXT_JUSTIFY
from arqstudiocad.commands.draw import TEXT_HEIGHT as TEXTSIZE
from arqstudiocad.core import CadDocument
from arqstudiocad.events import CommandMessage
from arqstudiocad.i18n import set_language
from arqstudiocad.ui.command_icons import control_icon_files
from arqstudiocad.ui.main_window import MainWindow
from arqstudiocad.ui.ribbon import NameButton, NamePanel, RibbonGroupWidget
from arqstudiocad.ui.ribbon_controls import (
    NOTE_ROLE,
    TextHeightControl,
    TextJustifyControl,
    TextStyleControl,
)
from arqstudiocad.workspaces import (
    TEXT_CONTROLS,
    TEXT_HEIGHT,
    TEXT_JUSTIFY,
    TEXT_STYLE,
    RibbonGroup,
)


@pytest.fixture
def window(qtbot: QtBot) -> MainWindow:
    window = make_window(qtbot)
    window.session.new_document()
    return window


def group_of(window: MainWindow, name: str) -> RibbonGroupWidget:
    return next(g for g in ribbon(window).groups if g.group.name == name)


def document_of(window: MainWindow) -> CadDocument:
    document = window.session.active
    assert document is not None
    return document


def add_style(window: MainWindow, name: str, height: float = 0.0) -> None:
    document = document_of(window)
    window.session.edit(document, lambda d: d.create_text_style(name))
    style = document.text_style(name)
    assert style is not None
    window.session.edit(document, lambda d: d.set_text_style(name, style.replace(height=height)))


def style_of(group: RibbonGroupWidget | NamePanel) -> TextStyleControl:
    control = group.controls[TEXT_STYLE]
    assert isinstance(control, TextStyleControl)
    return control


def height_of(group: RibbonGroupWidget | NamePanel) -> TextHeightControl:
    control = group.controls[TEXT_HEIGHT]
    assert isinstance(control, TextHeightControl)
    return control


def justify_of(group: RibbonGroupWidget | NamePanel) -> TextJustifyControl:
    control = group.controls[TEXT_JUSTIFY]
    assert isinstance(control, TextJustifyControl)
    return control


def choose(combo: QComboBox, data: object) -> None:
    """Picks the row holding ``data``, as a click on it."""
    index = combo.findData(data)
    assert index >= 0, data
    combo.setCurrentIndex(index)
    combo.activated.emit(index)


def type_height(control: TextHeightControl, text: str) -> None:
    control.field.selectAll()
    QTest.keyClicks(control.field, text)
    QTest.keyClick(control.field, Qt.Key.Key_Return)


def opened(qtbot: QtBot, window: MainWindow) -> NamePanel:
    """Home's panel, open under the group's name."""
    panel = group_of(window, "home_text").name_panel
    assert panel is not None
    panel.popup(window.mapToGlobal(QPoint(100, 100)))
    qtbot.waitUntil(panel.isVisible)
    return panel


def test_annotate_shows_them_and_home_only_under_its_name(qtbot: QtBot, window: MainWindow) -> None:
    annotate, home = group_of(window, "text"), group_of(window, "home_text")
    assert tuple(annotate.controls) == TEXT_CONTROLS
    assert annotate.name_panel is None and isinstance(annotate.title, QLabel)
    assert home.controls == {}
    assert isinstance(home.title, NameButton) and home.title.text() == home.group.title()
    panel = home.name_panel
    assert panel is not None and panel.controls == {}, "made when it first opens"
    opened(qtbot, window)
    assert tuple(panel.controls) == TEXT_CONTROLS
    panel.close()
    assert isinstance(group_of(window, "layers").title, QLabel), "no panel, no arrow"


def test_a_name_panel_holds_no_panel_button() -> None:
    with pytest.raises(ValueError, match="not a control or a command"):
        RibbonGroup("x", lambda: "X", ("LINE",), name_panel=("panel:x",))


def test_a_style_chosen_is_the_current_one_and_one_undo_step(
    qtbot: QtBot, window: MainWindow
) -> None:
    add_style(window, "Notes")
    control = style_of(group_of(window, "text"))
    in_home = style_of(opened(qtbot, window))
    assert control.currentText() == in_home.currentText() == "Standard"
    choose(control, "Notes")
    document = document_of(window)
    assert document.current_text_style() == "Notes"
    assert in_home.currentText() == "Notes"
    window.runner.execute("U")
    assert document.current_text_style() == "Standard"
    assert control.currentText() == in_home.currentText() == "Standard"


def test_the_last_entry_opens_text_styles_and_closes_the_panel(
    qtbot: QtBot, window: MainWindow, monkeypatch: pytest.MonkeyPatch
) -> None:
    panel = opened(qtbot, window)
    control = style_of(panel)
    asked: list[bool] = []
    monkeypatch.setattr(control, "_manage", lambda: asked.append(panel.isVisible()))
    control.setCurrentIndex(control.count() - 1)
    control.activated.emit(control.count() - 1)
    assert asked == [False], "the panel is closed before it runs"
    assert control.currentText() == "Standard", "the list shows the style again"


def test_the_list_notes_and_previews_each_style(qtbot: QtBot, window: MainWindow) -> None:
    add_style(window, "Titles", 5.0)
    control = style_of(group_of(window, "text"))
    ribbon(window).setCurrentIndex([t.name for t in ribbon(window).tabs].index("annotate"))
    control.showPopup()
    titles = control.findData("Titles")
    assert control.itemData(titles, NOTE_ROLE) == "5"
    control.highlighted.emit(titles)
    assert control.peek is not None and control.peek.isVisible()
    assert control.peek.name.text() == "Titles" and "5" in control.peek.height_text.text()
    control.highlighted.emit(control.count() - 1)
    assert not control.peek.isVisible(), "Text Styles… has no look"
    control.highlighted.emit(titles)
    control.hidePopup()
    assert not control.peek.isVisible()


def test_a_height_typed_is_the_next_texts_in_both(qtbot: QtBot, window: MainWindow) -> None:
    control = height_of(group_of(window, "text"))
    panel = opened(qtbot, window)
    in_home = height_of(panel)
    assert control.currentText() == in_home.currentText() == "2.5"
    type_height(in_home, "7")
    assert panel.isVisible(), "Enter keeps the panel open"
    assert window.runner.context.remembered[TEXTSIZE] == 7.0
    assert control.currentText() == in_home.currentText() == "7"
    assert [control.itemData(i) for i in range(control.count())] == [7.0, 2.5]
    choose(control, 2.5)
    assert in_home.currentText() == "2.5" and window.runner.context.remembered[TEXTSIZE] == 2.5


@pytest.mark.parametrize("text", ["0", "-2", "abc", "2,5", "inf"])
def test_a_height_that_is_none_is_refused(window: MainWindow, text: str) -> None:
    said: list[str] = []
    window.session.bus.subscribe(CommandMessage, lambda e: said.append(e.text))
    control = height_of(group_of(window, "text"))
    type_height(control, text)
    assert len(said) == 1 and text in said[0]
    assert control.currentText() == "2.5"
    assert TEXTSIZE not in window.runner.context.remembered


def test_esc_gives_the_height_back_before_it_closes_the_panel(
    qtbot: QtBot, window: MainWindow
) -> None:
    panel = opened(qtbot, window)
    control = height_of(panel)
    QTest.keyClicks(control.field, "9")
    QTest.keyClick(control.field, Qt.Key.Key_Escape)
    assert control.currentText() == "2.5" and panel.isVisible()


def test_a_style_of_fixed_height_locks_the_field(window: MainWindow) -> None:
    add_style(window, "Titles", 5.0)
    group = group_of(window, "text")
    choose(style_of(group), "Titles")
    control = height_of(group)
    assert not control.isEnabled() and control.currentText() == "5"
    assert "Titles" in control.toolTip()
    choose(style_of(group), "Standard")
    assert control.isEnabled() and control.currentText() == "2.5"


def test_they_follow_what_the_commands_used(window: MainWindow) -> None:
    group = group_of(window, "text")
    for answer in ("TEXT", "0,0", "4", "0", "Hall", ""):
        window.runner.execute(answer)
    assert height_of(group).currentText() == "4"


def test_mtext_takes_them(window: MainWindow, monkeypatch: pytest.MonkeyPatch) -> None:
    group = group_of(window, "text")
    type_height(height_of(group), "6")
    choose(justify_of(group), "MC")
    assert window.runner.context.remembered[MTEXT_JUSTIFY] == "MC"
    monkeypatch.setattr(window.runner.context.ui, "edit_text", lambda *a, **k: "Hall")
    for answer in ("MTEXT", "0,0", "50,20"):
        window.runner.execute(answer)
    texts = [e.text for e in document_of(window).get_entities() if e.text is not None]
    assert [(t.height, t.justification) for t in texts] == [(6.0, "MiddleCenter")]


def test_a_text_of_fixed_height_leaves_the_users_height(
    window: MainWindow, monkeypatch: pytest.MonkeyPatch
) -> None:
    add_style(window, "Titles", 5.0)
    group = group_of(window, "text")
    choose(style_of(group), "Titles")
    monkeypatch.setattr(window.runner.context.ui, "edit_text", lambda *a, **k: "Hall")
    for answer in ("MTEXT", "0,0", "50,20"):
        window.runner.execute(answer)
    choose(style_of(group), "Standard")
    assert height_of(group).currentText() == "2.5"


def test_they_speak_the_users_language(qtbot: QtBot, window: MainWindow) -> None:
    group = group_of(window, "text")
    panel = opened(qtbot, window)
    set_language("es")
    try:
        ribbon(window).retranslate()
        assert justify_of(group).currentText() == "Superior izquierda"
        assert style_of(group).itemText(style_of(group).count() - 1) == "Estilos de texto…"
        assert {label.text() for label in panel.findChildren(QLabel)} >= {"Estilo", "Altura"}
    finally:
        set_language("en")


@pytest.mark.parametrize("control", TEXT_CONTROLS)
def test_their_icons_follow_the_house_style(control: str) -> None:
    ink = {"dark": "#D4D7DC", "light": "#3D434B"}
    drawn = {}
    for theme in ("dark", "light"):
        path = control_icon_files(control, theme)[16]
        drawn[theme] = path.read_text(encoding="utf-8")
        root = ET.fromstring(drawn[theme])
        assert root.get("viewBox") == "0 0 24 24" and root.get("width") == "16"
        assert [g.get("stroke") for g in root] == [ink[theme], "#FF8A1F"]
        assert {g.get("stroke-width") for g in root} == {"2.25"}
    assert drawn["dark"].replace(ink["dark"], ink["light"]) == drawn["light"]
    assert control_icon_files("control:current_layer", "dark") == {}
