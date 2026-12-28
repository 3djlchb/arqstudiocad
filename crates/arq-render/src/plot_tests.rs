//! What a sheet draws on paper (a submodule of `plot`): a sink that writes
//! down each mark, looked at with no PDF.

use std::f64::consts::PI;
use std::sync::Arc;

use arq_core::{CadDocument, PlotStyleValue};
use arq_document::sample_sheets::SampleWindow;
use arq_geometry::Circle;

use super::*;
use crate::raster::hatch_tests;
use crate::sheet::tests::{a4, p, sheet};

/// A mark, as the sink got it.
#[derive(Clone, Debug, PartialEq)]
pub(crate) enum Mark {
    Enter(Vec<Vec<[f64; 2]>>),
    Leave,
    Fill(Option<String>, PlotInk, Vec<PlotStep>, PlotInside),
    Stroke(Option<String>, PlotInk, f64, Vec<PlotStep>),
    Shade(u8, Vec<PlotTriangle>),
    Picture([f64; 2], [f64; 2], u32, u32, bool, Vec<u8>),
}

#[derive(Default)]
pub(crate) struct Written {
    pub(crate) marks: Vec<Mark>,
    /// How the lines of each path were drawn.
    strokes: Vec<PlotStroke>,
    layer: Option<String>,
}

impl PlotSink for Written {
    fn enter(&mut self, outlines: &[Vec<[f64; 2]>]) {
        self.marks.push(Mark::Enter(outlines.to_vec()));
    }
    fn leave(&mut self) {
        self.marks.push(Mark::Leave);
    }
    fn layer(&mut self, name: Option<&str>) {
        self.layer = name.map(str::to_owned);
    }
    fn fill(&mut self, ink: PlotInk, path: &[PlotStep], inside: PlotInside) {
        let layer = self.layer.clone();
        self.marks
            .push(Mark::Fill(layer, ink, path.to_vec(), inside));
    }
    fn stroke(&mut self, ink: PlotInk, stroke: PlotStroke, path: &[PlotStep]) {
        let layer = self.layer.clone();
        self.strokes.push(stroke);
        self.marks
            .push(Mark::Stroke(layer, ink, stroke.width, path.to_vec()));
    }
    fn shade(&mut self, opacity: u8, triangles: &[PlotTriangle]) {
        self.marks.push(Mark::Shade(opacity, triangles.to_vec()));
    }
    fn picture(&mut self, from: [f64; 2], to: [f64; 2], columns: u32, rows: u32, bare: bool) {
        self.marks
            .push(Mark::Picture(from, to, columns, rows, bare, Vec::new()));
    }
    fn picture_rows(&mut self, rgb: &[u8]) {
        let Some(Mark::Picture(.., rows)) = self.marks.last_mut() else {
            panic!("rows of no picture")
        };
        rows.extend_from_slice(rgb);
    }
}

pub(crate) const LOOK: PlotLook = PlotLook {
    dots: crate::plot_picture::DOTS,
    default_mm: 0.25,
    lineweights: true,
    widths: 1.0,
    transparency: true,
    paper_on_top: true,
};

/// The sheet of 200 by 100 mm at 1:1.
pub(crate) const PLACE: PlotPlace = PlotPlace {
    origin: (0.0, 0.0),
    scale: POINTS_PER_MM,
    seen: [0.0, 0.0, 200.0 * POINTS_PER_MM, 100.0 * POINTS_PER_MM],
};

fn written(sheet: &SheetScene, look: &PlotLook) -> Vec<Mark> {
    let mut sink = Written::default();
    sheet.plot(&PLACE, look, &mut sink);
    sink.marks
}

/// What `scene` draws at a point a unit, its origin at (100, 100).
fn drawn(scene: &Scene) -> Vec<Mark> {
    let onto = Onto {
        middle: (0.0, 0.0),
        at: (100.0, 100.0),
        scale: 1.0,
        seen: [0.0, 0.0, 200.0, 200.0],
        tall: 200.0,
    };
    let mut sink = Written::default();
    plot_scene(scene, &onto, 1.0, &LOOK, &mut sink);
    sink.marks
}

fn to_plot(cad: &CadDocument, layout: u64) -> SheetScene {
    SheetScene::build_to_plot(cad.document(), layout, &a4(), None).unwrap()
}

/// The steps of every stroke, in millimetres.
fn steps(marks: &[Mark]) -> Vec<PlotStep> {
    let mm = |p: [f64; 2]| p.map(|v| (v / POINTS_PER_MM * 1e6).round() / 1e6);
    let strokes = marks.iter().filter_map(|m| match m {
        Mark::Stroke(_, _, _, path) => Some(path),
        _ => None,
    });
    strokes
        .flatten()
        .map(|step| match *step {
            PlotStep::Move(p) => PlotStep::Move(mm(p)),
            PlotStep::Line(p) => PlotStep::Line(mm(p)),
            PlotStep::Curve(p, q, r) => PlotStep::Curve(mm(p), mm(q), mm(r)),
            PlotStep::Close => PlotStep::Close,
        })
        .collect()
}

#[test]
fn a_viewport_is_clipped_and_true_to_its_scale() {
    // From (20, 25) to (120, 75) at 1:10.
    let window = SampleWindow {
        center: (70.0, 50.0),
        middle: (1000.0, 500.0),
        shows: 500.0,
        ..SampleWindow::default()
    };
    let (cad, layout, _) = sheet(vec![window], |cad| {
        cad.add_line(p(900.0, 500.0), p(1100.0, 600.0)).unwrap();
    });
    let marks = written(&to_plot(&cad, layout), &LOOK);
    let Mark::Enter(edge) = &marks[0] else {
        panic!("{marks:?}")
    };
    let mm = |v: f64| v * POINTS_PER_MM;
    assert_eq!(edge.len(), 1);
    assert_eq!(edge[0][0], [mm(20.0), mm(25.0)]);
    assert_eq!(edge[0][2], [mm(120.0), mm(75.0)]);
    // The model's line inside it, then its own edge on the paper.
    let inside = steps(&marks[..2]);
    assert_eq!(
        inside,
        [PlotStep::Move([60.0, 50.0]), PlotStep::Line([80.0, 60.0])]
    );
    assert_eq!(marks[2], Mark::Leave);
    assert_eq!(steps(&marks[3..]).len(), 5, "a closed rectangle");
    // The paper's own objects first when the page says so.
    let under = PlotLook {
        paper_on_top: false,
        ..LOOK
    };
    let marks = written(&to_plot(&cad, layout), &under);
    assert!(matches!(marks[0], Mark::Stroke(..)));
    assert_eq!(marks.last(), Some(&Mark::Leave));
}

#[test]
fn marks_say_their_layer_and_what_is_not_plotted_is_left_out() {
    let (cad, layout, _) = sheet(vec![window_at_one()], |cad| {
        let (walls, _) = cad.create_layer("Walls").unwrap();
        let (notes, _) = cad.create_layer("Notes").unwrap();
        cad.set_layer_plottable(notes, false).unwrap();
        for layer in [walls, notes] {
            let (id, _) = cad.add_line(p(-10.0, 0.0), p(10.0, 0.0)).unwrap();
            cad.set_entity_layer(&[id], layer).unwrap();
        }
    });
    let marks = written(&to_plot(&cad, layout), &LOOK);
    let layers: Vec<_> = marks
        .iter()
        .filter_map(|m| match m {
            Mark::Stroke(layer, ..) => Some(layer.as_deref()),
            _ => None,
        })
        .collect();
    assert_eq!(layers, [Some("Walls"), Some("0")], "and the edge on 0");
}

fn window_at_one() -> SampleWindow {
    SampleWindow {
        center: (100.0, 50.0),
        ..SampleWindow::default()
    }
}

#[test]
fn lines_are_as_wide_as_their_lineweight() {
    let mut doc = arq_core::Document::new();
    let layout = doc.sample_sheet("A-01", (200.0, 100.0));
    doc.sample_line_on(layout, (10.0, 10.0), (50.0, 10.0));
    let layer = doc.layers()[0].id();
    let width = |doc: &arq_core::Document, look: &PlotLook| {
        let sheet = SheetScene::build_to_plot(doc, layout, &a4(), None).unwrap();
        match &written(&sheet, look)[..] {
            [Mark::Stroke(_, ink, width, _)] => {
                assert_eq!(ink.rgb, [0; 3], "white is black on paper");
                (width / POINTS_PER_MM * 1000.0).round() / 1000.0
            }
            other => panic!("{other:?}"),
        }
    };
    assert_eq!(width(&doc, &LOOK), 0.25);
    doc.set_layer_lineweight(layer, "0.50 mm").unwrap();
    assert_eq!(width(&doc, &LOOK), 0.5);
    let half = PlotLook {
        widths: 0.5,
        ..LOOK
    };
    assert_eq!(width(&doc, &half), 0.25);
    let thin = PlotLook {
        lineweights: false,
        ..LOOK
    };
    assert_eq!(width(&doc, &thin), 0.05);
    doc.set_layer_lineweight(layer, "0.00 mm").unwrap();
    assert_eq!(width(&doc, &LOOK), 0.05, "the thinnest there is");
}

#[test]
fn a_circle_is_round_however_close() {
    let circle = Circle::new(p(0.0, 0.0), 50.0).unwrap();
    let scene = Scene::from_items(vec![hatch_tests::plain(Shape::Circle(circle), 7)]);
    let marks = drawn(&scene);
    let [Mark::Stroke(_, _, _, path)] = &marks[..] else {
        panic!("{marks:?}")
    };
    assert_eq!(path.last(), Some(&PlotStep::Close));
    let mut from = [0.0; 2];
    let mut turned = 0.0;
    for step in path {
        match *step {
            PlotStep::Move(p) => from = p,
            PlotStep::Curve(a, b, to) => {
                for i in 0..=20 {
                    let t = f64::from(i) / 20.0;
                    let at = |k: usize| {
                        let s = 1.0 - t;
                        s.powi(3) * from[k]
                            + 3.0 * s * s * t * a[k]
                            + 3.0 * s * t * t * b[k]
                            + t.powi(3) * to[k]
                    };
                    let r = (at(0) - 100.0).hypot(at(1) - 100.0);
                    assert!((r - 50.0).abs() < 5e-4, "{r}");
                }
                turned += 2.0 * ((to[0] - from[0]).hypot(to[1] - from[1]) / 100.0).asin();
                from = to;
            }
            PlotStep::Line(_) => panic!("no chord"),
            PlotStep::Close => {}
        }
    }
    assert!((turned - 2.0 * PI).abs() < 1e-9, "{turned}");
}

#[test]
fn a_dashed_arc_is_dashed_along_itself() {
    // Dashes of 10 with gaps of 5 along a circle 300 long: 20 of each.
    let radius = 300.0 / (2.0 * PI);
    let circle = Circle::new(p(0.0, 0.0), radius).unwrap();
    let mut cad = CadDocument::new();
    cad.load_linetypes(&[arq_core::LinetypeDefinition {
        name: "DASHED".to_owned(),
        description: String::new(),
        pattern: vec![10.0, -5.0],
        complex: Vec::new(),
    }])
    .unwrap();
    let layer = cad.document().current_layer().id();
    cad.set_layer_linetype(layer, "DASHED").unwrap();
    cad.add_circle(circle.center(), circle.radius()).unwrap();
    let marks = drawn(&Scene::build(cad.document()));
    let [Mark::Stroke(_, _, _, path)] = &marks[..] else {
        panic!("{marks:?}")
    };
    let began = |s: &&PlotStep| matches!(s, PlotStep::Move(_));
    assert_eq!(path.iter().filter(began).count(), 20);
    let ends = path.iter().filter_map(|s| match s {
        PlotStep::Move(p) | PlotStep::Curve(_, _, p) => Some(*p),
        _ => None,
    });
    for [x, y] in ends {
        let r = (x - 100.0).hypot(y - 100.0);
        assert!((r - radius).abs() < 1e-9, "{r}");
    }
}

#[test]
fn lines_that_meet_are_one_line_and_a_loop_is_closed() {
    let mut sink = Written::default();
    let mut strokes = Strokes::new(&mut sink);
    let black = PlotInk {
        rgb: [0; 3],
        opacity: 255,
    };
    strokes.style(None, black, PlotStroke::new(1.0, None));
    for w in [(0.0, 0.0), (9.0, 0.0), (9.0, 9.0), (0.0, 0.0)].windows(2) {
        strokes.line(w[0], w[1]);
    }
    strokes.line((20.0, 0.0), (30.0, 0.0));
    strokes.line((30.0, 0.0), (20.0, 0.0));
    strokes.flush();
    let Mark::Stroke(_, _, _, path) = &sink.marks[0] else {
        panic!()
    };
    use PlotStep::{Close, Line, Move};
    assert_eq!(
        path[..4],
        [Move([0.0, 0.0]), Line([9.0, 0.0]), Line([9.0, 9.0]), Close]
    );
    assert_eq!(path[4..].len(), 4, "there and back is closed: {path:?}");
}

#[test]
fn what_is_translucent_is_a_mark_for_each_object() {
    let half = PlotInk {
        rgb: [0; 3],
        opacity: 128,
    };
    let count = |ink: PlotInk| {
        let mut sink = Written::default();
        let mut strokes = Strokes::new(&mut sink);
        for i in 0..3 {
            strokes.style(None, ink, PlotStroke::new(1.0, None));
            strokes.line((0.0, f64::from(i)), (9.0, 5.0));
            strokes.end_object();
        }
        strokes.flush();
        sink.marks.len()
    };
    assert_eq!(count(half), 3);
    assert_eq!(
        count(PlotInk {
            opacity: 255,
            ..half
        }),
        1
    );
}

#[test]
fn fills_go_first_then_patterns_then_lines() {
    let marks = drawn(&hatch_tests::gradients());
    let kinds: Vec<_> = marks
        .iter()
        .map(|m| match m {
            Mark::Fill(..) => "fill",
            Mark::Shade(..) => "shade",
            Mark::Stroke(..) => "stroke",
            _ => "other",
        })
        .collect();
    assert_eq!(kinds, ["fill", "shade", "shade", "fill", "stroke"]);
    let Mark::Shade(255, triangles) = &marks[1] else {
        panic!()
    };
    // From red at its left edge, (60, 110), to blue at its right one.
    for t in triangles {
        for (corner, color) in t.corners.iter().zip(t.colors) {
            let part = (corner[0] - 60.0) / 80.0;
            let red = f64::from(color[0]) / 255.0;
            assert!((red - (1.0 - part)).abs() < 0.02, "{corner:?} {color:?}");
        }
    }
}

#[test]
fn a_hole_stays_open_and_a_fine_pattern_is_a_tone() {
    let marks = drawn(&hatch_tests::too_fine());
    assert!(
        marks.iter().any(|m| matches!(m, Mark::Stroke(..))),
        "lines a point apart can be told apart on paper"
    );
    // Seen a hundred times as small they cannot.
    let onto = Onto {
        middle: (0.0, 0.0),
        at: (100.0, 100.0),
        scale: 0.01,
        seen: [0.0, 0.0, 200.0, 200.0],
        tall: 200.0,
    };
    let mut sink = Written::default();
    plot_scene(&hatch_tests::too_fine(), &onto, 1.0, &LOOK, &mut sink);
    let kinds: Vec<_> = sink
        .marks
        .iter()
        .map(|m| matches!(m, Mark::Fill(..)))
        .collect();
    assert_eq!(kinds, [true, true, false], "two tones and the red line");
}

#[test]
fn far_coordinates_lose_nothing() {
    // A drawing 500 km from its origin, at 1:1.
    let (x, y) = (500_000.0, 4_000_000.0);
    let window = SampleWindow {
        center: (100.0, 50.0),
        middle: (x, y),
        ..SampleWindow::default()
    };
    let (cad, layout, _) = sheet(vec![window], |cad| {
        cad.add_line(p(x, y), p(x + 0.125, y + 0.25)).unwrap();
        // One that reaches far out of the paper is cut near it.
        cad.add_line(p(x, y + 1.0), p(x + 1e9, y + 1.0)).unwrap();
    });
    let marks = written(&to_plot(&cad, layout), &LOOK);
    let steps = steps(&marks[..2]);
    assert_eq!(
        steps[..2],
        [
            PlotStep::Move([100.0, 50.0]),
            PlotStep::Line([100.125, 50.25])
        ]
    );
    let PlotStep::Line([end, _]) = steps[3] else {
        panic!("{steps:?}")
    };
    assert!((150.0..160.0).contains(&end), "{end}");
}

/// What a sheet with a red dashed line and a green one, both from (10, 50)
/// to (40, 50), draws with a table that says `value` of red.
fn with_a_table(values: &[(PlotStyleValue, i32)]) -> Written {
    let mut table = arq_core::PlotStyleTable::plain();
    for (value, number) in values {
        assert!(table.set_value(1, *value, *number));
    }
    let (mut cad, layout, _) = sheet(Vec::new(), |_| {});
    cad.load_linetypes(&[arq_core::LinetypeDefinition {
        name: "DASHED".to_owned(),
        description: String::new(),
        pattern: vec![10.0, -5.0],
        complex: Vec::new(),
    }])
    .unwrap();
    let layer = cad.document().current_layer().id();
    cad.set_layer_linetype(layer, "DASHED").unwrap();
    cad.bring_to_front(arq_core::Space::Layout(layout)).unwrap();
    for color in [1, 3] {
        let (id, _) = cad.add_line(p(10.0, 50.0), p(40.0, 50.0)).unwrap();
        cad.set_entity_color(&[id], Color::Index(color)).unwrap();
    }
    let table = Some(Arc::new(table));
    let sheet = SheetScene::build_to_plot(cad.document(), layout, &a4(), table).unwrap();
    let mut sink = Written::default();
    sheet.plot(&PLACE, &LOOK, &mut sink);
    sink
}

fn pieces(mark: &Mark) -> usize {
    let steps = steps(std::slice::from_ref(mark));
    let began = |s: &&PlotStep| matches!(s, PlotStep::Move(_));
    steps.iter().filter(began).count()
}

#[test]
fn a_tables_linetype_takes_the_place_of_the_objects() {
    let plain = with_a_table(&[]);
    let own = pieces(&plain.marks[0]);
    assert!(own > 1 && pieces(&plain.marks[1]) == own);
    // Whole, in one color; the other keeps its own.
    let solid = with_a_table(&[(PlotStyleValue::Linetype, 0)]);
    assert_eq!((pieces(&solid.marks[0]), pieces(&solid.marks[1])), (1, own));
    // Dashes of 3 mm and gaps of 1.5: seven of them in 30 mm of paper.
    let dashed = with_a_table(&[(PlotStyleValue::Linetype, 1)]);
    assert_eq!(pieces(&dashed.marks[0]), 7);
    let first = steps(&dashed.marks[..1]);
    let [PlotStep::Move([a, _]), .., PlotStep::Line([b, _])] = first[..] else {
        panic!("{first:?}")
    };
    assert_eq!((a, b), (10.0, 40.0), "from end to end");
    let dash = |i: usize| match (first[i], first[i + 1]) {
        (PlotStep::Move(a), PlotStep::Line(b)) => b[0] - a[0],
        _ => panic!("{first:?}"),
    };
    assert!((dash(2) - 3.0).abs() < 1e-6, "{first:?}");
}

#[test]
fn a_dot_is_as_long_as_it_is_wide() {
    let long = |end| {
        let dots = [(PlotStyleValue::Linetype, 2), (PlotStyleValue::End, end)];
        let drawn = with_a_table(&dots);
        let steps = steps(&drawn.marks[..1]);
        let [PlotStep::Move(a), PlotStep::Line(b)] = steps[2..4] else {
            panic!("{steps:?}")
        };
        (b[0] - a[0], drawn.strokes[0].width / POINTS_PER_MM)
    };
    let (butt, width) = long(0);
    assert!((butt - width).abs() < 1e-6, "{butt} {width}");
    let (square, width) = long(1);
    assert!(square < width / 4.0, "its ends make it as long: {square}");
}

#[test]
fn a_tables_linetype_is_as_long_at_any_scale() {
    // At 1:10: 30 mm of paper are 300 of the model.
    let window = SampleWindow {
        center: (70.0, 50.0),
        middle: (1000.0, 500.0),
        shows: 500.0,
        ..SampleWindow::default()
    };
    let (cad, layout, _) = sheet(vec![window], |cad| {
        let (id, _) = cad.add_line(p(800.0, 500.0), p(1100.0, 500.0)).unwrap();
        cad.set_entity_color(&[id], Color::Index(1)).unwrap();
    });
    let mut table = arq_core::PlotStyleTable::plain();
    assert!(table.set_value(1, PlotStyleValue::Linetype, 1));
    let table = Some(Arc::new(table));
    let sheet = SheetScene::build_to_plot(cad.document(), layout, &a4(), table).unwrap();
    let marks = written(&sheet, &LOOK);
    let line = marks.iter().find(|m| matches!(m, Mark::Stroke(..)));
    assert_eq!(pieces(line.unwrap()), 7);
}

#[test]
fn a_tables_ends_and_corners_reach_the_paper() {
    let ends = |values: &[_]| {
        let drawn = with_a_table(values);
        drawn
            .strokes
            .iter()
            .map(|s| (s.end, s.join))
            .collect::<Vec<_>>()
    };
    let own = (PlotEnd::Square, PlotJoin::Miter);
    assert_eq!(ends(&[]), [own, own]);
    assert_eq!(
        ends(&[(PlotStyleValue::End, 0), (PlotStyleValue::Join, 2)]),
        [(PlotEnd::Butt, PlotJoin::Round), own]
    );
}
