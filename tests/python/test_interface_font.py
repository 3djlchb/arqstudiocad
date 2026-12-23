"""The interface's font (ADR 0068): by the monitor or as chosen, seen at
once from Options, with the sizes and heights that depend on it."""

from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path

import pytest
from PySide6.QtCore import QRect, QSettings, QSize
from PySide6.QtGui import QFont, QFontMetrics
from PySide6.QtWidgets import QApplication, QLabel, QToolButton, QWidget
from pytestqt.qtbot import QtBot

from arqstudiocad.ui.interface_font import (
    InterfaceFont,
    is_small,
    relative,
    scale,
    screen_is_small,
    smaller,
)
from arqstudiocad.ui.main_window import MainWindow
from arqstudiocad.ui.options_dialog import (
    DEFAULTS,
    SECTIONS,
    Options,
    OptionsDialog,
    save_options,
    saved_options,
)
from arqstudiocad.ui.property_grid import PropertyGrid, Section
from arqstudiocad.ui.ribbon import LARGE_HEIGHT, ROW_HEIGHT, LargeButton
from arqstudiocad.ui.view_cube import BAR_TOP, _label_font, bar_corner, under_cube


class Screen:
    """A monitor: its logical size and the system's scaling."""

    def __init__(self, width: int, height: int, ratio: float = 1.0) -> None:
        self._size, self._ratio = QSize(width, height), ratio

    def geometry(self) -> "Screen":
        return self

    def size(self) -> QSize:
        return self._size

    def devicePixelRatio(self) -> float:  # noqa: N802 (Qt API)
        return self._ratio


@pytest.fixture
def font(qapp: QApplication) -> Iterator[InterfaceFont]:
    """The interface's font on a large monitor, the system's 10 points; the
    application's as it was after the test."""
    before = QFont(QApplication.font())
    system = QFont(before)
    system.setPointSizeF(10)
    QApplication.setFont(system)
    made = InterfaceFont()
    made.small = False
    made.choose("", 0)
    yield made
    made.choose("", made.system_size)
    QApplication.setFont(before)
    import arqstudiocad.ui.interface_font as module

    module._system_size, module._as_system = None, True


def size() -> float:
    return QApplication.font().pointSizeF()


def test_full_hd_or_less_is_small() -> None:
    assert is_small(1920, 1080) and is_small(1366, 768)
    assert not is_small(1920, 1200) and not is_small(2560, 1080), "both ways"
    assert not is_small(2560, 1440)


def test_the_monitors_own_pixels_count() -> None:
    assert screen_is_small(Screen(1280, 720, 1.5))  # type: ignore[arg-type]
    assert screen_is_small(Screen(1098, 618, 1.75)), "rounded up by Qt"  # type: ignore[arg-type]
    assert not screen_is_small(Screen(1920, 1080, 2.0))  # type: ignore[arg-type]
    assert not screen_is_small(Screen(1536, 960, 1.25)), "1920 x 1200"  # type: ignore[arg-type]
    assert not screen_is_small(None)


@pytest.mark.parametrize(
    ("system", "small"), [(10, 8.5), (9, 7.5), (11, 9.5), (13, 11.0), (6.5, 6.0)]
)
def test_fifteen_percent_smaller_to_the_half_point(system: float, small: float) -> None:
    assert smaller(system) == small


def test_the_monitor_gives_the_size(font: InterfaceFont) -> None:
    assert size() == 10 and scale() == 1
    font.use_screen(Screen(1920, 1080))  # type: ignore[arg-type]
    assert size() == 8.5 and font.automatic_size == 8.5
    font.use_screen(Screen(2560, 1440))  # type: ignore[arg-type]
    assert size() == 10


def test_a_size_chosen_holds_on_every_monitor(font: InterfaceFont) -> None:
    font.choose("", 12)
    font.use_screen(Screen(1366, 768))  # type: ignore[arg-type]
    assert size() == 12
    font.choose("", 0)
    assert size() == 8.5, "automatic again"


def test_the_system_font_stays_as_it_is(qapp: QApplication, font: InterfaceFont) -> None:
    system = QFont(QApplication.font())
    font.choose("DejaVu Sans", 14)
    assert QApplication.font().family() == "DejaVu Sans"
    font.choose("", 0)
    assert QApplication.font() == system


def test_what_is_smaller_or_larger_follows(qtbot: QtBot, font: InterfaceFont) -> None:
    note, title = QLabel("note"), QLabel("title")
    for label in (note, title):
        qtbot.addWidget(label)
    bold = title.font()
    bold.setBold(True)
    title.setFont(bold)
    relative(note, plus=-1)
    relative(title, 1.5)
    font.choose("", 20)
    assert note.font().pointSizeF() == 19 and title.font().pointSizeF() == 30
    assert title.font().bold()


def test_a_widget_under_a_style_sheet_follows_at_once(qtbot: QtBot, font: InterfaceFont) -> None:
    plain, styled = QLabel("a"), QLabel("b")
    styled.setStyleSheet("font-weight: bold")
    for label in (plain, styled):
        qtbot.addWidget(label)
        label.show()
    QApplication.processEvents()
    font.choose("", 16)
    assert plain.font().pointSizeF() == styled.font().pointSizeF() == 16
    assert styled.font().bold(), "still styled"


def test_a_class_with_its_own_font_keeps_its_proportion(qapp: QApplication) -> None:
    before = QFont(QApplication.font())
    small = QFont(before)
    small.setPointSizeF(before.pointSizeF() * 0.8)
    QApplication.setFont(small, "QMiniFont")  # type: ignore[arg-type]
    made = InterfaceFont()
    try:
        made.choose("", made.system_size * 2)
        mini = QApplication.font("QMiniFont")  # type: ignore[call-overload]
        assert mini.pointSizeF() == pytest.approx(before.pointSizeF() * 1.6)
    finally:
        made.choose("", made.system_size)
        QApplication.setFont(before)
        import arqstudiocad.ui.interface_font as module

        module._system_size, module._as_system = None, True


def window(qtbot: QtBot, font: InterfaceFont, settings: QSettings | None = None) -> MainWindow:
    made = MainWindow(settings, interface_font=font)
    qtbot.addWidget(made)
    made.resize(1600, 900)
    made.show()
    made.start_up()
    return made


def test_the_ribbon_grows_and_is_never_lower(qtbot: QtBot, font: InterfaceFont) -> None:
    made = window(qtbot, font)
    buttons = [b for b in made.findChildren(QToolButton) if b.objectName().startswith("ribbon_b")]
    large = [b for b in buttons if isinstance(b, LargeButton)]
    small = [b for b in buttons if not isinstance(b, LargeButton)]
    assert large and small
    for points in (6.0, 8.5):
        font.choose("", points)
        assert {b.height() for b in small} == {ROW_HEIGHT}, points
        assert {b.height() for b in large} == {LARGE_HEIGHT}, points
    font.choose("", 20)
    for button in small:
        assert button.height() >= button.fontMetrics().height(), button.objectName()
    for button in large:
        lines = button.text().count("\n") + 1
        assert button.height() >= 36 + lines * button.fontMetrics().height(), button.objectName()


def test_the_window_follows(qtbot: QtBot, font: InterfaceFont) -> None:
    made = window(qtbot, font)
    mono = made.command_window.input.font().pointSizeF()
    font.choose("", 20)
    QApplication.processEvents()
    line = QFontMetrics(QApplication.font()).height()
    assert made.command_window.input.font().pointSizeF() == mono * 2
    assert made.command_window.history.font().family() != QApplication.font().family()
    assert made.tabs.bar.font().pointSizeF() == 20
    assert made.tabs.bar.height() >= line, "the drawings' tabs"
    page = made.start_page
    assert page is not None
    assert page.search.height() >= line and page.open_button.height() >= line
    stale = [w for w in made.findChildren(QLabel) if w.font().pointSizeF() == 10]
    assert stale == []


def ink_width(widget: QWidget, height: int) -> int:
    """How far right the words at the top of ``widget`` reach."""
    image = widget.grab(QRect(0, 0, 400, height)).toImage()
    back = image.pixelColor(395, height // 2).lightness()
    return max(
        x
        for x in range(390)
        for y in range(3, height - 3)
        if abs(image.pixelColor(x, y).lightness() - back) > 70
    )


def test_the_command_lines_title_follows(qtbot: QtBot, font: InterfaceFont) -> None:
    dock = window(qtbot, font).command_window
    inside = dock.widget()
    assert inside is not None
    before = ink_width(dock, inside.y())
    font.choose("", 20)
    QApplication.processEvents()
    assert ink_width(dock, inside.y()) > before * 1.6


def test_the_start_page_gives_its_columns_room(qtbot: QtBot, font: InterfaceFont) -> None:
    made = window(qtbot, font)
    page = made.start_page
    assert page is not None
    made.resize(1700, 900)
    QApplication.processEvents()
    assert page._left.width() == 300 and page._right.isVisible()
    row = page.list
    row.set_view("list")
    today = row.entry_size().height()
    font.choose("", 20)
    assert page._left.width() == 500, "the narrow column, twice as wide"
    assert not page._right.isVisible(), "no room for the three"
    font.choose("", 6)
    assert page._left.width() == 300 and page._right.isVisible()
    assert row.entry_size().height() == today
    font.choose("", 40)
    assert row.entry_size().height() >= row.fontMetrics().height() > today


def test_the_property_names_keep_their_column(qtbot: QtBot, font: InterfaceFont) -> None:
    grid = PropertyGrid()
    qtbot.addWidget(grid)
    grid.show_sections("", [Section("g", "General", [("Linetype scale", "1")])])
    today = grid.tree.columnWidth(0)
    font.choose("", 20)
    assert grid.tree.columnWidth(0) > today * 1.5
    font.choose("", 10)
    assert grid.tree.columnWidth(0) == today


def test_the_labels_of_model_space_follow(font: InterfaceFont) -> None:
    today = under_cube(QApplication.font())
    assert today == under_cube() and today[3] == BAR_TOP
    font.choose("", 8.5)
    assert under_cube(QApplication.font()) == today, "never lower"
    font.choose("", 20)
    selector, _, tag, bar = under_cube(QApplication.font())
    assert selector == 36 and tag == 48
    assert bar_corner(800, 0, QApplication.font())[1] == bar > BAR_TOP
    label = _label_font(QApplication.font(), 12, QFont.Weight.Normal)
    assert label.pixelSize() == 24


# Options


def dialog(
    qtbot: QtBot, font: InterfaceFont | None, values: Options = DEFAULTS
) -> tuple[OptionsDialog, list[Options]]:
    applied: list[Options] = []
    d = OptionsDialog(values, applied.append, interface_font=font)
    qtbot.addWidget(d)
    d.sidebar.setCurrentRow(list(SECTIONS).index("font"))
    return d, applied


def test_the_page_says_the_size_by_the_monitor(qtbot: QtBot, font: InterfaceFont) -> None:
    font.use_screen(Screen(1920, 1080))  # type: ignore[arg-type]
    d, _ = dialog(qtbot, font)
    assert d.section() == "font" and d.font_mode.currentIndex() == 0
    assert d.font_size.value() == 8.5 and d.font_note.text() == "15 % smaller on this monitor"
    assert d.font_family.currentData() == "" and not d.apply_button.isEnabled()


def test_a_change_is_seen_at_once_and_cancel_undoes_it(qtbot: QtBot, font: InterfaceFont) -> None:
    d, applied = dialog(qtbot, font)
    assert d.font_help.font().pointSizeF() == 9 and not d.font_help.font().bold()
    d.font_more.click()
    assert d.font_help.font().pointSizeF() == 9.5
    assert size() == 10.5 and d.font_mode.currentIndex() == 1, "Automatic left"
    assert d.font_size_label.font().pointSizeF() == 10.5, "the dialog too"
    # One this machine has: they differ from system to system.
    system = QApplication.font().family()
    offered = [d.font_family.itemData(i) for i in range(1, d.font_family.count())]
    other = next((family for family in offered if family != system), None)
    if other is None:
        # Offscreen on Windows Qt finds no fonts at all: one offered as the
        # dialog offers them, which a font keeps by name, installed or not.
        other = "Arq Test Family"
        d.font_family.addItem(other, other)
    d.font_family.setCurrentIndex(d.font_family.findData(other))
    assert QApplication.font().family() == other
    assert d.apply_button.isEnabled() and applied == []
    d.cancel_button.click()
    assert size() == 10 and QApplication.font().family() == system


def test_cancel_goes_back_to_what_was_applied(qtbot: QtBot, font: InterfaceFont) -> None:
    d, applied = dialog(qtbot, font)
    d.font_size.setValue(12)
    d.apply_button.click()
    assert [v.font_size for v in applied] == [12]
    d.font_size.setValue(14)
    assert size() == 14
    d.cancel_button.click()
    assert size() == 12


def test_reset_and_automatic(qtbot: QtBot, font: InterfaceFont) -> None:
    d, _ = dialog(qtbot, font, Options(font_family="DejaVu Sans", font_size=20))
    assert size() == 20 and not d.font_more.isEnabled() and d.font_less.isEnabled()
    d.font_mode.setCurrentIndex(0)
    assert size() == 10 and QApplication.font().family() == "DejaVu Sans"
    d.reset_button.click()
    assert d.pending == DEFAULTS and QApplication.font().family() != "DejaVu Sans"
    d.font_size.setValue(6)
    assert not d.font_less.isEnabled()


def test_a_family_not_installed_is_kept(qtbot: QtBot, font: InterfaceFont) -> None:
    d, _ = dialog(qtbot, font, Options(font_family="No Such Font"))
    assert d.font_family.currentText() == "No Such Font (not installed)"
    d.font_more.click()
    assert d.pending.font_family == "No Such Font"


def test_only_what_was_chosen_is_kept(tmp_path: Path) -> None:
    path = str(tmp_path / "f.ini")
    settings = QSettings(path, QSettings.Format.IniFormat)
    save_options(settings, Options(font_size=12.5), ("font_family", "font_size"))
    assert settings.allKeys() == ["options/font_size"]
    settings.sync()
    assert saved_options(QSettings(path, QSettings.Format.IniFormat)).font_size == 12.5
    save_options(settings, DEFAULTS, ("font_family", "font_size"))
    assert settings.allKeys() == []
    for bad in ("5", "21", "x", "nan"):
        settings.setValue("options/font_size", bad)
        assert saved_options(settings).font_size == 0, bad


def test_the_window_applies_it(qtbot: QtBot, font: InterfaceFont, tmp_path: Path) -> None:
    settings = QSettings(str(tmp_path / "w.ini"), QSettings.Format.IniFormat)
    made = window(qtbot, font, settings)
    d = made.options_dialog()
    qtbot.addWidget(d)
    d.font_size.setValue(13)
    d.ok_button.click()
    assert size() == 13 and settings.value("options/font_size") == 13
    assert made.options_values().font_size == 13
    made.apply_options(replace(made.options_values(), font_size=15))
    assert size() == 15, "without the dialog"


def test_the_window_moved_takes_the_new_monitors_size(
    qtbot: QtBot, font: InterfaceFont, monkeypatch: pytest.MonkeyPatch
) -> None:
    label = QLabel("window")
    qtbot.addWidget(label)
    label.show()
    monkeypatch.setattr(label, "screen", lambda: Screen(1920, 1080))
    font._window, font._at = label, label.pos()
    font._at.setX(font._at.x() + 1)
    font._settled()
    assert size() == 10 and font._settle.isActive(), "still being dragged"
    font._settled()
    assert size() == 8.5
