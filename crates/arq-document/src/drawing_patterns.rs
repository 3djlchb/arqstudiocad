//! The patterns a drawing's hatches have (ADR 0070 D1): whoever opens a
//! drawing with somebody else's patterns can see them and use them again.
//!
//! A hatch keeps its pattern as it is drawn, already scaled, turned and
//! moved to its origin. Here all three are undone, so what comes out is the
//! pattern as a `.pat` file would say it.

use std::collections::HashMap;
use std::f64::consts::TAU;

use acadrust::entities::{EntityType, Hatch, HatchPatternLine, HatchPatternType};
use arq_geometry::{GeometryResult, PatternLine, Point2};

use crate::Document;
use crate::pattern_file::PatternDefinition;

/// A pattern of the drawing's hatches.
#[derive(Clone, Debug, PartialEq)]
pub struct DrawingPattern {
    /// The pattern, at scale 1 and angle 0.
    pub definition: PatternDefinition,
    /// How many hatches have it, those in blocks included.
    pub uses: usize,
}

impl Document {
    /// The patterns of the drawing's hatches, by name. Two hatches with one
    /// name count as one pattern, the first hatch's. Solid fills, gradients
    /// and the lines typed for one hatch (User defined) are not patterns
    /// with a name; one with lines that cannot be drawn is left out.
    pub fn hatch_patterns(&self) -> Vec<DrawingPattern> {
        let mut found: Vec<DrawingPattern> = Vec::new();
        let mut places = HashMap::<String, usize>::new();
        for entity in self.cad().entities() {
            let EntityType::Hatch(hatch) = entity else {
                continue;
            };
            if hatch.is_solid
                || hatch.gradient_color.enabled
                || hatch.pattern_type == HatchPatternType::UserDefined
                || hatch.pattern.lines.is_empty()
                || hatch.pattern.name.trim().is_empty()
            {
                continue;
            }
            let key = hatch.pattern.name.trim().to_uppercase();
            if let Some(&place) = places.get(&key) {
                found[place].uses += 1;
            } else if let Ok(definition) = definition_of(hatch)
                && definition.lines.iter().all(|line| line.across() != 0.0)
            {
                places.insert(key, found.len());
                found.push(DrawingPattern {
                    definition,
                    uses: 1,
                });
            }
        }
        found.sort_by_key(|p| p.definition.name.to_uppercase());
        found
    }

    /// Whether the drawing takes metric patterns and linetypes
    /// (MEASUREMENT 1), not imperial ones.
    pub fn is_metric(&self) -> bool {
        self.cad().header.measurement != 0
    }
}

/// `hatch`'s pattern with its scale, its angle and its origin undone.
pub(crate) fn definition_of(hatch: &Hatch) -> GeometryResult<PatternDefinition> {
    let scale = if hatch.pattern_scale.is_finite() && hatch.pattern_scale > 0.0 {
        hatch.pattern_scale
    } else {
        1.0
    };
    let origin = hatch.pattern_origin();
    let lines = hatch
        .pattern
        .lines
        .iter()
        .map(|line| family_of(line, scale, hatch.pattern_angle, (origin.x, origin.y)))
        .collect::<GeometryResult<Vec<_>>>()?;
    Ok(PatternDefinition {
        name: hatch.pattern.name.trim().to_owned(),
        description: hatch.pattern.description.trim().to_owned(),
        comments: Vec::new(),
        lines,
    })
}

/// A family as drawn, with `scale`, `turn` and `origin` undone.
fn family_of(
    line: &HatchPatternLine,
    scale: f64,
    turn: f64,
    origin: (f64, f64),
) -> GeometryResult<PatternLine> {
    let back = |x: f64, y: f64, by: f64| {
        let (sin, cos) = by.sin_cos();
        ((x * cos + y * sin) / scale, (y * cos - x * sin) / scale)
    };
    let (x, y) = back(
        line.base_point.x - origin.0,
        line.base_point.y - origin.1,
        turn,
    );
    // The way to the next line, along and across this one.
    let (along, across) = back(line.offset.x, line.offset.y, line.angle);
    let angle = plain((line.angle - turn).rem_euclid(TAU));
    PatternLine::new(
        if angle >= plain(TAU) { 0.0 } else { angle },
        Point2::new(plain(x), plain(y))?,
        plain(along),
        plain(across),
        line.dash_lengths.iter().map(|d| plain(d / scale)).collect(),
    )
}

/// `value` without what undoing leaves in its last digits.
fn plain(value: f64) -> f64 {
    let rounded = (value * 1e10).round() / 1e10;
    if rounded == 0.0 { 0.0 } else { rounded }
}

#[cfg(test)]
#[path = "drawing_patterns_tests.rs"]
mod tests;
