"""From spikes to brightness, and what is saved about how you watch a run. No window code."""

import numpy as np
from colfile import fields as F

# How a drawing is watched, with the values it starts with. None of it changes a spike.
WATCH = {
    "slower": 100,          # times slower than real life. 0 is as fast as possible
    "long_step": 1,         # ms, for the longer step
    "pulse_spikes": 4, "pulse_every": 3, "pulse_share": 100, "pulse_group": "",
    "full": 20,             # % of cells for full brightness
    "fade": 5,              # ms
    "curve": "root",        # or straight
    "rates": 10,            # ms
    "save": True, "save_every": 10, "keep": 100, "keep_spikes": 1000,
    "no_drawing": False,
}
LEAST = {"slower": 0, "long_step": 0, "pulse_spikes": 1, "pulse_every": 0, "pulse_share": 0, "full": 0.001,
         "fade": 0.001, "rates": 0.001, "save_every": 0, "keep": 0, "keep_spikes": 0}
WHOLE = ("pulse_spikes", "keep")


def watch(saved, name):
    """A setting from the file. One that makes no sense counts as not given."""
    value, usual = saved.get(name, WATCH[name]), WATCH[name]
    if name in LEAST:
        good = type(value) in (int, float) and LEAST[name] <= value < float("inf")
        return (int(value) if name in WHOLE else value) if good else usual
    if name == "curve":
        return value if value in ("root", "straight") else usual
    return value if type(value) is type(usual) else usual


class Places:
    """Where the cells of a network are: which of a group's cells belong to each part on the canvas."""

    def __init__(self, flat):
        start = {g["path"]: g["start"] for g in flat["groups"]}
        self.groups = {g["path"]: g["cells"] for g in flat["groups"]}
        self.parts, self.boxes, self.kind = {}, {}, {}
        self.order = []                             # paths of parts, a box at a time, by layer
        for p in flat["populations"]:
            low = p["start"] - start[p["group"]]
            piece = p["group"], low, low + p["cells"]
            self.parts[p["path"]] = [piece]
            self.kind[p["path"]] = p["kind"]
            names = p["path"].split("/")[:-1]
            for i in range(len(names)):                 # a box inside a box counts for both
                self.boxes.setdefault("/".join(names[:i + 1]), {}).setdefault(p["layer"], []).append(piece)
            deep = F.LAYER_ORDER.index(p["layer"]) if p["layer"] in F.LAYER_ORDER else len(F.LAYER_ORDER)
            self.order.append((p["path"].rpartition("/")[0], deep, p["path"]))
        boxes = list(dict.fromkeys(box for box, _, _ in self.order))
        self.order = [path for *_, path in sorted(self.order, key=lambda x: (boxes.index(x[0]), x[1]))]
        for box, layers in self.boxes.items():
            deep = [*F.LAYER_ORDER, *layers]
            self.boxes[box] = {name: layers[name] for name in sorted(layers, key=deep.index)}
        self.lights = self.parts | {(box, layer): pieces for box, layers in self.boxes.items() for layer, pieces in layers.items()}

    def cell_of(self, on, cell):
        """(part, its cell) of what a probe listens to. In a split layer, a group has several parts."""
        start = 0 if on in self.groups else self.parts[on][0][1]
        group = on if on in self.groups else self.parts[on][0][0]
        return next((path, start + cell - low) for path, [(g, low, high)] in self.parts.items()
                    if g == group and low <= start + cell < high)

    def under(self, name):
        """The parts that a name on the canvas stands for: a group, one half of it, or a whole box."""
        return [p for p in self.order if p == name or p.startswith((name + "/", name + "@"))]


class Glow:
    """How lit each group is. A spike counts fully when it happens, and fades."""

    def __init__(self, places):
        self.places = places
        self.sizes = {key: sum(high - low for _, low, high in pieces) for key, pieces in places.lights.items()}
        self.level = dict.fromkeys(self.sizes, 0.0)     # the share of cells that just fired, now
        self.peak = dict(self.level)                    # the highest since the last picture
        self.time = 0.0

    def add(self, time, spikes, fade):
        """Move on to `time`, with every spike since the last call as {group: (times, cells)}."""
        for key, pieces in self.places.lights.items():
            when = []
            for group, low, high in pieces:
                times, cells = spikes.get(group, ((), ()))
                if len(times):
                    when.append(times if low == 0 and high == self.places.groups[group]
                                else times[(cells >= low) & (cells < high)])
            when = np.sort(np.concatenate(when)) if when else np.empty(0)
            self.level[key], self.peak[key] = rise(self.level[key], self.time, time, when, fade, self.sizes[key])
        self.time = time

    def brightness(self, full, curve):
        """0 to 1 for each group and for each layer of a box."""
        return {key: bright(share, full, curve) for key, share in self.peak.items()}


def rise(level, start, end, when, fade, cells):
    """(the share at the end, the highest share on the way), after spikes at the sorted times `when`."""
    if not cells:
        return 0.0, 0.0
    peak = 0.0
    while len(when):                        # in stretches, so that the powers of e stay small
        now = when[: np.searchsorted(when, when[0] + 200 * fade, "right")]
        when = when[len(now):]
        grown = np.exp((now - now[0]) / fade)
        shares = (level * np.exp(-(now[0] - start) / fade) + np.cumsum(grown) / cells) / grown
        level, start, peak = shares[-1], now[-1], max(peak, shares.max())
    level = float(level * np.exp(-(end - start) / fade))
    return level, float(max(peak, level))


def bright(share, full, curve):
    part = min(1.0, share / (full / 100))
    return part ** 0.5 if curve == "root" else part


class History:
    """Every kept spike of a run, for the chart. Grows without copying each time."""

    def __init__(self, groups=()):
        self.data = {g: [np.empty(256), np.empty(256, np.int64), 0] for g in groups}
        self.time = 0.0

    def add(self, time, spikes):
        for group, (times, cells) in spikes.items():
            row = self.data[group]
            count = row[2] + len(times)
            if count > len(row[0]):
                row[0], row[1] = (np.resize(old, max(count, 2 * len(old))) for old in row[:2])
            row[0][row[2]:count], row[1][row[2]:count] = times, cells
            row[2] = count
        self.time = time

    def cut(self, after):
        """The run went back to this moment."""
        for row in self.data.values():
            row[2] = int(np.searchsorted(row[0][:row[2]], after, "right"))
        self.time = after

    def drop(self, before):
        """Let go of what the engine has let go of."""
        for row in self.data.values():
            gone = np.searchsorted(row[0][:row[2]], before, "right")
            if gone > row[2] // 2:                      # only when it is worth the copying
                keep = slice(gone, row[2])
                row[:] = row[0][keep].copy(), row[1][keep].copy(), int(row[2] - gone)

    def get(self, group, start, end, low=0, high=None):
        """(times, cells) after `start` and up to `end`, for the cells from low up to high."""
        times, cells, count = self.data[group]
        a, b = np.searchsorted(times[:count], (start, end), "right")
        times, cells = times[a:b], cells[a:b]
        if low or high is not None:
            mine = (cells >= low) & (cells < (np.inf if high is None else high))
            times, cells = times[mine], cells[mine]
        return times, cells - low
