//! What the rules of a table give its cells, drawn (ADR 0069 D13): the format
//! goes in a copy of the table, which the block is made from, and the bars,
//! the icons and the lines round the cells are parts of that block.

use acadrust::entities::{
    BoundaryEdge, BoundaryPath, Hatch, Line, LwPolyline, PolylineEdge, Solid, Table,
};
use acadrust::types::{Color, LineWeight, Vector2, Vector3};
use acadrust::{CadDocument, EntityType};

use crate::cell_text::{emphasize, put_result};
use crate::document::Document;
use crate::formula_value::{Look as Shown, Value};
use crate::table_block::{Look, generate, generate_with, looks, shows_block, undrawable};
use crate::table_designs::{over, tint};
use crate::table_format::{set_color, set_fill, show_numbers};
use crate::table_formulas::lifted;
use crate::table_rules::{IconSet, Rules};
use crate::table_rules_given::{AllGiven, Bar, Given, given};

const GOOD: [u8; 3] = [0x4B, 0xA8, 0x4B];
const FAIR: [u8; 3] = [0xE8, 0xA8, 0x00];
const BAD: [u8; 3] = [0xD8, 0x43, 0x4B];
const LEVEL: [u8; 3] = [0x4A, 0x90, 0xD0];
const NO_LEVEL: [u8; 3] = [0x9A, 0x9A, 0x9A];
const WHITE: [u8; 3] = [0xFF; 3];

/// How far a bar and an icon are from the lines of their cell, in heights of
/// its text, and at most in heights of the cell.
const APART: (f64, f64) = (0.2, 0.12);
/// How large an icon is, in heights of the text.
const ICON: f64 = 1.2;
/// How much lighter the end of a bar that fades is.
const FADED: f64 = 0.65;

fn rgb([r, g, b]: [u8; 3]) -> Color {
    Color::Rgb { r, g, b }
}

impl Document {
    /// The parts `table`, one of the drawing, is drawn by, with what its rules
    /// give; None when ours cannot draw it.
    pub(crate) fn ruled_parts(&self, table: &Table) -> Option<Vec<EntityType>> {
        let boxes = &|h| self.block_box(h);
        let rules = Rules::of(self.cad(), table.common.handle);
        if rules.0.is_empty() || undrawable(self.cad(), table).is_some() {
            return generate(self.cad(), table, boxes);
        }
        let mut dressed = lifted(self.cad(), table).into_owned();
        let laid = self.laid_now(table.common.handle.value());
        match given(self, &dressed, laid.as_ref(), &rules.0) {
            Ok((given, values)) => {
                dress(self.cad(), &mut dressed, &given, &values);
                generate_with(self.cad(), &dressed, boxes, &given)
            }
            // Its formulas name too many cells: it was made with others.
            Err(_) => generate(self.cad(), table, boxes),
        }
    }
}

/// Gives the cells of `table`, which hold `values`, the format `given` says.
fn dress(cad: &CadDocument, table: &mut Table, given: &AllGiven, values: &[Value]) {
    let faces: Vec<_> = {
        let looks = looks(cad, table);
        let styled = given
            .iter()
            .filter(|(_, g)| g.bold || g.italic || g.underline || g.strike);
        styled
            .map(|((row, column), _)| ((*row, *column), looks(*row, *column).face(cad)))
            .collect()
    };
    let wide = table.columns.len();
    for ((row, column), given) in given {
        let cell = &mut table.rows[*row].cells[*column];
        if let Some(format) = &given.number
            && let Value::Number(number, look) = &values[row * wide + column]
            && !matches!(look, Shown::Date | Shown::Moment)
        {
            show_numbers(cell, Some(format));
            put_result(cell, Some(*number), None);
        }
        if let Some(fill) = given.fill {
            set_fill(cell, Some(Some(rgb(fill))));
        }
        if let Some(text) = given.text.or(given.fill.map(over)) {
            set_color(cell, Some(rgb(text)));
        }
    }
    for ((row, column), face) in faces {
        let given = &given[&(row, column)];
        let cell = &mut table.rows[row].cells[column];
        if !shows_block(cell) {
            emphasize(cell, &face, |each| {
                each.bold |= given.bold;
                each.italic |= given.italic;
                each.underline |= given.underline;
                each.strike |= given.strike;
            });
        }
    }
}

/// How far a bar and an icon are from the lines of a cell so `tall`.
fn apart(look: &Look, tall: f64) -> f64 {
    (APART.0 * look.height).min(APART.1 * tall)
}

/// How large the icon of a cell so `tall` is.
fn icon_size(look: &Look, tall: f64) -> f64 {
    (ICON * look.height).min(tall - 2.0 * apart(look, tall))
}

/// Moves the text of a cell so `tall` with an icon, if it begins at the left,
/// past it.
pub(crate) fn make_room(given: &Given, look: &mut Look, tall: f64) {
    if given.icon.is_some() && look.alignment % 3 == 1 {
        let taken = 2.0 * apart(look, tall) + icon_size(look, tall);
        look.left = look.left.max(taken);
    }
}

/// A rectangle filled with `color`, from `x0` to `x1` and from `bottom` to
/// `top`.
pub(crate) fn filled(layer: &str, [x0, x1, top, bottom]: [f64; 4], color: Color) -> EntityType {
    let at = |x: f64, y: f64| Vector3::new(x, y, 0.0);
    // A SOLID's third and fourth corners are crossed.
    let mut solid = Solid::new(at(x0, top), at(x1, top), at(x0, bottom), at(x1, bottom));
    layer.clone_into(&mut solid.common.layer);
    solid.common.color = color;
    EntityType::Solid(solid)
}

/// The area inside `points`, each with how its side to the next bulges.
fn area(layer: &str, points: &[(Vector2, f64)], color: Color) -> Hatch {
    let mut edge = PolylineEdge::new(Vec::new(), true);
    for (point, bulge) in points {
        edge.add_vertex(*point, *bulge);
    }
    let mut path = BoundaryPath::external();
    path.add_edge(BoundaryEdge::Polyline(edge));
    let mut hatch = Hatch::solid();
    hatch.paths.push(path);
    layer.clone_into(&mut hatch.common.layer);
    hatch.common.color = color;
    hatch
}

fn line(layer: &str, from: [f64; 2], to: [f64; 2], color: Color) -> EntityType {
    let at = |[x, y]: [f64; 2]| Vector3::new(x, y, 0.0);
    let mut line = Line::from_points(at(from), at(to));
    layer.clone_into(&mut line.common.layer);
    line.common.color = color;
    line.common.line_weight = LineWeight::ByBlock;
    EntityType::Line(line)
}

/// What is drawn under the text of the cell `within`, with what is `given`
/// it: its bar and its icon.
pub(crate) fn under(layer: &str, given: &Given, look: &Look, within: [f64; 4]) -> Vec<EntityType> {
    let mut parts = Vec::new();
    let [x0, x1, top, bottom] = within;
    let apart = apart(look, top - bottom);
    if let Some(bar) = &given.bar {
        let room = [x0 + apart, x1 - apart, top - apart, bottom + apart];
        draw_bar(layer, bar, room, [top, bottom], &mut parts);
    }
    if let Some((set, at)) = given.icon {
        let size = icon_size(look, top - bottom);
        let foot = (top + bottom - size) / 2.0;
        draw_icon(layer, (set, at), [x0 + apart, foot], size, &mut parts);
    }
    parts
}

fn draw_bar(
    layer: &str,
    bar: &Bar,
    [x0, x1, top, bottom]: [f64; 4],
    [over, under]: [f64; 2],
    parts: &mut Vec<EntityType>,
) {
    let at = |far: f64| x0 + (x1 - x0) * far;
    let (from, to) = (at(bar.from), at(bar.to));
    if x1 <= x0 || top <= bottom {
        return;
    }
    if bar.to - bar.from > 1e-6 {
        if bar.solid {
            parts.push(filled(layer, [from, to, top, bottom], rgb(bar.color)));
        } else {
            let corners = [(from, bottom), (to, bottom), (to, top), (from, top)];
            let corners = corners.map(|(x, y)| (Vector2::new(x, y), 0.0));
            let mut hatch = area(layer, &corners, rgb(bar.color));
            let own = &mut hatch.gradient_color;
            own.enabled = true;
            // From the axis on.
            own.angle = if bar.negative {
                std::f64::consts::PI
            } else {
                0.0
            };
            "LINEAR".clone_into(&mut own.name);
            own.add_color(0.0, rgb(bar.color));
            own.add_color(1.0, rgb(tint(bar.color, FADED)));
            parts.push(EntityType::Hatch(Box::new(hatch)));
        }
    }
    if let Some(axis) = bar.axis {
        let x = at(axis);
        parts.push(line(layer, [x, under], [x, over], Color::ByBlock));
    }
}

/// The lines round the cell `within`.
pub(crate) fn outline(layer: &str, color: [u8; 3], within: [f64; 4]) -> [EntityType; 4] {
    let [x0, x1, top, bottom] = within;
    let corners = [[x0, top], [x1, top], [x1, bottom], [x0, bottom]];
    [0, 1, 2, 3].map(|at| line(layer, corners[at], corners[(at + 1) % 4], rgb(color)))
}

/// An arrow up in a box of 16, as those of [`FLAG`].
const ARROW: [[f64; 2]; 7] = [
    [8.0, 14.5],
    [14.0, 8.0],
    [10.3, 8.0],
    [10.3, 1.5],
    [5.7, 1.5],
    [5.7, 8.0],
    [2.0, 8.0],
];
const FLAG: [[f64; 2]; 9] = [
    [3.0, 14.5],
    [4.5, 14.5],
    [4.5, 13.5],
    [14.0, 13.5],
    [11.0, 10.0],
    [14.0, 6.5],
    [4.5, 6.5],
    [4.5, 1.5],
    [3.0, 1.5],
];

/// Draws icon `at` of `set` as large as `size`, its first corner at `from`.
fn draw_icon(
    layer: &str,
    (set, at): (IconSet, usize),
    from: [f64; 2],
    size: f64,
    parts: &mut Vec<EntityType>,
) {
    let place =
        |[x, y]: [f64; 2]| Vector2::new(from[0] + x * size / 16.0, from[1] + y * size / 16.0);
    let shape = |points: &[[f64; 2]], color: [u8; 3]| {
        let points: Vec<_> = points.iter().map(|point| (place(*point), 0.0)).collect();
        EntityType::Hatch(Box::new(area(layer, &points, rgb(color))))
    };
    let arrow = |quarters: f64, color: [u8; 3]| {
        // Turned to the right about its middle.
        let (sin, cos) = (-quarters * std::f64::consts::FRAC_PI_2).sin_cos();
        let turned = ARROW.map(|[x, y]| {
            let (x, y) = (x - 8.0, y - 8.0);
            [8.0 + x * cos - y * sin, 8.0 + x * sin + y * cos]
        });
        shape(&turned, color)
    };
    let dot = |color: [u8; 3]| {
        let ends = [[14.5, 8.0], [1.5, 8.0]].map(|point| (place(point), 1.0));
        EntityType::Hatch(Box::new(area(layer, &ends, rgb(color))))
    };
    let three = [GOOD, FAIR, BAD];
    match set {
        IconSet::Arrows3 => parts.push(arrow(at as f64, three[at])),
        IconSet::Arrows4 => {
            let turns = [0.0, 0.5, 1.5, 2.0];
            parts.push(arrow(turns[at], [GOOD, FAIR, FAIR, BAD][at]));
        }
        IconSet::Arrows5 => {
            let color = [GOOD, FAIR, FAIR, FAIR, BAD][at];
            parts.push(arrow(at as f64 / 2.0, color));
        }
        IconSet::Lights => parts.push(dot(three[at])),
        IconSet::Flags => parts.push(shape(&FLAG, three[at])),
        IconSet::Symbols => {
            parts.push(dot(three[at]));
            let strokes: &[&[[f64; 2]]] = match at {
                0 => &[&[[5.0, 7.8], [7.2, 5.5], [11.0, 10.0]]],
                1 => &[&[[8.0, 11.8], [8.0, 7.2]], &[[8.0, 5.2], [8.0, 4.0]]],
                _ => &[&[[5.6, 10.4], [10.4, 5.6]], &[[10.4, 10.4], [5.6, 5.6]]],
            };
            for stroke in strokes {
                let mut mark = LwPolyline::new();
                for point in *stroke {
                    mark.add_point(place(*point));
                }
                mark.constant_width = 1.5 * size / 16.0;
                layer.clone_into(&mut mark.common.layer);
                mark.common.color = rgb(WHITE);
                parts.push(EntityType::LwPolyline(mark));
            }
        }
        IconSet::Ratings => {
            // As many bars as the value is high, or none.
            let full = 4 - at;
            for bar in 0..4 {
                let left = 1.0 + 3.7 * bar as f64;
                let high = 3.5 + 3.0 * bar as f64;
                let color = if bar < full { LEVEL } else { NO_LEVEL };
                let (a, b) = (place([left, 1.5]), place([left + 2.8, 1.5 + high]));
                parts.push(filled(layer, [a.x, b.x, b.y, a.y], rgb(color)));
            }
        }
    }
}

#[cfg(test)]
#[path = "table_rules_draw_tests.rs"]
mod tests;
