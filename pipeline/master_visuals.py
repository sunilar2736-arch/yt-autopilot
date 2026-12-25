"""Master Skill visuals for the Produce pipeline.

Beat-level adapter: Produce keeps its own script/voice/captions/music/upload
flow; only the per-beat picture changes. Frames come from the Master Skill
package that already lives in this repo as ``masterskill-github.zip``
(big expressive characters, futuristic VFX, style treatments, word-timed
motion B-roll overlays, Manim-style diagram beats, Remotion-style kinetic
beats, pixel effects). The zip is extracted once to a temp cache; nothing
is installed and no network/API key is needed.

If anything here fails, ``pipeline.render`` falls back to the previous
cartoon renderer, so a bad beat never kills the video.
"""
from __future__ import annotations

import importlib.util
import math
import os
import random
import sys
import tempfile
import zipfile
from pathlib import Path

ANIM_FPS = 15
MAX_FRAMES = 90  # 6s of animation at 15fps, then Produce holds last frame
_MODULES = ("characters", "futuristic", "styles", "broll", "diagram",
            "motion", "pixelfx")
_cache: dict = {}


def _find_zip() -> Path | None:
    env = os.environ.get("MASTER_SKILL_ZIP")
    candidates = [Path(env)] if env else []
    here = Path(__file__).resolve()
    candidates += [p / "masterskill-github.zip" for p in here.parents]
    candidates.append(Path.cwd() / "masterskill-github.zip")
    for c in candidates:
        if c.is_file():
            return c
    return None


def _load_master() -> dict:
    if "mods" in _cache:
        return _cache["mods"]
    zpath = _find_zip()
    if zpath is None:
        raise FileNotFoundError("masterskill-github.zip not found in repo")
    dest = Path(tempfile.gettempdir()) / "produce-master-pkg"
    dest.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zpath) as z:
        for name in z.namelist():
            if name.endswith("/"):
                continue
            base = Path(name).name
            if name.startswith("master/") and (
                    base[:-3] in _MODULES and name.endswith(".py")
                    or "/fonts/" in name):
                target = dest / name[len("master/"):]
                target.parent.mkdir(parents=True, exist_ok=True)
                if not target.exists() or target.stat().st_size == 0:
                    target.write_bytes(z.read(name))
    mods = {}
    for mod in _MODULES:
        spec = importlib.util.spec_from_file_location(
            f"produce_master_{mod}", dest / f"{mod}.py")
        module = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = module
        spec.loader.exec_module(module)
        mods[mod] = module
    mods["_dir"] = dest
    _cache["mods"] = mods
    return mods


_TOPIC_WORDS = [
    ("locked-room", ("locked", "mystery", "ghost", "vanish", "missing",
                     "secret room", "haunted")),
    ("cartoon-news", ("news", "headline", "breaking", "election result")),
    ("political-skit", ("politician", "minister", "rally", "parliament")),
    ("village-hero", ("village", "farm", "farmer", "well", "crop")),
    ("sea-bridge", ("bridge", "tunnel", "dam", "skyscraper", "tower",
                    "pillar", "statue", "airport", "runway", "metro",
                    "lighthouse", "building", "foundation", "crane",
                    "concrete", "steel", "engineering", "built", "build")),
]


def infer_topic(text: str) -> str:
    low = (text or "").lower()
    for topic, words in _TOPIC_WORDS:
        if any(w in low for w in words):
            return topic
    return "sea-bridge"  # How Is It Built? default


_PALETTES = {
    "sea-bridge": ((28, 108, 198), (252, 186, 112), (18, 110, 170)),
    "village-hero": ((54, 126, 205), (255, 198, 105), (86, 154, 70)),
    "locked-room": ((10, 12, 34), (52, 32, 66), (40, 30, 44)),
    "cartoon-news": ((24, 10, 70), (150, 12, 52), (30, 20, 80)),
    "political-skit": ((35, 92, 175), (255, 183, 92), (120, 90, 60)),
}
_CAST = {
    "sea-bridge": ("hero", "dost"),
    "village-hero": ("hero", "kisan"),
    "locked-room": ("hero", "villain"),
    "cartoon-news": ("hero", "aurat"),
    "political-skit": ("raja", "hero"),
}
_EXPR = ("happy", "laughing", "scared", "happy")
_POSE = ("waving", "standing", "walking", "standing")


def _font(mods, size, bold=True):
    from PIL import ImageFont
    p = mods["_dir"] / "fonts" / "DejaVuSans-Bold.ttf"
    try:
        return ImageFont.truetype(str(p), size)
    except Exception:
        return ImageFont.load_default()


def _background(topic, variant, w, h):
    """Original topic scene: gradient sky, sun/moon, layered land/sea,
    engineering props (bridge, pillars, cables, crane) for sea-bridge."""
    from PIL import Image, ImageDraw
    top, bot, ground = _PALETTES[topic]
    img = Image.new("RGB", (w, h))
    d = ImageDraw.Draw(img, "RGBA")
    for y in range(h):
        p = y / max(1, h - 1)
        d.line([(0, y), (w, y)], fill=tuple(
            int(top[i] + (bot[i] - top[i]) * p) for i in range(3)))
    rng = random.Random(variant * 31 + 7)
    for _ in range(120):
        x, y, r = rng.randrange(w), rng.randrange(h * 2 // 3), rng.randrange(2, 6)
        d.ellipse([x - r, y - r, x + r, y + r], fill=(255, 242, 205, 140))
    sx, sy = int(w * 0.78), int(h * 0.13)
    for r, a in [(150, 32), (110, 55), (80, 255)]:
        d.ellipse([sx - r, sy - r, sx + r, sy + r], fill=(255, 238, 190, a))
    horizon = int(h * 0.62)
    scene = variant % 6
    if topic == "sea-bridge" and scene in (1, 2, 3, 4, 5):
        _engineering_scene(d, scene, w, h, horizon, rng)
    elif topic == "sea-bridge":
        # distant skyline + hills
        for i in range(9):
            bw = w // 9
            bh = int(h * (0.10 + 0.05 * ((i * 37 + variant) % 4) / 3))
            d.rectangle([i * bw, horizon - bh, (i + 1) * bw - 6, horizon],
                        fill=(24, 44, 84, 200))
            for wy in range(horizon - bh + 14, horizon - 10, 26):
                d.rectangle([i * bw + 10, wy, i * bw + 24, wy + 12],
                            fill=(255, 220, 130, 200))
        # sea with moving-look wave bands
        d.rectangle([0, horizon, w, h], fill=ground)
        for i in range(10):
            y = horizon + 30 + i * (h - horizon) // 10
            d.line([(0, y), (w, y - 18)], fill=(120, 210, 240, 120), width=6)
        # bridge deck, pillars, cables
        deck_y = int(h * 0.52)
        d.rectangle([0, deck_y, w, deck_y + 26], fill=(240, 240, 245))
        d.rectangle([0, deck_y + 26, w, deck_y + 40], fill=(90, 100, 120))
        for fx in (0.22, 0.5, 0.78):
            px = int(w * fx)
            d.rectangle([px - 26, deck_y - int(h * 0.20), px + 26, h],
                        fill=(225, 228, 235))
            d.rectangle([px - 26, deck_y - int(h * 0.20), px - 6, h],
                        fill=(180, 188, 205))
            for cx in range(0, w, max(60, w // 14)):
                d.line([(px, deck_y - int(h * 0.20)), (cx, deck_y)],
                       fill=(255, 255, 255, 150), width=3)
        # crane silhouette
        cx = int(w * (0.12 + 0.08 * (variant % 3)))
        d.line([(cx, deck_y), (cx, deck_y - int(h * 0.26))],
               fill=(255, 180, 40), width=12)
        d.line([(cx, deck_y - int(h * 0.26)),
                (cx + int(w * 0.30), deck_y - int(h * 0.26))],
               fill=(255, 180, 40), width=10)
        d.line([(cx + int(w * 0.26), deck_y - int(h * 0.26)),
                (cx + int(w * 0.26), deck_y - int(h * 0.10))],
               fill=(60, 60, 70), width=4)
        d.rectangle([cx + int(w * 0.26) - 34, deck_y - int(h * 0.10),
                     cx + int(w * 0.26) + 34, deck_y - int(h * 0.10) + 44],
                    fill=(200, 205, 215), outline=(90, 100, 120), width=4)
    elif topic == "village-hero":
        d.polygon([(0, horizon), (w // 3, int(h * 0.40)), (int(w * 0.7), horizon)],
                  fill=(62, 126, 78))
        d.polygon([(int(w * 0.35), horizon), (int(w * 0.78), int(h * 0.38)),
                   (w, horizon)], fill=(48, 108, 68))
        d.rectangle([0, horizon, w, h], fill=ground)
        for i in range(8):
            y = horizon + 40 + i * (h - horizon) // 8
            d.line([(0, y), (w, y - 30)], fill=(58, 122, 54), width=8)
        for hx, hs in [(0.08, 1.0), (0.68, 0.85)]:
            x, y = int(w * hx), int(h * 0.55)
            hw, hh = int(260 * hs * w / 1080), int(240 * hs * h / 1920)
            d.rectangle([x, y, x + hw, y + hh], fill=(245, 224, 190))
            d.polygon([(x - 20, y), (x + hw // 2, y - hh // 2), (x + hw + 20, y)],
                      fill=(190, 80, 50))
            d.rectangle([x + hw // 2 - 30, y + hh - 110, x + hw // 2 + 30, y + hh],
                        fill=(110, 70, 40))
    elif topic == "locked-room":
        d.rectangle([0, 0, w, h], fill=(16, 18, 38))
        d.rectangle([0, int(h * 0.74), w, h], fill=(52, 34, 30))
        dw, dh = int(w * 0.44), int(h * 0.52)
        x, y = (w - dw) // 2, int(h * 0.20)
        d.rectangle([x, y, x + dw, y + dh], fill=(96, 62, 38),
                    outline=(50, 32, 18), width=10)
        for i in range(1, 4):
            d.line([(x + dw * i // 4, y), (x + dw * i // 4, y + dh)],
                   fill=(70, 44, 26), width=6)
        kx, ky = x + dw - 70, y + dh // 2
        d.ellipse([kx - 26, ky - 26, kx + 26, ky + 26], fill=(255, 210, 80))
        d.ellipse([kx - 10, ky - 10, kx + 10, ky + 34], fill=(30, 20, 10))
    else:  # news / political stage
        d.rectangle([0, horizon, w, h], fill=ground)
        for i in range(7):
            x = int(w * (0.06 + i * 0.14))
            d.line([(x, horizon), (x, int(h * 0.30))], fill=(255, 255, 255, 160),
                   width=5)
            d.polygon([(x, int(h * 0.30)), (x + 90, int(h * 0.33)),
                       (x, int(h * 0.36))],
                      fill=[(255, 90, 80), (255, 200, 60), (70, 220, 170)][i % 3])
        d.ellipse([w // 2 - 190, int(h * 0.16), w // 2 + 190, int(h * 0.16) + 380],
                  outline=(120, 230, 255, 200), width=6)
        d.ellipse([w // 2 - 110, int(h * 0.16), w // 2 + 110, int(h * 0.16) + 380],
                  outline=(120, 230, 255, 130), width=4)
        d.line([(w // 2 - 190, int(h * 0.16) + 190),
                (w // 2 + 190, int(h * 0.16) + 190)],
               fill=(120, 230, 255, 130), width=4)
    return img


def _engineering_scene(d, scene, w, h, horizon, rng):
    """Varied How-Is-It-Built scenes so beats do not repeat one picture:
    1 tunnel/TBM, 2 dam, 3 skyscraper+crane, 4 pillar close-up, 5 metro/city."""
    if scene == 1:  # underwater tunnel + boring machine
        d.rectangle([0, horizon, w, h], fill=(14, 84, 140))
        for i in range(26):  # bubbles / fish dots
            x, y = rng.randrange(w), rng.randrange(horizon, h)
            r = rng.randrange(3, 10)
            d.ellipse([x - r, y - r, x + r, y + r], outline=(190, 235, 255, 170), width=3)
        ty = int(h * 0.66)
        d.rounded_rectangle([-40, ty, w + 40, ty + int(h * 0.20)], radius=90,
                            fill=(226, 230, 238), outline=(90, 100, 120), width=8)
        for x in range(40, w, 110):
            d.line([(x, ty + 10), (x, ty + int(h * 0.20) - 10)], fill=(170, 178, 195), width=6)
        cx, cy, r = int(w * 0.72), ty + int(h * 0.10), int(h * 0.085)
        d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(255, 170, 40), outline=(120, 80, 20), width=8)
        for a in range(0, 360, 45):
            import math as _m
            d.line([(cx, cy), (cx + r * _m.cos(_m.radians(a)), cy + r * _m.sin(_m.radians(a)))],
                   fill=(120, 80, 20), width=7)
        d.rectangle([0, int(h * 0.90), w, h], fill=(70, 58, 48))  # seabed
    elif scene == 2:  # dam wall + reservoir + spillway
        d.rectangle([0, horizon, w, h], fill=(20, 120, 185))
        for i in range(8):
            y = horizon + 26 + i * (h - horizon) // 8
            d.line([(0, y), (w, y - 14)], fill=(150, 225, 250, 130), width=6)
        d.polygon([(int(w*0.18), h), (int(w*0.34), int(h*0.34)),
                   (int(w*0.66), int(h*0.34)), (int(w*0.82), h)],
                  fill=(205, 210, 220), outline=(110, 118, 135))
        for i in range(5):
            y = int(h * (0.44 + i * 0.10))
            d.line([(int(w*0.30 - i*w*0.012), y), (int(w*0.70 + i*w*0.012), y)],
                   fill=(160, 168, 185), width=6)
        d.rectangle([int(w*0.30), int(h*0.30), int(w*0.70), int(h*0.36)], fill=(240, 244, 250))
        for fx in (0.42, 0.5, 0.58):  # spillway jets
            x = int(w * fx)
            d.polygon([(x - 16, int(h*0.36)), (x + 16, int(h*0.36)),
                       (x + 46, int(h*0.78)), (x - 46, int(h*0.78))],
                      fill=(190, 235, 255, 190))
    elif scene == 3:  # skyscraper under construction
        d.rectangle([0, int(h * 0.86), w, h], fill=(70, 76, 92))
        for i, (fx, fh) in enumerate([(0.06, 0.42), (0.78, 0.36), (0.62, 0.26)]):
            x, bw = int(w * fx), int(w * 0.16)
            d.rectangle([x, int(h * (0.86 - fh)), x + bw, int(h * 0.86)], fill=(36, 56, 96, 220))
        x, bw, top = int(w * 0.34), int(w * 0.32), int(h * 0.20)
        d.rectangle([x, top, x + bw, int(h * 0.86)], fill=(150, 195, 230),
                    outline=(70, 90, 120), width=6)
        for fy in range(top + 30, int(h * 0.86), 54):
            d.line([(x, fy), (x + bw, fy)], fill=(240, 248, 255, 200), width=5)
        for fx in range(x + 40, x + bw, 64):
            d.line([(fx, top), (fx, int(h * 0.86))], fill=(240, 248, 255, 160), width=4)
        d.rectangle([x - 14, top - 26, x + bw + 14, top], fill=(255, 180, 40))  # top slab
        cx = x + bw + int(w * 0.10)
        d.line([(cx, int(h * 0.86)), (cx, int(h * 0.12))], fill=(255, 180, 40), width=12)
        d.line([(cx - int(w * 0.34), int(h * 0.12)), (cx + int(w * 0.10), int(h * 0.12))],
               fill=(255, 180, 40), width=10)
        d.line([(x + bw // 2, int(h * 0.12)), (x + bw // 2, top - 70)], fill=(60, 60, 70), width=4)
        d.rectangle([x + bw // 2 - 44, top - 70, x + bw // 2 + 44, top - 26],
                    fill=(205, 212, 224), outline=(90, 100, 120), width=4)
    elif scene == 4:  # giant pillar close-up in waves
        d.rectangle([0, horizon, w, h], fill=(16, 104, 168))
        for i in range(9):
            y = horizon + 30 + i * (h - horizon) // 9
            d.line([(0, y), (w, y - 20)], fill=(140, 220, 248, 140), width=7)
        px, pw = int(w * 0.40), int(w * 0.20)
        d.rectangle([px, int(h * 0.10), px + pw, h], fill=(228, 232, 240))
        d.rectangle([px, int(h * 0.10), px + pw // 3, h], fill=(185, 194, 210))
        for fy in range(int(h * 0.20), h, int(h * 0.09)):
            d.line([(px, fy), (px + pw, fy)], fill=(165, 175, 195), width=6)
        d.rectangle([0, int(h * 0.10), w, int(h * 0.10) + 30], fill=(242, 244, 248))
        for cx in range(0, w, max(70, w // 12)):
            d.line([(px + pw // 2, int(h * 0.10)), (cx, int(h * 0.10) + 30)],
                   fill=(255, 255, 255, 170), width=3)
        for fx in (0.18, 0.82):  # foam rings
            x, y = int(w * fx), int(h * 0.80)
            d.ellipse([x - 90, y - 22, x + 90, y + 22], outline=(255, 255, 255, 200), width=7)
    else:  # metro / city elevated line
        for i in range(8):
            bw = w // 8
            bh = int(h * (0.22 + 0.06 * ((i * 29 + 3) % 4) / 3))
            d.rectangle([i * bw, int(h * 0.86) - bh, (i + 1) * bw - 8, int(h * 0.86)],
                        fill=(30, 52, 98, 225))
            for wy in range(int(h * 0.86) - bh + 16, int(h * 0.86) - 12, 30):
                d.rectangle([i * bw + 12, wy, i * bw + 28, wy + 14], fill=(255, 222, 140, 210))
        d.rectangle([0, int(h * 0.86), w, h], fill=(58, 64, 80))
        ty = int(h * 0.56)
        d.rectangle([0, ty + 92, w, ty + 112], fill=(200, 206, 218))
        for fx in (0.16, 0.5, 0.84):
            d.rectangle([int(w * fx) - 18, ty + 112, int(w * fx) + 18, int(h * 0.86)],
                        fill=(190, 196, 210))
        d.rounded_rectangle([int(w * 0.10), ty, int(w * 0.90), ty + 92], radius=34,
                            fill=(240, 90, 60), outline=(140, 40, 30), width=6)
        for i in range(6):
            x = int(w * (0.15 + i * 0.125))
            d.rounded_rectangle([x, ty + 16, x + int(w * 0.085), ty + 58], radius=10,
                                fill=(200, 240, 255))


def _headline(mods, img, text):
    from PIL import ImageDraw
    text = " ".join(str(text or "").split())[:46]
    if not text:
        return img
    w, h = img.size
    d = ImageDraw.Draw(img, "RGBA")
    size = max(40, int(w * 0.062))
    font = _font(mods, size)
    while size > 30 and d.textlength(text, font=font) > w - 120:
        size -= 6
        font = _font(mods, size)
    tw = d.textlength(text, font=font)
    x0, y0 = (w - tw) / 2 - 34, int(h * 0.045)
    d.rounded_rectangle([x0, y0, x0 + tw + 68, y0 + size + 44], radius=34,
                        fill=(8, 12, 28, 215), outline=(0, 225, 255, 220),
                        width=4)
    d.text((w / 2, y0 + (size + 44) / 2), text, font=font,
           fill=(255, 255, 255), anchor="mm")
    return img


def _cover(img, w, h):
    from PIL import Image
    scale = max(w / img.width, h / img.height)
    img = img.resize((int(img.width * scale) + 1, int(img.height * scale) + 1),
                     Image.LANCZOS)
    x, y = (img.width - w) // 2, (img.height - h) // 2
    return img.crop((x, y, x + w, y + h))


def master_scene(cfg, beat, heading, w, h, out_dir, variant=0, dur=4.0):
    """Render one Produce beat with Master Skill visuals.

    Returns (frames_dir, frame_count) like cartoon.cartoon_scene.
    Raises on any problem so the caller can fall back to cartoon.
    """
    mods = _load_master()
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    dur = max(0.5, float(dur or 4.0))
    n = max(2, min(MAX_FRAMES, int(round(dur * ANIM_FPS))))
    vis = beat.get("visual") or {}
    text = str(beat.get("text") or "")
    headline = str(vis.get("text") or vis.get("label") or heading or "")
    topic = infer_topic(f"{heading} {text} {headline}")
    words = text.split()
    portrait = h >= w
    # beat flavour: diagram / kinetic-motion beats break up character scenes
    flavour = "scene"
    if variant % 6 == 5:
        flavour = "motion"
    elif variant % 4 == 3:
        flavour = "diagram"
    hero, side = _CAST[topic]
    for i in range(n):
        t = i / ANIM_FPS
        p = i / max(1, n - 1)
        if flavour == "diagram":
            frame = mods["diagram"].render(topic, variant, t, t, dur, lang="en")
            frame = _cover(frame, w, h)
        elif flavour == "motion":
            frame = mods["motion"].render(topic, variant, t, t, dur,
                                           text=text[:60], title=headline[:40],
                                           lang="en")
            frame = _cover(frame, w, h)
        else:
            # render scene at half size (VFX are the slow part), upscale after;
            # captions/headline stay full resolution
            rw, rh = max(270, w // 2), max(270, h // 2)
            bg_key = ("bg", topic, variant, rw, rh)
            if bg_key not in _cache:
                _cache[bg_key] = _background(topic, variant,
                                             int(rw * 1.14), int(rh * 1.14))
            _bg = _cache[bg_key]
            _dx = int((_bg.width - rw) * (p if variant % 2 == 0 else 1 - p))
            _dy = int((_bg.height - rh) * (0.25 + 0.5 * p))
            frame = _bg.crop((_dx, _dy, _dx + rw, _dy + rh)).copy()
            frame = mods["futuristic"].apply(frame, t, topic, scene=variant)
            if variant % 3 == 2:
                frame = mods["styles"].apply(frame, t, "low-poly",
                                              scene=variant)
            from PIL import Image as _Im
            frame = frame.resize((w, h), _Im.LANCZOS)
            bob = int(math.sin(t * 3.2) * h * 0.006)
            ground_y = int(h * (0.845 if portrait else 0.94)) + bob
            scale = (h / 1920) * (2.15 if portrait else 1.55)
            for name, expr, pose, fx, sc in (
                    (side, _EXPR[(variant + 1) % 4], "standing", 0.18, scale * 0.72),
                    (hero, _EXPR[variant % 4], _POSE[variant % 4],
                     0.58 if portrait else 0.62, scale)):
                ckey = ("char", name, expr, pose, round(sc, 3))
                try:
                    if ckey not in _cache:
                        _cache[ckey] = mods["characters"].character_image(
                            name, expr, pose, scale=sc)
                    cimg = _cache[ckey]
                    frame.paste(cimg, (int(w * fx) - cimg.width // 2,
                                       ground_y - cimg.height + 30), cimg)
                except Exception:
                    if name == hero:
                        raise
            if portrait and words:
                active = min(len(words) - 1, int(p * len(words)))
                frame = mods["broll"].draw_broll(
                    frame, words, active, progress=(p * len(words)) % 1,
                    scene=variant, lang="en")
            if variant % 5 == 4:  # pixel-effect accent beat
                try:
                    frame = mods["pixelfx"].overlay(frame, topic, variant, t)
                except Exception:
                    pass
        frame = frame.convert("RGB")
        if portrait:  # caption band: captions sit here, never over faces
            from PIL import ImageDraw as _ID
            _d = _ID.Draw(frame, "RGBA")
            for _y in range(int(h * 0.855), h):
                _a = int(235 * (_y - h * 0.855) / max(1, h * 0.145))
                _d.line([(0, _y), (w, _y)], fill=(6, 10, 24, min(235, _a + 60)))
        frame = _headline(mods, frame, headline)
        frame.save(out_dir / f"{i:04d}.png")
    return out_dir, n
