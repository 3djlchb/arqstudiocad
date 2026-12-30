# 0074. Plotting to PDF

Date: 2026-12-28 · Status: Accepted (maintainer, 2026-12-28: B1 to B4, C1 to C6, I2, I4, I6 to I8, K1 to K4, P1 to P4 and T1 to T4, on an interactive mockup) · Milestone 04.6 · Builds on [0002](0002-dwg-native-format.md), [0047](0047-lineweight-display.md) (lineweights), [0048](0048-transparency-display.md) (transparency), [0071](0071-color-selector.md) D4 (index and true colors plot differently), [0072](0072-layouts.md) (layouts, whose scene this plots)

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
- **The codec reads and writes the rest of a page setup**, of a layout or with a
  name of its own: the table, the area, the scale, the offset, the turn and the
  options. Nothing uses them yet.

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
| Plotting one sheet | PLOT, a window with some twenty settings | The same; also PRINT | The same groups, with the sheet always in view |
| Seeing it first | Preview, another screen; Esc comes back | PPREVIEW, the same | The view beside the settings, always up to date |
| Several sheets | PUBLISH, another window, with its own list | The same | The same window: a list unfolds and the sheets are ticked |
| Settings with a name | Page setups, kept in the drawing | The same | The same |
| One PDF or one each | An option of PUBLISH | The same | A choice in the same window |
| Plot style table | Chosen in a list, edited in a window of its own | The same; tables are created with a wizard | Chosen in a list, edited in place, the sheet changing meanwhile |
| A table that is not there | Marked as missing in the list (to confirm) | Not found in its help | Said before plotting, with what to do |
| Layers in the PDF | An option | An option | On, and can be turned off |
| Plotting the model | Limits, extents, window or display, at a scale | The same | Extents, window or display, at a scale |

## Two windows were tried

Both on an interactive mockup:

- **A:** the sheets in a list at the left, the view in the middle and few
  settings at the right.
- **B:** the groups of ProgeCAD's Print window, which are AutoCAD's too, in the
  look of our own dialogs, with the view beside them.

**B is chosen** (B1, maintainer, 2026-12-28): who comes from either program
knows it at once, and nothing it asks is missing, such as the offset, a window
on a sheet or settings with a name. What A had is kept in it: the view always
there, several sheets in the same window, and a missing table said beforehand.

## Decision

### D1 — One window, in groups, and the sheet always in view (B1, B2)

- **PLOT** (`PRINT`, Ctrl+P, the Layout tab, the menu of the tabs) opens one
  window for the tab in front, which its title names. The settings are at the
  left, in framed groups as in our style dialogs; the sheet is at the right.

| Group | What it holds |
|---|---|
| Page setup | One of those kept in the drawing, and Add |
| PDF | The file's name, the drawing's layers, open when done |
| Paper | Its size, portrait or landscape, upside down |
| Plot style table | The table, the button that opens it, Use on All Sheets, Bring In |
| Plot area | What is plotted, its two corners, and picking them on the drawing |
| Plot scale | Fit to paper, a scale of the list, or how much a millimetre is |
| Plot offset | Centred, or X and Y |
| Plot options | Lineweights, scaling them with the sheet, plot styles, transparency, keeping the changes |

- **The view is not a drawing of the screen:** it has the table's colors and
  widths, and leaves out what is not plotted. It follows each setting at once,
  zooms with the wheel, and **Enlarge View** gives it the whole window.
- **Several Sheets** unfolds a list with a tick for each sheet and one for
  Model, All the Sheets, and one file or one for each. Each sheet keeps its own
  settings; the one chosen in the list is the one seen and set.
- **What goes wrong is said over the view, with a button that mends it:** a
  table that is missing, a sheet that does not fit, an offset that takes part of
  it off the paper.
- **PREVIEW** opens it with the view enlarged, **PUBLISH** with every sheet
  ticked. EXPORTPDF is the same as PLOT.
- **-PLOT** asks the same on the command line, for scripts.
- **Left out until they work (B2):** printers and copies, shaded viewport
  options and the plot stamp. What a drawing says of them is kept as read.

### D2 — Plot style tables, AutoCAD's own files (I2)

- **`.ctb` files are read and written**, so an office uses the ones it has, and
  AutoCAD and ProgeCAD open ours.
- **They live in the user's folder** of the application, with a button to bring
  others in: one file, or a whole folder. They are copied; the original is not
  touched.
- **Ours come with the application**, made by us: None (the drawing's own
  colors), Monochrome, Grayscale, and Screening at 25, 50 and 75 %.
- **In the drawing, only the name**, as AutoCAD keeps it. It is kept with the
  sheet's other settings (D6). One button gives it to every sheet.
- **A table that is not there is said** over the view, before plotting, with
  three ways out: find its file, choose another, or plot with the drawing's
  colors. The name stays in the drawing until another is chosen.
- **`.stb` tables are kept as read.** A drawing that uses them says so, and is
  plotted with its own colors. Honouring them comes later, if a drawing asks.

### D3 — A table is changed while the sheet is seen (B1)

- A button beside the list opens the table in the place of the settings, so
  that it never covers the sheet: its colors, **first those the sheet uses**,
  with how many objects each has; all 255 when asked.
- For each color, or several at once: the color it is plotted in (the object's,
  black, or any other), its width (the object's, or one of the list) and its
  screening.
- The sheet beside it changes at once. Save keeps it in its file, Save As in
  another. **The tables that come with the application are not changed:** they
  are saved as one's own.
- What is hardly used, the pen, the virtual pen, dithering, the linetype's
  adjustment and the fill, is folded under More Properties (T2). What we do not
  honour is kept.
- **A table is made in one window** (T1), not in a wizard of four steps. It
  begins as offices have it: colors 1 to 249 in black, and 250 to 255 in their
  own.
- **The tables are managed in the same place** (T4): made, changed, renamed,
  copied, brought in and removed.
- **True colors are not in the table** and are plotted as they are (ADR 0071
  D4). The window says how many objects have them, for it is the usual surprise
  of a sheet that should be black.

As programmed (delivery 5):

- The editor takes the place of the settings in the Plot window and in the one
  that writes a page setup, whose buttons wait for it; Esc leaves it and not
  the window. STYLESMANAGER opens the manager, and from it the editor beside
  the sheet in front; `-STYLESMANAGER` asks on the command line.
- **What is honoured** in the PDF and in its view: color, grayscale, screening,
  width, and now the linetype, the ends and the corners of lines. A table's
  linetype is as long on any paper, at any scale. The numbers are those of the
  file; how long each dash is, no program says, and is ours.
- **What is only kept:** the fill, dithering, the linetype's adjustment and the
  pens. PDF has no diamonds: an end is drawn square, and a corner cut off.
- On the screen, a layout seen as plotted keeps the linetype of its objects.
- **A table renamed** is named so by the layouts and page setups of the open
  drawing that use it, in one undo step. Undoing it brings back the name, not
  the file's. One removed goes to the recycle bin, and what names it still
  does.
- The colors of the sheet are counted once, on a thread, when the editor opens.

### D4 — The sheet, as it will be plotted (I4)

- **A button, As Plotted,** in the Layout tab: the sheet is seen with its
  table's colors while one works on it. AutoCAD hides it in the page setup
  (Display plot styles), and it is kept in the same place of the file.
- Off, as in both programs, until it is turned on.

### D5 — What is plotted, at what scale and where (B1, B4)

- **Area.** Of a sheet: Layout (the whole sheet, the first choice), Extents or
  Window. Of the model: Extents, Display (what is seen) or Window. A window is
  picked with two corners on the drawing, or its corners are typed.
- An area that a file brings and we do not offer, limits or a named view, is
  plotted as the extents. The window says so, and it is kept until changed.
- **Scale.** Fitted to the paper; one of the list, said as 1:100 for the model
  (ADR 0073); or how much of the drawing a millimetre is. When it does not fit,
  the window offers to fit it and, for the model, the largest scale that does.
- **Offset.** Centred, or X and Y in millimetres from the lower left corner of
  what can be printed.
- **A sheet on another paper:** an A2 plotted on A3 is reduced to 71 %, and the
  window says how much. Its size in the drawing does not change. A plan at 1:50
  is no longer at 1:50 on that paper, so a notice says at what scale it comes
  out. AutoCAD fits a window but not a whole layout: see D6 for how it is
  written.
- **Scaling the lineweights** makes them thinner with a reduced sheet. It has no
  effect at 1:1.

As programmed (delivery 7), for the model:

- With no layout in front, PLOT, PREVIEW and -PLOT plot the model, and it is
  the last of the list of several sheets. All the Sheets, and PUBLISH, tick the
  layouts only.
- It is plotted as it is seen now: from where it is seen, and with the visual
  style of its view. Display is what the screen shows when it is in front, else
  what the drawing says it showed.
- A drawing that says nothing of how the model is plotted has all of it, as
  large as fits, in the middle, on the paper new layouts have.
- The scales are the drawing's list (ADR 0073 D5), said as it says them. When a
  scale is chosen and the drawing has no unit, it is asked, as in a viewport:
  without it 1:100 has no meaning. Fitted, it is not needed.
- What does not fit is offered the largest scale of the list that does, by its
  name, and to be fitted.
- Lineweights are never scaled: at 1:100 there would be none left.
- On the development machine, a model of 60,000 lines goes to PDF in 0.11 s, as
  a sheet of them, and the view opens in 33 ms and is painted in 21 ms; start-up
  takes what it did. To be measured on the reference machine, not in use until
  the end of January 2027.
- On the development machine, a model of 60,000 lines goes to PDF in 0.11 s, as
  a sheet of them, and the view opens in 33 ms and is painted in 21 ms; start-up
  takes what it did. To be measured on the reference machine, not in use until
  the end of January 2027.
- A window is picked in the plan, or from any side in what the screen shows; its
  corners are measured on the plane that is seen, as AutoCAD's.

### D6 — Where the settings are kept (B3)

- **In the layout**, as AutoCAD keeps them: the table, the area, the scale, the
  offset, the turn and the options. **Creating the PDF keeps them** when Save
  Changes is ticked, as it is at first; **Apply to Layout** keeps them without
  plotting. Both are one undo step. Cancel keeps nothing.
- **Another paper is not kept in the layout.** In the file, the paper of a
  layout's page is the size of its sheet: writing A3 there would change the
  sheet. With another paper only the table and the options are kept, and the
  window says so. The sheet's size is changed in Page Setup (ADR 0072 D6).
- **To plot on that paper again, it is a page setup with a name:** paper, area,
  scale, offset and table, kept in the drawing as AutoCAD's named page setups.
  A whole sheet on another paper is written as a window of its size, fitted,
  which AutoCAD and ProgeCAD understand.
- Choosing a page setup here sets the window, not the sheet. When its area does
  not exist there, as Layout in the model, it takes the extents.

As programmed (delivery 6):

- **The group Page Setup** comes first in the window: the ones with a name, and
  Add, which keeps what is chosen as one. Its name is shown while the settings
  are what it says; a layout that uses one opens with it.
- One that some layout uses is not written over from here, since it would change
  that layout too: that is done in the manager, which says how many (D11).
- A page setup's own margins count here when it plots a part of the sheet; they
  are not kept in the layout, and it is said.
- **Several Sheets** unfolds at the right of the view. Each sheet keeps what was
  chosen for it until the PDF is made. Keeping the changes of all is one undo
  step.
- **All of them are made before any is written:** when one has nothing to plot,
  no file changes, and the window comes back saying which.
- One for each: `House-A-02.pdf`, beside each other. The files that exist are
  asked for in one question.
- On the development machine, five sheets of 60,000 lines go to one PDF in
  0.6 s, one in 0.1 s; start-up takes what it did. To be measured on the
  reference machine, not in use until the end of January 2027.

As programmed (delivery 7):

- **The model keeps its paper,** its margins and its scale, since it has no sheet
  a paper would change: it is written in the page of the layout the file calls
  Model, as AutoCAD writes it, its limits untouched.
- **Its page setups are apart from the sheets'** in the file, though a name is
  only one's. They are chosen and added in the Plot window. One of the sheets'
  serves the model too: its paper, its table and its options, with all of the
  model as large as fits.

### D7 — The PDF (I6)

- **Lines are lines**, at their true width, and circles stay round however
  close one looks. Only shaded viewports are pictures, at 300 dpi.
- **At its size:** paper of 594 × 420 is a page of 594 × 420 mm, and a sheet
  plotted at 1:1 is measured on it with a ruler.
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

### D8 — What is honoured

- A layer that is not plotted, and Defpoints, are left out. So is the border of
  a viewport in such a layer.
- What the page of a sheet says about lineweights, transparency and plot
  styles, which are boxes in the window, and what goes on top, as it was read.
- The hidden lines and visual style of each viewport, as they are seen.

### D9 — Printers come later (I7)

- This milestone makes PDF. A printer's name in a drawing is kept as read.
- To print on paper, the PDF is opened and printed from its reader, at its
  real size. Printers and plotters of the system, copies and stamps come
  later, if they are missed.

### D10 — Made in Rust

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

### D11 — Page Setup, for every setting of a sheet (C1 to C6)

- **PAGESETUP opens a manager** (C1), as in both programs: the sheets and the
  page setups with a name, what each says, and New, Modify, Use, Import and
  Remove. The templates are in it too (D12).
- **A new one is used at once:** Use on the Sheet comes ticked (C2). ProgeCAD
  asks for another step, which is easily forgotten.
- **Changing one that several sheets use changes them all,** and how many is
  said before (C3). A sheet knows which one it uses by its name, as AutoCAD
  writes it; each keeps its own copy in the file, for the other programs.
- **A paper smaller than the sheet** is said, with a button, Fit Them, that
  moves and trims the viewports without changing their scale (C4).
- **What would do nothing yet is not shown** (C5), and is kept as read.
- It has the same settings as the window that plots, made once and used by
  both (C6).

As programmed (delivery 4):

- They are PLOTSETTINGS objects in the drawing's `ACAD_PLOTSETTINGS`, as
  AutoCAD's, read and written with DWG and DXF. What we do not offer goes with
  them untouched: the printer, its paper's name, shaded viewports.
- What is done in the manager is done in the drawing at once, each thing one
  undo step; a new one that is made and used is one.
- The name of a new one, and what it starts from, are in the window that writes
  it: one window fewer than the mockup's.
- Changing a sheet by any other way (its table, its paper, a plot that keeps
  its settings) leaves the page setup it used: it is not that one any more.
- The sheet is seen with a page before it has it, by the same code that plots
  it.
- On the development machine, start-up takes what it did, and seeing a sheet of
  60,000 lines with another page takes the 23 ms of painting it: what the sheet
  would be is worked out without drawing it again. To be measured on the
  reference machine, not in use until the end of January 2027.
- Those of model space are in the Plot window (D6).

### D12 — One's own templates of sheets (P1 to P4)

- **They are in the user's folder** (P1), each in a `.dwg` that other programs
  open, and serve every drawing. They are made from a sheet, or from nothing.
- **Changing one already used** asks whether the sheets made with it change too
  (P2).
- **Sheets are numbered by the kind of plan** (P3): a new one takes the next
  number of its kind. Those there are change only when asked to.
- **When** (P4): the templates after the windows of this record; the kinds of
  plan and the numbers right after them.

As programmed (delivery 8):

- The manager shows them with their pictures, the user's before ours. A sheet
  takes the page of one, or a new sheet is made with all that is drawn on it;
  LAYOUT, From Template, offers them too.
- What a sheet takes is a page setup by the template's name, so that other
  programs see it. One there already by that name, used by other sheets, is
  left: the new one gets a number.
- A template is a drawing with one sheet, its model empty: it is written apart
  from the user's drawing, and seen by the same code that plots.
- One of ours is never changed: a copy of the user's is.
- Which template a sheet was made with is said in the drawing, in our record of
  its layouts. Other programs keep it and do not read it.
- Changing the sheets made with one gives them its page and its title block
  (D13), whose frame follows the paper. What else is drawn on them, and their
  viewports, stay.
- A template removed goes to the system's bin.
- On the development machine, the manager opens in 15 ms with twenty templates
  (8 without them), and their pictures come after, 2 ms each, without stopping
  it; start-up takes what it did. To be measured on the reference machine, not
  in use until the end of January 2027.

As programmed (the kinds of plan and the numbers):

- The user has one list of kinds for every drawing, beside their templates:
  how each is called, what its numbers start with, and how many figures they
  have. Until it is changed, it has architecture, structures, plumbing and
  electrical.
- A sheet says its kind whole in the drawing, so that whoever opens it numbers
  the next one alike, without that list.
- The number is part of the name of the sheet, which is what other programs
  show: A-03 and then its title. A sheet given a kind takes the next number and
  keeps its title; one that somebody had numbered so by hand keeps its number.
- A new sheet made with a template of a kind takes the next number, and so does
  a copy of a sheet that has one.
- Changing how a kind is called or numbered changes, in one undo step, the
  sheets of the open drawing that are of it, and one's templates. They keep
  their numbers, unless numbering them again is ticked: then they go in the
  order of their tabs.

### D13 — One's own title blocks (K1 to K4)

- **In the user's folder, beside the templates** (K1): one serves several
  templates and papers. The sheet has its own copy in the drawing.
- **The frame of the sheet is apart** (K2): it and the folding marks depend on
  the paper, the title block does not. Today they are one block, one for each
  paper.
- **Saving one changes it** in the templates and in the sheets of the open
  drawing that use it, which its properties name (K3). Other drawings are not
  touched.
- **When** (K4): chosen, made and edited with the templates, as a common block
  with its texts written by hand. What fills itself in waits for the attributes
  (04.10) and the fields; a dynamic one, for 04.11.

As programmed (delivery 9):

- A title block is a drawing with one sheet, whose paper is as large as it is,
  in a folder beside the templates. Its window draws lines and rectangles,
  writes texts and data, and has the measures of what is chosen beside it. It
  starts from nothing, from another title block or from a block of the drawing.
- It goes in the corner of the frame that is seen when the sheet is folded, or
  is a strip along the foot, as wide as the frame of each paper: its lines are
  stretched, its letters are not.
- On a sheet, the frame is a block, what is fixed of the title block another,
  and each of its data a loose text over it, until there are attributes. The
  sheet says in the drawing, in our record of its layouts, which title block it
  has and where its data are.
- Changing one, or giving another, keeps what was written in the data that both
  have, by their name, and what somebody else drew on it. It is one undo step.
- The title block follows its sheet: with another paper or other margins it
  goes to its corner again, in the same step.
- The viewports of a sheet have the room that the frame and the title block
  leave. Those that do not fit are told of, and fitted when that is asked.
- A sheet where somebody drew something, and whose title block is not one of
  these, is not given one: it would go over what is there. A notice says so.
- Ours are two, one for the corner and a strip, shipped as templates apart from
  the sheets. They are not changed: a copy of the user's is.
- On the development machine, its window opens in 20 ms, and that of a template
  in 26 (21 before); the manager and start-up take what they did. A title block
  given to a hundred sheets of a drawing of 60,000 lines takes 0.6 s. To be
  measured on the reference machine, not in use until the end of January 2027.

### What it costs

Nothing at start-up or while drawing: the crate is used when the window opens.
The view is one more sheet on the screen. How long the PDF of a large sheet
takes, and how big it is, was measured with delivery 2, on the development
machine: a sheet of 60,000 lines, 0.2 s and 1.0 MB; Autodesk's samples, 0.6 s
and 1.6 MB the largest; four shaded and hidden viewports on an A3,
0.3 s.

The view is painted from the marks of the PDF, by the same code that places
them, so the two cannot differ. It is done on a thread: meanwhile the last
picture is moved and scaled with the paper.

## Deliveries (I8)

Each its own pull request, with its tests.

1. **Tables:** `.ctb` files read and written in the core, ours made, and As
   Plotted in the Layout tab.
2. **The PDF of a sheet:** `arq-plot`, with its lines, fills, layers and
   shaded viewports; the Python API and `-PLOT`.
3. **The window** for a sheet: its groups, the view, the notices, and keeping
   the settings in the layout.
4. **Page Setup** (D11).
5. **Making and changing tables** (D3).
6. **Several sheets, and page setups with a name** in the window that plots.
7. **Model space.**
8. **One's own templates** (D12).
9. **One's own title blocks** (D13).

Left for later: printers and copies, stamps, shaded viewport options, `.stb`
tables, PDF/A, and links or bookmarks between sheets.

## Sources

Autodesk's help, read on 2026-12-28: "Plot Dialog Box" (2015 to 2027), "Export
to PDF Options Dialog Box" and "PDF Options Dialog Box" (2016 to 2027),
"Publish Dialog Box" (2015 to 2027). ProgeCAD 2026's installed help: printing a
drawing, print style tables, previewing, and publishing a sheet list; and a
picture of its Print window. Nothing was copied from them: only what each step
does is told.

## Consequences

- A sheet leaves the application, and in black: the one thing that still
  forced opening another program.
- An office brings its tables once, and its drawings are plotted as always.
- **To check in ProgeCAD:** a table and a page setup of ours opened there, and
  the same sheet plotted by both, compared. What only AutoCAD can show is
  "to confirm".
