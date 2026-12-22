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
    let set = doc.dimension_style_shapes("ISO-25", None).unwrap();
    let mut s = doc.dimension_style_settings("ISO-25").unwrap();
    assert_eq!(doc.dimension_style_shapes("ISO-25", Some(&s)).unwrap(), set);
    s.text_height = 5.0;
    let bigger = doc.dimension_style_shapes("ISO-25", Some(&s)).unwrap();
    assert_ne!(bigger, set);
    // The sample keeps its size: only what the value changes grows.
    assert_eq!(bigger[..5], set[..5]);
    assert!((doc.cad().dim_styles.get("ISO-25").unwrap().dimtxt - 2.5).abs() < 1e-12);
}
