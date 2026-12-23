"""The Text Styles dialog (STYLE, ADR 0061 D4), AutoCAD's Text Style
manager, and the gear at the right of the Text group's name that opens it,
in Home and in Annotate."""

import math
from itertools import pairwise

import pytest
from PySide6.QtCore import QSize
from PySide6.QtGui import QColor, QFontDatabase, QPalette
from PySide6.QtWidgets import QApplication
from pytestqt.qtbot import QtBot
from ribbon_groups import ribbon_groups
from test_commands import FakeUi, harness
from test_dimension_preview import borrowing, families
from ui_fakes import QuietUi

from arqstudiocad.core import CadApplication, CadChangeSet, CadDocument
from arqstudiocad.events import CommandCancelled
from arqstudiocad.ui import text_styles_dialog
from arqstudiocad.ui.main_window import MainWindow
from arqstudiocad.ui.text_styles_dialog import (
    SHX,
    TRUETYPE,
    Preview,
    TextStylesDialog,
    is_shx,
    truetype_file,
)


def drawing() -> CadDocument:
    document = CadApplication().create_document("estilos")
    document.create_text_style("Planos")
    style = document.text_style("Planos")
    assert style is not None
    document.set_text_style("Planos", style.replace(font_file="romans.shx"))
    return document


class Dialog(TextStylesDialog):
    """The dialog with its questions answered, and what it reported."""

    def __init__(self, document: CadDocument) -> None:
        self.reported: list[CadChangeSet] = []
        self.answers: list[str | None] = []
        self.confirms: list[bool] = []
        self.warnings: list[str] = []
        super().__init__(document, self.reported.append)

    def ask_name(self, title: str, label: str, text: str) -> str | None:
        return self.answers.pop(0) if self.answers else text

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


# The command


def test_style_opens_the_dialog_for_the_active_drawing() -> None:
    for typed in ("STYLE", "ST", "DDSTYLE"):
        ui = FakeUi()
        h = harness(ui)
        h.run("NEW", typed)
        assert ui.asked == ["text styles"] and h.of(CommandCancelled) == [], typed
    h = harness()
    h.run("NEW", "STYLE")
    assert h.of(CommandCancelled)[-1] == CommandCancelled(
        "STYLE", "The Text Styles dialog is not available here."
    )


# The dialog


def test_it_lists_the_styles_and_shows_the_current_one(dialog: Dialog) -> None:
    assert dialog.names() == ["Planos", "Standard"]
    assert dialog.selected() == "Standard", "the current style first"
    assert not dialog.delete_button.isEnabled(), "Standard is never deleted"
    assert not dialog.set_current_button.isEnabled(), "already current"
    dialog.select("planos")
    assert dialog.font_name.currentData() == (SHX, "romans.shx")
    assert dialog.delete_button.isEnabled() and dialog.set_current_button.isEnabled()
    assert dialog.preview.family == "", "an SHX font: the stroke font"


def test_the_fonts_are_the_system_s_and_the_drawing_s_shx(dialog: Dialog) -> None:
    for name in ("Planos", "Standard", "Planos", "Standard"):
        dialog.select(name)
    data = [dialog.font_name.itemData(i) for i in range(dialog.font_name.count())]
    assert (SHX, "romans.shx") in data and (SHX, "txt") in data
    assert len(data) == len(set(data)), "each font once, however often it is shown"
    # The system's families: none on a machine without fonts (Windows'
    # offscreen platform in CI).
    truetype = [font for kind, font in data if kind == TRUETYPE]
    assert truetype == QFontDatabase.families()
    assert is_shx("txt") and is_shx("ROMANS.SHX") and not is_shx("arial.ttf")
    assert truetype_file("Times New Roman") == "timesnewroman.ttf"


def test_apply_sets_the_style_as_the_settings_stand(dialog: Dialog) -> None:
    dialog.select("Planos")
    assert not dialog.apply_button.isEnabled(), "nothing changed yet"
    dialog.width_factor.setText("0.8")
    dialog.width_factor.textEdited.emit("0.8")
    dialog.oblique.setText("15")
    dialog.oblique.textEdited.emit("15")
    dialog.annotative.setChecked(True)
    assert dialog.apply_button.isEnabled()
    assert dialog.apply()
    style = dialog._document.text_style("Planos")
    assert style is not None and style.annotative and style.font_file == "romans.shx"
    assert style.width_factor == pytest.approx(0.8)
    assert style.oblique == pytest.approx(math.radians(15))
    assert len(dialog.reported) == 1 and not dialog.apply_button.isEnabled()


def test_a_value_the_drawing_refuses_is_said_and_changes_nothing(dialog: Dialog) -> None:
    dialog.select("Planos")
    dialog.oblique.setText("86")
    dialog.oblique.textEdited.emit("86")
    assert not dialog.apply()
    assert dialog.warnings and dialog.reported == []
    style = dialog._document.text_style("Planos")
    assert style is not None and style.oblique == 0.0
    dialog.width_factor.setText("ancho")
    dialog.width_factor.textEdited.emit("ancho")
    assert not dialog.apply_button.isEnabled(), "not a number"


def test_a_truetype_font_is_kept_with_its_family(dialog: Dialog) -> None:
    index = next(
        (i for i in range(dialog.font_name.count()) if dialog.font_name.itemData(i)[0] == TRUETYPE),
        None,
    )
    if index is None:
        pytest.skip("no TrueType font on this machine")
    family = dialog.font_name.itemData(index)[1]
    dialog.select("Planos")
    dialog.font_name.setCurrentIndex(index)
    assert dialog.preview.family == family, "previewed in itself"
    assert dialog.apply()
    style = dialog._document.text_style("Planos")
    assert style is not None
    assert (style.font_family, style.font_file) == (family, truetype_file(family))


def test_leaving_a_changed_style_asks_to_save_it(dialog: Dialog) -> None:
    dialog.select("Planos")
    dialog.width_factor.setText("2")
    dialog.width_factor.textEdited.emit("2")
    dialog.confirms = [True]
    dialog.select("Standard")
    style = dialog._document.text_style("Planos")
    assert style is not None and style.width_factor == pytest.approx(2.0)
    dialog.width_factor.setText("3")
    dialog.width_factor.textEdited.emit("3")
    dialog.confirms = [False]
    dialog.select("Planos")
    standard = dialog._document.text_style("Standard")
    assert standard is not None and standard.width_factor == pytest.approx(1.0), "dropped"


def test_new_rename_set_current_and_delete(dialog: Dialog) -> None:
    document = dialog._document
    dialog.select("Planos")
    dialog.answers = ["Rotulos"]
    dialog.new_style()
    assert dialog.selected() == "Rotulos" and "Rotulos" in document.text_styles()
    copy = document.text_style("Rotulos")
    assert copy is not None and copy.font_file == "romans.shx", "a copy of Planos"
    dialog.make_current()
    assert document.current_text_style() == "Rotulos"
    assert not dialog.delete_button.isEnabled(), "the current style"
    dialog.answers = ["Titulos"]
    dialog.rename_selected()
    assert document.current_text_style() == "Titulos" and dialog.selected() == "Titulos"
    dialog.select("Planos")
    dialog.delete_selected()
    assert "Planos" not in dialog.names()
    document.undo()
    assert "Planos" in document.text_styles(), "each change is a step"


def test_a_style_in_use_is_not_deleted(dialog: Dialog) -> None:
    document = dialog._document
    document.set_current_text_style("Planos")
    document.add_text("muro", (0, 0), 2.5, 0.0)
    document.set_current_text_style("Standard")
    dialog.refresh("Planos")
    dialog._filter.setCurrentIndex(1)  # Styles in use
    assert dialog.names() == ["Planos", "Standard"]
    dialog.delete_selected()
    assert "Planos" in document.text_styles()
    assert dialog.warnings == ["Style Planos is in use and cannot be deleted."]


# The gear


@pytest.fixture
def window(qtbot: QtBot) -> MainWindow:
    w = MainWindow(ui=QuietUi())
    qtbot.addWidget(w)
    w.resize(1100, 700)
    w.show()
    qtbot.waitExposed(w)
    return w


def test_the_text_groups_have_the_gear_and_the_others_none(window: MainWindow) -> None:
    groups = {g.group.name: g for g in ribbon_groups(window)}
    for name in ("home_text", "text"):
        gear = groups[name].gear
        assert gear is not None, name
        assert gear.iconSize() == QSize(10, 10) and not gear.icon().isNull()
        assert gear.toolTip() == "Text Styles"
        assert gear.height() <= groups[name].title.sizeHint().height() + 4, "keeps the strip"
    assert groups["layers"].gear is None and groups["draw"].gear is None


def test_the_gear_runs_style(window: MainWindow) -> None:
    ran: list[bool] = []
    window.command_actions["STYLE"].triggered.connect(lambda: ran.append(True))
    (text,) = [g for g in ribbon_groups(window) if g.group.name == "text"]
    assert text.gear is not None
    text.gear.click()
    assert ran == [True]


def test_the_gear_follows_the_theme(window: MainWindow) -> None:
    (home,) = [g for g in ribbon_groups(window) if g.group.name == "home_text"]
    assert home.gear is not None
    images = []
    for theme in ("dark", "light"):
        window.change_theme(theme)
        QApplication.processEvents()  # the palette's change is posted
        images.append(home.gear.icon().pixmap(10, 10).toImage())
    window.change_theme("dark")
    assert images[0] != images[1]


def test_the_preview_shows_each_setting_as_it_is_typed(dialog: Dialog) -> None:
    dialog.select("Planos")
    looks = [dialog.preview.grab().toImage()]
    for field, value in (
        (dialog.width_factor, "1.5"),
        (dialog.oblique, "20"),
        (dialog.height_field, "3.5"),
        (dialog.height_field, "7"),
    ):
        field.setText(value)
        field.textEdited.emit(value)
        looks.append(dialog.preview.grab().toImage())
    assert all(a != b for a, b in pairwise(looks))
    assert dialog.reported == [], "before Apply"
    field.setText("0")
    field.textEdited.emit("0")
    unmarked = dialog.preview.grab().toImage()
    assert unmarked == looks[2]
    marked = [  # in the orange, the preview's only color
        any(image.pixelColor(x, y).hslSaturation() > 100 for x in range(60) for y in range(110))
        for image in (looks[-1], unmarked)
    ]
    assert marked == [True, False], "a height of 0 is each text's own: none written"


def test_the_preview_takes_the_themes_colors_and_is_centred(qtbot: QtBot) -> None:
    preview = Preview()
    qtbot.addWidget(preview)
    preview.resize(300, 120)
    palette = preview.palette()
    base, ink = QColor(30, 30, 32), QColor(230, 230, 230)
    palette.setColor(QPalette.ColorRole.Base, base)
    palette.setColor(QPalette.ColorRole.Text, ink)
    preview.setPalette(palette)
    preview.show_style("", 1.0, 0.0)
    image = preview.grab().toImage()
    assert image.pixelColor(5, 5) == base
    rows = [
        y
        for y in range(3, image.height() - 3)
        if any(image.pixelColor(x, y).lightness() > 120 for x in range(3, image.width() - 3))
    ]
    assert abs((rows[0] + rows[-1]) / 2 - image.height() / 2) < 2
    assert rows[-1] - rows[0] > image.height() * 0.3


@pytest.mark.parametrize("which", ["first", "borrowing"])
def test_the_height_is_marked_as_tall_as_the_capitals(
    qtbot: QtBot, monkeypatch: pytest.MonkeyPatch, which: str
) -> None:
    family = next(iter(families()), None) if which == "first" else borrowing()
    if family is None:
        pytest.skip("no such font here")
    monkeypatch.setattr(text_styles_dialog, "SAMPLE", "H")
    preview = Preview()
    qtbot.addWidget(preview)
    preview.resize(300, 120)
    preview.show_style(family, 1.0, 0.0, 2.5)
    image = preview.grab().toImage()
    mark, letters = set(), set()
    for x in range(3, image.width() - 3):
        for y in range(3, image.height() - 3):
            color = image.pixelColor(x, y)
            if color.hslSaturation() > 100:
                mark.add(y)
            elif x > 100 and abs(color.lightness() - image.pixelColor(5, 5).lightness()) > 60:
                letters.add(y)
    assert abs(min(mark) - min(letters)) <= 2 and abs(max(mark) - max(letters)) <= 2
