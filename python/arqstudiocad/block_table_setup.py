"""What Configure Block Table does (ADR 0069 D9, delivery 4c): each function
takes the configuration of a table made from the drawing's blocks and gives
it changed. The user's own templates, and the search for a block, are here
too. No Qt: the window is ``ui/block_table_dialog``."""

import json
import logging
import math
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import Any, NamedTuple, TypedDict, Unpack

from arqstudiocad.block_tables import TEXT, WIDTHS, heading
from arqstudiocad.core import CadBlockData, CadBlockTable, CadDocument
from arqstudiocad.currencies import register_of
from arqstudiocad.i18n import fold_name, natural_key, tr

_log = logging.getLogger(__name__)

#: The fields that are a datum of the block, and the table's own, as the
#: window lists them. A free column is ``text1``, ``text2``…
BLOCK_FIELDS = (
    *("code", "name", "category", "subcategory", "type"),
    *("model", "material", "supplier", "cost"),
)
TABLE_FIELDS = ("number", "item", "picture", "unit", "quantity", "amount")
#: Every field but the free ones, in the order one enters the table.
ORDER = (
    *("number", "item", "picture", "code", "type", "name", "category", "subcategory"),
    *("model", "material", "supplier", "unit", "quantity", "cost", "amount"),
)
#: The widths of those no template has, as :data:`WIDTHS`.
MORE_WIDTHS = {"name": 60.0, "category": 50.0, "subcategory": 50.0}
FREE_WIDTH = 60.0
#: The groups that always go last, and so are not moved: the one without a
#: name, and the one of the blocks without a cost.
UNNAMED, COSTLESS = "", "?"

GROUPINGS = ("subcategories", "category", "subcategory", "material", "supplier", "none")
ORDERS = ("type", "code", "quantity", "cost", "hand")
COSTLESS_PLACES = ("apart", "with", "out")


class BlockTableRow(NamedTuple):
    """A row of the table's sample: its edges, down from the top, what it
    is, which block or group, and the group it is in."""

    top: float
    bottom: float
    kind: str
    name: str
    group: str


class Changes(TypedDict, total=False):
    """What :func:`changed` gives a configuration."""

    title: str
    columns: Sequence[tuple[str, str, float]]
    grouping: Any
    order: Any
    blocks: Sequence[str]
    groups: Sequence[str]
    headings: bool
    subtotals: bool
    total: bool
    costless: Any
    hidden: Sequence[str]
    added: Sequence[str]
    skipped: Sequence[str]
    picture: float
    turn: int
    labels: Mapping[str, str]


_PARTS = tuple(Changes.__annotations__)


def changed(config: CadBlockTable, **changes: Unpack[Changes]) -> CadBlockTable:
    """``config`` with ``changes``."""
    parts: dict[str, Any] = {name: getattr(config, name) for name in _PARTS}
    parts.update(changes)
    return CadBlockTable(parts.pop("title"), parts.pop("columns"), **parts)


# Names


def field_label(name: str) -> str:
    """A field as the window names it."""
    return {
        "number": tr("Serial (1, 2, 3…)"),
        "item": tr("Item (1, 1.1, 1.1.1)"),
        "picture": tr("Picture"),
        "code": tr("Code"),
        "type": tr("Type (item)"),
        "name": tr("Name"),
        "category": tr("Category"),
        "subcategory": tr("Subcategory"),
        "model": tr("Model"),
        "material": tr("Material"),
        "supplier": tr("Supplier"),
        "unit": tr("Unit"),
        "quantity": tr("Quantity"),
        "cost": tr("Unit cost"),
        "amount": tr("Amount"),
    }.get(name, tr("Free text"))


def grouping_label(name: str) -> str:
    """What the rows are grouped by."""
    return {
        "subcategories": tr("Category and subcategory"),
        "category": tr("Category"),
        "subcategory": tr("Subcategory"),
        "material": tr("Material"),
        "supplier": tr("Supplier"),
        "none": tr("No groups"),
    }[name]


def order_label(name: str) -> str:
    """What the rows of a group go by."""
    return {
        "type": tr("Type"),
        "code": tr("Code"),
        "quantity": tr("Quantity"),
        "cost": tr("Cost"),
        "hand": tr("By hand"),
    }[name]


def costless_label(name: str) -> str:
    """Where the blocks without a cost go."""
    return {
        "apart": tr("Apart, at the end"),
        "with": tr("With the others"),
        "out": tr("Left out"),
    }[name]


# Columns


def fields_of(config: CadBlockTable) -> list[str]:
    """The fields of its columns, in order."""
    return [name for name, _heading, _width in config.columns]


def _new_column(name: str) -> tuple[str, str, float]:
    known = name in ORDER
    says = {
        "name": tr("Name"),
        "category": tr("Category"),
        "subcategory": tr("Subcategory"),
    }.get(name)
    if says is None:
        says = heading(name) if known else tr("Remarks")
    return name, says, {**WIDTHS, **MORE_WIDTHS}.get(name, FREE_WIDTH) / TEXT


def with_field(config: CadBlockTable, name: str) -> CadBlockTable:
    """With a column for ``name``, after the nearest of those that go before
    it."""
    own, columns = ORDER.index(name), config.columns
    # The free ones are nobody's neighbours.
    before = [at for at, column in enumerate(columns) if column[0] in ORDER[:own]]
    at = before[-1] + 1 if before else 0
    return changed(config, columns=[*columns[:at], _new_column(name), *columns[at:]])


def without_field(config: CadBlockTable, name: str) -> CadBlockTable:
    """Without the column of ``name``."""
    return changed(config, columns=[c for c in config.columns if c[0] != name])


def with_free_column(config: CadBlockTable) -> tuple[CadBlockTable, str]:
    """With one more column the user writes in, the last; and its field."""
    used = [int(name[4:]) for name in fields_of(config) if name.startswith("text")]
    name = f"text{max(used, default=0) + 1}"
    return changed(config, columns=[*config.columns, _new_column(name)]), name


def with_column(
    config: CadBlockTable, name: str, says: str | None = None, width: float | None = None
) -> CadBlockTable:
    """With another heading or width, in heights of the text, for the column
    of ``name``."""
    return changed(
        config,
        columns=[
            (
                own,
                says if says is not None and own == name else old,
                width if width is not None and own == name else was,
            )
            for own, old, was in config.columns
        ],
    )


def put[T](things: Sequence[T], thing: T, to: int) -> list[T]:
    """``things`` with ``thing`` carried to the gap ``to``: 0 before the
    first, 1 before the second, as they were."""
    at = things.index(thing)
    rest = [each for each in things if each != thing]
    to -= to > at
    return [*rest[:to], thing, *rest[to:]]


def move_column(config: CadBlockTable, name: str, to: int) -> CadBlockTable:
    """With the column of ``name`` in the gap ``to``."""
    [column] = [c for c in config.columns if c[0] == name]
    return changed(config, columns=put(config.columns, column, to))


# Rows


def table_rows(sample: Sequence[Any]) -> list[BlockTableRow]:
    """The rows of what ``CadDocument.block_table_sample`` gives."""
    return [BlockTableRow(*row) for row in sample[6]]


def blocks_in(rows: Iterable[BlockTableRow]) -> list[str]:
    """The blocks with a row, in order."""
    return [row.name for row in rows if row.kind == "block"]


def _movable(row: BlockTableRow) -> bool:
    return row.kind == "block" or (
        row.kind == "heading" and row.name.split("/")[-1] not in (UNNAMED, COSTLESS)
    )


def mates(rows: Sequence[BlockTableRow], row: BlockTableRow) -> list[BlockTableRow]:
    """Those ``row`` is moved among, itself one of them: the blocks of its
    group, or the groups beside it. None for a row that is not moved."""
    if not _movable(row):
        return []
    return [
        each
        for each in rows
        if each.kind == row.kind and each.group == row.group and _movable(each)
    ]


def reach(rows: Sequence[BlockTableRow], row: BlockTableRow) -> tuple[float, float]:
    """The top and bottom of what moves with ``row``: a group goes with all
    its rows."""
    bottom = row.bottom
    if row.kind == "heading":
        for each in rows[rows.index(row) + 1 :]:
            # One the user added goes with the one before it.
            inside = each.group == row.name or each.group.startswith(row.name + "/")
            if not inside and each.kind != "own":
                break
            bottom = each.bottom
    return row.top, bottom


def move_row(
    config: CadBlockTable, rows: Sequence[BlockTableRow], row: BlockTableRow, to: int
) -> CadBlockTable:
    """With ``row`` in the gap ``to`` among its mates. A block moved puts
    the rows in order by hand."""
    names = put([each.name for each in mates(rows, row)], row.name, to)
    if row.kind == "heading":
        others = [name for name in config.groups if name not in names]
        return changed(config, groups=[*others, *names])
    moved = iter(names)
    order = [next(moved) if name in names else name for name in blocks_in(rows)]
    return changed(config, order="hand", blocks=order)


def _less(names: Sequence[str], name: str | None) -> list[str]:
    """``names`` without ``name``, as blocks are named: in any case."""
    return [each for each in names if name is None or each.lower() != name.lower()]


def without_block(config: CadBlockTable, name: str) -> CadBlockTable:
    """Without the row of block ``name``."""
    return changed(
        config, hidden=[*_less(config.hidden, name), name], added=_less(config.added, name)
    )


def with_block_back(config: CadBlockTable, name: str, placed: bool) -> CadBlockTable:
    """With the row of block ``name``, taken out before; one that is not
    ``placed`` in the drawing too."""
    added = config.added if placed else [*_less(config.added, name), name]
    return changed(config, hidden=_less(config.hidden, name), added=added)


def taken_out(config: CadBlockTable, document: CadDocument) -> list[str]:
    """The blocks taken out that the drawing has, in the order they were."""
    names = {name.lower(): name for name in document.block_names}
    skipped = {category_key(name) for name in config.skipped}
    data = document.blocks_data
    return [
        names[each.lower()]
        for each in config.hidden
        if each.lower() in names
        and category_key(data.get(names[each.lower()], CadBlockData()).category) not in skipped
    ]


def swapped(
    config: CadBlockTable,
    rows: Sequence[BlockTableRow],
    was: str | None,
    now: str,
    data: CadBlockData,
) -> CadBlockTable | None:
    """With block ``now``, whose data is ``data``, in the row of ``was``, or
    in a new one if None. None when it has a row already."""
    names = blocks_in(rows)
    if was == now:
        return config
    if now in names:
        return None
    order = [now if name == was else name for name in names] if was else [*names, now]
    without_cost = config.costless == "out" and data.cost is None
    hidden = _less(config.hidden, now)
    return changed(
        config,
        hidden=[*_less(hidden, was), was] if was else hidden,
        added=[*_less(_less(config.added, now), was), now],
        skipped=[
            name for name in config.skipped if category_key(name) != category_key(data.category)
        ],
        costless="apart" if without_cost else config.costless,
        order="hand" if was else config.order,
        blocks=order if was or config.order == "hand" else config.blocks,
    )


def category_key(name: str) -> str:
    """A category as the core compares it."""
    return name.strip().lower()


def categories(config: CadBlockTable, document: CadDocument) -> list[tuple[str, bool]]:
    """The categories of the blocks that may be in the table, by name, and
    whether each is; last, empty, that of the blocks without one."""
    data, found = document.blocks_data, dict[str, str]()
    for name in sorted({*document.block_quantities, *config.added}, key=str.casefold):
        category = data.get(name, CadBlockData()).category.strip()
        found.setdefault(category_key(category), category)
    skipped = {category_key(name) for name in config.skipped}
    return [
        (found[key], key not in skipped)
        for key in sorted(found, key=lambda key: (not key, natural_key(key)))
    ]


def with_category(config: CadBlockTable, name: str, shown: bool) -> CadBlockTable:
    """With the blocks of category ``name``, or without them."""
    others = [each for each in config.skipped if category_key(each) != category_key(name)]
    return changed(config, skipped=others if shown else [*others, name])


# The user's own templates


@dataclass(slots=True)
class OwnTemplates:
    """The user's templates, by name, kept on this computer: ``keep`` writes
    their text."""

    text: str = ""
    keep: Callable[[str], object] = lambda text: None
    tables: dict[str, CadBlockTable] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.tables = _parsed(self.text)

    def save(self, name: str, config: CadBlockTable) -> None:
        """Keeps ``config`` as template ``name``, in place of one of that
        name."""
        known = {each.casefold(): each for each in self.tables}
        self.tables.pop(known.get(name.casefold(), name), None)
        self.tables[name] = config
        parts = {
            own: {part: getattr(table, part) for part in _PARTS}
            for own, table in self.tables.items()
        }
        self.text = json.dumps(parts, ensure_ascii=False)
        self.keep(self.text)

    def names(self) -> list[str]:
        """Their names, in order."""
        return sorted(self.tables, key=natural_key)


def _parsed(text: str) -> dict[str, CadBlockTable]:
    """The templates ``text`` holds; one that is damaged is left out."""
    try:
        found = json.loads(text) if text else {}
    except ValueError:
        _log.warning("The templates of tables made from blocks cannot be read")
        return {}
    tables = {}
    for name, parts in found.items() if isinstance(found, dict) else ():
        try:
            columns = [(str(f), str(says), float(width)) for f, says, width in parts["columns"]]
            if not columns or not all(math.isfinite(w) and w > 0 for _f, _says, w in columns):
                raise ValueError("columns")
            known = {part: parts[part] for part in _PARTS if part in parts}
            known["columns"] = columns
            tables[str(name)] = CadBlockTable(
                str(known.pop("title", "")), known.pop("columns"), **known
            )
        except (AttributeError, KeyError, TypeError, ValueError, OverflowError):
            _log.warning("The template %r of tables made from blocks cannot be read", name)
    return tables


# Choosing a block


class BlockFacts(NamedTuple):
    """A block of the drawing, as it is searched for and shown."""

    name: str
    code: str
    type: str
    category: str
    subcategory: str
    model: str
    material: str
    supplier: str
    cost: str
    #: How many the drawing has.
    quantity: int

    @property
    def label(self) -> str:
        """What it is called: its code, or its name."""
        return self.code or self.name

    def kind(self) -> str:
        """Its code, if it has one, and its type, or its name without one."""
        return f"{self.code} {self.type or self.name}".strip()


#: The data a block is filtered by, in the window's order.
FILTERS = ("category", "subcategory", "material", "supplier")
#: What a filter holds for the blocks without that datum; None is all.
NONE = ""


def block_facts(document: CadDocument) -> list[BlockFacts]:
    """The drawing's blocks, by code and name."""
    data, quantities = document.blocks_data, document.block_quantities
    register = register_of(document)
    facts = []
    for name in document.block_names:
        own = data.get(name, CadBlockData())
        texts = (getattr(own, each).strip() for each in ("code", "type", *FILTERS[:2]))
        code, kind, category, subcategory = texts
        facts.append(
            BlockFacts(
                *(name, code, kind, category, subcategory),
                *(own.model.strip(), own.material.strip(), own.supplier.strip()),
                ""
                if own.cost is None or own.currency is None
                else register.cost_text(own.cost, own.currency),
                quantities.get(name, 0),
            )
        )
    return sorted(facts, key=lambda f: (not f.code, natural_key(f.label), f.name.casefold()))


@dataclass(frozen=True, slots=True)
class BlockSearch:
    """What the blocks to choose from are left by: the words typed, each in
    any of a block's data, and a filter for each of :data:`FILTERS`."""

    typed: str = ""
    filters: tuple[str | None, ...] = (None,) * len(FILTERS)

    def filtered(self, name: str, value: str | None) -> "BlockSearch":
        """With filter ``name`` at ``value``; another category leaves no
        subcategory chosen."""
        values = dict(zip(FILTERS, self.filters, strict=True))
        values[name] = value
        if name == "category":
            values["subcategory"] = None
        return replace(self, filters=tuple(values.values()))

    def finds(self, block: BlockFacts, but: Sequence[str] = ()) -> bool:
        """Whether ``block`` is one of them, the filters ``but`` aside."""
        text = fold_name(" ".join(str(each) for each in block[:-2]))
        return all(word in text for word in fold_name(self.typed).split()) and all(
            name in but or value is None or category_key(getattr(block, name)) == value
            for name, value in zip(FILTERS, self.filters, strict=True)
        )

    def choices(self, blocks: Iterable[BlockFacts], name: str) -> list[tuple[str, str]]:
        """What filter ``name`` offers, the value and its name: only what
        the others leave, that without the datum last."""
        but = ("category", "subcategory") if name == "category" else (name,)
        found: dict[str, str] = {}
        own = self.filters[FILTERS.index(name)]
        for block in blocks:
            text = getattr(block, name)
            if self.finds(block, but) or category_key(text) == own:
                found.setdefault(category_key(text), text)
        return sorted(found.items(), key=lambda each: (not each[0], natural_key(each[1])))


__all__ = [
    "BLOCK_FIELDS",
    "COSTLESS_PLACES",
    "FILTERS",
    "GROUPINGS",
    "ORDERS",
    "TABLE_FIELDS",
    "BlockFacts",
    "BlockSearch",
    "BlockTableRow",
    "OwnTemplates",
    "block_facts",
    "blocks_in",
    "categories",
    "changed",
    "costless_label",
    "field_label",
    "fields_of",
    "grouping_label",
    "mates",
    "move_column",
    "move_row",
    "order_label",
    "reach",
    "swapped",
    "table_rows",
    "taken_out",
    "with_block_back",
    "with_category",
    "with_column",
    "with_field",
    "with_free_column",
    "without_block",
    "without_field",
]
