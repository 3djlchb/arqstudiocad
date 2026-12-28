# 0059. Dimensions

Date: 2026-12-14 · Status: Proposed (its choices made by the maintainer, 2026-12-14) · Milestone 04.3 · Builds on [0056](0056-parametric-engine-in-the-document.md) (the parametric engine in the document; this ADR is its D7 step 3), [0053](0053-drawing-units.md) (the drawing's units and their formatter), [0022](0022-text-entities.md) (texts), [0023](0023-blocks.md) (blocks), [0038](0038-filled-shapes.md) (filled shapes), [0045](0045-producer-compatibility.md) (written as AutoCAD and ProgeCAD both read) and [0017](0017-dwg-dxf-engine-strategy.md) D5 (keep what is not understood)

## Context

A dimension is the first thing an architect's drawing needs after its
geometry. Ours reads and keeps dimensions but cannot make or edit them.

### What ours has today

- **The codec**, our AcadRust fork (ADR 0017 D2):
  - reads and writes every kind of dimension (aligned, linear, radius,
    diameter, angular by two lines and by three points, ordinate, arc
    length, jogged radius);
  - reads and writes dimension styles (85 fields, every DIMxxx variable)
    and the `AcDbDimAssoc` objects of associative dimensions;
  - has a simplified decomposition of a dimension into lines and a text,
    used when an entity is exploded.
- **The document** draws a dimension by the anonymous block AutoCAD
  stored with it (`*Dn`). When there is no block, it draws the codec's
  decomposition.
- **The parametric engine** (ADR 0056, PR #405) is in the document. It
  derives links from `AcDbDimAssoc`, regenerates dependents inside each
  change, and dissociates a dependent whose reference is gone. It has no
  real evaluator yet: dimensions are to be its first.
- **There are no dimension commands.** The Annotate tab holds texts only,
  and MATCHPROP lists Dimension greyed until 04.3.

### What the samples hold (2026-12-14)

A read-only probe went through Autodesk's 18 sample drawings (ADR 0045
D4, read where they are, never copied) and LibreDWG's samples.
- **Autodesk's samples hold 72 dimensions.**
  - 70 are linear, rotated or not; 2 are diameter dimensions.
  - **44 have no block.** They are in the architectural, civil and
    mechanical examples, and their texts read `name=value`
    (`bldDEPTH=50'-0"`).
    - When this ADR was written they were taken for ordinary dimensions
      drawn from their points and style.
    - Delivery 2 found (2026-12-14) that they are AutoCAD's
      **dimensional constraints**: each is a reactor of an
      `ACDBASSOCDEPENDENCY` of the associative network, which drives it.
      They are 2D constraints (04.1), not dimensions.
    - Every ordinary dimension in the samples has its block.
    - Ours shows them by the codec's simplified decomposition, as before.
  - Seven are associative, all in one drawing (annotation scaling and
    multileaders). Their references snap to lines and one block reference:
    - snap 1, endpoint (five);
    - snap 6, intersection (one), with its second object;
    - snap 13, start point (one).
- **LibreDWG's `example_2000.dwg`** holds ten dimensions (aligned,
  linear, angular, ordinate, and one of another kind). Eight are
  associative, to lightweight
  polylines, an old-style polyline and an arc, by snaps 1 (endpoint),
  3 (center) and 13 (start point).
- **The association's first field** is a bit mask of the slots in use: 1
  first point, 2 second, 4 third, 8 fourth. The samples hold 1, 2, 3, 7
  and 15.
- **Header:** DIMASSOC is 2 in every drawing with dimensions and in the
  visualization examples, 1 in the others.

## Decision

The maintainer chose the following on 2026-12-14.

### D1 — Linear and aligned first, then the rest

**Delivery order:**
1. Linear (`DIMLINEAR`: horizontal, vertical or rotated) and aligned
   (`DIMALIGNED`), associative from the start, as the engine's first
   real evaluator.
2. Radius and diameter (`DIMRADIUS`, `DIMDIAMETER`).
3. Angular (`DIMANGULAR`: two lines, an arc, a circle, three points).
4. Baseline and continued (`DIMBASELINE`, `DIMCONTINUE`).
5. Then arc length (`DIMARC`), ordinate (`DIMORDINATE`), jogged radius
   (`DIMJOGGED`) and AutoCAD's single `DIM` command, which picks the
   kind from what is selected.

Each kind brings its evaluator and its piece of the generator (D2).
**Until a kind is made:**
- it is drawn by its stored block, as today;
- the generator draws it once its piece exists;
- it is kept as read.

### D2 — Our own generator, in Rust, makes the dimension's block

AutoCAD stores what a dimension draws in an anonymous block, `*Dn`, in
world coordinates. Ours does the same, with its own generator.

**What it is:**
- a pure Rust function in `arq-document`;
- it takes the dimension's definition points, its kind, its style with
  the dimension's overrides (D3) and the drawing's units;
- it returns the block's contents. The same inputs always give the same
  block.

**What the block holds, as AutoCAD's:**
- the extension lines and the dimension line, split around the text when
  the style says so;
- the arrowheads: a filled shape for closed filled (ADR 0038), lines for
  oblique and architectural ticks, a dot, or none;
- the text as an MTEXT (ADR 0022), its measurement formatted by D3;
- points on layer DEFPOINTS at the definition points.

**When it runs:**
- when a dimension is created;
- when its points, text or style change: by a command, a grip,
  Properties, or regeneration through the engine (D4);
- for every dimension of a style that changed.

The new block replaces the old in the same change and undo step (ADR
0056 D2). The dimension's `block_name` and its measurement
(`actual_measurement`) are written with it.

**A dimension with no block:**
- it is drawn by the generator, once its kind has a piece. Drawings from
  other programs write some DXF dimensions this way;
- nothing is written to the file until the dimension is edited, so
  opening and saving does not change the drawing;
- the generator runs when the dimension is drawn, and the drawing's own
  caches keep what it made, as for any entity;
- **a dimensional constraint** (a dimension an `ACDBASSOCDEPENDENCY`
  drives) is not drawn by the generator. It keeps the codec's
  decomposition until 2D constraints are made (the maintainer's choice,
  2026-12-14).

The codec's decomposition is not the base. It stays the codec's, for
`explode` without a document. EXPLODE of a dimension in ours gives the
generator's block contents, as AutoCAD gives its block's.

### D3 — Styles: the drawing's, their main variables, the manager later

**Which styles:**
- the dimension styles the drawing keeps;
- each dimension's overrides, which AutoCAD keeps in the entity's
  `ACAD` `DSTYLE` extended data, read for the supported variables and
  kept for the others;
- a new drawing gets acadiso.dwt's ISO-25, current, beside Standard,
  following ADR 0053 D2 (a new drawing as AutoCAD's metric template).

**What the generator honours first:**
- overall scale: DIMSCALE;
- sizes:
  - DIMTXT, the text height;
  - DIMASZ, the arrow size;
  - DIMEXO, the extension line offset;
  - DIMEXE, the extension past the dimension line;
  - DIMGAP, the gap round the text;
  - DIMDLE, the dimension line past the ticks;
- arrows: DIMBLK, DIMBLK1, DIMBLK2, DIMSAH, as closed filled, oblique,
  architectural tick, dot or none; any other named block is drawn as that
  block;
- text placement:
  - DIMTAD, above or centred;
  - DIMJUST, the horizontal place;
  - DIMTIH and DIMTOH, horizontal or aligned;
  - DIMTIX and DIMATFIT, the fit inside or outside;
  - DIMTMOVE, how a moved text is placed;
- text style: DIMTXSTY;
- measurement text: DIMLUNIT, DIMDEC, DIMRND, DIMZIN, DIMDSEP, DIMPOST
  and DIMLFAC. It is formatted by ADR 0053's formatter, with the drawing's
  precision rule;
- suppression: DIMSE1, DIMSE2, DIMSD1, DIMSD2;
- colours, linetypes and lineweights: DIMCLRD, DIMCLRE, DIMCLRT,
  DIMLTYPE, DIMLTEX1, DIMLTEX2, DIMLWD, DIMLWE.

A user text replaces the measurement, and its `<>` stands for the
measurement, as in AutoCAD.

**What waits:**
- every other variable is kept as read, and the generator ignores it;
- tolerances and alternate units are drawn in a later delivery of 04.3;
  until then, a dimension that uses them keeps its stored block, and is
  not regenerated until they are drawn.

**The Dimension Style Manager** (`DIMSTYLE`) comes in its own delivery
of 04.3. Until then, styles are chosen from those the drawing has, in the
Annotate tab and in Properties.

### D4 — DIMASSOC as AutoCAD, and what a dimension can snap to

**DIMASSOC** is kept in the drawing, as AutoCAD keeps it, and read and
set by the `DIMASSOC` command:
- **2, associative.** The default in a new drawing. A dimension made on
  objects is linked to them by an `AcDbDimAssoc` and regenerated when
  they change.
- **1, non-associative.** A dimension is one entity, with its block, but
  not linked.
- **0, exploded.** A dimension is made as its block's lines, arrows and
  text, as AutoCAD does.

**What an associative dimension can snap to, first:**
- the snaps:
  - endpoint (1);
  - midpoint (2);
  - center (3);
  - intersection (6), with its second object;
  - start point (13);
- the objects: lines, arcs, circles and lightweight polylines.

The numbers are the snap kinds `AcDbOsnapPointRef` keeps. Those in the
samples (1, 3, 6, 13) fix the numbering, and midpoint is taken from it.
Other snaps and objects (old-style polylines, block references,
ellipses, splines) join later. Until then, a link that uses them is kept
as read, and its dimension stays as stored (ADR 0056 D1).

**The evaluator:**
- it is the engine's first real evaluator (ADR 0056 D4);
- for each slot in use, it finds the point its reference names on the
  object as it is now, with the same kernel code object snaps use;
- it moves the dimension's definition points there, keeps the dimension
  line's offset, and has the generator make the block again (D2);
- a point that can no longer be found dissociates the dimension, as ADR
  0056 D3 says.

**What is written:** an `AcDbDimAssoc` as AutoCAD writes it:
- the slots' bit mask;
- each reference's snap, object, sub-entity, place along the object and
  last point;
- the dimension's reactor to it.

The form follows Autodesk's samples (ADR 0045 D3 and D4), and is checked
in ProgeCAD on the Windows laptop before the delivery is done.

**What the samples' references hold** (read-only probe, 2026-12-15, of
LibreDWG's `example_2000.dwg` and Autodesk's annotation scaling sample):
- the place along the object (`osnap_distance`) is a line's or a
  polyline segment's parameter from 0 at its start to 1 at its end, an
  arc's angle (its end written past its start, `a1 + 2π`; its end is an
  endpoint, 1, and its start a start point, 13, which is all ProgeCAD goes
  by, 2026-12-27), and for an
  intersection the place on the first object;
- a lightweight polyline's segment is named by its GS marker: segment
  `k` runs from vertex `k - 1` to vertex `k`, the closing one back to
  vertex 0;
- the last point is almost always unset (a height of `2e50`), so it
  cannot tell whether the object or the dimension moved: the evaluator
  asks what the change touched instead;
- a reference through a block names the block reference and the object
  in it; one of these is kept as read until block references join.

**Following, as AutoCAD (maintainer, 2026-12-15):** a point whose object
moved follows it, the dimension's block made again; a linear
dimension's line moves with the point nearer to it, its shorter
extension line keeping its length; an aligned one's stays as far from
its points. A point the dimension itself moved away from its object (a
MOVE of the dimension alone, a grip or STRETCH of an extension line's
origin) is freed, its reference dropped; with none left, the dimension
is no longer associative. Moving the dimension line or the text frees
nothing.

### D5 — Editing a dimension

- **Transforms:** MOVE, COPY, ROTATE, SCALE, MIRROR and ARRAY transform a
  dimension's points and make its block again. An associative dimension
  moved apart from its objects dissociates, as AutoCAD's does. One moved
  with its objects stays associative and is regenerated.
- **STRETCH** moves the definition points inside the window, as AutoCAD
  does.
- **Grips, as AutoCAD's:**
  - the extension lines' origins;
  - the dimension line's ends, which move the line;
  - the text, which moves the text by DIMTMOVE.
  Grip menus come later.
- **Properties:** style, user text, text position and the main overrides
  of D3, with the measurement read-only. A change is one undo step and
  makes the block again.
- **Deleting:** erasing an object a dimension is linked to dissociates
  the dimension (ADR 0056 D3).
- **Exploding** gives the block's contents (D2).
- **MATCHPROP** copies the dimension style and its overrides, which ends
  the Dimension line kept greyed since 02.14.

### D6 — Commands, as AutoCAD's

**`DIMLINEAR`:**
- "Specify first extension line origin or <select object>:";
- the second origin;
- "Specify dimension line location or
  [Mtext/Text/Angle/Horizontal/Vertical/Rotated]:".

**`DIMALIGNED`:** the same, with [Mtext/Text/Angle].

**For both:**
- the dimension follows the cursor while its line is placed;
- the measurement is shown on the command line once placed, in the
  drawing's units.
- **`<select object>`** takes a line, an arc or a polyline segment, as
  AutoCAD does, and links both ends.
- **Each origin picked with an object snap** is linked by that snap when
  DIMASSOC is 2.

**Spanish names (ADR 0016):** AutoCAD's Spanish names, `ACOLINEAL` and
`ACOALINEADA`, as Autodesk's Spanish help names them (checked and chosen
by the maintainer, 2026-12-15). The later commands bring theirs, from
the same help. System variables keep their English names, as in AutoCAD
(`DIMASSOC`).

**The Annotate tab:**
- gains a Dimensions group: the current dimension style, the dimension
  commands as they are made, and DIMASSOC's state;
- the dimension icons are designed in the house style (grey and orange)
  and reviewed before they are used.

### D7 — What it costs is measured

- **Opening:**
  - a drawing's dimensions with no block are generated for drawing when
    first drawn, not on reading;
  - building the links is ADR 0056 D6's cost;
  - both are measured before and after on the development machine, and on
    the reference machine if a ratio worsens (AGENTS.md).
- **Editing:**
  - an edit makes again only the blocks of the dimensions it changed or
    regenerated;
  - a style change makes again those of its dimensions;
  - an edit that touches no dimension and nothing a dimension depends on
    costs nothing new.

### D8 — Deliveries

1. **This ADR.**
2. **The generator and the styles (Rust only):**
   - linear and aligned dimensions' blocks made from their style (D2,
     D3);
   - ISO-25 in a new drawing;
   - linear and aligned dimensions with no block drawn by it, but
     dimensional constraints.
   The generator is checked against the blocks AutoCAD stored: every
   linear and aligned dimension of LibreDWG's `example_2000.dwg` comes
   out the same.
3. **`DIMLINEAR` and `DIMALIGNED`, non-associative (DIMASSOC 1 and 0),**
   with editing (D5), Properties, the Annotate tab's group and the
   Spanish names. In pull requests (maintainer, 2026-12-14; the last
   split in two, 2026-12-15):
   - 3a: the two commands with their options and the preview following
     the cursor, each dimension written with its own `*Dn` block as AutoCAD
     writes it (with DIMASSOC 0, its parts instead), the Annotate tab's
     Dimensions group and a Dimension menu, and MOVE, COPY, ROTATE,
     SCALE, MIRROR, ERASE and EXPLODE of dimensions. A dimension the
     generator does not make (annotative, with tolerances, another kind)
     is moved, turned, mirrored and copied with its block as stored, and
     SCALE refuses it (maintainer, 2026-12-14); so is a dimensional
     constraint stored with a block (LibreDWG's samples have one), whose
     block is carried, never made again; the Spanish command names,
     AutoCAD's, were added after it (maintainer, 2026-12-15);
   - 3b: grips and STRETCH of dimensions. A linear or aligned dimension
     the generator makes has five grips: the extension lines' origins,
     the dimension line's ends and the text. An origin moves its point,
     a linear dimension's line staying where it is and an aligned one's
     staying as far from its points; a line end moves the line through
     it. The text follows DIMTMOVE: 0 takes the dimension line with it,
     the text's middle where it was put; 2 leaves the line; 1 leaves it
     too and draws a leader from the line's middle to the nearer end of
     the text, a gap before it (the maintainer's choice, 2026-12-15;
     ProgeCAD 2026 shows ours, and one it draws again has a landing under
     the text: [observations](../../testing/progecad-associative-dimensions.md)).
     STRETCH moves the
     points inside its window the same way, the text's middle among
     them, and the whole dimension when its measured points and line are
     all inside. The dimension follows the grip as it is dragged. Those
     the generator does not make have no grips, and STRETCH only moves
     them whole;
   - 3c: Properties and MATCHPROP of dimensions. Properties shows, besides
     the style, the user text, the text position and the measurement,
     these overrides (maintainer, 2026-12-15): DIMSCALE, DIMTXT, DIMASZ,
     DIMDEC, DIMTAD, DIMTMOVE, DIMBLK1 and DIMBLK2, DIMSE1 and DIMSE2.
     Each is kept as AutoCAD keeps an override, in the dimension's
     `DSTYLE` xdata, and the dimension is drawn again from it. An arrow
     is AutoCAD's block of that name (`_Open`, `_ArchTick`, `_Oblique`,
     `_Dot`, `_None`…), made in the drawing when it is not there, and
     drawn as the generator draws that arrow; closed filled is the null
     handle. MATCHPROP's Dimension gives the source's style and
     overrides, and a dimension whose layer or colour changes is drawn
     again so its parts follow. An annotative dimension is shown, not
     edited (04.14), but for the grips ADR 0073 gives the linear and
     aligned ones at each of their scales;
4. **Associativity**, in two pull requests (maintainer, 2026-12-15):
   - 4a: the evaluator (D4), the engine's first real one, set in every
     drawing: the associative linear and aligned dimensions a drawing
     holds follow their lines, arcs, circles and lightweight polylines;
     the `DIMASSOC` command, one undo step; Properties says whether a
     dimension is associative;
   - 4b: `DIMLINEAR` and `DIMALIGNED` make them associative with DIMASSOC
     2, by the snaps of D4 or `<select object>`, the `AcDbDimAssoc`
     written as AutoCAD writes it, and checked in ProgeCAD on the
     Windows laptop. Each point picked on a snap is tied to the object
     it lies on, the object picked first (the one `<select object>`
     names), then the last drawn; a point typed, or on no supported
     object, stays free, so a dimension may follow one end only, as
     AutoCAD's. The undo step that makes the dimension makes its
     association. The check in ProgeCAD is
     [listed](../../testing/progecad-associative-dimensions.md).
5. **Radius and diameter**, in three pull requests (maintainer,
   2026-12-20):
   - 5a: the generator draws them as AutoCAD's blocks do. A text outside
     the circle brings the arrow outside, pointing in, and DIMCEN's
     center mark (center lines too when negative). DIMTOFL instead
     draws the line inside: from the center for a radius, between two
     arrows inside for a diameter. A horizontal text (DIMTIH, DIMTOH)
     has a landing and a leader; an aligned one runs along the line from
     the center. The text is `R` or `∅` before the measurement. A text
     past the center, across from the arrow, has the arrow inside. No
     local or LibreDWG sample holds an ordinary radius or diameter
     dimension, so the rules come from public AutoCAD DXF drawings on
     GitHub (known by AutoCAD's `AcDbDimAssoc` objects and radial
     extension data): ezdxf's `examples_dxf/uncommon.dxf`,
     `jankozik/AutoCAD_CSharpLib`'s `samples/sample_AC1032_ascii.dxf`,
     `phidiasllc/athena`, `Open-Source-Skateboards/Deck-Shapes` and
     `rt-net/crane_x7`, in the Standard, ISO-25 and JIS styles. They are
     read, not copied; the tests use their points. A line that ends at
     a text ends a little apart from AutoCAD's, as our letters are not
     as wide as AutoCAD's font's;
   - 5b: `DIMRADIUS` (`ACORADIO`) and `DIMDIAMETER` (`ACODIAMETRO`),
     associative from the start, and `DIMCENTER` (`ACOCENTRO`), the
     center mark alone. As AutoCAD's, the command asks for an arc or a
     circle, says the measurement, then asks where the text goes (Text
     and Angle on the way); the arrow is where the line from the center
     toward the text meets the circle, a diameter's other end across it.
     The `AcDbDimAssoc` is AutoCAD's, as the same public drawings write
     it: one reference in the second slot (mask 2), the center snap (3)
     on the arc or circle, its place and point zero. The evaluator
     follows it: the dimension moves with the center, its arrow goes to
     the radius now along the same direction, and its text stays as far
     from the arrow; moved alone, it is no longer associative.
     `DIMCENTER` draws lines on the current layer, DIMCEN by DIMSCALE
     long, with center lines when DIMCEN is negative, as AutoCAD's
     command does (not the newer `CENTERMARK` object). Radius and
     Diameter are in the Dimensions group's list of angles and radii (ADR
     0061 D3), and all three are in the Dimension menu;
   - 5c: their grips, STRETCH and Properties. AutoCAD's help does not
     say how a radial dimension's grips behave, so the maintainer chose
     on 2026-12-21 that they keep it on its circle: a radius has three
     grips, its center, its arrow and its text, a diameter its two
     arrows and its text. The text moves where it is put, the arrow
     following it round the circle, the line always through the center,
     as the command makes it; an arrow slides round the circle, its
     radius kept, the text turning with it; the center moves the whole
     dimension. An associative one stays so, unless its center moves.
     STRETCH moves the points inside its window the same way, the text
     first; all of them inside, the whole dimension. In Properties, its
     Lines & Arrows are its arrow, its arrow size, its center mark (None,
     Mark or Line, DIMCEN's sign, and its size) and its line inside
     (DIMTOFL), as AutoCAD's Properties shows them, instead of two
     arrows and two extension lines; with a linear dimension selected
     too, only the arrow size.
6. **Angular**, in three pull requests, as delivery 5 (maintainer,
   2026-12-21):
   - 6a: the generator draws angular dimensions by two lines and by
     three points as AutoCAD's blocks do. The arc is centred on the
     vertex, through the arc's definition point, over the sector that
     holds that point: between the halves of the two lines it lies
     between, or from one point's direction to the other's the way round
     that passes through it, past a half turn too. An arrow is a chord of
     the arc one arrow long, the arc running between the arrows' tails;
     an extension line is drawn where the arc does not meet what is
     measured, from the line's end nearer the arc (from the vertex when
     the line lies behind it, or from the point), even when DIMEXO
     passes the arc. What fits is judged by angles, the arrows' chords
     and the text's, and the arrows go in first; a text that crosses the
     arc, horizontal or put inside by the user, takes room beside them.
     Arrows that do not fit go outside, pointing in, the arc running on
     their chord past them; a text that does not fit goes past the
     second point's end, the arc running on, then a landing an arrow
     long. The text is at the arc's middle, along it and readable, a gap
     and half its height above it (DIMTAD), or centred on it, the arc
     broken round it (DIMTAD 0). It is written in DIMAUNIT's units with
     DIMADEC's decimals (DIMDEC's for −1), DIMAZIN's zeros left out and
     the degree sign; the angle is stored in radians, as DXF 42 keeps
     it. The rules come from public AutoCAD DXF drawings on GitHub:
     `005SNN`'s `dimang3-2018`, `Matleyx78`'s `dwg-quote-2018`,
     `jankozik/AutoCAD_CSharpLib`, `phidiasllc/athena`,
     `Open-Source-Skateboards/Deck-Shapes` and three more drawn by
     AutoCAD 2010 to 2018, in the Standard and ISO-25 styles; read, not
     copied, the tests using their points. AutoCAD 2018 writes an
     arrow's two back corners in one order and earlier releases in the
     other, the same triangle; ours are 2018's. A text, and the arc's
     break round it, are a little apart from AutoCAD's, as our letters
     are not as wide as AutoCAD's font's. Angular dimensions are now
     made again when moved, turned, scaled, mirrored or exploded, as the
     linear ones;
   - 6b: `DIMANGULAR` (`ACOANGULO`, alias `DAN`), as AutoCAD's: "Select
     arc, circle, line, or <specify vertex>". An arc gives its center as
     the vertex and its ends as the points; a circle its center and the
     point it was picked at, then a second point; a line asks for a
     second line; Enter asks for the vertex and the two points. Then the
     arc's place, the dimension following the cursor over the sector
     the cursor is in, with Text, Angle and Quadrant (maintainer,
     2026-12-21): Quadrant fixes the sector measured, the arc at the
     place's distance from the vertex, and a place outside it holds the
     text, the arc running on to it. "Dimension text =" is said when it
     is made. Associative from the start (maintainer, 2026-12-21: as
     the SDK says), its references in the slots of ObjectARX's
     `dbdimassoc.h`: by two lines the first line's start and end, then
     the second's (`kXline1Start`, `kXline1End`, `kXline2Start`,
     `kXline2End`); by three points the first and second points, then
     the vertex (`kXline1Point`, `kXline2Point`, `kVertexPoint`); an arc
     by its ends and its center, a circle by its center and the points
     on it, three points by their snaps. The point a circle is picked at
     is put on it, and the second is tied to it when it is on it, each by
     its angle (nearest, snap 10), as ProgeCAD's own (maintainer,
     2026-12-27): they move with the circle and slide out or in with its
     radius. A second point off the circle is free, or follows what its
     snap names, on the circle or not. Turned or mirrored together, both
     keep their points. LibreDWG's
     `example_2000.dwg`, saved by AutoCAD, holds one between two
     segments of a polyline written in that order, and it now follows
     the polyline; the same drawing's arc length dimension writes its
     arc's start (snap 13), end and center (its point zero) in slots 0,
     1 and 2, as ours of an arc. The three-point slots have no AutoCAD
     sample yet, so ProgeCAD's and AutoCAD's reading of these is
     [listed](../../testing/progecad-associative-dimensions.md) for the
     Windows laptop. It follows its objects as the linear ones,
     the arc keeping its radius and its place across the sector, a text
     put by the user moving with the vertex; lines made parallel leave
     it as it was, no longer associative;
   - 6c: their grips, STRETCH and Properties, as AutoCAD's (maintainer,
     2026-12-21). A grip on each point measured (by two lines the
     lines' ends, by three points the two points and the vertex), one on
     the arc's definition point and one on the text. A point moves
     alone and the arc's point stays where it is, so the sector measured
     is the one that holds it, which may be the neighbouring angle; the
     arc's grip moves the arc through it and chooses the sector; the text
     moves by DIMTMOVE, the arc following it at its distance from the
     vertex, the text above it where it was put (0), or the text alone
     (1, 2). A shape that makes no angle is refused. STRETCH moves the
     points inside its window the same way; all of them and the arc's
     inside, the whole dimension. A point moved off its object frees
     that point only, as for linear ones. In Properties the measurement
     is in degrees, ten significant digits, whatever the dimension
     shows; Angle format edits DIMAUNIT (decimal degrees, degrees
     minutes seconds, gradians, radians) and Precision DIMADEC; Lines &
     Arrows are a linear one's. With other dimensions selected too,
     neither the measurement nor a precision is shared.
7. **Baseline and continued.** In two pull requests (maintainer,
   2026-12-22):
   - 7a: `DIMBASELINE` and `DIMCONTINUE` from linear and aligned
     dimensions, as AutoCAD's. They start from the last dimension made in
     the drawing this session; without one, or with Select, the user picks
     one, and the extension line nearer the pick is the shared one. Each
     point picked makes a dimension and the next goes on from it:
     a baseline from the same first point, its line DIMDLI times
     DIMSCALE further out on the base's side; a continued one from the
     second point, on the base's line. They take the current style, as
     DIMCONTINUEMODE 0, and keep a linear one's rotation or an aligned
     one's direction. Undo takes back the last one made; each is its own
     undo step. With DIMASSOC 2 the shared point copies the base's
     reference for that slot and the new point follows its snap; 1 makes
     them non-associative; 0 makes one, exploded, and ends the command;
   - 7b: the same from angular dimensions, as AutoCAD's (maintainer,
     2026-12-22). What is made is always an angle by three points with the
     base's vertex. A continued one goes from the side shared away from the
     base, its arc at the base's radius; a baseline one goes from the same
     first side across the base, its arc DIMDLI times DIMSCALE further out.
     The side of an angle by two lines is the half of its line the arc
     lies on, its point that line's end that way (a point on the arc when
     the line lies behind the vertex). Select takes the side nearer the
     pick. With DIMASSOC 2 the shared point copies the base's reference;
     the vertex copies the base's by three points, and by two lines it is
     an intersection of the objects the two lines follow, as AutoCAD
     writes one (two segments of one polyline by their markers). It is
     free when the base follows none, or when they do not meet there.
8. **The Dimension Style Manager.** `DIMSTYLE` (`ACOESTIL`; D, DST,
   DDIM), as AutoCAD's, in three pull requests, its mockups approved
   first (maintainer, 2026-12-22). Only what the generator draws is
   edited; Alternate Units and Tolerances come with delivery 9. The
   previews are drawn by the core's generator, as the drawing's
   dimensions are.
   - 8a: the manager. The drawing's styles, all or those in use, the
     current one named above; the selected one's preview (a shape with
     a horizontal, a vertical, an aligned, an angular and a radius
     dimension, sized to the style's text) and how many dimensions,
     leaders and tolerances use it. Set Current copies every variable of
     the style into the drawing's header, as AutoCAD keeps them, so no
     `<style overrides>` shows. New starts as a copy of a chosen style.
     Rename (F2, right-click) carries the dimensions, leaders, tolerances
     and the style's sub-styles (`Name$0` to `Name$7`, never listed). Delete
     (Del, right-click) refuses Standard, the current style and a style in
     use, and takes the sub-styles. External styles are shown, never
     changed. Each change is an undo step named DIMSTYLE. Modify,
     Override and Compare are shown greyed. The ribbon, as the Text
     groups (ADR 0061 D7): in Annotate, the Dimensions group shows the
     style list and an Associative switch (DIMASSOC 2 or 1) at its right;
     in Home, a compact Dimensions group after Text keeps them in the
     panel under its name. Both have the gear, which runs `DIMSTYLE`. The
     list shows the selected dimensions' style (blank when they differ)
     and a choice gives it to them; with none selected it shows and sets
     the current style. Its last entry opens the manager;
   - 8b: Modify and New's five tabs (Lines, Symbols and Arrows, Text,
     Fit, Primary Units) with a live preview, drawn by the generator
     with the values as they stand before OK; Alternate Units and
     Tolerances shown greyed. The generator learns DIMATFIT 0 to 3 as
     AutoCAD's, what leaves the extension lines first when both text and
     arrows do not fit (best fit moving the arrows first for an angular
     dimension, the text for the others; DIMTIX keeping the text in)
     (maintainer, 2026-12-22). On OK, as AutoCAD's, the style is set and
     every dimension that names it is made again, in one undo step
     named DIMSTYLE; when it is the current style its variables are
     copied into the header too (maintainer, 2026-12-22). New's Continue
     opens the tabs with the chosen style's values, and the style is
     made only on their OK: Cancel leaves no style, and a name taken is
     said at Continue. An external style is never modified. To Python
     the variables are a dict keyed by AutoCAD's names (DIMTXT,
     DIMBLK1…), colors as `CadColor`, linetypes, arrows and the text
     style by name; a partial dict changes only what it names, an
     unknown key or a wrong type is refused, and a value out of range
     or a missing text style, linetype or block fails the operation
     with the drawing unchanged. The tabs look as the canvas board the
     maintainer approved (`ui/dialog_look.py`: framed groups, one column
     of labels, lists and numbers of one width each, the page chosen in
     orange), beside a preview that shows each value as it is changed
     (maintainer, 2026-12-23), the manager's too: the core tells whose
     each line is (the shape's, the dimension line's, the extension
     lines', the text's) with its linetype, and the interface draws it
     in that variable's color and lineweight; ByBlock and ByLayer, which
     depend on the dimension, in the house orange. A linetype is drawn at
     a sample's scale, and a TrueType text style in its font, though the
     drawing's texts keep the stroke font until milestone 04.7. A
     magnifier at the preview's top right turns its zoom on and off: the
     wheel or a click enlarges it at the cursor, dragging, the arrow keys
     or the wheel with Shift or Ctrl move it, the shape staying still
     while values change, and Esc brings it back to its size before it
     closes the dialog (maintainer, 2026-12-23).

     Arrowheads may have a color of their own, one for both ends, "As the
     dimension line" until one is chosen (maintainer, 2026-12-23).
     AutoCAD has no variable for it: an arrow takes DIMCLRD. It is kept in
     what AutoCAD does have, a block of the drawing as a style's arrow:
     `Arrow_Open_1`, `Arrow_ClosedFilled_255-128-0`, its lines in that
     color, named by DIMBLK, DIMBLK1 and DIMBLK2 and shown by AutoCAD as
     User Arrow. Read back, the block is that arrow in that color by its
     name and by what it holds; one changed since is a block like any
     other, and is never written over. ByBlock is not offered: in an
     arrow's block it is the dimension line's color. A style that keeps
     the line's color is written as before. The generator draws the arrow
     itself in its color, so it is where the plain one would be; the
     blocks of the open and closed arrows, the dot and the ticks also bring
     the line behind them, since AutoCAD's documentation says it trims the
     dimension line at a user's arrow, and ProgeCAD 2026 does. An arrow
     changed in Properties keeps the color, and
     PURGE keeps the blocks that styles, dimensions and leaders name as
     arrows. ProgeCAD 2026 draws them in their color (2026-12-27); AutoCAD
     is still to be checked. AutoCAD's own arrows have the blocks ProgeCAD
     makes for them: the open, the closed and the dot with the line behind
     them, and the dot as wide as an arrow is long, twice as before;
   - 8c: Override and Compare.
9. **Arc length, ordinate, jogged radius, tolerances and alternate
   units, and `DIM`.**

## Consequences

- **What the user sees first:**
  - delivery 2 shows little: a dimension AutoCAD made already has its
    block, so it is drawn as before. Only ordinary dimensions stored with
    no block, as some other programs write them, are drawn by the
    generator;
  - delivery 3 makes the first dimensions;
  - delivery 4 makes them follow their objects.
- **The engine:** it gets its first real evaluator in delivery 4. Its
  test evaluators stay for the engine's own tests.
- **Files:**
  - a drawing round-trips as before;
  - a dimension ours made, edited or regenerated is written with its block
    and, when associative, its `AcDbDimAssoc`, in the form AutoCAD writes,
    so AutoCAD and ProgeCAD redraw and keep it;
  - what ours does not draw or evaluate is kept as read.
- **What this ADR does not decide:**
  - annotative dimensions (04.14);
  - dimensions in paper space linked through a viewport to model space
    (the association's `trans_space`), which wait for layouts (04.5);
  - DIMREASSOCIATE, DIMDISASSOCIATE, DIMEDIT, DIMTEDIT, DIMSPACE and
    DIMBREAK, which come after the deliveries above;
  - no new library.
- **Python API:** it grows by the commands' needs only:
  - making a dimension;
  - reading its kind, measurement and style;
  - the styles' names;
  - DIMASSOC.
  Python never builds a dimension's block: the core does (technical
  contract).
- **Roadmap:** 04.3's row records this ADR and its deliveries.
