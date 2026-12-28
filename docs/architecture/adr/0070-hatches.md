# 0070. Hatches

Date: 2026-12-23 · Status: Accepted (2026-12-23; the maintainer's choices, 2026-12-23: the patterns first, drawn by us, with John Hyslop's for QCAD apart, and a dialog to make one's own; hatches read from a drawing shown before any is made; the contextual ribbon tab; associative as AutoCAD's) · Milestone 04.4 · Builds on [0038](0038-filled-shapes.md) (filled triangles), [0056](0056-parametric-engine-in-the-document.md) (the engine that makes objects follow others), [0066](0066-points-divide-region-boundary.md) D3 and D5 (the closed-loop finder, Pick Points and Select Objects), [0023](0023-blocks.md) (the contextual ribbon tab), [0058](0058-palette-layout-and-custom-palettes.md) (the palettes' Hatch tool), [0061](0061-annotate-tab-text-and-dimensions-groups.md) (galleries and gears of the ribbon)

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

The maintainer first asked for Open CAD Studio's patterns if they are open
source. Its `OpenCADStudio.pat` (GPL-3.0, read at `54478b41`) has 107. Its first
version said they came from QCAD, whose sources are under GPL-3.0 too, and
105 of them still have QCAD's numbers. They are not all of one origin:

| Patterns | Origin | Is it clear? |
|---|---|---|
| 28, such as LATTICE, HEXJOIN, BOXJOIN, SCAFFOLD, WEATHERBOARD | drawn by John Hyslop for QCAD, signed in the file and in QCAD's credits | Yes, GPL-3.0 |
| GRAVEL | redrawn for Open CAD Studio | Yes, GPL-3.0 |
| The other 78, such as ANSI31, AR-CONC, EARTH, ISO02W100 | in QCAD since its first published sources, unsigned | No |

**The 78 have the names of AutoCAD's own patterns or of JIS's.** The five
the samples hold were compared: in AR-CONC, AR-SAND, STEEL, ANSI31 and
ANSI37, all 22 lines have the numbers AutoCAD saved. AR-CONC's 13 lines of
irregular strokes do not come out equal by chance. QCAD does not say where
it took them from, so its license does not settle whether they can be
shared.

## Decision

### D1 — The bundled patterns

`resources/patterns/` holds `.pat` files, in millimetres, as the linetypes'
catalog: `patterns.pat`, ours, and one for each other author. In an imperial
drawing their sizes are divided by 25.4.

- **Ours are drawn by us** (maintainer, 2026-12-23, to keep clear of any
  copyright). None is copied or adapted from AutoCAD, QCAD, Open CAD Studio
  or anybody else. Their author is the product (maintainer, 2026-12-23): the
  file says so and the manager shows it. Their license is the application's,
  GPL-3.0-or-later (maintainer, 2026-12-25).
- **John Hyslop's 28 come too, apart** (maintainer, 2026-12-23, changing the
  first choice of having only ours): their author signed them and QCAD shares
  them under GPL-3.0. They are in `hyslop.pat`, a file of their own, with the
  author's names, numbers and signature on each, listed in `THIRD_PARTY.md`.
  The application knows their author, and the manager shows it. GRAVEL is left
  out, since we have our own, and so are the 78 of unknown origin.
- **Drawn from the thing itself:** a brick wall from the size of a brick and
  its joint, a tiled floor from its tile, a plain hatch from the angle and
  spacing one wants. `tools/make_patterns.py` holds those drawings, with
  their sizes, and writes the file, so where each number comes from can be
  seen. The irregular ones (concrete, sand, earth) come from the same tool,
  scattered by a fixed seed.
- **Ours have names of our own,** in English, that say what they are: `BRICK-RUNNING`,
  `CONCRETE`, `LINES-45`. Never the name of a pattern of another program: a
  hatch called ANSI31 or AR-CONC that is not theirs would change when it is
  edited there. The interface shows them in its language.
- **More will be added** as they are drawn: the list is not closed.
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
- **Any pattern turns by any angle** (the maintainer, 2026-12-23). The manager
  has an Angle box, in degrees and with decimals, for every pattern, bundled
  ones too. The picture turns with it, and the hatch made from there starts
  with that angle. A duplicate can be kept already turned, as a pattern of
  the user's.
- **Making a pattern, in two ways:**
  - **by lines**: a table of line families, each with its angle, origin,
    spacing, shift and dashes, the picture following every change;
  - **from a drawing**: lines, polylines, arcs and points inside a tile the
    user picks, repeated in both directions. Curves become short strokes,
    since a pattern has only straight lines. A line whose slope does not
    repeat on the tile is turned to the nearest that does, and the dialog
    says by how much.
- **It becomes the Hatch manager** (maintainer, 2026-12-24), with three
  pages: Solids, Gradients and Patterns. The first two list the usual colors
  and AutoCAD's nine gradients, and keep the user's own under a name.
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
- **Too fine to see.** A family whose strokes are closer than a pixel or so
  is drawn as an even tone, the same on the CPU and the GPU, instead of a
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
- **The groups,** from the mockup approved on 2026-12-24: Boundaries (Pick
  Points, Select, Remove), the kind and its gallery, Properties, Origin,
  Islands, Options (Associative, Match, gap tolerance, separate hatches) and
  Close. Small icons have no text (ADR 0067).
- **The kinds, in this order:** Solid, Gradient, Pattern. The gallery shows
  what the chosen one has: colors, gradients, or every pattern of D1 and D2.
  A gear opens the manager. The icons of Properties are those of the kind
  too: its color, its two colors, or the color of the lines and the one
  behind them.
- **Properties:** color, background, transparency, angle, scale and layer.
  Colors are chosen in the selector of ADR 0071.
- **The background's transparency** is its own, apart from the lines'
  (maintainer, 2026-12-24). A DWG has only one for the whole hatch, so ours
  is in extended data of our own: other programs keep it and draw the
  background as transparent as the lines.
- **Islands,** as AutoCAD's: Normal, Outer and Ignore; whether texts are left
  clear, on by default; fill an island or leave it empty again with a click;
  and mark in blue what stays empty, which is only a help.
- **Where a pattern starts:** the drawing's 0,0, a corner or the middle of
  the area, or a point picked.
- **The scale a pattern starts with** is 1 when its sizes are the real ones
  (0.001 in a drawing in metres, as our patterns are in millimetres), and
  otherwise the one that gives it the size it has on paper, taken from the
  current dimension style: the drawing's scale is that of its texts.
- **When it is not told at its scale,** because its lines are so close that
  it looks solid or none of them falls in the area, a round scale that fits
  is offered. One of real sizes is only offered the real one.
- **What is out of the view counts:** the area is looked for in the view, as
  AutoCAD does, then farther; and a column inside it that is not seen is an
  island too.
- **The total** is said while hatching: areas, islands and square metres.
- **-HATCH** asks the same on the command line. The last values stay for the
  next hatch, under AutoCAD's names (HPNAME, HPSCALE, HPANG, HPASSOC…).
- **Too many strokes:** when the scale is too small for the area, HATCH says
  so and offers a scale that fits, instead of making it.
- **The boundary** is found by BOUNDARY's finder, islands included, and with
  more objects: an ellipse or a spline goes by its chords, 128 a turn, and a
  whole ellipse stays one; a block bounds by what it draws.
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

**Delivery 1 (2026-12-23), built:**

- **The generator** is `arq_geometry::pattern_strokes`: families of lines
  (`PatternLine`) inside loops of segments and arcs, met exactly; islands;
  a region; a limit, found out before the strokes are made.
- **A dash repeated on a tile becomes a family** by `PatternLine::tiled`. It
  is what makes our patterns from their drawings, and delivery 2 uses it for
  the user's.
- **`.pat` files** are read and written by the core. A pattern with something
  wrong is left out whole and told by its line; SOLID is not a pattern.
- **93 patterns,** all drawn in `tools/make_patterns.py`, in five groups:
  plain figures; brickwork, blocks and stone; floors and paving; roofs and
  walls; materials and ground. A test keeps the file as the tool draws it,
  and refuses the names of AutoCAD's and QCAD's patterns.
- **John Hyslop's 28,** in `hyslop.pat`. A test keeps their numbers and
  signatures as they are.
- **For delivery 3:** a pattern made from a drawing has families of close
  lines with a short dash on each. What is too fine is told by how much of
  the area the strokes fill, not by the distance between lines.
- **In ProgeCAD** ([report](../../testing/progecad-hatches.md)), each pattern
  gives the same strokes as here. Not checked yet in AutoCAD.

## As built: delivery 2

In two: 2a the manager, 2b the two ways of making a pattern. 2a, from the
mockup approved on 2026-12-24:

- **`HATCHPATTERNS`,** in the Format menu; it opens without a drawing too.
  Its icon in the ribbon comes with the Hatch tab (delivery 4). New, Modify
  came with 2b; Hatch with this one is there, not yet enabled.
- **Names:** ours stay with their own names. The search also finds the one
  that looks like AutoCAD's by AutoCAD's name (`EARTH` finds `GROUND`) and
  says so on its picture. What each is, is shown in the interface's language.
- **The user's file** is `hatch_patterns.pat`, beside the custom palettes, in
  millimetres. Every change is written at once and Undo takes it back. It is
  read each time the manager opens, since another window may have written it.
  A file with something wrong is kept aside before it is written again.
- **A `.pat` file's comments under a name** go with the pattern: who drew it
  (`;By`), and whether its sizes are real or on paper (`;%TYPE=MODEL` and
  `;%TYPE=DRAFTING`, as Revit has them). A copy of one of John Hyslop's says
  which it comes from and its licence, in the user's file and in one exported.
- **The drawing's patterns** are read from its hatches, whose lines DWG keeps
  already turned, scaled and moved: that is undone. An imperial drawing's
  become millimetres.
- **Import** asks whether the file is in millimetres or in inches, and
  believes `;%UNITS=INCH`. A name already taken enters as the next free one.
- **A file exported from here** gives its patterns in ProgeCAD
  ([report](../../testing/progecad-hatches.md)). For a name ProgeCAD also has, it
  uses its own. Not checked yet in AutoCAD.

2b, from the same mockup. What either makes enters in Mine, chosen, and Undo
takes it back:

- **By lines:** a table with a row for each family of parallel lines, the
  picture following each key typed with the chosen row in the accent's
  colour, and four patterns to begin with. The first thing wrong is told with
  its row and column. Modify opens the same dialog with one of the user's; a
  row left as it was is not rounded to the digits it shows.
- **From a drawing:** lines, polylines with their arcs, arcs, circles,
  ellipses, splines and points, seen in plan; the others are left out and
  counted. A click in the picture leaves an object out or takes it in. The
  manager closes to select the objects, or to mark the tile by two corners,
  and opens again with everything as it was; until a tile is marked it is the
  objects' own box. Its sizes are real ones, in millimetres by the drawing's
  units.
- **What repeats:** a line is repeated from tile to tile by turning it to the
  nearest angle that does, told when it can be seen. What is the same once
  repeated, as the opposite sides of the tile, is there once. A curve becomes
  8, 16 or 32 lines for a whole circle. 2000 families at most.

## As built: delivery 3

3a (2026-12-24), patterns and solid fills:

- **What a hatch draws** is its fill, not its boundary, as in AutoCAD. The
  boundary is still there: it is picked, snapped to, highlighted, and TRIM
  and EXTEND cut against it.
- **`Shape`** gains three: `Fill` and `Pattern`, the area with its islands
  (and the families of lines), and `Edge`, a piece of the boundary, which no
  renderer draws. A solid's triangles are made once and kept.
- **Order:** the fills; the solids' outlines, a pixel wide, so that a narrow
  one never vanishes; the tones; the patterns' strokes; everything else.
- **Too fine,** decided for each half a doubling of the zoom, the same on the
  CPU and the GPU: a pattern keeps its strokes while they ink two fifths of
  the area at most and are one in twenty pixels at most. Past it, the
  families that ink most give way first to a tone as dark as they were, and
  those that ink alike go together: a grid is never seen as lines one way.
  Tried on ARES's sample drawings.
- **On the GPU** the patterns are apart from the drawing: the view and half
  of it on each side, made again past it or at another level of zoom.
- **Lineweights** are those of the hatch; its linetype is not used.
- **Picking:** any other object under the cursor goes before a hatch, even
  one drawn under it.
- **In blocks,** a pattern goes with its reference, also with different
  scales in X and Y, which the codec's own rule gets wrong.
- **Still by their boundary:** a hatch whose file keeps no lines, MPOLYGON,
  and every hatch in a 3D view.
- **Measured** on the development machine: 100,000 objects without hatches,
  the same as before (0.96 to 1.04 on the CPU and the GPU). 900 hatches side
  by side: 1.7 ms a frame from far, 3.0 ms with their strokes on the CPU,
  0.75 ms on the GPU, and some 11 ms when the patterns are made again. Real
  drawings on the CPU, 0.95 to 1.25 of what they took without their hatches.
- **On the reference machine**
  ([report](../../testing/reference-machine/2026-12-24/hatches.txt)), without
  hatches the GPU takes the same, and the CPU 1.01 to 1.05, within the
  spread. 900 hatches: the GPU keeps its 60 frames a second, with two frames'
  time when the patterns are made again; the CPU takes 20 ms a frame with
  their strokes.
- **In ProgeCAD** the strokes are the same
  ([report](../../testing/progecad-hatches.md)).
  Not checked yet side by side with AutoCAD.

3b (2026-12-24), gradients and background color:

- **The nine gradients** are five figures (linear, cylinder, spherical,
  hemispherical, curved), and four of them with their colors changed over.
  Each gives a shade, from the first color to the second, at every point of
  the box around the area, turned as the gradient is. How they run was
  measured on the picture of the gradient dialog in BricsCAD's help; the
  formulas are ours (`hatch_gradient.rs`).
- **Drawn** as triangles with a color at each corner, cut until the color
  strays two of its 255 steps at most, and fewer when it is seen small; with
  an outline a pixel wide, as a solid's. `Shape` gains `Gradient`, which has
  its two colors: a gradient does not take the color of its hatch.
- **Colors** are kept in the file, both, also in one of a single color. One
  without any is drawn as a solid.
- **Shifted** ("not centered" in the dialog): the figure is moved half way to
  the upper left corner. That is our reading of what the format says; the
  amount is still to be compared with AutoCAD.
- **Mirrored,** a figure with a top keeps it where the mirror takes it, in a
  block, by MIRROR and by EXPLODE; the codec turned it upside down.
- **Background color** is read from the hatch's extended data
  (`HATCHBACKGROUNDCOLOR`): RGB, an index, ByLayer or ByBlock. It is a solid
  fill of its own under the pattern, so such a hatch is picked anywhere on
  it. MATCHPROP gives it with the pattern.
- **Measured** on the development machine: without gradients, the same as
  before. 900 gradients side by side, on the CPU 12.9 ms a frame from far and
  11.3 ms filling the view; on the GPU 0.8 ms. ARES's gas station, with 457
  gradients, from 17 to 32 ms on the CPU where they fill the view.
- **In ProgeCAD** ([report](../../testing/progecad-hatches.md)) the figures,
  their colors, their angles and the background colors look the same; how far a color
  reaches differs in some. Which one is as AutoCAD is still to be compared.
- **In a DWG before 2004,** which has no gradients (maintainer, 2026-12-27), each
  is written as a solid of its first color, and what it was goes beside it, in
  the hatch's extension dictionary (`gradient_beside.rs`). Opened here it is the
  gradient it was; other programs show the solid, and saving says so. One that
  another program gave another color or a pattern stays as it left it.
  Opening and saving take the same on the development machine, but for such a
  DWG with 6,000 gradients: 0.31 s to save, 0.09 when they were lost.
- **Not checked yet:** no sample drawing has a background color.
- **On the reference machine**
  ([report](../../testing/reference-machine/2026-12-27/hatches.txt)): 900 gradients take one
  60 Hz frame on the GPU, and 19 to 30 ms a frame on the CPU.

4b (2026-12-24), the ribbon tab:

- **The tab** is there while HATCH or GRADIENT runs, and the one that was in
  front comes back after it. Its buttons answer the command's prompts, so the
  command line does and says the same. In a workspace without the ribbon the
  hatch is still seen in the drawing, and the prompts ask the rest.
- **What each one has** is shown five at a time (three in a narrow window),
  with the rest a row before or after, and all of it in a panel with groups
  and a search. For a solid that button opens the color selector.
- **Seen before it is made:** the core draws the picture of the areas picked
  and of the one under the cursor (`CadView.hatch_preview`), the same strokes
  the hatch will have; their outlines go over it, dashed for the one under
  the cursor. What takes more than 50 ms waits for the cursor to rest.
- **No object snap** takes the click that picks an area; the one that picks
  the origin has them.
- **The scale's question** of the command line is a note over the drawing
  here, with a button that uses the scale offered; nothing is asked at the
  end.
- **Home › Draw** gains Hatch, with Gradient and Boundary under it.
- **Not there yet:** Associative came with D6, *Hatch Editor* with D5.
- **Measured** on the development machine, in a view of 1614 x 680 full of
  hatch: moving the cursor takes 1.2 to 2.2 ms more than during LINE, on the
  CPU and on the GPU; the picture is made again in 1 to 9 ms. Start-up: 1.4 ms
  for the tab's buttons; the rest is read with the first hatch.
- **On the reference machine** (the same report): the cursor takes 0.4 to
  1.3 ms more than during LINE.

4c (2026-12-24), the Hatch Manager:

- **Three pages**, Solids, Gradients and Patterns, each with its groups, its
  search and the one chosen beside them. It opens at the page of the hatch
  being made, with what that hatch has; without a hatch, at the patterns.
- **A page changes a copy.** The hatch being made takes what is chosen only
  with *Use in the hatch*; without one, the same button starts HATCH with it.
- **The user's own** colors and gradients are saved under a name, changed,
  deleted and brought back, and go to another computer in a file. They are
  kept in `hatch_fills.json`, in the user's folder: whole or not at all, what
  is wrong in it left out and the file kept aside. A bundled one's name is
  not for them. A color is an index or an RGB, as ADR 0071 D4 says, and an
  angle is in radians.
- **They are everywhere a color is chosen for a hatch:** in the tab's strip,
  its panel, with a group *Mine*, and its lists of colors; and in the color
  selector, as a third book (ADR 0071 D3).
- **In the panel of colors**, *More colors…* opens the color selector: the
  strip's button opens the panel for the three kinds now.

## As built: delivery 5

**First part (2026-12-24): the look of a hatch.**

- **`Document::change_hatch`** gives a hatch the parts of a look that are
  named: fill, islands, origin, background, color, layer, transparency. All
  else stays as the file had it, its boundary first. A hatch that is so
  already is not touched, and makes no undo step.
- **HATCHEDIT** (`HE`, Spanish EDITSOMB) takes the hatches selected or asks
  for one; a double click does the same. With the ribbon they stay selected
  and the tab opens; without it, and with -HATCHEDIT, the command line asks
  what to change until Enter, with HATCH's own questions.
- **The Hatch Editor** is HATCH's tab under another name, while everything
  selected is a hatch and it was not selected for a command. Each change is
  made at once, in one undo step; all that is typed in a field is one step.
- **Several hatches** are shown as the first of them. What is changed is
  given to all, and each keeps the rest of what it has.
- **A command that runs while the tab is open** ends when a button of the tab
  changes something: two would be changing the drawing.
- **A pattern read back from a hatch** is taken for the one of its name, ours
  or the user's, only if it draws the same; if not, the hatch keeps its own.
- **Cost:** selecting a hatch takes 19 ms on the development machine, 16
  before; each change, 3 ms, and 5 while typing. On the reference machine
  (the same report) selecting a hatch takes 114 ms, a polyline 50: most of
  it is Properties, which makes its rows' lists again. A change takes 46 ms
  there, with Properties and the drawing painted again. Properties keeps its
  rows since ([report](../../testing/reference-machine/2026-12-27/fixes.txt)):
  after the first, a hatch takes 44 ms on the CPU and 51 on the GPU.

**Second part (2026-12-24): what a hatch fills, and EXPLODE.**

- **`Document::areas_of_hatch`** reads the boundary of a hatch as the areas
  HATCH finds, so the same clicks change it. **`change_hatch_area`** gives it
  others. A loop that stays is written as the file had it, with its ellipses
  and splines; and so are those that bound nothing: the ones the style of the
  islands passes over, and those that are there twice, as in drawings of
  other programs.
- **Two loops are one by their shape,** not by their corners: the file and
  the search among the drawing's objects may split them at other points.
- **Pick Points, Remove and One Island** change the hatch at each click, in
  one undo step, until Enter; Undo takes back the last click, while it is the
  drawing's last step. Select Objects adds closed ones. The area under the
  cursor is seen first, as in HATCH. A hatch is left with one area at least.
- **They are for a single hatch.** With several selected, only what is of all
  can be used: their look, Separate Hatches and Recreate Boundary.
- **Texts and gap tolerance** count for the areas added from then on; those
  the hatch has are not looked for again.
- **A hatch whose areas change** was no longer associative; since delivery 6
  it follows the objects of its new areas.
- **Separate Hatches** makes one for each area, all alike.
- **Recreate Boundary** draws it on the current layer, as polylines or as
  regions, asked as AutoCAD does. A whole ellipse is an ellipse, and a loop
  with pieces of ellipses or splines is drawn curve by curve; none of these
  can be a region yet.
- **EXPLODE** makes lines and points with the hatch's layer, color, linetype,
  lineweight and transparency. The color behind the pattern is lost. Solids
  and gradients are left, and it is said. More than 100,000 strokes are
  refused, and nothing changes.
- **What is refused:** a hatch out of the plan, and an area at another height
  than the hatch.
- **Checked** with the first 150 hatches of each sample drawing at hand, 500
  in all: given back their own areas, none changes; split, the areas add up
  to the same; every pattern explodes.
- **Cost** on the development machine: adding an area and undoing it, 6 ms; a
  parquet exploded into 557 lines, 10 ms. On the reference machine (the same
  report), without the window: 0.13 ms the area, and 1.1 ms a parquet of 424
  lines.

**Third part (2026-12-24): Properties and the palettes' tool.** From the
mockup's alternative A, *only what is used* (maintainer, 2026-12-24).

- **Properties has a Hatch section** when only hatches are selected, with
  the rows their fill uses: a solid has no scale, lines have a spacing, a
  gradient has its figure and its two colors. What differs among several says
  *Varies*, and is of all once it is changed. Each change is one undo step.
- **Pattern** and **Figure** are lists with pictures, the same patterns as
  the ribbon's gallery; the last line of the list opens the Hatch Manager.
- **Area** adds up the areas, at the drawing's units. Above 500 hatches it is
  not worked out, so that selecting a whole plan does not wait.
- **A hatch tool** keeps what it fills with, its angle, its colors, its
  transparencies, its islands and its layer. It runs `HATCH` set so; the next
  hatch by hand is as the last one by hand.
  - Its scale is *Automatic* unless one is typed: the one that suits the
    pattern in each drawing.
  - Without a layer it goes to the current one. A layer that is not in the
    drawing is told, and the current one is used.
  - A pattern that is not one of ours is kept in the tool with its lines, so
    the palette can be exported to another machine. One that is not found is
    told, and nothing starts.
- **+ Hatch** in Palette Settings offers every pattern, the standard colors,
  the gradients and the user's own, with a search. A tool's properties are
  only those its fill uses, as in Properties.
- **A hatch dragged from the drawing** makes a tool that makes it again. While
  something is dragged over a palette, its edge and the place it would take
  are marked. The command line says which tool was added.
- **On the palette** a tool shows a picture of its fill, and its name in two
  lines at most. It stays pressed while it is being used.
- **Enter in a field of Palette Settings** takes what was typed. Before, it
  closed the window.
- **Not there:** the hatch's own origin is not kept in a tool. A style or
  layer of another drawing is not brought with it.
- **Cost** on a cloud machine, not the reference one: the section takes 0.4 ms
  for one hatch, 3 ms for 100 and 17 ms for 2,000; the list of patterns opens
  in 19 ms the first time. Start-up reads no more modules than before, and
  took no longer in seven starts of each. On the reference machine (the same
  report) selecting 100 hatches takes 117 ms and 1,600, 183 ms on the GPU and
  452 on the CPU, the drawing painted. Not checked yet on a screen with a real
  mouse.

**Delivery 6 (2026-12-25), built: associative hatches.**

- **The hatch itself is the link.** Each of its loops names its objects in
  the file, so there is no other object, as a dimension's, to keep. The engine
  has a link of kind `Hatch` for each; the document finds its loops again
  (`hatch_follow.rs`), without an evaluator.
- **A file does not say how a loop runs along its objects,** only which they
  are. That is read from the objects as they were before the change, in this
  order:
  1. moved, turned, scaled or mirrored all as one, the loop goes with them;
  2. it stays if the outline is still there;
  3. otherwise, of the outlines they make now, the one that goes the same way
     round the same objects (`arq_geometry::Trail`), wherever it is and
     whatever its size;
  4. then one on the same side of the same objects, in another order;
  5. then the smallest around the place where the loop was.
- **Each loop follows its own objects.** An island that leaves the area is
  filled there, as in AutoCAD.
- **The box around a text** follows the text, while the texts of one box still
  make only one.
- **A gap that was closed** is found out from the loop, since a file does not
  keep it, and closed again while it is not wider.
- **A hatch moved without its boundary** stops following it. Moved with it, or
  with part of it, it still does.
- **Copies follow copies.** COPY, MIRROR, the arrays, BLOCK, the block editor,
  EXPLODE of a block and a block brought from another drawing give a hatch
  the copies of its objects, if all were copied. Without them it follows
  nothing; before, it named the originals.
- **HATCHEDIT:** the areas given to a hatch bring their objects, and so do
  those it is split into. Recreate Boundary asks whether the hatch follows the
  new objects, *Yes* by default, as AutoCAD.
- **The Associative button** is in the Options group, with the chain of the
  dimensions' (ADR 0067 D4). In the Hatch Editor it can only be turned off:
  what a hatch would follow is not known; Pick Points or Recreate Boundary
  give it. Match does not change it. The command line has the same option, and
  Properties says *Follows boundary*.
- **Kept as read, and not followed:** an MPOLYGON, a hatch out of the plan, one
  that names an object that is not there, or that names a hatch or a
  dimension.
- **Limits.** A hatch bounded by a block reference follows it when it moves,
  not when the block's contents are edited. Several objects changed one by one
  in one undo step, as a coordinate typed in Properties for some lines, are
  followed at each of them: if the boundary is open between two, the hatch
  stops following it. The loop of a spline, or of an arc of an ellipse, is
  made of chords once it is found again.
- **Checked** with the associative hatches of the public samples: all follow
  their objects, moved, at the same size. Written to DWG and DXF and read
  again, ours still follow, and in ProgeCAD too
  ([report](../../testing/progecad-hatches.md)). Not checked yet in AutoCAD.
- **Cost** on the development machine, with 1,600 rooms of a hatch and a
  column each: opening the drawing, 18 ms, 14 before; saving it, 36 ms, 30
  before; moving all of it, 52 ms, 26 before; moving the walls and columns
  without the hatches, 65 ms, 13 before, when these stayed behind; moving a
  single room, 0.05 ms. A change that touches no boundary costs the same. On the
  reference machine (the same report): moving all of it, 104 ms, 40 before;
  the walls and columns alone, 154 ms, 29 before, and 68 since their loops are
  read without drawing them
  ([report](../../testing/reference-machine/2026-12-27/walls-with-hatches.txt));
  a single room, 0.1 ms.

1. **The patterns and the generator:** the `.pat` reader and writer, the
   bundled file, the generator in `arq-geometry`.
2. **The manager** and its dialog to make patterns (D2), from the approved
   mockup. In two if it comes out large: by lines, then from a drawing.
3. **Hatches of a drawing seen whole** (D3): 3a patterns and solid fills;
   3b gradients and background color.
4. **HATCH**: 4a the command line; 4b the ribbon tab, from its mockup; 4c the
   manager's pages of solids and gradients.
5. **Changing a hatch** (D5): 5a its look, in the tab and by HATCHEDIT; 5b
   its boundaries, made again and changed, and EXPLODE; 5c Properties and the
   palettes' tool.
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
- The set of patterns is entirely ours, and grows with each release.
- A hatch made here keeps its lines in the file, so AutoCAD and ProgeCAD draw
  it without having the pattern. To choose the pattern again there, its
  `.pat` is exported from here (D2).
- Whoever has AutoCAD's or an office's `.pat` imports it. The application
  never ships it.
- Hatches are the heaviest thing a plan draws. Deliveries 3 and 4 are
  measured before and after, and delivery 3 on the reference machine too,
  since it touches the GPU.
- The same generator later serves plotting (04.6) and the materials of BIM
  objects in section, which take their pattern from D1 and D2.
