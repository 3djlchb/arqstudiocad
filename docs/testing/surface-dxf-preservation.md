# R2004 Surface associative data: codec correction

LibreDWG's `2004/Surface.dwg` (AC1018, SHA-256 `7ba7ea2e…6c38d3`, fetched by
`tools/fetch_codec_samples.py`) holds lofted surfaces with their associative
objects. Two of its seven edge action parameters could not be read, and the
drawing could not be saved as DXF. Investigated by Codex on the Windows
laptop (2026-11-07 to 2026-11-16, draft PR #183); its unpublished fix was
ported onto AcadRust 0.6.9 and completed on 2026-12-07 in our fork
(ADR 0017 D2).

## The defects

- **Two ellipses read as unknown.** The edge parameters `2E3` and `50F`
  cache an ellipse. The reader expected five scalars after its three
  vectors; a native R2004 record stores four (the two radii and the start
  and end angles) and ends there. The fifth read crossed the record's end,
  and both were kept as opaque records: the drawing opened with
  "2 objects the program cannot read yet", and a DXF save was refused, the
  file losing them (7 → 5 edge parameters).
- **The plane surface action's dependency lost.** A native R2004 plane
  surface action (`50C`) has no empty-value marker and dependency after its
  empty parameter body. The reader took the next layer's version and
  dependency for them: the surface body's dependency read as null instead
  of `50D`, its marker 0 instead of 7.
- **The revolved action's final flag dropped in DXF.** The revolved surface
  action (`368`) has a final flag (group 290) the DXF writer left out.
- **Four-arc composites** (`36B`, `416`) were misread by the codec before
  0.6.9; upstream 0.6.9 reads an arc with three scalars before AC1027 and
  four from it, which reads them right.

## What ProgeCAD shows (Codex, 2026-11-10)

ProgeCAD 2026 resolves all seven edge parameters of the original. Its own
**AutoCAD 2004 ASCII DXF** (Save As dialog, checked as AC1018) stores four
reals per ellipse and three per arc; its AC1032 export adds a fifth and a
fourth, zeros. Its `entget` shows the extra zeros for both. So the
four-scalar ellipse is the R2004 form, and an AC1018 curve written unchanged
into a later version would read back as other values.

## The correction

Fork `b4a331d` (immutable tag `arqstudiocad/on-e80876a-surface-preservation`,
stacked on `b2038ec`):

| | |
|---|---|
| Red tests | Codex's seven (`f94c040`…`9b63b88`), adapted to 0.6.9 (`b9c7b46`, `9c532df`) |
| Fix | `7ebd736` |
| Immutable tag | `arqstudiocad/on-e80876a-surface-preservation` |

- An R2004 ellipse that ends after four scalars is read with them, only as
  the whole curve of the edge, with no read error and nothing left in the
  record. Partial values, nested curves and other versions still fail.
- An R2004 plane surface action is read first without the empty-value tail,
  taken only if that consumes the record exactly; it is written without it
  in DWG and DXF when it had none.
- The revolved surface action writes its final flag to DXF.
- **A layout check instead of Codex's promotion refusal.** An associative
  curve read from a drawing is written only where its arcs and ellipses hold
  the scalars the readers expect in the target version (arc 3 before
  AC1027, 4 from it; ellipse 5, or 4 only as an R2004 whole curve); else the
  save fails rather than writing a curve that reads back as other values.
  A curve built in memory is written as given, as upstream's own reader
  tests need. Codex's four-arc reader was left out: upstream's reads arcs by
  version.
- The terminal-boundary guard follows upstream AcadRust's own AC1024 arc
  guard (MPL-2.0, our dependency), adapted to the measured R2004 ellipse.

The application saves a drawing in its own version, so the layout check does
not stop an ordinary save.

## Evidence

- **Fork:** the 11 focused tests and 4 new ones (DWG plane action bits, DXF
  plane action groups, curves built in memory, a four-scalar ellipse with
  more after it); full default suite 3,988 passed, 0 failed, 98 ignored.
  16 sabotages, each caught by its test.
- **Application:** `Surface.dwg` opens with nothing undecoded; saved as DWG
  and DXF, both verified and reopened with 18 entities. With the previous
  pin (`b2038ec`), the DWG kept two opaque records and the DXF was refused.
- **ProgeCAD 2026** (2026-12-07): the original, our DWG and our DXF all
  open; their 18 entities and the nine associative objects' 248
  full-precision properties (`entget`, 16 decimals) are equal to the
  original's.

| ProgeCAD 2026 | Opens | AUDIT errors | Properties unlike the original |
|---|---|---|---|
| Original | yes | 0 | — |
| Our DWG 2004 | yes | 0 | 0 of 248 |
| Our DXF 2004 | yes | 5 | 0 of 248 |

## Still open, found on the way

Both were the same with the previous pin (its DXF saved accepting the loss),
so not this correction's; they became reachable once the DXF save was no
longer refused. The second is corrected below.

- **Our DXF's AUDIT:** 5 errors, "Duplicate ownership of reference" for the
  five actions of the associative network `2DC` (`2DF`, `34E`, `367`, `412`,
  `50B`). The DWG save has none.
- **DXF to DWG:** our DXF reopened and saved as DWG was refused by ProgeCAD
  ("Object improperly read"), though our own read-back verified it.

## The DXF round trip (2026-12-13)

A drawing read from DXF has no DWG records to repeat, so its associative
objects are encoded anew, and four faults showed. Our own read-back could
not show them: our reader does not check a reference's type, and reads what
our writer writes.

Fork `f85baa0` (immutable tag `arqstudiocad/on-e80876a-assoc-network-dxf`,
stacked on `a36f572`):

| Fault | Red test | Fix |
|---|---|---|
| A DXF's classes renumbered in the held defaults' order | `de46453` | `5b4ad5c` |
| Associative references written with other reference types | `bddc21e` | `6c0feae` |
| The revolved action's final flag left out of DWG | `7d7ba53` | `95e8e9f` |
| A generic ACIS attribute's enums and 64-bit value untagged in SAB | `0748207` | `d57a244` |

- **Classes.** A DXF's classes were merged into the defaults the document
  holds, in their order and with their fields. They are now read first, in
  the file's order and with its fields, numbered from 500 as read; the
  defaults the file does not name follow.
- **Reference types.** As AutoCAD writes them: a path parameter owns its
  parameters (hard owner, DXF 360); an edge parameter's parameter and a
  surface action's surface dependency are soft pointers (DXF 330).
- **The revolved action's final flag** (DXF 290, already written to DXF) is
  read and written in DWG after its class version. A record written without
  it, as our writer did before, still reads: the reader takes the flag only
  when the record holds one more bit.
- **SAB.** A generic attribute (`int64_attrib-name_attrib-gen-attrib`, an
  `AcProfileEdgeIndex`) stores four enums before its name and a 64-bit value
  after it. Converted from SAT, all five were written as 32-bit integers, and
  ProgeCAD found the extruded, revolved and swept surfaces' modeler data
  empty ("Data stream is empty") and removed it.

Evidence:

- **Fork:** nine new tests (three on classes, three reference types read
  back from the written record, the flag kept in AC1018 and AC1032, a record
  without it still read, the attribute's SAB tags) and two on the sample
  (its classes in order through DXF; all five surfaces' SAB equal after
  DWG → DXF → DWG); full default suite 4,000 passed, 0 failed, 100 ignored.
  Nine sabotages, each caught by its test.
- **Application:** Rust (1,441) and Python (2,178) suites; the codec
  samples' eleven corpus tests; Autodesk's 18 samples round-tripped and
  edited (only the condominium's five known boxes, NURBS solids).
- **ProgeCAD 2026** (2026-12-13, the application's build): the four files
  open; the 18 entities' and the nine associative objects' 280 captured
  lines (`entget`, 16 decimals) equal the original's in each.

| ProgeCAD 2026 | Opens | AUDIT errors | Captured lines unlike the original |
|---|---|---|---|
| Original | yes | 0 | — |
| Our DWG 2004 | yes | 0 | 0 of 280 |
| Our DXF 2004 | yes | 5 | 0 of 280 |
| Our DXF saved as DWG 2004 | yes (refused before) | 1 | 0 of 280 |

Still open:

- **Our DXF's five AUDIT errors** are ProgeCAD's: its own DXF of the
  original (AC1032, 2026-12-08), reopened, gives the same five on the same
  actions. Nothing to correct in the codec.
- **The lofted surface's material** (one error on the DXF saved as DWG:
  `AcDbLoftedSurface(34D)`, material `35A` invalid, set to ByLayer). A
  surface's second ACIS body, the profile's edges and curves
  (`extra_acis_data`), is not written to DXF nor read from it, so the DWG
  made from our DXF lacks it. Carrying it through DXF is a codec change of
  its own.
- ProgeCAD audits 203 objects in the DWG made from our DXF and 212 in our
  direct DWG; not yet explained.
