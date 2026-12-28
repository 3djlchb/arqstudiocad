//! A PDF (ISO 32000): its pages, the layers they share and what each needs.

use std::collections::{BTreeMap, BTreeSet};
use std::io::Write as _;

use arq_core::{PlotEnd, PlotJoin};
use arq_render::{
    POINTS_PER_MM, PlotInk, PlotInside, PlotSink, PlotStep, PlotStroke, PlotTriangle,
};
use flate2::Compression;
use flate2::write::ZlibEncoder;
use pdf_writer::types::Predictor;
use pdf_writer::{Filter, Finish, Name, Pdf, Rect, Ref, TextStr};

use crate::content::Content;

/// How far the corner of two lines may stand out, in halves of their width;
/// a sharper one is cut, as on screen.
pub(crate) const MITER: u8 = 2;

/// A PDF being made, page after page.
pub struct PdfFile {
    pdf: Pdf,
    next: Ref,
    catalog: Ref,
    tree: Ref,
    pages: Vec<Ref>,
    /// The layers used, by name.
    layers: BTreeMap<String, Ref>,
    /// The graphics states that set an opacity.
    opacities: BTreeMap<u8, Ref>,
}

impl PdfFile {
    /// One without pages, titled `title`, made by `creator`.
    pub fn new(title: &str, creator: &str) -> Self {
        let mut next = Ref::new(1);
        let (catalog, tree, info) = (next.bump(), next.bump(), next.bump());
        let mut pdf = Pdf::new();
        pdf.set_version(1, 7);
        let mut about = pdf.document_info(info);
        if !title.is_empty() {
            about.title(TextStr(title));
        }
        if !creator.is_empty() {
            about.creator(TextStr(creator));
            about.producer(TextStr(creator));
        }
        about.finish();
        Self {
            pdf,
            next,
            catalog,
            tree,
            pages: Vec::new(),
            layers: BTreeMap::new(),
            opacities: BTreeMap::new(),
        }
    }

    /// Begins a page of `paper`, its width and height in millimetres, turned
    /// half around when `upside_down`; `layers` says whether it has the
    /// drawing's. It is added when it is finished.
    pub fn page(&mut self, paper: (f64, f64), upside_down: bool, layers: bool) -> PdfPage<'_> {
        let size = (paper.0 * POINTS_PER_MM, paper.1 * POINTS_PER_MM);
        let mut content = Content::new();
        if upside_down {
            for number in [-1.0, 0.0, 0.0, -1.0, size.0, size.1] {
                content.number(number);
            }
            content.op("cm");
        }
        // Square ends, corners as they are.
        content.op("2 J 0 j");
        content.op(&format!("{MITER} M"));
        PdfPage {
            file: self,
            size,
            content,
            state: State::default(),
            kept: Vec::new(),
            with_layers: layers,
            open: false,
            wanted: None,
            layers: BTreeSet::new(),
            opacities: BTreeSet::new(),
            pictures: Vec::new(),
            shadings: Vec::new(),
            picture: None,
        }
    }

    /// The PDF, and the names of its layers.
    pub fn finish(mut self) -> (Vec<u8>, Vec<String>) {
        for (&opacity, &id) in &self.opacities {
            let part = f32::from(opacity) / 255.0;
            self.pdf
                .ext_graphics(id)
                .stroking_alpha(part)
                .non_stroking_alpha(part);
        }
        for (name, &id) in &self.layers {
            let mut group = self.pdf.indirect(id).dict();
            group.pair(Name(b"Type"), Name(b"OCG"));
            group.pair(Name(b"Name"), TextStr(name));
        }
        self.pdf
            .pages(self.tree)
            .kids(self.pages.iter().copied())
            .count(self.pages.len() as i32);
        let mut catalog = self.pdf.catalog(self.catalog);
        catalog.pages(self.tree);
        if !self.layers.is_empty() {
            let ids = || self.layers.values().copied();
            let mut all = catalog.insert(Name(b"OCProperties")).dict();
            all.insert(Name(b"OCGs")).array().items(ids());
            let mut shown = all.insert(Name(b"D")).dict();
            shown.pair(Name(b"BaseState"), Name(b"ON"));
            shown.insert(Name(b"Order")).array().items(ids());
        }
        catalog.finish();
        (self.pdf.finish(), self.layers.into_keys().collect())
    }
}

/// What is set for the marks that follow; what is not known is `None`.
#[derive(Clone, Copy, Debug, Default, PartialEq)]
struct State {
    line: Option<[u8; 3]>,
    area: Option<[u8; 3]>,
    width: Option<f64>,
    /// How lines end and meet.
    ends: Option<(PlotEnd, PlotJoin)>,
    opacity: Option<u8>,
}

/// A picture whose rows are coming.
struct Picture {
    id: Ref,
    columns: u32,
    rows: u32,
    bare: bool,
    packed: ZlibEncoder<Vec<u8>>,
    /// The row above the next one.
    above: Vec<u8>,
}

/// A page being drawn.
pub struct PdfPage<'a> {
    file: &'a mut PdfFile,
    size: (f64, f64),
    content: Content,
    state: State,
    /// What was set where each clip that is on began.
    kept: Vec<State>,
    with_layers: bool,
    /// Whether what is written is in a layer; `wanted` is the one to begin at
    /// the next mark.
    open: bool,
    wanted: Option<String>,
    layers: BTreeSet<Ref>,
    opacities: BTreeSet<u8>,
    pictures: Vec<Ref>,
    shadings: Vec<Ref>,
    picture: Option<Picture>,
}

impl PdfPage<'_> {
    /// Adds it to its file.
    pub fn finish(mut self) {
        self.close();
        while !self.kept.is_empty() {
            self.leave();
        }
        self.end_picture();
        let file = self.file;
        let (page, content) = (file.next.bump(), file.next.bump());
        file.pages.push(page);
        let packed = self.content.finish();
        file.pdf
            .stream(content, &packed)
            .filter(Filter::FlateDecode);
        let mut written = file.pdf.page(page);
        written.parent(file.tree);
        let (wide, high) = (self.size.0 as f32, self.size.1 as f32);
        written.media_box(Rect::new(0.0, 0.0, wide, high));
        written.contents(content);
        if !self.opacities.is_empty() {
            // Translucent things are mixed in the colors they are given in.
            let mut group = written.group();
            group.transparency();
            group.color_space().device_rgb();
        }
        let mut needs = written.resources();
        if !self.opacities.is_empty() {
            let mut states = needs.ext_g_states();
            for opacity in &self.opacities {
                let name = format!("G{opacity}");
                states.pair(Name(name.as_bytes()), file.opacities[opacity]);
            }
        }
        if !self.pictures.is_empty() {
            let mut pictures = needs.x_objects();
            for id in &self.pictures {
                pictures.pair(Name(format!("P{}", id.get()).as_bytes()), id);
            }
        }
        if !self.shadings.is_empty() {
            let mut shadings = needs.shadings();
            for id in &self.shadings {
                shadings.pair(Name(format!("S{}", id.get()).as_bytes()), id);
            }
        }
        if !self.layers.is_empty() {
            let mut layers = needs.insert(Name(b"Properties")).dict();
            for id in &self.layers {
                layers.pair(Name(format!("L{}", id.get()).as_bytes()), id);
            }
        }
    }

    /// Ends the layer that is on.
    fn close(&mut self) {
        if std::mem::take(&mut self.open) {
            self.content.op("EMC");
        }
        self.wanted = None;
    }

    /// Goes to the layer of the next mark, when there is one.
    fn begin(&mut self) {
        // Only now is it one of the file's: a layer with nothing on it is not.
        let Some(name) = self.wanted.take() else {
            return;
        };
        let file = &mut *self.file;
        let id = *file.layers.entry(name).or_insert_with(|| file.next.bump());
        self.layers.insert(id);
        self.content.op(&format!("/OC /L{} BDC", id.get()));
        self.open = true;
    }

    fn opacity(&mut self, opacity: u8) {
        if self.state.opacity.unwrap_or(255) == opacity {
            return;
        }
        let file = &mut *self.file;
        file.opacities
            .entry(opacity)
            .or_insert_with(|| file.next.bump());
        self.opacities.insert(opacity);
        self.content.op(&format!("/G{opacity} gs"));
        self.state.opacity = Some(opacity);
    }

    /// How lines end and meet; PDF has no diamonds: the nearest it has.
    fn ends(&mut self, end: PlotEnd, join: PlotJoin) {
        let before = self.state.ends.replace((end, join));
        let before = before.unwrap_or_default();
        if before.0 != end {
            self.content.op(match end {
                PlotEnd::Butt => "0 J",
                PlotEnd::Round => "1 J",
                PlotEnd::Square | PlotEnd::Diamond => "2 J",
            });
        }
        if before.1 != join {
            self.content.op(match join {
                PlotJoin::Miter => "0 j",
                PlotJoin::Round => "1 j",
                PlotJoin::Bevel | PlotJoin::Diamond => "2 j",
            });
        }
    }

    fn color(&mut self, rgb: [u8; 3], gray: &str, color: &str) {
        let part = |c: u8| f64::from(c) / 255.0;
        if rgb[0] == rgb[1] && rgb[1] == rgb[2] {
            self.content.part(part(rgb[0]));
            self.content.op(gray);
        } else {
            rgb.iter().for_each(|&c| self.content.part(part(c)));
            self.content.op(color);
        }
    }

    fn path(&mut self, path: &[PlotStep]) {
        for step in path {
            match *step {
                PlotStep::Move(p) => {
                    self.content.point(p);
                    self.content.op("m");
                }
                PlotStep::Line(p) => {
                    self.content.point(p);
                    self.content.op("l");
                }
                PlotStep::Curve(p, q, to) => {
                    [p, q, to].iter().for_each(|&p| self.content.point(p));
                    self.content.op("c");
                }
                PlotStep::Close => self.content.op("h"),
            }
        }
    }

    /// Adds the picture whose rows came to the file.
    fn end_picture(&mut self) {
        let Some(picture) = self.picture.take() else {
            return;
        };
        let packed = picture.packed.finish().unwrap_or_default();
        let mut image = self.file.pdf.image_xobject(picture.id, &packed);
        image.filter(Filter::FlateDecode);
        image
            .decode_parms()
            .predictor(Predictor::PngUp)
            .colors(3)
            .bits_per_component(8)
            .columns(picture.columns as i32);
        image.width(picture.columns as i32);
        image.height(picture.rows as i32);
        image.color_space().device_rgb();
        image.bits_per_component(8);
        if picture.bare {
            image.color_mask([255; 6]);
        }
    }
}

impl PlotSink for PdfPage<'_> {
    fn enter(&mut self, outlines: &[Vec<[f64; 2]>]) {
        self.close();
        self.content.op("q");
        for outline in outlines {
            for (i, &p) in outline.iter().enumerate() {
                self.content.point(p);
                self.content.op(if i == 0 { "m" } else { "l" });
            }
            if !outline.is_empty() {
                self.content.op("h");
            }
        }
        if outlines.iter().all(Vec::is_empty) {
            // Nothing is inside no outline.
            self.content.op("0 0 0 0 re");
        }
        self.content.op("W* n");
        self.kept.push(self.state);
    }

    fn leave(&mut self) {
        self.close();
        self.end_picture();
        if let Some(state) = self.kept.pop() {
            self.content.op("Q");
            self.state = state;
        }
    }

    fn layer(&mut self, name: Option<&str>) {
        self.close();
        self.wanted = name.filter(|_| self.with_layers).map(str::to_owned);
    }

    fn fill(&mut self, ink: PlotInk, path: &[PlotStep], inside: PlotInside) {
        self.begin();
        self.opacity(ink.opacity);
        if self.state.area != Some(ink.rgb) {
            self.color(ink.rgb, "g", "rg");
            self.state.area = Some(ink.rgb);
        }
        self.path(path);
        self.content.op(match inside {
            PlotInside::Odd => "f*",
            PlotInside::Any => "f",
        });
    }

    fn stroke(&mut self, ink: PlotInk, stroke: PlotStroke, path: &[PlotStep]) {
        self.begin();
        self.opacity(ink.opacity);
        if self.state.line != Some(ink.rgb) {
            self.color(ink.rgb, "G", "RG");
            self.state.line = Some(ink.rgb);
        }
        if self.state.width != Some(stroke.width) {
            self.content.number(stroke.width);
            self.content.op("w");
            self.state.width = Some(stroke.width);
        }
        self.ends(stroke.end, stroke.join);
        self.path(path);
        self.content.op("S");
    }

    fn shade(&mut self, opacity: u8, triangles: &[PlotTriangle]) {
        let corners = || triangles.iter().flat_map(|t| t.corners);
        let range = |axis: usize| {
            let along = corners().map(|p| p[axis]);
            let (low, high) = along.fold((f64::INFINITY, f64::NEG_INFINITY), |(low, high), v| {
                (low.min(v), high.max(v))
            });
            // As the file says them, so that none is out of them.
            (low.floor() as f32, high.ceil() as f32)
        };
        if triangles.is_empty() {
            return;
        }
        let (x, y) = (range(0), range(1));
        let place = |v: f64, (low, high): (f32, f32)| {
            let (low, high) = (f64::from(low), f64::from(high));
            let part = ((v - low) / (high - low).max(1e-9)).clamp(0.0, 1.0);
            (part * f64::from(u32::MAX)).round() as u32
        };
        let mut mesh = Vec::with_capacity(triangles.len() * 36);
        for t in triangles {
            for (corner, color) in t.corners.iter().zip(t.colors) {
                // Each triangle by itself.
                mesh.push(0);
                mesh.extend_from_slice(&place(corner[0], x).to_be_bytes());
                mesh.extend_from_slice(&place(corner[1], y).to_be_bytes());
                mesh.extend_from_slice(&color);
            }
        }
        let id = self.file.next.bump();
        let packed = pack(&mesh);
        let mut shading = self.file.pdf.stream(id, &packed);
        shading.filter(Filter::FlateDecode);
        // A mesh of free triangles.
        shading.pair(Name(b"ShadingType"), 4);
        shading.pair(Name(b"ColorSpace"), Name(b"DeviceRGB"));
        shading.pair(Name(b"BitsPerCoordinate"), 32);
        shading.pair(Name(b"BitsPerComponent"), 8);
        shading.pair(Name(b"BitsPerFlag"), 8);
        let decode = [x.0, x.1, y.0, y.1, 0.0, 1.0, 0.0, 1.0, 0.0, 1.0];
        shading.insert(Name(b"Decode")).array().items(decode);
        shading.finish();
        self.shadings.push(id);
        self.begin();
        self.opacity(opacity);
        self.content.op(&format!("/S{} sh", id.get()));
    }

    fn picture(&mut self, from: [f64; 2], to: [f64; 2], columns: u32, rows: u32, bare: bool) {
        self.end_picture();
        self.begin();
        let id = self.file.next.bump();
        self.opacity(255);
        self.content.op("q");
        for number in [to[0] - from[0], 0.0, 0.0, to[1] - from[1], from[0], from[1]] {
            self.content.number(number);
        }
        self.content.op("cm");
        self.content.op(&format!("/P{} Do", id.get()));
        self.content.op("Q");
        self.pictures.push(id);
        self.picture = Some(Picture {
            id,
            columns,
            rows,
            bare,
            packed: ZlibEncoder::new(Vec::new(), Compression::default()),
            above: vec![0; columns as usize * 3],
        });
    }

    fn picture_rows(&mut self, rgb: &[u8]) {
        let Some(picture) = &mut self.picture else {
            return;
        };
        let wide = picture.above.len();
        let mut row = vec![0; wide + 1];
        for new in rgb.chunks_exact(wide) {
            // Each as what it differs from the one above: a plain face comes
            // down to nothing.
            row[0] = 2;
            for ((out, new), above) in row[1..].iter_mut().zip(new).zip(&picture.above) {
                *out = new.wrapping_sub(*above);
            }
            picture.above.copy_from_slice(new);
            // Into memory: it cannot fail.
            let _ = picture.packed.write_all(&row);
        }
    }
}

fn pack(bytes: &[u8]) -> Vec<u8> {
    let mut packed = ZlibEncoder::new(Vec::new(), Compression::default());
    // Into memory: it cannot fail.
    let _ = packed.write_all(bytes);
    packed.finish().unwrap_or_default()
}

#[cfg(test)]
#[path = "pdf_tests.rs"]
pub(crate) mod tests;
