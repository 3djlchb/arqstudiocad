//! The user's own lists of values (ADR 0060 D6), which the block data's
//! fields take theirs from. They live in the drawing as XRECORDs, one per
//! list, in a dictionary of ours in the root dictionary: each a format
//! version, then name–value pairs, as the block data (ADR 0027 D4).

use std::collections::BTreeSet;

use acadrust::Handle;
use acadrust::objects::{Dictionary, ObjectType, XRecord};

use crate::block_data::{
    BlockData, MAX_TEXT, check_text, keep_unknown, read_pairs, same_text, write_pairs,
};
use crate::document::Document;
use crate::error::{DocumentError, DocumentResult};

/// The key of the lists' dictionary in the drawing's root dictionary.
const LISTS_KEY: &str = "ARQSTUDIOCAD_LISTS";
/// The names a list's pairs are kept by. A `code` or a `description` is the
/// last `value`'s.
const NAMES: [&str; 8] = [
    "name",
    "field",
    "others",
    "alphabetical",
    "required",
    "value",
    "code",
    "description",
];

/// One value of a list.
#[derive(Debug, Clone, Default, PartialEq, Eq)]
pub struct ListValue {
    /// The value, as the fields hold it.
    pub text: String,
    /// Its code; may be empty.
    pub code: String,
    /// What it is; may be empty.
    pub description: String,
}

/// A list of values made by the user (ADR 0060 D6).
#[derive(Debug, Clone, Default, PartialEq, Eq)]
pub struct ValueList {
    /// What tells it apart in the drawing, whatever its name; empty for one
    /// not in the drawing yet.
    pub id: String,
    /// Its name: no other list has it, ignoring case.
    pub name: String,
    /// The block data's fields that use it, by [`BlockData::LISTED`]'s
    /// names; no other list has them.
    pub fields: Vec<String>,
    /// Whether a field may hold a value that is not here.
    pub others: bool,
    /// Whether the dropdowns show it sorted, and not in its order.
    pub alphabetical: bool,
    /// Whether a field that uses it is not left empty.
    pub required: bool,
    /// Its values, in order: each once, ignoring case.
    pub values: Vec<ListValue>,
}

impl ValueList {
    /// The value that `text` is, ignoring case, as the list spells it.
    pub fn spelled(&self, text: &str) -> Option<&str> {
        self.values
            .iter()
            .find(|v| same_text(&v.text, text))
            .map(|v| v.text.as_str())
    }
}

/// A value the blocks change with their lists: renamed, or replaced as its
/// list loses it.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct ValueChange {
    /// The field, by [`BlockData::LISTED`]'s names.
    pub field: String,
    /// The value the blocks have, in any case.
    pub from: String,
    /// The value they get.
    pub to: String,
}

impl Document {
    /// The drawing's lists of values, by name. One that does not read is
    /// left out, and stays in the file as it is.
    pub fn value_lists(&self) -> Vec<ValueList> {
        let mut lists: Vec<ValueList> = self
            .list_records()
            .into_iter()
            .filter_map(|(id, handle)| read_list(id, self.list_record(handle)?))
            .collect();
        lists.sort_by_key(|l| l.name.to_lowercase());
        lists
    }

    /// The list the block data's `field` takes its values from.
    pub fn list_of_field(&self, field: &str) -> Option<ValueList> {
        self.value_lists()
            .into_iter()
            .find(|l| l.fields.iter().any(|f| f == field))
    }

    /// Replaces the drawing's lists by `lists`, and gives the blocks the
    /// values `changes` says, all at once: a value is changed only once, so
    /// two may take each other's place. A list keeps its `id`; one without
    /// gets its own. Nothing else of the blocks changes: a value no list
    /// has stays.
    pub fn set_value_lists(
        &mut self,
        lists: &[ValueList],
        changes: &[ValueChange],
    ) -> DocumentResult<()> {
        check_lists(lists)?;
        for change in changes {
            check_field(&change.field)?;
            check_text(&change.field, change.to.trim())?;
        }
        let known: BTreeSet<String> = self.list_records().into_iter().map(|(id, _)| id).collect();
        if let Some(lost) = lists
            .iter()
            .find(|l| !l.id.is_empty() && !known.contains(&l.id))
        {
            return refused(format!("list {} is not in the drawing", lost.name));
        }
        let blocks: Vec<(String, BlockData)> = self
            .blocks_data()
            .into_iter()
            .filter_map(|(name, data)| {
                let mut new = data.clone();
                for (field, text) in new.listed_mut() {
                    if let Some(change) = changes
                        .iter()
                        .find(|c| c.field == field && same_text(&c.from, text))
                    {
                        *text = change.to.trim().to_owned();
                    }
                }
                (new != data).then_some((name, new))
            })
            .collect();
        let mut given = lists.to_vec();
        let mut next = 1;
        for list in given.iter_mut().filter(|l| l.id.is_empty()) {
            while known.contains(&next.to_string()) {
                next += 1;
            }
            list.id = next.to_string();
            next += 1;
        }
        given.sort_by_key(|l| l.name.to_lowercase());
        let same_lists = given == self.value_lists();
        if same_lists && blocks.is_empty() {
            return Ok(());
        }
        self.touch_structure();
        if !same_lists {
            self.note_document();
            self.write_value_lists(&given);
        }
        for (name, data) in &blocks {
            self.note_block(name);
            self.write_block_data(name, data);
        }
        Ok(())
    }

    /// `data` for a block that had `had`, as the fields' lists allow it: a
    /// value of a list is written as the list spells it. A field changed to
    /// a value its list lacks is refused, unless the list takes others; so
    /// is one emptied that its list requires, but with all the budget data.
    pub(crate) fn listed(&self, data: &BlockData, had: &BlockData) -> DocumentResult<BlockData> {
        let lists = self.value_lists();
        let mut data = data.clone();
        let cleared = data.is_only_code();
        let mut before = had.clone();
        for ((field, text), (_, old)) in data.listed_mut().into_iter().zip(before.listed_mut()) {
            if text == old {
                continue;
            }
            let Some(list) = lists.iter().find(|l| l.fields.iter().any(|f| f == field)) else {
                continue;
            };
            if text.trim().is_empty() {
                if list.required && !cleared {
                    return refused(format!("the {field} is required by list {}", list.name));
                }
            } else if let Some(spelled) = list.spelled(text) {
                *text = spelled.to_owned();
            } else if !list.others {
                return refused(format!("{} is not in list {}", text.trim(), list.name));
            }
        }
        Ok(data)
    }

    /// Where `written`, this drawing read back, holds other lists, for
    /// `validate_roundtrip`.
    pub(crate) fn compare_value_lists(&self, written: &Document, differences: &mut Vec<String>) {
        if self.value_lists() != written.value_lists() {
            differences.push("the lists of values changed".to_owned());
        }
    }

    /// Writes `lists`, each with its id. Those that read and are not given
    /// go; those that do not read stay.
    fn write_value_lists(&mut self, lists: &[ValueList]) {
        let old = self.list_records();
        let gone: Vec<(String, Handle)> = old
            .iter()
            .filter(|(id, handle)| {
                !lists.iter().any(|l| l.id == *id)
                    && self
                        .list_record(*handle)
                        .is_some_and(|x| read_list(id.clone(), x).is_some())
            })
            .cloned()
            .collect();
        let dictionary = self.ensure_lists();
        let cad = self.cad_mut();
        for (id, handle) in gone {
            cad.objects.remove(&handle);
            if let Some(ObjectType::Dictionary(d)) = cad.objects.get_mut(&dictionary) {
                d.entries.retain(|(k, _)| *k != id);
            }
        }
        for list in lists {
            let handle = match old.iter().find(|(id, _)| *id == list.id) {
                Some((_, handle)) => *handle,
                None => {
                    let handle = cad.allocate_handle();
                    let mut xrecord = XRecord::named(&list.id);
                    xrecord.handle = handle;
                    xrecord.owner = dictionary;
                    cad.objects.insert(handle, ObjectType::XRecord(xrecord));
                    if let Some(ObjectType::Dictionary(d)) = cad.objects.get_mut(&dictionary) {
                        d.add_entry(&list.id, handle);
                    }
                    handle
                }
            };
            if let Some(ObjectType::XRecord(xrecord)) = cad.objects.get_mut(&handle) {
                let kept = keep_unknown(xrecord, &NAMES);
                // Before the values: a pair after one is that value's.
                write_pairs(
                    xrecord,
                    kept.into_iter()
                        .chain(list_pairs(list).into_iter().map(|(n, v)| (n.to_owned(), v))),
                );
            }
        }
    }

    /// The lists' XRECORDs, by the key each has in their dictionary.
    fn list_records(&self) -> Vec<(String, Handle)> {
        let cad = self.cad();
        self.lists_dictionary()
            .and_then(|handle| match cad.objects.get(&handle) {
                Some(ObjectType::Dictionary(d)) => Some(d.entries.clone()),
                _ => None,
            })
            .unwrap_or_default()
    }

    fn list_record(&self, handle: Handle) -> Option<&XRecord> {
        match self.cad().objects.get(&handle) {
            Some(ObjectType::XRecord(x)) => Some(x),
            _ => None,
        }
    }

    fn lists_dictionary(&self) -> Option<Handle> {
        let cad = self.cad();
        let Some(ObjectType::Dictionary(root)) =
            cad.objects.get(&cad.header.named_objects_dict_handle)
        else {
            return None;
        };
        root.get(LISTS_KEY)
            .filter(|h| matches!(cad.objects.get(h), Some(ObjectType::Dictionary(_))))
    }

    /// The lists' dictionary, made in the root one when missing.
    fn ensure_lists(&mut self) -> Handle {
        if let Some(found) = self.lists_dictionary() {
            return found;
        }
        let cad = self.cad_mut();
        let root = cad.header.named_objects_dict_handle;
        let handle = cad.allocate_handle();
        let mut dictionary = Dictionary::new();
        dictionary.handle = handle;
        dictionary.owner = root;
        cad.objects
            .insert(handle, ObjectType::Dictionary(dictionary));
        if let Some(ObjectType::Dictionary(d)) = cad.objects.get_mut(&root) {
            d.entries
                .retain(|(k, _)| !k.eq_ignore_ascii_case(LISTS_KEY));
            d.add_entry(LISTS_KEY, handle);
        }
        handle
    }
}

/// The list an XRECORD holds; `None` when it does not read, or breaks what
/// a list is.
fn read_list(id: String, xrecord: &XRecord) -> Option<ValueList> {
    let (_, pairs) = read_pairs(xrecord)?;
    let mut list = ValueList {
        id,
        ..ValueList::default()
    };
    for (name, value) in pairs {
        match name.as_str() {
            "name" => list.name = value,
            "field" => list.fields.push(value),
            "others" => list.others = value == "1",
            "alphabetical" => list.alphabetical = value == "1",
            "required" => list.required = value == "1",
            "value" => list.values.push(ListValue {
                text: value,
                ..ListValue::default()
            }),
            "code" => list.values.last_mut()?.code = value,
            "description" => list.values.last_mut()?.description = value,
            _ => {}
        }
    }
    check_list(&list).ok()?;
    Some(list)
}

fn list_pairs(list: &ValueList) -> Vec<(&'static str, String)> {
    let mut pairs = vec![("name", list.name.clone())];
    pairs.extend(list.fields.iter().map(|f| ("field", f.clone())));
    for (name, on) in [
        ("others", list.others),
        ("alphabetical", list.alphabetical),
        ("required", list.required),
    ] {
        if on {
            pairs.push((name, "1".to_owned()));
        }
    }
    for value in &list.values {
        pairs.push(("value", value.text.clone()));
        if !value.code.is_empty() {
            pairs.push(("code", value.code.clone()));
        }
        if !value.description.is_empty() {
            pairs.push(("description", value.description.clone()));
        }
    }
    pairs
}

fn check_lists(lists: &[ValueList]) -> DocumentResult<()> {
    for (at, list) in lists.iter().enumerate() {
        check_list(list)?;
        for other in &lists[..at] {
            if same_text(&other.name, &list.name) {
                return refused(format!("there are two lists named {}", list.name));
            }
            if !list.id.is_empty() && other.id == list.id {
                return refused(format!("lists {} and {} are one", other.name, list.name));
            }
            if let Some(field) = list.fields.iter().find(|f| other.fields.contains(f)) {
                return refused(format!(
                    "the {field} uses two lists: {} and {}",
                    other.name, list.name
                ));
            }
        }
    }
    Ok(())
}

fn check_list(list: &ValueList) -> DocumentResult<()> {
    check_name("name", &list.name)?;
    let mut fields = BTreeSet::new();
    for field in &list.fields {
        check_field(field)?;
        if !fields.insert(field) {
            return refused(format!("list {} has the {field} twice", list.name));
        }
    }
    let mut texts = BTreeSet::new();
    for value in &list.values {
        check_name("value", &value.text)?;
        check_text("code", &value.code)?;
        check_text("description", &value.description)?;
        if !texts.insert(value.text.trim().to_lowercase()) {
            return refused(format!("list {} has {} twice", list.name, value.text));
        }
    }
    Ok(())
}

/// A list's name or a value: one line, not empty, without spaces around.
fn check_name(what: &str, text: &str) -> DocumentResult<()> {
    check_text(what, text)?;
    if text.is_empty() || text.trim() != text {
        return refused(format!(
            "a list's {what} is 1 to {MAX_TEXT} characters, without spaces around: {text:?}"
        ));
    }
    Ok(())
}

fn check_field(field: &str) -> DocumentResult<()> {
    if !BlockData::LISTED.contains(&field) {
        return refused(format!("the block data has no field {field:?} for a list"));
    }
    Ok(())
}

fn refused<T>(why: String) -> DocumentResult<T> {
    Err(DocumentError::InvalidBlockData(why))
}

#[cfg(test)]
#[path = "value_lists_tests.rs"]
mod tests;
