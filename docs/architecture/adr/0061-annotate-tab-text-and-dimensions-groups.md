# 0061. The Text and Dimensions groups: buttons that remember, a group's panel, and a gear for its settings

Date: 2026-12-15, amended 2026-12-20 (D4's place, D7), 2026-12-21 (Text Styles; D7's Text, in Annotate and in Home) and 2026-12-23 (D3's three buttons, in Annotate and in Home) · Status: Proposed (the maintainer's choices, 2026-12-15, 2026-12-20, 2026-12-21 and 2026-12-23; the mockups on the canvas: the boards "Cinta › Cotas en Anotar y en Inicio" and "Cinta › Texto", to try, and the board "Iconos de los tipos de cota") · Builds on [0049](0049-ribbon-and-quick-access.md) D8 (drop-downs), amends [0059](0059-dimensions.md) D3's "Annotate tab" paragraph, and [0055](0055-interface-settings.md) (Interface Settings)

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
takes a trip to another tab or a command. And some groups have more tools
than fit in the ribbon's three rows: editing, finding and checking text;
spacing, breaking and reassociating dimensions.

The maintainer reviewed the mockups and decided (2026-12-15). On
2026-12-20 the maintainer tried a panel under the group and the gear on
the right of the group's name strip, and approved both.

## Decision

### D1 — A split button that remembers

A new kind of drop-down button. It shows the item last used from its
list, with that item's icon and name:
- a click on the icon runs that item;
- a click on the name, with its ▾, opens the list;
- picking an item runs it, and the button shows it from then on.

Two buttons with the same list share what they remember.

*Amended 2026-12-22 ([ADR 0067](0067-ribbon-names-and-help-popups.md)
D1): a small button, its list and a group's panel show icons without their
names; a large button and its list keep them.*

What the buttons remember is kept between sessions, with the workspace's
ribbon settings, as the tab order is (ADR 0049 D8). A drawing does not
carry it (maintainer, 2026-12-15).

Circle, Arc and the other split buttons stay as they are.

### D2 — The Text group, in Home and in Annotate

Both tabs' Text group is one large split button that remembers (D1). Its
list holds **Multiline Text** (`MTEXT`) and **Single Line Text** (`TEXT`).
It starts on Multiline Text. Both buttons share what they remember.

Annotate's group also shows, at the right of the button, what the next
text takes; Home's has it in its panel (D7).

### D3 — The Dimensions group

*Amended 2026-12-23 (maintainer, on the canvas board "Cinta › Cotas en
Anotar y en Inicio", to try). It was a large button for the type last used,
without a list, beside three rows of split buttons that also remembered.
Once the small buttons lost their names (ADR 0067 D1), its first row hid
five types behind one icon, and the large button showed again what a row
showed.*

Three split buttons that remember (D1), each with its own kinds:

1. **Lengths,** large: Linear, Aligned. It starts on Linear. It is as wide
   as the longest of its names needs, so the group keeps its width whatever
   it shows.
2. **Angles and radii,** small, at its right: Angular, Radius, Diameter. It
   starts on Radius.
3. **Chained,** small, under the second: Baseline, Continue. It starts on
   Baseline.

They are the same three in Annotate and in Home, and share what they
remember.

**Style:** the current dimension style's list, and an Associative toggle:
DIMASSOC 2 when it is on, 1 when it is off. In Annotate they are at the
right of the buttons; in Home, in the panel under the group's name (D7).

**A type not made yet** is not shown (0059 D1). Each 0059 delivery adds its
command to its list: Dimension (`DIM`) and Ordinate to the first, Jogged and
Arc Length to the second.

### D4 — A gear for the group's settings

A small gear sits at the right end of a group's name strip, apart from
the name and its ▾ (D7). It is 10 px, so the name strip keeps its height
(maintainer, 2026-12-20; it was beside the name before). A click opens
that group's settings dialog.
- **First:** the Text group's gear opens **Text Styles**, the same
  dialog as the `STYLE` command (Spanish `ESTILO`), in Home and in
  Annotate. It was to be a smaller "Text Settings" as an experiment; on
  2026-12-21 the maintainer chose the full manager, as AutoCAD's Text
  Style dialog:
  - **The drawing's styles** in a list, with New (a copy of the style
    selected), Rename, Delete and Set Current. "Standard" cannot be
    renamed or deleted; neither can a style from an external reference.
    The current style and a style in use (by a text, a multiline text, an
    attribute or a dimension style) cannot be deleted. A rename reaches
    every text that names the style.
  - **The selected style's settings:** its font, height (0 asks for one
    each time), width factor (0.01 to 100), oblique angle (within ±85°)
    and Annotative, with a preview, then Apply and Close.
  - **What a change reaches is AutoCAD's.** A new font reaches every text
    of the style, since a text names its style. The height, width factor
    and oblique angle are copied into a single-line text when it is made,
    so a change to them reaches the texts made after it; a multiline text
    takes them from its style. A style of fixed height gives `TEXT` its
    height, and `TEXT` does not ask it.
  - **The fonts** are the system's TrueType fonts and the SHX fonts the
    drawing names. The style keeps the font, and the preview shows it,
    with the width factor and the oblique angle as they are typed and a
    fixed height written beside it (maintainer, 2026-12-23).
    Texts are drawn in the built-in stroke font until the drawing's own
    fonts arrive (milestone 04.7).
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
The gear (D4) is drawn with its delivery: eight grey teeth and an orange
hub, `icons_manage/*/group-settings-16.svg`, shown at 10 px (approved by
the maintainer, 2026-12-21).

### D7 — A group's panel, under its name

A group with more tools than fit in its three rows shows ▾ after its name
(maintainer, 2026-12-20). The whole name and its ▾ are one button; a
click opens the group's **panel**, a strip under the group, as wide as it
needs. Another click on the name closes it, as do running a command from
it, opening another panel or list, and changing tabs.
- **What a panel holds.** The group's less used tools, in two columns,
  each its name and, smaller, its command; and the group's current
  settings that a list or a field sets in one step.
- **Text:** what the text used last leaves for the next one: the current
  text style, the text height (`TEXTSIZE`) and the multiline text's
  justification (maintainer, 2026-12-21, proposal B of the board "Cinta ›
  Texto"; A had AutoCAD's order, with a Find field that does not exist
  yet).
  - **In Annotate** they are in the ribbon, three rows at the right of
    the button, each with its icon. The group's name has no ▾ until a tool
    below exists.
  - **In Home** the group stays as wide as its button, since that tab no
    longer fits 1366 px; the three are in the panel, each with its name.
  - **They are the same controls,** so a change in one shows in the other,
    and what the commands use shows in both.
  - **Style:** the drawing's styles, each with Annotative or its fixed
    height at its right, and the one under the pointer previewed beside
    the list; last, Text Styles…, which opens the manager (D4). Choosing
    one is one undo step.
  - **Height:** typed, or one of the last six used in the session. A value
    that is not a number above 0 is refused on the command line. While the
    style fixes a height, the field shows it, disabled; drawing with it
    leaves the user's own height as it was.
  - **With texts selected** they are to show and change those texts, as
    0060 D1 has it for layers and properties. That waits for the core:
    `set_text` changes a text's height, not its style or justification.
    Until then they always show what the next text takes, as the Layers
    and Properties lists do today.
  - **The tools,** in both panels as each is made: Edit (`TEXTEDIT`), Find
    (`FIND`), Spelling (`SPELL`), Justify (`JUSTIFYTEXT`), Scale
    (`SCALETEXT`) and Change Case (`TCASE`).
- **Dimensions:** Space (`DIMSPACE`), Break (`DIMBREAK`), Reassociate
  (`DIMREASSOCIATE`), Disassociate (`DIMDISASSOCIATE`), Override
  (`DIMOVERRIDE`) and Update (`-DIMSTYLE` Apply).
- **Groups without one,** such as Layers, show their name without ▾.
- **A tool not made yet** is not shown, as in D3. A panel with nothing
  made is not shown, and its group's name has no ▾. Each tool joins its
  panel with its command.
- **Its look is the house's own:** the ribbon's panel colors, an orange
  top edge, no pin. The panel is a common ribbon idea; its drawing and
  its gear are not AutoCAD's (D4).
- **The classic layout** has no panels: the same commands are in its
  menus and toolbars.

## Deliveries

1. This ADR and the icons (D6).
2. The split button that remembers (D1) and the Text group in Home and
   Annotate (D2): done, `RibbonMemory` in `ui/ribbon.py`,
   kept under `workspace/<discipline>/ribbon_remembered`.
3. The gear and Text Styles (D4), in two pull requests:
   - **3a**, the core and its Python API: the styles listed, made,
     changed, renamed and deleted, the current style, each one undo step
     named `STYLE`, and a new single-line text taking its style's width
     factor, oblique angle and fixed height. A multiline text drawn with
     its style's width and slant needs the style where text is laid out:
     its own change.
   - **3b**, the dialog, the `STYLE` command and the gear in Home and
     Annotate.

   Done: the core in `text_styles.rs`; the dialog in
   `ui/text_styles_dialog.py`, opened by `STYLE` (`ST`, `DDSTYLE`;
   Spanish `ESTILO`), by Format › Text Styles… and by the gear, a
   `RibbonGroup`'s `settings` command; Rename is on the list's right-click
   menu and F2, as AutoCAD's. Upside down, Backwards and Vertical are shown,
   not changed yet. A TrueType font chosen with no file of its own is
   written as its family's name (`arial.ttf`); the drawing keeps the family,
   by which other programs find it.
4. The Dimensions group's three buttons (D3), in Annotate and in Home, with
   the seven types made: done, `DIMENSION_DROPDOWNS` in `workspaces.py`. The
   other types join their lists as ADR 0059 makes them.
5. The group's panel (D7), in parts:
   - **5a**, the ▾ on the name strip and the panel, with Text's style,
     height and justification in Home, and the same three beside the
     button in Annotate: done, `NamePanel` in `ui/ribbon.py`, a
     `RibbonGroup`'s `name_panel`, and the controls in
     `ui/ribbon_controls.py`.
   - **5b**, the three following the selected texts, once the core changes
     a text's style and justification.
   - Each tool joins its panel with its command.

## Consequences

- One remembering button replaces a fixed one in Home › Text: the user
  repeats the last text type with one click.
- The Dimensions group grows little as each type arrives: three buttons
  instead of eleven. A type that is not the last used of its list takes two
  clicks.
- A group's settings are one click away from its commands. Every settings
  dialog the gear opens must also have its command, for the keyboard and
  for the classic layout, which has no gear.
- Less used tools stay one click from their group without widening the
  ribbon; a panel grows with the commands, not the ribbon.
- The icons are in the repository before their commands. Their mapping in
  `command_icons.py` is unused until each command exists. The style test
  checks them already.
