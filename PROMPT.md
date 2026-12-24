# Parallel Earth

Put four Claude agents on a dead planet and let them terraform it into a living Earth. They can die. Each one respawns once. Record everything they do and how long they take.

Read this whole file, then start. This is the approved design, so skip any planning round. `planet.py`, next to this file, holds the rules of the planet and is already tested.

If this repo has work from the older version with four worlds and Terraform config files, commit it, then delete it. Only this file and `planet.py` count now.

## The game

The planet is a parallel Earth that froze over before life began: -40 °C, no oxygen, no open water, no plants. The crew lands at a small base in the middle of a 12 by 9 map.

| Agent | Job | Edge |
|---|---|---|
| Asha | Biologist | Plants up to 3 tiles at once |
| Bo | Engineer | Builds machines for less |
| Cruz | Miner | Mines more |
| Dia | Medic | Moves further and heals better |

One turn is one day. Each morning every living agent gets a report and picks up to three actions: move, mine, build, remove, plant, refill air, rest or help a crewmate. They can send the crew a message, which arrives the next morning.

**They win** when the planet is like Earth: 10 to 25 °C on average, 18% oxygen, water on 15% of the map and plants on 40% of the land. **They lose** if day 40 ends first or the whole crew is gone.

**They can die** by running out of air, freezing at night, or being caught in a storm, a meteor strike or an eruption. After the first death an agent misses a day, then respawns at the base with its notebook. After the second death it is gone for good.

## Your job

You build the program that runs the game, then you run it. You are not a player. `planet.py` decides what happens on the planet, and its opening comment lists the functions to use.

Each day, for every living agent:

1. Send `game.report(name)` to that agent. Ask all living agents at the same time.
2. Collect their answers and pass them to `game.play_day()`.
3. Write the log, save the game, and go on until `game.over` is set.

If nobody is alive but someone is due to respawn, call `play_day({})` to pass the day.

Each agent's turn is one `claude -p` call, started from Python with the report on stdin:

```
claude -p --safe-mode --tools "" --model sonnet --output-format json --json-schema <ANSWER_SCHEMA> --system-prompt-file briefings/<name>.md --no-session-persistence
```

- `briefings/<name>.md` is the exact text from `briefing(name)`. Don't add tips.
- `--safe-mode` and `--tools ""` keep my plugins out and stop agents from reading `planet.py`.
- The answer comes back in `structured_output`. If a call fails, try once more. If that fails too, that agent rests for the day and the log says why.
- If a usage limit stops the game, save it and continue from the same day later.

I'm on Windows with PowerShell, no Bash or WSL. Start programs from Python with a list of arguments, not a shell string, and read and write every file as UTF-8.

If `claude -p` isn't signed in, stop and tell me. Never answer for an agent. If a permission check blocks something, tell me what it blocked instead of working around it.

## Record everything

Your program keeps the time. Never ask an agent how long it took.

- `run/log.jsonl`: one line per event with the real time, day, agent and full content. Include every report, answer, reason, message, notebook, action and result, disaster, death and respawn.
- For every Claude call: model, `duration_ms`, `usage` and `total_cost_usd`. That cost is an estimate at API prices, so label it that way.
- `run/days/<day>.json`: the whole planet after each day, from `game.save()`.
- Total real time from landing to the end, with time spent waiting on usage limits counted separately.
- Keep my user name, folder paths, session IDs and keys out of the logs.

## Steps

1. Run `python planet.py`. Simple robots should win on day 19.
2. Build the program and make one test call to one agent. Check that `structured_output`, `duration_ms` and `usage` come back. If a flag is missing, ask me to run `claude update`.
3. Commit, then play the real game once with `Game(1)`, all the way to the end. That is at most 160 short Claude calls. Run it in the background.
4. Build the replay page and the README. Commit and push. Keep the repo private. I'll read the logs and make it public myself.

Don't edit `planet.py`. The first full game is the result, even if everyone dies on day 6. Don't replay it to get a better ending.

## What the repo shows

`docs/index.html` is the replay, one self-contained file that works on GitHub Pages. It should feel like watching a game:

- The planet map, changing from ice to water, bare ground, sprouts and forest
- Four small astronauts with name tags who walk, mine, build and plant, one action at a time (`game.steps` has each move)
- Storms, meteors and eruptions you can see
- A grave where an agent dies, and a clear moment when it respawns
- Temperature, oxygen, water and plants as four bars filling toward Earth
- The agents' messages and reasons as they happen
- Play, pause, speed and a day slider

`README.md`, in this order:

1. A short GIF of the replay
2. What happened, in two or three sentences
3. The result: won or lost, on which day, real time taken, Claude calls, tokens and estimated cost
4. One row per agent: deaths and causes, machines built, tiles planted, materials mined, crewmates helped, thinking time
5. The story of the game: the five biggest moments, with the agents' own words from the log
6. How to run it again

A script fills in every number in the README from the logs. Anything that wasn't measured says "not measured".
