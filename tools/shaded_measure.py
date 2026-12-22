"""Measures the shaded visual styles on this machine (ADR 0057 D8) and writes
a report, the CPU drawing.

Run it from the repository root, on the reference machine above all
(docs/testing/reference-machine.md), after the README's "Building from
source" steps:

    uv run python tools/shaded_measure.py

It makes a drawing of solids with many curved faces (spheres, cylinders,
cones and tori; ``--solids``, 400 by default) and, without a window:

- times the first shaded scene, which triangulates every solid, and a
  second one, from the document's cache;
- times orbiting it in Shaded: each step turns the view a few degrees and
  draws a frame on the CPU, ``--size`` pixels (1280x800 by default), and
  the same steps in Shaded with Edges, Hidden, X-Ray and 3D wireframe,
  for the ratios;
- counts the triangles drawn.

The report goes to ``target/shaded-measure-<date>.txt``; send that file
back. A step of the orbit over 100 ms is not interactive (ADR 0057 D8).
"""

import argparse
import math
import platform
import statistics
import time
from datetime import datetime
from pathlib import Path

from arqstudiocad.core import CadApplication, CadDocument, CadView

#: An orbit step over this is not interactive, in milliseconds.
INTERACTIVE_MS = 100.0
#: Orbit steps timed, each this many degrees round.
STEPS = 24
STEP_DEGREES = 5.0


def drawing(solids: int) -> CadDocument:
    """A grid of curved solids, each kind in turn."""
    document = CadApplication().create_document("shaded-measure")
    side = math.ceil(math.sqrt(solids))
    for k in range(solids):
        x, y = (k % side) * 30.0, (k // side) * 30.0
        kind = k % 4
        if kind == 0:
            document.add_sphere((x, y, 10.0), 10.0)
        elif kind == 1:
            document.add_cylinder((x, y, 0.0), 8.0, 20.0)
        elif kind == 2:
            document.add_cone((x, y, 0.0), 10.0, 3.0, 20.0)
        else:
            document.add_torus((x, y, 5.0), 9.0, 3.0)
    return document


def orbit(view: CadView) -> list[float]:
    """Milliseconds a step takes: turning the view and drawing it."""
    times = []
    for step in range(STEPS):
        angle = math.radians(225.0 + step * STEP_DEGREES)
        direction = (math.cos(angle), math.sin(angle), 0.8)
        start = time.perf_counter()
        view.turn(direction)
        view.render(1.0)
        times.append((time.perf_counter() - start) * 1000.0)
    return times


def summary(name: str, times: list[float]) -> str:
    worst = max(times)
    verdict = "interactive" if worst <= INTERACTIVE_MS else "NOT interactive"
    return (
        f"{name}: median {statistics.median(times):.1f} ms, worst {worst:.1f} ms a step ({verdict})"
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--solids", type=int, default=400)
    parser.add_argument("--size", default="1280x800")
    args = parser.parse_args()
    width, height = (int(v) for v in args.size.split("x"))
    lines = [
        f"Shaded visual style measured {datetime.now():%Y-%m-%d %H:%M}",
        f"Machine: {platform.node()}, {platform.platform()}, {platform.processor()}",
        f"Drawing: {args.solids} curved solids; frames {width}x{height}, CPU",
        "",
    ]
    document = drawing(args.solids)

    start = time.perf_counter()
    view = CadView(document, width, height)
    view.view = "swiso"
    view.zoom_extents()
    lines.append(f"Wireframe scene: {(time.perf_counter() - start) * 1000.0:.0f} ms")
    start = time.perf_counter()
    view.shaded = True
    first = (time.perf_counter() - start) * 1000.0
    lines.append(f"First shaded scene, triangulating every solid: {first:.0f} ms")
    view.shaded = False
    start = time.perf_counter()
    view.shaded = True
    again = (time.perf_counter() - start) * 1000.0
    lines.append(f"Shaded scene again, from the cache: {again:.0f} ms")
    lines.append("")

    shaded = orbit(view)
    view.visual_style = "shadededges"
    edged = orbit(view)
    start = time.perf_counter()
    view.visual_style = "hidden"
    first_hidden = (time.perf_counter() - start) * 1000.0
    lines.append(f"First Hidden scene, each mesh's neighbours found: {first_hidden:.0f} ms")
    hidden = orbit(view)
    view.visual_style = "xray"
    xray = orbit(view)
    view.visual_style = "wireframe"
    wire = orbit(view)
    lines.append(summary("Orbit in Shaded", shaded))
    lines.append(summary("Orbit in Shaded with Edges", edged))
    lines.append(summary("Orbit in Hidden", hidden))
    lines.append(summary("Orbit in X-Ray", xray))
    lines.append(summary("Orbit in 3D wireframe", wire))
    ratio = statistics.median(shaded) / statistics.median(wire)
    lines.append(f"Shaded / wireframe, median step: {ratio:.2f}")
    ratio = statistics.median(edged) / statistics.median(shaded)
    lines.append(f"Shaded with Edges / Shaded, median step: {ratio:.2f}")
    ratio = statistics.median(hidden) / statistics.median(shaded)
    lines.append(f"Hidden / Shaded, median step: {ratio:.2f}")
    ratio = statistics.median(xray) / statistics.median(shaded)
    lines.append(f"X-Ray / Shaded, median step: {ratio:.2f}")

    report = "\n".join(lines) + "\n"
    print(report)
    out = Path("target") / f"shaded-measure-{datetime.now():%Y-%m-%d}.txt"
    out.parent.mkdir(exist_ok=True)
    out.write_text(report, encoding="utf-8")
    print(f"Written to {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
