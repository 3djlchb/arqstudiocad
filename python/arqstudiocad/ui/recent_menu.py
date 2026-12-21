"""File > Open Recent: the last drawings opened or saved, the pinned first,
then newest first, remembered in the settings across sessions. A click asks
the window to open the drawing (:attr:`RecentFilesMenu.open_requested`).

The menu holds the one list of recent drawings: the start page shows and
changes the same one (ADR 0063 D3, ADR 0065 D2)."""

import time
from pathlib import Path

from PySide6.QtCore import QSettings, Signal
from PySide6.QtWidgets import QMenu, QWidget

from arqstudiocad.i18n import tr
from arqstudiocad.recent_files import RecentFiles
from arqstudiocad.ui.command_icons import recent_files_icon
from arqstudiocad.ui.theme import Theme

#: Where the list is kept in the settings.
RECENT_FILES_SETTING = "recent_files"
#: Where its pinned drawings are kept (ADR 0065: paths, then pins).
RECENT_PINNED_SETTING = "recent_files_pinned"
#: Where it is kept when each was last used (ADR 0065, delivery 2).
RECENT_USED_SETTING = "recent_files_used"


def _strings(value: object) -> list[str]:
    """A list as QSettings reads it back: one item comes as a string."""
    if isinstance(value, list):
        return [str(v) for v in value]
    return [value] if isinstance(value, str) and value else []


class RecentFilesMenu(QMenu):
    """One entry per recent drawing, ``&1 name.dwg``, with its full path as
    tooltip; then Clear Recent Files."""

    #: A recent drawing was chosen (its ``Path``).
    open_requested = Signal(object)
    #: The list changed: an addition, a pin, a removal.
    changed = Signal()

    def __init__(self, settings: QSettings | None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("recent_files_menu")
        self.setToolTipsVisible(True)
        self._settings = settings
        stored = [] if settings is None else settings.value(RECENT_FILES_SETTING, [])
        pinned = [] if settings is None else settings.value(RECENT_PINNED_SETTING, [])
        used = [] if settings is None else settings.value(RECENT_USED_SETTING, [])
        self.recent = RecentFiles(_strings(stored), pinned=_strings(pinned), used=_strings(used))
        self.retranslate()

    def add(self, path: Path) -> None:
        self.recent.add(path, time.time())
        self._changed()

    def pin(self, path: Path, pinned: bool = True) -> None:
        self.recent.pin(path, pinned)
        self._changed()

    def remove(self, path: Path) -> None:
        self.recent.remove(path)
        self._changed()

    def clear_list(self) -> None:
        self.recent.clear()
        self._changed()

    def set_theme(self, theme: Theme) -> None:
        """Its icon, a sheet and a clock, in ``theme``'s colors."""
        self.setIcon(recent_files_icon(theme))

    def retranslate(self) -> None:
        self.setTitle(tr("Open &Recent"))
        self._rebuild()

    def _changed(self) -> None:
        if self._settings is not None:
            self._settings.setValue(RECENT_FILES_SETTING, self.recent.to_strings())
            self._settings.setValue(RECENT_PINNED_SETTING, self.recent.pinned_strings())
            self._settings.setValue(RECENT_USED_SETTING, self.recent.used_strings())
        self._rebuild()
        self.changed.emit()

    def _rebuild(self) -> None:
        self.clear()
        paths = self.recent.paths
        if not paths:
            self.addAction(tr("No recent files")).setEnabled(False)
            return
        for number, path in enumerate(paths, start=1):
            mnemonic = f"&{number}" if number < 10 else "1&0"
            action = self.addAction(f"{mnemonic} {path.name}")
            action.setToolTip(str(path))
            action.setStatusTip(str(path))
            action.triggered.connect(lambda _checked=False, p=path: self.open_requested.emit(p))
        self.addSeparator()
        self.addAction(tr("Clear Recent Files")).triggered.connect(self.clear_list)
