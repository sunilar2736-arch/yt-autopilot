#!/usr/bin/env python3
"""
pipeline/cartoon.py — original animated cartoon scene renderer for yt-autopilot.

WHY THIS EXISTS
    The two skill zips in skills/ are Claude/Muse *agent* skills: a human-driven
    AI reads them and then writes/renders a video. GitHub Actions has no agent at
    runtime, so it cannot use them. This module is the same idea expressed as
    plain deterministic code the pipeline itself can run: every beat is drawn
    frame-by-frame with PIL shapes — cartoon engineer/people characters with
    blinking eyes and expressions, animated map "blob" land characters, flags,
    stamps, machines and structures that build up on screen. No stock photos,
    no dark number/text slides, no copied reference material: every character
    and scene below is drawn from scratch.

PIPELINE CONTRACT (matches pipeline/motion.py renderers)
    cartoon_scene(cfg, spec, w, h, out_dir, variant=0, dur=4.0)
        -> (frames_dir: Path, n_frames: int)
    Frames are written as %04d.png at ANIM_FPS (15, same as motion.ANIM_FPS),
    so render._clip_from_frames() can consume them unchanged. Frames cover the
    full beat duration (capped at 10 s), so nothing freezes mid-beat.

SPEC
    {"type": "cartoon", "scene": "tunnel", "text": "UNDER THE SEA?!",
     "label": "LAND A", "mood": "wow", "beat_text": "<narration sentence>"}
    scene: map | tunnel | bridge | dam | skyscraper | taj | lighthouse |
           crane | generic | outro   (inferred from beat_text if omitted)
    text:  short hook line drawn at the TOP (<= ~28 chars works best).
    Captions are NOT drawn here by default: render.py burns ASS karaoke
    captions at the bottom, and the bottom ~15% of every scene is kept as a
    caption-safe zone so the two never overlap. Pass caption=... only for
    standalone renders without the pipeline's caption track.

Works at 1080x1920 (Shorts) and 1920x1080 (long video) and any other size.
Requires only Pillow (+ ffmpeg for the standalone MP4 helper).
"""
from __future__ import annotations

import math
import os
import subprocess
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ANIM_FPS = 15                      # must match pipeline/motion.py ANIM_FPS
MAX_FRAMES = ANIM_FPS * 10         # cap one beat at 10 s of drawn frames
SCENES = ("map", "tunnel", "bridge", "dam", "skyscraper", "taj",
          "lighthouse", "crane", "generic", "outro")

_FONT_CANDIDATES = (
    "assets/fonts/Inter-Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
)
_font_cache: dict[int, ImageFont.ImageFont] = {}


def _font(size: int):
    size = max(10, int(size))
    if size not in _font_cache:
        fnt = None
        for path in _FONT_CANDIDATES:
            try:
                fnt = ImageFont.truetype(path, size)
                break
            except Exception:
                continue
        _font_cache[size] = fnt or ImageFont.load_default()
    return _font_cache[size]


# ------------------------------------------------------------------ helpers
def _lerp(a, b, k):
    return a + (b - a) * max(0.0, min(1.0, k))


def _ease(k):
    k = max(0.0, min(1.0, k))
    return k * k * (3 - 2 * k)


def _pop(k, delay=0.0):
    """0->1 pop-in with a slight overshoot, starting after `delay`."""
    k = _ease((k - delay) / max(0.01, 1 - delay))
    return k * (1 + 0.12 * math.sin(k * math.pi))


class Ctx:
    """Layout context: fractions of the frame + a unit scale U (1.0 at 1080)."""

    def __init__(self, w: int, h: int, variant: int = 0):
        self.w, self.h = w, h
        self.portrait = h >= w
        self.u = min(w, h) / 1080.0
        self.variant = variant
        self.safe_y = h * (0.855 if self.portrait else 0.845)  # captions below

    def x(self, f): return f * self.w
    def y(self, f): return f * self.h


def _text(d, cx, y, s, size, fill="white", stroke=6, stroke_fill=(18, 34, 74)):
    d.text((cx, y), s, font=_font(size), fill=fill, anchor="ma",
           stroke_width=max(0, int(stroke)), stroke_fill=stroke_fill)


def _wrap(d, s, size, max_w):
    words, lines, cur = str(s).split(), [], ""
    for word in words:
        trial = (cur + " " + word).strip()
        if d.textlength(trial, font=_font(size)) <= max_w or not cur:
            cur = trial
        else:
            lines.append(cur)
            cur = word
    if cur:
        lines.append(cur)
    return lines


def hook_banner(d, c: Ctx, text: str):
    """Big hook text pinned to the TOP of the frame (captions live at bottom)."""
    if not text:
        return
    size = (76 if c.portrait else 62) * c.u
    lines = _wrap(d, str(text).upper(), size, c.w * 0.92)[:2]
    # shrink until the longest line fits
    while lines and max(d.textlength(ln, font=_font(size)) for ln in lines) > c.w * 0.94 and size > 26:
        size *= 0.92
        lines = _wrap(d, str(text).upper(), size, c.w * 0.92)[:2]
    y = c.h * 0.028
    for ln in lines:
        _text(d, c.w / 2, y, ln, size, fill=(255, 214, 64), stroke=9 * c.u)
        y += size * 1.14


def caption_bar(d, c: Ctx, text: str):
    """Standalone-only caption strip in the bottom safe zone. The pipeline
    does not use this (it burns ASS captions there instead)."""
    top = c.safe_y
    d.rectangle([0, top, c.w, c.h], fill=(12, 18, 38))
    d.rectangle([0, top, c.w, top + 7 * c.u], fill=(255, 190, 40))
    size = 52 * c.u
    lines = _wrap(d, text, size, c.w * 0.9)[:3]
    y = top + ((c.h - top) - len(lines) * size * 1.25) / 2
    for ln in lines:
        _text(d, c.w / 2, y, ln, size, stroke=0)
        y += size * 1.25


def _waves(d, c, y_base, t, color=(150, 225, 255), amp=None):
    amp = amp or 12 * c.u
    pts = [(x, y_base + amp * math.sin(x / (90 * c.u + 1) + t * 3.2))
           for x in range(0, c.w + 1, max(8, int(18 * c.u)))]
    d.line(pts, fill=color, width=max(2, int(6 * c.u)))


def _fish(d, c, x, y, s, t, color=(255, 150, 80)):
    y += 9 * c.u * math.sin(t * 4 + x / 60.0)
    d.ellipse([x - s, y - s * 0.55, x + s, y + s * 0.55], fill=color)
    d.polygon([(x - s, y), (x - s * 1.7, y - s * 0.7), (x - s * 1.7, y + s * 0.7)], fill=color)
    d.ellipse([x + s * 0.32, y - s * 0.24, x + s * 0.62, y + s * 0.06], fill="white")
    d.ellipse([x + s * 0.44, y - s * 0.15, x + s * 0.58, y - s * 0.02], fill=(20, 20, 30))


def _bubbles(d, c, t, region, n=12):
    x0, y0, x1, y1 = region
    for i in range(n):
        x = x0 + ((i * 173) % max(1, int(x1 - x0)))
        y = y1 - ((t * 85 * c.u + i * 131 * c.u) % max(1.0, y1 - y0))
        r = (6 + (i % 4) * 4) * c.u
        d.ellipse([x - r, y - r, x + r, y + r], outline=(195, 238, 255),
                  width=max(2, int(3 * c.u)))


def _flag(d, c, x, y, t, color=(235, 70, 70), s=1.0):
    """Waving flag on a pole — planted-on-the-map storytelling prop."""
    pole_h = 150 * c.u * s
    d.line([(x, y), (x, y - pole_h)], fill=(90, 70, 50), width=max(3, int(8 * c.u * s)))
    fw, fh = 108 * c.u * s, 66 * c.u * s
    wave = 10 * c.u * s * math.sin(t * 6)
    d.polygon([(x, y - pole_h), (x + fw, y - pole_h + fh * 0.18 + wave),
               (x + fw, y - pole_h + fh * 0.82 + wave), (x, y - pole_h + fh)],
              fill=color)
    d.ellipse([x + fw * 0.34, y - pole_h + fh * 0.28 + wave * 0.5,
               x + fw * 0.62, y - pole_h + fh * 0.72 + wave * 0.5], fill="white")


def _stamp(img, c, cx, cy, text, k, color=(220, 60, 60)):
    """Rubber-stamp badge that slams in late in the beat (k > 0.6)."""
    if k < 0.6:
        return
    s = _pop((k - 0.6) / 0.4)
    if s < 0.20:            # too small to draw safely; skip until it pops in
        return
    size = max(8, int(56 * c.u * s))
    probe = ImageDraw.Draw(Image.new("RGB", (8, 8)))
    tw = probe.textlength(text, font=_font(size))
    layer = Image.new("RGBA", (max(32, int(tw + 72 * c.u * s)),
                               max(32, int(128 * c.u * s))), (0, 0, 0, 0))
    ld = ImageDraw.Draw(layer)
    ld.rounded_rectangle([6, 6, layer.width - 6, layer.height - 6],
                         radius=max(0, min(24 * c.u * s,
                                           (layer.height - 12) / 2,
                                           (layer.width - 12) / 2)),
                         outline=color + (235,),
                         width=max(3, int(9 * c.u * s)))
    ld.text((layer.width / 2, layer.height / 2), text, font=_font(size),
            fill=color + (235,), anchor="mm")
    layer = layer.rotate(9, expand=True, resample=Image.BICUBIC)
    img.paste(layer, (int(cx - layer.width / 2), int(cy - layer.height / 2)), layer)


# --------------------------------------------------------------- characters
def draw_person(d, c: Ctx, cx, ground_y, s=1.0, t=0.0, pose="point",
                engineer=True, shirt=(50, 110, 200), skin=(255, 205, 160),
                mood="happy"):
    """Cute cartoon person. s=1 is ~520*u px tall. pose: point|wave|thumbsup|idle|carry."""
    u = c.u * s
    bob = 8 * u * math.sin(t * 5)
    hip_y = ground_y - 210 * u + bob
    for dx in (-46, 46):                                   # legs + boots
        d.line([(cx + dx * u, hip_y), (cx + dx * u, ground_y - 34 * u)],
               fill=(45, 70, 130), width=max(2, int(44 * u)))
        d.rounded_rectangle([cx + dx * u - 38 * u, ground_y - 40 * u,
                             cx + dx * u + 52 * u, ground_y],
                            radius=16 * u, fill=(60, 45, 35))
    d.rounded_rectangle([cx - 105 * u, hip_y - 215 * u, cx + 105 * u, hip_y + 26 * u],
                        radius=48 * u, fill=shirt)         # torso
    if engineer:                                           # hi-vis vest
        for x0, x1 in ((-105, -18), (18, 105)):
            d.rounded_rectangle([cx + x0 * u, hip_y - 215 * u, cx + x1 * u, hip_y + 26 * u],
                                radius=40 * u, fill=(255, 130, 30))
        d.rectangle([cx - 105 * u, hip_y - 96 * u, cx + 105 * u, hip_y - 62 * u],
                    fill=(255, 225, 90))
    shoulder_y = hip_y - 180 * u
    swing = 14 * u * math.sin(t * 5)
    d.line([(cx - 100 * u, shoulder_y), (cx - 158 * u, shoulder_y + 165 * u + swing)],
           fill=shirt, width=max(2, int(42 * u)))          # left arm
    d.ellipse([cx - 186 * u, shoulder_y + 140 * u + swing,
               cx - 130 * u, shoulder_y + 196 * u + swing], fill=skin)
    if pose == "wave":
        ang = -2.25 + 0.45 * math.sin(t * 9)
        hx, hy = cx + 100 * u + 185 * u * math.cos(ang), shoulder_y + 185 * u * math.sin(ang)
    elif pose == "thumbsup":
        hx, hy = cx + 215 * u, shoulder_y - 95 * u + 8 * u * math.sin(t * 6)
    elif pose == "carry":
        hx, hy = cx + 190 * u, shoulder_y + 60 * u + 6 * u * math.sin(t * 7)
    elif pose == "point":
        hx, hy = cx + 275 * u, shoulder_y - 40 * u + 16 * u * math.sin(t * 6)
    else:
        hx, hy = cx + 158 * u, shoulder_y + 165 * u - swing
    d.line([(cx + 100 * u, shoulder_y), (hx, hy)], fill=shirt, width=max(2, int(42 * u)))
    d.ellipse([hx - 30 * u, hy - 30 * u, hx + 30 * u, hy + 30 * u], fill=skin)
    if pose == "point":
        d.line([(hx + 18 * u, hy - 6 * u), (hx + 74 * u, hy - 12 * u)],
               fill=skin, width=max(2, int(20 * u)))
    if pose == "thumbsup":
        d.rounded_rectangle([hx - 12 * u, hy - 80 * u, hx + 20 * u, hy - 18 * u],
                            radius=14 * u, fill=skin)
    if pose == "carry":                                    # carried block
        d.rounded_rectangle([hx - 62 * u, hy - 118 * u, hx + 78 * u, hy - 22 * u],
                            radius=14 * u, fill=(215, 200, 180),
                            outline=(160, 140, 110), width=max(2, int(5 * u)))
    head_cy, r = hip_y - 320 * u, 118 * u                  # head
    d.ellipse([cx - r, head_cy - r, cx + r, head_cy + r], fill=skin)
    for dx in (-72, 72):                                   # cheeks
        d.ellipse([cx + dx * u - 26 * u, head_cy + 34 * u,
                   cx + dx * u + 26 * u, head_cy + 72 * u], fill=(255, 165, 150))
    blink = (t % 3.0) < 0.13
    for dx in (-44, 44):                                   # eyes
        ex, ey = cx + dx * u, head_cy - 8 * u
        if blink:
            d.line([(ex - 20 * u, ey), (ex + 20 * u, ey)], fill=(30, 25, 25),
                   width=max(2, int(8 * u)))
        else:
            d.ellipse([ex - 23 * u, ey - 30 * u, ex + 23 * u, ey + 30 * u], fill="white")
            look = 6 * u * math.sin(t * 1.7)
            d.ellipse([ex - 11 * u + look, ey - 14 * u, ex + 11 * u + look, ey + 14 * u],
                      fill=(30, 25, 25))
            d.ellipse([ex - 4 * u + look, ey - 11 * u, ex + 5 * u + look, ey - 2 * u],
                      fill="white")
    if mood == "wow":
        d.ellipse([cx - 24 * u, head_cy + 34 * u, cx + 24 * u, head_cy + 88 * u],
                  fill=(140, 70, 50))
    elif mood == "worried":
        d.arc([cx - 42 * u, head_cy + 52 * u, cx + 42 * u, head_cy + 110 * u],
              start=200, end=340, fill=(140, 70, 50), width=max(2, int(9 * u)))
    else:
        d.arc([cx - 42 * u, head_cy + 18 * u, cx + 42 * u, head_cy + 86 * u],
              start=15, end=165, fill=(140, 70, 50), width=max(2, int(9 * u)))
    if engineer:                                           # hard hat
        d.pieslice([cx - r - 8 * u, head_cy - r - 58 * u, cx + r + 8 * u, head_cy + 6 * u],
                   start=180, end=360, fill=(255, 195, 30))
        d.rounded_rectangle([cx - r - 34 * u, head_cy - 66 * u, cx + r + 34 * u,
                             head_cy - 30 * u], radius=18 * u, fill=(255, 170, 20))
        d.rounded_rectangle([cx - 26 * u, head_cy - r - 62 * u, cx + 26 * u,
                             head_cy - 58 * u], radius=16 * u, fill=(255, 215, 80))
    else:                                                  # hair cap
        d.pieslice([cx - r, head_cy - r - 16 * u, cx + r, head_cy + 30 * u],
                   start=180, end=360, fill=(70, 48, 32))


def draw_map_blob(d, c: Ctx, cx, cy, rx, ry, t=0.0, color=(110, 205, 110),
                  mood="happy", look=0.0, seed=1, label=None):
    """Animated land/country blob character with eyes, feet and expression."""
    wob = 1 + 0.02 * math.sin(t * 3 + seed)
    pts = []
    for i in range(40):
        a = i / 40 * 2 * math.pi
        bump = 1 + 0.10 * math.sin(a * 3 + seed * 2.1) + 0.06 * math.sin(a * 5 + seed)
        pts.append((cx + rx * bump * wob * math.cos(a), cy + ry * bump * math.sin(a)))
    d.polygon(pts, fill=color, outline=(40, 110, 60), width=max(2, int(7 * c.u)))
    for dx in (-0.42, 0.42):                               # feet
        fx, fy = cx + dx * rx, cy + ry * 1.02
        d.ellipse([fx - rx * 0.20, fy - ry * 0.07, fx + rx * 0.24, fy + ry * 0.09],
                  fill=(70, 55, 45))
    blink = ((t + seed) % 3.4) < 0.13
    for dx in (-0.30, 0.30):                               # eyes
        ex, ey, er = cx + dx * rx, cy - ry * 0.18, rx * 0.17
        if blink:
            d.line([(ex - er, ey), (ex + er, ey)], fill=(30, 35, 30),
                   width=max(2, int(8 * c.u)))
        else:
            d.ellipse([ex - er, ey - er * 1.25, ex + er, ey + er * 1.25], fill="white")
            px = ex + look * er * 0.45
            d.ellipse([px - er * 0.45, ey - er * 0.5, px + er * 0.45, ey + er * 0.5],
                      fill=(30, 35, 30))
            d.ellipse([px - er * 0.16, ey - er * 0.42, px + er * 0.14, ey - er * 0.12],
                      fill="white")
    mw, my = rx * 0.34, cy + ry * 0.22                     # mouth by mood
    if mood == "wow":
        d.ellipse([cx - mw * 0.45, my - ry * 0.10, cx + mw * 0.45, my + ry * 0.24],
                  fill=(120, 55, 45))
    elif mood == "worried":
        d.arc([cx - mw, my + ry * 0.05, cx + mw, my + ry * 0.55],
              start=200, end=340, fill=(50, 70, 50), width=max(2, int(9 * c.u)))
    else:
        d.arc([cx - mw, my - ry * 0.28, cx + mw, my + ry * 0.30],
              start=15, end=165, fill=(50, 70, 50), width=max(2, int(9 * c.u)))
    for dx in (-0.58, 0.58):                               # cheeks
        d.ellipse([cx + dx * rx - rx * 0.13, cy + ry * 0.16,
                   cx + dx * rx + rx * 0.13, cy + ry * 0.34], fill=(255, 170, 155))
    if label:
        _text(d, cx, cy + ry * 0.50, str(label).upper(), rx * 0.30,
              stroke=6 * c.u, stroke_fill=(40, 110, 60))


# ------------------------------------------------------------------- scenes
def _sky(d, c, t, top=(120, 200, 245), bottom=None):
    d.rectangle([0, 0, c.w, c.h], fill=top)
    if bottom:
        for i in range(24):                                # cheap vertical gradient
            col = tuple(int(_lerp(top[j], bottom[j], i / 23)) for j in range(3))
            d.rectangle([0, c.h * i / 24, c.w, c.h * (i + 1) / 24 + 1], fill=col)
    sx, sy, sr = c.x(0.86), c.y(0.10), 86 * c.u
    d.ellipse([sx - sr, sy - sr, sx + sr, sy + sr], fill=(255, 225, 90))
    for i, (fx, fy) in enumerate([(0.14, 0.13), (0.52, 0.09), (0.30, 0.20)]):
        cx = ((fx * c.w + t * 24 * c.u * (i + 1)) % (c.w + 340 * c.u)) - 170 * c.u
        cy = fy * c.h
        for dx, dy, r in [(0, 0, 62), (66, 12, 48), (-66, 14, 46)]:
            r *= c.u
            d.ellipse([cx + dx * c.u - r, cy + dy * c.u - r * 0.62,
                       cx + dx * c.u + r, cy + dy * c.u + r * 0.62], fill="white")


def _sea(d, c, t, sea_y):
    d.rectangle([0, sea_y, c.w, c.h], fill=(35, 130, 205))
    for i in range(4):
        _waves(d, c, sea_y + (44 + i * 115) * c.u, t + i)


def _ground(d, c, gy, color=(120, 195, 105)):
    d.rectangle([0, gy, c.w, c.h], fill=color)
    d.rectangle([0, gy, c.w, gy + 14 * c.u], fill=tuple(max(0, v - 28) for v in color))


def _crane(d, c, x, base_y, top_y, t, load=True):
    u = c.u
    d.line([(x, base_y), (x, top_y)], fill=(240, 170, 40), width=max(3, int(26 * u)))
    d.line([(x, top_y), (x - 330 * u, top_y)], fill=(240, 170, 40), width=max(3, int(22 * u)))
    d.line([(x, top_y + 90 * u), (x - 300 * u, top_y)], fill=(200, 140, 30),
           width=max(2, int(9 * u)))
    if load:
        hx = x - 260 * u
        hy = top_y + (150 + 80 * math.sin(t * 1.6)) * u
        d.line([(hx, top_y), (hx, hy)], fill=(60, 60, 70), width=max(2, int(7 * u)))
        d.rectangle([hx - 78 * u, hy, hx + 78 * u, hy + 96 * u],
                    fill=(205, 212, 222), outline=(140, 150, 165),
                    width=max(2, int(6 * u)))


def scene_map(img, d, c, t, k, spec):
    """Two land blobs face each other over the sea; dotted route + flag."""
    _sky(d, c, t)
    sea_y = c.y(0.44 if c.portrait else 0.52)
    _sea(d, c, t, sea_y)
    drop = (1 - _pop(k)) * -0.22 * c.h
    rx, ry = c.w * (0.205 if c.portrait else 0.13), c.h * (0.135 if c.portrait else 0.21)
    cy = c.y(0.36 if c.portrait else 0.42) + drop
    mood = spec.get("mood") or ("wow" if k < 0.55 else "happy")
    draw_map_blob(d, c, c.x(0.235), cy, rx, ry, t, color=(105, 205, 115),
                  mood=mood, look=1, seed=1, label=spec.get("label") or "LAND A")
    draw_map_blob(d, c, c.x(0.775), cy, rx, ry, t, color=(250, 200, 95),
                  mood=mood, look=-1, seed=4, label=spec.get("label2") or "LAND B")
    if k > 0.3:                                            # dotted route
        n = 9
        for i in range(n):
            f = i / (n - 1)
            if f > (k - 0.3) / 0.7:
                break
            x = _lerp(c.x(0.31), c.x(0.70), f)
            y = sea_y + c.h * 0.10 + c.h * 0.07 * math.sin(f * math.pi) \
                + 8 * c.u * math.sin(t * 4 + i)
            r = (14 + 5 * math.sin(t * 6 + i)) * c.u
            d.ellipse([x - r, y - r, x + r, y + r], fill=(255, 225, 90))
    _flag(d, c, c.x(0.235), cy - ry * 0.92, t, s=0.9)
    _fish(d, c, c.x(0.15) + (t * 60 * c.u) % (c.w * 0.65), c.y(0.66), 42 * c.u, t)
    _fish(d, c, c.x(0.85) - (t * 45 * c.u) % (c.w * 0.55), c.y(0.74), 34 * c.u, t,
          color=(255, 120, 160))
    _bubbles(d, c, t, (c.x(0.06), sea_y + 40 * c.u, c.x(0.94), c.safe_y))
    draw_person(d, c, c.x(0.27), c.safe_y, s=0.92 if c.portrait else 0.78,
                t=t, pose="point", mood="wow" if k < 0.4 else "happy")
    _stamp(img, c, c.x(0.72), c.y(0.70), spec.get("stamp") or "WOW!", k)


def scene_tunnel(img, d, c, t, k, spec):
    """Cross-section: sea, seabed, giant TBM digging, train at the end."""
    _sky(d, c, t)
    sea_top, bed_y = c.y(0.24), c.y(0.50 if c.portrait else 0.56)
    d.rectangle([0, sea_top, c.w, bed_y], fill=(35, 130, 205))
    _waves(d, c, sea_top + 36 * c.u, t)
    _waves(d, c, sea_top + (bed_y - sea_top) * 0.45, t + 1)
    _fish(d, c, c.x(0.12) + (t * 70 * c.u) % (c.w * 0.72),
          sea_top + (bed_y - sea_top) * 0.62, 40 * c.u, t)
    _bubbles(d, c, t, (c.x(0.05), sea_top + 30 * c.u, c.x(0.95), bed_y - 20 * c.u))
    d.rectangle([0, bed_y, c.w, c.h], fill=(150, 115, 80))          # rock
    for i in range(26):
        x, y = (i * 197 * c.u) % c.w, bed_y + 40 * c.u + (i * 149 * c.u) % max(1, c.safe_y - bed_y)
        d.ellipse([x, y, x + 34 * c.u, y + 20 * c.u], fill=(128, 96, 66))
    ty = bed_y + (c.safe_y - bed_y) * 0.52
    tr = (c.safe_y - bed_y) * 0.34                                   # tunnel radius
    tbm_x = _lerp(c.x(0.24), c.x(0.66), _ease(k))
    d.rectangle([-40, ty - tr, tbm_x, ty + tr], fill=(70, 78, 95))  # dug tunnel
    d.ellipse([tbm_x - tr, ty - tr, tbm_x + tr, ty + tr], fill=(70, 78, 95))
    for i in range(7):                                               # concrete rings
        x = c.x(0.06) + i * c.w * 0.12
        if x < tbm_x - tr * 0.4:
            d.arc([x - tr * 0.42, ty - tr, x + tr * 0.42, ty + tr], 90, 270,
                  fill=(200, 210, 225), width=max(2, int(15 * c.u)))
    if k > 0.78:                                                     # train zooms out
        tx = _lerp(-c.w * 0.45, c.w * 1.05, (k - 0.78) / 0.22)
        th = tr * 0.62
        d.rounded_rectangle([tx, ty - th, tx + c.w * 0.42, ty + th],
                            radius=th * 0.7, fill=(235, 70, 70))
        for i in range(4):
            wx = tx + c.w * 0.04 + i * c.w * 0.095
            d.rounded_rectangle([wx, ty - th * 0.68, wx + c.w * 0.065, ty + th * 0.08],
                                radius=14 * c.u, fill=(190, 235, 255))
    u = c.u
    d.rounded_rectangle([tbm_x - 40 * u, ty - tr * 0.9, tbm_x + 235 * u, ty + tr * 0.9],
                        radius=55 * u, fill=(240, 170, 40))          # TBM body
    d.rectangle([tbm_x + 40 * u, ty - tr * 0.9, tbm_x + 95 * u, ty + tr * 0.9],
                fill=(210, 90, 40))
    cx, cr = tbm_x + 268 * u, tr * 1.08                              # cutter head
    d.ellipse([cx - cr, ty - cr, cx + cr, ty + cr], fill=(190, 200, 215),
              outline=(90, 100, 120), width=max(2, int(10 * u)))
    for i in range(8):
        a = t * 5 + i * math.pi / 4
        x2, y2 = cx + cr * 0.92 * math.cos(a), ty + cr * 0.92 * math.sin(a)
        d.line([(cx, ty), (x2, y2)], fill=(110, 120, 140), width=max(2, int(19 * u)))
        d.ellipse([x2 - 19 * u, y2 - 19 * u, x2 + 19 * u, y2 + 19 * u], fill=(80, 90, 110))
    d.ellipse([cx - 40 * u, ty - 40 * u, cx + 40 * u, ty + 40 * u], fill=(240, 170, 40))
    for i in range(5):                                               # conveyor rocks
        x = tbm_x - 90 * u - ((t * 160 * u + i * 90 * u) % (420 * u))
        d.ellipse([x, ty + tr * 0.52, x + 40 * u, ty + tr * 0.52 + 34 * u],
                  fill=(110, 85, 60))
    draw_person(d, c, c.x(0.20), c.safe_y, s=0.78 if c.portrait else 0.66,
                t=t, pose="wave")
    _stamp(img, c, c.x(0.78), c.y(0.20), spec.get("stamp") or "DIGGING!", k)


def scene_bridge(img, d, c, t, k, spec):
    """Bridge pillar rising from a cofferdam in the sea, crane + deck."""
    _sky(d, c, t)
    sea_y = c.y(0.46 if c.portrait else 0.54)
    _sea(d, c, t, sea_y)
    cx = c.x(0.52)
    ring_y = sea_y + c.h * 0.075
    d.ellipse([cx - 255 * c.u, ring_y - 105 * c.u, cx + 255 * c.u, ring_y + 105 * c.u],
              fill=(120, 135, 155))                                  # cofferdam
    d.ellipse([cx - 198 * c.u, ring_y - 74 * c.u, cx + 198 * c.u, ring_y + 74 * c.u],
              fill=(185, 200, 215))
    deck_y = c.y(0.30 if c.portrait else 0.34)
    pillar_top = _lerp(ring_y - 40 * c.u, deck_y + 58 * c.u, _ease(k))
    d.rectangle([cx - 66 * c.u, pillar_top, cx + 66 * c.u, ring_y + 30 * c.u],
                fill=(205, 212, 222), outline=(140, 150, 165), width=max(2, int(6 * c.u)))
    deck_x = _lerp(-c.w * 0.55, c.x(0.02), _ease(min(1, k * 1.15)))
    d.rectangle([deck_x, deck_y, deck_x + c.w * 0.62, deck_y + 58 * c.u],
                fill=(90, 100, 120))                                 # deck
    for i in range(6):
        x = deck_x + 30 * c.u + i * c.w * 0.10
        d.rectangle([x, deck_y + 58 * c.u, x + 28 * c.u, deck_y + 112 * c.u],
                    fill=(90, 100, 120))
    if k > 0.55:                                                     # car crosses
        car_x = _lerp(c.x(0.04), c.x(0.52), (k - 0.55) / 0.45)
        d.rounded_rectangle([car_x, deck_y - 62 * c.u, car_x + 150 * c.u, deck_y - 6 * c.u],
                            radius=22 * c.u, fill=(235, 70, 70))
        d.rounded_rectangle([car_x + 34 * c.u, deck_y - 104 * c.u,
                             car_x + 112 * c.u, deck_y - 56 * c.u],
                            radius=18 * c.u, fill=(190, 235, 255))
        for wx in (car_x + 34 * c.u, car_x + 116 * c.u):
            d.ellipse([wx - 20 * c.u, deck_y - 24 * c.u, wx + 20 * c.u, deck_y + 14 * c.u],
                      fill=(40, 40, 50))
    _crane(d, c, c.x(0.86), c.y(0.68), c.y(0.26), t)
    draw_map_blob(d, c, c.x(0.19), c.y(0.38 if c.portrait else 0.44),
                  c.w * (0.16 if c.portrait else 0.10), c.h * (0.105 if c.portrait else 0.16),
                  t, color=(105, 205, 115), mood="wow", look=1, seed=2, label="LAND")
    _fish(d, c, c.x(0.12) + (t * 60 * c.u) % (c.w * 0.7), c.y(0.72), 40 * c.u, t)
    _bubbles(d, c, t, (c.x(0.05), sea_y + 60 * c.u, c.x(0.95), c.safe_y))
    draw_person(d, c, c.x(0.26), c.safe_y, s=0.85 if c.portrait else 0.72,
                t=t, pose="point")
    _stamp(img, c, c.x(0.74), c.y(0.72), spec.get("stamp") or "IN THE SEA!", k)


def scene_dam(img, d, c, t, k, spec):
    """Curved dam holding back a lake; water level rises, spillway flows."""
    _sky(d, c, t)
    gy = c.y(0.78 if c.portrait else 0.80)
    _ground(d, c, gy, color=(105, 180, 95))
    dam_x, dam_w = c.x(0.50), c.w * (0.30 if c.portrait else 0.20)
    dam_top = c.y(0.30 if c.portrait else 0.32)
    lake_y = _lerp(gy - c.h * 0.06, dam_top + c.h * 0.05, _ease(k))
    d.rectangle([0, lake_y, dam_x, gy], fill=(45, 145, 215))         # lake
    for i in range(3):
        _waves(d, c, lake_y + (36 + i * 105) * c.u, t + i)
    d.polygon([(dam_x, dam_top), (dam_x + dam_w * 0.42, dam_top),
               (dam_x + dam_w, gy), (dam_x - dam_w * 0.10, gy)],
              fill=(198, 206, 218), outline=(140, 150, 165))        # dam wall
    for i in range(5):                                               # wall stripes
        f = i / 5
        y = _lerp(dam_top + 30 * c.u, gy - 20 * c.u, f)
        d.line([(dam_x - dam_w * 0.10 + dam_w * 0.10 * f, y),
                (dam_x + dam_w * (0.42 + 0.58 * f), y)],
               fill=(170, 180, 196), width=max(2, int(7 * c.u)))
    if k > 0.45:                                                     # spillway
        sx = dam_x + dam_w * 0.78
        for i in range(4):
            off = ((t * 260 * c.u + i * 90 * c.u) % (gy - dam_top))
            d.ellipse([sx - 26 * c.u, dam_top + off, sx + 26 * c.u,
                       dam_top + off + 54 * c.u], fill=(170, 225, 255))
        d.ellipse([sx - 90 * c.u, gy - 26 * c.u, sx + 120 * c.u, gy + 30 * c.u],
                  fill=(170, 225, 255))
    d.rectangle([dam_x - 30 * c.u, dam_top - 26 * c.u, dam_x + dam_w * 0.55, dam_top],
                fill=(90, 100, 120))                                 # road on top
    _flag(d, c, dam_x + dam_w * 0.2, dam_top - 26 * c.u, t, color=(60, 160, 240), s=0.8)
    draw_map_blob(d, c, c.x(0.20), c.y(0.40 if c.portrait else 0.46),
                  c.w * (0.155 if c.portrait else 0.095), c.h * (0.10 if c.portrait else 0.15),
                  t, color=(105, 205, 115), mood="worried" if k < 0.5 else "happy",
                  look=1, seed=3, label="RIVER")
    draw_person(d, c, c.x(0.80), c.safe_y, s=0.85 if c.portrait else 0.72,
                t=t, pose="thumbsup" if k > 0.6 else "point")
    _stamp(img, c, c.x(0.26), c.y(0.70), spec.get("stamp") or "HOLDS IT BACK!", k)


def scene_skyscraper(img, d, c, t, k, spec):
    """Tower growing floor by floor with a climbing crane; deep foundation."""
    _sky(d, c, t, top=(110, 190, 240), bottom=(205, 235, 250))
    gy = c.y(0.72 if c.portrait else 0.76)
    _ground(d, c, gy, color=(150, 150, 160))
    d.rectangle([0, gy + c.h * 0.055, c.w, c.h], fill=(120, 95, 70))  # underground
    bx, bw = c.x(0.40), c.w * (0.30 if c.portrait else 0.20)
    for i in range(4):                                               # foundation piles
        px = bx + bw * (0.14 + i * 0.24)
        d.rectangle([px - 17 * c.u, gy, px + 17 * c.u, c.safe_y - 6 * c.u],
                    fill=(105, 112, 128))
    floors = 9
    built = max(1, int(round(_ease(k) * floors)))
    floor_h = (gy - c.y(0.20)) / floors
    for i in range(built):
        y1 = gy - i * floor_h
        y0 = y1 - floor_h
        d.rectangle([bx, y0, bx + bw, y1],
                    fill=(120, 180, 230) if i % 2 else (95, 160, 220),
                    outline=(70, 110, 160), width=max(2, int(4 * c.u)))
        for j in range(3):                                           # windows
            wx = bx + bw * (0.10 + j * 0.30)
            lit = (i * 3 + j + int(t * 2)) % 5 == 0
            d.rectangle([wx, y0 + floor_h * 0.22, wx + bw * 0.19, y1 - floor_h * 0.22],
                        fill=(255, 235, 150) if lit else (215, 240, 255))
    top_y = gy - built * floor_h
    _crane(d, c, bx + bw + 150 * c.u, gy, max(c.y(0.16), top_y - 120 * c.u), t)
    if built >= floors:
        _flag(d, c, bx + bw / 2, top_y, t, s=0.85)
    draw_person(d, c, c.x(0.20), c.safe_y, s=0.85 if c.portrait else 0.72,
                t=t, pose="point", mood="wow")
    draw_person(d, c, c.x(0.84), c.safe_y, s=0.72 if c.portrait else 0.62,
                t=t + 1.3, pose="carry", shirt=(240, 160, 60))
    _stamp(img, c, c.x(0.76), c.y(0.30), spec.get("stamp") or "SO TALL!", k)


def scene_taj(img, d, c, t, k, spec):
    """Taj Mahal assembling: platform, walls, dome, minarets, elephants, pool."""
    _sky(d, c, t, top=(250, 190, 140), bottom=(255, 230, 190))       # sunrise
    gy = c.y(0.70 if c.portrait else 0.74)
    _ground(d, c, gy, color=(110, 185, 100))
    cx = c.x(0.50)
    plat_w, plat_h = c.w * (0.72 if c.portrait else 0.52), c.h * 0.045
    d.rectangle([cx - plat_w / 2, gy - plat_h, cx + plat_w / 2, gy],
                fill=(225, 215, 200), outline=(180, 165, 145), width=max(2, int(5 * c.u)))
    body_w = plat_w * 0.52
    body_h = c.h * (0.20 if c.portrait else 0.26) * _ease(min(1, k * 1.6))
    body_y = gy - plat_h
    if body_h > 8:
        d.rectangle([cx - body_w / 2, body_y - body_h, cx + body_w / 2, body_y],
                    fill=(250, 246, 238), outline=(195, 182, 165),
                    width=max(2, int(5 * c.u)))
        aw, ah = body_w * 0.24, body_h * 0.72                        # great arch
        if ah > aw / 2 + 4:      # else arch rect would invert (y1 < y0)
            d.pieslice([cx - aw / 2, body_y - ah, cx + aw / 2, body_y - ah + aw],
                       start=180, end=360, fill=(120, 105, 95))
            d.rectangle([cx - aw / 2, body_y - ah + aw / 2, cx + aw / 2, body_y],
                        fill=(120, 105, 95))
        for dx in (-0.36, 0.36):                                     # side arches
            ax = cx + dx * body_w
            arch_h = body_h * 0.52
            if arch_h > 8:
                d.rounded_rectangle([ax - body_w * 0.07, body_y - arch_h,
                                     ax + body_w * 0.07, body_y],
                                    radius=min(body_w * 0.07, arch_h / 2),
                                    fill=(205, 195, 180))
    dome_k = _pop(k, delay=0.35)
    if dome_k > 0.05:
        dr = body_w * 0.30 * dome_k
        dome_base = body_y - body_h
        d.pieslice([cx - dr, dome_base - dr * 1.10, cx + dr, dome_base + dr * 1.10],
                   start=180, end=360, fill=(252, 249, 242),
                   outline=(195, 182, 165), width=max(2, int(5 * c.u)))
        d.line([(cx, dome_base - dr * 1.10), (cx, dome_base - dr * 1.10 - 54 * c.u)],
               fill=(210, 170, 60), width=max(2, int(8 * c.u)))     # finial
        d.ellipse([cx - 13 * c.u, dome_base - dr * 1.10 - 78 * c.u,
                   cx + 13 * c.u, dome_base - dr * 1.10 - 50 * c.u], fill=(230, 190, 70))
    for dx in (-0.46, 0.46):                                         # minarets
        mx = cx + dx * plat_w
        mh = c.h * (0.30 if c.portrait else 0.38) * _ease(min(1, max(0, k - 0.15) * 1.5))
        if mh > 8:
            d.rectangle([mx - 24 * c.u, gy - plat_h - mh, mx + 24 * c.u, gy - plat_h],
                        fill=(250, 246, 238), outline=(195, 182, 165),
                        width=max(2, int(4 * c.u)))
            d.pieslice([mx - 38 * c.u, gy - plat_h - mh - 52 * c.u,
                        mx + 38 * c.u, gy - plat_h - mh + 26 * c.u],
                       start=180, end=360, fill=(252, 249, 242))
    pool_y = gy + c.h * 0.035                                        # reflecting pool
    d.rectangle([cx - plat_w * 0.30, pool_y, cx + plat_w * 0.30, c.safe_y],
                fill=(120, 200, 235))
    _waves(d, c, pool_y + 34 * c.u, t, color=(220, 245, 255))
    ex = _lerp(c.x(0.06), c.x(0.24), _ease(k))                       # elephant + marble
    ey = gy + 6 * c.u
    d.ellipse([ex - 78 * c.u, ey - 118 * c.u, ex + 78 * c.u, ey - 18 * c.u],
              fill=(165, 170, 185))
    d.ellipse([ex + 52 * c.u, ey - 132 * c.u, ex + 128 * c.u, ey - 56 * c.u],
              fill=(165, 170, 185))
    d.arc([ex + 96 * c.u, ey - 96 * c.u, ex + 150 * c.u, ey - 6 * c.u],
          start=300, end=110, fill=(165, 170, 185), width=max(2, int(17 * c.u)))
    for dx in (-48, 40):
        d.rectangle([ex + dx * c.u - 15 * c.u, ey - 44 * c.u,
                     ex + dx * c.u + 15 * c.u, ey], fill=(150, 155, 172))
    d.rectangle([ex - 52 * c.u, ey - 168 * c.u, ex + 42 * c.u, ey - 112 * c.u],
                fill=(250, 246, 238), outline=(195, 182, 165), width=max(2, int(4 * c.u)))
    draw_person(d, c, c.x(0.83), c.safe_y, s=0.80 if c.portrait else 0.68,
                t=t, pose="point", engineer=False, shirt=(150, 70, 160), mood="wow")
    _stamp(img, c, c.x(0.24), c.y(0.26), spec.get("stamp") or "NO CRANES!", k)


def scene_lighthouse(img, d, c, t, k, spec):
    _sky(d, c, t, top=(90, 150, 220), bottom=(190, 225, 250))
    sea_y = c.y(0.62 if c.portrait else 0.66)
    _sea(d, c, t, sea_y)
    cx = c.x(0.50)
    d.polygon([(cx - 230 * c.u, c.safe_y), (cx - 120 * c.u, sea_y + 30 * c.u),
               (cx + 130 * c.u, sea_y + 10 * c.u), (cx + 240 * c.u, c.safe_y)],
              fill=(120, 118, 130))                                  # rock
    lh_h = c.h * (0.34 if c.portrait else 0.42) * _ease(min(1, k * 1.5))
    base_y = sea_y + 26 * c.u
    if lh_h > 8:
        stripes = 5
        for i in range(stripes):
            f0, f1 = i / stripes, (i + 1) / stripes
            w0 = _lerp(86, 52, f0) * c.u
            w1 = _lerp(86, 52, f1) * c.u
            d.polygon([(cx - w0, base_y - lh_h * f0), (cx + w0, base_y - lh_h * f0),
                       (cx + w1, base_y - lh_h * f1), (cx - w1, base_y - lh_h * f1)],
                      fill=(235, 70, 70) if i % 2 == 0 else (250, 250, 250))
        lamp_y = base_y - lh_h
        d.rectangle([cx - 46 * c.u, lamp_y - 62 * c.u, cx + 46 * c.u, lamp_y],
                    fill=(255, 235, 150), outline=(70, 70, 85), width=max(2, int(6 * c.u)))
        d.polygon([(cx - 62 * c.u, lamp_y - 62 * c.u), (cx + 62 * c.u, lamp_y - 62 * c.u),
                   (cx, lamp_y - 122 * c.u)], fill=(70, 70, 85))
        if k > 0.5:                                                  # rotating beam
            ang = t * 1.4
            for sgn in (1, -1):
                ex = cx + sgn * c.w * 0.46 * abs(math.cos(ang))
                ey = lamp_y - 31 * c.u + c.h * 0.10 * math.sin(ang) * sgn
                d.polygon([(cx, lamp_y - 31 * c.u), (ex, ey - 52 * c.u), (ex, ey + 52 * c.u)],
                          fill=(255, 244, 170))
    boat_x = _lerp(c.x(0.08), c.x(0.78), (t * 0.07) % 1.0)
    boat_y = sea_y + c.h * 0.10 + 8 * c.u * math.sin(t * 3)
    d.polygon([(boat_x - 95 * c.u, boat_y), (boat_x + 95 * c.u, boat_y),
               (boat_x + 58 * c.u, boat_y + 52 * c.u), (boat_x - 58 * c.u, boat_y + 52 * c.u)],
              fill=(160, 95, 55))
    d.polygon([(boat_x, boat_y - 128 * c.u), (boat_x, boat_y - 8 * c.u),
               (boat_x + 78 * c.u, boat_y - 8 * c.u)], fill="white")
    draw_person(d, c, c.x(0.20), c.safe_y, s=0.80 if c.portrait else 0.68,
                t=t, pose="wave")
    _stamp(img, c, c.x(0.76), c.y(0.30), spec.get("stamp") or "ON A ROCK!", k)


def scene_generic(img, d, c, t, k, spec):
    """Any other build: structure blocks stacking up + crew + map blob."""
    _sky(d, c, t)
    gy = c.y(0.76 if c.portrait else 0.78)
    _ground(d, c, gy)
    bx, bw = c.x(0.38), c.w * (0.34 if c.portrait else 0.24)
    rows = 5
    built = max(1, int(round(_ease(k) * rows)))
    row_h = (gy - c.y(0.26)) / rows
    cols = [(235, 120, 80), (250, 200, 95), (120, 200, 140), (110, 175, 235), (190, 140, 230)]
    for i in range(built):
        y1 = gy - i * row_h
        shrink = i * bw * 0.055
        d.rounded_rectangle([bx + shrink, y1 - row_h + 6 * c.u, bx + bw - shrink, y1 - 4 * c.u],
                            radius=18 * c.u, fill=cols[i % len(cols)],
                            outline=(90, 90, 110), width=max(2, int(4 * c.u)))
    if built >= rows:
        _flag(d, c, bx + bw / 2, gy - rows * row_h, t)
    _crane(d, c, c.x(0.88), gy, c.y(0.24), t)
    draw_map_blob(d, c, c.x(0.17), c.y(0.42 if c.portrait else 0.48),
                  c.w * (0.145 if c.portrait else 0.09), c.h * (0.095 if c.portrait else 0.14),
                  t, color=(105, 205, 115), mood="wow", look=1, seed=5,
                  label=spec.get("label") or "WOW")
    draw_person(d, c, c.x(0.24), c.safe_y, s=0.88 if c.portrait else 0.74,
                t=t, pose="point")
    draw_person(d, c, c.x(0.82), c.safe_y, s=0.72 if c.portrait else 0.62,
                t=t + 0.9, pose="carry", shirt=(240, 160, 60))
    _stamp(img, c, c.x(0.70), c.y(0.66), spec.get("stamp") or "BUILDING!", k)


def scene_outro(img, d, c, t, k, spec):
    _sky(d, c, t)
    sea_y = c.y(0.50 if c.portrait else 0.56)
    _sea(d, c, t, sea_y)
    rx, ry = c.w * (0.20 if c.portrait else 0.125), c.h * (0.13 if c.portrait else 0.20)
    cy = c.y(0.37 if c.portrait else 0.43)
    draw_map_blob(d, c, c.x(0.24), cy, rx, ry, t, color=(105, 205, 115),
                  mood="happy", look=1, seed=1, label=spec.get("label") or "LAND A")
    draw_map_blob(d, c, c.x(0.76), cy, rx, ry, t, color=(250, 200, 95),
                  mood="happy", look=-1, seed=4, label=spec.get("label2") or "LAND B")
    hx, hy = c.x(0.50), cy - ry * 0.25 + 14 * c.u * math.sin(t * 4)
    s = (60 + 8 * math.sin(t * 4)) * c.u
    d.ellipse([hx - s, hy - s * 0.8, hx, hy + s * 0.25], fill=(245, 80, 110))
    d.ellipse([hx, hy - s * 0.8, hx + s, hy + s * 0.25], fill=(245, 80, 110))
    d.polygon([(hx - s * 0.92, hy), (hx + s * 0.92, hy), (hx, hy + s * 1.25)],
              fill=(245, 80, 110))
    draw_person(d, c, c.x(0.50), c.safe_y, s=1.0 if c.portrait else 0.82,
                t=t, pose="thumbsup")
    _stamp(img, c, c.x(0.50), c.y(0.66), spec.get("stamp") or "THAT'S BUILT!", k)


_SCENE_FNS = {"map": scene_map, "tunnel": scene_tunnel, "bridge": scene_bridge,
              "dam": scene_dam, "skyscraper": scene_skyscraper, "taj": scene_taj,
              "lighthouse": scene_lighthouse, "crane": scene_generic,
              "generic": scene_generic, "outro": scene_outro}

_KEYWORDS = [
    ("taj", ("taj mahal", "taj", "mumtaz", "shah jahan")),
    ("tunnel", ("tunnel", "under the sea", "underwater", "channel tunnel", "drill", "boring machine", "tbm")),
    ("bridge", ("bridge", "pillar", "cofferdam", "suspension", "cable", "span")),
    ("dam", ("dam", "reservoir", "hydro", "river", "spillway")),
    ("skyscraper", ("skyscraper", "tower", "burj", "building", "foundation", "floors", "eiffel")),
    ("lighthouse", ("lighthouse",)),
    ("map", ("country", "countries", "map", "border", "island", "continent", "land")),
    ("crane", ("crane", "construction", "concrete", "steel", "workers", "built", "build")),
]


def infer_scene(text: str) -> str:
    low = " " + str(text or "").lower() + " "
    for scene, words in _KEYWORDS:
        if any(w in low for w in words):
            return scene
    return "generic"


# ---------------------------------------------------------------------- API
def render_frame(spec: dict, w: int, h: int, t: float, dur: float = 4.0,
                 variant: int = 0, caption: str | None = None) -> Image.Image:
    """One cartoon frame. t = seconds into the beat, dur = beat length."""
    spec = dict(spec or {})
    scene = spec.get("scene")
    if scene not in _SCENE_FNS:
        scene = infer_scene(" ".join(str(spec.get(k) or "") for k in
                                     ("beat_text", "text", "label", "query")))
    c = Ctx(w, h, variant=variant)
    img = Image.new("RGB", (w, h), (135, 205, 245))
    d = ImageDraw.Draw(img)
    k = max(0.0, min(1.0, t / dur)) if dur > 0 else 1.0
    # variant shifts animation phase so consecutive beats never look identical
    try:
        _SCENE_FNS[scene](img, d, c, t + variant * 0.37, k, spec)
    except Exception:
        # Never crash the pipeline (a crash makes render.py fall back to old
        # text slides): redraw a simple cartoon frame instead.
        img = Image.new("RGB", (w, h), (135, 205, 245))
        d = ImageDraw.Draw(img)
        _sky(d, c, t)
        _ground(d, c, c.y(0.76 if c.portrait else 0.78))
        draw_map_blob(d, c, c.x(0.30), c.y(0.42), c.w * 0.16, c.h * 0.12,
                      t, color=(105, 205, 115), mood="happy", label="WOW")
        draw_person(d, c, c.x(0.72), c.safe_y, s=0.9 if c.portrait else 0.75,
                    t=t, pose="point")
    hook_banner(d, c, spec.get("text") or spec.get("hook") or "")
    if caption:
        caption_bar(d, c, caption)
    return img


def cartoon_scene(cfg: dict, spec: dict, w: int, h: int, out_dir,
                  variant: int = 0, dur: float = 4.0) -> tuple[Path, int]:
    """motion.py-compatible renderer: writes %04d.png frames at ANIM_FPS.

    Frames cover the whole beat (capped at MAX_FRAMES) so characters keep
    moving for as long as the sentence is spoken. Returns (dir, n_frames),
    exactly like motion.RENDERERS entries, for render._clip_from_frames().
    """
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    dur = max(0.5, float(dur or 4.0))
    n = max(2, min(MAX_FRAMES, int(round(dur * ANIM_FPS))))
    for i in range(n):
        frame = render_frame(spec, w, h, i / ANIM_FPS, dur=dur, variant=variant)
        frame.save(out_dir / f"{i:04d}.png")
    return out_dir, n


def spec_for_beat(beat: dict, heading: str = "") -> dict:
    """Turn any existing storyboard beat into a cartoon spec. This is the
    safety net: with visual_style=cartoon in config, even beats the LLM
    planned as bignumber/callout/photo cards render as cartoon scenes."""
    vis = beat.get("visual") or {}
    text = str(vis.get("text") or vis.get("label") or vis.get("value") or "")
    scene = vis.get("scene") if vis.get("scene") in _SCENE_FNS else infer_scene(
        f"{heading} {beat.get('text', '')} {text}")
    return {"type": "cartoon", "scene": scene,
            "text": text[:42], "beat_text": beat.get("text", ""),
            "label": vis.get("label"), "mood": vis.get("mood")}


# ------------------------------------------------------- standalone testing
_DEMO = [
    (4.0, {"scene": "map", "text": "A TUNNEL UNDER THE SEA?!"},
     "How do you build a tunnel under the sea?"),
    (5.0, {"scene": "tunnel", "text": "A GIANT DRILL DIGS IT!"},
     "A giant drilling machine digs deep under the seabed!"),
    (4.0, {"scene": "bridge", "text": "A PILLAR IN THE SEA?!"},
     "First, engineers build a dry ring in the middle of the water."),
    (4.0, {"scene": "outro", "text": "THAT'S HOW IT'S BUILT!"},
     "Two lands, connected. That's how it's built!"),
]


def render_demo_mp4(path, w=1080, h=1920, fps=ANIM_FPS):
    """Silent demo MP4 (hook top, captions bottom) to eyeball the style."""
    total = sum(d for d, _, _ in _DEMO)
    proc = subprocess.Popen(
        ["ffmpeg", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24",
         "-s", f"{w}x{h}", "-r", str(fps), "-i", "-",
         "-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=44100",
         "-shortest", "-c:v", "libx264", "-pix_fmt", "yuv420p",
         "-c:a", "aac", "-movflags", "+faststart", str(path)],
        stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for i in range(int(total * fps)):
        t, acc = i / fps, 0.0
        for dur, spec, cap in _DEMO:
            if t < acc + dur:
                frame = render_frame(spec, w, h, t - acc, dur=dur, caption=cap)
                break
            acc += dur
        else:
            dur, spec, cap = _DEMO[-1]
            frame = render_frame(spec, w, h, dur, dur=dur, caption=cap)
        proc.stdin.write(frame.tobytes())
    proc.stdin.close()
    proc.wait()
    if proc.returncode != 0:
        raise RuntimeError("ffmpeg failed")
    return path


if __name__ == "__main__":
    import sys
    out = sys.argv[1] if len(sys.argv) > 1 else "cartoon-demo.mp4"
    print(render_demo_mp4(out))
