# 0066. Points, DIVIDE and MEASURE, REGION and BOUNDARY

Date: 2026-12-22 · Status: Proposed (the maintainer's choices, 2026-12-22: the scope, the order, the objects and one ADR for the three) · Milestone 02.26 · Builds on [0018](0018-native-format.md) (the own internal model), [0024](0024-3d-document-model.md) (the ACIS writer, EXTRUDE erasing its profiles), [0032](0032-owned-planar-booleans.md) D3 and [0033](0033-owned-booleans-milestone.md) D5 (`Region` and `CurvedRegion` in `arq-geometry`), the path array's stationing by true length ([design](../../design/path-array.md)), [0016](0016-editing-workflow.md) D9 (each command's Spanish name), [0010](0010-geometry-conventions.md) (degrees at the boundary)

## Context

The maintainer asked for DIVIDE, REGION and BOUNDARY (Spanish CONTORNO),
with AutoCAD's workflows as the reference (2026-12-22). A scan of the
repository the same day found:

- **Points.** A POINT read from a drawing is drawn as a dot. PDMODE and
  PDSIZE are not applied, and there is no POINT command. DIVIDE's points
  would hardly be seen.
- **Measuring along a curve.** Lines, arcs, circles, ellipses and splines
  give their length and a point at a distance. The path array already
  places items by true length along lines, arcs and open polylines.
- **Regions.** A REGION read from a drawing is drawn from its ACIS data.
  `arq-geometry` has regions and their booleans, with straight and curved
  contours. The ACIS writer that EXTRUDE uses writes planar faces bounded
  by segments and arcs, but no NURBS yet.
- **Closed loops.** No code finds the closed loops a set of touching
  objects makes, or the loop around a point. HATCH is read and drawn, but
  there is no HATCH command whose boundary detection could be reused.

## Decision

### D1 — Points: POINT and the point style

- **POINT** (`PUNTO`) as AutoCAD's:
  - it says `Current point modes: PDMODE=… PDSIZE=…`, then asks
    `Specify a point:`;
  - the ribbon's Multiple Points repeats it until Esc, through AutoCAD's
    MULTIPLE, which runs any command again each time it ends (a command
    that asks nothing runs once);
  - the point is made on the current layer, at the current elevation.
- **The point style** is the drawing's PDMODE and PDSIZE, kept in its
  header as AutoCAD keeps them, and applied to every point drawn, as
  AutoCAD's:
  - PDMODE's figures are 0 a dot, 1 nothing, 2 a cross, 3 an X and 4 a
    tick, plus 32 a circle, 64 a square and 96 both;
  - PDSIZE > 0 is a size in drawing units, 0 is 5 % of the view's height,
    and < 0 is that percentage of the view's height;
  - points sized by the view follow the zoom at once, where AutoCAD's
    wait for a REGEN.
- **The Point Style dialog** (`PTYPE`, alias `DDPTYPE`) as AutoCAD's:
  - its 20 figures;
  - the size, set relative to the screen or in absolute units;
  - OK sets both variables in one undo step;
  - without an interface (scripts), it asks for PDMODE and PDSIZE.
- **PDMODE and PDSIZE** can be typed as AutoCAD's system variables, each
  one undo step.
- The Spanish names are PUNTO and TIPOPUNTO (maintainer, 2026-12-22);
  DDPTYPE and MULTIPLE keep their English names.
- **Delivery 2 (2026-12-22):**
  - the core draws each point as its figure, through `Shape::Marker`, in
    the CPU, GPU and outline renderers; the GPU scene rebuilds its
    geometry when the view's height changes while points are sized by it;
  - Home › Draw's slide-out panel, under the group's name, holds Multiple
    Points and Point Style… (ADR 0061 D7's panel, which now takes commands
    as well as controls);
  - Draw › Point › Single Point / Multiple Points, Format › Point Style…;
  - their icons follow, after review;
  - points in shaded 3D views still show as a small cross.

### D2 — DIVIDE and MEASURE

- **DIVIDE** (`DIVIDE`):
  - prompts: `Select object to divide:`, then `Enter the number of
    segments or [Block]:`, 2 to 32767;
  - it marks N − 1 points along an open object and N along a closed one,
    at equal true lengths.
- **MEASURE** (`GRADUA`):
  - prompts: `Select object to measure:`, then `Specify length of segment
    or [Block]:`;
  - the length can be typed or shown by two points;
  - it marks from the end nearer the point the object was picked at, every
    length along it, and leaves the remainder at the far end.
- **Block,** in both:
  - prompts: `Enter name of block to insert:`, then `Align block with
    object? [Yes/No] <Y>:`;
  - a block of the drawing is inserted at each mark, turned to the curve's
    tangent when aligned.
- **Objects:** lines, arcs, circles, ellipses and their arcs, lightweight
  polylines open or closed, and splines.
- **Where a closed object starts, as AutoCAD's:** a circle at its angle 0,
  a closed polyline at its first vertex, a closed ellipse at its major
  axis.
- The marks are new points or block references on the current layer. The
  object is not changed. Together they are one undo step and become the
  Previous selection.
- **Where the code goes:**
  - the stationing is in `arq-geometry`, shared with the path array, by
    true length and never by drawn chords;
  - the placement is one operation in the core;
  - the prompts are in Python.
- **Delivery 3 (2026-12-22):**
  - `arq-geometry`'s `Course` stations every object listed, a polyline's
    clockwise arcs run their own way, and gives each mark the direction
    the curve runs there (the outgoing piece at a vertex);
  - MEASURE marks neither end of an open object, nor the start of a
    closed one again; a mark within roundoff of the far end is that end;
    to compare with ProgeCAD;
  - an object of any other kind is refused at the pick, and asked for
    again;
  - DIVIDE's count is a whole number from 2 to 32767, as AutoCAD's
    message says; MEASURE refuses a length making more than 32767 marks;
  - aliases DIV and ME; the Spanish name of MEASURE is GRADUA, DIVIDE
    keeps its name;
  - Home › Draw's slide-out panel and Draw › Point hold Divide and
    Measure, with their icons.

### D3 — The closed-loop finder

One finder in `arq-geometry`, used by REGION and by BOUNDARY:

- it splits the given curves where they cross or touch;
- it chains their pieces end to end into closed loops;
- it turns as far left as possible at each junction, as the region
  booleans chain their pieces, so loops that touch at a point stay apart.

**Only BOUNDARY splits (maintainer, 2026-12-22).** REGION joins objects
only where their ends meet, as AutoCAD's: objects that cross past each
other make no loop. The finder therefore chains by ends first
(`closed_loops`, delivery 4); BOUNDARY splits the curves before chaining
them (delivery 5).

The finder gives exact contours, segments and arcs, as `CurvedRegion`
keeps them, and the tolerance is the model's.

### D4 — REGION

- **REGION** (`REGION`): `Select objects:`, then it reports `N loops
  extracted.` and `N Regions created.`, as AutoCAD's.
- **What it accepts:**
  - closed polylines and circles;
  - chains of lines, arcs and open polylines whose ends meet;
  - a chain that crosses itself is refused, as AutoCAD's.
- **Nested loops are not subtracted.** Each loop is a region of its own.
  SUBTRACT later makes the holes, as in AutoCAD.
- **The region is written in ACIS:** one planar face per loop, by the
  writer EXTRUDE uses. AutoCAD and ProgeCAD read it as theirs, and it is
  drawn as a region read from a drawing.
- **The objects that made the regions are erased,** as AutoCAD's DELOBJ
  does by default and as EXTRUDE erases its profiles. They are kept when
  DELOBJ is 0.
- One undo step.
- **Delivery 4 (2026-12-22):**
  - **Joining.** `closed_loops` joins only by ends, as D3 says. A closed
    polyline or circle is a loop of its own, and an object is in at most
    one loop. Objects at different heights do not join. Each loop is
    checked by the kernel, `Body::region`, as EXTRUDE checks its profile.
  - **Rejected.** A closed object that makes no region is reported as
    AutoCAD reports it, `N closed, degenerate or unsupported objects
    rejected.`. So are the objects of a loop that crosses itself.
    Examples of closed objects that make no region: one that crosses
    itself, a closed ellipse or spline (D6), a circle not in plan. Open
    objects in no loop, and anything that is not a curve, are left out
    without a word.
  - **The ACIS.** One lump, shell and face, on a plane facing +Z, its loop
    counterclockwise. The face is written `double out`, as AutoCAD writes
    a region's.
  - **The layer.** Each region goes on the layer of its loop's first
    object, as EXTRUDE's solids go on their profile's.
  - **DELOBJ is 0 or 1 (maintainer, 2026-12-22).** That is what the
    drawing keeps. The DELOBJ command takes AutoCAD's 2 and 3 as 1 and
    refuses its negative values, which ask each time. EXTRUDE follows
    DELOBJ too.
  - **Where to find it, as AutoCAD.** REGION is in the slide-out panel of
    Home › Draw and under Draw › Region. Its icon is a translucent orange
    face, a new kind of shape in the house style for Draw icons. Its
    alias is `REG`; the command keeps the same name in Spanish.

### D5 — BOUNDARY

- **BOUNDARY** (`CONTORNO`), alias `BO`. Its dialog, Boundary Creation, as
  AutoCAD's:
  - Pick Points;
  - Island detection, on by default;
  - the object type, Polyline or Region;
  - the boundary set, the current view or the objects chosen with New.
- **-BOUNDARY** asks the same on the command line.
- **Each point picked inside:**
  - the finder gives the smallest loop around the point, among the
    boundary set's objects;
  - with island detection, it also gives the loops inside that one;
  - each loop becomes a closed polyline with its arcs, or a region;
  - Enter ends.
- **It reports** `BOUNDARY created N polylines` (or regions). A point in
  no closed loop is reported, as AutoCAD reports it, and changes nothing.
- **The objects are kept.** The new boundaries go on the current layer,
  in one undo step.
- **Delivery 5a (2026-12-22):** the finder and -BOUNDARY. The
  maintainer split delivery 5 in two: 5a is the core and the command line,
  5b the dialog. Until 5b, BOUNDARY runs -BOUNDARY's prompts.
  - **Splitting.** `boundary_around` splits the boundary set's lines and
    arcs where they cross, touch or overlap, drops repeated pieces and
    the dangling ones, and traces every face by the leftmost turn. The
    loop is the smallest face round the point. Pieces of one line or arc
    are joined again, so a side cut by another object stays one side of
    the polyline.
  - **Islands.** Each group of objects not touching the loop, lying in it
    and in no smaller face of the other groups, gives its outline. An
    island inside an island is the inner island's own pick.
  - **Heights.** Objects at different heights bound nothing together. The
    polyline takes the objects' height as its elevation.
  - **The prompts, AutoCAD's.** `Pick internal point [Advanced
    options]`; Advanced options asks for `Boundary set`, `Island
    detection` or `Object type`, as AutoCAD's command line does, and goes
    back to picking. The options are kept until the drawing is closed.
    Each pick says `Analyzing the selected data...` (and `Analyzing
    internal islands...` with islands); a point in no loop says `No
    closed boundary was found around that point.`
  - **The boundary set.** Everything in the current view, as AutoCAD's
    default, or everything when the view is not in plan; New takes the
    objects selected.
  - **All or nothing.** The loops are found before anything is made; the
    same loop picked twice is made once.
  - **Where to find it, as AutoCAD.** BOUNDARY is in the slide-out panel
    of Home › Draw, before Region, and under Draw › Boundary…. Its icon
    (maintainer's choice, 2026-12-22) is an outline with an island, the
    face between them in translucent orange and the internal point picked
    in it.
- **Delivery 5b (2026-12-22):** the Boundary Creation dialog, from the
  mockup the maintainer approved on the canvas. BOUNDARY shows it;
  -BOUNDARY, and BOUNDARY without an interface, keep the prompts.
  - **The fields, AutoCAD's.** Pick Points; Island detection; Boundary
    retention, with Retain boundaries checked and greyed, since BOUNDARY
    keeps what it makes (only HATCH may leave it off); the object type;
    the boundary set, Current viewport or Existing set, the latter
    offered once New has selected one; OK and Cancel.
  - **Select Objects, as HATCH's (maintainer, 2026-12-22).** Beyond
    AutoCAD's BOUNDARY, the dialog also takes the closed objects
    themselves: each closed polyline, circle, or open polyline whose ends
    meet gives its own boundary. Objects that are open, cross themselves
    or are not supported yet (D6) are reported, `N open or unsupported
    objects rejected.`, and nothing is made of them.
  - **The flow, AutoCAD's.** Pick Points and Select Objects hide the
    dialog; Enter makes the boundaries and ends the command, without
    showing the dialog again, and Esc makes nothing. New selects the set
    and shows the dialog again. OK alone keeps the options; Cancel changes
    nothing. The dialog and -BOUNDARY share the drawing's options.
  - **Icons.** Pick Points shows BOUNDARY's icon; Select Objects and New
    a new select-objects icon in `icons_tools/`, the selection window in
    orange and the arrow in grey.

### D6 — What waits

- **Ellipses and splines in REGION and BOUNDARY,** until the ACIS writer
  writes NURBS (maintainer, 2026-12-22). DIVIDE and MEASURE take them
  from the start: they only read the curve.
- **HATCH** may later reuse the finder for its boundaries. It is not part
  of this ADR.

### D7 — Deliveries

One pull request each, in the maintainer's order (2026-12-22):

1. **This ADR,** with the 02.26 row of the roadmap.
2. **POINT, the point style and the Point Style dialog,** with the ribbon
   (Home › Draw) and the Draw and Format menus.
3. **DIVIDE and MEASURE,** with their Block option, in Home › Draw.
4. **REGION:** the closed-loop finder, writing ACIS regions, DELOBJ.
5. **BOUNDARY,** in two (maintainer, 2026-12-22):
   - 5a: picking a point inside, and islands; polylines or regions;
     -BOUNDARY;
   - 5b: the Boundary Creation dialog.

Each delivery is compared with AutoCAD's samples and with ProgeCAD on the
Windows laptop, where the maintainer checks that the points, regions and
boundaries made here open there as AutoCAD's.

## Consequences

- Points read from a drawing are drawn with the drawing's point style, as
  AutoCAD draws them. Drawings with PDMODE other than 0 look different from
  today, and the same as in AutoCAD.
- The closed-loop finder becomes the base of BOUNDARY, of HATCH's boundary
  later, and of any command that needs a region from drawn objects.
- Regions made here are bodies in ACIS, as AutoCAD's, so they reach UNION,
  SUBTRACT and INTERSECT, EXTRUDE once it takes regions, and the codec
  without a new entity kind.
- Points sized by the view are drawn at a size that depends on the view.
  The viewport draws them by their view's height, so they are recomputed
  on zoom, and their cost is measured on the reference machine with many
  points. There
  (2026-12-27, [report](../../testing/reference-machine/2026-12-27/selection-and-points.txt))
  10,000 figures take one 60 Hz frame on the GPU and 37 to 49 ms on the CPU;
  100,000, 44 ms and about 300; dots, the same as before.
