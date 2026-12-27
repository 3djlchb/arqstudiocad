//! Tables made here (ADR 0069 D2, D3; delivery 3a): TABLE's table, empty or
//! with its texts, in one of the drawing's table styles, its block made by
//! `table_block`; the cell style of its first rows and of the rest, and what
//! the Insert Table dialog shows of it (delivery 3b); the table styles' names
//! and the current one (CTABLESTYLE); and AutoCAD's metric Standard style in
//! new drawings.

use std::borrow::Cow;
use std::sync::Arc;

use acadrust::entities::table::{
    CellRange, CellStyleType, LegacyTableStyleOverride, TableBreakRange,
};
use acadrust::entities::{CellStyle, Table};
use acadrust::objects::{CellAlignment, Dictionary, ObjectType, TableStyle};
use acadrust::types::Vector3;
use acadrust::{CadDocument, EntityType, Handle};
use arq_geometry::{PatternStroke, Point2};

use crate::block_table::SampleRowKind;
use crate::cell_text::spoken;
use crate::document::Document;
use crate::drawing::{DrawItem, Shape};
use crate::entity::{Color, EntityId};
use crate::error::{DocumentError, DocumentResult};
use crate::table_block::{
    BlockBox, TableHold, fit_rows, flows_up, generate, look, text_rise, undrawable,
};
use crate::table_cells::write_cell;
use crate::table_designs::{DesignOptions, Roles};
use crate::table_dress::{Formats, dress_cell};
use crate::table_formulas::calculate;
use crate::table_scale::merges;
use crate::table_serials::number;
use crate::table_sheet::TableSheet;
use crate::table_totals::total_at_end;
use crate::tables::TABLE_BLOCK;
use crate::translate::{color_from_codec, plain_paragraphs};

/// The most columns and cells a table made here has: AutoCAD's columns, and
/// as many cells as are drawn in about a second.
pub(crate) const MOST_COLUMNS: usize = 256;
pub(crate) const MOST_CELLS: usize = 100_000;

/// The most cells a table shows its grid for while it follows the cursor.
const MOST_PREVIEW: usize = 2_000;

/// The dictionary of the drawing's table styles, in its root one.
const STYLES: &str = "ACAD_TABLESTYLE";

/// The cell style a row takes from its table style.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum RowKind {
    /// Title: one cell across the table.
    Title,
    /// Header.
    Header,
    /// Data.
    Data,
}

impl RowKind {
    /// Its number in a table style.
    fn id(self) -> i32 {
        match self {
            Self::Title => 1,
            Self::Header => 2,
            Self::Data => 3,
        }
    }
}

/// What a table may be made with besides its empty rows (the Insert Table
/// dialog's; ADR 0069 D6).
#[derive(Clone, Debug, Default, PartialEq)]
pub struct TableExtras {
    /// Which parts of its design it shows, if its table style is one.
    pub look: DesignOptions,
    /// What the header says over its first column, narrower than the others,
    /// which then numbers the data rows; None, or a table of one column: it is
    /// as any other.
    pub number: Option<String>,
    /// What a row at its end says in the first column, that adds up the
    /// others; None: there is none.
    pub total: Option<String>,
    /// The cells it is made with, read from a file (ADR 0069 D8): they give
    /// it its columns, besides the one that numbers its rows, and its rows,
    /// besides the total. Its columns are as wide as `column_width` on
    /// average.
    pub sheet: Option<Arc<TableSheet>>,
}

/// What TABLE makes (ADR 0069 D3): where, how many columns and data rows,
/// their sizes, and what the cells say. The table style adds its title and
/// header rows, unless it leaves them out.
#[derive(Clone, Debug, PartialEq)]
pub struct TableSpec {
    /// The table's first corner: its upper left one, or, in a style whose
    /// rows go up, its lower left one.
    pub insertion: Point2,
    /// How many columns.
    pub columns: usize,
    /// How wide each column is.
    pub column_width: f64,
    /// How many data rows, below the title and the header.
    pub data_rows: usize,
    /// How high each data row is, in lines of its text.
    pub row_lines: usize,
    /// The table style, or the current one.
    pub style: Option<String>,
    /// The cell styles of the first row, of the second and of the rest (the
    /// Insert Table dialog's): the table has then two rows over its data
    /// ones, whatever they are. None: those its table style gives it.
    pub row_kinds: Option<[RowKind; 3]>,
    /// What the cells say, by row from the first and by column, as plain
    /// text; what is missing is left empty.
    pub texts: Vec<Vec<String>>,
    /// What else it has. Its rows are besides `data_rows`.
    pub extras: TableExtras,
}

impl TableSpec {
    /// How many rows follow the data ones.
    fn after(&self) -> usize {
        usize::from(self.extras.total.is_some())
    }

    /// How wide its first column is, which may be the one of the numbers.
    fn first_width(&self, cad: &CadDocument) -> f64 {
        if self.is_numbered() {
            numbers_width(cad).min(self.column_width)
        } else {
            self.width_of(0)
        }
    }

    /// Whether its first column is that of the numbers.
    fn is_numbered(&self) -> bool {
        self.extras.number.is_some() && self.columns > 1
    }

    /// How wide its column `at` is, counted from the first that is not the
    /// one of the numbers.
    fn width_of(&self, at: usize) -> f64 {
        let sheet = self.extras.sheet.as_ref();
        sheet.map_or(self.column_width, |sheet| {
            sheet.width(at, self.column_width)
        })
    }

    /// It with the columns and the rows of its sheet, if it has one, in
    /// `style`.
    fn sized(&self, style: &TableStyle) -> Cow<'_, Self> {
        let Some(sheet) = &self.extras.sheet else {
            return Cow::Borrowed(self);
        };
        let (rows, columns) = sheet.size();
        let mut sized = self.clone();
        sized.columns = columns + usize::from(self.extras.number.is_some());
        sized.data_rows = rows - sized.labels(style);
        Cow::Owned(sized)
    }

    /// How many rows it has over its data ones, in `style`.
    fn labels(&self, style: &TableStyle) -> usize {
        let kinds = || self.row_kinds.unwrap_or_else(|| style_kinds(style));
        let sheet = self.extras.sheet.as_ref();
        sheet.map_or_else(
            || rows_above(self.row_kinds, style),
            |sheet| sheet.labels(kinds()),
        )
    }
}

/// How wide a column of numbers is at most: 18 in a metric drawing.
fn numbers_width(cad: &CadDocument) -> f64 {
    if cad.header.measurement == 0 {
        0.7
    } else {
        18.0
    }
}

/// A window TABLE is fitted in: two opposite corners, and of the columns and
/// the data rows either how many there are or, with None, as many as fit.
#[derive(Clone, Debug, PartialEq)]
pub struct TableWindow {
    /// One corner.
    pub first: Point2,
    /// The opposite one.
    pub second: Point2,
    /// How many columns share its width; None: as many of `column_width`
    /// as fit.
    pub columns: Option<usize>,
    /// The columns' width when their number is left to the window.
    pub column_width: f64,
    /// How many data rows share its height, as many whole lines high as
    /// fit; None: as many of `row_lines` as fit.
    pub data_rows: Option<usize>,
    /// The data rows' lines when their number is left to the window.
    pub row_lines: usize,
    /// The table style, or the current one.
    pub style: Option<String>,
    /// The cell styles of the first row, of the second and of the rest (the
    /// Insert Table dialog's): the table has then two rows over its data
    /// ones, whatever they are. None: those its table style gives it.
    pub row_kinds: Option<[RowKind; 3]>,
    /// What else it has, within the window too.
    pub extras: TableExtras,
}

/// What a table to be made looks like, for the Insert Table dialog, in
/// drawing units: x to the right and y down from its upper left corner.
#[derive(Clone, Debug, Default, PartialEq)]
pub struct TableSample {
    /// Its width.
    pub width: f64,
    /// Its height.
    pub height: f64,
    /// The filled cells: left, top, right, bottom, and the color.
    pub fills: Vec<([f64; 4], Color)>,
    /// The borders: x and y of one end and of the other, the color, and the
    /// lineweight in hundredths of a millimetre, negative for none of its own.
    pub lines: Vec<([f64; 4], Color, i16)>,
    /// The linetype of each border.
    pub linetypes: Vec<String>,
    /// Where each cell's text goes; none in a table of very many cells.
    pub texts: Vec<SampleCell>,
    /// The lines the blocks in its cells draw, as the borders.
    pub pictures: Vec<([f64; 4], Color)>,
    /// The left and right edges of each column.
    pub columns: Vec<(f64, f64)>,
    /// Each row, the first one first, of a table made from the blocks.
    pub rows: Vec<SampleRow>,
}

/// A row of a [`TableSample`].
#[derive(Clone, Debug, PartialEq)]
pub struct SampleRow {
    /// Its top edge.
    pub top: f64,
    /// Its bottom edge.
    pub bottom: f64,
    /// What it is.
    pub kind: SampleRowKind,
    /// Which one: the block's name, or the group as
    /// [`BlockTable::groups`](crate::BlockTable::groups) names it.
    pub name: String,
    /// The group it is in, named the same way; empty in none, `?` in that
    /// of the blocks without a cost.
    pub group: String,
}

/// Where a cell of a [`TableSample`] has its text.
#[derive(Clone, Debug, PartialEq)]
pub struct SampleCell {
    /// The cell style of its row.
    pub kind: RowKind,
    /// What it says, a line for each paragraph; empty for a cell shown only
    /// to tell where its text goes.
    pub says: String,
    /// The text's anchor.
    pub at: (f64, f64),
    /// Which point of the text is there: 1 to 9, from the top left one to
    /// the bottom right one, along each row, as MTEXT's.
    pub attachment: u8,
    /// How wide it may be.
    pub width: f64,
    /// Its height.
    pub height: f64,
    /// Its color.
    pub color: Color,
    /// How far it is turned round that point, in radians.
    pub turn: f64,
}

fn refused(message: impl Into<String>) -> DocumentError {
    DocumentError::UnsupportedOperation(message.into())
}

/// The drawing's table styles.
fn styles(cad: &CadDocument) -> impl Iterator<Item = &TableStyle> {
    cad.objects.values().filter_map(|object| match object {
        ObjectType::TableStyle(style) if !style.name.is_empty() => Some(&**style),
        _ => None,
    })
}

/// AutoCAD's Standard table style as `acadiso.dwt` has it, in millimetres,
/// or as `acad.dwt`, in inches: the texts of the title and of the rest, and
/// the margins.
fn standard(cad: &CadDocument, metric: bool) -> TableStyle {
    let (title, rest, margin) = if metric {
        (6.0, 4.5, 1.5)
    } else {
        (0.25, 0.18, 0.06)
    };
    let mut style = TableStyle::standard();
    "Standard".clone_into(&mut style.description);
    style.set_margins(margin);
    style.set_all_text_heights(rest);
    style.title_row_style.text_height = title;
    style.data_row_style.alignment = CellAlignment::TopCenter;
    let texts = cad.header.current_text_style_handle;
    let text_style = cad
        .text_styles
        .get("Standard")
        .map_or(texts, |style| style.handle);
    style.set_all_text_styles("Standard", Some(text_style));
    style.ensure_cell_styles(|_| text_style);
    style
}

/// How many rows a table in `style` has over its data ones.
fn rows_above(kinds: Option<[RowKind; 3]>, style: &TableStyle) -> usize {
    match kinds {
        Some(_) => 2,
        None => usize::from(style.has_title_row()) + usize::from(style.has_header_row()),
    }
}

/// The cell styles `style` gives a table's first row, its second and the
/// rest.
fn style_kinds(style: &TableStyle) -> [RowKind; 3] {
    match (style.has_title_row(), style.has_header_row()) {
        (true, true) => [RowKind::Title, RowKind::Header, RowKind::Data],
        (true, false) => [RowKind::Title, RowKind::Data, RowKind::Data],
        (false, true) => [RowKind::Header, RowKind::Data, RowKind::Data],
        (false, false) => [RowKind::Data; 3],
    }
}

/// What a table below R2010 says of rows that are not those of `style`: it
/// has no more than whether there is a title, and then a header. Later ones
/// name each row's cell style.
fn legacy_rows(kinds: [RowKind; 3], style: &TableStyle) -> Option<LegacyTableStyleOverride> {
    let title = kinds[0] == RowKind::Title;
    let header = kinds[usize::from(title)] == RowKind::Header;
    let mut own = LegacyTableStyleOverride::default();
    if title != style.has_title_row() {
        own.flags |= 1;
        own.title_suppressed = Some(!title);
    }
    if !header && style.has_header_row() {
        own.flags |= 2;
        own.header_suppressed = Some(true);
    }
    (own.flags != 0).then_some(own)
}

/// The straight strokes that show `shape` small, as in a preview.
fn strokes(shape: &Shape) -> Vec<[Point2; 2]> {
    let along = |points: &[Point2]| points.windows(2).map(|p| [p[0], p[1]]).collect();
    match shape {
        Shape::Line(line) => vec![[line.start(), line.end()]],
        Shape::Circle(circle) => {
            let at = |step: usize| {
                let (sin, cos) = (step as f64 * std::f64::consts::TAU / 24.0).sin_cos();
                let (c, r) = (circle.center(), circle.radius());
                Point2::new(c.x() + r * cos, c.y() + r * sin).unwrap_or(c)
            };
            (0..24).map(|step| [at(step), at(step + 1)]).collect()
        }
        Shape::Arc(arc) => {
            let points: Vec<Point2> = (0..=12)
                .map(|step| arc.point_at(f64::from(step) / 12.0))
                .collect();
            along(&points)
        }
        Shape::Ellipse(ellipse) => along(&ellipse.flatten()),
        Shape::Spline(spline) => along(spline.flatten()),
        Shape::Text(b) | Shape::Placeholder(b) => {
            let (low, high) = (b.min(), b.max());
            let at = |x: f64, y: f64| Point2::new(x, y).unwrap_or(low);
            let corners = [low, at(high.x(), low.y()), high, at(low.x(), high.y()), low];
            along(&corners)
        }
        Shape::Triangle([a, b, c]) => along(&[*a, *b, *c, *a]),
        // A solid by its outline, a pattern by its strokes; the boundary of
        // either is not drawn.
        Shape::Fill(area) => outline_of(area),
        Shape::Gradient(fill) => outline_of(fill.gradient.area()),
        Shape::Pattern(pattern) => pattern
            .area
            .strokes(&pattern.lines, None, MOST_STROKES)
            .unwrap_or_default()
            .into_iter()
            .filter_map(|stroke| match stroke {
                PatternStroke::Dash(a, b) => Some([a, b]),
                PatternStroke::Dot(_) => None,
            })
            .collect(),
        Shape::Point(_) | Shape::Marker(_) | Shape::Edge(_) => Vec::new(),
    }
}

/// The sides of what a hatch fills.
fn outline_of(area: &arq_geometry::HatchArea) -> Vec<[Point2; 2]> {
    area.filled(f64::INFINITY)
        .outlines
        .iter()
        .flat_map(|o| (0..o.len()).map(|i| [o[i], o[(i + 1) % o.len()]]))
        .collect()
}

/// The most lines a block of a preview is drawn with.
const MOST_STROKES: usize = 4_000;

/// What `table` looks like, its blocks as large as `boxes` says and drawn as
/// `drawing` does. A cell that says its cell style's number is of that one.
pub(crate) fn sample_of(
    cad: &CadDocument,
    table: &Table,
    boxes: BlockBox<'_>,
    drawing: impl Fn(&EntityType) -> Vec<DrawItem>,
) -> TableSample {
    let (width, height) = (table.total_width(), table.total_height());
    let up = flows_up(cad, table);
    let down = |y: f64| if up { height - y } else { -y };
    let edges = table.columns.iter().scan(0.0, |right, column| {
        let left = *right;
        *right += column.width;
        Some((left, *right))
    });
    let mut sample = TableSample {
        width,
        height,
        columns: edges.collect(),
        ..TableSample::default()
    };
    for part in generate(cad, table, boxes).unwrap_or_default() {
        match part {
            EntityType::Solid(s) => {
                let (from, to) = (s.first_corner, s.fourth_corner);
                let at = [from.x, down(from.y), to.x, down(to.y)];
                sample.fills.push((at, color_from_codec(s.common.color)));
            }
            EntityType::Line(l) => {
                let at = [l.start.x, down(l.start.y), l.end.x, down(l.end.y)];
                let weight = l.common.line_weight.value();
                sample
                    .lines
                    .push((at, color_from_codec(l.common.color), weight));
                sample.linetypes.push(l.common.linetype);
            }
            EntityType::MText(t) => {
                // Without the codes of a design's bold letters.
                let said = spoken(&t.value).map_or(Cow::Borrowed(&*t.value), |said| said.text);
                sample.texts.push(SampleCell {
                    kind: match &*said {
                        "1" => RowKind::Title,
                        "2" => RowKind::Header,
                        _ => RowKind::Data,
                    },
                    says: plain_paragraphs(&said),
                    at: (t.insertion_point.x, down(t.insertion_point.y)),
                    attachment: t.attachment_point as u8,
                    width: t.rectangle_width,
                    height: t.height,
                    color: color_from_codec(t.common.color),
                    turn: t.rotation,
                });
            }
            insert @ EntityType::Insert(_) => {
                let lines = drawing(&insert).into_iter().flat_map(|item| {
                    let color = item.color;
                    strokes(&item.shape)
                        .into_iter()
                        .map(move |line| (line, color))
                });
                sample.pictures.extend(
                    lines
                        .take(MOST_STROKES)
                        .map(|([a, b], color)| ([a.x(), down(a.y()), b.x(), down(b.y())], color)),
                );
            }
            _ => {}
        }
    }
    sample
}

impl Document {
    /// Gives a new drawing `acadiso.dwt`'s Standard table style, in place
    /// of the codec's, which is in inches (ADR 0069 D3).
    pub(crate) fn start_table_styles(&mut self) {
        let cad = self.cad_mut();
        let metric = standard(cad, true);
        for object in cad.objects.values_mut() {
            if let ObjectType::TableStyle(style) = object
                && style.name.eq_ignore_ascii_case(TableStyle::STANDARD)
            {
                let (handle, owner) = (style.handle, style.owner_handle);
                **style = metric.clone();
                (style.handle, style.owner_handle) = (handle, owner);
            }
        }
    }

    /// The names of the drawing's table styles, in order, ignoring case.
    pub fn table_styles(&self) -> Vec<String> {
        let mut names: Vec<String> = styles(self.cad()).map(|s| s.name.clone()).collect();
        names.sort_by_key(|name| name.to_lowercase());
        names
    }

    pub(crate) fn table_style(&self, name: &str) -> Option<&TableStyle> {
        styles(self.cad()).find(|s| s.name.eq_ignore_ascii_case(name))
    }

    /// The current table style (CTABLESTYLE), as the drawing spells it;
    /// Standard when it names one the drawing lacks.
    pub fn current_table_style(&self) -> String {
        self.table_style(&self.cad().header.current_table_style_name)
            .map_or_else(|| TableStyle::STANDARD.to_owned(), |s| s.name.clone())
    }

    /// Makes `name` the current table style (CTABLESTYLE): new tables take
    /// it. An edit.
    pub fn set_current_table_style(&mut self, name: &str) -> DocumentResult<()> {
        let name = self
            .table_style(name)
            .map(|s| s.name.clone())
            .ok_or_else(|| DocumentError::TableStyleNotFound(name.to_owned()))?;
        if self.cad().header.current_table_style_name == name {
            return Ok(());
        }
        self.touch_structure();
        crate::table_styles::put_current(self.cad_mut(), &name);
        self.note_document();
        Ok(())
    }

    /// The table style called `name`, or the current one, and Standard for a
    /// drawing that has none, asked for by its name too: not in it yet, its
    /// handle null.
    pub(crate) fn style_for(&self, name: Option<&str>) -> DocumentResult<TableStyle> {
        let cad = self.cad();
        if let Some(name) = name {
            if let Some(style) = self.table_style(name) {
                return Ok(style.clone());
            }
            if !name.eq_ignore_ascii_case(TableStyle::STANDARD) {
                return Err(DocumentError::TableStyleNotFound(name.to_owned()));
            }
            return Ok(standard(cad, cad.header.measurement != 0));
        }
        Ok(self
            .table_style(&cad.header.current_table_style_name)
            .or_else(|| self.table_style(TableStyle::STANDARD))
            .cloned()
            .unwrap_or_else(|| standard(cad, cad.header.measurement != 0)))
    }

    /// Adds `style` to the drawing's table styles, for a drawing that has
    /// none, as those older than tables; returns its handle.
    pub(crate) fn add_table_style(&mut self, mut style: TableStyle) -> DocumentResult<Handle> {
        self.touch_structure();
        let cad = self.cad_mut();
        let root = cad.header.named_objects_dict_handle;
        let known = match cad.objects.get(&root) {
            Some(ObjectType::Dictionary(entries)) => entries.get(STYLES),
            _ => return Err(refused("the drawing has no place for table styles")),
        };
        let dictionary = match known.filter(|h| cad.objects.contains_key(h)) {
            Some(handle) => handle,
            None => {
                let handle = cad.allocate_handle();
                let mut entries = Dictionary::new();
                entries.handle = handle;
                entries.owner = root;
                cad.objects.insert(handle, ObjectType::Dictionary(entries));
                if let Some(ObjectType::Dictionary(root)) = cad.objects.get_mut(&root) {
                    root.entries.retain(|(name, _)| name != STYLES);
                    root.add_entry(STYLES, handle);
                }
                handle
            }
        };
        style.handle = cad.allocate_handle();
        style.owner_handle = dictionary;
        let (name, handle) = (style.name.clone(), style.handle);
        cad.objects
            .insert(handle, ObjectType::TableStyle(Box::new(style)));
        if let Some(ObjectType::Dictionary(entries)) = cad.objects.get_mut(&dictionary) {
            entries.add_entry(&name, handle);
        }
        Ok(handle)
    }

    /// How many rows the table `spec` describes in `style` has over its data
    /// ones, or why there is no such table.
    fn check(spec: &TableSpec, style: &TableStyle) -> DocumentResult<usize> {
        if !(spec.column_width.is_finite() && spec.column_width > 0.0) {
            return Err(refused("a table's columns have a width"));
        }
        if !(1..=MOST_COLUMNS).contains(&spec.columns) {
            return Err(refused(format!(
                "a table has from 1 to {MOST_COLUMNS} columns"
            )));
        }
        if spec.data_rows == 0 || spec.row_lines == 0 {
            return Err(refused("a table has at least one row, one line high"));
        }
        let labels = spec.labels(style);
        let rows = spec
            .data_rows
            .saturating_add(labels)
            .saturating_add(spec.after());
        if rows.saturating_mul(spec.columns) > MOST_CELLS {
            return Err(refused(format!("a table has at most {MOST_CELLS} cells")));
        }
        Ok(labels)
    }

    /// The table `spec` describes in `style`, not in the drawing yet, its
    /// rows without their heights and its formulas in its cells.
    fn table_of(&self, spec: &TableSpec, style: &TableStyle) -> DocumentResult<Table> {
        let labels = Self::check(spec, style)?;
        let rows = labels + spec.data_rows + spec.after();
        let kinds = spec.row_kinds.unwrap_or_else(|| style_kinds(style));
        let at = Vector3::new(spec.insertion.x(), spec.insertion.y(), 0.0);
        let mut table = Table::new(at, rows, spec.columns);
        table.table_style_handle = Some(style.handle);
        self.current_layer_uncounted()
            .name()
            .clone_into(&mut table.common.layer);
        table.set_uniform_column_width(spec.column_width);
        table.columns[0].width = spec.first_width(self.cad());
        let numbered = usize::from(spec.is_numbered());
        for (at, column) in table.columns[numbered..].iter_mut().enumerate() {
            column.width = spec.width_of(at);
        }
        // As the programs that write R2010 and later: the row says which of
        // the style's cell styles it takes, and a table is one part.
        table.base_style = Some(CellStyle {
            style_type: CellStyleType::FormattedTableData,
            value_data_type: 512,
            ..CellStyle::new()
        });
        table.break_ranges = vec![TableBreakRange {
            position: Vector3::ZERO,
            start_row: 0,
            end_row: i32::try_from(rows - 1).unwrap_or(i32::MAX),
        }];
        for (index, row) in table.rows.iter_mut().enumerate() {
            row.style_id = kinds[index.min(2)].id();
        }
        table.legacy_style_override = legacy_rows(kinds, style);
        table.override_flag = table.legacy_style_override.is_some();
        if spec.columns > 1 {
            let rows = table.rows.iter().enumerate();
            table.merged_ranges = rows
                .filter(|(_, row)| merges(Some(style), row.style_id))
                .map(|(index, _)| CellRange::new(index, 0, index, spec.columns - 1))
                .collect();
            // Merging the last one marks the cells of all, once.
            if let Some(last) = table.merged_ranges.pop() {
                table.merge_cells(last);
            }
        }
        let formats = Formats::of(Some(style));
        for (row, texts) in spec.texts.iter().enumerate().take(rows) {
            for (column, text) in texts.iter().enumerate().take(spec.columns) {
                if !text.is_empty() {
                    dress_cell(&formats, &mut table, row, column);
                    write_cell(&mut table.rows[row].cells[column], text);
                }
            }
        }
        let extras = &spec.extras;
        if let Some(sheet) = &extras.sheet {
            sheet.write(&mut table, style, numbered);
        }
        // Of the rows over the others, one can be of data too.
        let data = kinds[..labels.min(2)]
            .iter()
            .take_while(|kind| **kind != RowKind::Data)
            .count();
        if let (Some(heading), true) = (&extras.number, spec.columns > 1) {
            let first = [data, 0, labels + spec.data_rows - 1, 0];
            number(self, &mut table, None, first, heading)?;
        }
        if let Some(label) = &extras.total {
            let columns: Vec<usize> = match &extras.sheet {
                Some(sheet) => sheet.numbers(data).map(|at| at + numbered).collect(),
                None => (0..spec.columns).collect(),
            };
            if let Some(sheet) = &extras.sheet {
                sheet.format_total(&mut table, data, numbered);
            }
            total_at_end(&mut table, label, data, &columns)?;
        }
        if extras.number.is_some() || extras.total.is_some() {
            calculate(self, &mut table)?;
        }
        self.dress_design(&mut table, None, extras.look);
        Ok(table)
    }

    /// Gives the rows of `table`, just made as `spec` says, their heights:
    /// the data rows its lines of text, the ones over them one, and more
    /// where what they say needs it.
    fn set_rows(cad: &CadDocument, table: &mut Table, spec: &TableSpec) {
        let labels = table
            .rows
            .len()
            .saturating_sub(spec.data_rows + spec.after());
        crate::text_list::hang(cad, None, table);
        // The data rows are alike: the first tells the rest.
        let heights: Vec<f64> = (0..=labels.min(table.rows.len() - 1))
            .map(|row| {
                let look = look(cad, table, row, 0);
                let lines = if row < labels { 1 } else { spec.row_lines };
                text_rise(look.height, lines) + look.top + look.bottom
            })
            .collect();
        for (index, row) in table.rows.iter_mut().enumerate() {
            row.height = heights[index.min(labels)];
        }
        fit_rows(cad, table);
    }

    /// Makes the table `spec` describes on the current layer, with the
    /// current properties (TABLE, ADR 0069 D3), its block included; returns
    /// its id.
    pub fn add_table(&mut self, spec: &TableSpec) -> DocumentResult<EntityId> {
        let mut style = self.style_for(spec.style.as_deref())?;
        let spec = &*spec.sized(&style);
        let table = self.table_of(spec, &style)?;
        if style.handle.is_null() {
            style.handle = self.add_table_style(style.clone())?;
        }
        let EntityType::Table(mut table) = self.drawn(EntityType::Table(Box::new(table))) else {
            unreachable!("a table stays a table");
        };
        table.table_style_handle = Some(style.handle);
        Self::set_rows(self.cad(), &mut table, spec);
        let extras = &spec.extras;
        let formulas = extras.number.is_some() || extras.total.is_some();
        let shows = extras.look != DesignOptions::default() && Roles::of(Some(&style)).is_some();
        let h = self.cad_mut().add_entity(EntityType::Table(table))?;
        if shows {
            self.put_design_options(h, extras.look);
        }
        if formulas {
            // They are kept as fields.
            let table = self.table(h.value())?.clone();
            self.put_table(h.value(), table, None)?;
            return Ok(h.value());
        }
        self.write_table_block(h)?;
        self.sync_entity(h.value());
        Ok(h.value())
    }

    /// Makes table `h`'s block again from its cells and style (ADR 0069
    /// D2). A block it shares with another table is left to it. A table ours
    /// cannot draw is refused, and its block kept.
    pub(crate) fn write_table_block(&mut self, h: Handle) -> DocumentResult<()> {
        let Some(EntityType::Table(table)) = self.cad().get_entity(h) else {
            return Err(DocumentError::EntityNotFound(h.value()));
        };
        let Some(mut parts) = self.ruled_parts(table) else {
            let why =
                undrawable(self.cad(), table).map_or("its sizes are not numbers", TableHold::why);
            return Err(refused(format!("the table cannot be drawn: {why}")));
        };
        crate::tables::as_stored(table, &mut parts)?;
        let name = crate::tables::block_record(self.cad(), table)
            .map_or_else(String::new, |record| record.name.clone());
        let (name, owner) = self.own_anonymous_block(h, &name, TABLE_BLOCK)?;
        for part in parts {
            self.add_copy(part, owner)?;
        }
        if let Some(EntityType::Table(table)) = self.cad_mut().get_entity_mut(h) {
            table.block_name = name;
            table.block_record_handle = Some(owner);
        }
        Ok(())
    }

    /// The table `spec` describes with its rows' heights, not in the drawing,
    /// and what `then` reads in it, given the drawing its style is in.
    pub(crate) fn laid_out<T>(
        &self,
        spec: &TableSpec,
        then: impl FnOnce(&CadDocument, &Table) -> T,
    ) -> DocumentResult<T> {
        let style = self.style_for(spec.style.as_deref())?;
        let mut table = self.table_of(spec, &style)?;
        let lent;
        let cad = if style.handle.is_null() {
            // The drawing has no table style yet: one with nothing else.
            let mut with_style = CadDocument::new();
            let held = ObjectType::TableStyle(Box::new(style));
            with_style.objects.insert(Handle::NULL, held);
            lent = with_style;
            &lent
        } else {
            self.cad()
        };
        Self::set_rows(cad, &mut table, spec);
        Ok(then(cad, &table))
    }

    /// The grid of the table `spec` describes, as TABLE shows it following
    /// the cursor: each line's ends; only its outline when it draws no lines
    /// or has too many cells to follow. Changes nothing.
    pub fn table_preview(&self, spec: &TableSpec) -> DocumentResult<Vec<[Point2; 2]>> {
        let style = self.style_for(spec.style.as_deref())?;
        let spec = &*spec.sized(&style);
        let rows = spec.data_rows + spec.after() + Self::check(spec, &style)?;
        let many = rows * spec.columns > MOST_PREVIEW;
        // The data rows are alike: one tells the rest.
        let shown = TableSpec {
            data_rows: if many { 1 } else { spec.data_rows },
            columns: if many { 1 } else { spec.columns },
            texts: Vec::new(),
            extras: if many {
                TableExtras::default()
            } else {
                spec.extras.clone()
            },
            ..spec.clone()
        };
        let lines = self.laid_out(&shown, |cad, table| {
            let mut lines: Vec<[[f64; 2]; 2]> = Vec::new();
            if !many {
                let parts = generate(cad, table, &|_| None).unwrap_or_default();
                lines.extend(parts.iter().filter_map(|part| match part {
                    EntityType::Line(l) => Some([[l.start.x, l.start.y], [l.end.x, l.end.y]]),
                    _ => None,
                }));
            }
            if lines.is_empty() {
                let numbered = usize::from(spec.is_numbered());
                let others = (1 - numbered..spec.columns - numbered).map(|at| spec.width_of(at));
                let width = spec.first_width(cad) + others.sum::<f64>();
                let data = table.rows.last().map_or(0.0, |row| row.height);
                let more = rows - table.rows.len();
                let height = table.rows.iter().map(|r| r.height).sum::<f64>() + data * more as f64;
                let y = if flows_up(cad, table) {
                    height
                } else {
                    -height
                };
                let at = [[0.0, 0.0], [width, 0.0], [width, y], [0.0, y]];
                lines.extend((0..4).map(|i| [at[i], at[(i + 1) % 4]]));
            }
            lines
        })?;
        let origin = spec.insertion;
        let at = |[x, y]: [f64; 2]| Point2::new(x + origin.x(), y + origin.y());
        lines
            .into_iter()
            .map(|[a, b]| Ok([at(a)?, at(b)?]))
            .collect()
    }

    /// The cell styles table style `name`, or the current one, gives a
    /// table's first row, its second and the rest.
    pub fn table_row_kinds(&self, name: Option<&str>) -> DocumentResult<[RowKind; 3]> {
        Ok(style_kinds(&self.style_for(name)?))
    }

    /// What the table `spec` describes looks like, its cells empty: its
    /// fills, its borders and where its texts would go, with what its extras
    /// say; of one of very many cells, only its outline. Changes nothing.
    pub fn table_sample(&self, spec: &TableSpec) -> DocumentResult<TableSample> {
        let style = self.style_for(spec.style.as_deref())?;
        let spec = &*spec.sized(&style);
        let labels = Self::check(spec, &style)?;
        let rows = labels + spec.data_rows + spec.after();
        if rows * spec.columns > MOST_PREVIEW {
            let origin = Point2::new(0.0, 0.0)?;
            let outline = self.table_preview(&TableSpec {
                insertion: origin,
                ..spec.clone()
            })?;
            let height = outline[2][0].y().abs();
            let (width, by_block) = (outline[0][1].x(), Color::ByBlock);
            let corners = [[0.0, 0.0], [width, 0.0], [width, height], [0.0, height]];
            let lines = (0..4).map(|i| {
                let ([x0, y0], [x1, y1]) = (corners[i], corners[(i + 1) % 4]);
                ([x0, y0, x1, y1], by_block, -1)
            });
            return Ok(TableSample {
                width,
                height,
                lines: lines.collect(),
                ..TableSample::default()
            });
        }
        let empty = TableSpec {
            texts: Vec::new(),
            ..spec.clone()
        };
        self.laid_out(&empty, |cad, table| {
            let mut table = table.clone();
            // Each cell says its cell style's number, its row as high as it
            // was, and after it what it does say: what is drawn there is not
            // the drawing's text.
            for row in &mut table.rows {
                for cell in &mut row.cells {
                    let own = spoken(cell.text_value()).map(|said| plain_paragraphs(&said.text));
                    let says = format!("{}|{}", row.style_id, own.unwrap_or_default());
                    cell.set_text(&says);
                }
            }
            let mut sample = sample_of(cad, &table, &|_| None, |_| Vec::new());
            for text in &mut sample.texts {
                let (kind, own) = text.says.split_once('|').unwrap_or_default();
                text.kind = match kind {
                    "1" => RowKind::Title,
                    "2" => RowKind::Header,
                    _ => RowKind::Data,
                };
                text.says = own.to_owned();
            }
            sample
        })
    }

    /// How wide TABLE's columns start: 63.5 in a metric drawing, 2.5 in one
    /// in inches, as AutoCAD.
    pub fn table_column_width(&self) -> f64 {
        if self.cad().header.measurement == 0 {
            2.5
        } else {
            63.5
        }
    }

    /// The table that fills `window` (TABLE's Specify Window): what its size
    /// decides worked out, at least one column and one data row. It may end
    /// before the window does, and go past one too small.
    pub fn table_in_window(&self, window: &TableWindow) -> DocumentResult<TableSpec> {
        let (a, b) = (window.first, window.second);
        let style = self.style_for(window.style.as_deref())?;
        let (width, height) = ((a.x() - b.x()).abs(), (a.y() - b.y()).abs());
        if width <= 1e-12 || height <= 1e-12 {
            return Err(refused("the window has no size"));
        }
        // A size that fits exactly must not be lost to rounding.
        let whole = |v: f64| (v * (1.0 + 1e-9)).floor().clamp(1.0, 1e9) as usize;
        let extras = &window.extras;
        let own = extras.sheet.as_ref().map(|sheet| sheet.size().1);
        let own = own.map(|columns| columns + usize::from(extras.number.is_some()));
        let (columns, column_width) = match own.or(window.columns) {
            Some(0) => return Err(refused("a table has at least one column")),
            Some(columns) => {
                // The one of the numbers leaves the others what it does not
                // take.
                let own = width / columns as f64;
                let numbers = numbers_width(self.cad());
                if window.extras.number.is_some() && columns > 1 && own > numbers {
                    (columns, (width - numbers) / (columns - 1) as f64)
                } else {
                    (columns, own)
                }
            }
            None => {
                let own = window.column_width;
                let numbers = numbers_width(self.cad()).min(own);
                if window.extras.number.is_some() && width >= numbers + own * (1.0 - 1e-9) {
                    (1 + whole((width - numbers) / own), own)
                } else {
                    (whole(width / own), own)
                }
            }
        };
        let mut spec = TableSpec {
            insertion: a,
            columns: columns.min(MOST_COLUMNS),
            column_width,
            data_rows: 1,
            row_lines: 1,
            style: window.style.clone(),
            row_kinds: window.row_kinds,
            texts: Vec::new(),
            extras: TableExtras::default(),
        };
        // What the style's rows measure: the title and the header together,
        // and a data row of one line and of two.
        let measured = |lines: usize| {
            let one = TableSpec {
                columns: 1,
                row_lines: lines,
                ..spec.clone()
            };
            self.laid_out(&one, |cad, table| {
                let sizes: Vec<f64> = table.rows.iter().map(|r| r.height).collect();
                let labels: f64 = sizes[..sizes.len() - 1].iter().sum();
                (labels, sizes[sizes.len() - 1], flows_up(cad, table))
            })
        };
        let (labels, one, up) = measured(1)?;
        let (_, two, _) = measured(2)?;
        spec.extras = window.extras.clone();
        let sheet_rows = spec
            .extras
            .sheet
            .is_some()
            .then(|| spec.sized(&style).data_rows);
        let after = spec.after();
        let room = (height - labels).max(0.0);
        match sheet_rows.or(window.data_rows) {
            Some(0) => return Err(refused("a table has at least one data row")),
            Some(rows) => {
                spec.data_rows = rows;
                spec.row_lines = whole((room / (rows + after) as f64 - one) / (two - one) + 1.0);
            }
            None => {
                let lines = window.row_lines.max(1);
                spec.row_lines = lines;
                let row = one + (two - one) * (lines - 1) as f64;
                let above = rows_above(window.row_kinds, &style);
                let most = MOST_CELLS / spec.columns;
                let fit = whole(room / row).min(most.saturating_sub(above));
                spec.data_rows = fit.saturating_sub(after).max(1);
            }
        }
        let y = if up {
            a.y().min(b.y())
        } else {
            a.y().max(b.y())
        };
        spec.insertion = Point2::new(a.x().min(b.x()), y)?;
        Ok(spec)
    }
}

#[cfg(test)]
#[path = "table_made_tests.rs"]
mod tests;
