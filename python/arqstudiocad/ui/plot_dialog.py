"""The Plot window (ADR 0074 D1, proposal B): how a sheet is plotted at the
left and, at the right, the sheet as it will come out. Nothing of the drawing
changes until the PDF is made, or the settings are applied to the layout."""

from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QPainter, QPainterPath, QPalette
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

from arqstudiocad.core import CadDocument, CadLayout, CadPlottedSheet
from arqstudiocad.i18n import tr
from arqstudiocad.layout_making import page_text
from arqstudiocad.plot_asking import (
    PlotAnswer,
    PlotChoices,
    PlotDraft,
    PlotTools,
    Remedy,
    notice,
    size_text,
)
from arqstudiocad.plotting import preview, typed_path
from arqstudiocad.ui.dialog_look import (
    Check,
    Fieldset,
    NumberField,
    accent,
    align,
    dialog_sheet,
    small,
)
from arqstudiocad.ui.plot_fields import (
    BUTTON,
    LABELS,
    MONOCHROME,
    NUMBER,
    PlotFields,
    bring_tables,
)
from arqstudiocad.ui.plot_view import NOTCH, PlotView

#: The window as it opens, in pixels, its bars and what is around its groups.
SIZE = (1240, 636)
HEADER, AROUND = 34, 10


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
        self.setWindowTitle(tr("Plot - {name}", name=sheet.name))
        self.setStyleSheet(dialog_sheet(self.palette(), self.fontMetrics().height()))
        self._document, self._sheet, self._tools = document, sheet, tools
        self._choose_tables = choose_tables
        self._path = draft.path
        self._problem = draft.problem
        self._placed: CadPlottedSheet | None = None
        self.answer: PlotAnswer | None = None
        choices = draft.choices or PlotChoices()
        look = tools.look
        usual = look.given or (sheet.paper_size or (297.0, 210.0), sheet.margins)
        self.fields = PlotFields(sheet, usual, tools.tables, draft.settings, self)
        self.fields.columns[0].insertWidget(0, self._pdf_group(choices))
        self.keeps = Check(tr("Keep the changes when plotting"), self)
        self.keeps.setChecked(choices.keeps)
        self.fields.options.line(self.keeps)
        self.view = PlotView(look, self)
        self._build()
        self._resize_fields()
        self.fields.changed.connect(self._changed)
        self.fields.pick_wanted.connect(self._pick)
        self.fields.bring_wanted.connect(self._bring)
        self.fields.everywhere_wanted.connect(self._use_everywhere)
        self.view.placed.connect(self._came_out)
        self._table: tuple[str, bool] | None = None
        self._follow()
        self.fields.say(self.fields.table_note())
        self.enlarge(draft.enlarged)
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
        body = QHBoxLayout()
        body.setSpacing(0)
        #: The settings, hidden while the view is enlarged.
        self.settings_side = QWidget(self)
        inside = QVBoxLayout(self.settings_side)
        inside.setContentsMargins(AROUND, 4, AROUND, 4)
        inside.addWidget(self.fields)
        body.addWidget(self.settings_side)
        right = QVBoxLayout()
        right.setSpacing(0)
        header = QHBoxLayout()
        header.setContentsMargins(AROUND, 4, AROUND, 4)
        header.setSpacing(6)
        #: The paper, and how large the sheet comes out on it.
        self.header = QLabel(self)
        self.header.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.header.setMinimumHeight(HEADER - 8)
        header.addWidget(self.header, 1)
        for text, tip, does in (
            ("\u2212", tr("Zoom out"), lambda: self.view.zoom_by(1.0 / NOTCH)),
            ("+", tr("Zoom in"), lambda: self.view.zoom_by(NOTCH)),
            (tr("Whole"), tr("The whole paper"), self.view.zoom_whole),
        ):
            button = QPushButton(text, self)
            button.setToolTip(tip)
            button.setAccessibleName(tip)
            button.setAutoDefault(False)
            small(button, max(BUTTON, button.fontMetrics().horizontalAdvance(text) + 18), BUTTON)
            button.clicked.connect(lambda _on=False, does=does: does())
            header.addWidget(button)
        right.addLayout(header)
        right.addWidget(self._notice_bar())
        right.addWidget(self.view, 1)
        body.addLayout(right, 1)
        rows.addLayout(body, 1)
        line = QWidget(self)
        line.setFixedHeight(1)
        line.setAutoFillBackground(True)
        line.setBackgroundRole(QPalette.ColorRole.Mid)
        rows.addWidget(line)
        rows.addLayout(self._footer())
        self.resize(*SIZE)

    def _notice_bar(self) -> QWidget:
        #: What to know before plotting, and what can be done about it.
        self.notice_bar = QWidget(self)
        self.notice_bar.setObjectName("plot_notice")
        row = QHBoxLayout(self.notice_bar)
        row.setContentsMargins(AROUND, 6, AROUND, 6)
        row.setSpacing(6)
        row.addWidget(_WarningMark(self.notice_bar))
        self.notice = QLabel(self.notice_bar)
        self.notice.setWordWrap(True)
        row.addWidget(self.notice, 1)
        names: dict[Remedy, str] = {
            "find": tr("Find it…"),
            "monochrome": tr("Use {name}", name=MONOCHROME),
            "fit": tr("Fit to the paper"),
            "center": tr("Center"),
        }
        does: dict[Remedy, Callable[[], object]] = {
            "find": self._bring,
            "monochrome": lambda: self.fields.change(plot_styles=MONOCHROME),
            "fit": lambda: self.fields.change(scale=None, offset=None),
            "center": lambda: self.fields.change(offset=None),
        }
        #: The button of each thing that may be done.
        self.remedies: dict[Remedy, QPushButton] = {}
        for remedy, name in names.items():
            button = QPushButton(name, self.notice_bar)
            button.setAutoDefault(False)
            button.clicked.connect(lambda _on=False, act=does[remedy]: act())
            self.remedies[remedy] = button
            row.addWidget(button)
        return self.notice_bar

    def _footer(self) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setContentsMargins(AROUND, 11, AROUND, 11)
        row.setSpacing(8)
        #: What was done while the window is open.
        self.said = QLabel(self)
        self.said.setWordWrap(True)
        row.addWidget(self.said, 1)
        self.apply = QPushButton(tr("Apply to layout"), self)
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
        align(self, label_width=LABELS)
        for field in self.findChildren(NumberField):
            field.setFixedWidth(NUMBER)
        for wide in (self.fields.table, self.fields.paper):
            wide.setMinimumWidth(120)
            wide.setMaximumWidth(16_777_215)
            wide.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.settings_side.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Preferred)

    # What is chosen

    @property
    def draft(self) -> PlotDraft:
        """What is chosen now."""
        choices = PlotChoices(
            self.layers.isChecked(), self.opens.isChecked(), self.keeps.isChecked()
        )
        path = typed_path(self.file.text(), self._path) if self.file.text().strip() else self._path
        settings = replace(self.fields.settings, layers=choices.layers)
        return PlotDraft(settings, path, choices, self.enlarged)

    @property
    def enlarged(self) -> bool:
        """Whether the view takes the whole window."""
        return self.settings_side.isHidden()

    def enlarge(self, on: bool) -> None:
        self.settings_side.setHidden(on)
        self.larger.setText(tr("Back to the settings") if on else tr("Enlarge the view"))

    def _changed(self) -> None:
        self._problem = ""
        self.said.clear()
        self.fields.say(self.fields.table_note())
        self._follow()

    def _follow(self) -> None:
        """Has the view show what is chosen."""
        how = self.fields.settings
        table = (how.plot_styles.casefold(), how.styled)
        if table != self._table:
            self._table = table
            found = self._tools.tables.find(how.plot_styles) if how.styled else None
            document, layout, look = self._document, self._sheet.id, self._tools.look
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
        self.header.setText(paper if placed is None else f"{paper} · {size_text(placed.scale)}")
        self.header.setToolTip(self.header.text())
        warned = notice(
            self._document,
            self._sheet,
            self.fields.settings,
            self._tools.tables,
            placed,
            self.fields.plotted_size,
        )
        text = self._problem or ("" if warned is None else warned.text)
        remedies = () if self._problem or warned is None else warned.remedies
        self.notice.setText(text)
        self.notice_bar.setHidden(not text)
        for remedy, button in self.remedies.items():
            button.setHidden(remedy not in remedies)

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

    def _bring(self) -> None:
        files = self._choose_tables()
        if not files:
            return
        first, said = bring_tables(files, self._tools.tables, self)
        self._tools.tables_changed()
        self._table = None
        wanted = self.fields.settings.plot_styles
        if first is not None and self._tools.tables.state(wanted) != "found":
            # Looked for the one that was missing, or for any.
            self.fields.change(plot_styles=first)
        else:
            self.fields.refresh()
            self._follow()
        if said:
            self.fields.say(said)

    def _use_everywhere(self) -> None:
        self.fields.say(self._tools.use_everywhere(self.fields.settings.plot_styles))

    def _apply(self) -> None:
        self.said.setText(self._tools.keep(self.fields.settings))

    def _pick(self) -> None:
        self.answer = "pick", self.draft
        self.accept()

    def _make(self) -> None:
        draft = self.draft
        if draft.path.exists():
            answer = QMessageBox.question(
                self,
                tr("Make PDF"),
                tr("{name} already exists. Replace it?", name=draft.path.name),
            )
            if answer != QMessageBox.StandardButton.Yes:
                return
        self.answer = "make", draft
        self.accept()

    def done(self, result: int) -> None:
        self.view.close_down()
        super().done(result)

    def changeEvent(self, event: QEvent) -> None:  # noqa: N802 (Qt API)
        if event.type() == QEvent.Type.PaletteChange:
            self.setStyleSheet(dialog_sheet(self.palette(), self.fontMetrics().height()))
        super().changeEvent(event)


class _WarningMark(QWidget):
    """A triangle in the house orange."""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setFixedSize(16, 16)

    def paintEvent(self, _event: QEvent) -> None:  # noqa: N802 (Qt API)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        shape = QPainterPath()
        shape.moveTo(8, 1.5)
        shape.lineTo(15, 14)
        shape.lineTo(1, 14)
        shape.closeSubpath()
        painter.fillPath(shape, accent(self.palette()))
        painter.setPen(self.palette().window().color())
        painter.drawText(self.rect().adjusted(0, 2, 0, 0), Qt.AlignmentFlag.AlignCenter, "!")
        painter.end()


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
