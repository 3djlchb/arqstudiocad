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

## Observations

Pending.
