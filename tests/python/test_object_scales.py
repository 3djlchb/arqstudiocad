"""The scales of annotative objects (ADR 0073 D6, delivery 5): what the core
gives of them, OBJECTSCALE and its companions, its dialog, and the Annotative
group of Properties."""

from pathlib import Path
from types import SimpleNamespace
from typing import cast

import pytest
from annotation_samples import Places, annotated_file
from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QDialogButtonBox
from pytestqt.qtbot import QtBot
from ribbon_groups import ribbon_groups
from test_layouts_window import make_window, said
from test_trim import Harness
from ui_fakes import QuietUi

from arqstudiocad.core import CadApplication, CadDocument, CadObjectScales, CadScalesChange
from arqstudiocad.events import DocumentChanged
from arqstudiocad.object_scales import (
    Has,
    ObjectScalesEdit,
    added_text,
    changed_text,
    removed_text,
)
from arqstudiocad.ui.main_window import MainWindow
from arqstudiocad.ui.object_scales_dialog import ObjectScalesDialog

#: A text at 1:50 and, elsewhere, at 1:100; and one at 1:100 only.
NOTES: dict[str, Places] = {
    "both": {50: (0.0, 1.0), 100: (0.0, 3.0)},
    "one": {100: (5.0, 1.0)},
}


def ids_of(document: CadDocument) -> dict[str, int]:
    """The texts of the drawing, by what they say."""
    texts = ((e.text, e.id) for e in document.get_entities())
    return {text.content: each for text, each in texts if text is not None}


def scales_of(document: CadDocument, *ids: int) -> dict[str, int]:
    """How many of ``ids`` have each scale, of those some has."""
    held = document.annotations.of_objects(ids)
    return {name: objects for name, _reduction, objects in held.scales if objects}


class Notes(Harness):
    """The commands on a drawing with NOTES, at 1:50."""

    def __init__(self, folder: Path, ui: QuietUi | None = None) -> None:
        super().__init__()
        self.runner.context.ui = ui
        self.document = self.session.open_document(annotated_file(folder, NOTES))
        self.document.annotations.set_current("1:50")
        self.both, self.one = (ids_of(self.document)[name] for name in NOTES)

    def select(self, *ids: int) -> None:
        self.session.select(self.document, ids)


# What the core gives


def test_what_they_have_together(tmp_path: Path) -> None:
    h = Notes(tmp_path)
    held = h.document.annotations.of_objects([h.both, h.one])
    assert held.annotative == [h.both, h.one] and held.switchable == 2
    assert scales_of(h.document, h.both, h.one) == {"1:50": 1, "1:100": 2}
    assert sorted(held.sets) == [[50, 100], [100]]
    assert held.current is not None and held.current.name == "1:50" and held.with_current == 1
    assert held.paper_heights == pytest.approx([2.5])
    # The one that lacks the scale is seen as at the nearest it has.
    assert sorted(held.heights) == pytest.approx([0.125, 0.25])
    assert held == h.document.annotations.of_objects([h.both, h.one])
    assert held != h.document.annotations.of_objects([h.both])


@pytest.mark.parametrize("kind", ["dwg", "dxf"])
def test_scales_given_are_kept_in_the_file(tmp_path: Path, kind: str) -> None:
    h = Notes(tmp_path)
    plain, _ = h.document.add_text("new", (9.0, 9.0), 0.5, 0.0)
    h.document.annotations.set_annotative([plain], True)
    h.document.annotations.change_scales([h.both, h.one, plain], [10.0], [100.0])
    path = tmp_path / f"given.{kind}"
    h.session.app.save_document(h.document.id, path)
    again = CadApplication().open_document(path)
    ids = ids_of(again)
    assert scales_of(again, ids["both"]) == {"1:10": 1, "1:50": 1}
    assert scales_of(again, ids["one"]) == {"1:10": 1}
    assert scales_of(again, ids["new"]) == {"1:10": 1, "1:50": 1}
    held = again.annotations.of_objects([ids["new"]])
    assert held.paper_heights == pytest.approx([10.0]) and held.heights == pytest.approx([0.5])


# The commands


def test_the_current_scale_is_given_and_taken(tmp_path: Path) -> None:
    h = Notes(tmp_path)
    steps = len(h.document.undo_history)
    h.select(h.both, h.one)
    h.run("AIOBJECTSCALEADD")
    assert h.messages()[-1] == "Scale 1:50 added to 1."
    changed = [e.changes for e in h.events if isinstance(e, DocumentChanged)][-1]
    assert changed.modified == (h.one,), "the views are told"
    assert scales_of(h.document, h.one) == {"1:50": 1, "1:100": 1}
    assert h.session.selection(h.document) == (h.both, h.one), "still selected"
    h.run("AIOBJECTSCALEADD")
    assert h.messages()[-1] == "They had the scale 1:50 already."
    assert len(h.document.undo_history) == steps + 1, "one step, and none for nothing"
    h.run("AIOBJECTSCALEREMOVE")
    assert h.messages()[-1] == "Scale 1:50 removed from 2."
    assert scales_of(h.document, h.both, h.one) == {"1:100": 2}
    h.run("AIOBJECTSCALEREMOVE")
    assert h.messages()[-1] == "They did not have the scale 1:50."
    h.document.annotations.set_current("1:100")
    h.run("AIOBJECTSCALEREMOVE")
    assert h.messages()[-1] == "Kept by 2: it is their only scale."
    assert len(h.document.undo_history) == steps + 2
    h.run("UNDO")
    assert scales_of(h.document, h.both, h.one) == {"1:50": 2, "1:100": 2}


def test_objects_are_asked_for(tmp_path: Path) -> None:
    h = Notes(tmp_path)
    h.run("AIOBJECTSCALEADD")
    assert h.runner.active is not None and scales_of(h.document, h.one) == {"1:100": 1}
    h.run("ALL", "")
    assert h.messages()[-1] == "Scale 1:50 added to 1." and h.runner.active is None
    assert h.session.selection(h.document) == ()


def test_those_on_locked_layers_are_left(tmp_path: Path) -> None:
    h = Notes(tmp_path)
    shut, _ = h.document.create_layer("SHUT")
    h.document.set_entity_layer([h.one], shut)
    h.document.set_layer_locked(shut, True)
    h.select(h.both, h.one)
    h.document.annotations.set_current("1:10")
    h.run("AIOBJECTSCALEADD")
    assert "locked" in h.messages()[-2] and h.messages()[-1] == "Scale 1:10 added to 1."
    assert scales_of(h.document, h.one) == {"1:100": 1}


def test_what_has_no_scales_is_said(tmp_path: Path) -> None:
    h = Notes(tmp_path)
    line = h.line((0.0, 0.0), (1.0, 0.0))
    steps = h.document.undo_history
    for command in ("AIOBJECTSCALEADD", "AIOBJECTSCALEREMOVE", "OBJECTSCALE"):
        h.select(line)
        h.run(command)
        assert h.messages()[-1] == "They are not annotative: make them so in Properties."
        assert h.runner.active is None
    assert h.document.undo_history == steps


def test_on_the_paper_there_is_no_current_scale(tmp_path: Path) -> None:
    h = Notes(tmp_path)
    h.document.bring_to_front(h.document.layouts[0].id)
    h.run("AIOBJECTSCALEADD")
    assert h.runner.active is None
    assert h.messages()[-1].startswith("On the paper there is no current scale")


def test_in_the_block_editor_there_are_none(tmp_path: Path) -> None:
    h = Notes(tmp_path)
    h.document.create_block("NOTED", (0.0, 0.0), [h.one])
    editor = h.session.open_block_editor(h.document, "NOTED")
    h.document = editor
    for command in ("AIOBJECTSCALEADD", "OBJECTSCALE"):
        h.run(command)
        assert h.messages()[-1] == "Scales are not given in the block editor."
        assert h.runner.active is None


def test_what_could_not_be_done_is_said_too() -> None:
    def change(**counts: int) -> CadScalesChange:
        given = {"added": 0, "removed": 0, "last": 0, "unable": 0, "locked": 0, **counts}
        return cast("CadScalesChange", SimpleNamespace(**given))

    unable = "Not given to 2: leaders, tolerances and some dimensions do not take scales yet."
    assert added_text(change(unable=2), "1:50") == unable
    assert added_text(change(added=3, unable=2), "1:50") == f"Scale 1:50 added to 3. {unable}"
    locked = "Scale 1:50 added to 3. {} on a locked layer."
    assert added_text(change(added=3, locked=1), "1:50") == locked.format("1 was")
    assert added_text(change(added=3, locked=2), "1:50") == locked.format("2 were")
    assert changed_text(change(unable=2), 5).endswith(f": 5. {unable}")
    last = "Kept by 1: it is their only scale."
    assert removed_text(change(removed=2, last=1), "1:50") == f"Scale 1:50 removed from 2. {last}"


def test_the_prompts_add_and_delete(tmp_path: Path) -> None:
    h = Notes(tmp_path)
    steps = len(h.document.undo_history)
    h.select(h.both, h.one)
    h.run("-OBJECTSCALE", "?")
    assert h.messages()[-2:] == [f"  {'1:50':<16}with it: 1", f"  {'1:100':<16}all"]
    h.run("D", "1:50", "D", "1:100")
    h.run("E")
    assert h.messages()[-1] == "At least one scale is needed." and h.runner.active is not None
    h.run("A", "1:35")
    assert h.messages()[-1] == "There is no scale 1:35."
    h.run("A", "1:10", "E")
    assert h.runner.active is None
    assert h.messages()[-1] == "Scales changed; annotative objects: 2."
    assert scales_of(h.document, h.both, h.one) == {"1:10": 2}
    assert h.document.undo_history[steps:] == ["OBJECTSCALE"]
    h.run("-OBJECTSCALE", "D", "1:10", "A", "1:50")
    h.runner.cancel()
    assert scales_of(h.document, h.both, h.one) == {"1:10": 2}, "cancelled, nothing changes"


def test_the_dialog_s_answer_is_one_step(tmp_path: Path) -> None:
    def answer(held: CadObjectScales) -> ObjectScalesEdit:
        edited = ObjectScalesEdit(held)
        names = [name for name, _reduction, _objects in held.scales]
        edited.toggle(names.index("1:10"))
        edited.toggle(names.index("1:100"))
        edited.toggle(names.index("1:50"))
        return edited

    ui = QuietUi()
    h = Notes(tmp_path, ui)
    steps = len(h.document.undo_history)
    h.select(h.both, h.one)
    h.run("OBJECTSCALE")
    ui.object_scales_answer = ObjectScalesEdit
    said = len(h.messages())
    h.run("OBJECTSCALE")
    assert len(h.document.undo_history) == steps, "cancelled or untouched, nothing is written"
    assert len(h.messages()) == said, "nor said"
    ui.object_scales_answer = answer
    h.run("OBJECTSCALE")
    assert ui.asked == ["object scales"] * 3
    assert scales_of(h.document, h.both, h.one) == {"1:10": 2, "1:50": 2}
    assert h.document.undo_history[steps:] == ["OBJECTSCALE"]


# While they are edited


def test_some_stay_some_until_touched(tmp_path: Path) -> None:
    h = Notes(tmp_path)
    edited = ObjectScalesEdit(h.document.annotations.of_objects([h.both, h.one]))
    at = {name: n for n, (name, _reduction, _objects) in enumerate(edited.held.scales)}
    assert edited.now[at["1:50"]] is Has.SOME and edited.now[at["1:100"]] is Has.ALL
    assert not edited.add and not edited.remove and edited.complete
    edited.toggle(at["1:100"])
    assert not edited.complete, "one would be left without any"
    edited.toggle(at["1:50"])
    assert edited.complete and (edited.add, edited.remove) == ([50], [100])
    edited.toggle(at["1:50"])
    assert not edited.complete and (edited.add, edited.remove) == ([], [50, 100])


def test_the_dialog_shows_and_changes_them(qtbot: QtBot, tmp_path: Path) -> None:
    h = Notes(tmp_path)
    dialog = ObjectScalesDialog(h.document, h.document.annotations.of_objects([h.both, h.one]))
    qtbot.addWidget(dialog)
    rows = [dialog.list.topLevelItem(n) for n in range(dialog.list.topLevelItemCount())]
    by_name = {item.text(0): item for item in rows if item is not None}
    ok = dialog.buttons.button(QDialogButtonBox.StandardButton.Ok)
    assert dialog.which.text() == "2 annotations selected"
    assert list(by_name) == ["1:10", "1:50", "1:100"]
    assert [item.checkState(0) for item in by_name.values()] == [
        Qt.CheckState.Unchecked,
        Qt.CheckState.PartiallyChecked,
        Qt.CheckState.Checked,
    ]
    assert [item.text(1) for item in by_name.values()] == ["1000 = 10", "with it: 1", "1000 = 100"]
    dialog.list.itemClicked.emit(by_name["1:100"], 1)
    assert not ok.isEnabled() and dialog.said.text() == "At least one scale is needed."
    dialog.list.setCurrentItem(by_name["1:10"])
    space = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Space, Qt.KeyboardModifier.NoModifier, " ")
    dialog.list.keyPressEvent(space)
    assert ok.isEnabled() and dialog.said.text().startswith("Checked: all have it.")
    assert (dialog.edited.add, dialog.edited.remove) == ([10], [100])
    alone = ObjectScalesDialog(h.document, h.document.annotations.of_objects([h.one]))
    qtbot.addWidget(alone)
    assert alone.which.text() == "“one”, 2.5 high on the paper"


# Properties


def panel_of(
    qtbot: QtBot, folder: Path, *names: str
) -> tuple[MainWindow, CadDocument, dict[str, int]]:
    """A window at 1:50, with the texts called so selected."""
    window = make_window(qtbot)
    document = window.session.open_document(annotated_file(folder, NOTES))
    document.annotations.set_current("1:50")
    ids = ids_of(document)
    window.session.select(document, [ids[name] for name in names])
    return window, document, ids


def group(window: MainWindow, title: str = "Annotative") -> dict[str, str]:
    return dict(dict(window.properties_panel.grid.sections()).get(title, []))


def choose(window: MainWindow, document: CadDocument, ids: list[int]) -> None:
    """Leaves only ``ids`` selected."""
    window.session.clear_selection(document)
    window.session.select(document, ids)


def test_properties_say_what_they_are(qtbot: QtBot, tmp_path: Path) -> None:
    window, document, ids = panel_of(qtbot, tmp_path, "both")
    assert group(window) == {
        "Annotative": "Yes",
        "Height on paper": "2.5 mm",
        "Height in the model": document.units.length_text(0.125),
        "Scales": "1:50, 1:100",
        "Current scale": "1:50",
    }
    assert "Height" not in group(window, "Text"), "said once"
    choose(window, document, [ids["one"]])
    assert group(window)["Current scale"] == "1:50 (it lacks it)"
    choose(window, document, [ids["both"], ids["one"]])
    both = group(window)
    assert both["Scales"] == both["Height in the model"] == "*Varies*"
    assert both["Current scale"] == "1:50 (without it: 1)"
    plain, _ = document.add_text("new", (9.0, 9.0), 0.5, 0.0)
    choose(window, document, [ids["one"], plain])
    assert group(window) == {"Annotative": "*Varies*"} and "Height" in group(window, "Text")
    line, _ = document.add_line((0.0, 0.0), (1.0, 0.0))
    choose(window, document, [line])
    assert group(window) == {}, "a line has no scales"


def test_properties_change_the_heights(qtbot: QtBot, tmp_path: Path) -> None:
    window, document, ids = panel_of(qtbot, tmp_path, "both")
    panel, both = window.properties_panel, ids["both"]
    steps = len(document.undo_history)
    panel._edit_property("annotative.paper", "5 mm")
    held = document.annotations.of_objects([both])
    assert held.paper_heights == pytest.approx([5.0]) and held.heights == pytest.approx([0.25])
    assert group(window)["Height on paper"] == "5 mm"
    panel._edit_property("annotative.model", "0.1")
    assert document.annotations.of_objects([both]).paper_heights == pytest.approx([2.0])
    assert document.undo_history[steps:] == ["PROPERTIES"] * 2
    panel._edit_property("annotative.paper", "tall")
    assert document.annotations.of_objects([both]).paper_heights == pytest.approx([2.0])
    assert len(document.undo_history) == steps + 2
    # With one that is not annotative, each takes the height its own way.
    document.annotations.set_current("1:100")
    plain, _ = document.add_text("new", (9.0, 9.0), 0.5, 0.0)
    window.session.select(document, [both, plain])
    steps = len(document.undo_history)
    panel._edit_property("text.height", "0.2")
    text = document.get_entity(plain).text
    assert text is not None and text.height == pytest.approx(0.2)
    assert document.annotations.of_objects([both]).heights == pytest.approx([0.2])
    assert len(document.undo_history) == steps + 1


def test_a_text_is_made_annotative_and_plain(qtbot: QtBot, tmp_path: Path) -> None:
    window, document, _ids = panel_of(qtbot, tmp_path)
    plain, _ = document.add_text("new", (9.0, 9.0), 0.5, 0.0)
    window.session.select(document, [plain])
    assert group(window) == {"Annotative": "No"}
    window.properties_panel._edit_property("annotative.is", True)
    shown = group(window)
    assert shown["Annotative"] == "Yes" and shown["Scales"] == "1:50"
    assert shown["Height on paper"] == "10 mm", "it looks as it did"
    window.properties_panel._edit_property("annotative.is", False)
    assert group(window) == {"Annotative": "No"}
    text = document.get_entity(plain).text
    assert text is not None and text.height == pytest.approx(0.5)


def test_in_the_block_editor_the_group_is_not_there(qtbot: QtBot, tmp_path: Path) -> None:
    window, document, ids = panel_of(qtbot, tmp_path)
    document.create_block("NOTED", (0.0, 0.0), [ids["one"]])
    editor = window.session.open_block_editor(document, "NOTED")
    window.session.select(editor, [e.id for e in editor.get_entities()])
    assert group(window) == {} and "Height" in group(window, "Text")


def test_a_scale_needs_the_unit(qtbot: QtBot) -> None:
    window = make_window(qtbot)
    ui = cast("QuietUi", window.runner.context.ui)
    document = window.session.new_document()
    document.set_units(document.units.replace(insertion_units=0))
    text, _ = document.add_text("new", (0.0, 0.0), 25.0, 0.0)
    window.session.select(document, [text])
    steps = len(document.undo_history)
    ui.scale_unit_answer = None
    window.properties_panel._edit_property("annotative.is", True)
    assert group(window) == {"Annotative": "No"} and len(document.undo_history) == steps
    ui.scale_unit_answer = 5
    window.properties_panel._edit_property("annotative.is", True)
    assert group(window)["Annotative"] == "Yes" and document.scale_unit == 5
    assert document.undo_history[steps:] == ["PROPERTIES"], "said and made in one step"


def test_its_scales_open_the_dialog(qtbot: QtBot, tmp_path: Path) -> None:
    window, _document, _ids = panel_of(qtbot, tmp_path, "both")
    ui = cast("QuietUi", window.runner.context.ui)
    window.properties_panel._edit_property("annotative.scales", "")
    assert ui.asked[-1] == "object scales"


# Its place in the interface


def test_the_ribbon_and_the_menu_have_them(qtbot: QtBot) -> None:
    window = make_window(qtbot)
    window.session.new_document()
    names = ("AIOBJECTSCALEADD", "AIOBJECTSCALEREMOVE", "OBJECTSCALE", "ANNORESET")
    groups = {g.group.name: g.group for g in ribbon_groups(window)}
    scaling = groups["annotation_scaling"]
    assert scaling.commands == (*names[:3], "SCALELISTEDIT", "ANNORESET")
    assert scaling.large == set(names[:2])
    actions = [window.command_actions[name] for name in names]
    assert window._object_scale_menu.actions() == actions
    assert all(not action.icon().isNull() for action in actions)
    lines = said(window)
    window.command_actions["AIOBJECTSCALEREMOVE"].trigger()
    assert window.runner.active is not None and not lines, "asks for the objects"
    window.runner.cancel()
