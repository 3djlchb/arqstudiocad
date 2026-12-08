# Icons

The application's SVG icons, sorted into folders by what they do in the
application: one folder per ribbon group or part of the window, so the
artwork for a command sits beside its neighbours in the interface. Code
reaches them through `arqstudiocad.paths.icons_dir()`; commands through
`arqstudiocad.ui.command_icons`.

## Folders

| Folder | What it holds | Where it shows | Loaded by |
|---|---|---|---|
| `icons_actions/` | File and history: New, Open, Save, Save As, Undo, Redo; the quick access toolbar's drop-down (`customize-quick-access.svg`) | Quick access toolbar, classic Standard toolbar, File and Edit menus | `command_icon`, `quick_access` |
| `icons_draw/` | The Draw group: Line, Polyline, Rectangle, Circle, Arc, Ellipse, Spline | Ribbon Home › Draw, classic Draw toolbar, Draw menu | `command_icon`, `draw_icon_files` |
| `icons_modify/` | The Modify group: Move, Copy, Stretch, Rotate, Scale, Mirror, Offset, Trim, Extend, Break, Join, the three arrays, Fillet, Chamfer, Erase, Explode | Ribbon Home › Modify, classic Modify toolbar, Modify menu | `command_icon`, `modify_icon_files` |
| `icons_annotate/` | The Text group: Multiline Text, Single Line Text | Ribbon Home › Text (its drop-down shows Multiline Text's), Draw menu | `command_icon`, `home_icon_files` |
| `icons_layers/` | Layer states (current, on/off, frozen, locked, plotted) and the Layers palette; the Layers command (`layer-properties-<size>.svg`) | Layers panel; ribbon Home › Layers | `layers_panel`; `command_icon`, `home_icon_files` |
| `icons_block/` | The Block group: Insert, Create Block, Edit Block | Ribbon Home › Block, Insert menu | `command_icon`, `home_icon_files` |
| `icons_properties/` | The Properties group: Match Properties | Ribbon Home › Properties | `command_icon`, `home_icon_files` |
| `icons_snaps/` | Drafting switches (ORTHO, OSNAP, snap display) | Status bar | `drafting_icon` |
| `io.github._3djlchb.ArqStudioCAD.svg` | The application's icon | Desktop, window | packaging |

A group without artwork yet has no folder; it gets one, named after its
ribbon group, with its first icon, for
instance `icons_modeling/` (3D Modeling and Solid Editing), `icons_view/`
(Navigate, Views, Palettes).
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

- The Text, Layers, Block and Properties icons (maintainer, 2026-12-07,
  reviewed on the ribbon mockup's canvas; Text in its option A) use the same
  roles: orange for what the command makes or works on (the text, the
  current layer, the block, the pencil, the brush), the theme's color for
  the rest. A block is drawn as a square with a diagonal in Insert and Edit
  Block.

`tests/python/test_command_icons.py`, `test_modify_icons.py` and
`test_home_icons.py` check the sizes, the folders and this style for the
newest drawings.
