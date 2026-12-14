//! World-space linetype pattern traversal shared by the CPU and GPU paths.

/// Rotation behavior from a complex linetype descriptor.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum GlyphRotationMode {
    /// Follow the path direction, plus the descriptor rotation.
    Relative,
    /// Use the descriptor rotation against the drawing axes.
    Absolute,
    /// Follow the path while keeping the glyph readable.
    Upright,
}

/// Vector strokes for a shape embedded in a linetype.
#[derive(Clone, Debug, PartialEq)]
pub struct ComplexGlyph {
    /// Name of the linetype in the drawing.
    pub linetype: String,
    /// Pattern element at whose end the glyph is placed.
    pub segment_index: usize,
    /// Descriptor scale multiplier.
    pub scale: f64,
    /// Descriptor rotation in radians.
    pub rotation: f64,
    /// How its rotation relates to the path.
    pub rotation_mode: GlyphRotationMode,
    /// Offset along and perpendicular to the path.
    pub offset: [f64; 2],
    /// SHX vectors in the shape's own units, grouped into pen-down paths.
    pub paths: Vec<Vec<(f64, f64)>>,
}

/// Transforms a glyph's local strokes into the drawing or screen coordinate
/// system. `line_scale` includes the entity's linetype scale. When
/// `y_down`, coordinates are screen pixels and positive glyph Y is inverted.
pub(crate) fn glyph_segments(
    glyph: &ComplexGlyph,
    anchor: (f64, f64),
    tangent: f64,
    line_scale: f64,
    y_down: bool,
) -> Vec<((f64, f64), (f64, f64))> {
    if !line_scale.is_finite()
        || line_scale <= 0.0
        || !glyph.scale.is_finite()
        || glyph.scale == 0.0
        || !glyph.rotation.is_finite()
        || !glyph.offset.iter().all(|value| value.is_finite())
    {
        return Vec::new();
    }
    let direction = if y_down { -1.0 } else { 1.0 };
    let mut angle = match glyph.rotation_mode {
        GlyphRotationMode::Relative | GlyphRotationMode::Upright => {
            tangent + direction * glyph.rotation
        }
        GlyphRotationMode::Absolute => direction * glyph.rotation,
    };
    if glyph.rotation_mode == GlyphRotationMode::Upright {
        let normalized = angle.rem_euclid(std::f64::consts::TAU);
        if normalized > std::f64::consts::FRAC_PI_2
            && normalized < 3.0 * std::f64::consts::FRAC_PI_2
        {
            angle += std::f64::consts::PI;
        }
    }
    let (cos, sin) = (angle.cos(), angle.sin());
    let normal = tangent + direction * std::f64::consts::FRAC_PI_2;
    let offset = (
        line_scale * (glyph.offset[0] * tangent.cos() + glyph.offset[1] * normal.cos()),
        line_scale * (glyph.offset[0] * tangent.sin() + glyph.offset[1] * normal.sin()),
    );
    let scale = line_scale * glyph.scale;
    let transform = |(x, y): (f64, f64)| {
        (
            anchor.0 + offset.0 + scale * (x * cos - direction * y * sin),
            anchor.1 + offset.1 + scale * (x * sin + direction * y * cos),
        )
    };
    let mut segments = Vec::new();
    for path in &glyph.paths {
        for pair in path.windows(2) {
            let (a, b) = (transform(pair[0]), transform(pair[1]));
            if a.0.is_finite() && a.1.is_finite() && b.0.is_finite() && b.1.is_finite() {
                segments.push((a, b));
            }
        }
    }
    segments
}

/// The shortest a pattern's repetition is drawn on screen, in pixels:
/// below it its dashes and gaps cannot be told apart, and the line is drawn
/// continuous, as AutoCAD draws a linetype too fine to show.
pub(crate) const MIN_PATTERN_PX: f64 = 2.0;

/// Whether `pattern`, at `px_scale` pixels per pattern unit (the drawing's
/// and the entity's linetype scales times the view's), is too fine to show:
/// then the line is drawn continuous. A pattern of no length is too.
pub(crate) fn too_fine(pattern: &[f64], px_scale: f64) -> bool {
    let period: f64 = pattern.iter().map(|value| value.abs()).sum();
    let length = period * px_scale;
    length.is_nan() || length < MIN_PATTERN_PX
}

/// One visible element of a linetype pattern.
#[derive(Clone, Copy, Debug, PartialEq)]
pub(crate) enum PatternPart {
    /// A positive dash interval.
    Dash((f64, f64), (f64, f64)),
    /// A zero-length dot interval.
    Dot((f64, f64)),
    /// The anchor and tangent at the end of a complex pattern element.
    Marker(usize, (f64, f64), f64),
}

/// Emits the visible dash pieces and dot locations of a segment. `phase` is
/// the distance already traveled through this entity's repeating pattern.
/// The pattern lengths are multiplied by `scale`; negative values are gaps,
/// positive values are dashes and zero values are dots.
#[cfg(test)]
pub(crate) fn split_segment(
    a: (f64, f64),
    b: (f64, f64),
    pattern: &[f64],
    scale: f64,
    phase: &mut f64,
    clipped: Option<((f64, f64), (f64, f64))>,
    emit: impl FnMut(PatternPart),
) {
    split_segment_with_markers(a, b, pattern, scale, phase, clipped, &[], emit);
}

/// As [`split_segment`], also emits anchors for pattern elements that carry
/// complex text or shape content.
#[allow(clippy::too_many_arguments)]
pub(crate) fn split_segment_with_markers(
    a: (f64, f64),
    b: (f64, f64),
    pattern: &[f64],
    scale: f64,
    phase: &mut f64,
    clipped: Option<((f64, f64), (f64, f64))>,
    markers: &[usize],
    mut emit: impl FnMut(PatternPart),
) {
    let length = (b.0 - a.0).hypot(b.1 - a.1);
    if pattern.is_empty()
        || !scale.is_finite()
        || scale <= 0.0
        || !length.is_finite()
        || length <= 0.0
    {
        if let Some((start, end)) = clipped {
            emit(PatternPart::Dash(start, end));
        }
        return;
    }
    let period: f64 = pattern.iter().map(|value| value.abs() * scale).sum();
    if !period.is_finite() || period <= 0.0 {
        if let Some((start, end)) = clipped {
            emit(PatternPart::Dash(start, end));
        }
        return;
    }

    if let Some((start, end)) = clipped {
        let distance_to = |p: (f64, f64)| (p.0 - a.0).hypot(p.1 - a.1);
        let visible_start = distance_to(start).min(length);
        let visible_end = distance_to(end).min(length);
        let mut distance = visible_start;
        let stop = visible_end.max(visible_start);
        let mut pattern_position = (*phase + distance).rem_euclid(period);
        let mut index = 0;
        for _ in 0..pattern.len() {
            let size = pattern[index].abs() * scale;
            // A dot is passed when the phase is beyond it, as a dash is.
            if pattern_position >= size && (size > 0.0 || pattern_position > 0.0) {
                pattern_position -= size;
                index = (index + 1) % pattern.len();
            } else {
                break;
            }
        }
        let mut within = pattern_position;
        let mut iterations = 0;
        while distance < stop && iterations < 100_000 {
            let value = pattern[index];
            let size = value.abs() * scale;
            if size == 0.0 {
                if value == 0.0 {
                    let point = interpolate(a, b, distance / length);
                    emit(PatternPart::Dot(point));
                }
                if markers.contains(&index) && distance >= visible_start {
                    emit(PatternPart::Marker(
                        index,
                        interpolate(a, b, distance / length),
                        (b.1 - a.1).atan2(b.0 - a.0),
                    ));
                }
                index = (index + 1) % pattern.len();
                within = 0.0;
                iterations += 1;
                continue;
            }
            let take = (size - within).min(stop - distance);
            if value > 0.0 && take > 0.0 {
                emit(PatternPart::Dash(
                    interpolate(a, b, distance / length),
                    interpolate(a, b, (distance + take) / length),
                ));
            }
            distance += take;
            within += take;
            if within >= size - f64::EPSILON {
                if markers.contains(&index) && distance <= stop {
                    emit(PatternPart::Marker(
                        index,
                        interpolate(a, b, distance / length),
                        (b.1 - a.1).atan2(b.0 - a.0),
                    ));
                }
                index = (index + 1) % pattern.len();
                within = 0.0;
            }
            iterations += 1;
        }
    }
    *phase = (*phase + length).rem_euclid(period);
}

/// How a linetype's pattern is laid on one curve, as AutoCAD lays it: a
/// pattern that begins with a dash starts and ends the curve with a dash,
/// the length left over shared equally by the first and the last, so a
/// line reaches its ends; any other is centered, its margins equal.
///
/// Distances are along the curve, from its start, in the pattern's units:
/// the pattern runs from `lead` to `stop`, its phase there `phase`; before
/// `lead` and after `stop` the curve is drawn solid, the first and the
/// last dash grown.
#[derive(Clone, Copy, Debug, PartialEq)]
pub(crate) struct Fit {
    lead: f64,
    stop: f64,
    phase: f64,
}

/// The fit of `pattern` at `scale` on a curve `length` long.
pub(crate) fn fit(pattern: &[f64], scale: f64, length: f64) -> Fit {
    let continuous = Fit {
        lead: 0.0,
        stop: f64::INFINITY,
        phase: 0.0,
    };
    let period: f64 = pattern.iter().map(|value| value.abs() * scale).sum();
    if pattern.is_empty()
        || !(period > 0.0 && period.is_finite())
        || length.is_nan()
        || length < 0.0
    {
        return continuous;
    }
    let first = pattern[0] * scale;
    if first <= 0.0 {
        // A dot or a gap first: centered, the margins at both ends equal.
        let left = length.rem_euclid(period);
        return Fit {
            phase: (period - left / 2.0).rem_euclid(period),
            ..continuous
        };
    }
    if length < first {
        // Shorter than its first dash: one dash, the whole curve.
        return Fit {
            lead: length,
            stop: length,
            phase: 0.0,
        };
    }
    // The dash, then whole repetitions ending on it: what is left over is
    // shared by both ends, the dashes there grown by half of it each, or,
    // when the next repetition is nearer, shrunk by half of what it lacks
    // (never below half a dash).
    let whole = ((length - first) / period).floor();
    let left = length - first - whole * period;
    let lacking = period - left;
    if left <= lacking || lacking > first {
        Fit {
            lead: left / 2.0,
            stop: length - left / 2.0,
            phase: 0.0,
        }
    } else {
        Fit {
            lead: -lacking / 2.0,
            stop: length + lacking / 2.0,
            phase: 0.0,
        }
    }
}

/// As [`split_segment_with_markers`], the pattern laid by `fit` on the
/// curve this segment is part of: `at` is how far along the curve `a` is.
#[allow(clippy::too_many_arguments)]
pub(crate) fn split_fitted(
    a: (f64, f64),
    b: (f64, f64),
    at: f64,
    fit: &Fit,
    pattern: &[f64],
    scale: f64,
    clipped: Option<((f64, f64), (f64, f64))>,
    markers: &[usize],
    mut emit: impl FnMut(PatternPart),
) {
    // A grown end and the dash it grows are one dash, not two touching.
    let mut held: Option<((f64, f64), (f64, f64))> = None;
    let mut joined = |part: PatternPart| match (part, held) {
        (PatternPart::Dash(from, to), Some((start, end))) if touching(from, end) => {
            held = Some((start, to));
        }
        (PatternPart::Dash(from, to), _) => {
            if let Some((start, end)) = held.take() {
                emit(PatternPart::Dash(start, end));
            }
            held = Some((from, to));
        }
        (other, _) => {
            if let Some((start, end)) = held.take() {
                emit(PatternPart::Dash(start, end));
            }
            emit(other);
        }
    };
    lay_fitted(a, b, at, fit, pattern, scale, clipped, markers, &mut joined);
    if let Some((start, end)) = held {
        emit(PatternPart::Dash(start, end));
    }
}

#[allow(clippy::too_many_arguments)]
fn lay_fitted(
    a: (f64, f64),
    b: (f64, f64),
    at: f64,
    fit: &Fit,
    pattern: &[f64],
    scale: f64,
    clipped: Option<((f64, f64), (f64, f64))>,
    markers: &[usize],
    mut emit: impl FnMut(PatternPart),
) {
    let length = (b.0 - a.0).hypot(b.1 - a.1);
    let Some((start, end)) = clipped else {
        return;
    };
    if !(length > 0.0 && length.is_finite()) {
        emit(PatternPart::Dash(start, end));
        return;
    }
    let distance_to = |p: (f64, f64)| (p.0 - a.0).hypot(p.1 - a.1).min(length);
    let (seen_from, seen_to) = (distance_to(start), distance_to(end));
    let (seen_from, seen_to) = (seen_from.min(seen_to), seen_from.max(seen_to));
    let point = |d: f64| interpolate(a, b, d / length);
    // This segment's stretch of the curve, from `from` to `to`, local.
    let mut solid = |from: f64, to: f64| {
        let (from, to) = (from.max(seen_from), to.min(seen_to));
        if to > from {
            emit(PatternPart::Dash(point(from), point(to)));
        }
    };
    // In order along the segment: the first dash's growth, the pattern,
    // the last dash's.
    let (lead, stop) = (fit.lead - at, fit.stop - at);
    solid(0.0, lead.min(length));
    let (from, to) = (lead.max(0.0), stop.min(length));
    let (shown_from, shown_to) = (from.max(seen_from), to.min(seen_to));
    if shown_to > shown_from {
        let mut phase = fit.phase + (from - lead);
        split_segment_with_markers(
            point(from),
            point(to),
            pattern,
            scale,
            &mut phase,
            Some((point(shown_from), point(shown_to))),
            markers,
            &mut emit,
        );
    }
    let mut solid = |from: f64, to: f64| {
        let (from, to) = (from.max(seen_from), to.min(seen_to));
        if to > from {
            emit(PatternPart::Dash(point(from), point(to)));
        }
    };
    solid(stop.max(0.0), length);
}

/// Whether two points are one, rounding aside.
fn touching(p: (f64, f64), q: (f64, f64)) -> bool {
    let size = 1.0 + p.0.abs().max(p.1.abs());
    (p.0 - q.0).abs() <= 1e-9 * size && (p.1 - q.1).abs() <= 1e-9 * size
}

fn interpolate(a: (f64, f64), b: (f64, f64), t: f64) -> (f64, f64) {
    (a.0 + (b.0 - a.0) * t, a.1 + (b.1 - a.1) * t)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_pattern_under_two_pixels_is_too_fine() {
        // 1.5 units at one pixel per unit: too fine; at two, 3 px: shown.
        assert!(too_fine(&[1.0, -0.5], 1.0));
        assert!(!too_fine(&[1.0, -0.5], 2.0));
        assert!(!too_fine(&[1.0, -1.0], 1.0), "exactly two pixels shows");
        assert!(too_fine(&[0.0], 100.0), "no length");
        assert!(too_fine(&[1.0, -1.0], f64::NAN));
    }

    fn triangle_glyph() -> ComplexGlyph {
        ComplexGlyph {
            linetype: "GAS".to_owned(),
            segment_index: 0,
            scale: 0.5,
            rotation: 0.0,
            rotation_mode: GlyphRotationMode::Relative,
            offset: [2.0, 1.0],
            paths: vec![vec![(0.0, 0.0), (1.0, 0.0), (0.5, 1.0), (0.0, 0.0)]],
        }
    }

    #[test]
    fn repeats_dashes_gaps_and_dots_and_carries_phase_between_segments() {
        let mut parts = Vec::new();
        let mut phase = 0.0;
        split_segment(
            (0.0, 0.0),
            (5.0, 0.0),
            &[2.0, -2.0],
            1.0,
            &mut phase,
            Some(((0.0, 0.0), (5.0, 0.0))),
            |part| parts.push(part),
        );
        assert_eq!(
            parts,
            [
                PatternPart::Dash((0.0, 0.0), (2.0, 0.0)),
                PatternPart::Dash((4.0, 0.0), (5.0, 0.0))
            ]
        );

        let mut next = Vec::new();
        split_segment(
            (5.0, 0.0),
            (7.0, 0.0),
            &[2.0, -2.0],
            1.0,
            &mut phase,
            Some(((5.0, 0.0), (7.0, 0.0))),
            |part| next.push(part),
        );
        assert_eq!(next, [PatternPart::Dash((5.0, 0.0), (6.0, 0.0))]);
    }

    /// The dashes and dots `pattern` lays on a curve through `points`, its
    /// pieces drawn one after the other, as the renderers lay them.
    fn laid(points: &[(f64, f64)], pattern: &[f64]) -> Vec<PatternPart> {
        let length: f64 = points
            .windows(2)
            .map(|w| (w[1].0 - w[0].0).hypot(w[1].1 - w[0].1))
            .sum();
        let fit = fit(pattern, 1.0, length);
        let mut parts = Vec::new();
        let mut at = 0.0;
        for w in points.windows(2) {
            split_fitted(
                w[0],
                w[1],
                at,
                &fit,
                pattern,
                1.0,
                Some((w[0], w[1])),
                &[],
                |part| parts.push(part),
            );
            at += (w[1].0 - w[0].0).hypot(w[1].1 - w[0].1);
        }
        parts
    }

    fn dash(a: f64, b: f64) -> PatternPart {
        PatternPart::Dash((a, 0.0), (b, 0.0))
    }

    #[test]
    fn a_dashed_line_starts_and_ends_on_dashes_grown_alike() {
        // 23 = a dash of 5, two repetitions of 8, and 2 left over: each end
        // dash grows by 1.
        assert_eq!(
            laid(&[(0.0, 0.0), (23.0, 0.0)], &[5.0, -3.0]),
            [dash(0.0, 6.0), dash(9.0, 14.0), dash(17.0, 23.0)]
        );
        // 27: 6 left over, the next repetition 2 short: each end dash
        // shrinks by 1, the pattern one repetition more.
        assert_eq!(
            laid(&[(0.0, 0.0), (27.0, 0.0)], &[5.0, -3.0]),
            [
                dash(0.0, 4.0),
                dash(7.0, 12.0),
                dash(15.0, 20.0),
                dash(23.0, 27.0)
            ]
        );
        // Exactly whole: as the pattern is.
        assert_eq!(
            laid(&[(0.0, 0.0), (13.0, 0.0)], &[5.0, -3.0]),
            [dash(0.0, 5.0), dash(8.0, 13.0)]
        );
    }

    #[test]
    fn an_end_dash_never_shrinks_below_half_a_dash() {
        // [2, -8]: 19 is 2 + 10 + 7 left over; the next repetition is 3
        // short, nearer, but shrinking by 1.5 would leave half a unit of a
        // 2-unit dash: the ends grow by 3.5 instead.
        assert_eq!(
            laid(&[(0.0, 0.0), (19.0, 0.0)], &[2.0, -8.0]),
            [dash(0.0, 5.5), dash(13.5, 19.0)]
        );
    }

    #[test]
    fn a_curve_shorter_than_its_pattern_is_one_dash() {
        assert_eq!(
            laid(&[(0.0, 0.0), (4.0, 0.0)], &[5.0, -3.0]),
            [dash(0.0, 4.0)]
        );
        assert_eq!(
            laid(&[(0.0, 0.0), (7.0, 0.0)], &[5.0, -3.0]),
            [dash(0.0, 7.0)],
            "a dash and less than a repetition: whole"
        );
    }

    #[test]
    fn a_dotted_pattern_is_centered() {
        // Dots every 2 on 5: 1 left over, half a unit at each end.
        let dots: Vec<_> = laid(&[(0.0, 0.0), (5.0, 0.0)], &[0.0, -2.0]);
        assert_eq!(
            dots,
            [
                PatternPart::Dot((0.5, 0.0)),
                PatternPart::Dot((2.5, 0.0)),
                PatternPart::Dot((4.5, 0.0))
            ]
        );
    }

    #[test]
    fn a_curve_in_pieces_is_fitted_whole_its_dashes_running_on() {
        // An L of 10 and 13: one curve 23 long, as the line of 23 above;
        // the dash across the corner goes on, from 9 to 14.
        let parts = laid(&[(0.0, 0.0), (10.0, 0.0), (10.0, 13.0)], &[5.0, -3.0]);
        assert_eq!(
            parts,
            [
                dash(0.0, 6.0),
                dash(9.0, 10.0),
                PatternPart::Dash((10.0, 0.0), (10.0, 4.0)),
                PatternPart::Dash((10.0, 7.0), (10.0, 13.0))
            ]
        );
    }

    #[test]
    fn only_what_is_seen_is_laid_but_where_the_curve_says() {
        // The line of 23 seen from 7 to 20: its dashes there, unmoved.
        let fit = fit(&[5.0, -3.0], 1.0, 23.0);
        let mut parts = Vec::new();
        split_fitted(
            (0.0, 0.0),
            (23.0, 0.0),
            0.0,
            &fit,
            &[5.0, -3.0],
            1.0,
            Some(((7.0, 0.0), (20.0, 0.0))),
            &[],
            |part| parts.push(part),
        );
        assert_eq!(parts, [dash(9.0, 14.0), dash(17.0, 20.0)]);
    }

    #[test]
    fn dots_are_emitted_at_pattern_boundaries() {
        let mut dots = Vec::new();
        let mut phase = 0.0;
        split_segment(
            (0.0, 0.0),
            (5.0, 0.0),
            &[0.0, -2.0],
            1.0,
            &mut phase,
            Some(((0.0, 0.0), (5.0, 0.0))),
            |part| dots.push(part),
        );
        assert_eq!(
            dots,
            [
                PatternPart::Dot((0.0, 0.0)),
                PatternPart::Dot((2.0, 0.0)),
                PatternPart::Dot((4.0, 0.0))
            ]
        );
    }

    #[test]
    fn glyph_rotation_scale_and_offsets_transform_its_vector_strokes() {
        let segments = glyph_segments(&triangle_glyph(), (10.0, 0.0), 0.0, 2.0, false);
        assert_eq!(
            segments,
            [
                ((14.0, 2.0), (15.0, 2.0)),
                ((15.0, 2.0), (14.5, 3.0)),
                ((14.5, 3.0), (14.0, 2.0)),
            ]
        );
    }

    #[test]
    fn upright_glyphs_flip_when_the_path_runs_left() {
        let mut glyph = triangle_glyph();
        glyph.rotation_mode = GlyphRotationMode::Upright;
        glyph.scale = 1.0;
        glyph.offset = [0.0, 0.0];
        let segments = glyph_segments(&glyph, (0.0, 0.0), std::f64::consts::PI, 1.0, false);
        assert!(segments[0].1.0 > segments[0].0.0);
        assert_eq!(segments[0].0.1, 0.0);
    }
}
