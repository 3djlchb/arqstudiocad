"""Lists of values that depend on another (ADR 0060 D6): what each field may
have, their draft, and the interface's fields, which show what goes under the
value above."""

import itertools

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QLabel
from pytestqt.qtbot import QtBot
from test_block_data_editors import rows_of
from test_blocks import Harness
from test_value_lists import cell, combo, dialog_of, ok, palette_rows, pick, shown, values

from arqstudiocad.core import (
    CadApplication,
    CadBlockData,
    CadDocument,
    CadError,
    CadListValue,
    CadValueList,
)
from arqstudiocad.i18n import set_language
from arqstudiocad.list_drafts import DraftList, ListsDraft
from arqstudiocad.ui.app_style import Dropdown
from arqstudiocad.ui.block_data_dialog import give_text, text_of
from arqstudiocad.ui.custom_lists_page import BELONGS, PARENT, ReplaceValueDialog
from arqstudiocad.ui.predefined_lists import predefined_lists
from arqstudiocad.value_lists import FIELDS, data_problem, lists_by_field, settled, write_data

PARTS = {
    "MESA": ("Muebles", "Mesas"),
    "SILLA": ("Muebles", "Sillas"),
    "PUERTA": ("Carpintería", "Puertas"),
    "SUELTO": ("Muebles", ""),
}


def categories(*fields: str) -> CadValueList:
    return CadValueList("Categorías", values("Muebles", "Carpintería"), fields or ["category"])


def parts(others: bool = False, required: bool = False) -> CadValueList:
    """The subcategories: four under a category, one under any."""
    under = [
        ("Mesas", "Muebles"),
        ("Sillas", "Muebles"),
        ("Puertas", "Carpintería"),
        ("Especial", "Muebles"),
        ("Especial", "Carpintería"),
        ("Otros", ""),
    ]
    return CadValueList(
        "Partes",
        [CadListValue(text, parent=parent) for text, parent in under],
        ["subcategory"],
        others,
        required=required,
        parent="Categorías",
    )


@pytest.fixture
def document() -> CadDocument:
    made = CadApplication().create_document("Plano")
    for at, (name, (category, part)) in enumerate(PARTS.items()):
        line, _ = made.add_line((at, 0), (at, 1))
        made.create_block(name, (at, 0), [line])
        made.set_block_data(name, CadBlockData(category=category, subcategory=part))
    made.set_value_lists([categories(), parts()])
    return made


def held(document: CadDocument, name: str) -> tuple[str, str]:
    data = document.block_data(name) or CadBlockData()
    return data.category, data.subcategory


# What a field may have


@pytest.mark.parametrize("child", FIELDS)
def test_the_interface_says_what_the_core_does(child: str) -> None:
    """Whichever fields use the list above, with a value under one of them
    alone: both take it or neither does."""
    seen = set()
    others = [name for name in FIELDS if name != child]
    for above in itertools.chain.from_iterable(
        itertools.combinations(others, count) for count in (1, 2)
    ):
        document = CadApplication().create_document("")
        line, _ = document.add_line((0, 0), (1, 1))
        document.create_block("B", (0, 0), [line])
        letters = CadValueList("Letras", values("A", "B"), list(above))
        numbers = CadValueList("N", [CadListValue("1", parent="A")], [child], parent="Letras")
        document.set_value_lists([letters, numbers])
        lists = lists_by_field(document)
        for texts in itertools.product(("A", "B", ""), repeat=len(above)):
            data = CadBlockData(**dict(zip(above, texts, strict=True)), **{child: "1"})
            try:
                document.set_block_data("B", data)
                refused = False
                document.undo()
            except CadError:
                refused = True
            assert bool(data_problem(lists, data, CadBlockData())) == refused, data
            seen.add(refused)
    assert seen == {True, False}


def test_a_value_of_another_is_a_problem_unless_it_was_there(document: CadDocument) -> None:
    lists, nothing = lists_by_field(document), CadBlockData()

    def problem(category: str, part: str, had: CadBlockData = nothing) -> str:
        return data_problem(lists, CadBlockData(category=category, subcategory=part), had)

    assert problem("muebles", "mesas") == "" == problem("Carpintería", "Especial")
    assert problem("", "Otros") == "", "one that goes with any"
    assert problem("Carpintería", "Mesas") == "Mesas does not belong to Carpintería."
    assert problem("", "Mesas") == "Mesas needs its Category."
    assert problem("Muebles", "Nada") == "Nada is not in the list Partes."
    had = CadBlockData(category="Carpintería", subcategory="Mesas")
    assert problem("Carpintería", "Mesas", had) == "", "it stays"
    assert problem("", "Mesas", had) == "Mesas needs its Category."


def test_what_no_longer_belongs_is_emptied_with_what_is_under_it() -> None:
    brands = CadValueList("M", [CadListValue("K", parent="Mesas")], ["model"], parent="Partes")
    lists = {"category": categories(), "subcategory": parts(), "model": brands}
    had = CadBlockData(category="Muebles", subcategory="Mesas", model="K", code="P1")
    now = CadBlockData(category="Carpintería", subcategory="Mesas", model="K", code="P1")
    assert settled(lists, now, had) == CadBlockData(category="Carpintería", code="P1")
    common = CadBlockData(category="Muebles", subcategory="Especial")
    changed = CadBlockData(category="Carpintería", subcategory="Especial")
    assert settled(lists, changed, common) == changed, "it is there too"
    typed = CadBlockData(category="Carpintería", subcategory="Sillas", model="K")
    assert settled(lists, typed, had).subcategory == "Sillas", "what is given is not dropped"


def test_new_values_go_under_the_one_above(document: CadDocument) -> None:
    open_categories = CadValueList("Categorías", categories().values, ["category"], others=True)
    document.set_value_lists([open_categories, parts(others=True)])
    asked: list[object] = []

    def ask(added: object) -> bool:
        asked.append(added)
        return True

    write_data(document, "MESA", CadBlockData(category="muebles", subcategory="Bancos"), ask)
    write_data(document, "MESA", CadBlockData(category="Luces", subcategory="Bancos"), ask)
    assert asked == [
        [("Bancos", "Partes")],
        [("Luces", "Categorías")],
    ], "the subcategory it had is emptied, not added"
    write_data(document, "MESA", CadBlockData(category="Muros", subcategory="Mesas"), ask)
    assert asked[-1] == [("Muros", "Categorías"), ("Mesas", "Partes")]
    made = {(v.text, v.parent) for v in lists_by_field(document)["subcategory"].values}
    assert {("Bancos", "Muebles"), ("Mesas", "Muebles"), ("Mesas", "Muros")} <= made


# The draft


def drafts(document: CadDocument) -> tuple[ListsDraft, DraftList, DraftList]:
    draft = ListsDraft(document)
    above, below = draft.drafts
    assert below.parent is above
    return draft, above, below


def texts(draft: DraftList) -> list[tuple[str, str]]:
    return [(value.text, value.parent) for value in draft.values]


def test_a_category_renamed_takes_its_subcategories(document: CadDocument) -> None:
    draft, above, below = drafts(document)
    draft.edit_value(above, 0, text="Mobiliario")
    assert texts(below)[:2] == [("Mesas", "Mobiliario"), ("Sillas", "Mobiliario")]
    assert draft.uses(below, below.values[0]) == 1
    document.set_value_lists(draft.lists(), draft.changes())
    assert held(document, "MESA") == ("Mobiliario", "Mesas")


def test_a_category_replaced_gives_its_subcategories(document: CadDocument) -> None:
    draft, above, below = drafts(document)
    assert draft.dependents(above, 0) == 3
    draft.remove_value(above, 0, "Carpintería")
    assert texts(below) == [
        ("Mesas", "Carpintería"),
        ("Sillas", "Carpintería"),
        ("Puertas", "Carpintería"),
        ("Especial", "Carpintería"),
        ("Otros", ""),
    ], "Especial once"
    document.set_value_lists(draft.lists(), draft.changes())
    assert held(document, "MESA") == ("Carpintería", "Mesas"), "it keeps its own"


def test_a_category_removed_for_none_takes_what_belongs_to_it(document: CadDocument) -> None:
    draft, above, below = drafts(document)
    draft.remove_value(above, 0)
    assert texts(below) == [("Puertas", "Carpintería"), ("Especial", "Carpintería"), ("Otros", "")]
    document.set_value_lists(draft.lists(), draft.changes())
    assert [held(document, name) for name in PARTS] == [
        ("", ""),
        ("", ""),
        ("Carpintería", "Puertas"),
        ("", ""),
    ]


def test_a_required_subcategory_is_not_left_without_its_category(document: CadDocument) -> None:
    document.set_block_data("SUELTO", CadBlockData(category="Muebles", subcategory="Otros"))
    document.set_value_lists([categories(), parts(required=True)])
    draft, above, below = drafts(document)
    assert not draft.may_empty(above, 0) and draft.may_empty(below, 3), "nothing has it"
    assert draft.replacements(below, 0) == ["Sillas", "Especial", "Otros"]


def test_a_list_made_to_depend_takes_its_places_from_the_blocks(document: CadDocument) -> None:
    free = CadValueList("Partes", values("Mesas", "Puertas", "Nada"), ["subcategory"])
    document.set_value_lists([categories(), free])
    draft = ListsDraft(document)
    above, below = draft.drafts
    assert draft.may_depend_on(below) == [above]
    draft.depend(below, above)
    assert texts(below) == [("Mesas", "Muebles"), ("Puertas", "Carpintería"), ("Nada", "")]
    assert draft.may_depend_on(above) == [], "not one that depends on it"
    draft.add_outside(below)
    assert texts(below)[-1] == ("Sillas", "Muebles")
    assert draft.duplicate(below).parent is above
    draft.edit_value(below, 2, parent="Muebles")
    assert texts(below)[2] == ("Nada", "Muebles")
    assert draft.value_problem(below, "nada", parent="Carpintería") == ""
    assert draft.value_problem(below, "Mesas", 1) == "", "under another"
    assert "already" in draft.value_problem(below, "nada"), "one for any is there twice"
    assert "already" in draft.value_problem(below, "nada", 0)
    document.set_value_lists(draft.lists(), draft.changes())
    assert document.value_lists[-1].parent == "Categorías"
    # On none again, each stays once; so it does when the other goes.
    draft.edit_value(below, 1, parent="")
    draft.depend(below, None)
    assert {parent for _text, parent in texts(below)} == {""}


def test_without_the_list_above_each_value_stays_once(document: CadDocument) -> None:
    draft, above, below = drafts(document)
    draft.delete(above)
    assert below.parent is None
    assert [text for text, _ in texts(below)] == ["Mesas", "Sillas", "Puertas", "Especial", "Otros"]
    document.set_value_lists(draft.lists(), draft.changes())
    assert document.value_lists[0].parent == ""


def brands() -> CadValueList:
    """The models: one under a table, one under any Especial, one common."""
    under = [("K", "Mesas"), ("E", "Especial"), ("Z", "")]
    texts = [CadListValue(text, parent=parent) for text, parent in under]
    return CadValueList("Zócalos", texts, ["model"], parent="Partes")


@pytest.fixture
def deep(document: CadDocument) -> CadDocument:
    """The drawing with a third list, under the parts."""
    document.set_block_data(
        "MESA", CadBlockData(category="Muebles", subcategory="Mesas", model="K")
    )
    document.set_block_data(
        "SILLA", CadBlockData(category="Muebles", subcategory="Otros", model="Z")
    )
    document.set_value_lists([categories(), parts(), brands()])
    return document


def test_a_value_under_two_keeps_its_own_while_one_is_left(deep: CadDocument) -> None:
    draft = ListsDraft(deep)
    _above, below, last = draft.drafts
    assert draft.dependents(below, 0) == 1 and draft.dependents(below, 3) == 0
    draft.edit_value(below, 3, text="Especiales")
    assert texts(last) == [("K", "Mesas"), ("E", "Especial"), ("E", "Especiales"), ("Z", "")]
    draft.edit_value(below, 3, text="Especial")
    draft.remove_value(below, 3)
    assert ("E", "Especial") in texts(last), "the other category's is still there"
    draft.remove_value(below, 3)
    assert ("E", "Especial") not in texts(last)


def test_emptying_goes_down_but_leaves_the_common(deep: CadDocument) -> None:
    draft = ListsDraft(deep)
    above, below, _last = draft.drafts
    assert draft.uses(below, below.values[5]) == 1, "Otros, under any"
    draft.remove_value(above, 0)
    deep.set_value_lists(draft.lists(), draft.changes())
    assert held(deep, "MESA") == ("", "") and held(deep, "SILLA") == ("", "Otros")
    models = [(deep.block_data(name) or CadBlockData()).model for name in ("MESA", "SILLA")]
    assert models == ["", "Z"]


def test_a_value_is_of_the_blocks_that_have_it_in_its_place(document: CadDocument) -> None:
    document.set_block_data("PUERTA", CadBlockData(category="Carpintería", subcategory="Especial"))
    draft, _above, below = drafts(document)
    assert [draft.uses(below, below.values[row]) for row in (3, 4)] == [0, 1]
    draft.edit_value(below, 3, text="A medida")
    assert draft.changes() == []


def test_a_value_does_not_go_where_it_is_already(document: CadDocument) -> None:
    draft, _above, below = drafts(document)
    draft.edit_value(below, 3, parent="Carpintería")
    assert below.values[3].parent == "Muebles"


def test_a_value_without_a_place_in_a_block_goes_with_any(document: CadDocument) -> None:
    document.set_block_data("SUELTO", CadBlockData(subcategory="Otros"))
    document.set_block_data("MESA", CadBlockData(category="Muebles", subcategory="Otros"))
    free = CadValueList("Partes", values("Otros"), ["subcategory"])
    document.set_value_lists([categories(), free])
    draft = ListsDraft(document)
    draft.depend(draft.drafts[1], draft.drafts[0])
    assert texts(draft.drafts[1]) == [("Otros", "")]


def test_a_list_above_may_be_used_by_a_field_below() -> None:
    """The order of the fields is not that of the lists."""
    lists = {
        "category": CadValueList("C", [CadListValue("c", parent="t")], ["category"], parent="T"),
        "type": CadValueList("T", [CadListValue("t", parent="m")], ["type"], parent="M"),
        "model": CadValueList("M", values("m", "n"), ["model"]),
    }
    had = CadBlockData(category="c", type="t", model="m")
    now = CadBlockData(category="c", type="t", model="n")
    assert settled(lists, now, had) == CadBlockData(model="n")


def test_what_is_written_loses_what_no_longer_belongs(document: CadDocument) -> None:
    write_data(document, "MESA", CadBlockData(category="Carpintería", subcategory="Mesas"))
    assert held(document, "MESA") == ("Carpintería", "")


# The fields


def test_a_change_goes_down_every_dropdown(qtbot: QtBot, deep: CadDocument) -> None:
    dialog = dialog_of(qtbot, deep, "MESA")
    above, last = combo(dialog, "category"), combo(dialog, "model")
    assert rows_of(last) == ["(none)", "K", "Z"]
    above.setCurrentIndex(above.findText("Carpintería"))
    above.activated.emit(above.currentIndex())
    assert rows_of(last) == ["(none)", "Z"] and text_of(last) == ""


def test_a_dropdown_shows_what_goes_under_the_one_above(
    qtbot: QtBot, document: CadDocument
) -> None:
    dialog = dialog_of(qtbot, document, "MESA")
    above, below = combo(dialog, "category"), combo(dialog, "subcategory")
    assert rows_of(below) == ["(none)", "Mesas", "Sillas", "Especial", "Otros"]

    def choose(box: Dropdown, text: str) -> None:
        box.setCurrentIndex(box.findText(text))
        box.activated.emit(box.currentIndex())

    choose(above, "Carpintería")
    assert rows_of(below) == ["(none)", "Puertas", "Especial", "Otros"]
    assert text_of(below) == "" and ok(dialog), "Mesas does not go there"
    choose(below, "Especial")
    choose(above, "Muebles")
    assert text_of(below) == "Especial", "it goes there too"
    choose(above, "(none)")
    assert rows_of(below) == ["(none)", "Otros"]
    choose(above, "Carpintería")
    choose(below, "Puertas")
    data = dialog.data()
    assert data is not None and (data.category, data.subcategory) == ("Carpintería", "Puertas")


def test_an_open_list_above_is_followed_once_typed(qtbot: QtBot, document: CadDocument) -> None:
    several = CadValueList("Categorías", categories().values, ["category"], others=True)
    document.set_value_lists([several, parts()])
    dialog = dialog_of(qtbot, document, "MESA")
    line = combo(dialog, "category").lineEdit()
    assert line is not None
    give_text(dialog.fields.editors["category"], "carpintería")
    line.editingFinished.emit()
    assert rows_of(combo(dialog, "subcategory")) == ["(none)", "Puertas", "Especial", "Otros"]
    give_text(dialog.fields.editors["category"], "Luces")
    line.editingFinished.emit()
    assert rows_of(combo(dialog, "subcategory")) == ["(none)", "Otros"], "one it lacks"


def test_the_palette_shows_what_goes_under_the_one_above(document: CadDocument) -> None:
    row = palette_rows(document, "PUERTA")["block_data.subcategory"]
    assert [each.label for each in row.choices] == ["(none)", "Puertas", "Especial", "Otros"]
    assert row.choice_value == "Puertas"
    loose = CadValueList("Partes", [], ["subcategory"], others=True)
    document.set_value_lists([categories(), loose])
    document.set_block_data("MESA", CadBlockData(category="Carpintería", subcategory="Mesas"))
    document.set_value_lists([categories(), parts()])
    row = palette_rows(document, "MESA")["block_data.subcategory"]
    assert row.choices[-1].label == "Mesas (not in the list)", "not in this place"


def test_the_command_line_asks_under_what_was_given() -> None:
    h = Harness()
    line, _ = h.document.add_line((0, 0), (1, 1))
    placed, _ = h.document.create_block("MESA", (0, 0), [line])
    h.document.set_block_data("MESA", CadBlockData(category="Muebles", subcategory="Mesas"))
    h.document.set_value_lists([categories(), parts()])
    h.session.select(h.document, [placed])
    h.run("-BLOCKDATA", "", "Carpintería", "Mesas", "puertas", "", "", "", "", "", "")
    said = h.messages()
    assert "Puertas, Especial, Otros" in said
    assert held(h.document, "MESA") == ("Carpintería", "Puertas")
    # Enter: what it had goes only where it belongs.
    h.run("-BLOCKDATA", "", "Muebles", "", "", "", "", "", "", "")
    assert held(h.document, "MESA") == ("Muebles", "")


# The page


def test_the_page_chooses_what_a_list_and_its_values_belong_to(
    qtbot: QtBot, document: CadDocument
) -> None:
    free = CadValueList("Partes", values("Mesas", "Puertas", "Nada"), ["subcategory"])
    document.set_value_lists([categories(), free])
    page = shown(qtbot, document, "subcategory")
    assert page.values.isColumnHidden(PARENT)
    assert rows_of(page.parent_list) == ["(none)", "Categorías"]
    page.parent_list.setCurrentIndex(1)
    page.parent_list.activated.emit(1)
    assert not page.values.isColumnHidden(PARENT) and page.parent_list.currentIndex() == 1
    assert [cell(page, row, PARENT).text() for row in range(3)] == [
        "Muebles",
        "Carpintería",
        "(any)",
    ]
    assert "Muebles → Sillas (1)" in page.outside_note.text()
    page.values.setCurrentCell(2, PARENT)
    page.values.editItem(cell(page, 2, PARENT))
    editor = page.values.findChild(Dropdown)
    assert editor is not None and rows_of(editor) == ["(any)", "Muebles", "Carpintería"]
    assert editor.currentIndex() == 0 and editor.key == "custom_lists.belongs"
    editor.setCurrentIndex(2)
    editor.activated.emit(2)
    qtbot.waitUntil(lambda: cell(page, 2, PARENT).text() == "Carpintería")
    assert cell(page, 2, PARENT).data(BELONGS) == "Carpintería"
    page.values.editItem(cell(page, 0, PARENT))
    assert [each.currentText() for each in page.values.findChildren(Dropdown)][-1] == "Muebles"
    # A new value goes under the same as the one chosen.
    page.values.setCurrentCell(2, 0)
    page.add_button.click()
    assert page.chosen is not None and page.chosen.values[3].parent == "Carpintería"
    pick(page, "Categorías")
    assert rows_of(page.parent_list) == ["(none)"]


def test_what_a_value_takes_with_it_is_said(
    qtbot: QtBot, document: CadDocument, monkeypatch: pytest.MonkeyPatch
) -> None:
    page = shown(qtbot, document, "category")
    said: list[tuple[bool, str]] = []

    def answer(dialog: ReplaceValueDialog) -> int:
        said.append((dialog.below.parent() is dialog, dialog.below.text()))
        dialog.values.setCurrentIndex(dialog.values.findText("Muebles"))
        return QDialog.DialogCode.Accepted.value

    monkeypatch.setattr(ReplaceValueDialog, "exec", answer)
    page.values.setCurrentCell(1, 0)
    page.remove_button.click()
    assert said[0][0] and "belong to it: 2" in said[0][1]
    answered = page.value_lists()
    assert answered is not None and answered[1] == [("PUERTA", "category", "Muebles")]
    assert Qt.ItemFlag.ItemIsEditable & cell(page, 0, 0).flags()


def test_a_value_nothing_has_is_asked_for_what_belongs_to_it(
    qtbot: QtBot, document: CadDocument, monkeypatch: pytest.MonkeyPatch
) -> None:
    document.set_block_data("PUERTA", CadBlockData())
    page = shown(qtbot, document, "category")
    asked: list[bool] = []

    def cancel(_dialog: ReplaceValueDialog) -> int:
        asked.append(True)
        return QDialog.DialogCode.Rejected.value

    monkeypatch.setattr(ReplaceValueDialog, "exec", cancel)
    page.values.setCurrentCell(1, 0)
    page.remove_button.click()
    assert asked == [True] and page.values.rowCount() == 2


def test_what_cannot_be_added_is_not_offered(qtbot: QtBot, document: CadDocument) -> None:
    """Mesas under a category the list above lacks: it has no place there."""
    several = CadValueList("Categorías", categories().values, ["category"], others=True)
    document.set_value_lists([several, parts(others=True)])
    document.set_block_data("SUELTO", CadBlockData(category="Raro", subcategory="Mesas"))
    page = shown(qtbot, document, "subcategory")
    assert page.outside.isVisible() and not page.add_outside_button.isEnabled()


def test_the_predefined_lists_name_the_drawings(document: CadDocument) -> None:
    rows = {each.key: each.rows for group in predefined_lists() for each in group.lists}
    names = [row[0] for row in rows["custom_lists.parent"](document)]
    assert names == ["Categorías", "Partes"]


@pytest.mark.parametrize("language", ["en", "es"])
def test_no_text_is_cut(qtbot: QtBot, document: CadDocument, language: str) -> None:
    set_language(language)
    page = shown(qtbot, document, "subcategory")
    dialog = ReplaceValueDialog("Muebles", 3, ["Carpintería"], True, None, 2)
    qtbot.addWidget(dialog)
    dialog.show()
    for widget in (page, dialog):
        labels = [each for each in widget.findChildren(QLabel) if each.isVisible()]
        assert labels
        for label in labels:
            needed = label.heightForWidth(label.width()) if label.wordWrap() else 0
            assert label.height() >= needed, label.text()
