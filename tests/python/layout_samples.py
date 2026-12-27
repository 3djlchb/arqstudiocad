"""Drawings with a sheet (ADR 0072) for the tests, written as DXF."""

from pathlib import Path
from typing import Any

from arqstudiocad.core import CadApplication


def viewport(number: int, center: tuple[float, float], **codes: float) -> list[str]:
    """A VIEWPORT on the paper, as DXF: 300 by 200, showing ``high`` units
    from bottom to top, 10 if not said."""
    x, y = center
    pairs = [
        (0, "VIEWPORT"),
        (5, f"FF{number}"),
        (100, "AcDbEntity"),
        (67, 1),
        (8, "0"),
        (100, "AcDbViewport"),
        *((10, x), (20, y), (30, 0.0), (40, 300.0), (41, 200.0)),
        *((68, number), (69, number)),
        *((12, codes.get("across", 0.0)), (22, codes.get("up", 0.0))),
        *((16, 0.0), (26, 0.0), (36, 1.0), (17, 0.0), (27, 0.0), (37, 0.0)),
        *((45, codes.get("high", 10.0)), (51, codes.get("twist", 0.0))),
        (90, int(codes.get("flags", 0x8000))),
    ]
    return [line for code, value in pairs for line in (str(code), str(value))]


def sheet_file(folder: Path, front: bool = False, two: bool = False, **codes: float) -> Path:
    """A drawing in metres whose only sheet is an A3 with a locked viewport,
    saved with that sheet in front or on Model; with ``two``, another one to
    the right of it."""
    application = CadApplication()
    document = application.create_document("hojas")
    document.add_line((0, 0), (10, 0))
    path = folder / "hojas.dxf"
    application.save_document(document.id, path)
    lines = [line.strip() for line in path.read_text(encoding="utf-8").splitlines()]
    pairs = list(zip(lines[::2], lines[1::2], strict=True))

    if front:
        tab = pairs.index(("9", "$TILEMODE"))
        pairs[tab + 1] = ("70", "0")
    units = pairs.index(("9", "$INSUNITS"))
    pairs[units + 1] = ("70", "6")
    page = pairs.index(("1", "Layout1"))
    settings = max(i for i in range(page) if pairs[i] == ("100", "AcDbPlotSettings"))
    given = {"40": "5", "41": "6", "42": "7", "43": "8", "44": "420", "45": "297", "72": "1"}
    pairs[settings + 1 : page] = [
        (code, given.get(code, value)) for code, value in pairs[settings + 1 : page]
    ]
    entities = pairs.index(("2", "ENTITIES"))
    end = pairs.index(("0", "ENDSEC"), entities)
    text = [line for pair in pairs[:end] for line in pair]
    text += viewport(1, (200.0, 140.0), across=205.0, up=142.5, high=330.0)
    shown = {"across": 4.0, "up": 3.0, "twist": 30.0, "flags": 0x8000 | 0x4000, **codes}
    text += viewport(2, (160.0, 110.0), **shown)
    if two:
        text += viewport(3, (480.0, 110.0), **shown)
    text += [line for pair in pairs[end:] for line in pair]
    path.write_text("\n".join(text) + "\n", encoding="utf-8")
    return path


def sheet(folder: Path, front: bool = False, **codes: float) -> Any:
    """That drawing, open."""
    return CadApplication().open_document(sheet_file(folder, front, False, **codes))
