# 0072. Layouts

Date: 2026-12-27 · Status: Proposed (the maintainer chose the milestone and this order on 2026-12-27: this proposal, then a mockup to deliberate on, then the decisions; what is still open is listed under "To decide") · Milestone 04.5 · Builds on [0002](0002-dwg-native-format.md) (layouts are block records), [0034](0034-gpu-viewport-direct-path.md) (the drawing retained on the GPU), [0047](0047-lineweight-display.md) D5 (lineweights at their plotted width left for here), [0052](0052-model-viewports.md) (model space's viewports), [0053](0053-drawing-units.md) (the drawing's units), [0056](0056-parametric-engine-in-the-document.md) and [0059](0059-dimensions.md) (links through a viewport left for here), [0071](0071-color-selector.md) D4 (how colors plot)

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
- **The units a drawing declares can be wrong.** One of the maintainer's is
  drawn in metres and declares millimetres: its 1:200 would be read as 5:1.

## Decision

What follows is the proposal. The points marked **(P1)** to **(P7)** are the
maintainer's to decide on the mockup, which is interactive so that each can
be tried (maintainer, 2026-12-27).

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
  Duplicate, Rename, Delete and Page Setup.
- When they do not fit, arrows and a list of them all.
- Each open drawing has its own strip. The document tabs above stay as they
  are.
- **In the ribbon, a Layout tab** while a layout is in front, as the Table
  Editor's: New and Page Setup; the ways of making a viewport; lock, and
  model or paper, for the one chosen. In model space it is not there.

### D3 — The sheet

- **The paper is drawn at its size**, with its edge, and a dashed line at
  the margins, on a neutral background. Both can be turned off in Options.
- **Colors as on paper:** white paper, and color 7 black.
- **Lineweights at their real width** on the paper, growing with the zoom.
  LWDISPLAY still turns them on and off, for each space.
- **Linetypes** as PSLTSCALE says: with 1, the same dashes at every scale.
- **A layout with no paper size** opens on the paper of the settings, A4 at
  first. Nothing is written until the user sets its page.

### D4 — Viewports

- **MVIEW** makes them: by two corners; one, two, three or four at once
  (ADR 0052's arrangements); from a closed object; or by a polygon.
- **They are objects.** They are selected, moved, copied and erased as the
  others, with grips at their corners, and Properties shows their scale,
  view, visual style, lock and layer. The border is drawn in its layer, and
  is not plotted when the layer is not.
- **Stretching the frame keeps the scale:** it shows more or less of the
  model.
- **Entering one:** a double click inside, or MSPACE. Its border thickens,
  and commands act on the model through it. A double click outside, or
  PSPACE, comes back to the paper. The status bar says PAPER or MODEL and
  changes it with a click.
- **Locked,** a zoom inside it moves the sheet, not the view.
- **Lock (P2):** choosing a scale locks the viewport, so that a turn of the
  wheel does not spoil it. AutoCAD leaves it unlocked. A click on the
  padlock, in the status bar or in the viewport, unlocks it.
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
  unit is: millimetres, centimetres, metres, feet or inches. Proposal: the
  answer is used for the scales alone and kept in the drawing, in a record
  of our own. INSUNITS is not touched, since it would change the size of the
  blocks inserted later. The same window offers to correct it with UNITS.
- **In the file** the scale is only the viewport's height and its view's, so
  every program reads it the same. The annotation scale goes with 04.12.

### D6 — A new layout (P4)

- **The + opens a window, New Layout**, with a live preview of the sheet:
  - **Paper:** A0 to A4, ANSI, ARCH or a size of one's own; landscape or
    portrait; margins.
  - **Title block:** none, one of ours, or a block of the drawing.
  - **Viewports:** none, one, two or four, each with its view and scale. The
    scale proposed is the largest usual one at which the drawing fits.
  - **Name.**
- Everything it makes is one undo step.
- **LAYOUT** on the command line has AutoCAD's options: Copy, Delete, New,
  Rename, Set and `?`; Template and Saveas when there are templates.
- **Page Setup** (PAGESETUP) changes the paper of an existing one. The
  printer and the plot style table are shown as read, and changed with 04.6.

### D7 — Title blocks (P5)

- **A title block is a block**, on the paper at 1:1, as in AutoCAD.
- **Ours,** drawn by us for A0 to A4, metric, with their frame and folding
  marks. None is copied from another program.
- **Their data are attributes,** and attributes are 04.10. Until then,
  proposal: they come with texts that are edited one by one, and the same
  blocks get attributes with 04.10.
- The maintainer's own title block is used by inserting it, or by saving a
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
- **Model space's scene is shared** by the viewports that look from the same
  direction. Freezing a layer in one filters it; it does not build another.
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
   current space. The Python API.
2. **They are seen (P7):** the tabs, the sheet, its viewports at their
   scale, clipped and with their layers, on the CPU and the GPU. Nothing is
   edited on a sheet yet. Measured.
3. **Working on the sheet:** drawing and editing on the paper, entering a
   viewport, PAPER and MODEL.
4. **Viewports made and changed:** MVIEW, scale, lock, grips, Properties.
5. **Layouts made and changed:** New Layout, LAYOUT, PAGESETUP, the tabs'
   menu.
6. **Layers in each viewport,** and viewports from an object or a polygon.
7. **Title blocks and templates.**

Left for later:

- plotting, plot style tables and printers (04.6);
- attributes in title blocks (04.10), and annotation scales (04.12);
- dimensions on the paper that measure the model through a viewport. They
  come after delivery 4, with an amendment to ADR 0059;
- moving objects from one space to the other (CHSPACE);
- sheet sets, and views, sections and elevations made from the model
  (phase 04's associative views, with an ADR of their own);
- making named page setups.

## To decide

| | Question | Proposal | The other ways |
|---|---|---|---|
| P1 | Where are the layouts chosen? | Tabs at the foot of the drawing, as AutoCAD | A palette with a picture of each sheet; both |
| P2 | Is a viewport locked when its scale is chosen? | Yes, a click unlocks it | No, as AutoCAD |
| P3 | When the drawing's units do not fit? | Ask once; use it for the scales alone | Correct the drawing's units; show the bare number |
| P4 | What does the + do? | Opens New Layout, with its preview | Makes an empty sheet at once, as AutoCAD |
| P5 | Title blocks before attributes exist? | Ours with plain texts now, attributes in 04.10 | Do 04.10 first; no title blocks until then |
| P6 | Layers in each viewport: where? | A column in the Layers palette | A window of its own, from the viewport |
| P7 | What comes first? | Seeing the sheets a drawing has | Making new ones first |

## Consequences

- **Drawings that open today keep opening the same.** Those saved with a
  layout in front will open on it, which is new.
- **The document's queries gain a space.** Those without one go on meaning
  model space, so commands move over one group at a time.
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
