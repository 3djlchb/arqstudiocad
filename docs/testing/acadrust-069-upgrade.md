# AcadRust 0.6.9 upstream upgrade

Date: 2026-12-06. Status: fork merge validated on Linux and published as
the immutable tag `arqstudiocad/on-e80876a` (`05e0aea`), pinned by the
application and the fuzzers; ProgeCAD checks pending on the Windows laptop.

## Baseline and scope

- **Previous production codec:** our fork at `c8f965c` (tag
  `arqstudiocad/on-ea66abe-dxf-block-light`): upstream `ea66abee` (0.6.8)
  plus 39 commits of ours.
- **Upstream merged:** `e80876ad` (0.6.9, "Merged TIN surfaces"), 1,836
  commits after `ea66abee`; 659 files changed, 43 % of the added lines
  tests. The fork's `main` mirrors it.
- **Rule (maintainer, 2026-12-06):** take upstream's new features; where
  they overlap ours, keep upstream's; adapt what only our fork has onto
  upstream.
- **Dependencies:** two new required crates, `whichever` (enum dispatch)
  and `memchr`; the new rendering, GPU, import and GLB-export features are
  optional and not enabled. `cargo deny` passes (licenses, advisories,
  bans, sources).

## Merge resolution

The three-way merge had 18 conflicted files (about 800 lines).

### Overlaps: upstream's kept

| Area | Ours | Upstream's, kept |
|---|---|---|
| R2010+ cell border edge indexes | `from_grid_mask` / `grid_mask` | `from_grid_line_type` / `grid_line_type` (the same swap of bits 2 and 0x20) |
| Legacy cell override word | visibility bit computed in the writer | `legacy_override_flags()` |
| SAT 400 lump/shell pattern pointer | position 0 table | the same rule, upstream's text |
| DWG bit reader inline check | `require_bits_cold` | `require_bits_slow`, the same split |
| AC18 decompression copies | `extend_from_within` special case | chunked `extend_from_within` |
| DXF CLASSES and proxy class indexes | table cleared, positional push | file order returned for proxies, `add_or_update` |
| Default dimension style's text style | resolved by `dimtxsty` name, else current | `rewire_stale_text_style_references`, by the style's name |
| DATATABLE object-id cells | two cell types | five, with `dxf_handle_code` |
| Inline surface extra modeler body | `ExtraModeler::SabOnly` | the extra-body flag rule, `allow_extra: bool` |
| Legacy cell edge visibility | 1 = visible (verified in ProgeCAD) | **1 = invisible** (upstream #451, DWG and DXF) |
| DXF cell word 91 | value-present bit 0x40000 added | **not added** (upstream test pins `flag | overrides`) |
| Table round-trip content in DXF | our `TABLECONTENT` companion | upstream's own (`table_entity_roundtrip`) |

### Ours adapted onto upstream

- **AppInfo section** read into the document and written from it (ADR
  0045): upstream writes a fixed AppInfo but does not read it.
- **Undecodable class objects kept verbatim**, with their diagnostics,
  beside upstream's new leader diagnostics; `RecordFailure.raw_type_code`.
- **Legacy table edges:** a virtual edge carries no payload, and a border
  with its own modern overrides keeps them (legacy bits only fill an empty
  one), in the legacy conversion and the DXF writer; visibility marked as
  an override and the edge as applied when read from DWG.
- **AC18 copy guard:** no slice past the source's end on a damaged file.
- **Modern table formats projected into the legacy cells** in DXF:
  upstream's content keeps the original table first, then our projection
  runs; its round-trip record answers to its dictionary.
- **Same-version R14/R2000 rewrite keeps the SUN it holds**, as our
  same-version rule keeps class-bearing styles (upstream's new SUN removal
  before R2007 dropped LibreDWG's `example_2000.dwg` SUN).

Our tests that pinned replaced designs were adapted (Map class table,
legacy MLEADERSTYLE names now read from dictionary keys, table companion
record shape, edge visibility values); the value-present-bit test was
retired with the bit.

## Application changes

- `inventory.rs`: what goes with an object the version cannot hold (an
  R14 file's own TABLESTYLE with its cell style map and round-trip
  records, which 0.6.9 drops as a whole graph) is the same loss, not more
  of the user's data.
- `verify.rs`: a spline of fit points alone keeps its curve through DXF,
  where 0.6.9 also writes its control points and knots (its box grows).
- Tests: a corrupt DWG 2007 now opens marked as recovered instead of
  refused; table style companion tests adapted to 0.6.9's cell styles
  being the source of a style's DXF rows; boxed objects in one test.

## Validation

| Check | Result |
|---|---|
| Codec `cargo test` (default features) | 3,973 passed, 0 failed, 94 ignored |
| Codec native corpus (LibreDWG) | MLEADERSTYLE and R2000 TABLESTYLE groups passed |
| Application Rust suite | passed |
| Corpus, codec samples (`--ignored codec`) | 11 passed |
| Python suite with the corpus | 1,383 passed |
| Autodesk's 18 samples, twelve edits each, saved as DWG and DXF and read back | 18 passed |
| Autodesk's 18 samples, round trip | 17 passed; the condominium reports its five known boxes (NURBS solids, milestone 02.15), as with `c8f965c` |
| fmt, Clippy, Ruff, mypy, stubtest, cargo-deny | passed |

## Performance (development machine, release, best of three)

Read and write of 33 DWGs (Autodesk's samples and the LibreDWG corpus):

| | `c8f965c` | merge | ratio |
|---|---|---|---|
| Read, total | 143.6 ms | 121.9 ms | 0.85 |
| Write, total | 189.5 ms | 175.1 ms | 0.92 |

Every file reads and writes with both. One write is slower: `colorwh.dwg`,
22.7 → 27.3 ms (1.20). The codec touches opening and saving, so the
reference machine measures it too (AGENTS.md).

## To check on Windows (ProgeCAD)

Step by step, with the commands and what to record:
[acadrust-069-progecad-checks.md](acadrust-069-progecad-checks.md).

1. Legacy table cell edge visibility: upstream reads 1 as invisible; our
   earlier validation read 1 as visible.
   Checked 2026-12-14: ProgeCAD reopens our DWG 2007 and our DWG from DXF
   with every table property equal to the original's, the edges included
   ([steps](acadrust-069-progecad-checks.md)).
2. DXF table cells without the 0x40000 value-present bit in group 91.
   Checked 2026-12-14: our DXF differs from the original only where
   ProgeCAD's own DXF does (52 CELL_VALUE flags), and not at all from
   ProgeCAD's own DXF.
3. The default dimension style's text style on `example_2000.dwg` (AUDIT).
   Checked 2026-12-14: AUDIT 0 on the original and 0 on ours.
4. Tables written to DXF through upstream's round-trip content.
   Checked 2026-12-06: ProgeCAD reopens them with the same entities, but
   its AUDIT found the round-trip record invalid without its dictionary as
   reactor, corrected in fork `3a9f0df` ([report](xrecord-reactors.md)).
5. The R2004 lofted surface's extra modeler body.
   Checked 2026-12-14: our DWG 2004 opens in ProgeCAD as the original, AUDIT
   0, drawn the same pixel for pixel; our DXF as ProgeCAD's own DXF
   ([steps](acadrust-069-progecad-checks.md),
   [report](surface-dxf-preservation.md)).
