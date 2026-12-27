# 0063. The start page

Date: 2026-12-20 · Status: Accepted (the design approved by the maintainer, 2026-12-20: the board "Página de inicio", revision 2, proposal C; to build in the deliveries below) · Builds on [0013](0013-application-shell.md) (the window), [0015](0015-workspaces.md) (Ribbon and Classic layouts), [0049](0049-ribbon-and-quick-access.md) (the quick access toolbar and the menu bar), [0058](0058-palette-layout-and-custom-palettes.md) (the palettes), the document tabs, File › Open Recent (`recent_files.py`), [0008](0008-opencadcodec.md) (the codec reads and writes a DWG's preview), [0006](0006-i18n.md) (`tr()`, `{app}`)

## Context

The application starts with no drawing: an empty window until the user
opens one or starts a new one. The drawings used last are only in File ›
Open Recent, as names, without a picture.

Other CAD programs open on a start page:
- open and new on one side;
- the recent drawings, each with its preview, in the middle;
- help on the other side.

That page is also where most of them place their own advertising.

A DWG saves a small preview image of the drawing. The codec already reads
and writes it (`CadDocument::preview`, BMP or PNG). A DXF has none.

The maintainer tried a first mockup (2026-12-20), then a second revision of
the board "Página de inicio" with the window around the page: the theme's
own colors, English and Spanish, 1366 × 768 and 1920 × 1080, the keyboard,
and three ways for the rest of the window to behave while the page is in
front:
- **A**, everything stays (the first version of D1);
- **B**, the palettes hide, the ribbon and the command window stay;
- **C**, the page fills the window.

The maintainer chose **C** and approved the design (2026-12-20). Without a
drawing the palettes, the ribbon and the command window have nothing to act
on, and at 1366 × 768 they left the page about 490 px of height; with C it
has about 690.

## Decision

### D1 — A tab of its own, filling the window

The start page opens at start-up, as the first tab of the document tab
bar, named **Start**:
- the drawings open in their own tabs beside it, and it stays;
- closing it is allowed. Three ways open it again: File › Start Page, the
  command `STARTPAGE`, and a **house** left of the document tabs, where
  Start was, shown only while Start is closed (maintainer, 2026-12-21).
  With no drawing open either, the strip of tabs stays with the house
  alone. It is not on the ribbon, whose commands act on the drawing.

**While Start is in front, the page fills the window.** Only the title bar
with the quick access toolbar, the menu bar (when shown, ADR 0049 D5) and
the document tab bar stay. Hidden meanwhile:
- the ribbon, or the toolbars of the Classic layout;
- the palettes, docked or floating, auto-hidden ones included;
- the command window and the status bar.

Going to a drawing's tab brings them back **as they were**: the same
places, sizes, auto-hide state and ribbon tab. The drawing is painted
once: on X11 the GPU's window waits for its expose event instead of
painting before it and again for it (2026-12-24). What that saves, and what
the pictures asked for later save at start-up, is measured on the reference
machine later, when the maintainer arranges it; no pull request waits for it.
Hiding them is not a layout
change: the saved layout of the workspace (ADR 0015) is never written from
the start page's state. Commands that need a drawing are not available on
Start (the menus show them disabled), as when no drawing is open; the
shortcuts that need none still work (Ctrl+O, Ctrl+N).

A check box at the foot of its left column, **Do not show the start page
at start-up**, is kept in the settings (`STARTUP` 0 shows it, 1 starts on
a new drawing instead, AutoCAD's values). The page can still be opened.

### D2 — The left column: start

From the top:
1. The application's name and icon. The name comes from
   `arqstudiocad.product` (`{app}` in `tr()`), never written in the page.
2. **Open Files…**: the Open dialog, several files at once.
3. **New Drawing**: `NEW`, an empty drawing, as today. Its ▾ with the
   templates (millimetres, metres, inches, none) and **Browse Templates…**
   comes once those templates exist, a delivery of its own (maintainer,
   2026-12-21): today only a blocks library ships as a template.
4. **Help and Support**: the manual or the help site, once they exist
   (D4); until then shown disabled, with a tooltip saying so.
5. **What's New**: the release notes of the version installed, shipped
   with it.

**No advertising**, and no content fetched from the network.

### D3 — The middle: recent files

The recent drawings of File › Open Recent, the same list, kept as today.
- **Two views:** thumbnails (a grid) or a list (preview, name, modified,
  type, size). The view chosen is kept in the settings.
- **The preview** is the image the file saves (D5). A file without one
  (most DXF) shows a file icon.
- **Each entry** shows its name, its date and time and its size in the
  locale's short formats, and its type. A click, or Enter, opens it in a
  tab of its own; if it is open, its tab comes forward. A file no longer
  found is struck through; opening it asks: Remove from List, Browse… or
  Keep It (ADR 0065 D3).
- **The pin** keeps a drawing at the top of the list, whatever its age;
  the others follow, newest first. Pinned drawings do not count towards
  the list's limit (10).
- **A search field** filters by name.
- **With no recent drawings:** a short message pointing to Open and New.

### D4 — The right column: manuals and references

Empty until the manual exists. It shows "No manuals yet" and four places
for links, disabled until their content exists:
- the user manual (PDF);
- the getting-started videos;
- the command reference;
- frequently asked questions.

Each comes in when its content exists. The PDF manual is installed with
the application, so it opens without a connection; the videos open in the
browser.

### D5 — Previews

- **Reading.** The page reads each file's preview from the file, in the
  background, so the page shows at once and the pictures follow. They are
  cached by path, size and modification time. They are asked for once the
  page has been painted (2026-12-24): read while it was being made, they
  took Python's time from it and the window answered later.
- **How it is read.** The image is not compressed, at the place the DWG's
  header names, in every version since R13: `dwg_preview.py` reads that
  block alone, without opening the drawing. A reader in the core's API
  would replace it.
- **Writing.** On save, the application writes a preview of the drawing,
  so this page and other programs show it. The image is the model space's
  extents as the current visual style draws it, a few hundred pixels
  wide, PNG.
- **Without the codec** (a DXF, or a file that cannot be read), the file
  icon.

### D6 — The look

The house's own, from the theme's palette (`ui/theme.py`, dark and light):
Window for the columns, Base for the recent files list, Button and Mid for
the buttons and frames, Highlight for the chosen entry. An orange mark on
the current tab and the icon are the only other color.

The page follows the common layout of CAD start pages (open and new,
recent files, help), a convention, not anyone's design: no artwork, text
or arrangement is copied from another program, and its icons are drawn
anew.

### D7 — Small screens and the keyboard

- **Below 1600 px of window width** the right column folds into the foot
  of the left one, under a "Manuals and References" heading, and the side
  columns narrow from 300 and 340 px to 250 px.
- **The grid** takes as many columns as fit thumbnails at least 200 px
  wide. The columns and the list scroll vertically when they do not fit;
  nothing is cut.
- **Focus order** (Tab): the document tab bar, Open Files, New Drawing,
  its ▾ (when it comes), What's New, the check box, the search field, the two view
  buttons, the recent files list. Disabled buttons are skipped. Leaving
  Start gives the focus to the drawing, so that what is typed next reaches
  the command line.
- **The recent files list** is one tab stop: the arrow keys move (up and
  down by a row in the grid), Home and End go to the ends, Enter opens,
  the Menu key or Shift+F10 opens its menu (Open, Pin to the list / Unpin
  from the list), Esc closes menus. The pin buttons are for the mouse and
  take no focus.

## Deliveries

1. The tab filling the window, the left column, the recent files list view
   and the check box (D1, D2, D3 without previews, D4 empty, D6, D7). The
   pins are kept with the one list of recent drawings, so File › Open
   Recent shows the pinned first too (ADR 0065 D2). The view buttons come
   with the thumbnails.
2. Previews: reading in the background and the thumbnails view (D3, D5);
   and the page brought to its approved board. *Built (2026-12-21):*
   - `ui/start_page_files.py` paints the entries, cards or rows, in one
     list; no widget is made for a drawing. `ui/previews.py` reads and
     keeps the pictures, on a thread of its own, for whatever shows them
     (ADR 0065's delivery 2 can use it).
   - The board's columns, buttons with their shortcuts, manuals' cards and
     empty list; the document tabs, compact, with the orange mark (D6), for
     the drawings' tabs too.
   - The menus and the quick access toolbar show the commands that need a
     drawing disabled while Start is in front (D1).
   - Apart from the board: the application's own icon, What's New disabled
     until the release notes exist (D2), New Drawing without its ▾ (D2),
     and "Thumbnail" for the list's first heading.
3. Writing the preview on save (D5). *Built (2026-12-22):*
   - **The form** (maintainer, 2026-12-22): AutoCAD's for the version
     saved (ADR 0045): a 24-bit DIB of AutoCAD's own size, 180 × 120, up
     to 2010; a PNG of 360 × 240 from 2013 on (and for an R12 or
     unknown drawing, saved as 2018). D5 said PNG for every version.
   - **The look** (maintainer, 2026-12-22): the drawing's current
     viewport's background, view and visual style, as it draws them
     (`arq_render::thumbnail`, the CPU raster of the viewport's scene). A
     custom view draws the plan. Without a window (scripts, tests),
     AutoCAD's dark background, the plan, in wireframe
     (`session.DEFAULT_PREVIEW_LOOK`).
   - **Where:** the window gives the look (`Session.preview_look`), read
     on the GUI thread before the save goes to its worker; `arq-python`
     draws the image from the snapshot being saved, outside the
     document's lock, and `Document::save_with_thumbnail` writes it in
     place of the one the drawing held. A DXF keeps none; an empty model
     space keeps none. `CadDocument.save(path)` without `preview` keeps the
     preview the file was read with, as before.
   - **A new dependency:** the PNG encoder, the `png` crate (and its
     `fdeflate`) through tiny-skia's own `png-format` feature (tiny-skia is
     already the CPU raster). By the rule for new technologies (master plan §16): it gives
     the form AutoCAD writes from 2013; it stays in `arq-render`, the
     document crates untouched; MIT or Apache-2.0; the image-rs project's
     encoder, maintained and tested; replaceable by any PNG encoder behind
     `arq_render::png`.
   - **The cost:** drawing the preview adds 6 to 18 % to a save on the
     development machine (22.5 → 26.3 ms for a small 2013 drawing,
     228.6 → 270.0 ms for 100,000 lines). On the reference machine it
     adds 13 % with 100,000 lines, and as much as the drawing costs to draw
     where it is dear: 61 % with 20,000 table cells, 0.27 s in all
     ([report](../../testing/reference-machine/2026-12-27/open-save.txt)).
     It runs in the background.
4. The manual, videos and references as each one exists (D4).

## Open questions

- **New Drawing's click:** settled (maintainer, 2026-12-21): `NEW` (alias
  `QNEW`), an empty drawing, as it does today; the templates' ▾ later.
- **Sizes:** settled (maintainer, 2026-12-21): "412 KB", traditional units
  as Windows and AutoCAD show them, in the locale's decimals.
- **What's New:** the release notes are not written yet; until they are,
  the button is disabled as Help is.
- **Removing an entry** from the recent files (Delete, or the menu):
  settled by [ADR 0065](0065-recent-files-in-the-quick-access-toolbar.md)
  D3 for the one list, the page included (2026-12-21).

## Consequences

- The application no longer starts on an empty window; reopening last
  week's drawing is one click, and the preview tells similar names apart.
- Going between Start and a drawing hides and shows the ribbon, the
  palettes and the command window. The switch is measured on the
  reference machine before delivery 1 is merged.
- One list of recent drawings serves the page and File › Open Recent; the
  pin is new and is kept with it.
- Writing the preview adds a little time to each save. It is measured as
  the contract asks (a change to the codec's path), on the reference
  machine too.
- The start page is the place for the manual and the videos when they
  exist, without advertising or a connection.
