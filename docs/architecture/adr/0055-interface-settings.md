# 0055. Interface Settings: the ribbon's tabs and buttons, command aliases and toolbars

Date: 2026-12-13 · Status: Proposed (its mockup approved and its choices made by the maintainer, 2026-12-13) · Builds on [0015](0015-workspaces.md) (workspaces), [0049](0049-ribbon-and-quick-access.md) (the ribbon, its tab order and the quick access toolbar) and [0006](0006-i18n.md) (commands and their aliases)

## Context

The Manage tab's Interface group had one button, **Configuration**. It
opened a list whose only item, **Ribbon Tab Order…** (`RIBBONTABS`),
opened a dialog to order the ribbon's tabs (ADR 0049 D6). Three other
things about the interface could not be changed:

- the place of each button inside its tab;
- the commands' aliases (AutoCAD keeps them in `acad.pgp` and edits them
  with ALIASEDIT);
- the Classic layout's toolbars and the quick access toolbar.

The maintainer asked for one dialog that does all of this. A mockup on the
design canvas (artboard *Configuración de la interfaz*) was revised once:
its first page, now *Ribbon Tabs*, gained a second part for the chosen
tab's buttons. The maintainer approved it on 2026-12-13 and answered its
open questions.

## Decision

### D1 — One dialog, three pages *(maintainer)*

**Interface Settings** (`CUI`, AutoCAD's name for customizing its
interface) has three pages:

1. **Ribbon Tabs**: the tabs' order, and the buttons of each tab (D2, D3).
2. **Command Aliases** (D4).
3. **Toolbars**, the quick access toolbar among them (D5).

It opens from two places:

- the Manage tab's **Configuration**, now a large button that runs `CUI`.
  It is no longer a list. The button keeps the name Configuration on the
  ribbon (`RibbonGroup.titles`), while menus call it Interface Settings;
- **Tools › Interface Settings…**, between Drafting Settings and Options.

`RIBBONTABS` stays, and opens the dialog at its Ribbon Tabs page.

OK applies the changes at once; Cancel leaves the interface as it was.

### D2 — Ribbon Tabs, part one: the tabs' order

This is what `RIBBONTABS` did before (ADR 0049 D6): Move Up, Move Down,
dragging, Default Order. It is kept per discipline as before
(`workspace/<discipline>/ribbon_tabs`). The tab chosen here is the one
whose buttons part two shows.

### D3 — Ribbon Tabs, part two: each tab's buttons *(maintainer)*

The chosen tab's groups are listed with their buttons: commands, drop-down
buttons, panels and controls. A button can:

- move left or right within its group;
- go to the group before or after it in the same tab, as the last button
  of the group before or the first of the group after.

A **group** can also be chosen and moved left or right within its tab, with
all its buttons, in every tab *(maintainer, 2026-12-14)*. The arrangement
already lists the groups in order, so the settings saved before keep
working: a group it leaves out (one added since) comes last, an unknown one
is ignored (`group_order`). The chosen group is outlined in the preview.

**A button never leaves its tab, nor does a group.** Buttons are not added, removed or hidden
here. Reset Tab puts the tab back as the discipline has it. A preview shows
the tab's groups with their buttons' icons.

- A button keeps its size, drop-down list, panel, control width and ribbon
  name in whichever group it goes (`arranged_tab`).
- A group left empty is not shown on the ribbon. The dialog still lists it,
  so buttons can go back into it.
- The arrangement is kept per discipline and tab
  (`workspace/<discipline>/ribbon_tab/<tab>`) as JSON: each group's name
  and its buttons.
- The discipline's own arrangement leaves no setting behind. A button the
  setting does not name, such as one added in a later version, comes last
  in its own group. Unknown names, other tabs' buttons and repeated ones
  are ignored, so an old setting never breaks the ribbon.

### D4 — Command Aliases *(maintainer)*

One row per alias, as in AutoCAD's ALIASEDIT, sorted by alias or by
command. A filter shows all of them, English, Spanish, the user's, or the
commands without an alias.

- The user adds, edits and deletes their own aliases.
- The aliases that come with the application can be turned off but not
  deleted. A user alias of the same name replaces one.
- An alias that repeats another one, or a command's name, is refused with a
  message.
- The aliases are the user's settings, one set for every workspace. They
  are never written into the language catalogs.
- **Importing and exporting `.pgp` files** (AutoCAD's and ProgeCAD's
  aliases) **comes later**, in a delivery of its own.

### D5 — Toolbars *(maintainer)*

The commands are listed by ribbon tab and group. The toolbar chosen gets
them added, removed, moved, or a separator, or is reset, with a preview.

- The toolbars that can be edited are the Classic layout's (Standard,
  Draw, Modify, Layers) and the **quick access toolbar**, which today is
  fixed (ADR 0049 D3).
- **No new toolbars** are created.
- What the user changes is kept per discipline, like the ribbon.

### D6 — Order of work

Three deliveries, each a pull request:

1. **The dialog and its Ribbon Tabs page** (D1–D3): `CUI`, the
   Configuration button, the Tools menu item, `RIBBONTABS` opening the
   page. The old Ribbon Tab Order dialog goes.
2. **Command Aliases** (D4): the core of user aliases (the registry's
   lookup, the settings), then the page.
3. **Toolbars** (D5): toolbars and the quick access toolbar built from the
   user's settings, then the page.

Importing and exporting `.pgp` files come after, when the maintainer asks
for them.

### D7 — Delivery 1, as built (2026-12-13)

- `workspaces.py`:
  - `Arrangement`, `tab_arrangement`, `placed_buttons` and `arranged_tab`;
  - `RibbonGroup.titles` and `button_title`;
  - the Manage tab's Interface group is `CUI`, a large button named
    Configuration.
- `ribbon.py`: a page per tab, built from the tab's arrangement;
  `Ribbon.set_arrangement` rebuilds that page alone, keeping the tab in
  front; `Ribbon.groups` lists every tab's groups as shown.
- `workspace_switcher.py`: `tab_arrangement_setting`, `read_arrangement`,
  `tab_arrangement` and `set_tab_arrangement`.
- `ui/interface_settings_dialog.py` replaces
  `ui/ribbon_tab_order_dialog.py`.
- `UiServices.show_ribbon_tab_order` becomes
  `show_interface_settings(page)`.

### D8 — Delivery 2, as built (2026-12-14)

- `commands/aliases.py`: `AliasSettings`, the user's aliases (each to an
  English command name) and the built-in aliases turned off, every name
  folded as a typed one; kept as JSON in the `aliases` setting and read
  defensively (a damaged setting leaves the built-in aliases). `AliasRow`
  is one row of the page.
- `CommandRegistry.find` looks a typed name up in this order: `_NAME`
  (English, never changed); the user's alias; a built-in alias turned off
  finds nothing; then the English names and aliases and the active
  language's names, as before (ADR 0006). A command's own name is never
  an alias: it cannot be turned off, and no user alias takes it.
- `CommandRegistry.alias_settings`, `set_alias_settings`, `alias_rows`,
  `alias_problem` and `command_names`. `names()`, for completion, adds the
  user's aliases and leaves out those turned off.
- The **Command Aliases** page: a search (by alias, command or its shown
  name), Sort by (alias or command), Show (all, English, the active
  language, the user's, turned off, commands without an alias), the table
  (Alias, Command, Name, Language, Origin) and the form: New, Save Change,
  Delete for a user alias or Turn Off / Turn On for a built-in one, and
  Restore Defaults. A refused alias says why and adds nothing. OK applies
  at once; the built-in aliases alone leave no setting.
- `ALIASEDIT`, as AutoCAD's, opens the dialog at this page (Spanish
  `EDITALIAS`).

### D9 — Delivery 3, as built (2026-12-14)

- `workspaces.py`: `ToolbarItems`, `QUICK_ACCESS` (moved from
  `ui/quick_access.py`) and `QUICK_ACCESS_TOOLBAR`; `default_toolbars`
  (the quick access toolbar first, then the discipline's Classic ones);
  `kept_items` (a separator, or a known command once: a toolbar shows an
  action once); `group_commands` (a group's commands and drop-down items
  in its order, not its controls or panels).
- `workspace_switcher.py`: `workspace/<discipline>/toolbar/<name>` (JSON,
  null a separator), `read_toolbar`, `toolbar_items`, `shown_items`,
  `set_toolbar_items` (rebuilds a Classic toolbar at once) and
  `toolbars_changed`.
- The quick access toolbar is now data: `set_items`, kept per discipline
  as the other toolbars, and its ▾ offers **More Commands…**, which opens
  this page (as the mockup).
- The **Toolbars** page: the commands by ribbon tab and group, Add and
  Remove, the toolbar chosen (quick access first), Move Up, Move Down,
  Separator, Reset Toolbar, a note and a preview. A command already on the
  toolbar is not added twice: the page says so and points at it.
- `TOOLBAR` (alias `TO`, Spanish `BARRAHERR`), as AutoCAD's, opens the
  dialog at this page.

## Consequences

- One place for everything about the interface. AutoCAD users find it as
  `CUI`, and `RIBBONTABS` keeps working.
- What the user arranges is data in their settings, read defensively: a
  later version that adds or renames buttons still shows every button.
- The ribbon now rebuilds one tab's page when its arrangement changes.
  It does not rebuild the whole ribbon.
- Delivery 2 changes how a typed name becomes a command: the user's aliases
  come before the catalogs' aliases. Delivery 3 makes the quick access
  toolbar data instead of code (done in delivery 3, D9).
