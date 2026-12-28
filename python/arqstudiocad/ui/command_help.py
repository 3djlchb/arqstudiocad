"""What each icon's help popup says (ADR 0067 D3): its name, what it does
and its command.

An icon is known by its key: its command (``CIRCLE``), a variant
(``CIRCLE 2P``), a preset view (``view:top``), or the entry of the ribbon,
the toolbars, the navigation bar or the status bar that runs none
(``control:current_layer``, ``menu:array``, ``status:GRID``). An icon is not
finished without its text here: a test fails for one shown without it.

The texts are one or two short sentences, in the third person, that say
what the command does or makes, not how to use it. They are this project's
own words.
"""

from functools import cache
from typing import NamedTuple

from PySide6.QtGui import QAction, QKeySequence

from arqstudiocad.i18n import current_language, tr
from arqstudiocad.ui.cell_lists import BULLETS, NUMBERS

#: The property of an action that holds its key.
KEY_PROPERTY = "help_key"


class Help(NamedTuple):
    """What a popup says. ``shortcut`` and ``command`` are empty without
    one; ``note``: what the icon alone cannot say now, as why it is off."""

    name: str
    text: str
    command: str = ""
    shortcut: str = ""
    note: str = ""


def help_names() -> dict[str, str]:
    """The names that are not their action's text: of what runs no command
    of the menus, and of those whose menu gives them their context ("Linear"
    under Dimensions). Literal tr() calls, for the translation test."""
    return {
        "LAYER": tr("Layer Properties"),
        "DIMLINEAR": tr("Linear Dimension"),
        "DIMALIGNED": tr("Aligned Dimension"),
        "DIMANGULAR": tr("Angular Dimension"),
        "DIMRADIUS": tr("Radius Dimension"),
        "DIMDIAMETER": tr("Diameter Dimension"),
        "DIMBASELINE": tr("Baseline Dimension"),
        "DIMCONTINUE": tr("Continued Dimension"),
        "-VPORTS J": tr("Join Viewports"),
        "RTZOOM": tr("Zoom Realtime"),
        "navigation:home": tr("Home View"),
        "menu:array": tr("Array"),
        "menu:customize_quick_access": tr("Customize Quick Access Toolbar"),
        "STARTPAGE": tr("Start Page"),
        "control:current_layer": tr("Current layer"),
        "control:current_color": tr("Current color"),
        "control:current_linetype": tr("Current linetype"),
        "control:current_lineweight": tr("Current lineweight"),
        "control:visual_style": tr("Visual style"),
        "control:text_style": tr("Current text style"),
        "control:text_height": tr("Text height"),
        "control:text_justify": tr("Justification"),
        "control:dimension_style": tr("Current dimension style"),
        "control:dimension_associative": tr("Associative dimensions"),
        "menu:table_merge": tr("Merge"),
        "menu:table_across": tr("Center Across Selection"),
        "menu:table_data": tr("Data from the Block"),
        "menu:table_insert": tr("Insert"),
        "menu:table_delete": tr("Delete"),
        "menu:table_borders": tr("Borders"),
        "control:table_text_height": tr("Text height"),
        "control:table_number_format": tr("Number format"),
        "control:column_width": tr("Column width"),
        "control:row_height": tr("Row height"),
        "table:close": tr("Close Table Editor"),
        "status:GRID": tr("Drawing Grid"),
        "status:SNAP": tr("Snap Mode"),
        "status:OSNAP": tr("Object Snaps"),
        "status:OTRACK": tr("Object Snap Tracking"),
        "status:POLAR": tr("Polar Tracking"),
        "status:ORTHO": tr("Orthogonal Mode"),
        "status:ISODRAFT": tr("Isometric Drafting"),
        "status:DYN": tr("Dynamic Input"),
        "status:LWT": tr("Lineweight"),
        "status:SPACE": tr("Paper or Model"),
        "status:UNITS": tr("Drawing Units"),
        "status:ANNOSCALE": tr("Annotation Scale"),
        "status:ANNOALL": tr("All Annotations"),
        "status:ANNOAUTO": tr("Scales Added Automatically"),
        "viewport:nearest": tr("Nearest Scale"),
        "control:viewport_scale": tr("Viewport scale"),
        "menu:viewports": tr("Multiple Viewports"),
        "status:TRANSPARENCY": tr("Transparency"),
    }


def help_texts() -> dict[str, str]:
    """What each icon does, by key, in the interface language."""
    return {
        "NEW": tr("Creates a blank drawing."),
        "OPEN": tr("Opens an existing drawing, DWG or DXF."),
        "menu:recent_files": tr("Shows the last drawings used, to open them again."),
        "SAVE": tr("Saves the current drawing to its file."),
        "SAVEAS": tr("Saves a copy of the drawing under another name, folder or version."),
        "CLOSE": tr("Closes the current drawing, asking first if it has unsaved changes."),
        "PLOT": tr(
            "Makes a PDF of the layout: its paper, its plot styles, its scale and its place, "
            "beside a view of how it comes out."
        ),
        "PREVIEW": tr("Shows the layout large, as it will be plotted, and plots it from there."),
        "PUBLISH": tr(
            "Makes a PDF of all the layouts, or of those you tick: one file, or one each."
        ),
        "UNDO": tr("Reverses the last action."),
        "REDO": tr("Restores the last action undone."),
        "LINE": tr(
            "Creates straight line segments, one after another. Each segment is a separate object."
        ),
        "PLINE": tr("Creates a single object made of connected line and arc segments."),
        "CIRCLE": tr("Creates a circle from its center and its radius or diameter."),
        "CIRCLE 2P": tr("Creates a circle from the two ends of its diameter."),
        "CIRCLE 3P": tr("Creates a circle through three points."),
        "ARC": tr("Creates an arc through three points."),
        "ARC C": tr("Creates an arc from its center, start point and endpoint."),
        "RECTANG": tr("Creates a rectangular polyline from two opposite corners."),
        "ELLIPSE": tr("Creates an ellipse or an elliptical arc from its axes."),
        "SPLINE": tr("Creates a smooth curve through or near the points given."),
        "POINT": tr("Creates a point object."),
        "MULTIPLE": tr("Repeats a command until Esc is pressed."),
        "MULTIPLE POINT": tr("Creates several point objects in a row, until Esc is pressed."),
        "PTYPE": tr("Sets the look and the size of point objects."),
        "DIVIDE": tr("Places points or blocks that split an object into equal parts."),
        "MEASURE": tr("Places points or blocks along an object at intervals of a given length."),
        "REGION": tr("Turns closed outlines into a flat area that can take part in operations."),
        "BOUNDARY": tr(
            "Creates a closed polyline or a region round the area where a point is picked."
        ),
        "MOVE": tr("Moves the objects a given distance in a given direction."),
        "COPY": tr("Copies the objects a given distance in a given direction."),
        "STRETCH": tr(
            "Stretches the objects the selection window crosses and moves those inside it."
        ),
        "ROTATE": tr("Turns the objects around a base point."),
        "MIRROR": tr("Creates a reflected copy of the objects across a line."),
        "SCALE": tr("Enlarges or reduces the objects, keeping their proportions."),
        "TRIM": tr("Cuts the objects back to the edges other objects form."),
        "EXTEND": tr("Lengthens the objects up to the edges other objects form."),
        "FILLET": tr("Joins two objects with a tangent arc of a given radius."),
        "CHAMFER": tr("Joins two objects with a straight cut at the corner."),
        "menu:array": tr(
            "Arranges copies of the objects in rows and columns, in a circle or along a curve."
        ),
        "ARRAYRECT": tr("Arranges copies of the objects in rows and columns."),
        "ARRAYPOLAR": tr("Arranges copies of the objects in a circle around a center."),
        "ARRAYPATH": tr("Arranges copies of the objects along a curve."),
        "ERASE": tr("Removes the selected objects from the drawing."),
        "EXPLODE": tr(
            "Separates a compound object, such as a block or a polyline, into its parts."
        ),
        "OFFSET": tr(
            "Creates parallel lines, concentric circles and parallel curves at a given distance."
        ),
        "BREAK": tr("Splits an object in two, or removes the part between two points."),
        "JOIN": tr("Joins objects that meet at their ends into a single object."),
        "TABLE": tr("Creates a table of so many columns and rows, at a point or in a window."),
        "MTEXT": tr("Creates a text object of one or more paragraphs within a given width."),
        "TEXT": tr("Creates one or more lines of text; each line is a separate object."),
        "STYLE": tr("Creates, changes and sets the text styles: font, height and width."),
        "control:text_style": tr("Sets the style new texts take."),
        "control:text_height": tr("Sets the height of new texts."),
        "control:text_justify": tr("Sets the point new multiline texts are aligned from."),
        "DIMLINEAR": tr("Measures the horizontal or vertical distance between two points."),
        "DIMALIGNED": tr(
            "Measures the true distance between two points, parallel to the line joining them."
        ),
        "DIMANGULAR": tr(
            "Measures the angle between two lines, of an arc, or formed by three points."
        ),
        "DIMRADIUS": tr("Measures the radius of a circle or an arc."),
        "DIMDIAMETER": tr("Measures the diameter of a circle or an arc."),
        "DIMBASELINE": tr(
            "Creates dimensions that all start from the same line as the previous one."
        ),
        "DIMCONTINUE": tr(
            "Creates a dimension that starts where the last one ends, on the same line."
        ),
        "DIMCENTER": tr("Marks the center of a circle or an arc."),
        "DIMSTYLE": tr("Creates, changes and sets the dimension styles."),
        "TABLESTYLE": tr("Creates, changes and sets the table styles."),
        "HATCH": tr("Fills closed areas with a pattern, a gradient or a solid color."),
        "GRADIENT": tr("Fills closed areas going from one color to another."),
        "HATCHEDIT": tr("Changes a hatch: its fill, colors, layer, origin, islands and boundary."),
        "HATCHPATTERNS": tr("Shows the hatches' colors, gradients and patterns, and keeps yours."),
        "control:dimension_style": tr("Sets the style new dimensions take."),
        "control:dimension_associative": tr(
            "Makes new dimensions update when the objects they measure change."
        ),
        "LAYER": tr(
            "Manages the drawing's layers and their properties: color, linetype, "
            "lineweight and visibility."
        ),
        "LAYOFF": tr("Turns off the layer of each object you pick."),
        "LAYISO": tr("Turns off every layer but those of the selected objects."),
        "LAYUNISO": tr("Turns on again the layers Layer Isolate turned off."),
        "LAYFRZ": tr("Freezes the layer of each object you pick."),
        "LAYLCK": tr("Locks the layer of the object you pick: it shows but cannot be edited."),
        "LAYULK": tr("Unlocks the layer of the object you pick."),
        "LAYMCUR": tr("Makes the layer of the object you pick the current one."),
        "LAYMCH": tr("Moves the selected objects to the layer of another object."),
        "LAYCUR": tr("Moves the selected objects to the current layer."),
        "LAYON": tr("Turns on every layer of the drawing."),
        "LAYTHW": tr("Thaws every frozen layer of the drawing."),
        "control:current_layer": tr("Sets the layer of new objects, or of the selected ones."),
        "INSERT": tr("Places a block or a whole drawing in the drawing."),
        "BLOCK": tr("Creates a block from the selected objects."),
        "BEDIT": tr("Opens a block's definition in the block editor."),
        "BSAVE": tr("Saves the changes to the current block definition."),
        "BCLOSE": tr("Closes the editor and returns to the drawing."),
        "MATCHPROP": tr("Applies the properties of one object to other objects."),
        "control:current_color": tr("Sets the color of new objects, or of the selected ones."),
        "control:current_linetype": tr(
            "Sets the linetype of new objects, or of the selected ones."
        ),
        "control:current_lineweight": tr(
            "Sets the lineweight of new objects, or of the selected ones."
        ),
        "LINETYPE": tr("Loads linetypes and sets the current one."),
        "BOX": tr("Creates a box-shaped solid."),
        "WEDGE": tr("Creates a wedge-shaped solid, with a sloping face."),
        "CYLINDER": tr("Creates a solid cylinder from its base and its height."),
        "CONE": tr("Creates a solid cone, pointed or cut off."),
        "SPHERE": tr("Creates a solid sphere from its center and its radius."),
        "TORUS": tr("Creates a ring-shaped solid."),
        "EXTRUDE": tr("Creates a solid by giving height to a closed outline."),
        "REVOLVE": tr("Creates a solid by turning an outline around an axis."),
        "UNION": tr("Combines several solids into one."),
        "SUBTRACT": tr("Takes some solids away from others."),
        "INTERSECT": tr("Creates a solid from the volume several solids share."),
        "MASSPROP": tr(
            "Computes the volume, the center of gravity and the moments of inertia of solids."
        ),
        "PAN": tr("Moves the view without changing its scale."),
        "ZOOM": tr("Enlarges or reduces the view of the drawing."),
        "RTZOOM": tr("Enlarges or reduces the view as the cursor is dragged."),
        "3DORBIT": tr("Turns the view around the model in 3D."),
        "navigation:home": tr("Shows the whole drawing in the SW isometric view."),
        "-VIEW": tr("Turns the model to an orthographic or isometric view."),
        "view:top": tr("Shows the model from above."),
        "view:bottom": tr("Shows the model from below."),
        "view:left": tr("Shows the model from the left."),
        "view:right": tr("Shows the model from the right."),
        "view:front": tr("Shows the model from the front."),
        "view:back": tr("Shows the model from behind."),
        "view:swiso": tr("Shows the model in isometric from the southwest."),
        "view:seiso": tr("Shows the model in isometric from the southeast."),
        "view:neiso": tr("Shows the model in isometric from the northeast."),
        "view:nwiso": tr("Shows the model in isometric from the northwest."),
        "-VPORTS": tr("Splits model space into several viewports, each with its own view."),
        "-VPORTS J": tr("Combines two adjacent viewports into one."),
        "LAYOUTNEW": tr(
            "Makes a layout at once, on the paper of the options, with a viewport of the whole "
            "model at the largest scale that fits."
        ),
        "LAYOUT T": tr(
            "Brings layouts of another drawing or template, chosen by their picture: their paper, "
            "their viewports and what is drawn on them."
        ),
        "PAGESETUP": tr(
            "Sets the paper of the layouts and how they are plotted, each its own or in page "
            "setups that several layouts use."
        ),
        "ASPLOTTED": tr(
            "Shows the layout as it will be plotted, with the colors and widths of its plot "
            "styles, while you work on it."
        ),
        "STYLESMANAGER": tr(
            "Keeps the plot style tables: makes, edits, renames and removes them, brings in "
            ".ctb files, and gives one to the layouts."
        ),
        "MVIEW": tr(
            "Makes a viewport on the layout, by two corners. It shows the whole model at the "
            "largest scale that fits, and is locked."
        ),
        "MVIEW NE": tr(
            "Frame what you want of the model, press Enter, and place it on the layout at a scale."
        ),
        "MVIEW P": tr(
            "Makes a viewport inside an outline you draw, of lines and arcs. Enter closes it."
        ),
        "MVIEW O": tr(
            "Makes a viewport inside a closed object of the layout, such as a circle or a "
            "polyline. They move together from then on."
        ),
        "MVIEW F": tr("Makes one viewport, as large as the printer reaches."),
        "MVIEW 2": tr("Makes two viewports in a rectangle, side by side or one over the other."),
        "MVIEW 3": tr("Makes three viewports in a rectangle, one of them larger."),
        "MVIEW 4": tr("Makes four equal viewports in a rectangle."),
        "menu:viewports": tr("Makes several viewports at once on the layout."),
        "VPSCALE": tr("Sets the scale of the selected viewports, a usual one or any other."),
        "VPMAX": tr("Fills the window with a viewport, to work in the model through it."),
        "VPMIN": tr("Goes back to the layout; the viewport keeps its scale and its center."),
        "control:viewport_scale": tr(
            "The scale of the selected viewport. Choose one, or type it: 1:75, or a factor. "
            "It locks the view."
        ),
        "viewport:content": tr(
            "Shows or hides what the selected viewport has; the viewport stays on the layout."
        ),
        "viewport:lock": tr(
            "Locks what the viewport shows, so that the wheel zooms the sheet and its scale does "
            "not change, or unlocks it."
        ),
        "viewport:maximize": tr(
            "Fills the window with the viewport, to work in the model, or goes back to the layout."
        ),
        "control:visual_style": tr("Sets how the edges and faces of the model are shown."),
        "PALETTES": tr("Shows or hides the palettes."),
        "PROPERTIES": tr("Shows and changes the properties of the selected objects."),
        "BLOCKSPALETTE": tr("Shows the drawing's blocks, to insert them."),
        "BUDGET": tr("Shows the project's budget."),
        "CUI": tr("Customizes the ribbon, the toolbars, the aliases and the lists."),
        "RIBBONTABS": tr("Changes the order of the ribbon's tabs."),
        "ALIASEDIT": tr("Creates and changes the short names of commands."),
        "TOOLBAR": tr("Shows, hides and customizes the toolbars."),
        "UNITS": tr("Sets the format and the precision of lengths and angles."),
        "SCALELISTEDIT": tr("Adds, changes and removes the scales the drawing offers."),
        "OBJECTSCALE": tr("Shows and changes the scales of the selected annotations."),
        "AIOBJECTSCALEADD": tr(
            "Gives the selected annotations the current scale: they show at it, with its size."
        ),
        "AIOBJECTSCALEREMOVE": tr("Takes the current scale from the selected annotations."),
        "ANNORESET": tr(
            "Puts the selected annotations, at all their scales, where they are at the current one."
        ),
        "RENAME": tr("Renames layers, blocks, styles and other named items."),
        "PURGE": tr("Removes the items the drawing does not use, such as layers and blocks."),
        "OPTIONS": tr("Customizes the program's preferences."),
        "DSETTINGS": tr("Sets up the grid, the snap, tracking, object snaps and Dynamic Input."),
        "DISTANCE": tr("Measures the distance and the angle between two points."),
        "IDPOINT": tr("Shows the coordinates of a point."),
        # The Table Editor tab (ADR 0069 D5) and the formula bar.
        "table:paste": tr("Puts what was copied here, from a spreadsheet too."),
        "table:cut": tr("Takes out what the cells say and keeps it to be pasted."),
        "table:copy": tr("Keeps the cells to be pasted, in a spreadsheet too."),
        "table:format_painter": tr(
            "Takes the format of this cell. The next ones you select are given it."
        ),
        "table:subtotals": tr(
            "Groups the rows by a column and puts under each group what the others add up to."
        ),
        "table:total_row": tr(
            "Puts a row at the end that adds up the columns of numbers, or takes it out."
        ),
        "table:designs": tr(
            "Opens the gallery of designs. The table shows the one you point at; a click gives it."
        ),
        "table:design_color": tr("Changes the color of the whole design."),
        "table:save_design": tr("Keeps this design in My Designs, for any drawing."),
        "table:remove_design": tr("Gives the table back the style it had before the design."),
        "table:part_header": tr("Shows the row of headers with its own fill and letters."),
        "table:part_bands": tr("Fills one data row of every two, easier to follow across."),
        "table:part_first": tr("Makes the first column stand out."),
        "table:part_total": tr(
            "Puts a row at the end that adds up the columns of numbers, or takes it out."
        ),
        "table:part_columns": tr("Fills one column of every two, easier to follow down."),
        "table:part_last": tr("Makes the last column stand out."),
        "table:sort_up": tr(
            "Sorts the rows by this column, from A to Z. With several rows selected, only those."
        ),
        "table:sort_down": tr(
            "Sorts the rows by this column, from Z to A. With several rows selected, only those."
        ),
        "table:fill_down": tr("Copies the first row selected over those below it."),
        "table:autosum": tr(
            "Adds up the numbers above, or those at the left. With several rows selected, "
            "puts the totals under them."
        ),
        "table:sum": tr("Adds up the numbers above, or those at the left."),
        "table:average": tr("Gives the average of the numbers above, or of those at the left."),
        "table:count": tr("Counts the numbers above, or those at the left."),
        "table:max": tr("Gives the greatest of the numbers above, or of those at the left."),
        "table:min": tr("Gives the least of the numbers above, or of those at the left."),
        "table:number_rows": tr(
            "Numbers the rows one after another, from this cell down or only those selected. "
            "They follow the rows added, removed or sorted."
        ),
        "table:more_functions": tr("Opens the library with every function."),
        "table:function": tr(
            "Opens the library with every function, what each does and an example."
        ),
        "table:recent": tr("The functions you used last."),
        "table:show_formulas": tr("Shows in the cells their formulas in place of their values."),
        "table:financial": tr("Loans, investments, interest and depreciation."),
        "table:logical": tr("Tests, and values that depend on them."),
        "table:text": tr("Joins, cuts and changes texts, and writes numbers as text."),
        "table:date": tr("Dates, times and working days."),
        "table:lookup": tr("Finds values in the table and numbers its rows."),
        "table:math": tr("Sums, rounding, powers and angles."),
        "table:statistical": tr("Means, counts, and the greatest and the least."),
        "table:engineering": tr("Changes units and number systems."),
        "table:information": tr("Tells what a cell holds."),
        "table:blocks": tr("Draws the drawing's blocks, and gives their data and quantities."),
        "table:block_in_cell": tr(
            "Draws a block in the cell. If the block changes in the drawing, it changes here."
        ),
        "menu:table_data": tr(
            "Writes in the cell a datum of its row's block: type, material, cost or quantity."
        ),
        "table:data_name": tr("The name of the row's block."),
        "table:data_code": tr("The code of the row's block."),
        "table:data_type": tr("What the row's block is."),
        "table:data_category": tr("The category of the row's block."),
        "table:data_subcategory": tr("The subcategory of the row's block."),
        "table:data_model": tr("The model of the row's block."),
        "table:data_material": tr("The material of the row's block."),
        "table:data_supplier": tr("The supplier of the row's block."),
        "table:data_cost": tr("The cost of the row's block."),
        "table:data_quantity": tr("How many of the row's block the drawing has."),
        "table:configure": tr(
            "The fields, rows and pictures of this table made from the drawing's blocks."
        ),
        "table:top": tr("Moves the text to the top of the cells."),
        "table:middle": tr("Centers the text between the top and the bottom of the cells."),
        "table:bottom": tr("Moves the text to the bottom of the cells."),
        "table:left": tr("Moves the text to the left of the cells."),
        "table:center": tr("Centers the text across the cells."),
        "table:right": tr("Moves the text to the right of the cells."),
        "control:table_text_height": tr("The height of the cells' text, in drawing units."),
        "table:grow_text": tr("Makes the cells' text about a tenth higher."),
        "table:shrink_text": tr("Makes the cells' text about a tenth lower."),
        "table:text_color": tr("Changes the color of the cells' text."),
        "table:fill": tr("Changes the background of the cells."),
        "menu:table_borders": tr("Shows or hides the lines of the cells."),
        "table:borders_all": tr("Shows every line of the selected cells."),
        "table:borders_outer": tr("Shows the lines around the selected cells."),
        "table:borders_inner": tr("Shows the lines between the selected cells."),
        "table:borders_top": tr("Shows the line above the selected cells."),
        "table:borders_bottom": tr("Shows the line below the selected cells."),
        "table:borders_none": tr("Hides every line of the selected cells."),
        "table:borders_style": tr("Leaves the lines as the table style has them."),
        "table:clear_format": tr(
            "Leaves the cells as the table style has them and keeps what they say."
        ),
        "table:bold": tr("Makes the text of the cells bold, or not."),
        "table:italic": tr("Makes the text of the cells italic, or not."),
        "table:underline": tr("Underlines the text of the cells, or not."),
        "control:table_number_format": tr(
            "How the cells show their numbers: with commas, as money, a percent or meters."
        ),
        "table:currency": tr("Shows the numbers as money, with commas and two decimals."),
        "table:percent": tr("Shows the numbers multiplied by a hundred, with a % sign."),
        "table:thousands": tr("Puts a comma in the thousands, or takes it out."),
        "table:more_decimals": tr("Shows one more decimal."),
        "table:fewer_decimals": tr("Shows one decimal less. The number stays as it was typed."),
        "table:wrap": tr(
            "Sets a long text in several lines, or in one that goes over the empty cells beside it."
        ),
        "table:stack": tr("Sets the letters of the text one under another."),
        "table:flat": tr("Sets the text level again."),
        "table:turn_up": tr("Turns the text to be read from the bottom up."),
        "table:turn_down": tr("Turns the text to be read from the top down."),
        "menu:table_across": tr(
            "Centers a text over the empty cells beside it or below it, without merging them."
        ),
        "table:across_row": tr(
            "Centers each text over the empty cells at its right. Select several columns."
        ),
        "table:across_column": tr(
            "Centers each text over the empty cells below it. Select several rows."
        ),
        "table:shrink": tr("Makes the text smaller until it fits in the cell, in one line."),
        "table:fit_rows": tr("Makes the selected rows as high as their contents."),
        "table:justify": tr(
            "Widens the spaces so that each line goes from side to side, but the last one."
        ),
        "table:bullets": tr(
            "Puts a bullet on each paragraph, or takes it off. Writing “- ” or “* ” does it too."
        ),
        "more:table:bullets": tr("Chooses the bullet."),
        "table:numbering": tr(
            "Numbers the paragraphs, on from cell to cell down a column. Writing “1. ” does it too."
        ),
        "more:table:numbering": tr("Chooses 1. 1) A. a) I. or i., and where the numbers start."),
        "table:indent_less": tr(
            "Takes the text nearer the side of the cell. While writing, an item goes up a level."
        ),
        "table:indent_more": tr(
            "Takes the text farther from the side. While writing, an item goes down a level."
        ),
        **{f"table:{name}": tr("Marks the paragraphs so.") for name in (*BULLETS, *NUMBERS)},
        "table:bullets_off": tr("Takes the bullets off."),
        "table:numbers_off": tr("Takes the numbers off."),
        "table:number_from_one": tr("Numbers the paragraphs of each cell from 1."),
        "table:number_go_on": tr("Numbers the paragraphs after those of the cells above."),
        "menu:table_merge": tr("Joins the selected cells into one, or sets them apart."),
        "table:merge_all": tr("Joins the selected cells into one. The first text is kept."),
        "table:merge_rows": tr("Joins the selected cells of each row. The first text is kept."),
        "table:merge_columns": tr(
            "Joins the selected cells of each column. The first text is kept."
        ),
        "table:unmerge": tr("Sets the merged cells apart again."),
        "menu:table_insert": tr("Adds rows or columns beside the selected cells."),
        "table:row_above": tr("Adds as many rows as are selected, above them."),
        "table:row_below": tr("Adds as many rows as are selected, below them."),
        "table:column_left": tr("Adds as many columns as are selected, at their left."),
        "table:column_right": tr("Adds as many columns as are selected, at their right."),
        "menu:table_delete": tr("Takes out the selected rows or columns."),
        "table:delete_rows": tr("Takes out the rows of the selected cells."),
        "table:delete_columns": tr("Takes out the columns of the selected cells."),
        "control:column_width": tr("The width of the selected columns, in drawing units."),
        "control:row_height": tr(
            "The height of the selected rows, in drawing units, never less than their text needs."
        ),
        "table:even_columns": tr(
            "Shares the width equally between the selected columns, or between all of them."
        ),
        "table:even_rows": tr("Gives the selected rows the same height, or all of them."),
        "table:fit": tr("Makes the selected columns and rows as large as their contents."),
        "table:group_order": tr("Changes the order of this tab's groups."),
        "table:close": tr("Leaves the table. Esc and a click outside it do too."),
        # The Hatch tab (ADR 0070 D4).
        "hatch:points": tr("Fills the closed area where you click."),
        "hatch:objects": tr("Fills whole closed objects."),
        "hatch:remove": tr("Takes an area or an island out of the hatch: click it in the drawing."),
        "hatch:recreate": tr("Draws the boundary of the hatch again, if it was erased."),
        "hatch:solid": tr("Fills with one color."),
        "hatch:gradient": tr("Fills going from one color to another."),
        "hatch:pattern": tr("Fills with repeated lines: brick, floors, wood, concrete and more."),
        "hatch:card": tr("Fills with it."),
        "hatch:up": tr("Shows the row before."),
        "hatch:down": tr("Shows the row after."),
        "hatch:more": tr("Shows all there is to fill with, by groups, and searches in it."),
        "hatch:manager": tr("Shows the hatches' colors, gradients and patterns, and keeps yours."),
        "control:hatch_color": tr(
            "The color of the pattern's lines, of the solid or of the start of the gradient."
        ),
        "control:hatch_second_color": tr(
            "The color behind the pattern, or that of the end of the gradient."
        ),
        "control:hatch_layer": tr("The layer the hatch goes to."),
        "control:hatch_transparency": tr(
            "From 0, opaque, to 90 %. Of a pattern, only its lines. Empty, the layer's."
        ),
        "control:hatch_background_transparency": tr(
            "From 0, opaque, to 90 %. The pattern's lines do not change. Empty, the same as them."
        ),
        "control:hatch_angle": tr("Turns the pattern or the gradient, in degrees."),
        "control:hatch_scale": tr(
            "Makes the pattern larger or smaller. One of real size keeps that of the thing itself."
        ),
        "hatch:origin": tr("The point of the drawing where the pattern starts: click it."),
        "hatch:origin_tl": tr("The pattern starts at that corner of what is filled."),
        "hatch:origin_tr": tr("The pattern starts at that corner of what is filled."),
        "hatch:origin_bl": tr("The pattern starts at that corner of what is filled."),
        "hatch:origin_br": tr("The pattern starts at that corner of what is filled."),
        "hatch:origin_c": tr("The pattern starts at the center of what is filled."),
        "hatch:origin_drawing": tr("The pattern starts at 0,0, the same in every area."),
        "hatch:centered": tr("Centers the gradient. If not, the light comes from the top left."),
        "hatch:normal": tr("Fills, skips the islands, and fills again what is inside them."),
        "hatch:outer": tr(
            "Fills up to the first islands and leaves empty all that is inside them."
        ),
        "hatch:ignore": tr("Fills the whole area, and what is inside it too."),
        "hatch:texts": tr("Leaves clear the box around each text."),
        "hatch:island": tr(
            "Click an island in the drawing to fill it, or to leave it empty again."
        ),
        "hatch:marks": tr(
            "Tints blue what will be left empty. It is only a help: it is not drawn."
        ),
        "hatch:associative": tr("The hatch follows its boundary when it changes."),
        "hatch:separate": tr("Makes a hatch for each area."),
        "hatch:match": tr("Takes the look of another hatch: click it in the drawing."),
        "control:hatch_gap": tr("Closes gaps in the boundary up to this size."),
        "hatch:close": tr("Makes the hatch, or ends changing it. Esc gives up one being made."),
        "layout:list": tr("Lists Model and every layout, for when their tabs do not fit."),
        "table:drop_text": tr("Leaves the cell as it was (Esc)."),
        "table:accept_text": tr("Writes the text in the cell (Enter)."),
        "menu:customize_quick_access": tr(
            "Shows or hides the menu bar and adds commands to this toolbar."
        ),
        "STARTPAGE": tr("Shows the start page, with the recent drawings and the templates."),
        "preview:zoom": tr(
            "Enlarges the preview at the cursor and moves it by dragging. "
            "Esc brings it back to its size."
        ),
        "status:GRID": tr("Shows or hides the drawing's grid. Right-click for its settings."),
        "status:SNAP": tr(
            "Limits the cursor to the intervals set. Right-click to choose the type."
        ),
        "status:OSNAP": tr(
            "Takes the cursor to exact points of the objects, such as endpoints and "
            "centers. Right-click to choose them."
        ),
        "status:OTRACK": tr("Lines the cursor up with the objects' snap points."),
        "status:POLAR": tr(
            "Guides the cursor along the angles set. Right-click to choose its angle."
        ),
        "status:ORTHO": tr("Limits the cursor to the horizontal and the vertical."),
        "status:ISODRAFT": tr(
            "Lines the cursor up with the axes of an isometric plane. F5 goes to the next "
            "plane; right-click to choose it."
        ),
        "status:DYN": tr(
            "Shows the values and the prompts beside the cursor. Right-click for its settings."
        ),
        "status:LWT": tr("Shows or hides the width of the lines on screen."),
        "status:SPACE": tr(
            "Says whether you work on the layout's paper or in the model. A click goes from "
            "the paper into a viewport and back."
        ),
        "status:UNITS": tr(
            "Says what a unit of the drawing is, for its scales and hatches. Click to "
            "choose another: nothing drawn changes size."
        ),
        "status:ANNOSCALE": tr(
            "Says at which scale the model's annotations are seen. Click to choose another: "
            "those that have it take its size and place."
        ),
        "status:ANNOALL": tr(
            "Shows all the annotations, dimmed those without the current scale, or only "
            "those with it."
        ),
        "status:ANNOAUTO": tr(
            "When it is on, a scale chosen, in the model or for a viewport, is added to all "
            "the annotations of the drawing, but those on layers off, frozen or locked."
        ),
        "viewport:nearest": tr(
            "After a zoom, gives the viewport the nearest scale in use that shows as much, "
            "and locks it."
        ),
        "status:TRANSPARENCY": tr("Shows or hides the transparency of the objects."),
    }


#: The command, as typed, of the keys that are not one. A key without one
#: here shows none: a popup never names what cannot be typed.
COMMANDS = {
    "control:visual_style": "VSCURRENT",
    "control:dimension_associative": "DIMASSOC",
    "status:GRID": "GRID",
    "status:SNAP": "SNAP",
    "status:ISODRAFT": "ISODRAFT",
    "status:DYN": "DYNMODE",
    "status:LWT": "LWDISPLAY",
    "status:TRANSPARENCY": "TRANSPARENCYDISPLAY",
    "status:UNITS": "UNITS",
    "status:ANNOSCALE": "CANNOSCALE",
    "status:ANNOALL": "ANNOALLVISIBLE",
    "status:ANNOAUTO": "ANNOAUTOSCALE",
    "control:viewport_scale": "VPSCALE",
    "menu:viewports": "MVIEW",
    "viewport:maximize": "VPMAX",
}


@cache
def _said(_language: str) -> tuple[dict[str, str], dict[str, str]]:
    """The texts and the names in the interface language, made once: every
    button asks for its own as it is built."""
    return help_texts(), help_names()


def set_help_key(action: QAction, key: str) -> None:
    """``key`` is what ``action`` is explained by, wherever it is shown."""
    action.setProperty(KEY_PROPERTY, key)


def help_key(action: QAction | None) -> str:
    """The key of ``action``; empty without one."""
    return str(action.property(KEY_PROPERTY) or "") if action is not None else ""


def plain(text: str) -> str:
    """A menu's text as a name: without its ``&`` and its "…"."""
    return text.replace("&", "").removesuffix("…")


def command_named(key: str) -> str:
    """The command the popup of ``key`` names, as typed; empty for none."""
    if key.startswith("view:"):
        return "-VIEW"
    return COMMANDS.get(key, "" if ":" in key else key)


def help_for(
    key: str, action: QAction | None = None, note: str = "", name: str = ""
) -> Help | None:
    """What the popup of ``key`` says; None without a text. ``action``: the
    one shown, for its name and its shortcut; ``name``: of an icon without
    one."""
    texts, names = _said(current_language())
    text = texts.get(key)
    if text is None:
        return None
    called = names.get(key) or (plain(action.text()) if action is not None else name)
    shortcut = ""
    if action is not None and not action.shortcut().isEmpty():
        shortcut = action.shortcut().toString(QKeySequence.SequenceFormat.NativeText)
    return Help(called or key, text, command_named(key), shortcut, note)
