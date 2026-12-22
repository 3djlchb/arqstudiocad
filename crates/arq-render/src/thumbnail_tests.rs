//! The preview a drawing's file keeps, drawn on save (ADR 0063 D5).

use std::path::Path;

use arq_core::{CadDocument, ThumbnailFormat};
use arq_geometry::Point2;

use super::*;

const DARK: [u8; 3] = [33, 40, 48];

fn p(x: f64, y: f64) -> Point2 {
    Point2::new(x, y).unwrap()
}

/// A drawing whose extents are a cross from (0, 0) to (300, 200): it fills
/// a 3:2 preview, its lines across the middle.
fn cross() -> CadDocument {
    let mut cad = CadDocument::new();
    cad.add_line(p(0.0, 0.0), p(300.0, 200.0)).unwrap();
    cad.add_line(p(0.0, 200.0), p(300.0, 0.0)).unwrap();
    cad
}

fn image(width: u32, height: u32, rgb: impl Fn(u32, u32) -> [u8; 3]) -> Image {
    let mut pixels = Vec::new();
    for y in 0..height {
        for x in 0..width {
            let [r, g, b] = rgb(x, y);
            pixels.extend_from_slice(&[r, g, b, 255]);
        }
    }
    Image {
        width,
        height,
        pixels,
    }
}

fn word(bytes: &[u8], at: usize) -> u32 {
    u32::from_le_bytes(bytes[at..at + 4].try_into().unwrap())
}

#[test]
fn a_dib_as_autocad_reads_it() {
    // 3 x 2: rows of 9 bytes padded to 12, the bottom row first, BGR.
    let img = image(3, 2, |x, y| [x as u8 * 10, y as u8 * 100, 7]);
    let dib = dib(&img);
    assert_eq!(word(&dib, 0), 40, "BITMAPINFOHEADER");
    assert_eq!((word(&dib, 4), word(&dib, 8)), (3, 2), "bottom-up");
    assert_eq!(u16::from_le_bytes([dib[14], dib[15]]), 24);
    assert_eq!(word(&dib, 16), 0, "BI_RGB");
    assert_eq!(word(&dib, 20), 24, "the pixels' size");
    assert_eq!(word(&dib, 32), 0, "no palette");
    assert_eq!(dib.len(), 40 + 24);
    let bottom = &dib[40..52];
    assert_eq!(&bottom[..9], &[7, 100, 0, 7, 100, 10, 7, 100, 20]);
    assert_eq!(&bottom[9..], &[0, 0, 0], "padding");
    assert_eq!(&dib[52..55], &[7, 0, 0], "the top row last");
}

#[test]
fn a_png_holds_the_image() {
    let img = image(4, 3, |x, y| [x as u8 * 60, y as u8 * 80, 200]);
    let png = png(&img).unwrap();
    let back = tiny_skia::Pixmap::decode_png(&png).unwrap();
    assert_eq!((back.width(), back.height()), (4, 3));
    let at = back.pixel(3, 2).unwrap();
    assert_eq!(
        (at.red(), at.green(), at.blue(), at.alpha()),
        (180, 160, 200, 255)
    );
}

#[test]
fn a_new_drawing_keeps_a_png_of_its_extents() {
    let cad = cross();
    let kept = thumbnail(cad.document(), View::Top, VisualStyle::Wireframe, DARK).unwrap();
    assert_eq!(kept.format, ThumbnailFormat::Png);
    let back = tiny_skia::Pixmap::decode_png(&kept.data).unwrap();
    assert_eq!((back.width(), back.height()), PNG_SIZE);
    let rgb = |x, y| {
        let c = back.pixel(x, y).unwrap();
        [c.red(), c.green(), c.blue()]
    };
    assert_eq!(rgb(2, 120), DARK, "the background");
    assert_eq!(rgb(180, 1), DARK);
    let [r, g, b] = rgb(180, 120);
    assert!(
        r > 200 && g > 200 && b > 200,
        "the lines cross in the middle, white"
    );
}

#[test]
fn the_background_and_the_view_are_the_viewport_s() {
    let cad = cross();
    let light = thumbnail(
        cad.document(),
        View::Top,
        VisualStyle::Wireframe,
        [255, 255, 255],
    )
    .unwrap();
    let back = tiny_skia::Pixmap::decode_png(&light.data).unwrap();
    let c = back.pixel(2, 120).unwrap();
    assert_eq!((c.red(), c.green(), c.blue()), (255, 255, 255));
    let c = back.pixel(180, 120).unwrap();
    assert!(
        c.red() < 60 && c.green() < 60 && c.blue() < 60,
        "ACI 7 black on light"
    );
    // Seen from the front, lines in the plan are a line along the middle.
    let front = thumbnail(cad.document(), View::Front, VisualStyle::Wireframe, DARK).unwrap();
    assert_ne!(front.data, light.data);
}

#[test]
fn an_empty_drawing_keeps_none() {
    assert_eq!(
        thumbnail(
            CadDocument::new().document(),
            View::Top,
            VisualStyle::Wireframe,
            DARK
        ),
        None
    );
}

#[test]
#[ignore = "needs tools/fetch_codec_samples.py"]
fn a_2000_drawing_keeps_a_dib_of_autocad_s_size() {
    let path =
        Path::new(env!("CARGO_MANIFEST_DIR")).join("../../target/corpus/libredwg/example_2000.dwg");
    let cad = CadDocument::open(path).unwrap();
    let kept = thumbnail(cad.document(), View::Top, VisualStyle::Wireframe, DARK).unwrap();
    assert_eq!(kept.format, ThumbnailFormat::Bmp);
    assert_eq!((word(&kept.data, 4), word(&kept.data, 8)), BMP_SIZE);
    assert_eq!(
        kept.data.len(),
        40 + 540 * 120,
        "rows of 540 bytes, no padding"
    );
}
