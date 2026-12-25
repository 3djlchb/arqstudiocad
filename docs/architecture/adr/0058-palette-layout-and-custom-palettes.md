# 0058. Palette Settings: where each palette goes, its size, and custom palettes

Date: 2026-12-14 · Status: Proposed (its mockup and its choices approved by the maintainer, 2026-12-14) · Builds on [0015](0015-workspaces.md) (panels, pins and tabs), [0025](0025-blocks-palette.md) D2 (the Palettes group and Palette Settings, amended 2026-12-14), [0050](0050-model-space-overlays.md) D6 (the custom mark) and [0055](0055-interface-settings.md) (what the user changes in the interface is kept per workspace)

## Context

The View tab's Palettes group has a single button, **Active Palettes (n)**
(`PALETTES`). It opens **Palette Settings**, a dialog that does not block
the window. Each palette (Layers, Properties, Blocks, Budget, History and
the command line) has:
- a box that opens or closes it;
- a mode: a tab, stacked, or floating;
- a place in one order, set by dragging its row.

A palette brought to the front there takes the focus. A stacked palette
folds to its title bar. This was built in #414, and #418 made it match its
mockup.

The maintainer asked for three more things (2026-12-14):
- **Where each palette goes:** to the right, left, top or bottom of the
  viewport. The dialog should show the result in a preview beside the
  list.
- **Sizes:** a palette docked as a tab or stacked changes only its
  **width**. A floating one changes its width and its height.
- **Custom palettes:** the user can make their own palettes, taking
  **AutoCAD's tool palettes** as the reference (`TOOLPALETTES` and its
  Customize dialog). Each one is listed in the layout page like any other
  palette, with the custom mark (ADR 0050 D6) at the start of its row.

The mockup is the canvas board "Configuración de paletas v2". The
maintainer approved it on 2026-12-14, after these changes:
- the custom palettes page taken from AutoCAD's tool palettes;
- each custom palette in the layout page, with its icon.

## Decision

### D1 — Two pages *(maintainer)*

Palette Settings has two tabs:
1. **Palette Layout** (*Distribución de paletas*): the list as it is
   today, with a **Location** column added, and the preview to its right
   (D2 to D4).
2. **Custom Palettes** (*Paletas personalizadas*): making and filling the
   user's own palettes (D5 to D8).

`PALETTES` opens the dialog on the first page. AutoCAD's `CUSTOMIZE`
opens it on the second; its Spanish name is `PERSONALIZAR`. Ctrl+3 stays
with the Blocks palette (ADR 0025 D2).

### D2 — Location *(maintainer)*

Each palette is placed on the **right, left, top or bottom** of the
viewport (*Der / Izq / Sup / Inf*). The command line only goes at the top
or the bottom.

A floating palette keeps a location too: it is where the palette docks
again. In its row that location is drawn faint.

Several palettes in the **Tab** mode at the same location share one
place, as tabs. Each palette in the **Stacked** mode at a location takes
its own stretch of that side.

Where these go, as the window builds them:
- the tabs, then the stacked palettes, in the user's order;
- along a side: top to bottom on the left and the right, left to right on
  the top and the bottom.

Dragging a palette in the window with the mouse still works as in Qt
(ADR 0015). The dialog reads back where the palette went.

### D3 — Sizes *(maintainer)*

**Docked palettes**, as tabs or stacked: only the thickness of their side
changes.
- On the left and the right, that is the width.
- On the top and the bottom, it is the height (maintainer, 2026-12-14).

Along their side, docked palettes **share the length** equally. The
separator between two of them does not move. Folding one gives its length
to the others.

**Floating palettes** change their **width and height**.

The sizes are kept with the window's arrangement, per workspace
(ADR 0015, ADR 0055).

### D4 — The preview *(maintainer)*

To the right of the list, a small picture of the window shows:
- the ribbon and the viewport;
- each side's palettes, as tabs or stacked, with their arrows to fold;
- the floating palettes, over the viewport.

It follows every change in the list at once. It can also be edited:
- dragging a side's inner edge (⇔, or ⇕ at the top and the bottom) sets
  the thickness of that side;
- dragging a floating palette's corner (◢) sets its width and height;
- dragging a floating palette's title moves it.

Each change applies to the window at once, as the list's changes do.
Under the preview, each side's size is written in pixels.

### D5 — Custom palettes are AutoCAD's tool palettes *(maintainer)*

A custom palette holds **tools**: buttons that each do one thing. There
are five kinds, as AutoCAD has them:

| Tool | What it does | Its properties |
|---|---|---|
| **Command** | runs a command line, as AutoCAD's macro (`^C^C_LINE`: cancel, then run) | the command line, the layer and the color it sets first |
| **Block** | inserts a block, through `INSERT` | the block and its source (the drawing or a template), scale, rotation, explode, layer |
| **Hatch** | hatches with a pattern, a color or a gradient, through `HATCH` | what it fills with, scale, angle, colors, transparency, layer |
| **Text** | a heading between tools; does nothing | its text |
| **Separator** | a line between tools; does nothing | none |

The page has three columns:
1. **The palettes.** New, Delete, Export… and Import…. Under them, the
   **palette groups**: each group names some palettes, and one group is
   shown at a time (D7).
2. **The palette.** Its name, and its tools in order, dragged by a grip
   to reorder. Clicking a tool shows its properties. Under the list, five
   buttons, *+ Command*, *+ Block*, *+ Hatch*, *+ Text* and *+ Separator*,
   each open a list of what can be added.
3. **The tool's properties**, then the **view options**, then a preview
   of the palette.
   - The view options are AutoCAD's: icon only, icon and text, or a list;
     small, medium or large.
   - The preview shows, as side tabs, the custom palettes that share the
     palette's place.

As in AutoCAD, a tool can also be added by dragging onto the palette:
- an object from the drawing, which makes a tool with its properties;
- a block from the Blocks palette;
- a command from the ribbon.

Dragging comes in a later delivery (D9): delivery 3 (D14).

### D6 — Each custom palette is a palette *(maintainer)*

Each custom palette is a row in Palette Layout, like the built-in ones.
- The **custom mark** (ADR 0050 D6, `icons_marks/custom`) is drawn at the
  start of its row, where the built-in palettes have their icons. On a
  highlighted row it takes the highlighted text's color.
- It has a box, a mode, a location and a place in the order.
- A new one starts open, as a tab on the right, and in front.

Several custom palettes as tabs in the same place make what AutoCAD calls
the Tool Palettes window. Here that window is not a separate object: it is
those palettes sharing a place.

### D7 — Palette groups *(maintainer)*

A group is a named set of custom palettes, as AutoCAD's palette groups
are. The first group, *All Palettes*, holds every custom palette; a new
palette joins the group shown when it is made.

Showing a group opens its palettes and closes the other custom ones. The
built-in palettes are left as they are.

### D8 — Where they are kept *(maintainer)*

Custom palettes and groups are the **user's**: they are kept for every
session and every workspace, in the user's settings folder, as one JSON
file, not per workspace (maintainer, 2026-12-14).

Export and Import write and read that file's format, for one palette or
several. AutoCAD's `.xtp` files are studied later, on Windows, with
samples (see the producer compatibility rule).

The modes, locations, order and sizes of all palettes, custom ones
included, are kept with the window's arrangement, per workspace (D3).

### D9 — Order of work

Three deliveries, each its own pull request:

1. **Palette Layout:**
   - the Location column;
   - building the window from modes, locations and order on the four
     sides;
   - the sizes, including the fixed separators along a side;
   - the editable preview;
   - the dialog's two tabs, the second one empty until delivery 2.
2. **Custom palettes:**
   - making, naming, deleting and ordering palettes;
   - the Command, Block, Text and Separator tools with their properties;
   - the view options;
   - the groups;
   - each palette as a row in Palette Layout, with the custom mark;
   - kept in the user's file;
   - `CUSTOMIZE`.
3. **Adding by dragging, and Export/Import:**
   - tools added by dragging from the drawing, the Blocks palette and the
     ribbon;
   - Export and Import.

The Hatch tool came with milestone 04.4 (Hatches, 2026-12-24): how it is
made, kept and used is in [ADR 0070](0070-hatches.md), delivery 5, third part.

### D10 — Delivery 1, as built (2026-12-14)

- **Two pages.** Palette Settings has its two tabs. Custom Palettes says
  that it comes in a later version.
- **Location column.** Each row has a Location column: R, L, T, B
  (Spanish *Der, Izq, Sup, Inf*), with each side's full name as the tip.
  - The command line has T and B only. Its modes are now Docked and
    Floating; "At the Bottom" is gone.
  - A floating palette's sides are drawn faint, and so are a closed one's.
    Choosing a side keeps it floating, and it docks there when it docks
    again.
  - The sides are kept in the settings (`panels/palette_locations`), as
    the modes and the order are.
- **Building the window** (`palette_layout.arrange`). On each side, its
  tabs go first, then the stacked and docked palettes after them along
  the side.
  - Along a side means down the left and the right, and across the top
    and the bottom.
  - Each side keeps its thickness. A side newly given palettes is 300
    pixels thick on the left or the right, and 180 at the top or the
    bottom.
  - A palette just made floating is put over the viewport, where it can
    be seen.
  - The palette in front of each group of tabs stays in front.
- **Fixed separators** (`FixedSeparators`). The separators between places
  along a side neither move nor show the resize cursor.
  - The places share the side's length whenever one opens or closes, as
    equally as their least sizes allow. (Blocks needs about 530 pixels of
    height.)
  - Only stacked palettes on the left or the right fold.
- **The preview** (`palette_preview.PalettePreview`). It draws the window
  as it is: the ribbon, the viewport, each place with its title and its
  tabs, and the floating palettes.
  - The orange dashed inner edges set each side's thickness.
  - A floating palette's corner ◢ sizes it, and its title moves it.
  - Each side's thickness is written under the preview.
- **Reset** (*Restablecer*) puts every palette back in its first mode,
  side and order.

### D11 — Delivery 2, as built (2026-12-14)

- **The page** (`custom_palettes_page.CustomPalettesPage`) has the three
  columns of D5.
  - Palettes are made with New, named in the name box, deleted with
    Delete and ordered by dragging them in the list. The window's tabs
    follow that order.
  - Export… and Import… are there, disabled, until delivery 3 (D14).
  - Each tool's row has its grip, its kind, its name and a ✕ that
    removes it.
  - The add list offers, by kind: the ribbon's commands, each once, by
    ribbon group; the blocks of the drawing and of the Blocks palette's
    template; a heading; a separator. + Hatch was disabled until 04.4.
  - A note says that adding by dragging comes later.
- **Tools** (`tool_palettes`, pure Python).
  - A command tool runs its macro as AutoCAD reads one: each `^C`
    cancels, `;` and a space are Enter, `_` before a word is dropped. Each
    part is typed in the command line, so the history shows it.
  - A block tool starts `INSERT` with its block, scale, rotation and
    explode; only the point is asked. A block from a file is read from
    that file when it is not the template open.
  - A tool that cannot be used is shown greyed, with the reason as its
    tip: a tool of a kind this version does not know, a
    block whose file is not there. A block missing from the drawing is
    told when the tool is used, because the drawing changes under the
    palette.
  - **Not built yet:** the layer and the color a tool sets first (D5).
    The core has no current layer or color to set for one command and put
    back after it. They come with that, in a later delivery.
- **Each custom palette is a palette** (`custom_palettes.CustomPalettes`).
  - Its dock has the panels' title bar: fold, mode, pin, close.
  - It is a row in Palette Layout with the custom mark, after the
    built-in panels and before the command line.
  - A new one opens as a tab on the right, in front.
  - Open or closed, and where, it comes back as the workspace's
    arrangement kept it, as the built-in palettes do.
- **Groups.** *All Palettes* holds every palette and cannot be removed
  or edited. A group's box lists its palettes, each with a check box. Its
  round button shows it: its palettes open and the other custom ones
  close.
- **The file** is `custom_palettes.json` in the user's settings folder,
  or beside the INI file in portable mode.
  - It is written whole or not at all: to a file beside it first, then
    put in its place.
  - Palettes, groups and tools that this version cannot read are written
    back as they were read.
  - A file that cannot be read at all is left alone. When the user next
    changes their palettes, it is first set aside as
    `custom_palettes.unreadable.json`, never written over.

### D12 — The first places *(maintainer, 2026-12-14)*

At first, every palette is a tab on the right, except **Layers** and
**Budget**, which float over the viewport. Budget starts closed, as
before. The command line stays docked at the bottom.

- These are the places of a window with no arrangement kept: the first
  start, and a workspace never arranged. Palette Settings' Reset and the
  workspace's Reset both put them back.
- A workspace's arrangement kept from before is put back as it was. If
  there is none, the modes, order and sides kept by Palette Settings are
  used.

### D13 — Kept at once; folding keeps the width *(maintainer, 2026-12-14)*

- **Kept at once.** The window's arrangement is kept in the user's
  settings for each workspace, as before. That covers each side's
  thickness, the floating palettes' sizes and places, the modes and the
  sides.
  - It is now kept half a second after the palettes stop changing, not
    only when the program quits. A program stopped some other way loses
    nothing.
  - The custom palettes' file keeps only what they hold, the same for
    every workspace (D8).
- **Folding keeps the width.** A folded stacked palette keeps its side as
  wide as it was, and the side can still be made wider or narrower.
  - Its contents are made no taller, never hidden. Qt holds a dock whose
    contents are hidden to its title's width.

### D14 — Delivery 3, as built *(maintainer, 2026-12-14)*

- **Dragging onto a palette.** What is dropped on a custom palette's dock
  becomes its tools, put where it was dropped: before the tool under the
  cursor, reading row by row, or last. The palette's file keeps them at
  once.
  - **A ribbon command.** A command button pressed and dragged out of the
    ribbon makes a command tool, `^C^C_NAME`, named as the button.
  - **A block of the Blocks palette.** It makes a block tool with the
    block's source: empty for the drawing's own blocks, the template's
    file, or the file a recent block came from. The drag now carries
    that file; dropped on the drawing it works as before.
  - **Objects of the drawing,** as AutoCAD's (maintainer). Pressed on a
    selected object and dragged, the selection is dragged. Each object
    makes one tool:
    - a block reference makes a block tool, with its block, scale and
      rotation, and the drawing's file as its source when the drawing is
      saved. Run while that same drawing is in use, the tool inserts the
      drawing's own block, unsaved changes included;
    - another object makes a command tool with the command that draws it:
      `LINE`, `CIRCLE`, `PLINE` for a polyline, `DIMLINEAR` for a rotated
      dimension, and so on;
    - an object with no such command here (a solid, a radius
      dimension before `DIMRADIUS`…) makes none. The status bar says how
      many and which kinds.
  - Only objects of the drawing in use make tools.
  - The layer and the color of the object are kept with the tool, shown
    greyed in its properties, and written to the file. They are used
    once the core can set them for one command (D11).
  - A drag starts only while a custom palette is open. Otherwise a press
    on a selected object starts a window and a ribbon button clicks, as
    before.
  - Dropping a dragged selection on the drawing itself does nothing yet.
    AutoCAD moves or copies it there; that is later.
- **Export and Import,** in this file's own form (maintainer). AutoCAD's
  `.xtp` waits for samples, on Windows (D8).
  - Export offers *This Palette…* and *Group «name»…*: the palette chosen,
    or the group chosen with its palettes. *All Palettes* exports every
    palette and no group, since every user has that group already.
  - Import adds each palette of the file as a new one, in the group shown,
    as one made here. It never replaces anything: a name already used
    gets a number, as *Walls (2)* (maintainer). The file's groups come as
    new groups of the palettes added, named the same way.
  - A file with no palette that can be read is refused and nothing
    changes. Palettes of the file that cannot be read are counted and
    left out.
  - What the export or import did, or why it could not, is written under
    the buttons.

## Consequences

- The window's docks are arranged from data: modes, locations, order and
  sizes. What the user drags with the mouse is read back into that data.
  The dialog and the window therefore cannot disagree.
- Holding the separators along a side means watching the main window's
  mouse presses on its separators. Qt has no switch for it, so this is
  code of our own, tested like the rest.
- A custom palette's tools run through the command runner, as the ribbon's
  buttons do. They change the drawing only through commands, so undo and
  the change sets stay as they are (contract).
- The tool palettes' file is the user's data. It is read defensively: an
  unknown tool or a missing block is shown greyed with the reason, never
  dropped.
