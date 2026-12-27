# Associative dimensions made here, in ProgeCAD: Windows check

ADR 0059 delivery 4b: `DIMLINEAR` and `DIMALIGNED` make a dimension
associative when DIMASSOC is 2 and its points are picked on an object
snap (endpoint, midpoint, center, intersection) or the object is picked
with `<select object>`. The `AcDbDimAssoc` object is written as AutoCAD
writes it (an entry `ACAD_DIMASSOC` in the dimension's extension
dictionary, the reactors on the dimension and its objects). This check,
on the Windows laptop with ProgeCAD, says whether ProgeCAD reads those
dimensions as associative and moves them with their objects.

Use only a new drawing made for the check, never a private one. Record
the ProgeCAD version, the file format and version, and what was picked.
Do not change global desktop settings through automation.

## Drawing it here

In a new drawing, World UCS, Top view, running object snaps END, MID,
CEN and INT on, DIMASSOC 2 (the default):

1. `LINE` (0,0) to (100,0). `DIMLINEAR`, click the line's two ends,
   place the dimension at y = 20.
2. `PLINE` a closed square (200,0), (300,0), (300,100), (200,100).
   `DIMALIGNED` from its vertex (300,0) to the midpoint of its top
   segment (250,100).
3. `CIRCLE` center (450,50), radius 20. Two lines crossing at (550,0):
   (530,0)-(570,0) and (550,-20)-(550,20). `DIMLINEAR` from the circle's
   center to the intersection.
4. `ARC` center (700,0), radius 30, from 0° to 180°. `DIMLINEAR`, Enter
   (`<select object>`), pick the arc.
5. Control: `DIMLINEAR` with both points typed, `0,-40` and `100,-40`.
6. Check here first: Properties says Associative Yes for 1–4 and No
   for 5; `MOVE` the line, the square, the circle and the arc, and the
   dimensions 1–4 follow; `UNDO` the moves.
7. Save as DWG 2018, DWG 2000 and DXF 2018.

## In ProgeCAD

For each of the three files:

1. Open it. `AUDIT` with No fix: record the errors (expected none).
2. Select each dimension and record whether Properties (or `LIST`)
   calls it associative; ProgeCAD's `DIMREASSOCIATE` highlighting, if it
   has one, is evidence too.
3. `MOVE` the line by (10,10): dimension 1 moves with it. `STRETCH` one
   vertex of the square: dimension 2 follows that vertex or segment
   midpoint. `MOVE` the circle and one of the crossing lines: dimension 3
   follows both. `MOVE` the arc: dimension 4 follows. Dimension 5 does
   not move.
4. Save in ProgeCAD, reopen here, and check that the dimensions are still
   associative and follow their objects.

Attach the observations to the delivery 4b pull request, or to a later
one, from the Windows agent. Only this synthetic drawing may be shared
through GitHub, with the maintainer's approval.

## Angular dimensions (delivery 6b)

`DIMANGULAR` writes its `AcDbDimAssoc` in the slots ObjectARX's
`dbdimassoc.h` names: by two lines, slots 0–3 the first line's start
and end and the second line's start and end, as LibreDWG's
`example_2000.dwg` (saved by AutoCAD) writes one; by three points,
slots 0–2 the first point, the second point and the vertex, for which
no AutoCAD sample was found. Check both
ProgeCAD and, if one is at hand, AutoCAD (a trial or a viewer that
reports associativity), here first, then there:

1. `LINE` (0,0) to (100,0) and (0,0) to (70,70). `DIMANGULAR`, pick the
   two lines, place the arc at (60,20).
2. `ARC` center (300,0), radius 50, from 0° to 120°. `DIMANGULAR`, pick
   the arc, place the arc at (300,70).
3. `CIRCLE` center (500,0), radius 40. `DIMANGULAR`, pick the circle at
   its right quadrant, then its top quadrant with the QUA snap off and
   END off (a point typed: `500,40`), place the arc at (530,30).
4. `LINE` (700,0) to (800,0). `DIMANGULAR`, Enter, vertex on the line's
   start (END), first point on its end (END), second point typed
   `700,100`, then `Q`, quadrant `710,10`, place the text at `650,0`.
5. Here: Properties says Associative Yes for 1–4; `ROTATE` the second
   line of 1 about (0,0) by 20°, `STRETCH` the arc of 2 to 150°, `MOVE`
   the circle of 3 and the line of 4: each angle follows. `UNDO`.
6. Save as DWG 2018, DWG 2000 and DXF 2018; in ProgeCAD, as above:
   `AUDIT`, associative or not, the same edits, then save there and
   reopen here.

If ProgeCAD or AutoCAD reads the slots in another order (a dimension
jumping to other points when its object moves), record which point went
where: the slots are then to change, in a pull request of their own.

## Baseline and continued dimensions (delivery 7)

`DIMBASELINE` and `DIMCONTINUE` copy the base's reference for the point
they share. From an angle by two lines, the vertex is an intersection
reference (snap 6) to the two lines' objects, or to two segments of one
polyline by their markers. Check, here first, then in ProgeCAD (and in
AutoCAD if one is at hand):

1. `LINE` (0,300) to (100,300) and (100,300) to (250,300). `DIMLINEAR`
   from the first line's start to its end (END both), the line at
   y = 320. `DIMCONTINUE`, the second line's end (END). `DIMBASELINE`,
   Select the first dimension near its first point, the second line's
   end (END).
2. `LINE` (400,300) to (500,300) and (400,300) to (470,370).
   `DIMANGULAR` by the two lines, its arc at (460,320). `DIMCONTINUE`,
   point typed `400,400`. `DIMBASELINE`, Select the angle near its
   first line, point typed `330,370`.
3. `PLINE` (700,300), (600,300), (600,400). `DIMANGULAR` by its two
   segments, its arc at (630,330). `DIMCONTINUE`, point typed `500,300`.
4. Here: Properties says Associative Yes for all; `MOVE` the second line
   of 1 by (0,0) to (20,0); `ROTATE` the second line of 2 about
   (400,300) by 10°; move the polyline's corner of 3 with its grip: each
   shared point and vertex follows. `UNDO`.
5. Save as DWG 2018, DWG 2000 and DXF 2018. In ProgeCAD: `AUDIT`, then
   check whether each is associative and make the same edits. Then save
   there and reopen here.

If the vertex of 2 or 3 does not follow there, or `AUDIT` reports the
intersection reference, record it. A free vertex is then to be written,
in a pull request of its own.

## Observations

2026-12-27, Windows 11 Pro (the development machine), ProgeCAD 2026
Professional 26.0.12.5, with synthetic drawings made by a script that
picks the points as the steps above do. DWG 2018, DXF 2018 and DWG 2000
(the header of the last one read AC1015). The edits were
made in ProgeCAD by script, and every dimension's points and measure were
read after each one, there and here. The three formats gave the same.

- `AUDIT` finds no errors, before the fixes below and after them.
- All the dimensions that are associative here are so there, and the
  control one (both points typed) is not. The slots of the angles by two
  lines, an arc and three points are read in the order written.
- These follow in ProgeCAD to the same points and measure as here: by a
  line, a vertex, a midpoint, a center, an intersection, an arc's ends
  (once fixed), radius and diameter, an angle by two lines, and baseline
  and continued ones, with the shared vertex of steps 2 and 3 of
  delivery 7. No free vertex is needed.
- Edited and saved in ProgeCAD, and opened here, they are still
  associative.

**Defects found, ours, corrected with this check:**

1. An arc's end was written as its start with another angle (snap 13, not
   1). ProgeCAD goes by the kind of point alone, so a dimension of an arc
   collapsed onto its start when the arc moved. It is written as an
   endpoint now, and a drawing saved before is still read.
2. A radius and a diameter did not say that their text was put by hand
   (128 in group 70, as ProgeCAD's own say), so ProgeCAD moved it to the
   style's place when they followed.
3. The arrow blocks of the open and closed arrows and the dot had no line
   behind them, nor had the ticks with a color of their own, and the dot
   was half as wide as ProgeCAD's. ProgeCAD cuts the dimension line at the
   arrow, so it left gaps when it drew them again. Now the arrows look the
   same before and after ProgeCAD draws them again.

**ProgeCAD's own ways, not changed:**

- An angle by an arc, a circle or three points can turn to the opposite
  sector when it follows. ProgeCAD does the same with an angle by an arc
  that it made itself, to the same points; its own by three points was not
  compared.
- An angle by a circle: ProgeCAD ties the two picked points to the circle
  ("nearest" snaps), so they move with it. Ours tied the vertex only, until
  the change below.
- When a circle's radius changes, ProgeCAD leaves the text of a radius or
  diameter where it was put. Ours keeps its distance from the circle.
- A moved text is shown as ours on opening. When ProgeCAD draws it again,
  with DIMTMOVE 1 the leader goes to a landing line under the text, not to
  the nearer end of the text; with DIMTMOVE 0 the dimension line goes
  through the point where the text's middle was, and the text above it.
- Texts above the line are up to 0.2 units from ours in DWG 2018 and DXF, and
  0.02 in the DWG 2000, for the fonts' own height.

Not checked: AutoCAD, for want of one.

### An angle by a circle, tied to it (2026-12-27)

The same machine and version, DWG 2018 and DXF 2018, the angles made with
`DIMANGULAR`. First, what ProgeCAD does with its own:

- The first point is on the circle, wherever in the pick box it was picked,
  and is tied to it by its angle. The second is tied too when it is on the
  circle; off it, it is free, also at a line's end with END on (given by
  a script).
- With a larger radius, the points slide out to the circle, the angle and
  its arc as they were.

Ours do the same now, and the second point follows what its object snap
names. There, `AUDIT` finds no errors, and with the circle moved and its
radius changed the points, the text and the measure are as here; the point
that says where the arc is can be another of the same arc. Those ProgeCAD
made are associative here now, and follow; ours saved there still do.

One difference: when the circle and its angle are turned together, ProgeCAD
puts the angle back where it was, since a circle has no turn. Ours turns
with it.
