# 0030. Wireframe views: the model seen from AutoCAD's preset directions

Date: 2026-11-03 · Status: Accepted (2026-11-03)

## Context

The viewport shows the plan only: the camera is a center and a scale over
the XY plane (`arq-render`'s `Camera`), the scene holds each entity's plan
shapes, and picking, selection, object snaps and grips all work in plan
(ADR 0016). Solids are drawn in plan by their edges and isolines (ADR 0024
step 2), so a box looks like a rectangle and a cylinder like a circle.

ADR 0024's step 4 creates solids (primitives, extrusion, revolution). To
see what it creates, the maintainer chose to add views from other
directions first, in the present viewport and without the GPU (02.7, on
hold for the reference machine), as a step before creating
(maintainer, 2026-11-03). Shading, hidden lines and the user coordinate
systems of a later 02.8 step (ADR 0024 D5) are not part of it.

## Decision

Each choice marked *(maintainer)* was made by the maintainer on
2026-11-03.

### D1 — AutoCAD's preset views, in wireframe *(maintainer)*

- **The views:** Top (the plan), Bottom, Front, Back, Left and Right, and
  the four isometric views, SW, SE, NE and NW, each from AutoCAD's
  direction (SW Isometric looks from (-1, -1, 1)).
- **Projection:** parallel, Z up on screen in every view but Top and
  Bottom; no perspective.
- **What is drawn:** every model-space entity in 3D, as a wireframe:
  - solids by their edges and isolines (ADR 0024 step 2);
  - 2D entities in their plane, at their elevation (ADR 0011 D3.3), their
    thickness as AutoCAD draws it when it is not zero;
  - texts, blocks and everything else by the same shapes as in plan,
    placed in 3D.
- Nothing is hidden or shaded: that waits for the GPU viewport (02.7).

### D2 — The view belongs to the drawing

- Each drawing keeps its view, as its zoom.
- It is read from and written to the drawing's active viewport (the
  `*Active` VPORT's view direction and target), as AutoCAD keeps it, so a
  drawing saved in an isometric view opens in it, here and in AutoCAD.
- The plan stays the default, and plan work is unchanged.

### D3 — Rust projects, as it draws today

- The scene holds each entity's 3D wireframe (2D shapes placed at their
  elevation and normal, solids' edges and isolines). The camera gains a
  view direction, and projects in `f64` relative to the view, as now.
- **In plan the path stays as it is:** no projection, same speed.
- The spatial index (ADR 0021) stays in plan. In other views, queries use
  the projected boxes; an index per view comes only if the reference
  machine needs it.
- Zoom (wheel, window, extents) works in every view, on what the view
  shows.

### D4 — Working in a view other than the plan *(maintainer)*

- **Selection** (pick, window, crossing) works in every view, on the
  projected wireframe.
- **Points picked on screen** fall on the XY plane (Z = 0), as AutoCAD's
  with the World UCS: the line of sight through the cursor meets the
  plane. Where the plane is seen edge on (Front, Back, Left, Right), a
  picked point cannot be placed: the command asks for it to be typed and
  says so.
- **Typed points** work in every view, as in plan.
- **Object snaps, ORTHO and grips** stay plan-only in this step: in other
  views they are suspended, and the status bar says so. They follow the
  user coordinate systems, with 3D points.

### D5 — Commands and where they are

- **`-VIEW`** (Spanish `-VISTA`) takes AutoCAD's options for these views:
  Top, Bottom, Front, Back, Left, Right, SWiso, SEiso, NEiso and NWiso.
  **PLAN** (Spanish `PLANTA`) goes back to the plan. AutoCAD's VIEW, its
  View Manager with named views, comes later.
- **Ribbon:** the View tab gains a Views group, its views in a drop-down
  button.
- **Menu:** View > 3D Views lists them, as AutoCAD's.
- Changing the view is not an edit: no undo step, the drawing is not
  modified (only saved with its view, D2). *Amended 2026-12-13 (ADR 0052,
  amendment): it modifies the drawing, as AutoCAD, still with no undo
  step.*

### D6 — What waits

- Shading and hidden lines: the GPU viewport (02.7).
- Orbit, perspective and named views.
- User coordinate systems, and with them snaps, ORTHO, grips and picked
  points in any view (ADR 0024 D5).
- Viewports in paper space.

## Implementation notes

- **Step 1, the views (2026-11-03):** the views in three pull requests:
  the views themselves, then selection and picked points in them, then
  the view kept in the drawing (D2).
  - **The core:** the painter that draws the plan also places in space
    what it draws (`Document::space_drawing`): lines, circles, arcs,
    ellipses and solids by their own 3D points (a circle on a tilted
    plane where it lies), everything else by its plan shapes raised to
    the height of its plane. A text's box stays, not drawn, to pick it
    and count in the extent, as in plan. Since 2026-12-10 circles, arcs
    and ellipses, their own and those raised from plan shapes (a
    polyline's arcs, a hatch's edges), thickness tops included, are kept
    exactly (`SpacePath::Conic`: a center and two conjugate
    semi-diameters), no longer as 128-segment polylines; a view projects
    each to the one ellipse it looks like (`Ellipse::from_conjugate`),
    drawn and picked as plan ellipses are, or to segments when seen edge
    on. Measured with 100,000 lines, circles and arcs: a 3D view set in
    0.11 of the time, the memory after it 0.20, drawing it 0.88.
  - **The scene knows its view** (`arq-render`'s `View`): in plan it is
    built as before; from another direction, of the polylines in space
    projected onto the view's plane. Camera, zoom, pan, rendering and the
    selection's outlines work on it unchanged.
  - **Python:** `CadView.view` names the view; setting it shows the
    whole model from there.
  - **Commands and where:** `-VIEW` (alias `-V`, Spanish `-VISTA`) with
    the ten views, `PLAN` (`PLANTA`); a Views group in the View tab, with
    the views in its drop-down, and View > 3D Views.
  - **Outside the plan, for now:** picking, selecting, object snaps,
    ORTHO, grips and picked points wait; the status bar says so where
    the cursor's coordinates were, and -VIEW tells to type points.
  - **Thickness (D1):** lightweight polylines' is drawn since 2026-11-12
    ([ADR 0038](0038-filled-shapes.md) D4); lines', arcs', circles' and
    points' since 2026-12-04, the same way: drawn again that far along
    their normal, an edge up from a line's or an arc's ends, from a
    circle at as many points as ISOLINES (four at least), a point a line
    up. Texts' since 2026-12-06: the letters again that far along the
    normal, an edge up from each end of a stroke, each point once, the
    box (for picking) not raised; attributes keep no thickness.
    Compared with ProgeCAD on 2026-12-14: it raises an edge at every
    facet of an arc or a circle, whatever ISOLINES says, for the
    maintainer ([report](../../testing/thickness-edges-progecad.md)).
- **Step 2, working in a view (2026-11-03):**
  - **Selection:** picking, windows and crossings run on the view's
    projected scene (`Scene::pick`, `Scene::select_window`), by the
    document's own rules (`pick_among`, `select_among`): the same
    tolerances, ties and text boxes as in plan.
  - **Picked points:** the line of sight through the cursor meets the XY
    plane (`View::plane_point`); the status bar shows that point. From
    Front, Back, Left and Right a click is refused and the command line
    says to type the point; -VIEW says so on entering those views.
  - **The drag preview** is computed on the XY plane about the base point
    and carried to the screen by the plane's projection, so a rotation
    in an isometric view looks as it will be.
  - Object snaps, ORTHO and grips stay plan-only (D4); the status bar
    says so beside the coordinates.
- **Step 3, the view kept in the drawing (2026-11-03):**
  - **Opening:** a drawing opens in the view its `*Active` viewport
    keeps, when that is one of the ten preset views without a turn; any
    other view (AutoCAD's orbit, a turned view) opens in plan.
  - **Choosing a view** keeps it in the viewport: its direction, the
    target at the origin, no turn, and the center and height of what is
    shown after the zoom to extents, so AutoCAD opens it on the same
    picture. A view never chosen here leaves the viewport as the file
    had it: nothing is rewritten unasked.
  - **Not an edit:** keeping a view records no change, makes no undo
    step and leaves the drawing as modified as it was (*until 2026-12-13:
    another view now modifies it, ADR 0052 amendment*); it is saved with
    the drawing's next save. Our view axes are AutoCAD's display
    coordinates (its arbitrary axis algorithm on the direction), so the
    center needs no conversion.
  - **Undo:** undoing or redoing a table change brings back all the
    tables as they were, the viewport's too; the document keeps the view
    chosen since and keeps it again after.
  - Zooms and pans after the view is chosen are not kept yet.
- **Step 4, zooms and pans kept (2026-12-04; maintainer: always, as
  AutoCAD, and opened on):**
  - **Kept:** every zoom (the wheel, ZOOM, zoom extents) and pan keeps
    the view's center and height in the `*Active` viewport, in plan as in
    the other views, as choosing a view does: not an edit, no undo step,
    saved with the drawing's next save.
  - **Opening:** a drawing opens on the center and height it keeps when
    its view is the one shown (D2, step 3), as AutoCAD opens it; the
    center is from the viewport's target. All of it is shown instead when
    the kept view is not one of ours, its height is not a positive
    number, it shows none of the drawing, or it is the codec's own default
    (the plan about the origin, 10 high: a new drawing's, or one a file
    lacked), which no one chose.
  - **Showing it keeps nothing:** a window finding its size shows the
    kept view again without writing it.
- **Step 5, any direction (2026-12-10, ADR 0050 delivery 5a):** the
  view is no longer only one of the ten presets. `arq-render`'s `View`
  gains a custom view, any unit direction with Z up (no turn), and a
  direction within 1e-9 of a preset's is that preset.
  - **Opening:** a drawing now opens in any direction its `*Active`
    viewport keeps without a turn, not only in a preset's; a turned view
    still opens in plan (turned views come with free geometry, the
    horizontal phase).
  - **Choosing or turning to a direction** keeps it as choosing a preset
    does (step 3). While an animated change of view runs, its steps keep
    nothing; its end does.
  - **Speed:** outside the plan the scene keeps every entity's 3D
    drawing; a change of view only projects it again. The plan's path is
    unchanged.

- **Accepted (maintainer, 2026-11-03)** with two items still to do:
  thickness (D1), and the zooms and pans made after a view is chosen,
  which the drawing does not keep yet (D2). Thickness done 2026-12-04
  but for texts (step 1), texts' 2026-12-06; zooms and pans kept
  2026-12-04 (step 4). Both items done.

## Consequences

- ADR 0024's step 4 can show what it creates, before the GPU viewport,
  on the reference machine's floor.
- The document gains a 3D drawing of every entity beside its plan one; it
  is derived data, never saved.
- 2D entities on tilted planes (read-only, ADR 0011 D3.3) are drawn where
  they lie in 3D; the plan shows them as now. Since 2026-12-03 a circle or
  arc on a tilted plane is drawn in plan by the same points projected, as
  it is seen from above (edge-on a line when its plane stands upright),
  no longer as its box; it stays read-only.
- Selection and zoom gain a projection; snaps and grips keep their plan
  code until the user coordinate systems arrive.

## Read-only ID XYZ exception (maintainer, 2026-11-17)

The maintainer approved exact XYZ identification for IDPOINT, including
isometric and edge-on views. Its dedicated spatial prompt can capture
compatible exact model references (END/MID/CEN/QUA) without enabling 3D
editing, editable UCS, or general object snaps in other commands. Free
clicks keep D4's world-XY rule and edge-on refusal. Details and tests:
[IDPOINT XYZ](../../design/id-point-xyz.md).
