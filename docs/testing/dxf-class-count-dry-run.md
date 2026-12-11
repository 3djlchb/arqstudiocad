# A DXF save's dry run for the CLASSES counts: codec correction

Found on 2026-12-07 on the reference machine, measuring the
[AcadRust 0.6.9 upgrade](acadrust-069-upgrade.md) as #321 asked
([report](reference-machine/2026-12-07/acadrust-069.txt)). DWG reading and
writing were as the upgrade found, but a 100,000-line DXF, which #321 did not
measure, wrote 1.11 times as slowly and read 1.06 times as slowly. Corrected
on 2026-12-10 in our AcadRust fork (ADR 0017 D2), for writing; reading is
still slower (below), corrected later the same day
([reading's correction](dxf-read-passes.md)).

## Where the time went

Each phase timed apart on the generated 100,000-line DXF, before #321
(`52fa010`) and after it (`52c2f99`), medians of seven, five rounds:

| Phase | Before | After | Ratio |
|---|---|---|---|
| The engine's read alone (`DxfReader`) | 202 ms | 228 ms | 1.13 |
| The engine's write alone (`DxfWriter`) | 154 ms | 215 ms | 1.39 |
| `Document::open` | 228 ms | 250 ms | 1.10 |
| `Document::save` | 705 ms | 799 ms | 1.13 |

Our own layer took the same time in both: the difference is the engine's.

**Writing.** Upstream `d77ff158` ("write CLASSES instance counts from the
records written", upstream #177) made a DXF save of AC1018 or later write the
whole drawing twice. The first time is a dry run into a writer that only
counts the classes' records, because the CLASSES section comes before the
records it counts. perf put that dry run first among what grew (about 1,500
samples of 26,800). The handles a save keeps valid, gathered for both passes,
were hashed by SipHash, the second cost.

**Reading.** The growth is spread: more work in `resolve_references`, in
hashing handles, and in the reader. Not corrected here.

## The correction

Fork `bb8d6f6` (immutable tag `arqstudiocad/on-e80876a-dxf-dry-run`, on
`b4a331d`, the surface preservation pin):

- The dry run writes only BLOCKS, ENTITIES and OBJECTS, the sections whose
  records it counts. It skips the header, CLASSES, the tables, ACDSDATA and
  the thumbnail.
- It passes over an entity whose DXF name is always the same and is not among
  the drawing's classes: a point, a line, a circle, an arc, an ellipse, a
  solid or trace, a 3D face, a ray, an xline, a lightweight polyline, a text.
  Any other entity is written as before. One of those kinds is still counted
  when the drawing declares a class by its name.
- The valid handles are hashed by foldhash under a seed of their own (the
  document's `SeededState`, which upstream uses for keys read from a file),
  not SipHash.

## Checks

- **The same bytes.** Autodesk's 18 sample DWGs, the generated 100,000-line
  DXF and the generated 100,000 arcs and circles, each read and written to
  DXF by the engine at `b4a331d` and at `bb8d6f6`: all 20 outputs identical,
  byte for byte. The samples are read in place; the outputs stay outside the
  repository.
- **A test.** `counts_hold_among_entities_the_dry_run_passes_over`, with
  upstream's three tests in `tests/dxf_class_instance_count.rs`: three
  WIPEOUTs among 6,000 lines, circles and texts are counted 3, and four
  lightweight polylines are counted 4 when a class names them. Skipping those
  kinds even when a class names them makes it fail.
- **The fork's full default suite:** 3,989 tests passed, none failed, 98
  ignored, as before.

## Measured

The engine's write alone, base `b4a331d` against `bb8d6f6`, medians of five
alternated rounds on the reference machine:

| Drawing | Base | Corrected | Ratio |
|---|---|---|---|
| 100,000 lines (generated DXF) | 206.9 ms | 165.5 ms | 0.80 |
| 100,000 arcs and circles (generated DXF) | 203.8 ms | 156.9 ms | 0.77 |
| colorwh.dwg | 123.1 ms | 110.3 ms | 0.90 |
| tablet.dwg | 20.2 ms | 15.0 ms | 0.74 |
| visualization_-_conference_room.dwg | 89.4 ms | 83.1 ms | 0.93 |

The application's save, three alternated rounds on the reference machine
([the floor report](reference-machine/2026-12-10/dxf-dry-run.txt)): 0.93
at 100,000 lines, 0.92 at 100,000 arcs and circles, 0.96 for colorwh; the
20 DXFs' saves 0.98 in all, their opening unchanged (1.00).
