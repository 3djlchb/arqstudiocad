"""One's own templates of sheets (ADR 0074 D12): drawings in the user's
folder, a sheet in each, that other programs open too. Ours are the layouts of
a drawing shipped with the application (ADR 0072 D7).

A template being written is a drawing of its own, apart from the user's: its
paper, its viewports and what is drawn on it are changed there, and it is seen
and kept as any other drawing is."""

from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager, suppress
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from arqstudiocad.core import (
    CadApplication,
    CadBounds2,
    CadChangeSet,
    CadDocument,
    CadError,
    CadLayout,
)
from arqstudiocad.i18n import tr
from arqstudiocad.layout_making import GivenPaper
from arqstudiocad.layout_viewports import Box, printable
from arqstudiocad.page_setups import FORBIDDEN, SheetPage, find_setup, page_of, users
from arqstudiocad.plan_kinds import KindsFile, PlanKind, kind_of, name_with
from arqstudiocad.user_files import file_name_problem

#: The folder of the user's, in their settings folder.
FOLDER = "sheet_templates"
SUFFIX = ".dwg"
#: Between two viewports of a new template, in millimeters.
GAP: Final = 10.0
#: How many viewports a new template may have.
WINDOWS: Final = range(4)

type Change = Callable[[CadDocument], CadChangeSet]


@dataclass(frozen=True, slots=True)
class SheetTemplate:
    """A template: a layout of a drawing."""

    name: str
    path: Path
    #: The layout's name there; None for the only one of a file of the
    #: user's.
    layout: str | None = None

    @property
    def own(self) -> bool:
        """Whether it is the user's."""
        return self.layout is None

    def sheet(self, source: CadDocument) -> CadLayout:
        """Its sheet in ``source``, its drawing read."""
        return next(each for each in source.layouts if self.layout in (None, each.name))


class SheetTemplates:
    """The user's, by name whatever its capitals. Without a ``folder`` there
    are none."""

    def __init__(self, folder: Path | None = None) -> None:
        self.folder = folder

    def own(self) -> list[SheetTemplate]:
        """Those of the user's, by name."""
        if self.folder is None:
            return []
        try:
            files = [each for each in self.folder.iterdir() if each.suffix.casefold() == SUFFIX]
        except OSError:
            return []
        return [
            SheetTemplate(each.stem, each)
            for each in sorted(files, key=lambda file: file.stem.casefold())
        ]

    def find(self, name: str) -> SheetTemplate | None:
        """The user's called ``name``."""
        wanted = name.strip().casefold()
        return next((each for each in self.own() if each.name.casefold() == wanted), None)

    def name_problem(self, typed: str, now: str = "") -> str:
        """Why one, now called ``now``, cannot be called as is ``typed``;
        empty when it can."""
        name = typed.strip()
        problem = file_name_problem(name, SUFFIX)
        if problem:
            return problem
        # A page setup is called as it is.
        if any(each in FORBIDDEN for each in name):
            return tr("A name cannot have any of {characters}", characters=FORBIDDEN)
        if name.casefold() != now.casefold() and self.find(name) is not None:
            return tr("There is another by that name.")
        return ""

    def free_name(self, name: str) -> str:
        """``name``, with a number after it when there is one by it."""
        free, number = name, 1
        while self.find(free) is not None:
            number += 1
            free = f"{name} {number}"
        return free

    def save(self, sheet: CadDocument, name: str, now: str = "") -> SheetTemplate:
        """Keeps the drawing ``sheet`` as the template ``name``, in the place
        of ``now`` when there is one by it. Raises ``OSError`` and
        ``CadError``."""
        if self.folder is None:
            raise OSError("there is no folder for the templates")
        self.folder.mkdir(parents=True, exist_ok=True)
        there = self.find(now) if now else None
        path = self.folder / f"{name.strip()}{SUFFIX}"
        if there is None:
            sheet.save(path)
        else:
            sheet.save(there.path)
            if there.path != path:
                there.path.rename(path)
        return SheetTemplate(path.stem, path)

    def remove(self, name: str, bin_it: Callable[[Path], bool]) -> None:
        """Has ``bin_it`` take the user's ``name`` away, which says whether it
        did. Raises ``OSError`` when it did not."""
        found = self.find(name)
        if found is None:
            raise FileNotFoundError(f"{name} is none of the user's")
        if not bin_it(found.path):
            raise OSError(f"{found.path.name} could not be moved to the bin")


@dataclass(frozen=True, slots=True)
class TemplateTools:
    """What the windows need to read and make templates."""

    app: CadApplication
    library: SheetTemplates
    #: The drawing with ours.
    ours: Path

    @property
    def kinds(self) -> KindsFile:
        """The user's kinds of plan, beside their templates."""
        return KindsFile(self.library.folder)


@contextmanager
def opened(app: CadApplication, template: SheetTemplate) -> Iterator[tuple[CadDocument, CadLayout]]:
    """The drawing of ``template``, and its sheet there, while they are
    needed. Raises ``CadError`` when it cannot be read."""
    source = app.open_document(template.path)
    try:
        yield source, template.sheet(source)
    finally:
        app.close_document(source.id)


def templates_of(source: CadDocument) -> list[SheetTemplate]:
    """The layouts of ``source``, read from a file, as templates."""
    assert source.path is not None
    return [SheetTemplate(each.name, source.path, each.name) for each in source.layouts]


# A drawing with one sheet


def sheet_alone(
    app: CadApplication, source: CadDocument, layout: int, name: str
) -> tuple[CadDocument, dict[str, int]]:
    """A drawing with the layout of ``source`` alone, called ``name``, the
    model empty; and what could not be copied. Whoever asks for it closes
    it."""
    alone = app.create_document(name)
    try:
        alone.set_units(source.units)
        others = [each.id for each in alone.layouts]
        for each in others:
            alone.rename_layout(each, f"{name} -{each}")
        made, left_out, _ = alone.bring_layout(source, layout, name)
        for each in others:
            alone.delete_layout(each)
        alone.bring_to_front(made)
    except BaseException:
        app.close_document(alone.id)
        raise
    return alone, left_out


def blank_sheet(app: CadApplication, paper: GivenPaper, name: str) -> CadDocument:
    """A drawing with an empty sheet of ``paper`` alone."""
    alone = app.create_document(name)
    try:
        others = [each.id for each in alone.layouts]
        for each in others:
            alone.rename_layout(each, f"{name} -{each}")
        made, _ = alone.add_layout(name, *paper)
        for each in others:
            alone.delete_layout(each)
        alone.bring_to_front(made)
    except BaseException:
        app.close_document(alone.id)
        raise
    return alone


def windows_in(box: Box, count: int, gap: float = GAP) -> list[Box]:
    """The frames of ``count`` viewports that fill ``box``: one, two beside
    each other, or one beside two over each other."""
    (x0, y0), (x1, y1) = box
    middle, half = (x0 + x1) / 2, gap / 2
    height = (y0 + y1) / 2
    left: Box = ((x0, y0), (middle - half, y1))
    match count:
        case 0:
            return []
        case 1:
            return [box]
        case 2:
            return [left, ((middle + half, y0), (x1, y1))]
        case _:
            return [
                left,
                ((middle + half, height + half), (x1, y1)),
                ((middle + half, y0), (x1, height - half)),
            ]


class TemplateDraft:
    """A template being written: a drawing of its own with its sheet, made
    from the layout ``layout`` of ``source``, or from nothing on ``usual``.
    ``windows`` is how many viewports were asked for; None for those the
    sheet came with."""

    def __init__(
        self,
        app: CadApplication,
        name: str,
        usual: GivenPaper,
        source: CadDocument | None = None,
        layout: int = 0,
    ) -> None:
        self._app, self._usual = app, usual
        self.windows: int | None = None
        if source is None:
            self.document = blank_sheet(app, usual, name)
            self.set_windows(1)
        else:
            self.document, _ = sheet_alone(app, source, layout, name)

    @property
    def sheet(self) -> CadLayout:
        return self.document.layouts[0]

    @property
    def page(self) -> SheetPage:
        return page_of(self.sheet, self._usual)

    def set_page(self, page: SheetPage) -> None:
        """Gives the sheet ``page``; its viewports fill it when they were
        asked for, and else are moved and trimmed when another paper cuts
        them. Raises ``CadError``."""
        before = self.sheet.printable
        self.document.change_page([self.sheet.id], page.core())
        now = self.sheet.printable
        if self.windows is not None:
            self.set_windows(self.windows)
        elif before is not None and now is not None and _differ(before, now):
            self.document.fit_viewports(self.sheet.id, before)

    def set_windows(self, count: int) -> None:
        """Has ``count`` viewports instead of those there are."""
        self.windows = count
        there = [each.id for each in self.document.layout_viewports(self.sheet.id)]
        if there:
            self.document.delete_entities(there)
        box = printable(self.sheet)
        if box is not None and count:
            self.document.add_viewports(windows_in(box, count, GAP / self.sheet.unit))

    def call(self, name: str) -> None:
        """Calls its sheet ``name``."""
        if self.sheet.name != name:
            self.document.rename_layout(self.sheet.id, name)

    @property
    def kind(self) -> PlanKind | None:
        """The kind of plan its sheets are."""
        return kind_of(self.document, self.sheet.id)

    def set_kind(self, kind: PlanKind | None) -> None:
        self.document.set_sheet_kind(self.sheet.id, None if kind is None else kind.core())

    @property
    def drawn(self) -> bool:
        """Whether something is drawn on its sheet, beside its viewports."""
        views = len(self.document.layout_viewports(self.sheet.id))
        return len(self.document.get_entities()) > views

    def close(self) -> None:
        self._app.close_document(self.document.id)


def _differ(one: CadBounds2, other: CadBounds2) -> bool:
    pairs = zip((*one.min, *one.max), (*other.min, *other.max), strict=True)
    return any(abs(a - b) > 1e-6 for a, b in pairs)


def kinds_kept(tools: TemplateTools) -> dict[str, PlanKind]:
    """The kind of plan of each of the user's templates that has one and can
    be read, by the template's name."""
    kinds = {}
    for each in tools.library.own():
        with suppress(CadError), opened(tools.app, each) as (source, sheet):
            kind = kind_of(source, sheet.id)
            if kind is not None:
                kinds[each.name] = kind
    return kinds


def change_kinds(tools: TemplateTools, become: Mapping[str, PlanKind]) -> None:
    """Has the user's templates of a kind called as a key of ``become``, in
    lower case, be of what it says there. Raises ``OSError`` and
    ``CadError``."""
    for name, was in kinds_kept(tools).items():
        now, template = become.get(was.name.casefold()), tools.library.find(name)
        if now is not None and now != was and template is not None:
            with opened(tools.app, template) as (source, sheet):
                source.set_sheet_kind(sheet.id, now.core())
                tools.library.save(source, name, name)


# In a drawing


def of_its_kind(
    document: CadDocument, layout: int, kind: PlanKind | None, known: Sequence[PlanKind] = ()
) -> tuple[str, Change]:
    """What makes ``layout`` a plan of ``kind``, and how it is called then;
    ``known`` are the kinds there are."""
    name = name_with(document, layout, kind, known)

    def change(document: CadDocument) -> CadChangeSet:
        document.rename_layout(layout, name)
        return document.set_sheet_kind(layout, None if kind is None else kind.core())

    return name, change


def made_with(document: CadDocument, name: str) -> list[CadLayout]:
    """The layouts of ``document`` that were made with the template
    ``name``."""
    wanted = name.casefold()
    return [
        each
        for each in document.layouts
        if (document.sheet_template(each.id) or "").casefold() == wanted
    ]


def wearing(
    document: CadDocument,
    layouts: Sequence[int],
    template: SheetTemplate,
    page: SheetPage,
    usual: GivenPaper,
) -> tuple[str, list[Change]]:
    """What gives ``layouts`` the ``page`` of ``template``: a page setup
    by its name, that they use; and what it is called. One there already that
    says something else is changed when only ``layouts`` use it, and else is
    left."""
    changes: list[Change] = []
    name = template.name
    called, there = name, find_setup(document, name)
    if there is not None and page_of(there, usual) == page:
        called = there.name
    else:
        old = None
        if there is not None:
            if {each.id for each in users(document, there.name)} <= set(layouts):
                called = old = there.name
            else:
                called = document.free_setup_name(name)
        elif document.has_page_setup(name):
            called = document.free_setup_name(name)
        changes.append(lambda d: d.put_page_setup(called, page.core(), old))
    changes.append(lambda d: d.use_page_setup(layouts, called))
    # Ours do not change, so nobody asks which sheets have them.
    changes.append(lambda d: d.set_sheet_template(layouts, name if template.own else None))
    return called, changes


@dataclass(frozen=True, slots=True)
class SheetAsked:
    """What the page setups' window closed for: a new sheet made with a
    template."""

    template: SheetTemplate


__all__ = [
    "FOLDER",
    "WINDOWS",
    "Change",
    "SheetAsked",
    "SheetTemplate",
    "SheetTemplates",
    "TemplateDraft",
    "TemplateTools",
    "blank_sheet",
    "change_kinds",
    "kinds_kept",
    "made_with",
    "of_its_kind",
    "opened",
    "sheet_alone",
    "templates_of",
    "wearing",
    "windows_in",
]
