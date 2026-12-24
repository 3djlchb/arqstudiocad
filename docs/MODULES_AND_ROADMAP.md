# ArqStudioCAD — Modules and roadmap

The order of work of the [master plan](MASTER_PLAN.md) (version 2.3,
2026-11-10), and where the project stands. Phases are not dates: a phase
ends when its exit criterion is met and tested, not when its code exists.

Phases 00–04 are **vertical**: the core, in sequence, ending with the first
release (milestone 04.19). Phases 05 on are **horizontal**: modules on the
core, through its APIs, numbered by when they were added, not by a strict
dependency; new ones go at the end. A horizontal phase never changes the
core on its own: what it needs of the core is a milestone of a vertical
phase, or an ADR ([ADR 0035](architecture/adr/0035-phase-structure.md)).

Legend: ✅ done · ◐ in progress · ○ to do.

## Where we are (2026-11-10)

- **Phases reorganized (2026-11-10, [ADR 0035](architecture/adr/0035-phase-structure.md)):**
  vertical phases 00–04 end with the first release (04.6, 04.18 since
  2026-12-06, 04.19 since 2026-12-23), after dimensions, hatches, layouts and plotting to PDF
  (04.2–04.5, 04.3–04.6 since 2026-12-06) and, since 2026-12-06, the
  drawing's units (04.2, right after the engine), fonts (04.7, 04.8),
  leaders (04.9), attributes (04.10), dynamic blocks (04.11), annotative
  objects (04.12–04.16) and REGEN (04.17), and since 2026-12-23 tables
  (04.18); milestone
  02.14 is now the basic 2D commands (and since 2026-12-06 object
  snaps, polar tracking, and the grid and snap as AutoCAD's, 02.16–02.18); Free Geometry, milestone 02.14 until
  then, is phase 05, and the phases after it moved one number up.
- **New horizontal phases (2026-11-10, [ADR 0036](architecture/adr/0036-texture-nodes-materials.md)):**
  13 Texture, 14 Nodes and 15 Materials, each with a Rust core of its own
  on top of the core; their milestones come as the project needs them.
- **Technical MVP: 8 of 8** (master plan §15): milestone 02.6 saves and
  recovers the working document (DWG) from the own internal model.
- **Working format:** DWG, as BricsCAD does, with an own internal model; the
  native format `.ascad` is designed and reserved (ADR 0018).
- **Data protections (03.3):** done (ADR 0017 D5).
- **Milestone 02.7 complete (2026-11-10):** the spatial index and the GPU
  viewport ([ADR 0034](architecture/adr/0034-gpu-viewport-direct-path.md)).
  The reference machine (GT 730 on LMDE 7) passed its release gate
  (ADR 0007): the viewport draws with OpenGL ES on the GT 730 at 16.8 ms a
  frame against the CPU's 44–61 ms, the overlays the same as the CPU's to
  the pixel, and the application chooses the card by itself, with a crash
  sentinel, `--safe-mode` and the CPU as fallback. Windows is validated
  too; macOS waits for a Mac. Shading solids can now build on it.
- **Current:** milestone 02.8: texts (ADR 0022), blocks (ADR 0023: EXPLODE
  with attributes, BLOCK and INSERT, the block editor) and the PLINE
  command are done; dynamic blocks wait for the parametric engine,
  milestone 04.1 (D3a). The 3D document model is decided (ADR 0024) and the
  owned kernel `arq-kernel` reads DWG solids into its B-rep (step 1,
  analytic and NURBS geometry: all 75 of LibreDWG's bodies) and draws
  them by their edges and isolines (step 2, see); step 3, measure, is
  done: the kernel measures them (volume, area, centroid, bounds), the
  document and the Python API a selection, the solids inside block
  references included, and MASSPROP (Spanish PROPFIS) reports it in the
  ribbon's new 3D tab (maintainer, 2026-10-31); moments of inertia and
  the report file done 2026-12-04 (the `.mpr` in the drawing's LUPREC,
  ProgeCAD's to compare on Windows). Step 4, create, is planned (maintainer,
  2026-11-03): wireframe views from AutoCAD's preset directions first
  (ADR 0030), then the ACIS writer with BOX, the other primitives,
  EXTRUDE and REVOLVE, each in its own pull request. The views are
  done: the model is seen from AutoCAD's ten preset views (-VIEW,
  PLAN), selected in them and picked on their XY plane, and the drawing
  keeps its view, here and in AutoCAD (ADR 0030, accepted). BOX
  (PRISMARECT) makes the first solid, written as ACIS by our own writer
  (4a); WEDGE (CUÑA), CYLINDER (CILINDRO), CONE (CONO), SPHERE (ESFERA)
  and TORUS (TOROIDE) complete AutoCAD's primitives (4b); EXTRUDE
  (EXTRUSION) makes solids of closed polylines and circles (4c); REVOLVE
  (REVOLUCION) turns them about an axis, by any angle (4d). Step 4 is
  complete. Editing solids (step 5) began: MOVE, COPY, ROTATE, SCALE
  and MIRROR take solids as a whole (5a). Booleans (5b) are owned for
  planar solids ([ADR 0032](architecture/adr/0032-owned-planar-booleans.md)):
  Truck, [reviewed](references/truck.md), fails with coplanar faces. The
  kernel unions, intersects and subtracts them, on `arq-geometry`'s own
  2D polygon booleans, coplanar and touching faces included, merging the
  faces left in one plane, and UNION, SUBTRACT and INTERSECT (UNION,
  DIFERENCIA, INTERSEC) combine them in the 3D tab's Solid Editing group,
  checked in ProgeCAD.
- **World-coordinate indicator (2026-11-17):** model viewports show red X,
  green Y and blue Z at the projected universal origin, following the ten
  preset views, through the shared CPU/GPU overlay. Screen size is independent
  of zoom/DPI; end-on axes retain a ring and label. Editable UCS stays deferred
  ([scope and verification](design/world-axes.md)); [measured on the reference machine 2026-11-19](testing/reference-machine/2026-11-19/): about 0.28 ms
  added to a CPU overlay frame, the GPU viewport unchanged.
- **IDPOINT XYZ (2026-11-17):** ID/IDPUNTO reports typed or captured world
  X/Y/Z, with exact compatible geometric references in Top, isometric and
  edge-on views. Free clicks remain on XY; editing commands retain their
  existing 2D behavior ([scope](design/id-point-xyz.md)). Internal tests and
  diagnostic measurements accompany the change; [measured on the reference machine 2026-11-19](testing/reference-machine/2026-11-19/): SW isometric capture
  +0.14 ms, cursor frames unchanged on the CPU and the GPU.
- **Milestone 02.14, the basic 2D commands, began (2026-11-10):** RECTANG
  (RECTANG) draws rectangles by two corners, Area, Dimensions and Rotation,
  their corners chamfered or filleted, at an elevation, with a thickness
  and a width, as AutoCAD; the viewport draws polylines' widths as filled
  bands in plan and their thicknesses as walls in the 3D views (2026-11-12,
  [ADR 0038](architecture/adr/0038-filled-shapes.md)). OFFSET (EQDIST)
  offsets lines, circles, arcs and polylines as AutoCAD. TRIM (RECORTA) and
  EXTEND (ALARGA) work on lines, arcs, circles and polylines: the first
  group of commands, for walls and openings, is complete. FILLET (EMPALME)
  and CHAMFER (CHAFLAN) join two lines, FILLET a line and an arc too, and
  both cut a polyline's corners: the second group is complete.
- **Done since 02.8 began:** the Blocks palette (02.9, ADR 0025), the
  Block Definition dialog (02.10), block data for budgets (02.11, ADR
  0027), the budget table (02.12, ADR 0028), and the model-space context
  menu with the Options dialog (02.13, ADR 0029).
- **Engine:** AcadRust 0.6.8 plus upstream post-release fixes, patched from our
  fork at `f1b0980` (ADR 0017's log, 2026-10-30;
  [upgrade validation](testing/acadrust-068-upgrade.md),
  [table DXF formatting](testing/progecad-table-dxf-format.md)).
- **Before:** milestone 02.7 uses the spatial index for bounding-box
  queries and as the broad phase for picking, window/crossing selection, and
  object snaps; exact geometry checks remain in place. A crash-isolated wgpu
  probe checks adapter, pipeline, offscreen draw and readback; it passed locally
  on Windows with Intel UHD 630 / DX12 and, on 2026-11-08, on the reference
  machine (ADR 0007), which it now steers to OpenGL ES on the GT 730 instead
  of software Vulkan. The GPU viewport (ADR 0034) presents straight into the
  viewport's window since 2026-11-10. Milestone 02.5 is complete and manually
  validated by the maintainer, including property editors, shared panel/table
  styling, and CAD color selection; 03.2 is done and 03.4 compatibility work
  is in progress.
- **Milestone 02.8** went on while 02.7 was on hold: the 3D mathematical
  foundation, polyline vertex editing and PLINE, texts, blocks, the 3D
  document decision, reading solids (analytic and NURBS) and drawing their
  edges and isolines in plan are done. What remains, in order (checked
  against the code, 2026-10-31): measuring solids; writing ACIS from the
  B-rep, which saving created or edited solids needs; creating primitives,
  extrusions and revolutions; transforming solids as a whole; booleans,
  through Truck once reviewed; stage 2 of the own model (ADR 0018 D2:
  polylines, block references and definitions; the model owns stage 1
  today); and 3D wireframe entities with Z and user coordinate systems.
  Shading can build on the GPU viewport (02.7, complete since 2026-11-10).
- Before the master plan the phases were numbered 0–10 (ADR 0014) and
  milestones 2.1–2.8, and before ADR 0035 Free Geometry was 02.14 and the
  later phases one number lower; the tables at the end map old names to
  new ones.
´
## Phase 00 — Specification and contracts ✅

Technical contract, ADRs, licenses, conventions, acceptance criteria;
charter, master plan and governing documents (2026-10-13).
Exit: decisions documented and a compilable skeleton.

## Phase 01 — Technological foundation ✅

Cargo workspace, uv, PyO3 + maturin, PySide6 window with i18n, local checks,
CI on every pull request and push to `main`, packages for every target
(ADR 0001–0006, 0009). PRs #1–#4.
Exit: a minimal reproducible application on Windows showing a result
computed in Rust.

## Phase 02 — CAD core ◐

Exit: create, edit, save and recover a basic drawing.
´
| Milestone | Content | Status |
|---|---|---|
| 02.1 Geometry | `arq-geometry`: points, vectors, lines, circles, arcs, transformations, intersections, snaps (ADR 0010) | ✅ PR #5 |
| 02.2 Document | `arq-document`: entities, layers, ids, change recording; `arq-core`: transactions, groups, undo/redo, queries, document store; round-trip corpus (ADR 0011) | ✅ PR #6 |
| 02.3 Python API | `arq-python`: the whole core from Python, typed (ADR 0012) | ✅ PR #7 |
| 02.4 Application shell | Drawing primitives, CPU rasterizer, viewport, events, commands and command window, tabs, background open/save, panels, Ribbon and Classic workspaces, themes (ADR 0013, 0015) | ✅ PR #8 |
| 02.5 Editing workflow | Selection, multifunction grips, object snaps and ORTHO, AutoCAD point syntax, LINE…ERASE, blocks and polylines transformed as a whole, property editors, Spanish command names (ADR 0016) | ✅ steps 2.5.1–2.5.8 complete and manually validated by the maintainer |
| 02.6 Own internal model | Stage 1 of ADR 0018 D2: layers, current layer, LINE, CIRCLE, ARC owned by our model; the DWG engine reads into it and writes from it; save and recover the DWG from the own model; written through to the engine, checked after every transaction in debug builds | ✅ |
| 02.7 Spatial index and GPU viewport | Spatial index (ADR 0021); wgpu renderer with backend probing (ADR 0007); CPU rasterizer as fallback | ✅ Complete (2026-11-10): the reference machine passed its release gate (ADR 0007): OpenGL ES on the GT 730 at 16.8 ms panning and 16.9 ms zooming against the CPU's 44.1 and 60.6, the overlays 0 pixels apart, the GPU tests passing there with `ARQ_GPU_TESTS=require`, the card chosen by itself, `--safe-mode` and the crash sentinel working; X11 and Windows validated, Wayland through XWayland, macOS to try when a Mac is at hand (best effort, not blocking). The way there: R*-tree accelerates bounding-box queries and supplies candidates for picking, window/crossing selection, and object snaps; exact geometry checks remain; rstar 0.14.0 fixes a panic on editing large opened drawings (ADR 0021, 2026-11-08); the offscreen backend probe passes locally on Windows/DX12 and on the reference machine, where it selects OpenGL ES on the GT 730 rather than software Vulkan (2026-11-08); the Qt integration spike works on X11 there, both drawing straight into the widget and offscreen into a `QImage` ([results](testing/wgpu-qt-spike.md), 2026-11-09); Wayland, Windows and macOS untried; an offscreen `GpuRenderer` draws the CPU rasterizer's very segments and is checked against it, but reading the image back costs about 20 ms a frame there, so the viewport takes the direct path, overlays drawn by wgpu (maintainer, 2026-11-09); how, in four pull requests, in [ADR 0034](architecture/adr/0034-gpu-viewport-direct-path.md): the drawing kept on the GPU, the overlays as geometry; D6.1 done (2026-11-10): the viewport presents with the GPU on X11, opt-in with `ARQ_GPU_VIEWPORT`, panning and zooming at 17 ms a frame on the GT 730 against the CPU's 45–63 ms, checked against the CPU rasterizer, which got a fix for lines entering at the top edge; D6.2 done (2026-11-10): the overlays described once and drawn by both paths, the same on screen to the pixel, 20 ms a frame on the GPU against the CPU's 54–71 ms; D6.3 done (2026-11-10): the GPU on by default where a hardware adapter passes the probe, chosen in the background without delaying the start, a crash sentinel, Renderer and antialiasing in Options, `--safe-mode`, the command window told; D6.4 written (2026-11-10): Windows and macOS present through `HWND` and `NSView`, Wayland through XWayland, Automatic keeping the CPU on each until tried on real hardware with `tools/gpu_viewport_check.py`; Wayland tried in a nested weston (the GPU through XWayland, the same on screen as the CPU); Windows tried on the development laptop (2026-11-09): DirectX 12 on the UHD 630 draws as the CPU does at 16.6 ms a frame (60 Hz) against the CPU's 36–45 ms, so Automatic uses the GPU there too; OpenGL on the UHD 630 draws black and Vulkan crashes in its probe, both recorded in ADR 0034; OpenGL on an Intel adapter under Windows passed over since 2026-11-10, no surface setting making it draw, the CPU drawing when nothing else does and the command window and Options saying why; after the milestone, every card of every backend listed and probed, the discrete one tried first and the viewport drawing with the card chosen (2026-11-10, ADR 0034 "After 02.7"): Automatic takes DirectX 12 on the GTX 1050 Ti on the development laptop, and Vulkan on Intel under Windows, which closes the application in a window, is passed over too; Options › Graphics then lists the cards (Automatic, the CPU, each card with its kind) and each card's APIs, surveyed at start in the background and on demand, what cannot be chosen disabled with why (2026-11-10); `tools/gpu_viewport_check.py` now reads the composed screen on Windows and reports blank captures; macOS to try |
| 02.8 Wider entities and 3D | Polyline vertices, block contents and explode, texts; staged 3D geometry foundation and later document model (ADRs 0019 and 0014 question 4) | ◐ 3D mathematical foundation complete (PR #24); polyline vertex grips and transactional vertex edits complete (PR #35); block-reference EXPLODE complete (PR #36; attribute values kept as texts since ADR 0023 D1, PR #41); PLINE (PR #48); texts complete (ADR 0022: drawn with their letters in a built-in stroke font, transformed as a whole, one grip, content, height and rotation in Properties, TEXT and basic MTEXT commands with word wrapping; the drawing's fonts and formatted MTEXT in phase 04); blocks complete (ADR 0023); the 3D document model decided (ADR 0024: own B-rep, ACIS kept, Truck as first temporary backend); step 1, read, done: `arq-kernel` holds the B-rep with analytic and NURBS geometry, and all 75 of LibreDWG's bodies read into it and check; step 2, see, done: solids drawn in plan by their edges and isolines (ISOLINES), in blocks too; step 3, measure, done: the kernel measures volume, area, centroid and bounds by integrating over each face's boundary (maintainer, 2026-10-31), every 3DSOLID of LibreDWG's drawings measured; the document and the Python API measure a selection together, the solids inside block references included (maintainer, 2026-11-01), mirrored ones too; MASSPROP (PROPFIS) reports them with every digit that holds, in the ribbon's own 3D tab (maintainer, 2026-10-31), its Analysis group; moments of inertia and the report file done 2026-12-04; step 4, create, planned (maintainer, 2026-11-03): wireframe views first (ADR 0030, accepted 2026-11-03: the ten preset views with -VIEW and PLAN, selection and picked points in them, and the view kept in the drawing; thickness and kept zooms later; thickness done 2026-12-04 for lines, arcs, circles and points as for polylines, texts' too since 2026-12-06; zooms and pans kept in the drawing and opened on, 2026-12-04), then 4a the ACIS writer with BOX (PRISMARECT, done: saved and reread in every DWG version and DXF; ProgeCAD's check next), then 4b the other primitives in three pull requests (maintainer, 2026-11-04: WEDGE, CYLINDER, CONE, SPHERE and TORUS done), 4c EXTRUDE of closed polylines and circles (done), 4d REVOLVE by any angle (done); step 5, editing solids: 5a solids moved, turned, scaled and mirrored as a whole by their ACIS placement (done), 5b booleans owned for planar solids (maintainer, 2026-11-07; [ADR 0032](architecture/adr/0032-owned-planar-booleans.md), proposed): Truck, reviewed, fails with coplanar faces ([review and amendment](references/truck.md)), so the kernel unions, subtracts and intersects planar solids itself, in four pull requests, curved booleans later: the kernel done (`Body::union`, `intersection`, `difference`, on `arq-geometry`'s `Region` booleans), coplanar and touching faces and merged faces included, checked against Truck where it works ([comparison](testing/truck-boolean-comparison.md)); UNION, SUBTRACT and INTERSECT (UNION, DIFERENCIA, INTERSEC) done, in the 3D tab's Solid Editing group and Modify > Solid Editing, the result in the first solid chosen, nothing changed when a solid is curved or nothing would be left (maintainer, 2026-11-07), reopened, measured and audited in ProgeCAD ([evidence](testing/progecad-solid-booleans.md)); step 5b complete; shading can build on 02.7's GPU viewport, complete since 2026-11-10; what other drawings hold drawn rather than boxed (maintainer, 2026-11-27): tolerant ACIS bodies, whose vertices lie off their curves within ACIS's own tolerance, outlined by their edges alone with their topology alone checked (measuring and combining still refuse them; their isolines, which took the kernel up to half a minute for one, left out), and lights by AutoCAD's glyphs (a bulb for a point or web light, a cone toward the target for a spot, none for a distant light, drawn in plan so that they turn with the light, hidden by LIGHTGLYPHDISPLAY, a third of a metre in the drawing's units, never plotted); solids of NURBS surfaces and curves waiting on 02.15 |
| 02.9 Blocks palette | A dockable palette of the drawing's, a template's and recent blocks, with previews, the dynamic-block tag, insertion by button or drag and drop, and copying definitions between files (ADR 0025; [design brief](design/blocks-palette.md)) | ✅ PR #52 added the Drawing source as a searchable list, BLOCKSPALETTE and Ctrl+3, and synchronized palette toggles in the View tab and menu; step 2b took the mockup's layout (sources, list with each block's references, Selected block section) on new core queries `block_info` and `block_references`; step 2c added the insert options (scale, rotation, on screen) and the Insert, Edit block and New actions through INSERT, BEDIT and BLOCK; step 2d added PROPERTIES and Ctrl+1, and Layers and Properties in the Palettes group; step 3 added previews drawn in Rust, the grid of cards and block definitions in change sets (contract §6); step 4 tagged dynamic blocks with a star, listed their parameters and kept them out of the block editor; step 5 dropped blocks onto the drawing through INSERT and added Explode; step 7a added the core operation that copies a block from another document, with its nested blocks, layers, linetypes and styles, and the clash choices; step 7b added the Template source (load in the background, sample template, empty state, file drop, insert by copying); step 7c added the clash dialog (both blocks previewed, three choices) and BLOCK's check of the template's names; step 6 added the Recent source (this session's and the previous one's blocks, from the file each came from); step 8a made a double click on a block open the Edit Block Definition dialog and a grey block editor; step 8b added the blocks' context menu (Insert with options, Copy to drawing through COPYBLOCK, Redefine from template, confirmed); step 8c added RENAME (alias REN, Spanish CAMBIANOM) for blocks, with its dialog, -RENAME's prompts and the menu's Rename…; step 8d added SELECTBLOCK (Spanish SELECBLOQUE) and the menu's Select in drawing; step 8e added PURGE (alias PU, Spanish LIMPIA) for unused blocks, with its dialog, nested items, -PURGE's prompts and the menu's Purge…, completing ADR 0025 D9; the maintainer accepted the ADR (2026-10-27), independent of the 3D kernel steps |
| 02.10 Block definition dialog | BLOCK's dialog, as AutoCAD's *Block Definition* (main´tainer, 2026-10-25): name with the drawing's blocks, description, base point and objects typed or picked on screen, Retain / Convert to block / Delete the objects, Scale uniformly, Allow exploding, units, and Open in block editor; Annotative shown disabled until annotation scales (phase 04). Order: brought forward, before Blocks palette steps 8c–8e and the model-space context menu and Options (maintainer, 2026-10-26). ADR 0023 D2a records the maintainer's decisions; then two pull requests: the core (Retain and Delete, writing the description and units, reading, writing and honoring the two flags in INSERT and EXPLODE), then the dialog | ✅ ADR 0023 D2a (PR #76); the core: define_block with Retain, Convert and Delete, redefining, the record's description, units and flags, EXPLODE honoring Allow exploding (PR #77); the dialog: BLOCK opens it, -BLOCK keeps the prompts, a name in use is redefined once confirmed |
| 02.11 Block data | Each block definition carries its own data for budget tables (maintainer, 2026-10-26): category, type, material, cost and supplier; the cost has a currency from the drawing's register (maintainer, 2026-10-27). Decisions ([ADR 0027](architecture/adr/0027-block-data.md)): the data is stored inside the DWG, on the block definition (an extension dictionary with an XRECORD), so it travels with the drawing and with a copied block; it belongs to the definition, not to each reference, and a budget's quantity is the number of references (SELECTBLOCK's count); category and type are free text, suggesting the values the drawing already uses; the cost is an exact amount with its currency's decimals; the drawing's register, kept in the DWG, lists its currencies (US dollars by default), several active and one principal, picked from an ISO 4217 catalog or the user's own, so that a budget can later be broken down by currency. The Block Definition dialog shows them in an optional section, folded by default; they are edited later from the Blocks palette (Block data…) and the Properties panel, and the currencies from a Currencies dialog (CURRENCIES), without the block editor, which keeps them when it saves. Attributes stay for what differs between references (a door's code, a room's number). A library shared between drawings, and the budget table itself (quantities × cost), come later; after it, measured quantities for budget line items (perimeter, area, height, volume, weight, each in its unit, the measure each block is priced by chosen and changeable), taken from each reference, so a dynamic block's quantities follow its parameters with the parametric engine (04.1) (maintainer, 2026-10-28; ADR 0027 D7). Order: after Blocks palette step 8e; an ADR first, then the core, the Currencies dialog, the Budget data section with BLOCKDATA and the palette, and the Properties panel | ✅ ADR 0027, accepted 2026-10-29; step 2, the core: block data and the currency register kept in the DWG and checked on save, BLOCKDATA and CURRENCIES as undo steps, copied, renamed and purged with their block, and the Python API; step 3: CURRENCIES (Spanish MONEDAS) and its Currencies dialog, with the ISO 4217 catalog and the number format (thousands and decimal separators, D3a), general for the drawing and, if wanted, its own for each currency; step 4a: BLOCKDATA (Spanish DATOSBLOQUE) and -BLOCKDATA with the Block Data dialog, and the Blocks palette's Block data… and Budget data section; step 4b: the folded Budget data section of the Block Definition dialog, written with the block in one undo step; clearing a block's data at once: Clear data in the Block Data dialog and Clear block data in the palette's menu, confirmed first; step 5: the Properties panel's Block data group, edited in place for references of one block, completing ADR 0027 D8 |
| 02.12 Budget table | The budget from the drawing (maintainer, 2026-10-29; [ADR 0028](architecture/adr/0028-budget-table.md)): a dockable Budget panel and the BUDGET command (Spanish PRESUPUESTO), grouped by category with subtotals; each block's quantity is its references in model space, nested ones multiplied by the block holding them, layouts excluded; blocks without a cost listed apart, never summed; totals per currency, never mixed; the whole drawing or the selection only; export to CSV and to Excel (.xlsx, through openpyxl, MIT). Order: the ADR, the core's quantities, the panel, the export | ✅ ADR 0028, accepted 2026-10-29 |
| 02.13 Context menu and Options | The maintainer's design briefs (2026-10-22; decisions 2026-10-29, [ADR 0029](architecture/adr/0029-context-menu-and-options.md)): a right-click on model space with nothing selected opens Repeat {command} and Options…, and acts as Enter during a command; the Options dialog (OPTIONS, OP, Spanish OPCIONES), modal, showing only settings whose feature exists: language and theme, a crosshair drawn by the viewport with a live preview, the block editor's background, wheel zoom, the right-click setting. Order: the ADR, the menu, the dialog, the crosshair, zoom | ✅ ADR 0029, accepted 2026-10-31: the menu, the dialog with General, User preferences (Right-click, Zoom), `OptionsChanged`, Ctrl+Tab, the crosshair drawn by the viewport and Options › Display |
| 02.14 Basic 2D commands | So that phase 02 meets its exit criterion (create, edit, save) ([ADR 0035](architecture/adr/0035-phase-structure.md) D4, maintainer, 2026-11-10): the 2D commands a drawing needs that the code lacks (checked 2026-11-10), each with its Spanish name (ADR 0016), in the order architecture uses them: 1. RECTANG, OFFSET, TRIM, EXTEND (walls and openings); 2. FILLET, CHAMFER (corners); 3. STRETCH as a command (today only a grip mode), ARRAY, BREAK, JOIN (editing in bulk); 4. MATCHPROP; 5. ELLIPSE, SPLINE (new curves, new entities in the own model). Until 2026-11-10, 02.14 was Free Geometry, now phase 05 | ◐ RECTANG (RECTANG) done (2026-11-10): by two corners, Area (with the length or the width), Dimensions (the point picks the quarter) and Rotation (typed or by two points), previewed under the cursor, one closed polyline, the rotation, sizes and area remembered for the session as AutoCAD; its first prompt's options in two later pull requests (maintainer, 2026-11-10): Chamfer and Fillet done (2026-11-11: the corners cut or rounded, the area counting them, square with a message when they do not fit, previewed as drawn); two different chamfer distances applied as ProgeCAD 2026 applies them since 2026-11-15, the first on the side the walk from the first corner leaves each corner by, the second on the side it arrives by ([comparison](testing/commands-02-14-windows.md), the maintainer's choice); Elevation, Thickness and Width done (2026-11-11: kept in the polyline and through DWG and DXF, remembered and said as the current modes; the viewport draws the elevation in the 3D views; the width as a filled band in plan and the thickness as walls in the 3D views since 2026-11-12, [ADR 0038](architecture/adr/0038-filled-shapes.md)); OFFSET (EQDIST) in two pull requests (maintainer, 2026-11-12): lines, circles and arcs done (2026-11-12: by a distance or Through, Multiple, Undo, Erase and Layer as AutoCAD, one object picked at a time), polylines done (2026-11-12: segments and arcs moved, their corners extended outside and trimmed inside as OFFSETGAPTYPE 0, arcs that vanish dropped, refused inward past the middle, every property kept; a path crossing itself far from a corner is kept as it comes); TRIM (RECORTA) and EXTEND (ALARGA), with [multiple-object cursor selection](design/trim-multiple.md) added on the task branch (freehand and two-click fences, Fence/Crossing options, Shift for the other operation; since 2026-12-10 the mouse's drag or two clicks in empty space a crossing rectangle, as AutoCAD's implied crossing, maintainer; the same day every "Select objects" took AutoCAD's implied rectangle by two clicks, the lasso by press and drag (window, crossing, fence by Space; Options › Selection turning it off) and the typed W, C, WP, CP, F, Remove, Add and Undo, ADR 0016 D3), in two initial pull requests (maintainer, 2026-11-12): lines, arcs and circles done (2026-11-12: Quick and Standard modes as AutoCAD 2021, remembered as TRIMEXTENDMODE, Shift for the other command, Undo, TRIM's Erase; a line or arc cut in the middle becomes two, a circle the arc left), polylines done (2026-11-12: one cut in the middle leaves two, a closed one cut twice opens, an open one extends at its end segment, arcs keeping their bulge, mirrored planes too); group 1 (RECTANG, OFFSET, TRIM, EXTEND) complete; Quick TRIM/EXTEND edge lookup optimized on `fix/trim-extend-quick-index` (spatial candidates, conservative ray/circle bounds, exhaustive equivalence and diagnostic benchmarks; validated on the reference machine 2026-11-15: TRIM 124 ms → 10 µs and EXTEND 136 ms → 7 µs with 100,000 lines, [benchmarks](testing/reference-machine/2026-11-15/benchmarks.txt)); group 2, FILLET (EMPALME) and CHAMFER (CHAFLAN), in two pull requests (maintainer, 2026-11-13): two lines, and for FILLET a line and an arc, done (2026-11-13: radius, distances or length and angle, Trim mode shared as TRIMMODE, Shift for a sharp corner, Multiple and Undo; the joint takes the first object's properties), polylines done (2026-11-13: the Polyline option cuts every corner between straight segments at once, saying how many were too short, and two segments of one polyline cut the corner they share); group 2 complete; group 3 begun: STRETCH has an [initial 2D delivery](design/stretch-command.md) on the task branch (line endpoints and polyline vertices, crossing rectangles, displacement, atomic undo/redo; crossing polygons (CP) added on `feature/stretch-crossing-polygon`, with concave-contour selection, combined areas and atomic undo; Top view only, live partial previews implemented on `feature/stretch-live-preview` for supported shapes (development edit ratio 1.00521; [measured on the reference machine 2026-11-19](testing/reference-machine/2026-11-19/): edit 0.997, CPU cursor frames 4.2 → 6.9 ms with 100 lines stretched, GPU frames unchanged; a 402-corner crossing polygon previewed at about 250 ms a cursor move, its validation repeated per entity, until #213 validated it once (16 ms on the CPU, 11 ms on the GPU), [stretch cases](testing/reference-machine/2026-11-19/stretch-cases.txt)); partial standalone arcs compared in ProgeCAD on Windows (2026-11-15: the arc keeps its sagitta; [evidence](testing/stretch-arcs-windows.md)), the rule approved by the maintainer the same day (a zero chord refused with a message), implemented in PR #200 (2026-11-20: sagitta-preserving partial circular arcs, shared preview/commit, retained plane and metadata, atomic refusal and undo/redo; [Windows local validation](testing/stretch-partial-arcs-windows.md)); accepted on the reference machine 2026-11-23 (100 partial arcs previewed at 5.3 ms a CPU cursor frame and at the display's rate on the GPU, the controls within 3.1%, [report](testing/reference-machine/2026-11-23/stretch-partial-arcs.txt)); a new independent native reopening remains a follow-up); BREAK (PARTE) has an [initial lines/arcs/circles delivery](design/break-command.md) on `feature/break-curves` (projected break points, First point, atomic undo/redo, Top view; open lightweight polylines implemented on `feature/break-polylines` (straight/bulged segments, projected cuts, interpolated variable widths, atomic undo/redo); closed paths compared in ProgeCAD on Windows (2026-11-15: the span between the points' parameters removed, whatever their order, the polyline opened; [evidence](testing/break-closed-polylines-windows.md)), ProgeCAD's rule approved by the maintainer the same day; closed lightweight polylines implemented 2026-11-17 with parameter-order traversal, one open result keeping its ID, equal-point opening, signed bulges and interpolated/normalized widths, atomic undo/redo and B1-B11 regression coverage; independently reviewed with STRETCH on 2026-11-23, both matching their designs, a locked layer's message and STRETCH's displacement default fixed ([review](testing/stretch-break-review.md))); JOIN (UNIR) in two pull requests (maintainer, 2026-11-15, [design](design/join-command.md)): lines and arcs done (2026-11-15: a source line takes collinear lines, a source arc arcs of its circle, gaps filled, counterclockwise, the circle on a full turn, Close, many at once grouped as AutoCAD, the source's id and properties kept, what cannot join discarded and counted), polylines done (2026-11-17: an open polyline as source chains the lines, arcs and polylines touching its ends, turned round as needed; many at once, chains of touching ends become polylines, collinear lines alone a line, arcs of one circle alone an arc or the circle; each segment keeps its widths, a chain back to its start closes; the widths, closing and branches to confirm in ProgeCAD, compared in ProgeCAD on Windows 2026-11-20: J4, J6, J7 the same, J3's joined line taking the polyline's width to match (done 2026-11-22: lines and arcs chained onto a polyline of one width take it), J5's first vertex kept, [evidence](testing/commands-02-14-windows.md)); ARRAY has an [initial non-associative rectangular delivery](design/rectangular-array.md) on `feature/array-rectangular` (rows, columns, signed spacing, oriented axes, independent copies, atomic undo/redo; live orientation preview implemented on `feature/array-rect-preview` (shared native placement, read-only cached-scene contours, explicit partial-preview budgets/status, cancel cleanup, high-DPI handling; accepted on the reference machine 2026-11-26, at most 28.7 ms a CPU cursor frame and the display's rate on the GPU, [report](testing/reference-machine/2026-11-26/arrays.txt)); Linux internal validation; compared in ProgeCAD on Windows (2026-11-15: the same copies in DWG and DXF, zero spacing and over 100,000 cells refused as designed; [evidence](testing/array-rectangular-windows.md), which also found our DXF writer's polyline widths to fix); independent polar arrays implemented 2026-11-20 on `feature/array-polar` ([design](design/polar-array.md)): signed full/partial fills, optional item rotation, explicit group base when not rotating, atomic undo/redo and synthetic persistence checks; Linux internal validation; accepted on the reference machine 2026-11-26 (9,900 copies on screen in 123-130 ms, 99,000 in 657-707 ms, [report](testing/reference-machine/2026-11-26/arrays.txt)); independent path arrays implemented on `feature/array-path` ([design](design/path-array.md)): true-length Divide on lines/arcs/open bulged polylines, explicit base, relative alignment with outgoing corner tangents, originals/guide retained, atomic undo/redo; Linux internal validation; accepted on the reference machine 2026-11-23 (10,000 copies on screen in 129-141 ms, 100,000 in 613-697 ms, [report](testing/reference-machine/2026-11-23/path-array.txt)); associative arrays as AutoCAD keeps them ([ADR 0044](architecture/adr/0044-associative-array.md), proposed; maintainer, 2026-11-23: read and shown first, rectangular first, from ProgeCAD's samples, [to make on Windows](testing/assoc-array-samples-windows.md))); the delivered commands compared in ProgeCAD on Windows (2026-11-15: 22 of 26 cases the same in DWG and DXF; RECTANG's two chamfer distances applied the other way round, to match ProgeCAD by the maintainer's choice; [evidence](testing/commands-02-14-windows.md)) MATCHPROP (IGUALARPROP), group 4 (maintainer, 2026-11-17, [design](design/matchprop-command.md)): the basic properties (color, layer, linetype, linetype scale, lineweight, transparency, thickness) and a polyline's uniform width and linetype generation done (2026-11-17: Settings in a Property Settings window remembered for the session, one undo step per selection of destinations, locked targets left, nothing written when they match; compared in ProgeCAD on Windows 2026-11-20: M1 the same, M2's per-vertex widths and M3's varying width kept as ours, [evidence](testing/commands-02-14-windows.md)); texts' special properties done (2026-11-17, option A: style, height, width factor and oblique angle between texts and attributes, style and height with an MTEXT, never the justification or rotation; compared in ProgeCAD on Windows 2026-11-20: M4, M5 the same, ProgeCAD also giving the rotation (M6) while ours never does, by the maintainer's choice); the rest that saves well done (2026-12-02, maintainer: plot style, material and shadow display; a hatch's pattern, angle and scale, the target's pattern keeping its origin; a table's and a multileader's style; Dimension, Viewport and Center object listed greyed with the reason, until 04.3, 04.5 and center marks); ELLIPSE (ELIPSE), group 5 (maintainer, 2026-11-17, option A; [ADR 0040](architecture/adr/0040-ellipse.md), [design](design/ellipse-command.md)): delivery 1 done (2026-11-17: by an axis and the other's distance, Center, Rotation, Arc by angles, Parameter or Included angle, following the cursor; the ellipse an exact shape in the drawing, snapped to its center, ends, middle, quadrants and nearest point, moved, turned, scaled and mirrored whole, its box exact; nothing drawn changes; compared in ProgeCAD on Windows 2026-11-20: EL1–EL4 the same, [evidence](testing/commands-02-14-windows.md)); the ellipse as an editable curve in four pull requests (maintainer, 2026-11-20, [ADR 0041](architecture/adr/0041-ellipse-curve.md)): the curve done (2026-11-20: `Geometry2::Ellipse`, exact intersections with every curve, the Intersection, Perpendicular and Tangent snaps, crossings by the curve, TRIM cutting at it again), TRIM, EXTEND and BREAK of ellipses done (2026-11-20: a whole one cut twice the arc left, an arc cut in the middle two, an arc grown round its ellipse, broken as a circle when whole; the ellipse bounding EXTEND and seen by fences; reached by a curve of its own, `Entity::plan` unchanged; compared in ProgeCAD on Windows 2026-11-20: EL5–EL9 the same, [evidence](testing/commands-02-14-windows.md)), grips and Properties in two pull requests (maintainer, 2026-11-20): the plan geometry done (2026-11-20: an ellipse in the plan owned by the model, checked on save, moved by STRETCH as a circle or an arc; compared in ProgeCAD on Windows 2026-11-20: EL10 and EL11 the same, a whole ellipse moved when the window holds its center; ProgeCAD reshaping an arc stretched by one end (EL12), which ours refuses, kept by the maintainer's choice), grips and Properties done (2026-11-20, as AutoCAD: the center moving it, an axis end setting its semi-axis, the longer becoming the major, an arc's ends sliding along it; Properties editing the center, radii, ratio and an arc's angles from the major axis, showing its major axis, ends, length and area; the angles and grips to confirm in ProgeCAD), JOIN of one ellipse's arcs done (2026-11-22: a source elliptical arc taking its ellipse's arcs counterclockwise, gaps filled, the whole ellipse on a full turn, Close, many at once grouped by ellipse, never chained into a polyline; EL13–EL15 the same as ProgeCAD on Windows 2026-11-23, [evidence](testing/commands-02-14-windows.md#elliptical-arcs-joined-spline-and-the-spline-as-a-curve-2026-11-23)), the ellipse as an editable curve complete but OFFSET; SPLINE (SPLINE), group 5 (maintainer, 2026-11-22, [ADR 0042](architecture/adr/0042-spline.md)): the exact shape done (2026-11-22: a spline in the plan one shape, drawn by the codec's own chords, snapped to its ends and nearest point, moved, turned, scaled and mirrored whole, its drawn box exact and the entity's its control points', by the maintainer's choice), the command by Fit and CV in two pull requests (maintainer, 2026-11-23): the making done (2026-11-23: the cubic through fit points as AutoCAD fits it, by Chord, Square root or Uniform knots, with or without end tangents, periodic when closed; by control vertices of degree 1 to 10, periodic when closed; the fit points kept with the control points; a spline of fit points alone, as DWG keeps one, drawn as the curve through them, no longer as segments between them), the SPLINE command done (2026-11-23: Fit with Knots, start and end Tangency, Undo and Close; CV with Degree, Undo and Close; the method, knots and degree remembered for the session; following the cursor; [design](design/spline-command.md), compared in ProgeCAD on Windows 2026-11-23: SP1, SP4, SP5 the same; SP3's closed fit spline, which ProgeCAD read from our DXF as open, written as ProgeCAD does since 2026-11-23, its first fit point repeated; [evidence](testing/commands-02-14-windows.md#elliptical-arcs-joined-spline-and-the-spline-as-a-curve-2026-11-23)), the spline as an editable curve in five pull requests (maintainer, 2026-11-23, [ADR 0043](architecture/adr/0043-spline-curve.md)): the curve done (2026-11-23: `Geometry2::Spline`, `Geometry2` no longer `Copy`; its length, intersections with every curve, the Intersection, Perpendicular and Tangent snaps, crossings by the curve, TRIM cutting at it and EXTEND reaching it; SC1–SC3 the same as ProgeCAD on Windows 2026-11-23; SC4's EXTEND of a spline to adopt ProgeCAD's straight extension along the end tangent), TRIM and BREAK of splines done (2026-11-23: cut exactly by knot insertion, a closed one cut twice the open piece left, an open one cut in the middle two, the pieces by their vertices; fences and Quick TRIM seeing them; EXTEND refusing a spline until 2026-11-24, when it took ProgeCAD's rule from SC4, straight along the end tangent; SC5 the same as ProgeCAD), plan geometry, STRETCH, grips and Properties in two pull requests: the plan geometry done (2026-11-23: a spline in the plan owned by the model, checked on save by its data, its box still its control points'; STRETCH moving fit points and fitting again, or moving vertices; SC7 the same as ProgeCAD, SC6's vertex stretched kept as ours), grips and Properties done (2026-11-23, as AutoCAD: fit points or its own vertices as grips, a fit point moved fitting again, a vertex moved with its copies; Properties showing its method, degree, closing, knots and length, and one point chosen by its number editable; to check by hand on Windows), JOIN of splines done (2026-11-23: a source spline taking the splines touching its ends, turned round as needed, all raised to the highest degree, their knots run on; many at once by chains; closed on coming back to its start; SC10 the same as ProgeCAD, SC8 and SC9 kept as ours; since 2026-11-24, as AutoCAD, lines, arcs, elliptical arcs and open polylines joined onto a spline too, cases SC14–SC15), OFFSET of ellipses and splines done (2026-11-23: a cubic spline by its vertices within a millionth of the curve's size of the exact offset, refused inward past the tightest bend and, for now, for a spline with a corner; SC11–SC13 compared: ours 10 to over 100 times closer than ProgeCAD's, [evidence](testing/commands-02-14-windows.md#elliptical-arcs-joined-spline-and-the-spline-as-a-curve-2026-11-23)), the spline as an editable curve complete, and with it the ellipse (EXTEND of a spline and the OFFSET of one with a corner waiting on ProgeCAD) |
| 02.15 Owned booleans | UNION, SUBTRACT and INTERSECT of every kind of solid by the owned kernel, no external kernel (maintainer, 2026-11-07; [ADR 0033](architecture/adr/0033-owned-booleans-milestone.md), proposed): in the order architecture needs, planar solids, planes with cylinders and cones, spheres and tori, curved with curved, NURBS; intersection curves exact where conics, fitted NURBS between curved surfaces; each delivery with exact architecture cases, volume identities, Truck where it works and ProgeCAD | ◐ delivery 1, planar solids, done (ADR 0032: #133, #137, #139, the codec's DWG 2000 voids #138); delivery 2, planes with cylinders and cones, in four pull requests: the 2D booleans with curved edges done (`CurvedRegion`: segments, ellipse arcs and the graphs a plane leaves on a cylinder or cone, kept exact), planes with cylinders in general position done (round holes, columns through slabs, ellipses where boxes cut columns askew), 2.3 in three (maintainer, 2026-11-07): flush columns and holes, columns standing on slabs and merged faces done (2.3a), cones done (2.3b, 2026-11-10: with flat-faced solids, pointed or cut short, flush too; ellipses exact, parabolas and hyperbolas as rational quadratic NURBS edges written to ACIS), cylinders on parallel axes done (2.3c, 2026-11-16: round columns side by side, one through another, a tube, stacked and overlapping on one axis, lying down; their sides crossing in exact lines along the axes, coaxial ones bounded by their ends; columns touching along a line unite as two solids, as boxes touching along an edge do; each volume exact against the circles' lens; columns stacked on one axis keep a circle on their side where they met, coincident cylindrical faces not merged yet; cones with cylinders or cones, and axes at an angle, still delivery 4); the commands taking cylinders and cones done (2.4, 2026-11-16: UNION, SUBTRACT and INTERSECT take them, spheres, tori, free forms and curved faces meeting otherwise refused with nothing changed; [ProgeCAD](testing/progecad-curved-booleans.md) reopened, measured and audited the results in DWG 2000, 2018 and DXF, [Truck](testing/truck-boolean-comparison.md) compared); delivery 2 done; delivery 3, spheres and tori, in four pull requests (maintainer, 2026-11-24): spheres with planes done in the kernel (3.1, 2026-11-30: a sphere's face split in its stereographic image, where a plane's section is an exact circle; domes, zones, voids and spheres less a corner exact; the commands from 3.4), tori across or along their axis done (3.2, 2026-12-06: two circles round the axis or round the tube, lines in its two angles; a plane at an angle refused), spheres and tori with coaxial cylinders and cones done (3.3, 2026-12-10: their circles round the axis, and where they only touch, a dome on a drum among them, the touching circle's sliver; [ADR 0033](architecture/adr/0033-owned-booleans-milestone.md)), then the commands with Truck and ProgeCAD (3.4); a torus cut at an angle to its axis waits for delivery 4 |
| 02.16 Object snaps as AutoCAD's | Drawing on what is drawn as in AutoCAD (maintainer, 2026-12-06), beyond today's eight snaps (endpoint, midpoint, center, quadrant, intersection, perpendicular, tangent, nearest): node, insertion, extension, parallel, apparent intersection and geometric center; the one-shot overrides typed or picked from the Shift + right-click menu, From and Mid Between 2 Points among them; object snap tracking (OTRACK), points acquired by hovering and the alignment paths they give; AutoSnap's marker, tooltip, magnet and aperture as AutoCAD shows them; the Drafting Settings window's Object Snap tab (DSETTINGS, OSNAP), F3 and F11 | ✅ In five pull requests (maintainer, 2026-12-07): 1. Node, Insertion and Geometric center; 2. the Shift + right-click menu, with From and Mid Between 2 Points; 3. the Drafting Settings window's Object Snap tab, the running snaps kept in the user's profile as AutoCAD keeps OSMODE, not in the drawing; 4. object snap tracking (F11) with Extension and Parallel; 5. apparent intersection in the 3D views and AutoSnap's marker, tooltip and magnet. 1 done (2026-12-07): Node on point objects, blocks' too, a point snap; Insertion (a block reference's, its attributes', a text's justification point, an MTEXT's) and Geometric center (the exact centroid of what a closed polyline, its arcs included, or a closed spline in the plan encloses) of the object under the cursor, wherever their point is, as Center; the object's own, not what a block holds; running, typed for one point and in the 3D views (ID); AutoCAD's glyphs; to compare with ProgeCAD on Windows; 2 done (2026-12-07): Shift or Ctrl + right-click at a point prompt opens the object snap menu in AutoCAD's order (From, Mid Between 2 Points, the snaps with their markers, None), an item typed on the command line as if typed; FROM (a base point, then an offset, typed relative to it or picked) and M2P (MTP) at any point, distance or angle prompt, snaps and ORTHO working in their own prompts, not nested, not in ID's space; NON for one point without snaps; anywhere else Shift + right-click is a right-click; 3 done (2026-12-07): DSETTINGS (DS, SE, OS, OSNAP; Tools > Drafting Settings) opens Drafting Settings at its Object Snap tab, Object Snap On (F3) and the eleven snaps with their markers in AutoCAD's two columns, Select All, Clear All; the status bar's snap menu and the Shift + right-click one end with it, opening it without ending the command running; however they change, F3 included, the running snaps are kept in the user's settings, as their keys, and come back at the next start; 4 done (2026-12-07): object snap tracking (F11, the status bar, Drafting Settings; on at first, kept in the user's settings): resting on a snap point acquires it (up to seven, let go at the command's end), its horizontal and vertical paths take the point, two crossing give their crossing, dotted, with AutoCAD's tooltip; Extension past a line's end or round an arc's circle and Parallel through the last point, running or typed; in the plan's point prompts, not yet ID's points in space nor the 3D views; 5 done (2026-12-07): Apparent intersection (APP), in the plan where two cross, in the 3D views (ID) on the nearer one where they seem to cross, exact between straight edges and with circles' arcs, refined between two arcs; AutoSnap's marker, magnet, tooltip (boxed, in the theme's tooltip colors) and aperture box, with the marker's and the aperture's sizes, in Options > Drafting, the user's; Tab and Shift + Tab step through the snaps under the cursor, in the plan and in space; the extended apparent intersection and tracking in space later |
| 02.17 Polar tracking | Polar tracking as AutoCAD's (maintainer, 2026-12-06): the increment angle and additional angles (POLARANG, POLARADDANG), measured from the axes or from the last segment, the tracking path with its distance and angle shown, F10 and the status bar; tracking working with object snap tracking (02.16) and ORTHO as AutoCAD's; the Drafting Settings window's Polar Tracking tab. PolarSnap, stepping along a path by POLARDIST, moved to 02.18, where AutoCAD has it, a kind of snap (F9) (maintainer, 2026-12-07) | ✅ In two pull requests (maintainer, 2026-12-07): 1. polar tracking on (F10, the status bar, on at first, ORTHO and it turning each other off), the increment from the status bar's menu (AutoCAD's eight and 1°, 90° at first), the dotted path from the last point with `Polar: 70 < 90°`, a typed distance along it, crossings with object snap tracking's paths, kept in the user's settings; 2. the Drafting Settings window's Polar Tracking tab: additional angles, measured from the last segment, object snap tracking along every polar angle. 1 done (2026-12-07); 2 done (2026-12-08): the Polar Tracking tab before Object Snap, opened by the POLAR menu's Tracking Settings; any increment typed; up to ten additional angles, each tracked alone, typed and added with Add or Enter, Delete, each turned off and on alone, in the tab and in the POLAR menu (maintainer, 2026-12-10); object snap tracking along every polar angle while polar tracking is on; angles absolute or relative to the command's last segment (`Relative Polar: 10 < 90°`); kept in the user's settings |
| 02.18 Grid and snap | The grid and the snap as AutoCAD's (maintainer, 2026-12-06): GRID (spacing, major lines, adaptive density, beyond the limits or not, follows the view), SNAP (rectangular or isometric, its own spacing, or PolarSnap stepping along polar tracking's paths by POLARDIST, from 02.17, maintainer, 2026-12-07), F7 and F9 and the status bar, kept per drawing as AutoCAD keeps them (GRIDMODE, GRIDUNIT, SNAPMODE, SNAPUNIT, SNAPSTYL…), drawn by both renderers within the reference machine's budget; the Drafting Settings window's Snap and Grid tab | ✅ Decided (maintainer, 2026-12-10): a new drawing as AutoCAD's template, the grid on and the snap off; minor lines faint and a major one every GRIDMAJOR (5), adaptive; isometric complete, F5 and ISODRAFT cycling the planes, the crosshair and ORTHO following them; the grid on the XY plane in every view, hidden when the plane is seen edge on. In four pull requests: 1. the settings kept in the drawing's `*Active` viewport as AutoCAD keeps them, no edit and no undo step, and the Python API (`CadGridSnap`, `CadDocument.grid_snap`, `set_grid_snap`, `limits`) (done, #365); 2. the grid drawn by both renderers, F7, the status bar and GRID (done, #367): under the drawing, the CPU painting it on the background and the GPU in a pass of its own before the scene it keeps; minor lines from the background's color a little towards the contrasting one and major ones twice as far, crisp where they are level or upright and antialiased hairlines where slanted (the CPU's isometric grid through tiny-skia's strokes cost 3.6 times the frame, as hairlines 1.2 times; in plan 1.04, on the development machine); beyond the limits at first, as AutoCAD's GRIDDISPLAY 3 since 2018; GRID's options but a spacing typed as a multiple of the snap's (`2X`); the status bar's GRID switch and F7, for the active drawing; Grid in the viewport controls' `[–]` menu; 3. the snap, rectangular and isometric, and PolarSnap (POLARDIST and SNAPTYPE in the user's settings, as AutoCAD keeps them), F9, SNAP, F5 and ISODRAFT (in review): the cursor taken to the snap's nearest point, from its base and turned by its angle, or the isometric triangular lattice, the Y spacing apart; object snaps still found under the cursor itself, and first; PolarSnap stepping by POLARDIST (the snap's X spacing where 0) along the tracking path the cursor is on, from its origin, the cursor free off the paths; the crosshair drawn at the snapped point while a point is asked for, and along the snap's turned axes or the isometric plane's, ORTHO along them too, typed distances included; the status bar's SNAP (F9, its right click choosing Polar Snap or Grid Snap) and ISODRAFT (its right click choosing the plane, F5 stepping Left, Top, Right); SNAP (ON/OFF/Aspect/Style/Type, AutoCAD's Legacy left out), ISODRAFT and ISOPLANE (done, #369); 4. the Drafting Settings window's Snap and Grid tab (done, #373): first of the three, as AutoCAD's; the snap on, its X and Y spacing (kept equal if asked), the polar distance, the snap type (grid snap, rectangular or isometric, or PolarSnap), the grid on, its X and Y spacing, a major line every so many, adaptive, subdividing, beyond the limits, following the dynamic UCS; what does not apply disabled, as AutoCAD's (the X spacings when isometric, the polar distance but for PolarSnap); AutoCAD's Grid style group (dots) left out, the grid being drawn with lines; with no drawing open, only the snap type and the polar distance, the user's; opened by the GRID and SNAP switches' right-click menus too |
| 02.19 Model space overlays | Controls over the drawing as AutoCAD's and Open CAD Studio's (maintainer, 2026-12-09, proposal C of the canvas mockups; [ADR 0050](architecture/adr/0050-model-space-overlays.md), accepted): the viewport controls `[–][view · projection][visual style]` top left with their menus; the view cube top right, its faces named in the interface language, the current view in orange, the compass and the WCS selector; a custom view tag; the vertical navigation bar (Home, Pan, Zoom Extents, Orbit); the custom mark for what the user makes; done before 02.18 (maintainer, 2026-12-09) | ✅ Complete (2026-12-10), in five pull requests: 1. the custom mark, in POLAR's menu and tab (done, #353); 2. the overlay's polygons, and its pictures placed by an affine map (a slanted name, an icon), in both painters (done, #354); 3. the view cube and the navigation bar with the presets, PAN, and NAVVCUBE and NAVBAR with the View menu's items to show or hide them (done; the change of view is not animated yet: that needs the free view direction of delivery 5); 4. the viewport controls and their menus, Perspective and the styles not built yet disabled and marked "Coming later", and VPCONTROL and UCSICON (ON/OFF) with the View menu's items to show or hide the controls and the world axes (done; Grid joins `[–]`'s menu with 02.18); 5. in two: 5a, a free view direction kept in the drawing, the custom view tag and the bracket's mark, the cube's edges and bottom corners, and the animated change of view (done, #363); 5b, orbit (3DORBIT), the Orbit button and dragging the cube (done, #368). Left for later, as ADR 0050 says: named custom views (taken up by [ADR 0051](architecture/adr/0051-named-views.md), 2026-12-10: in the drawing's VIEW table, the view panel's Custom views and `-VIEW`'s ?, Delete, Restore and Save; in review), viewport configurations (VPORTS; taken up by [ADR 0052](architecture/adr/0052-model-viewports.md), 2026-12-11: tiled viewports in the drawing, each with its own view, grid and snap, AutoCAD's twelve layouts, in three deliveries; 1, the core and the Python API, done, #378; 2, the window and the layouts' bracket, in review), perspective, the visual styles other than wireframe, free orbit (3DFORBIT) and the coordinate system selector's other entries |
| 02.20 Visual styles | The viewport controls' disabled visual styles, built as AutoCAD's (maintainer, 2026-12-14; [ADR 0057](architecture/adr/0057-visual-styles.md), proposed), in four deliveries, each on both the GPU and the CPU: 1, faces (solids, regions, bodies and surfaces triangulated in the kernel; 3DFACE, meshes, thickness walls and caps), a depth buffer and Shaded, with `VSCURRENT`, `SHADEMODE` and a Visual Styles group in the View tab; 2, Shaded with Edges; 3, Hidden, with silhouettes; 4, X-Ray. Later: Realistic, Conceptual, Shades of Gray, Sketchy, the Visual Styles Manager and `SHADEPLOT` | ◐ deliveries 1 to 4, on the GPU and the CPU: Shaded, Shaded with Edges, Hidden with its silhouettes, and X-Ray. X-Ray kept in new drawings by AutoCAD's object (delivery 5; to validate in AutoCAD and ProgeCAD). Pending: the reference machine's rows (D8) |
| 02.21 Palette layout and custom palettes | Palette Settings in two pages (maintainer, 2026-12-14; [ADR 0058](architecture/adr/0058-palette-layout-and-custom-palettes.md), proposed): where each palette goes around the viewport, its size (docked: its side's thickness only; floating: width and height) and a live preview; custom palettes as AutoCAD's tool palettes, listed with the built-in ones. Three deliveries: the layout, custom palettes, then adding tools by dragging and export/import; the hatch tool with 04.4 | ◐ Delivery 1: the Location column, the four sides, side thickness with fixed separators along a side, the editable preview, Reset, and the dialog's two pages (ADR 0058 D10). Delivery 2: custom palettes with command, block, text and separator tools, view options, palette groups, kept in the user's file, and `CUSTOMIZE` (D11); at first every palette a tab, Layers and Budget floating (D12) |
| 02.22 Layers and Properties groups, dropdown lists | The Home tab's Layers and Properties groups as AutoCAD's: their lists change the selected objects (the current values with nothing selected), the lineweight settable in the Properties palette, samples and layer states in the lists, the layer tools; every dropdown 10 rows with a scroll bar, set per list in Interface Settings › Predefined Lists; the user's own lists of values, in Interface Settings › Custom Lists, for the block data's fields, which become seven with Subcategory and Model (maintainer, 2026-12-14; [ADR 0060](architecture/adr/0060-layer-and-properties-groups-and-dropdown-lists.md), proposed). Nine deliveries. Delivery 1 done: every dropdown opens with 10 rows and a scroll bar (the application's style). Delivery 2 done: an object's own lineweight, set in the Properties palette and the ribbon. Delivery 3 done: the lists follow the selection. Delivery 4 done: each lineweight and linetype with its line, *Other…* and *Lineweight Settings…*, a layer's states clicked in its row. Delivery 5 done: the eleven layer tools (`LAYOFF`, `LAYISO`, `LAYMCUR`…), in two rows under the layer list and in Format › Layer Tools. Delivery 6 done: Interface Settings › Predefined Lists, where each dropdown is given its rows, scroll bar, width, search field, samples and order. Delivery 7 done: Subcategory and Model in the block data, and the budget grouped by category and subcategory, with a Model column; and, asked for while it was built, each block's Code, unique in the drawing (ADR 0027 D9), and the budget's item numbers. Delivery 8 done: the user's own lists of values, kept in the drawing and made in Interface Settings › Custom Lists (`LISTS`), and the block data's fields that use one chosen from it. Delivery 9 done: the user's library of lists for every drawing, lists that depend on another (a category's subcategories), and lists to and from CSV and Excel. | ◐ |
| 02.23 Dynamic Input | Coordinates and values typed beside the cursor as in AutoCAD (maintainer, 2026-12-15): X, then Y, then Z, by the comma or Tab, without looking at the command line | ◐ designed in [ADR 0062](architecture/adr/0062-dynamic-input.md), proposed (maintainer's choices, 2026-12-15): on by default (`DYNMODE` 3, F12), Tab as AutoCAD's (snaps until a value is typed, then the next field, locking it), the next points relative (`DYNPICOORDS` 0); first, AutoCAD's `#` and `*` prefixes read at the command line and a dropped Z said (in review); then three deliveries: pointer input, dimensional input, dynamic prompts; delivery 1, pointer input, done: the fields beside the cursor, F12 and DYN with the chosen icon, `DYNMODE`, `DYNPICOORDS` and `DYNPIFORMAT`, the Dynamic Input tab; delivery 2, dimensional input, done: the length and the angle on the rubber band and at grips, the angle 0 to 180 on the cursor's side, the values locked by Tab holding the cursor; delivery 3, dynamic prompts, in review: the command's prompt beside the cursor (`DYNPROMPT`), its options with the Down arrow, and the tooltips' size and transparency (`TOOLTIPSIZE`, `TOOLTIPTRANSPARENCY`, `DYNTOOLTIPS`) |
| 02.24 Start page | A start page at start-up, as a tab of its own (maintainer, 2026-12-20; [ADR 0063](architecture/adr/0063-start-page.md), accepted): open, New Drawing and its templates, help and the release notes, no advertising; the recent drawings with their previews, pinned, searched, as thumbnails or a list; manuals and references, empty until they exist. In four deliveries: the page with the list; previews read in the background; the preview written on save; the manual and videos as they exist | ◐ deliveries 1 to 3: the page as its approved board, with the drawings' previews read in the background, and each DWG saved with its preview |
| 02.25 Recent Files in the quick access toolbar | A Recent Files button after Open, there by default, that opens the recent drawings as a list (maintainer, 2026-12-21; [ADR 0065](architecture/adr/0065-recent-files-in-the-quick-access-toolbar.md), accepted): the list of File › Open Recent and the start page, pinned first, then up to 10, with thumbnails, search, sort, removal and a notice for a missing drawing. In two deliveries: the button and the list; the thumbnails, after the start page's previews | ◐ delivery 1 built: the button and the list, without thumbnails |
| 02.26 Points, DIVIDE, REGION and BOUNDARY | AutoCAD's commands, with its workflows (maintainer, 2026-12-22; [ADR 0066](architecture/adr/0066-points-divide-region-boundary.md), proposed): POINT and the point style (PDMODE, PDSIZE, the Point Style dialog), DIVIDE and MEASURE with their Block option, REGION from closed loops (written in ACIS, DELOBJ) and BOUNDARY by a point inside, with islands, as polylines or regions; lines, arcs, circles and polylines first, ellipses and splines in REGION and BOUNDARY once the ACIS writer writes NURBS | ◐ designed (ADR 0066, proposed); deliveries: POINT and the point style done (2026-12-22: POINT, MULTIPLE for Multiple Points, PTYPE's Point Style dialog, PDMODE and PDSIZE; every point drawn as its figure, sized in units or by the view and following the zoom at once; Home › Draw's slide-out panel, Draw › Point and Format › Point Style…; to check in ProgeCAD), DIVIDE and MEASURE done (2026-12-22: DIVIDE and MEASURE (GRADUA) by true length on lines, arcs, circles, ellipses, polylines and splines, with Block and its alignment, one undo step, the marks the Previous selection; in the Draw slide-out panel and Draw › Point; to check in ProgeCAD), REGION done (2026-12-22: a region per closed loop of closed polylines and circles, or of lines, arcs and open polylines joined by their ends; loops that cross themselves rejected; written in ACIS as AutoCAD's; DELOBJ 0 or 1, followed by EXTRUDE too; in the Draw slide-out panel and Draw › Region; to check in ProgeCAD), BOUNDARY on the command line done (2026-12-22, delivery 5a: the loop round each point picked, the objects split where they cross, with islands, as closed polylines with their arcs or as regions on the current layer, the objects kept, one undo step; -BOUNDARY's prompts and Advanced options; in the Draw slide-out panel and Draw › Boundary…; to check in ProgeCAD), the Boundary Creation dialog done (2026-12-22, delivery 5b: AutoCAD's fields and flow, Pick Points, and Select Objects as HATCH's for the closed objects themselves, the boundary set with New; -BOUNDARY keeps the prompts) |
| 02.27 Ribbon names and help popups | Names on the large icons only, the small ones and their lists as icons alone, and a popup on every icon with its name, what it does and its command (maintainer, 2026-12-22; [ADR 0067](architecture/adr/0067-ribbon-names-and-help-popups.md), accepted); the rule for every icon added later. Three deliveries: the popup with its texts; Break, Join, Move, Copy and Associative drawn again; the names | ✅ built in three deliveries (2026-12-23): the popup, the icons, the names |
| 02.28 Interface font | The interface's font 15 % smaller on a monitor of Full HD or less, today's on a larger one, and a Font section in Options to choose its family and size, for the whole interface and for each part of it (maintainer, 2026-12-22; [ADR 0068](architecture/adr/0068-interface-font.md), accepted). Two deliveries: the general font; by section | ◐ both deliveries built; the second to be measured on the reference machine (ADR 0068) |

## Phase 03 — DWG/DXF ◐

Exit: a documented compatibility matrix and no known silent losses in the
cases covered. Module M02. Decision: [ADR 0017](architecture/adr/0017-dwg-dxf-engine-strategy.md);
detail: [DWG/DXF interoperability](DWG_DXF_INTEROPERABILITY.md).

| Milestone | Content | Status |
|---|---|---|
| 03.1 Engine on AcadRust | AcadRust 0.6.4 from crates.io behind `arq-document`; corpus and tests green | ✅ (since 2026-10-28 AcadRust 0.6.8 plus post-release fixes, patched from our fork: ADR 0017's log) |
| 03.2 opencadcodec's improvements | One by one with regression drawings: geometric constraints first, then fidelity fixes and diagnostics; kept in our AcadRust fork | ✅ every measured difference checked and the right ones brought in (R2004 lofted surfaces); the fork's wrong readings replaced by keeping objects verbatim; R11 linetypes, TOLERANCE in DXF and our own RAY and ACIS checks fixed; LibreDWG regression reads and round trips covered; same-version R2000 TABLESTYLE-owner preservation is corrected in fork bd369d9, with genuine-downgrade and other loss guards retained ([evidence](testing/r2000-table-style-preservation.md)) |
| 03.3 Data protections | Damaged files reported, safe save with read-back validation, no silent loss on version conversion, regression drawings | ✅ damaged files refused or recovered and marked; saves read back and checked; losses asked before saving; regression drawings made by the tests |
| 03.4 Compatibility matrix | By version, entity and operation; dynamic blocks, constraints, ACIS, Xrefs, tables, dimensions, hatches, custom BIM objects | ◐ reproducible integrated-core read/safe-save report (`tools/compatibility_matrix.py`); initial 30-file run: DWG 27 verified / 3 refused, DXF 16 verified / 14 refused; same-version R14/R2000 MULTILEADERSTYLE retention is corrected in fork c8f4b05 and verified independently in ProgeCAD ([evidence](testing/legacy-mleader-preservation.md)); new DWG 2004 drawings, refused by ProgeCAD 2026 for lack of the MLEADERSTYLE version EED AutoCAD writes before R2010, are corrected in fork b6e2a2a (on top of the DATATABLE fix bab8ac0) and reopen with AUDIT clean ([evidence](testing/progecad-dwg2004-mleader-version.md)); the default dimension style a read drawing lacks now names that drawing's text style (fork 6e03fb1), so saves built on `example_2000.dwg` audit clean ([evidence](testing/progecad-r2000-dimtxsty.md)); SAT 400 lumps and shells keep their next pointers (fork f10cc74), so a solid's void and a body's second lump survive DWG 2000, measured in ProgeCAD ([evidence](testing/progecad-acis400-topology.md)); same-version R2000 TABLESTYLE-owner loss is corrected in fork bd369d9, with strict style/companion verification retained ([evidence](testing/r2000-table-style-preservation.md)); synthetic Xref corpus checks path, flags and INSERT transformations through DWG/DXF; filename markers represent Xref INSERTs; fork 59aaf4c preserves the explicit DXF unloaded marker verified in native ProgeCAD exports and reopening; all six local Xref drawings and 12 strict DWG/DXF saves pass, with the reference-level save guard retained ([investigation](testing/progecad-dxf-unloaded.md), [baseline results](testing/progecad-xrefs-results.md)); native table corpus measures three ProgeCAD inputs and 249 properties per reopening; fork 0d438b6 corrects the measured DXF-to-DWG margins, row text heights and right-border loss, with 0/249 differences against native DWG reopening ([correction](testing/progecad-table-instance-formatting.md)); the subsequent fork 179aaeb corrects AC1021 native border-table reading and strict rewriting, also matching 249/249 native measurements ([reader correction](testing/progecad-table-2007-reader.md)); fork f1b0980 corrects eight DWG-to-DXF margins, twelve row-type text heights and eight merged-title values, reducing native differences from 88 to 60; the subsequent fork 5c09a39 corrects inherited heights and shared borders; remaining raw differences are measured against a fresh native DXF control ([cell fidelity](testing/progecad-table-cell-fidelity.md)); other format limits remain open ([baseline](testing/progecad-tables-results.md)); reference resolution, broader version/operation coverage, visual/semantic fidelity and external validation remain open ([measurements](DWG_DXF_INTEROPERABILITY.md#integrated-product-matrix-034)) |
| 03.5 External validation | Outputs opened in independent CAD applications; Xref and BIM drawings in the corpus | ◐ [ProgeCAD exercise](testing/progecad-xrefs.md): six real source DWGs, ten retained host outputs reopened per engine run (0.6.5 and 0.6.7); unloaded-DXF state preservation is corrected and independently checked; the full native DXF-to-DWG companion conversion preserves margins 1.5 and unloaded state (fork 59aaf4c); native table measurements validate the AC1032 DWG round trip and the corrected DXF-to-DWG instance format in fork 0d438b6 ([correction](testing/progecad-table-instance-formatting.md)); the AC1021 border-table reader is corrected in fork 179aaeb and verified by native reopening ([reader correction](testing/progecad-table-2007-reader.md)); native reopening of fork f1b0980 confirms all 189 non-cell-record properties after DWG-to-DXF export, with sixty cell-record differences still reported ([DXF correction](testing/progecad-table-dxf-format.md)); the cell-cache correction independently matches all 249 native DXF-to-DWG and DWG 2007 rewrite properties, while its same-format DXF rewrite matches the reopened native DXF control exactly ([cell fidelity](testing/progecad-table-cell-fidelity.md)); reload and broader coverage remain open ([results](testing/progecad-xrefs-results.md)). Loading design is [proposed in ADR 0026](architecture/adr/0026-external-reference-loading.md), for phase 04 or later per ADR 0023 |
| 03.6 Fidelity across versions | DWG as the default save format once the corpus allows it (contract §10); linetypes, lineweights, layouts | ○ Lineweights shown in the viewport ahead of it ([ADR 0047](architecture/adr/0047-lineweight-display.md), maintainer, 2026-11-29), in three deliveries: the document done (2026-11-29: each entity's own lineweight and a block's contents resolved ByLayer, ByBlock and Default; LWDISPLAY read, written and set as no edit, kept through undo); the renderers done (2026-11-29: each stroke as wide as its lineweight in pixels, square ends, after the fills and before the one-pixel strokes, on the CPU and the GPU alike; not shown, the very pixels of before, within 5 % of main on the reference machine, [report](testing/reference-machine/2026-11-29/lineweights.txt)); the application done (2026-11-29: Show/Hide Lineweight in the status bar for the active drawing, the LWDISPLAY command (0 or 1), Options › Display › Lineweight with LWDEFAULT and the display scale); lineweights shown, as AutoCAD's model space shows them; transparency shown in the viewport ahead of it too ([ADR 0048](architecture/adr/0048-transparency-display.md), maintainer, 2026-11-30), in three deliveries: the document done (2026-11-30: each entity's transparency and a block's contents resolved ByLayer and ByBlock, 0 to 90 %); the renderers done (2026-12-01: each entity blended source-over once a pixel in each of its colors, its joints, crossings and strokes over its own fills no darker, on the CPU and the GPU alike; nothing translucent, the very pixels of before, within 5 % of main on the reference machine, [report](testing/reference-machine/2026-12-01/transparency.txt)); the application done (2026-12-02: Show/Hide Transparency in the status bar and the TRANSPARENCYDISPLAY command (0 or 1), the user's setting for every drawing, kept with the application's settings and on at first); transparency shown, as AutoCAD shows it |

The [Map resource proxy correction](testing/progecad-map-resource-preservation.md)
is locally validated on main `76d2cc0`: all six native table safe saves and
all twelve Xref safe saves verify, with no other integrated status change.
Fork commit `c05e7be` is published under its immutable tag and the task branch
pins that exact Git revision; its repeated matrix and Python checks pass.
The Map correction and upstream 0.6.8 upgrade are merged. The subsequent
[table DXF formatting correction](testing/progecad-table-dxf-format.md) is
merged in PR #101. It corrects the measured margins, row-type text heights
and merged-title values. The subsequent [cell-cache investigation](testing/progecad-table-cell-fidelity.md)
corrects demonstrated per-cell height and shared-border losses. Fifty-two
CELL_VALUE flag differences also occur when reopening
ProgeCAD's own DXF export; they remain visible in the strict comparator.
Fork `5c09a39` is published under its immutable tag and pinned on the integration
branch: 488 Rust and 795 Python tests pass, with the same 34-drawing matrix.
The cell-fidelity correction is merged in PR #105. The subsequent
[R2000 style-preservation correction](testing/r2000-table-style-preservation.md)
is published in fork `bd369d9`; its full default suite, 44 focused/native tests,
940-job comparison and native ProgeCAD style observations pass. Git-pinned
product acceptance passes on main base `6962ae5`: 488 Rust and 808 Python tests, six external
core corpus groups and eight optional document tests. The 34-drawing matrix now
has 59 verified saves, nine declared-loss blocks and no semantic save errors;
only the two corrected R2000 DWG rows change. Product adoption is merged in
PR #108. The subsequent [loss triage](testing/compatibility-loss-triage.md) on
main `fbf5b58` reproduces all 68 normal safe-save outcomes and classifies the
nine remaining blocks: four dynamic-block DXF omissions, two opaque DATATABLE
DXF losses, two legacy MULTILEADERSTYLE DWG losses and one Surface associative
DXF loss. No intrinsic destination-format impossibility is established; guards
remain unchanged. The subsequent [MULTILEADERSTYLE correction](testing/legacy-mleader-preservation.md)
in fork `c8f4b05` preserves existing class-bearing R14/R2000 dictionaries and
styles on same-version saves. ProgeCAD confirms both complete style property
lists and their identities in each version; the previous codec recreates
only one default style. The published Git-pin matrix improves to 61 verified
saves and seven declared-loss blocks, with zero semantic save errors. Acceptance
on updated main `226a2fb` passes 524 Rust and 812 Python tests, seven public
core groups, both native corpus groups and eight optional document tests.
Adoption awaits PR review and merge; production loss guards and
genuine-downgrade policy are unchanged.
The next [DATATABLE investigation](testing/datatable-dxf-preservation.md)
reproduces unsupported hard-owned cells and the legacy DXF subclass mismatch;
its isolated codec candidate is not adopted. A separate native R14 `Invalid
ResBuf` rejection, reproduced with the published codec, is traced to an
incorrect R2000 XRECORD cloning prefix in R14 DXF. Fork `bab8ac0`
corrects versioned reader/writer handling after red tests; ProgeCAD reopens
the actual corrected R14 DXF and matches 2,724 table/child properties. Fresh
R2000 DWG/DXF and R14 DWG controls also match their native references. The
revised codec suite passes 2,448 active tests and the three focused ownership
cases, and a repeated 944-job paired corpus has no status or summary
regressions. The authorized immutable tag
`arqstudiocad/on-ea66abe-datatable-dxf` is published and remotely verified;
published-pin product acceptance on base `3007dd8` passes 616 Rust and 864
Python tests, nine public core groups, both native corpus groups and nine
optional document tests. The same 34-input integrated matrix has 63 verified
saves, five loss blocks and no semantic errors; only the two intended DXF rows
change. All four strict product outputs match the independently observed
artifacts byte for byte. Product adoption awaits PR review and merge.
The [Surface correction](testing/surface-dxf-preservation.md) (fork
`b4a331d`, 2026-12-07, from Codex's investigation) reads LibreDWG's R2004
Surface edge parameters whole and saves that drawing as DXF, the last
Surface loss; its DXF's associative network ownership and the DXF-to-DWG
save stay open.
Milestones 03.4 and 03.5 remain in progress.

## Phase 04 — Associative technical documentation ○

Dimensions, texts and fonts, annotations, hatches, views, scales, sheets,
title blocks, drawing templates (title blocks, sheets, scales and styles;
NEW starting from a template), plotting to PDF; projections, sections and elevations as
**associative views** that know their source and regenerate keeping manual
annotations (ADR 0014); the **project container** (models, drawings, views,
sheets, resources; an ADR first). Module M09.

It opens with the engine its associativity stands on *(maintainer,
2026-10-21)*, and ends with the first release, which closes the vertical
phases *(maintainer, 2026-11-10)*:

| Milestone | Content | Status |
|---|---|---|
| 04.1 Parametric engine | ArqStudioCAD's own engine (ADR 0017 D6; an ADR first): a dependency graph that regenerates what depends on what changed; 2D geometric and dimensional constraints, solved and kept through DWG; dynamic blocks recomputed when a parameter changes (visibility, stretch, flip, lookup…), so the block editor accepts them (ADR 0023 D3a; their authoring and use as AutoCAD's and ProgeCAD's are milestone 04.11, since 2026-12-06). Associative dimensions and views are built on it; BIM objects (phases 06 and 08) reuse it | ◐ first delivery: deterministic dependency graph and regeneration ordering in `arq-core` (ADR 0046); delivery 2 designed in [ADR 0056](architecture/adr/0056-parametric-engine-in-the-document.md), proposed (maintainer's choices, 2026-12-13): the graph derived from the associative objects the file keeps and never saved itself, regeneration inside each core operation's change and undo step, a broken dependency dissociating as AutoCAD's, evaluators pure Rust functions; step 2, the engine in the document: links derived from the drawing's AcDbDimAssoc objects for the kinds with an evaluator (none yet, so drawings open and edit as before), the dependents of what each operation touched regenerated in its change, in the graph's order, an evaluator's error failing the operation, a dependent whose reference is erased dissociated in the same undo step (its association, dictionary entry and reactors removed) and told on the command line, tested with evaluators of the tests; then the dimensions ADR (04.3) and a first associative linear dimension, its first real evaluator; constraints (a solver under master plan §16) and dynamic blocks remain |
| 04.2 Drawing units | UNITS as AutoCAD's (maintainer, 2026-12-06): length type and precision (LUNITS, LUPREC: decimal, architectural, engineering, fractional, scientific), angle type, precision, base and direction (AUNITS, AUPREC, ANGBASE, ANGDIR), insertion units (INSUNITS) and the lighting units; lengths and angles shown and typed in them where AutoCAD shows them (Properties, coordinates, prompts, dimensions), kept through DWG; inquiries keep every digit that holds (maintainer, 2026-12-04) | ◐ [ADR 0053](architecture/adr/0053-drawing-units.md), proposed (maintainer's choices, 2026-12-11): the dialog AutoCAD's Drawing Units; setting the units an edit; the drawing's precision on screen and ten digits in inquiries; written and read by the core, typed as AutoCAD. In four pull requests after the ADR: 1. the units in the drawing and the Python API (done, #382): `CadUnits` and `CadDocument.units`, `set_units` one undo step named UNITS, `Session.set_units` and `UnitsChanged` after a change, its undo or its redo; a new drawing as acadiso.dwt without units, MEASUREMENT metric and LIGHTINGUNITS International; a value AutoCAD does not offer read as the nearest and kept until UNITS sets that variable; 2. the core's writing and reading of every type (done, #394): lengths scientific, decimal, engineering, architectural and fractional with LUPREC, or ten significant digits and 1/256" for inquiries, zero feet and inches written (DIMZIN's suppression left to dimensions), UNITMODE's input format; angles in decimal degrees, degrees/minutes/seconds, grads, radians and bearings with AUPREC, a direction from ANGBASE in ANGDIR's sense, a size as it is; read back as AutoCAD reads them, `CadUnits.length_text`, `angle_text`, `parse_length` and `parse_angle`; 3. the dialog (done, #395): UNITS (`UN`, `DDUNITS`) opens AutoCAD's Drawing Units dialog, each precision list written in its type, a sample point and polar point, the insertion units and lighting units, and Direction Control, whose Pick an Angle closes it to pick two points; `-UNITS` asks AutoCAD's prompts with their examples; the Format menu after Insert (Layers, Linetype, Rename, Units), File › Drawing Utilities (Units, Purge) and the Manage tab's Drawing group; 4. across the application, in two: 4a, what is typed (done, #396): points, distances and angles at the command line read in the drawing's units (feet and inches, fractions, degrees/minutes/seconds, grads, radians, bearings), an orientation from ANGBASE in ANGDIR's sense, a rotation amount as far as typed (AutoLISP's getorient and getangle), a default taken exactly on Enter, ROTATE saying the drawing's ANGDIR and ANGBASE; `<<` and `<<<` left out until tried in AutoCAD (maintainer, 2026-12-13); 4b, what is shown (done, #397): a distance or angle prompt's default, the status bar's coordinates, tracking's tooltip and the Properties panel in the drawing's type and precision, the panel reading what is typed in it in the drawing's units; ID and DIST in the drawing's type with ten significant digits; 4c, prompts that only take a number but ask for a length or an angle (in review): FILLET's radius, CHAMFER's distances, length and angle, RECTANG's modes, OFFSET's distance, GRID's and SNAP's spacing, an array's spacing, INSERT's rotation (a direction), REVOLVE's angle (a size), a solid's height and a cone's top radius, shown and typed in the drawing's units, their defaults exact on Enter, FILLET's, CHAMFER's and RECTANG's settings said in them; plain numbers stay so (counts, scale factors, RECTANG's area), and MASSPROP in decimal |
| 04.3 Dimensions | Dimensions created and edited, associative on the parametric engine; dimension styles kept through DWG | ◐ designed in [ADR 0059](architecture/adr/0059-dimensions.md), proposed (maintainer's choices, 2026-12-14): linear and aligned first, associative as the engine's first real evaluator, then radius and diameter, angular, baseline and continued, the rest and `DIM`; our own Rust generator makes each dimension's block from its style, and draws those stored with none; the styles' main variables first, the Dimension Style Manager in its own delivery; DIMASSOC 2, 1 and 0 as AutoCAD; delivery 2 done (2026-12-14): the generator of linear and aligned dimensions' blocks, the same as AutoCAD's stored blocks in LibreDWG's sample, the styles' main variables with each dimension's overrides, ISO-25 current in a new drawing, a dimension stored with no block drawn by it; the 44 dimensions with no block in Autodesk's samples found to be dimensional constraints (04.1), drawn as before (maintainer); delivery 3 in two pull requests (maintainer, 2026-12-14): 3a done (2026-12-14): `DIMLINEAR` (`ACOLINEAL`) and `DIMALIGNED` (`ACOALINEADA`, AutoCAD's Spanish names since 2026-12-15) as AutoCAD's (two points or a line or arc picked, Text, Angle, Horizontal, Vertical and Rotated, horizontal or vertical as the cursor lies, the dimension following the cursor, "Dimension text =" said), each written with its own anonymous block, its parts with DIMASSOC 0, Layer Defpoints made with the first; the Annotate tab's Dimensions group and a Dimension menu; dimensions moved, copied, turned, scaled, mirrored, erased and exploded, made again by the generator, those it does not make carried with their block and not scaled; a text placed outside past the second arrow as AutoCAD and ProgeCAD place it, its line one piece (ProgeCAD's samples); the rest split in two (maintainer, 2026-12-15): 3b, grips and STRETCH, in review: a dimension's five grips as AutoCAD's (the extension lines' origins, the dimension line's ends, the text by DIMTMOVE, 1 with a leader), the dimension drawn following the grip, STRETCH moving the points inside its window; 3c: Properties (style, user text, text position, measurement and the overrides DIMSCALE, DIMTXT, DIMASZ, DIMDEC, DIMTAD, DIMTMOVE, DIMBLK1/2, DIMSE1/2, kept in the dimension's DSTYLE xdata, an arrow as AutoCAD's block of its name) and MATCHPROP's Dimension, no longer greyed, done (2026-12-15); delivery 4, associativity, in two pull requests (maintainer, 2026-12-15): 4a done (2026-12-15): the engine's first real evaluator, the associative linear and aligned dimensions a drawing holds following their lines, arcs, circles and polylines (as AutoCAD's samples write their references), a point the dimension itself moved freed as AutoCAD's, `DIMASSOC` one undo step, Properties' Associative; 4b done (2026-12-15): DIMLINEAR and DIMALIGNED making them associative from the points picked on the endpoint, midpoint, center and intersection snaps or the object picked, the `AcDbDimAssoc` written as AutoCAD writes it, a typed point left free; ProgeCAD's check [listed](testing/progecad-associative-dimensions.md) for the Windows laptop; delivery 5, radius and diameter, in three pull requests (maintainer, 2026-12-20): 5a done (#454): the generator draws them as AutoCAD's blocks (a text inside or outside, the landing of a horizontal text, DIMTOFL's line inside, DIMCEN's center mark), its rules from public AutoCAD DXF drawings; 5b done (#457): `DIMRADIUS` (`ACORADIO`) and `DIMDIAMETER` (`ACODIAMETRO`), associative to their arc or circle by its center as AutoCAD writes it, following it moved or resized, and `DIMCENTER` (`ACOCENTRO`), the mark as lines; 5c done (#460): their grips and STRETCH keep them on their circle (maintainer, 2026-12-21), and Properties shows their arrow, center mark and line inside; delivery 6, angular, in three pull requests (maintainer, 2026-12-21): 6a done (#463): the generator draws angular dimensions by two lines and by three points as AutoCAD's blocks (the arc over the sector holding its point, arrows as chords, extension lines where the arc misses, what fits judged by angles, a text that does not fit past the second point on a landing, DIMAUNIT, DIMADEC and DIMAZIN), its rules from public AutoCAD DXF drawings; 6b done (#475): `DIMANGULAR` (`ACOANGULO`) as AutoCAD's (an arc, a circle, two lines or three points, the sector the cursor is in, Text, Angle and Quadrant), associative from the start in the slots of ObjectARX's `dbdimassoc.h` (maintainer, 2026-12-21; the two-line ones as LibreDWG's `example_2000.dwg` from AutoCAD writes them, that drawing's now followed too), ProgeCAD's and AutoCAD's reading [listed](testing/progecad-associative-dimensions.md) for the Windows laptop; 6c done (#478): their grips, STRETCH and Properties as AutoCAD's (maintainer, 2026-12-21: a point moves alone, the arc's point kept, so the sector holding it is measured; the arc's grip chooses the sector; the text by DIMTMOVE), the measurement in degrees with Angle format (DIMAUNIT) and Precision (DIMADEC); delivery 6 complete with it; delivery 7 in two pull requests (maintainer, 2026-12-22): 7a done (#480): `DIMBASELINE` (`ACOLINEABASE`) and `DIMCONTINUE` (`ACOCONTINUA`) from linear and aligned dimensions as AutoCAD's (the last one made or Select, the extension line nearer the pick, Undo, DIMDLI apart, the shared point copying the base's reference, the new one following its snap), previewed, in the Annotate tab and the Dimension menu; 7b done (#482): from angular ones, as AutoCAD's (maintainer, 2026-12-22: an angle by three points at the base's vertex, continued away from the base at its radius, baseline across it DIMDLI further out; the vertex of one from two lines follows where the lines meet); delivery 7 complete with it; delivery 8, the Dimension Style Manager, in three pull requests (maintainer, 2026-12-22: the tabs of what the generator draws, previews by the generator, mockups first): 8a done (#483): `DIMSTYLE` (`ACOESTIL`) listing, making current (the style's variables copied into the header), new, renaming and deleting styles with a preview drawn by the generator, and the Dimensions groups' style list, Associative switch and gear in Annotate and Home; 8b done (#486): Modify and New's five tabs (Lines, Symbols and Arrows, Text, Fit, Primary Units) beside a preview of the values before OK, the generator honouring DIMATFIT as AutoCAD's, OK setting the style and making its dimensions again in one undo step, New's style made only on OK (maintainer, 2026-12-22); its look brought to the approved board, in review (maintainer, 2026-12-23), and every preview, the manager's too, live in each part's color, lineweight, linetype and text font |
| 04.4 Hatches | Hatches created and edited, with their patterns drawn and kept through DWG | ○ |
| 04.5 Layouts | Paper space: layouts, viewports, title blocks and scales | ○ |
| 04.6 Plotting to PDF | Layouts and model space plotted to PDF | ○ |
| 04.7 Text fonts | The drawing's own fonts drawn, the same on Windows, Linux and macOS (ADR 0022's phase 04 part; maintainer, 2026-12-06; an ADR first): the TrueType fonts its text styles name, found among the system's fonts and drawn by their outlines; its SHX fonts, read where the drawing or the support folders hold them; free fonts shipped with the application so a drawing looks alike on every system, under the SIL Open Font License: Liberation Sans, Serif and Mono, of Arial's, Times New Roman's and Courier New's widths, Carlito of Calibri's, Caladea of Cambria's, and LibreCAD's single-stroke fonts for the SHX ones. A font the computer lacks is drawn by the free one of its widths or, as AutoCAD's FONTALT, by an alternate font, never as nothing; a text style's font is chosen in a dialog. Reading fonts is a new technology (master plan §16) | ○ |
| 04.8 Missing fonts | A drawing that uses fonts this computer lacks says so on opening (maintainer, 2026-12-06): a message lists them and what draws each meanwhile. On Linux it offers to download Microsoft's core fonts for the web (Arial, Times New Roman, Courier New, Verdana, Georgia, Trebuchet MS, Impact, Comic Sans MS, Andale Mono, Webdings) from where Microsoft published them, after showing their license for the user to accept, into the user's own fonts folder (`~/.local/share/fonts`, no administrator's rights). They are never shipped with the application: their license forbids it. Fonts with no free download (Calibri, Cambria, Consolas, Segoe UI…) are pointed to the user's own licensed copy of Windows, their free substitutes drawing them meanwhile | ○ |
| 04.9 Leaders | Leaders and multileaders made, edited and kept through DWG, with AutoCAD's and ProgeCAD's workflow and user experience as the reference (maintainer, 2026-12-06): MLEADER with its arrowhead, landing and content (text, block or none), leaders added to and removed from one, aligned and collected (MLEADERALIGN, MLEADERCOLLECT), multileader styles managed (MLEADERSTYLE), the old LEADER and QLEADER read, drawn and edited; their grips and Properties as AutoCAD's | ○ |
| 04.10 Attributes | Block attributes made and edited as in AutoCAD and ProgeCAD (maintainer, 2026-12-06): ATTDEF (tag, prompt, default, the invisible, constant, verify, preset and locked modes, multiple lines), the values asked when a block is inserted, edited one reference at a time (EATTEDIT, ATTEDIT, a double click) and managed per block (BATTMAN, ATTSYNC to bring references in line with a changed definition), shown or hidden (ATTDISP), the block editor taking blocks with attributes; their values listed and extracted (DATAEXTRACTION, toward the budget, ADR 0028); tables of the drawing made from them (maintainer, 2026-12-23; room kept in ADR 0069 D11) | ○ |
| 04.11 Dynamic blocks | Dynamic blocks authored and used as in AutoCAD and ProgeCAD, on the parametric engine (04.1; ADR 0023 D3a; maintainer, 2026-12-06): the block editor's parameters and actions (point, linear, polar, XY, rotation, flip, visibility, lookup, alignment, base point; move, stretch, polar stretch, scale, array, rotate, flip, lookup), parameter sets and the authoring palettes, the block tested in place (BTESTBLOCK); in the drawing, a reference's grips and Properties change its parameters and its geometry is recomputed, kept through DWG so AutoCAD and ProgeCAD read it the same; tables made from their attributes and parameters, such as door schedules (maintainer, 2026-12-23; room kept in ADR 0069 D11) | ○ |
| 04.12 Annotation scales | The base of annotative objects, as AutoCAD's (maintainer, 2026-12-06): the drawing's scale list (SCALELISTEDIT), the current annotation scale (CANNOSCALE) in the status bar, the Annotative property, an object's scale representations added and removed (OBJECTSCALE, ANNORESET), ANNOAUTOSCALE and ANNOALLVISIBLE, layouts' viewports showing their scale's representation; kept through DWG so AutoCAD and ProgeCAD read them | ○ |
| 04.13 Annotative texts | Annotative text styles and texts (maintainer, 2026-12-06): TEXT and MTEXT given a paper height, drawn at each scale's size, their positions per scale; on 04.7's fonts and 04.12's scales | ○ |
| 04.14 Annotative dimensions | Annotative dimension styles and dimensions (maintainer, 2026-12-06): text, arrows and gaps at paper size for each scale, on 04.3's dimensions and 04.12's scales | ○ |
| 04.15 Annotative leaders | Annotative multileader styles and multileaders (maintainer, 2026-12-06): arrowheads, landings and content at paper size for each scale, on 04.9's leaders and 04.12's scales | ○ |
| 04.16 Other annotative objects | Every other object AutoCAD makes annotative (maintainer, 2026-12-06): hatches (their pattern at paper scale), blocks and their attributes, geometric tolerances and the rest, as AutoCAD and ProgeCAD do | ○ |
| 04.17 REGEN | REGEN and REGENALL as AutoCAD's (maintainer, 2026-12-06): the drawing drawn again from its data in the current or every viewport, the caches it is drawn from (curves' segments, solids' wireframes, linetype and font glyphs, annotative representations) rebuilt; for the user's habit and for what changes outside a command | ○ |
| 04.18 Tables | Tables made, edited and kept through DWG, with AutoCAD's and ProgeCAD's workflows as the reference (maintainer, 2026-12-22 and 2026-12-23): those read from a drawing drawn from their own block and moved, copied, turned, scaled and exploded; TABLE with its Insert Table dialog; cells written in the drawing; rows, columns, merging, alignment, fills, borders and conditional formatting in one contextual ribbon tab, Table Editor, the right-click menu, grips and Properties; the Table Style manager (TABLESTYLE) and a gallery of predefined designs; cells that behave as a spreadsheet's (fill, copy and paste with Excel, sort); formulas, a total row and subtotals, and a library of about 120 of Excel's functions in its groups; tables from Excel and CSV files and exported to them; live tables made from the drawing's blocks and their data, for budgets, legends and quantities (maintainer, 2026-12-23); blocks in cells | ◐ designed in [ADR 0069](architecture/adr/0069-tables.md), proposed; done: tables read from a drawing; `-TABLE`, with our own generator of a table's block and the metric Standard style (its tables still to be opened in ProgeCAD); TABLE's Insert Table dialog with its live preview; writing in the cells, in the drawing, with TABLEDIT; live tables made from the drawing's blocks, with three templates (still to be opened in ProgeCAD); next deliveries: the configuration window of those tables, rows, columns and cells, the style manager and designs, formulas and subtotals, Excel and CSV, conditional formatting |
| 04.19 First release | The end of the vertical phases ([ADR 0035](architecture/adr/0035-phase-structure.md) D3, maintainer, 2026-11-10). Exit, beyond master plan §14: OpenGL drawing black on the Intel UHD 630 fixed, or excluded with the CPU as fallback (ADR 0034 D6.4; met 2026-11-10: passed over, the CPU as fallback); the curved booleans of 02.15 done, or refused with a clear message; `docs/KNOWN_LIMITATIONS.md` (or its equivalent), a CHANGELOG and a short guide to installing and using it; the installer tried on a clean machine, the reference floor machine included, with `--check`; the installers signed (SignPath Foundation for Windows, notarization for macOS) and the DWG/DXF readers fuzzed ([ADR 0037](architecture/adr/0037-security-baseline.md)); a trademark note in both READMEs; a legal review of the name before it is publicized. The official release stays subject to the maintainer's decision that the application is mature (ADR 0014 D6) | ○ |

## Phase 05 — Free Geometry ○

The first horizontal phase ([ADR 0035](architecture/adr/0035-phase-structure.md)):
a workspace of its own for organic forms that CAD and BIM's strict volumes
make hard (maintainer, 2026-11-04; [ADR 0031](architecture/adr/0031-free-geometry.md),
proposed). Three ways of modeling, mixed by object in one drawing, with a
mode filter for who wants one (maintainer, 2026-11-05): flat faces pushed
and pulled after SketchUp and [IngeTrazo](references/ingetrazo.md), exact
solids at once; subdivision meshes (Catmull-Clark, with creases) saved as
AutoCAD's MESH and made exact solids on request; NURBS surfaces as in
Rhino, saved as ACIS surfaces and solids. Meshes and NURBS are edited in an
environment entered on the object; its tabs show only in its workspace,
its commands are typed everywhere. Module M01. Until 2026-11-10 it was
milestone 02.14.

Exit: organic forms modeled in the three ways and mixed in one drawing,
saved in DWG (MESH, ACIS surfaces and solids) and reopened, measured and
combined in this application, in AutoCAD and in ProgeCAD; what a free
form makes a solid is measured, saved and combined as any solid.

Milestones 05.1… are defined with the maintainer. ADR 0031 D13 gives the
order to start from: shading on the CPU; picking in 3D and a working plane;
the workspace with its mode filter and flat faces; MESH and the subdivision
environment; NURBS in the ACIS writer and a mesh made a solid; NURBS
modeling. By ADR 0035 D2, what of this the core needs (shading, picking in
3D, the working plane, the MESH entity, NURBS surfaces in the writer) is
asked for as milestones of the vertical phases, not built here.

## Phase 06 — BIM and IFC ○

IfcOpenShell through a decoupled integration: semantic elements, properties,
spatial relations, IFC import/export, exchange validation; GlobalId,
properties and relations kept through every operation; never a collection of
anonymous meshes. Model ownership decided by ADR first (ADR 0014, open
question 1). The BIM workspace takes ArchiCAD's interface as its reference
(ADR 0015). The **multidisciplinary test** of ADR 0018 D4 runs here: it
decides whether DWG plus a project database suffice or the reserved `.ascad`
format is implemented. Module M03.

## Phase 07 — Topography and surfaces ○

Survey points, triangulation (TIN), contour lines, profiles, sections,
slopes, cut and fill volumes; QGIS bridge for maps. Module M04.

## Phase 08 — Architecture, structures and MEP ○

Specialized modeling, links between disciplines, loads, analysis through
appropriate engines (structural FEM verified against reference cases);
results independently verifiable. Modules M05 and M06; environmental
studies (M07) and transport and infrastructure (M08) follow the same pattern
as independent modules on public APIs.

## Phase 09 — Rendering and animation ○

Blender + Cycles headless, model transfer, PBR materials, lighting, cameras,
image sequences, FFmpeg for video, a render queue with progress and
cancellation. Transversal capability.

## Phase 10 — Coordination and walkthroughs ○

Clash detection, revision comparison, multidisciplinary review,
traceability; interactive real-time navigation on the GPU renderer. Module
M10.

## Phase 11 — Extensions and advanced optimization ○

Plugin API, automation, performance profiles, large models and terrains,
additional libraries, LuxCoreRender evaluated against Cycles on shared
scenes. Module M11.

Automation-language direction recorded by the maintainer on 2026-11-01:
Python remains the primary public automation API; ArqLISP is the first
planned compatibility language, followed by evaluation of ArqBasic.
See [master plan section 9.1](MASTER_PLAN.md#91-planned-automation-languages-m11-phase-11).
The milestones below are planned, with no implementation started. They do
not bring phase 11 ahead of the current work.

| Milestone | Content and acceptance | Status |
|---|---|---|
| 11.1 Shared automation and plugin contract | Build on the existing typed Python core API (02.3) and application command/session/event machinery. Define supported extension entry points, loading and lifecycle, API versioning and compatibility tests, errors, permissions/trust, execution limits and cancellation. An ADR precedes interpreter/runtime selection; all adapters preserve Rust document ownership, transactions, undo/redo, event delivery and safe-save guards. | ○ planned; the current core API exists, but a complete public plugin/scripting environment is not implemented |
| 11.2 ArqLISP initial source compatibility | Independently implement a documented subset of Lisp and AutoLISP `.lsp` routines through 11.1: language basics, command registration/execution, selection and supported entity queries/edits. Publish a supported/unsupported function matrix and representative routine tests, including invalid input, failed-operation rollback, cancellation and GUI event synchronization. Select a runtime only through the master plan section 16 review and the ADR. | ○ planned, after 11.1; no interpreter selected or implemented |
| 11.3 ArqLISP compatibility expansion | Expand only against identified routine needs and regression tests. Evaluate DCL, Visual LISP/ActiveX and compiled `.fas`/`.vlx` support separately, with platform and licensing review; initial `.lsp` support does not imply those capabilities. | ○ planned, after 11.2; advanced compatibility scope undecided |
| 11.4 ArqBasic feasibility | After the ArqLISP foundation, evaluate an independent BASIC dialect and a documented VBA-compatible subset using representative source macros. Assess language semantics, the CAD host-object model, forms, COM and `.dvb` projects separately. Record a go/no-go decision, licensing, platform limits and acceptance tests in an ADR before any implementation commitment. | ○ evaluation planned; neither Microsoft VBA integration nor a complete VBA clone is approved |

**Portability gate for 11.1-11.4:** ArqLISP and any approved ArqBasic
implementation must keep their language core and common CAD API portable
across Windows x86-64/ARM64, macOS Intel/Apple Silicon (universal2), and
Linux x86-64; Linux ARM64 retains ADR 0003's feasibility condition. Select
runtimes and dependencies accordingly. Run common source-routine tests on
each supported OS/architecture, with equivalent results within documented
numeric tolerances, and verify the packaged runtime/native dependencies.
CI must gain missing target coverage before support is claimed; existing
application builds are not language acceptance evidence.

Keep COM/ActiveX, OCX, Windows API and platform-specific DLL integrations as
optional extensions. Provide capability queries, document platform limits,
and reject unsupported calls clearly before their operation mutates the
document. Test both capability-present and capability-absent paths. ArqBasic
feasibility includes this gate rather than assuming VBA dependencies are
portable. See master plan section 9.1 for the binding design criterion.

Future language implementation code is GPL-3.0-or-later, with third-party
provenance and compatible licenses checked before reuse. The existing
Python API and these future adapters share one application/core contract;
they do not create separate document models or mutation paths. The plan
approves future work and evaluation, not proprietary runtime redistribution
or a claim of full AutoLISP/VBA compatibility.

## Phase 12 — Cross-platform distribution ○

Installers, bundled dependencies, signing and notarization where they apply,
updates, installation docs, tests on Windows (x86-64, ARM64), Linux (x86-64,
ARM64; native packages, AppImage, Flatpak) and macOS (Apple Silicon, Intel);
public releases only when the release criteria of the master plan (§14) are
met.

## Phase 13 — Texture ○

Texturing the volumes the application models, milestone by milestone as
the need comes (maintainer, 2026-11-10; [ADR 0036](architecture/adr/0036-texture-nodes-materials.md),
proposed): the image maps that feed materials' channels, mapped by
projections and texture coordinates, painted on the model, generated
procedurally and, with phase 14, authored by node graphs. Its own core,
the `arq-texture` crate, on top of the core and never inside it, designed
so that a separate node-based texturing application of our own, in the
manner of ArmorPaint and Substance Designer, can be built on it later
(where and under what name, decided by its own ADR). References: the
textures of [IngeTrazo](references/ingetrazo.md) and ArmorPaint. Module
M12.

Exit: the volumes the application makes, textured: maps painted, generated
or loaded, mapped onto them and feeding their materials, kept with the
drawing, reopened, and seen in the viewport and in the render.

Milestones 13.1… are defined with the maintainer. Order to start from: a
study of the references; texture coordinates on faces and meshes (a
vertical milestone, ADR 0035 D2); image maps through materials (phase 15);
projections and unwrapping; painting on the model; procedural maps;
node-based authoring with phase 14.

## Phase 14 — Nodes ○

A node system of our own after Blender's Geometry Nodes and the node graph
[Open CAD Studio](references/opencadstudio.md) is building (opencadgraph,
dataflow over objects' properties), its geometry our own kernel's
(maintainer, 2026-11-10; [ADR 0036](architecture/adr/0036-texture-nodes-materials.md),
proposed): typed values flowing through nodes, evaluated and cached, with
no external geometry engine; what a graph makes is ordinary geometry,
measured, saved and combined like the rest. Its own core, the `arq-nodes`
crate, on top of the core. The base of every later horizontal phase that
needs nodes, Texture's node-based authoring among them. Module M13.

Exit: geometry built and changed by node graphs evaluated on the owned
kernel, the graphs kept with the drawing and evaluated again when it is
reopened, their results usable as any solid or mesh, and the system used
by at least one other phase.

Milestones 14.1… are defined with the maintainer. Order to start from: a
study of Geometry Nodes and opencadgraph; the graph (nodes, typed sockets,
fields) and its evaluation and caching; basic geometry nodes (primitives, transforms,
booleans, instances); graphs kept with the drawing (a vertical milestone if
the document must change, ADR 0035 D2); the node editor; then its use by
other phases.

## Phase 15 — Materials ○

Physically based (PBR) materials for what the application models
(maintainer, 2026-11-10; [ADR 0036](architecture/adr/0036-texture-nodes-materials.md),
proposed): base color, roughness, metalness, normal, opacity and emission,
in a library, assigned to objects, layers and faces, kept with the drawing
and carried to the viewport, the render (phase 09) and IFC (phase 06);
physical properties for BIM (density, cost) join them when BIM arrives.
Textures, the image maps that feed their channels, are phase 13. Its own
core, the `arq-material` crate, on top of the core. Module M14.

Exit: a library of PBR materials, assigned to objects, layers and faces,
kept in the DWG (AutoCAD's materials where they apply) and reopened, seen
in the viewport, and carried to the render and to IFC.

Milestones 15.1… are defined with the maintainer. Order to start from: a
study of the references (IngeTrazo's materials, glTF 2.0's metallic-
roughness model, AutoCAD's materials in the DWG); the material model and
its library; assigning materials in the document and keeping them in the
DWG (vertical milestones, ADR 0035 D2); shading with materials in the
viewport; then the render and IFC.

### Milestone 02.8 sequence

Milestone 02.8 proceeds in independently reviewable steps:

1. **3D mathematical foundation (ADR 0019):** `Point3`, `Vector3`, `Bounds3`
   and `Transform3` in `arq-geometry`, with unit/property tests and precision
   cases near 1e6 model units. This does not add 3D document entities.
2. **Wider 2D entities:** polyline vertex editing, block contents and explode,
   and text support under the existing document and editing contracts. The
   polyline vertex grips and transactional vertex editing (PR #35) and the
   transactional EXPLODE of block references (PR #36) are complete; their
   attribute values become texts (ADR 0023 D1). Texts are complete (ADR 0022: drawn with their letters
   in a built-in stroke font, transformed as a whole, one grip, content,
   height and rotation in Properties, the TEXT command; the drawing's own
   fonts and formatted MTEXT stay in phase 04). Blocks are complete (ADR
   0023). PLINE draws new polylines: straight segments and arcs tangent to
   the segment before, Arc and Line, Undo and Close, one undo step; widths
   and the other arc options come later (maintainer, 2026-10-21). Stage 2
   of the own model (ADR 0018 D2) follows.
3. **3D document model (ADR 0014 question 4):** decided by ADR 0024: a
   solid is our own B-rep; DWG ACIS is read into it and kept byte for byte
   until the solid is edited; Truck is the first temporary backend, after
   its review; the capabilities go read, see, measure, create, edit.
4. **Owned kernel, progressively:** implement and test each geometry capability
   in Rust in `arq-kernel`. A reviewed temporary backend (Truck first; OCCT a
   reference for differential tests) computes, behind an adapter, only what
   the kernel cannot do yet; a capability moves to the kernel after its
   acceptance suite passes (ADR 0020, amended; ADR 0024 D3).
5. **Curves, surfaces and solids, in this order** (ADR 0024 D4; the
   [geometry representations](references/geometry-representations.md)
   reference explains the choices):
   1. read: analytic geometry, then NURBS (both done);
   2. see: tessellation; edges in plan, shading with the GPU viewport;
   3. measure: exact bounds, area, volume, centroid;
   4. write ACIS from our B-rep, to save edited solids;
   5. create: primitives, extrusion and revolution of 2D profiles, seen
      first in wireframe views from AutoCAD's preset directions (ADR 0030);
   6. transform solids as a whole;
   7. booleans, owned: planar done (ADR 0032), then curved solids in
      milestone 02.15 (ADR 0033), no backend;
   8. fillets, chamfers, shelling, offsets, sweeps and lofts: Truck, then
      the kernel in the long run;
   9. the temporary backend retired when nothing uses it.

   Steps 1 to 6 need no backend.

**Where the 3D commands go:** the ribbon gets a tab of its own, **3D**,
for measuring, creating and editing solids (maintainer, 2026-10-31). It
joined the 2D drafting workspace's tabs (Home, Insert, Annotate, 3D, View)
with MASSPROP, the first 3D command, in its Analysis group.

## Modules and phases

| Module | Main phase |
|---|---|
| M01 CAD 2D/3D | 02 (core); 05 Free Geometry |
| M02 DWG/DXF interoperability | 03 |
| M03 BIM/IFC | 06 |
| M04 Topography and civil works | 07 |
| M05 Architecture and structures | 08 |
| M06 Building services (MEP) | 08 |
| M07 Environmental studies | 08 (pattern) |
| M08 Transport and infrastructure | 08 (pattern) |
| M09 Associative technical documentation | 04 |
| M10 Coordination | 10 |
| M11 Automation and extensions | 11 (the Python API exists since 02.3) |
| M12 Texture | 13 |
| M13 Nodes | 14 |
| M14 Materials | 15 |

## Old names

Before master plan 2.0, the ADR 0014 roadmap; the right-hand numbers are
those of 2026-10-13, which the next table updates:

| Before 2026-10-13 | Then |
|---|---|
| Phases 0, 1 | 00, 01 |
| Milestones 2.1–2.5 | 02.1–02.5 |
| 2.6 Spatial index and GPU viewport | 02.7 |
| 2.7 Wider CAD entities | 02.8 |
| 2.8 Projects | Phase 04 (project container) |
| Phase 3 CAD exchange and 2D documentation | 03 (exchange) and 04 (documentation) |
| Phases 4–8 | 05–09 |
| Phase 9 LuxCoreRender, 10 Optimization and distribution | 10, 11 |

Before [ADR 0035](architecture/adr/0035-phase-structure.md) (2026-11-10):

| Before 2026-11-10 | Now |
|---|---|
| 02.14 Free Geometry | Phase 05 Free Geometry (02.14 is now the basic 2D commands) |
| Phase 05 BIM and IFC | 06 |
| Phase 06 Topography and surfaces | 07 |
| Phase 07 Architecture, structures and MEP | 08 |
| Phase 08 Rendering and animation | 09 |
| Phase 09 Coordination and walkthroughs | 10 |
| Phase 10 Extensions and advanced optimization; milestones 10.1–10.4 (ArqLISP, ArqBasic) | 11; 11.1–11.4 |
| Phase 11 Cross-platform distribution | 12 |

## Branches

One branch per feature or fix: `feature/<topic>`, `fix/<topic>` (master
plan §13), a pull request to `main` each. Branches started before
2026-10-13 keep their names (`fase-2.5/edicion`).
