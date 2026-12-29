//! The drawing's list of scales, `ACAD_SCALELIST`, as AutoCAD and ProgeCAD
//! keep it: a name, so many units of paper, so many of the drawing. Here it
//! is configured by the drawing's unit (ADR 0073 D2): the paper's number is
//! how long a unit is, in millimetres or in inches, and the drawing's is the
//! scale's own, so that 1:100 is 1 = 100 in millimetres, 10 = 100 in
//! centimetres and 1000 = 100 in metres.
//!
//! A drawing of others may bring the usual scales configured for another
//! unit. Those nothing uses are shown, and kept when the list is next
//! written, for its own. When its annotations use them they are left alone,
//! and all of its list goes on measuring the paper as they do.

use std::cell::OnceCell;
use std::collections::{BTreeMap, HashMap};

use acadrust::Handle;
use acadrust::objects::{Dictionary, ObjectType, Scale};

use crate::document::Document;
use crate::error::{DocumentError, DocumentResult};
use crate::scales::{UsualScale, same, sides};
use crate::unit_length::{is_imperial, paper_of, unit_millimetres};

/// The list's key in the root dictionary.
const LIST: &str = "ACAD_SCALELIST";
/// Our keys in the record of the layouts: how the list was measured when it
/// was written here; and that the user has edited it, and it is all there is.
const MEASURE: &str = "scale_measure";
const EDITED: &str = "scale_edited";

/// The usual scales of a metric drawing: those ProgeCAD brings, those of a
/// plan it lacks, and the smaller ones of a site.
const METRIC: [&str; 28] = [
    "100:1", "10:1", "8:1", "4:1", "2:1", "1:1", "1:2", "1:4", "1:5", "1:8", "1:10", "1:16",
    "1:20", "1:25", "1:30", "1:40", "1:50", "1:75", "1:100", "1:125", "1:200", "1:250", "1:500",
    "1:750", "1:1000", "1:2000", "1:2500", "1:5000",
];
/// Those of an imperial one, written as both programs do.
const IMPERIAL: [&str; 22] = [
    "1:1",
    "6\" = 1'-0\"",
    "3\" = 1'-0\"",
    "1-1/2\" = 1'-0\"",
    "1\" = 1'-0\"",
    "3/4\" = 1'-0\"",
    "1/2\" = 1'-0\"",
    "3/8\" = 1'-0\"",
    "1/4\" = 1'-0\"",
    "3/16\" = 1'-0\"",
    "1/8\" = 1'-0\"",
    "3/32\" = 1'-0\"",
    "1/16\" = 1'-0\"",
    "1/32\" = 1'-0\"",
    "1\" = 40'",
    "1\" = 50'",
    "1\" = 60'",
    "1/64\" = 1'-0\"",
    "1\" = 100'",
    "1/128\" = 1'-0\"",
    "1\" = 200'",
    "1\" = 400'",
];

/// A scale of the drawing's list.
#[derive(Clone, Debug, PartialEq)]
pub struct ListedScale {
    /// The object that keeps it; none for one the drawing does not have yet.
    pub id: Option<u64>,
    /// Its name, as it is or will be kept.
    pub name: String,
    /// Units of the paper: millimetres, or inches in an imperial drawing.
    pub paper: f64,
    /// Units of the drawing they are.
    pub drawing: f64,
    /// What it really is: 100 for 1:100.
    pub reduction: f64,
    /// How many annotations have a look at it.
    pub annotations: usize,
    /// How many viewports show the model, or their annotations, at it.
    pub viewports: usize,
}

impl ListedScale {
    /// Whether anything of the drawing is at it.
    pub fn in_use(&self) -> bool {
        self.annotations + self.viewports > 0
    }

    /// The same, to be written.
    pub fn row(&self) -> ScaleRow {
        ScaleRow {
            id: self.id,
            name: self.name.clone(),
            paper: self.paper,
            drawing: self.drawing,
        }
    }
}

/// The drawing's list of scales.
#[derive(Clone, Debug, PartialEq)]
pub struct ScaleList {
    /// How many units of paper, millimetres or inches, one of the drawing
    /// is in its scales.
    pub measure: f64,
    /// Whether that is as long as the unit is. Not so in a drawing whose
    /// annotations were sized otherwise.
    pub configured: bool,
    /// From the largest to the smallest.
    pub scales: Vec<ListedScale>,
}

/// A scale as the user leaves it in the list.
#[derive(Clone, Debug, PartialEq)]
pub struct ScaleRow {
    /// The object it was; none for a new one.
    pub id: Option<u64>,
    /// Its name.
    pub name: String,
    /// Units of the paper.
    pub paper: f64,
    /// Units of the drawing.
    pub drawing: f64,
}

/// How the numbers of a list are to be read.
struct Reading {
    /// Units of paper in one of the drawing.
    measure: f64,
    /// As long as the unit is.
    unit: f64,
    /// What the usual scales may have been configured for.
    known: Vec<f64>,
    /// What it was measured with when it was written here.
    written: Option<f64>,
    /// Whether the user has edited it.
    edited: bool,
}

impl Reading {
    /// Whether it was written here for this very measure.
    fn exact(&self) -> bool {
        self.written.is_some_and(|w| same(w, self.measure))
    }

    /// The number of a scale of `name` configured for one of the units, 100
    /// for 1:100, and for how many units of paper it was.
    fn named(&self, name: &str, paper: f64, drawing: f64) -> Option<(f64, f64)> {
        let (a, b) = said_by(plain_name(name))?;
        let number = b / a;
        let measured = number * paper / drawing;
        let known = self.known.iter().find(|known| same(**known, measured))?;
        Some((number, *known))
    }
}

impl Document {
    /// The list of scales, configured by the unit the drawing is in: those
    /// it keeps, and the usual ones it lacks unless the user edited it.
    pub fn scale_list(&self) -> ScaleList {
        let kept = self.kept_scales();
        let annotations = self.annotation_scales();
        let reading = self.reading(&kept, || &annotations);
        let mut scales = self.read_scales(&kept, &reading, |id| {
            annotations.get(&id).copied().unwrap_or(0)
        });
        self.count_viewports(&mut scales);
        ScaleList {
            measure: reading.measure,
            configured: same(reading.measure, reading.unit),
            scales,
        }
    }

    /// The names and the numbers of the scales offered, from the largest:
    /// each number once, without those of the other system nobody chose.
    pub(crate) fn offered_scales(&self) -> Vec<(String, f64)> {
        let kept = self.kept_scales();
        // Counting them walks every object: only when a number needs it.
        let counted = OnceCell::new();
        let count = || counted.get_or_init(|| self.annotation_scales());
        let reading = self.reading(&kept, count);
        let users = |id| counted.get().and_then(|c| c.get(&id)).copied();
        let listed = self.read_scales(&kept, &reading, |id| users(id).unwrap_or(0));
        let mut offered: Vec<(String, f64)> = Vec::new();
        for scale in listed {
            let other = !reading.edited && self.of_other_system(&scale.name);
            if other || offered.iter().any(|o| same(o.1, scale.reduction)) {
                continue;
            }
            offered.push((self.scale_name(scale.reduction), scale.reduction));
        }
        offered
    }

    /// The usual scales, as a drawing in this one's unit has them.
    pub fn usual_scale_rows(&self) -> Vec<ScaleRow> {
        let measure = self.scale_list().measure;
        let row = |name: &&str| {
            let (paper, drawing) = self.configured(name, measure)?;
            Some(ScaleRow {
                id: None,
                name: (*name).to_owned(),
                paper,
                drawing,
            })
        };
        self.usual_names().iter().filter_map(row).collect()
    }

    /// The units of paper and of the drawing that make the scale `text`
    /// says, `1:30`, in this drawing; none when it says none.
    pub fn configure_scale(&self, text: &str) -> Option<(f64, f64)> {
        self.configured(text, self.scale_list().measure)
    }

    /// Leaves the list as `rows` say, all of it. Refused when a name or a
    /// number is missing or twice, or when one in use is changed or gone.
    pub fn set_scale_list(&mut self, rows: &[ScaleRow]) -> DocumentResult<()> {
        let refused = |why: String| Err(DocumentError::UnsupportedOperation(why));
        for (at, row) in rows.iter().enumerate() {
            let name = row.name.trim();
            let numbers = [row.paper, row.drawing];
            if name.is_empty() || !numbers.iter().all(|n| n.is_finite() && *n > 0.0) {
                return refused("a scale needs a name and two numbers above zero".to_owned());
            }
            let alike = |other: &ScaleRow| other.name.trim().eq_ignore_ascii_case(name);
            if rows[..at].iter().any(alike) {
                return refused(format!("there are two scales called {name}"));
            }
            if row.id.is_some() && rows[..at].iter().any(|other| other.id == row.id) {
                return refused(format!("the scale {name} is there twice"));
            }
        }
        let now = self.scale_list();
        if let Some(row) = rows
            .iter()
            .find(|row| row.id.is_some() && !now.scales.iter().any(|s| s.id == row.id))
        {
            return refused(format!("the drawing has no such scale: {}", row.name));
        }
        for scale in now.scales.iter().filter(|s| s.in_use()) {
            let stays = rows.iter().any(|row| {
                let same_scale = row.id == scale.id && row.name.trim() == scale.name;
                same_scale && same(row.paper, scale.paper) && same(row.drawing, scale.drawing)
            });
            if !stays {
                return refused(format!("the scale {} is in use", scale.name));
            }
        }
        // What is left out stays out; the usual ones back, it is as before.
        let edited = {
            let has = |usual: &UsualScale| {
                let real = |row: &ScaleRow| row.drawing / row.paper * now.measure;
                let of = |s: &ListedScale| s.id.is_some() && same(s.reduction, usual.reduction);
                rows.iter().any(|row| {
                    same(real(row), usual.reduction)
                        || now.scales.iter().any(|s| s.id == row.id && of(s))
                })
            };
            let usual = |name: &&str| {
                let (paper, drawing) = sides(name)?;
                let name = (*name).to_owned();
                let reduction = drawing / paper;
                Some(UsualScale { name, reduction })
            };
            let all = self.usual_names().iter().filter_map(usual);
            let chosen = |row: &ScaleRow| self.of_other_system(row.name.trim());
            !all.into_iter().all(|usual| has(&usual)) || rows.iter().any(chosen)
        };
        self.write_scales(rows, now.measure, edited);
        Ok(())
    }

    /// Has the scale 1:`reduction` in the list, for something that takes it:
    /// all the list is written, configured by the unit.
    pub(crate) fn enlist_scale(&mut self, reduction: f64) {
        self.enlist(reduction, |s| same(s.reduction, reduction));
    }

    /// Whether the list was written here, for the unit the drawing is in.
    pub(crate) fn scales_written(&self) -> bool {
        self.kept_said(MEASURE).is_some()
    }

    /// The same for the scale of so many units of the drawing for one of the
    /// paper, whatever one that is not so large is called.
    pub(crate) fn enlist_size(&mut self, size: f64) {
        let reduction = size * self.scale_measure();
        self.enlist(reduction, |s| same(s.drawing / s.paper, size));
    }

    fn enlist(&mut self, reduction: f64, is_it: impl Fn(&ListedScale) -> bool) {
        let now = self.scale_list();
        let has = now.scales.iter().any(is_it);
        let mut rows: Vec<ScaleRow> = now.scales.iter().map(ListedScale::row).collect();
        if !has {
            let said = self.scale_name(reduction);
            let name = said.trim_start_matches('≈');
            let taken = |name: &str| rows.iter().any(|row| row.name.eq_ignore_ascii_case(name));
            let free = (1..)
                .map(|n| match n {
                    1 => name.to_owned(),
                    n => format!("{name} ({n})"),
                })
                .find(|name| !taken(name));
            let (paper, drawing) = numbers(reduction, now.measure);
            rows.push(ScaleRow {
                id: None,
                name: free.unwrap_or_default(),
                paper,
                drawing,
            });
        }
        let edited = self.kept_said(EDITED).is_some();
        self.write_scales(&rows, now.measure, edited);
    }

    /// Writes the list for the unit the drawing is now in, when it was
    /// written here for another.
    pub(crate) fn measure_scales_again(&mut self) {
        let Some(written) = self.kept_said(MEASURE) else {
            return;
        };
        let now = self.scale_list();
        if written.parse::<f64>().is_ok_and(|w| same(w, now.measure)) {
            return;
        }
        let rows: Vec<ScaleRow> = now.scales.iter().map(ListedScale::row).collect();
        self.write_scales(&rows, now.measure, self.kept_said(EDITED).is_some());
    }

    /// What of this drawing's scales `written` does not have, or has
    /// otherwise.
    pub(crate) fn compare_scale_lists(&self, written: &Document, differences: &mut Vec<String>) {
        let theirs = written.kept_scales();
        for scale in self.kept_scales() {
            let whole = theirs.iter().any(|other| {
                other.handle == scale.handle
                    && other.name == scale.name
                    && same(other.paper_units, scale.paper_units)
                    && same(other.drawing_units, scale.drawing_units)
            });
            if !whole {
                differences.push(format!("the scale {} is not what it was", scale.name));
            }
        }
    }

    /// How many units of paper, millimetres or inches, one of the drawing is
    /// in its scales ([`ScaleList::measure`]).
    pub(crate) fn scale_measure(&self) -> f64 {
        let counted = OnceCell::new();
        let count = || counted.get_or_init(|| self.annotation_scales());
        self.reading(&self.kept_scales(), count).measure
    }

    /// The scales the drawing keeps, in its order.
    pub(crate) fn kept_scales(&self) -> Vec<&Scale> {
        let cad = self.cad();
        let Some(ObjectType::Dictionary(list)) =
            self.scale_dictionary().and_then(|h| cad.objects.get(&h))
        else {
            return Vec::new();
        };
        let scale = |(_, handle): &(String, Handle)| match cad.objects.get(handle) {
            Some(ObjectType::Scale(scale)) => Some(scale),
            _ => None,
        };
        list.entries
            .iter()
            .filter_map(scale)
            .filter(|s| crate::annotation::usable(s))
            .collect()
    }

    fn scale_dictionary(&self) -> Option<Handle> {
        let cad = self.cad();
        match cad.objects.get(&cad.header.named_objects_dict_handle) {
            Some(ObjectType::Dictionary(root)) => root.get(LIST),
            _ => None,
        }
    }

    /// How many annotations have a look at each scale.
    fn annotation_scales(&self) -> HashMap<u64, usize> {
        let cad = self.cad();
        let mut found = HashMap::new();
        let mut look = |leaf: Handle, scale: Handle| {
            if self.belongs_to_an_entity(leaf) {
                *found.entry(scale.value()).or_insert(0) += 1;
            }
        };
        for (handle, object) in &cad.objects {
            if let ObjectType::ObjectContextData(data) = object {
                look(*handle, data.scale);
            }
        }
        for (leaf, scale) in &cad.context_scales {
            if matches!(cad.objects.get(leaf), Some(ObjectType::Unknown { .. })) {
                look(*leaf, *scale);
            }
        }
        found
    }

    /// Whether what holds the look `leaf` is an object still drawn: an
    /// erased one may leave its looks behind.
    fn belongs_to_an_entity(&self, leaf: Handle) -> bool {
        let cad = self.cad();
        let mut at = leaf;
        for _ in 0..8 {
            match cad.object_owner(at) {
                Some(owner) if cad.objects.contains_key(&owner) => at = owner,
                Some(owner) => return cad.get_entity(owner).is_some(),
                None => return false,
            }
        }
        false
    }

    /// How the numbers of `kept` are read. `annotations` counts who uses
    /// each: asked only when one is not configured by the drawing's unit.
    fn reading<'a>(
        &self,
        kept: &[&Scale],
        annotations: impl Fn() -> &'a HashMap<u64, usize>,
    ) -> Reading {
        let unit = paper_of(self.millimetres_per_unit(), self.imperial());
        let written = self
            .kept_said(MEASURE)
            .and_then(|said| said.parse::<f64>().ok())
            .filter(|n| n.is_finite() && *n > 0.0);
        let mut reading = Reading {
            measure: unit,
            unit,
            known: match written {
                Some(written) => vec![unit, written],
                None => vec![unit, 1.0, 10.0, 1000.0, 12.0],
            },
            written,
            edited: self.kept_said(EDITED).is_some(),
        };
        let measured = |scale: &Scale| {
            let named = reading.named(&scale.name, scale.paper_units, scale.drawing_units);
            named.map(|(_, measured)| measured)
        };
        let foreign = |scale: &&&Scale| measured(scale).is_some_and(|m| !same(m, unit));
        if !kept.iter().any(|scale| foreign(&scale)) {
            return reading;
        }
        // The one most of its annotations were sized with.
        let annotations = annotations();
        let mut votes: BTreeMap<u64, usize> = BTreeMap::new();
        for scale in kept {
            let users = annotations.get(&scale.handle.value()).copied().unwrap_or(0);
            let real = scale.drawing_units / scale.paper_units * unit;
            let of = measured(scale).or_else(|| self.is_usual(real).then_some(unit));
            if let Some(of) = of.filter(|_| users > 0) {
                *votes.entry(of.to_bits()).or_insert(0) += users;
            }
        }
        let own = votes.get(&unit.to_bits()).copied().unwrap_or(0);
        let most = votes.into_iter().max_by_key(|(_, users)| *users);
        if let Some((most, _)) = most.filter(|(_, users)| *users > own) {
            reading.measure = f64::from_bits(most);
        }
        reading
    }

    /// `kept` as `reading` says, and the usual ones that are not there.
    fn read_scales(
        &self,
        kept: &[&Scale],
        reading: &Reading,
        users: impl Fn(u64) -> usize,
    ) -> Vec<ListedScale> {
        let mut scales: Vec<ListedScale> = Vec::new();
        for scale in kept {
            let id = scale.handle.value();
            let annotations = users(id);
            let mut listed = ListedScale {
                id: Some(id),
                name: scale.name.clone(),
                paper: scale.paper_units,
                drawing: scale.drawing_units,
                reduction: scale.drawing_units / scale.paper_units * reading.measure,
                annotations,
                viewports: 0,
            };
            let named = reading.named(&scale.name, scale.paper_units, scale.drawing_units);
            if let Some((number, measured)) = named
                && !same(measured, reading.measure)
                && (annotations > 0 || !reading.exact())
            {
                // Configured for another unit: its name says what it is.
                listed.reduction = number;
                if annotations == 0 {
                    // An architectural one keeps its inches on the paper.
                    let name = plain_name(&scale.name);
                    (listed.paper, listed.drawing) = self
                        .configured(name, reading.measure)
                        .unwrap_or_else(|| numbers(number, reading.measure));
                }
            } else if let Some(written) = reading.written
                && !reading.exact()
                && annotations == 0
            {
                // One of its own name, written when the unit was another.
                listed.reduction = scale.drawing_units / scale.paper_units * written;
                (listed.paper, listed.drawing) = numbers(listed.reduction, reading.measure);
            }
            scales.push(listed);
        }
        if !reading.edited {
            for name in self.usual_names() {
                let Some((a, b)) = sides(name) else { continue };
                let reduction = b / a;
                let there = |s: &ListedScale| {
                    s.name.eq_ignore_ascii_case(name)
                        || (same(s.reduction, reduction) && !self.of_other_system(&s.name))
                };
                if scales.iter().any(there) {
                    continue;
                }
                if let Some((paper, drawing)) = self.configured(name, reading.measure) {
                    scales.push(ListedScale {
                        id: None,
                        name: (*name).to_owned(),
                        paper,
                        drawing,
                        reduction,
                        annotations: 0,
                        viewports: 0,
                    });
                }
            }
        }
        scales.sort_by(|a, b| a.reduction.total_cmp(&b.reduction));
        scales
    }

    /// Counts the viewports at each scale: by what they show, and by the
    /// scale the file says their annotations take.
    fn count_viewports(&self, scales: &mut [ListedScale]) {
        for layout in self.layouts() {
            for viewport in self.layout_viewports(layout.id).into_iter().flatten() {
                let of = Handle::new(viewport.id);
                let said = self.cad().viewport_annotation_scale(of).map(|h| h.value());
                let shown = viewport.reduction;
                let at = |s: &ListedScale| shown.is_some_and(|r| same(r, s.reduction));
                // One is at a scale once, however many say the same.
                let first = scales.iter().position(at);
                for (index, scale) in scales.iter_mut().enumerate() {
                    let annotates = said.is_some() && scale.id == said;
                    if annotates || first == Some(index) {
                        scale.viewports += 1;
                    }
                }
            }
        }
    }

    /// How an imperial drawing says 1:`reduction`, when it is a usual one.
    pub(crate) fn architectural(&self, reduction: f64) -> Option<&'static str> {
        if !self.imperial() {
            return None;
        }
        IMPERIAL
            .into_iter()
            .find(|name| sides(name).is_some_and(|(a, b)| same(b / a, reduction)))
    }

    fn usual_names(&self) -> &'static [&'static str] {
        if self.imperial() { &IMPERIAL } else { &METRIC }
    }

    /// Whether `name` is a usual one of the system the drawing is not in.
    fn of_other_system(&self, name: &str) -> bool {
        let other = if self.imperial() {
            &METRIC[..]
        } else {
            &IMPERIAL[..]
        };
        name != "1:1" && other.contains(&name)
    }

    fn is_usual(&self, reduction: f64) -> bool {
        let number = |name: &&str| sides(name).map(|(a, b)| b / a);
        METRIC
            .iter()
            .chain(&IMPERIAL)
            .filter_map(number)
            .any(|usual| same(usual, reduction))
    }

    /// The two numbers of the scale `text` says when one of the drawing is
    /// `measure` units of paper.
    fn configured(&self, text: &str, measure: f64) -> Option<(f64, f64)> {
        let reduction = self.parse_scale(text)?;
        // 1/4" = 1'-0" keeps its inches on the paper.
        match sides(text) {
            Some((paper, drawing)) if self.imperial() && text.contains(['"', '\'']) => {
                Some((paper, round(drawing / measure)))
            }
            _ => Some(numbers(reduction, measure)),
        }
    }

    /// Writes the list as `rows` say, measured as `measure`. The objects
    /// they were stay the same objects.
    fn write_scales(&mut self, rows: &[ScaleRow], measure: f64, edited: bool) {
        let said = |measure: f64| Some(measure.to_string());
        let kept = self.kept_scales();
        let equal = kept.len() == rows.len()
            && rows.iter().all(|row| {
                kept.iter().any(|scale| {
                    Some(scale.handle.value()) == row.id
                        && scale.name == row.name.trim()
                        && scale.paper_units == row.paper
                        && scale.drawing_units == row.drawing
                })
            });
        if equal
            && self.kept_said(MEASURE) == said(measure)
            && self.kept_said(EDITED).is_some() == edited
        {
            return;
        }
        let gone: Vec<Handle> = kept
            .iter()
            .map(|scale| scale.handle)
            .filter(|handle| !rows.iter().any(|row| row.id == Some(handle.value())))
            .collect();
        let temporary: Vec<u64> = kept
            .iter()
            .filter(|scale| scale.is_temporary)
            .map(|scale| scale.handle.value())
            .collect();
        self.touch_structure();
        let list = self.ensure_scale_dictionary();
        let cad = self.cad_mut();
        for handle in &gone {
            cad.objects.remove(handle);
        }
        let mut made = Vec::new();
        for row in rows {
            let mut scale = Scale::new(row.name.trim(), row.paper, row.drawing);
            scale.owner_handle = list;
            scale.is_temporary = row.id.is_some_and(|id| temporary.contains(&id));
            scale.handle = match row.id {
                Some(id) => Handle::new(id),
                None => {
                    let handle = cad.allocate_handle();
                    made.push(handle);
                    handle
                }
            };
            cad.objects.insert(scale.handle, ObjectType::Scale(scale));
        }
        if let Some(ObjectType::Dictionary(list)) = cad.objects.get_mut(&list) {
            list.entries.retain(|(_, handle)| !gone.contains(handle));
            // AutoCAD's keys: A0, A1, and so on.
            let mut keys = (0..).map(|n| format!("A{n}"));
            for handle in made {
                let taken = |key: &String| {
                    let entries = &list.entries;
                    entries.iter().any(|(k, _)| k.eq_ignore_ascii_case(key))
                };
                if let Some(key) = keys.find(|key| !taken(key)) {
                    list.entries.push((key, handle));
                }
            }
        }
        self.keep_said(&[
            (MEASURE, said(measure)),
            (EDITED, edited.then(|| "1".to_owned())),
        ]);
        self.find_current_scale_again();
        self.note_document();
    }

    fn ensure_scale_dictionary(&mut self) -> Handle {
        let found = self.scale_dictionary();
        let cad = self.cad_mut();
        if let Some(found) = found
            && matches!(cad.objects.get(&found), Some(ObjectType::Dictionary(_)))
        {
            return found;
        }
        let root = cad.header.named_objects_dict_handle;
        let handle = cad.allocate_handle();
        let mut list = Dictionary::new();
        (list.handle, list.owner) = (handle, root);
        cad.objects.insert(handle, ObjectType::Dictionary(list));
        if let Some(ObjectType::Dictionary(d)) = cad.objects.get_mut(&root) {
            d.entries.retain(|(k, _)| !k.eq_ignore_ascii_case(LIST));
            d.add_entry(LIST, handle);
        }
        handle
    }
}

/// The usual scales of an imperial drawing, from the largest.
pub(crate) fn architectural_scales() -> impl Iterator<Item = UsualScale> {
    IMPERIAL.iter().filter_map(|name| {
        let (paper, drawing) = sides(name)?;
        Some(UsualScale {
            name: (*name).to_owned(),
            reduction: drawing / paper,
        })
    })
}

/// The usual scales as a drawing in `unit`, as INSUNITS numbers it, has
/// them: the architectural ones in inches and in feet; none for a unit that
/// has no length.
pub fn usual_scales_in(unit: i16) -> Vec<ScaleRow> {
    let imperial = is_imperial(unit);
    let Some(measure) = unit_millimetres(unit).map(|mm| paper_of(mm, imperial)) else {
        return Vec::new();
    };
    let names = if imperial { &IMPERIAL[..] } else { &METRIC };
    let row = |name: &&str| {
        let (paper, drawing) = sides(name)?;
        let (paper, drawing) = if name.contains(['"', '\'']) {
            (paper, round(drawing / measure))
        } else {
            numbers(drawing / paper, measure)
        };
        Some(ScaleRow {
            id: None,
            name: (*name).to_owned(),
            paper,
            drawing,
        })
    };
    names.iter().filter_map(row).collect()
}

/// A scale's two numbers when one unit of the drawing is `measure` of
/// paper: the drawing's is that of its name, 1000 = 100 for 1:100 in metres;
/// the paper's when it is larger than life, 2000 = 1 for 2:1.
fn numbers(reduction: f64, measure: f64) -> (f64, f64) {
    if reduction >= 1.0 {
        (round(measure), round(reduction))
    } else {
        (round(measure / reduction), 1.0)
    }
}

/// `number` without the last figures an operation leaves behind: 1 for
/// 0.9999999999999999.
fn round(number: f64) -> f64 {
    format!("{number:.12e}").parse().unwrap_or(number)
}

/// The two sides of the scale a name says; also with a hyphen, `1-50`, as
/// many write it, for a name with a colon cannot be a file's.
fn said_by(name: &str) -> Option<(f64, f64)> {
    let side = |text: &str| {
        let number: f64 = text.trim().parse().ok()?;
        (number.is_finite() && number > 0.0).then_some(number)
    };
    sides(name).or_else(|| {
        let (paper, drawing) = name.split_once('-')?;
        Some((side(paper)?, side(drawing)?))
    })
}

/// A scale's name without what AutoCAD adds to those a reference brings.
fn plain_name(name: &str) -> &str {
    let mut name = name.trim();
    while let Some(shorter) = name.strip_suffix("_XREF") {
        name = shorter;
    }
    name
}

#[cfg(test)]
#[path = "scale_list_tests.rs"]
mod tests;
