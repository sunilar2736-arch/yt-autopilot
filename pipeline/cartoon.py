#!/usr/bin/env python3
"""
pipeline/cartoon.py — original animated cartoon scene renderer for yt-autopilot.

V2 "rich cartoon" edition. Free, deterministic, PIL-only (runs on GitHub
Actions): every beat is drawn frame-by-frame with thick dark outlines, cel
shading + highlights (pseudo-3D), drop shadows, gradient + textured skies
and water, detailed props (buildings, trees, vehicles, machines with panels,
rivets and lights), several expressive characters per scene, map scenes with
noisy coastlines / roads / cities / flags, particles (dust, sparks, bubbles,
confetti), speed lines, speech/exclamation bursts, parallax layers and a
slow camera zoom/pan on every beat. No stock photos, no dark number/text
slides, no copied reference material: everything is drawn from scratch.

PIPELINE CONTRACT (matches pipeline/motion.py renderers)
    cartoon_scene(cfg, spec, w, h, out_dir, variant=0, dur=4.0)
        -> (frames_dir: Path, n_frames: int)
    Frames are %04d.png at ANIM_FPS (15). Bottom ~15% stays caption-safe;
    hook text is pinned at the TOP. Works at 1080x1920 and 1920x1080.
    render_frame NEVER raises: any scene error falls back to a rich cartoon
    frame instead of crashing the pipeline into old text slides.
"""
from __future__ import annotations

import math
import random
import subprocess
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

ANIM_FPS = 15
MAX_FRAMES = ANIM_FPS * 10
SCENES = ("map", "tunnel", "bridge", "dam", "skyscraper", "taj",
          "lighthouse", "crane", "generic", "outro")
INK = (26, 30, 52)          # thick outline colour used everywhere

_FONT_CANDIDATES = (
    "assets/fonts/Inter-Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
)
_font_cache: dict[int, ImageFont.ImageFont] = {}
_vignette_cache: dict[tuple[int, int], Image.Image] = {}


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
    k = _ease((k - delay) / max(0.01, 1 - delay))
    return k * (1 + 0.12 * math.sin(k * math.pi))


def _sh(col, f):
    """Shade a colour: f<1 darker (cel shadow), f>1 lighter (highlight)."""
    if f <= 1:
        return tuple(max(0, int(v * f)) for v in col[:3])
    return tuple(min(255, int(v + (255 - v) * (f - 1))) for v in col[:3])


def _mix(a, b, k):
    return tuple(int(_lerp(a[i], b[i], k)) for i in range(3))


class Ctx:
    def __init__(self, w: int, h: int, variant: int = 0):
        self.w, self.h = w, h
        self.portrait = h >= w
        self.u = min(w, h) / 1080.0
        self.variant = variant
        self.safe_y = h * (0.855 if self.portrait else 0.845)
        self.rng = random.Random(1234 + variant * 77)

    def x(self, f): return f * self.w
    def y(self, f): return f * self.h
    def ow(self, base=7): return max(2, int(base * self.u))   # outline width


def _text(d, cx, y, s, size, fill="white", stroke=6, stroke_fill=INK):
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
    if not text:
        return
    size = (78 if c.portrait else 64) * c.u
    lines = _wrap(d, str(text).upper(), size, c.w * 0.92)[:2]
    while lines and max(d.textlength(ln, font=_font(size)) for ln in lines) > c.w * 0.94 and size > 26:
        size *= 0.92
        lines = _wrap(d, str(text).upper(), size, c.w * 0.92)[:2]
    y = c.h * 0.026
    for ln in lines:
        # soft drop shadow, then sunny yellow with thick ink outline
        _text(d, c.w / 2 + 5 * c.u, y + 6 * c.u, ln, size,
              fill=(20, 40, 80), stroke=10 * c.u, stroke_fill=(20, 40, 80))
        _text(d, c.w / 2, y, ln, size, fill=(255, 216, 64), stroke=10 * c.u)
        y += size * 1.14


def caption_bar(d, c: Ctx, text: str):
    top = c.safe_y
    d.rectangle([0, top, c.w, c.h], fill=(12, 18, 38))
    d.rectangle([0, top, c.w, top + 7 * c.u], fill=(255, 190, 40))
    size = 52 * c.u
    lines = _wrap(d, text, size, c.w * 0.9)[:3]
    y = top + ((c.h - top) - len(lines) * size * 1.25) / 2
    for ln in lines:
        _text(d, c.w / 2, y, ln, size, stroke=0)
        y += size * 1.25


# ------------------------------------------------------- texture / lighting
def _vgradient(d, x0, y0, x1, y1, top, bottom, steps=28):
    if y1 <= y0:
        return
    for i in range(steps):
        col = _mix(top, bottom, i / max(1, steps - 1))
        d.rectangle([x0, y0 + (y1 - y0) * i / steps,
                     x1, y0 + (y1 - y0) * (i + 1) / steps + 1], fill=col)


def _texture(d, c, region, n=90, col=(255, 255, 255), alpha_seed=7, rmax=5):
    """Deterministic grain speckles so flat fills feel painted/textured."""
    x0, y0, x1, y1 = region
    if x1 <= x0 or y1 <= y0:
        return
    rng = random.Random(alpha_seed * 999 + int(x0) + int(y0))
    for _ in range(n):
        x = rng.uniform(x0, x1)
        y = rng.uniform(y0, y1)
        r = rng.uniform(1.5, rmax) * c.u
        d.ellipse([x - r, y - r * 0.7, x + r, y + r * 0.7], fill=col)


def _vignette(img):
    """Soft dark corners (cached) — instant 'produced video' feel."""
    key = img.size
    if key not in _vignette_cache:
        w, h = key
        small = Image.new("L", (64, 64), 0)
        sd = ImageDraw.Draw(small)
        for i in range(32, 0, -1):
            v = int(105 * (1 - i / 32) ** 2)
            sd.ellipse([32 - i * 1.35, 32 - i * 1.35, 32 + i * 1.35, 32 + i * 1.35],
                       fill=v)
        mask = small.resize((w, h)).filter(ImageFilter.GaussianBlur(30))
        dark = Image.new("RGB", (w, h), (10, 14, 34))
        _vignette_cache[key] = (dark, mask)
    dark, mask = _vignette_cache[key]
    return Image.composite(dark, img, mask)


def _shadow(d, c, cx, cy, rx, ry=None):
    ry = ry or rx * 0.22
    d.ellipse([cx - rx, cy - ry, cx + rx, cy + ry], fill=(30, 45, 60))


def _cel_poly(d, pts, col, c, outline=INK, ow=7, shade_side=0.45):
    """Polygon with cel shading: darker copy clipped to lower-right feel."""
    d.polygon(pts, fill=col)
    cx = sum(p[0] for p in pts) / len(pts)
    cy = sum(p[1] for p in pts) / len(pts)
    inner = [(cx + (x - cx) * 0.82 + 14 * c.u, cy + (y - cy) * 0.82 + 16 * c.u)
             for x, y in pts]
    d.polygon(inner, fill=_sh(col, 1.12))
    d.line(pts + [pts[0]], fill=outline, width=c.ow(ow), joint="curve")


def _cel_ellipse(d, box, col, c, outline=INK, ow=7):
    d.ellipse(box, fill=_sh(col, 0.82))
    x0, y0, x1, y1 = box
    d.ellipse([x0, y0, x1 - (x1 - x0) * 0.16, y1 - (y1 - y0) * 0.14], fill=col)
    d.ellipse([x0 + (x1 - x0) * 0.14, y0 + (y1 - y0) * 0.08,
               x0 + (x1 - x0) * 0.52, y0 + (y1 - y0) * 0.42], fill=_sh(col, 1.18))
    d.ellipse(box, outline=outline, width=c.ow(ow))


def _cel_rect(d, box, col, c, radius=18, outline=INK, ow=7):
    x0, y0, x1, y1 = box
    if x1 <= x0 or y1 <= y0:
        return
    r = max(0, min(radius * c.u, (x1 - x0 - 3) / 2, (y1 - y0 - 3) / 2))
    d.rounded_rectangle(box, radius=r, fill=_sh(col, 0.80))
    bw, bh = x1 - x0, y1 - y0
    d.rounded_rectangle([x0, y0, x1 - bw * 0.14, y1 - bh * 0.10],
                        radius=max(0, min(r, (bw * 0.86 - 3) / 2, (bh * 0.90 - 3) / 2)), fill=col)
    d.rounded_rectangle([x0 + bw * 0.05, y0 + bh * 0.05,
                         x0 + bw * 0.55, y0 + bh * 0.30],
                        radius=max(0, min(r * 0.7, (bw * 0.50 - 3) / 2, (bh * 0.25 - 3) / 2)),
                        fill=_sh(col, 1.16))
    d.rounded_rectangle(box, radius=r, outline=outline, width=c.ow(ow))


def _rr(d, box, radius, **kw):
    x0, y0, x1, y1 = box
    if x1 <= x0 or y1 <= y0:
        return
    r = max(0, min(radius, (x1 - x0 - 3) / 2, (y1 - y0 - 3) / 2))
    d.rounded_rectangle(box, radius=r, **kw)


def _burst(d, c, cx, cy, r, text, t, col=(255, 214, 64)):
    """Comic exclamation star-burst with pop + slight rotation wobble."""
    pts = []
    rot = 0.06 * math.sin(t * 5)
    for i in range(24):
        a = i / 24 * 2 * math.pi + rot
        rr = r * (1.0 if i % 2 == 0 else 0.72)
        pts.append((cx + rr * math.cos(a), cy + rr * math.sin(a) * 0.82))
    _shadow(d, c, cx + 8 * c.u, cy + r * 0.55, r * 0.8)
    d.polygon(pts, fill=col)
    d.line(pts + [pts[0]], fill=INK, width=c.ow(7), joint="curve")
    size = r * 0.52
    while d.textlength(text, font=_font(size)) > r * 1.45 and size > 18:
        size *= 0.9
    d.text((cx, cy), text, font=_font(size), fill=(200, 40, 40), anchor="mm",
           stroke_width=max(1, int(3 * c.u)), stroke_fill="white")


def _arrow(d, c, x0, y0, x1, y1, col=(255, 255, 255), wdt=34):
    """Chunky storytelling arrow (reference-style pointer)."""
    ang = math.atan2(y1 - y0, x1 - x0)
    wdt *= c.u
    head = wdt * 2.6
    bx, by = x1 - head * math.cos(ang), y1 - head * math.sin(ang)
    px, py = -math.sin(ang), math.cos(ang)
    pts = [(x0 + px * wdt / 2, y0 + py * wdt / 2), (bx + px * wdt / 2, by + py * wdt / 2),
           (bx + px * wdt * 1.15, by + py * wdt * 1.15), (x1, y1),
           (bx - px * wdt * 1.15, by - py * wdt * 1.15), (bx - px * wdt / 2, by - py * wdt / 2),
           (x0 - px * wdt / 2, y0 - py * wdt / 2)]
    d.polygon([(x + 6 * c.u, y + 8 * c.u) for x, y in pts], fill=(30, 45, 60))
    d.polygon(pts, fill=col)
    d.line(pts + [pts[0]], fill=INK, width=c.ow(6), joint="curve")


def _particles(d, c, t, region, kind="confetti", n=26):
    x0, y0, x1, y1 = region
    cols = [(255, 90, 90), (255, 205, 60), (90, 200, 255), (120, 230, 140),
            (255, 140, 220), (255, 255, 255)]
    for i in range(n):
        rng = random.Random(i * 31 + 7)
        fx, speed = rng.random(), rng.uniform(0.5, 1.3)
        if kind == "confetti":
            x = x0 + fx * (x1 - x0) + 26 * c.u * math.sin(t * 3 + i)
            y = y0 + ((t * 130 * c.u * speed + rng.random() * (y1 - y0)) % max(1, y1 - y0))
            s = (9 + (i % 4) * 4) * c.u
            a = t * 4 + i
            d.polygon([(x, y - s), (x + s * math.cos(a), y), (x, y + s),
                       (x - s * math.cos(a), y)], fill=cols[i % len(cols)])
        elif kind == "sparks":
            x = x0 + fx * (x1 - x0)
            y = y1 - ((t * 220 * c.u * speed + rng.random() * (y1 - y0)) % max(1, y1 - y0))
            r = (4 + (i % 3) * 3) * c.u
            d.ellipse([x - r, y - r, x + r, y + r], fill=(255, 190, 60))
            d.line([(x, y + r), (x, y + r * 4)], fill=(255, 140, 40),
                   width=max(2, int(4 * c.u)))
        else:  # dust
            x = x0 + ((fx * (x1 - x0) + t * 40 * c.u * speed) % max(1, x1 - x0))
            y = y0 + rng.random() * (y1 - y0) + 10 * c.u * math.sin(t * 2 + i)
            r = (10 + (i % 5) * 6) * c.u
            d.ellipse([x - r, y - r * 0.6, x + r, y + r * 0.6], fill=(235, 220, 195))


def _speed_lines(d, c, cx, cy, t, n=14, r0=0.30, col=(255, 255, 255)):
    for i in range(n):
        a = i / n * 2 * math.pi + 0.3 * math.sin(t * 2)
        rr = c.w * (r0 + 0.05 * math.sin(t * 6 + i * 2))
        d.line([(cx + rr * math.cos(a), cy + rr * math.sin(a)),
                (cx + (rr + 90 * c.u) * math.cos(a), cy + (rr + 90 * c.u) * math.sin(a))],
               fill=col, width=max(2, int(7 * c.u)))


def _waves(d, c, y_base, t, color=(185, 235, 255), amp=None):
    amp = amp or 12 * c.u
    pts = [(x, y_base + amp * math.sin(x / (90 * c.u + 1) + t * 3.2))
           for x in range(0, c.w + 1, max(8, int(18 * c.u)))]
    d.line(pts, fill=color, width=max(2, int(6 * c.u)))


def _fish(d, c, x, y, s, t, color=(255, 150, 80), flip=1):
    y += 9 * c.u * math.sin(t * 4 + x / 60.0)
    tail = [(x - flip * s * 0.8, y), (x - flip * s * 1.7, y - s * 0.75),
            (x - flip * s * 1.7, y + s * 0.75)]
    d.polygon(tail, fill=_sh(color, 0.85))
    d.line(tail + [tail[0]], fill=INK, width=c.ow(5), joint="curve")
    _cel_ellipse(d, [x - s, y - s * 0.58, x + s, y + s * 0.58], color, c, ow=5)
    for i in range(3):  # scales
        d.arc([x - s * 0.5 + i * s * 0.35, y - s * 0.4, x + i * s * 0.35, y + s * 0.4],
              300, 60, fill=_sh(color, 0.75), width=max(2, int(4 * c.u)))
    ex = x + flip * s * 0.48
    d.ellipse([ex - s * 0.17, y - s * 0.30, ex + s * 0.17, y + s * 0.04],
              fill="white", outline=INK, width=c.ow(4))
    d.ellipse([ex - s * 0.07, y - s * 0.20, ex + s * 0.09, y - s * 0.04], fill=INK)
    d.ellipse([ex - s * 0.03, y - s * 0.19, ex + s * 0.04, y - s * 0.12], fill="white")


def _bubbles(d, c, t, region, n=16):
    x0, y0, x1, y1 = region
    for i in range(n):
        x = x0 + ((i * 173) % max(1, int(x1 - x0))) + 14 * c.u * math.sin(t * 3 + i)
        y = y1 - ((t * 95 * c.u + i * 131 * c.u) % max(1.0, y1 - y0))
        r = (6 + (i % 4) * 5) * c.u
        d.ellipse([x - r, y - r, x + r, y + r], outline=(205, 242, 255),
                  width=max(2, int(3.5 * c.u)))
        d.ellipse([x - r * 0.45, y - r * 0.55, x - r * 0.05, y - r * 0.15],
                  fill=(240, 252, 255))


def _flag(d, c, x, y, t, color=(235, 70, 70), s=1.0, emblem="dot"):
    pole_h = 165 * c.u * s
    d.line([(x, y), (x, y - pole_h)], fill=(80, 60, 42), width=max(3, int(9 * c.u * s)))
    d.ellipse([x - 11 * c.u * s, y - pole_h - 20 * c.u * s,
               x + 11 * c.u * s, y - pole_h + 2 * c.u * s],
              fill=(255, 205, 60), outline=INK, width=c.ow(4))
    fw, fh = 122 * c.u * s, 74 * c.u * s
    wave = 12 * c.u * s * math.sin(t * 6)
    pts = [(x, y - pole_h), (x + fw * 0.5, y - pole_h + fh * 0.06 + wave * 0.5),
           (x + fw, y - pole_h + fh * 0.20 + wave),
           (x + fw, y - pole_h + fh * 0.84 + wave),
           (x + fw * 0.5, y - pole_h + fh * 0.94 + wave * 0.5), (x, y - pole_h + fh)]
    d.polygon(pts, fill=_sh(color, 0.85))
    d.polygon([(px, py - fh * 0.10) for px, py in pts[:4]] +
              [(x + fw * 0.5, y - pole_h + fh * 0.55), (x, y - pole_h + fh * 0.55)],
              fill=color)
    d.line(pts + [pts[0]], fill=INK, width=c.ow(6), joint="curve")
    ex, ey = x + fw * 0.48, y - pole_h + fh * 0.52 + wave * 0.5
    if emblem == "star":
        sp = []
        for i in range(10):
            a = -math.pi / 2 + i * math.pi / 5
            rr = fh * (0.30 if i % 2 == 0 else 0.13)
            sp.append((ex + rr * math.cos(a), ey + rr * math.sin(a)))
        d.polygon(sp, fill="white")
    else:
        d.ellipse([ex - fh * 0.20, ey - fh * 0.20, ex + fh * 0.20, ey + fh * 0.20],
                  fill="white", outline=INK, width=c.ow(4))


def _stamp(img, c, cx, cy, text, k, color=(215, 45, 45)):
    if k < 0.6:
        return
    s = _pop((k - 0.6) / 0.4)
    if s < 0.20:
        return
    size = max(8, int(58 * c.u * s))
    probe = ImageDraw.Draw(Image.new("RGB", (8, 8)))
    tw = probe.textlength(text, font=_font(size))
    layer = Image.new("RGBA", (max(32, int(tw + 80 * c.u * s)),
                               max(32, int(134 * c.u * s))), (0, 0, 0, 0))
    ld = ImageDraw.Draw(layer)
    _rr(ld, [7, 7, layer.width - 7, layer.height - 7],
                         radius=max(0, min(22 * c.u * s, (layer.height - 14) / 2,
                                           (layer.width - 14) / 2)),
                         outline=color + (240,), width=max(3, int(11 * c.u * s)))
    _rr(ld, [20, 20, layer.width - 20, layer.height - 20],
                         radius=max(0, min(14 * c.u * s, (layer.height - 40) / 2,
                                           (layer.width - 40) / 2)),
                         outline=color + (170,), width=max(2, int(4 * c.u * s)))
    ld.text((layer.width / 2, layer.height / 2), text, font=_font(size),
            fill=color + (240,), anchor="mm")
    layer = layer.rotate(9, expand=True, resample=Image.BICUBIC)
    img.paste(layer, (int(cx - layer.width / 2), int(cy - layer.height / 2)), layer)


# --------------------------------------------------------------- characters
_SKINS = [(255, 205, 160), (240, 180, 130), (205, 145, 105), (160, 105, 72)]
_HAIRS = [(70, 48, 32), (35, 30, 28), (150, 95, 45), (200, 160, 90), (90, 90, 100)]


def _eyes(d, c, cx, cy, gap, er, t, seed=0, look=0.0, mood="happy"):
    """Big expressive eyes with brows, blink, look direction, highlights."""
    blink = ((t + seed * 0.7) % 3.2) < 0.13
    for sgn in (-1, 1):
        ex = cx + sgn * gap
        brow_y = cy - er * 1.55 - (er * 0.35 if mood == "wow" else 0)
        tilt = (er * 0.45 if mood == "worried" else 0) * sgn
        d.line([(ex - er * 0.95, brow_y + tilt), (ex + er * 0.95, brow_y - tilt)],
               fill=INK, width=max(2, int(er * 0.34)))
        if blink:
            d.arc([ex - er, cy - er * 0.5, ex + er, cy + er * 0.7], 15, 165,
                  fill=INK, width=max(2, int(er * 0.30)))
        else:
            d.ellipse([ex - er, cy - er * 1.28, ex + er, cy + er * 1.28],
                      fill="white", outline=INK, width=c.ow(6))
            px = ex + look * er * 0.42 + 4 * c.u * math.sin(t * 1.7 + seed)
            py = cy + (er * 0.18 if mood == "worried" else 0)
            d.ellipse([px - er * 0.52, py - er * 0.62, px + er * 0.52, py + er * 0.62],
                      fill=(35, 30, 45))
            d.ellipse([px - er * 0.30, py - er * 0.52, px + er * 0.02, py - er * 0.20],
                      fill="white")
            d.ellipse([px + er * 0.12, py + er * 0.18, px + er * 0.34, py + er * 0.40],
                      fill=(190, 220, 255))


def _mouth(d, c, cx, cy, mw, mood="happy", talk_t=None):
    if talk_t is not None:
        # Lip sync: mouth shape changes ~7x/sec through closed/small/wide/O/
        # teeth shapes in a speech-like pseudo-random rhythm, with pauses.
        step = int(talk_t * 7.5)
        shape = (step * 2654435761 >> 8) % 6
        if int(talk_t * 1.4) % 5 == 4 and step % 3 == 0:
            shape = 0                                   # breath pause
        if shape == 0:                                  # closed smile
            d.arc([cx - mw, cy - mw * 0.62, cx + mw, cy + mw * 0.72], 12, 168,
                  fill=INK, width=c.ow(10))
        elif shape == 1:                                # small open
            d.ellipse([cx - mw * 0.55, cy - mw * 0.10, cx + mw * 0.55, cy + mw * 0.55],
                      fill=(130, 55, 48), outline=INK, width=c.ow(6))
            d.rectangle([cx - mw * 0.52, cy - mw * 0.08, cx + mw * 0.52, cy + mw * 0.16],
                        fill="white")
        elif shape == 2:                                # wide open (aaah)
            d.ellipse([cx - mw * 0.72, cy - mw * 0.28, cx + mw * 0.72, cy + mw * 1.05],
                      fill=(130, 55, 48), outline=INK, width=c.ow(6))
            d.ellipse([cx - mw * 0.44, cy + mw * 0.48, cx + mw * 0.44, cy + mw * 0.98],
                      fill=(245, 130, 140))
            d.rectangle([cx - mw * 0.68, cy - mw * 0.24, cx + mw * 0.68, cy + mw * 0.08],
                        fill="white")
        elif shape == 3:                                # O shape (ooo)
            d.ellipse([cx - mw * 0.42, cy - mw * 0.30, cx + mw * 0.42, cy + mw * 0.72],
                      fill=(130, 55, 48), outline=INK, width=c.ow(7))
            d.ellipse([cx - mw * 0.20, cy + mw * 0.28, cx + mw * 0.20, cy + mw * 0.62],
                      fill=(245, 130, 140))
        elif shape == 4:                                # teeth grin (eee)
            d.pieslice([cx - mw, cy - mw * 0.55, cx + mw, cy + mw * 0.95], 0, 180,
                       fill=(130, 55, 48), outline=INK, width=c.ow(6))
            d.rectangle([cx - mw * 0.92, cy - mw * 0.06, cx + mw * 0.92, cy + mw * 0.36],
                        fill="white")
            for i in (-0.45, 0, 0.45):
                d.line([(cx + i * mw, cy), (cx + i * mw, cy + mw * 0.36)],
                       fill=(190, 190, 200), width=max(2, int(4 * c.u)))
        else:                                           # half open
            d.pieslice([cx - mw * 0.8, cy - mw * 0.45, cx + mw * 0.8, cy + mw * 0.85],
                       0, 180, fill=(130, 55, 48), outline=INK, width=c.ow(6))
            d.ellipse([cx - mw * 0.40, cy + mw * 0.30, cx + mw * 0.40, cy + mw * 0.72],
                      fill=(245, 130, 140))
        return
    if mood == "wow":
        d.ellipse([cx - mw * 0.52, cy - mw * 0.25, cx + mw * 0.52, cy + mw * 0.95],
                  fill=(130, 55, 48), outline=INK, width=c.ow(6))
        d.ellipse([cx - mw * 0.34, cy + mw * 0.42, cx + mw * 0.34, cy + mw * 0.88],
                  fill=(245, 130, 140))
        d.rectangle([cx - mw * 0.50, cy - mw * 0.22, cx + mw * 0.50, cy + mw * 0.10],
                    fill="white")
    elif mood == "worried":
        d.arc([cx - mw, cy + mw * 0.25, cx + mw, cy + mw * 1.25], 200, 340,
              fill=INK, width=c.ow(9))
    elif mood == "grin":
        d.pieslice([cx - mw, cy - mw * 0.55, cx + mw, cy + mw * 1.05], 0, 180,
                   fill=(130, 55, 48), outline=INK, width=c.ow(6))
        d.rectangle([cx - mw * 0.92, cy - mw * 0.06, cx + mw * 0.92, cy + mw * 0.34],
                    fill="white")
        for i in (-0.45, 0, 0.45):
            d.line([(cx + i * mw, cy), (cx + i * mw, cy + mw * 0.34)],
                   fill=(190, 190, 200), width=max(2, int(4 * c.u)))
    else:
        d.arc([cx - mw, cy - mw * 0.62, cx + mw, cy + mw * 0.72], 12, 168,
              fill=INK, width=c.ow(10))


def draw_person(d, c: Ctx, cx, ground_y, s=1.0, t=0.0, pose="point",
                engineer=True, shirt=(50, 115, 205), skin=None, mood="happy",
                seed=0, flip=1, talk=False):
    """Rich cartoon person: outlines, cel shading, big eyes, varied look.
    s=1 is ~560*u px tall. pose: point|wave|thumbsup|idle|carry|cheer."""
    u = c.u * s
    skin = skin or _SKINS[seed % len(_SKINS)]
    hair = _HAIRS[seed % len(_HAIRS)]
    bob = 9 * u * math.sin(t * 5 + seed) + (7 * u * abs(math.sin(t * 7.5)) if talk else 0)  # talking nod
    _shadow(d, c, cx, ground_y + 8 * u, 150 * u)
    hip_y = ground_y - 215 * u + bob
    for dx in (-48, 48):                                   # legs + boots
        d.line([(cx + dx * u, hip_y), (cx + dx * u, ground_y - 36 * u)],
               fill=INK, width=max(3, int(56 * u)))
        d.line([(cx + dx * u, hip_y), (cx + dx * u, ground_y - 36 * u)],
               fill=(48, 72, 135), width=max(2, int(42 * u)))
        _cel_rect(d, [cx + dx * u - 42 * u, ground_y - 44 * u,
                      cx + dx * u + 58 * u, ground_y], (72, 52, 40), c, radius=16, ow=6)
    _cel_rect(d, [cx - 112 * u, hip_y - 222 * u, cx + 112 * u, hip_y + 30 * u],
              shirt, c, radius=52, ow=8)                   # torso
    if engineer:                                           # hi-vis vest
        for x0, x1 in ((-112, -20), (20, 112)):
            _rr(d, [cx + x0 * u, hip_y - 222 * u, cx + x1 * u, hip_y + 30 * u],
                                radius=44 * u, fill=(255, 132, 28))
        d.rectangle([cx - 112 * u, hip_y - 100 * u, cx + 112 * u, hip_y - 64 * u],
                    fill=(255, 228, 92))
        d.rectangle([cx - 112 * u, hip_y - 100 * u, cx + 112 * u, hip_y - 88 * u],
                    fill=(255, 248, 190))
        _rr(d, [cx - 112 * u, hip_y - 222 * u, cx + 112 * u, hip_y + 30 * u],
                            radius=52 * u, outline=INK, width=c.ow(8))
        d.line([(cx, hip_y - 222 * u), (cx, hip_y + 30 * u)], fill=INK,
               width=c.ow(6))
    else:                                                  # collar + buttons
        d.polygon([(cx - 44 * u, hip_y - 222 * u), (cx + 44 * u, hip_y - 222 * u),
                   (cx, hip_y - 160 * u)], fill="white", outline=INK)
        for i in range(3):
            by = hip_y - 130 * u + i * 58 * u
            d.ellipse([cx - 10 * u, by - 10 * u, cx + 10 * u, by + 10 * u],
                      fill=(255, 220, 90), outline=INK, width=c.ow(4))
    shoulder_y = hip_y - 185 * u
    swing = 15 * u * math.sin(t * 5 + seed)

    def arm(sx, hx, hy):
        d.line([(sx, shoulder_y), (hx, hy)], fill=INK, width=max(3, int(56 * u)))
        d.line([(sx, shoulder_y), (hx, hy)], fill=shirt, width=max(2, int(42 * u)))
        _cel_ellipse(d, [hx - 33 * u, hy - 33 * u, hx + 33 * u, hy + 33 * u],
                     skin, c, ow=6)

    if pose == "cheer":
        for sgn in (-1, 1):
            ang = -math.pi / 2 + sgn * 0.65 + 0.18 * math.sin(t * 9 + sgn)
            arm(cx + sgn * 102 * u, cx + sgn * 102 * u + 195 * u * math.cos(ang),
                shoulder_y + 195 * u * math.sin(ang))
        hx = hy = None
    else:
        arm(cx - flip * 102 * u, cx - flip * 165 * u, shoulder_y + 172 * u + swing)
        if pose == "wave":
            ang = -2.25 + 0.45 * math.sin(t * 9 + seed)
            hx = cx + flip * (102 * u + 195 * u * abs(math.cos(ang)))
            hy = shoulder_y + 195 * u * math.sin(ang)
        elif pose == "thumbsup":
            hx, hy = cx + flip * 222 * u, shoulder_y - 100 * u + 8 * u * math.sin(t * 6)
        elif pose == "carry":
            hx, hy = cx + flip * 198 * u, shoulder_y + 62 * u + 6 * u * math.sin(t * 7)
        elif pose == "point":
            hx, hy = cx + flip * 288 * u, shoulder_y - 42 * u + 16 * u * math.sin(t * 6)
        else:
            hx, hy = cx + flip * 165 * u, shoulder_y + 172 * u - swing
        arm(cx + flip * 102 * u, hx, hy)
        if pose == "point":
            d.line([(hx + flip * 16 * u, hy - 8 * u), (hx + flip * 82 * u, hy - 14 * u)],
                   fill=INK, width=max(3, int(30 * u)))
            d.line([(hx + flip * 16 * u, hy - 8 * u), (hx + flip * 82 * u, hy - 14 * u)],
                   fill=skin, width=max(2, int(20 * u)))
        if pose == "thumbsup":
            _cel_rect(d, [hx - 14 * u, hy - 88 * u, hx + 22 * u, hy - 18 * u],
                      skin, c, radius=15, ow=6)
        if pose == "carry":
            _cel_rect(d, [hx - 70 * u, hy - 128 * u, hx + 86 * u, hy - 24 * u],
                      (222, 206, 185), c, radius=14, ow=6)
            d.line([(hx - 70 * u, hy - 76 * u), (hx + 86 * u, hy - 76 * u)],
                   fill=(170, 150, 118), width=c.ow(5))
    head_cy, r = hip_y - 332 * u, 124 * u                  # head
    _cel_ellipse(d, [cx - r, head_cy - r, cx + r, head_cy + r], skin, c, ow=8)
    for sgn in (-1, 1):                                    # ears + cheeks
        _cel_ellipse(d, [cx + sgn * r - 24 * u, head_cy - 8 * u,
                         cx + sgn * r + 24 * u, head_cy + 44 * u], skin, c, ow=5)
        d.ellipse([cx + sgn * 76 * u - 28 * u, head_cy + 36 * u,
                   cx + sgn * 76 * u + 28 * u, head_cy + 76 * u], fill=(255, 162, 148))
    _eyes(d, c, cx, head_cy - 10 * u, 47 * u, 27 * u, t, seed=seed,
          look=flip * 0.7 if pose == "point" else 0, mood=mood)
    d.arc([cx - 13 * u, head_cy + 8 * u, cx + 17 * u, head_cy + 42 * u], 300, 110,
          fill=_sh(skin, 0.72), width=c.ow(6))             # nose
    _mouth(d, c, cx, head_cy + 52 * u, 44 * u, mood, talk_t=(t + seed * 0.37) if talk else None)
    if engineer:                                           # hard hat
        d.pieslice([cx - r - 10 * u, head_cy - r - 66 * u, cx + r + 10 * u, head_cy + 8 * u],
                   start=180, end=360, fill=_sh((255, 198, 32), 0.88))
        d.pieslice([cx - r - 10 * u, head_cy - r - 66 * u, cx + r * 0.55, head_cy + 8 * u],
                   start=180, end=360, fill=(255, 208, 52))
        d.arc([cx - r - 10 * u, head_cy - r - 66 * u, cx + r + 10 * u, head_cy + 8 * u],
              180, 360, fill=INK, width=c.ow(8))
        _cel_rect(d, [cx - r - 38 * u, head_cy - 70 * u, cx + r + 38 * u,
                      head_cy - 30 * u], (255, 172, 22), c, radius=19, ow=7)
        _cel_rect(d, [cx - 28 * u, head_cy - r - 70 * u, cx + 28 * u, head_cy - 62 * u],
                  (255, 222, 92), c, radius=17, ow=6)
    else:                                                  # hair with swoop
        d.pieslice([cx - r - 4 * u, head_cy - r - 24 * u, cx + r + 4 * u, head_cy + 34 * u],
                   start=180, end=360, fill=hair)
        d.ellipse([cx - r * 0.75, head_cy - r - 30 * u, cx + r * 0.35, head_cy - r * 0.55],
                  fill=_sh(hair, 1.25))
        d.arc([cx - r - 4 * u, head_cy - r - 24 * u, cx + r + 4 * u, head_cy + 34 * u],
              180, 360, fill=INK, width=c.ow(8))


def _coast_pts(cx, cy, rx, ry, seed, wob=1.0, n=56):
    """Noisy coastline polygon — many bumps like a real map shape."""
    pts = []
    for i in range(n):
        a = i / n * 2 * math.pi
        bump = (1 + 0.13 * math.sin(a * 3 + seed * 2.1)
                + 0.09 * math.sin(a * 5 + seed * 1.3)
                + 0.055 * math.sin(a * 9 + seed * 4.7)
                + 0.03 * math.sin(a * 15 + seed))
        pts.append((cx + rx * bump * wob * math.cos(a),
                    cy + ry * bump * math.sin(a)))
    return pts


def draw_map_blob(d, c: Ctx, cx, cy, rx, ry, t=0.0, color=(105, 205, 115),
                  mood="happy", look=0.0, seed=1, label=None, arms=True, talk=False):
    """Land/country character: coastline shape, arms+gloves, legs, cities,
    roads, trees, big eyes — the reference storytelling prop."""
    wob = 1 + 0.018 * math.sin(t * 3 + seed)
    bob = 7 * c.u * math.sin(t * 2.6 + seed)
    cy += bob
    _shadow(d, c, cx, cy + ry * 1.16, rx * 0.95)
    if arms:                                               # arms behind body
        for sgn in (-1, 1):
            wave = 0.35 * math.sin(t * 5 + seed + sgn * 2) if sgn > 0 else 0.12 * math.sin(t * 3)
            hx = cx + sgn * rx * 1.28
            hy = cy - ry * 0.05 - (ry * 0.55 if sgn > 0 else ry * 0.05) \
                + ry * wave * (1 if sgn > 0 else 0.4)
            d.line([(cx + sgn * rx * 0.82, cy + ry * 0.18), (hx, hy)],
                   fill=INK, width=max(3, int(30 * c.u)))
            d.line([(cx + sgn * rx * 0.82, cy + ry * 0.18), (hx, hy)],
                   fill=_sh(color, 0.9), width=max(2, int(19 * c.u)))
            _cel_ellipse(d, [hx - rx * 0.17, hy - rx * 0.17, hx + rx * 0.17, hy + rx * 0.17],
                         (255, 255, 255), c, ow=6)         # white glove
            for f in range(3):
                d.line([(hx + (f - 1) * rx * 0.09, hy - rx * 0.14),
                        (hx + (f - 1) * rx * 0.11, hy - rx * 0.30)],
                       fill=INK, width=max(2, int(6 * c.u)))
    for dx in (-0.42, 0.42):                               # legs + shoes
        fx = cx + dx * rx
        d.line([(fx, cy + ry * 0.82), (fx, cy + ry * 1.10)], fill=INK,
               width=max(3, int(34 * c.u)))
        _cel_ellipse(d, [fx - rx * 0.22, cy + ry * 1.02, fx + rx * 0.30, cy + ry * 1.20],
                     (72, 52, 40), c, ow=6)
    pts = _coast_pts(cx, cy, rx, ry, seed, wob)
    d.polygon([(x + 10 * c.u, y + 14 * c.u) for x, y in pts], fill=_sh(color, 0.62))
    d.polygon(pts, fill=color)
    inner = _coast_pts(cx - rx * 0.07, cy - ry * 0.09, rx * 0.80, ry * 0.80, seed, wob)
    d.polygon(inner, fill=_sh(color, 1.13))                # cel highlight mass
    _texture(d, c, (cx - rx * 0.8, cy - ry * 0.8, cx + rx * 0.8, cy + ry * 0.8),
             n=36, col=_sh(color, 0.88), alpha_seed=seed, rmax=7)
    d.line(pts + [pts[0]], fill=INK, width=c.ow(9), joint="curve")
    # roads + cities + trees on the land (kept away from the face)
    rng = random.Random(seed * 101)
    for i in range(3):
        x0 = cx + rng.uniform(-0.75, -0.45) * rx
        y0 = cy + rng.uniform(0.45, 0.75) * ry
        x1 = cx + rng.uniform(0.45, 0.75) * rx
        y1 = cy + rng.uniform(0.45, 0.8) * ry
        d.line([(x0, y0), ((x0 + x1) / 2, (y0 + y1) / 2 - ry * 0.14), (x1, y1)],
               fill=(255, 240, 200), width=max(2, int(9 * c.u)), joint="curve")
        for (px, py) in ((x0, y0), (x1, y1)):
            d.ellipse([px - 10 * c.u, py - 10 * c.u, px + 10 * c.u, py + 10 * c.u],
                      fill=(255, 90, 90), outline=INK, width=c.ow(4))
    for i in range(5):
        tx = cx + rng.uniform(-0.8, 0.8) * rx
        ty = cy + rng.uniform(-0.85, -0.55) * ry
        _tree(d, c, tx, ty, s=0.42)
    _eyes(d, c, cx, cy - ry * 0.16, rx * 0.32, rx * 0.185, t, seed=seed,
          look=look, mood=mood)
    _mouth(d, c, cx, cy + ry * 0.30, rx * 0.30,
           "grin" if mood == "happy" else mood,
           talk_t=(t + seed * 0.53) if talk else None)
    for dx in (-0.62, 0.62):
        d.ellipse([cx + dx * rx - rx * 0.14, cy + ry * 0.18,
                   cx + dx * rx + rx * 0.14, cy + ry * 0.36], fill=(255, 165, 150))
    if label:
        _text(d, cx, cy + ry * 0.56, str(label).upper(), rx * 0.30,
              stroke=7 * c.u, stroke_fill=INK)


# --------------------------------------------------------------------- props
def _tree(d, c, x, ground_y, s=1.0, col=(62, 165, 82)):
    u = c.u * s
    d.line([(x, ground_y), (x, ground_y - 70 * u)], fill=(105, 72, 45),
           width=max(2, int(20 * u)))
    for dx, dy, r in [(0, -128, 62), (-48, -92, 46), (48, -92, 46)]:
        _cel_ellipse(d, [x + dx * u - r * u, ground_y + dy * u - r * u,
                         x + dx * u + r * u, ground_y + dy * u + r * u], col, c, ow=6)
    for i in range(4):
        ax, ay = x + ((i * 37) % 90 - 45) * u, ground_y - (95 + (i * 29) % 55) * u
        d.ellipse([ax - 9 * u, ay - 9 * u, ax + 9 * u, ay + 9 * u],
                  fill=(240, 80, 80), outline=INK, width=c.ow(3))


def _house(d, c, x, ground_y, s=1.0, wall=(255, 224, 178), roof=(220, 85, 70)):
    u = c.u * s
    _shadow(d, c, x, ground_y + 6 * u, 120 * u)
    _cel_rect(d, [x - 95 * u, ground_y - 150 * u, x + 95 * u, ground_y], wall, c,
              radius=10, ow=7)
    roof_pts = [(x - 118 * u, ground_y - 148 * u), (x, ground_y - 248 * u),
                (x + 118 * u, ground_y - 148 * u)]
    _cel_poly(d, roof_pts, roof, c, ow=7)
    _cel_rect(d, [x - 30 * u, ground_y - 102 * u, x + 30 * u, ground_y],
              (140, 90, 55), c, radius=12, ow=6)
    d.ellipse([x + 12 * u, ground_y - 56 * u, x + 24 * u, ground_y - 44 * u],
              fill=(255, 215, 90), outline=INK, width=c.ow(3))
    for dx in (-62, 62):
        _cel_rect(d, [x + dx * u - 24 * u, ground_y - 128 * u,
                      x + dx * u + 24 * u, ground_y - 82 * u],
                  (190, 235, 255), c, radius=8, ow=5)
        d.line([(x + dx * u, ground_y - 128 * u), (x + dx * u, ground_y - 82 * u)],
               fill=INK, width=c.ow(4))


def _building(d, c, x, ground_y, wdt, hgt, col, t, seed=0):
    _cel_rect(d, [x, ground_y - hgt, x + wdt, ground_y], col, c, radius=10, ow=7)
    cols = max(2, int(wdt / (62 * c.u)))
    rows = max(2, int(hgt / (78 * c.u)))
    for i in range(rows):
        for j in range(cols):
            wx = x + wdt * (0.10 + j * 0.80 / cols)
            wy = ground_y - hgt + hgt * (0.08 + i * 0.84 / rows)
            lit = (i * 7 + j * 3 + seed + int(t * 1.5)) % 6 == 0
            _rr(d, [wx, wy, wx + wdt * 0.55 / cols, wy + hgt * 0.52 / rows],
                                radius=6 * c.u,
                                fill=(255, 238, 160) if lit else (205, 238, 255),
                                outline=INK, width=c.ow(4))


def _skyline(d, c, gy, t, col=(120, 165, 205), seed=3, hmax=0.30):
    """Parallax city silhouette layer."""
    rng = random.Random(seed)
    x = -40 * c.u
    while x < c.w:
        bw = rng.uniform(90, 190) * c.u
        bh = rng.uniform(0.35, 1.0) * c.h * hmax
        d.rectangle([x, gy - bh, x + bw, gy], fill=col)
        for i in range(int(bh / (54 * c.u))):
            for j in range(max(1, int(bw / (48 * c.u)))):
                if rng.random() < 0.55:
                    wx, wy = x + 14 * c.u + j * 48 * c.u, gy - bh + 16 * c.u + i * 54 * c.u
                    d.rectangle([wx, wy, wx + 20 * c.u, wy + 26 * c.u],
                                fill=(255, 240, 180) if rng.random() < 0.4
                                else _sh(col, 1.25))
        x += bw + rng.uniform(8, 42) * c.u


def _mountains(d, c, gy, col=(105, 150, 190), seed=5, hmax=0.26, snow=True):
    rng = random.Random(seed)
    x = -120 * c.u
    while x < c.w:
        mw = rng.uniform(320, 560) * c.u
        mh = rng.uniform(0.55, 1.0) * c.h * hmax
        peak = (x + mw / 2, gy - mh)
        d.polygon([(x, gy), peak, (x + mw, gy)], fill=_sh(col, 0.85))
        d.polygon([(x, gy), peak, (x + mw / 2, gy)], fill=col)
        if snow:
            sw = mw * 0.16
            d.polygon([(peak[0] - sw, peak[1] + mh * 0.22), peak,
                       (peak[0] + sw, peak[1] + mh * 0.22),
                       (peak[0] + sw * 0.4, peak[1] + mh * 0.30),
                       (peak[0], peak[1] + mh * 0.22),
                       (peak[0] - sw * 0.4, peak[1] + mh * 0.30)], fill="white")
        x += mw * rng.uniform(0.62, 0.85)


def _car(d, c, x, ground_y, s=1.0, col=(235, 70, 70), flip=1):
    u = c.u * s
    _shadow(d, c, x + 80 * u, ground_y + 6 * u, 105 * u)
    _cel_rect(d, [x, ground_y - 66 * u, x + 168 * u, ground_y - 8 * u], col, c,
              radius=24, ow=7)
    _cel_rect(d, [x + 36 * u, ground_y - 116 * u, x + 126 * u, ground_y - 60 * u],
              (190, 235, 255), c, radius=20, ow=6)
    d.line([(x + 81 * u, ground_y - 116 * u), (x + 81 * u, ground_y - 60 * u)],
           fill=INK, width=c.ow(5))
    for wx in (x + 38 * u, x + 130 * u):
        d.ellipse([wx - 24 * u, ground_y - 30 * u, wx + 24 * u, ground_y + 16 * u],
                  fill=(38, 40, 52), outline=INK, width=c.ow(5))
        d.ellipse([wx - 10 * u, ground_y - 16 * u, wx + 10 * u, ground_y + 2 * u],
                  fill=(200, 208, 220))
    hx = x + (168 if flip > 0 else 0) * u
    d.ellipse([hx - 12 * u, ground_y - 52 * u, hx + 12 * u, ground_y - 28 * u],
              fill=(255, 242, 170), outline=INK, width=c.ow(4))


def _truck(d, c, x, ground_y, s=1.0, col=(70, 150, 235)):
    u = c.u * s
    _shadow(d, c, x + 130 * u, ground_y + 6 * u, 150 * u)
    _cel_rect(d, [x, ground_y - 168 * u, x + 185 * u, ground_y - 34 * u],
              (245, 248, 252), c, radius=12, ow=7)
    d.rectangle([x + 14 * u, ground_y - 140 * u, x + 171 * u, ground_y - 112 * u],
                fill=col)
    _cel_rect(d, [x + 192 * u, ground_y - 128 * u, x + 272 * u, ground_y - 34 * u],
              col, c, radius=16, ow=7)
    _cel_rect(d, [x + 206 * u, ground_y - 116 * u, x + 256 * u, ground_y - 76 * u],
              (190, 235, 255), c, radius=10, ow=5)
    for wx in (x + 48 * u, x + 140 * u, x + 232 * u):
        d.ellipse([wx - 26 * u, ground_y - 40 * u, wx + 26 * u, ground_y + 12 * u],
                  fill=(38, 40, 52), outline=INK, width=c.ow(5))
        d.ellipse([wx - 11 * u, ground_y - 25 * u, wx + 11 * u, ground_y - 3 * u],
                  fill=(200, 208, 220))


def _signpost(d, c, x, ground_y, text, s=1.0, col=(255, 205, 60)):
    u = c.u * s
    d.line([(x, ground_y), (x, ground_y - 190 * u)], fill=(105, 72, 45),
           width=max(3, int(18 * u)))
    tw = d.textlength(text, font=_font(46 * u)) + 56 * u
    pts = [(x - tw / 2, ground_y - 262 * u), (x + tw / 2, ground_y - 262 * u),
           (x + tw / 2 + 34 * u, ground_y - 218 * u), (x + tw / 2, ground_y - 174 * u),
           (x - tw / 2, ground_y - 174 * u)]
    _cel_poly(d, pts, col, c, ow=7)
    d.text((x, ground_y - 218 * u), text, font=_font(46 * u), fill=INK, anchor="mm")


# ------------------------------------------------------------------- scenes
def _sky(d, c, t, top=(92, 178, 242), bottom=(198, 235, 252), sun=True):
    _vgradient(d, 0, 0, c.w, c.h, top, bottom)
    if sun:
        sx, sy, sr = c.x(0.87), c.y(0.105), 88 * c.u
        for i in range(12):                                # rotating rays
            a = t * 0.25 + i * math.pi / 6
            d.line([(sx + sr * 1.18 * math.cos(a), sy + sr * 1.18 * math.sin(a)),
                    (sx + sr * 1.52 * math.cos(a), sy + sr * 1.52 * math.sin(a))],
                   fill=(255, 214, 80), width=max(3, int(13 * c.u)))
        _cel_ellipse(d, [sx - sr, sy - sr, sx + sr, sy + sr], (255, 222, 84), c, ow=7)
        _eyes(d, c, sx, sy - sr * 0.12, sr * 0.34, sr * 0.17, t, seed=9)
        _mouth(d, c, sx, sy + sr * 0.34, sr * 0.30, "happy")
    for i, (fx, fy, fs) in enumerate([(0.13, 0.14, 1.0), (0.50, 0.09, 0.8),
                                      (0.30, 0.21, 0.65), (0.72, 0.20, 0.55)]):
        cx = ((fx * c.w + t * 26 * c.u * (i + 1)) % (c.w + 420 * c.u)) - 210 * c.u
        cy = fy * c.h
        for dx, dy, r in [(0, 0, 64), (70, 14, 50), (-70, 16, 48), (28, -26, 46)]:
            r *= c.u * fs
            d.ellipse([cx + dx * c.u * fs - r, cy + dy * c.u * fs - r * 0.62,
                       cx + dx * c.u * fs + r, cy + dy * c.u * fs + r * 0.62],
                      fill=(225, 240, 252))
        for dx, dy, r in [(0, -8, 64), (70, 6, 50), (-70, 8, 48), (28, -34, 46)]:
            r *= c.u * fs
            d.ellipse([cx + dx * c.u * fs - r, cy + dy * c.u * fs - r * 0.62,
                       cx + dx * c.u * fs + r, cy + dy * c.u * fs + r * 0.62],
                      fill="white")
    for i in range(4):                                     # birds
        bx = ((i * 0.27 + t * 0.018) % 1.15 - 0.07) * c.w
        by = c.y(0.16 + 0.035 * i) + 12 * c.u * math.sin(t * 3 + i * 2)
        flap = 16 * c.u * math.sin(t * 9 + i * 1.7)
        d.arc([bx - 34 * c.u, by - 18 * c.u - flap, bx, by + 18 * c.u], 200, 340,
              fill=INK, width=c.ow(6))
        d.arc([bx, by - 18 * c.u - flap, bx + 34 * c.u, by + 18 * c.u], 200, 340,
              fill=INK, width=c.ow(6))


def _sea(d, c, t, sea_y, deep=(24, 105, 185), shallow=(64, 168, 228)):
    _vgradient(d, 0, sea_y, c.w, c.h, shallow, deep)
    _texture(d, c, (0, sea_y, c.w, c.h), n=70, col=_sh(shallow, 1.18),
             alpha_seed=11, rmax=9)
    for i in range(5):
        _waves(d, c, sea_y + (30 + i * 105) * c.u, t + i,
               color=(200, 240, 255) if i == 0 else (140, 210, 245))
    # sparkle glints
    rng = random.Random(42)
    for i in range(22):
        x = rng.random() * c.w
        y = sea_y + rng.random() * max(1, c.safe_y - sea_y)
        if (int(t * 3) + i) % 3:
            s = 13 * c.u
            d.line([(x - s, y), (x + s, y)], fill=(235, 250, 255), width=c.ow(4))
            d.line([(x, y - s), (x, y + s)], fill=(235, 250, 255), width=c.ow(4))


def _ground(d, c, gy, color=(116, 196, 102)):
    _vgradient(d, 0, gy, c.w, c.h, color, _sh(color, 0.72))
    d.rectangle([0, gy, c.w, gy + 16 * c.u], fill=_sh(color, 1.14))
    _texture(d, c, (0, gy, c.w, c.h), n=80, col=_sh(color, 0.85),
             alpha_seed=13, rmax=8)
    rng = random.Random(17)                                # grass tufts + flowers
    for i in range(34):
        x = rng.random() * c.w
        y = gy + 24 * c.u + rng.random() * max(1, c.safe_y - gy - 24 * c.u)
        for dx in (-9, 0, 9):
            d.line([(x, y), (x + dx * c.u, y - 26 * c.u)], fill=_sh(color, 0.68),
                   width=max(2, int(5 * c.u)))
        if i % 6 == 0:
            for a in range(5):
                px = x + 13 * c.u * math.cos(a * 1.256)
                py = y - 30 * c.u + 13 * c.u * math.sin(a * 1.256)
                d.ellipse([px - 9 * c.u, py - 9 * c.u, px + 9 * c.u, py + 9 * c.u],
                          fill=(255, 150, 200))
            d.ellipse([x - 8 * c.u, y - 38 * c.u, x + 8 * c.u, y - 22 * c.u],
                      fill=(255, 220, 80))


def _crane(d, c, x, base_y, top_y, t, load=True):
    """Detailed lattice crane with cab, counterweight, hook block + load."""
    u = c.u
    col, dark = (245, 172, 38), (198, 132, 26)
    _shadow(d, c, x, base_y + 8 * u, 130 * u)
    for dx in (-42, 42):
        d.line([(x + dx * u, base_y), (x + dx * u, top_y)], fill=INK,
               width=max(3, int(24 * u)))
        d.line([(x + dx * u, base_y), (x + dx * u, top_y)], fill=col,
               width=max(2, int(15 * u)))
    y = base_y
    while y > top_y + 60 * u:                              # lattice cross-bracing
        d.line([(x - 42 * u, y), (x + 42 * u, y - 72 * u)], fill=dark, width=c.ow(7))
        d.line([(x + 42 * u, y), (x - 42 * u, y - 72 * u)], fill=dark, width=c.ow(7))
        y -= 72 * u
    _cel_rect(d, [x - 78 * u, base_y - 42 * u, x + 78 * u, base_y], (90, 98, 115),
              c, radius=12, ow=6)
    jib_y = top_y
    d.line([(x - 400 * u, jib_y), (x + 150 * u, jib_y)], fill=INK, width=max(3, int(28 * u)))
    d.line([(x - 400 * u, jib_y), (x + 150 * u, jib_y)], fill=col, width=max(2, int(18 * u)))
    d.line([(x, jib_y - 110 * u), (x - 380 * u, jib_y)], fill=dark, width=c.ow(7))
    d.line([(x, jib_y - 110 * u), (x + 140 * u, jib_y)], fill=dark, width=c.ow(7))
    d.line([(x, jib_y), (x, jib_y - 110 * u)], fill=col, width=max(2, int(16 * u)))
    _cel_rect(d, [x + 92 * u, jib_y - 6 * u, x + 168 * u, jib_y + 92 * u],
              (105, 112, 128), c, radius=10, ow=6)         # counterweight
    _cel_rect(d, [x - 96 * u, jib_y + 8 * u, x - 8 * u, jib_y + 96 * u],
              (70, 150, 225), c, radius=12, ow=6)          # cab
    d.rectangle([x - 84 * u, jib_y + 22 * u, x - 34 * u, jib_y + 62 * u],
                fill=(205, 240, 255), outline=INK, width=c.ow(4))
    if (int(t * 2) % 2) == 0:                              # warning light
        d.ellipse([x - 13 * u, jib_y - 138 * u, x + 13 * u, jib_y - 112 * u],
                  fill=(255, 70, 60), outline=INK, width=c.ow(4))
    if load:
        hx = x - 315 * u + 26 * u * math.sin(t * 1.3)
        hy = jib_y + (170 + 85 * math.sin(t * 1.6)) * u
        d.line([(hx, jib_y), (hx, hy)], fill=INK, width=c.ow(7))
        _cel_rect(d, [hx - 30 * u, hy - 34 * u, hx + 30 * u, hy + 6 * u],
                  (90, 98, 115), c, radius=9, ow=6)        # hook block
        _cel_rect(d, [hx - 92 * u, hy + 8 * u, hx + 92 * u, hy + 116 * u],
                  (212, 218, 228), c, radius=12, ow=7)     # concrete panel
        for i in range(4):
            for j in range(2):
                px, py = hx - 62 * u + i * 42 * u, hy + 36 * u + j * 48 * u
                d.ellipse([px - 7 * u, py - 7 * u, px + 7 * u, py + 7 * u],
                          fill=(150, 158, 172))


def scene_map(img, d, c, t, k, spec):
    """Two land characters over a textured sea; route, plane, boat, crew."""
    _sky(d, c, t)
    sea_y = c.y(0.46 if c.portrait else 0.54)
    _mountains(d, c, sea_y + 6 * c.u, col=(140, 180, 205), seed=8, hmax=0.16,
               snow=False)
    _sea(d, c, t, sea_y)
    drop = (1 - _pop(k)) * -0.20 * c.h
    rx, ry = c.w * (0.175 if c.portrait else 0.118), c.h * (0.115 if c.portrait else 0.19)
    cy = c.y(0.355 if c.portrait else 0.42) + drop
    mood = spec.get("mood") or ("wow" if k < 0.55 else "happy")
    draw_map_blob(d, c, c.x(0.235), cy, rx, ry, t, color=(102, 204, 112),
                  mood=mood, look=1, seed=1, label=spec.get("label") or "LAND A", talk=True)
    draw_map_blob(d, c, c.x(0.775), cy, rx, ry, t, color=(250, 198, 92),
                  mood=mood, look=-1, seed=4, label=spec.get("label2") or "LAND B")
    _flag(d, c, c.x(0.235), cy - ry * 0.98, t, s=0.95, emblem="star")
    _flag(d, c, c.x(0.775), cy - ry * 0.98, t + 1, color=(60, 140, 240), s=0.95)
    if k > 0.28:                                           # dotted route + plane
        n = 11
        for i in range(n):
            f = i / (n - 1)
            if f > (k - 0.28) / 0.72:
                break
            x = _lerp(c.x(0.30), c.x(0.71), f)
            y = sea_y + c.h * 0.085 + c.h * 0.075 * math.sin(f * math.pi) \
                + 8 * c.u * math.sin(t * 4 + i)
            r = (15 + 5 * math.sin(t * 6 + i)) * c.u
            d.ellipse([x - r, y - r, x + r, y + r], fill=(255, 226, 92),
                      outline=INK, width=c.ow(5))
        pf = min(1, (k - 0.28) / 0.72)
        px = _lerp(c.x(0.30), c.x(0.71), pf)
        py = sea_y + c.h * 0.085 + c.h * 0.075 * math.sin(pf * math.pi) - 46 * c.u
        _cel_ellipse(d, [px - 62 * c.u, py - 24 * c.u, px + 62 * c.u, py + 24 * c.u],
                     (248, 250, 252), c, ow=6)
        d.polygon([(px - 6 * c.u, py - 8 * c.u), (px - 52 * c.u, py - 58 * c.u),
                   (px + 26 * c.u, py - 10 * c.u)], fill=(235, 80, 80),
                  outline=INK)
        d.polygon([(px - 58 * c.u, py - 6 * c.u), (px - 88 * c.u, py - 44 * c.u),
                   (px - 34 * c.u, py + 2 * c.u)], fill=(235, 80, 80), outline=INK)
        for i in range(4):
            d.ellipse([px - 34 * c.u + i * 26 * c.u, py - 12 * c.u,
                       px - 18 * c.u + i * 26 * c.u, py + 4 * c.u],
                      fill=(150, 215, 250), outline=INK, width=c.ow(3))
    boat_x = _lerp(c.x(0.10), c.x(0.86), (t * 0.055) % 1.0)
    boat_y = sea_y + c.h * 0.16 + 9 * c.u * math.sin(t * 3)
    d.polygon([(boat_x - 105 * c.u, boat_y), (boat_x + 105 * c.u, boat_y),
               (boat_x + 64 * c.u, boat_y + 58 * c.u), (boat_x - 64 * c.u, boat_y + 58 * c.u)],
              fill=(168, 100, 58))
    d.line([(boat_x - 105 * c.u, boat_y), (boat_x + 105 * c.u, boat_y),
            (boat_x + 64 * c.u, boat_y + 58 * c.u), (boat_x - 64 * c.u, boat_y + 58 * c.u),
            (boat_x - 105 * c.u, boat_y)], fill=INK, width=c.ow(7), joint="curve")
    d.line([(boat_x, boat_y), (boat_x, boat_y - 145 * c.u)], fill=INK, width=c.ow(8))
    d.polygon([(boat_x + 8 * c.u, boat_y - 140 * c.u), (boat_x + 8 * c.u, boat_y - 10 * c.u),
               (boat_x + 88 * c.u, boat_y - 10 * c.u)], fill="white", outline=INK)
    d.polygon([(boat_x - 8 * c.u, boat_y - 122 * c.u), (boat_x - 8 * c.u, boat_y - 10 * c.u),
               (boat_x - 68 * c.u, boat_y - 10 * c.u)], fill=(255, 226, 160), outline=INK)
    _fish(d, c, c.x(0.14) + (t * 65 * c.u) % (c.w * 0.66), c.y(0.70), 44 * c.u, t)
    _fish(d, c, c.x(0.88) - (t * 48 * c.u) % (c.w * 0.56), c.y(0.78), 36 * c.u, t,
          color=(255, 122, 165), flip=-1)
    _bubbles(d, c, t, (c.x(0.05), sea_y + 40 * c.u, c.x(0.95), c.safe_y))
    draw_person(d, c, c.x(0.23), c.safe_y, s=0.82 if c.portrait else 0.72,
                t=t, pose="point", mood="wow" if k < 0.4 else "happy", seed=0, talk=True)
    draw_person(d, c, c.x(0.80), c.safe_y, s=0.74 if c.portrait else 0.64,
                t=t + 1.1, pose="cheer" if k > 0.7 else "wave",
                engineer=False, shirt=(240, 120, 70), seed=2, mood="grin")
    if k > 0.55:
        _burst(d, c, c.x(0.52), c.y(0.235), 105 * c.u, "WOW!", t)
    _crew(d, c, t, k, [(0.52, 0.62, "wave", (120, 150, 245), 6, False, 1)])
    _dog(d, c, c.x(0.63), c.safe_y, s=0.62, t=t)
    _stamp(img, c, c.x(0.70), c.y(0.685), spec.get("stamp") or "WOW!", k)


def scene_tunnel(img, d, c, t, k, spec):
    """Cross-section: textured sea, layered rock, detailed TBM, train, crew."""
    _sky(d, c, t)
    sea_top, bed_y = c.y(0.235), c.y(0.495 if c.portrait else 0.55)
    _vgradient(d, 0, sea_top, c.w, bed_y, (70, 175, 232), (26, 108, 188))
    _texture(d, c, (0, sea_top, c.w, bed_y), n=55, col=(150, 220, 250),
             alpha_seed=21, rmax=8)
    _waves(d, c, sea_top + 34 * c.u, t)
    _waves(d, c, sea_top + (bed_y - sea_top) * 0.45, t + 1, color=(140, 212, 248))
    # ship on the surface
    ship_x = _lerp(c.x(0.06), c.x(0.82), (t * 0.04) % 1.0)
    sy = sea_top + 6 * c.u + 6 * c.u * math.sin(t * 2.6)
    d.polygon([(ship_x - 120 * c.u, sy), (ship_x + 130 * c.u, sy),
               (ship_x + 92 * c.u, sy + 46 * c.u), (ship_x - 84 * c.u, sy + 46 * c.u)],
              fill=(70, 84, 110), outline=INK)
    for i, col in enumerate([(235, 90, 80), (90, 180, 240), (120, 215, 140)]):
        _cel_rect(d, [ship_x - 88 * c.u + i * 62 * c.u, sy - 52 * c.u,
                      ship_x - 34 * c.u + i * 62 * c.u, sy - 4 * c.u], col, c,
                  radius=7, ow=5)
    _fish(d, c, c.x(0.12) + (t * 72 * c.u) % (c.w * 0.72),
          sea_top + (bed_y - sea_top) * 0.62, 42 * c.u, t)
    _fish(d, c, c.x(0.90) - (t * 55 * c.u) % (c.w * 0.6),
          sea_top + (bed_y - sea_top) * 0.38, 32 * c.u, t, color=(120, 220, 170),
          flip=-1)
    _bubbles(d, c, t, (c.x(0.05), sea_top + 30 * c.u, c.x(0.95), bed_y - 16 * c.u))
    # layered rock strata
    strata = [(172, 132, 92), (152, 114, 78), (132, 98, 68), (112, 84, 60)]
    band = (c.h - bed_y) / len(strata)
    for i, col in enumerate(strata):
        _vgradient(d, 0, bed_y + i * band, c.w, bed_y + (i + 1) * band + 2,
                   col, _sh(col, 0.88), steps=8)
        pts = [(x, bed_y + i * band + 10 * c.u * math.sin(x / (130 * c.u) + i * 2))
               for x in range(0, c.w + 1, max(10, int(26 * c.u)))]
        d.line(pts, fill=_sh(col, 0.72), width=c.ow(6))
    _texture(d, c, (0, bed_y, c.w, c.h), n=110, col=(96, 72, 50),
             alpha_seed=23, rmax=11)
    for i in range(14):                                    # embedded rocks/gems
        x, y = (i * 211 * c.u) % c.w, bed_y + 46 * c.u + (i * 157 * c.u) % max(1, c.safe_y - bed_y)
        _cel_ellipse(d, [x, y, x + 44 * c.u, y + 28 * c.u], (120, 92, 64), c, ow=4)
    ty = bed_y + (c.safe_y - bed_y) * 0.52
    tr = (c.safe_y - bed_y) * 0.335
    tbm_x = _lerp(c.x(0.22), c.x(0.64), _ease(k))
    d.rectangle([-40, ty - tr, tbm_x, ty + tr], fill=(58, 66, 86))
    d.ellipse([tbm_x - tr, ty - tr, tbm_x + tr, ty + tr], fill=(58, 66, 86))
    d.rectangle([-40, ty - tr, tbm_x, ty - tr + 26 * c.u], fill=(86, 96, 120))
    for i in range(7):
        x = c.x(0.055) + i * c.w * 0.115
        if x < tbm_x - tr * 0.4:
            d.arc([x - tr * 0.42, ty - tr, x + tr * 0.42, ty + tr], 90, 270,
                  fill=(205, 216, 232), width=max(2, int(17 * c.u)))
            d.arc([x - tr * 0.42, ty - tr, x + tr * 0.42, ty + tr], 90, 270,
                  fill=INK, width=c.ow(4))
    for i in range(9):                                     # tunnel lights
        x = c.x(0.04) + i * c.w * 0.09
        if x < tbm_x - tr * 0.5 and (int(t * 3) + i) % 2 == 0:
            d.ellipse([x - 11 * c.u, ty - tr + 34 * c.u, x + 11 * c.u, ty - tr + 56 * c.u],
                      fill=(255, 238, 160), outline=INK, width=c.ow(3))
    if k > 0.78:                                           # train zooms through
        tx = _lerp(-c.w * 0.48, c.w * 1.05, (k - 0.78) / 0.22)
        th = tr * 0.62
        _speed_lines(d, c, tx + c.w * 0.2, ty, t, n=8, r0=0.16)
        _cel_rect(d, [tx, ty - th, tx + c.w * 0.44, ty + th], (235, 72, 72), c,
                  radius=int(th * 0.55 / max(1, c.u)), ow=8)
        d.rectangle([tx, ty + th * 0.35, tx + c.w * 0.44, ty + th * 0.62],
                    fill=(255, 220, 90))
        for i in range(4):
            wx = tx + c.w * 0.04 + i * c.w * 0.098
            _cel_rect(d, [wx, ty - th * 0.70, wx + c.w * 0.068, ty + th * 0.10],
                      (195, 238, 255), c, radius=14, ow=5)
    u = c.u
    _cel_rect(d, [tbm_x - 46 * u, ty - tr * 0.92, tbm_x + 242 * u, ty + tr * 0.92],
              (245, 174, 40), c, radius=58, ow=8)          # TBM body
    d.rectangle([tbm_x + 42 * u, ty - tr * 0.92, tbm_x + 100 * u, ty + tr * 0.92],
                fill=(214, 92, 42))
    for i in range(5):                                     # body panels + rivets
        px = tbm_x + 122 * u + i * 24 * u
        d.line([(px, ty - tr * 0.92), (px, ty + tr * 0.92)], fill=(198, 132, 26),
               width=c.ow(5))
    for i in range(6):
        px, py = tbm_x - 18 * u + i * 44 * u, ty - tr * 0.68
        d.ellipse([px - 8 * u, py - 8 * u, px + 8 * u, py + 8 * u],
                  fill=(255, 240, 170), outline=INK, width=c.ow(3))
    _cel_rect(d, [tbm_x + 118 * u, ty - tr * 0.42, tbm_x + 212 * u, ty + tr * 0.10],
              (150, 220, 250), c, radius=16, ow=6)         # cab window
    _eyes(d, c, tbm_x + 165 * u, ty - tr * 0.20, 26 * u, 17 * u, t, seed=4,
          mood="wow")
    cx, cr = tbm_x + 278 * u, tr * 1.10                    # cutter head
    _cel_ellipse(d, [cx - cr, ty - cr, cx + cr, ty + cr], (196, 206, 222), c, ow=9)
    for i in range(8):
        a = t * 5 + i * math.pi / 4
        x2, y2 = cx + cr * 0.92 * math.cos(a), ty + cr * 0.92 * math.sin(a)
        d.line([(cx, ty), (x2, y2)], fill=INK, width=max(3, int(27 * u)))
        d.line([(cx, ty), (x2, y2)], fill=(112, 124, 146), width=max(2, int(18 * u)))
        _cel_ellipse(d, [x2 - 22 * u, y2 - 22 * u, x2 + 22 * u, y2 + 22 * u],
                     (82, 94, 116), c, ow=5)
    _cel_ellipse(d, [cx - 44 * u, ty - 44 * u, cx + 44 * u, ty + 44 * u],
                 (245, 174, 40), c, ow=7)
    _particles(d, c, t, (cx - cr, ty - cr, cx + cr * 1.3, ty + cr), kind="sparks", n=18)
    for i in range(5):                                     # conveyor rocks
        x = tbm_x - 96 * u - ((t * 170 * u + i * 94 * u) % (440 * u))
        _cel_ellipse(d, [x, ty + tr * 0.50, x + 46 * u, ty + tr * 0.50 + 38 * u],
                     (118, 92, 64), c, ow=5)
    draw_person(d, c, c.x(0.185), c.safe_y, s=0.80 if c.portrait else 0.68,
                t=t, pose="wave", seed=1, talk=True)
    draw_person(d, c, c.x(0.865), c.safe_y, s=0.66 if c.portrait else 0.56,
                t=t + 0.8, pose="point", shirt=(90, 190, 120), seed=3, flip=-1)
    if k > 0.5:
        _burst(d, c, c.x(0.50), c.y(0.175), 92 * c.u, "DIG!", t,
               col=(255, 170, 80))
    _crew(d, c, t, k, [(0.50, 0.60, "carry", (235, 110, 160), 7, True, 1),
                       (0.335, 0.56, "cheer", (90, 170, 235), 6, True, 1)])
    _stamp(img, c, c.x(0.80), c.y(0.20), spec.get("stamp") or "DIGGING!", k)


def scene_bridge(img, d, c, t, k, spec):
    """Pillar from a cofferdam, suspension cables, deck, car, crew, blob."""
    _sky(d, c, t)
    sea_y = c.y(0.47 if c.portrait else 0.55)
    _mountains(d, c, sea_y + 4 * c.u, col=(150, 190, 215), seed=12, hmax=0.15,
               snow=False)
    _sea(d, c, t, sea_y)
    cx = c.x(0.53)
    ring_y = sea_y + c.h * 0.078
    _shadow(d, c, cx, ring_y + 96 * c.u, 270 * c.u, 42 * c.u)
    _cel_ellipse(d, [cx - 262 * c.u, ring_y - 108 * c.u, cx + 262 * c.u, ring_y + 108 * c.u],
                 (122, 138, 160), c, ow=8)                 # cofferdam
    _cel_ellipse(d, [cx - 202 * c.u, ring_y - 76 * c.u, cx + 202 * c.u, ring_y + 76 * c.u],
                 (190, 204, 220), c, ow=6)
    for i in range(10):                                    # sheet piles
        a = i / 10 * 2 * math.pi
        px, py = cx + 232 * c.u * math.cos(a), ring_y + 92 * c.u * math.sin(a)
        d.ellipse([px - 12 * c.u, py - 12 * c.u, px + 12 * c.u, py + 12 * c.u],
                  fill=(90, 104, 128), outline=INK, width=c.ow(4))
    deck_y = c.y(0.295 if c.portrait else 0.335)
    pillar_top = _lerp(ring_y - 40 * c.u, deck_y + 60 * c.u, _ease(k))
    _cel_rect(d, [cx - 70 * c.u, pillar_top, cx + 70 * c.u, ring_y + 34 * c.u],
              (210, 218, 230), c, radius=16, ow=8)
    for i in range(4):
        y = _lerp(pillar_top + 40 * c.u, ring_y, (i + 1) / 5)
        d.line([(cx - 70 * c.u, y), (cx + 70 * c.u, y)], fill=(160, 172, 192),
               width=c.ow(6))
    tower_top = deck_y - c.h * 0.115
    _cel_rect(d, [cx - 34 * c.u, tower_top, cx + 34 * c.u, deck_y + 60 * c.u],
              (235, 92, 84), c, radius=14, ow=7)           # suspension tower
    deck_x = _lerp(-c.w * 0.58, c.x(0.015), _ease(min(1, k * 1.15)))
    deck_w = c.w * 0.66
    _cel_rect(d, [deck_x, deck_y, deck_x + deck_w, deck_y + 60 * c.u],
              (92, 104, 128), c, radius=12, ow=7)          # deck
    for i in range(7):                                     # road dashes + lamps
        x = deck_x + 36 * c.u + i * deck_w / 7
        d.rectangle([x, deck_y + 24 * c.u, x + 52 * c.u, deck_y + 36 * c.u],
                    fill=(255, 236, 150))
        d.line([(x, deck_y), (x, deck_y - 62 * c.u)], fill=INK, width=c.ow(6))
        d.ellipse([x - 12 * c.u, deck_y - 86 * c.u, x + 12 * c.u, deck_y - 62 * c.u],
                  fill=(255, 240, 170), outline=INK, width=c.ow(4))
    for sgn in (-1, 1):                                    # main cables
        pts = []
        for i in range(21):
            f = i / 20
            x = cx + sgn * deck_w * 0.52 * f
            y = _lerp(tower_top + 16 * c.u, deck_y - 6 * c.u, f) \
                + c.h * 0.045 * math.sin(f * math.pi)
            pts.append((x, y))
        d.line(pts, fill=INK, width=c.ow(9))
        d.line(pts, fill=(255, 220, 120), width=c.ow(4))
        for i in range(1, 6):                              # hangers
            f = i / 6
            x = cx + sgn * deck_w * 0.52 * f
            y = _lerp(tower_top + 16 * c.u, deck_y - 6 * c.u, f) \
                + c.h * 0.045 * math.sin(f * math.pi)
            if deck_x < x < deck_x + deck_w:
                d.line([(x, y), (x, deck_y)], fill=INK, width=c.ow(4))
    if k > 0.5:
        car_x = _lerp(c.x(0.03), c.x(0.50), (k - 0.5) / 0.5)
        _car(d, c, car_x, deck_y - 2 * c.u, s=0.92)
        _car(d, c, car_x - c.w * 0.24, deck_y - 2 * c.u, s=0.92, col=(70, 160, 240))
    _crane(d, c, c.x(0.875), c.y(0.70), c.y(0.255), t)
    draw_map_blob(d, c, c.x(0.185), c.y(0.375 if c.portrait else 0.44),
                  c.w * (0.155 if c.portrait else 0.098),
                  c.h * (0.102 if c.portrait else 0.155),
                  t, color=(102, 204, 112), mood="wow", look=1, seed=2, label="LAND")
    _fish(d, c, c.x(0.12) + (t * 62 * c.u) % (c.w * 0.7), c.y(0.74), 42 * c.u, t)
    _bubbles(d, c, t, (c.x(0.05), sea_y + 60 * c.u, c.x(0.95), c.safe_y))
    draw_person(d, c, c.x(0.255), c.safe_y, s=0.86 if c.portrait else 0.74,
                t=t, pose="point", seed=0, talk=True)
    draw_person(d, c, c.x(0.70), c.safe_y, s=0.70 if c.portrait else 0.60,
                t=t + 1.4, pose="cheer" if k > 0.75 else "carry",
                shirt=(245, 165, 60), seed=5)
    _crew(d, c, t, k, [(0.455, 0.60, "wave", (120, 150, 245), 3, False, 1)])
    _cat(d, c, c.x(0.575), c.safe_y, s=0.64, t=t)
    _stamp(img, c, c.x(0.72), c.y(0.74), spec.get("stamp") or "IN THE SEA!", k)


def scene_dam(img, d, c, t, k, spec):
    """Curved dam, rising lake, spillway foam, powerhouse, crew, blob."""
    _sky(d, c, t)
    gy = c.y(0.79 if c.portrait else 0.81)
    _mountains(d, c, gy, col=(120, 175, 150), seed=6, hmax=0.34)
    _ground(d, c, gy, color=(104, 182, 96))
    for tx in (0.06, 0.14, 0.88, 0.95):
        _tree(d, c, c.x(tx), gy + c.h * 0.045, s=0.9)
    dam_x, dam_w = c.x(0.50), c.w * (0.31 if c.portrait else 0.21)
    dam_top = c.y(0.295 if c.portrait else 0.315)
    lake_y = _lerp(gy - c.h * 0.06, dam_top + c.h * 0.05, _ease(k))
    _vgradient(d, 0, lake_y, dam_x + 10 * c.u, gy, (78, 182, 238), (30, 118, 200))
    _texture(d, c, (0, lake_y, dam_x, gy), n=45, col=(170, 228, 252),
             alpha_seed=31, rmax=8)
    for i in range(3):
        _waves(d, c, lake_y + (36 + i * 105) * c.u, t + i)
    _fish(d, c, c.x(0.10) + (t * 58 * c.u) % (c.w * 0.30),
          lake_y + (gy - lake_y) * 0.55, 36 * c.u, t)
    wall = [(dam_x, dam_top), (dam_x + dam_w * 0.44, dam_top),
            (dam_x + dam_w, gy), (dam_x - dam_w * 0.10, gy)]
    _cel_poly(d, wall, (202, 210, 222), c, ow=8)
    for i in range(6):
        f = i / 6
        y = _lerp(dam_top + 34 * c.u, gy - 22 * c.u, f)
        d.line([(dam_x - dam_w * 0.10 + dam_w * 0.10 * f, y),
                (dam_x + dam_w * (0.44 + 0.56 * f), y)],
               fill=(168, 180, 198), width=c.ow(7))
    for i in range(4):                                     # buttress lines
        f = 0.2 + i * 0.2
        d.line([(dam_x + dam_w * 0.44 * f, dam_top + 10 * c.u),
                (dam_x + dam_w * (0.1 + 0.85 * f), gy - 8 * c.u)],
               fill=(168, 180, 198), width=c.ow(6))
    if k > 0.45:                                           # spillway + foam
        sx = dam_x + dam_w * 0.80
        for i in range(6):
            off = ((t * 300 * c.u + i * 85 * c.u) % max(1, gy - dam_top))
            _cel_ellipse(d, [sx - 30 * c.u, dam_top + off, sx + 30 * c.u,
                             dam_top + off + 62 * c.u], (178, 230, 255), c, ow=4)
        for i in range(7):
            fx = sx + ((i * 53) % 190 - 80) * c.u
            fr = (26 + (i % 3) * 14) * c.u * (1 + 0.15 * math.sin(t * 7 + i))
            d.ellipse([fx - fr, gy - fr * 0.55, fx + fr, gy + fr * 0.45],
                      fill=(235, 250, 255), outline=(170, 220, 245), width=c.ow(4))
        _particles(d, c, t, (sx - 90 * c.u, gy - 190 * c.u, sx + 130 * c.u, gy),
                   kind="dust", n=14)
    _cel_rect(d, [dam_x - 34 * c.u, dam_top - 30 * c.u, dam_x + dam_w * 0.58, dam_top],
              (92, 104, 128), c, radius=10, ow=6)          # road on top
    for i in range(4):
        x = dam_x + i * dam_w * 0.16
        d.rectangle([x, dam_top - 20 * c.u, x + 34 * c.u, dam_top - 11 * c.u],
                    fill=(255, 236, 150))
    _car(d, c, dam_x + dam_w * 0.10 + 30 * c.u * math.sin(t * 0.8), dam_top - 28 * c.u,
         s=0.55, col=(245, 190, 60))
    _flag(d, c, dam_x + dam_w * 0.48, dam_top - 28 * c.u, t, color=(60, 160, 240),
          s=0.82, emblem="star")
    _cel_rect(d, [dam_x + dam_w * 0.98, gy - 128 * c.u, dam_x + dam_w * 1.52, gy],
              (245, 200, 110), c, radius=12, ow=7)         # powerhouse
    d.polygon([(dam_x + dam_w * 0.94, gy - 126 * c.u),
               (dam_x + dam_w * 1.25, gy - 196 * c.u),
               (dam_x + dam_w * 1.56, gy - 126 * c.u)], fill=(220, 85, 70),
              outline=INK)
    for i in range(3):
        wx = dam_x + dam_w * (1.06 + i * 0.16)
        _cel_rect(d, [wx, gy - 96 * c.u, wx + dam_w * 0.11, gy - 48 * c.u],
                  (255, 240, 170) if (int(t * 2) + i) % 3 else (190, 235, 255),
                  c, radius=8, ow=5)
    draw_map_blob(d, c, c.x(0.20), c.y(0.40 if c.portrait else 0.46),
                  c.w * (0.15 if c.portrait else 0.093),
                  c.h * (0.098 if c.portrait else 0.148),
                  t, color=(102, 204, 112), mood="worried" if k < 0.5 else "happy",
                  look=1, seed=3, label="RIVER")
    draw_person(d, c, c.x(0.815), c.safe_y, s=0.86 if c.portrait else 0.74,
                t=t, pose="thumbsup" if k > 0.6 else "point", seed=2, talk=True)
    draw_person(d, c, c.x(0.62), c.safe_y, s=0.68 if c.portrait else 0.58,
                t=t + 0.7, pose="carry", shirt=(160, 110, 235), seed=6)
    if k > 0.62:
        _burst(d, c, c.x(0.24), c.y(0.205), 96 * c.u, "POWER!", t,
               col=(160, 230, 255))
    _crew(d, c, t, k, [(0.42, 0.60, "wave", (90, 200, 140), 6, True, 1)])
    _dog(d, c, c.x(0.94), c.safe_y, s=0.62, t=t, col=(150, 115, 85))
    _stamp(img, c, c.x(0.27), c.y(0.71), spec.get("stamp") or "HOLDS IT BACK!", k)


def _dog(d, c, x, ground_y, s=1.0, t=0.0, col=(222, 170, 105)):
    u = c.u * s
    wag = 0.5 * math.sin(t * 11)
    _shadow(d, c, x, ground_y + 5 * u, 95 * u)
    d.line([(x - 78 * u, ground_y - 78 * u),
            (x - 128 * u, ground_y - 128 * u + 26 * u * wag)],
           fill=INK, width=max(3, int(24 * u)))
    d.line([(x - 78 * u, ground_y - 78 * u),
            (x - 128 * u, ground_y - 128 * u + 26 * u * wag)],
           fill=col, width=max(2, int(15 * u)))
    for dx in (-52, 48):
        d.line([(x + dx * u, ground_y - 52 * u), (x + dx * u, ground_y - 6 * u)],
               fill=INK, width=max(3, int(30 * u)))
        d.line([(x + dx * u, ground_y - 52 * u), (x + dx * u, ground_y - 6 * u)],
               fill=col, width=max(2, int(20 * u)))
    _cel_ellipse(d, [x - 92 * u, ground_y - 118 * u, x + 78 * u, ground_y - 34 * u],
                 col, c, ow=7)
    hx, hy = x + 88 * u, ground_y - 118 * u + 6 * u * math.sin(t * 6)
    _cel_ellipse(d, [hx - 52 * u, hy - 50 * u, hx + 52 * u, hy + 50 * u], col, c, ow=7)
    d.ellipse([hx - 58 * u, hy - 62 * u, hx - 14 * u, hy + 6 * u],
              fill=_sh(col, 0.72), outline=INK, width=c.ow(6))   # floppy ear
    _cel_ellipse(d, [hx + 18 * u, hy - 8 * u, hx + 78 * u, hy + 38 * u],
                 _sh(col, 1.16), c, ow=6)                        # snout
    d.ellipse([hx + 58 * u, hy - 2 * u, hx + 82 * u, hy + 20 * u],
              fill=INK)
    if int(t * 2.2) % 3:                                        # tongue out
        _rr(d, [hx + 34 * u, hy + 30 * u, hx + 62 * u, hy + 66 * u],
                            radius=13 * u, fill=(248, 130, 150), outline=INK,
                            width=c.ow(4))
    _eyes(d, c, hx + 2 * u, hy - 18 * u, 24 * u, 15 * u, t, seed=7, look=0.6)
    d.rectangle([hx - 48 * u, hy + 38 * u, hx + 30 * u, hy + 58 * u],
                fill=(235, 70, 80), outline=INK, width=c.ow(4))  # collar


def _cat(d, c, x, ground_y, s=1.0, t=0.0, col=(245, 160, 80)):
    u = c.u * s
    _shadow(d, c, x, ground_y + 5 * u, 72 * u)
    pts = [(x - 58 * u, ground_y - 46 * u),
           (x - 108 * u, ground_y - 96 * u + 18 * u * math.sin(t * 4)),
           (x - 92 * u, ground_y - 150 * u + 14 * u * math.sin(t * 4 + 1))]
    d.line(pts, fill=INK, width=max(3, int(24 * u)), joint="curve")
    d.line(pts, fill=col, width=max(2, int(15 * u)), joint="curve")
    _cel_ellipse(d, [x - 66 * u, ground_y - 92 * u, x + 58 * u, ground_y - 8 * u],
                 col, c, ow=7)
    for i in range(3):
        d.line([(x - 34 * u + i * 30 * u, ground_y - 88 * u),
                (x - 34 * u + i * 30 * u, ground_y - 52 * u)],
               fill=_sh(col, 0.78), width=c.ow(7))
    hx, hy = x + 62 * u, ground_y - 96 * u
    for sgn in (-1, 1):
        ear = [(hx + sgn * 38 * u, hy - 30 * u), (hx + sgn * 52 * u, hy - 82 * u),
               (hx + sgn * 8 * u, hy - 52 * u)]
        d.polygon(ear, fill=col, outline=INK)
        d.polygon([(px * 0.35 + hx * 0.65, py * 0.35 + hy * 0.65 - 8 * u)
                   for px, py in ear], fill=(255, 185, 200))
    _cel_ellipse(d, [hx - 48 * u, hy - 48 * u, hx + 48 * u, hy + 48 * u], col, c, ow=7)
    _eyes(d, c, hx, hy - 10 * u, 22 * u, 14 * u, t, seed=8, look=0.5)
    d.polygon([(hx - 9 * u, hy + 12 * u), (hx + 9 * u, hy + 12 * u), (hx, hy + 24 * u)],
              fill=(240, 110, 140), outline=INK)
    for sgn in (-1, 1):
        for i in range(3):
            d.line([(hx + sgn * 26 * u, hy + (10 + i * 9) * u),
                    (hx + sgn * 66 * u, hy + (2 + i * 11) * u)],
                   fill=INK, width=c.ow(3))


def _crew(d, c, t, k, spots):
    """Extra background characters so no scene has a lone character.
    spots: list of (x_frac, scale, pose, shirt, seed, engineer, flip)."""
    for (xf, s, pose, shirt, seed, eng, flip) in spots:
        draw_person(d, c, c.x(xf), c.safe_y,
                    s=s if c.portrait else s * 0.86, t=t + seed * 0.63,
                    pose=pose, shirt=shirt, seed=seed, engineer=eng, flip=flip,
                    mood="grin" if k > 0.7 else "happy")


def scene_skyscraper(img, d, c, t, k, spec):
    """Tower floor-by-floor, skyline parallax, crane, full crew + dog."""
    _sky(d, c, t, top=(96, 182, 242), bottom=(212, 240, 252))
    gy = c.y(0.725 if c.portrait else 0.765)
    _mountains(d, c, gy, col=(165, 200, 225), seed=15, hmax=0.20, snow=False)
    _skyline(d, c, gy, t, col=(138, 182, 218), seed=3, hmax=0.34)
    _ground(d, c, gy, color=(158, 158, 168))
    d.rectangle([0, gy + c.h * 0.052, c.w, c.h], fill=(122, 97, 72))
    _texture(d, c, (0, gy + c.h * 0.052, c.w, c.h), n=50, col=(96, 74, 54),
             alpha_seed=37, rmax=9)
    bx, bw = c.x(0.385), c.w * (0.305 if c.portrait else 0.205)
    for i in range(4):
        px = bx + bw * (0.14 + i * 0.24)
        _cel_rect(d, [px - 19 * c.u, gy, px + 19 * c.u, c.safe_y - 4 * c.u],
                  (108, 115, 132), c, radius=8, ow=5)
    floors = 9
    built = max(1, int(round(_ease(k) * floors)))
    floor_h = (gy - c.y(0.195)) / floors
    for i in range(built):
        y1 = gy - i * floor_h
        y0 = y1 - floor_h
        col = (126, 186, 236) if i % 2 else (98, 164, 226)
        _cel_rect(d, [bx, y0, bx + bw, y1], col, c, radius=8, ow=6)
        # pseudo-3D side face
        d.polygon([(bx + bw, y0), (bx + bw + 44 * c.u, y0 - 26 * c.u),
                   (bx + bw + 44 * c.u, y1 - 26 * c.u), (bx + bw, y1)],
                  fill=_sh(col, 0.72), outline=INK)
        for j in range(3):
            wx = bx + bw * (0.10 + j * 0.30)
            lit = (i * 3 + j + int(t * 2)) % 5 == 0
            d.rounded_rectangle([wx, y0 + floor_h * 0.22, wx + bw * 0.19,
                                 y1 - floor_h * 0.22], radius=8 * c.u,
                                fill=(255, 238, 158) if lit else (218, 242, 255),
                                outline=INK, width=c.ow(4))
    top_y = gy - built * floor_h
    if built < floors:                                     # worker on top floor
        draw_person(d, c, bx + bw * 0.5, top_y + 6 * c.u, s=0.42, t=t,
                    pose="wave", seed=4)
    _crane(d, c, bx + bw + 185 * c.u, gy, max(c.y(0.15), top_y - 130 * c.u), t)
    if built >= floors:
        _flag(d, c, bx + bw / 2, top_y, t, s=0.9, emblem="star")
        _particles(d, c, t, (bx - 60 * c.u, top_y - 160 * c.u,
                             bx + bw + 120 * c.u, top_y + 60 * c.u),
                   kind="confetti", n=30)
    _truck(d, c, c.x(0.015), c.safe_y, s=0.78 if c.portrait else 0.66,
           col=(245, 150, 50))
    draw_person(d, c, c.x(0.205), c.safe_y, s=0.88 if c.portrait else 0.75,
                t=t, pose="point", mood="wow", seed=0, talk=True)
    _crew(d, c, t, k, [(0.855, 0.74, "carry", (245, 165, 60), 5, True, -1),
                       (0.665, 0.62, "wave", (90, 200, 140), 6, True, -1)])
    _dog(d, c, c.x(0.335), c.safe_y, s=0.72, t=t)
    _signpost(d, c, c.x(0.115), gy + c.h * 0.03, "SITE", s=0.8)
    if k > 0.55:
        _burst(d, c, c.x(0.205), c.y(0.30), 92 * c.u, "TALL!", t)
    _stamp(img, c, c.x(0.75), c.y(0.30), spec.get("stamp") or "SO TALL!", k)


def scene_taj(img, d, c, t, k, spec):
    """Taj assembling at sunrise: detailed dome/minarets, elephants, pool,
    garden, visitors + guide talking, peacock colours."""
    _sky(d, c, t, top=(252, 182, 128), bottom=(255, 234, 196), sun=False)
    sx, sy, sr = c.x(0.50), c.y(0.30), 120 * c.u
    for i in range(12):
        a = t * 0.15 + i * math.pi / 6
        d.line([(sx + sr * 1.15 * math.cos(a), sy + sr * 1.15 * math.sin(a)),
                (sx + sr * 1.65 * math.cos(a), sy + sr * 1.65 * math.sin(a))],
               fill=(255, 205, 110), width=max(3, int(15 * c.u)))
    _cel_ellipse(d, [sx - sr, sy - sr, sx + sr, sy + sr], (255, 224, 150), c, ow=7)
    gy = c.y(0.705 if c.portrait else 0.745)
    _mountains(d, c, gy, col=(205, 170, 150), seed=19, hmax=0.20, snow=False)
    _ground(d, c, gy, color=(108, 188, 100))
    for tx in (0.05, 0.12, 0.88, 0.95):
        _tree(d, c, c.x(tx), gy + c.h * 0.04, s=1.0, col=(58, 158, 88))
    cx = c.x(0.50)
    plat_w, plat_h = c.w * (0.74 if c.portrait else 0.54), c.h * 0.046
    _shadow(d, c, cx, gy + 10 * c.u, plat_w * 0.55, 30 * c.u)
    _cel_rect(d, [cx - plat_w / 2, gy - plat_h, cx + plat_w / 2, gy],
              (230, 219, 202), c, radius=10, ow=7)
    for i in range(8):
        x = cx - plat_w / 2 + i * plat_w / 8
        d.line([(x, gy - plat_h), (x, gy)], fill=(192, 176, 154), width=c.ow(4))
    body_w = plat_w * 0.52
    body_h = c.h * (0.205 if c.portrait else 0.265) * _ease(min(1, k * 1.6))
    body_y = gy - plat_h
    if body_h > 8:
        _cel_rect(d, [cx - body_w / 2, body_y - body_h, cx + body_w / 2, body_y],
                  (252, 248, 240), c, radius=14, ow=8)
        # side faces (pseudo-3D)
        d.polygon([(cx + body_w / 2, body_y - body_h),
                   (cx + body_w / 2 + 52 * c.u, body_y - body_h - 34 * c.u),
                   (cx + body_w / 2 + 52 * c.u, body_y - 34 * c.u),
                   (cx + body_w / 2, body_y)], fill=(232, 222, 205), outline=INK)
        aw, ah = body_w * 0.25, body_h * 0.74
        if ah > aw / 2 + 4:
            d.pieslice([cx - aw / 2, body_y - ah, cx + aw / 2, body_y - ah + aw],
                       start=180, end=360, fill=(122, 106, 96), outline=INK, width=c.ow(6))
            d.rectangle([cx - aw / 2, body_y - ah + aw / 2, cx + aw / 2, body_y],
                        fill=(122, 106, 96))
            d.line([(cx - aw / 2, body_y - ah + aw / 2), (cx - aw / 2, body_y)],
                   fill=INK, width=c.ow(6))
            d.line([(cx + aw / 2, body_y - ah + aw / 2), (cx + aw / 2, body_y)],
                   fill=INK, width=c.ow(6))
            # gem inlay dots around arch
            for i in range(9):
                a = math.pi + i * math.pi / 8
                px = cx + (aw / 2 + 22 * c.u) * math.cos(a)
                py = body_y - ah + aw / 2 + (aw / 2 + 22 * c.u) * math.sin(a)
                d.ellipse([px - 9 * c.u, py - 9 * c.u, px + 9 * c.u, py + 9 * c.u],
                          fill=[(235, 90, 110), (90, 200, 235), (120, 225, 150)][i % 3],
                          outline=INK, width=c.ow(3))
        for dx in (-0.37, 0.37):
            ax = cx + dx * body_w
            arch_h = body_h * 0.54
            if arch_h > 8:
                _rr(d, [ax - body_w * 0.072, body_y - arch_h,
                                     ax + body_w * 0.072, body_y],
                                    radius=min(body_w * 0.072, arch_h / 2),
                                    fill=(208, 197, 181), outline=INK, width=c.ow(5))
        for i in range(6):                                 # marble sparkle
            px = cx - body_w * 0.42 + (i * 137 % 100) / 100 * body_w * 0.84
            py = body_y - body_h * (0.15 + (i * 53 % 70) / 100)
            if (int(t * 3) + i) % 2:
                s = 11 * c.u
                d.line([(px - s, py), (px + s, py)], fill=(255, 235, 170), width=c.ow(4))
                d.line([(px, py - s), (px, py + s)], fill=(255, 235, 170), width=c.ow(4))
    dome_k = _pop(k, delay=0.35)
    if dome_k > 0.05:
        dr = body_w * 0.305 * dome_k
        dome_base = body_y - body_h
        d.pieslice([cx - dr, dome_base - dr * 1.12, cx + dr, dome_base + dr * 1.12],
                   start=180, end=360, fill=(238, 231, 218))
        d.pieslice([cx - dr, dome_base - dr * 1.12, cx + dr * 0.55, dome_base + dr * 1.12],
                   start=180, end=360, fill=(254, 251, 245))
        d.arc([cx - dr, dome_base - dr * 1.12, cx + dr, dome_base + dr * 1.12],
              180, 360, fill=INK, width=c.ow(8))
        for i in range(5):                                 # dome ribs
            f = -0.7 + i * 0.35
            d.arc([cx - dr * abs(f) - 4, dome_base - dr * 1.12,
                   cx + dr * abs(f) + 4, dome_base + dr * 1.12],
                  180, 360, fill=(214, 202, 184), width=c.ow(4))
        _cel_rect(d, [cx - dr * 0.72, dome_base - 26 * c.u, cx + dr * 0.72, dome_base + 8 * c.u],
                  (252, 248, 240), c, radius=10, ow=6)     # drum
        d.line([(cx, dome_base - dr * 1.12), (cx, dome_base - dr * 1.12 - 58 * c.u)],
               fill=(212, 172, 62), width=max(2, int(9 * c.u)))
        _cel_ellipse(d, [cx - 15 * c.u, dome_base - dr * 1.12 - 86 * c.u,
                         cx + 15 * c.u, dome_base - dr * 1.12 - 54 * c.u],
                     (235, 196, 72), c, ow=5)
    for dx in (-0.465, 0.465):
        mx = cx + dx * plat_w
        mh = c.h * (0.305 if c.portrait else 0.385) * _ease(min(1, max(0, k - 0.15) * 1.5))
        if mh > 8:
            _cel_rect(d, [mx - 27 * c.u, gy - plat_h - mh, mx + 27 * c.u, gy - plat_h],
                      (252, 248, 240), c, radius=12, ow=7)
            for i in range(3):
                y = gy - plat_h - mh * (0.3 + i * 0.28)
                d.rectangle([mx - 36 * c.u, y, mx + 36 * c.u, y + 16 * c.u],
                            fill=(232, 222, 205), outline=INK, width=c.ow(4))
            d.pieslice([mx - 42 * c.u, gy - plat_h - mh - 58 * c.u,
                        mx + 42 * c.u, gy - plat_h - mh + 28 * c.u],
                       start=180, end=360, fill=(254, 251, 245), outline=INK,
                       width=c.ow(6))
    pool_y = gy + c.h * 0.034
    _vgradient(d, cx - plat_w * 0.30, pool_y, cx + plat_w * 0.30, c.safe_y,
               (150, 218, 245), (84, 168, 222))
    d.rectangle([cx - plat_w * 0.30, pool_y, cx + plat_w * 0.30, c.safe_y],
                outline=INK, width=c.ow(6))
    _waves(d, c, pool_y + 36 * c.u, t, color=(235, 250, 255))
    for i in range(4):                                     # fountain jets
        fx = cx + (i - 1.5) * plat_w * 0.16
        fh = (52 + 26 * math.sin(t * 5 + i * 1.6)) * c.u
        d.arc([fx - 30 * c.u, pool_y + 58 * c.u - fh, fx + 30 * c.u, pool_y + 58 * c.u],
              180, 360, fill=(235, 250, 255), width=c.ow(6))
        d.ellipse([fx - 10 * c.u, pool_y + 48 * c.u - fh, fx + 10 * c.u,
                   pool_y + 68 * c.u - fh], fill="white")
    for (exf, es, ecol) in [(0.10, 1.0, (168, 173, 188)), (0.90, 0.8, (150, 156, 172))]:
        ex = c.x(exf) + (26 * c.u * math.sin(t * 1.8) if exf < 0.5 else 0)
        ey = gy + 8 * c.u
        u = c.u * es
        flip = 1 if exf < 0.5 else -1
        _shadow(d, c, ex, ey + 6 * u, 105 * u)
        for dx in (-50, 42):
            _cel_rect(d, [ex + dx * u - 17 * u, ey - 48 * u, ex + dx * u + 17 * u, ey],
                      _sh(ecol, 0.88), c, radius=10, ow=5)
        _cel_ellipse(d, [ex - 84 * u, ey - 126 * u, ex + 84 * u, ey - 20 * u],
                     ecol, c, ow=7)
        hx = ex + flip * 92 * u
        _cel_ellipse(d, [hx - 44 * u, ey - 142 * u, hx + 44 * u, ey - 54 * u],
                     ecol, c, ow=7)
        d.ellipse([hx - flip * 58 * u - 30 * u, ey - 132 * u,
                   hx - flip * 58 * u + 30 * u, ey - 52 * u],
                  fill=_sh(ecol, 0.82), outline=INK, width=c.ow(6))   # ear
        swing = 14 * u * math.sin(t * 3.2 + exf * 9)
        d.arc([hx + flip * 6 * u - 34 * u, ey - 104 * u,
               hx + flip * 6 * u + 34 * u + swing, ey - 2 * u],
              300 if flip > 0 else 160, 110 if flip > 0 else 330,
              fill=ecol, width=max(3, int(21 * u)))       # trunk
        _eyes(d, c, hx, ey - 108 * u, 20 * u, 12 * u, t, seed=3, look=flip * 0.6)
        _cel_rect(d, [ex - 56 * u, ey - 180 * u, ex + 46 * u, ey - 120 * u],
                  (252, 248, 240), c, radius=10, ow=6)     # marble block
        d.rectangle([ex - 56 * u, ey - 180 * u, ex + 46 * u, ey - 160 * u],
                    fill=(235, 90, 110))
    draw_person(d, c, c.x(0.815), c.safe_y, s=0.84 if c.portrait else 0.72,
                t=t, pose="point", engineer=False, shirt=(152, 72, 162),
                mood="wow", seed=2, talk=True)
    _crew(d, c, t, k, [(0.185, 0.72, "carry", (70, 160, 220), 1, True, 1),
                       (0.665, 0.62, "cheer", (240, 140, 60), 7, False, -1)])
    _cat(d, c, c.x(0.345), c.safe_y, s=0.66, t=t, col=(120, 130, 150))
    if k > 0.6:
        _burst(d, c, c.x(0.50), c.y(0.155), 98 * c.u, "WOW!", t)
    _stamp(img, c, c.x(0.23), c.y(0.255), spec.get("stamp") or "NO CRANES!", k)


def scene_lighthouse(img, d, c, t, k, spec):
    """Striped lighthouse, rotating beams, boat crew, gulls, keeper talking."""
    _sky(d, c, t, top=(84, 148, 222), bottom=(196, 230, 252))
    sea_y = c.y(0.625 if c.portrait else 0.665)
    _mountains(d, c, sea_y + 4 * c.u, col=(150, 190, 220), seed=22, hmax=0.14,
               snow=False)
    _sea(d, c, t, sea_y)
    cx = c.x(0.50)
    rock = [(cx - 248 * c.u, c.safe_y), (cx - 128 * c.u, sea_y + 26 * c.u),
            (cx + 138 * c.u, sea_y + 6 * c.u), (cx + 256 * c.u, c.safe_y)]
    _cel_poly(d, rock, (128, 126, 140), c, ow=8)
    for i in range(6):
        px = cx + ((i * 83) % 330 - 165) * c.u
        py = sea_y + 60 * c.u + (i * 47 % 120) * c.u
        _cel_ellipse(d, [px - 34 * c.u, py - 18 * c.u, px + 34 * c.u, py + 18 * c.u],
                     (108, 106, 122), c, ow=5)
    for i in range(5):                                     # foam at rock base
        fx = cx + (i - 2) * 105 * c.u
        fr = (34 + 10 * math.sin(t * 5 + i)) * c.u
        d.ellipse([fx - fr, c.safe_y - fr * 0.5, fx + fr, c.safe_y + fr * 0.4],
                  fill=(240, 252, 255))
    lh_h = c.h * (0.345 if c.portrait else 0.425) * _ease(min(1, k * 1.5))
    base_y = sea_y + 28 * c.u
    if lh_h > 8:
        stripes = 5
        for i in range(stripes):
            f0, f1 = i / stripes, (i + 1) / stripes
            w0, w1 = _lerp(90, 54, f0) * c.u, _lerp(90, 54, f1) * c.u
            col = (238, 72, 72) if i % 2 == 0 else (252, 252, 252)
            seg = [(cx - w0, base_y - lh_h * f0), (cx + w0, base_y - lh_h * f0),
                   (cx + w1, base_y - lh_h * f1), (cx - w1, base_y - lh_h * f1)]
            _cel_poly(d, seg, col, c, ow=6)
        for i in range(3):                                 # windows up the tower
            wy = base_y - lh_h * (0.28 + i * 0.26)
            _cel_rect(d, [cx - 20 * c.u, wy - 30 * c.u, cx + 20 * c.u, wy + 30 * c.u],
                      (255, 240, 170) if (int(t * 2) + i) % 3 else (190, 235, 255),
                      c, radius=14, ow=5)
        _cel_rect(d, [cx - 30 * c.u, base_y - 92 * c.u, cx + 30 * c.u, base_y],
                  (120, 82, 52), c, radius=14, ow=6)       # door
        lamp_y = base_y - lh_h
        if k > 0.5:                                        # beams behind lamp
            ang = t * 1.35
            for sgn in (1, -1):
                ex = cx + sgn * c.w * 0.47 * abs(math.cos(ang))
                ey = lamp_y - 34 * c.u + c.h * 0.10 * math.sin(ang) * sgn
                d.polygon([(cx, lamp_y - 34 * c.u), (ex, ey - 58 * c.u),
                           (ex, ey + 58 * c.u)], fill=(255, 246, 178))
        _cel_rect(d, [cx - 72 * c.u, lamp_y - 14 * c.u, cx + 72 * c.u, lamp_y + 14 * c.u],
                  (72, 78, 96), c, radius=10, ow=6)        # gallery
        for i in range(7):
            x = cx - 66 * c.u + i * 22 * c.u
            d.line([(x, lamp_y - 14 * c.u), (x, lamp_y - 52 * c.u)], fill=INK,
                   width=c.ow(5))
        _cel_rect(d, [cx - 50 * c.u, lamp_y - 78 * c.u, cx + 50 * c.u, lamp_y - 12 * c.u],
                  (255, 238, 158), c, radius=12, ow=7)     # lamp room
        _cel_ellipse(d, [cx - 24 * c.u, lamp_y - 64 * c.u, cx + 24 * c.u, lamp_y - 26 * c.u],
                     (255, 214, 80), c, ow=5)
        roof = [(cx - 68 * c.u, lamp_y - 76 * c.u), (cx + 68 * c.u, lamp_y - 76 * c.u),
                (cx, lamp_y - 146 * c.u)]
        _cel_poly(d, roof, (72, 78, 96), c, ow=7)
        draw_person(d, c, cx + 118 * c.u, lamp_y + 14 * c.u, s=0.40, t=t,
                    pose="wave", seed=6)                   # keeper on gallery
    boat_x = _lerp(c.x(0.10), c.x(0.80), (t * 0.06) % 1.0)
    boat_y = sea_y + c.h * 0.105 + 9 * c.u * math.sin(t * 3)
    hull = [(boat_x - 108 * c.u, boat_y), (boat_x + 108 * c.u, boat_y),
            (boat_x + 66 * c.u, boat_y + 58 * c.u), (boat_x - 66 * c.u, boat_y + 58 * c.u)]
    _cel_poly(d, hull, (168, 100, 58), c, ow=7)
    d.line([(boat_x, boat_y), (boat_x, boat_y - 150 * c.u)], fill=INK, width=c.ow(8))
    d.polygon([(boat_x + 8 * c.u, boat_y - 146 * c.u), (boat_x + 8 * c.u, boat_y - 10 * c.u),
               (boat_x + 92 * c.u, boat_y - 10 * c.u)], fill="white", outline=INK)
    d.polygon([(boat_x - 8 * c.u, boat_y - 128 * c.u), (boat_x - 8 * c.u, boat_y - 10 * c.u),
               (boat_x - 72 * c.u, boat_y - 10 * c.u)], fill=(255, 226, 160), outline=INK)
    draw_person(d, c, boat_x - 34 * c.u, boat_y + 8 * c.u, s=0.44, t=t,
                pose="wave", engineer=False, shirt=(235, 90, 90), seed=7)
    for i in range(3):                                     # gulls
        gx = c.x(0.18 + 0.24 * i) + 40 * c.u * math.sin(t * 1.8 + i * 2)
        gy2 = c.y(0.24 + 0.04 * i) + 14 * c.u * math.sin(t * 3 + i)
        _cel_ellipse(d, [gx - 34 * c.u, gy2 - 18 * c.u, gx + 34 * c.u, gy2 + 18 * c.u],
                     (252, 252, 252), c, ow=5)
        flap = 30 * c.u * math.sin(t * 10 + i * 2)
        d.polygon([(gx - 8 * c.u, gy2 - 8 * c.u), (gx - 62 * c.u, gy2 - 34 * c.u - flap),
                   (gx + 14 * c.u, gy2 + 4 * c.u)], fill=(232, 238, 246), outline=INK)
        d.ellipse([gx + 26 * c.u, gy2 - 22 * c.u, gx + 58 * c.u, gy2 + 8 * c.u],
                  fill="white", outline=INK, width=c.ow(4))
        d.polygon([(gx + 54 * c.u, gy2 - 10 * c.u), (gx + 82 * c.u, gy2 - 2 * c.u),
                   (gx + 54 * c.u, gy2 + 4 * c.u)], fill=(255, 170, 50), outline=INK)
        _eyes(d, c, gx + 40 * c.u, gy2 - 12 * c.u, 9 * c.u, 6 * c.u, t, seed=i)
    _fish(d, c, c.x(0.14) + (t * 60 * c.u) % (c.w * 0.64), c.y(0.80), 38 * c.u, t)
    draw_person(d, c, c.x(0.20), c.safe_y, s=0.84 if c.portrait else 0.72,
                t=t, pose="point", seed=1, talk=True)
    _crew(d, c, t, k, [(0.83, 0.72, "cheer", (70, 180, 200), 3, False, -1),
                       (0.665, 0.60, "carry", (245, 165, 60), 5, True, -1)])
    _dog(d, c, c.x(0.345), c.safe_y, s=0.68, t=t, col=(150, 115, 85))
    _stamp(img, c, c.x(0.77), c.y(0.30), spec.get("stamp") or "ON A ROCK!", k)


def scene_generic(img, d, c, t, k, spec):
    """Any other build: colourful structure stacking, crane, blob, full crew."""
    _sky(d, c, t)
    gy = c.y(0.765 if c.portrait else 0.785)
    _mountains(d, c, gy, col=(150, 195, 170), seed=26, hmax=0.24)
    _skyline(d, c, gy, t, col=(165, 205, 232), seed=9, hmax=0.26)
    _ground(d, c, gy)
    for tx in (0.045, 0.94):
        _tree(d, c, c.x(tx), gy + c.h * 0.035, s=0.95)
    _house(d, c, c.x(0.125), gy + c.h * 0.02, s=0.72)
    bx, bw = c.x(0.375), c.w * (0.345 if c.portrait else 0.245)
    rows = 5
    built = max(1, int(round(_ease(k) * rows)))
    row_h = (gy - c.y(0.255)) / rows
    cols = [(238, 122, 82), (252, 202, 96), (122, 204, 142), (112, 178, 238),
            (194, 144, 234)]
    for i in range(built):
        y1 = gy - i * row_h
        shrink = i * bw * 0.055
        _cel_rect(d, [bx + shrink, y1 - row_h + 6 * c.u, bx + bw - shrink, y1 - 4 * c.u],
                  cols[i % len(cols)], c, radius=20, ow=8)
        for j in range(3):
            wx = bx + shrink + bw * (0.12 + j * 0.28)
            _cel_rect(d, [wx, y1 - row_h * 0.72, wx + bw * 0.17, y1 - row_h * 0.28],
                      (255, 242, 190) if (i + j + int(t * 2)) % 4 == 0
                      else (220, 244, 255), c, radius=10, ow=5)
    top_y = gy - built * row_h
    if built < rows:
        draw_person(d, c, bx + bw * 0.5, top_y + 8 * c.u, s=0.44, t=t,
                    pose="carry", seed=4)
        _particles(d, c, t, (bx, top_y - 90 * c.u, bx + bw, top_y + 40 * c.u),
                   kind="dust", n=12)
    else:
        _flag(d, c, bx + bw / 2, top_y, t, emblem="star")
        _particles(d, c, t, (bx - 80 * c.u, top_y - 200 * c.u,
                             bx + bw + 80 * c.u, top_y + 80 * c.u),
                   kind="confetti", n=34)
    _crane(d, c, c.x(0.89), gy, c.y(0.235), t)
    draw_map_blob(d, c, c.x(0.175), c.y(0.415 if c.portrait else 0.475),
                  c.w * (0.145 if c.portrait else 0.092),
                  c.h * (0.096 if c.portrait else 0.142),
                  t, color=(102, 204, 112), mood="wow", look=1, seed=5,
                  label=spec.get("label") or "WOW", talk=True)
    _truck(d, c, c.x(0.02), c.safe_y, s=0.72 if c.portrait else 0.62,
           col=(90, 190, 140))
    draw_person(d, c, c.x(0.255), c.safe_y, s=0.90 if c.portrait else 0.76,
                t=t, pose="point", seed=0, talk=True)
    _crew(d, c, t, k, [(0.815, 0.74, "carry", (245, 165, 60), 5, True, -1),
                       (0.655, 0.62, "cheer", (235, 110, 160), 7, False, -1),
                       (0.475, 0.58, "wave", (90, 170, 235), 6, True, 1)])
    _dog(d, c, c.x(0.375), c.safe_y, s=0.66, t=t)
    if k > 0.55:
        _burst(d, c, c.x(0.255), c.y(0.245), 90 * c.u, "YES!", t)
    _stamp(img, c, c.x(0.70), c.y(0.665), spec.get("stamp") or "BUILDING!", k)


def scene_outro(img, d, c, t, k, spec):
    """Celebration: two land friends, heart, confetti, whole cast cheering."""
    _sky(d, c, t)
    sea_y = c.y(0.505 if c.portrait else 0.565)
    _sea(d, c, t, sea_y)
    _particles(d, c, t, (0, c.y(0.12), c.w, c.safe_y), kind="confetti", n=42)
    rx, ry = c.w * (0.198 if c.portrait else 0.124), c.h * (0.13 if c.portrait else 0.20)
    cy = c.y(0.37 if c.portrait else 0.43)
    draw_map_blob(d, c, c.x(0.235), cy, rx, ry, t, color=(102, 204, 112),
                  mood="happy", look=1, seed=1, label=spec.get("label") or "LAND A",
                  talk=True)
    draw_map_blob(d, c, c.x(0.765), cy, rx, ry, t, color=(250, 198, 92),
                  mood="happy", look=-1, seed=4, label=spec.get("label2") or "LAND B")
    _flag(d, c, c.x(0.235), cy - ry * 0.98, t, s=0.9, emblem="star")
    _flag(d, c, c.x(0.765), cy - ry * 0.98, t + 1, color=(60, 140, 240), s=0.9)
    hx, hy = c.x(0.50), cy - ry * 0.28 + 14 * c.u * math.sin(t * 4)
    s = (64 + 9 * math.sin(t * 4)) * c.u
    _speed_lines(d, c, hx, hy, t, n=12, r0=0.13)
    d.ellipse([hx - s, hy - s * 0.82, hx, hy + s * 0.26], fill=(245, 80, 112))
    d.ellipse([hx, hy - s * 0.82, hx + s, hy + s * 0.26], fill=(245, 80, 112))
    d.polygon([(hx - s * 0.94, hy), (hx + s * 0.94, hy), (hx, hy + s * 1.3)],
              fill=(245, 80, 112))
    d.ellipse([hx - s * 0.62, hy - s * 0.62, hx - s * 0.18, hy - s * 0.22],
              fill=(255, 165, 190))
    d.arc([hx - s, hy - s * 0.82, hx, hy + s * 0.26], 90, 300, fill=INK, width=c.ow(7))
    d.arc([hx, hy - s * 0.82, hx + s, hy + s * 0.26], 240, 90, fill=INK, width=c.ow(7))
    d.line([(hx - s * 0.94, hy), (hx, hy + s * 1.3), (hx + s * 0.94, hy)],
           fill=INK, width=c.ow(7), joint="curve")
    _fish(d, c, c.x(0.14) + (t * 62 * c.u) % (c.w * 0.66), c.y(0.72), 40 * c.u, t)
    _bubbles(d, c, t, (c.x(0.05), sea_y + 40 * c.u, c.x(0.95), c.safe_y))
    draw_person(d, c, c.x(0.50), c.safe_y, s=1.0 if c.portrait else 0.84,
                t=t, pose="thumbsup", seed=0, mood="grin", talk=True)
    _crew(d, c, t, k, [(0.185, 0.80, "cheer", (235, 110, 160), 7, False, 1),
                       (0.815, 0.80, "cheer", (90, 190, 140), 6, True, -1),
                       (0.335, 0.64, "wave", (245, 165, 60), 5, True, 1),
                       (0.665, 0.64, "wave", (120, 150, 245), 3, False, -1)])
    _dog(d, c, c.x(0.085), c.safe_y, s=0.70, t=t)
    _cat(d, c, c.x(0.915), c.safe_y, s=0.70, t=t)
    _burst(d, c, c.x(0.50), c.y(0.175), 104 * c.u, "DONE!", t)
    _stamp(img, c, c.x(0.50), c.y(0.665), spec.get("stamp") or "THAT'S BUILT!", k)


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
def _fallback_frame(w, h, t, variant):
    c = Ctx(w, h, variant=variant)
    img = Image.new("RGB", (w, h), (135, 205, 245))
    d = ImageDraw.Draw(img)
    _sky(d, c, t)
    _mountains(d, c, c.y(0.78), col=(150, 195, 170), seed=26, hmax=0.24)
    _ground(d, c, c.y(0.76 if c.portrait else 0.78))
    draw_map_blob(d, c, c.x(0.28), c.y(0.42), c.w * 0.16, c.h * 0.12,
                  t, color=(102, 204, 112), mood="happy", label="WOW", talk=True)
    draw_person(d, c, c.x(0.62), c.safe_y, s=0.92 if c.portrait else 0.78,
                t=t, pose="point", seed=0, talk=True)
    _crew(d, c, t, 0.8, [(0.845, 0.72, "cheer", (235, 110, 160), 7, False, -1),
                         (0.45, 0.60, "wave", (245, 165, 60), 5, True, 1)])
    _dog(d, c, c.x(0.12), c.safe_y, s=0.68, t=t)
    return img


def render_frame(spec: dict, w: int, h: int, t: float, dur: float = 4.0,
                 variant: int = 0, caption: str | None = None) -> Image.Image:
    """One rich cartoon frame with camera zoom/pan + vignette. Never raises.
    spec may carry talk timing: spec['talk']=False disables lip sync;
    spec['talk_offset']=seconds shifts the mouth cycle (e.g. narration start).
    """
    spec = dict(spec or {})
    scene = spec.get("scene")
    if scene not in _SCENE_FNS:
        scene = infer_scene(" ".join(str(spec.get(k) or "") for k in
                                     ("beat_text", "text", "label", "query")))
    k = max(0.0, min(1.0, t / dur)) if dur > 0 else 1.0
    # --- camera: render oversized, crop a slowly zooming/panning window ---
    zoom = _lerp(1.16, 1.05, _ease(k)) if variant % 2 == 0 else _lerp(1.05, 1.16, _ease(k))
    W, H = max(w + 2, int(w * zoom)), max(h + 2, int(h * zoom))
    c = Ctx(W, H, variant=variant)
    img = Image.new("RGB", (W, H), (135, 205, 245))
    d = ImageDraw.Draw(img)
    talk_t = t + float(spec.get("talk_offset") or 0)
    scene_spec = dict(spec)
    scene_spec["_talk_t"] = talk_t if spec.get("talk", True) else None
    try:
        _SCENE_FNS[scene](img, d, c, t + variant * 0.37, k, scene_spec)
    except Exception:
        img = _fallback_frame(W, H, t + variant * 0.37, variant)
    pan = _ease(k)
    max_x, max_y = W - w, H - h
    x0 = int(max_x * (pan if variant % 2 == 0 else 1 - pan))
    y0 = int(max_y * (0.35 + 0.3 * pan))
    img = img.crop((x0, y0, x0 + w, y0 + h))
    img = _vignette(img)
    d = ImageDraw.Draw(img)
    cc = Ctx(w, h, variant=variant)
    hook_banner(d, cc, spec.get("text") or spec.get("hook") or "")
    if caption:
        caption_bar(d, cc, caption)
    return img


def cartoon_scene(cfg: dict, spec: dict, w: int, h: int, out_dir,
                  variant: int = 0, dur: float = 4.0) -> tuple[Path, int]:
    """motion.py-compatible renderer: %04d.png frames at ANIM_FPS."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    dur = max(0.5, float(dur or 4.0))
    spec = dict(spec or {})
    if isinstance(cfg, dict):
        vcfg = cfg.get("video") or {}
        if vcfg.get("talk") is False or cfg.get("talk") is False:
            spec.setdefault("talk", False)
    n = max(2, min(MAX_FRAMES, int(round(dur * ANIM_FPS))))
    for i in range(n):
        frame = render_frame(spec, w, h, i / ANIM_FPS, dur=dur, variant=variant)
        frame.save(out_dir / f"{i:04d}.png")
    return out_dir, n


def spec_for_beat(beat: dict, heading: str = "") -> dict:
    """Turn any storyboard beat into a cartoon spec (safety net)."""
    vis = beat.get("visual") or {}
    text = str(vis.get("text") or vis.get("label") or vis.get("value") or "")
    scene = vis.get("scene") if vis.get("scene") in _SCENE_FNS else infer_scene(
        f"{heading} {beat.get('text', '')} {text}")
    return {"type": "cartoon", "scene": scene,
            "text": text[:42], "beat_text": beat.get("text", ""),
            "label": vis.get("label"), "mood": vis.get("mood"), "talk": True}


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
