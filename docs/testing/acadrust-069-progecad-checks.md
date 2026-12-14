# AcadRust 0.6.9: the ProgeCAD checks, step by step

For the agent on the Windows laptop (ProgeCAD 2026). The checks the
[AcadRust 0.6.9 upgrade](acadrust-069-upgrade.md) left for Windows, plus two
from phase 02's step 4, in one order. Work through them in that order, one at
a time, and record each one before starting the next.

Status, 2026-12-07: item 4 of the upgrade's list is done (tables written to
DXF; its AUDIT finding corrected in [xrecord-reactors.md](xrecord-reactors.md)),
as are the sky backgrounds found along the way
([sky-background-dxf.md](sky-background-dxf.md)). Everything below is still
open. The pin is fork `b2038ec` (tag `arqstudiocad/on-e80876a-sky-background-dxf`).

Status, 2026-12-14: every step is done, run against the pin of that day,
fork `f85baa0` (tag `arqstudiocad/on-e80876a-assoc-network-dxf`), not
`b2038ec`. The results are in the table at the end.

## Before starting

1. Rescan the repository ([AI agent workflow](../AI_AGENT_WORKFLOW.md)):
   open PRs and drafts, new branches, `git log origin/main`. If a step below
   is already recorded as done, skip it.
2. One working copy for the whole guide:
   `tools/new_worktree.ps1 acadrust-069-progecad-checks-win`, then
   `uv run python tools/fetch_codec_samples.py` there. Push an empty
   reservation commit and open a draft PR so the other machine knows.
3. For the fork tests, a clone of the fork checked out at the pinned tag
   (`git checkout arqstudiocad/on-e80876a-sky-background-dxf`), in a folder
   of its own.
4. Rules for the whole guide:
   - The maintainer's drawings and ProgeCAD's own exports stay local: never
     committed, copied into the repository or uploaded. Paths in the
     records are written as `<drawings>/...`.
   - Every output goes to a new, empty folder outside the repository; never
     overwrite a file.
   - Scripts and probes written for a check go in a temporary folder outside
     the repository and are never committed.
   - Run the app with a temporary settings location, never the maintainer's
     real settings.
   - Undo any system setting changed for a check at the end, and say so.
   - A result is recorded as measured, with its numbers; something not run
     is recorded as not run, never as passed.

## The checks, in order

### 1. The fork's native table tests

What it shows: 0.6.9 still reads and writes ProgeCAD's own tables as
before. Points 1, 2 and 4 of the upgrade's list depend on it.

In the fork clone (PowerShell):

```powershell
$env:ARQ_NATIVE_TABLE_ROOT = '<drawings>/Tables-ProgeCAD-20261026/source'
cargo test --lib legacy_table_
cargo test --test table_2007_native -- --include-ignored
cargo test --test table_instance_format -- --include-ignored
cargo test --test table_dxf_format -- --include-ignored
cargo test --test map_resource_manager -- --include-ignored
```

Then, to get the files ProgeCAD reopens in steps 2 and 3, set each output
to a path that does not exist yet and run the same tests again:
`ARQ_2007_TABLE_OUTPUT` (a DWG 2007), `ARQ_TABLE_FORMAT_OUTPUT` (a DWG from
DXF) and `ARQ_TABLE_DXF_OUTPUT` (a DXF).

Record: tests passed, failed and ignored for each command. A test that did
not run because a file was missing is "not run".

### 2. Legacy cell edge visibility (upgrade item 1)

Upstream now reads a legacy cell edge's visibility 1 as **invisible**. Our
earlier validation in ProgeCAD read 1 as visible. One of the two is wrong,
and ProgeCAD decides.

1. Open the original table DWG in ProgeCAD, load
   `tools/progecad_table_corpus.lsp` (APPLOAD) and run
   `(arq:audit "<fresh folder>/control.tsv")`. Load the file again after
   opening each new drawing: Lisp functions are document-local.
2. Open each output of step 1 the same way and capture its TSV.
3. Compare each one with the control:

   ```powershell
   uv run python tools/compare_progecad_tables.py control.tsv candidate.tsv `
     --baseline-drawing <control's drawing name> `
     --candidate-drawing <candidate's drawing name, read-only suffix included> `
     --output <fresh folder>/comparison.json
   ```

4. Look at the borders in ProgeCAD as well: an edge visible in the original
   must be visible in the output.

Record: differences per output, and whether any border's visibility
changed. If visibility flips, write a red test in the fork before any
correction.

### 3. DXF cells without the value-present bit (upgrade item 2)

0.6.9 no longer adds bit 0x40000 to a cell's group 91 in DXF (upstream pins
`flag | overrides`).

1. Reopen step 1's `ARQ_TABLE_DXF_OUTPUT` in ProgeCAD, capture it as in
   step 2, and compare it with the native `control-ac1032.tsv`.
2. The earlier report ([table cell fidelity](progecad-table-cell-fidelity.md))
   found 52 differences in native DXF (CELL_VALUE group 93, 6 → 0), the
   same in ProgeCAD's own DXF, and five border records only in ours.

Record: the number of differences against those 52 and 5. More
differences, or values that change (not only flags), are a regression.

### 4. `example_2000.dwg`: the default dimension style's text style (upgrade item 3)

0.6.9 resolves this with upstream's `rewire_stale_text_style_references`
instead of ours ([report](progecad-r2000-dimtxsty.md): two AUDIT errors with
the earlier pin, none after our fix).

1. Open `target/corpus/libredwg/example_2000.dwg` in ArqStudioCAD and save
   it as DWG 2000 to a new folder.
2. Open that file in ProgeCAD and run `AUDIT` with "Fix errors" set to No.
   Also audit the original for comparison.

Record: AUDIT errors in the original and in ours. Ours must not have more.

### 5. The R2004 lofted surface (upgrade item 5)

0.6.9 decides an inline surface's extra modeler body by upstream's
extra-body flag rule.

1. Open `target/corpus/libredwg/2004/Surface.dwg` in ArqStudioCAD (five
   SURFACE entities) and save it as DWG 2004, DWG 2018 and DXF to a new
   folder.
2. Open the original and each output in ProgeCAD: `AUDIT` (no fixing), the
   number of surfaces, and a look at them in a 3D view.

Record: AUDIT errors, surface count, and whether they look the same as the
original. This touches the work reserved in draft PR #183
(`fix/surface-dxf-preservation`): record only, do not change that branch.

### 6. MASSPROP's `.mpr` file (ADR 0024, step 3)

Our `.mpr` is written with the drawing's LUPREC decimals, as AutoCAD writes
it; the screen keeps ten significant digits (maintainer, 2026-12-04).

1. In a new drawing in ArqStudioCAD: a BOX and a CYLINDER away from the
   origin. Run MASSPROP, answer Yes to writing the file, save it to a new
   folder. Save the drawing as DWG.
2. Open the drawing in ProgeCAD, run MASSPROP on the same solids and write
   its file.
3. Compare both files line by line: labels, order, decimals, units, and the
   values to the last decimal shown.
4. Repeat with LUPREC set to 2 and to 8 in the drawing.

Record: the differences found. A different label or line order goes to the
maintainer to decide; a different value is a bug.

### 7. Circles' thickness edges in the 3D views (ADR 0030, D1)

Ours draws a thick circle again along its normal, joined by as many edges
as ISOLINES (four at least).

1. In ArqStudioCAD: a line, an arc, a circle, a point and a text, each with
   thickness 10. Save it as DWG.
2. Open it in ProgeCAD, view it from SE isometric, and compare with ours:
   how many edges join a circle's two rings (and whether ISOLINES changes
   that), an arc's and a line's end edges, the point and the text.

Record: what ProgeCAD draws for each, with a screenshot kept locally
(never committed). Differences go to the maintainer to decide.

## Recording the results

- One new evidence file per check that finds something:
  `docs/testing/<topic>.md`, written like
  [xrecord-reactors.md](xrecord-reactors.md). Results of checks that find
  nothing go in the list below.
- In [acadrust-069-upgrade.md](acadrust-069-upgrade.md), under each item of
  "To check on Windows (ProgeCAD)", a "Checked <date>:" line with the result
  and a link, as item 4 already has.
- A codec defect: a red test first in the fork, then the correction on a new
  tag, then the pin, the ADR 0017 log row and `THIRD_PARTY.md`, as in
  #323 and #324. One PR per correction, based on `main`, never on another
  PR's branch.
- Tick each step here as it is done:

| Step | Date | Result |
|---|---|---|
| 1. Native table tests | 2026-12-14 | The five commands pass: 3, 2, 6, 12 and 4 tests, 0 failed, 0 ignored; again with the three outputs set, the same |
| 2. Edge visibility | 2026-12-14 | ProgeCAD reopens our DWG 2007 and our DWG from DXF with 0 of 249 properties unlike the original DWG's, the cells' edge groups among them: no border's visibility changed. The borders were not looked at on screen |
| 3. DXF value-present bit | 2026-12-14 | Our DXF: 52 differences from the original DWG, all CELL_VALUE group 93, 6 → 0, the same 52 as ProgeCAD's own DXF; 0 against ProgeCAD's own DXF (the earlier five border records are gone). No regression |
| 4. `example_2000.dwg` AUDIT | 2026-12-14 | AUDIT 0 errors on the original (447 objects) and 0 on ours saved as DWG 2000 (450) |
| 5. R2004 lofted surface | 2026-12-14 | Original, our DWG 2004 and our DXF: 18 entities, 5 surfaces, the same captured properties; AUDIT 0, 0 and 5 (the DXF's five are ProgeCAD's own, [report](surface-dxf-preservation.md#the-dxf-round-trip-2026-12-13)). In the SE isometric view our DWG is the original pixel for pixel; our DXF shows fewer isolines on three surfaces, exactly as ProgeCAD's own DXF of the original does. DWG 2018: the application saves in a drawing's own version; the codec refuses AC1032, the associative curves holding R2004's scalars (by design, [report](surface-dxf-preservation.md#the-correction)) |
| 6. MASSPROP `.mpr` | 2026-12-14 | Our values exact at LUPREC 2, 4 and 8, ProgeCAD's approximate; labels, layout, lines and encoding differ, for the maintainer ([report](massprop-mpr-progecad.md)) |
| 7. Thickness edges | 2026-12-14 | Lines, polylines and texts drawn alike; ProgeCAD raises an edge at every facet of an arc or a circle whatever ISOLINES says, ours ISOLINES edges for a circle and end edges for an arc, for the maintainer; the point not run, nothing makes one ([report](thickness-edges-progecad.md)) |
