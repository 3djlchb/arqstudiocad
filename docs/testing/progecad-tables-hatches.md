# Tables and hatches made here, in ProgeCAD

The checks [ADR 0069](../architecture/adr/0069-tables.md) and
[ADR 0070](../architecture/adr/0070-hatches.md) ask for before their deliveries
are taken as done: a table and a hatch made here, opened in ProgeCAD.

## Method

- **Date and machine:** 2026-12-27, the Windows development machine (Windows 11
  Pro), with the maintainer's permission to automate ProgeCAD.
- **Program:** ProgeCAD 2026 Professional, Spanish, 26.0.12.5 (`ACADVER` 19.0i).
- **Code:** `feature/table-conditional` (ADR 0069, delivery 11a); then, for the
  tables, this branch with the two defects corrected.
- **Drawings:** synthetic ones made for this through the Python API, saved as DWG
  2018 and DXF: nine tables and fourteen hatches; for the tables checked again,
  seven more, turned in as many ways. No drawing of a person's.
- **In ProgeCAD,** by Lisp: `AUDIT` without fixing and the data of each object, in
  the DWG and the DXF; then, in the DWG, a picture, edits, and a save as DWG that
  was read again here. Where ours did something unexpected, the same was done
  with an object made by ProgeCAD.

## Results

**Opening.** The four files open, and `AUDIT` finds 0 errors in each.

**Tables.** The data are the same in DWG and DXF:

| What | In ProgeCAD |
|---|---|
| Rows, columns, heights, style, texts | Same as ours |
| Fill, text color, bold, italics, underline, height, alignment, hidden borders | Shown |
| Merged cells, numbered and bulleted lists | Shown |
| Number format (3 decimals) | Shown |
| Predefined design, *Medium 1* | Shown, bands included |
| Conditional fill (11a) | Shown |
| `BLOCK`, `BLOCK.DATA`, `BLOCK.COUNT` | The block and the values are shown |
| `SUM`, `AVERAGE` and arithmetic | **Worked out again** when a cell they name changes |
| A table turned 30° | Drawn level at first; **corrected** (below) |

**Saved by ProgeCAD and read again here:** texts, merged cells, lists, formats,
the design, the rule and the formulas AutoCAD has come back. **Our own formulas
did not** until they were corrected (below).

**Hatches,** with the same data in DWG and DXF: solid, lines, crossed lines, three
patterns, a background color, two gradients, transparency, islands, and an
outline of loose lines and an arc. Their areas are exact, and all are as
associative as they were made. When their outlines are moved together, the
associative ones follow and the other stays. With a corner stretched they
follow too, except the one with an island in an island. In the drawing ProgeCAD
saved, all the others are read here with their fill and the area it gave. More
boundaries, every pattern and the gradients are in
[their own report](progecad-hatches.md).

## Two defects of ours, corrected

1. **Our own formulas were lost when ProgeCAD saved,** even with nothing edited:
   `MAX`, `BLOCK`, `BLOCK.DATA` and `BLOCK.COUNT` were tried, and any other that
   AutoCAD does not have was kept the same way. Their last value stayed, as plain
   text. They were written only as custom data of the cell, which ProgeCAD drops.
   Now the table's extension dictionary has a copy
   (`crates/arq-document/src/table_beside.rs`), as the rules of 11a, with how a
   text longer than its cell is set.
2. **A turned table was drawn level.** Both write the same direction (group 11),
   but ProgeCAD keeps the table's block already turned, and draws the block as
   it is. Ours was written level. Now it is written turned
   (`crates/arq-document/src/tables.rs`), and a level one, of before, is still
   read. This answers what ADR 0069 left to be compared (*Turned tables*). How
   AutoCAD keeps it is still to be confirmed.

**Checked again in ProgeCAD** the same day, `AUDIT` with 0 errors:

- The four formulas come back from a drawing only saved there, and from one
  edited there.
- Turned 30°, 45°, 90°, 135°, 180°, 270° and 330°, from DWG and DXF, the tables
  are drawn as here. The one of 30° stays so when ProgeCAD works out its fields
  and regenerates. Saved there, the others are read here in the same place, with
  their formula and their text in one line or shrunk to fit.

## Not a defect

- **An island in an island,** stretched before the outline around it, so that it
  crosses it: the hatch stops being associative. ProgeCAD does the same, to the
  same area, with its own hatch in the same order.
- **`AVERAGE`:** ours is drawn as 15. ProgeCAD gives its text as 15.0000, and that
  is what the cell has once it saves it. Why was not looked into.
- **A text shrunk to fit** is drawn there a little wider than its cell, and one
  in one line shows a little more than here. Why was not looked into.

## Not checked

- Other versions than DWG 2018 and its DXF, and AutoCAD.
- Subtotals, tables made from the drawing's blocks, vertical and justified texts,
  bars and icons of the rules.
- ProgeCAD's own commands for editing a table or a hatch by hand.
