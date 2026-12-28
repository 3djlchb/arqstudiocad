"""The interface services commands may ask for, built with Qt dialogs
(the :class:`~arqstudiocad.commands.UiServices` protocol)."""

from collections.abc import Callable, Sequence
from dataclasses import replace
from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING, Literal

from PySide6.QtCore import QSettings, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QFileDialog, QInputDialog, QMessageBox, QWidget

from arqstudiocad.commands import (
    BlockClash,
    BlockDefinitionState,
    BlockDialogAction,
    BlockObjectsChoice,
    BoundaryDialogAction,
    BoundaryState,
    ClashChoice,
    UnitsDialogAction,
    ViewControl,
)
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
from arqstudiocad.i18n import tr
from arqstudiocad.layout_making import ChosenLayouts, DrawLayout
from arqstudiocad.object_scales import ObjectScalesEdit
from arqstudiocad.scale_lists import ScaleListEdit
from arqstudiocad.table_designs import read_kept
from arqstudiocad.tables import TableDialogState
from arqstudiocad.ui import text_dialog
from arqstudiocad.ui.theme import THEMES, Theme

if TYPE_CHECKING:
    from arqstudiocad.block_table_setup import OwnTemplates
    from arqstudiocad.commands.hatch_editing import HatchShown
    from arqstudiocad.hatch_patterns import HatchPattern
    from arqstudiocad.hatch_settings import Filling
    from arqstudiocad.page_setups import PageAsked, PageTools
    from arqstudiocad.pattern_drafts import PatternDraft
    from arqstudiocad.plot_asking import PlotAnswer, PlotChoices, PlotDraft, PlotTools
    from arqstudiocad.plot_table_tools import TableTools
    from arqstudiocad.sheet_templates import SheetAsked

    type ShowHatchPatterns = Callable[[PatternDraft | None], PatternDraft | Filling | bool]


#: The Block Definition dialog's last choice for the objects (ADR 0023 D2a).
BLOCK_OBJECTS_SETTING = "block_definition/objects"
#: The user's templates of tables made from the blocks (ADR 0069 D9).
BLOCK_TEMPLATES_SETTING = "tables/block_templates"
#: What the Plot window remembers (ADR 0074 D1), each under ``plot/``.
PLOT_CHOICES = ("layers", "opens", "keeps", "apart")
#: Whether the pages are shown for each new layout, in the settings.
FOR_NEW = "layouts/page_setup_for_new"


def drawing_filter() -> str:
    return tr(
        "Drawings (*.dwg *.dxf *.dwt);;DWG drawings (*.dwg);;DXF "
        "drawings (*.dxf);;Drawing templates (*.dwt)"
    )


class QtUiServices:
    """File dialogs and questions shown over ``parent``; views come from the
    function given (the viewport, from step 5.4)."""

    def __init__(
        self,
        parent: QWidget,
        views: Callable[[CadDocument], ViewControl | None] | None = None,
        panels: Callable[[str], bool] | None = None,
        settings: QSettings | None = None,
        options: Callable[[], bool] | None = None,
        drafting_settings: Callable[[], bool] | None = None,
        interface_settings: Callable[[str], bool] | None = None,
        palettes: Callable[[str], bool] | None = None,
        start_page: Callable[[], bool] | None = None,
        table_cell: Callable[[CadDocument, int, int, int], None] | None = None,
        hatch_patterns: "ShowHatchPatterns | None" = None,
        own_hatch_patterns: "Callable[[], list[HatchPattern]] | None" = None,
        hatching: "Callable[[HatchShown | None], bool] | None" = None,
    ) -> None:
        self._parent = parent
        self._views = views
        self._panels = panels
        self._options = options
        self._drafting_settings = drafting_settings
        self._interface_settings = interface_settings
        self._palettes = palettes
        self._start_page = start_page
        self._table_cell = table_cell
        self._hatch_patterns = hatch_patterns
        self._own_hatch_patterns = own_hatch_patterns
        self._hatching = hatching
        self._settings = settings
        self.last_folder = ""

    def choose_open_path(self) -> Path | None:
        path, _ = QFileDialog.getOpenFileName(
            self._parent, tr("Open drawing"), self.last_folder, drawing_filter()
        )
        return self._remember(path)

    def choose_template_path(self) -> Path | None:
        filters = tr("Templates and drawings (*.dwt *.dwg *.dxf)")
        path, _ = QFileDialog.getOpenFileName(
            self._parent, tr("Load template"), self.last_folder, filters
        )
        return self._remember(path)

    def choose_plot_style_files(self) -> list[Path]:
        paths, _ = QFileDialog.getOpenFileNames(
            self._parent,
            tr("Bring in plot styles"),
            self.last_folder,
            tr("Plot style tables (*.ctb *.stb)"),
        )
        if paths:
            self._remember(paths[0])
        return [Path(path) for path in paths]

    def choose_save_path(self, suggested: str) -> Path | None:
        start = str(Path(self.last_folder) / suggested) if self.last_folder else suggested
        # DXF first until the round-trip corpus makes DWG the default
        # (contract section 10, milestone 03.6).
        filters = tr("DXF drawings (*.dxf);;DWG drawings (*.dwg)")
        path, _ = QFileDialog.getSaveFileName(self._parent, tr("Save drawing as"), start, filters)
        return self._remember(path)

    def choose_budget_export_path(self, suggested: str) -> Path | None:
        return self._choose_spreadsheet(tr("Export budget"), suggested)

    def choose_table_export_path(self, suggested: str) -> Path | None:
        return self._choose_spreadsheet(tr("Export table"), suggested)

    def _choose_spreadsheet(self, title: str, suggested: str) -> Path | None:
        start = str(Path(self.last_folder) / suggested) if self.last_folder else suggested
        excel, comma = tr("Excel workbooks (*.xlsx)"), tr("CSV files (*.csv)")
        path, chosen = QFileDialog.getSaveFileName(self._parent, title, start, f"{excel};;{comma}")
        if path and Path(path).suffix.lower() not in (".xlsx", ".csv"):
            # A name typed without its type takes the chosen filter's.
            path += ".csv" if chosen == comma else ".xlsx"
        return self._remember(path)

    def choose_mass_report_path(self, suggested: str) -> Path | None:
        start = str(Path(self.last_folder) / suggested) if self.last_folder else suggested
        path, _ = QFileDialog.getSaveFileName(
            self._parent,
            tr("Write analysis to a file"),
            start,
            tr("Mass properties files (*.mpr)"),
        )
        if path and not Path(path).suffix:
            path += ".mpr"
        return self._remember(path)

    def ask_save_changes(self, name: str) -> Literal["yes", "no", "cancel"]:
        buttons = (
            QMessageBox.StandardButton.Save
            | QMessageBox.StandardButton.Discard
            | QMessageBox.StandardButton.Cancel
        )
        answer = QMessageBox.question(
            self._parent,
            tr("Unsaved changes"),
            tr("Save changes to {name}?", name=name),
            buttons,
            QMessageBox.StandardButton.Save,
        )
        if answer == QMessageBox.StandardButton.Save:
            return "yes"
        if answer == QMessageBox.StandardButton.Discard:
            return "no"
        return "cancel"

    def report_recovered(self, name: str, problems: Sequence[str]) -> None:
        box = QMessageBox(
            QMessageBox.Icon.Warning,
            tr("Damaged drawing"),
            tr(
                "{name} is damaged. It was opened by recovery and part of the "
                "drawing may be missing. Check it, and save it under a new name "
                "to keep the original.",
                name=name,
            ),
            QMessageBox.StandardButton.Ok,
            self._parent,
        )
        box.setDetailedText("\n".join(problems))
        box.exec()

    def ask_overwrite_damaged(self, name: str) -> Literal["overwrite", "save_as", "cancel"]:
        box = QMessageBox(
            QMessageBox.Icon.Warning,
            tr("Replace the damaged file?"),
            tr(
                "This drawing was recovered from {name}, which is damaged. "
                "Replacing it loses whatever recovery could not read.",
                name=name,
            ),
            QMessageBox.StandardButton.NoButton,
            self._parent,
        )
        save_as = box.addButton(tr("Save as…"), QMessageBox.ButtonRole.AcceptRole)
        replace = box.addButton(tr("Replace"), QMessageBox.ButtonRole.DestructiveRole)
        box.addButton(QMessageBox.StandardButton.Cancel)
        box.setDefaultButton(save_as)
        box.exec()
        clicked = box.clickedButton()
        if clicked == save_as:
            return "save_as"
        if clicked == replace:
            return "overwrite"
        return "cancel"

    def report_block_name_taken(self, name: str) -> None:
        QMessageBox(
            QMessageBox.Icon.Warning,
            tr("Block name in use"),
            tr("A block named {name} exists in the drawing. Type another name.", name=name),
            QMessageBox.StandardButton.Ok,
            self._parent,
        ).exec()

    def ask_block_name_in_template(self, name: str, template: str) -> bool:
        box = QMessageBox(
            QMessageBox.Icon.Information,
            tr("Block name in the template"),
            tr(
                "The template {template} has a block named {name}. You can make this "
                "block: inserting {name} from the template will ask what to do.",
                template=template,
                name=name,
            ),
            QMessageBox.StandardButton.NoButton,
            self._parent,
        )
        go_on = box.addButton(tr("Continue"), QMessageBox.ButtonRole.AcceptRole)
        box.addButton(tr("Another name"), QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(go_on)
        box.exec()
        return box.clickedButton() == go_on

    def ask_accept_losses(self, name: str, losses: Sequence[str]) -> bool:
        box = QMessageBox(
            QMessageBox.Icon.Warning,
            tr("Data would be lost"),
            tr(
                "Saving as {name} would lose data its format or version cannot keep. "
                "The original file is unchanged until you agree. Save anyway?",
                name=name,
            ),
            QMessageBox.StandardButton.NoButton,
            self._parent,
        )
        box.setDetailedText("\n".join(losses))
        save = box.addButton(tr("Save anyway"), QMessageBox.ButtonRole.DestructiveRole)
        cancel = box.addButton(QMessageBox.StandardButton.Cancel)
        box.setDefaultButton(cancel)
        box.exec()
        return box.clickedButton() == save

    def choose_layout_template_path(self) -> Path | None:
        filters = tr("Templates and drawings (*.dwt *.dwg *.dxf)")
        path, _ = QFileDialog.getOpenFileName(
            self._parent, tr("Drawing with the layouts"), self.last_folder, filters
        )
        return self._remember(path)

    def choose_layouts(
        self, source: CadDocument, own: Sequence[Path], draw: DrawLayout
    ) -> ChosenLayouts | None:
        from arqstudiocad.ui.template_dialog import choose_layouts

        return choose_layouts(source, own, draw, self._parent)

    def page_setups(
        self,
        document: CadDocument,
        sheet: CadLayout,
        tools: "PageTools",
        asked: "PageAsked | None",
    ) -> "PageAsked | SheetAsked | None":
        # Not at start-up, as what plots.
        from arqstudiocad.ui.page_setups_dialog import PageSetupsDialog

        dialog = PageSetupsDialog(
            document,
            sheet.id,
            tools,
            self.choose_plot_style_files,
            self._choose_setups_path,
            self.choose_layout_template_path,
            self.wants_page_setup(),
            self._parent,
        )
        if asked is not None:
            dialog.resume(asked)
        dialog.exec()
        if self._settings is not None:
            self._settings.setValue(FOR_NEW, dialog.for_new.isChecked())
        return dialog.asked

    def wants_page_setup(self) -> bool:
        if self._settings is None:
            return False
        return str(self._settings.value(FOR_NEW, False)).lower() == "true"

    def _choose_setups_path(self) -> Path | None:
        filters = tr("Templates and drawings (*.dwt *.dwg *.dxf)")
        path, _ = QFileDialog.getOpenFileName(
            self._parent, tr("Import Page Setups"), self.last_folder, filters
        )
        return self._remember(path)

    def plot(
        self, document: CadDocument, sheet: CadLayout, draft: "PlotDraft", tools: "PlotTools"
    ) -> "PlotAnswer | None":
        # Not at start-up: nor is what plots.
        from arqstudiocad.plot_asking import PlotChoices
        from arqstudiocad.ui.plot_dialog import ask_plot

        if draft.choices is None:
            draft = replace(draft, choices=self._plot_choices(PlotChoices()))
        answer = ask_plot(document, sheet, draft, tools, self.choose_plot_style_files, self._parent)
        if answer is not None and answer[1].choices is not None and self._settings is not None:
            for name in PLOT_CHOICES:
                self._settings.setValue(f"plot/{name}", getattr(answer[1].choices, name))
        return answer

    def _plot_choices(self, usual: "PlotChoices") -> "PlotChoices":
        """What was chosen the last time."""
        if self._settings is None:
            return usual
        kept = {
            name: str(self._settings.value(f"plot/{name}", getattr(usual, name))).lower() == "true"
            for name in PLOT_CHOICES
        }
        return replace(usual, **kept)

    def manage_plot_styles(self, tools: "TableTools") -> str:
        # Not at start-up, as what plots.
        from arqstudiocad.ui.plot_table_window import manage_tables

        return manage_tables(tools, self.choose_plot_style_files, self._parent)

    def open_file(self, path: Path) -> bool:
        return QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))

    def ask_scale_unit(self, document: CadDocument) -> int | Literal["units"] | None:
        # Not at start-up: it is asked once in a drawing, if ever.
        from arqstudiocad.ui.scale_unit_dialog import ask_scale_unit

        return ask_scale_unit(document, self._parent)

    def edit_scale_list(self, document: CadDocument) -> ScaleListEdit | None:
        from arqstudiocad.ui.scale_list_dialog import edit_scale_list

        return edit_scale_list(document, self._parent)

    def edit_object_scales(
        self, document: CadDocument, held: CadObjectScales
    ) -> ObjectScalesEdit | None:
        from arqstudiocad.ui.object_scales_dialog import edit_object_scales

        return edit_object_scales(document, held, self._parent)

    def choose_block(self, names: Sequence[str], title: str) -> str | None:
        name, chosen = QInputDialog.getItem(
            self._parent, title, tr("Block:"), list(names), 0, False
        )
        return name if chosen and name else None

    def choose_block_to_edit(self, document: CadDocument, chosen: str | None) -> str | None:
        from arqstudiocad.ui import edit_block_dialog

        return edit_block_dialog.choose_block_to_edit(document, chosen, self._parent)

    def define_block(
        self, document: CadDocument, state: BlockDefinitionState
    ) -> tuple[BlockDialogAction, BlockDefinitionState] | None:
        from arqstudiocad.ui import block_definition_dialog

        stored = self._settings.value(BLOCK_OBJECTS_SETTING) if self._settings else None
        remembered: BlockObjectsChoice = (
            stored if stored in ("retain", "convert", "delete") else "convert"
        )
        answer = block_definition_dialog.define_block(
            document, state, remembered, self._parent, self._open_lists
        )
        if answer is not None and answer[0] == "ok" and self._settings is not None:
            # The choice made last is the next one's (ADR 0023 D2a).
            self._settings.setValue(BLOCK_OBJECTS_SETTING, answer[1].objects)
        return answer

    def rename_block(self, document: CadDocument, chosen: str | None) -> tuple[str, str] | None:
        from arqstudiocad.ui import rename_block_dialog

        return rename_block_dialog.rename_block(document, chosen, self._parent)

    def purge_blocks(self, document: CadDocument) -> tuple[list[str], bool] | None:
        from arqstudiocad.ui import purge_dialog

        return purge_dialog.purge_blocks(document, self._parent)

    def edit_currencies(self, document: CadDocument) -> CurrencyRegister | None:
        from arqstudiocad.ui import currencies_dialog

        return currencies_dialog.edit_currencies(document, self._parent)

    def edit_block_data(
        self, document: CadDocument, name: str, field: str = ""
    ) -> CadBlockData | None:
        from arqstudiocad.ui import block_data_dialog

        return block_data_dialog.edit_block_data(
            document, name, self._parent, field, self._open_lists
        )

    def _open_lists(self, field: str) -> bool:
        """The Custom Lists page, at the list a block data's field uses."""
        return self.show_interface_settings(f"custom_lists:{field}")

    def ask_add_to_lists(self, values: Sequence[tuple[str, str]]) -> bool:
        from arqstudiocad.ui import block_data_dialog

        return block_data_dialog.ask_add_to_lists(values, self._parent)

    def ask_clear_block_data(self, name: str) -> bool:
        box = QMessageBox(
            QMessageBox.Icon.Question,
            tr("Clear block data"),
            tr("Clear the budget data of block {name}?", name=name),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            self._parent,
        )
        box.setDefaultButton(QMessageBox.StandardButton.No)
        return box.exec() == QMessageBox.StandardButton.Yes

    def ask_purge_block(self, name: str) -> bool:
        box = QMessageBox(
            QMessageBox.Icon.Question,
            tr("Purge"),
            tr("Purge block {name} from the drawing?", name=name),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            self._parent,
        )
        box.setDefaultButton(QMessageBox.StandardButton.No)
        return box.exec() == QMessageBox.StandardButton.Yes

    def edit_units(
        self, units: CadUnits, direction: bool
    ) -> tuple[UnitsDialogAction, CadUnits] | None:
        from arqstudiocad.ui import units_dialog

        return units_dialog.edit_units(units, direction, self._parent)

    def create_boundary(
        self, state: BoundaryState
    ) -> tuple[BoundaryDialogAction, BoundaryState] | None:
        from arqstudiocad.ui import boundary_dialog

        return boundary_dialog.create_boundary(state, self._theme(), self._parent)

    def insert_table(
        self,
        document: CadDocument,
        state: TableDialogState,
        report: Callable[[CadChangeSet], object],
    ) -> TableDialogState | None:
        from arqstudiocad.ui import insert_table_dialog
        from arqstudiocad.ui.table_design import DESIGNS_SETTING

        return insert_table_dialog.insert_table(
            document,
            state,
            self._parent,
            self._block_templates(),
            report,
            [] if self._settings is None else read_kept(self._settings.value(DESIGNS_SETTING)),
        )

    def configure_block_table(
        self, document: CadDocument, table: int, config: CadBlockTable
    ) -> CadBlockTable | None:
        from arqstudiocad.ui import block_table_dialog

        made = block_table_dialog.configure_block_table(
            document, config, self._block_templates(), table=table, parent=self._parent
        )
        return None if made is None else made[0]

    def choose_row_block(
        self,
        document: CadDocument,
        was: str | None,
        taken: Sequence[str],
        pick: Callable[[str], str],
        cell: bool = False,
    ) -> bool:
        from arqstudiocad.ui import choose_block_dialog

        return choose_block_dialog.choose_block(document, was, taken, pick, self._parent, cell)

    def _block_templates(self) -> "OwnTemplates":
        """The user's templates of tables made from the blocks, kept in the
        settings."""
        from arqstudiocad.block_table_setup import OwnTemplates

        settings = self._settings
        if settings is None:
            return OwnTemplates()
        return OwnTemplates(
            str(settings.value(BLOCK_TEMPLATES_SETTING, "") or ""),
            partial(settings.setValue, BLOCK_TEMPLATES_SETTING),
        )

    def write_table_cell(self, document: CadDocument, table: int, row: int, column: int) -> None:
        if self._table_cell is not None:
            self._table_cell(document, table, row, column)

    def _theme(self) -> Theme:
        """The window's theme, for a dialog's icons."""
        theme = getattr(self._parent, "theme", None)
        return theme if theme in THEMES else THEMES[0]

    def edit_point_style(self, mode: int, size: float) -> tuple[int, float] | None:
        from arqstudiocad.ui import point_style_dialog

        return point_style_dialog.edit_point_style(mode, size, self._parent)

    def ask_redefine_block(self, name: str, references: int) -> bool:
        if references == 1:
            change = tr("1 reference in the drawing will change.")
        else:
            change = tr("{count} references in the drawing will change.", count=references)
        box = QMessageBox(
            QMessageBox.Icon.Question,
            tr("Redefine block"),
            tr(
                "A block named {name} exists in the drawing. Redefine it with the "
                "objects selected? {change}",
                name=name,
                change=change,
            ),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            self._parent,
        )
        box.setDefaultButton(QMessageBox.StandardButton.No)
        return box.exec() == QMessageBox.StandardButton.Yes

    def resolve_block_clashes(self, clashes: Sequence[BlockClash]) -> dict[str, ClashChoice] | None:
        from arqstudiocad.ui import block_clash_dialog

        return block_clash_dialog.resolve_block_clashes(clashes, self._parent)

    def edit_text(self, title: str, text: str = "") -> str | None:
        return text_dialog.ask_text(self._parent, title, text)

    def choose_match_settings(self, chosen: frozenset[str]) -> frozenset[str] | None:
        from arqstudiocad.ui import match_settings_dialog

        return match_settings_dialog.ask_match_settings(self._parent, chosen)

    def view(self, document: CadDocument) -> ViewControl | None:
        return None if self._views is None else self._views(document)

    def show_panel(self, name: str) -> bool:
        return self._panels is not None and self._panels(name)

    def show_options(self) -> bool:
        return self._options is not None and self._options()

    def show_drafting_settings(self) -> bool:
        return self._drafting_settings is not None and self._drafting_settings()

    def show_interface_settings(self, page: str = "") -> bool:
        return self._interface_settings is not None and self._interface_settings(page)

    def show_palettes(self, page: str = "") -> bool:
        return self._palettes is not None and self._palettes(page)

    def show_start_page(self) -> bool:
        return self._start_page is not None and self._start_page()

    def show_linetype_manager(
        self, document: CadDocument, report: Callable[[CadChangeSet], object]
    ) -> bool:
        from arqstudiocad.ui import linetype_manager_dialog

        dialog = linetype_manager_dialog.LinetypeManagerDialog(document, report, self._parent)
        dialog.exec()
        return True

    def show_text_styles(
        self, document: CadDocument, report: Callable[[CadChangeSet], object]
    ) -> bool:
        from arqstudiocad.ui import text_styles_dialog

        text_styles_dialog.TextStylesDialog(document, report, self._parent).exec()
        return True

    def show_hatch_patterns(
        self, draft: "PatternDraft | None" = None
    ) -> "PatternDraft | Filling | bool":
        return self._hatch_patterns is not None and self._hatch_patterns(draft)

    def show_hatching(self, making: "HatchShown | None") -> bool:
        return self._hatching is not None and self._hatching(making)

    def own_hatch_patterns(self) -> "list[HatchPattern]":
        return [] if self._own_hatch_patterns is None else self._own_hatch_patterns()

    def show_dimension_styles(
        self, document: CadDocument, report: Callable[[CadChangeSet], object]
    ) -> bool:
        # Not at start-up: the manager's module comes with its first use.
        from arqstudiocad.ui.dimension_styles_dialog import DimensionStylesDialog

        DimensionStylesDialog(document, report, self._parent).exec()
        return True

    def show_table_styles(
        self, document: CadDocument, report: Callable[[CadChangeSet], object]
    ) -> bool:
        # Not at start-up, as the dimension styles'.
        from arqstudiocad.ui.table_styles_dialog import TableStylesDialog

        TableStylesDialog(document, report, self._parent).exec()
        return True

    def _remember(self, path: str) -> Path | None:
        if not path:
            return None
        chosen = Path(path)
        self.last_folder = str(chosen.parent)
        return chosen
