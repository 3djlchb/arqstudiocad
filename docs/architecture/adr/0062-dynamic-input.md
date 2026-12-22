# 0062. Dynamic Input

Date: 2026-12-15 · Status: Proposed (the maintainer's choices, 2026-12-15) · Builds on [0016](0016-editing-workflow.md) D5 (snaps, Tab cycling them) and D6 (typing points, amended 2026-12-15 for `#` and `*`), [0053](0053-drawing-units.md) (values shown and typed in the drawing's units), [0010](0010-geometry-conventions.md) (degrees at the boundary)

## Context

The maintainer enters coordinates as in AutoCAD: type X, go on to Y, then
Z, beside the cursor, without looking at the command line (2026-12-15).
In AutoCAD this is **Dynamic Input**. Today the application has only the
command line:

- `x,y`, `@dx,dy`, `@distance<angle`, `distance<angle` and a lone
  distance are read there (ADR 0016 D6). Since 2026-12-15, `#` (absolute)
  and `*` (world) are also read there, and a Z typed at a point on the XY
  plane is dropped with a message.
- Nothing is shown or typed beside the cursor. There is no `DYNMODE` and
  no F12.
- Tab, in the viewport and in the command line, cycles the object snaps
  under the cursor (ADR 0016 D5).

What AutoCAD does ([DYNMODE](https://help.autodesk.com/cloudhelp/2022/ENU/AutoCAD-LT/files/GUID-1ED138FF-2679-45C4-9C2C-332A821C9D12.htm),
[DYNPICOORDS](https://help.autodesk.com/cloudhelp/2022/ENU/AutoCAD-LT/files/GUID-87D649DF-8474-4F55-806E-604906030B36.htm),
[DYNPIFORMAT](https://help.autodesk.com/cloudhelp/2022/ENU/AutoCAD-LT/files/GUID-03D36D36-D734-43C3-BA4D-EA68C573F73C.htm),
[Coordinate Entry with Dynamic Input](https://help.autodesk.com/cloudhelp/2024/ENU/AutoCAD-DidYouKnow/files/GUID-683349C0-E5C2-4E16-8846-5523E71172A9.htm),
[Dynamic Input tab](https://help.autodesk.com/cloudhelp/2021/ENU/AutoCAD-LT/files/GUID-38EC86CF-D96A-455F-A5DE-2CDA23C28FC4.htm)):

- **`DYNMODE`** turns the parts on, and F12 toggles it. Its values are
  0 (off, the prompts too), 1 (pointer input), 2 (dimensional input) and
  3 (both, the initial value). A negative value is off but remembers which
  parts were on.
- **Pointer input.** At a point prompt, tooltips beside the cursor show
  its coordinates:
  - the first point is X and Y;
  - the next points follow `DYNPIFORMAT`: polar (distance and angle, the
    initial 0) or Cartesian;
  - they follow `DYNPICOORDS`: relative (the initial 0) or absolute.
  - Typing goes into the first field. A comma moves to the next field
    (X to Y, and a third value is Z); `<` moves to the angle.
  - `#` makes the entry absolute and `@` makes it relative; `*` makes it
    world coordinates.
- **Dimensional input.** At the next point, and on a grip, the length and
  the angle are shown as fields on the rubber band. Tab moves between
  them. A value typed then Tab **locks** it (a lock icon), and the cursor
  is constrained to it. A comma or `<` switches to pointer input.
- **Dynamic prompts** (`DYNPROMPT`) show the command's prompt beside the
  cursor. The Down arrow opens its options as a menu.
- Enter accepts and Esc cancels, as at the command line. The settings are
  on the Drafting Settings dialog's Dynamic Input tab.

## Decision

### D1 — As AutoCAD's, on by default *(maintainer)*

Dynamic Input is built as AutoCAD's, with its system variables:

- `DYNMODE` is 3 by default, so pointer and dimensional input are on.
  F12 and a status bar button toggle it.
- `DYNPICOORDS` is 0 (relative), `DYNPIFORMAT` is 0 (polar) and
  `DYNPROMPT` is 1.
- They are user settings, kept as AutoCAD keeps them (the registry, here
  the application's settings), not in the drawing.
- `DYNMODE` and the others are also commands that ask for their value, as
  `DIMASSOC` does.

### D2 — Typing in the fields *(maintainer)*

- **Entry.** What is typed with Dynamic Input on goes into the field beside
  the cursor, not the command line. The command line shows the same answer
  when it is accepted, so its history stays complete.
- **Comma and `<`.** A comma moves to the next field: X, then Y, then Z.
  Z is a third value, as in AutoCAD; there is no Z tooltip. A Z on the XY
  plane is dropped and said, as on the command line (ADR 0016 D6). `<`
  moves to the angle.
- **Tab, as AutoCAD:**
  - with nothing typed, Tab still cycles the object snaps under the
    cursor (ADR 0016 D5);
  - once a value is typed, Tab moves to the next field and locks the value
    just typed;
  - Shift+Tab goes back.
- **The next points** are relative by default (`DYNPICOORDS` 0). `#` makes
  one absolute, `@` relative and `*` world, read by the same parser as the
  command line (`points.parse_point`).
- **Values.** They are shown and read in the drawing's units and precision
  (ADR 0053): feet and inches, degrees/minutes/seconds, and so on.
- **Options.** A typed option key, an object snap key, `FROM` or `M2P`
  works as on the command line.
- **Enter and Esc.** Enter accepts, and Esc cancels as at the command
  line.

### D3 — Three deliveries *(maintainer)*

1. **Pointer input.**
   - The X/Y tooltips at every point prompt, as typed (D2): the comma, Z
     as a third value, Tab as D2, `#`/`@`/`*`.
   - `DYNMODE` (its pointer bit), `DYNPICOORDS` and `DYNPIFORMAT`.
   - F12, the status bar button, and the Dynamic Input tab of Drafting
     Settings for these settings.
2. **Dimensional input.**
   - The length and angle fields on the rubber band, at a next point and
     at a grip.
   - Tab locks a field, and the cursor is constrained to it.
   - The comma or `<` switches to pointer input.
   - `DYNMODE`'s dimensional bit.
3. **Dynamic prompts.**
   - The prompt beside the cursor, the Down arrow's options menu, and
     `DYNPROMPT`.
   - The tooltips' appearance settings (`DYNTOOLTIPS` and its dialog).

Each delivery is one pull request. The first comes after the work in
progress, as the roadmap orders it.

### D4 — Where it lives

- **Python and Qt only.** Dynamic Input is drawing aid input; the core is
  unchanged.
- **The tooltips** are viewport overlays ([ADR 0050](0050-model-space-overlays.md)), drawn above the
  drawing like tracking's tooltip. The typing goes to the same runner
  entry point as the command line (`CommandRunner.execute`), so a
  command cannot tell where its answer came from.
- **Keys.** The viewport keeps the keyboard focus while a field is being
  typed into. Keys it does not use still go to the command line, as now.
- **Tab.** The snap cycling of ADR 0016 D5 checks first whether a field
  has text.

## Consequences

- **What the user sees.** Coordinates are typed beside the cursor as in
  AutoCAD, and the habit of typing `10,15` then Enter works unchanged with
  the fields. Someone who prefers the command line turns it off with F12.
- **The relative default.** With Dynamic Input on, a second point typed as
  `10,15` is now relative to the first, as in AutoCAD, where today it is
  absolute. This is the main behaviour change. It is said in the release
  notes, and `#` or F12 gives back absolute points.
- **Tab.** Tab keeps cycling snaps until something is typed, so ADR 0016
  D5's behaviour is unchanged for a user who does not type.
- **Tests.** Each delivery has tests that drive the fields with key
  events, as the command line's tests do, and the parser stays shared, so
  one set of syntax tests covers both.
- **Left out.** Dynamic Input in 3D views (pointer input there gives X, Y
  and Z with the view's plane in mind) is left until the 3D views take
  typed points beyond ID. AutoCAD's dynamic UCS has no UCS to work with
  here yet.

## Amendments from delivery 1 (2026-12-22)

What building pointer input settled, kept for deliveries 2 and 3:

- **Where the settings live.** `DYNMODE`, `DYNPICOORDS` and `DYNPIFORMAT`
  are a `DynamicInput` value in the session's `Drafting`, published with
  every `DraftingChanged`, beside the snaps and the tracking. The status
  bar, the viewport, the commands and Drafting Settings share it there,
  and the main window keeps it with the application's settings
  (`dynmode`, `dynpicoords`, `dynpiformat`). A kept value that is not one
  of its values is read as at first.
- **F12 and the status bar.** The switch is DYN (DIN in Spanish), between
  ISODRAFT and LWT, as AutoCAD's older status bar orders it. Its icon is
  the maintainer's choice C with the cursor's crosshair (2026-12-22), in
  the house's grey and orange. A right click opens its tab. Off keeps the
  parts as a negative `DYNMODE`; on from 0 turns every part on.
- **The fields.** They sit above and to the right of the cursor, so
  AutoSnap's tooltip keeps its place below it, and turn at the view's
  edges. The current field is in the theme's selection colors, the others
  in its tooltip colors, and a locked one shows a padlock. A field not
  typed shows the cursor's value in the drawing's units, an angle in
  decimal degrees marked °.
- **What starts them.** A digit, a sign, a decimal point, or `#`, `@` or
  `*`. Any other key, such as an option's or a snap's, goes to the command
  line as before. Once started, anything the drawing's units read (feet
  and inches, `d` for degrees) is typed in.
- **The answer.** Enter or Space gives the command line the text it would
  have been typed, prefixed `@` when relative, and the history shows it.
  One value alone is sent as typed, whatever the prompt, as AutoCAD
  ignores the second field then: a distance toward the cursor, a radius,
  an angle, or an option's key that starts with a number (CIRCLE's 3P).
  Once Tab, a comma or `<` locks it, a field left untyped takes the
  cursor's value, exact, not as its precision shows it. A wrong answer is said and the
  fields start again empty.
- **Tab.** Shift+Tab locks the value typed too, as Tab does. Backspace
  goes back a field once the current one is empty, then drops the prefix.
  Esc cancels the command, as on the command line.
- **Where the fields are not.** In a 3D view, and at a prompt that takes
  a 3D point (ID), the command line alone takes what is typed, until
  those views take typed points beyond ID (Consequences).
- **The tab.** Drafting Settings' Dynamic Input tab offers Enable Pointer
  Input and the next points' format. Dimensional input and the prompts
  beside the cursor are shown, disabled, as "Coming later".

## Amendments from delivery 2 (2026-12-22)

What building dimensional input settled, kept for delivery 3:

- **Where it shows.** Wherever a prompt draws the rubber band, in the
  plan: a next point and a grip. There it takes the place of pointer
  input's fields, whatever `DYNPIFORMAT` and `DYNPICOORDS` say, and is
  always from the last point. A prompt without a band (RECTANG's other
  corner) keeps pointer input's, or none with `DYNMODE` 2.
- **What it asks.** A point: the length and the angle. A distance (a
  radius, a scale factor): the length alone. An angle (a rotation): the
  angle alone, from the prompt's own zero, all the way round, as it is
  typed on the command line.
- **The angle between two points** *(maintainer, 2026-12-22)* is
  AutoCAD's: 0 to 180 from `ANGBASE`'s axis, without a sign, on the side
  the cursor is on. With the cursor below, 30 goes down, and the command
  line is given 330. An angle typed negative or over 180 is the full
  direction, as on the command line, which is unchanged.
- **Where they are drawn.** The length on a dotted dimension line beside
  the band, the angle outside a dotted arc from `ANGBASE`'s axis, on the
  band's other side. With a short band, or where they would cover each
  other or the cursor, they go beside the cursor as pointer input's.
- **Locks hold the cursor**, in pointer input's fields too: a length round
  the last point, an angle along its line (over ORTHO and tracking), an X
  or a Y. A click takes the point held. Held off a snap, the point is no
  longer the snap's.
- **Tab with nothing typed** cycles the snaps, as before; with no snap to
  cycle to, it goes to the next field, so an angle can be typed alone.
- **A comma, `<` or a prefix** turns them into pointer input's fields, even
  with `DYNMODE` 2, and the angle after `<` is the full direction. Erased
  back to nothing, dimensional input's return.
- **The tab** offers Enable Dimension Input where possible. AutoCAD's
  other fields on a grip (the change in length, the absolute angle) and
  their settings (`DYNDIVIS`, `DYNDIGRIP`) are not built.

## Amendments from delivery 3 (2026-12-22)

What building the dynamic prompts settled:

- **Where the prompt shows.** Beside the cursor at every prompt of a
  command, not only at points: selecting objects, a name, a number, an
  option. It is the command line's text with its default, without the
  options. With pointer input's fields it is the first box of their row;
  with dimensional input's on the rubber band it stands alone, at the
  corner of the cursor the fields leave free. One too long for the view is
  cut at its end. While a command works, and in the viewports that are not
  current, there is none.
- **The Down arrow.** A small arrow says the prompt has options. The key
  opens them as a menu under the prompt, the default one, or the first,
  current; the one chosen answers as if its key had been typed, so the
  history shows it. The menu never opens by itself, since it would take
  the keys typed. AutoCAD's Up arrow (recent input) is not built: the
  command line has it.
- **`DYNPROMPT`** is 1 at first and is a check box of the tab. As
  AutoCAD's, prompts need Dynamic Input on (`DYNMODE` above 0).
- **How the tooltips look.** Drafting Tooltip Appearance, from the tab,
  sets `TOOLTIPSIZE` (-3 to 6, points over the interface's text),
  `TOOLTIPTRANSPARENCY` (0 opaque to 100) and `DYNTOOLTIPS` (1, the snaps'
  and the tracking's tooltips too; 0, Dynamic Input's alone). Only the
  background is seen through; the text stays opaque. The colors stay the
  theme's, where AutoCAD's dialog also opens its window colors. All are
  kept with the application's settings.
- **Over the corner's controls.** The tooltips are drawn over the view
  cube and the navigation bar.
- **Left out.** An error is said on the command line, not beside the
  cursor.
