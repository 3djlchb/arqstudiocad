"""The Dimension Style Manager (DIMSTYLE, ADR 0059 deliveries 8a and 8b):
the core's dimension styles, the manager, its New and Modify through the
five tabs, and the Dimensions groups' style list, Associative switch and
gear, in Annotate and in Home."""

from collections.abc import Mapping
from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from pytestqt.qtbot import QtBot
from ribbon_groups import ribbon_groups
from test_commands import FakeUi, harness
from test_workspaces import make_window, ribbon

from arqstudiocad.core import CadApplication, CadChangeSet, CadDocument
from arqstudiocad.events import CommandCancelled
from arqstudiocad.ui.command_icons import SMALL_ICON, command_icon
from arqstudiocad.ui.dimension_styles_dialog import (
    DimensionStylesDialog,
    NewDimensionStyleDialog,
)
from arqstudiocad.ui.main_window import MainWindow
from arqstudiocad.ui.ribbon import PANEL_CONTROL_WIDTH
from arqstudiocad.ui.ribbon_controls import (
    DimensionAssociativeControl,
    DimensionStyleControl,
)
from arqstudiocad.ui.theme import THEMES
from arqstudiocad.workspaces import DIMENSION_ASSOCIATIVE, DIMENSION_STYLE


def dimension(document: CadDocument) -> int:
    ids, _changes = document.add_dimension((0, 0), (100, 0), (50, 20))
    return ids[0]


def drawing() -> CadDocument:
    """ISO-25 current with a dimension, and Planos, a copy, unused."""
    document = CadApplication().create_document("cotas")
    dimension(document)
    document.create_dimension_style("Planos", "ISO-25")
    return document


class Dialog(DimensionStylesDialog):
    """The manager with its questions answered, and what it reported."""

    def __init__(self, document: CadDocument) -> None:
        self.reported: list[CadChangeSet] = []
        self.answers: list[str | None] = []
        self.new: list[tuple[str, str] | None] = []
        self.confirms: list[bool] = []
        self.warnings: list[str] = []
        #: What the five tabs return (None: Cancel), and what they were shown.
        self.edits: list[dict[str, object] | None] = []
        self.edited: list[tuple[str, str, dict[str, object]]] = []
        super().__init__(document, self.reported.append)

    def edit_style(
        self, title: str, name: str, settings: Mapping[str, object]
    ) -> dict[str, object] | None:
        self.edited.append((title, name, dict(settings)))
        return self.edits.pop(0) if self.edits else dict(settings)

    def ask_name(self, title: str, label: str, text: str) -> str | None:
        return self.answers.pop(0) if self.answers else text

    def ask_new(self, like: str) -> tuple[str, str] | None:
        return self.new.pop(0) if self.new else (f"Copia de {like}", like)

    def confirm(self, question: str) -> bool:
        return self.confirms.pop(0) if self.confirms else True

    def _warn(self, error: Exception) -> None:
        self.warnings.append(str(error))

    def tell(self, message: str) -> None:
        self.warnings.append(message)


@pytest.fixture
def dialog(qtbot: QtBot) -> Dialog:
    d = Dialog(drawing())
    qtbot.addWidget(d)
    return d


# The core


def test_styles_are_listed_made_current_renamed_and_kept(tmp_path: Path) -> None:
    document = drawing()
    assert document.dimension_styles() == ["ISO-25", "Planos", "Standard"]
    assert document.dimension_style_summaries() == [
        ("ISO-25", 1, False),
        ("Planos", 0, False),
        ("Standard", 0, False),
    ]
    document.set_current_dimension_style("planos")
    assert document.undo_name == "DIMSTYLE"
    document.rename_dimension_style("ISO-25", "Metrico")
    path = tmp_path / "cotas.dwg"
    document.save(path)
    read = CadApplication().open_document(path)
    assert read.dimension_styles() == ["Metrico", "Planos", "Standard"]
    assert read.current_dimension_style() == "Planos"
    assert read.dimension_style_summaries()[0] == ("Metrico", 1, False)


def test_the_preview_fills_the_picture_asked_for() -> None:
    lines, texts = drawing().dimension_style_preview("ISO-25", 300, 200)
    xs = [x for _part, _linetype, _filled, line in lines for x, _y in line]
    ys = [y for _part, _linetype, _filled, line in lines for _x, y in line]
    assert [text for text, _middle, _height, _angle in texts][:2] == ["18", "18"]
    assert len(lines) > 30
    assert 0 <= min(xs) <= max(xs) <= 300
    assert 0 <= min(ys) <= max(ys) <= 200
    assert max(xs) - min(xs) > 250, "fitted to the width, with a margin"


# The command


def test_dimstyle_opens_the_manager_for_the_active_drawing() -> None:
    for typed in ("DIMSTYLE", "D", "DST", "DDIM", "DIMSTY"):
        ui = FakeUi()
        h = harness(ui)
        h.run("NEW", typed)
        assert ui.asked == ["dimension styles"] and h.of(CommandCancelled) == [], typed
    h = harness()
    h.run("NEW", "DIMSTYLE")
    assert h.of(CommandCancelled)[-1] == CommandCancelled(
        "DIMSTYLE", "The Dimension Style Manager is not available here."
    )


# The manager


def test_it_lists_the_styles_shows_the_current_one_and_how_much_each_is_used(
    dialog: Dialog,
) -> None:
    assert dialog.names() == ["ISO-25", "Planos", "Standard"]
    assert dialog.selected() == "ISO-25"
    assert dialog._current.text() == "Current dimension style: ISO-25"
    assert dialog.description.text() == "ISO-25: used 1 times."
    assert dialog.preview.style_name == "ISO-25" and dialog.preview.lines()
    assert not dialog.set_current_button.isEnabled(), "already current"
    assert dialog.modify_button.isEnabled()
    for later in (dialog.override_button, dialog.compare_button):
        assert not later.isEnabled()
    dialog.select("planos")
    assert dialog.description.text() == "Planos: not used."
    assert dialog.preview.style_name == "Planos"
    dialog._filter.setCurrentIndex(1)  # Styles in use
    assert dialog.names() == ["ISO-25"]


def test_new_set_current_rename_and_delete(dialog: Dialog) -> None:
    document = dialog._document
    dialog.select("Planos")
    dialog.new = [("Detalle", "Standard")]
    dialog.new_style()
    assert dialog.selected() == "Detalle"
    assert document.dimension_styles() == ["Detalle", "ISO-25", "Planos", "Standard"]
    dialog.make_current()
    assert document.current_dimension_style() == "Detalle"
    dialog.answers = ["Detalles"]
    dialog.rename_selected()
    assert document.current_dimension_style() == "Detalles"
    dialog.select("Planos")
    dialog.delete_selected()
    assert "Planos" not in document.dimension_styles()
    assert len(dialog.reported) == 4
    assert dialog.warnings == []


def test_standard_the_current_one_and_one_in_use_are_kept(dialog: Dialog) -> None:
    document = dialog._document
    dialog.select("Standard")
    dialog.answers = ["Base"]
    dialog.rename_selected()
    dialog.delete_selected()
    dialog.select("ISO-25")
    dialog.delete_selected()
    assert document.dimension_styles() == ["ISO-25", "Planos", "Standard"]
    assert dialog.warnings == ["The current style cannot be deleted."]
    assert dialog.reported == []
    dialog.select("Planos")
    dialog.make_current()
    dialog.select("ISO-25")
    dialog.delete_selected()
    assert dialog.warnings[-1] == "Style ISO-25 is in use and cannot be deleted."
    assert "ISO-25" in document.dimension_styles()


def test_a_refused_new_name_is_said_and_changes_nothing(dialog: Dialog) -> None:
    dialog.new = [("planos", "ISO-25"), ("Mal|nombre", "ISO-25")]
    dialog.new_style()
    assert dialog.warnings == ["Style planos already exists."]
    assert dialog.edited == [], "said at Continue, before the tabs"
    dialog.new_style()
    assert len(dialog.warnings) == 2, "the core refuses it on OK"
    assert dialog.reported == []
    assert dialog._document.dimension_styles() == ["ISO-25", "Planos", "Standard"]


def test_new_opens_the_tabs_and_creates_the_style_only_on_their_ok(dialog: Dialog) -> None:
    document = dialog._document
    dialog.new = [("Detalle", "ISO-25"), ("Detalle", "ISO-25")]
    dialog.edits = [None]
    dialog.new_style()
    assert dialog.edited[0][:2] == ("New Dimension Style: Detalle", "ISO-25")
    assert "Detalle" not in document.dimension_styles(), "Cancel leaves no style"
    assert dialog.reported == []
    started = document.dimension_style_settings("ISO-25")
    assert dialog.edited[0][2] == started
    dialog.edits = [{**started, "DIMTXT": 7.0, "DIMBLK1": "_OPEN"}]
    dialog.new_style()
    assert len(dialog.reported) == 1 and document.undo_name == "DIMSTYLE"
    made = document.dimension_style_settings("Detalle")
    assert made["DIMTXT"] == 7.0 and made["DIMBLK1"] == "_OPEN"
    assert made["DIMBLK2"] == started["DIMBLK2"], "the rest as the style started with"
    assert dialog.selected() == "Detalle"
    document.undo()
    assert "Detalle" not in document.dimension_styles(), "one undo step"


def test_modify_sets_the_style_and_redraws_its_dimensions_in_one_step(
    dialog: Dialog,
) -> None:
    document = dialog._document
    dim = document.get_entities()[0].id
    before = document.dimension(dim)
    assert before is not None and before.text_height == 2.5
    dialog.edits = [None]
    dialog.modify_selected()
    assert dialog.edited[0][:2] == ("Modify Dimension Style: ISO-25", "ISO-25")
    dialog.modify_selected()  # OK with nothing changed
    assert dialog.reported == [], "Cancel, and OK with nothing changed, change nothing"
    dialog.edits = [{**dialog.edited[0][2], "DIMTXT": 5.0}]
    dialog.modify_selected()
    assert len(dialog.reported) == 1 and document.undo_name == "DIMSTYLE"
    after = document.dimension(dim)
    assert after is not None and after.text_height == 5.0
    assert document.dimension_style_settings("ISO-25")["DIMTXT"] == 5.0
    document.undo()
    undone = document.dimension(dim)
    assert undone is not None and undone.text_height == 2.5
    assert document.dimension_style_settings("ISO-25")["DIMTXT"] == 2.5


def test_create_new_proposes_a_copy_of_the_style_it_starts_with(qtbot: QtBot) -> None:
    new = NewDimensionStyleDialog(["ISO-25", "Planos"], "ISO-25")
    qtbot.addWidget(new)
    assert new.chosen() == ("Copy of ISO-25", "ISO-25")
    new.start_with.setCurrentIndex(1)
    assert new.chosen() == ("Copy of Planos", "Planos")
    new.name.setText("Mio")
    new.start_with.setCurrentIndex(0)
    assert new.chosen() == ("Mio", "ISO-25"), "a typed name is kept"


# The ribbon


@pytest.fixture
def window(qtbot: QtBot) -> MainWindow:
    return make_window(qtbot)


def controls(window: MainWindow, group: str) -> tuple[DimensionStyleControl, object]:
    found = next(g for g in ribbon(window).groups if g.group.name == group)
    style = found.controls[DIMENSION_STYLE]
    assert isinstance(style, DimensionStyleControl)
    return style, found.controls[DIMENSION_ASSOCIATIVE]


def test_the_dimensions_groups_have_the_gear_that_runs_dimstyle(window: MainWindow) -> None:
    ran: list[bool] = []
    window.command_actions["DIMSTYLE"].triggered.connect(lambda: ran.append(True))
    groups = {g.group.name: g for g in ribbon_groups(window)}
    for name in ("home_dimensions", "dimensions"):
        gear = groups[name].gear
        assert gear is not None, name
        gear.click()
    assert ran == [True, True]
    assert groups["home_dimensions"].group.name_panel == (DIMENSION_STYLE, DIMENSION_ASSOCIATIVE)
    assert not groups["dimensions"].group.name_panel, "Annotate shows them, no panel"


def test_the_style_list_sets_the_current_style_or_the_selected_dimensions(
    window: MainWindow,
) -> None:
    style, _ = controls(window, "dimensions")
    document = window.session.new_document()
    window.session.report(document, document.create_dimension_style("Planos", "ISO-25"))
    items = [style.itemText(i) for i in range(style.count())]
    assert items == ["ISO-25", "Planos", "Standard", "", "Manage Dimension Styles…"]
    assert style.currentText() == "ISO-25"
    style.activated.emit(1)
    assert document.current_dimension_style() == "Planos"
    ids, changes = document.add_dimension((0, 0), (10, 0), (5, 3))
    window.session.report(document, changes)
    window.session.report(document, document.set_current_dimension_style("ISO-25"))
    window.session.select(document, ids)
    assert style.currentText() == "Planos", "the selected dimension's"
    style.activated.emit(0)
    dim = document.dimension(ids[0])
    assert dim is not None and dim.style == "ISO-25"
    assert document.current_dimension_style() == "ISO-25"


def test_the_last_entry_opens_the_manager(window: MainWindow) -> None:
    ran: list[bool] = []
    window.command_actions["DIMSTYLE"].triggered.connect(lambda: ran.append(True))
    style, _ = controls(window, "dimensions")
    window.session.new_document()
    style.activated.emit(style.count() - 1)
    assert ran == [True]


def test_associative_switches_dimassoc_between_2_and_1(window: MainWindow) -> None:
    _, associative = controls(window, "dimensions")
    assert isinstance(associative, DimensionAssociativeControl)
    document = window.session.new_document()
    assert document.dimension_associativity == 2 and associative.isChecked()
    associative.click()
    assert document.dimension_associativity == 1 and not associative.isChecked()
    assert document.undo_history[-1] == "DIMASSOC"
    associative.click()
    assert document.dimension_associativity == 2 and associative.isChecked()
    window.session.report(document, document.set_dimension_associativity(1))
    assert not associative.isChecked(), "it follows the drawing"


def test_associative_is_an_icon_pressed_while_on_that_follows_the_theme(
    window: MainWindow,
) -> None:
    """ADR 0067 D1 and D4: no name on it; the popup and the accessible name
    say what it is."""
    _, associative = controls(window, "dimensions")
    assert isinstance(associative, DimensionAssociativeControl)
    window.session.new_document()
    assert associative.toolButtonStyle() == Qt.ToolButtonStyle.ToolButtonIconOnly
    assert associative.accessibleName() == "Associative"
    assert associative.sizeHint().width() < 40, "a small button"
    group = next(g.group for g in ribbon(window).groups if g.group.name == "dimensions")
    assert group.control_width(DIMENSION_ASSOCIATIVE) is None, "not a list's width"
    assert associative.isChecked() and "checked" in associative.styleSheet()
    shown = []
    for theme in THEMES:
        window.change_theme(theme)
        image = associative.icon().pixmap(SMALL_ICON, SMALL_ICON).toImage()
        drawn = command_icon("DIMASSOC", theme).pixmap(SMALL_ICON, SMALL_ICON).toImage()
        assert not image.isNull() and image == drawn, theme
        shown.append(image)
    assert shown[0] != shown[1], "each theme's own drawing"


def test_associative_keeps_its_own_width_in_home_s_panel(window: MainWindow) -> None:
    window.session.new_document()
    panel = next(g.name_panel for g in ribbon_groups(window) if g.group.name == "home_dimensions")
    assert panel is not None
    panel.aboutToShow.emit()
    associative = panel.controls[DIMENSION_ASSOCIATIVE]
    style = panel.controls[DIMENSION_STYLE]
    panel.adjustSize()
    assert style.minimumWidth() == PANEL_CONTROL_WIDTH
    assert associative.maximumWidth() > PANEL_CONTROL_WIDTH, "not held to a list's width"
    body = associative.parentWidget()
    assert body is not None
    layout = body.layout()
    assert layout is not None
    item = layout.itemAt(layout.indexOf(associative))
    assert item is not None and item.alignment() == Qt.AlignmentFlag.AlignLeft
