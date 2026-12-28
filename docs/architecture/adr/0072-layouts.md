# 0072. Layouts

Date: 2026-12-27 · Status: Accepted (the maintainer accepted P1 to P7 as proposed on 2026-12-27, on an interactive mockup; see "What was decided") · Milestone 04.5 · Builds on [0002](0002-dwg-native-format.md) (layouts are block records), [0034](0034-gpu-viewport-direct-path.md) (the drawing retained on the GPU), [0047](0047-lineweight-display.md) D5 (lineweights at their plotted width left for here), [0052](0052-model-viewports.md) (model space's viewports), [0053](0053-drawing-units.md) (the drawing's units), [0056](0056-parametric-engine-in-the-document.md) and [0059](0059-dimensions.md) (links through a viewport left for here), [0071](0071-color-selector.md) D4 (how colors plot)

## Context

A layout is a sheet of paper. It has a size, a frame, a title block, and
viewports: windows that show model space at a scale. It is what an architect
hands over. Plotting to PDF (04.6) plots layouts, and annotation scales
(04.12) are chosen in their viewports.

### What ours has today

- **The codec reads and writes layouts**: the sheet and its page setup, the
  viewports with their view, clipping boundary and frozen layers, and the
  named page setups. `add_layout` makes a new one.
- **The application shows none of it.** The document lists and draws only
  model space (`model_space_entities`). A viewport draws nothing. There are
  no layout tabs, and no LAYOUT, MVIEW or PAGESETUP.
- **What is on a sheet is kept**, and some of the core already tells it from
  model space: the budget leaves it out (ADR 0028), and a dimension linked
  through a viewport is kept as read (ADR 0056).

### What the drawings hold

A read-only probe of 22 drawings: 17 of Autodesk's samples and 5 of the
maintainer's (ADR 0045 D4, never copied; only counts are given here).

| | Autodesk's | The maintainer's |
|---|---|---|
| Layouts, without Model | 30 | 14 |
| Viewports in them, without each sheet's own | 31 | 13 |
| Sheets with one viewport / with more | 20 / 4 | 11 / 1 |
| Viewports locked | 16 | 4 |
| With layers frozen in the viewport | 6 | 0 |
| Clipped to a shape | 2 | 1 |
| Shaded | 4, all in perspective | 2 |
| Sheets with objects drawn on the paper | 11 | 3 |
| Sheets with a plot style table (`.ctb`) | 13 | 10 |
| Sheets with no paper size | 4 | 2 |
| Named page setups | 2 | 0 |

- **The maintainer's sheets are ISO**, A1 most of all, with one viewport
  each.
- **Seven of the 22 were saved with a layout in front** (TILEMODE off).
- **A sheet's own viewport is its first**, in all 38 sheets that have any.
  Neither of the other two signs can be trusted: the viewport the layout
  names is the one last active (another in 5 sheets), and number 1 is not
  always the first (in 1).
- **The scale kept is a bare number**, paper units per model unit. In a
  drawing in metres on paper in millimetres, 10 is 1:100.
- **The sheet's limits say where its paper is**, in all 48 sheets with a
  paper size of the 24 drawings read for delivery 1. The page setup is not
  enough: when the extents or a window are plotted, the paper is placed by
  them, and three of ProgeCAD's sheets say they are turned and are not.
- **The units a drawing declares can be wrong.** One of the maintainer's is
  drawn in metres and declares millimetres: its 1:200 would be read as 5:1.

### How AutoCAD and ProgeCAD do it

The maintainer asked for both to be the reference, and for their two flows
to become one (2026-12-27). AutoCAD was studied in Autodesk's published help
(2016 to 2025), ProgeCAD 2026 in the help and the ribbon file it installs.
Neither program was run for this.

| Step | AutoCAD | ProgeCAD | Ours |
|---|---|---|---|
| Choosing a sheet | Tabs at the foot, a list of them | The same; Ctrl+PgUp and Ctrl+PgDn | Tabs, and a list button |
| Making one | **+**, at once | New, with a default name; it comes with a viewport | **+**, at once, with a viewport |
| From a template | The tabs' menu | The ribbon and the tabs' menu | Both, with a picture of each |
| Making a viewport | New View: frame it in the model, choose its scale, place it on the sheet. Also by corners, polygon or object | By corners, polygon or object; one to four at once | All of them, in one ribbon group |
| Its scale | A grip on the viewport, the status bar | Properties, a custom scale | Grip, ribbon, status bar and Properties |
| Its lock | A New View is left locked; menu, ribbon, status bar | Lock and unlock, Properties | Choosing a scale locks it; one button |
| Working inside | Double click in, double click out | The same, and MODEL / PAPER | The same |
| Maximizing | VPMAX, status bar | VPMAX, ribbon, status bar | Ribbon, status bar, right-click menu |
| Its layers | A column in the layer manager | Commands to freeze or isolate | A column in the Layers palette |

ProgeCAD's commands to clip, synchronize, align and rotate viewports, and to
export a layout to model space, are left for later.

## Decision

The points marked **(P1)** to **(P7)** were tried by the maintainer on an
interactive mockup, and accepted as proposed (2026-12-27).

### D1 — In the drawing, as AutoCAD keeps it

- Layouts, viewports and page setups are the file's own objects. There is
  nothing beside the file, so AutoCAD and ProgeCAD open the same sheets.
- **Undo.** Making, renaming, copying, deleting and reordering layouts,
  their page, and everything about a viewport that changes what is plotted
  (place, size, scale, view, layers, lock) are edits, with their undo step.
- **Which tab is in front** and the sheet's own zoom are not edits. They are
  saved with the drawing, as model space's views are (ADR 0052). A drawing
  opens on the tab it was saved on.
- **A sheet's own viewport** is its first one. It is never listed, picked or
  deleted.
- **What is not understood is kept as read:** a printer's name, its
  settings, the named page setups.

### D2 — The tabs (P1)

- **A strip at the foot of the drawing**, over the command window: Model
  first, then the layouts in their order, and a **+**.
- A double click renames; dragging reorders; the right-click menu has New,
  From Template, Duplicate, Rename, Delete, Page Setup, the previous tab and
  Model.
- A button at the left lists them all, for when they do not fit.
- Each open drawing has its own strip. The document tabs above stay as they
  are.
- **In the ribbon, a Layout tab** while a layout is in front, as the Table
  Editor's: New and Page Setup; the ways of making a viewport; and scale,
  lock, content shown and maximize for the one chosen. In model space it is
  not there.

### D3 — The sheet

- **The paper is drawn at its size**, with its edge, and a dashed line at
  the margins, on a neutral background. Both can be turned off in Options.
- **Colors as on paper:** white paper, and color 7 black.
- **Lineweights at their real width** on the paper, growing with the zoom.
  LWDISPLAY still turns them on and off, one for the whole drawing: that is
  how the file keeps it (corrected with delivery 2; it said for each space).
- **Linetypes** as PSLTSCALE says: with 1, the same dashes at every scale.
- **A layout with no paper size** opens on the paper of the settings, A4 at
  first, lying down and with margins of 5 mm. Nothing is written until the
  user sets its page.

### D4 — Viewports

- **New View**, AutoCAD's: the model is shown whole, two corners frame what
  is wanted (again, if they were wrong), Enter goes back to the sheet, a
  right click gives the scales, and a click places it. It is MVIEW's New.
- **MVIEW** also makes them by two corners; one, two, three or four at once
  (ADR 0052's arrangements); from a closed object; or by a polygon.
- **They are objects.** They are selected, moved, copied and erased as the
  others, with grips at their corners, one at the centre that moves them and a
  triangle that opens the scales, and Properties shows their scale,
  view, visual style, lock and layer. The border is drawn in its layer, and
  is not plotted when the layer is not.
- **Stretching the frame keeps the scale:** it shows more or less of the
  model.
- **Entering one:** a double click inside, or MSPACE. Its border thickens,
  and commands act on the model through it. A double click outside, or
  PSPACE, comes back to the paper. The status bar says PAPER or MODEL and
  changes it with a click.
- **Maximize** fills the drawing area with one viewport, to work in the
  model, and restoring it gives back its scale and centre (VPMAX, VPMIN).
- **Locked,** a zoom inside it moves the sheet, not the view.
- **Lock (P2):** choosing a scale locks the viewport, so that a turn of the
  wheel does not spoil it. AutoCAD does so with its New View only. A click on
  the padlock, in the status bar or in the viewport, unlocks it.
- **What cannot be drawn yet** in a viewport, such as perspective until
  ours has it, is said inside it. It is never blank without a word, and it is
  kept as read.

### D5 — The scale

- **Said as architects say it: 1:100**, from the paper's unit and the
  model's (INSUNITS). Never the bare number.
- **A list** in the status bar, Properties and the viewport's menu, from 1:1
  to 1:5000, with the ones in use marked, and any other typed (`1:75`, or a
  factor). In an imperial drawing, the architectural ones (1/4" = 1'-0").
- **A viewport whose scale is not a round one** says so (`≈1:98`) and offers
  the nearest that fits.
- **When the units do not fit (P3).** With no units, or when a building
  would come out larger than life (5:1), the application asks once what a
  unit is: millimetres, centimetres, metres, feet or inches. The
  answer is used for the scales alone and kept in the drawing, in a record
  of our own. INSUNITS is not touched, since it would change the size of the
  blocks inserted later. The same window offers to correct it with UNITS.
  Since ADR 0073 (D10) hatches, patterns and new sheets go by it too.
- **In the file** the scale is only the viewport's height and its view's, so
  every program reads it the same. The annotation scale goes with 04.12.

### D6 — A new layout (P4)

- **The + makes it at once**, as both programs do, on the paper of the
  settings and named by default. It comes with one viewport, as
  ProgeCAD's, at the largest usual scale at which the drawing fits.
- **From Template** opens a window with a picture of each: ours, or the
  layouts of a drawing. Its paper, viewports and title block come with it.
- Everything it makes is one undo step.
- **LAYOUT** on the command line has AutoCAD's options: Copy, Delete, New,
  Rename, Set, Template, Saveas and `?`.
- **Page Setup** (PAGESETUP; a manager since [ADR 0074](0074-plotting-to-pdf.md)
  D11) changes the paper (A0 to A4, ANSI, ARCH or a
  size of one's own), its orientation and margins; the sheet behind changes
  as they are chosen, and Cancel leaves it as it was. The
  printer and the plot style table are shown as read, and changed with 04.6.

### D7 — Title blocks (P5)

- **A title block is a block**, on the paper at 1:1, and it comes with the
  template, as in both programs.
- **Ours,** drawn by us for A0 to A4, metric, with their frame and folding
  marks. None is copied from another program.
- **Their data are attributes,** and attributes are 04.10. Until then
  they come with texts that are edited one by one, and the same
  blocks get attributes with 04.10.
- An office's own title block is used by inserting it, or by saving a
  drawing with it as a template.

### D8 — Layers in each viewport (P6)

- **A column in the Layers palette**, shown while a viewport is active:
  frozen in this viewport. VPLAYER does the same on the command line.
- **A layer's color, linetype, lineweight and transparency in one viewport**
  are honoured when a drawing has them, and kept. Changing them comes later.

### D9 — Every command knows its space

- The core has the notion of the **current space**: model space or a layout.
  Making, selecting, picking, snapping and erasing act on it. No command
  asks Qt, or the tab, where it is.
- Selections never mix spaces. Changing tab clears the selection.
- What is counted stays as it is: the budget and block tables count model
  space (ADR 0028).

### D10 — Drawn in Rust, once

- `arq-render` gains the scene of a sheet: its own objects, and for each
  viewport the model's scene, placed, scaled and clipped.
- **Model space's scene is shared** by the viewports that see it alike: from
  the same direction, in the same visual style and with the same layers.
  Those that differ have one each (corrected with delivery 2: filtering one
  scene would test every object against each viewport's layers in every
  frame, on the CPU and the GPU, for the 6 sheets in 44 that freeze any).
- **The CPU and the GPU draw the same**, tested as today. A viewport clipped
  to a shape is clipped on both.
- **One surface for the whole sheet**, unlike the tiled viewports, which
  have one each (ADR 0052).
- **The same scene is what 04.6 plots.** Plotting adds colors by the plot
  style table and the PDF file, not another way of drawing.
- No new library.

## Deliveries

Each its own pull request, with its tests. Reading comes before making, as
with hatches.

1. **The core reads them:** layouts, their page and viewports, and the
   tab in front. The Python API. Done (2026-12-27).
2. **They are seen (P7):** the tabs, the sheet, its viewports at their
   scale, clipped and with their layers, on the CPU and the GPU. Nothing is
   drawn on a sheet yet. Done (2026-12-27); measured below.
3. **Working on the sheet:** drawing and editing on the paper, entering a
   viewport, PAPER and MODEL. Done (2026-12-27); how, below.
4. **Viewports made and changed:** MVIEW, scale, lock, grips, Properties.
   Done (2026-12-27); how, below.
5. **Layouts made and changed:** the +, LAYOUT, PAGESETUP, the tabs' menu,
   and templates. Done (2026-12-27); how, below.
6. **Layers in each viewport,** and viewports from an object or a polygon.
   Done (2026-12-27); how, below.
7. **Our title blocks,** in templates of ours. Done (2026-12-27); how, below.

Left for later:

- plotting, plot style tables and printers (04.6);
- attributes in title blocks (04.10), and annotation scales (04.12);
- dimensions on the paper that measure the model through a viewport. They
  come after delivery 4, with an amendment to ADR 0059;
- moving objects from one space to the other (CHSPACE);
- sheet sets, and views, sections and elevations made from the model
  (phase 04's associative views, with an ADR of their own);
- making named page setups;
- clipping an existing viewport, synchronizing, aligning and rotating them,
  and exporting a layout to model space.

### Delivery 2, measured

On the development machine (Ryzen 9 5900X, RTX 3070 Ti, Windows 11), with
`tools/gpu_viewport_check.py --entities 30000`: the drawing panned, seen
whole, in a window of 1200 by 650. Medians, in milliseconds.

| | Model space | A sheet, one viewport | Four alike |
|---|---|---|---|
| CPU | 7.9 | 8.7 (1.10) | 9.4 (1.19) |
| DirectX 12 and Vulkan | 8.3 | 8.3 | 8.3 |

The card's are the screen's own rhythm, 120 a second: a sheet does not miss
one. A sheet behind another tab is brought up to date when it comes back, not
with every change.

Start-up with a new drawing, with `tools/startup_marks.py --startup 1`,
offscreen, on the CPU, twelve starts of each version in turn: the first frame
at 636 ms, 633 before (1.00). The reference machine
[measured it on 2026-12-27](../../testing/reference-machine/2026-12-27/layouts.txt).

### Delivery 3, how it works

- **The current space is the core's.** It is the paper of the layout in
  front, or model space: in its tab, or through the viewport entered. What
  is made goes there, and objects are picked, snapped to and cut by others
  only there. Which viewport is entered is not saved: a sheet comes back to
  the front on its paper.
- **What a viewport freezes is not found through it,** nor what lies outside
  its edge. A window of selection ends at the edge.
- **Zooming and panning through a viewport is an edit**, "ZOOM", for it
  changes the drawing's scale: one undo step while nothing else is done
  between. Made while a command runs, it is a step of its own before the
  command's, so cancelling the command leaves the view where it was put. In
  one locked, the sheet moves, which is no edit.
- **A viewport off or in perspective is not entered:** nothing of the model
  is seen in it.
- **Model's tab alone** has the tiled viewports, the views, the visual
  styles, the orbit, the grid and the snap to it: their commands say so on a
  sheet (`-VPORTS`, `-VIEW`, `PLAN`, `VSCURRENT`, `SHADEMODE`, `3DORBIT`,
  `GRID`, `SNAP`, `ISODRAFT`).
- **In a viewport that is turned,** or that sees the model from elsewhere
  than above, points fall on the XY plane and grips, ORTHO and the snaps of
  the plan wait, as in the 3D views (ADR 0030).
- **Saving verifies the paper** as it verifies the model: what is drawn on a
  sheet and is not read back the same stops the save.

Measured as delivery 2 was, each pan through a viewport being an edit of the
drawing. Medians, in milliseconds.

| | One viewport | One of four |
|---|---|---|
| CPU, the sheet panned | 8.6 | 9.4 |
| CPU, the model panned through it | 8.8 (1.02) | 9.8 (1.04) |
| DirectX 12, Vulkan and OpenGL, both | 8.3 | 8.3 |

It took 14 and 43 on the card at first: the scene of the model was renewed,
and sent to the card again, with every change of the sheet. A scene is now
left as it is when nothing of its space changes, in the Model tab as well.

### Delivery 4, how it works

- **MVIEW** (alias `MV`): two corners, or **F**it (what the printer reaches,
  its default), **NE**w (a view of the model placed at a scale), **2**, **3**
  or **4** in a rectangle, in the arrangements of `-VPORTS`; ON, OFF and
  Lock for those selected. One made by corners shows the whole model at the
  largest usual scale that fits, about its middle, and is locked. Polygonal,
  Object and Layer came with delivery 6.
- **VPSCALE** is ours: `1:75`, `75` (the same) or a factor, `0.02`. The
  scale is kept as the file keeps it, in the height of the view, so any is
  possible. **VPMAX** and **VPMIN** are AutoCAD's.
- **What a scale needs** is how many millimeters a unit is. INSUNITS says
  it. When it does not, or when a building would come out larger than its
  sheet at 1:1, what is said once (P3) goes in a record of ours in the
  drawing's named objects, with the first scale and its undo step. INSUNITS
  is left as it was, for blocks inserted elsewhere are measured by it.
- **A corner's grip stretches the frame alone:** what it shows stays where
  it was on the paper, at its scale. The middle one moves it; the triangle
  under it opens the scales.
- **Maximized is the window's, not the drawing's.** Zooming and panning
  there change nothing in the viewport; it ends when the viewport is left.
  The model has its tab's background, and its lineweights too.
- **Moved, scaled and stretched on the paper.** Scaled, one unlocked shows
  the same larger; one locked shows more of the model, at its scale. MIRROR
  mirrors its place, not what it shows. It is not rotated yet: ROTATE
  refuses.

Measured as deliveries 2 and 3 were, nothing worsens: 8.3 ms on the card in
the three systems; on the CPU 8.8 ms with one viewport and 9.2 with four,
8.6 and 9.4 through one of them. The reference machine
[measured it on 2026-12-27](../../testing/reference-machine/2026-12-27/layouts.txt).

### Delivery 5, how it works

- **The +** beside the tabs makes a layout at once, called after the others,
  on the paper of the options, with one viewport of the whole model at the
  largest usual scale that fits. It runs **LAYOUTNEW**, a command of ours:
  AutoCAD's + has none.
- **LAYOUT** (aliases `LO`, `-LAYOUT`): Copy, Delete, New, Rename, Set,
  Template, SAveas and `?`. Its question starts at Set, as AutoCAD's. Each is
  one undo step, a layout deleted with all it had included; the tab in front
  goes back with it.
- **The tabs** are dragged to another place, renamed by a double click, and
  have a menu. Model is not dragged and stays the first. A copy is called
  `Layout1 (2)` and goes beside its layout, as in both programs.
- **Template** asks for a drawing once in a session, shows its layouts with a
  picture of each, and brings those chosen: their page, their viewports,
  which show this drawing's model, and what is drawn on them, with the
  blocks, layers, linetypes and text styles that this drawing lacks. A block
  it has by the same name is used as it is here. The kinds of object that are
  not copied between drawings yet stay behind, and are said by name.
  The window opens at once and its pictures come one after another (2026-12-28):
  those of a large drawing with 21 sheets take 2.5 s on the reference machine.
- **PAGESETUP** changes the paper, which way it lies and its margins while the
  window is open; Cancel gives it back. The paper keeps its lower left corner
  when the drawing had it elsewhere than its margins put it. The printer and
  the plot styles are shown, not chosen: that comes with plotting.
- **A page is written upright** and turned by its rotation when it lies down,
  as AutoCAD writes it, in millimeters, or in inches in an imperial drawing.
  The codec's own copy of a DXF page is dropped when ours changes it.

Measured against delivery 4, taking turns on the development machine: start-up
is the same (1,003 and 1,007 ms to a window ready, the median of five starts,
four times each), and so is drawing a sheet (8.3 ms on the card; 8.7 and
9.3 ms on the CPU with one and four viewports). The reference machine
[measured it on 2026-12-27](../../testing/reference-machine/2026-12-27/layouts.txt).

### Delivery 6, how it works

- **MVIEW** gains **O**bject, which clips a new viewport to a closed
  polyline, circle, ellipse, spline or region of the sheet; **P**olygonal,
  to an outline of lines and arcs drawn then, as PLINE draws, which Enter
  closes; and **LA**yer, which gives the layers in some viewports the look
  they have in the drawing. The ribbon offers the first two under
  Rectangular.
- **A clipped viewport and its edge are one thing.** Either one picked
  selects both, and they are moved, copied, arrayed, scaled, stretched and
  erased together. The viewport's own rectangle is the box around its edge
  and follows it when it changes, in the same change, by the engine that
  makes hatches follow (ADR 0056): the model stays where it was on the
  paper, and goes with an edge that was only moved. An edge that no longer
  closes leaves a plain rectangle.
- **In the file** the viewport names its edge and the edge names the
  viewport among its reactors, as the drawings AutoCAD made have it.
- **The Layers palette** has a column more, Frozen in Viewport, while a
  viewport is entered or selected. A click freezes the layer in all of those
  chosen, or thaws it when all have it frozen: one undo step.
- **VPLAYER**: `?`, Freeze, Thaw, Reset (as in a new viewport), Newfrz (new
  layers, frozen in every viewport) and Vpvisdflt (whether a layer starts
  frozen in the viewports to come). Names go with commas and take `*` and
  `?`. Then All, Select, or, with some entered or selected, Current and
  eXcept current. It asks again until Enter; all of it is one undo step. Its
  Color, Ltype, LWeight and TRansparency are to come: what a drawing has of
  them is seen and kept.
- **Not done:** a clipped pair is not rotated, as no viewport is yet; an
  existing viewport is not clipped (VPCLIP).

Measured against delivery 5, taking turns on the development machine: nothing
worsens. A sheet takes 8.3 ms on the card; on the CPU 9.2 and 9.7 ms with one
and four viewports, against 9.3 and 10.0 before. A window is ready in 988 ms,
against 1,042 (the median of five starts, three times each), which is within
what one start differs from the next. The reference machine
[measured it on 2026-12-27](../../testing/reference-machine/2026-12-27/layouts.txt).

### Delivery 7, how it works

- **LAYOUT, Template offers ours first**, with their picture: A4, A3, A2, A1
  and A0 with a title block and a viewport, an A3 without a title block and an
  A2 without viewports. **Another Drawing** takes the layouts of a drawing, which
  is then the one offered first, and **Included Sheets** goes back to ours. On
  the command line, Enter is for ours.
- **Their viewports show the user's model** as a new layout does: all of it, at
  the largest usual scale that fits, locked, after asking what a unit is if
  nobody has said it (P3). Those of a drawing keep what they showed.
- **A sheet:** the frame 20 mm from the left edge, for filing, and 10 from the
  others; the marks where it is folded to A4, form A of DIN 824; and a title
  block of 180 by 42 mm at the right, with the project, the drawing, its
  scale, who drew it, the date and the number.
- **The title block is a block** with its lines and the names of its data; the
  data are texts of the sheet over it, each changed by itself. The scale is one
  of them, so it is typed. The viewport's frame is on a layer that is not
  plotted.
- **One template for each language**, made by `tools/make_sheet_templates.py`,
  in the public domain (`resources/templates/README.md`). A test compares them
  with what the script makes.
- **To confirm:** the folding widths. No public copy of DIN 824 was found; those
  used fold each sheet to 210 by 297 mm with the filing margin free, which a
  test checks.

Reading a template takes 2 ms on the development machine, the seven pictures 2
more, and bringing a sheet 0.3. The reference machine
[measured it on 2026-12-27](../../testing/reference-machine/2026-12-27/layouts.txt).

### Checked in ProgeCAD

Deliveries 3 to 7 were opened, plotted, edited and saved in ProgeCAD 2026
([report](../../testing/progecad-layouts.md)): no errors, and the same papers,
scales, locks, frozen layers and edges, there and back. One defect was found, the
visual style of the viewports, and corrected with delivery 7 (ADR 0057,
amendments of 2026-12-27).

## What was decided

| | Question | Decided | The other ways |
|---|---|---|---|
| P1 | Where are the layouts chosen? | Tabs at the foot of the drawing, as both programs | A palette with a picture of each sheet; both |
| P2 | Is a viewport locked when its scale is chosen? | Yes, as AutoCAD's New View; a click unlocks it | No |
| P3 | When the drawing's units do not fit? | Ask once; use it for the scales alone | Correct the drawing's units; show the bare number |
| P4 | What does the + do? | Makes a sheet at once, with one viewport | Opens a window first, with a preview |
| P5 | Title blocks before attributes exist? | They come with the template; ours with plain texts now, attributes in 04.10 | Do 04.10 first; no title blocks until then |
| P6 | Layers in each viewport: where? | A column in the Layers palette, as AutoCAD | A window of its own, from the viewport |
| P7 | What comes first? | Seeing the sheets a drawing has | Making new ones first |

P3 is ours alone: the help of neither
program covers it.

## Sources

Autodesk's help, read on 2026-12-27: "Pre-scale Layout Viewports" (2022),
"About Layout Viewports" (2018), "Work With Layout Tabs" and "MVIEW" (2025),
"Layout Tab Menu" (2024), "Access Model Space from a Layout Viewport" (2016).
ProgeCAD 2026's installed help and ribbon file. Nothing was copied from them:
only what each step does is told.

## Consequences

- **Drawings that open today keep opening the same.** Those saved with a
  layout in front will open on it, which is new.
- **The document's queries gain a space.** Those a command makes mean the
  current space; what counts the drawing (the budget, block tables, the
  number of entities) goes on meaning model space.
- **DXF.** The codec keeps a layout's page as read and writes it again word
  for word. When ours changes a page, it has to change that copy too:
  delivery 5 tests it in both formats.
- **Speed.** A sheet with several viewports draws the model several times.
  Delivery 2 measures one viewport and four against model space on the
  development machine, and then on the reference machine, when the
  maintainer arranges it.
- **To check in ProgeCAD:** sheets of ours opened and plotted there, their
  scales, locks, clipped viewports and frozen layers, and its own sheets
  opened here. Nobody on the project has AutoCAD: what only it can show is
  marked "to confirm".
