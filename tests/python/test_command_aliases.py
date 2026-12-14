"""Interface Settings' Command Aliases page (ADR 0055 D4), as AutoCAD's
ALIASEDIT and acad.pgp: the user adds, changes and deletes aliases of
their own and turns built-in ones off; one set for every workspace, kept
in their settings and used by the command line at once."""

from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QDialog
from pytestqt.qtbot import QtBot
from test_commands import FakeUi, harness
from test_workspaces import make_window, with_bim

from arqstudiocad.commands import CommandRegistry
from arqstudiocad.commands.aliases import AliasRow, AliasSettings
from arqstudiocad.commands.builtin import builtin_registry
from arqstudiocad.events import CommandCancelled, CommandStarted
from arqstudiocad.i18n import current_language, set_language, tr
from arqstudiocad.i18n import fold_name as fold
from arqstudiocad.ui import main_window as main_window_module
from arqstudiocad.ui.interface_settings_dialog import (
    ALIASES_PAGE,
    ALL,
    ENGLISH,
    LANGUAGE,
    OFF,
    WITHOUT,
    YOURS,
    AliasesPage,
    Choices,
    InterfaceSettingsDialog,
    ask_interface_settings,
)
from arqstudiocad.ui.main_window import ALIASES_SETTING, MainWindow
from arqstudiocad.workspaces import builtin_workspaces, default_toolbars

CAD = next(d for d in builtin_workspaces() if d.name == "cad")


@pytest.fixture
def spanish() -> Iterator[None]:
    """Spanish active, as the user who adds Spanish names."""
    before = current_language()
    set_language("es")
    yield
    set_language(before)


def found(registry: CommandRegistry, typed: str) -> str | None:
    command = registry.find(typed)
    return None if command is None else command.name


# What the command line finds


def test_the_settings_are_kept_as_json_and_read_back_defensively() -> None:
    settings = AliasSettings({"rr": "rectang", "Círc": "CIRCLE"}, frozenset({"l"}))
    assert settings.user == {"RR": "RECTANG", "CIRC": "CIRCLE"}, "folded as typed names"
    assert settings.disabled == {"L"}
    assert AliasSettings.from_json(settings.to_json()) == settings
    assert not settings.empty and AliasSettings().empty
    assert not AliasSettings({}, frozenset({"L"})).empty, "turning off is a change"
    for damaged in (None, 3, "", "{", "[]", '{"user": [1], "disabled": "L"}'):
        assert AliasSettings.from_json(damaged) == AliasSettings(), damaged
    mixed = '{"user": {"RR": "RECTANG", "X": 2}, "disabled": ["L", 5]}'
    assert AliasSettings.from_json(mixed) == AliasSettings({"RR": "RECTANG"}, frozenset({"L"}))


def test_user_aliases_are_found_and_built_in_ones_turned_off(spanish: None) -> None:
    registry = builtin_registry()
    assert found(registry, "L") == "LINE" and found(registry, "linea") == "LINE"
    registry.set_alias_settings(
        AliasSettings(
            {"RR": "RECTANG", "C": "COPY", "NOPE": "NO_SUCH_COMMAND", "LINE": "CIRCLE"},
            frozenset({"L", "LINEA", "CIRCLE"}),
        )
    )
    assert found(registry, "rr") == "RECTANG", "the user's alias"
    assert found(registry, "c") == "COPY", "replaces CIRCLE's built-in C"
    assert found(registry, "L") is None, "an English alias turned off"
    assert found(registry, "_L") == "LINE", "_ still finds it: scripts stay portable"
    assert found(registry, "línea") is None, "a Spanish name turned off"
    assert found(registry, "LINE") == "LINE", "a command's name is never an alias"
    assert found(registry, "CIRCLE") == "CIRCLE", "nor is it turned off"
    assert found(registry, "nope") is None, "an alias of no command is dropped"
    assert registry.alias_settings == AliasSettings(
        {"RR": "RECTANG", "C": "COPY"}, frozenset({"L", "LINEA"})
    )
    names = registry.names()
    assert "RR" in names and "L" not in names and "LINEA" not in names
    assert "LINE" in names and "C" in names
    registry.set_alias_settings(AliasSettings())
    assert found(registry, "L") == "LINE" and found(registry, "C") == "CIRCLE"


def test_the_command_line_runs_a_user_alias() -> None:
    registry = builtin_registry()
    registry.set_alias_settings(AliasSettings({"RR": "RECTANG"}))
    h = harness(registry=registry)
    h.run("RR")
    assert h.of(CommandStarted) == [CommandStarted("RECTANG")]


def test_an_alias_is_refused_with_its_reason() -> None:
    registry = builtin_registry()
    mine = AliasSettings({"RR": "RECTANG"})
    assert registry.alias_problem("CC", "COPY", settings=mine) is None
    assert registry.alias_problem("L", "CIRCLE", settings=mine) is None, "replaces a built-in one"
    assert registry.alias_problem("-RR2", "RECTANG", settings=mine) is None
    assert registry.alias_problem("ña", "COPY", settings=mine) is None, "folded, as names are"
    refused = {
        ("", "COPY"): "An alias is letters",
        ("C C", "COPY"): "An alias is letters",
        ("A-B", "COPY"): "An alias is letters",
        ("Ω", "COPY"): "An alias is letters",
        ("_CC", "COPY"): "cannot start with an underscore",
        ("CC", "NOTACOMMAND"): "There is no command NOTACOMMAND.",
        ("LINE", "COPY"): "LINE is the name of a command.",
        ("rr", "COPY"): "RR is already a user alias of RECTANG.",
    }
    for (alias, command), reason in refused.items():
        problem = registry.alias_problem(alias, command, settings=mine)
        assert problem is not None and reason in problem, (alias, problem)
    assert registry.alias_problem("RR", "COPY", replacing="RR", settings=mine) is None


def test_every_alias_is_listed_with_its_language_and_origin(spanish: None) -> None:
    registry = builtin_registry()
    rows = registry.alias_rows(AliasSettings({"RR": "RECTANG", "L": "CIRCLE"}, frozenset({"CO"})))
    assert AliasRow("L", "LINE", "en", False, enabled=False) in rows, "replaced"
    assert AliasRow("CO", "COPY", "en", False, enabled=False) in rows, "turned off"
    assert AliasRow("CP", "COPY", "en", False) in rows
    assert AliasRow("LINEA", "LINE", "es", False) in rows
    assert AliasRow("RR", "RECTANG", "", True) in rows
    assert AliasRow("L", "CIRCLE", "", True) in rows
    assert not any(row.alias == row.command for row in rows), "names are not aliases"
    english = {(r.alias, r.command) for r in rows if r.language == "en"}
    assert english == {
        (alias, command.name)
        for command in (registry.find(n) for n in registry.command_names())
        if command is not None
        for alias in command.aliases
    }


# The page


def make_dialog(qtbot: QtBot, window: MainWindow) -> InterfaceSettingsDialog:
    dialog = InterfaceSettingsDialog(
        CAD, (), {}, window.command_actions.by_command, ALIASES_PAGE, None, window.runner.registry
    )
    qtbot.addWidget(dialog)
    assert dialog.aliases is not None
    assert dialog.pages.currentWidget() is dialog.aliases, "opened at its page"
    assert dialog.pages.tabText(1) == tr("Command Aliases")
    return dialog


def column(page: AliasesPage, index: int) -> list[str]:
    return [row[index] for row in page.shown()]


def test_the_page_lists_sorts_searches_and_filters(qtbot: QtBot, spanish: None) -> None:
    window = make_window(qtbot)
    window.runner.registry.set_alias_settings(AliasSettings({"RR": "RECTANG"}, frozenset({"CO"})))
    dialog = make_dialog(qtbot, window)
    page = dialog.aliases
    assert page is not None
    aliases = column(page, 0)
    assert aliases == sorted(aliases) and {"L", "LINEA", "RR", "CO"} <= set(aliases)
    rr = page.shown()[aliases.index("RR")]
    assert rr == ("RR", "RECTANG", "Rectángulo", "—", "Usuario")
    line = page.shown()[aliases.index("L")]
    assert line == ("L", "LINE", "Línea", "EN", "Predefinido")
    assert page.shown()[aliases.index("CO")][4] == "Predefinido, desactivado"
    page.sort.setCurrentIndex(page.sort.findData("command"))
    commands = column(page, 1)
    assert commands == sorted(commands)
    page.search.setText("línea")
    assert {"L", "LINEA", "PL"} <= set(column(page, 0)), "by the shown name too: Polilínea"
    assert all("LINEA" in fold(f"{r[0]} {r[1]} {r[2]}") for r in page.shown())
    page.search.setText("rectang")
    assert {"RR", "REC"} <= set(column(page, 0)), "by the command"
    assert all("RECTANG" in fold(f"{r[0]} {r[1]} {r[2]}") for r in page.shown())
    page.search.clear()
    filters: dict[str, Callable[[tuple[str, ...]], bool]] = {
        ENGLISH: lambda r: r[3] == "EN",
        LANGUAGE: lambda r: r[3] == "ES",
        YOURS: lambda r: r[4] == "Usuario",
        OFF: lambda r: r[4] == "Predefinido, desactivado",
    }
    for shown, belongs in filters.items():
        page.show_list.setCurrentIndex(page.show_list.findData(shown))
        rows = page.shown()
        assert rows and all(belongs(row) for row in rows), shown
    page.show_list.setCurrentIndex(page.show_list.findData(WITHOUT))
    without = column(page, 1)
    assert "MENUBAR" in without and "LINE" not in without and "ALIASEDIT" not in without
    assert set(column(page, 0)) == {""}
    page.show_list.setCurrentIndex(page.show_list.findData(ALL))
    assert len(page.shown()) == len(aliases)


def test_the_page_adds_changes_deletes_and_turns_off(qtbot: QtBot) -> None:
    window = make_window(qtbot)
    dialog = make_dialog(qtbot, window)
    page = dialog.aliases
    assert page is not None
    assert not page.defaults_button.isEnabled(), "nothing to restore"
    page.alias_edit.setText("rr")
    page.command_box.setCurrentText("RECTANG")
    page.new_button.click()
    assert page.settings() == AliasSettings({"RR": "RECTANG"})
    assert page.shown()[page.table.currentRow()][0] == "RR", "the new row is chosen"
    assert page.change_button.isEnabled() and page.remove_button.text() == "&Delete"
    page.alias_edit.setText("R2")
    page.command_box.setCurrentText("CIRCLE")
    page.change_button.click()
    assert page.settings() == AliasSettings({"R2": "CIRCLE"})
    page.command_box.setCurrentText("ZOOM")
    page.change_button.click()
    assert page.settings() == AliasSettings({"R2": "ZOOM"}), "same alias, another command"
    page.command_box.setCurrentText("CIRCLE")
    page.change_button.click()
    page.alias_edit.setText("LINE")
    page.new_button.click()
    assert page.hint.text() == "LINE is the name of a command."
    assert "highlight" in page.hint.styleSheet(), "a refusal stands out"
    assert page.settings() == AliasSettings({"R2": "CIRCLE"}), "nothing added"
    page.choose("R2")
    page.remove_button.click()
    assert page.settings() == AliasSettings()
    page.choose("L")
    assert not page.change_button.isEnabled(), "a built-in alias is not changed"
    assert page.remove_button.text() == "Turn O&ff"
    page.remove_button.click()
    assert page.settings() == AliasSettings({}, frozenset({"L"}))
    assert page.remove_button.text() == "Turn O&n", "still chosen, now off"
    page.remove_button.click()
    assert page.settings() == AliasSettings()
    page.remove_button.click()
    page.alias_edit.setText("ZZ")
    page.command_box.setCurrentText("ZOOM")
    page.new_button.click()
    assert page.defaults_button.isEnabled()
    page.defaults_button.click()
    assert page.settings() == AliasSettings()
    assert window.runner.registry.alias_settings == AliasSettings(), "nothing applied before OK"


def test_without_commands_the_page_is_not_shown(qtbot: QtBot) -> None:
    window = make_window(qtbot)
    dialog = InterfaceSettingsDialog(CAD, (), {}, window.command_actions.by_command, ALIASES_PAGE)
    qtbot.addWidget(dialog)
    assert dialog.aliases is None and dialog.pages.count() == 1
    assert dialog.choices().aliases is None


def test_ok_gives_the_aliases_and_cancel_none(
    qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    window = make_window(qtbot)
    registry = window.runner.registry
    actions = window.command_actions.by_command

    def accept(self: InterfaceSettingsDialog) -> QDialog.DialogCode:
        assert self.aliases is not None
        self.aliases.alias_edit.setText("RR")
        self.aliases.command_box.setCurrentText("RECTANG")
        self.aliases.new_button.click()
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(InterfaceSettingsDialog, "exec", accept)
    chosen = ask_interface_settings(None, CAD, (), {}, actions, ALIASES_PAGE, registry)
    assert chosen is not None and chosen.aliases == AliasSettings({"RR": "RECTANG"})
    monkeypatch.setattr(InterfaceSettingsDialog, "exec", lambda self: QDialog.DialogCode.Rejected)
    assert ask_interface_settings(None, CAD, (), {}, actions, ALIASES_PAGE, registry) is None


# The window


def test_aliasedit_asks_the_ui_or_says_it_cannot() -> None:
    ui = FakeUi()
    h = harness(ui)
    h.run("ALIASEDIT")
    assert ui.asked == ["interface settings aliases"]
    h = harness()
    h.run("ALIASEDIT")
    assert h.of(CommandCancelled) == [
        CommandCancelled("ALIASEDIT", "Interface Settings is not available here.")
    ]


def test_the_window_applies_keeps_and_forgets_the_aliases(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = str(tmp_path / "settings.ini")
    # The window's own services, so that ALIASEDIT reaches it.
    window = MainWindow(QSettings(path, QSettings.Format.IniFormat))
    qtbot.addWidget(window)
    asked: list[object] = []
    mine = AliasSettings({"RR": "RECTANG"}, frozenset({"L"}))

    def ask(*args: object) -> Choices:
        asked.append(args)
        return Choices((), {}, mine)

    monkeypatch.setattr(main_window_module, "ask_interface_settings", ask)
    window.runner.execute("ALIASEDIT")
    assert asked[-1] == (
        window,
        CAD,
        (),
        {},
        window.command_actions.by_command,
        ALIASES_PAGE,
        window.runner.registry,
        default_toolbars(CAD),
    )
    assert window.runner.registry.find("RR") is not None, "used at once"
    assert window.runner.registry.find("L") is None
    again = make_window(qtbot, QSettings(path, QSettings.Format.IniFormat))
    assert again.runner.registry.alias_settings == mine, "kept for the next session"
    monkeypatch.setattr(main_window_module, "ask_interface_settings", lambda *_: None)
    again.show_interface_settings(ALIASES_PAGE)
    assert again.runner.registry.alias_settings == mine, "Cancel changes nothing"
    monkeypatch.setattr(
        main_window_module, "ask_interface_settings", lambda *_: Choices((), {}, AliasSettings())
    )
    again.show_interface_settings(ALIASES_PAGE)
    assert again.runner.registry.alias_settings == AliasSettings()
    assert not QSettings(path, QSettings.Format.IniFormat).contains(ALIASES_SETTING), (
        "the built-in aliases alone leave no setting"
    )


def test_a_damaged_setting_leaves_the_built_in_aliases(qtbot: QtBot, tmp_path: Path) -> None:
    settings = QSettings(str(tmp_path / "s.ini"), QSettings.Format.IniFormat)
    settings.setValue(ALIASES_SETTING, "{not json")
    window = make_window(qtbot, settings)
    assert window.runner.registry.alias_settings == AliasSettings()
    assert window.runner.registry.find("L") is not None


def test_aliases_are_one_set_for_every_workspace(qtbot: QtBot, tmp_path: Path) -> None:
    """Unlike the ribbon, kept per workspace: a typed name is the same
    command wherever the user is (ADR 0055 D3)."""
    settings = QSettings(str(tmp_path / "s.ini"), QSettings.Format.IniFormat)
    settings.setValue(ALIASES_SETTING, AliasSettings({"RR": "RECTANG"}).to_json())
    window = make_window(qtbot, settings, with_bim())
    for discipline in ("cad", "bim", "cad"):
        window.workspaces.show(discipline, None)
        assert window.workspaces.discipline is not None
        assert window.workspaces.discipline.name == discipline
        assert window.runner.registry.find("RR") is not None, discipline


def test_a_new_registry_starts_with_the_built_in_aliases() -> None:
    assert CommandRegistry().alias_settings == AliasSettings()
    assert builtin_registry().alias_settings == AliasSettings()
