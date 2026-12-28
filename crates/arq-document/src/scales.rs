//! The scales of a layout's viewports, said as architects say them: 1:100,
//! from the paper's unit and the model's (ADR 0072 D5).

use acadrust::Handle;
use acadrust::objects::{ObjectType, XRecord};

use crate::block_data::{keep_unknown, read_pairs, write_pairs};
use crate::document::Document;
use crate::error::{DocumentError, DocumentResult};
use crate::units_text::parse_feet_inches;

/// The key of our record in the drawing's root dictionary.
const RECORD: &str = "ARQSTUDIOCAD_LAYOUTS";
/// What it keeps: what a model unit is, as the user said it.
const UNIT: &str = "scale_unit";
/// The units it may be, as INSUNITS says them: inches, feet, millimetres,
/// centimetres and metres.
const UNITS: [i16; 5] = [1, 2, 4, 5, 6];

/// The scales a view of the model takes by itself, 1 on the paper for so
/// many in the model: those a plan is drawn at.
const PLANS: [f64; 18] = [
    1.0, 2.0, 5.0, 10.0, 20.0, 25.0, 50.0, 75.0, 100.0, 125.0, 200.0, 250.0, 500.0, 750.0, 1000.0,
    2000.0, 2500.0, 5000.0,
];
/// How much a scale may differ from a usual one, relative to it, and be it.
const SAME: f64 = 1e-6;

/// A scale: how it is said, and how many lengths of the model one of the
/// paper is.
#[derive(Clone, Debug, PartialEq)]
pub struct UsualScale {
    /// `1:50`, or `1/4" = 1'-0"`.
    pub name: String,
    /// 50 for 1:50.
    pub reduction: f64,
}

impl Document {
    /// What the user said a model unit is (`model_unit`), as INSUNITS says units,
    /// when the user was asked; INSUNITS itself says otherwise, or nothing.
    pub fn scale_unit(&self) -> Option<i16> {
        let kept = self.kept_said(UNIT)?;
        kept.parse().ok().filter(|unit| UNITS.contains(unit))
    }

    /// Keeps in the drawing what a model unit is, whatever INSUNITS says, or
    /// that INSUNITS says it (`None`). An edit; refused for any unit but
    /// inches, feet, millimetres, centimetres and metres.
    pub fn set_scale_unit(&mut self, unit: Option<i16>) -> DocumentResult<()> {
        if unit.is_some_and(|unit| !UNITS.contains(&unit)) {
            return Err(DocumentError::UnsupportedOperation(
                "no such unit for the scales".to_owned(),
            ));
        }
        if unit == self.scale_unit() {
            return Ok(());
        }
        self.touch_structure();
        self.keep_said(&[(UNIT, unit.map(|unit| unit.to_string()))]);
        self.note_document();
        self.measure_scales_again();
        Ok(())
    }

    /// The scales offered, from the largest: those of the drawing's list
    /// (`scale_list`), each once.
    pub fn usual_scales(&self) -> Vec<UsualScale> {
        let said = |(name, reduction)| UsualScale { name, reduction };
        self.offered_scales().into_iter().map(said).collect()
    }

    /// `reduction` as it is said: `1:50`; `≈1:98` when it is no round one;
    /// `5:1` when larger than life.
    pub fn scale_name(&self, reduction: f64) -> String {
        if let Some(name) = self.architectural(reduction) {
            return name.to_owned();
        }
        let (a, larger) = if reduction >= 1.0 {
            (reduction, false)
        } else {
            (1.0 / reduction, true)
        };
        // Three figures say it, or a decimal, unless it is longer.
        let places = 10f64.powi((2 - a.log10().floor() as i32).max(0));
        let to = |places: f64| (a * places).round() / places;
        let (about, shown) = match [places, 10.0].map(to).into_iter().find(|s| same(*s, a)) {
            Some(exact) => ("", exact),
            None => ("≈", to(places)),
        };
        if larger {
            format!("{about}{shown}:1")
        } else {
            format!("{about}1:{shown}")
        }
    }

    /// The largest scale in use at which `size` of the model, in its units,
    /// fits in `room` of a paper whose unit is `unit` millimetres; the
    /// smallest when none does, and `None` with no units.
    pub fn usual_scale_for(
        &self,
        size: (f64, f64),
        room: (f64, f64),
        unit: f64,
    ) -> Option<UsualScale> {
        let model = self.model_unit()?;
        let fits = |s: &UsualScale| {
            let on_paper = |length: f64| length * model / (s.reduction * unit);
            on_paper(size.0) <= room.0 * (1.0 + SAME) && on_paper(size.1) <= room.1 * (1.0 + SAME)
        };
        let mut usual: Vec<UsualScale> = if self.imperial() {
            crate::scale_list::architectural_scales().collect()
        } else {
            let plan = |&reduction: &f64| UsualScale {
                name: self.scale_name(reduction),
                reduction,
            };
            PLANS.iter().map(plan).collect()
        };
        let found = usual.iter().position(fits).unwrap_or(usual.len() - 1);
        Some(usual.swap_remove(found))
    }

    /// The reduction `text` says: 75 for `1:75`, `1/75`, `1=75` or `75`;
    /// `1/4"=1'` in feet and inches; and a number under 1 is how much of its
    /// size a length has on the paper, 50 for `0.02`. `None` when it says
    /// none.
    pub fn parse_scale(&self, text: &str) -> Option<f64> {
        let said = close_up(text);
        let plain = said.trim_start_matches('≈');
        let reduction = if let Some((paper, model)) = sides(plain) {
            model / paper
        } else if let Some((paper, model)) = plain.split_once('/') {
            number(model)? / number(paper)?
        } else {
            let said = number(plain)?;
            if said < 1.0 { said.recip() } else { said }
        };
        (reduction.is_finite() && reduction > 0.0).then_some(reduction)
    }

    /// What our record of the layouts says of `key`.
    pub(crate) fn kept_said(&self, key: &str) -> Option<String> {
        let (_, pairs) = read_pairs(self.layouts_record()?.1)?;
        pairs
            .into_iter()
            .find_map(|(name, said)| (name == key).then_some(said))
    }

    /// Has our record say each of `said`, or nothing of it.
    pub(crate) fn keep_said(&mut self, said: &[(&str, Option<String>)]) {
        let handle = self.ensure_layouts_record();
        if let Some(ObjectType::XRecord(record)) = self.cad_mut().objects.get_mut(&handle) {
            let keys: Vec<&str> = said.iter().map(|(key, _)| *key).collect();
            let kept = keep_unknown(record, &keys);
            let now = said
                .iter()
                .filter_map(|(key, said)| Some(((*key).to_owned(), said.clone()?)));
            write_pairs(record, kept.into_iter().chain(now));
        }
    }

    /// Our record of the layouts, when the drawing has it.
    fn layouts_record(&self) -> Option<(Handle, &XRecord)> {
        let cad = self.cad();
        let Some(ObjectType::Dictionary(root)) =
            cad.objects.get(&cad.header.named_objects_dict_handle)
        else {
            return None;
        };
        let handle = root.get(RECORD)?;
        match cad.objects.get(&handle) {
            Some(ObjectType::XRecord(record)) => Some((handle, record)),
            _ => None,
        }
    }

    fn ensure_layouts_record(&mut self) -> Handle {
        if let Some((found, _)) = self.layouts_record() {
            return found;
        }
        let cad = self.cad_mut();
        let root = cad.header.named_objects_dict_handle;
        let handle = cad.allocate_handle();
        let mut record = XRecord::named(RECORD);
        record.handle = handle;
        record.owner = root;
        cad.objects.insert(handle, ObjectType::XRecord(record));
        if let Some(ObjectType::Dictionary(d)) = cad.objects.get_mut(&root) {
            d.entries.retain(|(k, _)| !k.eq_ignore_ascii_case(RECORD));
            d.add_entry(RECORD, handle);
        }
        handle
    }
}

/// `text` without spaces; one between two figures parts a whole number from
/// its fraction, `1 1/2"`, and is written as both programs do, `1-1/2"`.
fn close_up(text: &str) -> String {
    let mut closed = String::new();
    let mut parts = text.split_whitespace().peekable();
    while let Some(part) = parts.next() {
        closed.push_str(part);
        let figure = |c: Option<char>| c.is_some_and(|c| c.is_ascii_digit());
        let next = parts.peek();
        if figure(part.chars().last())
            && next.is_some_and(|next| figure(next.chars().next()) && next.contains('/'))
        {
            closed.push('-');
        }
    }
    closed
}

/// A length typed: a number, or feet and inches, in inches.
fn number(text: &str) -> Option<f64> {
    let text = text.replace(',', ".");
    text.parse::<f64>()
        .ok()
        .or_else(|| parse_feet_inches(&text))
}

/// The two sides of a scale said by both: 1 and 50 for `1:50`, 0.25 and 12
/// for `1/4" = 1'-0"`; none for a text that says no scale so.
pub(crate) fn sides(text: &str) -> Option<(f64, f64)> {
    let text = close_up(text);
    let (paper, model) = text.split_once('=').or_else(|| text.split_once(':'))?;
    let (paper, model) = (number(paper)?, number(model)?);
    let good = |n: f64| n.is_finite() && n > 0.0;
    (good(paper) && good(model)).then_some((paper, model))
}

/// Whether two scales are the same.
pub(crate) fn same(a: f64, b: f64) -> bool {
    (a - b).abs() <= SAME * a.abs().max(b.abs())
}

#[cfg(test)]
#[path = "scales_tests.rs"]
mod tests;
