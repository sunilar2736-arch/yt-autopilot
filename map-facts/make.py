#!/usr/bin/env python3
import argparse, sys, json, os, subprocess as sp, importlib.util
from pathlib import Path

sys.dont_write_bytecode = True
root = Path(__file__).resolve().parent
p = argparse.ArgumentParser(description="Map Facts • vertical map films")
p.add_argument(
    "topic", nargs="?", help="country, city pair or Diomede. Omit to read inputs.json."
)
p.add_argument("--story", type=Path)
p.add_argument("--out", default="out", type=Path)
p.add_argument(
    "--lang",
    choices=["en", "zh", "both"],
    default="en",
    help="Diomede only; story language comes from its JSON",
)
p.add_argument("--width", type=int, choices=[360, 720, 1080])
p.add_argument("--voice", default="en-US-AndrewNeural", help="online fallback voice")
p.add_argument("--take", type=Path, help="Flowith voice-over of out/voice.txt; the film is timed to it")
p.add_argument("--plan", action="store_true")
a = p.parse_args()
if any(
    importlib.util.find_spec(n) is None for n in ("cv2", "numpy", "skia", "edge_tts", "faster_whisper")
):
    env = Path.home() / ".cache/map-facts/env"
    py = env / "bin/python"
    if not py.exists():
        sp.run([sys.executable, "-m", "venv", str(env)], check=True)
    if Path(sys.prefix) == env:
        sys.exit("Check packages in " + str(env))
    sp.run(
        [str(py), "-m", "pip", "install", "-q", "-r", str(root / "requirements.txt")],
        check=True,
    )
    os.execv(str(py), [str(py), *sys.argv])
from render import render
from story import auto, country, validate, cities, course

if not a.topic and not a.story:
    given = json.loads(Path("inputs.json").read_text()) if Path("inputs.json").exists() else {}
    a.topic = given.get("topic") or "Diomede"
    if (len(a.topic) > 60 or given.get("direction")) and not a.plan:
        sys.exit("This is a brief, not just a place name. Write out/story.json from it (kit/SKILL.md), then use --story.")
a.out.mkdir(parents=True, exist_ok=True)
if not a.story and any(
    t in a.topic.lower() for t in ["diomede", "代奥米德", "迪奥米德", "白令海峡的两座"]
):
    if a.plan:
        print("Diomede: bundled narration, see SOURCES.md and assets/{en,zh}.json")
        sys.exit(0)
    from episode import Episode

    for l in ["en", "zh"] if a.lang == "both" else [a.lang]:
        render(Episode(l, a.width or 1080), a.out, "Diomede-" + l.upper())
else:
    from story_draw import Story

    if a.story:
        j = json.loads(a.story.read_text())
    elif len(pair := cities(a.topic)) == 2:
        j = course(pair)
    else:
        key = country(a.topic)
        if not key:
            sys.exit(
                "No atlas match. Use the map-facts agent with this exact question to prepare --story. See SKILL.md."
            )
        print("Atlas shape story:", key)
        j = auto(key)
    validate(j)
    from voice import brief

    lines = [x["line"] for x in j["scenes"]]
    (a.out / "voice.txt").write_text(brief(lines, j.get("lang") == "zh"))
    if a.plan and not a.story:
        (a.out / "story.json").write_text(json.dumps(j, indent=2, ensure_ascii=False))
    (a.out / "sources.json").write_text(json.dumps(j, indent=2, ensure_ascii=False))
    if not a.plan:
        film = Story(j, a.width or 720, a.voice, a.take)
        render(film, a.out, "film")
