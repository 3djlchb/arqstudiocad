//! Tests of a table called something else (a submodule of
//! `plot_style_names`).

use super::*;
use crate::page_setups::GivenSetup;
use crate::plot_options::PlotOptions;
use crate::plot_placing::PlotPlacing;
use crate::sheets::PageSetup;

fn setup(table: &str) -> GivenSetup {
    GivenSetup {
        page: PageSetup {
            size: (420.0, 297.0),
            margins: [5.0; 4],
        },
        plot_styles: table.to_owned(),
        options: PlotOptions::default(),
        placing: PlotPlacing::default(),
        shown: Some(true),
    }
}

#[test]
fn what_names_a_table_names_it_as_it_is_called_now() {
    let mut doc = Document::new();
    let one = doc.add_layout("A", None).unwrap();
    let other = doc.add_layout("B", None).unwrap();
    doc.put_page_setup("Walls", &setup("Office.ctb"), None)
        .unwrap();
    doc.use_page_setup(&[one], "Walls").unwrap();
    doc.set_plot_styles(&[other], "gray.ctb").unwrap();
    assert!(doc.names_plot_styles("OFFICE.ctb") && !doc.names_plot_styles("other.ctb"));
    assert!(!doc.names_plot_styles(" "));
    doc.rename_plot_styles("office.CTB", "Ours.ctb").unwrap();
    let page = doc.layout(one).unwrap().page;
    // Still of its page setup, which names it too.
    assert_eq!((&*page.plot_styles, &*page.setup), ("Ours.ctb", "Walls"));
    assert_eq!(doc.page_setups()[0].page.plot_styles, "Ours.ctb");
    assert_eq!(doc.layout(other).unwrap().page.plot_styles, "gray.ctb");
    for (old, new) in [
        ("office.ctb", "Again.ctb"),
        ("Ours.ctb", ""),
        ("Ours.ctb", "a/b.ctb"),
    ] {
        assert!(doc.rename_plot_styles(old, new).is_err(), "{old} {new}");
    }
    assert_eq!(doc.layout(one).unwrap().page.plot_styles, "Ours.ctb");
}

#[test]
fn a_layout_read_is_written_with_the_name_it_has_now() {
    let dir = tempfile::tempdir().unwrap();
    let mut doc = Document::new();
    let one = doc.add_layout("A", None).unwrap();
    doc.set_plot_styles(&[one], "Office.ctb").unwrap();
    for name in ["sheet.dxf", "sheet.dwg"] {
        let (before, after) = (
            dir.path().join(name),
            dir.path().join(format!("new {name}")),
        );
        doc.save(&before).unwrap();
        let mut read = Document::open(&before).unwrap();
        read.rename_plot_styles("Office.ctb", "Ours.ctb").unwrap();
        read.save(&after).unwrap();
        let back = Document::open(&after).unwrap();
        assert!(back.names_plot_styles("Ours.ctb"), "{name}");
        assert!(!back.names_plot_styles("Office.ctb"), "{name}");
    }
}
