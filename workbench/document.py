"""One open file: its contents, every edit, undo, and saving. Works with no window.

The contents are a plain tree of dicts and lists that is never changed in place. An
edit builds a new tree that shares everything it did not touch, so undo only has to
keep the old tree, and comparing two trees is quick.
"""

import copy
import json
import os
from contextlib import contextmanager
from pathlib import Path

from colfile import ChipError, blank, read, read_canvas, save, save_canvas
from colfile import fields as F
from colfile.io import DRAWING, layout_path
from colfile.network import COPY, Network

from . import view as V

WHOLE = ("Go back", "Load the changed file")        # steps that bring back everything, also how it is watched
GONE = object()         # setting a value to GONE removes it


def put(tree, path, value):
    """`tree` with one place changed. Nothing in the old tree is touched."""
    if not path:
        return value
    key, rest = path[0], path[1:]
    if isinstance(tree, list):
        out = list(tree)
        if value is GONE and not rest:
            del out[key]
        else:
            out[key] = put(out[key], rest, value)
        return out
    out = dict(tree) if isinstance(tree, dict) else {}
    if value is GONE and not rest:
        out.pop(key, None)
    elif value is not GONE or key in out:
        out[key] = put(out.get(key), rest, value)
    return out


def get(tree, path, default=None):
    for key in path:
        try:
            tree = tree[key]
        except (KeyError, IndexError, TypeError):
            return default
    return tree


def gaussian(mean, sd, low=None):
    out = {"dist": "gaussian", "mean": mean, "variance": round(sd * sd, 6)}
    return out | ({"min": low} if low is not None else {}) | {"source": "estimate"}


WEIGHTS = {True: (gaussian(87.8, 8.8, 0), gaussian(1.5, 0.75, 0.1)),
           False: (gaussian(351.2, 35.12, 0), gaussian(0.8, 0.4, 0.1))}
CELL_NAMES = {"pyramidal": "exc", "stellate": "exc", "inhibitory": "inh"}
DEVICES = {
    "background": {"rate": 8, "inputs": 1000},
    "stimulator": {"pattern": "current", "start": 5, "length": 100, "size": 450},
    "patterns": {"play": {"kind": "patterns", "count": 2, "cells": 30, "shared": 0.5, "missing": 0.2, "wrong": 0.03,
                          "spread": 10, "every": 100}},
    "recorder": {"on": [], "what": "spikes"},
    "probe": {"cell": 0},
}


class Refused(Exception):
    """An edit that makes no sense, with a sentence to show the user."""


class Document:
    def __init__(self, path, chip, canvas=None):
        self.path = Path(path)
        self.state = {"chip": chip, **{k: (canvas or {}).get(k, {}) for k in DRAWING}}
        self.done, self.undone = [], []         # (label, the state on the other side)
        self.watchers = []
        self.library = V.Library()
        self._step = None
        self.locked = False                     # only for looking, as inside a box during a run
        self._saved = self.state
        self._stamp = self._look()
        self._view = self._checked = (None, None)

    @classmethod
    def open(cls, path):
        """Raises ChipError if the text of the file, or of its layout, is broken."""
        return cls(path, read(path, allow_problems=True), read_canvas(path))

    @classmethod
    def new(cls, path):
        path = Path(path)
        if path.exists():
            raise FileExistsError(f"{path.name} already exists.")
        name = path.name.removesuffix(".json").removesuffix(".col")
        document = cls(path, blank(name))
        document._saved = None
        document.save()
        return document

    # -- looking ---------------------------------------------------------------

    @property
    def chip(self):
        return self.state["chip"]

    @property
    def name(self):
        return self.path.name.removesuffix(".json").removesuffix(".col")

    @property
    def view(self):
        if self._view[0] is not self.state:
            self._view = self.state, V.build(self.state, str(self.path.parent), self.library)
        return self._view[1]

    def refresh(self):
        """Another file changed, so look at the boxes and the problems again."""
        self._view = self._checked = (None, None)

    def check(self):
        """(problems, notes), the same ones as `colfile check` and `colfile show`."""
        if self._checked[0] is not self.chip:
            network = Network(str(self.path), self.chip)
            notes = network.notes + [f"{path} is an array, counted once here. Arrays run from stage 6."
                                     for path in network.arrays]
            self._checked = self.chip, (network.problems, notes, network)
        return self._checked[1][:2]

    @property
    def network(self):
        self.check()
        return self._checked[1][2]

    def find(self, name):
        """(kind, place in the list, item) for an id."""
        for kind in ("populations", "devices", "chips", "wires", "pins"):
            found = self.chip.get(kind)
            for i, item in enumerate(found if isinstance(found, list) else []):
                if isinstance(item, dict) and item.get("id") == name:
                    return kind, i, item
        return None, -1, None

    def names(self):
        return {item["id"] for kind in ("populations", "devices", "chips", "wires", "pins")
                for item in V.items(self.chip, kind)}

    def free_name(self, base, taken=None):
        taken = self.names() | set(self.state["labels"].values()) if taken is None else taken
        name, i = base, 2
        while name in taken:
            name, i = f"{base}{i}", i + 1
        return name

    # -- changing --------------------------------------------------------------

    @contextmanager
    def step(self, label):
        """Everything inside becomes one step to undo. An error takes all of it back."""
        if self._step is not None:
            yield
            return
        self._step = before = self.state
        try:
            yield
        except BaseException:
            self.state = before
            raise
        finally:
            self._step = None
        if self.state is not before:
            self.done.append((label, before))
            self.undone.clear()
            self._tell(before)

    def set(self, path, value):
        """Change one place, such as ("chip", "wires", 3, "p"). GONE removes it."""
        if value is GONE and get(self.state, path, GONE) is GONE:
            return
        old = get(self.state, path, GONE)
        if self.locked or old is value or (old == value and type(old) is type(value)):
            return
        with self.step("Change"):
            self.state = put(self.state, tuple(path), value)

    def _tell(self, before):
        for watcher in list(self.watchers):
            watcher(before)

    def undo(self):
        self._swap(self.done, self.undone)

    def redo(self):
        self._swap(self.undone, self.done)

    def _swap(self, take, give):
        if take:
            label, state = take.pop()
            before = self.state
            for key in ("watch", "run"):        # how you watch a run, and what you did in it, are not edits
                if label not in WHOLE and state[key] is not before[key]:
                    state = state | {key: before[key]}
            give.append((label, before))
            self.state = state
            self._tell(before)

    def watch(self, name, value=None):
        """Change how a run is watched. None goes back to the usual value. Not a step to undo."""
        now = {k: v for k, v in self.state["watch"].items() if k != name} | ({} if value is None else {name: value})
        if now != self.state["watch"]:
            before, self.state = self.state, self.state | {"watch": now}
            self._tell(before)

    def record(self, run):
        """Keep the list of what was done in a run. Not a step to undo."""
        if run != self.state["run"]:
            before, self.state = self.state, self.state | {"run": run}
            self._tell(before)

    def follow(self, chip):
        """Take over a drawing while a run is repeated. One undo still brings back what was there before."""
        before, self.state = self.state, self.state | {"chip": chip}
        self._tell(before)

    def add_probe(self, on, cell):
        """A probe on one cell, near its group or its box."""
        with self.step("Add a probe"):
            self.settle()
            name, view = self.free_name("probe"), self.view
            part = view.parts.get(on) or view.parts.get(on.partition("/")[0])
            self._add("devices", {"id": name, "kind": "probe", "on": on, "cell": cell})
            if part:
                x, y = part.rect[2] + 70, part.y - 20
                taken = [p for p in view.parts.values()]
                while any(abs(p.x - x) < 50 and abs(p.y - y) < 50 for p in taken):
                    y += 60
                self.set(("positions", name), [round(x, 1), round(y, 1)])
            return name

    def forget_probes(self):
        """For a file that has probes of its own. It is only written again with the next edit."""
        self.state = self._saved = without_probes(self.state)

    def label_probe(self, name, text):
        """Call a probe anything you like. It is how the probe is shown, so its recording goes on."""
        text, labels = text.strip(), self.state["labels"]
        if text in ("", labels.get(name, name)):
            return
        if name not in self.names():
            raise Refused(f"{name} belongs to the file of its column, so change its name there.")
        if text != name and text in self.names() | set(labels.values()):
            raise Refused(f'"{text}" is already the name of something else.')
        with self.step("Rename"):
            self.set(("labels", name), GONE if text == name else text)

    def calm_columns(self):
        """{path of a column: is it calmed}, for every column in the drawing. "" is the drawing itself."""
        return {node.path: node.calm is True for node in self.network.nodes
                if any(p.layer != V.THALAMUS for p in node.populations.values())}

    def learns(self):
        """Does any wire learn, also inside the columns drawn as boxes?"""
        return bool(self.network.nodes) and any(w.get("learning", "none") != "none" for w in self.network.wires)

    @property
    def weights_file(self):
        """Where learned weights are saved, beside the drawing."""
        return self.path.with_name(f"{self.name}.weights.npz")

    def set_calm(self, on):
        """Calm every column in the drawing, or none."""
        with self.step("Calm small columns"):
            self.set(("chip", "calm"), True if on else GONE)
            for i, item in enumerate(self.chip.get("chips") or []):
                if isinstance(item, dict):
                    self.set(("chip", "chips", i, "calm"), GONE)
            for path, calm in self.calm_columns().items():      # a column's own file may say otherwise
                kind, i, _ = self.find(COPY.sub("", path.partition("/")[0]))
                if calm != on and kind == "chips":
                    self.set(("chip", "chips", i, "calm"), on)

    def _add(self, kind, item):
        have = self.chip.get(kind)
        self.set(("chip", kind), [*(have if isinstance(have, list) else []), item])

    # -- where things sit --------------------------------------------------------

    def settle(self):
        """Keep the places the app chose, so later edits do not move them."""
        view = self.view
        loose = {k: [round(p.x, 1), round(p.y, 1)] for k, p in view.parts.items() if not p.placed}
        if loose:
            self.set(("positions",), self.state["positions"] | loose)
        for band in view.bands:
            if band.height != V.number(self.state["heights"].get(band.id), V.usual_height(band.id)):
                self.set(("heights", band.id), band.height)

    def make_room(self):
        """Fit the height of every layer to what is in it, and move what is below up or down."""
        for name in [band.id for band in self.view.bands]:
            view = self.view
            band = view.band(name)
            inside = [p for p in view.parts.values() if p.group == "cell" and p.band == name]
            for p in inside:                    # keep parts below the top edge
                high = band.top + 8 - p.rect[1]
                if high > 0:
                    self.set(("positions", p.key), [p.x, round(p.y + high, 1)])
            need = [max(p.rect[3], band.top + 8 + p.rect[3] - p.rect[1]) for p in inside]
            need += [min(p.rect[3], band.bottom - 6) for p in view.parts.values()       # these never make it
                     if p.group in ("device", "pin") and band.top <= p.y < band.bottom]     # taller
            height = round(max([V.usual_height(name)] + [low + 6 - band.top for low in need]), 1)
            if abs(height - band.height) > 0.5:
                usual = height == V.usual_height(name)
                self.set(("heights", name), GONE if usual else height)
                self._shift_below(band.bottom, height - band.height, name)

    def _restack(self, old):
        """Bands came, went or changed places, so what was in each one goes along with it."""
        new = {b.id: b.top for b in self.view.bands}
        old = sorted(old, key=lambda b: b.top)
        if not old or all(new.get(b.id, b.top) == b.top for b in old):
            return
        by = {b.id: new[b.id] - b.top for b in old if b.id in new}
        kept = [b for b in old if b.id in new]

        def shift(y):
            if y < old[0].top or not kept:
                return 0
            return by[next((b for b in kept if y < b.bottom), kept[-1]).id]

        def moved(key, x, y):
            part = self.view.parts.get(key)
            go = by.get(part.band, 0) if part and part.group == "cell" else shift(y)
            return [x, round(y + go, 1)]
        self.set(("positions",), {k: moved(k, *at) for k, at in self.state["positions"].items()})
        self.set(("bends",), {k: [[x, round(y + shift(y), 1)] for x, y in line]
                              for k, line in self.state["bends"].items()})

    def tidy(self):
        """Forget every place and path, and let the app lay the column out again."""
        with self.step("Tidy up"):
            for table in ("positions", "bends", "heights"):
                self.set((table,), {})

    def paint(self, keys, color):
        """Give parts and wires a colour by name, or take it away with None."""
        view = self.view
        with self.step("Colour"):
            for key in keys:
                item = view.parts.get(key) or view.lines.get(key)
                if item and (key in view.parts or item.kind == "wire"):
                    self.set(("colors", item.id), color or GONE)

    def _shift_below(self, edge, by, skip=()):
        """Move everything lower than `edge`. Cells go by their band, the rest by where they are."""
        if not by:
            return
        view = self.view
        order = [b.id for b in view.bands]
        limit = order.index(skip) if skip in order else -1
        moved = {}
        for key, (x, y) in self.state["positions"].items():
            part = view.parts.get(key)
            if part and part.group == "cell":
                below = part.band in order and order.index(part.band) > limit
            else:
                below = y >= edge
            if below:
                moved[key] = [x, round(y + by, 1)]
        if moved:
            self.set(("positions",), self.state["positions"] | moved)
        bends = {key: [[x, round(y + by, 1) if y >= edge else y] for x, y in line]
                 for key, line in self.state["bends"].items() if any(y >= edge for _, y in line)}
        if bends:
            self.set(("bends",), self.state["bends"] | bends)

    def move(self, places):
        """Put parts at new places, {key: (x, y)}. Cells change layer if they change band."""
        with self.step("Move"):
            self.settle()
            view = self.view
            for key, (x, y) in places.items():
                part = view.parts.get(key)
                if not part or key not in self.view.parts:      # its other half took it along
                    continue
                if part.group == "cell":
                    band = view.band_at(y)
                    y = min(max(y, band.top + 1), max(band.bottom - 1, band.top + 1))
                    if band.id != part.band:
                        key = self._change_band(part, band)
                self.set(("positions", key), [round(x, 1), round(y, 1)])
            self._restack(view.bands)
            self.make_room()

    def _change_band(self, part, band):
        _, i, item = self.find(part.id)
        old = V.layers_of(self.chip).get(item.get("layer"))
        at = ("chip", "populations", i)
        if band.layer == item.get("layer"):         # from one sublayer to another
            subs = V.sublayers_of(old)
            shares = {s["id"]: V.part_share(item, s) for s in subs}
            shares[band.part] += shares.pop(part.band, 0)
            shares[part.band] = 0
            for sub in subs:
                self.set((*at, "sub", sub["id"], "share"), shares[sub["id"]])
            self._rename_refs(part.key, f"{part.id}@{band.part}")
        else:
            self.set((*at, "layer"), band.layer)
            self.set((*at, "sub"), GONE)
            for sub in V.sublayers_of(old):
                self._rename_refs(f"{part.id}@{sub['id']}", part.id)
                self.set(("positions", f"{part.id}@{sub['id']}"), GONE)
            self._drop_forks(part.id)
            if band.part:
                self._only_in(part.id, band)
        self.set(("positions", part.key), GONE)
        return f"{part.id}@{band.part}" if band.part else part.id

    def _only_in(self, name, band):
        """Put all of a population's cells in one sublayer."""
        _, i, item = self.find(name)
        for sub in V.sublayers_of(V.layers_of(self.chip)[band.layer]):
            if sub["id"] != band.part:
                self.set(("chip", "populations", i, "sub", sub["id"], "share"), 0)
            elif V.part_share(item, sub) <= 0:
                self.set(("chip", "populations", i, "sub", sub["id"], "share"), 1)

    def _drop_forks(self, name):
        """A wire that no longer forks keeps no bends for its forks."""
        for key in list(self.state["bends"]):
            line = self.view.lines.get(key)
            if not line and "@" in key:
                self.set(("bends", key), GONE)

    # -- adding ------------------------------------------------------------------

    def add_cell(self, kind, x, y):
        """A new population in the band at that height. Returns its key."""
        with self.step("Add"):
            self.settle()
            offered, before = self.bands_for(kind), self.view.bands
            band = V.View(bands=offered).band_at(y)
            base = V.SHORT.get(kind, kind) if band.layer == V.THALAMUS else \
                f"{band.layer}.{CELL_NAMES.get(kind, kind)}"
            name = self.free_name(F.ID.fullmatch(base) and base or CELL_NAMES.get(kind, kind))
            usual = self.chip.get("defaults", {})
            usual = usual.get("population", {}) if isinstance(usual, dict) else {}
            item = {"id": name, "kind": kind, "layer": band.layer}
            if not {"cells", "share"} & set(usual if isinstance(usual, dict) else ()):
                item["cells"] = 100 if kind in F.EXCITES else 25
            if "model" not in usual:
                item["model"] = {"name": "izhikevich"}
            if "parts" not in usual:
                item["parts"] = 2 if kind == "pyramidal" else 1
            self._add("populations", item)
            if band.part:
                self._only_in(name, band)
            key = f"{name}@{band.part}" if band.part else name
            self._restack(before)
            y += self.view.band(band.id).top - band.top
            self.set(("positions", key), [round(x, 1), round(y, 1)])
            self.make_room()
            return key

    def bands_for(self, kind):
        """The bands a new cell can be dropped on, which may not all show yet."""
        have = self.view.bands
        if any(b.layer != V.THALAMUS for b in have):
            return have
        if kind in ("relay_first", "relay_higher", "reticular"):
            return have or [V.Band(V.THALAMUS, "Thalamus", 0, V.HEIGHT, V.THALAMUS)]
        chip = dict(self.chip, layers=[*V.items(self.chip, "layers"), {"id": "L1"}])
        return V.build(dict(self.state, chip=chip), str(self.path.parent), self.library).bands

    def add_device(self, kind, x, y):
        with self.step("Add"):
            self.settle()
            name = self.free_name(kind)
            self._add("devices", {"id": name, "kind": kind} | copy.deepcopy(DEVICES[kind]))
            self.set(("positions", name), [round(x, 1), round(y, 1)])
            return name

    # -- connecting --------------------------------------------------------------

    def role(self, key, pin=""):
        """What a line may do at this end: start, stop, both or neither."""
        part = self.view.parts.get(key)
        if not part:
            return ""
        if part.group == "cell":
            return "both"
        if part.group == "device":
            return "start" if part.kind in ("background", "stimulator", "patterns") else "watch"
        if part.group == "pin":             # seen from inside the column
            return "start" if part.kind == "in" else "stop"
        way = next((p[2] for p in part.pins if p[0] == pin), "")
        return {"in": "stop", "out": "start"}.get(way, "")

    def connect(self, a, b, a_pin="", b_pin="", site="soma", bends=None):
        """Draw a line from one part to another. Returns its key, or raises Refused."""
        view = self.view
        if self.role(a, a_pin) in ("stop", "watch"):    # drawn backwards, which is fine
            a, b, a_pin, b_pin = b, a, b_pin, a_pin
            bends, site = (bends or [])[::-1], "soma"
        start, stop = self.role(a, a_pin), self.role(b, b_pin)
        if start not in ("start", "both"):
            raise Refused("A line cannot start there.")
        if stop not in ("stop", "both", "watch"):
            raise Refused("A line cannot end there.")
        one, two = view.parts[a], view.parts[b]
        a_ref = f"{a}/{a_pin}" if a_pin else a
        b_ref = f"{b}/{b_pin}" if b_pin else b
        with self.step("Connect"):
            self.settle()
            if stop == "watch":
                key = self._watch(one, two)
            elif one.kind == "patterns":
                key = self._play(one, two)
            elif one.group == "pin" and two.group == "pin":
                raise Refused("A pin cannot go straight to another pin of the same column.")
            elif one.group == "pin":
                key = self._land(one, b_ref, b_pin, site)
            elif two.group == "pin":
                key = self._leave(one, a_ref, two)
            else:
                key = self._wire(one, a_ref, a_pin, b_ref, b_pin, site)
            if bends:
                self.set(("bends", key), [[round(x, 1), round(y, 1)] for x, y in bends])
            return key

    def _watch(self, one, two):
        if one.group != "cell":
            raise Refused("Recorders and probes can only watch cells.")
        _, i, item = self.find(two.id)
        if two.kind == "probe":
            self.set(("chip", "devices", i, "on"), one.key)
        else:
            on = item.get("on")
            on = on if isinstance(on, list) else []
            if one.key not in on:
                self.set(("chip", "devices", i, "on"), [*on, one.key])
        return f"{one.key}>{two.id}"

    def _play(self, one, two):
        """Let a Patterns part make these cells fire. It has one group, so a second line moves the first."""
        if two.group != "cell":
            raise Refused("Patterns make the cells of one group fire, so connect them to a group.")
        self.set(("chip", "devices", self.find(one.id)[1], "on"), two.key)
        return f"{one.id}>{two.key}"

    def _land(self, one, ref, pin, site):
        _, i, item = self.find(one.id)
        lands = item.get("lands")
        lands = lands if isinstance(lands, list) else []
        if not any(isinstance(v, dict) and v.get("on") == ref for v in lands):
            new = {"on": ref} if pin else {"on": ref, "p": 0.1}
            self.set(("chip", "pins", i, "lands"), [*lands, new | ({"site": site} if site != "soma" else {})])
        return f"{one.id}>{ref}"

    def _leave(self, one, ref, two):
        if one.group == "device":
            raise Refused("An output pin carries the spikes of cells, not of a device.")
        _, i, _ = self.find(two.id)
        self.set(("chip", "pins", i, "from"), ref)
        return f"{two.id}<from"

    def _wire(self, one, a_ref, a_pin, b_ref, b_pin, site):
        taken, i = self.names(), 1
        while f"w{i}" in taken:
            i += 1
        kind = next((p[3] for p in one.pins if p[0] == a_pin), "") if a_pin else one.kind
        _, _, device = self.find(one.id) if one.group == "device" else (None, 0, None)
        steady = device and device.get("pattern") in ("current", "pulse")
        usual = self.chip.get("defaults", {})
        usual = usual.get("wire", {}) if isinstance(usual, dict) else {}
        usual = usual if isinstance(usual, dict) else {}
        weight, delay = WEIGHTS[kind not in F.INHIBITS]
        if steady:
            run = self.chip.get("run")
            weight = 1
            delay = V.number(run.get("step") if isinstance(run, dict) else None, F.RUN_DEFAULTS["step"])
        wire = {"id": f"w{i}", "from": a_ref, "to": b_ref}
        if one.group != "device" and not b_pin and "p" not in usual and \
                usual.get("cells", "random") in ("random", "random_multi"):
            wire["p"] = 0.1
        if "weight" not in usual or steady:
            wire["weight"] = copy.deepcopy(weight)
        if "delay" not in usual or steady:
            wire["delay"] = copy.deepcopy(delay)
        if site != "soma" and not b_pin:
            wire["site"] = site
        self._add("wires", wire)
        return wire["id"] if wire["id"] in self.view.lines else \
            next((k for k, line in self.view.lines.items() if line.id == wire["id"]), wire["id"])

    # -- renaming, deleting and copying ------------------------------------------

    def _rename_refs(self, old, new, exact=True):
        """Swap a name everywhere it is used. GONE takes it out, with the wires that need it.

        Without `exact`, the name's own parts and pins follow it, as in old@L2 and old/pin.
        """
        def swap(ref):
            if not isinstance(ref, str):
                return ref
            head, slash, tail = ref.partition("/")
            base = COPY.sub("", head) if slash else ref.partition("@")[0]
            if ref == old or (not exact and base == old):
                return GONE if new is GONE else new + ref[len(old):]
            return ref

        chip = self.chip
        wires = chip.get("wires")
        if isinstance(wires, list):
            out, lost = [], []
            for w in wires:
                if isinstance(w, dict):
                    ends = {k: swap(w[k]) for k in ("from", "to") if k in w}
                    if GONE in ends.values():
                        lost.append(w.get("id"))
                        continue
                    if any(ends[k] != w[k] for k in ends):
                        w = w | ends
                out.append(w)
            if len(out) != len(wires) or any(a is not b for a, b in zip(out, wires)):
                self.set(("chip", "wires"), out)
            for name in lost:
                self._forget(name)
        for kind in ("devices", "pins"):
            found = chip.get(kind)
            for i, item in enumerate(found if isinstance(found, list) else []):
                if not isinstance(item, dict):
                    continue
                at = ("chip", kind, i)
                for key in ("on", "from"):
                    value = item.get(key)
                    if isinstance(value, str) and swap(value) != value:
                        self.set((*at, key), swap(value))
                    elif isinstance(value, list):
                        self.set((*at, key), [v for v in map(swap, value) if v is not GONE])
                lands = item.get("lands")
                if isinstance(lands, list):
                    kept = [v if not isinstance(v, dict) or swap(v.get("on")) == v.get("on")
                            else v | {"on": swap(v["on"])} for v in lands
                            if not isinstance(v, dict) or swap(v.get("on")) is not GONE]
                    if kept != lands:
                        self.set((*at, "lands"), kept)

    def _forget(self, name):
        """Drop the drawing of something that is gone."""
        for table in ("positions", "bends", "colors", "labels"):
            for key in list(self.state[table]):
                if _about(key, name):
                    self.set((table, key), GONE)

    def rename(self, old, new):
        """Rename an item and every use of its name in this file."""
        if old == new:
            return
        if not F.ID.fullmatch(new):
            raise Refused("Use English letters, digits, _ - and . only.")
        if new in self.names():
            raise Refused(f'"{new}" is already used in this file.')
        kind, i, _ = self.find(old)
        if not kind:
            raise Refused(f'There is no "{old}" here.')
        with self.step("Rename"):
            self.settle()
            self.set(("chip", kind, i, "id"), new)
            self._rename_refs(old, new, exact=False)
            for table in ("positions", "bends", "colors", "labels"):
                have = self.state[table]
                self.set((table,), {_renamed(k, old, new): v for k, v in have.items()})

    def delete(self, keys):
        """Delete parts and lines. `keys` can hold part keys and line keys."""
        with self.step("Delete"):
            self.settle()
            view = self.view
            lines = [view.lines[k] for k in keys if k in view.lines]
            for line in sorted(lines, key=lambda v: -v.index):
                kind, i, item = self.find(line.id)
                if not kind:
                    continue
                if line.kind == "wire":
                    self.set(("chip", "wires", i), GONE)
                    self._forget(line.id)
                elif line.kind == "out":
                    self.set(("chip", "pins", i, "from"), GONE)
                elif line.kind == "land":
                    self.set(("chip", "pins", i, "lands", line.index), GONE)
                elif isinstance(item.get("on"), list):
                    self.set(("chip", "devices", i, "on", line.index), GONE)
                else:
                    self.set(("chip", "devices", i, "on"), GONE)
                self.set(("bends", line.key), GONE)
            for name in dict.fromkeys(view.parts[k].id for k in keys if k in view.parts):
                kind, i, _ = self.find(name)
                self.set(("chip", kind, i), GONE)
                self._rename_refs(name, GONE, exact=False)
                self._forget(name)
            self._restack(view.bands)
            self.make_room()

    def copy(self, keys):
        """Parts and the wires between them, as text for the clipboard."""
        view = self.view
        names = {view.parts[k].id for k in keys if k in view.parts and view.parts[k].group != "pin"}
        out = {"column workbench": 1, "items": {}, "positions": {}, "bends": {}, "folder": str(self.path.parent)}
        for kind in ("populations", "devices", "chips", "wires"):
            for item in V.items(self.chip, kind):
                ends = [str(item.get(k, "")) for k in ("from", "to")]
                if item["id"] in names or (kind == "wires" and all(_base(e) in names for e in ends)):
                    out["items"].setdefault(kind, []).append(item)
        out["positions"] = {k: [p.x, p.y] for k, p in view.parts.items() if p.id in names}
        wires = {w["id"] for w in out["items"].get("wires", ())}
        out["colors"] = {k: v for k, v in self.state["colors"].items() if k in names | wires}
        out["bends"] = {k: v for k, v in self.state["bends"].items()
                        if k.partition("@")[0] in wires or (k.partition(">")[0].partition("@")[0] in names
                                                            and k.partition(">")[2] in names)}
        return json.dumps(out)

    def paste(self, text, dx=40, at=None):
        """Add what `copy` gave, under new names, `dx` to the right or with its middle at `at`.

        Returns the keys of the new parts.
        """
        try:
            data = json.loads(text)
            found = data["items"] if data.get("column workbench") == 1 else None
        except (ValueError, KeyError, TypeError, AttributeError):
            found = None
        if not isinstance(found, dict):
            return []
        with self.step("Paste"):
            self.settle()
            before, taken, new = self.view, self.names(), {}
            for kind in ("populations", "devices", "chips", "wires"):
                for item in found.get(kind, []):
                    base = item["id"].rstrip("0123456789") if kind == "wires" else item["id"]
                    new[item["id"]] = name = self.free_name(base or item["id"], taken)
                    taken.add(name)

            # Sublayers this file does not have are left behind, in settings and in names.
            layers = V.layers_of(self.chip)
            subs = {p["id"]: {s["id"] for s in V.sublayers_of(layers.get(p.get("layer")))}
                    for p in found.get("populations", [])}

            def swap(ref):
                base = _base(ref)
                if base in subs and ref.partition("@")[2] not in subs[base]:
                    ref = base
                return new[base] + ref[len(base):] if base in new else ref

            for kind in ("populations", "devices", "chips", "wires"):
                fresh = []
                for item in found.get(kind, []):
                    if isinstance(item.get("sub"), dict):
                        kept = {k: v for k, v in item["sub"].items() if k in subs[item["id"]]}
                        item = {k: v for k, v in item.items() if k != "sub"} | ({"sub": kept} if kept else {})
                    elif kind == "wires" and isinstance(item.get("sub"), list):
                        ends = {k: subs.get(_base(item[k]), set()) for k in ("from", "to")}
                        item = item | {"sub": [v for v in item["sub"] if isinstance(v, dict) and
                                               all(v[k] in ends[k] for k in ends if k in v)]}
                    item = item | {"id": new[item["id"]]}
                    if kind == "wires":
                        item |= {k: swap(item[k]) for k in ("from", "to")}
                    if kind == "devices" and "on" in item:      # watch only what was copied too
                        on = item["on"]
                        if isinstance(on, list):
                            item["on"] = [swap(v) for v in on if _base(v) in new]
                        elif _base(on) in new:
                            item["on"] = swap(on)
                        else:
                            del item["on"]
                    if kind == "chips" and data.get("folder") != str(self.path.parent):
                        item["use"] = self._use_from(data["folder"], item["use"])
                    fresh.append(item)
                if fresh:
                    have = self.chip.get(kind)
                    self.set(("chip", kind), [*(have if isinstance(have, list) else []), *fresh])
            self._restack(before.bands)
            places = {}
            across = [x for x, _ in data["positions"].values()]
            if at is not None and across:
                dx = at - (min(across) + max(across)) / 2
            for key, (x, y) in data["positions"].items():
                key = swap(key)
                part = self.view.parts.get(key)
                band = self.view.band(part.band) if part and part.band else None
                if band and not band.top <= y < band.bottom:        # another file's layers
                    y = band.top + min(64, band.height - 1)
                places[key] = [round(x + dx, 1), round(y, 1)]
            self.set(("positions",), self.state["positions"] | places)
            for name, color in data.get("colors", {}).items():
                self.set(("colors", new[name]), color)
            for key, line in data["bends"].items():
                for old, name in new.items():
                    if _about(key, old):
                        key = _renamed(key, old, name)
                self.set(("bends", key), [[x + dx, y] for x, y in line])
            self.make_room()
            return [k for k in places if k in self.view.parts]

    def _use_from(self, folder, use):
        try:
            path = os.path.relpath(os.path.join(folder, *use.split("/")), self.path.parent)
            return path.replace(os.sep, "/")
        except ValueError:
            raise Refused("A column on another drive cannot be used here.") from None

    # -- split layers --------------------------------------------------------------

    def split(self, layer, sublayers=None):
        """Open a layer into its sublayers, given as [(name, share), ...] the first time."""
        with self.step("Split"):
            self.settle()
            band = next(b for b in self.view.bands if b.layer == layer)
            self._open_layer(layer, sublayers)
            i = next(i for i, v in enumerate(self.chip["layers"]) if v.get("id") == layer)
            names = [s["id"] for s in V.sublayers_of(self.chip["layers"][i])]
            old = {p.key: p for p in self.view.parts.values() if p.band == band.id}
            self.set(("chip", "layers", i, "mode"), "apart")
            # Each new band starts as tall as the old one, and a part keeps its place in it.
            tall = [V.number(self.state["heights"].get(n), band.height) for n in names]
            for n, height in zip(names, tall):
                self.set(("heights", n), height)
            for n in names:
                top = band.top + sum(tall[:names.index(n)])
                for p in old.values():
                    if f"{p.id}@{n}" in self.view.parts:
                        # A little to the right in each one, so dendrites do not hide each other.
                        self.set(("positions", f"{p.id}@{n}"),
                                 [round(p.x + 26 * names.index(n), 1), round(top + p.y - band.top, 1)])
            self._shift_loose(band.bottom, sum(tall) - band.height, names[-1])
            self.make_room()

    def rename_layer(self, old, new):
        """Rename a layer or a sublayer, and every use of its name in this file."""
        if old == new:
            return
        used = set(V.layers_of(self.chip)) | {b.id for b in self.view.bands} | \
            {s["id"] for v in V.items(self.chip, "layers") for s in V.sublayers_of(v)}
        if not F.ID.fullmatch(new):
            raise Refused("Use English letters, digits, _ - and . only.")
        if new in used:
            raise Refused(f'"{new}" is already used for a layer.')

        def swap(value, path=()):
            """The same tree with the name changed wherever it stands for this layer."""
            if isinstance(value, dict):
                return {(new if k == old and path and path[-1] == "sub" else k): swap(v, (*path, k))
                        for k, v in value.items()}
            if isinstance(value, list):
                return [swap(v, path) for v in value]
            here, above = path[-1] if path else "", path[-2:-1]
            if value == old and (here == "layer" or here == "id" and path[0] == "layers"
                                 or here in ("from", "to") and above == ("sub",) or here == "at"):
                return new
            if isinstance(value, str) and here in ("from", "to", "on") and value.endswith(f"@{old}"):
                return value[:-len(old)] + new
            return value

        with self.step("Rename"):
            self.settle()
            self.set(("chip",), swap(self.chip))
            self.set(("heights",), {new if k == old else k: v for k, v in self.state["heights"].items()})
            for table in ("positions", "bends"):
                self.set((table,), {"@".join(new if i and piece == old else piece
                                             for i, piece in enumerate(k.split("@"))): v
                                    for k, v in self.state[table].items()})

    def _open_layer(self, layer, sublayers):
        have = self.chip.get("layers")
        have = have if isinstance(have, list) else []
        i = next((i for i, v in enumerate(have) if isinstance(v, dict) and v.get("id") == layer), None)
        if i is None:
            i = len(have)
            self.set(("chip", "layers"), [*have, {"id": layer}])
        if len(V.sublayers_of(self.chip["layers"][i])) < 2:
            if not sublayers or len(sublayers) < 2:
                raise Refused("A layer splits into two or more sublayers.")
            used = {b.id for b in self.view.bands} | set(V.layers_of(self.chip))
            used |= {s["id"] for v in V.items(self.chip, "layers") for s in V.sublayers_of(v)}
            for j, (name, _) in enumerate(sublayers):
                if not F.ID.fullmatch(name):
                    raise Refused("Use English letters, digits, _ - and . only.")
                if name in used or name in [n for n, _ in sublayers[:j]]:
                    raise Refused(f'"{name}" is already used for a layer.')
            self.set(("chip", "layers", i, "sublayers"), [{"id": n, "share": s} for n, s in sublayers])

    def join(self, layer):
        """Close a layer again. The settings of its sublayers wait in the file."""
        with self.step("Join"):
            self.settle()
            bands = [b for b in self.view.bands if b.layer == layer]
            i = next(i for i, v in enumerate(self.chip["layers"]) if v.get("id") == layer)
            tall = V.number(self.state["heights"].get(layer), V.usual_height(layer))
            old = [p for p in self.view.parts.values() if p.band in {b.id for b in bands}]
            self.set(("chip", "layers", i, "mode"), "together")
            for p in old:               # one that had no place while whole takes its first part's
                if p.id not in self.state["positions"]:
                    top = next(b.top for b in bands if b.id == p.band)
                    self.set(("positions", p.id), [p.x, round(bands[0].top + p.y - top, 1)])
            self._shift_loose(bands[-1].bottom, tall - sum(b.height for b in bands), layer)
            for p in old:
                part = self.view.parts.get(p.id)
                band = self.view.band(layer)
                if part and not band.top <= part.y < band.bottom:
                    self.set(("positions", p.id), [part.x, round(band.top + 64, 1)])
            self.make_room()

    def _shift_loose(self, edge, by, last):
        self._shift_below(edge, by, last)

    # -- settings --------------------------------------------------------------------

    def at(self, key):
        """Where the settings of a part or line are, as a path into the state."""
        view = self.view
        line = view.lines.get(key)
        name = line.id if line else view.parts[key].id if key in view.parts else key
        kind, i, _ = self.find(name)
        if not kind:
            return None
        base = ("chip", kind, i)
        if line and line.kind == "land":
            return (*base, "lands", line.index)
        if not line and "@" in key:
            return (*base, "sub", key.partition("@")[2])
        return base

    def bend(self, key, points):
        """Give a line its own path, or hand it back to the app with None."""
        with self.step("Change path"):
            self.settle()
            self.set(("bends", key), GONE if points is None else
                     [[round(x, 1), round(y, 1)] for x, y in points])

    # -- saving ----------------------------------------------------------------------

    def _look(self):
        """What the two files hold now. The dates are kept too, to save reading them again."""
        found, dates = [], []
        for path in (self.path, layout_path(self.path)):
            try:
                info = path.stat()
                dates.append((info.st_mtime_ns, info.st_size))
                found.append(hash(path.read_bytes()))
            except OSError:
                dates.append(None)
                found.append(None)
        self._dates = dates
        return found

    @property
    def dirty(self):
        return self.state is not self._saved

    def changed_outside(self):
        """Did something else change the file or its layout since we last read or wrote it?"""
        dates = []
        for path in (self.path, layout_path(self.path)):
            try:
                info = path.stat()
                dates.append((info.st_mtime_ns, info.st_size))
            except OSError:
                dates.append(None)
        return dates != self._dates and self._look() != self._stamp

    def save(self):
        """Write the files if anything changed. Never writes over someone else's change."""
        if not self.dirty:
            return True
        if self.changed_outside():
            return False
        old, now = self._saved, without_probes(self.state)
        if old is None or old["chip"] is not self.chip:
            save(now["chip"], self.path)
        if old is None or any(old[k] is not self.state[k] for k in DRAWING):
            if any(now[k] for k in DRAWING) or layout_path(self.path).exists():
                save_canvas(now, self.path)
        self._saved, self._stamp = self.state, self._look()
        return True

    def keep_mine(self):
        """After an outside change: write this version over it."""
        self._stamp = self._look()
        self._saved = None
        self.save()

    def take_theirs(self):
        """After an outside change: load it, as one step that can be undone."""
        chip, canvas = read(self.path, allow_problems=True), read_canvas(self.path)
        with self.step(WHOLE[1]):
            self.state = {"chip": chip, **canvas}
        self._saved, self._stamp = self.state, self._look()

    def replace(self, state, label):
        with self.step(label):
            self.state = dict(state)


def without_probes(state):
    """What is saved. Probes are for looking, so they last until the drawing is closed.

    In the file they would also turn up in every other drawing that uses this column.
    """
    chip = state["chip"]
    probes = {item["id"] for item in V.items(chip, "devices") if item.get("kind") == "probe"}
    if not probes:
        return state
    rest = [item for item in chip["devices"] if not (isinstance(item, dict) and item.get("id") in probes)]
    chip = {k: v for k, v in chip.items() if k != "devices"} | ({"devices": rest} if rest else {})
    return state | {"chip": chip} | {table: {k: v for k, v in state[table].items() if k not in probes}
                                     for table in ("positions", "colors", "labels")}


def _base(ref):
    """The item a name belongs to: relay for relay@L2, area1 for area1/l5_out."""
    ref = str(ref)
    head, slash, _ = ref.partition("/")
    return COPY.sub("", head) if slash else ref.partition("@")[0]


def _names_in(key):
    """The ids inside the key of a part or a line, with where they start."""
    start, out = 0, []
    for i, letter in enumerate(key + ">"):
        if letter in "<>":
            piece = key[start:i]
            out.append((start, _base(piece)))
            start = i + 1
    return out


def _about(key, name):
    if key.partition("@")[0] == name:
        return True
    return any(found == name for _, found in _names_in(key))


def _renamed(key, old, new):
    for start, found in reversed(_names_in(key)):
        if found == old:
            key = key[:start] + new + key[start + len(old):]
    return key


__all__ = ["ChipError", "Document", "GONE", "Refused", "get", "put"]
