# Worked example: The Living Eye

Artefacts from the build this skill was distilled from (2026-09). Reuse the structure, not the eye specifics.

| File | What it is |
|---|---|
| `types.ts` | hand-written shared contract (Params, TrackingInput, EyeState, SimAction, AnatomyId, LabelAnchor) |
| `anatomy.ts` | hand-written anatomical dimensions (mm) and orientation conventions |
| `optics.ts` | hand-written core maths (refraction, glasses, accommodation, blur, acuity), tested in node first |
| `SPEC.md` | the spec every agent read: conventions, ownership, interfaces, physiology model, realism checklist, UI |
| `eye.workflow.js` | the Workflow script that ran: contracts → 7 builders → integrate → 3 reviewers → 2 fixers (hard-coded ROOT, `__eye` hook without `frames()` in its contracts prompt, eye-specific review areas — adapt per SKILL.md step 4) |

Differences from the current skill conventions:
- The eye SPEC and workflow define the debug hook as `window.__eye` **without `frames()`** (the contracts agent added `frames()` on its own). The skill's `shot.mjs`/`gpu-perf.mjs` require `window.__app` **with `frames()`**; copying the example hook verbatim makes every screenshot time out.
- The contracts agent wrote its own `shot.mjs` in the eye build; for new builds copy the skill's `scripts/shot.mjs` during scaffolding and tell the contracts agent to verify it rather than write it.
