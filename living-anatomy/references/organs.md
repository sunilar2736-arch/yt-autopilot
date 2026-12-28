# Starter maps per organ

Each map gives the loops that make an organ app educational and alive: **stimulus → physiology → visible response**, plus a **function view**, an **intervention**, a **sensor hook** and the **formulas to pin in the spec**. The numbers are typical adult textbook values. The science reviewer should still verify them against sources for the specific build, and the UI should say where a model is simplified.

## Eye ✅ (built; see `examples/eye/`)
- **Stimuli**: illuminance 10⁻⁴–10⁵ lx, object distance, refractive error (sphere/cyl/axis), age, arousal, drugs (atropine, phenylephrine, pilocarpine, opioids), flash, air puff.
- **Responses**: pupil light and near reflex, hippus, dark/light adaptation (rods and cones), accommodation plus the near triad, saccades, pursuit, drift, microsaccades, blinks (spontaneous, reflex, menace), squint, Bell's phenomenon, red-eye.
- **Function view**: "what the eye sees" (defocus blur from pupil × dioptres, Naka–Rushton tone mapping, Purkinje shift, foveal rod scotoma) plus a ray diagram.
- **Intervention**: spectacles (minus/plus/cylinder, bifocal/progressive, vertex compensation).
- **Sensor**: MediaPipe FaceLandmarker to follow the user's face and scan their eyes and mouth, mirror their blinks, blink at a fast approach; webcam mean luma as a rough lux estimate.

## Heart
- **Stimuli**: exercise level, autonomic tone (sympathetic ↔ vagal), blood volume (preload), arterial resistance (afterload), age, drugs (β-blocker, adrenaline, atropine, digoxin).
- **Responses**: heart rate, contractility and stroke volume (Frank–Starling), valve open/close timing, chamber wall motion, coronary flow; arrhythmias (AF, heart blocks, VF), infarct region hypokinesis, valve stenosis/regurgitation.
- **Function view**: Wiggers diagram (LV, aortic and atrial pressure; LV volume; ECG; S1/S2 heart sounds) plus the PV loop. Cardiac output = HR × SV (≈ 70 bpm × 70 mL ≈ 5 L/min, EF 55–70%).
- **Intervention**: pacemaker (pacing spikes, capture, demand mode), defibrillation of VF, a stent restoring a coronary territory.
- **Sensor**: remote photoplethysmography from the webcam (green-channel fluctuation over a forehead ROI from FaceLandmarker, band-pass ~0.7–3.5 Hz ≈ 42–210 bpm), so the model beats with the user's own pulse. Label it as approximate; it is unreliable during movement.
- **Formulas**:
  - Time-varying elastance for each ventricle (Suga), P = E(t)·(V − V0).
  - A 3-element Windkessel for arterial pressure (≈120/80 mmHg); valves as diodes with small resistances.
  - Starting values to tune in simcheck: LV Emax ≈ 2 (1–3) mmHg/mL, Emin ≈ 0.06 mmHg/mL, V0 ≈ 10–15 mL, systemic R ≈ 1.0–1.1 mmHg·s/mL (= MAP/CO), C ≈ 1.5–2 mL/mmHg, characteristic impedance ≈ 0.03–0.05 mmHg·s/mL.
  - Exercise: HRmax ≈ 208 − 0.7·age (Tanaka). Heart rate by Karvonen: HR = HRrest + intensity·(HRmax − HRrest). SV rises ~30–50% and plateaus at ~40–50% of VO₂max. SVR falls (muscle vasodilation), so MAP rises only modestly while systolic rises. Diastole shortens much more than systole as HR rises.
  - QTc: prefer Fridericia (QT/RR^⅓), or label that Bazett (QT/√RR) overcorrects at high HR.
  - Conduction timing: PR 120–200 ms, QRS < 120 ms. Synthetic ECG via McSharry et al. (2003), or activation-driven.

## Lungs / respiratory system
- **Stimuli**: exercise, altitude (inspired PO₂), inspired CO₂, posture, age/smoking, asthma or COPD severity, bronchodilator, supplemental O₂.
- **Responses**: respiratory rate and tidal volume, diaphragm and rib motion, alveolar inflation, bronchial calibre, SpO₂, PaCO₂, hypoxic ventilatory drive.
- **Function view**: spirometry volume–time and flow–volume loops (FEV₁/FVC), a lung-volume bar (TLC ≈ 6 L, VC ≈ 4.8, FRC ≈ 2.4, RV ≈ 1.2, TV ≈ 0.5 L), and the O₂–Hb dissociation curve with the current point.
- **Intervention**: an inhaler (bronchodilation → resistance falls as r⁴, per Poiseuille), CPAP or a ventilator, an oxygen mask.
- **Sensor**: microphone breath detection (envelope of broadband noise), so the lungs breathe with the user.
- **Formulas**: single-compartment RC mechanics (C ≈ 0.1–0.2 L/cmH₂O, R ≈ 2 cmH₂O·L⁻¹·s, τ = RC); alveolar gas equation PAO₂ = FiO₂(Patm − 47) − PaCO₂/0.8. For the O₂–Hb curve use **either** the Hill equation (P50 ≈ 26.8 mmHg, n ≈ 2.7) **or** Severinghaus (1979) `SO₂ = 1/(1 + 23400/(PO₂³ + 150·PO₂))`. They are different models, so name the one used.

## Ear (middle + inner)
- **Stimuli**: tone frequency and level (or live mic audio), age (presbycusis), noise exposure (temporary threshold shift), ear infection or wax.
- **Responses**: tympanic membrane and ossicle motion (pressure gain ≈ area ratio ~17 × lever ~1.3), a basilar membrane travelling wave peaking at the tonotopic place, outer-hair-cell amplification, the acoustic (stapedius) reflex at roughly 70–100 dB HL.
- **Function view**: live spectrum plus the place-of-excitation map; an audiogram built from the model (and optionally a simple hearing test for the user).
- **Intervention**: a hearing aid (frequency-dependent gain / compression), a cochlear implant (electrode channels mapped to places).
- **Sensor**: microphone via WebAudio `AnalyserNode` driving the travelling wave in real time.
- **Formulas**: Greenwood place map `f = 165.4·(10^(2.1x) − 0.88)` (x = fractional distance from the apex); hearing range 20 Hz–20 kHz; ISO 7029 age thresholds for presbycusis.

## Hand / musculoskeletal
- **Stimuli**: pose (live), grip force, repetition/fatigue, age; pathologies (carpal tunnel, trigger finger, arthritis).
- **Responses**: joint angles, tendon excursion (FDP/FDS, extensors) sliding in their sheaths, muscle bellies bulging, median nerve compression in the carpal tunnel.
- **Function view**: joint-angle and tendon-force charts; a sensory-territory map of the hand.
- **Intervention**: a splint, or carpal tunnel release (widening the tunnel).
- **Sensor**: MediaPipe HandLandmarker (21 landmarks) drives the skeleton directly, so the 3D hand mirrors the user's.
- **Formulas**: tendon excursion ≈ moment arm × joint angle (rad); Hill muscle force–velocity and force–length relations.

## Neuron / nerve
- **Stimuli**: stimulus current, myelination, temperature, drugs (TTX or lidocaine block Na⁺ channels, TEA blocks K⁺), demyelination (MS).
- **Responses**: action potentials, channel gating visualised on the membrane, saltatory conduction between nodes, synaptic vesicle release.
- **Function view**: Vm trace, m/h/n gate traces, conduction velocity readout.
- **Intervention**: local anaesthetic or remyelination therapy (conceptual).
- **Formulas**: Hodgkin–Huxley with standard squid parameters (or a mammalian variant), clearly labelled; conduction velocity ≈ 6 m/s per µm of diameter for myelinated fibres (Hursh) vs ~√d for unmyelinated.

## Skeletal muscle / sarcomere
- **Stimuli**: stimulation frequency (twitch → tetanus), load, length, fatigue, Ca²⁺.
- **Responses**: filament sliding, cross-bridge cycling, force summation.
- **Function view**: length–tension and force–velocity curves with the current operating point.
- **Formulas**: Hill equation `(F + a)(v + b) = (F0 + a)·b`; human sarcomere optimum ≈ 2.6–2.8 µm (the often-quoted 2.0–2.2 µm is from frog muscle).

## Kidney / nephron
- **Stimuli**: hydration, blood pressure, ADH/aldosterone, diuretics (loop, thiazide), salt intake.
- **Responses**: GFR (≈ 125 mL/min), segment-by-segment reabsorption, countercurrent gradient (up to ~1200 mOsm/kg), urine volume and concentration.
- **Function view**: an osmolality map along the loop of Henle, plus a flow diagram.

## Skin
- **Stimuli**: temperature, UV index, touch/pressure/vibration, wound.
- **Responses**: sweating, vasodilation/vasoconstriction (flushing/pallor), goosebumps, melanin response, receptor firing (Meissner, Pacinian, Merkel, Ruffini have different adaptation rates), wound-healing phases.
- **Sensor**: pointer as a stylus (pressure/vibration), so the receptor spike trains appear as the user touches.

## Choosing the "wow" for any organ
Pick the loop the user can drive with their own body (face, pulse, breath, voice, hand). That is the moment people remember, and it is cheap once the sensor module exists. Keep the mouse/touch fallback as the default so the app works without permissions.
