"""build_replay.py: turns run/log.jsonl and run/days/*.json into docs/index.html.

    python build_replay.py                      run/ -> docs/index.html
    python build_replay.py <run folder> <page>  any other run, for testing the page

Each day is played again with planet.py from the saved planet of the morning and the exact answers
the runner passed to play_day, with hooks that copy the planet after every action, after the evening
disaster and after the night. The result must match run/days/<day>.json, or the script stops.
The page is one self-contained file: replay/app.html with the data put inside it.
"""
import json
import re
import sys
from pathlib import Path

from planet import BASE, CREW, Game

ROOT = Path(__file__).resolve().parent
RUN = Path(sys.argv[1]) if len(sys.argv) > 2 else ROOT / "run"
OUT = Path(sys.argv[2]) if len(sys.argv) > 2 else ROOT / "docs" / "index.html"
DAYS = RUN / "days"
NAMES = list(CREW)


def read_log():
    return [json.loads(line) for line in (RUN / "log.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]


def tiles_of(game):
    codes = []
    for y in range(9):
        for x in range(12):
            t = game.tile(x, y)
            codes.append(t["land"][0] + str(t["plant"]) + (t["machine"][0].upper() if t["machine"] else "-"))
    return codes


def crew_of(game):
    return [[a["x"], a["y"], a["health"], a["air"], a["lives"], int(a["alive"])] for a in game.crew.values()]


def snapshot(game):
    return {"tiles": tiles_of(game), "crew": crew_of(game), "heat": round(game.heat, 3),
            "oxygen": round(game.oxygen, 3), "materials": game.materials}


def diff(before, after):
    return [[i, c] for i, (b, c) in enumerate(zip(before, after)) if b != c]


def replay_day(state, answers):
    """Play one day again and copy the planet at every moment the page shows."""
    game = Game.load(state)
    marks, before_act = {}, []
    act, disaster, night, grow = game._act, game._disaster, game._night, game._grow_planet

    def hooked_act(name, me, action):
        before_act.append(snapshot(game))
        return act(name, me, action)

    def hooked(label, original):
        def run(*args):
            marks[label] = snapshot(game)
            return original(*args)
        return run

    game._act = hooked_act
    game._disaster = hooked("disaster", disaster)
    game._night = hooked("night", night)
    game._grow_planet = hooked("grow", grow)
    news = game.play_day(answers)
    for hook in ("_act", "_disaster", "_night", "_grow_planet"):
        del game.__dict__[hook]
    after_steps = before_act[1:] + [marks.get("disaster", marks["night"])]
    return game, news, after_steps, marks


def same_planet(a, b):
    keys = ("day", "heat", "oxygen", "materials", "base_air", "tiles", "over")
    crew_keys = ("x", "y", "health", "air", "lives", "alive", "back_on", "deaths")
    return all(a[k] == b[k] for k in keys) and all(
        a["crew"][n][k] == b["crew"][n][k] for n in a["crew"] for k in crew_keys)


def build():
    log = read_log()
    by_day = {}
    for e in log:
        by_day.setdefault(e.get("day"), []).append(e)
    start = json.loads((DAYS / "00.json").read_text(encoding="utf-8"))
    first = Game.load(start)
    data = {"names": NAMES, "roles": [CREW[n] for n in NAMES], "base": list(BASE),
            "start": snapshot(first), "days": [], "over": None, "landing": None}
    graves_seen = 0
    for d in range(1, 41):
        end_file = DAYS / f"{d:02d}.json"
        events = by_day.get(d, [])
        played = next((e for e in events if e["event"] == "day_start"), None)
        if not end_file.exists() or not played:
            break
        state = json.loads((DAYS / f"{d - 1:02d}.json").read_text(encoding="utf-8"))
        game, news, after_steps, marks = replay_day(state, played["answers_played"])
        saved = json.loads(end_file.read_text(encoding="utf-8"))
        if not same_planet(game.save(), saved):
            sys.exit(f"day {d}: playing it again did not give run/days/{d:02d}.json, so the replay would be wrong")
        morning = snapshot(Game.load(state))
        report = next((e for e in events if e["event"] == "report"), None)
        forecast = re.search(r"^FORECAST: (.*)$", report["text"], re.M).group(1) if report else "Nothing expected."
        talk = {}
        for e in events:
            if e["event"] == "answer":
                talk.setdefault(e["agent"], {}).update(why=e["answer"].get("why", ""), say=e["answer"].get("say", ""))
            elif e["event"] == "rest_fallback":
                talk.setdefault(e["agent"], {}).update(rest=e["why"], errors=e.get("errors", []))
            elif e["event"] == "call" and e.get("duration_ms"):
                t = talk.setdefault(e["agent"], {})
                t["think_ms"] = t.get("think_ms", 0) + e["duration_ms"]
        beats, prev = [], morning
        for step in (1, 2, 3):
            idx = [i for i, s in enumerate(game.steps) if s["action"] == step]
            acts = []
            for i in idx:
                s = game.steps[i]
                n = NAMES.index(s["name"])
                todo = played["answers_played"].get(s["name"], {}).get("actions", [])
                asked = todo[step - 1] if step <= len(todo) else {"do": "wait"}
                acts.append({"n": n, "do": s["do"], "from": prev["crew"][n][:2], "to": [s["x"], s["y"]],
                             "result": s["result"], "asked": asked})
            after = after_steps[idx[-1]] if idx else prev
            beats.append({"acts": acts, "tiles": diff(prev["tiles"], after["tiles"]), "crew": after["crew"],
                          "materials": after["materials"]})
            prev = after
        disasters = [{k: v for k, v in e.items() if k in ("kind", "band", "at", "impacts", "text")}
                     for e in events if e["event"] == "disaster"]
        evening = None
        if "disaster" in marks:
            after_dis = marks["night"]
            evening = {"events": disasters, "tiles": diff(prev["tiles"], after_dis["tiles"]), "crew": after_dis["crew"]}
            prev = after_dis
        end = snapshot(game)
        after_night = marks["grow"]
        deaths = [{"n": NAMES.index(e["agent"]), "cause": e["cause"], "at": e["at"], "lives_left": e["lives_left"],
                   "respawns_on": e["respawns_on"]} for e in events if e["event"] == "death"]
        respawns = [NAMES.index(e["agent"]) for e in by_day.get(d + 1, []) if e["event"] == "respawn"]
        day_end = next(e for e in events if e["event"] == "day_end")
        data["days"].append({
            "d": d, "forecast": forecast, "talk": talk, "beats": beats, "evening": evening,
            "night": {"crew": after_night["crew"], "tiles": diff(prev["tiles"], end["tiles"]),
                      "heat": end["heat"], "oxygen": end["oxygen"], "materials": end["materials"]},
            "end_crew": end["crew"], "deaths": deaths, "respawns": respawns, "news": news,
            "gauges": day_end["gauges"], "over": game.over,
            "empty": not played["answers_played"],
        })
        graves_seen += len(deaths)
    over = next((e for e in log if e["event"] == "game_over"), None)
    if over:
        data["over"] = {"result": over["result"], "day": over["day"], "total_real_ms": over["total_real_ms"]}
    template = (ROOT / "replay" / "app.html").read_text(encoding="utf-8")
    blob = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    page = template.replace("/*REPLAY_DATA*/{}", blob)
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(page, encoding="utf-8", newline="\n")
    print(f"{OUT.name}: {len(data['days'])} days, {graves_seen} deaths, {len(page) // 1024} KB")


if __name__ == "__main__":
    build()
