"""The Hatch Patterns manager (HATCHPATTERNS, ADR 0070 D2), as the mockup the
maintainer approved on 2026-12-24: every pattern there is, the bundled ones,
the user's and the drawing's, each with its picture and by groups; the one
chosen, large, turned by any angle and at any scale.

Only the user's can be changed: another is duplicated first, and the copy
may be kept already turned. Each change goes to the user's file at once, and
Undo takes it back. Sizes are millimetres, whatever the drawing's units.

A new pattern is written by lines, or made from objects of the drawing: for
this the manager closes with what it had in :attr:`picking`, and is opened
again with it once they are picked. Hatching with the pattern chosen comes
with HATCH (delivery 4): its button is here, not yet enabled."""

import math
from collections.abc import Callable, Iterable, Sequence
from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QKeySequence, QPalette, QShortcut, QShowEvent
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMenu,
    QMessageBox,
    QPushButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from arqstudiocad.core import CadDocument
from arqstudiocad.hatch_patterns import (
    HatchPattern,
    copied,
    file_text,
    free_name,
    parse_patterns,
    says_inches,
)
from arqstudiocad.i18n import fold_name, tr
from arqstudiocad.pattern_drafts import PatternDraft
from arqstudiocad.product import APP_NAME
from arqstudiocad.ui.dialog_look import Check, Fieldset, NumberField, accent, dialog_sheet, small
from arqstudiocad.ui.list_settings import matches
from arqstudiocad.ui.number_format import format_number
from arqstudiocad.ui.pattern_drawing_dialog import PatternDrawingDialog
from arqstudiocad.ui.pattern_files_dialogs import ExportPatternsDialog, ImportPatternsDialog
from arqstudiocad.ui.pattern_lines_dialog import PatternLinesDialog
from arqstudiocad.ui.pattern_names import NameFields
from arqstudiocad.ui.pattern_picture import (
    AngleDial,
    AngleField,
    PatternGallery,
    PatternView,
    around,
    number_in,
    set_number,
)
from arqstudiocad.ui.pattern_texts import LOOKS_LIKE, described, group_names

#: Keeps the user's patterns; OSError when it cannot.
Keep = Callable[[list[HatchPattern]], None]

ALL, MINE, DRAWN = "all", "mine", "drawing"
#: The angles with a button of their own, in degrees.
ANGLES = (0, 30, 45, 60, 90, 135)


class PatternNameDialog(QDialog):
    """A pattern's name and what it is, and what else to do with the copy:
    ``checks``, each a text and whether it is on at first."""

    def __init__(
        self,
        title: str,
        go: str,
        name: str,
        description: str,
        taken: Iterable[str],
        checks: Sequence[tuple[str, bool]] = (),
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setStyleSheet(dialog_sheet(self.palette(), self.fontMetrics().height()))
        self.names = NameFields(name, description, taken, self)
        self.names.name.selectAll()
        layout = QVBoxLayout(self)
        layout.addWidget(self.names)
        self.checks = [Check(text, self) for text, _on in checks]
        for box, (_text, on) in zip(self.checks, checks, strict=True):
            box.setChecked(on)
            layout.addWidget(box)
        buttons = QDialogButtonBox(self)
        self.go = QPushButton(go, self)
        buttons.addButton(self.go, QDialogButtonBox.ButtonRole.AcceptRole)
        buttons.addButton(tr("Cancel"), QDialogButtonBox.ButtonRole.RejectRole)
        self.go.setDefault(True)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.names.changed.connect(lambda: self.go.setEnabled(self.names.good()))
        self.go.setEnabled(self.names.good())
        self.setMinimumWidth(560)


class HatchPatternsDialog(QDialog):
    """Every hatch pattern there is: ``bundled``, ``mine`` and those of the
    drawing, each with how many hatches have it. The user's go to ``keep``
    after each change."""

    def __init__(
        self,
        bundled: Sequence[HatchPattern],
        mine: Sequence[HatchPattern],
        drawn: Sequence[tuple[HatchPattern, int]],
        keep: Keep,
        parent: QWidget | None = None,
        document: CadDocument | None = None,
        draft: PatternDraft | None = None,
    ) -> None:
        super().__init__(parent)
        self._document = document
        self._draft = draft
        #: What the dialog that makes a pattern from the drawing holds, when
        #: the manager closes for something to be picked there.
        self.picking: PatternDraft | None = None
        #: The pattern to hatch with, when it closes for that.
        self.hatching: HatchPattern | None = None
        self.setObjectName("hatch_patterns_dialog")
        self.setWindowTitle(tr("Hatch Patterns"))
        self.setStyleSheet(dialog_sheet(self.palette(), self.fontMetrics().height()))
        self._bundled = list(bundled)
        self.mine = list(mine)
        # One of the drawing's that is there already is not shown twice.
        names = {p.name.upper() for p in self._bundled}
        self._drawn = [p for p, _uses in drawn if p.name.upper() not in names]
        self._uses = {p.name.upper(): uses for p, uses in drawn}
        self._keep = keep
        self._undo: list[tuple[list[HatchPattern], str | None]] = []
        self._says = {p.name: described(p) for p in self._bundled}
        self._name: str | None = None

        body = QHBoxLayout()
        body.setSpacing(14)
        body.addLayout(self._groups_column())
        body.addLayout(self._gallery_column(), 1)
        body.addLayout(self._chosen_column())
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.addLayout(body, 1)
        layout.addLayout(self._note_row())
        layout.addLayout(self._buttons_row())
        self.resize(1210, 740)  # five pictures in a row

        for key, act in (
            (QKeySequence(Qt.Key.Key_F2), self.rename),
            (QKeySequence(Qt.Key.Key_Delete), self.delete),
        ):
            QShortcut(key, self.gallery, act, context=Qt.ShortcutContext.WidgetShortcut)
        QShortcut(QKeySequence(QKeySequence.StandardKey.Undo), self, self.undo)
        QShortcut(QKeySequence(QKeySequence.StandardKey.Find), self, self.search.setFocus)
        self.refresh(self._bundled[0].name if self._bundled else None)
        self.gallery.setFocus()

    # What it is made of.

    def _groups_column(self) -> QVBoxLayout:
        self.groups = QTreeWidget(self)
        self.groups.setColumnCount(2)
        self.groups.setHeaderHidden(True)
        self.groups.setRootIsDecorated(False)
        self.groups.setAccessibleName(tr("Groups"))
        self.groups.header().setStretchLastSection(False)
        self.groups.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.groups.header().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        #: The row of each group.
        self._rows: dict[str, QTreeWidgetItem] = {}
        titles = group_names()
        named = list(dict.fromkeys(p.group for p in self._bundled))
        for key, text in (
            (ALL, tr("All patterns")),
            *((group, titles.get(group, group)) for group in named),
            (MINE, tr("Mine")),
            (DRAWN, tr("In the drawing")),
        ):
            item = QTreeWidgetItem([text, ""])
            item.setData(0, Qt.ItemDataRole.UserRole, key)
            item.setTextAlignment(1, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self.groups.addTopLevelItem(item)
            self._rows[key] = item
        self.groups.setCurrentItem(self._rows[ALL])
        self.groups.currentItemChanged.connect(lambda *_items: self.refresh(self._name))
        widest = self.groups.sizeHintForColumn(0) + self.fontMetrics().horizontalAdvance("0000")
        self.groups.setFixedWidth(max(190, widest + 20))
        column = QVBoxLayout()
        column.addWidget(QLabel(tr("Groups:"), self))
        column.addWidget(self.groups, 1)
        return column

    def _gallery_column(self) -> QVBoxLayout:
        self.search = QLineEdit(self)
        self.search.setPlaceholderText(tr("Search: brick, wood, EARTH…"))
        self.search.setAccessibleName(tr("Search a pattern"))
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(lambda _text: self.refresh(self._name))
        self.count = QLabel(self)
        top = QHBoxLayout()
        top.addWidget(self.search, 1)
        top.addWidget(self.count)
        self.gallery = PatternGallery(self)
        self.gallery.setAccessibleName(tr("Patterns"))
        self.gallery.currentItemChanged.connect(lambda *_items: self._picked())
        self.gallery.itemDoubleClicked.connect(lambda _item: self._opened())
        self.nothing = QLabel(tr("No pattern with that name in this group."), self)
        self.nothing.setWordWrap(True)
        column = QVBoxLayout()
        column.addLayout(top)
        column.addWidget(self.nothing)
        column.addWidget(self.gallery, 1)
        return column

    def _chosen_column(self) -> QVBoxLayout:
        self.title = QLabel(self)
        font = self.title.font()
        font.setPointSizeF(font.pointSizeF() * 1.15)
        self.title.setFont(font)
        self.view = PatternView(self)
        self.view.setFixedWidth(340)
        self.picture = self.view.picture
        self.picture.setAccessibleName(tr("The pattern chosen, with its angle and scale"))
        self.facts = QFormLayout()
        self.facts.setHorizontalSpacing(12)
        self.fact: dict[str, QLabel] = {}
        for key, text in (
            ("name", tr("Name")),
            ("author", tr("Author")),
            ("sizes", tr("Measures")),
            ("like", tr("In AutoCAD")),
            ("uses", tr("In the drawing")),
        ):
            value = QLabel(self)
            value.setWordWrap(True)
            value.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            self.fact[key] = value
            self.facts.addRow(text, value)
        column = QVBoxLayout()
        column.addWidget(self.title)
        column.addWidget(self.view, 1)
        column.addWidget(self._turn_box())
        column.addLayout(self.facts)
        return column

    def _turn_box(self) -> Fieldset:
        box = Fieldset(tr("Turn and enlarge"), self)
        self.dial = AngleDial(box)
        self.dial.setToolTip(tr("Drag to turn. With Shift, by 15 degrees."))
        self.dial.turned.connect(self.turn)
        self.angle, self.scale = AngleField(box), NumberField(0.0, zero=False, parent=box)
        set_number(self.angle, 0.0)
        set_number(self.scale, 1.0)
        fields = QFormLayout()
        for text, field, name in (
            (tr("Angle:"), self.angle, tr("Angle in degrees")),
            (tr("Scale:"), self.scale, tr("Scale")),
        ):
            field.setFixedSize(98, max(24, field.fontMetrics().height() + 9))
            field.setAccessibleName(name)
            field.lineEdit().textChanged.connect(lambda _text: self._placed())
            fields.addRow(text, field)
        row = QHBoxLayout()
        row.setSpacing(12)
        row.addWidget(self.dial)
        row.addLayout(fields)
        row.addStretch(1)
        box.add(row)
        self.angles: dict[int, QPushButton] = {}
        chips = QHBoxLayout()
        chips.setSpacing(5)
        for degrees in ANGLES:
            button = QPushButton(f"{degrees}°", box)
            button.setAutoDefault(False)
            button.setCheckable(True)
            small(button, 44, 26)
            button.clicked.connect(lambda _on=False, to=degrees: self.turn(to))
            self.angles[degrees] = button
            chips.addWidget(button)
        chips.addStretch(1)
        box.add(chips)
        return box

    def _note_row(self) -> QHBoxLayout:
        self.note = QLabel(self)
        ink = QPalette(self.note.palette())
        ink.setColor(QPalette.ColorRole.WindowText, accent(self.palette()))
        self.note.setPalette(ink)
        self.undo_link = QLabel(f'<a href="undo">{tr("Undo")}</a>', self)
        self.undo_link.linkActivated.connect(lambda _to: self.undo())
        self.undo_link.hide()
        row = QHBoxLayout()
        row.setSpacing(12)
        row.addWidget(self.note)
        row.addWidget(self.undo_link)
        row.addStretch(1)
        return row

    def _buttons_row(self) -> QHBoxLayout:
        def button(text: str, act: Callable[[], object] | None) -> QPushButton:
            made = QPushButton(text, self)
            made.setAutoDefault(False)
            if act is None:
                made.setEnabled(False)
            else:
                made.clicked.connect(lambda _on=False: act())
            row.addWidget(made)
            return made

        row = QHBoxLayout()
        row.setSpacing(6)
        self.new_button = button(tr("New"), None)
        self.new_button.setEnabled(True)
        menu = QMenu(self.new_button)
        self.new_by_lines = menu.addAction(tr("By lines..."))
        self.new_by_lines.triggered.connect(lambda _on=False: self.make_by_lines())
        self.new_from_drawing = menu.addAction(tr("From a drawing..."))
        self.new_from_drawing.triggered.connect(lambda _on=False: self.make_from_drawing())
        self.new_from_drawing.setEnabled(self._document is not None)
        self.new_button.setMenu(menu)
        self.modify_button = button(tr("Modify..."), self.modify)
        self.duplicate_button = button(tr("Duplicate..."), self.duplicate)
        self.rename_button = button(tr("Rename..."), self.rename)
        self.delete_button = button(tr("Delete..."), self.delete)
        row.addSpacing(12)
        self.import_button = button(tr("Import..."), self.import_patterns)
        self.export_button = button(tr("Export..."), self.export_patterns)
        row.addStretch(1)
        self.hatch_button = button(tr("Hatch with this one"), self.hatch)
        self.close_button = button(tr("Close"), self.accept)
        return row

    def hatch(self) -> None:
        """Closes to hatch with the pattern chosen."""
        self.hatching = self.gallery.pattern()
        self.accept()

    # What is shown.

    def group(self) -> str:
        """The group chosen."""
        item = self.groups.currentItem()
        return ALL if item is None else str(item.data(0, Qt.ItemDataRole.UserRole))

    def _everything(self) -> list[tuple[str, HatchPattern]]:
        """Every pattern with its group; the user's go before the drawing's."""
        mine = {p.name.upper() for p in self.mine}
        return [
            *((p.group, p) for p in self._bundled),
            *((MINE, p) for p in self.mine),
            *((DRAWN, p) for p in self._drawn if p.name.upper() not in mine),
        ]

    def says(self, pattern: HatchPattern) -> str:
        """What ``pattern`` is, as shown."""
        return (self._says.get(pattern.name) if pattern.group else None) or described(pattern)

    def refresh(self, chosen: str | None = None) -> None:
        """Shows what the group and the search say, ``chosen`` chosen, or the
        first when it is not there."""
        typed = self.search.text().strip()
        found = []
        for group, pattern in self._everything():
            says, badge = self.says(pattern), ""
            if not (matches(pattern.name, typed) or matches(says, typed)):
                badge = _alike(pattern, typed)
                if not badge:
                    continue
            found.append((group, pattern, says, badge))
        for key, item in self._rows.items():
            item.setText(1, str(sum(key in (ALL, group) for group, *_rest in found)))
        inside = self.group()
        shown = [(p, says, badge) for group, p, says, badge in found if inside in (ALL, group)]
        self.gallery.show_patterns(shown, chosen)
        if self.gallery.pattern() is None and shown:
            self.gallery.setCurrentRow(0)
        self.count.setText(
            tr("{shown} of {count} patterns", shown=len(shown), count=len(self._everything()))
        )
        self.nothing.setVisible(not shown)
        self.gallery.setVisible(bool(shown))
        self._picked()

    def _picked(self) -> None:
        """Shows the pattern chosen; the one shown stays when none is."""
        pattern = self.gallery.pattern()
        own = pattern is not None and self.is_mine(pattern)
        why = "" if own else tr("Only yours can be changed: duplicate this one to have a copy.")
        for button in (self.modify_button, self.rename_button, self.delete_button):
            button.setEnabled(own)
            button.setToolTip(why)
        self.duplicate_button.setEnabled(pattern is not None)
        self.hatch_button.setEnabled(pattern is not None and self._document is not None)
        for row in range(self.facts.rowCount()):
            self.facts.setRowVisible(row, pattern is not None)
        if pattern is None:
            self.title.setText("")
            self.picture.show_pattern(None)
            return
        self._name = pattern.name
        self.title.setText(self.says(pattern))
        self.picture.show_pattern(pattern)
        self._placed()
        self.fact["name"].setText(pattern.name)
        self.fact["author"].setText(self._author(pattern, own))
        self.fact["sizes"].setText(
            {
                True: tr("The real ones, in mm"),
                False: tr("On paper, in mm"),
                None: tr("In mm"),
            }[pattern.real]
        )
        alike = LOOKS_LIKE.get(pattern.name, ()) if pattern.group else ()
        uses = self._uses.get(pattern.name.upper(), 0)
        self.fact["like"].setText(tr("Like {names}", names=", ".join(alike)))
        self.fact["uses"].setText(tr("Hatches with it: {count}", count=uses))
        self.facts.setRowVisible(self.fact["like"], bool(alike))
        self.facts.setRowVisible(self.fact["uses"], uses > 0)

    def _author(self, pattern: HatchPattern, own: bool) -> str:
        if not own:
            return pattern.author or tr("Unknown: it comes with the drawing")
        if pattern.author and pattern.author != APP_NAME:
            return tr("You, from one by {name}", name=pattern.author)
        return tr("You")

    def is_mine(self, pattern: HatchPattern) -> bool:
        """Whether ``pattern`` is one of the user's."""
        return any(p is pattern for p in self.mine)

    # Its angle and its scale.

    def degrees(self) -> float:
        """The angle, between 0 and 360; the last good one while what is
        typed is none."""
        value = number_in(self.angle)
        return math.degrees(self.picture.angle) if value is None else around(value)

    def factor(self) -> float:
        """The scale; the last good one while what is typed is none."""
        value = number_in(self.scale, 0.0)
        return self.picture.scale if value is None else value

    def turn(self, degrees: float) -> None:
        """Turns the pattern to ``degrees``."""
        set_number(self.angle, degrees)

    def _placed(self) -> None:
        degrees, scale = self.degrees(), self.factor()
        self.picture.place(math.radians(degrees), scale)
        self.dial.show_angle(degrees)
        for each, button in self.angles.items():
            button.setChecked(each == round(degrees, 6))

    # The user's patterns.

    def _warn(self, message: str) -> None:
        QMessageBox.warning(self, tr("Hatch Patterns"), message)

    def _taken(self) -> set[str]:
        return {p.name.upper() for _group, p in self._everything()}

    def _change(self, patterns: list[HatchPattern], chosen: str | None, note: str) -> bool:
        """Makes ``patterns`` the user's, and says so with a way back; False
        when they could not be kept, and then nothing changes."""
        try:
            self._keep(patterns)
        except OSError as error:
            self._warn(tr("Your patterns were not saved: {reason}", reason=error))
            return False
        self._undo.append((self.mine, self._name))
        self._show_change(patterns, chosen, note)
        return True

    def _show_change(self, patterns: list[HatchPattern], chosen: str | None, note: str) -> None:
        self.mine = patterns
        self.note.setText(note)
        self.undo_link.setVisible(bool(self._undo))
        if chosen is not None:
            # Where it is seen, whatever was searched before.
            self.search.clear()
            if self.group() not in (ALL, MINE):
                self.groups.setCurrentItem(self._rows[MINE])
        self.refresh(chosen or self._name)

    def undo(self) -> None:
        """Takes back the last change."""
        if not self._undo:
            return
        patterns, name = self._undo[-1]
        try:
            self._keep(patterns)
        except OSError as error:
            self._warn(tr("Your patterns were not saved: {reason}", reason=error))
            return
        self._undo.pop()
        self._name = name
        self._show_change(patterns, None, tr("Undone."))

    def ask_name(
        self,
        title: str,
        go: str,
        name: str,
        description: str,
        taken: Iterable[str],
        checks: Sequence[tuple[str, bool]] = (),
    ) -> tuple[str, str, list[bool]] | None:
        """The name and the description typed, and the checks; None when
        cancelled. Replaced in tests."""
        dialog = PatternNameDialog(title, go, name, description, taken, checks, self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return None
        return *dialog.names.values(), [box.isChecked() for box in dialog.checks]

    def confirm(self, question: str) -> bool:
        """Asks ``question``; replaced in tests."""
        answer = QMessageBox.question(self, tr("Hatch Patterns"), question)
        return answer == QMessageBox.StandardButton.Yes

    def duplicate(self) -> None:
        """A copy of the pattern chosen for the user, turned and as large as
        it is seen when they say so."""
        pattern = self.gallery.pattern()
        if pattern is None:
            return
        degrees, scale, taken = self.degrees(), self.factor(), self._taken()
        checks = []
        if degrees != 0:
            checks.append((tr("Keep it turned {angle}°", angle=format_number(degrees)), True))
        if scale != 1:
            checks.append((tr("Keep it at scale {scale}", scale=format_number(scale)), False))
        answer = self.ask_name(
            tr("Duplicate pattern: {name}", name=pattern.name),
            tr("Duplicate"),
            free_name(pattern.name.upper(), taken),
            self.says(pattern),
            taken,
            checks,
        )
        if answer is None:
            return
        name, description, on = answer
        marks = iter(on)
        turned = degrees != 0 and next(marks)
        sized = scale != 1 and next(marks)
        copy = copied(
            pattern,
            name,
            description,
            angle=math.radians(degrees) if turned else 0.0,
            scale=scale if sized else 1.0,
        )
        if self._change([*self.mine, copy], name, tr("You have a copy: {name}.", name=name)):
            # It is already turned: once more would be twice.
            if turned:
                self.turn(0.0)
            if sized:
                set_number(self.scale, 1.0)

    def _opened(self) -> None:
        """A double click: one of the user's is changed, another copied."""
        pattern = self.gallery.pattern()
        if pattern is not None and self.is_mine(pattern):
            self.modify()
        else:
            self.duplicate()

    def _created(self, pattern: HatchPattern) -> None:
        note = tr("Pattern made: {name}.", name=pattern.name)
        if self._change([*self.mine, pattern], pattern.name, note):
            self._straighten()

    def _straighten(self) -> None:
        """At its own angle and scale, as it was written."""
        self.turn(0.0)
        set_number(self.scale, 1.0)

    def make_by_lines(self) -> None:
        """A new pattern, written by lines."""
        taken = self._taken()
        dialog = PatternLinesDialog(None, free_name("MY-PATTERN", taken), taken, self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self._created(dialog.pattern())

    def modify(self) -> None:
        """Changes the lines of one of the user's."""
        pattern = self.gallery.pattern()
        if pattern is None or not self.is_mine(pattern):
            return
        taken = self._taken() - {pattern.name.upper()}
        dialog = PatternLinesDialog(pattern, pattern.name, taken, self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        changed = dialog.pattern()
        kept = [changed if p is pattern else p for p in self.mine]
        if self._change(kept, changed.name, tr("{name} saved.", name=changed.name)):
            self._straighten()

    def make_from_drawing(self, draft: PatternDraft | None = None) -> None:
        """A new pattern from objects of the drawing, going on with
        ``draft``; the manager closes when one of them is to be picked."""
        if self._document is None:
            return
        taken = self._taken()
        if draft is None:
            draft = PatternDraft(free_name("MY-PATTERN", taken), tr("My pattern"))
        dialog = PatternDrawingDialog(self._document, draft, taken, self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self._created(dialog.pattern())
            return
        self.picking = dialog.picking()
        if self.picking is not None:
            self.accept()

    def showEvent(self, event: QShowEvent) -> None:  # noqa: N802 (Qt's name)
        """Goes on with the pattern that was being made, once it is seen."""
        super().showEvent(event)
        draft, self._draft = self._draft, None
        if draft is not None:
            QTimer.singleShot(0, self, lambda: self.make_from_drawing(draft))

    def rename(self) -> None:
        """Another name, or another description, for one of the user's."""
        pattern = self.gallery.pattern()
        if pattern is None or not self.is_mine(pattern):
            return
        answer = self.ask_name(
            tr("Rename pattern: {name}", name=pattern.name),
            tr("OK"),
            pattern.name,
            pattern.description,
            self._taken() - {pattern.name.upper()},
        )
        if answer is None or answer[:2] == (pattern.name, pattern.description):
            return
        name, description, _checks = answer
        renamed = copied(pattern, name, description)
        self._change(
            [renamed if p is pattern else p for p in self.mine],
            name,
            tr("It is now called {name}.", name=name),
        )

    def delete(self) -> None:
        """Takes one of the user's away, after asking."""
        pattern = self.gallery.pattern()
        if pattern is None or not self.is_mine(pattern):
            return
        question = tr(
            "Delete {name}? The hatches that have it stay as they are: each keeps its lines.",
            name=pattern.name,
        )
        if self.confirm(question):
            self._change(
                [p for p in self.mine if p is not pattern],
                None,
                tr("{name} deleted.", name=pattern.name),
            )

    # Files.

    def ask_import_path(self) -> Path | None:
        """The file to import, asked; None when cancelled."""
        chosen, _filter = QFileDialog.getOpenFileName(
            self,
            tr("Import patterns"),
            "",
            tr("Hatch patterns (*.pat);;All files (*)"),
        )
        return Path(chosen) if chosen else None

    def ask_export_path(self) -> Path | None:
        """Where to export to, asked; None when cancelled."""
        chosen, _filter = QFileDialog.getSaveFileName(
            self, tr("Export patterns"), "patterns.pat", tr("Hatch patterns (*.pat)")
        )
        if chosen and not Path(chosen).suffix:
            chosen += ".pat"
        return Path(chosen) if chosen else None

    def import_patterns(self) -> None:
        """Patterns of a `.pat` file, those marked, for the user."""
        path = self.ask_import_path()
        if path is None:
            return
        try:
            text = file_text(path)
        except OSError as error:
            self._warn(
                tr("{file} could not be imported: {reason}", file=path.name, reason=str(error))
            )
            return
        patterns, problems = parse_patterns(text)
        if not patterns and not problems:
            self._warn(tr("{file} has no hatch patterns.", file=path.name))
            return
        dialog = ImportPatternsDialog(
            path.name, patterns, problems, self._taken(), says_inches(text), self
        )
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        new = dialog.chosen()
        self._change(
            [*self.mine, *new],
            new[0].name,
            tr("Patterns imported from {file}: {count}.", file=path.name, count=len(new)),
        )

    def export_patterns(self) -> None:
        """The user's patterns that are marked, or the one chosen, to a
        `.pat` file."""
        offered = list(self.mine)
        pattern = self.gallery.pattern()
        if pattern is not None and not self.is_mine(pattern):
            offered.insert(0, pattern)
            marked = {pattern.name}
        else:
            marked = {p.name for p in offered}
        dialog = ExportPatternsDialog(offered, marked, self)
        if not offered or dialog.exec() != QDialog.DialogCode.Accepted:
            return
        path = self.ask_export_path()
        if path is None:
            return
        try:
            path.write_text(dialog.contents(), encoding="utf-8", newline="\r\n")
        except OSError as error:
            self._warn(tr("The patterns could not be exported: {reason}", reason=str(error)))
            return
        self.note.setText(
            tr("Patterns exported to {file}: {count}.", file=path.name, count=len(dialog.marked()))
        )


def _alike(pattern: HatchPattern, typed: str) -> str:
    """The name in AutoCAD of one like ``pattern`` that begins as ``typed``,
    as its badge says it."""
    if not pattern.group:
        return ""
    names = LOOKS_LIKE.get(pattern.name, ())
    return next((f"≈ {name}" for name in names if fold_name(name).startswith(fold_name(typed))), "")
