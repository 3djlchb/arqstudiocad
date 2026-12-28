//! What survives writing a drawing and reading it again (ADR 0017 D4's
//! `validate_roundtrip`, D5.2). Saving checks the file it wrote with it
//! before replacing anything, and the round-trip corpus uses the same rule.

use std::collections::{BTreeMap, BTreeSet};

use arq_geometry::{Bounds2, Geometry2, Tolerance};

use crate::document::Document;
use crate::entity::{Color, Entity, PlanGeometry};
use crate::layers::Layer;
use crate::layouts::Space;

/// Differences listed at most; the rest are counted.
const MAX_DIFFERENCES: usize = 10;

impl Document {
    /// Where `written`, this drawing as read back from a file, differs from
    /// it: an empty list when nothing the platform shows was lost.
    ///
    /// Allowed, as no loss: geometry within the contract's tolerance (DXF
    /// stores angles in degrees; a box within it relative to its size, so a
    /// ray's far-out box survives a direction rounded in the last place); a
    /// linetype name in other capitals (names ignore case: an R12 drawing's
    /// `CONTINUOUS` is `Continuous` in DWG); before AutoCAD 2004 (AC1018),
    /// which has no true color, RGB as an ACI index; before AutoCAD 2000
    /// (AC1015), which cannot keep lineweights or mark a layer not plotted,
    /// and before AutoCAD 2004 (AC1018), which cannot keep transparency,
    /// those values are ignored. The older of the two drawings' versions
    /// decides.
    pub fn validate_roundtrip(&self, written: &Document) -> Vec<String> {
        let version = self.version_code().min(written.version_code());
        let rules = Rules {
            true_color: version.as_str() >= "AC1018",
            lineweight: version.as_str() >= "AC1015",
            transparency: version.as_str() >= "AC1018",
            plot_flag: version.as_str() >= "AC1015",
        };
        let mut differences = Vec::new();
        // Uncounted: how many objects each layer has is not compared, and
        // counting them walks the whole drawing.
        let (current, back) = (
            self.current_layer_uncounted().id(),
            written.current_layer_uncounted().id(),
        );
        if current != back {
            differences.push(format!("current layer {current} became {back}"));
        }
        // The model, then the paper of each layout.
        let papers = self.layouts().into_iter().map(|l| Space::Layout(l.id));
        for space in std::iter::once(Space::Model).chain(papers) {
            compare(
                &sorted(self.entities_of(space)),
                &sorted(written.entities_of(space)),
                "entities",
                Entity::id,
                |a, b| {
                    rules.same_entity(a, b, || {
                        self.same_body(written, a.id()) || self.same_fit_spline(written, a.id())
                    })
                },
                &mut differences,
            );
        }
        compare(
            &self.layers_uncounted(),
            &written.layers_uncounted(),
            "layers",
            Layer::id,
            |a, b| rules.same_layer(a, b),
            &mut differences,
        );
        self.compare_xrefs(written, &mut differences);
        self.compare_table_style_maps(written, &mut differences);
        self.compare_block_data(written, &mut differences);
        self.compare_value_lists(written, &mut differences);
        if version.as_str() >= "AC1015" {
            self.compare_scale_lists(written, &mut differences);
            self.compare_annotating(written, &mut differences);
        }
        if differences.len() > MAX_DIFFERENCES {
            let more = differences.len() - MAX_DIFFERENCES;
            differences.truncate(MAX_DIFFERENCES);
            differences.push(format!("and {more} more"));
        }
        differences
    }
}

/// Reference metadata is independent of visible geometry and inventory counts.
/// In particular, accepting count losses must never accept a changed unload state.
impl Document {
    fn compare_xrefs(&self, written: &Document, differences: &mut Vec<String>) {
        let references = |doc: &Document| {
            doc.cad()
                .block_records
                .iter()
                .filter(|b| {
                    b.flags.is_xref
                        || b.flags.is_xref_overlay
                        || b.flags.is_xref_unloaded
                        || !b.xref_path.is_empty()
                })
                .map(|b| {
                    (
                        b.name.to_uppercase(),
                        (
                            b.xref_path.clone(),
                            b.flags.is_xref,
                            b.flags.is_xref_overlay,
                            b.flags.is_xref_unloaded,
                        ),
                    )
                })
                .collect::<BTreeMap<_, _>>()
        };
        let expected = references(self);
        let found = references(written);
        for name in expected.keys().chain(found.keys()).collect::<BTreeSet<_>>() {
            if expected.get(name) != found.get(name) {
                differences.push(format!(
                    "Xref {name} metadata changed: was {:?}, now {:?}",
                    expected.get(name),
                    found.get(name)
                ));
            }
        }
        // Compare every stored instance, including instances inside blocks.
        let instances = |doc: &Document| {
            doc.cad()
                .entities()
                .filter_map(|e| {
                    let acadrust::EntityType::Insert(i) = e else {
                        return None;
                    };
                    let name = i.block_name.to_uppercase();
                    if !expected.contains_key(&name) && !found.contains_key(&name) {
                        return None;
                    }
                    Some((
                        e.common().handle,
                        (
                            name,
                            e.common().owner_handle,
                            [
                                i.insert_point.x,
                                i.insert_point.y,
                                i.insert_point.z,
                                i.x_scale(),
                                i.y_scale(),
                                i.z_scale(),
                                i.rotation,
                                i.normal.x,
                                i.normal.y,
                                i.normal.z,
                                f64::from(i.row_count),
                                f64::from(i.column_count),
                                i.row_spacing,
                                i.column_spacing,
                            ],
                        ),
                    ))
                })
                .collect::<BTreeMap<_, _>>()
        };
        let (a, b) = (instances(self), instances(written));
        for id in a.keys().chain(b.keys()).collect::<BTreeSet<_>>() {
            let same = match (a.get(id), b.get(id)) {
                (Some((an, ao, av)), Some((bn, bo, bv))) => {
                    an == bn && ao == bo && av.iter().zip(bv).all(|(x, y)| near(*x, *y))
                }
                _ => false,
            };
            if !same {
                differences.push(format!("Xref INSERT {id:?} placement or ownership changed"));
            }
        }
    }
}

fn sorted(mut entities: Vec<Entity>) -> Vec<Entity> {
    entities.sort_by_key(Entity::id);
    entities
}

/// Pairs `expected` and `found` by id and reports what is missing, added
/// or changed.
fn compare<T: std::fmt::Debug>(
    expected: &[T],
    found: &[T],
    what: &str,
    id: impl Fn(&T) -> u64,
    same: impl Fn(&T, &T) -> bool,
    differences: &mut Vec<String>,
) {
    if expected.len() != found.len() {
        differences.push(format!("{} {what} became {}", expected.len(), found.len()));
    }
    let by_id: BTreeMap<u64, &T> = found.iter().map(|b| (id(b), b)).collect();
    for a in expected {
        match by_id.get(&id(a)) {
            None => differences.push(format!("lost: {a:?}")),
            Some(b) if !same(a, b) => differences.push(format!("changed: was {a:?}, now {b:?}")),
            Some(_) => {}
        }
    }
    let ids: BTreeSet<u64> = expected.iter().map(&id).collect();
    for b in found {
        if !ids.contains(&id(b)) {
            differences.push(format!("added: {b:?}"));
        }
    }
}

struct Rules {
    true_color: bool,
    lineweight: bool,
    transparency: bool,
    plot_flag: bool,
}

impl Rules {
    fn color(&self, a: Color, b: Color) -> bool {
        a == b || (!self.true_color && matches!((a, b), (Color::Rgb { .. }, Color::Index(1..))))
    }

    /// `same_body` is asked only when the boxes differ: an ACIS body's box
    /// comes from a wireframe cache DXF does not keep, so its vertices
    /// decide.
    fn same_entity(&self, a: &Entity, b: &Entity, same_body: impl Fn() -> bool) -> bool {
        a.kind() == b.kind()
            && a.layer() == b.layer()
            && self.color(a.color(), b.color())
            && (option_eq(a.bounds(), b.bounds(), same_bounds) || same_body())
            && option_eq(a.plan(), b.plan(), same_plan)
    }

    fn same_layer(&self, a: &Layer, b: &Layer) -> bool {
        a.name() == b.name()
            && self.color(a.color(), b.color())
            && a.linetype().eq_ignore_ascii_case(b.linetype())
            && (!self.lineweight || a.lineweight() == b.lineweight())
            && (!self.transparency || a.transparency() == b.transparency())
            && a.is_visible() == b.is_visible()
            && a.is_frozen() == b.is_frozen()
            && a.is_locked() == b.is_locked()
            && (a.is_plottable() == b.is_plottable() || (!self.plot_flag && b.is_plottable()))
    }
}

impl Document {
    /// Whether entity `id` is an ACIS body here and in `written` with the
    /// same vertices, within the relative tolerance.
    fn same_body(&self, written: &Document, id: u64) -> bool {
        let body = |doc: &Document| {
            doc.cad()
                .get_entity(crate::translate::handle(id))
                .filter(|e| crate::acis::is_body(e))
                .and_then(crate::acis::vertices)
        };
        match (body(self), body(written)) {
            (Some(a), Some(b)) => {
                a.len() == b.len()
                    && a.iter()
                        .zip(&b)
                        .all(|(p, q)| p.iter().zip(q).all(|(x, y)| near(*x, *y)))
            }
            _ => false,
        }
    }
}

impl Document {
    /// Whether entity `id` is a spline of fit points alone here, as DWG
    /// keeps one, with the same fit data in `written`: degree, closing,
    /// knot parameterization, end tangents and fit points within the
    /// tolerance. Since AcadRust 0.6.9 (2026-12-06) DXF writes such a
    /// spline's control points and knots too, fitted the way AutoCAD fits
    /// it, as DXF readers need them; its box then comes from those control
    /// points instead of its fit points, though the curve is the same.
    fn same_fit_spline(&self, written: &Document, id: u64) -> bool {
        let spline = |doc: &Document| match doc.cad().get_entity(crate::translate::handle(id)) {
            Some(acadrust::EntityType::Spline(s)) => Some(s.clone()),
            _ => None,
        };
        let (Some(a), Some(b)) = (spline(self), spline(written)) else {
            return false;
        };
        let same_point = |p: &acadrust::types::Vector3, q: &acadrust::types::Vector3| {
            near(p.x, q.x) && near(p.y, q.y) && near(p.z, q.z)
        };
        a.control_points.is_empty()
            && !a.fit_points.is_empty()
            && a.degree == b.degree
            && a.flags.closed == b.flags.closed
            && a.knot_parameterization == b.knot_parameterization
            && same_point(&a.begin_tangent, &b.begin_tangent)
            && same_point(&a.end_tangent, &b.end_tangent)
            && a.fit_points.len() == b.fit_points.len()
            && a.fit_points
                .iter()
                .zip(&b.fit_points)
                .all(|(p, q)| same_point(p, q))
    }
}

fn tol() -> Tolerance {
    Tolerance::default()
}

/// Equal within the linear tolerance, relative to the value's size:
/// rounding grows with magnitude.
fn near(x: f64, y: f64) -> bool {
    (x - y).abs() <= tol().linear() * (1.0 + x.abs())
}

/// Same box, each coordinate within the relative tolerance. A ray or
/// construction line is boxed far out along its direction, so a direction
/// rewritten one unit in the last place moves its box by far more than
/// the absolute tolerance, though nothing changed.
fn same_bounds(a: Bounds2, b: Bounds2) -> bool {
    near(a.min().x(), b.min().x())
        && near(a.min().y(), b.min().y())
        && near(a.max().x(), b.max().x())
        && near(a.max().y(), b.max().y())
}

fn option_eq<T>(a: Option<T>, b: Option<T>, eq: impl Fn(T, T) -> bool) -> bool {
    match (a, b) {
        (Some(a), Some(b)) => eq(a, b),
        (None, None) => true,
        _ => false,
    }
}

/// Same curve: kind, ends, box and length within tolerance. For a circle the
/// box fixes center and radius; for an arc ends, box and length fix it. An
/// ellipse is compared by what it is made of, its center, major axis,
/// ratio and parameters: its length is an integral and its box needs
/// trigonometry, too dear for every save.
fn same_plan(a: PlanGeometry, b: PlanGeometry) -> bool {
    let (ga, gb) = (a.geometry(), b.geometry());
    if !near(a.elevation(), b.elevation()) {
        return false;
    }
    match (&ga, &gb) {
        (Geometry2::Ellipse(x), Geometry2::Ellipse(y)) => {
            let angle = |u: f64, v: f64| {
                let d = (u - v).rem_euclid(std::f64::consts::TAU);
                d.min(std::f64::consts::TAU - d) <= tol().angular()
            };
            x.center().approx_eq(y.center(), tol())
                && (x.center() + x.major_axis()).approx_eq(y.center() + y.major_axis(), tol())
                && near(x.ratio(), y.ratio())
                && near(x.sweep(), y.sweep())
                && (x.is_full() || angle(x.start_param(), y.start_param()))
        }
        // A spline by its data, as an ellipse: its box and length would be
        // computed for every spline saved (ADR 0043 D4).
        (Geometry2::Spline(x), Geometry2::Spline(y)) => {
            let all = |a: &[f64], b: &[f64]| {
                a.len() == b.len() && a.iter().zip(b).all(|(u, v)| near(*u, *v))
            };
            x.degree() == y.degree()
                && x.is_closed() == y.is_closed()
                && x.points().len() == y.points().len()
                && x.points()
                    .iter()
                    .zip(y.points())
                    .all(|(a, b)| a.approx_eq(*b, tol()))
                && all(x.knots(), y.knots())
                && all(x.weights(), y.weights())
        }
        _ => {
            ga.kind() == gb.kind()
                && option_eq(ga.start_point(), gb.start_point(), |x, y| {
                    x.approx_eq(y, tol())
                })
                && option_eq(ga.end_point(), gb.end_point(), |x, y| x.approx_eq(y, tol()))
                && ga.bounds().approx_eq(gb.bounds(), tol())
                && near(ga.length(), gb.length())
        }
    }
}

/// Fault injection for tests: the next save on this thread has its bytes
/// changed before they are written.
#[cfg(any(test, feature = "test-support"))]
pub(crate) mod fault {
    use std::cell::Cell;

    /// What a test does to the bytes about to be written.
    type Damage = fn(&mut Vec<u8>);

    std::thread_local! {
        static NEXT: Cell<Option<Damage>> = const { Cell::new(None) };
    }

    pub(crate) fn set(damage: Damage) {
        NEXT.set(Some(damage));
    }

    pub(crate) fn apply(bytes: &mut Vec<u8>) {
        if let Some(damage) = NEXT.take() {
            damage(bytes);
        }
    }
}

/// Test helpers for other crates (feature `test-support`).
#[cfg(feature = "test-support")]
impl Document {
    /// The next save on this thread has its bytes changed by `damage`
    /// before they are written, as a faulty disk or engine would.
    pub fn damage_next_save_for_tests(damage: fn(&mut Vec<u8>)) {
        fault::set(damage);
    }
}

#[cfg(test)]
#[path = "verify_tests.rs"]
mod tests;
