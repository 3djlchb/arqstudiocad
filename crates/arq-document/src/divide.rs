//! DIVIDE and MEASURE's marks (ADR 0066 D2): points, or references to a
//! block of the drawing, placed along an object by true length, on the
//! current layer. The object itself is not changed.

use arq_geometry::{Course, Point2, Point3, Station};

use crate::{Document, DocumentError, DocumentResult, EntityId};

/// The most marks DIVIDE or MEASURE places, AutoCAD's: DIVIDE takes 2 to
/// 32767 segments.
pub const MOST_MARKS: usize = 32_767;

/// What a mark is: a point, or a reference to block `name`, turned to the
/// curve's direction when `align`.
#[derive(Clone, Debug, PartialEq)]
pub enum MarkWith {
    /// A POINT, drawn in the drawing's point style.
    Point,
    /// A block reference at scale 1.
    Block {
        /// The block's name.
        name: String,
        /// Whether it is turned to the curve's direction.
        align: bool,
    },
}

impl Document {
    /// The course DIVIDE and MEASURE mark object `id` along, and its height:
    /// a line, an arc, a circle, an ellipse or its arc, a spline, or a
    /// lightweight polyline open or closed. Refused for anything else.
    pub fn course(&self, id: EntityId) -> DocumentResult<(Course, f64)> {
        let entity = self.entity(id).ok_or(DocumentError::EntityNotFound(id))?;
        if entity.kind() == "LWPOLYLINE" {
            let polyline = self.polyline_in_world(id)?;
            let (_, _, height) = polyline.normal.map_point(0.0, 0.0, polyline.elevation);
            let course = Course::of_polyline(&polyline.vertices, polyline.closed)?;
            return Ok((course, height));
        }
        let plan = entity.plan().ok_or(DocumentError::NotEditable {
            id,
            kind: entity.kind(),
        })?;
        Ok((Course::of_curve(&plan.geometry())?, plan.elevation()))
    }

    /// DIVIDE: marks cutting object `id` into `count` parts of equal
    /// length (2 to 32767), `count - 1` on an open object and `count` on a
    /// closed one; returns the marks made, in order along it.
    pub fn divide_entity(
        &mut self,
        id: EntityId,
        count: usize,
        with: &MarkWith,
    ) -> DocumentResult<Vec<EntityId>> {
        if !(2..=MOST_MARKS).contains(&count) {
            return Err(DocumentError::InvalidSegmentCount(count));
        }
        let (course, height) = self.course(id)?;
        let stations = course.divide(count)?;
        self.place_marks(&stations, height, with)
    }

    /// MEASURE: a mark every `length` along object `id`, from the end
    /// nearer `picked` (where it was selected) on an open object, from its
    /// start on a closed one; the remainder is left at the far end, and
    /// the ends are not marked. Returns the marks made, in order.
    pub fn measure_entity(
        &mut self,
        id: EntityId,
        length: f64,
        picked: Point2,
        with: &MarkWith,
    ) -> DocumentResult<Vec<EntityId>> {
        if !(length.is_finite() && length > 0.0) {
            return Err(DocumentError::InvalidSegmentLength(length));
        }
        let (course, height) = self.course(id)?;
        let (start, end) = course.ends()?;
        let from_end = picked.distance_to(end) < picked.distance_to(start);
        let stations = course
            .measure(length, from_end)
            .ok()
            .filter(|marks| marks.len() <= MOST_MARKS)
            .ok_or(DocumentError::InvalidSegmentLength(length))?;
        self.place_marks(&stations, height, with)
    }

    fn place_marks(
        &mut self,
        stations: &[Station],
        height: f64,
        with: &MarkWith,
    ) -> DocumentResult<Vec<EntityId>> {
        stations
            .iter()
            .map(|station| match with {
                MarkWith::Point => {
                    self.add_point(Point3::new(station.at.x(), station.at.y(), height)?)
                }
                MarkWith::Block { name, align } => {
                    let rotation = if *align { station.angle } else { 0.0 };
                    self.insert_block(name, station.at, 1.0, rotation)
                }
            })
            .collect()
    }
}

#[cfg(test)]
#[path = "divide_tests.rs"]
mod tests;
