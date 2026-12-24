"""The user's library of lists of values (ADR 0060 D6): its file, the copies
the drawings have of its lists, and the lists' CSV and Excel files."""

import json
import sys
from pathlib import Path

import pytest
from PySide6.QtWidgets import QDialog, QFileDialog, QMessageBox
from pytestqt.qtbot import QtBot
from test_dependent_lists import categories, parts
from test_value_lists import cell, furnish, listed, material, pick, shown, values, woods
from ui_fakes import QuietUi

from arqstudiocad.budget_export import ExcelUnavailableError
from arqstudiocad.core import CadApplication, CadBlockData, CadDocument, CadListValue, CadValueList
from arqstudiocad.events import CommandMessage
from arqstudiocad.i18n import set_language
from arqstudiocad.ui.custom_lists_page import (
    ANOTHER,
    DRAWING,
    LIBRARY,
    MERGE,
    PARENT,
    REPLACE,
    TEXT,
    USES,
    CustomListsPage,
)
from arqstudiocad.ui.interface_settings_dialog import InterfaceSettingsDialog
from arqstudiocad.ui.main_window import MainWindow
from arqstudiocad.value_library import LIBRARY_FILE, ValueLibrary, load, save
from arqstudiocad.value_list_files import read_values, write_values
from arqstudiocad.value_lists import ListsDraft


@pytest.fixture
def document() -> CadDocument:
    made = CadApplication().create_document("Plano")
    furnish(made)
    return made


def shelf() -> list[CadValueList]:
    """A library: the parts, that depend on the categories, and the woods."""
    return [
        CadValueList(each.name, each.values, parent=each.parent, library=name)
        for each, name in ((categories(), "c"), (parts(), "p"), (woods(), "w"))
    ]


def pairs(each: CadValueList) -> list[tuple[str, str]]:
    return [(value.text, value.parent) for value in each.values]


# Its file


def test_the_library_is_kept_whole(tmp_path: Path) -> None:
    path = tmp_path / "new" / LIBRARY_FILE
    assert load(path) == ValueLibrary() and not path.exists()
    lists = shelf()
    lists[2] = CadValueList(
        "Maderas",
        [CadListValue("Cedro", "C1", "Tropical")],
        others=True,
        alphabetical=True,
        required=True,
        library="w",
    )
    save(ValueLibrary(lists), path)
    assert load(path).lists == lists
    assert not list(path.parent.glob("*.tmp"))


GOOD = {"id": "a", "name": "A", "values": [{"text": "x"}]}
ABOVE = {"id": "b", "name": "B", "values": [{"text": "y"}]}
#: The value of a list under one of ABOVE, and one that goes with any.
PLACED, COMMON = {"text": "x", "parent": "y"}, {"text": "X"}


@pytest.mark.parametrize(
    "contents",
    [
        "not json",
        "[]",
        json.dumps({"format": 2, "lists": []}),
        json.dumps({"format": 1}),
        json.dumps({"format": 1, "lists": [1]}),
        json.dumps({"format": 1, "lists": [{**GOOD, "values": ["x"]}]}),
        json.dumps({"format": 1, "lists": [{**GOOD, "name": ""}]}),
        json.dumps({"format": 1, "lists": [{**GOOD, "name": "A\nB"}]}),
        json.dumps({"format": 1, "lists": [{**GOOD, "name": "A" * 256}]}),
        json.dumps({"format": 1, "lists": [GOOD, {**GOOD, "id": "b", "name": "a"}]}),
        json.dumps({"format": 1, "lists": [GOOD, {**GOOD, "name": "B"}]}),
        json.dumps({"format": 1, "lists": [{**GOOD, "values": [{"text": ""}]}]}),
        json.dumps({"format": 1, "lists": [{**GOOD, "values": [{"text": "x"}, {"text": "X"}]}]}),
        json.dumps({"format": 1, "lists": [{**GOOD, "parent": "B"}]}),
        json.dumps({"format": 1, "lists": [{**GOOD, "parent": "A"}]}),
        json.dumps({"format": 1, "lists": [{**GOOD, "values": [{"text": "x", "parent": "y"}]}]}),
        *(
            json.dumps({"format": 1, "lists": [ABOVE, {**GOOD, "parent": "B", "values": twice}]})
            for twice in ([PLACED, PLACED], [PLACED, COMMON], [COMMON, PLACED])
        ),
    ],
)
def test_a_file_not_understood_is_kept_aside(tmp_path: Path, contents: str) -> None:
    path = tmp_path / LIBRARY_FILE
    path.write_text(contents, encoding="utf-8")
    library = load(path)
    assert library.lists == [] and not library.readable
    assert path.read_text(encoding="utf-8") == contents, "not touched"
    library.lists = shelf()
    save(library, path)
    aside = path.with_name("value_lists.unreadable.json")
    assert aside.read_text(encoding="utf-8") == contents
    assert load(path).lists == shelf()


def test_each_unreadable_file_is_kept(tmp_path: Path) -> None:
    path = tmp_path / LIBRARY_FILE
    for contents in ("one", "two"):
        path.write_text(contents, encoding="utf-8")
        save(load(path), path)
    kept = sorted(each.read_text(encoding="utf-8") for each in tmp_path.glob("*unreadable*"))
    assert kept == ["one", "two"]
    path.write_text("three", encoding="utf-8")
    library = load(path)
    path.unlink()
    save(library, path)
    assert load(path).readable, "gone meanwhile"


# The drawing's copies


def test_a_copy_behaves_as_the_librarys(document: CadDocument) -> None:
    kept = CadValueList("M", [], others=True, alphabetical=True, required=True, library="m")
    draft = ListsDraft(document, [kept])
    copy = draft.copy_to_drawing(draft.shelf[0])
    assert (copy.others, copy.alphabetical, copy.required) == (True, True, True)
    assert draft.duplicate(copy).library == "", "a list of its own"
    assert draft.duplicate(draft.shelf[0]).library not in ("", "m")


def test_a_field_copies_the_librarys_list_and_what_it_depends_on(document: CadDocument) -> None:
    draft = ListsDraft(document, shelf())
    kept = draft.shelf[1]
    copy = draft.assign(kept, "subcategory", True)
    assert [each.name for each in draft.drafts] == ["Categorías", "Partes"]
    assert copy is draft.drafts[1] and copy.parent is draft.drafts[0]
    assert copy.fields == ["subcategory"] and kept.fields == []
    assert not draft.library_changed and not draft.differs(copy)
    document.set_value_lists(draft.lists(), draft.changes())
    again = ListsDraft(document, shelf())
    assert [each.library for each in again.drafts] == ["c", "p"], "it remembers whose it is"
    assert again.copy_to_drawing(again.shelf[1]) is again.drafts[1], "not copied twice"
    assert not again.changed
    assert again.shelved(again.drafts[1]) is again.shelf[1]


def test_a_copy_that_differs_is_updated_only_when_asked(document: CadDocument) -> None:
    draft = ListsDraft(document, shelf())
    copy = draft.assign(draft.shelf[2], "material", True)
    kept = draft.shelf[2]
    draft.add_value(kept, "Pino")
    draft.edit_value(kept, 0, text="Melamina")
    assert draft.differs(copy) and not draft.differs(kept)
    assert draft.changes() == [], "the library's own change reaches no block"
    draft.take_library(copy)
    assert [value.text for value in copy.values] == ["Melamina", "Cedro", "Acero", "Pino"]
    assert not draft.differs(copy) and draft.changes() == [], "the blocks keep theirs"
    assert copy.fields == ["material"]
    # The other way.
    draft.add_value(copy, "Bambú")
    draft.give_library(copy)
    assert kept.values[-1].text == "Bambú" and draft.library_changed
    # A name of its own is no difference.
    draft.rename(copy, "Otra")
    assert not draft.differs(copy)


def test_updating_brings_the_values_it_belongs_to(document: CadDocument) -> None:
    draft = ListsDraft(document, shelf())
    copy = draft.assign(draft.shelf[1], "subcategory", True)
    draft.add_value(draft.shelf[0], "Luces")
    draft.add_value(draft.shelf[0], "Techos")
    draft.add_value(draft.shelf[1], "Lámpara", parent="Luces")
    above = copy.parent
    assert above is not None
    draft.add_value(above, "Muros")
    draft.take_library(copy)
    assert copy.values[-1].parent == "Luces"
    assert [value.text for value in above.values] == ["Muebles", "Carpintería", "Muros", "Luces"]
    document.set_value_lists(draft.lists(), draft.changes())
    # Taken for the list above, what others need there stays.
    assert draft.shelf[0].values[2].text == "Luces"
    draft.remove_value(draft.shelf[0], 2)
    assert draft.shelf[1].values[-1].text == "Otros", "gone with its category"
    draft.take_library(above)
    assert "Luces" in [value.text for value in above.values]


def test_a_drawings_list_goes_to_the_library(document: CadDocument) -> None:
    document.set_value_lists([categories(), parts()])
    draft = ListsDraft(document)
    kept = draft.copy_to_library(draft.drafts[1])
    assert [each.name for each in draft.shelf] == ["Categorías", "Partes"]
    assert kept.parent is draft.shelf[0] and kept.fields == []
    assert draft.copy_to_library(draft.drafts[1]) is kept
    ids = [each.library for each in draft.drafts]
    assert all(ids) and ids == [each.library for each in draft.shelf] and ids[0] != ids[1]
    assert pairs(draft.library_lists()[1]) == pairs(parts())


# The page


def test_the_page_shows_both_places(qtbot: QtBot, document: CadDocument) -> None:
    document.set_value_lists([categories()])
    page = shown(qtbot, document, library=shelf())
    assert listed(page) == (["Categorías"], ["Categorías", "Partes", "Materiales"])
    assert page.kept.buttons[DRAWING].isChecked() and not page.values.isColumnHidden(USES)
    pick(page, "Materiales", LIBRARY)
    assert page.kept.buttons[LIBRARY].isChecked() and page.values.isColumnHidden(USES)
    assert page.library() is None and page.value_lists() is None
    page.fields["material"].click()
    assert listed(page)[0] == ["Categorías", "Materiales"]
    assert page.kept.buttons[DRAWING].isChecked(), "the drawing's copy, shown"
    assert page.chosen is page.draft.drafts[1] and not page.differs.isVisible()
    pick(page, "Materiales", LIBRARY)
    assert page.fields["material"].isChecked(), "its copy has it"
    cell(page, 0, TEXT).setText("Melamina")
    kept = page.library()
    assert kept is not None and kept[2].values[0].text == "Melamina"
    pick(page, "Materiales")
    assert page.differs.isVisible()
    page.take_button.click()
    assert cell(page, 0, TEXT).text() == "Melamina" and not page.differs.isVisible()
    cell(page, 0, TEXT).setText("MDF")
    page.give_button.click()
    assert not page.differs.isVisible() and page.library() is None, "as it was"


def test_where_a_list_is_kept_is_chosen(qtbot: QtBot, document: CadDocument) -> None:
    document.set_value_lists([woods(), CadValueList("Libre", values("A"))])
    page = shown(qtbot, document, "material")
    page.kept.buttons[LIBRARY].click()
    assert listed(page) == (["Libre", "Materiales"], ["Materiales"]), "a field uses it: a copy"
    assert page.chosen is page.draft.shelf[0]
    pick(page, "Libre")
    page.kept.buttons[LIBRARY].click()
    assert listed(page) == (["Materiales"], ["Materiales", "Libre"]), "moved"
    page.kept.buttons[DRAWING].click()
    assert listed(page)[0] == ["Materiales", "Libre"]
    pick(page, "Libre", LIBRARY)
    page.new_button.click()
    assert listed(page)[1] == ["Materiales", "Libre", "New list"], "where the one chosen is"
    page.delete_button.click()
    page.delete_button.click()
    assert listed(page)[1] == ["Materiales"]


def test_a_list_others_depend_on_stays_when_kept_in_the_library(
    qtbot: QtBot, document: CadDocument
) -> None:
    free = CadValueList("Categorías", categories().values)
    document.set_value_lists([free, parts()])
    page = shown(qtbot, document)
    page.kept.buttons[LIBRARY].click()
    assert listed(page) == (["Categorías", "Partes"], ["Categorías"])
    assert page.draft.drafts[1].parent is page.draft.drafts[0]


def test_without_a_drawing_a_new_list_is_the_librarys(qtbot: QtBot) -> None:
    page = shown(qtbot, None)
    page.new_button.click()
    assert listed(page) == ([], ["New list"])


def test_without_a_drawing_there_is_the_library(qtbot: QtBot) -> None:
    page = shown(qtbot, None, library=shelf())
    assert page.places[DRAWING].isHidden() and listed(page)[1][0] == "Categorías"
    assert not page.kept.buttons[DRAWING].isEnabled()
    assert not page.fields["material"].isEnabled()
    page.new_button.click()
    page.add_button.click()
    assert page.value_lists() is None
    kept = page.library()
    assert kept is not None and kept[-1].library and len(kept[-1].values) == 1


# The window


def test_ok_saves_the_library_and_cancel_does_not(
    qtbot: QtBot, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    path = tmp_path / LIBRARY_FILE
    save(ValueLibrary(shelf()), path)
    window = MainWindow(library_file=path, ui=QuietUi())
    qtbot.addWidget(window)
    document = window.session.new_document()
    furnish(document)
    answer = QDialog.DialogCode.Rejected

    def run(dialog: InterfaceSettingsDialog) -> int:
        page = dialog.custom_lists
        assert page is not None
        pick(page, "Materiales", LIBRARY)
        page.add_button.click()
        page.fields["material"].click()
        return answer.value

    monkeypatch.setattr(InterfaceSettingsDialog, "exec", run)
    window.show_interface_settings("custom_lists")
    assert load(path).lists == shelf() and document.value_lists == []
    answer = QDialog.DialogCode.Accepted
    window.show_interface_settings("custom_lists")
    assert "New value" in [value.text for value in load(path).lists[2].values]
    assert [each.library for each in document.value_lists] == ["w"]
    assert material(document, "MESA") == "MDF"
    document.undo()
    assert document.value_lists == [] and len(load(path).lists[2].values) == 4, "not undone"
    said: list[str] = []
    window.session.bus.subscribe(CommandMessage, lambda event: said.append(event.text))

    def fail(*_args: object) -> None:
        raise OSError("full")

    monkeypatch.setattr("arqstudiocad.ui.main_window.save_library", fail)
    window.show_interface_settings("custom_lists")
    assert "Your library of lists was not saved: full" in said


def test_a_window_without_a_file_keeps_it_for_the_session(
    qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    window = MainWindow(ui=QuietUi())
    qtbot.addWidget(window)
    names: list[list[str]] = []

    def run(dialog: InterfaceSettingsDialog) -> int:
        page = dialog.custom_lists
        assert page is not None
        names.append(listed(page)[1])
        page.draft.add(library=True)
        return QDialog.DialogCode.Accepted.value

    monkeypatch.setattr(InterfaceSettingsDialog, "exec", run)
    window.show_interface_settings("custom_lists")
    window.show_interface_settings("custom_lists")
    assert names == [[], ["New list"]]


# CSV and Excel


@pytest.mark.parametrize("suffix", [".csv", ".xlsx", ".XLSX"])
@pytest.mark.parametrize("language", ["en", "es"])
def test_a_list_is_read_as_it_was_written(tmp_path: Path, suffix: str, language: str) -> None:
    set_language(language)
    path = tmp_path / f"Partes{suffix}"
    write_values(parts(), path)
    read = read_values(path)
    assert (read.name, read.values, read.repeated) == ("Partes", parts().values, 0)
    assert read.above.endswith("Categorías")
    assert suffix != ".csv" or path.read_bytes().startswith(b"\xef\xbb\xbf"), "for spreadsheets"
    odd = CadValueList("a/b", [CadListValue("=1+1", "007", 'Una; "dos", 3')])
    write_values(odd, path)
    read = read_values(path)
    assert (read.values, read.above) == (odd.values, "")


def test_a_value_goes_under_any_or_under_some(tmp_path: Path) -> None:
    path = tmp_path / "x.csv"
    path.write_text("A;;;X\nA\nB\nB;;;X\nA;;;Y\n", encoding="utf-8")
    read = read_values(path)
    assert [(v.text, v.parent) for v in read.values] == [("A", "X"), ("B", ""), ("A", "Y")]
    assert read.repeated == 2


def test_files_of_other_programs_are_read(tmp_path: Path) -> None:
    set_language("es")
    path = tmp_path / "Maderas.csv"
    path.write_bytes("Cedro,C1\r\n  Caoba  roja ,C2,Fina\r\n,\r\ncedro,C9\r\n".encode("cp1252"))
    read = read_values(path)
    assert read.values == [CadListValue("Cedro", "C1"), CadListValue("Caoba roja", "C2", "Fina")]
    assert read.repeated == 1, "a value once"
    path.write_bytes("Señal\tS\nCaña\t".encode("cp1252"))
    assert [value.text for value in read_values(path).values] == ["Señal", "Caña"]
    from openpyxl import Workbook

    book = Workbook()
    sheet = book.active
    assert sheet is not None
    for row in (["VALUE", "Code"], [1e16, 3.5], [None, "x"], ["A" * 300]):
        sheet.append(row)
    path = tmp_path / "n.xlsx"
    book.save(path)
    read = read_values(path)
    assert [(v.text, v.code) for v in read.values] == [
        ("10000000000000000", "3.5"),
        ("A" * 255, ""),
    ]


def test_what_cannot_be_read_says_why(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "x.csv"
    path.write_text("Value;Code\n", encoding="utf-8")
    with pytest.raises(ValueError, match="no values"):
        read_values(path)
    with pytest.raises(ValueError, match=r"not \.txt"):
        write_values(woods(), tmp_path / "x.txt")
    fake = tmp_path / "x.xlsx"
    fake.write_text("no", encoding="utf-8")
    with pytest.raises(ValueError, match="not an Excel workbook"):
        read_values(fake)
    monkeypatch.setitem(sys.modules, "openpyxl", None)
    for use in (lambda: read_values(fake), lambda: write_values(woods(), fake)):
        with pytest.raises(ExcelUnavailableError, match="Use CSV"):
            use()


# Import and Export


def importing(
    page: CustomListsPage, monkeypatch: pytest.MonkeyPatch, path: Path, how: str | None = None
) -> list[str]:
    """Imports ``path``, answering ``how``; the names it was asked about."""
    asked: list[str] = []

    def answer(name: str) -> str | None:
        asked.append(name)
        return how

    monkeypatch.setattr(page, "ask_import_path", lambda: path)
    monkeypatch.setattr(page, "ask_how", answer)
    page.import_button.click()
    return asked


def test_a_file_makes_a_list(
    qtbot: QtBot, document: CadDocument, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    document.set_value_lists([categories()])
    page = shown(qtbot, document)
    path = tmp_path / "Partes.csv"
    write_values(parts(), path)
    assert importing(page, monkeypatch, path) == []
    assert page.chosen is not None and page.chosen.parent is page.draft.drafts[0]
    assert page.chosen.values == parts().values and not page.values.isColumnHidden(PARENT)
    assert page.note.text() == "Values imported from Partes.csv: 6."
    pick(page, "Categorías")
    assert not page.note.isVisible()
    # Without the list above, each goes with any, and it is said.
    alone = shown(qtbot, CadApplication().create_document(""))
    importing(alone, monkeypatch, path)
    assert alone.chosen is not None and alone.chosen.parent is None
    assert [value.text for value in alone.chosen.values][-1] == "Otros"
    assert len(alone.chosen.values) == 5
    assert "with any: 5." in alone.note.text() and "Repeated" not in alone.note.text()
    path.write_text("a\nA\nb\n", encoding="utf-8")
    importing(alone, monkeypatch, path, REPLACE)
    assert alone.note.text() == "Values imported from Partes.csv: 2. Repeated, left out: 1."


def test_a_files_list_depends_on_the_one_it_names(
    qtbot: QtBot, document: CadDocument, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    other = CadValueList("Ambas", categories().values)
    document.set_value_lists([other, categories()])
    page = shown(qtbot, document)
    path = tmp_path / "Partes.csv"
    write_values(parts(), path)
    importing(page, monkeypatch, path)
    assert page.chosen is not None and page.chosen.parent is page.draft.drafts[1]
    page.delete_button.click()
    path.write_text("Value;Code;Description;Group\nMesas;;;Muebles\n", encoding="utf-8")
    importing(page, monkeypatch, path)
    assert page.chosen.parent is page.draft.drafts[0], "one that has them"


@pytest.mark.parametrize(
    ("how", "names", "texts"),
    [
        (MERGE, ["Materiales"], ["MDF", "Cedro", "Acero", "Pino"]),
        (REPLACE, ["Materiales"], ["cedro", "Pino"]),
        (ANOTHER, ["Materiales", "Materiales 2"], ["cedro", "Pino"]),
        (None, ["Materiales"], ["MDF", "Cedro", "Acero"]),
    ],
)
def test_a_name_that_is_there_is_asked(
    qtbot: QtBot,
    document: CadDocument,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    how: str | None,
    names: list[str],
    texts: list[str],
) -> None:
    document.set_value_lists([woods()])
    page = shown(qtbot, document)
    path = tmp_path / "materiales.csv"
    path.write_text("Value;Code\ncedro;C1\nPino;P1\n", encoding="utf-8")
    assert importing(page, monkeypatch, path, how) == ["Materiales"]
    assert [name.casefold() for name in listed(page)[0]] == [name.casefold() for name in names]
    assert page.chosen is not None
    assert [value.text for value in page.chosen.values] == texts
    codes = {value.text.casefold(): value.code for value in page.chosen.values}
    assert codes["cedro"] == ("C1" if how else "")
    assert page.draft.changes() == [], "the blocks keep theirs"


def test_the_three_ways_are_offered(
    qtbot: QtBot, document: CadDocument, monkeypatch: pytest.MonkeyPatch
) -> None:
    page = shown(qtbot, document)
    chosen = 0

    def run(box: QMessageBox) -> int:
        assert "called Materiales" in box.text()
        ways = ["Add what it lacks", "Replace its values", "Make another list"]
        shown_now = {button.text().replace("&", ""): button for button in box.buttons()}
        assert set(ways) < set(shown_now)
        name = ways[chosen] if chosen < 3 else next(iter(set(shown_now) - set(ways)))
        shown_now[name].click()
        return 0

    monkeypatch.setattr(QMessageBox, "exec", run)
    answers = []
    for chosen in range(4):  # noqa: B007 (the box reads it)
        answers.append(page.ask_how("Materiales"))
    assert answers == [MERGE, REPLACE, ANOTHER, None]


def test_a_list_is_exported(
    qtbot: QtBot, document: CadDocument, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    document.set_value_lists([woods()])
    page = shown(qtbot, document)
    comma = "CSV files (*.csv)"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_args: (str(tmp_path / "m"), comma))
    page.export_button.click()
    assert read_values(tmp_path / "m.csv").values == woods().values
    assert page.note.text() == "Values exported to m.csv: 3."
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_args: ("", ""))
    page.export_button.click()
    monkeypatch.setattr(page, "ask_export_path", lambda _name: tmp_path / "none" / "m.csv")
    page.export_button.click()
    assert "could not be exported" in page.note.text()
    monkeypatch.setattr(
        QFileDialog, "getOpenFileName", lambda *_args: (str(tmp_path / "z.csv"), "")
    )
    page.import_button.click()
    assert "z.csv could not be imported" in page.note.text()
    assert listed(page)[0] == ["Materiales"]


def test_a_value_of_the_block_stays_as_the_lists_change(document: CadDocument) -> None:
    """Update leaves out a value a block has: it stays, and is told."""
    draft = ListsDraft(document, shelf())
    copy = draft.assign(draft.shelf[2], "material", True)
    draft.remove_value(draft.shelf[2], 0)
    draft.take_library(copy)
    document.set_value_lists(draft.lists(), draft.changes())
    assert document.block_data("MESA") == CadBlockData(material="MDF")
    assert [value.text for value, _ in ListsDraft(document).outside(copy)] == ["MDF", "Tela"]
