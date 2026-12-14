# 0050. Model space overlays: viewport controls, view cube, navigation bar and the custom mark

Date: 2026-12-09 · Status: Accepted (maintainer, 2026-12-10, after its five deliveries) · Builds on [0030](0030-wireframe-views.md) (the preset views) and [0034](0034-gpu-viewport-direct-path.md) D3–D4 (overlays drawn by both painters) · Amends [0030](0030-wireframe-views.md) D6 (orbit moves into this ADR's last delivery)

## Context

Today, model space shows the drawing, the world axes at the origin
([world-axes.md](../../design/world-axes.md)), and the overlays of ADR 0034
D3. To change the view, the user goes to the View tab, the View menu or
`-VIEW`. AutoCAD and Open CAD Studio both put controls over the drawing
itself:
- a view cube in the top right corner;
- AutoCAD's viewport controls in the top left corner, `[–][Top][2D Wireframe]`;
- a navigation bar.

On 2026-12-09 the maintainer asked for model space mockups on the design
canvas (artifact `68f2e27a`, artboards `Espacio-modelo-A`, `-B` and `-C`):
- **A** is in the manner of AutoCAD;
- **B** has a compact toolbar;
- **C** mixes the two, and the maintainer chose it.

The same day the maintainer refined C:
- the cube's face names follow the interface language;
- the face or corner of the current view turns orange;
- an outlined tag under the cube says when the view is none of the
  presets;
- the navigation bar is vertical.

The maintainer also asked for a mark meaning "made by the user", to use
here and elsewhere. They chose it by vote on the canvas (artboard
`Icono-personalizado`).

The interactive mockups are the reference for the look. This ADR binds
where the two differ.

## Decision

Each choice below is the maintainer's, made on 2026-12-09, unless marked
*(proposed)*.

### D1 — Where things are

In model space, over the drawing:

| Place | What |
|---|---|
| Top left | The **viewport controls**: `[–]`, `[view · projection]` and `[visual style]` (D2) |
| Top right | The **view cube**, with its compass and the coordinate system selector under it (D3) |
| Under the selector | The **custom view** tag, only when the view is none of the presets (D3) |
| Under that, vertical | The **navigation bar**: Home, Pan, Zoom Extents, Orbit (D4) |

- **Showing and hiding.** The cube, the navigation bar and the viewport
  controls can each be hidden. The setting belongs to the user and is
  kept with the user's settings, as AutoCAD keeps `NAVVCUBEDISPLAY`,
  `NAVBARDISPLAY` and `VPCONTROL`. All three are shown at first.
- **Block editor.** The block editor shows the controls as well. Its
  background is different, as today.
- **Colors.** Each element takes its colors from the interface theme:
  - the cube's faces, edges and words;
  - the bars and menus.

  Model space keeps its own background (`MODEL_SPACE_BACKGROUND`) in both
  themes.
- **Orange.** As in the icons, orange (`#FF8A1F`) marks what is the
  user's or current:
  - the current view's face or corner;
  - the custom view tag's border.

### D2 — The viewport controls

The controls are three bracketed words in AutoCAD's manner:
`[–][Top · Parallel][2D Wireframe]`. They are drawn as overlay labels
(D5). Each opens a menu.

- **`[–]`** opens a checklist: View Cube, Navigation Bar, Grid (once
  02.18 exists) and World Axes. After it comes Reset View, which goes to
  the home view (D4).
- **`[view · projection]`** opens a panel with:
  - the six orthographic views in a 3 × 2 grid;
  - the four isometric views in a 2 × 2 grid;
  - Parallel and Perspective as a two-part switch.

  The current view is highlighted. When the view is a custom one, the
  word reads "Custom", with the custom mark (D6) before it.
- **`[visual style]`** lists the visual styles, each with a small
  picture of a cube drawn in that style.
  The style chosen is each viewport's, saved with the drawing (ADR 0052,
  amendment of 2026-12-13).

These menus are Qt popups, which are windows of their own. They open
over the GPU surface, as the status bar's menus already do.

**What is not built yet** *(maintainer, 2026-12-09)*:
- Perspective and the visual styles not yet built (Hidden, Shaded,
  Shaded with Edges, X-Ray) are **shown disabled**:
  - they are greyed and do nothing when clicked;
  - they are marked "Coming later";
  - each is enabled when its function is programmed (ADR 0014).
- The enabled styles are 2D Wireframe and Wireframe, AutoCAD's names
  for what is drawn now. The style bracket reads one of them.

### D3 — The view cube

- **Shape.** The cube is drawn from the same view direction as the
  drawing, in parallel projection. It turns as the view turns:
  - its side is about 42 logical pixels, its compass to scale: 30%
    smaller than the first 60, and 6 pixels from the viewport's right
    edge (maintainer, 2026-12-11, mockup C revised);
  - a compass ring lies under it, with N, E, S and W;
  - under the compass is the coordinate system selector. It reads "WCS"
    and is the only entry until user coordinate systems exist
    (ADR 0024 D5).
- **Face names.** Each face carries its view's name in capitals, in the
  interface language: TOP or SUPERIOR, FRONT or FRONTAL, and so on.
  - The names go through `tr()`.
  - The name is painted onto the face, so it slants with the face.
  - Its size fits the face: a longer name, as IZQUIERDA, is drawn
    smaller.
- **What a click does:**
  - a face sets its orthographic view;
  - one of the four top corners sets its isometric view (SW, SE, NE or
    NW);
  - a compass letter turns the view to look from that side.

  A change of view is animated over about a third of a second. As
  ADR 0030 D5 says, it is not an edit.
- **The current view.** When the view is a preset, it is marked in
  orange:
  - for an orthographic view, its face is filled with orange at 65 %
    opacity (30 % more transparent than solid, maintainer 2026-12-09).
    Only the fill is transparent. The face's name stays flat, opaque
    white, with a thin black outline round each letter (about 0.6 px), so
    it reads on the lighter fill;
  - for an isometric view, its corner, at the cube's centre, is marked
    orange.
- **Custom view.** When the view is none of the presets, a tag shows
  under the coordinate system selector (moved there from between the cube
  and the selector on 2026-12-10, at the maintainer's review of mockup
  C). It is an outlined pill: a 1 px orange border, no fill, light words
  and the custom mark (D6). The view bracket `[view · projection]` shows
  the same mark before "Custom". It reads "Custom view" in the
  interface language. The tag keeps its space when hidden, so nothing
  moves when it comes and goes. This is the base on which named and
  saved views will build (ADR 0030 D6).
- **Edges and corners (delivery 5a).** Each face the cube shows is cut
  three by three, its outer bands 0.3 of the side: the middle is the
  face, the bands its edges, the squares its corners, as AutoCAD's cube.
  - A click on an edge looks between its two faces, on a bottom corner
    from below; the view is a preset when the direction is one, else a
    custom view.
  - The zone under the pointer lights in orange on every face that holds
    it, so an edge lights on both its faces.
- **Dragging the cube (delivery 5b).** A press on the cube that moves
  more than 4 pixels orbits as `3DORBIT` does (D4), the cursor the Orbit
  sign, without starting the command; let go where it was pressed (within
  those pixels), it is a click and sets the view of what was pressed. So a
  click on the cube takes effect when the button is let go, not when it
  is pressed.

### D4 — The navigation bar

The bar stands on the viewport's right, as mockup A's, centred under the
cube, below the coordinate system selector and the custom view tag's row
(maintainer, 2026-12-11).
A tiled viewport too short for it there (ADR 0052) shows it beside the
cube, on its left, from the cube's top, as mockup C's fallback (ADR 0052
delivery 3); model space shown whole keeps it under the cube.

The navigation bar is a vertical bar of 30 px buttons, with tooltips:

| Button | Does |
|---|---|
| Home | The home view: SW Isometric, zoomed to the extents. Setting a home of one's own comes later |
| Pan | Pans with the left button until Esc or Enter, as AutoCAD's `PAN` (new command; Spanish `ENCUADRE`). The middle button pans as today |
| Zoom | Zooms in real time with the left button until Esc or Enter, as AutoCAD's `RTZOOM` (new command): up zooms in, down out, about the middle of the view, half the view's height for twice or half the size; the cursor a magnifier with its plus and minus. Starts it, or ends it while it runs, lit in orange meanwhile, as Pan. (Until 2026-12-11 it was `ZOOM` Extents, which left PAN's hand up when pressed during PAN; the maintainer chose the real-time zoom. Zoom Extents stays as `ZOOM` E and a double click of the middle button) |
| Orbit | Orbits with the left button (`3DORBIT`, new command; Spanish `3DORBITA`, alias `3DO`, delivery 5b): starts it, or ends it while it runs, lit in orange meanwhile, as Pan |

**The orbit (delivery 5b)**, AutoCAD's constrained `3DORBIT`:
- A drag turns the view about the point at the screen's centre, the zoom
  kept, Z up. The model follows the hand: across, it turns about the
  world's Z, to the right counterclockwise seen from above; down, it is
  seen from higher. Half a degree a logical pixel, a whole turn for 720.
- It goes no higher or lower than 87° from the XY plane. Straight above,
  Z up no longer tells the screen's up (the core takes Y up there, ADR
  0030 D2) and the picture would spin; from the plan or the bottom view,
  the first drag leaves on the side that keeps the picture still.
- Each step only projects the scene kept in space (delivery 5a); none is
  kept until the button is let go, when the view is kept in the drawing,
  as a view set from the cube. An animated turn under way stops where it
  is. Not an edit.
- While it runs the cursor is the Orbit sign (`resources/icons/cursors/
  orbit.svg`), light with a dark rim so it shows on any background, never
  the four arrows, which read as Pan (maintainer, 2026-12-10). Esc or
  Enter ends it; the middle button still pans and the wheel zooms.
- The View menu lists it under Pan.

### D5 — Drawn as overlays, by both painters

The controls in the corners are part of the viewport's overlay
(ADR 0034 D4), not Qt widgets laid over it. This has two reasons:
- the GPU path presents straight into the viewport's window (ADR 0034 D1);
- one description keeps the CPU and the GPU pictures the same.

The overlay description gains two kinds of item. Both painters draw
them:
- **filled convex polygons**, for the cube's faces and the bars'
  backgrounds. The GPU path draws them as triangle fans;
- **labels placed by an affine map**, for a face's slanted name. Qt
  paints the text into its small image, as ADR 0034 D3 does today, and
  the GPU path draws that image on a quad at the map's four corners.

Other points:
- The icons of the navigation bar and of the custom mark are images,
  drawn the same way.
- **Hit testing** happens in Python, in logical pixels:
  - a click or hover on a control never reaches the drawing, so it is
    neither a selection nor a picked point;
  - the cursor is an arrow over the controls.
- **Cost.** The controls add a few dozen items to each frame. Each
  delivery measures frame time before and after on the development
  machine (AGENTS.md) and again on the reference machine. The GPU path
  is compared pixel by pixel with the CPU path, as for the world axes.

### D6 — The custom mark

A mark for "made by the user": a **filled silhouette** of a person's head
and shoulders, the maintainer's choice of four (artboard
`Icono-personalizado`, option C).

- **Drawings:** 16 and 32 px, in `icons_marks/` (new folder), in both
  themes, filled in the theme's stroke color:
  - `#D4D7DC` on dark themes;
  - `#3D434B` on light ones.
- **House style exception.** It is filled where command icons are
  stroked. That is a recorded exception to ADR 0049 D2's house style.
  It has no background.
- **Reserved.** Backgrounds behind the mark (a disc, a badge) are kept
  for later variants of it, for actions on what the user made.
- **Where it goes now:**
  - **POLAR's additional angles**, always the user's own: on the right of
    each in the status bar's POLAR menu, where it replaces today's "(C)",
    and in the Polar Tracking tab's list. It is white on a selected row.
    The standard increments never carry it.
  - **The custom view:** in the tag under the cube (D3) and in the view
    bracket (D2).
- **Where it goes later:** anything else the user makes beside a built-in
  set, such as named views, user linetypes and user hatch patterns, as
  each is built.

### D7 — Deliveries

Each delivery is its own pull request, with its own tests (contract §12):

1. **The custom mark:** its drawings, and its use in POLAR's menu and
   Polar Tracking tab.
2. **The overlay's new items:** polygons, mapped labels and images, in
   both painters. Each is tested with the CPU and GPU pictures compared.
3. **The view cube and the navigation bar** with the presets (D3, D4
   without Orbit):
   - the `PAN` command;
   - the settings to show and hide each;
   - the face names in English and Spanish.
4. **The viewport controls and their menus** (D2).
5. **Orbit and the custom view**, in two pull requests (maintainer,
   2026-12-09):
   - **5a, the custom view:**
     - the core gains a free view direction, beside the ten presets,
       kept in the drawing's active VPORT (ADR 0030 D2, step 5). Z stays
       up, as AutoCAD's `3DORBIT`; a turned view (`3DFORBIT`) comes with
       free geometry, the horizontal phase;
     - outside the plan the scene keeps each entity's 3D drawing, and a
       change of view only projects it again;
     - a change of view from the cube or Home is animated over a third
       of a second, along the great circle between the two directions.
       A step slower than a tenth of a second ends the turn at once;
       commands, the menus and the View tab change the view at once;
     - the cube's edges and bottom corners, the custom view tag and the
       bracket's mark.
   - **5b, orbit:** `3DORBIT` (Z up, about the screen's centre, D4), the
     Orbit button and dragging the cube (D3). While Orbit is on, the cursor
     is the Orbit sign, never the four arrows that read as Pan
     (maintainer, 2026-12-10, mockup C).

   Snaps, ORTHO and grips stay as ADR 0030 D4 leaves them outside the
   plan.

Later, outside this ADR:
- perspective;
- the visual styles other than wireframe (taken up by [ADR 0057](0057-visual-styles.md), 2026-12-14: Shaded, Shaded with Edges, Hidden and X-Ray, milestone 02.20);
- named views, as **custom views** (maintainer, 2026-12-10, tried in
  mockup C): a fourth category under Projection in the
  `[view · projection]` menu, with a list of the saved views and a
  "Create custom view" button on its right that saves the view orbit
  left, under a name. The tag under the selector then shows that name (taken up by [ADR 0051](0051-named-views.md), 2026-12-10);
- **viewport configurations** (AutoCAD's `VPORTS`, maintainer,
  2026-12-10, tried in mockup C and the ribbon mockups): a button after
  the visual style bracket, and a Model Viewports group in the View tab,
  offering AutoCAD's twelve layouts. Each viewport keeps its own view;
  the active one carries the cube, the bar and the brackets;
- free orbit and turned views (`3DFORBIT`), with free geometry;
- the coordinate system selector's other entries.

### D8 — Order of work

This milestone, **02.19 Model space overlays**, comes before 02.18 Grid
and snap (the maintainer, 2026-12-09). 02.18 adds its Grid entry to the
`[–]` menu (D2).

## Consequences

- AutoCAD users find the cube, the brackets and the bar where they
  expect them. Users of the ribbon keep the View tab's Views group,
  `-VIEW` and the menu.
- The overlay description grows by three kinds of item. ADR 0034 D4's
  rule, one description and two painters, keeps them the same on the CPU
  and the GPU.
- The custom mark becomes one shared sign for the user's own items. The
  "(C)" in POLAR's menu goes.
- The custom view needs the core to hold a free view direction
  (delivery 5a, done). The scene keeps a 3D drawing per entity outside
  the plan: changing view takes about half the time, at the cost of
  more memory while a view other than the plan is shown.
- Perspective and shading show in the menus, disabled, until they work
  (D2). Users see what is coming without options that do nothing.
