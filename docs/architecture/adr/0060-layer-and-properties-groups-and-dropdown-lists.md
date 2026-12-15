# 0060. The Layers and Properties groups as AutoCAD's, and the dropdown lists

Date: 2026-12-14 · Status: Proposed (the maintainer's choices, 2026-12-14; the Dropdown Lists tab's mockup on the canvas, board "Configuración de la interfaz: pestaña Listas desplegables") · Builds on [0049](0049-ribbon-and-quick-access.md) D6 (the ribbon's controls), [0055](0055-interface-settings.md) (Interface Settings) and [0047](0047-lineweight-display.md) (lineweights)

## Context

The Home tab has a **Layers** group (Layer Properties and the layer list)
and a **Properties** group (Match Properties, then the color, linetype and
lineweight lists). ADR 0049 D6 built those lists. Today they show and set
only the **current** values, the ones new objects get (CLAYER, CECOLOR,
CELTYPE, CELWEIGHT), even when objects are selected.

The maintainer often needs to change one object's color, linetype or
lineweight without touching its layer, as AutoCAD does (2026-12-14). In
AutoCAD ([Autodesk, Properties panel](https://help.autodesk.com/cloudhelp/2023/ENU/AutoCAD-GettingStarted/files/GUID-0621F211-3587-4932-BB3D-4D92ECB58042.htm)):
- with nothing selected, the lists show the drawing's current settings,
  and a choice sets them;
- with objects selected, the lists show those objects' properties, only
  those they share, and a choice changes all of them in one operation;
- the layer list does the same with layers, and toggles a layer's On,
  Freeze and Lock from its row
  ([Layers tips](https://help.autodesk.com/cloudhelp/2022/ENU/AutoCAD-DidYouKnow/files/GUID-80C398CF-A91D-4D65-BBB7-361F08910505.htm)).

Found while reviewing them (2026-12-14):
- **Every dropdown opens with all its rows.** Qt shows 10 rows and a
  scroll bar by default. The application's style sheet replaces the
  style's popup with one that ignores `maxVisibleItems`. A drawing with 31
  layers opened a list of 31 rows; the lineweight list opened all 27.
- **The Properties palette shows the lineweight as text.** It cannot be
  changed there. The core has no operation to set an entity's lineweight:
  `set_entity_layer`, `set_entity_color` and `set_entity_linetype` exist,
  but there is no `set_entity_lineweight`.
- The Properties group's order is Color, Linetype, Lineweight; AutoCAD's
  is Color, Lineweight, Linetype.
- The lists show names only: no lineweight drawn, no linetype pattern, no
  layer states.
- None of AutoCAD's layer tools exist (`LAYOFF`, `LAYISO`, `LAYMCUR`…).

## Decision

### D1 — The lists follow the selection, as AutoCAD's *(maintainer)*

The four lists of the Home tab (layer, color, lineweight, linetype) work
as AutoCAD's:
- **Nothing selected:** each shows the current value and a choice sets
  it, as today.
- **Objects selected:** each shows the value the selected objects share.
  Where they differ, it shows nothing. A choice gives that value to every
  selected object, as one change and one undo step, through the session
  (contract: Python never changes the document directly).
  - Color, lineweight and linetype become the objects' **own** values.
    Their layer is not touched. Choosing *ByLayer* gives the value back to
    the layer.
  - The layer list moves the objects to the layer chosen. It does not
    make that layer current.
  - Objects on a locked layer are left as they are, and the command line
    says how many, as the other edits do.
- When the selection is emptied (Esc, a click in empty space, a command
  that ends), the lists show the current values again.
- The Properties palette keeps working as now; the two always agree,
  because both read the same selection and the same drawing.

### D2 — Lineweight in the core and in the Properties palette *(maintainer)*

- The core gains `Document::set_entity_lineweight(ids, value)`: one
  operation, all or nothing, one undo step, its `CadChangeSet`. The value
  is ByLayer, ByBlock, Default or one of AutoCAD's 24 standard
  lineweights, as `set_layer_lineweight` accepts; anything else is
  refused. It is exposed to Python as `CadDocument.set_entity_lineweight`.
- The Properties palette's **Lineweight** cell becomes a dropdown with
  those values. It is shown blank when the objects differ, as the other
  cells.

### D3 — The groups look as AutoCAD's *(maintainer)*

- **The Properties group:** Match Properties, then **Color, Lineweight,
  Linetype**, in AutoCAD's order.
- **Samples in the lists:** each lineweight drawn as a line of its
  width, beside its value; each linetype's pattern beside its name.
  - The linetype list ends with *Other…*, which opens the Linetype
    Manager, as AutoCAD's.
  - The lineweight list ends with *Lineweight Settings…*, which opens
    Options › Display › Lineweight (ADR 0047). AutoCAD opens its own
    `LWEIGHT` dialog there.
  - The color list already ends with *More colors…*.
- **The layer list's rows** show, before the name, the layer's On,
  Freeze and Lock states and its color.
  - A click on a state's icon toggles it as one undo step, and the list
    stays open, as AutoCAD's.
  - The current layer cannot be frozen; the click is refused and the
    command line says why.
- **The layer tools,** each a command, as AutoCAD's:
  - `LAYOFF`: turns off the layer of each object picked;
  - `LAYISO`: keeps on only the layers of the objects selected, the rest
    off; `LAYUNISO` puts back the layers as they were before the last
    `LAYISO` of this session;
  - `LAYFRZ`: freezes the layer of each object picked;
  - `LAYLCK` and `LAYULK`: lock and unlock the layer of an object picked;
  - `LAYMCUR`: makes current the layer of the object picked;
  - `LAYMCH`: moves the objects selected to the layer of an object
    picked;
  - `LAYCUR`: moves the objects selected to the current layer;
  - `LAYON` and `LAYTHW`: turn on and thaw every layer.

  Each is one undo step. The Layers group shows the first six as small
  buttons beside the layer list, in AutoCAD's places; the others are
  typed, and reach the ribbon if it gets a slide-out later. Their icons
  go through the icon review on the canvas first.

### D4 — Every dropdown shows 10 rows *(maintainer)*

Every dropdown of the application opens with at most **10 rows**. The
rest are reached with a scroll bar on its right, the mouse wheel or the
keyboard.
- One helper makes the style sheet keep the style's own popup, so that
  `maxVisibleItems` holds. Every list built from then on uses it: the
  ribbon's, the palettes' (Properties, Layers, Blocks), the property
  grid's choice cells and the dialogs'.
- A test goes through every dropdown of the window and its dialogs, and
  fails on one that opens with more than its rows.

### D5 — Interface Settings › Dropdown Lists *(maintainer; mockup)*

A new tab, after Toolbars, as the mockup shows:
- **On the left:** every dropdown of the application, grouped by where it
  is (the ribbon by tab, each palette, the dialogs), with what it holds:
  the drawing's (layers, linetypes) or a fixed list. There is a search
  field and filters by place. A click on a name chooses that list alone;
  its box adds it to, or takes it from, the lists chosen.
- **In the middle:** the settings of the lists chosen. With more than
  one chosen, a change goes to all of them, and *Varies* is shown where
  they differ.
  - Rows shown, 5 to 30, 10 by default.
  - The scroll bar: when not all rows fit (the default), or always.
  - Width when open: as the control, or as wide as the longest name.
  - Search as you type: when the list is longer than its rows (the
    default), always, or never.
  - Samples (color, pattern, lineweight): shown or not.
  - Order: as the drawing's, or alphabetical. *ByLayer* and *ByBlock*
    stay first in both.
- **On the right:** the first list chosen, open as it will look, with its
  real kind of rows.
- *Reset chosen* and *Reset all* put back the defaults.

These settings are the **user's**, the same for every workspace. They are
kept in the settings file, each list by a fixed key (`dropdowns/<key>/…`).
A list that has none uses the defaults.

### D6 — Lists made by the user: to design *(maintainer)*

The maintainer wants the tab to list, besides the application's own
dropdowns, **new lists the user makes** (2026-12-14). What such a list
is for, where it shows and what its rows do are not designed yet. They
get their own mockup and an amendment to this ADR. Until then the tab
lists the application's dropdowns only.

### D7 — Order of work

Each delivery is its own pull request:
1. **Ten rows:** D4, the helper and the test, for every dropdown.
2. **Lineweight:** D2's core operation, its binding and stub, and the
   Properties palette's dropdown.
3. **The lists follow the selection:** D1, and D3's new order.
4. **Their look:** D3's samples, *Other…* and *Lineweight Settings…*,
   and the layer rows with their states.
5. **The layer tools:** D3's commands, their icons (canvas review first)
   and their buttons.
6. **The Dropdown Lists tab:** D5.

D6 comes when it is designed.

## Consequences

- Choosing in a ribbon list may now change the drawing, not only the
  current values. That is AutoCAD's behavior and what the maintainer asked
  for. The list shows what it changes, the selection's values, so the
  difference is visible before the click.
- The ribbon's lists listen to the selection as well as to the drawing's
  changes. They are filled again on each selection change, so a large
  selection reads its entities' properties once per change, as the
  Properties palette already does.
- The application's dropdowns get fixed keys, so that the tab can name
  them and keep their settings. A new dropdown has to be given one; the
  test of D4 finds those that have none.
- Other CAD programs read nothing new: an entity's own lineweight is
  already written to DWG and DXF (ADR 0047); only the way to set it is new.
