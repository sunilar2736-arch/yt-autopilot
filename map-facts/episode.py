from art import *


class Episode(Paint):
    def __init__(self, lang="en", width=1080):
        super().__init__(width)
        self.zh = lang == "zh"
        self.lang = lang
        self.data = json.loads((A / (lang + ".json")).read_text())
        self.e = self.data["events"]
        self.duration = self.data["duration"]
        self.voice = A / (lang + ".flac")
        self.coasts = list(np.load(A / "coasts.npz").values())
        self.caps = self.data["captions"]
        self.hits = [
            self.e[i]
            for i in [
                1,
                2,
                3,
                4,
                5,
                7,
                8,
                9,
                10,
                11,
                12,
                13,
                14,
                15,
                16,
                17,
                18,
                19,
                20,
                21,
                22,
                23,
                24,
                25,
                26,
                28,
                29,
                30,
            ]
        ]
        self.whoosh = [self.e[i] for i in (2, 5, 7, 10, 12, 14, 24, 27, 29)]

    def L(self, a, b):
        return b if self.zh else a

    def world(self, t):
        e = self.e
        L = self.L
        v = S(t, e[2] - 0.25, 0.66)
        u = S(t, e[4] + 0.1, e[5] - e[4] + 0.23)
        k = (0.326 - 0.014 * v + 0.012 * sin(t * 2)) * exp(1.75 * u)
        x = 540 + (1 - v) * 172
        y = 873 + 65 * (1 - v) + 40 * sin(t * 1.2)
        self.rect(0, 0, 1080, 1920, 0x040A17)
        self.pic("bering.jpg", x - 2400 * k, y - 2400 * k, k)
        self.vignette()
        for i, (nm, xx, yy) in enumerate(
            [
                (L("ALASKA", "阿拉斯加"), 0.145, 0.04),
                (L("RUSSIA", "俄罗斯"), -0.31, -0.035),
            ]
        ):
            start = e[3 + i]
            d = t - start
            k1 = 1 - S(t, e[5] - 0.62, 0.23)
            if d <= 0 or k1 <= 0:
                continue
            X = x + xx * k * 2400
            Z = y + yy * k * 2400
            self.pop(d, X, Z - 100, k1 * 0.84)
            self.flag(0, -14, i == 0)
            self.text(nm, 0, 89, 53, W, 2)
            self.end()
        if t >= e[2]:
            p = S(t, e[2], 0.28)
            self.dot(x, y, 13 * p, Y)
            self.dot(
                x, y, (30 + 35 * ((t - e[2]) % 0.8)) * p, Y, 1 - (t - e[2]) % 0.8, 5
            )

    def region(self, t):
        e = self.e
        L = self.L
        d = t - e[5]
        q = S(t, e[7] - 0.27, 0.76)
        k = (1.39 + 0.2 * S(d, 0, 2.8)) * exp(0.47 * q)
        z = 1.76 + 0.09 * sin(d * 1.25)
        self.pic("bering.jpg", 540 - 2400 * z, 902 - 2400 * z, z)
        self.vignette()
        self.rect(0, 0, 1080, 1920, K, 0.21)
        self.tag(d - 0.04, L("RUSSIA", "俄罗斯"), 185, 490, 52, W, 282, 1 - q)
        self.tag(d - 0.21, L("ALASKA", "阿拉斯加"), 875, 554, 52, W, 280, 1 - q)
        rad = 276 * spring(d + 0.04) + 797 * q
        x = 540
        y = 912
        self.line(759, 1125, 1114, 1520, 0x030811, 112, 1 - q, 6)
        self.line(759, 1125, 1114, 1520, 0x384455, 87, 1 - q)
        self.line(775, 1121, 1106, 1496, 0x78869A, 14, 1 - q)
        self.dot(x, y, rad + 20, 0x071827, 1, 29)
        self.dot(x, y, rad + 13, 0xC4D2DF, 1, 11)
        self.c.save()
        self.c.clipRRect(
            sk.RRect.MakeRectXY(
                sk.Rect.MakeXYWH(x - rad, y - rad, rad * 2, rad * 2), rad, rad
            ),
            True,
        )
        self.pic("region.jpg", x - 1026 * k, y - 1739 * k, k)
        for i in range(2):
            X = x + (-54 if not i else 58) * k
            Y0 = y + (-14 if not i else 31) * k
            d1 = d - 0.16 * i
            if d1 > 0:
                self.dot(X, Y0, (71 if not i else 48) * k * spring(d1), Y, 1 - q, 5)
        self.c.restore()
        if q < 1:
            self.tag(
                t - e[6] + 0.12,
                L("Bering Strait", "白令海峡"),
                540,
                325,
                84,
                Y,
                850,
                1 - q,
            )

    def ice(self, k, px, py, cx=540, cy=880):
        self.pic("ice.jpg", cx - k * (1100 + px), cy - k * (1400 + py), k)
        self.vignette()
        return lambda x, y: (cx + k * (x - px), cy + k * (y - py))

    def lineID(self, x, d, a=1):
        if d <= 0:
            return
        l = -55 + 2050 * S(d, 0, 0.7)
        self.line(x, -50, x, l, 0xFFB809, 12, 0.44 * a, 18)
        for y in np.arange(-120 + ((self.t * 21) % 65), l, 65):
            self.line(
                x, y, x, min(y + 38, l), Y, 8, a * (0.19 if 1290 < y < 1420 else 1)
            )

    def mark(self, P, k, i, v=1):
        self.outline(
            self.coasts[i] * k + P(0, 0), [0xFF7261, 0x55CEFF][i], v, 4, 0.19, 10
        )

    def islands(self, t, cover=False):
        e = self.e
        L = self.L
        intro = t < e[2]
        last = t >= e[27]
        d = t - e[7]
        tight = S(d, 0.25, 0.74) * (1 - S(t, e[9] - 0.35, 0.73))
        left = S(t, e[9] - 0.35, 0.73) * (1 - S(t, e[10] - 0.47, 0.7))
        ruler = S(t, e[10] - 0.31, 0.49) * (1 - S(t, e[12] - 0.28, 0.4))
        k = 1.07 + 0.085 * sin(t * 0.71) + 0.59 * tight + 0.27 * left + 0.29 * ruler
        px = 541 + tight * 233 - left * 126
        py = 513 + tight * 162 - left * 35 + ruler * 56
        if intro or last or cover:
            k = 1.09 + 0.085 * sin(0.88 * t)
            px = 529
            py = 514
        if cover:
            k = 1.19
            py = 431
        if intro and not cover:
            k += 0.12 * (1 - S(t, 0, 0.85))
            k *= 1 - 0.28 * S(t, e[2] - 0.71, 0.72)
        P = self.ice(k, px, py)
        X = P(620, 0)[0]
        if intro or last or cover:
            for i in range(2):
                self.mark(P, k, i, 0.93)
            self.lineID(X, 1, 0.82)
            if cover:
                self.text(L("YOU CAN SEE", "在这里能看见"), 540, 329, 103, W, 2, mx=925)
                self.text(L("TOMORROW", "明天"), 540, 489, 164, Y, 2, mx=960)
                for i, (x, y) in enumerate([(306, 978), (852, 1201)]):
                    self.flag(x, y, i == 1, 1.21)
                self.arrow(777, 1123, 496, 973, 1, Y, -88, 14)
                self.text(L("3.8 km", "3.8 公里"), 540, 1485, 116, W, 2)
                self.text(
                    L("Up to 21 hours apart", "最多相差 21 小时"), 540, 1602, 74, Y, 2
                )
                return
            a = t + 0.13 if intro else t - e[27]
            v = 1 - S(t, e[2] - 0.74, 0.24) if intro else 1 - S(t, e[29] - 0.32, 0.24)
            if v > 0:
                p = P(793, 627)
                q = P(383, 435)
                self.pop(a + 0.09, *p, v * 0.91)
                self.flag(0, 0, True, 1.19)
                self.end()
                self.arrow(
                    p[0] - 32,
                    p[1] - 94,
                    q[0] + 28,
                    q[1] - 39,
                    S(a, 0.14, 0.49) * v,
                    Y,
                    -94,
                    12,
                )
                self.tag(a + 0.04, L("TOMORROW", "明天"), 320, 432, 86, Y, 524, v)
                self.tag(a + 0.43, L("TODAY", "今天"), 822, 1220, 60, W, 320, v)
                if a > 1.14 and not last:
                    self.tag(a - 1.14, L("Alaska", "阿拉斯加"), 841, 703, 58, W, 370, v)
            return
        for i in (1, 0):
            v = S(t, e[9 - i], 0.27)
            self.mark(P, k, i, v)
            dt = t - e[9 - i]
            q = 1 - S(t, e[10] - 0.46, 0.24)
            if i:
                q *= 1 - S(t, e[9] - 0.46, 0.23)
            if dt > 0 and q:
                x, y = P(*[(360, 445), (793, 671)][i])
                self.pop(dt, x, y, q)
                self.flag(0, 0, bool(i), 1.08)
                self.end()
                if (i and t < e[9] - 0.33) or not i:
                    self.tag(
                        dt + 0.19,
                        [
                            L("Big Diomede", "大代奥米德岛"),
                            L("Little Diomede", "小代奥米德岛"),
                        ][i],
                        540,
                        431,
                        89,
                        W,
                        870,
                        q,
                    )
                    self.tag(
                        dt + 0.55,
                        [L("RUSSIA", "俄罗斯"), L("ALASKA, USA", "美国 · 阿拉斯加")][i],
                        540,
                        530,
                        48,
                        Y,
                        730,
                        q,
                    )
        if e[10] - 0.24 <= t < e[12]:
            u = 1 - S(t, e[12] - 0.4, 0.29)
            x, y = P(460, 568)
            xx, yy = P(700, 647)
            r = S(t, e[10], 0.8)
            X = x + (xx - x) * r
            Z = y + (yy - y) * r
            self.line(x, y, X, Z, W, 6, u)
            self.dot(x, y, 11, W, u)
            self.dot(X, Z, 11, W, u)
            self.dot(X, Z, 23, W, 0.45 * u, 3)
            p = S(t, e[10] + 0.32, e[11] - e[10] + 0.35)
            s = f"{3.8 * p:.1f} " + L("km", "公里")
            self.tag(t - e[10] - 0.5, s, 634, 468, 114, Y, 647, u)
            if p > 0.94:
                self.tag(
                    t - e[11] - 0.65,
                    L("2.4 miles", "约 2.4 英里"),
                    634,
                    582,
                    49,
                    W,
                    500,
                    u,
                )
        if t >= e[12] - 0.13:
            self.lineID(X, t - e[12] + 0.13)
            v = 1 - S(t, e[14] - 0.44, 0.29)
            if v:
                self.tag(
                    t - e[13] + 0.23,
                    L("International", "国际日期"),
                    540,
                    406,
                    78,
                    W,
                    860,
                    v,
                )
                self.tag(
                    t - e[13] + 0.01, L("Date Line", "变更线"), 540, 523, 112, Y, 784, v
                )
                self.arrow(613, 608, X, 741, S(t, e[13] + 0.17, 0.6) * v, W, -18, 8)

    def watch(self, x, y, h, m, col, k):
        self.layer(x, y, k)
        self.dot(0, 10, 157, K, 0.75, 0, 15)
        self.dot(0, 0, 157, W)
        self.dot(0, 0, 150, col)
        self.dot(0, 0, 132, 0xFFFCF1)
        for i in range(60):
            r = 103 if i % 5 == 0 else 119
            v = i * pi / 30
            self.line(
                sin(v) * r,
                cos(v) * r,
                sin(v) * 124,
                cos(v) * 124,
                K,
                7 if i % 5 == 0 else 2,
            )
        for a, r, w in [((h + m / 60) * pi / 6, 69, 16), (m * pi / 30, 99, 10)]:
            self.line(0, 0, r * sin(a), -r * cos(a), K, w)
        self.dot(0, 0, 13, col)
        self.end()

    def fire(self, d):
        for k, (x, y, p) in enumerate(
            [
                (316, 409, 0),
                (134, 722, 0.22),
                (434, 855, 0.39),
                (154, 330, 0.68),
                (337, 509, 1.18),
            ]
        ):
            v = (d - p) / 1.27
            if not 0 < v < 1:
                continue
            for j in range(29):
                r = (117 + 73 * sin(j * 47.2) ** 2) * (1 - (1 - v) ** 3)
                a = j * 2.4
                xx = x + r * cos(a)
                yy = y + r * sin(a) + v * v * 117
                self.line(
                    xx,
                    yy,
                    xx - 19 * cos(a) * (1 - v),
                    yy - 19 * sin(a) * (1 - v),
                    [Y, W, 0xFF8361][j % 3],
                    5 * (1 - v) + 1,
                    1 - v**2,
                )

    def clocks(self, t):
        e = self.e
        L = self.L
        d = t - e[14]
        n = t - e[22]
        sumup = t - e[24]
        summer = t - e[26]
        a = S(n, -0.23, 0.38)
        u = S(sumup, -0.27, 0.54)
        p = S(t, e[15] - 0.2, 0.37)
        tick = S(t, e[21] + 0.21, e[22] - e[21] - 0.18)
        k = 0.99 + 0.08 * sin(d * 0.48)
        P = self.ice(k, 606, 516, 540, 870)
        self.rect(0, 0, 541, 1920, 0x70202F, 0.21)
        self.rect(540, 0, 540, 1920, 0x003976, 0.28)
        self.lineID(540, 2, 0.85)
        if n > 0:
            self.fire(n)
        for i, x in enumerate((277, 803)):
            col = [R, B][i]
            v = d - 0.16 * (1 - i)
            tm = t - e[19 - 2 * i]
            act = S(t, e[18 - 2 * i] - 0.24, 0.32)
            name = [
                L("Big Diomede", "大代奥米德岛"),
                L("Little Diomede", "小代奥米德岛"),
            ][i]
            y = 818 + 7 * sin(t * 2 + i) + 58 * u
            if v <= 0:
                continue
            sm = S(summer, -0.1, 0.32)
            shine = S(t, e[18 - 2 * i] - 0.15, 0.33) * (
                1 - S(t, e[20 if not i else 18] - 0.4, 0.29)
            )
            if shine > 0:
                self.dot(x, y, 166 + 5 * sin(t * 5), Y, shine, 9)
            self.pop(v, x, y, 1 - 0.14 * u)
            self.watch(
                0, 0, (2 + sm if i else 11), 59 + tick, col, 1 + 0.08 * sin(pi * act)
            )
            self.end()
            self.pop(v + 0.01, x, 524 + 87 * u, 0.85)
            self.flag(0, 0, i)
            self.end()
            self.tag(v, name, x, 616 + 80 * u, 48, W, 428)
            date = [
                L("JAN 1", "1 月 1 日") if n >= 0 else L("DEC 31", "12 月 31 日"),
                L("DEC 31", "12 月 31 日"),
            ][i]
            if p and u < 1:
                self.layer(x, 345, (1 - u) * p * (1 if i else (1 + 0.18 * sin(pi * a))))
                self.rect(-162, -58, 324, 122, 0x01121D, 0.45, 22, 0, 10)
                self.rect(-162, -61, 324, 122, Y if n >= 0 and not i else W, 1, 22)
                self.text(date, 0, -2, 65, K, 2, mx=299, sh=False)
                self.end()
            if e[15] < t < e[22]:
                sec = S(t, e[21], e[22] - e[21])
                phase = 2 * pi * (sec - 1) if t >= e[21] else -0.105
                self.line(x, y, x + 111 * sin(phase), y - 111 * cos(phase), col, 3)
                self.dot(x, y, 8, col)
            if tm > 0:
                label = (
                    ("04:00" if summer > 0 else "03:00" if n >= 0 else "02:59")
                    if i
                    else ("00:00" if n >= 0 else "23:59")
                )
                self.tag(
                    tm,
                    x=x,
                    y=1066 + 19 * u,
                    s=label,
                    sz=96,
                    col=Y
                    if (n >= 0 and t < e[23] and i == 0)
                    or (t >= e[23] and sumup < 0 and i)
                    else W,
                    mx=402,
                    k=1 + 0.11 * sin(pi * a),
                )
            if sumup > 0:
                self.tag(
                    sumup - 0.13 - i * 0.12,
                    ["UTC+12", "UTC−8" if summer >= 0 else "UTC−9"][i],
                    x,
                    1195,
                    51,
                    ICE,
                    366,
                )
        if e[20] <= t < e[21]:
            self.tag(t - e[20], L("Same year", "同一年"), 540, 1213, 70, Y)
        if e[21] <= t < e[22]:
            self.tag(t - e[21], L("+1 minute", "再过一分钟"), 540, 1213, 70, Y)
        if e[25] < t < e[26]:
            self.tag(
                t - e[25], L("Daylight saving?", "换成夏令时？"), 540, 1518, 53, Y, 754
            )
        if sumup >= 0:
            self.rect(86, 235, 908, 263, K, 0.8 * u, 46, 0, 25)
            self.tag(
                sumup,
                L(
                    "20 hours" if summer >= 0 else "21 hours",
                    "20 小时" if summer >= 0 else "21 小时",
                ),
                540,
                321,
                134,
                Y,
                790,
                1 + 0.105 * sin(pi * S(summer, 0, 0.28)),
            )
            self.tag(
                sumup - 0.21,
                L(
                    "Alaska daylight time" if t >= e[26] else "Alaska standard time",
                    "阿拉斯加夏令时" if t >= e[26] else "阿拉斯加标准时间",
                ),
                540,
                444,
                49,
                W,
                820,
            )

    def real(self, t):
        L = self.L
        d = t - self.e[29]
        a = t - self.e[30]
        q = S(d, -0.1, 0.48)
        self.ice(0.98, 550, 533)
        self.rect(0, 0, 1080, 1920, K, 0.31 * q)
        self.layer(
            540, 878 + 170 * (1 - q), 0.68 + 0.34 * q + 0.05 * S(d, 0, 4), -9 + 7 * q
        )
        self.rect(-462, -357, 924, 737, K, 0.67, 15, 0, 25)
        self.rect(-462, -357, 924, 732, W, 1, 12)
        self.pic("west.jpg", -444, -339, 888 / 731)
        self.end()
        self.arrow(695, 380, 573, 585, S(d, 0.43, 0.45), Y, 13, 12)
        self.tag(
            d - 0.3,
            L("Big Diomede", "大代奥米德岛") if a < 0 else L("Tomorrow.", "明天。"),
            498,
            300,
            88 if a < 0 else 122,
            W if a < 0 else Y,
            876,
            1 + 0.085 * sin(pi * S(a, 0, 0.3)),
        )
        self.text(
            L(
                "View from Little Diomede  /  U.S. Army",
                "摄于小代奥米德岛  /  美国陆军",
            ),
            540,
            1534,
            35,
            W,
            0,
            q,
            835,
        )

    def frame(self, t, cover=False):
        self.begin(t)
        e = self.e
        if cover:
            self.islands(0.75, True)
        elif e[2] - 0.29 <= t < e[5]:
            self.world(t)
        elif e[5] <= t < e[7] + 0.31:
            self.region(t)
        elif e[14] <= t < e[27]:
            self.clocks(t)
        elif t >= e[29]:
            self.real(t)
        else:
            self.islands(t)
        if not cover:
            for idx in [2, 5, 7, 14, 27, 29]:
                dt = t - e[idx] - {2: -0.29, 7: 0.31}.get(idx, 0)
                if abs(dt) < 0.147:
                    v = 1 - ease(abs(dt) / 0.147)
                    im = self.s.makeImageSnapshot()
                    for i in range(1, 5):
                        k = 1 + i * 0.03 * v
                        self.pic(
                            im,
                            540 * (1 - k),
                            879 * (1 - k),
                            k * 1080 / self.width,
                            0.145 * v,
                        )
                    self.rect(0, 0, 1080, 1920, ICE, 0.1 * v)
            self.cap(self.caps)
        return self.finish()
