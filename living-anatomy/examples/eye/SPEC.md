# Human Eye — interactive educational visualiser (build spec)

A three.js + Vite + TypeScript web app showing a **highly detailed, biologically realistic human eye**
that lives: it drifts, saccades, blinks, follows the user via webcam face tracking, and adapts to light.
It is **educational**: every effect has live numbers with units, labelled anatomy, a cutaway, charts,
an optics ray diagram, a "what the eye sees" view, and a guided tour. It also teaches **how eyeglasses work**.

Run: `npm run dev` (localhost is a secure context, required for the webcam). Build: `npm run build`.

## Hard conventions (tsconfig is strict-ish)
- `verbatimModuleSyntax`: type-only imports MUST use `import type`.
- `erasableSyntaxOnly`: **no `enum`, no `namespace`, no constructor parameter properties** (`constructor(private x)`), use string unions + plain fields.
- `noUnusedLocals` / `noUnusedParameters`: prefix intentionally unused params with `_`.
- No new npm dependencies without need. Available: `three` (0.186, use `three/addons/...` for OrbitControls, RoomEnvironment, etc.), `@mediapipe/tasks-vision` 1.0.1.
- Shared, read-only contract files: `src/types.ts`, `src/anatomy.ts`, `SPEC.md`. `src/sim/optics.ts` is shared maths (owned by the sim builder; keep its exported signatures).
- 3D units are **millimetres** in the eye/face scene. Viewer-space (tracking, gaze targets) is **metres** (see `Vec3` in types.ts).
- Eye looks along +Z toward the camera. It is the subject's RIGHT eye: **nasal = +X, temporal = −X**.
- Gaze: `yaw` + = looks toward +X, `pitch` + = looks up. Apply as `pivot.rotation.set(-pitch, yaw, 0, 'YXZ')`
  (three.js: rotation about +Y by +yaw turns +Z toward +X; rotation about +X by −pitch turns +Z toward +Y).
- Every per-frame `update()` must be allocation-light (reuse vectors/colors). Target 60 fps on a laptop iGPU.
- Visual QA: `node scripts/shot.mjs --help` (written by the contracts stage) renders the app headless and saves PNGs.
- Debug hook: `window.__eye = { params, state(), setParams(patch), trigger(action), stage, eye, face }` (in `src/debug.ts`).

## File ownership (each builder edits ONLY its files; fix tsc errors only in files you own)
| Owner | Files |
|---|---|
| contracts (stage 0) | `index.html`, `src/main.ts`, `src/params.ts`, `src/debug.ts`, `scripts/shot.mjs`, initial stubs everywhere |
| sim | `src/sim/**` |
| eye-surface | `src/eye/EyeModel.ts`, `src/eye/iris.ts`, `src/eye/sclera.ts`, `src/eye/cornea.ts`, `src/eye/textures/**` |
| eye-interior | `src/eye/interior.ts`, `src/eye/cutaway.ts` |
| face-stage | `src/scene/**` (Stage, FaceRig, Glasses, lighting, skin) |
| panels | `src/panels/**` |
| tracking | `src/tracking/**` |
| ui | `src/ui/**`, `src/content/**`, `src/style.css` |
| integrator (later) | anything, to make it all work together |

## Module interfaces (exact exports; stubs implement these first)

```ts
// src/params.ts
export function defaultParams(): Params;
export const LIGHT_PRESETS: { id: string; label: string; logLux: number; note: string }[];
// starlight -3, quarter moon -1.5?, full moon -0.7 (0.2 lx), street light 1, candle at 1 m 1 (10 lx), living room 2 (100 lx),
// office 2.7 (500 lx), overcast day 4 (10 000 lx), direct sunlight 5 (100 000 lx)
export const VISION_PRESETS: { id: string; label: string; patch: Partial<Params>; note: string }[];
// normal, myopia −3, high myopia −8, hyperopia +2.5, astigmatism −0.5/−2.0×180, presbyopia (age 60), presbyopic myope

// src/sim/Simulation.ts
export class Simulation {
  constructor(params: Params);
  readonly state: EyeState;
  update(dtReal: number, params: Params, input: TrackingInput): EyeState; // dtReal seconds, clamp to 0.1
  trigger(action: SimAction): void;
}

// src/eye/EyeModel.ts   (eye-surface builder; composes interior.ts + cutaway.ts)
export class EyeModel {
  constructor(opts: { renderer: THREE.WebGLRenderer });
  readonly root: THREE.Group;           // globe centred at origin, mm; rotated by FaceRig.eyePivot
  update(state: EyeState, params: Params, dt: number): void;
  setCutaway(amount: number): void;     // 0 intact .. 1 fully sectioned (animated by caller)
  getLabelAnchors(): LabelAnchor[];
}
// src/eye/interior.ts  (eye-interior builder)
export class EyeInterior {
  constructor();
  readonly root: THREE.Group;           // lens, ciliary body, zonules, vitreous, retina, choroid, optic nerve, muscles
  update(state: EyeState, params: Params, dt: number): void; // lens shape from accommodation, axial length
  getLabelAnchors(): LabelAnchor[];
}
// src/eye/cutaway.ts   (eye-interior builder)
export const CUT_PLANE: THREE.Plane;    // shared world-space clipping plane used by ALL eye materials (clippingPlanes: [CUT_PLANE])
export function setCutawayAmount(amount: number): void; // 0 = plane far away (nothing clipped) .. 1 = through the eye centre
export function updateCutPlaneFrame(eyeRootMatrixWorld: THREE.Matrix4): void; // keeps the section plane fixed in EYE space
// The section is the classic HORIZONTAL section: removes everything above the eye's local y = 0 plane (as the eye rotates,
// the plane rotates with it). EyeModel.update calls updateCutPlaneFrame(root.matrixWorld) every frame.
export function makeSectionMaterial(color: THREE.ColorRepresentation): THREE.Material; // flat back-face "cut surface" look

// src/scene/Stage.ts
export class Stage {
  constructor(container: HTMLElement);
  readonly renderer: THREE.WebGLRenderer; readonly scene: THREE.Scene; readonly camera: THREE.PerspectiveCamera;
  update(state: EyeState, params: Params, dt: number): void; // lights from lux/flash, view-mode camera transitions, controls
  render(): void;
  resize(): void;
  readonly cutawayAmount: number;       // animated 0..1 following params.viewMode
}
// src/scene/FaceRig.ts
export class FaceRig {
  constructor();
  readonly root: THREE.Group;           // periocular skin, lids, lashes, brow hint, caruncle, tear meniscus
  readonly eyePivot: THREE.Group;       // EyeModel.root is added here; rotated from state.gaze
  update(state: EyeState, params: Params, dt: number, cutawayAmount: number): void;
  getLabelAnchors(): LabelAnchor[];
}
// src/scene/Glasses.ts
export class Glasses {
  constructor();
  readonly root: THREE.Group;           // added to FaceRig.root; lens plane at SPECTACLE_Z
  update(state: EyeState, params: Params, dt: number): void; // slide on/off, lens profile from power
  getLabelAnchors(): LabelAnchor[];
}

// src/tracking/Tracker.ts
export class Tracker {
  constructor(opts: { pointerTarget: HTMLElement });
  readonly input: TrackingInput;
  enableCamera(): Promise<void>;        // never throws; sets input.status/message
  disableCamera(): void;
  update(nowMs: number): void;          // detection ≤ 30 Hz, smoothing, derived values
}

// src/panels/*.ts — each panel appends its own canvas into the given container and handles resize
export class OpticsDiagram   { constructor(container: HTMLElement); update(state: EyeState, params: Params): void; }
export class PerceivedView   { constructor(container: HTMLElement); update(state: EyeState, params: Params, video: HTMLVideoElement | null): void; }
export class PupilChart      { constructor(container: HTMLElement); update(state: EyeState): void; }   // last 20 s
export class AdaptationChart { constructor(container: HTMLElement); update(state: EyeState): void; }   // log threshold vs adaptation time

// src/ui/UI.ts
export interface UIHandlers {
  onParamsChange(patch: Partial<Params>): void; // main applies Object.assign(params, patch)
  onAction(action: SimAction): void;
  onCameraToggle(on: boolean): void;
}
export interface PanelSlots { optics: HTMLElement; perceived: HTMLElement; pupilChart: HTMLElement; adaptationChart: HTMLElement; cameraPreview: HTMLElement; }
export class UI {
  constructor(root: HTMLElement, params: Params, handlers: UIHandlers);
  readonly slots: PanelSlots;
  readonly viewport: HTMLElement;       // element the Stage renders into (fills the free area)
  update(state: EyeState, params: Params, tracking: TrackingInput): void; // throttle DOM writes (~10 Hz); sync controls to params changed elsewhere (tour, auto light)
}
// src/ui/LabelOverlay.ts
export class LabelOverlay {
  constructor(layer: HTMLElement, camera: THREE.Camera);
  update(anchors: LabelAnchor[], params: Params, state: EyeState): void;
}
```

`main.ts` loop: `tracker.update → (auto light) → sim.update → face.update → eye.update → glasses.update → stage.update → eye.setCutaway(stage.cutawayAmount) → stage.render → labels.update → panels.update (~30 Hz) → ui.update`.

## Axial length (myopia/hyperopia are shown as a longer/shorter globe)
`axialStretch = state.optics.axialLength / 24.297` (≈0.83..1.17). Both `EyeModel.root` and `EyeInterior.root` contain two
child groups: `anterior` (everything with z ≥ 0) and `posterior` (z < 0). Each update sets `posterior.scale.z = axialStretch`.
Therefore the sclera (and choroid/retina/vitreous shells) are built as two hemispheres meeting seamlessly at z = 0.
`EyeModel` owns the outer sclera + cornea + iris + limbus + conjunctiva; `EyeInterior` owns everything inside
(its root is added into EyeModel.root by EyeModel). Both use `CUT_PLANE` on every material and section materials for caps.

## Physiology model (sim builder implements; reviewers check against this)

Light: `sceneLuminance L = 10^logLux × 0.18 / π` (cd/m²). Retinal illuminance `T = L × π(D/2)²` trolands.
Regime (CIE 191 mesopic range): scotopic L < 0.005, photopic L > 5, mesopic between; `mesopicFactor` = linear in log L over that range.

**Pupil steady state — Watson & Yellott (2012) unified formula**, field a = 2827 deg² (60° diameter), binocular (M(e)=1):
`F = L·a`; `D_SD = 7.75 − 5.75·[(F/846)^0.41 / ((F/846)^0.41 + 2)]`; age: `D = D_SD + (age − 28.58)·(0.02132 − 0.009562·D_SD)`.
Modifiers: arousal `+(arousal−0.5)·1.6 mm`; near-reflex miosis `−0.2 mm per D accommodation (max −1)`; flash transient
(drive impulse decaying τ≈3 s, up to −3 mm); drugs: atropine → fixed ~8 mm (non-reactive, cycloplegia); phenylephrine →
max(D+2.5, 7) with light reflex amplitude ×0.3; pilocarpine → ~1.7 mm (accommodative spasm, see optics.ts); opioid →
~1.8 mm, reflex ×0.3. Clamp [1.5, 9 − 0.04·age].
Dynamics: pure delay (latency) 0.22 s on the light drive; asymmetric first-order: constriction τ = 0.3 s, dilation τ = 1.5 s
plus a slow tail (τ≈6 s, ~20% of the step). Hippus: band-limited noise 0.1–1 Hz, ±~0.1–0.15 mm (larger when drowsy,
arousal < 0.3 adds slow 'fatigue waves' ±0.4 mm). Pupil diameter trace must visibly show latency + fast constriction + slow redilation.

**Adaptation** (drives the "what the eye sees" tone mapping and the dark-adaptation chart). Pigment bleaching (Rushton):
`dB/dt = (T/I0)(1−B)/τ − B/τ` with cones τ = 120 s, rods τ = 400 s, I0 = 10^4.3 td for both; dt for this is multiplied by
`params.adaptationSpeed`. Fast neural adaptation tracks log L with τ_up = 0.3 s, τ_down = 3 s (real time) → `Ln`.
Thresholds (log10 cd/m²): cones `logTc = −2.8 + log10(1 + Ln/0.079) + 3.0·Bc`; rods `logTr = −6.0 + log10(1 + Ln/7e−6) + 20·Br`
(this reproduces the classic curve: cone plateau by ~7–10 min, rod–cone break ~10–12 min, rods reach ≈ −5.8 by ~30–40 min).
`logThreshold = min`, `limitedBy`, `adaptedLogLum = logThreshold + 1.7` (Weber ≈ 2%). `timeInDark` starts when L drops by >2 log units.
`glare`: rises when current log L exceeds adaptedLogLum by >1.5 (saturating), decays as adaptation catches up.
Action `bleach` sets Bc = Br = 0.9. Action `flash`: bleach impulse +0.25 cones/+0.35 rods, `afterimage` = 1 decaying τ≈4 s.

**Optics**: use `src/sim/optics.ts` (`computeOptics`, `accommodationDemand`, `accommodationRange`). Accommodation dynamics:
latency 0.35 s, first-order τ 0.25 s, max slew 10 D/s, clamp to range. Near triad: convergence — adds nasal yaw
`atan(0.032 / objectDistance)` (half IPD 32 mm) when objectDistance < 5 m, and the miosis above.

**Gaze** (all angles in state are radians):
- Target selection priority: tracked face (fixations cycle among the user's eyes ~70% and mouth ~20%, nose/elsewhere 10%,
  dwell 0.3–1.2 s, like real face scanning) → pointer (if moved in the last 4 s) → wander (if `params.wander`; random
  targets within ±25° yaw / ±15° pitch, dwell 0.6–2.5 s, returning to centre often) → straight ahead.
- Target direction from a viewer-space point P: `yaw = atan2(P.x, P.z)`, `pitch = atan2(P.y, hypot(P.x, P.z))`.
- Saccades when target error > 1.5°: main sequence duration `2.2 ms/° × A + 21 ms`, peak velocity `≈ 500·(1−e^(−A/14))` °/s,
  velocity profile asymmetric (peak at ~40% of duration; minimum-jerk-like). Refractory ≥ 150 ms between saccades.
- Smooth pursuit when target angular speed < 30°/s: gain 0.9, with catch-up saccades when error > 1.5°.
- Fixational eye movements (always, scaled by `fixationalGain` for display): drift as a random walk ~0.3°/s (band-limited),
  microsaccades at 1–2 Hz, amplitude 0.1–0.6°, direction biased to correct drift error. Tremor not rendered (sub-pixel).
- Limits: yaw ±40°, pitch +30°/−35°. Bell's phenomenon: during lid closure the eye rotates up ~10–15° and slightly
  temporally, returning on opening.

**Blinks** (lid values 0 open..1 closed): spontaneous 15–20/min (inter-blink interval ~ gamma-distributed, mean 3.5 s,
min 0.8 s); fewer when objectDistance < 0.6 m (reading, ~×0.5) and when arousal is high, more when drowsy.
Kinematics: close 80–100 ms (fast, ease-in), full closure hold ~40 ms, open 150–250 ms (slower, ease-out). ~5% incomplete blinks.
Reflex blink (latency ~50 ms air puff, ~100 ms flash / sudden +2 log step, menace: `face.approachSpeed > 0.6 m/s`);
sometimes doubled. Mirror mode: `face.blink > 0.6` triggers a blink (latency 150 ms). Squint: sustained squint 0→~0.35 as
log lux goes 4→5 and with glare; lower lid rises with squint. Drowsiness (arousal < 0.3): slow blinks and upper-lid droop ~0.25.
Lids also follow vertical gaze (upper lid lowers with downgaze ~1:1 pitch; handled in FaceRig from gaze.pitch) — sim doesn't.

**Red eye**: on `flash`, `redEye = clamp((pupil − 2)/5)` at the flash instant (pupil is still large during the 0.22 s latency);
`flash` pulse 1 → 0 over ~120 ms. Educational point: pre-flash constricts the pupil to reduce red-eye.

## Visual realism requirements (the user explicitly asked: "highly detailed and biologically realistic")
- **Iris** (procedural shader, no external textures): radial stroma fibres with wavy trabeculae, **Fuchs' crypts**, a raised
  **collarette** (~1/3 of the way from pupil to root) separating pupillary and ciliary zones with different colours, circumferential
  **contraction furrows** in the ciliary zone, **pupillary ruff** (dark brown-black frill of iris pigment epithelium at the margin),
  dark **limbal ring**, subtle **Brushfield-like/freckle nevi** optional, depth via parallax/normal perturbation. Colours by melanin:
  brown (dense stroma melanin), hazel (brown collarette → green-gold periphery), green (yellow lipochrome over Tyndall blue), blue
  (Tyndall scattering, low melanin, visible white fibres), grey. The iris pattern must physically compress/expand with pupil size
  (fibres straighten when dilated, bunch/fold when constricted) — not a scaled texture. Pupil may be very slightly nasal-inferior of centre.
- **Cornea**: separate transparent dome over the iris (MeshPhysicalMaterial transmission/ior 1.376 or custom), strong sharp specular
  catchlight reflection of the environment/light (tear film), slight refraction/magnification of the iris seen through it, limbus
  transition blurred (grey-blue translucent ring). Arcus senilis at age ≥ 60 (faint white-grey ring inside the limbus).
- **Sclera**: not pure white — slightly bluish-white in youth, yellowish with age; subsurface-looking, with **conjunctival blood
  vessels** (branching, wavy, thicker toward the canthi, thinner toward the limbus), a faint pinguecula hint nasally optional,
  wet glossy conjunctiva with soft highlights. Episcleral vessels visible under the conjunctiva.
- **Lids & surround**: skin with pores/fine wrinkles (normal perturbation), lid margin with **grey line**, **meibomian gland orifices**,
  **tear meniscus** (thin wet strip along the lower lid), **lashes** (upper ~100–150 curved in 2–3 rows, longer centrally; lower
  ~50–75 shorter), **caruncle** and **plica semilunaris** at the nasal (+X) canthus, upper lid crease, lids casting soft shadows
  on the globe (ambient occlusion at the lid margin is essential for realism), upper lid covering 1–2 mm of the upper iris.
- **Interior (cutaway)**: accurate layered wall (sclera, choroid with vascular red-brown, retina pinkish with RPE dark line), fundus
  with **optic disc** (yellow-pink with cup), **retinal arteries/veins** radiating from the disc in arcades around the macula,
  darker **macula** with **foveal pit**, lens as a biconvex body with capsule + nucleus/cortex shading and age yellowing,
  ciliary body with ciliary processes and zonule fibres, iris root, anterior chamber angle/trabecular meshwork hint, clear vitreous,
  extraocular muscle stubs (4 recti) and the optic nerve with its sheath leaving nasally. Cut surfaces must look like tissue
  (section colours), not hollow shells.
- **Motion** must never be static: fixational drift/microsaccades, hippus, periodic blinks, face scanning or wandering.
- Lighting: PMREM environment (RoomEnvironment) for reflections, a key light providing the corneal catchlight, soft fill;
  ACES filmic tone mapping; exposure reacts to lux in a compressed way so starlight is dim and blue-ish but still readable,
  and sunlight is bright and warm. Flash: brief white pulse from the camera position.

## UI / layout
Full-window app. Left: collapsible control panel (Light, Focus & Vision, Glasses, Body & Drugs, Eye Movement, View, Camera,
Actions). Right: readouts + panels (Pupil trace, Dark-adaptation chart, Optics ray diagram, "What the eye sees"). Centre: the 3D
viewport. Top bar: title, view-mode toggle (Portrait / Cutaway), "Enable camera" button with status, Tour button.
Every control has a short (i) explanation. A "Learn" card at the bottom shows context-sensitive explanations when a control is
changed or a label is clicked. A guided **Tour** (~10 steps: anatomy, pupil light reflex, dark adaptation, photopic/scotopic &
Purkinje, accommodation & near triad, myopia & minus lenses, hyperopia & plus lenses, astigmatism & cylinders, presbyopia &
bifocals/progressives, eye movements, blinks & reflexes, red-eye) sets params and explains. Must work at 1280×720 and degrade
to a stacked/drawer layout on narrow screens. Dark, clinical/scientific aesthetic; readable typography; units everywhere.
