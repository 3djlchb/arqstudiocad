use arq_core::Transparency;
use arq_geometry::{Line, Point2};

use super::*;

const RED: Color = Color::Index(1);
const BLUE: Color = Color::Index(5);
const TRUE: Color = Color::Rgb { r: 9, g: 8, b: 7 };
const THIN: Lineweight = Lineweight::Hundredths(9);
const WIDE: Lineweight = Lineweight::Hundredths(70);

fn rgb(r: u8, g: u8, b: u8) -> Color {
    Color::Rgb { r, g, b }
}

/// Red is plotted black and wide, blue as it is and thin.
fn pens() -> Pens {
    let mut table = PlotStyleTable::plain();
    table.set_color(1, Some([0; 3]));
    table.set_width(1, Some(70));
    table.set_width(5, Some(9));
    Pens::new(&table)
}

fn item(color: Color) -> DrawItem {
    let at = |x| Point2::new(x, 0.0).unwrap();
    DrawItem {
        shape: Shape::Line(Line::new(at(0.0), at(1.0)).unwrap()),
        color,
        linetype: None,
        run: None,
    }
}

fn style(lineweight: Lineweight) -> Arc<EntryStyle> {
    Arc::new(EntryStyle {
        name: "HIDDEN".into(),
        pattern: Arc::from([1.0, -1.0]),
        scale: 6.0,
        complex_glyphs: Vec::new(),
        lineweight,
        unplotted: None,
        transparency: Transparency::OPAQUE,
        items_vary: false,
        layer: None,
        plotted: None,
    })
}

#[test]
fn each_index_color_has_its_pen_and_true_colors_none() {
    let pens = pens();
    assert_eq!(
        (pens.color(RED), pens.width(RED)),
        (rgb(0, 0, 0), Some(WIDE))
    );
    assert_eq!(
        (pens.color(BLUE), pens.width(BLUE)),
        (rgb(0, 0, 255), Some(THIN))
    );
    // 7 is black on paper; what has no color is drawn in it.
    for color in [Color::Index(7), Color::ByLayer, Color::None] {
        assert_eq!((pens.color(color), pens.width(color)), (rgb(0, 0, 0), None));
    }
    assert_eq!((pens.color(TRUE), pens.width(TRUE)), (TRUE, None));
}

#[test]
fn entities_of_one_color_share_a_style_as_wide_as_its_pen() {
    let pens = pens();
    let (mut plotted, drawn) = (Plotted::default(), style(Lineweight::Default));
    let mut plot = |colors: &[Color]| {
        let mut items: Vec<_> = colors.iter().map(|c| item(*c)).collect();
        let style = plotted.apply(&pens, &mut items, drawn.clone(), 2.0);
        assert!(items.iter().all(|i| i.linetype.is_none()));
        (style, items)
    };
    let (one, items) = plot(&[RED, RED]);
    let (other, _) = plot(&[RED]);
    assert!(Arc::ptr_eq(&one, &other));
    assert_eq!((one.lineweight, items[1].color), (WIDE, rgb(0, 0, 0)));
    assert_eq!((&*one.name, one.scale), ("HIDDEN", 6.0));
    // Of a color without a width: the very style it had.
    let (same, _) = plot(&[TRUE, Color::Index(3)]);
    assert!(Arc::ptr_eq(&same, &drawn));
}

#[test]
fn an_entity_of_several_colors_gives_each_part_its_width() {
    let mut items = vec![item(RED), item(BLUE), item(TRUE), item(RED)];
    let own = Lineweight::Hundredths(30);
    let style = Plotted::default().apply(&pens(), &mut items, style(own), 2.0);
    assert_eq!(style.lineweight, own);
    let widths: Vec<_> = items
        .iter()
        .map(|i| i.linetype.as_ref().unwrap().lineweight)
        .collect();
    assert_eq!(widths, [WIDE, THIN, own, WIDE]);
    // In the entity's linetype, its scale its own again.
    let line = items[0].linetype.as_ref().unwrap();
    assert_eq!((&*line.name, line.scale), ("HIDDEN", 3.0));
}

#[test]
fn a_blocks_part_keeps_its_linetype_and_takes_its_pens_width() {
    let mut part = item(RED);
    part.linetype = Some(Arc::new(LineStyle {
        name: "DASHED".into(),
        scale: 4.0,
        lineweight: THIN,
        transparency: Transparency::OPAQUE,
        layer: None,
        plotted: None,
    }));
    let mut items = vec![part];
    Plotted::default().apply(&pens(), &mut items, style(THIN), 2.0);
    let line = items[0].linetype.as_ref().unwrap();
    assert_eq!(
        (&*line.name, line.scale, line.lineweight),
        ("DASHED", 4.0, WIDE)
    );
}

#[test]
fn plotted_again_in_another_view_it_starts_from_its_own_width() {
    let pens = pens();
    let first = Plotted::default().apply(&pens, &mut [item(RED)], style(THIN), 1.0);
    assert_eq!((first.lineweight, first.unplotted), (WIDE, Some(THIN)));
    // Now it shows another color too, which has the object's width.
    let mut items = vec![item(RED), item(TRUE)];
    let again = Plotted::default().apply(&pens, &mut items, first, 1.0);
    let widths: Vec<_> = items
        .iter()
        .map(|i| i.linetype.as_ref().unwrap().lineweight)
        .collect();
    assert_eq!((again.lineweight, widths), (THIN, vec![WIDE, THIN]));
}
