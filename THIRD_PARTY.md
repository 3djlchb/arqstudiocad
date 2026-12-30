# Third-party code and ideas

Every piece of code copied or adapted from another project is listed here,
with its origin and license. Design ideas taken from other projects are listed
too, so their authors get credit.

ArqStudioCAD is GPL-3.0-or-later; only code under a compatible license may be
copied.

## Code

| Path in this repo | Origin | License | Notes |
|---|---|---|---|
| `crates/arq-document/src/ocs.rs` | Approach of IngeCAD's `core/ocs.py` (plan view of OCS entities, normal `(0,0,-1)`), reimplemented in Rust | GPL-3.0-or-later | Idea and rules ported, no code copied |
| `python/arqstudiocad/ui/overlay.py` (`_polygon_by_copy`) | Technique of [pyqtgraph](https://github.com/pyqtgraph/pyqtgraph) `functions.py` under PySide6: a `QPolygonF` resized, then filled through `shiboken6.VoidPtr` over its storage | MIT | Idea only, reimplemented with the standard library's `array`; no code copied |
| `crates/arq-geometry/src/spline_fit.rs` | Method of [ezdxf](https://github.com/mozman/ezdxf) `src/ezdxf/math/bspline.py` (`fit_points_to_cad_cv`, `cad_fit_point_interpolation`, `global_bspline_interpolation_end_tangents`) and `parametrize.py`: how CAD programs fit a spline through fit points (cubic, the parameters as its inner knots, no curvature at an end without a tangent, a tangent's length the chord length), after Piegl and Tiller's *The NURBS Book*, §9.2 | MIT | Idea only, reimplemented in Rust over a tridiagonal system (ADR 0042 D4); the closed, periodic fit is our own; no code copied |
| `crates/arq-render/src/hairline.rs` | [tiny-skia](https://github.com/linebender/tiny-skia) 0.12.0 `src/scan/hairline_aa.rs` (antialiased hairlines, itself from Skia's `SkScan_Antihair.cpp`), Copyright 2011 Google Inc. and 2020 Yevhenii Reizner | BSD-3-Clause | Its notice kept at the head of the file. Ported to paint solid, opaque, butt-ended hairlines straight into RGBA pixels, with the blend of tiny-skia's low-precision pipeline (`lerp_u8`); tested bit for bit against tiny-skia ([measurement](docs/testing/reference-machine/2026-11-23/cpu-hairlines.txt)) |
| `crates/arq-document/fonts/standard.lff` | [LibreCAD](https://github.com/LibreCAD/LibreCAD) `librecad/support/fonts/standard.lff` ("ISO 3098-2", by Rallaz, based on a public-domain Wikimedia drawing of ISO 3098) | GPL-2.0-or-later | Copied unchanged (master, 2026-10-18); the built-in stroke font texts are drawn in until phase 04 (ADR 0022). The LFF reader in `text_layout.rs` is our own |
| `resources/linetypes/OpenCADStudio.lin` | [OpenCADStudio](https://github.com/HakanSeven12/OpenCADStudio) `assets/linetypes/OpenCADStudio.lin` (metric entries credited there to QCAD; ISO entries based on ISO 128) | GPL-3.0 | Simple and complex A-aligned dash/gap/dot/text/shape definitions adapted from its catalog; referenced SHX resources remain external and optional. The shape numbers it gives PT1, PT2 and PLANT1 to PLANT6 in `ltypeshp.shx` (135 to 142) and RIGHT_ARROW in `qcadshp.shx` (130) are kept, for its drawings to read the same ([its issue 3341](https://github.com/HakanSeven12/OpenCADStudio/issues/3341)); the shapes themselves, drawn when no SHX file is found (`python/arqstudiocad/ui/linetype_shapes.py`), are our own |
| `resources/patterns/hyslop.pat` | 28 hatch patterns by **John Hyslop** for [QCAD](https://github.com/qcad/qcad), `patterns/metric/*.pat` at `5f6dfd0`, some made with CVH's Tile2Hatch tool, as each entry says | GPL-3.0 | Names, numbers and signatures unchanged; joined in one file with a description for each, and two notes at the end of LATTICE-02's lines left out. QCAD's `LICENSE.txt` puts its sources under GPL-3.0 and names no other license for its patterns (ADR 0070 D1). `patterns.pat`, beside it, is all our own |
| `crates/arq-kernel/src/mesh.rs` (`bridge`, `ear_clip`) | Method of David Eberly, ["Triangulation by Ear Clipping"](https://www.geometrictools.com/Documentation/TriangulationByEarClipping.pdf) (holes bridged from their rightmost vertex to a visible one), the approach [earcut](https://github.com/mapbox/earcut) (Mapbox) also follows; reimplemented in Rust | Paper; earcut is ISC | Idea only, no code copied (ADR 0057 D3) |
| `crates/arq-document/src/plot_styles.rs` | The layout of a plot style table (`.ctb`), as [ezdxf](https://github.com/mozman/ezdxf) `src/ezdxf/addons/acadctb.py` describes it: its heading, its zlib text, what each value of a style means; checked against tables of our own drawings | MIT | Factual format reference only, written again in Rust; a style's width is read as Autodesk's help says, not as there; no code copied (ADR 0074 D2) |
| `crates/arq-document/src/formula_value.rs` (`Day::of`, `date_of`) | Method of Howard Hinnant, ["chrono-Compatible Low-Level Date Algorithms"](https://howardhinnant.github.io/date_algorithms.html) (days as cycles of 400 years that begin in March), written again in Rust | Public domain | Method only, no code copied |

## Dependencies

| Path in this repo | Origin | License | Notes |
|---|---|---|---|
| `crates/arq-core` | [rstar](https://github.com/georust/rstar), crates.io `=0.14.0` | MIT OR Apache-2.0 | Private R*-tree implementation for 2D model-space bounding-box queries; no types cross the core API (ADR 0021) |
| `crates/arq-render` | [wgpu](https://github.com/gfx-rs/wgpu), crates.io `=30.0.1` | MIT OR Apache-2.0 | Cross-platform GPU API for the 02.7 backend probe and renderer (ADR 0007) |
| `crates/arq-render` | [pollster](https://github.com/zesterer/pollster), crates.io `=0.4.0` | MIT OR Apache-2.0 | Runs wgpu initialization futures synchronously in the isolated probe process |
| `crates/arq-document`, `crates/arq-plot` | [flate2](https://github.com/rust-lang/flate2-rs), crates.io `1.1.10`, with its Rust engine, miniz_oxide | MIT OR Apache-2.0 (miniz_oxide: MIT OR Zlib OR Apache-2.0) | Reads and writes what a plot style table (`.ctb`) compresses, and compresses what a PDF holds (ADR 0074 D2, D7); already built for AcadRust |
| `crates/arq-plot` | [pdf-writer](https://github.com/typst/pdf-writer), crates.io `0.16.0` | MIT OR Apache-2.0 | Writes the objects of a PDF; no types cross the crate's API (ADR 0074 D10) |
| `python/arqstudiocad/budget_export.py`, `table_files.py`, `table_export.py` | [openpyxl](https://openpyxl.readthedocs.io), PyPI `>=3.1,<4` (3.1.5 locked) | MIT | Writes the budget and a table as Excel workbooks and reads a table from one; imported only then, CSV works without it (ADR 0028 D6, ADR 0069 D8) |
| `python/arqstudiocad/budget_export.py` | [et_xmlfile](https://foss.heptapod.net/openpyxl/et_xmlfile), PyPI (2.0.0 locked) | MIT | openpyxl's only dependency |
| Development only | [types-openpyxl](https://github.com/python/typeshed), PyPI `>=3.1` | Apache-2.0 | openpyxl's type stubs, for mypy; never shipped |

## Documents

| Path in this repo | Origin | License | Notes |
|---|---|---|---|
| `CODE_OF_CONDUCT.md` | [Contributor Covenant 2.1](https://www.contributor-covenant.org/version/2/1/code_of_conduct/) | CC BY 4.0 | Contact address changed |
| `CONTRIBUTING*.md`, `.github/ISSUE_TEMPLATE/`, `.github/PULL_REQUEST_TEMPLATE.md` | [IngeCAD](https://github.com/ingelibre/ingecad) | GPL-3.0-or-later | Adapted to this project's stack and rules |

## Design references

| Project | License | What we take from it |
|---|---|---|
| [IngeCAD](https://github.com/ingelibre/ingecad) | GPL-3.0-or-later | i18n model: English command line, language packs, prompt-key convention ([ADR 0006](docs/architecture/adr/0006-i18n.md)); packaging approach (PyInstaller onedir, AppImage, Flatpak); command-line conventions ([analysis](docs/references/ingecad.md)) |
| [IngeTrazo](https://github.com/ingelibre/ingetrazo) | GPL-3.0-or-later | The tools and behaviour of free modeling: push/pull, offset, bridge, follow me, inference and typed lengths, the guard against broken solids; BIM as tags on free geometry ([analysis](docs/references/ingetrazo.md), [ADR 0031](docs/architecture/adr/0031-free-geometry.md)); no code copied |
| [Open CAD Studio](https://github.com/HakanSeven12/OpenCADStudio) | GPL-3.0 | Undo as per-handle deltas, spatial indexing, GPU fallback ([analysis](docs/references/opencadstudio.md)); look of the panels: title with pin and close, property grid with foldable sections ([ADR 0015](docs/architecture/adr/0015-workspaces.md)); ribbon workspace, and the Home tab's group order with large and small buttons, proposed in [ribbon-quick-access.md](docs/design/ribbon-quick-access.md); its ribbon metrics (16 and 32 px icons, the 32 px art from 24 px up, three 22 px rows, 2 px gaps, 70 px large buttons), reimplemented in `ribbon.py` and `command_icons.py`; color selector with the drawing's colors, the index, RGB and books ([ADR 0071](docs/architecture/adr/0071-color-selector.md)), written by us; CAD color selection by indexed palette, true color and recent colors, reimplemented without copied code; its view cube with face, edge and corner targets, a visual reference with AutoCAD's for [ADR 0050](docs/architecture/adr/0050-model-space-overlays.md), no code copied; the ideas of its status bar icons for OTRACK (tracking lines through an acquired point), POLAR (a base line, an angle and its ray), LWT (lines ever thicker) and TRANSPARENCY, visual references with AutoCAD's for ours in `resources/icons/icons_snaps/`, drawn anew in the house style, none of its artwork copied |
| [Truck](https://github.com/ricosjp/truck) | Apache-2.0 | Geometry-kernel architecture and capability decomposition (ADR 0020); design reference, not a dependency of the product; `tools/truck-compare`, a crate of its own run by hand, builds against its `master` (`55548a2`) to compare booleans ([results](docs/testing/truck-boolean-comparison.md)) |
| [Open CASCADE Technology](https://github.com/Open-Cascade-SAS/OCCT) | LGPL-2.1 with the Open CASCADE exception | Candidate temporary 3D reference/backend by capability (ADR 0020); no integration or source reuse is approved by this entry |
| [openNURBS](https://github.com/mcneel/opennurbs) | Robert McNeel & Associates; no copyright or copyleft restrictions per its site (its `LICENSE` holds notices only); bundles zlib | NURBS mathematics, B-rep data structures and the 3DM format (ADR 0020 amendment); design reference only, no source copied |
| [opencadkernel](https://github.com/HakanSeven12/opencadkernel) | MPL-2.0 | Local-frame precision invariant, provenance for round-trips |
| [AcadRust](https://github.com/hakanaktt/acadrust) | MPL-2.0 | DWG/DXF engine â€” **dependency** of `arq-document`, from crates.io, pinned at `=0.6.9`, patched (`[patch.crates-io]`) from [our fork](https://github.com/3djlchb/acadrust/tree/arqstudiocad/on-e80876a-dwg-write-handles) at `06593bb`: upstream commit `e80876ad` (0.6.9, merged 2026-12-06: where upstream's overlapped ours, upstream's kept, our changes adapted onto it, [report](docs/testing/acadrust-069-upgrade.md); its new required crates `whichever` (MIT OR Apache-2.0) and `memchr` (Unlicense OR MIT), checked by `cargo deny`) over `ea66abee` (0.6.8 plus the subsequent MTEXT attachment and clockwise-HATCH fixes, including opencadcodec's earlier improvements) with our changes, maintained in our fork (ADR 0017 D2): undecodable class objects kept verbatim (beyond the auxiliary classes the original preserves itself), inline surfaces' binary extra modeler block read, TOLERANCE text written with `^J` and a zero height boxed as the default (milestone 03.2), R11/R12 current layer, text style and linetype names read; the explicit unloaded Xref marker (BLOCK group 71) read and written in DXF, verified against native ProgeCAD 2026 exports and reopening; legacy companion CELLSTYLEMAP records retired during modern DWG conversion only when their complete cells match the table-style overrides, with ownership and reactor checks; owned TABLECONTENT supplies missing table-instance margins and row formatting during DXF-to-DWG conversion, preserving current entity values/geometry and explicit legacy edits; native GRIDFORMAT indexes are translated to keep right borders distinct from inside-horizontal borders in DWG and TABLECONTENT DXF; legacy flat table border visibility is read and written independently of lineweight, and virtual shared edges omit local payload, verified against native DWG 2007 strict reads and ProgeCAD reopening; zombie Map resource managers preserved as standard proxies with their opaque data/text streams, references and dictionary ownership, retaining untouched same-version DWG records; positional DXF class registrations and proxy class tables retained; modern table DXF exports project asserted symmetric margins and uniform row-type text heights and preserve complete formatting through an owned TABLECONTENT round-trip companion, without replacing existing vendor records or mutating the source, verified by native ProgeCAD reopening and regression tests; the derived legacy cell cache retains asserted inherited heights and shared borders without confusing modern and legacy flag masks; native field ordering, virtual-edge payload and independent visibility survive DXF/DWG conversion, while the original modern style hierarchy remains in the owned companion ([cell-fidelity validation](docs/testing/progecad-table-cell-fidelity.md)); same-version R2000 saves retain existing class-bearing TABLESTYLE dictionaries and their owned companion graph instead of treating the rewrite as a downgrade ([validation](docs/testing/r2000-table-style-preservation.md)); same-version R14/R2000 rewrites retain existing class-bearing MLEADERSTYLE dictionaries, independently observed in ProgeCAD with unchanged properties, identities and owners ([validation](docs/testing/legacy-mleader-preservation.md)); before R2010 every MLEADERSTYLE written carries its class version as `ACAD_MLEADERVER` EED (1070 2), with the APPID added when missing, as AutoCAD writes it, so ProgeCAD 2026 opens new DWG 2004 drawings it refused before ([validation](docs/testing/progecad-dwg2004-mleader-version.md)); the default dimension style a read drawing lacks (LibreDWG's `example_2000.dwg` holds only ISO-25) gets that drawing's text style, resolved by name, instead of the new-document handle that there names the ByBlock linetype, so ProgeCAD's AUDIT is clean on its saves ([validation](docs/testing/progecad-r2000-dimtxsty.md)); SAT 400 (DWG 2000 and earlier) lumps and shells drop and regain ACIS 7.0's added pointer at token 0, as every other record, so a solid's void and a body's second lump survive, measured in ProgeCAD ([validation](docs/testing/progecad-acis400-topology.md)); an LWPOLYLINE's vertex widths (groups 40/41) written in DXF only when some vertex has one, as the DWG writer encodes them, so a constant width (group 43) is read by ProgeCAD and every reader that follows the DXF reference ([validation](docs/testing/lwpolyline-dxf-width.md)); a DXF text value read without a second copy, and searched for its escapes only when it holds one ([measurement](docs/testing/reference-machine/2026-11-22/engine-dxf-read.txt)); a DWG stream's bounds check inlined, its error path cold, and AC18 pages decompressed by block copies ([measurement](docs/testing/reference-machine/2026-11-23/engine-dwg-read.txt)); a DWG's AppInfo section (R2004+) read into the document and written from it, the producer's name read from its product information as AutoCAD and the ODA write it, so a drawing's producer is known ([ADR 0045](docs/architecture/adr/0045-producer-compatibility.md)); a block's lights and surfaces read from DXF as what they are, as the ENTITIES section reads them, instead of as unknown custom entities, found on Autodesk's own sample drawings ([evidence](docs/testing/producer-forms.md#autodesks-sample-files-2026-11-26)); DATATABLE type-6 cells retain hard ownership and native legacy subclass spelling, while R14 XRECORD cloning defaults and versioned DXF metadata preserve leading group-280 payloads, independently reopened in ProgeCAD ([validation](docs/testing/datatable-dxf-preservation.md)); our DXF hatch elliptic edge angle patch was replaced by the original's own rule, and our R11/R12 16-bit linetype index fix dropped, the original reading them so since its own R11/R12 support; an XRECORD the document adds under an extension dictionary, a table's `ACAD_XREC_ROUNDTRIP` record among them, answers to that dictionary as its reactor, as AutoCAD and ProgeCAD write it, so ProgeCAD's AUDIT accepts our saved tables ([validation](docs/testing/xrecord-reactors.md)); a sky background written in DXF with its sun alone, without the class version ProgeCAD's AUDIT rejects, and read as version 1 when it has none ([validation](docs/testing/sky-background-dxf.md)); a native R2004 Surface ellipse stored with four scalars and its plane surface action without the empty-value tail read and written as stored, the revolved action's final flag written to DXF, and an associative curve read from a drawing written only in the layout its target version reads, from Codex's measurements in ProgeCAD, its terminal guard after the original's own AC1024 arc guard ([validation](docs/testing/surface-dxf-preservation.md)); a DXF save's dry run for the CLASSES counts writing only the sections and records it counts, the same bytes in less time ([validation](docs/testing/dxf-class-count-dry-run.md)); a DXF read without the cost of three passes over every entity added since 0.6.8, the same document as before ([validation](docs/testing/dxf-read-passes.md)); a DWG's VPORT table read in VPORT_CONTROL's order, as DXF keeps it, so a tiled configuration's current viewport stays first ([validation](docs/testing/dwg-vport-order.md)); a DWG entity's common data built on its layer, without a default layer name made only to be replaced, the same document in fewer allocations ([validation](docs/testing/dwg-read-allocations.md)); a DXF's classes read first in its order and with its fields, associative references written with AutoCAD's reference types, the revolved surface action's final flag read and written in DWG, and a generic ACIS attribute's enums and 64-bit value tagged in SAB, so an associative network saved as DXF and back as DWG opens in ProgeCAD ([validation](docs/testing/surface-dxf-preservation.md#the-dxf-round-trip-2026-12-13)); a DWG written without gathering twice the handles of all its entities, the same bytes in less time ([validation](docs/testing/dwg-write-handles.md)); its sample drawings are extracted from the package for the test corpus, never committed (`tools/fetch_codec_samples.py`) ([ADR 0017](docs/architecture/adr/0017-dwg-dxf-engine-strategy.md), [ADR 0011](docs/architecture/adr/0011-document-model-and-transactions.md)) |
| [Open Design Specification for .dwg files](https://www.opendesign.com/files/guestdownloads/OpenDesign_Specification_for_.dwg_files.pdf), ODA version 5.4.1 | Copyright Open Design Alliance; factual format reference only | Printed page 223: independent legacy table border visibility indicators and omission of payload for virtual shared edges. No ODA source code or document text copied; our codec correction is independently tested against native ProgeCAD input and reopening |
| [opencadcodec](https://github.com/HakanSeven12/opencadcodec) | MPL-2.0 | Fork of AcadRust, our engine until ADR 0017; its improvements are brought in one by one with regression drawings, each recorded here; ongoing codec reference for Open CAD Studio comparisons (maintainer, 2026-11-01): verify the actual dependency/revision and per-file notices for each investigation, and record any concrete reuse before integration; no new source copied by this planning update |
| [LibreDWG](https://github.com/LibreDWG/libredwg) test data | GPL-3.0-or-later | `Constraints.dwg` in seven DWG versions, downloaded and checksummed as **test input** for the round-trip corpus (`tools/fetch_codec_samples.py`, tag 0.13.3), never committed nor shipped |

## Command behavior references

`STRETCH` follows the publicly documented interaction of
[AutoCAD 2021](https://help.autodesk.com/cloudhelp/2021/ENU/AutoCAD-Core/files/GUID-F000A502-D39E-4D31-A8E2-4A626473FB72.htm)
as a compatibility reference requested by the maintainer. All implementation
and tests are original GPL-3.0-or-later code; no proprietary Autodesk source,
artwork or documentation passages are incorporated. The supported subset
and its limits are recorded in [the command brief](docs/design/stretch-command.md).
Partial standalone arc reconstruction follows the maintainer-approved
sagitta rule measured in ProgeCAD 2026 ([native observations](docs/testing/stretch-arcs-windows.md));
its implementation and regression tests are original code. The recorded
observations are behavioral references, not proprietary source code or a
claim of complete AutoCAD compatibility.

TRIM and EXTEND's multiple-object selection uses the publicly documented
[AutoCAD 2021 TRIM behavior](https://help.autodesk.com/cloudhelp/2021/ENU/AutoCAD-Core/files/GUID-B1A185EF-07C6-4C53-A76F-05ADE11F5C32.htm)
as a behavioral compatibility reference only. The implementation and tests
are original GPL-3.0-or-later code; no Autodesk implementation, artwork or
documentation passages are copied. See [the command brief](docs/design/trim-multiple.md).

## BREAK command behavior

The initial BREAK workflow follows the publicly documented behavior of
[AutoCAD 2021 BREAK](https://help.autodesk.com/cloudhelp/2021/ENU/AutoCAD-Core/files/GUID-36A1CDE0-3871-4B25-AC98-93235FA83863.htm),
a proprietary product used only as a behavioral reference. No Autodesk code,
artwork or documentation text is copied. Geometry and implementation are
original project code under GPL-3.0-or-later.

## STRETCH crossing-polygon selection

The CP workflow uses the public behavior of [AutoCAD 2021 SELECT (CPolygon)](https://help.autodesk.com/cloudhelp/2021/ENU/AutoCAD-Core/files/GUID-0DD5DA73-9DC5-4424-8FED-7BBE3BE52A4D.htm)
as a behavioral reference only. No proprietary code, artwork or documentation
text is copied. The implementation is original GPL-3.0-or-later project code,
reusing the project's existing Region and curve-intersection algorithms.

## Rectangular ARRAY behavioral reference

The non-associative rectangular command uses the public behavior described in
[AutoCAD 2021 -ARRAY](https://help.autodesk.com/cloudhelp/2021/ENU/AutoCAD-Core/files/GUID-8336B4CD-5375-4290-BD08-7D9E022741F6.htm)
as a compatibility reference. The implementation and tests are original
GPL-3.0-or-later code. No Autodesk source, artwork or manual passages are
copied or distributed; proprietary product behavior is a reference only.

## World-coordinate indicator visual reference

The colored XYZ tripod uses [OpenCADStudio's UCS indicator](https://github.com/HakanSeven12/OpenCADStudio/blob/6949482b719b56b1f6f0ea641928593bcb90a63b/src/ui/overlay.rs#L4778)
(GPL-3.0) as a visual/behavioral reference: red X, green Y (darker on a light
background), blue Z, projected arms with screen-sized labels and arrows.
No upstream source or artwork is copied. Implementation and tests are
original GPL-3.0-or-later project code, reusing this project's Rust view basis
and shared overlay representation. The maintainer requested world-origin
anchoring; editable UCS and upstream interactive controls are outside scope.

## Closed BREAK behavior

Closed lightweight polyline traversal follows the maintainer's approved
[Windows observations](docs/testing/break-closed-polylines-windows.md) from
ProgeCAD 2026 (2026-11-15). Only observed behavior is a reference; no proprietary
code, artwork or documentation passages are copied. Geometry, implementation
and regression tests are original GPL-3.0-or-later project code, reusing the
existing projection and subpath algorithms.

## Polar ARRAY behavioral reference (2026-11-20)

The independent `ARRAYPOLAR` workflow uses the documented polar behavior of
[AutoCAD 2021 -ARRAY](https://help.autodesk.com/cloudhelp/2021/ENU/AutoCAD-Core/files/GUID-8336B4CD-5375-4290-BD08-7D9E022741F6.htm)
as an interoperability reference (signed fill, item rotation and group base).
Implementation and hand-derived expected coordinates are original. No
proprietary code, prose or artwork is incorporated; code remains
GPL-3.0-or-later and project documentation CC BY-SA 4.0.

## Path ARRAY behavioral reference (2026-11-20)

The independent `ARRAYPATH` / `MATRIZCAMINO` workflow refers to
[AutoCAD 2021 ARRAYPATH](https://help.autodesk.com/cloudhelp/2021/ENU/AutoCAD-Core/files/GUID-D36C46CD-4E17-4A16-A387-C0B158EA5A9E.htm)
for Divide, base points, independent items and relative alignment. Source
retention and outgoing corner tangents are explicit maintainer decisions;
no full parity is claimed. Original implementation and hand-derived expected
coordinates; no proprietary source, manual prose or artwork incorporated.
Code remains GPL-3.0-or-later; documentation CC BY-SA 4.0.
