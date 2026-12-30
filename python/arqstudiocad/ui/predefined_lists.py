"""The application's dropdowns (ADR 0060 D5): each one's key, its name,
where it is, what it holds and the rows it opens with, for Interface
Settings > Predefined Lists. A dropdown made anywhere has its key here; a
test finds one that has not.

Read when Interface Settings opens, never at start-up."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from functools import cache

from PySide6.QtGui import QIcon, QPalette
from PySide6.QtWidgets import QApplication

from arqstudiocad.block_table_setup import (
    COSTLESS_PLACES,
    GROUPINGS,
    ORDERS,
    costless_label,
    grouping_label,
    order_label,
)
from arqstudiocad.block_tables import TEMPLATES, template_name
from arqstudiocad.commands.draw import JUSTIFICATIONS, justification_label
from arqstudiocad.commands.views import style_titles
from arqstudiocad.core import CadApplication, CadColor, CadDocument
from arqstudiocad.currencies import DECIMAL, THOUSANDS, format_amount
from arqstudiocad.drafting import POLAR_INCREMENTS
from arqstudiocad.i18n import available_languages, current_language, language_name, tr
from arqstudiocad.plan_kinds import FIGURES, usual_kinds
from arqstudiocad.plot_styles import OURS
from arqstudiocad.renderer import renderer_settings, renderer_title
from arqstudiocad.ui.block_data_dialog import list_choices, suggestions
from arqstudiocad.ui.blocks_panel import units_name
from arqstudiocad.ui.color_books import book_names
from arqstudiocad.ui.color_picker import color_name, drawing_orders
from arqstudiocad.ui.command_icons import command_icon
from arqstudiocad.ui.currencies_dialog import FORMATS
from arqstudiocad.ui.dimension_properties import (
    ARROWS,
    angle_format_name,
    arrow_name,
    text_above_name,
)
from arqstudiocad.ui.dimension_style_editor import (
    justification_name,
    lineweight_choices,
    precision_text,
    unit_format_name,
)
from arqstudiocad.ui.font_sections import font_families
from arqstudiocad.ui.insert_table_dialog import kind_name
from arqstudiocad.ui.layers_panel import LINEWEIGHTS, lineweight_label, quick_color_choices, swatch
from arqstudiocad.ui.layout_paper import PAPERS
from arqstudiocad.ui.linetype_preview import current_text, linetype_preview
from arqstudiocad.ui.list_samples import LINE_SAMPLE, layer_sample, lineweight_sample
from arqstudiocad.ui.number_format import format_number
from arqstudiocad.ui.page_fields import margin_choices
from arqstudiocad.ui.plot_fields import area_names, paper_names, scale_names
from arqstudiocad.ui.scale_list_dialog import family_names
from arqstudiocad.ui.sheet_template_editor import window_names
from arqstudiocad.ui.subtotals_dialog import function_titles
from arqstudiocad.ui.table_format import number_formats
from arqstudiocad.ui.table_properties import alignment_name
from arqstudiocad.ui.theme import THEMES, theme_title
from arqstudiocad.ui.title_block_editor import text_kinds, thickness_names
from arqstudiocad.ui.units_dialog import INSERTION_UNITS, angle_type_names, length_type_names
from arqstudiocad.ui.viewport import LINEWEIGHT_DEFAULT_MM, LINEWEIGHTS_MM
from arqstudiocad.ui.viewport_menus import style_icon
from arqstudiocad.value_lists import FIELDS, field_name, lists_by_field

#: Where a dropdown is, for the page's filters.
RIBBON, PALETTES, DIALOGS = "ribbon", "palettes", "dialogs"
#: What a dropdown holds.
DRAWING, FIXED, RECENT, COMPUTER = "drawing", "fixed", "recent", "computer"

#: A row: its name, None a separator, and what is drawn before it.
type Row = tuple[str | None, QIcon | None]
type Rows = Callable[[CadDocument], list[Row]]


@dataclass(frozen=True)
class PredefinedList:
    """One dropdown of the application."""

    key: str
    name: str
    holds: str
    rows: Rows
    #: Its rows have a sample: a color, a line, a picture.
    samples: bool = False


@dataclass(frozen=True)
class ListGroup:
    """The dropdowns of one place."""

    title: str
    place: str
    lists: tuple[PredefinedList, ...]


def predefined_lists() -> tuple[ListGroup, ...]:
    """Every dropdown, by where it is, in the user's language."""
    ribbon, dialog = tr("Ribbon · {tab}"), tr("Dialogs · {dialog}")

    def on(tab: str, *lists: PredefinedList) -> ListGroup:
        return ListGroup(ribbon.format(tab=tab), RIBBON, lists)

    def of(title: str, *lists: PredefinedList) -> ListGroup:
        return ListGroup(dialog.format(dialog=title), DIALOGS, lists)

    one = PredefinedList
    return (
        on(
            tr("Home"),
            one("ribbon.layer", tr("Layer"), DRAWING, _layers, samples=True),
            one("ribbon.color", tr("Color"), RECENT, _colors, samples=True),
            one("ribbon.lineweight", tr("Lineweight"), FIXED, _lineweights, samples=True),
            one("ribbon.linetype", tr("Linetype"), DRAWING, _linetypes, samples=True),
        ),
        on(
            tr("Annotate"),
            one("ribbon.text_style", tr("Text style"), DRAWING, _text_styles),
            one("ribbon.text_height", tr("Text height"), RECENT, _heights),
            one("ribbon.text_justify", tr("Justification"), FIXED, _justifications),
            one("ribbon.dimension_style", tr("Dimension style"), DRAWING, _dimension_styles),
        ),
        on(
            tr("View"),
            one("ribbon.visual_style", tr("Visual style"), FIXED, _visual_styles, samples=True),
        ),
        on(
            tr("Table Editor"),
            one("ribbon.number_format", tr("Number format"), FIXED, _number_formats),
        ),
        on(
            tr("Hatch"),
            one("ribbon.hatch_color", tr("Color"), RECENT, _hatch_colors, samples=True),
            one(
                "ribbon.hatch_second_color",
                tr("Background or second color"),
                RECENT,
                _hatch_backgrounds,
                samples=True,
            ),
            one("ribbon.hatch_layer", tr("Layer"), DRAWING, _hatch_layers, samples=True),
        ),
        ListGroup(
            tr("Properties palette"),
            PALETTES,
            (
                one("properties.layer", tr("Layer"), DRAWING, _layer_names),
                one("properties.color", tr("Color"), RECENT, _colors, samples=True),
                one("properties.linetype", tr("Linetype"), DRAWING, _line_rows, samples=True),
                one("properties.lineweight", tr("Lineweight"), FIXED, _lineweight_names),
                one("properties.dimension", tr("Of a dimension"), FIXED, _arrows),
                one("properties.spline_point", tr("Point of a spline"), DRAWING, _numbers),
                one("properties.currency", tr("Currency"), DRAWING, _currencies),
                one("properties.block_value", tr("Of a block's data"), DRAWING, _of("category")),
                one("properties.hatch", tr("Of a hatch"), FIXED, _hatch_kinds),
                one("properties.hatch_pattern", tr("Pattern"), DRAWING, _patterns, samples=True),
                one("properties.hatch_gradient", tr("Figure"), FIXED, _figures, samples=True),
                one(
                    "properties.hatch_color",
                    tr("Colors of a hatch"),
                    RECENT,
                    _hatch_backgrounds,
                    samples=True,
                ),
            ),
        ),
        of(
            tr("Palette Settings"),
            one("palettes.hatch_pattern", tr("Pattern"), DRAWING, _patterns, samples=True),
            one("palettes.hatch_gradient", tr("Figure"), FIXED, _figures, samples=True),
            one("palettes.hatch_color", tr("Colors of a hatch"), RECENT, _colors, samples=True),
            one("palettes.hatch_layer", tr("Layer"), DRAWING, _hatch_layers, samples=True),
        ),
        ListGroup(
            tr("Blocks palette"),
            PALETTES,
            (one("blocks.template", tr("Template"), RECENT, _templates),),
        ),
        ListGroup(
            tr("Pop-ups"),
            DIALOGS,
            (
                one("recent_files.sort", tr("Recent Files: sort"), FIXED, _recent_orders),
                one("viewport.views", tr("Custom views"), DRAWING, _views),
            ),
        ),
        of(
            tr("Drawing Units"),
            one("units.length_type", tr("Length type"), FIXED, _length_types),
            one("units.length_precision", tr("Length precision"), FIXED, _precisions),
            one("units.angle_type", tr("Angle type"), FIXED, _angle_types),
            one("units.angle_precision", tr("Angle precision"), FIXED, _precisions),
            one("units.insertion", tr("Insertion units"), FIXED, _units),
            one("units.lighting", tr("Lighting units"), FIXED, _lighting),
        ),
        of(
            tr("Scales of the Drawing"),
            one("scale_help.family", tr("Units"), FIXED, _scale_families),
        ),
        of(
            tr("Block Definition"),
            one("block_definition.name", tr("Name"), DRAWING, _blocks),
            one("block_definition.units", tr("Block unit"), FIXED, _units),
        ),
        of(tr("Rename"), one("rename_block.name", tr("Block"), DRAWING, _blocks)),
        of(
            tr("Block Data"),
            *(one(f"block_data.{each}", field_name(each), DRAWING, _of(each)) for each in FIELDS),
            one("block_data.currency", tr("Currency"), DRAWING, _currencies),
        ),
        of(
            tr("Currencies"),
            one("currencies.thousands", tr("Thousands separator"), FIXED, _separators(THOUSANDS)),
            one("currencies.decimal", tr("Decimal separator"), FIXED, _separators(DECIMAL)),
            one("currencies.format", tr("Format"), FIXED, _formats),
        ),
        of(
            tr("Linetype Manager"),
            one("linetypes.filter", tr("Filter"), FIXED, _linetype_filters),
        ),
        of(
            tr("Text Styles"),
            one("text_styles.filter", tr("Filter"), FIXED, _style_filters),
            one("text_styles.font", tr("Font"), COMPUTER, _fonts),
        ),
        of(
            tr("Dimension Style Manager"),
            one("dimension_styles.filter", tr("Filter"), FIXED, _style_filters),
            one("dimension_styles.start_with", tr("Start with"), DRAWING, _dimension_names),
        ),
        of(
            tr("Modify Dimension Style"),
            one("dimension_style.color", tr("Colors"), RECENT, _colors, samples=True),
            one("dimension_style.linetype", tr("Linetypes"), DRAWING, _linetype_names),
            one("dimension_style.lineweight", tr("Lineweights"), FIXED, _style_weights),
            one("dimension_style.arrowhead", tr("Arrowheads"), FIXED, _arrows),
            one("dimension_style.text_style", tr("Text style"), DRAWING, _text_names),
            one("dimension_style.text_vertical", tr("Vertical placement"), FIXED, _vertical),
            one("dimension_style.text_horizontal", tr("Horizontal placement"), FIXED, _horizontal),
            one("dimension_style.length_format", tr("Unit format"), FIXED, _length_formats),
            one("dimension_style.angle_format", tr("Angle format"), FIXED, _angle_formats),
            one("dimension_style.precision", tr("Precision"), FIXED, _precisions),
            one("dimension_style.decimal_separator", tr("Decimal separator"), FIXED, _decimals),
        ),
        of(
            tr("Insert Table"),
            one("table.style", tr("Table style"), DRAWING, _table_styles),
            one("table.sheet", tr("Sheet"), FIXED, _table_sheets),
            one("table.template", tr("Template"), FIXED, _table_templates),
            one("table.cell_style", tr("Cell styles"), FIXED, _cell_styles),
        ),
        of(
            tr("Table Style Manager"),
            one("table_styles.filter", tr("Filter"), FIXED, _style_filters),
            one("table_styles.start_with", tr("Start with"), DRAWING, _table_styles),
        ),
        of(
            tr("Modify Table Style"),
            one("table_style.direction", tr("Table direction"), FIXED, _directions),
            one("table_style.cell_style", tr("Cell styles"), DRAWING, _cell_styles),
            one("table_style.color", tr("Colors"), RECENT, _colors, samples=True),
            one("table_style.alignment", tr("Alignment"), FIXED, _alignments),
            one("table_style.format", tr("Number format"), FIXED, _number_formats),
            one("table_style.decimals", tr("Precision"), FIXED, _precisions),
            one("table_style.type", tr("Type"), FIXED, _cell_types),
            one("table_style.text_style", tr("Text style"), DRAWING, _text_names),
            one("table_style.angle", tr("Text angle"), FIXED, _turns),
            one("table_style.lineweight", tr("Lineweights"), FIXED, _style_weights),
            one("table_style.linetype", tr("Linetypes"), DRAWING, _linetype_names),
        ),
        of(
            tr("Select color"),
            one("color.order", tr("Order"), FIXED, _color_orders),
            one("color.book", tr("Books"), FIXED, _color_books),
        ),
        of(tr("Hatch Manager"), one("hatch.gradient", tr("Figure"), FIXED, _gradients)),
        of(
            tr("Configure Block Table"),
            one("block_table.template", tr("Template"), FIXED, _table_templates),
            one("block_table.grouping", tr("Group by"), FIXED, _groupings),
            one("block_table.order", tr("Order by"), FIXED, _orders),
            one("block_table.costless", tr("Without cost"), FIXED, _costless),
            one("block_table.turn", tr("Turn"), FIXED, _turns),
            one("choose_block.category", tr("Category"), DRAWING, _of("category")),
            one("choose_block.subcategory", tr("Subcategory"), DRAWING, _of("subcategory")),
            one("choose_block.material", tr("Material"), DRAWING, _of("material")),
            one("choose_block.supplier", tr("Supplier"), DRAWING, _of("supplier")),
        ),
        of(
            tr("Subtotals"),
            one("subtotals.by", tr("At each change in"), DRAWING, _table_columns),
            one("subtotals.function", tr("Function"), FIXED, _table_functions),
        ),
        of(
            tr("Boundary Creation"),
            one("boundary.object_type", tr("Object type"), FIXED, _boundaries),
            one("boundary.set", tr("Boundary set"), FIXED, _boundary_sets),
        ),
        of(
            tr("Page Setup"),
            one("page.layout", tr("Layout"), DRAWING, _layouts),
            one("page.base", tr("From"), DRAWING, _page_setups),
            one("page.margins", tr("Margins"), FIXED, _margins),
            one("page.kind", tr("Kind of plan"), COMPUTER, _plan_kinds),
            one("plan.figures", tr("Figures"), FIXED, _plan_figures),
        ),
        of(
            tr("Plot PDF"),
            one("plot.setup", tr("Page setup"), DRAWING, _plot_setups),
            one("plot.paper", tr("Paper"), FIXED, _plot_papers),
            one("plot.table", tr("Plot style table"), COMPUTER, _plot_tables),
            one("plot.area", tr("Plot area"), FIXED, _plot_areas),
            one("plot.scale", tr("Plot scale"), FIXED, _plot_scales),
        ),
        of(
            tr("New Template"),
            one("template.base", tr("Starts as"), COMPUTER, _template_starts),
            one("template.paper", tr("Paper"), FIXED, _plot_papers),
            one("template.viewports", tr("Viewports"), FIXED, _template_viewports),
            one("template.kind", tr("Kind of plan"), COMPUTER, _plan_kinds),
            one("template.title", tr("Title block"), COMPUTER, _titles),
            one("title.base", tr("Starts as"), DRAWING, _title_starts),
            one("title.text", tr("Text"), FIXED, _title_texts),
            one("title.line", tr("Line"), FIXED, _title_lines),
        ),
        of(tr("New Plot Style Table"), one("plot.copied", tr("Table to copy"), COMPUTER, _tables)),
        of(tr("Edit Lineweights"), one("plot.width_unit", tr("Unit"), FIXED, _width_units)),
        of(
            tr("Drafting Settings"),
            one("drafting.increment", tr("Increment angle"), FIXED, _increments),
        ),
        of(
            tr("Options"),
            one("options.language", tr("Language"), FIXED, _languages),
            one("options.theme", tr("Theme"), FIXED, _themes),
            one("options.font_family", tr("Font"), COMPUTER, _interface_fonts),
            one("options.font_mode", tr("Font size"), FIXED, _font_modes),
            one("options.section_font", tr("Font of a section"), COMPUTER, _interface_fonts),
            one("options.crosshair_type", tr("Cursor type"), FIXED, _cursors),
            one("options.lineweight_default", tr("Default lineweight"), FIXED, _widths),
            one("options.layout_paper", tr("Paper of a layout without one"), FIXED, _papers),
            one("options.right_click", tr("Right click"), FIXED, _right_clicks),
            one("options.during_command", tr("Right click in a command"), FIXED, _in_command),
            one("options.card", tr("Graphics card"), COMPUTER, _cards),
            one("options.renderer", tr("Graphics API"), FIXED, _renderers),
        ),
        of(
            tr("Interface Settings"),
            one("interface.alias_sort", tr("Aliases: sort by"), FIXED, _alias_orders),
            one("interface.alias_show", tr("Aliases: show"), FIXED, _alias_filters),
            one("interface.alias_command", tr("Aliases: command"), FIXED, _commands, samples=True),
            one("interface.toolbar_tab", tr("Toolbars: ribbon tab"), FIXED, _tabs),
            one("interface.toolbar", tr("Toolbars: toolbar"), FIXED, _toolbars),
            one("custom_lists.replacement", tr("Custom Lists: value"), DRAWING, _of("category")),
            one("custom_lists.parent", tr("Custom Lists: depends on"), DRAWING, _list_names),
            one("custom_lists.belongs", tr("Custom Lists: belongs to"), DRAWING, _of("category")),
        ),
    )


@cache
def example_drawing() -> CadDocument:
    """What the lists of the drawing show while none is open."""
    document = CadApplication().create_document("")
    for name in _made_up(tr("Layer")):
        layer, _changes = document.create_layer(name)
        document.set_layer_color(layer, CadColor.from_index(layer % 7 + 1))
    return document


# The rows of each. A list with nothing in it in the drawing shows a few
# made up.


def _plain(names: Sequence[str | None]) -> list[Row]:
    return [(name, None) for name in names]


def _made_up(name: str, count: int = 12) -> list[str]:
    """``count`` names that stand for a drawing's: ``name`` 1, 2…"""
    return [f"{name} {number}" for number in range(1, count + 1)]


def _from(read: Callable[[CadDocument], Sequence[str]], name: Callable[[], str]) -> Rows:
    """The rows ``read`` gives of the drawing, or made up of ``name``."""

    def rows(document: CadDocument) -> list[Row]:
        return _plain(list(read(document)) or _made_up(name()))

    return rows


def _these(names: Callable[[], Sequence[str | None]]) -> Rows:
    """The same rows whatever the drawing."""
    return lambda _document: _plain(names())


def _layers(document: CadDocument) -> list[Row]:
    # Counting each layer's objects goes through the whole drawing.
    return [(layer.name, layer_sample(layer)) for layer in document.get_layers(count_objects=False)]


_layer_names = _from(
    lambda document: [layer.name for layer in document.get_layers(count_objects=False)],
    lambda: tr("Layer"),
)


def _colors(_document: CadDocument) -> list[Row]:
    rows: list[Row] = [
        (tr("ByLayer"), swatch(CadColor.by_layer())),
        (tr("ByBlock"), swatch(CadColor.by_block())),
    ]
    rows += [(color_name(color), swatch(color)) for color in quick_color_choices()]
    return [*rows, (tr("More colors…"), None)]


def _hatch_colors(document: CadDocument) -> list[Row]:
    return [(tr("Current color"), swatch(document.current_color)), *_colors(document)]


def _hatch_backgrounds(_document: CadDocument) -> list[Row]:
    rows: list[Row] = [(color_name(color), swatch(color)) for color in quick_color_choices()]
    return [(tr("None"), None), *rows, (tr("More colors…"), None)]


def _gradients(_document: CadDocument) -> list[Row]:
    # Not at start-up: with the patterns.
    from arqstudiocad.ui.pattern_texts import gradient_names

    return [(name, None) for name in gradient_names().values()]


def _patterns(_document: CadDocument) -> list[Row]:
    from arqstudiocad.hatch_patterns import bundled_patterns
    from arqstudiocad.ui.hatch_properties import pattern_choices

    offered = [(pattern.group, pattern) for pattern in bundled_patterns()]
    return [(choice.label, choice.icon) for choice in pattern_choices(None, lambda: offered)]


def _figures(_document: CadDocument) -> list[Row]:
    from arqstudiocad.hatch_settings import HatchSettings
    from arqstudiocad.ui.hatch_properties import gradient_choices

    return [(choice.label, choice.icon) for choice in gradient_choices(HatchSettings().colors)]


def _hatch_kinds(_document: CadDocument) -> list[Row]:
    from arqstudiocad.ui.hatch_properties import kind_names

    return [(name, None) for name in kind_names().values()]


def _hatch_layers(document: CadDocument) -> list[Row]:
    layers = document.get_layers(count_objects=False)
    return [(tr("Current layer"), None), *((layer.name, swatch(layer.color)) for layer in layers)]


def _weight_name(value: str) -> str:
    return {"ByLayer": tr("ByLayer"), "ByBlock": tr("ByBlock")}.get(value, lineweight_label(value))


def _lineweights(_document: CadDocument) -> list[Row]:
    values = ("ByLayer", "ByBlock", *LINEWEIGHTS)
    rows: list[Row] = [
        (_weight_name(value), lineweight_sample(value, LINEWEIGHT_DEFAULT_MM)) for value in values
    ]
    return [*rows, (tr("Lineweight Settings…"), None)]


_lineweight_names = _these(
    lambda: [_weight_name(value) for value in ("ByLayer", "ByBlock", *LINEWEIGHTS)]
)


def _line_rows(document: CadDocument) -> list[Row]:
    patterns = {
        name.casefold(): (tuple(pattern), tuple(items))
        for name, _description, pattern, items in document.get_linetype_definition_details()
    }
    return [
        (
            current_text(name),
            linetype_preview(*patterns.get(name.casefold(), ((), ())), LINE_SAMPLE.width()),
        )
        for name in ("ByLayer", "ByBlock", *document.get_linetypes())
    ]


def _linetypes(document: CadDocument) -> list[Row]:
    return [*_line_rows(document), (tr("Other…"), None)]


def _linetype_names(document: CadDocument) -> list[Row]:
    return [(name, None) for name, _icon in _line_rows(document)]


_text_names = _from(lambda document: document.text_styles(), lambda: tr("Style"))
_dimension_names = _from(lambda document: document.dimension_styles(), lambda: tr("Style"))
_table_styles = _from(lambda document: document.table_styles(), lambda: tr("Style"))
_table_sheets = _these(lambda: [f"{tr('Sheet')} {number}" for number in range(1, 4)])
_table_templates = _these(lambda: [template_name(each) for each in TEMPLATES])
_groupings = _these(lambda: [grouping_label(each) for each in GROUPINGS])
_orders = _these(lambda: [order_label(each) for each in ORDERS])
_costless = _these(lambda: [costless_label(each) for each in COSTLESS_PLACES])
_turns = _these(lambda: [f"{90 * quarters}°" for quarters in range(4)])
_table_columns = _these(lambda: [tr("Column {name}", name=name) for name in "ABC"])
_table_functions = _these(lambda: list(function_titles().values()))
_blocks = _from(lambda document: document.block_names, lambda: tr("Block"))


def _text_styles(document: CadDocument) -> list[Row]:
    return [*_text_names(document), (None, None), (tr("Text Styles…"), None)]


def _dimension_styles(document: CadDocument) -> list[Row]:
    return [*_dimension_names(document), (None, None), (tr("Manage Dimension Styles…"), None)]


def _of(field: str) -> Rows:
    """The rows of a block data's field: its list's, else the drawing's."""

    def values(document: CadDocument) -> list[str]:
        own = lists_by_field(document).get(field)
        if own is not None:
            return [value for _label, value in list_choices(own) if value]
        return suggestions(document, field)

    return _from(values, lambda: tr("Value"))


_list_names = _from(
    lambda document: [each.name for each in document.value_lists], lambda: tr("List")
)


def _layouts(document: CadDocument) -> list[Row]:
    return _plain([each.name for each in document.layouts])


def _plot_setups(document: CadDocument) -> list[Row]:
    return _plain([tr("<None>"), *(each.name for each in document.page_setups)])


def _page_setups(document: CadDocument) -> list[Row]:
    names = [each.name for each in document.page_setups]
    return _plain(names or _made_up(tr("Page setup"), 2))


def _views(document: CadDocument) -> list[Row]:
    return _plain([tr("Not saved"), *(document.named_views() or _made_up(tr("View"), 4))])


def _number_formats(_document: CadDocument) -> list[Row]:
    return [(name, None) for name, _format in number_formats()]


def _currencies(document: CadDocument) -> list[Row]:
    return _plain(
        [
            f"{currency.code} ({currency.symbol})" if currency.symbol else currency.code
            for currency in document.currencies[0]
            if currency.is_active
        ]
    )


def _visual_styles(_document: CadDocument) -> list[Row]:
    return [(title, style_icon(style)) for style, title in style_titles().items()]


_heights = _these(lambda: [format_number(height) for height in (2.5, 0.2, 0.25, 0.5, 5.0, 10.0)])
_justifications = _these(lambda: [justification_label(key) for key in JUSTIFICATIONS])
_arrows = _these(lambda: [arrow_name(name) for name in ARROWS])
_numbers = _these(lambda: [str(number) for number in range(1, 13)])
_templates = _these(lambda: [tr("Sample template"), *(f"{n}.dwg" for n in _made_up(tr("Plan"), 3))])
_recent_orders = _these(lambda: [tr("By last use"), tr("By name"), tr("By type")])
_length_types = _these(lambda: list(length_type_names().values()))
_angle_types = _these(lambda: list(angle_type_names().values()))
_precisions = _these(lambda: [precision_text(decimals) for decimals in range(9)])
_units = _these(lambda: [units_name(code) for code in INSERTION_UNITS])
_scale_families = _these(lambda: list(family_names().values()))
_lighting = _these(lambda: [tr("International"), tr("American")])
_formats = _these(lambda: [tr("General"), *(format_amount("1250.50", *pair) for pair in FORMATS)])
_linetype_filters = _these(lambda: [tr("Show all linetypes"), tr("Show all used linetypes")])
_color_orders = _these(lambda: list(drawing_orders().values()))
_color_books = _these(lambda: list(book_names().values()))
_style_filters = _these(lambda: [tr("All styles"), tr("Styles in use")])
_fonts = _these(font_families)
_interface_fonts = _these(lambda: [tr("Default (the system's)"), *font_families()])
_style_weights = _these(lambda: [name for name, _value in lineweight_choices()])
_vertical = _these(lambda: [text_above_name(place) for place in range(5)])
_horizontal = _these(lambda: [justification_name(place) for place in range(5)])
_length_formats = _these(lambda: [unit_format_name(value) for value in range(1, 7)])
_angle_formats = _these(lambda: [angle_format_name(value) for value in range(4)])
_decimals = _these(lambda: [tr("'.' (Period)"), tr("',' (Comma)"), tr("' ' (Space)")])
_cell_styles = _these(lambda: [kind_name("title"), kind_name("header"), kind_name("data")])
_directions = _these(lambda: [tr("Downwards"), tr("Upwards")])
_alignments = _these(lambda: [alignment_name(place) for place in range(1, 10)])
_cell_types = _these(lambda: [tr("Data"), tr("Labels")])
_boundaries = _these(lambda: [tr("Polyline"), tr("Region")])
_boundary_sets = _these(lambda: [tr("Current viewport"), tr("Existing set")])
_increments = _these(lambda: [format_number(degrees) for degrees in POLAR_INCREMENTS])
_languages = _these(
    lambda: [tr("System language"), *(language.name for language in available_languages())]
)
_themes = _these(lambda: [theme_title(theme) for theme in THEMES])
_font_modes = _these(lambda: [tr("Automatic, by the monitor"), tr("Chosen by me")])
_cursors = _these(lambda: [tr("Crosshair"), tr("Arrow"), tr("Small cross")])
_widths = _these(lambda: [f"{mm:.2f} mm" for mm in LINEWEIGHTS_MM])
_papers = _these(lambda: list(PAPERS))
_margins = _these(margin_choices)
_plot_papers = _these(paper_names)
_plot_tables = _these(lambda: [tr("None: the drawing's colors"), *OURS])
_tables = _these(lambda: list(OURS))
_template_starts = _these(
    lambda: [tr("This sheet: {name}", name=tr("Layout")), tr("Nothing"), tr("My sheet")]
)
_template_viewports = _these(window_names)
_plan_kinds = _these(lambda: [tr("No kind"), *(each.name for each in usual_kinds())])
_title_texts = _these(text_kinds)
_title_lines = _these(thickness_names)
_titles = _these(lambda: [tr("None"), tr("My title block")])
_title_starts = _these(lambda: [tr("Nothing"), tr("My title block")])
_plan_figures = _these(lambda: [str(each) for each in FIGURES])
_width_units = _these(lambda: [tr("mm"), tr("inches")])
_plot_areas = _these(lambda: list(area_names().values()))
_plot_scales = _these(scale_names)
_right_clicks = _these(lambda: [tr("Show the context menu"), tr("Repeat the last command")])
_in_command = _these(
    lambda: [
        tr("Acts as Enter"),
        tr("Shortcut menu: always enabled"),
        tr("Shortcut menu: enabled when command options are present"),
    ]
)
_cards = _these(lambda: [tr("Automatic"), tr("CPU (no graphics card)")])
_renderers = _these(
    lambda: [tr("Automatic"), *(renderer_title(name) for name in renderer_settings()[2:])]
)
_alias_orders = _these(lambda: [tr("Alias"), tr("Command")])


def _alias_filters(_document: CadDocument) -> list[Row]:
    languages = dict.fromkeys(("en", current_language()))
    return _plain(
        [
            tr("All aliases"),
            *(language_name(code) for code in languages),
            tr("User"),
            tr("Turned off"),
            tr("Commands without an alias"),
        ]
    )


def _commands(_document: CadDocument) -> list[Row]:
    dark = QApplication.palette().color(QPalette.ColorRole.Window).lightness() < 128
    return [(name, command_icon(name, "dark" if dark else "light")) for name in _SOME_COMMANDS]


_SOME_COMMANDS = (
    *("ARC", "CIRCLE", "COPY", "ELLIPSE", "ERASE", "EXTEND", "FILLET", "LINE", "MIRROR"),
    *("MOVE", "OFFSET", "PLINE", "RECTANG", "ROTATE", "SCALE", "TRIM"),
)
_tabs = _these(lambda: [tr("Home"), tr("Insert"), tr("Annotate"), tr("View"), tr("Manage")])
_toolbars = _these(
    lambda: [tr("Quick Access Toolbar"), tr("Standard"), tr("Draw"), tr("Modify"), tr("Layers")]
)


def _separators(separators: Sequence[str]) -> Rows:
    def names() -> list[str]:
        each = {",": tr("Comma (,)"), ".": tr("Point (.)"), " ": tr("Space")}
        return [each[separator] for separator in separators]

    return _these(names)
