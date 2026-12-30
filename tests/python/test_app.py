import os
import shutil
from pathlib import Path

import pytest
from pytestqt.qtbot import QtBot
from ui_fakes import QuietUi

from arqstudiocad import _core
from arqstudiocad.__main__ import main
from arqstudiocad.application import choose_language, desktop_file_name
from arqstudiocad.check import check_resources, run_checks
from arqstudiocad.i18n import current_language
from arqstudiocad.paths import icons_dir
from arqstudiocad.product import APP_ID
from arqstudiocad.ui.main_window import MainWindow


def test_check_passes_from_source_tree(qtbot: QtBot) -> None:
    results = run_checks()
    failed = [r for r in results if not r.ok]
    assert [r.name for r in results] == [
        "native core",
        "language packs",
        "credits (AUTHORS)",
        "Qt",
        "resources",
        "settings",
    ]
    assert not failed, failed


def test_check_fails_without_every_icon(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The packages carried three of the icons' seventeen folders, and the
    self-check passed (reference machine, 2026-12-28)."""
    kept = ("icons_actions", "icons_draw", "icons_layers")
    for folder in kept:
        shutil.copytree(icons_dir() / folder, tmp_path / folder)
    monkeypatch.setattr("arqstudiocad.ui.command_icons.icons_dir", lambda: tmp_path)
    result = check_resources()
    assert not result.ok and "icons missing" in result.detail


def test_the_packages_take_the_icons_whole() -> None:
    spec = Path(__file__).resolve().parents[2] / "packaging" / "arqstudiocad.spec"
    assert '(str(ROOT / "resources" / "icons"), "resources/icons")' in spec.read_text("utf-8")


def test_check_command_exit_code(qtbot: QtBot) -> None:
    assert main(["--check"]) == 0


def test_choose_language_order() -> None:
    assert choose_language("es", "en", "en_US") == "es"
    assert choose_language(None, "es", "en_US") == "es"
    assert choose_language(None, None, "es_EC") == "es"
    assert choose_language("xx", 42, "zz_ZZ") == "en"


def test_window_switches_language(qtbot: QtBot) -> None:
    window = MainWindow(ui=QuietUi())
    qtbot.addWidget(window)
    assert window.menuBar().actions()[0].text() == "&File"

    window.change_language("es")

    assert current_language() == "es"
    assert [a.text() for a in window.menuBar().actions()] == [
        "&Archivo",
        "&Edición",
        "&Ver",
        "&Herramientas",
        "&Insertar",
        "F&ormato",
        "&Dibujo",
        "A&cotar",
        "&Modificar",
        "Ay&uda",
    ]
    assert window.command_actions["SAVEAS"].text() == "Guardar &como…"
    assert window.command_window.prompt.text() == "Comando:"


def test_about_shows_versions_and_credits(qtbot: QtBot) -> None:
    window = MainWindow(ui=QuietUi())
    qtbot.addWidget(window)
    text = window.about_text()
    assert _core.__version__ in text
    assert "GPL-3.0-or-later" in text
    assert "@3djlchb" in text


def _install_desktop_file(folder: Path) -> None:
    applications = folder / "applications"
    applications.mkdir(parents=True)
    (applications / f"{APP_ID}.desktop").write_text("[Desktop Entry]\n", encoding="utf-8")


def test_desktop_file_name_only_when_installed_on_linux(tmp_path: Path) -> None:
    home = tmp_path / "home"
    # From source: no desktop file anywhere, so no ID for the portal.
    empty = {"XDG_DATA_HOME": str(tmp_path / "none"), "XDG_DATA_DIRS": str(tmp_path / "nor")}
    assert desktop_file_name(empty, "linux", home) is None
    # Installed for the user (XDG_DATA_HOME, else ~/.local/share).
    user = tmp_path / "user"
    _install_desktop_file(user)
    assert desktop_file_name({"XDG_DATA_HOME": str(user)}, "linux", home) == APP_ID
    _install_desktop_file(home / ".local" / "share")
    assert desktop_file_name({"XDG_DATA_DIRS": str(tmp_path / "nor")}, "linux", home) == APP_ID
    # Installed for everyone, in any of XDG_DATA_DIRS.
    system = tmp_path / "system"
    _install_desktop_file(system)
    dirs = {
        "XDG_DATA_HOME": str(tmp_path / "none"),
        "XDG_DATA_DIRS": os.pathsep.join([str(tmp_path / "nowhere"), str(system)]),
    }
    assert desktop_file_name(dirs, "linux", tmp_path / "other") == APP_ID
    # Elsewhere there is no portal to refuse it.
    assert desktop_file_name(empty, "win32", home) == APP_ID
    assert desktop_file_name(empty, "darwin", home) == APP_ID
