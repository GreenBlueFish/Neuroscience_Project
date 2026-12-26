"""Turns a flat network into plain arrays for the C++ engine."""

import ctypes
import math
import os
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from colfile import make_seed, synapse_count
from colfile import fields as F

from . import _engine
from .model import PythonModel

LATER = {"short_term": "Short-term change arrives in stage 7", "learning": "Learning arrives in stage 7"}
MAX_EXACT_PARTS = 8
LARGEST_MEAN = 500                      # spikes per step that one random number can give


@dataclass
class Population:
    """One population, or one part of a split one."""
    path: str
    group: str
    start: int                          # place of its first cell in the whole network
    cells: int
    shift: int                          # place of its first cell in its group
    parts: int
    model: str
    solver: str
    sign: int
    reaches: list
    bounds: dict                        # setting -> its allowed values
    settings: dict                      # setting -> one value for each cell
    dendrite: dict
    first_voltage: np.ndarray
    python: PythonModel | None = None
    number: int = -1                    # its place in the C++ engine

    @property
    def variables(self):
        if self.python:
            return ["v", *self.python.variables]
        return ["v", "u"] if self.model == "izhikevich" else ["v"]


@dataclass
class Wire:
    path: str
    source: str
    target: str
    number: int = -1
    inputs: list = field(default_factory=list)          # numbers, for a wire from a device


def as_spread(value, bounds):
    """A number or spread from the file, with the bounds of its field."""
    low, high, above = -math.inf, math.inf, False
    if bounds is not None:
        low = -math.inf if bounds.low is None else bounds.low
        high = math.inf if bounds.high is None else bounds.high
        if bounds.above is not None:
            low, above = bounds.above, True
    if not F.is_spread(value):
        return _engine.Spread(value, 0, low, high, above)
    if value.get("min") is not None and value["min"] > low:
        low, above = value["min"], False
    return _engine.Spread(value["mean"], math.sqrt(value["variance"]), low,
                          min(high, value.get("max", math.inf)), above)


def draw(value, bounds, seed, path, name, first, n):
    if not F.is_spread(value):
        return np.full(n, float(value))
    return _engine.draw(as_spread(value, bounds), make_seed(seed, path, name), first, n)


def dendrite_rows(d, parts):
    """Leak (nS), capacitance (pF), links (nS) and rest (mV) of one dendrite piece."""
    cm = 1e-4                           # one µm
    width, length = d["diameter"] * cm, d["length"] * cm / (parts - 1)
    area = math.pi * width * length
    link = math.pi * width**2 / (4 * d["inner_resistance"] * length) * 1e9
    soma_link = 2 * link
    if d["coupling"] is not None:
        link = soma_link = d["coupling"]
    return [area / d["membrane_resistance"] * 1e9, area * d["membrane_capacitance"] * 1e6,
            soma_link, link, d["rest"]]


def read_populations(flat, models):
    seed = flat["run"]["seed"]
    groups = {g["path"]: g for g in flat["groups"]}
    out = []
    for p in flat["populations"]:
        n, group, own = p["cells"], groups[p["group"]], p.get("own_seeds", [])
        shift = p["start"] - group["start"]
        name, python = p["model"]["name"], None
        if name.startswith("plugin:"):
            name = name.removeprefix("plugin:")
            if name not in models:
                raise ValueError(f'{p["path"]} uses the model "{name}". Pass it in, as '
                                 f'Engine(..., models={{"{name}": YourClass}}).')
            python = PythonModel(models[name])
            unknown = set(p["model"]) - {"name"} - set(python.defaults)
            if unknown:
                raise ValueError(f'{p["path"]}: the model "{name}" has no setting '
                                 f'"{sorted(unknown)[0]}".')
            values, bounds = python.defaults | p["model"], python.bounds
        else:
            values, bounds = p["model"], F.MODEL.kinds[name].fields

        def value(key, given, limits):
            path, first = (p["path"], 0) if key in own else (p["group"], shift)
            return draw(given, limits, seed, path, key, first, n)

        names = python.defaults if python else F.MODEL_DEFAULTS[name]
        settings = {key: value(key, values[key], bounds[key]) for key in names}
        resting = settings[python.resting if python else F.RESTING[name]]

        def voltage(key, given):
            return resting.copy() if given == "resting" else value(key, given, None)

        settings_d = {}
        if p["parts"] > 1:
            d = p["dendrite"]
            for key in ("length", "diameter", "membrane_resistance", "inner_resistance",
                        "membrane_capacitance"):
                settings_d[key] = value(key, d[key], F.DENDRITE.fields[key])
            settings_d["rest"] = voltage("rest", d["rest"])
            settings_d["coupling"] = None if d["coupling"] == "auto" else \
                value("coupling", d["coupling"], F.NOT_NEGATIVE)
        population = Population(p["path"], p["group"], p["start"], n, shift, p["parts"], name, p["solver"],
                                1 if p["effect"] == "excites" else -1, p.get("reaches", []), bounds,
                                settings, settings_d, voltage("start_voltage", p["start_voltage"]), python)
        out.append(population)
    return out


def solvers_to_try(population):
    if population.solver != "auto":
        return [population.solver]
    if population.model == "lif" and not population.python:
        return ["exact" if population.parts <= MAX_EXACT_PARTS else "implicit"]
    return ["rk2", "implicit"] if population.parts <= 2 or population.python else ["implicit"]


def part_for(site, population):
    """Which part of a cell a wire lands on. 0 is the soma."""
    pieces = population.parts - 1
    if site == "soma":
        return 0
    if "distance" in site:
        place = site["distance"]
    else:
        spots = [i for i, spot in enumerate(population.reaches) if site["layer"] in spot.values()]
        # A cell this wire covers but which does not reach the layer takes it in its own stretch.
        first, last = (spots[0], spots[-1]) if spots else (0, 0)
        place = (first + last + 1) / 2 / len(population.reaches)
    return 1 + min(int(place * pieces), pieces - 1)


class Plan:
    """Builds the C++ network and remembers what every path means."""

    def __init__(self, flat, models):
        self.flat, self.seed, self.h = flat, flat["run"]["seed"], flat["run"]["step"]
        self._refuse_later_stages()
        self._check_memory()            # before anything large is made
        self.populations = read_populations(flat, models)
        self.ends = {g["path"]: (g["start"], g["cells"]) for g in flat["groups"]}
        self.ends |= {p.path: (p.start, p.cells) for p in self.populations}
        self.members = {g["path"]: [] for g in flat["groups"]}
        for p in self.populations:
            self.members[p.group].append(p)
        self.members |= {p.path: [p] for p in self.populations}
        self.devices = {d["path"]: d for d in flat["devices"]}
        self.wires = {}
        self.probes = {}
        self.input_count = self.wire_count = 0
        self.core = _engine.Engine(self.h)
        for p in self.populations:
            self._add_population(p)
        for w in flat["wires"]:
            try:
                self._add_wire(w)
            except (ValueError, RuntimeError) as error:
                raise ValueError(f"{w['path']}: {error}.") from None
        for d in flat["devices"]:
            if d["kind"] == "probe":
                self._add_probe(d)
        for p in self.populations:
            self._start(p)

    def _refuse_later_stages(self):
        for w in self.flat["wires"]:
            for key, why in LATER.items():
                if w[key] != "none":
                    raise NotImplementedError(f"{w['path']}: {why}.")
            if "chips" in w:
                raise NotImplementedError(f"{w['path']}: Wires between arrays arrive in stage 6.")
        for p in self.flat["populations"]:
            if p["solver"] not in ("auto", *_engine.solvers()):
                raise NotImplementedError(f"{p['path']}: The solver \"{p['solver']}\" is not built yet.")

    # -- memory ----------------------------------------------------------------

    def _check_memory(self):
        """Says how much is needed when it cannot fit. It never refuses anything that can."""
        cells = {item["path"]: item["cells"] for item in self.flat["groups"] + self.flat["populations"]}
        devices = {device["path"] for device in self.flat["devices"]}
        total = largest = 0
        for w in self.flat["wires"]:
            if w["from"] in devices:
                total += 32 * cells[w["to"]]
                continue
            a, b = cells[w["from"]], cells[w["to"]]
            count = {"random": lambda: w["p"] * a * b, "random_multi": lambda: w["p"] * a * b,
                     "fixed_in": lambda: w["count"] * b, "fixed_out": lambda: w["count"] * a,
                     "one_to_one": lambda: a, "all": lambda: a * b}[w["cells"]]()
            total += 16 * count
            largest = max(largest, 36 * count)          # room to sort one wire while building
        total += sum(8 * p["cells"] * (30 + 8 * p["parts"]) for p in self.flat["populations"]) + largest
        self.memory_needed = int(total)
        free = available_memory()
        if free is not None and total > free:
            raise MemoryError(f"This network needs about {total / 1e9:.1f} GB of memory, and "
                              f"{free / 1e9:.1f} GB is free.")

    # -- building --------------------------------------------------------------

    def _add_population(self, p):
        model = p.python or p.model
        names = list(p.settings)
        if p.python:
            p.python.use(p.settings)
        rows = dendrite_rows(p.dendrite, p.parts) if p.parts > 1 else []
        p.number = self.core.add_population(
            p.cells, model, len(p.variables), names.index("refractory") if "refractory" in names else -1,
            [p.settings[key] for key in names], rows, p.parts - 1)

    def _start(self, p):
        first = np.zeros((len(p.variables) + p.parts - 1, p.cells))
        first[0] = p.first_voltage
        first[len(p.variables):] = p.first_voltage      # every part starts at the same voltage
        tries = solvers_to_try(p)
        for solver in tries:
            try:
                self.core.start(p.number, solver, first)
                p.solver = solver
                return
            except ValueError as error:
                problem = self.solver_problem(p, solver, error)
                if solver == tries[-1] or p.python and not hasattr(p.python.model, "slope_change"):
                    raise problem from None

    def solver_problem(self, p, solver, error):
        try:
            limit = float(str(error))
        except ValueError:
            return ValueError(f'{p.path}: the solver "{solver}" {error}.')
        digits = 2 - math.floor(math.log10(limit)) if limit > 0 else 3      # rounded down
        limit = math.floor(limit * 10**digits) / 10**digits
        return ValueError(f'{p.path}: the solver "{solver}" is unstable with a step of {self.h} ms. '
                          f"The largest safe step is {limit:g} ms.")

    def _channel(self, p, wire):
        part = part_for(wire["site"], p)
        return part, self.core.channel(p.number, part, wire["synapse"]["shape"] == "alpha",
                                       wire["synapse"]["tau"])

    def _landings(self, path):
        """The populations behind a path, with where each starts inside it."""
        first = self.ends[path][0]
        return [(p, p.start - first) for p in self.members[path]]

    def _add_wire(self, w):
        path = w["path"]
        record = Wire(path, w["from"], w["to"])
        if w["from"] in self.devices:
            self._add_input(w, self.devices[w["from"]], record)
        else:
            (a, n_from), (b, n_to) = self.ends[w["from"]], self.ends[w["to"]]
            rule = w["cells"]
            count = synapse_count(w["p"], n_from, n_to) if rule == "random_multi" else w.get("count", 0)
            origins = [(p.number, 0, p.cells, shift) for p, shift in self._landings(w["from"])]
            landings = [(shift + p.cells, p.number, 0, self._channel(p, w)[1])
                        for p, shift in self._landings(w["to"])]
            record.number, self.wire_count = self.wire_count, self.wire_count + 1
            self.core.add_wire(
                rule, make_seed(self.seed, path, "cells"), w.get("p", 0), count, (a, n_from, b, n_to),
                w["self"], self.members[w["from"]][0].sign,
                make_seed(self.seed, path, "weight"), as_spread(w["weight"], F.NOT_NEGATIVE),
                make_seed(self.seed, path, "delay"), as_spread(w["delay"], None), origins, landings, False)
        self.wires[path] = record

    def _add_input(self, w, device, record):
        path, kind = w["path"], device["kind"]
        if kind == "background":
            size, limits, begin, length = device["rate"], F.NOT_NEGATIVE, 0, math.inf
            pattern, times = "spikes", device["inputs"]
        else:
            pattern, times = device["pattern"], 1
            size, begin, length = device["size"], device["start"], device["length"]
            limits = F.NOT_NEGATIVE if pattern == "spikes" else None
        weight = w["weight"]
        if kind == "background" and F.is_spread(weight) and times:
            # Each input has its own weight, so a cell feels the average of them all.
            weight = weight | {"variance": weight["variance"] / times}
        for p, shift in self._landings(w["to"]):
            def value(given, bounds, name):
                return draw(given, bounds, self.seed, path, name, shift, p.cells)
            sizes = value(size, limits, "rate" if kind == "background" else "size")
            if pattern == "spikes":
                sizes = sizes * times * self.h / 1000           # Hz to spikes per step
            delay = np.maximum(1, np.floor(value(w["delay"], None, "delay") / self.h + 0.5))
            begins = np.floor(value(begin, F.NOT_NEGATIVE, "start") / self.h + 0.5) + delay
            lasts = np.full(p.cells, math.inf) if length == math.inf else \
                np.floor(value(length, F.NOT_NEGATIVE, "length") / self.h + 0.5)
            part, channel = self._channel(p, w)
            record.inputs.append((self.input_count, p, times if pattern == "spikes" else 0))
            self.input_count += 1
            self.core.add_input(
                {"spikes": 0, "current": 1, "pulse": 2}[pattern], p.number, part, channel, 0, p.cells, shift,
                self.spike_keys(path, sizes), sizes, value(weight, F.NOT_NEGATIVE, "weight"),
                begins, begins + lasts)

    def spike_keys(self, path, sizes):
        draws = max(1, math.ceil(sizes.max(initial=0) / LARGEST_MEAN))
        return [make_seed(self.seed, path, "spikes" + (str(i) if i > 1 else "")) for i in range(1, draws + 1)]

    def _add_probe(self, d):
        cell = d["cell"]
        for p, shift in self._landings(d["on"]):
            if shift <= cell < shift + p.cells:
                self.probes[d["path"]] = (len(self.probes), p)
                self.core.add_probe(p.number, cell - shift)


def available_memory():
    """Free memory in bytes, or None if the system does not say."""
    if os.name == "nt":
        class Status(ctypes.Structure):
            _fields_ = [("length", ctypes.c_ulong), ("load", ctypes.c_ulong)] + [
                (name, ctypes.c_ulonglong) for name in ("total", "free", "page_total", "page_free",
                                                        "virtual_total", "virtual_free", "extended")]
        status = Status(length=ctypes.sizeof(Status))
        ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status))
        return status.page_free
    try:
        with open("/proc/meminfo") as file:
            lines = dict(line.split(":") for line in file)
        free = 1024 * sum(int(lines[key].split()[0]) for key in ("MemAvailable", "SwapFree"))
    except (OSError, KeyError):
        return None
    try:                                # a container or a job scheduler can allow less
        limit, used = (int(Path("/sys/fs/cgroup", name).read_text())
                       for name in ("memory.max", "memory.current"))
        return min(free, limit - used)
    except (OSError, ValueError):       # no limit
        return free
