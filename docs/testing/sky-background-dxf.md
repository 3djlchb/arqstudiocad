# A sky background in DXF: codec correction

Found on 2026-12-06 by the [AcadRust 0.6.9 upgrade](acadrust-069-upgrade.md)'s
check in ProgeCAD. Autodesk's two visualization samples with a sky
background (aerial, sun and sky), saved by us, gave more AUDIT errors in
ProgeCAD 2026 than the originals. Corrected the same day in our AcadRust fork
(ADR 0017 D2), after the [round-trip record correction](xrecord-reactors.md).

## The defect

Each sample holds eleven sky backgrounds (`SKYLIGHT_BACKGROUND`) in its
`ACAD_BACKGROUND` dictionary.
- **What our DXF writer did:** it wrote each background's subclass with its
  class version (group 90) before its sun (340).
- **What ProgeCAD does:** its own DXF of the original aerial sample writes the
  sun alone, though it writes a class version for the SUN object itself.
- **Effect:** ProgeCAD's AUDIT found every background with a 90 invalid,
  eleven errors.
- **The DWG was right.** It keeps the class version, as the DWG format holds
  it; our DWG saves gave the original's errors.

| ProgeCAD 2026 AUDIT, total errors | aerial | sun and sky |
|---|---|---|
| Autodesk's original DWG | 4 | 4 |
| Saved by us as DXF, fork `3a9f0df` | 15 | 15 |
| Saved by us as DWG, fork `3a9f0df` | 4 | not measured |
| Saved by us as DXF and DWG, fork `b2038ec` | 4 | 4 |

**The four errors left are the original's own.** In each sample, the view
table record and a camera both own a dictionary and a sun. The originals and
our saves give the same four.

**How the cause was found:**
- Our aerial DXF was edited by hand, removing only the backgrounds' 90.
  ProgeCAD's AUDIT then found 4 errors.
- Removing the dictionary's hard-owner flag (280) instead did nothing.

**Not verified in AutoCAD.** No AutoCAD runs on this machine. The form chosen
is the one ProgeCAD writes and accepts.

## The correction

| | |
|---|---|
| Fork commit | `b2038ec` |
| Immutable tag | `arqstudiocad/on-e80876a-sky-background-dxf` |
| Base | stacked on `3a9f0df`, the previous pin; every earlier correction kept |
| Red test | `2051c76` |

**DXF writer.** A sky background is written with its sun alone.

**DXF reader.** When a background has no 90, it reads as class version 1,
the version both samples' DWGs hold. It used to read as 0, so ProgeCAD's DXF
would have become a DWG background of version 0. A 90 that is there, in our
older DXFs, is still read.

## Validation

**Fork.**
- `tests/sky_background_dxf.rs`, two tests:
  - a background is written with its sun alone after the subclass;
  - ProgeCAD's form reads as version 1 with its sun, and keeps both through
    DWG.
- On the red commit both fail.
- The full default suite passes: 3,977 tests, none failed.

**Application.** The pin move rebuilt the extension. Autodesk's 18 samples
were saved again as DWG and as DXF:
- every DWG saved;
- every DXF saved but the two refused before (condominium and conference
  room, ACSH history).

**ProgeCAD.** ProgeCAD 2026 reopened the aerial and sun and sky saves, DWG and
DXF, and audited each one:
- **AUDIT errors:** the originals' four, the same kinds.
- **Objects:** counted by `measure.lsp`, the same as the originals. The only
  difference is the camera's handle, which ProgeCAD creates on opening.

The samples stay outside the repository; ProgeCAD worked on scratch copies,
deleted afterwards.
