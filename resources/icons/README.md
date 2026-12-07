# Icons

The application's SVG icons, sorted into folders by what they do in the
application: one folder per ribbon group or part of the window, so the
artwork for a command sits beside its neighbours in the interface. Code
reaches them through `arqstudiocad.paths.icons_dir()`; commands through
`arqstudiocad.ui.command_icons`.

## Folders

| Folder | What it holds | Where it shows | Loaded by |
|---|---|---|---|
| `icons_actions/` | File and history: New, Open, Save, Save As, Undo, Redo | Ribbon File and History groups, classic Standard toolbar, File and Edit menus | `command_icon` |
| `icons_draw/` | The Draw group: Line, Polyline, Rectangle, Circle, Arc, Ellipse, Spline | Ribbon Home › Draw, classic Draw toolbar, Draw menu | `command_icon`, `draw_icon_files` |
| `icons_layers/` | Layer states (current, on/off, frozen, locked, plotted) and the Layers palette | Layers panel | `layers_panel` |
| `icons_snaps/` | Drafting switches (ORTHO, OSNAP, snap display) | Status bar | `drafting_icon` |
| `io.github._3djlchb.ArqStudioCAD.svg` | The application's icon | Desktop, window | packaging |

A group without artwork yet has no folder; it gets one, named after its
ribbon group, with its first icon: `icons_modify/` (Modify), then for
instance `icons_annotate/` (Text), `icons_block/` (Block), `icons_modeling/`
(3D Modeling and Solid Editing), `icons_view/` (Navigate, Views, Palettes).
An icon used by one group only lives in that group's folder; one shared by
several lives with the group that owns the command.

Inside a folder, icons that change with the theme sit in `dark-themes/` and
`clear-themes/`, with the same file names in both. Icons that read on both
themes (the layer states) sit in the folder itself.

## Names and sizes

- Command icons: `<drawing>-<size>.svg`, one file per pixel size: 18 (menus,
  small buttons), 24, 32, 48 and 54 (ribbon buttons). Both themes have every
  size. `command_icons.SizedSvgEngine` draws each size from its own file
  (the smallest at least as big as asked, so menus' 16 px use the 18 px
  drawing); Qt's SVG engine would scale the last file added to every size.
- Single-size icons: `<name>.svg` (actions, drawn at 24 and scaled) or
  `<name>-<size>.svg` (status bar switches at 18).

## House style (draw commands)

- `viewBox="0 0 24 24"` at every size, `fill="none"`, round caps and joins.
- Stroke: `#D4D7DC` on dark themes, `#3D434B` on light ones.
- Stroke width by size: 18 and 24 px → 2; 32 → 1.5; 48 → 1.25; 54 → 1.2.
- Orange `#FF8A1F` dots mark the points the command asks for (a line's two
  ends, a rectangle's opposite corners, a circle's center), radius by size:
  18 → 2.5; 24 → 2.25; 32 → 2; 48 → 1.75; 54 → 1.7.
- Plain SVG: no editor metadata, embedded images or styles.

`tests/python/test_command_icons.py` checks the sizes, the folders and this
style for the newest drawings.
