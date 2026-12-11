# 0051. Named views: custom views saved in the drawing

Date: 2026-12-10 · Status: Proposed (its four choices made by the maintainer, 2026-12-10) · Builds on [0030](0030-wireframe-views.md) D2 (the kept view) and [0050](0050-model-space-overlays.md) (the view panel, the custom view tag; named views left there for later)

## Context

ADR 0050 shows the model from AutoCAD's ten preset views or from any
direction, called "Custom". The maintainer tried saving such a view under a
name in mockup C on the canvas: a "Custom views" section in the
`[view · projection]` panel, a list of the saved views, and a "Create
custom view" button on its right. The name the user gives is shown under the
cube. ADR 0050 left this for later. On 2026-12-10 the maintainer asked for
it.

AutoCAD keeps named views in the drawing's VIEW table. Each entry holds the
view direction, the target, the twist, the center (on the view's plane),
the height and the width. AutoCAD manages them in two places:

- the View Manager (VIEW);
- `-VIEW`'s ? (list), Delete, Restore and Save options.

Saving one redefines a view of the same name, after asking. Saving and
deleting are edits that undo reverts. The codec already reads and writes
the table, so a drawing's own named views were kept, though never shown.

## Decision

The maintainer's choices (2026-12-10):

### D1 — In the drawing

Named views are kept in the drawing's VIEW table, as AutoCAD keeps them.

- They travel with the DWG or DXF file, and AutoCAD and ProgeCAD read them.
- The named views of model space in a drawing made elsewhere are listed
  here.
- The VIEW table's paper space views are kept as they are, neither listed
  nor replaced.
- A view is written as the kept view is (ADR 0030 D2): the target at the
  origin, the center on the view's plane, no twist, parallel.
- A view another program saved turned (a twist) is listed, but cannot be
  shown yet: these views do not draw a turn.
- Names follow a layer's rules and ignore case.

### D2 — An edit

Saving, renaming and deleting a named view are edits, as in AutoCAD.

- Each is one undo step (`VIEW`) and leaves the drawing modified.
- Showing one is not an edit: it changes the kept view, as any change of
  view does.

### D3 — Direction and framing

A named view keeps where it is seen from and what it shows: the middle on
the view's plane, the height and the width.

- Showing it again turns the view and frames all of it, high and wide, in
  the window, as AutoCAD restores a view.
- While the view shown is that one, its name replaces "Custom" in the
  bracket, and the tag under the cube shows it, with the custom mark. This
  holds even when the named view is one of the presets' directions.
- Zooming, panning or turning away drops the name.

### D4 — Where

- **The view panel**, under Projection, as in mockup C:
  - "Custom views": a list with "Not saved" first, then the drawing's named
    views. Choosing one shows it.
  - "Create custom view" on the list's right opens a row with the name
    (View1, View2… at first), Save and Cancel. Save reads Replace when the
    name is taken. The button is disabled, "Already saved", while the view
    shown is a named one.
  - A right click on a view in the list, or on the list, offers Rename and
    Delete. A rename never takes another view's name.
  - Unlike the mockup, any view can be saved, a preset's direction
    included: a named view also keeps the zoom, so a plan zoomed to one
    room is worth a name.
- **`-VIEW`** gains AutoCAD's options:
  - ? lists the views;
  - Delete deletes the views named, separated by commas;
  - Restore shows a view;
  - Save saves the view shown, asking before it replaces one.

  The preset views stay as they were.

Left for later:

- AutoCAD's View Manager dialog (VIEW);
- views with a user coordinate system, a section, a background or a
  perspective camera;
- paper space's views (with layouts);
- an animated change to a named view.

## Consequences

- Named views go through the core (`Document::save_named_view`,
  `rename_named_view`, `delete_named_view`, `named_views`) and its undo.
- The Python API: `CadDocument.named_views`, `save_named_view`,
  `rename_named_view` and `delete_named_view`; `CadView.frame`,
  `see_named` and `named_view`.
- `View::frame` gives a kept view's framing without ADR 0030's guard
  against the codec's default viewport, since a named view at the origin is
  someone's choice.
- Viewport configurations (VPORTS) remain ADR 0050's later work. Each
  viewport will show named views the same way.
