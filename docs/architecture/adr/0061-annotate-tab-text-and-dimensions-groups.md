# 0061. The Text and Dimensions groups: buttons that remember, and a gear for a group's settings

Date: 2026-12-15 · Status: Proposed (the maintainer's choices, 2026-12-15; the mockups on the canvas: the board "Cinta › Anotar › Cotas", to try, and the board "Iconos de los tipos de cota") · Builds on [0049](0049-ribbon-and-quick-access.md) D8 (drop-downs), amends [0059](0059-dimensions.md) D3's "Annotate tab" paragraph, and [0055](0055-interface-settings.md) (Interface Settings)

## Context

ADR 0059 makes the dimension commands one delivery at a time: linear and
aligned first, then radius and diameter, angular, baseline and continued,
arc length, ordinate, jogged radius and `DIM`. It gives the Annotate tab a
Dimensions group "with the dimension commands as they are made" and asks for
their icons to be designed and reviewed first. Today that group is a large
Linear button and a small Aligned one.

Ten commands in a group of plain buttons take too much room. Today's ribbon
has two kinds of drop-down button (ADR 0049 D8):
- a split button, whose click runs one fixed command (Circle, Arc);
- a `menu:` button, which only opens its list (Home › Text).

Neither repeats what the user just did. The Text group is drawn twice: in
Home it is a `menu:text` button listing Multiline Text and Single Line
Text, in Annotate two plain buttons.

Each group also has settings: text styles, dimension styles. Reaching them
takes a trip to another tab or a command.

The maintainer reviewed the mockups and decided (2026-12-15).

## Decision

### D1 — A split button that remembers

A new kind of drop-down button. It shows the item last used from its
list, with that item's icon and name:
- a click on the icon runs that item;
- a click on the name, with its ▾, opens the list;
- picking an item runs it, and the button shows it from then on.

Two buttons with the same list share what they remember.

What the buttons remember is kept between sessions, with the workspace's
ribbon settings, as the tab order is (ADR 0049 D8). A drawing does not
carry it (maintainer, 2026-12-15).

Circle, Arc and the other split buttons stay as they are.

### D2 — The Text group, in Home and in Annotate

Both tabs' Text group is one large split button that remembers (D1). Its
list holds **Multiline Text** (`MTEXT`) and **Single Line Text** (`TEXT`).
It starts on Multiline Text. Both buttons share what they remember.

### D3 — The Dimensions group

Three subgroups, left to right:

1. **The active type.** A large button that runs the dimension type last
   used from any row. It has no list of its own. It starts on `DIM`, the
   command that picks the type from what is selected, once `DIM` is made.
2. **Three rows**, each a small split button that remembers (D1):
   - Linear ▾: Linear, Aligned, Angular, Radius, Diameter, Jogged;
   - Arc Length ▾: Arc Length, Ordinate;
   - Baseline ▾: Baseline, Continue.
3. **Style.** The current dimension style's list, and an Associative
   toggle: DIMASSOC 2 when it is on, 1 when it is off.

**A type not made yet** is not shown (0059 D1). A row with none made is
not shown either. While `DIM` is not made, the large button starts on
Linear. Each 0059 delivery adds its command to its row.

### D4 — A gear for the group's settings

A small gear sits beside a group's name. It is 10 px, so the name strip
keeps its height. A click opens that group's settings dialog.
- **First, as an experiment:** the Text group's gear opens **Text
  Settings**. It holds the current text style, its font, height, width
  factor and oblique angle, and Annotative, with a preview. In Home and in
  Annotate it is the same dialog.
- **Later:** Dimensions (dimension styles), Leaders and every group with
  settings get theirs.
- **Groups without settings** have no gear.
- **A gear, not AutoCAD's arrow.** AutoCAD puts a small ↘ arrow in that
  place. The maintainer chose the gear so the interface does not copy
  AutoCAD's look (2026-12-15).

### D5 — Names

- Each item keeps its command's name in the interface catalog (`tr()`).
- The ribbon shows the shorter names (Linear, Radius, Single Line Text),
  as today.

### D6 — The icons

Proposal A of each type, from the canvas board "Iconos de los tipos de
cota". They are drawn before their commands, in `icons_annotate/` at 16
and 32 px in both themes, in the house style:
- what is measured in the theme's color;
- the dimension in orange, with filled arrowheads;
- orange dots at the points picked.

The nine are Dimension (`DIM`), Angular, Radius, Diameter, Jogged, Arc
Length, Ordinate, Baseline and Continue. Linear and Aligned keep theirs.
The gear (D4) is drawn with its delivery.

## Deliveries

1. This ADR and the icons (D6).
2. The split button that remembers (D1) and the Text group in Home and
   Annotate (D2): done, `RibbonMemory` in `ui/ribbon.py`,
   kept under `workspace/<discipline>/ribbon_remembered`.
3. The gear and Text Settings (D4).
4. The Dimensions group's layout (D3), with Linear and Aligned. The other
   types join their rows as ADR 0059 makes them.

## Consequences

- One remembering button replaces a fixed one in Home › Text: the user
  repeats the last text type with one click.
- The Dimensions group stays the same width as each type arrives: three
  rows instead of ten buttons.
- A group's settings are one click away from its commands. Every settings
  dialog the gear opens must also have its command, for the keyboard and
  for the classic layout, which has no gear.
- The icons are in the repository before their commands. Their mapping in
  `command_icons.py` is unused until each command exists. The style test
  checks them already.
