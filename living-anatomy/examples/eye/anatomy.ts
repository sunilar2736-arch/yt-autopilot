// Shared anatomical dimensions (millimetres) for the 3D model. Adult human eye,
// values from standard references (Gullstrand/Le Grand schematic eye, Atchison &
// Smith "Optics of the Human Eye"). Eye centre of rotation at the origin, visual
// axis along +Z (toward the viewer). This is the subject's RIGHT eye, so nasal = +X
// (toward the viewer's right) and temporal = -X.
// Builders: read-only. Scale everything off these so lids, glasses and globe agree.

export const GLOBE_RADIUS = 12.0; // outer sclera; emmetropic axial length ~24 mm
export const SCLERA_THICKNESS = 0.8; // ~0.5 at equator .. 1.0 at posterior pole
export const CHOROID_THICKNESS = 0.25;
export const RETINA_THICKNESS = 0.25; // ~0.1 at foveola .. 0.3 near disc
export const RETINA_INNER_RADIUS =
  GLOBE_RADIUS - SCLERA_THICKNESS - CHOROID_THICKNESS - RETINA_THICKNESS; // 10.7

export const CORNEA_RADIUS = 7.8; // anterior radius of curvature
export const CORNEA_POSTERIOR_RADIUS = 6.5;
export const CORNEA_CENTRAL_THICKNESS = 0.55;
export const CORNEA_PERIPHERAL_THICKNESS = 0.7;
export const LIMBUS_RADIUS = 5.85; // visible iris diameter ~11.7 mm
/** z of the plane where cornea meets sclera. */
export const LIMBUS_Z = Math.sqrt(GLOBE_RADIUS ** 2 - LIMBUS_RADIUS ** 2); // ~10.48
/** Centre of the corneal anterior sphere on the z axis. */
export const CORNEA_CENTER_Z = LIMBUS_Z - Math.sqrt(CORNEA_RADIUS ** 2 - LIMBUS_RADIUS ** 2); // ~5.32
export const CORNEA_APEX_Z = CORNEA_CENTER_Z + CORNEA_RADIUS; // ~13.12

export const ANTERIOR_CHAMBER_DEPTH = 3.1; // apex (endothelium) to anterior lens
export const IRIS_ROOT_RADIUS = 5.9; // inserts into ciliary body just behind the limbus
export const IRIS_ROOT_Z = LIMBUS_Z - 0.35;
export const IRIS_PUPIL_Z = CORNEA_APEX_Z - ANTERIOR_CHAMBER_DEPTH + 0.05; // iris rests on lens
export const IRIS_THICKNESS = 0.4; // ~0.6 at collarette, thin at root
export const PUPIL_MIN = 1.5; // mm diameter
export const PUPIL_MAX = 9.0;

export const LENS_ANTERIOR_Z = CORNEA_APEX_Z - ANTERIOR_CHAMBER_DEPTH; // ~10.02
export const LENS_EQUATOR_RADIUS = 4.6; // diameter ~9.2 mm
export const LENS_THICKNESS_RELAXED = 3.6;
export const LENS_THICKNESS_PER_D = 0.06; // thickens with accommodation
export const LENS_ANT_RADIUS_RELAXED = 10.0; // steepens to ~5.5 at 8 D
export const LENS_ANT_RADIUS_PER_D = -0.55;
export const LENS_POST_RADIUS_RELAXED = 6.0;
export const LENS_POST_RADIUS_PER_D = -0.05;

export const CILIARY_BODY_Z = LIMBUS_Z - 1.8; // ring behind the iris root
export const CILIARY_INNER_RADIUS = 5.4; // relaxed; moves inward ~0.1 mm/D with accommodation
export const CILIARY_WIDTH = 5.5; // pars plicata + pars plana, anterior-posterior

export const FOVEA_ANGLE_DEG = 5; // temporal (-X) of the posterior pole
export const OPTIC_DISC_ANGLE_DEG = 15; // nasal (+X) of the fovea, ~1.5 deg up
export const OPTIC_DISC_RADIUS = 0.9; // disc diameter ~1.8 mm
export const OPTIC_NERVE_RADIUS = 1.6; // with sheaths, behind the globe
export const MACULA_RADIUS = 2.75;

export const LID_INNER_RADIUS = 13.5; // lids ride on a shell that clears the corneal apex at any gaze
export const PALPEBRAL_WIDTH = 29; // canthus to canthus (front view)
export const PALPEBRAL_HEIGHT = 10; // open, at the pupil

export const VERTEX_DISTANCE = 12; // spectacle back surface to corneal apex
export const SPECTACLE_Z = CORNEA_APEX_Z + VERTEX_DISTANCE; // ~25.1

export const PORTRAIT_CAMERA_Z = 95; // default camera distance (mm) for the portrait view
