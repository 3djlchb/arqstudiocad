# A DWG entity's common data built on its layer

Found on 2026-12-11 by the reference machine, looking at where a DWG's
reading spends its allocations (malloc, free and the kernel are about a
quarter of reading a 100,000-line DWG). Corrected the same day in our
AcadRust fork (ADR 0017 D2): commit `a36f572`, immutable tag
`arqstudiocad/on-e80876a-dwg-read-allocations`, stacked on `96a089e`.

## What was wasted

Reading a DWG makes seven allocations per line. One backtrace was sampled
in every 500 allocations, and each allocation site took a seventh of the
samples:

1. the record's bytes, copied for its readers;
2. the record kept verbatim for writing back (`RawRecord`);
3. the record's bytes copied again into it;
4. the entity, shared (`Arc`);
5. the layer's name;
6. the default layer's name, `"0"`, built by `EntityCommon::new()` for
   the common data and then replaced by the layer read;
7. another `"0"`, built by `Line::new()` and then dropped when the common
   data read was put in its place.

The last two are thrown away.

## The correction

- The common data is now built on the layer read, by a crate-internal
  `EntityCommon::on_layer`. `EntityCommon::new()` keeps building it on
  `"0"`. This holds for every entity type.
- Lines, points, circles and arcs are built whole from what was read,
  without a default entity first.
- Every other type still builds a default entity first. That is one wasted
  allocation each, left for when one of them is common enough to matter.
- No public API changes.

Not done: the third allocation copies bytes the first already holds.
Sharing them would change `RawRecord::data`'s public type, which the
writer and the tests use.

## Checks

- Fork: its full default suite passes (3,992 tests). Clippy gives the
  same 627 warnings as at `96a089e`, and rustfmt the same output.
- The same documents. The 21 DWGs of the codec corpus, Autodesk's 18
  samples and a generated 100,000-line DWG were read at `96a089e` and at
  `a36f572`, then written back as DXF and as DWG. All 80 outputs are
  byte for byte the same.
- Allocations per read, at `96a089e` and at `a36f572`:

  | drawing | before | after |
  |---|---|---|
  | 100,000 lines | 711,539 | 512,003 (−28 %) |
  | colorwh.dwg | 261,691 | 226,206 (−14 %) |
  | tablet.dwg | 66,587 | 57,293 (−14 %) |

  The counts vary a little between runs, because reading uses several
  threads.
- Time, on the reference machine
  ([report](reference-machine/2026-12-11/dwg-read-allocations.txt)):
  - reading 100,000 lines: 3.4 % fewer instructions, but no fewer cycles;
  - opening that drawing in the application: 0.98 of the time;
  - the other drawings: unchanged.
