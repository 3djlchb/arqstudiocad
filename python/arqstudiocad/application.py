"""Application lifecycle: Qt application, language selection, main window."""

import os
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import TYPE_CHECKING

from arqstudiocad.i18n import SOURCE_LANGUAGE, available_languages
from arqstudiocad.paths import portable_dir
from arqstudiocad.product import APP_ID, APP_NAME, ORGANIZATION
from arqstudiocad.renderer import CPU
from arqstudiocad.tool_palettes import PALETTES_FILE

if TYPE_CHECKING:
    from PySide6.QtCore import QSettings

SETTINGS_FILE = "settings.ini"
#: The crash sentinel's file (ADR 0034 D5), beside the settings.
GPU_SENTINEL_FILE = "gpu-starting"


def choose_language(requested: str | None, saved: object, system_locale: str) -> str:
    """First installed language among: command line, saved preference, the
    system's language, English."""
    installed = {pack.code for pack in available_languages()}
    candidates = [requested, saved if isinstance(saved, str) else None, system_locale[:2]]
    for code in candidates:
        if code and code in installed:
            return code
    return SOURCE_LANGUAGE


def open_settings() -> "QSettings":
    """Saved preferences: an INI file next to the executable in portable mode,
    otherwise the system location (registry on Windows, ~/.config on Linux).
    Requires the application and organization names to be set first."""
    from PySide6.QtCore import QSettings

    folder = portable_dir()
    if folder is not None:
        return QSettings(str(folder / SETTINGS_FILE), QSettings.Format.IniFormat)
    return QSettings()


def sentinel_path() -> Path:
    """Where the GPU's crash sentinel is kept: beside the INI file in
    portable mode, otherwise in the application's local data folder.
    Requires the application and organization names to be set first."""
    from PySide6.QtCore import QStandardPaths

    folder = portable_dir()
    if folder is None:
        location = QStandardPaths.StandardLocation.AppLocalDataLocation
        folder = Path(QStandardPaths.writableLocation(location))
    return folder / GPU_SENTINEL_FILE


def value_library_path() -> Path:
    """The file the user's library of lists of values is kept in (ADR 0060
    D6), beside the custom palettes."""
    from arqstudiocad.value_library import LIBRARY_FILE

    return custom_palettes_path().with_name(LIBRARY_FILE)


def hatch_patterns_path() -> Path:
    """The file the user's own hatch patterns are kept in (ADR 0070 D2),
    beside the custom palettes."""
    from arqstudiocad.pattern_library import PATTERNS_FILE

    return custom_palettes_path().with_name(PATTERNS_FILE)


def hatch_fills_path() -> Path:
    """The file of the user's own colors and gradients for the hatches (ADR
    0070 D2), beside that of their patterns."""
    from arqstudiocad.fill_library import FILLS_FILE

    return custom_palettes_path().with_name(FILLS_FILE)


def plot_styles_folder() -> Path:
    """The folder of the user's plot style tables (ADR 0074 D2), beside the
    custom palettes."""
    from arqstudiocad.plot_styles import FOLDER

    return custom_palettes_path().with_name(FOLDER)


def sheet_templates_folder() -> Path:
    """The folder of the user's templates of sheets (ADR 0074 D12), beside
    the custom palettes."""
    from arqstudiocad.sheet_templates import FOLDER

    return custom_palettes_path().with_name(FOLDER)


def custom_palettes_path() -> Path:
    """Where the user's custom palettes are kept (ADR 0058 D8): beside the
    INI file in portable mode, otherwise in the user's settings folder.
    Requires the application and organization names to be set first."""
    from PySide6.QtCore import QStandardPaths

    folder = portable_dir()
    if folder is None:
        location = QStandardPaths.StandardLocation.AppConfigLocation
        folder = Path(QStandardPaths.writableLocation(location))
    return folder / PALETTES_FILE


def qt_platform_for_gpu(
    environ: Mapping[str, str], renderer: object, safe_mode: bool, platform: str = sys.platform
) -> str | None:
    """The platform Qt must run on so the graphics card can draw: ``"xcb"``
    in a Wayland session that has XWayland, since PySide6 does not give a
    window's ``wl_surface`` (ADR 0034 D1); None to leave Qt's own choice,
    as when the user chose a platform, the CPU draws, or there is no X
    server to run on."""
    if platform != "linux" or safe_mode or renderer == CPU:
        return None
    if environ.get("QT_QPA_PLATFORM"):
        return None
    if not environ.get("WAYLAND_DISPLAY") or not environ.get("DISPLAY"):
        return None
    return "xcb"


def desktop_file_name(
    environ: Mapping[str, str], platform: str = sys.platform, home: Path | None = None
) -> str | None:
    """The application's ID for Qt to name it by (its desktop file's name),
    or None. On Linux, Qt registers the ID with the desktop portal, which
    refuses it unless a desktop file of that name is installed: so the ID
    only when one is, in the XDG data folders (as installed packages put
    it), not when running from source (maintainer, 2026-11-27)."""
    if platform != "linux":
        return APP_ID
    data_home = environ.get("XDG_DATA_HOME") or str((home or Path.home()) / ".local" / "share")
    data_dirs = environ.get("XDG_DATA_DIRS") or os.pathsep.join(["/usr/local/share", "/usr/share"])
    # ":" on Linux, as the XDG specification has it.
    folders = [data_home, *data_dirs.split(os.pathsep)]
    desktop_file = Path("applications") / f"{APP_ID}.desktop"
    if any(folder and (Path(folder) / desktop_file).is_file() for folder in folders):
        return APP_ID
    return None


def run(language: str | None = None, safe_mode: bool = False) -> int:
    from PySide6.QtCore import QCoreApplication, QLocale
    from PySide6.QtWidgets import QApplication

    from arqstudiocad import _core
    from arqstudiocad.i18n import set_language
    from arqstudiocad.renderer import Sentinel
    from arqstudiocad.ui.interface_font import InterfaceFont
    from arqstudiocad.ui.main_window import LANGUAGE_SETTING, MainWindow
    from arqstudiocad.ui.options_dialog import STORED, saved_options
    from arqstudiocad.ui.theme import THEME_SETTING, THEMES, apply_theme, as_theme

    # Named first: the settings are read before Qt picks its platform.
    QCoreApplication.setApplicationName(APP_NAME)
    QCoreApplication.setOrganizationName(ORGANIZATION)
    settings = open_settings()
    qt_platform = qt_platform_for_gpu(os.environ, settings.value(STORED["renderer"]), safe_mode)
    if qt_platform is not None:
        os.environ["QT_QPA_PLATFORM"] = qt_platform

    # Before the application: Qt registers the ID with the desktop portal
    # as it starts, and once Qt has used the portal (for the theme) the
    # portal no longer takes it.
    desktop_file = desktop_file_name(os.environ)
    if desktop_file is not None:
        QApplication.setDesktopFileName(desktop_file)
    app = QApplication(sys.argv[:1])
    app.setApplicationVersion(_core.__version__)

    set_language(
        choose_language(language, settings.value(LANGUAGE_SETTING), QLocale.system().name())
    )

    apply_theme(app, as_theme(settings.value(THEME_SETTING)) or THEMES[0])
    # Before the window, so that it does not change size as it opens.
    chosen = saved_options(settings)
    interface_font = InterfaceFont(chosen.font_family, chosen.font_size, app, chosen.font_sections)
    window = MainWindow(
        settings,
        safe_mode=safe_mode,
        sentinel=Sentinel(sentinel_path()),
        palettes_file=custom_palettes_path(),
        library_file=value_library_path(),
        patterns_file=hatch_patterns_path(),
        fills_file=hatch_fills_path(),
        plot_styles_folder=plot_styles_folder(),
        sheet_templates_folder=sheet_templates_folder(),
        interface_font=interface_font,
    )
    # Where it was left may be another monitor.
    interface_font.use_screen(window.screen())
    window.show()
    interface_font.watch(window)
    window.start_up()
    return app.exec()
