# 0073. Annotation scales

Date: 2026-12-27 · Status: Accepted (maintainer, 2026-12-27, after trying them on an interactive mockup: points E1 to E9) · Milestones 04.12 and 04.2 · Builds on [0002](0002-dwg-native-format.md), [0053](0053-drawing-units.md) (the drawing's units), [0055](0055-text-command.md) (texts), [0059](0059-dimensions.md) (dimensions), [0070](0070-hatches.md) (hatches), [0072](0072-layouts.md) (layouts, whose viewports have the scales)

## Context

A text has to be 2.5 mm high on the paper, whatever the scale. In a drawing
in metres that is 0.25 at 1:100 and 0.125 at 1:50. Without annotation scales
the same note is written twice, on two layers, and each viewport freezes one.

An annotative object keeps its size on paper, and the scales it is meant for.
Each viewport shows it at its own scale, and only if it has that scale.

This milestone is the base: the scales, and what every kind of object shares.
Making each kind annotative comes after: texts (04.13), dimensions (04.14),
leaders (04.15), and hatches, blocks and the rest (04.16).

### What ours has today

- **The codec reads and writes all of it:** the list of scales, the current
  one, and what each object looks like at each of its scales.
- **The application uses none.** An annotative object is drawn once, as the
  file has it, in every viewport. A text style can be made annotative, but its
  texts are not. Our dimension generator leaves annotative dimensions alone.

### The units and the scales

The drawing's units (milestone 04.2, ADR 0053) and the scales ask the same
question, how long a unit is, and today the answer is in two places:

- **For the scales of the layouts:** what the user said when asked, or else
  INSUNITS; and nothing when neither says it.
- **For hatches and the drawing of patterns:** INSUNITS alone, or a guess.

So a drawing in metres which declares millimetres, once corrected for its
scales, still gets its hatches a thousand times too large. The Units dialog
does not show what was said for the scales, nor warn that the two differ.

### What the drawings hold

A read-only probe of 24 drawings: 17 of Autodesk's samples, and 7 made with
AutoCAD or ProgeCAD in practice (never copied; only counts are given here).

- **None of Autodesk's samples has an annotative object.** Six of the seven
  others do: 1,787 looks at one scale or another, for 533 objects.
- **Most are multiline texts.** There are also single-line texts, dimensions,
  hatches, blocks and attributes with several lines.
- **Up to four scales each.** Of the 440 objects with more than one, at least 78 are in
  another place at some scale: moved so as not to cover something.
- **The scales are home-made.** Five of the six are drawn in metres, or in
  metres while declaring millimetres. The list a new drawing brings has 1:100
  as one paper unit to a hundred of the drawing's, a hundredth of what is
  needed there. So their authors added "1-100", 1000 to 100, and a name each.
- **Each viewport names its annotation scale,** in its extension dictionary:
  59 viewports have it. Some do not match the viewport's own scale.

### How AutoCAD and ProgeCAD do it

The maintainer asked for both to be studied, and for the scales to work inside
the layouts (2026-12-27). AutoCAD was studied in Autodesk's published help,
ProgeCAD 2026 in the help and the ribbon it installs, and by running it to see
its list of scales. AutoCAD was not run.

**Neither configures its scales by the units.** A scale is a number of paper
units to a number of drawing units. In copies of ProgeCAD's own templates the
33 scales stayed the same with INSUNITS in millimetres, centimetres, metres
and inches: 1:100 is always 1 to 100. Autodesk's help speaks of the units
nowhere in its pages on scales. Whoever draws in metres has to add 1000 to 100
by hand, which is what the authors of the drawings above did.

**Open CAD Studio does**, and the maintainer asked to decide from it. Its code
was read on 2026-12-27 (commit `66cfc6e`):

- **A drawing with no scales** gets the usual ones converted by INSUNITS. It
  keeps the paper at 1 and divides the drawing: 1:100 is 1 = 100 in
  millimetres, 1 = 10 in centimetres and 1 = 0.1 in metres. They are the same
  proportions as 10 = 100 and 1000 = 100.
- **When the units change**, the usual scales nobody edited are converted.
- **A drawing that has its own scales** keeps them. If its 1:100 is 1 = 100 and
  it is in metres, a viewport at 1:100 is still a true 1:100, while its
  annotations are sized by the two numbers as they are. It came to this after
  users' drawings in centimetres, with texts 0.2 high at 1 = 30, came out ten
  times too small.
- **One table of units.** It had two, and drawings in the less usual units got
  wrong scales until one was left.

| Step | AutoCAD | ProgeCAD | Ours, proposed |
|---|---|---|---|
| Scales offered | A list to edit by hand, the same whatever the units | The same; it can be exported and imported | The same list, configured by the drawing's units; the drawing's own scales beside them |
| Current scale in the model | A button in the status bar | The same | The same |
| Scale of a viewport | Two buttons, one for the view and one for the annotations, and a third to match them | The list, and Properties | One scale for both |
| Zooming inside a viewport | The view's scale changes, the annotations' does not | Not said | The same, and the scale says that it is not exact |
| Annotations without the scale chosen | Not seen; or all get it, if AutoScale is on (off at first) | The same two ways | Says how many there are, and offers to give it to them |
| All seen, or only those of the scale | A button | A button | A button; those without the scale are dimmed in the model |
| An object's scales | A dialog; also add or remove the current one | The same, in the ribbon, the menu and Properties | The same dialog, ribbon and Properties |
| Another place at one scale | Its grips move it at that scale only | The same | The same |
| All back in one place | ANNORESET | The same | The same |

What Autodesk's help itself warns of: annotations that do not appear in a
layout, and AutoScale filling every object with scales nobody asked for.

## Proposal

### D1 — In the file, as AutoCAD keeps it

- The scales are the drawing's scale list; an object's looks are its context
  data, one for each scale; a viewport's annotation scale goes in its extension
  dictionary, and the model's in CANNOSCALE. Nothing of ours beside them, so
  AutoCAD and ProgeCAD read the same.
- **What is not understood is kept as read**, and never lost by saving.
- **Undo.** Giving, removing or moving an object's scales, editing the list
  and choosing a viewport's scale are edits. The model's current scale is not
  an undo step; it is saved with the drawing.

### D2 — The scales are configured by the units (E1)

The maintainer asked for this on 2026-12-27, and left the way to be decided
after seeing Open CAD Studio's. **Decided:** its proportions, written with the
scale's own number on the drawing's side.

- **A scale's paper part is how many millimetres a unit is.** Millimetres
  leave the scales as they are:

  | Drawing in | 1:100 is | 1:50 is |
  |---|---|---|
  | Millimetres | 1 = 100 | 1 = 50 |
  | Centimetres | 10 = 100 | 10 = 50 |
  | Metres | 1000 = 100 | 1000 = 50 |

  In inches and feet the paper is measured in inches: 1 for a drawing in
  inches, 12 for one in feet, so that 1/4" = 1'-0" is 0.25 to 12 and 0.25 to 1.

  Measured on a sheet in ProgeCAD 2026, ten units long in the drawing:

  | Paper = drawing | Drawing in | On the sheet | The scale is |
  |---|---|---|---|
  | 10 = 10 | Centimetres | 10 mm | 1:10 |
  | 100 = 10 | Centimetres | 100 mm | 1:1 |
  | 100 = 10 | Metres | 100 mm | 1:100 |
  | 1000 = 10 | Metres | 1000 mm | 1:10 |

- **Why 10 = 100 and not 1 = 10,** which is the same scale: the number of the
  drawing is then always that of the name, in whole numbers, and it is how it
  is taught and typed by hand in AutoCAD. A program that reads only the
  proportion, as they do, sees no difference.
- **All the usual scales are converted**, 2:1 as well: in metres, 2000 = 1.
  A scale typed for a viewport that is not in the list, 1:40, is too.
- **The usual scales** are the 17 metric ones ProgeCAD brings (100:1 to 1:100)
  and those of a plan it lacks: 1:25, 1:75, 1:125, 1:200, 1:250, 1:500 and
  1:1000. A drawing in inches or feet gets the architectural ones instead.
- **The fields are those of AutoCAD and ProgeCAD:** name, paper units and
  drawing units.
- **The list shows it:** each scale says its name and its two numbers, so
  that nobody has to guess what 1:100 means in this drawing.
- **How long a unit is** comes from the drawing's units (D10). When they do
  not say it, it is asked once, as layouts do already (ADR 0072, P3).
- **A scale is known by its value**, not by its name. A drawing that has
  "1-100" as 1000 to 100 shows 1:100, its own name beside it, and that one is
  used: no second one is added.
- **One the drawing lacks** is added to it when it is first used.
- **A drawing that brings the usual scales without its units**, 1:100 as
  1 = 100 in a drawing in metres:
  - **Nothing uses them:** they are configured by the units.
  - **Something does:** they are left alone, because its annotations were
    sized with them. That drawing gives the paper heights in its own units,
    0.2 for 2 mm in centimetres. The scale keeps its name, 1:100; a viewport
    at 1:100 is a true 1:100; its annotations keep the size they have; and it
    is not said to have two different scales. The list says how that drawing
    measures the paper.
- **Edit Scales** (SCALELISTEDIT): add, change, remove those not in use, or
  go back to the usual ones. Typing 1:30 fills in the paper and the drawing
  numbers, which can still be changed. While they are typed it says what they
  really make, how long a metre comes out on the paper, and warns when that is
  not what the name says. It says how many use each scale. There is no order
  to keep: they go from the largest to the smallest.
- **Help in the same dialog** (maintainer, 2026-12-27): a Help button at the
  end of the line that says the drawing's unit opens a dialog beside it, with
  the steps to set a scale up and the usual scales in each unit, the drawing's
  own marked. Both can be used at once; Escape closes the help first.
  It is a table that cannot be edited, its headings fixed while the rows
  scroll, up and down only. A list chooses the family of units, metric or
  imperial, each with its own headings, so that others can be added later
  without widening it: the multiples of the metre (decametre, hectometre,
  kilometre) and its submultiples (micron, nanometre).
- **AutoCAD and ProgeCAD read these scales as their own,** since they are
  saved as they save theirs: two numbers and a name.

### D3 — One scale in each viewport (E2)

- Choosing a viewport's scale chooses that of its annotations. There is one
  control, the one layouts have: ribbon, status bar, Properties, grip.
- **A zoom inside an unlocked viewport** leaves the annotations at the last
  scale chosen. The status bar says `≈1:98`, and a click takes the nearest.
- **A drawing that comes with two different scales** in a viewport is shown as
  it is, and says so in the same place. Nothing is corrected by itself.

### D4 — Annotations that lack the scale (E3)

- **When a viewport takes a scale,** the annotations seen through it that lack
  it are counted, and a notice, which stops nothing, offers to add it to them.
  Accepting is one undo step. It can point at them first, and any of them can
  be left out: a note meant for a detail at 1:20 is not wanted at 1:100.
- **Only those seen through that viewport**, on layers that are on. AutoCAD's
  AutoScale gives it to all the drawing's; it is kept as a button, off at first.
- A new annotation takes the current scale: the model's, or that of the
  viewport it is made through.

### D5 — What is seen (E4)

- **In a viewport, only the annotations with its scale**, as it will plot.
- **In the model, all of them:** those with the current scale at their size;
  the others dimmed, at the scale of theirs nearest to it.
- The button of both programs (ANNOALLVISIBLE) changes it.

### D6 — An object's scales (E5)

- **Properties** has a group, Annotative: yes or no, the height on paper, the
  height in the model at the current scale, and the scales. The first is in the
  paper's unit; the second is written as the drawing writes lengths (ADR 0053).
- **OBJECTSCALE** opens the list of what is selected: those all share, and
  those only some have. The last scale of an object cannot be removed.
- **AIOBJECTSCALEADD** and **AIOBJECTSCALEREMOVE** add and remove the current
  one, as in both programs.
- **Selecting an annotative object** shows it at its other scales, dashed. Its
  grips move only the current scale's; MOVE moves them all. **ANNORESET** puts
  them all where the current one is.

### D7 — Where it is (E6)

- **A group, Annotation Scaling, at the end of the Annotate tab**, as in both
  programs: add the current scale, remove it, Scales of the Object, Edit
  Scales, and Synchronize Positions.
- **In the status bar**, in the model: the current scale, all or only those of
  the scale, and automatic. On the paper of a sheet they are not there.

### D8 — Linetypes

- **MSLTSCALE**, as both: with 1, the dashes of the model are drawn for the
  current annotation scale, and look the same on paper at every one.

### D9 — Drawn in Rust

- The core says how each object looks at a scale; the scene of a viewport is
  made for its scale. Viewports share the model's scene (ADR 0072, D10) when
  they also have the same annotation scale. What is not annotative does not
  depend on the scale, and has to stay shared.
- **The CPU and the GPU draw the same**, and 04.6 plots the same scene.
- No new library.

### D10 — The units and the scales, one answer (E7, E8)

- **In the core, one function**, with every unit INSUNITS has, says how long a
  unit is, and all that measures paper asks it: the scales, the heights of
  annotations, the new sheets, hatches and patterns. When the drawing does not
  say it, each keeps its way: the scales ask, a pattern takes the usual unit of
  the drawing's system.
- **What was said when asked** for a drawing whose INSUNITS is wrong is used
  for the scales and does not change INSUNITS (ADR 0072, P3), which is still
  what an inserted block is scaled by. Choosing the units in the dialog or in
  the status bar replaces it.
- **The Drawing Units dialog stays as it is** (ADR 0053). Its insertion units
  configure the scales; there is no second field to fill in.
- **When the units change** and some scale changes with them, a dialog shows
  which, before and after, and how high a text of 2.5 mm comes out. It warns
  when the drawing's size cannot be right in the new unit. All of it, units,
  scales and annotations, is one undo step.
- **The annotations already made**: it asks whether to adjust them, so that
  they keep their height on paper, or to leave their size as it is, and then
  their scales say what they really are. The rest of the drawing never
  changes size: changing the units does not scale it.
- **The question asked once** (ADR 0072, P3) comes also from the model, when a
  scale is chosen there, and no longer says that it is for the layouts only.
- **The status bar has a Units button**, left for later by ADR 0053, beside
  the scale's. It shows the unit, changes it, and opens Drawing Units.

What is left of 04.2 is this, the check in ProgeCAD of a drawing whose units
were changed here, and `<<` and `<<<`, which wait to be tried in both programs.

### D11 — One place that sets a viewport's scale

Four places write it today: the command, the ribbon and Properties; a zoom
inside; SCALE; and a new viewport. They will go through one, which says whether
the scale was chosen, and then the annotations take it, or only came of a zoom
or of SCALE, and they do not. Copying a sheet, or bringing one from another
drawing, has to keep its viewports' annotation scales: a test of its own.

## Deliveries

One pull request each, in this order, none before the layouts' (ADR 0072)
are in `main`, since they build on their viewports and scales. Each brings
its tests, its English and Spanish texts, and what it measured.

| | Milestone | What it delivers | It is done when |
|---|---|---|---|
| 1 | 04.2 | **One answer to how long a unit is** (D10), in the core and the Python API, with every unit of INSUNITS; hatches, patterns, new sheets and scales ask it | A drawing in metres that declares millimetres, once corrected, gets its hatches and its scales right |
| 2 | 04.2 | **The Units button** of the status bar; the question about the unit, also from the model | The unit is seen and changed without opening the dialog, which stays as it is; a drawing whose units were changed here opens right in ProgeCAD |
| 3 | 04.12 | **The list of scales** (D2): configured by the units, read and written; Edit Scales with its check and its Help; SCALELISTEDIT and -SCALELISTEDIT; viewports use this list | 1:10 in centimetres is 10 = 10 and measures so on a sheet; a list in use is kept as it came |
| 4 | 04.12 | **Seeing the scales** (D1, D5, D8, D9): each viewport with its annotations at its scale; the model with the others dimmed; the current scale (CANNOSCALE), all or only its own (ANNOALLVISIBLE), and MSLTSCALE; one place that sets a viewport's scale (D11) | The drawings that bring annotations at several scales are seen as their authors left them, the same on the CPU and the GPU, and the time is measured |
| 5 | 04.12 | **An object's scales** (D6, D7): add, remove, OBJECTSCALE, the Annotative group of Properties, the Annotation Scaling group of the ribbon | Scales are given and removed, one object or many, in one undo step, and ProgeCAD reads them |
| 6 | 04.12 | **A place at each scale** (D6): grips that move the current scale's, the others dashed, MOVE for all, ANNORESET | Moving a text at 1:50 leaves it where it was at 1:100 |
| 7 | 04.12 | **One scale in each viewport, and the notice** (D3, D4): the annotations that lack the scale are counted, pointed at and given it; automatic, off at first; `≈1:98` after a zoom | Putting a viewport at 1:25 never leaves annotations out without saying so |
| 8 | 04.12 and 04.2 | **Changing the units with annotations made** (D10): which scales change, before and after; adjust the annotations or leave them; the warning when the size cannot be right | From metres to centimetres and back, in one undo step, nothing else changes size |
| 9 | 04.12 and 04.2 | **The check in ProgeCAD** both ways, DWG and DXF, with its report, and the measurement on the reference machine | Both milestones are closed in the roadmap |

After them, each kind of object is made annotative in its own milestone:
texts first (04.13), then dimensions (04.14), leaders (04.15), and hatches,
blocks and the rest (04.16).

**Left out of these nine:** `<<` and `<<<` (04.2), until they can be tried in
AutoCAD; and the multiples and submultiples of the metre in the help, which has
room for them.

## What was decided

| | Question | Decided | The other ways |
|---|---|---|---|
| E1 | How are the scales configured? | By the drawing's units: 1 = 100 in millimetres, 10 = 100 in centimetres, 1000 = 100 in metres | The same whatever the units, to edit by hand, as both programs |
| E2 | In a viewport, one scale or two? | One, for the view and the annotations | Two, and a button to match them, as AutoCAD |
| E3 | Annotations that lack the scale chosen? | A notice offers to add it to those seen there | Added always; never, without a word |
| E4 | Those without the scale, in the model? | Seen, dimmed | Hidden; seen like the others |
| E5 | Moving an annotation with several scales? | Grips move the current scale's, MOVE all, as both | Always all; ask |
| E6 | Where are its tools? | A group in Annotate, and the status bar | A palette of its own |
| E7 | Where is it said how long a unit is? | Where it is now, in Drawing Units, unchanged; and a button in the status bar | Without the button |
| E8 | And when the units change with annotations made? | Show which scales change, and ask whether to adjust the annotations or leave their size | Adjust them always, without asking |
| E9 | What comes first? | Finishing the units, then seeing the drawings that have scales as they are, then making and editing | Making new ones first |

## How it works

What each delivery settled as it was made.

**Delivery 1, one answer to how long a unit is.**

- `unit_length` in the document crate is the one place. `model_unit` says it
  when it is known: what the user said when asked, or else INSUNITS.
  `millimetres_per_unit` is the same for what cannot wait to be told: when
  nobody says it, 1 in a metric drawing and 25.4 in another. Scales and
  viewports ask the first; hatches, patterns and the glyphs of lights, the
  second. It took the place of three, of which two did not know what the user
  had said.
- **Every unit of INSUNITS**, 1 to 24: the US survey inch, yard and mile were
  missing, and a drawing in them had no scales.
- **Choosing other insertion units** drops what was said, in the same undo
  step. Changing only a precision, or the angles, does not.
- **Linetypes and pattern files** still go by MEASUREMENT, as in AutoCAD: it
  says which file they come from, not how long a unit is.
- The question, and what may be answered, are the ones of ADR 0072; its note
  now says that hatches go by the answer too.

**Delivery 2, the Units button.**

- **It is always in the status bar**, in the Model tab and on a sheet, between
  PAPER / MODEL and the viewport's lock and scale. It shows the unit all goes
  by: what was said, or else the drawing's.
- **Its list** has millimetres, centimetres, metres, feet and inches, and the
  drawing's own when it is another; each with a usual scale as it is written
  in it, 1:100 or 1/4" = 1'-0". Choosing one sets INSUNITS and drops what had
  been said, in one undo step named UNITS. Nothing drawn changes size.
- **When what was said is not what the drawing declares**, the list says in
  which unit blocks are inserted.
- **Choose by the Size of the Model** opens the question of ADR 0072 (P3) from
  the model too. Its answer leaves INSUNITS as it is. An answer that is what
  the drawing declares is kept as well, and a sheet asks no more.
- It is no part of the block editor, whose units are the block's, and waits
  while a command runs.
- What changes with the unit when there are annotations made is delivery 8.
  Until then a viewport keeps what it shows, and says its scale in the new
  unit.
- **Checked in ProgeCAD 2026** (26.0.12.5, 2026-12-27): drawings changed here to
  centimetres, metres, inches, feet and yards, in DWG and one in DXF, and one of
  Autodesk's samples changed to centimetres. Each opens with its new INSUNITS,
  no error in AUDIT and its extents as they were; a piece of 1,000 mm inserted
  there comes in at its size (0.1, 0.001, 0.0394, 0.00328 and 0.00109). Saved
  by ProgeCAD and read again here, each keeps its unit, and so does the one
  whose unit was only said.
- **Start-up** takes what it took on the development machine: 1.00 times, by the
  best of twelve starts each. On the
  [reference machine](../../testing/reference-machine/2026-12-28/annotation-scales.txt)
  the two deliveries, with the dialogs read later, start in 0.97 times.

**Delivery 3, the list of scales.**

- `scale_list` in the document crate reads and writes `ACAD_SCALELIST`. The
  drawing's unit configures it: `ScaleList` says how much paper a unit is
  (`measure`) and, for each scale, its name, its two numbers, what it really
  is and who uses it. Every menu of scales takes them from there.
- **The metric list has 28:** the 17 of ProgeCAD, the seven of D2, and 1:750,
  1:2000, 1:2500 and 1:5000, which layouts had since ADR 0072 for site plans.
  The imperial one has 22. A viewport that takes a scale by itself still
  chooses among those of a plan, never 1:16.
- **Reading changes nothing.** A drawing gets its list written when a viewport
  is given a scale or placed at one, when the list is edited, or when its unit
  changes after that; always in the undo step of what caused it. A zoom inside
  a viewport adds none; a scale typed does, as D2 says.
- **A list configured for another unit** is known by its names: "1:50" kept as
  1 = 50 in a drawing in metres is 1:50. So is "1-50", as many write it. Unused,
  it is shown, and next written, for the drawing's own unit.
- **A list in use is kept as it came.** When annotations were sized with
  another measure, all the list goes on with theirs, the scales added later
  too, and the dialog says so. What is counted are the looks of objects that
  are still there: an erased one may leave its own behind.
- **Ours to remember,** in the record of ADR 0072: with what measure the list
  was written, and whether the user took a usual scale away, for then it does
  not come back by itself.
- **SCALELISTEDIT** opens the dialog, from the Format menu, the Manage tab,
  and the end of a viewport's menu of scales, beside Drawing Units. The name
  fills in both numbers, and a line says what they make, in orange with the
  right ones when it is not what the name says. A scale in use is neither
  changed nor removed. Its **Help** is a table that is only read, with the
  drawing's unit standing out; a family of units more is one entry more.
  **-SCALELISTEDIT** asks the same at the command line, in one undo step.
- **Saving checks it:** a scale lost or changed on the way to the file refuses
  the save, as anything else the drawing keeps.
- **Checked in ProgeCAD 2026** (26.0.12.5, 2026-12-28): plans made here in
  centimetres, metres (DWG and DXF) and inches, and a real drawing whose list is
  used with another measure. In centimetres 1:10 is 10 = 10 there, 100 units
  measure 100 mm on the sheet through a viewport at 1:10, and an annotative text
  of 2.5 mm is 2.5 cm tall in the model; in metres 1:10 is 1000 = 10 and 100
  units measure 10,000 mm. In inches 100 units measure 2.083 inches at 1/4" =
  1'-0". AUDIT finds nothing in the plans, and in the real drawing only what it
  finds in the original. Saved by ProgeCAD and read again here, every scale has
  its name and both numbers, and every viewport its scale.
- **Reading a list** takes at most 0.33 ms in the 24 real drawings tried.
  Start-up takes what it took on the development machine: 1.00 times, by the
  best of twelve starts each. On the
  [reference machine](../../testing/reference-machine/2026-12-28/annotation-scales.txt)
  the two deliveries, with the dialogs read later, start in 0.97 times.

### Seeing the scales (delivery 4)

- **Each in a file of its own** (maintainer, 2026-12-28): `annotation.rs` in the
  document, the core and the bindings, `annotation_scales.py` in the
  application and in its commands, `annotation_scale_button.py` in the
  interface. The rest only calls them.
- **What is seen is asked once, by where one looks from.** The Model tab and
  each viewport have a sight: the layers, the annotation scale and the
  linetypes'. Drawing, picking and snapping go by it, so what is hidden is
  neither picked nor snapped to.
- **An object at another scale** is the object with the place, the size and the
  rotation its look says: texts, paragraphs, attributes, blocks, dimensions (by
  the block each scale has drawn for it), hatches, leaders, multileaders and
  tolerances. Its own data are those of the look marked as its own. A look the
  engine does not read leaves the object as it is.
- **In the model,** those without the current scale are at the nearest of
  theirs, at 35% of their opacity, also with transparency not shown.
  `ANNOALLVISIBLE` at 0 hides them.
- **CANNOSCALE** takes a name of the list or `1:35`, and is written where both
  programs read it: the header and the drawing's variables. What rules is its
  value, not its name: when the unit changes, the name follows and nothing
  changes size. A scale the list lacks is added to it in the file saved, for
  another program would not find it. None of the three variables is an undo
  step, and undoing an edit does not take them back; changing one does make the
  drawing one to be saved.
- **MSLTSCALE**, 1 unless the drawing says otherwise, as in AutoCAD.
- **One place sets a viewport's scale** (D11): VPSCALE, the ribbon, Properties
  and a new viewport pass by it, and its annotations take the scale. A zoom and
  SCALE do not. A sheet copied, or brought from another drawing, keeps those of
  its viewports. One that no program gave a scale takes the one it shows.
- **When the two differ,** the status bar says both, `1:75 · Annotations at
  1:50`, and so does its list; choosing any scale makes them one. They are
  compared by their numbers too, as a drawing in metres that declares
  millimetres has both right.
- **Moving and copying** already carry every scale of an object with it (D6);
  otherwise it would come apart at the others. Mirroring, turning and scaling
  too: they are the same operation.
- **The status bar** has the scale, whose list has those of the drawing, those
  its annotations have in bold, and the switch for all or only its own. They are
  there in the Model tab only.
- **Saving checks it:** the three variables are compared with what was written.
- **Checked** with four real drawings that bring annotative objects, up to 153
  in one: the model and each of their 12 sheets, on the CPU and the GPU. They
  draw the same, but for single pale pixels at the edge of the cells of a table,
  which were there before and are no annotation's.
- **Measured** on the development machine against the version before it, by the
  best of twelve, in two of them: opening takes 1.01 to 1.04 times as long, the model's scene
  1.00 to 1.05, a sheet's 1.00 to 1.06 and picking 0.99. What the status bar
  asks takes 0.1 ms. On the
  [reference machine](../../testing/reference-machine/2026-12-28/annotation-scales.txt):
  opening 18 real drawings 0.99, their models' scene 1.04, their sheets' 1.03,
  picking 0.99 to 1.00 and start-up 1.01. 5,000 texts with three scales each
  open in 1.23 times (50 ms more), and the same picture is drawn in 1.05.
- **Not checked yet:** these drawings beside ProgeCAD's own picture of them, and
  one saved here opened there. It is done with delivery 9 at the latest.

### An object's scales (delivery 5)

- **Each in a file of its own,** as the scales seen: `object_scales.rs` in the
  document, the core and the bindings; `object_scales.py` in the application
  and in its commands; `object_scales_dialog.py` and
  `annotative_properties.py` in the interface.
- **A scale given** starts as the nearest one the object has: in its place, and
  as high on the paper. The widths of a paragraph, the pattern of a hatch and
  the size of a block go with the scale. So do the attributes of a block, about
  its insertion point. A dimension is drawn again at its new size, with a block
  of its own for that scale.
- **What is not given one yet** is said, with how many they are: leaders,
  multileaders, tolerances, constraints and the dimensions the program does not
  draw yet (ADR 0059): ordinate and oblique ones among them. Taking one away
  works in all.
- **A scale taken away** may be the one the object's own data are at. Then it
  takes those of the nearest one left, as AutoCAD's files have it. The last
  scale stays, and so does the only one that can be read.
- **A scale is known by how large it really is,** not by its name. A real
  drawing in metres has a `1:1` saved as 1 = 1 among others saved as 1000 = n:
  an object that has it is as large as at 1:1000.
- **OBJECTSCALE** opens the dialog. The scales all have are checked and those
  only some have carry a dash, which stay so while they are not touched. OK is
  off while an object would be left without any. **-OBJECTSCALE** asks the same
  at the command line, for scripts too. **AIOBJECTSCALEADD** and
  **AIOBJECTSCALEREMOVE** give and take the current one: the model's, or that
  of the viewport entered. On the paper of a sheet there is none, and it says
  so. All of them act on what is selected, or ask for it, and are one undo step
  under the name OBJECTSCALE.
- **Properties** has the group Annotative for texts, and for anything that is
  annotative. Texts, one line or several, can be made annotative and no longer
  so. Made so, a text looks as it did, and its height on the paper is the one
  that gives at the current scale. No longer so, it stays as it was seen. When
  the unit of the model is not known it is asked, in the same undo step.
  Dimensions, hatches and blocks are made annotative in their own milestones.
- **The two heights,** on the paper and in the model, are the same thing said
  twice: changing one changes the other, and the size at every scale. When the
  object lacks the current scale, the second is that of the nearest one, and
  the group says so.
- **Where it is:** the group Annotation Scaling at the end of the Annotate tab,
  and Modify › Annotative Object Scale.
- **Checked** with local copies of four real drawings, up to 88 annotative
  objects in one. Each scale was taken from each object and given back, and
  what it draws was compared with what AutoCAD had made for that scale: blocks
  and paragraphs are the same. Of the dimensions, 28 of 36 at 1:50 and 27 of 36
  at 1:100 take the same room; the rest are short ones, whose text does not fit
  between the extension lines. AutoCAD lifts it with a leader (DIMTMOVE 1) and
  the program's own generator puts it beside the arrow (ADR 0059). That
  generator does not draw extension lines of a fixed length (DIMFXLON) either.
  Saved as DWG and opened again, every object has the scales and the heights it
  had.
- **Measured** on the development machine with 5000 texts: making them annotative
  takes 60 ms, giving them a scale or taking one away 130 ms, and what
  Properties asks 10 ms, or 1 ms when none is annotative. Moving them takes
  160 ms.
- **Checked in ProgeCAD 2026** with files saved here: a drawing made here, as DWG
  and as DXF, and the real one with 88 annotative objects, as DWG. Its audit
  finds nothing new in them. Every object has the scales given here, at the
  sizes the program draws. ProgeCAD's own command gave one more scale to a text
  made annotative here. The DWG files saved again by ProgeCAD and opened here
  had lost no scale. The width ProgeCAD tells for a paragraph is its frame's,
  not its text's, at any scale but the object's own; it does the same with those
  saved by AutoCAD.
- **Measured on the
  [reference machine](../../testing/reference-machine/2026-12-28/annotation-scales.txt)**
  with the same 5,000 texts: 90 ms to make them annotative, 131 to give a scale,
  96 to take one away, 18 for what Properties asks, or 0.5 with none annotative,
  and 114 to move them.

### A place at each scale (delivery 6)

- **Each in a file of its own:** `scale_places.rs` in the document, the core and
  the bindings; `scale_places.py` in the application and in its commands;
  `other_places.py` in the interface.
- **A grip belongs to the scale the annotation is seen at,** in the model or
  through the viewport entered. Stretching it, or its Move, moves the annotation
  there and nowhere else. When it lacks the current scale it is seen, dimmed, at
  the nearest one, and that one moves. Hidden, it has no grips. On the paper of a
  sheet there is no scale, and it moves whole.
- **All of its scales at once** go with MOVE, and with the grips' Rotate, Scale
  and Mirror. A copy, which is a new object, goes whole too.
- **What has a place at each scale:** texts, paragraphs, and blocks with their
  attributes. A linear or aligned dimension has its line and its text at each,
  and measures the same points at all: one of those moved, it is drawn again at
  every scale. Until now annotative dimensions had no grips.
- **What does not yet:** the other dimensions, leaders, multileaders,
  tolerances and hatches. Their grips move them whole, as before, or they have
  none; ANNORESET leaves them and says how many. They come with their own
  milestones (04.14 to 04.16). STRETCH still refuses the points of an annotative
  dimension, as before.
- **The other places** are drawn dashed while the annotation is selected, a text
  as its box, for up to 100 objects, as grips are. They go away while another
  command works, and stay while a grip is dragged.
- **ANNORESET** puts each object, at every scale it has, where it is at the one
  it is seen at. Its size and its rotation at each stay. It works on what is
  selected or asks for it, is one undo step, and none when nothing moved. It is
  Synchronize Positions in the ribbon and in Modify › Annotative Object Scale.
  On the paper it says there is no current scale.
- **Checked** with local copies of two real drawings, one with 16 annotative
  objects at three scales and one with 88 at four. At each scale every object
  was moved by its grip: it moved there, and stayed where it was at the others.
  ANNORESET put all of them together, and undo gave back every place.
- **Checked in ProgeCAD 2026,** with a drawing made here, as DWG and as DXF, and
  the real one with 88 annotative objects, as DWG, moved here at one scale.
  Texts, paragraphs and dimensions are moved at that scale and stay at the
  others; its audit finds nothing new. Put together here, they are together
  there. One thing differs: ProgeCAD moves the block at that scale, and leaves
  its attributes where they were. The file does say where they are at each
  scale, and ProgeCAD keeps that when it saves; it does not go by it. How
  AutoCAD shows them could not be tried.
- **Measured** on the development machine with 5000 texts of three scales: moving
  them at one takes 134 ms, against 129 to move them whole; putting them
  together takes 237 ms, or 76 when they are already. With 100 texts selected,
  their other places take 2 ms, and nothing is asked again while the view moves.
  The reference machine is still to measure it.

### One scale in each viewport, and the notice (delivery 7)

- **Each in a file of its own:** `missing_scales.rs` in the document and the
  bindings; `missing_scales.py` and `annotation_autoscale.py` in the
  application; `missing_scales_notice.py` in the interface.
- **What is counted:** the model's annotations that would come within the
  viewport, or the object it is clipped to, if they had its scale: as large as
  they would be, where they are at the scale of theirs nearest to it, and on
  layers that show there. A viewport that is off shows none and leaves none out.
- **It is said by everything that gives a viewport a scale:** the ribbon, the
  status bar, Properties, the grip, VPSCALE, every way of MVIEW, and a new
  layout. The command line says how many. The notice, at the foot of the
  drawing, stops nothing: it adds the scale to all, points at them, or is told
  Not Now. It comes again when the viewport takes a scale, and when one is
  entered that leaves some out and was not told Not Now.
- **Pointing at them** enters the viewport and draws each as it would be; a click
  leaves one out or puts it back; over 200, as boxes without letters. Esc, a
  command or leaving the viewport ends it. Adding is one undo step.
- **Also** in the viewport's menu and in Properties, which says the scale, how
  many have it, and how many do not and are not seen; a double click adds it.
- **After a zoom,** the status bar says `≈1:98.4 · Annotations at 1:50`, and a
  button beside it takes the nearest scale in use that shows as much. A zoom
  does not count again: the scale is the same.
- **ANNOAUTOSCALE** gives the scale chosen, for a viewport or in the model, to
  all the drawing's annotations, in the undo step that chooses it. It is a
  switch in the status bar too, off at first, and kept for the user, not in the
  drawing. It takes AutoCAD's numbers, −4 to 4: above zero it is on. There the
  number says which layers are left out; here those off, frozen or locked always
  are, and those left on a locked layer are said.
- **CANNOSCALE** says how many annotations lack the scale chosen in the model,
  where they are seen dimmed. No notice comes there.
- **What it does not do yet:** annotations inside blocks are not counted. Leaders,
  tolerances and the dimensions that cannot take a scale are counted and said,
  and come with their milestones (04.14 to 04.16). A scale a zoom left, which is
  not in the list, is said and not offered.
- **Checked** with local copies of four real drawings, 15 viewports: five leave
  annotations out, 7 or 88 of them. Given the scale all were seen, and undo gave
  back what there was.
- **Checked in ProgeCAD 2026:** a drawing made here, as DWG and as DXF, given a
  scale by ANNOAUTOSCALE, and the real one whose 88 annotations were given 1:2000
  by the notice, as DWG. ProgeCAD has the scale in every object, and shows texts
  and paragraphs in proportion to it; its audit finds nothing new. The attributes
  of its blocks stay where they were, the difference found with delivery 6.
- **Corrected here,** from the deliveries before: a block is found by a click, and
  drawn, as far as its attributes reach at each of its scales. Only the block
  was counted at the others.
- **Measured** on the development machine with 5000 texts: what a viewport leaves
  out takes 22 ms, giving it to 4098 of them 70 ms, and pointing at 200 of them
  10 ms. A drawing without annotations pays nothing, and the start-up is the
  same. The reference machine is still to measure it.

## Sources

Autodesk's help, read on 2026-12-27: "Using Annotative Objects and Annotation
Scaling" (2022), "About Annotation Scales and Viewports" (2025),
"-OBJECTSCALE" (2018), "ANNOAUTOSCALE" (2022), "Edit Drawing Scales Dialog
Box" (2018 to 2025), "Add Scale Dialog Box" and "-SCALELISTEDIT". ProgeCAD
2026's installed help and ribbon file, and its list of scales read while
running. [Open CAD Studio](https://github.com/HakanSeven12/OpenCADStudio)'s
code (GPL-3.0) and its issues 681, 2354, 3307, 3472 and 5638. Nothing was
copied from them: only what each step does is told.

## Consequences

- **Drawings with annotative objects will look different**, as they do in
  AutoCAD: each viewport with its own annotations.
- **More scenes for a sheet:** viewports at different scales no longer share
  what is annotative. It is measured with the delivery that draws them.
- **To check in ProgeCAD:** scales, objects and viewports of ours opened
  there, and its own opened here. What only AutoCAD can show is "to confirm".
