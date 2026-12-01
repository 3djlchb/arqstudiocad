# 0048. Transparency shown in the viewport

Date: 2026-11-30 · Status: Accepted (2026-11-30, PR #291; D3 amended 2026-12-01) · Phase 02 (02.14), ahead of 03.6

## Context

Every entity and layer keeps a transparency, read and written in DWG and
DXF (ADR 0002): `ByLayer`, `ByBlock`, or an amount from 0 % (opaque)
upward. The layer manager edits a layer's transparency from 0 to 90 %
(#275), and MATCHPROP copies an entity's; Properties does not show it
yet. The viewport ignores all of it and draws every entity opaque (checked
2026-11-30). #275 left the viewport's side as follow-up work, and the
maintainer asked for it on 2026-11-30: as AutoCAD shows transparency, with
this record approved first, as ADR 0047 did for lineweights.

AutoCAD's behavior, from its public help (TRANSPARENCYDISPLAY system
variable; Transparency status bar button; AutoCAD 2015-2026):

- **TRANSPARENCYDISPLAY** switches the display of object transparency on
  (1, the initial value) and off (0). It is a user setting, kept in the
  registry, not in the drawing.
- The status bar's **Transparency** button shows and sets it. It has no
  shortcut key.
- An object's and a layer's transparency go from 0 to 90 %.
- Transparency when plotting is a separate setting, in Plot and Page Setup.

The engine keeps each transparency as `ByLayer`, `ByBlock` or an explicit
amount from 0 (opaque) to 255 (fully transparent); a layer's own is always
explicit.

ADR 0013 D5.8 asks the CPU and the GPU to draw the same picture. ADR 0038
D3 draws every fill before every stroke, and ADR 0047 D4 puts the wide
strokes between them, on both.

## Decision

### D1 — Shown or not: TRANSPARENCYDISPLAY

- TRANSPARENCYDISPLAY is the user's, as AutoCAD keeps it: kept with the
  application's other settings (ADR 0029 D5), on at first, the same for
  every open drawing. It is never read from or written to a drawing.
- The status bar shows a toggle, Show/Hide Transparency, as AutoCAD's.
  Typing `TRANSPARENCYDISPLAY` with 0 or 1 sets it too.
- Changing it changes the view, not the drawing: it is not an undo step
  and does not mark any drawing modified.
- Off, every entity is drawn opaque, as today.

### D2 — Which transparency an entity is drawn with

The effective transparency, resolved in `arq-document` as the color, the
linetype and the lineweight are:

- `ByLayer`: its layer's.
- `ByBlock`: the block reference's, inside a block; at the top level,
  opaque.
- An amount: that amount.

Each is shown as a percentage from 0 to 90: an amount read from a file
above 90 % is drawn at 90 %, and kept as read. An entity inside a block
takes one transparency, its own resolved as above; the reference's is not
multiplied into it.

### D3 — How it is drawn, on the CPU and the GPU alike

- **Blending:** an entity at `t` % is drawn with an opacity
  `a = 1 − t / 100`; each pixel it covers becomes
  `a × its color + (1 − a) × the pixel under it` (source-over), over the
  background and whatever was drawn before it.
- **What:** its strokes (one pixel and wide), fills (ADR 0038), points,
  placeholders, and a linetype's shapes and text all blend with it.
- **Order:** unchanged, fills, then wide strokes, then one-pixel strokes
  (ADR 0047 D4), each pass in the drawing's order.
- **Each entity once a pixel** (amended in delivery 2, maintainer,
  2026-12-01): an entity blends each pixel once in each of its colors,
  however many of its fills and strokes cover it. Its joints (a
  polyline's vertices, an arc's chords, a wide stroke's square ends), its
  own crossings and its strokes over its own fills are no darker, as
  AutoCAD composes each object on its own. Two entities over each other
  blend twice. This record first left crossings darker and only the
  joints once; delivery 2 found that keeping the joints once takes the
  same per-pixel marks that keep the whole entity once, at no more cost,
  and the maintainer chose the whole entity.
- **CPU:** the trace's sink blends each pixel as it writes it, in 8 bits
  per channel. While something translucent is in view, each pixel keeps
  the entity and color that last painted it, the color under them and
  their coverage so far: a further covering by the same entity in the
  same color blends again from what was under it, its coverage added,
  never over itself.
- **GPU:** the pipelines that draw the retained geometry blend
  source-over; each vertex carries its color's opacity and its run's key,
  one for an entity in one color. While something translucent is in
  view, the key is written as the fragment's depth, exact below 2^24, and
  a fragment is drawn only where the depth is not its own key. The
  overlay follows in a pass of its own, without depth.
- **Pixels:** the comparisons between the paths tolerate two steps per
  channel where a pixel was blended, as the two round differently;
  opaque pixels stay exact. A drawing with nothing translucent in view,
  or with transparency not shown, is drawn as before, its pixels the
  same.
- **Overlays** (selection highlight, grips, previews, the cursor) stay
  opaque, drawn over the blended picture.

### D4 — Left for later

- Plotting with transparency, and transparency in paper space and
  layouts (a viewport's layer override, VPLAYER).
- Raster images' own transparency (IMAGE), until the viewport draws them.
- Setting the current transparency for new objects (CETRANSPARENCY), and
  showing and editing an entity's own in Properties.

## Consequences

- Drawings from AutoCAD look as their authors set them, hatches and
  backgrounds behind the lines as intended, with transparency on as it is
  by default.
- Blending costs a read of each pixel drawn on the CPU and a blend state on
  the GPU. Measured on the reference machine before acceptance, with
  TRANSPARENCYDISPLAY on and off, and with drawings without transparency;
  off, and a drawing without any, must stay within 5 % of today.
- Three deliveries, each with its tests and pixel comparisons:
  1. the document: the effective transparency of each entity and of a
     block's contents (D2);
  2. the renderers: blending on the CPU and the GPU (D3);
  3. the application: the setting, the status bar toggle and the
     `TRANSPARENCYDISPLAY` command (D1).
- Milestone 03.6 ("linetypes, lineweights, layouts") keeps its
  cross-version fidelity work; this record covers only showing
  transparency.
