# 0057. Visual styles: Shaded, Shaded with Edges, Hidden and X-Ray

Date: 2026-12-14 · Status: Proposed (its choices made by the maintainer, 2026-12-14) · Milestone 02.20 · Builds on [0050](0050-model-space-overlays.md) D2 (the style bracket), [0052](0052-model-viewports.md) (each viewport keeps its style), [0024](0024-3d-document-model.md) D4 (seeing a body), [0031](0031-free-geometry.md) D5 (shading on the CPU), [0054](0054-gpu-projection.md) (the GPU projects the views) and [0013](0013-application-shell.md) D5.8 (the floor)

## Context

The viewport controls' `[visual style]` bracket (ADR 0050 D2) lists
AutoCAD's six classic styles:
- 2D Wireframe and Wireframe are built; they draw what is drawn today;
- Hidden, Shaded, Shaded with Edges and X-Ray are shown disabled,
  "Coming later".

Each tiled viewport already keeps its style in the drawing, as AutoCAD
does (ADR 0052, amendment of 2026-12-13; `arq-document`'s
`visual_styles.rs`). It writes the handle of the VISUALSTYLE object and
the older render mode, and it reads either back. So the file side is
done. What is missing is drawing them.

Today nothing has faces:
- the kernel turns a body into its **wireframe** only: edges and isolines
  (`Body::wireframe`, ADR 0024 D4);
- the scene holds lines, conics and flat fills;
- neither renderer tests depth:
  - the CPU rasterizer draws in order;
  - the GPU's depth attachment holds the translucency keys (ADR 0048 D3),
    not a distance.

ADR 0031 D5 had already asked the CPU to shade free forms: triangles, a
fixed light, a depth buffer, edges over them, kept as the GPU's fallback.
This ADR builds that for every object and both renderers.

The maintainer wants these four styles now, and more later (Realistic,
Conceptual, Shades of Gray, Sketchy) on the same ground.

## Decision

### D1 — The order: Shaded first *(maintainer)*

The styles come in four deliveries, each its own PR, each building on the
one before:

1. **Faces, depth and Shaded** (D2–D5): the triangles, the depth buffer
   in both renderers, the Shaded style, and the commands (D7).
2. **Shaded with Edges:** D6's edges drawn over the faces.
3. **Hidden:** faces in the background color, edges and silhouettes drawn
   (D6).
4. **X-Ray:** faces half transparent, edges seen through them.

Each style is enabled in the bracket's menu when its delivery lands (ADR
0050 D2's rule); until then it stays "Coming later".

### D2 — What has faces: as AutoCAD *(maintainer)*

In the four styles, these objects show faces:
- **Solids, regions, bodies and surfaces:** their B-rep faces,
  triangulated by the kernel (D3).
- **3DFACE, polyface and polygon meshes, and MESH:** their own faces,
  as they are (MESH at its cage until free geometry smooths it, ADR 0031).
- **2D objects with a thickness:** the walls ADR 0038 D4 draws as lines
  become faces; closed ones (circles, closed polylines, 2D SOLID and TRACE)
  are capped top and bottom, as AutoCAD caps them.

Everything else (lines, arcs, polylines without thickness, text,
dimensions, hatches) is drawn as today, as lines and flat fills, but it
takes part in the depth test: a solid in front hides it.

Blocks show their contents' faces, placed by the insert.

### D3 — Triangles in the kernel, kept in the document's cache

- `arq-kernel` learns `Body::mesh(chord)`. It returns each face as
  triangles that stray at most `chord` from its surface, each vertex with
  its surface normal, so that curved faces shade smoothly. A face is
  trimmed by its loops, with the same left-of-the-loop rule the
  isolines use (ADR 0024 D4).
- The chord follows the view's zoom band, as conics do (ADR 0054). A mesh
  is worked out once per band and kept beside the wireframes in the
  document's cache. It is derived, never saved, and dropped when its
  entity changes (contract §8).
- The other faces of D2 are made in `arq-document`, as the walls are now.
- The whole of it is Rust. Python never sees a triangle (contract,
  ADR 0001).

### D4 — Depth, in both renderers *(maintainer)*

The four styles draw on **both** the GPU and the CPU, from the first
delivery:
- the CPU is the GPU's fallback (ADR 0013 D5.8);
- on the reference machine it is what draws, since its Vulkan is software
  (ADR 0007);
- a style the CPU did not draw would leave the floor without it.

In a style other than the two wireframes, both renderers:
- **project every view through the space path**, the plan included:
  AutoCAD shades the top view too. The 2D wireframe's plan shapes stay as
  they are;
- **test depth.** The depth is taken relative to the view, between the
  near and far planes of the scene's box, so survey coordinates keep
  their precision (ADR 0013 D5.3):
  - the GPU gets a depth attachment of its own for this, beside the
    translucency keys;
  - the CPU gets a depth buffer, one `f32` per pixel.

The two renderers are tested against each other, as ADR 0054 tests the
projection: same scene, same view, the same pixels within a tolerance.

### D5 — Shading

- **Light:** AutoCAD's default lighting. It is a light that follows the
  viewpoint, from the viewer's upper left, plus an ambient term, so that
  no face is black. There are no shadows or textures.
- **Color:** a face takes its object's color (ByLayer, ByBlock, ACI or
  true color), lit by the light.
- **Smooth shading:** the vertex normals are interpolated across the
  triangle (Gouraud on the CPU, per fragment on the GPU; the test
  tolerance allows for the difference).
- **Back faces** are drawn, lit from their side: a surface or an open
  mesh has two.
- **Transparency** (ADR 0048) applies to faces as it does to lines.
- **One formula:** the same shading code is used by both renderers, in
  Rust and in WGSL, with a test that they agree.

### D6 — Edges and silhouettes

| Style | Faces | Edges | Edges behind faces |
|---|---|---|---|
| Shaded | lit | none | — |
| Shaded with Edges | lit | the wireframe's edges and isolines, in the object's color | hidden |
| Hidden | the background color | edges and **silhouettes** | hidden |
| X-Ray | lit, 50 % opaque | edges and isolines | seen through the faces |

- In Shaded with Edges and in Hidden, edges are drawn just in front of
  the faces they lie on (a small depth offset), so they do not flicker.
- A **silhouette** is where a curved face turns away from the viewer: the
  edges of the mesh between a triangle that faces the viewer and one that
  does not. They are worked out per view on the CPU from the mesh's
  adjacency, and handed to both renderers as lines. Planar faces have
  none: their edges are their outline.
- Lines that are not edges (D2's "everything else") are drawn as in
  wireframe, under the depth test.

### D7 — Commands and the View tab *(maintainer)*

- **`VSCURRENT`** (alias `VS`, es `ESTILOVISUAL` with alias `EV`):
  - it asks for the style with AutoCAD's options:
    `[2dwireframe/Wireframe/Hidden/Shaded/shaded with Edges/X-ray/Current]`;
  - a style not yet built is refused with a message, not offered;
  - it changes the current viewport's style, as the bracket does.
- **`SHADEMODE`** runs `VSCURRENT`, as in AutoCAD.
- **The View tab gets a Visual Styles group:** a combo of the styles, with
  each style's picture (the cube of ADR 0050 D2), showing the current
  viewport's.
- **The Visual Styles Manager** (`VISUALSTYLES`, editing and creating
  styles) comes later.

The style is the viewport's, kept in the drawing; changing it modifies
the drawing but is not an edit and is not undone (ADR 0052).

### D8 — Measured on the floor

Delivery 1 does not ship until it is measured on the reference machine
(`docs/testing/reference-machine.md`), with the CPU drawing. The
measurement is:
- a drawing of solids with many curved faces;
- orbiting it in Shaded, which must stay interactive;
- the time to triangulate it the first time.

Its numbers, and the chord limits they lead to, are added to that table.
Shading costs nothing in the two wireframe styles: their path does not
change.

### Amendments from delivery 1

What building Shaded taught, kept here so that deliveries 2–4 start
from it:

- **D3, the chord.** A mesh is worked out once per solid, not per zoom
  band: its chord is 1/200 of the solid's size. 1/1000, as the wireframe's
  isolines, made 400 curved solids take 5.9 s to triangulate and 635 ms a
  CPU orbit step on the development machine; 1/200 takes 1.6 s and
  150 ms, and still looks round. A finer mesh when zoomed in is later.
- **D5, the light.** The light is worked out per vertex, in Rust, for
  both renderers, and handed to them lit: Gouraud on the GPU too, not per
  fragment in WGSL. One formula, in one place, and the two renderers'
  pixels agree without a tolerance for the difference.
- **D4 and ADR 0048, translucency.** In a shaded style the GPU's key
  attachment holds the depth. Translucent faces and lines are drawn last,
  blended, tested against the depth but not writing it, without ADR
  0048's run keys: where two translucent runs overlap they add up.
- **Known limits of delivery 1:**
  - lines are drawn continuous in shaded styles: their linetypes wait;
  - a hatch gives no faces, since it is drawn as outlines only;
  - on the development machine a CPU orbit step of 400 curved solids is
    still over 100 ms (D8): the reference machine's numbers decide the
    chord's limits.

### Amendments from delivery 2 (2026-12-22)

Shaded with Edges, built:

- **The edges are the wireframe's own lines.** Delivery 1 already marked
  which of an entity's lines in space stand for its faces (`faced`: a
  solid's edges and isolines, a thickness's outline), hidden in Shaded.
  Shaded with Edges keeps them in the shade, in the object's color, its
  lineweight and its transparency. Nothing new is worked out from the
  document, and the edges are the very isolines the wireframe draws.
  Lines that are not edges are drawn as in Shaded.
- **A flag beside `shaded`.** The scene and `CadView` keep `edges` beside
  `shaded` (`Scene::with_edges`, `CadView.edges`). Turning edges on or off
  works the shade out again, without reading the document. A turn, a
  restyle, an edit and a rebuild keep the flag. Hidden and X-Ray will set
  it too, with their own faces (`views.EDGED_STYLES`). The preview kept on
  save (ADR 0063 D5) is drawn with it: `(background, view, shaded,
  edges)`.
- **D6's depth offset, by slope.** Delivery 1's constant offset lets a
  line on a flat face win, but not on a face seen at a grazing angle:
  there the face's depth changes fast across a pixel, and an isoline on a
  cylinder's side, drawn half a pixel either side of its exact place, broke
  up. So opaque faces are pushed back by their depth's slope across a
  pixel, as `glPolygonOffset`'s factor (`FACE_SLOPE_BIAS`, 1). On the GPU
  it is the depth bias's `slope_scale`; on the CPU it is the same
  gradient, worked out once a triangle. Lines behind faces are still
  hidden. Shaded itself draws the same pixels, as fast.
- **Measured** with `tools/shaded_measure.py`, which now times Shaded
  with Edges too, on the development machine, 400 curved solids,
  1280 × 800, CPU:
  - Shaded's orbit step is unchanged, 42.0 ms on `main` and 41.1–42.0 ms
    now;
  - Shaded with Edges takes 45.1–46.4 ms, 1.09–1.12 times Shaded.
  - On the reference machine (D8,
    [measured](../../testing/reference-machine/2026-12-22/visual-styles.txt)):
    123 ms an orbit step, 1.14 times Shaded's 108.

### Amendments from delivery 3 (2026-12-22)

Hidden, built:

- **The style by its name, not by flags.** Delivery 2's `edges` flag gives
  way to `arq_render::VisualStyle` (Wireframe, Shaded, ShadedWithEdges,
  Hidden), read from the application's names. `Scene::build_in_style` and
  `Scene::in_style` take it, and `CadView.visual_style` sets it by name,
  in place of `CadView.edges`. The preview kept on save takes the name
  too: `(background, view, style)`. Python no longer maps styles to
  flags; the renderer decides what each style draws. Between two shaded
  styles the shade is worked out again without reading the document.
- **Faces in the background's color.** Hidden's faces are unlit and
  opaque, even on a translucent layer, as AutoCAD's Hidden draws no face
  see-through. Each renderer colors them with the background it draws
  on, so they hide what lies behind them on a dark or a light
  background alike. The edges are drawn over them as in Shaded with
  Edges.
- **Silhouettes.** As D6 says, they are worked out on the CPU for each
  view, from the mesh's adjacency, and handed to both renderers as lines
  in the face's color. Building them taught three things:
  - *Neighbours by their points, welded.* A mesh repeats its points
    along its seams, so two triangles are neighbours when their ends lie
    at the same points, not when they share indices: on a sphere,
    matching by index leaves most edges unshared. The copies of a point
    are worked out apart and differ in their last bits, and in which bits
    differ with each system's sine and cosine. Matched by their exact
    bits they left a sphere's seam stitched with triangles of no area
    that met nothing. That drew no wrong silhouette on Linux, but drew
    one across a sphere on Windows. Points within 1e-9 of the mesh's size
    are therefore one (welded through a grid), and a triangle two of
    whose corners weld into one shares no edge: the triangles beside it
    meet across it.
  - *Only smooth edges.* A silhouette crosses only an edge where both
    triangles carry the same normal at both ends (within about 0.8°). A
    crease, such as a box's edge, is the edge of two faces and is drawn
    already: a box has no silhouette, as D6 says of planar faces.
  - *Facing by the triangle's plane.* A triangle faces the viewer as its
    plane does, turned to the side its corners' normals point to. The sum
    of the normals alone put the turn across a quad's diagonal, and a
    cylinder lost a silhouette. A triangle of no area, as a mesh makes at
    a pole, takes its corners' normals instead: a sine under 1e-6, far
    under any true triangle's.
  - *Drawn just out of the outline.* A silhouette lies where its own
    faces turn edge-on, so whether they hide it is down to how a
    rasterizer rounds: the slope bias that keeps isolines whole is not
    enough there, and Apple's GPU hid stretches that the CPU and other
    GPUs drew. Each silhouette therefore carries its side away from the
    surface (away from the third corners of the two triangles that meet
    there, or at a pole from the middle of its mesh), and both renderers
    draw it its width plus half a pixel out of the outline, where no face
    of its own lies.
  - The adjacency is worked out the first time a mesh is drawn Hidden,
    across the cores, and kept for every view.
- **Measured** with `tools/shaded_measure.py` (development machine, 400
  curved solids, 1280 × 800, CPU):
  - Hidden's orbit step takes 1.24–1.48 times Shaded's (58–70 ms; the
    machine was loaded in the later runs, Shaded itself moving from 43
    to 50 ms);
  - the first Hidden scene, which welds each mesh and finds its
    neighbours, takes 100–127 ms (55 ms before welding, 403 ms when
    found one mesh after another);
  - Shaded and Shaded with Edges are unchanged.
  - On the reference machine (D8, the same report): 159 ms an orbit
    step, 1.48 times Shaded's, about 6 steps a second.

### Amendments from delivery 4 (2026-12-23)

X-Ray, built. The maintainer chose (2026-12-23):

- **Faces at least half see-through.** X-Ray's faces are lit as in
  Shaded and drawn at 50 % transparency, unless their object is already
  more transparent: an object at 80 % stays at 80 %.
- **Edges behind a face veiled by it.** The edges and isolines are drawn
  as in Shaded with Edges. Those in front of every face stay crisp; those
  behind a face are seen through it, veiled by it, and more so behind
  several. This gives depth, as when looking through glass.

To draw that, in every shaded style alike:

- **Lines write the depth**, a little nearer than they lie, where they
  cover at least half a pixel (on the GPU, its line pipelines write it).
  A translucent face behind a line no longer veils it. Before, it did,
  in Shaded too, on a translucent layer.
- **Translucent faces are pushed back by their slope**, as opaque ones
  are (amendments from delivery 2), so they do not veil the edges lying
  on them.
- **Headroom for the push.** The scene's depths now take the near half
  of the depth's range (`DEPTH_SPAN`), and a face is pushed back no
  further than 0.49 (`MAX_SLOPE_BIAS`, the GPU's bias clamp too). Before,
  a face at the far end, pushed back, fell past it. The GPU clamped it
  onto its cleared depth and dropped it, while the CPU drew it, which
  showed in X-Ray at the back of a sphere. `LINE_DEPTH_BIAS` is halved
  with the range, so it is still a ten-thousandth of the scene's depth.
- **All six styles are built.** `BUILT_STYLES` keeps listing them, so a
  style added later shows "Coming later" until it is drawn.
- **Known limit, X-Ray in the drawing.** AutoCAD has no render mode of
  its own for X-Ray: a viewport keeps it through the drawing's
  VISUALSTYLE object "X-Ray". AutoCAD's drawings have that object, so
  X-Ray is kept in them. A drawing the application creates has none, so
  X-Ray is kept as Shaded's render mode and read back as Shaded. Lifted
  by delivery 5.
- **Measured** with `tools/shaded_measure.py` (development machine, 400
  curved solids, 1280 × 800, CPU, the machine loaded):
  - X-Ray's orbit step takes 43.5–45.2 ms, 1.01–1.02 times Shaded's;
  - the other styles take 1–4 % more than on `main` (Shaded 43.1–44.3
    ms against 42.4–42.7), within the noise;
  - on the reference machine (D8, the same report): 124 ms an orbit
    step, 1.15 times Shaded's.

### Amendments from delivery 5 (2026-12-22)

X-Ray kept in the drawings the application creates. The maintainer chose
(2026-12-22):

- **Only X-Ray, when chosen.** The first viewport set to X-Ray in a
  drawing without an "X-Ray" VISUALSTYLE object adds AutoCAD's, entered in
  the drawing's `ACAD_VISUALSTYLE` dictionary, which owns it. Every later
  viewport points to that one. A drawing never set to X-Ray is written as
  before, and AutoCAD's other visual styles are not added: the other
  five keep their render modes.
- **AutoCAD's values.** The object is AutoCAD 2018's own, field by field
  and with its 58 properties, as a public sample holds it
  (`anonymous-names.dwg`); a test compares the two.
- **By version.** A viewport names its visual style from DWG and DXF
  2007 on, where X-Ray is kept. A drawing saved as 2004 or 2000 keeps the
  render mode alone, so X-Ray is read back as Shaded there, as AutoCAD
  reads it.
- **A drawing without the dictionary** (none the application makes) is
  given no object; X-Ray is read back as Shaded there, as before.
- **Not an edit**, as the style is not, and undo leaves it. An undo puts
  the drawing's tables and objects back as they were, but not its
  viewports (ADR 0052). So a viewport's visual style object that the
  objects put back lack, an X-Ray one added since, is kept from the
  objects taken away, with its dictionary entry; the viewport never points
  to an object the drawing does not have. AutoCAD's drawings carry the
  style anyway.
- **Still to validate:** opening the saved drawings in AutoCAD and
  ProgeCAD (on the Windows laptop), and their AUDIT.

### Amendments from ADR 0072's delivery 7 (2026-12-27)

Checked in ProgeCAD 2026 ([report](../../testing/progecad-layouts.md)): it reads
a viewport's visual style only from its VISUALSTYLE object and ignores the
render mode, so Hidden and the shaded styles came there as 2D Wireframe.

- **Every style but 2D Wireframe is given its object**, when chosen, as X-Ray
  is. This replaces "Only X-Ray, when chosen" above: AutoCAD's other styles
  are now added too, each only when a viewport uses it. 2D Wireframe needs
  none, and a drawing that never leaves it is written as before.
- **AutoCAD's values** for each, from the same public sample, compared by the
  same test.
- **The rest stays:** the render mode is written too; the object is named from
  2007 on; it is not an edit.
- **Validated in ProgeCAD:** it keeps the styles, X-Ray among them, with 0
  errors in its AUDIT, and plots Hidden with its hidden lines removed. AutoCAD
  is still to validate.

## Consequences

- Delivery 1 is the largest: kernel triangulation, the faces cache, a
  depth buffer in the CPU rasterizer, a depth attachment and a lit
  pipeline on the GPU, the shared shading formula, VSCURRENT/SHADEMODE
  and the View tab's group. Deliveries 2–4 reuse it with little new
  machinery (silhouettes are the one new algorithm, in delivery 3).
- The plan view in a shaded style goes through the space path, which is
  slower than the plan shapes. Only those styles pay for it.
- Picking is unchanged: it still picks by projected edges (ADR 0030),
  even where a face hides the edge. Picking the nearest face, as AutoCAD
  does in shaded styles, is later, with ADR 0031 D6's picking in 3D.
- Plotting a shaded viewport (`SHADEPLOT`), the other styles and the
  Visual Styles Manager are later. The menu keeps listing only the six.
- ADR 0050's "later" list takes this ADR for its visual styles.
