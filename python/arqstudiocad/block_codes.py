"""A block's code (ADR 0027 D9): its mark in the drawing, such as P1 for the
main door. No two blocks of a drawing have the same one, ignoring case; the
core refuses it, and here the interface finds who has it, to say so before.
"""

from arqstudiocad.core import CadBlockData, CadDocument, CadError
from arqstudiocad.i18n import tr


def code_owner(document: CadDocument, code: str, but: str = "") -> str | None:
    """The block of ``document``, other than ``but``, whose code is
    ``code``; None when it is free, or empty."""
    wanted = code.strip().casefold()
    if not wanted:
        return None
    return next(
        (
            name
            for name, data in document.blocks_data.items()
            if data.code.strip().casefold() == wanted and name.casefold() != but.casefold()
        ),
        None,
    )


def code_problem(document: CadDocument, code: str, name: str) -> str:
    """Why block ``name`` cannot have ``code``, or empty."""
    owner = code_owner(document, code, name)
    if owner is None:
        return ""
    return tr("Code {code} is already block {name}'s.", code=code.strip(), name=owner)


def held_data(document: CadDocument, name: str) -> CadBlockData:
    """Block ``name``'s data; empty when it has none, or it does not read."""
    try:
        return document.block_data(name) or CadBlockData()
    except CadError:
        return CadBlockData()


def without_code(data: CadBlockData) -> CadBlockData:
    """``data`` less the code: what the budget data is, and what clearing
    it empties."""
    return data.with_code("")
