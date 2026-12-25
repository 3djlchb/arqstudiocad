"""Times the application's start, as the user starts it, and writes the marks
as JSON: the same measure on a developer's machine and on the reference
machine (docs/testing/reference-machine.md).

Run it from a built working copy (``uv sync``):

    uv run python tools/startup_marks.py --runs 5 --out target/startup.json
    uv run python tools/startup_marks.py --startup 1 --recent 0
    uv run python tools/startup_marks.py --switch 10

Each start is a fresh process running ``application.run``, with its own
empty settings (XDG_CONFIG_HOME and XDG_DATA_HOME in a temporary folder)
and ``LANG=C.UTF-8``. The marks are milliseconds from just before the
process was started:

- ``a``: the window shown;
- ``s``: what the window opens on is done (the start page, or a new drawing
  with ``--startup 1``); the same as ``a`` in a version without a start page;
- ``r``: the event loop's first turn: the window responds;
- ``b``: the renderer's choice used (the GPU probe answered, or the CPU);
- ``v``: the first viewport frame painted after ``b``, when a drawing is open.

``--recent N`` puts N tiny drawings in the recent list first (more than 10:
the newest N - 10 are pinned, as the list keeps 10 and the pinned ones).
``--startup`` stores STARTUP (0 the start page, 1 a new drawing) before the
start; a version without it ignores the setting.

``--recent-from FOLDER`` takes the recent drawings from the DWG and DXF files
in FOLDER instead, the first N by name, read where they are (never copied):
real drawings with the previews they keep.

``--recent-list CYCLES`` opens, in each start once it has settled, the quick
access toolbar's Recent Files list CYCLES times (ADR 0065), closing it in
between. Each time, ms from the call: the call returned, the list's first
paint, and the last picture read in the 1.5 s after (none: no picture was
read). The first time reads the pictures; the next ones find them kept.

``--switch CYCLES`` measures, after one more start, the Start tab and a drawing
of 100,000 lines in turn, by the tab bar as a click does (ADR 0063 D1). It
also checks that the palettes go back where they were, an auto-hidden one
included, and that closing with Start in front keeps the arrangement saved
before. It needs a version with the start page and STARTUP 0.

Without a screen (``QT_QPA_PLATFORM=offscreen``) there is no GPU: the times
are the CPU's, good for comparing versions on one machine, as ratios.
Leave the mouse still while windows come and go.
"""

import argparse
import faulthandler
import importlib
import json
import os
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import Any

#: The marks of a start, in order.
MARKS = ("a", "s", "r", "b", "v")
#: The longest a child may take; more is reported as a failure.
CHILD_TIMEOUT_SECONDS = 120
#: When a child still running prints every thread's stack and ends itself:
#: before the parent's timeout, which would end it saying nothing.
CHILD_HANG_SECONDS = 100
# How much of a failed child's stderr its error keeps: enough for the
# Python stack of each thread faulthandler prints on a native crash.
CHILD_STDERR_KEPT = 6000


def leave() -> None:
    """Ends the process at once, the marks already printed: no closing
    dialogs, no settings written after the measure. On Windows,
    ``os._exit`` still unloads the libraries, Qt's among them, while its
    threads run, and that crashed now and then (0xC0000005); the process
    is ended without unloading anything instead."""
    sys.stdout.flush()
    sys.stderr.flush()
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes

        kernel32 = ctypes.windll.kernel32
        # A handle is 64 bits wide: undeclared, ctypes passes 32 and the
        # call fails, leaving the process to os._exit after all.
        kernel32.GetCurrentProcess.restype = wintypes.HANDLE
        kernel32.TerminateProcess.argtypes = (wintypes.HANDLE, wintypes.UINT)
        kernel32.TerminateProcess(kernel32.GetCurrentProcess(), 0)
    os._exit(0)


def other_threads() -> list[str]:
    """The Python threads still running besides this one."""
    here = threading.current_thread()
    return sorted(t.name for t in threading.enumerate() if t is not here and t.is_alive())


def tiny_drawing(path: Path, lines: int) -> Path:
    """A DXF of ``lines`` vertical lines."""
    codes = ["0", "SECTION", "2", "ENTITIES"]
    for i in range(lines):
        codes += ["0", "LINE", "8", "0", "10", str(i), "20", "0", "30", "0"]
        codes += ["11", str(i), "21", "10", "31", "0"]
    codes += ["0", "ENDSEC", "0", "EOF", ""]
    path.write_text("\n".join(codes), encoding="ascii")
    return path


def big_drawing(path: Path) -> Path:
    """100,000 lines, line i from (i mod 500, i div 500) to (+0.5, +0.5), as
    tools/reference_machine_report.sh times."""
    codes = ["0", "SECTION", "2", "ENTITIES"]
    for i in range(100_000):
        x, y = float(i % 500), float(i // 500)
        codes += ["0", "LINE", "8", "0", "10", str(x), "20", str(y), "30", "0.0"]
        codes += ["11", str(x + 0.5), "21", str(y + 0.5), "31", "0.0"]
    codes += ["0", "ENDSEC", "0", "EOF", ""]
    path.write_text("\n".join(codes), encoding="ascii")
    return path


def recent_lists(paths: list[str]) -> tuple[list[str], list[str]]:
    """The recent list and the pinned ones for these drawings, newest first:
    the list keeps 10, so the newest beyond that are pinned."""
    return paths, paths[: max(0, len(paths) - 10)]


def summary(starts: list[dict[str, Any]]) -> dict[str, float]:
    """The median of each mark over the starts that have it."""
    found: dict[str, float] = {}
    for mark in MARKS:
        values = [s[mark] for s in starts if isinstance(s.get(mark), (int, float))]
        if values:
            found[mark] = round(statistics.median(values), 1)
    return found


# The parent


def _env(config: str, data: str) -> dict[str, str]:
    env = dict(os.environ, XDG_CONFIG_HOME=config, XDG_DATA_HOME=data, LANG="C.UTF-8")
    env.pop("VIRTUAL_ENV", None)
    return env


def _child(args: list[str], env: dict[str, str], name: str = "start") -> dict[str, Any]:
    """Runs a child, ``name`` saying which in an error: "seed", which writes
    the settings, or "start", the one timed."""
    env = dict(env, SPAWN_NS=str(time.time_ns()))
    done = subprocess.run(
        [sys.executable, "-I", str(Path(__file__).resolve()), *args],
        capture_output=True,
        text=True,
        env=env,
        timeout=CHILD_TIMEOUT_SECONDS,
        check=False,
    )
    lines = [line for line in done.stdout.splitlines() if line.startswith("{")]
    if done.returncode != 0 or not lines:
        printed = f"after printing its marks {lines[-1][-800:]}" if lines else "before its marks"
        # The end of stderr: a native crash's Python stacks, from
        # faulthandler, are there.
        raise RuntimeError(
            f"the {name} child failed ({done.returncode}), {printed}; its stderr: "
            f"{done.stderr[-CHILD_STDERR_KEPT:]}"
        )
    result: dict[str, Any] = json.loads(lines[-1])
    return result


def drawings_in(folder: Path, count: int) -> list[str]:
    """The first ``count`` DWG and DXF files in ``folder`` and below, by name."""
    found = sorted(
        (p for p in folder.rglob("*") if p.suffix.lower() in (".dwg", ".dxf") and p.is_file()),
        key=lambda p: (p.name.lower(), str(p)),
    )
    if len(found) < count:
        raise SystemExit(f"{count} drawings asked for, {len(found)} in {folder}")
    return [str(p) for p in found[:count]]


def one_start(
    startup: int,
    recent: int,
    switch: int = 0,
    recent_from: Path | None = None,
    recent_list: int = 0,
) -> dict[str, Any]:
    """One start in fresh settings; with ``switch``, the tab switch after it;
    with ``recent_list``, the Recent Files list opened that many times."""
    with tempfile.TemporaryDirectory() as config, tempfile.TemporaryDirectory() as data:
        env = _env(config, data)
        if recent_from is not None:
            paths = drawings_in(recent_from, recent)
        else:
            folder = Path(data) / "recent"
            folder.mkdir()
            paths = [str(tiny_drawing(folder / f"plan-{i:02d}.dxf", 20 + i)) for i in range(recent)]
        _child(["--seed", json.dumps({"startup": startup, "recent": paths})], env, "seed")
        args = ["--child"]
        if recent_list:
            args += ["--recent-list", str(recent_list)]
        if switch:
            big = big_drawing(Path(data) / "lines-100000.dxf")
            args += ["--switch", str(switch), "--drawing", str(big)]
        return _child(args, env)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--runs", type=int, default=5, help="starts to time (5)")
    parser.add_argument("--startup", type=int, choices=(0, 1), default=0)
    parser.add_argument("--recent", type=int, default=12, help="recent drawings (12)")
    parser.add_argument("--switch", type=int, default=0, metavar="CYCLES")
    parser.add_argument("--recent-from", type=Path, metavar="FOLDER")
    parser.add_argument("--recent-list", type=int, default=0, metavar="CYCLES")
    parser.add_argument("--out", type=Path, help="the JSON written")
    # The children's arguments.
    parser.add_argument("--child", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--seed", help=argparse.SUPPRESS)
    parser.add_argument("--drawing", type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    if args.seed is not None or args.child:
        # A child that crashes natively (0xC0000005 on Windows CI, now and
        # then, after printing its marks) prints every thread's Python
        # stack to stderr, which the parent reports.
        faulthandler.enable(all_threads=True)
        # One that hangs (Windows CI, 2026-12-22) says where.
        faulthandler.dump_traceback_later(CHILD_HANG_SECONDS, exit=True)
    if args.seed is not None:
        return seed(json.loads(args.seed))
    if args.child:
        return child(args.switch, args.drawing, args.recent_list)

    starts = [
        one_start(args.startup, args.recent, 0, args.recent_from, args.recent_list)
        for _ in range(args.runs)
    ]
    result: dict[str, Any] = {
        "startup": args.startup,
        "recent": args.recent,
        "platform": os.environ.get("QT_QPA_PLATFORM") or "default",
        "starts": starts,
        "medians": summary(starts),
    }
    if args.recent_list:
        result["recent_list_medians"] = list_summary(starts)
    if args.switch:
        result["switch"] = one_start(0, args.recent, args.switch, args.recent_from)
    text = json.dumps(result)
    if args.out is not None:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text, encoding="utf-8")
    medians = result["medians"]
    print("medians, ms from the launch: " + ", ".join(f"{k} {v}" for k, v in medians.items()))
    if starts:
        print(f"renderer: {starts[0].get('renderer')}")
    if args.recent_list:
        print(json.dumps(result["recent_list_medians"]))
    if args.switch:
        print(json.dumps(switch_summary(result["switch"].get("switch", {}))))
    return 0


def list_summary(starts: list[dict[str, Any]]) -> dict[str, Any]:
    """The Recent Files list's medians, the first opening of each start apart
    from the others."""

    def median(rows: list[dict[str, Any]], key: str) -> float | None:
        values = [r[key] for r in rows if isinstance(r.get(key), (int, float))]
        return round(statistics.median(values), 1) if values else None

    lists = [s.get("recent_list", []) for s in starts]
    first = [opened[0] for opened in lists if opened]
    again = [o for opened in lists for o in opened[1:]]
    return {
        f"{name}_{key}": median(rows, key)
        for name, rows in (("first", first), ("again", again))
        for key in ("call", "shown", "pictures")
    } | {
        "first_pictures_read": sorted({r.get("pictures_read") for r in first}),
        "again_pictures_read": sorted({r.get("pictures_read") for r in again}),
        "rows": sorted({r.get("rows") for opened in lists for r in opened}),
    }


def switch_summary(switch: dict[str, Any]) -> dict[str, Any]:
    """The medians of the tab switch and its checks."""
    to_start = switch.get("to_start", [])
    back = switch.get("back", [])

    def median(rows: list[dict[str, Any]], key: str) -> float | None:
        values = [r[key] for r in rows if isinstance(r.get(key), (int, float))]
        return round(statistics.median(values), 1) if values else None

    return {
        "to_start_call": median(to_start, "call"),
        "to_start_page_paint": median(to_start, "page_paint"),
        "back_call": median(back, "call"),
        "back_first_frame": median(back, "first_frame"),
        "back_without_frame": sum(1 for r in back if r.get("first_frame") is None),
        "back_frames": sorted({len(r.get("frames", [])) for r in back}),
        "docks_same": switch.get("docks_same"),
        "saved_state_same": switch.get("saved_state_same"),
    }


# The children


def seed(values: dict[str, Any]) -> int:
    """Writes STARTUP and the recent lists into the fresh settings."""
    from PySide6.QtCore import QCoreApplication

    from arqstudiocad.application import open_settings
    from arqstudiocad.product import APP_NAME, ORGANIZATION

    QCoreApplication.setApplicationName(APP_NAME)
    QCoreApplication.setOrganizationName(ORGANIZATION)
    settings = open_settings()
    paths, pinned = recent_lists(list(values["recent"]))
    settings.setValue("recent_files", paths)
    settings.setValue("recent_files_pinned", pinned)
    settings.setValue("startup", int(values["startup"]))
    settings.sync()
    print("{}")
    # Ended as the timed child ends: Python's own exit unloads PySide6 too,
    # and on Windows that crashed now and then (0xC0000005) after this line.
    leave()
    return 0


def child(switch: int, drawing: Path | None, recent_list: int = 0) -> int:
    """One start by ``application.run``, with the marks; prints one JSON line."""
    spawn = int(os.environ.get("SPAWN_NS", str(time.time_ns())))

    def since() -> float:
        return round((time.time_ns() - spawn) / 1e6, 2)

    from PySide6 import QtWidgets
    from PySide6.QtCore import QTimer

    from arqstudiocad import application
    from arqstudiocad.ui import main_window
    from arqstudiocad.ui import viewport as viewport_module

    marks: dict[str, Any] = {}
    held: dict[str, Any] = {}
    frames: list[tuple[float, int, int, bool]] = []
    page_paints: list[float] = []
    window_class = main_window.MainWindow

    show = window_class.show

    def shown(self: Any) -> None:
        show(self)
        held["window"] = self
        marks.setdefault("a", since())
        if not hasattr(window_class, "start_up"):
            marks.setdefault("s", marks["a"])

    window_class.show = shown  # type: ignore[method-assign]
    if hasattr(window_class, "start_up"):
        start_up = window_class.start_up

        def started(self: Any) -> None:
            start_up(self)
            marks.setdefault("s", since())

        window_class.start_up = started  # type: ignore[method-assign]
    use = window_class._use_renderer

    def used(self: Any, choice: Any) -> None:
        use(self, choice)
        marks.setdefault("b", since())
        marks.setdefault("renderer", str(choice.backend or choice.reason))

    window_class._use_renderer = used  # type: ignore[method-assign]
    paint = viewport_module.Viewport.paintEvent

    def painted(self: Any, event: Any) -> None:
        # A viewport shown again leaves out the paint before its window is
        # exposed (Viewport._await_expose): no frame. Not in older versions.
        wait = getattr(self, "_expose_wait", None)
        left_out = wait is not None and self.gpu is not None and wait.isActive()
        paint(self, event)
        if left_out:
            return
        frames.append((time.perf_counter(), self.width(), self.height(), self.gpu is not None))
        if "b" in marks:
            marks.setdefault("v", since())
            marks.setdefault("v_gpu", self.gpu is not None)

    viewport_module.Viewport.paintEvent = painted  # type: ignore[method-assign]
    if switch:
        # Before the page is made: a method replaced later is not called.
        from PySide6.QtWidgets import QWidget

        # Not on main before the start page (ADR 0063): imported by name.
        start_page_module = importlib.import_module("arqstudiocad.ui.start_page")

        page_paint = QWidget.paintEvent

        def page_painted(self: Any, event: Any) -> None:
            page_paint(self, event)
            page_paints.append(time.perf_counter())

        start_page_module.StartPage.paintEvent = page_painted

    panel_paints: list[float] = []
    if recent_list:
        from PySide6.QtWidgets import QFrame

        from arqstudiocad.ui import recent_files_panel

        panel_paint = QFrame.paintEvent

        def panel_painted(self: Any, event: Any) -> None:
            panel_paint(self, event)
            panel_paints.append(time.perf_counter())

        recent_files_panel.RecentFilesPanel.paintEvent = panel_painted  # type: ignore[method-assign]

    def finish(result: dict[str, Any]) -> None:
        # The background threads stopped first, as closing the window does
        # (a child leaving with the preview thread running crashed on
        # Windows CI, Python 3.14, from #469 on).
        window = held.get("window")
        for name in ("worker", "graphics_worker", "preview_worker"):
            stop = getattr(getattr(window, name, None), "shutdown", None)
            if callable(stop):
                stop()
        result["threads_at_exit"] = other_threads()
        print(json.dumps(result), flush=True)
        leave()

    def watch(app: Any) -> None:
        begun = time.monotonic()

        def check() -> None:
            window = held.get("window")
            viewports = getattr(window, "viewports", {}) if window is not None else {}
            if "b" in marks and (not viewports or "v" in marks):
                marks.setdefault("settled", time.monotonic())
            late = time.monotonic() - begun > 60
            if late or ("settled" in marks and time.monotonic() - marks["settled"] > 0.5):
                marks.pop("settled", None)
                marks["viewports"] = len(viewports)
                marks["start_page"] = getattr(window, "start_page", None) is not None
                marks["late"] = late
                if recent_list and not late:
                    marks["recent_list"] = open_recent_list(app, window, recent_list, panel_paints)
                if switch and not late:
                    marks["switch"] = tab_switch(app, window, switch, drawing, frames, page_paints)
                finish(marks)

        timer = QTimer(app)
        timer.timeout.connect(check)
        timer.start(5)

    base = QtWidgets.QApplication

    class Timed(base):  # type: ignore[misc,valid-type]
        def exec(self) -> int:
            QTimer.singleShot(0, lambda: marks.setdefault("r", since()))
            watch(self)
            return int(super().exec())

    QtWidgets.QApplication = Timed  # type: ignore[misc]
    sys.argv = sys.argv[:1]
    application.run()
    return 0


def _settle(app: Any, seconds: float) -> None:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        app.processEvents()
        time.sleep(0.002)


def _docks(window: Any) -> dict[str, Any]:
    from PySide6.QtWidgets import QDockWidget

    found = {}
    for dock in window.findChildren(QDockWidget):
        if dock.parent() is window:
            g = dock.geometry()
            found[dock.objectName()] = {
                "visible": dock.isVisible(),
                "floating": dock.isFloating(),
                "area": int(window.dockWidgetArea(dock).value),
                "geometry": [g.x(), g.y(), g.width(), g.height()],
                "pinned": window.auto_hide.is_pinned(dock),
            }
    return found


def open_recent_list(
    app: Any, window: Any, cycles: int, panel_paints: list[float]
) -> list[dict[str, Any]]:
    """The Recent Files list opened ``cycles`` times, closed in between."""
    from PySide6.QtCore import QPoint
    from PySide6.QtGui import QCursor, QGuiApplication

    popup = window.recent_popup
    panel = popup.panel
    readies: list[float] = []
    previews = getattr(window, "previews", None)
    if previews is not None:
        previews.ready.connect(lambda _path: readies.append(time.perf_counter()))
    # Away from the pointer: a row under it would show its larger preview.
    screen = QGuiApplication.primaryScreen().availableGeometry()
    left = QCursor.pos().x() > screen.center().x()
    at = QPoint(screen.left() + 40 if left else screen.right() - 900, screen.top() + 80)
    opened = []
    for _ in range(cycles):
        panel_paints.clear()
        readies.clear()
        t0 = time.perf_counter()
        popup.popup(at)
        t1 = time.perf_counter()
        _settle(app, 1.5)
        opened.append(
            {
                "call": round((t1 - t0) * 1e3, 2),
                "shown": round((panel_paints[0] - t0) * 1e3, 2) if panel_paints else None,
                "pictures": round((readies[-1] - t0) * 1e3, 2) if readies else None,
                "pictures_read": len(readies),
                "rows": len(panel.shown_paths),
            }
        )
        popup.close()
        _settle(app, 0.5)
    return opened


def tab_switch(
    app: Any,
    window: Any,
    cycles: int,
    drawing: Path | None,
    frames: list[tuple[float, int, int, bool]],
    page_paints: list[float],
) -> dict[str, Any]:
    """Start and the drawing in turn, ``cycles`` times, then a close with
    Start in front (ADR 0063 D1)."""
    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QDockWidget, QToolBar

    from arqstudiocad.commands.builtin import open_command
    from arqstudiocad.events import CommandFinished
    from arqstudiocad.ui.workspace_switcher import state_setting

    if drawing is None or getattr(window, "start_page", None) is None:
        return {"error": "no start page in front at start-up"}
    opened: dict[str, bool] = {}
    watch = window.bus.subscribe(
        CommandFinished, lambda e: opened.setdefault("open", True) if e.name == "OPEN" else None
    )
    window.runner.start(open_command(drawing))
    deadline = time.monotonic() + 60
    while "open" not in opened and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.002)
    watch.cancel()
    _settle(app, 1.5)
    document = window.session.active
    if document is None:
        return {"error": "the drawing did not open"}
    viewport = window.viewports[document.id]
    result: dict[str, Any] = {"entities": document.entity_count, "gpu": viewport.gpu is not None}
    # One palette auto-hidden: the first pinned one showing.
    for dock in window.findChildren(QDockWidget):
        showing = dock.parent() is window and dock.isVisible()
        if showing and window.auto_hide.is_pinned(dock) and window.auto_hide.unpin(dock):
            result["unpinned"] = dock.objectName()
            break
    _settle(app, 1.0)
    window.workspaces.save_state()
    before = _docks(window)
    state = bytes(window.saveState().data())
    bar = window.tabs.bar
    start = window.tabs.indexOf(window.start_page)
    space = window.tabs.indexOf(window.model_spaces[document.id])
    kept = window.tabs_strip
    to_start, back = [], []
    for _ in range(cycles):
        page_paints.clear()
        t0 = time.perf_counter()
        bar.setCurrentIndex(start)
        t1 = time.perf_counter()
        _settle(app, 0.4)
        bars = [b for b in window.findChildren(QToolBar) if b.parent() is window and b is not kept]
        to_start.append(
            {
                "call": round((t1 - t0) * 1e3, 2),
                "page_paint": round((page_paints[0] - t0) * 1e3, 2) if page_paints else None,
                "viewport_frames": sum(1 for f in frames if f[0] > t0),
                "bars_hidden": not any(b.isVisible() for b in bars),
                "status_hidden": not window.statusBar().isVisible(),
            }
        )
        count = len(frames)
        t0 = time.perf_counter()
        bar.setCurrentIndex(space)
        t1 = time.perf_counter()
        _settle(app, 0.4)
        after = [f for f in frames[count:] if f[0] - t0 < 0.3]
        back.append(
            {
                "call": round((t1 - t0) * 1e3, 2),
                "first_frame": round((after[0][0] - t0) * 1e3, 2) if after else None,
                "frames": [[round((f[0] - t0) * 1e3, 1), f[1], f[2], f[3]] for f in after],
            }
        )
    result["to_start"] = to_start
    result["back"] = back
    now = _docks(window)
    result["docks_same"] = now == before
    result["docks_changed"] = {
        name: [before.get(name), now.get(name)]
        for name in sorted(set(before) | set(now))
        if before.get(name) != now.get(name)
    }
    result["state_same_after_cycles"] = bytes(window.saveState().data()) == state
    result["gpu_after"] = viewport.gpu is not None
    key = state_setting(window.workspaces.discipline.name, window.workspaces.layout)
    bar.setCurrentIndex(start)
    _settle(app, 0.5)
    file_name = window._settings.fileName()
    window.close()
    _settle(app, 0.5)
    stored = QSettings(file_name, QSettings.Format.IniFormat).value(key)
    saved = bytes(stored.data()) if stored is not None else None
    result["closed"] = not window.isVisible()
    result["saved_state_same"] = saved == state
    return result


if __name__ == "__main__":
    raise SystemExit(main())
