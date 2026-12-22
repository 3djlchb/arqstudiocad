//! Baseline and continued dimensions (ADR 0059 delivery 7), as AutoCAD's
//! DIMBASELINE and DIMCONTINUE make them from a linear, aligned or angular
//! one.
//!
//! The new dimension shares a point with the one it comes from, its base:
//! - continued, its first point is the base's point it continues from
//!   (the second, unless the user picked the base by its first), and its
//!   line or arc is the base's;
//! - baseline, its first point is the base's point it starts from (the
//!   first, unless the user picked the base by its second), and its line
//!   or arc is DIMDLI (by DIMSCALE) further from the points than the
//!   base's.
//!
//! A linear one keeps the base's direction; an aligned one runs along its
//! own two points, its line on the same side as the base's (delivery 7a).
//! From an angular base it is an angle by three points with the base's
//! vertex (delivery 7b; the maintainer's choice, 2026-12-22: as AutoCAD):
//! continued, from the side shared away from the base; baseline, from it
//! across the base. The side of an angle by two lines is the half of its
//! line the sector holds, its point the line's end that way.
//!
//! It is made with the current dimension style on the current layer, as
//! the base's command makes one (AutoCAD's DIMCONTINUEMODE 0). With
//! DIMASSOC 2 the point it shares follows what the base's follows there
//! (the maintainer's choice, 2026-12-22: as AutoCAD), the new point what
//! it was picked on, and an angle's vertex the base's: a vertex by three
//! points as it is, one by two lines where the lines the base follows
//! meet.

use std::f64::consts::TAU;

use acadrust::entities::Dimension;
use acadrust::objects::AssocDimensionReference;
use acadrust::types::Vector3;
use acadrust::{EntityType, Handle};
use arq_geometry::Point2;

use crate::dimension_block::{AngularSides, angular_sides, is_constraint, line_ends};
use crate::dimension_style::DimensionStyle;
use crate::dimensions::{AngularDimensionSpec, AngularMeasured, DimensionSpec};
use crate::document::Document;
use crate::drawing::Shape;
use crate::entity::EntityId;
use crate::error::{DocumentError, DocumentResult};

/// What DIMBASELINE or DIMCONTINUE makes next.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct ChainedDimensionSpec {
    /// The dimension it comes from: a linear, aligned or angular one.
    pub base: EntityId,
    /// Which of the base's points it shares: 0 its first, 1 its second.
    pub from: usize,
    /// Its new point, its second.
    pub point: Point2,
    /// Continued (DIMCONTINUE), else baseline (DIMBASELINE).
    pub continued: bool,
}

/// The base: its measured points, its line's ends and its direction for a
/// linear or aligned one; its sides for an angular one.
enum Base {
    Straight {
        points: [Vector3; 2],
        line: [Vector3; 2],
        aligned: bool,
        rotation: f64,
    },
    Angular {
        sides: AngularSides,
        /// By two lines, else by three points.
        lines: bool,
    },
}

/// What the base gives the dimension made from it.
enum Made {
    Straight(DimensionSpec),
    Angular(AngularDimensionSpec),
}

fn flat(v: Vector3) -> Vector3 {
    Vector3::new(v.x, v.y, 0.0)
}

fn ray(angle: f64) -> Vector3 {
    Vector3::new(angle.cos(), angle.sin(), 0.0)
}

/// How far counterclockwise from `a` to `b`, in [0, 2π).
fn ccw(a: f64, b: f64) -> f64 {
    (b - a).rem_euclid(TAU)
}

fn plan(v: Vector3) -> DocumentResult<Point2> {
    Ok(Point2::new(v.x, v.y)?)
}

impl AngularSides {
    /// The end of the sector the dimension's point or line `from` is at.
    fn end_of(&self, from: usize) -> usize {
        if from == 1 {
            self.second
        } else {
            1 - self.second
        }
    }

    /// The direction of the sector's end `end` from the vertex.
    fn side(&self, end: usize) -> Vector3 {
        ray(self.start + if end == 1 { self.sweep } else { 0.0 })
    }

    /// The point on end `end`'s side the dimension measures there, and
    /// which of the two it is: a line's end that way, else a point on the
    /// arc.
    fn point_on(&self, end: usize) -> (Vector3, usize) {
        let u = self.side(end);
        let [a, b] = self.ends[end];
        let (along_a, along_b) = (flat(a - self.vertex).dot(&u), flat(b - self.vertex).dot(&u));
        let (p, which, along) = if along_b > along_a {
            (b, 1, along_b)
        } else {
            (a, 0, along_a)
        };
        if along > 1e-9 * self.radius.max(1.0) {
            (Vector3::new(p.x, p.y, self.vertex.z), which)
        } else {
            (self.vertex + u * self.radius, which) // behind the vertex
        }
    }
}

impl Document {
    fn chain_base(&self, id: EntityId) -> DocumentResult<Base> {
        let refused = || {
            DocumentError::UnsupportedOperation(
                "the base must be a linear, aligned or angular dimension".to_owned(),
            )
        };
        let e = self
            .cad()
            .get_entity(Handle::new(id))
            .ok_or(DocumentError::EntityNotFound(id))?;
        let EntityType::Dimension(dim) = e else {
            return Err(refused());
        };
        if is_constraint(self.cad(), e) {
            return Err(refused());
        }
        match dim.as_ref() {
            Dimension::Linear(l) => Ok(Base::Straight {
                points: [l.first_point, l.second_point],
                line: line_ends(dim).ok_or_else(refused)?,
                aligned: false,
                rotation: l.rotation,
            }),
            Dimension::Aligned(a) => Ok(Base::Straight {
                points: [a.first_point, a.second_point],
                line: line_ends(dim).ok_or_else(refused)?,
                aligned: true,
                rotation: 0.0,
            }),
            Dimension::Angular2Ln(_) | Dimension::Angular3Pt(_) => Ok(Base::Angular {
                sides: angular_sides(dim).ok_or_else(refused)?,
                lines: matches!(dim.as_ref(), Dimension::Angular2Ln(_)),
            }),
            _ => Err(refused()),
        }
    }

    /// The current dimension style's DIMDLI, by DIMSCALE.
    fn line_increment(&self) -> f64 {
        let current =
            DimensionStyle::resolve(self.cad(), &self.cad().header.current_dimstyle_name, &[]);
        current.line_increment.max(0.0) * current.factor()
    }

    /// Which of dimension `base`'s points DIMBASELINE or DIMCONTINUE goes
    /// on from when the user picks it at `pick`: the one whose extension
    /// line, or for an angle whose side, passes nearer, as AutoCAD's.
    pub fn chained_dimension_from(&self, base: EntityId, pick: Point2) -> DocumentResult<usize> {
        let at = Vector3::new(pick.x(), pick.y(), 0.0);
        // How far `at` is from the segment, or the ray, from `p` along `u`.
        let off = |p: Vector3, u: Vector3, length: Option<f64>| {
            let w = flat(at - p);
            let t = w.dot(&u).max(0.0);
            let t = length.map_or(t, |l| t.min(l));
            (w - u * t).length()
        };
        let distances: [f64; 2] = match self.chain_base(base)? {
            Base::Straight { points, line, .. } => [0, 1].map(|i| {
                let span = flat(line[i] - points[i]);
                if span.length() <= 1e-12 {
                    flat(at - points[i]).length()
                } else {
                    off(points[i], span.normalize(), Some(span.length()))
                }
            }),
            Base::Angular { sides, .. } => {
                [0, 1].map(|from| off(sides.vertex, sides.side(sides.end_of(from)), None))
            }
        };
        Ok(usize::from(distances[1] < distances[0]))
    }

    /// The dimension `spec` describes, as DIMLINEAR, DIMALIGNED or
    /// DIMANGULAR would make it.
    fn chained_spec(&self, spec: &ChainedDimensionSpec) -> DocumentResult<Made> {
        if spec.from > 1 {
            return Err(DocumentError::UnsupportedOperation(
                "a dimension has a first and a second point".to_owned(),
            ));
        }
        match self.chain_base(spec.base)? {
            Base::Straight {
                points,
                line,
                aligned,
                rotation,
            } => self
                .straight_spec(spec, points, line, aligned, rotation)
                .map(Made::Straight),
            Base::Angular { sides, .. } => self.angular_spec(spec, &sides).map(Made::Angular),
        }
    }

    fn straight_spec(
        &self,
        spec: &ChainedDimensionSpec,
        points: [Vector3; 2],
        line: [Vector3; 2],
        aligned: bool,
        rotation: f64,
    ) -> DocumentResult<DimensionSpec> {
        let shared = points[spec.from];
        let end = line[spec.from];
        let point = Vector3::new(spec.point.x(), spec.point.y(), shared.z);
        // The new dimension's direction along, and the side its line is on.
        let along = if aligned {
            flat(point - shared)
        } else {
            Vector3::new(rotation.cos(), rotation.sin(), 0.0)
        };
        if along.length() <= 1e-12 {
            return Err(DocumentError::UnsupportedOperation(
                "the two points are the same".to_owned(),
            ));
        }
        let along = along.normalize();
        let across = Vector3::new(-along.y, along.x, 0.0);
        // The base's side: from its points toward its line.
        let [p1, p2] = points;
        let base_along = flat(p2 - p1);
        let base_across = if aligned && base_along.length() > 1e-12 {
            let u = base_along.normalize();
            Vector3::new(-u.y, u.x, 0.0)
        } else {
            Vector3::new(-rotation.sin(), rotation.cos(), 0.0)
        };
        let lift = flat(end - shared).dot(&base_across);
        let side = if lift < 0.0 { -1.0 } else { 1.0 };
        let side = if across.dot(&base_across) * side < 0.0 {
            across * -1.0
        } else {
            across
        };
        let mut through = end;
        if !spec.continued {
            through = through + side * self.line_increment();
        }
        Ok(DimensionSpec {
            first: plan(shared)?,
            second: spec.point,
            location: plan(through)?,
            aligned,
            rotation,
            text: None,
            text_angle: None,
        })
    }

    /// An angle by three points at the base's vertex, from the side
    /// shared to `spec.point`: continued away from the base at its
    /// radius; baseline across it, DIMDLI further out.
    fn angular_spec(
        &self,
        spec: &ChainedDimensionSpec,
        sides: &AngularSides,
    ) -> DocumentResult<AngularDimensionSpec> {
        let end = sides.end_of(spec.from);
        let (shared, _) = sides.point_on(end);
        let v = sides.vertex;
        let toward = flat(Vector3::new(spec.point.x(), spec.point.y(), v.z) - v);
        let from = sides.start + if end == 1 { sides.sweep } else { 0.0 };
        let to = toward.y.atan2(toward.x);
        // Counterclockwise from the shared side: continued from the
        // sector's end, baseline from its start.
        let counterclockwise = (end == 1) == spec.continued;
        let sweep = if counterclockwise {
            ccw(from, to)
        } else {
            ccw(to, from)
        };
        // A point at the vertex or on the side shared makes no angle: the
        // generator refuses it.
        let middle = if counterclockwise {
            from + sweep / 2.0
        } else {
            to + sweep / 2.0
        };
        let radius = if spec.continued {
            sides.radius
        } else {
            sides.radius + self.line_increment()
        };
        Ok(AngularDimensionSpec {
            measured: AngularMeasured::Points {
                vertex: plan(v)?,
                first: plan(shared)?,
                second: spec.point,
            },
            location: plan(v + ray(middle) * radius)?,
            quadrant: None,
            text: None,
            text_angle: None,
        })
    }

    /// What the dimension `spec` describes draws, for the preview of
    /// DIMBASELINE and DIMCONTINUE, as [`Document::dimension_shapes`].
    pub fn chained_dimension_shapes(
        &self,
        spec: &ChainedDimensionSpec,
    ) -> DocumentResult<Vec<Shape>> {
        match self.chained_spec(spec)? {
            Made::Straight(made) => self.dimension_shapes(&made),
            Made::Angular(made) => self.angular_dimension_shapes(&made),
        }
    }

    /// The text the dimension `spec` describes shows, as
    /// [`Document::dimension_text`].
    pub fn chained_dimension_text(
        &self,
        spec: &ChainedDimensionSpec,
    ) -> DocumentResult<Option<String>> {
        match self.chained_spec(spec)? {
            Made::Straight(made) => self.dimension_text(&made),
            Made::Angular(made) => self.angular_dimension_text(&made),
        }
    }

    /// The references the dimension `spec` describes copies from its base,
    /// by its slots: the point shared, and an angle's vertex.
    fn copied_references(
        &self,
        spec: &ChainedDimensionSpec,
    ) -> Vec<Option<AssocDimensionReference>> {
        let Ok(base) = self.chain_base(spec.base) else {
            return Vec::new();
        };
        let reference = |slot: usize| self.dimension_reference(spec.base, slot);
        match base {
            Base::Straight { .. } => vec![reference(spec.from)],
            Base::Angular { sides, lines } => {
                if lines {
                    // Its lines' ends: the first line's in slots 0 and 1,
                    // the second's in 2 and 3.
                    let (_, which) = sides.point_on(sides.end_of(spec.from));
                    let shared = reference(2 * spec.from + which);
                    // Where the lines meet, by either reference of each: one at
                    // the vertex may name the segment next to it.
                    let line = |l: usize| {
                        [reference(2 * l), reference(2 * l + 1)]
                            .into_iter()
                            .flatten()
                            .collect::<Vec<_>>()
                    };
                    let (first, second) = (line(0), line(1));
                    let vertex = plan(sides.vertex).ok().and_then(|at| {
                        first.iter().find_map(|a| {
                            second
                                .iter()
                                .find_map(|b| self.intersection_reference(a, b, at))
                        })
                    });
                    vec![shared, None, vertex]
                } else {
                    vec![reference(spec.from), None, reference(2)]
                }
            }
        }
    }

    /// Makes the dimension `spec` describes (see the module): one entity,
    /// or its parts with DIMASSOC 0. With DIMASSOC 2 its shared point
    /// follows what the base's follows there, and its new point what
    /// `anchor` names.
    pub fn add_chained_dimension(
        &mut self,
        spec: &ChainedDimensionSpec,
        anchor: Option<crate::DimensionAnchor>,
    ) -> DocumentResult<Vec<EntityId>> {
        let made = self.chained_spec(spec)?;
        let copied = self.copied_references(spec);
        let ids = match &made {
            Made::Straight(made) => self.add_dimension_anchored(made, [None, None])?,
            Made::Angular(made) => self.add_angular_dimension(made, [None; 4])?,
        };
        if let [id] = ids[..]
            && self.cad().header.dimension_associativity == 2
            && (copied.iter().any(Option::is_some) || anchor.is_some())
        {
            self.associate_dimension_with(id, &[None, anchor], &copied)?;
        }
        Ok(ids)
    }
}

#[cfg(test)]
#[path = "dimension_chain_tests.rs"]
mod tests;
