# Hatches made here, in ProgeCAD, in detail

What [ADR 0070](../architecture/adr/0070-hatches.md) had left "not checked yet"
in ProgeCAD: following a boundary, the shipped patterns, an exported `.pat`, the
gradients and the background color. The first check is in
[Tables and hatches made here, in ProgeCAD](progecad-tables-hatches.md).

## Method

- **Date and machine:** 2026-12-27, the Windows development machine (Windows 11
  Pro), ProgeCAD 2026 Professional, Spanish, 26.0.12.5.
- **Code:** this branch, with the defect below corrected.
- **Drawings:** synthetic, made through the Python API, saved as DWG 2018 and DXF
  2018, and for the boundaries as DWG 2000 too (header `AC1015`).
- **In ProgeCAD,** by Lisp: `AUDIT` without fixing, the edits, a picture, and a
  save as DWG, read again here. The same edits were made here, and with hatches
  ProgeCAD made itself on the same boundaries.

`AUDIT` finds 0 errors in every drawing.

## Following a boundary

Twelve hatches: a circle, an ellipse, a polyline with arcs, an island, loose
lines, a text as an island, a block reference, a square that is turned, scaled
and mirrored, two areas in one hatch, a hatch moved alone, an erased boundary,
and a line with an arc. Twenty-two edits, and after each one the area, whether
it is associative, and the box around it, for all twelve.

- **The same as here** in DWG 2018, DXF 2018 and DWG 2000, once the defect below
  was corrected.
- **Saved by ProgeCAD** and read again here, each is as associative as ProgeCAD
  left it.
- **ProgeCAD's own twelve** are read here as associative, and follow the same.

**Not defects:**

- **An open boundary.** Moving one line of several, or changing the radius of an
  arc joined to a line, opens it. Ours stops following. ProgeCAD's own does the
  same if it was made by picking a point; if it was made by selecting objects, it
  closes the gap and goes on.
- **The area around a text.** The `Area` ProgeCAD gives does not take the text's
  box away: 10,000, where ours is 8,706.
- **The box around a hatch** reaches there to an island moved outside the edge,
  which fills nothing.

## A defect of ours, corrected

**A hatch around a text stopped following** when the text was moved in ProgeCAD.
The loop of the text was marked as derived (92 = 14). In a test with each mark
changed on its own, 14 drops the association, and 10, or 9, keeps it. It is
written as 10 now (`crates/arq-document/src/hatch_made.rs`). How AutoCAD marks
such a loop is still to be seen: none of the samples at hand has one.

## Patterns

- **The 121 shipped patterns,** each in a square whose edges do not lie on its
  lines, taken apart with `EXPLODE`: 61,379 strokes and dots there and here, and
  the same number and total length in each pattern. Four have no stroke in that
  square, there or here. With edges lying exactly on lines of the pattern, 29
  differ by one or a few strokes: the ones on the edge itself.
- **Exported as `.pat`** from here, one file each, and used by name in ProgeCAD:
  all 121 make a hatch, and 117 have the definition ours has. The other four are
  `ASPHALT`, `DIAMONDS`, `GLASS` and `WATER`: ProgeCAD has patterns with those
  names in its own files, and uses its own. To use ours there, export it under
  another name. A drawing made here is not affected: it keeps the lines.

## Gradients and background color

Compared by eye, in pictures: the nine gradients, centered and not, turned 30°,
and in a circle; background colors under three patterns; transparency; and a
gradient of a single color.

- **The same:** the figure, the order of the colors, the angle, the way it is
  shifted, the background colors and the transparency. DWG and DXF give the same
  picture.
- **How far a color reaches differs.** In ProgeCAD the spherical ones reach the
  outer color at the middle of the sides, ours at the corners; the hemispherical
  ones reach less at the top; and the curved ones, not centered, shift sideways
  as well as up. Not changed: which one AutoCAD does is still to be compared.
- ProgeCAD leaves a corner without color in a hemispherical one turned 30° in a
  long rectangle.

## Older versions: gradients in DWG 2000 and R14

The same 45 hatches, 38 of them gradients, saved in each version and read again
here; those of DWG 2000, DXF 2000 and DWG 2004 also opened in ProgeCAD, with 0
errors in `AUDIT`.

| Version | Read again here | In ProgeCAD |
|---|---|---|
| DWG and DXF 2004, 2007, 2010, 2013, 2018 | All the same | 2004 and 2018: the same picture |
| DXF 2000 and R14 | Gradients kept | 2000: gradients shown |
| DWG 2000 and R14 | At first, every gradient was a solid ByLayer; **corrected** | 2000: solids of their first color |

- **A defect, corrected.** A DWG has a place for gradients from 2004 on. Saved
  before that, both colors, the figure and the angle were lost, and nothing said
  so. It happened only to a drawing opened from such a file, since a drawing is
  saved in its own version. Now each is written as a solid of its first color,
  with a record of what it was beside it
  (`crates/arq-document/src/gradient_beside.rs`), and saving says that other
  programs show solids.
- **Checked again,** DWG 2000 and R14: `AUDIT` with 0 errors, solids of the first
  color in ProgeCAD, and from the DWG 2007 it saves, the 38 gradients read here as
  they were. One given another color there stays a solid of that color.
- AutoCAD leaves data of its own beside such a hatch to have its gradient back.
  The codec reads it, and it is not written: no sample at hand has any to go by.
- **As designed:** before 2004 there is no transparency, and a true color goes as
  the nearest of the 255. Background colors, kept in the extended data, stay as
  they are.

## Not checked

- AutoCAD, for want of one.
- The 121 patterns in DWG 2000: only two of them, and lines.
- ProgeCAD's own commands for editing a hatch by hand.
