//! Transparency as the viewport draws it (ADR 0048): which one an entity is
//! drawn with. Whether it is shown (TRANSPARENCYDISPLAY) is the user's, not
//! the drawing's, so it is not kept here.

use acadrust::types::Transparency as CodecTransparency;

/// The most transparent an entity is drawn, as AutoCAD sets it: 90 %.
pub const MAX_TRANSPARENCY_PERCENT: u8 = 90;

/// A transparency as an entity sets it.
#[derive(Clone, Copy, Debug, PartialEq, Eq, Hash)]
pub enum TransparencySetting {
    /// Its layer's.
    ByLayer,
    /// The block reference's that holds it.
    ByBlock,
    /// Its own.
    Own(Transparency),
}

/// How much of its opacity something dimmed keeps.
const DIMMED: f64 = 0.35;

/// The transparency something is drawn with: a percentage from 0 (opaque)
/// to 90 (ADR 0048 D2); and whether it is dimmed besides, as an annotation
/// is that lacks the current scale (ADR 0073 D5).
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq, Hash, PartialOrd, Ord)]
pub struct Transparency {
    percent: u8,
    dimmed: bool,
}

impl Transparency {
    /// Opaque: 0 %.
    pub const OPAQUE: Self = Self {
        percent: 0,
        dimmed: false,
    };

    /// `percent`, at most 90.
    pub fn from_percent(percent: u8) -> Self {
        Self {
            percent: percent.min(MAX_TRANSPARENCY_PERCENT),
            dimmed: false,
        }
    }

    /// Its percentage, 0 to 90.
    pub fn percent(self) -> u8 {
        self.percent
    }

    /// The same, dimmed.
    #[must_use]
    pub fn dimmed(self) -> Self {
        Self {
            dimmed: true,
            ..self
        }
    }

    /// Whether it is dimmed.
    pub fn is_dimmed(self) -> bool {
        self.dimmed
    }

    /// Whether it is opaque: 0 %, and not dimmed.
    pub fn is_opaque(self) -> bool {
        self == Self::OPAQUE
    }

    /// What of it is seen when transparency is `shown`, or is not
    /// (TRANSPARENCYDISPLAY): what is dimmed is dimmed all the same.
    #[must_use]
    pub fn seen(self, shown: bool) -> Self {
        Self {
            percent: if shown { self.percent } else { 0 },
            ..self
        }
    }

    /// The opacity it is drawn with, `1 − percent / 100`: 1 opaque, 0.1 at
    /// 90 % (ADR 0048 D3); about a third of that when dimmed.
    pub fn opacity(self) -> f64 {
        let opacity = 1.0 - f64::from(self.percent) / 100.0;
        if self.dimmed {
            opacity * DIMMED
        } else {
            opacity
        }
    }

    /// The codec's amount (0 opaque, 255 transparent) as a percentage,
    /// rounded as the layer manager shows it, then at most 90.
    fn from_amount(amount: u8) -> Self {
        let percent = (u16::from(amount) * 100 + 127) / 255;
        Self::from_percent(u8::try_from(percent).unwrap_or(u8::MAX))
    }

    /// A layer's transparency as drawn: a layer's own is always explicit;
    /// one that is not counts as opaque.
    pub(crate) fn of_layer(transparency: CodecTransparency) -> Self {
        match transparency {
            CodecTransparency::Explicit(amount) => Self::from_amount(amount),
            CodecTransparency::ByLayer | CodecTransparency::ByBlock => Self::OPAQUE,
        }
    }
}

impl TransparencySetting {
    /// The transparency drawn: ByLayer takes `layer`'s, ByBlock the block
    /// reference's (`block`), or opaque at the top level (ADR 0048 D2).
    pub fn resolve(self, layer: Transparency, block: Option<Transparency>) -> Transparency {
        match self {
            Self::ByLayer => layer,
            Self::ByBlock => block.unwrap_or(Transparency::OPAQUE),
            Self::Own(own) => own,
        }
    }

    pub(crate) fn from_codec(transparency: CodecTransparency) -> Self {
        match transparency {
            CodecTransparency::ByLayer => Self::ByLayer,
            CodecTransparency::ByBlock => Self::ByBlock,
            CodecTransparency::Explicit(amount) => Self::Own(Transparency::from_amount(amount)),
        }
    }
}

#[cfg(test)]
#[path = "transparency_tests.rs"]
mod tests;
