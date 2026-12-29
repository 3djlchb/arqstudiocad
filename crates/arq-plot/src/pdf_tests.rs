//! What the file of a PDF has (a submodule of `pdf`).

use super::*;

const RED: PlotInk = PlotInk {
    rgb: [255, 0, 0],
    opacity: 255,
};

const OWN: PlotStroke = PlotStroke {
    width: 0.5,
    end: PlotEnd::Square,
    join: PlotJoin::Miter,
};

fn line(page: &mut PdfPage<'_>, ink: PlotInk) {
    let path = [PlotStep::Move([1.0, 2.0]), PlotStep::Line([3.0, 4.0])];
    page.stroke(ink, OWN, &path);
}

/// `needle` in the file, as text.
pub(crate) fn has(pdf: &[u8], needle: &str) -> bool {
    pdf.windows(needle.len()).any(|w| w == needle.as_bytes())
}

/// The streams of the file, unpacked, that are text.
pub(crate) fn texts(pdf: &[u8]) -> Vec<String> {
    let find = |from: usize, what: &[u8]| {
        pdf[from..]
            .windows(what.len())
            .position(|w| w == what)
            .map(|i| from + i)
    };
    let mut found = Vec::new();
    let mut from = 0;
    while let Some(start) = find(from, b"stream\n") {
        let start = start + 7;
        let end = find(start, b"endstream").expect("its end");
        let mut bytes = Vec::new();
        let packed = &pdf[start..end];
        std::io::Read::read_to_end(&mut flate2::read::ZlibDecoder::new(packed), &mut bytes)
            .expect("zlib");
        found.extend(String::from_utf8(bytes));
        from = end + 9;
    }
    found
}

#[test]
fn a_page_is_as_large_as_its_paper() {
    let mut file = PdfFile::new("Planta ñ", "Program 1.0");
    file.page((420.0, 297.0), false, true).finish();
    let (pdf, layers) = file.finish();
    assert!(pdf.starts_with(b"%PDF-1.7"));
    assert!(pdf.ends_with(b"%%EOF"));
    // 420 mm are 1190.551 points.
    assert!(has(&pdf, "/MediaBox [0 0 1190.55"), "in points");
    assert!(has(&pdf, "841.88"));
    assert!(has(&pdf, "Program 1.0"));
    assert!(layers.is_empty() && !has(&pdf, "OCProperties"));
}

#[test]
fn a_fill_leaves_its_holes_clear_when_told() {
    let mut file = PdfFile::new("", "");
    let mut page = file.page((100.0, 100.0), false, true);
    let path = [PlotStep::Move([1.0, 2.0]), PlotStep::Close];
    page.fill(RED, &path, PlotInside::Odd);
    page.fill(RED, &path, PlotInside::Any);
    page.finish();
    let (pdf, _) = file.finish();
    assert!(texts(&pdf)[0].ends_with("rg\n1 2 m\nh\nf*\n1 2 m\nh\nf\n"));
}

#[test]
fn a_color_is_said_once_and_again_after_a_clip() {
    let mut file = PdfFile::new("", "");
    let mut page = file.page((100.0, 100.0), false, true);
    line(&mut page, RED);
    page.enter(&[vec![[0.0, 0.0], [9.0, 0.0], [9.0, 9.0]]]);
    line(&mut page, RED);
    let blue = PlotInk {
        rgb: [0, 0, 255],
        opacity: 255,
    };
    line(&mut page, blue);
    page.leave();
    line(&mut page, RED);
    let gray = PlotInk {
        rgb: [51; 3],
        opacity: 255,
    };
    line(&mut page, gray);
    page.finish();
    let (pdf, _) = file.finish();
    let path = "1 2 m\n3 4 l\nS\n";
    assert_eq!(
        texts(&pdf),
        [format!(
            "2 J 0 j\n2 M\n1 0 0 RG\n0.5 w\n{path}q\n0 0 m\n9 0 l\n9 9 l\nh\nW* n\n{path}\
             0 0 1 RG\n{path}Q\n{path}0.2 G\n{path}"
        )]
    );
}

#[test]
fn layers_are_said_when_something_is_on_them() {
    let draw = |with: bool| {
        let mut file = PdfFile::new("", "");
        let mut page = file.page((100.0, 100.0), false, with);
        for name in ["Walls", "Empty", "Árboles", "Walls"] {
            page.layer(Some(name));
            if name != "Empty" {
                line(&mut page, RED);
            }
        }
        page.layer(None);
        line(&mut page, RED);
        page.finish();
        file.finish()
    };
    let (pdf, layers) = draw(true);
    assert_eq!(layers, ["Walls", "Árboles"], "none for nothing");
    let text = &texts(&pdf)[0];
    assert_eq!(text.matches("BDC").count(), 3, "{text}");
    assert_eq!(text.matches("EMC").count(), 3, "{text}");
    assert!(text.trim_end().ends_with("S"), "the last on none");
    assert!(has(&pdf, "/OCProperties") && has(&pdf, "(Walls)"));
    let (pdf, layers) = draw(false);
    assert!(layers.is_empty() && !has(&pdf, "/OCG"));
    assert!(!texts(&pdf)[0].contains("BDC"));
}

#[test]
fn an_opacity_is_a_state_shared_by_the_pages() {
    let mut file = PdfFile::new("", "");
    let half = PlotInk {
        opacity: 128,
        ..RED
    };
    for _ in 0..2 {
        let mut page = file.page((100.0, 100.0), false, true);
        line(&mut page, half);
        line(&mut page, half);
        line(&mut page, RED);
        page.finish();
    }
    let (pdf, _) = file.finish();
    for text in texts(&pdf) {
        assert_eq!(text.matches("/G128 gs").count(), 1, "{text}");
        assert_eq!(text.matches("/G255 gs").count(), 1, "{text}");
    }
    let states = pdf.windows(4).filter(|w| w == b"/CA ").count();
    assert_eq!(states, 2, "128 and 255");
    assert!(has(&pdf, "/Count 2"));
}

#[test]
fn a_page_can_be_turned_half_around() {
    let mut file = PdfFile::new("", "");
    file.page((25.4, 50.8), true, true).finish();
    let (pdf, _) = file.finish();
    assert!(texts(&pdf)[0].starts_with("-1 0 0 -1 72 144 cm\n"));
}

#[test]
fn a_picture_keeps_every_row() {
    let mut file = PdfFile::new("", "");
    let mut page = file.page((100.0, 100.0), false, true);
    page.enter(&[]);
    page.picture([10.0, 20.0], [30.0, 40.0], 2, 3, true);
    let rows: Vec<u8> = (0..18).map(|i| i * 13).collect();
    page.picture_rows(&rows[..6]);
    page.picture_rows(&rows[6..]);
    page.leave();
    page.finish();
    let (pdf, _) = file.finish();
    assert!(has(&pdf, "/Width 2") && has(&pdf, "/Height 3"));
    assert!(has(&pdf, "/Mask [255 255 255 255 255 255]"));
    let page = texts(&pdf).pop().unwrap();
    assert!(page.contains("q\n20 0 0 20 10 20 cm\n/P"), "{page}");
    // Its rows, each from the one above: undone, they are the ones given.
    let start = pdf.windows(7).position(|w| w == b"stream\n").unwrap() + 7;
    let mut packed = flate2::read::ZlibDecoder::new(&pdf[start..]);
    let mut bytes = Vec::new();
    std::io::Read::read_to_end(&mut packed, &mut bytes).unwrap();
    let mut above = [0u8; 6];
    let mut back = Vec::new();
    for row in bytes.chunks(7) {
        assert_eq!(row[0], 2, "PNG's Up");
        for (a, b) in above.iter_mut().zip(&row[1..]) {
            *a = a.wrapping_add(*b);
        }
        back.extend(above);
    }
    assert_eq!(back, rows);
}

#[test]
fn a_gradient_is_a_mesh_of_its_triangles() {
    let mut file = PdfFile::new("", "");
    let mut page = file.page((100.0, 100.0), false, true);
    let triangle = PlotTriangle {
        corners: [[0.0, 0.0], [10.0, 0.0], [10.0, 20.0]],
        colors: [[255, 0, 0], [0, 0, 255], [0, 255, 0]],
    };
    page.shade(255, &[triangle]);
    page.shade(255, &[]);
    page.finish();
    let (pdf, _) = file.finish();
    assert!(has(&pdf, "/ShadingType 4"));
    assert!(has(&pdf, "/Decode [0 10 0 20 0 1 0 1 0 1]"));
    let page = texts(&pdf).pop().unwrap();
    assert_eq!(page.matches(" sh\n").count(), 1);
}

#[test]
fn how_lines_end_and_meet_is_said_when_it_changes() {
    let mut file = PdfFile::new("", "");
    let mut page = file.page((100.0, 100.0), false, true);
    let path = [PlotStep::Move([1.0, 2.0]), PlotStep::Line([3.0, 4.0])];
    for (end, join) in [
        (PlotEnd::Butt, PlotJoin::Miter),
        (PlotEnd::Round, PlotJoin::Round),
        (PlotEnd::Round, PlotJoin::Bevel),
        (PlotEnd::Square, PlotJoin::Miter),
        (PlotEnd::Square, PlotJoin::Miter),
    ] {
        page.stroke(
            RED,
            PlotStroke {
                width: 0.5,
                end,
                join,
            },
            &path,
        );
    }
    page.finish();
    let (pdf, _) = file.finish();
    let path = "1 2 m\n3 4 l\nS\n";
    let text = &texts(&pdf)[0];
    let said = format!("0 J\n{path}1 J\n1 j\n{path}2 j\n{path}2 J\n0 j\n{path}{path}");
    assert!(text.ends_with(&said), "{text}");
}
