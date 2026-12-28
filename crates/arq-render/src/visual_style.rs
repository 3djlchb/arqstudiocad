//! The visual styles the renderers draw (ADR 0057), by the names the
//! application gives them.

/// What a scene draws: lines only, or faces as each shaded style draws
/// them (ADR 0057 D6).
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq, Hash)]
pub enum VisualStyle {
    /// Lines only: the 2D and the 3D wireframe (which differ in their
    /// projection, not here).
    #[default]
    Wireframe,
    /// Faces lit, hiding what lies behind them; the faced objects' edges
    /// not drawn.
    Shaded,
    /// Shaded, with the faced objects' edges and isolines over their faces.
    ShadedWithEdges,
    /// Faces in the background's color, hiding what lies behind them, with
    /// the faced objects' edges and their silhouettes.
    Hidden,
    /// Faces lit and half see-through ([`XRAY_TRANSPARENCY`]), with the
    /// faced objects' edges and isolines: those behind a face seen through
    /// it, veiled.
    XRay,
}

/// How see-through X-Ray draws faces, at least: an object already more
/// transparent keeps its own (ADR 0057, delivery 4).
pub(crate) const XRAY_TRANSPARENCY: u8 = 50;

impl VisualStyle {
    /// The style of the application's name for it (`"2dwireframe"`,
    /// `"wireframe"`, `"shaded"`, `"shadededges"`, `"hidden"`, `"xray"`);
    /// `None` for one not drawn yet or unknown.
    pub fn from_name(name: &str) -> Option<Self> {
        match name.to_ascii_lowercase().as_str() {
            "2dwireframe" | "wireframe" => Some(Self::Wireframe),
            "shaded" => Some(Self::Shaded),
            "shadededges" => Some(Self::ShadedWithEdges),
            "hidden" => Some(Self::Hidden),
            "xray" => Some(Self::XRay),
            _ => None,
        }
    }

    /// The application's name for it; `"wireframe"` for both wireframes.
    pub fn name(self) -> &'static str {
        match self {
            Self::Wireframe => "wireframe",
            Self::Shaded => "shaded",
            Self::ShadedWithEdges => "shadededges",
            Self::Hidden => "hidden",
            Self::XRay => "xray",
        }
    }

    /// Whether it draws faces, through a depth test.
    pub fn shaded(self) -> bool {
        self != Self::Wireframe
    }

    /// Whether its faces are lit, in their objects' colors.
    pub(crate) fn lit(self) -> bool {
        self.shaded() && !self.hidden()
    }

    /// Whether the faced objects' own lines, their edges and isolines, are
    /// drawn over their faces.
    pub(crate) fn edges(self) -> bool {
        matches!(self, Self::ShadedWithEdges | Self::Hidden | Self::XRay)
    }

    /// Whether faces take the background's color, unlit and opaque, and
    /// curved faces show their silhouettes.
    pub(crate) fn hidden(self) -> bool {
        self == Self::Hidden
    }

    /// Whether faces are drawn at least [`XRAY_TRANSPARENCY`] see-through.
    pub(crate) fn xray(self) -> bool {
        self == Self::XRay
    }
}

#[cfg(test)]
mod tests {
    use super::VisualStyle;

    #[test]
    fn each_style_by_its_name() {
        for style in [
            VisualStyle::Wireframe,
            VisualStyle::Shaded,
            VisualStyle::ShadedWithEdges,
            VisualStyle::Hidden,
            VisualStyle::XRay,
        ] {
            assert_eq!(VisualStyle::from_name(style.name()), Some(style));
        }
        assert_eq!(
            VisualStyle::from_name("2dwireframe"),
            Some(VisualStyle::Wireframe)
        );
        assert_eq!(VisualStyle::from_name("Hidden"), Some(VisualStyle::Hidden));
        assert_eq!(VisualStyle::from_name("XRay"), Some(VisualStyle::XRay));
        assert_eq!(VisualStyle::from_name("realistic"), None, "not drawn yet");
        assert!(!VisualStyle::Wireframe.shaded() && VisualStyle::Hidden.shaded());
        assert!(!VisualStyle::Shaded.edges() && VisualStyle::Hidden.edges());
        assert!(VisualStyle::Hidden.hidden() && !VisualStyle::ShadedWithEdges.hidden());
        assert!(VisualStyle::XRay.shaded() && VisualStyle::XRay.edges());
        assert!(VisualStyle::XRay.xray() && !VisualStyle::XRay.hidden());
    }
}
