"""Editing the drawing's list of scales (SCALELISTEDIT, ADR 0073 D2), for
its dialog and for the command line: what is added, changed or taken away is
checked here, and written all at once by the core. A scale is so many units
of paper for so many of the drawing; one of the drawing being 1000 mm in
meters, 1:100 is kept as 1000 = 100."""

from collections.abc import Sequence
from dataclasses import dataclass, replace

from arqstudiocad.core import CadChangeSet, CadDocument
from arqstudiocad.i18n import tr
from arqstudiocad.layout_viewports import same_scale

#: The units measured in inches on the paper, as INSUNITS numbers them.
IMPERIAL_UNITS = (1, 2)


def short_number(value: float) -> str:
    """A length as read at a glance: 33.33, 1000, 0.0625."""
    shown = f"{round(value, 2) if value >= 1.0 else float(f'{value:.3g}'):.12f}"
    return shown.rstrip("0").rstrip(".")


def exact_number(value: float) -> str:
    """``value`` as it is kept in a scale, without exponents: 0.09375."""
    shown = f"{float(f'{value:.8g}'):.12f}"
    return shown.rstrip("0").rstrip(".")


@dataclass(frozen=True)
class ScaleRow:
    """A scale of the list, as it will be written."""

    #: The object it is in the drawing; None for one it does not have.
    id: int | None
    name: str
    paper: float
    drawing: float
    #: How many times smaller than life: 50 for 1:50.
    reduction: float
    annotations: int = 0
    viewports: int = 0

    @property
    def in_use(self) -> bool:
        return self.annotations + self.viewports > 0


class ScaleListError(ValueError):
    """Why a scale is not added, changed or taken away, as the user is told."""


class ScaleListEdit:
    """The list of ``document`` while it is edited: nothing is written until
    :meth:`write`. Its scales go from the largest to the smallest."""

    def __init__(self, document: CadDocument) -> None:
        listed = document.scale_list()
        self._document = document
        #: Units of paper one of the drawing is.
        self.measure = listed.measure
        #: Whether that is as long as the drawing's unit is.
        self.configured = listed.configured
        self.rows = [
            ScaleRow(s.id, s.name, s.paper, s.drawing, s.reduction, s.annotations, s.viewports)
            for s in listed.scales
        ]
        self._first = list(self.rows)

    @property
    def changed(self) -> bool:
        return self.rows != self._first

    def find(self, name: str) -> ScaleRow | None:
        """The scale called ``name``, whatever its capitals."""
        wanted = name.strip().casefold()
        return next((row for row in self.rows if row.name.casefold() == wanted), None)

    def reduction(self, paper: float, drawing: float) -> float:
        """How many times smaller than life two numbers make."""
        return drawing / paper * self.measure

    def add(self, name: str, paper: float, drawing: float) -> ScaleRow:
        """Adds a scale."""
        row = self._checked(ScaleRow(None, name, paper, drawing, 0.0), None)
        self._put([*self.rows, row])
        return row

    def change(self, old: ScaleRow, name: str, paper: float, drawing: float) -> ScaleRow:
        """Gives ``old`` another name and numbers; it stays the same one."""
        if old.in_use:
            raise ScaleListError(_used(old))
        row = self._checked(replace(old, name=name, paper=paper, drawing=drawing), old)
        self._put([row if each is old else each for each in self.rows])
        return row

    def remove(self, row: ScaleRow) -> None:
        if row.in_use:
            raise ScaleListError(_used(row))
        self.rows = [each for each in self.rows if each is not row]

    def reset(self) -> None:
        """Back to the usual scales of the drawing's unit, with those in use."""
        used = [row for row in self.rows if row.in_use]
        rows = list(used)
        for name, paper, drawing in self._document.usual_scale_rows():
            reduction = self.reduction(paper, drawing)
            if any(same_scale(row.reduction, reduction) for row in used) or any(
                row.name.casefold() == name.casefold() for row in used
            ):
                continue
            was = self.find(name)
            rows.append(ScaleRow(None if was is None else was.id, name, paper, drawing, reduction))
        self._put(rows)

    def write(self) -> CadChangeSet:
        """Leaves the drawing's list so: one undo step."""
        return self._document.set_scale_list(
            [(row.id, row.name, row.paper, row.drawing) for row in self.rows]
        )

    def _checked(self, row: ScaleRow, old: ScaleRow | None) -> ScaleRow:
        name = row.name.strip()
        if not name or not (0.0 < row.paper < 1e12 and 0.0 < row.drawing < 1e12):
            raise ScaleListError(
                tr("A scale needs its name, its units of paper and those of the drawing.")
            )
        reduction = self.reduction(row.paper, row.drawing)
        others = [each for each in self.rows if each is not old]
        if any(each.name.casefold() == name.casefold() for each in others):
            raise ScaleListError(tr("There is a scale {name} already.", name=name))
        twin = next((e for e in others if same_scale(e.reduction, reduction)), None)
        if twin is not None:
            raise ScaleListError(tr("It is there already, called {name}.", name=twin.name))
        return replace(row, name=name, reduction=reduction)

    def _put(self, rows: Sequence[ScaleRow]) -> None:
        self.rows = sorted(rows, key=lambda row: row.reduction)


def used_text(row: ScaleRow) -> str:
    """Who uses a scale: "3 annot., 2 viewports"; "nobody"."""
    said = []
    if row.annotations:
        said.append(tr("{count} annot.", count=str(row.annotations)))
    if row.viewports:
        said.append(
            tr("1 viewport")
            if row.viewports == 1
            else tr("{count} viewports", count=str(row.viewports))
        )
    return ", ".join(said) or tr("nobody")


def _used(row: ScaleRow) -> str:
    return tr(
        "{name} is in use, by {users}: it stays as it is.", name=row.name, users=used_text(row)
    )
