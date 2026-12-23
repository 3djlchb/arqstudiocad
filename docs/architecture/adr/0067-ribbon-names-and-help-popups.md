# 0067. Ribbon names on large icons only, and a help popup on every icon

Date: 2026-12-22 · Status: Accepted (the design approved by the maintainer, 2026-12-22: the boards "Cinta: texto solo en los iconos grandes, popup en todos" and "Popup: nombre y función de cada icono" on the canvas) · Milestone 02.27 · Amends [0049](0049-ribbon-and-quick-access.md) D1 (a small button's name; the tooltip) and D8 (the drop-down lists), [0061](0061-annotate-tab-text-and-dimensions-groups.md) D1, D3 and D7 (small buttons and a group's panel) · Builds on [0055](0055-interface-settings.md) (the ribbon the user edits), [0006](0006-i18n.md) (`tr()`)

## Context

Every ribbon button shows its name: a large one under its icon, a small one
beside it. Names are longer in some languages than in others, and every new
command makes the ribbon wider. In Spanish the Home tab is about 1680 px
wide, so it scrolls sideways on a 1366 px screen, and on a 1440 px one.

A button's tooltip only repeats its name. Nothing in the window says what a
command does.

The maintainer asked for icons without names, each with a popup giving its
name and what it does, "concise and explanatory, as AutoCAD's", for the
icons made so far and for those to come. The first mockup took every name
out. After trying it, the maintainer kept the names of the large icons, in
the ribbon and in the drop-downs, and approved that version. The interface
is to go on in this direction, with few names and mostly icons.

## Decision

### D1 — The name goes with the size

| Where | Large icon (32 px) | Small icon (16 px) |
|---|---|---|
| The ribbon | icon and name, as ADR 0049 D1 has it (two lines, the ▾ after the name) | icon only |
| A button's list | the list of a large button: icons of 32 px, each with its name | the list of a small button: a row of icons only |
| A group's panel (ADR 0061 D7) | icon and name | icon only |

- **It holds for every tab,** every language, and every icon added later.
  Which buttons are large stays each group's `large` set.
- **A small button** is 26 px wide, 38 px with a ▾; its rows and gaps do
  not change.
- **Values keep their text:** the lists of layers, colors, linetypes,
  lineweights, styles and heights show the current value. So do the names
  of the groups and of the tabs.
- **An item without an icon shows its name,** large or small: a command
  without artwork (ADR 0049 D2), and the viewport layouts. It is never an
  empty button.
- **Associative** (ADR 0061 D3) becomes an icon that stays pressed while it
  is on. Its drawing is reviewed with those of D4.
- The menu bar and the context menus keep icon and name.

*Built, delivery 3 (2026-12-23):* `SmallButton`, `IconList` and `NamePanel`
in `ui/ribbon.py`. A list's rows are 42 px high with their names, an icon
of a row 30 × 28 px. In a list or a panel the arrow keys go from one icon to
the next and Enter runs it; a row's popups show under it, a named list's
beside it.

### D2 — The help popup

Every icon shows it: the ribbon's, large and small, those in its lists and
panels, its value lists and its gears; the quick access toolbar; the
classic toolbars; the navigation bar; the status bar's switches.

- **What it says,** in this order:
  1. the name, in bold, with the shortcut in parentheses if it has one;
  2. what it does;
  3. the command's name, in a monospaced font under a thin line, for who
     prefers to type it. An icon that runs no command has no third part.
- **All at once,** after the pointer rests on the icon for about half a
  second; sooner on the next icon while one is showing. It goes when the
  pointer leaves, on a click, on Esc and when a list opens.
- **By keyboard too:** an icon that takes the focus by the keyboard shows
  it.
- **Where:** under the ribbon, never over its icons; above the status bar;
  at the left of the navigation bar; beside a list's row, and under a row
  of icons. It stays inside the screen.
- **It never takes the focus or a click.** Both themes.
- **Other tooltips** (a dialog's field, a file's path, the reason a button
  is off) stay as they are.

### D3 — The texts

- **One or two short sentences** that say what the command does or makes,
  in the third person: "Creates a circle from its center and its radius or
  diameter." Not how to use it, and no repeating of the name.
- **Written for this application.** The style is AutoCAD's, the words are
  not: its texts are Autodesk's.
- **One text per command,** kept with the command's label in
  `ui/actions.py` and shown through `tr()`, so every place shows the same
  (built in a module of its own, `ui/command_help.py`).
  The Spanish texts approved on the canvas go to the catalog; the English
  ones are the source.
- **A right click's settings,** which the status bar's tooltips mention
  today, stay as a last sentence of their texts.
- **An icon is not finished without its name and its text.** A test fails
  when an icon shown anywhere of D2 has no text, or a text has no
  translation. A new icon is proposed on the canvas with both.
- **Accessibility:** the name stays the button's accessible name, whether
  it is drawn or not; the text is its accessible description.

### D4 — Small icons must be told apart

Without its name, a small icon stands alone. On the mockup two pairs are
too alike at 16 px: **Break and Join**, and **Move and Copy**. They are
drawn again and reviewed on the canvas before their names go, together
with Associative's icon.

*Built, delivery 2 (maintainer, 2026-12-23, the recommended proposal of
each on the canvas board "Iconos que se distinguen sin su nombre"):* Break
is a line with two cuts across it, Join two ends that meet at a point, Move
the four arrows round the base point, Copy the original behind its copy,
Associative two links of a chain, the object's in the theme's color and the
dimension's in orange. Associative is a small button that stays pressed
while new dimensions are associative, in Annotate and in Home's panel, where
its title stays beside it.

*Built, delivery 3 (maintainer, 2026-12-23, on the canvas board "Empalme y
Chaflán"):* a third pair, Fillet and Chamfer, which share one button. Fillet
is an open arc and its center, for the radius it asks for; Chamfer the
corner cut between two points, for its two distances.

## Deliveries

1. **The popup** (D2, D3): the texts of every icon, in English and Spanish,
   and the popup in the ribbon, the toolbars, the navigation bar and the
   status bar. The names stay for now, so nothing is lost meanwhile. *Built
   (2026-12-22):* `ui/help_popup.py`; the texts are in `ui/command_help.py`,
   apart from the labels.
2. **The icons** of D4, reviewed on the canvas first.
3. **The names** (D1): small buttons, lists and panels. *Built (2026-12-23).*

## Consequences

- In the application, the Home tab in Spanish goes from 1682 to 1149 px and
  fits a 1366 px screen; Annotate from 642 to 517, 3D from 671 to 504 and
  Insert from 181 to 97 (the mockup said 1135, 511 and 498 for the first
  three). Start-up does not change: 0.99 to 1.01 times, 25 starts of each
  on the development machine.
- The ribbon's width depends far less on the language.
- A small command's name takes a pause of the pointer to read. The popup,
  the menu bar and the command line make up for it.
- Each new command brings one more text to write and translate.
- The two-line rule for large names (ADR 0049 D1) stands.

## Open questions

- The lists of values without an icon of their own (layer, color, linetype,
  lineweight, dimension style, visual style): whether to draw one for each,
  as the Text group's lists have.
- Whether Interface Settings should offer to show every name again.
