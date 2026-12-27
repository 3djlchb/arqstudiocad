//! Tables made from the drawing's blocks, in the drawing (ADR 0069 D9): made,
//! configured, and laid again inside each change that touches what they show
//! (ADR 0056 D2). Their cells hold plain values and blocks (D10), as any
//! table's; an XRECORD of the table's own says what each row and column is.

use std::cell::RefCell;
use std::collections::{BTreeMap, BTreeSet};

use acadrust::entities::table::{CellRange, CellStylePropertyFlags as P, CellStyleType};
use acadrust::entities::{CellContent, CellStyle, CellType, Table, TableCell, TableRow};
use acadrust::objects::ObjectType;
use acadrust::{CadDocument, EntityType, Handle};
use arq_geometry::{Bounds2, Point2};

use crate::block_data::Currencies;
use crate::block_table::{BlockField, BlockTable, Laid, Line, LineKind, SampleRowKind};
use crate::cell_text::typed;
use crate::change::BlocksTouched;
use crate::document::Document;
use crate::entity::EntityId;
use crate::error::{DocumentError, DocumentResult};
use crate::table_block::{fit_rows, flows_up, look, looks, row_needs, undrawable};
use crate::table_cells::{needs_alone, write_cell};
use crate::table_clip::said;
use crate::table_designs::{DesignOptions, Roles};
use crate::table_edit::remerge;
use crate::table_formulas::{
    Way, calculate, fields_of, follow, formula_of, lifted, lifted_cell, take_block,
};
use crate::table_made::{
    MOST_CELLS, RowKind, SampleRow, TableExtras, TableSample, TableSpec, sample_of,
};
use crate::table_rules::Rules;
use crate::table_scale::style_of;
use crate::translate::handle;

/// The key of a table's configuration in its extension dictionary.
const TABLE_KEY: &str = "ARQSTUDIOCAD_BLOCKTABLE";

/// The rows over the blocks': the title and the headings.
const TITLE: usize = 0;
const HEADER: usize = 1;

/// Where a table made from the blocks goes, and its table style, the current
/// one if none is given.
#[derive(Clone, Debug, PartialEq)]
pub struct BlockTableSpec {
    /// Its first corner, as [`TableSpec`]'s.
    pub insertion: Point2,
    /// Its table style.
    pub style: Option<String>,
    /// What it shows, and how.
    pub config: BlockTable,
    /// Which parts of its design it shows, if its table style is one.
    pub look: DesignOptions,
}

/// What a cell made from a block shows.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct TiedCell {
    /// The block's name; none in a heading, a subtotal or a total.
    pub block: Option<String>,
    /// Which of its data, by [`BlockField::name`].
    pub field: BlockField,
}

fn refused(message: impl Into<String>) -> DocumentError {
    DocumentError::UnsupportedOperation(message.into())
}

/// Whether two sizes are one.
fn same(a: f64, b: f64) -> bool {
    (a - b).abs() <= 1e-6 * a.abs().max(b.abs())
}

/// Makes `cell` say `text`, unless it does.
fn say(cell: &mut TableCell, text: &str) {
    let block = crate::table_block::shows_block(cell);
    if block {
        take_block(cell);
        cell.rotation = 0.0;
    }
    if block || typed(cell).is_none_or(|now| now != text) {
        write_cell(cell, text);
    }
}

/// Whether what `cell` says, `text`, is what a formula of its own gives.
fn gives(cell: &TableCell, text: &str) -> bool {
    formula_of(cell).is_some() && said(cell) == text
}

/// Makes `cell` show the block of record `record`, fitted, turned `turn`
/// quarters.
pub(crate) fn show(cell: &mut TableCell, record: Handle, turn: u8) {
    let auto = P::AUTO_SCALE.bits() as i32;
    let turned = P::ROTATION.bits() as i32;
    let angle = f64::from(turn) * std::f64::consts::FRAC_PI_2;
    let mut content = CellContent::block(record);
    content.format_override_flags = auto;
    content.format_property_flags = auto;
    if turn != 0 {
        content.format_override_flags |= turned;
        content.rotation = angle;
    }
    cell.contents = vec![content];
    cell.cell_type = CellType::Block;
    cell.auto_fit = true;
    cell.rotation = angle;
    cell.geometry_data_flag = 0;
    cell.geometry = None;
    cell.geometries.clear();
}

/// A new cell with what it holds at `alignment`, or where its style says.
fn new_cell(alignment: Option<i32>) -> TableCell {
    let mut cell = TableCell::new();
    if let Some(alignment) = alignment {
        cell.style = Some(CellStyle {
            style_type: CellStyleType::Cell,
            alignment,
            override_flags: P::ALIGNMENT.bits() as i32,
            ..CellStyle::new()
        });
    }
    cell
}

/// The height each row has when nobody gave it one: what its texts need, and
/// under a picture column, a block's row at least the pictures' height.
pub(crate) fn own_heights(cad: &CadDocument, table: &Table, laid: &Laid) -> Vec<f64> {
    let picture = laid.config.has(BlockField::Picture);
    let least = laid.config.picture * laid.text;
    needs_alone(table.rows.len(), &row_needs(cad, table))
        .into_iter()
        .zip(&laid.rows)
        .map(|(need, key)| {
            if picture && key.starts_with("block:") {
                need.max(least)
            } else {
                need
            }
        })
        .collect()
}

/// The new rows of a table: for each, the old one it comes from and its line,
/// none for a row the user added, which goes after the one it followed.
fn arranged(old: &[String], lines: &[Line]) -> Vec<(Option<usize>, Option<usize>)> {
    let known: BTreeSet<&str> = lines.iter().map(|line| line.key.as_str()).collect();
    let mut following: BTreeMap<&str, Vec<usize>> = BTreeMap::new();
    let mut last = "header";
    for (at, key) in old.iter().enumerate() {
        if key.is_empty() {
            following.entry(last).or_default().push(at);
        } else if known.contains(key.as_str()) {
            last = key;
        }
    }
    let mut rows = Vec::new();
    for (index, line) in lines.iter().enumerate() {
        rows.push((old.iter().position(|key| *key == line.key), Some(index)));
        let after = following.remove(line.key.as_str()).unwrap_or_default();
        rows.extend(after.into_iter().map(|at| (Some(at), None)));
    }
    rows
}

/// The rows from `first` to `last` of a table laid as `rows` say, with those
/// of new blocks beside them, where they began or ended with the last of the
/// blocks `old` had there.
fn reach(
    old: &[String],
    lines: &[Line],
    rows: &[(Option<usize>, Option<usize>)],
    (mut first, mut last): (usize, usize),
) -> (usize, usize) {
    let of_block = |key: &str| key.starts_with("block:");
    let stayed = |at: usize| rows.iter().any(|(own, _)| *own == Some(at));
    // Whether that row had no more rows of blocks beside it, or they went.
    let ends = |row: usize, step: isize| {
        let is_block = |at: usize| old.get(at).is_some_and(|key| of_block(key));
        let Some(mut at) = rows[row].0.filter(|at| is_block(*at)) else {
            return false;
        };
        loop {
            match at.checked_add_signed(step) {
                Some(next) if is_block(next) && !stayed(next) => at = next,
                next => return next.is_none_or(|next| !is_block(next)),
            }
        }
    };
    let is_new = |row: usize| {
        let (was, line) = rows[row];
        was.is_none() && line.is_some_and(|line| of_block(&lines[line].key))
    };
    let (over, under) = (ends(first, -1), ends(last, 1));
    while under && last + 1 < rows.len() && is_new(last + 1) {
        last += 1;
    }
    while over && first > 0 && is_new(first - 1) {
        first -= 1;
    }
    (first, last)
}

/// What the cell at `row` and `column` of the table `laid` tells of follows.
pub(crate) fn tied_in(laid: &Laid, row: usize, column: usize) -> Option<TiedCell> {
    let key = laid.rows.get(row)?;
    let field = laid.config.columns.get(column)?.field;
    if key.is_empty() || row == TITLE || row == HEADER {
        return None;
    }
    let block = key.strip_prefix("block:").map(str::to_owned);
    let free = block.is_some() && matches!(field, BlockField::Text(_));
    (!free).then_some(TiedCell { block, field })
}

impl Document {
    /// The box around what the block of record `record` draws, from its base
    /// point; None when it draws nothing, or holds the table being drawn.
    pub(crate) fn block_box(&self, record: Handle) -> Option<Bounds2> {
        thread_local! {
            // A damaged drawing may hold a block in a cell of its own table.
            static MEASURED: RefCell<Vec<Handle>> = const { RefCell::new(Vec::new()) };
        }
        let name = &self
            .cad()
            .block_records
            .iter()
            .find(|r| r.handle == record)?
            .name;
        if MEASURED.with_borrow(|within| within.contains(&record)) {
            return None;
        }
        MEASURED.with_borrow_mut(|within| within.push(record));
        let drawn = self.contents_drawing(name);
        MEASURED.with_borrow_mut(Vec::pop);
        drawn
            .into_iter()
            .map(|item| item.shape.bounds())
            .reduce(Bounds2::union)
    }

    fn block_table_of(&self, h: Handle) -> Option<(&Table, Laid)> {
        let Some(EntityType::Table(table)) = self.cad().get_entity(h) else {
            return None;
        };
        let laid = Laid::read(self.cad().xrecord(h, TABLE_KEY)?)?;
        // Another program changed its rows or columns: no longer live.
        let whole = laid.rows.len() == table.rows.len()
            && laid.config.columns.len() == table.columns.len()
            && laid.rows.get(TITLE).is_some_and(|key| key == "title")
            && laid.rows.get(HEADER).is_some_and(|key| key == "header")
            && undrawable(self.cad(), table).is_none();
        whole.then_some((table, laid))
    }

    /// The tables of the drawing that may be live: those with a
    /// configuration. Read once, when it is opened.
    pub(crate) fn find_block_tables(&mut self) {
        let cad = self.cad();
        let found = cad
            .entities()
            .filter(|e| matches!(e, EntityType::Table(_)))
            .map(|e| e.as_entity().handle())
            .filter(|h| cad.xrecord(*h, TABLE_KEY).is_some())
            .collect();
        self.block_tables = found;
    }

    /// How table `id` is made from the blocks, its title, headings and widths
    /// as they are now; None for one that is not live.
    pub fn block_table(&self, id: EntityId) -> Option<BlockTable> {
        Some(self.laid_now(id)?.config)
    }

    /// What each row and column of table `id` is, one made from the blocks,
    /// with what the user changed in it; None for one that is not live.
    pub(crate) fn laid_now(&self, id: EntityId) -> Option<Laid> {
        let (table, laid) = self.block_table_of(handle(id))?;
        Some(self.adopted(table, laid))
    }

    /// The height most cells of the blocks' rows of `table` have: a few may
    /// have been given another.
    fn usual_height(&self, table: &Table, laid: &Laid) -> Option<f64> {
        let looks = looks(self.cad(), table);
        let rows = laid.rows.iter().enumerate();
        let mut heights: Vec<f64> = rows
            .filter(|(_, key)| key.starts_with("block:"))
            .flat_map(|(row, _)| (0..table.columns.len()).map(move |column| (row, column)))
            .map(|(row, column)| looks(row, column).height)
            .collect();
        heights.sort_by(f64::total_cmp);
        heights
            .chunk_by(|a, b| same(*a, *b))
            .max_by_key(|alike| alike.len())
            .map(|alike| alike[0])
    }

    /// `laid` with what the user changed in `table` itself: its title, its
    /// headings, its columns' widths and its text's height.
    fn adopted(&self, table: &Table, mut laid: Laid) -> Laid {
        let says = |row: usize, column: usize| {
            let cell = &table.rows[row].cells[column];
            let size = (table.rows.len(), table.columns.len());
            said(lifted_cell(self.cad(), cell, size).as_ref().unwrap_or(cell))
        };
        if let Some(height) = self.usual_height(table, &laid) {
            laid.text = height;
        }
        laid.config.title = says(TITLE, 0);
        let columns = laid.config.columns.iter_mut().zip(&table.columns);
        for (at, (column, own)) in columns.enumerate() {
            column.heading = says(HEADER, at);
            column.width = own.width / laid.text;
        }
        laid
    }

    /// What the cell of table `id` at `row` and `column` comes from, when it
    /// comes from the blocks and so is not written in; a merged range's first
    /// cell speaks for all of it.
    pub fn tied_cell(&self, id: EntityId, row: usize, column: usize) -> Option<TiedCell> {
        let (_, laid) = self.block_table_of(handle(id))?;
        tied_in(&laid, row, column)
    }

    /// Makes a table from the drawing's blocks (ADR 0069 D9) on the current
    /// layer, live from then on; returns its id.
    pub fn add_block_table(&mut self, spec: &BlockTableSpec) -> DocumentResult<EntityId> {
        let config = &spec.config;
        Self::check_block_table(config)?;
        let id = self.add_table(&TableSpec {
            insertion: spec.insertion,
            columns: config.columns.len(),
            column_width: 1.0,
            data_rows: 1,
            row_lines: 1,
            style: spec.style.clone(),
            row_kinds: Some([RowKind::Title, RowKind::Header, RowKind::Data]),
            texts: Vec::new(),
            extras: TableExtras {
                look: spec.look,
                ..TableExtras::default()
            },
        })?;
        let table = self.table(id)?;
        let laid = Laid {
            config: config.clone(),
            // Its one data row is nobody's: it goes.
            rows: vec!["title".to_owned(), "header".to_owned(), "gone".to_owned()],
            text: look(self.cad(), table, HEADER + 1, 0).height,
        };
        self.block_tables.insert(handle(id));
        self.lay_block_table(handle(id), &laid, config.clone())?;
        Ok(id)
    }

    /// Configures table `id`, one made from the blocks, as `config` says: its
    /// columns keep what was written in those that stay.
    pub fn set_block_table(&mut self, id: EntityId, config: &BlockTable) -> DocumentResult<()> {
        Self::check_block_table(config)?;
        let (table, laid) = self
            .block_table_of(handle(id))
            .ok_or_else(|| refused("the table does not follow the drawing's blocks"))?;
        let laid = self.adopted(table, laid);
        self.lay_block_table(handle(id), &laid, config.clone())
    }

    fn check_block_table(config: &BlockTable) -> DocumentResult<()> {
        let fields: BTreeSet<BlockField> = config.columns.iter().map(|c| c.field).collect();
        let sizes = config.columns.iter().map(|c| c.width);
        if fields.is_empty() || fields.len() != config.columns.len() {
            return Err(refused("a table made from blocks has each field once"));
        }
        if !sizes
            .chain([config.picture])
            .all(|size| size.is_finite() && size > 0.0)
        {
            return Err(refused("a table's columns and pictures have a size"));
        }
        Ok(())
    }

    /// Lays table `h` again, last laid as `was` says, now as `config` does,
    /// with the blocks as they are, and makes its block.
    pub(crate) fn lay_block_table(
        &mut self,
        h: Handle,
        was: &Laid,
        config: BlockTable,
    ) -> DocumentResult<()> {
        let currencies = self.currencies().unwrap_or_default();
        let lines = config.lines(self.blocks_shown(&config), &currencies);
        let table = &*lifted(self.cad(), self.table(h.value())?);
        let (laid_table, laid, rules) = self
            .relaid(table, was, config, &lines, &currencies)
            .ok_or_else(|| refused(format!("a table has at most {MOST_CELLS} cells")))?;
        self.put_rules(h, &rules);
        self.put_table(h.value(), laid_table, Some(&laid))
    }

    /// Puts `table` in the place of table `id`, its rows and columns now what
    /// `laid` says, if they changed, and makes its block.
    pub(crate) fn put_table(
        &mut self,
        id: EntityId,
        mut table: Table,
        laid: Option<&Laid>,
    ) -> DocumentResult<()> {
        let h = handle(id);
        let fields = match self.cad().get_entity(h) {
            Some(EntityType::Table(own)) => fields_of(self.cad(), own),
            _ => Vec::new(),
        };
        table.common.raw_record = None;
        if Roles::of(style_of(self.cad(), &table)).is_some() {
            let own = laid.is_none().then(|| self.laid_now(id)).flatten();
            let options = self.design_options(h);
            if self.dress_design(&mut table, laid.or(own.as_ref()), options) {
                fit_rows(self.cad(), &mut table);
            }
        }
        if laid.is_some() {
            self.touch_structure();
        }
        if let Some(EntityType::Table(own)) = self.cad_mut().get_entity_mut(h) {
            **own = table;
        }
        if let Some(laid) = laid {
            self.write_laid(h, laid);
        }
        self.keep_formulas(h, &fields);
        self.keep_beside(h);
        self.write_table_block(h)?;
        self.sync_entity(id);
        Ok(())
    }

    fn write_laid(&mut self, h: Handle, laid: &Laid) {
        let cad = self.cad_mut();
        let record = cad.ensure_xrecord(h, TABLE_KEY);
        if let Some(ObjectType::XRecord(xrecord)) = cad.objects.get_mut(&record) {
            laid.write(xrecord);
        }
    }

    /// `table`, last laid as `was` says, with `lines` in the columns of
    /// `config`: the rows and columns that stay keep their format, their
    /// height and what the user wrote in them, and its rules follow them.
    /// None when it would have too many cells.
    fn relaid(
        &self,
        table: &Table,
        was: &Laid,
        config: BlockTable,
        lines: &[Line],
        currencies: &Currencies,
    ) -> Option<(Table, Laid, Rules)> {
        let cad = self.cad();
        let rows = arranged(&was.rows, lines);
        let wide = config.columns.len();
        if rows.len().saturating_mul(wide) > MOST_CELLS {
            return None;
        }
        let from: Vec<Option<usize>> = config
            .columns
            .iter()
            .map(|column| {
                let mut old = was.config.columns.iter();
                old.position(|known| known.field == column.field)
            })
            .collect();
        let mut new = table.clone();
        new.columns = config
            .columns
            .iter()
            .zip(&from)
            .map(|(column, from)| {
                let width = column.width * was.text;
                let mut own =
                    from.map_or_else(|| table.columns[0].clone(), |at| table.columns[at].clone());
                if from.is_none() {
                    own.style = None;
                    own.name.clear();
                }
                // A width that is the same one is left as it was.
                if !same(own.width, width) {
                    own.width = width;
                }
                own
            })
            .collect();
        let title_whole = table
            .canonical_merged_ranges()
            .iter()
            .any(|range| range.top_row == TITLE)
            || table.columns.len() == 1;
        let own_text = |merged: &CellRange| {
            // Cells the user merged in a row of their own.
            merged.top_row == merged.bottom_row && was.rows[merged.top_row].is_empty()
        };
        let kept: Vec<CellRange> = table
            .canonical_merged_ranges()
            .into_iter()
            .filter(|range| own_text(range) && was.config.columns == config.columns)
            .collect();

        let mut merged = Vec::new();
        new.rows = rows
            .iter()
            .enumerate()
            .map(|(at, (old, index))| {
                let line = index.map(|index| &lines[index]);
                let mut row = old.map_or_else(
                    || {
                        let mut row = TableRow::new(0);
                        row.style_id = 3;
                        row
                    },
                    |old| TableRow {
                        cells: Vec::new(),
                        ..table.rows[old].clone()
                    },
                );
                row.cells = config
                    .columns
                    .iter()
                    .zip(&from)
                    .map(|(column, from)| {
                        let known = old.zip(*from);
                        known.map_or_else(
                            || new_cell(alignment(line, column.field)),
                            |(row, column)| table.rows[row].cells[column].clone(),
                        )
                    })
                    .collect();
                if let Some(line) = line {
                    let across = self.fill(&mut row, line, &config, currencies);
                    let across = if at == TITLE && title_whole {
                        Some((0, wide - 1))
                    } else {
                        across
                    };
                    merged.extend(
                        across
                            .filter(|(first, last)| last > first)
                            .map(|(first, last)| CellRange::new(at, first, at, last)),
                    );
                } else if let Some(old) = old {
                    let mine = kept.iter().filter(|range| range.top_row == *old);
                    merged.extend(mine.map(|r| CellRange::new(at, r.left_col, at, r.right_col)));
                }
                row
            })
            .collect();
        remerge(&mut new, merged);
        let row_of: BTreeMap<usize, usize> = rows
            .iter()
            .enumerate()
            .filter_map(|(at, (old, _))| Some(((*old)?, at)))
            .collect();
        follow(&mut new, Way::Rows, |row| row_of.get(&row).copied());
        follow(&mut new, Way::Columns, |column| {
            from.iter().position(|old| *old == Some(column))
        });
        let mut rules = Rules::of(cad, table.common.handle);
        rules.follow(Way::Columns, &|column| {
            from.iter().position(|old| *old == Some(column))
        });
        rules.follow(Way::Rows, &|row| row_of.get(&row).copied());
        rules.stretch(&|first, last| reach(&was.rows, lines, &rows, (first, last)));
        if new.rows != table.rows {
            calculate(self, &mut new).ok()?;
        }
        let laid = Laid {
            config,
            rows: rows
                .iter()
                .map(|(_, line)| line.map_or_else(String::new, |at| lines[at].key.clone()))
                .collect(),
            text: was.text,
        };
        self.keep_text_height(&mut new, &rows, laid.text);
        // Rows nobody gave a height follow what they hold.
        let before = own_heights(cad, table, was);
        let after = own_heights(cad, &new, &laid);
        for ((row, (old, _)), need) in new.rows.iter_mut().zip(&rows).zip(after) {
            let given = old.filter(|at| !same(table.rows[*at].height, before[*at]));
            row.height = given.map_or(need, |at| table.rows[at].height.max(need));
        }
        Some((new, laid, rules))
    }

    /// Gives the new rows of `table` text of height `text`: a scaled table's
    /// is not its style's.
    fn keep_text_height(
        &self,
        table: &mut Table,
        rows: &[(Option<usize>, Option<usize>)],
        text: f64,
    ) {
        let Some(first) = rows.iter().position(|(old, _)| old.is_none()) else {
            return;
        };
        if same(look(self.cad(), table, first, 0).height, text) {
            return;
        }
        for (row, _) in table
            .rows
            .iter_mut()
            .zip(rows)
            .filter(|(_, (old, _))| old.is_none())
        {
            let height = P::TEXT_HEIGHT.bits() as i32;
            row.style = Some(CellStyle {
                style_type: CellStyleType::Row,
                text_height: text,
                override_flags: height,
                content_format_override_flags: height,
                ..CellStyle::new()
            });
        }
    }

    /// Writes in `row` what `line` says in the columns of `config`; returns
    /// the first and the last column of the cells it merges.
    fn fill(
        &self,
        row: &mut TableRow,
        line: &Line,
        config: &BlockTable,
        currencies: &Currencies,
    ) -> Option<(usize, usize)> {
        let columns = &config.columns;
        let last = columns.len() - 1;
        let place = |field: BlockField| columns.iter().position(|c| c.field == field);
        // One the user made a formula stays while it gives what is said.
        let title = gives(&row.cells[0], &config.title);
        let mut alone = |texts: &[(usize, &str)]| {
            for (at, cell) in row.cells.iter_mut().enumerate() {
                let text = texts.iter().find(|(column, _)| *column == at);
                say(cell, text.map_or("", |(_, text)| text));
            }
        };
        match &line.kind {
            LineKind::Title if title => {}
            LineKind::Title => alone(&[(0, &config.title)]),
            LineKind::Header => {
                for (cell, column) in row.cells.iter_mut().zip(columns) {
                    if !gives(cell, &column.heading) {
                        say(cell, &column.heading);
                    }
                }
            }
            LineKind::Heading { item, name } => {
                // The number under its own heading, when that is the first
                // column, or follows the running one.
                let number = place(BlockField::Item).filter(|at| {
                    at < &last && (*at == 0 || *at == 1 && columns[0].field == BlockField::Number)
                });
                let Some(number) = number else {
                    alone(&[(0, name)]);
                    return Some((0, last));
                };
                alone(&[(number, item), (number + 1, name)]);
                return Some((number + 1, last));
            }
            LineKind::Sum { says, amount } => {
                let sum = place(BlockField::Amount)?;
                let label = usize::from(sum == 0 && last > 0);
                if label == sum {
                    alone(&[(sum, amount)]);
                    return None;
                }
                alone(&[(label, says), (sum, amount)]);
                return (sum > 0).then(|| (0, sum - 1));
            }
            LineKind::Block(block) => {
                let record = self.cad().block_records.get(&block.name);
                for (cell, column) in row.cells.iter_mut().zip(columns) {
                    if let Some(text) = block.says(column.field, config, currencies) {
                        say(cell, &text);
                    } else if column.field == BlockField::Picture
                        && let Some(record) = record
                    {
                        show(cell, record.handle, config.turn);
                    }
                }
            }
        }
        None
    }

    /// Lays again the tables made from the blocks when the change being
    /// recorded touched what they show, in that same change (ADR 0056 D2).
    /// One that cannot follow stays as it is: it never stops the change. Then
    /// the tables whose formulas follow the blocks.
    pub(crate) fn regenerate_block_tables(&mut self) -> DocumentResult<()> {
        let none = self.block_tables.is_empty() && self.block_formulas.is_empty();
        if none || self.recording.is_none() {
            return Ok(());
        }
        let touched = self.blocks_touched();
        if !touched.any() {
            return Ok(());
        }
        let inside: BTreeSet<Handle> = self
            .cad()
            .block_records
            .iter()
            .filter(|b| !(b.is_model_space() || b.is_paper_space() || b.is_layout()))
            .map(|b| b.handle)
            .collect();
        self.lay_touched_tables(touched, &inside)?;
        self.follow_blocks(touched, &inside)
    }

    /// The tables of `kept` that are in no block, of those `inside`: one in a
    /// block is not the drawing's.
    pub(crate) fn placed_tables(
        &self,
        kept: &BTreeSet<Handle>,
        inside: &BTreeSet<Handle>,
    ) -> Vec<Handle> {
        let placed = |h: &Handle| {
            let entity = self.cad().get_entity(*h);
            entity.is_some_and(|e| !inside.contains(&e.common().owner_handle))
        };
        kept.iter().copied().filter(placed).collect()
    }

    fn lay_touched_tables(
        &mut self,
        touched: BlocksTouched,
        inside: &BTreeSet<Handle>,
    ) -> DocumentResult<()> {
        for h in self.placed_tables(&self.block_tables, inside) {
            let Some((table, was)) = self.block_table_of(h) else {
                continue;
            };
            let was = self.adopted(table, was);
            let table = &*lifted(self.cad(), table);
            let config = was.config.clone();
            if !touched.contents {
                let currencies = self.currencies().unwrap_or_default();
                let lines = config.lines(self.blocks_shown(&config), &currencies);
                let laid = self.relaid(table, &was, config.clone(), &lines, &currencies);
                if laid.is_none_or(|(laid, ..)| laid == *table) {
                    continue;
                }
            }
            match self.lay_block_table(h, &was, config) {
                Ok(()) | Err(DocumentError::UnsupportedOperation(_)) => {}
                Err(error) => return Err(error),
            }
        }
        Ok(())
    }

    /// Follows block `old`, now called `new`, in the tables made from the
    /// blocks. The caller has touched the structure.
    pub(crate) fn rename_in_block_tables(&mut self, old: &str, new: &str) {
        for h in self.block_tables.clone() {
            let read = self.cad().xrecord(h, TABLE_KEY).and_then(Laid::read);
            if let Some(mut laid) = read
                && laid.rename_block(old, new)
            {
                self.write_laid(h, &laid);
            }
        }
        self.note_block(new);
    }

    /// Makes `copy`, a copy of table `id`, follow the blocks too, if `id`
    /// does.
    pub(crate) fn copy_block_table(&mut self, id: EntityId, copy: EntityId) {
        if let Some(laid) = self
            .cad()
            .xrecord(handle(id), TABLE_KEY)
            .and_then(Laid::read)
        {
            self.touch_structure();
            self.write_laid(handle(copy), &laid);
            self.block_tables.insert(handle(copy));
        }
    }

    /// After table `id` was scaled: what is kept of it says so.
    pub(crate) fn scale_block_table(&mut self, id: EntityId, factor: f64) {
        let h = handle(id);
        if !self.block_tables.contains(&h) || factor == 1.0 {
            return;
        }
        if let Some(mut laid) = self.cad().xrecord(h, TABLE_KEY).and_then(Laid::read) {
            laid.text *= factor;
            self.touch_structure();
            self.write_laid(h, &laid);
        }
    }

    /// What the table `spec` describes would look like, its texts and blocks
    /// included, and what it says; its blocks as the lines they draw. Changes
    /// nothing.
    pub fn block_table_sample(&self, spec: &BlockTableSpec) -> DocumentResult<TableSample> {
        let mut trial = self.snapshot();
        let id = trial.add_block_table(spec)?;
        trial.sample_of_blocks(id)
    }

    /// What table `id`, one made from the blocks, would look like made as
    /// `config` says, as [`Self::block_table_sample`]. Changes nothing.
    pub fn block_table_resampled(
        &self,
        id: EntityId,
        config: &BlockTable,
    ) -> DocumentResult<TableSample> {
        let mut trial = self.snapshot();
        trial.set_block_table(id, config)?;
        trial.sample_of_blocks(id)
    }

    /// What table `id`, laid a moment ago, looks like.
    fn sample_of_blocks(&self, id: EntityId) -> DocumentResult<TableSample> {
        let (table, laid) = self
            .block_table_of(handle(id))
            .ok_or_else(|| refused("the table does not follow the drawing's blocks"))?;
        let mut sample = sample_of(self.cad(), table, &|h| self.block_box(h), |insert| {
            self.entity_drawing(insert)
        });
        let currencies = self.currencies().unwrap_or_default();
        let config = &laid.config;
        let lines = config.lines(self.blocks_shown(config), &currencies);
        let up = flows_up(self.cad(), table);
        let mut above = 0.0;
        for (row, key) in table.rows.iter().zip(&laid.rows) {
            let (from, to) = (above, above + row.height);
            above = to;
            let line = lines.iter().find(|line| line.key == *key);
            let (kind, name) = line.map_or((SampleRowKind::Own, ""), Line::which);
            sample.rows.push(SampleRow {
                top: if up { sample.height - to } else { from },
                bottom: if up { sample.height - from } else { to },
                kind,
                name: name.to_owned(),
                group: line.map_or_else(String::new, |line| line.group.clone()),
            });
        }
        Ok(sample)
    }
}

/// Where a new cell of `line` under `field` has what it holds; None for
/// where its style says.
fn alignment(line: Option<&Line>, field: BlockField) -> Option<i32> {
    match &line?.kind {
        LineKind::Title | LineKind::Header => None,
        LineKind::Heading { .. } => Some(4),
        LineKind::Sum { .. } => Some(6),
        LineKind::Block(_) => Some(field.alignment()),
    }
}

#[cfg(test)]
#[path = "block_table_tests.rs"]
mod tests;
