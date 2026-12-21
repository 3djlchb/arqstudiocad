"""ADR 0064: where the CPU shades faster than the graphics card, it paints
the shaded styles and the GPU shows its picture; measured once per card and
driver, kept, and forced by ARQ_SHADED_ON."""

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from PySide6.QtCore import QSettings
from PySide6.QtGui import QGuiApplication
from pytestqt.qtbot import QtBot
from ui_fakes import QuietUi

from arqstudiocad import _core
from arqstudiocad.commands import Outcome
from arqstudiocad.gpu import ShadingBench
from arqstudiocad.renderer import (
    SHADED_ON_ENV,
    SHADED_ON_SETTING,
    Choice,
    forced_shading,
    keep_shading,
    kept_shading,
    shading_key,
)
from arqstudiocad.ui import main_window
from arqstudiocad.ui.main_window import MainWindow
from arqstudiocad.ui.options_dialog import Options
from arqstudiocad.ui.viewport import GPU_VIEWPORT_ENV

CARD = Choice(backend="opengl", adapter="Fake GPU", driver="Mesa 25.0.7")


def test_the_variable_forces_either_renderer_or_nothing() -> None:
    assert forced_shading({SHADED_ON_ENV: "cpu"}) is True
    assert forced_shading({SHADED_ON_ENV: " GPU "}) is False
    assert forced_shading({SHADED_ON_ENV: "maybe"}) is None
    assert forced_shading({}) is None


def test_an_answer_is_kept_by_card_driver_and_antialiasing() -> None:
    key = shading_key(CARD, False)
    assert key == "opengl|Fake GPU|Mesa 25.0.7|1x"
    assert shading_key(CARD, True) != key
    newer = Choice(backend="opengl", adapter="Fake GPU", driver="Mesa 25.1.0")
    assert shading_key(newer, False) != key, "a new driver measures again"
    assert kept_shading(None, key) is None
    stored = keep_shading(None, key, True)
    assert kept_shading(stored, key) is True
    stored = keep_shading(stored, shading_key(CARD, True), False)
    assert kept_shading(stored, key) is True, "the other answer kept"
    assert kept_shading(stored, shading_key(CARD, True)) is False
    for broken in ("not json", "[1, 2]", '{"x": "yes"}', 3):
        assert kept_shading(broken, key) is None


def test_the_bench_decides_by_the_faster_frame() -> None:
    assert ShadingBench(gpu_ms=88.0, cpu_ms=44.0).cpu_faster
    assert not ShadingBench(gpu_ms=5.0, cpu_ms=44.0).cpu_faster
    assert not ShadingBench(error="timed out").cpu_faster


class SyncWorker:
    """Runs background work at once, on the calling thread."""

    def run(self, task: Callable[[], Any], done: Callable[[Outcome], None]) -> None:
        try:
            done(Outcome(value=task()))
        except Exception as error:
            done(Outcome(error=error))


class Benches:
    """The benches asked, each answering ``answer``."""

    def __init__(self) -> None:
        self.asked: list[tuple[str, int | None, bool]] = []
        self.answer = ShadingBench(gpu_ms=88.0, cpu_ms=44.0)

    def __call__(
        self, backend: str, card: int | None = None, antialias: bool = False
    ) -> ShadingBench:
        self.asked.append((backend, card, antialias))
        return self.answer


@pytest.fixture
def benches(monkeypatch: pytest.MonkeyPatch) -> Benches:
    bench = Benches()
    monkeypatch.setattr(main_window, "bench_shading", bench)
    return bench


@pytest.fixture
def make_window(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Callable[[], MainWindow]:
    """A window the probe gives a graphics card, never shown (offscreen Qt
    has no window the GPU could present to), its settings kept in a file."""
    monkeypatch.delenv(GPU_VIEWPORT_ENV, raising=False)
    monkeypatch.delenv(SHADED_ON_ENV, raising=False)
    monkeypatch.setattr(QGuiApplication, "platformName", staticmethod(lambda: "xcb"))
    monkeypatch.setattr(main_window, "probe", lambda backends, card=None: CARD)
    monkeypatch.setattr(main_window, "survey", lambda backends: [])

    def make() -> MainWindow:
        settings = QSettings(str(tmp_path / "w.ini"), QSettings.Format.IniFormat)
        window = MainWindow(settings, worker=SyncWorker(), ui=QuietUi())
        qtbot.addWidget(window)
        return window

    return make


def test_a_shaded_style_times_the_card_once_and_the_answer_is_kept(
    make_window: Callable[[], MainWindow], benches: Benches
) -> None:
    window = make_window()
    assert window.renderer == CARD
    first = window.viewports[window.session.new_document().id]
    assert benches.asked == [], "nothing timed until a shaded style shows"
    assert not first.shade_on_cpu
    first.set_visual_style("shaded")
    assert benches.asked == [("opengl", None, False)]
    assert first.shade_on_cpu, "the CPU was faster: it shades"
    # Another drawing's viewport is given the answer, not timed again.
    second = window.viewports[window.session.new_document().id]
    assert second.shade_on_cpu
    second.set_visual_style("shaded")
    assert len(benches.asked) == 1
    # The next start reads the answer kept.
    again = make_window()
    viewport = again.viewports[again.session.new_document().id]
    viewport.set_visual_style("shaded")
    assert len(benches.asked) == 1
    assert viewport.shade_on_cpu


def test_a_faster_card_keeps_shading_and_antialiasing_measures_again(
    make_window: Callable[[], MainWindow], benches: Benches
) -> None:
    benches.answer = ShadingBench(gpu_ms=5.0, cpu_ms=44.0)
    window = make_window()
    viewport = window.viewports[window.session.new_document().id]
    viewport.set_visual_style("shaded")
    assert not viewport.shade_on_cpu
    window.apply_options(Options(antialias=True))
    assert benches.asked[-1] == ("opengl", None, True), "shown shaded: timed antialiased"
    assert not viewport.shade_on_cpu


def test_a_bench_that_fails_leaves_the_card_shading_and_is_not_kept(
    make_window: Callable[[], MainWindow],
    benches: Benches,
    tmp_path: Path,
) -> None:
    benches.answer = ShadingBench(error="timed out")
    window = make_window()
    viewport = window.viewports[window.session.new_document().id]
    viewport.set_visual_style("shaded")
    viewport.set_visual_style("2dwireframe")
    viewport.set_visual_style("shaded")
    assert len(benches.asked) == 1, "not asked again this session"
    assert not viewport.shade_on_cpu
    settings = QSettings(str(tmp_path / "w.ini"), QSettings.Format.IniFormat)
    assert settings.value(SHADED_ON_SETTING) is None, "measured again next start"


def test_the_variable_overrides_the_bench(
    make_window: Callable[[], MainWindow],
    benches: Benches,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv(SHADED_ON_ENV, "gpu")
    window = make_window()
    viewport = window.viewports[window.session.new_document().id]
    viewport.set_visual_style("shaded")
    assert benches.asked == [] and not viewport.shade_on_cpu
    monkeypatch.setenv(SHADED_ON_ENV, "cpu")
    window = make_window()
    viewport = window.viewports[window.session.new_document().id]
    assert viewport.shade_on_cpu and benches.asked == []


def test_on_the_cpu_nothing_is_timed(qtbot: QtBot, tmp_path: Path, benches: Benches) -> None:
    # Offscreen Qt draws on the CPU: no card to compare.
    settings = QSettings(str(tmp_path / "w.ini"), QSettings.Format.IniFormat)
    window = MainWindow(settings, worker=SyncWorker(), ui=QuietUi())
    qtbot.addWidget(window)
    viewport = window.viewports[window.session.new_document().id]
    viewport.set_visual_style("shaded")
    assert benches.asked == [] and not viewport.shade_on_cpu


def test_the_view_keeps_whether_the_cpu_shades() -> None:
    document = _core.CadApplication().create_document("view")
    view = _core.CadView(document, 64, 48)
    assert not view.shade_on_cpu
    view.set_shade_on_cpu(True)
    assert view.shade_on_cpu
    with pytest.raises(RuntimeError, match="no window"):
        view.present([], [], 1.0, False)
