//! Tables read from a drawing (ADR 0069 D1): drawn by the anonymous block
//! AutoCAD keeps for each (`*Tn`), and moved, turned, scaled, mirrored,
//! copied, erased and exploded whole, with that block.
//!
//! A table's block starts at its insertion point and lies the way the table
//! does: ProgeCAD keeps it so, and draws it as it is (2026-12-27). One that
//! lies along X, whatever its table's direction, is read too. So moving a
//! table changes only where it is placed; turning or scaling it changes its
//! block.

use acadrust::entities::Table;
use acadrust::tables::BlockRecord;
use acadrust::types::{Matrix4, Transform, Vector3};
use acadrust::{CadDocument, EntityType, Handle};
use arq_geometry::{Point2, Transform2, Vector2};

use crate::document::Document;
use crate::entity::EntityId;
use crate::error::{DocumentError, DocumentResult};
use crate::translate::{handle, text_data, transform_whole};

/// What a table's block is named by, before its number.
pub(crate) const TABLE_BLOCK: &str = "*T";

/// The record of the block `table` is drawn by, whatever it holds: DWG
/// names it by its handle, DXF by its name too.
pub(crate) fn block_record<'a>(cad: &'a CadDocument, table: &Table) -> Option<&'a BlockRecord> {
    let named = (!table.block_name.is_empty())
        .then(|| cad.block_records.get(&table.block_name))
        .flatten();
    match table.block_record_handle.filter(|h| !h.is_null()) {
        Some(h) if named.is_none_or(|r| r.handle != h) => {
            cad.block_records.iter().find(|r| r.handle == h).or(named)
        }
        _ => named,
    }
}

/// [`block_record`] when it holds something to draw.
pub(crate) fn drawn_block<'a>(cad: &'a CadDocument, table: &Table) -> Option<&'a BlockRecord> {
    block_record(cad, table).filter(|r| cad.entities_in_block(&r.name).next().is_some())
}

/// Gives back whether a table has a title and a header, of its own, where
/// the codec read from a DXF that the table says it but not what it says
/// (rev f85baa0): a table says it only where its table style says otherwise.
pub(crate) fn mend_label_rows(cad: &mut CadDocument) {
    let unsaid = |table: &Table| {
        table.legacy_style_override.as_ref().is_some_and(|own| {
            own.flags & 1 != 0 && own.title_suppressed.is_none()
                || own.flags & 2 != 0 && own.header_suppressed.is_none()
        })
    };
    let found: Vec<(Handle, bool)> = cad
        .entities()
        .filter_map(|entity| match entity {
            EntityType::Table(table) if unsaid(table) => {
                let style = crate::table_scale::style_of(cad, table);
                let title = style.is_none_or(|style| style.has_title_row());
                Some((table.common.handle, title))
            }
            _ => None,
        })
        .collect();
    for (h, title) in found {
        if let Some(EntityType::Table(table)) = cad.get_entity_mut(h)
            && let Some(own) = &mut table.legacy_style_override
        {
            if own.flags & 1 != 0 {
                own.title_suppressed.get_or_insert(title);
            }
            if own.flags & 2 != 0 {
                own.header_suppressed.get_or_insert(true);
            }
        }
    }
}

/// Where a table is and which way it faces, in world coordinates.
#[derive(Clone, Copy)]
pub(crate) struct Frame {
    pub(crate) origin: Vector3,
    /// Along the rows.
    pub(crate) across: Vector3,
    /// Up the columns, against the rows.
    pub(crate) up: Vector3,
    normal: Vector3,
}

impl Frame {
    pub(crate) fn of(table: &Table) -> Self {
        let normal = if table.normal.length() > 1e-12 {
            table.normal.normalize()
        } else {
            Vector3::UNIT_Z
        };
        let ocs = crate::drawing::ocs_to_world(normal);
        let direction = table.horizontal_direction;
        let level = direction - normal * direction.dot(&normal);
        let across = if level.length() > 1e-12 {
            level.normalize()
        } else {
            ocs.apply(Vector3::UNIT_X)
        };
        Self {
            // As a block reference's, in its own plane's coordinates.
            origin: ocs.apply(table.insertion_point),
            across,
            up: normal.cross(&across),
            normal,
        }
    }

    /// The point (`x`, `y`) of the table's own coordinates.
    fn at(&self, x: f64, y: f64) -> Vector3 {
        self.origin + self.across * x + self.up * y
    }

    /// Takes the table's own coordinates to the world.
    fn placement(&self) -> Transform {
        let (o, a, u, n) = (self.origin, self.across, self.up, self.normal);
        Transform::from_matrix(Matrix4 {
            m: [
                [a.x, u.x, n.x, o.x],
                [a.y, u.y, n.y, o.y],
                [a.z, u.z, n.z, o.z],
                [0.0, 0.0, 0.0, 1.0],
            ],
        })
    }
}

/// How far the block of a table that lies as `frame` says is to be turned
/// from one along X, in radians. One that faces down is kept along X: no
/// drawing at hand says how another program keeps it.
fn turn_of(frame: &Frame) -> f64 {
    if frame.normal.z < 0.0 || frame.across.x > 1.0 - 1e-12 {
        0.0
    } else {
        frame.across.y.atan2(frame.across.x)
    }
}

/// `parts`, made along X for `table`, as its block keeps them.
pub(crate) fn as_stored(table: &Table, parts: &mut [EntityType]) -> DocumentResult<()> {
    let angle = turn_of(&Frame::of(table));
    if angle != 0.0 {
        let turn = Transform2::rotation(Point2::ORIGIN, angle)?;
        for part in parts {
            transform_whole(part, turn);
        }
    }
    Ok(())
}

/// Whether what a block holds may be a table's, laid in one way.
#[derive(Clone, Copy)]
struct Fit {
    /// With its rows going down or up.
    either: bool,
    /// With them going the way the table says.
    said: bool,
}

/// Whether the grid in block `record` lies along the table's direction
/// already, rather than along X. Both ways are read: the table's own size
/// says which it is, then which way its rows go and, where that does not
/// tell, the direction of its lines and texts.
fn is_turned(cad: &CadDocument, table: &Table, frame: &Frame, record: &BlockRecord) -> bool {
    let angle = turn_of(frame);
    if angle == 0.0 {
        return false;
    }
    let (width, height) = (table.total_width(), table.total_height());
    let slack = 1e-6 * (width + height);
    let goes_up = table.rows_flow_up();
    let all = Fit {
        either: true,
        said: true,
    };
    let (mut level, mut turned) = (all, all);
    let narrow = |fit: &mut Fit, x: f64, y: f64| {
        let across = (-slack..=width + slack).contains(&x);
        let down = across && (-height - slack..=slack).contains(&y);
        let up = across && (-slack..=height + slack).contains(&y);
        fit.either &= down || up;
        fit.said &= if goes_up { up } else { down };
    };
    let mut narrow_both = |p: Vector3| {
        let p = p - record.base_point;
        narrow(&mut level, p.x, p.y);
        narrow(&mut turned, p.dot(&frame.across), p.dot(&frame.up));
    };
    let mut any = false;
    for part in cad.entities_in_block(&record.name) {
        if let EntityType::Line(line) = part {
            any = true;
            narrow_both(line.start);
            narrow_both(line.end);
        }
    }
    if !any {
        // One with no lines: where its texts and its blocks are.
        for part in cad.entities_in_block(&record.name) {
            let at = match part {
                EntityType::MText(text) => text.insertion_point,
                EntityType::Text(text) => text.insertion_point,
                EntityType::Insert(insert) => insert.insert_point,
                _ => continue,
            };
            any = true;
            narrow_both(at);
        }
    }
    if !any || !turned.either {
        return false;
    }
    if !level.either || level.said != turned.said {
        return !level.either || turned.said;
    }
    cad.entities_in_block(&record.name)
        .find_map(|part| {
            let way = match part {
                EntityType::Line(line) => {
                    let along = line.end - line.start;
                    along.y.atan2(along.x)
                }
                _ => text_data(part)?.rotation(),
            };
            // Up or across, they are at a quarter of a turn of one of the two.
            let far = |from: f64| {
                let quarter = std::f64::consts::FRAC_PI_2;
                let rest = (way - from).rem_euclid(quarter);
                rest.min(quarter - rest)
            };
            let (level, turned) = (far(0.0), far(angle));
            ((level - turned).abs() > 1e-6).then_some(turned < level)
        })
        .unwrap_or(false)
}

/// Takes what `record`, the block of `table`, holds to where the table is.
pub(crate) fn placement(cad: &CadDocument, table: &Table, record: &BlockRecord) -> Transform {
    let mut frame = Frame::of(table);
    if is_turned(cad, table, &frame, record) {
        (frame.across, frame.up) = (Vector3::UNIT_X, Vector3::UNIT_Y);
    }
    Transform::from_translation(record.base_point * -1.0).then(&frame.placement())
}

/// What `table`, stored with no block, draws, made by ours (ADR 0069 D2),
/// and what takes it to where the table is; None when ours cannot.
pub(crate) fn made_parts(doc: &Document, table: &Table) -> Option<(Vec<EntityType>, Transform)> {
    let parts = doc.ruled_parts(table)?;
    Some((parts, Frame::of(table).placement()))
}

/// The ends of the lines `table` is drawn with, in its own coordinates.
fn grid_ends(cad: &CadDocument, table: &Table) -> Vec<(f64, f64)> {
    let Some(record) = drawn_block(cad, table) else {
        return Vec::new();
    };
    let frame = Frame::of(table);
    let turned = is_turned(cad, table, &frame, record);
    cad.entities_in_block(&record.name)
        .filter_map(|e| match e {
            EntityType::Line(l) => Some([l.start, l.end]),
            _ => None,
        })
        .flatten()
        .map(|p| {
            let p = p - record.base_point;
            if turned {
                (p.dot(&frame.across), p.dot(&frame.up))
            } else {
                (p.x, p.y)
            }
        })
        .collect()
}

/// The middle of the box `table` fills, in its own coordinates: by its rows
/// and columns, or, when it is broken into parts, by its block's lines.
fn middle(cad: &CadDocument, table: &Table) -> (f64, f64) {
    let ends = grid_ends(cad, table);
    if table.break_ranges.len() > 1 && !ends.is_empty() {
        let half = |of: fn(&(f64, f64)) -> f64| {
            let values = ends.iter().map(of);
            let low = values.clone().fold(f64::INFINITY, f64::min);
            (low + values.fold(f64::NEG_INFINITY, f64::max)) / 2.0
        };
        return (half(|p| p.0), half(|p| p.1));
    }
    // Which way the rows go: as drawn, or, with no block, as the table says.
    let up = match ends.iter().map(|p| p.1).sum::<f64>() {
        sum if sum != 0.0 => sum > 0.0,
        _ => table.rows_flow_up(),
    };
    let half = table.total_height() / 2.0;
    (table.total_width() / 2.0, if up { half } else { -half })
}

/// `table` carried by `t`, its rows and columns scaled with it; what is
/// written in it stays readable when mirrored, as texts do (ADR 0022 D2).
fn carry(cad: &CadDocument, table: &mut Table, t: Transform2) {
    let frame = Frame::of(table);
    let scale = t.scale_factor();
    let [[a, b, tx], [c, d, ty]] = t.affine();
    let turn = |v: Vector3| {
        Vector3::new(
            (a * v.x + b * v.y) / scale,
            (c * v.x + d * v.y) / scale,
            v.z,
        )
    };
    let take = |p: Vector3| Vector3::new(a * p.x + b * p.y + tx, c * p.x + d * p.y + ty, p.z);
    let mut to = Frame {
        origin: take(frame.origin),
        across: turn(frame.across),
        ..frame
    };
    if t.is_reflection() {
        // The table fills the mirrored box, its rows and columns in their
        // order: of the two ways, the one whose up is nearer to the one it
        // had, as a text's.
        if turn(frame.up).dot(&frame.up) > 0.0 {
            to.across = to.across * -1.0;
        }
        let (x, y) = middle(cad, table);
        let up = frame.normal.cross(&to.across);
        to.origin = take(frame.at(x, y)) - (to.across * x + up * y) * scale;
    }
    if (scale - 1.0).abs() > 1e-12 {
        crate::table_scale::scale(cad, table, scale);
    }
    // A plane facing up or down maps back to its own coordinates by the
    // same mapping.
    table.insertion_point = crate::drawing::ocs_to_world(frame.normal).apply(to.origin);
    table.horizontal_direction = to.across;
    table.common.raw_record = None;
}

/// The plan transformation `t` makes, and how much it raises, when it keeps
/// shapes: moves, turns, mirrors and scales alike in every direction.
fn plan_similarity(t: &Transform) -> Option<(Transform2, f64)> {
    let m = &t.matrix.m;
    let scale = m[0][0].hypot(m[1][0]);
    let slack = 1e-9 * scale;
    let near = |a: f64, b: f64| (a - b).abs() <= slack;
    let flat = [m[0][2], m[1][2], m[2][0], m[2][1]]
        .iter()
        .all(|v| near(*v, 0.0));
    let turned = near(m[1][1], m[0][0]) && near(m[0][1], -m[1][0]);
    let mirrored = near(m[1][1], -m[0][0]) && near(m[0][1], m[1][0]);
    if !(scale.is_finite() && scale > 0.0 && flat && (turned || mirrored)) {
        return None;
    }
    let origin = Point2::ORIGIN;
    let mut plan = Transform2::scaling(origin, scale).ok()?;
    if mirrored {
        let axis = arq_geometry::Line::new(origin, Point2::new(1.0, 0.0).ok()?).ok()?;
        plan = plan.then(Transform2::mirror(axis));
    }
    let angle = m[1][0].atan2(m[0][0]);
    let offset = Vector2::new(m[0][3], m[1][3]).ok()?;
    let plan = plan
        .then(Transform2::rotation(origin, angle).ok()?)
        .then(Transform2::translation(offset));
    Some((plan, m[2][3]))
}

impl Document {
    pub(crate) fn table(&self, id: EntityId) -> DocumentResult<&Table> {
        match self.cad().get_entity(handle(id)) {
            Some(EntityType::Table(table)) => Ok(table),
            Some(e) => Err(DocumentError::NotEditable {
                id,
                kind: e.as_entity().entity_type(),
            }),
            None => Err(DocumentError::EntityNotFound(id)),
        }
    }

    /// Moves, turns, scales or mirrors table `id` whole. Its block changes
    /// when its size or its direction does.
    pub(crate) fn transform_table(&mut self, id: EntityId, t: Transform2) -> DocumentResult<()> {
        let table = self.table(id)?;
        let mut carried = table.clone();
        let mut contents = Transform2::IDENTITY;
        if let Some(record) = drawn_block(self.cad(), table) {
            let base = Point2::new(record.base_point.x, record.base_point.y)?;
            let frame = Frame::of(table);
            let was = if is_turned(self.cad(), table, &frame, record) {
                turn_of(&frame)
            } else {
                0.0
            };
            carry(self.cad(), &mut carried, t);
            let turn = turn_of(&Frame::of(&carried)) - was;
            if turn.abs() > 1e-12 {
                contents = Transform2::rotation(base, turn)?;
            }
            if (t.scale_factor() - 1.0).abs() > 1e-12 {
                contents = contents.then(Transform2::scaling(base, t.scale_factor())?);
            }
        } else {
            carry(self.cad(), &mut carried, t);
        }
        if contents != Transform2::IDENTITY {
            self.change_table_block(&mut carried, |part| transform_whole(part, contents))?;
        }
        if let Some(EntityType::Table(table)) = self.cad_mut().get_entity_mut(handle(id)) {
            **table = carried;
        }
        self.scale_block_table(id, t.scale_factor());
        Ok(())
    }

    /// Writes the block of `table` again with `change` made to each of its
    /// parts, in a block of its own; does nothing when it has none.
    fn change_table_block(
        &mut self,
        table: &mut Table,
        change: impl Fn(&mut EntityType),
    ) -> DocumentResult<()> {
        let Some(record) = drawn_block(self.cad(), table) else {
            return Ok(());
        };
        let (name, base) = (record.name.clone(), record.base_point);
        let parts: Vec<EntityType> = self.cad().entities_in_block(&name).cloned().collect();
        let (own, owner) = self.own_anonymous_block(table.common.handle, &name, TABLE_BLOCK)?;
        if let Some(record) = self.cad_mut().block_records.get_mut(&own) {
            record.base_point = base;
        }
        self.sync_block(&own);
        for mut part in parts {
            change(&mut part);
            self.add_copy(part, owner)?;
        }
        table.block_name = own;
        table.block_record_handle = Some(owner);
        Ok(())
    }

    /// Gives `copy`, a copy of a table, a block of its own like the one it
    /// shares.
    pub(crate) fn own_table_copy(&mut self, copy: EntityId) -> DocumentResult<()> {
        let mut table = self.table(copy)?.clone();
        self.change_table_block(&mut table, |_| {})?;
        if let Some(EntityType::Table(own)) = self.cad_mut().get_entity_mut(handle(copy)) {
            **own = table;
        }
        self.own_formulas(copy, None);
        Ok(())
    }

    /// Gives table `id`, just copied from drawing `source`, a block here
    /// like the one it has there.
    pub(crate) fn bring_table_block(
        &mut self,
        id: EntityId,
        source: &Document,
    ) -> DocumentResult<()> {
        let table = self.table(id)?;
        let from = block_record(source.cad(), table).map(|r| (r.name.clone(), r.base_point));
        let mut own = (String::new(), None);
        if let Some((name, base)) = from {
            let parts: Vec<EntityType> = source.cad().entities_in_block(&name).cloned().collect();
            let (name, owner) = self.own_anonymous_block(handle(id), "", TABLE_BLOCK)?;
            if let Some(record) = self.cad_mut().block_records.get_mut(&name) {
                record.base_point = base;
            }
            self.sync_block(&name);
            for part in parts {
                self.add_copy(part, owner)?;
            }
            own = (name, Some(owner));
        }
        if let Some(EntityType::Table(table)) = self.cad_mut().get_entity_mut(handle(id)) {
            (table.block_name, table.block_record_handle) = own;
        }
        self.own_formulas(id, Some(source));
        Ok(())
    }

    /// After a table moved from layer `from`: the parts of its block that
    /// were on that layer go with it, as the dimensions' do.
    pub(crate) fn relayer_table(&mut self, id: EntityId, from: &str) -> DocumentResult<()> {
        let table = self.table(id)?;
        let common = &table.common;
        let (to, to_handle) = (common.layer.clone(), common.layer_handle);
        let on_it = |e: &EntityType| e.common().layer.eq_ignore_ascii_case(from);
        let moves = !from.eq_ignore_ascii_case(&to)
            && from != "0"
            && drawn_block(self.cad(), table)
                .is_some_and(|r| self.cad().entities_in_block(&r.name).any(on_it));
        if !moves {
            return Ok(());
        }
        let mut table = table.clone();
        self.change_table_block(&mut table, |part| {
            if on_it(part) {
                let common = part.common_mut();
                common.layer.clone_from(&to);
                common.layer_handle = to_handle;
            }
        })?;
        if let Some(EntityType::Table(own)) = self.cad_mut().get_entity_mut(handle(id)) {
            **own = table;
        }
        Ok(())
    }

    /// Removes block `name`, a table's just erased, unless something else
    /// is drawn by it.
    pub(crate) fn drop_table_block(&mut self, name: &str) -> DocumentResult<()> {
        let ours = name
            .get(..TABLE_BLOCK.len())
            .is_some_and(|head| head.eq_ignore_ascii_case(TABLE_BLOCK));
        if ours && !self.drawn_by_another(Handle::NULL, name) {
            self.touch_structure();
            self.remove_block(name)?;
        }
        Ok(())
    }

    /// Replaces table `id` with what it draws (EXPLODE): the lines and texts
    /// of its block, on its layer, ByBlock taking its own color, linetype
    /// and lineweight. Returns the parts' ids.
    pub fn explode_table(&mut self, id: EntityId) -> DocumentResult<Vec<EntityId>> {
        let whole = EntityType::Table(Box::new(self.table(id)?.clone()));
        let parts = self.table_parts(self.table(id)?, None);
        if parts.is_empty() {
            return Err(DocumentError::UnsupportedOperation(
                "the table has nothing to explode into".to_owned(),
            ));
        }
        let mut ids = Vec::with_capacity(parts.len());
        for part in parts {
            let part = crate::dimensions::exploded_part(part, &whole);
            ids.push(self.add_copy(part, Handle::NULL)?);
        }
        self.delete_entity(id)?;
        Ok(ids)
    }

    /// What `table` draws, each part where it is: its block's, or, for one
    /// stored with none, what the codec decomposes it into. `then` places
    /// the block that holds the table.
    fn table_parts(&self, table: &Table, then: Option<&Transform>) -> Vec<EntityType> {
        let (mut parts, placed) = match drawn_block(self.cad(), table) {
            Some(record) => (
                self.cad()
                    .entities_in_block(&record.name)
                    .cloned()
                    .collect(),
                placement(self.cad(), table, record),
            ),
            None => made_parts(self, table).unwrap_or_else(|| {
                (
                    EntityType::Table(Box::new(table.clone())).explode(),
                    Transform::identity(),
                )
            }),
        };
        let placed = then.map_or(placed, |t| placed.then(t));
        for part in &mut parts {
            part.apply_transform(&placed);
        }
        parts
    }

    /// Table `table`, in a block just exploded, as an entity of its own
    /// where `t` placed it: whole, or, stretched or tilted, which a table
    /// cannot be, the lines and texts it draws. Returns their ids.
    pub(crate) fn add_placed_table(
        &mut self,
        table: &Table,
        t: &Transform,
    ) -> DocumentResult<Vec<EntityId>> {
        let whole = EntityType::Table(Box::new(table.clone()));
        let flat = crate::ocs::plan_normal(table.normal.x, table.normal.y, table.normal.z);
        if let (Some((plan, raise)), Some(_)) = (plan_similarity(t), flat) {
            let id = self.add_copy(whole, Handle::NULL)?;
            self.own_table_copy(id)?;
            self.transform_table(id, plan)?;
            if raise != 0.0
                && let Some(EntityType::Table(table)) = self.cad_mut().get_entity_mut(handle(id))
            {
                table.insertion_point.z += raise * table.normal.z.signum();
            }
            return Ok(vec![id]);
        }
        let parts = self.table_parts(table, Some(t));
        parts
            .into_iter()
            .map(|part| {
                let part = crate::dimensions::exploded_part(part, &whole);
                self.add_copy(part, Handle::NULL)
            })
            .collect()
    }
}

#[cfg(test)]
#[path = "tables_tests.rs"]
mod tests;
