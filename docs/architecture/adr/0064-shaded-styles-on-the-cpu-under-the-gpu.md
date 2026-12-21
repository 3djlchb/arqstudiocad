# 0064. The shaded styles drawn by the CPU, shown by the GPU, where the CPU is faster

Date: 2026-12-20 · Status: Proposed (the maintainer's choices, 2026-12-20) · Milestone 02.20 · Builds on [0034](0034-gpu-viewport-direct-path.md) D5 (choosing the renderer), [0057](0057-visual-styles.md) D4 and D8 (Shaded on both renderers, measured on the floor) and [0013](0013-application-shell.md) D5.8 (the floor)

## Context

ADR 0057 draws the shaded styles on both renderers, with the same
pixels. Automatic (ADR 0034 D5) picks the renderer once, at start-up,
for every style.

On the reference machine's GeForce GT 730 (OpenGL, nouveau), with 400
curved solids at 1280 × 800 in Shaded
(`docs/testing/reference-machine/2026-12-15/gpu-shaded-upload.txt`):

| | GPU | CPU |
|---|---|---|
| An orbit step | 151.9 ms | 108.0 ms |
| A frame with nothing changed | 88.2 ms | the image kept; only the overlay painted |

With the GPU, a frame with nothing changed still draws the whole scene
again. Every move of the cursor (the crosshair, the snap markers) is
such a frame: on that card each one costs 88 ms in Shaded. The CPU keeps
its image and paints only the overlay over it.

So on such a card the GPU is the right renderer for the wireframe styles
(16.8 ms panning against the CPU's 44.1, ADR 0007's release gate) and
the wrong one for the shaded styles. A faster card is the other way
round. No fixed rule tells them apart.

## Decision

### D1 — The CPU's image shown by the GPU

When a viewport that the GPU presents shows a shaded style and the CPU
shades faster (D2):
- the CPU paints the drawing, the grid under it, as it does without a
  GPU;
- the GPU uploads that image as a texture, only when it changed, and
  draws it with the overlay over it, as it draws the overlay over its own
  drawing.

The viewport keeps its window and its swapchain: changing style creates
or destroys nothing on the card. The nouveau driver has frozen the
reference machine before (2026-12-11), and NVIDIA's driver crashes when a
swapchain outlives its window (`Viewport._watch_surface`). A frame with
nothing changed uploads nothing and draws one textured triangle.

The wireframe styles stay on the GPU, as before. Without a GPU, nothing
changes.

### D2 — Measured once per card and driver, and kept

Automatic does not guess from the card's name. The first time a shaded
style is shown with a graphics card, a child process (as ADR 0007's
probe) times the card and the CPU on a fixed shaded scene:
- the GPU: drawing the scene, the geometry already uploaded, read back;
- the CPU: painting the same scene.

If the CPU is faster, the shaded styles are drawn as D1 says. The
answer is kept in the settings by backend, card and driver version, so
it is measured once. A new driver measures again. Until the answer
comes, the GPU shades, as today.

The child process cannot freeze or end the application. If it fails, the
GPU shades, and it is measured again at the next start.

### D3 — Chosen by the user

Options › Graphics gets a setting for the shaded styles: Automatic (D2),
the graphics card, or the CPU. Until it is built, the environment
variable `ARQ_SHADED_ON` (`gpu` or `cpu`) forces either, for testing.

## Deliveries

1. D1, D2 and the variable, measured on the reference machine.
2. D3's control in Options › Graphics (the interface's).

## Consequences

- On a card like the GT 730, Shaded moves the cursor as smoothly as
  wireframe, and an orbit step costs what the CPU's does.
- The image crosses to the card once per changed frame: at 1280 × 800,
  4 MB. That is measured with delivery 1.
- The shaded styles still have one formula and one set of pixels (ADR
  0057 D5): the CPU's image is the CPU's, and the GPU-against-CPU tests
  still compare the GPU's own shading.
- The fixed scene and its threshold are kept in one place. A setting
  measured on one driver version is not trusted on another.
