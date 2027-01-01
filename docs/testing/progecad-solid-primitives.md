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
| DWG | Opened; the document tab showed `primitives.dwg` | In top/2D wireframe view, all six expected primitive silhouettes were visible together. This confirms display, not boundary validity or entity semantics. | `AUDIT` was rejected as an unknown command. No independent volume results were obtained. |
| DXF | Opened; the document tab showed `primitives.dxf` | The active view showed a large rectangular outline and did not provide a clear view of all six expected solids. | No audit or independent volume results were obtained. |

Both files were opened through progeCAD's file dialog. progeCAD created an
automatic backup while opening the DXF. The DXF tab showed a modified marker
during inspection; no save was issued. Its COM automation did not expose the
active document to the automation client (`Documents.Count` was zero), and
attempts to use that interface did not return entity or volume data. A
mass-properties command did not produce a report. This prevents treating the
volume values above as independently confirmed.

## Result and limits

This is partial interoperability evidence: progeCAD 2026 opened both generated
files and displayed all six DWG primitives together. The DXF view did not allow
confirmation of all six. The observations do not establish that the solids'
boundaries are valid in progeCAD or that their measured volumes match. The
`AUDIT` command was unavailable under that name, and the mass-properties check
was inconclusive. This record is a completed report of the checks possible in
this session, not a completed semantic validation of the primitive writer.

Further semantic validation needs a supported audit command and an independent
method to inspect solid boundaries and measure volumes in progeCAD. Repeat
those checks for both formats when such a method is available. Record any
refusals, repairs, or volume differences here without saving over the generated
originals.
