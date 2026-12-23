# 0068. The interface font: size by monitor, and by section

Date: 2026-12-22 · Status: Accepted (the design approved by the maintainer, 2026-12-22: the interactive board "Fuente de la interfaz" on the canvas) · Milestone 02.28 · Amends [0029](0029-context-menu-and-options.md) D3 and D4 (a Font section in Options; its changes are seen at once) · Builds on [0062](0062-dynamic-input.md) (the drafting tooltips' own size), [0006](0006-i18n.md) (`tr()`)

## Context

The interface uses the system's font at the system's size: 10 pt on the
development machine. On a Full HD screen or a smaller one that takes much of
the window: the ribbon, the palettes and the command line leave less room
for the drawing.

The maintainer asked for a font 15 % smaller on those monitors, today's on
larger ones, and for the user to choose the size and the family, for the
whole interface and for each part of it.

## Decision

### D1 — The size follows the monitor

- **Today's size** is the system's font as the application gets it. It
  stays on a monitor larger than Full HD.
- **15 % smaller** on a monitor of 1920 × 1080 or less: at most 1920 wide
  **and** at most 1080 high. So 1920 × 1200 is larger than Full HD.
- **Rounded to the half point:** 10 pt gives 8.5, and 9 pt gives 7.5.
- **The monitor's own pixels** count, before the system's scaling. The
  system's scaling still applies to the result, as it does today.
- **The monitor the window is on** decides. Moved to another one, or with
  the resolution changed, the window takes the size of the new one, once it
  is dropped there, not while it is dragged.
- This is **Automatic**, the default. An existing installation gets it too.

### D2 — Options › Font

A section of its own, after Display. User preferences does not change. It
holds two groups, each folded and unfolded by its title:

1. **Interface font.**
   - **Font:** Default (the system's), or any family installed.
   - **Size:** Automatic, by the monitor; or the one the user chooses.
   - **Size in points,** with − and +. Changing it leaves Automatic.
2. **Font by section.** A row for each section of D3: its family, its size
   and a button that returns it to the general one. The title says how many
   are customized.

- **Sizes** go from 6 to 20 pt in steps of half a point.
- **A size chosen by hand** holds on every monitor, a section's too.
- **A section left alone follows the general font,** its family and its
  size, whatever they become.
- **Seen at once:** the window changes as the controls do, unlike the other
  sections, whose changes wait for Apply. Cancel brings back what was
  applied. OK and Apply keep it.
- **Reset section** returns the whole Font section to its defaults, as in
  the others.

### D3 — The sections

| Section | What it covers |
|---|---|
| Ribbon and icon groups | the tabs, the names, the groups' names, the lists of values |
| Help popups | ADR 0067's popup |
| Command line | its history, its input and its suggestions |
| Menus | the menu bar, its menus and the context menus |
| Drawing tabs | the drawings' tabs and Start |
| Palettes | every palette and its title |
| Model space labels | the viewport's controls, the view cube, Dynamic Input |
| Status bar | its text and the workspace button |
| Dialogs | every dialog, Options too |
| Start page | the whole page |

- **The command line's family** is the system's monospaced one by default,
  and its list offers only monospaced families: its columns must line up.
  Its size follows the general one.
- **Relative sizes stay relative:** a title 1.5 times the text, a note one
  point smaller, are taken from their section's font. So are the labels
  drawn at a fixed number of pixels today, as the viewport's controls.
- **The drafting tooltips' own size** (ADR 0062) stays, added to the model
  space labels'.
- **The drawing is not touched.** Its texts, its dimensions and their
  styles have their own fonts, saved with it.

### D4 — What grows with the font

- **Rows and boxes are measured from the font,** never lower than today's:
  the ribbon's 22 px rows and its large buttons, the lists' rows, the tabs.
  With a larger font they grow; with a smaller one the icons still fit.
- **Icons keep their size,** 16 and 32 px. The system's scaling is what
  makes them larger.
- **Nothing is cut:** at 20 pt a dialog scrolls and the ribbon scrolls
  sideways, as today.
- **One place decides.** A module gives each section its font. No widget
  sets a size in points or pixels by itself.

### D5 — Where it is kept

- With the application's settings, under `options/`, never in a drawing.
- Only what the user changed is written, so a new default reaches whoever
  did not choose.
- **A family no longer installed** is shown as the default's, and kept: it
  comes back if it is installed again.
- The font is known before the first window is made, so the window does not
  change size as it opens.

## Deliveries

1. **The general font** (D1, the first group of D2, D4, D5): Automatic, the
   family and the size for the whole interface. *Built (2026-12-22):*
   `ui/interface_font.py`.
2. **By section** (D3 and the second group of D2). *Built (2026-12-22):*
   - **The application's font is the dialogs',** so Qt's own dialogs have it
     too. Every other section is set on the widget it is built in
     (`section`), and only while its font differs: with none customized,
     nothing is set.
   - **Under a style sheet** Qt gives a widget the application's font, not
     its parent's: `dress` gives it its section's, after a style sheet is
     set or a widget with one is made.
   - **What opens apart from the window** says whose it is: the ribbon's
     lists, a group's panel and Recent Files are the ribbon's; the
     viewport's panels, the menus'. A tooltip without a popup of its own
     has the popups' font.
   - **What is in no section** (the window's own few texts) has the general
     font. So has the command line's title, at the command line's size.
   - Kept as JSON in one setting, `options/font_sections`.

## Consequences

- On a Full HD monitor the interface changes for everyone with the first
  delivery. Who wants today's size chooses it once.
- At 8.5 pt small text gets close to the limit of comfort. The notes drawn
  smaller than their text need a check at that size, in both themes.
- Every fixed height of the interface has to be looked at. Tests measure
  the ribbon, the palettes and Options at 6, 8.5 and 20 pt.
- Start-up reads the monitor and sets the font. It is measured before and
  after, and on the reference machine.
- Changing the font lays the whole window out again. It is measured too,
  since D2 does it with each step.

## Open questions

- **A 4K monitor scaled at 200 %** has the room of a Full HD one, but its
  own pixels say it is larger, so its font is not reduced. To be looked at
  if a user of one asks for it.
- **Two windows on different monitors** (a floating palette on a second
  one): the main window decides for both, until it proves a nuisance.
