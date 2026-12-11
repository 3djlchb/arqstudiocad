# Reading a DXF: the passes over every entity added since 0.6.8

Found on 2026-12-07 on the reference machine, while measuring the
[AcadRust 0.6.9 upgrade](acadrust-069-upgrade.md): a 100,000-line DXF read
1.06 times as slowly in the application
([report](reference-machine/2026-12-07/acadrust-069.txt)), and 1.13 times as
slowly in the engine alone ([writing's correction](dxf-class-count-dry-run.md)).
On 2026-12-10, in our AcadRust fork (ADR 0017 D2), three of the passes
that grew are made cheaper. That recovers part of the slowdown, most clearly
in a DXF that holds only entities.

## Where the time went

The engine's read alone (`DxfReader` on bytes in memory), profiled with
`perf` on the generated 100,000-line DXF, at the pin before 0.6.9 (fork
`c8f965c`) and at `bb8d6f6`. Most of the reader is unchanged: tokenizing
the text takes as long. The growth is in three passes over every entity that
the reader added after reading the sections:

- **`resolve_references`, step 1c-bis** (upstream #466, "give an APPID entry
  a fresh handle when another record owns its handle"). To find the few
  application ids that share a handle with another record, it put the handle
  of every entity, object and table entry into a set hashed with SipHash:
  100,000 insertions for a few application ids.
- **`add_referenced_missing_layers`** (upstream #763, the layers entities name
  that the LAYER table lacks). For each entity it built an upper-case copy of
  the layer's name to look it up in the table.
- **`renumber_proxy_classes`** (the proxies' class numbers turned into the
  document's). It took every entity for change (`Arc::make_mut`), only to
  find the proxies among them.

## The correction

Fork commit `b4c00cb` (immutable tag `arqstudiocad/on-e80876a-dxf-read-passes`,
stacked on `bb8d6f6`):

- Step 1c-bis first gathers the application ids' handles. Of the other
  records it keeps only the handles that match one of them, in a foldhash set
  under its own seed, as the document's other maps. An application id takes
  a fresh handle in the same cases as before.
- Each layer name as written is looked up in the table once.
- Entities are taken for change only when a proxy among them has a class
  number to turn.

## Checks

- **Same document.** 21 DXFs (Autodesk's 18 samples written to DXF, the
  generated 100,000 lines and 100,000 arcs and circles, and the minimal
  100,000-line DXF) and Autodesk's 18 DWGs were read and written to DXF by
  `bb8d6f6` and by `b4c00cb`: all 39 byte for byte the same.
- **A test for step 1c-bis**, which had none:
  `tests/dxf_appid_shared_handle.rs`. A DXF whose application ids share a
  handle with a line, with each other, and one with none. The line keeps its
  handle; the id on the line's handle and the second of two take fresh ones;
  the first and the lone id keep theirs. It fails when the entities are left
  out of the step.
- **The fork's full default suite:** 3,990 tests passed, none failed, 98
  ignored (3,989 before, and the new one).

## Measured

On the reference machine, with the desktop idle.

**The engine's read alone, built in the fork** (`dxf_read_bench`, bytes in
memory): medians of eleven reads, the median of five alternated rounds (ms):

| DXF | 0.6.8 (`c8f965c`) | `bb8d6f6` | Corrected | Corrected / `bb8d6f6` |
|---|---|---|---|---|
| 100,000 lines, as the engine writes them | 300.4 | 321.7 | 304.3 | 0.95 |
| 100,000 lines, only an ENTITIES section | 199.5 | 218.6 | 210.7 | 0.96 |

**In the application's build** (`codec_dxf`, Rust, `main` `b8af12e`
against the branch), medians of seven, three rounds:

| DXF | Engine read | `Document::open` |
|---|---|---|
| 100,000 lines, as the engine writes them | 310.7 → 308.6 ms (0.99) | 336.0 → 343.0 ms (rounds overlap) |
| 100,000 lines, only an ENTITIES section | 224.8 → 213.6 ms (0.95) | 248.8 → 236.2 ms (0.95) |

**In the application, from Python** (the floor report below): opening 0.98
for the minimal DXF, 0.99 for the complete one and for colorwh, 0.99 over all
21 DXFs; saving unchanged.

The fork's build gains on both files; the application's, with its own
optimization settings, clearly only on the minimal one, and the complete
DXF there was already faster than the fork's build reads it. That difference
between the builds is not looked into here. The rest of the slowdown is
spread over the reader, as before the correction. Two passes over every
entity stay, step 1c-bis's own and the layers' check, and both are needed.

The application's open and save on the reference machine are in
[the floor report](reference-machine/2026-12-10/dxf-read-passes.txt).
