# ArqStudioCAD — DWG/DXF interoperability

Module M02, phase 03. The decision is
[ADR 0017](architecture/adr/0017-dwg-dxf-engine-strategy.md): AcadRust
(crates.io, `=0.6.8`, patched from our fork) as the base, behind `arq-document`; opencadcodec's
improvements brought in one by one; LibreDWG out of the product. The
evidence is the [library comparison](references/dwg-library-comparison.md)
(220 drawings, 6,600 operations); the tool is `tools/dwg-bench`.

The current fork merges upstream `ea66abee` with our preservation patches at
`a1a9a56`; [upgrade validation](testing/acadrust-068-upgrade.md) records the
paired corpus and native ProgeCAD checks, including the unchanged table-format
limitations.

## Protections (ADR 0017 D5)

| Protection | State |
|---|---|
| Damaged and partial files reported, not opened as valid empty drawings | ✅ see [Damaged files](#damaged-files) |
| Safe save: temporary file, read back, validate, then replace | ✅ see [Safe save](#safe-save) |
| No silent loss on version conversion; warn and allow cancelling | ✅ see [No silent loss](#no-silent-loss) |
| Unknown data preserved where possible | ✅ same-version DWG saves keep custom objects byte for byte (measured: 279 AutoCAD Architecture objects, 26 TCH walls, 300 AEC objects) |
| Written files validated by reading back and in independent applications | ◐ round-trip corpus; independent applications pending (03.5) |

## Capability matrix

What ArqStudioCAD can do with each kind of DWG/DXF content, on AcadRust
0.6.4, measured on the comparison corpus (re-measured on the 0.6.5 upgrade, ADR 0017's log). Levels: **read** (the engine reads
it), **keep** (it survives our save and reopening), **show** (drawn in the
viewport), **edit** (the platform changes it), **recompute** (regenerated
when its parameters change).

| Content | Read | Keep (DWG / DXF) | Show | Edit | Recompute | Notes |
|---|---|---|---|---|---|---|
| Lines, circles, arcs | ✅ | 100 % / 100 % | ✅ | ✅ geometry, layer, color | — | |
| Lightweight polylines | ✅ | 100 % / 100 % | ✅ | ✅ drawn (PLINE: segments and tangent arcs; RECTANG, with elevation, thickness and constant width), as a whole and by vertex | — | Width drawn as a filled band in plan and thickness as walls in the 3D views ([ADR 0038](architecture/adr/0038-filled-shapes.md)); in a 3D view the width is seen by the centerline |
| Blocks (INSERT) | ✅ | 100 % / 100 % | ✅ expanded | ◐ created (BLOCK), placed (INSERT), transformed as a whole with their attributes, definitions edited in the block editor (BEDIT; not dynamic ones); EXPLODE keeps attribute values as texts (ADR 0023) | — | MINSERT arrays transformed whole, their spacing following (since 2026-11-23); EXPLODE breaks one into every copy, where AutoCAD refuses |
| Dimensions | ✅ | 100 % / 100 % | ✅ as AutoCAD drew them (their block) | ○ | ○ | phase 04 |
| Hatches | ✅ | 100 % / 100 % | ◐ in plan: patterns, solid fills, gradients and background colors; in space, their boundaries | ◐ made (HATCH), and their fill, boundary, origin, islands, colors, layer and transparency changed (HATCHEDIT); exploded (EXPLODE); associative, following their boundary | ○ | [ADR 0070](architecture/adr/0070-hatches.md), phase 04 |
| Texts, MTEXT, attributes | ✅ | 100 % / 100 % | ◐ letters in a built-in stroke font; MTEXT as plain lines, wrapped to its width | ◐ TEXT and MTEXT created and transformed as a whole; content, height, rotation (ADR 0022) | — | the drawing's fonts (SHX, TrueType) and formatted MTEXT in phase 04; attributes with their block |
| Leaders, multileaders | ✅ | 100 % / 100 % | ◐ broken into lines | ○ | ○ | |
| Tables | ✅ | 100 % / 100 % | ✅ as AutoCAD drew them (their block, [ADR 0069](architecture/adr/0069-tables.md) D1); one stored with none, drawn by our own generator | ◐ moved, copied, turned, scaled, mirrored, erased and exploded as a whole | ◐ made by `-TABLE`, with the block we draw, saved in DWG and DXF 2000 to 2018 and read back the same; still to be opened in ProgeCAD | the text of their cells is written in the drawing, and their format is edited in the next deliveries of 04.18. No sample holds a turned table: one is to be compared in AutoCAD or ProgeCAD |
| Images, underlays, wipeouts | ✅ | 100 % / 100 % | ◐ frame or box | ○ | — | |
| 3D solids, regions, surfaces (ACIS) | ✅ geometry kept (761 kB measured); R2004 lofted surfaces fixed in our fork | 100 % / 100 % (DXF keeps the body as SAT, without the DWG wireframe cache: boxed from its vertices) | ◐ wireframe in plan: edges and ISOLINES (ADR 0024 step 2); bounding box if not translated | ○ | ○ | 3D model in 02.8 |
| Meshes, 3D faces | ✅ | 100 % / 100 % | ◐ edges in plan | ○ | — | |
| Ellipses | ✅ | ✅ (not measured separately) | ✅ exact, snapped to center, ends, quadrants and nearest point ([ADR 0040](architecture/adr/0040-ellipse.md)) | ✅ in plan: drawn (ELLIPSE), transformed whole, TRIM, EXTEND, BREAK, STRETCH, JOIN of one ellipse's arcs, grips and Properties; OFFSET makes a spline ([ADR 0041](architecture/adr/0041-ellipse-curve.md), [ADR 0043](architecture/adr/0043-spline-curve.md) D4) | — | a tilted ellipse kept by the codec, shown, not edited; compared in ProgeCAD (EL1–EL12) |
| Splines | ✅ | ✅ (not measured separately) | ✅ by the codec's own chords; one of fit points alone as the curve through them ([ADR 0042](architecture/adr/0042-spline.md)) | ◐ in plan: drawn (SPLINE, Fit and CV), transformed whole, TRIM, EXTEND, BREAK, STRETCH, JOIN (of splines, lines, arcs, elliptical arcs and polylines onto a spline), OFFSET, grips and Properties ([ADR 0043](architecture/adr/0043-spline-curve.md)), EXTEND as ProgeCAD's; OFFSET of one with a corner refused | — | an edited spline is written by its vertices, its fit points dropped (to confirm in ProgeCAD, SC3, SC8–SC13) |
| 2D solids | ✅ | ✅ (not measured separately) | ◐ broken into lines and arcs | ○ | — | filled triangles planned ([ADR 0038](architecture/adr/0038-filled-shapes.md)) |
| Dynamic blocks | ✅ definitions, parameters, actions, grips | 100 % / 100 % | ✅ current state (the evaluated block) | ○ | ○ visibility, stretch… | ADR 0016 D7, our parametric engine (ADR 0017 D6), milestone 04.1 |
| Geometric and dimensional constraints | ✅ every version, R14–2010's old layout included (since AcadRust 0.6.7) | ✅ preserved, DWG and DXF, no loss (LibreDWG's `Constraints.dwg`, R14–2018) | — | ○ | ○ | 03.2; the old layout decoded by the original's #135, from opencadcodec |
| Associative network (ASSOC*) | ✅ | 100 % / 100 % | — | ○ | ○ | |
| XDATA, XRECORD | ✅ | 100 % (measured on 14,169 entities) | — | ○ | — | where application data goes in DWG |
| Custom / proxy / AEC objects (BIM) | ✅ preserved | 100 % in the same DWG version; refused on conversion to 2018 | ○ proxy graphics | — | — | lost as DXF: asked first ([No silent loss](#no-silent-loss)) |
| External references (Xrefs) | ◐ synthetic DXF path, flags and INSERT | ◐ synthetic metadata round-trips through DWG and DXF | ? | ○ | — | [Controlled corpus](#xref-metadata-corpus); resolution and independent drawings pending (03.5) |
| BIM drawings (AutoCAD Architecture, Civil 3D, Revit/ArchiCAD exports) | ◐ | ◐ | ◐ | ○ | — | few samples; the maintainer will produce more |
| DWG R11/R12 | ✅ (R11 16-bit linetype indices fixed in our fork; ACEB10 reads in full) | — | ✅ | ✅ | — | saved as DWG 2018 |
| Damaged files | ✅ refused, or recovered and marked | — | — | — | — | [Damaged files](#damaged-files) |

## Damaged files

Milestone 03.3, step 1 (ADR 0017 D5.1). A file is read strictly first; a
damaged file is then read in AcadRust's recovery (failsafe) mode:

- **Nothing usable:** opening fails with `DamagedFileError`, listing what
  the reader found wrong.
- **Something usable:** the drawing opens **marked as recovered**: the
  command line and a dialog say it is damaged and part of it may be
  missing, with the reader's problems. Saving over the damaged file is
  refused until the user chooses *Replace* (or *Save as*, the default);
  saving elsewhere does not lift that guard.

Measured on DWG R13–2018 and DXF, cut, zeroed or with bytes changed (the
regression drawings are made by the tests, `reading_tests.rs`):

| Damage | Before 03.3 | Now |
|---|---|---|
| R13–2000 DWG cut short or zeroed | opened as an **empty drawing**, no error (the engine's statistics showed it) | refused as damaged |
| 2007 DWG with bytes changed | the engine **panicked** (the application crashed) | the panic is caught: refused or recovered |
| DWG/DXF the strict read refuses | an error | recovered and marked when something is usable |

Known limits: a few changed bytes the engine reads without noticing (in
2013 and 2018 DWG measured so far without losing entities) are not
detected: checking the file's CRCs would be the next guard. A DXF value
that is not a number (a coordinate written as text) is read without an
error; that is a reader fidelity issue (03.2).

## Safe save

Milestone 03.3, step 2 (ADR 0017 D5.2). Every save writes the whole file
next to the target under a temporary name, **reads it back** and compares
it with the drawing (`Document::validate_roundtrip`, the same rule the
round-trip corpus applies): every entity by id (kind, layer, color,
geometry within tolerance), every layer and the current layer. The read
must be clean, not a recovery. Only then is the file renamed over the
target.

Allowed as no loss: geometry within the contract's tolerance; a linetype
name in other capitals (an R12 `CONTINUOUS` is `Continuous` in DWG); RGB as
an ACI index before 2004 and every layer plotted before 2000, which those
versions cannot hold.

If the check fails, the target is untouched and the save fails with
`SaveNotVerifiedError`, naming the differences; what was written is kept
beside it as `<name>.unverified.<ext>`, so the work never stays only in
memory. Cost, measured on 200,000 lines: save and check 0.85 s as DWG,
1.6 s as DXF (on the worker thread; drawing goes on).

## No silent loss

Milestone 03.3, step 3 (ADR 0017 D5.3). The safe save's read-back also
compares an **inventory** of the drawing and of the file: every entity and
object type (unknown, proxy and AEC objects included), the XDATA on
entities and the table records. If the file holds less of anything, the
save stops **before replacing anything** with `LossyConversionError`,
listing what would be lost; the user chooses *Save anyway* or *Cancel*
(Cancel by default). An accepted loss is not asked again for that
document while it stays open; a new one is.

Not counted as losses: more of something (a writer adding its own
dictionaries); a 2D POLYLINE written as an LWPOLYLINE (as AutoCAD does with
PLINETYPE 2); and what an empty drawing loses the same way: the engine's
own default objects (a multileader style and a table style, with their
dictionaries) that DWG 2000 cannot hold.

Measured (2026-10-13) on the engine's samples and the maintainer's
drawings; what saving loses today, now always asked:

| Drawing | Saved as | Lost |
|---|---|---|
| AutoCAD Architecture house (2013) | DXF | AEC display objects (`AECS_DISP_*`), dynamic-block markers |
| Dynamic-block samples (2018) | DXF | `ACDB_DYNAMICBLOCKPURGEPREVENTER_VERSION` |
| `point_object_id.dxf` | DWG | `DATAOBJECT` |
| Every other drawing, both formats; every DWG in its own version | — | nothing |

## Version support

| | Read | Write |
|---|---|---|
| DWG | R11/R12, R13–2018 (AC1032) | R13–2018; R12 drawings are saved as 2018 |
| DXF | R12–2018, ASCII and binary | R12–2018 (R12 written as R13) |

## How to re-measure

### Integrated product matrix (03.4)

`tools/compatibility_matrix.py` measures the current public Python/core API,
including our pinned engine patch and the product's safe-save protections.
It complements the historical library comparison below; the comparison
spike does not establish the current application's compatibility.

```sh
uv run python tools/compatibility_matrix.py target/corpus/acadrust target/corpus/libredwg --output target/compatibility-matrix.md
uv run python tools/compatibility_matrix.py target/corpus/acadrust target/corpus/libredwg --format json --output target/compatibility-matrix.json
```

Pass additional files or directories to include local drawings. Inputs are
searched recursively and deduplicated; a missing input or empty corpus is
an error. Original drawings are never saved over. Each drawing is inspected
in a separate process (120 seconds by default, configurable with `--timeout`),
and DWG/DXF copies are written only in a temporary directory. A crash or
timeout is recorded rather than dropping the row.

The Markdown matrix groups whole-drawing results by **source format,
source version and model-space entity kind**. A drawing with several kinds
appears in several rows: the rows must not be added together. A successful
save verifies the whole drawing through the core, not each kind independently.
Per-file rows include the actual written version, including legacy-version
upgrades. JSON also records source SHA-256, entity counts, dynamic-definition
counts, undecoded-object names, recovery diagnostics and refused loss details.
Both formats identify the environment, tool hash and checked-out Cargo.lock
hash; these are provenance aids, not a compiled-binary fingerprint.

Statuses:

- Read `ok`: opened without recovery; `recovered`: usable recovery with
  diagnostics, never counted as a clean read or exported by this tool.
- Save `verified`: the core accepted the save and its read-back validation,
  and the output reopened without recovery.
- Save `blocked_loss`: the core refused possible losses; the tool **never
  accepts losses**. A refusal is evidence to investigate, not proof that
  each reported loss is semantically significant.
- `error`, `timeout` or `crash`: failed measurement; `not_run`: no save was
  attempted. A timeout/crash may occur during reading or saving; it does
  not identify the failing stage.

Exit 0 requires a nonempty corpus, every read clean and both formats verified;
exit 1 means at least one refusal, recovery or failed measurement; exit 2
means invalid input/options or a report I/O error. Reports are still written
on exit 1. Core version strings alone do not identify local source changes;
retain the checkout/revision and test results with reports when comparing runs.

This measures **read and safe-save behavior** only. It does not certify Xref
resolution, visual fidelity, BIM semantics, editing, recomputation or opening
outputs in independent applications. The existing capability matrix's claims
must not be promoted on these counts alone. Local reports may contain private
file paths and technical details: keep them under ignored `target/`, never
commit drawings or raw reports containing the maintainer's project data.

#### First product run (2026-10-22)

Measured on Windows with the current 0.1.0 development build: the 11 fetched
AcadRust samples, 14 fetched LibreDWG regressions and five maintainer-provided
exercise drawings. No input was modified. The machine-readable report is
generated locally, not committed. The checkout was based on `56e0fe5` and
included the pre-existing, uncommitted block-metadata API work; this is
working-tree evidence, not a release certification.

| Corpus | Clean reads | DWG verified | DWG blocked loss | DXF verified | DXF blocked loss |
|---|---|---|---|---|---|
| AcadRust + LibreDWG samples | 25/25 | 22/25 | 3/25 | 12/25 | 13/25 |
| Maintainer's exercises | 5/5 | 5/5 | 0/5 | 4/5 | 1/5 |
| Total | 30/30 | 27/30 | 3/30 | 16/30 | 14/30 |

No recovery, timeout, crash or other error occurred. Eight source versions
were represented: AC1009, AC1014, AC1015, AC1018, AC1021, AC1024, AC1027 and
AC1032; this does not cover every supported version or every conversion pair.

Three DWG saves were refused: the known DATAOBJECT in
`acadrust/datatable/point_object_id.dxf`, and MULTILEADERSTYLE counts in
LibreDWG's R14 and 2000 `Constraints.dwg`. The latter are explained by the
[focused investigation](#legacy-multileaderstyle-refusals); the guard remains enabled.
DXF refusals include dynamic-block markers, old constraint-group objects,
DATATABLE, procedural/associative surface objects and AEC content in one
exercise drawing. They are explicit refusals, not silently successful exports.

Xref coverage in this initial 30-file run remains unverified: this API does not inventory or resolve
external references, so the filenames and successful reads do not establish
that any of these inputs exercise Xrefs. AEC preservation evidence does not
close semantic BIM or external-application validation (03.5).

#### Legacy MULTILEADERSTYLE refusals

Follow-up investigation (2026-10-22), pinned AcadRust fork `5f473cc`:

- Both `r14/Constraints.dwg` and `2000/Constraints.dwg` decode two
  `MultiLeaderStyle` objects, handles 216 and 229 (decimal), owned by 215.
  Both have description `Standard`, but `property_changed` is respectively
  false and true. Their decoded names are empty. This does not establish
  that either is disposable or that either is used by visible geometry.
- The fork's `src/io/dwg/dwg_writer.rs::prepare_legacy_document` removes
  the `ACAD_MLEADERSTYLE` dictionary and its children for these old versions.
  Reading the raw output confirms `MULTILEADERSTYLE: 2 -> 0` in each case.
- `crates/arq-document/src/inventory.rs::default_losses` measures only
  one such loss in an empty drawing of the same version. `save_losses`
  rejects the two-object loss because it exceeds that allowance. The
  diagnostic reports full before/after counts, not the excess alone.
- The original refusal regression established the loss and unchanged
  destination. It is now replaced by
  `crates/arq-document/src/compatibility_tests.rs::existing_legacy_multileader_styles_survive_verified_saving`,
  requiring complete style retention and normal saving while retaining a
  negative missing-style inventory check. Run after fetching the corpus:

  ```sh
  cargo test -p arq-document existing_legacy_multileader_styles -- --ignored --nocapture
  ```

The historical core constraint check accepted MULTILEADERSTYLE loss solely
to inspect constraints. It now requires normal saving in
`crates/arq-core/tests/corpus.rs::codec_regression_constraints_read`.
The [2026-11-03 correction](testing/legacy-mleader-preservation.md) supplies
separate codec and native R14/R2000 evidence; no default allowance is raised.

#### Xref metadata corpus

`tests/fixtures/xrefs/` now supplies five original synthetic DXFs: four hosts
(relative attachment, overlay, missing target, nested attachment) and one
line-only child. See its README for the file graph and limits.

`crates/arq-document/src/compatibility_tests.rs::xref_fixture_metadata_roundtrips`
checks the source metadata and eight safe-save/reopen paths (four hosts times
DWG/DXF): reference path, attachment/overlay flags, INSERT name, position,
scale and rotation. The host keeps only its INSERT; the child geometry is
not merged. These tests run with ordinary `cargo test` and require no download.
The fixtures are AC1009 inputs; this is not coverage of all source versions.
These dedicated test assertions do not extend the production save validator:
`verify.rs::validate_roundtrip` compares entities and layers, while the
inventory counts block definitions rather than comparing Xref paths or flags.

```sh
cargo test -p arq-document xref_fixture_metadata_roundtrips
uv run python tools/compatibility_matrix.py tests/fixtures/xrefs --output target/xref-compatibility-matrix.md
```

Measured on 2026-10-22 with the rebuilt working tree based on `f55b382`
(including pre-existing block-preview changes): five clean reads, five DWG
saves verified as AC1032 and five DXF saves verified as AC1012, without
recovery or accepted losses. Source SHA-256 values stayed unchanged. Local
reports are `target/xref-compatibility-matrix.md` and `.json`. These five
synthetic inputs are reported separately from the initial 30-file corpus.

This closes the lack of a controlled metadata corpus, not Xref support as a
whole. The product still lacks a dedicated public reference inventory/resolver.
Loading external geometry, nested/overlay propagation, missing-file reporting,
cycles, cached geometry, authored DWG hosts and independent application checks
remain open. The generic matrix remains a read/safe-save report, unchanged.

The [ProgeCAD exercise](testing/progecad-xrefs.md) now has six independently
authored DWG 2013 sources. Both the initial 0.6.5 run and the 0.6.7 rerun after
PRs #61/#62 read all six cleanly and pass twelve core safe saves, without
accepted losses. Ten retained host outputs per run were reopened in ProgeCAD.
**Unloaded state is lost on DXF export in both runs**, despite a core-verified
save; DWG retains it. Paths, attachment/overlay behavior and INSERT parameters
match the stated checks in the other observed cases. Full numerical/reload
acceptance remains open. The separate local Rust corpus fails the five hosts
because their external INSERTs draw nothing; its rendering-policy decision is
still pending. See [hashes, observations, checks and limits](testing/progecad-xrefs-results.md).
The future inventory/resolver/display/reload design is
[ADR 0026](architecture/adr/0026-external-reference-loading.md)
(proposed, implementation in phase 04 or later).

### Native table corpus (2026-10-26)

[Exercise](testing/progecad-tables.md), [measured results](testing/progecad-tables-results.md)
and [hash/status manifest](testing/progecad-tables-results.json), at application
`3d4459c` with codec fork `59aaf4c`. Three independently authored inputs each
contain four 5-row / 3-column tables: native DWG 2007/2018 and DXF 2010.
Two read cleanly; the 2007 border-table record is reported as recovered, with
three tables instead of four. ProgeCAD independently reopens all four and
matches the native 2018 control's 249 measured properties.

Three strict product saves pass core validation. DWG 2018 -> DXF is refused
for MAPRESOURCEMANAGEROBJECT loss. Independent ProgeCAD reopening distinguishes
the three verified files: the DWG 2018 round trip matches all 249 measurements;
DXF -> DWG changes four margin values, twelve table-level text-height values
and cell records including right-border overrides; DXF -> DXF matches scalar
measurements/texts but differs in five border records, still under representation
review. The tools report these differences without accepting losses or
normalizing unproved equivalences. A verified core save is not full external
fidelity. These are the historical `59aaf4c` baseline measurements.

The [table-instance follow-up](testing/progecad-table-instance-formatting.md)
fixes the proven DXF -> DWG loss in fork `0d438b6`: owned TABLECONTENT supplies
missing instance formatting, and serialized right/inside grid indexes are
translated correctly. Independent ProgeCAD reopening now matches all 249
native DWG measurements, including the custom margins, text heights and red
0.50 mm right borders. The [DWG 2007 reader follow-up](testing/progecad-table-2007-reader.md)
in fork `179aaeb` also reads and rewrites all four native AC1021 tables strictly,
with 249/249 native measurements matching. The resource-manager refusal and
same-format DXF border investigation remain open. No full table-format
exemption was added to safe saving. This extends 03.4/03.5 evidence and does
not close either milestone.

The resource-manager refusal above was subsequently corrected by the
[Map proxy follow-up](testing/progecad-map-resource-preservation.md), retained
through the [0.6.8 upgrade](testing/acadrust-068-upgrade.md). The
[DWG-to-DXF formatting follow-up](testing/progecad-table-dxf-format.md), fork
`f1b0980`, corrects eight margin measurements, twelve row-type text heights and
eight merged-title values. Independent ProgeCAD reopening now matches all 189
non-cell-record properties, with sixty cell-record differences still reported.
The unchanged integrated 34-drawing matrix has 58 verified saves, eight blocked
losses and two known R2000 TABLESTYLE-owner errors. This does not close 03.4/03.5
or establish full cell-level fidelity.

### Historical library comparison

`tools/dwg-bench` (a workspace of its own) reads, writes and re-reads a
corpus with AcadRust, opencadcodec and, when built with it, LibreDWG; every
engine upgrade runs it and the round-trip corpus, and the results go into
ADR 0017's log.

### Per-cell table follow-up (2026-10-31)

The [derived cell-cache investigation](testing/progecad-table-cell-fidelity.md)
corrects demonstrated inherited-height and shared-border losses in fork
`5c09a39` after PR #101. All sixty cell heights and measured border
properties now match. Fifty-two raw CELL_VALUE flag differences also occur in
a fresh reopening of ProgeCAD's original DXF export, without a codec rewrite.
The correction's same-format DXF rewrite matches that native DXF control exactly;
DXF-to-DWG and native DWG 2007 rewriting retain 249/249 original DWG measurements.
The raw comparator is unchanged; explicit visible-edge presence differs in five
modern-export records, with measured values retained. The final paired corpus
has 940 jobs, with zero changed success states or summaries. Fork `5c09a39` is published;
Git-pinned acceptance passes 488 Rust and 795 Python tests, six external core
corpus groups and seven optional document tests. The repeated integrated matrix
retains 34 clean reads, 58 verified saves, eight blocked losses and the same two
R2000 TABLESTYLE-owner refusals, with zero changed rows. Product adoption awaits
PR review and merge; 03.4/03.5 remain open.

### Same-version R2000 table-style follow-up

The [R2000 preservation correction](testing/r2000-table-style-preservation.md),
fork `bd369d9`, retains TABLESTYLE and its dictionary when rewriting existing
class-bearing AC1015 drawings. The two known semantic save errors were caused
by treating these rewrites as down-version conversions. Product verification
and loss allowances are unchanged. Both native styles match 90 measured DXF
pairs and their observed identities in ProgeCAD; codec and product checks
separately prove complete companion ownership. The 940-job paired corpus has
no success-state regressions; changed summaries only retain the intended style
and dictionary. Genuine downgrades and unsupported multileader styles remain
separate limits. Published Git-pin product acceptance passes: 488 Rust and 808 Python tests,
six external core corpus groups and eight optional document tests. The same
34-drawing matrix now has 59 verified saves, nine declared-loss blocks and no
semantic save errors, changing only the two R2000 DWG rows. Product adoption
awaits PR review and merge; 03.4/03.5 remain open.

### Remaining blocked-save classification (2026-11-01)

The R2000 TABLESTYLE correction is merged in PR #108. A fresh current-main
`arq-document` diagnostic on base `fbf5b58` reproduces all 68 safe-save outcomes
on the same 34 unchanged sources: 59 verified saves, nine declared-loss blocks,
no other failure. This is document-layer evidence, not a rebuilt Python matrix.
All nine blocked destinations remain unchanged. The [detailed triage](testing/compatibility-loss-triage.md)
identifies four groups: dynamic-block purge preventers deliberately skipped in
four DXF exports; two decoded legacy MULTILEADERSTYLE pairs removed by the DWG
writer; two opaque DATATABLE objects omitted from DXF; and two opaque associative
edge records omitted from one Surface DXF, while five of that class survive.

None is proved to be intrinsically unrepresentable by the destination format.
At that baseline, the next investigation was MULTILEADERSTYLE same-version
preservation, requiring separate R2000/R14 evidence and native validation.
DATATABLE and Surface need exact decode-failure analysis; the purge preventer
needs fresh native DXF/audit controls before changing its deliberate skip rule.
The inventory and semantic guards remain separate and enabled; empty geometric
round-trip differences do not justify accepting missing object records.
Milestones 03.4/03.5 remain open.

### Same-version legacy multileader-style follow-up (2026-11-03)

The [scoped correction](testing/legacy-mleader-preservation.md) in fork
`c8f4b05` retains existing class-bearing MLEADERSTYLE dictionaries when the
DWG source and destination are both AC1014 or both AC1015. It does not extend
the genuine-downgrade or new-document policy. Both Constraints fixtures now
save normally, without MULTILEADERSTYLE loss consent. The constraint corpus
requires that normal save; the document test proves complete decoded style
identity and retains its negative missing-style inventory check.

Independent ProgeCAD 2026 observations match both original styles, all their
observed non-transport properties, exact handles and owners, dictionary keys
and current-style setting in each version. Native reopening of the previous
codec output instead creates one replacement default style. The existing R14
CTABLESTYLE warning also occurs in that baseline output; this change does not
fix the separate R14 table-style policy. [Native observations](testing/legacy-mleader-native.json).

The published Git-pin 34-drawing matrix improves from 59 verified / nine blocked to
61 verified / seven blocked, with no semantic save errors and only the two
intended DWG rows changed. The 940-job paired codec corpus has no status
regressions; the forced-AC1032 profile is unchanged. Published-build acceptance
on main base `226a2fb` passes 524 Rust and 812 Python tests, seven public
core groups, both native corpus groups and eight optional document tests.
Product adoption awaits PR review and merge. DATATABLE, Surface,
dynamic-block DXF controls and broader external/version coverage remain open;
03.4/03.5 are not closed by this correction.

### Hard-owned DATATABLE and legacy XRECORD follow-up (2026-11-06)

The [scoped correction](testing/datatable-dxf-preservation.md) in fork
`bab8ac0`, published under immutable tag
`arqstudiocad/on-ea66abe-datatable-dxf`, adds native type-6 hard-owned cells,
legacy DXF subclass spelling and version-correct XRECORD cloning metadata.
It preserves real R14 group-280 payload entries rather than treating them as
R2000 metadata. ProgeCAD 2026 reopens the corrected actual R14 DXF with all
2,724 observed table/child properties unchanged; R2000 DWG/DXF each match
2,889 properties. Complete owner/reference semantics are checked separately
in the codec; native owner-resolution limitations remain documented.

The rebuilt published-pin product matrix on base `3007dd8` checks the same
34 source hashes and improves to **63 verified saves / five declared-loss
blocks / zero semantic save errors**. Only the two DATATABLE DXF rows change
from the previous baseline after temporary diagnostic-path normalization.
All four strict DWG/DXF outputs match the independently observed artifacts
byte for byte. The codec suite passes 2,448 active tests, and the repeated
944-job paired comparison has no status or summary regressions. Published-pin
acceptance passes 616 Rust and 864 Python tests, nine public core groups, both
native corpus groups and nine optional document tests; static, bindings,
formatting and dependency checks pass. Product adoption awaits PR review;
no verifier or loss allowance is relaxed. Surface and dynamic-block DXF
omissions, wider external/version coverage and milestones 03.4/03.5 remain open.

### New DWG 2004 drawings and the multileader-style version (2026-11-06)

An automated ProgeCAD 2026 run over the 3D solid samples (ADR 0024) found
that ProgeCAD refused every DWG 2004 (AC1018) drawing the codec wrote, even an
empty new one ("Object improperly read"), while native DWG 2004 drawings read
and written again opened. Bisected to the default MLEADERSTYLE: before R2010
AutoCAD keeps its class version as EED of `ACAD_MLEADERVER` (1070 2), which
the codec did not write. The [correction](testing/progecad-dwg2004-mleader-version.md)
in fork `b6e2a2a` (immutable tag `arqstudiocad/on-ea66abe-mleader-version-eed-v2`,
red tests `26257d2`) writes it before R2010 and adds the APPID when missing;
a style already carrying it keeps its own, R2010+ is untouched. It is stacked
on `bab8ac0` above, both having started from `c8f4b05`, so the pin keeps both
corrections. Codec- and application-written DWG 2004 and 2007 drawings reopen
in ProgeCAD with AUDIT clean and matching measures. The same run found two
problems still open: ATMOS saved again in DWG 2007/2018 (three AutoCAD solids
whose construction history holds a sweep node) and R2000 saves built on
`example_2000.dwg` (the Standard dimension style's DIMTXSTY naming a linetype
record).

### A read default dimension style and its text style (2026-11-06)

`example_2000.dwg` holds only the ISO-25 dimension style; reading it still
adds the default "Standard", whose DIMTXSTY kept the handle the default text
style has in a new document (0x14). In that drawing 0x14 is the ByBlock
linetype, so ProgeCAD 2026's AUDIT reported two errors on every save ("Object
of class AcDbLinetypeTableRecord can't be cast to AcDbTextStyleTableRecord").
The [correction](testing/progecad-r2000-dimtxsty.md) in fork `6e03fb1`
(immutable tag `arqstudiocad/on-ea66abe-r2000-dimtxsty`, red test `5ab73a0`)
resolves such a style's text style by the name it keeps, else the current text
style, leaving the drawing's own styles as read; it is stacked on `b6e2a2a`.
Rewritten, `example_2000.dwg` audits clean in ProgeCAD. Whether to add a
"Standard" style the drawing does not have at all is unchanged. ATMOS saved
again in DWG 2007/2018 remains open.

### Voids and second lumps in DWG 2000 (2026-11-07)

DWG 2000 keeps a solid's ACIS as SAT 400, without the pointer ACIS 7.0 added
to each topology record. Writing down to SAT 400, the codec dropped the wrong
token of lumps and shells: a body's second lump became unreachable, and a
lump's void sat where the subshell goes. ProgeCAD 2026 read a hollow box saved
in DWG 2000 as a solid one; DWG 2018 and DXF were right. Reading SAT 400 made
the same mistake back, so the codec's own round trips hid it. The
[correction](testing/progecad-acis400-topology.md) in fork `f10cc74`
(immutable tag `arqstudiocad/on-ea66abe-acis400-topology`, red test
`8823d84`, stacked on `6e03fb1`) drops and restores that pointer at token 0
for every topology record. ProgeCAD now measures the void and the second lump
in DWG 2000.

### Constant polyline widths in DXF (2026-11-15)

The DXF writer wrote an LWPOLYLINE's vertex widths (groups 40/41) at every
vertex, zero for a polyline with a constant width (group 43). The DXF
reference does not use 43 when 40/41 are given, and ProgeCAD 2026 read such
polylines at width 0; our own reader, taking 43, hid it. The
[ARRAY comparison](testing/array-rectangular-windows.md#our-dxf-polyline-widths)
found it. The [correction](testing/lwpolyline-dxf-width.md) in fork `81b8de1`
(immutable tag `arqstudiocad/on-ea66abe-lwpolyline-dxf-width`, red test
`9a6d8ef`, stacked on `f10cc74`) writes vertex widths only when some vertex
has one, as the DWG writer encodes them.

### A table's round-trip record and its dictionary (2026-12-06)

The writer adds an `ACAD_XREC_ROUNDTRIP` XRECORD to a saved table, holding
its modern content, but left the record without its dictionary as reactor.
AutoCAD and ProgeCAD write every dictionary entry with one, and ProgeCAD's
AUDIT found ours invalid: Autodesk's blocks and tables samples, saved by us,
gave two more errors each. The
[correction](testing/xrecord-reactors.md) in fork `3a9f0df` (immutable tag
`arqstudiocad/on-e80876a-xrecord-reactors`, red test `7893938`, stacked on
`05e0aea`) sets the reactor on every record the document adds this way;
ProgeCAD's AUDIT on our saves then equals the originals'.

### A sky background in DXF (2026-12-06)

The DXF writer wrote a sky background's class version (group 90) before its
sun. ProgeCAD writes the sun alone, and its AUDIT found every background with
a 90 invalid: Autodesk's aerial and sun and sky samples, saved by us as DXF,
went from 4 to 15 errors. The [correction](testing/sky-background-dxf.md) in
fork `b2038ec` (immutable tag `arqstudiocad/on-e80876a-sky-background-dxf`,
red test `2051c76`, stacked on `3a9f0df`) writes the sun alone and reads a
background without a 90 as version 1. ProgeCAD's AUDIT on our saves, DWG and
DXF, then equals the originals'.

### R2004 Surface associative data (2026-12-07)

LibreDWG's `2004/Surface.dwg` opened with two edge action parameters kept
undecoded and could not be saved as DXF (7 → 5 parameters). Its R2004
ellipses store four scalars, not five; its plane surface action has no
empty-value tail; its revolved action lost its final flag in DXF. The
[correction](testing/surface-dxf-preservation.md) in fork `b4a331d`
(immutable tag `arqstudiocad/on-e80876a-surface-preservation`, from Codex's
investigation, stacked on `b2038ec`) reads and writes them as stored, and
writes an associative curve read from a drawing only in the layout its
target version reads. ProgeCAD 2026 reopens our DWG and DXF with the nine
associative objects equal to the original's, AUDIT 0 on the DWG. Still open,
as before the correction: our DXF's AUDIT finds the associative network's five
actions owned twice, and that DXF saved as DWG does not open in ProgeCAD.

### A DXF save's dry run for the CLASSES counts (2026-12-10)

Since AcadRust 0.6.9 a DXF save of AC1018 or later wrote the whole drawing
twice, the first time only to count the classes' records for the CLASSES
section (upstream `d77ff158`): on the reference machine a 100,000-line DXF
wrote 1.39 times as slowly in the engine. The
[correction](testing/dxf-class-count-dry-run.md) in fork `bb8d6f6`
(immutable tag `arqstudiocad/on-e80876a-dxf-dry-run`, stacked on `b4a331d`)
writes only the sections and records the dry run counts. The bytes written
are the same, checked on 20 drawings, and 100,000 lines write in 0.80 of the
time. Reading such a DXF is still 1.06 times as slow as before 0.6.9.

### Reading a DXF: the passes over every entity (2026-12-10)

The rest of 0.6.9's slowdown was in reading: three passes over every entity
that the reader added after reading the sections, each doing for every entity
work that only a few need. The [correction](testing/dxf-read-passes.md) in
fork `b4c00cb` (immutable tag `arqstudiocad/on-e80876a-dxf-read-passes`,
stacked on `bb8d6f6`) does that work only where it is needed. The document
read is the same, checked on 39 drawings. The application opens a
100,000-line DXF in 0.95-0.99 of the time; the rest of the slowdown is
spread over the reader.

### Reading a DWG: the VPORT table's order (2026-12-11)

A drawing tiled in viewports (ADR 0052) keeps the current one first in the
VPORT table. The DWG reader put the table's records in handle order, so a
drawing saved with a newer viewport current read back with another one
current. The [correction](testing/dwg-vport-order.md) in fork `96a089e`
(immutable tag `arqstudiocad/on-e80876a-vport-order`, stacked on `b4c00cb`)
reads the table in VPORT_CONTROL's order, as DXF keeps it. The corpus's 21
DWGs read the same; none is tiled, so AutoCAD's and ProgeCAD's order is
still to check on the Windows laptop.

### An associative network through DXF and back to DWG (2026-12-13)

A drawing read from DXF has no DWG records to repeat, so `Surface.dwg`'s
associative objects, saved as DXF and that DXF as DWG, were encoded anew,
and ProgeCAD refused the result. The
[correction](testing/surface-dxf-preservation.md#the-dxf-round-trip-2026-12-13)
in fork `f85baa0` (immutable tag `arqstudiocad/on-e80876a-assoc-network-dxf`,
stacked on `a36f572`) reads a DXF's classes first in its order and with its
fields, writes associative references with AutoCAD's reference types, reads
and writes the revolved action's final flag in DWG, and tags a generic ACIS
attribute's enums and 64-bit value in SAB. ProgeCAD 2026 now opens that DWG
with the original's entities and associative objects. Its AUDIT finds one
error, the lofted surface's material: a surface's second ACIS body, its
profile's edges, is not carried through DXF. The DXF's five AUDIT errors are
ProgeCAD's own: its own DXF of the original gives the same five.
