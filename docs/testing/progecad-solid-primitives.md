# ProgeCAD validation of created solid primitives

This record separates observations in an independent CAD application from
checks performed by ArqStudioCAD's own readers.

## Environment and source

- Host: Laptop Windows; Windows 11 Pro.
- Independent application: progeCAD Professional 2026 Spanish, version
  `13.1.508.P.VC17.x64.26.0.12.5`.
- Generator branch: `fix/progecad-solid-primitives`, based on
  `feature/owned-blocks` at `0486f51e94c6526568649914a950a9ffd64ebd1e`.
- The two fixtures were generated from this checkout using ArqStudioCAD's
  Python document API. They contain synthetic geometry only; no user drawing
  was used.

## Fixtures and expected geometry

Both fixtures contain six `3DSOLID` entities: a 10 x 20 x 30 box, a wedge in a
10 x 10 x 10 envelope, a cylinder (radius 5, height 20), a cone (base radius 5,
top radius 0, height 20), a sphere (radius 5), and a torus (major radius 10,
minor radius 3). The expected volumes in drawing units are respectively
`6000`, `500`, `500*pi`, `500*pi/3`, `500*pi/3`, and `360*pi^2`.

The DWG fixture is `primitives.dwg` (25,202 bytes) and the DXF fixture is
`primitives.dxf` (85,804 bytes). Their temporary files are kept outside the
repository.

## Observations

| Format | Open in progeCAD | Visual result | Audit / independent volume |
| --- | --- | --- | --- |
| DWG | Opened; the document tab showed `primitives.dwg` | The initial top/wireframe view rendered geometry, including the box outline. The current view did not show all six solids together. | Not obtained |
| DXF | Not tested | Not tested | Not obtained |

The DWG was opened through progeCAD's file dialog. progeCAD created its normal
automatic backup and marked the open document modified during inspection; no
save was issued. Its COM automation did not expose the active document to the
automation client (`Documents.Count` was zero), and attempts to use that
interface did not return entity or volume data. This prevents treating the
volume values above as independently confirmed.

## Result and limits

This is partial interoperability evidence: progeCAD 2026 opened the generated
DWG and rendered some geometry. It does not establish that all six solids were
retained, that their boundaries are valid in progeCAD, that `AUDIT` succeeds,
or that measured volumes match. The DXF remains untested. Do not use this record
as a completed semantic validation of the primitive writer.

To complete the check, inspect the six entities in progeCAD, run `AUDIT`, and
measure each solid independently (for example with `MASSPROP`); repeat for DXF.
Record any refusals, repairs, or volume differences here without saving over
the generated originals.
