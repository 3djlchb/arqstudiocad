//! Annotative texts made for the tests of the crates that show them
//! (`test-support`), as a file may keep them.

use acadrust::Handle;
use acadrust::entities::{EntityType, Text};
use acadrust::objects::{Dictionary, ObjectContextData, ObjectContextKind, ObjectType};
use acadrust::types::{Vector2, Vector3};

use crate::document::Document;
use crate::entity::EntityId;

impl Document {
    /// Has only these scales in the list, `1:n`, one unit of paper in one of
    /// the drawing.
    pub fn sample_scales(&mut self, scales: &[f64]) {
        let row = |&drawing: &f64| crate::ScaleRow {
            id: None,
            name: format!("1:{drawing}"),
            paper: 1.0,
            drawing,
        };
        let rows: Vec<_> = scales.iter().map(row).collect();
        self.set_scale_list(&rows).expect("a list of scales");
    }

    /// A text in the model with a look at each of `places`: a scale of the
    /// list, 50 for 1:50, and where the text is at it. It is `height` high
    /// on the paper.
    pub fn sample_note(
        &mut self,
        text: &str,
        height: f64,
        places: &[(f64, (f64, f64))],
    ) -> EntityId {
        let (first, (x, y)) = places[0];
        let mut note = Text::with_value(text, Vector3::new(x, y, 0.0));
        note.height = height * first;
        let id = self.place(EntityType::Text(note)).expect("a text");
        let scale = |n: f64| {
            let kept = self.kept_scales();
            let found = kept.iter().find(|s| s.drawing_units == n);
            found.expect("a scale of the list").handle
        };
        let scales: Vec<Handle> = places.iter().map(|(n, _)| scale(*n)).collect();
        let cad = self.cad_mut();
        let [root, manager, list] = [(); 3].map(|()| cad.allocate_handle());
        let mut entries = Vec::new();
        for (n, ((_, (x, y)), scale)) in places.iter().zip(scales).enumerate() {
            let leaf = cad.allocate_handle();
            entries.push((format!("*A{}", n + 1), leaf));
            let data = ObjectContextData {
                handle: leaf,
                owner_handle: list,
                reactors: vec![list],
                xdictionary_handle: None,
                class_version: 4,
                has_file_to_extension_dictionary: true,
                uses_legacy_mleader_context_base: false,
                is_default: n == 0,
                scale,
                kind: ObjectContextKind::Text {
                    horizontal_mode: 0,
                    rotation: 0.0,
                    insertion: Vector2::new(*x, *y),
                    alignment: Vector2::new(0.0, 0.0),
                },
            };
            let data = ObjectType::ObjectContextData(Box::new(data));
            cad.objects.insert(leaf, data);
        }
        let named = |name: &str, handle| vec![(name.to_owned(), handle)];
        for (handle, owner, entries) in [
            (root, id, named("AcDbContextDataManager", manager)),
            (manager, root, named("ACDB_ANNOTATIONSCALES", list)),
            (list, manager, entries),
        ] {
            let mut made = Dictionary::new();
            (made.handle, made.owner, made.entries) = (handle, owner, entries);
            cad.objects.insert(handle, ObjectType::Dictionary(made));
        }
        if let Some(note) = cad.get_entity_mut(id) {
            note.common_mut().xdictionary_handle = Some(root);
        }
        self.sync_entity(id.value());
        id.value()
    }
}
