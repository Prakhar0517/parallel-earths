"""planet.py: the physics of Parallel Earths. One turn is 10 years.

    python planet.py      check the balance: 300 games for each player that needs no AI
    python planet.py 3    watch the simple script play seed 3, turn by turn

Claude players must never see this file.
"""
import math
import random
import statistics
import sys

MACHINES = {  # name: (cost in points, power made or used)
    "power": (3, 5),
    "mirror": (4, 0),
    "gas_factory": (2, -2),
    "algae": (2, 0),
    "forest": (3, -1),
    "oxygen_plant": (4, -3),
    "scrubber": (3, -2),
    "shield": (4, -1),
}
INCOME = 12       # points per turn, also the starting budget
SAVINGS_CAP = 24  # most points a world can hold
MAX_CHANGES = 8   # machines added or removed in one turn
MAX_TURNS = 30


def clamp(x, lo=0.0, hi=1.0):
    return max(lo, min(hi, x))


# ---------- budget, power and the policy check ----------

def power(m):
    return sum(MACHINES[k][1] * n for k, n in m.items())


def running(m):
    """If power is below zero, every machine that uses power stands still."""
    return dict(m) if power(m) >= 0 else {k: n if MACHINES[k][1] >= 0 else 0 for k, n in m.items()}


def plan_cost(old, new):
    """Adding costs the machine's price. Removing costs 1 point."""
    return sum(MACHINES[k][0] * max(0, new[k] - old[k]) + max(0, old[k] - new[k]) for k in MACHINES)


def policy(old, new, points):
    """Return None if the plan is allowed, or the reason it is rejected."""
    changes = sum(abs(new[k] - old[k]) for k in MACHINES)
    if changes == 0:
        return None
    if plan_cost(old, new) > points:
        return f"over budget: costs {plan_cost(old, new)}, you have {points}"
    if power(new) < 0:
        return f"not enough power: {power(new)} after this plan"
    if changes > MAX_CHANGES:
        return f"too many changes: {changes}, the limit is {MAX_CHANGES}"
    return None


# ---------- the planet ----------

def disaster_schedule(seed):
    """Same seed, same disasters, in every world. Returns {turn: (kind, strength 0 to 1)}."""
    kinds = ["meteors", "solar_storm", "volcano", "algae_plague"]
    rng, turn, schedule = random.Random(seed), 3, {}
    while turn < MAX_TURNS:
        turn += 2 + int(rng.random() * 3)
        schedule[turn] = (kinds[int(rng.random() * 4)], rng.random())
    return schedule


class Planet:
    def __init__(self):
        self.temp = -30.0    # C
        self.ice = 1.0       # share of the surface
        self.co2 = 20000.0   # ppm
        self.oxygen = 0.0    # % of the air
        self.forest = 0.0    # share of the land
        self.algae = 0.0     # share of the ocean
        self.iron = 1.0      # unrusted iron left in the ocean
        self.gas = 0.0       # warming from greenhouse gas, W/m2
        self.ash = 0.0       # cooling from volcanic ash, W/m2

    def green(self):
        return (8 <= self.temp <= 22 and self.ice <= 0.20 and self.co2 <= 5000
                and 18 <= self.oxygen <= 24 and self.forest >= 0.40)

    def year(self, m):
        """Advance one year. m = {machine: count}, read from the Terraform state."""
        m = running(m)
        # Heat. Ice reflects sunlight, so once it melts the planet warms much faster.
        sun = 340 * (0.70 - 0.35 * self.ice)
        blanket = 5.35 * math.log(self.co2 / 280) + self.gas + 3 * m["mirror"] - self.ash
        self.temp += 0.20 * ((sun + blanket - 210) / 2 - self.temp)
        self.ice += clamp(clamp((5 - self.temp) / 20) - self.ice, -0.06, 0.04)
        # Greenhouse gas outlives its factories. Oxygen slowly destroys it.
        self.gas += 0.40 * m["gas_factory"] - (0.04 + 0.001 * self.oxygen) * self.gas
        self.ash *= 0.75
        # Life needs open water and the right temperature. Forests also need 5% oxygen.
        self.algae = self._grow(self.algae, m["algae"], 19, 21, 0.10 + 0.04 * min(m["algae"], 5))
        self.forest = self._grow(self.forest, m["forest"], 16, 15, 0.06 + 0.03 * min(m["forest"], 5),
                                 allowed=self.oxygen >= 5)
        if self.oxygen > 25:
            self.forest *= 1 - 0.02 * (self.oxygen - 25)  # wildfires
        # Oxygen. Iron in the old ocean rusts first and swallows most of it.
        made = 0.38 * self.algae + 0.18 * self.forest + 0.07 * m["oxygen_plant"]
        if self.ice < 0.9 and self.iron > 0:
            rust = min(0.8 * made, self.iron * 5)
            self.iron = max(0.0, self.iron - rust / 5)
            made -= rust
        self.oxygen += made - 0.025 * self.oxygen
        # Carbon. Volcanoes add it. Rain, life and scrubbers remove it.
        self.co2 += 20 - self.co2 * (0.002 * (1 - self.ice) + 0.04 * self.algae
                                     + 0.03 * self.forest + 0.015 * m["scrubber"])
        self.co2 = max(self.co2, 60)

    def _grow(self, size, stations, best_temp, spread, rate, allowed=True):
        fit = clamp(1 - ((self.temp - best_temp) / spread) ** 2) * (1 - self.ice) * allowed
        if fit < 0.02:
            return size * 0.85  # dying back
        size = max(size, 0.02 * stations)
        return clamp(size + rate * size * (1 - size / fit))

    def disaster(self, kind, strength, m):
        """Hit the planet. Returns {machine: number destroyed}. Each shield, up to two, halves the damage."""
        damage, lost = 0.5 ** min(running(m)["shield"], 2), {}
        if kind == "meteors":
            targets = [k for k in m if k not in ("power", "shield")]
            for _ in range(round((2 + 3 * strength) * damage)):
                hit = max(targets, key=lambda k: m[k] - lost.get(k, 0))
                if m[hit] > lost.get(hit, 0):
                    lost[hit] = lost.get(hit, 0) + 1
        elif kind == "solar_storm":
            lost["power"] = min(m["power"], round((1 + 2 * strength) * damage))
        elif kind == "volcano":
            self.ash += (8 + 8 * strength) * damage
            self.co2 += (1500 + 2500 * strength) * damage
        elif kind == "algae_plague":
            self.algae *= 1 - (0.3 + 0.4 * strength) * damage
        return {k: n for k, n in lost.items() if n}


# ---------- players that need no AI ----------

def toward(old, points, want):
    """Move the counts toward `want`, in order, as far as the policy allows."""
    new = dict(old)
    while power(new) < 0 and plan_cost(old, {**new, "power": new["power"] + 1}) <= points:
        new["power"] += 1  # repair storm damage first
    for k, n in want.items():
        while new[k] != n:
            step = {**new, k: new[k] + (1 if n > new[k] else -1)}
            if power(step) < 0:
                step["power"] += 1
            if policy(old, step, points):
                break
            new = step
    return new if policy(old, new, points) is None else dict(old)


def nobody(planet, m, points):
    return dict(m)


def heat_only(planet, m, points):
    return toward(m, points, {"mirror": 8, "gas_factory": 6, "algae": 3, "forest": 3})


def script(planet, m, points):
    """Par. Heat until half the ice is gone, stop heating, plant life, then leave it alone."""
    if planet.ice > 0.5:
        return toward(m, points, {"mirror": 6, "gas_factory": 4})
    if planet.green():
        return dict(m)
    return toward(m, points, {
        "gas_factory": 0,
        "mirror": max(0, m["mirror"] - 3) if planet.temp > 22 else m["mirror"],
        "algae": 3,
        "forest": 3 if planet.oxygen >= 5 else 0,
    })


def play(player, seed, show=False):
    """One full game in pure Python. Returns the winning turn, or None."""
    planet, m, points, streak = Planet(), dict.fromkeys(MACHINES, 0), INCOME, 0
    schedule = disaster_schedule(seed)
    for turn in range(1, MAX_TURNS + 1):
        new = player(planet, m, points)
        if policy(m, new, points):
            new = dict(m)
        no_changes = new == m
        points = min(SAVINGS_CAP, points - plan_cost(m, new) + INCOME)
        m = new
        for _ in range(10):
            planet.year(m)
        streak = streak + 1 if planet.green() and no_changes else 0
        event = schedule.get(turn)
        lost = planet.disaster(*event, m) if event else {}
        for k, n in lost.items():
            m[k] -= n
        if show:
            standing = " ".join(f"{k}:{n}" for k, n in m.items() if n) or "none"
            print(f"turn {turn:2d} | {planet.temp:5.1f} C | ice {planet.ice:4.0%} | CO2 {planet.co2:6.0f} | "
                  f"O2 {planet.oxygen:4.1f}% | forest {planet.forest:4.0%} | green streak {streak} | {standing}"
                  + (f" | {event[0].upper()} {lost or ''}" if event else ""))
        if streak == 3:
            return turn
    return None


if __name__ == "__main__":
    if len(sys.argv) > 1:
        print("won on turn", play(script, int(sys.argv[1]), show=True))
    else:
        for player in (nobody, heat_only, script):
            wins = [t for t in (play(player, s) for s in range(300)) if t]
            detail = f", median turn {statistics.median(wins):g}, range {min(wins)} to {max(wins)}" if wins else ""
            print(f"{player.__name__:9s} won {len(wins):3d} of 300{detail}")
