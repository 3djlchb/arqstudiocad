//! The preview image a drawing's DWG file keeps (ADR 0063 D5): the start
//! page, the Recent Files list and other programs show it.
//!
//! The application draws it on save and hands it to
//! [`Document::save_with_thumbnail`]: drawing is the renderer's, above
//! this crate. It is written in the form AutoCAD writes for the version
//! saved (ADR 0045): a DIB up to 2010, a PNG from 2013 on
//! ([`Document::thumbnail_format`]).

use acadrust::types::DxfVersion;
use acadrust::{Preview, PreviewFormat};

use crate::document::Document;

/// How a [`Thumbnail`]'s image is encoded.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum ThumbnailFormat {
    /// A Windows DIB: a `BITMAPINFOHEADER`, any palette and the pixels,
    /// without a `.bmp` file's own header. AutoCAD up to 2010.
    Bmp,
    /// A PNG file. AutoCAD 2013 and later.
    Png,
}

/// A preview image to keep in a drawing's file.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Thumbnail {
    /// Its encoding.
    pub format: ThumbnailFormat,
    /// The encoded image.
    pub data: Vec<u8>,
}

impl Thumbnail {
    pub(crate) fn to_codec(&self) -> Preview {
        Preview {
            format: match self.format {
                ThumbnailFormat::Bmp => PreviewFormat::Bmp,
                ThumbnailFormat::Png => PreviewFormat::Png,
            },
            data: self.data.clone(),
        }
    }
}

impl Document {
    /// The form of preview its DWG is written with: AutoCAD's for the
    /// version saved, a DIB up to 2010 and a PNG from 2013 on. A drawing
    /// of R12 or of no known version is saved as 2018, so a PNG.
    pub fn thumbnail_format(&self) -> ThumbnailFormat {
        match self.cad().version {
            DxfVersion::AC1012
            | DxfVersion::AC1014
            | DxfVersion::AC1015
            | DxfVersion::AC1018
            | DxfVersion::AC1021
            | DxfVersion::AC1024 => ThumbnailFormat::Bmp,
            _ => ThumbnailFormat::Png,
        }
    }

    /// The preview the drawing keeps: the one its file held when read, or
    /// none; a save with a thumbnail writes that one instead.
    pub fn thumbnail(&self) -> Option<Thumbnail> {
        let preview = self.cad().preview.as_ref()?;
        let format = match preview.format {
            PreviewFormat::Bmp => ThumbnailFormat::Bmp,
            PreviewFormat::Png => ThumbnailFormat::Png,
            PreviewFormat::Wmf => return None,
        };
        Some(Thumbnail {
            format,
            data: preview.data.clone(),
        })
    }
}

#[cfg(test)]
#[path = "thumbnail_tests.rs"]
mod tests;
