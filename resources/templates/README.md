# Drawing templates

`arqstudiocad-sample.dwt` is ArqStudioCAD's sample template: an empty model
space and ten simple architectural block definitions (a door, a window, a
table with chairs, a bed, a toilet, a washbasin, a column, a tree, a north
arrow and a level mark), drawn in metres on coloured `A-` layers. The Blocks
palette offers it as a template (ADR 0025 D7).

It is generated, never edited by hand: run
`uv run python tools/make_sample_template.py` to rebuild it. It is drawn only
by that script; nothing in it comes from another application's templates.

`arqstudiocad-sheets.en.dwt` and `arqstudiocad-sheets.es.dwt` are the sheets
LAYOUT, Template offers (ADR 0072 D7), one file for each language: A4 to A0
with their frame, folding marks and title block, an A3 without a title block
and an A2 without viewports. A title block is a block on the paper at 1:1; its
data are texts over it, changed one by one. They are generated too: run
`uv run python tools/make_sheet_templates.py`. They are drawn only by that
script; nothing in them comes from another application's templates.

## License

The templates and every block in them are dedicated to the public
domain under [CC0 1.0 Universal](https://creativecommons.org/publicdomain/zero/1.0/):
use, copy, change and redistribute them, in any drawing, commercial or not,
without asking and without attribution. The rest of ArqStudioCAD keeps its
own licenses (GPL-3.0-or-later code, CC BY-SA 4.0 documentation).
