"""run_game.py: plays Parallel Earth with four Claude agents and records everything.

    python run_game.py test    make one test call to one agent and check what comes back
    python run_game.py         play Game(1) to the end, or carry on a game that was stopped

Each agent's turn is one `claude -p` call with the morning report on stdin. This program keeps
every clock itself; agents are never asked how long anything took.

It writes:
    briefings/<name>.md    the exact system prompt of each agent, from planet.briefing()
    run/log.jsonl          one line per event: real time (UTC), day, agent, event and full content
    run/days/<day>.json    the whole planet after each day (00.json is the landing)
    run/state.json         the saved game and clocks, so a stopped game carries on
    run/pending.json       answers already collected for a day that has not been played yet
"""
import concurrent.futures
import datetime
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

from planet import ANSWER_SCHEMA, CREW, Game, briefing

ROOT = Path(__file__).resolve().parent
RUN, BRIEFINGS = ROOT / "run", ROOT / "briefings"
DAYS, LOG, STATE, PENDING = RUN / "days", RUN / "log.jsonl", RUN / "state.json", RUN / "pending.json"
SEED, MODEL = 1, "sonnet"
CALL_TIMEOUT_S = 300          # one short turn should never take this long
LIMIT_POLL_S = 600            # how often to try again while a usage limit is in force
LIMIT_MAX_WAIT_S = 6 * 3600   # longest single wait, even if the reset time says more

SIGNIN = re.compile(r"not logged in|please run /login|/login|invalid api key|authentication_error|"
                    r"oauth token (has )?expired|credit balance is too low", re.I)
LIMIT = re.compile(r"usage limit|hit your limit|limit reached|rate.?limit|too many requests|"
                   r"overloaded|resets? (at )?\d", re.I)

# The agents must not attach to the Claude Code session that may have started this program.
SESSION_VARS = ("CLAUDECODE", "CLAUDE_PID", "CLAUDE_CODE_ENTRYPOINT", "CLAUDE_CODE_SESSION",
                "CLAUDE_CODE_BRIDGE", "CLAUDE_CODE_CHILD", "CLAUDE_CODE_MESSAGING", "CLAUDE_CODE_STARTER",
                "CLAUDE_CODE_SSE_PORT")
CHILD_ENV = {k: v for k, v in os.environ.items() if not k.startswith(SESSION_VARS)}
LOCK = threading.Lock()


# ----- keeping private things out of the logs -----

def _private_strings():
    found = [(str(ROOT), "<repo>"), (str(Path.home()), "~")]
    for name in (os.environ.get("USERNAME"), os.environ.get("USER"), Path.home().name):
        if name:
            found.append((name, "<user>"))
    try:
        git_name = subprocess.run(["git", "config", "user.name"], capture_output=True, encoding="utf-8",
                                  cwd=ROOT, timeout=10).stdout.strip()
        if git_name:
            found.append((git_name, "<user>"))
    except (OSError, subprocess.SubprocessError):
        pass
    pairs = []
    for text, mask in found:
        for form in {text, text.replace("\\", "/"), text.replace("\\", "\\\\")}:
            pairs.append((re.compile(re.escape(form), re.I), mask))
    return sorted(pairs, key=lambda p: -len(p[0].pattern))


PRIVATE = _private_strings()
DROP_KEYS = {"session_id", "uuid", "parent_uuid", "request_id", "api_key", "token"}


def scrub(value):
    """Remove paths, user names and session ids from anything about to be written."""
    if isinstance(value, str):
        for pattern, mask in PRIVATE:
            value = pattern.sub(mask, value)
        return value
    if isinstance(value, dict):
        return {k: scrub(v) for k, v in value.items() if k.lower() not in DROP_KEYS}
    if isinstance(value, list):
        return [scrub(v) for v in value]
    return value


# ----- files -----

def now_iso():
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def log(event, day=None, agent=None, **content):
    line = scrub({"time": now_iso(), "day": day, "agent": agent, "event": event, **content})
    with LOCK, LOG.open("a", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(line, ensure_ascii=False) + "\n")


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8", newline="\n")
    os.replace(tmp, path)


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def write_briefings():
    BRIEFINGS.mkdir(exist_ok=True)
    for name in CREW:
        (BRIEFINGS / f"{name}.md").write_text(briefing(name), encoding="utf-8", newline="\n")


def last_log_time():
    if not LOG.exists():
        return None
    lines = LOG.read_text(encoding="utf-8").strip().splitlines()
    if not lines:
        return None
    return datetime.datetime.fromisoformat(json.loads(lines[-1])["time"].replace("Z", "+00:00")).timestamp()


# ----- one claude -p call -----

def claude_command(name):
    return [shutil.which("claude") or "claude", "-p", "--safe-mode", "--tools", "", "--model", MODEL,
            "--output-format", "json", "--json-schema", json.dumps(ANSWER_SCHEMA),
            "--system-prompt-file", f"briefings/{name}.md", "--no-session-persistence"]


def parse_output(text):
    text = (text or "").strip()
    for chunk in (text, *reversed(text.splitlines())):
        try:
            data = json.loads(chunk)
            if isinstance(data, dict):
                return data
        except ValueError:
            continue
    return None


def usable(answer):
    return (isinstance(answer, dict) and isinstance(answer.get("actions"), list) and answer["actions"]
            and all(isinstance(a, dict) and a.get("do") for a in answer["actions"]))


def call_claude(name, report):
    """Run one agent turn. Returns a dict that says what happened; it never raises."""
    started = time.monotonic()
    try:
        done = subprocess.run(claude_command(name), input=report, capture_output=True, encoding="utf-8",
                              errors="replace", cwd=ROOT, env=CHILD_ENV, timeout=CALL_TIMEOUT_S)
    except subprocess.TimeoutExpired:
        return {"ok": False, "kind": "failed", "error": f"no answer within {CALL_TIMEOUT_S} s",
                "wall_ms": round((time.monotonic() - started) * 1000)}
    except OSError as e:
        return {"ok": False, "kind": "failed", "error": f"could not start claude: {e}",
                "wall_ms": round((time.monotonic() - started) * 1000)}
    info = {"wall_ms": round((time.monotonic() - started) * 1000), "exit_code": done.returncode, "model": MODEL}
    out = parse_output(done.stdout)
    if out:
        info.update(models_used=sorted(out.get("modelUsage") or {}), duration_ms=out.get("duration_ms"),
                    duration_api_ms=out.get("duration_api_ms"), num_turns=out.get("num_turns"),
                    usage=out.get("usage"), model_usage=out.get("modelUsage"),
                    estimated_cost_usd_at_api_prices=out.get("total_cost_usd"),
                    subtype=out.get("subtype"), is_error=out.get("is_error"), stop_reason=out.get("stop_reason"))
        answer = out.get("structured_output")
        if usable(answer) and not out.get("is_error"):
            return {"ok": True, "answer": answer, **info}
    said = str(out.get("result") or "") if out else ""
    error = (said + "\n" + (done.stderr or "")).strip()[:2000] or f"claude exited with code {done.returncode}"
    if out and not said and not out.get("is_error"):
        error = "the answer had no usable structured_output"
    kind = "signin" if SIGNIN.search(error) else "limit" if LIMIT.search(error) else "failed"
    return {"ok": False, "kind": kind, "error": error, **info}


def ask(day, name, report):
    """One agent's turn: try once more if a call fails. Returns (kind, answer, errors)."""
    errors = []
    for attempt in (1, 2):
        result = call_claude(name, report)
        log("call", day, name, attempt=attempt, **{k: v for k, v in result.items() if k != "answer"})
        if result["ok"]:
            return "ok", result["answer"], errors
        if result["kind"] in ("signin", "limit"):
            return result["kind"], None, errors + [result["error"]]
        errors.append(result["error"])
    return "failed", None, errors


# ----- the game -----

def save_state(game, meta, stopped_for=None):
    meta["stopped_for"] = stopped_for
    write_json(STATE, {"game": game.save(), "meta": meta})


def land_or_resume():
    if STATE.exists():
        saved = read_json(STATE)
        game, meta = Game.load(saved["game"]), saved["meta"]
        last = last_log_time()
        gap_ms = round((time.time() - last) * 1000) if last else 0
        counted = "usage_limit_wait_ms" if meta.get("stopped_for") == "usage_limit" else "runner_stopped_ms"
        meta[counted] += gap_ms
        log("resume", game.day, gap_ms=gap_ms, gap_counted_as=counted)
        return game, meta
    for old in (LOG, PENDING):
        old.unlink(missing_ok=True)
    game = Game(SEED)
    meta = {"landed_at": time.time(), "usage_limit_wait_ms": 0, "runner_stopped_ms": 0, "stopped_for": None}
    log("landing", game.day, seed=SEED, model=MODEL, command=claude_command("<name>")[1:], answer_schema=ANSWER_SCHEMA,
        news=game.news)
    for name in CREW:
        log("briefing", None, name, text=briefing(name))
    write_json(DAYS / "00.json", game.save())
    save_state(game, meta)
    return game, meta


def rest_answer(game, name):
    """What a silent agent does: rests all day and keeps its notebook. Nothing is said for it."""
    return {"actions": [{"do": "rest"}] * 3, "notebook": game.crew[name]["notebook"]}


def wait_for_limit(game, meta, day, error):
    reset = re.search(r"\|(\d{10})\b", error)
    wait_s = LIMIT_POLL_S
    if reset:
        wait_s = min(LIMIT_MAX_WAIT_S, max(60, int(reset.group(1)) - time.time() + 60))
    log("usage_limit", day, message=error, waiting_s=round(wait_s))
    print(f"day {day}: usage limit, waiting {wait_s / 60:.0f} min and trying again", flush=True)
    save_state(game, meta, stopped_for="usage_limit")
    started = time.monotonic()
    time.sleep(wait_s)
    waited = round((time.monotonic() - started) * 1000)
    meta["usage_limit_wait_ms"] += waited
    save_state(game, meta)
    log("usage_limit_wait_over", day, waited_ms=waited)


def collect(game, meta, day, living):
    reports = {name: game.report(name) for name in living}
    pending = {}
    if PENDING.exists():
        saved = read_json(PENDING)
        pending = saved["answers"] if saved["day"] == day else {}
    for name in living:
        if name not in pending:
            log("report", day, name, text=reports[name])
    while True:
        todo = [n for n in living if n not in pending]
        if not todo:
            break
        with concurrent.futures.ThreadPoolExecutor(len(todo)) as pool:
            results = dict(zip(todo, pool.map(lambda n: ask(day, n, reports[n]), todo)))
        limited = None
        for name in todo:
            kind, answer, errors = results[name]
            if kind == "ok":
                pending[name] = answer
                log("answer", day, name, answer=answer)
                log("reason", day, name, text=answer.get("why", ""))
                log("message", day, name, text=answer.get("say", ""))
                log("notebook", day, name, text=answer.get("notebook", ""))
            elif kind == "failed":
                pending[name] = rest_answer(game, name)
                log("rest_fallback", day, name, why="both calls failed, so the agent rests for the day",
                    errors=errors, played=pending[name])
            elif kind == "signin":
                write_json(PENDING, {"day": day, "answers": pending})
                save_state(game, meta, stopped_for="signin")
                log("stopped", day, name, why="claude -p is not signed in", message=errors[-1])
                print("STOPPED: claude -p is not signed in. Sign in, then run this again to carry on.\n"
                      + scrub(errors[-1]), flush=True)
                sys.exit(3)
            else:
                limited = errors[-1]
        write_json(PENDING, {"day": day, "answers": pending})
        if limited:
            wait_for_limit(game, meta, day, limited)
    return {name: pending[name] for name in living}


DISASTERS = [
    ("storm", re.compile(r"^A storm hit the (north|middle|south)$")),
    ("meteor", re.compile(r"^A meteor hit \((\d+), (\d+)\)(?: and wrecked the (\w+))?$")),
    ("eruption", re.compile(r"^The vent at \((\d+), (\d+)\) erupted$")),
]


def record_day(day, before, game, answers, news):
    for s in game.steps:
        todo = answers.get(s["name"], {}).get("actions", [])
        asked = todo[s["action"] - 1] if s["action"] <= len(todo) else {"do": "wait"}
        log("action", day, s["name"], step=s["action"], do=s["do"], asked=asked, at=[s["x"], s["y"]],
            result=s["result"])
    meteors = []
    for line in news:
        for kind, pattern in DISASTERS:
            hit = pattern.match(line)
            if not hit:
                continue
            if kind == "storm":
                log("disaster", day, kind="storm", band=hit.group(1), text=line)
            elif kind == "eruption":
                log("disaster", day, kind="eruption", at=[int(hit.group(1)), int(hit.group(2))], text=line)
            else:
                meteors.append({"at": [int(hit.group(1)), int(hit.group(2))], "wrecked": hit.group(3)})
    if meteors:
        log("disaster", day, kind="meteors", impacts=meteors, text="; ".join(n for n in news if n.startswith("A meteor")))
    for name, agent in game.crew.items():
        for death in agent["deaths"][len(before["crew"][name]["deaths"]):]:
            log("death", day, name, cause=death["cause"], at=death["at"], lives_left=agent["lives"],
                respawns_on=agent["back_on"])
        if not before["crew"][name]["alive"] and agent["alive"]:
            log("respawn", game.day, name, at=[agent["x"], agent["y"]], lives_left=agent["lives"])
    log("day_end", day, gauges=game.gauges(), materials=game.materials, base_air=game.base_air,
        machines={m: game.count(m) for m in ("heater", "air_plant", "shelter")},
        crew={n: {k: a[k] for k in ("x", "y", "health", "air", "lives", "alive", "back_on")} for n, a in game.crew.items()},
        news=news, messages_for_tomorrow=game.messages, over=game.over)
    write_json(DAYS / f"{day:02d}.json", game.save())


def play():
    RUN.mkdir(exist_ok=True)
    write_briefings()
    game, meta = land_or_resume()
    if game.over:
        print("This game is already over:", game.over)
        return
    while not game.over:
        day = game.day
        living = [n for n, a in game.crew.items() if a["alive"]]
        if living:
            answers = collect(game, meta, day, living)
        else:
            answers = {}
            log("empty_day", day, why="nobody is alive but someone is due to respawn, so the day passes")
        log("day_start", day, answers_played=answers)
        before = game.save()
        news = game.play_day(answers)
        record_day(day, before, game, answers, news)
        save_state(game, meta)
        PENDING.unlink(missing_ok=True)
        g = game.gauges()
        print(f"day {day:2d} | {g['temperature']:6.1f} C | O2 {g['oxygen']:5.1f}% | water {g['water']:5.1f}% | "
              f"plants {g['plants']:5.1f}% | alive {sum(a['alive'] for a in game.crew.values())}", flush=True)
    total_ms = round((time.time() - meta["landed_at"]) * 1000)
    waits = meta["usage_limit_wait_ms"] + meta["runner_stopped_ms"]
    log("game_over", game.day - 1, result=game.over, total_real_ms=total_ms,
        usage_limit_wait_ms=meta["usage_limit_wait_ms"], runner_stopped_ms=meta["runner_stopped_ms"],
        playing_ms=total_ms - waits)
    save_state(game, meta, stopped_for="over")
    print("Result:", game.over, "on day", game.day - 1, flush=True)


def test():
    """One call to one agent with the landing report of a fresh planet. The real game is not touched."""
    write_briefings()
    name = "Asha"
    result = call_claude(name, Game(SEED).report(name))
    shown = scrub({k: result.get(k) for k in ("ok", "kind", "error", "model", "models_used", "duration_ms",
                                              "duration_api_ms", "wall_ms", "usage",
                                              "estimated_cost_usd_at_api_prices", "answer")})
    RUN.mkdir(exist_ok=True)
    write_json(RUN / "test_call.json", shown)
    print(json.dumps(shown, ensure_ascii=False, indent=1))
    for field in ("answer", "duration_ms", "usage"):
        print(f"{field}: {'present' if shown.get(field) is not None else 'MISSING'}")
    if result.get("kind") == "signin":
        print("STOPPED: claude -p is not signed in.")
        sys.exit(3)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    test() if sys.argv[1:] == ["test"] else play()
