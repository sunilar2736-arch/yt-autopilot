from pathlib import Path
import tempfile, subprocess as sp, json, cv2 as cv, math, time
from sound import mix


def stamp(t):
    ms = round(t * 1000)
    return (
        f"{ms // 3600000:02}:{ms // 60000 % 60:02}:{ms // 1000 % 60:02},{ms % 1000:03}"
    )


def render(m, out, name="film", fps=30):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    t0 = time.monotonic()
    w = m.width
    h = w * 16 // 9
    n = math.ceil(m.duration * fps)
    mp = out / (name + ".mp4")
    cover = out / (name + "-cover.jpg")
    cv.imwrite(str(cover), m.frame(0, True), [1, 97])
    srt = []
    for i, g in enumerate(m.caps):
        end = m.caps[i + 1][0][0] if i + 1 < len(m.caps) else m.duration
        srt.append(
            f"{i + 1}\n{stamp(g[0][0])} --> {stamp(end)}\n"
            + ("" if m.zh else " ").join(w for t, w in g)
            + "\n"
        )
    (out / (name + ".srt")).write_text("\n".join(srt))
    with tempfile.TemporaryDirectory() as d:
        audio = Path(d) / "mix.wav"
        mix(m, audio)
        with sp.Popen(
            [
                "ffmpeg",
                "-loglevel",
                "error",
                "-y",
                "-f",
                "rawvideo",
                "-s",
                f"{w}x{h}",
                "-r",
                str(fps),
                "-pix_fmt",
                "bgra",
                "-i",
                "-",
                "-i",
                str(audio),
                "-vf",
                "scale=out_color_matrix=bt709,format=yuv420p",
                "-colorspace",
                "bt709",
                "-color_primaries",
                "bt709",
                "-color_trc",
                "bt709",
                "-c:v",
                "libx264",
                "-threads",
                "3",
                "-preset",
                "veryfast",
                "-crf",
                "17",
                "-c:a",
                "aac",
                "-b:a",
                "192k",
                "-movflags",
                "+faststart",
                str(mp),
            ],
            stdin=sp.PIPE,
        ) as f:
            for i in range(n):
                f.stdin.write(memoryview(m.frame(i / fps)))
                if not i % 300:
                    print(name, i, n, round(time.monotonic() - t0, 2), flush=True)
            f.stdin.close()
            if f.wait():
                raise RuntimeError("Encoder failed")
    probe = json.loads(
        sp.check_output(
            [
                "ffprobe",
                "-v",
                "error",
                "-show_entries",
                "stream=codec_name,width,height,duration,nb_frames,r_frame_rate",
                "-of",
                "json",
                str(mp),
            ]
        )
    )
    v, a = probe["streams"]
    assert (
        v["codec_name"] == "h264"
        and a["codec_name"] == "aac"
        and v["width"] == w
        and v["height"] == h
        and int(v["nb_frames"]) == n
        and abs(float(a["duration"]) - m.duration) < 0.12
    )
    sp.run(
        ["ffmpeg", "-v", "error", "-xerror", "-i", str(mp), "-f", "null", "-"],
        check=True,
    )
    probe.update(
        render_and_check_seconds=round(time.monotonic() - t0, 2),
        decoded=True,
        pages=len(m.caps),
        bytes=mp.stat().st_size,
    )
    print(probe, flush=True)
    (out / (name + "-qc.json")).write_text(json.dumps(probe, indent=2))
