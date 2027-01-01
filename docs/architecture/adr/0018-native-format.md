# 0018. Working format: DWG with an own internal model; native `.ascad` reserved

Date: 2026-10-13 · Status: Accepted · Keeps [0002](0002-dwg-native-format.md)
(DWG as the working format) · Builds on [0011](0011-document-model-and-transactions.md),
[0017](0017-dwg-dxf-engine-strategy.md) · Master plan §2, §5, §6, §15

## Context

The master plan 2.0 asked for a native format of our own. Before imposing
one, the maintainer took BricsCAD as the reference (2026-10-13): a CAD with
advanced BIM that keeps **DWG as its main working format**, classifies DWG
entities as building elements with BIM data embedded in the drawing, shares
project-wide data through an external project database (`.bsyslib`) when a
project has several drawings, and exchanges BIM through IFC (IFC2x3, IFC4,
property sets included). It shows that an advanced CAD/BIM does not need a
drawing extension of its own. ArqStudioCAD differs in its aim: one system
for architecture, structures, topography, building services, analysis and
visualization, which may need to keep information that fits neither DWG
nor IFC. That has to be proven, not assumed.

## Decision

### D1 — DWG is the main working format *(maintainer)*

Users work in DWG, as in BricsCAD: a drawing opened from DWG is saved to
DWG, in its own version (ADR 0017 D5 protections apply). DXF is the open
alternative. ADR 0002 stands.

### D2 — An own internal model from the start *(maintainer)*

Needed whatever the file format. ArqStudioCAD's document model is ours; the
DWG engine (AcadRust) is an adapter that reads into it and writes from it
(ADR 0017 D4). The own model takes over the content in stages; what it does
not own yet stays in the engine's database and is preserved:

| Stage | The own model owns |
|---|---|
| 1 | layers, current layer; LINE, CIRCLE, ARC (the editable kinds); ELLIPSE lying in the plan since [ADR 0041](0041-ellipse-curve.md) D4 (2026-11-20) |
| 2 | LWPOLYLINE and INSERT (2026-12-29); block definitions (2026-12-30) |
| 3 | everything the platform edits; preserved data as per-object payloads |

Stage 2 goes kind by kind. Of an LWPOLYLINE drawn in plan the model owns the
vertices with their bulges and widths, whether it is closed, its constant
width, elevation and thickness, its layer and its color. Snapshots, boxes,
details, grips and the polyline operations read them from the model.

Of an INSERT placed in plan it owns the block it draws, its point, scales and
rotation, its rows and columns with their spacings, its layer and its color.
Its details, its grip and the block quantities read them from the model. Its
attributes, texts of their own, stay in the engine, and its box is that of
what its block draws. It names its block by the definition's id, not by its
name: renaming a block changes no reference. One whose block is not there
cannot, so it stays in the engine until a block of that name is made.

Of a block definition that is not a space (the model, or a layout's paper)
it owns the name, the base point, the description, the units, whether it may
be exploded and must be scaled uniformly, and what it is for: placed by
INSERT, anonymous, or an external reference. What lists, describes, places,
counts and purges blocks reads them from the model. What a definition holds
is kept as what a space holds: its entities of the kinds above are the
model's, and the list of all of them, in the order they are drawn, stays in
the engine's record until stage 3 owns every kind in it. So do the data of
dynamic blocks and of the budget, and the paths of external references.

For polylines and references, PLINEGEN, the linetype, the vertices'
identifiers and XDATA stay in the engine's record, which an edit keeps. One on
a tilted plane, or with a value that is not finite, is not owned and stays
whole in the engine, as before. Drawing, and what works on whole engine
records (references, extrusion, MATCHPROP, hatches and dimensions that follow
their objects), still reads the engine, as for stage 1: both are written in
the same step, and `check_model` compares them after every transaction in
debug builds.

Entity and layer ids stay stable across saves and reopenings (ADR 0011
D3.6).

### D3 — IFC for BIM exchange

IFC (through IfcOpenShell, decoupled) is the BIM exchange format, not a
substitute for the internal database.

### D4 — A real multidisciplinary test decides the native format *(maintainer)*

A real multidisciplinary project is modeled to find out what DWG can keep
(XDATA, XRECORD, dictionaries, our own objects) and what needs storage
beside it (a project database, as BricsCAD's `.bsyslib`). **If DWG plus a
project database keep everything without unacceptable losses, no native
extension is created. If the limits become important, the reserved
format of D5 is implemented.** The test is planned with phase 05 (BIM),
when there is multidisciplinary content to keep.

### D5 — The native format `.ascad` is reserved *(maintainer)*

The design below is kept so it can be implemented the day it is needed. The
extension `.ascad` was checked on 2026-10-13: no registered use (fileinfo.com
lists none; searches only return the different `.asc` and `.scad`).

```
drawing.ascad (ZIP, deflate)
├── manifest.json            format, format version (major.minor), application
│                            version, dates, source (original file, format, DWG
│                            version), every entry with its SHA-256
├── model/document.json      the own model: layers, current layer, entities it owns
│                            (stable ids, layer, color, geometry, elevation)
└── preserved/source.dwg     what the own model does not own, kept by the engine
                             in the drawing's own DWG version
```

- **Source of truth:** the own model for the kinds it owns; the preserved
  DWG for the rest; a disagreement on opening is a diagnostic, never resolved
  silently.
- **Versions:** a newer major is refused with a clear message; a newer minor
  is read, ignoring what it adds; older versions are migrated, each with a
  fixture in the tests.
- **Safety:** temporary file, read back, validate, replace (ADR 0017 D5);
  a missing or corrupt entry or a checksum mismatch fails opening with a
  diagnostic.
- **In the application:** new drawings would be saved as `.ascad`; drawings
  opened from DWG/DXF keep their format; Save As offers all three.
- Later entries (history, views, project references, BIM data, resources)
  and a project container with several models are added by later decisions.

## Consequences

- No file format of our own to maintain while DWG suffices; users keep their
  DWG workflow.
- The real work now is the **own internal model** (milestone 02.6), which
  every future format, including `.ascad`, will serialize.
- The technical MVP's "save and recover the native document" is met by
  saving and recovering the working document (DWG) **from the own model**.
- `.ascad` can be implemented quickly when D4 asks for it: its design, its
  rules and its place in the code are set.
