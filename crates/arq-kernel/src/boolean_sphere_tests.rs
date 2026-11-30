//! Tests of the booleans of spheres with planes (ADR 0033 delivery 3.1; a
//! submodule of `boolean_curved`): a sphere cut by flat-faced solids, each
//! volume exact against the sphere's caps and zones.

use std::f64::consts::PI;

use arq_geometry::Point3;

use crate::brep::Body;

fn p(x: f64, y: f64, z: f64) -> Point3 {
    Point3::new(x, y, z).unwrap()
}

fn ball(c: (f64, f64, f64), r: f64) -> Body {
    Body::sphere(p(c.0, c.1, c.2), r).unwrap()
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

/// The volume of the sphere of radius `r` between heights `z1` and `z2`
/// from its center: π [r² z − z³/3] from z1 to z2.
fn zone(r: f64, z1: f64, z2: f64) -> f64 {
    let f = |z: f64| r * r * z - z * z * z / 3.0;
    PI * (f(z2.min(r)) - f(z1.max(-r)))
}

#[test]
fn a_sphere_halved_by_a_box_is_a_hemisphere() {
    let s = ball((0.0, 0.0, 0.0), 1.0);
    let half = s
        .intersection(&cuboid((-2.0, -2.0, 0.0), (2.0, 2.0, 2.0)))
        .unwrap()
        .unwrap();
    assert!(close(volume(&half), 2.0 * PI / 3.0), "{}", volume(&half));
}

#[test]
fn a_dome_is_the_cap_a_box_keeps() {
    // A cap 0.5 high of a sphere of radius 1: π h² (3r − h) / 3.
    let s = ball((0.0, 0.0, 0.0), 1.0);
    let cap = s
        .intersection(&cuboid((-2.0, -2.0, 0.5), (2.0, 2.0, 2.0)))
        .unwrap()
        .unwrap();
    let h: f64 = 0.5;
    assert!(
        close(volume(&cap), PI * h * h * (3.0 - h) / 3.0),
        "{}",
        volume(&cap)
    );
}

#[test]
fn a_slab_through_a_sphere_keeps_its_zone() {
    let s = ball((1.0, 2.0, 3.0), 2.0);
    let slab = cuboid((-5.0, -5.0, 2.4), (5.0, 5.0, 3.9));
    let kept = s.intersection(&slab).unwrap().unwrap();
    assert!(
        close(volume(&kept), zone(2.0, -0.6, 0.9)),
        "{}",
        volume(&kept)
    );
    // Less the slab: two caps, one solid of two lumps.
    let left = s.difference(&slab).unwrap().unwrap();
    let whole = 4.0 * PI * 8.0 / 3.0;
    assert!(
        close(volume(&left), whole - zone(2.0, -0.6, 0.9)),
        "{}",
        volume(&left)
    );
}

#[test]
fn a_sphere_less_a_corner_box_keeps_seven_eighths() {
    let s = ball((0.0, 0.0, 0.0), 1.5);
    let rest = s
        .difference(&cuboid((0.0, 0.0, 0.0), (3.0, 3.0, 3.0)))
        .unwrap()
        .unwrap();
    let whole = 4.0 * PI * 1.5f64.powi(3) / 3.0;
    assert!(close(volume(&rest), whole * 7.0 / 8.0), "{}", volume(&rest));
    let corner = s
        .intersection(&cuboid((0.0, 0.0, 0.0), (3.0, 3.0, 3.0)))
        .unwrap()
        .unwrap();
    assert!(close(volume(&corner), whole / 8.0), "{}", volume(&corner));
}

#[test]
fn a_sphere_and_a_box_unite() {
    // The box's top at z = 0.5 through the sphere: the union is the box and
    // the cap above it.
    let s = ball((0.0, 0.0, 0.0), 1.0);
    let b = cuboid((-2.0, -2.0, -1.0), (2.0, 2.0, 0.5));
    let union = s.union(&b).unwrap();
    let h: f64 = 0.5;
    let cap = PI * h * h * (3.0 - h) / 3.0;
    assert!(
        close(volume(&union), 16.0 * 1.5 + cap),
        "{}",
        volume(&union)
    );
}

#[test]
fn a_sphere_inside_a_box_leaves_a_void() {
    let b = cuboid((-2.0, -2.0, -2.0), (2.0, 2.0, 2.0));
    let s = ball((0.5, 0.0, 0.0), 1.0);
    let hollow = b.difference(&s).unwrap().unwrap();
    assert!(
        close(volume(&hollow), 64.0 - 4.0 * PI / 3.0),
        "{}",
        volume(&hollow)
    );
    // And the sphere is what they share; their union the box.
    assert!(close(
        volume(&b.intersection(&s).unwrap().unwrap()),
        4.0 * PI / 3.0
    ));
    assert!(close(volume(&b.union(&s).unwrap()), 64.0));
}

#[test]
fn a_box_bored_into_a_sphere() {
    // A square shaft 0.6 wide through the sphere along z: its volume is the
    // sphere less the shaft's part inside it, which the intersection gives.
    let s = ball((0.0, 0.0, 0.0), 1.0);
    let shaft = cuboid((-0.3, -0.3, -2.0), (0.3, 0.3, 2.0));
    let inner = s.intersection(&shaft).unwrap().unwrap();
    let bored = s.difference(&shaft).unwrap().unwrap();
    assert!(close(volume(&inner) + volume(&bored), 4.0 * PI / 3.0));
    assert!(volume(&inner) > 0.6 * 0.6 * 1.8 && volume(&inner) < 0.6 * 0.6 * 2.0);
}
