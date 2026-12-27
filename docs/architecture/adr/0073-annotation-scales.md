# 0073. Annotation scales

Date: 2026-12-27 · Status: Proposed (points E1 to E9 wait for the maintainer, who tries them on an interactive mockup) · Milestones 04.12 and 04.2 · Builds on [0002](0002-dwg-native-format.md), [0053](0053-drawing-units.md) (the drawing's units), [0055](0055-text-command.md) (texts), [0059](0059-dimensions.md) (dimensions), [0070](0070-hatches.md) (hatches), [0072](0072-layouts.md) (layouts, whose viewports have the scales)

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
ProgeCAD 2026 in the help and the ribbon it installs. Neither program was run.

| Step | AutoCAD | ProgeCAD | Ours, proposed |
|---|---|---|---|
| Scales offered | A list to edit by hand, the same whatever the units | The same; it can be exported and imported | True scales, worked out from the drawing's units; the drawing's own beside them |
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

### D2 — The scale means what it says (E1)

- **1:100 is 1:100 in any units.** The list is worked out from how many
  millimetres a unit is, which layouts already ask once when it is not clear
  (ADR 0072, P3).
- **A scale is known by its value**, not by its name. A drawing that has
  "1-100" as 1000 to 100 shows 1:100, its own name beside it, and that one is
  used: no second one is added.
- **One the drawing lacks** is added to it when it is first used. If the name
  is taken by another value, as with the list of a new drawing in metres,
  that one is put right when nothing uses it, and left alone when something does.
- **Edit Scales** (SCALELISTEDIT): add, remove those not in use, one or all. It
  says what each one really is, and how many use it. There is no order to
  keep: they go from the largest to the smallest.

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

- **In the core, one function** says how long a unit is, and all that measures
  paper asks it: the scales, the heights of annotations, the new sheets,
  hatches and patterns. When the drawing does not say it, each keeps its way:
  the scales ask, a pattern takes the usual unit of the drawing's system.
- **INSUNITS is still what an inserted block is scaled by.** What was said for
  the scales does not change it (ADR 0072, P3).
- **In the interface, Drawing Units says both**, side by side: what a unit is
  when inserting, and for the scales, "the same" at first. A sample tells how
  long the drawing is, how high a text of 2.5 mm at 1:100, and the scales of
  its viewports. When the size cannot be right, it warns and offers the unit
  that fits.
- **The question asked once** (ADR 0072, P3) comes also from the model, when a
  scale is chosen there, and no longer says that it is for the layouts only.
- **Changing the units changes no size.** An object keeps its heights and its
  scales, which are ratios of the drawing's units; they are only said again,
  with their true name.
- **The status bar has a Units button**, left for later by ADR 0053, beside
  the scale's. It shows the unit and chooses how lengths are written.

What is left of 04.2 is this, the check in ProgeCAD of a drawing whose units
were changed here, and `<<` and `<<<`, which wait to be tried in both programs.

### D11 — One place that sets a viewport's scale

Four places write it today: the command, the ribbon and Properties; a zoom
inside; SCALE; and a new viewport. They will go through one, which says whether
the scale was chosen, and then the annotations take it, or only came of a zoom
or of SCALE, and they do not. Copying a sheet, or bringing one from another
drawing, has to keep its viewports' annotation scales: a test of its own.

## Points to decide

| | Question | Proposed | The other ways |
|---|---|---|---|
| E1 | How are the scales listed? | True scales by the drawing's units; its own names beside them | The drawing's list as it is, as both programs |
| E2 | In a viewport, one scale or two? | One, for the view and the annotations | Two, and a button to match them, as AutoCAD |
| E3 | Annotations that lack the scale chosen? | A notice offers to add it to those seen there | Added always; never, without a word |
| E4 | Those without the scale, in the model? | Seen, dimmed | Hidden; seen like the others |
| E5 | Moving an annotation with several scales? | Grips move the current scale's, MOVE all, as both | Always all; ask |
| E6 | Where are its tools? | A group in Annotate, and the status bar | A palette of its own |
| E7 | Where is it said how long a unit is? | In one dialog, Drawing Units, for inserting and for the scales; it warns when they do not fit | Two dialogs, as today |
| E8 | And when the units change? | Nothing changes size; the scales are said again | Ask whether to adjust the annotations |
| E9 | What comes first? | Finishing the units, then seeing the drawings that have scales as they are, then making and editing | Making new ones first |

## Sources

Autodesk's help, read on 2026-12-27: "Using Annotative Objects and Annotation
Scaling" (2022), "About Annotation Scales and Viewports" (2025),
"-OBJECTSCALE" (2018), "ANNOAUTOSCALE" (2022), "Edit Drawing Scales Dialog
Box" (2018 to 2025). ProgeCAD 2026's installed help and ribbon file. Nothing
was copied from them: only what each step does is told.

## Consequences

- **Drawings with annotative objects will look different**, as they do in
  AutoCAD: each viewport with its own annotations.
- **More scenes for a sheet:** viewports at different scales no longer share
  what is annotative. It is measured with the delivery that draws them.
- **To check in ProgeCAD:** scales, objects and viewports of ours opened
  there, and its own opened here. What only AutoCAD can show is "to confirm".
