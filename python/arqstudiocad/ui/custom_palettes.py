"""The user's custom palettes in the window (ADR 0058 D5 to D8): one dock
for each, made, renamed and deleted as Palette Settings' second page says;
the file they are kept in; and their tools run: a command as AutoCAD's
macro, typed in the command line; a block through INSERT. A command of the
ribbon, a block of the Blocks palette or objects of the drawing dropped on
a palette's dock become its tools (D14)."""

from __future__ import annotations

import logging
import math
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import QMimeData, Qt
from PySide6.QtGui import QDrag, QIcon
from PySide6.QtWidgets import QWidget

from arqstudiocad import tool_palettes
from arqstudiocad.commands.blocks import insert_named
from arqstudiocad.core import CadColor, CadDocument, CadEntityInfo
from arqstudiocad.i18n import tr
from arqstudiocad.recent_files import same_file
from arqstudiocad.tool_palettes import (
    BLOCK,
    COMMAND,
    ENTITY_COMMANDS,
    Tool,
    ToolPalettes,
    command_tool,
    macro_inputs,
)
from arqstudiocad.ui.block_drag import BLOCK_MIME, dragged_block, dragged_block_source
from arqstudiocad.ui.command_icons import command_icon, mark_icon
from arqstudiocad.ui.custom_palettes_page import CustomHooks, CustomPalettesPage
from arqstudiocad.ui.tool_drag import (
    COMMAND_MIME,
    ENTITIES_MIME,
    command_mime,
    dragged_command,
    dragged_entities,
    entities_mime,
)
from arqstudiocad.ui.tool_palette_view import ToolPaletteDock, command_of_tool, tool_problem
from arqstudiocad.workspaces import group_commands

if TYPE_CHECKING:
    from arqstudiocad.ui.main_window import MainWindow

_log = logging.getLogger(__name__)


class CustomPalettes:
    """The custom palettes of one window (see the module)."""

    def __init__(self, window: MainWindow, path: Path | None) -> None:
        self._window = window
        #: Where they are kept; None keeps them for this session only.
        self.path = path
        self.model: ToolPalettes = tool_palettes.load(path) if path is not None else ToolPalettes()
        #: Each palette's dock, by its id, made by ``sync`` once the
        #: window's theme is known.
        self.docks: dict[int, ToolPaletteDock] = {}

    # The docks

    def _dock(self, palette_id: int) -> ToolPaletteDock:
        return ToolPaletteDock(
            self.model.palette(palette_id),
            self.icon_of,
            self.run,
            self._window,
            takes=self.takes,
            dropped=self.drop,
        )

    def names(self) -> list[str]:
        """Each palette's name among the window's palettes, in order."""
        return [p.key for p in self.model.palettes]

    def dock_of(self, key: str) -> ToolPaletteDock | None:
        palette = self.model.by_key(key)
        return self.docks.get(palette.id) if palette is not None else None

    def sync(self) -> tuple[list[ToolPaletteDock], list[ToolPaletteDock]]:
        """Each dock as its palette is now: the docks made for new palettes
        and those whose palettes went (not deleted yet)."""
        made: list[ToolPaletteDock] = []
        for palette in self.model.palettes:
            dock = self.docks.get(palette.id)
            if dock is None:
                dock = self.docks[palette.id] = self._dock(palette.id)
                made.append(dock)
            else:
                dock.set_palette(palette)
        ids = {p.id for p in self.model.palettes}
        gone = [d for i, d in self.docks.items() if i not in ids]
        self.docks = {i: d for i, d in self.docks.items() if i in ids}
        return made, gone

    def save(self) -> None:
        """Keeps the palettes in their file; a failure is told, not raised."""
        if self.path is None:
            return
        try:
            tool_palettes.save(self.model, self.path)
        except OSError as error:
            _log.warning("The custom palettes could not be saved to %s", self.path, exc_info=True)
            self._window.statusBar().showMessage(
                tr("The custom palettes could not be saved: {error}", error=str(error))
            )

    # Icons

    def icon_of(self, tool: Tool) -> QIcon:
        command = command_of_tool(tool)
        icon = command_icon(command, self._window.theme) if command else QIcon()
        return icon if not icon.isNull() else self.mark()

    def mark(self) -> QIcon:
        return mark_icon("custom", self._window.theme)

    # Running a tool

    def run(self, tool: Tool) -> None:
        """Runs ``tool``: a command's macro typed in the command line, a
        block inserted; a text, a separator or a tool that cannot be used
        does nothing."""
        if tool_problem(tool) is not None:
            return
        window = self._window
        if tool.kind == COMMAND:
            cancel, inputs = macro_inputs(tool.macro)
            if cancel or window.runner.active:
                window.command_window.escape()
            for text in inputs:
                window.command_window.submit(text)
        elif tool.kind == BLOCK and tool.block:
            # Starting INSERT cancels the command running, as a click on the
            # Blocks palette's Insert does.
            source = None
            load = None
            document = window.session.active
            if tool.source and not (
                document is not None
                and document.path is not None
                and same_file(document.path, Path(tool.source))
            ):
                # From another file; the drawing in use's own file is the
                # drawing, its unsaved changes included.
                template = window.blocks_panel.template
                if template is not None and template.path == Path(tool.source):
                    source = template
                else:
                    load = Path(tool.source)
            window.runner.start(
                insert_named(
                    tool.block,
                    tool.scale,
                    math.radians(tool.rotation),
                    on_screen=True,
                    explode=tool.explode,
                    source=source,
                    load=load,
                )
            )

    # Dropping tools on a palette (D14)

    def any_open(self) -> bool:
        """Whether a custom palette is open, to drop on."""
        return any(dock.isVisible() for dock in self.docks.values())

    def drag_objects(self, source: QWidget, document_id: int, ids: tuple[int, ...]) -> None:
        """Drags the objects ``ids`` of a drawing, from ``source``, to drop
        on a custom palette."""
        drag = QDrag(source)
        drag.setMimeData(entities_mime(document_id, tuple(ids)))
        drag.setPixmap(self.mark().pixmap(24, 24))
        self.start_drag(drag)

    def drag_command(self, source: QWidget, command: str) -> bool:
        """Drags ``command``, from a ribbon button, to drop on a custom
        palette; False, nothing dragged, while none is open."""
        if not self.any_open():
            return False
        drag = QDrag(source)
        drag.setMimeData(command_mime(command))
        icon = command_icon(command, self._window.theme)
        drag.setPixmap((icon if not icon.isNull() else self.mark()).pixmap(24, 24))
        self.start_drag(drag)
        return True

    @staticmethod
    def start_drag(drag: QDrag) -> None:
        """Runs a drag until it is dropped (replaced by the tests)."""
        drag.exec(Qt.DropAction.CopyAction)

    @staticmethod
    def takes(mime: QMimeData) -> bool:
        """Whether a drag may become tools: a block, a command, objects."""
        return any(mime.hasFormat(kind) for kind in (BLOCK_MIME, COMMAND_MIME, ENTITIES_MIME))

    def tools_of(self, mime: QMimeData) -> tuple[list[Tool], str | None]:
        """The tools a drag makes, and why some of it makes none."""
        block = dragged_block(mime)
        if block is not None:
            return [block_tool(block[1], dragged_block_source(mime))], None
        command = dragged_command(mime)
        if command is not None:
            return [command_tool(command, self._label(command))], None
        entities = dragged_entities(mime)
        document = self._window.session.active
        if entities is None:
            return [], None
        if document is None or entities[0] != document.id:
            return [], tr("Only objects of the drawing in use make tools.")
        tools: list[Tool] = []
        refused: list[str] = []
        for info in document.get_entities(list(entities[1])):
            tool = self.entity_tool(info, document)
            if tool is None:
                refused.append(info.kind)
            else:
                tools.append(tool)
        if not refused:
            return tools, None
        kinds = ", ".join(sorted(set(refused)))
        return tools, tr(
            "{count} of the objects make no tool: {kinds}.", count=len(refused), kinds=kinds
        )

    def entity_tool(self, info: CadEntityInfo, document: CadDocument) -> Tool | None:
        """The tool an object of the drawing makes, as AutoCAD's: a block
        reference inserts its block from this drawing's file; another
        object draws another like it with its command. None when there is
        no such command."""
        layer, color = info.layer, color_text(info.color)
        if info.kind == "INSERT":
            details = dict(info.details)
            name = details.get("Block name", "")
            if not name or name.startswith("*"):
                return None
            try:
                scale = float(details.get("Scale", "1").split(",")[0])
                rotation = float(details.get("Rotation", "0"))
            except ValueError:
                scale, rotation = 1.0, 0.0
            source = str(document.path) if document.path is not None else ""
            return replace(
                block_tool(name, source),
                scale=scale if math.isfinite(scale) and scale > 0 else 1.0,
                rotation=rotation if math.isfinite(rotation) else 0.0,
                layer=layer,
                color=color,
            )
        command = ENTITY_COMMANDS.get(info.kind)
        if command is None or self._window.runner.registry.find(command) is None:
            return None
        return replace(command_tool(command, self._label(command)), layer=layer, color=color)

    def _label(self, command: str) -> str:
        actions = self._window.command_actions
        if command in actions:
            return actions[command].text().replace("&", "").rstrip("…")
        return command.capitalize()

    def drop(self, palette_id: int, mime: QMimeData, index: int) -> None:
        """What was dropped on palette ``palette_id`` becomes its tools,
        put at ``index``; why some made none is told on the status bar."""
        tools, problem = self.tools_of(mime)
        if problem is not None:
            self._window.statusBar().showMessage(problem, 8000)
        if not tools or all(p.id != palette_id for p in self.model.palettes):
            return
        palette = self.model.palette(palette_id)
        at = max(0, min(index, len(palette.tools)))
        self.model.update(
            replace(palette, tools=(*palette.tools[:at], *tools, *palette.tools[at:]))
        )
        self._window.custom_palettes_changed()

    # What the page offers

    def commands(self) -> list[tuple[str, str, str]]:
        """The ribbon's commands, by ribbon group: (group, name, command)."""
        discipline = self._window.workspaces.discipline
        if discipline is None:
            return []
        labels = self._window.command_actions
        seen: set[str] = set()
        offered: list[tuple[str, str, str]] = []
        for tab in discipline.ribbon:
            for group in tab.groups:
                for command in group_commands(group):
                    name = command.split(" ", 1)[0]
                    if name in seen or name not in labels:
                        continue
                    seen.add(name)
                    label = labels[name].text().replace("&", "").rstrip("…")
                    offered.append((group.title(), label, name))
        return offered

    def blocks(self) -> list[tuple[str, str, str]]:
        """The blocks of the drawing, then of the Blocks palette's
        template: (where from, block, file)."""
        offered: list[tuple[str, str, str]] = []
        document = self._window.session.active
        if document is not None:
            offered += [(tr("This drawing"), n, "") for n in user_blocks(document.block_names)]
        template = self._window.blocks_panel.template
        if template is not None and template.path is not None:
            offered += [
                (template.path.name, n, str(template.path))
                for n in user_blocks(template.block_names)
            ]
        return offered

    def sharing(self, palette_id: int) -> list[tuple[int, str]]:
        """The custom palettes docked as tabs with ``palette_id``'s, its
        own included, as the window orders them; only its own when it is
        not among tabs."""
        dock = self.docks.get(palette_id)
        if dock is None:
            return []
        shared = {*self._window.tabifiedDockWidgets(dock), dock}
        return [
            (p.id, p.name or tr("Untitled palette"))
            for p in self.model.palettes
            if self.docks.get(p.id) in shared
        ]

    def page(
        self, changed: Callable[[int | None], None], show_group: Callable[[int], None]
    ) -> CustomPalettesPage:
        return CustomPalettesPage(
            CustomHooks(
                lambda: self.model,
                changed,
                show_group,
                self.commands,
                self.blocks,
                self.icon_of,
                self.mark,
                self.sharing,
            )
        )


def block_tool(name: str, source: str) -> Tool:
    """A tool inserting block ``name`` from file ``source`` (the drawing in
    use when empty), named as the block."""
    return Tool(BLOCK, label=name, block=name, source=source)


def color_text(color: CadColor) -> str:
    """A color as a tool keeps it: ``ByLayer``, ``ByBlock``, an index or
    ``r,g,b``; empty for none."""
    if color.kind == "bylayer":
        return "ByLayer"
    if color.kind == "byblock":
        return "ByBlock"
    if color.index is not None:
        return str(color.index)
    if color.rgb is not None:
        return ",".join(str(c) for c in color.rgb)
    return ""


def user_blocks(names: list[str]) -> list[str]:
    """The blocks a user inserts: not the model and paper spaces, nor the
    anonymous ones (``*D1``)."""
    return sorted(n for n in names if not n.startswith("*"))
