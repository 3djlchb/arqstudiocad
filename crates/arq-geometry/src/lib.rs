//! Geometric types and algorithms for ArqStudioCAD.
//!
//! This crate has no dependencies on the document model, Python or any GUI.
//!
//! # Conventions ([ADR 0010])
//!
//! - Coordinates are `f64` **model units**.
//! - Angles are **radians**, 0 = East (+X), counterclockwise positive.
//!   Degrees exist only in the user interface.
//! - Constructors validate their input: an invalid geometry cannot exist.
//! - Comparisons and intersections take an explicit [`Tolerance`].
//! - Arcs follow DWG: counterclockwise from `start_angle` to `end_angle`.
//! - Algorithms compute in a local frame, so survey coordinates (~1e6) keep
//!   their precision.
//!
//! # Map
//!
//! | Need | Use |
//! |---|---|
//! | Positions and displacements | [`Point2`], [`Vector2`], [`angle`] |
//! | Bounding boxes | [`Bounds2`] |
//! | 3D positions and displacements | [`Point3`], [`Vector3`] |
//! | 3D bounding boxes and affine transforms | [`Bounds3`], [`Transform3`] |
//! | Curves | [`Line`], [`Circle`], [`Arc`], and [`Geometry2`] for any of them |
//! | Move, rotate, scale, mirror | [`Transform2`] |
//! | OFFSET's curves, to a side or through a point | [`Geometry2::offset`], [`Geometry2::offset_through`] |
//! | OFFSET's polylines, their corners joined | [`offset_polyline`], [`offset_polyline_through`] |
//! | TRIM and EXTEND's curves | [`cutting_points`], [`trim`], [`extend`] |
//! | TRIM and EXTEND's polylines | [`trim_polyline`], [`extend_polyline`] |
//! | FILLET and CHAMFER's corners | [`fillet`], [`chamfer`] → [`Corner`] |
//! | FILLET and CHAMFER's polylines | [`cut_polyline_corners`] by a [`CornerCut`] |
//! | Where curves meet | [`intersect`] → [`Intersections`] |
//! | The rectangles RECTANG draws | [`Rectangle`] |
//! | The area a wide polyline covers, as triangles | [`band`] of [`BandVertex`]es |
//! | Polygons with holes, their union, intersection and difference | [`Region`] |
//! | The same with curved edges: arcs, and a plane seen on a cylinder or a cone | [`CurvedRegion`] of [`Trim`]s |
//! | The strokes of a hatch pattern inside its boundary | [`pattern_strokes`] of [`PatternLine`]s |
//! | The area a hatch fills, as triangles, and which points it holds | [`HatchArea`] → [`FilledArea`] |
//! | An area that goes from one color to another, as shaded triangles | [`HatchGradient`] → [`ShadedArea`] |
//! | Object-snap points | [`snap`] |
//! | Errors | [`GeometryError`] |
//!
//! # Example
//!
//! ```
//! use std::f64::consts::FRAC_PI_2;
//! use arq_geometry::{Circle, Geometry2, Line, Point2, Tolerance, Transform2, intersect, snap};
//!
//! let tol = Tolerance::DEFAULT;
//! let wall = Line::new(Point2::new(-10.0, 3.0)?, Point2::new(10.0, 3.0)?)?;
//! let column = Circle::new(Point2::ORIGIN, 5.0)?;
//!
//! // Where the wall crosses the column: (-4, 3) and (4, 3).
//! let found = intersect(&wall.into(), &column.into(), tol);
//! assert_eq!(found.points().len(), 2);
//!
//! // Rotate the wall a quarter turn around the origin (ROTATE 90).
//! let turned = Transform2::rotation(Point2::ORIGIN, FRAC_PI_2)?.apply_line(wall)?;
//! assert!(turned.start().approx_eq(Point2::new(-3.0, -10.0)?, tol));
//!
//! // Tangent points from (0, 10) to the column, for a TAN snap.
//! let tangents = snap::tangent_points(&column.into(), Point2::new(0.0, 10.0)?, tol);
//! assert_eq!(tangents.len(), 2);
//!
//! // Any curve through one type.
//! let shapes: [Geometry2; 2] = [wall.into(), column.into()];
//! let total: f64 = shapes.iter().map(|g| g.length()).sum();
//! assert!((total - (20.0 + 10.0 * std::f64::consts::PI)).abs() < 1e-9);
//! # Ok::<(), arq_geometry::GeometryError>(())
//! ```
//!
//! [ADR 0010]: https://github.com/3djlchb/arqstudiocad/blob/main/docs/architecture/adr/0010-geometry-conventions.md

pub mod angle;
mod arc;
mod band;
mod boundary;
mod bounds;
mod bounds3;
mod centroid;
mod circle;
mod crossings;
mod curve_offset;
mod curved_region;
mod ellipse;
mod error;
mod fillet;
mod geometry;
mod hatch;
mod hatch_area;
mod hatch_gradient;
mod intersect;
mod intersect_spline;
mod join;
mod line;
mod loops;
mod offset;
mod path_array;
mod point;
mod point3;
mod polar_array;
mod polyline_corners;
mod polyline_offset;
mod polyline_trim;
mod rectangle;
mod rectangular_grid;
mod region;
mod roots;
mod selection_polygon;
pub mod snap;
mod spline;
mod spline_curve;
mod spline_fit;
mod spline_from;
mod spline_join;
mod spline_split;
mod stations;
mod tolerance;
mod transform;
mod transform3;
mod trim;
mod vector;
mod vector3;

pub use arc::Arc;
pub use band::{BandVertex, band};
pub use boundary::{Boundary, BoundaryFinder, Nested, Outline, Trail, boundary_around};
pub use bounds::Bounds2;
pub use bounds3::Bounds3;
pub use centroid::polyline_centroid;
pub use circle::Circle;
pub use curved_region::{CurvedRegion, Trim};
pub use ellipse::{Ellipse, MAX_ROTATION};
pub use error::{GeometryError, GeometryResult};
pub use fillet::{Corner, chamfer, chamfer_second_distance, fillet};
pub use geometry::{Geometry2, GeometryKind};
pub use hatch::{Islands, MOST_TILES, PatternLine, PatternStroke, pattern_strokes};
pub use hatch_area::{FilledArea, HatchArea, HatchPattern};
pub use hatch_gradient::{Gradient, GradientFigure, HatchGradient, ShadedArea, ShadedTriangle};
pub use intersect::{Intersections, intersect};
pub use join::{
    Chain, JoinPath, chain_paths, join_arcs, join_elliptical_arcs, join_groups, join_lines,
};
pub use line::Line;
pub use loops::{ClosedLoop, Run, closed_loops};
pub use path_array::path_array_transforms;
pub use point::Point2;
pub use point3::Point3;
pub use polar_array::polar_array_transforms;
pub use polyline_corners::{CornerCut, CutCorners, cut_polyline_corners, shared_vertex};
pub use polyline_offset::{offset_polyline, offset_polyline_through};
pub use polyline_trim::{
    BrokenPolyline, PolylinePath, PolylineSpan, break_closed_polyline, break_polyline,
    extend_polyline, polyline_extension_target, polyline_trim_bounds, trim_polyline,
};
pub use rectangle::{Corners, Rectangle};
pub use rectangular_grid::RectangularGrid;
pub use region::{Containment, Region};
pub use selection_polygon::{CrossingArea, SelectionPolygon, selection_polygons};
pub use spline::Spline;
pub use spline_fit::{SplineFit, SplineKnots};
pub use spline_join::join_splines;
pub use stations::{Course, MOST_STATIONS, Station};
pub use tolerance::Tolerance;
pub use transform::Transform2;
pub use transform3::Transform3;
pub use trim::{
    EXTEND_EDGE_RELATIVE_TOLERANCE, break_curve, cutting_points, extend, extends_at_end,
    spline_extension_line, trim,
};
pub use vector::Vector2;
pub use vector3::Vector3;
