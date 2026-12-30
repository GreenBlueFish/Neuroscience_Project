"""What is shown about wires that learn. No window code.

`Weights` samples the weights of the wires you watch, and `Firing` counts how often the cells
behind a learning wire answer, which decides whether they can learn at all.
"""

import math

import numpy as np

from colfile import fields as F

SAMPLE_EVERY = 100      # ms of the network's time
FIRST = 50              # the rounds that count as the start
BINS = 40               # bars in the chart of how the weights are spread out


def pieces(paths, wire):
    """What one wire of the drawing became in the network. Pins and split layers divide it."""
    return [path for path in paths if path == wire or path.startswith((wire + ":", wire + "@"))]


def learning_wires(flat):
    """The wires that learn, by path."""
    return {w["path"]: w for w in flat["wires"] if w["learning"] != "none"} if flat else {}


def largest(wire):
    """The largest weight a learning wire can have, or None when its rule names none."""
    value = wire["learning"].get("w_max") if wire["learning"] != "none" else None
    return float(value) if isinstance(value, (int, float)) and value > 0 else None


def curve(rule, reach=100, points=201):
    """(ms from input to firing, change as a share of the largest weight) of one pair of spikes, as two lines.

    The first is for inputs that came too late, and the second for those that came in time.
    """
    after, before = np.linspace(-reach, 0, points), np.linspace(0, reach, points)
    return ((after, -rule["a_minus"] * np.exp(after / rule["tau_minus"])),
            (before, rule["a_plus"] * np.exp(-before / rule["tau_plus"])))


class Weights:
    """The mean of each watched wire over time, with the quarter below and the quarter above."""

    def __init__(self):
        self.rows = {}                          # wire -> [(ms, mean, lower, upper)], replaced and never changed

    def watch(self, wires):
        self.rows = {wire: self.rows.get(wire, []) for wire in wires}

    def sample(self, net):
        """Note the weights as they are now, unless this moment is there already."""
        paths = [w.path for w in net._plan.wires.values() if w.number >= 0]
        for wire, row in list(self.rows.items()):
            mine = pieces(paths, wire)
            if mine and (not row or row[-1][0] < net.time):
                self.rows[wire] = [*row, (net.time, *net.spread(mine))]

    def cut(self, moment):
        self.rows = {wire: [r for r in row if r[0] <= moment] for wire, row in self.rows.items()}

    def clear(self):
        self.rows = dict.fromkeys(self.rows, [])


class Firing:
    """For each round of a Patterns part, which cells of one group fired."""

    def __init__(self, begin, every, group, low, cells):
        self.begin, self.every = begin, every
        self.group, self.low, self.cells = group, low, cells
        self.first = []                         # one row of cells for each of the first rounds
        self.shares = []                        # and the share of the cells that fired in every round
        self.now = np.zeros(cells, bool)        # who fired in the round that is going on

    def add(self, spikes, moment):
        """Take in the spikes up to this moment, as {group: (times, cells)}. None may be left out."""
        times, cells = spikes.get(self.group, (np.empty(0), np.empty(0, int)))
        mine = (cells >= self.low) & (cells < self.low + self.cells) & (times > self.begin)
        times, cells = times[mine], cells[mine] - self.low
        # A spike at the very end of a round belongs to it, because spikes carry the time a step ends.
        rounds = np.ceil((times - self.begin) / self.every - 1e-9).astype(int) - 1
        done = max(0, math.floor((moment - self.begin) / self.every + 1e-9))
        while len(self.shares) < done:
            self.now[cells[rounds == len(self.shares)]] = True
            self._close()
        self.now[cells[rounds == done]] = True

    def _close(self):
        if len(self.first) < FIRST:
            self.first.append(self.now)
        self.shares.append(float(self.now.mean()) if self.cells else 0.0)
        self.now = np.zeros(self.cells, bool)

    def cut(self, moment):
        """The run went back. The round it lands in is only counted from there on."""
        done = max(0, math.floor((moment - self.begin) / self.every + 1e-9))
        self.shares, self.first = self.shares[:done], self.first[:done]
        self.now = np.zeros(self.cells, bool)

    def result(self):
        """(rounds so far, share at the start, cells that never fired then, share lately)."""
        lately = self.shares[-FIRST:]
        return (len(self.shares), float(np.mean(self.first)) if self.first else 0.0,
                int((~np.any(self.first, axis=0)).sum()) if self.first else self.cells,
                float(np.mean(lately)) if lately else 0.0)


def firing_of(net, wire):
    """A count for the cells a learning wire goes to, or None without a Patterns part."""
    plan = net._plan
    found = [d for d in plan.devices.values() if d["kind"] == "patterns"]
    if not found or not plan.ends[wire.target][1]:
        return None
    group = plan.members[wire.target][0].group
    source = plan.members[wire.source][0].group
    part = next((d for d in found if plan.members[d["on"]][0].group == source), found[0])
    return Firing(part.get("start", 0), part["play"]["every"], group,
                  plan.ends[wire.target][0] - plan.ends[group][0], plan.ends[wire.target][1])


def advice(result, rule):
    """What to say about how often cells fire, and whether that is good."""
    rounds, share, never, lately = result
    if rounds < FIRST:
        return f"Counting how often its cells fire: {rounds} of the first {FIRST} patterns so far.", ""
    low, high = (rule.get(key, F.FIRES[key]) for key in ("fires_least", "fires_most"))
    words = f"At the start, each cell fired for {share:.0%} of the patterns: "
    if share < low:
        verdict, words = "little", words + "too little. Most cells have nothing to learn from. Try larger weights."
    elif share > high:
        verdict, words = "much", words + "too much. Cells grow strong to everything. Try smaller weights."
    else:
        verdict, words = "good", words + "good for learning."
    if never:
        words += f" {never:,} {'cell' if never == 1 else 'cells'} never fired."
    if rounds >= 2 * FIRST:
        words += f" Lately it is {lately:.0%}."
    return words, verdict
