# The hand-written contract

Write these yourself before launching the workflow. `examples/eye/` shows every item filled in for the eye.

## 1. `src/types.ts`: the shared vocabulary
- **`Params`**: everything the user controls, with units and ranges in comments. Main owns the object; UI and tour mutate it. Include the "meta" knobs:
  - `timeScale`: global slow motion, so fast events (saccades, valve snaps, action potentials) can be watched.
  - An accelerator for slow processes only (dark adaptation, training effects, acclimatisation), so a 30-minute process plays in 30 s.
  - `viewMode` (e.g. portrait/cutaway), `showLabels`.
  - An exaggeration gain for sub-pixel phenomena (fixational eye movements, tremor), clearly labelled as exaggeration.
- **Sensor input** (e.g. `TrackingInput`): a status union (`off | loading | running | no-face | denied | error | unsupported`), a human message, the tracked data in a defined **viewer space** (metres; three.js axes; origin at the displayed organ; +Z toward the user), pointer fallback plus idle time, and raw media elements for previews.
- **`State`**: everything the sim writes, grouped (e.g. light/adaptation/optics/gaze/lids). Include the derived numbers the UI shows (with units in comments) and the "event" fields the 3D layer needs (flash pulse, red-eye intensity, blink count).
- **`Action`** union: one-shot triggers (flash, air puff, bleach, defibrillate, cough…).
- **`AnatomyId`** union + `LabelAnchor { id, object: Object3D, offset?, views: ViewMode[] }`. The label overlay projects anchors; the glossary is keyed by id.

## 2. `src/anatomy.ts`: dimensions
- Real dimensions in **millimetres** (cite the schematic model or reference). Derived values are computed, not hand-typed (e.g. where the corneal sphere meets the sclera).
- **Orientation**: which side (the subject's right eye → nasal = +X when facing the viewer), which axis is anterior, where the pivot / centre of rotation is. For thoracic and abdominal organs, use anatomical position seen from the front: the **patient's left is the viewer's right (+X)**, +Y superior, +Z anterior (toward the viewer). Give the organ's own long axis relative to that (the heart's apex points left, anterior and inferior, ~45° off the midline).
- Clearances for parts owned by different builders (the lid shell radius must clear the corneal apex at every gaze; spectacle plane = apex + vertex distance).
- A default camera distance.

## 3. Core maths file (the intervention / function)
The equations the sim, the diagram panel and the UI all share: refraction and glasses for the eye; pressure–volume/elastance for the heart; compliance/resistance for lungs; the cochlear place–frequency map (Greenwood) for the ear. Write it, then **test it in node** with textbook cases, e.g. "−3.5 D myope, 4 mm pupil → ~20/200; with vertex-compensated glasses → 20/20". Builders then code against a working implementation, not a stub.

## 4. `SPEC.md`: sections
1. Purpose, plus how to run it (localhost for camera/mic).
2. **Hard conventions**:
   - tsconfig consequences: `import type`; no enums, namespaces or parameter properties; no unused locals.
   - Units: mm in the 3D scene, m in viewer space.
   - Axes, and the exact rotation convention (e.g. `pivot.rotation.set(-pitch, yaw, 0, 'YXZ')`; verify the signs yourself).
   - Allocation-light updates and the fps target.
   - The debug hook `window.__app = { params, state(), setParams(patch), trigger(action), frames(), stage, … }`. `frames()` is required: `shot.mjs` and `gpu-perf.mjs` wait on it.
   - The `scripts/shot.mjs` usage.
3. **File-ownership table**: one row per builder, disjoint globs, plus "integrator (later): anything".
4. **Module interfaces** as exact TypeScript signatures: the Simulation class (`update(dtReal, params, input)`, `trigger`); the 3D classes (`root`, `update(state, params, dt)`, `getLabelAnchors()`); Stage (renderer/scene/camera, `cutawayAmount`); the sensor class (`enableCamera()` never throws); panels (constructed with a container, append their own canvas, handle resize); UI (`slots`, `viewport`, `update` throttled, syncs controls to params changed elsewhere); LabelOverlay.
5. **Main loop order**, e.g. `sensors → sim → organ 3D → surroundings → stage → render → labels → panels (~30 Hz) → UI`, with each module call wrapped so one throwing module doesn't kill the loop.
   - **Sim timing**: the loop clamps the real dt (0.1 s), and headless QA runs at 2–5 fps. So fast or stiff dynamics must **sub-step inside `Simulation.update`** with a fixed internal step. Cardiac elastance/Windkessel ODEs need ~1 ms steps at high heart rates; a neuron's Hodgkin–Huxley model needs ~0.01–0.025 ms. The eye's first-order dynamics were fine at frame dt.
   - **Fast signals** (ECG, action potentials, audio-driven waves): the sim keeps a **ring buffer** sampled at the internal step (e.g. 500 Hz–1 kHz), and panels draw from it. Panels at ~30 Hz sampling the current value would alias an ~80 ms QRS or a 1 ms spike.
6. **Shared deformation / section patterns** (the places where two builders touch the same geometry):
   - *Rigid-ish shape change* (axial myopia lengthens the globe): split the geometry into groups at a seam and scale only one group (`posterior.scale.z = k`) rather than having two builders patch the same shader. Both the surface builder and the interior builder follow the same split.
   - *Continuous deformation* (a beating heart's longitudinal shortening, torsion, AV-plane descent and wall thickening; breathing lungs; a flexing hand): define **one shared deformation field** in a contract file owned by the sim or organ builder. It needs a pure CPU function `deform(p: Vec3, state, out: Vec3)` in organ-local mm, plus a matching GLSL chunk (a string export) injected via `onBeforeCompile`, driven by a few uniforms. Surfaces use the shader version. Attachments that must ride on the tissue (valves, chordae, coronaries, pacing leads, labels) use the CPU version on their anchor points. Spell out the field's parameters in the SPEC so the surface and interior builders deform identically.
   - *Cutaway*: one shared `CUT_PLANE`, owned by the interior builder, used by **every** material. Keep it fixed in the organ's own frame (`updateCutPlaneFrame(root.matrixWorld)`) so the section stays anatomical while the organ moves. Provide `makeSectionMaterial(color)` so cut faces look like solid tissue.
   - *Whole-organ nesting*: which class adds which root to which (e.g. EyeModel adds EyeInterior.root; FaceRig.eyePivot holds EyeModel.root; the glasses hang off the face root).
7. **Physiology model** with formulas, constants, time constants and citations (see `physiology.md`). State which knob scales which process.
8. **Visual realism requirements**: named structures, layer order, colours, counts, surface qualities, what must deform with state, and "never static". This paragraph is what builder prompts point at.
9. **UI/layout**: panel sections, readouts with units, the function-view and chart cards, top bar (view toggle, sensor enable with status, tour), learn card, tour steps, responsive behaviour, aesthetic.

## What stays out of the contract
Implementation choices inside one owner's files: shader technique, texture resolution, UI framework (plain DOM is fine). Over-specifying these makes builder prompts long without making the parts fit together better.
