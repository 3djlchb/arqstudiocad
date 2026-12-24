# 0070. Hatches

Date: 2026-12-23 · Status: Accepted (2026-12-23; the maintainer's choices, 2026-12-23: the patterns first, with a dialog to make one's own; Open CAD Studio's patterns where they are open source, else our own; hatches read from a drawing shown before any is made; the contextual ribbon tab; associative as AutoCAD's) · Milestone 04.4 · Builds on [0038](0038-filled-shapes.md) (filled triangles), [0056](0056-parametric-engine-in-the-document.md) (the engine that makes objects follow others), [0066](0066-points-divide-region-boundary.md) D3 and D5 (the closed-loop finder, Pick Points and Select Objects), [0023](0023-blocks.md) (the contextual ribbon tab), [0058](0058-palette-layout-and-custom-palettes.md) (the palettes' Hatch tool), [0061](0061-annotate-tab-text-and-dimensions-groups.md) (galleries and gears of the ribbon)

## Context

Hatches show materials in sections and plans. The maintainer took the
milestone up on 2026-12-23, with AutoCAD's workflows as the reference.

### What ours has today

- **A hatch read from a drawing is drawn as its outline only**
  (`outline_hatch`): no pattern, no solid fill, no gradient.
- **It is kept and edited in part.** MOVE, COPY, ROTATE and SCALE carry its
  boundary, seeds and pattern (ADR 0016), and MATCHPROP gives its pattern to
  another. EXPLODE does not take hatches.
- **The codec** reads and writes hatches whole, gradients and origin
  included.
- **There is no HATCH command**, no pattern file, and the palettes' Hatch
  tool waits for this milestone.
- **BOUNDARY** already finds the loop around a point and its islands, and
  takes closed objects.

### What the samples hold

A read-only probe went through Autodesk's 18 sample drawings (ADR 0045 D4,
never copied): 59 hatches, in 4 of them.

- 49 have a pattern: AR-CONC (18), STEEL (15), ANSI31 (14), AR-SAND and
  ANSI37 (1 each). The other 10 are solid. None is a gradient.
- **Each carries its pattern's lines** already scaled and turned. So a
  hatch can be drawn without having its pattern file.
- 15 are associative, and each of those names its boundary objects.
- All the boundaries are polylines and arcs, none an ellipse or a spline.

### Whose the patterns are

The maintainer asked for Open CAD Studio's patterns if they are open source.
Its `OpenCADStudio.pat` (GPL-3.0, read at `54478b41`) has 107. Its first
version said they came from QCAD, whose sources are under GPL-3.0 too, and
105 of them still have QCAD's numbers. They are not all of one origin:

| Patterns | Origin | Can they be used? |
|---|---|---|
| 28, such as LATTICE, HEXJOIN, BOXJOIN, SCAFFOLD, WEATHERBOARD | drawn by John Hyslop for QCAD, signed in the file and in QCAD's credits | Yes, GPL-3.0, with the credit |
| GRAVEL | redrawn for Open CAD Studio | Yes, GPL-3.0, with the credit |
| The other 78, such as ANSI31, AR-CONC, EARTH, ISO02W100 | in QCAD since its first published sources, unsigned | Not taken as they are |

**The 78 have the names of AutoCAD's own patterns or of JIS's.** The five
the samples hold were compared: in AR-CONC, AR-SAND, STEEL, ANSI31 and
ANSI37, all 22 lines have the numbers AutoCAD saved. AR-CONC's 13 lines of
irregular strokes do not come out equal by chance. QCAD does not say where
it took them from, so its license does not settle whether they can be
shared.

## Decision

### D1 — The bundled patterns

`resources/patterns/` holds one `.pat` file, in millimetres, as the
linetypes' catalog. In an imperial drawing its sizes are divided by 25.4.

- **Taken, with their credit** in the file and in `THIRD_PARTY.md`: John
  Hyslop's 28 and Open CAD Studio's GRAVEL.
- **Drawn by us from what they are:** the plain ones that a standard or a
  regular figure defines, such as parallel lines at 45°, grids, squares,
  hexagons, dots and the ISO 128 line types. They are written from that
  definition, not copied. They keep the usual name (ANSI31, ISO02W100, NET)
  when they draw the same figure, so that AutoCAD and ProgeCAD find their
  own when they edit the hatch.
- **Drawn by us as new drawings:** the materials whose strokes are somebody's
  drawing. Concrete, reinforced concrete, sand, earth, stone, brick,
  hollow brick, block, wood along and across the grain, parquet, tile,
  roof tile, insulation, grass, water and glass. They have names of their
  own, never AutoCAD's: a hatch called AR-CONC that is not AR-CONC would
  change when edited in AutoCAD.
- **A drawing's own patterns** are always offered too, taken from the
  hatches it has. Whoever opens a drawing with AR-CONC sees it, keeps it and
  can hatch with it there.

No AutoCAD pattern file is shipped, copied or read from the machine by
itself.

### D2 — The user's patterns, and the dialog that makes them

- **Where they are kept:** a `.pat` file of the user's, for every drawing.
  The bundled one is never written, so an update cannot lose anybody's
  patterns. It is written whole or not at all (`user_files`), and a file
  that cannot be read is kept aside.
- **The Hatch Patterns manager** lists the bundled ones, the user's and the
  drawing's, each with its picture, with a search and groups. New, Edit,
  Duplicate, Rename and Delete act on the user's; a bundled one is
  duplicated to change it.
- **Making a pattern, in two ways:**
  - **by lines**: a table of line families, each with its angle, origin,
    spacing, shift and dashes, the picture following every change;
  - **from a drawing**: lines, polylines, arcs and points inside a tile the
    user picks, repeated in both directions. Curves become short strokes,
    since a pattern has only straight lines. A line whose slope does not
    repeat on the tile is turned to the nearest that does, and the dialog
    says by how much.
- **Import and Export** read and write `.pat` files, AutoCAD's own format,
  so that the user's patterns go to AutoCAD and ProgeCAD and come from them.
  A file is checked first: each wrong line is told, with its number.
- The dialog is a mockup on the canvas first, for the maintainer to try and
  approve.

### D3 — One generator, in Rust

`arq-geometry` gets the generator: a hatch's loops and line families in, the
strokes inside them out. The drawing, the pictures of the ribbon and the
manager, the preview of HATCH and what EXPLODE leaves come from the same rule.

- **Islands** as the hatch says: Normal (every other one filled), Outer and
  Ignore.
- **Precision:** `f64`, each line counted from the pattern's origin, so a
  hatch far from 0,0 does not shake.
- **Only what is seen.** `Shape` gains a pattern: its loops and families, not
  its strokes. The renderers ask for the strokes of the region they draw
  (the view on the CPU, the retained region on the GPU), so a pattern that
  is too fine for its area does not fill the memory.
- **Too fine to see.** A family whose lines are closer than a pixel or so is
  drawn as an even tone, the same on the CPU and the GPU, instead of a
  solid black or a stall. The limit is measured in its delivery.
- **Solid fills** are triangles (ADR 0038 D1 and D3), holes included.
- **Gradients** are triangles with a color at each corner, AutoCAD's nine
  figures.
- **Background color**, which AutoCAD keeps beside the pattern, is a solid
  fill under it.

**Order.** Fills go under every stroke (ADR 0038 D3), and a pattern's
strokes under the other objects'. AutoCAD's Draw Order is not kept today,
so *Send to Back* and its companions are not offered until it is.

**Picking.** A pattern is picked by its strokes or its boundary, a solid by
its whole area. Object snaps ignore the pattern's strokes, as AutoCAD's by
default; the boundary keeps the snaps it has today.

### D4 — HATCH and its ribbon tab

- **HATCH** (`SOMBREADO`, alias `H`) opens the contextual tab *Hatch
  Creation* while it runs. The hatch is previewed on the area under the
  cursor, and every change of the tab is seen at once.
- **The groups:** Boundaries (Pick Points, Select, Remove), Pattern (a
  gallery with every pattern of D1 and D2, and the way to the manager),
  Properties (type, color, background, transparency, angle, scale, layer),
  Origin, Options (Associative, Match, gap tolerance, separate hatches,
  islands) and Close. Small icons have no text (ADR 0067).
- **-HATCH** asks the same on the command line. The last values stay for the
  next hatch, under AutoCAD's names (HPNAME, HPSCALE, HPANG, HPASSOC…).
- **Too many strokes:** when the scale is too small for the area, HATCH says
  so and offers a scale that fits, instead of making it.
- **The boundary** is found by BOUNDARY's finder, islands included, and with
  its limits: objects with ellipses or splines are taken when they are
  closed, not split at crossings.
- **GRADIENT** opens the same tab with its gradient colors.
- The tab is a mockup on the canvas first.

### D5 — Changing a hatch

- **Selecting one hatch** opens the same tab as *Hatch Editor*: pattern,
  scale, angle, origin, colors and boundaries. HATCHEDIT and a double click
  do the same. Properties shows and changes them too.
- **Its boundary can be made again** as objects, when they were erased.
- **EXPLODE** turns a pattern into its lines and points. A solid or a
  gradient is left as it is, as AutoCAD does.
- **The palettes' Hatch tool** (ADR 0058) works.

### D6 — Associative hatches

- **On by default,** with its button, as AutoCAD's.
- **On the engine of ADR 0056:** a hatch depends on the objects of its
  boundary. When one moves, is stretched or changes, the hatch is made again
  in the same change and the same undo step.
- **When the boundary no longer closes** or an object of it is erased, the
  hatch stays as it was, stops being associative, and the command line says
  so, as dimensions do.
- **In the file,** as AutoCAD: the hatch names its objects, and each of them
  names the hatch. Those read from a drawing follow their boundary too.

## Deliveries

1. **The patterns and the generator:** the `.pat` reader and writer, the
   bundled file, the generator in `arq-geometry`.
2. **The manager** and its dialog to make patterns (D2), from the approved
   mockup. In two if it comes out large: by lines, then from a drawing.
3. **Hatches of a drawing seen whole** (D3): 3a patterns and solid fills;
   3b gradients and background color.
4. **HATCH**: 4a the command line; 4b the ribbon tab, from its mockup.
5. **Changing a hatch** (D5), EXPLODE, and the palettes' tool.
6. **Associative** (D6).

While the maintainer looks at a mockup, a delivery that does not need it may
go ahead: 3 does not wait for 2.

A hatch made here is opened in ProgeCAD, on the Windows laptop, before
delivery 4 is taken as done.

## Left for later

- Annotative hatches: milestone 04.16.
- TRIM and EXTEND against and of hatches, and MIRRORHATCH.
- Draw order (DRAWORDER), with its own design: it touches every object.
- SUPERHATCH's images and blocks as patterns.

## Consequences

- A drawing shows its materials from delivery 3, and looks different from
  today.
- The set of patterns is smaller than AutoCAD's at first, and entirely
  usable: each one is ours or has a known author and license.
- Whoever has AutoCAD's or an office's `.pat` imports it. The application
  never ships it.
- Hatches are the heaviest thing a plan draws. Deliveries 3 and 4 are
  measured before and after, and delivery 3 on the reference machine too,
  since it touches the GPU.
- The same generator later serves plotting (04.6) and the materials of BIM
  objects in section, which take their pattern from D1 and D2.
