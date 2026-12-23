//! Tables made here (ADR 0069 D2, D3; delivery 3a): TABLE's table, empty or
//! with its texts, in one of the drawing's table styles, its block made by
//! `table_block`; the table styles' names and the current one (CTABLESTYLE);
//! and AutoCAD's metric Standard style in new drawings.

use acadrust::entities::table::{CellRange, CellStyleType, TableBreakRange};
use acadrust::entities::{CellStyle, Table};
use acadrust::objects::{CellAlignment, Dictionary, ObjectType, TableStyle};
use acadrust::types::Vector3;
use acadrust::{CadDocument, EntityType, Handle};
use arq_geometry::Point2;

use crate::document::Document;
use crate::entity::EntityId;
use crate::error::{DocumentError, DocumentResult};
use crate::table_block::{fit_rows, flows_up, generate, look, text_rise, undrawable};
use crate::tables::TABLE_BLOCK;

/// The most columns and cells a table made here has: AutoCAD's columns, and
/// as many cells as are drawn in about a second.
const MOST_COLUMNS: usize = 256;
const MOST_CELLS: usize = 100_000;

/// The most cells a table shows its grid for while it follows the cursor.
const MOST_PREVIEW: usize = 2_000;

/// The dictionary of the drawing's table styles, in its root one.
const STYLES: &str = "ACAD_TABLESTYLE";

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
    /// What the cells say, by row from the first and by column, as plain
    /// text; what is missing is left empty.
    pub texts: Vec<Vec<String>>,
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

    fn table_style(&self, name: &str) -> Option<&TableStyle> {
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
        self.cad_mut().header.current_table_style_name = name;
        self.note_document();
        Ok(())
    }

    /// The table style called `name`, or the current one, and Standard for a
    /// drawing that has none: not in it yet, its handle null.
    fn style_for(&self, name: Option<&str>) -> DocumentResult<TableStyle> {
        if let Some(name) = name {
            return self
                .table_style(name)
                .cloned()
                .ok_or_else(|| DocumentError::TableStyleNotFound(name.to_owned()));
        }
        let cad = self.cad();
        Ok(self
            .table_style(&cad.header.current_table_style_name)
            .or_else(|| self.table_style(TableStyle::STANDARD))
            .cloned()
            .unwrap_or_else(|| standard(cad, cad.header.measurement != 0)))
    }

    /// Adds `style` to the drawing's table styles, for a drawing that has
    /// none, as those older than tables; returns its handle.
    fn add_table_style(&mut self, mut style: TableStyle) -> DocumentResult<Handle> {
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
        let labels = usize::from(style.has_title_row()) + usize::from(style.has_header_row());
        let rows = spec.data_rows.saturating_add(labels);
        if rows.saturating_mul(spec.columns) > MOST_CELLS {
            return Err(refused(format!("a table has at most {MOST_CELLS} cells")));
        }
        Ok(labels)
    }

    /// The table `spec` describes in `style`, not in the drawing yet, its
    /// rows without their heights.
    fn table_of(&self, spec: &TableSpec, style: &TableStyle) -> DocumentResult<Table> {
        let rows = spec.data_rows + Self::check(spec, style)?;
        let (title, header) = (style.has_title_row(), style.has_header_row());
        let at = Vector3::new(spec.insertion.x(), spec.insertion.y(), 0.0);
        let mut table = Table::new(at, rows, spec.columns);
        table.table_style_handle = Some(style.handle);
        self.current_layer_uncounted()
            .name()
            .clone_into(&mut table.common.layer);
        table.set_uniform_column_width(spec.column_width);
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
            row.style_id = match index {
                0 if title => 1,
                i if header && i == usize::from(title) => 2,
                _ => 3,
            };
        }
        let whole = style
            .cell_style_by_id(1)
            .is_none_or(|named| named.cell_style.merge_all());
        if title && whole && spec.columns > 1 {
            table.merge_cells(CellRange::new(0, 0, 0, spec.columns - 1));
        }
        for (row, texts) in table.rows.iter_mut().zip(&spec.texts) {
            for (cell, text) in row.cells.iter_mut().zip(texts) {
                if !text.is_empty() {
                    cell.set_text(&crate::translate::mtext_content(text));
                    cell.contents[0].format_value_data_type = 4;
                    cell.contents[0].format_override_flags |= 1;
                }
            }
        }
        Ok(table)
    }

    /// Gives the rows of `table`, just made, their heights: the data rows
    /// `lines` lines of text, the title and the header one, and more where
    /// what they say needs it.
    fn set_rows(cad: &CadDocument, table: &mut Table, lines: usize) {
        let heights: Vec<f64> = [1, 2, 3]
            .map(|id| {
                let row = table.rows.iter().position(|row| row.style_id == id);
                row.map_or(0.0, |row| {
                    let look = look(cad, table, row, 0);
                    let lines = if id == 3 { lines } else { 1 };
                    text_rise(look.height, lines) + look.top + look.bottom
                })
            })
            .to_vec();
        for row in &mut table.rows {
            row.height = heights[(row.style_id - 1) as usize];
        }
        fit_rows(cad, table);
    }

    /// Makes the table `spec` describes on the current layer, with the
    /// current properties (TABLE, ADR 0069 D3), its block included; returns
    /// its id.
    pub fn add_table(&mut self, spec: &TableSpec) -> DocumentResult<EntityId> {
        let mut style = self.style_for(spec.style.as_deref())?;
        let table = self.table_of(spec, &style)?;
        if style.handle.is_null() {
            style.handle = self.add_table_style(style.clone())?;
        }
        let EntityType::Table(mut table) = self.drawn(EntityType::Table(Box::new(table))) else {
            unreachable!("a table stays a table");
        };
        table.table_style_handle = Some(style.handle);
        Self::set_rows(self.cad(), &mut table, spec.row_lines);
        let h = self.cad_mut().add_entity(EntityType::Table(table))?;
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
        let Some(parts) = generate(self.cad(), table) else {
            let why = undrawable(table).unwrap_or("its sizes are not numbers");
            return Err(refused(format!("the table cannot be drawn: {why}")));
        };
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
    fn laid_out<T>(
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
        Self::set_rows(cad, &mut table, spec.row_lines);
        Ok(then(cad, &table))
    }

    /// The grid of the table `spec` describes, as TABLE shows it following
    /// the cursor: each line's ends; only its outline when it draws no lines
    /// or has too many cells to follow. Changes nothing.
    pub fn table_preview(&self, spec: &TableSpec) -> DocumentResult<Vec<[Point2; 2]>> {
        let style = self.style_for(spec.style.as_deref())?;
        let rows = spec.data_rows + Self::check(spec, &style)?;
        let many = rows * spec.columns > MOST_PREVIEW;
        // The data rows are alike: one tells the rest.
        let shown = TableSpec {
            data_rows: if many { 1 } else { spec.data_rows },
            columns: if many { 1 } else { spec.columns },
            texts: Vec::new(),
            ..spec.clone()
        };
        let lines = self.laid_out(&shown, |cad, table| {
            let mut lines: Vec<[[f64; 2]; 2]> = Vec::new();
            if !many {
                let parts = generate(cad, table).unwrap_or_default();
                lines.extend(parts.iter().filter_map(|part| match part {
                    EntityType::Line(l) => Some([[l.start.x, l.start.y], [l.end.x, l.end.y]]),
                    _ => None,
                }));
            }
            if lines.is_empty() {
                let width = spec.columns as f64 * spec.column_width;
                let data = table.rows.last().map_or(0.0, |row| row.height);
                let height = table.rows.iter().map(|r| r.height).sum::<f64>()
                    + data * (spec.data_rows - shown.data_rows) as f64;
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
        let (width, height) = ((a.x() - b.x()).abs(), (a.y() - b.y()).abs());
        if width <= 1e-12 || height <= 1e-12 {
            return Err(refused("the window has no size"));
        }
        // A size that fits exactly must not be lost to rounding.
        let whole = |v: f64| (v * (1.0 + 1e-9)).floor().clamp(1.0, 1e9) as usize;
        let (columns, column_width) = match window.columns {
            Some(0) => return Err(refused("a table has at least one column")),
            Some(columns) => (columns, width / columns as f64),
            None => (whole(width / window.column_width), window.column_width),
        };
        let mut spec = TableSpec {
            insertion: a,
            columns: columns.min(MOST_COLUMNS),
            column_width,
            data_rows: 1,
            row_lines: 1,
            style: window.style.clone(),
            texts: Vec::new(),
        };
        // What the style's rows measure: the title and the header together,
        // and a data row of one line and of two.
        let sample = |lines: usize| {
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
        let (labels, one, up) = sample(1)?;
        let (_, two, _) = sample(2)?;
        let room = (height - labels).max(0.0);
        match window.data_rows {
            Some(0) => return Err(refused("a table has at least one data row")),
            Some(rows) => {
                spec.data_rows = rows;
                spec.row_lines = whole((room / rows as f64 - one) / (two - one) + 1.0);
            }
            None => {
                let lines = window.row_lines.max(1);
                spec.row_lines = lines;
                let row = one + (two - one) * (lines - 1) as f64;
                let style = self.style_for(window.style.as_deref())?;
                let labels =
                    usize::from(style.has_title_row()) + usize::from(style.has_header_row());
                let most = MOST_CELLS / spec.columns;
                spec.data_rows = whole(room / row).min(most.saturating_sub(labels).max(1));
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
