"""Lists in the text of a table's cell while it is written (ADR 0069 D5):
bullets, numbers and levels, with the keys of a word processor.

The core knows what a list is (:class:`~arqstudiocad.core.CadTextList`): a
tab for each level, the mark, and a tab. :class:`ListWriter` gives it the
paragraphs the cursor is in and puts back the text it makes, the cursor on
the letter where it was.
"""

from collections.abc import Callable, Sequence

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeyEvent, QTextCursor
from PySide6.QtWidgets import QPlainTextEdit

from arqstudiocad.core import CadTextList

#: The bullets offered, by their tool.
BULLETS = {
    "bullet_dot": "•",
    "bullet_circle": "◦",
    "bullet_square": "▪",
    "bullet_dash": "–",  # noqa: RUF001 (a dash)
    "bullet_check": "✓",
}
#: The first number of each way of counting offered, by its tool.
NUMBERS = {
    "number_figures": "1.",
    "number_paren": "1)",
    "number_capitals": "A.",
    "number_letters": "a)",
    "number_capital_roman": "I.",
    "number_roman": "i.",
}
#: What begins a list when a space is typed after it, and its mark.
_BEGINS = {
    "-": "–",  # noqa: RUF001 (a dash)
    "*": "•",
    "1.": "1.",
    "1)": "1)",
    "a)": "a)",
    "A)": "A)",
}

#: A change to some of the paragraphs of a text.
type ListChange = Callable[[CadTextList, Sequence[int]], CadTextList]
#: A paragraph, and a letter of what it says, after its mark.
type _Spot = tuple[int, int]
type _Item = tuple[int, str, str]

_SIDES = {Qt.Key.Key_Left: False, Qt.Key.Key_Right: True}


def is_numbered(mark: str) -> bool:
    """Whether a paragraph's mark is a number."""
    return bool(mark) and mark not in BULLETS.values()


def first_mark(text: str) -> str:
    """The mark of the first item of ``text``'s lists; empty without one."""
    if "\t" not in text or text.startswith("="):
        return ""
    return next((mark for _level, mark, _body in CadTextList(text).items if mark), "")


def filled(texts: CadTextList) -> list[int]:
    """The paragraphs a list takes: all but the empty ones, or the first."""
    said = [at for at, (_level, mark, body) in enumerate(texts.items) if mark or body]
    return said or [0]


def says_nothing(text: str) -> bool:
    """Whether ``text`` is only the marks of a list."""
    return not any(body for _level, _mark, body in CadTextList(text).items)


def _lead(item: _Item) -> str:
    """What goes before what a paragraph says."""
    level, mark, _body = item
    return "\t" * level + (f"{mark}\t" if mark else "")


def _text(items: Sequence[_Item]) -> CadTextList:
    return CadTextList("\n".join(_lead(item) + item[2] for item in items))


class ListWriter:
    """The lists of ``editor``'s text: :meth:`change` them where the cursor
    is, :meth:`key` for the keys that do, and :meth:`typed` after each
    change, to count again."""

    def __init__(self, editor: QPlainTextEdit) -> None:
        self._editor = editor
        self._busy = False
        # The first number, which stays when its item is taken out.
        self._start: int | None = None

    def fresh(self) -> None:
        """Another text goes in."""
        self._start = None

    def _texts(self) -> CadTextList | None:
        """The text, if it can have lists: a formula has none."""
        text = self._editor.toPlainText()
        if self._editor.isReadOnly() or text.startswith("="):
            return None
        return CadTextList(text)

    def _spots(self, items: Sequence[_Item]) -> tuple[_Spot, _Spot]:
        """Where the selection begins and ends, or the cursor is, twice."""
        cursor = self._editor.textCursor()

        def spot(position: int) -> _Spot:
            block = self._editor.document().findBlock(position)
            at = block.blockNumber()
            return at, max(0, position - block.position() - len(_lead(items[at])))

        return spot(cursor.selectionStart()), spot(cursor.selectionEnd())

    def _put(
        self, texts: CadTextList, first: _Spot, last: _Spot | None = None, joined: bool = False
    ) -> None:
        """Writes ``texts``, one step of the editor's undo, or part of the
        last one, and selects from ``first`` to ``last``."""
        document, items = self._editor.document(), texts.items
        cursor = QTextCursor(document)
        self._busy = True
        if joined:
            cursor.joinPreviousEditBlock()
        else:
            cursor.beginEditBlock()
        cursor.select(QTextCursor.SelectionType.Document)
        cursor.insertText(texts.text)
        cursor.endEditBlock()
        self._busy = False
        self._start = texts.start

        def place(spot: _Spot) -> int:
            at, letter = spot
            block = document.findBlockByNumber(at)
            return block.position() + min(len(_lead(items[at])) + letter, block.length() - 1)

        cursor.setPosition(place(first))
        cursor.setPosition(place(last or first), QTextCursor.MoveMode.KeepAnchor)
        self._editor.setTextCursor(cursor)

    def change(self, change: ListChange) -> None:
        """Changes the paragraphs the cursor is in, or those selected but the
        empty ones."""
        texts = self._texts()
        if texts is None:
            return
        first, last = self._spots(texts.items)
        at = [*range(first[0], last[0] + 1)]
        if len(at) > 1:
            at = [each for each in at if texts.items[each][2]] or at
        new = change(texts, at)
        if new != texts:
            self._put(new, first, last)

    def typed(self) -> None:
        """The text changed: its numbers follow one another again."""
        if self._busy:
            return
        texts = self._texts()
        if texts is None or "\t" not in texts.text:
            self._start = None
            return
        new = texts.numbered(self._start)
        if new == texts:
            self._start = texts.start
        else:
            self._put(new, *self._spots(texts.items), joined=True)

    def key(self, event: QKeyEvent) -> bool:
        """The keys of a list; whether it was one of them."""
        texts = self._texts()
        if texts is None:
            return False
        items, (first, last) = texts.items, self._spots(texts.items)
        key, held = event.key(), event.modifiers()
        alt, shift = Qt.KeyboardModifier.AltModifier, Qt.KeyboardModifier.ShiftModifier
        cursor = self._editor.textCursor()
        alone = not cursor.hasSelection()
        at = [*range(first[0], last[0] + 1)]
        item = items[first[0]]
        listed = bool(_lead(item))
        begins = alone and not first[1]

        if held & alt and held & shift and key in _SIDES:
            self.change(lambda texts, at: texts.moved(at, _SIDES[Qt.Key(key)]))
            return True
        if key in (Qt.Key.Key_Tab, Qt.Key.Key_Backtab) and not held & ~shift:
            takes = begins and item[1] if alone else len(at) > 1 and any(items[p][1] for p in at)
            if not takes:
                return False
            deeper = key == Qt.Key.Key_Tab and not held & shift
            self.change(lambda texts, at: texts.moved(at, deeper))
            return True
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and held & (alt | shift) and listed:
            if alone and item[1] and not item[2]:
                self._out(texts, first[0])
                return True
            level, mark, body = item
            before, after = _cut(body, first[1])[0], _cut(items[last[0]][2], last[1])[1]
            split = [(level, mark, before), (level, mark, after.removeprefix(" "))]
            both = [*items[: first[0]], *split, *items[last[0] + 1 :]]
            self._put(_text(both).numbered(texts.start), (first[0] + 1, 0))
            return True
        if key == Qt.Key.Key_Backspace and begins and listed and not held:
            if item[1]:
                self._put(texts.marked(at, None), first)
            else:
                self._put(texts.moved(at, False), first)
            return True
        if key == Qt.Key.Key_Delete and alone and not held and first[0] + 1 < len(items):
            following = items[first[0] + 1]
            if not cursor.atBlockEnd() or not _lead(following):
                return False
            joined = (item[0], item[1], item[2] + following[2])
            both = [*items[: first[0]], joined, *items[first[0] + 2 :]]
            self._put(_text(both).numbered(texts.start), first)
            return True
        if alone and event.text().isprintable() and event.text():
            return self._type(event.text(), texts, first)
        return False

    def _out(self, texts: CadTextList, at: int) -> None:
        """An item with nothing goes a level back, or out of its list."""
        level = texts.items[at][0]
        new = texts.moved([at], False) if level else texts.marked([at], None)
        self._put(new.numbered(texts.start), (at, 0))

    def _type(self, letter: str, texts: CadTextList, spot: _Spot) -> bool:
        """A letter typed: a space can begin a list, and none breaks the mark
        of an item. Whether that was all."""
        cursor = self._editor.textCursor()
        level, mark, body = item = texts.items[spot[0]]
        before = cursor.block().text()[level : cursor.positionInBlock()]
        if letter == " " and not mark and before in _BEGINS:
            items = [*texts.items]
            items[spot[0]] = (level, _BEGINS[before], body[len(before) :])
            self._put(_text(items).numbered(texts.start), (spot[0], 0))
            return True
        if mark and cursor.positionInBlock() < len(_lead(item)):
            cursor.setPosition(cursor.block().position() + len(_lead(item)))
            self._editor.setTextCursor(cursor)
        return False


def _cut(text: str, at: int) -> tuple[str, str]:
    """``text`` cut at ``at``, counted as Qt does."""
    units = text.encode("utf-16-le")
    return units[: 2 * at].decode("utf-16-le"), units[2 * at :].decode("utf-16-le")
