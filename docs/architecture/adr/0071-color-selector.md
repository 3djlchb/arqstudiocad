# 0071. The color selector

Date: 2026-12-24 · Status: Proposed (asked for by the maintainer, 2026-12-24, with Open CAD Studio's selector as the reference; its mockup is in the board "Pestaña Sombreado" on the canvas) · Milestone 02.29 · Builds on [0015](0015-workspaces.md) (the look of the panels), [0060](0060-layers-properties-dropdowns.md) (the lists of colors), [0070](0070-hatches.md) (the hatches' colors)

## Context

One dialog chooses the color of a layer, of the objects, of a table's cells
and of a dimension style. It had two tabs, the index and Qt's own color
dialog, in a window of 900 × 720 pixels. It did not say which colors the
drawing has, so keeping to them meant remembering their numbers.

The maintainer asked for a selector as Open CAD Studio's for the solid and
gradient hatches, and then everywhere, the layers first.

He also pointed out that the kinds of color are not the same when plotting,
as in AutoCAD: an index color tells things apart on the screen and is
usually plotted in black, and a true color is plotted as it is.

## Decision

### D1 — One dialog, four tabs

The current color and the new one are always seen over the page, each with
its number or name and its RGB. A click on the current one goes back to it.

| Tab | What it has |
|---|---|
| Drawing | The colors the layers have and the objects have of their own (a hatch's gradient and background too), and the last ones chosen; ordered by last use, by how much they are used, or by number |
| Index (ACI) | The 255 of the AutoCAD Color Index: the nine standard ones, the 24 families by their ten shades, the grays; ByLayer and ByBlock, where they are a color |
| RGB | Any color, by a field and a bar, by its three numbers or by its code |
| Books | Colors with a name (D3) |

The search looks in names, numbers and RGB, without accents or capitals.
Among the index colors it dims the others, so that each keeps its place. The
drawing's colors and the books' are seen as a grid or as a list, which adds
the names and where each color is used. A double click chooses and closes,
and the arrows go along the grids.

### D2 — It serves every CAD color

Layers, the Properties palette, the ribbon, tables, dimension styles and
hatches (ADR 0070 D4) all open it with their drawing. The colors of the
interface itself, in Options, are not CAD colors and keep Qt's dialog for
now.

`Document::used_colors` counts the drawing's colors from the engine's
records, without building an entity, each time the dialog opens.

### D3 — The books are ours, or everybody's

Two books: building materials, with names and values of our own, and the
web colors, whose names every browser knows and Qt has. **No commercial
book** (PANTONE, RAL, DIC) is bundled: their names and values belong to
their owners. A drawing that has a color of one keeps it as it came.

The user's own colors, those saved in the Hatch Manager (ADR 0070, delivery
4c), are a third book, *Mine*.

### D4 — Index and true colors are never confused

- What the user chooses in Index is kept as an index, even where an RGB
  looks the same. What is chosen in RGB or in a book is kept as a true
  color. Nothing converts one into the other.
- A color chosen in a book is kept as its RGB, without the book's name.
- **When plotting** (04.6), a plot style table (`.ctb`) gives each index a
  color and a width: with a monochrome one every index color is plotted in
  black. A true color is not in the table, and is plotted as it is, as
  AutoCAD does. The plotting milestone builds this on what D4 keeps, and
  its preview shows it.

## Left for later

- **Commercial color books** (maintainer, 2026-12-24): how Scribus and other
  free programs offer PANTONE and the like, under which licence, and whether
  the user could bring in a book of their own. A study first, then a choice.

## Consequences

- The dialog is less than half as large, and shows first what is most often
  wanted: a color the drawing already has.
- The 255 index colors are three widgets that paint themselves, not 255
  buttons with a style sheet each.
- It opens about five times sooner: 17 to 23 ms, 102 to 108 before (three
  medians of 25 each, taken in turns, without a screen, on the development
  machine while it was busy).
- The Drawing tab reads every entity when the dialog opens: 0.9 ms for
  20,000 lines.
- Until 04.6, nothing in the interface tells the user that the kinds of
  color plot differently.
