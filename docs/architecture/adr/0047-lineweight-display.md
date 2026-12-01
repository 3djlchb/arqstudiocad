# 0047. Lineweights shown in the viewport

Date: 2026-11-29 · Status: Accepted (2026-11-29, PR #287) · Phase 02 (02.14), ahead of 03.6

## Context

Every entity and layer keeps a lineweight, read and written in DWG and
DXF (ADR 0002): `ByLayer`, `ByBlock`, `Default`, or a value from 0.00 to
2.11 mm. The layer manager edits a layer's lineweight (#274), and Properties
and MATCHPROP show an entity's. The viewport ignores all of it and draws
every stroke one pixel wide (checked 2026-11-29). #274 left the viewport's
side as follow-up work, and the maintainer asked for it on 2026-11-29: as
AutoCAD shows lineweights, with this record approved first.

AutoCAD's behavior, from its public help (Lineweight Settings dialog box,
AutoCAD 2021-2026):

- **LWDISPLAY**, a drawing variable kept in the file, off by default,
  switches the display of lineweights on and off (the status bar's
  Show/Hide Lineweight).
- **Model space** shows lineweights in pixels, in proportion to the width
  they plot at. **Adjust Display Scale** (a user setting) scales them on the
  Model tab only.
- **LWDEFAULT**, a user setting, is the width of `Default`: 0.25 mm at
  first. A lineweight of 0 shows one pixel wide.
- Lineweights wider than a pixel slow regeneration, which AutoCAD's help
  says plainly.

Autodesk does not publish the pixels a lineweight takes at each display
scale; the rule below is ours.

The engine keeps LWDISPLAY in the header (`lineweight_display`, false by
default) and each lineweight as `ByLayer`, `ByBlock`, `Default` or a value
in hundredths of a millimetre.

ADR 0013 D5.8 asks the CPU and the GPU to draw the same picture. ADR 0038
D3 draws every fill before every stroke on both.

## Decision

### D1 — Shown or not: LWDISPLAY

- LWDISPLAY is the drawing's, as AutoCAD keeps it: read from the file,
  written back, off in a new drawing.
- The status bar shows a toggle, Show/Hide Lineweight, as AutoCAD's.
  Typing `LWDISPLAY` with 0 or 1 sets it too.
- Changing it changes the view, not the drawing: it is not an undo step,
  and does not by itself mark the drawing modified. It is saved with the
  drawing the next time the drawing is saved (as a view kept in it, ADR
  0030 D2).
- Off, every stroke is drawn one pixel wide, as today.

### D2 — Which lineweight an entity is drawn with

The effective lineweight, resolved in `arq-document` as the color and the
linetype are:

- `ByLayer`: its layer's; a layer's `Default` is LWDEFAULT.
- `ByBlock`: the block reference's, inside a block; at the top level, as
  `Default`.
- `Default`: LWDEFAULT.
- A value: that many millimetres.

LWDEFAULT and the display scale are user settings, kept with the
application's other settings (ADR 0029 D5), not in the drawing:

- Options › Display › Lineweight: the default lineweight (0.25 mm) and the
  display scale in model space (100 %, from 25 % to 400 %);
- the Lineweight section that ADR 0029 kept hidden is shown.

### D3 — How wide, in pixels

`width_px = max(1, round(mm × 96 / 25.4 × scale × device_pixel_ratio))`:
the width a lineweight would have on a 96-dpi screen, scaled by the display
scale, in physical pixels. At 100 % and a ratio of 1:

| Lineweight (AutoCAD's values) | 0.00–0.35 mm | 0.40–0.60 mm | 0.70–0.90 mm | 1.00–1.06 mm | 1.20–1.40 mm | 1.58 mm | 2.00–2.11 mm |
|---|---|---|---|---|---|---|---|
| Pixels | 1 | 2 | 3 | 4 | 5 | 6 | 8 |

A one-pixel width draws as today's hairline. The rule is ours, as
Autodesk's is not published; it can be tuned without changing D4.

### D4 — Drawing a wide stroke, on the CPU and the GPU alike

- **What:** a segment wider than one pixel is a quadrilateral, the
  segment's own length plus half the width at each end (square ends), so
  the chords of an arc and the segments of a polyline meet without gaps.
  It is built in screen pixels from the segment the trace already clips
  (ADR 0013 D5.8), never from world-space offsets, so a stroke keeps its
  width at any zoom.
- **Order:** fills, then wide strokes, then one-pixel strokes. A thin line
  crossing a thick one stays on top of it. This is not AutoCAD's draw
  order; as ADR 0038 D3, it is one rule for both paths.
- **CPU:** the trace's sink fills each quadrilateral without antialiasing,
  pixel centers deciding, as its triangles (ADR 0038 D3).
- **GPU:** the retained geometry keeps them as triangles in their own list,
  drawn after the fills and before the lines. Their width is in screen
  pixels, so the list is rebuilt when the zoom leaves the band the region
  was built for (as arcs are flattened now).
- **Linetypes:** a dashed wide stroke is drawn dash by dash, each dash a
  quadrilateral (#283's pattern traversal). A complex linetype's shapes and
  text stay one pixel wide, as AutoCAD draws them.
- **One pixel always:** a point's cross and a placeholder's dashed outline
  (found in delivery 2, 2026-11-29).
- **Pixels:** the CPU and GPU tests compare the two pictures, wide strokes
  included.

### D5 — Left for later

- Paper space and layouts, where lineweights show at their plotted width
  rather than in pixels.
- Lineweight units (LWUNITS, inches) in the dialogs: millimetres only.
- Round ends and joins: square ends only.
- A wide polyline's band (ADR 0038) is its width, not its lineweight: its
  edges stay one pixel wide.
- The overlays (selection highlight, grips, previews) stay one pixel wide.

## Consequences

- Drawings from AutoCAD look as their authors set them, when LWDISPLAY is
  on, as it is in many architectural drawings.
- Wide strokes cost more to draw: a quadrilateral in place of a hairline,
  and on the GPU a rebuild when the zoom leaves its band. Measured on the
  reference machine before acceptance, with LWDISPLAY on and off; off must
  stay within 5 % of today.
- Three deliveries, each with its tests and pixel comparisons:
  1. the document: the effective lineweight (D2) and LWDISPLAY read,
     written and set (D1);
  2. the renderers: wide strokes on the CPU and the GPU (D3, D4);
  3. the application: the status bar toggle, the `LWDISPLAY` command and
     the Options section (D1, D2).
- Milestone 03.6 ("linetypes, lineweights, layouts") keeps its
  cross-version fidelity work; this record covers only showing them.
