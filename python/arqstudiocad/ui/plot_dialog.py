"""The Plot window (ADR 0074 D1, proposal B): how a sheet is plotted at the
left and, at the right, the sheet as it will come out. Nothing of the drawing
changes until the PDF is made, or the settings are applied to the layout."""

from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import QEvent
from PySide6.QtWidgets import (
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from arqstudiocad.core import CadDocument, CadLayout, CadPlotStyles, CadPlottedSheet
from arqstudiocad.i18n import tr
from arqstudiocad.layout_making import DEFAULT_PAPER, page_text, paper_name
from arqstudiocad.model_plotting import model_scale_text, model_scales
from arqstudiocad.page_setups import find_setup
from arqstudiocad.plot_asking import (
    PlotAnswer,
    PlotChoices,
    PlotDraft,
    PlotTools,
    notice,
    size_text,
)
from arqstudiocad.plot_sheets import as_setup, files_of, sheet_text
from arqstudiocad.plot_styles import sheet_of
from arqstudiocad.plotting import (
    PlotSettings,
    alike,
    name_of,
    page_settings,
    preview,
    sheets_of,
    suggested_path,
    typed_path,
)
from arqstudiocad.ui.dialog_look import Check, Fieldset, dialog_sheet, small
from arqstudiocad.ui.plot_fields import BUTTON, MONOCHROME, PlotFields
from arqstudiocad.ui.plot_setup_group import SetupGroup, SetupNameDialog
from arqstudiocad.ui.plot_sheet_list import WIDTH, SheetList
from arqstudiocad.ui.plot_side import AROUND, PlotSide, line_across
from arqstudiocad.ui.plot_table_desk import TableDesk
from arqstudiocad.ui.plot_table_dialogs import run

#: The window as it opens, in pixels.
SIZE = (1240, 636)


class PlotDialog(QDialog):
    """How ``sheet`` is plotted, from ``draft``; :attr:`answer` once closed."""

    def __init__(
        self,
        document: CadDocument,
        sheet: CadLayout,
        draft: PlotDraft,
        tools: PlotTools,
        choose_tables: Callable[[], list[Path]],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("plot_dialog")
        self.setWindowTitle(tr("Plot - {name}", name=name_of(sheet)))
        self.setStyleSheet(dialog_sheet(self.palette(), self.fontMetrics().height()))
        self._document, self._sheet, self._tools = document, sheet, tools
        self._path = draft.path
        #: Whether that is what we call it, and not what the user did.
        self._suggests = draft.path in (
            suggested_path(document, sheet),
            suggested_path(document, None),
        )
        self._problem = draft.problem
        self._placed: CadPlottedSheet | None = None
        self.answer: PlotAnswer | None = None
        choices = draft.choices or PlotChoices()
        look = tools.styles.look
        self._usual = look.given or DEFAULT_PAPER
        #: How other sheets are plotted, as they were left.
        self._others = dict(draft.others)
        #: The page setup each sheet was given here, or has, and what it says.
        self._given: dict[int, tuple[str, PlotSettings]] = {}
        self.fields = PlotFields(sheet, self._usual, tools.styles.tables, draft.settings, self)
        self.fields.model_scales = lambda: model_scales(document)
        self.fields.model_scale_text = lambda scale: model_scale_text(document, scale)
        self.fields.unit_known = self._unit_known
        self.fields.shown_box = look.shown
        self.fields.refresh()
        self.setups = SetupGroup(document, self)
        self.setups.chosen.connect(self._use_setup)
        self.setups.add_wanted.connect(self._add_setup)
        self.fields.columns[0].insertWidget(0, self.setups)
        self.fields.columns[0].insertWidget(1, self._pdf_group(choices))
        self.sheets = SheetList(
            document,
            (sheet.id,) if draft.sheets is None else draft.sheets,
            sheet.id,
            choices.apart,
            self._said_of,
            self,
        )
        self.sheets.seen_changed.connect(self.see)
        self.sheets.changed.connect(self._sheets_changed)
        self.keeps = Check(tr("Keep the changes when plotting"), self)
        self.keeps.setChecked(choices.keeps)
        self.fields.options.line(self.keeps)
        self.side = PlotSide(
            look,
            {
                "find": (tr("Find it…"), lambda: self.desk.bring()),
                "monochrome": (
                    tr("Use {name}", name=MONOCHROME),
                    lambda: self.fields.change(plot_styles=MONOCHROME),
                ),
                # Which one is said with the notice.
                "scale": ("", self._use_best_scale),
                "fit": (
                    tr("Fit to the paper"),
                    lambda: self.fields.change(scale=None, offset=None),
                ),
                "center": (tr("Center"), lambda: self.fields.change(offset=None)),
            },
            self,
        )
        self.view = self.side.view
        self._build()
        self._resize_fields()
        self.desk = TableDesk(
            self,
            self.fields,
            self._body,
            self.settings_side,
            (self.several, self.sheets, self.apply, self.larger, self.make, self.cancel),
            tools.styles,
            choose_tables,
            self._follow,
        )
        self.fields.changed.connect(self._changed)
        self.fields.pick_wanted.connect(self._pick)
        self.fields.everywhere_wanted.connect(self._use_everywhere)
        self.view.placed.connect(self._came_out)
        self._table: tuple[int, str, bool, CadPlotStyles | None] | None = None
        self._follow()
        self.fields.say(self.fields.table_note())
        self.enlarge(draft.enlarged)
        self.unfold(draft.sheets is not None)
        self._name_buttons()
        if self.unfolded:
            self._widen(WIDTH)
        self.make.setFocus()

    # Making it

    def _pdf_group(self, choices: PlotChoices) -> Fieldset:
        group = Fieldset(tr("PDF"), self)
        self.file = QLineEdit(str(self._path), self)
        self.file.setCursorPosition(0)
        self.file.setToolTip(str(self._path))
        self.file.textEdited.connect(self.file.setToolTip)
        self.browse = QPushButton("…", self)
        self.browse.setAutoDefault(False)
        self.browse.setToolTip(tr("Choose where to write it"))
        self.browse.setAccessibleName(self.browse.toolTip())
        small(self.browse, 30, BUTTON)
        self.browse.clicked.connect(self._browse)
        row = QHBoxLayout()
        row.setSpacing(8)
        label = QLabel(tr("File"), self)
        label.setBuddy(self.file)
        group.labels.append(label)
        for widget in (label, self.file, self.browse):
            row.addWidget(widget)
        group.add(row)
        self.layers = Check(tr("With the drawing's layers"), self)
        self.layers.setChecked(choices.layers)
        self.opens = Check(tr("Open when done"), self)
        self.opens.setChecked(choices.opens)
        for check in (self.layers, self.opens):
            group.line(check)
        return group

    def _build(self) -> None:
        rows = QVBoxLayout(self)
        rows.setContentsMargins(0, 0, 0, 0)
        rows.setSpacing(0)
        body = self._body = QHBoxLayout()
        body.setSpacing(0)
        #: The settings, hidden while the view is enlarged.
        self.settings_side = QWidget(self)
        inside = QVBoxLayout(self.settings_side)
        inside.setContentsMargins(AROUND, 4, AROUND, 4)
        inside.addWidget(self.fields)
        body.addWidget(self.settings_side)
        body.addWidget(self.side, 1)
        body.addWidget(self.sheets)
        rows.addLayout(body, 1)
        rows.addWidget(line_across(self))
        rows.addLayout(self._footer())
        self.resize(*SIZE)

    def _footer(self) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setContentsMargins(AROUND, 11, AROUND, 11)
        row.setSpacing(8)
        self.several = QPushButton(tr("Several sheets…"), self)
        self.several.setCheckable(True)
        self.several.setAutoDefault(False)
        self.several.clicked.connect(self._fold)
        row.addWidget(self.several)
        #: What was done while the window is open.
        self.said = QLabel(self)
        self.said.setWordWrap(True)
        row.addWidget(self.said, 1)
        self.apply = QPushButton(self)
        self.apply.clicked.connect(self._apply)
        self.larger = QPushButton(self)
        self.larger.clicked.connect(lambda: self.enlarge(not self.enlarged))
        self.make = QPushButton(tr("Make PDF"), self)
        self.make.setDefault(True)
        self.make.clicked.connect(self._make)
        self.cancel = QPushButton(tr("Cancel"), self)
        self.cancel.clicked.connect(self.reject)
        for button in (self.apply, self.larger, self.make, self.cancel):
            button.setAutoDefault(button is self.make)
            row.addWidget(button)
        return row

    def _resize_fields(self) -> None:
        self.fields.fit_widths(self)
        self.settings_side.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Preferred)

    # What is chosen

    @property
    def draft(self) -> PlotDraft:
        """What is chosen now."""
        choices = PlotChoices(
            self.layers.isChecked(),
            self.opens.isChecked(),
            self.keeps.isChecked(),
            self.sheets.apart.isChecked(),
        )
        path = typed_path(self.file.text(), self._path) if self.file.text().strip() else self._path
        settings = replace(self.fields.settings, layers=choices.layers)
        return PlotDraft(
            settings,
            path,
            choices,
            self.enlarged,
            layout=self._sheet.id,
            others=self._others,
            sheets=self.sheets.ticked if self.unfolded else None,
        )

    @property
    def enlarged(self) -> bool:
        """Whether the view takes the whole window."""
        return self.settings_side.isHidden()

    def enlarge(self, on: bool) -> None:
        self.settings_side.setHidden(on)
        self.larger.setText(tr("Back to the settings") if on else tr("Enlarge the view"))

    # Several sheets

    @property
    def unfolded(self) -> bool:
        """Whether the list of sheets is shown."""
        return not self.sheets.isHidden()

    def unfold(self, on: bool) -> None:
        self.sheets.setHidden(not on)
        self.several.setChecked(on)
        self._count()

    def _fold(self, on: bool) -> None:
        """The list is shown, the window that much wider if it can be."""
        self.unfold(on)
        self._name_file()
        self._widen(WIDTH if on else -WIDTH)

    def _widen(self, by: int) -> None:
        """As much wider as the screen lets it be, so that the view is not
        the one that makes room."""
        if self.isMaximized():
            return
        room = max(0, self.screen().availableSize().width() - self.width())
        self.resize(self.width() + min(by, room), self.height())

    def _sheets_changed(self) -> None:
        """Others are to be plotted, or in other files."""
        self._problem = ""
        self._count()
        self._name_file()
        self._say()

    def _count(self) -> None:
        """Says on its button how many files it makes."""
        plotted = self._plotted()
        self.make.setEnabled(bool(plotted))
        self.make.setText(
            tr("Make {count} PDFs", count=len(plotted))
            if len(plotted) > 1 and self.unfolded and self.sheets.apart.isChecked()
            else tr("Make PDF")
        )

    def _name_file(self) -> None:
        """The file is called after what is plotted, unless the user called it
        something."""
        plotted = self._plotted()
        if self.file.text() == str(self._path) and self._suggests:
            alone = plotted[0] if len(plotted) == 1 else None
            self._path = suggested_path(self._document, alone)
            self.file.setText(str(self._path))
            self.file.setCursorPosition(0)
            self.file.setToolTip(str(self._path))

    def _plotted(self) -> list[CadLayout]:
        """The sheets to plot."""
        if not self.unfolded:
            return [self._sheet]
        ticked = self.sheets.ticked
        return [each for each in sheets_of(self._document) if each.id in ticked]

    def _said_of(self, layout: int) -> tuple[str, bool]:
        """How the sheet of ``layout`` is plotted, and whether its table is
        missing."""
        sheet = next(each for each in sheets_of(self._document) if each.id == layout)
        how = self._others.get(layout) or page_settings(sheet)
        if layout == self._sheet.id:
            how = self.fields.settings
        tables = self._tools.styles.tables
        missing = how.styled and tables.state(how.plot_styles) == "missing"
        return sheet_text(how, sheet.paper_size or self._usual[0], tables), missing

    def see(self, layout: int) -> None:
        """Shows another sheet: what is chosen now is for that one."""
        sheet = sheet_of(self._document, layout)
        if sheet is None or layout == self._sheet.id:
            return
        self._others[self._sheet.id] = self.fields.settings
        self._sheet, self._placed = sheet, None
        self.setWindowTitle(tr("Plot - {name}", name=name_of(sheet)))
        self.desk.sheet_is(layout)
        how = self._others.pop(layout, None) or page_settings(sheet)
        self.fields.show_sheet(sheet, self._usual, how)
        self._name_buttons()
        self._changed()

    def _name_buttons(self) -> None:
        model = self._sheet.is_model
        self.apply.setText(tr("Apply to the model") if model else tr("Apply to layout"))

    # The model's scale

    def _unit_known(self, asks: bool) -> bool:
        """Whether it is known how long the model's unit is; when it is not
        and ``asks``, it is asked, and all is measured again."""
        if self._document.model_unit is not None or not asks:
            return self._document.model_unit is not None
        answer = self._tools.ask_unit()
        if answer == "units":
            self.answer = "units", self.draft
            self.accept()
        if not isinstance(answer, int):
            return False
        self._sheet = self._document.model_layout
        self.fields.place(self._sheet)
        self._table = None
        return True

    def _use_best_scale(self) -> None:
        """The largest scale at which the model fits."""
        best = self.fields.best_scale()
        if best is not None and self._unit_known(True):
            best = self.fields.best_scale() or best
            self.fields.change(scale=best[1], offset=None)

    # The page setups

    def _setup(self) -> str:
        """The page setup whose settings are those chosen; empty: none."""
        sheet = self._sheet
        if sheet.page_setup:
            self._given.setdefault(sheet.id, (sheet.page_setup, page_settings(sheet)))
        name, how = self._given.get(sheet.id, ("", None))
        return name if how is not None and alike(how, self.fields.settings) else ""

    def _use_setup(self, name: str) -> None:
        document, model = self._document, self._sheet.is_model
        setup = find_setup(document, name, of_model=True) if name and model else None
        if setup is None and name:
            setup = find_setup(document, name)
        if setup is None:
            self._given[self._sheet.id] = "", self.fields.settings
            self.setups.follow("", model)
            return
        how = as_setup(setup, self._sheet, self._usual, self.fields.settings)
        self._given[self._sheet.id] = setup.name, how
        self.fields.take(how)

    def _add_setup(self) -> None:
        paper = paper_name(self.fields.page) or tr("another paper")
        model = self._sheet.is_model
        suggested = (
            tr("Model on {paper}", paper=paper) if model else tr("Plot on {paper}", paper=paper)
        )
        asked = SetupNameDialog(self._document, suggested, self, model)

        def keep() -> None:
            how = self.fields.settings
            said = self._tools.add_setup(self._sheet.id, asked.name, how)
            self._given[self._sheet.id] = asked.name, how
            self.setups.follow(self._setup(), model)
            self.said.setText(said)

        run(asked, keep)

    def _changed(self) -> None:
        self._problem = ""
        self.said.clear()
        self.fields.say(self.fields.table_note())
        self._follow()

    def _follow(self) -> None:
        """Has the view show what is chosen."""
        self.setups.follow(self._setup(), self._sheet.is_model)
        self.sheets.refresh()
        how, edited = self.fields.settings, self.desk.edited
        found = edited
        if edited is None and how.styled:
            found = self._tools.styles.tables.find(how.plot_styles)
        table = (self._sheet.id, how.plot_styles.casefold(), how.styled, found)
        if table != self._table:
            self._table = table
            document, layout, look = self._document, self._sheet.id, self._tools.styles.look
            self.view.show_sheet(lambda: preview(document, layout, found, look))
        self.view.show_settings(how, self.fields.page)
        self._say()

    def _came_out(self, placed: CadPlottedSheet | None) -> None:
        self._placed = placed
        self.fields.show_placed(placed, self.view.extents)
        self._say()

    def _say(self) -> None:
        """How it comes out, and what to know of it."""
        paper, placed = page_text(self.fields.page), self._placed
        header = paper if placed is None else f"{paper} · {self._scale_text(placed.scale)}"
        warned = notice(
            self._document,
            self._sheet,
            self.fields.settings,
            self._tools.styles.tables,
            placed,
            self.fields.plotted_size,
        )
        text = self._problem or ("" if warned is None else warned.text)
        remedies = () if self._problem or warned is None else warned.remedies
        best = self.fields.best_scale() if "scale" in remedies else None
        if best is not None:
            self.side.remedies["scale"].setText(tr("Use {name}", name=best[0]))
        elif "scale" in remedies:
            remedies = tuple(each for each in remedies if each != "scale")
        self.side.say(header, text, remedies)

    def _scale_text(self, scale: float) -> str:
        """How large it comes out."""
        if not self._sheet.is_model:
            return size_text(scale)
        if self._document.model_unit is None:
            return tr("fitted to the paper")
        return model_scale_text(self._document, scale)

    # What its buttons do

    def _browse(self) -> None:
        path, _ = QFileDialog.getSaveFileName(
            self,
            tr("Plot to"),
            str(self.draft.path),
            tr("PDF documents (*.pdf)"),
            # It is asked when it is made, whatever way the file was said.
            options=QFileDialog.Option.DontConfirmOverwrite,
        )
        if path:
            self.file.setText(str(typed_path(path, self._path)))
            self.file.setToolTip(self.file.text())

    def _use_everywhere(self) -> None:
        everywhere = self._tools.styles.use_everywhere
        if everywhere is not None:
            name = self.fields.settings.plot_styles
            for layout, how in self._others.items():
                self._others[layout] = replace(how, plot_styles=name)
            self.fields.say(everywhere(name))
            self.sheets.refresh()

    def _apply(self) -> None:
        self.said.setText(self._tools.keep(self._sheet.id, self.fields.settings))

    def _pick(self) -> None:
        self.answer = "pick", self.draft
        self.accept()

    def _make(self) -> None:
        draft = self.draft
        names = [name_of(each) for each in self._plotted()]
        there = [
            p for p in files_of(draft.path, names, self.sheets.apart.isChecked()) if p.exists()
        ]
        if there:
            question = (
                tr("{name} already exists. Replace it?", name=there[0].name)
                if len(there) == 1
                else tr("Files that exist already: {count}. Replace them?", count=len(there))
            )
            answer = QMessageBox.question(self, tr("Make PDF"), question)
            if answer != QMessageBox.StandardButton.Yes:
                return
        self.answer = "make", draft
        self.accept()

    def reject(self) -> None:
        """Out of the editor of the table first, when it is open."""
        if self.desk.editor is not None:
            self.desk.close_editor()
            return
        super().reject()

    def done(self, result: int) -> None:
        self.desk.close_down()
        self.view.close_down()
        super().done(result)

    def changeEvent(self, event: QEvent) -> None:  # noqa: N802 (Qt API)
        if event.type() == QEvent.Type.PaletteChange:
            self.setStyleSheet(dialog_sheet(self.palette(), self.fontMetrics().height()))
        super().changeEvent(event)


def ask_plot(
    document: CadDocument,
    sheet: CadLayout,
    draft: PlotDraft,
    tools: PlotTools,
    choose_tables: Callable[[], list[Path]],
    parent: QWidget | None = None,
) -> PlotAnswer | None:
    """Shows the window; what it closed for, or None when it was cancelled."""
    dialog = PlotDialog(document, sheet, draft, tools, choose_tables, parent)
    dialog.exec()
    return dialog.answer
