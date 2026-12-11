//! Tests of the booleans of tori with planes (ADR 0033 delivery 3.2; a
//! submodule of `boolean_curved`): a ring cut by flat-faced solids whose
//! planes lie across its axis or through it, each volume exact against the
//! ring's bands and sectors; planes at an angle refused.

use std::f64::consts::PI;

use arq_geometry::{Point3, Transform3, Vector3};

use crate::boolean::BooleanError;
use crate::brep::Body;

fn p(x: f64, y: f64, z: f64) -> Point3 {
    Point3::new(x, y, z).unwrap()
}

/// A ring round z through `c`, of radius `big` and tube `small`.
fn ring(c: (f64, f64, f64), big: f64, small: f64) -> Body {
    Body::torus(p(c.0, c.1, c.2), big, small).unwrap()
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

/// The whole ring's volume: 2π² R r².
fn whole(big: f64, small: f64) -> f64 {
    2.0 * PI * PI * big * small * small
}

/// The volume of the ring between heights `z1` and `z2` from its center:
/// each height's section is an annulus of area 4πR √(r² − z²).
fn band(big: f64, small: f64, z1: f64, z2: f64) -> f64 {
    let f = |z: f64| {
        let z = z.clamp(-small, small);
        (z * (small * small - z * z).sqrt() + small * small * (z / small).asin()) / 2.0
    };
    4.0 * PI * big * (f(z2) - f(z1))
}

fn turned(body: &Body, axis: (f64, f64, f64), angle: f64, by: (f64, f64, f64)) -> Body {
    let t = Transform3::rotation(Vector3::new(axis.0, axis.1, axis.2).unwrap(), angle)
        .unwrap()
        .then(Transform3::translation(
            Vector3::new(by.0, by.1, by.2).unwrap(),
        ));
    body.transformed(t, 1.0).unwrap()
}

#[test]
fn a_ring_halved_across_its_axis() {
    let r = ring((0.0, 0.0, 0.0), 2.0, 0.5);
    let half = r
        .intersection(&cuboid((-3.0, -3.0, 0.0), (3.0, 3.0, 1.0)))
        .unwrap()
        .unwrap();
    assert!(
        close(volume(&half), whole(2.0, 0.5) / 2.0),
        "{}",
        volume(&half)
    );
}

#[test]
fn a_ring_halved_through_its_axis() {
    let r = ring((0.0, 0.0, 0.0), 2.0, 0.5);
    let half = r
        .intersection(&cuboid((0.0, -3.0, -1.0), (3.0, 3.0, 1.0)))
        .unwrap()
        .unwrap();
    assert!(
        close(volume(&half), whole(2.0, 0.5) / 2.0),
        "{}",
        volume(&half)
    );
}

#[test]
fn a_quarter_of_a_ring() {
    let r = ring((0.0, 0.0, 0.0), 2.0, 0.5);
    let quarter = r
        .intersection(&cuboid((0.0, 0.0, -1.0), (3.0, 3.0, 1.0)))
        .unwrap()
        .unwrap();
    assert!(
        close(volume(&quarter), whole(2.0, 0.5) / 4.0),
        "{}",
        volume(&quarter)
    );
}

#[test]
fn a_band_of_a_ring_between_two_planes() {
    let r = ring((0.0, 0.0, 0.0), 2.0, 0.5);
    let kept = r
        .intersection(&cuboid((-3.0, -3.0, -0.2), (3.0, 3.0, 0.3)))
        .unwrap()
        .unwrap();
    let want = band(2.0, 0.5, -0.2, 0.3);
    assert!(close(volume(&kept), want), "{} {want}", volume(&kept));
}

#[test]
fn a_ring_less_a_slab_is_two_rings_of_its_tube() {
    // The slab takes the tube's middle: its top and bottom are left, each
    // a ring of its own.
    let r = ring((0.0, 0.0, 0.0), 2.0, 0.5);
    let left = r
        .difference(&cuboid((-3.0, -3.0, -0.2), (3.0, 3.0, 0.3)))
        .unwrap()
        .unwrap();
    let want = whole(2.0, 0.5) - band(2.0, 0.5, -0.2, 0.3);
    assert!(close(volume(&left), want), "{} {want}", volume(&left));
    assert_eq!(left.lumps().len(), 2);
}

#[test]
fn a_ring_under_a_slab_keeps_its_lower_part() {
    let r = ring((1.0, -2.0, 0.5), 2.0, 0.5);
    let left = r
        .difference(&cuboid((-3.0, -5.0, 0.7), (5.0, 1.0, 2.0)))
        .unwrap()
        .unwrap();
    let want = whole(2.0, 0.5) - band(2.0, 0.5, 0.2, 0.5);
    assert!(close(volume(&left), want), "{} {want}", volume(&left));
}

#[test]
fn a_ring_and_a_box_through_its_tube_united() {
    let r = ring((0.0, 0.0, 0.0), 2.0, 0.5);
    let b = cuboid((-3.0, -3.0, 0.2), (3.0, 3.0, 1.0));
    let both = r.union(&b).unwrap();
    let want = whole(2.0, 0.5) + 36.0 * 0.8 - band(2.0, 0.5, 0.2, 0.5);
    assert!(close(volume(&both), want), "{} {want}", volume(&both));
}

#[test]
fn a_box_less_a_ring_in_it_holds_a_ring_shaped_void() {
    let b = cuboid((-3.0, -3.0, -1.0), (3.0, 3.0, 1.0));
    let r = ring((0.0, 0.0, 0.0), 2.0, 0.5);
    let left = b.difference(&r).unwrap().unwrap();
    let want = 72.0 - whole(2.0, 0.5);
    assert!(close(volume(&left), want), "{} {want}", volume(&left));
    assert_eq!(left.lumps().len(), 1);
}

#[test]
fn a_box_less_half_a_ring_has_a_groove() {
    // The ring's upper half in the box's top: a half-round groove.
    let b = cuboid((-3.0, -3.0, -1.0), (3.0, 3.0, 0.0));
    let r = ring((0.0, 0.0, 0.0), 2.0, 0.5);
    let left = b.difference(&r).unwrap().unwrap();
    let want = 36.0 - whole(2.0, 0.5) / 2.0;
    assert!(close(volume(&left), want), "{} {want}", volume(&left));
}

#[test]
fn half_a_ring_cut_again_across_is_a_quarter() {
    // The torus's face read with edges of its own: circles round its tube.
    let r = ring((0.0, 0.0, 0.0), 2.0, 0.5);
    let half = r
        .intersection(&cuboid((0.0, -3.0, -1.0), (3.0, 3.0, 1.0)))
        .unwrap()
        .unwrap();
    let quarter = half
        .intersection(&cuboid((-3.0, -3.0, 0.0), (3.0, 3.0, 1.0)))
        .unwrap()
        .unwrap();
    assert!(
        close(volume(&quarter), whole(2.0, 0.5) / 4.0),
        "{}",
        volume(&quarter)
    );
}

#[test]
fn a_grooved_box_halved_through_the_ring_s_axis() {
    // The groove's face, the torus turned inside out, read with edges.
    let b = cuboid((-3.0, -3.0, -1.0), (3.0, 3.0, 0.0));
    let r = ring((0.0, 0.0, 0.0), 2.0, 0.5);
    let grooved = b.difference(&r).unwrap().unwrap();
    let half = grooved
        .intersection(&cuboid((0.0, -4.0, -2.0), (4.0, 4.0, 1.0)))
        .unwrap()
        .unwrap();
    let want = (36.0 - whole(2.0, 0.5) / 2.0) / 2.0;
    assert!(close(volume(&half), want), "{} {want}", volume(&half));
}

#[test]
fn a_grooved_box_cut_by_a_turned_sector() {
    // Faces through the ring's axis at angles that are not symmetric about
    // the box: the groove's circles cut where its turned-over angles tell.
    // The square box is the same each quarter turn about the axis, so any
    // quarter sector holds a quarter of it.
    let b = cuboid((-3.0, -3.0, -1.0), (3.0, 3.0, 0.0));
    let r = ring((0.0, 0.0, 0.0), 2.0, 0.5);
    let grooved = b.difference(&r).unwrap().unwrap();
    let sector = turned(
        &cuboid((0.0, 0.0, -2.0), (5.0, 5.0, 1.0)),
        (0.0, 0.0, 1.0),
        0.4,
        (0.0, 0.0, 0.0),
    );
    let part = grooved.intersection(&sector).unwrap().unwrap();
    let want = 9.0 - whole(2.0, 0.5) / 8.0;
    assert!(close(volume(&part), want), "{} {want}", volume(&part));
}

#[test]
fn a_cube_in_a_ring_s_tube_leaves_a_void() {
    // The void's shell is found inside the ring by a ray crossing the
    // torus.
    let r = ring((0.0, 0.0, 0.0), 2.0, 0.5);
    let cube = cuboid((1.9, -0.1, -0.1), (2.1, 0.1, 0.1));
    let left = r.difference(&cube).unwrap().unwrap();
    let want = whole(2.0, 0.5) - 0.008;
    assert!(close(volume(&left), want), "{} {want}", volume(&left));
    assert_eq!(left.lumps().len(), 1);
}

#[test]
fn a_ring_apart_from_a_box() {
    let r = ring((0.0, 0.0, 0.0), 2.0, 0.5);
    let b = cuboid((4.0, 4.0, 4.0), (5.0, 5.0, 5.0));
    let both = r.union(&b).unwrap();
    assert!(close(volume(&both), whole(2.0, 0.5) + 1.0));
    assert_eq!(both.lumps().len(), 2);
    assert!(r.intersection(&b).unwrap().is_none());
    let same = r.difference(&b).unwrap().unwrap();
    assert!(close(volume(&same), whole(2.0, 0.5)));
}

#[test]
fn a_plane_at_an_angle_to_a_ring_is_refused() {
    // Its section is a quartic: delivery 4 (ADR 0033).
    let r = ring((0.0, 0.0, 0.0), 2.0, 0.5);
    let tilted = turned(
        &cuboid((-3.0, -3.0, 0.0), (3.0, 3.0, 1.0)),
        (1.0, 0.0, 0.0),
        0.3,
        (0.0, 0.0, 0.0),
    );
    assert!(matches!(r.intersection(&tilted), Err(BooleanError::Curved)));
}

#[test]
fn a_plane_along_the_axis_off_it_is_refused() {
    // A plane parallel to the axis but not through it: a spiric section.
    let r = ring((0.0, 0.0, 0.0), 2.0, 0.5);
    let b = cuboid((-3.0, 0.5, -1.0), (3.0, 3.0, 1.0));
    assert!(matches!(r.intersection(&b), Err(BooleanError::Curved)));
}

#[test]
fn a_ring_with_a_cylinder_off_its_axis_is_refused_until_delivery_4() {
    let r = ring((0.0, 0.0, 0.0), 2.0, 0.5);
    let c = Body::cylinder(p(2.0, 0.0, -1.0), 0.3, 2.0).unwrap();
    assert!(matches!(r.union(&c), Err(BooleanError::Curved)));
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
fn the_volumes_add_up_for_rings_and_sectors() {
    // Boxes with a corner on the ring's axis, turned about it and between
    // random heights: two faces through the axis, two across it, the others
    // beyond the ring. A quarter of the band between the heights is their
    // common part. Now and then a box misses the ring (every seventh, above
    // it) or holds its band whole (every fifth, its corner far off the axis
    // so its faces through the axis miss the ring).
    let mut rng = Lcg(20_261_206);
    let (big, small) = (2.0, 0.5);
    for case in 0..30 {
        let a = ring((0.0, 0.0, 0.0), big, small);
        let mut z1 = rng.range(-0.7, 0.5);
        let mut z2 = z1 + rng.range(0.1, 0.9);
        if case % 7 == 3 {
            (z1, z2) = (0.6, 1.2);
        }
        let around = case % 5 == 2;
        let (lo, hi) = if around { (-4.0, 4.0) } else { (0.0, 4.0) };
        let b = turned(
            &cuboid((lo, lo, z1), (hi, hi, z2)),
            (0.0, 0.0, 1.0),
            rng.range(0.0, 2.0 * PI),
            (0.0, 0.0, 0.0),
        );
        let va = whole(big, small);
        let vb = (hi - lo) * (hi - lo) * (z2 - z1);
        let share = if around { 1.0 } else { 0.25 };
        let want = band(big, small, z1, z2) * share;
        let vi = a
            .intersection(&b)
            .unwrap_or_else(|e| panic!("case {case}: intersection: {e}"))
            .map_or(0.0, |x| volume(&x));
        assert!(close(vi, want), "case {case}: {vi} {want}");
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
        assert!(close(volume(&union), va + vb - vi), "case {case}: union");
        assert!(close(vr, va - vi), "case {case}: difference");
        assert!(close(vs, vb - vi), "case {case}: other difference");
    }
}
