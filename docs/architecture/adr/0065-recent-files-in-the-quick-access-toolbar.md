# 0065. Recent Files in the quick access toolbar

Date: 2026-12-21 · Status: Accepted (the design approved by the maintainer, 2026-12-21: the board "Archivos recientes en la barra de acceso rápido" on the canvas, and the four choices below) · Milestone 02.25 · Amends [0049](0049-ribbon-and-quick-access.md) D3 (the quick access toolbar's buttons) · Builds on [0063](0063-start-page.md) D3 (the recent drawings, pinned), [0055](0055-interface-settings.md) D5 (the toolbars the user edits), File › Open Recent (`recent_files.py`, `ui/recent_menu.py`), [0008](0008-opencadcodec.md) (the preview a DWG keeps), [0006](0006-i18n.md) (`tr()`, `{app}`)

## Context

The recent drawings are reached today from File › Open Recent, a menu of
names, and, once ADR 0063 is built, from the start page. In the Ribbon
layout the menu bar may be hidden (ADR 0049 D5), and the start page is
behind the drawings once one is open. Reopening a drawing then takes the
Open dialog and its folders.

The quick access toolbar is always in sight in the Ribbon layout. The
maintainer asked for a Recent Files button on it, and tried its list on the
canvas (2026-12-21).

## Decision

### D1 — The button

- **Recent Files**, the icon File › Open Recent already has (a sheet and a
  clock, `icons_actions/*/recent-files-16.svg`), with a ▾. A click opens
  the list; the button has no part that opens a file by itself.
- **Where:** right after Open: New, Open, Recent Files, Save, Save As,
  Undo, Redo (maintainer, 2026-12-21).
- **By default:** on the toolbar from the start (maintainer). It is an
  item of the toolbar, not a command, named `menu:recent_files` as the
  ribbon names its drop-downs; Interface Settings' Toolbars page offers it
  with the commands, so it can be removed, moved or added again (ADR 0055
  D5). A quick access toolbar the user has already changed keeps its
  items; Reset gives the new default.
- **Classic layout:** File › Open Recent, as today; no button.

### D2 — The list

One list of recent drawings, the same as File › Open Recent's and the
start page's (ADR 0063 D3): a pin, an open, a removal in one shows in the
others.

- **Pinned first,** under the heading Pinned; then **Recent**, up to 10,
  fixed (maintainer, 2026-12-21; `LIMIT` in `recent_files.py`). Pinned
  drawings do not count towards the 10.
- **Each row, with a thumbnail** (maintainer): its shortcut 1 to 9, the
  preview the drawing keeps (ADR 0063 D5; a file icon without one), its
  name, its folder, when it was last used (today, yesterday, or the
  locale's short date), its pin and a ⋯ button.
- **On the pointer,** a larger preview beside the list, with the full
  path, when it was used, its size and its type.
- **Search** filters by name and folder. **Sort:** by last use (the
  default), by name or by type; the choice is kept in the settings.
- **At the foot:** Open… (`OPEN`'s dialog) and Clear List, which asks
  first and keeps the pinned drawings. With no recent drawings, a short
  line says that the drawings opened or saved will show there.

### D3 — Opening a drawing

- A click, Enter or its number opens it in a tab of its own, and it goes
  to the top of Recent. If it is open already, its tab comes forward.
- **A drawing no longer found** shows struck through, "not found" for its
  date. Opening it says so in the list and offers Remove from List, Browse…
  (the Open dialog in its folder) or Keep it. This settles ADR 0063's open
  question on removing an entry, for the page too.
- **⋯** (and the Menu key): Open, Pin or Unpin, Copy Path, Open Containing
  Folder, Remove from List (also Delete).

### D4 — Keyboard and look

- The list takes the focus when it opens: the arrow keys move, Enter or 1
  to 9 opens, Delete removes, Esc closes and gives the focus back to the
  button. The search field is one Tab away.
- The house look of a group's panel (ADR 0061 D7): the palette's colors,
  an orange top edge; the selected row in Highlight. Both themes.
- Every text through `tr()`; the product's name is never written (`{app}`).

## Deliveries

1. The button and the list with pins, search, sort, removal and the
   missing-file notice (D1 to D4), with the file icon in place of
   thumbnails. The pin is kept with the list in the settings; File › Open
   Recent shows the pinned drawings first.
2. The thumbnails and the larger preview, once ADR 0063's delivery 2 reads
   the previews in the background (its cache is shared).

*Built, delivery 1 (2026-12-21):*
- `ui/recent_files_panel.py` holds the list (`RecentFilesPanel`) and the
  drop-down that holds it (`RecentFilesPopup`). `ui/quick_access.py`'s
  `DropDownAction` shows it as a button that only opens the list, its ▾
  drawn after the icon, as the style draws none.
- `RECENT_FILES_BUTTON` (`menu:recent_files`) is in `QUICK_ACCESS` after
  Open. Interface Settings' Toolbars page offers it under a group of its
  own, Quick Access Toolbar, and refuses it on a Classic toolbar.
- Rows showed the file's **modified** date, as the start page does, until
  delivery 2 kept when each drawing was used.
- Open Containing Folder uses the system's file manager; Browse… opens the
  Open dialog in the drawing's folder, or the nearest one still there.

*Built, delivery 2 (2026-12-21):*
- The window's `Previews` (`ui/previews.py`) gives the pictures, one cache
  with the start page. They are asked for once the list has shown, never at
  start-up, and each shows as it is read. A name or folder too long for its
  row ends in ….
- The larger preview (`RecentPeek`) stands at the right of the list, or at
  its left where the screen ends. It shows the row under the pointer or the
  one chosen with the keyboard, the first as the list opens; not while
  searching, nor with a ⋯ menu or the not-found notice open. It takes the
  place of the row's tooltip.
- **Last use** is kept beside the list, in the setting `recent_files_used`.
  A drawing listed before that shows its file's date, and the preview says
  Modified, not Used, until it is opened or saved again. The start page
  keeps showing the modified date (ADR 0063).
- Choosing a drawing already open moves it to the top of Recent too (D3).
- **Closed, the list builds no rows** (2026-12-22): it fills as it opens,
  with whatever changed meanwhile. Filling it hidden cost the start about
  106 ms on the reference machine.

## Consequences

- Reopening a drawing is two clicks from anywhere in the Ribbon layout,
  with the menu bar hidden or the start page behind.
- The quick access toolbar gains one button by default; the users who
  changed it keep theirs.
- The list, its pins and its removals are one, kept in one place, for three
  places that show it; delivery 1 changes the settings' format of the
  recent files (paths, then pins), read from the old one.
- A drawing that left its folder no longer fails at the Open: the list
  says it and offers what to do.
