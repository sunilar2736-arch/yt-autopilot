import numpy as np, subprocess as sp, math

sr = 48000


def mix(m, path):
    rng = np.random.default_rng(111)
    N = round(m.duration * sr)
    voice = np.frombuffer(
        sp.check_output(
            [
                "ffmpeg",
                "-v",
                "error",
                "-i",
                str(m.voice),
                "-ar",
                str(sr),
                "-ac",
                "1",
                "-af",
                "highpass=f=78,acompressor=threshold=0.11:ratio=2:attack=8:release=90",
                "-f",
                "f32le",
                "-",
            ]
        ),
        np.float32,
    )
    v = np.zeros(N)
    v[: min(len(voice), N)] = voice[:N]
    v *= 0.121 / max(np.mean(v * v) ** 0.5, 0.001)
    bed = np.zeros((N, 2))
    fx = np.zeros_like(bed)

    def note(pos, d, hz, amp, kind=0, pan=0):
        i = max(0, round(sr * pos))
        n = min(N - i, int(d * sr))
        if n <= 0:
            return
        t = np.arange(n) / sr
        u = t / d
        p = t * math.tau * hz
        env = np.minimum(t / 0.009, 1) * np.minimum((d - t) * 30, 1)
        z = np.sin(p)
        if kind == 0:
            z = (np.sin(p) + 0.45 * np.sin(p * 1.003) + 0.18 * np.sin(2 * p)) * np.sin(
                np.pi * u
            ) ** 0.72
        if kind == 1:
            z = (
                np.sin(p) + 0.37 * np.sin(2.008 * p) + 0.18 * np.sin(3.02 * p)
            ) * np.exp(-u * 5)
        if kind == 2:
            z = np.sin(p + 17 * (1 - np.exp(-52 * t))) * np.exp(-u * 6)
        if kind == 3:
            z = (
                np.convolve(rng.normal(size=n), np.ones(23) / 5, "same")
                * np.sin(np.pi * u) ** 3
            )
        if kind == 4:
            z = (rng.normal(size=n) * 0.38 + z) * np.exp(-11 * u)
        dst = bed if kind < 2 else fx
        dst[i : i + n] += amp * (env * z)[:, None] * np.array([1 - pan, 1 + pan])

    def f(n):
        return 440 * 2 ** ((n - 69) / 12)

    chords = [
        [38, 50, 57, 60, 65, 76],
        [34, 46, 53, 60, 62, 69],
        [41, 48, 57, 64, 67, 72],
        [36, 48, 55, 62, 64, 67],
    ]
    beat = 0.5
    for j, pos in enumerate(np.arange(0, m.duration, 4 * beat)):
        ch = chords[j % 4]
        for i, num in enumerate(ch[:5]):
            note(pos, 2.46, f(num), 0.017 if i == 0 else 0.0065, 0, 0.31 * (-1) ** i)
        for i, step in enumerate([0, 0.75, 1.5]):
            n = ch[[3, 4, 5, 4][(i + j) % 4]]
            note(pos + step, 1.15, f(n), 0.022, 1, 0.45 * sin(j + i))
            note(pos + step + 0.29, 0.6, f(n), 0.005, 1, -0.5)
        for off in [0, 1]:
            note(pos + off, 0.28, 51, 0.052, 2)
            note(pos + off + 0.5, 0.11, 2300, 0.019, 4, 0.4)
    for i, p in enumerate(m.hits):
        note(p + 0.035, 0.22, [230, 410, 335, 518][i % 4], 0.088, 2, 0.21 * (-1) ** i)
    for p in m.whoosh:
        note(p - 0.25, 0.54, 0, 0.039, 3)
    if hasattr(m, "e"):
        for pos in np.arange(m.e[14], m.e[22], 0.5):
            note(pos, 0.098, 1280, 0.122, 4)
        for i, num in enumerate([74, 81, 86, 90, 93]):
            note(m.e[22] + i * 0.088, 2, f(num), 0.068, 1, 0.4 * sin(i))
        for i, num in enumerate([81, 76, 74]):
            note(m.e[30] + 0.28 * i, 1.46, f(num), 0.048, 1)
    lev = np.sqrt(np.mean(v[: N // 960 * 960].reshape(-1, 960) ** 2, axis=1))
    duck = np.interp(
        np.arange(N),
        np.arange(len(lev)) * 960,
        np.convolve(np.clip(lev * 12, 0, 1), np.ones(14) / 14, "same"),
    )
    y = bed * (1.1 - 0.46 * duck[:, None]) + fx + v[:, None]
    y[-19200:] *= np.linspace(1, 0, 19200)[:, None]
    sp.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-y",
            "-f",
            "f32le",
            "-ar",
            "48000",
            "-ac",
            "2",
            "-i",
            "-",
            "-af",
            "loudnorm=I=-15:TP=-1.6:LRA=8",
            "-ar",
            "48000",
            str(path),
        ],
        input=y.astype("f").tobytes(),
        check=True,
    )


from math import sin
