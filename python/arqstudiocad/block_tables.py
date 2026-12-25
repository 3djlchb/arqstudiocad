"""Tables made from the drawing's blocks (ADR 0069 D9): the templates that
Insert Table offers, in the language in use, and what a cell of one of them
comes from. The core lays the table and keeps it up to date."""

from typing import Literal, get_args

from arqstudiocad.core import CadBlockTable
from arqstudiocad.i18n import command_display_name, tr

type Template = Literal["budget", "legend", "quantities"]
TEMPLATES: tuple[Template, ...] = get_args(Template.__value__)

#: The height of the text the widths below are for, in the same units: the
#: core has them in heights of the table's text.
TEXT = 4.5
#: How wide each field's column is, and how high the pictures' rows are.
WIDTHS = {
    "number": 16.0,
    "item": 22.0,
    "picture": 30.0,
    "code": 26.0,
    "type": 72.0,
    "model": 28.0,
    "material": 34.0,
    "supplier": 58.0,
    "unit": 18.0,
    "quantity": 23.0,
    "cost": 40.0,
    "amount": 47.0,
}
PICTURE, LEGEND_PICTURE = 14.0, 18.0


def template_name(template: Template) -> str:
    """A template as the interface names it."""
    names = {
        "budget": tr("Budget"),
        "legend": tr("Legend"),
        "quantities": tr("Quantities"),
    }
    return names[template]


def heading(field: str) -> str:
    """What a field's column says over it."""
    return {
        "number": tr("Serial"),
        "item": tr("No."),
        "picture": tr("Block"),
        "code": tr("Code"),
        "type": tr("Item"),
        "model": tr("Model"),
        "material": tr("Material"),
        "supplier": tr("Supplier"),
        "unit": tr("Un."),
        "quantity": tr("Qty."),
        "cost": tr("Un. cost"),
        "amount": tr("Amount"),
    }[field]


def datum_words() -> dict[str, str]:
    """What the formulas call a block's data (BLOCK.DATA, ADR 0069 D10), in
    the user's language, by the words a drawing keeps."""
    return {
        "Name": tr("Name"),
        "Code": tr("Code"),
        "Type": tr("Type"),
        "Category": tr("Category"),
        "Subcategory": tr("Subcategory"),
        "Model": tr("Model"),
        "Material": tr("Material"),
        "Supplier": tr("Supplier"),
        "Cost": tr("Cost"),
    }


def labels() -> dict[str, str]:
    """The words the table writes, which it keeps in this language."""
    return {
        "subtotal": tr("Subtotal"),
        "total": tr("Total"),
        "each": tr("each"),
        "no_cost": tr("Without cost"),
        "no_category": tr("No category"),
        "no_subcategory": tr("No subcategory"),
        "no_material": tr("No material"),
        "no_supplier": tr("No supplier"),
    }


def _columns(*fields: str) -> list[tuple[str, str, float]]:
    return [(field, heading(field), WIDTHS[field] / TEXT) for field in fields]


def template_table(template: Template) -> CadBlockTable:
    """How the table of ``template`` is made."""
    if template == "legend":
        return CadBlockTable(
            tr("Legend"),
            [
                ("picture", tr("Symbol"), 40.0 / TEXT),
                ("type", tr("Description"), 100.0 / TEXT),
            ],
            grouping="none",
            headings=False,
            subtotals=False,
            total=False,
            costless="with",
            picture=LEGEND_PICTURE / TEXT,
            labels=labels(),
        )
    if template == "quantities":
        fields = ("number", "picture", "code", "type", "model", "material", "unit", "quantity")
        return CadBlockTable(
            tr("Schedule of quantities"),
            _columns(*fields),
            costless="with",
            picture=PICTURE / TEXT,
            labels=labels(),
        )
    return CadBlockTable(tr("Budget"), _columns(*WIDTHS), picture=PICTURE / TEXT, labels=labels())


#: The fields that are a datum of the block, by the one that BLOCKDATA opens
#: at: what a block's reference costs is where its amount comes from.
DATA = {
    "code": "code",
    "category": "category",
    "subcategory": "subcategory",
    "type": "type",
    "model": "model",
    "material": "material",
    "supplier": "supplier",
    "cost": "cost",
    "amount": "cost",
}


def tied_message(block: str | None, field: str) -> str:
    """Where a cell that comes from the blocks has what it says from, and
    how it is changed."""
    if block is None:
        return tr(
            "This row follows the drawing's blocks: it is not written in. {command} "
            "configures the table.",
            command=command_display_name("BLOCKTABLE"),
        )
    if field == "quantity":
        return tr(
            "The quantity counts the references to {name} in model space, those "
            "inside other blocks included: it changes as they are placed or erased.",
            name=block,
        )
    if field == "name":
        return tr("This is the block's name: RENAME changes it.")
    if field in DATA:
        return tr(
            "This cell shows a datum of block {name}: a double click changes it in the block.",
            name=block,
        )
    return tr("The table writes this cell itself.")


__all__ = [
    "DATA",
    "TEMPLATES",
    "Template",
    "heading",
    "labels",
    "template_name",
    "template_table",
    "tied_message",
]
