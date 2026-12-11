//! Tiled viewports (ADR 0052): model space split into viewports, as
//! AutoCAD keeps them, every one an `*Active` entry of the VPORT table with
//! its corners on the unit square (0, 0 bottom left), its own view, grid
//! and snap. The first is the current one.
//!
//! None of this is an edit, as the kept view is not (ADR 0030 D2): no
//! change is recorded, so it makes no undo step, and undoing an edit
//! leaves the viewports as they are.

use acadrust::tables::VPort;
use acadrust::types::Vector2;

use crate::document::Document;
use crate::error::{DocumentError, DocumentResult};

/// The name every tiled viewport has in the VPORT table.
const ACTIVE: &str = "*Active";
/// How far apart two corners may be and still meet, on the unit square.
const NEAR: f64 = 1e-6;

/// A tiled viewport: its identity (the entry's handle) and where it is on
/// model space's unit square, lower left and upper right, Y up.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct TiledViewport {
    /// The viewport's identity, its entry's handle.
    pub id: u64,
    /// Its lower left corner, from (0, 0) to (1, 1).
    pub lower_left: (f64, f64),
    /// Its upper right corner.
    pub upper_right: (f64, f64),
}

impl TiledViewport {
    fn area(&self) -> f64 {
        (self.upper_right.0 - self.lower_left.0) * (self.upper_right.1 - self.lower_left.1)
    }
}

/// AutoCAD's twelve viewport layouts, in its order (ADR 0052 D3).
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum ViewportLayout {
    /// One viewport.
    Single,
    /// Two side by side.
    TwoVertical,
    /// Two, one above the other.
    TwoHorizontal,
    /// Two on the left, one large on the right.
    ThreeRight,
    /// One large on the left, two on the right.
    ThreeLeft,
    /// One wide above, two below.
    ThreeAbove,
    /// Two above, one wide below.
    ThreeBelow,
    /// Three side by side.
    ThreeVertical,
    /// Three one above another.
    ThreeHorizontal,
    /// Four equal ones.
    FourEqual,
    /// Three small on the left, one large on the right.
    FourRight,
    /// One large on the left, three small on the right.
    FourLeft,
}

impl ViewportLayout {
    /// Every layout, in AutoCAD's order.
    pub const ALL: [ViewportLayout; 12] = [
        ViewportLayout::Single,
        ViewportLayout::TwoVertical,
        ViewportLayout::TwoHorizontal,
        ViewportLayout::ThreeRight,
        ViewportLayout::ThreeLeft,
        ViewportLayout::ThreeAbove,
        ViewportLayout::ThreeBelow,
        ViewportLayout::ThreeVertical,
        ViewportLayout::ThreeHorizontal,
        ViewportLayout::FourEqual,
        ViewportLayout::FourRight,
        ViewportLayout::FourLeft,
    ];

    /// Its name, as the Python API takes it.
    pub fn name(self) -> &'static str {
        match self {
            ViewportLayout::Single => "single",
            ViewportLayout::TwoVertical => "two-vertical",
            ViewportLayout::TwoHorizontal => "two-horizontal",
            ViewportLayout::ThreeRight => "three-right",
            ViewportLayout::ThreeLeft => "three-left",
            ViewportLayout::ThreeAbove => "three-above",
            ViewportLayout::ThreeBelow => "three-below",
            ViewportLayout::ThreeVertical => "three-vertical",
            ViewportLayout::ThreeHorizontal => "three-horizontal",
            ViewportLayout::FourEqual => "four-equal",
            ViewportLayout::FourRight => "four-right",
            ViewportLayout::FourLeft => "four-left",
        }
    }

    /// The layout of `name`.
    pub fn from_name(name: &str) -> Option<ViewportLayout> {
        ViewportLayout::ALL.into_iter().find(|l| l.name() == name)
    }

    /// Its viewports on the unit square, `[x0, y0, x1, y1]`, Y up, read
    /// left to right and top to bottom.
    pub fn tiles(self) -> Vec<[f64; 4]> {
        const T: f64 = 1.0 / 3.0;
        const TT: f64 = 2.0 / 3.0;
        match self {
            ViewportLayout::Single => vec![[0.0, 0.0, 1.0, 1.0]],
            ViewportLayout::TwoVertical => vec![[0.0, 0.0, 0.5, 1.0], [0.5, 0.0, 1.0, 1.0]],
            ViewportLayout::TwoHorizontal => vec![[0.0, 0.5, 1.0, 1.0], [0.0, 0.0, 1.0, 0.5]],
            ViewportLayout::ThreeRight => vec![
                [0.0, 0.5, 0.5, 1.0],
                [0.0, 0.0, 0.5, 0.5],
                [0.5, 0.0, 1.0, 1.0],
            ],
            ViewportLayout::ThreeLeft => vec![
                [0.0, 0.0, 0.5, 1.0],
                [0.5, 0.5, 1.0, 1.0],
                [0.5, 0.0, 1.0, 0.5],
            ],
            ViewportLayout::ThreeAbove => vec![
                [0.0, 0.5, 1.0, 1.0],
                [0.0, 0.0, 0.5, 0.5],
                [0.5, 0.0, 1.0, 0.5],
            ],
            ViewportLayout::ThreeBelow => vec![
                [0.0, 0.5, 0.5, 1.0],
                [0.5, 0.5, 1.0, 1.0],
                [0.0, 0.0, 1.0, 0.5],
            ],
            ViewportLayout::ThreeVertical => {
                vec![[0.0, 0.0, T, 1.0], [T, 0.0, TT, 1.0], [TT, 0.0, 1.0, 1.0]]
            }
            ViewportLayout::ThreeHorizontal => {
                vec![[0.0, TT, 1.0, 1.0], [0.0, T, 1.0, TT], [0.0, 0.0, 1.0, T]]
            }
            ViewportLayout::FourEqual => vec![
                [0.0, 0.5, 0.5, 1.0],
                [0.5, 0.5, 1.0, 1.0],
                [0.0, 0.0, 0.5, 0.5],
                [0.5, 0.0, 1.0, 0.5],
            ],
            ViewportLayout::FourRight => vec![
                [0.0, TT, T, 1.0],
                [0.0, T, T, TT],
                [0.0, 0.0, T, T],
                [T, 0.0, 1.0, 1.0],
            ],
            ViewportLayout::FourLeft => vec![
                [0.0, 0.0, TT, 1.0],
                [TT, TT, 1.0, 1.0],
                [TT, T, 1.0, TT],
                [TT, 0.0, 1.0, T],
            ],
        }
    }
}

impl Document {
    /// The tiled viewports, the current one first; one filling model space
    /// when the drawing's do not tile it (ADR 0052 D1); none without a
    /// `*Active` entry.
    pub fn tiled_viewports(&self) -> Vec<TiledViewport> {
        let all: Vec<TiledViewport> = self.active_entries().map(tile_of).collect();
        if tiles_the_square(&all) {
            return all;
        }
        all.first()
            .map(|first| TiledViewport {
                lower_left: (0.0, 0.0),
                upper_right: (1.0, 1.0),
                ..*first
            })
            .into_iter()
            .collect()
    }

    /// The current viewport's identity, if the drawing has one.
    pub fn current_viewport(&self) -> Option<u64> {
        self.tiled_viewports().first().map(|v| v.id)
    }

    /// Makes `viewport` the current one, written first. Not an edit.
    pub fn set_current_viewport(&mut self, viewport: u64) -> DocumentResult<()> {
        let mut shown = self.shown_entries();
        let at = shown
            .iter()
            .position(|v| v.handle.value() == viewport)
            .ok_or(DocumentError::ViewportNotFound(viewport))?;
        if at > 0 {
            let current = shown.remove(at);
            shown.insert(0, current);
            self.put_active(shown);
        }
        Ok(())
    }

    /// Applies `layout` to the whole of model space, every viewport
    /// replaced, or within the viewport `within`, which it divides (ADR
    /// 0052 D3). Every new viewport takes the view, grid and snap of the
    /// viewport divided, or of the current one; the largest becomes current,
    /// the first among equals, and keeps that viewport's identity. Single
    /// keeps the current viewport alone, filling model space. Returns the
    /// viewports, the current first. Not an edit.
    pub fn apply_viewport_layout(
        &mut self,
        layout: ViewportLayout,
        within: Option<u64>,
    ) -> DocumentResult<Vec<TiledViewport>> {
        let shown = self.shown_entries();
        let Some(current) = shown.first().cloned() else {
            return Err(DocumentError::UnsupportedOperation(
                "the drawing has no viewport".to_owned(),
            ));
        };
        if layout == ViewportLayout::Single {
            self.put_active(vec![placed(current, [0.0, 0.0, 1.0, 1.0])]);
            return Ok(self.tiled_viewports());
        }
        let (base, area, mut kept) = match within {
            None => (current, [0.0, 0.0, 1.0, 1.0], Vec::new()),
            Some(id) => {
                let at = shown
                    .iter()
                    .position(|v| v.handle.value() == id)
                    .ok_or(DocumentError::ViewportNotFound(id))?;
                let base = shown[at].clone();
                let tile = tile_of(&base);
                let area = [
                    tile.lower_left.0,
                    tile.lower_left.1,
                    tile.upper_right.0,
                    tile.upper_right.1,
                ];
                let mut kept = shown;
                kept.remove(at);
                (base, area, kept)
            }
        };
        let tiles = layout.tiles();
        let size = |t: &[f64; 4]| (t[2] - t[0]) * (t[3] - t[1]);
        let largest = (0..tiles.len()).fold(0, |best, i| {
            if size(&tiles[i]) > size(&tiles[best]) + NEAR {
                i
            } else {
                best
            }
        });
        let mut made = Vec::with_capacity(tiles.len());
        for (i, tile) in tiles.iter().enumerate() {
            let mut entry = base.clone();
            if i != largest {
                entry.handle = self.cad_mut().allocate_handle();
            }
            made.push(placed(entry, within_area(area, *tile)));
        }
        let current = made.remove(largest);
        let mut order = vec![current];
        order.append(&mut made);
        order.append(&mut kept);
        self.put_active(order);
        Ok(self.tiled_viewports())
    }

    /// Joins `other` to `dominant` (ADR 0052 D3): one viewport where both
    /// were, with the dominant's view, grid and snap; refused unless they
    /// share a whole side. The current viewport stays current, the
    /// dominant if it was `other`. Not an edit.
    pub fn join_viewports(&mut self, dominant: u64, other: u64) -> DocumentResult<()> {
        let mut shown = self.shown_entries();
        let find = |id: u64| shown.iter().position(|v| v.handle.value() == id);
        let a = find(dominant).ok_or(DocumentError::ViewportNotFound(dominant))?;
        let b = find(other).ok_or(DocumentError::ViewportNotFound(other))?;
        let (ta, tb) = (tile_of(&shown[a]), tile_of(&shown[b]));
        let low = (
            ta.lower_left.0.min(tb.lower_left.0),
            ta.lower_left.1.min(tb.lower_left.1),
        );
        let high = (
            ta.upper_right.0.max(tb.upper_right.0),
            ta.upper_right.1.max(tb.upper_right.1),
        );
        let union = (high.0 - low.0) * (high.1 - low.1);
        if a == b || (union - ta.area() - tb.area()).abs() > NEAR {
            return Err(DocumentError::UnsupportedOperation(
                "the viewports to join must share a whole side".to_owned(),
            ));
        }
        let joined = placed(shown[a].clone(), [low.0, low.1, high.0, high.1]);
        shown[a] = joined;
        if b == 0 {
            // The current one was joined into the dominant: it is current.
            let dominant = shown.remove(a);
            shown[0] = dominant;
        } else {
            shown.remove(b);
        }
        self.put_active(shown);
        Ok(())
    }

    /// The tiled viewport `viewport`'s entry, among those shown.
    pub(crate) fn tiled_entry(&self, viewport: u64) -> Option<&VPort> {
        let shown = self.tiled_viewports();
        if !shown.iter().any(|v| v.id == viewport) {
            return None;
        }
        self.active_entries().find(|v| v.handle.value() == viewport)
    }

    /// The tiled viewport `viewport`'s entry, to change it.
    pub(crate) fn tiled_entry_mut(&mut self, viewport: u64) -> Option<&mut VPort> {
        if !self.tiled_viewports().iter().any(|v| v.id == viewport) {
            return None;
        }
        self.cad_mut()
            .vports
            .iter_mut()
            .find(|v| v.name.eq_ignore_ascii_case(ACTIVE) && v.handle.value() == viewport)
    }

    fn active_entries(&self) -> impl Iterator<Item = &VPort> {
        self.cad()
            .vports
            .iter()
            .filter(|v| v.name.eq_ignore_ascii_case(ACTIVE))
    }

    /// The entries of the viewports shown, in order, each where it shows.
    fn shown_entries(&self) -> Vec<VPort> {
        self.tiled_viewports()
            .iter()
            .filter_map(|tile| {
                self.active_entries()
                    .find(|v| v.handle == acadrust::types::Handle::new(tile.id))
                    .map(|v| {
                        placed(
                            v.clone(),
                            [
                                tile.lower_left.0,
                                tile.lower_left.1,
                                tile.upper_right.0,
                                tile.upper_right.1,
                            ],
                        )
                    })
            })
            .collect()
    }

    /// Writes `active` as the table's `*Active` entries, in that order,
    /// the first the current; the table's other entries are kept.
    fn put_active(&mut self, active: Vec<VPort>) {
        let vports = &mut self.cad_mut().vports;
        let others: Vec<VPort> = vports
            .iter()
            .filter(|v| !v.name.eq_ignore_ascii_case(ACTIVE))
            .cloned()
            .collect();
        vports.clear();
        for entry in active.into_iter().chain(others) {
            vports.add_allow_duplicate(entry);
        }
    }
}

fn tile_of(v: &VPort) -> TiledViewport {
    TiledViewport {
        id: v.handle.value(),
        lower_left: (v.lower_left.x, v.lower_left.y),
        upper_right: (v.upper_right.x, v.upper_right.y),
    }
}

fn placed(mut entry: VPort, tile: [f64; 4]) -> VPort {
    entry.lower_left = Vector2::new(tile[0], tile[1]);
    entry.upper_right = Vector2::new(tile[2], tile[3]);
    entry
}

/// `tile`, on the unit square, placed in `area` instead.
fn within_area(area: [f64; 4], tile: [f64; 4]) -> [f64; 4] {
    let (w, h) = (area[2] - area[0], area[3] - area[1]);
    [
        area[0] + tile[0] * w,
        area[1] + tile[1] * h,
        area[0] + tile[2] * w,
        area[1] + tile[3] * h,
    ]
}

/// Whether `tiles` cover the unit square once: each inside it, none
/// overlapping another, all of it covered.
fn tiles_the_square(tiles: &[TiledViewport]) -> bool {
    if tiles.is_empty() {
        return false;
    }
    let inside = tiles.iter().all(|t| {
        let (l, u) = (t.lower_left, t.upper_right);
        l.0 >= -NEAR
            && l.1 >= -NEAR
            && u.0 <= 1.0 + NEAR
            && u.1 <= 1.0 + NEAR
            && u.0 - l.0 > NEAR
            && u.1 - l.1 > NEAR
    });
    let overlap = |a: &TiledViewport, b: &TiledViewport| {
        let w = a.upper_right.0.min(b.upper_right.0) - a.lower_left.0.max(b.lower_left.0);
        let h = a.upper_right.1.min(b.upper_right.1) - a.lower_left.1.max(b.lower_left.1);
        w > NEAR && h > NEAR
    };
    let apart = tiles
        .iter()
        .enumerate()
        .all(|(i, a)| tiles[i + 1..].iter().all(|b| !overlap(a, b)));
    let covered = (tiles.iter().map(TiledViewport::area).sum::<f64>() - 1.0).abs() <= NEAR;
    inside && apart && covered
}

#[cfg(test)]
#[path = "tiled_viewports_tests.rs"]
mod tests;
