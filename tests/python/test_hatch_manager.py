"""The hatch manager's pages of the colors and the gradients, and the user's
own (ADR 0070 D2, delivery 4c)."""

import json
import logging
import math
from collections.abc import Callable
from pathlib import Path

import pytest
from PySide6.QtCore import QEvent, QPoint, Qt
from PySide6.QtGui import QColor, QFocusEvent, QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QPushButton
from pytestqt.qtbot import QtBot
from ui_fakes import QuietUi

from arqstudiocad import fill_library
from arqstudiocad.core import CadApplication, CadColor, CadDocument
from arqstudiocad.fill_library import FILLS_FILE, FillLibrary, clean_name, free_name, load, save
from arqstudiocad.hatch_patterns import bundled_patterns
from arqstudiocad.hatch_settings import GradientFill, HatchSettings, SolidFill
from arqstudiocad.i18n import set_language
from arqstudiocad.pattern_drafts import PatternDraft
from arqstudiocad.ui import color_books, color_picker, hatch_fills_page
from arqstudiocad.ui.color_picker import BOOKS, ColorPickerDialog
from arqstudiocad.ui.hatch_fills import filled, gradient_fills, solid_fills
from arqstudiocad.ui.hatch_fills_page import FillPage, GradientsPage, SolidsPage
from arqstudiocad.ui.hatch_manager import GRADIENTS, PATTERNS, SOLIDS, HatchManager
from arqstudiocad.ui.main_window import MainWindow
from arqstudiocad.ui.pattern_texts import ALL, BUNDLED, MINE

RED, BLUE = CadColor.from_index(1), CadColor.from_index(5)
BRICK, SKY = CadColor.from_rgb(169, 82, 58), CadColor.from_rgb(167, 205, 230)
OWN_BRICK = SolidFill("Brick wall", BRICK)
DUSK = GradientFill("Dusk", "SPHERICAL", (SKY, BLUE), math.radians(30), False)


# The user's file.


def test_the_library_is_kept_and_read(tmp_path: Path) -> None:
    path = tmp_path / "new" / FILLS_FILE
    assert load(path) == FillLibrary()
    mine = FillLibrary([OWN_BRICK, SolidFill("Año", RED)], [DUSK])
    save(mine, path)
    assert load(path) == mine and mine.readable
    assert json.loads(path.read_text(encoding="utf-8"))["solids"][1] == {
        "name": "Año",
        "color": {"index": 1},
    }


GOOD = {"name": "Good", "color": {"index": 3}}
GRADIENT = {
    "name": "G",
    "figure": "LINEAR",
    "colors": [{"index": 1}, {"rgb": [1, 2, 3]}],
    "angle": 0.5,
    "centered": True,
}


@pytest.mark.parametrize(
    "wrong",
    [
        {"solids": [GOOD, {"name": "good", "color": {"index": 4}}]},
        {"solids": [GOOD, {"name": "B", "color": {"index": 0}}]},
        {"solids": [GOOD, {"name": "B", "color": {"rgb": [1, 2, 256]}}]},
        {"solids": [GOOD, {"name": "B", "color": {"rgb": [1, 2]}}]},
        {"solids": [GOOD, {"name": " B", "color": {"index": 1}}]},
        {"solids": [GOOD, {"name": "", "color": {"index": 1}}]},
        {"solids": [GOOD, {"color": {"index": 1}}]},
        {"solids": [GOOD, 7]},
        {"solids": [GOOD], "gradients": 7},
        {"solids": [GOOD], "gradients": [GRADIENT | {"figure": "SQUARE"}]},
        {"solids": [GOOD], "gradients": [GRADIENT | {"angle": float("inf")}]},
        {"solids": [GOOD], "gradients": [GRADIENT | {"centered": 1}]},
        {"solids": [GOOD], "gradients": [GRADIENT | {"colors": [{"index": 1}]}]},
    ],
)
def test_what_is_right_is_taken_and_the_file_kept_aside(
    tmp_path: Path, wrong: dict[str, object], caplog: pytest.LogCaptureFixture
) -> None:
    path = tmp_path / FILLS_FILE
    text = json.dumps({"format": 1, **wrong})
    path.write_text(text)
    with caplog.at_level(logging.WARNING):
        library = load(path)
    assert "wrong" in caplog.text and not library.readable
    assert library.solids == [SolidFill("Good", CadColor.from_index(3))]
    assert library.gradients == []
    save(library, path)
    assert (tmp_path / "hatch_fills.unreadable.json").read_text() == text
    assert load(path).readable
    save(library, path)
    assert len(list(tmp_path.iterdir())) == 2, "aside once"


@pytest.mark.parametrize("text", ["", "[]", '{"format": 2}', "\xff"])
def test_a_file_of_something_else_is_not_lost(tmp_path: Path, text: str) -> None:
    path = tmp_path / FILLS_FILE
    path.write_bytes(text.encode("latin-1"))
    library = load(path)
    assert library == FillLibrary(readable=False)
    save(library, path)
    assert (tmp_path / "hatch_fills.unreadable.json").exists()


def test_names() -> None:
    assert clean_name("  Light \t brick\n") == "Light brick"
    assert clean_name("a\u200bb") == "ab"
    assert clean_name("x" * 80) == "x" * 60
    assert free_name("A", []) == "A" and free_name("a", ["A", "a (2)"]) == "a (3)"
    assert free_name("x" * 60, ["x" * 60]) == "x" * 56 + " (2)"


# What a hatch has.


def test_settings_know_what_they_are_filled_with() -> None:
    settings = HatchSettings()
    settings.fill_with(DUSK)
    kinds = [settings.kind]
    assert settings.is_with(DUSK)
    fills = gradient_fills([DUSK])
    assert filled(fills, settings) is fills[-1]
    settings.angle += math.tau
    assert settings.is_with(DUSK), "all the way around"
    settings.angle += 0.001
    assert filled(fills, settings) is fills[3], "the bundled one it was made from"
    settings.fill_with(OWN_BRICK)
    kinds.append(settings.kind)
    assert kinds == ["gradient", "solid"]
    fills = solid_fills([None, BRICK, BRICK, RED], [OWN_BRICK])
    assert len(fills) == 4 and filled(fills, settings) is fills[-1], "the user's before"
    settings.kind = "lines"
    assert filled(fills, settings) is None


# The pages.


class Shelf:
    """Where a page keeps the user's."""

    def __init__(self) -> None:
        self.kept: list[list[str]] = []
        self.full = False

    def keep(self, fills: list[SolidFill] | list[GradientFill]) -> None:
        if self.full:
            raise OSError("no room")
        self.kept.append([each.name for each in fills])


@pytest.fixture
def shelf() -> Shelf:
    return Shelf()


@pytest.fixture
def document() -> CadDocument:
    return CadApplication().create_document("A")


@pytest.fixture
def solids(qtbot: QtBot, shelf: Shelf, document: CadDocument) -> SolidsPage:
    page = SolidsPage(HatchSettings(), [OWN_BRICK], shelf.keep, document)
    qtbot.addWidget(page)
    return page


@pytest.fixture
def gradients(qtbot: QtBot, shelf: Shelf, document: CadDocument) -> GradientsPage:
    page = GradientsPage(HatchSettings(), [DUSK], shelf.keep, document)
    qtbot.addWidget(page)
    return page


type Page = FillPage[SolidFill] | FillPage[GradientFill]


def names(page: Page) -> list[str]:
    return [page.gallery.item(row).text() for row in range(page.gallery.count())]


def chosen(page: Page) -> str | None:
    item = page.gallery.currentItem()
    return None if item is None else item.text()


def pick(page: Page, name: str) -> None:
    page.gallery.setCurrentRow(names(page).index(name))


def saved(page: Page, name: str) -> None:
    page.name.setText(name)
    page.keep_button.click()


def test_the_groups_and_the_search(solids: SolidsPage) -> None:
    count = {key: row.text(1) for key, row in solids.groups.rows.items()}
    assert count == {ALL: "10", BUNDLED: "9", MINE: "1"}
    solids.groups.choose(MINE)
    assert names(solids) == ["Brick wall"] and solids.count.text() == "1 of 10"
    solids.search.setText("gray")
    assert solids.gallery.isHidden() and not solids.nothing.isHidden()
    assert solids.groups.rows[BUNDLED].text(1) == "2"
    solids.groups.choose(ALL)
    assert names(solids) == ["Dark gray", "Light gray"] and solids.nothing.isHidden()


def test_it_opens_with_what_the_hatch_has(solids: SolidsPage) -> None:
    assert (solids.title.text(), chosen(solids)) == ("Current color", None)
    assert solids.about.text() == "The drawing's current color."
    solids.change(color=CadColor.by_layer())
    assert (solids.title.text(), chosen(solids)) == ("ByLayer", None)
    solids.change(color=CadColor.by_block())
    assert "block" in solids.about.text()
    solids.change(color=BRICK)
    assert (solids.title.text(), chosen(solids)) == ("Brick wall", "Brick wall")
    solids.change(color=SKY)
    assert (solids.title.text(), chosen(solids)) == ("Not saved", None)


def test_the_focus_chooses_nothing(solids: SolidsPage) -> None:
    solids.show()
    event = QFocusEvent(QEvent.Type.FocusIn, Qt.FocusReason.OtherFocusReason)
    QApplication.sendEvent(solids.gallery, event)
    assert solids.settings.color is None and chosen(solids) is None
    pick(solids, "Blue")
    QApplication.sendEvent(solids.gallery, event)
    assert chosen(solids) == "Blue"


def test_a_color_is_taken_changed_and_saved(solids: SolidsPage, shelf: Shelf) -> None:
    pick(solids, "Red")
    assert solids.settings.color == RED and solids.code.text() == "#ff0000"
    assert solids.name.text() == "" and not solids.delete_button.isEnabled()
    solids.color.picked.emit(SKY)
    assert solids.code.text() == "#a7cde6" and solids.color.text() == "167,205,230"
    solids.groups.choose(BUNDLED)
    solids.search.setText("re")
    saved(solids, "  Sky ")
    assert shelf.kept == [["Brick wall", "Sky"]] and solids.mine[-1] == SolidFill("Sky", SKY)
    assert chosen(solids) == "Sky" == solids.title.text(), "it is seen"
    assert solids.note.text() == "Sky saved with yours."
    # Changed: the name stays, to save it over.
    assert not solids.keep_button.isEnabled(), "nothing changed yet"
    solids.change(color=BLUE)
    assert solids.name.text() == "Sky" and solids.keep_button.text() == "Save the changes"
    solids.keep_button.click()
    assert solids.mine == [OWN_BRICK, SolidFill("Sky", BLUE)]
    # The same color under two names: the one just saved is the one chosen.
    saved(solids, "Sea")
    assert solids.title.text() == solids.name.text() == "Sea"


def test_a_color_is_typed_by_its_code(solids: SolidsPage) -> None:
    for text, color in (("#a9523a", BRICK), (" A7CDE6", SKY)):
        solids.code.setText(text)
        solids.code.textEdited.emit(text)
        assert solids.settings.color == color and not solids.code.styleSheet()
    for text in ("#a952", "#12 34 56", "red", ""):
        solids.code.setText(text)
        solids.code.textEdited.emit(text)
        assert solids.settings.color == SKY and "border-color" in solids.code.styleSheet()
    solids.code.editingFinished.emit()
    assert solids.code.text() == "#a7cde6" and not solids.code.styleSheet()


def test_the_code_being_typed_is_left_as_it_is(solids: SolidsPage, qtbot: QtBot) -> None:
    solids.show()
    solids.activateWindow()
    solids.code.setFocus()
    qtbot.waitUntil(solids.code.hasFocus)
    solids.code.selectAll()
    QTest.keyClicks(solids.code, "A7CDE6")
    assert solids.settings.color == SKY and solids.code.text() == "A7CDE6"
    QTest.keyClick(solids.code, Qt.Key.Key_Return)
    assert solids.code.text() == "#a7cde6"


@pytest.mark.parametrize("name", ["red", "ByLayer", "Current color", "BYBLOCK"])
def test_a_bundled_name_is_not_for_the_users(solids: SolidsPage, shelf: Shelf, name: str) -> None:
    saved(solids, name)
    assert solids.error.text() == "That name is a bundled one's."
    assert not solids.error.isHidden() and shelf.kept == []
    solids.name.setText("Other")
    assert solids.error.isHidden()


def test_a_name_is_needed(solids: SolidsPage, shelf: Shelf) -> None:
    saved(solids, "  ")
    assert solids.error.text() == "Type a name to save it." and shelf.kept == []


def test_one_is_deleted_and_brought_back(solids: SolidsPage, shelf: Shelf) -> None:
    heard: list[bool] = []
    solids.changed.connect(lambda: heard.append(True))
    pick(solids, "Brick wall")
    solids.delete_button.click()
    assert solids.mine == [] and shelf.kept == [[]] and names(solids)[-1] == "Light gray"
    assert solids.title.text() == "Not saved" and solids.settings.color == BRICK
    assert not solids.undo_link.isHidden() and not solids.export_button.isEnabled()
    solids.undo_link.linkActivated.emit("undo")
    assert solids.mine == [OWN_BRICK] and chosen(solids) == "Brick wall" == solids.name.text()
    assert solids.undo_link.isHidden() and heard == [True] * 2
    solids.undo()
    assert shelf.kept == [[], ["Brick wall"]], "there is no more to undo"


def test_nothing_changes_when_they_cannot_be_kept(
    solids: SolidsPage, shelf: Shelf, monkeypatch: pytest.MonkeyPatch
) -> None:
    warned: list[str] = []
    monkeypatch.setattr(solids, "_warn", warned.append)
    shelf.full = True
    saved(solids, "Sky")
    assert warned == ["What is yours was not saved: no room"]
    assert solids.mine == [OWN_BRICK] and solids.undo_link.isHidden()
    shelf.full = False
    solids.keep()
    shelf.full = True
    solids.undo()
    assert len(solids.mine) == 2 and len(warned) == 2
    shelf.full = False
    solids.undo()
    assert solids.mine == [OWN_BRICK]


def test_a_gradient_is_taken_changed_and_saved(gradients: GradientsPage) -> None:
    pick(gradients, "Dusk")
    settings = gradients.settings
    assert (settings.gradient, settings.colors, settings.centered) == (
        "SPHERICAL",
        (SKY, BLUE),
        False,
    )
    assert gradients.angle.lineEdit().text() == "30" and not gradients.centered.isChecked()
    assert gradients.figure.currentText() == "Spherical" and gradients.name.text() == "Dusk"
    # A bundled one is a figure: the colors stay.
    pick(gradients, "Curved")
    assert settings.gradient == "CURVED" and settings.colors == (SKY, BLUE)
    assert gradients.name.text() == ""
    first, second = gradients.colors
    first.picked.emit(RED)
    second.picked.emit(BRICK)
    gradients.centered.click()
    at = gradients.figure.findText("Inverted curved")
    gradients.figure.setCurrentIndex(at)
    gradients.figure.activated.emit(at)
    box = gradients.angle.lineEdit()
    for text in ("-90", "x"):  # what is no angle changes nothing
        box.setText(text)
        box.textEdited.emit(text)
    saved(gradients, "Mine")
    assert gradients.mine[-1] == GradientFill(
        "Mine", "INVCURVED", (RED, BRICK), math.radians(270), True
    )
    assert chosen(gradients) == "Mine" and gradients.angle.lineEdit().text() == "270"


def test_the_pictures(gradients: GradientsPage, solids: SolidsPage) -> None:
    def seen(page: Page) -> QImage:
        return page.picture.grab().toImage()

    pick(solids, "Red")
    assert seen(solids).pixelColor(100, 100) == QColor(255, 0, 0)
    settings = gradients.settings
    settings.gradient, settings.colors, settings.centered = "LINEAR", (RED, BLUE), True
    settings.angle = math.pi / 2
    gradients.change()
    image = seen(gradients)
    top, bottom = image.pixelColor(100, 3), image.pixelColor(100, image.height() - 4)
    assert bottom.red() > 240 > 20 > bottom.blue() and top.blue() > 240 > 20 > top.red()


# Files.


def test_they_go_to_another_computer(
    solids: SolidsPage,
    gradients: GradientsPage,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    path = tmp_path / "mine.json"
    monkeypatch.setattr(FillPage, "ask_export_path", lambda _self: path)
    monkeypatch.setattr(FillPage, "ask_import_path", lambda _self: path)
    warned: list[str] = []
    monkeypatch.setattr(FillPage, "_warn", lambda _self, text: warned.append(text))
    solids.export_button.click()
    assert fill_library.read(path) == FillLibrary([OWN_BRICK])
    assert solids.note.text() == "Exported to mine.json: 1."
    solids.import_button.click()
    assert solids.note.text() == "You have all those of mine.json already."
    assert solids.mine == [OWN_BRICK]
    gradients.import_button.click()
    assert warned == ["mine.json has nothing for this page."]
    gradients.export_button.click()
    assert fill_library.read(path) == FillLibrary([], [DUSK])
    # Names already there get another.
    others = [SolidFill("Red", SKY), SolidFill("BRICK WALL", BLUE)]
    fill_library.write(others, [], path)
    solids.import_button.click()
    assert [each.name for each in solids.mine] == ["Brick wall", "Red (2)", "BRICK WALL (2)"]
    assert solids.note.text() == "Imported from mine.json: 2."
    solids.undo()
    assert solids.mine == [OWN_BRICK]


def test_a_file_that_cannot_be_used_is_told(
    solids: SolidsPage, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    warned: list[str] = []
    monkeypatch.setattr(solids, "_warn", warned.append)
    bad = tmp_path / "bad.json"
    bad.write_text("no")
    for path in (bad, tmp_path / "none.json", None):
        monkeypatch.setattr(solids, "ask_import_path", lambda path=path: path)
        solids.import_fills()
    assert warned[0] == "bad.json has nothing for this page."
    assert warned[1].startswith("none.json could not be imported:") and len(warned) == 2
    for path in (tmp_path / "no" / "a.json", None):
        monkeypatch.setattr(solids, "ask_export_path", lambda path=path: path)
        solids.export_fills()
    assert warned[2].startswith("a.json could not be exported:") and len(warned) == 3


# The manager.


def manager(
    qtbot: QtBot,
    document: CadDocument | None,
    settings: HatchSettings | None = None,
    draft: PatternDraft | None = None,
    keep: Callable[[list[SolidFill], list[GradientFill]], None] = lambda *_mine: None,
) -> HatchManager:
    made = HatchManager(
        bundled_patterns(),
        [],
        [],
        lambda _patterns: None,
        FillLibrary([OWN_BRICK], [DUSK]),
        keep,
        document,
        settings,
        draft,
    )
    qtbot.addWidget(made)
    return made


def test_it_opens_at_the_kind_of_the_hatch(qtbot: QtBot, document: CadDocument) -> None:
    dialog = manager(qtbot, document)
    texts = [dialog.tabs.tabText(at) for at in range(3)]
    assert texts == ["Solids (10)", "Gradients (10)", f"Patterns ({len(bundled_patterns())})"]
    assert dialog.tabs.currentIndex() == PATTERNS == dialog.pages.currentIndex()
    assert dialog.patterns.hatch_button.text() == "Hatch with this one"
    pattern = bundled_patterns()[7]
    for kind, at in (("solid", SOLIDS), ("gradient", GRADIENTS), ("lines", PATTERNS)):
        settings = HatchSettings(kind=kind, pattern=pattern)  # type: ignore[arg-type]
        dialog = manager(qtbot, document, settings)
        assert dialog.tabs.currentIndex() == at == dialog.pages.currentIndex(), kind
        assert dialog.patterns.gallery.pattern() == pattern
        for page in (dialog.solids, dialog.gradients, dialog.patterns):
            assert page.hatch_button.text() == "Use in the hatch"
    # Going on with a pattern being made.
    settings = HatchSettings(kind="solid")
    dialog = manager(qtbot, document, settings, PatternDraft("A"))
    assert dialog.tabs.currentIndex() == PATTERNS


def test_it_closes_with_what_is_chosen_and_leaves_the_hatch(
    qtbot: QtBot, document: CadDocument
) -> None:
    settings = HatchSettings(kind="solid")
    dialog = manager(qtbot, document, settings)
    dialog.show()
    assert dialog.focusWidget() is dialog.solids.gallery
    dialog.solids.hatch_button.click()
    assert dialog.filling == SolidFill("", document.current_color), "ByLayer stays so"
    assert not dialog.isVisible()
    dialog = manager(qtbot, document, settings)
    dialog.tabs.setCurrentIndex(GRADIENTS)
    pick(dialog.gradients, "Dusk")
    dialog.gradients.gallery.itemDoubleClicked.emit(dialog.gradients.gallery.currentItem())
    assert dialog.filling == GradientFill("", DUSK.figure, DUSK.colors, DUSK.angle, DUSK.centered)
    assert settings == HatchSettings(kind="solid"), "the hatch's own are not touched"
    dialog = manager(qtbot, document, settings)
    pick(dialog.solids, "Blue")
    dialog.solids.close_button.click()
    assert dialog.filling is None and dialog.result() == HatchManager.DialogCode.Accepted
    dialog = manager(qtbot, None)
    assert not dialog.solids.hatch_button.isEnabled(), "there is no drawing"
    dialog.solids.hatch()
    assert dialog.filling is None


def test_each_page_keeps_the_others_too(qtbot: QtBot, document: CadDocument) -> None:
    kept: list[tuple[list[str], list[str]]] = []

    def keep(solids: list[SolidFill], gradients: list[GradientFill]) -> None:
        kept.append(([s.name for s in solids], [g.name for g in gradients]))

    dialog = manager(qtbot, document, keep=keep)
    pick(dialog.solids, "Red")
    saved(dialog.solids, "Door")
    saved(dialog.gradients, "Sky")
    pick(dialog.solids, "Brick wall")
    dialog.solids.delete()
    assert kept == [
        (["Brick wall", "Door"], ["Dusk"]),
        (["Brick wall", "Door"], ["Dusk", "Sky"]),
        (["Door"], ["Dusk", "Sky"]),
    ]
    assert dialog.tabs.tabText(GRADIENTS) == "Gradients (11)"
    dialog.patterns._change([bundled_patterns()[0]], None, "")
    assert dialog.tabs.tabText(PATTERNS) == f"Patterns ({len(bundled_patterns()) + 1})"


def test_no_button_closes_it_with_enter(qtbot: QtBot, document: CadDocument) -> None:
    dialog = manager(qtbot, document)
    assert not any(b.autoDefault() or b.isDefault() for b in dialog.findChildren(QPushButton))


# The window, and the color selector.


@pytest.fixture
def file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(color_books, "_own_file", None)
    path = tmp_path / FILLS_FILE
    save(FillLibrary([OWN_BRICK], [DUSK]), path)
    return path


def test_the_window_keeps_them_in_their_file(
    qtbot: QtBot, file: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    window = MainWindow(fills_file=file, ui=QuietUi())
    qtbot.addWidget(window)

    def run(asks: HatchManager) -> int:
        saved(asks.solids, "Paper")
        return 0

    monkeypatch.setattr(HatchManager, "exec", run)
    assert window.show_hatch_patterns() is True, "without a drawing"
    assert [s.name for s in load(file).solids] == ["Brick wall", "Paper"]
    assert load(file).gradients == [DUSK]
    # Another window of the application changed them.
    save(FillLibrary([SolidFill("Other", RED)]), file)
    window.show_hatch_patterns()
    assert [s.name for s in load(file).solids] == ["Other", "Paper"]


def test_a_file_with_something_wrong_is_kept_aside_once(
    qtbot: QtBot, file: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    file.write_text("no")
    window = MainWindow(fills_file=file, ui=QuietUi())
    qtbot.addWidget(window)

    def run(asks: HatchManager) -> int:
        for name in ("Paper", "Card"):
            saved(asks.solids, name)
        return 0

    monkeypatch.setattr(HatchManager, "exec", run)
    window.show_hatch_patterns()
    assert len(load(file).solids) == 2 and len(list(file.parent.iterdir())) == 2


def test_without_a_file_they_last_as_the_window(
    qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    window = MainWindow(ui=QuietUi())
    qtbot.addWidget(window)
    seen: list[int] = []

    def run(asks: HatchManager) -> int:
        seen.append(len(asks.solids.mine))
        saved(asks.solids, "Paper")
        return 0

    monkeypatch.setattr(HatchManager, "exec", run)
    window.show_hatch_patterns()
    window.show_hatch_patterns()
    assert seen == [0, 1]


def test_a_book_of_the_selector_has_the_users(
    qtbot: QtBot, file: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(color_picker, "_recent_colors", [])
    picker = ColorPickerDialog()
    qtbot.addWidget(picker)
    picker.tabs.setCurrentIndex(BOOKS)
    picker.book.setCurrentIndex(picker.book.findText("Mine"))
    assert not picker.grid.swatches
    assert "Hatch Manager" in picker._nothing.text()
    picker.tabs.setCurrentIndex(0)
    assert picker._nothing.text() == "No recent colors"
    picker.tabs.setCurrentIndex(BOOKS)
    window = MainWindow(fills_file=file, ui=QuietUi())
    qtbot.addWidget(window)
    picker._refill()
    assert [(each.name, each.color) for each in picker.grid.swatches] == [("Brick wall", BRICK)]
    picker.search.setText("sky")
    assert picker._nothing.text() == "No colors match your search."


def test_the_color_button_asks_for_any(solids: SolidsPage, monkeypatch: pytest.MonkeyPatch) -> None:
    asked: list[CadColor] = []

    def ask(_parent: object, now: CadColor, _document: object) -> CadColor | None:
        asked.append(now)
        return SKY if len(asked) == 1 else None

    monkeypatch.setattr(hatch_fills_page, "pick_color", ask)
    pick(solids, "Red")
    QTest.mouseClick(solids.color, Qt.MouseButton.LeftButton, pos=QPoint(5, 5))
    QTest.mouseClick(solids.color, Qt.MouseButton.LeftButton, pos=QPoint(5, 5))
    assert asked == [RED, SKY] and solids.settings.color == SKY


def test_it_is_in_spanish(qtbot: QtBot, document: CadDocument) -> None:
    set_language("es")
    try:
        dialog = manager(qtbot, document)
        assert dialog.windowTitle() == "Administrador de sombreados"
        assert dialog.tabs.tabText(SOLIDS) == "Sólidos (10)"
        saved(dialog.solids, "rojo")
        assert dialog.solids.error.text() == "Ese nombre es de uno de serie."
    finally:
        set_language("en")
