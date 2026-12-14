# Thickness edges in ProgeCAD's 3D views (2026-12-14)

Step 7 of the [AcadRust 0.6.9 ProgeCAD checks](acadrust-069-progecad-checks.md):
how ProgeCAD 2026 draws 2D entities with a thickness, against ours
(ADR 0030 D1).

## How

- **Drawing:** made by the application: a two-segment lightweight polyline
  with thickness 10 (`add_polyline`), a line, an arc of 135°, a circle and a
  text "ABC", given its thickness by MATCHPROP (`match_properties`). Saved
  as DWG. ProgeCAD reads thickness 10 on all five (group 39).
- **Not run:** the point. The application has no command or API that makes
  a point.
- **ProgeCAD:** opened, `VPOINT 1,-1,1` (SE isometric), `ZOOM E`, the
  window captured; again with ISOLINES 16 and `REGEN`. Screenshots kept
  locally, never committed.
- **Ours:** as its tests pin it (`crates/arq-document/src/drawing_tests.rs`);
  not captured on screen in this run.

## What each draws

| Entity | ProgeCAD 2026 | Ours |
|---|---|---|
| Line | The line again 10 up, an edge up from each end | The same (`a_line_with_thickness_is_a_wall_in_space`) |
| Polyline | Its segments again 10 up, an edge up from every vertex | The same (`a_thick_polyline_rises_in_space_and_its_band_stays_in_plan`) |
| Arc | The arc again 10 up, **an edge up from every point of its display tessellation** (a ribbed band) | The arc again 10 up, an edge up from each end only (`an_arc_with_thickness_has_edges_up_from_its_ends`) |
| Circle | The circle again 10 up, **an edge up from every point of its display tessellation**, several dozen (14 crossed by one horizontal line of the screenshot) | The circle again 10 up, an edge up from as many points as ISOLINES, four at least (`a_circle_with_thickness_is_a_cylinder_with_isolines_edges`) |
| Text | The letters again 10 up, an edge up from the ends of each stroke | The same (`a_text_with_thickness_rises_letter_by_letter`) |
| ISOLINES 4 → 16 | Changes nothing: the two screenshots are the same, pixel for pixel | Changes the circle's edges |

## For the maintainer to decide

ProgeCAD draws a thick arc or circle as the faceted band its display
makes, an edge at each facet, whatever ISOLINES says. Ours follows ADR
0030 D1: ISOLINES edges for a circle, end edges for an arc. Either can be
kept. ProgeCAD's is denser and does not depend on ISOLINES. Ours is
lighter and is the ADR's choice.
