# Motion acceptance — the missing layer

Adopted 2026-12-06 from athemeroy/awesome-claude-5-5-videos
(CC-BY-4.0; synthesis in our words, method credited; no files copied,
no scripts run). Our engine had stills, counters and corrector gates;
motion itself — restyle, layer-explode, easing, cuts, camera — had no
acceptance discipline. This closes that gap.

## Three stages, none skipped

1. **Brief and keyframes.** Purpose, what the viewer must understand,
   frame size, duration, fps, shot/state changes, fixed text, asset
   provenance, factual/physical constraints. Approve storyboard +
   keyframe sheet first. (Ours: storyboard shot list + dry-run final
   frame.)
2. **Short motion sample.** Render only the hardest 2-4 seconds.
   Inspect 12-24 neighbouring frames: occlusion, contacts, speed,
   loop seams, caption bounds. Code animation: fixed seed, rerender
   the same time point after out-of-order seeks — frame must be
   identical (seek determinism). Simulation: bake/cache the timeline,
   never re-simulate per frame.
3. **Full sequence + reproducible handoff.** Watch the whole film.
   Duration, fps, resolution, text, sync. Deliver MP4 + editable
   project + render command + asset/service list + remaining
   unverified claims. Frame tiles are a screening aid, never final
   acceptance.

## Routing (task family -> renderer -> failure test)

- **Data/process explainers (evidence films):** SVG/Canvas/Remotion
  or Manim; every claim checked against the report — a finished frame
  is not factual validation. Numbers from report.json only.
- **Physical phenomena (sea state, downwash):** parameterized
  explanation or calibrated solver with baked cache; check against
  reference data and units; a plausible animation is not a validated
  explanation.
- **Type/shape transitions (counters, chips, restyle):** code
  SVG/Canvas; check text bounds, adjacent frames, arbitrary-time
  seeking, loop seam.
- **3D scenes (Blender path):** grey-box -> keyframes -> animatic ->
  full render; a still is insufficient — operate the scene, vary the
  camera, check intersections.

## Production rules

- Grey-box -> keyframes -> animatic -> full render. Never brief ->
  final render.
- Parallel shots need shared timing interfaces (one clock, one easing
  vocabulary) before they are built separately.
- Record separately: human prompts, internal passes, time to accepted
  result. "One-shot" is not an effort unit.
- Prepared assets (fonts, textures, templates) are inputs with
  provenance; a tool licence does not replace asset terms.
- Name the acceptance target first: styling vs physical correctness.

## Where it plugs in

- Stage 1 = storyboard + dry-run final frame.
- Stage 2 = NEW motion-sample render for restyle/explode/counter
  shots + neighbouring-frame strip + seek-determinism check.
- Stage 3 = contract.validate + corrector gates + whipster.
- Cost record (prompts, passes, wall time) joins the run report.

Source: athemeroy/awesome-claude-5-5-videos docs/visual-effects-fit.md,
docs/workflow-analysis.md, docs/production-brief.md (CC-BY-4.0).
