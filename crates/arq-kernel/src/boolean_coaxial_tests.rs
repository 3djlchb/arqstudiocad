//! Tests of the booleans of spheres and tori with cylinders and cones on
//! their axis (ADR 0033 delivery 3.3; a submodule of `boolean_curved`):
//! drilled balls and rings, domes on drums, sectors, each volume exact.

use std::f64::consts::PI;

use arq_geometry::{Point3, Transform3, Vector3};

use crate::boolean::BooleanError;
use crate::brep::Body;

fn p(x: f64, y: f64, z: f64) -> Point3 {
    Point3::new(x, y, z).unwrap()
}

fn ball(c: (f64, f64, f64), r: f64) -> Body {
    Body::sphere(p(c.0, c.1, c.2), r).unwrap()
}

fn ring(c: (f64, f64, f64), big: f64, small: f64) -> Body {
    Body::torus(p(c.0, c.1, c.2), big, small).unwrap()
}

/// A cylinder round the vertical through `(x, y)`, from `z1` up to `z2`.
fn drum(x: f64, y: f64, radius: f64, z1: f64, z2: f64) -> Body {
    Body::cylinder(p(x, y, z1), radius, z2 - z1).unwrap()
}

fn cuboid(lo: (f64, f64, f64), hi: (f64, f64, f64)) -> Body {
    Body::cuboid(p(lo.0, lo.1, lo.2), p(hi.0, hi.1, hi.2)).unwrap()
}

fn volume(body: &Body) -> f64 {
    body.mass_properties().unwrap().volume
}

fn close(a: f64, b: f64) -> bool {
    (a - b).abs() <= 1e-9 * (1.0 + a.abs().max(b.abs()))
}

fn sphere_volume(r: f64) -> f64 {
    4.0 * PI * r * r * r / 3.0
}

/// The part of a ball of radius `r` within `a` of a line through its
/// center: (4π/3) (r³ − (r² − a²)^{3/2}).
fn bored(r: f64, a: f64) -> f64 {
    4.0 * PI / 3.0 * (r.powi(3) - (r * r - a * a).max(0.0).powf(1.5))
}

#[test]
fn a_ball_drilled_through_is_a_napkin_ring() {
    let b = ball((0.0, 0.0, 0.0), 2.0);
    let hole = drum(0.0, 0.0, 1.0, -3.0, 3.0);
    let left = b.difference(&hole).unwrap().unwrap();
    assert!(
        close(volume(&left), sphere_volume(2.0) - bored(2.0, 1.0)),
        "{}",
        volume(&left)
    );
    let core = b.intersection(&hole).unwrap().unwrap();
    assert!(close(volume(&core), bored(2.0, 1.0)), "{}", volume(&core));
    let both = b.union(&hole).unwrap();
    let want = sphere_volume(2.0) + PI * 6.0 - bored(2.0, 1.0);
    assert!(close(volume(&both), want), "{}", volume(&both));
}

#[test]
fn a_blind_hole_in_a_ball() {
    // From above down to the center: half the bored core.
    let b = ball((1.0, -2.0, 0.5), 2.0);
    let hole = drum(1.0, -2.0, 0.8, 0.5, 4.0);
    let left = b.difference(&hole).unwrap().unwrap();
    let want = sphere_volume(2.0) - bored(2.0, 0.8) / 2.0;
    assert!(close(volume(&left), want), "{}", volume(&left));
}

#[test]
fn a_short_drum_inside_a_ball_leaves_a_void() {
    let b = ball((0.0, 0.0, 0.0), 2.0);
    let plug = drum(0.0, 0.0, 0.5, -0.5, 0.5);
    let left = b.difference(&plug).unwrap().unwrap();
    let want = sphere_volume(2.0) - PI * 0.25;
    assert!(close(volume(&left), want), "{}", volume(&left));
    let kept = b.intersection(&plug).unwrap().unwrap();
    assert!(close(volume(&kept), PI * 0.25), "{}", volume(&kept));
}

#[test]
fn a_drum_wider_than_a_ball_holds_it() {
    let b = ball((0.0, 0.0, 0.0), 1.0);
    let wide = drum(0.0, 0.0, 1.5, -2.0, 2.0);
    let kept = b.intersection(&wide).unwrap().unwrap();
    assert!(
        close(volume(&kept), sphere_volume(1.0)),
        "{}",
        volume(&kept)
    );
    assert_eq!(b.difference(&wide).unwrap(), None);
}

#[test]
fn a_ball_through_both_ends_of_a_drum() {
    // The drum's ends cut the ball in caps; its side in two circles.
    let b = ball((0.0, 0.0, 0.0), 2.0);
    let d = drum(0.0, 0.0, 1.0, -1.0, 1.0);
    let both = b.union(&d).unwrap();
    assert!(
        close(volume(&both), sphere_volume(2.0)),
        "{}",
        volume(&both)
    );
    let short = drum(0.0, 0.0, 1.8, -1.0, 1.0);
    let kept = b.intersection(&short).unwrap().unwrap();
    // Within 1.8 of the axis and 1 of the middle: all the drum but its rims
    // beyond the ball, where z² > 4 − 1.8² = 0.76, π (z² − 0.76) across.
    let z0 = 0.76f64.sqrt();
    let f = |z: f64| PI * (z * z * z / 3.0 - 0.76 * z);
    let want = PI * 3.24 * 2.0 - 2.0 * (f(1.0) - f(z0));
    assert!(close(volume(&kept), want), "{} {}", volume(&kept), want);
}

#[test]
fn a_dome_on_a_drum_of_its_radius() {
    // A hemisphere standing on a cylinder: they touch along the equator.
    let dome = ball((0.0, 0.0, 0.0), 1.5)
        .intersection(&cuboid((-2.0, -2.0, 0.0), (2.0, 2.0, 2.0)))
        .unwrap()
        .unwrap();
    let d = drum(0.0, 0.0, 1.5, -3.0, 0.0);
    let both = dome.union(&d).unwrap();
    let want = sphere_volume(1.5) / 2.0 + PI * 2.25 * 3.0;
    assert!(close(volume(&both), want), "{}", volume(&both));
    assert_eq!(both.faces().len(), 3, "dome, side, floor");
    // A whole ball on the drum: the lower half buried in it.
    let b = ball((0.0, 0.0, 0.0), 1.5);
    let both = b.union(&d).unwrap();
    assert!(close(volume(&both), want), "{}", volume(&both));
    let kept = b.intersection(&d).unwrap().unwrap();
    assert!(
        close(volume(&kept), sphere_volume(1.5) / 2.0),
        "{}",
        volume(&kept)
    );
}

#[test]
fn a_ball_in_a_tube_of_its_size() {
    let b = ball((0.0, 0.0, 0.0), 1.0);
    let tube = drum(0.0, 0.0, 1.0, -2.0, 2.0);
    let kept = b.intersection(&tube).unwrap().unwrap();
    assert!(
        close(volume(&kept), sphere_volume(1.0)),
        "{}",
        volume(&kept)
    );
    let left = tube.difference(&b).unwrap().unwrap();
    assert!(
        close(volume(&left), PI * 4.0 - sphere_volume(1.0)),
        "{}",
        volume(&left)
    );
}

#[test]
fn a_cone_from_the_center_cuts_a_sector() {
    // Apex at the center, 45° to the axis, past the sphere: a sector,
    // (2π/3) r³ (1 − cos α).
    let b = ball((0.0, 0.0, 0.0), 2.0);
    let c = Body::cone(p(0.0, 0.0, 3.0), 3.0, 0.0, -3.0).unwrap();
    let sector = b.intersection(&c).unwrap().unwrap();
    let want = 2.0 * PI / 3.0 * 8.0 * (1.0 - (PI / 4.0).cos());
    assert!(close(volume(&sector), want), "{} {}", volume(&sector), want);
    let left = b.difference(&c).unwrap().unwrap();
    assert!(
        close(volume(&left), sphere_volume(2.0) - want),
        "{}",
        volume(&left)
    );
}

#[test]
fn a_conical_countersink_in_a_ball() {
    // A frustum on the axis through the top of the ball: its side cuts the
    // ball in one circle, its narrow end inside.
    let b = ball((0.0, 0.0, 0.0), 2.0);
    let c = Body::cone(p(0.0, 0.0, 1.0), 0.5, 1.5, 2.0).unwrap();
    let kept = b.intersection(&c).unwrap();
    let left = b.difference(&c).unwrap().unwrap();
    let vi = kept.map_or(0.0, |x| volume(&x));
    assert!(close(volume(&left) + vi, sphere_volume(2.0)));
    // The part inside: above z = 1 under the cone's side ρ = 0.5 + (z − 1)/2,
    // and the sphere ρ² = 4 − z²; they meet where (z/2)² + z² = 4 … at
    // ρ(z) = z/2: z = 4/√5.
    let zc = 4.0 / 5f64.sqrt();
    let cone_part = |z: f64| PI * (z * z * z / 12.0);
    let ball_part = |z: f64| PI * (4.0 * z - z * z * z / 3.0);
    let want = cone_part(zc) - cone_part(1.0) + ball_part(2.0) - ball_part(zc);
    assert!(close(vi, want), "{vi} {want}");
}

#[test]
fn a_ring_cut_by_a_drum_through_its_tube_center() {
    // The drum's side splits the tube along its center circle: the inner
    // half by Pappus, π² r² R − (4/3) π r³.
    let (big, small) = (2.0, 0.5);
    let r = ring((0.0, 0.0, 0.0), big, small);
    let d = drum(0.0, 0.0, big, -1.0, 1.0);
    let inner = r.intersection(&d).unwrap().unwrap();
    let half = PI * PI * small * small * big;
    let lens = 4.0 * PI * small.powi(3) / 3.0;
    assert!(close(volume(&inner), half - lens), "{}", volume(&inner));
    let outer = r.difference(&d).unwrap().unwrap();
    assert!(close(volume(&outer), half + lens), "{}", volume(&outer));
}

/// The part of a ring (tube center circle `big`, tube `small`) within `a`
/// of its axis and between heights −b and b: 2π ∫∫ ρ over its section.
fn ring_core(big: f64, small: f64, a: f64, b: f64) -> f64 {
    // Simpson's rule on a fine grid, the integrand smooth in z.
    let n = 20_000;
    let h = 2.0 * b / n as f64;
    let g = |z: f64| {
        let w = (small * small - z * z).max(0.0).sqrt();
        let (lo, hi) = (big - w, (big + w).min(a));
        if hi <= lo {
            0.0
        } else {
            (hi * hi - lo * lo) / 2.0
        }
    };
    let mut sum = g(-b) + g(b);
    for i in 1..n {
        let z = -b + i as f64 * h;
        sum += g(z) * if i % 2 == 1 { 4.0 } else { 2.0 };
    }
    2.0 * PI * sum * h / 3.0
}

#[test]
fn a_ring_cut_by_a_short_drum() {
    let (big, small) = (2.0, 0.5);
    let r = ring((0.0, 0.0, 0.0), big, small);
    let d = drum(0.0, 0.0, 2.2, -0.3, 0.3);
    let kept = r.intersection(&d).unwrap().unwrap();
    let want = ring_core(big, small, 2.2, 0.3);
    assert!(
        (volume(&kept) - want).abs() <= 1e-7 * want,
        "{} {}",
        volume(&kept),
        want
    );
}

#[test]
fn a_ring_on_a_post_through_its_hole() {
    // A post narrower than the hole misses the ring; one wider bites it.
    let r = ring((0.0, 0.0, 0.0), 2.0, 0.5);
    let post = drum(0.0, 0.0, 1.0, -3.0, 3.0);
    let both = r.union(&post).unwrap();
    let ring_v = 2.0 * PI * PI * 2.0 * 0.25;
    assert!(close(volume(&both), ring_v + PI * 6.0), "{}", volume(&both));
    let wide = drum(0.0, 0.0, 1.7, -3.0, 3.0);
    let bite = r.intersection(&wide).unwrap().unwrap();
    let want = ring_core(2.0, 0.5, 1.7, 0.5);
    assert!(
        (volume(&bite) - want).abs() <= 1e-7 * want,
        "{} {}",
        volume(&bite),
        want
    );
}

#[test]
fn a_ring_in_a_drum_touching_its_side() {
    let r = ring((0.0, 0.0, 0.0), 2.0, 0.5);
    let d = drum(0.0, 0.0, 2.5, -1.0, 1.0);
    let kept = r.intersection(&d).unwrap().unwrap();
    let ring_v = 2.0 * PI * PI * 2.0 * 0.25;
    assert!(close(volume(&kept), ring_v), "{}", volume(&kept));
}

#[test]
fn a_ring_on_a_cone_round_its_axis() {
    // A ring resting on a cone; the volumes add up.
    let r = ring((0.0, 0.0, 1.0), 2.0, 0.5);
    let c = Body::cone(p(0.0, 0.0, -1.0), 4.0, 0.0, 4.0).unwrap();
    let vi = r.intersection(&c).unwrap().map_or(0.0, |x| volume(&x));
    let vu = volume(&r.union(&c).unwrap());
    let vd = r.difference(&c).unwrap().map_or(0.0, |x| volume(&x));
    let (va, vb) = (2.0 * PI * PI * 2.0 * 0.25, PI * 16.0 * 4.0 / 3.0);
    assert!(vi > 0.0 && vi < va);
    assert!(close(vu, va + vb - vi), "{vu}");
    assert!(close(vd, va - vi), "{vd}");
}

#[test]
fn a_round_solid_turned_with_its_drum() {
    // A drilled ball on an axis not along z.
    let t = Transform3::rotation(Vector3::new(1.0, 2.0, 0.5).unwrap(), 0.7)
        .unwrap()
        .then(Transform3::translation(
            Vector3::new(3.0, -1.0, 2.0).unwrap(),
        ));
    let b = ball((0.0, 0.0, 0.0), 2.0).transformed(t, 1.0).unwrap();
    let hole = drum(0.0, 0.0, 1.0, -3.0, 3.0).transformed(t, 1.0).unwrap();
    let left = b.difference(&hole).unwrap().unwrap();
    assert!(
        close(volume(&left), sphere_volume(2.0) - bored(2.0, 1.0)),
        "{}",
        volume(&left)
    );
}

#[test]
fn off_its_axis_a_drum_is_refused_until_delivery_4() {
    let b = ball((0.0, 0.0, 0.0), 2.0);
    let d = drum(0.5, 0.0, 0.5, -3.0, 3.0);
    assert!(matches!(b.union(&d), Err(BooleanError::Curved)));
    let r = ring((0.0, 0.0, 0.0), 2.0, 0.5);
    let tilted = Body::cylinder(p(0.0, 0.0, -1.0), 1.0, 2.0)
        .unwrap()
        .transformed(
            Transform3::rotation(Vector3::new(1.0, 0.0, 0.0).unwrap(), 0.3).unwrap(),
            1.0,
        )
        .unwrap();
    assert!(matches!(r.union(&tilted), Err(BooleanError::Curved)));
}

/// A small generator of numbers, the same on every run.
struct Lcg(u64);

impl Lcg {
    fn next(&mut self) -> f64 {
        self.0 = self
            .0
            .wrapping_mul(6_364_136_223_846_793_005)
            .wrapping_add(1_442_695_040_888_963_407);
        (self.0 >> 11) as f64 / (1u64 << 53) as f64
    }

    fn range(&mut self, lo: f64, hi: f64) -> f64 {
        lo + (hi - lo) * self.next()
    }
}

#[test]
fn the_volumes_add_up_for_round_solids_on_their_axis() {
    // Balls and rings with cylinders and cones on their axis, of random
    // radii and heights, crossing them, holding them, missing them, now and
    // then touching them; every fourth case turned off the vertical
    // together.
    let mut rng = Lcg(20_261_210);
    for case in 0..40 {
        // The radii a cone takes: about the ball's, or about the ring's
        // tube.
        let (a, lo, hi) = if case % 2 == 0 {
            let r = rng.range(1.0, 2.0);
            (ball((0.0, 0.0, rng.range(-0.5, 0.5)), r), 0.2, r + 0.6)
        } else {
            let (big, small) = (rng.range(1.5, 2.5), rng.range(0.3, 0.8));
            let a = ring((0.0, 0.0, rng.range(-0.3, 0.3)), big, small);
            (a, big - small - 0.3, big + small + 0.3)
        };
        let z1 = rng.range(-2.5, 0.5);
        let height = rng.range(0.4, 3.0);
        let (base, top) = (rng.range(lo, hi), rng.range(0.0, hi));
        let b = if case % 3 == 0 {
            Body::cylinder(p(0.0, 0.0, z1), base, height).unwrap()
        } else {
            Body::cone(p(0.0, 0.0, z1), base, top, height).unwrap()
        };
        let (a, b) = if case % 4 == 1 {
            let t = Transform3::rotation(Vector3::new(0.3, -1.0, 0.6).unwrap(), 1.1)
                .unwrap()
                .then(Transform3::translation(
                    Vector3::new(5.0, 2.0, -3.0).unwrap(),
                ));
            (
                a.transformed(t, 1.0).unwrap(),
                b.transformed(t, 1.0).unwrap(),
            )
        } else {
            (a, b)
        };
        let (va, vb) = (volume(&a), volume(&b));
        let vi = a
            .intersection(&b)
            .unwrap_or_else(|e| panic!("case {case}: intersection: {e}"))
            .map_or(0.0, |x| volume(&x));
        let union = a
            .union(&b)
            .unwrap_or_else(|e| panic!("case {case}: union: {e}"));
        let vr = a
            .difference(&b)
            .unwrap_or_else(|e| panic!("case {case}: difference: {e}"))
            .map_or(0.0, |x| volume(&x));
        let vs = b
            .difference(&a)
            .unwrap_or_else(|e| panic!("case {case}: other difference: {e}"))
            .map_or(0.0, |x| volume(&x));
        let near = |x: f64, y: f64| (x - y).abs() <= 1e-8 * (va + vb);
        assert!(
            near(volume(&union), va + vb - vi),
            "case {case}: union {} {}",
            volume(&union),
            va + vb - vi
        );
        assert!(
            near(vr, va - vi),
            "case {case}: difference {vr} {}",
            va - vi
        );
        assert!(
            near(vs, vb - vi),
            "case {case}: other difference {vs} {}",
            vb - vi
        );
    }
}

#[test]
fn half_a_ring_in_a_drum_touching_its_rim() {
    // The ring's upper half on a drum as wide as the ring: they touch along
    // the ring's outer circle, the drum's top under its flat face.
    let half = ring((0.0, 0.0, 0.0), 2.0, 0.5)
        .intersection(&cuboid((-3.0, -3.0, 0.0), (3.0, 3.0, 1.0)))
        .unwrap()
        .unwrap();
    let d = drum(0.0, 0.0, 2.5, -1.0, 0.0);
    let both = half.union(&d).unwrap();
    let want = PI * PI * 2.0 * 0.25 + PI * 6.25;
    assert!(close(volume(&both), want), "{}", volume(&both));
}

#[test]
fn a_scoop_in_a_cone_touching_it_all_round() {
    // A cone of 30° to its axis from z = −2 touches the unit ball round
    // z = −1/2, and holds all of it below its top at z = 0.
    let b = ball((0.0, 0.0, 0.0), 1.0);
    let c = Body::cone(p(0.0, 0.0, 0.0), 2.0 / 3f64.sqrt(), 0.0, -2.0).unwrap();
    let kept = b.intersection(&c).unwrap().unwrap();
    assert!(
        close(volume(&kept), sphere_volume(1.0) / 2.0),
        "{}",
        volume(&kept)
    );
    let cone_v = PI * 4.0 / 3.0 * 2.0 / 3.0;
    let both = b.union(&c).unwrap();
    assert!(
        close(volume(&both), cone_v + sphere_volume(1.0) / 2.0),
        "{}",
        volume(&both)
    );
}
