"""What the windows about plot style tables may do in the drawing while they
are open (ADR 0074 D3)."""

from collections.abc import Callable
from dataclasses import dataclass

from arqstudiocad.core import CadDocument
from arqstudiocad.i18n import tr
from arqstudiocad.plot_styles import PlotStyleLibrary
from arqstudiocad.plotting import PlotLook, name_of, sheets_of


@dataclass(frozen=True, slots=True)
class TableTools:
    """``layout`` is that of the sheet they are chosen for; None: none is."""

    document: CadDocument
    layout: int | None
    tables: PlotStyleLibrary
    look: PlotLook
    #: Tells the application that the tables there are, are others.
    tables_changed: Callable[[], None]
    #: A table is called something else now: so it is where the drawing
    #: names it.
    renamed: Callable[[str, str], None]
    #: Gives the sheet a table, and says so.
    use: Callable[[str], str]
    #: Gives every layout a table, and says so; None: not from here.
    use_everywhere: Callable[[str], str] | None


def users_of(document: CadDocument, name: str) -> list[str]:
    """The layouts that name the table ``name``, by theirs, and the model."""
    wanted = name.strip().casefold()
    return [
        name_of(each)
        for each in sheets_of(document)
        if wanted and each.plot_styles.casefold() == wanted
    ]


def missing_tables(document: CadDocument, tables: PlotStyleLibrary) -> list[str]:
    """The tables the layouts name and are not there, each once."""
    named = {each.plot_styles.casefold(): each.plot_styles for each in sheets_of(document)}
    return sorted(name for name in named.values() if tables.state(name) == "missing")


def layouts_text(count: int) -> str:
    """How many layouts: ``2 layouts``."""
    return tr("1 layout") if count == 1 else tr("{count} layouts", count=count)


__all__ = ["TableTools", "layouts_text", "missing_tables", "users_of"]
