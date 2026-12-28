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
/// What it keeps: what a model unit is, for the scales alone.
const UNIT: &str = "scale_unit";
/// The units it may be, as INSUNITS says them: inches, feet, millimetres,
/// centimetres and metres.
const UNITS: [i16; 5] = [1, 2, 4, 5, 6];

/// The scales in use, 1 on the paper for so many in the model.
const METRIC: [f64; 18] = [
    1.0, 2.0, 5.0, 10.0, 20.0, 25.0, 50.0, 75.0, 100.0, 125.0, 200.0, 250.0, 500.0, 750.0, 1000.0,
    2000.0, 2500.0, 5000.0,
];
/// The same in an imperial drawing, as they are said there.
const IMPERIAL: [(&str, f64); 20] = [
    ("1:1", 1.0),
    ("6\" = 1'-0\"", 2.0),
    ("3\" = 1'-0\"", 4.0),
    ("1 1/2\" = 1'-0\"", 8.0),
    ("1\" = 1'-0\"", 12.0),
    ("3/4\" = 1'-0\"", 16.0),
    ("1/2\" = 1'-0\"", 24.0),
    ("3/8\" = 1'-0\"", 32.0),
    ("1/4\" = 1'-0\"", 48.0),
    ("3/16\" = 1'-0\"", 64.0),
    ("1/8\" = 1'-0\"", 96.0),
    ("3/32\" = 1'-0\"", 128.0),
    ("1/16\" = 1'-0\"", 192.0),
    ("1/32\" = 1'-0\"", 384.0),
    ("1\" = 40'", 480.0),
    ("1\" = 50'", 600.0),
    ("1\" = 60'", 720.0),
    ("1\" = 100'", 1200.0),
    ("1\" = 200'", 2400.0),
    ("1\" = 400'", 4800.0),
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
    /// How many millimetres a model unit is, for the scales: what the user
    /// said when asked, or what INSUNITS says; `None` when neither does.
    pub fn model_unit(&self) -> Option<f64> {
        let units = match self.scale_unit() {
            Some(said) => said,
            None => self.units().insertion_units,
        };
        (units != 0).then(|| {
            crate::light_glyph::metres_per_unit(units, self.cad().header.measurement) * 1000.0
        })
    }

    /// What a model unit is for the scales alone, as INSUNITS says units,
    /// when the user was asked; INSUNITS itself says otherwise, or nothing.
    pub fn scale_unit(&self) -> Option<i16> {
        let (_, pairs) = read_pairs(self.layouts_record()?.1)?;
        let (_, kept) = pairs.into_iter().find(|(name, _)| name == UNIT)?;
        kept.parse().ok().filter(|unit| UNITS.contains(unit))
    }

    /// Keeps in the drawing what a model unit is for the scales alone, or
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
        let handle = self.ensure_layouts_record();
        if let Some(ObjectType::XRecord(record)) = self.cad_mut().objects.get_mut(&handle) {
            let kept = keep_unknown(record, &[UNIT]);
            let said = unit.map(|unit| (UNIT.to_owned(), unit.to_string()));
            write_pairs(record, kept.into_iter().chain(said));
        }
        self.note_document();
        Ok(())
    }

    /// The scales in use, from the largest: the architectural ones when the
    /// model is in inches or feet.
    pub fn usual_scales(&self) -> Vec<UsualScale> {
        if self.imperial() {
            let said = |(name, reduction): &(&str, f64)| UsualScale {
                name: (*name).to_owned(),
                reduction: *reduction,
            };
            IMPERIAL.iter().map(said).collect()
        } else {
            let said = |&reduction: &f64| UsualScale {
                name: format!("1:{reduction}"),
                reduction,
            };
            METRIC.iter().map(said).collect()
        }
    }

    /// `reduction` as it is said: `1:50`; `≈1:98` when it is no round one;
    /// `5:1` when larger than life.
    pub fn scale_name(&self, reduction: f64) -> String {
        let usual = self.usual_scales();
        if let Some(scale) = usual.iter().find(|s| same(s.reduction, reduction)) {
            return scale.name.clone();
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
        let mut usual = self.usual_scales();
        let found = usual.iter().position(fits).unwrap_or(usual.len() - 1);
        Some(usual.swap_remove(found))
    }

    /// The reduction `text` says: 75 for `1:75`, `1/75`, `1=75` or `75`;
    /// `1/4"=1'` in feet and inches; and a number under 1 is how much of its
    /// size a length has on the paper, 50 for `0.02`. `None` when it says
    /// none.
    pub fn parse_scale(&self, text: &str) -> Option<f64> {
        let said: String = text.chars().filter(|c| !c.is_whitespace()).collect();
        let plain = said.trim_start_matches('≈');
        let without = |name: &str| name.chars().filter(|c| *c != ' ').collect::<String>();
        if let Some(usual) = self
            .usual_scales()
            .iter()
            .find(|s| without(&s.name) == plain)
        {
            return Some(usual.reduction);
        }
        let number = |text: &str| {
            let text = text.replace(',', ".");
            text.parse::<f64>()
                .ok()
                .or_else(|| parse_feet_inches(&text))
        };
        let reduction = if let Some((paper, model)) = plain.split_once('=') {
            number(model)? / number(paper)?
        } else if let Some((paper, model)) = plain.split_once([':', '/']) {
            number(model)? / number(paper)?
        } else {
            let said = number(plain)?;
            if said < 1.0 { said.recip() } else { said }
        };
        (reduction.is_finite() && reduction > 0.0).then_some(reduction)
    }

    /// Whether its scales are said, and its new sheets measured, in inches.
    pub(crate) fn imperial(&self) -> bool {
        let units = self.scale_unit().unwrap_or(self.units().insertion_units);
        match units {
            0 => self.cad().header.measurement == 0,
            units => matches!(units, 1 | 2),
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

/// Whether two scales are the same.
fn same(a: f64, b: f64) -> bool {
    (a - b).abs() <= SAME * a.abs().max(b.abs())
}

#[cfg(test)]
#[path = "scales_tests.rs"]
mod tests;
