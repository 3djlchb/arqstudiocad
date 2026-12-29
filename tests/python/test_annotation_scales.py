"""The model's annotation scale (ADR 0073 D5, D7, D8, delivery 4): what the
core gives of it, CANNOSCALE, ANNOALLVISIBLE and MSLTSCALE, the status bar's
button and switch, and what a viewport says of its annotations' scale."""

from pathlib import Path
from typing import Any

import pytest
from annotation_samples import Places, annotated_file
from pytestqt.qtbot import QtBot
from test_layouts_window import make_window, said
from test_layouts_work import UNLOCKED, on_sheet
from test_trim import Harness

from arqstudiocad.annotation_scales import change_annotations
from arqstudiocad.core import CadApplication, CadDocument, CadError
from arqstudiocad.events import AnnotationsChanged
from arqstudiocad.i18n import set_language
from arqstudiocad.ui.main_window import MainWindow

#: A text at 1:50 and, elsewhere, at 1:100; and one at 1:100 only.
NOTES: dict[str, Places] = {
    "both": {50: (0.0, 1.0), 100: (0.0, 3.0)},
    "one": {100: (5.0, 1.0)},
}


def notes(folder: Path) -> CadDocument:
    return CadApplication().open_document(annotated_file(folder, NOTES))


def window_with_notes(
    qtbot: QtBot, folder: Path, front: bool = False
) -> tuple[MainWindow, CadDocument]:
    window = make_window(qtbot)
    return window, window.session.open_document(annotated_file(folder, NOTES, front))


def rows(window: MainWindow) -> dict[str, Any]:
    menu = window.annotation_scale_button.scales_menu(window)
    return {a.objectName(): a for a in menu.actions() if a.objectName()}


# What the core gives


def test_the_current_scale_is_read_and_kept(tmp_path: Path) -> None:
    document = notes(tmp_path)
    annotations = document.annotations
    assert annotations.exist and annotations.all_visible and annotations.scales_linetypes
    steps = document.undo_history
    annotations.set_current("1:50")
    assert (annotations.current.name, annotations.current.reduction) == ("1:50", 50)
    assert annotations.current.matches
    annotations.set_current("1:35")
    assert (annotations.current.name, annotations.current.reduction) == ("1:35", 35)
    with pytest.raises(CadError):
        annotations.set_current("nothing")
    assert annotations.current.name == "1:35"
    annotations.set_all_visible(False)
    annotations.set_scales_linetypes(False)
    assert document.is_modified and document.undo_history == steps, "no edit"
    for kind in ("dwg", "dxf"):
        application = CadApplication()
        first = application.open_document(annotated_file(tmp_path, NOTES))
        first.annotations.set_current("1:100")
        first.annotations.set_all_visible(False)
        first.annotations.set_scales_linetypes(False)
        application.save_document(first.id, tmp_path / f"kept.{kind}")
        again = CadApplication().open_document(tmp_path / f"kept.{kind}").annotations
        assert again.current.name == "1:100" and again.exist, kind
        assert not again.all_visible and not again.scales_linetypes, kind


def test_a_drawing_without_annotations_has_a_scale_all_the_same() -> None:
    h = Harness()
    assert not h.document.annotations.exist
    assert h.document.annotations.current.name


# The commands


def test_cannoscale_takes_a_scale(tmp_path: Path) -> None:
    h = Harness()
    h.document.set_units(h.document.units.replace(insertion_units=6))
    h.run("CANNOSCALE", "nothing")
    assert h.messages()[-1] == "nothing is not a scale."
    assert h.runner.active is not None, "asked again"
    h.run("1:50")
    assert h.runner.active is None and h.messages()[-1] == "Annotation scale: 1:50."
    h.run("CANNOSCALE")
    assert h.prompt().text == "Enter new value for CANNOSCALE <1:50>:"
    h.run("")
    assert h.document.annotations.current.name == "1:50" and h.runner.active is None
    changed = [e for e in h.events if isinstance(e, AnnotationsChanged)]
    assert changed == [AnnotationsChanged(h.document.id)], "once, as it changed"


def test_a_scale_needs_a_unit() -> None:
    h = Harness()
    h.document.set_units(h.document.units.replace(insertion_units=0))
    assert h.document.model_unit is None
    h.run("CANNOSCALE", "CM", "1:50")
    assert h.document.scale_unit == 5, "said, and kept"
    assert h.document.annotations.current.name == "1:50"


@pytest.mark.parametrize(
    ("command", "attribute", "wrong"),
    [
        (
            "ANNOALLVISIBLE",
            "all_visible",
            "ANNOALLVISIBLE is 0 (only those with the current scale) or 1 (all of them).",
        ),
        (
            "MSLTSCALE",
            "scales_linetypes",
            "MSLTSCALE is 0 (linetypes as they are) or 1 (for the annotation scale).",
        ),
    ],
)
def test_the_others_take_0_or_1(command: str, attribute: str, wrong: str) -> None:
    h = Harness()
    h.run(command)
    assert h.prompt().text == f"Enter new value for {command} <1>:"
    h.run("2")
    assert h.messages()[-1] == wrong and h.runner.active is not None
    h.run("0")
    assert h.runner.active is None and not getattr(h.document.annotations, attribute)
    other = {"all_visible", "scales_linetypes"} - {attribute}
    assert getattr(h.document.annotations, other.pop()), "that one alone"
    h.run(command, "1")
    assert getattr(h.document.annotations, attribute)


# The status bar


def test_the_button_says_the_scale_of_the_model(qtbot: QtBot, tmp_path: Path) -> None:
    window, document = window_with_notes(qtbot, tmp_path)
    button = window.annotation_scale_button
    path = tmp_path / "saved.dxf"
    window.session.save(document, path)

    def tab() -> str:
        return window.tabs.tabText(window.tabs.currentIndex())

    assert tab() == "saved.dxf"
    assert change_annotations(window.session, document, lambda a: a.set_current("1:50"))
    assert not button.isHidden() and button.scale.text() == "1:50"
    assert tab() == "saved.dxf*", "to be saved"
    assert not change_annotations(window.session, document, lambda a: a.set_current("1:50"))
    window.runner.execute("CANNOSCALE")
    window.runner.execute("1:100")
    assert button.scale.text() == "1:100"
    tabs = window.model_spaces[document.id].layout_tabs
    assert tabs is not None
    tabs.bar.setCurrentIndex(1)
    assert document.front_layout is not None
    assert button.isHidden(), "each viewport has its own there"
    tabs.bar.setCurrentIndex(0)
    assert not button.isHidden()
    other = window.session.new_document()
    assert button.scale.text() != "1:100", "that drawing's"
    line, _ = other.add_line((0, 0), (1, 0))
    other.create_block("Door", (0, 0), [line])
    editor = window.session.open_block_editor(other, "Door")
    assert button.isHidden(), "nor for a block"
    window.session.close(editor)
    for each in list(window.session.documents):
        window.session.close(each)
    assert button.isHidden()


def test_a_drawing_that_looks_the_same_is_to_be_saved_too(qtbot: QtBot, tmp_path: Path) -> None:
    window = make_window(qtbot)
    document = window.session.new_document()
    window.session.save(document, tmp_path / "empty.dxf")
    assert not document.is_modified and not window.windowTitle().startswith("empty.dxf*")
    change_annotations(window.session, document, lambda a: a.set_all_visible(False))
    assert window.tabs.tabText(window.tabs.currentIndex()) == "empty.dxf*"
    assert window.windowTitle().startswith("empty.dxf*")
    assert dict(window.properties_panel.rows())["Unsaved changes"] == "Yes"


def test_its_list_has_the_scales_of_the_drawing(qtbot: QtBot, tmp_path: Path) -> None:
    window, document = window_with_notes(qtbot, tmp_path)
    change_annotations(window.session, document, lambda a: a.set_current("1:50"))
    found = rows(window)
    assert list(found) == [
        "scale:1:10",
        "scale:1:50",
        "scale:1:100",
        "scale:other",
        "scale:list",
        "scale:units",
        "scale:linetypes",
    ]
    assert [name for name, a in found.items() if a.isChecked()] == [
        "scale:1:50",
        "scale:linetypes",
    ]
    assert [name for name, a in found.items() if a.font().bold()] == [
        "scale:1:50",
        "scale:1:100",
    ], "those its annotations have"
    lines = said(window)
    found["scale:1:100"].trigger()
    assert document.annotations.current.name == "1:100"
    assert lines == ["Annotation scale: 1:100."]
    rows(window)["scale:linetypes"].trigger()
    assert not document.annotations.scales_linetypes
    ran: list[str] = []
    window.annotation_scale_button.run = ran.append
    for name in ("scale:other", "scale:list", "scale:units"):
        rows(window)[name].trigger()
    assert ran == ["CANNOSCALE", "SCALELISTEDIT", "UNITS"]
    window.annotation_scale_button.scale.click()
    menu = window.annotation_scale_button.menu
    assert menu is not None and menu.actions()
    menu.close()


def test_a_scale_chosen_asks_first_for_the_unit(qtbot: QtBot) -> None:
    window = make_window(qtbot)
    document = window.session.new_document()
    document.set_units(document.units.replace(insertion_units=0))
    button = window.annotation_scale_button
    was = document.annotations.current.name
    button.ask_unit = lambda _document: None
    button.choose(50.0)
    assert document.annotations.current.name == was and document.scale_unit is None
    button.ask_unit = lambda _document: 5
    button.choose(50.0)
    assert document.scale_unit == 5 and button.scale.text() == "1:50"


def test_the_switch_shows_all_or_only_those_with_the_scale(qtbot: QtBot, tmp_path: Path) -> None:
    window, document = window_with_notes(qtbot, tmp_path)
    change_annotations(window.session, document, lambda a: a.set_current("1:50"))
    view = window.model_spaces[document.id].current
    button = window.annotation_scale_button
    view.view.zoom_extents()

    def picture() -> bytes:
        return bytes(view.view.render())

    drawn: list[None] = []
    view.redrawn.connect(lambda: drawn.append(None))
    every = picture()
    assert button.all_action.isChecked()
    lines = said(window)
    button.all_button.click()
    assert not document.annotations.all_visible and not button.all_action.isChecked()
    only = picture()
    assert only != every and drawn, "drawn again without the other"
    button.all_button.click()
    assert document.annotations.all_visible and picture() == every
    assert lines == [
        "Only the annotations with the scale show.",
        "All the annotations show, dimmed those without the scale.",
    ]
    button.choose(100.0)
    assert picture() not in (every, only), "in their places at 1:100"
    button.idle = lambda: False
    button.all_button.click()
    assert document.annotations.all_visible and button.all_action.isChecked(), "a command runs"


# On a sheet


def test_a_viewport_says_when_its_annotations_are_at_another_scale(
    qtbot: QtBot, tmp_path: Path
) -> None:
    window, document = window_with_notes(qtbot, tmp_path, front=True)
    tools, switch = window.viewport_tools, window.viewport_switch
    viewport = document.layout_viewports(document.layouts[0].id)[0].id
    window.session.select(document, [viewport])
    tools.scale_to(50.0)
    assert document.annotations.of_viewport(viewport).name == "1:50"
    assert tools.annotations == "" and switch.scale.text() == "1:50"
    assert "scale:annotations" not in {a.objectName() for a in tools.scale_menu(window).actions()}
    # Zoomed, its annotations stay as they were.
    now = document.layout_viewports(document.layouts[0].id)[0]
    window.session.edit(
        document, lambda d: d.change_viewports([viewport], factor=(now.factor or 0) / 1.5)
    )
    scale = document.annotations.of_viewport(viewport)
    assert scale.name == "1:50" and not scale.matches
    assert switch.scale.text() == "1:75 · Annotations at 1:50"
    note = next(a for a in tools.scale_menu(window).actions() if a.objectName())
    assert (note.text(), note.isEnabled()) == ("Annotations at 1:50", False)
    tools.scale_to(100.0)
    assert document.annotations.of_viewport(viewport).name == "1:100"
    assert switch.scale.text() == "1:100"


def test_without_annotations_a_viewport_says_its_scale_alone(qtbot: QtBot, tmp_path: Path) -> None:
    window, document, _, viewport = on_sheet(qtbot, tmp_path, **UNLOCKED)
    window.session.select(document, [viewport])
    window.viewport_tools.scale_to(50.0)
    window.session.edit(document, lambda d: d.change_viewports([viewport], factor=15.0))
    assert not document.annotations.of_viewport(viewport).matches
    assert window.viewport_tools.annotations == ""
    assert "Annotations" not in window.viewport_switch.scale.text()


def test_it_is_in_spanish(qtbot: QtBot, tmp_path: Path) -> None:
    window, _ = window_with_notes(qtbot, tmp_path)
    try:
        set_language("es")
        assert rows(window)["scale:linetypes"].text() == "Tipos de línea a esta escala"
        assert window.annotation_scale_button.all_action.toolTip().endswith("(ANNOALLVISIBLE)")
    finally:
        set_language("en")
