# 0016. Editing workflow: selection, snaps, grips, first commands

Date: 2026-10-14 · Status: Accepted · Builds on [0006](0006-i18n.md),
[0010](0010-geometry-conventions.md), [0011](0011-document-model-and-transactions.md),
[0013](0013-application-shell.md), [0015](0015-workspaces.md)

## Context

Milestone 2.4 shows drawings; 2.5 makes them editable: selecting, picking
points precisely, drawing lines, circles and arcs, and transforming what
is selected. The core edits only lines, circles and arcs, but the
maintainer's real drawings are mostly blocks (INSERT) and lightweight
polylines (one has 21 blocks, 20 polylines and 8 lines in model space), so
with that limit almost nothing in them could be moved. Users know AutoCAD;
its conventions are the reference unless a decision below says otherwise.

## Decision

Each choice marked *(maintainer)* was made by the maintainer on 2026-10-14.

### D1 — What can be transformed *(maintainer)*

Move, rotate, scale, mirror and copy work on **lines, circles, arcs, blocks
(INSERT) and lightweight polylines (LWPOLYLINE)**; the last two move from
milestone 2.7 to here, transformed **as a whole**:

- INSERT: insertion point, rotation and scale factors, through the codec's
  transformation, which carries the block's attributes along (a mirror
  leaves one scale factor negative; the block is drawn mirrored as in
  AutoCAD). Block arrays (MINSERT) are transformed too since 2026-11-23, their row
  and column spacing taken where the transformation takes it.
- LWPOLYLINE: vertices and bulges (a mirror flips the bulges' sign); its
  elevation is kept.
- Since 2026-12-10 (maintainer), the simple kinds the codec carries
  whole: **hatches** (boundaries, seed points, pattern angle, scale and
  origin), **points**, **2D solids and traces** and **2D polylines** lying in
  the plan; **3D polylines, 3D faces, rays and construction lines** wherever
  they lie, in world coordinates. MOVE with a hatch in the selection had
  stopped with "cannot be transformed yet: HATCH".
- A copy is a new entity with the original's properties; links it cannot
  share (reactors, an extension dictionary, cached proxy graphics) are left
  out, and a block's attributes get handles of their own.

Editing polyline vertices, exploding and editing a block's content stay in
2.7. Every other kind (dimensions, leaders…) can be selected, erased
and given another layer or color; transforming or copying one fails the
whole operation with a clear message until its phase. Scaling is uniform.

### D2 — Picking and selection queries in Rust

The core answers, for every drawable entity (blocks as a whole, from the
drawing primitives of ADR 0013 D5.2):

- `pick(point, aperture)`: the entity whose drawn geometry passes closest
  to the point within the aperture (world units), topmost on ties;
- `select_window(area, crossing)`: entities wholly inside the area
  (window), or whose geometry touches it (crossing) — exact, not by box;
- `select_window_polygon(points)`, `select_crossing_polygon(points)` and
  `select_fence(points)`: the same for a polygon that does not cross
  itself, and what a fence's segments meet *(2026-12-10)*.

Entities on off or frozen layers are never picked; on locked layers they
are picked but every operation refuses them (as today). Queries still scan
(ADR 0011 D3.8): the spatial index comes in 2.6. Budget: a hover answer on
the reference machine within one frame for the maintainer's drawings
(a few thousand entities); benchmarks record it for 100,000.

### D3 — Selection, as AutoCAD *(maintainer)*

- A click **adds** the entity under the cursor; **Shift+click removes** it;
  **Esc** empties the selection.
- Dragging **left to right** is a **window** (blue, solid: what lies wholly
  inside); **right to left** a **crossing** (green, dashed: whatever it
  touches).
- As AutoCAD's since 2015 *(maintainer, 2026-12-10)*: a **click in empty
  space** starts a rectangle that the **next click** ends, window or
  crossing by the same rule, wherever that click lands; Esc forgets the
  first corner. **Pressing in empty space and dragging** draws a **lasso**
  in the plan view: a window lasso when the drag starts to the right, a
  crossing lasso to the left, and **Space** cycles window, crossing and
  fence while the button is held. A lasso crossing itself selects nothing
  and says so. Options > Selection's **Allow press and drag for Lasso**
  (on by default) turns it off, the drag then drawing the rectangle; a
  drag too short for a lasso, and any drag outside the plan view, draws
  the rectangle too. Shift with any of them removes.
- Selecting first and then running a command (noun–verb) and running a
  command that asks "Select objects:" (verb–noun) both work; at that prompt
  the same gestures apply and Enter ends the selection. An editing command
  empties the selection when it finishes.
- At "Select objects:", `ALL` (everything that can be selected), `L` (the
  last entity drawn) and `P` (the previous editing command's selection)
  add to the selection *(maintainer, 2026-10-15)*. Every "Select objects:"
  also takes, typed, `W` and `C` (a window or crossing by two corners),
  `WP` and `CP` (a window or crossing polygon) and `F` (a fence), each
  drawn as it is given; `R` turns selecting into removing ("Remove
  objects:") until `A`; `U` takes back the last operation of the prompt,
  a click, a rectangle or lasso, or a typed option *(maintainer,
  2026-12-10)*.
- Entities on locked layers are left out of an editing command with a
  message ("2 were on a locked layer."), as in AutoCAD, and the command
  goes on with the rest *(maintainer, 2026-10-15)*.
- While a command asks for the point that completes a move, copy,
  rotation, scaling or mirroring, the selection is drawn following the
  cursor, transformed as that point would leave it, as part of the
  overlay *(maintainer, 2026-10-15)*.
- Keys typed while the viewport has the focus go to the command line, as
  in AutoCAD.
- The selection is per document, in Python (`Session`), published as
  `SelectionChanged`.

### D4 — How selection looks *(maintainer)*

As OpenCADStudio: what is selected is drawn in **blue** with its grips as
blue squares; whatever the cursor rests on is **highlighted** before the
click (drawn thicker). Window and crossing rectangles are translucent blue
and green; lassos and polygons are outlined in the same colors, solid for
a window and dashed for a crossing, a fence dashed green and open. All of it is an overlay painted over the rendered image with the
camera's transform, so hovering and selecting never re-render the drawing.

### D5 — Object snaps and ORTHO *(maintainer)*

- **Running object snaps**, on and off with **F3** and from the status bar,
  where the active modes are chosen: Endpoint, Midpoint, Center, Quadrant,
  Intersection, Perpendicular, Tangent, Nearest (the kinds of
  `arq-geometry`'s snaps); since milestone 02.16 (2026-12-07) also
  Geometric Center, Node and Insertion, in AutoCAD's order. Endpoint,
  Midpoint, Center and Intersection are on by default. Since milestone
  02.16 (2026-12-07) the Drafting Settings window (`DSETTINGS`; `DS`, `SE`,
  `OS`, `OSNAP`) chooses them too, in its Object Snap tab, also reached from
  the status bar's snap menu and the Shift + right-click one without ending
  the command running. Whether they are on and which are the **user's**,
  kept in the application's settings as AutoCAD keeps `OSMODE`, not in the
  drawing: as their keys, not `OSMODE`'s bits, so a snap added later needs
  none, and a key a version does not know is left out.
- At a point prompt, typing a mode's English key (`END`, `MID`, `CEN`,
  `GCE`, `NOD`, `QUA`, `INT`, `EXT`, `INS`, `PER`, `TAN`, `NEA`, `APP`,
  `PAR`)
  forces it for that point, and `NON` (or `NONE`) turns the snaps off for
  it. Since milestone 02.16 (2026-12-07), `FROM` (a base point, then an
  offset from it) and `M2P` (or `MTP`: the middle of two points) give the
  point from others, and Shift or Ctrl + right-click opens AutoCAD's object
  snap menu with all of them, which types the chosen key on the command
  line.
- Snaps work on blocks and polylines too, through their drawn segments, and
  between any two entities for intersections. They are computed in Rust
  within an aperture in pixels around the cursor; the marker is AutoCAD's
  glyph for the kind, with its translated name beside it.
- **Apparent intersection** (`APP`) *(milestone 02.16, 2026-12-07)*: where
  two of what is drawn seem to cross as they are seen. In the plan that is
  where they cross, so it finds what Intersection finds, under its own name
  when Intersection is off. In a 3D view (ID's points in space) it is the
  point of the nearer of the two where its picture crosses the other's:
  exact between straight edges, and between a straight edge and a circle's
  arc (the plane through the edge along the line of sight cuts the
  circle); between two circles' arcs, refined by Newton's method from where
  their chords cross; ellipses, splines and a solid's other curved edges
  by the chords they are drawn with. At one place a point snap (an end, a
  middle) wins over it. The extended apparent intersection of two
  objects' extensions comes later.
- **AutoSnap** *(milestone 02.16, 2026-12-07)*, as AutoCAD shows it, set
  in Options > Drafting (the user's, as `AUTOSNAP`, `APBOX` and
  `APERTURE` are AutoCAD's, not the drawing's): the **marker**; the
  **magnet**, which locks the crosshair onto the snap point; the
  **tooltip**, the snap's name in a box in the theme's tooltip colors
  below and to the right of the crosshair (above or to the left where the
  view ends), the tracking tooltip boxed alike; the **aperture box** round
  the crosshair at a point prompt with snaps on, off at first; the
  marker's size and the aperture's. Snaps keep working with the marker,
  tooltip or magnet off. **Tab** (Shift + Tab back) steps through every
  snap under the cursor, in the order the first is chosen, each place
  once, in the plan and in the 3D views, over the drawing or on an empty
  command line; the one stepped to stays while the cursor rests on the
  same snaps, and a click takes it.
- **ORTHO**, on and off with **F8** and from the status bar, keeps the next
  point horizontal or vertical from the last one.
- **Polar tracking** *(milestone 02.17, PR 1, 2026-12-07)*, on and off with
  **F10** and from the status bar, on at first; ORTHO and polar tracking
  turn each other off, as AutoCAD's. With a last point, the cursor near a
  multiple of the **increment angle** (`POLARANG`, 90° at first; the
  status bar button's right-click menu offers AutoCAD's 90, 45, 30, 22.5,
  18, 15, 10 and 5), counted counterclockwise from the X axis, goes onto
  that path, drawn dotted, with the tooltip `Polar: 70 < 90°`; along the
  axes the point keeps its other coordinate exactly. A distance typed
  alone then follows the path, not the cursor. A snap point wins over the
  path; an acquired point's path crossing it near the cursor gives the
  crossing, and one lying along it is named instead. On and the
  increment are the user's, kept with the application's settings as
  AutoCAD keeps `AUTOSNAP` and `POLARANG`, the increment in degrees.
  The Drafting Settings window's **Polar Tracking tab** *(PR 2,
  2026-12-08)*, before Object Snap as AutoCAD's, opened by the POLAR
  menu's last item, Tracking Settings: polar tracking on; the increment,
  AutoCAD's eight and 1° offered (maintainer, 2026-12-10) or any typed
  above 0° and below 360°; up to ten **additional angles**
  (`POLARADDANG`), each tracked alone, not its multiples, while used:
  typed in a field and added with Add or Enter, which turns their use
  on, a repeated one refused, and one the POLAR menu offers as an
  increment (maintainer, 2026-12-10), and a count shown, edited in place by a
  double click, taken off with Delete; each has its own check box, to turn
  it off without taking it off the list, and the POLAR menu lists them
  after the increments, marked as the user's (`33° (C)`, `(P)` in
  Spanish, the mark to be settled), to turn each off and on there too,
  one turned on turning their use on (maintainer, 2026-12-10); **object snap tracking** only horizontal and vertical, or
  along every polar angle while polar tracking is on (`POLARMODE`'s
  "track using all polar angle settings"), measured from the X axis; and
  the polar angles measured **absolute** or **relative to the last
  segment**, the one between the command's last two points, from the X
  axis while there is none, with the tooltip `Relative Polar: 10 < 90°`.
  An angle that is not one keeps the window open, saying which. All are
  the user's, as AutoCAD keeps them. PolarSnap, a kind of snap (F9),
  comes with the grid and snap (milestone 02.18; maintainer, 2026-12-07).
- **Object snap tracking** *(milestone 02.16, 2026-12-07)*, on and off with
  **F11**, from the status bar and in Drafting Settings, on at first and
  kept in the user's settings as AutoCAD keeps `AUTOSNAP`:
  - with the running snaps on, resting the cursor on a snap point for a
    moment (400 ms) **acquires** it, shown by a small plus; resting on it
    again lets it go; at most seven are kept, and all are let go when the
    command ends;
  - each acquired point gives a horizontal and a vertical **alignment
    path** (AutoCAD's "track orthogonally only"); a path within the
    aperture takes the point onto it, two crossing near the cursor give
    their crossing; the paths are drawn dotted and a tooltip gives each
    one's snap, distance and angle (`Endpoint: 25 < 90°`);
  - **Extension** (`EXT`) and **Parallel** (`PAR`), running snaps and typed
    keys like the others: an endpoint acquired at the end of a line or arc
    also gives its extension, past the line's end or round the arc's
    circle; resting on a line acquires its direction, and once there is a
    last point, the path through it parallel to the line is offered;
  - a snap point under the cursor wins over tracking, and tracking over
    ORTHO;
  - in the plan, at the commands' point prompts; not yet for ID's points
    read in space nor in the 3D views.

  The core finds the line or arc under the cursor, blocks' and polylines'
  segments included and texts' letters left out
  (`Document::track_curve`); acquiring and the paths are the
  application's, as ORTHO is.

### D6 — Typing points and values *(maintainer)*

AutoCAD's syntax, angles in degrees at this boundary (ADR 0010):
`x,y` absolute; `@dx,dy` relative to the last point; `@distance<angle`
relative polar; `distance<angle` absolute polar; a lone distance goes that
far in the cursor's direction (direct distance entry). On an empty command
line, Enter or Space repeats the last command; Space works as Enter, as in
AutoCAD.

*Update (2026-12-15, maintainer):* AutoCAD's prefixes are read too: `#`
marks a point absolute (`#x,y`, `#distance<angle`), as AutoCAD's Dynamic
Input writes it, and `*` puts it in world coordinates (`*x,y`, `@*dx,dy`),
the same as the coordinates typed while there is no UCS. A Z typed at a
point on the XY plane (`x,y,z`) is still dropped, and the command line now
says so; ID keeps it. Dynamic Input itself is a later decision (ADR 0062).

### D7 — Multifunction grips *(maintainer)*

Grips show on selected entities (up to a limit, as AutoCAD's
`GRIPOBJLIMIT`, 100 by default): line ends and midpoint; circle center and
quadrants; arc ends, midpoint and center; one grip for a block (its
insertion point) and one for a polyline (its first vertex), which only move
them until vertex editing (02.8).

Clicking a grip makes it **hot** (red). Its first mode is **Stretch**
(a line's end moves, a circle's quadrant changes the radius, a midpoint or
center moves the entity); **Space or Enter** cycles **Stretch → Move →
Rotate → Scale → Mirror** around the hot grip, with the options Base point,
Copy (each pick makes a copy), Undo and eXit, and Reference in Rotate and
Scale (see D8's update). Every grip edit is one undo
step; with Copy, the copies made in one session of the grip are one step.

Details settled when building it (step 2.5.7): grips show only while no
command runs (or a grip edit), and not for entities on locked layers. The
core computes them (`grips`) and edits a line, circle or arc in place
(`set_entity_geometry`). Stretching an arc's end keeps its other end and
its midpoint. Move, Rotate, Scale and Mirror apply to every selected entity
that can be transformed. With Copy, Enter ends the grip edit instead of
cycling. The selection stays after the edit, as in AutoCAD.

Update (2026-10-17, milestone 02.8, PR #35): a lightweight polyline now shows
a grip at every vertex, and stretching one moves only that vertex
(`set_polyline_vertex`, one undo step); Move, Rotate, Scale and Mirror still
transform the whole polyline.

### D8 — First commands

`LINE` (Undo, Close), `CIRCLE` (center and radius or Diameter, 2P, 3P),
`ARC` (three points; Start, Center, End), `MOVE`, `COPY` (multiple),
`ROTATE` (angle), `SCALE` (factor), `MIRROR` (erase the source or not),
`ERASE`, with AutoCAD's aliases (`L`, `C`, `A`, `M`, `CO`/`CP`, `RO`, `SC`,
`MI`, `E`). The core gains `copy_entities`. Commands that combine operations
use groups (ADR 0011 D3.9).

Update (2026-12-09, maintainer): `ROTATE` and `SCALE` take AutoCAD's whole
flow. ROTATE first says how angles go (`ANGDIR=counterclockwise
ANGBASE=0`); after the base point, `Specify rotation angle
[Copy/Reference] <0>` or `Specify scale factor [Copy/Reference] <1>`, the
last answer the default. **Copy** turns or scales a copy and leaves the
source, the copy and its change one undo step; typed again, the source
itself. **Reference**: the reference angle or length, typed or shown by
two points (the first anywhere, the second from it), then the new one,
typed, shown from the base point, with the preview turning from the
reference or growing by the ratio, or with **Points** by two points
anywhere; the objects turn by the difference or grow by the ratio. Every
reference and new value is remembered as the next default. The Rotate
and Scale grip modes offer Reference too, after Undo as AutoCAD's: once
given, each answer is the new angle or length, until the mode changes.

### D9 — Command names in Spanish *(maintainer)*

Commands are written, documented and tested in English, and each one gets
its Spanish name in the same step that creates it, not later
*(maintainer)*: the Spanish pack adds AutoCAD's Spanish names and aliases
(`LINEA`, `CIRCULO`, `ARCO`, `DESPLAZA`, `COPIA`, `GIRA`, `ESCALA`,
`SIMETRIA`, `BORRA`…) in `locales/es/commands.json`, starting with the
commands of 2.4 (`NUEVO`, `ABRIR`, `GUARDAR`, `CAPA`…). As ADR 0006 requires, English names
and aliases always work, `_LINE` forces English, and a pack may add a name
but never shadow an English name or alias; a test checks it. Short Spanish
aliases are added only where AutoCAD's English aliases do not use the
letters (`CA` for `CAPA`, but not `B`, `D` or `H`, which are `BLOCK`,
`DIMSTYLE` and `HATCH` in English), so no Spanish alias stops working when
an English command arrives; names are found with or without accents
(`CÍRCULO` finds `CIRCULO`) *(maintainer, 2026-10-15)*.

Every command has both names, always *(maintainer, 2026-10-25)*: a command
the maintainer asks for by its Spanish name gets its English name too, and
AutoCAD's English name, when it differs, becomes an alias (`IDPOINT` with
`ID`, `DISTANCE` with `DIST`). A Spanish name that is the English one, as
`ZOOM`, is left out of the catalog, since the English name already works.

### D10 — Editing from Properties *(maintainer)*

The property grid shows the selection: its kind as the caption ("Line",
"Circle", "*Varies* (3)" for mixed kinds). Editable for any selection,
mixed included: **Layer** (a list) and **Color** (a combo with a swatch:
ByLayer, ByBlock, the ACI colors, more colors…). Editable for lines,
circles and arcs: their **geometry numbers** (start and end; center and
radius; center, radius and start and end angles, in degrees). Derived values
(length, delta, angle, area, circumference) and the rest (linetype,
lineweight, a block's or polyline's data) are shown, not edited, until
their phase. Each edit is one undo step; a value the core refuses is
reported on the command line and the grid shows the drawing as it is.

## Consequences

- The maintainer's drawings become editable as a whole in 2.5; their
  contents (vertices, block definitions) in 2.7.
- The core grows: transforms for INSERT and LWPOLYLINE, `copy_entities`,
  `pick`, `select_window` and snap candidates; all bound to Python, typed,
  and tested in Rust and Python.
- The viewport gains an overlay layer; the drawing is re-rendered only when
  the document or the camera changes.
- Selection by scanning is measured now; if the budget fails on large
  drawings, the spatial index of 2.6 is moved earlier.

## Implementation notes

- **Inquiry commands (2026-10-25, maintainer):** `IDPOINT` (alias `ID`,
  AutoCAD's name; Spanish `IDPUNTO`) shows a point's coordinates, as `ID`
  has since step 2.5.4. `DISTANCE` (aliases `DI` and `DIST`, AutoCAD's
  name; Spanish `DISTANCIA`) asks for two points, with a rubber band from the
  first, and reports as AutoCAD does: the distance, the angle in the XY
  plane in degrees from 0 to 360 (ADR 0010), and the X and Y deltas. Both
  take every way of giving a point (D6), and neither changes the drawing.
- **The status bar's switches (2026-10-25, maintainer):** OSNAP and ORTHO
  show their icons alone where the theme has them (the dark theme, for
  now) and their names otherwise. While on, each carries the panels'
  selection focus, as the ribbon's toggles. Their tooltips name them with
  their shortcuts (F3, F8). A right click on OSNAP chooses the running
  snaps; a click switches it. Under ORTHO a distance typed alone goes
  horizontally or vertically toward the cursor, as AutoCAD's direct
  distance entry; typed coordinates are kept as typed.
