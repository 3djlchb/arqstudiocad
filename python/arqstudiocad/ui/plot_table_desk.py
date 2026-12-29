"""What a window that plots does with the plot style tables (ADR 0074 D3): it
brings them in, makes them, opens their manager, and edits one in the place of
its settings, its sheet following each change."""

from collections.abc import Callable, Sequence
from dataclasses import replace
from functools import partial
from pathlib import Path

from PySide6.QtCore import QObject
from PySide6.QtWidgets import QBoxLayout, QDialog, QMessageBox, QWidget

from arqstudiocad.commands import Outcome
from arqstudiocad.core import CadPlotStyles
from arqstudiocad.i18n import tr
from arqstudiocad.plot_table_tools import TableTools, users_of
from arqstudiocad.plotting import preview
from arqstudiocad.ui.background import QtWorker
from arqstudiocad.ui.plot_fields import PlotFields, bring_tables
from arqstudiocad.ui.plot_side import AROUND
from arqstudiocad.ui.plot_table_dialogs import NewTableDialog, run
from arqstudiocad.ui.plot_table_editor import PlotTableEditor
from arqstudiocad.ui.plot_table_manager import TableManager


class TableDesk(QObject):
    """For ``window``, whose ``fields`` choose the table. ``settings`` is what
    the editor takes the place of, in ``place``, and ``aside`` what cannot be
    used meanwhile. ``follow`` has the sheet seen again, whatever it was."""

    def __init__(
        self,
        window: QDialog,
        fields: PlotFields,
        place: QBoxLayout,
        settings: QWidget,
        aside: Sequence[QWidget],
        tools: TableTools,
        choose_files: Callable[[], list[Path]],
        follow: Callable[[], None],
    ) -> None:
        super().__init__(window)
        self._window, self._fields = window, fields
        self._place, self._settings, self._aside = place, settings, aside
        self._tools, self._choose_files, self._follow = tools, choose_files, follow
        self._worker: QtWorker | None = None
        #: How many objects of the sheet have each color, once it is known.
        self._colors: tuple[dict[int, int], int] | None = None
        self.editor: PlotTableEditor | None = None
        fields.bring_wanted.connect(self.bring)
        fields.edit_wanted.connect(lambda: self.edit(fields.settings.plot_styles))
        fields.new_wanted.connect(self.new)
        fields.manage_wanted.connect(self.manage)

    @property
    def edited(self) -> CadPlotStyles | None:
        """The table being edited, as it is now."""
        return None if self.editor is None else self.editor.table

    def sheet_is(self, layout: int) -> None:
        """The sheet in the window is another now."""
        self._tools = replace(self._tools, layout=layout)
        self._colors = None

    # Editing one

    def edit(self, name: str) -> None:
        """Opens the editor with the table ``name``."""
        name = self._tools.tables.called(name)
        table = self._tools.tables.find(name)
        if table is None or self.editor is not None:
            return
        self.editor = PlotTableEditor(
            self._tools.tables,
            name,
            table,
            users_of(self._tools.document, name),
            self._tools.look.lineweight_default,
            self._window,
        )
        self.editor.changed.connect(self._follow)
        self.editor.saved.connect(self._saved)
        self.editor.closed.connect(self.close_editor)
        self.editor.setContentsMargins(AROUND, 4, AROUND, 4)
        # As wide as what it takes the place of, so that the sheet stays.
        self.editor.setFixedWidth(
            max(self._settings.width(), self.editor.minimumSizeHint().width())
        )
        self._place.insertWidget(self._place.indexOf(self._settings), self.editor)
        self._settings.hide()
        for widget in self._aside:
            widget.setEnabled(False)
        self.editor.list.setFocus()
        self._ask_colors()
        self._follow()

    def close_editor(self) -> None:
        """The settings again; what was not kept is gone."""
        editor, self.editor = self.editor, None
        if editor is None:
            return
        editor.hide()
        self._place.removeWidget(editor)
        editor.deleteLater()
        self._settings.show()
        for widget in self._aside:
            widget.setEnabled(True)
        self._fields.refresh()
        self._follow()

    def _saved(self, name: str) -> None:
        self._tools.tables_changed()
        self._fields.change(plot_styles=name)

    def _ask_colors(self) -> None:
        """Counts the sheet's colors, on a thread."""
        layout = self._tools.layout
        if self._colors is not None or layout is None:
            self._show_colors()
            return
        if self._worker is None:
            self._worker = QtWorker(self, workers=1, name="arq-sheet-colors")
        document, look = self._tools.document, self._tools.look
        self._worker.run(
            lambda: preview(document, layout, None, look).colors, partial(self._counted, layout)
        )

    def _counted(self, layout: int, outcome: Outcome) -> None:
        if outcome.error is None and layout == self._tools.layout:
            self._colors = outcome.value
            self._show_colors()

    def _show_colors(self) -> None:
        if self.editor is not None and self._colors is not None:
            self.editor.show_colors(*self._colors)

    # The others

    def new(self) -> None:
        """A new table, for the sheet, and edited."""
        tables = self._tools.tables
        asked = NewTableDialog(tables, now=self._fields.settings.plot_styles, parent=self._window)

        def make() -> None:
            try:
                tables.save(asked.name, asked.table)
            except OSError as error:
                QMessageBox.warning(
                    self._window,
                    tr("Plot Style Table"),
                    tr("{name} could not be written. {reason}", name=asked.name, reason=str(error)),
                )
                return
            self._saved(asked.name)
            if asked.edits.isChecked():
                self.edit(asked.name)

        run(asked, make)

    def manage(self) -> None:
        """The manager of the tables."""
        fields = self._fields
        manager = TableManager(
            self._tools, fields.settings.plot_styles, self._choose_files, parent=self._window
        )
        manager.exec()
        # It may be called something else, or every layout has another.
        name = manager.uses or manager.edits or manager.now
        if name != fields.settings.plot_styles:
            fields.change(plot_styles=name)
        else:
            fields.refresh()
            self._follow()
        if manager.edits is not None:
            self.edit(manager.edits)

    def bring(self) -> None:
        """Brings in tables; one that was missing is there now, or another in
        its place."""
        files = self._choose_files()
        if not files:
            return
        tables, fields = self._tools.tables, self._fields
        first, said = bring_tables(files, tables, self._window)
        self._tools.tables_changed()
        if first is not None and tables.state(fields.settings.plot_styles) != "found":
            fields.change(plot_styles=first)
        else:
            fields.refresh()
        self._follow()
        if said:
            fields.say(said)

    def close_down(self) -> None:
        """Counts no more; for closing the window."""
        if self._worker is not None:
            self._worker.shutdown()


__all__ = ["TableDesk"]
