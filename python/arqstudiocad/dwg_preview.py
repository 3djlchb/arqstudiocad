"""The preview image a DWG keeps (ADR 0063 D5), read without opening the
drawing: a few kilobytes at the place its header names. No Qt.

In every version since R13 the header holds, at byte 0x0D, the file offset
of the preview: a 16-byte mark, the size, how many images follow, and each
one's kind, offset and size. The images are not compressed. This reads that
block alone, never the drawing's data, which only the core reads; a reader
in the core's API would replace this module.
"""

import struct
from pathlib import Path

#: The mark the preview block starts with.
START = bytes.fromhex("1f256d07d43628289d57ca3f9d44102b")
#: Where the header says where the block is.
ADDRESS_AT = 0x0D
#: The kinds of image: a bitmap without its file header, and a PNG. A WMF
#: (3), of very old files, is not read.
BMP, PNG = 2, 6
#: The largest image read: AutoCAD's are under 1 MB; a damaged size is not
#: a reason to read a whole drawing.
LIMIT = 8 * 1024 * 1024
#: The most images a block names (one or two in practice).
IMAGES = 8


def read_preview(path: Path) -> bytes | None:
    """The preview of the DWG at ``path`` as the bytes of a BMP or PNG file;
    None if it keeps none, is not a DWG, or cannot be read."""
    try:
        with path.open("rb") as file:
            head = file.read(ADDRESS_AT + 4)
            if len(head) < ADDRESS_AT + 4 or not head.startswith(b"AC10"):
                return None
            (address,) = struct.unpack_from("<i", head, ADDRESS_AT)
            if address <= 0:
                return None
            file.seek(address)
            block = file.read(21 + 9 * IMAGES)
            if len(block) < 21 or not block.startswith(START):
                return None
            for index in range(min(block[20], IMAGES)):
                at = 21 + 9 * index
                if at + 9 > len(block):
                    return None
                kind, start, size = struct.unpack_from("<BII", block, at)
                if kind not in (BMP, PNG) or not 0 < size <= LIMIT:
                    continue
                file.seek(start)
                data = file.read(size)
                if len(data) < size:
                    continue
                return data if kind == PNG else _bmp_file(data)
    except OSError:
        return None
    return None


def _bmp_file(data: bytes) -> bytes | None:
    """``data``, a bitmap without its file header, with one."""
    if len(data) < 40:
        return None
    header, _w, _h, _planes, bits, compression = struct.unpack_from("<IiiHHI", data)
    (used,) = struct.unpack_from("<I", data, 32)
    colors = (used or 1 << bits) if bits <= 8 else 0
    masks = 12 if compression == 3 and header == 40 else 0
    pixels = 14 + header + masks + 4 * colors
    if pixels > 14 + len(data):
        return None
    return struct.pack("<2sIHHI", b"BM", 14 + len(data), 0, 0, pixels) + data
