//! Round-trip corpus (ADR 0011, D3.12): open → save → reopen, then edit →
//! save → reopen → undo, as DWG and as DXF, checking that everything the API
//! shows survives.
//!
//! Three sources:
//!
//! 1. drawings generated here, in every version the codec writes; runs with
//!    every `cargo test`;
//! 2. the codec's sample files, fetched with
//!    `uv run python tools/fetch_codec_samples.py`;
//!    `cargo test -p arq-core --test corpus -- --ignored codec`;
//! 3. real drawings named by `ARQ_CORPUS_DIR` (a folder, searched
//!    recursively, or one file), never committed; `cargo test -p arq-core --test corpus -- --ignored local`.
//!
//! `ARQ_AUTOCAD_DIR` names a folder of drawings AutoCAD saved, such as
//! Autodesk's own sample files, never committed; each must name AutoCAD as
//! its producer (ADR 0045 D4), with the same `local` filter.
//!
//! The last two fail when their folder is missing or empty: a check that
//! inspects nothing is a failure (contract §12).
//!
//! Besides, each editing operation alone (move, rotate, scale, mirror,
//! copy, array, explode, color, layer, linetype, linetype scale, match
//! properties) is applied to everything a freshly opened drawing holds,
//! as read, then saved and read back as DWG and DXF, and undone: on a
//! generated drawing read back from DWG with every `cargo test`, on the
//! codec samples (`codec`) and on `ARQ_CORPUS_DIR` (`local`).

use std::fmt::Write as _;
use std::panic::{AssertUnwindSafe, catch_unwind};
use std::path::{Path, PathBuf};

use arq_core::{
    CadDocument, Color, Document, Entity, EntityId, Layer, LayerId, MatchSettings, Shape,
};
use arq_geometry::{Line, Point2, Tolerance, Vector2};

/// DXF versions the codec writes; DWG starts at R13 (AC1012).
const VERSIONS: [&str; 9] = [
    "AC1009", "AC1012", "AC1014", "AC1015", "AC1018", "AC1021", "AC1024", "AC1027", "AC1032",
];

fn p(x: f64, y: f64) -> Point2 {
    Point2::new(x, y).expect("finite")
}

/// Everything the API shows of a drawing, entities sorted by id.
#[derive(Debug, PartialEq)]
struct Observed {
    entities: Vec<Entity>,
    layers: Vec<Layer>,
    current: LayerId,
}

fn observe(doc: &Document) -> Observed {
    let mut entities = doc.entities();
    entities.sort_by_key(Entity::id);
    Observed {
        entities,
        layers: doc.layers(),
        current: doc.current_layer().id(),
    }
}

/// Saves a copy of `cad` as `<stem>.<ext>` and reads it back.
fn save_and_reopen(
    cad: &CadDocument,
    dir: &Path,
    stem: &str,
    ext: &str,
) -> Result<Vec<String>, String> {
    let path = dir.join(format!("{stem}.{ext}"));
    // Losses of what the platform does not show (a format or version that
    // cannot keep some objects) stop a save until the user accepts them
    // (ADR 0017 D5.3); here they are accepted, as the user could, and
    // what the platform shows is checked.
    cad.snapshot()
        .save_accepting(&path, |_| true)
        .map_err(|e| format!("save as {ext}: {e}"))?;
    let back = CadDocument::open(&path).map_err(|e| format!("reopen {ext}: {e}"))?;
    if let Some(recovery) = back.document().recovery() {
        return Err(format!(
            "reopen {ext}: read as damaged: {:?}",
            recovery.problems()
        ));
    }
    model_in_step(back.document(), &format!("reopened {ext}"))?;
    // Saving checked this already (ADR 0017 D5.2); checked again here, the
    // reopened file must hold the drawing.
    Ok(cad.document().validate_roundtrip(back.document()))
}

/// The own model and the engine describe the same drawing (ADR 0018 D2).
fn model_in_step(doc: &Document, when: &str) -> Result<(), String> {
    let problems = doc.check_model();
    if problems.is_empty() {
        return Ok(());
    }
    Err(format!("own model out of step {when}: {problems:?}"))
}

/// Every drawing is saved in both formats; an R12 one becomes 2018 as DWG.
fn formats(_version: &str) -> &'static [&'static str] {
    &["dwg", "dxf"]
}

/// The edits applied to every drawing: move what can be moved, erase one
/// entity, draw a line on a new layer with its own color.
fn edit(cad: &mut CadDocument) -> Result<(), String> {
    let doc = cad.document();
    let locked = |e: &Entity| doc.layer_by_name(e.layer()).is_some_and(|l| l.is_locked());
    let entities: Vec<Entity> = doc.entities().into_iter().filter(|e| !locked(e)).collect();
    // Blocks and polylines move as a whole too (ADR 0016, D1).
    let movable: Vec<EntityId> = entities
        .iter()
        .filter(|e| e.is_transformable())
        .map(Entity::id)
        .collect();
    // Prefer erasing a read-only entity: erasing must work on any type.
    let erase = entities
        .iter()
        .find(|e| !e.is_editable())
        .or_else(|| entities.first())
        .map(Entity::id);
    let mut layer_name = "ARQ-CORPUS".to_owned();
    while doc.layer_by_name(&layer_name).is_some() {
        layer_name.push('X');
    }

    let step =
        |r: arq_core::CadResult<_>, what: &str| r.map(|_| ()).map_err(|e| format!("{what}: {e}"));
    cad.begin_group("CORPUS");
    let movable_rest: Vec<EntityId> = movable
        .into_iter()
        .filter(|&id| Some(id) != erase)
        .collect();
    step(
        cad.move_entities(&movable_rest, Vector2::new(1.5, -2.25).expect("finite")),
        "move",
    )?;
    if let Some(id) = erase {
        step(cad.delete_entities(&[id]), "erase")?;
    }
    // Draw on a new current layer: the drawing's current layer may be
    // locked, and an entity cannot leave a locked layer.
    let (drawing_layer, _) = cad
        .create_layer(&layer_name)
        .map_err(|e| format!("create layer: {e}"))?;
    step(cad.set_current_layer(drawing_layer), "set current layer")?;
    let (layer, _) = cad
        .create_layer(&format!("{layer_name}-2"))
        .map_err(|e| format!("create layer: {e}"))?;
    let (line, _) = cad
        .add_line(p(-3.0, 7.0), p(12.5, 0.125))
        .map_err(|e| format!("draw: {e}"))?;
    step(cad.set_entity_layer(&[line], layer), "change layer")?;
    step(
        cad.set_entity_color(&[line], Color::Index(3)),
        "change color",
    )?;
    cad.end_group().map_err(|e| format!("end group: {e}"))?;
    Ok(())
}

/// The whole check for one drawing; returns the problems found.
fn round_trip(mut cad: CadDocument, dir: &Path) -> Vec<String> {
    let mut problems = Vec::new();
    let version = cad.document().version_code();
    let mut check_files = |cad: &CadDocument, stem: &str| {
        for ext in formats(&version) {
            match save_and_reopen(cad, dir, stem, ext) {
                Ok(differences) => problems.extend(
                    differences
                        .into_iter()
                        .map(|d| format!("{ext} {stem}: {d}")),
                ),
                Err(e) => problems.push(e),
            }
        }
    };
    let mut model_problems = Vec::new();
    if let Err(e) = model_in_step(cad.document(), "after opening") {
        model_problems.push(e);
    }
    let before = observe(cad.document());
    let opened = cad.document().snapshot();
    check_files(&cad, "as-opened");
    if let Err(e) = edit(&mut cad) {
        problems.push(format!("edit: {e}"));
        return problems;
    }
    if let Err(e) = model_in_step(cad.document(), "after editing") {
        model_problems.push(e);
    }
    check_files(&cad, "edited");
    // In memory nothing is converted: undo must restore exactly.
    match cad.undo() {
        Err(e) => problems.push(format!("undo: {e}")),
        Ok(_) => {
            let after = observe(cad.document());
            if after != before {
                let d = opened.validate_roundtrip(cad.document());
                problems.push(format!("undo: {d:?}"));
            }
        }
    }
    problems.extend(model_problems);
    problems
}

/// Runs `check` on each item, catching panics, and fails listing every
/// problem; prints one line per item.
fn run_all<T>(items: Vec<(String, T)>, check: impl Fn(T, &Path) -> Result<String, Vec<String>>) {
    assert!(
        !items.is_empty(),
        "the corpus is empty: nothing was checked"
    );
    let mut report = String::new();
    let mut failed = 0;
    for (name, item) in items {
        let dir = tempfile::tempdir().expect("temp dir");
        let outcome = catch_unwind(AssertUnwindSafe(|| check(item, dir.path())))
            .unwrap_or_else(|panic| Err(vec![format!("panic: {}", panic_message(&panic))]));
        match outcome {
            Ok(summary) => println!("ok    {name}  {summary}"),
            Err(problems) => {
                failed += 1;
                println!("FAIL  {name}");
                for p in &problems {
                    println!("      {p}");
                    let _ = writeln!(report, "{name}: {p}");
                }
            }
        }
    }
    assert!(failed == 0, "{failed} drawing(s) failed:\n{report}");
}

fn panic_message(panic: &Box<dyn std::any::Any + Send>) -> String {
    panic
        .downcast_ref::<&str>()
        .map(|s| (*s).to_owned())
        .or_else(|| panic.downcast_ref::<String>().cloned())
        .unwrap_or_else(|| "unknown".to_owned())
}

fn check_file(path: PathBuf, dir: &Path) -> Result<String, Vec<String>> {
    let cad = CadDocument::open(&path).map_err(|e| vec![format!("open: {e}")])?;
    let doc = cad.document();
    // The corpus holds intact drawings: none may read as damaged (ADR 0017 D5.1).
    if let Some(recovery) = doc.recovery() {
        return Err(vec![format!("read as damaged: {:?}", recovery.problems())]);
    }
    let model = doc.entities();
    let editable = model.iter().filter(|e| e.is_editable()).count();
    let transformable = model.iter().filter(|e| e.is_transformable()).count();
    let mut kinds: Vec<(&str, usize)> = Vec::new();
    for e in &model {
        match kinds.iter_mut().find(|(k, _)| *k == e.kind()) {
            Some((_, n)) => *n += 1,
            None => kinds.push((e.kind(), 1)),
        }
    }
    kinds.sort_by(|a, b| b.1.cmp(&a.1).then(a.0.cmp(b.0)));
    let kinds: Vec<String> = kinds.iter().map(|(k, n)| format!("{k} {n}")).collect();
    let (drawn, drawing_problems) = drawing_coverage(doc);
    let summary = format!(
        "{}  {} entities, {} in model space, {editable} editable, {transformable} transformable: {}
      {drawn}",
        doc.version_code(),
        doc.entity_count(),
        model.len(),
        kinds.join(", ")
    );
    let mut problems = drawing_problems;
    problems.extend(whole_transform_problems(&path));
    problems.extend(round_trip(cad, dir));
    if problems.is_empty() {
        Ok(summary)
    } else {
        Err(problems)
    }
}

/// Points along everything drawn for `id`, as the drawing primitives give
/// them: ends and middles of lines and arcs, and circles' centers (a
/// rotated circle is the same circle, sampled from a new east point; the
/// rotation and move checked here keep radii).
fn drawn_points(doc: &Document, id: EntityId) -> Vec<Point2> {
    let mut points = Vec::new();
    for item in doc.drawing(id).unwrap_or_default() {
        let g = match item.shape.curve() {
            Some(arq_geometry::Geometry2::Circle(c)) => {
                points.push(c.center());
                continue;
            }
            Some(g @ (arq_geometry::Geometry2::Line(_) | arq_geometry::Geometry2::Arc(_))) => g,
            _ => continue,
        };
        points.extend([0.0, 0.25, 0.5, 0.75, 1.0].map(|t| g.point_at(t)));
    }
    points
}

/// Rotates and moves every block and polyline of the drawing (ADR 0016,
/// D1) and checks each is drawn where the transformation puts it. ACIS
/// bodies are drawn again where they go, their lines sampled anew, so
/// `codec_solids_transformed_as_a_whole` checks them within a chord.
fn whole_transform_problems(path: &Path) -> Vec<String> {
    let Ok(mut cad) = CadDocument::open(path) else {
        return Vec::new(); // reported by the round trip
    };
    let Some(center) = cad.bounds().map(|b| b.center()) else {
        return Vec::new();
    };
    let doc = cad.document();
    let locked = |e: &Entity| doc.layer_by_name(e.layer()).is_some_and(|l| l.is_locked());
    let ids: Vec<EntityId> = doc
        .entities()
        .iter()
        .filter(|e| e.is_transformable() && !e.is_editable() && !locked(e))
        .filter(|e| !matches!(e.kind(), "3DSOLID" | "REGION" | "BODY" | "SURFACE"))
        .map(Entity::id)
        .collect();
    let t = arq_geometry::Transform2::rotation(center, 0.4)
        .expect("finite")
        .then(arq_geometry::Transform2::translation(
            Vector2::new(3.25, -1.5).expect("finite"),
        ));
    let expected: Vec<Vec<Point2>> = ids
        .iter()
        .map(|id| {
            drawn_points(doc, *id)
                .into_iter()
                .map(|q| t.apply_point(q))
                .collect()
        })
        .collect();
    if let Err(e) = cad
        .rotate_entities(&ids, center, 0.4)
        .and_then(|_| cad.move_entities(&ids, Vector2::new(3.25, -1.5).expect("finite")))
    {
        return vec![format!("transform blocks and polylines: {e}")];
    }
    let size = cad.bounds().map_or(1.0, |b| b.width().max(b.height()));
    let tol = Tolerance::new(1e-9 * (1.0 + size), 1e-9).expect("valid");
    let mut problems = Vec::new();
    for (id, want) in ids.iter().zip(expected) {
        // Every point where it should be, and nothing elsewhere. Not their
        // count: an ACIS body's edge seen end on is a line or a point by a
        // hair, so a block holding one may draw it either way once turned.
        let found = drawn_points(cad.document(), *id);
        let near = |p: &Point2, set: &[Point2]| set.iter().any(|q| q.approx_eq(*p, tol));
        let same = want.iter().all(|w| near(w, &found)) && found.iter().all(|f| near(f, &want));
        if !same {
            let kind = cad.document().entity(*id).map_or("?", |e| e.kind());
            problems.push(format!(
                "entity {id} ({kind}) is not drawn where it was moved"
            ));
        }
    }
    problems.truncate(20);
    problems
}

/// What the drawing primitives make of a drawing (ADR 0013, D5.2): a line
/// for the report, and a problem for every visible entity that draws nothing
/// although it has an extent.
/// Kinds always drawn as what they are, never as a placeholder box.
const DRAWN_WHOLE: [&str; 13] = [
    "LWPOLYLINE",
    "POLYLINE",
    "ELLIPSE",
    "SPLINE",
    "SOLID",
    "3DFACE",
    "HATCH",
    "MESH",
    "INSERT",
    "3DSOLID",
    "REGION",
    "BODY",
    "SURFACE",
];

fn drawing_coverage(doc: &Document) -> (String, Vec<String>) {
    // line, circle, arc, point, text, placeholder, fill, ellipse, spline,
    // hatch edge, solid hatch, pattern, gradient
    let mut shapes = [0usize; 13];
    let mut placeholder_kinds: Vec<&str> = Vec::new();
    let mut problems = Vec::new();
    for (id, items) in doc.drawing_all() {
        let entity = doc.entity(id).expect("drawn entities exist");
        let visible = doc
            .layer_by_name(entity.layer())
            .is_none_or(|l| l.is_visible() && !l.is_frozen());
        for item in &items {
            let slot = match &item.shape {
                Shape::Line(_) => 0,
                Shape::Circle(_) => 1,
                Shape::Arc(_) => 2,
                Shape::Point(_) | Shape::Marker(_) => 3,
                Shape::Text(_) => 4,
                Shape::Placeholder(_) => {
                    if !placeholder_kinds.contains(&entity.kind()) {
                        placeholder_kinds.push(entity.kind());
                    }
                    // Curves and faces the drawing breaks down itself, or
                    // with the codec's flatten, are never boxes; the 0.6.5
                    // upgrade once boxed them (ADR 0017's log).
                    if DRAWN_WHOLE.contains(&entity.kind()) {
                        problems.push(format!("entity {id} ({}) drawn as a box", entity.kind()));
                    }
                    5
                }
                // A wide polyline's band (ADR 0038).
                Shape::Triangle(_) => 6,
                // An ellipse in the plan (ADR 0040).
                Shape::Ellipse(_) => 7,
                Shape::Spline(_) => 8,
                // A hatch: its boundary, not drawn, and its area (ADR 0070).
                Shape::Edge(_) => 9,
                Shape::Fill(_) => 10,
                Shape::Pattern(_) => 11,
                Shape::Gradient(_) => 12,
            };
            shapes[slot] += 1;
            if matches!(item.color, Color::ByLayer | Color::ByBlock | Color::None) {
                problems.push(format!("entity {id} ({}): unresolved color", entity.kind()));
            }
        }
        let nothing_to_draw = matches!(entity.kind(), "VIEWPORT" | "XLINE" | "RAY");
        if items.is_empty() && visible && !nothing_to_draw && entity.bounds().is_some() {
            problems.push(format!("entity {id} ({}) draws nothing", entity.kind()));
        }
    }
    let [
        l,
        c,
        a,
        pt,
        t,
        ph,
        fills,
        ellipses,
        splines,
        edges,
        solids,
        patterns,
        gradients,
    ] = shapes;
    let mut line = format!(
        "draws {} shapes: {l} lines, {c} circles, {a} arcs, {pt} points, {t} texts, {ph} placeholders",
        l + c + a + pt + t + ph
    );
    if fills > 0 {
        let _ = write!(line, ", and {fills} filled triangles");
    }
    if ellipses > 0 {
        let _ = write!(line, ", and {ellipses} ellipses");
    }
    if splines > 0 {
        let _ = write!(line, ", and {splines} splines");
    }
    if edges > 0 {
        let _ = write!(
            line,
            ", and {solids} solid, {patterns} patterned and {gradients} shaded hatches of {edges} edges"
        );
    }
    if !placeholder_kinds.is_empty() {
        let _ = write!(line, " ({})", placeholder_kinds.join(", "));
    }
    problems.truncate(20); // enough to see the pattern
    (line, problems)
}

/// Every `.dwg` and `.dxf` under `root`, sorted, with paths relative to it.
fn drawings_in(root: &Path) -> Vec<(String, PathBuf)> {
    fn walk(dir: &Path, out: &mut Vec<PathBuf>) {
        let Ok(entries) = std::fs::read_dir(dir) else {
            return;
        };
        for entry in entries.flatten() {
            let path = entry.path();
            if path.is_dir() {
                walk(&path, out);
            } else if path
                .extension()
                .and_then(|e| e.to_str())
                .is_some_and(|e| e.eq_ignore_ascii_case("dwg") || e.eq_ignore_ascii_case("dxf"))
            {
                out.push(path);
            }
        }
    }
    let mut files = Vec::new();
    walk(root, &mut files);
    files.sort();
    files
        .into_iter()
        .map(|f| {
            let name = f.strip_prefix(root).unwrap_or(&f).display().to_string();
            (name, f)
        })
        .collect()
}

/// A drawing exercising what the API edits, plus a read-only TEXT.
fn generated(version: &str) -> CadDocument {
    let mut doc = Document::new();
    assert!(doc.set_version_for_tests(version), "{version}");
    doc.insert_text_for_tests("NOTA", 2.0, 3.0);
    let mut cad = CadDocument::from_document(doc);
    let (walls, _) = cad.create_layer("A-MUROS").expect("layer");
    let (doors, _) = cad.create_layer("A-PUERTAS").expect("layer");
    cad.set_layer_color(
        walls,
        Color::Rgb {
            r: 200,
            g: 120,
            b: 40,
        },
    )
    .expect("color");
    cad.set_layer_color(doors, Color::Index(5)).expect("color");
    cad.set_layer_plottable(doors, false).expect("plot");
    cad.set_current_layer(walls).expect("current");
    let (a, _) = cad.add_line(p(0.0, 0.0), p(10.0, 0.0)).expect("line");
    // Survey coordinates keep their precision.
    let (b, _) = cad
        .add_line(p(500_000.125, 9_977_000.5), p(500_010.0, 9_977_005.25))
        .expect("line");
    let (c, _) = cad.add_circle(p(5.0, 5.0), 2.5).expect("circle");
    let (d, _) = cad.add_arc(p(-4.0, 1.0), 3.0, 0.25, 4.5).expect("arc");
    cad.set_entity_layer(&[c, d], doors).expect("layer");
    cad.set_entity_color(&[a], Color::Index(1)).expect("color");
    cad.set_entity_color(&[b], Color::Rgb { r: 1, g: 2, b: 3 })
        .expect("color");
    cad.set_layer_locked(doors, true).expect("lock");
    cad
}

#[test]
fn generated_drawings_round_trip_in_every_version() {
    let items = VERSIONS
        .iter()
        .map(|v| (format!("generated {v}"), *v))
        .collect();
    run_all(items, |version, dir| {
        let cad = generated(version);
        let found = cad.document().version_code();
        if found != version {
            return Err(vec![format!("asked for {version}, got {found}")]);
        }
        let problems = round_trip(cad, dir);
        if problems.is_empty() {
            Ok(String::new())
        } else {
            Err(problems)
        }
    });
}

#[test]
#[ignore = "needs the codec samples: uv run python tools/fetch_codec_samples.py"]
fn codec_samples_round_trip() {
    let root = Path::new(env!("CARGO_MANIFEST_DIR")).join("../../target/corpus/acadrust");
    assert!(
        root.is_dir(),
        "{} is missing: run `uv run python tools/fetch_codec_samples.py`",
        root.display()
    );
    run_all(drawings_in(&root), check_file);
}

/// The same constraint drawing in seven DWG versions (LibreDWG's test
/// data). R14 to 2010 store their constraint group in an old layout that
/// was kept verbatim until AcadRust 0.6.6 decoded it (the original's #135):
/// every version must open intact, with nothing left undecoded, and lose
/// nothing when saved in its own version (ADR 0017 D2, D5.4).
#[test]
#[ignore = "needs the regression drawings: uv run python tools/fetch_codec_samples.py"]
fn codec_regression_constraints_read() {
    let root = Path::new(env!("CARGO_MANIFEST_DIR")).join("../../target/corpus/libredwg");
    assert!(
        root.is_dir(),
        "{} is missing: run `uv run python tools/fetch_codec_samples.py`",
        root.display()
    );
    let dir = tempfile::tempdir().expect("temporary folder");
    let mut problems = Vec::new();
    let mut checked = 0;
    let constraints = drawings_in(&root)
        .into_iter()
        .filter(|(_, path)| path.file_name().is_some_and(|n| n == "Constraints.dwg"));
    for (name, path) in constraints {
        let doc = match Document::open(&path) {
            Ok(doc) => doc,
            Err(e) => {
                problems.push(format!("{name}: {e}"));
                continue;
            }
        };
        checked += 1;
        if doc.recovery().is_some() {
            problems.push(format!("{name}: read as damaged"));
        }
        // The version is the folder: `r14/Constraints.dwg`.
        let version = path
            .parent()
            .and_then(Path::file_name)
            .map(|v| v.to_string_lossy().into_owned())
            .unwrap_or_default();
        let undecoded = doc.undecoded_objects();
        if !undecoded.is_empty() {
            problems.push(format!("{name} ({version}): undecoded {undecoded:?}"));
        }
        if doc.snapshot().undecoded_objects() != undecoded {
            problems.push(format!("{name}: a snapshot forgets what is undecoded"));
        }
        // Existing class-bearing styles survive a same-version rewrite,
        // including R14 and R2000; no loss consent is needed here.
        let saved = dir.path().join("saved.dwg");
        if let Err(e) = doc.save(&saved) {
            problems.push(format!("{name}: {e}"));
            continue;
        }
        let back = Document::open(&saved).expect("our own save reads back");
        if back.undecoded_objects() != undecoded {
            problems.push(format!(
                "{name}: kept {undecoded:?}, reopened with {:?}",
                back.undecoded_objects()
            ));
        }
    }
    assert_eq!(checked, 7, "the seven versions: {problems:?}");
    assert!(problems.is_empty(), "{problems:#?}");
}

/// Drawings our AcadRust fork reads that AcadRust 0.6.4 did not (milestone
/// 03.2, LibreDWG's test data): each must open intact with what the fork
/// fix recovers, and round-trip like any corpus drawing.
#[test]
#[ignore = "needs the regression drawings: uv run python tools/fetch_codec_samples.py"]
fn codec_regression_fork_fixes() {
    let root = Path::new(env!("CARGO_MANIFEST_DIR")).join("../../target/corpus/libredwg");
    let open = |relative: &str| -> Document {
        let path = root.join(relative);
        let doc = Document::open(&path).unwrap_or_else(|e| panic!("{relative}: {e}"));
        assert!(doc.recovery().is_none(), "{relative}: read as damaged");
        doc
    };
    let count =
        |doc: &Document, kind: &str| doc.entities().iter().filter(|e| e.kind() == kind).count();

    // R11/R12: a 16-bit linetype index (once read as one byte; AcadRust
    // reads it so since its own R11/R12 support). Every entity, block
    // contents included: LibreDWG's 1,817 less the 224 VERTEX, SEQEND,
    // BLOCK and ENDBLK records the engine folds into their owners. The
    // drawing is in paper space (TILEMODE 0, empty model extents), which
    // the engine now honors: nothing is left in model space.
    let aceb10 = open("r11/ACEB10.dwg");
    assert_eq!(aceb10.entity_count(), 1593, "ACEB10, as LibreDWG reads it");
    assert!(
        aceb10.entities().is_empty(),
        "ACEB10 is drawn in paper space"
    );
    // R2004 lofted surface with a binary extra modeler block.
    assert_eq!(count(&open("2004/Surface.dwg"), "SURFACE"), 5);
    // Solid history (ACSH_*), once kept verbatim by our patch, decoded by
    // AcadRust since 0.6.6 (the round trip below checks nothing is lost).
    let atmos = open("2007/ATMOS-DC22S.dwg");
    let undecoded = atmos.undecoded_objects();
    assert!(undecoded.is_empty(), "{undecoded:?}");
    // Old-layout geometry dependencies, once kept undecoded too: AcadRust
    // now decodes them (the round trip below checks nothing is lost).
    for name in [
        "example_r14.dwg",
        "example_2000.dwg",
        "example_2007.dwg",
        "example_2013.dwg",
    ] {
        let undecoded = open(name).undecoded_objects().to_vec();
        assert!(undecoded.is_empty(), "{name}: {undecoded:?}");
    }
    // And the full round trip of every corpus drawing. It once failed on a
    // RAY rewritten in R14/2000 DWG (a direction rounded in the last place),
    // ACIS bodies saved as DXF (no wireframe cache to box them) and a
    // TOLERANCE in DXF (its text and height); all fixed in 03.2.
    let others = drawings_in(&root)
        .into_iter()
        .filter(|(_, path)| path.file_name().is_some_and(|n| n != "Constraints.dwg"))
        .collect::<Vec<_>>();
    assert_eq!(others.len(), 7, "the seven drawings");
    run_all(others, check_file);
}

/// Solids read into our own B-rep (ADR 0024, step "read", analytic and
/// NURBS geometry): every 3DSOLID, SURFACE, REGION and BODY of LibreDWG's
/// drawings translates and passes the kernel's check.
#[test]
#[ignore = "needs the regression drawings: uv run python tools/fetch_codec_samples.py"]
fn codec_solids_read_into_our_brep() {
    let root = Path::new(env!("CARGO_MANIFEST_DIR")).join("../../target/corpus/libredwg");
    let expected: [(&str, usize, &[&str]); 6] = [
        ("2007/ATMOS-DC22S.dwg", 58, &[]),
        ("2004/Surface.dwg", 5, &[]),
        ("example_r14.dwg", 3, &[]),
        ("example_2000.dwg", 3, &[]),
        ("example_2007.dwg", 3, &[]),
        ("example_2013.dwg", 3, &[]),
    ];
    for (name, read, waiting) in expected {
        let doc = Document::open(root.join(name)).unwrap_or_else(|e| panic!("{name}: {e}"));
        let (mut ok, mut not) = (0, Vec::new());
        for e in doc.entities() {
            match doc.solid(e.id()) {
                None => {}
                Some(Ok(body)) => {
                    assert!(!body.faces().is_empty(), "{name}: a body without faces");
                    ok += 1;
                }
                Some(Err(why)) => not.push(why.to_string()),
            }
        }
        let not: Vec<&str> = not.iter().map(String::as_str).collect();
        assert_eq!((ok, not), (read, waiting.to_vec()), "{name}");
    }
}

/// Solids measured (ADR 0024, step "measure"): every 3DSOLID of LibreDWG's
/// drawings has a positive volume and area, its centroid inside its
/// bounds, and measures the same moved far away; the open sheets
/// (SURFACE, REGION) are refused, and the one closed SURFACE measured.
#[test]
#[ignore = "needs the regression drawings: uv run python tools/fetch_codec_samples.py"]
fn codec_solids_are_measured() {
    let root = Path::new(env!("CARGO_MANIFEST_DIR")).join("../../target/corpus/libredwg");
    // Drawing, bodies measured, bodies refused.
    let expected: [(&str, usize, usize); 6] = [
        ("2007/ATMOS-DC22S.dwg", 58, 0),
        ("2004/Surface.dwg", 1, 4),
        ("example_r14.dwg", 1, 2),
        ("example_2000.dwg", 1, 2),
        ("example_2007.dwg", 1, 2),
        ("example_2013.dwg", 1, 2),
    ];
    let away = arq_geometry::Transform3::translation(
        arq_geometry::Vector3::new(1e3, -2e3, 5e2).expect("finite"),
    );
    for (name, measured, refused) in expected {
        let doc = Document::open(root.join(name)).unwrap_or_else(|e| panic!("{name}: {e}"));
        let (mut ok, mut not) = (0, 0);
        for e in doc.entities() {
            let Some(Ok(body)) = doc.solid(e.id()) else {
                continue;
            };
            let what = format!("{name} {:X} {}", e.id(), e.kind());
            match body.mass_properties() {
                Ok(m) => {
                    assert!(m.volume > 0.0 && m.area > 0.0, "{what}: {m:?}");
                    let inside =
                        arq_geometry::Tolerance::new(1e-9 * m.bounds.size().length(), 1e-9)
                            .expect("positive");
                    assert!(m.bounds.contains_point(m.centroid, inside), "{what}: {m:?}");
                    let moved = body
                        .transformed(away, 1.0)
                        .expect("a translation")
                        .mass_properties()
                        .unwrap_or_else(|e| panic!("{what} moved: {e}"));
                    let drift = (moved.volume - m.volume).abs() / m.volume;
                    assert!(drift < 1e-9, "{what}: the volume drifts by {drift:e}");
                    let shifted = away.apply_point(m.centroid);
                    assert!(
                        moved.centroid.distance_to(shifted) < 1e-9 * m.bounds.size().length(),
                        "{what}: the centroid does not follow"
                    );
                    ok += 1;
                }
                Err(why) => {
                    assert!(e.kind() != "3DSOLID", "{what}: {why}");
                    not += 1;
                }
            }
        }
        assert_eq!((ok, not), (measured, refused), "{name}");
    }
}

/// Solids measured through the document (MASSPROP's selection): every
/// 3DSOLID of a drawing at once, as their own measures add up; regions
/// refused, as open sheets.
/// AutoCAD's and LibreDWG's solids moved, turned, scaled and mirrored as
/// a whole (ADR 0024 step 5a): each measures where the change puts it,
/// and is saved and reopened so, SAT (ATMOS, DWG 2007) and SAB (2013).
#[test]
#[ignore = "needs the regression drawings: uv run python tools/fetch_codec_samples.py"]
fn codec_solids_transformed_as_a_whole() {
    use arq_geometry::{Line, Transform2};
    let root = Path::new(env!("CARGO_MANIFEST_DIR")).join("../../target/corpus/libredwg");
    let dir = tempfile::tempdir().unwrap();
    let t = Transform2::translation(Vector2::new(7.0, -3.0).unwrap())
        .then(Transform2::rotation(p(1.0, 2.0), 0.5).unwrap())
        .then(Transform2::scaling(p(0.0, 0.0), 1.5).unwrap())
        .then(Transform2::mirror(
            Line::new(p(0.0, 0.0), p(1.0, 1.0)).unwrap(),
        ));
    let mut counts = Vec::new();
    for name in [
        "2007/ATMOS-DC22S.dwg",
        "example_2000.dwg",
        "example_2013.dwg",
    ] {
        let mut doc = Document::open(root.join(name)).unwrap_or_else(|e| panic!("{name}: {e}"));
        let mut before = Vec::new();
        for e in doc.entities() {
            if let Some(Ok(body)) = doc.solid(e.id())
                && let Ok(m) = body.mass_properties()
            {
                // Its lines as drawn, where the change will put them.
                let drawn = drawn_points(&doc, e.id())
                    .into_iter()
                    .map(|q| t.apply_point(q))
                    .collect::<Vec<_>>();
                before.push((e.id(), m, drawn));
            }
        }
        for (id, _, _) in &before {
            let id = *id;
            doc.transform_entity(id, t)
                .unwrap_or_else(|e| panic!("{name} {id:X}: {e}"));
        }
        let path = dir.path().join(name.replace('/', "-"));
        doc.save(&path).unwrap_or_else(|e| panic!("{name}: {e}"));
        let back = Document::open(&path).unwrap_or_else(|e| panic!("{name}: {e}"));
        for (id, a, drawn) in &before {
            let what = format!("{name} {id:X}");
            // Drawn there: the same box, within the chords it is drawn by.
            let boxed = |points: &[Point2]| {
                points.iter().fold(None, |b: Option<(Point2, Point2)>, q| {
                    Some(b.map_or((*q, *q), |(lo, hi)| {
                        (
                            p(lo.x().min(q.x()), lo.y().min(q.y())),
                            p(hi.x().max(q.x()), hi.y().max(q.y())),
                        )
                    }))
                })
            };
            if let (Some((lo, hi)), Some((lo2, hi2))) =
                (boxed(drawn), boxed(&drawn_points(&doc, *id)))
            {
                let chord = 2e-3 * a.bounds.size().length() * 1.5;
                let off = lo.distance_to(lo2).max(hi.distance_to(hi2));
                assert!(off <= chord, "{what}: drawn {off} away");
            }
            let goes = t.apply_point(p(a.centroid.x(), a.centroid.y()));
            let size = a.bounds.size().length() * 1.5;
            for (when, d) in [("moved", &doc), ("reopened", &back)] {
                let b = d
                    .solid(*id)
                    .expect("a solid")
                    .unwrap_or_else(|e| panic!("{what} {when}: {e}"))
                    .mass_properties()
                    .unwrap_or_else(|e| panic!("{what} {when}: {e}"));
                assert!(
                    (b.volume - a.volume * 3.375).abs() < 1e-9 * b.volume,
                    "{what} {when}: {} {}",
                    a.volume,
                    b.volume
                );
                assert!(
                    (b.area - a.area * 2.25).abs() < 1e-9 * b.area,
                    "{what} {when}"
                );
                let off = (b.centroid.x() - goes.x())
                    .hypot(b.centroid.y() - goes.y())
                    .hypot(b.centroid.z() - a.centroid.z() * 1.5);
                assert!(off < 1e-9 * size.max(1.0), "{what} {when}: {off}");
            }
        }
        counts.push((name, before.len()));
    }
    assert_eq!(
        counts,
        [
            ("2007/ATMOS-DC22S.dwg", 58),
            ("example_2000.dwg", 1),
            ("example_2013.dwg", 1),
        ]
    );
}

#[test]
#[ignore = "needs the regression drawings: uv run python tools/fetch_codec_samples.py"]
fn codec_solids_written_by_us_read_back() {
    // AutoCAD's and LibreDWG's solids, written again by our ACIS writer
    // (ADR 0024 step 4), read back as the same bodies: what the writer
    // writes so far (planes, cones, circles, apexes, NURBS curves), the
    // rest refused.
    let root = Path::new(env!("CARGO_MANIFEST_DIR")).join("../../target/corpus/libredwg");
    let mut counts = Vec::new();
    for name in [
        "2007/ATMOS-DC22S.dwg",
        "example_2000.dwg",
        "example_2013.dwg",
    ] {
        let doc = Document::open(root.join(name)).unwrap_or_else(|e| panic!("{name}: {e}"));
        let (mut written, mut refused) = (0, 0);
        for e in doc.entities() {
            let Some(Ok(body)) = doc.solid(e.id()) else {
                continue;
            };
            // Only closed bodies: a region measures nothing to compare.
            let Ok(a) = body.mass_properties() else {
                continue;
            };
            let what = format!("{name} {:X}", e.id());
            let mut ours = Document::new();
            let Ok(id) = ours.add_solid(&body) else {
                refused += 1;
                continue;
            };
            written += 1;
            let back = ours
                .solid(id)
                .expect("a solid")
                .unwrap_or_else(|e| panic!("{what}: {e}"));
            let b = back
                .mass_properties()
                .unwrap_or_else(|e| panic!("{what}: {e}"));
            let size = a.bounds.size().length();
            assert!(
                (a.volume - b.volume).abs() < 1e-9 * a.volume,
                "{what}: {a:?} {b:?}"
            );
            assert!(
                (a.area - b.area).abs() < 1e-9 * a.area,
                "{what}: {a:?} {b:?}"
            );
            assert!(a.centroid.distance_to(b.centroid) < 1e-9 * size, "{what}");
        }
        counts.push((name, written, refused));
    }
    // ATMOS's other one holds what the writer does not write yet (an
    // elliptic cylinder); NURBS edges are written since ADR 0033 delivery
    // 2.3b.
    assert_eq!(
        counts,
        [
            ("2007/ATMOS-DC22S.dwg", 57, 1),
            ("example_2000.dwg", 1, 0),
            ("example_2013.dwg", 1, 0),
        ]
    );
}

#[test]
#[ignore = "needs the regression drawings: uv run python tools/fetch_codec_samples.py"]
fn codec_solids_measured_together() {
    let root = Path::new(env!("CARGO_MANIFEST_DIR")).join("../../target/corpus/libredwg");
    let doc = Document::open(root.join("2007/ATMOS-DC22S.dwg")).expect("ATMOS");
    let solids: Vec<EntityId> = doc
        .entities()
        .iter()
        .filter(|e| e.kind() == "3DSOLID")
        .map(Entity::id)
        .collect();
    let together = doc.measure_solids(&solids).expect("ids of the drawing");
    assert_eq!((together.solids, together.refused.len()), (58, 0));
    let total = together.total.expect("measured");
    let (mut volume, mut area, mut moment) = (0.0, 0.0, 0.0);
    for &id in &solids {
        let one = doc
            .measure_solids(&[id])
            .expect("an id")
            .total
            .expect("measured");
        volume += one.volume;
        area += one.area;
        moment += one.volume * one.centroid.z();
    }
    assert!((total.volume - volume).abs() < 1e-12 * volume);
    assert!((total.area - area).abs() < 1e-12 * area);
    assert!((total.centroid.z() - moment / volume).abs() < 1e-9 * total.bounds.size().length());

    let doc = Document::open(root.join("example_2000.dwg")).expect("example");
    let regions: Vec<EntityId> = doc
        .entities()
        .iter()
        .filter(|e| e.kind() == "REGION")
        .map(Entity::id)
        .collect();
    let refused = doc.measure_solids(&regions).expect("ids of the drawing");
    assert_eq!(refused.solids, 0);
    assert!(refused.total.is_none());
    assert_eq!(refused.refused.len(), 2);
    for (id, why) in &refused.refused {
        assert!(regions.contains(id));
        assert!(
            matches!(
                why,
                arq_core::Unmeasured::Measure(arq_core::MeasureError::NotClosed { .. })
            ),
            "{why}"
        );
    }
}

/// One solid as another CAD application measured it: volume, centroid,
/// bounds' corners.
struct Reference {
    drawing: &'static str,
    handle: u64,
    volume: f64,
    centroid: [f64; 3],
    low: [f64; 3],
    high: [f64; 3],
}

/// ProgeCAD 2026 Professional's MASSPROP (LUPREC 8, world UCS), run by
/// the maintainer on 2026-11-01. Its own results are approximate: its
/// centroids of symmetric solids stray from their centers by up to
/// `6e-4`, its volumes by up to `6e-6` of a solid's.
const PROGECAD: [Reference; 6] = [
    Reference {
        drawing: "2007/ATMOS-DC22S.dwg",
        handle: 0x8C,
        volume: 19_592_914.614_651_34,
        centroid: [1_328.499_972_81, -14.987_696_13, 617.000_021_02],
        low: [974.0, -30.0, 156.0],
        high: [1683.0, 0.0, 1078.0],
    },
    Reference {
        drawing: "2007/ATMOS-DC22S.dwg",
        handle: 0xB2,
        volume: 11_750_881.741_293_85,
        centroid: [1_294.040_285_63, 265.000_000_09, 1_110.854_321_5],
        low: [1044.0, 0.0, 1078.0],
        high: [1508.0, 530.0, 1_179.515_627_2],
    },
    Reference {
        drawing: "2007/ATMOS-DC22S.dwg",
        handle: 0xD7,
        volume: 12_403_946.906_181_33,
        centroid: [819.848_588_69, 193.352_143_37, 562.592_609_39],
        low: [793.0, 39.0, 153.0],
        high: [845.0, 349.0, 1013.0],
    },
    Reference {
        drawing: "2007/ATMOS-DC22S.dwg",
        handle: 0xED,
        volume: 23_090.656_802_5,
        centroid: [828.0, 485.0, 929.999_970_52],
        low: [793.0, 466.0, 911.0],
        high: [863.0, 504.0, 949.0],
    },
    Reference {
        drawing: "2007/ATMOS-DC22S.dwg",
        handle: 0x102,
        volume: 112_342.685_577_79,
        centroid: [753.0, 199.999_432_83, 871.999_558_24],
        low: [713.0, 124.0, 796.0],
        high: [793.0, 276.0, 948.0],
    },
    Reference {
        drawing: "example_2000.dwg",
        handle: 0x2E1,
        volume: 4_243.178_532_51,
        centroid: [3_220.261_140_49, 13_922.518_386_87, 2.0],
        low: [2_229.632_278_89, 13_562.283_472_34, 0.0],
        high: [4_237.097_850_09, 14_169.087_206_81, 4.0],
    },
];

/// Solids measured as another application measures them: within its own
/// accuracy for the volume and the centroid, closely for the bounds; and
/// ED, a tube of radii 19 and 16 and length 70, to its closed form.
#[test]
#[ignore = "needs the regression drawings: uv run python tools/fetch_codec_samples.py"]
fn codec_solids_match_another_application() {
    let root = Path::new(env!("CARGO_MANIFEST_DIR")).join("../../target/corpus/libredwg");
    for r in &PROGECAD {
        let doc =
            Document::open(root.join(r.drawing)).unwrap_or_else(|e| panic!("{}: {e}", r.drawing));
        let what = format!("{} {:X}", r.drawing, r.handle);
        let body = doc
            .solid(r.handle)
            .unwrap_or_else(|| panic!("{what}: no solid"))
            .unwrap_or_else(|e| panic!("{what}: {e}"));
        let m = body
            .mass_properties()
            .unwrap_or_else(|e| panic!("{what}: {e}"));
        let size = ((r.high[0] - r.low[0]).powi(2)
            + (r.high[1] - r.low[1]).powi(2)
            + (r.high[2] - r.low[2]).powi(2))
        .sqrt();
        let drift = (m.volume - r.volume).abs() / r.volume;
        assert!(
            drift < 1e-5,
            "{what}: volume {} against {} ({drift:e})",
            m.volume,
            r.volume
        );
        let ours = [m.centroid.x(), m.centroid.y(), m.centroid.z()];
        let (low, high) = (m.bounds.min(), m.bounds.max());
        for i in 0..3 {
            assert!(
                (ours[i] - r.centroid[i]).abs() < 1e-5 * size,
                "{what}: centroid {ours:?}"
            );
            let (ours_low, ours_high) = (
                [low.x(), low.y(), low.z()][i],
                [high.x(), high.y(), high.z()][i],
            );
            assert!(
                (ours_low - r.low[i]).abs() < 1e-6 * size,
                "{what}: bounds {low:?}"
            );
            assert!(
                (ours_high - r.high[i]).abs() < 1e-6 * size,
                "{what}: bounds {high:?}"
            );
        }
        if r.handle == 0xED {
            let tube = std::f64::consts::PI * (19.0f64.powi(2) - 16.0f64.powi(2)) * 70.0;
            assert!(
                (m.volume - tube).abs() < 1e-10 * tube,
                "{what}: {} against {tube}",
                m.volume
            );
            assert!(
                (m.centroid.z() - 930.0).abs() < 1e-9 * size,
                "{what}: off its axis"
            );
        }
    }
}

#[test]
#[ignore = "needs ARQ_CORPUS_DIR: real drawings (a folder or one file), never committed"]
fn local_drawings_round_trip() {
    let root = std::env::var_os("ARQ_CORPUS_DIR")
        .map(PathBuf::from)
        .expect("set ARQ_CORPUS_DIR to a .dwg/.dxf file or a folder of them");
    let items = if root.is_file() {
        let name = root.file_name().map_or_else(
            || root.display().to_string(),
            |n| n.to_string_lossy().into_owned(),
        );
        vec![(name, root)]
    } else {
        assert!(
            root.is_dir(),
            "ARQ_CORPUS_DIR does not exist: {}",
            root.display()
        );
        drawings_in(&root)
    };
    run_all(items, check_file);
}

/// The producer of each public sample, as its file says (ADR 0045 D1):
/// LibreDWG's DWGs of 2004 and later name AutoCAD, but its 2018
/// constraint drawing, saved by the ODA's Teigha; older ones, and DXF, say
/// nothing.
#[test]
#[ignore = "needs the regression drawings: uv run python tools/fetch_codec_samples.py"]
fn codec_samples_name_their_producer() {
    let root = Path::new(env!("CARGO_MANIFEST_DIR")).join("../../target/corpus/libredwg");
    assert!(
        root.is_dir(),
        "{} is missing: run `uv run python tools/fetch_codec_samples.py`",
        root.display()
    );
    let expected = [
        ("2004/Constraints.dwg", "autocad"),
        ("2004/Surface.dwg", "autocad"),
        ("2007/Constraints.dwg", "autocad"),
        ("2007/ATMOS-DC22S.dwg", "autocad"),
        ("2010/Constraints.dwg", "autocad"),
        ("2013/Constraints.dwg", "autocad"),
        ("2018/Constraints.dwg", "oda"),
        ("example_2007.dwg", "autocad"),
        ("example_2013.dwg", "autocad"),
        ("2000/Constraints.dwg", "unknown"),
        ("r14/Constraints.dwg", "unknown"),
        ("example_2000.dwg", "unknown"),
    ];
    let found: Vec<(&str, String)> = expected
        .iter()
        .map(|&(name, _)| {
            let doc = Document::open(root.join(name)).expect(name);
            (name, doc.producer().key().to_owned())
        })
        .collect();
    let wanted: Vec<(&str, String)> = expected
        .iter()
        .map(|&(name, key)| (name, key.to_owned()))
        .collect();
    assert_eq!(found, wanted);
}

// Every edit of a read drawing (maintainer, 2026-12-03). MATCHPROP once
// wrote its targets on copies that kept the bytes they were read with, so
// a drawing read from DWG was saved as it came and the safe save refused
// it (#302). Each editing operation is applied here, alone, to everything
// in a freshly opened drawing it applies to, the entities as they were
// read; the drawing is then saved as DWG and DXF, read back and compared,
// and undone.

/// An editing operation, by the name its undo step takes.
struct Edit {
    name: &'static str,
    /// Whether it is made of several operations, gathered into one undo
    /// step as a command gathers them; one that tries and undoes cannot be.
    grouped: bool,
    /// Applies it to `ids` (unlocked, in model space) of `cad`; `Ok(false)`
    /// when none of them is one it applies to.
    apply: fn(&mut CadDocument, &[Entity]) -> Result<bool, String>,
}

fn ids(entities: &[Entity], keep: impl Fn(&Entity) -> bool) -> Vec<EntityId> {
    entities
        .iter()
        .filter(|e| keep(e))
        .map(Entity::id)
        .collect()
}

fn done<T>(r: arq_core::CadResult<T>) -> Result<bool, String> {
    r.map(|_| true).map_err(|e| e.to_string())
}

fn transformable(entities: &[Entity]) -> Vec<EntityId> {
    ids(entities, Entity::is_transformable)
}

const EDITS: &[Edit] = &[
    Edit {
        grouped: true,
        name: "MOVE",
        apply: |cad, es| {
            let ids = transformable(es);
            if ids.is_empty() {
                return Ok(false);
            }
            done(cad.move_entities(&ids, Vector2::new(1.5, -2.25).expect("finite")))
        },
    },
    Edit {
        grouped: true,
        name: "ROTATE",
        apply: |cad, es| {
            let ids = transformable(es);
            if ids.is_empty() {
                return Ok(false);
            }
            done(cad.rotate_entities(&ids, p(3.0, -1.0), 0.5))
        },
    },
    Edit {
        grouped: true,
        name: "SCALE",
        apply: |cad, es| {
            let ids = transformable(es);
            if ids.is_empty() {
                return Ok(false);
            }
            done(cad.scale_entities(&ids, p(3.0, -1.0), 1.5))
        },
    },
    Edit {
        grouped: true,
        name: "MIRROR",
        apply: |cad, es| {
            let ids = transformable(es);
            if ids.is_empty() {
                return Ok(false);
            }
            let axis = Line::new(p(0.0, 0.0), p(1.0, 2.0)).expect("a line");
            done(cad.mirror_entities(&ids, axis))
        },
    },
    Edit {
        grouped: true,
        name: "COPY",
        apply: |cad, es| {
            let ids = transformable(es);
            if ids.is_empty() {
                return Ok(false);
            }
            done(cad.copy_entities(&ids, Vector2::new(40.0, 0.0).expect("finite")))
        },
    },
    Edit {
        grouped: true,
        name: "ARRAY",
        apply: |cad, es| {
            let ids = transformable(es);
            if ids.is_empty() {
                return Ok(false);
            }
            done(cad.rectangular_array(&ids, 2, 2, 30.0, 40.0, 0.0))
        },
    },
    Edit {
        grouped: false,
        name: "EXPLODE",
        apply: |cad, es| {
            let ids = ids(es, |e| e.kind() == "INSERT");
            if ids.is_empty() {
                return Ok(false);
            }
            // One that cannot be exploded refuses the whole command: each is
            // tried alone and undone, then those that can are exploded at once.
            let mut can = Vec::new();
            for id in ids {
                if cad.explode_entities(&[id]).is_ok() {
                    cad.undo().map_err(|e| e.to_string())?;
                    can.push(id);
                }
            }
            if can.is_empty() {
                return Ok(false);
            }
            done(cad.explode_entities(&can))
        },
    },
    Edit {
        grouped: true,
        name: "COLOR",
        apply: |cad, es| done(cad.set_entity_color(&ids(es, |_| true), Color::Index(5))),
    },
    Edit {
        grouped: true,
        name: "LAYER",
        apply: |cad, es| {
            let mut name = "ARQ-EVERY-EDIT".to_owned();
            while cad.document().layer_by_name(&name).is_some() {
                name.push('X');
            }
            let (layer, _) = cad.create_layer(&name).map_err(|e| e.to_string())?;
            done(cad.set_entity_layer(&ids(es, |_| true), layer))
        },
    },
    Edit {
        grouped: true,
        name: "LINETYPE",
        // ByBlock, which hardly any drawing gives all its entities.
        apply: |cad, es| done(cad.set_entity_linetype(&ids(es, |_| true), "ByBlock")),
    },
    Edit {
        grouped: true,
        name: "LTSCALE",
        apply: |cad, es| done(cad.set_entity_linetype_scale(&ids(es, |_| true), 2.5)),
    },
    Edit {
        grouped: true,
        name: "LINEWEIGHT",
        // One of the 24 that hardly any drawing gives all its entities.
        apply: |cad, es| done(cad.set_entity_lineweight(&ids(es, |_| true), "1.06 mm")),
    },
    Edit {
        grouped: true,
        name: "MATCHPROP",
        apply: |cad, es| {
            let Some((source, targets)) = es.split_first() else {
                return Ok(false);
            };
            if targets.is_empty() {
                return Ok(false);
            }
            // A source of its own look, so every target takes something.
            cad.set_entity_color(&[source.id()], Color::Index(6))
                .map_err(|e| e.to_string())?;
            cad.set_entity_linetype_scale(&[source.id()], 3.25)
                .map_err(|e| e.to_string())?;
            let targets: Vec<EntityId> = targets.iter().map(Entity::id).collect();
            done(cad.match_properties(source.id(), &targets, MatchSettings::ALL))
        },
    },
];

/// Each edit alone on a freshly opened `path`: saved as DWG and DXF, read
/// back the same, undone exactly.
fn check_every_edit(path: PathBuf, dir: &Path) -> Result<String, Vec<String>> {
    let mut problems = Vec::new();
    let mut applied = Vec::new();
    for edit in EDITS {
        let mut cad = CadDocument::open(&path).map_err(|e| vec![format!("open: {e}")])?;
        let doc = cad.document();
        let locked = |e: &Entity| doc.layer_by_name(e.layer()).is_some_and(|l| l.is_locked());
        let entities: Vec<Entity> = doc.entities().into_iter().filter(|e| !locked(e)).collect();
        if entities.is_empty() {
            return Ok("nothing to edit".to_owned());
        }
        let before = observe(cad.document());
        // One undo step, as a command makes it.
        if edit.grouped {
            cad.begin_group(edit.name);
        }
        let outcome = (edit.apply)(&mut cad, &entities);
        if edit.grouped
            && let Err(e) = cad.end_group()
        {
            problems.push(format!("{}: end group: {e}", edit.name));
            continue;
        }
        match outcome {
            Ok(false) => continue,
            Ok(true) => applied.push(edit.name),
            Err(e) => {
                problems.push(format!("{}: {e}", edit.name));
                continue;
            }
        }
        if let Err(e) = model_in_step(cad.document(), &format!("after {}", edit.name)) {
            problems.push(e);
        }
        if observe(cad.document()) == before {
            problems.push(format!("{}: changed nothing", edit.name));
        }
        for ext in ["dwg", "dxf"] {
            match save_and_reopen(&cad, dir, edit.name, ext) {
                Ok(differences) => problems.extend(
                    differences
                        .into_iter()
                        .map(|d| format!("{} saved as {ext}: {d}", edit.name)),
                ),
                Err(e) => problems.push(format!("{}: {e}", edit.name)),
            }
        }
        match cad.undo() {
            Err(e) => problems.push(format!("{} undo: {e}", edit.name)),
            Ok(_) if observe(cad.document()) != before => {
                problems.push(format!("{} undo: not as it was", edit.name));
            }
            Ok(_) => {}
        }
    }
    if problems.is_empty() {
        Ok(applied.join(" "))
    } else {
        Err(problems)
    }
}

#[test]
#[ignore = "needs the codec samples: uv run python tools/fetch_codec_samples.py"]
fn codec_samples_survive_every_edit() {
    let root = Path::new(env!("CARGO_MANIFEST_DIR")).join("../../target/corpus/acadrust");
    assert!(
        root.is_dir(),
        "{} is missing: run `uv run python tools/fetch_codec_samples.py`",
        root.display()
    );
    run_all(drawings_in(&root), check_every_edit);
}

/// Every edit on a generated drawing read back from DWG, its entities
/// holding the bytes they were read with: runs with every `cargo test`.
#[test]
fn generated_drawings_read_from_dwg_survive_every_edit() {
    let items = ["AC1015", "AC1032"]
        .iter()
        .map(|v| (format!("generated {v}"), *v))
        .collect();
    run_all(items, |version, dir| {
        let path = dir.join(format!("generated-{version}.dwg"));
        generated(version)
            .document()
            .snapshot()
            .save_accepting(&path, |_| true)
            .map_err(|e| vec![format!("save: {e}")])?;
        check_every_edit(path, dir)
    });
}

/// Every edit on the real drawings named by `ARQ_CORPUS_DIR`.
#[test]
#[ignore = "needs ARQ_CORPUS_DIR: real drawings (a folder or one file), never committed"]
fn local_drawings_survive_every_edit() {
    let root = std::env::var_os("ARQ_CORPUS_DIR")
        .map(PathBuf::from)
        .expect("set ARQ_CORPUS_DIR to a .dwg/.dxf file or a folder of them");
    let items = if root.is_file() {
        vec![(root.display().to_string(), root)]
    } else {
        drawings_in(&root)
    };
    run_all(items, check_every_edit);
}

/// Drawings AutoCAD saved, named by `ARQ_AUTOCAD_DIR` (Autodesk's own
/// sample files, downloaded and never committed): every DWG among them
/// names AutoCAD as its producer (ADR 0045 D1, D4).
#[test]
#[ignore = "needs ARQ_AUTOCAD_DIR: drawings AutoCAD saved, never committed"]
fn local_autocad_drawings_name_autocad() {
    let root = std::env::var_os("ARQ_AUTOCAD_DIR")
        .map(PathBuf::from)
        .expect("set ARQ_AUTOCAD_DIR to a folder of drawings AutoCAD saved");
    assert!(
        root.is_dir(),
        "ARQ_AUTOCAD_DIR does not exist: {}",
        root.display()
    );
    let dwgs: Vec<(String, PathBuf)> = drawings_in(&root)
        .into_iter()
        .filter(|(_, p)| p.extension().is_some_and(|x| x.eq_ignore_ascii_case("dwg")))
        .collect();
    assert!(!dwgs.is_empty(), "no DWG in {}", root.display());
    let wrong: Vec<String> = dwgs
        .iter()
        .filter_map(|(name, path)| {
            let doc = Document::open(path).ok()?;
            (doc.producer().key() != "autocad").then(|| format!("{name}: {}", doc.producer().key()))
        })
        .collect();
    assert!(wrong.is_empty(), "not named AutoCAD: {wrong:?}");
    eprintln!("{} DWG saved by AutoCAD, all named so", dwgs.len());
}

/// LibreDWG's `example_2000.dwg` keeps six dimensions associative to one
/// closed polyline, as AutoCAD writes them (snaps 1 and 13, the segment
/// by its GS marker; ADR 0059 D4): the four linear ones and the angular
/// one between two of its segments (delivery 6b, its four slots those of
/// ObjectARX's `dbdimassoc.h`, its first segment's start and end, then
/// the second's) follow it when it moves; its ordinate one, and the arc
/// length one of an arc, are kept as stored.
#[test]
#[ignore = "needs the regression drawings: uv run python tools/fetch_codec_samples.py"]
fn codec_associative_dimensions_follow_their_polyline() {
    let root = Path::new(env!("CARGO_MANIFEST_DIR")).join("../../target/corpus/libredwg");
    let mut cad = CadDocument::open(root.join("example_2000.dwg")).expect("example");
    let followed: [EntityId; 5] = [0x467, 0x47F, 0x497, 0x4AF, 0x43B];
    let kept: [EntityId; 2] = [0x399, 0x453];
    for id in followed {
        assert!(cad.document().is_associative(id), "{id:#x} followed");
    }
    for id in kept {
        assert!(!cad.document().is_associative(id), "{id:#x} kept as read");
    }
    let bounds = |cad: &CadDocument, id: EntityId| {
        let b = cad
            .document()
            .entity(id)
            .expect("there")
            .bounds()
            .expect("drawn");
        (b.min(), b.max())
    };
    let before: Vec<_> = followed
        .iter()
        .chain(&kept)
        .map(|&id| bounds(&cad, id))
        .collect();
    let offset = Vector2::new(10.0, 20.0).unwrap();
    cad.move_entities(&[0x419], offset)
        .expect("the polyline moves");
    for (i, &id) in followed.iter().chain(&kept).enumerate() {
        let (low, high) = bounds(&cad, id);
        let (was_low, was_high) = before[i];
        let moved = (low - was_low, high - was_high);
        let expected = if i < followed.len() {
            offset
        } else {
            Vector2::new(0.0, 0.0).unwrap()
        };
        for v in [moved.0, moved.1] {
            assert!((v - expected).length() < 1e-6, "{id:#x} moved by {v:?}");
        }
    }
    assert!(followed.iter().all(|&id| cad.document().is_associative(id)));
    cad.undo().expect("undone");
    for (i, &id) in followed.iter().chain(&kept).enumerate() {
        let (low, high) = bounds(&cad, id);
        assert!((low - before[i].0).length() < 1e-9 && (high - before[i].1).length() < 1e-9);
    }
}
