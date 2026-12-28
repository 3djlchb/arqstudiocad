"""STYLESMANAGER in a window (ADR 0074 D3): the manager of the tables and,
when one is to be edited, its editor beside the sheet in front."""

from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QEvent
from PySide6.QtWidgets import QDialog, QHBoxLayout, QWidget

from arqstudiocad.commands import Outcome
from arqstudiocad.core import CadPlottedSheet
from arqstudiocad.i18n import tr
from arqstudiocad.layout_making import DEFAULT_PAPER, page_text
from arqstudiocad.plot_styles import sheet_of
from arqstudiocad.plot_table_tools import TableTools, users_of
from arqstudiocad.plotting import page_settings, preview
from arqstudiocad.ui.background import QtWorker
from arqstudiocad.ui.dialog_look import dialog_sheet
from arqstudiocad.ui.plot_side import AROUND, PlotSide
from arqstudiocad.ui.plot_table_editor import PlotTableEditor
from arqstudiocad.ui.plot_table_manager import TableManager

#: The window as it opens, in pixels: with the sheet, and without one; and how
#: wide the editor is.
SIZE, ALONE, EDITOR = (1240, 640), (680, 600), 640


class PlotTableWindow(QDialog):
    """The table ``name`` edited, the sheet in front following."""

    def __init__(self, tools: TableTools, name: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("plot_table_window")
        self.setWindowTitle(tr("Plot Style Table Editor"))
        self.setStyleSheet(dialog_sheet(self.palette(), self.fontMetrics().height()))
        table = tools.tables.find(name)
        assert table is not None
        self._tools = tools
        document, look = tools.document, tools.look
        self._sheet = None if tools.layout is None else sheet_of(document, tools.layout)
        self.editor = PlotTableEditor(
            tools.tables,
            tools.tables.called(name),
            table,
            users_of(document, name),
            look.lineweight_default,
            self,
        )
        self.editor.ok.setDefault(True)
        self.editor.saved.connect(lambda _name: tools.tables_changed())
        self.editor.closed.connect(self.accept)
        across = QHBoxLayout(self)
        across.setContentsMargins(0, 0, 0, 0)
        holder = QWidget(self)
        inside = QHBoxLayout(holder)
        inside.setContentsMargins(AROUND, 8, AROUND, 10)
        inside.addWidget(self.editor)
        across.addWidget(holder)
        self.side: PlotSide | None = None
        self._worker: QtWorker | None = None
        if self._sheet is None:
            self.resize(*ALONE)
            return
        self.editor.setFixedWidth(EDITOR)
        self.side = PlotSide(look, {}, self)
        across.addWidget(self.side, 1)
        self.resize(*SIZE)
        self.side.view.placed.connect(self._came_out)
        self.editor.changed.connect(self._follow)
        self._follow()
        layout = self._sheet.id
        self._worker = QtWorker(self, workers=1, name="arq-sheet-colors")
        self._worker.run(lambda: preview(document, layout, None, look).colors, self._counted)

    def _follow(self) -> None:
        """Has the sheet seen with the table as it is."""
        assert self.side is not None and self._sheet is not None
        document, layout, look = self._tools.document, self._sheet.id, self._tools.look
        table = self.editor.table
        self.side.view.show_sheet(lambda: preview(document, layout, table, look))
        usual = look.given or DEFAULT_PAPER
        paper = self._sheet.paper_size or usual[0]
        self.side.view.show_settings(page_settings(self._sheet), paper)

    def _came_out(self, _placed: CadPlottedSheet | None) -> None:
        assert self.side is not None and self._sheet is not None
        paper = self._sheet.paper_size
        name = self._sheet.name
        self.side.say(name if paper is None else f"{name} · {page_text(paper)}", "")

    def _counted(self, outcome: Outcome) -> None:
        if outcome.error is None:
            self.editor.show_colors(*outcome.value)

    def done(self, result: int) -> None:
        if self.side is not None:
            self.side.view.close_down()
        if self._worker is not None:
            self._worker.shutdown()
        super().done(result)

    def changeEvent(self, event: QEvent) -> None:  # noqa: N802 (Qt API)
        if event.type() == QEvent.Type.PaletteChange:
            self.setStyleSheet(dialog_sheet(self.palette(), self.fontMetrics().height()))
        super().changeEvent(event)


def manage_tables(
    tools: TableTools, choose_files: Callable[[], list[Path]], parent: QWidget | None = None
) -> str:
    """Shows the manager, which comes back once a table is edited; what to
    say of what was done, empty for nothing."""
    shown = ""
    while True:
        sheet = None if tools.layout is None else sheet_of(tools.document, tools.layout)
        manager = TableManager(
            tools, "" if sheet is None else sheet.plot_styles, choose_files, shown, parent
        )
        manager.exec()
        if manager.edits is None:
            return "" if manager.uses is None else tools.use(manager.uses)
        window = PlotTableWindow(tools, manager.edits, parent)
        window.exec()
        shown = window.editor.name


__all__ = ["PlotTableWindow", "manage_tables"]
