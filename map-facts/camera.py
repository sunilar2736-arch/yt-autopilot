"""A real camera over a real globe: target, distance, tilt and heading, one ray per pixel."""

import json, math, numpy as np, cv2 as cv
from functools import lru_cache
from globe import A, DB

F = 1750.0          # focal length in 1080-wide units
CX, CY = 540.0, 858.0


def unit(lon, lat):
    l, p = np.radians(np.asarray(lon, "f8")), np.radians(np.asarray(lat, "f8"))
    return np.stack((np.cos(p) * np.cos(l), np.cos(p) * np.sin(l), np.sin(p)), -1)


def ease(x):
    x = max(0.0, min(1.0, x))
    return x * x * x * (x * (6 * x - 15) + 10)


def mix(a, b, u):
    """Blend two camera states. Longitude and heading take the short way; zoom blends in log space."""
    turn = lambda x, y: x + ((y - x + 180) % 360 - 180) * u
    return dict(
        lon=turn(a["lon"], b["lon"]),
        lat=a["lat"] + (b["lat"] - a["lat"]) * u,
        r=math.exp(math.log(a["r"]) + (math.log(b["r"]) - math.log(a["r"])) * u),
        pitch=a["pitch"] + (b["pitch"] - a["pitch"]) * u,
        heading=turn(a["heading"], b["heading"]),
    )


class View:
    """r is the globe radius in pixels you would see looking straight down, so bigger is closer."""

    def __init__(self, lon, lat, r, pitch=0, heading=0):
        self.r, h = r, F / r
        p, q = math.radians(pitch), math.radians(heading)
        up = unit(lon, lat)
        l, b = math.radians(lon), math.radians(lat)
        north = np.array([-math.sin(b) * math.cos(l), -math.sin(b) * math.sin(l), math.cos(b)])
        east = np.array([-math.sin(l), math.cos(l), 0])
        ahead = math.cos(q) * north + math.sin(q) * east
        self.C = up + h * (math.cos(p) * up - math.sin(p) * ahead)
        self.f = -math.cos(p) * up + math.sin(p) * ahead
        self.u = math.cos(p) * ahead + math.sin(p) * up
        self.s = np.cross(self.f, self.u)

    def put(self, lon, lat, alt=0.0):
        return self.xyz(unit(lon, lat) * (1 + np.asarray(alt)[..., None]))

    def xyz(self, P):
        """Screen x, y and a visibility flag for points near the surface."""
        d = P - self.C
        z = np.maximum(d @ self.f, 1e-4)
        xy = np.stack((CX + F * (d @ self.s) / z, CY - F * (d @ self.u) / z), -1)
        return xy, (P @ self.C > 0.998) & (d @ self.f > 0.002)


@lru_cache(None)
def texture():
    """Blue Marble, graded once, with smaller copies for distant views."""
    im = cv.imread(str(A / "marble.jpg"))
    for i in range(0, len(im), 300):
        m = im[i : i + 300].astype("f4")
        m = (m - 70) * 1.11 + 76
        m += (m[:, :, :1] > m[:, :, 2:3] * 1.26) * np.array([30, 33, 8], "f4")
        im[i : i + 300] = np.clip(m, 0, 255)
    levels = [im]
    for _ in range(2):
        levels.append(cv.resize(levels[-1], None, fx=0.5, fy=0.5, interpolation=cv.INTER_AREA))
    return levels


@lru_cache(None)
def borders():
    out = []
    for *_, parts in DB.values():
        for p in parts:
            p = np.asarray(p, "f8")
            P = unit(p[:, 0], p[:, 1])
            real = np.abs(p[:, 0]) < 179.95              # the map's own seam is not a border
            c = P.mean(0)
            c /= np.linalg.norm(c)
            n = max(1, len(P) // 60)
            out.append((P, real, P[::n], real[::n], c, float(np.arccos(np.clip(P @ c, -1, 1)).max())))
    return out


_rng = np.random.default_rng(7)
STARS = _rng.normal(size=(1500, 3))
STARS /= np.linalg.norm(STARS, axis=1)[:, None]
MAG = _rng.random(1500) ** 3


@lru_cache(64)
def grid(w):
    y, x = np.mgrid[0 : w * 16 // 9, 0:w].astype("f4")
    k = 1080 / w
    return ((x + 0.5) * k - CX) / F, (CY - (y + 0.5) * k) / F


def ground(v, w, lines=0.42):
    """Satellite globe, air glow, stars and borders as a BGR frame."""
    full, w = w, int(w * max(0.5, min(1, 2600 * 720 / w / v.r))) // 18 * 18      # up close the photo has no more detail to give
    gx, gy = grid(w)
    n = 1 / np.sqrt(1 + gx * gx + gy * gy)
    d = [(v.f[i] + gx * v.s[i] + gy * v.u[i]).astype("f4") * n for i in range(3)]
    C = v.C.astype("f4")
    b = d[0] * C[0] + d[1] * C[1] + d[2] * C[2]
    cc = float(v.C @ v.C)
    near2 = cc - b * b                       # squared distance from the globe's centre to the ray
    disc = 1 - near2
    hit = disc > 0
    t = -b - np.sqrt(np.maximum(disc, 0))
    X, Yy, Z = (C[i] + d[i] * t for i in range(3))
    lon = cv.phase(X, Yy, angleInDegrees=True)
    lat = np.degrees(np.arcsin(np.clip(Z, -1, 1)))
    lv = texture()
    detail = max(0.0, min(len(lv) - 1.001, math.log2(max(1.0, 30 / (v.r * w / 1080 * math.pi / 180)))))
    i, a = int(detail), detail % 1
    look = lambda k: cv.remap(
        lv[k], ((lon + 180) % 360 * (30 / 2**k)).astype("f4"), ((90 - lat) * (30 / 2**k)).astype("f4"),
        cv.INTER_LINEAR, borderMode=cv.BORDER_WRAP)
    m = look(i)
    if a > 0.02:
        m = cv.addWeighted(m, 1 - a, look(i + 1), a, 0)
    m = m.astype("f4")
    cosv = np.clip(-(d[0] * X + d[1] * Yy + d[2] * Z), 0, 1)
    sun = v.s * -0.45 + v.u * 0.55 - v.f * 0.72
    light = np.clip(0.7 + 0.42 * (X * sun[0] + Yy * sun[1] + Z * sun[2]).astype("f4"), 0.58, 1.16)
    haze = 1 - cosv
    haze = haze * haze * haze
    m *= (light * (1 - 0.55 * haze))[..., None]
    m += haze[..., None] * np.array([196, 132, 66], "f4")
    sky = not hit.all()
    if sky:
        rows = np.flatnonzero(~hit.all(1))
        top, end = rows[0], rows[-1] + 1
        off = np.sqrt(np.maximum(near2[top:end], 1)) - 1
        reach = max(5.0, 16.0 * (v.r / 900) ** 0.35)
        glow = cv.exp(-reach * off)[..., None] * np.array([214, 138, 58], "f4") + np.array([24, 11, 5], "f4")
        m[top:end] = np.where(hit[top:end, :, None], m[top:end], glow)
    m = np.clip(m, 0, 255).astype("u1")
    k = w / 1080
    if sky:
        z = STARS @ v.f
        q = z > 0.2
        sx = (CX + F * (STARS[q] @ v.s) / z[q]) * k
        sy = (CY - F * (STARS[q] @ v.u) / z[q]) * k
        for x, y, g in zip(sx, sy, MAG[q]):
            if 1 < x < w - 2 and 1 < y < m.shape[0] - 2 and not hit[int(y), int(x)] and off[int(y) - top, int(x)] > 0.03:
                cv.circle(m, (int(x * 16), int(y * 16)), int((0.5 + 1.1 * g) * 16 * k * 1.3), (255, 244, 232), -1, cv.LINE_AA, 4)
    if w != full:
        w, k = full, full / 1080
        m = cv.resize(m, (w, w * 16 // 9), interpolation=cv.INTER_CUBIC)
    if lines:
        half = math.atan(math.hypot(540, 1062) / F) + 0.02
        far = v.r < 1300
        pts = []
        for P, real, small, sreal, c, rad in borders():
            if c @ v.C < math.cos(min(3.1, rad + 1.571)) * np.linalg.norm(v.C):
                continue
            to = c - v.C
            dist = np.linalg.norm(to)
            if math.acos(max(-1, min(1, to @ v.f / dist))) > half + math.asin(min(1, rad / dist)):
                continue
            xy, ok = v.xyz(small if far else P)
            ok = ok & (sreal if far else real)
            if not ok.any():
                continue
            xy = np.clip(xy * k * 16, -60000, 60000).astype("i4")
            if ok.all():
                pts.append(np.vstack((xy, xy[:1])))
            else:
                cut = np.flatnonzero(np.diff(ok.astype("i1"))) + 1
                pts += [s for s, g in zip(np.split(xy, cut), np.split(ok, cut)) if g[0] and len(s) > 1]
        if pts:
            over = m.copy()
            cv.polylines(over, pts, False, (240, 250, 255), 1 if w < 900 else 2, cv.LINE_AA, 4)
            m = cv.addWeighted(over, lines, m, 1 - lines, 0)
    return m


def fit(points, cam, box=(120, 960, 430, 1260), alt=0.0):
    """Closest zoom at which every point sits inside the safe box for this tilt and heading."""
    pts = np.asarray(points, "f8")
    lo, hi = 420.0, 9000.0
    for _ in range(26):
        r = math.sqrt(lo * hi)
        xy, ok = View(cam["lon"], cam["lat"], r, cam["pitch"], cam["heading"]).put(pts[:, 0], pts[:, 1], np.full(len(pts), alt))
        good = ok.all() and xy[:, 0].min() > box[0] and xy[:, 0].max() < box[1] and xy[:, 1].min() > box[2] and xy[:, 1].max() < box[3]
        lo, hi = (r, hi) if good else (lo, r)
    return lo


def smear(im, v, a, b):
    """Motion blur along each pixel's own path while the camera goes from view a to view b."""
    h, w = im.shape[:2]
    k = 1080 / w
    y, x = np.mgrid[0 : h // 16 + 1, 0 : w // 16 + 1].astype("f8") * 16
    d = v.f + (((x + 0.5) * k - CX) / F)[..., None] * v.s + ((CY - (y + 0.5) * k) / F)[..., None] * v.u
    d /= np.linalg.norm(d, axis=-1, keepdims=True)
    q = -(d @ v.C)
    disc = q * q - (v.C @ v.C - 1)
    P = v.C + d * (q - np.sqrt(np.maximum(disc, 0)))[..., None]
    P /= np.linalg.norm(P, axis=-1, keepdims=True)          # sky moves with the nearest edge of the globe
    go = (b.xyz(P)[0] - a.xyz(P)[0]) / k
    size = np.linalg.norm(go, axis=-1, keepdims=True)
    go *= np.minimum(1, 70 / np.maximum(size, 1e-6))
    far = float(min(70, size.max()))
    if far < 1.5:
        return im
    n = int(min(24, max(4, far / 2.2)))
    Y, X = np.mgrid[0:h, 0:w].astype("f4")
    fx, fy = (cv.remap(go[..., i].astype("f4"), X / 16, Y / 16, cv.INTER_LINEAR, borderMode=cv.BORDER_REPLICATE) for i in (0, 1))
    out = np.zeros((h, w, 3), "f4")
    for s in (np.arange(n) + 0.5) / n - 0.5:
        cv.accumulate(cv.remap(im, X + fx * float(s), Y + fy * float(s), cv.INTER_LINEAR, borderMode=cv.BORDER_REPLICATE), out)
    return (out / n + 0.5).astype("u1")
