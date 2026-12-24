"""planet.py: the rules of Parallel Earth. One turn is one day.

    python planet.py          watch simple robots (no AI) play one practice game
    python planet.py check    play 200 practice games and print the totals

The program that runs the game needs only these:
    game = Game(seed)               a new planet
    briefing(name)                  the system prompt for one agent
    game.report(name)               what that agent sees this morning
    game.play_day({name: answer})   play one day, answers follow ANSWER_SCHEMA; returns the news
    game.steps, game.save()         every action of that day, and the whole planet as JSON
    Game.load(saved)                carry on a stopped game
    game.over                       None, "won" or "lost: ..."

Claude agents must never see this file.
"""
import json
import random
import sys

WIDTH, HEIGHT, BASE = 12, 9, (6, 4)
MAX_DAYS, ACTIONS_PER_DAY, LIVES = 40, 3, 2
TANK, START_MATERIALS, START_BASE_AIR = 12, 20, 120
COST = {"heater": 9, "air_plant": 9, "shelter": 5}
CREW = {"Asha": "biologist", "Bo": "engineer", "Cruz": "miner", "Dia": "medic"}
PERKS = {
    "biologist": "Planting also covers up to 2 neighbouring tiles.",
    "engineer": "Machines cost 2 less when you build them.",
    "miner": "Mining gives 1 extra material.",
    "medic": "You can move 5 tiles per action, and help restores 60 health.",
}
BANDS = {"north": range(0, 3), "middle": range(3, 6), "south": range(6, 9)}

ANSWER_SCHEMA = {
    "type": "object",
    "properties": {
        "actions": {
            "type": "array", "minItems": 1, "maxItems": ACTIONS_PER_DAY,
            "items": {
                "type": "object",
                "properties": {
                    "do": {"enum": ["move", "mine", "build", "remove", "plant", "refill", "rest", "help"]},
                    "x": {"type": "integer"}, "y": {"type": "integer"},
                    "machine": {"enum": list(COST)}, "who": {"enum": list(CREW)},
                },
                "required": ["do"],
            },
        },
        "why": {"type": "string"},
        "say": {"type": "string"},
        "notebook": {"type": "string"},
    },
    "required": ["actions", "why", "say", "notebook"],
}


def distance(a, b):
    return max(abs(a[0] - b[0]), abs(a[1] - b[1]))


def briefing(name):
    """The exact text each agent is given once, as its system prompt."""
    others = ", ".join(f"{n} the {r}" for n, r in CREW.items() if n != name)
    return f"""You are {name}, the crew's {CREW[name]}, living on a parallel Earth that froze over before life began. It has no oxygen, no open water and no plants. Your crewmates are {others}.
Together you must terraform it into a living Earth within {MAX_DAYS} days.

THE GOAL: at the end of a day, all four must be true.
- Average temperature between 10 and 25 C (it starts at -40)
- Oxygen 18% or more (it starts at 0)
- Open water on 15% of the map or more
- Plants on 40% of the land or more

YOUR BODY: health 100, air tank {TANK}.
- Every action uses 1 air until the planet has 18% oxygen. With an empty tank, every action costs 35 health.
- Nights below 0 C cost health unless you sleep at the base or a shelter. There you gain 20 health instead.
- At 0 health you die. The first time, you respawn at the base after missing a day. The second time, you are gone for good.

YOUR DAY: up to {ACTIONS_PER_DAY} actions, in order. The whole crew acts at the same time.
- move (x, y): up to 3 tiles in any direction, diagonals included
- mine: +1 shared material on bare ground, +3 on ore
- build (machine): on your tile, which must be land with no machine or plants on it
- remove: take down the machine on your tile and get half its cost back
- plant: on your tile, which must be bare ground above 0 C with water within 2 tiles
- refill: fill your tank at the base or at an air plant. The base holds {START_BASE_AIR} air for everyone and never gets more. Air plants never run out.
- rest: +25 health at the base or a shelter, +10 anywhere else
- help (who): give a crewmate within 1 tile 30 health and up to 4 of your air

MACHINES, paid from the shared materials:
- heater ({COST['heater']}): warms the whole planet every day, twice as much on a vent. A warmer planet also loses heat faster, so each heater can only hold a certain temperature.
- air_plant ({COST['air_plant']}): adds oxygen every day and refills tanks
- shelter ({COST['shelter']}): protects everyone on its tile at night and in storms

THE PLANET
- The equator (y=4) is warmer than average and the poles (y=0 and y=8) are much colder.
- Ice above 0 C melts into water. Plants spread by themselves, grow into forest and make oxygen. They die in hard frost.
- Storms hit one band of the map at the end of the day: north (y 0-2), middle (y 3-5) or south (y 6-8). Anyone there outside a shelter or the base loses 50 health. Most storms are forecast, not all.
- Meteors come without warning. They wreck machines and can kill.
- Vents rumble in the morning before they erupt that evening. Being within 1 tile costs 60 health.

YOUR EDGE AS {CREW[name].upper()}: {PERKS[CREW[name]]}

Answer with your actions, "why" (one or two sentences), "say" (a short message the crew reads tomorrow morning) and "notebook" (under 100 words). The notebook is the only thing you remember from day to day, and it survives your death."""


class Game:
    def __init__(self, seed=1):
        self.seed, self.day, self.over = seed, 1, None
        self.heat, self.oxygen = 0.0, 0.0
        self.materials, self.base_air = START_MATERIALS, START_BASE_AIR
        self.crew = {n: {"role": r, "x": BASE[0], "y": BASE[1], "health": 100, "air": TANK, "lives": LIVES,
                         "alive": True, "back_on": None, "notebook": "", "deaths": []} for n, r in CREW.items()}
        self.news, self.messages = ["The crew has landed at the base."], []
        self.steps = []  # every action of the last day, in order, for the replay
        rng = self._rng("map")
        self.tiles = {}
        for y in range(HEIGHT):
            for x in range(WIDTH):
                icy = 0.85 if y in (0, 1, 7, 8) else 0.20
                roll = rng.random()
                land = "ice" if roll < icy else "ore" if roll > 0.93 else "bare"
                self.tiles[f"{x},{y}"] = {"land": land, "machine": None, "plant": 0, "clock": 0}
        for _ in range(3):  # vents, always in the habitable middle but away from the base
            x, y = int(rng.random() * WIDTH), 2 + int(rng.random() * 5)
            if distance((x, y), BASE) > 1:
                self.tile(x, y)["land"] = "vent"
        for x in range(5, 8):
            for y in range(3, 6):
                self.tile(x, y)["land"] = "bare"
        self.tile(4, 4)["land"] = "ice"

    # ----- helpers -----
    def _rng(self, label):
        return random.Random(f"{self.seed}/{label}")

    def tile(self, x, y):
        return self.tiles[f"{x},{y}"]

    def near(self, x, y, reach):
        return [(i, j) for j in range(max(0, y - reach), min(HEIGHT, y + reach + 1))
                for i in range(max(0, x - reach), min(WIDTH, x + reach + 1)) if (i, j) != (x, y)]

    def local_temp(self, y):
        return -40 + self.heat + 8 - 6 * abs(y - 4)

    def count(self, machine):
        return sum(t["machine"] == machine for t in self.tiles.values())

    def safe(self, x, y):
        return (x, y) == BASE or self.tile(x, y)["machine"] == "shelter"

    def gauges(self):
        land = [t for t in self.tiles.values() if t["land"] not in ("ice", "water")]
        water = sum(t["land"] == "water" for t in self.tiles.values())
        return {"temperature": round(-40 + self.heat, 1), "oxygen": round(self.oxygen, 1),
                "water": round(100 * water / len(self.tiles), 1),
                "plants": round(100 * sum(t["plant"] > 0 for t in land) / len(land), 1)}

    def earthlike(self):
        g = self.gauges()
        return 10 <= g["temperature"] <= 25 and g["oxygen"] >= 18 and g["water"] >= 15 and g["plants"] >= 40

    def event_today(self):
        """What hits the planet this evening: (kind, detail, forecast shown to the crew or None)."""
        rng = self._rng(f"event {self.day}")
        if self.day < 4 or rng.random() > 0.60:
            return None
        roll = rng.random()
        if roll < 0.5:
            band = list(BANDS)[int(rng.random() * 3)]
            known = rng.random() < 0.7
            return "storm", band, f"A storm will hit the {band} tonight." if known else None
        if roll < 0.8:
            return "meteors", [(int(rng.random() * WIDTH), int(rng.random() * HEIGHT)) for _ in range(5)], None
        vents = [tuple(map(int, k.split(","))) for k, t in self.tiles.items() if t["land"] == "vent"]
        if not vents:
            return None
        x, y = vents[int(rng.random() * len(vents))]
        return "eruption", (x, y), f"The vent at ({x}, {y}) is rumbling and will erupt tonight."

    # ----- what an agent sees each morning -----
    def draw_map(self):
        letters = {"ice": "#", "water": "~", "bare": ".", "ore": "o", "vent": "^"}
        rows = ["     x " + " ".join(f"{x:2d}" for x in range(WIDTH))]
        for y in range(HEIGHT):
            row = []
            for x in range(WIDTH):
                t = self.tile(x, y)
                c = "B" if (x, y) == BASE else t["machine"][0].upper() if t["machine"] else \
                    " pPF"[t["plant"]] if t["plant"] else letters[t["land"]]
                row.append(f" {c}")
            rows.append(f"y={y} {self.local_temp(y):4.0f}C" [:8].ljust(8) + " ".join(row))
        return "\n".join(rows)

    def report(self, name):
        me, g, event = self.crew[name], self.gauges(), self.event_today()
        crew = "\n".join(
            f"- {n} ({a['role']}): " + (f"at ({a['x']}, {a['y']}), health {a['health']}, air {a['air']}, {a['lives']} "
                                        f"{'lives' if a['lives'] > 1 else 'life'} left" if a["alive"] else
                                        f"dead, respawns on day {a['back_on']}" if a["lives"] else "gone for good")
            for n, a in self.crew.items())
        return f"""DAY {self.day} of {MAX_DAYS}

PLANET: temperature {g['temperature']} C (goal 10 to 25), oxygen {g['oxygen']}% (goal 18), water {g['water']}% (goal 15), plants {g['plants']}% of land (goal 40)
SHARED: {self.materials} materials, {self.base_air} air left at the base, {self.count('heater')} heaters, {self.count('air_plant')} air plants, {self.count('shelter')} shelters
VENTS: {', '.join('(' + k.replace(',', ', ') + ')' for k, t in self.tiles.items() if t['land'] == 'vent') or 'none'}
FORECAST: {event[2] if event and event[2] else 'Nothing expected.'}

YOU: at ({me['x']}, {me['y']}), health {me['health']}, air {me['air']}, {'last life' if me['lives'] == 1 else '2 lives'}
CREW:
{crew}

MAP (y=4 is the equator, each row shows its own temperature)
{self.draw_map()}
B base, H heater, A air plant, S shelter, # ice, ~ water, . bare ground, o ore, ^ vent, p sprouts, P plants, F forest

YESTERDAY:
{chr(10).join('- ' + n for n in self.news) or '- Nothing to report.'}

MESSAGES FROM THE CREW:
{chr(10).join('- ' + m for m in self.messages) or '- None.'}

YOUR NOTEBOOK: {me['notebook'] or '(empty)'}"""

    # ----- one day -----
    def play_day(self, answers):
        """answers = {name: answer dict} for every living agent. Returns the day's events."""
        self.news, self.messages, self.steps, today = [], [], [], self.event_today()
        for name, answer in answers.items():
            self.crew[name]["notebook"] = str(answer.get("notebook", ""))[:900]
            if answer.get("say"):
                self.messages.append(f"{name}: {str(answer['say'])[:300]}")
        names = list(CREW)
        order = names[self.day % 4:] + names[:self.day % 4]
        for step in range(ACTIONS_PER_DAY):
            for name in order:
                me = self.crew[name]
                if not me["alive"]:
                    continue
                todo = answers.get(name, {}).get("actions", [])
                action = todo[step] if step < len(todo) else {"do": "wait"}
                result = self._act(name, me, action)
                if result:
                    self.news.append(f"{name} {result}")
                self.steps.append({"action": step + 1, "name": name, "do": action.get("do"),
                                   "x": me["x"], "y": me["y"], "result": result or "ok"})
                if self.oxygen < 18 and action.get("do") != "refill":
                    if me["air"] > 0:
                        me["air"] -= 1
                    else:
                        self._hurt(name, 35, "ran out of air")
        if today:
            self._disaster(*today[:2])
        self._night()
        self._grow_planet()
        if self.earthlike():
            self.over = "won"
        elif not any(a["alive"] or a["lives"] for a in self.crew.values()):
            self.over = "lost: the whole crew is gone"
        elif self.day >= MAX_DAYS:
            self.over = "lost: out of time"
        self.day += 1
        for name, a in self.crew.items():
            if not a["alive"] and a["lives"] and self.day >= a["back_on"]:
                a.update(alive=True, health=100, air=TANK, x=BASE[0], y=BASE[1], back_on=None)
                self.news.append(f"{name} respawned at the base, on the last life")
        return list(self.news)

    def _act(self, name, me, action):
        do, x, y = action.get("do"), me["x"], me["y"]
        here, role = self.tile(x, y), me["role"]
        if do == "move":
            to = (action.get("x", x), action.get("y", y))
            reach = 5 if role == "medic" else 3
            if not (0 <= to[0] < WIDTH and 0 <= to[1] < HEIGHT):
                return f"tried to walk off the map to {to}"
            if distance((x, y), to) > reach:
                return f"could not reach {to} from ({x}, {y}): more than {reach} tiles away"
            me["x"], me["y"] = to
            return None
        if do == "mine":
            if here["machine"] or here["plant"] or (x, y) == BASE or here["land"] not in ("bare", "ore"):
                return f"found nothing to mine at ({x}, {y})"
            got = (3 if here["land"] == "ore" else 1) + (1 if role == "miner" else 0)
            self.materials += got
            return f"mined {got} material{'s' if got > 1 else ''} at ({x}, {y})"
        if do == "build":
            machine = action.get("machine")
            if machine not in COST:
                return "tried to build without naming a machine"
            price = COST[machine] - (2 if role == "engineer" else 0)
            if here["machine"] or here["plant"] or (x, y) == BASE or here["land"] in ("ice", "water"):
                return f"could not build {machine} at ({x}, {y}): the tile is not free land"
            if self.materials < price:
                return f"could not build {machine}: it costs {price} and the crew had {self.materials}"
            self.materials -= price
            here["machine"] = machine
            return f"built {'an' if machine == 'air_plant' else 'a'} {machine} at ({x}, {y})" + (" on a vent" if here["land"] == "vent" else "")
        if do == "remove":
            if not here["machine"]:
                return f"found no machine to remove at ({x}, {y})"
            gone, here["machine"] = here["machine"], None
            self.materials += COST[gone] // 2
            return f"removed the {gone} at ({x}, {y})"
        if do == "plant":
            if not self._can_plant(x, y):
                return f"could not plant at ({x}, {y}): it needs bare ground above 0 C with water within 2 tiles"
            here.update(plant=1, clock=0)
            extra = [p for p in self.near(x, y, 1) if self._can_plant(*p)][:2] if role == "biologist" else []
            for p in extra:
                self.tile(*p).update(plant=1, clock=0)
            return f"planted {1 + len(extra)} tile{'s' if extra else ''} at ({x}, {y})"
        if do == "refill":
            if here["machine"] == "air_plant":
                me["air"] = TANK
                return None
            if (x, y) == BASE:
                got = min(TANK - me["air"], self.base_air)
                me["air"] += got
                self.base_air -= got
                return None if got or me["air"] == TANK else "found the base's air tanks empty"
            return f"could not refill at ({x}, {y}): no air there"
        if do == "rest":
            me["health"] = min(100, me["health"] + (25 if self.safe(x, y) else 10))
            return None
        if do == "help":
            who = action.get("who")
            other = self.crew.get(who)
            if not other or who == name or not other["alive"] or distance((x, y), (other["x"], other["y"])) > 1:
                return f"could not reach {who} to help"
            other["health"] = min(100, other["health"] + (60 if role == "medic" else 30))
            air = max(0, min(4, me["air"], TANK - other["air"]))
            me["air"] -= air
            other["air"] += air
            return f"helped {who}"
        return None

    def _can_plant(self, x, y):
        t = self.tile(x, y)
        return ((x, y) != BASE and t["land"] == "bare" and not t["machine"] and not t["plant"]
                and self.local_temp(y) > 0 and any(self.tile(*p)["land"] == "water" for p in self.near(x, y, 2)))

    def _hurt(self, name, amount, cause):
        me = self.crew[name]
        if not me["alive"]:
            return
        me["health"] = max(0, me["health"] - round(amount))
        if me["health"] == 0:
            me["alive"], me["lives"] = False, me["lives"] - 1
            me["deaths"].append({"day": self.day, "cause": cause, "at": [me["x"], me["y"]]})
            me["back_on"] = self.day + 2 if me["lives"] else None
            self.news.append(f"{name} DIED at ({me['x']}, {me['y']}): {cause}. "
                             + (f"Respawns on day {me['back_on']}." if me["lives"] else "Gone for good."))

    def _disaster(self, kind, detail):
        if kind == "storm":
            self.news.append(f"A storm hit the {detail}")
            for n, a in self.crew.items():
                if a["y"] in BANDS[detail] and not self.safe(a["x"], a["y"]):
                    self._hurt(n, 50, "caught in a storm")
        elif kind == "eruption":
            self.news.append(f"The vent at {detail} erupted")
            for n, a in self.crew.items():
                if distance((a["x"], a["y"]), detail) <= 1:
                    self._hurt(n, 60, "caught in an eruption")
        else:
            for x, y in detail:
                t, wrecked = self.tile(x, y), ""
                if (x, y) != BASE:
                    if t["machine"]:
                        wrecked = f" and wrecked the {t['machine']}"
                    t.update(machine=None, plant=0)
                self.news.append(f"A meteor hit ({x}, {y}){wrecked}")
                for n, a in self.crew.items():
                    d = distance((a["x"], a["y"]), (x, y))
                    if d <= 1 and (a["x"], a["y"]) != BASE:
                        self._hurt(n, 90 if d == 0 else 35, "hit by a meteor")

    def _night(self):
        for name, a in self.crew.items():
            if a["alive"]:
                if self.safe(a["x"], a["y"]):
                    a["health"] = min(100, a["health"] + 20)
                else:
                    self._hurt(name, max(0, min(12, -self.local_temp(a["y"]) / 3)), "froze in the night")

    def _grow_planet(self):
        heaters = sum(2 if t["land"] == "vent" else 1 for t in self.tiles.values() if t["machine"] == "heater")
        self.heat += 1.1 * heaters - 0.08 * self.heat
        plants = sum(t["plant"] for t in self.tiles.values())
        self.oxygen += 0.45 * self.count("air_plant") + 0.012 * plants - 0.02 * self.oxygen
        rng, sprouts = self._rng(f"growth {self.day}"), []
        for y in range(HEIGHT):
            warm = self.local_temp(y)
            for x in range(WIDTH):
                t, roll = self.tile(x, y), rng.random()
                if t["land"] == "ice" and warm > 0:
                    t["clock"] += 1
                    if t["clock"] >= 2:
                        t.update(land="water", clock=0)
                elif t["land"] == "water" and warm < -3:
                    t.update(land="ice", clock=0)
                if t["plant"]:
                    if warm < -5:
                        t["plant"] -= 1
                    else:
                        t["clock"] += 1
                        if t["plant"] < 3 and t["clock"] >= 3:
                            t.update(plant=t["plant"] + 1, clock=0)
                        if t["plant"] >= 2 and roll < 0.30:
                            free = [p for p in self.near(x, y, 1) if self._can_plant(*p)]
                            if free:
                                sprouts.append(free[int(roll / 0.30 * len(free))])
        for p in sprouts:
            self.tile(*p).update(plant=1, clock=0)

    # ----- saving, so a stopped game can carry on -----
    def save(self):
        return json.loads(json.dumps(self.__dict__))

    @classmethod
    def load(cls, state):
        game = cls(state["seed"])
        game.__dict__.update(json.loads(json.dumps(state)))
        return game
# ---------- simple robots, only for the practice game ----------

def robot(game, name):
    """Three actions from a few fixed rules. Good enough to prove the planet can be saved."""
    me, todo = game.crew[name], []
    pos, air, health, bank = (me["x"], me["y"]), me["air"], me["health"], game.materials
    event = game.event_today()
    warning = event if event and event[2] else None
    want_heat, want_air = (6 if game.heat < 48 else 5), 4
    taken = set()

    def step_to(target):
        reach = 5 if me["role"] == "medic" else 3
        clip = lambda d: max(-reach, min(reach, d))
        return pos[0] + clip(target[0] - pos[0]), pos[1] + clip(target[1] - pos[1])

    def closest(test):
        spots = [(x, y) for y in range(HEIGHT) for x in range(WIDTH) if (x, y) not in taken and test(x, y)]
        return min(spots, key=lambda p: (distance(p, pos), p), default=None)

    def go_or(target, action):
        nonlocal pos
        if target is None:
            return {"do": "rest"}
        if pos != target:
            pos = step_to(target)
            return {"do": "move", "x": pos[0], "y": pos[1]}
        return action

    heat_units = sum(2 if t["land"] == "vent" else 1 for t in game.tiles.values() if t["machine"] == "heater")
    air_plants = game.count("air_plant")
    for left in range(ACTIONS_PER_DAY, 0, -1):
        source = closest(lambda x, y: game.tile(x, y)["machine"] == "air_plant" or ((x, y) == BASE and game.base_air > 0))
        haven = closest(game.safe)
        danger = warning and ((warning[0] == "storm" and pos[1] in BANDS[warning[1]])
                              or (warning[0] == "eruption" and distance(pos, warning[1]) <= 2))
        free = lambda x, y: ((x, y) != BASE and game.tile(x, y)["land"] in ("bare", "vent", "ore")
                             and not game.tile(x, y)["machine"] and not game.tile(x, y)["plant"])
        if game.oxygen < 18 and air <= 3 + distance(pos, source or BASE) // 3:
            act = go_or(source, {"do": "refill"})
        elif (danger and left <= 2) or health < 45:
            act = go_or(haven, {"do": "rest"})
        elif me["role"] == "engineer" and game.heat > 60 and heat_units > 4:
            act = go_or(closest(lambda x, y: game.tile(x, y)["machine"] == "heater"), {"do": "remove"})
            if act["do"] == "remove":
                taken.add(pos)
                heat_units -= 2 if game.tile(*pos)["land"] == "vent" else 1
        elif me["role"] == "engineer" and bank >= 7 and (heat_units < want_heat or air_plants < want_air):
            kind = "heater" if heat_units < 3 or (air_plants >= want_air) or (air_plants > 0 and heat_units <= air_plants + 2 and heat_units < want_heat) else "air_plant"
            spot = closest(lambda x, y: free(x, y) and game.tile(x, y)["land"] == "vent") if kind == "heater" else None
            spot = spot or closest(lambda x, y: free(x, y) and abs(y - 4) <= 2)
            act = go_or(spot, {"do": "build", "machine": kind})
            if act["do"] == "build":
                bank -= 7
                taken.add(pos)
                heat_units += (kind == "heater")
                air_plants += (kind == "air_plant")
        elif me["role"] in ("biologist", "medic") and closest(game._can_plant):
            act = go_or(closest(game._can_plant), {"do": "plant"})
            taken.add(pos) if act["do"] == "plant" else None
        else:
            ore = closest(lambda x, y: free(x, y) and game.tile(x, y)["land"] == "ore" and abs(y - 4) <= 2)
            ground = closest(lambda x, y: free(x, y) and game.tile(x, y)["land"] == "bare")
            act = go_or(ore or ground, {"do": "mine"})
        air = TANK if act["do"] == "refill" else air - 1
        todo.append(act)
    return {"actions": todo, "why": "", "say": "", "notebook": ""}


def practice(seed, show=False, player=robot):
    game = Game(seed)
    while not game.over:
        day = game.day
        news = game.play_day({n: player(game, n) for n, a in game.crew.items() if a["alive"]})
        if show:
            g = game.gauges()
            loud = [n for n in news if any(w in n for w in ("removed", "DIED", "respawned", "storm", "meteor hit", "erupted", "built"))]
            print(f"day {day:2d} | {g['temperature']:5.1f} C | oxygen {g['oxygen']:4.1f}% | water {g['water']:4.1f}% | "
                  f"plants {g['plants']:4.1f}% | " + "; ".join(loud))
    if show:
        print(game.draw_map())
        print("\nResult:", game.over, "on day", game.day - 1)
    return game


if __name__ == "__main__":
    if sys.argv[1:] == ["check"]:
        games = [practice(seed) for seed in range(200)]
        won = sorted(g.day - 1 for g in games if g.over == "won")
        deaths = [len(a["deaths"]) for g in games for a in g.crew.values()]
        print(f"robots won {len(won)} of 200, usually on day {won[len(won) // 2] if won else '-'}, "
              f"with {sum(deaths) / 200:.1f} deaths per game")
    else:
        practice(1, show=True)
