# 0060. The Layers and Properties groups as AutoCAD's, and the dropdown lists

Date: 2026-12-14 · Status: Accepted (2026-12-24, its nine deliveries built; the maintainer's choices, 2026-12-14; the mockups on the canvas: the board "Configuración de la interfaz" with both list tabs, to try, and the boards of each tab) · Builds on [0049](0049-ribbon-and-quick-access.md) D6 (the ribbon's controls), [0055](0055-interface-settings.md) (Interface Settings), [0047](0047-lineweight-display.md) (lineweights), [0027](0027-block-data.md) (block data, amended by D6) and [0028](0028-budget-table.md) (the budget table)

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
  scroll bar by default, but the application's style, Fusion, opens a
  dropdown that cannot be typed in as a popup over the control, as tall
  as all its rows, ignoring `maxVisibleItems`. A drawing with 31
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

*Built, delivery 3 (2026-12-22):*
- `SelectedProperties` (`ui/ribbon_controls.py`) reads once what the
  selection shares, for the four lists.
- A frozen layer can be chosen for the selected objects, not as current.
- A value they all have already makes no undo step.
- With objects selected, ByLayer's swatch in the color list is their
  layer's color.
- **The lineweight list** showed the selected objects' lineweight, disabled,
  until delivery 2 gave the core `set_entity_lineweight`.

### D2 — Lineweight in the core and in the Properties palette *(maintainer)*

- The core gains `Document::set_entity_lineweight(ids, value)`: one
  operation, all or nothing, one undo step, its `CadChangeSet`. The value
  is ByLayer, ByBlock, Default or one of AutoCAD's 24 standard
  lineweights, as `set_layer_lineweight` accepts; anything else is
  refused. It is exposed to Python as `CadDocument.set_entity_lineweight`.
- The Properties palette's **Lineweight** cell becomes a dropdown with
  those values. It is shown blank when the objects differ, as the other
  cells.

*Built, delivery 2 (2026-12-23):*
- The value is written as layers show theirs (`"0.25 mm"`, exactly), and a
  value the objects have already makes no undo step.
- Where the objects differ the cell shows *Varies*, as the palette's other
  cells do, not a blank.
- A width a file holds that is none of the 24 is listed first, as it is;
  once changed, only undoing brings it back.
- The ribbon's lineweight list now changes the selected objects (D1). The
  width shows on screen only with the lineweight display on (ADR 0047), as
  AutoCAD's LWDISPLAY.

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

*Built, delivery 4 (2026-12-23), without the layer tools:*
- `ui/list_samples.py` draws a lineweight as thick as the viewport does
  (0.50 mm is 2 pixels, 2.11 mm 8), *Default* and *ByBlock* as LWDEFAULT;
  *ByLayer* shows its layer's lineweight and linetype, as its color does.
- The layer list's states are one icon with the color, shown closed too, as
  AutoCAD's. A click on one is taken before Qt's own handling of the open
  list, which would close it; a quick second click counts too, and pointing
  at one says what it does.
- A layer that cannot be made current, a frozen one, can still be thawed
  from its row.
- The rows are filled again only when what they show changes; before, every
  change of the drawing filled the four lists.
- The lists are wider: the layer's 210 px (170 before), the others 150
  (130). A longer name ends in *…* while the list is closed. Home takes
  1209 px in Spanish.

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

  Each is one undo step. The Layers group shows them all as small
  buttons in two rows under the layer list, as wide as it, what undoes a
  tool under it *(maintainer, 2026-12-23; the first six beside the list
  before)*; they are also in the menu Format › Layer Tools. Their icons
  go through the icon review on the canvas first.

*Built, delivery 5 (2026-12-23):*
- `commands/layers.py`, with AutoCAD's names, in Spanish too. Objects
  selected before the command are its answer.
- `LAYOFF` and `LAYFRZ` go on picking until Enter, with *Undo* for the last
  one; what they did before Esc stays. `LAYOFF` asks before turning off the
  current layer; `LAYFRZ` refuses it.
- `LAYISO` turns the other layers off, as this decision says; AutoCAD can
  also lock and fade them (its Settings option), which is not offered. If the
  current layer would be off, the first one kept becomes current, and
  `LAYUNISO` brings it back unless the current layer was changed since.
- `LAYMCH` takes the layer's name too (*Name*).
- `RibbonGroup.in_row` names the buttons that stand side by side, six to a
  row at most; a tool the user moves to another group stands there as any
  small button.
- The icons are proposal A of the canvas board, `LAYMCH`'s B; Unlock's
  padlock opens to a side, since at 16 px it could not be told from Lock's.
  A test measures how much of each pair overlaps.

### D4 — Every dropdown shows 10 rows *(maintainer)*

Every dropdown of the application opens with at most **10 rows**. The
rest are reached with a scroll bar on its right, the mouse wheel or the
keyboard.
- One style does it for every list at once: the ribbon's, the palettes'
  (Properties, Layers, Blocks), the property grid's choice cells and the
  dialogs'. It is Fusion, whose dropdowns open as a list below the
  control, `maxVisibleItems` rows tall, instead of Fusion's popup over the
  control (delivery 1: `ui/app_style.py`). No list sets its own rows; the
  Predefined Lists tab (D5) is where a list gets others.
- That style is the dropdowns' own, not the application's: every
  dropdown is a `Dropdown`, which carries it, and the application keeps
  Fusion. As the application's style, its `styleHint`, written in
  Python, was asked thousands of times for every widget, and start-up
  took about 80 ms more on the reference machine (2026-12-15). A test
  refuses a plain `QComboBox` anywhere in the sources.
- The list is as wide as its longest row, never narrower than its
  control: Qt widens only its popup, so a row longer than the control
  (a color name in Windows' font) was cut short.
- A test goes through every dropdown of the window and its dialogs, and
  fails on one that opens with more than its rows.

### D5 — Interface Settings › Predefined Lists *(maintainer; mockup)*

A new tab, **Predefined Lists**, after Toolbars, as the mockup shows (the
maintainer named it so on 2026-12-15; the next tab, Custom Lists, holds
D6):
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

*Built, delivery 6 (2026-12-23):*
- `ui/predefined_lists.py` names every dropdown: its key, its place, what
  it holds and the rows the preview shows (the open drawing's, where they
  are the drawing's). Lists that show the same in one window share a key:
  the colors of Modify Dimension Style, or all of a dimension's in the
  Properties palette. A test reads the sources and fails on a dropdown
  whose key is not there.
- `ui/list_settings.py` keeps the settings; only what differs from the
  defaults is written. They are asked as a list opens, so a change is seen
  at once.
- **Width** is *as the longest name* by default, as D4 already opened the
  lists; the mockup had *as the control*.
- The search field has the keyboard as the list opens. The arrows, Enter
  and Esc go to the list; case and accents do not count.
- **Alphabetical** changes what is seen, not the list's rows, whose numbers
  its control goes on using. *Default* and *Varies* stay first too, and a
  row that opens a dialog (*Other…*) last. Numbers sort as numbers.
- Without samples, the layer list keeps its states, which are clicked, and
  leaves out the color. *Samples* cannot be chosen for lists that have none.
- The Layers palette's columns are not listed: they open menus and
  dialogs, not dropdowns.

### D6 — Lists made by the user *(maintainer, 2026-12-14; mockup)*

The user makes their own lists of values and gives them to fields, so a
field's value is chosen from the list instead of typed. The reference is
AutoCAD Architecture: its *List Definitions* feed the *List* properties of
its *Property Set Definitions*. IFC has the same idea in
`IfcPropertyEnumeration`, which leaves room for BIM (ADR 0014). The
mockup is the Custom Lists tab of the canvas board "Configuración de la
interfaz", and the board of that tab.

**The block data's fields.** The block data of ADR 0027 D1 gains two
fields and becomes seven, in this order: **Category, Subcategory, Type,
Model, Material, Supplier and Cost** (maintainer, 2026-12-14).
- Category › Subcategory › Type is a hierarchy. The budget groups by it
  now, and later the unit prices and the budget's items
  (*rubros*) are built from it.
- Subcategory and Model are kept in the same XRECORD as the other fields
  (ADR 0027 D4: name–value pairs, so an older version keeps them). A
  drawing written before them has them empty.
- The budget table (ADR 0028) groups by Category, then Subcategory.

*Built, delivery 7 (2026-12-23):*
- With it came the block's **Code** ([ADR 0027](0027-block-data.md) D9) and
  the budget's item numbers ([ADR 0028](0028-budget-table.md)), asked for by
  the maintainer while it was built.
- The two fields are in the core's block data, the Block Data and Block
  Definition dialogs, the Properties and Blocks palettes and `-BLOCKDATA`,
  which asks them in this order, after the code: a script that answers its
  prompts needs three more answers.
- Subcategory suggests the values the drawing uses, as Category and Type
  do; Model is typed, as Material and Supplier. Suggestions do not yet
  follow the field above: that comes with the lists (deliveries 8 and 9).
- **In the budget**, each subcategory has its heading and its subtotal per
  currency, and the category ends with its own *(maintainer)*. Blocks
  without one go last, under *No subcategory*. A category none of whose
  blocks has one looks as before.
- A **Model** column follows Item, in the panel and in the CSV and Excel
  files *(maintainer)*. In Excel, what a heading holds is indented.

**A list** has a name and an ordered list of values. Each value has text,
an optional code and an optional description. A list may **depend on
another**: each of its values belongs to one value of the other. The
lists for Subcategory and Type are made so: a subcategory belongs to a
category, a type to a subcategory.

**Where a list is kept** *(maintainer)*:
- **In the drawing**: inside the DWG, in our dictionary of the root
  dictionary, an XRECORD per list, as the currency register (ADR 0027
  D4). It travels with the drawing and its budget. Read and saved as ADR
  0027 D4 says: never failing on our data, checked by reading it back.
- **In the user's library**: a file in the user's folder, as the custom
  palettes (ADR 0058), for every drawing. When a field of a drawing uses
  a library list, the list is copied into the drawing, so the drawing
  never depends on a file another machine lacks.

**Interface Settings › Custom Lists**, the tab after Predefined Lists
(maintainer, 2026-12-15). The command `LISTS` (`LISTAS`) opens Interface
Settings on it, and so does a button beside each field of the block data:
- on the left, the lists, under *In this drawing* and *In my library*;
  New, Duplicate, Delete, Import and Export (CSV and Excel, one row per
  value);
- in the middle, the values of the list chosen: value, code,
  description, the value it belongs to (for a dependent list), and how
  many blocks use it; ordered by dragging;
- on the right, the list's settings:
  - where it is kept: this drawing or my library;
  - values: only the list's, or others may be typed (and then offered
    to be added to it);
  - order in the dropdown: as the list, or alphabetical;
  - empty: allowed, with a first row *(none)*, or required;
  - the fields that use it.

**Changing a list** in the drawing is one undo step each:
- renaming a value renames it in every block that has it;
- a value in use is removed only after choosing which value replaces it
  in those blocks;
- a dependent field is emptied when the value above it changes and its
  value no longer belongs there.

**Fields that use a list** show it as a dropdown, with the rules of D4 and
D5 (10 rows, a scroll bar, search when long): in the block data dialog,
the Block Definition dialog and the Properties palette. A dependent field
shows only the values of the one above it.

*Built, delivery 8 (2026-12-23): the lists in the drawing.*
- An XRECORD per list, in the dictionary `ARQSTUDIOCAD_LISTS` of the root
  dictionary: a version, then name–value pairs, as ADR 0027 D4. The list's
  key there never changes, so the lists that will depend on it (delivery 9)
  hold through a rename. A list that does not read is left out and kept.
- **One undo step for the whole tab, not one per change** *(maintainer,
  2026-12-23, instead of "one undo step each" above)*: the tab edits a
  draft; OK writes the lists and every value the blocks change with them,
  and Cancel leaves the drawing as it was. All values change at once, from
  what each block had, so two names may be exchanged.
- **An empty list given to a field starts with the values the blocks have
  in that field** *(maintainer)*, each once. A field uses one list: giving
  it another takes it from the first.
- **A value outside a list stays in its blocks** *(maintainer)*. The tab
  says which they are and in how many blocks, with a button to add them;
  the fields show them as *(not in the list)*.
- The core refuses, in every way data is written, a new value that a list
  of *only the list's* lacks, and emptying a field whose list is required,
  unless all the block's budget data goes. The dialogs say it before. A
  copied block keeps its data as it comes.
- Removing a value in use asks for another one, or *(none)* where empty is
  allowed. What is typed in a list that takes others is offered to be added
  to it, in the same undo step.
- `LISTS` (`LISTAS`) has no button of its own; the *…* beside each field of
  the block data opens the tab at that field's list. `-BLOCKDATA` asks again
  while the list does not take what was typed, saying its values.
- *Where it is kept*, dependent lists, Import and Export are delivery 9.

*Built, delivery 9 (2026-12-23): the library, dependent lists, and files.*
- **The library** is one JSON file, `value_lists.json`, in the user's
  settings folder, beside the custom palettes (ADR 0058 D8). It is written
  whole or not at all; a file that is not understood is left alone, and kept
  under another name when the library is saved.
- Each of its lists has an id. A field given one of them copies it to the
  drawing, with the lists it depends on, and the copy keeps the id: that is
  how the drawing's list is known to be the library's. The drawing never
  needs the file.
- **A copy that is not as the library's is told, and updated when asked**
  *(maintainer)*: *Update from my library*, or *Save to my library* the
  other way. The blocks keep their values.
- OK writes the drawing's lists in one undo step, and the library's file.
  Undo does not touch the library; the tab says so. With no drawing open the
  library alone is edited.
- **A dependent list** names the list it depends on, and each of its values
  the one it belongs to there, or none: it then goes with any. The same text
  may be under several values. The drawing keeps the id of the list above,
  so it holds through a rename.
- The value above is that of the nearest field before it that uses the list
  above, else of the first that does. With that field empty only the values
  that go with any are offered. Where no field uses the list above, it
  limits nothing.
- When the value above changes, a value that does not belong to the new one
  is emptied: in the dialogs as it changes, in the Properties palette and
  `-BLOCKDATA` as it is written. The core refuses the two together.
- A list made to depend on another takes each value's place from the blocks
  that have it; the rest go with any until the user says.
- **Replacing a value passes what belongs to it to the one that takes its
  place** *(maintainer)*, and the blocks keep theirs. Removing it for
  *(none)* removes them too, and empties them in its blocks; it is not
  offered where a required field would be left empty.
- Two values may share a text, so what the blocks change is said by block
  and field, no longer by the old text.
- **Import and Export** take one list as CSV or Excel, a row for each value:
  Value, Code, Description and, in a dependent list, what it belongs to.
  A first row with those names, in English or the interface's language, is
  the header. A file whose name a list has asks: add what it lacks, replace
  its values, or make another list *(maintainer)*. The list above is the one
  the header names, else one that has every value named.

**Later, each with its own design** *(maintainer)*:
- **The user's own fields** (*+ Own field…*): a new field of the block
  data, of type text, number or list.
- **Properties of a volume**: named sets of fields given to a kind of
  object (the solids, once they are measured, milestone 02.8), such as
  Use, Floor finish and State. The same lists serve them.
- Labels and tables from these values, and IFC property sets.

### D7 — Order of work

Each delivery is its own pull request:
1. **Ten rows:** D4, the helper and the test, for every dropdown. *Built.*
2. **Lineweight:** D2's core operation, its binding and stub, and the
   Properties palette's dropdown. *Built.*
3. **The lists follow the selection:** D1, and D3's new order. *Built
   before delivery 2.*
4. **Their look:** D3's samples, *Other…* and *Lineweight Settings…*,
   and the layer rows with their states. *Built.*
5. **The layer tools:** D3's commands, their icons (canvas review first)
   and their buttons. *Built.*
6. **The Predefined Lists tab:** D5. *Built.*
7. **Subcategory and Model:** D6's two new fields of the block data, in
   the core, its XRECORD, the dialogs and the budget's grouping. *Built.*
8. **The lists:** D6's lists in the drawing, the Custom Lists tab, and the block
   data's fields as dropdowns. *Built.*
9. **The library and dependent lists:** D6's library file, the copy
   into the drawing, dependent lists, and Import and Export. *Built.*

*All nine merged by 2026-12-24.* On the reference machine, the Home tab with
the layer tools and the lists takes 11 ms more at start-up
([report](../../testing/reference-machine/2026-12-27/startup.txt)). Left to
check, in AutoCAD and ProgeCAD: an object's own lineweight and a drawing with
block data and lists of values.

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
