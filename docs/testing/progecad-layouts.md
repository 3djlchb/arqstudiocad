# Layouts made here, in ProgeCAD

The check [ADR 0072](../architecture/adr/0072-layouts.md) asks for: sheets of
ours opened and plotted in ProgeCAD, and its own sheets opened here.

## Method

- **Date and machine:** 2026-12-27, the Windows development machine (Windows 11
  Pro), with the maintainer's permission to automate ProgeCAD.
- **Program:** ProgeCAD 2026 Professional, Spanish, 26.0.12.5 (`ACADVER` 19.0i).
- **Code:** `feature/layouts-layers` (delivery 6); then `feature/title-blocks`
  (delivery 7), with the defect found corrected.
- **Drawings:** synthetic ones made for this through the Python API, saved as DWG
  2018 and DXF, with four and five sheets: viewports at several scales, locked,
  off, clipped to a circle and to an outline with an arc, with frozen layers, in
  3D and in each visual style; and our two templates. No drawing of a person's.
- **In ProgeCAD,** by Lisp: `AUDIT` without fixing, the data of each sheet and
  viewport, each tab visited, sheets plotted to PDF, edits, and saves in several
  versions that were read again here.

## Results

**Opening.** Every file opens, and `AUDIT` finds 0 errors in each. The data are
the same in DWG and DXF:

| What | In ProgeCAD |
|---|---|
| Papers, margins, orientation, 1:1; the tabs' order and the one in front | Same as ours |
| Viewports: middle, size, scale, lock, on or off, layers frozen, a 3D view | Same as ours |
| Visual styles | Only X-Ray came at first; **corrected** (below) |
| A layout without a paper | Given an A4 and a viewport when its tab is visited, as one of its own |

**Plotted** to PDF, the scales are exact, the layers frozen in a viewport are
missing in that one alone, a viewport that is off is empty, and what a clipped
one shows ends at its circle or its outline.

**Edited there.** When the edge of a clipped viewport is moved or scaled, the
viewport goes with it; when it is erased, so is the viewport.

**Saved by ProgeCAD** as DWG 2000, 2004, 2007, 2010 and 2013, and as DXF 2000,
the sheets read here have the same papers, order, views, locks, frozen layers,
edges and styles. Two of them, given another paper here and opened there again,
have 0 errors and the new paper.

**Its own templates.** Its 105 template files, with 123 sheets, open here with their
papers, margins and viewports.

**Our title blocks (delivery 7).** `AUDIT` finds 0 errors in the two templates,
and in a drawing with a sheet brought from them. The seven sheets have their
paper and their viewports. Plotted there, one of each size from A4 to A0 shows
the title block with its lineweights, its accents and its folding marks; the
viewport's frame is not plotted, and the model is at the scale said here, 1:50.
The template saved by ProgeCAD is read here the same.

## Defect found and corrected

ProgeCAD reads the visual style of a viewport only from the drawing's
`VISUALSTYLE` object, and ignores its render mode. A drawing of ours has that
object for X-Ray alone, so its viewports in Hidden or Shaded came as 2D
Wireframe, and were plotted so. Every style but 2D Wireframe is now given
AutoCAD's object, as X-Ray was ([ADR 0057](../architecture/adr/0057-visual-styles.md),
amendments of 2026-12-27). Checked again, ProgeCAD keeps them, and plots Hidden
with its hidden lines removed.

## Not checked

- **AutoCAD:** nobody on the project has it.
- ProgeCAD's `-LAYOUT`, Template, given our file: automated, it did not
  finish, and no control with another file was made. Opening the template and
  saving a sheet of ours in a drawing were checked instead.
- A clipped viewport made by ProgeCAD: its command could not be automated.
- What Shaded looks like there, beyond the style being kept.
