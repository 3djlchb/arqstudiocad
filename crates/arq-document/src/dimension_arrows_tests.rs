//! Tests of the arrowheads' own color (a submodule of `dimension_arrows`).

use arq_geometry::{Geometry2, Line, Point2};

use super::*;
use crate::dimension_properties::DimensionProperty;
use crate::dimension_style_settings::{DimensionStyleSettings, SamplePart};
use crate::dimensions::{DimensionSpec, RadialDimensionSpec};
use crate::drawing::Shape;
use crate::entity::EntityId;

const RED: Color = Color::Index(1);
const ORANGE: Color = Color::Rgb {
    r: 255,
    g: 128,
    b: 0,
};

fn p(x: f64, y: f64) -> Point2 {
    Point2::new(x, y).unwrap()
}

/// A dimension from (0, 0) to (`length`, 0), its line at y = 20.
fn dimension(doc: &mut Document, length: f64) -> EntityId {
    doc.add_dimension(&DimensionSpec {
        aligned: false,
        first: p(0.0, 0.0),
        second: p(length, 0.0),
        location: p(length / 2.0, 20.0),
        rotation: 0.0,
        text: None,
        text_angle: None,
    })
    .unwrap()[0]
}

fn change(doc: &mut Document, f: impl FnOnce(&mut DimensionStyleSettings)) {
    let mut s = doc.dimension_style_settings("ISO-25").unwrap();
    f(&mut s);
    doc.set_dimension_style("ISO-25", &s).unwrap();
}

/// What dimension `id`'s block holds, each with its color as the codec
/// keeps it.
fn block(doc: &Document, id: EntityId) -> Vec<EntityType> {
    let Some(EntityType::Dimension(d)) = doc.cad().get_entity(Handle::new(id)) else {
        panic!("a dimension");
    };
    doc.cad()
        .entities_in_block(&d.base().block_name)
        .cloned()
        .collect()
}

/// How many of `parts` are in `color`.
fn colored(parts: &[EntityType], color: Color) -> usize {
    let codec = color_to_codec(color);
    parts
        .iter()
        .filter(|e| e.as_entity().common().color == codec)
        .count()
}

/// `shapes` without the lines another of them covers, as the dimension
/// line does the one an arrow's block brings behind it.
pub(crate) fn uncovered(shapes: Vec<Shape>) -> Vec<Shape> {
    let line = |shape: &Shape| match shape {
        Shape::Line(l) => Some(*l),
        _ => None,
    };
    let covers = |long: &Line, short: &Line| {
        long.length() > short.length() + 1e-9
            && [short.start(), short.end()]
                .into_iter()
                .all(|p| Geometry2::Line(*long).distance_to(p) < 1e-9)
    };
    let lines: Vec<Line> = shapes.iter().filter_map(line).collect();
    let hidden = |s: &Shape| line(s).is_some_and(|l| lines.iter().any(|o| covers(o, &l)));
    shapes.into_iter().filter(|s| !hidden(s)).collect()
}

/// What dimension `id` draws, its arrows' blocks included, rounded and
/// without colors.
fn drawn(doc: &Document, id: EntityId) -> Vec<String> {
    let shapes = doc.drawing(id).unwrap().into_iter().map(|item| item.shape);
    let mut shapes: Vec<String> = uncovered(shapes.collect())
        .iter()
        .map(|shape| format!("{shape:.6?}"))
        .collect();
    shapes.sort_unstable();
    shapes
}

#[test]
fn a_color_s_word_reads_back() {
    for color in [RED, ORANGE, Color::ByLayer, Color::Index(255)] {
        assert_eq!(read_color(&color_word(color).unwrap()), Some(color));
    }
    for word in ["0", "256", "1-2", "1-2-3-4", "", "red", "-1"] {
        assert_eq!(read_color(word), None, "{word:?}");
    }
    // ByBlock, in an arrow's block, is the dimension line's.
    assert_eq!(own_color(Some(Color::ByBlock)), None);
    assert_eq!(own_color(Some(RED)), Some(RED));
}

#[test]
fn the_arrows_take_the_color_and_nothing_else_does() {
    let mut doc = Document::new();
    let id = dimension(&mut doc, 100.0);
    let before = doc.cad().block_records.len();
    let plain = drawn(&doc, id);
    change(&mut doc, |s| s.arrow_color = Some(RED));
    let parts = block(&doc, id);
    assert_eq!(colored(&parts, RED), 2, "the two arrows alone");
    assert!(
        parts
            .iter()
            .filter(|e| matches!(e, EntityType::Solid(_)))
            .all(|e| e.as_entity().common().color == color_to_codec(RED))
    );
    assert_eq!(drawn(&doc, id), plain, "drawn where they were");
    // One block for both, named by the style and its header.
    assert_eq!(doc.cad().block_records.len(), before + 1);
    let record = doc.cad().block_records.get("Arrow_ClosedFilled_1").unwrap();
    let style = doc.cad().dim_styles.get("ISO-25").unwrap();
    assert_eq!(
        [style.dimblk, style.dimblk1, style.dimblk2],
        [record.handle; 3]
    );
    assert!(!style.dimsah);
    assert_eq!(doc.cad().header.dim_arrow_block, "Arrow_ClosedFilled_1");
    let s = doc.dimension_style_settings("ISO-25").unwrap();
    assert_eq!(s.arrows, [String::new(), String::new()]);
    assert_eq!(s.arrow_color, Some(RED));
    // Back to the line's: AutoCAD's own arrow, which has no block.
    change(&mut doc, |s| s.arrow_color = None);
    assert_eq!(colored(&block(&doc, id), RED), 0);
    let style = doc.cad().dim_styles.get("ISO-25").unwrap();
    assert_eq!([style.dimblk1, style.dimblk2], [Handle::NULL; 2]);
}

#[test]
fn every_arrow_is_drawn_as_the_plain_one_in_every_dimension() {
    for name in DIMENSION_ARROWS {
        let [plain, own] = [None, Some(ORANGE)].map(|color| {
            let mut doc = Document::new();
            // One with its arrows inside, one with them outside, a radius.
            let ids = [
                dimension(&mut doc, 100.0),
                dimension(&mut doc, 3.0),
                doc.add_radial_dimension(
                    &RadialDimensionSpec {
                        diameter: false,
                        center: p(0.0, 0.0),
                        radius: 20.0,
                        location: p(30.0, 30.0),
                        text: None,
                        text_angle: None,
                    },
                    None,
                )
                .unwrap()[0],
            ];
            change(&mut doc, |s| {
                s.arrows = [name.to_owned(), name.to_owned()];
                s.line_extension = 1.0;
                s.arrow_color = color;
            });
            let s = doc.dimension_style_settings("ISO-25").unwrap();
            assert_eq!(s.arrows, [name, name]);
            let kept = color.filter(|_| name != "_NONE");
            assert_eq!(s.arrow_color, kept, "{name}");
            let arrows = |id| colored(&block(&doc, id), ORANGE);
            assert_eq!(
                ids.map(arrows).iter().all(|&n| n > 0),
                kept.is_some(),
                "{name}"
            );
            ids.map(|id| drawn(&doc, id))
        });
        assert_eq!(plain, own, "{name}");
    }
}

#[test]
fn an_arrow_s_block_is_what_autocad_needs_to_draw_it() {
    let mut doc = Document::new();
    change(&mut doc, |s| {
        s.arrows = ["_OPEN".to_owned(), "_ARCHTICK".to_owned()];
        s.arrow_color = Some(ORANGE);
    });
    // In a dimension its sides are not in the dimension line's linetype,
    // as those of a block are not.
    let id = dimension(&mut doc, 100.0);
    let linetypes: HashSet<String> = block(&doc, id)
        .iter()
        .filter(|e| e.as_entity().common().color == color_to_codec(ORANGE))
        .map(|e| e.as_entity().common().linetype.clone())
        .collect();
    assert_eq!(linetypes, HashSet::from(["ByLayer".to_owned()]));
    let holds =
        |name: &str| -> Vec<EntityType> { doc.cad().entities_in_block(name).cloned().collect() };
    let style = doc.cad().dim_styles.get("ISO-25").unwrap();
    assert!(style.dimsah, "two arrows");
    // Its sides in its color, and the line behind it in the dimension's.
    let open = holds("Arrow_Open_255-128-0");
    assert_eq!(open.len(), 3);
    assert_eq!(colored(&open, ORANGE), 2);
    assert!(open.iter().any(|e| matches!(e, EntityType::Line(l)
        if l.common.color == acadrust::Color::ByBlock
            && (l.start.x, l.start.y, l.end.x, l.end.y) == (-1.0, 0.0, 0.0, 0.0))));
    let tick = holds("Arrow_ArchTick_255-128-0");
    assert_eq!((tick.len(), colored(&tick, ORANGE)), (2, 1));
    assert_eq!(tail(&tick), Some((-1.0, 0.0)), "a block: the line stops");
}

/// From where to where the dimension line goes in an arrow's block, along
/// X: ByBlock, and in the arrow's axis.
fn tail(parts: &[EntityType]) -> Option<(f64, f64)> {
    parts.iter().find_map(|e| match e {
        EntityType::Line(l)
            if l.common.color == acadrust::Color::ByBlock && l.start.y == 0.0 && l.end.y == 0.0 =>
        {
            Some((l.start.x, l.end.x))
        }
        _ => None,
    })
}

#[test]
fn autocads_arrows_have_the_blocks_progecad_makes() {
    let mut doc = Document::new();
    let mut holds = |arrow: &str, block: &str| -> Vec<EntityType> {
        doc.arrow_block_handle(arrow).unwrap();
        doc.cad().entities_in_block(block).cloned().collect()
    };
    let (open, closed) = (holds("_OPEN", "_Open"), holds("_CLOSED", "_Closed"));
    assert_eq!((open.len(), tail(&open)), (3, Some((-1.0, 0.0))));
    assert_eq!((closed.len(), tail(&closed)), (4, Some((-1.0, 0.0))));
    let dot = holds("_DOT", "_Dot");
    assert_eq!((dot.len(), tail(&dot)), (2, Some((-1.0, -0.5))));
    // As wide as the arrow is long.
    assert!(dot.iter().any(|e| matches!(e, EntityType::LwPolyline(l)
        if l.constant_width == 0.5 && l.vertices[0].location.x == -0.25)));
    // The line goes through these by itself.
    for (arrow, block) in [("_OBLIQUE", "_Oblique"), ("_ARCHTICK", "_ArchTick")] {
        assert_eq!(holds(arrow, block).len(), 1, "{arrow}");
    }
}

#[test]
fn the_line_runs_through_a_closed_arrow() {
    let mut doc = Document::new();
    let id = dimension(&mut doc, 100.0);
    let ends = |doc: &Document, id| -> Vec<f64> {
        let on_the_line = |e: &EntityType| match e {
            EntityType::Line(l) if l.start.y == 20.0 && l.end.y == 20.0 => Some(l.end.x),
            _ => None,
        };
        block(doc, id).iter().filter_map(on_the_line).collect()
    };
    let short = ends(&doc, id);
    assert!(!short.contains(&100.0), "{short:?}");
    change(&mut doc, |s| {
        s.arrows = ["_CLOSED".to_owned(), "_CLOSED".to_owned()];
    });
    let whole = ends(&doc, id);
    assert!(whole.contains(&100.0), "{whole:?}");
}

#[test]
fn arrows_that_take_no_color_leave_it_out() {
    let mut doc = Document::new();
    let id = dimension(&mut doc, 100.0);
    change(&mut doc, |s| {
        s.arrows = ["_NONE".to_owned(), "_NONE".to_owned()];
        s.arrow_color = Some(RED);
    });
    let s = doc.dimension_style_settings("ISO-25").unwrap();
    assert_eq!(s.arrow_color, None);
    // With one of them, the other has it.
    change(&mut doc, |s| {
        s.arrows[1] = "_DOT".to_owned();
        s.arrow_color = Some(RED);
    });
    let s = doc.dimension_style_settings("ISO-25").unwrap();
    assert_eq!(s.arrows, ["_NONE", "_DOT"]);
    assert_eq!(s.arrow_color, Some(RED));
    assert_eq!(colored(&block(&doc, id), RED), 1);
    // ByBlock is the line's color: no block.
    change(&mut doc, |s| s.arrow_color = Some(Color::ByBlock));
    let s = doc.dimension_style_settings("ISO-25").unwrap();
    assert_eq!(s.arrow_color, None);
    // As it already was: nothing to undo.
    let mut same = s;
    same.arrow_color = Some(Color::ByBlock);
    doc.begin_change().unwrap();
    doc.set_dimension_style("ISO-25", &same).unwrap();
    assert!(doc.commit_change().unwrap().summary().is_empty());
}

#[test]
fn a_block_changed_since_is_a_block_like_any_other() {
    let mut doc = Document::new();
    let id = dimension(&mut doc, 100.0);
    change(&mut doc, |s| s.arrow_color = Some(RED));
    let part = doc
        .cad()
        .entities_in_block("Arrow_ClosedFilled_1")
        .next()
        .unwrap()
        .as_entity()
        .handle();
    doc.cad_mut()
        .get_entity_mut(part)
        .unwrap()
        .as_entity_mut()
        .common_mut()
        .color = color_to_codec(ORANGE);
    let s = doc.dimension_style_settings("ISO-25").unwrap();
    assert_eq!(s.arrows, ["Arrow_ClosedFilled_1", "Arrow_ClosedFilled_1"]);
    assert_eq!(s.arrow_color, None);
    // Never written over: an arrow that needs its name is refused, and
    // nothing changes, not even the other arrow's block made.
    let blocks = doc.cad().block_records.len();
    let mut wanted = s.clone();
    wanted.arrows = ["_OPEN".to_owned(), String::new()];
    wanted.arrow_color = Some(RED);
    assert!(doc.set_dimension_style("ISO-25", &wanted).is_err());
    assert_eq!(doc.dimension_style_settings("ISO-25").unwrap(), s);
    assert_eq!(doc.cad().block_records.len(), blocks);
    // Changed in something else, the dimension takes the block as it is.
    change(&mut doc, |s| s.arrow_size = 3.0);
    assert!(
        block(&doc, id)
            .iter()
            .any(|e| matches!(e, EntityType::Insert(i) if i.block_name == "Arrow_ClosedFilled_1"))
    );
}

#[test]
fn a_block_partly_in_another_color_is_not_that_arrow() {
    let mut doc = Document::new();
    change(&mut doc, |s| {
        s.arrows = ["_OPEN".to_owned(), "_OPEN".to_owned()];
        s.arrow_color = Some(RED);
    });
    assert_eq!(
        colored_arrow(doc.cad(), "arrow_open_1"),
        Some(("_OPEN", RED))
    );
    let side = doc
        .cad()
        .entities_in_block("Arrow_Open_1")
        .find(|e| e.as_entity().common().color == color_to_codec(RED))
        .unwrap()
        .as_entity()
        .handle();
    let entity = doc.cad_mut().get_entity_mut(side).unwrap();
    entity.as_entity_mut().common_mut().color = color_to_codec(ORANGE);
    assert_eq!(colored_arrow(doc.cad(), "Arrow_Open_1"), None);
}

#[test]
fn two_colors_leave_each_arrow_its_block() {
    let mut doc = Document::new();
    change(&mut doc, |s| s.arrow_color = Some(RED));
    change(&mut doc, |s| s.arrow_color = Some(ORANGE));
    let cad = doc.cad();
    let [red, orange] = ["Arrow_ClosedFilled_1", "Arrow_ClosedFilled_255-128-0"].map(String::from);
    let read = |a: &String, b: &String| arrows_and_color(cad, &[a.clone(), b.clone()]);
    assert_eq!(
        read(&red, &orange),
        ([red.clone(), orange.clone()], None),
        "two colors"
    );
    let plain = String::new();
    assert_eq!(read(&red, &plain), ([red.clone(), plain.clone()], None));
    assert_eq!(read(&red, &red), ([plain.clone(), plain], Some(RED)));
}

#[test]
fn a_dimension_s_own_arrow_keeps_the_color() {
    let mut doc = Document::new();
    let id = dimension(&mut doc, 100.0);
    change(&mut doc, |s| s.arrow_color = Some(RED));
    let props = doc.dimension_properties(id).unwrap();
    assert_eq!(props.arrows, [String::new(), String::new()]);
    doc.set_dimension_property(id, &DimensionProperty::Arrow(1, "_OPEN".to_owned()))
        .unwrap();
    let props = doc.dimension_properties(id).unwrap();
    assert_eq!(props.arrows, ["", "_OPEN"]);
    assert_eq!(colored(&block(&doc, id), RED), 3, "a solid and two lines");
    // Through none, which has no color, it is the other end's.
    for name in ["_NONE", "_DOT"] {
        doc.set_dimension_property(id, &DimensionProperty::Arrow(1, name.to_owned()))
            .unwrap();
    }
    assert_eq!(doc.dimension_properties(id).unwrap().arrows, ["", "_DOT"]);
    assert_eq!(colored(&block(&doc, id), RED), 2);
}

#[test]
fn an_arrow_a_style_or_a_dimension_names_is_not_purged() {
    let mut doc = Document::new();
    let id = dimension(&mut doc, 100.0);
    change(&mut doc, |s| s.arrow_color = Some(RED));
    assert_eq!(doc.unused_blocks(), Vec::<String>::new());
    doc.set_dimension_property(id, &DimensionProperty::Arrow(1, "_OPEN".to_owned()))
        .unwrap();
    // The style back to plain: the dimension's own arrow still is.
    change(&mut doc, |s| s.arrow_color = None);
    assert_eq!(doc.unused_blocks(), ["Arrow_ClosedFilled_1"]);
    doc.purge_blocks(&["Arrow_ClosedFilled_1".to_owned()], false)
        .unwrap();
    assert_eq!(doc.dimension_properties(id).unwrap().arrows, ["", "_OPEN"]);
    // Each end by itself: a plain one stays plain.
    doc.set_dimension_property(id, &DimensionProperty::Arrow(0, "_OPEN".to_owned()))
        .unwrap();
    assert_eq!(colored(&block(&doc, id), RED), 2, "the second's sides");
}

#[test]
fn the_sample_tells_the_arrows_from_the_line() {
    let mut doc = Document::new();
    let count = |doc: &Document, s: Option<&DimensionStyleSettings>| {
        let sample = doc.dimension_style_sample("ISO-25", s).unwrap();
        let of = |part| sample.pieces.iter().filter(|p| p.part == part).count();
        (of(SamplePart::Arrow), of(SamplePart::Line))
    };
    let plain = count(&doc, None);
    assert!(plain.0 >= 7 && plain.1 > 0, "{plain:?}");
    // Not set yet, and set: the same pieces.
    let mut s = doc.dimension_style_settings("ISO-25").unwrap();
    s.arrow_color = Some(RED);
    assert_eq!(count(&doc, Some(&s)), plain);
    doc.set_dimension_style("ISO-25", &s).unwrap();
    assert_eq!(count(&doc, None), plain);
    // Ticks AutoCAD's block of which the drawing has, too.
    change(&mut doc, |s| {
        s.arrow_color = None;
        s.arrows = ["_ARCHTICK".to_owned(), "_ARCHTICK".to_owned()];
    });
    assert!(count(&doc, None).0 >= 7);
}

#[test]
fn the_color_is_saved_and_read_back() {
    let mut doc = Document::new();
    let id = dimension(&mut doc, 100.0);
    change(&mut doc, |s| {
        s.arrows = [String::new(), "_OPEN".to_owned()];
        s.arrow_color = Some(ORANGE);
    });
    let expected = drawn(&doc, id);
    let folder = tempfile::tempdir().unwrap();
    for name in ["saved.dwg", "saved.dxf"] {
        let path = folder.path().join(name);
        doc.save(&path).unwrap();
        let mut back = Document::open(&path).unwrap();
        let s = back.dimension_style_settings("ISO-25").unwrap();
        assert_eq!(s.arrows, ["", "_OPEN"], "{name}");
        assert_eq!(s.arrow_color, Some(ORANGE), "{name}");
        assert_eq!(drawn(&back, id), expected, "{name}");
        assert_eq!(colored(&block(&back, id), ORANGE), 3, "{name}");
        // And made again from what was read.
        change(&mut back, |s| s.text_height = 3.0);
        assert_eq!(colored(&block(&back, id), ORANGE), 3, "{name}");
    }
}
