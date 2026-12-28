# Modelling physiology so it is both alive and correct

## Principles
- **Pin formulas in the spec, with citations.** Builders improvise badly and confidently. Give a steady-state formula (e.g. Watson & Yellott 2012 for pupil size), the dynamics (time constants, latency), noise amplitude and bandwidth, and clamps. Where two published relations over-constrain a quantity, name the one to keep.
  - Real example: saccade duration `2.2 ms/° + 21 ms` and peak velocity `500(1−e^(−A/14))` cannot both hold, because the peak/mean velocity ratio would drop below 1 for small saccades.
  - The sim builder caught this, kept duration, and derived velocity.
- **Separate the time knobs.** `timeScale` slows everything, for watching fast events. A slow-process accelerator (`adaptationSpeed` 1/10/60) speeds up only the processes that take minutes, so a 30–40 min dark-adaptation curve is watchable. Reflexes stay real-time in both cases.
- **Pure TypeScript simulation**: no three.js, no DOM. Use relative imports with explicit `.ts` extensions (`allowImportingTsExtensions` is on) and only `import type` from shared types. Then `node scripts/simcheck.ts` runs it directly under Node ≥ 23.
- **Seeded RNG** (e.g. mulberry32), with a constructor option to disable noise for deterministic checks.

## A dynamics toolkit that looks biological
Most physiological responses are well approximated by composing these:
- **Pure delay (latency)**: a timestamped delay line on the drive signal (pupil 0.22 s, accommodation 0.35 s, blink reflex 50–100 ms).
- **Asymmetric first-order response**: fast in one direction, slow in the other (pupil constriction τ 0.3 s vs dilation τ 1.5 s, plus a 20% slow tail at τ 6 s).
- **Transient overshoot/escape** after a step (pupillary escape), as a decaying impulse term.
- **Band-limited noise** (sum of filtered noise or a few incommensurate sinusoids), e.g. hippus at 0.1–1 Hz, ±0.1 mm. This is what makes it look alive; white noise looks like jitter.
- **Event processes** with realistic interval distributions (gamma-distributed inter-blink intervals, mean 3.5 s, min 0.8 s) and **kinematic profiles** (blink closing 80–100 ms ease-in, opening 150–250 ms ease-out; saccade velocity peaking at ~40% of duration).
- **State-dependent modulation**: arousal and drowsiness, age, drugs, near-work. Each is one multiplicative or additive term with a sentence of justification in the spec.
- **Pigment/resource kinetics** (Rushton-style `dB/dt = (I/I0)(1−B)/τ − B/τ`) for anything that depletes and regenerates (photopigment, neurotransmitter, ATP, glycogen), integrated exactly (`exp`) so a ×60 accelerator stays stable.
- **Target selection plus a motor model** for anything that "looks" or "reaches". A priority list (sensor → pointer → wander → rest), dwell-time distributions, then a movement generator (main-sequence saccades, pursuit with catch-up, corrective saccades).

## simcheck pattern
`scripts/simcheck.ts` drives `Simulation` through scripted scenarios with a fixed dt and prints tables with an "expect" line citing the literature:
- Steady state for each preset: sim value vs formula.
- Step response: latency, time to 90%, overshoot, recovery.
- A long process at speed ×1: values at 0, 2, 5, 8, 10, 12, 15, 20, 30, 40 min, plus the time of the notable transition (e.g. rod–cone break at ~10–12 min).
- Motor or event statistics: amplitude vs duration vs peak velocity; event rate over 5 simulated minutes; kinematic durations.
- Age and drug effects.

Include the report in the sim builder's summary. The science reviewer reruns it and probes the live app with `shot.mjs --state` / `--eval`.

## Honesty in the UI
- Label exaggeration gains as exaggerations.
- Say where a model is simplified (webcam lux estimates are rough because cameras auto-expose; drug effects act in seconds instead of minutes).
- Keep glossary numbers consistent with the simulation's numbers. The science reviewer checks both.

## The eye's pinned model (worked example, all in `examples/eye/SPEC.md`)
- **Pupil**: Watson–Yellott with age; latency 0.22 s; constriction τ 0.3 s, dilation τ 1.5 s + slow tail; hippus. Drugs: atropine fixed ~8 mm with no accommodation; pilocarpine ~1.7 mm with ciliary spasm; opioid pinpoint. Arousal ±0.8 mm; near reflex −0.2 mm/D.
- **Retinal illuminance**: T = L × pupil area (trolands). This ties "light in" to "eye adjusts".
- **Adaptation**: cone and rod bleaching (τ 120 s / 400 s, I0 10^4.3 td); thresholds `logTc = −2.8 + log10(1 + Ln/0.079) + 3Bc` and `logTr = −6 + log10(1 + Ln/7e−6) + 20Br`. This yields a cone plateau by ~8 min, the break at ~11.5 min, and rods at ≈ −5.7 by 40 min. The tone mapping in the "what it sees" view uses `adaptedLogLum = logThreshold + 1.7`.
- **Optics**: two-thin-lens schematic eye (cornea 43 D, lens 19 D, 5.6 mm apart, n 1.336 → 58.6 D, axial length 24.3 mm). Axial ametropia is modelled as a longer or shorter globe. Glasses are vertex-compensated per meridian, and astigmatism uses power vectors (M, J0, J45). Blur (arcmin) = pupil (m) × |defocus| (D) × 3438. Acuity MAR = √(MAR0² + (blur/4.5)² + (Airy/4)²), with MAR0 scaled from 0.9′ photopic to 10′ scotopic.
- **Gaze**: face scanning (eyes 70%, mouth 20%); main sequence; pursuit gain 0.9 below 30°/s; drift ~0.3°/s; microsaccades 1–2 Hz at 0.1–0.6°; Bell's phenomenon during blinks.
- **Blinks**: 15–20/min, fewer when reading. Reflexes: air puff, flash, a sudden +2 log step, menace (approach > 0.6 m/s). Squint in sunlight.
