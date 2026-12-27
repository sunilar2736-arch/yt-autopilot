"""Use a Flowith voice take: keep the script's own words, read only the timing from the recording."""

import difflib, hashlib, json, os, re, subprocess as sp, unicodedata, wave
from pathlib import Path
import numpy as np

SR = 48000
norm = lambda s: "".join(c for c in unicodedata.normalize("NFKC", s).lower() if c.isalnum())


def decode(path):
    raw = sp.check_output(["ffmpeg", "-v", "error", "-i", str(path), "-vn", "-ac", "1", "-ar", str(SR), "-f", "f32le", "-"])
    return np.frombuffer(raw, "<f4").copy()


def tidy(x, longest=0.5):
    """Trim the ends and shorten long pauses, so the picture never waits for the voice."""
    n = len(x) // 480
    level = np.sqrt((x[: n * 480].reshape(n, 480) ** 2).mean(1) + 1e-12)
    quiet = level < max(0.0025, np.percentile(level, 90) * 0.035)
    edge = np.flatnonzero(np.diff(np.r_[0, quiet.astype(int), 0])).reshape(-1, 2)
    keep, pos = [], 0
    for a, b in edge:
        a, b = a * 480, b * 480
        lim = int((0.08 if a == 0 else 0.25 if b >= n * 480 - 480 else longest) * SR)
        if b - a <= lim:
            continue
        head = 0 if a == 0 else lim // 2
        keep.append(x[pos : a + head])
        pos = b - (lim - head)
    keep.append(x[pos:])
    for i, k in enumerate(keep):
        m = min(240, len(k) // 2)
        if m and i:
            k[:m] *= np.linspace(0, 1, m)
        if m and i < len(keep) - 1:
            k[-m:] *= np.linspace(1, 0, m)
    return np.concatenate(keep)


def listen(x, zh, cache):
    """Word times from a small local speech model. Only the clock is used, never its spelling."""
    size = os.getenv("VOICE_ASR", "small" if zh else "base")
    key = hashlib.sha256(x.tobytes() + size.encode()).hexdigest()[:20]
    hit = cache / f"asr-{key}.json"
    if hit.exists():
        return json.loads(hit.read_text())
    from faster_whisper import WhisperModel

    model = WhisperModel(size, device="cpu", compute_type="int8", cpu_threads=min(4, os.cpu_count() or 2))
    low = x[: len(x) // 3 * 3].reshape(-1, 3).mean(1).astype("f4")
    seg, _ = model.transcribe(low, language="zh" if zh else "en", beam_size=3, word_timestamps=True, condition_on_previous_text=False)
    words = [[w.word, float(w.start), float(w.end)] for s in seg for w in s.words]
    hit.write_text(json.dumps(words, ensure_ascii=False))
    return words


def split(line, zh):
    """Caption tokens in the script's spelling: words in English, single characters (or numbers) in Chinese."""
    if not zh:
        return line.split()
    return re.findall(r"[A-Za-z0-9.,%°×+\-]*[A-Za-z0-9%°]|[^\s]", line)


def timed(take, lines, zh, cache):
    """-> wav path, one list of [token, start, end] per line, seconds"""
    cache = Path(cache)
    cache.mkdir(parents=True, exist_ok=True)
    x = tidy(decode(take))
    heard = listen(x, zh, cache)
    said, clock, owner = "", [], []
    for i, (w, a, b) in enumerate(heard):
        w = norm(w)
        a = max(a, b - 0.9)
        said += w
        clock += [(a + (b - a) * k / max(1, len(w)), a + (b - a) * (k + 1) / max(1, len(w))) for k in range(len(w))]
        owner += [i] * len(w)
    want = "".join(norm(s) for s in lines)
    blocks = difflib.SequenceMatcher(None, want, said, autojunk=False).get_matching_blocks()
    at = {i + k: j + k for i, j, n in blocks for k in range(n)}
    share = len(at) / max(1, len(want))
    if share < (0.6 if zh else 0.75):
        raise ValueError(f"The recording does not match the script ({share:.0%}). Make the voice again from out/voice.txt.")
    secs = len(x) / SR
    ks = sorted(at)
    start = np.interp(np.arange(len(want) + 1), [*ks, len(want)], [*(clock[at[k]][0] for k in ks), secs])
    out, p, floor = [], 0, 0.0
    for s in lines:
        row = []
        for tok in split(s, zh):
            n = len(norm(tok))
            if not n:
                if row:
                    row[-1][0] += tok if zh else " " + tok
                continue
            a = max(floor, float(start[p]))
            floor = a + 0.02
            row.append([tok, a, float(start[p + n]), owner[at[p]] if p in at else -1])
            p += n
        if zh:                                   # join characters that were spoken as one word
            joined = []
            for tok in row:
                last = joined[-1] if joined else None
                if last and len(norm(last[0])) < 4 and not re.search(r"[，。！？；：、]$", last[0]) and (last[3] == tok[3] or len(norm(last[0])) < 2):
                    last[0] += tok[0]
                    last[2], last[3] = tok[2], tok[3]
                else:
                    joined.append(tok)
            row = joined
        out.append([[t, a, max(b, a + 0.08)] for t, a, b, _ in row])
    wav = cache / ("take-" + hashlib.sha256(x.tobytes()).hexdigest()[:16] + ".wav")
    with wave.open(str(wav), "wb") as f:
        f.setparams((1, 2, SR, 0, "NONE", "none"))
        f.writeframes((np.clip(x, -1, 1) * 32767).astype("<i2").tobytes())
    return wav, out, secs


def read_take(take, lines, zh, cache=None):
    """What the map film needs: audio, caption pages and the start of every scene."""
    wav, rows, _ = timed(take, lines, zh, cache or Path.home() / ".cache/map-facts")
    pages, starts = [], []
    clean = lambda w: re.sub(r"[，。！？；：、“”]", "", w) if zh else w
    for row in rows:
        starts.append(max(0.0, row[0][1] - 0.06))
        page = []
        for tok, a, _ in row:
            size = sum(len(w) + (0 if zh else 1) for _, w in page)
            if page and (size + len(clean(tok)) > (11 if zh else 23) or len(page) >= (9 if zh else 4) or a - page[-1][0] > 0.9 or stop):
                pages.append(page)
                page = []
            page.append([a, clean(tok)])
            stop = bool(re.search(r"[，。！？；：、]$" if zh else r"[.,!?;:]$", tok))
        pages.append(page)
    starts[0] = 0
    return wav, pages, starts


BRIEF = {
    "en": "Clean studio narration by one warm, curious US English storyteller. Brisk and conversational, with a small pause before each surprise. Dry voice only: no music, no sound effects. Read exactly: ",
    "zh": "普通话旁白，一位年轻、亲切的讲述者，节奏轻快，揭晓答案前稍微停一下。只要干声，不要音乐和音效。逐字读完：",
}


def brief(lines, zh):
    """The exact prompt for Flowith's voice-over tool."""
    return BRIEF["zh" if zh else "en"] + '"' + ("" if zh else " ").join(s.strip() for s in lines).replace('"', "'") + '"'
