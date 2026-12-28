"""The user's own lists of values (ADR 0060 D6): kept in the drawing, their
draft, the Custom Lists page of Interface Settings that edits it (LISTS),
and the block data's fields that use them."""

from collections.abc import Callable, Sequence

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QLineEdit,
    QMessageBox,
    QTableWidgetItem,
    QTreeWidgetItem,
)
from pytestqt.qtbot import QtBot
from test_block_data_editors import rows_of
from test_block_tables import rows_of as table_rows
from test_blocks import Harness, dialog_harness
from test_workspaces import make_window
from ui_fakes import QuietUi

from arqstudiocad.commands import BlockDefinitionState
from arqstudiocad.core import (
    CadApplication,
    CadBlockData,
    CadBlockTable,
    CadDocument,
    CadListValue,
    CadValueList,
    InvalidOperationError,
)
from arqstudiocad.events import CommandCancelled, CommandMessage, DocumentChanged
from arqstudiocad.i18n import set_language
from arqstudiocad.list_drafts import DraftList, ListsDraft
from arqstudiocad.ui import custom_lists_page
from arqstudiocad.ui.app_style import Dropdown
from arqstudiocad.ui.block_data_dialog import (
    BlockDataDialog,
    ask_add_to_lists,
    give_text,
    text_of,
)
from arqstudiocad.ui.block_definition_dialog import BlockDefinitionDialog
from arqstudiocad.ui.custom_lists_page import (
    CODE,
    DESCRIPTION,
    DRAWING,
    LIBRARY,
    PARENT,
    TEXT,
    USES,
    CustomListsPage,
    ReplaceValueDialog,
)
from arqstudiocad.ui.interface_settings_dialog import Choices, InterfaceSettingsDialog
from arqstudiocad.ui.main_window import MainWindow
from arqstudiocad.ui.predefined_lists import predefined_lists
from arqstudiocad.ui.properties_panel import PropertiesPanel
from arqstudiocad.ui.property_grid import Property
from arqstudiocad.value_lists import (
    FIELDS,
    data_problem,
    field_name,
    lists_by_field,
    new_values,
    with_values,
)

MATERIALS = {"MESA": "MDF", "SILLA": "cedro", "SOFA": "Tela", "BANCA": "Cedro"}


def furnish(document: CadDocument) -> dict[str, int]:
    """Blocks with MATERIALS, SOFA a model too, and a block without data;
    a reference of each, by its name."""
    placed = {}
    for at, name in enumerate([*MATERIALS, "VACIO"]):
        line, _ = document.add_line((at, 0), (at, 1))
        placed[name], _ = document.create_block(name, (at, 0), [line])
    for name, material in MATERIALS.items():
        model = "Kivik" if name == "SOFA" else ""
        document.set_block_data(name, CadBlockData(material=material, model=model))
    return placed


@pytest.fixture
def document() -> CadDocument:
    made = CadApplication().create_document("Plano")
    furnish(made)
    return made


def values(*texts: str) -> list[CadListValue]:
    return [CadListValue(text) for text in texts]


def woods(others: bool = False, alphabetical: bool = False, required: bool = False) -> CadValueList:
    """The materials' list, closed unless ``others``."""
    texts = values("MDF", "Cedro", "Acero")
    return CadValueList("Materiales", texts, ["material"], others, alphabetical, required)


def material(document: CadDocument, name: str) -> str:
    data = document.block_data(name)
    return "" if data is None else data.material


# In the drawing


def test_the_lists_are_the_drawings_and_undone_whole(document: CadDocument) -> None:
    full = CadValueList(
        "Acabados",
        [CadListValue("Látex", "PL", "2 manos"), CadListValue("Piedra")],
        ["model", "supplier"],
        others=True,
        alphabetical=True,
        required=True,
    )
    steps = len(document.undo_history)
    document.set_value_lists(
        [woods(), full], [("SILLA", "material", "Pino"), ("BANCA", "material", "Pino")]
    )
    made, other = document.value_lists
    assert (made.name, made.fields) == ("Acabados", ["model", "supplier"])
    assert (made.others, made.alphabetical, made.required) == (True, True, True)
    assert made.values == full.values and made.values[0].code == "PL"
    assert made.values[0].description == "2 manos"
    assert made.id and other.id and made.id != other.id
    assert repr(made) == 'CadValueList("Acabados", 2 values)'
    assert [material(document, name) for name in MATERIALS] == ["MDF", "Pino", "Tela", "Pino"]
    assert document.undo_history[steps:] == ["LISTS"], "one step"
    assert document.set_value_lists(document.value_lists).is_empty
    assert document.undo_history[steps:] == ["LISTS"], "nothing changed"
    document.undo()
    assert document.value_lists == []
    assert material(document, "SILLA") == "cedro"


def test_a_table_of_the_blocks_follows_a_value_renamed(document: CadDocument) -> None:
    document.set_value_lists([woods()])
    columns = [("name", "Name", 10.0), ("material", "Material", 10.0)]
    table, _ = document.add_block_table((0, 0), CadBlockTable("Woods", columns, costless="with"))
    before = table_rows(document, table)
    assert ["MESA", "MDF"] in before
    changes = document.set_value_lists(document.value_lists, [("MESA", "material", "Melamina")])
    assert table in changes.modified
    assert ["MESA", "Melamina"] in table_rows(document, table)
    document.undo()
    assert table_rows(document, table) == before, "in the same step"


def test_what_the_core_refuses_changes_nothing(document: CadDocument) -> None:
    document.set_value_lists([woods()])
    with pytest.raises(InvalidOperationError, match="Pino is not in list Materiales"):
        document.set_block_data("MESA", CadBlockData(material="Pino"))
    with pytest.raises(InvalidOperationError, match="two lists named"):
        document.set_value_lists([woods(), woods()])
    assert material(document, "MESA") == "MDF" and len(document.value_lists) == 1


# What the interface asks of them


def test_a_value_out_of_its_list_or_a_required_one_missing_is_a_problem(
    document: CadDocument,
) -> None:
    lists = {"material": woods(required=True)}
    nothing = CadBlockData()
    wood, fabric = CadBlockData(material="cedro"), CadBlockData(material="Tela")
    assert data_problem(lists, wood, nothing) == ""
    assert data_problem(lists, fabric, nothing) == "Tela is not in the list Materiales."
    assert data_problem(lists, fabric, CadBlockData(material="TELA")) == "", "it stays"
    model = CadBlockData(model="N-180")
    assert data_problem(lists, model, nothing) == "Material cannot be empty."
    assert data_problem(lists, model, wood) == "Material cannot be empty."
    assert data_problem(lists, model, wood, empty_keeps=True) == ""
    assert data_problem(lists, model, nothing, empty_keeps=True) == "Material cannot be empty."
    assert data_problem(lists, CadBlockData(code="P1"), wood) == "", "no budget data"
    assert data_problem({"material": woods(others=True)}, fabric, nothing) == ""


def test_new_values_are_those_an_open_list_lacks() -> None:
    shared = CadValueList("Marcas", values("Ikea"), ["model", "supplier"], others=True, id="7")
    lists = {"model": shared, "supplier": shared, "material": woods()}
    data = CadBlockData(model="Kivik", supplier="KIVIK", material="Tela", type="Mesa")
    more = new_values(lists, data, CadBlockData())
    assert [(value.text, each) for value, each in more] == [("Kivik", shared)], (
        "once, and not a closed list's"
    )
    assert new_values(lists, data, CadBlockData(model="kivik", supplier="kivik")) == []
    assert new_values(lists, CadBlockData(model="IKEA"), CadBlockData()) == []
    other = CadValueList("Otra", values("A"), id="8")
    added = with_values([shared, other], more)
    assert [each.text for each in added[0].values] == ["Ikea", "Kivik"]
    assert (added[0].fields, added[0].others, added[0].id) == (shared.fields, True, "7")
    assert added[1] == other


def test_every_field_has_its_name() -> None:
    assert [field_name(each) for each in FIELDS] == [
        "Category",
        "Subcategory",
        "Type",
        "Model",
        "Material",
        "Supplier",
    ]


# The draft


def test_a_new_list_takes_the_drawings_values_as_a_field_uses_it(document: CadDocument) -> None:
    draft = ListsDraft(document)
    made = draft.add()
    assert (made.name, draft.add().name) == ("New list", "New list 2")
    draft.assign(made, "material", True)
    assert [each.text for each in made.values] == ["Cedro", "MDF", "Tela"], "each once, sorted"
    draft.assign(made, "model", True)
    assert len(made.values) == 3, "only an empty list is filled"
    assert [(value.text, uses) for value, uses in draft.outside(made)] == [("Kivik", 1)]
    draft.add_outside(made)
    assert made.values[-1].text == "Kivik" and draft.outside(made) == []
    assert draft.uses(made, CadListValue("CEDRO")) == 2
    # Another list takes the field.
    other = draft.drafts[1]
    draft.assign(other, "material", True)
    assert made.fields == ["model"] and draft.user_of("material") is other
    draft.assign(other, "material", False)
    assert draft.user_of("material") is None


def test_the_blocks_values_follow_the_draft_and_are_changed_once(document: CadDocument) -> None:
    document.set_value_lists([woods()])
    draft = ListsDraft(document)
    assert not draft.changed
    (made,) = draft.drafts
    # Two names exchanged through a third.
    draft.edit_value(made, 0, text="X")
    draft.edit_value(made, 1, text="MDF")
    draft.edit_value(made, 0, text=" Cedro ")
    assert [each.text for each in made.values] == ["Cedro", "MDF", "Acero"]
    assert draft.changes() == [
        ("BANCA", "material", "MDF"),
        ("MESA", "material", "Cedro"),
        ("SILLA", "material", "MDF"),
    ]
    draft.edit_value(made, 0, code=" C1 ", description="Madera")
    assert (made.values[0].code, made.values[0].description) == ("C1", "Madera")
    assert made.values[0].text == "Cedro"
    draft.edit_value(made, 0, text="mdf")
    draft.edit_value(made, 0, text=" ")
    assert made.values[0].text == "Cedro", "taken or empty: refused"
    document.set_value_lists(draft.lists(), draft.changes())
    assert [material(document, name) for name in MATERIALS] == ["Cedro", "MDF", "Tela", "MDF"]
    # Back as it was: nothing to change.
    again = ListsDraft(document)
    again.edit_value(again.drafts[0], 0, text="Y")
    assert again.changed
    again.edit_value(again.drafts[0], 0, text="Cedro")
    assert not again.changed
    again.edit_value(again.drafts[0], 1, text="mdf")
    assert again.changes() == [("BANCA", "material", "mdf"), ("SILLA", "material", "mdf")], (
        "its own name, spelled anew"
    )
    again.edit_value(again.drafts[0], 1, text="Z")
    again.remove_value(again.drafts[0], 1)
    again.add_value(again.drafts[0], "MDF", 1)
    assert again.lists() == document.value_lists and again.changed, "the blocks do change"


def test_a_removed_value_is_replaced_or_emptied(document: CadDocument) -> None:
    document.set_value_lists([woods()])
    draft = ListsDraft(document)
    (made,) = draft.drafts
    draft.remove_value(made, 1, "Acero")
    assert draft.changes() == [("BANCA", "material", "Acero"), ("SILLA", "material", "Acero")]
    draft.remove_value(made, 1, "")
    assert draft.changes() == [("BANCA", "material", ""), ("SILLA", "material", "")], (
        "the last word counts"
    )
    draft.delete(made)
    assert draft.lists() == [] and len(draft.changes()) == 2, "the blocks keep theirs"


def test_values_move_and_lists_are_copied_without_their_fields(document: CadDocument) -> None:
    document.set_value_lists([woods(others=True, alphabetical=True, required=True)])
    draft = ListsDraft(document)
    (made,) = draft.drafts
    assert draft.move_value(made, 0, 2) == 2
    assert [each.text for each in made.values] == ["Cedro", "Acero", "MDF"]
    assert draft.move_value(made, 0, -5) == 0 and draft.move_value(made, 0, 9) == 2
    copy = draft.duplicate(made)
    assert draft.drafts == [made, copy]
    assert (copy.name, copy.id, copy.fields) == ("Materiales - copy", "", [])
    assert copy.values == made.values and copy.values is not made.values
    assert copy.others and copy.alphabetical and copy.required
    assert draft.duplicate(made).name == "Materiales - copy 2"
    assert draft.name_problem(made, " ") == "A list needs a name."
    assert "another list called materiales - copy" in draft.name_problem(made, "materiales - copy")
    assert draft.name_problem(made, "MATERIALES") == "", "its own"
    draft.rename(made, "materiales - copy")
    draft.rename(copy, " Maderas ")
    assert (made.name, copy.name) == ("Materiales", "Maderas")


# The page


def shown(
    qtbot: QtBot,
    document: CadDocument | None,
    field: str = "",
    library: Sequence[CadValueList] = (),
) -> CustomListsPage:
    page = CustomListsPage(document, field, library)
    qtbot.addWidget(page)
    page.resize(1100, 600)
    page.show()
    return page


def table(page: CustomListsPage) -> list[list[str]]:
    rows = []
    for row in range(page.values.rowCount()):
        cells = [page.values.item(row, column) for column in range(5) if column != PARENT]
        rows.append([cell.text() if cell is not None else "" for cell in cells])
    return rows


def rows_in(page: CustomListsPage, place: str) -> list[QTreeWidgetItem]:
    above = page.places[place]
    rows = [above.child(at) for at in range(above.childCount())]
    return [row for row in rows if row is not None]


def listed(page: CustomListsPage) -> tuple[list[str], list[str]]:
    """The names of the lists shown: the drawing's, and the library's."""
    drawing, library = (
        [row.text(0) for row in rows_in(page, place)] for place in (DRAWING, LIBRARY)
    )
    return drawing, library


def pick(page: CustomListsPage, name: str, place: str = DRAWING) -> None:
    """Clicks list ``name`` of ``place``."""
    page.lists.setCurrentItem(next(row for row in rows_in(page, place) if row.text(0) == name))


def cell(page: CustomListsPage, row: int, column: int) -> QTableWidgetItem:
    found = page.values.item(row, column)
    assert found is not None
    return found


def test_a_list_is_made_and_used_from_the_page(qtbot: QtBot, document: CadDocument) -> None:
    page = shown(qtbot, document)
    assert page.chosen is None and not page.settings.isEnabled()
    assert not page.add_button.isEnabled() and not page.delete_button.isEnabled()
    page.new_button.click()
    assert page.chosen is not None and page.settings.isEnabled()
    page.name.setText("Maderas")
    QTest.keyClick(page.name, Qt.Key.Key_Return)
    assert listed(page) == (["Maderas"], [])
    page.fields["material"].click()
    assert table(page) == [["Cedro", "", "", "2"], ["MDF", "", "", "1"], ["Tela", "", "", "1"]]
    page.choices["required"].buttons[True].click()
    page.choices["others"].buttons[True].click()
    page.choices["alphabetical"].buttons[True].click()
    cell(page, 0, CODE).setText("C1")
    cell(page, 0, DESCRIPTION).setText("Madera")
    cell(page, 1, TEXT).setText("MDF hidrófugo")
    answer = page.value_lists()
    assert answer is not None
    (made,), changes = answer
    assert (made.name, made.fields) == ("Maderas", ["material"])
    assert made.required and made.others and made.alphabetical
    assert (made.values[0].code, made.values[0].description) == ("C1", "Madera")
    assert changes == [("MESA", "material", "MDF hidrófugo")]
    assert document.value_lists == [], "nothing written here"


def test_the_page_opens_at_the_fields_list_and_says_who_has_a_field(
    qtbot: QtBot, document: CadDocument
) -> None:
    models = CadValueList("Zócalos", values("Kivik"), ["model"], id="")
    document.set_value_lists([woods(), models])
    page = shown(qtbot, document, "model")
    assert page.chosen is not None and page.chosen.name == "Zócalos"
    assert [row.text(0) for row in page.lists.selectedItems()] == ["Zócalos"]
    assert page.fields["model"].isChecked() and not page.fields["material"].isChecked()
    assert page.fields["material"].text() == "Material · Materiales"
    assert page.fields["category"].text() == "Category"
    assert page.value_lists() is None, "nothing changed yet"
    pick(page, "Materiales")
    assert page.chosen.name == "Materiales" and table(page)[0] == ["MDF", "", "", "1"]
    assert page.fields["material"].text() == "Material"
    # Its field taken from the other.
    page.fields["model"].click()
    assert page.fields["model"].isChecked()
    assert [each.fields for each in page.draft.drafts] == [["material", "model"], []]
    assert shown(qtbot, document).chosen is not None, "without a field, the first"
    assert shown(qtbot, document, "type").chosen is not None


def test_values_outside_the_list_are_told_and_added(qtbot: QtBot, document: CadDocument) -> None:
    document.set_value_lists([woods()])
    page = shown(qtbot, document)
    assert page.outside.isVisible()
    assert "Tela (1)" in page.outside_note.text()
    page.add_outside_button.click()
    assert table(page)[-1] == ["Tela", "", "", "1"] and not page.outside.isVisible()


def test_a_value_is_added_moved_and_dragged(qtbot: QtBot, document: CadDocument) -> None:
    document.set_value_lists([woods()])
    page = shown(qtbot, document)
    assert not page.up_button.isEnabled() and page.down_button.isEnabled()
    page.add_button.click()
    assert [row[TEXT] for row in table(page)] == ["MDF", "New value", "Cedro", "Acero"]
    assert page.values.currentRow() == 1
    editor = page.values.findChild(QLineEdit)
    assert editor is not None and editor.maxLength() == 255, "being named"
    editor.setText("Pino")
    QTest.keyClick(editor, Qt.Key.Key_Return)
    qtbot.waitUntil(lambda: table(page)[1][TEXT] == "Pino")
    page.down_button.click()
    page.down_button.click()
    assert [row[TEXT] for row in table(page)] == ["MDF", "Cedro", "Acero", "Pino"]
    assert not page.down_button.isEnabled() and page.values.currentRow() == 3
    page.up_button.click()
    assert table(page)[2][TEXT] == "Pino"
    # Dropped on the upper half of the first row, then under them all.
    top = page.values.rowViewportPosition(0)
    page.values.drop_at(0, top + 1)
    assert table(page)[0][TEXT] == "Pino"
    page.values.drop_at(1, page.values.rowViewportPosition(1) + page.values.rowHeight(1) - 1)
    assert [row[TEXT] for row in table(page)] == ["MDF", "Pino", "Cedro", "Acero"]
    page.values.drop_at(-1, 500)
    assert table(page)[-1][TEXT] == "Pino"


def test_what_cannot_be_is_said_and_not_done(qtbot: QtBot, document: CadDocument) -> None:
    document.set_value_lists([woods(), CadValueList("Otra", [])])
    page = shown(qtbot, document)
    assert not page.problem.isVisible()
    cell(page, 0, TEXT).setText("cedro")
    assert page.problem.isVisible() and "already in the list" in page.problem.text()
    assert table(page)[0][TEXT] == "MDF"
    cell(page, 0, TEXT).setText("")
    assert "cannot be empty" in page.problem.text() and table(page)[0][TEXT] == "MDF"
    page.name.setText("OTRA")
    QTest.keyClick(page.name, Qt.Key.Key_Return)
    assert "another list" in page.problem.text() and page.name.text() == "Materiales"
    assert not cell(page, 0, USES).flags() & Qt.ItemFlag.ItemIsEditable


def test_a_value_in_use_leaves_once_replaced(
    qtbot: QtBot, document: CadDocument, monkeypatch: pytest.MonkeyPatch
) -> None:
    document.set_value_lists([woods()])
    page = shown(qtbot, document)
    asked: list[list[str]] = []

    def answer(row: int, accepted: bool = True) -> Callable[[ReplaceValueDialog], int]:
        def run(dialog: ReplaceValueDialog) -> int:
            asked.append(rows_of(dialog.values))
            dialog.values.setCurrentIndex(row)
            code = QDialog.DialogCode.Accepted if accepted else QDialog.DialogCode.Rejected
            return code.value

        return run

    page.values.setCurrentCell(2, TEXT)
    page.remove_button.click()
    assert asked == [] and len(table(page)) == 2, "no block has it"
    page.values.setCurrentCell(1, TEXT)
    monkeypatch.setattr(ReplaceValueDialog, "exec", answer(1, accepted=False))
    page.remove_button.click()
    assert asked == [["(none)", "MDF"]] and len(table(page)) == 2, "cancelled"
    monkeypatch.setattr(ReplaceValueDialog, "exec", answer(1))
    page.remove_button.click()
    assert table(page) == [["MDF", "", "", "3"]]
    # Required and alone: nothing may take its place.
    page.choices["required"].buttons[True].click()
    page.remove_button.click()
    assert len(asked) == 2 and "no other value" in page.problem.text()
    page.choices["required"].buttons[False].click()
    monkeypatch.setattr(ReplaceValueDialog, "exec", answer(0))
    page.remove_button.click()
    assert asked[-1] == ["(none)"]
    answered = page.value_lists()
    assert answered is not None
    assert answered[1] == [(name, "material", "") for name in ("BANCA", "MESA", "SILLA")]


def test_a_required_lists_values_are_not_emptied(qtbot: QtBot) -> None:
    dialog = ReplaceValueDialog("A", 2, ["B", "C"], False)
    qtbot.addWidget(dialog)
    assert rows_of(dialog.values) == ["B", "C"] and dialog.replacement() == "B"


def test_lists_are_copied_and_deleted(qtbot: QtBot, document: CadDocument) -> None:
    document.set_value_lists([woods()])
    page = shown(qtbot, document)
    page.duplicate_button.click()
    assert page.chosen is not None and page.chosen.name == "Materiales - copy"
    page.delete_button.click()
    assert page.chosen.name == "Materiales"
    page.delete_button.click()
    assert page.chosen is None and listed(page) == ([], [])
    assert page.value_lists() == ([], [])


# The window


def test_lists_opens_the_page_and_ok_writes_it_in_one_step(
    qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    window = make_window(qtbot)
    document = window.session.new_document()
    furnish(document)
    steps = len(document.undo_history)
    seen: list[InterfaceSettingsDialog] = []

    def accept(dialog: InterfaceSettingsDialog) -> int:
        seen.append(dialog)
        page = dialog.custom_lists
        assert page is not None and dialog.pages.currentWidget() is page
        assert dialog.pages.tabText(dialog.pages.currentIndex()) == "Custom Lists"
        page.new_list()
        page.fields["material"].click()
        cell(page, 1, TEXT).setText("Melamina")
        page.link.linkActivated.emit("lists")
        assert dialog.pages.currentWidget() is dialog.lists
        return QDialog.DialogCode.Accepted.value

    monkeypatch.setattr(InterfaceSettingsDialog, "exec", accept)
    assert window.show_interface_settings("custom_lists")
    assert len(seen) == 1
    assert document.undo_history[steps:] == ["LISTS"]
    assert material(document, "MESA") == "Melamina"

    def look(dialog: InterfaceSettingsDialog) -> int:
        page = dialog.custom_lists
        assert page is not None and dialog.pages.currentWidget() is page
        assert page.chosen is not None and page.chosen.name == "Materiales"
        return QDialog.DialogCode.Accepted.value

    monkeypatch.setattr(InterfaceSettingsDialog, "exec", look)
    models = CadValueList("Acabados", [], ["model"])
    document.set_value_lists([woods(), models])
    steps += 1
    window.show_interface_settings("custom_lists:material")
    assert len(document.undo_history) == steps + 1, "nothing changed"


def test_what_the_core_refuses_is_said(qtbot: QtBot, monkeypatch: pytest.MonkeyPatch) -> None:
    window = make_window(qtbot)
    document = window.session.new_document()
    said: list[str] = []
    window.session.bus.subscribe(CommandMessage, lambda event: said.append(event.text))
    twice = Choices((), {}, value_lists=([woods(), woods()], []))
    parents: list[object] = []

    def ask(*args: object) -> Choices:
        parents.append(args[0])
        return twice

    monkeypatch.setattr("arqstudiocad.ui.interface_settings_dialog.ask_interface_settings", ask)
    window.show_interface_settings()
    # Opened from a dialog, over it.
    dialog = BlockDataDialog(document, "", window)
    dialog.setModal(True)
    dialog.show()
    window.show_interface_settings("custom_lists")
    assert parents == [window, dialog]
    assert any("The lists were not changed" in text for text in said)
    assert document.value_lists == []


def test_lists_asks_for_its_page() -> None:
    pages: list[str] = []
    ui = QuietUi()

    def show(page: str = "") -> bool:
        pages.append(page)
        return len(pages) == 1

    ui.show_interface_settings = show  # type: ignore[method-assign]
    h = Harness(ui)
    h.run("LISTS")
    assert pages == ["custom_lists"]
    h.run("LISTS")
    assert [event for event in h.events if isinstance(event, CommandCancelled)] == [
        CommandCancelled("LISTS", "Interface Settings is not available here.")
    ]


# The block data's fields


def dialog_of(
    qtbot: QtBot,
    document: CadDocument,
    name: str,
    open_lists: Callable[[str], bool] | None = None,
) -> BlockDataDialog:
    dialog = BlockDataDialog(document, name, None, open_lists)
    qtbot.addWidget(dialog)
    return dialog


def ok(dialog: BlockDataDialog) -> bool:
    return dialog.buttons.button(QDialogButtonBox.StandardButton.Ok).isEnabled()


def combo(dialog: BlockDataDialog, name: str) -> Dropdown:
    editor = dialog.fields.editors[name]
    assert isinstance(editor, Dropdown)
    return editor


def test_a_field_with_a_list_is_chosen_from_it(qtbot: QtBot, document: CadDocument) -> None:
    listed = CadValueList(
        "Materiales",
        [CadListValue("MDF", "M1", "Tablero"), CadListValue("Cedro"), CadListValue("Acero")],
        ["material"],
        alphabetical=True,
    )
    document.set_value_lists([listed])
    dialog = dialog_of(qtbot, document, "SILLA")
    box = combo(dialog, "material")
    assert not box.isEditable() and box.key == "block_data.material"
    assert rows_of(box) == ["(none)", "Acero", "Cedro", "MDF"]
    assert text_of(box) == "Cedro", "as the list spells it"
    assert box.itemData(3, Qt.ItemDataRole.ToolTipRole) == "M1 — Tablero"
    assert box.itemData(2, Qt.ItemDataRole.ToolTipRole) is None
    assert isinstance(dialog.fields.editors["model"], QLineEdit), "it has no list"
    box.setCurrentIndex(3)
    data = dialog.data()
    assert data is not None and data.material == "MDF"
    box.setCurrentIndex(0)
    assert dialog.data() == CadBlockData()
    # One the block has and the list lacks stays, and says so.
    sofa = dialog_of(qtbot, document, "SOFA")
    assert rows_of(combo(sofa, "material"))[-1] == "Tela (not in the list)"
    data = sofa.data()
    assert ok(sofa) and data is not None and data.material == "Tela"
    sofa.clear_button.click()
    assert sofa.data() == CadBlockData()


def test_a_closed_dropdown_takes_the_cursor(qtbot: QtBot, document: CadDocument) -> None:
    document.set_value_lists([woods()])
    dialog = dialog_of(qtbot, document, "MESA")
    dialog.show()
    dialog.go_to("material")
    assert dialog.focusWidget() is combo(dialog, "material")
    dialog.go_to("nothing")
    assert dialog.focusWidget() is combo(dialog, "material")


def test_a_required_field_is_chosen_with_the_rest(qtbot: QtBot, document: CadDocument) -> None:
    document.set_value_lists([woods(required=True)])
    dialog = dialog_of(qtbot, document, "VACIO")
    assert ok(dialog), "no data at all"
    box = combo(dialog, "material")
    assert rows_of(box) == ["MDF", "Cedro", "Acero"] and box.currentIndex() == -1
    give_text(dialog.fields.editors["model"], "N-180")
    assert not ok(dialog) and dialog.problem.text() == "Material cannot be empty."
    box.setCurrentIndex(1)
    assert ok(dialog)


def test_an_open_list_takes_another_value(qtbot: QtBot, document: CadDocument) -> None:
    document.set_value_lists([woods(others=True)])
    dialog = dialog_of(qtbot, document, "MESA")
    box = combo(dialog, "material")
    assert box.isEditable() and rows_of(box) == ["MDF", "Cedro", "Acero"]
    line = box.lineEdit()
    assert line is not None and line.maxLength() == 255
    box.setCurrentText(" Pino ")
    data = dialog.data()
    assert ok(dialog) and data is not None and data.material == "Pino"
    QTest.keyClick(line, Qt.Key.Key_Return)
    assert box.count() == 3, "typing adds no row"


def test_a_button_opens_the_lists_and_the_fields_follow(
    qtbot: QtBot, document: CadDocument
) -> None:
    asked: list[str] = []

    def open_lists(field: str) -> bool:
        asked.append(field)
        if field == "type":
            return False
        made = CadValueList("Materiales", values("Tablero", "Cedro"), ["material"])
        document.set_value_lists([made], [("MESA", "material", "Tablero")])
        return True

    dialog = dialog_of(qtbot, document, "MESA", open_lists)
    give_text(dialog.fields.editors["supplier"], "Luces SAC")
    before = dialog.fields.editors["material"]
    dialog.fields.list_buttons["type"].click()
    assert dialog.fields.editors["material"] is before
    dialog.fields.list_buttons["material"].click()
    assert asked == ["type", "material"]
    assert rows_of(combo(dialog, "material")) == ["(none)", "Tablero", "Cedro"]
    assert text_of(dialog.fields.editors["material"]) == "Tablero", "renamed with the block's"
    assert text_of(dialog.fields.editors["supplier"]) == "Luces SAC", "what was typed stays"
    assert ok(dialog)
    # One typed that a closed list does not take is said.
    give_text(dialog.fields.editors["model"], "N-180")
    document.set_value_lists([CadValueList("Modelos", values("K"), ["model"])])
    monkeypatched = dialog.fields._open_lists = lambda _field: True
    assert monkeypatched("model")
    dialog.fields.list_buttons["model"].click()
    assert dialog.problem.text() == "N-180 is not in the list Modelos."
    assert not dialog_of(qtbot, document, "MESA").fields.list_buttons, "nowhere to open them"


def test_the_block_definition_uses_the_lists(qtbot: QtBot, document: CadDocument) -> None:
    document.set_value_lists([woods(required=True)])
    line, _ = document.add_line((0, 0), (1, 1))
    state = BlockDefinitionState(name="MESA", ids=(line,), data=CadBlockData(model="N-180"))
    dialog = BlockDefinitionDialog(document, state, "convert", None, lambda _field: True)
    qtbot.addWidget(dialog)
    assert rows_of(dialog.data_fields.editors["material"]) == ["MDF", "Cedro", "Acero"]
    assert set(dialog.data_fields.list_buttons) == set(FIELDS)
    assert dialog.ok_button.isEnabled(), "empty, it keeps MESA's"
    dialog.name.setCurrentText("NUEVO")
    assert "Material cannot be empty." in dialog.problem_label.text()


def test_block_offers_to_add_what_the_list_lacks() -> None:
    data = CadBlockData(material="Pino")
    h, ui = dialog_harness(("ok", {"name": "NUEVO", "data": data}))
    ui.add_to_lists = True
    line, _ = h.document.add_line((0, 0), (1, 1))
    h.document.set_value_lists([woods(others=True)])
    h.session.select(h.document, [line])
    steps = len(h.document.undo_history)
    h.run("BLOCK")
    assert "add Pino>Materiales" in ui.asked
    assert [each.text for each in h.document.value_lists[0].values][-1] == "Pino"
    assert len(h.document.undo_history) == steps + 1


@pytest.mark.parametrize("added", [True, False])
def test_blockdata_offers_to_add_what_the_list_lacks(added: bool) -> None:
    ui = QuietUi(block_data_answer=CadBlockData(material="Pino"), add_to_lists=added)
    h = Harness(ui)
    placed = furnish(h.document)
    h.document.set_value_lists([woods(others=True)])
    steps = len(h.document.undo_history)
    h.session.select(h.document, [placed["MESA"]])
    h.run("BLOCKDATA")
    assert ui.asked == ["add Pino>Materiales"] and material(h.document, "MESA") == "Pino"
    texts = [each.text for each in h.document.value_lists[0].values]
    assert texts == ["MDF", "Cedro", "Acero", *(["Pino"] if added else [])]
    assert len(h.document.undo_history) == steps + 1, "one step"
    # Again: nothing new, nothing written.
    h.run("BLOCKDATA")
    assert len(ui.asked) == 1 and len(h.document.undo_history) == steps + 1


def test_the_question_names_each_value(qtbot: QtBot, monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[str] = []

    def answer(box: QMessageBox) -> int:
        seen.append(box.text())
        yes, no = QMessageBox.StandardButton.Yes, QMessageBox.StandardButton.No
        return (yes if len(seen) == 1 else no).value

    monkeypatch.setattr(QMessageBox, "exec", answer)
    assert ask_add_to_lists([("Pino", "Materiales"), ("K", "Modelos")], None)
    assert "Pino → Materiales\nK → Modelos" in seen[0]
    assert not ask_add_to_lists([("Pino", "Materiales")], None)


def test_the_command_line_asks_until_the_list_has_it() -> None:
    h = Harness()
    placed = furnish(h.document)
    types = CadValueList("Tipos", values("Mesa"), ["type"], required=True)
    h.document.set_value_lists([woods(), types])
    h.document.set_block_data("SILLA", CadBlockData(material="Cedro", type="Mesa"))
    h.session.select(h.document, [placed["SILLA"]])
    h.run("-BLOCKDATA", "", "", "", ".", "", "", "Pino", "mdf", "", "", "")
    said = h.messages()
    assert "Type cannot be empty." in said and "Mesa" in said
    assert "Pino is not in the list Materiales." in said and "MDF, Cedro, Acero" in said
    data = h.document.block_data("SILLA")
    assert data == CadBlockData(material="MDF", type="Mesa")


# The Properties palette


def palette_rows(document: CadDocument, name: str) -> dict[str, Property]:
    from arqstudiocad.ui.properties_panel import block_data_section

    rows = block_data_section(document, name).rows
    return {row.key: row for row in rows if isinstance(row, Property)}


def test_the_palette_shows_a_list_as_a_dropdown(document: CadDocument) -> None:
    document.set_value_lists([woods()])
    row = palette_rows(document, "SILLA")["block_data.material"]
    assert [choice.label for choice in row.choices] == ["(none)", "MDF", "Cedro", "Acero"]
    assert row.choice_value == "Cedro" and not row.typed
    sofa = palette_rows(document, "SOFA")
    outside = sofa["block_data.material"]
    assert outside.choices[-1].label == "Tela (not in the list)" and outside.choice_value == "Tela"
    assert sofa["block_data.model"].editable and not sofa["block_data.model"].choices
    document.set_value_lists([woods(others=True)])
    outside = palette_rows(document, "SOFA")["block_data.material"]
    assert outside.typed and outside.choices[-1].label == "Tela"
    empty = palette_rows(document, "VACIO")["block_data.material"]
    assert empty.choice_value == ""
    assert [choice.label for choice in empty.choices] == ["(none)", "MDF", "Cedro", "Acero"]


@pytest.fixture
def window(qtbot: QtBot) -> MainWindow:
    ui = QuietUi()
    w = MainWindow(ui=ui)
    ui.panel_for = w.show_panel
    qtbot.addWidget(w)
    w.show()
    qtbot.waitExposed(w)
    return w


def editor_of(panel: PropertiesPanel) -> Dropdown:
    """The palette's dropdown of the material."""
    tree = panel.grid.tree
    for top in range(tree.topLevelItemCount()):
        title = tree.topLevelItem(top)
        assert title is not None
        for child in range(title.childCount()):
            row = title.child(child)
            assert row is not None
            if row.text(0) == "Material":
                editor = tree.itemWidget(row, 1)
                assert isinstance(editor, Dropdown)
                return editor
    raise AssertionError("no material")


def test_the_palette_writes_what_is_chosen_or_typed(
    window: MainWindow, monkeypatch: pytest.MonkeyPatch
) -> None:
    document = window.session.new_document()
    placed = furnish(document)
    document.set_value_lists([woods()])
    window.show_panel("properties")
    window.session.select(document, [placed["MESA"]])
    panel = window.findChild(PropertiesPanel)
    assert panel is not None
    editor = editor_of(panel)
    assert editor.key == "properties.block_value" and not editor.isEditable()
    editor.setCurrentIndex(2)
    assert material(document, "MESA") == "Cedro"
    window.session.clear_selection(document)
    window.session.select(document, [placed["SOFA"]])
    assert editor_of(panel).toolTip() == "Tela (not in the list)", "the column cuts it"
    window.session.clear_selection(document)
    window.session.select(document, [placed["MESA"]])
    # An open list: another typed, and added if the user says so.
    asked: list[object] = []

    def ask(values: object, parent: object) -> bool:
        asked.append(values)
        return True

    monkeypatch.setattr("arqstudiocad.ui.block_data_dialog.ask_add_to_lists", ask)
    window.session.edit(document, lambda doc: doc.set_value_lists([woods(others=True)]))
    steps = len(document.undo_history)
    editor = editor_of(panel)
    line = editor.lineEdit()
    assert line is not None and line.maxLength() == 255
    line.setText("Pino")
    QTest.keyClick(line, Qt.Key.Key_Return)
    assert asked == [[("Pino", "Materiales")]] and material(document, "MESA") == "Pino"
    assert document.value_lists[0].values[-1].text == "Pino"
    assert len(document.undo_history) == steps + 1
    assert editor_of(panel).currentText() == "Pino"
    editor = editor_of(panel)
    line = editor.lineEdit()
    assert line is not None
    edited: list[object] = []
    panel.grid.property_edited.connect(lambda key, _value: edited.append(key))
    QTest.keyClick(line, Qt.Key.Key_Return)
    assert edited == [] and len(document.undo_history) == steps + 1, "left as it was"


def test_the_predefined_lists_show_the_drawings(document: CadDocument) -> None:
    rows = {each.key: each.rows for group in predefined_lists() for each in group.lists}
    names = [row[0] for row in rows["block_data.material"](document)]
    assert names == ["Cedro", "MDF", "Tela"], "the values in use"
    document.set_value_lists([woods()])
    names = [row[0] for row in rows["block_data.material"](document)]
    assert names == ["MDF", "Cedro", "Acero"]


def test_a_change_of_the_lists_reaches_the_palette(window: MainWindow) -> None:
    document = window.session.new_document()
    placed = furnish(document)
    window.show_panel("properties")
    window.session.select(document, [placed["MESA"]])
    panel = window.findChild(PropertiesPanel)
    assert panel is not None
    seen: list[DocumentChanged] = []
    window.session.bus.subscribe(DocumentChanged, seen.append)
    window.session.edit(document, lambda doc: doc.set_value_lists([woods()]))
    assert len(seen) == 1 and editor_of(panel).currentText() == "MDF"
    document.undo()


def test_the_page_speaks_spanish(qtbot: QtBot, document: CadDocument) -> None:
    set_language("es")
    page = shown(qtbot, document)
    assert page.new_button.text() == "Nueva" and page.add_button.text() == "+ Valor"
    page.new_list()
    assert page.chosen is not None and page.chosen.name == "Lista nueva"
    assert page.fields["category"].text() == "Categoría"


def test_a_draft_list_is_told_apart_from_an_equal_one(document: CadDocument) -> None:
    draft = ListsDraft(document)
    one, two = DraftList("A"), DraftList("A")
    draft.drafts = [one, two]
    draft.delete(two)
    assert len(draft.drafts) == 1 and draft.drafts[0] is one


def test_lists_by_field(document: CadDocument) -> None:
    both = CadValueList("M", values("A"), ["model", "supplier"])
    document.set_value_lists([both, CadValueList("N", [])])
    found = lists_by_field(document)
    assert set(found) == {"model", "supplier"} and found["model"].name == "M"
    assert custom_lists_page.NAMED == 5
