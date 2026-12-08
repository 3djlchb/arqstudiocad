# Ribbon layout, quick access toolbar and menu bar toggle — design brief

Status: decided (maintainer, 2026-12-07), recorded in
[ADR 0049](../architecture/adr/0049-ribbon-and-quick-access.md), which
binds over this brief where they differ. Built: the three-row ribbon and the
draw and modify icons (#332, #333). To build: the quick access toolbar, the
menu bar toggle and the combos.
Related decisions: ADR 0006 (i18n), ADR 0013 (application shell), ADR 0015
(workspaces: ribbon, menu bar).
Layout reference: Open CAD Studio's ribbon (GPL-3.0, credited in
`THIRD_PARTY.md`), its Home tab's groups and their order, reviewed at
[`d6bfb83`](https://github.com/HakanSeven12/OpenCADStudio/tree/d6bfb83bb3f506ef602a246604af2bfd9b4c263b/crates/ocs_commands/src/modules)
(`registry.rs`, `draw/mod.rs`); no code copied. Menu bar toggle: AutoCAD's
and progeCAD's quick access toolbar drop-down.

## 1. Purpose

Show the 2D drafting commands the way AutoCAD users expect: the most used
ones large, the rest small and close together, so a whole tab fits a
1366 px screen with fewer sideways scrolls; and let the user hide the menu
bar and bring it back from the quick access toolbar, as AutoCAD does.

## 2. Window, top to bottom (`01-menu-bar-draw-menu.png`)

1. **Title strip**: application icon, the **quick access toolbar**, the
   drawing's name centered.
   *Decided otherwise (ADR 0049 D3):* the operating system's own title
   bar, then the quick access toolbar in a row of its own.
2. **Menu bar**, as `main_window.py` builds it today: File, Edit, View,
   Tools, Insert, Draw, Modify, Help, with their mnemonics. Its menus show
   each command's icon where it has one (Draw › Line … Spline).
3. **Ribbon tabs**: Home, 3D, Insert, Annotate, View (today's tabs, Open CAD
   Studio's order: drafting, modeling, insert, annotate, view).
   *Built (ADR 0049 D8):* a Manage tab is added last. Its Configuration list
   opens Ribbon Tab Order…, where the user sets the tabs' order.
4. **Ribbon** (§4), then model space.

## 3. Quick access toolbar (`02-quick-access-menu.png`, `03-menu-bar-hidden.png`)

- Buttons, icon only (16 px), tooltip and accessible name = the command's
  text: New, Open…, Save, Save As… | Undo, Redo. These leave the ribbon's
  File and History groups.
- Last, a **drop-down button** (a bar over a down chevron), accessible name
  "Customize Quick Access Toolbar". Its menu has a muted title "Customize
  Quick Access Toolbar", a separator and one item:
  - **Hide Menu Bar** while the menu bar shows;
  - **Show Menu Bar** while it is hidden.
- Choosing the item hides or shows the menu bar at once; the ribbon moves
  up or down with it. The choice is remembered between sessions (AutoCAD's
  `MENUBAR`: 0 hidden, 1 shown). Default: shown.
- With the menu bar hidden, every command stays reachable from the ribbon,
  the command line and shortcuts; Alt still opens nothing (as AutoCAD).
- *Built (2026-12-07; ADR 0049 D5's note):* as described here, under the
  system's title bar (§7.5). The command line's MENUBAR sets the same
  setting.

## 4. Home tab groups (Open CAD Studio's order)

Large buttons: 32 px icon over the name, three rows high. Small buttons:
16 px icon beside the name, 22 px rows. Small buttons fill columns of three,
top to bottom (implemented with the drop-downs ▾, ADR 0049 D8). A combo
takes a small button's place, one row high (ADR 0049 D6); the layer and
linetype combos are built, the color and lineweight ones come with the
current color and lineweight in the core.

| Group | Large | Small (columns, top to bottom) |
|---|---|---|
| Draw | Line, Polyline, Circle ▾, Arc ▾ | Rectangle, Ellipse, Spline |
| Modify | — | Move, Copy, Stretch · Rotate, Mirror, Scale · Trim ▾ (Extend), Fillet ▾ (Chamfer), Array ▾ (rectangular, polar, path) · Erase, Explode, Offset · Break, Join |
| Text | Text ▾ (Multiline, Single Line) | — |
| Layers | Layers… | the current layer combo |
| Block | Insert ▾ | Create Block…, Edit Block… |
| Properties | Match Properties | color, linetype and lineweight combos (ByLayer); the linetype one built, alone on the first row until the other two arrive |

The layer and property combos are new to the ribbon (Open CAD Studio has
them); they show and set the current values, as AutoCAD's. Commands without
an icon yet show a dashed square in the mockup; in the application they
show their name alone until their artwork arrives.
*Drawn (maintainer, 2026-12-07):* Text, Layers, Insert, Create Block, Edit
Block and Match Properties, in `icons_annotate/`, `icons_layers/`,
`icons_block/` and `icons_properties/`; the mockup shows them now.

## 5. Internationalization

New `tr()` source strings and their Spanish catalog entries:

| English | Spanish |
|---|---|
| Customize Quick Access Toolbar | Personalizar barra de acceso rápido |
| Hide Menu Bar | Ocultar barra de menús |
| Show Menu Bar | Mostrar barra de menús |
| Array (drop-down) | Matriz |
| Insert (drop-down) | Insertar |

Every other text is already in the catalogs.

## 6. Icons (`00-draw-icons.png`, implemented)

- Rectangle (two opposite corners), Ellipse (an axis's two ends and the
  other half axis) and Spline (its fit points) join Line, Polyline, Circle
  and Arc in `resources/icons/icons_draw/`.
- Both themes have both sizes, 16 and 32 px, Open CAD Studio's
  (maintainer, 2026-12-07; the 18, 24, 48 and 54 px drawings are retired).
  The 32 px drawing serves from 24 px up, the 16 px one below.
- Each size is drawn from its own file (`SizedSvgEngine`): before, Qt's SVG
  engine scaled the last drawing added to every size, menus and toolbars
  included.
- The classic layout's Draw toolbar shows the same icons at 16 px, as
  AutoCAD's, since it shares the ribbon's actions, and follows the theme.
- House style: `resources/icons/README.md`.

## 7. Open decisions (maintainer)

1. *Decided (maintainer, 2026-12-07; ADR 0015):* three rows with 32/16 px
   icons (§4), replacing one row with 54 px icons.
2. *Decided (maintainer, 2026-12-07; ADR 0049 D5):* the menu bar can be
   hidden from the quick access toolbar (§3), in the Ribbon layout only,
   remembered and shown by default; this amends ADR 0015.
3. *Decided (maintainer, 2026-12-07; ADR 0049 D4):* File and History move
   to the quick access toolbar (§3).
4. *Decided (maintainer, 2026-12-07; ADR 0049 D6):* the layer and property
   combos in the ribbon (§4), in a pull request of their own, later.
5. *Decided (maintainer, 2026-12-07; ADR 0049 D3):* the quick access
   toolbar is a row of its own under the operating system's title bar; the
   window keeps its native frame (not the title strip of §2).

## 8. Acceptance criteria (once decided)

- The quick access drop-down's item reads Hide Menu Bar or Show Menu Bar
  for the menu bar's state, toggles it, and the state survives a restart.
- Every command in a ribbon group is also in a menu, the command line or
  both, so hiding the menu bar loses no command.
- Ribbon buttons keep their names as tooltips and accessible names.
- Both themes and both languages are checked by tests (layout at 1366 ×
  768 without clipped group titles).

## 9. Mockup reference

Rendered from the interactive mockup the maintainer reviewed (English
source strings; dark theme unless named):

- `ribbon-quick-access/00-draw-icons.png` — the draw icons, both themes,
  at the sizes reviewed first (18 to 54 px, retired since).
- `ribbon-quick-access/01-menu-bar-draw-menu.png` — menu bar shown, Draw
  open.
- `ribbon-quick-access/02-quick-access-menu.png` — the drop-down, Hide
  Menu Bar.
- `ribbon-quick-access/03-menu-bar-hidden.png` — menu bar hidden, the
  drop-down offering Show Menu Bar.
- `ribbon-quick-access/04-light-theme.png` — light theme.
