# 0069. Tables

Date: 2026-12-23 · Status: Proposed (the maintainer's choices, 2026-12-22 and 2026-12-23: the milestone, the order, editing in the drawing, the contextual tab, the four extras, the spreadsheet's ways, subtotals, predefined designs, the function library, the Table Editor tab, conditional formatting and the tables made from the drawing's blocks) · Milestone 04.18 · Builds on [0059](0059-dimensions.md) D2 (our own generator makes an object's anonymous block), [0022](0022-text-entities.md) (texts and their wrapping), [0023](0023-blocks.md) (blocks, the contextual ribbon tab), [0028](0028-budget-table.md) D1 (the budget as a table of the drawing, left for later), [0027](0027-block-data.md) (the data of a block), [0056](0056-parametric-engine-in-the-document.md) D2 (what depends on a change is made again inside it), [0045](0045-producer-compatibility.md) (written as AutoCAD and ProgeCAD both read) and [0017](0017-dwg-dxf-engine-strategy.md) D5 (keep what is not understood)

## Context

Schedules of doors, windows and areas, legends and budgets are tables. The
maintainer asked for creating and inserting them (2026-12-22), with
AutoCAD's and ProgeCAD's workflows as the reference.

### What ours has today

- **The codec**, our AcadRust fork, reads and writes tables
  (`ACAD_TABLE`) and table styles (`TABLESTYLE`) in every version that
  holds them: rows, columns, cells, merged ranges, breaks, fields, data
  links and formats. Tables made in ProgeCAD were measured before and
  after a round trip (milestone 03.5;
  [report](../../testing/progecad-table-instance-formatting.md)).
- **The codec can also lay out a table's block**, but only in part: the
  texts, one grid of plain lines and the cells' own fills. It leaves out
  the style's fills, colors and borders, and block cells.
- **There are no table commands.** Of a table, only its style can be
  changed, through MATCHPROP.
- **A table read from a drawing is drawn wrong.** AutoCAD stores what it
  drew in an anonymous block, `*Tn`. Ours does not draw that block, but
  the codec's simplified decomposition: every text 2.5 units high in the
  middle of its cell, whatever its style, and the grid drawn across merged
  cells.

### What the samples hold (2026-12-23)

A read-only probe went through Autodesk's 18 sample drawings (ADR 0045
D4, read where they are, never copied) and the codec's samples.

- **Four tables,** two in each of the blocks and tables drawings, imperial
  and metric (DWG 2007), of 9 and 10 rows by 9 columns. None has blocks,
  links or breaks, so the samples say nothing about those. All four do hold
  formulas, as fields: those cells read as empty, and only the block shows
  their value (corrected in delivery 3a; a first reading missed it).
- **Each has its block.** Its coordinates are the table's own: the
  insertion point is 0,0, and the rows go down, along −Y.
- **What the block holds:** a line for each side of each cell, and an MTEXT
  for each cell with text. They are on the table's layer, with color and
  lineweight ByBlock. The MTEXT is attached by the cell's alignment, and
  its width is the cell's less both margins.
- **The Standard style** is the same in every drawing of Autodesk's:
  - rows down, a title row and a header row;
  - text height 0.25 for the title and 0.18 for the rest;
  - margins 0.06;
  - title and header middle center, data top center.
- **A metric Standard,** in one codec sample (DWG 2013), has text heights
  6 and 4.5 and margins 1.5. The margin is the metric default Autodesk's
  help gives.

## Decision

### D1 — Tables already in drawings come first

The maintainer chose this order on 2026-12-23. Before any table is made,
those read from a drawing are drawn and handled as AutoCAD's:

- **Drawn from their block,** placed at the insertion point and turned to
  the table's horizontal direction. A table stored with no block is drawn
  by the generator (D2); nothing is written until it is edited.
- **Moved, copied, turned, scaled, mirrored and erased** as a whole, with
  their block, in one undo step. A copy has a block of its own. A mirrored
  table stays readable, as texts do (ADR 0022 D2).
- **EXPLODE** gives the block's lines and texts, as AutoCAD's.
- **Picked and selected** by what they draw. Object snaps find the grid's
  ends and intersections.

Settled while delivery 2 was made (2026-12-23):

- **Scaled,** a table takes with it what its table style gives it, text
  heights and margins, as its own values; the style does not change. Row by
  row in tables of the form R2010 brought, cell by cell in earlier ones.
- **Turned tables:** no sample holds one, so it is not known whether other
  programs store the grid level, to be turned by the table's direction, or
  turned already. Both are read: the table's own size tells which it is,
  or the way its rows go when it is as wide as it is high. Ours were written
  level until ProgeCAD 2026 drew them so (2026-12-27,
  [measured](../../testing/progecad-tables-hatches.md)): it keeps the block
  turned and draws it as it is. Now ours are kept turned too. AutoCAD's way
  is still to be seen. Turning one of 42 rows takes 2.3 ms on the development
  machine, 1.1 before; opening and saving, the same.
- **A layer change** takes along the parts of the block that were on the
  table's layer.
- **In a block,** a table follows each reference. Exploding the reference
  gives the table back, whole; if the reference stretches it, which a table
  cannot be, its lines and texts.
- **Until delivery 3,** a table stored with no block is drawn by the
  codec's decomposition, as before.

### D2 — Our own generator, in Rust, makes the table's block

As for dimensions (ADR 0059 D2): a pure function in `arq-document` takes
the table, its style and the drawing's units, and returns the block's
contents. The same inputs always give the same block.

- **What it draws:** the cells' fills, their borders (color, lineweight,
  linetype, double or hidden), and their contents, in the form the samples
  hold. Merged cells are one cell.
- **Where each value comes from:** the cell's own override, then its
  column's or row's, then the table style's cell style.
- **Row heights:** a row is never lower than its tallest cell needs. The
  text wraps to the cell's width, by the wrapping MTEXT already uses. The
  spacing of a line is checked against AutoCAD's and ProgeCAD's tables in
  delivery 3.
- **When it runs:** when a table is made or edited, and for every table of
  a style that changed. The new block replaces the old one in the same
  change and undo step.
- **What it cannot draw is not regenerated.** A table with breaks, data
  links, or anything else not yet supported keeps its stored block. It can
  still be moved, copied and erased, but not edited. The command line says
  why.

The codec's own layout is not the base, because of what it leaves out. It
stays the codec's.

Settled while delivery 3a was made (2026-12-23), against the blocks stored
in the codec's three samples (DWG 2000, 2007 and 2013) and in ProgeCAD's
tables:

- **A row's height** is its text's height by 4/3 for the first line and by
  5/3 for each other, and its margins. It gives the metric Standard's rows
  of 11 and 9, and ProgeCAD's of three lines, exactly.
- **A grid line is drawn whole** where its border does not change, as
  AutoCAD's and ProgeCAD's; Autodesk's samples have it cell by cell. They
  look the same.
- **Between two cells,** the border given nearer its cell is drawn: the
  cell's own over the row's, the column's, the table's and the style's. Of
  two given alike, the one that shows.
- **Ours gives the stored block, part by part,** in the codec's three
  samples and in three of ProgeCAD's four tables. In the fourth, one cell
  has red borders of its own, and ProgeCAD's block still shows them as the
  rest: ours draws them red. To be compared after ProgeCAD makes it again.
- **A field with no value stored** in its cell, as Autodesk's formulas, is
  one of the things ours cannot draw: that table keeps its block until D7.
- **No sample has fills,** so their form (a SOLID under the text) is ours.
- **A table read with no block** is drawn by the generator when it can be,
  and by the codec's decomposition when not.

### D3 — TABLE

- **TABLE** (`TABLA`), alias `TB`, opens AutoCAD's Insert Table dialog:
  - the table style, with a button to the style manager once it exists
    (D6);
  - insert options: an empty table, one from a file (D8), or one from the
    drawing's blocks (D9);
  - a preview of the table as it will be (the maintainer's choice,
    2026-12-23; AutoCAD's shows only the style): its columns, their width,
    its rows and their height, in proportion, with its size below. It
    follows each change. With a window, what the window decides is said to
    be left to it;
  - the predefined designs and their options (D6), once they are made. The
    options are at the left; at the right the designs are above the
    preview, which gets the most room (the maintainer's choice,
    2026-12-23);
  - insertion behavior: a point, or a window;
  - columns and their width, data rows and their height in lines;
  - the cell style of the first row, the second row and all others: Title,
    Header and Data by default;
  - a total row at the end, once formulas are made (D7);
  - a first column that numbers the rows (`SERIAL`), once formulas are made
    (D7).
- **By a window,** the user gives the columns or their width, and the rows
  or their height. The window's size gives the other of each pair.
- **-TABLE** asks AutoCAD's prompts, as TABLE does without an interface.
  Auto, for the columns or the rows, leaves them to a window. The options
  `from Style` and `data Link` are left out: there is nothing to take from
  a table style yet, and links are out of scope.
- **Defaults** (delivery 3a): 5 columns, 1 data row, one line high, and
  columns 63.5 wide in a metric drawing and 2.5 in one in inches. What the
  user gives is remembered; a drawing's units each keep their own width.
- **The table following the cursor** shows its grid; past 2,000 cells, only
  its outline. A table has at most 256 columns and 100,000 cells.
- **The dialog** (delivery 3b) keeps what it held once OK is given, the
  same values `-TABLE` starts from. The rows' cell styles are the table
  style's each time. A value that cannot be is said on OK, and the dialog
  stays open; the preview keeps the last table that can be. A style chosen
  there becomes the current one, as with `-TABLE`'s Style.
- **Rows:** the dialog's table has two rows over its data ones, whatever
  cell styles they take, as AutoCAD counts them; `-TABLE`'s has those its
  table style gives it. Every Title row is one cell across.
- **Files older than R2010** can only say whether a table has a title and
  a header, not each row's cell style. Other choices are kept there as the
  table is drawn, in its block. Our codec (rev f85baa0) reads from a DXF
  that a table says so, but not what; it is worked out from its table
  style when the drawing opens, until the codec reads it.
- **Its scale and its rotation** (the maintainer's request, 2026-12-24): at a
  point, TABLE asks them after it, as a block's, 1 and 0 by default, typed
  beside the cursor or shown with it, also for a table made from the blocks.
  The whole is one undo step, and Esc leaves no table. A window gives the
  size, so it asks neither, and `-TABLE` keeps AutoCAD's prompts. A table
  whose texts or blocks are annotative will not be asked its scale, once
  there are annotative objects (04.12 to 04.16).
- **After it is placed,** the title cell opens for writing (D4).
- **Where the table goes:** the current layer, in the current space, with
  its rows level with the current UCS. One undo step.
- **New drawings** get the metric Standard style (heights 6 and 4.5,
  margins 1.5), as they get AutoCAD's metric dimension style (ADR 0059
  D3).

### D4 — Cells are written in the drawing

The maintainer chose this on 2026-12-23. A double click in a cell, or
`TABLEDIT`, writes in the cell itself, in place:

- column letters and row numbers are shown round the table;
- Tab and Shift+Tab go to the next and previous cell, and Tab in the last
  cell adds a row;
- Enter goes to the cell below, Alt+Enter starts a new line in the cell;
- the arrows move inside the text, and to the next cell past its ends;
- Esc leaves the cell as it was; a click outside ends the edit;
- with a cell selected, typing replaces what it holds, and F2 or a double
  click edits it;
- with a cell selected and not being edited, the arrows go from cell to
  cell, and with Shift they extend the selection.

**Each cell written is one undo step.** The text is plain, several lines
if needed. A cell whose text has formatting codes keeps them: it is shown
as stored and not edited, until formatted text can be (ADR 0022 D4).

**Where the code goes:** the editor is a Qt widget over the viewport, and
the core says where each cell is and changes it. The keys the viewport or
the command line use elsewhere belong to the editor while it is open.

Settled while delivery 4 was made (2026-12-23):

- **A click in a cell selects it,** and a click on a line of the table
  selects the table, as before. Another object over the cell is selected
  itself. The first click outside only leaves the table. While a command
  asks for something, clicks are the command's.
- **After Tab or Enter the next cell is selected,** not open: typing
  replaces what it holds. Enter goes back to the column Tab set off from,
  and stays where it is in the last row.
- **Delete** empties the cells selected, in one undo step. The row that Tab
  adds is a step of its own, so undoing it keeps the last text.
- **Row heights:** a row that was just as high as its texts needed follows
  them, up and down. One that had been made higher only grows.
- **A command that starts writes the text first.** One that asks for
  something leaves the table; one that does not, such as an undo, leaves the
  cell selected.
- **`TABLEDIT`** (`EDITATABLA`, as AutoCAD's in Spanish) asks for a cell and
  opens it. Without an interface it asks for the text.
- **Not written in yet:** a table the generator cannot draw (D2), one that
  does not lie level, a cell with a field, and a locked one. The command
  line says why. A cell with formatting codes opens to be read only.
- **In views other than the plan,** the cells of a table on the XY plane are
  written in the same way; those of one above or below it are not.
- The text is written with the interface's font, at the size the drawing
  shows it, never under 12 pixels, and not with the text style's.

### D5 — Cells, rows and columns

- **Selecting:** a click in a cell, dragging across cells, or Shift+click
  for a block of them. The row numbers and column letters select whole rows
  and columns.
- **One contextual tab, Table Editor,** in the ribbon (the maintainer's
  choice, 2026-12-23; its mockup approved that day), as the Block Editor's
  (ADR 0023 D3). It is there while a cell is selected, holds every tool of
  the table, and goes when the table is left: Esc, a click outside it, or
  its Close button. Leaving it returns to the tab that was open before, not
  to the first one, because a table is entered and left often. Under the
  ribbon, a formula bar shows the cell's name and what it holds.
- **Its groups,** in this order (the maintainer's):
  1. **Clipboard:** paste, cut, copy, format painter.
  2. **Format:** text height, text color, fill, borders, clear format,
     bold, italic and underline (Ctrl+B, Ctrl+I, Ctrl+U), for whole cells.
  3. **Alignment:** the three heights and the three sides, merging (all,
     by row, by column) and unmerging, text wrapping and, at its right,
     justify. In the panel under its name, bullets, numbering and indents
     (below).
  4. **Number:** a format (number, currency, percentage, length, area,
     volume, date), thousands, more and fewer decimals.
  5. **Conditional:** D13.
  6. **Formulas:** insert function, AutoSum, recent, show formulas, and the
     groups of functions in the panel under its name (D7).
  7. **Rows and Columns:** insert, delete, width, height, make even, fit to
     the text.
  8. **Data:** subtotals, total row, sort, fill down.
  9. **Design:** the gallery, its color, save, remove, and its options in
     the panel under its name (D6).
  10. **Settings:** Group Order.
  11. **Close:** Close Table Editor.
- Large icons show their name; small ones only their icon, with a popup (ADR
  0067). When the groups do not fit, the ribbon scrolls, as the Home tab's.
- **Text wrapping** (the maintainer's request, 2026-12-23; its mockup
  approved that day), as Excel's. The icon turns it on and off; its list
  has the text's direction (vertical, horizontal, turned up or down),
  center across the selection, shrink to fit, and fit the row's height.
  - **Center across the selection** has two ways, one at a time in a cell:
    horizontal, over the cells of a row, and vertical, over those of a
    column. The cells stay apart, and the text lies over the empty ones
    after its own. Writing in one of them ends it there. The title and merged
    cells are left out.
- **Justify** spreads each line of a text to both sides, but for the last
  of its paragraph.
- **Bullets, numbering and indents,** as Word's (the maintainer's request,
  2026-12-23). A list is text, as MTEXT's: a tab for each level, the mark,
  and a tab.
  - While a cell is written, they act on the paragraphs of the cursor. With
    cells selected, the numbering goes on from cell to cell down the
    column.
  - Alt+Enter makes the next item, and in an empty one ends the list. At
    the start of an item, Tab and Shift+Tab change its level, and Backspace
    takes its mark off.
  - Numbers and formulas take no list.

**Settled in delivery 5a:**

- **What it brings:** the tab with the groups Alignment, Rows and Columns,
  and Close; selecting by dragging, and by the numbers and the letters; the
  right-click menu, which configures a table made from the blocks too; and
  the formula bar. The other groups come with 5b to 5g and with their own
  deliveries.
- **The formula bar shares the row of the drawings' tabs,** at their right,
  under the ribbon. A row of its own would move the drawing under the click
  that selects a cell, and the second click of a double click would land in
  another one. A text can go on being written there or in the cell.
- **The tools are actions of the window, not commands:** they act on the
  cells selected and ask for nothing. Each is one undo step. What is being
  written is written first, as a step of its own.
- **As many rows or columns are put in as are selected.** They take the look
  of those beside them, never the title's nor the header's.
- **A column selected by its letter goes under the title** without taking
  it: emptying or aligning the column leaves the title as it is, and merging
  it with the title in the selection is refused, saying why.
- **Merging keeps the first text there is,** with its format, and says so.
  A locked cell is never emptied by it.
- **A row is never lower than its text.** One nobody gave a height follows
  what it holds; Fit to Text makes it so again.
- **In a table made from the blocks,** deleting a block's row hides the
  block, and what its configuration decides is refused, naming the window
  that changes it.
- **Two icons are new,** merging by rows and by columns, since small lists
  show icons only (ADR 0067).
- **Cost,** on the development machine: selecting the first cell and leaving
  the table takes 13 ms, against 1 ms before, for the tab that comes and
  goes; from cell to cell, 1 ms. In a table of 2,000 cells a tool takes 50 ms
  at most, as writing in one does.

**Settled in delivery 5b:**

- **What it brings:** the groups Format and Number. The date waits for the
  formulas (delivery 7), which make dates of what is typed.
- **Bold, italic and underline are codes round the whole text,** as MTEXT
  writes them, since a cell has no property for them. Such a cell is still
  written in as any other. They are drawn in every MTEXT written so as a
  whole, not only in tables: bold by more strokes, italic by a lean of 15°.
  An SHX font has no bold, so it goes to Arial. An empty cell keeps none, and
  that is said.
- **A number is kept as it was typed.** The formula bar and the cell being
  written show that; the drawing shows its format, in AutoCAD's own field
  format (`%lu2%pr2%th44%ps[$ ,]`). DWG and DXF 2000 and 2004 keep only the
  text shown.
- **The thousands and the decimals keep the rest of each cell's format.** One
  with none takes two decimals with its commas.
- **Text goes up and down by about a tenth.** A text style with a fixed
  height decides it, and the field says so.
- **A border is set on both cells of its line,** and never on a merged cell
  that goes past the selection.
- **In a table made from the blocks,** the cells take any look, and keep it
  as the table follows its blocks. Their numbers' format is the
  configuration's, so it is refused there, naming the window.
- **The color panels** have the mockup's 49 colors, what the table style says
  (Automatic; Fill of the table style), No fill, and More colors, which opens
  the application's own picker.
- **2D SOLIDs are drawn filled,** here and in the whole drawing (ADR 0038
  D5): a cell's fill is one.
- **Cost,** on the development machine: in a table of 2,000 cells, a tool on
  all of them takes 115 ms at most.

**Settled in delivery 5c:**

- **What it brings:** the groups Clipboard (Paste, Cut, Copy, Format Painter)
  and Data (the two sorts, Fill Down), the fill handle at the last corner of
  the cells selected, and their sum, average and count in the status bar.
  Ctrl+C, X, V, D, B, I and U are the table's only while a cell is selected.
  While one is being written, the clipboard's act on its text.
- **To another program goes text,** separated by tabs, with its numbers as
  they were typed (`1234.5`, not `$ 1,234.50`), so that a spreadsheet can add
  them up. Quotes go only round a text that needs them.
- **Between our own tables, the look goes too:** format, number format,
  borders and merged cells, also to another drawing of the same window, where
  text styles, linetypes and blocks are found by their name. A copy from
  another window of the application is its text.
- **Pasting starts at the first cell selected.** It is repeated, down and
  across each on its own, where the selection is a multiple of the copy. It
  adds the rows it needs past the last one. One wider than the table is
  refused, and so is one that would split a merged cell.
- **A paste that does not fit changes nothing,** and neither does cutting
  cells of which one cannot be emptied. The command line says why.
- **Format Painter** gives the first cell's format to the next cells
  selected, once. Esc, or the button again, gives it up.
- **Filling copies.** It makes no series, and stays within the table.
- **Sorting** goes by the first column selected: all the data rows, or only
  those selected when there are several. Never the title nor the header.
  Numbers go first, then texts in their natural order, and empty cells last
  both ways. A row takes its look, its height and the cells merged along it;
  the lines stay where they are. Cells merged down, or with fields, are
  refused.
- **Where two cells do not agree on their line, it is seen.**
- **In a table made from the blocks,** cells are copied and painted, but what
  its configuration decides is not pasted on, filled nor sorted.
- **Cost,** on the development machine: in a table of 2,000 cells, copying
  takes 1 ms, selecting with the sums 3 ms, and pasting, filling and sorting
  60 ms, as any other tool.

**Settled in delivery 5d:**

- **What it brings:** the table's own grips, those of the cells selected, and
  the sections of Properties for both.
- **The table's grips** go through the grip command, as any other's: click,
  move, click, one undo step, with Copy. Its lines are shown where they would
  be; a row that its texts keep higher is seen on release. A column's grip
  changes that column and the table's width, not the column beside it. Grips
  with no room beside the one before them are not shown. A double click fits
  the column, or the row, to its texts; on the corner's, all of them.
- **The cells' grips** are dragged: the one at the right changes the columns
  selected and the lower one the rows, in the proportion they have. A side
  under 24 pixels has none. A double click fits them.
- **Properties of a table:** table style, rows, columns, width and height,
  also of several tables together. More rows or columns go in at the end;
  fewer take out the last ones, only while they are empty: otherwise the
  command line says to use Delete Rows or Delete Columns. How many a table
  made from the blocks has is its configuration's to say.
- **Properties of the cells selected,** in two sections. *Cell*: cell style,
  width, height, alignment, background fill, horizontal and vertical margins,
  and locking. *Content*: contents (of one cell), text style, height, color
  and rotation. What differs shows as *Varies*. "As the table style" takes
  off what the cells have of their own.
- **Locking the format is kept to:** the cells' format, alignment, painting
  and pasting over them are refused while it is locked. Unlocking is always
  possible.
- **Texts turned by quarters are drawn by our generator,** and their table is
  edited: until now one held the whole table. At 90 and 270 degrees each
  paragraph is on one line, and the row grows to it. A text at any other angle
  still holds the table.
- **What files keep:** cell styles and locks need DWG 2010 or DXF 2007 and
  later. The cells' own margins are kept only in DWG 2010 and later: the codec
  does not read them from any DXF yet.
- **The palette changes its values in place** while its rows are the same.
  Made again at each cell, it took 34 ms, against 3 ms so, in a table of 2,000
  cells on the development machine; other selections gain the same.

**Settled in delivery 5e:**

- **What it brings:** in Alignment, Wrap Text with its list (Vertical,
  Horizontal, Rotate Text Up and Down, Center Across Selection with its two
  ways, Wrap Text, Shrink to Fit, Fit Row Height) and Justify.
- **AutoCAD always wraps a cell's text and has none of the others,** so a cell
  keeps ours as custom data of its own (`ARQSTUDIOCAD_TEXTFLOW`), which is one
  of AutoCAD's own features, and beside the table (7a), and the table's block
  shows the text set so. If
  another program makes the block again, it wraps the text until ours makes
  it. Justified texts are an MTEXT code, `\pxqj;`, in the text itself.
- **In one line** a text goes on over the empty cells beside it, and is cut at
  the first with something, a merged one or the table's end. The lines between
  them are not drawn, but those a cell has as its own. A number that does not
  fit shows `#`, never fewer figures. Paragraphs are joined with a space.
- **Shrink to Fit** makes a text in one line smaller, only as drawn: its
  height stays as it was given. Turned or vertical, it no longer raises the
  row.
- **Vertical** sets the letters one under another. It and turning the text
  exclude each other.
- **Center Across Selection** has two ways, one at a time: over the empty
  cells after the text in its row, or below it in its column. The cells stay
  apart: writing in one of them ends it there, and rows or columns inserted
  between two of them join. It is disabled with a single column, or row,
  selected; titles and merged cells do not have it. A side given (left, center,
  right; top, middle, bottom for a column) takes it off, and the cell's own
  alignment is kept meanwhile.
- **Justify** sets the text in lines, level. It is not one of the cell's
  alignments, which stays under it; a side given takes it off. Our own drawing
  of an MTEXT outside a table is justified too when all of it has that code.
- **A text with other codes in part of it** is drawn as it says, wrapped.
- **A small button's list may have names,** a row for each command, lines
  between its parts and a list beside it, where icons alone would not tell its
  commands apart. Only this button's does; the others keep the icons alone
  (ADR 0067 D1).
- **What files keep:** DWG 2010, DXF 2007 and later keep it all. Earlier
  versions keep the block and the justified texts, and lose the rest.

**Settled in delivery 5f:**

- **What it brings:** under the Alignment group's name, a panel with Bullets
  and Numbering, each with an arrow that opens its list, and Decrease and
  Increase Indent (Alt+Shift+Left and Right). A panel's button may have such
  an arrow in any group.
- **What a list is:** text, as MTEXT's: a tab for each level, the mark, a tab.
  The marks are • ◦ ▪ – ✓, and figures, letters or roman figures, with a point
  or a parenthesis. Six levels; the marks under the first go round. A tab
  anywhere else is a space.
- **In the cell each item also has AutoCAD's paragraph codes**
  (`\pi-3,l3,t3;`), which hang its lines from its mark. A level is 1.5 text
  heights; the room of the mark is the widest one's of its level, not
  AutoCAD's 3 heights, which a cell seldom has. They are made again when the
  text or its size changes; those of another program stay until then. A list
  made there is read as one. Other paragraph codes still make a text
  «formatted», which is not written in.
- **MTEXT is drawn with its tabs, stops and hanging indents** everywhere, not
  only in tables. The built-in font has the marks it lacked, drawn by us.
- **On cells,** a list goes on all the paragraphs of their texts but the empty
  ones; numbers go on from cell to cell down each column. Start at 1 begins
  each cell again; Go On from the Cell Above follows the nearest cell above
  with numbers. An empty cell alone opens to write with the mark in it.
  Numbers, formulas, blocks, tied cells and texts centered across cells take
  no list. A centered text given a list goes to the left, wrapped; it can be
  centered again.
- **While writing,** the tools act on the paragraphs of the cursor or the
  selection, over the cell and in the formula bar. `- `, `* `, `1. `, `1) `,
  `a) ` and `A) ` begin a list. Alt+Enter makes the next item, and in an empty
  one ends the list; Tab and Shift+Tab at an item's start change its level,
  and elsewhere go to another cell as always; Backspace takes its mark off.
  The numbers follow one another after each change.
- **The buttons** put the last mark chosen, kept until the program is closed,
  and take it off when all the paragraphs have it.
- **An indent** is the cell's: up to 8 steps of 1.5 text heights from its left
  side, or its right one when the text is there. A centered text indented goes
  to the left, and centering takes the indent off. AutoCAD has none, so it is
  kept as delivery 5e's data and by the same versions. Decrease Indent with
  none takes a level off the cell's lists.

**Settled in delivery 5g:**

- **What it brings:** the Configuration group, before Close, with Group Order
  and its window (below). Its preview is the Ribbon Tabs page's, now a piece
  of its own; the fields, which have no icon, are left out of it.
- **Only the order is kept,** not which buttons each group has, so a button a
  later version adds is in its place. A group added later comes last until it
  is moved. The default order is kept as no setting.

- **To be checked in delivery 5:** AutoCAD always wraps a cell's text, and
  has no center across the selection. Whether AutoCAD and ProgeCAD keep
  lists, justified texts and indents in a cell is not known yet; what they
  do not keep is said before it is used. ProgeCAD 2026 keeps lists
  (2026-12-27).
- **Group Order** (the maintainer's request, 2026-12-23) sets the order of
  this tab's groups, with the form of Interface Settings' Ribbon Tabs page
  (ADR 0055 D3): a list, Move Up, Move Down and Default Order, and the tab as
  the ribbon will show it. The ribbon changes on OK. Only whole groups move,
  not their buttons. The window is there only while the tab is; leaving the
  table closes it and changes nothing. The order is kept where Ribbon Tabs
  keeps the other tabs', which leaves contextual tabs out.
- **The right-click menu** has the commands for rows, columns, merging,
  sorting and the clipboard. Cell style, lock and unlock are in Properties.
- **As a spreadsheet** (the maintainer's choice, 2026-12-23: a table behaves
  as Excel's):
  - the fill handle and Ctrl+D copy a cell over its neighbors;
  - Ctrl+C, Ctrl+X and Ctrl+V work on blocks of cells, and with Excel in
    both directions, as text separated by tabs. Pasting past the last row
    adds rows;
  - the data rows are sorted by a column, up or down. A table with
    subtotals is not sorted: the command line says to remove them first;
  - the status bar shows the sum, average and count of the cells
    selected.
- Excel's filters are left out: a table of a drawing shows all its rows.
- **Properties** shows and edits the table (style, rows, columns, size),
  or the selected cells (width, height, alignment, fill, margins, text
  style, height, color and rotation, contents).
- **Grips:** the insertion point moves the table. The grips on the first
  row and the first column change a column's width or a row's height, and
  the corner's the whole table. A selected cell's grips change its row or
  column. A double click on a column's grip fits it to its text.
- Deleting every row or column is refused; ERASE erases the table.

### D6 — The Table Style manager

`TABLESTYLE`, alias `TS`, as AutoCAD's: Set Current, New, Modify and
Delete, with a preview. A style in use, and Standard, cannot be deleted.
Modify edits the direction and each cell style's General, Text and Borders
tabs, and makes cell styles of one's own. OK regenerates the style's tables
in one undo step. Its form follows the Dimension Style Manager's. The
current style is the drawing's CTABLESTYLE.

A starting table inside a style is kept as read, and is not offered.

**Predefined designs** (the maintainer's request, 2026-12-23, with Excel's
gallery as the reference). The application brings its own, in three groups,
Light, Medium and Dark, each a family of looks in seven colors:

- **Where they are shown:** the Insert Table dialog, and the Design group of
  the Table Editor tab (D5), whose button opens the whole gallery.
  Pointing at a design shows it on the table; a click applies it.
- **A design is a table style.** It is added to the drawing when it is
  first used, never before, so a drawing carries only those it needs.
  Other programs see an ordinary style.
- **Options:** header, banded rows, banded columns, first column, last
  column and total row, each on or off for the table.
- **Bands:** AutoCAD's table styles have none. A design's bands, totals and
  marked columns are cell styles of its own, given to the cells they
  concern. Ours gives them again when rows are added, deleted or sorted;
  another program keeps them as they are. If ProgeCAD does not show such
  cell styles, the cells get the same look as overrides.
- **Legible on any background:** where a design fills some rows, it fills
  the ones between them too, in white. Its texts then read the same on a
  dark screen and on paper.
- **One's own:** the color of a design can be changed, and the result kept
  among "My designs", which are the user's, for every drawing. Fill, text
  color and alignment given to a cell are kept over the design.
- The looks are ours, drawn for the application. None is copied from
  Excel.

**Settled in delivery 6a:**

- **The manager** (`TABLESTYLE`, `TS`, Spanish `ESTILOTABLA`) lists the
  styles, all or those in use, marks the current one, and says how many
  tables are in each. It has Rename too, and says why a style cannot be
  deleted. It opens from the Format menu and from two gears: that of the
  Tables group and that of Insert Table's style.
- **Modify** shows a short table drawn by the core's generator with the
  values as they stand. A click on a row opens its cell style, and an orange
  bar marks the rows in the one chosen. A value that cannot be is said there,
  and OK waits.
- **Cell styles of one's own** are added, renamed and deleted. The cells in
  one that is deleted take their row's. Title, Header and Data stay, with the
  names every program gives them.
- **Formats** are those of the ribbon's Number group, with their decimals.
  AutoCAD's formats for dates and texts are not offered. One read from a
  drawing is kept, and shown as Custom.
- **A cell's format, angle or border that is its style's is not written as the
  cell's,** as AutoCAD does, so it changes with the style. A cell that takes
  back General or level text where its style says otherwise keeps that as its
  own. AutoCAD 2000 to 2004 files, and 2007 DWG files, cannot say a text is
  level there: it is read back turned as its style.
- **Where the record has no room.** Before AutoCAD 2010, and in every DXF, a
  table style's record holds only its three rows. AutoCAD keeps the cell
  styles whole beside it, in a `CELLSTYLEMAP`, and so does ours. If another
  program changed the record since, the record stands.
- **The current style in a DWG** is the drawing variable `CTABLESTYLE`. Ours
  did not read it, so the current style was lost when a DWG was opened again.
  It is now read and written.
- **A style that turns its texts by other than quarters** is kept, and its
  tables keep the block they had, as in D1.
- **In use:** a text style or a linetype that a table style needs cannot be
  deleted.
- **Cost:** a change to a style with 61 tables and 8,500 cells takes 25 ms on
  the development machine. The other operations take the same as before.
  On the reference machine, 93 ms with 61 tables and 8,540 cells
  ([report](../../testing/reference-machine/2026-12-27/tables-2.txt)).
- Still to be checked in ProgeCAD and AutoCAD.

**Settled in delivery 6b1,** the designs and the Design group:

- **Eight families** in seven colors, 56 designs: three Light, three Medium
  and two Dark. The core draws each one small, so the gallery shows what the
  table will have.
- **A design is made from the table style the table has.** Its sizes,
  margins, alignments, formats and the user's own cell styles stay, so the
  rows keep their heights. Only its colors, its lines and its bold letters
  are the design's.
- **Remove Design** gives the table back the style it had before. If that
  style is gone, it gives Standard.
- **The drawing carries the designs in use.** One like another already there
  is used again. One no table is in any more is deleted. If its style is
  changed in the manager, it is a table style like any other, and stays.
- **How it is kept.** The table style says which design it is, and the table
  which parts it shows, each in an XRECORD of its own. Seven cell styles,
  known by their names, are given by their place: Band 1, Band 2, Side
  Column, its two bands, Subtotal and Total. A style of the user's with those
  names gives them too. A cell the user gave another cell style keeps it.
- **They are not offered** where a cell style is chosen, and the manager
  neither renames nor deletes them: their names say what they are.
- **A cell's place** is found again after every change. The total row and the
  subtotals are found by their formulas, and those of a table made from the
  blocks by what each of its rows is.
- **Bold letters** need a text style with them, which is made when it is
  needed, named as the plain one with "Bold". The table's block says so in
  each text too, for a program that does not read it in the text style. An
  SHX font has no bold letters, so Arial's are used.
- **Below AutoCAD 2010** a table's record has no room for the cell styles of
  its cells. They are given again when the drawing is opened.
- **MATCHPROP** between tables makes the other table again in its new style,
  with the same parts. Before, it changed only the name of its style.
- **The block editor** brings back the table styles made in it, with their
  text styles and linetypes. Before, a table given a new style there lost it.
- **My Designs** are kept in the user's settings. A right click takes one
  out.
- **Pointing at a design** makes it on the table inside a step that is
  cancelled, so nothing is left to undo.
- **Cost,** on the development machine: a design is given to 1,800 cells in
  21 ms. Writing in a cell of a table with one takes 20 ms, and 16 ms in a
  table without. The other operations take the same as before.
  On the reference machine (the same report): a design given to 2,000 cells,
  42 ms; writing in a cell, 47 ms with one and 35 without.
- Still to be checked in ProgeCAD and AutoCAD.

**Settled in delivery 6b2,** the designs in the Insert Table dialog:

- **The gallery** is the Design group's, over a lower preview. Its first card
  is the table style without any design. The arrows go over the cards, and
  the Tab key stops at one only.
- **Nothing is made until OK.** The design chosen is the first of the list
  of table styles meanwhile, by its name. On OK it is made from the table
  style chosen and becomes the current one, as any style chosen there does.
  If the drawing has that design already, made from the same style, its table
  style is chosen instead.
- **The parts shown** are banded rows, first column and last column. They are
  greyed for a table style that has none. The others are in the Design group.
- **Number the rows** gives the first column to the numbers, 1, 2, 3…, with
  `SERIAL`, and makes it narrower: 18 millimeters, or 0.7 inches.
- **The total row** goes after the data rows and adds up each column. In a
  window, it takes the room of one of them.
- **The preview** shows both. A cell with a text says it, and an empty one
  still says its cell style.
- **Remembered** for the next table: the parts, the numbers and the total.
  `-TABLE` asks for the same as before and has none of them.
- A table made from the blocks takes the design and its parts too. Its rows
  and its totals are its template's.
- **Cost,** on the development machine: the dialog opens in 24 ms, and in 12
  without the gallery. A design picked is shown in 2 ms, and the rest takes
  the same as before.
  On the reference machine (the same report) the dialog opens in 60 ms, 83 the
  first time.
- Still to be checked in ProgeCAD and AutoCAD.

### D7 — Formulas

As AutoCAD's: a cell starting with `=` is a formula.

- `=SUM(A1:A5)`, `AVERAGE` and `COUNT` over ranges and lists of cells;
- `+ − * / ^` and parentheses, on numbers and cells, `$` fixing a row or
  a column when a formula is copied;
- a cell that cannot be calculated shows `####`, as AutoCAD's;
- formulas are calculated again in the change that touches the table, in
  order. A cycle is an error in its cells, never a loop.

**References follow.** When rows or columns are inserted, deleted, sorted,
filled or pasted, a formula keeps pointing at the cells it meant, as a
spreadsheet's. While a formula is written, a click or a drag on the table
gives the cell or the range.

**Totals and subtotals** (the maintainer's request, 2026-12-23):

- **AutoSum** puts the sum, average or count of the numbers above, or at the
  left when there are none above.
- **A total row** is added at the end and removed. Its function can be
  changed for each column.
- **Subtotals**, as Excel's dialog: at each change in a column, with a
  function, for the columns chosen, sorting first if asked, with a grand
  total. Doing it again replaces those there are, and they can all be
  removed.
- **They are ordinary formulas** over ranges, such as
  `=SUM(C3:C4,C6:C8)`, because AutoCAD has no subtotal function. The
  grand total adds the data and not the subtotals. AutoCAD can calculate
  them again; this is why only Sum, Average and Count are offered.
- A row inserted inside a group joins its subtotal and the grand total.

**The function library** (the maintainer's request, 2026-12-23). Besides
AutoCAD's three functions, a formula can use a closed list of about 120 of
Excel's, in Excel's own groups: Financial, Logical, Text, Date & Time,
Lookup & Reference, Math & Trig, Statistical, Engineering and Information.
With them come texts in quotes, `&`, comparisons and percentages.

- **Consulted from the Formulas group** of the Table Editor tab (D5): its
  Insert Function button, Shift+F3, or a group of functions. A window
  lists the groups and their functions, and searches them by name, in either
  language, or by what they do. Of each it shows what it does, its
  arguments, an example with its result, and what AutoCAD will do with it.
  It puts the function in the cell.
- **While a formula is written,** the status line shows the open function
  and the argument that comes now. *Show formulas* shows them in the cells
  in place of their values.
- **One of our own,** asked for by the maintainer (2026-12-23): `NE`, in
  Spanish `DISTINTO`, in Logical. It is true when two values are not equal,
  the same as `<>`, and does not look at capitals. Excel has only the sign,
  so a table exported there says `C3<>C4`.
- **Running numbers,** asked for by the maintainer (2026-12-23) to know how
  many items a table has: `SERIAL()`, in Spanish `CORRELATIVO`, in Lookup &
  Reference. It gives how many cells of its column hold it, down to its own:
  titles, headings and subtotals have none, and sorting, adding or removing
  rows numbers them again. A row added beside a numbered one takes it. It is
  no amount: AutoSum and the mean leave it out, and Subtotals does not
  propose its column. AutoSum's list has *Number Rows*, which writes it in
  the cells selected, or from one empty cell down. Exported to Excel, it is
  its value.
- **Names:** Excel's. A drawing keeps the English one; the interface shows
  and accepts the user's language too. The descriptions are ours.
- **The same results as Excel's.** Each function is tested against values
  worked out outside the application, its errors included.
- **Dates and times:** TODAY and NOW give the moment of the last
  calculation. Opening a drawing calculates nothing, so it changes nothing.
- **Left out:** functions that need a server or a cube, those that give
  several cells at once, the random ones, and the names Excel keeps only for
  compatibility.
- **Our own evaluator,** in Rust and with no new dependency. It reads the
  formula into a tree with a limit on its depth and size, and runs nothing
  else.

**How they are written.**

- **A formula AutoCAD understands** (Sum, Average, Count, arithmetic and
  cells) is written as the field AutoCAD writes, with its last value, so
  other programs show the same. The form is checked with ProgeCAD.
- **Any other** is written as its last value, a plain text, and the formula
  is kept beside it in the table's extension dictionary, under our name.
  Other programs show the value and never calculate it. If the cell's text,
  or the table's number of rows or columns, is no longer what ours wrote,
  another program has changed it: what the drawing shows is what counts,
  and the formula is no longer used.
- Other kinds of field are kept as read.

**Settled in delivery 7a:**

- **What it brings:** formulas in any table's cells, read from AutoCAD's
  fields and written as them, and the Formulas group with AutoSum: Sum,
  Average and Count Numbers. AutoSum is also Alt+=.
- **The form was read from Autodesk's own samples** (2026-12-23), which do
  hold formulas: the cell's field is a `_text` one, with an `AcExpr` one
  inside. Ours gives the same text in the 29 cells with a formula of the two
  samples. ProgeCAD 2026 works ours out again (2026-12-27); that AutoCAD does
  is to be checked.
- **Where a formula AutoCAD cannot read is kept** is the cell's custom data,
  beside what it gave: it goes with its cell when AutoCAD moves its row. But
  ProgeCAD 2026 drops that data when it saves (2026-12-27), and DWG before
  2010 and DXF before 2007 have no place for it. So the table's extension
  dictionary has a copy, `ARQSTUDIOCAD_TABLECELLS`, with the table's rows and
  columns and what each cell keeps of ours, how its text is set (D5) included.
  It is used only when no cell keeps any and the table has as many rows and
  columns as it says; what is left in the cells counts before it. A formula
  whose cell no longer shows what it gave is not used, as above.
- **What is no formula** shows `####` and stays written, to be put right.
  `=` alone is a text.
- **An empty cell or a text** adds nothing to a function, as Excel's. Named
  alone, outside one, it is an error, as in AutoCAD.
- **An error in a cell** is one in every formula that names it, `COUNT`
  included. A cell that is gone is written `#REF!`.
- **A result with no format** has ten figures. Those of a table made from the
  blocks are read as numbers with their currency's symbol, so the user's own
  rows can work out a tax on its total.
- **Sorting** takes each formula with its row, and one that names a cell goes
  on naming it. A range of several rows keeps its place. Cells cut and pasted
  name the same cells as before; copied ones, those as far away. A formula
  elsewhere that named a cell that was cut goes on naming its old place.
- **AutoSum** with one cell opens it with the numbers over it, or at its left,
  proposed and selected: the pointer or the keyboard give others in their
  place. With several rows, the totals go in the empty row under them, or a
  new one, in one undo step. Cells with a total alone change its function.
- **Naming cells with the pointer:** after a sign, a click or a drag on the
  table writes the cell or the range, and Shift+click extends it. After a
  whole formula, a click ends it, as anywhere. The cells it names have a blue
  frame. The arrows stay in a formula, and Enter closes the parentheses left
  open.
- **A limit:** a table whose formulas name 100 million cells between them is
  refused.
- **Cost:** a table with no formulas takes the time it took. With 2,000 in
  10,000 cells, a change takes about 1.8 times as long.

**Settled in delivery 7b:**

- **What it brings:** Subtotals and Total Row, the large buttons of the Data
  group. Total Row stays pressed while the table has one, and a click on it
  then takes it out.
- **They are ordinary formulas**, `=SUM(C3:C4)`, with no mark of ours. A row
  is one of totals when each of its formulas is a single function of cells
  over it in their own column, and its other cells are texts. So those of a
  drawing from elsewhere are known too, and those the user writes by hand.
  The last row is the total when it adds up more than its own group.
- **The grand total** adds up the data and not the subtotals, so an average
  or a count of all is right.
- **Rows put in a group** are added to its totals: those beside its first or
  last row, or over its subtotal. They look as the data, not as the total.
  Rows taken out leave the totals, and a total with none left goes too.
- **Sorting** leaves the total at the end. Rows with subtotals between them
  are not sorted: the message says to remove those first.
- **A row with no name** in the column that groups is of the one over it.
  Sorted first, those rows go at the end, in no group and in the total.
- **The dialog** proposes the last two columns with numbers, or what the
  table's subtotals are now. The names go in the column that groups; the
  total row's, in the first column.
- **How many there are** does not take the format of what it counts: 5, and
  not S/ 5.00.
- **In a table made from the blocks**, Total Row is its configuration's, and
  Subtotals opens that window: its rows follow the drawing.
- **A limit:** cells merged down cannot be grouped, and a grand total of more
  groups than one formula can name is refused.
- **Cost:** knowing the totals takes 0.1 ms in a table of 20,000 cells with
  none, and 2 ms with 100 subtotals, at each selection.

**Settled in delivery 7c1:**

- **7c goes in three:** 7c1, the evaluator, with every function but those of
  blocks, typed by hand; 7c2, the window that lists them, the hint while one
  is written, Show Formulas, and Max, Min and Number Rows in AutoSum; 7c3,
  `BLOCK`, `BLOCK.DATA` and `BLOCK.COUNT`.
- **122 functions,** by Excel's names in English and by its Spanish ones
  where the interface is in Spanish. A drawing keeps the English ones.
- **The results are checked** against LibreOffice's, over the same table, in
  about 380 formulas (`formula_reference.tsv`). Where it differs from Excel,
  Excel's documents decide, and a test of its own says so.
- **What AutoCAD can read is a field still,** worked out as it does. When one
  names a date, a percentage, or a text alone, AutoCAD would say something
  else: ours works it out as Excel does and keeps it with its cell, as those
  AutoCAD cannot read. It becomes a field again when what it names allows it.
- **An error in a cell** is one in what names it, but for the functions that
  ask for errors, count by a condition or look something up, as in Excel.
- **Dates** are typed and shown day first, as 15/03/2027, and read as
  2027-03-15 too. They are Excel's from March 1900 on. A cell with a time
  alone is a text, since `1:50` is a scale.
- **How a result is shown,** in a cell with no format: dates as dates, amounts
  of the financial functions with two decimals, interests as percentages, and
  the others with ten figures. Joined to a text, a value is written as it is
  shown; Excel writes all its figures and a date's number.
- **What is true** is said in the user's language, `VERDADERO` or `TRUE`. The
  text it leaves is the drawing's until the table is worked out again.
- **Not as Excel's:** a list between braces has one row, a range does not
  spill over other cells, `TEXT` does not write the names of days and months,
  and `XLOOKUP` finds only what is the same.
- **Limits:** 32,767 letters in a text, as Excel, and 64 parentheses one
  inside another.
- **Cost:** a table takes the time it took. 2,000 formulas with `IF` and
  `ROUND` take the same as AutoCAD's. 2,000 `SUMIF` over 2,000 rows add
  0.2 seconds to each change.

**Settled in delivery 7c2:**

- **Insert Function** (Shift+F3) is a window of its own, over the drawing:
  the nine groups, all the functions and the recent ones; a search by either
  name or by what a function does, accents and capitals ignored; and, for the
  one chosen, what it is for, what it asks for, an example and its result.
- **The examples are worked out,** by the evaluator and over the same small
  table for all, when they are shown. A test does it for every one of them,
  in both languages, so none says what it does not give.
- **Where a function goes:** where the cursor is, in place of what is
  selected, in the cell or in the formula bar. After a value or a cell a `+`
  goes first. A cell with no formula being written begins one, `=ROUND(`.
- **Commas** are shown between the values, in both languages, as cells show
  them; semicolons are read too.
- **The hint** is in the status bar, at its left, and lasts as long as the
  formula is written: what the function open at the cursor asks for and what
  the current value is, or the functions that begin with the letters typed.
- **Recent** keeps the last ten on this computer, those typed by hand too.
- **Show Formulas** writes them over the cells of the table selected, in the
  user's language. The drawing does not change, and nothing of it is saved.
- **Max and Min** are formulas of ours: AutoCAD's fields have no such
  functions, so AutoCAD and ProgeCAD show their results.
- **Number Rows** puts `=SERIAL()` in each data row, from the cell selected
  down, and *Serial* as heading where there was none. A column with something
  else in it is refused. A row put beside a numbered one takes its number.
  Totals and subtotals are not numbered.

### D8 — Excel and CSV

- **In:** a table is made from a sheet, or a range of it, of an `.xlsx`,
  or from a `.csv`, in the Insert Table dialog. It takes the values,
  merged cells and column widths. Excel's formulas come as their last
  values.
- **Out:** `TABLEEXPORT` writes a table to `.csv`, as AutoCAD's, or to
  `.xlsx`.
- **It is a copy, not a link.** Data links that update are left for later.
  Those a drawing has are kept as read (D2).
- The files are read and written in Python, with openpyxl, which the
  budget's export already uses. No new dependency is added. A file is data
  from outside: limits on its size, rows and columns are set, and nothing
  in it is run.

**Settled in delivery 8a,** a table from a file:

- **Where it is.** Insert Table asks for the file the first time "From Excel
  or CSV…" is chosen. The approved mockup shows the file's name under it. A
  button for another file, the sheet and its cells (`B2:F20`, or all of them
  when empty) are added to it. The dialog starts with the sheet Excel shows
  first.
- **What it takes.** The rows and the columns that say something, with the
  cells merged; the hidden ones stay out. In a sheet the numbers keep all
  their figures, and show their decimals, thousands, unit, currency or
  percentage as Excel's format says. With no format, or one a table does not
  have, as fractions and exponents, they have about ten figures, as Excel
  shows them. Dates come as texts, day first.
- **Texts stay texts.** One that begins with `=` makes no formula, and a code
  such as `001` is no number, whatever the table style.
- **CSV** is read with semicolons, commas or tabs, in UTF-8, UTF-16 or
  Windows-1252. With semicolons, a comma in a number is of its decimals.
- **Its columns** are as wide as the sheet's, in proportion: as many
  characters fit in them, and no number is cut. The dialog gives the average
  width, which can be changed. Those of a CSV file are as wide as their
  texts, up to 50 characters.
- **Its rows.** A first row with only one text is the title and the next one
  the header; if not, the first is the header. The dialog's cell styles
  change that. The rows can be numbered. A total adds up the columns that
  have numbers, in the format of their first one.
- **In a window,** the columns' width and the rows' height are fitted to it.
- **No cell opens for writing** after it is placed. The next table starts
  empty, with the sizes it had, and the dialog remembers only the folder.
- **Limits:** 20 MB a file, 60 MB once an Excel one is opened, 2,000,000
  merged cells, and those of a table, 256 columns and 100,000 cells.
- `-TABLE` does not ask for a file.
- **Cost,** on the development machine: a sheet of 100,000 cells is read in
  1 second and its table made in 0.9. One of 1,950 cells is shown in 5 ms and
  made in 10. The dialog and the other tables take the same as before.
  On the reference machine (the same report): 100,000 cells read in 1.5
  seconds and made in 1.3; 1,950, made in 18 ms.
- Still to be checked in ProgeCAD and AutoCAD.

**Settled in delivery 8b,** `TABLEEXPORT` (`EXPORTATABLA`):

- **Where it is.** It writes the table selected, or one picked. "Export
  Table…" in the right-click menu of the cells writes theirs. It has no icon.
  The Save dialog suggests the names of the drawing and of the table, which is
  its title. Without an interface, the file's name is typed.
- **To Excel go the values,** not only what the cells show: a number with all
  its figures and an Excel format that shows it as the cell does, with its
  currency, unit or percentage. Dates go as dates, but those before March 1900
  as texts, and `TRUE` and `FALSE` as truth values. A code such as `001` stays
  a text, and so does one that begins with `=` and is no formula.
- **Formulas stay formulas,** each with what it gives, for the programs that
  do not work them out. `NE(a,b)` goes as `a<>b`. Those Excel does not have go
  as their values: `SERIAL()`, the functions of blocks, and the ones that name
  cells past Excel's last.
- **How it looks:** fills, the color, emphasis and size of the texts, their
  alignment, turn and indent, merged cells, and columns in which as many
  figures fit, and no number is cut. The borders do not go. A block's picture
  leaves its cell empty.
- **CSV is what the cells show,** as AutoCAD's `TABLEEXPORT` writes it. A number
  alone goes with no thousands separator; one with a currency or a unit goes
  as it is shown. When the drawing's currencies have a decimal comma, so do
  the numbers alone, with semicolons between the cells. It is UTF-8 with its
  mark, so that Excel reads the accents.
- **Checked** in LibreOffice: 386 formulas with the 122 functions give there
  what they give here.
- **Cost,** on the development machine: a table of 25,000 cells is written to
  Excel in 0.6 seconds and to CSV in 0.05.
  On the reference machine (the same report), 0.9 seconds and 0.11.
- Still to be checked in Excel.

### D9 — Tables made from the drawing's blocks

The maintainer asked for it on 2026-12-23, for budgets and for the symbol
legends of the drawings, and approved its mockup the same day (the canvas
board *Tabla-insertar*), to try it in `main` and improve it from there. It
replaces the first idea of this ADR, a picture of the budget that a command
made again.

- **What it is.** A table with a row for each block placed in model space,
  with its picture, its data (ADR 0027) and its quantity. The quantity is
  the budget's (ADR 0028): nested references count.
- **It is live.** The table is made again inside the change that touches
  what it shows (ADR 0056 D2): a reference placed, copied or erased, a
  block's data, its drawing or its name, or the currencies. A new block
  enters by itself, and one with no references left goes out. It is the
  same undo step as the change.
- **Templates:**
  - *Budget:* number, item, picture, code, type, model, material, supplier,
    unit, quantity, unit cost and amount;
  - *Legend:* picture and type;
  - *Quantities:* number, picture, code, type, model, material, unit and
    quantity;
  - the user's own, saved from the window below, on this computer.
- **The fields** are the block's data: code, name, category, subcategory,
  type, model, material, supplier and unit cost; and the table's own: number,
  item, picture, unit, quantity and amount. Besides, columns of free text.
- **Two ways of numbering.** *Number* runs 1, 2, 3… over every block, so
  the last one says how many there are. *Item* follows the budget: 1 a
  category, 1.1 a subcategory, 1.1.1 a block. A block without a cost has no
  item, as in the budget.
- **Its rows** go by category and subcategory, by category, subcategory,
  material or supplier alone, or with no groups. Within a group they go by
  type, code, quantity, cost, or by hand. Group headings, subtotals and the
  total can be left out. Amounts are never added across currencies: a
  subtotal or a total has a row for each. Blocks without a cost go apart at
  the end, with the others, or are left out.
- **The same numbers as the Budget panel.** Its template gives the panel's
  groups, order, numbers, amounts and totals; a test compares them.
- **Configure Block Table,** a window that opens from a gear beside the
  option in Insert Table, and from the table's own tab:
  - a tick for each field, all in sight, those of the block and those of the
    table apart. A field ticked enters where it belongs;
  - the table itself as preview, where fields, rows and groups are dragged
    to their place. A click on a picture chooses another block for the row;
  - the heading and width of a field, the height and turn of the pictures,
    the categories shown, and the rows taken out, which can be put back.
- **Choosing a block:** a search box that lists the blocks and finds any
  word in any of their data, accents and capitals ignored; four filters,
  category, subcategory, material and supplier, each with only what the
  others leave; and the blocks' pictures. It opens among the blocks like the
  one there is. A click shows the block and its data in the table at once,
  with the window still open; Cancel puts back what there was. A block that
  has its row already is refused.
- **A cell made from a block is changed in the block.** A double click on it
  opens that datum in the block's data; on a picture, the choice of a block;
  on a quantity, it says where it comes from.
- **What the user adds stays.** Free columns and rows added by hand are
  written as any cell. A row goes along with the one it followed, and its
  amount is in the subtotal. Texts of the title and of the column headings,
  widths, heights and formats are the user's too.
- **The key is the block's name,** never its code: a code is optional, and
  other programs can repeat one (ADR 0027 D9). Renaming a block renames it
  in the table.
- **How it is kept.** The cells hold their values and pictures, so AutoCAD
  and ProgeCAD show the table whole. What makes it live goes in an XRECORD
  of the table's extension dictionary, `ARQSTUDIOCAD_BLOCKTABLE`: a format
  version, then name–value pairs, as the block data's; pairs a version does
  not know are kept. It holds the configuration, which block each row is,
  which field each column is, and the words the table writes (*Subtotal*,
  *Total*), in the language it was made in.
- **Changed by another program,** its rows or columns may no longer be the
  ones recorded. Then it stops being live and stays as it is: nothing the
  user wrote elsewhere is lost. Opening a drawing changes nothing.

**Settled in delivery 4b:**

- Insert Table offers the option with a list of the three templates. The
  window's other groups are greyed: the template brings columns and rows. The
  gear came with the window it opens (4c).
- The table is placed at a point, its lines following the cursor. It takes
  the table style chosen.
- A cell with no datum of its own, such as a heading, the quantity or the
  picture, answers a double click with a message that says where it comes
  from; since 4c, a picture opens the choice of a block.
- It is live in model space and in a layout, not inside a block. Exploding
  it leaves references of the blocks, which then count as any other.
- A failure to make it again never stops the change that caused it: the
  table stays as it was.
- **DWG 2000.** The codec writes no table styles in a DWG 2000 that was not
  read from one. Opened again, such a table is drawn from its block, is not
  written in and is not live. Other versions keep it.
- **Cost,** with 3000 references of 60 blocks and 20 000 lines, on the
  development machine: a change that touches no block, or that moves one, costs
  the same as without the table; one that places, erases or edits a block
  takes 35 ms, against less than 1 ms. On the reference machine 55 ms, the
  others the same ([report](../../testing/reference-machine/2026-12-27/tables.txt)).
- Rows added by hand between the blocks', and their amounts in the
  subtotals, need rows inserted (delivery 5).

**Settled in delivery 4c:**

- **Two ways in.** The gear beside *From the blocks* configures the table
  about to be placed. The command `BLOCKTABLE`, in Spanish `TABLABLOQUES`,
  configures one there is, as one undo step, until the Table Editor tab
  (delivery 5) offers it too.
- **The preview** is the table itself, drawn by the core as it would be
  placed: a table there is shows its own style, scale, formats and the rows
  the user added. It shrinks to fit while its texts can be read, and scrolls
  from there on. Its columns, rows and groups are chosen and carried by their
  grips, or with the arrow keys and the buttons under it.
- **A block's picture,** double-clicked in the drawing or clicked in the
  preview, opens the choice of a block, with filters by category,
  subcategory, material and supplier. Each block clicked is seen at once in
  the table; Cancel leaves it as it was. A block has one row at most.
- **Own templates** are kept in the user's settings, not in the drawing, and
  come after the built-in ones in both windows. Saving under a name there
  is replaces it. There is no way to delete one yet.
- What was configured is remembered for the next TABLE in the same drawing.
  In another one, whose blocks are others, the template is, without it.
- **Cost,** with the same drawing as in 4b, on the development machine: the
  window opens in 76 ms, a change takes 80 ms and the choice of a block opens
  in 24 ms. The preview waits until the typing of a text ends.

### D10 — Blocks in cells

- A cell can hold a block of the drawing, as AutoCAD's: fitted to the cell,
  within its margins, or at a scale; with its turn and its alignment.
- The generator (D2) draws it as a reference of the block in the table's
  own block, so it is the block as it is now, not a copy.
- **In any table,** once formulas are made (D7), a cell can also hold a
  block tied to the drawing, and the cells beside it its data: `BLOCK("name")`,
  `BLOCK.DATA(cell;"Material")` and `BLOCK.COUNT(cell)`, in Spanish `BLOQUE`,
  `BLOQUE.DATO` and `BLOQUE.CANT`. The choice of a block and the list of data
  are in the group *Blocks* of the Table Editor tab.
- The values of a block's attributes are kept and shown; editing them waits
  for attributes (04.10). A cell with several contents is kept as read and
  drawn from its stored block.

**Settled in delivery 7c3:**

- **Three functions more,** 125 in all, in a group of their own, *Blocks*.
  `BLOCK("name")` draws the block in its cell, fitted, as AutoCAD's cells
  with a block, so AutoCAD and ProgeCAD show it. Our formula stays beside it,
  as those AutoCAD cannot read (D7).
- **The data** are Name, Code, Type, Category, Subcategory, Model, Material,
  Supplier and Cost. A drawing keeps these English words; the interface shows
  and takes the user's. A cost is a number with two decimals, without its
  currency; what a block does not say is an empty text.
- **`BLOCK.COUNT`** gives the budget's quantity: those inside other blocks
  count too.
- **A block is a text,** its name, for the other functions. One put in a cell
  by AutoCAD serves `BLOCK.DATA` and `BLOCK.COUNT` as well. One the drawing
  does not have is an error, `####`, until it has it.
- **The table follows the drawing** in the same change, and undo step, that
  adds, deletes, draws again, renames or gives data to a block. A table
  inside a block follows nothing until the block is edited.
- **Block in Cell** opens the choice of a block of D9, now for a cell: each one
  picked is seen in the table, and Cancel leaves it as it was. The row grows
  to the height of the pictures of D9 when it is lower. On a picture of a
  table made from the blocks it changes the row's block, as a double click.
- **Data from the Block** writes, in each row selected, a datum of the nearest
  cell of the row with a block, or how many there are.
- **Configure Block Table** has its button in the group, on only in a table
  made from the blocks.
- **Cost:** in a table with 300 blocks and 600 of their data, a change that
  touches a block takes 30 ms more. The other changes take the same as
  before.

### D11 — What waits

- text formatted inside a cell, with the formatted MTEXT editor;
- table breaks, data links that update, and DATAEXTRACTION (04.10);
- fields other than formulas;
- annotative tables (04.16).

A drawing that has them keeps them (D2).

**A Table Manager** also waits, for a milestone of its own (the
maintainer's idea, 2026-12-23): a panel that gathers every table of the
drawing, and tables that take data from one another, as those of a database.
It is not designed here. So that it fits later:

- the evaluator reads cells through one interface, which says which table a
  cell is in, and not only its row and column;
- the formula syntax keeps Excel's `Name!A1` free. Until then it is an
  error, `####`;
- what depends on what is worked out in the document's dependency graph
  (ADR 0046, ADR 0056), which already crosses objects, and not inside each
  table.

**Tables made from a block's attributes** wait too, for attributes (04.10)
and above all for dynamic blocks (04.11) (the maintainer's request,
2026-12-23): a door schedule, for example, with a row for each mark or each
width, taken from the references in the drawing. They are not designed
here. So that they fit later, whatever makes a table from the drawing's
blocks, the budget (D9) first, follows these:

- a row stands for a group of references, found by a key. Today the key is
  the block's name. Later it can add the values of attributes or
  parameters, so one block can give several rows, or one per reference;
- a column says where its value comes from: the block's data (ADR 0027),
  which every reference shares, or, later, an attribute or a dynamic
  block's parameter, which each reference has as its own. An attribute's
  tag never hides a datum of the same name;
- a dynamic block's references count under the block's own name, and not
  under the anonymous block (`*U…`) that holds each variation;
- a cell tied to an attribute has several references behind it when they
  share a row. Whether writing in it changes them all is decided then.

### D12 — Deliveries

One pull request each, or two when one grows. Deliveries 2 to 6 are in the
maintainer's order (2026-12-23). The order of the extras, 7 to 11, is
proposed here.

1. **This ADR,** with the roadmap's row 04.18. The first release becomes
   04.19.
2. **Tables read from a drawing** (D1), drawn from their block and handled
   as a whole.
3. **TABLE** (D3): 3a, the generator, `-TABLE` and the metric style;
   3b, the dialog, its mockup approved first, the ribbon and the menu.
4. **Writing in the cells** (D4), with `TABLEDIT`.
5. **Rows, columns and cells** (D5): the Table Editor tab with the groups
   made so far, the menu, grips and Properties; the fill handle, copying and
   pasting with Excel, sorting, and Group Order. 5a, the tab, rows, columns,
   merging and alignment, selecting, the menu and the formula bar; 5b, Format
   and Number; 5c, the clipboard, the format painter, filling, sorting and
   Excel; 5d, grips and Properties; 5e, wrapping, center across and
   justify; 5f, lists and indents; 5g, Group Order. The other groups come with their deliveries.
6. **The Table Style manager** (D6): 6a, the manager, its mockup approved
   first; the predefined designs, in two: 6b1, the Design group; 6b2, the
   Insert Table dialog.
7. **Formulas** (D7): 7a, the evaluator, the formulas AutoCAD understands
   and AutoSum; 7b, the total row and Subtotals; 7c, the function library, in
   three: 7c1, its functions; 7c2, its window; 7c3, those of blocks.
8. **Excel and CSV** (D8), in two: 8a, a table from a file; 8b,
   `TABLEEXPORT`.
9. **The budget as a table** (D9): now 4b and 4c.
10. **Blocks in cells** (D10): now 4b, 4c and 7c.
11. **Conditional formatting** (D13). It needs the evaluator (7a), and can
    come at any time after it.

**Tables made from blocks go before 5** (the maintainer, 2026-12-23, to try
them soon). They need no formulas. Their deliveries:

- **4b.** A block in a cell (D10) and the live table (D9), with the three
  templates in Insert Table;
- **4c.** Configure Block Table and the choice of a block;
- **7c** brings the functions `BLOCK`, `BLOCK.DATA`, `BLOCK.COUNT` and
  `SERIAL` for any table.

They replace 9 and 10.

From delivery 3 on, a table made here is opened in ProgeCAD, on the
Windows laptop, before its delivery is taken as done.

### D13 — Conditional formatting

The maintainer asked for it on 2026-12-23, with Excel's rules manager as the
reference. A rule gives a format to the cells of a range that meet it.

- **The six types of Excel's:** all cells by their values (data bars, scales
  of two or three colors, icon sets); cells that contain a value, a text, a
  date, a blank or an error; the top or bottom ones, by number or percentage;
  above or below the average; unique or duplicate; and a formula.
- **What a rule can give:** text color, fill, outline, bold, italic,
  underline, strikethrough and a number format.
- **The Conditional group** (D5) has New Rule, Manage Rules, and lists that
  give a rule in one click: highlight, top and bottom, bars, scales, icons and
  clear. The manager lists the rules of the selection or of the table. It
  makes, edits, copies, deletes and orders them, and sets the cells each
  applies to and whether it stops the ones after it.
- **Several rules in one cell:** they are read in order. The first to set
  something wins, and what it does not set is left to the next.
- **Rules follow the table.** Inserting or deleting rows and columns changes
  their ranges and their formulas, and the format painter copies them. Rows
  of totals and subtotals stay out of a rule given to data, so that a total
  does not flatten the bars.
- **Worked out in the core,** in the change that touches the table, by the
  evaluator of D7. The generator (D2) draws the result.
- **How it is kept.** AutoCAD's tables have no conditional formatting. The
  rules are kept in the table's extension dictionary, under our name, with
  the same check as our formulas (D7). The colors, bold and italics they give
  are written as the cells' own format, and what the cell had before is kept
  beside the rule.
- **To be checked in its delivery:** bars and icons have no place in a cell's
  format. Ours draws them in the table's block, which other programs show
  until they make the block again. If AutoCAD or ProgeCAD loses them on
  opening, the manager says so.

**Settled in delivery 11a,** the core of it. The Conditional group and its
windows are 11b, and what other programs see of it is 11c:

- **How the rules are kept.** An extension record of the table has them one
  after another, each as pairs of a name and a value, which the Python API
  gives and takes as they are. A table has at most 256 rules. A copy of the
  table has them too, in another drawing as well.
- **The cells are not changed.** The rules are worked out each time the
  table's block is made, and only the block shows what they give. A cell's own
  format is under its rules and comes back when they go. For now, a program
  that makes the block again loses what they give. 11c writes the colors,
  bold and italics in the cells for those programs.
- **Which one wins.** The rules are read in order, thing by thing. Without a
  color of its own for the text, a rule with a fill shows it dark or light,
  whichever is read best.
- **What is compared.** Numbers with numbers and texts with texts, whatever
  their capitals; `Text that contains` leaves out accents too. A percentage and
  an amount of money are numbers. Dates are known by how they are written, or by
  the function that gives them. "Today" is the day the table was last changed,
  as `TODAY()`.
- **Formulas of a rule** are written for its first cell, and the cells they name
  move with each of the others, as in Excel. They do not have `SERIAL()` nor the
  functions of blocks. A rule whose formulas would read tens of millions of
  cells gives nothing.
- **The ranges.** Rows put just after a rule's cells are its own when they are
  the table's last or go over a total. Totals and subtotals never make a
  range longer. In a table made from blocks, a range that began or ended with
  the first or the last block goes on doing so.
- **Pasting and filling** bring no rules, and the cells keep those of their
  place. The format painter copies them. Sorting moves the rows, not the rules.
- **How it is drawn.** A bar is a gradient hatch, or a solid fill, from the
  axis on, red under 0. An icon is as high as a letter and a fifth, at the
  left; a text that begins there starts after it. The line round a cell goes
  over the table's. All in true color, so a plot style by color leaves them
  as they are. The drawing area now shows struck through any text that is so
  from beginning to end.
- **Cost,** on the development machine: a table without rules is made as fast
  as before. With rules on all of its 10,000 cells, changing one cell takes
  from 1.1 times as long, with a formula, to 2.8 times, with icons in all of
  them (0.08 s and 0.22 s). On the reference machine (the same report), from
  1.22 to 2.06 times (0.25 s and 0.42 s).

## Consequences

- Drawings with tables look as they do in AutoCAD from delivery 2, and
  different from today.
- Tables bring the application's first editor inside the drawing. The
  formatted MTEXT editor can later stand on it.
- Drawing a table now draws its whole block, a line for each side of each
  cell. The cost with large tables is measured before and after, and on
  the reference machine. There, up to delivery 7c3
  ([report](../../testing/reference-machine/2026-12-27/tables.txt)): a tool takes
  38 to 69 ms in a table of 2,000 cells, and writing in one of 20,000, 459 ms,
  173 since its box is known without keeping all it draws
  ([report](../../testing/reference-machine/2026-12-27/table-cell.txt)). Those of 6, 8 and 11a
  ([report](../../testing/reference-machine/2026-12-27/tables-2.txt)) take
  nothing from what was there. A delivery after these is left for later, when
  the maintainer arranges it; no pull request waits for it.
- The generator is a second one beside the dimensions'. What they share,
  replacing an anonymous block in a change, becomes one piece of code.
- A change that touches a block counts the drawing's references again when a
  table is made from them. Its cost is measured with a large drawing; a
  drawing with no such table pays nothing.
- The milestone has more deliveries than any other of phase 04 besides
  dimensions. The first release waits for it.
