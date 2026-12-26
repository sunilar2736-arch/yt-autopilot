---
name: how-built-3d
description: Make advanced cinematic low-poly 3D "How Is It Built?" explainer Shorts (1080x1920) — rotating camera, coloured pill step labels, big white captions, original music under voiceover. Renders an MP4 artifact only; never uploads to YouTube.
---

# How Built 3D

Style matched to Sunil's Statue of Liberty reference video: low-poly 3D
animation, slow orbiting camera, gradient sky + banded sea, a red
"HOW IS IT BUILT?" pill and big title hook, then numbered coloured pill
step labels at the top and big white captions at the bottom.

## What it does

- `howbuilt3d/render.py` is a self-contained Python renderer (PIL + numpy
  + ffmpeg) with its own small software 3D polygon renderer: orbit
  camera, painter's algorithm, flat shading. No 3D engine, no external
  assets, nothing copied.
- Topic `statue-of-unity` is fully implemented (30s default, 1080x1920,
  30fps): hook by the Narmada, 182m vs Statue of Liberty 93m height
  compare, foundation + dam, two RCC core towers, 18,500t steel frame,
  1,700t bronze panels bottom-to-top (Sardar Patel in dhoti/kurta),
  viewing gallery at 153m, wind/earthquake resistance, 33-months
  counter, inaugurated 31 Oct 2018, final orbit.
- Topic `statue-of-liberty` is fully implemented (~36s, 1080x1920,
  30fps): hook, built in Paris, copper sheets over wooden moulds,
  Eiffel iron skeleton, springy bars, taken apart, 350 pieces / 214
  crates counter, French frigate to New York, waiting pedestal,
  reassembly, October 1886 + copper turning green (patina).
- V2 visuals (2026-12-26): cinematic sky/sun/clouds/skyline, depth fog,
  outlined shaded polygons, bloom+vignette colour grade, animated
  hard-hat worker crew, crane/truck/cars, trees, hologram rings,
  VFX particles/sparks, detailed props per topic (glass tower + rebar
  piles, twin cable planes + traffic, terminal/control tower/jet,
  underground cutaway + rotating TBM + lit train), and per-step camera
  moves (orbit + dolly push-in + height change) with caption band.
  Still code-drawn low-poly, not Blender/Pixar true 3D.
- Topics `skyscraper-foundation`, `suspension-bridge-cables`,
  `airport-runway` and `metro-tunnel` are implemented (36s default,
  1080x1920, 30fps), each with hook + 10 engineering steps (en/hi)
  and original low-poly scenes. Added 2026-12-26; not yet test-rendered.

- Topic `hydroelectric-dam` (42s) uses the reference style Sunil sent
  (youtube.com/shorts/Erkw2PTEDEA, breakdown in REFERENCE-BREAKDOWN.md):
  problem-first escalation on one evolving set — three rocks leak, clay
  seal fails under pressure, then bedrock, spillway, thick curved wall,
  reservoir, penstock, turbine/generator, lit-village payoff. Original
  script/drawings/voice; style only, no copy. Apply the same recipe to
  new topics: tiny failed attempt as hook, one problem per beat, show
  the failure, same set transforms, payoff mirrors the hook.
- Audio: original generated quiet chord music bed, mixed under the
  voice. Voiceover uses edge-tts when available (the workflow installs
  it): English `en-US-AndrewMultilingualNeural`, Hindi
  `hi-IN-MadhurNeural`. Without edge-tts it falls back to a generated
  melody placeholder — clearly NOT speech — so a render never fails.
- Captions and narration come from the same lines in the topic data.

## Run it

```bash
pip install pillow numpy edge-tts   # ffmpeg must be on PATH
python howbuilt3d/render.py --topic statue-of-unity --out out.mp4 --lang en
python howbuilt3d/render.py --topic statue-of-liberty --out out.mp4 --lang en
python howbuilt3d/render.py --topic statue-of-liberty --out out.mp4 --lang hi
```

On GitHub: Actions → "How Built 3D (test render)" → Run workflow →
pick topic + language. The MP4 comes back as a downloadable artifact
(kept 7 days). The workflow NEVER uploads to YouTube — Sunil approves
the video first, always.

## Add a new landmark topic

1. Add an entry to `TOPICS` in `howbuilt3d/render.py`: title, hook line
   (en/hi), and 10 steps of `(pill label, pill colour, caption_en,
   caption_hi)`. Keep captions short — one spoken sentence each.
2. Add scene builders for the landmark (reuse `box`, `frustum`, `cone`,
   `sphere`, `beam`, `disc`, `statue`, `unity_figure`, `unity_base`, `core_towers`, `pedestal`, `crates_grid`,
   `ship`, `skeleton`, `flying_pieces`) and a branch per step in
   `build_frame()`.
3. Add the topic name to the workflow's `topic` choices.
4. Test-render and check frames before claiming it works.
   `eiffel-tower` and `taj-mahal` are stub entries only — they do NOT
   render yet.

## Honest limits

- This is a software low-poly renderer, not a true 3D engine (no
  textures, shadows, or physics). It looks like the reference style,
  but simpler and flatter than a Blender render.
- Edge-tts voice is a clean explainer voice, not a human recording;
  the fallback placeholder is a melody, not speech at all.
- Facts in captions must be checked before publishing; keep music
  quieter than the voice; show Sunil the video before any upload.
