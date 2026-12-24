"""The hatch manager's pages of the colors and of the gradients (ADR 0070
D2), as the mockup the maintainer approved on 2026-12-24: the bundled ones
and the user's, with pictures; the one chosen, large, changed at once; and
kept under a name, for every drawing.

A page has the settings a hatch would be made with (:attr:`FillPage.settings`)
and changes those alone: the hatch being made is not touched until its button
says so. Each change of the user's goes to their file at once, and Undo takes
it back."""

import math
from abc import abstractmethod
from collections.abc import Callable, Sequence
from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import (
    QFocusEvent,
    QIcon,
    QKeySequence,
    QPainter,
    QPaintEvent,
    QPalette,
    QPixmap,
    QShortcut,
)
from PySide6.QtWidgets import (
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

from arqstudiocad import fill_library
from arqstudiocad.core import CadColor, CadDocument
from arqstudiocad.fill_library import FillLibrary, clean_name, free_name, same_name
from arqstudiocad.hatch_settings import GRADIENTS, Filling, GradientFill, HatchSettings, SolidFill
from arqstudiocad.i18n import tr
from arqstudiocad.ui.color_picker import ColorPickerDialog, remember_color
from arqstudiocad.ui.dialog_look import Check, Choice, Fieldset, NumberField, accent
from arqstudiocad.ui.hatch_fills import (
    Fill,
    card,
    color_says,
    fill_with,
    filled,
    gradient_fills,
    gradient_of,
    gradient_picture,
    plain_color,
    seen_color,
    solid_fills,
)
from arqstudiocad.ui.hatch_manager_parts import ButtonRow, GroupList, NoteRow, use_text
from arqstudiocad.ui.list_settings import matches
from arqstudiocad.ui.number_format import format_number
from arqstudiocad.ui.pattern_names import error_label
from arqstudiocad.ui.pattern_picture import AngleField, PatternGallery, around, number_in
from arqstudiocad.ui.pattern_texts import ALL, BUNDLED, MINE, gradient_names, search_texts

type Own = SolidFill | GradientFill
#: Keeps the user's; OSError when it cannot.
type Keep[F: Own] = Callable[[list[F]], None]

#: The picture of the one chosen, and the width of its column.
PICTURE = QSize(338, 220)


def pick_color(parent: QWidget, now: CadColor, document: CadDocument | None) -> CadColor | None:
    """The color chosen in the window that takes any; None if none was."""
    picker = ColorPickerDialog(now, allow_special=False, document=document, parent=parent.window())
    if picker.exec() != ColorPickerDialog.DialogCode.Accepted:
        return None
    remember_color(picker.selected_color())
    return picker.selected_color()


class ColorButton(QPushButton):
    """A color with its name; a click asks for another."""

    picked = Signal(object)

    def __init__(self, name: str, document: CadDocument | None, parent: QWidget) -> None:
        super().__init__(parent)
        self._document = document
        self._color = CadColor.from_index(7)
        self.setAutoDefault(False)
        self.setAccessibleName(name)
        self.setIconSize(QSize(34, 16))
        self.setStyleSheet("QPushButton { text-align: left; padding: 4px 8px; }")
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.clicked.connect(self._ask)

    def show_color(self, color: CadColor, says: str) -> None:
        """Shows ``color``, one of its own, called ``says``."""
        self._color = color
        sample = QPixmap(self.iconSize())
        sample.fill(seen_color(color, HatchSettings(), None))
        painter = QPainter(sample)
        painter.setPen(self.palette().color(QPalette.ColorRole.Mid))
        painter.drawRect(sample.rect().adjusted(0, 0, -1, -1))
        painter.end()
        self.setIcon(QIcon(sample))
        self.setText(says)

    def _ask(self) -> None:
        color = pick_color(self, self._color, self._document)
        if color is not None:
            self.picked.emit(color)


class _Picture(QWidget):
    """The color or the gradient chosen, large."""

    def __init__(self, page: "FillPage[SolidFill] | FillPage[GradientFill]") -> None:
        super().__init__(page)
        self._page = page
        self.setFixedSize(PICTURE)

    def paintEvent(self, _event: QPaintEvent) -> None:  # noqa: N802 (Qt API)
        painter = QPainter(self)
        settings, size = self._page.settings, self.size() * self.devicePixelRatioF()
        if settings.kind == "gradient":
            painter.drawImage(self.rect(), gradient_picture(gradient_of(settings), size))
        else:
            color = seen_color(settings.color, settings, self._page.document)
            painter.fillRect(self.rect(), color)
        painter.setPen(self.palette().color(QPalette.ColorRole.Mid))
        painter.drawRect(self.rect().adjusted(0, 0, -1, -1))
        painter.end()


class _Cards(PatternGallery):
    """The page's cards: a bundled gradient has the colors of the one
    chosen."""

    def __init__(self, page: "FillPage[SolidFill] | FillPage[GradientFill]") -> None:
        super().__init__(page)
        self._page = page

    def focusInEvent(self, event: QFocusEvent) -> None:  # noqa: N802 (Qt API)
        # Qt chooses the first when none is: here that would change the one
        # there is.
        self.blockSignals(True)
        super().focusInEvent(event)
        self.blockSignals(False)
        self.mark(self._page.now)

    def picture_key(self, thing: object) -> object:
        settings = self._page.settings
        return settings.colors, settings.centered

    def picture(self, thing: object, size: QSize, palette: QPalette, ratio: float) -> QPixmap:
        assert isinstance(thing, Fill)
        return card(thing, self._page.settings, self._page.document, size, palette, ratio)


class FillPage[F: Own](QWidget):
    """The colors or the gradients there are, ``mine`` with them; those go to
    ``keep`` after each change. ``settings`` is what a hatch would have, the
    page's to change."""

    #: The manager closes.
    done = Signal()
    #: The user's changed.
    changed = Signal()

    def __init__(
        self,
        settings: HatchSettings,
        mine: Sequence[F],
        keep: Keep[F],
        document: CadDocument | None = None,
        making: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.settings = settings
        self.document = document
        self.mine: list[F] = list(mine)
        self._keep = keep
        self._undo: list[list[F]] = []
        #: What to hatch with, when it is done for that.
        self.filling: Filling | None = None
        self.fills = self.offered()
        #: The one it is like; None when it is like none.
        self.now = filled(self.fills, self.settings)

        hint, name, nothing, every = search_texts()[self.settings.kind]
        self.groups = GroupList(
            ((ALL, every), (BUNDLED, tr("Bundled")), (MINE, tr("Mine"))),
            self,
        )
        self.groups.currentItemChanged.connect(lambda *_items: self.refresh())
        groups = QVBoxLayout()
        groups.addWidget(QLabel(tr("Groups:"), self))
        groups.addWidget(self.groups, 1)

        self.search = QLineEdit(self)
        self.search.setPlaceholderText(hint)
        self.search.setAccessibleName(name)
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(lambda _text: self.refresh())
        self.count = QLabel(self)
        top = QHBoxLayout()
        top.addWidget(self.search, 1)
        top.addWidget(self.count)
        self.gallery = _Cards(self)  # type: ignore[arg-type]
        self.gallery.setAccessibleName(every)
        self.gallery.currentItemChanged.connect(lambda *_items: self._picked())
        self.gallery.itemDoubleClicked.connect(lambda _item: self.hatch())
        self.nothing = QLabel(nothing, self)
        self.nothing.setWordWrap(True)
        self.nothing.setAlignment(Qt.AlignmentFlag.AlignTop)
        middle = QVBoxLayout()
        middle.addLayout(top)
        middle.addWidget(self.nothing, 1)
        middle.addWidget(self.gallery, 1)

        body = QHBoxLayout()
        body.setSpacing(14)
        body.addLayout(groups)
        body.addLayout(middle, 1)
        body.addLayout(self._chosen_column())
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.addLayout(body, 1)
        said = NoteRow(self.undo, self)
        self.note, self.undo_link = said.note, said.link
        layout.addLayout(said)
        buttons = ButtonRow(self)
        self.import_button = buttons.add(tr("Import..."), self.import_fills)
        self.export_button = buttons.add(tr("Export..."), self.export_fills)
        buttons.addStretch(1)
        self.hatch_button = buttons.add(use_text(making), self.hatch)
        self.hatch_button.setEnabled(document is not None)
        self.close_button = buttons.add(tr("Close"), self.done.emit)
        layout.addLayout(buttons)

        QShortcut(
            QKeySequence(Qt.Key.Key_Delete),
            self.gallery,
            self.delete,
            context=Qt.ShortcutContext.WidgetShortcut,
        )
        QShortcut(QKeySequence(QKeySequence.StandardKey.Undo), self, self.undo)
        QShortcut(QKeySequence(QKeySequence.StandardKey.Find), self, self.search.setFocus)
        self.setFocusProxy(self.gallery)
        self._name_it()
        self.refresh()

    # What each page is.

    @abstractmethod
    def offered(self) -> list[Fill]:
        """What there is, the user's after the bundled ones."""

    @abstractmethod
    def look_box(self) -> Fieldset:
        """The fields of the one chosen."""

    @abstractmethod
    def show_look(self) -> None:
        """Shows the one chosen in its fields."""

    @abstractmethod
    def named(self, name: str) -> F:
        """The one chosen, under ``name``."""

    @abstractmethod
    def renamed(self, fill: F, name: str) -> F:
        """``fill`` under another name."""

    def title_of(self) -> str:
        """The name of the one chosen."""
        return tr("Not saved") if self.now is None else self.now.says

    def note_of(self) -> str:
        """What the one chosen is."""
        if self.now is None:
            return tr("Change it as you like and save it under a name.")
        if self.now.group == MINE:
            return tr("Yours: it is in your files, for every drawing.")
        return tr("Bundled: change it as you like and save it under a name.")

    @abstractmethod
    def of(self, library: FillLibrary) -> list[F]:
        """Those of the page in ``library``."""

    @abstractmethod
    def write(self, path: Path) -> None:
        """Writes the user's to ``path``."""

    # What it is made of.

    def _chosen_column(self) -> QVBoxLayout:
        self.title = QLabel(self)
        font = self.title.font()
        font.setPointSizeF(font.pointSizeF() * 1.15)
        self.title.setFont(font)
        self.picture = _Picture(self)  # type: ignore[arg-type]
        self.about = QLabel(self)
        self.about.setWordWrap(True)
        self.about.setFixedWidth(PICTURE.width())
        own = Fieldset(tr("Mine"), self)
        self.name = QLineEdit(own)
        self.name.setMaxLength(fill_library.MAX_NAME)
        self.name.setAccessibleName(tr("Name"))
        self.name.textChanged.connect(lambda _text: self._name_changed())
        self.name.returnPressed.connect(self.keep)
        own.add(_labelled(tr("Name:"), self.name))
        self.error = error_label(own)
        own.add(self.error)
        buttons = ButtonRow(own)
        self.keep_button = buttons.add("", self.keep)
        self.delete_button = buttons.add(tr("Delete"), self.delete)
        buttons.addStretch(1)
        own.add(buttons)
        column = QVBoxLayout()
        column.setSpacing(10)
        column.addWidget(self.title)
        column.addWidget(self.picture)
        column.addWidget(self.about)
        column.addWidget(self.look_box())
        column.addWidget(own)
        column.addStretch(1)
        return column

    # What is shown.

    def refresh(self) -> None:
        """Shows what the group and the search say, and the one chosen."""
        typed = self.search.text().strip()
        found = [fill for fill in self.fills if matches(fill.says, typed)]
        self.groups.count(fill.group for fill in found)
        inside = self.groups.group()
        shown = [(fill, fill.says, "") for fill in found if inside in (ALL, fill.group)]
        self.gallery.show_things(shown, self.now)
        self.count.setText(tr("{shown} of {count}", shown=len(shown), count=len(self.fills)))
        self.nothing.setVisible(not shown)
        self.gallery.setVisible(bool(shown))
        self._show_now()

    def _show_now(self) -> None:
        """Shows the one chosen, by its card and beside them."""
        self.gallery.mark(self.now)
        self.title.setText(self.title_of())
        self.about.setText(self.note_of())
        self.picture.update()
        self.show_look()
        self._name_changed()

    def _picked(self) -> None:
        """Takes the card chosen."""
        fill = self.gallery.thing()
        if isinstance(fill, Fill):
            fill_with(self.settings, fill)
            self.now = fill
            self._name_it()
            self._show_now()

    def change(self, **values: object) -> None:
        """Changes the one chosen, by the settings' names; the name typed
        stays, to save it under."""
        for name, value in values.items():
            setattr(self.settings, name, value)
        self.now = filled(self.fills, self.settings)
        self._show_now()

    def _name_it(self) -> None:
        """Types the name of the one chosen when it is the user's."""
        own = self.now is not None and self.now.group == MINE
        self.name.setText(self.now.name if own and self.now is not None else "")

    def hatch(self) -> None:
        """Is done, to hatch with the one chosen."""
        if self.hatch_button.isEnabled():
            self.filling = self.chosen()
            self.done.emit()

    def chosen(self) -> Filling:
        """The one chosen, to hatch with."""
        return self.named("")

    # The user's.

    def _typed(self) -> F | None:
        """The one of the user's with the name typed."""
        name = clean_name(self.name.text())
        return next((each for each in self.mine if same_name(each.name, name)), None)

    def _name_changed(self) -> None:
        own = self._typed()
        self.error.hide()
        self.keep_button.setText(tr("Save as mine") if own is None else tr("Save the changes"))
        self.keep_button.setEnabled(own is None or own != self.named(own.name))
        self.delete_button.setEnabled(own is not None)
        self.export_button.setEnabled(bool(self.mine))

    def _refuse(self, why: str) -> None:
        self.error.setText(why)
        self.error.show()
        self.name.setFocus()

    def keep(self) -> None:
        """Keeps the one chosen under the name typed, in place of the user's
        that has it."""
        name = clean_name(self.name.text())
        if not name:
            self._refuse(tr("Type a name to save it."))
            return
        if any(same_name(each, name) for each in self.reserved()):
            self._refuse(tr("That name is a bundled one's."))
            return
        own, fill = self._typed(), self.named(name)
        if own is None:
            self._change([*self.mine, fill], tr("{name} saved with yours.", name=name), name)
        else:
            mine = [fill if each is own else each for each in self.mine]
            self._change(mine, tr("{name}: changes saved.", name=name), name)

    def reserved(self) -> list[str]:
        """The names that are not for the user's."""
        return [fill.says for fill in self.fills if fill.group == BUNDLED]

    def delete(self) -> None:
        """Takes away the user's whose name is typed: Undo brings it back."""
        own = self._typed()
        if own is not None:
            self._change(
                [each for each in self.mine if each is not own],
                tr("{name} deleted. What is hatched does not change.", name=own.name),
            )

    def _change(self, mine: list[F], note: str, name: str = "") -> None:
        """Makes ``mine`` the user's, and says so with a way back, ``name``
        the one chosen; nothing changes when they could not be kept."""
        if self._kept(mine):
            self._undo.append(self.mine)
            self._show_change(mine, note, name)

    def _kept(self, mine: list[F]) -> bool:
        try:
            self._keep(mine)
        except OSError as error:
            self._warn(tr("What is yours was not saved: {reason}", reason=error))
            return False
        return True

    def _show_change(self, mine: list[F], note: str, name: str = "") -> None:
        self.mine = mine
        self.fills = self.offered()
        saved = (each for each in self.fills if each.group == MINE and each.name == name)
        self.now = next(saved, None) or filled(self.fills, self.settings)
        if name:
            # Where it is seen, whatever was searched before.
            self.search.clear()
            if self.groups.group() == BUNDLED:
                self.groups.choose(MINE)
        self.note.setText(note)
        self.undo_link.setVisible(bool(self._undo))
        self._name_it()
        self.refresh()
        self.changed.emit()

    def undo(self) -> None:
        """Takes back the last change."""
        if self._undo and self._kept(self._undo[-1]):
            self._show_change(self._undo.pop(), tr("Undone."))

    def _warn(self, message: str) -> None:
        QMessageBox.warning(self, tr("Hatch Manager"), message)

    # Files.

    def ask_import_path(self) -> Path | None:
        """The file to import, asked; None when cancelled."""
        chosen, _filter = QFileDialog.getOpenFileName(
            self,
            tr("Import colors and gradients"),
            "",
            tr("Hatch colors and gradients (*.json);;All files (*)"),
        )
        return Path(chosen) if chosen else None

    def ask_export_path(self) -> Path | None:
        """Where to export to, asked; None when cancelled."""
        chosen, _filter = QFileDialog.getSaveFileName(
            self,
            tr("Export colors and gradients"),
            "hatches.json",
            tr("Hatch colors and gradients (*.json)"),
        )
        if chosen and not Path(chosen).suffix:
            chosen += ".json"
        return Path(chosen) if chosen else None

    def import_fills(self) -> None:
        """Those of a file, for the user: one with a name already there gets
        another, and the same one is not repeated."""
        path = self.ask_import_path()
        if path is None:
            return
        try:
            found = self.of(fill_library.read(path))
        except OSError as error:
            self._warn(
                tr("{file} could not be imported: {reason}", file=path.name, reason=str(error))
            )
            return
        except ValueError:
            found = []
        if not found:
            self._warn(tr("{file} has nothing for this page.", file=path.name))
            return
        mine = list(self.mine)
        for each in found:
            if each not in mine:
                taken = [*self.reserved(), *(own.name for own in mine)]
                mine.append(self.renamed(each, free_name(each.name, taken)))
        new = len(mine) - len(self.mine)
        if new == 0:
            self.note.setText(tr("You have all those of {file} already.", file=path.name))
            return
        self.search.clear()
        self._change(mine, tr("Imported from {file}: {count}.", file=path.name, count=new))

    def export_fills(self) -> None:
        """The user's, to a file."""
        path = self.ask_export_path()
        if path is None:
            return
        try:
            self.write(path)
        except OSError as error:
            self._warn(
                tr("{file} could not be exported: {reason}", file=path.name, reason=str(error))
            )
            return
        self.note.setText(tr("Exported to {file}: {count}.", file=path.name, count=len(self.mine)))


def _labelled(text: str, *widgets: QWidget) -> QHBoxLayout:
    """A row: ``text`` and ``widgets``."""
    row = QHBoxLayout()
    row.setSpacing(8)
    label = QLabel(text)
    label.setBuddy(widgets[0])
    label.setMinimumWidth(56)
    row.addWidget(label)
    for widget in widgets:
        row.addWidget(widget)
    return row


class SolidsPage(FillPage[SolidFill]):
    """The colors."""

    def __init__(
        self,
        settings: HatchSettings,
        mine: Sequence[SolidFill],
        keep: Keep[SolidFill],
        document: CadDocument | None = None,
        making: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(replace(settings, kind="solid"), mine, keep, document, making, parent)

    def offered(self) -> list[Fill]:
        return solid_fills((CadColor.from_index(n) for n in range(1, 10)), self.mine)

    def reserved(self) -> list[str]:
        special = (None, CadColor.by_layer(), CadColor.by_block())
        return [*super().reserved(), *(color_says(color) for color in special)]

    def look_box(self) -> Fieldset:
        box = Fieldset(tr("How it is"), self)
        self.color = ColorButton(tr("Color"), self.document, box)
        self.color.picked.connect(lambda color: self.change(color=color))
        self.code = QLineEdit(box)
        self.code.setAccessibleName(tr("The color's code"))
        self.code.setFixedWidth(98)
        self.code.textEdited.connect(self._code_typed)
        self.code.editingFinished.connect(self._code_done)
        box.add(_labelled(tr("Color:"), self.color))
        code = _labelled(tr("Code:"), self.code)
        code.addStretch(1)
        box.add(code)
        return box

    def _plain(self) -> CadColor:
        return plain_color(self.settings.color, self.settings, self.document)

    def show_look(self) -> None:
        color = self._plain()
        self.color.show_color(color, color_says(color) if self.now is None else self.now.says)
        if not (self.code.hasFocus() and self.code.isModified()):
            self.code.setText("#{:02x}{:02x}{:02x}".format(*color.display_rgb()))
        self.code.setStyleSheet("")

    def _code_typed(self, text: str) -> None:
        code = text.strip().removeprefix("#")
        try:
            rgb = bytes.fromhex(code)
        except ValueError:
            rgb = b""
        if len(rgb) == 3 and len(code) == 6:
            self.change(color=CadColor.from_rgb(*rgb))
        else:
            self.code.setStyleSheet(f"border-color: {accent(self.palette()).name()};")

    def _code_done(self) -> None:
        self.code.setModified(False)
        self.show_look()

    def _special(self) -> str:
        """The current color, ByLayer or ByBlock, which it has as the hatch
        begins; nothing with a color of its own."""
        color = self.settings.color
        return "current" if color is None else color.kind if color.kind.startswith("by") else ""

    def title_of(self) -> str:
        return color_says(self.settings.color) if self._special() else super().title_of()

    def note_of(self) -> str:
        notes = {
            "current": tr("The drawing's current color."),
            "bylayer": tr("The color of the hatch's layer."),
            "byblock": tr("The color of the block the hatch is in."),
        }
        return notes.get(self._special()) or super().note_of()

    def named(self, name: str) -> SolidFill:
        return SolidFill(name, self._plain())

    def chosen(self) -> SolidFill:
        # ByLayer stays ByLayer: only what is saved has a color of its own.
        color = self.settings.color
        if color is None and self.document is not None:
            color = self.document.current_color
        return self.named("") if color is None else SolidFill("", color)

    def renamed(self, fill: SolidFill, name: str) -> SolidFill:
        return replace(fill, name=name)

    def of(self, library: FillLibrary) -> list[SolidFill]:
        return library.solids

    def write(self, path: Path) -> None:
        fill_library.write(self.mine, (), path)


class GradientsPage(FillPage[GradientFill]):
    """The gradients."""

    def __init__(
        self,
        settings: HatchSettings,
        mine: Sequence[GradientFill],
        keep: Keep[GradientFill],
        document: CadDocument | None = None,
        making: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(replace(settings, kind="gradient"), mine, keep, document, making, parent)

    def offered(self) -> list[Fill]:
        return gradient_fills(self.mine)

    def look_box(self) -> Fieldset:
        box = Fieldset(tr("How it is"), self)
        self.figure = Choice("hatch.gradient")
        names = gradient_names()
        for name in GRADIENTS:
            self.figure.addItem(names[name], name)
        self.figure.setAccessibleName(tr("Figure"))
        self.figure.activated.connect(lambda _at: self.change(gradient=self.figure.currentData()))
        self.figure.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        box.add(_labelled(tr("Figure:"), self.figure))
        self.colors = (
            ColorButton(tr("First color"), self.document, box),
            ColorButton(tr("Second color"), self.document, box),
        )
        first, second = self.colors
        first.picked.connect(lambda color: self.change(colors=(color, self.settings.colors[1])))
        second.picked.connect(lambda color: self.change(colors=(self.settings.colors[0], color)))
        box.add(_labelled(tr("Color 1:"), first))
        box.add(_labelled(tr("Color 2:"), second))
        self.angle: NumberField = AngleField(box)
        self.angle.setAccessibleName(tr("Angle in degrees"))
        self.angle.setFixedSize(98, max(24, self.angle.fontMetrics().height() + 9))
        self.angle.lineEdit().textEdited.connect(lambda _text: self._angle_typed())
        self.angle.editingFinished.connect(self._angle_done)
        self.centered = Check(tr("Centered"), box)
        self.centered.clicked.connect(lambda on: self.change(centered=on))
        row = _labelled(tr("Angle:"), self.angle, QLabel("°", box), self.centered)
        row.addStretch(1)
        box.add(row)
        return box

    def _angle_typed(self) -> None:
        value = number_in(self.angle)
        if value is not None:
            self.change(angle=math.radians(around(value)))

    def _angle_done(self) -> None:
        self.angle.lineEdit().setModified(False)
        self.show_look()

    def show_look(self) -> None:
        settings = self.settings
        self.figure.setCurrentIndex(GRADIENTS.index(settings.gradient))
        for button, color in zip(self.colors, settings.colors, strict=True):
            button.show_color(color, color_says(color))
        field = self.angle.lineEdit()
        if not (field.hasFocus() and field.isModified()):  # it is being typed
            field.setText(format_number(around(math.degrees(settings.angle))))
        self.centered.setChecked(settings.centered)

    def named(self, name: str) -> GradientFill:
        return gradient_of(self.settings, name)

    def renamed(self, fill: GradientFill, name: str) -> GradientFill:
        return replace(fill, name=name)

    def of(self, library: FillLibrary) -> list[GradientFill]:
        return library.gradients

    def write(self, path: Path) -> None:
        fill_library.write((), self.mine, path)
