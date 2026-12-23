"""The interface's font (ADR 0068): by the monitor or as chosen, seen at
once from Options, with the sizes and heights that depend on it."""

from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path

import pytest
from PySide6.QtCore import QRect, QSettings, QSize, Qt
from PySide6.QtGui import QFont, QFontMetrics
from PySide6.QtWidgets import (
    QApplication,
    QLabel,
    QMenu,
    QTabBar,
    QToolButton,
    QVBoxLayout,
    QWidget,
)
from pytestqt.qtbot import QtBot

from arqstudiocad.ui.font_sections import FoldButton
from arqstudiocad.ui.help_popup import HelpPopup
from arqstudiocad.ui.interface_font import (
    FONT_SECTIONS,
    InterfaceFont,
    SectionFont,
    dress,
    grown,
    is_small,
    relative,
    scale,
    screen_is_small,
    section,
    section_font,
    section_of,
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
from arqstudiocad.ui.ribbon import LARGE_HEIGHT, ROW_HEIGHT, IconList, LargeButton
from arqstudiocad.ui.view_cube import BAR_TOP, _label_font, bar_corner, under_cube
from arqstudiocad.ui.viewport_menus import LayoutsPanel, ViewPanel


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
    module._general, module._chosen = None, {}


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
    module._general, module._chosen = None, {}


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


# A font for each section (ADR 0068 D3)

#: Each section at a size of its own.
SIZED = tuple(SectionFont(name, "", 11.0 + i) for i, name in enumerate(FONT_SECTIONS))


def of(widget: QWidget) -> float:
    return widget.font().pointSizeF()


def test_a_section_has_its_own_font_and_the_rest_the_general(
    qtbot: QtBot, font: InterfaceFont
) -> None:
    box, plain, bold, styled, other = QWidget(), QLabel("a"), QLabel("b"), QLabel("c"), QLabel("d")
    strong = bold.font()
    strong.setBold(True)
    bold.setFont(strong)
    styled.setStyleSheet("color: red")
    column = QVBoxLayout(box)
    for label in (plain, bold, styled):
        column.addWidget(label)
    qtbot.addWidget(box)
    qtbot.addWidget(other)
    section(box, "palettes")
    font.choose("", 0, (SectionFont("palettes", "Arq Test Family", 14),))
    for label in (plain, bold, styled):
        assert of(label) == 14 and label.font().family() == "Arq Test Family", label.text()
    assert bold.font().bold() and of(other) == 10
    font.choose("", 12, (SectionFont("palettes", "Arq Test Family"),))
    assert of(styled) == 12, "its size the general's, its family its own"
    assert styled.font().family() == "Arq Test Family"
    font.choose("", 12)
    for label in (plain, bold, styled):
        assert of(label) == 12 and label.font().family() == other.font().family(), label.text()
    assert bold.font().bold()


def test_what_comes_later_takes_its_sections_font(qtbot: QtBot, font: InterfaceFont) -> None:
    font.choose("", 0, (SectionFont("palettes", "", 14),))
    box = QWidget()
    qtbot.addWidget(box)
    column = QVBoxLayout(box)
    section(box, "palettes")
    plain, styled, note = QLabel("a"), QLabel("b"), QLabel("c")
    styled.setStyleSheet("color: red")
    note.setStyleSheet("color: red")
    relative(note, plus=-1, name="palettes")
    for label in (plain, styled, note):
        column.addWidget(label)
    dress(box)
    assert (of(plain), of(styled), of(note)) == (14, 14, 13)
    assert grown(100, "palettes") == 140 and grown(100) == 100


def test_the_dialogs_font_leaves_the_rest_alone(qtbot: QtBot, font: InterfaceFont) -> None:
    made = window(qtbot, font)
    font.choose("", 0, (SectionFont("dialogs", "", 16),))
    assert size() == 16, "the application's: Qt's own dialogs have it"
    menu = QMenu(made)
    menu.ensurePolished()
    assert of(menu) == 10
    assert {of(w) for w in (made, made.statusBar(), made.tabs.bar, made.menuBar())} == {10}
    assert made.start_page is not None and of(made.start_page) == 10
    assert section_font("palettes").pointSizeF() == 10


def stale(made: MainWindow, sized: tuple[SectionFont, ...] = SIZED) -> list[str]:
    """What shows another size than its section's."""
    sizes = dict.fromkeys(("", *FONT_SECTIONS), 10.0)
    sizes |= {font.section: font.size for font in sized}
    command = made.command_window
    return [
        f"{type(w).__name__} {w.objectName()} in {section_of(w)}: {of(w)}"
        for w in QApplication.allWidgets()
        if section_of(w) is not None
        # The command line gives its own; a close button has no text.
        and w is not command
        and not command.isAncestorOf(w)
        and type(w).__name__ != "QAbstractButton"
        # A help popup, there if the pointer rested on an icon meanwhile:
        # its command is a point smaller, and it has its own test.
        and not isinstance(w.parentWidget(), HelpPopup)
        # The start page's larger titles.
        and not (section_of(w) == "start_page" and w.font().weight() > QFont.Weight.Normal)
        and abs(of(w) - sizes[section_of(w) or ""]) > 0.01
    ]


@pytest.mark.parametrize("at_start", [True, False])
def test_every_widget_of_the_window_has_its_sections_font(
    qtbot: QtBot, font: InterfaceFont, at_start: bool
) -> None:
    if at_start:
        font.choose("", 0, SIZED)
    made = window(qtbot, font)
    made._options = replace(made._options, font_sections=SIZED)
    font.choose("", 0, SIZED)
    assert stale(made) == [], "the start page"
    made.command_actions.run("NEW")
    QApplication.processEvents()
    assert stale(made) == [], "a drawing"
    assert made.workspaces.discipline is not None
    built = made.workspaces.widgets(made.workspaces.discipline.name)
    assert built is not None and built.ribbon is not None
    for tab in range(built.ribbon.count()):
        built.ribbon.setCurrentIndex(tab)
    for dock in made.panels.values():
        dock.show()
        dock.raise_()
        QApplication.processEvents()
        assert stale(made) == [], dock.objectName()
    for theme in ("light", "dark"):
        made.apply_options(replace(made.options_values(), theme=theme))
        QApplication.processEvents()
        assert stale(made) == [], theme
    direct = Qt.FindChildOption.FindDirectChildrenOnly
    stacked = made.findChildren(QTabBar, options=direct)
    assert stacked and {section_of(bar) for bar in stacked} == {"palettes"}
    sections = {section_of(w) for w in made.findChildren(QWidget) if w.isVisible()}
    assert sections >= {"", "ribbon", "tabs", "palettes", "model_space", "status_bar"}
    # What is made as it opens: a group's panel, a palette slid out.
    panels = [g.name_panel for g in built.ribbon.groups if g.name_panel is not None]
    assert panels
    for panel in panels:
        panel.aboutToShow.emit()
        inside = [*panel.commands.values(), *panel.findChildren(QLabel)]
        assert inside and {of(w) for w in inside} == {section_font("ribbon").pointSizeF()}
    if made.layers_panel not in made.auto_hide.overlays:
        made.layers_panel.setFloating(False)
        assert made.auto_hide.unpin(made.layers_panel)
    overlay = made.auto_hide.overlays[made.layers_panel]
    assert of(overlay) == of(overlay.title_bar) == section_font("palettes").pointSizeF()
    made.auto_hide.expand(made.layers_panel)
    QApplication.processEvents()
    assert section_of(made.layers_panel.table) == "palettes"
    assert stale(made) == [], "panels"
    menu = QMenu(made)
    menu.ensurePolished()
    assert of(menu) == section_font("menus").pointSizeF() == 14 == of(made.menuBar())
    assert size() == 19, "the dialogs"
    font.choose("", 0)
    assert stale(made, ()) == [], "the general again"


def test_the_windows_of_a_section(qtbot: QtBot, font: InterfaceFont) -> None:
    """What opens apart from the window inherits nothing: each says whose
    it is."""
    made = window(qtbot, font)
    font.choose("", 0, SIZED)
    assert made.workspaces.discipline is not None
    built = made.workspaces.widgets(made.workspaces.discipline.name)
    assert built is not None and built.ribbon is not None and built.toolbars
    menus = built.ribbon.findChildren(IconList)
    assert menus
    ribbon = section_font("ribbon").pointSizeF()
    for shown in (*menus, *built.toolbars, made.recent_popup, made.recent_popup.panel.search):
        assert of(shown) == ribbon, shown.objectName()
    for menu in menus:
        menu.aboutToShow.emit()
        assert menu.buttons and {of(b) for b in menu.buttons} == {ribbon}
    for panel in (ViewPanel("top", made), LayoutsPanel(None, made)):
        labels = panel.findChildren(QLabel)
        assert labels and {of(w) for w in labels} == {section_font("menus").pointSizeF()}
    dialog = made.options_dialog()
    qtbot.addWidget(dialog)
    assert section_of(dialog) is None, "a window in none, over one that is"


def test_what_is_drawn_or_kept_in_a_font_follows(qtbot: QtBot, font: InterfaceFont) -> None:
    made = window(qtbot, font)
    made.command_actions.run("NEW")
    viewport = made._current_pane()
    assert viewport is not None
    before = viewport._navigation()
    font.choose("", 0, (SectionFont("model_space", "", 20), SectionFont("palettes", "", 15)))
    assert viewport._navigation() is not before, "the view cube's labels drawn again"
    grid = PropertyGrid()
    qtbot.addWidget(grid)
    section(grid, "palettes")
    grid.show_sections("One", [Section("general", "General", [("Layer", "0")])])
    title = grid.tree.topLevelItem(0)
    assert title is not None
    font.choose("", 0, (SectionFont("palettes", "", 18),))
    drawn = title.font(0).resolve(grid.tree.font())
    assert drawn.pointSizeF() == 18 and drawn.bold(), "filled at another size"
    budget = made.budget_panel
    heading = budget._heading("Total").font(0)
    font.choose("", 0, (SectionFont("palettes", "", 12),))
    drawn = heading.resolve(budget.table.font())
    assert drawn.pointSizeF() == 12 and drawn.bold()


def test_the_command_lines_font(qtbot: QtBot, font: InterfaceFont) -> None:
    made = window(qtbot, font).command_window
    mono, family = of(made.input), made.input.font().family()
    font.choose("", 0, (SectionFont("command_line", "Arq Test Mono", 20),))
    assert of(made.input) == mono * 2 and made.history.font().family() == "Arq Test Mono"
    assert made.font().family() != "Arq Test Mono", "its title, the interface's"
    assert of(made) > 20
    font.choose("Arq Test Family", 0)
    assert made.input.font().family() == family, "the general family is not its own"


def test_the_popups_and_the_ribbon_measure_by_their_section(
    qtbot: QtBot, font: InterfaceFont
) -> None:
    from arqstudiocad.ui.help_popup import HelpPopup

    popup = HelpPopup()
    qtbot.addWidget(popup)
    mono = popup.command.font().family()
    font.choose("", 0, (SectionFont("popups", "", 14), SectionFont("ribbon", "", 20)))
    assert (of(popup.name), of(popup.text), of(popup.command)) == (14, 14, 13)
    assert popup.command.font().family() == mono and popup.name.font().bold()
    made = window(qtbot, font)
    large = made.findChildren(LargeButton)
    assert large and all(b.height() > LARGE_HEIGHT for b in large), "made after it was chosen"
    assert of(made.quick_access) == 20


# Options > Font's second group


def test_a_section_is_chosen_seen_and_returned(qtbot: QtBot, font: InterfaceFont) -> None:
    d, applied = dialog(qtbot, font)
    table = d.font_sections
    assert list(table.families) == list(FONT_SECTIONS)
    assert d.sections_title.text() == "Font by section"
    assert table.sizes["menus"].spin.value() == 10 and not table.resets["menus"].isEnabled()
    table.sizes["menus"].more.click()
    assert font.sections == (SectionFont("menus", "", 10.5),)
    assert d.sections_title.text() == "Font by section (1 customized)"
    table.sizes["ribbon"].spin.setValue(12)
    assert [one.section for one in d.pending.font_sections] == ["ribbon", "menus"], "in order"
    assert d.sections_title.text() == "Font by section (2 customized)"
    d.font_size.setValue(8)
    assert table.sizes["tabs"].spin.value() == 8, "a section left alone follows"
    assert table.sizes["menus"].spin.value() == 10.5
    table.resets["menus"].click()
    assert table.sizes["menus"].spin.value() == 8 and not table.resets["menus"].isEnabled()
    d.apply_button.click()
    assert applied[-1].font_sections == (SectionFont("ribbon", "", 12),)
    table.resets["ribbon"].click()
    assert not font.sections
    d.cancel_button.click()
    assert font.sections == (SectionFont("ribbon", "", 12),), "what was applied"


def test_a_sections_family(qtbot: QtBot, font: InterfaceFont) -> None:
    kept = (SectionFont("palettes", "No Such Font"),)
    d, _ = dialog(qtbot, font, Options(font_sections=kept))
    table = d.font_sections
    assert table.families["palettes"].currentText() == "No Such Font (not installed)"
    assert table.families["menus"].currentText() == "As the general font"
    assert table.families["command_line"].currentText() == "Default (monospaced)"
    assert table.families["palettes"].count() >= table.families["command_line"].count()
    table.families["palettes"].setCurrentIndex(0)
    assert font.sections == () and d.pending == DEFAULTS
    table.sizes["palettes"].spin.setValue(20)
    assert not table.sizes["palettes"].more.isEnabled()
    d.reset_button.click()
    assert font.sections == ()


def test_the_groups_fold(qtbot: QtBot, font: InterfaceFont) -> None:
    d, _ = dialog(qtbot, font)
    d.show()
    folds = d.findChildren(FoldButton)
    assert [fold.text() for fold in folds] == ["Interface font", "Font by section"]
    assert d.font_family.isVisible() and d.font_sections.isVisible()
    d.sections_title.click()
    assert not d.font_sections.isVisible() and d.font_family.isVisible()
    d.sections_title.click()
    assert d.font_sections.isVisible()


def test_the_sections_are_kept(tmp_path: Path) -> None:
    settings = QSettings(str(tmp_path / "s.ini"), QSettings.Format.IniFormat)
    own = (SectionFont("ribbon", "Some Font", 12.5), SectionFont("menus", "", 9))
    save_options(settings, Options(font_sections=own), ("font_sections",))
    settings.sync()
    assert saved_options(settings).font_sections == own
    save_options(settings, DEFAULTS, ("font_sections",))
    assert settings.allKeys() == []
    for text, read in (
        ("no", ()),
        ("[1]", ()),
        ('{"ribbon": 3, "other": {"size": 9}, "menus": {"family": "", "size": 0}}', ()),
        ('{"tabs": {"size": 99, "family": "A"}}', (SectionFont("tabs", "A"),)),
        ('{"tabs": {"size": 9, "family": 4}}', (SectionFont("tabs", "", 9),)),
    ):
        settings.setValue("options/font_sections", text)
        assert saved_options(settings).font_sections == read, text


def test_the_window_applies_the_sections(qtbot: QtBot, font: InterfaceFont) -> None:
    made = window(qtbot, font)
    own = (SectionFont("status_bar", "", 13),)
    made.apply_options(replace(made.options_values(), font_sections=own))
    assert of(made.statusBar()) == 13 and of(made.tabs.bar) == 10
