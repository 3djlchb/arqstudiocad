"""What is dragged onto a custom palette to make a tool of it (ADR 0058
D14), besides a block of the Blocks palette (``block_drag``): a command of
the ribbon, or objects selected in the drawing. Each drag carries an
application-specific MIME type, never mistaken for a file."""

import json

from PySide6.QtCore import QMimeData

#: A command of the ribbon: its name.
COMMAND_MIME = "application/x-arqstudiocad-command"
#: Objects selected in a drawing: the drawing and the objects' ids.
ENTITIES_MIME = "application/x-arqstudiocad-entities"


def command_mime(command: str) -> QMimeData:
    """The drag of ``command``."""
    mime = QMimeData()
    mime.setData(COMMAND_MIME, json.dumps({"command": command}).encode())
    return mime


def dragged_command(mime: QMimeData) -> str | None:
    """The command a drag carries, or None."""
    data = _read(mime, COMMAND_MIME)
    command = data.get("command") if data is not None else None
    return command if isinstance(command, str) and command else None


def entities_mime(document_id: int, ids: tuple[int, ...]) -> QMimeData:
    """The drag of the objects ``ids`` of the drawing ``document_id``."""
    mime = QMimeData()
    data = {"document": document_id, "ids": list(ids)}
    mime.setData(ENTITIES_MIME, json.dumps(data).encode())
    return mime


def dragged_entities(mime: QMimeData) -> tuple[int, tuple[int, ...]] | None:
    """The drawing and the objects a drag carries, or None."""
    data = _read(mime, ENTITIES_MIME)
    if data is None:
        return None
    document, ids = data.get("document"), data.get("ids")
    if not isinstance(document, int) or not isinstance(ids, list) or not ids:
        return None
    if not all(isinstance(i, int) and not isinstance(i, bool) for i in ids):
        return None
    return document, tuple(ids)


def _read(mime: QMimeData, kind: str) -> dict[str, object] | None:
    if not mime.hasFormat(kind):
        return None
    try:
        data = json.loads(bytes(mime.data(kind).data()).decode())
    except ValueError:
        return None
    return data if isinstance(data, dict) else None
