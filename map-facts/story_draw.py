"""Draw a narrated story on the globe. The camera never stops: it dives, orbits, follows and pulls back."""

from concurrent.futures import ThreadPoolExecutor
from story import *
from camera import View, ground, smear, fit, mix as blend, ease as glide, texture, unit

MOVES = ("orbit", "dive", "follow", "pullback", "top")
NUM = re.compile(r"\d[\d,]*(?:\.\d+)?")


def great(a, b, n=60):
    p, q = unit(*a), unit(*b)
    w = math.acos(float(np.clip(p @ q, -1, 1)))
    u = np.linspace(0, 1, n)[:, None]
    v = (np.sin((1 - u) * w) * p + np.sin(u * w) * q) / max(math.sin(w), 1e-6)
    return v, w


def lonlat(v):
    v = v / np.linalg.norm(v)
    return math.degrees(math.atan2(v[1], v[0])), math.degrees(math.asin(v[2]))


def bearing(a, b):
    (x, y), (X, Z) = np.radians(a), np.radians(b)
    return math.degrees(math.atan2(math.sin(X - x) * cos(Z), cos(y) * math.sin(Z) - math.sin(y) * cos(Z) * cos(X - x)))


class Story(Paint):
    def __init__(self, j, width=720, voice="en-US-AndrewNeural", take=None):
        super().__init__(width)
        self.j = j
        self.zh = j.get("lang") == "zh"
        validate(j)
        if take:
            from voice import read_take
            self.voice, self.caps, self.hits = read_take(take, [s["line"] for s in j["scenes"]], self.zh)
        else:
            self.voice, self.caps, self.hits = asyncio.run(
                narrate(j["scenes"], "zh-CN-YunxiNeural" if self.zh else voice, Path.home() / ".cache/map-facts"))
        self.duration = float(sp.check_output(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(self.voice)])) + 0.5
        self.whoosh = [max(0.02, h - 0.12) for h in self.hits]
        texture()
        self.world = bool(j.get("world"))
        self.center = tuple(j["center"])
        self.parts = [] if self.world else [p for p in land(j["country"])][:40]
        if self.parts:
            p = self.parts[0]
            self.west, self.south = p.min(0)
            self.east, self.north = p.max(0)
            self.hull = p[:: max(1, len(p) // 160)]
        else:
            self.hull = np.array([pt for s in j["scenes"] for pt in s.get("points", [])] or [self.center], "f8")
        self.pool, self.jobs = ThreadPoolExecutor(min(6, os.cpu_count() or 2)), {}
        self.shots = [self.plan(i, s) for i, s in enumerate(j["scenes"])]

    # ---------- camera ----------
    def plan(self, i, s):
        """One scene -> a function of its own progress q (0..1) that returns a camera state."""
        mode, side = s["mode"], 1 if i % 2 else -1
        c = s.get("camera", {})
        zoom = float(c.get("zoom", 1))
        pts = np.array(s.get("points") or self.hull, "f8")
        base = lambda lon, lat, r, p, h: dict(lon=lon, lat=lat, r=min(9000, max(430, r * zoom)), pitch=c.get("pitch", p), heading=c.get("heading", 0) + h)
        move = c.get("move") or {"target": "orbit", "outline": "orbit", "height": "follow", "width": "follow", "pin": "dive", "cross": "top", "route": "follow"}[mode]
        ce = self.center
        if mode == "route" or (len(pts) == 2 and move == "follow"):
            a, b = pts[0], pts[1]
            path, ang = great(a, b)
            mid = lonlat(path[30])
            b0 = bearing(a, b)
            lean = max(-34, min(34, (b0 + 90) % 180 - 90)) * 0.6
            wide = base(*mid, 1, 30, lean)
            wide["r"] = fit(pts, wide) * 0.96
            close = min(5200, max(wide["r"] * 1.25, min(wide["r"] * 2.1, 2600)))

            def f(q):
                u = glide(q / 0.66)
                lon, lat = lonlat(path[int(round(u * 59))] if u in (0, 1) else path[int(u * 59)] * (1 - u * 59 % 1) + path[min(59, int(u * 59) + 1)] * (u * 59 % 1))
                near = dict(lon=lon, lat=lat, r=close * exp(-0.35 * sin(pi * u)), pitch=50, heading=lean + side * 10 * (1 - 2 * u))
                return blend(near, {**wide, "heading": lean + side * 9 * (q - 0.8)}, glide((q - 0.6) / 0.32))
            return f
        if move in ("dive", "top") and mode in ("pin", "cross"):
            m = pts.mean(0) if len(pts) > 1 else pts[0]
            far = base(*m, 1, 20, side * 12)
            far["r"] = min(2300, fit(self.hull, {**far, "lon": ce[0], "lat": ce[1]}) * 1.05)
            if len(pts) > 1:
                r = fit(pts, {**far, "pitch": 40})
            else:
                r = min(5400, max(3000, far["r"] * 1.9))
            p = c.get("pitch", 52 if move == "dive" else 14)
            return lambda q: dict(lon=m[0], lat=m[1], pitch=p - 8 * q, heading=far["heading"] + side * 34 * q,
                                  r=blend(far, {**far, "r": r * zoom}, glide(q / 0.5))["r"] * (1 + 0.08 * q))
        if mode in ("height", "width") and move == "follow":
            tall = mode == "height"
            edge = self.rail(mode)
            full = base(*ce, 1, 26, 0)
            full["r"] = fit(self.hull, full) * 0.95
            near = fit(self.hull, full) * 1.62

            def f(q):
                u = glide(q / 0.6)
                lon, lat = edge[0] + (edge[1] - edge[0]) * u
                k = 0.45          # keep the country in frame while following its edge
                lon, lat = lon + (ce[0] - lon) * k, lat + (ce[1] - lat) * k
                a = dict(lon=lon, lat=lat, r=near * zoom, pitch=c.get("pitch", 50), heading=(side * 14 * (1 - u)) if tall else 30 - 44 * u)
                return blend(a, {**full, "heading": side * 5 * (q - 0.8)}, glide((q - 0.56) / 0.34))
            return f
        # orbit / pullback / top on the focus area
        p = 10 if move == "top" else 26 if mode == "outline" else 47
        swing = 18 if mode == "outline" else 58
        h0 = side * swing * 0.5
        cam = base(*ce, 1, p, h0)
        r = fit(self.hull, cam) if len(self.hull) > 1 else 3000
        if move == "pullback":                       # leave the ground and end on the whole planet
            out = dict(cam, r=max(560, min(900, r * 0.5)), pitch=6, heading=cam["heading"] - side * swing)
            return lambda q: blend(dict(cam, r=min(9000, r * zoom), heading=cam["heading"] - side * swing * 0.5 * q), out, glide((q - 0.3) / 0.75))
        return lambda q: dict(cam, r=min(9000, r * zoom * (0.9 + 0.2 * q)),
                              pitch=cam["pitch"] + 6 * sin(pi * q), heading=cam["heading"] - side * swing * q)

    def rail(self, mode):
        """The draped line a height or width arrow runs along."""
        if mode == "height":
            return np.array([[self.west, self.south], [self.west, self.north]])
        return np.array([[self.west, self.south], [self.east, self.south]])

    def state(self, t):
        i = max(0, int(np.searchsorted(self.hits, t, side="right")) - 1)
        ends = [*self.hits[1:], self.duration]
        local = lambda k, at: self.shots[k]((at - self.hits[k]) / max(0.4, ends[k] - self.hits[k]))
        now = local(i, t)
        d = t - self.hits[i]
        if i == 0:
            u = glide(d / min(2.5, 0.62 * ends[0]))
            c = now
            space = dict(lon=c["lon"] - 96, lat=c["lat"] * 0.25 - 6, r=505, pitch=0, heading=-14)
            return blend(space, c, u)
        cut = min(1.25, 0.5 * (ends[i] - self.hits[i]))
        if d >= cut:
            return now
        old, u = local(i - 1, t), glide(d / cut)
        s = blend(old, now, u)
        gap = math.acos(float(np.clip(unit(old["lon"], old["lat"]) @ unit(now["lon"], now["lat"]), -1, 1)))
        hop = min(1.3, gap * min(old["r"], now["r"]) / 900)      # long moves rise before they land
        s["r"] *= exp(-hop * sin(pi * u))
        s["pitch"] += 7 * sin(pi * u)
        return s

    def still(self, t):
        """Camera and ground picture at t, with motion blur on the fast moves."""
        cam = self.state(t)
        v = View(**cam)
        im = ground(v, self.width)
        if t > 0.02:
            im = smear(im, v, *(View(**self.state(max(0, t + k / 120))) for k in (-1, 1)))
        return cam, im

    def ahead(self, t, fps=30):
        """Draw the next few grounds in threads; numpy and OpenCV run outside Python's lock."""
        key = round(t * fps * 1000)
        for k in range(8):
            q = t + k / fps
            if q < self.duration and (n := round(q * fps * 1000)) not in self.jobs:
                self.jobs[n] = self.pool.submit(self.still, q)
        for n in [n for n in self.jobs if n < key]:
            self.jobs.pop(n)
        return self.jobs.pop(key).result()

    # ---------- drawing on the ground ----------
    def poly(self, lon, lat, alt=0.0):
        xy, ok = self.v.put(lon, lat, np.full(len(lon), alt))
        return xy, ok

    def ribbon(self, pts3, prog, col=Y, w=10, shade=True):
        """A line in space with an arrow head. pts3 are points already lifted off the globe."""
        n = max(2, int(round(len(pts3) * cl(prog))))
        if prog <= 0:
            return None
        xy, ok = self.v.xyz(pts3[:n])
        if shade:
            g, _ = self.v.xyz(pts3[:n] / np.linalg.norm(pts3[:n], axis=1)[:, None])
            self.stroke(g, K, 0.45, w * 1.3, 5)
        xy = xy[ok] if ok.any() else xy
        if len(xy) < 2:
            return None
        self.stroke(xy, K, 0.55, w * 1.7, 4)
        self.stroke(xy, col, 1, w)
        x, y = xy[-1]
        back = xy[max(0, len(xy) - 5)]
        v = math.atan2(y - back[1], x - back[0])
        r = w * 3.1 * min(1, prog * 6)
        head = np.array([[x - r * cos(v + a), y - r * sin(v + a)] for a in (-0.55, 0.55)])
        self.stroke(np.array([head[0], [x, y], head[1]]), col, 1, w)
        return x, y

    def stroke(self, xy, col, a, w, blur=0, close=False):
        p = sk.Path()
        p.addPoly(list(map(tuple, xy.tolist())), close)
        self.c.drawPath(p, pen(col, a, w, blur))

    def slab(self, lift, glow=1.0):
        """Raise the country out of the map: shadow, side walls, then its own satellite skin on top."""
        alt = lift * 78 / self.r
        for i, p in enumerate(self.parts):
            q = p[:: max(1, len(p) // (900 if i == 0 else 260))]
            base, ok = self.poly(q[:, 0], q[:, 1])
            if not ok.all() or base[:, 0].max() < -60 or base[:, 0].min() > 1140 or base[:, 1].max() < -60 or base[:, 1].min() > 1980:
                continue
            if i and np.ptp(base, axis=0).max() < 5:
                continue
            path = sk.Path()
            size = min(1.0, np.ptp(base, axis=0).max() / 170)      # small islands rise less
            up = alt * size
            top, _ = self.poly(q[:, 0], q[:, 1], up)
            if i < 8:
                path.addPoly(list(map(tuple, (base + [10 * lift, 15 * lift]).tolist())), True)
                self.c.drawPath(path, pen(0x00060F, 0.5 * lift, 0, 15))
            steps = max(3, int(24 * size))
            for k in range(steps):                       # side walls, dark at the foot and lit near the edge
                side = sk.Path()
                side.addPoly(list(map(tuple, (base + (top - base) * k / steps).tolist())), True)
                g = (k / steps) ** 1.6
                self.c.drawPath(side, pen(int(6 + 22 * g) << 16 | int(36 + 92 * g) << 8 | int(56 + 116 * g), 1))
            path = sk.Path()
            path.addPoly(list(map(tuple, top.tolist())), True)
            # skin: the ground picture, moved to the raised height
            c = q.mean(0)
            tri = np.array([c, c + [0.6, 0], c + [0, 0.6]])
            a, _ = self.poly(tri[:, 0], tri[:, 1])
            b, _ = self.poly(tri[:, 0], tri[:, 1], up)
            M = cv.getAffineTransform(a.astype("f4"), b.astype("f4"))
            self.c.save()
            self.c.clipPath(path, True)
            self.c.concat(sk.Matrix.MakeAll(*M[0], *M[1], 0, 0, 1))
            self.pic(self.earth, 0, 0, 1080 / self.width)
            self.c.restore()
            self.c.drawPath(path, pen(0x6FE3FF, 0.2 * glow))
            if i < 6:
                self.c.drawPath(path, pen(0x49DDFF, 0.75 * glow, 11, 7))
            self.c.drawPath(path, pen(0xD8F7FF, 0.98, 3.6 if size > 0.6 else 1.8))
        return alt

    def box(self, u, a=0.75):
        """The bounding box, drawn along real meridians and parallels."""
        n = 24
        w, e, s, t = self.west, self.east, self.south, self.north
        ring = np.vstack([np.stack((np.linspace(w, e, n), np.full(n, t)), 1), np.stack((np.full(n, e), np.linspace(t, s, n)), 1),
                          np.stack((np.linspace(e, w, n), np.full(n, s)), 1), np.stack((np.full(n, w), np.linspace(s, t, n)), 1)])
        m = max(2, int(len(ring) * cl(u)))
        xy, ok = self.poly(ring[:m, 0], ring[:m, 1], 4 / self.r)
        if ok.all():
            self.stroke(xy, K, 0.4, 9, 4)
            self.stroke(xy, W, a, 4)

    def pin(self, lon, lat, d, high=70):
        """A pin that drops in and stands on the ground."""
        if d <= 0:
            return
        k = spring(d)
        alt = np.array([0, high * (1 + 2.2 * max(0, 1 - d * 4)) / self.r])
        xy, ok = self.v.put(np.full(2, lon), np.full(2, lat), alt)
        if not ok[0]:
            return
        (x, y), (X, Z) = xy
        th = np.linspace(0, 2 * pi, 40)
        for ph in (0, 0.5):
            f = (d * 0.75 + ph) % 1
            rad = math.degrees((18 + 62 * f) / self.r)
            ring, good = self.poly(lon + rad * np.cos(th) / max(0.2, cos(math.radians(lat))), lat + rad * np.sin(th))
            if good.all():
                self.stroke(ring, Y, (1 - f) * 0.9, 5, close=True)
        self.line(x, y, X, Z, K, 13, 0.5, 4)
        self.line(x, y, X, Z, W, 6)
        self.dot(X, Z, 27 * k, K, 0.5, 0, 6)
        self.dot(X, Z, 25 * k, Y)
        self.dot(X, Z, 10 * k, K)

    def count(self, text, u):
        """Numbers in a label run up while the arrow draws."""
        m = NUM.search(text)
        if not m or u >= 1:
            return text
        s = m.group()
        dec = len(s.split(".")[1]) if "." in s else 0
        v = float(s.replace(",", "")) * cl(u)
        return text[: m.start()] + (f"{v:,.{dec}f}" if "," in s else f"{v:.{dec}f}") + text[m.end() :]

    # ---------- frames ----------
    def frame(self, t, cover=False):
        if cover:
            s = self.j["scenes"][0]
            cam = dict(lon=self.center[0], lat=self.center[1], r=1, pitch=36, heading=-16)
            cam["r"] = fit(self.hull, cam, (110, 970, 640, 1290)) if len(self.hull) > 1 else 2600
            idx, d = 0, 9
        else:
            idx = max(0, int(np.searchsorted(self.hits, t, side="right")) - 1)
            s, d = self.j["scenes"][idx], t - self.hits[idx]
            cam, im = self.ahead(t)
        if cover:
            im = ground(View(**cam), self.width)
        self.v, self.r = View(**cam), cam["r"]
        self.earth = sk.Image.fromarray(cv.cvtColor(im, cv.COLOR_BGR2RGBA), colorType=sk.kRGBA_8888_ColorType)
        self.begin(t)
        self.pic(self.earth, 0, 0, 1080 / self.width)
        dur = ([*self.hits[1:], self.duration][idx] - self.hits[idx]) if not cover else 4
        mode, u = s["mode"], S(d, 0.25, max(1.0, dur * 0.55))
        if self.parts:
            up = 1 if cover else S(t, min(1.7, 0.42 * self.hits[1]), 0.8) * (1 + 0.1 * sin(t * 1.6))
            self.slab(up, 0.85 + 0.15 * sin(t * 2.2))
        if cover:
            for sc in self.j["scenes"]:
                if sc["mode"] == "route":
                    self.arc(sc["points"], 1)
                    break
            self.shade()
            self.text(self.j["title"], 540, 300, 132, W, 2, mx=930)
            self.text(self.j["hook"], 540, 1490, 108, Y, 2, mx=930)
            return self.finish()
        if self.parts and mode in ("outline", "height", "width"):
            self.box(1 if mode != "outline" else S(d, 0.3, 1.3), 0.75 if mode == "outline" else 0.4)
        if mode in ("height", "width") and self.parts:
            (x, y), (X, Z) = self.rail(mode)
            g = np.linspace(0, 1, 70)[:, None]
            g = np.array([[x, y]]) * (1 - g) + np.array([[X, Z]]) * g
            self.ribbon(unit(g[:, 0], g[:, 1]) * (1 + 30 / self.r), u, Y, 12)
        if mode == "cross":
            for a, b in s.get("points", [self.center]):
                line = np.linspace(-88, 88, 120)
                xy, ok = self.poly(np.full(120, a), line, 4 / self.r)
                if ok.sum() > 1:
                    self.stroke(xy[ok], Y, 0.85, 6)
        if mode in ("pin", "cross"):
            for i, (a, b) in enumerate(s.get("points", [self.center])):
                self.pin(a, b, d - 0.35 - i * 0.22)
        if mode == "route":
            a, b = s["points"]
            self.pin(*a, d - 0.1)
            self.arc(s["points"], u)
            self.pin(*b, d - 0.25 - max(1.0, dur * 0.55) * 0.92)
        self.shade()
        self.tag(d + 0.02 if idx else d - 0.25, self.count(s["label"], u if mode in ("height", "width", "route") else 1), 540, 318, 104, Y if idx % 2 else W, 900)
        self.cap(self.caps)
        return self.finish()

    def arc(self, pts, u):
        path, w = great(*pts, 90)
        lift = np.sin(np.linspace(0, pi, 90)) * min(0.22, 0.16 * w + 0.004)
        self.ribbon(path * (1 + lift + 6 / self.r)[:, None], u, Y, 11)

    def shade(self):
        """Darken the top and bottom so titles and captions stay readable."""
        for y0, y1, a0, a1 in ((0, 560, 0.62, 0), (1180, 1920, 0, 0.6)):
            p = sk.Paint()
            p.setShader(sk.GradientShader.MakeLinear([(0, y0), (0, y1)], [color(0x01070F, a0), color(0x01070F, a1)]))
            self.c.drawRect(sk.Rect.MakeLTRB(0, y0, 1080, y1), p)
