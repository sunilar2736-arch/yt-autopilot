"""Immediate-mode graphics. Coordinates are 1080 x 1920, time in seconds."""

import skia as sk, numpy as np, math, json, os, subprocess as sp
from functools import lru_cache
from globe import A, DB, project
from math import pi, cos, sin, exp, sqrt

W = 0xFFFFFF
Y = 0xFFDC38
K = 0x061628
B = 0x1695FF
R = 0xFF444B
ICE = 0x8FEFFF
AA = sk.Paint.kAntiAlias_Flag if hasattr(sk.Paint, "kAntiAlias_Flag") else True
cl = lambda a: max(0, min(1, a))


def ease(x):
    x = cl(x)
    return x * x * (3 - 2 * x)


def S(t, a, d=0.46):
    return ease((t - a) / d)


def spring(t):
    return 0 if t <= 0 else 1 - exp(-12 * t) * cos(t * 18)


def curve(t, keys):
    a, x = keys[0]
    for b, y in keys[1:]:
        if t <= b:
            return x + (y - x) * S(t, a, max(0.001, b - a))
        a, x = b, y
    return x


def color(col, a=1):
    return (int(cl(a) * 255) << 24) | int(col)


def pen(col, a=1, w=0, blur=0):
    p = sk.Paint(Color=color(col, a), AntiAlias=True)
    if w:
        p.setStyle(sk.Paint.kStroke_Style)
        p.setStrokeWidth(w)
        p.setStrokeCap(sk.Paint.kRound_Cap)
        p.setStrokeJoin(sk.Paint.kRound_Join)
    if blur:
        p.setMaskFilter(sk.MaskFilter.MakeBlur(sk.kNormal_BlurStyle, blur))
    return p


@lru_cache(None)
def img(name):
    return sk.Image.open(str(A / name))


@lru_cache(None)
def face(style):
    if style == 3:
        f = A / "SC.otf"
        if f.exists():
            return sk.Typeface.MakeFromFile(str(f))
        return sk.Typeface.MakeFromFile(
            "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc", 2
        )
    return sk.Typeface.MakeFromFile(
        str(
            A / (["Inter-SemiBold", "Inter-Bold", "InterDisplay-Black"][style] + ".otf")
        )
    )


def font(s, sz, b=1):
    f = sk.Font(face(3 if any(ord(ch) > 0x3000 for ch in s) else b), sz)
    f.setSubpixel(True)
    f.setHinting(sk.FontHinting.kNone)
    return f


class Paint:
    def __init__(self, width=1080):
        self.width = width
        self.s = sk.Surface(width, width * 16 // 9)
        self.c = self.s.getCanvas()

    def begin(self, t):
        self.t = t
        c = self.c
        c.clear(color(K))
        c.save()
        c.scale(self.width / 1080, self.width / 1080)

    def finish(self):
        self.c.restore()
        return self.s.makeImageSnapshot().toarray(colorType=sk.kBGRA_8888_ColorType)

    def layer(self, x, y, k=1, rot=0):
        self.c.save()
        self.c.translate(float(x), float(y))
        self.c.rotate(float(rot))
        self.c.scale(k, k)

    def end(self):
        self.c.restore()

    def rect(self, x, y, w, h, col, a=1, r=0, sw=0, blur=0):
        self.c.drawRoundRect(sk.Rect.MakeXYWH(x, y, w, h), r, r, pen(col, a, sw, blur))

    def dot(self, x, y, r, col, a=1, w=0, blur=0):
        self.c.drawCircle(x, y, max(0.01, r), pen(col, a, w, blur))

    def line(self, x, y, X, Z, col=W, w=4, a=1, blur=0):
        self.c.drawLine(x, y, X, Z, pen(col, a, w, blur))

    def pic(self, name, x, y, k, al=1):
        if al <= 0:
            return
        im = img(name) if isinstance(name, str) else name
        self.c.drawImageRect(
            im,
            sk.Rect.MakeXYWH(x, y, im.width() * k, im.height() * k),
            sk.SamplingOptions(sk.FilterMode.kLinear),
            pen(W, al),
        )

    def text(self, s, x, y, sz, col=W, b=1, a=1, mx=960, sh=True):
        if a <= 0 or sz < 1 or not s:
            return
        f = font(s, sz, b)
        w = f.measureText(s)
        k = min(1, mx / max(w, 1))
        self.layer(x, y, k)
        v = sz * (0.38 if all(ord(ch) < 0x3000 for ch in s) else 0.36)
        if sh:
            self.c.drawString(
                s,
                -w / 2,
                v + sz * 0.05,
                f,
                pen(0x000913, a * 0.73, sz * 0.062, sz * 0.067),
            )
            self.c.drawString(s, -w / 2, v, f, pen(0x021328, a * 0.48, sz * 0.046))
        self.c.drawString(s, -w / 2, v, f, pen(col, a))
        self.end()

    def pop(self, d, x, y, k=1, rot=0):
        v = spring(max(0.001, d))
        self.layer(x, y + (1 - v) * 54, k * v, rot + (1 - v) * -9)

    def tag(self, d, s, x, y, sz=72, col=W, mx=900, k=1):
        if d <= 0:
            return
        self.pop(d, x, y + 4 * sin(self.t * 3), k)
        self.text(s, 0, 0, sz, col, 2, cl(d * 12), mx)
        self.end()

    def outline(self, pts, col, a, w=4, fill=0.15, blur=9):
        if a <= 0:
            return
        p = sk.Path()
        p.addPoly(list(map(tuple, pts.tolist())), True)
        if fill:
            self.c.drawPath(p, pen(col, a * fill))
        if blur:
            self.c.drawPath(p, pen(col, a * 0.87, w * 2.8, blur))
        self.c.drawPath(p, pen(col, a, w))

    def arrow(self, x, y, X, Z, prog=1, col=Y, bend=0, w=9):
        if prog <= 0:
            return
        u = np.linspace(0, cl(prog), 40)[:, None]
        pts = (1 - u) * [x, y] + u * [X, Z] + 4 * (1 - u) * u * [0, bend]
        p = sk.Path()
        p.addPoly(list(map(tuple, pts.tolist())), False)
        x, y = pts[-1]
        v = math.atan2(y - pts[-2, 1], x - pts[-2, 0])
        r = w * 3 * min(prog * 5, 1)
        for ang in [-0.58, 0.58]:
            p.moveTo(x, y)
            p.lineTo(x - r * cos(v + ang), y - r * sin(v + ang))
        self.c.drawPath(p, pen(K, 0.65, w * 1.55, 4))
        self.c.drawPath(p, pen(col, 1, w))

    def vignette(self):
        p = sk.Paint()
        p.setShader(
            sk.GradientShader.MakeRadial(
                (540, 874),
                1160,
                [color(K, 0), color(K, 0.08), color(0x010813, 0.62)],
                [0, 0.5, 1],
            )
        )
        self.c.drawRect(sk.Rect.MakeWH(1080, 1920), p)

    def cap(self, pages):
        t = self.t + 0.025
        g = next((g for g in reversed(pages) if g[0][0] <= t), None)
        if not g:
            return
        words = [w for s, w in g]
        sep = "" if self.zh else " "
        sz = 64 if self.zh else 57
        wid = [font(w, sz, 1).measureText(w) for w in words]
        gap = 0 if self.zh else 14
        total = sum(wid) + gap * (len(wid) - 1)
        u = -total / 2
        self.layer(540, 1368, min(1, 842 / total))
        for (s, w), wd in zip(g, wid):
            if s <= t:
                v = spring((t - s + 0.022) * 2)
                self.layer(u + wd / 2, (1 - v) * 11, 0.85 + 0.15 * v)
                self.text(w, 0, 0, sz, W, 1, cl((t - s + 0.026) * 23))
                self.end()
            u += wd + gap
        self.end()

    def flag(self, x, y, us, k=1):
        self.layer(x, y, k)
        self.dot(0, 8, 61, K, 0.6, 0, 8)
        self.dot(0, 0, 63, W)
        self.c.save()
        self.c.clipRRect(
            sk.RRect.MakeRectXY(sk.Rect.MakeXYWH(-56, -56, 112, 112), 56, 56), True
        )
        if us:
            for i in range(0, 13, 2):
                self.rect(-57, -56 + i * 112 / 13, 114, 112 / 13, 0xD2243F)
            self.rect(-57, -57, 62, 60, 0x163E8A)
            for i in range(5):
                for j in range(5):
                    self.dot(-50 + 11 * j + 5 * (i % 2), -48 + i * 11, 2.5, W)
        else:
            self.rect(-57, -19, 114, 39, 0x1455BA)
            self.rect(-57, 19, 114, 39, 0xE73541)
        self.c.restore()
        self.dot(-9, -12, 43, W, 0.11)
        self.end()
