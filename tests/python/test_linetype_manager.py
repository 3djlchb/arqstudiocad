"""The linetype dialogs as AutoCAD's (maintainer, 2026-12-01): Load or
Reload Linetypes, Select Linetype and the Linetype Manager."""

import struct
from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from pytestqt.qtbot import QtBot

from arqstudiocad.core import CadApplication, CadChangeSet, CadDocument
from arqstudiocad.ui.linetype_files import LinetypeComplex
from arqstudiocad.ui.linetype_load_dialog import LoadLinetypesDialog, Reload
from arqstudiocad.ui.linetype_manager_dialog import LinetypeManagerDialog
from arqstudiocad.ui.linetype_preview import linetype_preview
from arqstudiocad.ui.linetype_select_dialog import SelectLinetypeDialog
from arqstudiocad.ui.shx_shapes import _decode_vectors, shape_strokes


def test_shx_shape_library_preview_resolves_name_and_vector_strokes(
    qtbot: QtBot, tmp_path: Path
) -> None:
    source = tmp_path / "symbols.shx"
    signature = b"AutoCAD-86 shapes 1.0\x1a"
    body = b"CIRC1\0\x42\x00"
    source.write_bytes(
        signature + struct.pack("<HHH", 42, 42, 1) + struct.pack("<HH", 42, len(body)) + body
    )

    shape = shape_strokes(str(source), "CIRC1")

    assert shape is not None
    assert shape[0] == 42
    assert shape[1] == "circ1"
    assert len(shape[2]) == 1
    assert shape[2][0][0] == (0.0, 0.0)
    assert shape[2][0][1][0] > 0
    preview = linetype_preview(
        (1.0, -1.0), ((1, "shape", "CIRC1", str(source), 1, 0, "relative", 0, 0),)
    )
    assert not preview.pixmap(64, 16).isNull()


def test_shx_shape_preview_decodes_full_octant_arc() -> None:
    paths = _decode_vectors(bytes((10, 3, 0, 0)))

    assert len(paths) == 1
    assert len(paths[0]) > 8
    assert paths[0][0] == pytest.approx(paths[0][-1])


def _shx(folder: Path) -> Path:
    """An SHX file holding shape 42, CIRC1."""
    path = folder / "symbols.shx"
    body = b"CIRC1\0\x42\x00"
    path.write_bytes(
        b"AutoCAD-86 shapes 1.0\x1a"
        + struct.pack("<HHH", 42, 42, 1)
        + struct.pack("<HH", 42, len(body))
        + body
    )
    return path


class Reports(list[CadChangeSet]):
    """What a dialog reported, for the session."""

    def __call__(self, changes: CadChangeSet) -> None:
        self.append(changes)


def _loader(qtbot: QtBot, document: CadDocument, reports: Reports) -> LoadLinetypesDialog:
    dialog = LoadLinetypesDialog(document, reports)
    qtbot.addWidget(dialog)
    return dialog


def _listed(dialog: LoadLinetypesDialog) -> list[str]:
    tree = dialog._available
    return [
        item.text(0)
        for index in range(tree.topLevelItemCount())
        if (item := tree.topLevelItem(index))
    ]


def _definition(document: CadDocument, name: str) -> tuple[list[float], list[LinetypeComplex]]:
    for found, _description, pattern, complex_items in document.get_linetype_definition_details():
        if found == name:
            return pattern, complex_items
    raise AssertionError(name)


# Load or Reload Linetypes.


def test_load_lists_the_bundled_catalog_none_selected(qtbot: QtBot) -> None:
    dialog = _loader(qtbot, CadApplication().create_document("Drawing"), Reports())
    names = _listed(dialog)
    assert dialog._file.text() == "OpenCADStudio.lin"
    assert len(names) == 50
    assert {"BORDER", "CENTER", "DASHED", "HIDDEN", "PHANTOM"} <= set(names)
    assert {f"ISO{index:02d}W100" for index in range(2, 16)} <= set(names)
    assert {"FENCELINE1", "GAS_LINE", "DRAINAGE", "PLANT"} <= set(names)
    assert dialog._available.selectedItems() == [], "nothing picked yet, as AutoCAD"
    descriptions = dialog._available.topLevelItem(0)
    assert descriptions is not None and descriptions.text(1).startswith("Border")


def test_load_loads_the_picked_linetypes_and_reports_them(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    document = CadApplication().create_document("Drawing")
    source = tmp_path / "custom.lin"
    source.write_text("*DASHED,Dashed\nA,0.5,-0.25\n*CENTER,Center\nA,1,-0.25,0,-0.25\n")
    monkeypatch.setattr(
        "arqstudiocad.ui.linetype_load_dialog.QFileDialog.getOpenFileName",
        lambda *_args, **_kwargs: (str(source), ""),
    )
    reports = Reports()
    dialog = _loader(qtbot, document, reports)
    dialog._choose_file()
    assert dialog._file.text() == "custom.lin" and dialog._file.toolTip() == str(source)
    assert _listed(dialog) == ["DASHED", "CENTER"]
    dialog.select(["center"])
    dialog.load_selected()
    assert "CENTER" in document.get_linetypes()
    assert "DASHED" not in document.get_linetypes()
    assert dialog.loaded_names == ["CENTER"]
    assert dialog.result() == LoadLinetypesDialog.DialogCode.Accepted
    assert reports and not reports[0].is_empty, "the session hears of it"
    assert document.undo_history[-1] == "LINETYPE"


def test_an_already_loaded_linetype_is_asked_to_be_reloaded(qtbot: QtBot, tmp_path: Path) -> None:
    document = CadApplication().create_document("Drawing")
    document.load_linetypes([("DASHED", "Old", [9.0, -9.0]), ("HIDDEN", "Old", [8.0, -8.0])])
    source = tmp_path / "new.lin"
    source.write_text(
        "*DASHED,Dashed\nA,0.5,-0.25\n*HIDDEN,Hidden\nA,0.25,-0.125\n*CENTER,Center\nA,1,-0.5\n"
    )
    asked: list[str] = []

    def run(*answers: Reload) -> LoadLinetypesDialog:
        replies = iter(answers)
        dialog = _loader(qtbot, document, Reports())

        def answer(_parent: object, name: str) -> Reload:
            asked.append(name)
            return next(replies)

        dialog.ask_reload = answer
        dialog.load_file(source)
        dialog.select(["DASHED", "HIDDEN", "CENTER"])
        dialog.load_selected()
        return dialog

    # Reload one, skip the other: the new one loaded, in one undo step.
    dialog = run(Reload.RELOAD, Reload.SKIP)
    assert asked == ["DASHED", "HIDDEN"]
    assert _definition(document, "DASHED")[0] == [0.5, -0.25]
    assert _definition(document, "HIDDEN")[0] == [8.0, -8.0]
    assert "CENTER" in document.get_linetypes()
    assert set(dialog.loaded_names) == {"CENTER", "DASHED"}
    document.undo()
    assert _definition(document, "DASHED")[0] == [9.0, -9.0]
    assert "CENTER" not in document.get_linetypes()
    # Reload all: asked once.
    asked.clear()
    run(Reload.RELOAD_ALL)
    assert asked == ["DASHED"]
    assert _definition(document, "HIDDEN")[0] == [0.25, -0.125]
    # Skip all: nothing reloaded.
    document.undo()
    asked.clear()
    run(Reload.SKIP_ALL)
    assert asked == ["DASHED"]
    assert _definition(document, "DASHED")[0] == [9.0, -9.0]


def test_loading_a_complex_linetype_names_its_shape_by_its_number(
    qtbot: QtBot, tmp_path: Path
) -> None:
    # The LIN file's folder is searched for the SHX file it names.
    document = CadApplication().create_document("Drawing")
    _shx(tmp_path)
    source = tmp_path / "shape.lin"
    source.write_text("*FENCE,Fence\nA,1,-1,[CIRC1,symbols.shx,S=1],-1\n")
    dialog = _loader(qtbot, document, Reports())
    dialog.load_file(source)
    dialog.select(["FENCE"])
    dialog.load_selected()
    assert _definition(document, "FENCE")[1][0][2] == "#42"


def test_a_missing_shx_still_loads_and_warns_but_not_for_our_own_shapes(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    document = CadApplication().create_document("Drawing")
    source = tmp_path / "complex.lin"
    source.write_text(
        "*SHAPE_MARKER,Shape marker\nA,1,-0.2,[NOSUCH,missing.shx,S=1],-0.2\n"
        "*FENCE,Fence\nA,1,-0.2,[CIRC1,missing.shx,S=1],-0.2\n"
    )
    notices: list[str] = []
    monkeypatch.setattr(
        "arqstudiocad.ui.linetype_load_dialog.QMessageBox.information",
        lambda _parent, _title, message: notices.append(message),
    )
    monkeypatch.setattr("arqstudiocad.ui.linetype_files.shape_strokes", lambda *_args: None)
    for name, warned in (("FENCE", False), ("SHAPE_MARKER", True)):
        notices.clear()
        dialog = _loader(qtbot, document, Reports())
        dialog.load_file(source)
        dialog.select([name])
        dialog.load_selected()
        assert name in document.get_linetypes()
        assert bool(notices) == warned, name
        assert not warned or "missing.shx" in notices[0]


def _imperial_drawing(tmp_path: Path) -> CadDocument:
    """A drawing in inches (MEASUREMENT 0, INSUNITS 1), read from DXF."""
    app = CadApplication()
    new = app.create_document("Drawing")
    path = tmp_path / "inches.dxf"
    app.save_document(new.id, path)
    text = path.read_text(encoding="utf-8")
    # A new drawing is metric (MEASUREMENT 1, ADR 0053 D2): both changed.
    for variable, value in (("$INSUNITS", "     1"), ("$MEASUREMENT", "     0")):
        marker = f"{variable}\n 70\n"
        start = text.index(marker) + len(marker)
        end = text.index("\n", start)
        text = text[:start] + value + text[end:]
    path.write_text(text, encoding="utf-8")
    document = app.open_document(path)
    assert document.insertion_units == 1 and document.is_imperial
    return document


def test_the_catalog_loads_in_inches_into_an_imperial_drawing(qtbot: QtBot, tmp_path: Path) -> None:
    # As AutoCAD loads acad.lin there: BORDER 0.5, -0.25; FENCELINE1's
    # circle S=0.1, X=-0.1.
    document = _imperial_drawing(tmp_path)
    dialog = _loader(qtbot, document, Reports())
    assert dialog._units.isVisibleTo(dialog) and "inches" in dialog._units.text()
    dialog.select(["BORDER", "FENCELINE1"])
    dialog.load_selected()
    assert _definition(document, "BORDER")[0] == pytest.approx([0.5, -0.25, 0.5, -0.25, 0.0, -0.25])
    pattern, (circle,) = _definition(document, "FENCELINE1")
    assert pattern == pytest.approx([0.25, -0.1, -0.1, 1.0])
    assert circle[4] == pytest.approx(0.1) and circle[7] == pytest.approx(-0.1)


def test_the_catalog_stays_in_millimetres_elsewhere(qtbot: QtBot, tmp_path: Path) -> None:
    # A new drawing, without units, is not plainly imperial.
    document = CadApplication().create_document("Drawing")
    dialog = _loader(qtbot, document, Reports())
    assert not dialog._units.isVisibleTo(dialog)
    dialog.select(["BORDER"])
    dialog.load_selected()
    assert _definition(document, "BORDER")[0] == pytest.approx(
        [12.7, -6.35, 12.7, -6.35, 0.0, -6.35]
    )
    # A file the user chose loads as written, even into inches.
    imperial = _imperial_drawing(tmp_path)
    source = tmp_path / "mine.lin"
    source.write_text("*MINE,Mine\nA,12.7,-6.35\n")
    dialog = _loader(qtbot, imperial, Reports())
    dialog.load_file(source)
    dialog.select(["MINE"])
    dialog.load_selected()
    assert _definition(imperial, "MINE")[0] == pytest.approx([12.7, -6.35])


# Select Linetype.


def test_select_lists_loaded_linetypes_and_selects_what_load_brought(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    document = CadApplication().create_document("Drawing")
    document.set_linetype("HIDDEN", "Hidden __ __", [0.25, -0.125])
    selector = SelectLinetypeDialog(document, "Continuous", Reports())
    qtbot.addWidget(selector)
    tree = selector._loaded
    assert [tree.headerItem().text(column) for column in range(3)] == [
        "Linetype",
        "Appearance",
        "Description",
    ]
    rows = {
        item.text(0): item
        for i in range(tree.topLevelItemCount())
        if (item := tree.topLevelItem(i)) is not None
    }
    assert set(rows) == {"Continuous", "HIDDEN"}
    assert rows["HIDDEN"].text(2) == "Hidden __ __"
    hidden = rows["HIDDEN"].icon(1).pixmap(64, 16).toImage()
    assert hidden == linetype_preview((0.25, -0.125)).pixmap(64, 16).toImage()
    assert tree.currentItem() is rows["Continuous"]

    source = tmp_path / "sample.lin"
    source.write_text("*DASHED,Dashed pattern\nA,0.5,-0.25\n", encoding="utf-8")

    def load(self: LoadLinetypesDialog) -> int:
        self.load_file(source)
        self.select(["DASHED"])
        self.load_selected()
        return self.result()

    monkeypatch.setattr(LoadLinetypesDialog, "exec", load)
    selector._load_linetypes()
    current = tree.currentItem()
    assert current is not None and current.text(0) == "DASHED", "what was loaded comes selected"
    selector._accept_selection()
    assert selector.selected_linetype == "DASHED"


# The Linetype Manager.


def _manager(qtbot: QtBot, document: CadDocument, reports: Reports) -> LinetypeManagerDialog:
    dialog = LinetypeManagerDialog(document, reports)
    qtbot.addWidget(dialog)
    return dialog


def _used_drawing() -> CadDocument:
    """DASHED on a layer, CENTER on a line, PHANTOM loaded and unused."""
    document = CadApplication().create_document("Drawing")
    document.load_linetypes(
        [
            ("DASHED", "Dashed", [1.0, -1.0]),
            ("CENTER", "Center", [2.0, -1.0]),
            ("PHANTOM", "Phantom", [3.0, -1.0]),
        ]
    )
    layer, _ = document.create_layer("Walls")
    document.set_layer_linetype(layer, "DASHED")
    line, _ = document.add_line((0, 0), (1, 0))
    document.set_entity_linetype([line], "CENTER")
    return document


def test_the_manager_lists_by_filter_as_autocad(qtbot: QtBot) -> None:
    dialog = _manager(qtbot, _used_drawing(), Reports())
    assert dialog.names()[:3] == ["ByLayer", "ByBlock", "Continuous"]
    assert {"DASHED", "CENTER", "PHANTOM"} <= set(dialog.names())
    dialog._filter.setCurrentIndex(1)  # Show all used linetypes
    assert set(dialog.names()) == {"DASHED", "CENTER"}
    dialog._invert.setChecked(True)
    assert "PHANTOM" in dialog.names() and "DASHED" not in dialog.names()
    assert [action.text() for action in dialog._more.menu().actions() if action.text()] == [
        "Create...",
        "Edit...",
        "Rename...",
        "Reload from LIN...",
        "Export...",
    ]


def test_the_manager_deletes_only_unused_linetypes(
    qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    document = _used_drawing()
    reports = Reports()
    dialog = _manager(qtbot, document, reports)
    notices: list[str] = []
    monkeypatch.setattr(
        "arqstudiocad.ui.linetype_manager_dialog.QMessageBox.information",
        lambda _parent, _title, message: notices.append(message),
    )
    monkeypatch.setattr(dialog, "confirm", lambda _question: True)
    dialog.select(["ByLayer"])
    assert not dialog._delete.isEnabled(), "ByLayer, ByBlock and Continuous stay"
    dialog.select(["DASHED", "PHANTOM"])
    assert dialog._delete.isEnabled()
    dialog.delete_selected()
    assert "PHANTOM" not in document.get_linetypes()
    assert "DASHED" in document.get_linetypes()
    assert notices and "DASHED" in notices[0]
    assert reports and document.undo_history[-1] == "LINETYPE"


def test_the_details_set_the_global_scale(qtbot: QtBot, monkeypatch: pytest.MonkeyPatch) -> None:
    document = CadApplication().create_document("Drawing")
    reports = Reports()
    dialog = _manager(qtbot, document, reports)
    assert dialog._details.isHidden()
    dialog.show_details(True)
    assert dialog._details_button.text() == "Hide details"
    assert dialog._global_scale.text() == "1"
    document.set_linetype("HIDDEN", "Hidden __ __", [0.25, -0.125])
    dialog.refresh()
    # The current row moving onto one already selected (Ctrl and the
    # arrows): the details follow it too.
    dialog.select(["HIDDEN"])
    row = dialog._list.findItems("HIDDEN", Qt.MatchFlag.MatchExactly, 0)[0]
    dialog._list.setCurrentItem(row)
    assert (dialog._name.text(), dialog._description.text()) == ("HIDDEN", "Hidden __ __")
    dialog._global_scale.setText("25.4")
    dialog._global_scale.editingFinished.emit()
    assert document.global_linetype_scale == pytest.approx(25.4)
    assert reports and document.undo_history[-1] == "LTSCALE"
    warnings: list[str] = []
    monkeypatch.setattr(
        "arqstudiocad.ui.linetype_manager_dialog.QMessageBox.warning",
        lambda _parent, _title, message: warnings.append(message),
    )
    for wrong in ("0", "-2", "abc", "2,5"):
        dialog._global_scale.setText(wrong)
        dialog._global_scale.editingFinished.emit()
        assert document.global_linetype_scale == pytest.approx(25.4), wrong
        assert dialog._global_scale.text() == "25.4"
    assert len(warnings) == 4


def test_current_makes_a_linetype_current_and_the_details_set_its_scale(
    qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    """As AutoCAD's Current button and Current object scale: what is drawn
    next takes them (CELTYPE, CELTSCALE)."""
    document = _used_drawing()
    reports = Reports()
    dialog = _manager(qtbot, document, reports)
    assert dialog._current.text() == "Current Linetype: ByLayer"
    dialog.select(["PHANTOM", "DASHED"])
    assert not dialog._make_current.isEnabled(), "one at a time"
    dialog.select(["PHANTOM"])
    dialog.make_current()
    assert document.current_linetype == "PHANTOM"
    assert dialog._current.text() == "Current Linetype: PHANTOM"
    assert reports and document.undo_history[-1] == "CELTYPE"

    dialog.show_details(True)
    assert dialog._object_scale.text() == "1"
    dialog._object_scale.setText("0.5")
    dialog._object_scale.editingFinished.emit()
    assert document.current_linetype_scale == pytest.approx(0.5)
    assert document.undo_history[-1] == "CELTSCALE"
    warnings: list[str] = []
    monkeypatch.setattr(
        "arqstudiocad.ui.linetype_manager_dialog.QMessageBox.warning",
        lambda _parent, _title, message: warnings.append(message),
    )
    dialog._object_scale.setText("0")
    dialog._object_scale.editingFinished.emit()
    assert document.current_linetype_scale == pytest.approx(0.5)
    assert dialog._object_scale.text() == "0.5" and warnings

    # Drawn now: PHANTOM at 0.5.
    line, _ = document.add_line((0, 5), (1, 5))
    entity = document.get_entity(line)
    assert (entity.linetype, entity.linetype_scale) == ("PHANTOM", 0.5)

    # The current one is not deleted, though nothing uses it yet.
    notices: list[str] = []
    monkeypatch.setattr(
        "arqstudiocad.ui.linetype_manager_dialog.QMessageBox.information",
        lambda _parent, _title, message: notices.append(message),
    )
    monkeypatch.setattr(dialog, "confirm", lambda _question: True)
    document.delete_entities([line])
    dialog.refresh()
    dialog.select(["PHANTOM"])
    dialog.delete_selected()
    assert "PHANTOM" in document.get_linetypes()
    assert notices and "PHANTOM" in notices[0]
