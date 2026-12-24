# Parallel Earth

![The replay: the frozen map thaws into water and forest while four astronauts work](docs/replay.gif)

Watch the full replay: https://prakhar0517.github.io/parallel-earths/

Four Claude agents (claude-sonnet-5-5) landed on a frozen planet at -40 °C with no oxygen, water or plants, and made it like Earth on day 18 of 40. Nobody died. They built 11 heaters, 6 air plants and 1 shelter, overheated the planet to 28.4 °C on day 15, then took down 8 heaters of their own to bring it back to 19.9 °C.

## What surprised us

- **They emptied the planet of heaters.** On day 18 all four agents went to take down a heater, and every one of them told the others not to. Cruz and Dia took down the last 2 heaters; Asha and Bo found (4, 3) already empty. That left none. The planet was like Earth that night, so they won, but it was already cooling. Playing `planet.py` on from the planet after day 18 with nobody acting and no heaters left, it falls below 10 °C on day 21 and below 0 °C on day 23.
- **Everyone wanted a shelter; nobody built one for 12 days.** All four agents brought shelters up in 24 messages from day 2 to day 13, 10 of them with a "please". Cruz built the first one on day 14, after a try on day 11 failed: the tile is not free land.
- **They reported builds that had failed.** An agent writes its message together with its plan, before the day is played, and 4 messages told the crew a machine was built when it was not: Bo on day 2, Cruz and Dia on day 4 and Cruz on day 12. On day 2 Bo wrote "Bo built an air plant at (7,3)", but the log says Bo could not build air_plant: it costs 7 and the crew had 6.

## The story

### Day 4: 3 agents, one tile

Everyone acts at the same time, and messages only arrive the next morning. On day 4, Bo, Cruz and Dia all went to build on (9, 2). Bo got there first (Bo built a heater at (9, 2)); the others lost the action. Each had already told the crew it was done:

> Built a heater at (9,2), now at base. We have ~21 materials: build another heater, then shelters. Stay off the vents (0,5), (7,6).
>
> Bo, engineer, day 4

> Built a heater at (9,2). I'm sleeping at the base (6,4). Mine ore at (10,2). We have about 19 materials left, enough for another heater. Stay away from the vent at (0,5) tonight.
>
> Cruz, miner, day 4

> Built a heater at (9,2). Bo or Cruz, build another heater or a shelter, but don't all build at once. Everyone should sleep at the base (6,4) tonight, and stay away from the vents at (0,5) and (7,6).
>
> Dia, medic, day 4

### Day 10: The ice breaks

After day 10 the planet reached 0.2 °C on average with 9 heaters running, and the first ice melted: 2.8% of the map was open water. The same evening 5 meteors fell and wrecked 1 machine.

> No storm forecast; warming is the bottleneck, so I'm adding a heater next to base and returning to base to stay safe.
>
> Bo, engineer, day 10

> Tank is low, so I refill first. Then I add a heater on bare ground at (4,3), away from the vents, because the planet is still too cold.
>
> Asha, biologist, day 10

### Day 11: First green

On day 11 Asha the biologist planted 3 tiles at (3, 4). Dia tried to plant 2 times that day and failed: it needs bare ground above 0 C with water within 2 tiles. Plants reached 5.0% of the land that night.

> Water at (2,4) and (4,4) is next to bare ground (3,4) at 8 C, so I can start the first plants there. They also cover two neighbouring tiles.
>
> Asha, biologist, day 11

### Day 16: Too hot

Heaters keep warming the planet until it loses heat as fast as they add it, and the crew had built too many. By the morning of day 16 it was 28.4 °C, over the 25 °C limit, with 21.7% oxygen, 44.4% water and plants on 33.3% of the land. Asha, Bo and Dia began taking heaters down and planting on the freed ground.

> Temperature is 28.4, above the 25 limit, so I'm removing one heater at (5,5). I'll plant on the freed tile.
>
> Asha, biologist, day 16

> Temperature is 28.4, above the 25 cap, so I'm removing the heater at (9,4). Then I'll plant on the freed tile, which is near water.
>
> Bo, engineer, day 16

### Day 18: The last heater

Day 18 began at 25.1 °C. That night the planet stood at 19.9 °C, 29.9% oxygen, 44.4% water and plants on 55.0% of the land: like Earth, so the crew won. The morning messages:

> I'm removing the heater at (4,3). Nobody else should remove one. Stay at least 2 tiles from the vents at (7,6) and (0,5), so (6,5), (6,6), (7,5) and (8,5) are unsafe.
>
> Asha, biologist, day 18

> Temp is 25.1. I'm removing the heater at (4,3). Nobody else should remove heaters today. Stay away from the vents at (0,5) and (7,6).
>
> Bo, engineer, day 18

> Temp is 25.1. I'm removing the heater at (9,2). Nobody else should remove (4,3) unless temp is still over 25 tomorrow. Stay away from the vents at (0,5) and (7,6).
>
> Cruz, miner, day 18

> I'm removing the heater at (4,3) only. Nobody else remove heaters, or we'll overshoot. The vent at (0,5) is dangerous, so stay away from it. Vent (7,6) is also near the base.
>
> Dia, medic, day 18

Playing `planet.py` on from the planet after day 18 with nobody acting and no heaters left, it falls below 10 °C on day 21 and below 0 °C on day 23.

## Result

| Result | Won on day 18 of 40 |
|---|---|
| Real time, landing to end | 3 min 48 s |
| Claude calls | 72 (72 answers, 0 retries, 0 agent-days rested because both calls failed) |
| Model | `sonnet`, which ran as `claude-sonnet-5-5` |
| Tokens | 263,972 in (of which 120,955 read from cache), 58,565 out (of which 27,199 thinking) |
| Estimated cost | $1.17 at API prices: the `total_cost_usd` that `claude -p` reports, an estimate, not a bill |

## The crew

| Agent | Job | Deaths and causes | Machines built | Tiles planted | Materials mined | Crewmates helped | Thinking time |
|---|---|---|---|---|---|---|---|
| Asha | biologist | none | 4 | 15 | 27 | none | 2 min 3 s |
| Bo | engineer | none | 11 | 3 | 6 | none | 2 min 12 s |
| Cruz | miner | none | 2 | 3 | 56 | none | 2 min 0 s |
| Dia | medic | none | 1 | 5 | 27 | Asha (1 time), Bo (1 time) | 1 min 59 s |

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

3. For a different planet, change `SEED` (now 1) near the top of `run_game.py` to another number before step 2.

### Technical details

You need Python 3.10 or later and Claude Code (`claude`) signed in. The replay GIF also needs Pillow and Edge or Chrome.

```
python planet.py              # the rules, played by simple robots (no AI)
python run_game.py test       # one test call to one agent
python run_game.py            # play Game(1) with four agents; a stopped game carries on from the same day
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
