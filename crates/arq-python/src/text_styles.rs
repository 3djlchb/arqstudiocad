//! `CadTextStyle`: a text style of the drawing (ADR 0061 D4), read with
//! `CadDocument.text_style` and set, changed by `replace`, with
//! `CadDocument.set_text_style`. The oblique angle is in radians (ADR 0010).

use arq_core::TextStyle;
use pyo3::prelude::*;

/// A text style, as the drawing keeps it: its font (a file and, for a
/// TrueType font, its family), fixed height (0 asks each time), width
/// factor, oblique angle in radians and Annotative; its orientation and
/// whether it comes from an external reference are read only.
#[pyclass(frozen, eq, from_py_object, module = "arqstudiocad._core")]
#[derive(Clone, PartialEq)]
pub struct CadTextStyle(pub TextStyle);

#[pymethods]
impl CadTextStyle {
    /// A copy with the values given changed; the drawing checks them when
    /// it is set.
    #[pyo3(signature = (
        *,
        font_file = None,
        font_family = None,
        big_font_file = None,
        height = None,
        width_factor = None,
        oblique = None,
        annotative = None,
    ))]
    #[allow(clippy::too_many_arguments)]
    fn replace(
        &self,
        font_file: Option<String>,
        font_family: Option<String>,
        big_font_file: Option<String>,
        height: Option<f64>,
        width_factor: Option<f64>,
        oblique: Option<f64>,
        annotative: Option<bool>,
    ) -> Self {
        let s = &self.0;
        Self(TextStyle {
            font_file: font_file.unwrap_or_else(|| s.font_file.clone()),
            font_family: font_family.unwrap_or_else(|| s.font_family.clone()),
            big_font_file: big_font_file.unwrap_or_else(|| s.big_font_file.clone()),
            height: height.unwrap_or(s.height),
            width_factor: width_factor.unwrap_or(s.width_factor),
            oblique: oblique.unwrap_or(s.oblique),
            annotative: annotative.unwrap_or(s.annotative),
            ..s.clone()
        })
    }

    /// Its name, as the drawing spells it.
    #[getter]
    fn name(&self) -> &str {
        &self.0.name
    }

    /// Its font's file: ``"arial.ttf"``, ``"romans.shx"`` or ``"txt"``.
    #[getter]
    fn font_file(&self) -> &str {
        &self.0.font_file
    }

    /// A TrueType font's family name (``"Arial"``); ``""`` for SHX.
    #[getter]
    fn font_family(&self) -> &str {
        &self.0.font_family
    }

    /// The SHX big font for Asian languages; ``""`` for none.
    #[getter]
    fn big_font_file(&self) -> &str {
        &self.0.big_font_file
    }

    /// The fixed text height; 0 asks for one each time.
    #[getter]
    fn height(&self) -> f64 {
        self.0.height
    }

    /// How wide its letters are drawn: 1 as designed, 0.01 to 100.
    #[getter]
    fn width_factor(&self) -> f64 {
        self.0.width_factor
    }

    /// How far its letters lean, in radians, within ±85°.
    #[getter]
    fn oblique(&self) -> f64 {
        self.0.oblique
    }

    /// Its texts drawn at paper size for each annotation scale.
    #[getter]
    fn annotative(&self) -> bool {
        self.0.annotative
    }

    /// Drawn backwards (read only).
    #[getter]
    fn backwards(&self) -> bool {
        self.0.backwards
    }

    /// Drawn upside down (read only).
    #[getter]
    fn upside_down(&self) -> bool {
        self.0.upside_down
    }

    /// Drawn vertically (read only).
    #[getter]
    fn vertical(&self) -> bool {
        self.0.vertical
    }

    /// From an external reference: shown, never changed.
    #[getter]
    fn external(&self) -> bool {
        self.0.external
    }

    fn __repr__(&self) -> String {
        let s = &self.0;
        format!(
            "CadTextStyle(name={:?}, font_file={:?}, font_family={:?}, height={:?}, width_factor={:?}, oblique={:?}, annotative={})",
            s.name,
            s.font_file,
            s.font_family,
            s.height,
            s.width_factor,
            s.oblique,
            if s.annotative { "True" } else { "False" },
        )
    }
}

pub fn register(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_class::<CadTextStyle>()
}
