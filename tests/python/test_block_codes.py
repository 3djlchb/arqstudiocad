"""A block's code (ADR 0027 D9): its mark in the drawing (P1), a main datum
beside its name, one block's only; kept when the budget data is cleared or
the block redefined; asked, shown, searched and never repeated by a copy."""

import pytest
from PySide6.QtWidgets import QFormLayout, QMessageBox
from pytestqt.qtbot import QtBot
from test_block_data_editors import drawing, ok
from test_block_data_properties import furnished as placed_blocks
from test_block_data_properties import rows
from test_blocks import Harness, dialog_harness
from test_blocks_palette import drawing_with_blocks, opened, shown
from test_panels import property_item
from ui_fakes import QuietUi

from arqstudiocad.commands import BlockDefinitionState, ClashChoice
from arqstudiocad.commands.blocks import copy_named
from arqstudiocad.commands.budget import clear_data_named
from arqstudiocad.core import CadBlockData, CadDocument, InvalidOperationError
from arqstudiocad.events import CommandMessage
from arqstudiocad.i18n import set_language
from arqstudiocad.ui.block_data_dialog import BlockDataDialog
from arqstudiocad.ui.block_definition_dialog import BlockDefinitionDialog
from arqstudiocad.ui.blocks_panel import budget_section, has_block_data
from arqstudiocad.ui.main_window import MainWindow


def code_of(document: CadDocument, name: str) -> str:
    data = document.block_data(name)
    return "" if data is None else data.code


def set_code(document: CadDocument, name: str, code: str) -> None:
    data = document.block_data(name) or CadBlockData()
    document.set_block_data(name, data.with_code(code))


def test_the_core_refuses_another_blocks_code() -> None:
    document = drawing()
    set_code(document, "MESA", "P1")
    steps = len(document.undo_history)
    with pytest.raises(InvalidOperationError, match="code p1 is already block MESA's"):
        document.set_block_data("SILLA", CadBlockData(code="p1"))
    assert code_of(document, "SILLA") == "" and len(document.undo_history) == steps
    data = document.block_data("MESA")
    assert data is not None and data.category == "Mobiliario", "with_code keeps the rest"


# The dialogs


def test_the_block_data_dialog_edits_the_code_first(qtbot: QtBot) -> None:
    document = drawing()
    set_code(document, "SILLA", "P1")
    dialog = BlockDataDialog(document, "MESA")
    qtbot.addWidget(dialog)
    first = dialog.fields.form.itemAt(0, QFormLayout.ItemRole.FieldRole)
    assert first is not None and first.widget() is dialog.code, "before Category"
    dialog.code.setText(" p1 ")
    assert not ok(dialog) and dialog.data() is None
    assert dialog.problem.text() == "Code p1 is already block SILLA's."
    dialog.code.setText(" P2 ")
    assert ok(dialog) and dialog.problem.text() == ""
    data = dialog.data()
    assert data is not None and data.code == "P2"
    dialog.clear_button.click()
    assert dialog.data() == CadBlockData(code="P2"), "the code is the block's own"
    own = BlockDataDialog(document, "SILLA")
    qtbot.addWidget(own)
    assert own.code.text() == "P1" and ok(own)


def definition(
    qtbot: QtBot, document: CadDocument, state: BlockDefinitionState
) -> BlockDefinitionDialog:
    dialog = BlockDefinitionDialog(document, state)
    qtbot.addWidget(dialog)
    return dialog


def test_block_definition_asks_the_code_beside_the_name(qtbot: QtBot) -> None:
    document = drawing()
    set_code(document, "SILLA", "P1")
    dialog = definition(qtbot, document, BlockDefinitionState(name="PUERTA", ids=(1,)))
    dialog.show()
    assert dialog.code.isVisible() and not dialog.data_toggle.isChecked(), "not folded with it"
    assert dialog.code.y() < dialog.name.y()
    focused = dialog.focusWidget()
    assert focused is not None and dialog.name in (focused, focused.parentWidget())
    dialog.code.setText("P1")
    assert (
        dialog.problem() == "Code P1 is already block SILLA's." and not dialog.ok_button.isEnabled()
    )
    assert dialog.state().data.code == "P1", "kept while it closes to pick"
    dialog.code.setText("P2")
    assert dialog.ok_button.isEnabled() and dialog.state().data == CadBlockData(code="P2")
    again = definition(qtbot, document, dialog.state())
    assert again.code.text() == "P2" and not again.data_toggle.isChecked(), "a code unfolds nothing"
    # With a cost typed wrong the data stays as it was, the code as typed.
    again.data_fields.cost.setText("x")
    again.code.setText("P3")
    assert again.state().data == CadBlockData(code="P3")


def test_a_block_redefined_shows_its_code_and_may_keep_it(qtbot: QtBot) -> None:
    document = drawing()
    set_code(document, "SILLA", "P1")
    dialog = definition(qtbot, document, BlockDefinitionState(ids=(1,)))
    assert dialog.code.placeholderText() == ""
    dialog.name.setCurrentText("silla")
    assert dialog.code.placeholderText() == "P1"
    dialog.code.setText("p1")
    assert dialog.problem() is None, "its own"
    dialog.name.setCurrentText("OTRA")
    assert dialog.problem() == "Code p1 is already block SILLA's."


def test_block_writes_the_code_and_a_redefined_block_keeps_what_is_not_given() -> None:
    door = CadBlockData(code="P1", category="Carpintería")
    h, ui = dialog_harness(("ok", {"name": "PUERTA", "data": door}))
    h.session.select(h.document, [h.a, h.b])
    h.run("BLOCK")
    assert h.document.block_data("PUERTA") == door and h.new_steps() == ["BLOCK"]

    def redefined(data: CadBlockData) -> CadBlockData | None:
        line, _ = h.document.add_line((0, 0), (3, 0))
        h.session.select(h.document, [line])
        ui.block_dialog.append(("ok", {"name": "PUERTA", "data": data}))
        h.run("BLOCK")
        return h.document.block_data("PUERTA")

    assert redefined(CadBlockData()) == door
    assert redefined(CadBlockData(code="P2")) == door.with_code("P2"), "its budget data stays"
    pine = CadBlockData(material="Pino")
    assert redefined(pine) == pine.with_code("P2"), "its code stays"


# The command line


def test_dash_blockdata_asks_the_code_until_it_is_free() -> None:
    h = Harness()
    for name, entity in (("MESA", h.a), ("SILLA", h.b)):
        h.document.create_block(name, (0, 0), [entity])
    set_code(h.document, "SILLA", "P1")
    h.run("-BLOCKDATA", "N", "MESA")
    assert h.prompt().text == "Code:"
    h.run("p1")
    assert h.messages()[-1] == "Code p1 is already block SILLA's."
    assert h.prompt().text == "Code:"
    h.run("P2")
    assert h.prompt().text == "Category:"
    h.run("", "", "", "", "", "", "", "")
    assert h.document.block_data("MESA") == CadBlockData(code="P2")


def test_clearing_the_budget_data_keeps_the_code() -> None:
    h = Harness(QuietUi())
    h.document.create_block("MESA", (0, 0), [h.a])
    h.document.set_block_data("MESA", CadBlockData(code="M1", type="Mesa"))
    h.runner.start(clear_data_named("MESA"))
    assert h.document.block_data("MESA") == CadBlockData(code="M1")
    assert not has_block_data(h.document, "MESA"), "nothing left to clear"
    assert budget_section(h.document, "MESA") is None
    h.runner.start(clear_data_named("MESA"))
    assert h.messages()[-1] == "MESA has no block data."


def other_drawing(h: Harness, code: str) -> CadDocument:
    """PUERTA, unlike the drawing's, holding a HOJA; both with codes."""
    source = h.session.app.create_document("Otro")
    leaf, _ = source.add_line((0, 0), (7, 0))
    inner, _ = source.create_block("HOJA", (0, 0), [leaf])
    source.create_block("PUERTA", (0, 0), [inner])
    source.set_block_data("PUERTA", CadBlockData(code=code, type="Batiente"))
    source.set_block_data("HOJA", CadBlockData(code="H1"))
    return source


def without_code(h: Harness) -> list[str]:
    return [m for m in h.messages() if "without its code" in m]


def test_a_copied_block_says_it_came_without_its_code() -> None:
    h = Harness(QuietUi())
    h.document.create_block("MESA", (0, 0), [h.a])
    set_code(h.document, "MESA", "p1")
    h.runner.start(copy_named("PUERTA", other_drawing(h, "P1")))
    assert h.document.block_data("PUERTA") == CadBlockData(type="Batiente")
    assert code_of(h.document, "HOJA") == "H1"
    assert without_code(h) == ["PUERTA came without its code: P1 is already block MESA's."]
    # Nothing to say when it is free.
    free = Harness(QuietUi())
    free.runner.start(copy_named("PUERTA", other_drawing(free, "P1")))
    assert code_of(free.document, "PUERTA") == "P1" and without_code(free) == []


def test_a_clashing_block_copied_says_it_by_the_name_it_has_here() -> None:
    def clashing(choice: ClashChoice) -> Harness:
        ui = QuietUi()
        ui.clash_answer = {"PUERTA": choice}
        h = Harness(ui)
        h.document.create_block("Puerta", (0, 0), [h.a])
        h.document.create_block("MESA", (0, 0), [h.b])
        set_code(h.document, "Puerta", "P9")
        set_code(h.document, "MESA", "P1")
        h.runner.start(copy_named("PUERTA", other_drawing(h, "P1")))
        return h

    renamed = clashing(ClashChoice("rename", "PUERTA_2"))
    assert without_code(renamed) == ["PUERTA_2 came without its code: P1 is already block MESA's."]
    redefined = clashing(ClashChoice("redefine"))
    assert without_code(redefined) == ["Puerta came without its code: P1 is already block MESA's."]
    assert code_of(redefined.document, "Puerta") == "P9", "its own stays"
    kept = clashing(ClashChoice("keep"))
    assert without_code(kept) == [], "nothing came"


# The palettes


@pytest.fixture
def window(qtbot: QtBot) -> MainWindow:
    ui = QuietUi()
    w = MainWindow(ui=ui)
    ui.panel_for = w.show_panel
    qtbot.addWidget(w)
    w.resize(1100, 700)
    w.show()
    qtbot.waitExposed(w)
    return w


def test_properties_clears_the_budget_data_and_keeps_the_code(
    window: MainWindow, monkeypatch: pytest.MonkeyPatch
) -> None:
    document, placed = placed_blocks(window)
    set_code(document, "MESA", "M1")
    window.session.select(document, [placed[0]])
    monkeypatch.setattr(QMessageBox, "exec", lambda _box: QMessageBox.StandardButton.Yes.value)
    grid = window.properties_panel.grid
    grid.tree.itemDoubleClicked.emit(property_item(window, "Clear block data"), 1)
    assert document.block_data("MESA") == CadBlockData(code="M1")
    assert rows(window)["Code"] == "M1" and "Clear block data" not in rows(window)


def test_properties_edits_the_code_and_says_when_it_is_taken(window: MainWindow) -> None:
    document, placed = placed_blocks(window)
    window.session.edit(document, lambda d: d.set_block_data("SILLA", CadBlockData(code="S1")))
    window.session.select(document, [placed[0]])
    property_item(window, "Code").setText(1, " M1 ")
    data = document.block_data("MESA")
    assert data is not None and (data.code, data.type) == ("M1", "Mesa")
    said: list[str] = []
    window.session.bus.subscribe(CommandMessage, lambda e: said.append(e.text))
    property_item(window, "Code").setText(1, "s1")
    assert "Code s1 is already block SILLA's." in said
    assert code_of(document, "MESA") == "M1" and rows(window)["Code"] == "M1"
    property_item(window, "Type").setText(1, "Comedor")
    assert code_of(document, "MESA") == "M1", "the others leave it"
    window.session.clear_selection(document)
    window.session.select(document, [placed[1]])
    assert "Clear block data" not in rows(window), "only a code: nothing to clear"


def test_the_blocks_palette_shows_and_finds_the_code(window: MainWindow) -> None:
    panel = opened(window)
    document = drawing_with_blocks(window, "Mesa", "Puerta principal", "Silla")
    window.session.edit(
        document, lambda d: d.set_block_data("Puerta principal", CadBlockData(code="P1"))
    )
    panel.select("Puerta principal")
    [(title, details)] = panel.details.sections()
    assert title == "Selected block"
    assert list(details)[:2] == [("Code", "P1"), ("Name", "Puerta principal")]
    panel.search.setText("p1")
    assert shown(window) == ["Puerta principal"]
    panel.search.setText("si")
    assert shown(window) == ["Silla"]
    panel.select("Silla")
    assert dict(panel.details.sections()[0][1]).get("Code") is None


def test_the_code_in_spanish(qtbot: QtBot) -> None:
    try:
        set_language("es")
        document = drawing()
        set_code(document, "SILLA", "P1")
        dialog = definition(qtbot, document, BlockDefinitionState(name="MESA", ids=(1,)))
        dialog.code.setText("P1")
        assert dialog.problem() == "El código P1 ya es del bloque SILLA."
    finally:
        set_language("en")
