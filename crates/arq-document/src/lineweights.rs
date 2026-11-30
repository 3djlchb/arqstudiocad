//! Lineweights as the viewport draws them (ADR 0047): which one an entity
//! is drawn with, and whether the drawing shows them (LWDISPLAY).

use acadrust::types::LineWeight as CodecLineWeight;

use crate::document::Document;

/// A lineweight as an entity or a layer sets it.
#[derive(Clone, Copy, Debug, PartialEq, Eq, Hash)]
pub enum LineweightSetting {
    /// Its layer's.
    ByLayer,
    /// The block reference's that holds it.
    ByBlock,
    /// The default lineweight (LWDEFAULT, a user setting).
    Default,
    /// A width in hundredths of a millimetre, 0 to 211.
    Hundredths(u16),
}

/// The lineweight a stroke is drawn with: the default, whose width is the
/// application's (LWDEFAULT), or a width (ADR 0047 D2).
#[derive(Clone, Copy, Debug, PartialEq, Eq, Hash)]
pub enum Lineweight {
    /// LWDEFAULT: 0.25 mm unless the user chose another.
    Default,
    /// A width in hundredths of a millimetre, 0 to 211.
    Hundredths(u16),
}

impl Lineweight {
    /// Its width in millimetres, `default_mm` for [`Lineweight::Default`].
    pub fn millimetres(self, default_mm: f64) -> f64 {
        match self {
            Self::Default => default_mm,
            Self::Hundredths(value) => f64::from(value) / 100.0,
        }
    }
}

impl LineweightSetting {
    /// The lineweight drawn: ByLayer takes `layer`'s, ByBlock the block
    /// reference's (`block`), or the default at the top level (ADR 0047 D2).
    pub fn resolve(self, layer: Lineweight, block: Option<Lineweight>) -> Lineweight {
        match self {
            Self::ByLayer => layer,
            Self::ByBlock => block.unwrap_or(Lineweight::Default),
            Self::Default => Lineweight::Default,
            Self::Hundredths(value) => Lineweight::Hundredths(value),
        }
    }

    pub(crate) fn from_codec(weight: CodecLineWeight) -> Self {
        match weight {
            CodecLineWeight::ByLayer => Self::ByLayer,
            CodecLineWeight::ByBlock => Self::ByBlock,
            CodecLineWeight::Default => Self::Default,
            // A value out of the codec's range (a broken file) counts as
            // the default, as it cannot be drawn.
            CodecLineWeight::Value(value) => u16::try_from(value)
                .ok()
                .filter(|v| *v <= 211)
                .map_or(Self::Default, Self::Hundredths),
        }
    }

    /// A layer's lineweight as drawn: a layer's own is never ByLayer or
    /// ByBlock; one that is counts as the default.
    pub(crate) fn of_layer(self) -> Lineweight {
        match self {
            Self::Hundredths(value) => Lineweight::Hundredths(value),
            Self::ByLayer | Self::ByBlock | Self::Default => Lineweight::Default,
        }
    }
}

impl Document {
    /// Whether the drawing shows lineweights (LWDISPLAY, kept in the file;
    /// off in a new drawing).
    pub fn lineweight_display(&self) -> bool {
        self.cad().header.lineweight_display
    }

    /// Shows or hides lineweights (LWDISPLAY). Saved with the drawing; not
    /// an edit of it (ADR 0047 D1).
    pub fn set_lineweight_display(&mut self, shown: bool) {
        self.cad_mut().header.lineweight_display = shown;
    }
}

#[cfg(test)]
#[path = "lineweights_tests.rs"]
mod tests;
