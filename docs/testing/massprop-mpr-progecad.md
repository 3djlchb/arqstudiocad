# MASSPROP's `.mpr` file and ProgeCAD's (2026-12-14)

Step 6 of the [AcadRust 0.6.9 ProgeCAD checks](acadrust-069-progecad-checks.md):
our `.mpr` (ADR 0024 step 3), written with the drawing's LUPREC decimals,
compared line by line with the one ProgeCAD 2026 writes for the same solids.

## How

- **Drawing:** a new drawing made by the application (`create_document`), a
  BOX from (100, 200, 50) to (160, 240, 80) and a CYLINDER at
  (300, −150, 20), radius 25, height 60. Saved as DWG three times, LUPREC 4,
  2 and 8 (`set_units`), each read back with its LUPREC.
- **Ours:** for each, the file MASSPROP writes: `report()` of
  `measure_solids` with the drawing's LUPREC, the code the command runs
  after "Yes". The GUI was not used.
- **ProgeCAD's:** each DWG opened in ProgeCAD 2026, MASSPROP on both solids,
  "Yes" to writing the file (FILEDIA 0 for the run, restored to 1 after).
- The files stay local, outside the repository.

## Values

The solids' exact properties are closed-form. Ours equal them to every
decimal written, at all three precisions. ProgeCAD's do not: its volume
is 189809.72303627 against the exact 189809.72450962 (8 significant
digits), and its moments of inertia are up to 192 off in 1.2 × 10¹⁰.

| Property | Exact | Ours − exact | ProgeCAD − exact |
|---|---:|---:|---:|
| Mass, volume | 189809.72450962 | 0 | −0.00147 |
| Moment X | 6802993799.5479 | 0 | −4.59 |
| Moment Y | 12499150203.9471 | 0 | −191.71 |
| Moment Z | 18023209546.2412 | 0 | −188.05 |
| Product XY | −3242237602.9328 | 0 | +45.81 |
| Product YZ | 146027066.1779 | 0 | +3.48 |
| Product ZX | 2375545867.6443 | 0 | −29.79 |

No value of ours is wrong. ProgeCAD measures the cylinder approximately.

## The form, for the maintainer to decide

Both take their decimals from LUPREC. Everything else differs:

| | Ours | ProgeCAD 2026 |
|---|---|---|
| Title | `SOLIDS` | `3DSOLID` |
| Labels | English through `tr()`, left-aligned, values in one column | The interface's language (Spanish here), right-aligned before the value |
| Lines ProgeCAD has not | `Solids:` (the count) and `Surface area:` | — |
| Bounding box | One line per axis, `X: 100.0000  --  325.0000` | `Límite inferior:` and `Límite superior:`, `X = 100  Y = -175  Z = 20` |
| Centroid | One line per axis | One line, `X = 235.5144  Y = -9.6489  Z = 55.6899` |
| Decimals | Always LUPREC's | LUPREC's with trailing zeros dropped: `100`, `189809.723` at LUPREC 4, `[0.07 -0.01 1]` at 2 |
| Principal moments | `along [0.9059 0.4193 -0.0592]` | `a lo largo de[0.9059 0.4193 -0.0592]` |
| Encoding, line ends | UTF-8, LF | 8-bit Latin-1, CRLF, a blank first line |

The order of the rest is the same: mass, volume, bounding box, centroid,
moments, products, radii of gyration, principal moments.

AutoCAD's own file was not available here; ours was written to AutoCAD's
form (maintainer, 2026-12-04), so these differences may be ProgeCAD's
rather than ours.
