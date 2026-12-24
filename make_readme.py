"""make_readme.py: writes README.md. Every number in it comes from run/log.jsonl.

    python make_readme.py

The five moments are found by rules (the worst pile-up on one tile, the thaw, the first plants,
the first heater taken down, the last day) and quote the agents' own words from the log.
The surprises are counted from the log too. The cooling forecast plays planet.py on, in memory,
from run/days/<last day>.json with nobody acting; nothing is written back.
Anything the log does not hold is written as "not measured".
"""
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

from planet import Game

ROOT = Path(__file__).resolve().parent
LOG = ROOT / "run" / "log.jsonl"
NOT = "not measured"
WORDS = {1: "one", 2: "two", 3: "three", 4: "four"}


def load():
    return [json.loads(line) for line in LOG.read_text(encoding="utf-8").splitlines() if line.strip()]


def duration(ms):
    if ms is None:
        return NOT
    s = round(ms / 1000)
    h, m, s = s // 3600, s % 3600 // 60, s % 60
    return f"{h} h {m} min {s} s" if h else f"{m} min {s} s" if m else f"{s} s"


def count(n, word, plural=None):
    return f"{n} {word if n == 1 else plural or word + 's'}"


def number(n):
    return f"{n:,}"


def quote(text):
    return "> " + text.replace("\n", "\n> ")


def own_words(text, name):
    """Drop a leading "Name:" or "Name built ..." when the signature under the quote names the agent."""
    m = re.match(rf"{name}(?:\s*:\s*|\s+(?=[a-z])(?!(?:is|was|has)\b))", text)
    if not m:
        return text
    rest = text[m.end():]
    return rest[:1].upper() + rest[1:]


def joined(items):
    items = list(items)
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def cooling(last_day, limits=(10, 0), days=100):
    """Play on from the planet after the last day with nobody acting. Returns {limit: first day below it}."""
    saved = ROOT / "run" / "days" / f"{last_day:02d}.json"
    if not saved.exists():
        return {}
    game, below = Game.load(json.loads(saved.read_text(encoding="utf-8"))), {}
    for _ in range(days):
        day = game.day
        game.play_day({})
        for limit in limits:
            if limit not in below and -40 + game.heat < limit:
                below[limit] = day
        if len(below) == len(limits):
            break
    return below


def main():
    log = load()
    names = [e["agent"] for e in log if e["event"] == "briefing"]
    roles = {}
    for e in log:
        if e["event"] == "briefing":
            roles[e["agent"]] = re.search(r"the crew's (\w+)", e["text"]).group(1)
    calls = [e for e in log if e["event"] == "call"]
    answers = {(e["day"], e["agent"]): e["answer"] for e in log if e["event"] == "answer"}
    actions = [e for e in log if e["event"] == "action"]
    day_end = {e["day"]: e for e in log if e["event"] == "day_end"}
    deaths = [e for e in log if e["event"] == "death"]
    over = next((e for e in log if e["event"] == "game_over"), None)
    fallbacks = [e for e in log if e["event"] == "rest_fallback"]
    landing = next(e for e in log if e["event"] == "landing")

    # ----- totals -----
    ok_calls = [c for c in calls if c.get("duration_ms") is not None]
    models = sorted({m for c in calls for m in c.get("models_used") or []})
    usage = Counter()
    for c in calls:
        for k, v in (c.get("usage") or {}).items():
            if isinstance(v, (int, float)):
                usage[k] += v
    tokens_in = usage["input_tokens"] + usage["cache_creation_input_tokens"] + usage["cache_read_input_tokens"]
    tokens_out = usage["output_tokens"]
    thinking_tokens = sum((c.get("usage") or {}).get("output_tokens_details", {}).get("thinking_tokens", 0) for c in calls)
    costs = [c["estimated_cost_usd_at_api_prices"] for c in calls if c.get("estimated_cost_usd_at_api_prices") is not None]
    cost = f"${sum(costs):.2f}" if costs else NOT
    retries = sum(c["attempt"] > 1 for c in calls)

    # ----- per agent -----
    per = {n: defaultdict(int) for n in names}
    helped = {n: Counter() for n in names}
    for a in actions:
        r, me = a["result"], per[a["agent"]]
        if r.startswith("built"):
            me["built"] += 1
        elif r.startswith("removed"):
            me["removed"] += 1
        elif m := re.match(r"planted (\d+)", r):
            me["planted"] += int(m.group(1))
        elif m := re.match(r"mined (\d+)", r):
            me["mined"] += int(m.group(1))
        elif m := re.match(r"helped (\w+)", r):
            helped[a["agent"]][m.group(1)] += 1
    think = defaultdict(int)
    for c in ok_calls:
        think[c["agent"]] += c["duration_ms"]
    rows = []
    for n in names:
        died = [d for d in deaths if d["agent"] == n]
        died_text = "none" if not died else "; ".join(f"day {d['day']}, {d['cause']}" for d in died)
        help_text = ", ".join(f"{who} ({count(k, 'time')})" for who, k in helped[n].items()) or "none"
        rows.append(f"| {n} | {roles.get(n, NOT)} | {died_text} | {per[n]['built']} | {per[n]['planted']} | "
                    f"{per[n]['mined']} | {help_text} | {duration(think[n]) if n in think else NOT} |")

    # ----- the result -----
    last = max(day_end) if day_end else None
    result = over["result"] if over else "not finished"
    won = result == "won"
    g_last = day_end[last]["gauges"] if last else {}
    temps = {d: e["gauges"]["temperature"] for d, e in day_end.items()}
    peak_day = max(temps, key=lambda d: (temps[d], -d)) if temps else None
    built = Counter(re.match(r"built an? (\w+)", a["result"]).group(1) for a in actions if a["result"].startswith("built"))
    removed = Counter(re.match(r"removed the (\w+)", a["result"]).group(1) for a in actions if a["result"].startswith("removed"))
    removed_text = " and ".join(count(k, m.replace("_", " ")) for m, k in removed.items()) or "none"
    death_line = ("Nobody died." if not deaths else
                  f"{count(len(deaths), 'death')}: " + "; ".join(f"{d['agent']} on day {d['day']} ({d['cause']})" for d in deaths) + ".")

    start = json.loads((ROOT / "run" / "days" / "00.json").read_text(encoding="utf-8"))
    summary = (f"Four Claude agents ({', '.join(models) or NOT}) landed on a frozen planet at "
               f"{round(-40 + start['heat'], 1):g} °C with no oxygen, water or plants, "
               f"and {'made it like Earth on day ' + str(over['day']) if won else 'did not make it: ' + result} "
               f"of 40. {death_line} "
               f"They built {count(built['heater'], 'heater')}, {count(built['air_plant'], 'air plant')} and "
               f"{count(built['shelter'], 'shelter')}, overheated the planet to {temps.get(peak_day, NOT)} °C on day {peak_day}, "
               f"then took down {removed_text} of their own to bring it back to {g_last.get('temperature', NOT)} °C.")

    # ----- the five moments -----
    moments = []

    def say(day, agent, field="say"):
        a = answers.get((day, agent))
        return a.get(field) if a else None

    # 1. the worst pile-up: agents failing on a tile someone else took the same day
    pileups = []
    for d in sorted(day_end):
        todays = [a for a in actions if a["day"] == d]
        for a in todays:
            m = re.match(r"(built an? \w+|removed the \w+) at \((\d+), (\d+)\)", a["result"])
            if not m:
                continue
            tile = f"({m.group(2)}, {m.group(3)})"
            losers = [b for b in todays if b is not a and tile in b["result"] and
                      re.match(r"could not build|found no machine", b["result"])]
            if losers:
                pileups.append((len(losers), d, a, losers, tile))
    if pileups:
        k, d, winner, losers, tile = max(pileups, key=lambda p: (p[0], -p[1]))
        crowd = [winner["agent"]] + [b["agent"] for b in losers]
        verb = "build on" if winner["result"].startswith("built") else "take down the machine on"
        moments.append((d, f"{count(len(crowd), 'agent')}, one tile",
                        f"Everyone acts at the same time, and messages only arrive the next morning. On day {d}, "
                        f"{', '.join(crowd[:-1])} and {crowd[-1]} all went to {verb} {tile}. {winner['agent']} got there first "
                        f"({winner['agent']} {winner['result']}); the others lost the action. Each had already told the crew it was done:",
                        [(n, say(d, n)) for n in crowd]))
    # 2. the thaw
    thaw = next((d for d in sorted(day_end) if day_end[d]["gauges"]["water"] > 0), None)
    if thaw:
        hits = next((e for e in log if e["event"] == "disaster" and e["day"] == thaw and e["kind"] == "meteors"), None)
        wrecked = [i for i in (hits or {}).get("impacts", []) if i.get("wrecked")]
        builders = [a["agent"] for a in actions if a["day"] == thaw and a["result"].startswith("built a heater")]
        g = day_end[thaw]["gauges"]
        moments.append((thaw, "The ice breaks",
                        f"After day {thaw} the planet reached {g['temperature']} °C on average with "
                        f"{count(day_end[thaw]['machines']['heater'], 'heater')} running, and the first ice melted: "
                        f"{g['water']}% of the map was open water." +
                        (f" The same evening {count(len(hits['impacts']), 'meteor')} fell and wrecked "
                         f"{count(len(wrecked), 'machine')}." if hits else ""),
                        [(n, say(thaw, n, "why")) for n in builders[:2]]))
    # 3. the first plants
    first_plant = next((a for a in actions if a["result"].startswith("planted")), None)
    if first_plant:
        d = first_plant["day"]
        fails = [a for a in actions if a["day"] == d and a["result"].startswith("could not plant")]
        why_not = fails[0]["result"].split(": ", 1)[-1] if fails else ""
        who_failed = " and ".join(dict.fromkeys(a["agent"] for a in fails))
        moments.append((d, "First green",
                        f"On day {d} {first_plant['agent']} the {roles.get(first_plant['agent'])} {first_plant['result']}"
                        + (f". {who_failed} tried to plant {count(len(fails), 'time')} that day and failed: {why_not}" if fails else "")
                        + f". Plants reached {day_end[d]['gauges']['plants']}% of the land that night.",
                        [(first_plant["agent"], say(d, first_plant["agent"], "why"))]))
    # 4. the first heater taken down
    first_removal = next((a for a in actions if a["result"].startswith("removed")), None)
    if first_removal:
        d = first_removal["day"]
        removers = list(dict.fromkeys(a["agent"] for a in actions if a["day"] == d and a["result"].startswith("removed")))
        g = day_end.get(d - 1, {}).get("gauges", {})
        moments.append((d, "Too hot",
                        f"Heaters keep warming the planet until it loses heat as fast as they add it, and the crew had built too many. "
                        f"By the morning of day {d} it was {g.get('temperature', NOT)} °C, over the 25 °C limit, with "
                        f"{g.get('oxygen', NOT)}% oxygen, {g.get('water', NOT)}% water and plants on {g.get('plants', NOT)}% of the land. "
                        f"{', '.join(removers[:-1]) + ' and ' + removers[-1] if len(removers) > 1 else removers[0]} "
                        f"began taking heaters down and planting on the freed ground.",
                        [(n, say(d, n, "why")) for n in removers[:2]]))
    # what would happen next if nobody acted, played on from run/days/<last>.json
    heaters_left = day_end[last]["machines"]["heater"] if last else None
    below = cooling(last) if last else {}
    if below:
        cool_text = (f"Playing `planet.py` on from the planet after day {last} with nobody acting and "
                     f"{'no heaters' if heaters_left == 0 else count(heaters_left, 'heater')} left, "
                     f"it falls below 10 °C on day {below.get(10, 'none of the next 100')} "
                     f"and below 0 °C on day {below.get(0, 'none of the next 100')}.")
    else:
        cool_text = f"How fast the planet would cool after day {last}: {NOT}."

    # 5. the last day
    if last:
        quotes = [(n, say(last, n)) for n in names if say(last, n)]
        g = g_last
        moments.append((last, "The last heater" if won else "The end",
                        (f"Day {last} began at {day_end[last - 1]['gauges']['temperature'] if last - 1 in day_end else NOT} °C. "
                         f"That night the planet stood at {g['temperature']} °C, {g['oxygen']}% oxygen, {g['water']}% water "
                         f"and plants on {g['plants']}% of the land: "
                         + ("like Earth, so the crew won." if won else f"the game ended ({result}).")
                         + " The morning messages:"),
                        quotes, cool_text))
    moments.sort(key=lambda m: m[0])

    story = []
    for d, title, text, quotes, *after in moments[:5]:
        story.append(f"### Day {d}: {title}\n\n{text}\n")
        for n, q in quotes:
            if q:
                story.append(f"{quote(own_words(q, n))}\n>\n> {n}, {roles.get(n)}, day {d}\n")
        for line in after:
            story.append(f"{line}\n")

    # ----- what surprised us -----
    surprises = []
    if last:
        todays = [a for a in actions if a["day"] == last]
        went = list(dict.fromkeys(a["agent"] for a in todays if a["do"] == "remove"))
        took = [a for a in todays if a["do"] == "remove" and a["result"].startswith("removed")]
        missed = [a for a in todays if a["do"] == "remove" and not a["result"].startswith("removed")]
        warned = [n for n in went if re.search(r"nobody else", say(last, n) or "", re.I)]
        if went:
            who = "all four agents" if len(went) == len(names) == 4 else f"{WORDS.get(len(went), len(went))} agents"
            empty = sorted({re.search(r"\(\d+, \d+\)", a["result"]).group(0) for a in missed if re.search(r"\(\d+, \d+\)", a["result"])})
            surprises.append(
                f"**They emptied the planet of heaters.** On day {last} {who} went to take down a heater"
                + (f", and {'every one' if len(warned) == len(went) else WORDS.get(len(warned), len(warned))} of them told the others not to" if warned else "")
                + f". {joined(a['agent'] for a in took)} took down {'the last ' if heaters_left == 0 else ''}"
                  f"{count(len(took), 'heater')}"
                + (f"; {joined(a['agent'] for a in missed)} found {joined(empty)} already empty" if missed else "")
                + f". That left {'none' if heaters_left == 0 else count(heaters_left, 'heater')}. "
                  f"The planet was like Earth that night, so they won, "
                  f"but it was already cooling. {cool_text}")
    shelter = next((a for a in actions if a["result"].startswith("built a shelter")), None)
    if shelter:
        asks = [(d, n) for (d, n), ans in sorted(answers.items())
                if d < shelter["day"] and "shelter" in (ans.get("say") or "").lower()]
        please = [(d, n) for d, n in asks if re.search(r"please[^.]*shelter|shelter[^.]*please", answers[(d, n)]["say"], re.I)]
        tries = [a for a in actions if a["agent"] == shelter["agent"] and a["day"] < shelter["day"]
                 and a["result"].startswith("could not build shelter")]
        if asks:
            askers = list(dict.fromkeys(n for _, n in asks))
            who = "All four agents" if len(askers) == len(names) == 4 else joined(askers)
            surprises.append(
                f"**Everyone wanted a shelter; nobody built one for {count(shelter['day'] - asks[0][0], 'day')}.** "
                f"{who} brought shelters up in {count(len(asks), 'message')} from day {asks[0][0]} to day {asks[-1][0]}"
                + (f", {len(please)} of them with a \"please\"" if please else "")
                + f". {shelter['agent']} built the first one on day {shelter['day']}"
                + (f", after a try on day {tries[0]['day']} failed: {tries[0]['result'].split(': ', 1)[-1]}" if tries else "")
                + ".")
    claims = []
    for (d, n), ans in sorted(answers.items()):
        if any(a["agent"] == n and a["day"] == d and a["result"].startswith("built") for a in actions):
            continue
        for sentence in re.split(r"(?<=[.!?])\s+", ans.get("say") or ""):
            m = re.search(r"\bbuilt (?:an? )?(heater|air[ _]plant|shelter)", sentence, re.I)
            if m and not any(o in sentence[:m.start()] for o in names if o != n):
                failed = next((a["result"] for a in actions if a["agent"] == n and a["day"] == d
                               and a["result"].startswith("could not build")), None)
                claims.append((d, n, sentence.strip(), failed))
                break
    if claims:
        d, n, said, failed = claims[0]
        by_day = defaultdict(list)
        for cd, cn, *_ in claims:
            by_day[cd].append(cn)
        surprises.append(
            f"**They reported builds that had failed.** An agent writes its message together with its plan, before the day "
            f"is played, and {count(len(claims), 'message')} told the crew a machine was built when it was not: "
            + joined(f"{joined(ns)} on day {cd}" for cd, ns in by_day.items())
            + f". On day {d} {n} wrote \"{said.rstrip('.')}\"" + (f", but the log says {n} {failed}." if failed else "."))
    surprises_md = "\n".join(f"- {s}" for s in surprises) or f"- {NOT}"
    wait_ms = over.get("usage_limit_wait_ms") if over else None
    stopped_ms = over.get("runner_stopped_ms") if over else None
    table = [
        ("Result", ("Won" if won else "Lost") + " on day " + str(over["day"]) + " of 40" + ("" if won else f" ({result})") if over else NOT),
        ("Real time, landing to end", duration(over["total_real_ms"]) if over else NOT),
        ("Of that, waiting on usage limits", duration(wait_ms)),
        ("Of that, runner stopped and restarted", duration(stopped_ms)),
        ("Claude calls", f"{len(calls)} ({count(len(ok_calls), 'answer')}, {count(retries, 'retry', 'retries')}, "
                         f"{count(len(fallbacks), 'agent-day')} rested because both calls failed)"),
        ("Model", f"`{landing['model']}`, which ran as " + (", ".join(f"`{m}`" for m in models) or NOT)),
        ("Tokens", f"{number(tokens_in)} in (of which {number(usage['cache_read_input_tokens'])} read from cache), "
                   f"{number(tokens_out)} out (of which {number(thinking_tokens)} thinking)"),
        ("Estimated cost", f"{cost} at API prices: the `total_cost_usd` that `claude -p` reports, an estimate, not a bill"),
    ]
    table = [(k, v) for k, v in table if v != "0 s"]
    result_rows = [f"| {table[0][0]} | {table[0][1]} |", "|---|---|"] + [f"| {k} | {v} |" for k, v in table[1:]]

    readme = f"""# Parallel Earth

![The replay: the frozen map thaws into water and forest while four astronauts work](docs/replay.gif)

Watch the full replay: https://prakhar0517.github.io/parallel-earths/

{summary}

## What surprised us

{surprises_md}

## The story

{chr(10).join(story)}
## Result

{chr(10).join(result_rows)}

## The crew

| Agent | Job | Deaths and causes | Machines built | Tiles planted | Materials mined | Crewmates helped | Thinking time |
|---|---|---|---|---|---|---|---|
{chr(10).join(rows)}

Thinking time is the `duration_ms` that `claude -p` measured for each of the agent's calls, added up. The four agents think at the same time each morning, so together they thought for longer than the game's real time. The agents were never asked how long they took.

## Play it yourself

1. Watch simple robots play the same planet, for free. No Claude calls are made:

   ```
   python planet.py
   ```

2. Play your own game with four Claude agents. Move this game out of the way first, then play and build the replay:

   ```
   mv run run-original
   python run_game.py
   python build_replay.py
   ```

   Open `docs/index.html` to watch it. Your game replaces this one's replay in that file.

3. For a different planet, change `SEED` (now {landing["seed"]}) near the top of `run_game.py` to another number before step 2.

### Technical details

You need Python 3.10 or later and Claude Code (`claude`) signed in. The replay GIF also needs Pillow and Edge or Chrome.

```
python planet.py              # the rules, played by simple robots (no AI)
python run_game.py test       # one test call to one agent
python run_game.py            # play Game({landing["seed"]}) with four agents; a stopped game carries on from the same day
python build_replay.py        # docs/index.html, the replay, from run/
python make_gif.py            # docs/replay.gif
python make_readme.py         # this README, from run/log.jsonl
```

Each agent turn is one call:

```
claude -p --safe-mode --tools "" --model sonnet --output-format json --json-schema <ANSWER_SCHEMA> --system-prompt-file briefings/<name>.md --no-session-persistence
```

The agents get only `briefings/<name>.md` and the morning report. They cannot read files, so they never see `planet.py`. `run_game.py` asks all living agents at once, tries a failed call once more, makes an agent rest for the day if both calls fail, and waits out usage limits.

What is in `run/`:

- `log.jsonl`: every report, answer, reason, message, notebook, action and result, disaster, death, respawn and Claude call, with the real time (UTC)
- `days/<day>.json`: the whole planet after each day (`00.json` is the landing)
- `state.json`: the saved game and clocks
- `test_call.json`: the one test call made before the game

The game in this repo is the first full game, and its result stands. A new game needs an empty `run/` folder, and it will play out differently, because the agents are not deterministic.
"""
    (ROOT / "README.md").write_text(readme, encoding="utf-8", newline="\n")
    print("README.md written:", len(readme), "characters")


if __name__ == "__main__":
    main()
