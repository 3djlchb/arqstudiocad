//! Hatches made of the areas found (ADR 0070 D4): HATCH's solid fills,
//! patterns and gradients, kept as AutoCAD keeps them, so that any other
//! program draws them without having the pattern.

use acadrust::EntityType;
use acadrust::entities::{
    BoundaryEdge, BoundaryPath, BoundaryPathFlags, EllipticArcEdge, Hatch, HatchPattern,
    HatchPatternLine, HatchPatternType, HatchStyleType, PolylineEdge,
};
use acadrust::types::{Transparency as CodecTransparency, Vector2};
use acadrust::xdata::{ExtendedDataRecord, XDataValue};
use arq_geometry::{GeometryError, GradientFigure, Islands, PatternLine, Point2, Vector2 as Way};

use crate::document::Document;
use crate::drawing::DrawItem;
use crate::drawing_patterns::definition_of;
use crate::entity::{Color, EntityId};
use crate::error::{DocumentError, DocumentResult};
use crate::hatch_areas::{AreaLoop, FoundArea, LoopKind, distinct_areas};
use crate::hatch_follow::{follow_if_all_named, unfollow};
use crate::hatch_shapes::{BACKGROUND, background_of, colors_of, figure_of, islands_of, name_of};
use crate::pattern_file::PatternDefinition;
use crate::translate::{color_from_codec, color_to_codec, handle};
use crate::transparency::{MAX_TRANSPARENCY_PERCENT, Transparency, TransparencySetting};

/// The application the transparency of a background of its own is kept
/// under: a DWG has one for the whole hatch only.
pub(crate) const OWN_DATA: &str = "ARQSTUDIOCAD_HATCH";
/// The application the origin of a pattern is kept under.
pub(crate) const HATCH_ORIGIN: &str = "ACAD";
const BACKGROUND_TRANSPARENCY: &str = "background transparency";

/// What a hatch fills its area with.
#[derive(Clone, Debug, PartialEq)]
pub enum HatchFill {
    /// One color.
    Solid,
    /// A pattern, `scale` times as large and turned by `angle` (radians).
    Pattern {
        /// Its name and its lines, in drawing units.
        definition: PatternDefinition,
        /// Radians.
        angle: f64,
        /// How many times as large.
        scale: f64,
    },
    /// Parallel lines typed for this hatch, AutoCAD's User defined.
    Lines {
        /// Their angle, in radians.
        angle: f64,
        /// From one to the next, in drawing units.
        spacing: f64,
        /// Whether others cross them at a right angle.
        double: bool,
    },
    /// From one color to another.
    Gradient {
        /// How it goes.
        figure: GradientFigure,
        /// Whether the colors change places.
        inverted: bool,
        /// The first color and the second.
        colors: [Color; 2],
        /// Radians.
        angle: f64,
        /// Whether it is in the middle of the area.
        centered: bool,
    },
}

impl HatchFill {
    /// What a file calls a gradient: [`Self::gradient`] reads it.
    pub fn gradient_name(figure: GradientFigure, inverted: bool) -> String {
        name_of(figure, inverted)
    }

    /// The gradient a file calls `name` (LINEAR, INVCURVED…); `None` when
    /// there is none called so.
    pub fn gradient(name: &str, colors: [Color; 2], angle: f64, centered: bool) -> Option<Self> {
        let (figure, inverted) = figure_of(name);
        let known = name_of(figure, inverted).eq_ignore_ascii_case(name);
        known.then_some(Self::Gradient {
            figure,
            inverted,
            colors,
            angle,
            centered,
        })
    }
}

/// How a hatch is made.
#[derive(Clone, Debug, PartialEq)]
pub struct HatchLook {
    /// What it fills its area with.
    pub fill: HatchFill,
    /// Which of the areas inside one another it fills.
    pub islands: Islands,
    /// Where its pattern starts.
    pub origin: Point2,
    /// The color behind its pattern, and its own transparency from 0 to
    /// 90 %; the hatch's without it.
    pub background: Option<(Color, Option<u8>)>,
    /// Its color; the current one without it.
    pub color: Option<Color>,
    /// Its layer; the current one without it.
    pub layer: Option<String>,
    /// Its transparency, from 0 to 90 %; its layer's without it.
    pub transparency: Option<u8>,
    /// Whether it follows the objects of its boundary (HPASSOC).
    pub associative: bool,
}

impl HatchLook {
    /// The fill given, with everything else as a new hatch has it.
    pub fn new(fill: HatchFill) -> Self {
        Self {
            fill,
            islands: Islands::Normal,
            origin: Point2::ORIGIN,
            background: None,
            color: None,
            layer: None,
            transparency: None,
            associative: true,
        }
    }

    /// Whether its pattern starts somewhere else than the drawing's origin.
    fn has_origin(&self) -> bool {
        let lined = matches!(
            self.fill,
            HatchFill::Pattern { .. } | HatchFill::Lines { .. }
        );
        lined && self.origin != Point2::ORIGIN
    }
}

impl Document {
    /// HATCH: `areas` filled as `look` says, all of them one hatch or, when
    /// `separate`, a hatch each. Those at different heights are always
    /// apart, and what is filled twice counts once. All or none are made.
    pub fn add_hatches(
        &mut self,
        areas: &[FoundArea],
        look: &HatchLook,
        separate: bool,
    ) -> DocumentResult<Vec<EntityId>> {
        let hatches = self.hatches_of(areas, look, separate)?;
        for app in [
            look.has_origin().then_some(HATCH_ORIGIN),
            look.background.map(|_| BACKGROUND),
            look.background.and_then(|(_, own)| own).map(|_| OWN_DATA),
        ]
        .into_iter()
        .flatten()
        {
            self.register_application(app)?;
        }
        let mut made = Vec::with_capacity(hatches.len());
        for hatch in hatches {
            let id = self.cad_mut().add_entity(hatch)?.value();
            self.sync_entity(id);
            made.push(id);
        }
        Ok(made)
    }

    /// What [`Self::add_hatches`] would draw, without making anything: the
    /// preview of the hatch being made. Each item says how transparent it is.
    pub fn hatches_preview(
        &self,
        areas: &[FoundArea],
        look: &HatchLook,
    ) -> DocumentResult<Vec<DrawItem>> {
        let hatches = self.hatches_of(areas, look, false)?;
        Ok(hatches
            .iter()
            .flat_map(|hatch| self.styled_drawing(hatch))
            .collect())
    }

    /// The hatches `areas` make as `look` says, not in the drawing yet.
    fn hatches_of(
        &self,
        areas: &[FoundArea],
        look: &HatchLook,
        separate: bool,
    ) -> DocumentResult<Vec<EntityType>> {
        let model = self.new_hatch(look)?;
        let areas = distinct_areas(areas.to_vec());
        let mut groups: Vec<Vec<&FoundArea>> = Vec::new();
        for area in &areas {
            let place = groups
                .iter()
                .position(|group| !separate && group[0].height == area.height);
            match place {
                Some(n) => groups[n].push(area),
                None => groups.push(vec![area]),
            }
        }
        let mut made = Vec::with_capacity(groups.len());
        for group in groups {
            let mut hatch = model.clone();
            hatch.elevation = group[0].height;
            // One filled inside an island of another: the outermost only
            // would leave it empty.
            let nested = |a: &&FoundArea| {
                group
                    .iter()
                    .any(|b| !std::ptr::eq(*a, *b) && a.is_within(b))
            };
            if hatch.style == HatchStyleType::Outer && group.iter().any(nested) {
                hatch.style = HatchStyleType::Normal;
            }
            hatch.seed_points = group.iter().map(|a| vector(a.seed)).collect();
            hatch.paths = joined(&group).into_iter().map(path_of).collect();
            if look.associative {
                follow_if_all_named(&mut hatch);
            } else {
                unfollow(&mut hatch);
            }
            hatch.pixel_size = pixel_of(&group);
            let mut drawn = self.drawn(EntityType::Hatch(Box::new(hatch)));
            let common = drawn.common_mut();
            // A hatch has no linetype to draw with.
            common.linetype = "ByLayer".to_owned();
            common.linetype_handle = None;
            if let Some(color) = look.color {
                common.color = color_to_codec(color);
            }
            made.push(drawn);
        }
        Ok(made)
    }

    /// How hatch `id` is made, to make others like it; `None` when it is no
    /// hatch, or one whose pattern says nothing that can be drawn.
    pub fn hatch_look(&self, id: EntityId) -> Option<HatchLook> {
        let EntityType::Hatch(hatch) = self.cad().get_entity(handle(id))? else {
            return None;
        };
        let origin = hatch.pattern_origin();
        let definition = definition_of(hatch).ok()?;
        let fill = if hatch.gradient_color.enabled {
            let own = &hatch.gradient_color;
            let (figure, inverted) = figure_of(&own.name);
            HatchFill::Gradient {
                figure,
                inverted,
                colors: colors_of(hatch)?,
                angle: own.angle,
                centered: own.shift == 0.0,
            }
        } else if hatch.is_solid {
            HatchFill::Solid
        } else if definition.lines.is_empty() {
            return None;
        } else if hatch.pattern_type == HatchPatternType::UserDefined {
            HatchFill::Lines {
                angle: hatch.pattern_angle,
                spacing: hatch.pattern_scale,
                double: hatch.is_double,
            }
        } else {
            HatchFill::Pattern {
                definition,
                angle: hatch.pattern_angle,
                scale: hatch.pattern_scale,
            }
        };
        let common = &hatch.common;
        Some(HatchLook {
            fill,
            islands: islands_of(hatch),
            origin: Point2::new(origin.x, origin.y).ok()?,
            background: background_of(hatch).map(|color| {
                (
                    color,
                    background_transparency_of(hatch).map(|t| t.percent()),
                )
            }),
            color: Some(color_from_codec(common.color)),
            layer: Some(common.layer.clone()),
            transparency: match TransparencySetting::from_codec(common.transparency) {
                TransparencySetting::Own(own) => Some(own.percent()),
                _ => None,
            },
            associative: self.is_hatch_associative(id),
        })
    }

    /// The hatch `look` says, still without its area.
    pub(crate) fn new_hatch(&self, look: &HatchLook) -> DocumentResult<Hatch> {
        let mut hatch = Hatch::new();
        hatch.style = style_of(look.islands);
        match &look.fill {
            HatchFill::Solid => {}
            HatchFill::Pattern {
                definition,
                angle,
                scale,
            } => {
                if definition.lines.is_empty() || definition.name.trim().is_empty() {
                    return Err(out_of_range("pattern"));
                }
                hatch.is_solid = false;
                hatch.pattern_angle = finite(*angle, "angle")?;
                hatch.pattern_scale = *scale;
                hatch.pattern = HatchPattern::new(definition.name.clone());
                hatch
                    .pattern
                    .description
                    .clone_from(&definition.description);
                for line in &definition.lines {
                    let placed = line.placed(*scale, *angle, look.origin)?;
                    hatch.pattern.add_line(line_of(&placed)?);
                }
            }
            HatchFill::Lines {
                angle,
                spacing,
                double,
            } => {
                hatch.is_solid = false;
                hatch.pattern_type = HatchPatternType::UserDefined;
                hatch.pattern_angle = finite(*angle, "angle")?;
                hatch.pattern_scale = *spacing;
                hatch.is_double = *double;
                hatch.pattern = HatchPattern::new("_USER");
                let turns = if *double { 2 } else { 1 };
                for turn in 0..turns {
                    let own = f64::from(turn) * std::f64::consts::FRAC_PI_2;
                    let line = PatternLine::new(own, Point2::ORIGIN, 0.0, 1.0, Vec::new())?;
                    let placed = line.placed(*spacing, *angle, look.origin)?;
                    hatch.pattern.add_line(line_of(&placed)?);
                }
            }
            HatchFill::Gradient {
                figure,
                inverted,
                colors,
                angle,
                centered,
            } => {
                let own = &mut hatch.gradient_color;
                own.enabled = true;
                own.angle = finite(*angle, "angle")?;
                own.shift = if *centered { 0.0 } else { 1.0 };
                own.name = name_of(*figure, *inverted);
                for (value, color) in [0.0, 1.0].into_iter().zip(colors) {
                    own.add_color(value, color_to_codec(usable(*color)?));
                }
            }
        }
        if look.has_origin() {
            // Its lines start there already; said too, as AutoCAD does, for
            // who changes the hatch.
            hatch.record_pattern_origin(vector(look.origin));
        }
        if let Some(color) = look.color {
            usable(color)?;
        }
        let layer = match &look.layer {
            Some(name) => self
                .layer_by_name_uncounted(name)
                .ok_or_else(|| DocumentError::LayerNotFound(name.clone()))?,
            None => self.current_layer_uncounted(),
        };
        hatch.common.layer = layer.name().to_owned();
        if let Some(percent) = look.transparency {
            hatch.common.transparency = codec_transparency(percent)?;
        }
        if let Some((color, own)) = look.background {
            let mut record = ExtendedDataRecord::new(BACKGROUND);
            record.add_value(XDataValue::Integer32(background_code(usable(color)?)));
            hatch.common.extended_data.upsert_record(record);
            if let Some(percent) = own {
                codec_transparency(percent)?;
                let mut record = ExtendedDataRecord::new(OWN_DATA);
                record.add_value(XDataValue::String(BACKGROUND_TRANSPARENCY.to_owned()));
                record.add_value(XDataValue::Integer16(i16::from(percent)));
                hatch.common.extended_data.upsert_record(record);
            }
        }
        Ok(hatch)
    }

    /// Registers `app`, whose data an object is about to have.
    pub(crate) fn register_application(&mut self, app: &str) -> DocumentResult<()> {
        if self.cad().app_ids.contains(app) {
            return Ok(());
        }
        let id = self.cad_mut().allocate_handle();
        let mut entry = acadrust::tables::AppId::new(app);
        entry.handle = id;
        self.cad_mut()
            .app_ids
            .add(entry)
            .map_err(|e| DocumentError::Codec(e.to_string()))
    }
}

/// How a file says which areas inside one another are filled.
pub(crate) fn style_of(islands: Islands) -> HatchStyleType {
    match islands {
        Islands::Normal => HatchStyleType::Normal,
        Islands::Outer => HatchStyleType::Outer,
        Islands::Ignore => HatchStyleType::Ignore,
    }
}

/// The transparency `hatch` keeps for its background, apart from its own.
pub(crate) fn background_transparency_of(hatch: &Hatch) -> Option<Transparency> {
    let values = &hatch.common.extended_data.get_record(OWN_DATA)?.values;
    let at = values
        .iter()
        .position(|v| matches!(v, XDataValue::String(s) if s == BACKGROUND_TRANSPARENCY))?;
    match values.get(at + 1)? {
        XDataValue::Integer16(percent) => {
            Some(Transparency::from_percent(u8::try_from(*percent).ok()?))
        }
        _ => None,
    }
}

/// The loops of `areas` as one hatch has them. A loop two of them share,
/// the island of one that is the outline of the other, is in neither: the
/// two are one area without it.
pub(crate) fn joined<'a>(areas: &[&'a FoundArea]) -> Vec<&'a AreaLoop> {
    let mut loops: Vec<&AreaLoop> = Vec::new();
    for one in areas.iter().flat_map(|area| &area.loops) {
        match loops.iter().position(|other| other.is_same(one)) {
            Some(shared) => drop(loops.remove(shared)),
            None => loops.push(one),
        }
    }
    loops
}

/// A loop as a hatch has it, with its objects, marked as AutoCAD marks
/// those it finds. The box of a text is not marked as found (derived):
/// ProgeCAD never does, and one so marked no longer follows its text there.
pub(crate) fn path_of(one: &AreaLoop) -> BoundaryPath {
    let mark = match one.kind {
        LoopKind::Outer => BoundaryPathFlags::EXTERNAL,
        LoopKind::Island => BoundaryPathFlags::OUTERMOST,
        LoopKind::Deeper => BoundaryPathFlags::DEFAULT,
        LoopKind::Text => BoundaryPathFlags::TEXTBOX,
    };
    let objects = one.objects.iter().map(|&id| handle(id)).collect();
    let Some(ellipse) = one.ellipse else {
        let found = match one.kind {
            LoopKind::Text => BoundaryPathFlags::DEFAULT,
            _ => BoundaryPathFlags::DERIVED,
        };
        let bits = mark.bits() | found.bits();
        let mut path = BoundaryPath::with_flags(BoundaryPathFlags::from_bits(bits));
        let mut outline = PolylineEdge::new(Vec::new(), true);
        for &(p, bulge) in &one.vertices {
            outline.add_vertex(vector(p), bulge);
        }
        path.add_edge(BoundaryEdge::Polyline(outline));
        path.boundary_handles = objects;
        return path;
    };
    let mut path = BoundaryPath::with_flags(mark);
    path.boundary_handles = objects;
    let major = ellipse.major_axis();
    path.add_edge(BoundaryEdge::EllipticArc(EllipticArcEdge {
        center: vector(ellipse.center()),
        major_axis_endpoint: way(major),
        minor_axis_ratio: ellipse.minor_axis().length() / major.length(),
        start_angle: 0.0,
        end_angle: std::f64::consts::TAU,
        counter_clockwise: true,
    }));
    path
}

/// The size AutoCAD keeps of a pixel of the view its loops were found in:
/// a small part of them, which nothing here uses.
pub(crate) fn pixel_of(areas: &[&FoundArea]) -> f64 {
    let sides = areas.iter().map(|area| area.bounds());
    let size = sides.map(|b| b.width().max(b.height()));
    size.fold(0.0, f64::max) / 5000.0
}

fn line_of(line: &PatternLine) -> DocumentResult<HatchPatternLine> {
    Ok(HatchPatternLine {
        angle: line.angle(),
        base_point: vector(line.base()),
        offset: way(line.offset()?),
        dash_lengths: line.dashes().to_vec(),
    })
}

/// A background's color as its extended data has it: how it is given in
/// the first byte, and it in the others.
fn background_code(color: Color) -> i32 {
    i32::from_be_bytes(match color {
        Color::ByLayer | Color::None => [0xC0, 0, 0, 0],
        Color::ByBlock => [0xC1, 0, 0, 0],
        Color::Rgb { r, g, b } => [0xC2, r, g, b],
        Color::Index(index) => [0xC3, 0, 0, index],
    })
}

/// `color`, if something can be painted with it.
pub(crate) fn usable(color: Color) -> DocumentResult<Color> {
    match color {
        Color::None => Err(DocumentError::InvalidCurrentColor),
        Color::Index(0) => Err(DocumentError::InvalidColorIndex(0)),
        _ => Ok(color),
    }
}

pub(crate) fn codec_transparency(percent: u8) -> DocumentResult<CodecTransparency> {
    if percent > MAX_TRANSPARENCY_PERCENT {
        return Err(out_of_range("transparency"));
    }
    Ok(CodecTransparency::from_percent(f64::from(percent) / 100.0))
}

fn finite(value: f64, what: &'static str) -> DocumentResult<f64> {
    if value.is_finite() {
        return Ok(value);
    }
    Err(DocumentError::Geometry(GeometryError::NonFinite { what }))
}

fn out_of_range(what: &'static str) -> DocumentError {
    DocumentError::Geometry(GeometryError::OutOfRange { what })
}

pub(crate) fn vector(p: Point2) -> Vector2 {
    Vector2::new(p.x(), p.y())
}

fn way(v: Way) -> Vector2 {
    Vector2::new(v.x(), v.y())
}

#[cfg(test)]
#[path = "hatch_made_tests.rs"]
mod tests;
