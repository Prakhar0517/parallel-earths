"""make_gif.py: films docs/index.html in headless Edge or Chrome and writes docs/replay.gif.

    python make_gif.py                 the GIF for the README (needs Pillow: pip install pillow)
    python make_gif.py shots DAY:KIND  still frames for checking, e.g. shots 6:evening 18:end

The page draws any moment on its own with ?still&t=<seconds>. The beat lengths below must match
the ones in replay/app.html (morning 2.4, each action 1.25, evening 2.8, night 1.9, end 5).
"""
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PAGE = ROOT / "docs" / "index.html"
DUR = {"morning": 2.4, "act": 1.25, "evening": 2.8, "night": 1.9, "end": 5}
BROWSERS = [r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
            r"C:\Program Files\Google\Chrome\Application\chrome.exe", "msedge", "chrome", "chromium", "google-chrome"]


def timeline():
    data = json.loads(re.search(r'<script id="data" type="application/json">(.*?)</script>', PAGE.read_text(encoding="utf-8"),
                                re.S).group(1).replace("<\\/", "</"))
    beats, t = [], 0.0
    for day in data["days"]:
        kinds = ["morning"] + ["act"] * sum(bool(b["acts"]) for b in day["beats"])
        kinds += ["evening"] * bool(day["evening"]) + ["night"] + ["end"] * bool(day["over"])
        for kind in kinds:
            beats.append({"day": day["d"], "kind": kind, "start": t, "dur": DUR[kind]})
            t += DUR[kind]
    return beats, t, data


def browser():
    for b in BROWSERS:
        path = shutil.which(b) or (b if Path(b).exists() else None)
        if path:
            return path
    sys.exit("No Edge or Chrome found to film the page")


def shoot(t, out, profile, size=(1280, 760), gif=True):
    url = PAGE.as_uri() + f"?still&t={t:.3f}" + ("&gif" if gif else "")
    for _ in range(2):
        try:
            subprocess.run([browser(), "--headless=new", "--disable-gpu", "--hide-scrollbars", f"--user-data-dir={profile}",
                            f"--window-size={size[0]},{size[1]}", f"--screenshot={out}", "--virtual-time-budget=2500", url],
                           capture_output=True, timeout=90, check=False)
        except subprocess.TimeoutExpired:
            continue
        if Path(out).exists():
            return
    if not Path(out).exists():
        sys.exit(f"The browser wrote no screenshot for t={t}")


def shots(wanted):
    beats, _, _ = timeline()
    out_dir = Path(tempfile.gettempdir()) / "parallel-earth-shots"
    out_dir.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory() as profile:
        for w in wanted:
            day, kind = w.split(":")
            beat = next((b for b in beats if b["day"] == int(day) and b["kind"] == kind), None)
            if not beat:
                print("no such moment:", w)
                continue
            out = out_dir / f"day{day}_{kind}.png"
            shoot(beat["start"] + beat["dur"] * 0.62, out, profile, size=(1280, 1000), gif=False)
            print(out)


def gif():
    from PIL import Image
    beats, total, data = timeline()
    # About 13 seconds: every day gets a few frames, disasters and the ending get more.
    times = []
    for b in beats:
        n = {"morning": 1, "act": 1, "evening": 3, "night": 1, "end": 5}[b["kind"]]
        times += [b["start"] + b["dur"] * (k + 0.5) / n for k in range(n)]
    with tempfile.TemporaryDirectory() as tmp:
        paths = []
        for i, t in enumerate(times):
            paths.append(Path(tmp) / f"{i:04d}.png")
            shoot(t, paths[-1], Path(tmp) / "profile")
            print(f"frame {i + 1} of {len(times)}", flush=True)
        frames = []
        for p in paths:
            frame = Image.open(p).convert("RGB")
            frames.append(frame.resize((frame.width // 2, frame.height // 2), Image.LANCZOS))
    palette = frames[-1].quantize(colors=96, method=Image.Quantize.MEDIANCUT)
    small = [f.quantize(palette=palette, dither=Image.Dither.NONE) for f in frames]
    out = ROOT / "docs" / "replay.gif"
    small[0].save(out, save_all=True, append_images=small[1:], duration=[110] * (len(small) - 1) + [2500],
                  loop=0, optimize=True)
    print(f"{out.relative_to(ROOT)}: {len(frames)} frames, {out.stat().st_size // 1024} KB")


if __name__ == "__main__":
    shots(sys.argv[2:]) if sys.argv[1:2] == ["shots"] else gif()
