# Tiled viewports: what four cost against one

Measured on 2026-12-11 for delivery 2 of
[ADR 0052](../architecture/adr/0052-model-viewports.md), on the development
machine (Ryzen 9 5900X, RTX 3070 Ti, Linux, X11, a 120 Hz screen), which is
not the reference machine
([reference machine](reference-machine.md)). The reference machine runs the
same tool next; its rows go in that table.

Each tiled viewport is a `Viewport` of its own: its own render scene built
from the same document, and with the GPU, its own surface.

## With `tools/gpu_viewport_check.py`

The tool's generated drawing of 100,000 lines, circles and arcs, in a
1,200 × 650 window. One viewport, then four equal ones in the same window:

| Path | One: pan | Four: pan the current | Four: all drawn again | Memory, four over one |
|---|---|---|---|---|
| Vulkan, RTX 3070 Ti | 8.3 ms | 8.3 ms | 8.3 ms (p95 9.0) | +402 MB |
| CPU | 8.3 ms | 4.1 ms | 19.8 ms (p95 24.3) | +180 MB |

- With the GPU every frame here waits for the screen's refresh (8.3 ms at
  120 Hz), so these times cannot show what the GPU's own work costs: the
  reference machine's can.
- Working, only the current viewport is drawn again as it is panned or
  zoomed; all four are drawn again after an edit. On the CPU each
  viewport's frame is smaller, so panning the current one of four costs
  less than panning one alone.
- Memory grows with each viewport: every one builds its own scene, and with
  the GPU its own buffers. A shared scene for viewports of the same view,
  or buffers shared between surfaces, would lower it; neither is built.

## In the application

100,000 lines in a 1,280 × 800 window, the CPU path, medians of five, in
three runs:

| | One viewport | Four | Ratio |
|---|---|---|---|
| Every viewport drawn | 5.7–6.4 ms | 23.2–23.3 ms | 3.7–4.1 |
| An edit, then every viewport drawn | 39–48 ms | 63–64 ms | 1.3–1.6 |
| Applying the layout and drawing the four | | 152–163 ms | |
| Memory, four over one | | +130 MB | |

With Vulkan, zooming every viewport of four took the screen's refresh as one
did, in six runs of six (ratios 0.97–1.01). In two of six earlier runs, all
four drawn together took 128 ms a frame; it did not come back in the next
nine runs, and the current viewport alone never did. Watch for it on the
reference machine.
