#!/usr/bin/env python3
"""
How Is It Built? — advanced cinematic low-poly 3D explainer renderer (V2).

Self-contained: PIL + numpy + ffmpeg. Contains its own tiny software 3D
polygon renderer (orbit camera, painter's algorithm, flat shading) — no
3D engine, no external assets, no copyrighted material. All geometry,
music and narration text are generated/original in this file.

Usage:
  python render.py --topic statue-of-liberty --out out.mp4 --lang en
  python render.py --topic statue-of-liberty --out out.mp4 --lang hi

Voice: uses edge-tts if installed (the GitHub workflow installs it).
If edge-tts is unavailable, falls back to a clearly-labelled generated
melody placeholder so the render never fails. Music is an original
generated chord bed, mixed quieter than the voice.
"""
import argparse, math, os, shutil, subprocess, sys, tempfile, textwrap
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageEnhance, ImageFilter

# ---------------------------------------------------------------- fonts
FONT_CANDIDATES = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
]
def font(size):
    for p in FONT_CANDIDATES:
        if os.path.exists(p):
            return ImageFont.truetype(p, int(size))
    return ImageFont.load_default()

# ---------------------------------------------------------------- colours
def C(hexs):
    hexs = hexs.lstrip("#")
    return tuple(int(hexs[i:i+2], 16) for i in (0, 2, 4))
def lerp_c(a, b, t):
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))
def shade(col, f):
    return tuple(max(0, min(255, int(v * f))) for v in col)

COPPER   = C("b87333")
COPPER_D = C("96592a")
PATINA   = C("63a88f")
PATINA_D = C("4d8a72")
STONE    = C("cfc4ae")
STONE_D  = C("b3a68d")
WOOD     = C("b07a45")
WOOD_D   = C("8a5a30")
IRON     = C("e07b24")
STEEL    = C("5a6672")
GRASS    = C("7fae56")
SAND     = C("b8a284")
BRONZE   = C("8a5a34")
BRONZE_D = C("6f4525")
CONCRETE = C("c9c9c4")
CONCRETE_D = C("a9a9a2")

# ---------------------------------------------------------------- 3D core
# A face is (list_of_3d_points, colour). A line is (p1, p2, colour, width).
class Scene:
    def __init__(self):
        self.faces = []
        self.lines = []
    def face(self, pts, col, bias=0.0):
        self.faces.append(([tuple(map(float, p)) for p in pts], col, bias))
    def line(self, a, b, col, w=6):
        self.lines.append((tuple(map(float, a)), tuple(map(float, b)), col, w))

def box(sc, cx, cy, cz, sx, sy, sz, col, top_col=None):
    x0, x1 = cx - sx/2, cx + sx/2
    y0, y1 = cy - sy/2, cy + sy/2
    z0, z1 = cz - sz/2, cz + sz/2
    v = [(x0,y0,z0),(x1,y0,z0),(x1,y1,z0),(x0,y1,z0),
         (x0,y0,z1),(x1,y0,z1),(x1,y1,z1),(x0,y1,z1)]
    for idx in [(0,1,2,3),(4,7,6,5),(0,4,5,1),(1,5,6,2),(2,6,7,3),(3,7,4,0)]:
        c = top_col if (top_col and idx == (2,6,7,3)) else col
        sc.face([v[i] for i in idx], c)

def frustum(sc, cx, cy, cz, r_bot, r_top, h, seg, col, col2=None,
            explode=0.0, reveal=1.0, rings=5, phase=0.0):
    """Tapered segmented tube (robe / tower body)."""
    for ri in range(rings):
        t0, t1 = ri / rings, (ri + 1) / rings
        if t0 > reveal:
            break
        y0, y1 = cy + h * t0, cy + h * min(t1, reveal)
        ra = r_bot + (r_top - r_bot) * t0
        rb = r_bot + (r_top - r_bot) * min(t1, reveal)
        for s in range(seg):
            a0 = phase + 2 * math.pi * s / seg
            a1 = phase + 2 * math.pi * (s + 1) / seg
            am = (a0 + a1) / 2
            ox = math.cos(am) * explode * (1.2 + 0.5 * math.sin(s * 2.7 + ri))
            oz = math.sin(am) * explode * (1.2 + 0.5 * math.cos(s * 1.9 + ri))
            oy = explode * 0.55 * math.sin(s * 1.3 + ri * 2.1)
            pts = [(cx + ra*math.cos(a0)+ox, y0+oy, cz + ra*math.sin(a0)+oz),
                   (cx + ra*math.cos(a1)+ox, y0+oy, cz + ra*math.sin(a1)+oz),
                   (cx + rb*math.cos(a1)+ox, y1+oy, cz + rb*math.sin(a1)+oz),
                   (cx + rb*math.cos(a0)+ox, y1+oy, cz + rb*math.sin(a0)+oz)]
            c = col2 if (col2 and (s + ri) % 2 == 0) else col
            sc.face(pts, c)

def cone(sc, cx, cy, cz, r, h, seg, col, tilt=(0.0, 0.0)):
    tip = (cx + tilt[0], cy + h, cz + tilt[1])
    for s in range(seg):
        a0 = 2 * math.pi * s / seg
        a1 = 2 * math.pi * (s + 1) / seg
        sc.face([(cx + r*math.cos(a0), cy, cz + r*math.sin(a0)),
                 (cx + r*math.cos(a1), cy, cz + r*math.sin(a1)), tip], col)

def sphere(sc, cx, cy, cz, r, col, seg=8, rings=5):
    for ri in range(rings):
        p0 = -math.pi/2 + math.pi * ri / rings
        p1 = -math.pi/2 + math.pi * (ri + 1) / rings
        for s in range(seg):
            a0 = 2 * math.pi * s / seg
            a1 = 2 * math.pi * (s + 1) / seg
            def pt(p, a):
                return (cx + r*math.cos(p)*math.cos(a), cy + r*math.sin(p),
                        cz + r*math.cos(p)*math.sin(a))
            sc.face([pt(p0,a0), pt(p0,a1), pt(p1,a1), pt(p1,a0)], col)

def beam(sc, a, b, col, w=7):
    sc.line(a, b, col, w)

def disc(sc, cx, cy, cz, r, col, seg=14, squash=1.0, bias=6.0):
    c = (cx, cy, cz)
    for s in range(seg):
        a0 = 2 * math.pi * s / seg
        a1 = 2 * math.pi * (s + 1) / seg
        sc.face([c, (cx + r*math.cos(a0), cy, cz + r*squash*math.sin(a0)),
                 (cx + r*math.cos(a1), cy, cz + r*squash*math.sin(a1))], col, bias=bias)

def render_scene(img, sc, azim, elev, dist, target_y, fov_scale):
    """Orbit camera + painter's algorithm + flat shading."""
    W, H = img.size
    ca, sa = math.cos(azim), math.sin(azim)
    ce, se = math.cos(elev), math.sin(elev)
    cam = (dist * ce * sa, target_y + dist * se, dist * ce * ca)
    # camera basis: forward = target - cam
    fwd = np.array([-cam[0], target_y - cam[1], -cam[2]], float)
    fwd /= np.linalg.norm(fwd)
    right = np.cross(fwd, [0, 1, 0]); right /= np.linalg.norm(right)
    up = np.cross(right, fwd)
    camv = np.array(cam, float)
    light = np.array([0.45, 0.85, 0.35]); light /= np.linalg.norm(light)
    focal = fov_scale * H
    def project(p):
        d = np.array(p, float) - camv
        z = float(np.dot(d, fwd))
        if z < 0.5:
            return None
        x = W/2 + focal * float(np.dot(d, right)) / z
        y = H/2 - focal * float(np.dot(d, up)) / z
        return (x, y, z)
    draw = ImageDraw.Draw(img)
    items = []
    for pts, col, bias in sc.faces:
        proj = [project(p) for p in pts]
        if any(p is None for p in proj):
            continue
        depth = sum(p[2] for p in proj) / len(proj) + bias
        # flat shading from face normal
        p0, p1, p2 = (np.array(pts[0]), np.array(pts[1]), np.array(pts[2]))
        n = np.cross(p1 - p0, p2 - p0)
        ln = np.linalg.norm(n)
        f = 0.78
        if ln > 1e-9:
            nd = n / ln
            f = 0.55 + 0.62 * abs(float(np.dot(nd, light))) + 0.16 * max(0.0, float(nd[1]))
        c2 = shade(col, f)
        fog = max(0.0, min(0.38, (depth - 17.0) / 55.0))  # aerial depth
        c2 = lerp_c(c2, C("bcd3e2"), fog)
        items.append((depth, [(p[0], p[1]) for p in proj], c2))
    items.sort(key=lambda it: -it[0])
    for _, poly, col in items:
        draw.polygon(poly, fill=col, outline=shade(col, 0.72))
    line_items = []
    for a, b, col, w in sc.lines:
        pa, pb = project(a), project(b)
        if pa is None or pb is None:
            continue
        line_items.append(((pa[2]+pb[2])/2, pa, pb, col, w))
    line_items.sort(key=lambda it: -it[0])
    for depth, pa, pb, col, w in line_items:
        width = max(1, int(w * focal / depth / 55))
        draw.line([pa[:2], pb[:2]], fill=col, width=width)

def sky_sea(img, sea=True, ground_col=None):
    """Cinematic gradient sky, sun glow, clouds, distant skyline/hills."""
    W, H = img.size
    draw = ImageDraw.Draw(img, "RGBA")
    top, horizon = C("3f7fbf"), C("ffd9a0")
    horizon_y = int(H * 0.42)
    for i in range(48):
        t = i / 48
        col = lerp_c(top, horizon, t ** 1.6)
        draw.rectangle([0, int(horizon_y*i/48), W, int(horizon_y*(i+1)/48)+1], fill=col)
    # sun + glow (top right, clear of title centre)
    sx, sy = int(W*0.84), int(H*0.16)
    for r, a in [(150,28),(105,42),(68,70)]:
        draw.ellipse([sx-r, sy-r, sx+r, sy+r], fill=(255,214,140,a))
    draw.ellipse([sx-38, sy-38, sx+38, sy+38], fill=(255,236,180,255))
    # clouds
    for cx, cy, sc_ in [(0.16,0.13,1.0),(0.38,0.24,0.7),(0.68,0.10,0.85),(0.90,0.30,0.6)]:
        x, y, u = W*cx, H*cy, W*0.055*sc_
        for dx, dy, r in [(-1.4,0.25,0.75),(-0.5,-0.25,1.0),(0.5,-0.15,0.9),(1.4,0.25,0.7)]:
            draw.ellipse([x+dx*u-r*u, y+dy*u-r*u*0.55, x+dx*u+r*u, y+dy*u+r*u*0.55], fill=(255,255,255,205))
    # distant skyline silhouette
    rng = np.random.default_rng(42)
    x = -20
    while x < W:
        bw = rng.uniform(W*0.045, W*0.09); bh = rng.uniform(H*0.035, H*0.105)
        draw.rectangle([x, horizon_y-bh, x+bw, horizon_y], fill=(86,116,140,150))
        x += bw + rng.uniform(4, 18)
    if sea:
        sea_cols = [C("7fb2d9"), C("5f9ac8"), C("4783b4"), C("346f9e"), C("265c88")]
        sea_bot = int(H * 0.72)
        for i, col in enumerate(sea_cols):
            y0 = horizon_y + (sea_bot-horizon_y)*i//len(sea_cols)
            y1 = horizon_y + (sea_bot-horizon_y)*(i+1)//len(sea_cols)+1
            draw.rectangle([0, y0, W, y1], fill=col)
        for i in range(46):  # sparkle
            xx = (i*173) % W; yy = horizon_y + (i*97) % max(1,(sea_bot-horizon_y))
            draw.line([xx, yy, xx+26, yy], fill=(255,255,255,110), width=3)
        draw.rectangle([0, sea_bot, W, H], fill=ground_col or GRASS)
    else:
        draw.rectangle([0, horizon_y, W, H], fill=ground_col or C("c9b99a"))

def post_fx(img, t):
    """Cinematic grade: saturation/contrast, soft bloom, vignette."""
    img = ImageEnhance.Color(img).enhance(1.22)
    img = ImageEnhance.Contrast(img).enhance(1.10)
    img = ImageEnhance.Brightness(img).enhance(1.03)
    bloom = img.filter(ImageFilter.GaussianBlur(14))
    img = Image.blend(img, bloom, 0.16)
    W, H = img.size
    vig = Image.new("L", (W//4, H//4), 0)
    d = ImageDraw.Draw(vig)
    d.ellipse([-W//8, -H//10, W//4+W//8, H//4+H//10], fill=255)
    vig = vig.resize((W,H)).filter(ImageFilter.GaussianBlur(90))
    dark = ImageEnhance.Brightness(img).enhance(0.62)
    return Image.composite(img, dark, vig)

# ------------------------------------------------------- advanced props
def worker(sc, x, y, z, s=1.0, t=0.0, vest=C("f39c12"), pose=0):
    """Animated construction worker: hard hat, hi-vis vest, swinging arms."""
    bob = 0.05*s*abs(math.sin(t*4 + x*2))
    skin, pants = C("c98a5e"), C("2e4053")
    swing = math.sin(t*4 + x*2) * 0.28*s
    for sx in (-1,1):  # legs walking
        beam(sc, (x+sx*0.16*s, y+0.78*s+bob, z), (x+sx*0.20*s + (swing if sx>0 else -swing), y, z), pants, 13)
        box(sc, x+sx*0.20*s + (swing if sx>0 else -swing), y+0.05*s, z+0.10*s, 0.24*s,0.10*s,0.42*s, C("1b2631"))
    box(sc, x, y+1.12*s+bob, z, 0.62*s, 0.72*s, 0.36*s, vest, top_col=shade(vest,1.12))
    box(sc, x, y+1.12*s+bob, z+0.20*s, 0.64*s, 0.13*s, 0.05*s, C("f9e79f"))  # reflective stripe
    for sx in (-1,1):  # arms: pose 1 = pointing up at structure
        sh = (x+sx*0.36*s, y+1.38*s+bob, z)
        if pose == 1 and sx > 0:
            ha = (x+0.95*s, y+1.95*s+bob, z+0.15*s)
        elif pose == 2:
            ha = (x+sx*0.55*s, y+0.95*s+bob, z+0.45*s)  # carrying
        else:
            ha = (x+sx*0.52*s - (swing if sx>0 else -swing), y+0.82*s+bob, z)
        beam(sc, sh, ha, vest, 12)
        sphere(sc, ha[0], ha[1], ha[2], 0.11*s, skin, seg=6, rings=4)
    sphere(sc, x, y+1.72*s+bob, z, 0.27*s, skin, seg=9, rings=6)
    frustum(sc, x, y+1.86*s+bob, z, 0.34*s, 0.26*s, 0.20*s, 10, C("f7dc2a"), C("e8c51a"), rings=1)
    disc(sc, x, y+1.86*s+bob, z, 0.40*s, C("f7dc2a"), seg=12, bias=0)

def crew(sc, t, y=0.0, z=4.6, xs=(-4.2,-1.4,1.6,4.3)):
    for i, x in enumerate(xs):
        worker(sc, x, y, z + (0.5 if i%2 else 0), 0.92, t + i*0.7,
               vest=[C("f39c12"),C("e74c3c"),C("27ae60"),C("f39c12")][i%4], pose=i%3)

def tree(sc, x, y, z, s=1.0):
    beam(sc, (x,y,z),(x,y+0.9*s,z), WOOD_D, 10)
    sphere(sc, x, y+1.45*s, z, 0.72*s, C("3e8e4f"), seg=9, rings=6)
    sphere(sc, x+0.45*s, y+1.15*s, z+0.2*s, 0.48*s, C("55a868"), seg=8, rings=5)

def crane(sc, x, y, z, h=9.0, t=0.0, load=True):
    for dx in (-0.35,0.35):
        beam(sc,(x+dx,y,z),(x+dx,y+h,z), IRON, 8)
    for i in range(9):
        yy=y+i*h/9
        beam(sc,(x-0.35,yy,z),(x+0.35,yy+h/9,z), shade(IRON,0.85), 5)
    beam(sc,(x-4.6,y+h,z),(x+1.8,y+h,z), IRON, 8)
    beam(sc,(x,y+h+1.0,z),(x-4.6,y+h,z), STEEL, 4)
    beam(sc,(x,y+h+1.0,z),(x+1.8,y+h,z), STEEL, 4)
    box(sc,x+1.5,y+h-0.45,z,0.9,0.9,0.9,CONCRETE_D)
    if load:
        lx = x-3.2 + 0.35*math.sin(t*0.9); ly = y+h-2.6+0.2*math.sin(t*1.3)
        beam(sc,(x-3.2,y+h,z),(lx,ly+0.5,z), STEEL, 4)
        box(sc,lx,ly,z,1.7,0.55,1.1, C("aed6f1"), top_col=C("d6eaf8"))

def truck(sc, x, y, z, col=C("e67e22"), load_col=SAND):
    box(sc,x,y+0.75,z,3.0,1.0,1.5, shade(col,0.85))
    box(sc,x,y+1.32,z,2.7,0.35,1.3, load_col)
    box(sc,x+2.05,y+0.85,z,1.1,1.25,1.45, col, top_col=shade(col,1.1))
    box(sc,x+2.35,y+1.12,z+0.74,0.62,0.55,0.06, C("aed6f1"))
    for wx in (-1.0,0.9,2.0):
        sphere(sc,x+wx,y+0.34,z+0.78,0.34,C("1b2631"),seg=9,rings=5)
        sphere(sc,x+wx,y+0.34,z-0.78,0.34,C("1b2631"),seg=9,rings=5)

def car(sc, x, y, z, col):
    box(sc,x,y+0.32,z,1.55,0.42,0.78,col,top_col=shade(col,1.12))
    box(sc,x-0.08,y+0.68,z,0.85,0.38,0.70,C("aed6f1"))
    for wx in (-0.52,0.52):
        sphere(sc,x+wx,y+0.18,z+0.40,0.18,C("1b2631"),seg=8,rings=4)

def particles(sc, t, n=34, cy=3.0, spread=5.0, cols=None):
    cols = cols or [C("ffd75e"),C("ffffff"),C("f5a623")]
    rng = np.random.default_rng(99)
    for i in range(n):
        a = rng.uniform(0,2*math.pi)+t*rng.uniform(0.2,0.7)
        r = spread*rng.uniform(0.35,1.05)
        py = cy+rng.uniform(-2.4,3.0)+0.35*math.sin(t*2.4+i*1.3)
        s = rng.uniform(0.07,0.20)
        box(sc, r*math.cos(a), py, r*math.sin(a)*0.65, s,s,s, cols[i%len(cols)])

def hologram_ring(sc, x, y, z, r, t, col=C("35d3f4")):
    for i in range(28):
        a0=i*2*math.pi/28+t*0.7; a1=(i+1)*2*math.pi/28+t*0.7
        if i%2==0:
            beam(sc,(x+r*math.cos(a0),y,z+r*math.sin(a0)),(x+r*math.cos(a1),y,z+r*math.sin(a1)),col,7)
    for i in range(4):
        a=t*0.7+i*math.pi/2
        cone(sc,x+r*math.cos(a),y,z+r*math.sin(a),0.20,0.55,6,col)

def skyline(sc, z=-8.5):
    rng=np.random.default_rng(21)
    for i in range(15):
        bx=-12+i*1.7+rng.uniform(-0.2,0.2); bh=rng.uniform(2.0,5.2)
        col=[C("5d7d99"),C("7492ad"),C("486a86")][i%3]
        box(sc,bx,bh/2-0.4,z-rng.uniform(0,2),1.35,bh,1.35,col)
        for wy in range(1,int(bh*1.6)):
            if (i+wy)%2==0:
                box(sc,bx-0.3,-0.1+wy*0.58,z+0.70,0.22,0.28,0.05,C("ffe9a8"))

# ---------------------------------------------------------------- statue
def statue(sc, x, y, z, s=1.0, col=COPPER, col2=None, explode=0.0, reveal=1.0):
    """Low-poly Statue of Liberty. y = base of robe. s = scale (robe ~4.6*s)."""
    col2 = col2 or shade(col, 0.88)
    e = explode * s
    # robe
    frustum(sc, x, y, z, 1.55*s, 0.78*s, 4.4*s, 10, col, col2,
            explode=e, reveal=reveal, rings=6, phase=0.31)
    if reveal < 0.98:
        return
    ty = y + 4.4*s
    # torso
    frustum(sc, x, ty, z, 0.80*s, 0.62*s, 1.15*s, 8, col, col2,
            explode=e*0.7, rings=2, phase=0.39)
    hy = ty + 1.15*s
    # head + crown
    sphere(sc, x, hy + 0.42*s, z, 0.42*s, col, seg=8, rings=5)
    frustum(sc, x, hy + 0.62*s, z, 0.46*s, 0.50*s, 0.22*s, 8, col2, col,
            rings=1, phase=0.39)
    for i in range(7):
        a = math.pi * (i / 6 - 0.5) * 1.25
        sx = x + 0.48*s*math.sin(a)
        cone(sc, sx, hy + 0.78*s, z, 0.09*s, 0.62*s, 5, col,
             tilt=(0.55*s*math.sin(a), 0.0))
    # raised right arm + torch (viewer left when facing camera)
    sh = (x - 0.62*s, hy - 0.15*s, z)
    el = (x - 1.05*s, hy + 0.55*s, z)
    hand = (x - 1.12*s, hy + 1.45*s, z)
    beam(sc, sh, el, col, 16)
    beam(sc, el, hand, col, 14)
    sphere(sc, hand[0], hand[1], hand[2], 0.17*s, col, seg=6, rings=4)
    beam(sc, hand, (hand[0], hand[1] + 0.42*s, hand[2]), C("6b4a2a"), 8)
    cone(sc, hand[0], hand[1] + 0.40*s, hand[2], 0.20*s, 0.52*s, 7, C("f5a623"))
    cone(sc, hand[0], hand[1] + 0.46*s, hand[2], 0.11*s, 0.36*s, 7, C("ffd75e"))
    # left arm + tablet
    sh2 = (x + 0.62*s, hy - 0.15*s, z)
    el2 = (x + 1.02*s, hy - 0.75*s, z + 0.15*s)
    beam(sc, sh2, el2, col, 15)
    box(sc, x + 1.12*s, hy - 0.55*s, z + 0.28*s, 0.62*s, 0.85*s, 0.14*s, col2)

def pedestal(sc, x, y, z, s=1.0, build=1.0):
    """Stacked stone pedestal; build 0..1 raises layers one by one."""
    layers = [(4.6, 0.55), (4.0, 0.5), (3.5, 1.5), (3.9, 0.45), (3.3, 0.5)]
    cy = y
    total = len(layers)
    for i, (w, h) in enumerate(layers):
        lt = max(0.0, min(1.0, build * total - i))
        if lt <= 0:
            break
        drop = (1 - lt) * 2.2 * s
        box(sc, x, cy + h*s/2 + drop, z, w*s, h*s, w*s,
            STONE if i % 2 == 0 else STONE_D, top_col=shade(STONE, 1.06))
        cy += h * s
    return cy  # top y when fully built

def island(sc, r=7.5):
    disc(sc, 0, -0.55, 0, r, GRASS, seg=16, bias=9.0)
    disc(sc, 0, -0.30, 0, r*0.72, SAND, seg=12, bias=4.0)
    # island side
    frustum(sc, 0, -1.5, 0, r*0.92, r, 0.95, 16, shade(GRASS, 0.75),
            shade(GRASS, 0.68), rings=1)

def paris(sc, t):
    rng = np.random.default_rng(7)
    for i in range(16):
        bx = -11 + i * 1.45 + rng.uniform(-0.2, 0.2)
        bh = rng.uniform(1.6, 3.6)
        bz = -7.5 - rng.uniform(0, 2.5)
        col = [C("d8cdb8"), C("cbbfa8"),
               C("e2d8c4"), C("bfb096")][i % 4]
        box(sc, bx, bh/2 - 0.4, bz, 1.25, bh, 1.25, col)
        cone(sc, bx, bh - 0.4, bz, 0.95, 0.7, 4, C("7a6a58"))
    # little Eiffel silhouette
    ex, ez = 6.4, -8.5
    for sx in (-1, 1):
        beam(sc, (ex + sx*1.1, -0.4, ez), (ex + sx*0.18, 3.4, ez), STEEL, 7)
    beam(sc, (ex, 3.4, ez), (ex, 4.6, ez), STEEL, 6)
    for yy, ww in [(0.7, 0.85), (1.8, 0.55), (2.8, 0.32)]:
        beam(sc, (ex - ww, yy, ez), (ex + ww, yy, ez), STEEL, 5)

def skeleton(sc, x, y, z, s=1.0, bars=1.0, t=0.0):
    """Eiffel-style iron pylon with radial springy bars."""
    h = 6.4 * s
    w_bot, w_top = 1.05*s, 0.42*s
    corners = [(-1,-1),(1,-1),(1,1),(-1,1)]
    def pt(c, tt):
        w = w_bot + (w_top - w_bot) * tt
        return (x + c[0]*w, y + h*tt, z + c[1]*w)
    levels = 7
    for li in range(levels + 1):
        tt = li / levels
        for ci in range(4):
            beam(sc, pt(corners[ci], tt), pt(corners[(ci+1) % 4], tt), IRON, 8)
        if li < levels:
            tt2 = (li + 1) / levels
            for ci in range(4):
                beam(sc, pt(corners[ci], tt), pt(corners[ci], tt2), IRON, 9)
                beam(sc, pt(corners[ci], tt), pt(corners[(ci+1) % 4], tt2),
                     shade(IRON, 0.85), 5)
    if bars > 0:
        for li in range(1, levels + 1):
            tt = li / levels
            cy = y + h * tt
            w = w_bot + (w_top - w_bot) * tt
            for k in range(8):
                a = k * math.pi / 4 + 0.39
                wob = 0.10 * math.sin(t * 5 + li * 1.7 + k) * bars
                L = (1.5 - tt * 0.55) * s * bars
                a_pt = (x + w*math.cos(a), cy, z + w*math.sin(a))
                b_pt = (x + (w+L)*math.cos(a), cy + 0.18*s + wob,
                        z + (w+L)*math.sin(a))
                beam(sc, a_pt, b_pt, STEEL, 5)

def crates_grid(sc, count, cols=7, x0=-3.3, y0=-0.3, z0=1.5, size=0.92):
    n = 0
    rows = math.ceil(count / cols)
    for r in range(rows):
        for cix in range(cols):
            if n >= count:
                return
            cx = x0 + cix * (size + 0.14)
            cz = z0 - r * (size + 0.14)
            col = WOOD if (r + cix) % 2 == 0 else shade(WOOD, 1.1)
            box(sc, cx, y0 + size/2, cz, size, size, size, col,
                top_col=shade(WOOD, 1.18))
            n += 1

def ship(sc, x, y, z, s=1.0, bob=0.0):
    y = y + bob
    # hull (tapered prism)
    L, Wd, Hh = 5.6*s, 1.7*s, 1.15*s
    bow = (x + L/2 + 0.9*s, y + Hh*0.75, z)
    stern_t = (x - L/2, y + Hh, z)
    pts_top = [(x-L/2, y+Hh, z-Wd/2), (x+L/2, y+Hh, z-Wd/2),
               (x+L/2, y+Hh, z+Wd/2), (x-L/2, y+Hh, z+Wd/2)]
    pts_bot = [(x-L/2+0.5*s, y, z-Wd*0.32), (x+L/2-0.3*s, y, z-Wd*0.32),
               (x+L/2-0.3*s, y, z+Wd*0.32), (x-L/2+0.5*s, y, z+Wd*0.32)]
    hull = C("7a4a2b")
    for i in range(4):
        j = (i + 1) % 4
        sc.face([pts_top[i], pts_top[j], pts_bot[j], pts_bot[i]], hull)
    sc.face(pts_top, shade(WOOD, 1.15))
    sc.face([pts_top[1], bow, pts_bot[1]], hull)
    sc.face([bow, pts_top[2], pts_bot[2]], hull)
    beam(sc, bow, (bow[0] + 1.1*s, bow[1] + 0.55*s, z), WOOD_D, 7)  # bowsprit
    # crates on deck
    for i in range(4):
        box(sc, x - 1.9*s + i*0.95*s, y + Hh + 0.34*s, z, 0.8*s, 0.68*s, 0.8*s,
            WOOD, top_col=shade(WOOD, 1.18))
    # masts + sails
    for mi, mx in enumerate([x - 1.6*s, x + 0.1*s, x + 1.7*s]):
        mh = (4.6 - abs(mi - 1) * 0.7) * s
        beam(sc, (mx, y + Hh, z), (mx, y + Hh + mh, z), WOOD_D, 8)
        for si in range(3):
            sy = y + Hh + mh * (0.28 + si * 0.26)
            sw = (1.55 - si * 0.32) * s
            sh_h = mh * 0.22
            sc.face([(mx - sw/2, sy, z), (mx + sw/2, sy, z),
                     (mx + sw*0.36, sy + sh_h, z), (mx - sw*0.36, sy + sh_h, z)],
                    C("f4efe2"))
            beam(sc, (mx - sw/2, sy + sh_h, z), (mx + sw/2, sy + sh_h, z),
                 WOOD_D, 5)
    # flag
    fx = x + 0.1*s
    sc.face([(fx, y + Hh + 4.6*s, z), (fx + 0.85*s, y + Hh + 4.42*s, z),
             (fx, y + Hh + 4.22*s, z)], C("c0392b"))

def flying_pieces(sc, t, n=26, col=COPPER, spread=3.4, cy=3.2):
    rng = np.random.default_rng(11)
    for i in range(n):
        a = rng.uniform(0, 2*math.pi) + t * rng.uniform(0.15, 0.4)
        r = spread * rng.uniform(0.45, 1.15)
        px, pz = r*math.cos(a), r*math.sin(a)*0.7
        py = cy + rng.uniform(-2.2, 2.6) + 0.25*math.sin(t*2 + i)
        s = rng.uniform(0.22, 0.5)
        box(sc, px, py, pz, s, s*0.7, s, col if i % 3 else shade(col, 1.15))

# ------------------------------------------------------- Statue of Unity
def unity_figure(sc, x, y, z, s=1.0, clad=1.0, frame=False, gallery=False):
    """Low-poly man in dhoti/kurta, arms at sides. y=feet. Height ~8.6*s.
    clad 0..1: bronze panels cover the body bottom-to-top over grey frame."""
    grey, grey2 = STEEL, shade(STEEL, 0.82)
    def body_col(t):  # t = height fraction of that part
        return BRONZE if t <= clad else grey
    def body_col2(t):
        return BRONZE_D if t <= clad else grey2
    # dhoti / legs: wide tapered frustum in rings so cladding rises
    rings = 6
    for ri in range(rings):
        t0 = ri / rings * 0.42
        frustum(sc, x, y + 3.6*s*ri/rings, z,
                (1.45 - 0.55*ri/rings)*s, (1.45 - 0.55*(ri+1)/rings)*s,
                3.6*s/rings, 10, body_col(t0), body_col2(t0), rings=1, phase=0.31)
    # feet
    for sx in (-1, 1):
        box(sc, x + sx*0.55*s, y + 0.14*s, z + 0.55*s, 0.55*s, 0.28*s, 1.1*s,
            body_col(0))
    # kurta torso
    for ri in range(4):
        t0 = 0.42 + ri / 4 * 0.30
        frustum(sc, x, y + (3.6 + 2.6*ri/4)*s, z,
                (0.98 - 0.16*ri/4)*s, (0.98 - 0.16*(ri+1)/4)*s,
                2.6*s/4, 10, body_col(t0), body_col2(t0), rings=1, phase=0.31)
    # shawl sash diagonal (bronze darker band across chest, when clad)
    if clad > 0.72:
        beam(sc, (x - 0.75*s, y + 6.0*s, z + 0.72*s),
             (x + 0.75*s, y + 5.0*s, z + 0.72*s), BRONZE_D, 22)
    # arms at sides: shoulder -> elbow -> hand
    for sx in (-1, 1):
        sh = (x + sx*0.92*s, y + 6.05*s, z)
        el = (x + sx*1.28*s, y + 4.7*s, z + 0.08*s)
        ha = (x + sx*1.38*s, y + 3.45*s, z + 0.18*s)
        beam(sc, sh, el, body_col(0.68), 24)
        beam(sc, el, ha, body_col(0.52), 20)
        sphere(sc, ha[0], ha[1], ha[2], 0.24*s, body_col(0.45), seg=6, rings=4)
    # head (bald) + ears
    hy = y + 6.2*s
    if clad > 0.80:
        sphere(sc, x, hy + 0.62*s, z, 0.58*s, BRONZE, seg=9, rings=6)
        for sx in (-1, 1):
            sphere(sc, x + sx*0.58*s, hy + 0.55*s, z, 0.16*s, BRONZE_D, seg=5, rings=3)
    else:
        sphere(sc, x, hy + 0.62*s, z, 0.58*s, grey, seg=8, rings=5)
    if frame:  # steel lattice lines over the grey body
        for li in range(9):
            yy = y + 0.4*s + li * 0.85*s
            w = (1.5 - li * 0.075) * s
            for k in range(8):
                a0 = k * math.pi / 4 + 0.39
                a1 = (k + 1) * math.pi / 4 + 0.39
                beam(sc, (x + w*math.cos(a0), yy, z + w*math.sin(a0)),
                     (x + w*0.94*math.cos(a1), yy + 0.85*s, z + w*0.94*math.sin(a1)),
                     IRON, 5)
            beam(sc, (x - w, yy, z + w*0.72), (x + w, yy, z + w*0.72), IRON, 5)
    if gallery:  # chest-level viewing gallery ring + glass band
        gy = y + 5.45*s
        frustum(sc, x, gy, z, 1.55*s, 1.55*s, 0.16*s, 12, STONE, STONE_D, rings=1)
        frustum(sc, x, gy + 0.16*s, z, 1.42*s, 1.42*s, 0.42*s, 12,
                C("9fd4e8"), C("7fb8d4"), rings=1)
        frustum(sc, x, gy + 0.58*s, z, 1.55*s, 1.55*s, 0.14*s, 12, STONE, STONE_D, rings=1)

def unity_base(sc, x, y, z, s=1.0, build=1.0):
    """Star-shaped base + pedestal layers."""
    # star base: two rotated square slabs
    for i, (w, h) in enumerate([(7.2, 0.5), (6.2, 0.5)]):
        lt = max(0.0, min(1.0, build * 4 - i))
        if lt <= 0:
            return y
        box(sc, x, y + h*s/2 + (1-lt)*1.8*s, z, w*s, h*s, w*s,
            STONE if i == 0 else STONE_D, top_col=shade(STONE, 1.06))
        y += h * s
    layers = [(4.4, 0.7), (3.8, 0.9), (3.3, 0.6)]
    for i, (w, h) in enumerate(layers):
        lt = max(0.0, min(1.0, build * 5 - 2 - i))
        if lt <= 0:
            break
        box(sc, x, y + h*s/2 + (1-lt)*1.8*s, z, w*s, h*s, w*s,
            CONCRETE if i % 2 == 0 else CONCRETE_D, top_col=shade(CONCRETE, 1.05))
        y += h * s
    return y

def core_towers(sc, x, y, z, s=1.0, rise=1.0):
    """Two RCC core towers rising side by side."""
    for sx in (-1, 1):
        h = 7.6 * s * ease(rise)
        if h < 0.2:
            continue
        box(sc, x + sx*0.72*s, y + h/2, z, 1.05*s, h, 1.05*s,
            CONCRETE, top_col=shade(CONCRETE, 1.07))
        for li in range(1, 8):  # floor lines
            yy = y + li * 0.95 * s
            if yy > y + h:
                break
            beam(sc, (x + sx*0.72*s - 0.55*s, yy, z + 0.55*s),
                 (x + sx*0.72*s + 0.55*s, yy, z + 0.55*s), CONCRETE_D, 6)
    # crane
    cx = x + 3.4*s
    beam(sc, (cx, y, z - 1.2*s), (cx, y + 8.6*s, z - 1.2*s), IRON, 9)
    beam(sc, (cx - 3.2*s, y + 8.6*s, z - 1.2*s), (cx + 1.4*s, y + 8.6*s, z - 1.2*s), IRON, 7)
    beam(sc, (cx - 2.4*s, y + 8.6*s, z - 1.2*s), (cx - 2.4*s, y + 6.4*s, z - 1.2*s), STEEL, 4)
    box(sc, cx - 2.4*s, y + 6.1*s, z - 1.2*s, 0.8*s, 0.6*s, 0.8*s, WOOD)

def riverbank(sc):
    disc(sc, 0, -0.55, 0, 11, GRASS, seg=16, bias=9.0)
    disc(sc, 0, -0.32, 1.5, 7.5, SAND, seg=14, bias=4.0)
    # hills behind
    for hx, hr, hh in [(-8.5, 3.4, 2.6), (8.8, 3.8, 3.0), (-5.5, 2.6, 1.9), (6.0, 2.4, 1.7)]:
        cone(sc, hx, -0.5, -6.5, hr, hh, 9, shade(GRASS, 0.82))

# ---------------------------------------------------------------- topics
# Steps: (pill, pill_colour, caption_en, caption_hi)
TOPICS = {
    "statue-of-liberty": {
        "title": "STATUE OF\nLIBERTY",
        "hook_en": "How do you ship a giant statue across an ocean?",
        "hook_hi": "इतनी बड़ी मूर्ति समुद्र पार कैसे गई?",
        "steps": [
            ("1 · BUILT IN PARIS", "c0392b",
             "She was built in Paris, in France.",
             "वह पेरिस, फ्रांस में बनाई गई थी।"),
            ("2 · COPPER SHEETS", "d97b29",
             "Workers hammered thin copper sheets over wooden moulds.",
             "मज़दूरों ने लकड़ी के साँचों पर ताँबे की पतली चादरें ठोंकीं।"),
            ("3 · IRON SKELETON", "e07b24",
             "Inside, Eiffel designed an iron skeleton.",
             "अंदर एफेल ने लोहे का ढाँचा बनाया।"),
            ("4 · SPRINGY BARS", "e07b24",
             "Springy bars let the skin move in the wind.",
             "लचीली छड़ों से त्वचा हवा में हिल सकती थी।"),
            ("5 · TAKEN APART", "8e44ad",
             "Then she was taken apart, piece by piece.",
             "फिर उसे टुकड़ा-टुकड़ा करके खोला गया।"),
            ("6 · 350 PIECES", "2471a3",
             "350 pieces packed into 214 crates.",
             "350 टुकड़े 214 बक्सों में पैक हुए।"),
            ("7 · ACROSS THE SEA", "1a7f8e",
             "A French ship carried her to New York.",
             "एक फ्रांसीसी जहाज़ उसे न्यूयॉर्क ले गया।"),
            ("8 · WAITING FOR THE PEDESTAL", "7a6a58",
             "They sat in pieces until the pedestal was finished.",
             "चबूतरा बनने तक टुकड़े रखे रहे।"),
            ("9 · REASSEMBLED", "2e8b6e",
             "Rebuilt in just four months.",
             "सिर्फ़ चार महीनों में फिर खड़ी हुई।"),
            ("10 · OCTOBER 1886", "63a88f",
             "Dedicated in 1886. The copper slowly turned green.",
             "1886 में उद्घाटन हुआ। ताँबा धीरे-धीरे हरा हो गया।"),
        ],
    },
    "statue-of-unity": {
        "title": "STATUE OF\nUNITY",
        "hook_en": "How do you build the world's tallest statue?",
        "hook_hi": "दुनिया की सबसे ऊँची मूर्ति कैसे बनी?",
        "counter_step": 7, "height_labels": True,
        "counter": (33, "months to build"),
        "steps": [
            ("1 · 182 METRES", "c0392b",
             "182 metres tall — twice the Statue of Liberty.",
             "182 मीटर ऊँची — स्टैच्यू ऑफ लिबर्टी से दोगुनी।"),
            ("2 · BY THE NARMADA", "1a7f8e",
             "It stands by the Narmada river in Gujarat, India.",
             "यह गुजरात में नर्मदा नदी के किनारे खड़ी है।"),
            ("3 · TWO CORE TOWERS", "7a6a58",
             "Inside are two concrete core towers.",
             "अंदर कंक्रीट के दो कोर टावर हैं।"),
            ("4 · STEEL FRAME", "e07b24",
             "A steel frame of 18,500 tonnes wraps around them.",
             "उनके चारों ओर 18,500 टन का स्टील ढाँचा है।"),
            ("5 · BRONZE PANELS", "8a5a34",
             "Bronze panels, 1,700 tonnes, cover Sardar Patel.",
             "1,700 टन के कांस्य पैनल सरदार पटेल को ढकते हैं।"),
            ("6 · VIEWING GALLERY", "2471a3",
             "A viewing gallery sits at 153 metres, at his chest.",
             "153 मीटर पर, छाती के पास, देखने की गैलरी है।"),
            ("7 · WIND + EARTHQUAKE", "8e44ad",
             "Built to resist strong wind and earthquakes.",
             "तेज़ हवा और भूकंप झेलने के लिए बनाई गई।"),
            ("8 · 33 MONTHS", "2e8b6e",
             "The whole statue was built in just 33 months.",
             "पूरी मूर्ति सिर्फ़ 33 महीनों में बन गई।"),
            ("9 · 31 OCTOBER 2018", "d97b29",
             "It was inaugurated on 31 October 2018.",
             "31 अक्टूबर 2018 को इसका उद्घाटन हुआ।"),
            ("10 · WORLD'S TALLEST", "c0392b",
             "The Statue of Unity — the tallest statue on Earth.",
             "स्टैच्यू ऑफ यूनिटी — धरती की सबसे ऊँची मूर्ति।"),
        ],
    },
    "skyscraper-foundation": {
        "title": "SKYSCRAPER\nFOUNDATION", "counter_step": -99,
        "hook_en": "How do you stop a skyscraper from sinking?",
        "hook_hi": "ऊँची इमारत धँसने से कैसे बचती है?",
        "steps": [
            ("1 · TEST THE GROUND", "c0392b", "First, engineers drill deep to test the soil and rock.", "पहले इंजीनियर गहरी खुदाई करके मिट्टी और चट्टान जाँचते हैं।"),
            ("2 · DIG DEEP", "d97b29", "Then they dig a huge pit, far below the street.", "फिर सड़क से बहुत नीचे बड़ा गड्ढा खोदा जाता है।"),
            ("3 · HOLD THE WALLS", "e07b24", "Strong walls hold back the earth and water.", "मज़बूत दीवारें मिट्टी और पानी को रोकती हैं।"),
            ("4 · DRILL PILES", "8e44ad", "Long piles are drilled down to hard bedrock.", "लंबे खंभे कठोर चट्टान तक ड्रिल किए जाते हैं।"),
            ("5 · STEEL CAGES", "2471a3", "Steel cages slide inside each pile hole.", "हर छेद में स्टील का पिंजरा उतारा जाता है।"),
            ("6 · POUR CONCRETE", "1a7f8e", "Concrete fills the piles and locks them to rock.", "कंक्रीट खंभों को भरकर चट्टान से जोड़ देता है।"),
            ("7 · THICK RAFT", "7a6a58", "A thick concrete raft spreads the load across all piles.", "मोटा कंक्रीट आधार भार सभी खंभों पर बाँटता है।"),
            ("8 · CORE RISES", "2e8b6e", "The building core rises from the raft.", "इमारत का मुख्य ढाँचा आधार से ऊपर उठता है।"),
            ("9 · FLOOR BY FLOOR", "d97b29", "Floors climb, but the weight travels down the piles.", "मंज़िलें बढ़ती हैं, पर भार खंभों से नीचे जाता है।"),
            ("10 · STANDING STRONG", "c0392b", "That hidden foundation keeps the tower standing strong.", "वही छिपा आधार टावर को मज़बूत खड़ा रखता है।"),
        ],
    },
    "suspension-bridge-cables": {
        "title": "BRIDGE\nCABLES", "counter_step": -99,
        "hook_en": "How can thin cables hold up a whole road?",
        "hook_hi": "पतली केबल पूरी सड़क कैसे उठाती हैं?",
        "steps": [
            ("1 · ANCHOR BLOCKS", "c0392b", "Huge anchor blocks are buried at both ends.", "दोनों सिरों पर विशाल एंकर ब्लॉक दबाए जाते हैं।"),
            ("2 · TOWERS RISE", "d97b29", "Tall towers rise from deep foundations.", "गहरी नींव से ऊँचे टावर उठते हैं।"),
            ("3 · FIRST ROPE", "e07b24", "A first rope is carried across the gap.", "पहली रस्सी खाली जगह के पार ले जाई जाती है।"),
            ("4 · SPINNING WHEEL", "8e44ad", "A spinning wheel pulls steel wire back and forth.", "घूमता पहिया स्टील तार आगे-पीछे खींचता है।"),
            ("5 · THOUSANDS OF WIRES", "2471a3", "Thousands of wires build one giant main cable.", "हज़ारों तार मिलकर एक विशाल मुख्य केबल बनाते हैं।"),
            ("6 · SQUEEZE TIGHT", "1a7f8e", "Machines squeeze the bundle into a round cable.", "मशीनें गट्ठे को दबाकर गोल केबल बनाती हैं।"),
            ("7 · HANGERS DROP", "7a6a58", "Vertical hangers drop from the main cables.", "मुख्य केबल से खड़ी लटकन छड़ें नीचे आती हैं।"),
            ("8 · DECK SECTIONS", "2e8b6e", "Road sections are lifted and joined to hangers.", "सड़क के हिस्से उठाकर लटकनों से जोड़े जाते हैं।"),
            ("9 · LOAD TRAVELS", "d97b29", "Car weight travels up hangers into main cables.", "गाड़ियों का भार लटकनों से मुख्य केबल में जाता है।"),
            ("10 · INTO THE GROUND", "c0392b", "Anchors pass that pull safely into the ground.", "एंकर उस खिंचाव को सुरक्षित ज़मीन में भेजते हैं।"),
        ],
    },
    "airport-runway": {
        "title": "AIRPORT\nRUNWAY", "counter_step": -99,
        "hook_en": "How do you build a road for giant aeroplanes?",
        "hook_hi": "विशाल हवाई जहाज़ों की सड़क कैसे बनती है?",
        "steps": [
            ("1 · FLAT AND LONG", "c0392b", "First, engineers choose long, flat, clear land.", "पहले इंजीनियर लंबी, समतल, खुली ज़मीन चुनते हैं।"),
            ("2 · REMOVE SOFT SOIL", "d97b29", "Weak soil is removed so the runway cannot sink.", "कमज़ोर मिट्टी हटाई जाती है ताकि रनवे धँसे नहीं।"),
            ("3 · COMPACT LAYERS", "e07b24", "Stone layers are rolled hard, one by one.", "पत्थर की परतें एक-एक करके कसकर दबाई जाती हैं।"),
            ("4 · DRAIN THE RAIN", "8e44ad", "Drains carry rainwater away from the surface.", "नालियाँ वर्षा का पानी सतह से दूर ले जाती हैं।"),
            ("5 · STEEL INSIDE", "2471a3", "Steel bars strengthen the concrete slabs.", "स्टील छड़ें कंक्रीट स्लैब को मज़बूत करती हैं।"),
            ("6 · POUR CONCRETE", "1a7f8e", "Thick concrete is poured in long strips.", "मोटा कंक्रीट लंबी पट्टियों में डाला जाता है।"),
            ("7 · CUT JOINTS", "7a6a58", "Joints let slabs move slightly in heat and cold.", "जोड़ गर्मी-सर्दी में स्लैब को थोड़ा हिलने देते हैं।"),
            ("8 · GRIP THE TYRES", "2e8b6e", "Grooves give tyres grip, even in rain.", "खाँचे वर्षा में भी टायरों को पकड़ देते हैं।"),
            ("9 · PAINT AND LIGHTS", "d97b29", "White markings and edge lights guide pilots.", "सफेद निशान और किनारे की लाइट पायलट को राह दिखाती हैं।"),
            ("10 · READY TO LAND", "c0392b", "Now a giant plane can land safely, again and again.", "अब विशाल जहाज़ बार-बार सुरक्षित उतर सकता है।"),
        ],
    },
    "metro-tunnel": {
        "title": "METRO\nTUNNEL", "counter_step": -99,
        "hook_en": "How do you dig a railway under a busy city?",
        "hook_hi": "व्यस्त शहर के नीचे रेल सुरंग कैसे बनती है?",
        "steps": [
            ("1 · MAP THE GROUND", "c0392b", "First, engineers map soil, rock and old pipes.", "पहले इंजीनियर मिट्टी, चट्टान और पुराने पाइप का नक्शा बनाते हैं।"),
            ("2 · LAUNCH SHAFT", "d97b29", "A deep shaft is dug to lower the tunnel machine.", "सुरंग मशीन उतारने के लिए गहरा गड्ढा खोदा जाता है।"),
            ("3 · GIANT CUTTER", "e07b24", "A giant rotating cutter chews through the earth.", "विशाल घूमता कटर मिट्टी को काटता आगे बढ़ता है।"),
            ("4 · PUSH FORWARD", "8e44ad", "Hydraulic jacks push the machine forward slowly.", "हाइड्रोलिक जैक मशीन को धीरे-धीरे आगे धकेलते हैं।"),
            ("5 · SOIL OUT", "2471a3", "Conveyors carry dug soil back to the surface.", "कन्वेयर खोदी मिट्टी सतह तक वापस ले जाते हैं।"),
            ("6 · CONCRETE RINGS", "1a7f8e", "Curved concrete pieces form a strong ring.", "घुमावदार कंक्रीट टुकड़े मज़बूत गोल घेरा बनाते हैं।"),
            ("7 · SEAL THE GAPS", "7a6a58", "Grout seals gaps and keeps groundwater out.", "ग्राउट खाली जगह भरकर भूजल बाहर रखता है।"),
            ("8 · TRACKS GO IN", "2e8b6e", "Rails, power and signals are installed inside.", "अंदर पटरियाँ, बिजली और सिग्नल लगाए जाते हैं।"),
            ("9 · STATIONS CONNECT", "d97b29", "The tunnel connects stations beneath the streets.", "सुरंग सड़कों के नीचे स्टेशनों को जोड़ती है।"),
            ("10 · TRAINS RUN", "c0392b", "Now metro trains glide under the busy city.", "अब मेट्रो ट्रेन व्यस्त शहर के नीचे दौड़ती है।"),
        ],
    },

    "hydroelectric-dam": {
        "title": "HYDRO\nDAM", "counter_step": -99,
        "hook_en": "Can three rocks light a whole village?",
        "hook_hi": "क्या तीन पत्थर पूरे गाँव को रोशन कर सकते हैं?",
        "steps": [
            ("1 \u00b7 THREE ROCKS", "c0392b", "Drop three rocks in a river, and water slips between them.", "नदी में तीन पत्थर डालो, पानी बीच से निकल जाता है।"),
            ("2 \u00b7 SEAL THE GAPS", "d97b29", "Fill the gaps with stones and clay, and a small lake grows.", "खाली जगह पत्थर और मिट्टी से भरो, छोटी झील बनने लगती है।"),
            ("3 \u00b7 RIVER PUSHES BACK", "e07b24", "But rising water finds every weak spot and breaks the wall.", "पर बढ़ता पानी हर कमज़ोर जगह ढूँढकर दीवार तोड़ देता है।"),
            ("4 \u00b7 SOLID BEDROCK", "8e44ad", "So engineers anchor the dam into solid bedrock.", "इसलिए इंजीनियर बाँध को ठोस चट्टान में जकड़ते हैं।"),
            ("5 \u00b7 GIVE WATER AN EXIT", "2471a3", "A spillway lets extra flood water escape safely.", "स्पिलवे अतिरिक्त बाढ़ के पानी को सुरक्षित बाहर निकालता है।"),
            ("6 \u00b7 THICK AT THE BOTTOM", "1a7f8e", "Pressure grows with depth, so the base is thickest.", "गहराई के साथ दबाव बढ़ता है, इसलिए आधार सबसे मोटा होता है।"),
            ("7 \u00b7 CURVED AND STRONG", "7a6a58", "The curve pushes water force into the canyon walls.", "घुमाव पानी का बल घाटी की दीवारों में भेजता है।"),
            ("8 \u00b7 A LAKE OF ENERGY", "2e8b6e", "Stored water behind it is stored height and energy.", "पीछे जमा पानी असल में जमा ऊँचाई और ऊर्जा है।"),
            ("9 \u00b7 THROUGH THE PIPE", "d97b29", "Open the gate, and water races down a giant pipe.", "दरवाज़ा खोलो, पानी विशाल पाइप से तेज़ी से नीचे दौड़ता है।"),
            ("10 \u00b7 SPIN TO LIGHT", "c0392b", "It spins a turbine and generator, lighting the village.", "यह टरबाइन और जनरेटर घुमाकर गाँव को रोशन करता है।"),
        ],
    },
    # Stubs — add a builder in build_frame() before claiming these work.
    "eiffel-tower": None,
    "taj-mahal": None,
}

TOPIC_DURATION = {"statue-of-liberty": 36.0, "statue-of-unity": 30.0,
                  "skyscraper-foundation": 36.0,
                  "suspension-bridge-cables": 36.0,
                  "airport-runway": 36.0, "metro-tunnel": 36.0,
                  "hydroelectric-dam": 42.0}
HOOK_T = 3.0
STEP_T = 3.3
TOTAL_T = 36.0
def timing(total):
    hook = total / 12.0
    return hook, (total - hook) / 10.0

def ease(t):
    t = max(0.0, min(1.0, t))
    return t * t * (3 - 2 * t)

def build_frame(topic, t, W, H, lang, total=TOTAL_T):
    """Returns PIL image for time t (seconds)."""
    img = Image.new("RGB", (W, H))
    sc = Scene()
    data = TOPICS[topic]
    hook_t, step_t = timing(total)
    if t < hook_t:
        step, st = -1, t / hook_t
    else:
        step = min(9, int((t - hook_t) / step_t))
        st = ((t - hook_t) - step * step_t) / step_t
    if topic == "statue-of-unity":
        return unity_frame(data, step, st, t, W, H, lang)
    if topic in ("skyscraper-foundation", "suspension-bridge-cables",
                 "airport-runway", "metro-tunnel", "hydroelectric-dam"):
        return engineering_frame(topic, data, step, st, t, W, H, lang)
    azim = 0.55 + t * 0.055
    elev, dist, ty = 0.28, 17.0, 4.3

    if step == -1:      # hook: finished statue, green
        sky_sea(img)
        island(sc)
        top = pedestal(sc, 0, -0.3, 0, 1.0)
        statue(sc, 0, top, 0, 1.0, PATINA, PATINA_D)
    elif step == 0:     # Paris build: pieces fly in, statue rises copper
        sky_sea(img, sea=False)
        disc(sc, 0, -0.42, 0, 10, C("b49b78"), seg=16)
        paris(sc, t)
        reveal = ease(st * 1.15)
        statue(sc, 0, -0.4, 0, 1.05, COPPER, COPPER_D, reveal=max(0.05, reveal))
        flying_pieces(sc, t, n=int(20 * (1 - st)), spread=3.6, cy=3.4)
        elev, dist, ty = 0.24, 15.5, 3.2
    elif step == 1:     # copper sheets over wooden moulds
        sky_sea(img, sea=False)
        disc(sc, 0, -0.42, 0, 10, C("b49b78"), seg=16)
        # wooden mould blocks either side
        for i, mx in enumerate([-3.4, 3.4]):
            frustum(sc, mx, -0.4, 0.6, 1.05, 0.6, 2.6, 8, WOOD, WOOD_D,
                    rings=3, phase=0.39)
            # copper sheet panel sliding onto mould
            off = (1 - ease(st)) * 1.6
            box(sc, mx + (off if mx < 0 else -off), 1.1, 1.85, 1.5, 1.9, 0.08,
                COPPER, top_col=shade(COPPER, 1.15))
        statue(sc, 0, -0.4, -0.6, 1.0, COPPER, COPPER_D,
               reveal=0.45 + 0.55 * ease(st))
        elev, dist, ty = 0.22, 15.5, 2.9
    elif step == 2:     # iron skeleton
        sky_sea(img, sea=False, ground_col=C("a98a63"))
        disc(sc, 0, -0.42, 0, 9, C("96754e"), seg=16)
        skeleton(sc, 0, -0.4, 0, 1.05, bars=ease(st) * 0.35, t=t)
        elev, dist, ty = 0.20, 14.5, 3.1
    elif step == 3:     # springy bars full
        sky_sea(img, sea=False, ground_col=C("a98a63"))
        disc(sc, 0, -0.42, 0, 9, C("96754e"), seg=16)
        skeleton(sc, 0, -0.4, 0, 1.05, bars=ease(st * 1.4), t=t)
        # ghost of copper skin fading in at the end
        if st > 0.65:
            statue(sc, 0, -0.4, 0, 1.02, COPPER, COPPER_D,
                   reveal=ease((st - 0.65) / 0.35))
        elev, dist, ty = 0.20, 14.5, 3.1
    elif step == 4:     # taken apart: explode
        sky_sea(img, sea=False)
        disc(sc, 0, -0.42, 0, 10, C("b49b78"), seg=16)
        paris(sc, t)
        ex = ease(st) * 2.6
        statue(sc, 0, -0.4, 0, 1.05, COPPER, COPPER_D, explode=ex)
        flying_pieces(sc, t, n=int(24 * st), spread=2.0 + 2.4 * st, cy=3.4)
        elev, dist, ty = 0.24, 15.5 + 2.0 * st, 3.2
    elif step == 5:     # crates + counter
        sky_sea(img, sea=False)
        disc(sc, 0, -0.42, 0, 11, C("b49b78"), seg=16)
        n = int(ease(st) * 42)
        crates_grid(sc, max(1, n))
        elev, dist, ty = 0.48, 13.5, 0.2
    elif step == 6:     # ship across sea
        sky_sea(img)
        disc(sc, 0, -1.15, -2, 10, C("558ab3"), seg=16)
        bob = 0.16 * math.sin(t * 1.6)
        sx = -2.2 + 4.4 * ease(st)
        ship(sc, sx, -0.55, 0, 1.05, bob=bob)
        for i in range(7):   # wave caps
            wx = -7 + i * 2.3 + 0.4 * math.sin(t * 2 + i * 1.7)
            cone(sc, wx, -0.95, 3.4 - (i % 3), 0.55, 0.4, 6, C("cfe4f2"))
        azim = 0.35 + t * 0.03
        elev, dist, ty = 0.18, 15.0, 2.4
    elif step == 7:     # waiting for pedestal
        sky_sea(img)
        island(sc)
        pedestal(sc, 0, -0.3, 0, 1.0, build=0.15 + 0.85 * ease(st))
        crates_grid(sc, 14, cols=7, x0=-3.3, y0=-0.35, z0=5.6, size=0.8)
        elev, dist, ty = 0.40, 15.5, 2.0
    elif step == 8:     # reassembly
        sky_sea(img)
        island(sc)
        top = pedestal(sc, 0, -0.3, 0, 1.0)
        ex = (1 - ease(st)) * 2.6
        statue(sc, 0, top, 0, 1.0, COPPER, COPPER_D, explode=ex,
               reveal=0.25 + 0.75 * ease(st))
        flying_pieces(sc, t, n=int(20 * (1 - st)), spread=3.4, cy=top + 3.0)
        elev, dist, ty = 0.28, 16.5, 3.8
    else:               # patina
        sky_sea(img)
        island(sc)
        top = pedestal(sc, 0, -0.3, 0, 1.0)
        col = lerp_c(COPPER, PATINA, ease(st))
        col2 = lerp_c(COPPER_D, PATINA_D, ease(st))
        statue(sc, 0, top, 0, 1.0, col, col2)
        if st > 0.4:    # celebration sparkles
            rng = np.random.default_rng(3)
            for i in range(22):
                a = rng.uniform(0, 2*math.pi)
                r = rng.uniform(2.2, 4.2)
                py = top + rng.uniform(1, 7.5) + 0.3*math.sin(t*3 + i)
                box(sc, r*math.cos(a), py, r*math.sin(a)*0.7, 0.16, 0.16, 0.16,
                    [C("f5a623"), C("e74c3c"), C("3498db"), C("f1c40f")][i % 4])

    render_scene(img, sc, azim, elev, dist, ty, fov_scale=0.70)
    draw_text(img, data, step, st, lang)
    return img

def engineering_frame(topic, data, step, st, t, W, H, lang):
    """Advanced cinematic scenes: detailed props, animated crew/vehicles,
    VFX particles, holograms and per-step camera moves."""
    img = Image.new("RGB", (W, H))
    sc = Scene()
    sky_sea(img, sea=False, ground_col=C("6f9e52"))
    disc(sc, 0, -0.58, 0, 12, GRASS, seg=22, bias=5.0)
    disc(sc, 0, -0.50, 1.0, 8.5, shade(GRASS, 1.08), seg=20, bias=3.0)
    if topic != "hydroelectric-dam":
        skyline(sc)
    for tx, tz in [(-8.5,2.5),(8.6,2.2),(-7.8,-3.5),(8.0,-3.8)]:
        tree(sc, tx, -0.4, tz, 1.15)
    p = 1.0 if step < 0 else max(0.10, (step + ease(st)) / 10.0)
    # per-step camera: orbit + dolly + height (cinematic, never static)
    cams = [(0.35,0.20,19.5,3.4),(0.75,0.42,15.5,1.8),(-0.25,0.30,16.5,2.6),
            (0.95,0.16,14.5,3.8),(-0.70,0.38,15.0,2.2),(0.15,0.52,16.0,1.4),
            (1.15,0.24,14.0,4.2),(-0.45,0.18,17.5,3.0),(0.55,0.34,15.5,2.8),
            (-0.15,0.22,18.5,3.6),(0.45,0.28,17.0,3.2)]
    az0, elev, dist, ty = cams[step+1]
    azim = az0 + (st-0.5)*0.35 + t*0.012
    dist = dist - ease(st)*1.6  # slow push-in every step

    if topic == "skyscraper-foundation":
        # cutaway soil layers in front
        for i, (yy, col) in enumerate([(-0.9,C("8a6a48")),(-1.9,C("75563a")),(-2.9,C("5f4630")),(-3.9,C("4a3828"))]):
            box(sc, 0, yy, 2.9, 10.5, 0.95, 0.7, col)
        box(sc, 0, -0.25, 0, 8.6, 0.55, 6.2, SAND, top_col=shade(SAND,1.1))
        # deep piles with rebar cages rising
        for x in (-2.7, 0, 2.7):
            for z in (-1.6, 1.6):
                frustum(sc, x, -4.3, z, 0.46, 0.46, 4.1*p, 12, CONCRETE_D, CONCRETE, rings=4)
                for k in range(6):
                    a=k*math.pi/3
                    beam(sc,(x+0.34*math.cos(a),-0.3,z+0.34*math.sin(a)),
                            (x+0.34*math.cos(a),0.55*p,z+0.34*math.sin(a)), IRON, 4)
        box(sc, 0, 0.28, 0, 7.0, 0.6, 5.0, CONCRETE, top_col=shade(CONCRETE,1.08))  # raft
        # glass tower, floor by floor, window grid + core
        floors = max(1, int(10*p))
        for i in range(floors):
            wdt = 4.6 - i*0.10
            box(sc, 0, 1.05+i*0.80, 0, wdt, 0.70, 3.5,
                C("5dade2") if i%2 else C("85c1e9"), top_col=C("d6eaf8"))
            for wx in range(-2,3):
                box(sc, wx*0.82, 1.05+i*0.80, 1.78, 0.55, 0.48, 0.05, C("eaf6ff"))
            beam(sc,(-wdt/2,0.72+i*0.80,1.78),(wdt/2,0.72+i*0.80,1.78),C("2e6da4"),5)
        box(sc, 0, 1.0+floors*0.40, -0.9, 1.3, floors*0.80, 1.2, CONCRETE)
        crane(sc, 4.6, -0.2, -1.2, h=10.5, t=t)
        truck(sc, -5.2 + 0.6*math.sin(t*0.5), -0.35, 4.4)
        hologram_ring(sc, 0, 0.75, 0, 4.4, t)
        crew(sc, t, y=-0.35, z=5.2)
        particles(sc, t, n=26, cy=3.5, spread=5.5, cols=[C("ffd75e"),C("ffffff")])

    elif topic == "suspension-bridge-cables":
        disc(sc, 0, -0.85, 2.8, 10, C("2e6f9e"), seg=22, bias=4.0)
        for i in range(10):  # waves
            cone(sc, -7+i*1.55+0.3*math.sin(t*2+i), -0.75, 4.6-(i%3)*1.4, 0.55, 0.38, 7, C("cfe4f2"))
        for x in (-6.8, 6.8):  # cliffs + anchorages
            cone(sc, x, -0.6, -1.0, 2.3, 3.2, 9, C("7d8a94"))
            box(sc, x, 0.35, 0, 2.0, 1.7, 3.6, CONCRETE_D, top_col=CONCRETE)
        for x in (-3.5, 3.5):  # twin-leg towers with cross beams
            for z in (-1.45, 1.45):
                box(sc, x, 3.6, z, 0.62, 8.0, 0.62, C("c0392b"), top_col=C("e74c3c"))
            for yy in (1.6, 4.2, 6.9):
                beam(sc,(x,yy,-1.45),(x,yy,1.45),C("922b21"),10)
            sphere(sc, x, 7.75, 0, 0.34, C("f7dc2a"), seg=8, rings=5)  # beacon
        def cable_y(x):
            return 1.15 + 6.4*(x/3.5)**2 if abs(x) <= 3.5 else max(1.15, 7.55-(abs(x)-3.5)*1.95)
        for z in (-1.45, 1.45):  # TWO main cable planes
            pts=[(-6.8+i*13.6/36, cable_y(-6.8+i*13.6/36), z) for i in range(37)]
            for a,b in zip(pts, pts[1:]):
                beam(sc, a, b, C("ecf0f1"), 8)
            for i in range(17):  # hangers
                x=-6.4+i*0.8
                if abs(x) < 6.6:
                    beam(sc,(x,1.05,z),(x,cable_y(x),z),C("bdc3c7"),4)
        deck_len = 13.6*p
        box(sc, -6.8+deck_len/2, 0.88, 0, deck_len, 0.34, 3.4, C("424f5a"), top_col=C("566573"))
        for i in range(14):  # lane dashes + edge rails
            x=-6.2+i*0.95
            if x <= -6.8+deck_len:
                box(sc,x,1.08,0,0.55,0.05,0.20,C("f9e79f"))
        for z in (-1.62,1.62):
            beam(sc,(-6.8,1.55,z),(-6.8+deck_len,1.55,z),C("ecf0f1"),6)
        for i, col in enumerate([C("e74c3c"),C("f39c12"),C("27ae60"),C("8e44ad")]):  # traffic
            cx = -6.5 + ((t*1.7 + i*3.4) % 13.0)
            if cx <= -6.8+deck_len-0.8:
                car(sc, cx, 1.05, -0.85 if i%2 else 0.85, col)
        crew(sc, t, y=1.05, z=1.15, xs=(-2.2,0.4,2.6))
        particles(sc, t, n=22, cy=4.5, spread=6.0, cols=[C("ffffff"),C("aed6f1")])

    elif topic == "airport-runway":
        box(sc, 0, -0.05, 0, 14.5, 0.4, 5.0, C("3d474d"), top_col=C("4d5656"))
        for i in range(10):
            if i/10 <= p:
                box(sc, -6.0+i*1.33, 0.20, 0, 0.88, 0.06, 0.30, C("ffffff"))
        for i in range(6):  # threshold stripes
            box(sc, -6.7, 0.20, -1.7+i*0.68, 0.9, 0.06, 0.34, C("ffffff"))
        for z in (-2.7, 2.7):  # glowing edge lights
            for i in range(11):
                sphere(sc, -6.5+i*1.3, 0.32, z, 0.17, C("ffe27a"), seg=7, rings=4)
                disc(sc, -6.5+i*1.3, 0.16, z, 0.42, C("8a7a3a"), seg=10, bias=0)
        # terminal + control tower behind
        box(sc, -4.8, 1.15, -5.6, 6.4, 2.3, 2.2, C("d6eaf8"), top_col=C("ffffff"))
        for i in range(7):
            box(sc, -7.3+i*0.85, 1.15, -4.45, 0.6, 1.5, 0.06, C("2471a3"))
        frustum(sc, 5.6, -0.2, -5.4, 0.55, 0.42, 4.6, 10, CONCRETE, CONCRETE_D, rings=4)
        box(sc, 5.6, 4.85, -5.4, 1.7, 0.95, 1.7, C("1a5276"), top_col=C("aed6f1"))
        # aeroplane: horizontal fuselage, wings, tail, engines, gear
        px = -5.0 + 9.5*p; py = 1.35 + (1.5*max(0.0,p-0.72)/0.28 if p>0.72 else 0)
        for i in range(7):
            sphere(sc, px-2.4+i*0.78, py, 0, 0.62-abs(i-3)*0.045, C("f4f6f7"), seg=10, rings=6)
        box(sc, px+0.1, py+0.18, 0, 4.6, 0.34, 1.05, C("2471a3"))  # cheatline band
        for i in range(8):
            box(sc, px-1.9+i*0.52, py+0.30, 0.60, 0.30, 0.26, 0.05, C("1a5276"))
        box(sc, px-0.2, py-0.12, 0, 1.5, 0.14, 5.6, C("2471a3"), top_col=C("5dade2"))  # wing
        box(sc, px-2.75, py+0.75, 0, 0.85, 1.35, 0.14, C("c0392b"))  # tail fin
        box(sc, px-2.75, py+0.25, 0, 0.8, 0.12, 2.2, C("c0392b"))
        for z in (-1.55, 1.55):
            frustum(sc, px-0.1, py-0.72, z, 0.34, 0.34, 0.95, 10, STEEL, CONCRETE_D, rings=2)
            sphere(sc, px-0.1, py-0.72, z, 0.30, C("1b2631"), seg=8, rings=5)
        for gx, gz in [(px+1.9,0),(px-0.3,-0.8),(px-0.3,0.8)]:
            beam(sc,(gx,py-0.5,gz),(gx,0.28,gz),STEEL,7)
            sphere(sc,gx,0.28,gz,0.27,C("1b2631"),seg=8,rings=5)
        for i in range(16):  # jet-blast / speed particles
            bx = px-3.4-((t*7+i*0.9)%4.5)
            box(sc,bx,py+0.25*math.sin(t*9+i),0.5*math.sin(i*2.1),0.20,0.10,0.10,C("ffffff"))
        truck(sc, 4.9, -0.3, 4.5, col=C("2471a3"), load_col=C("f9e79f"))
        for i in range(6):
            cone(sc, -5.5+i*2.1, 0.15, 3.5, 0.30, 0.75, 8, C("e67e22"))
        crew(sc, t, y=-0.3, z=5.3, xs=(-3.6,-0.6,2.4))


    elif topic == "hydroelectric-dam":
        # Reference style (original): one set evolves beat by beat --
        # problem -> failed fix -> better fix -> energy payoff.
        sidx = 0 if step < 0 else step
        # canyon walls + river
        for x in (-7.6, 7.6):
            cone(sc, x, -0.7, -1.6, 3.0, 6.4, 9, C("7d8a94"))
            cone(sc, x*0.92, -0.7, 2.6, 2.2, 4.4, 8, C("93a3ad"))
            tree(sc, x*0.88, 2.6, -2.2, 0.95)
        box(sc, 0, -0.62, 0.6, 13.5, 0.35, 8.5, C("2e7fb8"), top_col=C("4aa3d8"))
        for i in range(12):  # flowing wave caps
            cone(sc, -6.2+i*1.12+0.25*math.sin(t*2.4+i), -0.38,
                 3.6-(i % 3)*1.5, 0.42, 0.30, 7, C("dff2ff"))
        # reservoir behind wall, rises as story progresses
        lake_h = [0.25, 0.8, 1.25, 1.0, 1.5, 2.1, 2.7, 3.4, 3.4, 3.2][sidx]
        box(sc, 0, -0.45+lake_h/2, -3.1, 11.5, lake_h, 2.6,
            C("2471a3"), top_col=C("5dade2"))
        if sidx <= 2:
            # three hero rocks; clay sealing; then burst apart
            burst = ease(st) if sidx == 2 else 0.0
            for i, x in enumerate((-2.6, 0.0, 2.6)):
                dx = burst * (x * 0.55)
                dy = burst * (0.9 if i == 1 else 0.35)
                sphere(sc, x+dx, 0.55+dy, -0.4, 1.25, C("8d99a3"), seg=9, rings=6)
                sphere(sc, x+0.55+dx, 1.15+dy, -0.2, 0.72, C("a7b3bc"), seg=8, rings=5)
            if sidx >= 1:  # clay + small stones in the gaps
                for x in (-1.3, 1.3):
                    box(sc, x, 0.45-burst*0.8, -0.35, 1.5, 1.5, 1.1,
                        C("a9744f"), top_col=C("c08a5e"))
                    sphere(sc, x, 1.35-burst*0.6, -0.2, 0.42, C("7d8a94"), seg=7, rings=4)
            if sidx == 2:  # crack lines + splash burst
                for i in range(5):
                    beam(sc, (-1.8+i*0.9, 1.7, 0.35), (-1.4+i*0.8, 0.1, 0.35),
                         C("2b2b2b"), 6)
                particles(sc, t, n=42, cy=1.6, spread=3.4,
                          cols=[C("ffffff"), C("aed6f1"), C("5dade2")])
            crew(sc, t, y=-0.35, z=4.9, xs=(-3.4, 3.4))
        else:
            # bedrock slab + anchor bolts
            box(sc, 0, -0.35, -0.5, 11.0, 0.7, 3.4, C("5d6d7e"),
                top_col=C("808b96"))
            for x in (-4.2, -2.1, 0.0, 2.1, 4.2):
                frustum(sc, x, 0.0, 0.55, 0.17, 0.17, 0.75, 8, STEEL, IRON, rings=2)
            # curved gravity wall: stacked layers, thick base -> thin crest,
            # segments bowed toward the reservoir
            layers = 3 + min(5, sidx - 2)
            for li in range(layers):
                yy = 0.35 + li * 0.62
                thick = 2.5 - li * 0.24
                for seg_i in range(7):
                    x = -4.8 + seg_i * 1.6
                    bow = -0.85 * (1 - (x/5.4) ** 2)
                    box(sc, x, yy, -0.5+bow, 1.62, 0.60, thick,
                        CONCRETE if li % 2 else CONCRETE_D,
                        top_col=shade(CONCRETE, 1.08))
            crest_y = 0.35 + layers * 0.62
            box(sc, 0, crest_y+0.12, -1.15, 10.6, 0.24, 1.0, C("424f5a"))
            for x in (-4.5, -2.25, 0.0, 2.25, 4.5):  # crest lamps
                sphere(sc, x, crest_y+0.55, -1.15, 0.17, C("ffe27a"), seg=7, rings=4)
            if sidx >= 4:  # spillway waterfall on the right
                for i in range(6):
                    yy = crest_y - 0.3 - i * 0.62
                    box(sc, 5.9, yy, 0.9+i*0.28, 1.25, 0.62, 0.55,
                        C("aed6f1") if i % 2 else C("ffffff"))
                particles(sc, t, n=24, cy=0.6, spread=1.6,
                          cols=[C("ffffff"), C("aed6f1")])
            if sidx >= 7:  # penstock pipe down to powerhouse
                for i in range(9):
                    f = i / 8
                    sphere(sc, -1.6+f*1.1, crest_y-0.9-f*(crest_y-1.1),
                           0.65+f*1.5, 0.46, C("2471a3"), seg=9, rings=6)
                box(sc, -1.6, crest_y-0.55, 0.45, 1.15, 0.85, 0.5, C("c0392b"))
            if sidx >= 8:  # powerhouse, spinning turbine + generator
                box(sc, 0.4, 0.75, 3.0, 4.6, 2.1, 2.2, C("d6eaf8"),
                    top_col=C("ffffff"))
                box(sc, 0.4, 1.95, 3.0, 5.0, 0.35, 2.5, C("c0392b"))
                for i in range(8):  # turbine blades
                    a = t * (5.0 if sidx == 9 else 2.4) + i * math.pi / 4
                    beam(sc, (-0.9, 0.85, 4.18),
                         (-0.9+0.78*math.cos(a), 0.85+0.78*math.sin(a), 4.18),
                         STEEL, 10)
                sphere(sc, -0.9, 0.85, 4.18, 0.30, C("f7dc2a"), seg=9, rings=6)
                frustum(sc, 1.55, 0.25, 4.05, 0.62, 0.62, 1.25, 12,
                        C("e67e22"), C("f39c12"), rings=3)
                if sidx == 9:
                    particles(sc, t, n=36, cy=2.6, spread=4.2,
                              cols=[C("ffe27a"), C("f7dc2a"), C("ffffff")])
            if sidx >= 9:  # village payoff: lit houses both banks
                for i, x in enumerate((-5.6, -4.1, 4.1, 5.6)):
                    box(sc, x, 0.65, 3.7, 1.35, 1.55, 1.15, C("f5e6c8"))
                    cone(sc, x, 1.45, 3.7, 1.05, 0.85, 4, C("c0392b"))
                    sphere(sc, x, 0.75, 4.32, 0.24, C("ffe27a"), seg=8, rings=5)
                    disc(sc, x, 0.75, 4.40, 0.55, C("8a7a3a"), seg=10, bias=0)
            crew(sc, t, y=-0.3, z=5.4, xs=(-4.6, -3.2, 3.4))
            crane(sc, -5.9, -0.3, -0.8, h=7.5, t=t, load=(sidx < 8))

    else:  # metro-tunnel — underground cutaway
        for i, (yy, col) in enumerate([(3.4,C("8a6a48")),(2.3,C("75563a")),(1.2,C("5f4630")),(0.1,C("4a3828")),(-1.1,C("3a2c20"))]):
            box(sc, 0, yy, -2.6, 14, 1.05, 2.2, col)
        box(sc, 0, 4.25, -1.6, 14, 0.45, 4.6, C("566573"))  # city street
        for x in (-5.2,-2.6,0.2,2.8,5.4):
            bh = 1.8+0.5*abs(math.sin(x*2))
            box(sc,x,4.45+bh/2,-3.2,1.8,bh,1.5,C("aed6f1"),top_col=C("ffffff"))
            for wy in range(3):
                box(sc,x-0.4,4.9+wy*0.55,-2.42,0.32,0.36,0.05,C("ffe9a8"))
        for i, col in enumerate([C("e74c3c"),C("f39c12"),C("27ae60")]):
            car(sc, -6.5+((t*2.0+i*4.6)%13.0), 4.48, -0.7, col)
        tree(sc,-6.6,4.45,-2.4,0.9); tree(sc,6.6,4.45,-2.4,0.9)
        # tunnel rings receding + rails + sleepers
        for ring in range(5):
            rz = 2.6-ring*1.15; rr = 2.35-ring*0.10
            for i in range(20):
                a=i*2*math.pi/20
                box(sc, rr*math.cos(a), 0.15+rr*math.sin(a), rz, 0.46,0.46,0.55,
                    CONCRETE if (i+ring)%2 else CONCRETE_D)
        for z in (0.55, 2.05):
            pass
        beam(sc,(-6.8,-1.55,1.9),(6.8,-1.55,1.9),STEEL,7)
        beam(sc,(-6.8,-1.55,0.7),(6.8,-1.55,0.7),STEEL,7)
        for i in range(13):
            box(sc,-6.2+i*1.03,-1.68,1.3,0.55,0.14,1.9,WOOD_D)
        # TBM cutter head (rotating) at right during build
        if p < 0.92:
            for i in range(10):
                a=t*2.2+i*2*math.pi/10
                beam(sc,(5.1,0.15,1.3),(5.1+1.9*math.cos(a),0.15+1.9*math.sin(a),1.3),IRON,9)
                sphere(sc,5.1+1.9*math.cos(a),0.15+1.9*math.sin(a),1.3,0.24,STEEL,seg=7,rings=4)
            sphere(sc,5.1,0.15,1.3,0.55,C("c0392b"),seg=10,rings=6)
            particles(sc,t,n=30,cy=0.2,spread=2.2,cols=[C("ffd75e"),C("f5a623"),C("ffffff")])
        # train with lit windows, headlights
        tx = -5.2 + 8.6*p
        box(sc,tx,-0.35,1.3,5.2,1.75,1.85,C("2471a3"),top_col=C("5dade2"))
        box(sc,tx,-0.95,1.3,5.2,0.45,1.9,C("c0392b"))
        for i in range(7):
            box(sc,tx-2.1+i*0.68,0.05,2.25,0.48,0.62,0.06,C("fef9e7"))
        sphere(sc,tx+2.65,-0.45,0.85,0.22,C("ffe27a"),seg=8,rings=5)
        sphere(sc,tx+2.65,-0.45,1.75,0.22,C("ffe27a"),seg=8,rings=5)
        box(sc,-4.9,-1.15,3.6,4.6,0.5,1.5,CONCRETE)  # platform
        crew(sc,t,y=-0.9,z=3.7,xs=(-6.2,-4.9,-3.6))
        hologram_ring(sc,0,0.15,3.1,3.0,t,col=C("35d3f4"))
    img2 = post_fx(_render(img, sc, azim, elev, dist, ty), t)
    draw_text(img2, data, step, st, lang)
    return img2

def _render(img, sc, azim, elev, dist, ty):
    render_scene(img, sc, azim, elev, dist, ty, fov_scale=0.72)
    return img


def unity_frame(data, step, st, t, W, H, lang):
    img = Image.new("RGB", (W, H))
    sc = Scene()
    azim = 0.5 + t * 0.05
    elev, dist, ty = 0.26, 17.5, 4.6
    sky_sea(img)
    riverbank(sc)
    if step == -1:      # hook
        top = unity_base(sc, 0, -0.3, 0, 1.0)
        unity_figure(sc, 0, top, 0, 1.0, clad=1.0)
    elif step == 0:     # height compare
        disc(sc, 0, -0.2, 2, 9, SAND, seg=14)
        top_l = pedestal(sc, -3.4, -0.3, 0, 0.55)
        statue(sc, -3.4, top_l, 0, 0.55, PATINA, PATINA_D)
        top_u = unity_base(sc, 2.8, -0.3, 0, 0.85)
        unity_figure(sc, 2.8, top_u, 0, 0.92, clad=1.0)
        # height bars
        beam(sc, (-5.3, -0.3, 1.2), (-5.3, top_l + 4.6, 1.2), C("2471a3"), 10)
        beam(sc, (5.6, -0.3, 1.2), (5.6, top_u + 7.9, 1.2), C("c0392b"), 10)
        azim = 0.12 + t * 0.02
        elev, dist, ty = 0.22, 18.5, 4.2
    elif step == 1:     # foundation by river + dam
        unity_base(sc, 0, -0.3, 0, 1.0, build=ease(st))
        # dam wall behind right
        box(sc, 6.8, 1.2, -5.5, 5.5, 3.0, 1.2, CONCRETE, top_col=shade(CONCRETE,1.06))
        for i in range(4):
            box(sc, 5.0 + i*1.25, 0.2, -4.7, 0.7, 1.6, 0.5, C("9fd4e8"))
        crates_grid(sc, 10, cols=5, x0=-5.6, y0=-0.35, z0=4.8, size=0.8)
        elev, dist, ty = 0.42, 16.5, 1.6
    elif step == 2:     # twin RCC towers
        top = unity_base(sc, 0, -0.3, 0, 1.0)
        core_towers(sc, 0, top, 0, 1.0, rise=st)
        elev, dist, ty = 0.24, 17.0, 4.2
    elif step == 3:     # steel frame
        top = unity_base(sc, 0, -0.3, 0, 1.0)
        core_towers(sc, 0, top, -0.4, 0.95, rise=1.0)
        unity_figure(sc, 0, top, 0.25, 1.0, clad=0.0, frame=True)
    elif step == 4:     # bronze panels bottom-to-top
        top = unity_base(sc, 0, -0.3, 0, 1.0)
        unity_figure(sc, 0, top, 0, 1.0, clad=ease(st), frame=st < 0.85)
        flying_pieces(sc, t, n=int(18*(1-st))+4, col=BRONZE, spread=3.6, cy=top+3.4)
    elif step == 5:     # viewing gallery
        top = unity_base(sc, 0, -0.3, 0, 1.0)
        unity_figure(sc, 0, top, 0, 1.0, clad=1.0, gallery=st > 0.25)
        elev, dist, ty = 0.30, 15.0, 5.6
    elif step == 6:     # wind + earthquake
        top = unity_base(sc, 0, -0.3, 0, 1.0)
        sway = 0.10 * math.sin(t * 7)
        unity_figure(sc, sway, top, 0, 1.0, clad=1.0)
        for i in range(9):   # wind streaks
            wy = 1.5 + i * 0.95
            wx = -7 + ((t * 6 + i * 2.3) % 14)
            beam(sc, (wx, wy, 2.6), (wx + 1.7, wy, 2.6), C("eaf6ff"), 6)
        azim = 0.5 + 0.05 * math.sin(t * 3)
    elif step == 7:     # 33 months counter, build fast-forward
        top = unity_base(sc, 0, -0.3, 0, 1.0, build=min(1, st*2.5))
        if st > 0.3:
            unity_figure(sc, 0, top, 0, 1.0, clad=ease((st-0.3)/0.7),
                         frame=st < 0.9)
        azim = 0.3 + t * 0.09
    elif step == 8:     # inauguration confetti
        top = unity_base(sc, 0, -0.3, 0, 1.0)
        unity_figure(sc, 0, top, 0, 1.0, clad=1.0, gallery=True)
        rng = np.random.default_rng(5)
        for i in range(34):
            a = rng.uniform(0, 2*math.pi); r = rng.uniform(2.4, 5.0)
            py = top + rng.uniform(0.5, 8.5) + 0.4*math.sin(t*3+i)
            box(sc, r*math.cos(a), py, r*math.sin(a)*0.7, 0.18, 0.18, 0.18,
                [C("f39c12"), C("27ae60"), C("e74c3c"), C("ffffff")][i % 4])
    else:               # final orbit
        top = unity_base(sc, 0, -0.3, 0, 1.0)
        unity_figure(sc, 0, top, 0, 1.0, clad=1.0)
        azim = 0.2 + t * 0.10
        elev, dist, ty = 0.30, 16.5, 4.8
    crew(sc, t, y=-0.35, z=5.6)
    particles(sc, t, n=24, cy=4.6, spread=5.4)
    hologram_ring(sc, 0, 0.4, 0, 4.8, t)
    render_scene(img, sc, azim, elev, dist, ty, fov_scale=0.72)
    img = post_fx(img, t)
    draw_text(img, data, step, st, lang)
    return img

def draw_text(img, data, step, st, lang):
    W, H = img.size
    u = W / 1080.0
    draw = ImageDraw.Draw(img)
    if step == -1:
        pill = "HOW IS IT BUILT?"
        draw_pill(draw, W, pill, C("c0392b"), int(150*u), 46*u)
        f = font(118*u)
        y = 235*u
        for line in data["title"].split("\n"):
            tw = draw.textlength(line, font=f)
            draw.text(((W-tw)/2 + 3*u, y + 4*u), line, font=f, fill=(60,50,40))
            draw.text(((W-tw)/2, y), line, font=f, fill=(255,255,255))
            y += 132*u
        caption = data["hook_hi"] if lang == "hi" else data["hook_en"]
    else:
        pill, pill_col, cap_en, cap_hi = data["steps"][step]
        draw_pill(draw, W, pill, C(pill_col), int(120*u), 44*u)
        caption = cap_hi if lang == "hi" else cap_en
        if data.get("counter_step") == step:
            val, label = data["counter"]
            f = font(150*u); txt = str(int(ease(st) * val))
            tw = draw.textlength(txt, font=f)
            draw.text(((W-tw)/2 + 3*u, 330*u), txt, font=f, fill=(60,50,40))
            draw.text(((W-tw)/2, 326*u), txt, font=f, fill=(255,255,255))
            f2 = font(58*u); tw2 = draw.textlength(label, font=f2)
            draw.text(((W-tw2)/2, 500*u), label, font=f2, fill=(255,255,255))
        if step == 5 and "counter_step" not in data:   # liberty counters
            pieces = int(ease(st) * 350)
            crates = int(ease(st) * 214)
            f = font(150*u)
            txt = str(pieces)
            tw = draw.textlength(txt, font=f)
            draw.text(((W-tw)/2 + 3*u, 330*u), txt, font=f, fill=(60,50,40))
            draw.text(((W-tw)/2, 326*u), txt, font=f, fill=(255,255,255))
            f2 = font(58*u)
            txt2 = f"pieces · {crates} crates"
            tw2 = draw.textlength(txt2, font=f2)
            draw.text(((W-tw2)/2, 500*u), txt2, font=f2, fill=(255,255,255))
    if data.get("height_labels") and step == 0:
        f = font(64*u)
        for txt, xx in [("93 m", W*0.24), ("182 m", W*0.72)]:
            tw = draw.textlength(txt, font=f)
            draw.text((xx-tw/2+3*u, 333*u), txt, font=f, fill=(60,50,40))
            draw.text((xx-tw/2, 330*u), txt, font=f, fill=(255,255,255))
    # caption band + wrapped white bold with shadow
    draw.rounded_rectangle([36*u, H-345*u, W-36*u, H-70*u], radius=42*u, fill=(10,24,38))
    f = font(50*u)
    lines = textwrap.wrap(caption, width=27)[:3]
    lh = 68*u
    y = H - 150*u - lh * len(lines)
    for line in lines:
        tw = draw.textlength(line, font=f)
        draw.text(((W-tw)/2 + 3*u, y + 3*u), line, font=f, fill=(40,35,30))
        draw.text(((W-tw)/2, y), line, font=f, fill=(255,255,255))
        y += lh

def draw_pill(draw, W, text, col, cy, size):
    f = font(size)
    tw = draw.textlength(text, font=f)
    pad_x, pad_y = size * 0.85, size * 0.42
    x0, x1 = (W - tw)/2 - pad_x, (W + tw)/2 + pad_x
    y0, y1 = cy - size/2 - pad_y, cy + size/2 + pad_y
    draw.rounded_rectangle([x0, y0, x1, y1], radius=(y1-y0)/2, fill=col)
    draw.text(((W-tw)/2, cy - size*0.62), text, font=f, fill=(255,255,255))

# ---------------------------------------------------------------- audio
def music_wav(path, dur, sr=44100):
    """Original quiet chord bed (C–Am–F–G), generated with numpy."""
    t = np.arange(int(dur * sr)) / sr
    chords = [[261.63, 329.63, 392.00], [220.00, 261.63, 329.63],
              [174.61, 220.00, 261.63], [196.00, 246.94, 293.66]]
    out = np.zeros_like(t)
    bar = 3.3
    for i, chord in enumerate(chords * 4):
        start = i * bar
        if start >= dur:
            break
        seg = (t >= start) & (t < start + bar)
        tt = t[seg] - start
        env = np.minimum(1, tt / 0.4) * np.minimum(1, (bar - tt) / 0.5)
        wave = sum(np.sin(2*np.pi*f*tt) + 0.35*np.sin(4*np.pi*f*tt)
                   for f in chord)
        out[seg] += wave * env
    # gentle pulse
    out += 0.25 * np.sin(2*np.pi*130.81*t) * (0.5 + 0.5*np.sin(2*np.pi*0.55*t))
    out = out / max(1e-6, np.max(np.abs(out))) * 0.30
    pcm = (out * 32767).astype(np.int16)
    import wave as wavemod
    with wavemod.open(path, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr)
        w.writeframes(pcm.tobytes())

def placeholder_voice_wav(path, dur, sr=44100):
    """Generated melody placeholder (NOT a voice) if edge-tts is missing."""
    t = np.arange(int(dur * sr)) / sr
    notes = [392, 440, 494, 523, 494, 440, 392, 330]
    out = np.zeros_like(t)
    step = dur / (len(notes) * 3)
    for i in range(len(notes) * 3):
        f = notes[i % len(notes)]
        seg = (t >= i*step) & (t < (i+1)*step)
        tt = t[seg] - i*step
        env = np.minimum(1, tt/0.05) * np.exp(-tt*2.2)
        out[seg] += (np.sin(2*np.pi*f*tt) + 0.3*np.sin(4*np.pi*f*tt)) * env
    out = out / max(1e-6, np.max(np.abs(out))) * 0.55
    import wave as wavemod
    with wavemod.open(path, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr)
        w.writeframes((out * 32767).astype(np.int16).tobytes())

def narration_text(topic, lang):
    d = TOPICS[topic]
    lines = [d["hook_hi"] if lang == "hi" else d["hook_en"]]
    for _, _, en, hi in d["steps"]:
        lines.append(hi if lang == "hi" else en)
    return " ".join(lines)

def make_voice(topic, lang, tmpdir, total=TOTAL_T):
    """Returns (path, is_real_voice)."""
    text = narration_text(topic, lang)
    out = os.path.join(tmpdir, "voice.mp3")
    voice = "hi-IN-MadhurNeural" if lang == "hi" else "en-US-AndrewMultilingualNeural"
    exe = shutil.which("edge-tts")
    cmds = []
    if exe:
        cmds.append([exe, "--voice", voice, "--rate=+8%",
                     "--text", text, "--write-media", out])
    cmds.append([sys.executable, "-m", "edge_tts", "--voice", voice,
                 "--rate=+8%", "--text", text, "--write-media", out])
    for cmd in cmds:
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
            if r.returncode == 0 and os.path.exists(out) and os.path.getsize(out) > 5000:
                print("voice: edge-tts OK")
                return out, True
        except Exception as e:
            print("voice: edge-tts failed:", e)
    print("voice: edge-tts unavailable -> generated melody PLACEHOLDER (not speech)")
    out_wav = os.path.join(tmpdir, "voice_placeholder.wav")
    placeholder_voice_wav(out_wav, total)
    return out_wav, False

# ---------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--topic", default="statue-of-liberty")
    ap.add_argument("--out", default="how-built-3d.mp4")
    ap.add_argument("--lang", default="en", choices=["en", "hi"])
    ap.add_argument("--width", type=int, default=1080)
    ap.add_argument("--height", type=int, default=1920)
    ap.add_argument("--fps", type=int, default=30)
    ap.add_argument("--duration", type=float, default=None,
                    help="seconds (default: 30 unity / 36 liberty)")
    args = ap.parse_args()
    if TOPICS.get(args.topic) is None:
        sys.exit(f"topic '{args.topic}' is a stub / unknown — not implemented yet")
    W, H, fps = args.width, args.height, args.fps
    total = args.duration or TOPIC_DURATION.get(args.topic, TOTAL_T)
    n_frames = int(total * fps)
    with tempfile.TemporaryDirectory() as tmp:
        music = os.path.join(tmp, "music.wav")
        music_wav(music, total)
        voice, real_voice = make_voice(args.topic, args.lang, tmp, total)
        # voice loud, music quiet underneath; pad/trim both to TOTAL_T
        filt = (f"[1:a]volume=1.0,apad,atrim=0:{total}[v];"
                f"[2:a]volume=0.32,apad,atrim=0:{total}[m];"
                f"[v][m]amix=inputs=2:duration=first:dropout_transition=0[a]")
        cmd = ["ffmpeg", "-y", "-loglevel", "error",
               "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
               "-r", str(fps), "-i", "-",
               "-i", voice, "-i", music,
               "-filter_complex", filt,
               "-map", "0:v", "-map", "[a]",
               "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "20",
               "-preset", "medium", "-c:a", "aac", "-b:a", "160k",
               "-t", str(total), "-movflags", "+faststart", args.out]
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
        for i in range(n_frames):
            img = build_frame(args.topic, i / fps, W, H, args.lang, total)
            proc.stdin.write(img.tobytes())
            if i % 150 == 0:
                print(f"frame {i}/{n_frames}", flush=True)
        proc.stdin.close()
        proc.wait()
        if proc.returncode != 0:
            sys.exit("ffmpeg failed")
    print(f"done: {args.out} ({total:.0f}s, {W}x{H}@{fps}, "
          f"voice={'edge-tts' if real_voice else 'placeholder melody'})")

if __name__ == "__main__":
    main()
