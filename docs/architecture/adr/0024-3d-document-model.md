# 0024. The 3D document model: our B-rep, ACIS kept

Date: 2026-10-21 · Status: Accepted · Settles ADR 0014 question 4

> **Amended by [ADR 0035](0035-phase-structure.md) (2026-11-10):** the
> phases after 04 moved one number up (BIM and IFC, named here as phase
> 05, is now phase 06). The text below keeps its history.

## Context

ADR 0014 left open what the core edits in 3D, and how 3D solids (ACIS in
DWG) and IFC geometry meet. ADR 0019 gave the 3D value types and ADR 0020
the way to an owned kernel: built capability by capability, with reviewed
references as temporary backends behind an adapter.

Today a DWG's 3DSOLID, REGION, BODY and SURFACE carry ACIS data (SAT text
or SAB binary) that the engine keeps byte for byte; we draw their edges in
plan or a box, and edit none of them. Our own model owns layers, LINE,
CIRCLE and ARC (ADR 0018 D2, stage 1). AcadRust parses SAT and SAB into
records (`SatDocument`) and writes them back, and builds a few primitives
as SAT. Shaded 3D views need the GPU viewport of milestone 02.7, on hold
for the reference machine.

## Decision

Each choice marked *(maintainer)* was made by the maintainer on 2026-10-21.

### D1 — A solid is ours: a B-rep *(maintainer)*

The document represents a solid with ArqStudioCAD's own boundary
representation: bodies, lumps, shells, faces, loops, edges and vertices,
whose geometry is analytic (planes, cylinders, cones, spheres, tori, lines,
circles, ellipses) or NURBS (curves and surfaces). The types live in an
owned crate behind the kernel's contracts (ADR 0020 D4), built on
`arq-geometry`'s 3D values (ADR 0019); its name is set when it is created.
No engine or backend type appears in the document's or the core's API.

### D2 — ACIS is read into it and kept intact *(maintainer)*

- Reading a DWG translates each solid's ACIS records into our B-rep, in
  `arq-document`'s adapter, on AcadRust's SAT/SAB records.
- A solid not edited is saved with its original ACIS bytes, unchanged.
  Only an edited solid is written as ACIS generated from our B-rep, in the
  ACIS version its DWG version expects.
- A solid whose ACIS cannot be translated yet stays as now: kept byte for
  byte, drawn by its edges or box, not editable, and listed as such. No
  solid is ever lost or rewritten unasked (ADR 0017 D5).
- A mesh (tessellation) is a view of a solid, never the document's data.

### D3 — Truck is the first temporary backend *(maintainer)*

[Truck](https://github.com/ricosjp/truck) (Rust, Apache-2.0) is the first
backend that computes what the owned kernel cannot do yet (ADR 0020,
amendment 2): a Rust crate, no C++ bridge or extra packaging, on every
platform. Before it becomes a dependency it passes the master plan's
technology review (§16): exact version and crates, license, `cargo deny`,
build and size on the three platforms. OCCT stays a reference for
differential tests outside the product. A capability moves to the owned
kernel when its acceptance suite passes (ADR 0020 D5, D6).

### D4 — Read and see first, then create and edit *(maintainer)*

The 3D capabilities enter in this order, each as its own reviewed step with
its acceptance suite:

1. **Read:** ACIS to our B-rep: planar and analytic faces first, then NURBS
   (spline) surfaces and curves.
2. **See:** tessellate our B-rep; draw its edges in plan now, and shaded
   faces when the GPU viewport (02.7) arrives.
3. **Measure:** bounds, area, volume, centroid.
4. **Create:** primitives (box, cylinder, cone, sphere, torus, wedge),
   extrusion and revolution of 2D profiles.
5. **Edit:** move, rotate, scale and mirror a solid as a whole; then
   booleans (union, subtraction, intersection), first through the
   temporary backend.

### D5 — What waits

IFC geometry meets this model in phase 05 (ADR 0014 question 1): IFC solids
and surfaces map to the same B-rep and meshes stay views. 3D wireframe
entities with Z and user coordinate systems are a later step of 02.8, not
part of this ADR.

## Implementation notes

- **Step 1, read (2026-10-21):** the crate `arq-kernel` holds the B-rep
  (arenas of vertices, edges, coedges, loops, faces, shells and lumps named
  by typed ids) and the analytic geometry: lines and ellipses; planes,
  circular cones and cylinders, elliptic cylinders, spheres and tori. A body
  exists only after its check: indices, closed loops, and every vertex on
  its edges' curves and its faces' surfaces within ACIS's 1e-6, relative to
  the body's reach. `Document::solid` reads an entity's ACIS through
  AcadRust's records into it, or says why not (unreadable, not translated
  yet, invalid); the ACIS bytes are untouched.
- ACIS details met on the corpus: a cone or cylinder with a negative cosine
  has its normal toward the axis; a sphere or torus of negative radius, its
  normal inward; ACIS 1.x (R14) shells have no wire pointer; a body
  transform applies to row vectors (`p · R · s + t`).
- On LibreDWG's drawings 73 of 75 bodies read and check; the other two wait
  for spline geometry (a `spline-surface`, an `intcurve-curve`), the next
  step. The corpus test pins these counts.
- **Step 1b, NURBS (2026-10-22):** `arq-kernel` adds NURBS curves and
  surfaces (rational when weighted; de Boor evaluation, closest point by
  sampling and Newton refinement). B-spline curves (`intcurve`, `bs3`) and
  surfaces (`spline-surface`, `bs3-surface`) read through AcadRust's
  decoded nets: homogeneous control points, a surface's `v` varying
  fastest. All 75 bodies now read and check, and every body of the
  comparison corpus's 196 LibreDWG drawings, DWG and DXF. Offset and mesh
  surfaces wait (procedural geometry kept, not translated).
- The order of a spline surface's net (`v` fastest) is AcadRust's reading,
  not yet confirmed: the corpora hold only square nets with equal knot
  vectors, where both orders give the same surface. A net read in the
  wrong order fails the body's check, so the body stays kept and drawn as
  before, never wrong.
- **Step 2, see (2026-10-22):** a body's wireframe, like a 2D wireframe
  view: its edges, sampled within a chord tolerance, and isolines on its
  curved faces, as many as the drawing's ISOLINES (0 to 64). Cylinders and
  cones get generators; spheres meridians and the equator; tori circles
  both ways; NURBS surfaces interior iso-curves; planes none. An isoline
  is clipped to its face by ACIS's rule that a face lies to the left of
  its loops seen from outside, trusted only near the boundary (within
  0.15 of its size): farther, a curved surface may fold back and fool the
  rule, so the state is carried along the isoline from its sample nearest
  the boundary, and an isoline that never comes near the boundary is left
  out rather than guessed (a large face around a small hole may show
  fewer isolines than AutoCAD). Crossings are found by bisection.
- The plan view draws that wireframe instead of the bounding box, also for
  bodies inside blocks (the block's transform moves the points; the body
  itself is not transformed), and the bodies' extents are the drawn ones.
  Wireframes are cached by the hash of the ACIS data and the isoline
  count, so an edited body is never drawn from a stale one. A body that
  does not translate keeps its bounding box. Shading waits for the GPU
  viewport (02.7).
- **Step 3, measure, the kernel (2026-10-31):** `Body::mass_properties`
  gives a body's volume, surface area, centroid and bounds, in three pull
  requests: the kernel, then the document and the Python API, then
  MASSPROP (Spanish PROPFIS) on the command line, in the ribbon's new 3D
  tab; moments of inertia come later (maintainer, 2026-10-31), done
  2026-12-04 (step 3).
  - **How (maintainer, 2026-10-31):** integrating over each face's
    boundary on the edges' exact curves, not triangulating the faces. The
    divergence theorem turns the volume and the centroid into integrals
    over the faces; Green's theorem turns each face's integral over its
    parameters into one along its loops. The triangulation comes with
    shading (02.7) and will be checked against these measures.
  - Each surface has a chart: `(u, v)`, its derivatives and its inverse.
    Cones, cylinders and spheres close in `u`, tori both ways, a NURBS
    surface where its ends meet (its parameters swapped to put that way
    first). The 1-form along the loops is chosen periodic, so no seam
    enters the sums. A sphere's poles and a cone's apex add the line
    around them when the face holds them, which follows from how its
    loops wind around the axis, and, when they do not, from the sign of
    its area. A torus face whose loops wind both ways is refused.
  - Gauss–Legendre rules on the edges, cut at a spline's knots, are
    doubled until each quantity settles to `1e-11` of the body's size to
    its power; the finest rules to `1e-9`, where on a thin face rounding,
    not the rule, changes the moments, by different amounts on each
    system (2026-11-10, a sliver of a cone cut by a box, ADR 0033 delivery
    2.3b). The inner integrals are exact for planes, cones, spheres
    and tori; an elliptic section's settles on its own; a spline's is
    refined with the loops.
  - NURBS curves and surfaces now give their derivatives exactly, from
    their homogeneous form; the central differences they used before
    carried rounding noise of `1e-9`, above what the rules settle to.
  - A closed body's outward vector area is nothing: one that is not
    (within `1e-6` of its area) is refused as not closed, as sheets are.
  - The bounds are the edges' (exact for lines and arcs, sampled for
    splines), the apices and poles inside faces, and the points of
    spheres and tori that stand out inside their faces, told by the rule
    the isolines use; a spline face's own bulge is not sought yet.
  - **Checked:** solids built by hand with closed-form answers (a box,
    cylinders whole and halved, a cone to its apex, a sphere whole, as a
    hemisphere either way up and cut off its axis, a torus whole, halved
    either way up and in pieces whose loops wind round the tube, a
    frustum, an elliptic cylinder, a box with a spherical void, a box
    topped by a trimmed NURBS patch, a cylinder with a spline rim, an arc
    running against its curve) to `1e-10`; every 3DSOLID of LibreDWG's drawings (59)
    measures, and measures the same moved far away (to `2e-13`); the
    open sheets are refused.
  - **Against another application (2026-11-01):** ProgeCAD 2026
    Professional's MASSPROP on six of those solids (LUPREC 8, world UCS)
    agrees within its own accuracy: volumes within `1e-5`, centroids
    within `1e-5` of a solid's size, bounds within `1e-6`. Its results
    are the approximate ones: its centroids of symmetric solids stray from
    their centers by up to `6e-4`, and of ED, a tube of radii 19 and 16
    and length 70, it gives `23090.6568` where the closed form
    `π · 7350 = 23090.7060` is met here to `1e-10`.
  - **Precision (maintainer, 2026-11-01):** the application keeps its own
    precision, the highest it reaches, in every measure it shows and
    keeps. Only when importing from ProgeCAD or AutoCAD, or exporting to
    them, are values compared, or written, at that application's
    precision.
  - The kernel and `arq-geometry` are built optimized in development
    profiles too: the corpus test took minutes otherwise.
- **Step 3, measure, the document and the Python API (2026-11-03):**
  `Document::measure_solids` measures a selection together, as MASSPROP
  reports it: volumes and areas added, the centroid weighted by volume,
  the bounds joined.
  - **Block references hold what they measure (maintainer, 2026-11-01):**
    a reference counts the solids inside its block, nested blocks too,
    placed where each copy puts them (a MINSERT's rows and columns
    each), beyond AutoCAD, whose MASSPROP takes no block reference. One
    scaled unevenly along its axes is refused (a sphere would become an
    ellipsoid); a mirrored one is measured as its mirror image.
  - **Mirrors:** `Body::transformed` now takes a mirror. The loops turn
    the other way round their faces, a NURBS face's own normal is turned
    against its image's outside, and an arc's normal turns over so each
    parameter's point maps to its image; every solid of the kernel's
    tests measures the same mirrored, with its centroid and bounds
    mirrored.
  - **What is refused, and why:** no solid; an ACIS body not read yet;
    faces that do not close (sheets, regions) or cannot be integrated
    yet; an uneven scale. Each refusal names the chosen entity, so the
    command line can say which.
  - **Python:** `CadDocument.measure_solids(ids)` gives a
    `CadSolidMeasures` (the total as `CadMassProperties`, the count, the
    refusals as `(id, why, detail)` with `why` a stable name for the
    interface to translate), measured with the GIL released.
- **Step 3, measure, MASSPROP (2026-11-03):** MASSPROP (Spanish PROPFIS)
  reports the solids selected, block references' too: their count,
  volume, surface area (beyond AutoCAD's report), bounding box and
  centroid (maintainer, 2026-11-03). It takes solids on locked layers, as
  an inquiry, and says how many entities it left out and why.
  - **Precision:** volumes and areas show ten significant digits of
    their own value, coordinates ten of the selection's size, never more
    than a double keeps of them. The kernel refines each measure until it
    settles to 1e-11, so ten hold (nine on a thin face whose finest rules
    settle only to rounding, 1e-9).
  - **Where:** the ribbon's new 3D tab, its Analysis group, and Tools >
    Inquiry, as AutoCAD's.
  - **Inertia and the report file (2026-12-04):** with a density of 1,
    as AutoCAD's, MASSPROP reports the mass, the moments and products of
    inertia and the radii of gyration about the drawing's origin, and the
    principal moments and their directions about the centroid. The
    kernel integrates the six second moments of the volume by the same
    divergence theorem (`∫x² = ⅓∮x³n_x`, `∫xy = ½∮x²y n_x`), its
    closed forms a degree higher for them (cones and cylinders 4 by 4,
    spheres and tori 4 by 5), only when asked: `Body::mass_properties`
    is unchanged for the booleans and the rest. Moments are kept about
    each solid's centroid, for precision, and moved and added by the
    parallel axis theorem. Where principal moments are equal, the
    directions nearest the axes are reported. A solid whose inertia does
    not settle is still measured without it, and the report says so.
    A NURBS face's chart keeps the grid its points' parameters are
    looked for from, made once: Autodesk's conference room, whose 24
    NURBS solids MASSPROP took 237 s to measure, takes 50 s with the
    inertia too (development machine), the results unchanged.
    - **The file:** "Write analysis to a file?" writes AutoCAD's `.mpr`,
      for other CAD applications, so in their precision: every value
      with the drawing's LUPREC decimals (4 by default), as AutoCAD
      writes it; the screen keeps every digit that holds (maintainer,
      2026-12-04). Compared with ProgeCAD's on 2026-12-14: our values
      exact, ProgeCAD's approximate; the form differs, for the
      maintainer ([report](../../testing/massprop-mpr-progecad.md)).
- **Step 4, create, the plan (maintainer, 2026-11-03):**
  - **Built by us:** a new solid is built in our B-rep, and our own
    writer turns the B-rep into ACIS records, which AcadRust serializes
    as SAT or SAB for the drawing's version (D2). AcadRust's own
    primitives serve only as references in the tests, and each new kind
    of solid is opened and measured in ProgeCAD before it is relied on.
  - **Seen first:** wireframe views from AutoCAD's preset directions
    come before the first solid is created ([ADR 0030](0030-wireframe-views.md)),
    so a new solid is seen in 3D before the GPU viewport.
  - **Order, one pull request each:** (4a) the ACIS writer and BOX
    (Spanish PRISMARECT), checked both ways in ProgeCAD; (4b) CYLINDER,
    CONE, SPHERE, TORUS and WEDGE; (4c) EXTRUDE; (4d) REVOLVE. Their
    prompts follow AutoCAD's, and they go in the 3D tab's Modeling group.
- **Step 4a, the ACIS writer and BOX (2026-11-03):**
  - **The writer** turns a body of the kernel into ACIS records
    (AcadRust's `SatDocument`), ACIS 7.0 as AcadRust's own builders
    write it; the codec saves it as each version expects, SAT or the SAB
    it converts to (maintainer, 2026-11-03). Planes bounded by straight
    edges so far; the other surfaces and curves come with the solids
    that use them, and a body holding them is refused, said why. Each
    straight edge gets a line of its own, from its start to its end, so
    it always runs along its curve; each edge's coedges are partners in a
    ring.
  - **Checked:** a box, and its mirror image, read back the same through
    SAT text and SAB binary; saved as DWG 2000, 2004, 2010, 2013 and 2018
    and as DXF, through the safe save's own check, it reopens as the same
    solid, measured. Opening and measuring in ProgeCAD is the next check.
  - **BOX** (Spanish PRISMARECT), in the 3D tab's Modeling group and
    Draw > Modeling: AutoCAD's prompts (first corner or Center, other
    corner or Cube or Length, height or 2Point), the base on the XY plane,
    the height up or down and remembered; about its center the box is
    centered in height too. One undo step, on the current layer. The box
    has its sides along the axes: AutoCAD turns it to follow the cursor
    given a length, which waits for transforming solids (step 5).
- **Step 4b, the other primitives, in three pull requests (maintainer,
  2026-11-04):** 4b-1 WEDGE; 4b-2 CYLINDER and CONE; 4b-3 SPHERE and
  TORUS; each with AutoCAD's basic options (a center and a radius or a
  diameter, a height or two points; a cone's top radius). 3P, 2P, Ttr,
  Elliptical and Axis endpoint wait for the user coordinate systems.
- **Step 4b-1, WEDGE (2026-11-04):** WEDGE (alias WE, Spanish CUÑA,
  typed with or without its tilde) asks as BOX does and makes AutoCAD's
  wedge: in the box between the corners, upright at the first one and
  sloping down toward the other, five flat faces the writer already
  writes; any way round (corners in either order, the height up or
  down), its faces still outward. Its height is remembered apart from
  BOX's. Saved as DWG 2000 and 2018 and as DXF it reopens as the same
  solid.
- **Step 4b-2, CYLINDER and CONE (2026-11-04):**
  - **The kernel** builds both from one cone (`Body::cone`; a cylinder
    has equal radii): its base circle, its top circle or apex (an edge
    without a curve, as ACIS has it), the axis up or down with the
    height. The cone's surface takes its larger end as reference, so its
    radius there is never 0.
  - **The writer** adds cone surfaces, circular edges and an apex. A
    circular edge runs forward along an ellipse of its own, turned over
    when the edge runs against its curve, its parameters its ends'
    angles (a whole circle from t to t + 2π); an apex has AcadRust's
    empty range, 1 to 0, AutoCAD's not met in the corpus, whose drawings
    hold no cone to a point.
  - **Seen:** a face closing on an apex had no isolines, AutoCAD's own
    cones read from a file too: its boundary, the base circle alone,
    gave its isolines no height to run. The apex now sets it.
  - **CYLINDER** (alias CYL, Spanish CILINDRO) and **CONE** (Spanish
    CONO): the base's center and radius or diameter, then the height up
    or down or two points; CONE's Top radius makes a frustum. Each
    remembers its radius and height. Saved as DWG 2000, 2010 and 2018
    and as DXF, cylinders, cones, frustums, downward and upside-down
    cones reopen as the same solids.
  - **AutoCAD's own solids, written again:** 47 of ATMOS's 58 are
    written by our writer and read back measuring the same; the other
    eleven hold what it does not write yet. AutoCAD writes every
    circular edge forward; one running against its circle is checked on
    a body built so.
- **Step 4b-3, SPHERE and TORUS (2026-11-04):** each is one face covering
  its whole surface, without loops, as ACIS has it; the writer adds
  sphere and torus surfaces. SPHERE (Spanish ESFERA) asks for a center
  on the XY plane and a radius or diameter; TORUS (alias TOR, Spanish
  TOROIDE) for the torus's radius and the tube's, each or its diameter.
  The tube must be thinner than the torus is wide: AutoCAD also makes a
  self-crossing torus, whose measure waits. With them, 56 of ATMOS's 58
  AutoCAD solids are written again by our writer and read back
  measuring the same; the other two hold NURBS or elliptic cylinders.
  Step 4b is complete; EXTRUDE (4c) and REVOLVE (4d) follow.
- **Step 4c, EXTRUDE (2026-11-05):** AutoCAD's EXTRUDE with its height
  (maintainer, 2026-11-05): a height typed, up or down, or two points;
  Direction, Path and Taper angle later.
  - **What extrudes:** closed polylines of segments and arcs, and
    circles, in plan at any elevation, their OCS mirrored or not;
    ellipses, splines and regions wait for NURBS in the ACIS writer.
  - **The kernel** (`Body::extrusion`) takes the profile as pieces,
    segments and arcs each run forward or backward; it refuses one that
    does not close, crosses itself or encloses nothing, turns a clockwise
    one round, and gives each segment a flat side and each arc a piece of
    a cylinder, inside out where the arc is concave.
  - **The document** turns a polyline's bulges into arcs, extrudes each
    profile selected into a 3DSOLID on its own layer and erases the
    profile, as AutoCAD's DELOBJ does (maintainer, 2026-11-05); the rest
    stay, each with why. One undo step.
  - **EXTRUDE** (alias EXT, Spanish EXTRUSION) selects, then asks for the
    height, remembered; it says how many were left and why.
- **Step 4d, REVOLVE (2026-11-05):** AutoCAD's REVOLVE (maintainer,
  2026-11-05): any angle, 360° a whole turn and less closed by flat caps
  from the profile, turned back when negative; the axis by two points, a
  line (Object), or the X or Y axis through the origin.
  - **What revolves:** the profiles EXTRUDE takes, with the axis drawn
    in plan at the profile's elevation; the profile may touch the axis,
    never reach across it.
  - **The kernel** (`Body::revolution`) takes the profile in its
    half-plane, distance from the axis and height along it, with a frame
    that places the axis anywhere. A segment square to the axis sweeps a
    plane, any other a cylinder or cone, one on the axis nothing; an arc
    centered on the axis sweeps a sphere, any other a torus, a lemon one
    when its center lies beyond the axis. An arc whose center is nearer
    the axis than its radius, on its side, would sweep a torus crossing
    itself and is refused with a message (maintainer, 2026-11-05).
  - **The measure** learnt two cases revolutions bring: a loop passing
    through a pole (a sphere cut along two meridians, a cone's apex at a
    cap's corner) adds its stretch of the line around the pole, and a
    spindle torus's area element is taken signed, being smooth only so;
    its far side, past the axis, is found on it as well (AutoCAD's
    lemons and apples). A sphere now has its pole, as ACIS's has, read,
    written and drawn: a revolved one's along the axis, so its faces
    reach their poles only at their corners, whichever way the axis
    runs.
  - **The profile's side** is taken from its corners off the axis, or,
    all on it, from an arc's middle.
  - **The document** erases each profile revolved, as EXTRUDE does; the
    rest stay, each with why. One undo step.
  - **REVOLVE** (alias REV, Spanish REVOLUCION) selects, then asks for
    the axis and the angle, remembered. With it step 4 is complete;
    step 5, editing solids, follows.
- **Step 5a, solids moved as a whole (2026-11-05):** MOVE, COPY,
  ROTATE, SCALE and MIRROR take 3DSOLID, REGION, BODY and SURFACE, in
  plan, as they take blocks (maintainer, 2026-11-05). AutoCAD's 3D
  commands (3DMOVE with a height, 3DROTATE, MIRROR3D) wait for entities
  with Z and user coordinate systems; solids get no grips yet.
  - **The body's placement takes the change** (maintainer, 2026-11-05):
    its geometry stays byte for byte, so every solid moves, those not
    translated yet too (NURBS, offset surfaces); SAT stays SAT and SAB
    SAB. The codec composes it, with the wires and silhouettes the
    drawing keeps; the placement is then stated as ACIS states it, a
    matrix of unit rows and the size in the scale. A body whose data does
    not read is left alone, said why.
  - **SCALE scales the height too,** about the base point on the XY
    plane, as AutoCAD's does.
  - **The reader** takes a size folded into the matrix as well as the
    scale, and reads a transform in each encoding (SAT numbers, SAB
    rows); a body's box from its vertices follows its placement.
  - **History:** a moved solid's AutoCAD construction history is set to
    none, as its History property does, since its steps no longer say
    where it is (maintainer, 2026-11-05; 42 of ATMOS's 58 solids have
    one); undone with the change. A copy leaves the history with the
    original.
  - **Drawn where it went:** cones, spheres and tori keep their
    reference, the direction ACIS counts their angle around from; read,
    written and turned with the body, it sets their isolines, so these
    turn with the solid as in AutoCAD. The chords a solid is drawn by
    follow its size as its vertices span it, the same however it turns.
  - **Checked:** every solid of ATMOS (DWG 2007, SAT) and of LibreDWG's
    examples (DWG 2000, and 2013 in SAB) moved, turned, scaled and
    mirrored measures where the change puts it, saved and reopened.
- **Step 5b, booleans, the plan (2026-11-07):** UNION, SUBTRACT and
  INTERSECT, first through Truck as D3 says, after its
  [technology review](../../references/truck.md) (maintainer, 2026-11-07):
  - **Truck's `master` pinned by exact commit,** its last release being two
    years old; its security advisories (VTK and STEP code we never call,
    two unmaintained crates) taken as justified, tested exceptions.
  - **Behind an adapter crate of its own:** the kernel does not depend on
    it, and the document sees our B-rep before and after (ADR 0020 D4).
  - **Exact where it can be,** as AutoCAD: lines, circles, ellipses,
    planes, cylinders and cones recognized in what Truck returns; the rest
    NURBS, which the ACIS writer learns to write.
  - **Four pull requests:** this review (5b-1); the adapter, conversions
    both ways and UNION of planar solids (5b-2); curved surfaces and NURBS
    in the writer (5b-3); SUBTRACT and INTERSECT, Spanish DIFERENCIA and
    INTERSEC, with AutoCAD's prompts (5b-4).
- **Step 5b, revised (2026-11-07):** a spike before the adapter showed
  Truck's booleans fail with coplanar faces (walls on the same floor,
  touching boxes, flush holes; a box inside a box panics), which
  architecture makes every day. The planar booleans are owned instead,
  in four pull requests ([ADR 0032](0032-owned-planar-booleans.md)); Truck
  is not a dependency, and curved booleans wait for their own decision
  (maintainer, 2026-11-07).
- **Booleans, a milestone (2026-11-07):** step 5b is done (planar solids,
  ADR 0032). The owned booleans continue as milestone 02.15 ([ADR
  0033](0033-owned-booleans-milestone.md)), curved solids included, so D3's
  temporary backend no longer covers booleans, only step 8.

## Consequences

- One solid model for DWG now and IFC later; ACIS stays a file format.
- Opening and saving lose nothing: untouched solids keep their bytes;
  untranslatable ones stay kept and visible.
- Writing ACIS from our B-rep is new work: edited solids need it, so
  creation and editing (D4 steps 4–5) wait for it, tested by reading the
  written ACIS back with AcadRust and in independent CAD applications
  (03.5).
- The test corpus already holds solids to measure progress: LibreDWG's
  `ATMOS-DC22S.dwg` (58 3DSOLID), `example_*.dwg`, `2004/Surface.dwg`, and
  the maintainer's drawings.
- Truck is a dependency only after its review; until then the steps that
  need no backend (read, see, measure) go first.
