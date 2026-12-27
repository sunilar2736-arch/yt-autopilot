"""New subjects: derive a reproducible story or load an agent's checked field notes."""

from art import *
from globe import globe, cv
from pathlib import Path
import re, hashlib, asyncio, tempfile

NE = "https://naturalearth.s3.amazonaws.com/50m_cultural/ne_50m_admin_0_countries.zip"


def country(topic):
    aliases = {
        "usa": "United States of America",
        "us": "United States of America",
        "united states": "United States of America",
        "uk": "United Kingdom",
        "uae": "United Arab Emirates",
        "turkey": "Turkey",
        "türkiye": "Turkey",
    }
    names = {
        **{k.lower(): k for k in DB},
        **{v[0]: k for k, v in DB.items()},
        **aliases,
    }
    t = topic.strip().lower()
    if t in names:
        return names[t]
    return next(
        (
            names[n]
            for n in sorted(names, key=len, reverse=True)
            if n
            and (
                n in t
                if ord(n[0]) > 1000
                else re.search(r"(?<!\w)" + re.escape(n) + r"(?!\w)", t)
            )
        ),
        None,
    )


def land(key):
    *_, regions = DB[key]
    lon = DB[key][1]
    parts = []
    for p in regions:
        v = np.array(p)
        v[:, 0] = lon + (v[:, 0] - lon + 180) % 360 - 180
        parts.append(v)
    return sorted(
        parts,
        key=lambda p: (
            abs(cv.contourArea(p.astype("f"))) * cos(np.mean(p[:, 1]) * pi / 180)
        ),
        reverse=True,
    )


def auto(key):
    p = land(key)[0]
    w, s = p.min(0)
    e, n = p.max(0)
    a, b = (e + w) / 2, (n + s) / 2
    ns = round((n - s) * 111.195)
    ew = round((e - w) * 111.195 * cos(b * pi / 180))
    tall = ns >= ew
    ratio = round(max(ns, ew) / max(1, min(ns, ew)), 1)
    name = {
        "United States of America": "the United States",
        "United Kingdom": "the United Kingdom",
        "Netherlands": "the Netherlands",
        "Philippines": "the Philippines",
    }.get(key, key)
    direc = "north to south" if tall else "east to west"
    r = f"{ratio:g}"
    longest = "taller" if tall else "wider"
    if ns < 45 or ew < 45 or n > 85 or (e - w) > 120:
        raise ValueError(
            "Small or polar feature: use an agent-checked story with a regional locator instead."
        )
    facts = [
        [
            "target",
            key,
            f"How well do you know the shape of {name}? Here is a test you can do with just a map.",
        ],
        [
            "outline",
            "Which way?",
            "Imagine drawing a box around this outline. Which side of the box would be longer?",
        ],
        [
            "outline",
            "One outline",
            "For a fair comparison, take the largest continuous patch on this map. Leave the separate pieces out.",
        ],
        [
            "height",
            f"≈ {ns:,} km",
            f"First find the top and bottom. The gap between those latitudes is about {ns} kilometers.",
        ],
        [
            "width",
            f"≈ {ew:,} km",
            f"Now take the western and eastern limits. Measure along the parallel halfway up the box. That gives about {ew} kilometers.",
        ],
        [
            "target",
            direc.capitalize(),
            f"So the longer side runs {direc}. It is roughly {r} times the length of the shorter side."
            if ratio > 1
            else "At this scale the sides are almost equal. The outline fits inside a nearly square box.",
        ],
        [
            "outline",
            f"{r}×" if ratio > 1 else "Almost square",
            f"Those are spans on a globe. They are not driving distances. Even the corners of the box can land out at sea.",
        ],
        [
            "target",
            key,
            f"Next time you see {name} on a flat map, try the same test. Does the shape look the way you remember it?",
        ],
    ]
    cams = {
        1: dict(move="top"),
        2: dict(heading=24, pitch=40),
        6: dict(heading=-30, pitch=44),
        7: dict(move="pullback"),
    }
    return dict(
        country=key,
        title=key,
        hook=("TALL OR WIDE?" if ratio > 1 else "A SQUARE?"),
        center=[a, b],
        sources=[NE, "https://ssd.jpl.nasa.gov/planets/phys_par.html"],
        calculation=dict(
            bbox=[w, s, e, n],
            north_south_km=ns,
            east_west_km=ew,
            rule="Largest ring by planar area × cos(mean latitude); 6371 km sphere. One degree = πR/180. Longitude scaled at middle latitude. Generalized outlines, not sovereign spans.",
        ),
        scenes=[
            dict(mode=m, label=l, line=v, source=[0, 1], **({"camera": cams[i]} if i in cams else {}))
            for i, (m, l, v) in enumerate(facts)
        ],
    )


def validate(j):
    if not j.get("title") or not j.get("hook"):
        raise ValueError("Provide cover title and hook")
    if j.get("world") and any(
        s["mode"] in ("height", "width", "outline") for s in j["scenes"]
    ):
        raise ValueError("World mode needs pins, routes or target labels.")
    assert (
        j["country"] in DB
        and len(j["center"]) == 2
        and -180 <= j["center"][0] <= 180
        and -90 <= j["center"][1] <= 90
    )
    assert 4 <= len(j["scenes"]) <= 14 and all(
        url.startswith("https://") for url in j["sources"]
    )
    for s in j["scenes"]:
        assert (
            s["mode"]
            in ("target", "outline", "height", "width", "pin", "cross", "route")
            and s["source"]
            and all(0 <= i < len(j["sources"]) for i in s["source"])
        )
        assert 1 <= len(s["line"]) <= 340 and 1 <= len(s["label"]) <= 55
        if s["mode"] == "route":
            assert len(s["points"]) == 2
        for x, y in s.get("points", []):
            assert -180 <= x <= 180 and -90 <= y <= 90
        c = s.get("camera", {})
        assert set(c) <= {"move", "zoom", "pitch", "heading"} and c.get("move", "orbit") in ("orbit", "dive", "follow", "pullback", "top")
        assert 0.4 <= c.get("zoom", 1) <= 3 and 0 <= c.get("pitch", 30) <= 62


async def narrate(scenes, voice, cache):
    import edge_tts

    s = " ".join(v["line"] for v in scenes)
    h = hashlib.sha256((voice + s).encode()).hexdigest()[:24]
    cache.mkdir(exist_ok=True, parents=True)
    mp = cache / (h + ".mp3")
    tim = cache / (h + ".json")
    if not (tim.exists() and mp.exists()):
        speech = edge_tts.Communicate(s, voice, rate="+0%", boundary="WordBoundary")
        buf = bytearray()
        w = []
        async for item in speech.stream():
            if item["type"] == "audio":
                buf.extend(item["data"])
            if item["type"] == "WordBoundary":
                w.append([item["offset"] / 1e7, item["text"]])
        if not w or len(buf) < 5000:
            raise RuntimeError("Incomplete narration; rerun with network access")
        mp.write_bytes(buf)
        tim.write_text(json.dumps(w, ensure_ascii=False))
    w = json.loads(tim.read_text())
    norm = lambda s: re.sub(r"[^\w]", "", s.lower())
    src = "".join(norm(i["line"]) for i in scenes)
    dst = "".join(norm(item[1]) for item in w)
    from difflib import SequenceMatcher

    align = SequenceMatcher(None, src, dst, autojunk=False)
    if align.ratio() < 0.86:
        raise ValueError(
            "Voice word boundaries diverge from script; spell out numbers and abbreviations."
        )
    matches = align.get_matching_blocks()
    edges = np.cumsum([len(norm(x["line"])) for x in scenes])
    bounds = np.cumsum([len(norm(word)) for t, word in w])
    cut = [0]
    for n in edges[:-1]:
        a, b, _ = next((x for x in matches if x.a + x.size >= n), matches[-1])
        cut.append(int(np.searchsorted(bounds, b + max(0, n - a), side="right")))
    cut.append(len(w))
    pages = []
    times = []
    for i, j in zip(cut, cut[1:]):
        if j <= i:
            raise ValueError("Ambiguous audio alignment; spell out units and numbers.")
        times.append(w[i][0])
        g = []
        for pair in w[i:j]:
            if g and (
                len(g) >= 4
                or sum(len(z[1]) + 1 for z in g) + len(pair[1]) > 23
                or pair[0] - g[-1][0] > 0.83
            ):
                pages.append(g)
                g = []
            g.append(pair)
        if g:
            pages.append(g)
    times[0] = 0
    return mp, pages, times


def cities(topic):
    """Use the most populous namesake in the NE subset. Longest match wins."""
    locations = json.loads((A / "cities.json").read_text())
    results = []
    used = []
    for row in locations:
        for name in row[:2]:
            if not name:
                continue
            m = re.search(
                re.escape(name)
                if ord(name[0]) > 1000
                else r"(?<!\w)" + re.escape(name) + r"(?!\w)",
                topic,
                re.I,
            )
            if m:
                results.append((m.start(), -len(name), row))
                break
    rows = []
    for idx, neg, row in sorted(results, key=lambda v: v[:2]):
        if used and idx < used[-1]:
            continue
        rows.append(row)
        used.append(idx - neg)
    return rows


def course(pair):
    def xyz(pt):
        l, p = np.radians(pt)
        return np.array([cos(l) * cos(p), sin(l) * cos(p), sin(p)])

    x, y = [xyz(t[-2:]) for t in pair]
    angle = math.acos(np.clip(x @ y, -1, 1))
    total = round(6371 * angle)
    mid = (x + y) / np.linalg.norm(x + y)
    center = [math.degrees(math.atan2(mid[1], mid[0])), math.degrees(math.asin(mid[2]))]
    a, b = [t[0] for t in pair]
    pts = [t[-2:] for t in pair]
    lat = abs(round(center[1], 1))
    ns = "south" if center[1] < 0 else "north"
    deg = round(math.degrees(angle), 1)
    if total < 100 or total > 19700:
        raise ValueError("Too close or nearly antipodal; use a regional story instead.")
    lines = [
        (
            "route",
            "Which way?",
            f"If you stretched a string from {a} to {b}, where would the middle of that string land?",
        ),
        (
            "pin",
            a,
            f"Put one pin in {a}. Use the city marker on the map, so we have a precise place to start.",
        ),
        (
            "pin",
            b,
            f"Now put the other pin in {b}. Pull the string tight against the surface of the globe.",
        ),
        (
            "route",
            f"{deg}°",
            f"Picture the two pins from the center of the Earth. They make an angle of about {deg} degrees.",
        ),
        (
            "route",
            f"≈ {total:,} km",
            f"Turn that angle into an arc along the surface, and the distance comes to roughly {total} kilometers.",
        ),
        (
            "pin",
            f"{lat}° {ns.upper()}",
            f"And here is the halfway point. It sits about {lat} degrees {ns} of the equator.",
        ),
        (
            "route",
            "Great circle",
            "This is a great circle route. It gives you the shortest surface path on a sphere. An actual flight can take a different path.",
        ),
        (
            "route",
            f"{a} to {b}",
            "Now imagine cutting that globe open and flattening it into a map. The very same path can look like a detour.",
        ),
    ]
    return dict(
        title=f"{a} to {b}",
        hook="HALFWAY?",
        center=center,
        world=True,
        country="Japan" if pair[0][2] not in DB else pair[0][2],
        sources=[
            "https://naturalearth.s3.amazonaws.com/50m_cultural/ne_50m_populated_places.zip",
            "https://ssd.jpl.nasa.gov/planets/phys_par.html",
        ],
        calculation=dict(
            places=pair,
            angle_radians=angle,
            distance_km=total,
            rule="R × acos(dot(unit vectors)), R=6371 km. Normalize vector sum for midpoint. Nearest km.",
        ),
        scenes=[
            dict(
                mode=m,
                label=l,
                line=v,
                source=[0, 1],
                points=[pts[0]]
                if i == 1
                else [pts[1]]
                if i == 2
                else [center]
                if i == 5
                else pts,
                **({"camera": {"pitch": 34}} if i == 7 else {}),
            )
            for i, (m, l, v) in enumerate(lines)
        ],
    )
