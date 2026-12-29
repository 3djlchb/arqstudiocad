"""The help popup every icon shows (ADR 0067 D2, D3)."""

import json
from collections.abc import Iterator

import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, QRect, Qt
from PySide6.QtGui import QAction, QCursor, QEnterEvent, QFocusEvent, QHelpEvent, QKeySequence
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (
    QApplication,
    QLineEdit,
    QPushButton,
    QToolBar,
    QToolButton,
    QToolTip,
    QWidget,
)
from pytestqt.qtbot import QtBot
from test_workspaces import make_window, ribbon, switcher

from arqstudiocad.i18n import set_language
from arqstudiocad.paths import icons_dir
from arqstudiocad.ui import help_popup
from arqstudiocad.ui.command_help import (
    COMMANDS,
    help_for,
    help_key,
    help_names,
    help_texts,
)
from arqstudiocad.ui.help_popup import (
    Explained,
    HelpPopup,
    Side,
    explain,
    help_popups,
    place,
)
from arqstudiocad.ui.ribbon import IconList
from arqstudiocad.ui.ribbon_controls import TextHeightControl
from arqstudiocad.ui.view_cube import button_tips
from arqstudiocad.ui.viewport import NAVIGATION_HELP, Viewport
from arqstudiocad.workspaces import MENU_PREFIX

SCREEN = QRect(0, 0, 1000, 800)
#: The windows of :func:`a_button`, alive until the test ends.
KEPT: list[QWidget] = []


@pytest.fixture(autouse=True)
def _soon(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    # Away from every window: Qt sends its own Enter to what opens under it.
    QCursor.setPos(790, 790)
    monkeypatch.setattr(help_popup, "REST", 30)
    monkeypatch.setattr(help_popup, "REST_WARM", 1)
    yield
    help_popups().withdraw()
    KEPT.clear()


def enter(widget: QWidget) -> None:
    at = QPointF(2, 2)
    QApplication.sendEvent(widget, QEnterEvent(at, at, widget.mapToGlobal(at)))


def leave(widget: QWidget) -> None:
    QApplication.sendEvent(widget, QEvent(QEvent.Type.Leave))


def shown(qtbot: QtBot) -> HelpPopup:
    qtbot.waitUntil(lambda: help_popups().popup is not None)
    popup = help_popups().popup
    assert popup is not None
    return popup


def a_button(qtbot: QtBot, key: str = "CIRCLE") -> QToolButton:
    window = QWidget()
    KEPT.append(window)
    qtbot.addWidget(window)
    window.resize(300, 100)
    button = QToolButton(window)
    action = QAction("&Circle…", button)
    action.setShortcut(QKeySequence("Ctrl+K"))
    button.setDefaultAction(action)
    explain(button, key)
    window.show()
    return button


def explained(widget: QWidget) -> list[Explained]:
    return widget.findChildren(Explained, options=Qt.FindChildOption.FindDirectChildrenOnly)


def test_it_says_the_name_what_it_does_and_the_command(qtbot: QtBot) -> None:
    button = a_button(qtbot)
    enter(button)
    assert help_popups().popup is None, "after a pause, not at once"
    popup = shown(qtbot)
    # As the system and its language write it: "Control+K", "⌘K".
    keys = QKeySequence("Ctrl+K").toString(QKeySequence.SequenceFormat.NativeText)
    assert popup.name.text() == f"Circle ({keys})" and popup.name.font().bold()
    assert popup.text.text() == help_texts()["CIRCLE"]
    assert popup.command.text() == "CIRCLE" and popup.command.isVisible()
    assert popup.line.isVisible() and not popup.note.isVisible()
    assert button.accessibleDescription() == help_texts()["CIRCLE"]
    # Every line of the text fits.
    for label in (popup.name, popup.text, popup.command):
        assert label.height() >= label.heightForWidth(label.width())
        assert popup.rect().contains(label.geometry())


def test_an_icon_that_runs_no_command_has_no_third_part(qtbot: QtBot) -> None:
    enter(a_button(qtbot, "control:current_layer"))
    popup = shown(qtbot)
    assert not popup.command.isVisible() and not popup.line.isVisible()


def test_it_never_takes_the_focus_or_a_click(qtbot: QtBot) -> None:
    button = a_button(qtbot)
    field = QLineEdit(button.window())
    field.show()
    field.setFocus()
    enter(button)
    popup = shown(qtbot)
    assert popup.windowFlags() & Qt.WindowType.WindowTransparentForInput
    assert popup.testAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
    assert popup.focusPolicy() == Qt.FocusPolicy.NoFocus


@pytest.mark.parametrize("ends", ["leave", "press", "press elsewhere", "esc", "wheel", "hide"])
def test_what_ends_it(qtbot: QtBot, ends: str) -> None:
    button = a_button(qtbot)
    other = QPushButton(button.window())
    other.move(100, 0)
    other.show()
    enter(button)
    shown(qtbot)
    if ends == "leave":
        leave(button)
    elif ends == "press":
        QTest.mousePress(button, Qt.MouseButton.LeftButton)
    elif ends == "press elsewhere":
        QTest.mousePress(other, Qt.MouseButton.LeftButton)
    elif ends == "esc":
        QTest.keyClick(other, Qt.Key.Key_Escape)
    elif ends == "wheel":
        QApplication.sendEvent(other, QEvent(QEvent.Type.Wheel))
    else:
        button.hide()
    assert help_popups().popup is None and help_popups().owner is None


def test_qt_s_own_tooltip_does_not_show_too(qtbot: QtBot) -> None:
    button = a_button(qtbot)
    at = QPoint(2, 2)
    QApplication.sendEvent(button, QHelpEvent(QEvent.Type.ToolTip, at, button.mapToGlobal(at)))
    assert QToolTip.text() == ""
    # An icon without a text keeps it.
    plain = a_button(qtbot, "NOTHING")
    QApplication.sendEvent(plain, QHelpEvent(QEvent.Type.ToolTip, at, plain.mapToGlobal(at)))
    assert QToolTip.text() == "Circle"
    QToolTip.hideText()


def test_leaving_before_the_pause_shows_nothing(qtbot: QtBot) -> None:
    button = a_button(qtbot)
    enter(button)
    leave(button)
    qtbot.wait(80)
    assert help_popups().popup is None


def test_another_key_leaves_it(qtbot: QtBot) -> None:
    button = a_button(qtbot)
    enter(button)
    shown(qtbot)
    QTest.keyClick(button.window(), Qt.Key.Key_A)
    assert help_popups().popup is not None


def test_the_next_icon_s_comes_sooner(qtbot: QtBot, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(help_popup, "WARM_FOR", 60.0)
    first = a_button(qtbot)
    second = QToolButton(first.window())
    explain(second, "LINE")
    second.move(100, 0)
    second.show()
    enter(first)
    shown(qtbot)
    monkeypatch.setattr(help_popup, "REST", 60_000)
    leave(first)
    enter(second)
    assert shown(qtbot).text.text() == help_texts()["LINE"]


def test_the_keyboard_s_focus_shows_it_and_a_click_s_does_not(qtbot: QtBot) -> None:
    button = a_button(qtbot)
    QApplication.sendEvent(
        button, QFocusEvent(QEvent.Type.FocusIn, Qt.FocusReason.MouseFocusReason)
    )
    assert help_popups().owner is None
    QApplication.sendEvent(button, QFocusEvent(QEvent.Type.FocusIn, Qt.FocusReason.TabFocusReason))
    shown(qtbot)
    QApplication.sendEvent(button, QFocusEvent(QEvent.Type.FocusOut, Qt.FocusReason.TabFocusReason))
    assert help_popups().popup is None


def test_a_button_gone_before_the_pause_shows_nothing(qtbot: QtBot) -> None:
    window = QWidget()
    qtbot.addWidget(window)
    button = QToolButton(window)
    explain(button, "LINE")
    window.show()
    enter(button)
    button.deleteLater()
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    qtbot.wait(80)
    assert help_popups().popup is None


def test_its_place_is_beside_and_inside_the_screen() -> None:
    size = QRect(0, 0, 200, 100)
    icon = QRect(300, 300, 26, 26)
    assert place(size, icon, Side.BELOW, SCREEN) == QPoint(300, 332)
    assert place(size, icon, Side.ABOVE, SCREEN) == QPoint(300, 194)
    assert place(size, icon, Side.RIGHT, SCREEN) == QPoint(332, 300)
    assert place(size, icon, Side.LEFT, SCREEN) == QPoint(94, 300)
    # Where the screen ends: the opposite side, or moved in.
    assert place(size, QRect(300, 770, 26, 26), Side.BELOW, SCREEN).y() == 664
    assert place(size, QRect(300, 4, 26, 26), Side.ABOVE, SCREEN).y() == 36
    assert place(size, QRect(970, 300, 26, 26), Side.RIGHT, SCREEN).x() == 764
    assert place(size, QRect(4, 300, 26, 26), Side.LEFT, SCREEN).x() == 36
    assert place(size, QRect(970, 300, 26, 26), Side.BELOW, SCREEN).x() == 800
    # A screen left of the first one, with negative coordinates.
    left = QRect(-1000, 0, 1000, 800)
    assert place(size, QRect(-20, 300, 20, 20), Side.BELOW, left) == QPoint(-200, 326)


def test_a_list_s_icons_show_theirs_clear_of_the_list(qtbot: QtBot) -> None:
    """Beside a large button's list, whose rows have names; under a small
    one's, a row of icons."""
    actions = {name: QAction(name) for name in ("LINE", "CIRCLE")}
    owner = QWidget()
    qtbot.addWidget(owner)
    for large in (True, False):
        menu = IconList(actions, large, owner)
        menu.popup(QPoint(50, 50))
        second = menu.buttons[1]
        enter(second)
        popup = shown(qtbot)
        assert popup.text.text() == help_texts()["CIRCLE"]
        if large:
            assert popup.x() >= menu.x() + menu.width()
        else:
            assert popup.y() >= menu.y() + menu.height()
            assert popup.x() == second.mapToGlobal(QPoint(0, 0)).x()
        menu.close()
        assert help_popups().popup is None


def toolbar_buttons(bar: QToolBar) -> list[QWidget]:
    return [bar.widgetForAction(a) for a in bar.actions() if not a.isSeparator()]


def test_every_icon_of_every_place_has_its_text(qtbot: QtBot) -> None:
    """An icon is not finished without its text (ADR 0067 D3)."""
    window = make_window(qtbot)
    places: list[tuple[str, QWidget]] = []
    lists: list[IconList] = []
    for group in ribbon(window).groups:
        where = group.group.name
        places += [(where, button) for button in group.buttons]
        for control in group.controls.values():
            # One made of several, as the Hatch tab's patterns: each of them.
            parts = getattr(control, "parts", None)
            places += [(where, part) for part in (parts() if parts else [control])]
        if group.gear is not None:
            places.append((where, group.gear))
        if group.name_panel is not None:
            group.name_panel.aboutToShow.emit()
            places += [(where, w) for w in group.name_panel.commands.values()]
            for control in group.name_panel.controls.values():
                parts = getattr(control, "parts", None)
                places += [(where, part) for part in (parts() if parts else [control])]
        lists += [menu for button in group.buttons if isinstance(menu := button.menu(), IconList)]
    assert len(places) > 60 and len(lists) > 5
    places += [("quick access", w) for w in toolbar_buttons(window.quick_access)]
    switcher(window).show(None, "classic")
    built = switcher(window).widgets("drafting") or next(iter(switcher(window)._built.values()))
    assert built.toolbars
    for bar in built.toolbars:
        places += [(bar.objectName(), w) for w in toolbar_buttons(bar)]
    status = window.statusBar().findChildren(QToolButton)
    switches = [button for button in status if button is not window.workspaces.button]
    assert len(switches) == 18, "the unit, the annotations' and a viewport's among them"
    places += [("status bar", button) for button in switches]
    places.append(("tabs", window.start_page_button))
    for menu in lists:  # those that a list opens beside it join as it is made
        menu.aboutToShow.emit()
        beside = [branch.menu_beside for branch in menu.branches]
        lists += beside
        inside = sum(len(one.items) for one in beside)
        assert len(menu.buttons) - len(beside) + inside == len(menu.items) > 1
        places += [("list", button) for button in menu.buttons]
    for where, widget in places:
        found = explained(widget)
        assert len(found) == 1, (where, widget.objectName(), widget.accessibleName())
        said = found[0].source()
        assert said is not None, (where, widget.objectName())
        assert said.name and said.text, (where, widget.objectName())
        assert widget.accessibleDescription() == said.text
    assert set(NAVIGATION_HELP) == set(button_tips())
    assert set(NAVIGATION_HELP.values()) <= set(help_texts())


def test_every_command_of_the_menus_has_its_text(qtbot: QtBot) -> None:
    """Any of them can be put on a toolbar or the ribbon by the user."""
    actions = make_window(qtbot).command_actions
    texts = help_texts()
    for shown_by in (actions.by_command.values(), actions.view_actions.values()):
        for action in shown_by:
            assert help_key(action) in texts, action.objectName()


def test_the_texts_are_sentences_that_name_real_commands(qtbot: QtBot) -> None:
    texts = help_texts()
    for key, text in texts.items():
        assert text[0].isupper() and text.endswith(".") and len(text) <= 130, key
        assert "  " not in text, key
    assert set(help_names()) <= set(texts) and set(COMMANDS) <= set(texts)
    # What a popup names can be typed.
    registry = make_window(qtbot).runner.registry
    for key in texts:
        said = help_for(key)
        assert said is not None
        if said.command:
            assert registry.find(said.command.split(" ")[0]) is not None, said.command


def test_it_follows_the_language(qtbot: QtBot) -> None:
    window = make_window(qtbot)
    try:
        window.change_language("es")
        button = window.drafting_bar.osnap_button
        assert button.accessibleDescription().startswith("Fija el cursor")
        enter(button)
        popup = shown(qtbot)
        assert popup.name.text() == "Referencias a objetos (F3)"
        assert popup.text.text().endswith("Clic derecho para elegirlas.")
    finally:
        set_language("en")


def test_a_button_that_remembers_explains_what_it_shows(qtbot: QtBot) -> None:
    window = make_window(qtbot)
    remembering = [
        (button, menu)
        for group in ribbon(window).groups
        for button in group.buttons
        if isinstance(menu := button.menu(), IconList)
        and any(d.remember and button.defaultAction() is not None for d in group.group.dropdowns)
    ]
    assert remembering
    button, menu = remembering[0]
    other = next(a for a in menu.items if a is not button.defaultAction())
    menu.popup(QPoint(0, 0))
    menu.buttons[menu.items.index(other)].click()
    assert button.defaultAction() is other
    said = explained(button)[0].source()
    assert said is not None and said.text == help_texts()[help_key(other)]
    window.runner.cancel()


def test_under_the_ribbon_never_over_its_icons(qtbot: QtBot) -> None:
    window = make_window(qtbot)
    window.show()
    shown_ribbon = ribbon(window)
    button = next(b for g in shown_ribbon.tab_groups("home") for b in g.buttons if b.isVisible())
    enter(button)
    popup = shown(qtbot)
    foot = shown_ribbon.mapToGlobal(QPoint(0, shown_ribbon.height())).y()
    assert popup.y() >= foot


def test_the_navigation_bar_s_buttons_show_it(qtbot: QtBot) -> None:
    window = make_window(qtbot)
    window.resize(700, 700)
    window.show()
    window.runner.execute("NEW")
    # Without the panels at the right: room beside the bar, however wide the font.
    for panel in (window.properties_panel, window.history_panel):
        panel.hide()
    QApplication.processEvents()
    viewport = window._current_view()
    assert isinstance(viewport, Viewport)
    hits = {str(h.target[0]): h for h in viewport._navigation().hits}
    for name, key in NAVIGATION_HELP.items():
        xs, ys = zip(*hits[name].polygon, strict=True)
        at = QPointF(sum(xs) / len(xs), sum(ys) / len(ys))
        assert viewport._over_control(at)
        popup = shown(qtbot)
        assert popup.text.text() == help_texts()[key]
        assert popup.x() + popup.width() <= viewport.mapToGlobal(QPointF(min(xs), 0)).x()
    assert not viewport._over_control(QPointF(40, 400))
    assert help_popups().popup is None


def is_height(control: QWidget) -> bool:
    return isinstance(control, TextHeightControl)


def test_the_height_a_style_fixes_says_why_it_is_off(qtbot: QtBot) -> None:
    window = make_window(qtbot)
    window.runner.execute("NEW")
    control = next(c for g in ribbon(window).groups for c in g.controls.values() if is_height(c))
    assert isinstance(control, TextHeightControl)
    said = explained(control)[0].source()
    assert said is not None and said.note == ""
    control._fixed_by = "Titles"
    said = explained(control)[0].source()
    assert said is not None and "Titles" in said.note


def test_the_spanish_pack_has_every_text() -> None:
    pack = json.loads(
        (icons_dir().parents[1] / "python/arqstudiocad/locales/es/ui.json").read_text("utf-8")
    )
    missing = [t for t in [*help_texts().values(), *help_names().values()] if t not in pack]
    assert not missing
    assert MENU_PREFIX + "recent_files" in help_texts()
