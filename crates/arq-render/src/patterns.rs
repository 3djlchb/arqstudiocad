//! What of a hatch's pattern can be told apart at a zoom, and what is an
//! even tone (ADR 0070 D3).
//!
//! A family of lines two pixels apart is a grey, and drawing it line by line
//! only costs time: a hatch seen from far would have millions. So a family
//! that inks too much of the area, or has too many strokes in it, gives way
//! to a tone as dark as its strokes would leave it.
//!
//! The CPU decides it each frame and the GPU for the strokes it keeps, so it
//! is decided for a *level* of zoom, half a doubling wide: both draw the
//! same, and a tone does not flicker as the zoom goes on.

use arq_geometry::{Bounds2, HatchPattern, PatternLine, PatternStroke, Point2};

/// Levels to a doubling of the scale.
const LEVELS: f64 = 2.0;
/// The most of the area the strokes of a pattern may ink before some of its
/// families are a tone: lines about two and a half pixels apart.
const MOST_INK: f64 = 0.4;
/// The most strokes a pattern may have for each pixel of the area: one in
/// twenty, each in a square of some 4.5 pixels.
const MOST_STROKES: f64 = 0.05;
/// The most strokes made for one hatch, however large: past it, a tone.
const LIMIT: usize = 2_000_000;
/// Families that ink alike, one within this much of the other, give way
/// together: a grid is never seen as lines one way.
const ALIKE: f64 = 1.05;

/// The level of zoom of `scale`, in pixels per drawing unit.
pub(crate) fn level(scale: f64) -> i32 {
    (scale.log2() * LEVELS).floor() as i32
}

/// The smallest scale of a level.
pub(crate) fn lowest_scale(level: i32) -> f64 {
    (f64::from(level) / LEVELS).exp2()
}

/// A pattern as it is seen at a level of zoom.
#[derive(Debug, PartialEq)]
pub(crate) struct Seen<'a> {
    /// The families whose strokes are told apart.
    pub(crate) strokes: Vec<&'a PatternLine>,
    /// How much the others cover, as an even tone: 0 when there is none.
    pub(crate) tone: f64,
}

/// `lines` as they are seen at `level`. The families that ink least are the
/// last to give way.
pub(crate) fn seen(lines: &[PatternLine], level: i32) -> Seen<'_> {
    // The scale in the middle of the level.
    let scale = lowest_scale(level) * (0.5 / LEVELS).exp2();
    let mut families: Vec<(&PatternLine, f64, f64)> = lines
        .iter()
        .map(|line| {
            let (ink, strokes) = weight(line, scale);
            (line, ink, strokes)
        })
        .collect();
    families.sort_by(|a, b| a.1.total_cmp(&b.1));
    let (mut ink, mut count, mut bare) = (0.0, 0.0, 1.0);
    let mut strokes = Vec::with_capacity(families.len());
    let mut rest = &families[..];
    while let Some(&(_, least, _)) = rest.first() {
        let alike = rest.partition_point(|f| f.1 <= least * ALIKE);
        let (alike, others) = rest.split_at(alike.max(1));
        rest = others;
        ink += alike.iter().map(|f| f.1).sum::<f64>();
        count += alike.iter().map(|f| f.2).sum::<f64>();
        if ink <= MOST_INK && count <= MOST_STROKES {
            strokes.extend(alike.iter().map(|f| f.0));
        } else {
            bare *= alike.iter().map(|f| 1.0 - f.1.min(1.0)).product::<f64>();
        }
    }
    Seen {
        strokes,
        tone: 1.0 - bare,
    }
}

/// What `pattern` draws in `region` at `level`: its strokes and the tone
/// under them. All of it is a tone when its strokes are too many to make.
pub(crate) fn drawn(
    pattern: &HatchPattern,
    level: i32,
    region: Bounds2,
) -> (Vec<PatternStroke>, f64) {
    let seen = seen(&pattern.lines, level);
    match pattern.area.strokes(seen.strokes, Some(region), LIMIT) {
        Some(strokes) => (strokes, seen.tone),
        None => {
            let scale = lowest_scale(level);
            let bare = |line| 1.0 - weight(line, scale).0;
            (
                Vec::new(),
                1.0 - pattern.lines.iter().map(bare).product::<f64>(),
            )
        }
    }
}

/// How much of the area the strokes of `line` ink at `scale`, a pixel wide,
/// and how many there are for each pixel of it. One line alone, that never
/// repeats, weighs nothing.
fn weight(line: &PatternLine, scale: f64) -> (f64, f64) {
    let apart = line.across().abs() * scale;
    if apart <= 0.0 {
        return (0.0, 0.0);
    }
    let period = line.dashes().iter().map(|d| d.abs()).sum::<f64>() * scale;
    // A line a pixel wide is so across or down the screen, whichever it
    // goes along more: a slanted one is thinner than a level one.
    let (sin, cos) = line.angle().sin_cos();
    let thick = sin.abs().max(cos.abs());
    if period <= 0.0 {
        return ((thick / apart).min(1.0), 0.0);
    }
    let dashes = line.dashes().iter().filter(|&&d| d >= 0.0);
    let (count, length) = dashes.fold((0.0, 0.0), |(count, length), d| {
        // The shortest dash still inks a pixel.
        (count + 1.0, length + (d * scale * thick).max(1.0))
    });
    let ink = (length / period).min(thick) / apart;
    (ink.min(1.0), count / period / apart)
}

/// A tone's opacity for a hatch as opaque as `opacity`, 0 to 255.
pub(crate) fn tone_alpha(opacity: u8, tone: f64) -> u8 {
    (f64::from(opacity) * tone).round() as u8
}

/// A closed outline's segments, none shorter than `least` but the last:
/// the chords of a small disc are many to a pixel.
pub(crate) fn contour(outline: &[Point2], least: f64) -> Vec<(Point2, Point2)> {
    contour_of(outline, |p| p, least)
}

/// [`contour`] of corners that hold more than their `place`.
pub(crate) fn contour_of<T: Copy>(
    outline: &[T],
    place: impl Fn(T) -> Point2,
    least: f64,
) -> Vec<(T, T)> {
    let Some(&first) = outline.first() else {
        return Vec::new();
    };
    let mut segments = Vec::with_capacity(outline.len());
    let mut from = first;
    for &p in &outline[1..] {
        if place(from).distance_to(place(p)) >= least {
            segments.push((from, p));
            from = p;
        }
    }
    if place(from) != place(first) || segments.is_empty() {
        segments.push((from, first));
    }
    segments
}

#[cfg(test)]
#[path = "patterns_tests.rs"]
mod tests;
