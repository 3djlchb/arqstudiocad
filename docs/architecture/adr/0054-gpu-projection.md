# 0054. The GPU projects the views other than the plan

Date: 2026-12-11 · Status: Proposed (its choices made by the maintainer, 2026-12-11) · Builds on [0030](0030-wireframe-views.md) D3 (Rust projects the views), [0034](0034-gpu-viewport-direct-path.md) D2 (the drawing retained on the GPU) and [0050](0050-model-space-overlays.md) D4 (orbit) · Would amend [0030](0030-wireframe-views.md) D3 for the GPU path only

## Context

ADR 0030 D3 has Rust project each view: the scene keeps every entity's
polylines in space, and a view other than the plan projects them onto the
view's plane in `f64`. ADR 0034 D2 keeps the drawing on the GPU so that
panning and zooming change only uniforms. A view's direction is not a
uniform today. Each orbit step, and each frame of the view cube's turn,
calls `CadView.turn`, which:

1. builds a new projected scene (`Scene::turned`), with a new revision;
2. on the GPU, finds the retained geometry stale, culls the new scene to
   the region around the view, builds its vertices and uploads all of them
   (`Retained::build`, `queue.write_buffer`).

Measured on the reference machine, GT 730 on nouveau
([report](../../testing/reference-machine/2026-12-11/orbit-projection.txt)).
One orbit step of Autodesk's samples, after #386 made the projection
itself cheaper, medians in ms:

| Drawing | Turn (both renderers) | GPU frame after it | CPU frame after it | A step, GPU | A step, CPU |
|---|---|---|---|---|---|
| colorwh.dwg (36,095 SOLIDs) | 15.6 | 36.5 | 25.5 | 52.0 | 41.1 |
| tablet.dwg | 3.1 | 22.3 | 15.9 | 25.4 | 19.3 |
| mechanical_example-imperial.dwg | 0.3 | 16.4 | 8.5 | 16.7 | 8.8 |

Profiled on colorwh.dwg before #386:
- the scene's projection took 31 % of the samples;
- rebuilding the retained vertices took about 30 %;
- uploading them took 7 %.

The GPU's frame after a turn costs more than the CPU's raster, and the
GPU is the slower renderer while orbiting heavy drawings. Yet the same GPU
draws 100,000 retained lines inside a 60 Hz frame (ADR 0034's table),
and its unchanged frame of colorwh.dwg takes 9.8 ms. What it pays for is
the rebuilding, not the drawing.

## Decision

### D1 — In views other than the plan, the GPU keeps the polylines in space

- **What is retained.** The scene's polylines in space (`SpaceItem`), not
  their projection, uploaded once per document revision and again only for
  what a change set touches, as ADR 0034 D2 does in plan.
- **Conics.** Circles, arcs and ellipses in space are flattened in 3D by
  the rasterizer's quarter-pixel rule for a band of zoom, as in plan.
  Orbiting does not change the scale, so it never flattens them again.
- **The plan is unchanged.** Its path, precision and pixels stay as ADR
  0034 left them.

### D2 — The view's direction is a uniform

- The vertex shader projects each vertex with the view's right and up
  axes (`View::axes`), uniforms worked out once a frame in `f64` and
  passed as `f32`.
- An orbit step and a frame of the cube's turn change uniforms and upload
  nothing.

### D3 — Precision: far and near

In plan, precision comes from the region: the geometry kept is the region
around the view, clipped in `f64` and kept relative to the region's
center as `f32` (ADR 0034, notes to D6.1). A view other than the plan
keeps the same idea, in two modes:

- **Far.** The origin is the drawing's center and the whole drawing is
  retained, relative to it, in `f32`. A projection multiplies three such
  coordinates by the axes, so its error is about the drawing's extent
  times 2⁻²². Far mode holds while a pixel is larger than that.
- **Near.** Zoomed in past that, the origin is the region around the view
  and only that region is retained, as `Retained::build` does today. It is
  built again when the view leaves the region or turns by more than a
  bound, not at every step.

A survey drawing seen a million times closer in an isometric view stays
as exact as today, in near mode.

### D4 — What depends on the screen is worked out in the shader

These rules depend on the projected length or direction of a segment, so
the CPU applies them after projecting:

- the one-pixel dot for a segment shorter than a pixel;
- wide strokes, whose width is in pixels;
- a point's cross, whose size is in pixels.

On the GPU, each segment is drawn as one instance carrying both ends. The
shader projects both ends and then applies the same rules the CPU applies
after projecting. Fills (`Shape::Triangle`) project vertex by vertex.

### D5 — Linetypes in the views

Today a pattern is cut along the projected segment, in drawing units of
the plane of view, so the cut depends on the direction. The maintainer
chose (2026-12-11) to cut it along the segment in space instead,
foreshortened with the view, as AutoCAD draws a pattern in the object's
plane:

- the shader cuts it, from each instance's length in space, so entities
  with a pattern are not rebuilt at each step;
- the CPU's trace cuts it the same way, so patterns in the views look
  different from today on both renderers;
- the plan is unchanged: there the segment in space and the projected one
  are the same.

### D6 — The CPU keeps its projection and stays the referee

- The CPU rasterizer keeps projecting with `Scene::turned`. It is the
  fallback (ADR 0013 D5.8), and its orbit already fits the floor better.
- The GPU's offscreen image in a view other than the plan is compared
  with the CPU's.
- Projecting in `f32` instead of `f64` may move an edge by a pixel where
  a coordinate falls on a pixel's boundary. The maintainer chose
  (2026-12-11) that the comparison allow an edge one pixel off, in the
  views only. The CPU keeps projecting in `f64`, and the plan's
  comparison stays exact.

### D7 — The scene's projection while orbiting

The GPU no longer needs the projected scene to draw. The CPU still uses
it for the following, so `Scene::turned` still runs:

- picking, snapping and hovering;
- the box of the view.

Once the GPU projects, the turn itself (15.6 ms on colorwh.dwg) is most of
a step. The maintainer chose (2026-12-11) to build the projected scene
only when it is needed:

- when the orbit or the cube's turn stops;
- when a pick, a snap, a hover or the view's box asks for it.

The GPU's step is then its frame alone. On the CPU path the rasterizer
still needs the projected scene at each step, so it builds the scene as
today.

### D8 — The order of work

Each delivery is its own pull request, measured on the reference machine:

1. Far mode, one-pixel strokes and fills, the shader projecting. Uniforms
   for the view's axes.
2. Dots, wide strokes and points' crosses in the shader (D4).
3. Linetypes cut in space (D5), on both renderers.
4. Near mode, and the projected scene built only when needed (D7).

The goal for delivery 1 is the orbit step on the GPU below the CPU's on
colorwh.dwg and tablet.dwg, on the floor machine. With the projected
scene built only when needed (delivery 4), the goal is the display's rate.

## The maintainer's choices (2026-12-11)

1. **Linetypes in the views:** cut along the segment in space,
   foreshortened with the view, as AutoCAD (D5).
   - Rejected: today's look, cut along the projected segment, which
     rebuilds the entities with a pattern at each step.
2. **The equivalence test in the views:** within one pixel's edge, in the
   views only (D6).
   - Rejected: exact as in plan, which needs the CPU to project in `f32`
     too.
3. **The projected scene while orbiting:** built only when the orbit or
   the cube's turn stops, and when a pick, a snap, a hover or the view's
   box needs it (D7).
   - Rejected: built at each step as today.

## Consequences

- **The GPU keeps a second retained layout** in the views, the polylines
  in space, beside the plan's 2D one.
- **Orbiting and the cube's turn upload nothing** in far mode, so the GPU
  becomes the faster renderer there too.
- **The vertex shader grows.** It handles the projection and the
  screen-space rules of D4. Both are tested against the CPU's trace.
- **Memory.** A segment drawn as one instance carries both ends in space,
  three coordinates each: about 40 bytes, against two 28-byte vertices in
  plan. It is measured on the reference machine with the 100,000-entity
  drawing in delivery 1.
- **The CPU path changes only in the views' linetypes** (D5): patterns
  cut in space, as on the GPU. Nothing changes for the document: no file
  format, API or command changes.
- **Room for later modules.** A perspective camera, the views' shading
  (ADR 0031) and BIM's 3D views (ADR 0014) can build on a view kept as a
  uniform.
