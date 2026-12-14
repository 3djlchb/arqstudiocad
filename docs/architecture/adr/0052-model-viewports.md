# 0052. Model viewports: tiled viewport configurations (VPORTS)

Date: 2026-12-11 · Status: Proposed (its four choices made by the maintainer, 2026-12-11) · Builds on [0030](0030-wireframe-views.md) D2 (the kept view), [0050](0050-model-space-overlays.md) (the viewport controls; viewport configurations left there for later) and 02.18's grid and snap kept in the drawing's viewport

## Context

Model space shows a drawing in one viewport. AutoCAD can split model space
into tiled viewports, each with its own view: a plan beside an isometric,
say. It offers twelve layouts in the VPORTS dialog and in the ribbon's
View tab ("Model Viewports"), and `-VPORTS` on the command line. The
maintainer tried them in mockup C on the canvas: a fourth bracket after
the visual style, `[▦▾]`, opens the twelve layouts. Choosing one gives
every new viewport the current view and makes the largest active. ADR
0050 left this for later. The maintainer asked for it on 2026-12-11.

A drawing keeps its tiled viewports in the VPORT table:

- every viewport is an entry named `*Active`;
- its corners run from (0, 0), bottom left, to (1, 1);
- it holds its own view (direction, target, center, height, twist), its
  grid and its snap.

The codec reads and writes several `*Active` entries in their order, in
DWG and DXF. Today the core reads only the first, as the drawing's kept
view (ADR 0030 D2) and its grid and snap (02.18). The first `*Active`
entry is taken as the current viewport, as AutoCAD writes it.

## Decision

The maintainer's choices (2026-12-11):

### D1 — In the drawing

A drawing's tiled viewports are its `*Active` entries, as AutoCAD keeps
them.

- A drawing opens with its viewports, here and in AutoCAD or ProgeCAD.
- The current viewport is written first.
- Choosing a layout, joining, activating and each viewport's view are not
  edits, as the kept view is not: no undo step, but saved with the
  drawing. *Amended 2026-12-13 (below): a layout, a join, a view and a
  visual style now modify the drawing, as AutoCAD.*
- A drawing whose viewports do not tile the unit square (gaps, overlaps)
  opens in its current viewport alone. The other entries are kept as they
  were until a layout is chosen.

### D2 — Grid and snap per viewport, as AutoCAD

- Each viewport keeps its own grid and snap.
- The status bar's GRID, SNAP and ISODRAFT, F7, F9, F5 and the Drafting
  Settings window show and set the current viewport's.
- A new viewport takes the current one's grid and snap, with its view.

### D3 — The layouts

AutoCAD's twelve, in its order:

- Single;
- Two: Vertical, Horizontal;
- Three: Right, Left, Above, Below, Vertical, Horizontal;
- Four: Equal, Right, Left.

How a layout is applied:

- **From the bracket and the ribbon**, it replaces every viewport (the
  dialog's "Display").
- **From `-VPORTS`**, it divides the current viewport, as AutoCAD's command
  does.
- Every new viewport takes the current view and its grid and snap. The
  largest becomes current; the first among equals.
- **Join** merges two viewports that share a whole side into one with the
  dominant viewport's view.
- **Single** keeps the current viewport alone, filling model space.

### D4 — The current viewport

- It carries the cube, the navigation bar and the viewport controls
  (ADR 0050) and a highlighted border.
- The others show only the drawing and their grid.
- Outside a command, a click in another viewport only makes it current,
  as in AutoCAD.
- During a command, points and objects are picked in any viewport. The
  viewport clicked becomes current.
- Commands such as ZOOM, -VIEW and 3DORBIT act on the current viewport.

### D5 — Where

- **The fourth bracket of mockup C:** `[▦▾]` after the visual style. It
  opens the twelve layouts, drawn as small pictures, with the current
  layout checked.
- **The ribbon's View tab:** a "Model Viewports" group holds the layouts'
  drop-down and Join, as AutoCAD's.
- **`-VPORTS`:** AutoCAD's SIngle, 2 (Horizontal/Vertical), 3
  (Horizontal/Vertical/Above/Below/Left/Right) and 4, and Join (the
  dominant viewport, then the one to join), each viewport picked by a
  click in it.

Left for later:

- named viewport configurations (Save, Restore, Delete, ?);
- resizing viewports by dragging their borders;
- paper space's viewports (with layouts);
- the dialog.

### D6 — Order of work

Three deliveries, each its own pull request:

1. **The core:** the tiled viewports in the VPORT table. Each viewport's
   kept view and grid and snap, the current one, a layout applied to the
   display or to a viewport, Join and Single. The Python API.
2. **The window:** each drawing's model space as a set of viewports, the
   current one with the controls, a click to make one current, the
   status bar following it, and the fourth bracket. It is measured on the
   development machine, then on the reference machine (several GPU
   surfaces at once).
3. **The commands and the ribbon:** `-VPORTS` and the View tab's Model
   Viewports group.

Delivery 3, as built (the View tab approved on the canvas, 2026-12-11):

- `-VPORTS` offers Join, SIngle, 2 (Vertical by default), 3 (Right by
  default) and 4. 2, 3 and 4 divide the current viewport. During Join a
  click in a viewport that is not current makes it current and picks it
  too, as AutoCAD's; Enter at the dominant one's prompt keeps the
  current one.
- The View tab's Views group holds 3D Views. It opens the current
  viewport's view panel, its bracket's (views, projection, custom
  views), shown again for it each time. The menu bar's View › 3D Views
  keeps the ten presets.
- The Model Viewports group holds Viewports, the twelve layouts of the
  fourth bracket, which replace every viewport (D3), and Join, which
  runs `-VPORTS` Join.
- The ribbon's panels are buttons of their own kind, named `panel:` in
  the workspace data, as the controls are named `control:`.
- A tiled viewport too short for the navigation bar under the cube shows
  it beside the cube (ADR 0050 D4).

## Consequences

- The core gains viewports by identity (the codec's handle) beside the
  current one. What reads "the drawing's view" or "its grid" reads the
  current viewport's, so 02.18 and ADR 0030 keep working unchanged with
  one viewport.
- Each viewport builds its own scene from the same document: memory and
  rebuild time grow with the number shown. Delivery 2 measured four
  viewports against one on the development machine
  ([report](../../testing/tiled-viewports-cost.md)): panning the current
  one costs what one costs, an edit drawn in all four 1.3 to 1.6 times as
  much, and four viewports of 100,000 entities take 180 MB more on the CPU
  path and 402 MB more with the GPU. The reference machine measures it
  next with `tools/gpu_viewport_check.py`. Sharing the scene, or the GPU's
  buffers, between viewports is left for when a measurement asks for it.
- In the window (delivery 2) each drawing's tab holds its viewports. The
  window's view of a drawing for commands is its current viewport's; a
  prompt waiting for a point moves to the viewport made current. Edits,
  the selection and the grips show in every viewport.
- Undo and redo leave the VPORT table as it is (delivery 1). Before,
  undoing any change to a table brought back all the tables, the
  viewports' too, and arq-core set the kept view and the grid again after
  it; with several viewports that would have put one viewport's view into
  another. The handle seed never goes back either, so a viewport made
  after the change undone keeps a handle no one else gets.
- Our AcadRust fork reads a DWG's VPORT table in VPORT_CONTROL's order
  (delivery 1, fork `96a089e`, [report](../../testing/dwg-vport-order.md)):
  it read the records in handle order, so a drawing saved with a newer
  viewport current reopened with another one current. DXF kept the order
  already.
- The order AutoCAD and ProgeCAD give `*Active` entries (the current
  first) is checked in ProgeCAD on the Windows machine. Any difference is
  recorded here. No drawing in the corpus is tiled.

## Amendment: what each viewport shows is kept (maintainer, 2026-12-13)

Each viewport keeps what the user made it show, preset or custom, through
saving, closing and opening again:

- **The view** (direction, center, height) was already kept in each
  viewport's `*Active` entry (D1, ADR 0030 D2).
- **The visual style** is kept there too, as AutoCAD keeps it: the
  handle of the drawing's VISUALSTYLE object of that name (DXF 348), when
  the drawing has one, and the older render mode (DXF 281) always. On
  reading, the object's name wins; a drawing without objects is read by
  its render mode. A style not yet built (ADR 0050 D2) opens as 2D
  Wireframe. That AutoCAD and ProgeCAD open on the style written here is
  still to be checked on a machine that has them.
- **Modified, as AutoCAD:** another view (a zoom, a pan, a preset, a
  named view, an orbit), another visual style, a layout or a join
  modifies the drawing, so closing asks to save it. Still no undo step,
  and undo leaves them. Activating a viewport, the grid and snap, and
  lineweight display stay as they were: they do not modify the drawing.
  Opening a drawing or resizing the window keeps nothing and modifies
  nothing.
- The core counts these changes beside the history (`CadDocument`); a
  save, or a snapshot marked saved, takes the count with it.
