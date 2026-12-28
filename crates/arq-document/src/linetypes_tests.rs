use super::*;

#[test]
fn parses_simple_and_complex_lin_definitions() {
    let parsed =
        parse_linetype_file("; sample\n*DASHED,Dashed __ __\nA,0.5,-0.25,0,-0.25\n").unwrap();
    assert_eq!(parsed[0].name, "DASHED");
    assert_eq!(parsed[0].description, "Dashed __ __");
    assert_eq!(parsed[0].pattern, [0.5, -0.25, 0.0, -0.25]);
    let parsed = parse_linetype_file(
        "*TEXT,Text\nA,.5,-.2,[\"HW, GAS\",STANDARD,S=.1,U=0,X=-.1,Y=-.05],-.2\n",
    )
    .unwrap();
    assert_eq!(parsed[0].pattern, [0.5, -0.2, -0.2]);
    assert_eq!(parsed[0].complex[0].segment_index, 1);
    assert_eq!(
        parsed[0].complex[0].content,
        LinetypeComplexContent::Text {
            text: "HW, GAS".to_owned(),
            style_name: "STANDARD".to_owned(),
        }
    );
    assert_eq!(
        parsed[0].complex[0].rotation_mode,
        LinetypeRotationMode::Upright
    );
    assert_eq!(parsed[0].complex[0].offset, [-0.1, -0.05]);

    let shape = parse_linetype_file(
        "*FENCE,Fence\nA,6.35,-2.54,[CIRC1,ltypeshp.shx,X=-2.54,S=2.54],-2.54\n",
    )
    .unwrap();
    assert_eq!(
        shape[0].complex[0].content,
        LinetypeComplexContent::Shape {
            name: "CIRC1".to_owned(),
            shape_file: "ltypeshp.shx".to_owned(),
        }
    );
    assert!(parse_linetype_file("*BAD,Bad\nA,1,[CIRC1],-1\n").is_err());

    let escaped = parse_linetype_file(
        r#"*QUOTED,Quoted text
A,1,["A \"B\"",STANDARD],-1
"#,
    )
    .unwrap();
    assert_eq!(
        escaped[0].complex[0].content,
        LinetypeComplexContent::Text {
            text: "A \"B\"".to_owned(),
            style_name: "STANDARD".to_owned(),
        }
    );
}

#[test]
fn resolved_shx_shape_number_is_written_to_the_linetype_record() {
    let mut definition = parse_linetype_file("*FENCE,Fence\nA,1,-1,[CIRC1,ltypeshp.shx,S=1],-1\n")
        .unwrap()
        .remove(0);
    let LinetypeComplexContent::Shape { name, .. } = &mut definition.complex[0].content else {
        panic!("expected SHX shape descriptor");
    };
    *name = "#42".to_owned();

    let entry = codec_linetype(&definition);
    let complex = entry.elements[1].complex.as_ref().unwrap();
    assert_eq!(
        complex.content,
        CodecLinetypeComplexContent::Shape { shape_number: 42 }
    );
}

#[test]
fn linetype_loading_is_all_or_nothing_and_part_of_undo_recording() {
    let mut doc = crate::Document::new();
    doc.begin_change().unwrap();
    let values = parse_linetype_file("*DASHED,Dashed\nA,0.5,-0.25\n").unwrap();
    doc.load_linetypes(&values).unwrap();
    let change = doc.commit_change().unwrap();
    assert_eq!(doc.linetypes(), ["Continuous", "DASHED"]);
    assert!(change.summary().document_changed());

    doc.begin_change().unwrap();
    let invalid = LinetypeDefinition {
        name: "BROKEN".into(),
        description: String::new(),
        pattern: vec![f64::NAN],
        complex: Vec::new(),
    };
    assert!(doc.load_linetypes(&[invalid]).is_err());
    doc.rollback_change().unwrap();
    assert!(doc.linetypes().iter().all(|name| name != "BROKEN"));
}

#[test]
fn simple_linetype_definitions_survive_dxf_round_trip() {
    let mut doc = crate::Document::new();
    let definitions = parse_linetype_file("*DASHDOT,Dash dot\nA,0.5,-0.25,0,-0.25\n").unwrap();
    doc.begin_change().unwrap();
    doc.load_linetypes(&definitions).unwrap();
    doc.commit_change().unwrap();

    let bytes = doc.to_dxf_bytes().unwrap();
    let reopened = crate::Document::from_dxf_bytes(bytes).unwrap();
    let round_trip = reopened
        .linetype_definitions()
        .into_iter()
        .find(|item| item.name == "DASHDOT")
        .unwrap();
    assert_eq!(round_trip.description, "Dash dot");
    assert_eq!(round_trip.pattern, [0.5, -0.25, 0.0, -0.25]);
}

#[test]
fn a_known_shape_is_kept_by_its_number_and_read_back_by_its_name() {
    // FENCELINE1's CIRC1 is shape 133 of ltypeshp.shx: written as 133, not
    // 0, and named CIRC1 again when read, so it can still be drawn.
    let definitions = parse_linetype_file(
        "*FENCELINE1,Fence\nA,6.35,-2.54,[CIRC1,ltypeshp.shx,X=-2.54,S=2.54],-2.54,25.4\n\
         *DRAINAGE,Drainage\nA,5.08,[RIGHT_ARROW,qcadshp.shx,S=2.54,R=180],5.08\n",
    )
    .unwrap();
    let entry = codec_linetype(&definitions[0]);
    assert_eq!(
        entry.elements[1].complex.as_ref().unwrap().content,
        CodecLinetypeComplexContent::Shape { shape_number: 133 }
    );
    let mut doc = crate::Document::new();
    doc.begin_change().unwrap();
    doc.load_linetypes(&definitions).unwrap();
    doc.commit_change().unwrap();
    let shapes = |doc: &crate::Document| {
        let mut found: Vec<(String, String)> = doc
            .linetype_definitions()
            .into_iter()
            .flat_map(|definition| definition.complex)
            .filter_map(|complex| match complex.content {
                LinetypeComplexContent::Shape { name, shape_file } => {
                    Some((name, shape_file.to_lowercase()))
                }
                LinetypeComplexContent::Text { .. } => None,
            })
            .collect();
        found.sort();
        found
    };
    let expected = [
        ("CIRC1".to_owned(), "ltypeshp.shx".to_owned()),
        ("RIGHT_ARROW".to_owned(), "qcadshp.shx".to_owned()),
    ];
    assert_eq!(shapes(&doc), expected);
    let dxf = crate::Document::from_dxf_bytes(doc.to_dxf_bytes().unwrap()).unwrap();
    assert_eq!(shapes(&dxf), expected, "through DXF");
    let folder = tempfile::tempdir().unwrap();
    let path = folder.path().join("shapes.dwg");
    std::fs::write(&path, doc.to_dwg_bytes().unwrap()).unwrap();
    let dwg = crate::Document::open(&path).unwrap();
    assert_eq!(shapes(&dwg), expected, "through DWG");
    // An unknown number keeps its number.
    assert_eq!(shape_name("ltypeshp.shx", 99), "#99");
    assert_eq!(shape_number("C:\\fonts\\LTYPESHP.SHX", "circ1"), 133);
    assert_eq!(shape_number("ltypeshp.shx", "NOPE"), 0);
}

#[test]
fn a_drawing_is_imperial_only_in_imperial_units() {
    let imperial = |measurement: i16, units: i16| {
        let mut doc = crate::Document::new();
        doc.cad_mut().header.measurement = measurement;
        doc.cad_mut().header.insertion_units = units;
        doc.is_imperial()
    };
    for units in [1, 2, 3, 8, 9, 10, 21, 22, 23, 24] {
        assert!(imperial(0, units), "INSUNITS {units}");
    }
    // Without units, as a new drawing here; in metric units; or metric.
    for units in [0, 4, 5, 6, 7, 14] {
        assert!(!imperial(0, units), "INSUNITS {units}");
    }
    assert!(!imperial(1, 1), "a metric drawing in inches");
    assert!(!crate::Document::new().is_imperial());
}

#[test]
fn an_entitys_linetype_reads_the_same_without_building_the_entity() {
    let mut doc = crate::Document::new();
    let values = parse_linetype_file("*DASHED,Dashed\nA,0.5,-0.25\n").unwrap();
    doc.load_linetypes(&values).unwrap();
    let dashed = doc.create_layer("Dashed layer").unwrap();
    doc.set_layer_linetype(dashed, "DASHED").unwrap();
    let zero = doc.current_layer().id();
    let line = |doc: &mut crate::Document, y: f64, layer| {
        let at = |x| arq_geometry::Point2::new(x, y).unwrap();
        let geometry = arq_geometry::Line::new(at(0.0), at(4.0)).unwrap();
        doc.add_entity(crate::PlanGeometry::new(geometry.into()), layer)
            .unwrap()
    };
    let by_layer = line(&mut doc, 0.0, dashed);
    let own = line(&mut doc, 1.0, zero);
    doc.set_entity_linetype(own, "DASHED").unwrap();
    doc.set_entity_linetype_scale(own, 2.5).unwrap();
    line(&mut doc, 2.0, zero);

    let expected: Vec<_> = doc
        .entities()
        .iter()
        .map(|e| {
            (
                e.id(),
                e.layer().to_owned(),
                e.linetype().to_owned(),
                e.linetype_scale(),
            )
        })
        .collect();
    let read: Vec<_> = doc
        .styles_in(crate::Space::Model)
        .map(|o| {
            (
                o.id,
                o.layer.to_owned(),
                o.linetype.to_owned(),
                o.linetype_scale,
            )
        })
        .collect();
    assert_eq!(read, expected);
    assert_eq!(read[0].2, "ByLayer", "{by_layer} on its layer's linetype");
    assert_eq!((read[1].2.as_str(), read[1].3), ("DASHED", 2.5));
    assert_eq!(doc.entity_style(own).map(|o| o.linetype), Some("DASHED"));

    // The layers alike, but for their counts.
    let strip = |layers: Vec<crate::Layer>| -> Vec<_> {
        layers
            .iter()
            .map(|l| (l.name().to_owned(), l.linetype().to_owned()))
            .collect()
    };
    assert_eq!(strip(doc.layers_uncounted()), strip(doc.layers()));
    assert!(doc.layers().iter().any(|l| l.object_count() > 0));
    assert!(doc.layers_uncounted().iter().all(|l| l.object_count() == 0));
}
