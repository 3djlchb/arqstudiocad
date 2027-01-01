# ProgeCAD semantic validation of created solid primitives

This record separates observations from an independent CAD application from
checks performed by ArqStudioCAD's own readers.

## Environment and source

- Host: Laptop Windows; Windows 11 Pro.
- Independent application: progeCAD Professional 2026 Spanish, version
  `13.1.508.P.VC17.x64.26.0.12.5`.
- Generator branch: `fix/progecad-solid-semantics`, based on the queue tail
  `fix/progecad-solid-primitives` (which includes `feature/owned-blocks`).
- The fixtures were generated through ArqStudioCAD's Python document API and
  contain synthetic geometry only. No user drawing was used.

## Fixtures and expected geometry

Both fixtures contain six `3DSOLID` entities: a 10 x 20 x 30 box, a wedge in a
10 x 10 x 10 envelope, a cylinder (radius 5, height 20), a cone (base radius 5,
top radius 0, height 20), a sphere (radius 5), and a torus (major radius 10,
minor radius 3). Expected volumes in drawing units are `6000`, `500`, `500*pi`,
`500*pi/3`, `500*pi/3`, and `180*pi^2`; their total is `10894.5156` to four
decimal places.

The synthetic files are named `primitives.dwg` and `primitives.dxf` and are
kept outside the repository.

## Independent ProgeCAD observations

Each file was opened separately in progeCAD. The English global command names
were entered with the CAD command-line underscore prefix.

| Format | `AUDIT` | `MASSPROP` on `ALL` | Open/format notes |
| --- | --- | --- | --- |
| DWG | 100 objects audited; 0 errors found, 0 fixed. | Selection contained 6 entities. Volume: `10894.5156`. | Opened in progeCAD 2026. |
| DXF | 100 objects audited; 0 errors found, 0 fixed. | Selection contained 6 entities. Volume: `10894.5156`. | Opened in progeCAD 2026. The command history reported unknown header variables `$DIMALTMZF`, `$DIMALTMZS`, `$DIMMZF`, and `$DIMMZS`; opening continued and both checks completed. |

The aggregate volume from ProgeCAD matches the analytically expected sum for
all six primitives in both formats. This confirms the count selected by
`MASSPROP` and the combined volume; it does not independently attribute each
volume to its individual primitive. `AUDIT` reported no repair or refusal.

No save command was issued after inspection. ProgeCAD created its automatic
backup while opening the DXF; that backup and both fixtures remain outside the
repository. The command-line history and result were inspected directly in the
ProgeCAD session.

## Result and limits

This is independent semantic evidence for these synthetic DWG and DXF samples
in the recorded progeCAD version: both opened, `AUDIT` reported zero errors,
and `MASSPROP` selected six entities whose total volume matched the expected
sum. It does not establish per-primitive volume parity, validity in other CAD
applications or versions, or general interoperability for arbitrary drawings.
