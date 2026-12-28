# Lessons from the eye build

## Environment and tooling
- **Headless WebGL**: Chromium ≥ ~136 blocks SwiftShader WebGL unless you pass `--enable-unsafe-swiftshader`. Working set: `--use-gl=angle --use-angle=swiftshader --enable-unsafe-swiftshader --ignore-gpu-blocklist --enable-webgl`, plus `--use-fake-device-for-media-stream --use-fake-ui-for-media-stream` so camera code runs. `scripts/shot.mjs` uses the host GPU (ANGLE/Vulkan) by default, uses this set with `SW=1`, and prints the WebGL renderer on every run.
- **SwiftShader is slow** (~2–5 fps with a transmission pass). Animated transitions and dynamics take many seconds of wall time, so use long `--wait`s. Never make perf decisions from it.
- **Real-GPU fps in headless**: `--use-angle=vulkan --enable-features=Vulkan` or `--use-angle=gl-egl` with `--enable-gpu --ignore-gpu-blocklist` renders on the real GPU (see `scripts/gpu-perf.mjs`). The eye held 60 fps on a Radeon 8060S in every view. The Claude-in-Chrome extension may not be connected, so don't depend on it.
- **Concurrent agents taking screenshots**: `shot.mjs` starts its own Vite server on a random port with HMR off. Up to 7 builders plus reviewers ran it at once. Expect load spikes (load ~50) and occasional page-load timeouts; the script retries once.
- **Stopping background servers**: `pkill -f "port 5199"`, or a grep-and-kill in the *same* Bash call that started the server, matches the calling shell's own command line and kills it (exit 144). Start and stop the server in separate calls. Find the PID with `ps -eo pid,args | grep "node.*vite --port 5199" | grep -v grep` and `kill <pid>`. Don't kill dev servers that belong to other projects.
- **Node runs the TS sim directly** (Node ≥ 23 strips types). This needs `.ts` extensions on relative imports and `import type` for type-only imports.

## Sensors
- **MediaPipe tasks-vision 1.x** differs from the widely memorised 0.10.x. Tell the builder to read `node_modules/@mediapipe/tasks-vision/vision.d.ts`.
- **Host everything locally**: copy `node_modules/@mediapipe/tasks-vision/wasm` to `public/mediapipe/wasm`, and download the `.task` model into `public/models/` at scaffold time. Load them with `import.meta.env.BASE_URL + ...`. Then the app works offline and there's no CDN dependency at runtime.
- `getUserMedia` needs a **secure context**: localhost is fine, a LAN IP is not. Tell the user, and show a friendly status message.
- **Raw webcam frames are not mirrored**. A user moving to their right appears on the image's left, i.e. viewer-space +X = (0.5 − u). Get the sign right; mirror only the preview with CSS.
- Distance from inter-pupillary pixels (real IPD ≈ 63 mm) with an assumed ~60° HFOV; the webcam sits ~0.12 m above the screen centre. Use One-Euro smoothing, and drop the face after ~0.5 s without detections.
- The **pointer fallback is the default**; the camera is opt-in by button. If the camera fails, silently revert anything that depends on it (e.g. the function view's "webcam" source).
- The fake camera has no face, so **face tracking was never tested with a person** in the build. Say so, and give the user a 5-second manual test.

## Contracts and coordination
- **Stubs that run end to end** (not just compile) let every builder see their part in context from minute one.
- **Shared deformation**: splitting the globe into anterior/posterior groups and scaling only the posterior avoided two builders fighting over one shader.
- **The section plane lives in organ space** (`updateCutPlaneFrame(root.matrixWorld)`). A world-fixed plane on a moving organ produces non-anatomical sections.
- **Specs can contradict themselves**, e.g. saccade duration vs peak-velocity formulas. Ask the sim builder to report contradictions and keep the better-established relation.
- **Fixers split by file ownership** will defer cross-boundary items. Read `deferred` and apply those items yourself afterwards. In the eye build, the Stage lifted the eye above the bottom dock (`--eye-shift-y`) but pointer→gaze still measured from the viewport centre, so the eye aimed low until fixed.
- **Result JSON shape**: the workflow tool's output file wraps the script's return value under `result`.

## UX details worth baking in
- Top-of-viewport pills with the 3–4 most important live numbers (light, pupil, regime, acuity), plus "looking at: …".
- A welcome/learn card that can be dismissed; cap it at ~40vh so it doesn't cover the organ, especially in cutaway.
- Labels: hide or freeze them during view transitions (they jump around otherwise); in portrait, show only a few unobtrusive ones.
- Frame the default view a little tighter than you think (the user asked for more zoom). Implement it as an extra zoom factor that fades out toward cutaway so the section framing is unaffected.
- A dark "scientific instrument" aesthetic with monospace numbers and units everywhere read well.

## Cost reference
14 agents, ~3.8M subagent tokens, ~1350 tool calls, ~5.5 h wall time. The reviews produced 54 findings (4 critical, 17 major), and 49 were applied. Budget similarly for another organ of comparable ambition, and say so up front.
