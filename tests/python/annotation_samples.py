"""Drawings with annotations at several scales (ADR 0073), written as DXF as
other programs keep them: a text has a look for each of its scales."""

from pathlib import Path

from layout_samples import sheet_file

from arqstudiocad.core import CadApplication

#: Where a text is at each of its scales, 50 for 1:50.
type Places = dict[int, tuple[float, float]]
type Pair = tuple[str, str]

SCALES = (10, 50, 100)


def annotated_file(folder: Path, notes: dict[str, Places], front: bool = False) -> Path:
    """The drawing in metres of ``layout_samples``, its viewport unlocked,
    whose scales are 1:10, 1:50 and 1:100, with a text in the model for each
    of ``notes``, 2.5 mm high on the paper; ``front`` as there."""
    application = CadApplication()
    source = sheet_file(folder, front, flags=0x8000, twist=0.0)
    document = application.open_document(source)
    document.set_scale_list([(None, f"1:{n}", 1000.0, float(n)) for n in SCALES])
    pairs = _pairs(application, document.id, folder / "listed.dxf")
    names = {f"1:{n}": n for n in SCALES}
    scales = {}
    for i in (i for i, pair in enumerate(pairs) if pair == ("0", "SCALE")):
        end = next(n for n in range(i + 1, len(pairs)) if pairs[n][0] == "0")
        found = dict(pairs[i + 1 : end])
        if found.get("300") in names:
            scales[names[found["300"]]] = found["5"]
    assert set(scales) == set(SCALES)
    # The handles after the last one, and the next one of the file.
    seed = pairs.index(("9", "$HANDSEED")) + 1
    first = int(pairs[seed][1], 16)
    pairs[seed] = ("5", f"{first + len(notes) * 0x100:X}")
    objects: list[Pair] = []
    texts: list[Pair] = []
    for n, (text, places) in enumerate(notes.items()):
        handle, root, manager, leaves = (first + n * 0x100 + k for k in range(4))
        own, at = next(iter(places.items()))
        texts += [
            *_start("TEXT", handle),
            ("102", "{ACAD_XDICTIONARY"),
            ("360", f"{root:X}"),
            ("102", "}"),
            *(("100", "AcDbEntity"), ("8", "0"), ("100", "AcDbText")),
            *(("10", str(at[0])), ("20", str(at[1])), ("30", "0.0")),
            *(("40", str(2.5 * own / 1000)), ("1", text), ("100", "AcDbText")),
        ]
        ids = {scale: leaves + 1 + k for k, scale in enumerate(places)}
        objects += _dictionary(root, handle, {"AcDbContextDataManager": manager})
        objects += _dictionary(manager, root, {"ACDB_ANNOTATIONSCALES": leaves})
        objects += _dictionary(leaves, manager, {f"*A{s}": h for s, h in ids.items()})
        for scale, (x, y) in places.items():
            objects += [
                *_start("ACDB_TEXTOBJECTCONTEXTDATA_CLASS", ids[scale]),
                ("330", f"{leaves:X}"),
                *(("100", "AcDbObjectContextData"), ("70", "4")),
                ("290", str(int(scale == own))),
                *(("100", "AcDbAnnotScaleObjectContextData"), ("340", scales[scale])),
                *(("70", "0"), ("50", "0.0")),
                *(("10", str(x)), ("20", str(y)), ("11", "0.0"), ("21", "0.0")),
            ]
    for section, more in (("ENTITIES", texts), ("OBJECTS", objects)):
        end = pairs.index(("0", "ENDSEC"), pairs.index(("2", section)))
        pairs[end:end] = more
    path = folder / "notas.dxf"
    path.write_text("".join(f"{code}\n{value}\n" for code, value in pairs), encoding="utf-8")
    return path


def _pairs(application: CadApplication, document: int, path: Path) -> list[Pair]:
    application.save_document(document, path)
    lines = [line.strip() for line in path.read_text(encoding="utf-8").splitlines()]
    return list(zip(lines[::2], lines[1::2], strict=True))


def _start(kind: str, handle: int) -> tuple[Pair, Pair]:
    return ("0", kind), ("5", f"{handle:X}")


def _dictionary(handle: int, owner: int, entries: dict[str, int]) -> list[Pair]:
    named = [p for name, h in entries.items() for p in (("3", name), ("360", f"{h:X}"))]
    return [
        *_start("DICTIONARY", handle),
        *(("330", f"{owner:X}"), ("100", "AcDbDictionary"), ("281", "1")),
        *named,
    ]
