//! `CadApplication`: the open documents (contract §4 and §9, ADR 0011 D3.10).
//!
//! Each document sits behind its own lock, so there is one mutation stream
//! per document and a call never holds a document beyond its own duration.
//! Saving copies the drawing under the lock ([`CadDocument::snapshot`]) and
//! writes the file without it, so drawing goes on while a file is written.

use std::collections::{BTreeMap, BTreeSet};

use arq_document::ClashChoice;
use std::path::{Path, PathBuf};
use std::sync::{Arc, Mutex, MutexGuard};

use arq_document::{Brought, ChangeSet, LayoutId};
use arq_document::{Calculation, Document, FileFormat, Thumbnail};

use crate::error::{CadError, CadResult};
use crate::history::{CadDocument, Snapshot};

/// Identity of an open document. Never reused while the application runs.
pub type DocumentId = u64;

/// One open document and what the application knows about it.
struct OpenDocument {
    cad: CadDocument,
    name: String,
    path: Option<PathBuf>,
    /// The damaged file the drawing was recovered from, while replacing it
    /// still needs the user's confirmation (ADR 0017 D5.1).
    damaged: Option<PathBuf>,
    /// Kinds of data the user agreed to lose when saving it (ADR 0017
    /// D5.3), asked once per document.
    accepted_losses: BTreeSet<String>,
}

type Shared = Arc<Mutex<OpenDocument>>;

#[derive(Default)]
struct Store {
    /// Open documents, in opening order (ids only grow).
    documents: BTreeMap<DocumentId, Shared>,
    last_id: DocumentId,
    /// How the formulas of all of them say what is true, and what time it is.
    calculation: Calculation,
}

/// The open documents of one application.
#[derive(Default)]
pub struct CadApplication {
    store: Mutex<Store>,
}

impl CadApplication {
    /// An application with no documents open.
    pub fn new() -> Self {
        Self::default()
    }

    /// Makes the formulas of every document, open now or later, say what is
    /// true and what time it is as the user does. What they gave before stays
    /// until their table is worked out again.
    pub fn set_calculation(&self, calculation: &Calculation) {
        let open: Vec<Shared> = {
            let mut store = self.store();
            store.calculation = calculation.clone();
            store.documents.values().cloned().collect()
        };
        for document in open {
            // One unusable after an internal error works nothing out.
            if let Ok(mut document) = document.lock() {
                document.cad.set_calculation(calculation.clone());
            }
        }
    }

    /// Creates an empty drawing called `name` (the title until it is saved).
    pub fn create_document(&self, name: &str) -> DocumentId {
        self.insert(OpenDocument {
            cad: CadDocument::new(),
            name: name.to_owned(),
            path: None,
            damaged: None,
            accepted_losses: BTreeSet::new(),
        })
    }

    /// Opens a DWG or DXF file, named after it. A damaged file opens only
    /// if a drawing can be recovered from it (`CadError::DamagedFile`
    /// otherwise); then the document's `recovery()` says what was wrong, and
    /// saving over that file needs [`allow_overwriting_damaged`](Self::allow_overwriting_damaged).
    pub fn open_document(&self, path: impl AsRef<Path>) -> CadResult<DocumentId> {
        let path = path.as_ref();
        let cad = CadDocument::open(path)?;
        let damaged = cad.document().recovery().map(|_| path.to_path_buf());
        Ok(self.insert(OpenDocument {
            cad,
            name: file_name(path),
            path: Some(path.to_path_buf()),
            damaged,
            accepted_losses: BTreeSet::new(),
        }))
    }

    /// Opens block `name` of document `id` in a block editor of its own,
    /// called `title` (BEDIT, ADR 0023 D3). It is never saved to a file:
    /// [`save_block`](Self::save_block) puts it back.
    pub fn open_block_editor(
        &self,
        id: DocumentId,
        name: &str,
        title: &str,
    ) -> CadResult<DocumentId> {
        let cad = lock(id, &self.shared(id)?)?.cad.block_editor(name)?;
        Ok(self.insert(OpenDocument {
            cad,
            name: title.to_owned(),
            path: None,
            damaged: None,
            accepted_losses: BTreeSet::new(),
        }))
    }

    /// Makes what block editor `editor` holds the contents of block `name`
    /// of document `id`, as one undo step there; the editor is then
    /// unmodified.
    pub fn save_block(
        &self,
        editor: DocumentId,
        id: DocumentId,
        name: &str,
    ) -> CadResult<ChangeSet> {
        let snapshot = lock(editor, &self.shared(editor)?)?.cad.snapshot();
        let changes = lock(id, &self.shared(id)?)?
            .cad
            .replace_block_contents(name, snapshot.document())?;
        lock(editor, &self.shared(editor)?)?
            .cad
            .mark_saved(&snapshot);
        Ok(changes)
    }

    /// The blocks copying block `name` of document `source` into document
    /// `id` would bring whose names `id` uses for other contents (ADR 0025
    /// D6): each needs a choice.
    pub fn block_clashes(
        &self,
        source: DocumentId,
        id: DocumentId,
        name: &str,
    ) -> CadResult<Vec<String>> {
        let snapshot = self.other_snapshot(source, id)?;
        Ok(lock(id, &self.shared(id)?)?
            .cad
            .document()
            .block_clashes(snapshot.document(), name)?)
    }

    /// Copies block `name` of document `source` into document `id`, as one
    /// undo step there (ADR 0025 D6); returns its name in `id`.
    pub fn copy_block(
        &self,
        source: DocumentId,
        id: DocumentId,
        name: &str,
        choices: &BTreeMap<String, ClashChoice>,
    ) -> CadResult<(String, ChangeSet)> {
        let snapshot = self.other_snapshot(source, id)?;
        lock(id, &self.shared(id)?)?
            .cad
            .copy_block(snapshot.document(), name, choices)
    }

    /// Brings the layout `layout` of document `source` into document `id`,
    /// called `name`, as one undo step there (ADR 0072 D6).
    pub fn bring_layout(
        &self,
        source: DocumentId,
        id: DocumentId,
        layout: LayoutId,
        name: &str,
    ) -> CadResult<(Brought, ChangeSet)> {
        let snapshot = self.other_snapshot(source, id)?;
        lock(id, &self.shared(id)?)?
            .cad
            .bring_layout(snapshot.document(), layout, name)
    }

    /// Brings page setups of document `source` into document `id`, as one
    /// undo step there (ADR 0074 D11); what each is called there.
    pub fn bring_page_setups(
        &self,
        source: DocumentId,
        id: DocumentId,
        names: &[&str],
    ) -> CadResult<(Vec<String>, ChangeSet)> {
        let snapshot = self.other_snapshot(source, id)?;
        lock(id, &self.shared(id)?)?
            .cad
            .bring_page_setups(snapshot.document(), names)
    }

    /// A copy of document `source`, which must not be `id`.
    fn other_snapshot(&self, source: DocumentId, id: DocumentId) -> CadResult<Snapshot> {
        if source == id {
            return Err(CadError::InvalidOperation(
                "blocks and layouts are brought from another document".to_owned(),
            ));
        }
        self.shared(id)?;
        self.snapshot(source)
    }

    /// Saves a document as DWG or DXF, by the file extension (refusing to
    /// replace a damaged original unasked, and stopping before data would be
    /// lost unless accepted, [`CadError::Lossy`]); it then takes
    /// the file's name and path and is unmodified (unless it changed while
    /// the file was being written).
    pub fn save_document(&self, id: DocumentId, path: impl AsRef<Path>) -> CadResult<()> {
        self.save_document_with(id, path, |_| None)
    }

    /// Like [`save_document`](Self::save_document), a DWG keeping the
    /// preview `thumbnail` draws from the drawing being saved (ADR 0063
    /// D5), outside the document's lock; `None` keeps the one it holds.
    pub fn save_document_with(
        &self,
        id: DocumentId,
        path: impl AsRef<Path>,
        thumbnail: impl FnOnce(&Document) -> Option<Thumbnail>,
    ) -> CadResult<()> {
        let path = path.as_ref();
        let shared = self.shared(id)?;
        let (snapshot, accepted) = {
            let open = lock(id, &shared)?;
            if open.damaged.as_deref().is_some_and(|d| same_file(d, path)) {
                return Err(CadError::OverwritesDamaged(path.display().to_string()));
            }
            (open.cad.snapshot(), open.accepted_losses.clone())
        };
        let thumbnail = if FileFormat::from_path(path) == Some(FileFormat::Dwg) {
            thumbnail(snapshot.document())
        } else {
            None
        };
        snapshot.save_with_thumbnail(
            path,
            |loss| accepted.contains(loss.kind()),
            thumbnail.as_ref(),
        )?;
        let mut open = lock(id, &shared)?;
        open.cad.mark_saved(&snapshot);
        open.name = file_name(path);
        open.path = Some(path.to_path_buf());
        Ok(())
    }

    /// The user accepts the recovered drawing: it may now be saved over the
    /// damaged file it came from. Does nothing for an intact drawing.
    pub fn allow_overwriting_damaged(&self, id: DocumentId) -> CadResult<()> {
        lock(id, &self.shared(id)?)?.damaged = None;
        Ok(())
    }

    /// The user agrees that saving this document loses these kinds of data
    /// (the `kinds` of a [`CadError::Lossy`]); later saves stop only for
    /// other losses. Kept until the document is closed.
    pub fn accept_losses(&self, id: DocumentId, kinds: &[String]) -> CadResult<()> {
        lock(id, &self.shared(id)?)?
            .accepted_losses
            .extend(kinds.iter().cloned());
        Ok(())
    }

    /// The kinds of data the user agreed to lose when saving this document.
    pub fn accepted_losses(&self, id: DocumentId) -> CadResult<Vec<String>> {
        Ok(lock(id, &self.shared(id)?)?
            .accepted_losses
            .iter()
            .cloned()
            .collect())
    }

    /// Closes a document, discarding unsaved changes; asking the user first
    /// is the caller's job ([`CadDocument::is_modified`]).
    pub fn close_document(&self, id: DocumentId) -> CadResult<()> {
        self.store()
            .documents
            .remove(&id)
            .map(|_| ())
            .ok_or(CadError::DocumentNotFound(id))
    }

    /// The open documents, in opening order.
    pub fn document_ids(&self) -> Vec<DocumentId> {
        self.store().documents.keys().copied().collect()
    }

    /// A document's title: its file name, or the name it was created with.
    pub fn document_name(&self, id: DocumentId) -> CadResult<String> {
        Ok(lock(id, &self.shared(id)?)?.name.clone())
    }

    /// The file a document was opened from or last saved to.
    pub fn document_path(&self, id: DocumentId) -> CadResult<Option<PathBuf>> {
        Ok(lock(id, &self.shared(id)?)?.path.clone())
    }

    /// Runs `f` with read access to a document, holding its lock only for
    /// the call.
    pub fn read<R>(&self, id: DocumentId, f: impl FnOnce(&CadDocument) -> R) -> CadResult<R> {
        Ok(f(&lock(id, &self.shared(id)?)?.cad))
    }

    /// Runs `f` with write access to a document, holding its lock only for
    /// the call. Changes still go through the document's operations, so
    /// each is a transaction.
    pub fn edit<R>(
        &self,
        id: DocumentId,
        f: impl FnOnce(&mut CadDocument) -> CadResult<R>,
    ) -> CadResult<R> {
        f(&mut lock(id, &self.shared(id)?)?.cad)
    }

    /// A copy of a document as it is now, to read or save from any thread.
    pub fn snapshot(&self, id: DocumentId) -> CadResult<Snapshot> {
        Ok(lock(id, &self.shared(id)?)?.cad.snapshot())
    }

    fn insert(&self, mut open: OpenDocument) -> DocumentId {
        let mut store = self.store();
        open.cad.set_calculation(store.calculation.clone());
        store.last_id += 1;
        let id = store.last_id;
        store.documents.insert(id, Arc::new(Mutex::new(open)));
        id
    }

    /// The document's slot; the store's lock is released on return, so a
    /// slow call on one document never blocks the others.
    fn shared(&self, id: DocumentId) -> CadResult<Shared> {
        self.store()
            .documents
            .get(&id)
            .cloned()
            .ok_or(CadError::DocumentNotFound(id))
    }

    fn store(&self) -> MutexGuard<'_, Store> {
        // Only the short calls above hold the store, and they cannot panic
        // while holding it; recover rather than fail.
        self.store
            .lock()
            .unwrap_or_else(std::sync::PoisonError::into_inner)
    }
}

/// Locks a document. A panic while it was held (a bug) may have left it
/// half-changed, so it is refused from then on; it can still be closed.
fn lock(id: DocumentId, shared: &Shared) -> CadResult<MutexGuard<'_, OpenDocument>> {
    shared.lock().map_err(|_| {
        CadError::InvalidOperation(format!(
            "document {id} is unusable after an internal error; close it"
        ))
    })
}

/// Whether two paths name the same file (when both exist, as the file
/// system resolves them; otherwise as written).
fn same_file(a: &Path, b: &Path) -> bool {
    match (a.canonicalize(), b.canonicalize()) {
        (Ok(a), Ok(b)) => a == b,
        _ => a == b,
    }
}

fn file_name(path: &Path) -> String {
    path.file_name().map_or_else(
        || path.display().to_string(),
        |n| n.to_string_lossy().into_owned(),
    )
}

#[cfg(test)]
#[path = "app_tests.rs"]
mod tests;
