"""The hatch manager (HATCHPATTERNS, ADR 0070 D2): the colors, the gradients
and the patterns a hatch can have, a page for each, with the user's own. It
opens at the kind of the hatch being made, and closes with what is chosen to
fill with, if anything."""

from collections.abc import Callable, Sequence

from PySide6.QtWidgets import QDialog, QHBoxLayout, QStackedWidget, QTabBar, QVBoxLayout, QWidget

from arqstudiocad.core import CadDocument
from arqstudiocad.fill_library import FillLibrary
from arqstudiocad.hatch_patterns import HatchPattern
from arqstudiocad.hatch_settings import Filling, GradientFill, HatchSettings, SolidFill
from arqstudiocad.i18n import tr
from arqstudiocad.pattern_drafts import PatternDraft
from arqstudiocad.ui.dialog_look import dialog_sheet
from arqstudiocad.ui.hatch_fills_page import GradientsPage, SolidsPage
from arqstudiocad.ui.hatch_patterns_page import Keep, PatternsPage

SOLIDS, GRADIENTS, PATTERNS = range(3)
_PAGES = {"solid": SOLIDS, "gradient": GRADIENTS}


class HatchManager(QDialog):
    """``bundled``, ``mine`` and ``drawn`` are the patterns, as
    :class:`PatternsPage` takes them, and ``own`` the user's colors and
    gradients; what is the user's goes to ``keep`` or ``keep_own`` after each
    change. ``settings`` are those of the hatch being made, None without
    one."""

    def __init__(
        self,
        bundled: Sequence[HatchPattern],
        mine: Sequence[HatchPattern],
        drawn: Sequence[tuple[HatchPattern, int]],
        keep: Keep,
        own: FillLibrary,
        keep_own: Callable[[list[SolidFill], list[GradientFill]], None],
        document: CadDocument | None = None,
        settings: HatchSettings | None = None,
        draft: PatternDraft | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("hatch_manager")
        self.setWindowTitle(tr("Hatch Manager"))
        self.setStyleSheet(dialog_sheet(self.palette(), self.fontMetrics().height()))
        making = settings is not None
        now = settings or HatchSettings()

        def keep_solids(solids: list[SolidFill]) -> None:
            keep_own(solids, self.gradients.mine)

        def keep_gradients(gradients: list[GradientFill]) -> None:
            keep_own(self.solids.mine, gradients)

        self.solids = SolidsPage(now, own.solids, keep_solids, document, making)
        self.gradients = GradientsPage(now, own.gradients, keep_gradients, document, making)
        chosen = now.pattern.name if now.pattern is not None else None
        self.patterns = PatternsPage(
            bundled, mine, drawn, keep, None, document, draft, chosen, making
        )
        self.tabs = QTabBar(self)
        self.tabs.setDrawBase(False)
        self.tabs.setAccessibleName(tr("What to fill with"))
        self.pages = QStackedWidget(self)
        for page in (self.solids, self.gradients, self.patterns):
            self.tabs.addTab("")
            self.pages.addWidget(page)
            page.done.connect(self.accept)
            page.changed.connect(self._count)
        self._count()
        self.tabs.currentChanged.connect(self._turn_to)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 8, 0, 0)
        layout.setSpacing(0)
        row = QHBoxLayout()
        row.setContentsMargins(14, 0, 14, 0)
        row.addWidget(self.tabs)
        layout.addLayout(row)
        layout.addWidget(self.pages, 1)
        self.resize(1210, 770)  # five pictures in a row
        at = PATTERNS if settings is None or draft is not None else _PAGES.get(now.kind, PATTERNS)
        self.tabs.setCurrentIndex(at)
        self._turn_to(at)

    def _count(self) -> None:
        """The pages' names, each with how many it has."""
        for at, text in enumerate(
            (
                tr("Solids ({count})", count=len(self.solids.fills)),
                tr("Gradients ({count})", count=len(self.gradients.fills)),
                tr("Patterns ({count})", count=self.patterns.total()),
            )
        ):
            self.tabs.setTabText(at, text)

    def _turn_to(self, at: int) -> None:
        self.pages.setCurrentIndex(at)
        (self.solids, self.gradients, self.patterns)[at].setFocus()

    @property
    def picking(self) -> PatternDraft | None:
        """What the pattern being made from the drawing has, when it closed
        for something to be picked there."""
        return self.patterns.picking

    @property
    def filling(self) -> Filling | None:
        """What to hatch with, when it closed for that."""
        return self.solids.filling or self.gradients.filling or self.patterns.filling
