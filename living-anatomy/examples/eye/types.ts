// Shared contract for every module. Changing anything here requires updating SPEC.md
// and every consumer. Builders: treat this file as read-only.
import type { Object3D } from 'three';

export type ViewMode = 'portrait' | 'cutaway';
export type IrisColor = 'brown' | 'hazel' | 'green' | 'blue' | 'grey';
export type Drug = 'none' | 'atropine' | 'phenylephrine' | 'pilocarpine' | 'opioid';
export type LensType = 'single' | 'bifocal' | 'progressive';
export type Regime = 'scotopic' | 'mesopic' | 'photopic';
export type PerceivedSource = 'chart' | 'webcam';
export type SimAction =
  | 'flash' // camera flash: red-eye, reflex blink, pupil transient, afterimage, bleach
  | 'airPuff' // corneal reflex blink
  | 'blink' // voluntary blink
  | 'lookAround' // force a burst of wandering saccades
  | 'bleach' // stare at a bright light: bleach ~90% of pigment (start of a dark-adaptation experiment)
  | 'resetAdaptation'; // snap adaptation to steady state for current light

/** Everything the user controls. Owned by main.ts; UI (and tour) mutate it. */
export interface Params {
  // Light
  logLux: number; // log10 illuminance at the eye (lux), range -4..5
  autoLightFromCamera: boolean; // when true and camera running, logLux follows TrackingInput.cameraLogLux
  adaptationSpeed: number; // multiplier for slow photopigment adaptation only: 1 | 10 | 60
  // Focus & refraction (spectacle-plane convention, minus-cylinder form)
  objectDistance: number; // metres, 0.1..1000 (>=1000 means optical infinity)
  sphere: number; // eye refractive error, D, -10..+8 (negative = myopia)
  cylinder: number; // D, -4..0
  axis: number; // degrees 0..180
  age: number; // years 5..85
  // Glasses
  glassesOn: boolean;
  glassesSphere: number; // D
  glassesCylinder: number; // D (<=0)
  glassesAxis: number; // degrees
  glassesAdd: number; // reading addition, D 0..3.5 (bifocal/progressive only)
  lensType: LensType;
  // Body state
  arousal: number; // 0 drowsy .. 0.5 neutral .. 1 alert/excited
  drug: Drug;
  irisColor: IrisColor;
  // Motion
  fixationalGain: number; // 1..10 visual exaggeration of drift + microsaccades
  timeScale: number; // 0.05..1 global slow motion (applies to everything)
  wander: boolean; // allow autonomous looking-around when no pointer/face input
  // View
  viewMode: ViewMode;
  showLabels: boolean;
  perceivedSource: PerceivedSource;
  mirrorBlinks: boolean; // eye blinks when the tracked user blinks
  cameraEnabled: boolean; // user has asked for the webcam
}

/** A point in "viewer space": metres, three.js world axes. Origin = centre of the
 * displayed eye (screen centre), +X = screen right, +Y = up, +Z = out of the screen
 * toward the user. The user normally sits around z = 0.5..0.7. */
export interface Vec3 {
  x: number;
  y: number;
  z: number;
}

export type TrackingStatus =
  | 'off'
  | 'loading'
  | 'running'
  | 'no-face'
  | 'denied'
  | 'error'
  | 'unsupported';

export interface TrackedFace {
  position: Vec3; // midpoint between the user's eyes
  leftEye: Vec3; // user's left eye
  rightEye: Vec3; // user's right eye
  mouth: Vec3;
  blink: number; // 0..1, user's eye closure (max of both eyes)
  approachSpeed: number; // m/s, positive = moving toward the screen
}

/** Written only by the Tracker. */
export interface TrackingInput {
  status: TrackingStatus;
  message: string; // human-readable status / error text
  face: TrackedFace | null;
  pointer: Vec3 | null; // mouse/touch target on a plane at z = 0.6; null if no pointer yet
  pointerIdleSec: number; // seconds since the pointer last moved
  cameraLogLux: number | null; // rough ambient estimate from webcam frames
  video: HTMLVideoElement | null; // live webcam element when running
}

export interface SaccadeInfo {
  amplitudeDeg: number;
  durationMs: number;
  peakVelocityDegS: number;
}

export type GazeMode = 'fixating' | 'saccade' | 'pursuit' | 'wander';

export interface GazeState {
  yaw: number; // rad, + = eye looks toward +X (screen right)
  pitch: number; // rad, + = looks up
  targetYaw: number;
  targetPitch: number;
  mode: GazeMode;
  fixationLabel: string; // e.g. "your left eye", "cursor", "wandering"
  lastSaccade: SaccadeInfo | null;
  saccadeCount: number;
  microsaccadeCount: number;
  convergenceYaw: number; // rad, nasal rotation from the near triad (already included in yaw)
}

export interface LidState {
  upper: number; // 0 = fully open .. 1 = closed (blink/squint/droop combined)
  lower: number; // 0 = rest .. 1 = raised fully (squint)
  squint: number; // 0..1 sustained narrowing from bright light
  blinking: boolean;
  blinkCount: number;
  blinkRatePerMin: number; // rolling estimate over the last 60 s of sim time
  lastBlinkKind: 'spontaneous' | 'reflex' | 'voluntary' | 'mirror' | null;
}

export interface AdaptationState {
  coneBleach: number; // 0..1 fraction of cone pigment bleached
  rodBleach: number; // 0..1 fraction of rhodopsin bleached
  logConeThreshold: number; // log10 cd/m2
  logRodThreshold: number; // log10 cd/m2
  logThreshold: number; // min of the two
  limitedBy: 'cones' | 'rods';
  adaptedLogLum: number; // log10 cd/m2 the visual system is currently adapted to (logThreshold + 1.7)
  clock: number; // seconds of adaptation time since start (scaled by adaptationSpeed)
  timeInDark: number; // adaptation-time seconds since light last dropped by > 2 log units (0 if not in a dark phase)
}

export interface OpticsState {
  accommodationAmplitude: number; // D available (age, drugs)
  accommodationDemand: number; // D the eye would need
  accommodation: number; // D currently exerted
  residualSphere: number; // D refractive error left after glasses, at the cornea
  residualCylinder: number; // D (<=0)
  residualAxis: number; // degrees
  defocus: number; // D spherical equivalent at the retina (+ = image behind retina)
  defocusMeridians: [number, number]; // D along residualAxis and along residualAxis+90
  blurArcmin: number; // effective blur-circle diameter (least confusion)
  blurArcminMeridians: [number, number]; // blur extent along the two meridians
  logMAR: number;
  snellen: string; // e.g. "20/40"
  axialLength: number; // mm, cornea to retina
  lensPower: number; // D, crystalline lens incl. accommodation
  totalPower: number; // D, whole eye
  glassesEffectivePower: number; // D spherical equivalent at cornea actually in use (0 if no glasses)
  usingNearSegment: boolean; // bifocal/progressive add in use this frame
  farPoint: number; // m (Infinity if none)
  nearPoint: number; // m (Infinity if nothing can be focused)
}

/** Written only by Simulation; everything else reads it. */
export interface EyeState {
  time: number; // simulated seconds (scaled by timeScale)
  logLux: number; // effective illuminance (after auto-from-camera), log10 lux
  sceneLuminance: number; // cd/m2 (grey world, reflectance 0.18)
  pupilDiameter: number; // mm, actual
  pupilTarget: number; // mm, steady-state target incl. modifiers
  pupilReactive: boolean; // false under atropine
  retinalIlluminance: number; // photopic trolands = L * pupil area
  regime: Regime;
  mesopicFactor: number; // 0 fully scotopic .. 1 fully photopic
  glare: number; // 0..1 transient dazzle after a sudden brightness increase
  afterimage: number; // 0..1 afterimage strength after a flash
  adaptation: AdaptationState;
  optics: OpticsState;
  gaze: GazeState;
  lids: LidState;
  redEye: number; // 0..1 retinal retro-reflection visible this frame (flash)
  flash: number; // 0..1 flash light pulse (for scene lighting / screen overlay)
}

export type AnatomyId =
  | 'cornea'
  | 'tearFilm'
  | 'limbus'
  | 'sclera'
  | 'conjunctiva'
  | 'iris'
  | 'pupil'
  | 'aqueous'
  | 'lens'
  | 'ciliary'
  | 'zonules'
  | 'vitreous'
  | 'retina'
  | 'choroid'
  | 'macula'
  | 'fovea'
  | 'opticDisc'
  | 'opticNerve'
  | 'rectusMuscles'
  | 'upperLid'
  | 'lowerLid'
  | 'lashes'
  | 'caruncle'
  | 'glasses';

export interface LabelAnchor {
  id: AnatomyId;
  object: Object3D; // label point = object's world position (+ optional local offset)
  offset?: [number, number, number]; // local-space offset in mm
  views: ViewMode[]; // which view modes show this label
}
