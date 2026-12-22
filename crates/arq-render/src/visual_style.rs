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
}

impl VisualStyle {
    /// The style of the application's name for it (`"2dwireframe"`,
    /// `"wireframe"`, `"shaded"`, `"shadededges"`, `"hidden"`); `None` for
    /// one not drawn yet or unknown.
    pub fn from_name(name: &str) -> Option<Self> {
        match name.to_ascii_lowercase().as_str() {
            "2dwireframe" | "wireframe" => Some(Self::Wireframe),
            "shaded" => Some(Self::Shaded),
            "shadededges" => Some(Self::ShadedWithEdges),
            "hidden" => Some(Self::Hidden),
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
        }
    }

    /// Whether it draws faces, through a depth test.
    pub fn shaded(self) -> bool {
        self != Self::Wireframe
    }

    /// Whether the faced objects' own lines, their edges and isolines, are
    /// drawn over their faces.
    pub(crate) fn edges(self) -> bool {
        matches!(self, Self::ShadedWithEdges | Self::Hidden)
    }

    /// Whether faces take the background's color, unlit and opaque, and
    /// curved faces show their silhouettes.
    pub(crate) fn hidden(self) -> bool {
        self == Self::Hidden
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
        ] {
            assert_eq!(VisualStyle::from_name(style.name()), Some(style));
        }
        assert_eq!(
            VisualStyle::from_name("2dwireframe"),
            Some(VisualStyle::Wireframe)
        );
        assert_eq!(VisualStyle::from_name("Hidden"), Some(VisualStyle::Hidden));
        assert_eq!(VisualStyle::from_name("xray"), None, "not drawn yet");
        assert!(!VisualStyle::Wireframe.shaded() && VisualStyle::Hidden.shaded());
        assert!(!VisualStyle::Shaded.edges() && VisualStyle::Hidden.edges());
        assert!(VisualStyle::Hidden.hidden() && !VisualStyle::ShadedWithEdges.hidden());
    }
}
