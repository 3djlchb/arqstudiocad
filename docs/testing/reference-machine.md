# Reference machine measurements

The reference machine is the project's performance **floor**
([ADR 0007](../architecture/adr/0007-graphics-api.md),
[ADR 0013 D5.8](../architecture/adr/0013-application-shell.md)): what must
run well, runs well there, and every faster machine scales up from it.
Its measurements, kept here, are the shared reference every development
machine compares against.

## The machine

| Part | |
|---|---|
| Graphics card | GeForce GT 730 (GK208B, `10de:1287`, chip NV106) on nouveau |
| Graphics stack | Mesa 25.0.7 (`25.0.7-2+deb13u1`): OpenGL 4.3, OpenGL ES 3.2; Vulkan instance 1.4.309 with llvmpipe only (software) |
| Processor | Intel Core i7-2600 (2011), 4 cores / 8 threads, AVX but no AVX2 or FMA |
| Memory | 16 GB |
| System | LMDE 7, kernel 6.12.118 since 2026-11-22 (6.12.117 from 2026-11-11, 6.12.116 before), X11 (Cinnamon) |
| Screen | 1920 × 1080 at 60 Hz over HDMI since 2026-11-19 (a new monitor); 1366 × 768 until then |

The application draws there with OpenGL ES on the GT 730; Vulkan and the
software backend are both llvmpipe, passed over.

## How it is measured

Each dated folder below holds the text reports of one session; no images
and no drawings. The screen's size counts: the desktop composes every
frame of it on the same card, and at 1920 × 1080 the GPU viewport's 95th
percentile is about twice what it is at 1366 × 768 (2026-11-19,
[resolution](reference-machine/2026-11-19/resolution-and-startup.txt)).
`reference_machine_report.sh` records the screens and the mode in use. The desktop's load counts too: with other programs drawing, the GPU
viewport's 95th percentile at 1920 × 1080 goes from about 17 to about
30 ms (2026-11-22, [desktop load](reference-machine/2026-11-22/gpu-desktop-load.txt)).
Measure with the desktop idle, and the report records which drawing
programs were open and how many nouveau GPU traps the boot had: traps in
Xorg can leave the X server refusing new windows until a reboot. Every run of the application uses a fresh
`XDG_CONFIG_HOME`, so no saved setting or crash sentinel counts, and
`LANG=C.UTF-8`. Run `uv run python tools/fetch_codec_samples.py` first, or
the tests that read the public samples skip.

1. **GPU information:** `glxinfo -B` and `vulkaninfo --summary`, without
   the `deviceUUID` and `driverUUID` lines.
2. **`bash tools/reference_machine_report.sh`,** without `ARQ_CORPUS_DIR`:
   build, Rust and Python tests with `ARQ_GPU_TESTS=require`, the
   self-check, and timings on generated drawings of 10,000 and 100,000
   lines.
3. **`uv run python tools/gpu_viewport_check.py`,** the mouse left still:
   the probes, the viewport's pan and zoom on the GPU and the CPU (median
   and 95th percentile), and the GPU's overlays against the CPU's.
4. **The cards' survey:** each `--gpu-adapters <api>` and
   `--gpu-probe <api> --adapter N` child process, and
   `renderer.survey(renderer_settings()[2:])`, timed 5 times, the median,
   with the CPU they take.
5. **Startup:** a script that builds the application as `application.run`
   does, 5 starts, the median of: the window shown, the renderer chosen,
   the card survey done, and a generated 100,000-line DXF asked for as the
   window shows and opened by the same background path as OPEN. The
   [startup timing](reference-machine/2026-11-11/startup-timing.txt) of
   2026-11-11 gives the drawing's generator and the method in full.
6. **Options › Graphics,** opened in the application: what "This session"
   says, which cards and APIs "Choice" offers, and why the rest cannot be
   chosen.
7. **Opening in the idle application:** the application built as in step
   5, left idle, then the same generated DXF opened five times by OPEN's
   path; the medians from the ask to `DocumentOpened`, to OPEN's end and
   to the first frame, and the GUI thread's cProfile over it. The
   [method](reference-machine/2026-11-15/startup-timing.txt) of 2026-11-15
   gives it in full.
8. **Criterion benchmarks:** `cargo bench --locked -p arq-core --bench
   query` and `cargo bench --locked -p arq-render --bench raster`, their
   fixtures generated in the benchmark; a change's own benchmark is run
   on its base too, the same harness copied in, for a ratio
   ([2026-11-15](reference-machine/2026-11-15/benchmarks.txt)).
9. **A change's own scenario:** when a pull request's development
   diagnostic left the floor's check pending, the same scenario at the same
   base and candidate commits, each built in a copy of its own, alternating
   them, with a monitor for heavy processes; and, for commands drawn as the
   cursor moves, cursor frames in the main window on the CPU and the GPU
   ([2026-11-19](reference-machine/2026-11-19/operations.txt)).

## Adding a row

Measure on the reference machine with the steps above. Put the reports in
`docs/testing/reference-machine/<date>/`, without personal data: `~` for the
home folder, no host name, UUIDs, addresses or serial numbers, and no file
names of private drawings. Add one row to the table, the newest last.

## Comparing another machine

A development machine runs steps 2, 3 and 5 on the same commit. Its figures
are not compared one by one with these: a faster machine is expected to be
faster. Compare **ratios** instead (GPU against CPU frame, a drawing opened
at startup against opened alone, `main` against the version before a
change). When a change makes a ratio worse on the development machine,
measure it here before it ships: only this machine says whether the floor
still holds.

## Measurements

Times in ms. Window, survey and open are medians of 5 starts, measured from
the process's start; "open at startup" is a 100,000-line drawing asked for
as the window shows. Pan and zoom are a 1200 × 650 viewport with 100,000
entities, median (95th percentile).

| Date | Commit | Mesa / OpenGL | Start → window | Start → survey done | Open at startup: main / before #161 | Pan GPU | Zoom GPU | Pan CPU | Zoom CPU | Notes |
|---|---|---|---|---|---|---|---|---|---|---|
| 2026-11-10 | `a2b6a72` | 25.0.7 / 4.3, ES 3.2 | — | — | — | 16.8 (20.4) | 16.9 (21.3) | 44.1 (50.8) | 60.6 (67.0) | ADR 0007's release gate; report 907 passed, 2 skipped; DXF 100k opens in 337 ms |
| 2026-11-11 | `06132ad` | 25.0.7 / 4.3, ES 3.2 | 589 | 905 | 835 / 545 | 16.6 (22.3) | 16.6 (22.4) | 44.5 (49.8) | 61.9 (69.8) | [Reports](reference-machine/2026-11-11/). Opening right at startup is 290 ms slower since #161: the card survey holds one of the 2 background threads. The survey costs 331 ms (three child processes at ~70% of a core). Report 961 passed, 3 skipped; DXF 100k opens in 353 ms |
| 2026-11-15 | `611fd1c` | 25.0.7 / 4.3, ES 3.2 | 599 | 1385 | 565 (with #172; 2026-11-11's 835 gone) | 16.7 (16.8) | 16.7 (16.9) | 43.9 (48.9) | 58.8 (65.1) | [Reports](reference-machine/2026-11-15/). OPEN counts its entities instead of listing them on the GUI thread (81 ms): opening in the idle application, ask to first frame 689 → 582 ms (0.85). Quick TRIM/EXTEND (#188) validated here: 124 ms → 10 µs and 136 ms → 7 µs with 100,000 lines. Report 1094 passed, 3 skipped; DXF 100k opens in 335 ms |
| 2026-11-19 | `992acf8` | 25.0.7 / 4.3, ES 3.2 | — | — | — | 16.7 (25.1) | 16.6 (16.8) | 46.0 (50.1) | 61.1 (67.2) | [Reports](reference-machine/2026-11-19/). The floor checks left pending by #192, #205, #208 and #209, at their own commits: STRETCH edit 0.361 → 0.360 ms (0.997), its preview query 0.117 ms and 2.7-3.5 ms more per CPU cursor frame with 100 lines stretched, within the frame; closed BREAK: open 0.706 → 0.716 ms (1.014), closed 0.710 ms; ID capture in SW isometric +0.14 ms; world XYZ overlay +0.28 ms a CPU frame. On the GPU every cursor frame stays at the display's 16.4-16.7 ms. The GPU viewport after #203: overlays 0 pixels apart. Report 1199 passed, 3 skipped; DXF 100k opens in 349 ms |
| 2026-11-19 | `ab94cc8` | 25.0.7 / 4.3, ES 3.2 | — | — | — | — | — | — | — | Same session, after #211. Rectangular ARRAY (#191): the diagnostic 56.1 → 40.6 ms (0.723); in the main window 10,000 copies on screen in 98 ms, 100,000 in 609 ms, then panned at 16.6 ms on the GPU and 33 ms on the CPU ([array](reference-machine/2026-11-19/array.txt)). STRETCH's remaining cases ([stretch cases](reference-machine/2026-11-19/stretch-cases.txt)): zoom/pan during the prompt +3 ms on the CPU; 100 bulged polylines 8.8 → 24 ms a CPU cursor frame (12 ms once the overlay is painted without a QPointF a point); a 402-corner crossing polygon 4 → 252 ms (242 on the GPU), its validation repeated once per selected entity (fixed by #213, which validates it once: 16 ms on the CPU and 11 ms on the GPU) |
| 2026-11-19 | `c19705b` | 25.0.7 / 4.3, ES 3.2 | 577 | 1299 | 569 | 16.6 (28.3) | 16.7 (31.9) | 44.6 (50.4) | 58.6 (65.9) | [Resolution and startup](reference-machine/2026-11-19/resolution-and-startup.txt). The new monitor, 1920 × 1080: the GPU's 95th percentile 23.6-31.9 ms at that size, 16.8-16.9 ms switched to 1368 × 768, medians the refresh at both; the CPU and startup the same at both sizes. Startup against 2026-11-15: window about 570 ms, survey about 1280 ms, opening in the idle application, ask to first frame, 582 → about 520 ms (a rewritten harness) |
| 2026-11-20 | `763c69c` | 25.0.7 / 4.3, ES 3.2 | — | — | — | 18.0 (32.2) | 17.9 (32.0) | 47.3 (52.1) | 61.1 (67.1) | [Viewport report](reference-machine/2026-11-20/viewport.txt). Medians of three passes at 1920 × 1080 and 60 Hz. The GPU took 2.63 times less time to pan and 3.41 times less time to zoom by median repaint time. The overlay comparison found zero unmatched pixels in all three passes. |
| 2026-11-20 | `c19705b` | 25.0.7 / 4.3, ES 3.2 | — | — | — | 28.1 (51.8) | 29.5 (47.2) | 46.7 (53.5) | 62.6 (69.1) | [Alternating comparison](reference-machine/2026-11-20/gpu-frame-timing.txt). Three passes per commit in one X11 session at 1920 × 1080 and 60 Hz. High GPU frame times reproduced on both commits. |
| 2026-11-20 | `763c69c` | 25.0.7 / 4.3, ES 3.2 | — | — | — | 30.4 (49.2) | 29.4 (52.3) | 47.8 (53.7) | 62.7 (70.2) | Same alternating comparison as the preceding row. All six overlay comparisons found zero unmatched pixels. In a separate instrumented pass, median time inside `queue.present` was about 98% of median Rust frame time among frames exceeding 25 ms. |
| 2026-11-20 | `89f6ebd` | 25.0.7 / 4.3, ES 3.2 | — | — | — | — | — | 48.5 (55.1) | 63.8 (72.6) | [CPU stage timings](reference-machine/2026-11-20/cpu-frame-timing.txt). Medians from three instrumented passes. Tiny-skia took about 32.5 ms for pan and 39.1 ms for zoom. Qt took less than 1 ms in each phase. |
| 2026-11-20 | `763c69c` | 25.0.7 / 4.3, ES 3.2 | — | — | — | — | — | — | — | [Large drawing open](reference-machine/2026-11-20/large-drawing-open.txt). For a generated 100,000-line DXF, median request to first paint was 573.5 ms with idle OpenGL, 513.1 ms with idle CPU and 760.3 ms when requested at startup. Opening the document on the worker took about 372 ms in the idle sessions. |
| 2026-11-22 | `0da68ac` | 25.0.7 / 4.3, ES 3.2 | — | — | — | 16.6 (16.8–17.3) | 16.6 (16.8–17.2) | 43.3–45.5 (48.9–53.7) | — | [Desktop load](reference-machine/2026-11-22/gpu-desktop-load.txt). Kernel 6.12.118. At 1920 × 1080 with the desktop idle every GPU frame is the refresh; with the usual programs open (Firefox, VLC) the GPU's 95th percentile rises to 27–32 ms and the CPU's does not. The surface offers only Fifo, and frame latency 1 or 2 changes nothing: no code change. nouveau GPU traps in Xorg on earlier boots explain the days the X server refused new windows |
| 2026-11-22 | `957366b` | 25.0.7 / 4.3, ES 3.2 | — | — | — | — | — | — | — | [Open phases](reference-machine/2026-11-22/open-phases.txt). Opening a 100,000-line drawing: the engine's decode is 74% of a DXF (309 ms) and 55% of a DWG (133 ms); our document 29–30 ms; the spatial index 76–83 ms. Sizing the index's maps once and sharing the file's bytes: the index 80.6 → 67.2 ms (0.834), the whole DWG open about 0.95 |
| 2026-11-22 | `cc116a7` (fork) | 25.0.7 / 4.3, ES 3.2 | — | — | — | — | — | — | — | [Engine DXF read](reference-machine/2026-11-22/engine-dxf-read.txt). Profiled with perf: the engine's DXF reader copied each value line twice and searched it three times. Fixed in the fork: reading the 100,000-line DXF takes 14% fewer instructions (8.84 → 7.61 G for five reads); the open from Python about 390 → 344 ms with #236. The DWG read has no such single cause (its bit reader) |
| 2026-11-23 | `cf0db83` + #248 | 25.0.7 / 4.3, ES 3.2 | — | — | — | — | — | 18.5 (22.3) | 29.0 (32.5) | [CPU hairlines](reference-machine/2026-11-23/cpu-hairlines.txt). tiny-skia ran its whole pipeline for every two pixels of an antialiased line; its hairline is now ported with the blend written straight into the pixels, bit for bit the same. Alternated with the base (45.2 and 59.9 ms): pan 0.41, zoom 0.48; Criterion's render all 100.1 → 44.8 ms |
| 2026-11-23 | `763c69c`, `bc1f6a9` | 25.0.7 / 4.3, ES 3.2 | — | — | — | — | — | — | — | [STRETCH partial arcs](reference-machine/2026-11-23/stretch-partial-arcs.txt), the acceptance #200 asked for, base `626a78f`. 100 arcs with one end selected preview at 5.3 ms a CPU cursor frame and at the display's rate on the GPU; whole arcs and lines within 3.1% of the base; the commit moves only the selected end and undo restores. Accepted |
| 2026-11-23 | `bc1f6a9` | 25.0.7 / 4.3, ES 3.2 | — | — | — | 16.6 (16.7) | 16.6 (16.7) | 10.7 (18.0) | 3.8 (5.8) | [Path ARRAY](reference-machine/2026-11-23/path-array.txt), the acceptance #220 left pending. The diagnostic: ARRAY / grouped COPY-ROTATE 0.507 aligned, 0.748 kept (0.451 and 0.692 on the development host). In the main window 10,000 copies on screen in 129-141 ms and 100,000 in 613-697 ms; pan and zoom columns over the 100,000. Accepted |
| 2026-11-23 | `b8014d0` (fork) | 25.0.7 / 4.3, ES 3.2 | — | — | — | — | — | — | — | [Engine DWG read](reference-machine/2026-11-23/engine-dwg-read.txt). Profiled with perf: the DWG reader's bounds check was never inlined (8%) and AC18 pages were decompressed a byte at a time (5%). Fixed in the fork: 14% fewer instructions reading the 100,000-line DWG, the read 128 → 122 ms, the open from Python about 219 → 211 ms. The rest is spread out: per-entity allocations, page faults, the builder's passes |
| 2026-11-26 | `3abe09b` | 25.0.7 / 4.3, ES 3.2 | — | — | — | 16.6 (16.7) | 16.6 (16.8) | 11.6 (18.6) | 8.0 (8.9) | [Polar ARRAY and ARRAYRECT's preview](reference-machine/2026-11-26/arrays.txt), the acceptances #218 (polar) and #222 (the preview) left pending. Polar diagnostic 0.434 rotating, 0.736 kept (0.393 and 0.704 on the development host); 9,900 copies on screen in 123-130 ms and 99,000 in 657-707 ms, pan and zoom columns over the 99,000. The orientation preview of a 10 x 10 array of 100 lines in a 100,000-line drawing: 27 ms a CPU cursor frame (p95 28.7, limit 33), the display's rate on the GPU. Accepted |
| 2026-11-26 | `cbd7ca1` + #268 | 25.0.7 / 4.3, ES 3.2 | — | — | — | — | — | — | — | [The GUI thread on opening](reference-machine/2026-11-26/open-gui-thread.txt). Building the viewport's scene looked every entity's layer up by a copied, upper-cased name: borrowed and cached, the 100,000-entity scene 75.5 → 61.8 ms in the benchmark (0.82), CadView 54.6 → 47.1 ms in the application (0.86). The GPU attach's 68 ms is paid once a process (EGL and Mesa's driver); later viewports attach in 7-11 ms: recorded, not changed |
| 2026-11-27 | `238fb06` | 25.0.7 / 4.3, ES 3.2 | — | — | — | 17.5 (30.8) | 17.7 (31.2) | 18.2 (21.8) | 30.4 (33.9) | [Viewport check](reference-machine/2026-11-27/viewport.txt). Four passes at 1920 × 1080 and 60 Hz; no desktop application processes were visible to the runner. Three overlay comparisons matched; one differed by 3,765 pixels, so investigate repeatability. |
| 2026-11-29 | `d89d7d2` + #285 | 25.0.7 / 4.3, ES 3.2 | — | — | — | 16.6 (16.8) | 16.6 (16.8) | 12.6 (18.3) | 8.1 (18.3) | [Linetypes in the viewport](reference-machine/2026-11-29/linetypes.txt), the run #284 asked for. #283's scene resolved each entity's linetype through a full `Entity`, its box drawn: tablet's scene 13.7 → 416 ms, a 100,000-line drawing's 60 → 211 ms, CPU frames up to 36% slower. Fixed: 16.4 and 58.6 ms, frames within 1-9% of the base, pixels identical. Complex linetypes 20 times closer stay at 26.6 ms on the GPU (their glyphs), left to the maintainer. A first series ran after nouveau traps in Xorg; its GPU numbers are discarded |
| 2026-11-29 | `ed3a781`, `c5f1505` | 25.0.7 / 4.3, ES 3.2 | 559.7 | 1285.4 | — | — | — | — | — | [Startup after #272](reference-machine/2026-11-29/startup.txt), the run #272 left here. Against the build before it 0.98-1.01 at every step: no change. Main today (`c5f1505`): window 561.5 ms, survey 1307.3 ms; the 100,000-line DXF opens in 383 ms when idle (0.81) and is first painted in 533 ms (0.87), after #268 and #285 |
| 2026-11-29 | `3aafe87` + #289 | 25.0.7 / 4.3, ES 3.2 | — | — | — | 16.6 (16.8) | 16.6 (16.8) | 13.2 (19.4) | 8.4 (19.4) | [Lineweights drawn wide](reference-machine/2026-11-29/lineweights.txt), ADR 0047 delivery 2. Not shown: pixels identical to main, CPU frames within 4.1 % (six rounds). Shown: the GPU at the display's rate; the CPU 4-16 ms but for 100,000 wide strokes all in view (31 ms pan). Measuring found tiny-skia's one-path fill too slow (136 ms) and an off-path cost; both fixed before the numbers |
| 2026-12-01 | `340d912` + `11c5952` | 25.0.7 / 4.3, ES 3.2 | — | — | — | 16.6 (16.7) | 16.6 (16.7) | 12.9 (17.2) | 8.1 (9.1) | [Transparency blended](reference-machine/2026-12-01/transparency.txt), ADR 0048 delivery 2. Without transparency, shown or not: pixels identical to main, the GPU unchanged, CPU renders within 3 % (five rounds) and window frames within 5 %. Shown on 100,000 lines half at 50 %: the GPU at the display's rate, the CPU about 20 % more at extents. Measuring found the GPU viewport stopping on a translucent drawing (the overlay's pass), a larger vertex and two CPU costs without transparency; all fixed before the numbers |
| 2026-12-02 | `d9a5fc7` + `160285d` | 25.0.7 / 4.3, ES 3.2 | 573.1 | 1271.8 | — | — | — | — | — | [Startup with Show/Hide Transparency](reference-machine/2026-12-02/startup-transparency.txt), ADR 0048 delivery 3: a status bar switch and one setting read at start. Against main 0.99-1.01 at every step of start-up, 1.01-1.03 opening in the idle application (three rounds): no change |
| 2026-12-04 | `fbfddc6`, `6bc1c70` (#307) | 25.0.7 / 4.3, ES 3.2 | — | — | — | — | — | — | — | [A solid's isolines found faster](reference-machine/2026-12-04/isolines.txt), the run #307 left here. Opening Autodesk's condominium sample 157 s → 1.5 s (0.0098), the conference room 36.5 s → 0.78 s (0.021); in the application, to the first frame, 168 s → 1.8 s and 39.6 s → 1.0 s. Pixels and shapes identical on five samples; the three without NURBS solids unchanged |
| 2026-12-03 | `0d806e6` + `2fdfaeb` | 25.0.7 / 4.3, ES 3.2 | — | — | — | 16.4 (16.5) | — | — | — | [The hover in a view picked by boxes first](reference-machine/2026-12-03/hover-pick.txt). The CPU's idle cursor in SW Isometric 7.5 → 2.9 ms a move (p95 12.8 → 3.9), the plan unchanged (0.98 in six more rounds), the GPU at the display's rate; the same entity picked |
| 2026-12-04 | `f020495` + `5db2ffb` | 25.0.7 / 4.3, ES 3.2 | — | — | — | — | — | — | — | [Shapes not boxed again once their entry is seen whole](reference-machine/2026-12-04/arc-bounds.txt). CPU renders: 100,000 arcs and circles at extents 17.5 → 12.2 ms (0.70); lines and tablet at extents 0.95-0.97; seen close unchanged; 26 images identical to main. Measuring found the first version slowing the cull of views seen close 5-14 %; fixed before the numbers |
| 2026-12-04 | `e63ec77` + `edeca36` | 25.0.7 / 4.3, ES 3.2 | — | — | — | — | — | — | — | [Layers looked up without counting their objects](reference-machine/2026-12-04/layer-count-scan.txt). Since #282 adding or editing n entities went through the drawing n times: 20,000 lines added 33 s → 0.24 s, moved 43 s → 0.11, copied 74 s → 0.19, put on another layer 218 s → 0.07; the raster benchmark's 100,000-line drawing over 10 minutes → 1.2 s. Found looking into the benchmark's "GPU hang" |
| 2026-12-04 | `8476980` + `85b3589` | 25.0.7 / 4.3, ES 3.2 | — | — | — | — | — | — | — | [More quadratic costs looked for, and the selection's layer lists](reference-machine/2026-12-04/selection-layers.txt). 26 core operations at 4,000 and 16,000 entities: all linear but grips (never shown past 100, a set now). A click's selection with 100,000 entities 65 → 43 ms (0.66): its layers listed without counting their objects; tablet unchanged |
| 2026-12-07 | `22fe1e4`, `6d1b805` | 25.0.7 / 4.3, ES 3.2 | — | — | — | — | — | — | — | [The GPU seen close](reference-machine/2026-12-07/gpu-zoomed-in.txt), the oddity of 2026-11-15: gone (seen close within 1-3 % of the whole drawing, in 2026-11-15's build as in main's). Both builds now about 37 ms where 18.3 ms was measured then: the machine's environment, not the code, in the read-back path the application does not use |
| 2026-12-07 | `52fa010`, `52c2f99` (#321) | 25.0.7 / 4.3, ES 3.2 | — | — | — | — | — | — | — | [AcadRust 0.6.9 reading and writing](reference-machine/2026-12-07/acadrust-069.txt), the run #321 asked for. Autodesk's 18 DWGs: most small files read 3-14 % faster, the totals 1.00 and 0.99 (two NURBS-heavy samples weigh them); colorwh.dwg's write 1.03, not 1.20. The 100,000-line DXF slower: read 1.06, write 1.11, a finding for the engine |
| 2026-12-07 | `b96c420`, `fd022b1`; `a1edf32`, `d750cc7` | 25.0.7 / 4.3, ES 3.2 | 598.7 | 1319.9 | — | — | — | — | — | [Start-up with the ribbon, and #337's cursor](reference-machine/2026-12-07/ribbon-and-otrack.txt), the runs #330-#334, #337 and #338 left here. Start-up 0.99-1.01 to the window and survey against before #330, opening 0.96-0.98; object snap tracking's cursor 0.97 on the CPU (1.9 ms a move idle), the GPU at the display's rate. Linux 6.12.121 now |
| 2026-12-10 | `8fb50b3`, `229354e` | 25.0.7 / 4.3, ES 3.2 | — | — | — | — | — | — | — | [A DXF save's dry run](reference-machine/2026-12-10/dxf-dry-run.txt), the pin to AcadRust `bb8d6f6`. Saving a DXF 0.93 at 100,000 lines, 0.92 at 100,000 arcs, 0.96 for colorwh, the rounds not overlapping; the 20 DXFs' saves 0.98, their opening 1.00. Most of 2026-12-07's 1.11 recovered; reading's 1.06 still open |
| 2026-12-10 | `bdcdf9f`, `4b67863`; `f675a52`, `1c54e51`, `8fb50b3`; `a218b97` | 25.0.7 / 4.3, ES 3.2 | — | — | — | 16.6 | 16.6 | 20.4 | 37.5 | [Controls over model space, the custom view, the grid and orbit](reference-machine/2026-12-10/adr0050-block.txt), the runs #354, #357, #358, #363, #367 and #368 left here. The GPU misses no frame at 100,000 entities with the controls or the grid; on the CPU the controls cost pan 1.09, zoom 1.03, the grid 1.01-1.06 in the viewport. #363's peak in 3D 1.23 as found, its change to 3D 1.03 (not 0.45); since #364 0.22 and 0.36 of before #363. Orbit on the GPU slower than on the CPU for colorwh.dwg and tablet.dwg. A monitor off (DPMS) makes every GPU frame a second: the harness wakes it |
| 2026-12-11 | `b8af12e`, `de356c7` | 25.0.7 / 4.3, ES 3.2 | — | — | — | — | — | — | — | [Reading a DXF without three passes' extra cost](reference-machine/2026-12-10/dxf-read-passes.txt), the pin to AcadRust `b4c00cb`. Opening the minimal 100,000-line DXF 0.95 in Rust, 0.98 from Python; the complete one 0.99; the 21 DXFs' opening 0.99, saving 1.00. The fork's own build gains 0.95 on both; the rest of 0.6.9's reading slowdown is spread over the reader |
| 2026-12-11 | `a2fb269`; `f9e1193`, `d3d5b1c` (#378) | 25.0.7 / 4.3, ES 3.2 | — | — | — | 16.6 | 16.6 | 18.4 | 30.0 | [Tiled viewports and the DWG reader's viewport table](reference-machine/2026-12-11/vports-and-dwg-vport.txt), the runs #381 and #378 asked for. Four viewports on the GPU at the display's rate, all four drawn again p95 at most 21.8 ms, no 128 ms frame; memory +227 MB (GPU), +171 MB (CPU); on the CPU all four drawn again 45 ms. OpenGL against the CPU 0 pixels apart. #378: opening and saving the 19 DWGs 1.00 |
| 2026-12-11 | `bc400c9`, `ca0d68a` | 25.0.7 / 4.3, ES 3.2 | — | — | — | — | — | — | — | [Orbit: the view's axes once a projection](reference-machine/2026-12-11/orbit-projection.txt), the GPU-slower-than-CPU orbit 2026-12-10 found, profiled. A turn 0.54-0.60 on both renderers; an orbit step 0.77 on colorwh.dwg, 0.86-0.91 on tablet.dwg; the CPU's image the same to the pixel. The GPU still the slower while orbiting those two: it rebuilds and uploads its vertices each step. Earlier that day nouveau traps (cinnamon, then Xorg) froze the desktop: count them after every GPU run |
| 2026-12-11 | `f43cc19`, `c6e9c20` | 25.0.7 / 4.3, ES 3.2 | — | — | — | — | — | — | — | [The CPU trace's fills pass and the last ink](reference-machine/2026-12-11/cpu-trace-fills-pass.txt), task 6's arcs left over. The arcs' flattening under 1 % of a frame; a fifth went on reading every entity's first item in the fills' pass, about 5 % on inking each entity. A CPU frame 0.85-0.87 at extents on 100,000 lines or arcs, 0.93 on colorwh.dwg, 0.94-0.97 seen close; the same pixels. An entry kept at 80 bytes: at 88 the walk seen close cost 3-9 % more |
| 2026-12-11 | `28c7392`, `a0fed89` | 25.0.7 / 4.3, ES 3.2 | — | — | — | — | — | — | — | [Opening: where its time goes, and the spatial index's entry](reference-machine/2026-12-11/opening-spatial-index.txt), task 6's opening left over. The codec 55-60 % of opening 100,000 lines, malloc and copies 15-22 %, the spatial index's bulk load 7-9 %. Its entry 80 -> 48 bytes, the box kept once: opening 100,000 lines 0.97 (DWG), 0.95 (DXF), colorwh.dwg 0.97, the small samples unchanged. Next: the DWG bit reader, in the fork |
| 2026-12-11 | `0305149`, the branch | — | — | — | — | — | — | — | — | [The parametric dependency graph at scale](reference-machine/2026-12-11/dependency-graph-scale.txt), task 7 (04.1, ADR 0046). Removing a node scanned every node, a cycle check the whole chain: a tenth of 100,000 nodes removed 5.5 s -> 4 ms, a chain of 20,000 built from its end 23 s -> 7 ms, with the edges kept both ways and a dynamic topological order; edges added in order 1.3 times, regenerating 1.1 times (3 ms at 100,000) |
| 2026-12-11 | `4ff2c0e`, `5681ae7` | — | — | — | — | — | — | — | — | [The curved booleans' cost after #376](reference-machine/2026-12-11/curved-boolean-cost.txt), ADR 0033 3.3, not measured here before. Boxes minus cylinders and cones, two cylinders united: 1.02-1.04, 0.2-0.3 ms on 5-9 ms, accepted. Measuring both inputs only for their bounds (the tolerance) is a tenth of a box minus a cylinder: left to the kernel, no change |
| 2026-12-11 | `fba5b4d`; fork `96a089e`, `a36f572` | — | — | — | — | — | — | — | — | [The DWG reader's allocations](reference-machine/2026-12-11/dwg-read-allocations.txt), the codec left over from opening. Seven allocations per line, two of them a default layer name thrown away: removed in the fork, the same documents (80 outputs byte for byte). Allocations -28 % (lines), -14 % (colorwh, tablet), instructions 0.966; opening 100,000 lines 0.981, the rest unchanged; cycles unchanged within the spread |
| 2026-12-14 | `6364a46` | — | — | — | — | — | — | — | — | [The Shaded visual style](reference-machine/2026-12-14/shaded.txt), ADR 0057 D8, delivery 1, CPU. 400 curved solids at 1280x800: first triangulation 2967 ms, again from the cache 139 ms; an orbit step in Shaded 343.9 ms median, 386.8 worst, **not interactive** (3D wireframe 22.9 ms). About 60 ms plus 0.7 ms a solid: 100 solids already 130 ms. Two thirds of a step rebuild the shaded vertices on each turn, a third draws the triangles; a coarser chord alone would need about 1/30 to reach 100 ms. Here the application draws on the GT 730 through OpenGL, so ADR 0057 D4's "the CPU draws there" does not hold; the GPU's Shaded pass is not measured. |
| 2026-12-14 | `fd022b1`, `0f451c9`; `ab31242` (#422) | 25.0.7 / 4.3, ES 3.2 | 672.7 | 1381.9 | — | — | — | — | — | [Start-up after #341-#421, and with #422](reference-machine/2026-12-14/startup.txt). Main to the window 590.9 → 672.7 ms (**1.138**), every round; drawing opened 1.061. About 30 ms more in imports (new modules, dialogs imported at start) and 37 ms more building the window (the ribbon's new panels and combos: the first combo's popup about 22 ms; the workspace switcher; icon paths resolved on each call). #422: start-up 0.997-1.002, its idle opening 1.027 to the first frame. |
| 2026-12-15 | `d6ca110`, `ee64440` (feature/shaded-orbit) | — | — | — | — | — | — | — | — | [The CPU's shaded orbit, one thread](reference-machine/2026-12-15/shaded-orbit.txt), ADR 0057 D8 continued. 400 curved solids at 1280x800: an orbit step in Shaded 373.5 → 214.5 ms (**0.574**), worst 425.8 → 281.8; the cached rebuild 150 → 102 ms; triangulating and the wireframe unchanged. Each vertex written once, its depth a multiplication; triangles covering no pixel center let go first, rounded without libm. Still not interactive: the four cores are next. |
| 2026-12-15 | `d26921b`, `bd2b08d` (fix/startup-lazy) | 25.0.7 / 4.3, ES 3.2 | 708.5 | 1395.0 | — | — | — | — | — | [The dropdowns' style off the application](reference-machine/2026-12-15/startup-dropdown-style.txt). ADR 0060 D4's Python style, set on the whole application, cost about 81 ms (Qt asked its styleHint thousands of times); the package folder resolved on every icon, about 13 ms. Now only dropdowns carry the style and the folder is resolved once: main 795.1 → 708.5 ms to the window (**0.891**), every round; drawing opened 0.921. |
| 2026-12-15 | `f80e90a`, `bc755da` (feature/shaded-threads) | — | — | — | — | — | — | — | — | [The CPU's shaded orbit across the cores](reference-machine/2026-12-15/shaded-threads.txt), ADR 0057 D8 continued. 400 curved solids at 1280x800: an orbit step in Shaded 201.9 → 100.9 ms (**0.500**), worst 267.5 → 108.4; the cached rebuild 98 → 60 ms; triangulating and the wireframe unchanged. Shade::new in parts and the faces painted in bands of rows, std::thread::scope, the same image byte for byte. The drawing scales (91 → 34 ms); the turn stops near 62 ms, bound by memory from two threads on. |
| 2026-12-15 | `9333d7b` | 25.0.7 / 4.3, ES 3.2 | — | — | — | — | — | — | — | [The Shaded orbit drawn by the GPU](reference-machine/2026-12-15/gpu-shaded.txt), ADR 0057 D4 and D8, under the GPU care rules (no trap). 400 curved solids at 1280x800 in a real viewport: an orbit step 459.3 ms on OpenGL (GT 730) against 109.2 ms on the CPU, **4.2 times slower**; the turn the same (61 and 64 ms), the frame after it 398 against 44 ms. perf: that frame is the CPU building and uploading the vertices (each triangle three vertices, roundf, new memory, one thread); the card itself draws the unchanged frame in 129-141 ms. Making the upload cheap is next. |
| 2026-12-15 | `9333d7b`, `e181733` (feature/gpu-shaded-upload) | 25.0.7 / 4.3, ES 3.2 | — | — | — | — | — | — | — | [The GPU's Shaded upload made cheap](reference-machine/2026-12-15/gpu-shaded-upload.txt), ADR 0057 D8, under the GPU care rules (no trap). 400 curved solids in a real 1280x800 viewport on OpenGL (GT 730): an orbit step 459.6 → 151.9 ms (**0.33**); the frame after a turn 397.4 → 90.5 ms, building and uploading now about 2 ms; the card's own frame 128.8 → 88.2 ms. Faces drawn by index, indices kept through an orbit, vertices written once into the bytes uploaded, no roundf, across the cores. The CPU unchanged (108 ms), still ahead on this card. |
| 2026-12-15 | `f307450`, `0831bcf` (fix/startup-lighter) | 25.0.7 / 4.3, ES 3.2 | 638.5 | 1350.0 | — | — | — | — | — | [The ribbon's pages made when first shown](reference-machine/2026-12-15/startup-lighter.txt). The ribbon built all seven pages at start-up; now each is made when its tab comes forward. AutoHide's application-wide filter lets other events go at once; the settings dialogs are imported when opened (about 6 ms, within the noise). Offscreen the window builds in 170.7 ms against 218.3; in X main 712.1 → 638.5 ms to the window (**0.897**), every round; drawing opened 0.933, the idle opening unchanged. |

## Renderer and safe mode checks

- 2026-11-20, `763c69c`. Automatic used OpenGL on the GT 730. Safe mode used the CPU with default settings and with OpenGL saved in Preferences. Both paths opened, edited, saved and reopened the generated DXF. [Validation report](reference-machine/2026-11-20/renderer-safe-mode.txt)

## GPU driver check

- 2026-11-27: `glxinfo -B` reports accelerated OpenGL 4.3 and OpenGL ES 3.2 on the GeForce GT 730 (NV106). `vulkaninfo --summary` lists only llvmpipe on the CPU, not the GT 730. [Full report](reference-machine/2026-11-27/gpu-info.txt)
- 2026-11-27: The system, workspace tests, installation check and 10,000/100,000-line DXF timings were recorded. The Python XCB window tests initially could not reach X11 from the runner; all 10 GPU viewport tests passed when rerun with X11 access. [System report](reference-machine/2026-11-27/system-report.txt)
