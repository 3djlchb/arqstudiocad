"""Text styles (ADR 0061 D4): the drawing's STYLE table through the core
API, and new texts taking the current style, as AutoCAD's."""

import math
from pathlib import Path

import pytest
from test_texts import Harness, text_of

from arqstudiocad.core import CadApplication, CadDocument, CadError, CadTextStyle


def planos(document: CadDocument) -> CadTextStyle:
    document.create_text_style("Planos")
    style = document.text_style("Planos")
    assert style is not None
    changed = style.replace(
        font_file="arial.ttf",
        font_family="Arial",
        height=0.0,
        width_factor=0.8,
        oblique=math.radians(15),
        annotative=True,
    )
    document.set_text_style("Planos", changed)
    return changed


def test_styles_are_listed_made_changed_and_kept(tmp_path: Path) -> None:
    document = CadApplication().create_document("estilos")
    assert "Standard" in document.text_styles()
    assert document.current_text_style() == "Standard"
    planos(document)
    assert document.undo_name == "STYLE"
    path = tmp_path / "estilos.dwg"
    document.save(path)
    read = CadApplication().open_document(path).text_style("planos")
    assert read is not None
    assert (read.name, read.font_family, read.annotative) == ("Planos", "Arial", True)
    assert read.width_factor == pytest.approx(0.8)
    assert read.oblique == pytest.approx(math.radians(15))
    assert not (read.backwards or read.upside_down or read.vertical or read.external)


def test_values_outside_the_limits_are_refused() -> None:
    document = CadApplication().create_document("estilos")
    style = planos(document)
    for wrong in (
        style.replace(width_factor=0.0),
        style.replace(oblique=math.radians(86)),
        style.replace(height=-1.0),
        style.replace(font_file=""),
    ):
        with pytest.raises(CadError):
            document.set_text_style("Planos", wrong)
    assert document.text_style("Planos") == style, "nothing changed"


def test_rename_delete_and_current() -> None:
    document = CadApplication().create_document("estilos")
    planos(document)
    document.set_current_text_style("planos")
    a, _ = document.add_text("muro", (0, 0), 2.5, 0.0)
    document.rename_text_style("Planos", "Rotulos")
    assert text_of(document, a).style == "Rotulos"
    assert document.current_text_style() == "Rotulos"
    assert document.text_style_in_use("Rotulos")
    for refused in ("Standard", "Rotulos"):
        with pytest.raises(CadError):
            document.delete_text_style(refused)
    document.create_text_style("Libre", like="Rotulos")
    document.delete_text_style("Libre")
    assert "Libre" not in document.text_styles()
    document.undo()
    assert "Libre" in document.text_styles()


def test_a_new_text_takes_the_style_and_old_ones_keep_theirs() -> None:
    h = Harness()
    style = planos(h.document)
    h.document.set_current_text_style("Planos")
    h.run("TEXT", "0,0", "3", "0", "Uno", "")
    (made,) = h.texts()
    assert made.style == "Planos" and made.height == pytest.approx(3.0)
    h.document.set_text_style("Planos", style.replace(height=5.0))
    # A fixed height: TEXT does not ask it, as AutoCAD's.
    h.run("TEXT", "0,-10", "0", "Dos", "")
    heights = sorted(t.height for t in h.texts())
    assert heights == pytest.approx([3.0, 5.0]), "the first keeps its own"
