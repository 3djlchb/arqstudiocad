# 0015. Workspaces: a discipline's tools in a layout

Date: 2026-10-13 · Status: Accepted · Settles open question 3 of
[0014](0014-platform-direction.md) · Builds on [0013](0013-application-shell.md) D5.1

## Context

ADR 0013 gave the shell two layouts over one set of actions: **Classic**
(menus, toolbars) and **Ribbon** (tabs of tool groups). ADR 0014 made the
project a multidiscipline platform: CAD now, then BIM architecture,
structures, MEP, topography… each with its own tools, most of them plugins.
The question is how a discipline's tools reach the window without one
workspace per discipline and layout written by hand.

## Decision

### Two independent choices

A **workspace** is a **discipline** shown in a **layout**. The user picks
each one separately, from View › Workspace and from a button in the status
bar (AutoCAD's gear). Milestone 2.4 ships one discipline, **2D drafting**
(`cad`), in both layouts.

**Only 2D drafting has the Classic layout.** Every other discipline (BIM,
structures, MEP…) is shown in the Ribbon; whether any of them gets a Classic
layout is decided later (maintainer, 2026-10-13). A discipline offers Classic
when it declares toolbars; otherwise the Classic choice is disabled while it
is shown. Each discipline remembers the layout it was last shown in.

### A discipline is data, declared in Python

`arqstudiocad.workspaces` (no Qt) describes a discipline as plain frozen
dataclasses: its ribbon tabs of groups (required) and its toolbars (only for
a discipline with a Classic layout), each listing **command names**.
Titles are functions that call `tr()`, so they translate when the language
changes. A `WorkspaceRegistry` holds the disciplines; discipline plugins will register
theirs the same way. The window builds toolbars and ribbon from that data
using the one `QAction` per command (ADR 0013 D5.1); a name without an
action is an error caught by the tests.

User customization (AutoCAD's CUI) is later work: files that add to or
override this data, not a second mechanism.

### Layouts

- **Ribbon** is the default on first run, as in current CAD and BIM tools.
  Our own widget: tabs holding groups of buttons with a title underneath,
  text until there are icons, stacked in columns of up to three as
  AutoCAD stacks a panel's small buttons. Double-clicking a tab folds the ribbon to
  its tab bar, and again unfolds it, for small screens such as the
  reference machine's.
  *Changed (maintainer, 2026-10-25):* one button per row for now, as
  AutoCAD's large buttons, with 54 px icons where the theme has them (the
  draw commands, in the dark theme; the light theme scales its 48 px
  drawings until its own arrive). A tab wider than the window scrolls
  sideways, so the ribbon never sets the window's width.
  *Changed (maintainer, 2026-12-07):* the light theme has its own drawings
  at every size, and Rectangle, Ellipse and Spline have icons too
  ([resources/icons/README.md](../../../resources/icons/README.md)); each
  size is drawn from its own file in the ribbon, the menus and the classic
  toolbars, which share the same actions. A
  three-row layout with a quick access toolbar and a menu bar toggle is
  proposed in [ribbon-quick-access.md](../../design/ribbon-quick-access.md),
  undecided.
  *Changed again (maintainer, 2026-12-07), replacing the one row of 54 px
  icons:* Open CAD Studio's sizes, so icons take less of the screen. Groups
  are three rows high: large buttons (32 px icon over the name, the three
  rows) and small ones (16 px icon beside the name, 22 px rows) that fill
  columns top to bottom; each group says which commands are large. Command
  icons are drawn at 16 and 32 px only, and the classic toolbars show them
  at 16 px, as AutoCAD's. The quick access toolbar, the menu bar toggle and
  the ribbon combos stay undecided.
  *Changed (maintainer, 2026-12-07):* the ribbon's parameters, the icons'
  house style, the quick access toolbar and the ribbon combos are decided in
  [ADR 0049](0049-ribbon-and-quick-access.md).
- **Status bar:** ORTHO shows its icon alone, as AutoCAD's, where the theme
  has one (the dark theme, for now), and its name otherwise; the name stays
  its tooltip and accessible name *(maintainer, 2026-10-25)*.
  *Changed (maintainer, 2026-12-07):* ORTHO and OSNAP have icons in both
  themes, as the Layers panel's states, each in its theme's colors.
- **Classic** shows the discipline's toolbars.
- The **menu bar stays in both** for now (File, Edit, View, Tools, Help);
  a ribbon application menu may replace it later.
  *Changed (maintainer, 2026-12-07; ADR 0049 D5):* it stays in Classic, and
  in Ribbon unless the user hides it from the quick access toolbar.
- Panels and the command window behave as AutoCAD's palettes in both
  layouts: each moves, floats, and docks on any side of the window, side by
  side or as tabs, and a tab group drags as one; panels docked left or right
  take the full height, the command window between them. Classic toolbars
  dock on any side or float too. View › Workspace › Reset layout puts
  everything back where it started.
- Every panel's title has a **pin**, as AutoCAD's palettes. Pinned (the
  default) it stays open; unpinned it collapses to a tab with its name on
  the side it was docked, and resting the mouse on the tab slides it out
  over the drawing until the mouse leaves or the drawing is clicked.
- Before the pin, a **mode** button (maintainer, 2026-11-19), as AutoCAD's
  palettes: an anchor while the panel is docked, a window while it floats.
  Clicking it floats the panel, or docks it back where it was; dragging and
  double-clicking the title still float and dock it, on any side. A
  floating panel keeps its pin: unpinned, it rolls up to its title bar when
  the mouse leaves it and rolls down when the mouse comes back, as an
  AutoCAD palette set to auto-hide; docked again, it is open. Which floating
  panels roll up is remembered.
- An unpinned panel slides out at least as wide as what it holds needs
  (maintainer, 2026-11-20): Layers 300 pixels, Properties 260, Blocks 320,
  History 200, Budget 480. Its edge facing the drawing drags to resize it,
  between that and the drawing's width; the size is remembered for each
  panel, across restarts, and the panel docks at it when pinned again, in
  front of its tabs.
- The pin of a panel that shares tabs unpins the whole **tab group**
  (maintainer, 2026-11-22), as an AutoCAD palette group: one tab per panel
  on the side, the group's side by side and a gap between groups. The pin
  of any of them docks the group back as tabs, that one in front; closing
  or floating one panel leaves the rest as they are. Groups are remembered.
  Resting the mouse on a side tab slides its panel out after **250 ms**, so
  passing over the edge opens nothing; with a panel already out, the next
  tab opens at once, and a click always does.
- The drawings' **tabs run the full width** of the window, under the ribbon
  or the toolbars, and the panels start below them, as AutoCAD's file tabs.
- Panels and the command window are shared. Their arrangement (dock and
  toolbar state) is saved **per workspace** and restored when the user
  comes back to it. The current discipline and layout are remembered.

### Look

The maintainer chose the references (2026-10-13):

- **Panels after OpenCADStudio's**: a title with the pin and close, the
  mode button before them since 2026-11-19 (double-clicking it floats the
  panel), and Properties as a property grid —
  a caption naming what is shown, then foldable sections of name and value
  rows. Properties follows its reference palette: muted labels, bordered value
  fields and full-width foldable section bands, with the active theme's accent
  for the highlighted editor. Panel tables use shared compact headers, subtle
  row separators and alternating surfaces. Both styles follow the active theme.
  Milestone 2.4 shows the drawing, read-only; editors per value come with
  selection in 2.5.
- **Dark theme by default**, light on choice (Tools › Theme, remembered),
  both on Qt's Fusion style so they look alike on every platform. The
  drawing area stays dark in both.
- **Secondary windows** (Preferences, Options…), when they come: a list of
  sections down the left on a dark band, the chosen section's page on the
  right, the main action at the bottom; the selection and focus in **light
  blue**.
- The **BIM** workspace takes **ArchiCAD's** interface as its reference
  (roadmap, phase 4).

## Consequences

- Adding a discipline is declaring data and its commands; no window code.
- Classic and Ribbon cannot drift apart: both show the same actions.
- A ribbon is required of every discipline; toolbars are optional, so the
  Classic layout costs nothing to disciplines that do not want it.
- The data format is internal until customization exists, so it can change
  freely; the registry API is what plugins will rely on (ADR 0012 rules for
  public API apply when it is exported).
