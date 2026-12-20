# 0063. The start page

Date: 2026-12-20 · Status: Proposed (the maintainer's choices, 2026-12-20; the mockup on the canvas: the board "Página de inicio", to try) · Builds on [0013](0013-application-shell.md) (the window), the document tabs, File › Open Recent (`recent_files.py`), [0008](0008-opencadcodec.md) (the codec reads and writes a DWG's preview), [0006](0006-i18n.md) (`tr()`, `{app}`)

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

The maintainer tried a mockup and approved it (2026-12-20).

## Decision

### D1 — A tab of its own

The start page opens at start-up, as the first tab of the document tab
bar, named **Start**:
- the drawings open in their own tabs beside it, and it stays;
- closing it is allowed; File › Start Page (command `STARTPAGE`) opens
  it again;
- the ribbon and the panels stay as they are while it is in front;
  commands that need a drawing are not available there, as when no
  drawing is open.

A check box at the foot of its left column, **Do not show the start page
at start-up**, is kept in the settings (`STARTUP` 0 shows it, 1 starts on
a new drawing instead, AutoCAD's values). The page can still be opened.

### D2 — The left column: start

From the top:
1. The application's name and icon. The name comes from
   `arqstudiocad.product` (`{app}` in `tr()`), never written in the page.
2. **Open Files…**: the Open dialog, several files at once.
3. **New Drawing**, a split button: a click starts a drawing from the
   default template; its ▾ lists the templates (millimetres, metres,
   inches, none) and **Browse Templates…**.
4. **Help and Support**: the manual or the help site, once they exist
   (D4).
5. **What's New**: the release notes of the version installed, shipped
   with it.

**No advertising**, and no content fetched from the network.

### D3 — The middle: recent files

The recent drawings of File › Open Recent, the same list, kept as today.
- **Two views:** thumbnails (a grid) or a list (preview, name, modified,
  type, size). The view chosen is kept in the settings.
- **The preview** is the image the file saves (D5). A file without one
  (most DXF) shows a file icon.
- **Each entry** shows its name, its date and time, its type and its
  size. A click opens it in a tab of its own; if it is open, its tab comes
  forward. A file no longer found leaves the list with a message, as in
  File › Open Recent.
- **The pin** keeps a drawing at the top of the list, whatever its age;
  the others follow, newest first. Pinned drawings do not count towards
  the list's limit.
- **A search field** filters by name.
- **With no recent drawings:** a short message pointing to Open and New.

### D4 — The right column: manuals and references

Empty until the manual exists. It shows "No manuals yet" and four places
for links:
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
  cached by path, size and modification time.
- **Writing.** On save, the application writes a preview of the drawing,
  so this page and other programs show it. The image is the model space's
  extents as the current visual style draws it, a few hundred pixels
  wide, PNG.
- **Without the codec** (a DXF, or a file that cannot be read), the file
  icon.

### D6 — The look

The house's own: the application's themes (dark and light), its colors
and an orange mark on the current tab. Not a copy of any other program's
page.

## Deliveries

1. The tab, the left column, the recent files list view and the check
   box (D1, D2, D3 without previews, D4 empty).
2. Previews: reading in the background and the thumbnails view (D3, D5).
3. Writing the preview on save (D5).
4. The manual, videos and references as each one exists (D4).

## Consequences

- The application no longer starts on an empty window; reopening last
  week's drawing is one click, and the preview tells similar names apart.
- One list of recent drawings serves the page and File › Open Recent; the
  pin is new and is kept with it.
- Writing the preview adds a little time to each save. It is measured as
  the contract asks (a change to the codec's path), on the reference
  machine too.
- The start page is the place for the manual and the videos when they
  exist, without advertising or a connection.
