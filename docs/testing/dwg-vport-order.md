# A DWG's VPORT table in VPORT_CONTROL's order

Found on 2026-12-11 building tiled viewports
([ADR 0052](../architecture/adr/0052-model-viewports.md)) and corrected the
same day in our AcadRust fork (ADR 0017 D2), commit `96a089e`, immutable tag
`arqstudiocad/on-e80876a-vport-order`, stacked on `b4c00cb`.

## What was wrong

A drawing tiled in several viewports keeps one `*Active` VPORT record per
viewport. The first the table lists is the current one, which also carries
the view and the grid of a drawing seen in one viewport. The DXF reader keeps
the records in the order the file lists them. The DWG reader decoded every
record in handle order and added it to the table in that order. A viewport
made after the current one has a higher handle, so a drawing saved to DWG
with that viewport current read back with another one current.

## The correction

VPORT_CONTROL lists the table's records in the file's order. The DWG reader
now reads that list where it already reads the control's handle, and puts the
table's records in that order once all are read. Records the list leaves out
follow, as they were. When the order already matches, nothing is touched. The
DWG writer already wrote the list in the table's order.

## Checks

- Fork: a new test, `tests/vport_table_order.rs`, writes two viewports, the
  current one with the higher handle, to DWG R2000, R2004 and R2018 and to
  DXF, and reads them back in order. With the reordering taken out, the DWG
  case fails. The fork's full default suite passes (3,992 tests).
- The corpus: the VPORT tables of its 21 DWGs, read before and after, are the
  same, record for record. Each holds a single `*Active` record: no sample
  has a tiled configuration.
- Here: `tiled_viewports_tests.rs` saves two viewports to DWG and DXF and
  reads them back with the same current viewport.

## Still to check

That AutoCAD and ProgeCAD list the current viewport first in VPORT_CONTROL
too, and open our tiled drawings with it current. ProgeCAD is checked only on
the Windows laptop; a drawing tiled there, read here, and one of ours opened
there will settle it.
