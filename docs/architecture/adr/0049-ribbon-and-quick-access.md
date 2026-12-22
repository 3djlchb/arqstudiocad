# 0049. The ribbon, its icons, the quick access toolbar and the menu bar toggle

Date: 2026-12-07 · Status: Proposed · Amends [0015](0015-workspaces.md) (the ribbon layout; the menu bar in the Ribbon layout) · Builds on [0013](0013-application-shell.md) D5.1

## Context

ADR 0015 gave the Ribbon layout one row of 54 px buttons (maintainer,
2026-10-25) and kept the menu bar in both layouts. On 2026-12-07 the
maintainer reviewed an interactive mockup of a ribbon in the manner of
AutoCAD and Open CAD Studio
([ribbon-quick-access.md](../../design/ribbon-quick-access.md)). The brief
left four questions open (§7). The maintainer decided them that day:

1. **Three rows**, as AutoCAD's, replacing the one row.
2. The **menu bar can be hidden** and shown again from the quick access
   toolbar's drop-down, remembered between sessions (AutoCAD's `MENUBAR`)
   and shown by default.
3. **New, Open, Save, Save As, Undo and Redo** move to the quick access
   toolbar and leave the ribbon.
4. The **layer and property combos** in the ribbon come in a pull request
   of their own, later.

Two pull requests, made in Claude Desktop with Claude Design and merged on
2026-12-07, have since built part of this and set the parameters that later
work must follow:

- **#332** built decision 1 with Open CAD Studio's sizes, so icons take
  less of the screen. Groups are three 22 px rows high. Command icons are
  drawn at 16 and 32 px only, and the classic toolbars show them at 16 px.
  It changed ADR 0015's ribbon note; the 18 px small icons the brief first
  proposed were retired with the 24, 48 and 54 px drawings.
- **#333** drew the Modify group's eighteen icons at those sizes. It
  extended the house style with roles for what is there, what goes and
  what the command makes.

Still to build: the quick access toolbar, moving the File and History
groups out of the ribbon, the menu bar toggle, and the combos. *(All but
the combos have since been built: D5's note.)* The question
of where the quick access toolbar goes was answered by the maintainer on
2026-12-07: a row of its own (D3).

Two agents work on the interface: Claude Design (with Claude Desktop) and
Claude Code. They need one record of the parameters and of who does what,
so neither redraws or rebuilds what the other has made.

## Decision

### D1 — The ribbon's geometry (built in #332)

These values are binding. A change to one is the maintainer's decision,
recorded as a dated note in this ADR, and made in the code and in its
tests together.

| Parameter | Value | Where |
|---|---|---|
| Rows in a group | 3 | `ribbon.ROWS` |
| Row height | 22 px | `ribbon.ROW_HEIGHT` |
| Gap between rows | 2 px | `ribbon.ROW_GAP` |
| Large button | 32 px icon over the name, three rows high (70 px) | `command_icons.LARGE_ICON`, `ribbon.LARGE_HEIGHT` |
| Large button's name | two words or more on two lines, broken where the longer line is shortest, so the button is as wide as that line (maintainer, 2026-12-10); the icon at the same height in every large button; with a list, the arrow after the name, a split button's icon running it and its name opening the list | `ribbon.two_lines`, `ribbon.LargeButton` |
| Small button | 16 px icon beside the name, one row; the icon alone once [ADR 0067](0067-ribbon-names-and-help-popups.md) is built (maintainer, 2026-12-22) | `command_icons.SMALL_ICON` |
| Small buttons | fill columns of three, top to bottom; a large button after small ones starts its own column | `RibbonGroupWidget` |
| Which buttons are large | each group's `large` set, as data | `workspaces.RibbonGroup.large` |
| Classic toolbars | 16 px icons, as AutoCAD's | `workspace_switcher` |

What ADR 0015 already decided still holds:

- the groups as data in `arqstudiocad.workspaces`, one `QAction` per
  command;
- folding the ribbon by double-clicking a tab;
- a tab wider than the window scrolls sideways;
- a button's name as its tooltip and accessible name (the tooltip becomes
  the help popup of ADR 0067 D2).

The Home tab's groups follow Open CAD Studio's order (brief §4).

**Large names on two lines (maintainer, 2026-12-10).** A large button's
name of two words or more stands on two lines under its icon, as
AutoCAD's ("Insertar / bloque", "Igualar / propiedades"), to keep the
ribbon's width for the commands to come; this holds for every tab, every
language and every large button added later. The break is made when the
name is shown, never in the catalogs; the action, the tooltip and the
accessible name keep the name whole. A large button with a list shows
AutoCAD's arrow after its name, not at its side; a split button runs its
command from its icon and opens its list from its name and arrow, each
part lit on its own (maintainer, 2026-12-10). Measured in Spanish, the
Home tab's Insert Block 114 to 59 px and Match Properties 128 to 81 px,
and the ribbon's groups together 3668 to 3232 px (2840 in English, from
3196).

### D2 — Command icons (#332, #333)

- **Sizes:** each icon is drawn at 16 and 32 px, in both themes
  (`dark-themes`, `clear-themes`), one file per size
  (`<drawing>-<size>.svg`).
- **Which file is shown:** `command_icons.SizedSvgEngine` draws the 32 px
  file from 24 px up (Open CAD Studio's `LARGE_ART_MIN`) and the 16 px one
  below. No size is scaled from another's file.
- **Folders:** each ribbon group has its own folder, named after it:
  `icons_draw/`, `icons_modify/`, and then for instance `icons_annotate/`,
  `icons_block/`, `icons_modeling/`, `icons_view/`. A group gets its folder
  with its first icon.
- **House style,** written out in
  [resources/icons/README.md](../../../resources/icons/README.md), which is
  the authority for its details:
  - `viewBox="0 0 24 24"` at both sizes, no fill, round caps and joins;
  - stroke widths 2.25 at 16 px and 1.5 at 32 px;
  - orange `#FF8A1F` dots of radius 2.5 at 16 px and 2 at 32 px mark the
    points the command asks for;
  - in modify icons, each stroke has a role:
    - the theme's color for what is there;
    - the same color at opacity 0.45 for what goes or was there before;
    - orange for what the command makes or changes.
  - The light and dark drawings differ in color only.
  - Plain SVG: no editor metadata, embedded images or styles.
- **Without artwork,** a command shows its name alone, never a placeholder
  image.
- **Tests:** a new group's icons come with a test of their sizes, folder and
  style, as `test_command_icons.py` and `test_modify_icons.py`.
- *Added (maintainer, 2026-12-07):* the mockup's last dashed buttons
  (Text, Layers, Insert, Create Block, Edit Block, Match Properties) were
  drawn in this style and reviewed on the mockup's canvas, where the
  maintainer chose Text's option A. They live in `icons_annotate/`,
  `icons_layers/`, `icons_block/` and `icons_properties/`, and
  `test_home_icons.py` checks them.
- *Added (maintainer, 2026-12-09):* the rest of the ribbon's buttons were
  drawn the same way and reviewed on the canvas, Budget with a dollar sign:
  - the 3D tab's twelve;
  - the View tab's five;
  - the Manage tab's Ribbon Tab Order;
  - the block editor's Save and Close;
  - the menus' Close, Options and Drafting Settings.

  They live in `icons_modeling/`, `icons_view/`, `icons_manage/`,
  `icons_tools/`, `icons_block/` and `icons_actions/`, and
  `test_other_icons.py` checks them. Every ribbon button now has artwork.

### D3 — The quick access toolbar: a row of its own

*Recent Files joins it after Open, by default (ADR 0065 D1, 2026-12-21).*

*Its buttons are the user's since ADR 0055 D5 (delivery 3, 2026-12-14): Interface
Settings' Toolbars page, kept per workspace; its ▾ adds More Commands….*

- In the **Ribbon layout**, the quick access toolbar is a **row of its own,
  directly under the operating system's title bar**. The window keeps its
  native frame. The title bar is not drawn by the application, because a
  frameless window has to redo dragging, snapping to screen edges, resizing
  and the window buttons on Windows, macOS, X11 and Wayland, and Wayland
  restricts it.
- Its buttons show the icon only, at 16 px. A button's tooltip and
  accessible name are its command's text. They are, in order: New, Open…,
  Save, Save As…, a separator, Undo, Redo, and last the **Customize Quick
  Access Toolbar** drop-down (brief §3). They are the same `QAction`s as the
  menus, so the shortcuts and the enabled states are shared.
- The **Classic layout** has no quick access toolbar: its Standard toolbar
  holds New, Open, Save, Undo and Redo, and its File menu Save As.
- Letting the user add or remove buttons (AutoCAD's customization) is
  later work, with the user customization ADR 0015 leaves for later.

### D4 — File and History leave the ribbon

- The ribbon's File and History groups are removed. New, Open, Save, Save
  As, Undo and Redo are in the quick access toolbar.
- Close stays in the File menu, on the drawing's tab and on its shortcut.
- Every command stays reachable from the menus, the command line or its
  shortcut (brief §8).

### D5 — Hiding the menu bar (amends ADR 0015)

- The quick access toolbar's drop-down has a muted title and one item:
  - **Hide Menu Bar** while the menu bar shows;
  - **Show Menu Bar** while it is hidden.
- Choosing the item hides or shows the menu bar at once.
- The choice is the **user's**, kept in the application's settings (ADR
  0029 D5) as AutoCAD keeps `MENUBAR`, and shown by default.
- It applies to the Ribbon layout only. The **Classic layout always shows
  the menu bar**, which is how it reaches its commands.
- ADR 0015's "the menu bar stays in both" now reads: it stays in Classic,
  and in Ribbon unless the user hides it.
- *Built (2026-12-07), D3 to D5:*
  - `ui/quick_access.py` holds the toolbar. The window keeps it on the
    first row, just above the ribbon, even when a saved arrangement is
    restored or the layout is reset.
  - *Fixed (2026-12-21):* the menu bar showed above the quick access
    toolbar, as Qt puts a window's menu bar above its toolbars. The two
    rows are now the window's menu widget, the quick access toolbar first
    and the menu bar under it, each closed by a line as the mockup's (brief
    §2), out of the toolbars' saved arrangement.
  - The drop-down's drawing (a bar over a chevron, as the mockup) is
    `icons_actions/<theme>/customize-quick-access.svg`.
  - The setting is the user's `menubar`, which the command line also sets
    with **MENUBAR** (0 hidden, 1 shown), as AutoCAD's system variable.
  - The window holds every command's action, so the shortcuts still work
    with the menu bar hidden.
  - With File and History gone, a tab's groups touch, 2 px apart as the
    mockup's. With the Linux development machine's fonts, the Home tab then
    fits 1366 px in English and Spanish (Spanish needs 1347 of 1358 px).
    The width depends on each system's fonts, so it is checked by hand, not
    by a test; on Windows it is still to be checked.

### D6 — The layer and property combos, later

- The current layer, color, linetype and lineweight combos (brief §4) come
  in a pull request of their own, after D3 to D5.
- They show and set the current values, as AutoCAD's. They are designed in
  that pull request against this ADR's row height.

*Built, part 1 (2026-12-08):* the current layer and current linetype
combos, with the core's API as it stands.

- A ribbon group names a combo as data, a `control:` entry in its
  commands (`CURRENT_LAYER`, `CURRENT_LINETYPE` in `workspaces.py`), with
  its width; `workspaces.py` stays free of Qt. The window gives the ribbon
  a factory for each control (`ui/ribbon_controls.py`); a ribbon built
  without one leaves the control out.
- A control takes a small button's place: one row, 22 px high, at the
  mockup's width (170 px for the layer, 130 px for a property).
- Each combo follows the drawing in front and its changes (an undo, a layer
  made current elsewhere, renamed or recolored, a linetype loaded).
  Choosing an entry is one change through the session, one undo step. A
  refused one is reported on the command line and the combo shows the
  drawing as it is.
- The layer combo shows each layer's color swatch and name. A frozen layer
  is listed but cannot be chosen, as the core refuses it.
- The linetype combo lists ByLayer, ByBlock, then the loaded linetypes.
- The color and lineweight combos waited for the current color and
  lineweight in the core; part 2 adds both.
- With the combos, the Home tab is wider than 1366 px: about 1460 px in
  English and 1610 px in Spanish with the application's fonts on Linux. It
  scrolls sideways, as any tab wider than the window does. No group title
  is clipped.

*Built, part 2 (2026-12-08):* the current color and lineweight, in the core
and in the ribbon.

- The core keeps the current color (CECOLOR) and lineweight (CELWEIGHT) in
  the drawing's header, as it keeps the current linetype. What is drawn
  next takes them. A copy, an array, an offset or an exploded part keeps
  its source's, as with the linetype. Each change is one undo step, named
  CECOLOR or CELWEIGHT.
- The color is ByLayer, ByBlock, an index 1 to 255 or RGB; no color and
  index 0 are refused. The lineweight is ByLayer, ByBlock, Default or one
  of AutoCAD's 24 standard values, written as layers show theirs
  (`"0.25 mm"`). A value a file carries that no entity may take reads as
  ByLayer.
- The DWG and DXF codecs already read and write both header variables;
  tests check the round trip. DXF's header holds CECOLOR as an index only
  (group 62), as AutoCAD writes it, so a true color reads back from DXF as
  its nearest index; DWG keeps it.
- Opening the saved files in AutoCAD and ProgeCAD is still to be checked,
  on the Windows laptop.
- The Properties group holds the three combos the mockup shows, top to
  bottom: color, linetype, lineweight, each 130 px.
- The color combo lists ByLayer (its swatch the current layer's color),
  ByBlock, the nine standard colors, the colors used recently, the current
  one if it is none of these, and More colors…, which opens the color
  picker. Cancelling the picker changes nothing.
- The lineweight combo lists ByLayer, ByBlock, Default and the standard
  values.

### D8 — Drop-downs, the Manage tab and the user's tab order

*Added (maintainer, 2026-12-07).* The Home groups follow the brief's §4
table, drop-downs included, and the tabs' order is the user's:

- A ribbon button may have a **drop-down list** (`DropDown` in
  `workspaces.py`). A command's button is AutoCAD's split button: a click
  runs the command, its arrow opens the list (Circle, Arc, Trim, Fillet,
  Insert). A `menu:` name is a button that only opens its list, shown with
  its title and its first item's icon (Array, Text, Configuration).
- An item may be a command and the option it starts with (`CIRCLE 2P`,
  `CIRCLE 3P`, `ARC C`): its action runs the command and answers its first
  prompt with the option, as typing it would.
- The list belongs to the button, not to the shared `QAction`, so the menu
  bar's item stays a command and never becomes a submenu.
- A **Manage** tab comes last, before contextual tabs. Its Interface group
  holds the commands that arrange the interface. The first one is
  **Configuration**, a list whose first item is **Ribbon Tab Order…**
  (`RIBBONTABS`). *Since ADR 0055 (2026-12-13), Configuration is a button
  that opens Interface Settings (`CUI`), and `RIBBONTABS` opens its Ribbon
  Tabs page, where the tabs are ordered as below.*
- `RIBBONTABS` lists the discipline's tabs. The user moves them with Move
  Up and Move Down or by dragging, or restores the Default Order. OK
  applies the new order at once and keeps the tab in front.
- The order is remembered per discipline (`workspace/<discipline>/ribbon_tabs`).
  The default order (today's: Home, Insert, Annotate, 3D, View, Manage)
  leaves no setting behind. A tab the saved order does not name, such as a
  newly added one, takes its default place after the named ones; an unknown
  name is ignored. Contextual tabs (Block Editor) are not listed, and always
  come after the others.

### D7 — Who does what

| Work | Who |
|---|---|
| Icon artwork (SVG, D2), mockups, the design briefs in `docs/design/` and their screenshots | Claude Design, with Claude Desktop |
| Layout code (ribbon, quick access toolbar, menus), settings, commands, catalogs (`tr()`), tests of behavior, ADRs | Claude Code |
| Reviewing mockups and icons, and deciding | the maintainer |

- An icon pull request carries its SVGs, their mapping in
  `command_icons.py` and the style test. A layout pull request does not
  draw icons: a command without artwork shows its name (D2).
- Before interface work, each agent reads this ADR, the brief and the
  icons README. Each also follows the repository's rules: check open pull
  requests and branches first, use its own working copy and branch name,
  and never stack one pull request on another.
- A new design question goes to the brief's open decisions, and the
  maintainer's answer comes here as a dated note.

## Consequences

- The layout's numbers live in a few named constants and in one README, so
  both agents build to the same values, and a test fails if they drift.
- The window keeps its native frame on every platform, at the cost of one
  row of height that a custom title bar would not use. The
  ribbon tab bar and the hidden menu bar give it back.
- With the menu bar hidden, the Ribbon layout loses no command. Tests check
  this.
- Deliveries, each with its tests, Spanish catalog entries and both themes:
  1. the quick access toolbar row, and the File and History groups out of
     the ribbon (D3, D4), built;
  2. the menu bar toggle, remembered (D5), built;
  3. the layer and property combos (D6): the layer and linetype ones
     built; color and lineweight to come.
- Each delivery is checked at 1366 × 768 for no clipped group titles (brief
  §8).
- These deliveries, #332 and #333 touch start-up, so they are measured on
  the reference machine. #332 and #333 were measured there on 2026-12-07
  ([report](../../testing/reference-machine/2026-12-07/ribbon-and-otrack.txt)).
- When accepted, ADR 0015's status reads "amended by 0049".
