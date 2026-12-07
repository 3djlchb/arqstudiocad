# A table's round-trip record and its dictionary: codec correction

Found on 2026-12-06 by the [AcadRust 0.6.9 upgrade](acadrust-069-upgrade.md)'s
check in ProgeCAD ("to check on Windows", item 4): Autodesk's two blocks and
tables samples, saved by us, gave more AUDIT errors in ProgeCAD 2026 than the
originals. Corrected the same day in our AcadRust fork (ADR 0017 D2).

## The defect

When the writer saves a table, it adds an `ACAD_XREC_ROUNDTRIP` XRECORD under
the table's extension dictionary. The record holds the table's modern content
(`ACAD_ROUNDTRIP_2008_TABLE_ENTITY`).
- **What our writer did:** `CadDocument::ensure_xrecord`, which adds such
  records, set the record's owner to the dictionary but left its reactors
  empty.
- **What AutoCAD and ProgeCAD do:** they write each dictionary entry with its
  dictionary as its reactor (`{ACAD_REACTORS` in DXF). ProgeCAD's own DXF of
  the metric sample writes the table's record this way.
- **Effect:** without the reactor, ProgeCAD's AUDIT finds each such entry
  invalid. Nothing was lost; the entities were the same.

| ProgeCAD 2026 AUDIT, total errors | metric | imperial |
|---|---|---|
| Autodesk's original DWG | 0 | 2 |
| Saved by us, fork `05e0aea` | 2 | 4 |
| Saved by us, fork `3a9f0df` | 0 | 2 |

**How the cause was found:**
- The metric sample saved by us was edited by hand, adding only the reactor
  to the table's record. ProgeCAD's AUDIT then found no errors.
- Changing the record's group 280 instead did nothing.

**The imperial sample's two errors** are the original's own. They are two
`AcDbBlockGripExpr` objects holding a non-valid double (1.79769e+308), the
same in the original and in our save.

## The correction

| | |
|---|---|
| Fork commit | `3a9f0df` (correction `946ebc9`, test formatted in `3a9f0df`) |
| Immutable tag | `arqstudiocad/on-e80876a-xrecord-reactors` |
| Base | stacked on `05e0aea`, the previous pin; every earlier correction kept |
| Red test | `7893938` |

`ensure_xrecord` now also sets the dictionary as the record's reactor. Every
record the document adds this way gets it, the table's among them.

## Validation

**Fork.**
- `tests/xrecord_dictionary_reactor.rs`, two tests:
  - an added record answers to its dictionary;
  - the reactor is written to DXF (`{ACAD_REACTORS`) and read back, from DXF
    and from DWG, in 2007 and 2018.
- On the red commit both fail.
- The full default suite passes: 3,975 tests, none failed.

**Application.** The pin move rebuilt the extension. Autodesk's 18 samples
were saved again as DWG and as DXF:
- every DWG saved;
- every DXF saved but the two refused before (condominium and conference
  room, ACSH history the DXF writer cannot write).

**ProgeCAD.** ProgeCAD 2026 reopened the four blocks and tables saves (DWG and
DXF, metric and imperial) and audited each one:
- **AUDIT errors:** the same as the originals, 0 (metric) and 2 (imperial),
  as DWG and as DXF.
- **Entities:** counted by `measure.lsp`, the same as the originals.

The samples stay outside the repository; ProgeCAD worked on scratch copies,
deleted afterwards.

## Still open

The two visualization samples with a sky background (aerial and sun and sky)
went from 4 to 15 AUDIT errors when saved by us as DXF. That was a separate
correction, [the sky background in DXF](sky-background-dxf.md).
