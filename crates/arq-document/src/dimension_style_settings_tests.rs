//! Tests of a dimension style's settings (a submodule of
//! `dimension_style_settings`).

use super::*;
use crate::dimensions::DimensionSpec;
use arq_geometry::Point2;

fn p(x: f64, y: f64) -> Point2 {
    Point2::new(x, y).unwrap()
}

fn dimension(doc: &mut Document) -> u64 {
    doc.add_dimension(&DimensionSpec {
        aligned: false,
        first: p(0.0, 0.0),
        second: p(100.0, 0.0),
        location: p(50.0, 20.0),
        rotation: 0.0,
        text: None,
        text_angle: None,
    })
    .unwrap()[0]
}

/// The heights of the texts in dimension `id`'s block.
fn text_heights(doc: &Document, id: u64) -> Vec<f64> {
    let Some(EntityType::Dimension(d)) = doc.cad().get_entity(Handle::new(id)) else {
        panic!("a dimension");
    };
    doc.cad()
        .entities_in_block(&d.base().block_name)
        .filter_map(|e| match e {
            EntityType::MText(m) => Some(m.height),
            _ => None,
        })
        .collect()
}

#[test]
fn a_new_drawing_s_iso25_reads_as_autocad_s_dialog_shows_it() {
    let doc = Document::new();
    let s = doc.dimension_style_settings("iso-25").unwrap();
    assert!((s.text_height - 2.5).abs() < 1e-12);
    assert!((s.arrow_size - 2.5).abs() < 1e-12);
    assert!((s.line_increment - 3.75).abs() < 1e-12);
    assert_eq!(s.separator, ',');
    assert_eq!(s.text_above, 1);
    assert_eq!(s.fit, 3);
    assert_eq!(s.arrows, [String::new(), String::new()]);
    assert_eq!(s.line_linetype, "ByBlock");
    assert_eq!(s.line_color, Color::ByBlock);
    assert_eq!(s.text_style, "Standard");
    assert!(doc.dimension_style_settings("Nada").is_err());
}

#[test]
fn ok_sets_the_style_and_makes_its_dimensions_again() {
    let mut doc = Document::new();
    let id = dimension(&mut doc);
    assert_eq!(text_heights(&doc, id), [2.5]);
    let mut s = doc.dimension_style_settings("ISO-25").unwrap();
    s.text_height = 5.0;
    s.arrows = ["_OPEN".to_owned(), "_DOT".to_owned()];
    s.line_color = Color::Rgb {
        r: 10,
        g: 20,
        b: 30,
    };
    s.separator = '.';
    s.fit = 1;
    doc.set_dimension_style("ISO-25", &s).unwrap();
    assert_eq!(doc.dimension_style_settings("ISO-25").unwrap(), s);
    assert_eq!(text_heights(&doc, id), [5.0], "made again");
    // Current: the header takes it, so no override shows.
    assert!((doc.cad().header.dim_text_height - 5.0).abs() < 1e-12);
    let style = doc.cad().dim_styles.get("ISO-25").unwrap();
    assert!(style.dimsah, "two arrows");
    assert_eq!(style.dimblk1_name, "_Open");
    assert!(
        doc.cad().block_records.get("_Dot").is_some(),
        "made as AutoCAD makes it"
    );
    assert_eq!(
        style.dimclrd_true_color,
        Some(acadrust::Color::Rgb {
            r: 10,
            g: 20,
            b: 30
        })
    );
}

#[test]
fn values_autocad_refuses_change_nothing() {
    let mut doc = Document::new();
    let now = doc.dimension_style_settings("ISO-25").unwrap();
    type Change = Box<dyn Fn(&mut DimensionStyleSettings)>;
    let wrong: Vec<Change> = vec![
        Box::new(|s| s.text_height = -1.0),
        Box::new(|s| s.arrow_size = f64::NAN),
        Box::new(|s| s.length_factor = 0.0),
        Box::new(|s| s.fit = 4),
        Box::new(|s| s.decimals = 9),
        Box::new(|s| s.separator = ';'),
        Box::new(|s| s.text_style = "Nada".to_owned()),
        Box::new(|s| s.line_linetype = "Nada".to_owned()),
        Box::new(|s| s.arrows[1] = "Nada".to_owned()),
    ];
    for (i, change) in wrong.iter().enumerate() {
        let mut s = now.clone();
        change(&mut s);
        assert!(doc.set_dimension_style("ISO-25", &s).is_err(), "{i}");
    }
    assert_eq!(doc.dimension_style_settings("ISO-25").unwrap(), now);
}

#[test]
fn a_style_not_current_leaves_the_header_and_other_styles_dimensions() {
    let mut doc = Document::new();
    let id = dimension(&mut doc);
    doc.create_dimension_style("Planos", Some("ISO-25"))
        .unwrap();
    let mut s = doc.dimension_style_settings("Planos").unwrap();
    s.text_height = 7.0;
    doc.set_dimension_style("Planos", &s).unwrap();
    assert!((doc.cad().header.dim_text_height - 2.5).abs() < 1e-12);
    assert_eq!(text_heights(&doc, id), [2.5]);
}

#[test]
fn the_preview_draws_values_not_set_and_leaves_the_drawing() {
    let doc = Document::new();
    let set = doc.dimension_style_sample("ISO-25", None).unwrap();
    let mut s = doc.dimension_style_settings("ISO-25").unwrap();
    assert_eq!(doc.dimension_style_sample("ISO-25", Some(&s)).unwrap(), set);
    s.text_height = 5.0;
    let bigger = doc.dimension_style_sample("ISO-25", Some(&s)).unwrap();
    assert_ne!(bigger, set);
    // The sample keeps its size: only what the value changes grows.
    assert_eq!(bigger.pieces[..5], set.pieces[..5]);
    assert!((doc.cad().dim_styles.get("ISO-25").unwrap().dimtxt - 2.5).abs() < 1e-12);
}

#[test]
fn the_sample_tells_whose_each_piece_is_and_its_linetype() {
    let doc = Document::new();
    let mut s = doc.dimension_style_settings("ISO-25").unwrap();
    s.line_linetype = "Continuous".to_owned();
    s.ext_linetypes = ["ByLayer".to_owned(), "ByBlock".to_owned()];
    // The parts are told whatever the colors, even one color for all.
    let red = crate::entity::Color::Index(1);
    (s.line_color, s.ext_color, s.text_color) = (red, red, red);
    let sample = doc.dimension_style_sample("ISO-25", Some(&s)).unwrap();
    let linetypes = |part: SamplePart| {
        let mut names: Vec<_> = sample
            .pieces
            .iter()
            .filter(|p| p.part == part && matches!(p.shape, Shape::Line(_)))
            .map(|p| p.linetype.as_str())
            .collect();
        names.sort_unstable();
        names.dedup();
        names
    };
    assert_eq!(sample.pieces[..5].len(), 5);
    assert!(
        sample.pieces[..5]
            .iter()
            .all(|p| p.part == SamplePart::Object)
    );
    assert!(
        sample.pieces[5..]
            .iter()
            .all(|p| p.part != SamplePart::Object)
    );
    assert!(linetypes(SamplePart::Line).contains(&"Continuous"));
    assert_eq!(linetypes(SamplePart::Extension), ["ByBlock", "ByLayer"]);
    assert!(!linetypes(SamplePart::Text).is_empty(), "its letters");
    // The arrows are filled, and told from the dimension line.
    let filled = |p: &&SamplePiece| matches!(p.shape, Shape::Triangle(_));
    assert!(sample.pieces.iter().filter(filled).count() >= 7);
    assert!(
        sample
            .pieces
            .iter()
            .filter(filled)
            .all(|p| p.part == SamplePart::Arrow)
    );
}

#[test]
fn the_sample_gives_its_texts_to_draw_in_their_own_font() {
    let doc = Document::new();
    let mut s = doc.dimension_style_settings("ISO-25").unwrap();
    s.text_height = 4.0;
    s.postfix = "<> mm".to_owned();
    let sample = doc.dimension_style_sample("ISO-25", Some(&s)).unwrap();
    let says: Vec<_> = sample.texts.iter().map(|t| t.text.as_str()).collect();
    assert_eq!(says, ["18 mm", "18 mm", "21,63 mm", "56°", "R9 mm"]);
    assert!(sample.texts.iter().all(|t| (t.height - 4.0).abs() < 1e-12));
    // The vertical dimension's reads upwards, left of the object.
    let up = &sample.texts[1];
    assert!((up.angle - std::f64::consts::FRAC_PI_2).abs() < 1e-9);
    assert!(up.middle.0 < 0.0);
}
