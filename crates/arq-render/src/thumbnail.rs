//! The preview a drawing's file keeps, drawn on save (ADR 0063 D5): the
//! model space's extents as the viewport draws them, its background, view
//! and visual style, in the form AutoCAD writes for the version saved
//! (`Document::thumbnail_format`): a 24-bit DIB of AutoCAD's own size up
//! to 2010, a larger PNG from 2013 on.

use arq_core::{Document, Thumbnail, ThumbnailFormat};

use crate::{Camera, Image, Scene, Style, View, render};

/// A DIB preview's size, as AutoCAD's own.
pub const BMP_SIZE: (u32, u32) = (180, 120);
/// A PNG preview's size: the start page's thumbnails are larger.
pub const PNG_SIZE: (u32, u32) = (360, 240);

/// `doc`'s preview, seen from `view`, shaded or in wireframe, with the
/// faced entities' edges when `edges` (Shaded with Edges), over
/// `background`; `None` for an empty model space, which keeps none.
pub fn thumbnail(
    doc: &Document,
    view: View,
    shaded: bool,
    edges: bool,
    background: [u8; 3],
) -> Option<Thumbnail> {
    let scene = Scene::build_with_edges(doc, view, shaded, edges);
    let bounds = scene.bounds()?;
    let format = doc.thumbnail_format();
    let (width, height) = match format {
        ThumbnailFormat::Bmp => BMP_SIZE,
        ThumbnailFormat::Png => PNG_SIZE,
    };
    let mut camera = Camera::new(width, height);
    camera.fit(bounds);
    let style = Style {
        background,
        lineweights: None,
        transparency: true,
    };
    let image = render(&scene, &camera, style);
    let data = match format {
        ThumbnailFormat::Bmp => dib(&image),
        ThumbnailFormat::Png => png(&image)?,
    };
    Some(Thumbnail { format, data })
}

/// `image` as a DIB: a 40-byte `BITMAPINFOHEADER` and 24-bit pixels,
/// rows bottom to top, each padded to 4 bytes, as AutoCAD reads them. The
/// background is opaque, so the premultiplied pixels are the colors.
pub fn dib(image: &Image) -> Vec<u8> {
    let (width, height) = (image.width as usize, image.height as usize);
    let row = (width * 3).div_ceil(4) * 4;
    let mut out = Vec::with_capacity(40 + row * height);
    let word = |out: &mut Vec<u8>, v: u32| out.extend_from_slice(&v.to_le_bytes());
    word(&mut out, 40);
    word(&mut out, image.width);
    word(&mut out, image.height);
    out.extend_from_slice(&1u16.to_le_bytes());
    out.extend_from_slice(&24u16.to_le_bytes());
    word(&mut out, 0); // BI_RGB
    word(&mut out, u32::try_from(row * height).unwrap_or(0));
    word(&mut out, 0);
    word(&mut out, 0);
    word(&mut out, 0);
    word(&mut out, 0);
    for y in (0..height).rev() {
        let start = out.len();
        for x in 0..width {
            let p = &image.pixels[(y * width + x) * 4..][..3];
            out.extend_from_slice(&[p[2], p[1], p[0]]);
        }
        out.resize(start + row, 0);
    }
    out
}

/// `image` as a PNG file.
pub fn png(image: &Image) -> Option<Vec<u8>> {
    let size = tiny_skia::IntSize::from_wh(image.width, image.height)?;
    tiny_skia::Pixmap::from_vec(image.pixels.clone(), size)?
        .encode_png()
        .ok()
}

#[cfg(test)]
#[path = "thumbnail_tests.rs"]
mod tests;
