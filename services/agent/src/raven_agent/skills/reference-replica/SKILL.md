---
name: reference-replica
description: Rebuild a reference motion graphic as an editable native After Effects project from on-device analysis.
---

# Goal

Recreate the reference's design and timing with native layers the user can edit: live text, shapes, solids,
gradients, masks, mattes, effects and eased keys, organized into one composition per section. Never cut or reuse
the reference picture. The reference may only appear as the hidden guide layer and, when the user wants it, as the
linked soundtrack.

# Workflow

1. Call `motion_reference_analyze` on the attached reference clip. Read every segment, text item and the beat grid.
2. Call `motion_reference_draft`. It stages one section per measured segment with live OCR text at the measured
   position, size, colour and timing, typing or word-reveal animators, measured shapes, gradient fields and labeled
   raster placeholders. Treat it as a measured starting point: OCR misreads letters and splits lines, fonts are a
   guess, and long segments may hold several visual beats. Reuse a repeated element (a logo, a mascot) as a section
   with `master: false` nested by `precomp`.
3. Restage the sections that need it with `motion_section` (same name replaces), then call `motion_project_build` with the full duration, the
   reference fps, `reference_clip` for the hidden guide and `reference_audio: true` when the music should play.
4. Call `motion_reference_compare` at the middle of every section and at transitions. Fix the sections with a
   different background, a low content-box overlap or a large difference, re-stage them, and build again.
   Two improvement passes are usually enough.
5. To prove editability, change one text layer with `edit_motion_graphic` (composition ID and layer number from the
   build result) and keep `render_composition` as the master ID, then report both versions.

# Translating the analysis

- **Background**: `background` of the section. `gradient_field` segments: a full-frame solid with a gradient
  between the reported corner colors, plus 2-4 large ellipses in the corner colors with blur 150-300 and slow
  position keys for a living mesh look.
- **Text**: one text layer per OCR line at the line's box center (`position` = box center). `font_size` ~ the
  reported approximate size. Use the reported color. Words that arrive separately: `animators` with
  `based_on: words`, `y_offset` 20-40, `blur` 6-12; letters typed on: `mode: typewriter`, `based_on: characters`
  between the first and last time the growing states appear. Exits: `out_start`/`out_end`. Lines that change
  color mid-sentence: separate layers per colored word.
- **Logos and icons**: ellipses, rectangles with `roundness`, and polygons in the reported foreground colors;
  wedges as polygons; outlines as `stroke` with `trim_end` keys for draw-on. Scale pops: key scale 0 -> 110 -> 100
  with `ease: snap` on the landing key.
- **UI mockups**: rounded rectangles (white bar, chips with stroke), live text for labels and a typewriter text
  for typed input; move the whole UI with a `null` parent to imitate camera pushes.
- **Spheres and soft 3D**: ellipse with a radial `gradient` (light highlight to deep color) plus a soft shadow.
- **Raster shots** (photographs, illustrations, 3D renders): build a native placeholder in the shot's background
  colors with simple shapes that echo the subject, and write `note: "Placeholder for a raster shot ..."`. Say
  clearly in your summary that these shots are approximations.
- **Montage cuts**: one short section per shot or one section whose layers switch with `start`/`end`.
- **Music**: snap section starts and key accents to the nearest `beat_grid` or `strong_onsets` time when they are
  within 2 frames of the analysed visual change.

# Timing and easing

Use the reference times, not your own. Default eases: `ease` (influence 70) for moves, `ease_out` on arrivals from
off-screen, `snap` for pops, `linear` for typing and constant motion, `hold` for hard switches. Keep the whole
project at the reference fps and duration.

# Honesty

Report the comparison numbers, which sections are approximations, and what could not be rebuilt natively.
