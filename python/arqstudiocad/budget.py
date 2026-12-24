"""The budget from the drawing (ADR 0028): each block's quantity in model
space times its unit cost, grouped by category and, within it, by
subcategory (ADR 0060 D6), with subtotals and totals per currency, never
added across currencies. Blocks placed without a cost are listed apart and
never summed. Its lines are numbered as they stand: 1 a category, 1.1 a
subcategory, 1.1.1 a block (maintainer, 2026-12-23).

This module reads the document and builds the budget; the Budget panel
shows it and the export writes it.
"""

from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from decimal import Decimal
from typing import Literal

from arqstudiocad.core import CadBlockData, CadDocument
from arqstudiocad.currencies import CurrencyRegister, register_of
from arqstudiocad.i18n import natural_key


@dataclass(frozen=True)
class BudgetRow:
    """One block of the budget. ``item`` is its type, or its name when it
    has none; ``code`` its mark in the drawing (ADR 0027 D9); ``number`` its
    place in the budget, none without a cost; ``cost`` and ``amount`` are
    decimal text in ``currency``, or None for a block without a cost."""

    block: str
    item: str
    model: str
    material: str
    supplier: str
    quantity: int
    cost: str | None = None
    currency: str | None = None
    amount: str | None = None
    code: str = ""
    number: str = ""


@dataclass(frozen=True)
class BudgetSubgroup:
    """A subcategory's rows within its category and its subtotal per
    currency; ``subcategory`` is empty for the blocks without one."""

    subcategory: str
    rows: list[BudgetRow]
    subtotals: dict[str, str]
    number: str = ""


@dataclass(frozen=True)
class BudgetGroup:
    """A category's rows, in the order they are shown, and its subtotal per
    currency; ``category`` is empty for the blocks without one. Categories
    that differ only in case are one, and so are a category's subcategories.
    ``subgroups`` holds the same rows by subcategory; empty when none of
    them has one."""

    category: str
    rows: list[BudgetRow]
    subtotals: dict[str, str]
    subgroups: list[BudgetSubgroup] = field(default_factory=list)
    number: str = ""


@dataclass(frozen=True)
class Budget:
    """The groups, by category, then the blocks without a cost and the
    totals per currency, the principal currency first."""

    groups: list[BudgetGroup] = field(default_factory=list)
    without_cost: list[BudgetRow] = field(default_factory=list)
    totals: dict[str, str] = field(default_factory=dict)
    register: CurrencyRegister | None = None

    @property
    def empty(self) -> bool:
        return not self.groups and not self.without_cost


def budget_of(document: CadDocument, entity_ids: Sequence[int] | None = None) -> Budget:
    """``document``'s budget: of the whole drawing, or with ``entity_ids``
    of those references and what they hold only (ADR 0028 D5)."""
    quantities = (
        document.block_quantities
        if entity_ids is None
        else document.block_quantities_of(list(entity_ids))
    )
    register = register_of(document)
    data = document.blocks_data
    priced: dict[str, list[BudgetRow]] = {}
    without_cost: list[BudgetRow] = []
    for block, quantity in quantities.items():
        found = data.get(block, CadBlockData())
        # A cost always has its currency (ADR 0027 D2).
        if found.cost is None:
            without_cost.append(_row(block, found, quantity))
            continue
        # The core writes a cost with its currency's decimals: so is its amount.
        decimals = len(found.cost.partition(".")[2])
        amount = _text(Decimal(found.cost) * quantity, decimals)
        row = _row(block, found, quantity, amount)
        priced.setdefault(found.category.strip().casefold(), []).append(row)
    groups = [
        _group(str(place), rows, data, register)
        for place, (_, rows) in enumerate(
            sorted(priced.items(), key=lambda pair: _name_order(pair[0])), 1
        )
    ]
    every = [row for group in groups for row in group.rows]
    return Budget(groups, sorted(without_cost, key=_order), _sums(register, every), register)


def _group(
    number: str,
    rows: list[BudgetRow],
    data: dict[str, CadBlockData],
    register: CurrencyRegister,
) -> BudgetGroup:
    """The category of ``rows``, by subcategory when any of them has one."""
    category = _spelling(rows, data, "category")
    parts: dict[str, list[BudgetRow]] = {}
    for row in rows:
        parts.setdefault(data[row.block].subcategory.strip().casefold(), []).append(row)
    if not any(parts):
        return BudgetGroup(category, _ordered(rows, number), _sums(register, rows), number=number)
    subgroups = [
        BudgetSubgroup(
            _spelling(part, data, "subcategory"),
            _ordered(part, f"{number}.{place}"),
            _sums(register, part),
            f"{number}.{place}",
        )
        for place, (_, part) in enumerate(
            sorted(parts.items(), key=lambda pair: _name_order(pair[0])), 1
        )
    ]
    shown = [row for subgroup in subgroups for row in subgroup.rows]
    return BudgetGroup(category, shown, _sums(register, rows), subgroups, number)


def _row(block: str, data: CadBlockData, quantity: int, amount: str | None = None) -> BudgetRow:
    return BudgetRow(
        block=block,
        item=data.type.strip() or block,
        model=data.model,
        material=data.material,
        supplier=data.supplier,
        quantity=quantity,
        cost=data.cost,
        currency=data.currency,
        amount=amount,
        code=data.code.strip(),
    )


def _spelling(
    rows: list[BudgetRow],
    data: dict[str, CadBlockData],
    field: Literal["category", "subcategory"],
) -> str:
    """A category or subcategory as its rows spell it, ignoring case: as the
    first block by name spells it."""
    first = min(rows, key=lambda row: row.block.casefold())
    found = data[first.block]
    return (found.category if field == "category" else found.subcategory).strip()


def _text(amount: Decimal, decimals: int) -> str:
    return f"{amount:.{decimals}f}"


def _sums(register: CurrencyRegister, rows: list[BudgetRow]) -> dict[str, str]:
    """The amounts of ``rows``, each with a cost, summed per currency, the
    principal first, then by code."""
    sums: dict[str, Decimal] = {}
    decimals: dict[str, int] = {}
    for row in rows:
        assert row.amount is not None and row.currency is not None
        sums[row.currency] = sums.get(row.currency, Decimal(0)) + Decimal(row.amount)
        places = len(row.amount.partition(".")[2])
        decimals[row.currency] = max(decimals.get(row.currency, 0), places)
    codes = sorted(sums, key=lambda code: (code != register.principal, code))
    return {code: _text(sums[code], decimals[code]) for code in codes}


def _order(row: BudgetRow) -> tuple[str, bool, list[tuple[int, float, str]], str]:
    """Rows by type, then by code, P2 before P10 and those without one last,
    then by block name, ignoring case."""
    return (row.item.casefold(), not row.code, natural_key(row.code), row.block.casefold())


def _ordered(rows: list[BudgetRow], number: str) -> list[BudgetRow]:
    """``rows`` in order, numbered under their heading's ``number``."""
    return [
        replace(row, number=f"{number}.{place}")
        for place, row in enumerate(sorted(rows, key=_order), 1)
    ]


def _name_order(name: str) -> tuple[bool, str]:
    """Categories, and a category's subcategories, by name, ignoring case;
    the blocks without one last."""
    return (not name, name)
