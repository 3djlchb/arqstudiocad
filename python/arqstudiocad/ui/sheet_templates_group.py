"""The templates of sheets in the page setups' window (ADR 0074 D12): each
with its picture, the user's first, to give a sheet its page, to make a new
one, and to make, change, bring in and take away the user's own."""

from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from typing import Protocol

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QIcon, QImage, QPixmap
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QListView,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
)

from arqstudiocad.commands import Outcome
from arqstudiocad.core import CadChangeSet, CadDocument, CadError, CadLayout
from arqstudiocad.i18n import tr
from arqstudiocad.layout_making import Picture, layout_picture, page_text, paper_name
from arqstudiocad.page_setups import PageTools, page_of
from arqstudiocad.plan_kinds import PlanKind, kind_of, kinds_for
from arqstudiocad.sheet_templates import (
    Changes,
    SheetAsked,
    SheetTemplate,
    made_with,
    of_its_kind,
    opened,
    sheet_alone,
    templates_of,
    wearing,
)
from arqstudiocad.title_blocks import Said, find_title, said_of
from arqstudiocad.title_placing import can_take, put_everywhere, read
from arqstudiocad.ui.background import QtWorker
from arqstudiocad.ui.dialog_look import Fieldset
from arqstudiocad.ui.page_import_dialog import ImportDialog
from arqstudiocad.ui.plot_table_manager import move_to_bin
from arqstudiocad.ui.sheet_template_editor import SheetTemplateEditor

#: How large a picture is, in pixels.
PICTURE = (92, 64)
#: How high the list is: a picture, two lines and its bar.
HIGH = 142


class Host(Protocol):
    """The window they are in."""

    @property
    def sheet(self) -> CadLayout: ...
    def do(self, chosen: str, said: str, *changes: Changes) -> None: ...
    def say(self, text: str, warned: bool = True) -> None: ...
    def read(self, path: Path, then: Callable[[str, CadDocument], None]) -> None: ...
    def leave_for(self, asked: SheetAsked) -> None: ...


@dataclass(frozen=True, slots=True)
class _Seen:
    """What was read of a template."""

    size: tuple[float, float] | None
    picture: Picture


class SheetTemplatesGroup(Fieldset):
    """Those there are for the sheets of ``document``."""

    def __init__(
        self,
        host: Host,
        document: CadDocument,
        tools: PageTools,
        choose_tables: Callable[[], list[Path]],
        choose_drawing: Callable[[], Path | None],
        parent: QDialog,
    ) -> None:
        super().__init__(tr("Templates"), parent)
        self._host, self._document, self._tools = host, document, tools
        self._choose_tables, self._choose_drawing = choose_tables, choose_drawing
        self._window = parent
        self._worker = QtWorker(self, workers=1, name="arq-templates")
        self._undrawn: deque[SheetTemplate] = deque()
        #: What was seen of each file, while it stays as it was.
        self._seen: dict[tuple[SheetTemplate, int], _Seen] = {}
        self._drawing = False
        self.list = QListWidget(self)
        self.list.setViewMode(QListView.ViewMode.IconMode)
        self.list.setFlow(QListView.Flow.LeftToRight)
        self.list.setWrapping(False)
        self.list.setMovement(QListView.Movement.Static)
        self.list.setIconSize(QSize(*PICTURE))
        self.list.setSpacing(4)
        self.list.setFixedHeight(HIGH)
        self.list.setAccessibleName(tr("Templates"))
        self.list.itemSelectionChanged.connect(self._follow)
        self.list.itemDoubleClicked.connect(lambda _item: self._use())
        self.add(self.list)
        row = QHBoxLayout()
        row.setSpacing(6)
        self.use = self._button(tr("Use on This Sheet"), self._use)
        self.sheet = self._button(tr("New Sheet"), self._make_sheet)
        self.new = self._button(tr("New Template…"), self._new)
        self.modify = self._button(tr("Modify…"), self._modify)
        self.remove = self._button(tr("Remove…"), self._remove)
        self.bring = self._button(tr("Import…"), self._import)
        for button in (self.use, self.sheet, self.new, self.modify, self.remove, self.bring):
            row.addWidget(button)
        row.addStretch(1)
        self.add(row)
        self.fill()

    def _button(self, text: str, does: Callable[[], object]) -> QPushButton:
        button = QPushButton(text, self)
        button.setAutoDefault(False)
        button.clicked.connect(lambda: does())
        return button

    # Those there are

    def fill(self, chosen: str = "") -> None:
        """Shows them, the user's first, the one of the user's called
        ``chosen`` chosen."""
        tools = self._tools.templates
        templates = tools.library.own()
        try:
            source = tools.app.open_document(tools.ours)
        except CadError:
            pass  # its file is missing: the user's are there
        else:
            templates.extend(templates_of(source))
            tools.app.close_document(source.id)
        self.list.clear()
        empty = QPixmap(*PICTURE)
        empty.fill(Qt.GlobalColor.transparent)
        for each in templates:
            item = QListWidgetItem(QIcon(empty), each.name)
            item.setTextAlignment(Qt.AlignmentFlag.AlignHCenter)
            item.setData(Qt.ItemDataRole.UserRole, each)
            item.setSizeHint(QSize(PICTURE[0] + 16, PICTURE[1] + 46))
            self.list.addItem(item)
            if each.own and each.name.casefold() == chosen.casefold():
                self.list.setCurrentItem(item)
        if self.list.currentRow() < 0:
            self.list.setCurrentRow(0)
        self._undrawn = deque(templates)
        self._draw_next()
        self._follow()

    def _draw_next(self) -> None:
        """Their pictures, one at a time, for as long as it is open."""
        if self._drawing or not self._undrawn:
            return
        template = self._undrawn.popleft()
        key = template, _stamp(template.path)
        kept = self._seen.get(key)
        if kept is not None:
            self._show(template, kept)
            self._draw_next()
            return
        self._drawing = True
        app, usual = self._tools.templates.app, self._tools.usual

        def read() -> _Seen:
            with opened(app, template) as (source, sheet):
                return _Seen(sheet.paper_size, layout_picture(source, sheet.id, usual, PICTURE))

        def came(outcome: Outcome) -> None:
            self._drawing = False
            if isinstance(outcome.value, _Seen):
                self._seen[key] = outcome.value
                self._show(template, outcome.value)
            self._draw_next()

        self._worker.run(read, came)

    def _show(self, template: SheetTemplate, seen: _Seen) -> None:
        for row in range(self.list.count()):
            item = self.list.item(row)
            if item.data(Qt.ItemDataRole.UserRole) == template:
                width, height, pixels = seen.picture
                form = QImage.Format.Format_RGBA8888_Premultiplied
                image = QImage(pixels, width, height, 4 * width, form).copy()
                item.setIcon(QIcon(QPixmap.fromImage(image)))
                size = seen.size
                paper = "" if size is None else paper_name(size) or tr("Custom")
                item.setText(f"{template.name}\n{paper}")
                page = tr("without a paper") if size is None else page_text(size)
                item.setToolTip(f"{template.name}\n{page}")

    @property
    def templates(self) -> list[SheetTemplate]:
        rows = (self.list.item(row) for row in range(self.list.count()))
        return [item.data(Qt.ItemDataRole.UserRole) for item in rows]

    @property
    def chosen(self) -> SheetTemplate | None:
        item = self.list.currentItem()
        template: SheetTemplate | None = (
            None if item is None else item.data(Qt.ItemDataRole.UserRole)
        )
        return template

    def _follow(self) -> None:
        chosen = self.chosen
        for button in (self.use, self.sheet, self.modify):
            button.setEnabled(chosen is not None)
        self.remove.setEnabled(chosen is not None and chosen.own)

    # What is done with one

    def _use(self) -> None:
        """Gives the sheet its page: its paper, its table and how it is
        plotted."""
        template, sheet = self.chosen, self._host.sheet
        if template is not None:
            self._give(template, [sheet.id])

    def _give(self, template: SheetTemplate, layouts: list[int]) -> None:
        tools = self._tools
        try:
            with opened(tools.templates.app, template) as (source, made):
                page, kind = page_of(made, tools.usual), kind_of(source, made.id)
                title = said_of(source, made.id)
        except CadError as error:
            self._cannot(template.name, error)
            return
        called, worn = wearing(self._document, layouts, template, page, tools.usual)
        changes: list[Changes] = list(worn)
        names = {each.id: each.name for each in self._document.layouts}
        if kind is not None:
            # One after another: each takes the number after the last.
            known = kinds_for(self._document, tools.templates.kinds.load())
            changes.extend(partial(_number, layout, kind, known) for layout in layouts)
            names[layouts[0]] = of_its_kind(self._document, layouts[0], kind, known)[0]
        put, left = self._title(title, layouts)
        changes.extend(put)
        if left:
            said = left
        elif len(layouts) == 1:
            name = names[layouts[0]]
            said = tr("{layout} uses {name}.", layout=name, name=called)
        else:
            said = tr("{count} layouts use {name}.", count=len(layouts), name=called)
        self._host.do(called, said, *changes)

    def _title(self, said: Said | None, layouts: list[int]) -> tuple[list[Changes], str]:
        """What gives ``layouts`` the title block that ``said`` tells of, and
        what to know when it is not given."""
        tools, document = self._tools.templates, self._document
        if said is None:
            return [], ""
        title = find_title(tools, said)
        if title is None:
            return [], tr("The title block {name} is not among yours.", name=said.name)
        taking = [each for each in layouts if can_take(document, each)]
        others = [each.name for each in document.layouts if each.id in set(layouts) - set(taking)]
        note = ""
        if others:
            names = ", ".join(others)
            note = tr("Without its title block, over what is drawn: {names}.", names=names)
        if not taking:
            return [], note

        def change(document: CadDocument) -> None:
            with read(tools.app, title) as found:
                put_everywhere(tools.app, document, taking, found)

        return [change], note

    def _cannot(self, name: str, error: Exception) -> None:
        self._host.say(tr("{name} cannot be read: {reason}", name=name, reason=error))

    def _make_sheet(self) -> None:
        if self.chosen is not None:
            self._host.leave_for(SheetAsked(self.chosen))

    # The user's own

    def _new(self) -> None:
        self._edit(self._tools.templates.library.free_name(tr("My sheet")))

    def _modify(self) -> None:
        """One of ours is left as it is: a copy of the user's is made."""
        chosen = self.chosen
        if chosen is None:
            return
        if chosen.own:
            self._edit(chosen.name, now=chosen)
        else:
            free = self._tools.templates.library.free_name(chosen.name)
            self._edit(free, start=chosen)

    def _edit(
        self, name: str, now: SheetTemplate | None = None, start: SheetTemplate | None = None
    ) -> None:
        editor = SheetTemplateEditor(
            self._document,
            self._host.sheet,
            self._tools,
            self.templates,
            self._choose_tables,
            name,
            now,
            start or "sheet",
            lambda said, change: self._host.do("", said, change),
            self._window,
        )
        if editor.exec() != QDialog.DialogCode.Accepted or editor.made is None:
            # A title block may have changed all the same.
            self.fill("" if now is None else now.name)
            return
        made = editor.made
        self.fill(made.name)
        self._host.say(tr("Template {name} saved.", name=made.name), warned=False)
        if now is not None:
            self._follow_it(now.name, made)

    def _follow_it(self, was: str, made: SheetTemplate) -> None:
        """Has the sheets of this drawing made with it change too, when that
        is wanted (P2)."""
        sheets = made_with(self._document, was)
        if not sheets:
            return
        names = ", ".join(each.name for each in sheets)
        asked = QMessageBox(self._window)
        asked.setIcon(QMessageBox.Icon.Question)
        asked.setWindowTitle(tr("Modify Template: {name}", name=made.name))
        asked.setText(tr("These sheets were made with it: {names}.", names=names))
        asked.setInformativeText(
            tr(
                "Changing them gives them its page and its title block; what else is on them "
                "stays, viewports too."
            )
        )
        change = asked.addButton(tr("Change the Sheets"), QMessageBox.ButtonRole.AcceptRole)
        leave = asked.addButton(tr("Only the Template"), QMessageBox.ButtonRole.RejectRole)
        asked.setDefaultButton(leave)
        asked.exec()
        ids = [each.id for each in sheets]
        if asked.clickedButton() is change:
            self._give(made, ids)
        elif was != made.name:
            said = tr("Template {name} saved.", name=made.name)
            self._host.do("", said, lambda d: d.set_sheet_template(ids, made.name))

    def _remove(self) -> None:
        chosen = self.chosen
        if chosen is None or not chosen.own:
            return
        question = tr(
            "Remove the template {name}? The sheets made with it stay as they are.",
            name=chosen.name,
        )
        answer = QMessageBox.question(self._window, tr("Remove Template"), question)
        if answer != QMessageBox.StandardButton.Yes:
            return
        try:
            self._tools.templates.library.remove(chosen.name, move_to_bin)
        except OSError as error:
            self._host.say(str(error))
            return
        self.fill()
        self._host.say(tr("{name} is in the bin.", name=chosen.name), warned=False)

    def _import(self) -> None:
        path = self._choose_drawing()
        if path is not None:
            self._host.read(path, self._bring)

    def _bring(self, name: str, source: CadDocument) -> None:
        library = self._tools.templates.library
        rows = []
        for each in source.layouts:
            size = each.paper_size
            lines = [each.name, tr("without a paper") if size is None else page_text(size)]
            free = library.free_name(each.name)
            if free != each.name:
                lines.append(tr("There is one already: it comes in as {name}", name=free))
            rows.append((each.name, lines))
        heading = tr("Layouts of {name}", name=name)
        dialog = ImportDialog(tr("Import Templates"), heading, rows, self._window)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        brought: list[str] = []
        try:
            for each in source.layouts:
                if each.name not in dialog.chosen:
                    continue
                free = library.free_name(each.name)
                app = self._tools.templates.app
                alone, _ = sheet_alone(app, source, each.id, free)
                try:
                    brought.append(library.save(alone, free).name)
                finally:
                    app.close_document(alone.id)
        except (CadError, OSError) as error:
            self._host.say(tr("It could not be kept: {reason}", reason=error))
        else:
            names = ", ".join(brought)
            self._host.say(tr("Templates imported: {names}.", names=names), warned=False)
        self.fill(brought[-1] if brought else "")

    def close_down(self) -> None:
        self._undrawn.clear()
        self._worker.shutdown()


def _number(
    layout: int, kind: PlanKind, known: list[PlanKind], document: CadDocument
) -> CadChangeSet:
    return of_its_kind(document, layout, kind, known)[1](document)


def _stamp(path: Path) -> int:
    try:
        return path.stat().st_mtime_ns
    except OSError:
        return 0


__all__ = ["Host", "SheetTemplatesGroup"]
