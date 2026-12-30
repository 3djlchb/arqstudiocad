"""The command system, the session and the milestone 02.4 commands (contract §5,
ADR 0006, ADR 0013 D5.4). No Qt: commands run here as from a script."""

import logging
import os
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal, cast

import pytest
from damaged_files import LINES, recovered_dxf

from arqstudiocad.commands import (
    Background,
    BlockClash,
    BlockDefinitionState,
    BlockDialogAction,
    BoundaryDialogAction,
    BoundaryState,
    ClashChoice,
    Command,
    CommandCancelledError,
    CommandContext,
    CommandRegistry,
    CommandRunner,
    CommandScript,
    Option,
    Prompt,
    UiServices,
    UnitsDialogAction,
    ViewControl,
)
from arqstudiocad.commands.builtin import _write, builtin_registry
from arqstudiocad.commands.hatch_editing import HatchShown
from arqstudiocad.core import (
    CadApplication,
    CadBlockData,
    CadBlockTable,
    CadChangeSet,
    CadColor,
    CadDocument,
    CadError,
    CadHatchLook,
    CadLayout,
    CadObjectScales,
    CadUnits,
    LossyConversionError,
    SaveNotVerifiedError,
)
from arqstudiocad.currencies import CurrencyRegister
from arqstudiocad.events import (
    ActiveDocumentChanged,
    CommandCancelled,
    CommandFinished,
    CommandMessage,
    CommandPrompt,
    CommandStarted,
    DocumentChanged,
    DocumentClosed,
    DocumentOpened,
    DocumentSaved,
    Event,
    EventBus,
)
from arqstudiocad.hatch_patterns import HatchPattern
from arqstudiocad.hatch_settings import Filling
from arqstudiocad.layout_making import ChosenLayouts, DrawLayout
from arqstudiocad.object_scales import ObjectScalesEdit
from arqstudiocad.page_setups import PageAsked, PageTools
from arqstudiocad.pattern_drafts import PatternDraft
from arqstudiocad.plot_asking import PlotAnswer, PlotDraft, PlotTools
from arqstudiocad.plot_table_tools import TableTools
from arqstudiocad.scale_lists import ScaleListEdit
from arqstudiocad.session import Session
from arqstudiocad.sheet_templates import SheetAsked
from arqstudiocad.tables import TableDialogState

#: What every "Select objects" prompt shows, with each option it takes.
SELECT_OBJECTS = (
    "Select objects [Window(W)/Crossing(C)/Window polygon(WP)/Crossing polygon(CP)/Fence(F)/"
    "All/Last(L)/Previous(P)/Add(A)/Remove(R)/Undo(U)]:"
)


@dataclass
class Harness:
    """A session, a runner on the built-in commands, and every event."""

    session: Session
    runner: CommandRunner
    events: list[Event]
    answers: list[str] = field(default_factory=list)

    def run(self, *lines: str) -> None:
        for line in lines:
            self.runner.execute(line)

    def messages(self) -> list[str]:
        return [e.text for e in self.events if isinstance(e, CommandMessage)]

    def prompts(self) -> list[str]:
        return [e.text for e in self.events if isinstance(e, CommandPrompt)]

    def of[E: Event](self, kind: type[E]) -> list[E]:
        return [e for e in self.events if isinstance(e, kind)]


def harness(ui: UiServices | None = None, registry: CommandRegistry | None = None) -> Harness:
    bus = EventBus()
    events: list[Event] = []
    bus.subscribe(Event, events.append)
    session = Session(bus)
    runner = CommandRunner(registry or builtin_registry(), CommandContext(session, ui))
    return Harness(session, runner, events)


@dataclass
class FakeView:
    in_plan: bool = True
    extents: int = 0
    zooms: list[float] = field(default_factory=list)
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
        self.zooms.append(factor)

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
class FakeUi:
    """Dialog answers decided by the test."""

    open_path: Path | None = None
    save_path: Path | None = None
    save_changes: Literal["yes", "no", "cancel"] = "no"
    overwrite_damaged: Literal["overwrite", "save_as", "cancel"] = "cancel"
    accept_losses: bool = False
    the_view: FakeView | None = None
    scale_unit_answer: int | Literal["units"] | None = None
    layout_template: Path | None = None
    own_templates: list[Path] = field(default_factory=list)
    layouts_answer: Callable[[CadDocument, DrawLayout], ChosenLayouts | None] = (
        lambda _source, _draw: None
    )
    page_answer: Callable[
        [CadDocument, PageTools, PageAsked | None], PageAsked | SheetAsked | None
    ] = lambda _document, _tools, _asked: None
    page_for_new: bool = False
    tables_answer: Callable[[TableTools], str] = lambda _tools: ""
    plot_answer: Callable[[PlotDraft, PlotTools], PlotAnswer | None] = lambda _draft, _tools: None
    asked: list[str] = field(default_factory=list)

    def choose_open_path(self) -> Path | None:
        self.asked.append("open")
        return self.open_path

    def choose_template_path(self) -> Path | None:
        self.asked.append("template")
        return None

    def resolve_block_clashes(self, clashes: Sequence[BlockClash]) -> dict[str, ClashChoice] | None:
        self.asked.append("clashes")
        return None

    def report_block_name_taken(self, name: str) -> None:
        self.asked.append("name taken")

    def ask_block_name_in_template(self, name: str, template: str) -> bool:
        self.asked.append("name in template")
        return True

    def choose_save_path(self, suggested: str) -> Path | None:
        self.asked.append(f"save {suggested}")
        return self.save_path

    def choose_budget_export_path(self, suggested: str) -> Path | None:
        self.asked.append(f"export {suggested}")
        return None

    def choose_plot_style_files(self) -> list[Path]:
        return []

    def choose_table_export_path(self, suggested: str) -> Path | None:
        self.asked.append(f"export table {suggested}")
        return None

    def choose_mass_report_path(self, suggested: str) -> Path | None:
        self.asked.append(f"mass report {suggested}")
        return None

    def ask_save_changes(self, name: str) -> Literal["yes", "no", "cancel"]:
        self.asked.append(f"changes {name}")
        return self.save_changes

    def report_recovered(self, name: str, problems: Sequence[str]) -> None:
        self.asked.append(f"recovered {name}: {len(problems)} problems")

    def ask_overwrite_damaged(self, name: str) -> Literal["overwrite", "save_as", "cancel"]:
        self.asked.append(f"overwrite damaged {name}")
        return self.overwrite_damaged

    def ask_accept_losses(self, name: str, losses: Sequence[str]) -> bool:
        self.asked.append(f"losses {name}: {list(losses)}")
        # Asking again and again for the same save is a bug: fail, do not hang.
        assert len([a for a in self.asked if a.startswith("losses ")]) <= 3, "asked in circles"
        return self.accept_losses

    def choose_block(self, names: Sequence[str], title: str) -> str | None:
        return None

    def choose_block_to_edit(self, document: CadDocument, chosen: str | None) -> str | None:
        return None

    def define_block(
        self, document: CadDocument, state: BlockDefinitionState
    ) -> tuple[BlockDialogAction, BlockDefinitionState] | None:
        return None

    def ask_redefine_block(self, name: str, references: int) -> bool:
        return False

    def rename_block(self, document: CadDocument, chosen: str | None) -> tuple[str, str] | None:
        return None

    def purge_blocks(self, document: CadDocument) -> tuple[list[str], bool] | None:
        return None

    def ask_purge_block(self, name: str) -> bool:
        return False

    def edit_units(
        self, units: CadUnits, direction: bool
    ) -> tuple[UnitsDialogAction, CadUnits] | None:
        return None

    def create_boundary(
        self, state: BoundaryState
    ) -> tuple[BoundaryDialogAction, BoundaryState] | None:
        return None

    def insert_table(
        self,
        document: CadDocument,
        state: TableDialogState,
        report: Callable[[CadChangeSet], object],
    ) -> TableDialogState | None:
        return None

    def configure_block_table(
        self, document: CadDocument, table: int, config: CadBlockTable
    ) -> CadBlockTable | None:
        return None

    def choose_row_block(
        self,
        document: CadDocument,
        was: str | None,
        taken: Sequence[str],
        pick: Callable[[str], str],
        cell: bool = False,
    ) -> bool:
        return False

    def write_table_cell(self, document: CadDocument, table: int, row: int, column: int) -> None:
        pass

    def edit_point_style(self, mode: int, size: float) -> tuple[int, float] | None:
        return None

    def edit_currencies(self, document: CadDocument) -> CurrencyRegister | None:
        return None

    def edit_block_data(
        self, document: CadDocument, name: str, field: str = ""
    ) -> CadBlockData | None:
        return None

    def ask_add_to_lists(self, values: Sequence[tuple[str, str]]) -> bool:
        return False

    def ask_clear_block_data(self, name: str) -> bool:
        return False

    def edit_text(self, title: str, text: str = "") -> str | None:
        return None

    def choose_layout_template_path(self) -> Path | None:
        self.asked.append("layout template")
        return self.layout_template

    def choose_layouts(
        self, source: CadDocument, own: Sequence[Path], draw: DrawLayout
    ) -> ChosenLayouts | None:
        self.asked.append("layouts")
        self.own_templates = list(own)
        return self.layouts_answer(source, draw)

    def page_setups(
        self,
        document: CadDocument,
        sheet: CadLayout,
        tools: PageTools,
        asked: PageAsked | None,
    ) -> PageAsked | SheetAsked | None:
        self.asked.append(f"page of {sheet.name}")
        return self.page_answer(document, tools, asked)

    def wants_page_setup(self) -> bool:
        return self.page_for_new

    def plot(
        self, document: CadDocument, sheet: CadLayout, draft: PlotDraft, tools: PlotTools
    ) -> PlotAnswer | None:
        self.asked.append(f"plot {sheet.name}")
        return self.plot_answer(draft, tools)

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
        return None

    def edit_object_scales(
        self, document: CadDocument, held: CadObjectScales
    ) -> ObjectScalesEdit | None:
        return None

    def choose_match_settings(self, chosen: frozenset[str]) -> frozenset[str] | None:
        return None

    def view(self, document: CadDocument) -> ViewControl | None:
        return self.the_view

    def show_panel(self, name: str) -> bool:
        self.asked.append(f"panel {name}")
        return True

    def show_linetype_manager(
        self, document: CadDocument, report: Callable[[CadChangeSet], object]
    ) -> bool:
        self.asked.append("linetype manager")
        return True

    def show_table_styles(
        self, document: CadDocument, report: Callable[[CadChangeSet], object]
    ) -> bool:
        self.asked.append("table styles")
        return True

    def show_text_styles(
        self, document: CadDocument, report: Callable[[CadChangeSet], object]
    ) -> bool:
        self.asked.append("text styles")
        return True

    def show_dimension_styles(
        self, document: CadDocument, report: Callable[[CadChangeSet], object]
    ) -> bool:
        self.asked.append("dimension styles")
        return True

    def show_hatching(self, making: HatchShown | None) -> bool:
        return False

    def own_hatch_patterns(self) -> list[HatchPattern]:
        return []

    def show_hatch_patterns(
        self, draft: PatternDraft | None = None
    ) -> PatternDraft | Filling | bool:
        self.asked.append("hatch patterns")
        return True

    def show_options(self) -> bool:
        self.asked.append("options")
        return True

    def show_drafting_settings(self) -> bool:
        self.asked.append("drafting settings")
        return True

    def show_interface_settings(self, page: str = "") -> bool:
        self.asked.append(f"interface settings {page}".strip())
        return True

    def show_palettes(self, page: str = "") -> bool:
        self.asked.append(f"palettes {page}".strip())
        return True

    def show_start_page(self) -> bool:
        self.asked.append("start page")
        return True


# The registry


def test_commands_by_name_alias_any_case_and_forced_english() -> None:
    registry = builtin_registry()
    zoom = registry.find("ZOOM")
    assert zoom is not None
    assert registry.find("zoom") is zoom
    assert registry.find("z") is zoom, "alias"
    assert registry.find("_Zoom") is zoom, "leading _ forces English (ADR 0006)"
    assert registry.find("NOPE") is None
    assert "U" in registry.names() and "UNDO" in registry.names()


def test_names_and_aliases_are_unique_and_plain() -> None:
    def nothing(ctx: CommandContext) -> CommandScript:
        return
        yield

    registry = CommandRegistry([Command("LINE", nothing, ("L",))])
    with pytest.raises(ValueError, match="already"):
        registry.register(Command("LIST", nothing, ("l",)))
    for bad in ("_X", "LÍNEA", "TWO WORDS", ""):
        with pytest.raises(ValueError, match="not a valid"):
            registry.register(Command(bad, nothing))


# The runner


def asking(ctx: CommandContext) -> CommandScript:
    key = yield ctx.choose("Pick", [Option("A", "Apple"), Option("B", "Banana")], default="A")
    text = yield ctx.ask("Say")
    ctx.message(f"{key} {text}")


def test_prompts_answers_defaults_and_invalid_options() -> None:
    h = harness(registry=CommandRegistry([Command("ASK", asking)]))
    h.run("ask")
    assert h.runner.active == "ASK"
    assert h.prompts() == ["Pick [Apple(A)/Banana(B)] <A>:"]
    h.run("cherry")
    assert h.messages() == ["Invalid option."]
    assert h.prompts()[-1] == "Pick [Apple(A)/Banana(B)] <A>:", "asked again"
    h.run("banana")  # the label works too
    assert h.prompts()[-1] == "Say:"
    h.run("hello")
    assert h.messages()[-1] == "B hello"
    assert h.of(CommandFinished) == [CommandFinished("ASK")]


def test_an_empty_enter_with_nothing_to_take_ends_the_command() -> None:
    # As AutoCAD's: Enter at CIRCLE's center point ends CIRCLE, quietly.
    h = harness(registry=CommandRegistry([Command("ASK", asking)]))
    h.run("ask", "")  # Pick takes its default, A
    assert h.prompts()[-1] == "Say:" and h.runner.active == "ASK"
    h.run("  ")
    assert h.runner.active is None
    assert h.of(CommandCancelled) == [CommandCancelled("ASK", "ended by Enter")]
    assert "*Cancel*" not in h.messages()
    assert h.of(CommandFinished) == []


def test_an_empty_enter_still_ends_a_selection_and_an_optional_point() -> None:
    h = harness()
    h.run("NEW", "LINE", "0,0", "10,0", "")
    assert h.runner.active is None and h.of(CommandCancelled) == [], "LINE ended, as always"
    h.run("ERASE", "")
    assert h.of(CommandCancelled) == [], "Enter ended the selection, not ERASE"
    h.run("LINE", "FROM", "")
    assert h.runner.active == "LINE", "From's base point asks again"
    assert h.of(CommandCancelled) == []


def stepping_harness() -> tuple[Harness, list[str]]:
    """Commands whose own step asks the runner to cancel or start, as
    closing the last drawing shows Start, which cancels the command
    running: CLOSING ends in that step, KEEPING asks on, SWITCHING starts
    ASK, as HANDING does as it ends and FAILING as it fails, TYPING and
    POINTING answer themselves; ``log`` says what each did."""
    log: list[str] = []
    runner: list[CommandRunner] = []

    def closing(ctx: CommandContext) -> CommandScript:
        runner[0].cancel()
        log.append("closing went on")
        yield from ()

    def keeping(ctx: CommandContext) -> CommandScript:
        try:
            runner[0].cancel()
            log.append("keeping went on")
            yield ctx.ask("Next")
            log.append("keeping was answered")
        finally:
            log.append("keeping closed")

    def switching(ctx: CommandContext) -> CommandScript:
        runner[0].start(Command("ASK", asking))
        log.append("switching went on")
        yield ctx.ask("Never")

    def typing(ctx: CommandContext) -> CommandScript:
        runner[0].execute("too soon")
        answer = yield ctx.ask("Say")
        log.append(f"typing heard {answer}")

    def handing(ctx: CommandContext) -> CommandScript:
        runner[0].start(Command("ASK", asking))
        yield from ()

    def failing(ctx: CommandContext) -> CommandScript:
        runner[0].start(Command("ASK", asking))
        raise CommandCancelledError("failing gave up")
        yield ctx.ask("Never")

    def pointing(ctx: CommandContext) -> CommandScript:
        first = yield ctx.point("First")
        runner[0].answer_point((9.0, 9.0))
        log.append(f"pointing heard {first}")
        yield ctx.point("Again")

    commands = [
        Command(name, run)
        for name, run in (
            ("POINTING", pointing),
            ("HANDING", handing),
            ("FAILING", failing),
            ("CLOSING", closing),
            ("KEEPING", keeping),
            ("SWITCHING", switching),
            ("TYPING", typing),
        )
    ]
    h = harness(registry=CommandRegistry([*commands, Command("ASK", asking)]))
    runner.append(h.runner)
    return h, log


def test_a_cancel_asked_by_the_command_s_own_step_waits_for_the_step() -> None:
    # A generator cannot be closed while it runs ("generator already
    # executing"): CLOSE on the last drawing with Start open did that.
    h, log = stepping_harness()
    h.run("CLOSING")
    assert log == ["closing went on"]
    assert h.of(CommandFinished) == [CommandFinished("CLOSING")], "it ended in its step"
    assert h.of(CommandCancelled) == [] and "*Cancel*" not in h.messages()
    h.run("KEEPING")
    assert log[1:] == ["keeping went on", "keeping closed"], "cancelled once the step ended"
    assert h.of(CommandCancelled) == [CommandCancelled("KEEPING", "cancelled by the user")]
    assert h.messages()[-1] == "*Cancel*"
    assert h.runner.active is None and h.runner.prompt is None
    assert "Next:" not in h.prompts(), "its next prompt never shown"


def test_a_command_started_during_a_step_starts_once_the_step_ends() -> None:
    h, log = stepping_harness()
    h.run("SWITCHING")
    assert log == ["switching went on"]
    assert h.of(CommandCancelled) == [CommandCancelled("SWITCHING", "cancelled by the user")]
    assert h.runner.active == "ASK"
    assert h.of(CommandStarted)[-1] == CommandStarted("ASK")
    assert "Never:" not in h.prompts()
    h.runner.cancel()
    h.run("HANDING")
    assert h.of(CommandFinished)[-1] == CommandFinished("HANDING")
    assert h.runner.active == "ASK", "started once HANDING ended"
    h.runner.cancel()
    h.run("FAILING")
    assert h.messages()[-1] == "failing gave up"
    assert h.runner.active == "ASK", "started once FAILING failed"


def test_an_answer_during_a_step_is_not_sent_to_the_running_script(
    caplog: pytest.LogCaptureFixture,
) -> None:
    h, log = stepping_harness()
    with caplog.at_level(logging.WARNING):
        h.run("TYPING")
    assert "'too soon' came while TYPING was working: ignored" in caplog.text
    assert h.runner.active == "TYPING" and h.prompts()[-1] == "Say:"
    h.run("now")
    assert log == ["typing heard now"]
    with caplog.at_level(logging.WARNING):
        h.run("POINTING", "1,2")
    assert "an answer to POINTING came while it was working" in caplog.text
    assert log[-1] == "pointing heard (1.0, 2.0)", "the picked point not sent in its step"
    assert h.prompts()[-1] == "Again:"


def test_enter_repeats_the_last_command_and_esc_cancels() -> None:
    h = harness(registry=CommandRegistry([Command("ASK", asking)]))
    h.run("")  # nothing yet: nothing happens
    assert h.events == []
    h.run("ASK")
    h.runner.cancel()
    assert h.messages() == ["*Cancel*"]
    assert h.of(CommandCancelled) == [CommandCancelled("ASK", "cancelled by the user")]
    h.run("")  # repeats ASK
    assert h.of(CommandStarted) == [CommandStarted("ASK"), CommandStarted("ASK")]
    h.run("ask")  # typed while ASK waits: an answer, not a new command
    assert h.messages()[-1] == "Invalid option."


def test_unknown_commands_and_failures() -> None:
    def broken(ctx: CommandContext) -> CommandScript:
        yield ctx.ask("Go")
        raise RuntimeError("a bug")

    def bad_geometry(ctx: CommandContext) -> CommandScript:
        ctx.document().add_line((0, 0), (0, 0))
        return
        yield

    h = harness(registry=CommandRegistry([Command("BROKEN", broken), Command("BAD", bad_geometry)]))
    h.run("FOO")
    assert h.messages() == ['Unknown command "FOO".']
    h.run("BAD")
    assert h.messages()[-1] == "No drawing is open."
    h.session.new_document()
    h.run("BAD")
    assert h.messages()[-1].startswith("Error: invalid geometry")
    cancelled = h.of(CommandCancelled)[-1]
    assert cancelled.name == "BAD" and cancelled.reason.startswith("invalid_geometry: ")
    h.run("BROKEN", "now")
    assert h.messages()[-1] == "The command stopped because of an internal error."
    assert h.runner.active is None


def test_an_internal_error_is_logged(caplog: pytest.LogCaptureFixture) -> None:
    def broken(ctx: CommandContext) -> CommandScript:
        raise RuntimeError("a bug")
        yield

    h = harness(registry=CommandRegistry([Command("BROKEN", broken)]))
    with caplog.at_level(logging.ERROR, logger="arqstudiocad.commands"):
        h.run("BROKEN")
    assert "command BROKEN failed" in caplog.text and "a bug" in caplog.text


# The session and the built-in commands, without an interface


def test_new_save_open_close_from_the_command_line(tmp_path: Path) -> None:
    h = harness()
    h.run("NEW")
    doc = h.session.active
    assert doc is not None and doc.name == "Drawing1"
    assert h.of(DocumentOpened) == [DocumentOpened(doc.id, "Drawing1", None)]
    assert h.of(ActiveDocumentChanged) == [ActiveDocumentChanged(doc.id)]

    doc.add_line((0, 0), (5, 5))
    h.run("SAVE")  # never saved: asks like SAVEAS, DXF by default
    assert h.prompts()[-1] == "Save as <Drawing1.dxf>:"
    h.run(str(tmp_path / "planta"))
    saved = tmp_path / "planta.dxf"
    assert saved.is_file() and doc.path == saved and not doc.is_modified
    assert h.of(DocumentSaved) == [DocumentSaved(doc.id, saved)]

    h.run("OPEN", str(saved))
    opened = h.session.active
    assert opened is not None and opened != doc
    assert h.messages()[-1].startswith("Opened planta.dxf: 1 entities")

    opened.add_circle((0, 0), 1)
    h.run("CLOSE")
    assert h.prompts()[-1] == "Save changes to planta.dxf? [Yes(Y)/No(N)] <Y>:"
    h.run("N")
    assert h.of(DocumentClosed) == [DocumentClosed(opened.id)]
    assert h.session.active == doc, "the previous document becomes active"
    h.run("CLOSE")  # unmodified: closes at once
    assert h.session.active is None and h.session.documents == []
    h.run("SAVE")
    assert h.messages()[-1] == "No drawing is open."


#: LibreDWG's constraint drawing in the 2010 version, its constraint group
#: decoded since AcadRust 0.6.6 (fetched by tools/fetch_codec_samples.py).
CONSTRAINTS_2010 = (
    Path(__file__).resolve().parents[2] / "target/corpus/libredwg/2010/Constraints.dwg"
)
#: LibreDWG's 2004 lofted surfaces: its two edge action parameters, ellipses
#: stored with four scalars, decoded since fork b4a331d.
SURFACE_2004 = Path(__file__).resolve().parents[2] / "target/corpus/libredwg/2004/Surface.dwg"


def regression_drawing(path: Path) -> Path:
    """The fetched drawing; CI requires it (ARQ_REQUIRE_SAMPLES), a local
    run without it skips."""
    if not path.is_file():
        if os.environ.get("ARQ_REQUIRE_SAMPLES"):
            pytest.fail(f"{path} is missing: run tools/fetch_codec_samples.py")
        pytest.skip("run `uv run python tools/fetch_codec_samples.py`")
    return path


def test_open_reads_old_layouts_once_kept_undecoded() -> None:
    # Both drawings once opened with objects kept undecoded and a note
    # saying so; both are now read whole, and OPEN notes nothing.
    h = harness()
    for drawing in (SURFACE_2004, CONSTRAINTS_2010):
        h.run("OPEN", str(regression_drawing(drawing)))
        doc = h.session.active
        assert doc is not None and doc.recovery_problems == []
        assert doc.undecoded_objects == [], drawing.name
        assert h.messages()[-1].startswith(f"Opened {drawing.name}:"), h.messages()[-1]


def test_a_recovered_drawing_is_reported_and_not_saved_over_unasked(tmp_path: Path) -> None:
    path = recovered_dxf(tmp_path / "danado.dxf")
    original = path.read_bytes()
    h = harness()
    h.run("OPEN", str(path))
    doc = h.session.active
    assert doc is not None and doc.entity_count == LINES - 1
    assert h.messages()[-len(doc.recovery_problems) - 1] == (
        "danado.dxf is damaged: it was recovered and part of it may be missing."
    )
    assert h.messages()[-1] == f"  {doc.recovery_problems[-1]}"

    doc.add_line((0, 0), (1, 1))
    h.run("SAVE")
    assert h.prompts()[-1] == (
        "danado.dxf is the damaged file this drawing was recovered from. Replace it?"
        " [Replace(R)/Save as(S)/Cancel(C)] <S>:"
    )
    h.run("C")
    assert h.of(CommandCancelled) and path.read_bytes() == original and doc.is_modified

    h.run("SAVE", "S", str(tmp_path / "rescatado.dxf"))
    assert doc.path == tmp_path / "rescatado.dxf" and not doc.is_modified
    assert path.read_bytes() == original

    h.run("SAVEAS", str(path), "R")
    assert path.read_bytes() != original and doc.path == path
    h.run("OPEN", str(path))
    assert h.session.active is not None and h.session.active.recovery_problems == []


def test_with_an_interface_recovery_is_shown_and_asked_in_dialogs(tmp_path: Path) -> None:
    path = recovered_dxf(tmp_path / "danado.dxf")
    ui = FakeUi(open_path=path, save_path=tmp_path / "copia.dxf", overwrite_damaged="save_as")
    h = harness(ui)
    h.run("OPEN")
    doc = h.session.active
    assert doc is not None
    assert ui.asked[-1] == f"recovered danado.dxf: {len(doc.recovery_problems)} problems"
    h.run("SAVE")
    assert ui.asked[-2:] == ["overwrite damaged danado.dxf", f"save {path}"]
    assert doc.path == tmp_path / "copia.dxf"


def test_a_save_that_fails_its_check_says_the_original_is_unchanged(tmp_path: Path) -> None:
    class Unverified:
        def save(self, path: Path, preview: object = None) -> None:
            raise SaveNotVerifiedError("plano.dxf: not saved; kept as plano.unverified.dxf")

    h = harness()
    script = _write(h.runner.context, cast(CadDocument, Unverified()), tmp_path / "plano.dxf")
    work = next(script)
    assert isinstance(work, Background)
    with pytest.raises(SaveNotVerifiedError) as raised:
        work.task()
    with pytest.raises(CommandCancelledError):
        script.throw(raised.value)
    assert h.messages() == [
        "plano.dxf was not saved: the file written did not read back as the drawing. "
        "The original file is unchanged; what was written is kept beside it.",
        "  plano.dxf: not saved; kept as plano.unverified.dxf",
    ]
    assert h.of(DocumentSaved) == []


class Lossy:
    """A document whose saves would lose a kind of object until the user
    accepts it, as the core does (ADR 0017 D5.3)."""

    id = 1
    path: Path | None = None
    accepted: list[str]
    saved: list[Path]

    def __init__(self, *, ignores_acceptance: bool = False) -> None:
        self.accepted = []
        self.saved = []
        self.ignores_acceptance = ignores_acceptance

    def save(self, path: Path, preview: object = None) -> None:
        if self.ignores_acceptance or "object AECS_WALL" not in self.accepted:
            error = LossyConversionError("plano.dxf: not saved, the file would lose data")
            error.loss_kinds = ["object AECS_WALL"]
            error.losses = ["object AECS_WALL: 26 → 0"]
            raise error
        self.saved.append(path)

    def accept_losses(self, kinds: Sequence[str]) -> None:
        self.accepted.extend(kinds)

    @property
    def accepted_losses(self) -> list[str]:
        return sorted(self.accepted)


def test_a_save_refused_although_accepted_stops_instead_of_asking_again(
    tmp_path: Path,
) -> None:
    ui = FakeUi(accept_losses=True)
    h = harness(ui)
    document = Lossy(ignores_acceptance=True)
    with pytest.raises(LossyConversionError):
        run_write(h, document, tmp_path / "plano.dxf")
    assert len(ui.asked) == 1, "asked once, then stopped"


def run_write(h: Harness, document: Lossy, path: Path) -> None:
    """Drives SAVE's writing step as the runner would, answering prompts
    with ``h``'s queued answers."""
    script = _write(h.runner.context, cast(CadDocument, document), path)
    step = next(script)
    while True:
        try:
            if isinstance(step, Background):
                try:
                    value = step.task()
                except Exception as error:
                    step = script.throw(error)
                    continue
                step = script.send(value)
            else:
                step = script.send(h.answers.pop(0))
        except StopIteration:
            return


@pytest.mark.parametrize(
    ("version", "name", "told"),
    [("AC1015", "a.dwg", True), ("AC1015", "a.dxf", False), ("AC1018", "a.dwg", False)],
)
def test_a_save_says_what_an_old_dwg_does_to_gradients(
    tmp_path: Path, version: str, name: str, told: bool
) -> None:
    h = harness()
    empty = tmp_path / "empty.dxf"
    codes = ["0", "SECTION", "2", "HEADER", "9", "$ACADVER", "1", version, "0", "ENDSEC", "0"]
    empty.write_text("\n".join([*codes, "EOF", ""]), "ascii")
    document = h.session.open_document(empty)
    circle = document.add_circle((0, 0), 5.0)[0]
    areas, _ = document.hatch_areas_of([circle], "normal", True, 0.0)
    red, blue = CadColor.from_index(1), CadColor.from_index(5)
    (hatch,), _ = document.add_hatches(areas, CadHatchLook(gradient=("LINEAR", red, blue, True)))
    h.messages().clear()

    run_write(h, cast(Lossy, document), tmp_path / name)

    warned = [m for m in h.messages() if "other programs will show them as solid" in m]
    assert len(warned) == told
    again = CadApplication().open_document(tmp_path / name)
    look = again.hatch_look(hatch)
    assert look is not None and look.gradient == ("LINEAR", red, blue, True)


def test_a_save_that_would_lose_data_asks_first(tmp_path: Path) -> None:
    h = harness()
    document = Lossy()
    h.answers = ["N"]
    with pytest.raises(CommandCancelledError):
        run_write(h, document, tmp_path / "plano.dxf")
    assert h.messages() == [
        "Saving as plano.dxf would lose data the format cannot keep:",
        "  object AECS_WALL: 26 → 0",
    ]
    assert document.saved == [] and document.accepted == []

    h.answers = ["Y"]
    run_write(h, document, tmp_path / "plano.dxf")
    assert document.saved == [tmp_path / "plano.dxf"]
    assert h.messages()[-1] == f"Saved {tmp_path / 'plano.dxf'}"

    h.answers = []
    run_write(h, document, tmp_path / "plano.dxf")
    assert len(document.saved) == 2, "accepted once for the document: not asked again"


def test_with_an_interface_losses_are_asked_in_a_dialog(tmp_path: Path) -> None:
    ui = FakeUi(accept_losses=True)
    h = harness(ui)
    document = Lossy()
    run_write(h, document, tmp_path / "plano.dxf")
    assert ui.asked == ["losses plano.dxf: ['object AECS_WALL: 26 → 0']"]
    assert document.saved == [tmp_path / "plano.dxf"]


@dataclass
class _Dissociating:
    """What an erase that dissociates two dimensions reports (ADR 0056 D3);
    no evaluator follows links in this version, so the core makes none."""

    is_empty: bool = False
    document_changed: bool = False
    deleted: tuple[int, ...] = (7,)
    dissociated: tuple[int, ...] = (8, 9)


def test_dissociated_objects_are_told_on_the_command_line() -> None:
    h = harness()
    h.run("NEW")
    doc = h.session.active
    assert doc is not None
    line, _ = doc.add_line((0, 0), (1, 0))
    erased = doc.delete_entities([line])
    assert erased.dissociated == ()
    h.session.report(doc, erased)
    assert "Objects no longer associative" not in " ".join(h.messages())
    h.session.report(doc, cast(CadChangeSet, _Dissociating()))
    assert h.messages()[-1] == "Objects no longer associative: 2."


def test_undo_and_redo_report_their_changes() -> None:
    h = harness()
    h.run("NEW")
    doc = h.session.active
    assert doc is not None
    h.run("U")
    assert h.messages()[-1] == "Nothing to undo."
    line, _ = doc.add_line((0, 0), (1, 0))
    h.run("UNDO")
    assert h.messages()[-1] == "Undone: LINE"
    assert h.of(DocumentChanged)[-1].changes.deleted == (line,)
    h.run("REDO")
    assert h.messages()[-1] == "Redone: LINE"
    assert h.of(DocumentChanged)[-1].changes.created == (line,)
    h.run("REDO")
    assert h.messages()[-1] == "Nothing to redo."


def test_commands_use_the_interface_when_there_is_one(tmp_path: Path) -> None:
    view = FakeView()
    ui = FakeUi(save_path=tmp_path / "con dialogo.dwg", the_view=view)
    h = harness(ui)
    h.run("OPEN")
    assert ui.asked == ["open"] and h.of(CommandCancelled)[-1].name == "OPEN"
    h.run("NEW", "SAVEAS")
    assert ui.asked[-1] == "save Drawing1.dxf"
    assert (tmp_path / "con dialogo.dwg").is_file()

    h.run("ZOOM", "")
    assert view.extents == 1
    h.run("Z", "I", "Z", "o")
    assert view.zooms == [2.0, 0.5]

    doc = h.session.active
    assert doc is not None
    doc.add_line((0, 0), (1, 1))
    ui.save_changes = "cancel"
    h.run("CLOSE")
    assert h.session.active == doc, "cancelled: still open"
    ui.save_changes = "yes"
    h.run("CLOSE")
    assert h.session.documents == []
    saves = h.of(DocumentSaved)
    assert [s.path for s in saves] == [tmp_path / "con dialogo.dwg"] * 2, "saved, then closed"


def test_zoom_without_a_view() -> None:
    h = harness()
    h.run("NEW", "ZOOM")
    assert h.messages()[-1] == "There is no view to zoom."
    assert h.runner.active is None


def test_layer_opens_the_layers_panel() -> None:
    ui = FakeUi()
    h = harness(ui)
    h.run("NEW", "LA")
    assert ui.asked == ["panel layers"] and h.of(CommandCancelled) == []


def test_linetype_opens_the_manager_for_the_active_document() -> None:
    ui = FakeUi()
    h = harness(ui)
    h.run("NEW", "LT")
    assert ui.asked == ["linetype manager"] and h.of(CommandCancelled) == []


def test_hatchpatterns_opens_the_manager_with_or_without_a_drawing() -> None:
    ui = FakeUi()
    h = harness(ui)
    h.run("HATCHPATTERNS", "HPT")
    assert ui.asked == ["hatch patterns"] * 2 and h.of(CommandCancelled) == []
    h = harness()
    h.run("HATCHPATTERNS")
    assert h.of(CommandCancelled)[-1].name == "HATCHPATTERNS"


def test_layer_without_a_panel_or_a_drawing() -> None:
    h = harness()
    h.run("NEW", "LAYER")
    assert h.of(CommandCancelled)[-1] == CommandCancelled(
        "LAYER", "The layers panel is not available here."
    )
    ui = FakeUi()
    h = harness(ui)
    h.run("LAYER")
    assert ui.asked == [], "no drawing: nothing to show"
    assert h.of(CommandCancelled)[-1].name == "LAYER"


def test_prompt_formatting() -> None:
    assert Prompt("File").shown() == "File:"
    assert Prompt("Name", default="x").shown() == "Name <x>:"


def test_in_spanish_prompts_are_translated_and_english_keys_still_work() -> None:
    from arqstudiocad.i18n import set_language

    assert set_language("es")
    view = FakeView()
    h = harness(FakeUi(the_view=view))
    h.run("_NEW")  # forced English name
    assert h.session.active is not None and h.session.active.name == "Dibujo1"
    h.run("ZOOM")
    assert h.prompts()[-1] == "Zoom [Extensión(E)/Acercar(I)/Alejar(O)] <E>:"
    h.run("i")  # the English key
    h.run("Z", "alejar")  # or the translated word
    assert view.zooms == [2.0, 0.5]
    h.run("PLOF")
    assert h.messages()[-1] == 'Comando desconocido "PLOF".'


def test_properties_opens_its_panel_with_or_without_a_drawing() -> None:
    ui = FakeUi()
    h = harness(ui)
    h.run("PROPERTIES")
    assert ui.asked == ["panel properties"], "no drawing needed, as in AutoCAD"
    h.run("PR")
    assert ui.asked == ["panel properties", "panel properties"]
    h = harness()
    h.run("PROPERTIES")
    assert h.of(CommandCancelled)[-1] == CommandCancelled(
        "PROPERTIES", "The properties panel is not available here."
    )


def test_the_opened_count_is_every_entity_listed() -> None:
    """OPEN says how many entities a drawing's model holds by counting them, not
    listing them; on every public sample (blocks, dimensions, solids) the
    count is the list's length."""
    corpus = Path(__file__).resolve().parents[2] / "target/corpus"
    drawings = sorted(p for p in corpus.rglob("*") if p.suffix.lower() in (".dwg", ".dxf"))
    if not drawings:
        regression_drawing(SURFACE_2004)  # fails under CI, skips locally
    app = CadApplication()
    checked = 0
    for path in drawings:
        try:
            document = app.open_document(path)
        except CadError:
            continue  # refused or damaged on purpose: nothing to count
        document.bring_to_front(None)  # it counts model space's (ADR 0072 D9)
        assert document.entity_count == len(document.get_entities()), path.name
        checked += 1
    assert checked >= 5, "the public samples were opened"
