# Writing a DWG: the handles of every entity gathered twice

Found on 2026-12-27 by the reference machine, which saved a DWG of 100,000
lines 1.17 to 1.23 times as slowly as on 2026-11-19
([report](reference-machine/2026-12-27/viewport.txt), point 4). Corrected the
same day in our AcadRust fork (ADR 0017 D2): commit `06593bb`, immutable tag
`arqstudiocad/on-e80876a-dwg-write-handles`, stacked on `f85baa0`.

## Where the time went

AcadRust 0.6.9 writes that drawing in 115 ms; 0.6.8 took 83. Two of the
passes it added put the handle of every entity into a set hashed with
SipHash, one after the other:

- **`prepare_unique_seqends`.** A block reference copied in an application
  keeps the handle of its source's SEQEND, and a heavy 2D polyline those of
  its vertices too. Two records were then written under one handle, and the
  reader kept one. To find them, it gathered the handles of the whole
  drawing, also when nothing in it has a SEQEND.
- **`build_live_handles`.** Reactors and draw-order entries that point at
  nothing are not written. To know what there is, it gathered the handles
  of the whole drawing once more.

## The correction

- The first pass now gathers the handles that *claim* a place: the SEQENDs
  of block references, and the vertices and SEQENDs of heavy polylines. None,
  in most drawings, and it is over. Of the other records it keeps only the
  handles that match one of them, in a foldhash set under its own seed, as
  the document's other maps. A handle is cleared in the same cases as before.
- The entities are already in the document's `entity_index`, from which the
  writer writes them. It is asked first, and the set keeps the records that
  are not entities: attributes, vertices, SEQENDs, objects and tables.
- No public API changes.

Beside it, in `arq-document`: saving compares the drawing with the file just
written, and that took the layers with their object counts, which walks the
whole drawing four times. It never looked at the counts, and now takes the
layers without them.

## Checks

- **The same bytes.** 40 drawings (Autodesk's public samples, the codec's
  and a generated one of 100,000 lines) read and written as DWG and as DXF
  at `f85baa0` and with the change: 80 files, byte for byte the same.
- **Four new tests in the fork.** A SEQEND handle that a layer or a block's end
  holds, a heavy polyline's vertex handle that a layer holds, a copied heavy
  polyline, and reactors to records that are not entities. Five sabotages,
  one at a time, each caught; the vertices left out of the claims escaped at
  first, and the vertex test was added for it.
- **The fork's full default suite**: 4,004 tests passed, 100 ignored,
  before the vertex test was added; its file passes with it.
- **Time.** Writing the drawing of 100,000 lines on the reference machine,
  the engine alone, three alternated rounds of 15 writes, medians: 112.1 ms
  at `f85baa0`, 91.6 with the change, 0.82 of the time.
