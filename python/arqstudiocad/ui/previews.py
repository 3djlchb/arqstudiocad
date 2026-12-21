"""The drawings' previews (ADR 0063 D5): read from the files in the
background, so that what shows them shows at once and the pictures follow,
and kept by path, size and modification time while the window is open."""

from pathlib import Path

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QImage, QPixmap
from shiboken6 import isValid

from arqstudiocad.commands import Outcome, Worker
from arqstudiocad.dwg_preview import read_preview

#: The widest a kept picture is, in pixels: a thumbnail on a high-density
#: screen. A larger one is reduced as it is read.
WIDTH = 640

#: A file as it is now: its path, size and modification time.
Key = tuple[str, int, int]


def preview_key(path: Path) -> Key | None:
    """What names ``path``'s picture; None if the file is not there."""
    try:
        stat = path.stat()
    except OSError:
        return None
    return (str(path), stat.st_size, stat.st_mtime_ns)


def load_preview(path: Path) -> QImage | None:
    """``path``'s picture, at most :data:`WIDTH` wide; None without one.
    Runs on any thread."""
    data = read_preview(path) if path.suffix.lower() in (".dwg", ".dwt") else None
    image = QImage.fromData(data) if data is not None else QImage()
    if image.isNull():
        return None
    if image.width() > WIDTH:
        return image.scaledToWidth(WIDTH, Qt.TransformationMode.SmoothTransformation)
    return image


class Previews(QObject):
    """The pictures read so far; :attr:`ready` tells when one more is."""

    #: A drawing's picture was read: its ``Path``.
    ready = Signal(object)

    def __init__(self, worker: Worker, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._worker = worker
        #: None: the file keeps no picture.
        self._read: dict[Key, QPixmap | None] = {}
        self._asked: set[Key] = set()

    def picture(self, path: Path, ask: bool = True) -> QPixmap | None:
        """``path``'s picture if it was read; else None, and it is asked
        for unless ``ask`` is False. A file saved again since is read
        again."""
        key = preview_key(path)
        if key is None:
            return None
        if key in self._read:
            return self._read[key]
        if ask and key not in self._asked:
            self._asked.add(key)
            self._worker.run(lambda: load_preview(path), lambda done: self._keep(path, key, done))
        return self._read.get(key)  # a worker that answers at once

    def _keep(self, path: Path, key: Key, outcome: Outcome) -> None:
        if not isValid(self):
            return
        self._asked.discard(key)
        image = outcome.value if outcome.error is None else None
        for old in [k for k in self._read if k[0] == key[0]]:
            del self._read[old]
        self._read[key] = QPixmap.fromImage(image) if isinstance(image, QImage) else None
        if self._read[key] is not None:
            self.ready.emit(path)
