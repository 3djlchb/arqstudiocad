"""The user's custom palettes in the window (ADR 0058 D5 to D8): one dock
for each, made, renamed and deleted as Palette Settings' second page says;
the file they are kept in; and their tools run: a command as AutoCAD's
macro, typed in the command line; a block through INSERT."""

from __future__ import annotations

import logging
import math
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtGui import QIcon

from arqstudiocad import tool_palettes
from arqstudiocad.commands.blocks import insert_named
from arqstudiocad.i18n import tr
from arqstudiocad.tool_palettes import BLOCK, COMMAND, Tool, ToolPalettes, macro_inputs
from arqstudiocad.ui.command_icons import command_icon, mark_icon
from arqstudiocad.ui.custom_palettes_page import CustomHooks, CustomPalettesPage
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
        return ToolPaletteDock(self.model.palette(palette_id), self.icon_of, self.run, self._window)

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
            if tool.source:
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


def user_blocks(names: list[str]) -> list[str]:
    """The blocks a user inserts: not the model and paper spaces, nor the
    anonymous ones (``*D1``)."""
    return sorted(n for n in names if not n.startswith("*"))
