//! Tests of what a page setup says of how it is plotted, and of what
//! reaches the paper (a submodule of `plot_options`).

use acadrust::Handle;
use acadrust::objects::ObjectType;
use acadrust::xdata::{ExtendedDataRecord, XDataValue};
use arq_geometry::{Geometry2, Line, Point2};

use super::PlotOptions;
use crate::document::Document;
use crate::entity::PlanGeometry;
use crate::layouts::LayoutId;
use crate::seen::Sight;

fn p(x: f64, y: f64) -> Point2 {
    Point2::new(x, y).unwrap()
}

fn options(doc: &Document, layout: LayoutId) -> PlotOptions {
    doc.layout(layout).unwrap().page.options
}

#[test]
fn a_page_says_how_it_is_plotted() {
    let mut doc = Document::new();
    let id = doc.sample_sheet("A-01", (420.0, 297.0));
    let handle = Handle::new(id);
    let set = |doc: &mut Document, f: &dyn Fn(&mut acadrust::objects::Layout)| {
        let Some(ObjectType::Layout(layout)) = doc.cad_mut().objects.get_mut(&handle) else {
            panic!("the layout")
        };
        f(layout);
    };
    set(&mut doc, &|l| {
        l.plot_flags.print_lineweights = false;
        l.plot_flags.plot_plot_styles = false;
        l.plot_flags.scale_lineweights = true;
        l.plot_flags.draw_viewports_first = false;
    });
    assert_eq!(
        options(&doc, id),
        PlotOptions {
            lineweights: false,
            scale_lineweights: true,
            transparency: None,
            plot_styles: false,
            paper_on_top: false,
        }
    );
    // With plot styles the lineweights are plotted, whatever their box says.
    set(&mut doc, &|l| l.plot_flags.plot_plot_styles = true);
    assert!(options(&doc, id).lineweights && options(&doc, id).plot_styles);
    for (value, said) in [(1, true), (0, false)] {
        let mut record = ExtendedDataRecord::new("PLOTTRANSPARENCY");
        record.values.push(XDataValue::Integer32(value));
        doc.cad_mut().set_object_xdata_record(handle, record);
        assert_eq!(options(&doc, id).transparency, Some(said));
    }
}

#[test]
fn what_is_not_plotted_is_not_seen_and_each_thing_says_its_layer() {
    let mut doc = Document::new();
    let zero = doc.current_layer().id();
    let walls = doc.create_layer("Walls").unwrap();
    let notes = doc.create_layer("Notes").unwrap();
    // It is plotted, its layer says; it is not, being Defpoints.
    let points = doc.create_layer("Defpoints").unwrap();
    doc.set_layer_plottable(notes, false).unwrap();
    for (i, layer) in [zero, walls, notes, points].into_iter().enumerate() {
        let y = i as f64;
        let line = Line::new(p(0.0, y), p(10.0, y)).unwrap();
        doc.add_entity(PlanGeometry::new(Geometry2::Line(line)), layer)
            .unwrap();
    }
    let drawn = |plotted| {
        let sight = Sight {
            plotted,
            ..Sight::default()
        };
        doc.drawing_all_with_styles(&sight)
            .iter()
            .filter(|(_, items)| !items.is_empty())
            .count()
    };
    assert_eq!(drawn(false), 4);
    assert_eq!(drawn(true), 2, "Notes and Defpoints stay out");
    let reach = |name: &str| {
        let layers = doc.layers();
        let layer = layers.iter().find(|l| l.name() == name).unwrap();
        layer.reaches_paper()
    };
    assert!(reach("Walls") && !reach("Notes") && !reach("Defpoints"));
}
