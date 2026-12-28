# Techniques for biological realism (what worked on the eye)

The eye build's realism came from **anatomical specificity plus procedural micro-detail plus looking at close-ups**. No downloaded assets were used: everything is geometry, canvas-generated textures and shader code. Pass the relevant items to the visual builders by name.

## Principles
- **Name the anatomy.** Prompts that list named structures get them: collarette, Fuchs' crypts, contraction furrows, pupillary ruff, limbal ring, grey line, meibomian orifices, tear meniscus, caruncle and plica, spiral of Tillaux, lamina cribrosa, Cloquet's canal. "Realistic iris" alone gets a radial gradient.
- **Deform in tissue space, don't scale a texture.** Define the pattern in tissue coordinates and recompute the physical positions from state every frame. The iris is parameterised as (θ, s), with s = 0 at the pupil margin and 1 at the root. As the pupil changes, r(s) is recomputed on the CPU into a shared Float32Array (no allocation). Trabeculae then straighten under miosis and go wavy under mydriasis, crypts open and close, and furrows deepen. Use the same idea for a beating myocardium (fibre directions), alveoli inflating, or a cochlear basilar membrane.
- **Keep three.js lighting, clipping and shadows working.** Inject procedural colour, normals and roughness into `MeshStandardMaterial`/`MeshPhysicalMaterial` via `onBeforeCompile`, instead of writing a raw `ShaderMaterial`. That way `clippingPlanes`, the env map, shadows and tone mapping keep working for free.
- **Canvas-generated textures** for anything with branching or scattered structure:
  - conjunctival/episcleral vessels (branching and tortuous, denser toward the canthi);
  - the fundus (arcades from the disc, macula, foveal reflex);
  - skin albedo and normal maps (pores varying by region, wrinkles following the anatomy, e.g. parallel to the lid margins, crow's feet).

  Build normals from a height field with a Sobel filter. Generate a small version synchronously at start-up and the full-resolution one in a **Web Worker**, then swap it in, so start-up isn't blocked.
- **Wet tissue** = clearcoat + low roughness + an environment worth reflecting. The eye used a dedicated tiny "photo studio" env (softbox meshes → PMREM) just for the ocular surfaces, which gives a crisp catchlight whatever the stage lighting. Match the key light's direction to the softbox.
- **Contact shading is where realism lives.** The lids cast soft shadows on the globe: a key light with a 2048² PCF shadow map, a tuned bias and a radius that sharpens in bright light. Tear meniscus and lid-margin AO sell the contact. Without them the eye looks pasted in.
- **Translucency cues**: the limbus as a grey-blue haze band (wider top and bottom so the visible cornea is a horizontal oval); sclera bluish-white when young, ivory when old; thin pink skin on the lids vs thicker cheek skin; regional tints (infraorbital shadow, red canthi).
- **Age and pathology as material parameters**: arcus senilis with its lucid interval, pinguecula, lens yellowing, ptosis. They're cheap once the shader has uniforms, and very educational.
- **Hair** (lashes, brows, hair cells, cilia): instanced tapered curved tubes, re-posed every frame from the moving surface they grow on, in irregular rows and clumps. Get the direction rules right: upper lashes curl up and never dip below the margin; none medial to the punctum; lower lashes curl down and out.
- **Seamless surrounding tissue**: one continuous skin sheet with the opening cut in, with margin rows collapsing onto the canthal line outside the fissure (no separate lid meshes with seams). Fade to the background at the edges so there are no hard mesh borders. The vertex layout is column-major so only the moving columns are uploaded each frame.

## Beyond the eye: moving tissue, fluids, excitation
These tips were not proven in a build, but they follow the same principles:
- **Activation waves** (cardiac depolarisation, a nerve impulse): precompute a per-vertex activation time (e.g. path distance from the pacemaker site or node along the conduction system, divided by velocity) into a vertex attribute. The shader colours or emits by `t − tAct` within the current cycle. The same attribute can drive local contraction timing in the deformation field.
- **Valve leaflets**: parametric surfaces between the annulus and a coaptation line, driven by opening 0..1 from the sim, with a little overshoot and flutter. Chordae are line/tube segments to papillary-muscle anchors that go taut at closure.
- **Blood flow**: particles or streak lines advected along hand-authored flow paths, e.g. atrium → valve → ventricle → outflow. Speed follows the sim's flow rates and particles are gated by valve state. Colour red for oxygenated, darker purple-red for deoxygenated. Don't simulate CFD.
- **Surface anatomy**: epicardial fat in the AV and interventricular grooves along the coronaries, visceral pleura sheen, fascia striations; wet but not glassy (clearcoat roughness ~0.3–0.5 for serosal surfaces).

## Cutaway that reads as tissue
- One clipping plane for all materials, kept fixed in organ space.
- **Back-face section caps without stencil**: render watertight solids' back faces with a section material. Its fragment shader intersects the view ray with the cut plane and shades a procedural tissue pattern at that point, lit with the plane normal. The result looks like a flat sectioned surface rather than the inside of a hollow shell. This only works for **closed** meshes, so build shells as closed solids (outer + inner surface + rims).
- Layer order and relative thickness matter more than detail. Put textbook colours on the cut faces: sclera white, choroid red-brown, RPE dark line, retina pink, lens layered (capsule, cortex, nucleus).
- In cutaway, fade the obstructing surroundings (skin, lashes, brow) and ease the camera to a textbook viewpoint, with OrbitControls and zoom limits.

## Transparent / refractive parts
- `MeshPhysicalMaterial` transmission (ior 1.376 for the cornea) gives real refraction and magnification of the iris, but it costs a full extra opaque render (it was ~60% of the frame in SwiftShader). Set `renderer.transmissionResolutionScale` to ~1.5/devicePixelRatio on HiDPI screens.
- For a second refractive layer in front (spectacle lens), nested transmission loses the inner catchlight. The eye's solution was a prepass: render the scene without the glasses into a target, then have the lens sample it with per-meridian minification or magnification about its optical centre. Lens geometry was true to scale from the prescription (sag = F·r²/(2(n−1)), toric back surface for cylinders).

## Lighting and exposure across a huge stimulus range
When the stimulus spans many log units (0.0001–100,000 lux), map it to exposure and light colour compressively. Starlight is dim and blue but still readable; sunlight is bright and warm. Add a CSS "night grade" overlay for scotopic desaturation. The organ must stay legible at the extremes, because that's where the teaching happens.

## Review loop
- Builders: `shot.mjs --clip x,y,w,h --size 1920x1200` close-ups of every state they touch (extremes of each parameter, mid-event frames via `--frames/--interval` or `--eval` forcing state, cutaway from several camera angles via `--eval` on `__app.stage.camera`).
- The realism reviewer critiques as a clinician plus a VFX look-dev artist, and prioritises what most breaks the illusion: intersections, z-fighting, hard mesh borders, missing contact shadows, plastic-looking wet surfaces, wrong layer order.
