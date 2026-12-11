# 0017. DWG/DXF engine: AcadRust as the base, behind a contract of ours

Date: 2026-10-13 · Status: Accepted (interoperability validation pending) ·
Amends [0008](0008-opencadcodec.md) · Evidence:
[DWG/DXF library comparison](../../references/dwg-library-comparison.md)

## Context

ADR 0008 made opencadcodec the DWG/DXF engine. The comparison of
2026-10-13 (220 drawings, 6,600 operations, each library in its own
process) found that opencadcodec is a fork of **AcadRust** (crates.io,
MPL-2.0), close to AcadRust 0.6.1, while AcadRust has moved on to 0.6.4;
each line has work the other lacks. GNU LibreDWG, measured on the same
files, read no drawing the codecs could not, writes weak DXF and marks most
dynamic-block and associative classes unstable.

The comparison also found two ways to lose data silently: converting a DWG
to another version drops the custom objects the codec cannot re-encode
(opencadcodec; AcadRust refuses instead), and a truncated DWG opens as an
empty drawing with no error (both codecs).

## Decision

### D1 — AcadRust is the production base *(maintainer)*

The DWG/DXF adapter is built on **AcadRust from crates.io**, pinned to an
exact version (`=0.6.4`, the version measured; `=0.6.5` since 2026-10-20,
see the log). Upgrades are deliberate:
each runs the round-trip corpus and the comparison bench
(`tools/dwg-bench`) before it is accepted, and the version, its results
and the date are recorded in this ADR's log below.

### D2 — opencadcodec's improvements are recovered one by one

No wholesale merge of the two code bases. The concrete differences are
listed (the comparison's annex and section 12) and each valuable one is
brought in as a small change with a regression drawing that proves it:
first the **geometric-constraint groups** (`ACDBASSOC2DCONSTRAINTGROUP`),
then entity-fidelity fixes and diagnostics. Our changes live in **our own
fork** of AcadRust ([3djlchb/acadrust](https://github.com/3djlchb/acadrust)),
used through `[patch.crates-io]` pinned to a commit, with its origin and
license recorded in `THIRD_PARTY.md`. *(Amended 2026-10-13, maintainer:)*

- The fork's `main` **follows the original** (`hakanaktt/acadrust`), as a
  mirror with none of our changes.
- **Our features live only in the fork**, on top of the AcadRust version
  we use. They are not sent upstream. While an upgrade is prepared they sit
  on a branch (`arqstudiocad/on-<base>`); once ArqStudioCAD pins it, the
  branch becomes an annotated **tag** of the same name, so the fork keeps
  only `main` and every commit a build ever pinned stays reachable
  *(maintainer, 2026-10-24; before, one branch per base)*. Tags today:
  `arqstudiocad/preserve-undecoded` (0.6.4) and `arqstudiocad/on-2b12197`
  (after 0.6.5).
- We take the original's changes **only when they favour us** (a fix or
  feature we need): our branch then moves to that version, re-applying our
  changes, and its regression drawings, the round-trip corpus and the
  comparison bench must pass before it is adopted (D1).

#### Continuing Open CAD Studio codec reference review

Maintainer direction, 2026-11-01: use the codec used by Open CAD Studio as
an ongoing reference for future changes in our AcadRust fork, not only for
the initial 03.2 comparison. The existing [Open CAD Studio analysis](../../references/opencadstudio.md)
identifies the separate `HakanSeven12/opencadcodec` repository. At each new
investigation, verify the actual codec dependency/revision used by Open CAD
Studio and record the exact source revision, files and relevant behavior;
the historical analysis is not evidence of today's dependency or behavior.

Compare the relevant reader/writer, version rules, object/reference handling
and regression fixtures with the current AcadRust upstream and our pinned
fork. These codecs share lineage: agreement is useful differential evidence,
not independent external-CAD validation. Validate useful differences with a
red reproduction, the affected corpus, read-back/loss guards and native
ProgeCAD observations where applicable. No wholesale merge, automatic codec
replacement or acceptance-policy relaxation follows from this reference.

Before reusing any source, inspect the license and notices of the exact
repository/files and record revision, provenance and modifications in
THIRD_PARTY.md. Keep the application and codec licenses distinct; an
application's license does not by itself establish the license of its codec
or authorize copying into MPL-2.0 files. This instruction selects a research
reference, not an unconditional source-code import.

### D3 — LibreDWG stays out of the product

LibreDWG is not linked into the application. It stays an optional
reference in `tools/dwg-bench`, and is reconsidered only if drawings appear
that AcadRust cannot process and LibreDWG can.

### D4 — The model is ours; the codec is an adapter

The rule of ADR 0008 (codec types never leave `arq-document`) becomes an
explicit contract of `arq-document`, so the engine can be replaced without
touching the core, BIM data or the interface:

| Operation | Contract |
|---|---|
| `read_document` | read a file; return the document **and its diagnostics** (records skipped or recovered, whether it is partial) |
| `write_document` | write with an **explicit target version** |
| `inspect_capabilities` | which entities and operations the engine supports, as the core uses them |
| `validate_roundtrip` | what survives writing and reading again |

These are our contract's names, not the library's.

### D5 — Four mandatory protections

1. **Damaged files are reported.** A file read partially, or one that
   reads as empty although it has content, yields an explicit diagnostic;
   it is never taken for a valid empty drawing, and it cannot be saved over
   the original without the user's confirmation.
2. **Safe save.** Write to a temporary file, read it back, validate it
   against the document; only then replace the original. On failure the
   original stays untouched.
3. **Unknown objects are preserved.** Their original data, source version
   and identity are kept. If a version conversion cannot keep them, the
   user is warned and can cancel; a loss is never silent. Some proprietary
   objects cannot survive a version change at all: then the conversion is
   stopped, not promised.
4. **Regression drawings.** Every improvement brought in from opencadcodec,
   and every protection, has a drawing that shows it working and that the
   rest still round-trips.

### D6 — Dynamic blocks and constraints: three levels, our engine

The adapter reads and writes parameters, actions, references and
associative data; the Rust document model represents and keeps them; an
ArqStudioCAD **parametric engine** evaluates constraints, visibility,
stretches and dependencies; the interface edits parameters. Three levels of
compatibility are distinct: **keeping** a dynamic block's definition,
**showing** its current state (the evaluated block stored in the file) and
**recomputing** its geometry when a parameter changes. Open CAD Studio
(GPL-3.0) is a technical reference for the third level: we learn from its
design; we do not copy modules without reviewing their dependencies and
obligations.

### D7 — Licenses

The product stays GPL-3.0-or-later. AcadRust's files keep MPL-2.0, and so do
our changes to them (MPL-2.0 file-level obligations); every dependency and
every change brought in is recorded in `THIRD_PARTY.md`, after checking the
copyright notices of the specific files.

## Pending

- **Interoperability:** the comparison's output files, opened in an
  independent CAD application, must confirm the measurements before this
  decision's validation is closed.
- **Xrefs and BIM drawings** (AutoCAD Architecture, Civil 3D, Revit and
  ArchiCAD exports) are not yet in the corpus.

## Consequences

- One Rust engine, published and maintained upstream, with our own fixes
  kept in our fork; upgrades cost re-applying them.
- The editing work of milestone 2.5 is re-validated on AcadRust before it
  goes on.
- Saving costs a re-read; for the drawings measured it is milliseconds.

## Log

| Date | Engine | Corpus | Notes |
|---|---|---|---|
| 2026-10-13 | AcadRust 0.6.4 (measured) | 220 drawings, all three libraries | comparison; decision taken |
| 2026-10-13 | AcadRust 0.6.4 + our patch `b2358ab` ([fork](https://github.com/3djlchb/acadrust/tree/arqstudiocad/preserve-undecoded)) | round-trip corpus; LibreDWG `Constraints.dwg` R14–2018 | 03.2: the fork's constraint-group reading turned out to be garbage for R14–2010 (old layout); instead, class objects that fail to decode are kept verbatim, so those drawings open intact and keep their constraints byte for byte in a same-version save. Decoding the old layout is pending. Our changes stay in our fork, not sent upstream (D2 amended). |
| 2026-10-13 | AcadRust 0.6.4 + our fork at `f250d80` | LibreDWG `Surface.dwg` (2004), `ACEB10.dwg` (R11), `ATMOS-DC22S.dwg`, `example_*.dwg` | 03.2, checked against independent evidence: the fork read the 2004 lofted surface correctly (AcadRust 0.6.4's issue-#129 change skipped its binary extra modeler block; our fork allows only that self-validating probe); its "recovery" of ACEB10 was an empty drawing, while AcadRust mis-sized R11 linetype indices (16-bit, as LibreDWG reads them; fixed, 1,593 entities). Their round trip found engine bugs still to fix: a RAY rewritten in R14/2000 DWG, ACIS bodies and RAY/TOLERANCE ids in DXF output; the safe save refuses those saves. |
| 2026-10-14 | AcadRust 0.6.4 + our fork at `7cbde43` | the seven LibreDWG drawings, full round trip | Three of the four bugs the round trip found were ours, not the engine's: a RAY's far-out box compared with an absolute tolerance (now relative), and ACIS bodies boxed from a wireframe cache DXF does not keep (now boxed and compared by their ACIS vertices, equal in SAB and SAT). The engine's: a TOLERANCE's line separator written as `\P` in DXF (now `^J`) and its box collapsing on a zero stored height. All seven drawings now round-trip. |
| 2026-10-20 | AcadRust after 0.6.5 (the original's `2b12197`) + our fork at `5f473cc` ([branch](https://github.com/3djlchb/acadrust/tree/arqstudiocad/on-2b12197)) | round-trip corpus (codec samples, the LibreDWG drawings, the maintainer's drawings); bench, 220 drawings, AcadRust only, old fork against new | Upgrade taking the original's R11/R12 DWG support, truncated R13–R2000 recovery and decoded geometry dependencies. Bench: 5 operations better (an R1.4 DXF read, two DWG saves with geometry dependencies), none worse, same time and memory. Our R11/R12 linetype-index patch dropped (the original reads them so); kept: class objects kept verbatim (the original preserves only a few auxiliary classes, now notes too), surfaces' extra modeler block, TOLERANCE in DXF; new: R11/R12 current layer, style and linetype names, and DXF hatch elliptic edge angles in degrees (the original kept them so in the model, where radians are expected). Not taken: the original's newest commit `daaa37a`, whose mesh limits, scaled from the machine's memory, make reading a maintainer's drawing ask for 40 GB. The engine's explode now follows AutoCAD (since `c08fc93`: a SOLID does not explode, a HATCH explodes into its pattern, and on that drawing exhausts memory by scaling pattern lines already scaled), so hatch boundaries are outlined in `arq-document` and hatches are never exploded; ellipses are drawn from points on them (the codec's spline approximation drew them 0.5 % small), and what explode keeps whole (SOLID, SPLINE, 3DFACE, meshes) goes through the codec's `flatten`; a clockwise hatch edge stores its angles mirrored (every clockwise arc of the maintainer's drawings meets its neighbors only so), which both explodes got wrong; R11 `ACEB10.dwg` is now read in paper space, as the file says. |
| 2026-10-24 | AcadRust 0.6.7 (the original's `c5555a5`) + our fork at `955bdd8` ([branch](https://github.com/3djlchb/acadrust/tree/arqstudiocad/on-c5555a5), a tag once pinned) | AcadRust's own tests (2,279, none failing); round-trip corpus (codec samples, LibreDWG drawings, the maintainer's drawings); bench, 217 drawings, AcadRust only, old fork against new | Upgrade taking 110 of the original's commits, among them the 38 improvements it merged from opencadcodec (D2's one-by-one recovery now arrives through the original): old-layout (R14–2010) constraint groups and solid history (`ACSH_*`) are decoded, so nothing is kept undecoded in those drawings any more and they save in DWG and DXF without loss; bounded DWG allocations (the maintainer's "Cimentación de zapata", 40 GB with `daaa37a`, reads normally); decode failures returned as errors instead of panics (a damaged file is reported once); AutoCAD Architecture classes read, and left out of a DXF save, which then asks before losing them; DXF elliptic hatch edges stored as circular angles (AutoCAD's rule, replacing our degrees patch). Bench: 6 operations better (DWG saves of the constraint drawings and ATMOS), none worse, 41 % less time, same peak memory (120 MB). Kept from our fork: class objects kept verbatim in every read (the original rejects them in a strict read; its test adapted), surfaces' binary extra modeler block (beside the original's own R2004 probe), TOLERANCE in DXF, R11/R12 current names. The fork keeps only `main` (D2 amended): our earlier branches are tags. |
| 2026-10-25 | AcadRust 0.6.7 + fork `1ca0ae2` ([immutable tag](https://github.com/3djlchb/acadrust/tree/arqstudiocad/on-c5555a5-xref-unloaded)) | Fork suite: 2,282 passed; 31-drawing baseline/patch comparison: 422 jobs, no new status/summary differences; public and six-DWG local product corpora pass | Preserve the explicit unloaded-reference marker (BLOCK group 71=1) in DXF reading and writing. Native ProgeCAD 2026 AC1027 exports and reopening establish the encoding; unresolved flags alone are not treated as unload state. Three synthetic codec tests cover 68 version/mode/state/encoding round trips; the product keeps its reference-level save guard and corrupt-marker refusal test. Other lockfile dependencies are unchanged. [Evidence and scope](../../testing/progecad-dxf-unloaded.md). |
| 2026-10-25 | AcadRust 0.6.7 + fork `59aaf4c` ([immutable tag](https://github.com/3djlchb/acadrust/tree/arqstudiocad/on-c5555a5-xref-table-conversion)) | Fork: 2,284 passed, zero failures; 31 drawings / 422 benchmark jobs, zero new status/summary differences; native ProgeCAD DWG and DXF reopening | Retire a legacy CELLSTYLEMAP only after exact full-cell equivalence and ownership checks. The product independently proves conversion before normalizing its inventory and rejects corrupt or broken companions. Final native outputs retain all 90 compared style properties, margins 1.5 and unloaded Xref state. Actual TABLESTYLE loss in two R2000 fixtures remains safely refused. No blanket DATAOBJECT allowance; [evidence and limitations](../../testing/progecad-dxf-unloaded.md). |
| 2026-10-27 | AcadRust 0.6.7 + fork `179aaeb` ([immutable tag](https://github.com/3djlchb/acadrust/tree/arqstudiocad/on-c5555a5-table-2007-reader)) | Fork: 2,292 default tests passed; 34 drawings / 464 comparison jobs, no new status regressions; native ProgeCAD table reopening | Complete the measured DXF-to-DWG table-instance margins, row formatting and right borders from owned TABLECONTENT; distinguish native grid indexes. Decode/write legacy border properties by independent presence bits and omit virtual-edge payload. The native AC1021 source now reads and rewrites all four tables strictly, without recovery; codec and integrated safe-save outputs match all 249 native measurements. Public/Xref benchmark summaries are unchanged; the sole improved summary is the AC1021 read (three recovered tables to four clean tables). Updated-main local integration: 462 default Rust tests, five external core corpus groups, six optional document tests and 614 Python tests passed. Resource-manager and older TABLESTYLE-owner refusals remain separate limits. [Formatting evidence](../../testing/progecad-table-instance-formatting.md), [reader evidence and scope](../../testing/progecad-table-2007-reader.md). |
| 2026-10-28 | AcadRust 0.6.7 + fork `c05e7be` ([immutable tag](https://github.com/3djlchb/acadrust/tree/arqstudiocad/on-c5555a5-map-resource-proxy)) | 34 drawings; 476 source-version and 464 forced-AC1032 comparison jobs; native ProgeCAD proxy reopening | Preserve zombie Map resource managers as standard proxies with their opaque data/text streams, typed references and ownership; reuse untouched same-version DWG records. Retain positional DXF class registrations and proxy class tables. Local validation: 2,295 fork tests, 480 product Rust tests, five external core corpus groups, six optional document tests and 636 Python tests passed. The published Git-pinned extension repeats all 636 Python tests and the same 34-drawing matrix successfully. The integrated matrix's only status change is the AC1032 DWG-to-DXF save, now verified; all six table saves and twelve Xref saves verify. Comparison success states are unchanged; the five changed summaries per protocol are limited to Map proxy classification/retention. The 88 native DWG-to-DXF table-format differences predate the fix: table records are unchanged against the baseline export. Safe-save guards remain enabled; milestones 03.4 and 03.5 remain open. [Evidence and pinned-build checks](../../testing/progecad-map-resource-preservation.md). |
| 2026-10-28 | AcadRust 0.6.8 + fork `a1a9a56` ([immutable tag](https://github.com/3djlchb/acadrust/tree/arqstudiocad/on-ea66abe)) | Fork: 2,409 default and sequential tests, 2,498 all-feature tests; 34 drawings, 476 source-version and 464 forced-AC1032 comparison jobs; native ProgeCAD reopening | Merge upstream `ea66abee`, 89 commits after `c5555a5`, including post-release MTEXT attachment and clockwise-HATCH fixes, while retaining our Xref, TABLE and Map proxy preservation patches. Combine upstream true-color legacy border decoding with our independent property-presence flags. No paired status or summary regressions. On updated main `2891a15`, 483 Rust tests, five external core corpus groups, six optional document tests and 688 Python tests pass. Native DWG 2007 and DXF-to-DWG outputs retain all 249 measured properties; Map proxy payload and dictionary ownership remain intact. The 88 native DWG-to-DXF table-format differences are unchanged. No new dependency, API change or protection relaxation; 03.4/03.5 remain open. [Evidence and Git-pinned acceptance](../../testing/acadrust-068-upgrade.md). |
| 2026-10-30 | AcadRust 0.6.8 + fork `f1b0980` ([immutable tag](https://github.com/3djlchb/acadrust/tree/arqstudiocad/on-ea66abe-table-dxf-format)) | Fork: 2,420 default tests and all 12 focused tests; 34 drawings, 476 source-version and 464 forced-AC1032 comparison jobs; independent native ProgeCAD reopening | Preserve asserted symmetric margins and uniform row-type heights in legacy DXF fields, plus complete modern table formatting in an owned TABLECONTENT round-trip companion for DXF 2010 and later. Source documents, existing vendor records and original entity reactors remain intact. Native differences decrease from 88 to 60: eight margins, twelve row-type heights and eight merged-title values corrected; all 189 non-cell-record properties match. No paired success-state regressions; summary changes only add the intended companion objects. Local and published Git-pinned integration on main 11fe628 pass 488 Rust and 753 Python tests, five external core corpus groups and seven optional document tests; the same 34-drawing matrix reports 58 verified saves, 8 blocked losses and 2 known safe errors. Git-pinned acceptance is recorded in the report. No new dependency, API change or relaxed protection. Remaining cell-record differences and broader external coverage keep 03.4/03.5 open. [Evidence and scope](../../testing/progecad-table-dxf-format.md). |
| 2026-10-31 | AcadRust 0.6.8 + fork `5c09a39` ([immutable tag](https://github.com/3djlchb/acadrust/tree/arqstudiocad/on-ea66abe-table-cell-cache)) | Fork: 2,435 default tests and 39 focused/native tests; 34 drawings, 940 paired comparison jobs with zero status/summary regressions; independent native ProgeCAD reopening | Correct the derived legacy DXF cell cache: asserted inherited heights, distinct modern/legacy bits, shared border ownership, independent visibility, value flags and field ordering; preserve original style inheritance in the owned TABLECONTENT. All sixty cell heights and measured borders are recovered. The remaining 52 raw CELL_VALUE flag differences also occur in ProgeCAD's own DXF export; the strict comparator remains unchanged. Native DXF rewrite matches that fresh native DXF control exactly; DXF-to-DWG and DWG 2007 rewrite retain all 249 original DWG measurements. Published Git-pinned integration on main base b22b66e passes 488 Rust and 795 Python tests, six external core corpus groups and seven optional document tests; the repeated 34-drawing matrix retains 58 verified saves, 8 blocked losses and 2 known R2000 safe refusals. The product safe-save DXF is byte-identical to the independently validated native artifact. No new dependency, API change or relaxed protection; 03.4/03.5 remain open. [Evidence and scope](../../testing/progecad-table-cell-fidelity.md). |
| 2026-10-31 | AcadRust 0.6.8 + fork `bd369d9` ([immutable tag](https://github.com/3djlchb/acadrust/tree/arqstudiocad/on-ea66abe-r2000-tablestyle)) | Fork: 2,438 default tests and 44 focused/native tests; 940 comparison jobs with no changed success states; native ProgeCAD style observations | Preserve existing class-bearing TABLESTYLE dictionaries and companions on same-version R2000 rewrites instead of applying the downgrade removal rule. Both real fixtures pass the complete product style verifier and normal corpus checks; native style observations match all 90 DXF pairs per drawing and their measured identities. Source-profile summary differences only retain one style and dictionary per affected file; other summaries and genuine downgrade policy are unchanged. Published Git-pin validation on base 6962ae5 passes 488 Rust and 808 Python tests, six external core corpus groups and eight optional document tests; the unchanged 34 inputs yield 59 verified saves, nine declared-loss blocks and zero semantic save errors. Only the two R2000 DWG rows change; adoption awaits PR review and merge. No production guard or loss allowance changes; unsupported MULTILEADERSTYLE remains a separate declared loss. [Evidence and scope](../../testing/r2000-table-style-preservation.md). |
| 2026-11-03 | AcadRust 0.6.8 + fork `c8f4b05` ([immutable tag](https://github.com/3djlchb/acadrust/tree/arqstudiocad/on-ea66abe-legacy-mleader)) | Fork: 2,441 default tests and five focused/native tests; 34 drawings / 940 paired jobs with no status regressions; independent ProgeCAD R14/R2000 controls | Retain existing class-bearing MLEADERSTYLE dictionaries on same-version AC1014/AC1015 rewrites. Both native style property lists, dictionary keys, identities, owners and current-style setting match in each version; previous-codec outputs recreate only one default style. Existing R14 CTABLESTYLE warning is separately reproduced in the previous codec and remains outside this correction. The published Git-pin integrated matrix changes only two DWG rows: 61 verified saves, seven blocked losses, no semantic errors. Normal constraint saving and the negative missing-style guard are covered; genuine downgrades and production loss allowances are unchanged. Final published-Git acceptance on main base 226a2fb passes 524 Rust and 812 Python tests, seven public core groups, both native corpus groups and eight optional document tests; static, bindings, formatting and dependency checks pass. Details in the [validation report](../../testing/legacy-mleader-preservation.md). Milestones 03.4/03.5 remain open; product adoption awaits PR review and merge. |
| 2026-11-06 | AcadRust 0.6.8 + fork `bab8ac0` ([immutable tag](https://github.com/3djlchb/acadrust/tree/arqstudiocad/on-ea66abe-datatable-dxf)) | 2,448 active codec tests; three focused ownership cases; 34 drawings / 944 paired jobs without status or summary regressions; independent ProgeCAD 2026 reopening | Preserve DATATABLE type-6 hard-owned cells, legacy subclass spelling and version-correct XRECORD cloning metadata, retaining actual R14 group-280 payloads. Native R14 DXF matches 2,724 table/child properties; R2000 DWG/DXF each match 2,889. Full ownership is checked separately by codec tests; native owner-resolution limits remain documented. Published-pin product acceptance on base `3007dd8` passes 616 Rust and 864 Python tests, nine public core groups, both native corpus groups and nine optional document tests, plus required static/bindings/dependency checks. The same 34-input matrix improves to 63 verified saves / five blocked losses / zero semantic errors, changing only the two DATATABLE DXF rows; all four strict product outputs are byte-identical to independently observed artifacts. No production guard or loss allowance changes; 03.4/03.5 remain open. Adoption awaits PR review; preserve the separate concurrent DWG 2004 writer fix when integrating dependency updates. [Evidence and limits](../../testing/datatable-dxf-preservation.md). |
| 2026-11-06 | AcadRust 0.6.8 + fork `b6e2a2a` ([immutable tag](https://github.com/3djlchb/acadrust/tree/arqstudiocad/on-ea66abe-mleader-version-eed-v2)) | Fork: full default suite on the integrated revision, three new focused tests (red `26257d2`); application pin test; independent ProgeCAD 2026 reopening of DWG 2004/2007 drawings written by the codec and by the application | Before R2010 every MLEADERSTYLE written carries its class version as `ACAD_MLEADERVER` EED (1070 2), the APPID added when missing, as AutoCAD writes it: ProgeCAD refused every new DWG 2004 drawing without it, even an empty one, and now opens them with AUDIT clean. Stacked on `bab8ac0`, which shared the previous pin `c8f4b05`, so both corrections are kept (first made on `c8f4b05` as `f163b41`, never adopted). Product acceptance on main `a251fae` passes `cargo test`, the codec corpus, the optional document tests and 864 Python tests, plus static/bindings/dependency checks. Two problems found by the same ProgeCAD run remain open: ATMOS saved again (three AutoCAD solids with sweep construction history) and R2000 saves built on `example_2000.dwg` (DIMTXSTY). [Evidence and limits](../../testing/progecad-dwg2004-mleader-version.md). |
| 2026-11-06 | AcadRust 0.6.8 + fork `6e03fb1` ([immutable tag](https://github.com/3djlchb/acadrust/tree/arqstudiocad/on-ea66abe-r2000-dimtxsty)) | Fork: full default suite (200 groups), one new focused test (red `5ab73a0`); application test on LibreDWG's `example_2000.dwg`, read and saved; independent ProgeCAD 2026 AUDIT | A drawing without a "Standard" dimension style (`example_2000.dwg` holds only ISO-25) still gets the default one when read; its DIMTXSTY kept the handle the default text style has in a new document (0x14), which there names the ByBlock linetype, and ProgeCAD's AUDIT reported two errors on every save. It is now resolved by the text style name it keeps, else the current text style; the drawing's own styles keep what they were read with. Rewritten, `example_2000.dwg` audits clean. Stacked on `b6e2a2a`, so the DATATABLE/XRECORD and MLEADERSTYLE corrections are kept. ATMOS saved again (three AutoCAD solids with sweep construction history) remains open. [Evidence and limits](../../testing/progecad-r2000-dimtxsty.md). |
| 2026-11-07 | AcadRust 0.6.8 + fork `f10cc74` ([immutable tag](https://github.com/3djlchb/acadrust/tree/arqstudiocad/on-ea66abe-acis400-topology)) | Fork: full default suite, three new focused tests (red `8823d84`); application test on DWG 2000 records as written; independent ProgeCAD 2026 measures and AUDIT | SAT 400 (DWG 2000 and earlier) lumps and shells drop and regain ACIS 7.0's added pointer at token 0, as every other topology record: before, a body's second lump was lost and a lump's void became its subshell, so ProgeCAD read a hollow box saved in DWG 2000 as solid; reading SAT 400 had the same fault, hidden by the codec's own round trips. Stacked on `6e03fb1`, so every earlier correction is kept. [Evidence and limits](../../testing/progecad-acis400-topology.md). |
| 2026-11-15 | AcadRust 0.6.8 + fork `81b8de1` ([immutable tag](https://github.com/3djlchb/acadrust/tree/arqstudiocad/on-ea66abe-lwpolyline-dxf-width)) | Fork: full default suite (202 groups, 2,458 tests), three new focused tests (red `9a6d8ef`); application test on a constant-width polyline saved as DXF; independent ProgeCAD 2026 reopening | The DXF writer wrote an LWPOLYLINE's groups 40/41 at every vertex, 0 for a constant-width polyline, beside group 43; the DXF reference does not use 43 when 40/41 are given, and ProgeCAD read such polylines at width 0 (found by the [ARRAY comparison](../../testing/array-rectangular-windows.md#our-dxf-polyline-widths)). Vertex widths are now written only when some vertex has one, as the DWG writer encodes them; a constant width is group 43 alone, and ProgeCAD reads it at every vertex. The R12 writer already did so. Stacked on `f10cc74`, so every earlier correction is kept. [Evidence](../../testing/lwpolyline-dxf-width.md). |
| 2026-11-22 | AcadRust 0.6.8 + fork `cc116a7` ([immutable tag](https://github.com/3djlchb/acadrust/tree/arqstudiocad/on-ea66abe-dxf-text-read)) | Fork: full default suite (2,458 tests) and a new text-reader test for a \\U+ escape and a plain value; application suites; reference-machine profile and instruction counts ([measurement](../../testing/reference-machine/2026-11-22/engine-dxf-read.txt)) | DxfTextReader copied every value line twice and searched it three times; it now gives the line back when it has no `^` and looks for legacy escapes only after a backslash: 14% fewer instructions reading a 100,000-line DXF |
| 2026-11-23 | AcadRust 0.6.8 + fork `b8014d0` ([immutable tag](https://github.com/3djlchb/acadrust/tree/arqstudiocad/on-ea66abe-dwg-read)) | Fork: full default suite (202 groups, 2,461 tests), a new bit-reader test of a stream's exact end (red with the check one bit loose) and a decompressor test holding the block copies to the byte-at-a-time ones on 20,000 random cases (red with an overlap let through); application suites; reference-machine profile and instruction counts ([measurement](../../testing/reference-machine/2026-11-23/engine-dwg-read.txt)) | Every DWG read checked its bounds in a function that also built the error message, so it was never inlined (8% of reading a 100,000-line DWG); the common case is now inlined and the original path kept for a short stream. AC18 pages were decompressed a byte at a time; literals and non-overlapping back-references are now copied in blocks. 14% fewer instructions reading that DWG; stacked on `cc116a7`, so every earlier correction is kept |
| 2026-11-26 | AcadRust 0.6.8 + fork `b967601` ([immutable tag](https://github.com/3djlchb/acadrust/tree/arqstudiocad/on-ea66abe-app-info)) | Fork: full default suite (2,465 tests), three new tests of the AppInfo section written and read back in DWG 2004, 2007 and 2018, its product attributes as AutoCAD and the ODA write them, R2004's 8-bit strings; seven sabotages caught; LibreDWG's samples read by producer (AutoCAD 2004–2013, Teigha 2018) | ADR 0045 delivery 1: a DWG's `AcDb:AppInfo` section (R2004+) read into `CadDocument::app_info` and written from it, so a drawing's producer is known and ours names itself. Read once in `read_drawing`, whose preview and summary block the original repeats; who wrote a file is left out of the semantic inventory. Saving and opening 20,000 lines measured unchanged on the development machine. |
| 2026-11-27 | AcadRust 0.6.8 + fork `c8f965c` ([immutable tag](https://github.com/3djlchb/acadrust/tree/arqstudiocad/on-ea66abe-dxf-block-light)) | Fork: full default suite (2,466 tests), a new test of a block's light and plane surface written to DXF and read back (red before the fix, both read as custom entities); Autodesk's 18 AutoCAD sample files round-tripped as DWG and DXF, edited and undone | The DXF BLOCKS reader takes LIGHT and the seven surface classes, as the ENTITIES reader does. Autodesk's `visualization_-_conference_room.dwg` did not save as DXF before: its block "Fluorescent Fixture" holds two lights, read back as unknown entities whose empty box stretched each reference's to the origin, so the safe save refused it. It now saves as DXF and reads back the same; three of its solids and its lights are still drawn as boxes, a drawing gap, nothing lost. |
| 2026-12-06 | AcadRust 0.6.9 (upstream `e80876a`) + fork `05e0aea` ([immutable tag](https://github.com/3djlchb/acadrust/tree/arqstudiocad/on-e80876a)) | Fork: full default suite (3,973 tests, 94 ignored), native LibreDWG MLEADERSTYLE and R2000 TABLESTYLE groups; application: Rust and Python suites (1,382), codec-sample corpus (11), Autodesk's 18 samples round-tripped and edited twelve ways (only the five known NURBS boxes); read 0.85 and write 0.92 of `c8f965c` over 33 DWGs ([report](../../testing/acadrust-069-upgrade.md)) | 1,836 upstream commits merged (maintainer, 2026-12-06: upstream's where it overlaps ours, ours adapted onto it). Upstream's kept: table edge indexes and legacy override word, SAT 400 pattern pointer, bit reader, AC18 copies, DXF classes and proxy indexes, the default dimension style's text style, DATATABLE cell types, the inline surface extra modeler body, legacy edge visibility (1 = invisible, upstream #451), DXF cell word 91 without 0x40000, and its own table round-trip content. Ours adapted: AppInfo read and written, undecodable class objects kept verbatim, virtual edges and modern border overrides in legacy tables, the AC18 copy guard, modern table formats projected into DXF's legacy cells, and a same-version R14/R2000 rewrite keeping its SUN. New required crates `whichever` and `memchr`; rendering, GPU, import and export features left off. The edge visibility, value-present bit, dimension text style, DXF table content and R2004 lofted surface are to compare in ProgeCAD. |
| 2026-12-06 | AcadRust 0.6.9 + fork `3a9f0df` ([immutable tag](https://github.com/3djlchb/acadrust/tree/arqstudiocad/on-e80876a-xrecord-reactors)) | Fork: red test `7893938`, full default suite (3,975 tests); application: Autodesk's 18 samples saved again as DWG and DXF; ProgeCAD 2026 AUDIT on the blocks and tables saves equal to the originals (0 metric, 2 imperial), entity counts the same ([report](../../testing/xrecord-reactors.md)) | An XRECORD the document adds answers to its dictionary as its reactor: the table's `ACAD_XREC_ROUNDTRIP` record lacked it, and ProgeCAD's AUDIT found it invalid (2 more errors on each sample). The sky background samples' AUDIT errors remain, a separate correction. |
| 2026-12-06 | AcadRust 0.6.9 + fork `b2038ec` ([immutable tag](https://github.com/3djlchb/acadrust/tree/arqstudiocad/on-e80876a-sky-background-dxf)) | Fork: red test `2051c76`, full default suite (3,977 tests); application: Autodesk's 18 samples saved again as DWG and DXF; ProgeCAD 2026 AUDIT on the aerial and sun and sky saves equal to the originals (4 each, the same kinds), objects the same ([report](../../testing/sky-background-dxf.md)) | A sky background is written in DXF with its sun alone, as ProgeCAD writes it: with the class version (90) ProgeCAD's AUDIT found each of the eleven backgrounds invalid. A background without a 90 reads as version 1. The DWG form, which was right, is unchanged. |
| 2026-12-07 | AcadRust 0.6.9 + fork `b4a331d` ([immutable tag](https://github.com/3djlchb/acadrust/tree/arqstudiocad/on-e80876a-surface-preservation)) | Fork: Codex's seven red tests adapted to 0.6.9 and four new ones, full default suite (3,988 tests, 98 ignored), 16 sabotages caught; application: LibreDWG's `2004/Surface.dwg` opens with nothing undecoded and saves as DWG and DXF, verified; ProgeCAD 2026 reopens both with its nine associative objects' 248 properties equal to the original's, AUDIT 0 on the DWG ([report](../../testing/surface-dxf-preservation.md)) | From Codex's investigation (draft #183). A native R2004 Surface ellipse stored with four scalars is read so, only as the whole curve; an R2004 plane surface action without the empty-value marker and dependency is read and written without them; the revolved action writes its final flag to DXF. An associative curve read from a drawing is written only in the layout the target version reads, else the save fails (Codex's promotion refusal, recast); one built in memory is written as given. Codex's four-arc reader left out, upstream reading arcs by version. Open, as with the previous pin: the DXF's AUDIT finds the associative network's five actions owned twice, and that DXF saved as DWG does not open in ProgeCAD. |
| 2026-12-10 | AcadRust 0.6.9 + fork `bb8d6f6` ([immutable tag](https://github.com/3djlchb/acadrust/tree/arqstudiocad/on-e80876a-dxf-dry-run)) | Fork: a new test with upstream's three, sabotaged; full default suite (3,989 tests, 98 ignored); 20 drawings (Autodesk's 18 samples and two generated) written to DXF byte for byte the same as at `b4a331d` ([report](../../testing/dxf-class-count-dry-run.md)) | From the reference machine's run of #321: upstream `d77ff158` wrote a DXF twice, the first time to count the classes' records. The dry run now writes only BLOCKS, ENTITIES and OBJECTS and passes over fixed-name entities no class names; the valid handles hashed by foldhash under their own seed. Writing 100,000 lines 0.80 of the time. Reading a large DXF still 1.06 as slow as before 0.6.9: open. |
