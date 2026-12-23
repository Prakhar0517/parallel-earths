# Parallel Earths

Build and run a small experiment that plays like a game. Read this whole file, then start phase 1. This is the approved design, so skip any planning round. `planet.py`, next to this file, holds the physics and is already tested.

## The idea

Four copies of the same frozen Earth start at the same moment and get hit by the same disasters. Each copy has a different terraformer. The only way to change a planet is to edit a Terraform config, then run `terraform plan` and `terraform apply`.

The question: **does a team of Claude agents terraform a planet better than one Claude working alone, and is it worth the extra time and tokens?**

I'll publish this repo with the results, so every number has to come from a log. You are the builder and the referee, never a player.

## The four worlds

| World | Who terraforms it | Claude calls per turn |
|---|---|---|
| `nobody` | No one. This is the control. | 0 |
| `script` | Fixed rules, no AI, already in `planet.py`. Its winning turn is **par**. | 0 |
| `solo` | One Claude | 1 |
| `team` | Three leads who propose at the same time, then a commander who decides | 4 |

The team:

- **Climate lead**: temperature, ice and CO2
- **Life lead**: algae, forest and oxygen
- **Infrastructure lead**: power, points, shields, and repairs after disasters
- **Commander**: reads the three proposals and submits one plan

Every Claude gets the same full report each turn and runs on the same model (`sonnet`) with the same settings. Team members also see last turn's proposals and what the commander decided.

## The game

One turn is 10 years. A game lasts at most 30 turns.

| Gauge | Start | Green zone |
|---|---|---|
| Temperature | -30 °C | 8 to 22 °C |
| Ice cover | 100% | 20% or less |
| CO2 | 20,000 ppm | 5,000 ppm or less |
| Oxygen | 0% | 18 to 24% |
| Forest cover | 0% | 40% or more |

**A world wins when all five gauges are green for three turns in a row and `terraform plan` says "No changes" on each of those turns.** The planet has to hold without anyone touching it.

| Machine | Points | Power | What it does | The catch |
|---|---|---|---|---|
| `power` | 3 | +5 | Runs the other machines | Solar storms destroy it. If power drops below zero, everything that uses power stops |
| `mirror` | 4 | 0 | Warms the planet straight away | Keeps warming it after the ice is gone |
| `gas_factory` | 2 | -2 | Makes strong greenhouse gas | The gas stays for decades after the factory is removed |
| `algae` | 2 | 0 | Makes oxygen, eats CO2 | Needs open water and roughly 0 to 38 °C |
| `forest` | 3 | -1 | Makes oxygen, eats CO2 | Needs 5% oxygen and roughly 2 to 30 °C |
| `oxygen_plant` | 4 | -3 | Makes oxygen in any climate | Above 25% oxygen, forests burn |
| `scrubber` | 3 | -2 | Removes CO2 | Less CO2 also means a colder planet |
| `shield` | 4 | -1 | Halves disaster damage | Only the first two count |

Each world starts with 12 points, earns 12 more each turn and can hold up to 24. Removing a machine costs 1 point. A plan is rejected if it costs more points than the world has, leaves power below zero, or adds and removes more than 8 machines in total. A plan with no changes always passes.

Disasters: meteors destroy machines, a solar storm destroys power stations, a volcano blocks sunlight and adds CO2, a plague kills algae.

## One turn, step by step

1. The harness gives the player a report: the five gauges, algae cover, ocean iron, machines standing, power, points, the last disaster and what it destroyed, the last five turns, and the player's own notebook.
2. The player answers with how many of each machine it wants.
3. The harness writes those numbers to `machines.auto.tfvars.json` and runs `terraform plan -out=tfplan -detailed-exitcode`. Exit code 0 means "No changes".
4. The policy check reads `terraform show -json tfplan` and applies `policy()` from `planet.py`. If the plan is rejected, the player (for the team, the commander) gets the reason and one more try. If that fails too, set the config to what is standing now and build nothing this turn.
5. `terraform apply tfplan`.
6. Ten years pass. Call `planet.year()` ten times with the machine counts read from `terraform show -json`. The planet reacts only to what is in the state, never to what a player says.
7. Check for green, then apply any disaster from `disaster_schedule(seed)`. Take destroyed machines out with `terraform state rm`, highest number first. This is real drift: the next plan shows them as "to add".

## Terraform

Use this config in every world, each in its own folder under `worlds/`. It is tested on Terraform 1.17.

```hcl
variable "machines" {
  type = map(number)
}

locals {
  units = merge([
    for kind, n in var.machines : {
      for i in range(n) : format("%s-%02d", kind, i + 1) => kind
    }
  ]...)
}

resource "terraform_data" "machine" {
  for_each = local.units
  input    = { kind = each.value }
}
```

`terraform_data` is built in to Terraform, so there is no provider to download, no cloud and no bill. Destroying machines is a normal move here because nothing is real infrastructure. My laptop may be signed in to real cloud accounts, so the harness must refuse to run if a config contains a provider, a backend, a module or any resource type other than `terraform_data`.

## How to call a player

One `claude -p` call per player per turn, started from Python with the report on stdin:

```
claude -p --safe-mode --tools "" --model sonnet --output-format json --json-schema <schema> --system-prompt-file briefings/<role>.md --no-session-persistence
```

- `--safe-mode` keeps my plugins, hooks, skills and CLAUDE.md out, so every player starts clean.
- `briefings/` holds the exact text each role is given, so readers of the repo can check it.
- `--tools ""` means a player can't open `planet.py`, the disaster schedule or another world's logs.
- Each answer has `machines` (all eight counts), `reason` (under 60 words) and `notebook` (under 120 words). The notebook is the only memory a player carries from one turn to the next.
- Run the three leads at the same time, then the commander.

I'm on Windows with PowerShell, no Bash or WSL. Start every program from Python with a list of arguments, not a shell string, because the quotes in `terraform_data.machine["mirror-06"]` break in PowerShell.

If `claude -p` isn't signed in where you're running, stop and tell me. Never answer for a player. If a permission check blocks something, tell me what it blocked instead of working around it.

## What to record

The harness records everything with its own clock. Never ask a player how long it took.

- `runs/<seed>/<world>/events.jsonl`: one line per event, added to and never edited. Each line has the UTC time, turn, year, who acted, what happened and the full content.
- For every Claude call, save what the call returned: model, `duration_ms`, `duration_api_ms`, `usage` and `total_cost_usd`. That cost is an estimate at API prices, so label it that way.
- Keep every report, proposal, reason, notebook, plan output, rejection and disaster.
- Log time spent waiting on usage limits or retries separately, so it doesn't count as thinking time.
- Keep my user name, home folder paths, session IDs and keys out of the logs.

## Rules that keep it honest

- Don't edit `planet.py`.
- Solo and team get the same briefing: the text and tables under "The game", word for word, plus their role. Give no strategy tips and don't mention the script or par. Don't explain ocean iron either. Working out why oxygen isn't rising is part of the game.
- Once phase 1 passes, commit and tag `rules-v1`. The briefing, policy and harness are now frozen. If you find a bug later, fix it, tag `rules-v2` and replay every game.
- Report every game that starts, including crashes and losses.
- A script builds every number in the README from the logs. Anything that wasn't measured says "not measured".
- If the team loses to solo, or Claude loses to the script, that is the headline.

## Phases

**Phase 1: build it, no AI playing yet.** Done when all of these are true:

- `python planet.py` prints: `nobody` won 0 of 300, `heat_only` won 0 of 300, `script` won 300 of 300 with a median of turn 22.
- `script`, played through real Terraform, wins on turn 23 for seed 3 and on turn 22 for seeds 101, 102 and 103.
- A game you stop halfway picks up from the last finished turn and ends the same way.
- One test call to a player returns `structured_output`, `duration_ms` and `usage`. If a flag is missing, ask me to run `claude update`.

**Phase 2: pilot.** Play seed 3 in all four worlds. That is at most about 150 player calls, plus second tries. Run it in the background. Then build the replay page from those logs so I can watch it. **Stop there.** Show me the results table, what surprised you, and how much time and how many tokens phase 3 would take at that rate. Wait for my OK.

**Phase 3: full run.** Play seeds 101, 102 and 103 in all four worlds. The pilot doesn't count toward these results.

**Phase 4: finish the repo.** Commit and push at the end of every phase. Keep the repo private. I'll read the logs and make it public myself.

## The finished repo

`README.md`, in this order:

1. A short GIF of the replay
2. The question and its answer, in two sentences
3. A results table with one row per world and seed: won or not, winning turn, turns under or over par, thinking minutes, Terraform seconds, Claude calls, tokens, estimated cost, rejected plans, machines lost to disasters
4. One chart of green gauges per turn for each world
5. The three best moments, each with its turn number and the agent's own words from the log
6. How to run it again
7. Limits: three seeds is a demo, not a benchmark, and the team makes four times as many calls, so a team win could come from more thinking and not from teamwork

`docs/index.html`: the replay, one self-contained file that works on GitHub Pages. Four planets side by side, painted from the logs as ice, bare rock, ocean and forest. A play button and a turn slider, gauges under each planet, the agents' reasons scrolling past, and each disaster hitting all four planets at once.

`PROMPT.md`: this file, unchanged.
