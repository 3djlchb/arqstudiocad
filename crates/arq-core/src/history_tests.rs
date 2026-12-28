//! Tests of transactions, groups and undo/redo (a submodule of `history`).

use arq_document::sample_sheets::SampleWindow;
use arq_document::{BoundaryKind, Entity, EntityId, Layer, LayerId, LayoutId};
use arq_geometry::{Bounds2, Point2, Vector2};

use super::*;

fn p(x: f64, y: f64) -> Point2 {
    Point2::new(x, y).unwrap()
}

fn v(x: f64, y: f64) -> Vector2 {
    Vector2::new(x, y).unwrap()
}

/// Everything a user can observe, for "nothing changed" checks.
fn state(cad: &CadDocument) -> (Vec<Entity>, Vec<Layer>, LayerId) {
    let d = cad.document();
    (d.entities(), d.layers(), d.current_layer().id())
}

#[test]
fn each_operation_is_one_undo_step() {
    let mut cad = CadDocument::new();
    let empty = state(&cad);
    let (id, _) = cad.add_line(p(0.0, 0.0), p(1.0, 0.0)).unwrap();
    let drawn = state(&cad);
    cad.move_entities(&[id], v(5.0, 0.0)).unwrap();
    let moved = state(&cad);
    assert_eq!(cad.undo_name(), Some("MOVE"));

    assert_eq!(cad.undo().unwrap().modified(), [id]);
    assert_eq!(state(&cad), drawn);
    assert_eq!(cad.undo().unwrap().deleted(), [id]);
    assert_eq!(state(&cad), empty);
    assert!(!cad.can_undo());
    assert_eq!(cad.redo_name(), Some("LINE"));

    assert_eq!(cad.redo().unwrap().created(), [id]);
    assert_eq!(state(&cad), drawn);
    cad.redo().unwrap();
    assert_eq!(state(&cad), moved);
    assert!(!cad.can_redo());
}

#[test]
fn a_new_operation_clears_redo() {
    let mut cad = CadDocument::new();
    cad.add_line(p(0.0, 0.0), p(1.0, 0.0)).unwrap();
    cad.undo().unwrap();
    assert!(cad.can_redo());
    cad.add_circle(p(0.0, 0.0), 1.0).unwrap();
    assert!(!cad.can_redo());
}

#[test]
fn an_operation_that_changes_nothing_makes_no_step() {
    let mut cad = CadDocument::new();
    let summary = cad.move_entities(&[], v(1.0, 0.0)).unwrap();
    assert!(summary.is_empty());
    assert!(!cad.can_undo());
    // And it does not throw away what could be redone.
    cad.add_line(p(0.0, 0.0), p(1.0, 0.0)).unwrap();
    cad.undo().unwrap();
    cad.delete_entities(&[]).unwrap();
    assert!(cad.can_redo());
}

#[test]
fn a_failed_operation_changes_nothing_and_makes_no_step() {
    let mut cad = CadDocument::new();
    let (a, _) = cad.add_line(p(0.0, 0.0), p(1.0, 0.0)).unwrap();
    let before = state(&cad);
    // `a` moves first, then the missing id fails: `a` must go back.
    let err = cad.move_entities(&[a, 999_999], v(1.0, 1.0)).unwrap_err();
    assert_eq!(err, CadError::EntityNotFound(999_999));
    assert_eq!(state(&cad), before);
    assert_eq!(cad.undo_name(), Some("LINE"));
}

#[test]
fn a_group_is_undone_as_one_step() {
    let mut cad = CadDocument::new();
    let empty = state(&cad);
    cad.begin_group("COPY");
    let (a, _) = cad.add_line(p(0.0, 0.0), p(1.0, 0.0)).unwrap();
    let (b, _) = cad.add_circle(p(5.0, 5.0), 1.0).unwrap();
    cad.move_entities(&[a], v(0.0, 2.0)).unwrap();
    let summary = cad.end_group().unwrap();
    let done = state(&cad);
    assert_eq!(summary.created(), [a, b], "created then moved is created");
    assert!(summary.modified().is_empty());
    assert_eq!(cad.undo_name(), Some("COPY"));

    assert_eq!(cad.undo().unwrap().deleted(), [a, b]);
    assert_eq!(state(&cad), empty);
    assert!(!cad.can_undo(), "one step for the whole group");
    cad.redo().unwrap();
    assert_eq!(state(&cad), done);
}

#[test]
fn nested_groups_make_one_step_named_by_the_outermost() {
    let mut cad = CadDocument::new();
    cad.begin_group("OUTER");
    cad.add_line(p(0.0, 0.0), p(1.0, 0.0)).unwrap();
    cad.begin_group("INNER");
    cad.add_line(p(0.0, 1.0), p(1.0, 1.0)).unwrap();
    assert!(cad.end_group().unwrap().is_empty(), "nested end");
    assert!(cad.in_group());
    assert_eq!(cad.end_group().unwrap().created().len(), 2);
    assert_eq!(cad.undo_name(), Some("OUTER"));
    cad.undo().unwrap();
    assert!(cad.document().entities().is_empty());
    assert!(!cad.can_undo());
}

#[test]
fn a_failure_inside_a_group_rolls_back_the_whole_group() {
    let mut cad = CadDocument::new();
    cad.add_line(p(0.0, 0.0), p(1.0, 0.0)).unwrap();
    let before = state(&cad);
    cad.begin_group("CMD");
    cad.begin_group("SUB");
    let (c, _) = cad.add_circle(p(0.0, 0.0), 2.0).unwrap();
    cad.move_entities(&[c], v(3.0, 0.0)).unwrap();
    assert!(cad.delete_entities(&[424_242]).is_err());
    assert_eq!(state(&cad), before);
    assert!(!cad.in_group(), "every level is closed");
    assert!(cad.end_group().is_err());
    assert_eq!(cad.undo_name(), Some("LINE"));
}

#[test]
fn cancelling_a_group_puts_everything_back() {
    let mut cad = CadDocument::new();
    let before = state(&cad);
    cad.begin_group("CMD");
    let (id, _) = cad.add_line(p(0.0, 0.0), p(1.0, 0.0)).unwrap();
    let (layer, _) = cad.create_layer("TEMP").unwrap();
    let undone = cad.cancel_group().unwrap();
    assert_eq!(undone.deleted(), [id]);
    assert_eq!(undone.layers_deleted(), [layer]);
    assert_eq!(state(&cad), before);
    assert!(!cad.can_undo());
    assert!(cad.cancel_group().is_err(), "nothing left to cancel");
}

#[test]
fn an_empty_group_makes_no_step() {
    let mut cad = CadDocument::new();
    cad.begin_group("NOTHING");
    assert!(cad.end_group().unwrap().is_empty());
    assert!(!cad.can_undo());
}

#[test]
fn undo_and_redo_are_refused_inside_a_group() {
    let mut cad = CadDocument::new();
    cad.add_line(p(0.0, 0.0), p(1.0, 0.0)).unwrap();
    cad.undo().unwrap();
    cad.begin_group("CMD");
    assert!(matches!(cad.undo(), Err(CadError::InvalidOperation(_))));
    assert!(matches!(cad.redo(), Err(CadError::InvalidOperation(_))));
    cad.end_group().unwrap();
    assert!(cad.can_redo(), "an empty group keeps redo");
}

#[test]
fn nothing_to_undo_or_redo_is_an_error() {
    let mut cad = CadDocument::new();
    assert!(matches!(cad.undo(), Err(CadError::InvalidOperation(_))));
    assert!(matches!(cad.redo(), Err(CadError::InvalidOperation(_))));
    assert_eq!((cad.undo_name(), cad.redo_name()), (None, None));
}

#[test]
fn ids_are_not_reused_after_undo() {
    let mut cad = CadDocument::new();
    let (first, _) = cad.add_line(p(0.0, 0.0), p(1.0, 0.0)).unwrap();
    cad.undo().unwrap();
    let (second, _) = cad.add_line(p(0.0, 0.0), p(1.0, 0.0)).unwrap();
    assert_ne!(first, second);
}

#[test]
fn saved_files_follow_undo() {
    let dir = tempfile::tempdir().unwrap();
    let mut cad = CadDocument::new();
    cad.add_line(p(0.0, 0.0), p(1.0, 0.0)).unwrap();
    let (c, _) = cad.add_circle(p(0.0, 0.0), 1.0).unwrap();
    cad.undo().unwrap();
    for ext in ["dwg", "dxf"] {
        let path = dir.path().join(format!("undone.{ext}"));
        cad.save(&path).unwrap();
        let back = CadDocument::open(&path).unwrap();
        assert_eq!(back.document().entities().len(), 1, "{ext}");
        assert!(back.document().entity(c).is_none(), "{ext}");
    }
}

#[test]
fn a_group_is_undone_in_reverse_order() {
    let mut cad = CadDocument::new();
    let (id, _) = cad.add_line(p(0.0, 0.0), p(1.0, 0.0)).unwrap();
    let start = state(&cad);
    cad.begin_group("TWICE");
    cad.move_entities(&[id], v(1.0, 0.0)).unwrap();
    cad.move_entities(&[id], v(0.0, 1.0)).unwrap();
    let summary = cad.end_group().unwrap();
    assert_eq!(summary.modified(), [id]);
    let end = state(&cad);
    cad.undo().unwrap();
    assert_eq!(state(&cad), start);
    cad.redo().unwrap();
    assert_eq!(state(&cad), end);
}

#[test]
fn modified_follows_the_history() {
    let dir = tempfile::tempdir().unwrap();
    let path = dir.path().join("plano.dxf");
    let mut cad = CadDocument::new();
    assert!(!cad.is_modified(), "a new drawing");
    cad.add_line(p(0.0, 0.0), p(1.0, 0.0)).unwrap();
    assert!(cad.is_modified());
    cad.undo().unwrap();
    assert!(!cad.is_modified(), "back to the starting state");
    cad.redo().unwrap();
    cad.save(&path).unwrap();
    assert!(!cad.is_modified(), "just saved");
    cad.undo().unwrap();
    assert!(cad.is_modified(), "before the saved state");
    cad.redo().unwrap();
    assert!(!cad.is_modified(), "redo reaches the saved state again");
    cad.undo().unwrap();
    cad.add_circle(p(0.0, 0.0), 1.0).unwrap();
    cad.undo().unwrap();
    assert!(
        cad.is_modified(),
        "the saved state cannot be reached any more"
    );
    assert!(
        !CadDocument::open(&path).unwrap().is_modified(),
        "just opened"
    );
}

#[test]
fn an_open_group_with_changes_is_a_modification() {
    let mut cad = CadDocument::new();
    cad.begin_group("CMD");
    assert!(!cad.is_modified());
    cad.add_line(p(0.0, 0.0), p(1.0, 0.0)).unwrap();
    assert!(cad.is_modified());
    cad.cancel_group().unwrap();
    assert!(!cad.is_modified());
}

#[test]
fn a_snapshot_marks_saved_only_its_own_state() {
    let dir = tempfile::tempdir().unwrap();
    let path = dir.path().join("plano.dwg");
    let mut cad = CadDocument::new();
    let (a, _) = cad.add_line(p(0.0, 0.0), p(1.0, 0.0)).unwrap();
    let snap = cad.snapshot();
    let (b, _) = cad.add_circle(p(0.0, 0.0), 1.0).unwrap(); // during the save
    assert!(snap.document().entity(b).is_none());
    snap.save(&path).unwrap();
    cad.mark_saved(&snap);
    assert!(cad.is_modified(), "the circle is not in the file");
    cad.undo().unwrap();
    assert!(!cad.is_modified(), "now it matches the file");
    let back = CadDocument::open(&path).unwrap();
    assert!(back.document().entity(a).is_some());
    assert!(back.document().entity(b).is_none());
}

#[test]
fn the_history_lists_its_steps_in_order() {
    let mut cad = CadDocument::new();
    assert!(cad.undo_names().is_empty() && cad.redo_names().is_empty());
    let (id, _) = cad.add_line(p(0.0, 0.0), p(1.0, 0.0)).unwrap();
    cad.move_entities(&[id], v(1.0, 0.0)).unwrap();
    cad.begin_group("COPY");
    cad.add_circle(p(0.0, 0.0), 1.0).unwrap();
    cad.end_group().unwrap();
    assert_eq!(cad.undo_names(), ["LINE", "MOVE", "COPY"], "oldest first");
    cad.undo().unwrap();
    cad.undo().unwrap();
    assert_eq!(cad.undo_names(), ["LINE"]);
    assert_eq!(cad.redo_names(), ["MOVE", "COPY"], "next first");
    assert_eq!(cad.redo_name(), Some("MOVE"));
}

#[test]
fn a_kept_view_is_no_step_and_survives_undo_and_redo() {
    let mut cad = CadDocument::new();
    cad.create_layer("MUROS").unwrap();
    let saved = cad.snapshot();
    cad.mark_saved(&saved);
    cad.keep_view([-1.0, -1.0, 1.0], (2.0, 3.0), 40.0).unwrap();
    assert!(cad.is_modified(), "another view modifies it, as AutoCAD");
    assert_eq!(cad.undo_name(), Some("LAYER"), "no step of its own");
    // Undoing a table change brings back the tables as they were: the
    // view stays the one kept since.
    let kept = |cad: &CadDocument| cad.document().kept_view().unwrap().direction;
    cad.undo().unwrap();
    assert_eq!(kept(&cad), [-1.0, -1.0, 1.0]);
    cad.redo().unwrap();
    assert_eq!(kept(&cad), [-1.0, -1.0, 1.0]);
    // A view kept after an undo outlives the redo too.
    cad.undo().unwrap();
    cad.keep_view([0.0, 1.0, 0.0], (0.0, 0.0), 10.0).unwrap();
    cad.redo().unwrap();
    assert_eq!(kept(&cad), [0.0, 1.0, 0.0]);
    cad.begin_group("CAPAS");
    cad.create_layer("PUERTAS").unwrap();
    cad.keep_view([1.0, 0.0, 0.0], (0.0, 0.0), 10.0).unwrap();
    cad.cancel_group().unwrap();
    assert_eq!(kept(&cad), [1.0, 0.0, 0.0]);
}

#[test]
fn grid_snap_settings_are_no_step_and_survive_undo_and_redo() {
    let mut cad = CadDocument::new();
    // A change that brings the tables and the header back when undone.
    cad.set_global_linetype_scale(2.0).unwrap();
    let saved = cad.snapshot();
    cad.mark_saved(&saved);
    let on = arq_document::GridSnap {
        snap: true,
        snap_spacing: (0.25, 0.25),
        ..arq_document::GridSnap::default()
    };
    cad.set_grid_snap(on).unwrap();
    assert!(!cad.is_modified(), "not an edit");
    assert_eq!(cad.undo_name(), Some("LTSCALE"), "no step of its own");
    // Undoing it brings back the drawing's structure as it was, the
    // viewport too: the grid and snap stay as set since.
    cad.undo().unwrap();
    assert_eq!(cad.document().grid_snap(), on);
    cad.redo().unwrap();
    assert_eq!(cad.document().grid_snap(), on);
    let refused = arq_document::GridSnap {
        snap_spacing: (0.0, 0.0),
        ..on
    };
    assert!(cad.set_grid_snap(refused).is_err());
    cad.undo().unwrap();
    assert_eq!(
        cad.document().grid_snap(),
        on,
        "the refused ones never kept"
    );
}

#[test]
fn lwdisplay_is_no_step_and_survives_undo_and_redo() {
    let mut cad = CadDocument::new();
    // A change that brings the header back when undone: LTSCALE.
    cad.set_global_linetype_scale(2.0).unwrap();
    let saved = cad.snapshot();
    cad.mark_saved(&saved);
    cad.set_lineweight_display(true);
    assert!(!cad.is_modified(), "not an edit");
    assert_eq!(cad.undo_name(), Some("LTSCALE"), "no step of its own");
    let shown = |cad: &CadDocument| cad.document().lineweight_display();
    cad.undo().unwrap();
    assert!(shown(&cad), "the header undone, LWDISPLAY kept");
    assert_eq!(cad.document().global_linetype_scale(), 1.0);
    cad.redo().unwrap();
    assert!(shown(&cad));
    cad.set_lineweight_display(false);
    cad.undo().unwrap();
    assert!(!shown(&cad));
}

// Named views (ADR 0051): each change is one undo step named VIEW.
#[test]
fn a_named_view_is_saved_renamed_and_deleted_as_undo_steps() {
    let mut cad = CadDocument::new();
    let saved = cad
        .save_named_view("Oficina", [0.0, 0.0, 1.0], (1.0, 2.0), 10.0, 16.0)
        .unwrap();
    assert!(saved.document_changed());
    cad.rename_named_view("Oficina", "Sala").unwrap();
    cad.delete_named_view("Sala").unwrap();
    assert_eq!(cad.undo_names(), ["VIEW", "VIEW", "VIEW"]);
    cad.undo().unwrap();
    assert_eq!(cad.document().named_views()[0].name, "Sala");
    cad.undo().unwrap();
    cad.undo().unwrap();
    assert!(cad.document().named_views().is_empty());
    assert!(cad.rename_named_view("Nada", "Otra").is_err());
    assert_eq!(
        cad.undo_names(),
        Vec::<&str>::new(),
        "a refused one is no step"
    );
}

// Text styles (ADR 0061 D4): each change is one undo step named STYLE.
#[test]
fn text_styles_change_as_undo_steps_and_a_rename_undoes_with_its_texts() {
    let mut cad = CadDocument::new();
    cad.create_text_style("Planos", None).unwrap();
    let mut style = cad.document().text_style("Planos").unwrap();
    style.width_factor = 0.75;
    cad.set_text_style("Planos", &style).unwrap();
    cad.set_current_text_style("Planos").unwrap();
    let (id, _) = cad.add_text("muro", p(0.0, 0.0), 2.5, 0.0).unwrap();
    let changed = cad.rename_text_style("Planos", "Rotulos").unwrap();
    assert!(changed.modified().contains(&id), "the text is told");
    assert_eq!(
        cad.undo_names(),
        ["STYLE", "STYLE", "STYLE", "TEXT", "STYLE"]
    );
    let style_of = |cad: &CadDocument| match cad.document().entity(id).unwrap().text() {
        Some(t) => t.style().to_owned(),
        None => panic!("a text"),
    };
    assert_eq!(style_of(&cad), "Rotulos");
    cad.undo().unwrap();
    assert_eq!(style_of(&cad), "Planos");
    assert_eq!(cad.document().current_text_style(), "Planos");
    cad.redo().unwrap();
    assert_eq!(cad.document().current_text_style(), "Rotulos");
    assert!(
        cad.delete_text_style("Rotulos").is_err(),
        "current and in use"
    );
    assert_eq!(cad.undo_names().len(), 5, "a refused one is no step");
}

// Dimension styles (ADR 0059 delivery 8): each change is one undo step
// named DIMSTYLE.
#[test]
fn dimension_styles_change_as_undo_steps_and_a_rename_undoes_with_its_dimensions() {
    let mut cad = CadDocument::new();
    cad.create_dimension_style("Planos", None).unwrap();
    cad.set_current_dimension_style("Planos").unwrap();
    let spec = arq_document::DimensionSpec {
        aligned: false,
        first: p(0.0, 0.0),
        second: p(10.0, 0.0),
        location: p(5.0, 3.0),
        rotation: 0.0,
        text: None,
        text_angle: None,
    };
    let (ids, _) = cad.add_dimension(&spec).unwrap();
    let changed = cad.rename_dimension_style("Planos", "Cotas").unwrap();
    assert!(
        changed.modified().contains(&ids[0]),
        "the dimension is told"
    );
    assert_eq!(
        cad.undo_names(),
        ["DIMSTYLE", "DIMSTYLE", "DIMLINEAR", "DIMSTYLE"]
    );
    let style = |cad: &CadDocument| cad.document().dimension_properties(ids[0]).unwrap().style;
    assert_eq!(style(&cad), "Cotas");
    cad.undo().unwrap();
    assert_eq!(style(&cad), "Planos");
    assert_eq!(cad.document().current_dimension_style(), "Planos");
    cad.undo().unwrap();
    cad.undo().unwrap();
    assert_eq!(cad.document().current_dimension_style(), "ISO-25");
    cad.redo().unwrap();
    cad.redo().unwrap();
    cad.redo().unwrap();
    assert_eq!(cad.document().current_dimension_style(), "Cotas");
    assert!(
        cad.delete_dimension_style("Cotas").is_err(),
        "current and in use"
    );
    assert_eq!(cad.undo_names().len(), 4, "a refused one is no step");
}

// The Modify and New dialogs' OK (ADR 0059 delivery 8b): one step each,
// the style's dimensions made again within it; a refused one leaves none.
#[test]
fn modifying_a_dimension_style_is_one_step_with_its_dimensions() {
    let mut cad = CadDocument::new();
    let spec = arq_document::DimensionSpec {
        aligned: false,
        first: p(0.0, 0.0),
        second: p(10.0, 0.0),
        location: p(5.0, 3.0),
        rotation: 0.0,
        text: None,
        text_angle: None,
    };
    let (ids, _) = cad.add_dimension(&spec).unwrap();
    let mut settings = cad.document().dimension_style_settings("ISO-25").unwrap();
    settings.text_height = 5.0;
    let changed = cad.set_dimension_style("ISO-25", &settings).unwrap();
    assert!(
        changed.modified().contains(&ids[0]),
        "the dimension is told"
    );
    settings.decimals = 1;
    cad.create_dimension_style_with("Planos", Some("ISO-25"), &settings)
        .unwrap();
    settings.fit = 9;
    assert!(
        cad.create_dimension_style_with("Otro", None, &settings)
            .is_err()
    );
    assert!(
        !cad.document()
            .dimension_styles()
            .contains(&"Otro".to_owned())
    );
    assert_eq!(cad.undo_names(), ["DIMLINEAR", "DIMSTYLE", "DIMSTYLE"]);
    let height = |cad: &CadDocument| {
        cad.document()
            .dimension_style_settings("ISO-25")
            .unwrap()
            .text_height
    };
    assert_eq!(
        cad.document()
            .dimension_style_settings("Planos")
            .unwrap()
            .decimals,
        1
    );
    cad.undo().unwrap();
    assert!(
        !cad.document()
            .dimension_styles()
            .contains(&"Planos".to_owned())
    );
    cad.undo().unwrap();
    assert!((height(&cad) - 2.5).abs() < 1e-12);
}

#[test]
fn viewports_are_no_step_and_undo_leaves_each_view_where_it_was() {
    use arq_document::ViewportLayout;
    let mut cad = CadDocument::new();
    cad.create_layer("MUROS").unwrap();
    let shown = cad
        .apply_viewport_layout(ViewportLayout::TwoVertical, None)
        .unwrap();
    let (left, right) = (shown[0].id, shown[1].id);
    cad.keep_view_in(right, [1.0, 0.0, 0.0], (2.0, 3.0), 40.0)
        .unwrap();
    cad.keep_view([0.0, 0.0, 1.0], (5.0, 5.0), 10.0).unwrap();
    cad.set_current_viewport(right).unwrap();
    cad.undo().unwrap();
    let doc = cad.document();
    assert_eq!(doc.current_viewport(), Some(right));
    assert_eq!(doc.kept_view_of(right).unwrap().center, (2.0, 3.0));
    assert_eq!(doc.kept_view_of(left).unwrap().center, (5.0, 5.0));
    assert!(!cad.can_undo(), "the layer was the only step");
    cad.redo().unwrap();
    assert_eq!(
        cad.document().kept_view_of(right).unwrap().center,
        (2.0, 3.0)
    );
    assert_eq!(
        cad.document().kept_view_of(left).unwrap().center,
        (5.0, 5.0)
    );
}

#[test]
fn what_is_seen_modifies_the_drawing_until_saved_and_undo_leaves_it() {
    use arq_document::ViewportLayout;
    let mut cad = CadDocument::new();
    let current = cad.document().current_viewport().unwrap();
    cad.keep_view([0.0, 0.0, 1.0], (5.0, 5.0), 10.0).unwrap();
    let saved = cad.snapshot();
    cad.mark_saved(&saved);
    cad.keep_view([0.0, 0.0, 1.0], (5.0, 5.0), 10.0).unwrap();
    assert!(!cad.is_modified(), "the view kept already");
    cad.set_visual_style_of(current, "2dwireframe").unwrap();
    assert!(!cad.is_modified(), "the style it had");
    cad.set_visual_style_of(current, "wireframe").unwrap();
    assert!(cad.is_modified(), "another visual style");
    let saved = cad.snapshot();
    cad.mark_saved(&saved);
    assert!(!cad.is_modified(), "saved");
    cad.create_layer("MUROS").unwrap();
    cad.keep_view_in(current, [1.0, 0.0, 0.0], (0.0, 0.0), 10.0)
        .unwrap();
    cad.undo().unwrap();
    assert!(cad.is_modified(), "undo leaves the view changed");
    let dir = tempfile::tempdir().unwrap();
    cad.save(dir.path().join("visto.dxf")).unwrap();
    assert!(!cad.is_modified(), "saved");
    cad.apply_viewport_layout(ViewportLayout::TwoVertical, None)
        .unwrap();
    assert!(cad.is_modified(), "a viewport layout");
    let saved = cad.snapshot();
    cad.mark_saved(&saved);
    let shown = cad.document().tiled_viewports();
    cad.join_viewports(shown[0].id, shown[1].id).unwrap();
    assert!(cad.is_modified(), "viewports joined");
    assert!(
        cad.set_visual_style_of(current, "sketchy").is_err(),
        "an unknown style"
    );
}

/// A line from (0,0) to (10,0) and a dimension associative to it, followed
/// by the evaluator of the tests (ADR 0056).
fn associative_drawing() -> (CadDocument, EntityId, EntityId) {
    let mut doc = Document::new();
    let zero = doc.layer_by_name("0").unwrap().id();
    let line = arq_geometry::Line::new(p(0.0, 0.0), p(10.0, 0.0)).unwrap();
    let measured = doc
        .add_entity(arq_document::PlanGeometry::new(line.into()), zero)
        .unwrap();
    let dim = doc.associate_dimension_for_tests(measured);
    (CadDocument::from_document(doc), measured, dim)
}

#[test]
fn an_operation_regenerates_dependents_in_its_own_undo_step() {
    let (mut cad, measured, dim) = associative_drawing();
    let summary = cad.move_entities(&[measured], v(0.0, 5.0)).unwrap();
    assert_eq!(summary.modified(), [measured, dim]);
    let points = cad.document().dimension_points_for_tests(dim);
    assert_eq!(points, ((0.0, 5.0), (10.0, 5.0)));

    cad.undo().unwrap();
    let points = cad.document().dimension_points_for_tests(dim);
    assert_eq!(points, ((0.0, 0.0), (10.0, 0.0)));
    assert!(
        !cad.can_undo(),
        "the move and its regeneration are one step"
    );
}

#[test]
fn an_evaluator_error_fails_the_operation_and_makes_no_step() {
    let (mut cad, measured, dim) = associative_drawing();
    let before = state(&cad);
    // The evaluator of the tests has no solution for a line ending at 666.
    let error = cad.move_entities(&[measured], v(656.0, 0.0)).unwrap_err();
    assert!(error.to_string().contains("no solution"), "{error}");
    assert_eq!(state(&cad), before);
    assert!(!cad.can_undo());
    assert!(cad.document().is_associative(dim));
}

#[test]
fn erasing_what_a_dimension_measures_dissociates_it_until_undone() {
    let (mut cad, measured, dim) = associative_drawing();
    let summary = cad.delete_entities(&[measured]).unwrap();
    assert_eq!(summary.dissociated(), [dim]);
    assert!(!cad.document().is_associative(dim));
    cad.undo().unwrap();
    assert!(cad.document().is_associative(dim));
}

#[test]
fn a_point_and_the_point_style_are_one_step_each() {
    let mut cad = CadDocument::new();
    let (id, _) = cad
        .add_point(arq_geometry::Point3::new(1.0, 2.0, 0.0).unwrap())
        .unwrap();
    let changes = cad.set_point_style(34, -10.0).unwrap();
    assert!(changes.document_changed(), "every point is drawn again");
    assert!(cad.set_point_style(6, 1.0).is_err());
    cad.set_point_style(34, -10.0).unwrap();
    assert_eq!(
        cad.undo_names(),
        ["POINT", "PTYPE"],
        "the same style makes no step"
    );
    cad.undo().unwrap();
    assert_eq!(cad.document().point_style(), (0, 0.0));
    cad.undo().unwrap();
    assert!(cad.document().entity(id).is_none());
    cad.redo().unwrap();
    cad.redo().unwrap();
    assert_eq!(cad.document().point_style(), (34, -10.0));
}

#[test]
fn divide_and_measure_are_one_step_each_and_refused_whole() {
    let mut cad = CadDocument::new();
    let p = |x, y| Point2::new(x, y).unwrap();
    let (line, _) = cad.add_line(p(0.0, 0.0), p(9.0, 0.0)).unwrap();
    let before = cad_count(&cad);
    let (marks, changes) = cad
        .divide_entity(line, 3, &arq_document::MarkWith::Point)
        .unwrap();
    assert_eq!(marks.len(), 2);
    assert_eq!(changes.created().len(), 2);
    let (more, _) = cad
        .measure_entity(line, 2.0, p(9.0, 0.0), &arq_document::MarkWith::Point)
        .unwrap();
    assert_eq!(more.len(), 4);
    let missing = arq_document::MarkWith::Block {
        name: "NONE".to_owned(),
        align: true,
    };
    assert!(cad.divide_entity(line, 3, &missing).is_err());
    assert_eq!(cad.undo_names(), ["LINE", "DIVIDE", "MEASURE"]);
    cad.undo().unwrap();
    cad.undo().unwrap();
    assert_eq!(cad_count(&cad), before, "both undone whole");
}

#[test]
fn region_and_delobj_are_one_step_each_and_undone_whole() {
    let mut cad = CadDocument::new();
    let p = |x, y| Point2::new(x, y).unwrap();
    let mut sides = Vec::new();
    for (a, b) in [
        ((0.0, 0.0), (4.0, 0.0)),
        ((4.0, 0.0), (4.0, 3.0)),
        ((4.0, 3.0), (0.0, 0.0)),
    ] {
        sides.push(cad.add_line(p(a.0, a.1), p(b.0, b.1)).unwrap().0);
    }
    let before = cad_count(&cad);
    let (made, changes) = cad.make_regions(&sides).unwrap();
    assert_eq!(made.regions.len(), 1);
    assert_eq!(changes.created(), made.regions.as_slice());
    assert_eq!(cad_count(&cad), 1, "the lines erased, the region made");
    cad.set_delete_objects(false).unwrap();
    assert!(!cad.document().delete_objects());
    assert_eq!(
        cad.undo_names(),
        ["LINE", "LINE", "LINE", "REGION", "DELOBJ"]
    );
    cad.undo().unwrap();
    assert!(cad.document().delete_objects(), "DELOBJ undone");
    cad.undo().unwrap();
    assert_eq!(cad_count(&cad), before, "the lines back, the region gone");
    assert!(sides.iter().all(|&id| cad.document().entity(id).is_some()));
}

#[test]
fn boundary_is_one_step_and_a_point_outside_makes_nothing() {
    let mut cad = CadDocument::new();
    let p = |x, y| Point2::new(x, y).unwrap();
    let mut sides = Vec::new();
    for (a, b) in [
        ((-1.0, 0.0), (3.0, 0.0)),
        ((-1.0, 2.0), (3.0, 2.0)),
        ((0.0, -1.0), (0.0, 3.0)),
        ((2.0, -1.0), (2.0, 3.0)),
    ] {
        sides.push(cad.add_line(p(a.0, a.1), p(b.0, b.1)).unwrap().0);
    }
    let before = cad_count(&cad);
    assert!(
        cad.make_boundaries(
            &[p(1.0, 1.0), p(9.0, 9.0)],
            &sides,
            true,
            BoundaryKind::Polyline
        )
        .is_err()
    );
    assert_eq!(cad_count(&cad), before, "refused whole");
    let (made, changes) = cad
        .make_boundaries(&[p(1.0, 1.0)], &sides, true, BoundaryKind::Polyline)
        .unwrap();
    assert_eq!(changes.created(), made.as_slice());
    assert_eq!(cad.undo_names().last().copied(), Some("BOUNDARY"));
    cad.undo().unwrap();
    assert_eq!(cad_count(&cad), before);
}

fn cad_count(cad: &CadDocument) -> usize {
    cad.document().entities().len()
}

#[test]
fn boundaries_of_objects_are_one_step_and_none_without_any() {
    let mut cad = CadDocument::new();
    let p = |x, y| Point2::new(x, y).unwrap();
    let line = cad.add_line(p(0.0, 0.0), p(1.0, 0.0)).unwrap().0;
    let steps = cad.undo_names().len();
    let (made, rejected, changes) = cad
        .make_object_boundaries(&[line], BoundaryKind::Polyline)
        .unwrap();
    assert!(made.is_empty() && changes.created().is_empty());
    assert_eq!(rejected, vec![line]);
    assert_eq!(cad.undo_names().len(), steps, "no step for nothing");
    let circle = cad.add_circle(p(5.0, 0.0), 1.0).unwrap().0;
    let before = cad_count(&cad);
    let (made, rejected, changes) = cad
        .make_object_boundaries(&[circle, line], BoundaryKind::Region)
        .unwrap();
    assert_eq!((made.len(), rejected), (1, vec![line]));
    assert_eq!(changes.created(), made.as_slice());
    assert_eq!(cad.undo_names().last().copied(), Some("BOUNDARY"));
    cad.undo().unwrap();
    assert_eq!(cad_count(&cad), before);
}

/// A sheet with a circle on its paper at (50, 50) and a viewport of the
/// plan at 1:1 around (150, 50), in front; a line in the model.
fn with_sheet() -> (CadDocument, LayoutId, [EntityId; 3]) {
    let mut doc = Document::new();
    let layout = doc.sample_sheet("A-01", (200.0, 100.0));
    let circle = doc.sample_circle_on(layout, (50.0, 50.0), 10.0);
    let window = doc.sample_window(
        layout,
        SampleWindow {
            center: (150.0, 50.0),
            ..SampleWindow::default()
        },
    );
    let mut cad = CadDocument::from_document(doc);
    let (line, _) = cad.add_line(p(40.0, 50.0), p(60.0, 50.0)).unwrap();
    cad.bring_to_front(Space::Layout(layout)).unwrap();
    (cad, layout, [circle, window, line])
}

#[test]
fn objects_are_found_in_the_current_space_alone() {
    let (mut cad, layout, [circle, window, line]) = with_sheet();
    let all = Bounds2::new(p(-1e4, -1e4), p(1e4, 1e4));
    assert_eq!(cad.query_entities(all), [circle, window]);
    assert_eq!(cad.pick(p(60.0, 50.0), 0.5).unwrap(), Some(circle));
    assert_eq!(cad.pick(p(45.0, 50.0), 0.5).unwrap(), None, "the line's");
    assert_eq!(cad.bounds().unwrap().max(), p(200.0, 75.0));

    // What is made on the paper is found there, undone or not.
    let (made, _) = cad.add_line(p(0.0, 0.0), p(5.0, 0.0)).unwrap();
    assert_eq!(cad.query_entities(all), [circle, window, made]);
    cad.move_entities(&[made], v(0.0, 90.0)).unwrap();
    assert_eq!(cad.pick(p(2.0, 90.0), 0.5).unwrap(), Some(made));
    cad.undo().unwrap();
    cad.undo().unwrap();
    assert_eq!(cad.query_entities(all), [circle, window]);
    cad.redo().unwrap();
    assert_eq!(cad.pick(p(2.0, 0.0), 0.5).unwrap(), Some(made));

    // Through the viewport, the model's.
    cad.enter_viewport(Some(window)).unwrap();
    assert_eq!(cad.query_entities(all), [line]);
    assert_eq!(cad.pick(p(45.0, 50.0), 0.5).unwrap(), Some(line));
    let (inside, _) = cad.add_line(p(0.0, 10.0), p(5.0, 10.0)).unwrap();
    cad.bring_to_front(Space::Model).unwrap();
    assert_eq!(cad.query_entities(all), [line, inside]);
    assert_eq!(cad.bounds().unwrap().min(), p(0.0, 10.0));
    cad.bring_to_front(Space::Layout(layout)).unwrap();
    assert_eq!(cad.query_entities(all), [circle, window, made]);
}

#[test]
fn an_edge_of_another_space_does_not_cut() {
    let (mut cad, _, _) = with_sheet();
    cad.bring_to_front(Space::Model).unwrap();
    cad.add_line(p(0.0, -5.0), p(0.0, 5.0)).unwrap();
    let layout = cad.document().layouts().last().unwrap().id;
    cad.bring_to_front(Space::Layout(layout)).unwrap();
    let (target, _) = cad.add_line(p(-10.0, 0.0), p(10.0, 0.0)).unwrap();
    let cut = cad.trim_entity(target, p(5.0, 0.0), None, false);
    assert!(cut.is_err(), "the model's line is not on this paper");
    let path = [(p(-10.0, 3.0), 0.0), (p(10.0, 3.0), 0.0)];
    let (polyline, _) = cad.add_polyline(&path, false).unwrap();
    assert!(
        cad.trim_entity(polyline, p(5.0, 3.0), None, false).is_err(),
        "nor cuts a polyline"
    );
    cad.add_line(p(2.0, -5.0), p(2.0, 5.0)).unwrap();
    for (id, y) in [(target, 0.0), (polyline, 3.0)] {
        cad.trim_entity(id, p(5.0, y), None, false).unwrap();
        let bounds = cad.document().entity(id).unwrap().bounds().unwrap();
        assert_eq!(bounds.max(), p(2.0, y), "this paper's does");
    }
}

#[test]
fn zooming_in_a_viewport_is_one_step_until_something_else() {
    let (mut cad, layout, [circle, window, _]) = with_sheet();
    let shown = |cad: &CadDocument| {
        let v = &cad.document().layout_viewports(layout).unwrap()[0];
        (v.view.center, v.view.height)
    };
    let before = shown(&cad);
    let steps = cad.undo_names().len();
    let changes = cad.see_through(window, (1.0, 1.0), 40.0).unwrap();
    assert_eq!(changes.modified(), [window]);
    cad.see_through(window, (2.0, 2.0), 30.0).unwrap();
    assert_eq!(cad.undo_names().len(), steps + 1, "joined");
    assert_eq!(cad.undo_name(), Some("ZOOM"));
    let same = cad.see_through(window, (2.0, 2.0), 30.0).unwrap();
    assert!(same.is_empty());

    cad.move_entities(&[circle], v(1.0, 0.0)).unwrap();
    cad.see_through(window, (3.0, 3.0), 20.0).unwrap();
    assert_eq!(cad.undo_names().len(), steps + 3, "apart from the move");
    cad.undo().unwrap();
    assert_eq!(shown(&cad), ((2.0, 2.0), 30.0));
    cad.undo().unwrap();
    cad.undo().unwrap();
    assert_eq!(shown(&cad), before, "both at once");
    cad.redo().unwrap();
    assert_eq!(shown(&cad), ((2.0, 2.0), 30.0));

    assert!(cad.see_through(circle, (0.0, 0.0), 1.0).is_err());
    assert!(cad.see_through(window, (0.0, 0.0), -1.0).is_err());
    assert_eq!(shown(&cad), ((2.0, 2.0), 30.0), "as it was");
}

#[test]
fn zooming_saved_drawings_modifies_them() {
    let (mut cad, _, [_, window, _]) = with_sheet();
    cad.see_through(window, (1.0, 1.0), 40.0).unwrap();
    let snapshot = cad.snapshot();
    cad.mark_saved(&snapshot);
    assert!(!cad.is_modified());
    cad.see_through(window, (2.0, 1.0), 40.0).unwrap();
    assert!(cad.is_modified(), "though it joins the step saved");
}

#[test]
fn a_command_cancelled_leaves_the_zoom_made_meanwhile() {
    let (mut cad, layout, [_, window, line]) = with_sheet();
    let height = |cad: &CadDocument| {
        cad.document().layout_viewports(layout).unwrap()[0]
            .view
            .height
    };
    cad.enter_viewport(Some(window)).unwrap();
    for cancelled in [true, false] {
        cad.begin_group("LINE");
        cad.add_line(p(0.0, 0.0), p(1.0, 1.0)).unwrap();
        let shows = height(&cad) / 2.0;
        cad.see_through(window, (0.0, 0.0), shows).unwrap();
        cad.add_line(p(1.0, 1.0), p(2.0, 1.0)).unwrap();
        if cancelled {
            cad.cancel_group().unwrap();
            assert_eq!(cad.document().entities().len(), 1);
        } else {
            cad.end_group().unwrap();
            assert_eq!(cad.undo_name(), Some("LINE"));
            cad.undo().unwrap();
        }
        assert_eq!(height(&cad), shows, "cancelled: {cancelled}");
        assert_eq!(cad.document().entities()[0].id(), line);
        assert_eq!(cad.undo_name(), Some("ZOOM"));
    }
}

#[test]
fn what_a_viewport_freezes_is_not_found_through_it() {
    let mut doc = Document::new();
    let layout = doc.sample_sheet("A-01", (200.0, 100.0));
    let furniture = doc.create_layer("Muebles").unwrap();
    let frozen = vec![furniture];
    let sees = |frozen| SampleWindow {
        frozen,
        ..SampleWindow::default()
    };
    let without = doc.sample_window(layout, sees(frozen));
    let with = doc.sample_window(layout, sees(Vec::new()));
    let mut cad = CadDocument::from_document(doc);
    let (line, _) = cad.add_line(p(0.0, 0.0), p(10.0, 0.0)).unwrap();
    cad.set_entity_layer(&[line], furniture).unwrap();
    let found = |cad: &CadDocument| {
        let area = Bounds2::new(p(-1.0, -1.0), p(11.0, 1.0));
        (
            cad.pick(p(5.0, 0.0), 0.5).unwrap(),
            cad.select_window(area, true),
        )
    };
    assert_eq!(found(&cad), (Some(line), vec![line]), "in the Model tab");
    cad.bring_to_front(Space::Layout(layout)).unwrap();
    cad.enter_viewport(Some(without)).unwrap();
    assert_eq!(found(&cad), (None, vec![]));
    cad.enter_viewport(Some(with)).unwrap();
    assert_eq!(found(&cad), (Some(line), vec![line]));
}

/// A viewport `width` by 100 on the paper, showing the whole model.
fn new_viewport(width: f64) -> arq_document::NewViewport {
    arq_document::NewViewport {
        edge: arq_document::ViewportEdge::Frame(arq_geometry::Bounds2::new(
            p(0.0, 0.0),
            p(width, 100.0),
        )),
        view: None,
        visual_style: "2dwireframe".to_owned(),
        locked: false,
    }
}

#[test]
fn viewports_are_made_and_changed_in_a_step() {
    let mut cad = CadDocument::new();
    let sheet = cad.document().layouts()[0].id;
    cad.bring_to_front(Space::Layout(sheet)).unwrap();
    let count = |cad: &CadDocument| cad.document().layout_viewports(sheet).unwrap().len();
    let (ids, _) = cad
        .add_viewports(&[new_viewport(50.0), new_viewport(80.0)])
        .unwrap();
    assert_eq!(count(&cad), 2);
    // One that cannot be leaves none.
    let bad = cad.add_viewports(&[new_viewport(50.0), new_viewport(0.0)]);
    assert!(bad.is_err());
    assert_eq!(count(&cad), 2);
    let locked = arq_document::ViewportChange {
        locked: Some(true),
        ..Default::default()
    };
    let changes = cad.change_viewports(&ids, &locked).unwrap();
    assert_eq!(changes.modified(), ids);
    let all = |cad: &CadDocument| {
        let kept = cad.document().layout_viewports(sheet).unwrap();
        kept.iter().map(|v| v.locked).collect::<Vec<_>>()
    };
    assert_eq!(all(&cad), [true, true]);
    assert!(cad.change_viewports(&ids, &locked).unwrap().is_empty());
    cad.undo().unwrap();
    assert_eq!(all(&cad), [false, false]);
    cad.undo().unwrap();
    assert_eq!(count(&cad), 0);
    cad.redo().unwrap();
    assert_eq!(count(&cad), 2);
    // Erased and brought back, the layout lists it still.
    cad.delete_entities(&ids[..1]).unwrap();
    assert_eq!(count(&cad), 1);
    cad.undo().unwrap();
    assert_eq!(all(&cad), [false, false]);
}

#[test]
fn the_list_of_scales_is_undone() {
    let mut cad = CadDocument::new();
    let before = cad.document().scale_list();
    let mut rows = cad.document().usual_scale_rows();
    rows.truncate(3);
    cad.set_scale_list(&rows).unwrap();
    assert_eq!(cad.undo_name(), Some("SCALELISTEDIT"));
    let after = cad.document().scale_list();
    assert_eq!(after.scales.len(), 3);
    cad.undo().unwrap();
    assert_eq!(cad.document().scale_list(), before);
    cad.redo().unwrap();
    assert_eq!(cad.document().scale_list(), after);
    // Refused, it is no step.
    rows.push(rows[0].clone());
    assert!(cad.set_scale_list(&rows).is_err());
    assert_eq!(cad.document().scale_list(), after);
    assert_eq!(cad.undo_names().len(), 1);
}

#[test]
fn the_unit_of_the_scales_is_undone() {
    let mut cad = CadDocument::new();
    cad.set_scale_unit(Some(6)).unwrap();
    assert_eq!(cad.document().scale_unit(), Some(6));
    cad.undo().unwrap();
    assert_eq!(cad.document().scale_unit(), None);
    cad.redo().unwrap();
    assert_eq!(cad.document().scale_unit(), Some(6));
    // Choosing the units replaces it, in the same step: undone, it is back.
    let mut units = cad.document().units();
    units.insertion_units = 5;
    cad.set_units(units).unwrap();
    assert_eq!(cad.document().model_unit(), Some(10.0));
    cad.undo().unwrap();
    assert_eq!(cad.document().scale_unit(), Some(6));
    assert_eq!(cad.document().model_unit(), Some(1000.0));
    cad.redo().unwrap();
    assert_eq!(cad.document().model_unit(), Some(10.0));
}

fn layout_names(cad: &CadDocument) -> Vec<String> {
    let all = cad.document().layouts().into_iter();
    all.map(|layout| layout.name).collect()
}

#[test]
fn making_and_changing_layouts_is_undone_and_redone_whole() {
    let (mut cad, layout, [circle, window, line]) = with_sheet();
    let start = layout_names(&cad);
    let page = PageSetup {
        size: (420.0, 297.0),
        margins: [5.0; 4],
    };
    let seen = |cad: &CadDocument| {
        let doc = cad.document();
        let sheets: Vec<_> = doc
            .layouts()
            .into_iter()
            .map(|l| {
                let on = doc.entities_of(Space::Layout(l.id));
                (doc.layout_viewports(l.id).unwrap(), on, l)
            })
            .collect();
        sheets
    };
    let first = seen(&cad);
    let mut stages = vec![first.clone()];
    let (made, _) = cad.add_layout("B", Some(page)).unwrap();
    stages.push(seen(&cad));
    let (copy, _) = cad.copy_layout(layout, "C").unwrap();
    assert!(copy.left_out.is_empty());
    stages.push(seen(&cad));
    cad.rename_layout(made, "Bis").unwrap();
    stages.push(seen(&cad));
    cad.move_layout(made, 0).unwrap();
    stages.push(seen(&cad));
    cad.set_page(layout, page).unwrap();
    stages.push(seen(&cad));
    cad.delete_layout(layout).unwrap();
    assert_eq!(cad.document().space_in_front(), Space::Model);
    for id in [circle, window] {
        assert!(cad.document().entity(id).is_none(), "gone with its sheet");
    }
    assert!(cad.document().entity(line).is_some(), "the model's stays");
    stages.push(seen(&cad));
    let names = [
        "LAYOUT",
        "PAGESETUP",
        "LAYOUT",
        "LAYOUT",
        "LAYOUT",
        "LAYOUT",
    ];
    for (name, stage) in names.iter().zip(stages.iter().rev().skip(1)) {
        assert_eq!(cad.undo_name(), Some(*name));
        cad.undo().unwrap();
        assert_eq!(&seen(&cad), stage);
    }
    assert_eq!(layout_names(&cad), start);
    for stage in &stages[1..] {
        cad.redo().unwrap();
        assert_eq!(&seen(&cad), stage);
    }
    // One refused leaves no trace.
    let step = cad.undo_names().len();
    assert!(cad.rename_layout(made, "C").is_err());
    assert!(cad.add_layout("c", Some(page)).is_err());
    assert!(cad.copy_layout(made, "c").is_err());
    assert_eq!(&seen(&cad), stages.last().unwrap());
    assert_eq!(cad.undo_names().len(), step);
}

#[test]
fn the_objects_of_a_layout_undone_are_found_no_more() {
    let (mut cad, layout, _) = with_sheet();
    let (copy, _) = cad.copy_layout(layout, "C").unwrap();
    cad.bring_to_front(Space::Layout(copy.id)).unwrap();
    let found = cad.pick(p(60.0, 50.0), 0.5).unwrap();
    assert!(found.is_some(), "the circle's copy");
    cad.undo().unwrap();
    assert_eq!(cad.document().space_in_front(), Space::Model);
    let line = cad.pick(p(60.0, 50.0), 0.5).unwrap();
    assert!(line.is_some() && line != found, "the model's line");
    cad.redo().unwrap();
    assert_eq!(cad.document().space_in_front(), Space::Layout(copy.id));
    assert_eq!(cad.pick(p(60.0, 50.0), 0.5).unwrap(), found);
}

#[test]
fn a_plot_style_table_for_every_layout_is_one_undo_step() {
    let mut cad = CadDocument::new();
    cad.add_layout("A-02", None).unwrap();
    let ids: Vec<_> = cad.document().layouts().iter().map(|l| l.id).collect();
    let named = |cad: &CadDocument| {
        let layouts = cad.document().layouts().into_iter();
        layouts
            .map(|l| (l.page.plot_styles, l.page.plot_styles_shown))
            .collect::<Vec<_>>()
    };
    let before = named(&cad);
    let changes = cad.set_plot_styles(&ids, "monochrome.ctb").unwrap();
    assert!(changes.document_changed());
    cad.show_plot_styles(ids[0], true).unwrap();
    let after = named(&cad);
    assert!(after.iter().all(|(name, _)| name == "monochrome.ctb"));
    assert!(after[0].1 && !after[1].1);
    cad.undo().unwrap();
    cad.undo().unwrap();
    assert_eq!(named(&cad), before);
}

#[test]
fn page_setups_are_undone_and_redone() {
    let page = |width: f64| GivenSetup {
        page: PageSetup {
            size: (width, 297.0),
            margins: [5.0; 4],
        },
        plot_styles: String::new(),
        options: PlotOptions {
            transparency: Some(true),
            ..PlotOptions::default()
        },
        placing: PlotPlacing::default(),
        shown: None,
    };
    let mut other = Document::new();
    other.put_page_setup("Site", &page(300.0), None).unwrap();
    let mut cad = CadDocument::new();
    let (id, _) = cad.add_layout("A", Some(page(420.0).page)).unwrap();
    let said = |cad: &CadDocument| {
        let setups: Vec<(String, Option<(f64, f64)>)> = cad
            .document()
            .page_setups()
            .into_iter()
            .map(|setup| (setup.name, setup.page.size))
            .collect();
        (setups, cad.document().layout(id).unwrap().page)
    };
    type Step = fn(&mut CadDocument, LayoutId, &Document, &GivenSetup);
    let steps: [Step; 7] = [
        |cad, _, _, page| drop(cad.put_page_setup("One", page, None).unwrap()),
        |cad, id, _, _| drop(cad.use_page_setup(&[id], "One").unwrap()),
        |cad, _, _, _| drop(cad.put_page_setup("Two", &wider(), Some("One")).unwrap()),
        |cad, _, other, _| drop(cad.bring_page_setups(other, &["Site"]).unwrap()),
        |cad, _, _, _| drop(cad.remove_page_setup("Site").unwrap()),
        |cad, _, _, _| drop(cad.remove_page_setup("Two").unwrap()),
        |cad, id, _, page| drop(cad.change_setup(&[id], page).unwrap()),
    ];
    let mut states = vec![said(&cad)];
    for step in steps {
        step(&mut cad, id, &other, &page(500.0));
        assert_eq!(cad.undo_name(), Some("PAGESETUP"));
        states.push(said(&cad));
        assert_ne!(states[states.len() - 1], states[states.len() - 2]);
    }
    for state in states.iter().rev().skip(1) {
        cad.undo().unwrap();
        assert_eq!(said(&cad), *state);
    }
    for state in &states[1..] {
        cad.redo().unwrap();
        assert_eq!(said(&cad), *state);
    }
}

fn wider() -> GivenSetup {
    GivenSetup {
        page: PageSetup {
            size: (900.0, 600.0),
            margins: [0.0; 4],
        },
        plot_styles: "monochrome.ctb".to_owned(),
        options: PlotOptions::default(),
        placing: PlotPlacing::default(),
        shown: Some(true),
    }
}
