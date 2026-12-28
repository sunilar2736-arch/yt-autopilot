// Refraction maths shared by the simulation and the optics diagram.
// Conventions: vergences in dioptres, distances in metres unless noted. Refractive
// errors are expressed as the correcting power at the CORNEA in minus-cylinder form
// (sphere, cylinder <= 0, axis in degrees). Defocus sign: + = image behind retina.
import type { OpticsState, Params } from '../types';

/** Two-thin-lens schematic eye (Gullstrand-like; total ~58.6 D). */
export const EYE_OPTICS = {
  n: 1.336, // aqueous / vitreous refractive index
  corneaPower: 43.0, // D, cornea as a thin lens at the corneal apex
  lensBasePower: 19.0, // D, relaxed crystalline lens as a thin lens
  lensOffset: 0.0056, // m, corneal apex -> principal plane of the lens
  vertexDistance: 0.012, // m, spectacle lens -> corneal apex
  wavelength: 555e-9, // m, photopic peak
} as const;

const RAD_TO_ARCMIN = (180 / Math.PI) * 60; // 3437.75

export interface PowerVector {
  M: number;
  J0: number;
  J45: number;
}

export interface SpheroCyl {
  sphere: number;
  cylinder: number; // <= 0
  axis: number; // 0..180
}

export function toPowerVector(s: SpheroCyl): PowerVector {
  const a = (2 * s.axis * Math.PI) / 180;
  return {
    M: s.sphere + s.cylinder / 2,
    J0: (-s.cylinder / 2) * Math.cos(a),
    J45: (-s.cylinder / 2) * Math.sin(a),
  };
}

export function fromPowerVector(p: PowerVector): SpheroCyl {
  const cyl = -2 * Math.hypot(p.J0, p.J45);
  let axis = cyl === 0 ? 180 : ((0.5 * Math.atan2(p.J45, p.J0) * 180) / Math.PI + 180) % 180;
  if (axis === 0) axis = 180;
  return { sphere: p.M - cyl / 2, cylinder: cyl, axis };
}

/** Power a spectacle lens has when referred to the corneal plane. */
export function effectiveAtCornea(spectaclePower: number, vertex = EYE_OPTICS.vertexDistance): number {
  return spectaclePower / (1 - vertex * spectaclePower);
}

/** Spectacle power needed to have `cornealPower` at the cornea (inverse of effectiveAtCornea). */
export function spectacleFor(cornealPower: number, vertex = EYE_OPTICS.vertexDistance): number {
  return cornealPower / (1 + vertex * cornealPower);
}

function effectiveSpheroCyl(s: SpheroCyl): SpheroCyl {
  const m1 = effectiveAtCornea(s.sphere);
  const m2 = effectiveAtCornea(s.sphere + s.cylinder);
  return { sphere: m1, cylinder: m2 - m1, axis: s.axis };
}

/** Full spectacle prescription (vertex-compensated per principal meridian) that corrects the eye. */
export function prescribeGlasses(eye: SpheroCyl): SpheroCyl {
  const m1 = spectacleFor(eye.sphere);
  const m2 = spectacleFor(eye.sphere + eye.cylinder);
  return { sphere: m1, cylinder: m2 - m1, axis: eye.axis };
}

/** Typical reading addition for a presbyope (D) given age. */
export function typicalAdd(age: number): number {
  if (age < 42) return 0;
  return Math.min(2.5, Math.round(((age - 40) / 20) * 2.5 * 4) / 4);
}

/** Vergence (D) of light from an object at `distance` m, at the eye. 0 = optical infinity. */
export function objectVergence(distance: number): number {
  return distance >= 1000 ? 0 : -1 / distance;
}

/** Fraction of the reading add in use (0..1) for the current object distance. */
export function nearSegmentFraction(params: Params): number {
  if (!params.glassesOn || params.glassesAdd <= 0) return 0;
  const v = -objectVergence(params.objectDistance); // demand in D
  if (params.lensType === 'bifocal') return params.objectDistance < 1.0 ? 1 : 0;
  if (params.lensType === 'progressive') return Math.min(1, Math.max(0, (v - 0.5) / 2.0));
  return 0;
}

/** Accommodation range the ciliary muscle can deliver (Hofstetter mean amplitude). */
export function accommodationRange(age: number, drug: Params['drug']): { min: number; max: number } {
  const amp = Math.max(0, 18.5 - 0.3 * age);
  if (drug === 'atropine') return { min: 0, max: 0 }; // cycloplegia
  if (drug === 'pilocarpine') return { min: Math.min(1.5, amp), max: amp }; // ciliary spasm
  return { min: 0, max: amp };
}

/** Axial length (mm, cornea -> retina) of an eye whose ametropia is purely axial. */
export function axialLengthMm(sphericalEquivalent: number): number {
  const { n, corneaPower, lensBasePower, lensOffset } = EYE_OPTICS;
  const v1 = sphericalEquivalent + corneaPower; // vergence just after the cornea (reduced)
  const v1AtLens = v1 / (1 - (lensOffset / n) * v1);
  const v2 = v1AtLens + lensBasePower;
  return (lensOffset + n / v2) * 1000;
}

/**
 * Where light converges inside the eye (mm behind the corneal apex) for light arriving
 * at the cornea with vergence `vergenceAtCornea` while the lens adds `accommodation` D.
 * Returns Infinity if the light still diverges after the lens.
 */
export function imageDistanceMm(vergenceAtCornea: number, accommodation: number): number {
  const { n, corneaPower, lensBasePower, lensOffset } = EYE_OPTICS;
  const v1 = vergenceAtCornea + corneaPower;
  const v1AtLens = v1 / (1 - (lensOffset / n) * v1);
  const v2 = v1AtLens + lensBasePower + accommodation;
  if (v2 <= 0) return Infinity;
  return (lensOffset + n / v2) * 1000;
}

/** Equivalent power of the whole eye (D). */
export function totalEyePower(accommodation: number): number {
  const { n, corneaPower, lensBasePower, lensOffset } = EYE_OPTICS;
  const p2 = lensBasePower + accommodation;
  return corneaPower + p2 - (lensOffset / n) * corneaPower * p2;
}

export interface Refraction {
  residual: SpheroCyl; // eye error left uncorrected at the cornea
  residualM: number;
  glassesEffectivePower: number; // spherical equivalent at the cornea (0 if none)
  usingNearSegment: boolean;
}

/** Refractive error remaining after the glasses (if worn) for the current object distance. */
export function refraction(params: Params): Refraction {
  const eye: SpheroCyl = { sphere: params.sphere, cylinder: params.cylinder, axis: params.axis };
  if (!params.glassesOn) {
    const pv = toPowerVector(eye);
    return { residual: eye, residualM: pv.M, glassesEffectivePower: 0, usingNearSegment: false };
  }
  const addFrac = nearSegmentFraction(params);
  const glasses = effectiveSpheroCyl({
    sphere: params.glassesSphere + params.glassesAdd * addFrac,
    cylinder: params.glassesCylinder,
    axis: params.glassesAxis,
  });
  const e = toPowerVector(eye);
  const g = toPowerVector(glasses);
  const r = fromPowerVector({ M: e.M - g.M, J0: e.J0 - g.J0, J45: e.J45 - g.J45 });
  return {
    residual: r,
    residualM: e.M - g.M,
    glassesEffectivePower: g.M,
    usingNearSegment: addFrac > 0.5,
  };
}

/**
 * Object vergence as it arrives at the CORNEA (D, spherical part), for the current object distance.
 * Without glasses this is simply objectVergence(). With glasses the light from a near object is traced
 * through the spectacle lens: L = vergence at the spectacle plane, + lens power per principal meridian,
 * then transferred over the vertex distance (effectivity L/(1 − d·L)). The distance part of that trace is
 * already in refraction().residual, so only the near-object difference is returned (0 at infinity).
 * This gives "spectacle accommodation": a corrected myope accommodates less than an emmetrope at near,
 * a corrected hyperope more.
 */
export function effectiveObjectVergence(params: Params): number {
  const v = objectVergence(params.objectDistance);
  if (!params.glassesOn || v === 0) return v;
  const d = EYE_OPTICS.vertexDistance;
  const ls = objectVergence(Math.max(0.02, params.objectDistance - d)); // at the spectacle plane
  const f1 = params.glassesSphere + params.glassesAdd * nearSegmentFraction(params);
  const f2 = f1 + params.glassesCylinder;
  const dv = (f: number) => effectiveAtCornea(ls + f, d) - effectiveAtCornea(f, d);
  return (dv(f1) + dv(f2)) / 2;
}

/** Accommodation the eye would need to focus the object (D, may be negative = impossible). */
export function accommodationDemand(params: Params): number {
  return refraction(params).residualM - effectiveObjectVergence(params);
}

const SNELLEN_LINES = [10, 12.5, 16, 20, 25, 32, 40, 50, 63, 80, 100, 125, 160, 200, 250, 320, 400, 800];

export function snellenFromMAR(mar: number): string {
  const denom = 20 * mar;
  let best = SNELLEN_LINES[0];
  for (const d of SNELLEN_LINES) if (Math.abs(Math.log(d / denom)) < Math.abs(Math.log(best / denom))) best = d;
  return `20/${best}`;
}

/** A zeroed OpticsState (the per-frame path writes into an existing one instead, see computeOptics). */
export function emptyOptics(): OpticsState {
  return {
    accommodationAmplitude: 0,
    accommodationDemand: 0,
    accommodation: 0,
    residualSphere: 0,
    residualCylinder: 0,
    residualAxis: 180,
    defocus: 0,
    defocusMeridians: [0, 0],
    blurArcmin: 0,
    blurArcminMeridians: [0, 0],
    logMAR: 0,
    snellen: '20/20',
    axialLength: 24.3,
    lensPower: EYE_OPTICS.lensBasePower,
    totalPower: totalEyePower(0),
    glassesEffectivePower: 0,
    usingNearSegment: false,
    farPoint: Infinity,
    nearPoint: Infinity,
  };
}

/**
 * Complete optical state for the current frame.
 * @param accommodation D actually exerted this frame (from the simulation's dynamics)
 * @param pupilMm current pupil diameter
 * @param mesopicFactor 0 scotopic .. 1 photopic (scales neural acuity limit)
 * @param out optional state to write into (reuses its meridian tuples: no per-frame allocation)
 */
export function computeOptics(
  params: Params,
  accommodation: number,
  pupilMm: number,
  mesopicFactor: number,
  out?: OpticsState,
): OpticsState {
  const ref = refraction(params);
  const range = accommodationRange(params.age, params.drug);
  const v = effectiveObjectVergence(params);
  const demand = ref.residualM - v;
  const r = ref.residual;
  const d1 = r.sphere - v - accommodation; // meridian along residual axis
  const d2 = r.sphere + r.cylinder - v - accommodation; // perpendicular meridian
  const dse = ref.residualM - v - accommodation;
  const tol = 0.12; // D, physiological depth-of-focus tolerance
  const eff = (d: number) => Math.max(0, Math.abs(d) - tol);
  const pupilM = pupilMm / 1000;
  const b1 = pupilM * eff(d1) * RAD_TO_ARCMIN;
  const b2 = pupilM * eff(d2) * RAD_TO_ARCMIN;
  const blur = Math.sqrt((b1 * b1 + b2 * b2) / 2);

  // Neural/receptor limit: ~20/18 photopic in youth, ~20/200 fully scotopic (rods, no fovea).
  const photopicMAR = 0.9 * (1 + Math.max(0, params.age - 50) * 0.012);
  const mar0 = Math.pow(10, Math.log10(10) * (1 - mesopicFactor) + Math.log10(photopicMAR) * mesopicFactor);
  const airyArcmin = ((2.44 * EYE_OPTICS.wavelength) / pupilM) * RAD_TO_ARCMIN;
  const mar = Math.sqrt(mar0 * mar0 + (blur / 4.5) ** 2 + (airyArcmin / 4) ** 2);

  // Far point: real (in front) for a myope; for a hyperope it is VIRTUAL, behind the eye, reported as a
  // NEGATIVE distance (−1/M m); Infinity when the residual error is ~0.
  const farPoint = Math.abs(ref.residualM) > 0.01 ? -1 / ref.residualM : Infinity;
  const vNear = ref.residualM - range.max;
  const nearPoint = vNear < 0 ? -1 / vNear : Infinity;
  // Axial length: myopia/hyperopia are axial, but astigmatism is corneal, so the globe length follows
  // the error in the axis meridian (the sphere, minus-cylinder form), not the spherical equivalent.
  const axialM = params.sphere;

  const o = out ?? emptyOptics();
  o.accommodationAmplitude = range.max;
  o.accommodationDemand = demand;
  o.accommodation = accommodation;
  o.residualSphere = r.sphere;
  o.residualCylinder = r.cylinder;
  o.residualAxis = r.axis;
  o.defocus = dse;
  o.defocusMeridians[0] = d1;
  o.defocusMeridians[1] = d2;
  o.blurArcmin = blur;
  o.blurArcminMeridians[0] = b1;
  o.blurArcminMeridians[1] = b2;
  o.logMAR = Math.log10(mar);
  o.snellen = snellenFromMAR(mar);
  o.axialLength = axialLengthMm(axialM);
  o.lensPower = EYE_OPTICS.lensBasePower + accommodation;
  o.totalPower = totalEyePower(accommodation);
  o.glassesEffectivePower = ref.glassesEffectivePower;
  o.usingNearSegment = ref.usingNearSegment;
  o.farPoint = farPoint;
  o.nearPoint = nearPoint;
  return o;
}
