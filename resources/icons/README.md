# Icons

The application's SVG icons, sorted into folders by what they do in the
application: one folder per ribbon group or part of the window, so the
artwork for a command sits beside its neighbours in the interface. Code
reaches them through `arqstudiocad.paths.icons_dir()`; commands through
`arqstudiocad.ui.command_icons`.

## Folders

| Folder | What it holds | Where it shows | Loaded by |
|---|---|---|---|
| `icons_actions/` | File and history: New, Open, Save, Save As, Undo, Redo; the quick access toolbar's drop-down (`customize-quick-access.svg`); Close (`close-<size>.svg`); Open Recent (`recent-files-<size>.svg`) | Quick access toolbar, classic Standard toolbar, File and Edit menus | `command_icon`, `quick_access`; Close by `other_icon_files`; Open Recent by `recent_files_icon` |
| `icons_draw/` | The Draw group: Line, Polyline, Rectangle, Circle, Arc, Ellipse, Spline; the Circle and Arc drop-downs' ways (`circle-2p`, `circle-3p`, `arc-center`); Point, Multiple Points, Divide, Measure, Point Style, Boundary and Region (`point`, `multiple-points`, `divide`, `measure`, `point-style`, `boundary`, `region`), also in the group's slide-out panel | Ribbon Home › Draw, classic Draw toolbar, Draw menu, Format › Point Style, Draw › Boundary and Region | `command_icon`, `draw_icon_files` |
| `icons_modify/` | The Modify group: Move, Copy, Stretch, Rotate, Scale, Mirror, Offset, Trim, Extend, Break, Join, the three arrays, Fillet, Chamfer, Erase, Explode | Ribbon Home › Modify, classic Modify toolbar, Modify menu | `command_icon`, `modify_icon_files` |
| `icons_annotate/` | The Text group: Multiline Text, Single Line Text; the Dimensions group: Linear (`dimlinear-<size>.svg`), Aligned (`dimaligned-<size>.svg`); drawn before their commands (ADR 0061 D6): Dimension (`dim`, DIM's), Angular (`dimangular`), Radius (`dimradius`), Diameter (`dimdiameter`), Jogged (`dimjogged`), Arc Length (`dimarc`), Ordinate (`dimordinate`), Baseline (`dimbaseline`), Continue (`dimcontinue`); the Associative switch (`dimassoc`, DIMASSOC's; ADR 0067 D4); the Tables group: Table (`table`, ADR 0069 D3); the Annotation Scaling group (ADR 0073 D7), on its approved mockup: Add Current Scale (`object-scale-add`), Remove Current Scale (`object-scale-remove`), Object Scales (`object-scales`), Synchronize Positions (`object-scale-places`); beside the Text group's controls, 16 px only (ADR 0061 D7): style (`text-style`), height (`text-height`), justification (`text-justify`) | Ribbon Home › Text (its drop-down shows Multiline Text's), Annotate › Text, Dimensions, Tables and Annotation Scaling, Draw, Dimension and Modify menus | `command_icon`, `home_icon_files`; the controls' by `control_icon` |
| `icons_tables/` | The Table Editor tab (ADR 0069 D5): Insert (`insert`), rows and columns put in (`row-above`, `row-below`, `column-left`, `column-right`) and taken out (`remove`, `remove-column`), made alike (`even-columns`, `even-rows`) and fitted (`fit`); the six alignments (`align-…`); merging (`merge`, `merge-rows`, `merge-columns`, `unmerge`); the texts' height (`text-larger`, `text-smaller`) and color (`text-color`), the cells' fill (`fill`) and borders (`borders-…`), `clear-format`, `bold`, `italic`, `underline`; the numbers' `currency`, `percent`, `thousands`, `more-decimals`, `fewer-decimals`; the clipboard's `paste`, `cut`, `copy`, `format-painter`; `subtotals`, `total-row`, `sort-up`, `sort-down`, `fill-down`; AutoSum (`sum`), its Number Rows (`number-rows`), Insert Function (`function`), Recent (`recent`) and Show Formulas (`formulas`), and the groups of functions (`financial`, `logical`, `texts`, `dates`, `lookup`, `math`, `statistical`, `engineering`, `information`); blocks in cells (`block-in-cell`), their data (`block-data`) and Configure Block Table (`configure`); how texts are set (`wrap`, `shrink`, `fit-rows`, `justify`, `text-stacked`, `text-level`, `text-up`, `text-down`, `center-across`, `center-down`); lists and indents (`bullets`, `numbering`, `number-from-one`, `number-go-on`, `indent-less`, `indent-more`; the marks themselves are written, not drawn: `list_mark_icon`); Group Order (`group-order`); Close (`close`) | The Table Editor tab and the panels under its Alignment and Formulas groups; a table's right-click menu | `table_icon`, `table_icon_files` |
| `icons_hatches/` | The Hatch tab (ADR 0070 D4): Pick Points (`pick-points`), Remove (`remove`); the three kinds (`solid`, `gradient`, `pattern`); before each field, one for each kind: its color (`solid-color`, `first-color`, `pattern-color`), what goes behind or the second color (`background`, `second-color`), the layer (`…-layer`) and the transparency (`…-transparency`, `background-transparency`); `angle`, `gap`; where a pattern starts (`origin`, `origin-top-left`…, `origin-center`, `origin-drawing`) and a gradient centered (`centered`); islands (`islands-normal`, `islands-outer`, `islands-ignore`), texts left clear (`texts`), One Island (`island`), Mark Islands (`marks`); Separate Hatches (`separate`). Select, Match, the scale and Close are those of SELECT, MATCHPROP, SCALE and the Table Editor | The Hatch tab | `hatch_icon`, `hatch_icon_files` |
| `icons_layouts/` | Layouts (ADR 0072 D6), on its approved mockup: New (`layout-new`), From Template (`layout-template`), Page Setup (`layout-page`); plotting them (ADR 0074): Plot PDF (`layout-plot`), Preview (`layout-preview`), As Plotted (`layout-plotted`), Choose Table (`layout-plot-styles`). Their viewports (D4): New View (`viewport-new`), Rectangular (`viewport-rectangular`), Polygonal (`viewport-polygonal`), Object (`viewport-object`), one, two, three and four (`viewport-one`…); those chosen locked or not (`viewport-lock`, `viewport-unlock`), maximized and restored (`viewport-maximize`, `viewport-restore`), and what they show (`viewport-content`) | The Layout tab, the status bar, the viewport's menu, View › Layout Viewports | `command_icon`, `other_icon_files`; `viewport_icon`, `viewport_icon_files` |
| `icons_layers/` | Layer states (current, on/off, frozen, frozen in a viewport (`viewport-sun`, ADR 0072 D8), locked, plotted) and the Layers palette; the Layers command (`layer-properties-<size>.svg`); the layer tools (ADR 0060 D3): Layer Off (`layer-off`), Isolate (`layer-isolate`), Unisolate (`layer-unisolate`), Freeze (`layer-freeze`), Lock (`layer-lock`), Unlock (`layer-unlock`), Match (`layer-match`), Make Object's Layer Current (`layer-make-current`), Change to Current Layer (`layer-to-current`), Turn All Layers On (`layers-on`), Thaw All Layers (`layers-thaw`) | Layers panel; ribbon Home › Layers; Format › Layer Tools | `layers_panel`; `command_icon`, `home_icon_files` |
| `icons_block/` | The Block group: Insert, Create Block, Edit Block; the block editor's Save Block and Close Block Editor | Ribbon Home › Block, the Block Editor tab, Insert menu | `command_icon`, `home_icon_files`, `other_icon_files` |
| `icons_properties/` | The Properties group: Match Properties; Linetype (`linetype-<size>.svg`) | Ribbon Home › Properties; Linetype in the Format menu | `command_icon`, `home_icon_files`; Linetype by `other_icon_files` |
| `icons_modeling/` | The 3D tab: Box, Wedge, Cylinder, Cone, Sphere, Torus, Extrude, Revolve; Union, Subtract, Intersect; Mass Properties | Ribbon 3D › Modeling, Solid Editing, Analysis; the menus | `command_icon`, `other_icon_files` |
| `icons_view/` | The View tab: Zoom, Pan, Orbit (`orbit-<size>.svg`), 3D Views; the Blocks, Properties and Budget palettes; Active Palettes (`active-palettes-<size>.svg`, PALETTES's) and, for Palette Settings' list, History (`history-palette-<size>.svg`) and the command line (`command-line-palette-<size>.svg`); the navigation bar's Home (`home-view-<size>.svg`) and Zoom Extents (`zoom-extents-<size>.svg`); -VIEW's ten preset views (`view-top`, `view-sw-iso`…); Model Viewports' Viewports (`viewports-<size>.svg`, -VPORTS's) and Join (`viewports-join-<size>.svg`, -VPORTS J's) | Ribbon View › Navigate, Views, Viewports, Palettes; Home › Block's Insert list (Blocks); the View menu; the navigation bar over model space (ADR 0050 D4), whose Pan is PAN's icon, Zoom RTZOOM's (ZOOM's magnifier) and Orbit 3DORBIT's; 3D Views' list | `command_icon`, `other_icon_files`; `navigation_icon`; `view_icon`; `palette_icon` |
| `icons_manage/` | The Manage tab: Units (`units-<size>.svg`), Scale List (`scale-list-<size>.svg`, SCALELISTEDIT's; ADR 0073), Ribbon Tab Order; Rename, Purge; Interface Settings (`interface-settings-<size>.svg`, CUI's), Edit Aliases (`edit-aliases-<size>.svg`, ALIASEDIT's) and Toolbars (`toolbars-<size>.svg`, TOOLBAR's; ADR 0055); the gear at the right of a ribbon group's name (`group-settings-16.svg`, shown at 10 px; ADR 0061 D4) | Ribbon Manage › Drawing, Interface (its Configuration button, CUI's); Units also in the Format menu and File › Drawing Utilities; Scale List also in the Format menu; Rename in the Format menu, Purge in File › Drawing Utilities; Interface Settings in the Tools menu; the three in Interface Settings' lists and on any toolbar the user puts them; the gear on the name strip of Home › Text and Annotate › Text | `command_icon`, `other_icon_files`; the gear by `group_settings_icon` |
| `icons_tools/` | Options, Drafting Settings; Distance, ID Point; Select Objects (`select-objects`, for SELECT) | Tools menu; Tools › Inquiry; the Boundary Creation dialog's Select Objects and New | `command_icon`, `other_icon_files` |
| `icons_start/` | The start page (ADR 0063): Help and Support, What's New, the thumbnails and list views, the manuals' book, a drawing without a preview (`drawing-file.svg`); the document tabs' close (`close-tab.svg`), drawn for its approved board; the + that makes a layout (`plus.svg`, ADR 0072 D6); Start Page (`start-page-<size>.svg`, STARTPAGE's: a house with an orange roof and the recent files' lines, unlike the navigation bar's Home) | The start page; the document tabs; the layouts' strip; File › Start Page | `start_icon`, `start_page_icon`; the tabs by `document_tabs` |
| `icons_marks/` | Marks, not commands: the custom mark (`custom-<size>.svg`), beside what the user made (ADR 0050 D6) | The POLAR menu's and Drafting Settings' additional angles | `mark_icon`, `custom_mark` |
| `cursors/` | Cursors, one drawing for both themes, light with a dark rim: Orbit's (`orbit.svg`, ADR 0050 D7), its hot spot in the middle; the real-time zoom's magnifier with its plus and minus (`zoom.svg`, ADR 0050 D4), its hot spot in the lens's middle | Over model space while 3DORBIT runs or the view cube is dragged; while RTZOOM runs | `orbit_cursor`, `zoom_cursor` |
| `icons_snaps/` | The status bar's switches, 18 px: Grid (`grid-18.svg`), Snap (`snap-18.svg`), OSNAP, OTRACK (`object-tracking-18.svg`), POLAR (`polar-tracking-18.svg`), ORTHO, ISODRAFT (`isodraft-18.svg`), DYN (`dynamic-input-18.svg`, Dynamic Input: the cursor's crosshair, a field beside it and its dashed line from the point), LWT (`lineweight-18.svg`) and Transparency (`transparency-18.svg`, the checkerboard of see-through images); All Annotations (`annotations-18.svg`, a letter at two sizes; ADR 0073); snap display. The newer ones in the house's grey and orange (maintainer, 2026-12-10, proposal B of the canvas) | Status bar | `drafting_icon` |
| `io.github._3djlchb.ArqStudioCAD.svg` | The application's icon | Desktop, window | packaging |

A group without artwork yet has no folder; it gets one, named after its
ribbon group or menu, with its first icon.
An icon used by one group only lives in that group's folder; one shared by
several lives with the group that owns the command.

Inside a folder, icons that change with the theme sit in `dark-themes/` and
`clear-themes/`, with the same file names in both, every icon drawn in
colors that read on its theme's backgrounds (maintainer, 2026-12-07): no
icon is shared by both themes. The Layers panel's states use, on dark
themes, grey `#A3AAB3` for off, cyan `#00C8FF` for frozen, locked and
plotted, green `#1DB954` for current; on light ones, grey `#7D848C`, blue
`#0B6FA6` and green `#15803D`. The bulb stays orange `#FF8A1F` and the
not-plotted slash red `#E5484D` in both. `test_layer_snap_icons.py` checks a
3:1 contrast on the theme's backgrounds.

## Names and sizes

- Command icons: `<drawing>-<size>.svg`, one file per pixel size, Open CAD
  Studio's two (maintainer, 2026-12-07): 16 (menus, small ribbon buttons,
  classic toolbars) and 32 (large ribbon buttons). Both themes have both.
  `command_icons.SizedSvgEngine` draws each size from its own file: the 32 px
  drawing from 24 px up (Open CAD Studio's `LARGE_ART_MIN`), the 16 px one
  below; Qt's SVG engine would scale the last file added to every size.
- Single-size icons: `<name>.svg` (actions, drawn at 24 and scaled) or
  `<name>-<size>.svg` (status bar switches at 18).

## House style (command icons)

- `viewBox="0 0 24 24"` at every size, `fill="none"`, round caps and joins.
- Stroke: `#D4D7DC` on dark themes, `#3D434B` on light ones.
- Stroke width by size: 16 px → 2.25; 32 → 1.5.
- Orange `#FF8A1F` dots mark the points the command asks for (a line's two
  ends, a rectangle's opposite corners, a circle's center), radius by size:
  16 → 2.5; 32 → 2.
- Modify icons give each stroke a role, on a `<g>` holding its stroke:
  the theme's color for what is there, the same at `stroke-opacity="0.45"`
  for what goes or was there before (a trimmed end, a moved object's
  start), and orange for what the command makes or changes; orange dots
  still mark the points it asks for (a base point, a center). The light
  theme's drawings differ from the dark ones in color only.
- Plain SVG: no editor metadata, embedded images or styles.
- A small icon stands without its name (ADR 0067), so each has a silhouette
  of its own at 16 px: Break, Join, Move, Copy, Fillet and Chamfer were
  drawn again for it (maintainer, 2026-12-23), and `test_modify_icons.py`
  measures how much of each pair overlaps.

- The Text, Layers, Block and Properties icons (maintainer, 2026-12-07,
  reviewed on the ribbon mockup's canvas; Text in its option A) use the same
  roles: orange for what the command makes or works on (the text, the
  current layer, the block, the pencil, the brush), the theme's color for
  the rest. A block is drawn as a square with a diagonal in Insert and Edit
  Block.

- The layer tools' icons (maintainer, 2026-12-23, reviewed on the canvas):
  what the tool does in orange over the edge of a sheet, the layer; the
  bulb, snowflake, padlock and sun of the layer list's states.

- The dimension icons (maintainer, 2026-12-07 and 2026-12-15, proposal A
  of the canvas board "Iconos de los tipos de cota"): what is measured in
  the theme's color, the dimension in orange with filled arrowheads,
  orange dots at the points picked; extension lines of an earlier
  dimension at `stroke-opacity="0.45"`.

- The 3D, View and Manage icons, the block editor's and the menus' Close,
  Options and Drafting Settings (maintainer, 2026-12-09, reviewed on the
  canvas; Budget with a dollar sign) use the same roles: the theme's color
  for what is there, faded for what goes (the parts a Boolean drops), orange
  for what the command makes or works on (an extrusion's volume, a
  revolution's turn, a palette's contents) and the points it asks for.

- The Dimensions icons (ADR 0059, maintainer 2026-12-14, option A of the
  canvas): the measured object and the extension lines in the theme's
  color, the dimension line and its filled arrowheads in orange, orange
  dots at the two points the command asks for; Aligned's along a slanted
  object.

- The Units icon (ADR 0053 D6, maintainer 2026-12-12, option B of the
  canvas) is a ruler on the diagonal in the theme's color, its tick marks
  in orange: the lengths the command sets.

`tests/python/test_command_icons.py`, `test_modify_icons.py`,
`test_home_icons.py`, `test_other_icons.py` and `test_view_variant_icons.py` check the sizes,
the folders and this style for the newest drawings.

- **The preset views are an exception** (maintainer 2026-12-14): the
  3D Views cube with the face seen filled in translucent orange
  (`fill-opacity` 0.35); a face behind the cube (Bottom, Right, Back)
  shows the cube's hidden edges dashed, in the theme's stroke color, as
  seen through it. The isometric views put a pick point on the top
  corner they are seen from.

- **The custom mark is an exception** (ADR 0050 D6, maintainer
  2026-12-09): a filled silhouette, head and shoulders, in the theme's
  stroke color, nothing stroked and no background. Backgrounds are kept
  for its later variants. On a highlighted row it is drawn in the
  highlighted text's color.
