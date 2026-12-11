# 0033. Owned booleans, a milestone of their own

Date: 2026-11-07 · Status: Proposed

> **Amended by [ADR 0035](0035-phase-structure.md) (2026-11-10):** 02.15
> keeps its number. The first release (milestone 04.18 since 2026-12-06) needs its curved
> booleans done, or refused with a clear message. The phases this text
> names after 04 moved one number up.

## Context

[ADR 0032](0032-owned-planar-booleans.md) brought the owned kernel's
booleans forward for solids of flat faces, after Truck failed with coplanar
faces ([review](../../references/truck.md)). They are done:

- the 2D polygon booleans (`Region`) and the kernel in general position
  (#133);
- coincident faces, edges and corners, and merged faces (#137);
- UNION, SUBTRACT and INTERSECT, checked in ProgeCAD (#139).

On the way, ProgeCAD's check found voids lost in DWG 2000, corrected in the
codec (#138).

Curved solids are still refused. In architecture they come right after
walls and slabs:

- round columns through slabs, circular openings and drilled holes;
- domes and vaults;
- pipes, round ducts and handrails meeting each other.

ADR 0032 left them to "their own decision". ADR 0020 aims the owned kernel at
booleans "planar, then analytic, then NURBS". ADR 0024 D3 still names a
temporary backend for what the kernel cannot do.

The maintainer asked, once ADR 0032 was complete, for the owned booleans to
become a milestone with its own deliveries (2026-11-07).

## Decision

Each choice marked *(maintainer)* was made by the maintainer on
2026-11-07.

### D1 — Milestone 02.15, owned all the way *(maintainer)*

- **The milestone:** 02.15 **Owned booleans**, of phase 02. Milestone 02.8
  keeps what it delivered: ADR 0024's step 5b, the planar booleans.
- **No backend:** the kernel computes every boolean itself, curved solids
  included. No external kernel is a dependency for booleans; ADR 0024 D3's
  temporary backend stays open only for its step 8 (fillets, chamfers,
  shells, offsets, sweeps, lofts), each candidate after its own review and
  a coplanar spike as ADR 0032's.
- **Same method:** ADR 0032 D2, the classical B-rep one. Each face is split
  by the other solid where it meets it, the parts are classified inside,
  outside or on, and the operation keeps them by the rule of D2.4. The
  section is taken on both sides of a face, as for planes, so coincident
  faces need no case of their own.

### D2 — Deliveries, in the order architecture needs them *(maintainer)*

Each delivery is its own pull requests, accepted only with D4's evidence;
the commands of ADR 0032 D5 take each new kind of solid as soon as its
delivery is done, and refuse the rest as they do now:

| Delivery | Solids combined | Architecture |
|---|---|---|
| **1. Planar** *(done)* | Flat faces, straight edges | Walls, slabs, openings, boxes, wedges, extruded polylines |
| **2. Planes with cylinders and cones** *(done; cones with cylinders or cones went to delivery 4)* | Any of them with flat-faced solids, and with each other where their axes are parallel | Round columns through slabs, circular openings, drilled holes, extruded circles and arcs, cones |
| **3. Spheres and tori** | With flat-faced solids, cylinders and cones on a common axis | Domes, vaults, rounded ends, rings |
| **4. Curved with curved** | Cylinders, cones, spheres and tori in any position | Pipes and ducts meeting, a round column through a vault, handrails |
| **5. NURBS** | Faces of NURBS surfaces, read from drawings or made by later commands | Free forms (ADR 0031) |

### D3 — Intersection curves, exact where they can be *(maintainer)*

- **Exact where they are conics:** the curves where a plane meets a
  cylinder, a cone, a sphere or a torus's plane of symmetry are lines,
  circles and ellipses. They are kept exact, as the kernel's `LineCurve`
  and `EllipseCurve`.
- **Rational NURBS for the other conics:** a parabola or hyperbola from a
  plane and a cone is written as an exact rational NURBS curve.
- **Fitted NURBS between two curved surfaces:** a fitted NURBS within the
  tolerance, as ACIS and Parasolid do. Each such curve records the
  tolerance it was fitted to, and its points lie on both surfaces within
  it.
- **Tolerances scale with the model,** as everywhere in the kernel (ADR
  0010).

### D4 — Evidence, for every delivery *(maintainer)*

As ADR 0032 D4, for the new kinds:

- **Architecture cases with exact volumes**, in millimetres where they are
  walls and slabs: a slab less a round column, flush and through; a drilled
  hole and a blind one; a dome on a drum; pipes meeting. Each result is
  measured exactly where a closed form exists (π, ellipse areas).
- **Volume identities on random solids:** vol(A ∪ B) = vol(A) + vol(B) −
  vol(A ∩ B) and vol(A − B) = vol(A) − vol(A ∩ B), aligned and coincident on
  purpose. Every result must be a valid closed body.
- **Truck where it works:** `tools/truck-compare`, run by hand, extended to
  curved solids in general position, where Truck's booleans worked (a slab
  less a cylinder longer than it).
- **ProgeCAD:** the results saved in DWG 2000 and 2018 and in DXF,
  reopened, measured and audited (`docs/testing`).
- **Tests and sabotage:** the kernel's tests at the right layer (contract
  §12), each change verified by sabotage.

### D5 — What each delivery needs first

- **Splitting curved faces:** a curved face is split in its own parameters
  `(u, v)`, as a planar one is in its plane. The 2D booleans therefore grow
  curved edges (arcs, and NURBS in parameter space), and closed surfaces
  are cut along their seams (delivery 2).
- **Classifying parts:** a part of a curved face is classified by a point
  of it against the other solid's boundary, curved faces included
  (delivery 2).
- **Writing the results:** the ACIS writer must write what the results
  hold. It already writes lines, circles, ellipses, planes, cones,
  cylinders, spheres and tori. NURBS curves (from deliveries 2 to 4) and
  NURBS surfaces (delivery 5) come with the delivery that first needs them.
- **Measuring:** every result measures exactly where its faces are analytic
  (ADR 0024 step 3, now in closed form for cones, cylinders, spheres and
  tori). Faces bounded by fitted curves measure to the curves' tolerance.

### D6 — Outside this milestone

- Fillets, chamfers, shells, offsets, sweeps and lofts: ADR 0024 step 8.
- Booleans of surfaces and regions (sheets, not solids).
- Making NURBS solids: ADR 0031 (Free Geometry) decides how they are made.
  This milestone only combines them.

## Progress

- **Delivery 2, four pull requests** (maintainer, 2026-11-07), as ADR
  0032's:
  1. the 2D booleans with curved edges;
  2. planes with cylinders in general position;
  3. the coincident cases (flush holes and columns), cones and cylinders
     on parallel axes;
  4. the commands, Truck and ProgeCAD.

  Curved edges are kept exact, their crossings found numerically
  (maintainer, 2026-11-07).
- **2.1 (done):** `CurvedRegion` in `arq-geometry`, regions bounded by
  exact trims:
  - **Trims:** segments, arcs of ellipses (circles among them), and graphs
    of rational trigonometric functions, what a plane leaves on a cylinder
    or a cone in its parameters.
  - **Method:** `Region`'s edge selection.
    - Crossings are seeded where fine polylines meet and refined by
      Newton's method on the exact curves; ends lying on other trims are
      found by projection; trims running along each other are split by
      their ends.
    - Pieces are told apart by their ends and their middle.
    - Contours are chained by the leftmost turn, tangent ties broken by
      curvature, and consecutive pieces of one curve are joined again.
- **2.2 (done):** the kernel unions, intersects and subtracts solids of
  planes and circular cylinders in general position (`boolean_curved`);
  solids of flat faces keep the planar path.
  - **Domains:** each face is split in its own domain: a plane in a frame;
    a cylinder in its angle and height, in a window of one turn closed by
    its seam. The window starts away from the face's edges and from the
    other solid's section, so no curve lies on the seam.
  - **Section curves:** the other solid's section is bounded by exact
    curves.
    - A plane meets a cylinder in an ellipse (a circle across it), or in
      two lines along it.
    - On the cylinder these curves are graphs `h(θ)` or lines.
    - Each is kept where it lies in its own face; on a seam, a point is in
      the face if it is so to either side.
  - **Assembly:** the parts are lifted back to lines, circles and ellipses.
    - A face cut by the seam is joined across it.
    - Edges are split where a neighbour has a corner on them, so circles
      written from different starts meet.
    - Voids go to the shell a ray from them crosses an odd number of times.
  - **Not yet:** two cylindrical faces meeting are refused, as delivery 4
    says; coincident faces come with 2.3. `CurvedRegion` now treats trims
    running along each other up to near their end as no crossing.
- **2.3 in three** (maintainer, 2026-11-07): 2.3a the coincident cases
  with cylinders and merged faces; 2.3b cones; 2.3c cylinders on parallel
  axes.
- **2.3a (done):** flush columns and holes, columns standing on slabs,
  merged faces.
  - **Two sides:** the other solid's section is taken just inside a face
    (L) and just outside it (U), as for planes.
    - A section curve through the inside of its own face bounds both.
    - One running along its own face's edge bounds only the side that
      face goes on to, found a hair into it.
    - Faces lying on the face's surface add nothing: their neighbours
      meeting it along their edges outline them.
  - **Rules:** ADR 0032 D2.4's, as on the planar path.
  - **Merged faces:** kept flat faces lying in one plane and facing the
    same way are united, a subtracted solid's turned faces included, so a
    cut's floor flush with a step beside it is one face.
- **2.3b (done, 2026-11-10):** cones with flat-faced solids, in general
  position and flush, pointed or cut short (maintainer, 2026-11-10: a cone
  with a cylinder or another cone stays refused, for 2.3c or delivery 4;
  one pull request).
  - **Domain:** a cone's, as a cylinder's, its angle and height; a
    cylinder is the cone whose radius does not change with height. A plane
    cuts the side where `h(θ) = (c − r m·e(θ)) / (m·axis + k m·e(θ))`, the
    graphs `CurvedRegion` already keeps, on the face's side of the apex,
    between the heights the two faces span. Through the apex the plane
    leaves the two lines along the side where it holds them.
  - **The apex:** where a region reaches it, the apex's line closes it in
    the domain, all round or between two curves that meet there; lifted,
    the apex is a point the face closes on (an edge without a curve), or a
    corner.
  - **Conics:** an ellipse's arc stays an ellipse; a parabola's or a
    hyperbola's is a rational quadratic, from its ends, their tangents and
    its middle (D3), a NURBS edge of one span, written as an exact
    `intcurve` and read back. `CurvedRegion` gained the rational quadratic
    trim, so a flat face can be bounded by one.
  - **Found on the way:** pieces of one curve the window's seam cut are
    one edge again; a point of a closed curve's image is placed on it by
    its angle, never by the nearest point, which near the curve's start can
    be its end; a box turned a right angle has faces whose normals cross in
    a vector of 1e-17, taken as parallel; a NURBS edge is measured with at
    least as many pieces as an ellipse.
  - **Evidence:** exact or integrated volumes for a slab across a cone,
    a box round its apex, planes through its axis, along it (hyperbola),
    along a side line (parabola) and across it all round (ellipse), a cut
    cone cut again, a cone standing on a slab, a frustum flush through it,
    a countersink, a conical void; the volume identities on 30 cones
    (pointed, cut short, upside down) and turned boxes; the cut cones
    written as ACIS, saved in DWG 2000, 2010 and 2018 and in DXF, and read
    back. With NURBS edges written, 57 of ATMOS's 58 AutoCAD solids are
    written again and read back measuring the same (the other holds an
    elliptic cylinder).
- **2.3c (done, 2026-11-16):** cylinders on parallel axes.
  - **Section:** their sides cross in 0 or 2 exact lines along the axes;
    coaxial cylinders, or circles touching or one inside the other, have
    none, and the faces round them bound the other solid's section.
  - **Merged faces:** only flat parts that overlap or share a stretch of
    edge, so columns touching along a line unite as two lumps, as boxes
    touching along an edge do.
  - **Not yet:** coincident cylindrical faces are not merged (columns
    stacked on one axis keep a circle on their side); cones with cylinders
    or cones, and axes at an angle, are delivery 4.
- **2.4 (done, 2026-11-16):** UNION, SUBTRACT and INTERSECT take
  cylinders and cones (ADR 0032 D5).
  - **Refused:** a selection holding a sphere, a torus or a free-form face
    before combining; curved faces meeting as the kernel does not combine
    yet (`BooleanError::Curved`) after trying. Both name the solids, say
    why, and change nothing.
  - **Evidence:**
    - [ProgeCAD](../../testing/progecad-curved-booleans.md): twelve
      results, columns side by side, a tube, a cube bored and a conical
      hole among them, reopened in DWG 2000, 2018 and DXF with AUDIT 0
      errors; ours exact to 2.1e-11, ProgeCAD's own integration within
      2.5e-6.
    - [Truck](../../testing/truck-boolean-comparison.md): parallel
      columns and columns with turned boxes.

- **Delivery 3, four pull requests** (maintainer, 2026-11-24), as delivery
  2's:
  1. spheres with planes in general position, their sections circles;
  2. tori with planes across or along their axis, their sections circles;
  3. spheres and tori with cylinders and cones on a common axis, and the
     coincident cases (a dome on a drum);
  4. the commands, Truck and ProgeCAD.

  A torus cut by a plane at an angle to its axis, whose section is a
  quartic, not a conic, is refused until delivery 4, which fits curves
  between curved surfaces (maintainer, 2026-11-24).
- **3.1 (done, 2026-11-30):** spheres with planes, in the kernel.
  - **Domain:** a sphere's face is split in its stereographic image from a
    pole where nothing happens, scaled by twice the radius so a unit of the
    image is a unit of the model opposite the pole. Every circle on the
    sphere is a circle there, so a plane's section stays exact. The pole is
    chosen once both solids are read, away from the sphere's edges and
    from every circle the other solid's planes cut on it.
  - **The part round the pole** is the outside of the others' images,
    closed by a square far beyond them whose sides are no edges and are
    dropped when lifted back. A sphere no curve crosses is wholly inside
    or wholly outside the other solid, told by a ray; it stays a face with
    no edges.
  - **Measuring:** a result's sphere has its own poles turned away from its
    edges, where its angles are even; an edge near a pole of them kept the
    measure from converging (found by the random cases).
  - **Evidence:** exact volumes for a hemisphere, a dome (a cap), a zone
    and the two caps a slab leaves, a sphere less an octant, a sphere and a
    box united, a square shaft through a sphere, a spherical void; the
    volume identities on 40 spheres and turned boxes, crossing them,
    holding them whole and missing them; cut spheres written as ACIS, SAT
    and SAB, and read back measuring the same.
  - **Not yet:** the commands keep refusing spheres until 3.4, with its
    evidence; a sphere with a cylinder or a cone is 3.3, two spheres
    delivery 4.
- **3.2 (done, 2026-12-06):** tori with planes across their axis or
  through it, in the kernel.
  - **Domain:** a ring torus's face is split in its two angles, round the
    axis and round the tube, in a window of one turn each way that starts
    where nothing happens. A plane across the axis cuts two circles round
    it, a plane through the axis two round the tube; both are lines there,
    kept exact. A plane missing the torus cuts nothing.
  - **Two seams:** a region crossing the window's edges is closed along
    them. Which side of an edge is inside follows from the way each curve
    crosses it; an edge no curve crosses is inside as the window's corner
    is. Pieces the window cut are joined again across both seams.
  - **Uncut faces:** a face no curve of the other solid crosses lies wholly
    inside it or wholly outside it, told by a ray: a torus's face by most of
    five points beside it (one may touch, a ring tangent to a box), any
    other face by a point of its region. Until now only a sphere's was;
    this keeps a solid in a torus's tube, its faces' planes clear of the
    torus, as a void. A flat face clear of the torus is found exactly: the
    distance to the tube's center circle changes no faster than the point
    moves.
  - **Refused:** a plane at an angle to the axis, or along it off it, that
    meets the torus (its section is a quartic, delivery 4); an apple or
    lemon torus; a torus with a cylinder, a cone, a sphere or a torus.
  - **Evidence:** exact volumes for a ring halved across and through its
    axis, a quarter, a band between two planes, a ring less a slab (two
    lumps), a ring under a slab, a ring and a box united, a ring-shaped
    void, a half-round groove and its half, the groove cut by a turned
    sector, half a ring cut again, a cube in the tube; the volume
    identities on 30 sectors turned about the axis between random heights,
    crossing the ring, holding its band whole and missing it; cut tori
    written as ACIS, SAT and SAB, and read back measuring the same.
  - **Not yet:** the commands keep refusing tori until 3.4, with its
    evidence; a torus with a cylinder or a cone on its axis is 3.3.
- **3.3 (done, 2026-12-10):** spheres and tori with cylinders and cones on
  their axis, in the kernel.
  - **Section:** a sphere's center or a torus's axis on the cone's axis,
    the cone's radius `r + k h` meets the round surface where
    `(r + k h − R)² + (h − c)² = ρ²` (R = 0 on a sphere): at most two
    heights, each a circle round the axis on the cone's nappe. Every
    domain already holds such circles exactly: a line across a cone's or a
    torus's window, a circle in a sphere's image. Off the axis, the pair
    stays refused (delivery 4).
  - **Touching:** where the two heights are one within the tolerance (a
    dome on a drum of its radius, a ball in a tube of its size, a ring in a
    drum as wide as it, a ball in a cone that holds it), the surfaces only
    touch. One leaves the other on one side, in a sliver of no width that
    ends on the circle:
    - where the round face goes on to both sides of the circle, the
      sliver's two curves cancel and none is kept;
    - where the circle is its edge (a dome on a drum), its one curve is
      kept for that side, run with the other solid on its left: toward the
      circle when the sliver lies inside that solid, away from it
      otherwise. It cancels the curve the drum's top leaves there, so each
      side's pieces lying on each other run opposite ways are dropped
      before the side is closed.
  - **Uncut faces:** a face no curve crosses is told inside or outside by
    the point of it farthest from the other solid's surfaces, among points
    beside its trims (a sphere's, spread over it): a point where the solids
    only touch tells nothing.
  - **Evidence:** exact volumes for a drilled ball (a napkin ring), a blind
    hole, a short drum inside a ball (a void), a drum holding a ball, a
    ball through both ends of a drum, a dome on a drum (three faces), a
    ball in a tube of its size, a sector cut by a cone from the center, a
    countersink, a ring split along its tube's center circle (Pappus), a
    ring cut by a short drum and bitten by a post, a ring in a drum
    touching its side, half a ring in a drum touching its rim, a ball in a
    cone touching it all round, the same turned off the vertical; the
    volume identities on 40 balls and rings with cylinders and cones of
    random radii and heights, crossing them, holding them, missing them,
    every fourth turned. Each rule checked by sabotage.
  - **Not yet:** the commands keep refusing spheres and tori until 3.4,
    with its evidence (ACIS round trip, Truck, ProgeCAD); a sphere or a
    torus with a cylinder or a cone off its axis, and two of them, are
    delivery 4.

## Consequences

- Solids architecture uses most combine without a third-party kernel. Each
  delivery widens what UNION, SUBTRACT and INTERSECT accept, and the
  refusal message narrows with it.
- The kernel grows curved 2D booleans in parameter space, curve–surface and
  surface–surface intersection, and NURBS in the ACIS writer. Each is built
  when a delivery needs it, and each serves later work: drawing, sections,
  and ADR 0031.
- ADR 0024 D3's temporary backend no longer covers booleans. Its review,
  when step 8 comes, has a smaller scope.
- ADR 0020's kernel step 7 is this milestone; its acceptance suite is D4's.
- The milestone is long. Its deliveries are ordered so that each one is
  useful on its own.
