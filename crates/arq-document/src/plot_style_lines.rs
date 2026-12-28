//! How a plot style table draws lines (ADR 0074 D3): the linetype it gives a
//! color in place of the object's, how its lines end and how they meet; and
//! the numbers a `.ctb` says each with.

/// The dashes, gaps and dots of each linetype of a table, in millimetres on
/// paper, by its number in the file; a gap is negative, a dot nothing long.
///
/// The numbers are the file's. What each looks like is told by its name, and
/// how long its dashes are is ours: no program says how long are its own.
/// Those of ISO are as long as ISO 128 has them for lines 0.5 wide.
const LINETYPES: [&[f64]; 31] = [
    &[],
    &[3.0, -1.5],
    &[0.0, -1.5],
    &[3.0, -1.0, 0.0, -1.0],
    &[1.5, -1.0],
    &[3.0, -2.0],
    &[6.0, -1.5],
    &[3.0, -1.0],
    &[6.0, -2.0],
    &[12.0, -2.0],
    &[4.5, -1.5],
    &[3.0, -1.0, 1.5, -1.0, 1.5, -1.0],
    &[6.0, -1.0, 1.5, -1.0],
    &[6.0, -1.0, 0.0, -1.0, 0.0, -1.0],
    &[6.0, -1.0, 0.0, -1.0],
    &[3.0, -1.0, 0.0, -1.0, 1.5, -1.0, 0.0, -1.0],
    &[0.0, -6.0],
    &[6.0, -1.5],
    &[6.0, -9.0],
    &[12.0, -1.5, 0.0, -1.5],
    &[12.0, -1.5, 0.0, -1.5, 0.0, -1.5],
    &[12.0, -1.5, 0.0, -1.5, 0.0, -1.5, 0.0, -1.5],
    &[0.0, -1.5],
    &[12.0, -1.5, 3.0, -1.5],
    &[12.0, -1.5, 3.0, -1.5, 3.0, -1.5],
    &[6.0, -1.5, 0.0, -1.5],
    &[6.0, -1.5, 6.0, -1.5, 0.0, -1.5],
    &[6.0, -1.5, 0.0, -1.5, 0.0, -1.5],
    &[6.0, -1.5, 6.0, -1.5, 0.0, -1.5, 0.0, -1.5],
    &[6.0, -1.5, 0.0, -1.5, 0.0, -1.5, 0.0, -1.5],
    &[6.0, -1.5, 6.0, -1.5, 0.0, -1.5, 0.0, -1.5, 0.0, -1.5],
];
/// The first of ISO's, which a table's scale does not reach.
const FIRST_ISO: u8 = 17;

/// How a line ends.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub enum PlotEnd {
    /// Where it says.
    Butt,
    /// Half its width further. How an object's own line is plotted.
    #[default]
    Square,
    /// In half a circle.
    Round,
    /// In a point.
    Diamond,
}

/// How two lines of a path meet.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub enum PlotJoin {
    /// In a corner. How an object's own lines are plotted.
    #[default]
    Miter,
    /// In a corner cut off.
    Bevel,
    /// In a circle.
    Round,
    /// In a point.
    Diamond,
}

/// How a table draws the lines of a color.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct PlotLine {
    /// The number of its linetype; `None`: the object's.
    linetype: Option<u8>,
    /// How many times as long the table makes it.
    factor: f64,
    /// How its lines end.
    pub end: PlotEnd,
    /// How they meet.
    pub join: PlotJoin,
}

impl Default for PlotLine {
    /// As the objects say.
    fn default() -> Self {
        Self::said(-1, -1, -1, 1.0)
    }
}

impl PlotLine {
    /// As the numbers of a file say; what they do not say, as the object's.
    /// `factor` is how many times as long the table makes its linetypes.
    pub(crate) fn said(linetype: i32, end: i32, join: i32, factor: f64) -> Self {
        let linetype = u8::try_from(linetype).ok();
        let linetype = linetype.filter(|n| usize::from(*n) < LINETYPES.len());
        let scaled = linetype.is_some_and(|n| n < FIRST_ISO) && factor.is_finite() && factor > 0.0;
        Self {
            linetype,
            factor: if scaled { factor } else { 1.0 },
            end: match end {
                0 => PlotEnd::Butt,
                2 => PlotEnd::Round,
                3 => PlotEnd::Diamond,
                _ => PlotEnd::Square,
            },
            join: match join {
                1 => PlotJoin::Bevel,
                2 => PlotJoin::Round,
                3 => PlotJoin::Diamond,
                _ => PlotJoin::Miter,
            },
        }
    }

    /// Whether it draws lines as the objects say.
    pub fn is_the_objects(&self) -> bool {
        self.linetype.is_none() && self.end == PlotEnd::Square && self.join == PlotJoin::Miter
    }

    /// The dashes, gaps and dots its lines are drawn in, in millimetres on
    /// paper: none, whole; `None`, the object's linetype.
    pub fn dashes(&self) -> Option<Vec<f64>> {
        let dashes = LINETYPES[usize::from(self.linetype?)];
        Some(dashes.iter().map(|dash| dash * self.factor).collect())
    }
}

/// Something a table says of a color with a number, or yes or no.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum PlotStyleValue {
    /// Whether it is turned to gray.
    Grayscale,
    /// Whether the plotter may mix inks for it.
    Dithering,
    /// Whether a linetype is adjusted to end in a dash.
    Adaptive,
    /// How much ink is used, in percent.
    Screening,
    /// Its linetype: 0 to 30, or 31, the object's.
    Linetype,
    /// How its lines end: butt, square, round, diamond, or 4, the object's.
    End,
    /// How they meet: miter, bevel, round, diamond, or 5, the object's.
    Join,
    /// What areas are filled with: 64 to 72, or 73, the object's.
    Fill,
    /// The pen of a pen plotter: 0, whichever.
    Pen,
    /// The pen of one that pretends to have them: 0, by its color.
    VirtualPen,
}

impl PlotStyleValue {
    /// What the file calls it; the bit of `color_policy` for those that are
    /// one.
    pub(crate) fn key(self) -> &'static str {
        match self {
            Self::Grayscale | Self::Dithering => "color_policy",
            Self::Adaptive => "adaptive_linetype",
            Self::Screening => "screen",
            Self::Linetype => "linetype",
            Self::End => "end_style",
            Self::Join => "join_style",
            Self::Fill => "fill_style",
            Self::Pen => "physical_pen_number",
            Self::VirtualPen => "virtual_pen_number",
        }
    }

    /// Whether it may be `number`.
    pub fn holds(self, number: i32) -> bool {
        match self {
            Self::Grayscale | Self::Dithering | Self::Adaptive => (0..=1).contains(&number),
            Self::Screening => (0..=100).contains(&number),
            Self::Linetype => (0..=31).contains(&number),
            Self::End => (0..=4).contains(&number),
            Self::Join => matches!(number, 0..=3 | 5),
            Self::Fill => (64..=73).contains(&number),
            Self::Pen => (0..=32).contains(&number),
            Self::VirtualPen => (0..=255).contains(&number),
        }
    }
}
