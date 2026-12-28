# 0074. Plotting to PDF

Date: 2026-12-28 · Status: Proposed (points I1 to I8 wait for the maintainer, on an interactive mockup) · Milestone 04.6 · Builds on [0002](0002-dwg-native-format.md), [0047](0047-lineweight-display.md) (lineweights), [0048](0048-transparency-display.md) (transparency), [0071](0071-color-selector.md) D4 (index and true colors plot differently), [0072](0072-layouts.md) (layouts, whose scene this plots)

## Context

A drawing is handed over as a PDF. The sheets can be made since ADR 0072;
nothing takes them out of the application yet.

What decides how a sheet looks on paper is its **plot style table**. With
AutoCAD's `.ctb`, each of the 255 index colors is a pen: it says the color and
the width that color is plotted with. An architect draws in many colors and
plots in black, with the widths the colors stand for.

### What ours has today

- **The scene of a sheet** in `arq-render`: the paper, its viewports at their
  scale, clipped and with their layers. ADR 0072 D10 made it to be plotted.
- **The page of each layout** is read, kept and edited: paper, margins and
  which way it lies. Its printer and its plot style table are kept and shown,
  and cannot be chosen.
- **Each layer says whether it is plotted**, and it can be changed. Nothing
  obeys it, as nothing is plotted.
- **Letters are lines**, drawn in the built-in font until 04.7.

### What the drawings hold

The read-only probe of ADR 0072, on 22 drawings: 17 of Autodesk's samples and
5 of the maintainer's (never copied; only counts are given).

| | Autodesk's | The maintainer's |
|---|---|---|
| Layouts, without Model | 30 | 14 |
| That name a plot style table | 13 | 10 |
| Of those, a `.ctb` / a `.stb` | 13 / 0 | 10 / 0 |
| Of those, one that no program brings | 5 | 8 |
| Drawings with true colors | 5 of 17 | 2 of 5 |

- **A drawing keeps only the table's name.** Thirteen of the 23 are an
  office's own: without its file, nothing says how the sheet is plotted.
- **Nobody uses the tables by name** (`.stb`) in these drawings.
- **One drawing in three has true colors**, which a `.ctb` says nothing of.

A `.ctb` was read too, 24 of them, installed by three programs or made by the
maintainer: a short heading and a text compressed with zlib. For each color it
says the color, dithering and greyscale, the screening, the width, the linetype
and how ends and corners are. An office's own table turns 249 colors to black
and leaves 6 as they are.

### How AutoCAD and ProgeCAD do it

AutoCAD was studied in Autodesk's published help, ProgeCAD 2026 in the help it
installs. Neither was run for this.

| Step | AutoCAD | ProgeCAD | Ours |
|---|---|---|---|
| Plotting one sheet | PLOT, a window with some twenty settings | The same; also PRINT | One window, with the sheet always in view |
| Seeing it first | Preview, another screen; Esc comes back | PPREVIEW, the same | The view beside the settings, always up to date |
| Several sheets | PUBLISH, another window, with its own list | The same | The same window: the sheets are ticked |
| One PDF or one each | An option of PUBLISH | The same | A choice in the same window |
| Plot style table | Chosen in a list, edited in a window of its own | The same; tables are created with a wizard | Chosen in a list, edited in place, the sheet changing meanwhile |
| A table that is not there | Marked as missing in the list (to confirm) | Not found in its help | Said before plotting, with what to do |
| Layers in the PDF | An option | An option | On, and can be turned off |
| Plotting the model | Limits, extents, window or display, at a scale | The same | Extents, window or what is seen, at a scale |

## Proposal

### D1 — One window, and the sheet always in view (I1)

- **PLOT** (`PRINT`, Ctrl+P, the Layout tab, the menu of the tabs) opens one
  window: at the left the drawing's
  sheets, with a tick each; in the middle, the one chosen as it will be
  plotted; at the right, its settings.
- It opens on the tab in front, ticked. **All the sheets** ticks them all.
- **The view is not a drawing of the screen:** it has the table's colors and
  widths, and leaves out what is not plotted. It zooms with the wheel.
- **PREVIEW** and **PUBLISH** are other names of the same window: PUBLISH opens
  it with every sheet ticked. EXPORTPDF is the same.
- **-PLOT** asks the same on the command line, for scripts.

### D2 — Plot style tables, AutoCAD's own files (I2)

- **`.ctb` files are read and written**, so an office uses the ones it has, and
  AutoCAD and ProgeCAD open ours.
- **They live in the user's folder** of the application, with a button to bring
  others in: one file, or a whole folder. They are copied; the original is not
  touched.
- **Ours come with the application**, made by us: None (the drawing's own
  colors), Monochrome, Grayscale, and Screening at 25, 50 and 75 %.
- **In the drawing, only the name**, as AutoCAD keeps it. Choosing it is an
  edit of the sheet, with its undo step. One button gives it to every sheet.
- **A table that is not there is said**, in the window and before plotting,
  with three ways out: find its file, choose another, or plot with the
  drawing's colors. The name stays in the drawing until another is chosen.
- **`.stb` tables are kept as read.** A drawing that uses them says so, and is
  plotted with its own colors. Honouring them comes later, if a drawing asks.

### D3 — A table is changed while the sheet is seen (I3)

- A button beside the list opens the table in the place of the settings, so
  that it never covers the sheet: its colors, **first those the
  sheet uses**, with how many objects each has; all 255 when asked.
- For each color, or several at once: the color it is plotted in (the object's,
  black, or any other), its width (the object's, or one of the list) and its
  screening.
- The sheet behind changes at once. Save keeps it in its file, Save As in
  another. **The tables that come with the application are not changed:** they
  are saved as one's own.
- What we do not edit, such as the ends and corners or the linetype, is
  honoured, or at least kept.
- **True colors are not in the table** and are plotted as they are (ADR 0071
  D4). The window says how many objects have them, for it is the usual surprise
  of a sheet that should be black.

### D4 — The sheet, as it will be plotted (I4)

- **A button, As Plotted,** in the Layout tab: the sheet is seen with its
  table's colors while one works on it. AutoCAD hides it in the page setup
  (Display plot styles), and it is kept in the same place of the file.
- Off, as in both programs, until it is turned on.

### D5 — Model space (I5)

- It is one more in the list, called Model, and is not ticked with the others.
- **What is plotted:** the extents, a window chosen with two corners on the
  drawing, or what is seen.
- **Its paper and its scale:** fitted to the paper, or one of the drawing's
  scales, said as 1:100 (ADR 0073). It is centred. When it does not fit, the
  window says so before plotting and names the largest scale that does.

### D6 — The PDF (I6)

- **Lines are lines**, at their true width, and circles stay round however
  close one looks. Only shaded viewports are pictures, at 300 dpi.
- **At its size:** a sheet of 594 × 420 is a page of 594 × 420 mm, and is
  measured on paper with a ruler.
- **The drawing's layers are the PDF's**, and the reader turns them on and off.
  Unticking it leaves them out, for who should not see their names.
- **Letters are lines** until 04.7 brings the fonts. Then they are text, which
  can be searched and copied, in the same file.
- **One file with a page for each sheet**, or one for each. Named after the
  drawing, and the sheet when there are several; beside the drawing. Writing
  over another asks first.
- **It is written whole or not at all:** to a temporary file first, as drawings
  are saved (ADR 0002).
- **When it is done** it offers to open it. A table that was missing is said
  again there.

### D7 — What is honoured

- A layer that is not plotted, and Defpoints, are left out. So is the border of
  a viewport in such a layer.
- What the page of a sheet says about lineweights, transparency, plot styles
  and what goes on top, as it was read. In the window they are three boxes:
  lineweights, transparency and plot styles.
- The hidden lines and visual style of each viewport, as they are seen.

### D8 — Printers come later (I7)

- This milestone makes PDF. A printer's name in a drawing is kept as read.
- To print on paper, the PDF is opened and printed from its reader, at its
  real size. Printers and plotters of the system, copies, stamps and named
  page setups come later, if they are missed.

### D9 — Made in Rust

- **A crate of its own, `arq-plot`,** after `arq-render`: it takes the scene of
  a sheet and a table, and gives the bytes of a PDF. It draws nothing on its
  own, and knows neither Python nor Qt.
- **The view uses the same colors:** the table goes into the scene as the
  layers' colors do, so the CPU, the card and the PDF cannot disagree.
- **Two libraries to add, under the rule for new technologies:**

| | Licence | For | Judged |
|---|---|---|---|
| [`pdf-writer`](https://github.com/typst/pdf-writer) 0.16 | MIT or Apache-2.0 | Writing the file: its objects, pages and streams | Chosen. Small (four dependencies), from Typst; layers are written with its general objects |
| `flate2` | MIT or Apache-2.0 | zlib, for the `.ctb` and the PDF | Chosen. Already in our lock file through others |
| [`krilla`](https://github.com/LaurenzV/krilla) | MIT or Apache-2.0 | The same, at a higher level, with fonts | Not chosen: many more dependencies, and no layers found in its documents. Its pieces for fonts are looked at with 04.7 |
| Qt's own PDF writer | LGPL | Painting a widget into a PDF | Not chosen: it would be another way of drawing, in Python, and has no layers |

### What it costs

Nothing at start-up or while drawing: the crate is used when the window opens.
The view is one more sheet on the screen. How long the PDF of a large sheet
takes, and how big it is, is measured with delivery 2.

## Deliveries (I8)

Each its own pull request, with its tests.

1. **Tables:** `.ctb` files read and written in the core, ours made, and As
   Plotted in the Layout tab.
2. **The PDF of a sheet:** `arq-plot`, with its lines, fills, layers and
   shaded viewports; the Python API and `-PLOT`.
3. **The window:** the sheets, the view and the settings; several sheets;
   missing tables.
4. **Changing a table.**
5. **Model space.**

Left for later: printers, stamps, named page setups, `.stb` tables, PDF/A,
and links or bookmarks between sheets.

## Sources

Autodesk's help, read on 2026-12-28: "Plot Dialog Box" (2015 to 2027), "Export
to PDF Options Dialog Box" and "PDF Options Dialog Box" (2016 to 2027),
"Publish Dialog Box" (2015 to 2027). ProgeCAD 2026's installed help: printing a
drawing, print style tables, previewing, and publishing a sheet list. Nothing
was copied from them: only what each step does is told.

## Consequences

- A sheet leaves the application, and in black: the one thing that still
  forced opening another program.
- An office brings its tables once, and its drawings are plotted as always.
- **To check in ProgeCAD:** a table of ours opened there, and the same sheet
  plotted by both, compared. What only AutoCAD can show is "to confirm".
