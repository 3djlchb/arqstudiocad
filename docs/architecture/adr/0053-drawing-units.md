# 0053. Drawing units: UNITS as AutoCAD's

Date: 2026-12-11 · Status: Proposed (its choices made by the maintainer, 2026-12-11) · Builds on [0010](0010-geometry-conventions.md) (radians in the core, degrees shown until UNITS), [0039](0039-number-format.md) (a decimal point) and [0024](0024-3d-document-model.md) (MASSPROP's report file in the drawing's precision)

## Context

Milestone 04.2 brings AutoCAD's UNITS. A drawing says how its lengths and
angles are written and read:

| Variable | What it holds | AutoCAD's values |
|---|---|---|
| LUNITS | length type | 1 Scientific, 2 Decimal, 3 Engineering, 4 Architectural, 5 Fractional |
| LUPREC | length precision | 0–8: decimals, or the smallest fraction 1/2ⁿ (1 to 1/256) |
| AUNITS | angle type | 0 Decimal degrees, 1 Degrees/minutes/seconds, 2 Grads, 3 Radians, 4 Surveyor's units |
| AUPREC | angle precision | 0–8 |
| ANGBASE | the direction of angle 0 | radians; 0 is East |
| ANGDIR | which way angles grow | 0 counterclockwise, 1 clockwise |
| INSUNITS | the units content is inserted in | 0 Unitless, 1 Inches, 2 Feet, 3 Miles, 4 Millimeters, 5 Centimeters, 6 Meters, 7 Kilometers, 8 Microinches, 9 Mils, 10 Yards, 11 Angstroms, 12 Nanometers, 13 Microns, 14 Decimeters, 15 Dekameters, 16 Hectometers, 17 Gigameters, 18 Astronomical Units, 19 Light Years, 20 Parsecs, 21 US Survey Feet (22–24, US survey inch, yard and mile, AutoCAD for Mac only) |
| LIGHTINGUNITS | the units of photometric light intensity | 1 American, 2 International (0, generic, kept only for older drawings) |
| UNITMODE | how fractions, feet and inches and bearings are shown | 0 report format, with spaces; 1 input format, without |

The codec already reads and writes the header's variables in DWG and DXF.
LIGHTINGUNITS is not in the header: it is an entry of the drawing's
variable dictionary (`AcDbVariableDictionary`).

What the application does today:

- **Numbers:** it shows ten significant digits with a decimal point (ADR
  0039 and the maintainer's rule of 2026-12-04).
- **Angles:** it shows and reads angles in decimal degrees, from East,
  counterclockwise. ADR 0010 left the other formats to UNITS.
- **LUPREC:** it is used only in what is written for other CAD programs,
  such as MASSPROP's report file (ADR 0024).
- **INSUNITS:** it is a new block's units (ADR 0023).

Dimensions (04.3) format their text with variables of the same kind
(DIMLUNIT, DIMDEC, DIMAUNIT, DIMADEC).

The maintainer asked for UNITS on 2026-12-06. The dialog is to take
AutoCAD's Drawing Units dialog as its reference (2026-12-11).

## Decision

The maintainer's choices (2026-12-11):

### D1 — Kept in the drawing, an edit

The units are the drawing's, kept as AutoCAD keeps them: the header
variables, and LIGHTINGUNITS in the variable dictionary.

- **Core:** the core reads them into one value, the drawing's units.
- **Python:** the API offers that value as `CadUnits`, with
  `CadDocument.units`. Angles are in radians (ADR 0010).
- **Setting them is an edit, as in AutoCAD:**
  - it is one undo step (`UNITS`) and marks the drawing modified;
  - it is all or nothing: a value out of range raises an error and leaves
    the drawing unchanged;
  - it publishes `UnitsChanged`.
- **Other values:** a drawing that comes with a value AutoCAD does not
  offer (a LUPREC of 9, say) keeps it unchanged until UNITS sets it. Until
  then it is shown as the nearest value AutoCAD offers.

### D2 — A new drawing as AutoCAD's metric template, without units

A new drawing has acadiso.dwt's units:

- decimal lengths with 4 decimals;
- decimal degrees with 0 decimals;
- angle 0 East, counterclockwise;
- MEASUREMENT 1 (metric), LIGHTINGUNITS 2 (International), UNITMODE 0.

INSUNITS stays 0, Unitless, as the maintainer decided on 2026-11-29.

### D3 — Written and read by the core

Lengths and angles are written and read by a module of the core. Python
calls it through the API and does not duplicate it.

- **Why the core:** dimensions (04.3), fields and the report files reuse
  it with their own variables.
- **Writing:** a length in each LUNITS type. Examples of AutoCAD's report
  formats:

  | Type | Example |
  |---|---|
  | Scientific | `3.3500E+01` |
  | Decimal | `33.5000` |
  | Engineering | `2'-9.5000"` |
  | Architectural | `2'-9 1/2"` |
  | Fractional | `33 1/2` |

  UNITMODE 1 writes them in input format, without spaces (`2'-9-1/2"`).
  Engineering and architectural take one drawing unit as an inch, as AutoCAD.
- **Writing angles:** an angle in each AUNITS type:

  | Type | Example |
  |---|---|
  | Decimal degrees | `45.0000` |
  | Degrees/minutes/seconds | `45d0'0"` |
  | Grads | `50.0000g` |
  | Radians | `0.7854r` |
  | Surveyor's units | `N 45d0'0" E` |

  - A bearing is always under 90°. A bearing due north, south, east or west
    shows the single letter.
  - A direction is written from ANGBASE in the sense of ANGDIR.
  - The size of an angle is written as it is: an arc's sweep, a rotation,
    an included angle.
- **Reading:** text is read back into a length, or into an angle in the
  core's terms, as D5 says.
- *Update (2026-12-20, ADR 0059 delivery 5a):* a decimal length that is
  exactly halfway rounds away from zero, as AutoCAD writes it: 18.25 to
  one decimal is `18.3`, not the `18.2` of rounding to even.

### D4 — What is shown with the drawing's precision, and what keeps ten digits

| Where | Type | Precision |
|---|---|---|
| Status bar coordinates, Properties, tooltips and dynamic input, a prompt's default (`<10.0000>`) | the drawing's | LUPREC and AUPREC, as AutoCAD |
| Inquiries: DIST, LIST, AREA, ID and MASSPROP on screen, and whatever reports a measured value | the drawing's | the most each type holds: ten significant digits; feet and inches to 1/256" |
| What is written for other CAD programs (MASSPROP's report file) | the drawing's | LUPREC and AUPREC, as before (ADR 0024) |

- **Inquiries:** the full precision follows the roadmap's 04.2 row
  ("inquiries keep every digit that holds") and refines the maintainer's
  rule of 2026-12-04.
- **Rounding:** a value shown rounded never rounds the geometry. A
  Properties field writes back only a value that was typed.
- **Directions and sizes** (04.2 PR 4b): an arc's start and end angles, a
  text's rotation, DIST's angle and tracking's angles are shown as
  directions, from ANGBASE in ANGDIR's sense. An arc's delta angle, an
  ellipse's angles (from its major axis), a text's oblique angle and a
  relative polar angle are shown as sizes. A rotation amount's default
  is shown signed as ANGDIR turns, so that typed back it turns as much.
- **Areas** in Properties: with LUPREC in decimal and scientific units; a
  plain number in the others, until AREA's report decides how square
  feet and inches are written.

### D5 — Typed as AutoCAD

- **Lengths:**
  - decimal is always accepted, with a decimal point (ADR 0039), and so is
    scientific;
  - feet and inches (`3'4-1/2"`, `3'4.5"`, `40"`) and fractions (`15-1/2`)
    are accepted with architectural or engineering units, as AutoCAD;
  - no spaces inside a value (UNITMODE).
- **Angles:**
  - every angle type is accepted, whatever AUNITS is: decimal degrees, `45d30'15"`, `50g`, `1r`, and bearings
    `N45d30'15"E`;
  - a direction is measured from ANGBASE in the sense of ANGDIR, at every
    angle prompt and after `<` in a point (`@10<90`). A bearing is absolute;
  - what a prompt makes of it follows AutoLISP's documented pair
    (getangle and getorient, AutoCAD AutoLISP reference, 2016):
    - **an orientation** (getorient: a text's rotation, a rectangle's, an
      array's, ROTATE's reference and new angles, `<` in a point) is the
      direction typed, kept from East, counterclockwise;
    - **a rotation amount** (getangle: ROTATE's angle and its grip's, an
      angle to fill, an elliptical arc's angles) turns as far as typed, in
      ANGDIR's sense, whatever ANGBASE is; a point picked shows it from
      ANGBASE, counterclockwise. "Use getangle when you need a rotation
      amount (a relative angle). Use getorient to obtain an orientation
      (an absolute angle).";
  - AutoCAD's angle overrides `<<` and `<<<` are brought as AutoCAD has
    them. Their exact meaning is checked against AutoCAD's documentation
    or behaviour, not guessed. No official Autodesk text was found
    (2026-12-13; only an informal Autodesk developer blog post of 2025,
    which shows `<<90` pointing North with angle 0 to the South). They are
    left out until they are tried in AutoCAD or ProgeCAD and the result is
    recorded here (maintainer, 2026-12-13); meanwhile typing them says so.
- **What stays in degrees:** settings kept by the user rather than the
  drawing, such as POLARANG and POLARADDANG, stay in degrees, as AutoCAD
  keeps them.

### D6 — AutoCAD's Drawing Units dialog

UNITS (and `UN`, `DDUNITS`) opens the Drawing Units dialog, AutoCAD's:

- **Length:** Type (Architectural, Decimal, Engineering, Fractional,
  Scientific) and Precision. The precision list is written in the chosen
  type (`0.0000`, `0'-0 1/16"`).
- **Angle:** Type (Decimal Degrees, Deg/Min/Sec, Grads, Radians, Surveyor's
  Units), Precision, and Clockwise.
- **Insertion scale:** "Units to scale inserted content", from the INSUNITS
  list.
- **Sample Output:** a point and a polar point written as the choice
  stands, updated at each change.
- **Lighting:** "Units for specifying the intensity of lighting":
  International or American.
- **Buttons:** OK, Cancel and Direction….
- **Direction Control:** Direction… opens it.
  - Base Angle: East, North, West, South, or Other with its Angle.
  - Pick an Angle hides the window while two points are picked in the
    drawing.

The other ways in:

- `-UNITS` asks AutoCAD's prompts on the command line: report format,
  digits or smallest fraction, system of angle measure, its precision, the
  direction for angle 0, and "Measure angles clockwise?".
- The Format menu has Units….
- The application menu has Drawing Utilities › Units.
- The ribbon has a button; its icon is designed by the icon workflow.
- AutoCAD's status bar Units button is left for later. It came with ADR 0073's
  delivery 2, and shows what a unit is rather than the length type.

### D7 — Deliveries

The ADR comes first, in its own pull request. Then four pull requests:

1. **The core:** the units kept in the drawing (D1), a new drawing's (D2),
   UNITS as an undo step, the Python API, and their round trip through DWG
   and DXF.
2. **The core's writing and reading** of every length and angle type
   (D3, D5's syntax).
3. **The dialog:** the Drawing Units dialog and Direction Control (D6),
   `-UNITS`, the Format and application menus, and the ribbon button.
4. **Across the application:** coordinates, Properties, prompts and their
   defaults, tooltips, typed points and angles, and the inquiries (D4,
   D5). In two pull requests (maintainer, 2026-12-13): 4a, what is typed;
   4b, what is shown. A third, 4c, gives the same to the prompts that
   only take a number but ask for a length or an angle (a fillet radius,
   a spacing, a revolution angle).

## Consequences

- **Other ADRs:**
  - ADR 0010's "the user sees and types degrees" becomes "the drawing's
    angle units". The core and the API stay in radians.
  - ADR 0039 still holds (a decimal point, no thousands separator). What
    changes is how many digits are shown, and in which type.
- **Precision:** the precision rule of 2026-12-04 is refined by D4. Inside
  the application, inquiries keep the full precision. Everyday display
  follows the drawing, as AutoCAD.
- **Dimensions (04.3):** they reuse the core's writer with their own
  variables (DIMLUNIT, DIMDEC, DIMAUNIT, DIMADEC, DIMZIN).
- **Block insertion:** scaling inserted blocks by INSUNITS is the
  insertion's own work, not this milestone's.
- **Checks:**
  - every value of every variable survives a round trip through DWG and
    DXF;
  - ProgeCAD, on the Windows laptop, opens a drawing whose units were
    changed here and shows them;
  - the dialog is compared with AutoCAD's.
