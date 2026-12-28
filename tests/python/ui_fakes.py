"""Interface services for tests: answers decided by the test, never a
dialog (a modal dialog in a test would wait forever)."""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Literal

from arqstudiocad.commands import (
    BlockClash,
    BlockDefinitionState,
    BlockDialogAction,
    BoundaryDialogAction,
    BoundaryState,
    ClashChoice,
    UnitsDialogAction,
    ViewControl,
)
from arqstudiocad.commands.hatch_editing import HatchShown
from arqstudiocad.core import (
    CadBlockData,
    CadBlockTable,
    CadChangeSet,
    CadDocument,
    CadLayout,
    CadObjectScales,
    CadUnits,
)
from arqstudiocad.currencies import CurrencyRegister
from arqstudiocad.hatch_patterns import HatchPattern
from arqstudiocad.hatch_settings import Filling
from arqstudiocad.layout_making import ChosenLayouts, Picture
from arqstudiocad.object_scales import ObjectScalesEdit
from arqstudiocad.page_setups import PageAsked, PageTools
from arqstudiocad.pattern_drafts import PatternDraft
from arqstudiocad.plot_asking import PlotAnswer, PlotDraft, PlotTools
from arqstudiocad.plot_table_tools import TableTools
from arqstudiocad.scale_lists import ScaleListEdit
from arqstudiocad.tables import TableDialogState

# Where a test puts its own answer for the settings windows: the main window
# reads these functions from their modules when the window is opened.
ASK_DRAFTING = "arqstudiocad.ui.drafting_settings_dialog.ask_drafting_settings"
ASK_INTERFACE = "arqstudiocad.ui.interface_settings_dialog.ask_interface_settings"


@dataclass
class Zooms:
    """A stand-in view that counts zooms."""

    in_plan: bool = True
    extents: int = 0
    factors: list[float] = field(default_factory=list)
    views: list[str] = field(default_factory=list)
    panning: list[bool] = field(default_factory=list)
    orbiting: list[bool] = field(default_factory=list)
    zooming: list[bool] = field(default_factory=list)
    visual_style: str = "2dwireframe"
    whole: bool = False

    def set_visual_style(self, style: str) -> None:
        self.visual_style = style

    def zoom_extents(self) -> bool:
        self.extents += 1
        return True

    def zoom(self, factor: float) -> None:
        self.factors.append(factor)

    def set_view(self, name: str) -> None:
        self.views.append(name)
        self.in_plan = name == "top"

    def set_panning(self, on: bool) -> None:
        self.panning.append(on)

    def set_orbiting(self, on: bool) -> None:
        self.orbiting.append(on)

    def set_zooming(self, on: bool) -> None:
        self.zooming.append(on)

    def frame(self) -> tuple[tuple[float, float, float], tuple[float, float], float, float]:
        return ((0.0, 0.0, 1.0), (5.0, 6.0), 40.0, 60.0)

    def show_frame(
        self, frame: tuple[tuple[float, float, float], tuple[float, float], float, float]
    ) -> None:
        self.views.append("frame")

    def seen_point(self, point: tuple[float, float]) -> tuple[float, float]:
        return point

    def picture(
        self, corner: tuple[float, float], opposite: tuple[float, float]
    ) -> tuple[int, int, bytes] | None:
        return None

    @property
    def maximized(self) -> bool:
        return self.whole

    def maximize(self) -> bool:
        self.whole = True
        return True

    def see_named(self, name: str) -> bool:
        self.views.append(f"named:{name}")
        return True


@dataclass
class QuietUi:
    """File dialogs return ``open_path``/``save_path`` (None: cancelled); the
    save-changes question answers ``save_changes``; ``view_for`` gives the
    real views (e.g. ``window.viewport_for``), else ``zooms`` stands in;
    ``panel_for`` shows the real panels (``window.show_panel``)."""

    open_path: Path | None = None
    #: The template the Blocks palette's file dialog returns (None: cancelled).
    template_path: Path | None = None
    save_path: Path | None = None
    #: Where the budget is exported (None: cancelled).
    export_path: Path | None = None
    mass_report_path: Path | None = None
    save_changes: Literal["yes", "no", "cancel"] = "no"
    overwrite_damaged: Literal["overwrite", "save_as", "cancel"] = "cancel"
    accept_losses: bool = False
    #: What the multiline text window returns (None: cancelled).
    text_answer: str | None = None
    match_settings_answer: frozenset[str] | None = None
    #: What a unit of the model is, for the scales (None: cancelled).
    scale_unit_answer: int | Literal["units"] | None = None
    layout_template: Path | None = None
    layouts_answer: Callable[[CadDocument, Mapping[int, Picture]], ChosenLayouts | None] = (
        lambda _source, _pictures: None
    )
    page_answer: Callable[[CadDocument, PageTools, PageAsked | None], PageAsked | None] = (
        lambda _document, _tools, _asked: None
    )
    page_for_new: bool = False
    tables_answer: Callable[[TableTools], str] = lambda _tools: ""
    #: What the list of scales is left as (None: cancelled).
    scale_list_answer: Callable[[CadDocument], ScaleListEdit | None] = lambda _document: None
    #: What the scales of the objects are left as (None: cancelled).
    object_scales_answer: Callable[[CadObjectScales], ObjectScalesEdit | None] = lambda _held: None
    #: The block INSERT's window chooses (None: cancelled).
    block_answer: str | None = None
    #: The clash dialog's choices (None: cancelled); the clashes it was shown.
    clash_answer: dict[str, ClashChoice] | None = None
    clashes: list[BlockClash] = field(default_factory=list)
    #: The Block Definition dialog's answers, in turn: why it closes and
    #: the fields it changes (None: cancelled); the states it showed.
    block_dialog: list[tuple[BlockDialogAction, dict[str, object]] | None] = field(
        default_factory=list
    )
    block_dialog_shown: list[BlockDefinitionState] = field(default_factory=list)
    #: Whether to redefine a block whose name is in use.
    redefine_answer: bool = True
    #: Whether to add to the drawing's lists the values they lack.
    add_to_lists: bool = False
    #: The Rename dialog's answers, in turn: the block and its new name
    #: (None: cancelled); the blocks it was opened on.
    rename_answers: list[tuple[str, str] | None] = field(default_factory=list)
    rename_chosen: list[str | None] = field(default_factory=list)
    #: The Purge dialog's answer (None: closed), whether it was shown, and
    #: the answer to the palette's "Purge block X?".
    purge_answer: tuple[list[str], bool] | None = None
    purge_shown: int = 0
    purge_confirm: bool = True
    #: The Drawing Units dialog's answers, in turn: why it closes and the
    #: units it then holds (None: cancelled); what each showed, and whether
    #: its Direction Control was open first.
    units_dialog: list[tuple[UnitsDialogAction, CadUnits] | None] = field(default_factory=list)
    #: The Boundary Creation dialog's answers, in turn: why it closed and
    #: the fields changed; None cancels.
    boundary_dialog: list[tuple[BoundaryDialogAction, dict[str, bool]] | None] = field(
        default_factory=list
    )
    boundary_shown: list[BoundaryState] = field(default_factory=list)
    #: The Insert Table dialog's answers, in turn: the fields changed; None
    #: cancels.
    table_dialog: list[dict[str, Any] | None] = field(default_factory=list)
    table_shown: list[TableDialogState] = field(default_factory=list)
    block_table_dialog: list[CadBlockTable | None] = field(default_factory=list)
    block_tables_shown: list[tuple[int, CadBlockTable]] = field(default_factory=list)
    #: For each choice of a row's block, those tried and whether the last stays.
    row_blocks: list[tuple[list[str], bool]] = field(default_factory=list)
    #: The block each cell drew when another was asked for it.
    cell_blocks: list[str | None] = field(default_factory=list)
    #: What each block tried was answered.
    row_answers: list[str] = field(default_factory=list)
    #: The table cells opened for writing: table, row and column.
    cells_written: list[tuple[int, int, int]] = field(default_factory=list)
    point_style_dialog: list[tuple[int, float] | None] = field(default_factory=list)
    point_style_shown: list[tuple[int, float]] = field(default_factory=list)
    units_shown: list[tuple[CadUnits, bool]] = field(default_factory=list)
    #: The Currencies dialog's answer (None: cancelled), and the registers
    #: it was shown.
    currencies_answer: CurrencyRegister | None = None
    currencies_shown: list[CurrencyRegister] = field(default_factory=list)
    #: The Block Data dialog's answer (None: cancelled), and the blocks it
    #: was opened on.
    block_data_answer: CadBlockData | None = None
    block_data_shown: list[str] = field(default_factory=list)
    #: The answer to the palette's "Clear the budget data of block X?".
    clear_data_confirm: bool = True
    #: The block the Edit Block Definition dialog was opened on.
    edit_chosen: str | None = None
    #: BLOCK's answer when the loaded template has the name: go on, or
    #: ask for another name.
    template_name_answer: bool = True
    zooms: Zooms = field(default_factory=Zooms)
    view_for: Callable[[CadDocument], ViewControl | None] | None = None
    panel_for: Callable[[str], bool] | None = None
    asked: list[str] = field(default_factory=list)
    recovered: list[tuple[str, list[str]]] = field(default_factory=list)
    panels_shown: list[str] = field(default_factory=list)
    #: How many times the Options dialog was opened.
    options_shown: int = 0
    drafting_settings_shown: int = 0
    #: The pages Interface Settings was opened at.
    interface_settings_shown: list[str] = field(default_factory=list)
    palettes_shown: int = 0
    palette_pages: list[str] = field(default_factory=list)

    def choose_open_path(self) -> Path | None:
        self.asked.append("open")
        return self.open_path

    def choose_template_path(self) -> Path | None:
        self.asked.append("template")
        return self.template_path

    def choose_save_path(self, suggested: str) -> Path | None:
        self.asked.append(f"save {suggested}")
        return self.save_path

    def choose_budget_export_path(self, suggested: str) -> Path | None:
        self.asked.append(f"export {suggested}")
        return self.export_path

    def choose_plot_style_files(self) -> list[Path]:
        return []

    def choose_table_export_path(self, suggested: str) -> Path | None:
        self.asked.append(f"export table {suggested}")
        return self.export_path

    def choose_mass_report_path(self, suggested: str) -> Path | None:
        self.asked.append(f"mass report {suggested}")
        return self.mass_report_path

    def ask_save_changes(self, name: str) -> Literal["yes", "no", "cancel"]:
        self.asked.append(f"changes {name}")
        return self.save_changes

    def report_recovered(self, name: str, problems: Sequence[str]) -> None:
        self.recovered.append((name, list(problems)))

    def ask_overwrite_damaged(self, name: str) -> Literal["overwrite", "save_as", "cancel"]:
        self.asked.append(f"overwrite damaged {name}")
        return self.overwrite_damaged

    def ask_accept_losses(self, name: str, losses: Sequence[str]) -> bool:
        self.asked.append(f"losses {name}: {len(losses)}")
        # Asking again and again for the same save is a bug: fail, do not hang.
        assert len([a for a in self.asked if a.startswith("losses ")]) <= 3, "asked in circles"
        return self.accept_losses

    def choose_block(self, names: Sequence[str], title: str) -> str | None:
        self.asked.append(f"{title}: {', '.join(names)}")
        return self.block_answer

    def define_block(
        self, document: CadDocument, state: BlockDefinitionState
    ) -> tuple[BlockDialogAction, BlockDefinitionState] | None:
        self.block_dialog_shown.append(state)
        answer = self.block_dialog.pop(0) if self.block_dialog else None
        if answer is None:
            return None
        action, changes = answer
        return action, replace(state, **changes)  # type: ignore[arg-type]

    def ask_redefine_block(self, name: str, references: int) -> bool:
        self.asked.append(f"redefine {name}: {references}")
        return self.redefine_answer

    def purge_blocks(self, document: CadDocument) -> tuple[list[str], bool] | None:
        self.purge_shown += 1
        return self.purge_answer

    def ask_purge_block(self, name: str) -> bool:
        self.asked.append(f"purge {name}")
        return self.purge_confirm

    def edit_units(
        self, units: CadUnits, direction: bool
    ) -> tuple[UnitsDialogAction, CadUnits] | None:
        self.units_shown.append((units, direction))
        return self.units_dialog.pop(0) if self.units_dialog else None

    def create_boundary(
        self, state: BoundaryState
    ) -> tuple[BoundaryDialogAction, BoundaryState] | None:
        self.boundary_shown.append(state)
        answer = self.boundary_dialog.pop(0) if self.boundary_dialog else None
        if answer is None:
            return None
        action, changes = answer
        return action, replace(state, **changes)

    def insert_table(
        self,
        document: CadDocument,
        state: TableDialogState,
        report: Callable[[CadChangeSet], object],
    ) -> TableDialogState | None:
        self.table_shown.append(state)
        answer = self.table_dialog.pop(0) if self.table_dialog else None
        return None if answer is None else replace(state, **answer)

    def configure_block_table(
        self, document: CadDocument, table: int, config: CadBlockTable
    ) -> CadBlockTable | None:
        self.block_tables_shown.append((table, config))
        return self.block_table_dialog.pop(0)

    def choose_row_block(
        self,
        document: CadDocument,
        was: str | None,
        taken: Sequence[str],
        pick: Callable[[str], str],
        cell: bool = False,
    ) -> bool:
        assert cell or was in taken
        self.cell_blocks.extend([was] if cell else [])
        tried, kept = self.row_blocks.pop(0)
        self.row_answers.extend(pick(name) for name in tried)
        return kept

    def write_table_cell(self, document: CadDocument, table: int, row: int, column: int) -> None:
        self.cells_written.append((table, row, column))

    def edit_point_style(self, mode: int, size: float) -> tuple[int, float] | None:
        self.point_style_shown.append((mode, size))
        return self.point_style_dialog.pop(0) if self.point_style_dialog else None

    def edit_currencies(self, document: CadDocument) -> CurrencyRegister | None:
        self.currencies_shown.append(
            CurrencyRegister(*document.currencies, *document.number_format)
        )
        return self.currencies_answer

    def edit_block_data(
        self, document: CadDocument, name: str, field: str = ""
    ) -> CadBlockData | None:
        self.block_data_shown.append(name)
        return self.block_data_answer

    def ask_add_to_lists(self, values: Sequence[tuple[str, str]]) -> bool:
        self.asked.append(f"add {' '.join(f'{text}>{name}' for text, name in values)}")
        return self.add_to_lists

    def ask_clear_block_data(self, name: str) -> bool:
        self.asked.append(f"clear data {name}")
        return self.clear_data_confirm

    def rename_block(self, document: CadDocument, chosen: str | None) -> tuple[str, str] | None:
        self.rename_chosen.append(chosen)
        return self.rename_answers.pop(0) if self.rename_answers else None

    def choose_block_to_edit(self, document: CadDocument, chosen: str | None) -> str | None:
        # The Edit Block Definition dialog: what it lists and selects first.
        self.asked.append(f"Edit block: {', '.join(document.block_names)}")
        self.edit_chosen = chosen
        return self.block_answer

    def report_block_name_taken(self, name: str) -> None:
        self.asked.append(f"name taken {name}")

    def ask_block_name_in_template(self, name: str, template: str) -> bool:
        self.asked.append(f"name in template {name} {template}")
        return self.template_name_answer

    def resolve_block_clashes(self, clashes: Sequence[BlockClash]) -> dict[str, ClashChoice] | None:
        self.asked.append(f"clashes {', '.join(c.name for c in clashes)}")
        self.clashes = list(clashes)
        return self.clash_answer

    def edit_text(self, title: str, text: str = "") -> str | None:
        self.asked.append(f"text {title}: {text}")
        return self.text_answer

    def choose_layout_template_path(self) -> Path | None:
        self.asked.append("layout template")
        return self.layout_template

    def choose_layouts(
        self, source: CadDocument, pictures: Mapping[int, Picture]
    ) -> ChosenLayouts | None:
        self.asked.append("layouts")
        return self.layouts_answer(source, pictures)

    def page_setups(
        self,
        document: CadDocument,
        sheet: CadLayout,
        tools: PageTools,
        asked: PageAsked | None,
    ) -> PageAsked | None:
        self.asked.append(f"page of {sheet.name}")
        return self.page_answer(document, tools, asked)

    def wants_page_setup(self) -> bool:
        return self.page_for_new

    def plot(
        self, document: CadDocument, sheet: CadLayout, draft: PlotDraft, tools: PlotTools
    ) -> PlotAnswer | None:
        self.asked.append(f"plot {sheet.name}")
        return None

    def manage_plot_styles(self, tools: TableTools) -> str:
        self.asked.append("plot styles")
        return self.tables_answer(tools)

    def open_file(self, path: Path) -> bool:
        self.asked.append(f"open {path.name}")
        return True

    def ask_scale_unit(self, document: CadDocument) -> int | Literal["units"] | None:
        self.asked.append("scale unit")
        return self.scale_unit_answer

    def edit_scale_list(self, document: CadDocument) -> ScaleListEdit | None:
        self.asked.append("scale list")
        return self.scale_list_answer(document)

    def edit_object_scales(
        self, document: CadDocument, held: CadObjectScales
    ) -> ObjectScalesEdit | None:
        self.asked.append("object scales")
        return self.object_scales_answer(held)

    def choose_match_settings(self, chosen: frozenset[str]) -> frozenset[str] | None:
        self.asked.append(f"match settings {' '.join(sorted(chosen))}")
        return self.match_settings_answer

    def view(self, document: CadDocument) -> ViewControl | None:
        return self.zooms if self.view_for is None else self.view_for(document)

    def show_panel(self, name: str) -> bool:
        self.panels_shown.append(name)
        return True if self.panel_for is None else self.panel_for(name)

    def show_linetype_manager(
        self, document: CadDocument, report: Callable[[CadChangeSet], object]
    ) -> bool:
        return True

    def show_table_styles(
        self, document: CadDocument, report: Callable[[CadChangeSet], object]
    ) -> bool:
        return True

    def show_text_styles(
        self, document: CadDocument, report: Callable[[CadChangeSet], object]
    ) -> bool:
        return True

    def show_dimension_styles(
        self, document: CadDocument, report: Callable[[CadChangeSet], object]
    ) -> bool:
        return True

    def show_hatching(self, making: HatchShown | None) -> bool:
        return False

    def own_hatch_patterns(self) -> list[HatchPattern]:
        return []

    def show_hatch_patterns(
        self, draft: PatternDraft | None = None
    ) -> PatternDraft | Filling | bool:
        return True

    def show_options(self) -> bool:
        self.options_shown += 1
        return True

    def show_drafting_settings(self) -> bool:
        self.drafting_settings_shown += 1
        return True

    def show_interface_settings(self, page: str = "") -> bool:
        self.interface_settings_shown.append(page)
        return True

    def show_palettes(self, page: str = "") -> bool:
        self.palettes_shown += 1
        self.palette_pages.append(page)
        return True

    def show_start_page(self) -> bool:
        return False
